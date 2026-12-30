"""Against the real sites: `uv run pytest -m live --no-cov`. Not in CI, where an outage elsewhere would fail a build."""

import pytest

from package_check.cache import Cache
from package_check.facts import Facts, look_up
from package_check.http import Http
from package_check.names import Ecosystem, package
from package_check.verdict import Source

pytestmark = pytest.mark.live
PYPI, NPM = Ecosystem.PYPI, Ecosystem.NPM


def ask(ecosystem: Ecosystem, name: str, version: str | None = None) -> Facts:
    cache = Cache(":memory:")
    with Http() as http:
        facts = look_up(package(ecosystem, name, version), http, cache)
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
