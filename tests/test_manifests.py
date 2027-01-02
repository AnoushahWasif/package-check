import json

import pytest

from package_check.commands import FROM_FILE, FROM_SOURCE, OTHER_REGISTRY, Install
from package_check.manifests import NOT_A_SPEC, added, is_manifest, read_manifest
from package_check.shell import UnreadableError


def asked(found: Install) -> list[str]:
    return [f"{package.name} {package.version or package.wanted or ''}".strip() for package in found.packages]


def refused(found: Install) -> list[tuple[str, str]]:
    return [(item.text, item.reason) for item in found.unchecked]


@pytest.mark.parametrize(
    ("path", "yes"),
    [
        ("requirements.txt", True),
        ("requirements-dev.txt", True),
        ("api/dev-requirements.txt", True),
        ("requirements/base.txt", True),
        ("web/package.json", True),
        ("pyproject.toml", True),
        ("notes.txt", False),
        ("requirements.md", False),
        ("package-lock.json", False),
        ("node_modules/a/package.json", False),
    ],
)
def test_is_manifest(path: str, yes: bool) -> None:
    assert is_manifest(path) is yes


def test_requirements() -> None:
    found = read_manifest(
        "requirements.txt",
        """\ufeff# a comment
Requests==2.32.0  # why
flask[async]>=3,<4 ; python_version > "3.8"
numpy == 1.26.4 \\
    --hash=sha256:aaaa \\
    --hash=sha256:bbbb

-r other.txt
-c constraints.txt
--index-url https://pypi.acme.example/simple
-e ./local
./wheel.whl
thing @ https://example.com/thing.zip
not a name
""",
    )
    assert asked(found) == ["requests 2.32.0", "flask <4,>=3", "numpy 1.26.4"]
    assert refused(found) == [
        ("-r other.txt", FROM_FILE),
        ("--index-url https://pypi.acme.example/simple", OTHER_REGISTRY),
        ("-e ./local", FROM_SOURCE),
        ("./wheel.whl", FROM_SOURCE),
        ("thing @ https://example.com/thing.zip", FROM_SOURCE),
        ("not a name", "not a package name"),
    ]


def test_pyproject() -> None:
    found = read_manifest(
        "pyproject.toml",
        """
[build-system]
requires = ["hatchling"]
[project]
dependencies = ["httpx>=0.29", "mine"]
[project.optional-dependencies]
fast = ["uvloop"]
[dependency-groups]
dev = ["pytest", {include-group = "lint"}, 5]
lint = ["ruff"]
[tool.uv]
dev-dependencies = ["mypy"]
[tool.uv.sources]
Mine = {git = "https://example.com/mine"}
"not a name" = {path = "x"}
""",
    )
    assert asked(found) == ["hatchling", "httpx >=0.29", "uvloop", "pytest", "ruff", "mypy"]
    assert refused(found) == [("mine", FROM_SOURCE), ("5", NOT_A_SPEC)]


def test_poetry() -> None:
    found = read_manifest(
        "pyproject.toml",
        """
[tool.poetry.dependencies]
python = "^3.12"
a = "^1.2.3"
b = "^0.2.3"
c = "^0.0.3"
d = "~1.2.3"
e = "~1"
f = "1.2.3"
g = "*"
h = ">=1,<2"
i = {version = "^2.0", extras = ["x"]}
j = {path = "../j"}
k = {version = "1.0", source = "acme"}
l = [{version = "1.0"}]
m = "^0"
[tool.poetry.group.dev.dependencies]
n = "1.*"
""",
    )
    assert asked(found) == [
        "a <2,>=1.2.3",
        "b <0.3,>=0.2.3",
        "c <0.0.4,>=0.0.3",
        "d <1.3,>=1.2.3",
        "e <2,>=1",
        "f 1.2.3",
        "g",
        "h <2,>=1",
        "i <3,>=2.0",
        "m <1,>=0",
        "n ==1.*",
    ]
    assert refused(found) == [("j", FROM_SOURCE), ("k", FROM_SOURCE), ("l", NOT_A_SPEC)]


def test_package_json() -> None:
    found = read_manifest(
        "package.json",
        json.dumps(
            {
                "dependencies": {"express": "^5.0.0", "nick": "npm:real@1.0.0", "here": "file:../here", "odd": 5},
                "devDependencies": {"@types/node": "latest"},
                "peerDependencies": {"react": ">=18"},
                "optionalDependencies": {"ws": "workspace:*", "gh": "user/repo"},
                "overrides": {"a": {".": "1.0.0", "@s/b": "2.0.0"}, "c@^1": "3.0.0", "react": "$react"},
                "resolutions": {"x/**/@s/y": "4.0.0"},
                "pnpm": {"overrides": {"p>@s/q@2": "5.0.0"}},
            }
        ),
    )
    assert asked(found) == [
        "express ^5.0.0",
        "real 1.0.0",
        "@types/node",
        "react >=18",
        "a 1.0.0",
        "@s/b 2.0.0",
        "c 3.0.0",
        "@s/y 4.0.0",
        "@s/q 5.0.0",
    ]
    assert [text for text, _ in refused(found)] == ["here@file:../here", "odd", "ws@workspace:*", "gh@user/repo"]


@pytest.mark.parametrize("path", ["package.json", "pyproject.toml", "requirements.txt"])
def test_empty_enough(path: str) -> None:
    text = "{}" if path == "package.json" else ""
    assert read_manifest(path, text) == Install()


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("package.json", "{"),
        ("package.json", "[]"),
        ("package.json", '{"dependencies": ["a"]}'),
        ("package.json", "[" * 200_000),
        ("pyproject.toml", "a = "),
        ("pyproject.toml", "project = 5"),
        ("pyproject.toml", '[project]\ndependencies = "a"'),
        ("requirements.txt", "a\n" * 3_000_000),
    ],
)
def test_unreadable(path: str, text: str) -> None:
    with pytest.raises(UnreadableError):
        read_manifest(path, text)


def test_added() -> None:
    def read(text: str) -> Install:
        return read_manifest("requirements.txt", text)

    old = read("a==1.0\nb\n-r x.txt\n--index-url https://acme.example")
    assert added(old, old) == Install()
    assert added(old, read("b\na==1.0")) == Install()
    newer = added(old, read("a==2.0\nb\n-r x.txt\n-r y.txt"))
    assert (asked(newer), refused(newer)) == (["a 2.0"], [("-r y.txt", FROM_FILE)])


def test_a_new_package_from_a_registry_that_was_already_there() -> None:
    old = "--index-url https://acme.example\na"
    found = added(read_manifest("requirements.txt", old), read_manifest("requirements.txt", old + "\nb"))
    assert asked(found) == ["b"]
    assert [reason for _, reason in refused(found)] == [OTHER_REGISTRY]
