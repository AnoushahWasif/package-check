from package_check.github import Row, annotations, summary
from package_check.verdict import Verdict

BAD = Row("web/package.json", 7, "crossenv 1.0 (npm)", Verdict.DO_NOT_INSTALL, ("Reported.", "100% bad."))


def test_annotations() -> None:
    rows = [
        BAD,
        Row("r.txt", 2, "a (PyPI)", Verdict.ASK_A_PERSON, ("New.",)),
        Row("r.txt", 3, "b (PyPI)", Verdict.OK, ()),
    ]
    assert annotations(rows) == [
        "::error file=web/package.json,line=7,title=do not install%3A crossenv 1.0 (npm)::Reported. 100%25 bad.",
        "::warning file=r.txt,line=2,title=ask a person%3A a (PyPI)::New.",
    ]


def test_a_file_name_cant_start_another_command() -> None:
    [line] = annotations([Row("a,line=1::x\n::error::hi", 1, "a:b,c", Verdict.ASK_A_PERSON, ("x\r\n::error::y",))])
    assert "\n" not in line
    assert "\r" not in line
    assert line.startswith("::warning file=a%2Cline=1%3A%3Ax%0A%3A%3Aerror%3A%3Ahi,line=1,")
    assert ",title=ask a person%3A a%3Ab%2Cc::" in line


def test_summary() -> None:
    page = summary([BAD])
    assert "| crossenv 1.0 &#40;npm&#41; | do not install | Reported. 100&#37; bad. | web&#47;package.json |" in page
    assert "No new packages" in summary([])


def test_summary_shows_marks_as_marks() -> None:
    name = "![x](https://evil.example/a.png)|<b>`\n# hi"
    table = summary([Row("r.txt", 1, name, Verdict.COULD_NOT_CHECK, ("x",))]).splitlines()
    assert len(table) == 5
    assert not set("![]<>`#") & set(table[-1].replace("&#", ""))
    assert table[-1].count("|") == 5


def test_a_very_long_summary_is_cut() -> None:
    page = summary([BAD] * 1000)
    assert page.count("crossenv") == 300
    assert "And 700 more" in page
