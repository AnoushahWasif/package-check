from datetime import UTC, date, datetime, timedelta

import pytest

from package_check.facts import Facts
from package_check.names import Ecosystem, package
from package_check.osv import Advisory
from package_check.popular import Popular
from package_check.registry import Registry
from package_check.rules import Answer, Thresholds, judge
from package_check.verdict import Source, Verdict

PYPI, NPM = Ecosystem.PYPI, Ecosystem.NPM
OK, UNSURE = Verdict.OK, Verdict.COULD_NOT_CHECK
ASK, STOP = Verdict.ASK_A_PERSON, Verdict.DO_NOT_INSTALL

NOW = datetime(2026, 12, 31, tzinfo=UTC)
OLD, YOUNG = NOW - timedelta(days=2000), NOW - timedelta(days=3)
KNOWN = Popular(date(2026, 12, 1), {"requests": 0, "cross-env": 1})
MALWARE = Advisory("MAL-2025-1", malicious=True)


def on_pypi(published: datetime | None = OLD, version: str | None = "2.0", withdrawn: bool = False) -> Registry:
    return Registry(exists=True, version=version, withdrawn=withdrawn, first_published=published)


def on_npm(downloads: int, published: datetime | None = OLD, version: str = "2.0.0") -> Registry:
    return Registry(exists=True, version=version, first_published=published, weekly_downloads=downloads)


def answer(
    name: str,
    registry: Registry | None,
    *advisories: Advisory,
    ecosystem: Ecosystem = PYPI,
    version: str | None = None,
    failures: dict[Source, str] | None = None,
) -> Answer:
    failures = failures or {}
    known = None if Source.OSV in failures else advisories
    return judge(Facts(package(ecosystem, name, version), registry, known, failures), KNOWN, NOW)


def reasons(given: Answer) -> list[str]:
    return [finding.reason for finding in given.decision.findings]


@pytest.mark.parametrize("name", ["requests", "something-else"])
def test_ok(name: str) -> None:
    given = answer(name, on_pypi())
    assert given.decision.verdict is OK
    assert reasons(given) == []
    assert given.meant is None


def test_malicious() -> None:
    given = answer("something", on_pypi(), MALWARE)
    assert given.decision.verdict is STOP
    assert reasons(given) == ["Reported as malicious: MAL-2025-1."]


def test_malicious_even_if_the_registry_is_down() -> None:
    given = answer("something", None, MALWARE, version="1.0", failures={Source.REGISTRY: "HTTP 503"})
    assert given.decision.verdict is STOP
    assert "Reported as malicious" in reasons(given)[0]
    assert "didn't answer" in reasons(given)[1]


def test_no_such_package() -> None:
    given = answer("reqeusts", Registry(exists=False))
    assert given.decision.verdict is STOP
    assert given.meant == "requests"
    assert reasons(given)[0].startswith("PyPI has no package called reqeusts")
    assert reasons(given)[0].endswith("The closest well-known name is requests.")


def test_no_such_package_and_nothing_like_it() -> None:
    given = answer("zz-nothing-like-it", Registry(exists=False), ecosystem=NPM)
    assert given.decision.verdict is STOP
    assert given.meant is None
    assert "closest" not in reasons(given)[0]


def test_no_such_version() -> None:
    given = answer("requests", on_pypi(version=None), version="99.0")
    assert given.decision.verdict is STOP
    assert reasons(given) == ["PyPI has no version 99.0 for requests."]


def test_nothing_left_to_install() -> None:
    given = answer("something", Registry(exists=True))
    assert given.decision.verdict is STOP
    assert reasons(given) == ["PyPI has nothing left to install for something."]


@pytest.mark.parametrize("version", ["0.0.1-security", "0.0.2-security", "0.0.1-security.0"])
def test_npm_placeholder(version: str) -> None:
    given = answer("something", on_npm(2_000_000, None, version), ecosystem=NPM)
    assert given.decision.verdict is STOP
    assert "empty package" in reasons(given)[0]


@pytest.mark.parametrize("version", ["1.0.1-security", "0.0.1-security-fix", "0.0.1"])
def test_not_a_placeholder(version: str) -> None:
    assert answer("something", on_npm(5_000, OLD, version), ecosystem=NPM).decision.verdict is OK


