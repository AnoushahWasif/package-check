"""Picks the packages to measure on, into benchmark/data/names.json. Names only: nothing is downloaded or installed.

    git clone --depth 1 --filter=blob:none --no-checkout https://github.com/ossf/malicious-packages \\
        benchmark/.work/malicious
    uv run python benchmark/names.py
"""

import hashlib
import io
import json
import re
import subprocess
import tarfile
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx

from package_check.names import Ecosystem, NotANameError, canonical
from package_check.popular import load

HERE = Path(__file__).parent
WORK = HERE / ".work"
SIZES = {"reported": 1000, "small": 500, "popular": 200, "made_up": 200}


def main() -> None:
    chosen = []
    for ecosystem in Ecosystem:
        reported = _reported(ecosystem)
        popular = load(ecosystem).ranks
        everything = _valid(ecosystem, _pypi_names() if ecosystem is Ecosystem.PYPI else _npm_names())
        made_up = {name: real for real in popular for name in _misremembered(real)}
        sets = {
            "reported": set(reported),
            "popular": set(popular),
            "small": everything - popular.keys() - reported.keys(),
            "made_up": _valid(ecosystem, made_up) - everything - reported.keys(),
        }
        for kind, names in sets.items():
            print(f"{ecosystem} {kind}: {SIZES[kind]} of {len(names)}")
            for name in sorted(names, key=lambda name: _hash(f"pick {ecosystem} {name}"))[: SIZES[kind]]:
                half = "tune" if _hash(f"half {ecosystem} {name}") % 2 else "test"
                row: dict[str, object] = {"set": kind, "half": half, "ecosystem": ecosystem, "name": name}
                if kind == "reported":
                    row["year"] = reported[name]
                if kind == "made_up":
                    row["real"] = made_up[name]
                chosen.append(row)
    lines = ",\n".join(json.dumps(row) for row in chosen)
    made = datetime.now(UTC).date()
    (HERE / "data").mkdir(exist_ok=True)
    text = f'{{"made": "{made}", "packages": [\n{lines}\n]}}\n'
    (HERE / "data" / "names.json").write_text(text, encoding="utf-8", newline="\n")


def _reported(ecosystem: Ecosystem) -> dict[str, int]:
    """Name to the year it was first reported, from the file names in ossf/malicious-packages."""
    folder = f"osv/malicious/{ecosystem}/"
    listed = subprocess.run(  # noqa: S603
        ["git", "-C", str(WORK / "malicious"), "ls-tree", "-r", "-z", "--name-only", "HEAD", folder],  # noqa: S607
        capture_output=True,
        check=True,
    ).stdout.decode()
    years: dict[str, int] = {}
    for path in listed.split("\0"):
        found = re.fullmatch(r"(.+)/MAL-(\d{4})-\d+\.json", path.removeprefix(folder))
        if found:
            try:
                name = canonical(ecosystem, found[1])
            except NotANameError:
                continue
            years[name] = min(int(found[2]), years.get(name, 9999))
    return years


def _pypi_names() -> Iterator[str]:
    accept = {"Accept": "application/vnd.pypi.simple.v1+json"}
    reply = httpx.get("https://pypi.org/simple/", headers=accept, timeout=120)
    reply.raise_for_status()
    return (project["name"] for project in reply.json()["projects"])


def _npm_names() -> Iterator[str]:
    """npm has no list of every name, so this is the one in the download-counts package, a few months old."""
    record = httpx.get("https://registry.npmjs.org/download-counts/latest", timeout=60).raise_for_status().json()
    archive = httpx.get(record["dist"]["tarball"], timeout=120).raise_for_status()
    with tarfile.open(fileobj=io.BytesIO(archive.content)) as tar:
        member = tar.extractfile("package/counts.json")
        if member is None:
            raise SystemExit("download-counts has changed its layout")
        counts: dict[str, int] = json.load(member)
        return iter(counts)


def _misremembered(name: str) -> Iterator[str]:
    """Ways to get a real name slightly wrong. One for each name, so no popular name counts twice."""
    words = re.split(r"[-_.]", name)
    way = _hash(f"way {name}") % 4
    if way == 0 and len(words) > 1:
        yield "-".join(reversed(words))
    elif way == 1:
        yield f"{name}-{('client', 'utils', 'helper', 'core', 'api')[_hash(name) % 5]}"
    elif way == 2 and len(words) > 1:
        yield "-".join(words[:-1])
    elif way == 3 and len(name) > 6:
        at = 1 + _hash(name) % (len(name) - 3)
        yield name[:at] + name[at + 2 :]


def _valid(ecosystem: Ecosystem, names: Iterable[str]) -> set[str]:
    kept = set()
    for name in names:
        try:
            kept.add(canonical(ecosystem, name))
        except NotANameError:
            continue
    return kept


def _hash(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8])


if __name__ == "__main__":
    main()
