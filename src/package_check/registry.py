"""What PyPI and npm say about a package."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

from package_check.http import Http, SourceError
from package_check.names import Ecosystem, Package, is_version
from package_check.semver import NotARangeError, pick

# npm's full record is 32 MB for a package like next. It's only needed for the age, and age says nothing about a
# package this widely used.
WELL_USED = 100_000


@dataclass(frozen=True, slots=True)
class Registry:
    """Only facts, never the package's own words: a description or a deprecation note can say anything."""

    exists: bool
    # the version asked for, or the one a range would pick, or else the newest; None if there's nothing to install
    version: str | None = None
    # deprecated on npm, yanked on PyPI
    withdrawn: bool = False
    # None on npm if the package is well used
    first_published: datetime | None = None
    # npm only
    weekly_downloads: int | None = None


def look_up(http: Http, package: Package) -> Registry:
    """Raises SourceError."""
    return (_pypi if package.ecosystem is Ecosystem.PYPI else _npm)(http, package)


def _pypi(http: Http, package: Package) -> Registry:
    data = http.json(f"https://pypi.org/pypi/{quote(package.name, safe='')}/json")
    if data is None:
        return Registry(exists=False)
    releases = _dict(data, "releases")
    files = [_items(release) for release in releases.values()]
    published = [_time(file.get("upload_time_iso_8601")) for release in files for file in release]
    # a project page with no files left has nothing to install
    if not published:
        return Registry(exists=True)

    if package.wanted is not None:
        version = _in_range(package.wanted, releases)
    elif package.version is not None:
        version = _same(package.version, releases)
    else:
        version = _version(_dict(data, "info"), "version")
    chosen = _items(releases.get(version, [])) if version else []
    return Registry(
        exists=True,
        version=version if chosen else None,
        withdrawn=bool(chosen) and all(file.get("yanked") is True for file in chosen),
        first_published=min(published),
    )


def _npm(http: Http, package: Package) -> Registry:
    base = f"https://registry.npmjs.org/{quote(package.name, safe='@')}"
    latest = http.json(f"{base}/latest")
    if latest is None:
        # never published, or everything was unpublished; the full record is tiny either way
        full = http.json(base)
        return Registry(exists=False) if full is None else Registry(exists=True, first_published=_created(full))
    wanted = package.version
    if package.wanted is not None:
        wanted = _npm_range(http, base, package.wanted, _version(latest, "version"))
        chosen = http.json(f"{base}/{quote(wanted, safe='')}") if wanted else None
    else:
        chosen = latest if wanted is None else http.json(f"{base}/{quote(wanted, safe='')}")

    counts = http.json(f"https://api.npmjs.org/downloads/point/last-week/{quote(package.name, safe='@/')}")
    downloads = 0 if counts is None else counts.get("downloads")
    if not isinstance(downloads, int):
        raise SourceError("the reply had the wrong shape")
    created = None
    if downloads < WELL_USED:
        full = http.json(base)
        if full is None:
            raise SourceError("the registry contradicted itself")
        created = _created(full)
    return Registry(
        exists=True,
        version=_version(chosen, "version") if chosen else None,
        withdrawn=bool(chosen and chosen.get("deprecated")),
        first_published=created,
        weekly_downloads=downloads,
    )


def _in_range(wanted: str, releases: dict[str, Any]) -> str | None:
    """The newest version pip would pick. It may pick an older one if the newest needs another Python."""
    try:
        allowed = SpecifierSet(wanted)
    except InvalidSpecifier:
        raise SourceError("the version range can't be read") from None
    found: dict[Version, str] = {}
    for version, files in releases.items():
        try:
            # pip skips a version whose files were all yanked
            if any(file.get("yanked") is not True for file in _items(files)):
                found[Version(version)] = version
        except InvalidVersion:
            continue
    matching = list(allowed.filter(found))
    return found[max(matching)] if matching else None


def _npm_range(http: Http, base: str, wanted: str, latest: str) -> str | None:
    """The version npm would pick: the latest if it fits, then the highest that isn't deprecated."""
    try:
        if pick([latest], wanted):
            return latest
        is_range = True
    except NotARangeError:
        is_range = False
    # the short form of the record: 26 MB for next, which is why it's only asked for when it's needed
    record = http.json(base, accept="application/vnd.npm.install-v1+json")
    if record is None:
        raise SourceError("the registry contradicted itself")
    if not is_range:
        tags = _dict(record, "dist-tags")
        return _version(tags, wanted) if wanted in tags else None
    versions = _dict(record, "versions")
    current = [text for text, about in versions.items() if not (isinstance(about, dict) and about.get("deprecated"))]
    return pick(current, wanted) or pick(versions, wanted)


def _same(wanted: str, releases: dict[str, Any]) -> str | None:
    """PyPI's own spelling of a version: 1.0 and 1.0.0 are the same release."""
    if wanted in releases:
        return wanted
    for version in releases:
        try:
            if Version(version) == Version(wanted):
                return version
        except InvalidVersion:
            continue
    return None


def _created(full: dict[str, Any]) -> datetime:
    return _time(_dict(full, "time").get("created"))


def _time(value: object) -> datetime:
    try:
        parsed = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        parsed = None
    if parsed is None:
        raise SourceError("the reply had a bad date")
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _dict(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise SourceError("the reply had the wrong shape")
    return value


def _items(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise SourceError("the reply had the wrong shape")
    return value


def _version(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not is_version(value):
        raise SourceError("the reply had the wrong shape")
    return value
