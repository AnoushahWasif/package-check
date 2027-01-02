"""npm's version ranges: which version `^4.0.0` would pick.

Follows npm's own semver package, and tests/test_semver.py holds answers taken from it.
"""

import re
from collections.abc import Collection, Iterable

type _Pre = tuple[tuple[int, int, str], ...]
type _Version = tuple[int, int, int, _Pre]
type _Test = tuple[str, _Version]

_ID = r"[0-9A-Za-z-]+"
_TAIL = rf"(?:-({_ID}(?:\.{_ID})*))?(?:\+{_ID}(?:\.{_ID})*)?"
_FULL = re.compile(rf"[v=\s]*(\d+)\.(\d+)\.(\d+){_TAIL}", re.ASCII)
_PART = re.compile(rf"[v=\s]*(\d+|[xX*])(?:\.(\d+|[xX*])(?:\.(\d+|[xX*]){_TAIL})?)?", re.ASCII)
_ANYTHING: _Test = (">=", (0, 0, 0, ()))
_NOTHING: _Test = ("<", (0, 0, 0, ((0, 0, ""),)))
_TESTS = {
    "<": lambda order: order < 0,
    "<=": lambda order: order <= 0,
    ">": lambda order: order > 0,
    ">=": lambda order: order >= 0,
    "=": lambda order: order == 0,
}


class NotARangeError(ValueError):
    pass


def pick(versions: Iterable[str], wanted: str) -> str | None:
    """The highest version in the range, or None. Raises NotARangeError."""
    sets = _read(wanted)
    parsed = [(version, text) for text in versions if (version := _version(text)) and _in_any(version, sets)]
    return max(parsed, key=lambda item: _key(item[0]))[1] if parsed else None


def _in_any(version: _Version, sets: Collection[list[_Test]]) -> bool:
    return any(_in(version, tests) for tests in sets)


def _in(version: _Version, tests: list[_Test]) -> bool:
    if not all(_TESTS[sign](_compare(version, limit)) for sign, limit in tests):
        return False
    # a prerelease only counts if the range names one of the same release, so ^1.0.0 never picks 1.5.0-beta
    return not version[3] or any(limit[3] and limit[:3] == version[:3] for _, limit in tests)


def _compare(a: _Version, b: _Version) -> int:
    return (_key(a) > _key(b)) - (_key(a) < _key(b))


def _key(version: _Version) -> tuple[int, int, int, bool, _Pre]:
    # 1.0.0-beta comes before 1.0.0
    return (*version[:3], not version[3], version[3])


def _version(text: str) -> _Version | None:
    found = _FULL.fullmatch(text.strip())
    return (int(found[1]), int(found[2]), int(found[3]), _pre(found[4])) if found else None


def _pre(text: str | None) -> _Pre:
    """Numbers sort before words, and by value."""
    parts = text.split(".") if text else []
    return tuple((0, int(part), "") if re.fullmatch(r"[0-9]+", part) else (1, 0, part) for part in parts)


def _read(wanted: str) -> list[list[_Test]]:
    sets = [_read_set(part.strip()) for part in wanted.split("||")]
    # npm reads `1.0.0-rc || *` as just `*`, which leaves the prerelease out
    return sets if all(sets) else [[]]


def _read_set(text: str) -> list[_Test]:
    # "1.2 - 2" is ">=1.2 <=2", and ">= 1.2" is one test, not two
    text = re.sub(r"^(\S+)\s+-\s+(\S+)$", r">=\1 <=\2", text)
    joined = re.sub(r"([<>=~^])\s+", r"\1", text)
    tests: list[_Test] = []
    for word in joined.split():
        found = re.match(r"(~>|[<>]=?|=|~|\^)?(.*)", word)
        tests += _expand(found[1] or "=", found[2]) if found else []
    return [test for test in tests if test != _ANYTHING]


def _expand(sign: str, text: str) -> list[_Test]:  # noqa: PLR0911 - one way out per kind of range
    """One word of a range, as plain comparisons."""
    found = _PART.fullmatch(text)
    if not found:
        raise NotARangeError
    numbers = [int(part) if part and part.isdigit() else None for part in found.groups()[:3]]
    given = numbers.index(None) if None in numbers else 3
    major, minor, patch = ((number or 0) if at < given else 0 for at, number in enumerate(numbers))
    low: _Version = (major, minor, patch, _pre(found[4]) if given == 3 else ())
    if given == 0:
        return [_NOTHING] if sign in "<>" else []
    after = _below(major + 1) if given == 1 else _below(major, minor + 1)
    match sign:
        case "^":
            if major or given == 1:
                return [(">=", low), _below(major + 1)]
            return [(">=", low), _below(0, minor + 1) if minor or given == 2 else _below(0, 0, patch + 1)]
        case "~" | "~>":
            return [(">=", low), after]
        case "=" if given < 3:
            return [(">=", low), after]
        case ">" if given < 3:
            return [(">=", (*after[1][:3], ()))]
        case "<=" if given < 3:
            return [after]
        case "<" if given < 3:
            return [_below(major, minor)]
    return [(sign, low)]


def _below(major: int, minor: int = 0, patch: int = 0) -> _Test:
    return "<", (major, minor, patch, ((0, 0, ""),))
