import hashlib
import logging
import time

import aiohttp
from asyncio import sleep, timeout

__title__ = "vmoto_api"
__version__ = "0.0.2"
__author__ = "@Drakhart"
__license__ = "MIT"

_LOGGER = logging.getLogger(__name__)

APP_VERSION = "2.0.0"
BASE_URL = "https://vmapp.supersoco.com/app/v1"
EMAIL_PHONE_PREFIX = "1"
LANGUAGE = "en"
STATUS_TOKEN_INVALID = 2004
TEMPTOKEN_SALT = "VMOTO2026"
TIMEOUT = 30
TIMEZONE = "0"
TIMEZONE_NAME = "GMT"
TOKEN_KEY = "token"
# Since Vmoto 2.0, runTrail/list answers 999 "System Error" without a time
# range. The integration only reads the latest trip, so a 31-day window is
# enough.
TRACKING_HISTORY_DEFAULT_RANGE_MS = 31 * 24 * 3600 * 1000
# Vmoto sometimes answers a single request with 999 "System Error" (or a
# gateway error) and works again right after, so read requests retry these
TRANSIENT_RETRY_ATTEMPTS = 3
TRANSIENT_RETRY_DELAY_SECONDS = 2  # Multiplied by the attempt number
TRANSIENT_STATUSES = (502, 503, 504, 999)
USER_AGENT = "Dart/3.13 (dart:io)"


def _status_code(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 500


class ClientAuthError(aiohttp.ClientError):
    """The API rejected the token: the user has to log in again."""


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
        self._token: str | None = str(token).strip() if token else None

    async def _api_wrapper(
        self, url: str, headers: dict, data: dict, retry: bool = False
    ) -> dict:
        """Send a request, retrying transient errors when it is safe to repeat.

        Only read requests pass retry=True: actions such as switch_power (a
        toggle) must never be sent twice.
        """
        attempts = TRANSIENT_RETRY_ATTEMPTS if retry else 1

        for attempt in range(1, attempts):
            try:
                return await self._api_call(url, headers, data)
            except aiohttp.ClientResponseError as error:
                if error.status not in TRANSIENT_STATUSES:
                    raise

                _LOGGER.debug(
                    "Vmoto %s returned transient status %s, retrying (%i/%i)",
                    url,
                    error.status,
                    attempt + 1,
                    attempts,
                )
                await sleep(TRANSIENT_RETRY_DELAY_SECONDS * attempt)

        return await self._api_call(url, headers, data)

    async def _api_call(self, url: str, headers: dict, data: dict) -> dict:
        async with timeout(TIMEOUT):
            res = await self._session.post(url, headers=headers, json=data)
            res.raise_for_status()
            res_json = await res.json(content_type=None)

            if res_json.get("status") not in ("200", 200):
                _LOGGER.debug(
                    "Vmoto %s returned status %s: %s",
                    url,
                    res_json.get("status"),
                    res_json.get("message"),
                )
                status = _status_code(res_json.get("status"))
                if status == STATUS_TOKEN_INVALID:
                    raise ClientAuthError(res_json.get("message"))

                res.status = status
                res.raise_for_status()

            return res_json

    def _extract_token(self, res: dict) -> str:
        data = res.get("data")
        token = ""

        if isinstance(data, dict) and data.get(TOKEN_KEY):
            token = str(data[TOKEN_KEY]).strip()

        if not token:
            raise ValueError("No token found in the Vmoto login response")

        self._token = token

        return token

    def _get_headers(self, authz: bool) -> dict:
        headers = {
            "content-type": "application/json",
            "language": LANGUAGE,
            "timezone": TIMEZONE,
            "timezonename": TIMEZONE_NAME,
            "user-agent": USER_AGENT,
            "version": APP_VERSION,
        }

        if authz:
            token = self.get_token()
            if token is not None:
                headers["authorization"] = token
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

    async def get_bind_list(self) -> dict:
        url = f"{BASE_URL}/userBind/bindList"
        headers = self._get_headers(True)

        return await self._api_wrapper(url, headers, {}, retry=True)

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
        url = f"{BASE_URL}/index/sendLoginCode"
        headers = self._get_headers(False)
        data = {
            "phoneCode": str(self._phone_prefix),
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

        return await self._api_wrapper(url, headers, data, retry=True)

    async def get_run_day_statistics(self) -> dict:
        url = f"{BASE_URL}/runStatistics/userRunDayStatistics"
        headers = self._get_headers(True)

        return await self._api_wrapper(url, headers, {}, retry=True)

    async def get_device(self) -> dict:
        url = f"{BASE_URL}/user/indexRealTime"
        headers = self._get_headers(True)

        return await self._api_wrapper(url, headers, {}, retry=True)

    async def get_user(self) -> dict:
        url = f"{BASE_URL}/user/newindex"
        headers = self._get_headers(True)

        return await self._api_wrapper(url, headers, {}, retry=True)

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

        return await self._api_wrapper(url, headers, data, retry=True)

    async def login(self, login_code: str) -> dict:
        if self._email is not None:
            return await self.email_login(login_code)
        return await self.phone_login(login_code)

    async def phone_login(self, login_code: str) -> dict:
        url = f"{BASE_URL}/index/loginByCode"
        headers = self._get_headers(False)
        data = {
            "phoneCode": str(self._phone_prefix),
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
