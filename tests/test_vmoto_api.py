"""Tests for the Vmoto API client."""

import json
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import load_fixture

from custom_components.super_soco_custom.const import (
    CONF_LOGIN_CODE,
    CONF_PHONE_NUMBER,
    CONF_PHONE_PREFIX,
)
from custom_components.super_soco_custom.vmoto_api import (
    BASE_URL,
    TRANSIENT_RETRY_ATTEMPTS,
    ClientAuthError,
    VmotoAPI,
)

from .const import (
    MOCK_API_TOKEN,
    MOCK_DEVICE_NO,
    MOCK_DEVICE,
    MOCK_NEW_INDEX,
    MOCK_USER_ID,
    MOCK_VMOTO_CONFIG,
)
from .helpers import RecordingSession


def make_email_api(session, token=None):
    return VmotoAPI(session, email="test@example.com", token=token)


# Credentials


def test_api_raises_value_error_without_credentials():
    """VmotoAPI raises ValueError when neither email nor phone params are provided."""
    session = MagicMock(spec=aiohttp.ClientSession)

    with pytest.raises(ValueError, match="Either email or both phone_prefix"):
        VmotoAPI(session)


# Headers and temp token


def test_headers_match_the_official_app():
    headers = make_email_api(None, MOCK_API_TOKEN)._get_headers(True)

    assert headers["content-type"] == "application/json"
    assert headers["version"] == "2.0.0"
    assert headers["user-agent"].startswith("Dart/")


def test_token_is_sent_verbatim():
    api = make_email_api(None, MOCK_API_TOKEN)

    assert api._get_headers(True)["authorization"] == MOCK_API_TOKEN


@pytest.mark.parametrize(
    ("kwargs", "timezone", "expected"),
    [
        (
            {"email": "user@example.com"},
            "3600",
            "5479684CEEFB817F1BC9C7FA0F39A3E5",
        ),
        (
            {"email": "user@example.com"},
            "28800",
            "A81301D2416CBFDD33C2B7A6E09C7EDF",
        ),
        (
            {"phone_prefix": 34, "phone_number": "666666666"},
            "3600",
            "0A40240D707C6AFB84C5DEBB8F2F0BD4",
        ),
    ],
)
def test_temp_token_matches_the_official_app(monkeypatch, kwargs, timezone, expected):
    """The formula was verified against captures from the official app.

    The accounts are mock ones, so the expected values were recomputed with it.
    """
    monkeypatch.setattr(
        "custom_components.super_soco_custom.vmoto_api.TIMEZONE", timezone
    )

    assert VmotoAPI(None, **kwargs)._get_temp_token() == expected


# Login


@pytest.mark.asyncio
async def test_phone_login_code_sends_string_phone_code():
    """The API validates parameters: the phone code must be a string, like the app's."""
    session = RecordingSession([{"status": 200, "data": ""}])
    api = VmotoAPI(session, phone_prefix=34, phone_number="666666666")

    await api.get_login_code()

    assert session.calls[0]["url"].endswith("/index/sendLoginCode")
    assert session.calls[0]["json"] == {"phoneCode": "34", "phone": "666666666"}


@pytest.mark.asyncio
async def test_login_extracts_token():
    session = RecordingSession([{"status": 200, "data": {"token": MOCK_API_TOKEN}}])
    api = make_email_api(session)

    await api.email_login("123456")

    assert api.get_token() == MOCK_API_TOKEN


@pytest.mark.asyncio
async def test_login_without_token_raises():
    session = RecordingSession([{"status": 200, "data": {"first": 0}}])
    api = make_email_api(session)

    with pytest.raises(ValueError):
        await api.email_login("123456")


@pytest.mark.asyncio
async def test_email_login_flow(hass, aioclient_mock):
    """Email accounts use the email endpoints, and login delegates to them."""
    api = make_email_api(async_get_clientsession(hass))

    res_mock = json.loads(load_fixture("vmoto_login_code.json"))
    aioclient_mock.post(f"{BASE_URL}/index/sendEmailLoginCode", json=res_mock)
    assert await api.get_login_code() == res_mock

    res_mock = json.loads(load_fixture("vmoto_login.json"))
    aioclient_mock.post(f"{BASE_URL}/index/emailLoginByCode", json=res_mock)
    assert await api.login(MOCK_VMOTO_CONFIG[CONF_LOGIN_CODE]) == res_mock
    assert api.get_token() is not None


