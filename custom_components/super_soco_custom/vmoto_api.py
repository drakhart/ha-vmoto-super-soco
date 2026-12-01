import hashlib
import logging
import re
import time

import aiohttp
from asyncio import timeout

__title__ = "vmoto_api"
__version__ = "0.0.2"
__author__ = "@Drakhart"
__license__ = "MIT"

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://app.vmotosoco-service.com/app/v1"
# Host used by the Vmoto 2.0 app; only used as a fallback for real-time data
NEW_BASE_URL = "https://vmapp.supersoco.com/app/v1"
EMAIL_PHONE_PREFIX = "86"
JWT_PREFIX = "Quanjun "
LANGUAGE = "en"
TEMPTOKEN_SALT = "QJ"
TIMEOUT = 30
TIMEZONE = "0"
TIMEZONE_NAME = "GMT"

# Statuses the API returns when it does not accept the authorization header.
# Both may mean "wrong header format" rather than "expired token", so the
# request is retried once with the other format before giving up.
AUTH_REJECTED_STATUSES = (400, 2004)

# Since Vmoto 2.0, runTrail/list answers 999 "System Error" without a time
# range. The integration only reads the latest trip, so a 31-day window is
# enough; callers needing older history can pass their own range.
TRACKING_HISTORY_DEFAULT_RANGE_MS = 31 * 24 * 3600 * 1000

# Keys that may hold the token when the login response data is an object
TOKEN_KEYS = ("token", "accessToken", "access_token")

# Tokens issued by the old API are JWTs and must be sent with JWT_PREFIX;
# Vmoto 2.0 tokens are opaque and must be sent raw.
JWT_PATTERN = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*$")


def _is_jwt(token: str | None) -> bool:
    return bool(token) and bool(JWT_PATTERN.match(token))


def _status_code(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 500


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
        self._token: str | None = None
        self._use_jwt_prefix = False
        self._set_token(token)

    def _set_token(self, token: str | None) -> None:
        """Store a token and pick the authorization format that matches it."""
        if token is None:
            self._token = None
            self._use_jwt_prefix = False
            return

        token = str(token).strip()
        if token.startswith(JWT_PREFIX):
            token = token[len(JWT_PREFIX) :]

        self._token = token
        self._use_jwt_prefix = _is_jwt(token)

    async def _api_call(self, url: str, headers: dict, data: dict) -> dict:
        async with timeout(TIMEOUT):
            res = await self._session.post(url, headers=headers, json=data)
            res.raise_for_status()
            res_json = await res.json()

            if res_json.get("status") not in ("200", 200):
                _LOGGER.debug(
                    "Vmoto %s returned status %s: %s",
                    url,
                    res_json.get("status"),
                    res_json.get("message"),
                )
                res.status = _status_code(res_json.get("status"))
                res.raise_for_status()

            return res_json

    async def _api_wrapper(self, url: str, headers: dict, data: dict) -> dict:
        if "authorization" not in headers:
            return await self._api_call(url, headers, data)

        try:
            return await self._api_call(url, headers, data)
        except aiohttp.ClientResponseError as error:
            if error.status not in AUTH_REJECTED_STATUSES:
                raise
            first_error = error

        # Authorization refused: retry once with the other header format, and
        # only keep that format if the retry succeeds.
        self._use_jwt_prefix = not self._use_jwt_prefix
        try:
            res = await self._api_call(url, self._get_headers(True), data)
        except aiohttp.ClientResponseError:
            self._use_jwt_prefix = not self._use_jwt_prefix
            raise first_error from None

        _LOGGER.debug(
            "Vmoto accepted the %s authorization format",
            "prefixed" if self._use_jwt_prefix else "raw",
        )

        return res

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

        if not token:
            raise ValueError("No token found in the Vmoto login response")

        self._set_token(token)

        return self._token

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
        self._extract_token(res)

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
        self,
        user_id: int,
        device_no: str,
        page_num: int = 1,
        page_size: int = 20,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
    ) -> dict:
        end_time_ms = end_time_ms or int(time.time() * 1000)
        start_time_ms = start_time_ms or end_time_ms - TRACKING_HISTORY_DEFAULT_RANGE_MS

        url = f"{BASE_URL}/runTrail/list"
        headers = self._get_headers(True)
        data = {
            "userId": user_id,
            "deviceNo": device_no,
            "pageNum": page_num,
            "pageSize": page_size,
            "startTime": start_time_ms,
            "endTime": end_time_ms,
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

        user_id = info.get("userId")
        device_no = info.get("deviceNo")
        if not user_id or not device_no:
            raise ValueError(
                "Vmoto user/newindex returned no userId or deviceNo "
                f"(keys: {sorted(info)})"
            )

        realtime = await self._get_realtime(user_id, device_no)

        device = dict(realtime)
        device.setdefault("deviceNo", device_no)
        # No longer provided by the API: report them as unknown, not as zero
        device.setdefault("sleep", None)  # Speed (intended typo, see const.py)
        device.setdefault("mileages", None)  # Current trip distance

        return {
            **res,
            "data": {
                "user": {"userId": user_id},
                "device": device,
                "userBindDevice": {
                    "carModelName": info.get("carName") or info.get("carType"),
                    "fileUrl": info.get("vehicleImg"),
                    "carFrameNumber": info.get("carFrameNumber"),
                },
            },
        }

    async def _get_realtime(self, user_id: int, device_no: str) -> dict:
        """Read the device state, falling back to the Vmoto 2.0 host if needed."""
        data = {"userId": user_id, "deviceNo": device_no}
        errors: list[Exception] = []

        for base_url in (BASE_URL, NEW_BASE_URL):
            try:
                res = await self._api_wrapper(
                    f"{base_url}/user/indexRealTime", self._get_headers(True), data
                )
                return res.get("data") or {}
            except aiohttp.ClientResponseError as error:
                # Authorization problems are not host-specific
                if error.status in AUTH_REJECTED_STATUSES:
                    raise
                errors.append(error)
            except (aiohttp.ClientError, TimeoutError) as error:
                errors.append(error)

            _LOGGER.debug("Vmoto indexRealTime failed on %s: %s", base_url, errors[-1])

        raise errors[-1]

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
        self._extract_token(res)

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
