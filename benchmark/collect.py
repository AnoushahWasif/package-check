"""Looks up every package in names.json once and saves the facts: `uv run python benchmark/collect.py`.

Takes a few minutes. Run it again to pick up where it stopped.
"""

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from package_check.cache import Cache
from package_check.facts import look_up
from package_check.http import Http
from package_check.names import Ecosystem, package

DATA = Path(__file__).parent / "data"
OUT = DATA / "facts.jsonl"


def main() -> None:
    packages = json.loads((DATA / "names.json").read_text(encoding="utf-8"))["packages"]
    done = {_key(json.loads(line)) for line in OUT.read_text(encoding="utf-8").splitlines()} if OUT.exists() else set()
    # a hijacked popular package can be in two sets
    left = {_key(row): row for row in packages if _key(row) not in done}.values()
    with Http() as http, ThreadPoolExecutor(6) as pool, OUT.open("a", encoding="utf-8", newline="\n") as out:
        for count, job in enumerate(as_completed([pool.submit(_facts, http, row) for row in left]), start=1):
            if result := job.result():
                out.write(json.dumps(result) + "\n")
            if count % 200 == 0:
                print(f"{count} of {len(left)}", flush=True)
    wanted = {_key(row) for row in packages}
    saved = {_key(row): row for row in map(json.loads, OUT.read_text(encoding="utf-8").splitlines())}
    found = [saved[key] for key in sorted(wanted & saved.keys())]
    OUT.write_text("".join(json.dumps(row) + "\n" for row in found), encoding="utf-8", newline="\n")
    print(f"{len(found)} of {len(wanted)} looked up")


def _key(row: dict[str, Any]) -> tuple[str, str]:
    return row["ecosystem"], row["name"]


def _facts(http: Http, row: dict[str, Any]) -> dict[str, Any] | None:
    facts = look_up(package(Ecosystem(row["ecosystem"]), row["name"]), http, Cache(":memory:"))
    if facts.registry is None or facts.advisories is None:
        return None  # a source was down; the next run asks again
    registry = asdict(facts.registry)
    published = facts.registry.first_published
    registry["first_published"] = published.isoformat(timespec="seconds") if published else None
    return {
        "ecosystem": row["ecosystem"],
        "name": row["name"],
        "asked": datetime.now(UTC).isoformat(timespec="seconds"),
        "registry": registry,
        "advisories": [asdict(advisory) for advisory in facts.advisories],
    }


if __name__ == "__main__":
    main()
