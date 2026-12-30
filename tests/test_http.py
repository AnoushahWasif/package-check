import gzip

import httpx
import pytest

from package_check import http
from package_check.http import RETRY_WAITS, Http, SourceError
from tests.fake import Web

URL = "https://pypi.org/x"


def test_json_and_404() -> None:
    web = Web({URL: {"a": 1}})
    assert web.http.json(URL) == {"a": 1}
    assert web.http.json(f"{URL}/missing") is None
    assert web.waits == []


def test_closes_its_connections() -> None:
    client = httpx.Client()
    with Http(client):
        pass
    assert client.is_closed


def test_a_body_is_posted() -> None:
    web = Web({URL: lambda body: {"got": body}})
    assert web.http.json(URL, {"q": 1}) == {"got": {"q": 1}}


@pytest.mark.parametrize("failure", [429, 503, httpx.ConnectTimeout("slow"), httpx.ConnectError("down")])
def test_retries_then_succeeds(failure: int | Exception) -> None:
    replies = iter([failure, {"ok": True}])
    web = Web({URL: lambda _: next(replies)})
    assert web.http.json(URL) == {"ok": True}
    assert web.waits == [RETRY_WAITS[0]]


@pytest.mark.parametrize("failure", [500, httpx.ReadTimeout("slow")])
def test_gives_up_after_the_last_retry(failure: int | Exception) -> None:
    web = Web({URL: failure})
    with pytest.raises(SourceError):
        web.http.json(URL)
    assert len(web.asked) == len(RETRY_WAITS) + 1


@pytest.mark.parametrize("status", [400, 401, 403, 418])
def test_a_refusal_isnt_retried(status: int) -> None:
    web = Web({URL: status})
    with pytest.raises(SourceError, match=f"HTTP {status}"):
        web.http.json(URL)
    assert len(web.asked) == 1


def test_a_redirect_isnt_followed() -> None:
    web = Web({URL: httpx.Response(302, headers={"location": "https://evil.example/x"})})
    with pytest.raises(SourceError, match="HTTP 302"):
        web.http.json(URL)
    assert web.asked == [URL]


@pytest.mark.parametrize("reply", ["<html>", "", "[1]", '"text"', "null", "[" * 100_000])
def test_not_a_json_object(reply: str) -> None:
    with pytest.raises(SourceError):
        Web({URL: reply}).http.json(URL)


def test_a_small_reply_that_unpacks_into_a_huge_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http, "MAX_BYTES", 1_000_000)
    packed = gzip.compress(b" " * 5_000_000)
    assert len(packed) < 10_000
    web = Web({URL: httpx.Response(200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(packed))})
    with pytest.raises(SourceError, match="too big"):
        web.http.json(URL)


def test_a_corrupt_reply() -> None:
    stream = httpx.ByteStream(b"not gzip")
    web = Web({URL: lambda _: httpx.Response(200, headers={"content-encoding": "gzip"}, stream=stream)})
    with pytest.raises(SourceError, match="DecodingError"):
        web.http.json(URL)


def test_a_reply_that_drips_in_forever() -> None:
    ticks = iter(range(0, 10_000, 40))
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=b" " * 500_000))
    slow = Http(httpx.Client(transport=transport), clock=lambda: float(next(ticks)))
    with pytest.raises(SourceError, match="too long"):
        slow.json(URL)
