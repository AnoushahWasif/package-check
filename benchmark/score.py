"""Scores the rules on the saved facts, with no network: `uv run python benchmark/score.py`.

Works on the tuning half. `--test` is for the other half, which is scored once, after the thresholds are frozen.
"""

import argparse
import json
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from package_check.facts import Facts
from package_check.names import Ecosystem, package
from package_check.osv import Advisory
from package_check.popular import load
from package_check.registry import Registry
from package_check.rules import PLACEHOLDER, Answer, Thresholds, judge
from package_check.verdict import Verdict

DATA = Path(__file__).parent / "data"


@dataclass(frozen=True, slots=True)
class Case:
    kind: str
    ecosystem: Ecosystem
    name: str
    real: str | None
    facts: Facts
    asked: datetime

    def answer(self, limits: Thresholds) -> Answer:
        return judge(self.facts, load(self.ecosystem), self.asked, limits)

    def name_alone(self, limits: Thresholds) -> str | None:
        """The lookalike rule on the name, as if the package were new: what an attack looks like on its first day."""
        return load(self.ecosystem).imitated_by(self.name, limits.imitated, limits.shortest)

    @property
    def state(self) -> str:
        registry = self.facts.registry
        assert registry  # noqa: S101 - collect.py only saves answers
        if not registry.exists or registry.version is None:
            return "gone"
        return "placeholder" if PLACEHOLDER.fullmatch(registry.version) else "still there"


def read(half: str) -> list[Case]:
    rows = json.loads((DATA / "names.json").read_text(encoding="utf-8"))["packages"]
    lines = (DATA / "facts.jsonl").read_text(encoding="utf-8").splitlines()
    facts = {(row["ecosystem"], row["name"]): row for row in map(json.loads, lines)}
    return [
        _case(row, facts[key])
        for row in rows
        if row["half"] == half and (key := (row["ecosystem"], row["name"])) in facts
    ]


def _case(row: dict[str, Any], found: dict[str, Any]) -> Case:
    ecosystem = Ecosystem(row["ecosystem"])
    published = found["registry"]["first_published"]
    when = datetime.fromisoformat(published) if published else None
    registry = Registry(**(found["registry"] | {"first_published": when}))
    # The reports are where the bad names come from, so leaving them in would be marking our own homework.
    advisories = tuple(
        Advisory(each["id"], False, tuple(each["fixed"])) for each in found["advisories"] if not each["malicious"]
    )
    facts = Facts(package(ecosystem, row["name"]), registry, advisories)
    return Case(row["set"], ecosystem, row["name"], row.get("real"), facts, datetime.fromisoformat(found["asked"]))


def share(cases: Iterable[Case], test: Callable[[Case], object]) -> str:
    results = [bool(test(case)) for case in cases]
    return f"{sum(results):4d} of {len(results):4d}  {sum(results) / max(len(results), 1):6.1%}"


def report(cases: list[Case], limits: Thresholds) -> None:
    for ecosystem in Ecosystem:
        of = {
            kind: [case for case in cases if case.kind == kind and case.ecosystem is ecosystem]
            for kind in ("reported", "small", "popular", "made_up")
        }
        print(f"\n== {ecosystem}")
        print("reported, today:", dict(Counter(case.state for case in of["reported"])))
        for state in ("gone", "placeholder", "still there"):
            group = [case for case in of["reported"] if case.state == state]
            verdicts = Counter(case.answer(limits).decision.verdict.value for case in group)
            print(f"  {state}: {dict(verdicts)}")
        print("reported, caught by the name alone:  ", share(of["reported"], lambda case: case.name_alone(limits)))
        for kind in ("small", "popular"):
            there = [case for case in of[kind] if case.state == "still there"]
            stopped = share(there, lambda case: case.answer(limits).decision.verdict is not Verdict.OK)
            print(f"{kind}, stopped or asked about:        {stopped}")
            for cause in ("is close to", "first published", "known vulnerabilities", "deprecated", "yanked"):
                print(f"    {cause:<24}", share(there, lambda case, cause=cause: _because(case, limits, cause)))  # type: ignore[misc]
        made_up = [case for case in of["made_up"] if case.state == "gone"]
        print("made up, suggestion is the real one: ", share(made_up, lambda case: _right_guess(case, limits)))
        print("made up, suggestion is another one:  ", share(made_up, lambda case: _wrong_guess(case, limits)))


def _because(case: Case, limits: Thresholds, cause: str) -> bool:
    return any(cause in finding.reason for finding in case.answer(limits).decision.findings)


def _right_guess(case: Case, limits: Thresholds) -> bool:
    return case.answer(limits).meant == case.real


def _wrong_guess(case: Case, limits: Thresholds) -> bool:
    return case.answer(limits).meant not in (None, case.real)


def sweep(cases: list[Case]) -> None:
    for ecosystem in Ecosystem:
        reported = [case for case in cases if case.kind == "reported" and case.ecosystem is ecosystem]
        small = [c for c in cases if c.kind == "small" and c.ecosystem is ecosystem and c.state == "still there"]
        print(f"\n== {ecosystem}: top names compared, shortest name -> reported caught by name | small ones flagged")
        for imitated in (500, 1_000, 2_000, 5_000, 10_000):
            for shortest in (4, 5, 6, 7):
                limits = replace(Thresholds(), imitated=imitated, shortest=shortest)
                caught = share(reported, lambda case, limits=limits: case.name_alone(limits))  # type: ignore[misc]
                flagged = share(small, lambda case, limits=limits: _because(case, limits, "is close to"))  # type: ignore[misc]
                print(f"{imitated:6d} {shortest}   {caught} | {flagged}")
        for days in (7, 14, 30, 60, 90, 180):
            limits = replace(Thresholds(), new=timedelta(days=days))
            new = share(small, lambda case, limits=limits: _because(case, limits, "first published"))  # type: ignore[misc]
            print(f"new means under {days:3d} days: small ones flagged {new}")
        for downloads in (0, 50, 100, 500, 1_000, 10_000):
            limits = replace(Thresholds(), rarely_used=downloads)
            flagged = share(small, lambda case, limits=limits: _because(case, limits, "is close to"))  # type: ignore[misc]
            print(f"rarely used means under {downloads:5d} a week: small ones flagged as lookalikes {flagged}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sweep", action="store_true", help="try other thresholds, on the tuning half")
    parser.add_argument("--test", action="store_true", help="score the other half; once, after freezing")
    options = parser.parse_args()
    if options.sweep:
        sweep(read("tune"))
    else:
        report(read("test" if options.test else "tune"), Thresholds())
