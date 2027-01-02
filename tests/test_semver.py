import json
from pathlib import Path

import pytest

from package_check.semver import NotARangeError, pick

VERSIONS = [
    "0.0.3",
    "0.1.0",
    "0.1.9",
    "1.0.0",
    "1.2.3",
    "1.10.0",
    "2.0.0-beta.2",
    "2.0.0-beta.10",
    "2.0.0",
    "3.0.0-rc.1",
]


@pytest.mark.parametrize(
    ("wanted", "version"),
    [
        ("^1.0.0", "1.10.0"),
        ("^0.1.0", "0.1.9"),
        ("^0.0.3", "0.0.3"),
        ("~1.2.0", "1.2.3"),
        ("1.x", "1.10.0"),
        (">= 1.2 < 2", "1.10.0"),
        ("1.0.0 - 1.9", "1.2.3"),
        ("0.0.3 || 0.1.0", "0.1.0"),
        ("*", "2.0.0"),
        ("", "2.0.0"),
        # a prerelease only if the range names one of the same release
        ("^2.0.0-beta.1", "2.0.0"),
        (">=2.0.0-beta.1 <2.0.0", "2.0.0-beta.10"),
        (">2.0.0", None),
        ("3.0.0-rc.1", "3.0.0-rc.1"),
        ("^9.0.0", None),
    ],
)
def test_pick(wanted: str, version: str | None) -> None:
    assert pick(VERSIONS, wanted) == version


def test_same_answers_as_npm() -> None:
    """Random ranges with the answers npm's own code gave; tools/semver_cases.js makes them."""
    cases = json.loads((Path(__file__).parent / "semver_cases.json").read_text(encoding="utf-8"))
    assert len(cases) >= 300
    assert [(wanted, pick(versions, wanted)) for wanted, versions, _ in cases] == [
        (wanted, answer) for wanted, _, answer in cases
    ]


@pytest.mark.parametrize("wanted", ["next", "1.2.3.4", "^1 || beta", "><1", "git+ssh://x"])
def test_not_a_range(wanted: str) -> None:
    with pytest.raises(NotARangeError):
        pick(VERSIONS, wanted)


def test_versions_that_arent_versions_are_skipped() -> None:
    assert pick(["1.0.0", "1.x", "", "latest"], "*") == "1.0.0"
