import pytest

from package_check.commands import CANT_READ, FROM_FILE, FROM_SOURCE, OTHER_REGISTRY, RUNS_IT, NotAnInstallError, read
from package_check.names import Ecosystem, Package

PYPI, NPM = Ecosystem.PYPI, Ecosystem.NPM


@pytest.mark.parametrize(
    ("command", "names"),
    [
        ("pip install requests", ["requests"]),
        ("pip3.12 install Flask_Login", ["flask-login"]),
        ("python -m pip install a b", ["a", "b"]),
        ("python3 -I -m pip install a", ["a"]),
        ("pip download a", ["a"]),
        ("pip wheel a", ["a"]),
        (".venv/bin/pip install a", ["a"]),
        ("'C:\\Python\\Scripts\\pip.exe' install a", ["a"]),
        ("sudo -H PIP_NO_INPUT=1 pip install a", ["a"]),
        ("uv add a --group dev b", ["a", "b"]),
        ("uv pip install -c limits.txt a", ["a"]),
        ("pip --proxy http://p install a", ["a"]),
        ("pip install -Uq a", ["a"]),
        ("pip install -t vendor a --timeout=5 b", ["a", "b"]),
        ("pip install -- a", ["a"]),
        ("pip install 'requests[socks]' 'b>=1,<2; python_version<\"3.13\"'", ["requests", "b"]),
        ("pip install a a A", ["a"]),
    ],
)
def test_python_tools(command: str, names: list[str]) -> None:
    found = read(command)
    assert [(each.ecosystem, each.name) for each in found.packages] == [(PYPI, name) for name in names]
    assert found.unchecked == []


@pytest.mark.parametrize(
    ("command", "names"),
    [
        ("npm install left-pad", ["left-pad"]),
        ("npm i -D @types/node typescript", ["@types/node", "typescript"]),
        ("npm --prefix web install a", ["a"]),
        ("npm install -w api a", ["a"]),
        ("pnpm add -w a", ["a"]),
        ("yarn add a", ["a"]),
        ("yarn global add a", ["a"]),
        ("yarn workspace web add a", ["a"]),
        ("bun a a", ["a"]),
        ("npm i alias@npm:real@^2", ["real"]),
        ("npm i @me/alias@npm:@you/real", ["@you/real"]),
        ("npm i a@latest b@^1.2.0", ["a", "b"]),
    ],
)
def test_javascript_tools(command: str, names: list[str]) -> None:
    found = read(command)
    assert [(each.ecosystem, each.name) for each in found.packages] == [(NPM, name) for name in names]
    assert found.unchecked == []


@pytest.mark.parametrize(
    ("command", "version", "wanted"),
    [
        ("pip install a==1.2.3", "1.2.3", None),
        ("pip install 'a == 1.2.3'", "1.2.3", None),
        ("pip install 'a==1.*'", None, "==1.*"),
        ("pip install 'a~=1.2'", None, "~=1.2"),
        ("pip install 'a<2'", None, "<2"),
        ("pip install a", None, None),
        ("npm i a@1.2.3", "1.2.3", None),
        ("npm i a@v1.2.3-beta.1", "1.2.3-beta.1", None),
        ("npm i @s/a@1.2.3", "1.2.3", None),
        ("npm i a@1", None, "1"),
        ("npm i 'a@>=1.2.3 <2 || 3.x'", None, ">=1.2.3 <2 || 3.x"),
        ("npm i a@next", None, "next"),
        ("npm i a a@latest 'a@*' a@", None, None),
    ],
)
def test_versions_and_ranges(command: str, version: str | None, wanted: str | None) -> None:
    assert [(found.version, found.wanted) for found in read(command).packages] == [(version, wanted)]


