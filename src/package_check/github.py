"""The answer the way GitHub Actions shows it: a note on the line that adds the package, and a table for the run."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from package_check.verdict import Verdict

_MOST_ROWS = 300


@dataclass(frozen=True, slots=True)
class Row:
    path: str
    line: int
    name: str
    verdict: Verdict
    reasons: tuple[str, ...]


def annotations(rows: Iterable[Row]) -> list[str]:
    return [
        f"::{'error' if row.verdict is Verdict.DO_NOT_INSTALL else 'warning'} "
        f"file={_escape(row.path, ':,')},line={row.line},title={_escape(f'{row.verdict.value}: {row.name}', ':,')}"
        f"::{_escape(' '.join(row.reasons))}"
        for row in rows
        if row.verdict is not Verdict.OK
    ]


def summary(rows: list[Row]) -> str:
    if not rows:
        return "### package-check\n\nNo new packages in this pull request.\n"
    lines = ["### package-check", "", "| Package | Answer | Why | File |", "|---|---|---|---|"]
    lines += [
        f"| {_plain(row.name)} | {row.verdict.value} | {_plain(' '.join(row.reasons))} | {_plain(row.path)} |"
        for row in rows[:_MOST_ROWS]
    ]
    if len(rows) > _MOST_ROWS:
        lines += ["", f"And {len(rows) - _MOST_ROWS} more, which are in the log."]
    return "\n".join(lines) + "\n"


def _escape(text: str, also: str = "") -> str:
    """GitHub's own rules for a workflow command, so a name can't end one and start another."""
    for letter in ("%", "\r", "\n", *also):
        text = text.replace(letter, f"%{ord(letter):02X}")
    return text


def _plain(text: str) -> str:
    """Every mark as an HTML entity, so nothing from a pull request turns into a link, a picture or a new row."""
    return re.sub(r"[^\w .-]", lambda found: f"&#{ord(found[0])};", text, flags=re.ASCII)
