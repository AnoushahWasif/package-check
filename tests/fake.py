"""Stands in for the internet: a dict of URL to reply."""

import json
from collections.abc import Callable
from typing import Any

import httpx

from package_check.http import Http

type Reply = dict[str, Any] | list[Any] | int | str | httpx.Response | Exception | Callable[[Any], Any]


class Web:
    def __init__(self, replies: dict[str, Reply]) -> None:
        self.replies = replies
        self.asked: list[str] = []
        self.bodies: list[Any] = []
        self.waits: list[float] = []
        self.http = Http(httpx.Client(transport=httpx.MockTransport(self._answer)), sleep=self.waits.append)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.asked.append(url)
        body = json.loads(request.content) if request.content else None
        self.bodies.append(body)
        reply = self.replies.get(url, 404)
        if callable(reply) and not isinstance(reply, httpx.Response):
            reply = reply(body)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return httpx.Response(reply)
        if isinstance(reply, str):
            return httpx.Response(200, text=reply)
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)


OSV = "https://api.osv.dev/v1/query"


def pypi_url(name: str) -> str:
    return f"https://pypi.org/pypi/{name}/json"


def pypi(version: str = "2.0", releases: dict[str, Any] | None = None) -> dict[str, Any]:
    old = [{"upload_time_iso_8601": "2015-01-01T00:00:00Z", "yanked": False}]
    new = [{"upload_time_iso_8601": "2020-01-01T00:00:00.123456Z", "yanked": False}]
    return {"info": {"version": version}, "releases": {"1.0": old, "2.0": new} if releases is None else releases}


def npm(name: str, downloads: int = 50, **latest: Any) -> dict[str, Reply]:
    base = f"https://registry.npmjs.org/{name.replace('/', '%2F')}"
    return {
        f"{base}/latest": {"version": "2.0.0", **latest},
        f"{base}/1.0.0": {"version": "1.0.0"},
        base: {"time": {"created": "2014-03-14T09:09:20.762Z"}},
        f"https://api.npmjs.org/downloads/point/last-week/{name}": {"downloads": downloads},
    }
