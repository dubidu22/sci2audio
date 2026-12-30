"""How the maths of an EPUB is written on its line (#2479, part 4, decision 14).

MathML stores a fraction, an exponent and a product of letters as elements side by side, so
their text alone runs together: "12" for 1/2, "mc2" for mc². The reader keeps the parts apart
as the page prints them. The markup here is our own, written as Pandoc and LaTeXML are
documented to write it, not taken from files they made.
"""

from __future__ import annotations

import re
import string
from collections.abc import Callable

import pytest
from epub_maker import make_epub, xhtml
from hypothesis import given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.extraction import read_epub
from sci2audio.extraction.markup import Anchors, PageReader, Recorder
from sci2audio.layout import build_document
from sci2audio.testing import rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text

pytestmark = pytest.mark.timeout(60)


def el(name: str, *children: str, **attributes: str) -> str:
    written = "".join(f' {key}="{value}"' for key, value in attributes.items())
    return f"<{name}{written}>{''.join(children)}</{name}>"


def row(text: str) -> str:
    """An <mrow> of `text`: a letter an <mi>, a number an <mn>, a word after "\\" an <mi>
    of its own, any other sign an <mo>."""
    found = re.findall(r"\\[a-zA-Z]+|\d+(?:\.\d+)?|[^\s\\]", text)
    return "<mrow>" + "".join(map(_token, found)) + "</mrow>"


def _token(text: str) -> str:
    if text.startswith("\\"):
        return el("mi", text[1:])
    if text[0].isdigit():
        return el("mn", text)
    return el("mi" if text.isalpha() else "mo", text.replace("<", "&lt;"))


UPRIGHT_K = '<mi mathvariant="normal">K</mi>'


def frac(over: str, under: str, **attributes: str) -> str:
    return el("mfrac", row(over), row(under), **attributes)


def sup(base: str, raised: str) -> str:
    return el("msup", row(base), row(raised))


def sub(base: str, lowered: str) -> str:
    return el("msub", row(base), row(lowered))


def line(maths: str, before: str = "", after: str = "") -> str:
    """The line of a paragraph with `maths` in it."""
    content = read_epub(make_epub(f"<p>{before}<math>{maths}</math>{after}</p>"), "book.epub")
    (found,) = content.pages[0].lines
    return found.text


E_IS = row("E=m") + sup("c", "2")


