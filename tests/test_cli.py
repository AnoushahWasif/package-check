import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from package_check import cli
from package_check.cli import main
from tests.fake import OSV, Web, npm, pypi, pypi_url

MALWARE = {"vulns": [{"id": "MAL-2025-1"}]}


@pytest.fixture(autouse=True)
def _own_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.delenv("PACKAGE_CHECK_PRIVATE", raising=False)


def web(**osv: object) -> Web:
    return Web({pypi_url("requests"): pypi(), **npm("express", 5_000_000), **npm("exprss", 5), OSV: osv})


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        (["pypi", "requests"], 0),
        (["pypi", "reqeusts"], 1),
        (["npm", "exprss"], 2),
        (["pypi", "./folder"], 3),
        # the worst one counts, wherever it is
        (["npm", "nobody-has-this", "exprss", "express"], 1),
        (["npm", "express", "user/repo", "exprss"], 2),
        (["command", "npm install express"], 0),
        (["command", "npm install express && npx cowsay"], 3),
        (["command", "ls"], 64),
        (["command", "npm install 'express"], 64),
    ],
)
def test_exit_codes(arguments: list[str], code: int) -> None:
    assert main(arguments, web().http) == code


def test_malware_and_a_source_thats_down() -> None:
    assert main(["pypi", "requests"], web(**MALWARE).http) == 1
    down = Web({pypi_url("requests"): pypi(), OSV: 503})
    assert main(["pypi", "--no-cache", "requests"], down.http) == 3


