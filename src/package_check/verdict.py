"""The answer to "should this be installed?", and how findings add up to one."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from enum import Enum, StrEnum


class Verdict(Enum):
    """Worst last. A person can settle an "ask"; nobody can act on "could not check" alone, so an ask outranks it."""

    OK = "ok"
    COULD_NOT_CHECK = "could not check"
    ASK_A_PERSON = "ask a person"
    DO_NOT_INSTALL = "do not install"


_ORDER = list(Verdict)


def worst(verdicts: Iterable[Verdict]) -> Verdict:
    return max(verdicts, key=_ORDER.index, default=Verdict.OK)


class Source(StrEnum):
    """Everything that has to answer before a package can be called ok."""

    REGISTRY = "the package registry"
    OSV = "the OSV database"


@dataclass(frozen=True, slots=True)
class Finding:
    verdict: Verdict
    reason: str

    def __post_init__(self) -> None:
        if not self.reason.strip():
            raise ValueError("a finding needs a reason")


@dataclass(frozen=True, slots=True)
class Decision:
    verdict: Verdict
    # worst first, so the reason for the verdict is the one read first
    findings: tuple[Finding, ...]


def decide(findings: Iterable[Finding], answered: Collection[Source]) -> Decision:
    """The worst finding wins. A source missing from `answered` is a finding of its own, so silence is never ok."""
    silent = [
        Finding(Verdict.COULD_NOT_CHECK, f"{source} didn't answer") for source in Source if source not in answered
    ]
    ranked = sorted([*findings, *silent], key=lambda finding: _ORDER.index(finding.verdict), reverse=True)
    return Decision(ranked[0].verdict if ranked else Verdict.OK, tuple(ranked))