@pytest.mark.parametrize(
    ("maths", "expected"),
    [
        # letters and numbers side by side
        (row("a b"), "a b"),
        (row("2 x y"), "2xy"),  # "2x y" would be read "2 times y"
        (row("x 2"), "x2"),
        (el("mn", "2") + el("mn", "3"), "2 3"),
        (row("\\sin x"), "sin x"),
        (row("2 \\sin x"), "2sin x"),
        (row("2 \\min x"), "2minx"),  # "2min" would be two minutes
        (row("k") + el("mtext", " if ") + row("n"), "k if n"),
        (row("2") + el("mtext", " if ") + row("3"), "2 if 3"),
        # operators and signs
        (row("a+b=c"), "a + b = c"),
        (row("x=\u22123"), "x = \u22123"),
        (row("\u22123"), "\u22123"),
        (row("(\u2212x)"), "(\u2212x)"),
        (row("a\u00d7b≤c"), "a \u00d7 b ≤ c"),
        (row("f(x)=2 m x"), "f(x) = 2mx"),
        (row("f(2)"), "f(2)"),
        (row("f(x,y)"), "f(x, y)"),
        (row("0,05"), "0,05"),  # a German decimal typed in TeX
        (row("n!"), "n!"),
        # a typed "/" between letters is a fraction's too: the voices leave out "/" (#3089)
        (row("a/b"), "a\u2215b"),
        (row("n/2"), "n\u22152"),
        (row("1/2"), "1/2"),
        ("<mi>km</mi><mo>/</mo>" + '<mi mathvariant="normal">h</mi>', "km/h"),
        (row("\\sin 2 x"), "sin 2x"),
        (row("x→0"), "x → 0"),
        # function application, invisible times, plus and comma
        (row("f") + "<mo>&#x2061;</mo>" + row("(x)"), "f(x)"),
        (row("a") + "<mo>&#x2062;</mo>" + row("b"), "a b"),
        (row("2") + "<mo>&#x2062;</mo>" + row("x"), "2x"),
        # a fraction
        (frac("1", "2"), "1/2"),
        (row("3") + frac("1", "2"), "3 1/2"),
        (row("x") + frac("1", "2"), "x 1/2"),
        (frac("1", "2") + row("x"), "1/2 x"),
        (frac("a+b", "2 c"), "(a + b)\u2215(2c)"),
        (frac("\u22121", "2"), "\u22121/2"),
        (frac("(a+b)", "c"), "(a + b)\u2215c"),
        (el("mfrac", sup("x", "2"), row("2")), "(x^2)\u22152"),
        (el("mfrac", frac("1", "2"), row("3")), "(1/2)\u22153"),
        ("<mo>(</mo>" + frac("n", "k", linethickness="0") + "<mo>)</mo>", "(n k)"),
        (row("2") + frac("a", "b"), "2(a\u2215b)"),
        # a derivative keeps the "/" the steps read "by", a unit its own
        (frac("d y", "d x"), "dy/dx"),
        (frac("\u2202 L", "\u2202 \u03b8"), "\u2202L/\u2202\u03b8"),
        (frac("d", "d x") + row("f"), "d/dx f"),
        # an exponent
        (E_IS, "E = m c^2"),
        (sup("10", "\u22123"), "10^\u22123"),
        (sup("x", "n"), "x^n"),
        (sup("x", "n+1"), "x^(n + 1)"),
        (sup("e", "i π"), "e^(i π)"),
        (sup("x", "(n)"), "x^(n)"),
        (sup("a", "2") + row("b"), "a^2 b"),
        (sup("a", "2") + row("3"), "a^2 3"),
        (sup("2", "n") + row("3"), "2^n 3"),
        (row("3") + sup("a", "2"), "3a^2"),
        (sup("x", "\u2032"), "x\u2032"),
        (sup("x", "*"), "x*"),
        (sup("90", "∘"), "90∘"),
        (sup("n", "t h"), "nth"),
        (el("msup", row("n"), el("mtext", "th")), "nth"),
        (sup("\\Ca", "2+"), "Ca2+"),
        (sup("\\Cl", "\u2212"), "Cl\u2212"),
        (el("msup", el("mrow"), row("14")) + row("C"), "14C"),
        # an index, and both
        (sub("x", "i"), "x i"),
        (sub("x", "1"), "x1"),
        (sub("x", "1") + sub("x", "2"), "x1 x2"),
        (sub("H", "2") + row("O"), "H2O"),
        (row("2") + sub("x", "i"), "2xi"),
        (el("msubsup", row("x"), row("i"), row("2")), "x i^2"),
        (el("msubsup", row("x"), row("1"), row("2")), "x 1^2"),
        (sub("\\log", "2") + row("x"), "log2 x"),
        # a sum and an integral keep their limits apart
        (el("munderover", row("∑"), row("i=1"), row("n")) + sub("x", "i"), "∑_{i = 1}^{n} x i"),
        (el("msubsup", row("∫"), row("0"), row("1")) + row("x"), "∫_{0}^{1} x"),
        (el("msubsup", row("∫"), row("0"), row("∞")) + row("x"), "∫_{0}^{∞} x"),
        (el("munderover", row("∫"), row("0"), row("1")) + row("k d k"), "∫_{0}^{1} k d k"),
        (el("munder", row("\\lim"), row("x→0")) + row("f(x)"), "lim_{x → 0} f(x)"),
        (el("mover", row("x"), "<mo>¯</mo>") + row("2"), "x ¯ 2"),
        # a root
        (el("msqrt", row("2")), "√2"),
        (el("msqrt", row("2")) + row("x"), "√(2) x"),
        (el("msqrt", row("a")) + row("x"), "√a x"),
        (el("msqrt", row("2")) + "<mo>+</mo>" + row("x"), "√2 + x"),
        (el("msqrt", row("a"), "<mo>+</mo>", row("b")), "√(a + b)"),
        (el("msqrt", row("a+b")), "√(a + b)"),
        (el("mroot", row("8"), row("3")), "∛8"),
        (el("mroot", row("x"), row("n")), "n√x"),
        # what would be read as a unit: "2 ohms per metre", "2 thousand g"
        (row("2") + frac("Ω", "m"), "2(Ω/m)"),
        (row("3") + sup("Ω", "2"), "3(Ω^2)"),
        (frac("Ω", "m"), "Ω/m"),
        (row("2") + el("mover", row("k"), "<mo>¯</mo>") + row("g"), "2k¯g"),
        # brackets as an element
        (el("mfenced", row("x"), row("y")), "(x, y)"),
        (el("mfenced", row("x"), row("y"), row("z"), open="[", close="]", separators=";,"), None),
        (el("mfenced", row("x"), open="|", close="|", separators=""), "|x|"),
        # words after a comma, and a number that may be one
        (row("1,2"), "1,2"),
        (row("1,n"), "1, n"),
        (row("1,…,n"), "1, …, n"),
        # what the page does not show
        (row("a") + el("mphantom", row("b")) + row("c"), "a c"),
        # a wide space between two statements; a thin one is none
        (row("x=a") + '<mspace width="2em"/>' + row("y=2"), "x = a y = 2"),
        (row("5") + '<mspace width="0.167em"/>' + row("m"), "5m"),
        # an upright letter after a space is a unit, and the Sun's sign stays on its letter
        (row("5") + '<mspace width="0.5em"/>' + UPRIGHT_K, "5 K"),
        (row("5") + '<mspace width="0.5em"/>' + row("K"), "5K"),
        (sup("10", "6") + el("msub", row("M"), "<mo>\u2299</mo>"), "10^6 M\u2299"),
        # a norm's index
        (row("\u2016x") + el("msub", "<mo>\u2016</mo>", row("2")), "\u2016x\u2016_2"),
        (row("\u2016f") + el("msub", "<mo>\u2016</mo>", sup("L", "2")), "\u2016f\u2016_{L^2}"),
        # a matrix
        (el("mtable", el("mtr", el("mtd", row("1")), el("mtd", row("0"))) * 2), "1 0 1 0"),
    ],
)
def test_the_parts_of_a_formula_are_kept_apart(maths: str, expected: str | None) -> None:
    assert line(maths, "So ", " it is.") == f"So {expected or '[x; y, z]'} it is."


