"""Against the real sites: `uv run pytest -m live --no-cov`. Not in CI, where an outage elsewhere would fail a build."""

from datetime import UTC, datetime

import pytest

from package_check.cache import Cache
from package_check.facts import Facts, look_up
from package_check.http import Http
from package_check.names import Ecosystem, package
from package_check.popular import load
from package_check.rules import judge
from package_check.verdict import Source, Verdict

pytestmark = pytest.mark.live
PYPI, NPM = Ecosystem.PYPI, Ecosystem.NPM


def ask(ecosystem: Ecosystem, name: str, version: str | None = None) -> Facts:
    cache = Cache(":memory:")
    exact = version and version[0].isdigit()
    wanted = package(ecosystem, name, version if exact else None, None if exact else version)
    with Http() as http:
        facts = look_up(wanted, http, cache)
    cache.close()
    assert facts.failures == {}
    assert facts.answered == frozenset(Source)
    return facts


@pytest.mark.parametrize(("ecosystem", "name"), [(PYPI, "requests"), (NPM, "left-pad"), (NPM, "@types/node")])
def test_well_known(ecosystem: Ecosystem, name: str) -> None:
    facts = ask(ecosystem, name)
    assert facts.registry is not None
    assert facts.registry.version
    assert facts.advisories is not None
    assert not any(advisory.malicious for advisory in facts.advisories)


@pytest.mark.parametrize("ecosystem", list(Ecosystem))
def test_made_up(ecosystem: Ecosystem) -> None:
    facts = ask(ecosystem, "zz-nope-9182-nobody-has-this")
    assert facts.registry is not None
    assert not facts.registry.exists


@pytest.mark.parametrize(("version", "malicious"), [("0.7.29", True), ("2.0.0", False)])
def test_one_hijacked_version_doesnt_condemn_the_package(version: str, malicious: bool) -> None:
    advisories = ask(NPM, "ua-parser-js", version).advisories
    assert advisories is not None
    assert any(advisory.malicious for advisory in advisories) is malicious


def test_vulnerable_with_a_fix() -> None:
    advisories = ask(PYPI, "jinja2", "2.4.1").advisories
    assert advisories
    assert any(advisory.fixed for advisory in advisories)


@pytest.mark.parametrize(
    ("ecosystem", "name", "version", "verdict", "meant"),
    [
        (PYPI, "requests", None, Verdict.OK, None),
        (NPM, "cross-env", None, Verdict.OK, None),
        (NPM, "crossenv", None, Verdict.DO_NOT_INSTALL, "cross-env"),
        (NPM, "ua-parser-js", "0.7.29", Verdict.DO_NOT_INSTALL, None),
        (PYPI, "reqeusts", None, Verdict.DO_NOT_INSTALL, "requests"),
        (NPM, "lodash", "4.17.15", Verdict.ASK_A_PERSON, None),
        (PYPI, "django", "<2", Verdict.ASK_A_PERSON, None),
        (NPM, "express", "^4.0.0", Verdict.OK, None),
        (NPM, "express", "^99", Verdict.DO_NOT_INSTALL, None),
        (NPM, "expresss", None, Verdict.ASK_A_PERSON, "express"),
    ],
)
def test_answers(ecosystem: Ecosystem, name: str, version: str | None, verdict: Verdict, meant: str | None) -> None:
    answer = judge(ask(ecosystem, name, version), load(ecosystem), datetime.now(UTC))
    assert answer.decision.verdict is verdict
    assert answer.meant == meant
