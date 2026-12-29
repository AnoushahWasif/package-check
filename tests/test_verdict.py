import pytest

from package_check.verdict import Finding, Source, Verdict, decide

ALL = frozenset(Source)
OK = Finding(Verdict.OK, "published in 2011")
ASK = Finding(Verdict.ASK_A_PERSON, "first published 2 days ago")
STOP = Finding(Verdict.DO_NOT_INSTALL, "listed as malicious")


def test_ok_when_every_source_answered_and_nothing_was_found() -> None:
    decision = decide([], ALL)
    assert decision.verdict is Verdict.OK
    assert decision.findings == ()


@pytest.mark.parametrize("silent", list(Source))
@pytest.mark.parametrize("findings", [[], [OK]])
def test_never_ok_when_a_source_is_silent(silent: Source, findings: list[Finding]) -> None:
    decision = decide(findings, ALL - {silent})
    assert decision.verdict is Verdict.COULD_NOT_CHECK
    assert silent.value in decision.findings[0].reason


def test_every_silent_source_is_named() -> None:
    reasons = " ".join(finding.reason for finding in decide([], []).findings)
    assert all(source.value in reasons for source in Source)


def test_the_worst_finding_wins_whatever_the_order() -> None:
    for findings in ([OK, ASK, STOP], [STOP, ASK, OK], [ASK, STOP, OK]):
        decision = decide(findings, ALL)
        assert decision.verdict is Verdict.DO_NOT_INSTALL
        assert decision.findings == (STOP, ASK, OK)


@pytest.mark.parametrize("finding", [ASK, STOP])
def test_a_silent_source_doesnt_hide_a_worse_finding(finding: Finding) -> None:
    decision = decide([finding], [Source.REGISTRY])
    assert decision.verdict is finding.verdict
    assert decision.findings[0] == finding
    assert decision.findings[-1].verdict is Verdict.COULD_NOT_CHECK


def test_findings_that_tie_keep_their_order() -> None:
    other = Finding(Verdict.ASK_A_PERSON, "deprecated")
    assert decide([ASK, other], ALL).findings == (ASK, other)


@pytest.mark.parametrize("reason", ["", "  \n"])
def test_a_finding_needs_a_reason(reason: str) -> None:
    with pytest.raises(ValueError, match="needs a reason"):
        Finding(Verdict.OK, reason)
