"""Helpers for vmoto tests."""

from typing import cast

import aiohttp
from aiohttp.client_reqrep import RequestInfo
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL


class FakeResponse:
    """Minimal aiohttp-like response."""

    def __init__(self, payload, status=200):
        self._payload = payload
        self.status = status

    async def json(self, content_type=None):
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
