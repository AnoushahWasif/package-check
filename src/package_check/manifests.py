"""The packages that requirements.txt, pyproject.toml and package.json ask for. Files are read as data, never run."""

import json
import re
import tomllib
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import Any

from package_check.commands import FROM_SOURCE, OTHER_REGISTRY, Install, Unchecked, read_pip_options, read_spec
from package_check.names import Ecosystem, NotANameError, Package, canonical
from package_check.shell import UnreadableError

NOT_A_SPEC = "isn't written in a way this can read"
_MAX_LENGTH = 5_000_000


def is_manifest(path: str) -> bool:
    file = PurePosixPath(path)
    # installed copies list what they need, but nothing installs from them
    if "node_modules" in file.parts:
        return False
    if file.name in ("pyproject.toml", "package.json"):
        return True
    return file.suffix == ".txt" and ("requirements" in file.name or file.parent.name == "requirements")


def read_manifest(path: str, text: str) -> Install:
    """Raises UnreadableError."""
    if len(text) > _MAX_LENGTH:
        raise UnreadableError("the file is too big")
    name = PurePosixPath(path).name
    try:
        if name == "package.json":
            found = list(_package_json(_table(json.loads(text))))
        elif name == "pyproject.toml":
            found = list(_pyproject(_table(tomllib.loads(text))))
        else:
            found = list(_requirements(text))
    except (ValueError, RecursionError):
        raise UnreadableError(f"{name} can't be read") from None
    found = list(dict.fromkeys(found))
    return Install(
        [item for item in found if isinstance(item, Package)], [item for item in found if isinstance(item, Unchecked)]
    )


def added(old: Install, new: Install) -> Install:
    """What `new` asks for that `old` didn't, which includes another version of the same package."""
    packages = [package for package in new.packages if package not in old.packages]
    unchecked = [
        item
        for item in new.unchecked
        # a new package comes from the file's other registry even if that line was there before
        if item not in old.unchecked or (packages and item.reason == OTHER_REGISTRY)
    ]
    return Install(packages, unchecked)


def _requirements(text: str) -> Iterator[Package | Unchecked]:
    for raw in re.sub(r"\\\r?\n", " ", text.removeprefix("\ufeff")).splitlines():
        line = re.sub(r"(^|\s)#.*", "", raw).strip()
        if line.startswith("-"):
            yield from read_pip_options(line.split())
        elif line:
            # hashes and other options for this one package
            yield read_spec(Ecosystem.PYPI, re.split(r"\s--?[a-z]", line)[0].strip())


def _pyproject(data: dict[str, Any]) -> Iterator[Package | Unchecked]:
    project, tool = _table(data.get("project")), _table(data.get("tool"))
    uv, poetry = _table(tool.get("uv")), _table(tool.get("poetry"))
    lists = [
        _table(data.get("build-system")).get("requires"),
        project.get("dependencies"),
        *_table(project.get("optional-dependencies")).values(),
        *_table(data.get("dependency-groups")).values(),
        uv.get("dev-dependencies"),
    ]
    elsewhere = {_pypi_name(name) for name in _table(uv.get("sources"))}
    for specs in lists:
        for spec in _list(specs):
            if isinstance(spec, dict):
                continue  # {include-group = "..."}, and that group is read on its own
            found = read_spec(Ecosystem.PYPI, spec) if isinstance(spec, str) else Unchecked(str(spec), NOT_A_SPEC)
            if isinstance(found, Package) and found.name in elsewhere:
                found = Unchecked(found.name, FROM_SOURCE)
            yield found
    groups = [_table(group).get("dependencies") for group in _table(poetry.get("group")).values()]
    for table in (poetry.get("dependencies"), poetry.get("dev-dependencies"), *groups):
        for name, spec in _table(table).items():
            if name.lower() != "python":
                yield _poetry(name, spec)


def _poetry(name: str, spec: object) -> Package | Unchecked:
    if isinstance(spec, dict):
        if not isinstance(spec.get("version"), str) or "source" in spec:
            return Unchecked(name, FROM_SOURCE)
        spec = spec["version"]
    if not isinstance(spec, str):
        return Unchecked(name, NOT_A_SPEC)
    parts = [_poetry_part(part.strip()) for part in spec.split(",")]
    return read_spec(Ecosystem.PYPI, name + ",".join(part for part in parts if part))


def _poetry_part(part: str) -> str:
    """Poetry's ^1.2 and ~1.2, which pip doesn't have, as >= and <."""
    found = re.fullmatch(r"([\^~])\s*(\d+(?:\.\d+)*)", part)
    if not found:
        return "" if part == "*" else f"=={part}" if part[:1].isdigit() else part
    numbers = [int(number) for number in found[2].split(".")]
    if found[1] == "~":
        at = min(1, len(numbers) - 1)
    else:
        at = next((i for i, number in enumerate(numbers) if number), len(numbers) - 1)
    above = ".".join(str(number) for number in [*numbers[:at], numbers[at] + 1])
    return f">={found[2]},<{above}"


def _package_json(data: dict[str, Any]) -> Iterator[Package | Unchecked]:
    for key in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        for name, spec in _table(data.get(key)).items():
            yield _npm(name, spec)
    for overrides in (data.get("overrides"), data.get("resolutions"), _table(data.get("pnpm")).get("overrides")):
        yield from _overrides(_table(overrides), "")


def _overrides(table: dict[str, Any], parent: str) -> Iterator[Package | Unchecked]:
    """{"a": {"b": "1.0.0"}}, {"a/b": "1.0.0"} and {"a>b@2": "1.0.0"} all swap the b that gets installed."""
    for key, spec in table.items():
        last = re.search(r"(@[^/@>]+/)?[^/@>]+(?=(@[^/>]*)?$)", key)
        name = parent if key == "." else last[0] if last else key
        if isinstance(spec, dict):
            yield from _overrides(spec, name)
        # $react means the version in dependencies, which is read there
        elif not (isinstance(spec, str) and spec.startswith("$")):
            yield _npm(name, spec)


def _npm(name: str, spec: object) -> Package | Unchecked:
    return read_spec(Ecosystem.NPM, f"{name}@{spec}") if isinstance(spec, str) else Unchecked(name, NOT_A_SPEC)


def _pypi_name(name: str) -> str:
    try:
        return canonical(Ecosystem.PYPI, name)
    except NotANameError:
        return name


def _table(value: object) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError
    return value


def _list(value: object) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError
    return value