@pytest.mark.parametrize("arguments", [[], ["pypi"], ["maven", "x"], ["pypi", "--nope", "x"], ["command", "a", "b"]])
def test_wrong_arguments_dont_look_like_a_verdict(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(arguments)
    assert stopped.value.code == 64


def test_a_crash_doesnt_look_like_a_verdict(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("a bug")

    monkeypatch.setattr(cli, "check", broken)
    assert main(["pypi", "requests"], web().http) == 70
    shown = capsys.readouterr()
    assert shown.out == ""
    assert "a bug" in shown.err


def test_text(capsys: pytest.CaptureFixture[str]) -> None:
    main(["npm", "exprss", "express@1.0.0", "user/repo"], web().http)
    assert capsys.readouterr().out.splitlines() == [
        "ask a person     exprss 2.0.0 (npm)",
        "                 The name is close to express, and this one is rarely used.",
        "ok               express 1.0.0 (npm)",
        "could not check  user/repo",
        "                 Installs from a link or a folder, not the registry.",
    ]


def test_text_names_the_real_one_if_no_reason_does(capsys: pytest.CaptureFixture[str]) -> None:
    fake = Web({**npm("crossenv", 5_000, version="0.0.2-security"), OSV: {}})
    main(["npm", "crossenv"], fake.http)
    assert capsys.readouterr().out.splitlines()[-1].strip() == "You probably meant cross-env."


def test_json(capsys: pytest.CaptureFixture[str]) -> None:
    main(["command", "--json", "npm install exprss user/repo"], web().http)
    report = json.loads(capsys.readouterr().out)
    assert report["verdict"] == "ask a person"
    assert report["checked_at"].endswith("+00:00")
    assert report["popular_names_as_of"].keys() == {"pypi", "npm"}
    [found] = report["packages"]
    assert (found["ecosystem"], found["name"], found["version"], found["meant"]) == (
        "npm",
        "exprss",
        "2.0.0",
        "express",
    )
    assert found["reasons"][0]["verdict"] == "ask a person"
    assert report["unchecked"][0]["text"] == "user/repo"


def test_the_same_package_twice_is_one_answer(capsys: pytest.CaptureFixture[str]) -> None:
    main(["pypi", "requests", "Requests"], web().http)
    assert len(capsys.readouterr().out.splitlines()) == 1


@pytest.mark.parametrize("arguments", [["pypi", "\x1b[2Kx"], ["command", "pip install '\x1b[2Kx\nok  y'"]])
def test_control_characters_are_shown_not_obeyed(arguments: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    main(arguments, web().http)
    shown = capsys.readouterr().out
    assert "\x1b" not in shown
    assert not any(line.startswith("ok") for line in shown.splitlines())


def test_private_prefixes_from_the_option_and_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PACKAGE_CHECK_PRIVATE", "acme, , internal-")
    fake = web()
    assert main(["pypi", "--private", "secret", "acme-a", "internal-b", "secret-c"], fake.http) == 3
    assert fake.asked == []


def test_the_cache_is_used_unless_told_not_to() -> None:
    first, second, third = web(), web(), web()
    main(["pypi", "requests"], first.http)
    main(["pypi", "requests"], second.http)
    main(["pypi", "--no-cache", "requests"], third.http)
    assert [len(fake.asked) for fake in (first, second, third)] == [2, 0, 2]


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8"])
def test_as_a_real_program(encoding: str) -> None:
    """An old Windows console can't print a tick."""
    code = "import sys; from package_check.cli import main; sys.exit(main(['pypi', './\u2713']))"
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-X", "utf8=0", "-c", code],
        capture_output=True,
        check=False,
        env={**os.environ, "PYTHONIOENCODING": encoding},
    )
    assert done.returncode == 3
    assert (b"\\u2713" if encoding == "cp1252" else "\u2713".encode()) in done.stdout


def test_a_pipe_closed_early_keeps_the_exit_code() -> None:
    code = "import sys; from package_check.cli import main; sys.stdin.read(); sys.exit(main(['pypi', './x']))"
    with subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=dict(os.environ),
    ) as program:
        assert program.stdin
        assert program.stdout
        assert program.stderr
        program.stdout.close()
        program.stdin.close()
        errors = program.stderr.read()
    assert program.returncode == 3
    assert errors == b""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    def git(*arguments: str) -> None:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/nowhere"]
        subprocess.run(["git", "-C", str(folder), *who, *arguments], check=True, capture_output=True)  # noqa: S603, S607

    folder = tmp_path / "repo"
    folder.mkdir()
    git("init", "--quiet")
    for text in ("requests\n", "requests\nexprss\nreqeusts\n-r ##[error]x.txt\n"):
        (folder / "requirements.txt").write_text(text, encoding="utf-8")
        (folder / "package.json").write_text("{}" if text == "requests\n" else '{"dependencies":{"express":"*"}}')
        git("add", "-A")
        git("commit", "--quiet", "-m", "x")
    return folder


def test_changes_for_github(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    page = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(page))
    assert main(["changes", "--github", "--repo", str(repo), "HEAD~1"], web().http) == 1
    shown = capsys.readouterr().out
    assert "In package.json:\nok               express 2.0.0 (npm)\nIn requirements.txt:\n" in shown
    assert "::error file=requirements.txt,line=3,title=do not install%3A reqeusts (PyPI)::PyPI has no package" in shown
    assert "::warning file=requirements.txt,line=4,title=could not check" in shown
    assert "##[" not in shown
    assert "| reqeusts &#40;PyPI&#41; | do not install |" in page.read_text(encoding="utf-8")


def test_changes_without_any(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["changes", "--repo", str(repo), "HEAD"], web().http) == 0
    assert capsys.readouterr().out == "No new packages.\n"


def test_changes_since_nowhere(repo: Path) -> None:
    assert main(["changes", "--repo", str(repo), "nope"], web().http) == 64


def test_diff(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    old, new = tmp_path / "old.json", tmp_path / "package.json"
    old.write_text('{"dependencies": {"express": "*"}}')
    new.write_text('{"dependencies": {"express": "*", "exprss": "1.0.0"}}')
    assert main(["diff", "--json", str(old), str(new)], web().http) == 2
    [found] = json.loads(capsys.readouterr().out)["packages"]
    assert found["file"].endswith("package.json")
    assert (found["name"], found["asked_for"], found["version"]) == ("exprss", "1.0.0", "1.0.0")
    assert main(["diff", str(new), str(old)], web().http) == 64
    assert main(["diff", str(tmp_path / "nope.json"), str(new)], web().http) == 64
