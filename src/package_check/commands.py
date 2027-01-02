"""Finds the packages an install command would add. The command is read, never run.

Missing a package is worse than asking about one too many, so anything that can't be read as a package is listed in
`unchecked` with the reason, and an option this file doesn't know is taken to have no value.
"""

import re
from dataclasses import dataclass, field

from packaging.requirements import InvalidRequirement, Requirement

from package_check.names import Ecosystem, NotANameError, Package, package
from package_check.shell import split


class NotAnInstallError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Unchecked:
    text: str
    reason: str


@dataclass(slots=True)
class Install:
    packages: list[Package] = field(default_factory=list)
    unchecked: list[Unchecked] = field(default_factory=list)


OTHER_REGISTRY = "uses another registry, so the public one may not have the same packages"
FROM_FILE = "installs what a file lists"
FROM_SOURCE = "installs from a link or a folder, not the registry"
RUNS_IT = "downloads a package and runs it"
CANT_READ = "looks like an install, but not one this can read"


@dataclass(frozen=True, slots=True)
class Tool:
    ecosystem: Ecosystem
    install: frozenset[str]
    # subcommands that download a package and run it straight away
    run: frozenset[str]
    # options followed by a value that says nothing about packages
    values: frozenset[str]
    # options whose value matters, with the reason it can't be checked here
    unchecked: dict[str, str]


def _set(text: str) -> frozenset[str]:
    return frozenset(text.split())


_PIP = Tool(
    Ecosystem.PYPI,
    # download and wheel can run a package's build script too
    install=_set("install download wheel"),
    run=_set(""),
    values=_set(
        "-c --constraint -t --target --platform --python-version --implementation --abi --root --prefix --src "
        "--upgrade-strategy -C --config-settings --no-binary --only-binary --progress-bar --root-user-action --report "
        "--python --log --keyring-provider --proxy --retries --timeout --exists-action --trusted-host --cert "
        "--client-cert --cache-dir --use-feature --use-deprecated"
    ),
    unchecked={
        "-r": FROM_FILE,
        "--requirement": FROM_FILE,
        "--group": FROM_FILE,
        "-e": FROM_SOURCE,
        "--editable": FROM_SOURCE,
        "-f": OTHER_REGISTRY,
        "--find-links": OTHER_REGISTRY,
        "-i": OTHER_REGISTRY,
        "--index-url": OTHER_REGISTRY,
        "--extra-index-url": OTHER_REGISTRY,
    },
)
_UV = Tool(
    Ecosystem.PYPI,
    install=_set("add sync"),
    run=_set("tool"),
    values=_set(
        "-c --constraints --group --optional --extra -p --python --package --script --rev --tag --branch -m --marker "
        "--bounds --project --directory --prerelease --resolution --exclude-newer --link-mode -C --config-setting "
        "--color --cache-dir --config-file -P --upgrade-package --reinstall-package --refresh-package"
    ),
    unchecked={
        "-r": FROM_FILE,
        "--requirements": FROM_FILE,
        "-f": OTHER_REGISTRY,
        "--find-links": OTHER_REGISTRY,
        "-i": OTHER_REGISTRY,
        "--index": OTHER_REGISTRY,
        "--default-index": OTHER_REGISTRY,
        "--index-url": OTHER_REGISTRY,
        "--extra-index-url": OTHER_REGISTRY,
    },
)
_REGISTRY = {"--registry": OTHER_REGISTRY}
_TOOLS = {
    "pip": _PIP,
    "uv": _UV,
    "npm": Tool(
        Ecosystem.NPM,
        install=_set("install add i in ins inst insta instal isnt isnta isntal isntall ci"),
        run=_set("exec x create init"),
        values=_set("-C --prefix -w --workspace --omit --include --tag --loglevel --cache --userconfig"),
        unchecked=_REGISTRY,
    ),
    "pnpm": Tool(
        Ecosystem.NPM,
        install=_set("add install i"),
        run=_set("dlx create"),
        values=_set("-C --dir -F --filter --store-dir --reporter --loglevel"),
        unchecked=_REGISTRY,
    ),
    "yarn": Tool(Ecosystem.NPM, _set("add install"), _set("dlx create"), _set("--cwd"), _REGISTRY),
    "bun": Tool(Ecosystem.NPM, _set("add a install i"), _set("x create"), _set("--cwd"), _REGISTRY),
}
_RUNNERS = _set("npx pnpx bunx uvx pipx")
_PREFIXES = _set("sudo env time command exec nohup")
_OTHER_TOOLS = r"poetry|pdm|pipenv|rye|hatch|deno|conda|mamba"


