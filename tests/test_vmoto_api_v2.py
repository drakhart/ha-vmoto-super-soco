"""Tests for the Vmoto 2.0 API changes (token format, auth header, real-time data)."""

from typing import cast

import aiohttp
import pytest
from aiohttp.client_reqrep import RequestInfo
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL

from custom_components.super_soco_custom.vmoto_api import (
    BASE_URL,
    JWT_PREFIX,
    NEW_BASE_URL,
    VmotoAPI,
)

JWT_TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl"
OPAQUE_TOKEN = "opaqueV2token0123456789abcdef"

NEWINDEX_V2 = {
    "status": 200,
    "data": {
        "userId": 1,
        "carName": "TC Max",
        "carFrameNumber": "VIN",
        "deviceNo": "IMEI",
        "vehicleImg": "https://example.com/car.png",
    },
}
REALTIME = {
    "status": 200,
    "data": {"nowElec": 84, "powerStatus": 0, "latitude": 1.0, "longitude": 2.0},
}


class FakeResponse:
    """Minimal aiohttp-like response."""

    def __init__(self, payload, status=200):
        self._payload = payload
        self.status = status

    async def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status >= 400 or self.status < 200:
            url = URL("http://x")
            req = RequestInfo(
                url, "POST", cast("CIMultiDictProxy[str]", CIMultiDict()), url
            )
            raise aiohttp.ClientResponseError(req, (), status=self.status)


