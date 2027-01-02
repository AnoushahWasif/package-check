"""Everything known about one package, and which sources said it."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any

from package_check import osv, registry
from package_check.cache import Cache
from package_check.http import Http, SourceError
from package_check.names import Package
from package_check.osv import Advisory
from package_check.registry import Registry
from package_check.verdict import Source

DAY = timedelta(days=1)
# A name nobody owns can be registered by an attacker any minute, and a malware report can be corrected.
HOUR = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class Facts:
    package: Package
    # None if the source didn't answer; the reason is in `failures`
    registry: Registry | None
    advisories: tuple[Advisory, ...] | None
    failures: dict[Source, str] = field(default_factory=dict)

    @property
    def answered(self) -> frozenset[Source]:
        return frozenset(Source) - self.failures.keys()


def look_up(package: Package, http: Http, cache: Cache) -> Facts:
    """Never raises for a source that's down; that ends up in `failures`."""
    failures: dict[Source, str] = {}
    found: Registry | None = None
    advisories: tuple[Advisory, ...] | None = None
    try:
        found = _registry(package, http, cache)
    except SourceError as error:
        failures[Source.REGISTRY] = str(error)

    if found and found.exists and found.version is None and package.wanted is not None:
        # nothing in the range, so there's no version to ask about, and the package itself isn't gone
        return Facts(package, found, (), failures)
    gone = found is not None and not found.exists
    # any report about a package that's gone counts, whichever version it was
    version = None if gone else (found.version if found else None) or package.version
    if found is None and version is None:
        # without a version OSV can't tell a hijacked release from a bad package
        failures[Source.OSV] = "not asked, because the registry didn't say which version is newest"
        return Facts(package, found, advisories, failures)
    try:
        advisories = _advisories(package, version, http, cache)
    except SourceError as error:
        failures[Source.OSV] = str(error)
    return Facts(package, found, advisories, failures)


def _registry(package: Package, http: Http, cache: Cache) -> Registry:
    key = f"registry {package.ecosystem} {package.name} {package.version or package.wanted or ''}"
    stored = cache.get(key, lambda value: DAY if value["version"] else HOUR)
    if stored is not None:
        try:
            return _load_registry(stored)
        except (TypeError, ValueError):
            pass  # not something this wrote
    found = registry.look_up(http, package)
    value = asdict(found)
    value["first_published"] = found.first_published.isoformat() if found.first_published else None
    cache.put(key, value)
    return found


def _load_registry(stored: dict[str, Any]) -> Registry:
    published = stored.pop("first_published", None)
    found = Registry(**stored, first_published=datetime.fromisoformat(published) if published else None)
    if not isinstance(found.exists, bool) or not isinstance(found.version, str | None):
        raise TypeError
    if not isinstance(found.withdrawn, bool) or not isinstance(found.weekly_downloads, int | None):
        raise TypeError
    return found


def _advisories(package: Package, version: str | None, http: Http, cache: Cache) -> tuple[Advisory, ...]:
    key = f"osv {package.ecosystem} {package.name} {version or ''}"
    stored = cache.get(key, lambda value: HOUR if any(item["malicious"] for item in value) else DAY)
    if stored is not None:
        try:
            return tuple(Advisory(item["id"], item["malicious"], tuple(item["fixed"])) for item in stored)
        except (KeyError, TypeError):
            pass
    found = osv.look_up(http, package.ecosystem, package.name, version)
    cache.put(key, [asdict(advisory) for advisory in found])
    return tuple(found)
