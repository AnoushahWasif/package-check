"""Turns facts into an answer. No network, no clock and no model, so the same facts always get the same answer."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from packaging.version import InvalidVersion, Version

from package_check.facts import Facts
from package_check.names import Ecosystem, Package
from package_check.osv import Advisory
from package_check.popular import Popular
from package_check.registry import Registry
from package_check.verdict import Decision, Finding, Verdict, decide

_SITE = {Ecosystem.PYPI: "PyPI", Ecosystem.NPM: "npm"}
# What npm leaves behind when it takes a package down for malware, or keeps a name back.
PLACEHOLDER = re.compile(r"0\.0\.\d+-security(\.\d+)?")
_MOST_IDS = 5


@dataclass(frozen=True, slots=True)
class Thresholds:
    """Picked on the tuning half of the benchmark; see benchmark/README.md for what each one costs."""

    new: timedelta = timedelta(days=30)
    # npm downloads a week; on PyPI, rarely used means not on the popular list
    rarely_used: int = 1_000
    # how far down the popular list a name is worth imitating
    imitated: int = 10_000
    # below this many letters nearly everything is one slip from something
    shortest: int = 6


@dataclass(frozen=True, slots=True)
class Answer:
    package: Package
    decision: Decision
    # the name that was probably meant, if it wasn't this one
    meant: str | None = None
    # the one that was judged
    version: str | None = None


def judge(facts: Facts, popular: Popular, now: datetime, limits: Thresholds | None = None) -> Answer:
    limits = limits or Thresholds()
    package, registry = facts.package, facts.registry
    findings = _reported(facts.advisories or ())
    meant = None
    if registry and not registry.exists:
        meant = popular.closest(package.name)
        hint = f" The closest well-known name is {meant}." if meant else ""
        reason = f"{_SITE[package.ecosystem]} has no package called {package.name}, so anyone could register it.{hint}"
        findings.append(Finding(Verdict.DO_NOT_INSTALL, reason))
    elif registry:
        is_new = registry.first_published is not None and now - registry.first_published < limits.new
        findings += _state(package, registry)
        unproven = is_new or _rarely_used(package, registry, popular, limits)
        # somebody who has just been stopped wants the right name, however often the wrong one is downloaded
        if unproven or any(finding.verdict is Verdict.DO_NOT_INSTALL for finding in findings):
            meant = popular.imitated_by(package.name, limits.imitated, limits.shortest)
        if meant and unproven:
            why = "new" if is_new else "rarely used"
            findings.append(Finding(Verdict.ASK_A_PERSON, f"The name is close to {meant}, and this one is {why}."))
        if is_new:
            days = limits.new.days
            findings.append(Finding(Verdict.ASK_A_PERSON, f"It was first published less than {days} days ago."))
    version = registry.version if registry else package.version
    findings += _vulnerable(version, [advisory for advisory in facts.advisories or () if not advisory.malicious])
    return Answer(package, decide(findings, facts.answered), meant, version)


def _reported(advisories: tuple[Advisory, ...]) -> list[Finding]:
    ids = [advisory.id for advisory in advisories if advisory.malicious]
    return [Finding(Verdict.DO_NOT_INSTALL, f"Reported as malicious: {_list(ids)}.")] if ids else []


def _rarely_used(package: Package, registry: Registry, popular: Popular, limits: Thresholds) -> bool:
    if registry.weekly_downloads is None:
        return package.name not in popular
    return registry.weekly_downloads < limits.rarely_used


def _state(package: Package, registry: Registry) -> list[Finding]:
    if registry.version is None:
        asked = package.version or package.wanted
        what = f"has no version {asked}" if asked else "has nothing left to install"
        return [Finding(Verdict.DO_NOT_INSTALL, f"{_SITE[package.ecosystem]} {what} for {package.name}.")]
    if package.ecosystem is Ecosystem.NPM and PLACEHOLDER.fullmatch(registry.version):
        reason = "npm holds this name with an empty package, as it does after removing malware or to keep a name back."
        return [Finding(Verdict.DO_NOT_INSTALL, reason)]
    if registry.withdrawn:
        what = "yanked" if package.ecosystem is Ecosystem.PYPI else "deprecated"
        return [Finding(Verdict.ASK_A_PERSON, f"Version {registry.version} was {what} by its authors.")]
    return []


def _vulnerable(version: str | None, advisories: list[Advisory]) -> list[Finding]:
    # with no version to install, there's nothing to upgrade from
    if not advisories or version is None:
        return []
    ids = _list([advisory.id for advisory in advisories])
    reason = f"Version {version} has known vulnerabilities: {ids}. {_fix(version, advisories)}"
    return [Finding(Verdict.ASK_A_PERSON, reason)]


def _fix(version: str, advisories: list[Advisory]) -> str:
    unfixed = [advisory.id for advisory in advisories if not advisory.fixed]
    if unfixed:
        return f"No fixed version is listed for {_list(unfixed)}."
    try:
        # the next fixed version for each, then the one that covers them all
        now = Version(version)
        needed = [min((v for v in a.fixed if Version(v) > now), key=Version) for a in advisories]
    except (InvalidVersion, ValueError):
        return "The advisories say which versions are fixed."
    return f"Fixed in {max(needed, key=Version)}."


def _list(ids: list[str]) -> str:
    more = f" and {len(ids) - _MOST_IDS} more" if len(ids) > _MOST_IDS else ""
    return ", ".join(ids[:_MOST_IDS]) + more
