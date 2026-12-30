from typing import Any

import pytest

from package_check.http import SourceError
from package_check.names import Ecosystem
from package_check.osv import MAX_PAGES, Advisory, look_up
from tests.fake import OSV, Reply, Web

PYPI, NPM = Ecosystem.PYPI, Ecosystem.NPM


def ask(reply: Reply) -> list[Advisory]:
    return look_up(Web({OSV: reply}).http, NPM, "a", "1.0.0")


def record(**fields: Any) -> dict[str, Any]:
    return {"id": "GHSA-aaaa-bbbb-cccc", **fields}


def test_nothing_known() -> None:
    assert ask({}) == []


def test_the_question_names_the_version() -> None:
    web = Web({OSV: {}})
    look_up(web.http, PYPI, "a", "1.0")
    look_up(web.http, PYPI, "a", None)
    assert web.bodies == [
        {"package": {"name": "a", "ecosystem": "PyPI"}, "version": "1.0"},
        {"package": {"name": "a", "ecosystem": "PyPI"}},
    ]


@pytest.mark.parametrize(
    ("fields", "malicious"),
    [
        ({"id": "MAL-2025-1"}, True),
        ({"aliases": ["MAL-2025-1"]}, True),
        ({"database_specific": {"cwe_ids": ["CWE-506"]}}, True),
        ({"database_specific": {"cwe_ids": ["CWE-400"]}}, False),
        ({"database_specific": None, "aliases": None}, False),
        ({}, False),
    ],
)
def test_malicious_or_only_vulnerable(fields: dict[str, Any], malicious: bool) -> None:
    assert [advisory.malicious for advisory in ask({"vulns": [record(**fields)]})] == [malicious]


def test_a_withdrawn_report_doesnt_count() -> None:
    assert ask({"vulns": [record(withdrawn="2025-01-01T00:00:00Z")]}) == []


def test_fixed_versions_are_for_this_package_only() -> None:
    def affected(name: str, ecosystem: str, kind: str, fixed: str) -> dict[str, Any]:
        events = [{"introduced": "0"}, {"fixed": fixed}]
        return {"package": {"name": name, "ecosystem": ecosystem}, "ranges": [{"type": kind, "events": events}]}

    rows = [
        affected("a", "npm", "SEMVER", "1.0.1"),
        affected("a", "npm", "SEMVER", "2.0.1"),
        affected("a", "npm", "SEMVER", "1.0.1"),
        affected("a", "npm", "SEMVER", "1.0; rm -rf /"),
        affected("a", "npm", "GIT", "abc123"),
        affected("b", "npm", "SEMVER", "9.0.0"),
        affected("a", "PyPI", "ECOSYSTEM", "8.0.0"),
        affected("not a name", "npm", "SEMVER", "7.0.0"),
    ]
    assert ask({"vulns": [record(affected=rows)]})[0].fixed == ("1.0.1", "2.0.1")


def test_every_page_is_read() -> None:
    def pages(body: dict[str, Any]) -> dict[str, Any]:
        if "page_token" in body:
            return {"vulns": [record(id="MAL-2025-2")]}
        return {"vulns": [record()], "next_page_token": "more"}

    assert [advisory.id for advisory in ask(pages)] == ["GHSA-aaaa-bbbb-cccc", "MAL-2025-2"]


def test_pages_that_never_end() -> None:
    web = Web({OSV: {"next_page_token": "again"}})
    with pytest.raises(SourceError, match="too many pages"):
        look_up(web.http, NPM, "a", "1.0.0")
    assert len(web.asked) == MAX_PAGES


@pytest.mark.parametrize(
    "reply",
    [
        404,
        {"vulns": "x"},
        {"vulns": ["x"]},
        {"vulns": [{}]},
        {"vulns": [record(id=5)]},
        {"vulns": [record(id="x\x1b[31m")]},
        {"vulns": [record(aliases=[5])]},
        {"vulns": [record(database_specific="x")]},
        {"vulns": [record(affected=["x"])]},
    ],
)
def test_reply_with_the_wrong_shape(reply: Reply) -> None:
    with pytest.raises(SourceError):
        ask(reply)
