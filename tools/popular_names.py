"""Rebuilds the popular names shipped in src/package_check/data: `uv run python tools/popular_names.py`."""

import io
import re
import tarfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from urllib.parse import quote

import httpx

from package_check.names import Ecosystem, NotANameError, canonical
from package_check.rules import PLACEHOLDER

DATA = Path(__file__).parents[1] / "src" / "package_check" / "data"
# also the most rows the ClickHouse account returns
HOW_MANY = 10_000


def pypi(http: httpx.Client) -> tuple[date, str, list[str]]:
    """Last month's downloads, from the public read-only account in ClickHouse's clickpy README."""
    month = (datetime.now(UTC).date().replace(day=1) - timedelta(days=1)).replace(day=1)
    query = (
        "SELECT project FROM pypi.pypi_downloads_per_month WHERE month = {month:Date} "
        "GROUP BY project ORDER BY sum(count) DESC, project LIMIT {limit:UInt32} FORMAT TSV"
    )
    reply = http.post(
        "https://sql-clickhouse.clickhouse.com/",
        params={"user": "demo", "param_month": month.isoformat(), "param_limit": HOW_MANY},
        content=query,
    )
    reply.raise_for_status()
    return month, "PyPI downloads that month, from ClickHouse's public PyPI dataset", reply.text.splitlines()


def npm(http: httpx.Client) -> tuple[date, str, list[str]]:
    reply = http.get("https://registry.npmjs.org/npm-high-impact")
    reply.raise_for_status()
    record = reply.json()
    version = record["dist-tags"]["latest"]
    archive = http.get(record["versions"][version]["dist"]["tarball"])
    archive.raise_for_status()
    with tarfile.open(fileobj=io.BytesIO(archive.content)) as tar:
        member = tar.extractfile("package/lib/top-download.js")
        if member is None:
            raise SystemExit("npm-high-impact has changed its layout")
        names = re.findall(r"^\s*'([^']+)',?$", member.read().decode(), re.MULTILINE)
    published = datetime.fromisoformat(record["time"][version]).date()
    names = without_placeholders(http, names[: HOW_MANY + 500])
    return published, f"npm downloads, from npm-high-impact {version} (MIT, see LICENSE-npm-high-impact)", names


def without_placeholders(http: httpx.Client, names: list[str]) -> list[str]:
    """fs and http are downloaded a lot by mistake, but npm holds them empty, so they're nobody's right answer."""
    reported = []
    for start in range(0, len(names), 1000):
        batch = names[start : start + 1000]
        queries = [{"package": {"name": name, "ecosystem": "npm"}} for name in batch]
        reply = http.post("https://api.osv.dev/v1/querybatch", json={"queries": queries})
        reply.raise_for_status()
        for name, result in zip(batch, reply.json()["results"], strict=True):
            if any(found["id"].startswith("MAL-") for found in result.get("vulns", [])):
                reported.append(name)
    empty = set()
    for name in reported:
        reply = http.get(f"https://registry.npmjs.org/{quote(name, safe='@')}/latest")
        if reply.status_code == httpx.codes.NOT_FOUND:
            empty.add(name)
            continue
        reply.raise_for_status()
        if PLACEHOLDER.fullmatch(reply.json()["version"]):
            empty.add(name)
    print(f"{len(reported)} names were ever reported, {len(empty)} are gone: {', '.join(sorted(empty))}")
    return [name for name in names if name not in empty]


def write(ecosystem: Ecosystem, as_of: date, source: str, names: list[str]) -> None:
    kept: dict[str, None] = {}
    for name in names:
        try:
            kept.setdefault(canonical(ecosystem, name))
        except NotANameError:
            print(f"skipped {name!r}")
    if len(kept) < HOW_MANY * 0.9:
        raise SystemExit(f"only {len(kept)} {ecosystem} names; nothing written")
    lines = [f"# {as_of} {source}. Most used first.", *list(kept)[:HOW_MANY]]
    (DATA / f"{ecosystem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{ecosystem}: {len(lines) - 1} names as of {as_of}")


if __name__ == "__main__":
    with httpx.Client(timeout=60) as client:
        write(Ecosystem.PYPI, *pypi(client))
        write(Ecosystem.NPM, *npm(client))
