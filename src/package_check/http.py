"""GET and POST for the few JSON APIs this uses, with a limit on everything."""

import json
import time
from collections.abc import Callable
from typing import Any, Self

import httpx

MAX_BYTES = 40_000_000
MAX_SECONDS = 45.0
RETRY_WAITS = (0.5, 2.0)
_RETRY_STATUS = {429, 500, 502, 503, 504}


class SourceError(Exception):
    """A source gave no usable answer. The message never contains text the source sent."""


class Http:
    def __init__(
        self,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        # httpx doesn't follow redirects unless told to, so a reply can only come from the host that was asked
        self._client = client or httpx.Client(timeout=10.0, headers={"User-Agent": "package-check"})
        self._sleep = sleep
        self._clock = clock

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._client.close()

    def json(
        self, url: str, body: dict[str, Any] | None = None, accept: str = "application/json"
    ) -> dict[str, Any] | None:
        """The JSON object at `url`, or None for a 404. Posts `body` if there is one."""
        for wait in (*RETRY_WAITS, None):
            try:
                status, content = self._fetch(url, body, accept)
            except httpx.RequestError as error:
                problem = f"no connection ({type(error).__name__})"
            else:
                if status == 200:
                    return _parse(content)
                if status == 404:
                    return None
                problem = f"HTTP {status}"
                if status not in _RETRY_STATUS:
                    break
            if wait is not None:
                self._sleep(wait)
        raise SourceError(problem)

    def _fetch(self, url: str, body: dict[str, Any] | None, accept: str) -> tuple[int, bytes]:
        started = self._clock()
        content = bytearray()
        method = "GET" if body is None else "POST"
        with self._client.stream(method, url, json=body, headers={"Accept": accept}) as response:
            if response.status_code != 200:
                return response.status_code, b""
            # counted after decompression, so a small reply can't unpack into a huge one
            for chunk in response.iter_bytes(65536):
                content += chunk
                if len(content) > MAX_BYTES:
                    raise SourceError("the reply was too big")
                if self._clock() - started > MAX_SECONDS:
                    raise SourceError("the reply took too long")
        return 200, bytes(content)


def _parse(content: bytes) -> dict[str, Any]:
    try:
        data = json.loads(content)
    except (ValueError, RecursionError):
        raise SourceError("the reply wasn't JSON") from None
    if not isinstance(data, dict):
        raise SourceError("the reply had the wrong shape")
    return data
