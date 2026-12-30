from datetime import date

import pytest

from package_check.names import Ecosystem, canonical
from package_check.popular import Popular, load

NAMES = ["requests", "cross-env", "python-dateutil", "@types/node", "jellyfish", "chart.js", "rich", "@babel/core"]
KNOWN = Popular(date(2026, 12, 1), {name: rank for rank, name in enumerate(NAMES)})


@pytest.mark.parametrize(
    ("name", "real"),
    [
        ("requestss", "requests"),
        ("request", "requests"),
        ("reqests", "requests"),
        ("reqeusts", "requests"),
        ("requezts", "requests"),
        ("crossenv", "cross-env"),
        ("cross.env", "cross-env"),
        ("CrossEnv", "cross-env"),
        ("dateutil", "python-dateutil"),
        ("python-requests", "requests"),
        ("requests.js", "requests"),
        ("types-node", "@types/node"),
        ("typesnode", "@types/node"),
        ("@tyeps/node", "@types/node"),
        ("jellyfsih", "jellyfish"),
    ],
)
def test_mistaken_for(name: str, real: str) -> None:
    assert KNOWN.imitated_by(name, top=len(NAMES), shortest=5) == real


@pytest.mark.parametrize(
    "name",
    [
        "requests",
        "cross-env",
        "rqeuestss",
        "stseuqer",
        "requests-cache",
        "left-pad",
        # four letters is too short to say
        "rick",
        # nobody but the owner of @types can publish this
        "@types/nod",
        "@acme/requests",
        # nothing left once the filler is gone
        "python",
        "node-js",
        "~",
    ],
)
def test_not_mistaken(name: str) -> None:
    assert KNOWN.imitated_by(name, top=len(NAMES), shortest=5) is None


def test_only_the_most_used_are_worth_imitating() -> None:
    assert KNOWN.imitated_by("jelyfish", top=5, shortest=5) == "jellyfish"
    assert KNOWN.imitated_by("jelyfish", top=4, shortest=5) is None
    assert KNOWN.imitated_by("chartjs", top=5, shortest=5) is None


@pytest.mark.parametrize(
    ("name", "meant"),
    [
        ("@types/nod", "@types/node"),
        ("rihc", "rich"),
        ("requests-py", "requests"),
        ("jelly-fishes", "jellyfish"),
        ("quite-unlike-anything", None),
    ],
)
def test_closest(name: str, meant: str | None) -> None:
    assert KNOWN.closest(name) == meant


def test_npms_empty_placeholders_are_never_suggested() -> None:
    assert not {"fs", "http", "child_process"} & load(Ecosystem.NPM).ranks.keys()


@pytest.mark.parametrize(("ecosystem", "first"), [(Ecosystem.PYPI, "requests"), (Ecosystem.NPM, "react")])
def test_shipped_lists(ecosystem: Ecosystem, first: str) -> None:
    popular = load(ecosystem)
    assert popular.as_of >= date(2026, 11, 1)
    assert len(popular.ranks) == 10_000
    assert popular.ranks[first] < 1_000
    assert all(canonical(ecosystem, name) == name for name in popular.ranks)
