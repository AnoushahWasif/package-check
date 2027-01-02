"""Package names: what counts as one, and when two spellings are the same package."""

import re
from dataclasses import dataclass
from enum import StrEnum

# npm's own limit. PyPI doesn't publish one, and no real name gets near it.
MAX_LENGTH = 214

# Spelled out instead of using re.IGNORECASE, which also lets in letters like the Kelvin sign.
_PYPI = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?")
_NPM = re.compile(r"(@[A-Za-z0-9~-][A-Za-z0-9._~-]*/)?[A-Za-z0-9~][A-Za-z0-9._~-]*")
# Versions end up in what people read, so nothing but a version gets through.
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+!~_-]{0,99}")
_WANTED = re.compile(r"[A-Za-z0-9.+!~_<>=^*|, -]{1,200}")
_NPM_RESERVED = {"node_modules", "favicon.ico"}


class Ecosystem(StrEnum):
    PYPI = "pypi"
    NPM = "npm"


class NotANameError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Package:
    """Build it with `package`, so the name is always checked."""

    ecosystem: Ecosystem
    name: str
    # only an exact version; None for a range, a tag or nothing
    version: str | None = None
    # the range or tag asked for instead, such as <2, ^4.0.0 or next
    wanted: str | None = None


def canonical(ecosystem: Ecosystem, name: str) -> str:
    """The one spelling the registry files this package under. Raises NotANameError."""
    pattern = _PYPI if ecosystem is Ecosystem.PYPI else _NPM
    if len(name) > MAX_LENGTH or not pattern.fullmatch(name):
        raise NotANameError(f"not a {ecosystem} package name: {name[:80]!r}")
    if ecosystem is Ecosystem.PYPI:
        return re.sub(r"[-_.]+", "-", name).lower()
    if name.lower() in _NPM_RESERVED:
        raise NotANameError(f"npm reserves this name: {name!r}")
    # New npm names are lower case, but old ones like JSONStream and jsonstream are two different packages.
    return name


def is_version(text: str) -> bool:
    return bool(_VERSION.fullmatch(text))


def package(ecosystem: Ecosystem, name: str, version: str | None = None, wanted: str | None = None) -> Package:
    if version is not None and not is_version(version):
        raise NotANameError(f"not a version: {version[:80]!r}")
    if wanted is not None and not _WANTED.fullmatch(wanted):
        raise NotANameError(f"not a version range: {wanted[:80]!r}")
    return Package(ecosystem, canonical(ecosystem, name), version, wanted)
