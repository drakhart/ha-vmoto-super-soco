import hashlib
import logging
import time

import aiohttp
from asyncio import timeout

__title__ = "vmoto_api"
__version__ = "0.0.2"
__author__ = "@Drakhart"
__license__ = "MIT"

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://app.vmotosoco-service.com/app/v1"
# Host used by the Vmoto 2.0 app (Dec 2026); used as a fallback for real-time data
NEW_BASE_URL = "https://vmapp.supersoco.com/app/v1"
EMAIL_PHONE_PREFIX = "86"
JWT_PREFIX = "Quanjun "
LANGUAGE = "en"
STATUS_TOKEN_INVALID = 2004
TEMPTOKEN_SALT = "QJ"
TIMEOUT = 30
TIMEZONE = "0"
TIMEZONE_NAME = "GMT"
TRACKING_HISTORY_RANGE_MS = 31 * 24 * 3600 * 1000

# Keys that may hold the token when the login response data is an object
TOKEN_KEYS = ("token", "accessToken", "access_token")


class VmotoAPI:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        phone_prefix: int | None = None,
        phone_number: str | None = None,
        email: str | None = None,
        token: str | None = None,
    ) -> None:
        if not email and (not phone_prefix or not phone_number):
            raise ValueError(
                "Either email or both phone_prefix and phone_number must be provided"
            )

        self._session = session
        self._phone_prefix = phone_prefix
        self._phone_number = phone_number
        self._email = email
        self._token: str | None = token
        # Vmoto 2.0 expects the raw token; tokens issued by the old API used a prefix
        self._use_jwt_prefix = False

    async def _api_call(self, url: str, headers: dict, data: dict) -> dict:
        async with timeout(TIMEOUT):
            res = await self._session.post(url, headers=headers, json=data)
            res.raise_for_status()
            res_json = await res.json(content_type=None)

            if res_json.get("status") not in ("200", 200):
                _LOGGER.debug(
                    "Vmoto %s returned status %s: %s",
                    url.replace(BASE_URL, "").replace(NEW_BASE_URL, ""),
                    res_json.get("status"),
                    res_json.get("message"),
                )
                res.status = int(res_json.get("status", 500))
                res.raise_for_status()

            return res_json

    async def _api_wrapper(self, url: str, headers: dict, data: dict) -> dict:
        if "authorization" not in headers:
            return await self._api_call(url, headers, data)

        try:
            return await self._api_call(url, headers, data)
        except aiohttp.ClientResponseError as error:
            if error.status != STATUS_TOKEN_INVALID:
                raise

        # Token refused: retry once with the other authorization format
        self._use_jwt_prefix = not self._use_jwt_prefix
        _LOGGER.debug(
            "Retrying with %s authorization header",
            "prefixed" if self._use_jwt_prefix else "raw",
        )
        return await self._api_call(url, self._get_headers(True), data)

    def _extract_token(self, res: dict) -> str:
        data = res.get("data", "")
        token = ""

        if isinstance(data, dict):
            # Vmoto 2.0: {"token": "...", "first": 0}
            for key in TOKEN_KEYS:
                if data.get(key):
                    token = str(data[key])
                    break
        elif data:
            # Old API: "Quanjun <jwt>"
            token = str(data)

        self._use_jwt_prefix = token.startswith(JWT_PREFIX)

        return token.replace(JWT_PREFIX, "").strip()

    def _get_headers(self, authz: bool) -> dict:
        headers = {
            "content-type": "application/json; charset=utf-8",
            "language": LANGUAGE,
            "timezone": TIMEZONE,
            "timezonename": TIMEZONE_NAME,
        }

        if authz:
            token = self.get_token()
            if token is not None:
                headers["authorization"] = (
                    f"{JWT_PREFIX}{token}" if self._use_jwt_prefix else token
                )
        else:
            headers["temptoken"] = self._get_temp_token()

        return headers

    def _get_temp_token(self) -> str:
        unhashed = LANGUAGE

        if self._email is not None:
            unhashed += EMAIL_PHONE_PREFIX + str(self._email).replace("@", "")
        else:
            unhashed += str(self._phone_prefix) + str(self._phone_number)

        unhashed += TIMEZONE + TEMPTOKEN_SALT

        return hashlib.md5(unhashed.encode()).hexdigest().upper()

    async def bind_device(self, device_no: str) -> dict:
        url = f"{BASE_URL}/userBind/bindDevice/{device_no}"
        headers = self._get_headers(True)
        data = {}

        return await self._api_wrapper(url, headers, data)

    async def email_login(self, login_code: str) -> dict:
        url = f"{BASE_URL}/index/emailLoginByCode"
        headers = self._get_headers(False)
        data = {
            "phoneCode": EMAIL_PHONE_PREFIX,
            "userAccount": self._email,
            "loginCode": login_code,
        }

        res = await self._api_wrapper(url=url, headers=headers, data=data)
        self._token = self._extract_token(res)

        return res

    async def get_email_login_code(self) -> dict:
        url = f"{BASE_URL}/index/sendEmailLoginCode"
        headers = self._get_headers(False)
        data = {
            "phoneCode": EMAIL_PHONE_PREFIX,
            "phone": self._email,
        }

        return await self._api_wrapper(url, headers, data)

    async def get_login_code(self) -> dict:
        if self._email is not None:
            return await self.get_email_login_code()
        return await self.get_phone_login_code()

    async def get_phone_login_code(self) -> dict:
        url = f"{BASE_URL}/index/sendLogin4Code"
        headers = self._get_headers(False)
        data = {
            "phoneCode": self._phone_prefix,
            "phone": self._phone_number,
        }

        return await self._api_wrapper(url, headers, data)

    def get_token(self) -> str | None:
        return self._token

    async def get_tracking_history_list(
        self, user_id: int, device_no: str, page_num: int = 1, page_size: int = 20
    ) -> dict:
        # Vmoto 2.0 answers 999 "System Error" unless a time range is given
        now_ms = int(time.time() * 1000)
        url = f"{BASE_URL}/runTrail/list"
        headers = self._get_headers(True)
        data = {
            "userId": user_id,
            "deviceNo": device_no,
            "pageNum": page_num,
            "pageSize": page_size,
            "startTime": now_ms - TRACKING_HISTORY_RANGE_MS,
            "endTime": now_ms,
        }

        return await self._api_wrapper(url, headers, data)

    async def get_user(self) -> dict:
        """Return user, vehicle and real-time device data.

        Since Vmoto 2.0, `user/newindex` only returns vehicle/binding info and the
        device state (battery, GPS, power...) moved to `user/indexRealTime`. Both
        responses are merged into the legacy user/device/userBindDevice layout so
        the coordinator keeps working unchanged.
        """
        res = await self._api_wrapper(
            f"{BASE_URL}/user/newindex", self._get_headers(True), {}
        )
        info = res.get("data") or {}

        # Legacy payload: nothing to adapt
        if "device" in info and "user" in info:
            return res

        realtime = await self._get_realtime(info.get("userId"), info.get("deviceNo"))

        device = dict(realtime)
        device.setdefault("deviceNo", info.get("deviceNo"))
        # Not provided by indexRealTime anymore
        device.setdefault("sleep", 0.0)  # Speed (intended typo, see const.py)
        device.setdefault("mileages", realtime.get("todayCycling") or 0.0)

        res["data"] = {
            "user": {"userId": info.get("userId")},
            "device": device,
            "userBindDevice": {
                "carModelName": info.get("carName") or info.get("carType"),
                "fileUrl": info.get("vehicleImg"),
                "carFrameNumber": info.get("carFrameNumber"),
            },
        }

        return res

    async def _get_realtime(self, user_id: int | None, device_no: str | None) -> dict:
        data = {"userId": user_id, "deviceNo": device_no}
        last_error: aiohttp.ClientResponseError | None = None

        for base_url in (BASE_URL, NEW_BASE_URL):
            try:
                res = await self._api_wrapper(
                    f"{base_url}/user/indexRealTime", self._get_headers(True), data
                )
                return res.get("data") or {}
            except aiohttp.ClientResponseError as error:
                if error.status == STATUS_TOKEN_INVALID:
                    raise
                last_error = error

        raise last_error

    async def get_warning_list(
        self, user_id: int, page_num: int = 1, page_size: int = 20
    ) -> dict:
        url = f"{BASE_URL}/deviceWarn/findDeviceWarnPageByUserId"
        headers = self._get_headers(True)
        data = {
            "userId": user_id,
            "pageNum": page_num,
            "pageSize": page_size,
        }

        return await self._api_wrapper(url, headers, data)

    async def login(self, login_code: str) -> dict:
        if self._email is not None:
            return await self.email_login(login_code)
        return await self.phone_login(login_code)

    async def phone_login(self, login_code: str) -> dict:
        url = f"{BASE_URL}/index/loginByCode"
        headers = self._get_headers(False)
        data = {
            "phoneCode": self._phone_prefix,
            "userAccount": self._phone_number,
            "loginCode": login_code,
        }

        res = await self._api_wrapper(url=url, headers=headers, data=data)
        self._token = self._extract_token(res)

        return res

    async def set_user_privacy(
        self, user_id: int, tracking_history: bool, push_notifications: bool
    ) -> dict:
        url = f"{BASE_URL}/user/setUserPrivacy"
        headers = self._get_headers(True)
        data = {
            "userId": user_id,
            "historyLocusSwitch": int(tracking_history),
            "isWarnPush": int(push_notifications),
        }

        return await self._api_wrapper(url, headers, data)

    async def switch_power(self, device_no: str) -> dict:
        url = f"{BASE_URL}/device/click/{device_no}"
        headers = self._get_headers(True)
        data = {
            "deviceNo": device_no,
        }

        return await self._api_wrapper(url, headers, data)

    async def unbind_device(self, device_no: str) -> dict:
        url = f"{BASE_URL}/userBind/unbindDevice/{device_no}"
        headers = self._get_headers(True)
        data = {}

        return await self._api_wrapper(url, headers, data)