class RecordingSession:
    """Fake session returning queued responses and recording every request."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    async def post(self, url, headers=None, json=None):
        self.calls.append({"url": url, "headers": headers or {}, "json": json})
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        payload, status = item if isinstance(item, tuple) else (item, 200)
        return FakeResponse(payload, status)


def make_api(session, token=None):
    return VmotoAPI(session, email="test@example.com", token=token)


@pytest.mark.asyncio
async def test_login_extracts_token_from_v2_object():
    """A Vmoto 2.0 login returns data.token, which is used raw."""
    session = RecordingSession([{"status": 200, "data": {"token": OPAQUE_TOKEN}}])
    api = make_api(session)

    await api.email_login("123456")

    assert api.get_token() == OPAQUE_TOKEN
    assert api._get_headers(True)["authorization"] == OPAQUE_TOKEN


@pytest.mark.asyncio
async def test_login_keeps_legacy_prefixed_jwt():
    """A legacy login returns 'Quanjun <jwt>', which keeps being sent prefixed."""
    session = RecordingSession([{"status": 200, "data": f"{JWT_PREFIX}{JWT_TOKEN}"}])
    api = make_api(session)

    await api.email_login("123456")

    assert api.get_token() == JWT_TOKEN
    assert api._get_headers(True)["authorization"] == f"{JWT_PREFIX}{JWT_TOKEN}"


@pytest.mark.asyncio
async def test_login_without_token_raises():
    session = RecordingSession([{"status": 200, "data": {"first": 0}}])
    api = make_api(session)

    with pytest.raises(ValueError):
        await api.email_login("123456")


def test_stored_token_format_is_inferred_at_init():
    """A token restored from the config entry gets the matching header format."""
    assert make_api(None, JWT_TOKEN)._get_headers(True)["authorization"] == (
        f"{JWT_PREFIX}{JWT_TOKEN}"
    )
    assert (
        make_api(None, OPAQUE_TOKEN)._get_headers(True)["authorization"] == OPAQUE_TOKEN
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("rejected_status", [400, 2004])
async def test_auth_format_retry_is_kept_on_success(rejected_status):
    """A rejected header is retried once with the other format, which is kept."""
    session = RecordingSession(
        [{"status": rejected_status}, {"status": 200, "data": {"ok": True}}]
    )
    api = make_api(session, OPAQUE_TOKEN)

    res = await api.set_user_privacy(1, True, True)

    assert res["data"] == {"ok": True}
    assert session.calls[0]["headers"]["authorization"] == OPAQUE_TOKEN
    assert session.calls[1]["headers"]["authorization"] == (
        f"{JWT_PREFIX}{OPAQUE_TOKEN}"
    )
    assert api._use_jwt_prefix is True


@pytest.mark.asyncio
async def test_auth_format_is_restored_when_retry_fails():
    """If both formats are rejected, the original format and error are kept."""
    session = RecordingSession([{"status": 2004}, {"status": 2004}])
    api = make_api(session, OPAQUE_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.set_user_privacy(1, True, True)

    assert err.value.status == 2004
    assert api._use_jwt_prefix is False
    assert len(session.calls) == 2


@pytest.mark.asyncio
async def test_non_auth_errors_are_not_retried():
    session = RecordingSession([{"status": 999}])
    api = make_api(session, OPAQUE_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.set_user_privacy(1, True, True)

    assert err.value.status == 999
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_non_numeric_status_is_reported_as_500():
    session = RecordingSession([{"status": "error"}])
    api = make_api(session, OPAQUE_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.set_user_privacy(1, True, True)

    assert err.value.status == 500


@pytest.mark.asyncio
async def test_get_user_merges_newindex_and_realtime():
    session = RecordingSession([NEWINDEX_V2, REALTIME])
    api = make_api(session, OPAQUE_TOKEN)

    data = (await api.get_user())["data"]

    assert session.calls[1]["url"] == f"{BASE_URL}/user/indexRealTime"
    assert session.calls[1]["json"] == {"userId": 1, "deviceNo": "IMEI"}
    assert data["user"] == {"userId": 1}
    assert data["device"]["nowElec"] == 84
    assert data["device"]["deviceNo"] == "IMEI"
    # Not provided anymore: unknown rather than a fake zero
    assert data["device"]["sleep"] is None
    assert data["device"]["mileages"] is None
    assert data["userBindDevice"] == {
        "carModelName": "TC Max",
        "fileUrl": "https://example.com/car.png",
        "carFrameNumber": "VIN",
    }


@pytest.mark.asyncio
async def test_get_user_passes_legacy_payload_through():
    legacy = {"status": 200, "data": {"user": {"userId": 1}, "device": {}}}
    session = RecordingSession([legacy])
    api = make_api(session, OPAQUE_TOKEN)

    assert await api.get_user() == legacy
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_get_user_without_ids_raises():
    session = RecordingSession([{"status": 200, "data": {"carName": "TC Max"}}])
    api = make_api(session, OPAQUE_TOKEN)

    with pytest.raises(ValueError, match="userId or deviceNo"):
        await api.get_user()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "first_failure",
    [({"status": 404}, 404), aiohttp.ClientConnectionError(), TimeoutError()],
)
async def test_realtime_falls_back_to_new_host(first_failure):
    session = RecordingSession([NEWINDEX_V2, first_failure, REALTIME])
    api = make_api(session, OPAQUE_TOKEN)

    data = (await api.get_user())["data"]

    assert session.calls[2]["url"] == f"{NEW_BASE_URL}/user/indexRealTime"
    assert data["device"]["nowElec"] == 84


@pytest.mark.asyncio
async def test_realtime_does_not_fall_back_on_auth_errors():
    session = RecordingSession([NEWINDEX_V2, {"status": 2004}, {"status": 2004}])
    api = make_api(session, OPAQUE_TOKEN)

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await api.get_user()

    assert err.value.status == 2004
    assert all(NEW_BASE_URL not in call["url"] for call in session.calls)


@pytest.mark.asyncio
async def test_tracking_history_sends_time_range():
    session = RecordingSession([{"status": 200, "data": {"data": []}}])
    api = make_api(session, OPAQUE_TOKEN)

    await api.get_tracking_history_list(1, "IMEI", 1, 1)
    body = session.calls[0]["json"]
    assert body["endTime"] - body["startTime"] == 31 * 24 * 3600 * 1000

    session = RecordingSession([{"status": 200, "data": {"data": []}}])
    api = make_api(session, OPAQUE_TOKEN)
    await api.get_tracking_history_list(1, "IMEI", 1, 1, 1000, 2000)
    assert session.calls[0]["json"]["startTime"] == 1000
    assert session.calls[0]["json"]["endTime"] == 2000
