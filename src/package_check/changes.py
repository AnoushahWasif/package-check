"""The packages that changed files ask for, between two commits or two files."""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from package_check.commands import Install, Unchecked
from package_check.manifests import added, is_manifest, read_manifest
from package_check.names import Ecosystem, Package
from package_check.shell import UnreadableError


class GitError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Change:
    path: str
    new: str
    found: Install

    def line(self, item: Package | Unchecked) -> int:
        """Where the file asks for this, or 1."""
        if isinstance(item, Unchecked):
            pattern = re.escape(item.text)
        else:
            pattern = re.escape(item.name)
            if item.ecosystem is Ecosystem.PYPI:
                pattern = pattern.replace(r"\-", "[-_.]+")
            pattern = rf"(?<![\w.@/-]){pattern}(?![\w./-])"
        for number, line in enumerate(self.new.splitlines(), start=1):
            if re.search(pattern, line, re.IGNORECASE):
                return number
        return 1


def compare(path: str, old: str, new: str) -> Change:
    try:
        before = read_manifest(path, old) if old.strip() else Install()
    except UnreadableError:
        before = Install()
    try:
        found = added(before, read_manifest(path, new))
    except UnreadableError as error:
        found = Install([], [Unchecked(path, str(error))])
    return Change(path, new, found)


def since(repo: Path, base: str, head: str) -> list[Change]:
    """Every changed manifest. Reads what's committed, so a symlink in a pull request leads nowhere. Raises GitError."""
    commits = [
        _git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}").decode().strip()
        for name in (base, head)
    ]
    listed = _git(repo, "diff-tree", "-r", "-z", "--name-status", "--no-renames", *commits).split(b"\0")
    changes = []
    for status, name in zip(listed[::2], listed[1::2], strict=False):
        path = name.decode(errors="surrogateescape")
        if status != b"D" and is_manifest(path):
            old = "" if status == b"A" else _blob(repo, commits[0], path)
            changes.append(compare(path, old, _blob(repo, commits[1], path)))
    return changes


def _blob(repo: Path, commit: str, path: str) -> str:
    return _git(repo, "cat-file", "blob", f"{commit}:{path}").decode(errors="replace")


def _git(repo: Path, *arguments: str) -> bytes:
    try:
        done = subprocess.run(  # noqa: S603 - a list, so nothing goes through a shell
            ["git", "-C", str(repo), *arguments],  # noqa: S607
            capture_output=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise GitError("git didn't run") from None
    if done.returncode:
        raise GitError(f"git {arguments[0]} failed; is that commit here, and is this a git repository?")
    return done.stdout
