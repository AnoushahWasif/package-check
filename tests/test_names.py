import pytest

from package_check.names import MAX_LENGTH, Ecosystem, NotANameError, canonical, package

PYPI, NPM = Ecosystem.PYPI, Ecosystem.NPM


@pytest.mark.parametrize("name", ["My_Package", "my-package", "my.package", "MY--package", "my_.-package"])
def test_pypi_spellings_are_one_package(name: str) -> None:
    assert canonical(PYPI, name) == "my-package"


def test_npm_spellings_are_different_packages() -> None:
    assert canonical(NPM, "JSONStream") == "JSONStream"
    assert canonical(NPM, "my_package") != canonical(NPM, "my-package")


@pytest.mark.parametrize("name", ["left-pad", "@types/node", "@-/x", "lodash.merge", "a", "7zip", "~x"])
def test_real_npm_shapes(name: str) -> None:
    assert canonical(NPM, name) == name


BAD_ANYWHERE = [
    "", " ", "a b", "a\n", "\na", "a\x00", "a\x1b[31m", "../etc", "a/../b", "a?x=1", "a#b", "a%2fb", "-a", ".a", "_a",
    "réquests", "requ\u0435sts", "\u212aeras", "a" * (MAX_LENGTH + 1),
]  # fmt: skip


@pytest.mark.parametrize("ecosystem", list(Ecosystem))
@pytest.mark.parametrize("name", BAD_ANYWHERE)
def test_refuses_what_isnt_a_name(ecosystem: Ecosystem, name: str) -> None:
    with pytest.raises(NotANameError):
        canonical(ecosystem, name)


@pytest.mark.parametrize("name", ["@types", "@/x", "@types/", "@a/b/c", "a/b", "@.a/b", "node_modules", "favicon.ico"])
def test_refuses_bad_npm_names(name: str) -> None:
    with pytest.raises(NotANameError):
        canonical(NPM, name)


@pytest.mark.parametrize("name", ["a-", "a.", "a_", "@types/node"])
def test_refuses_bad_pypi_names(name: str) -> None:
    with pytest.raises(NotANameError):
        canonical(PYPI, name)


def test_the_error_cant_flood_or_colour_the_terminal() -> None:
    with pytest.raises(NotANameError) as error:
        canonical(PYPI, "\x1b[31m" + "x" * 5000)
    assert "\x1b" not in str(error.value)
    assert len(str(error.value)) < 200


def test_the_longest_name_is_allowed() -> None:
    assert package(NPM, "a" * MAX_LENGTH, "1.0.0").version == "1.0.0"


@pytest.mark.parametrize("version", ["1.0", "2.0.0-beta.1+build", "1!2.0", "v1", "2004d"])
def test_versions(version: str) -> None:
    assert package(PYPI, "requests", version).version == version


@pytest.mark.parametrize("version", ["", " 1.0", "1.0\n::error::", "\x1b[31m1.0", "1/../2", "1" * 101])
def test_not_versions(version: str) -> None:
    with pytest.raises(NotANameError):
        package(PYPI, "requests", version)
