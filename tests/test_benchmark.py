"""The saved benchmark data is what the published numbers come from, so it has to stay whole."""

import json
from collections import Counter
from pathlib import Path

DATA = Path(__file__).parents[1] / "benchmark" / "data"
PACKAGES = json.loads((DATA / "names.json").read_text(encoding="utf-8"))["packages"]


def test_every_package_has_its_facts() -> None:
    lines = (DATA / "facts.jsonl").read_text(encoding="utf-8").splitlines()
    facts = [(row["ecosystem"], row["name"]) for row in map(json.loads, lines)]
    assert len(facts) == len(set(facts))
    assert set(facts) == {(row["ecosystem"], row["name"]) for row in PACKAGES}


def test_no_package_is_in_both_halves() -> None:
    halves = Counter(key for key, _ in {((row["ecosystem"], row["name"]), row["half"]) for row in PACKAGES})
    assert max(halves.values()) == 1


def test_the_sets_are_the_size_they_claim() -> None:
    sizes = Counter((row["ecosystem"], row["set"]) for row in PACKAGES)
    for ecosystem in ("pypi", "npm"):
        assert [sizes[ecosystem, kind] for kind in ("reported", "small", "popular", "made_up")] == [1000, 500, 200, 200]
