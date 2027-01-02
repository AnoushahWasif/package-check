import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from package_check.cache import Cache
from package_check.facts import DAY, HOUR, Facts, look_up
from package_check.names import Ecosystem, package
from package_check.verdict import Source
from tests.fake import OSV, Reply, Web, npm, pypi, pypi_url

PYPI, NPM = Ecosystem.PYPI, Ecosystem.NPM
GOOD: dict[str, Reply] = {pypi_url("a"): pypi(), OSV: {}}
MALWARE: Reply = {"vulns": [{"id": "MAL-2025-1"}]}


class Clock:
    def __init__(self) -> None:
        self.time = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.time


def ask(web: Web, cache: Cache | None = None, version: str | None = None) -> Facts:
    return look_up(package(PYPI, "a", version), web.http, cache or Cache(":memory:"))


def test_both_sources_answer() -> None:
    facts = ask(Web(GOOD))
    assert facts.registry is not None
    assert facts.advisories == ()
    assert facts.answered == frozenset(Source)


def test_osv_is_asked_about_the_newest_version_when_none_was_named() -> None:
    web = Web(GOOD)
    ask(web)
    assert web.bodies[-1]["version"] == "2.0"


def test_a_version_that_doesnt_exist_isnt_turned_into_a_question_about_all_of_them() -> None:
    web = Web(GOOD)
    ask(web, version="9.9")
    assert web.bodies[-1]["version"] == "9.9"


def test_a_package_that_is_gone_is_asked_about_as_a_whole() -> None:
    web = Web({OSV: MALWARE})
    facts = ask(web, version="1.0")
    assert "version" not in web.bodies[-1]
    assert facts.advisories is not None
    assert facts.advisories[0].malicious


def test_osv_down() -> None:
    facts = ask(Web(GOOD | {OSV: 503}))
    assert facts.advisories is None
    assert facts.answered == {Source.REGISTRY}
    assert "503" in facts.failures[Source.OSV]


def test_registry_down() -> None:
    web = Web(GOOD | {pypi_url("a"): 503})
    facts = ask(web)
    assert facts.answered == frozenset()
    assert OSV not in web.asked
    # with a version there's still a question worth asking
    assert ask(Web(GOOD | {pypi_url("a"): 503}), version="1.0").answered == {Source.OSV}


@pytest.mark.parametrize(
    ("replies", "still_fresh", "stale"),
    [
        (GOOD, DAY, DAY + timedelta(seconds=1)),
        ({OSV: {}}, HOUR, HOUR + timedelta(seconds=1)),  # nobody owns the name yet
        (GOOD | {OSV: MALWARE}, HOUR, HOUR + timedelta(seconds=1)),
    ],
)
def test_how_long_an_answer_is_kept(replies: dict[str, Reply], still_fresh: timedelta, stale: timedelta) -> None:
    clock, web = Clock(), Web(replies)
    start = clock.time
    cache = Cache(":memory:", clock)
    first = ask(web, cache)
    asked = len(web.asked)
    clock.time = start + still_fresh
    assert ask(web, cache) == first
    assert len(web.asked) == asked
    clock.time = start + stale
    ask(web, cache)
    assert len(web.asked) > asked


def test_an_npm_answer_survives_the_cache() -> None:
    web, cache = Web(npm("a") | {OSV: {}}), Cache(":memory:")
    wanted = package(NPM, "a")
    assert look_up(wanted, web.http, cache) == look_up(wanted, web.http, cache)
    assert web.asked.count(OSV) == 1


def test_a_failure_is_never_remembered() -> None:
    cache = Cache(":memory:")
    ask(Web(GOOD | {OSV: 503}), cache)
    assert ask(Web(GOOD), cache).answered == frozenset(Source)


def test_an_answer_from_the_future_is_ignored() -> None:
    clock, web = Clock(), Web(GOOD)
    cache = Cache(":memory:", clock)
    ask(web, cache)
    asked = len(web.asked)
    clock.time -= timedelta(minutes=1)
    ask(web, cache)
    assert len(web.asked) == 2 * asked


@pytest.mark.parametrize(
    "junk", ["", "[]",
             "5", "{}", '{"version": "2.0"}', '{"version": 5, "exists": true}', "[{}]", '[{"malicious": false}]', "[5]",
             '{"version": "2.0", "exists": true, "withdrawn": "no"}', '{"version": "2.0", "first_published": "x"}'],
)  # fmt: skip
def test_a_damaged_row_is_asked_again(tmp_path: Path, junk: str) -> None:
    path = tmp_path / "new" / "cache.sqlite3"
    cache = Cache(path)
    good = ask(Web(GOOD), cache)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE answers SET value = ?", (junk,))
    db.close()
    assert ask(Web(GOOD), cache) == good
    cache.close()


def test_a_cache_that_cant_be_used_only_costs_time(tmp_path: Path) -> None:
    not_a_database = tmp_path / "cache.sqlite3"
    not_a_database.write_bytes(b"x" * 5000)
    for path in (not_a_database, tmp_path):
        assert ask(Web(GOOD), Cache(path)).answered == frozenset(Source)
    cache = Cache(tmp_path / "ok.sqlite3")
    assert cache._db is not None
    cache._db.execute("DROP TABLE answers")
    assert ask(Web(GOOD), cache).answered == frozenset(Source)
    cache.close()


def test_a_range_is_asked_about_by_the_version_it_picks() -> None:
    web = Web(GOOD)
    cache = Cache(":memory:")
    look_up(package(PYPI, "a", wanted="<2"), web.http, cache)
    assert web.bodies[-1]["version"] == "1.0"
    look_up(package(PYPI, "a", wanted=">1"), web.http, cache)
    assert web.bodies[-1]["version"] == "2.0"


def test_a_range_with_nothing_in_it_says_nothing_about_the_package() -> None:
    """One hijacked release would otherwise make a good package look malicious."""
    web = Web(GOOD | {OSV: MALWARE})
    facts = look_up(package(PYPI, "a", wanted=">99"), web.http, Cache(":memory:"))
    assert facts.advisories == ()
    assert facts.answered == frozenset(Source)