def read(command: str) -> Install:
    """Raises NotAnInstallError if it installs nothing, and shell.UnreadableError if it can't be split into words."""
    found = Install()
    installs = False
    for words in split(command):
        installs = _read_one(words, found) or installs
    if not installs:
        raise NotAnInstallError("this doesn't install a package with pip, uv, npm, pnpm, yarn or bun")
    found.packages = list(dict.fromkeys(found.packages))
    found.unchecked = list(dict.fromkeys(found.unchecked))
    return found


def _read_one(words: list[str], found: Install) -> bool:  # noqa: PLR0911 - one way out per kind of command
    """Adds what one simple command installs. False if it installs nothing."""
    whole = " ".join(words)
    name, rest = _program(words)
    if name in _RUNNERS:
        found.unchecked.append(Unchecked(whole, RUNS_IT))
        return True
    tool = _TOOLS.get(name)
    if tool is None:
        if _mentions_install(whole):
            found.unchecked.append(Unchecked(whole, CANT_READ))
            return True
        return False

    arguments, unchecked = _arguments(rest, tool)
    if name == "uv" and arguments[:1] == ["pip"]:
        tool = _PIP
        arguments, unchecked = _arguments(rest, tool)
        arguments = arguments[1:]
    if name == "yarn" and arguments[:1] in (["global"], ["workspace"]):
        arguments = arguments[1 if arguments[0] == "global" else 2 :]
    if not arguments:
        return False
    subcommand, *specs = arguments
    # a bare `npm init` only writes a package.json, but `npm init thing` runs create-thing
    if (subcommand in tool.run and specs) or (subcommand == "run" and _has_option(rest, "--with")):
        found.unchecked.append(Unchecked(whole, RUNS_IT))
        return True
    if subcommand not in tool.install:
        return False

    found.unchecked += unchecked
    if not specs and not unchecked:
        found.unchecked.append(Unchecked(whole, FROM_FILE))
    for spec in specs:
        result = read_spec(tool.ecosystem, spec)
        if isinstance(result, Package):
            found.packages.append(result)
        else:
            found.unchecked.append(result)
    return True


def _program(words: list[str]) -> tuple[str, list[str]]:
    """The tool a command starts, as a key of _TOOLS where it's one of those, and its arguments."""
    rest = list(words)
    while rest and (rest[0] in _PREFIXES or re.match(r"[A-Za-z_]\w*=", rest[0])):
        after_prefix = rest.pop(0) in _PREFIXES
        while after_prefix and rest and rest[0].startswith("-"):
            rest.pop(0)
    if not rest:
        return "", []
    name = re.split(r"[/\\]", rest.pop(0))[-1].lower()
    name = re.sub(r"\.(exe|cmd)$", "", name)
    if re.fullmatch(r"(python[\d.]*|py)", name) and "-m" in rest[:-1]:
        at = rest.index("-m") + 1
        name, rest = rest[at], rest[at + 1 :]
    return re.sub(r"^pip[\d.]+$", "pip", name), rest


