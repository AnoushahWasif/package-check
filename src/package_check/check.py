"""Looks packages up and judges them, several at a time."""

import re
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from package_check.cache import Cache
from package_check.facts import look_up
from package_check.http import Http
from package_check.names import Ecosystem, Package
from package_check.popular import load
from package_check.rules import Answer, judge
from package_check.verdict import Decision, Finding, Verdict

# enough to be quick on a long list, few enough to be polite to the registries
_AT_ONCE = 6


def check(
    packages: Sequence[Package],
    http: Http,
    open_cache: Callable[[], Cache],
    now: datetime,
    private: Iterable[str] = (),
) -> list[Answer]:
    """One answer for each package, in the same order. Names starting with a `private` prefix are never sent."""
    prefixes = [prefix for prefix in private if prefix]

    def one(package: Package) -> Answer:
        if any(_starts_with(package, prefix) for prefix in prefixes):
            reason = "The name is marked as private, so it wasn't looked up."
            return Answer(package, Decision(Verdict.COULD_NOT_CHECK, (Finding(Verdict.COULD_NOT_CHECK, reason),)))
        # SQLite connections belong to one thread
        cache = open_cache()
        try:
            facts = look_up(package, http, cache)
        finally:
            cache.close()
        return judge(facts, load(package.ecosystem), now)

    with ThreadPoolExecutor(_AT_ONCE) as pool:
        return list(pool.map(one, packages))


def _starts_with(package: Package, prefix: str) -> bool:
    if package.ecosystem is Ecosystem.PYPI:
        # the way PyPI spells names, so Acme_ covers acme-tools
        prefix = re.sub(r"[-_.]+", "-", prefix)
    return package.name.lower().startswith(prefix.lower())
