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
from package_check.check import check
from package_check.commands import Install, NotAnInstallError, Unchecked, read, read_spec
from package_check.http import Http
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
    except (NotAnInstallError, UnreadableError) as error:
        print(f"package-check: {_printable(str(error))}", file=sys.stderr)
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
    kinds = parser.add_subparsers(dest="kind", required=True, metavar="pypi | npm | command")
    pypi = kinds.add_parser("pypi", parents=[shared], help="check PyPI packages")
    pypi.add_argument("packages", nargs="+", metavar="NAME", help="requests, or requests==2.32.0")
    npm = kinds.add_parser("npm", parents=[shared], help="check npm packages")
    npm.add_argument("packages", nargs="+", metavar="NAME", help="express, or express@5.0.0")
    command = kinds.add_parser("command", parents=[shared], help="check what an install command would add")
    command.add_argument("command", metavar="COMMAND", help='in quotes, such as "npm install express"; never run')
    return parser


def _run(options: argparse.Namespace, http: Http | None) -> int:
    asked = read(options.command) if options.kind == "command" else _specs(Ecosystem(options.kind), options.packages)
    private = [*options.private, *os.environ.get("PACKAGE_CHECK_PRIVATE", "").split(",")]
    path = ":memory:" if options.no_cache else _cache_file()
    now = datetime.now(UTC)
    with http or Http() as session:
        answers = check(asked.packages, session, lambda: Cache(path), now, [prefix.strip() for prefix in private])
    unread = [Verdict.COULD_NOT_CHECK] if asked.unchecked else []
    verdict = worst([answer.decision.verdict for answer in answers] + unread)
    text = _as_json(verdict, answers, asked.unchecked, now) if options.json else _as_text(answers, asked.unchecked)
    try:
        print(text, flush=True)
    except OSError:
        # `| head` closed the pipe, which Windows calls an invalid argument; the exit code still has to be right
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return EXIT[verdict]


def _specs(ecosystem: Ecosystem, texts: list[str]) -> Install:
    results = list(dict.fromkeys(read_spec(ecosystem, text) for text in texts))
    return Install(
        [result for result in results if isinstance(result, Package)],
        [result for result in results if isinstance(result, Unchecked)],
    )


def _as_text(answers: list[Answer], unchecked: list[Unchecked]) -> str:
    width = max(len(verdict.value) for verdict in Verdict) + 2
    lines = []
    for answer in answers:
        name = " ".join(part for part in (answer.package.name, answer.version) if part)
        lines.append(f"{answer.decision.verdict.value:<{width}}{name} ({_SITE[answer.package.ecosystem]})")
        reasons = [finding.reason for finding in answer.decision.findings]
        if answer.meant and not any(f" {answer.meant}{end}" in reason for reason in reasons for end in ".,"):
            reasons.append(f"You probably meant {answer.meant}.")
        lines += [f"{'':<{width}}{reason}" for reason in reasons]
    for item in unchecked:
        lines += [
            f"{Verdict.COULD_NOT_CHECK.value:<{width}}{_printable(item.text)}",
            f"{'':<{width}}{_sentence(item.reason)}",
        ]
    return "\n".join(lines)


def _as_json(verdict: Verdict, answers: list[Answer], unchecked: list[Unchecked], now: datetime) -> str:
    packages: list[dict[str, Any]] = [
        {
            "ecosystem": answer.package.ecosystem,
            "name": answer.package.name,
            "version": answer.version,
            "verdict": answer.decision.verdict.value,
            "reasons": [
                {"verdict": finding.verdict.value, "reason": finding.reason} for finding in answer.decision.findings
            ],
            "meant": answer.meant,
        }
        for answer in answers
    ]
    report = {
        "verdict": verdict.value,
        "checked_at": now.isoformat(timespec="seconds"),
        "popular_names_as_of": {ecosystem: load(ecosystem).as_of.isoformat() for ecosystem in Ecosystem},
        "packages": packages,
        "unchecked": [{"text": item.text, "reason": item.reason} for item in unchecked],
    }
    return json.dumps(report, indent=2)


def _sentence(text: str) -> str:
    return f"{text[0].upper()}{text[1:]}."


def _printable(text: str) -> str:
    """Shows control characters instead of obeying them, so a command can't fake a line of the answer."""
    return "".join(letter if letter.isprintable() else repr(letter)[1:-1] for letter in text)


def _cache_file() -> Path:
    base = os.environ.get("LOCALAPPDATA" if sys.platform == "win32" else "XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "package-check" / "answers.sqlite3"