# Requests


@pytest.mark.asyncio
async def test_phone_api_endpoints(hass, aioclient_mock):
    """Each method calls its endpoint and returns the response."""
    api = VmotoAPI(
        async_get_clientsession(hass),
        MOCK_VMOTO_CONFIG[CONF_PHONE_PREFIX],
        MOCK_VMOTO_CONFIG[CONF_PHONE_NUMBER],
    )

    res_mock = json.loads(load_fixture("vmoto_login_code.json"))
    aioclient_mock.post(f"{BASE_URL}/index/sendLoginCode", json=res_mock)
    assert await api.get_login_code() == res_mock

    res_mock = json.loads(load_fixture("vmoto_login.json"))
    aioclient_mock.post(f"{BASE_URL}/index/loginByCode", json=res_mock)
    assert await api.login(MOCK_VMOTO_CONFIG[CONF_LOGIN_CODE]) == res_mock

    res_mock = json.loads(load_fixture("vmoto_tracking_history_list.json"))
    aioclient_mock.post(f"{BASE_URL}/runTrail/list", json=res_mock)
    assert (
        await api.get_tracking_history_list(MOCK_USER_ID, MOCK_DEVICE_NO, 1, 1)
        == res_mock
    )

    res_mock = json.loads(load_fixture("vmoto_run_day_statistics.json"))
    aioclient_mock.post(f"{BASE_URL}/runStatistics/userRunDayStatistics", json=res_mock)
    assert await api.get_run_day_statistics() == res_mock

    res_mock = json.loads(load_fixture("vmoto_warning_list.json"))
    aioclient_mock.post(
        f"{BASE_URL}/deviceWarn/findDeviceWarnPageByUserId", json=res_mock
    )
    assert await api.get_warning_list(MOCK_USER_ID, 1, 1) == res_mock

    res_mock = json.loads(load_fixture("vmoto_user_privacy.json"))
    aioclient_mock.post(f"{BASE_URL}/user/setUserPrivacy", json=res_mock)
    assert await api.set_user_privacy(MOCK_USER_ID, True, False) == res_mock

    res_mock = json.loads(load_fixture("vmoto_switch_power.json"))
    aioclient_mock.post(f"{BASE_URL}/device/click/{MOCK_DEVICE_NO}", json=res_mock)
    assert await api.switch_power(MOCK_DEVICE_NO) == res_mock

    res_mock = json.loads(load_fixture("vmoto_bind_device.json"))
    aioclient_mock.post(
        f"{BASE_URL}/userBind/bindDevice/{MOCK_DEVICE_NO}", json=res_mock
    )
    assert await api.bind_device(MOCK_DEVICE_NO) == res_mock

    res_mock = json.loads(load_fixture("vmoto_unbind_device.json"))
    aioclient_mock.post(
        f"{BASE_URL}/userBind/unbindDevice/{MOCK_DEVICE_NO}", json=res_mock
    )
    assert await api.unbind_device(MOCK_DEVICE_NO) == res_mock


@pytest.mark.asyncio
async def test_get_user_requests_only_user_info():
    session = RecordingSession([MOCK_NEW_INDEX])
    api = make_email_api(session, MOCK_API_TOKEN)

    assert await api.get_user() == MOCK_NEW_INDEX
    assert len(session.calls) == 1
    assert session.calls[0]["url"] == f"{BASE_URL}/user/newindex"
    assert session.calls[0]["json"] == {}


@pytest.mark.asyncio
async def test_get_device_requests_only_device_data():
    session = RecordingSession([MOCK_DEVICE])
    api = make_email_api(session, MOCK_API_TOKEN)

    assert await api.get_device() == MOCK_DEVICE
    assert len(session.calls) == 1
    assert session.calls[0]["url"] == f"{BASE_URL}/user/indexRealTime"
    assert session.calls[0]["json"] == {}