def test_nothing_is_put_between_maths_and_the_prose_around_it() -> None:
    assert line(row("n"), "The ", "th one") == "The nth one"
    assert line(sup("x", "2"), "(", ").") == "(x^2)."
    assert line(row("=3"), "x", ", so") == "x=3, so"


PRETTY = st.recursive(
    st.sampled_from(["a", "2", "x y", "=", "\u2212", "(b)", "\\sin", ","]).map(row),
    lambda inner: st.one_of(
        st.tuples(inner, inner).map(lambda two: el("mfrac", *two)),
        st.tuples(inner, inner).map(lambda two: el("msup", *two)),
        st.tuples(inner, inner).map(lambda two: el("msub", *two)),
        st.lists(inner, max_size=3).map(lambda some: el("mrow", *some)),
        inner.map(lambda one: el("msqrt", one)),
    ),
    max_leaves=8,
)


@given(PRETTY)
def test_pretty_printed_maths_gives_the_same_line(maths: str) -> None:
    """White space between elements is nothing, as a browser has it."""
    pretty = maths.replace("><", ">\n   <")
    assert line(f"\n  {pretty}\n ", "So ", " it is.") == line(maths, "So ", " it is.")


@given(PRETTY)
def test_no_letter_or_digit_of_a_formula_is_lost_or_added(maths: str) -> None:
    printed = re.sub(r"<[^>]*>", "", maths)
    assert sorted(filter(str.isalnum, line(maths, "", "."))) == sorted(filter(str.isalnum, printed))