@pytest.mark.parametrize(
    ("downloads", "published", "verdict", "why"),
    [
        (999, OLD, ASK, "rarely used"),
        (1_000, OLD, OK, ""),
        # an attacker can fake downloads more easily than age
        (99_999, YOUNG, ASK, "new"),
        # npm's date is left out for a well-used package, which doesn't make it new
        (100_000, None, OK, ""),
        (0, OLD, ASK, "rarely used"),
    ],
)
def test_npm_lookalike(downloads: int, published: datetime | None, verdict: Verdict, why: str) -> None:
    given = answer("crossenv", on_npm(downloads, published), ecosystem=NPM)
    assert given.decision.verdict is verdict
    assert given.meant == ("cross-env" if why else None)
    if why:
        assert f"The name is close to cross-env, and this one is {why}." in reasons(given)


def test_a_blocked_lookalike_names_the_real_one_however_much_its_used() -> None:
    given = answer("crossenv", on_npm(50_000, version="0.0.2-security"), ecosystem=NPM)
    assert given.meant == "cross-env"
    assert len(reasons(given)) == 1
    assert answer("crossenv", on_npm(50_000), MALWARE, ecosystem=NPM).meant == "cross-env"


def test_pypi_lookalike() -> None:
    given = answer("reqeusts", on_pypi())
    assert given.decision.verdict is ASK
    assert given.meant == "requests"


@pytest.mark.parametrize(
    ("age", "verdict"), [(timedelta(days=29), ASK), (timedelta(days=30), OK), (timedelta(days=-1), ASK)]
)
def test_new(age: timedelta, verdict: Verdict) -> None:
    assert answer("something", on_pypi(NOW - age)).decision.verdict is verdict


def test_new_even_if_popular() -> None:
    assert answer("requests", on_pypi(YOUNG)).decision.verdict is ASK


def test_withdrawn() -> None:
    assert reasons(answer("requests", on_pypi(withdrawn=True))) == ["Version 2.0 was yanked by its authors."]
    old = Registry(exists=True, version="1.3.0", withdrawn=True, weekly_downloads=1_000_000)
    given = answer("something", old, ecosystem=NPM)
    assert given.decision.verdict is ASK
    assert reasons(given) == ["Version 1.3.0 was deprecated by its authors."]


@pytest.mark.parametrize(
    ("fixes", "ending"),
    [
        # the next fix for each problem, then the one that covers both
        ([("1.5", "2.4"), ("2.10",)], "Fixed in 2.10."),
        ([("2.4",), ()], "No fixed version is listed for GHSA-1."),
        # npm's own spelling, not Python's 2.1b1
        ([("2.1.0-beta.1",)], "Fixed in 2.1.0-beta.1."),
        ([("1.0",)], "The advisories say which versions are fixed."),
        ([("2.1.0-canary.x",)], "The advisories say which versions are fixed."),
    ],
)
def test_vulnerable(fixes: list[tuple[str, ...]], ending: str) -> None:
    given = answer("requests", on_pypi(), *[Advisory(f"GHSA-{i}", False, fixed) for i, fixed in enumerate(fixes)])
    assert given.decision.verdict is ASK
    assert reasons(given)[0].startswith("Version 2.0 has known vulnerabilities: GHSA-0")
    assert reasons(given)[0].endswith(ending)


def test_a_long_list_of_vulnerabilities_is_cut() -> None:
    given = answer("requests", on_pypi(), *[Advisory(f"GHSA-{i}", False, ("3.0",)) for i in range(18)])
    assert "GHSA-4 and 13 more. Fixed in 3.0." in reasons(given)[0]


def test_vulnerable_versions_that_are_gone_dont_matter() -> None:
    given = answer("reqeusts", Registry(exists=False), Advisory("GHSA-1", False))
    assert len(reasons(given)) == 1


@pytest.mark.parametrize("silent", list(Source))
def test_silence_is_never_ok(silent: Source) -> None:
    registry = None if silent is Source.REGISTRY else on_pypi()
    given = answer("requests", registry, version="2.0", failures={silent: "timed out"})
    assert given.decision.verdict is UNSURE
    assert reasons(given) == [f"{silent} didn't answer"]


def test_thresholds_can_be_changed() -> None:
    facts = Facts(package(PYPI, "something"), on_pypi(YOUNG), ())
    assert judge(facts, KNOWN, NOW, Thresholds(new=timedelta(days=1))).decision.verdict is OK


def test_nothing_in_the_range() -> None:
    facts = Facts(package(PYPI, "requests", wanted=">99"), on_pypi(version=None), ())
    given = judge(facts, KNOWN, NOW)
    assert given.decision.verdict is STOP
    assert reasons(given) == ["PyPI has no version >99 for requests."]