@pytest.mark.asyncio
async def test_get_bind_list():
    session = RecordingSession([{"status": 200, "data": []}])
    api = make_email_api(session, MOCK_API_TOKEN)

    assert (await api.get_bind_list())["data"] == []
    assert session.calls[0]["url"] == f"{BASE_URL}/userBind/bindList"
    assert session.calls[0]["json"] == {}


@pytest.mark.asyncio
async def test_tracking_history_sends_time_range():
    session = RecordingSession([{"status": 200, "data": {"data": []}}])
    api = make_email_api(session, MOCK_API_TOKEN)

    await api.get_tracking_history_list(1, "IMEI", 1, 1)
    body = session.calls[0]["json"]
    assert body["endTime"] - body["startTime"] == 31 * 24 * 3600 * 1000

    session = RecordingSession([{"status": 200, "data": {"data": []}}])
    api = make_email_api(session, MOCK_API_TOKEN)
    await api.get_tracking_history_list(1, "IMEI", 1, 1, 1000, 2000)
    assert session.calls[0]["json"]["startTime"] == 1000
    assert session.calls[0]["json"]["endTime"] == 2000


@pytest.mark.asyncio
async def test_run_day_statistics_sends_empty_body():
    session = RecordingSession([{"status": 200, "data": {}}])
    api = make_email_api(session, MOCK_API_TOKEN)

    await api.get_run_day_statistics()

    assert session.calls[0]["url"] == f"{BASE_URL}/runStatistics/userRunDayStatistics"
    assert session.calls[0]["json"] == {}


# Errors


@pytest.mark.asyncio
async def test_error_status_raises_without_retrying():
    session = RecordingSession([{"status": 999}])
    api = make_email_api(session, MOCK_API_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.set_user_privacy(1, True, True)

    assert err.value.status == 999
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_invalid_token_status_raises_client_auth_error():
    session = RecordingSession([{"status": 2004, "message": "Logged out"}])
    api = make_email_api(session, MOCK_API_TOKEN)

    with pytest.raises(ClientAuthError):
        await api.get_user()


@pytest.mark.asyncio
async def test_non_numeric_status_is_reported_as_500():
    session = RecordingSession([{"status": "error"}])
    api = make_email_api(session, MOCK_API_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.set_user_privacy(1, True, True)

    assert err.value.status == 500


# Transient errors


@pytest.fixture(name="no_retry_delay")
def no_retry_delay_fixture(monkeypatch):
    """Skip the delay between retries."""
    monkeypatch.setattr(
        "custom_components.super_soco_custom.vmoto_api.sleep", AsyncMock()
    )


@pytest.mark.asyncio
@pytest.mark.usefixtures("no_retry_delay")
async def test_read_request_retries_transient_error():
    session = RecordingSession([{"status": 999}, MOCK_NEW_INDEX])
    api = make_email_api(session, MOCK_API_TOKEN)

    assert await api.get_user() == MOCK_NEW_INDEX
    assert len(session.calls) == 2


@pytest.mark.asyncio
@pytest.mark.usefixtures("no_retry_delay")
async def test_read_request_raises_once_retries_are_exhausted():
    session = RecordingSession([{"status": 999}] * TRANSIENT_RETRY_ATTEMPTS)
    api = make_email_api(session, MOCK_API_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.get_device()

    assert err.value.status == 999
    assert len(session.calls) == TRANSIENT_RETRY_ATTEMPTS


@pytest.mark.asyncio
@pytest.mark.usefixtures("no_retry_delay")
async def test_read_request_does_not_retry_other_errors():
    session = RecordingSession([{"status": 500}])
    api = make_email_api(session, MOCK_API_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.get_device()

    assert err.value.status == 500
    assert len(session.calls) == 1


@pytest.mark.asyncio
@pytest.mark.usefixtures("no_retry_delay")
async def test_switch_power_is_never_retried():
    """Power is a toggle, so a retry could switch the vehicle back."""
    session = RecordingSession([{"status": 999}])
    api = make_email_api(session, MOCK_API_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.switch_power(MOCK_DEVICE_NO)

    assert err.value.status == 999
    assert len(session.calls) == 1
