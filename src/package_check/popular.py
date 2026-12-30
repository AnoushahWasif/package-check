"""The well-known names, and which of them a name could be mistaken for."""

import re
from dataclasses import dataclass, field
from datetime import date
from difflib import get_close_matches
from functools import cache
from importlib.resources import files
from itertools import islice

from package_check.names import Ecosystem

# Words people add to a name, or leave off, without meaning a different package.
_FILLER = {"python", "python3", "py", "py3", "node", "nodejs", "js", "npm"}


@dataclass(frozen=True, slots=True)
class Popular:
    as_of: date
    # name to rank, most used first
    ranks: dict[str, int]
    _squashed: dict[str, str] = field(init=False, repr=False, default_factory=dict)
    _cores: dict[str, str] = field(init=False, repr=False, default_factory=dict)

    def __post_init__(self) -> None:
        for name in self.ranks:
            self._squashed.setdefault(_squash(name), name)
            self._cores.setdefault(_core(name), name)

    def __contains__(self, name: str) -> bool:
        return name in self.ranks

    def imitated_by(self, name: str, top: int, shortest: int) -> str | None:
        """The name among the `top` most used that this one could be mistaken for."""
        if name in self:
            return None
        found = self._mistaken(name, top, shortest)
        # only the owner of a scope can publish in it, so @types/nod isn't somebody posing as @types/node
        return None if found and _scope(name) and _scope(name) == _scope(found) else found

    def closest(self, name: str) -> str | None:
        """The best guess at what somebody meant by a name that doesn't exist."""
        found = self._mistaken(name, len(self.ranks), 3)
        return found or next(iter(get_close_matches(name, self.ranks, n=1, cutoff=0.8)), None)

    def _mistaken(self, name: str, top: int, shortest: int) -> str | None:
        for key, known in ((_squash(name), self._squashed), (_core(name), self._cores)):
            found = known.get(key)
            if found and len(key) >= shortest and self.ranks[found] < top:
                return found
        if len(name) < shortest:
            return None
        return next((other for other in islice(self.ranks, top) if _one_slip(name, other)), None)


@cache
def load(ecosystem: Ecosystem) -> Popular:
    text = (files("package_check") / "data" / f"{ecosystem}.txt").read_text(encoding="utf-8")
    header, *names = text.splitlines()
    return Popular(date.fromisoformat(header.split()[1]), {name: rank for rank, name in enumerate(names)})


def _squash(name: str) -> str:
    return re.sub(r"[-_.~@/]", "", name).lower()


def _core(name: str) -> str:
    """python-requests and requests.js are both requests."""
    if _scope(name):
        return _squash(name)
    return "".join(word for word in re.split(r"[-_.~]", name.lower()) if word not in _FILLER)


def _scope(name: str) -> str:
    return name.partition("/")[0] if name.startswith("@") else ""


def _one_slip(a: str, b: str) -> bool:
    """One letter added, missing or wrong, or two neighbours swapped."""
    if abs(len(a) - len(b)) > 1:
        return False
    at = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    return (
        a[at + 1 :] == b[at + 1 :]
        or a[at:] == b[at + 1 :]
        or a[at + 1 :] == b[at:]
        or (a[at : at + 2] == b[at : at + 2][::-1] and a[at + 2 :] == b[at + 2 :])
    )
