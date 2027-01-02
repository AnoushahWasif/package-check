"""The `package-check` command."""

import argparse
import json
import os
import sys
import traceback
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any, NoReturn

from package_check.cache import Cache
from package_check.changes import Change, GitError, compare, since
from package_check.check import check
from package_check.commands import Install, NotAnInstallError, Unchecked, read, read_spec
from package_check.github import Row, annotations, summary
from package_check.http import Http
from package_check.manifests import is_manifest
from package_check.names import Ecosystem, Package
from package_check.popular import load
from package_check.rules import Answer
from package_check.shell import UnreadableError
from package_check.verdict import Verdict, worst

EXIT = {Verdict.OK: 0, Verdict.DO_NOT_INSTALL: 1, Verdict.ASK_A_PERSON: 2, Verdict.COULD_NOT_CHECK: 3}
BAD_ARGUMENTS = 64
CRASHED = 70
_SITE = {Ecosystem.PYPI: "PyPI", Ecosystem.NPM: "npm"}


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse would exit with 2, which here means "ask a person"
        self.print_usage(sys.stderr)
        self.exit(BAD_ARGUMENTS, f"{self.prog}: {_printable(message)}\n")


def main(arguments: Sequence[str] | None = None, http: Http | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # a Windows console can't print every character, and failing to print must not lose the answer
        stream.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
    try:
        return _run(_parser().parse_args(arguments), http)
    except (NotAnInstallError, UnreadableError, GitError) as error:
        print(f"package-check: {_printable(str(error))}", file=sys.stderr)
        return BAD_ARGUMENTS
    except FileNotFoundError as error:
        print(f"package-check: no file called {_printable(str(error.filename))}", file=sys.stderr)
        return BAD_ARGUMENTS
    except Exception:
        # Python would exit with 1, which here means "do not install"
        traceback.print_exc()
        return CRASHED


def _parser() -> argparse.ArgumentParser:
    shared = _Parser(add_help=False)
    shared.add_argument("--json", action="store_true", help="print the answer as JSON")
    shared.add_argument("--no-cache", action="store_true", help="look everything up again")
    shared.add_argument(
        "--private",
        action="append",
        default=[],
        metavar="PREFIX",
        help="never send names that start with this; can be repeated, or set PACKAGE_CHECK_PRIVATE=one,two",
    )
    parser = _Parser(
        prog="package-check",
        description="Checks a PyPI or npm package before you install it.",
        epilog="exit codes: 0 ok, 1 do not install, 2 ask a person, 3 could not check, 64 wrong arguments, 70 crashed",
    )
    parser.add_argument("--version", action="version", version=f"package-check {version('package-check')}")
    kinds = parser.add_subparsers(dest="kind", required=True, metavar="pypi | npm | command | diff | changes")
    pypi = kinds.add_parser("pypi", parents=[shared], help="check PyPI packages")
    pypi.add_argument("packages", nargs="+", metavar="NAME", help="requests, or requests==2.32.0")
    npm = kinds.add_parser("npm", parents=[shared], help="check npm packages")
    npm.add_argument("packages", nargs="+", metavar="NAME", help="express, or express@5.0.0")
    command = kinds.add_parser("command", parents=[shared], help="check what an install command would add")
    command.add_argument("command", metavar="COMMAND", help='in quotes, such as "npm install express"; never run')
    diff = kinds.add_parser("diff", parents=[shared], help="check what a new version of a file adds")
    diff.add_argument("old", metavar="OLD", help="a requirements.txt, pyproject.toml or package.json")
    diff.add_argument("new", metavar="NEW", help="the same file after the change")
    changes = kinds.add_parser("changes", parents=[shared], help="check what the commits since BASE add")
    changes.add_argument("base", metavar="BASE", help="a commit or branch, such as main")
    changes.add_argument("head", metavar="HEAD", nargs="?", default="HEAD")
    changes.add_argument("--repo", default=".", metavar="FOLDER", help="the git repository, if it isn't this folder")
    changes.add_argument("--github", action="store_true", help="also write notes and a summary for GitHub Actions")
    return parser


def _run(options: argparse.Namespace, http: Http | None) -> int:
    changes = _changes(options)
    private = [*options.private, *os.environ.get("PACKAGE_CHECK_PRIVATE", "").split(",")]
    path = ":memory:" if options.no_cache else _cache_file()
    now = datetime.now(UTC)
    packages = list(dict.fromkeys(package for change in changes for package in change.found.packages))
    with http or Http() as session:
        found = check(packages, session, lambda: Cache(path), now, [prefix.strip() for prefix in private])
    answers = dict(zip(packages, found, strict=True))
    unread = [Verdict.COULD_NOT_CHECK for change in changes if change.found.unchecked]
    verdict = worst([answer.decision.verdict for answer in found] + unread)
    text = _as_json(verdict, changes, answers, now) if options.json else _as_text(changes, answers)
    if options.kind == "changes" and options.github:
        rows = _rows(changes, answers)
        text = "\n".join([text, *annotations(rows)])
        if file := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(file).open("a", encoding="utf-8", errors="backslashreplace") as page:
                page.write(summary(rows))
    try:
        print(text, flush=True)
    except OSError:
        # `| head` closed the pipe, which Windows calls an invalid argument; the exit code still has to be right
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return EXIT[verdict]


def _changes(options: argparse.Namespace) -> list[Change]:
    """What to check, by the file that asks for it; the path is empty if it was typed in."""
    match options.kind:
        case "command":
            return [Change("", "", read(options.command))]
        case "changes":
            return since(Path(options.repo), options.base, options.head)
        case "diff":
            old, new = (Path(name).read_text(encoding="utf-8", errors="replace") for name in (options.old, options.new))
            path = Path(options.new).as_posix()
            if not is_manifest(path):
                raise UnreadableError(f"{path} isn't a requirements.txt, pyproject.toml or package.json")
            return [compare(path, old, new)]
    return [Change("", "", _specs(Ecosystem(options.kind), options.packages))]


def _specs(ecosystem: Ecosystem, texts: list[str]) -> Install:
    results = list(dict.fromkeys(read_spec(ecosystem, text) for text in texts))
    return Install(
        [result for result in results if isinstance(result, Package)],
        [result for result in results if isinstance(result, Unchecked)],
    )


def _reasons(answer: Answer) -> list[str]:
    reasons = [finding.reason for finding in answer.decision.findings]
    if answer.meant and not any(f" {answer.meant}{end}" in reason for reason in reasons for end in ".,"):
        reasons.append(f"You probably meant {answer.meant}.")
    return reasons


def _rows(changes: list[Change], answers: dict[Package, Answer]) -> list[Row]:
    rows = []
    for change in changes:
        path = _printable(change.path)
        for package in change.found.packages:
            answer = answers[package]
            name, verdict = f"{_title(answer)}", answer.decision.verdict
            rows.append(Row(path, change.line(package), name, verdict, tuple(_reasons(answer))))
        for item in change.found.unchecked:
            reason = (_sentence(item.reason),)
            rows.append(Row(path, change.line(item), _printable(item.text), Verdict.COULD_NOT_CHECK, reason))
    return sorted(rows, key=lambda row: EXIT[row.verdict] or len(EXIT))


def _title(answer: Answer) -> str:
    name = " ".join(part for part in (answer.package.name, answer.version) if part)
    return f"{name} ({_SITE[answer.package.ecosystem]})"


def _as_text(changes: list[Change], answers: dict[Package, Answer]) -> str:
    width = max(len(verdict.value) for verdict in Verdict) + 2
    lines = []
    for change in changes:
        if change.path and (change.found.packages or change.found.unchecked):
            lines.append(f"In {_printable(change.path)}:")
        for package in change.found.packages:
            answer = answers[package]
            lines.append(f"{answer.decision.verdict.value:<{width}}{_title(answer)}")
            lines += [f"{'':<{width}}{reason}" for reason in _reasons(answer)]
        for item in change.found.unchecked:
            lines.append(f"{Verdict.COULD_NOT_CHECK.value:<{width}}{_printable(item.text)}")
            lines.append(f"{'':<{width}}{_sentence(item.reason)}")
    return "\n".join(lines or ["No new packages."])


def _as_json(verdict: Verdict, changes: list[Change], answers: dict[Package, Answer], now: datetime) -> str:
    packages: list[dict[str, Any]] = [
        {
            "file": change.path or None,
            "ecosystem": package.ecosystem,
            "name": package.name,
            "asked_for": package.version or package.wanted,
            "version": answers[package].version,
            "verdict": answers[package].decision.verdict.value,
            "reasons": [
                {"verdict": finding.verdict.value, "reason": finding.reason}
                for finding in answers[package].decision.findings
            ],
            "meant": answers[package].meant,
        }
        for change in changes
        for package in change.found.packages
    ]
    report = {
        "verdict": verdict.value,
        "checked_at": now.isoformat(timespec="seconds"),
        "popular_names_as_of": {ecosystem: load(ecosystem).as_of.isoformat() for ecosystem in Ecosystem},
        "packages": packages,
        "unchecked": [
            {"file": change.path or None, "text": item.text, "reason": item.reason}
            for change in changes
            for item in change.found.unchecked
        ],
    }
    return json.dumps(report, indent=2)


def _sentence(text: str) -> str:
    return f"{text[0].upper()}{text[1:]}."


def _printable(text: str) -> str:
    """Shows control characters instead of obeying them, so a command can't fake a line of the answer."""
    shown = "".join(letter if letter.isprintable() else repr(letter)[1:-1] for letter in text)
    # an old way to write a command in a GitHub log, which works anywhere in a line
    return shown.replace("##[", "# #[")


def _cache_file() -> Path:
    base = os.environ.get("LOCALAPPDATA" if sys.platform == "win32" else "XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "package-check" / "answers.sqlite3"