def test_a_range_that_cant_be_one() -> None:
    [found] = read("npm i 'a@^1\x1b[2K'").unchecked
    assert found.reason == "not a package name"


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        ("pip install -r requirements.txt", FROM_FILE),
        ("pip install -Ur requirements.txt", FROM_FILE),
        ("pip install -rrequirements.txt", FROM_FILE),
        ("pip install --requirement=requirements.txt", FROM_FILE),
        ("npm install", FROM_FILE),
        ("yarn install", FROM_FILE),
        ("pip install -e .", FROM_SOURCE),
        ("pip install .", FROM_SOURCE),
        ("pip install ./pkg.whl", FROM_SOURCE),
        ("pip install pkg-1.0-py3-none-any.whl", FROM_SOURCE),
        ("pip install git+https://example.com/a.git#egg=a", FROM_SOURCE),
        ("pip install 'a @ https://example.com/a.zip'", FROM_SOURCE),
        ("npm i user/repo", FROM_SOURCE),
        ("npm i a@user/repo", FROM_SOURCE),
        ("npm i a@npm:user/repo", FROM_SOURCE),
        ("npm i github:user/repo", FROM_SOURCE),
        ("npm i file:../a", FROM_SOURCE),
        ("npm i ../a", FROM_SOURCE),
        ("npm i a.tgz", FROM_SOURCE),
        ("pip install $PACKAGE", "not a package name"),
        ("pip install {a,b}", "not a package name"),
        ("npm i ''", "not a package name"),
        ("npm ci", FROM_FILE),
        ("uv sync", FROM_FILE),
        ("npx cowsay", RUNS_IT),
        ("uvx ruff", RUNS_IT),
        ("pnpm dlx a", RUNS_IT),
        ("uv tool install a", RUNS_IT),
        ("uv run --with a x.py", RUNS_IT),
        ("uv run --with=a x.py", RUNS_IT),
        ("npm create a", RUNS_IT),
        ("npm init a", RUNS_IT),
        ("yarn create a", RUNS_IT),
        ("bun create a", RUNS_IT),
        ('bash -c "pip install a"', CANT_READ),
        ("poetry add a", CANT_READ),
        ("pipenv install a", CANT_READ),
        ("$(which pip) install a", CANT_READ),
        ("`which pip` install a", CANT_READ),
        ("xargs npm install < list", CANT_READ),
        ("sudo -u bob pip install a", CANT_READ),
    ],
)
def test_what_cant_be_checked_is_said(command: str, reason: str) -> None:
    found = read(command)
    assert found.packages == []
    assert len(found.unchecked) == 1
    assert reason in found.unchecked[0].reason


@pytest.mark.parametrize(
    "command",
    [
        "pip install --index-url https://pkgs.example.com a",
        "pip install -ihttps://pkgs.example.com a",
        "npm install a --registry=https://pkgs.example.com",
    ],
)
def test_another_registry_is_flagged_and_the_package_still_listed(command: str) -> None:
    found = read(command)
    assert [p.name for p in found.packages] == ["a"]
    assert [u.reason for u in found.unchecked] == [OTHER_REGISTRY]


def test_every_install_in_a_longer_command_counts() -> None:
    found = read("cd web && npm i a@1.0.0 && cd .. && pip install b $(cat more.txt) && npx c")
    assert found.packages == [Package(NPM, "a", "1.0.0"), Package(PYPI, "b")]
    assert len(found.unchecked) == 2


def test_a_tool_it_cant_read_isnt_dropped_next_to_one_it_can() -> None:
    found = read("pip install a && poetry add evil")
    assert [u.text for u in found.unchecked] == ["poetry add evil"]


def test_an_unknown_option_never_swallows_a_package() -> None:
    assert "evil" in [p.name for p in read("pip install --brand-new-option evil a").packages]


@pytest.mark.parametrize(
    "command",
    [
        "",
        "ls",
        "npm run build",
        "npm init -y",
        "uv run app.py",
        "yarn workspace web",
        "pip list",
        "uv",
        "sudo",
        "A=1",
        "echo add",
        "python -m",
        "npm ci-info",
    ],
)
def test_not_an_install(command: str) -> None:
    with pytest.raises(NotAnInstallError):
        read(command)