# ---- what the listener hears after every step --------------------------------------------------

SO, ALSO = "So it is {} here.", "Also ist es {} hier."


def heard(written: str, language: str) -> str:
    """What is heard for the formula `written` in a sentence, the same on a second run."""
    before, after = (SO if language == "en" else ALSO).split("{}")
    document = build_document(
        read_epub(make_epub(f"<p>{before}<math>{written}</math>{after}</p>"), "book.epub")
    )
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    again = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    assert spoken_text(again) == spoken_text(first)
    return spoken_text(first).removeprefix(before).removesuffix(after)


@pytest.mark.parametrize(
    ("maths", "english", "german"),
    [
        (frac("1", "2"), "1 half", "ein halb"),
        (frac("3", "4"), "3 quarters", "3 Viertel"),
        (E_IS, "E equals m c squared", "E gleich m c Quadrat"),
        (sup("x", "3"), "x cubed", "x hoch 3"),
        (sup("10", "\u22123"), "10 to the power of minus 3", "10 hoch minus 3"),
        (sup("A", "\u22121"), "A to the power of minus 1", "A hoch minus 1"),
        (
            row("3\u00d7") + sup("10", "8"),
            "3 times 10 to the power of 8",
            "3 mal 10 hoch 8",
        ),
        (row("f(2)"), "f(2)", "f(2)"),
        (row("p<0.05"), "p less than 0.05", "p kleiner als 0 Komma 0 5"),
        (el("msubsup", row("x"), row("i"), row("2")), "x i squared", "x i Quadrat"),
        # an operand in brackets is no unit's number, and a limit no quantity
        (el("msqrt", row("2")) + row("m"), "√(2) m", "√(2) m"),
        (el("munderover", row("∑"), row("i=1"), row("m")), "the sum from i equals 1 to m of", None),
    ],
)
def test_a_formula_is_heard_as_its_parts(maths: str, english: str, german: str | None) -> None:
    assert heard(maths, "en") == english
    if german is not None:
        assert heard(maths, "de") == german


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (".", "So 1 half. x squared."),
        (" of it.", "So 1 half of it. x squared of it."),
        (" [3].", "So 1 half. x squared."),
        (" (Smith, 2019).", "So 1 half. x squared."),
        ("[3], so.", "So 1 half[3], so. x squared[3], so."),
        (", so.", "So 1 half, so. x squared, so."),
    ],
)
def test_what_follows_a_formula_is_read_as_after_a_word(after: str, expected: str) -> None:
    half, square = frac("1", "2"), sup("x", "2")
    body = f"<p>So <math>{half}</math>{after} <math>{square}</math>{after}</p>"
    document = build_document(read_epub(make_epub(body), "book.epub"))
    assert spoken_text(run_steps(document, StepContext("en"), strict=True).script()) == expected


LETTERS = string.ascii_letters + "αβγδελμνπρσφωΓΔΣΩΦ"
WORD = re.compile(r"[^\W\d_]{2,}")
# words that say what the formula prints
SAID = {
    "en": WORD.findall(
        "one half equals plus minus squared cubed to the power of less than bar "
        "over sum from integral"
    ),
    "de": WORD.findall(
        "ein halb gleich plus minus Quadrat hoch quer durch Summe Integral von bis über"
    ),
}


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize(
    "written",
    [
        lambda a: row(f"{a} m"),
        lambda a: row(f"2 {a} m"),
        lambda a: sup(a, "2") + row("m"),
        lambda a: row("3") + sup(a, "2") + row("g"),
        lambda a: frac("1", "2") + row(f"{a} m"),
        lambda a: frac(a, "m"),
        lambda a: row("2") + frac(a, "s") + row("m"),
        lambda a: row(f"{a}=2 m"),
        lambda a: row("2") + sub(a, "i"),
        lambda a: sub(a, "1") + sub("m", "2"),
        lambda a: el("msubsup", row(a), row("1"), row("2")),
        lambda a: sup("10", "6") + row(a),
        lambda a: el("msqrt", row("2")) + row(a),
        lambda a: el("munderover", row("∑"), row("i=1"), row(a)) + row("m"),
        lambda a: el("msubsup", row("∫"), row("0"), row("1")) + row(f"{a} d x"),
        lambda a: row("2") + el("mover", row(a), "<mo>¯</mo>") + row("g"),
    ],
)
def test_no_letter_becomes_a_unit_or_a_word_by_what_is_added(
    written: Callable[[str], str], language: str
) -> None:
    """Written "√2 m" a formula would be heard as "√2 metres", "2x y" as "2 times y"."""
    for letter in LETTERS:
        formula = written(letter)
        together = re.sub(r"<[^>]*>", "", formula)
        now = set(WORD.findall(heard(formula, language)))
        before = set(WORD.findall(heard(el("mtext", together), language)))
        assert now <= before.union(SAID[language]), letter


