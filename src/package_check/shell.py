"""Splits a shell command into the words of each simple command. Nothing is run or expanded."""

MAX_LENGTH = 20_000


class UnreadableError(ValueError):
    pass


def split(command: str) -> list[list[str]]:  # noqa: PLR0912, PLR0915 - one state machine, clearer in one piece
    """`cd app && pip install "a>=1" # why` gives [["cd", "app"], ["pip", "install", "a>=1"]].

    The standard library's shlex can't say whether a # or > was quoted, and getting that wrong either hides a package
    or invents one. `$` and backticks are left in the word, where they can't pass as a package name.
    """
    if len(command) > MAX_LENGTH:
        raise UnreadableError("the command is too long")
    commands: list[list[str]] = [[]]
    word: str | None = None
    redirect = False  # the next word is a file name, not an argument
    i = 0

    def end_word() -> None:
        nonlocal word, redirect
        if word is None:
            return
        if not redirect:
            commands[-1].append(word)
        word, redirect = None, False

    while i < len(command):
        char = command[i]
        i += 1
        if char == "\\":
            if command[i : i + 1] == "\n":
                i += 1
            elif command[i : i + 2] == "\r\n":
                i += 2
            else:
                word = (word or "") + command[i : i + 1]
                i += 1
        elif char == "'":
            end = command.find("'", i)
            if end < 0:
                raise UnreadableError("a quote is never closed")
            word = (word or "") + command[i:end]
            i = end + 1
        elif char == '"':
            word = word or ""
            while command[i : i + 1] != '"':
                if i >= len(command):
                    raise UnreadableError("a quote is never closed")
                if command[i] == "\\" and command[i + 1 : i + 2] in ('"', "\\", "$", "`"):
                    i += 1
                word += command[i]
                i += 1
            i += 1
        elif char == "#" and word is None:
            while i < len(command) and command[i] != "\n":
                i += 1
        elif char in "<>" or (char == "&" and command[i : i + 1] == ">"):
            if word is not None and word.isdecimal():
                word = None  # the 2 in 2>&1
            end_word()
            while command[i : i + 1] in ("<", ">", "&", "|"):
                i += 1
            redirect = True
        elif char in ";&|()\n":
            end_word()
            redirect = False
            commands.append([])
        elif char.isspace():
            end_word()
        else:
            word = (word or "") + char
    end_word()
    return [words for words in commands if words]
