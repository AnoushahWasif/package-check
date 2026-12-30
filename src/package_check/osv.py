"""What the OSV database says about one version of a package."""

import re
from dataclasses import dataclass
from typing import Any

from package_check.http import Http, SourceError
from package_check.names import Ecosystem, canonical

URL = "https://api.osv.dev/v1/query"
MAX_PAGES = 20
_ECOSYSTEM = {Ecosystem.PYPI: "PyPI", Ecosystem.NPM: "npm"}


@dataclass(frozen=True, slots=True)
class Advisory:
    id: str
    malicious: bool
    # versions with a fix, one per affected line of releases
    fixed: tuple[str, ...] = ()


def look_up(http: Http, ecosystem: Ecosystem, name: str, version: str | None) -> list[Advisory]:
    """Raises SourceError.

    Leave `version` out only for a package that can't be installed any more. Without it OSV returns every advisory
    there has ever been, and a good package with one hijacked release would look malicious.
    """
    query: dict[str, Any] = {"package": {"name": name, "ecosystem": _ECOSYSTEM[ecosystem]}}
    if version is not None:
        query["version"] = version
    found: list[Advisory] = []
    for _ in range(MAX_PAGES):
        page = http.json(URL, query)
        if page is None:
            raise SourceError("HTTP 404")
        records = page.get("vulns", [])
        if not isinstance(records, list):
            raise SourceError("the reply had the wrong shape")
        found += [_advisory(record, ecosystem, name) for record in records if not _withdrawn(record)]
        token = page.get("next_page_token")
        if not token:
            return found
        query["page_token"] = token
    raise SourceError("the reply had too many pages")


def _withdrawn(record: object) -> bool:
    return isinstance(record, dict) and bool(record.get("withdrawn"))


def _advisory(record: object, ecosystem: Ecosystem, name: str) -> Advisory:
    try:
        if not isinstance(record, dict):
            raise TypeError
        identifier = record["id"]
        # ids are shown to people, so nothing but an id gets through
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:_-]{2,80}", identifier):
            raise SourceError("the reply had the wrong shape")
        aliases = record.get("aliases") or []
        weaknesses = (record.get("database_specific") or {}).get("cwe_ids") or []
        # OSV's own malware reports are MAL-...; GitHub files them under CWE-506, embedded malicious code
        malicious = any(i.startswith("MAL-") for i in [identifier, *aliases]) or "CWE-506" in weaknesses
        fixed = [
            event["fixed"]
            for affected in record.get("affected") or []
            if _is(affected.get("package") or {}, ecosystem, name)
            for versions in affected.get("ranges") or []
            if versions.get("type") != "GIT"
            for event in versions.get("events") or []
            if "fixed" in event
        ]
    except (AttributeError, KeyError, TypeError):
        raise SourceError("the reply had the wrong shape") from None
    safe = [version for version in fixed if isinstance(version, str) and re.fullmatch(r"[\w.+!-]{1,80}", version)]
    return Advisory(identifier, malicious, tuple(dict.fromkeys(safe)))


def _is(affected: dict[str, Any], ecosystem: Ecosystem, name: str) -> bool:
    try:
        return affected.get("ecosystem") == _ECOSYSTEM[ecosystem] and canonical(ecosystem, affected["name"]) == name
    except ValueError:
        return False