# ---- what stands inside the maths --------------------------------------------------------------


def test_the_runs_keep_the_tags_of_their_elements() -> None:
    page = read_epub(make_epub(f"<p>So <math>{frac('a+b', '2')}</math>.</p>"), "b").pages[0]
    runs = [(run.text, run.tags[-1]) for run in page.lines[0].runs]
    assert runs == [
        ("So ", "p"),
        ("(a ", "mi"),
        ("+ ", "mo"),
        ("b)\u2215", "mi"),
        ("2", "mn"),
        (".", "p"),
    ]


def test_a_page_marker_inside_maths_stands_before_the_same_character() -> None:
    marker = '<span epub:type="pagebreak" title="7"/>'
    body = f"<p>So <math>{row('a=')}{marker}{frac('b+c', '2')}</math> holds.</p>"
    page = read_epub(make_epub(body), "b").pages[0]
    (found,) = page.markers
    assert page.lines[0].text[found.offset :] == "(b + c)\u22152 holds."


@pytest.mark.parametrize("cut", ["<br/>", "<p></p>"])
def test_maths_cut_by_a_line_break_loses_nothing(cut: str) -> None:
    body = f"<p>So <math>{row('a=b')}<mrow>{row('c')}{cut}{row('d e')}</mrow>{sup('x', '2')}</math>"
    content = read_epub(make_epub(body + " end.</p>"), "b")
    assert [found.text for found in content.pages[0].lines] == ["So a = b c", "d e x^2 end."]


def test_deeply_nested_maths_keeps_its_plain_text() -> None:
    deep = "<mrow>" * 80 + "<mi>a</mi><mi>b</mi>" + "</mrow>" * 80
    assert line(frac("1", "2") + deep) == "1/2 ab"


def test_a_long_formula_is_read_in_linear_time() -> None:
    def body(size: int) -> str:
        nested = "<mrow>" * 50 + "{}" + "</mrow>" * 50
        return f"<p>So <math>{nested.format((frac('1', '2') + sup('x', '2')) * size)}</math>.</p>"

    def read(text: str) -> str:
        reader = PageReader(1, "c1.xhtml", Anchors())
        reader.read(text)
        return reader.page().lines[0].text

    assert_linear(read, body, 1_000)


def test_the_reader_before_ran_the_parts_together() -> None:
    """For a record made then (decision 17)."""
    reader = PageReader(1, "c1.xhtml", Anchors())
    reader.recorder = Recorder(frozenset(), older=True)
    reader.read(xhtml(f"<p>So <math>\n{frac('1', '2')}\n{E_IS}</math>.</p>"))
    assert [found.text for found in reader.page().lines] == ["So 12 E=mc2."]


def test_a_title_of_the_table_of_contents_is_written_the_same() -> None:
    maths = f"<math><semantics>\n{frac('1', '2')}\n<annotation>1/2</annotation></semantics></math>"
    entries = f'<li><a href="c1.xhtml">Rate {maths} and {maths}</a></li>'
    content = read_epub(make_epub("<p>a</p>", nav_entries=entries), "b")
    assert [entry.title for entry in content.outline] == ["Rate 1/2 and 1/2"]