def _mentions_install(text: str) -> bool:
    """`bash -c "pip install x"`, `xargs npm add`, `poetry add x` and the like."""
    words = text.split()
    if words[0] in ("install", "add"):
        return True  # what's left of `$(which pip) install x`
    verbs = frozenset[str]().union(*(tool.install for tool in _TOOLS.values()))
    for i, word in enumerate(words):
        is_tool = re.search(rf"(pip[\d.]*|uv|p?npm|yarn|bun|{_OTHER_TOOLS})(\.exe|\.cmd)?`?$", word)
        if is_tool and verbs.intersection(words[i + 1 :]):
            return True
    return False


def _has_option(words: list[str], name: str) -> bool:
    return any(word == name or word.startswith(f"{name}=") for word in words)


def _arguments(words: list[str], tool: Tool) -> tuple[list[str], list[Unchecked]]:
    """The words that aren't options or their values, and the options that need a person to look."""
    arguments: list[str] = []
    unchecked: list[Unchecked] = []
    rest = list(words)

    def option(name: str, attached: str | None) -> None:
        if name not in tool.values and name not in tool.unchecked:
            return
        value = attached if attached is not None else (rest.pop(0) if rest else "")
        if name in tool.unchecked:
            unchecked.append(Unchecked(f"{name} {value}".strip(), tool.unchecked[name]))

    while rest:
        word = rest.pop(0)
        if word == "--":
            arguments += rest
            break
        if word.startswith("--"):
            name, equals, value = word.partition("=")
            option(name, value if equals else None)
        elif word.startswith("-") and len(word) > 1:
            # -Ur file: walk the letters until one takes the rest of the word, or the next word, as its value
            for at in range(1, len(word)):
                name = f"-{word[at]}"
                if name in tool.values or name in tool.unchecked:
                    option(name, word[at + 1 :].removeprefix("=") or None)
                    break
        else:
            arguments.append(word)
    return arguments, unchecked


def read_spec(ecosystem: Ecosystem, spec: str) -> Package | Unchecked:
    """One package the way pip or npm writes it: requests==2.32.0, express@5.0.0."""
    return _pypi(spec) if ecosystem is Ecosystem.PYPI else _npm(spec)


def read_pip_options(words: list[str]) -> list[Unchecked]:
    """An options line of a requirements.txt, such as -r other.txt or --index-url https://..."""
    return _arguments(words, _PIP)[1]


def _pypi(spec: str) -> Package | Unchecked:
    if "://" in spec or re.search(r"[/\\]|^\.|\.(whl|zip|tar\.\w+|tgz)$", spec):
        return Unchecked(spec, FROM_SOURCE)
    try:
        requirement = Requirement(spec)
        exact = [s.version for s in requirement.specifier if s.operator == "==" and not s.version.endswith("*")]
        if exact:
            return package(Ecosystem.PYPI, requirement.name, exact[0])
        return package(Ecosystem.PYPI, requirement.name, wanted=str(requirement.specifier) or None)
    except (InvalidRequirement, NotANameError):
        return Unchecked(spec, "not a package name")


def _npm(spec: str) -> Package | Unchecked:
    alias = re.match(r"(@[^/@]+/)?[^/@]+@npm:", spec)
    target = spec[alias.end() :] if alias else spec
    name, _, wanted = target[1:].partition("@")
    name = target[:1] + name
    scoped = name.startswith("@")
    # user/repo is GitHub, not a package
    if ":" in target or "/" in wanted or name.count("/") > scoped or re.search(r"^\.|\.(tgz|tar|tar\.gz)$", target):
        return Unchecked(spec, FROM_SOURCE)
    try:
        exact = re.fullmatch(r"=?v?(\d+\.\d+\.\d+([-+][\w.+-]+)?)", wanted, re.ASCII)
        if exact:
            return package(Ecosystem.NPM, name, exact[1])
        return package(Ecosystem.NPM, name, wanted=None if wanted.strip() in ("", "*", "latest") else wanted.strip())
    except NotANameError:
        return Unchecked(spec, "not a package name")
