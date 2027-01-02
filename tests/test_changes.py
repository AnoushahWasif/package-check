import subprocess
from pathlib import Path

import pytest

from package_check.changes import GitError, compare, since


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "--quiet", "--initial-branch=main")
    commit(tmp_path, {"requirements.txt": "a\nb\n", "gone/package.json": "{}", "notes.txt": "x"})
    return tmp_path


def git(repo: Path, *arguments: str) -> None:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/nowhere"]
    subprocess.run(["git", "-C", str(repo), *who, *arguments], check=True, capture_output=True)  # noqa: S603, S607


def commit(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8", newline="\n")
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", "change")


def test_since(repo: Path) -> None:
    (repo / "gone/package.json").unlink()
    web = '{"dependencies": {"express": "^5.0.0"}}'
    commit(
        repo, {"requirements.txt": "a\nb\nc\n", "wéb/package.json": web, "notes.txt": "y", "requirements/new.txt": "d"}
    )
    (repo / "requirements.txt").write_text("not-committed", encoding="utf-8")
    changes = since(repo, "HEAD~1", "HEAD")
    assert {change.path: [each.name for each in change.found.packages] for change in changes} == {
        "requirements.txt": ["c"],
        "requirements/new.txt": ["d"],
        "wéb/package.json": ["express"],
    }


def test_nothing_changed(repo: Path) -> None:
    assert since(repo, "HEAD", "HEAD") == []


@pytest.mark.parametrize("base", ["nope", "--help", "-h", "HEAD~9", "HEAD:notes.txt", ""])
def test_a_commit_that_isnt_one(repo: Path, base: str) -> None:
    with pytest.raises(GitError):
        since(repo, base, "HEAD")


def test_not_a_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(GitError, match="is this a git repository"):
        since(tmp_path, "HEAD", "HEAD")


def test_git_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_git(*_: object, **__: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", no_git)
    with pytest.raises(GitError, match="didn't run"):
        since(tmp_path, "HEAD", "HEAD")


def test_a_broken_file_is_reported_and_a_broken_old_one_hides_nothing() -> None:
    broken = compare("web/package.json", "{}", "{")
    assert [(item.text, item.reason) for item in broken.found.unchecked] == [
        ("web/package.json", "package.json can't be read")
    ]
    mended = compare("package.json", "{", '{"dependencies": {"a": "1.0.0"}}')
    assert [package.name for package in mended.found.packages] == ["a"]


def test_lines() -> None:
    text = "# my-tool-extra\nother-my-tool\nMy_Tool==1.0\n-r more.txt\n"
    change = compare("requirements.txt", "", text)
    lines = {package.name: change.line(package) for package in change.found.packages}
    assert lines == {"other-my-tool": 2, "my-tool": 3}
    assert change.line(change.found.unchecked[0]) == 4
    assert compare("package.json", "", "{").line(change.found.packages[0]) == 1
