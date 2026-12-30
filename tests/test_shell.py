import pytest

from package_check.shell import MAX_LENGTH, UnreadableError, split


@pytest.mark.parametrize(
    ("command", "words"),
    [
        ("pip install a", [["pip", "install", "a"]]),
        ("cd app && pip install a; ls | wc", [["cd", "app"], ["pip", "install", "a"], ["ls"], ["wc"]]),
        ("pip install a &\nnpm i b", [["pip", "install", "a"], ["npm", "i", "b"]]),
        ("pip install 'a>=1' \"b<2\"", [["pip", "install", "a>=1", "b<2"]]),
        ("pip install a # b c\nnpm i d", [["pip", "install", "a"], ["npm", "i", "d"]]),
        ("pip install '#x' b", [["pip", "install", "#x", "b"]]),
        ("pip install x#egg b", [["pip", "install", "x#egg", "b"]]),
        ("pip install a \\\n  b", [["pip", "install", "a", "b"]]),
        ("pip install a \\\r\n  b", [["pip", "install", "a", "b"]]),
        ("pip install a\\ b", [["pip", "install", "a b"]]),
        # what bash does with an unquoted >=: installs any version and writes a file called =2
        ("pip install a>=2 b", [["pip", "install", "a", "b"]]),
        ("pip install a > log.txt 2>&1 b", [["pip", "install", "a", "b"]]),
        ("pip install a &> log.txt", [["pip", "install", "a"]]),
        ("pip install a >", [["pip", "install", "a"]]),
        ("pip install a >; pip install b", [["pip", "install", "a"], ["pip", "install", "b"]]),
        ("(pip install a)", [["pip", "install", "a"]]),
        ('x "a\\"b" "c\\d" ""', [["x", 'a"b', "c\\d", ""]]),
        ("pip install 're''quests'", [["pip", "install", "requests"]]),
        ("", []),
        (" ;; \n", []),
        ("a\\", [["a"]]),
    ],
)
def test_split(command: str, words: list[list[str]]) -> None:
    assert split(command) == words


@pytest.mark.parametrize("command", ["pip install 'a", 'pip install "a', 'x "a\\"', "x" * (MAX_LENGTH + 1)])
def test_unreadable(command: str) -> None:
    with pytest.raises(UnreadableError):
        split(command)
