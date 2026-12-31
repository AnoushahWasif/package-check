from datetime import UTC, datetime
from pathlib import Path

import pytest

from package_check.cache import Cache
from package_check.check import check
from package_check.names import Ecosystem, package
from package_check.verdict import Verdict
from tests.fake import OSV, Web, npm, pypi, pypi_url

PYPI, NPM = Ecosystem.PYPI, Ecosystem.NPM
NOW = datetime(2026, 12, 31, tzinfo=UTC)


def empty_cache() -> Cache:
    return Cache(":memory:")


def test_answers_come_back_in_order() -> None:
    names = [f"some-package-{i}" for i in range(8)]
    web = Web({OSV: {}} | {pypi_url(name): pypi() for name in names[::2]})
    answers = check([package(PYPI, name) for name in names], web.http, empty_cache, NOW)
    assert [answer.package.name for answer in answers] == names
    assert [answer.decision.verdict for answer in answers] == [Verdict.OK, Verdict.DO_NOT_INSTALL] * 4


def test_nothing_to_check() -> None:
    assert check([], Web({}).http, empty_cache, NOW) == []


@pytest.mark.parametrize(
    ("ecosystem", "name", "prefix"),
    [
        (PYPI, "Acme_Tools", "acme"),
        (PYPI, "acme-tools", "ACME_"),
        (PYPI, "acme.tools", "acme-"),
        (NPM, "@acme/tools", "@acme/"),
        (NPM, "@acme/tools", "@Acme"),
    ],
)
def test_private_names_are_never_sent(ecosystem: Ecosystem, name: str, prefix: str) -> None:
    web = Web({})
    [answer] = check([package(ecosystem, name)], web.http, empty_cache, NOW, ["", prefix])
    assert web.asked == []
    assert answer.decision.verdict is Verdict.COULD_NOT_CHECK
    assert "private" in answer.decision.findings[0].reason


def test_other_names_are_still_checked() -> None:
    web = Web({**npm("acme", 5_000), OSV: {}})
    [answer] = check([package(NPM, "acme")], web.http, empty_cache, NOW, ["", "@acme/"])
    assert answer.decision.verdict is Verdict.OK
    assert answer.version == "2.0.0"


def test_threads_share_a_cache_file(tmp_path: Path) -> None:
    names = [f"some-package-{i}" for i in range(12)]
    web = Web({OSV: {}} | {pypi_url(name): pypi() for name in names})
    packages = [package(PYPI, name) for name in names]
    first = check(packages, web.http, lambda: Cache(tmp_path / "a.sqlite3"), datetime.now(UTC))
    asked = len(web.asked)
    second = check(packages, web.http, lambda: Cache(tmp_path / "a.sqlite3"), datetime.now(UTC))
    assert first == second
    assert len(web.asked) == asked
