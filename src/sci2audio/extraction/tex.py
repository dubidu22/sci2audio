"""A formula typed in TeX inside a sentence, as MathML (#3089).

The page reader writes MathML as one line of text the steps read (`extraction/mathtext.py`,
#2479), so inline TeX only has to become the MathML of the same formula. This reads the part of
TeX that stands in sentences: letters, signs, names of functions, fractions, roots, indexes,
exponents, accents and upright, bold or blackboard letters.

A formula with a command or a shape not known here is not converted, so nothing is guessed: it
stays as typed. So does one that holds no command and no brace, which is its own text.
"""

from __future__ import annotations

import re
import unicodedata
from html import escape

MAX_DEPTH = 40  # groups inside groups; a formula nested deeper stays as typed

_CODE = re.compile(r"[\\{}~]")
_TOKEN = re.compile(r"\\(?:[A-Za-z]+|.)|\s+|.", re.DOTALL)

_GREEK = {
    **{
        "alpha": "\u03b1",
        "beta": "\u03b2",
        "gamma": "\u03b3",
        "delta": "\u03b4",
        "epsilon": "\u03b5",
        "zeta": "\u03b6",
    },
    **{
        "varepsilon": "\u03b5",
        "eta": "\u03b7",
        "theta": "\u03b8",
        "vartheta": "\u03b8",
        "iota": "\u03b9",
        "kappa": "\u03ba",
    },
    **{
        "varkappa": "\u03ba",
        "lambda": "\u03bb",
        "mu": "\u03bc",
        "nu": "\u03bd",
        "xi": "\u03be",
        "omicron": "\u03bf",
    },
    **{
        "pi": "\u03c0",
        "varpi": "\u03c0",
        "rho": "\u03c1",
        "varrho": "\u03c1",
        "sigma": "\u03c3",
        "varsigma": "\u03c3",
    },
    **{
        "tau": "\u03c4",
        "upsilon": "\u03c5",
        "phi": "\u03c6",
        "varphi": "\u03c6",
        "chi": "\u03c7",
        "psi": "\u03c8",
    },
    **{
        "omega": "\u03c9",
        "Gamma": "\u0393",
        "Delta": "\u0394",
        "Theta": "\u0398",
        "Lambda": "\u039b",
        "Xi": "\u039e",
    },
    **{
        "Pi": "\u03a0",
        "Sigma": "\u03a3",
        "Upsilon": "\u03a5",
        "Phi": "\u03a6",
        "Psi": "\u03a8",
        "Omega": "\u03a9",
    },
}
_LETTERS = {
    **_GREEK,
    **{
        "ell": "\u2113",
        "hbar": "\u0127",
        "infty": "\u221e",
        "emptyset": "\u2205",
        "varnothing": "\u2205",
        "aleph": "\u2135",
    },
    **{"imath": "i", "jmath": "j", "Re": "Re", "Im": "Im", "AA": "\u00c5", "degree": "\u00b0"},
}
_SIGNS = {
    **{
        "pm": "\u00b1",
        "mp": "\u2213",
        "times": "\u00d7",
        "div": "\u00f7",
        "cdot": "\u00b7",
        "ast": "\u2217",
        "star": "\u22c6",
    },
    **{
        "circ": "\u2218",
        "bullet": "\u2219",
        "oplus": "\u2295",
        "ominus": "\u2296",
        "otimes": "\u2297",
        "odot": "\u2299",
    },
    **{
        "le": "\u2264",
        "leq": "\u2264",
        "leqslant": "\u2264",
        "ge": "\u2265",
        "geq": "\u2265",
        "geqslant": "\u2265",
    },
    **{
        "ne": "\u2260",
        "neq": "\u2260",
        "approx": "\u2248",
        "sim": "\u223c",
        "simeq": "\u2243",
        "cong": "\u2245",
    },
    **{
        "equiv": "\u2261",
        "propto": "\u221d",
        "ll": "\u226a",
        "gg": "\u226b",
        "lesssim": "\u2272",
        "gtrsim": "\u2273",
    },
    **{
        "prec": "\u227a",
        "succ": "\u227b",
        "coloneqq": "\u2254",
        "in": "\u2208",
        "notin": "\u2209",
        "ni": "\u220b",
    },
    **{
        "subset": "\u2282",
        "supset": "\u2283",
        "subseteq": "\u2286",
        "supseteq": "\u2287",
        "subsetneq": "\u228a",
    },
    **{
        "cup": "\u222a",
        "cap": "\u2229",
        "setminus": "\u2216",
        "land": "\u2227",
        "wedge": "\u2227",
        "lor": "\u2228",
    },
    **{
        "vee": "\u2228",
        "neg": "\u00ac",
        "lnot": "\u00ac",
        "forall": "\u2200",
        "exists": "\u2203",
        "nexists": "\u2204",
    },
    **{
        "to": "\u2192",
        "rightarrow": "\u2192",
        "longrightarrow": "\u2192",
        "leftarrow": "\u2190",
        "gets": "\u2190",
    },
    **{
        "longleftarrow": "\u2190",
        "leftrightarrow": "\u2194",
        "Rightarrow": "\u21d2",
        "Longrightarrow": "\u21d2",
    },
    **{
        "implies": "\u21d2",
        "Leftarrow": "\u21d0",
        "Leftrightarrow": "\u21d4",
        "iff": "\u21d4",
        "mapsto": "\u21a6",
    },
    **{
        "uparrow": "\u2191",
        "downarrow": "\u2193",
        "rightleftharpoons": "\u21cc",
        "mid": "\u2223",
        "nmid": "\u2224",
    },
    **{
        "parallel": "\u2225",
        "perp": "\u22a5",
        "models": "\u22a8",
        "vdash": "\u22a2",
        "top": "\u22a4",
        "bot": "\u22a5",
    },
    **{
        "partial": "\u2202",
        "nabla": "\u2207",
        "angle": "\u2220",
        "triangle": "\u25b3",
        "prime": "\u2032",
    },
    **{
        "dagger": "\u2020",
        "ddagger": "\u2021",
        "ldots": "\u2026",
        "cdots": "\u2026",
        "dots": "\u2026",
        "dotsc": "\u2026",
    },
    **{"dotsb": "\u2026", "colon": ":", "therefore": "\u2234", "because": "\u2235", "lbrace": "{"},
    **{
        "rbrace": "}",
        "langle": "\u27e8",
        "rangle": "\u27e9",
        "lfloor": "\u230a",
        "rfloor": "\u230b",
    },
    **{
        "lceil": "\u2308",
        "rceil": "\u2309",
        "vert": "|",
        "lvert": "|",
        "rvert": "|",
        "Vert": "\u2016",
    },
    **{"lVert": "\u2016", "rVert": "\u2016", "bmod": "mod", "mod": "mod"},
    **{"{": "{", "}": "}", "|": "\u2016", "%": "%", "$": "$", "#": "#", "&": "&", "_": "_"},
}
_LARGE = {
    **{
        "sum": "\u2211",
        "prod": "\u220f",
        "coprod": "\u2210",
        "int": "\u222b",
        "iint": "\u222c",
        "iiint": "\u222d",
    },
    **{
        "oint": "\u222e",
        "bigcup": "\u22c3",
        "bigcap": "\u22c2",
        "bigoplus": "\u2a01",
        "bigotimes": "\u2a02",
    },
    **{"bigvee": "\u22c1", "bigwedge": "\u22c0"},
}
_LIMITS = frozenset({"lim", "liminf", "limsup", "max", "min", "sup", "inf", "argmax", "argmin"})
_FUNCTIONS = _LIMITS | {
    *("arccos", "arcsin", "arctan", "arg", "cos", "cosh", "cot", "coth", "csc", "deg", "det"),
    *("dim", "exp", "gcd", "hom", "ker", "lg", "ln", "log", "Pr", "sec", "sin", "sinh", "tan"),
    "tanh",
}
# a space somebody typed keeps two things apart ("10\\,\\mathrm{K}"), however thin it is drawn
_SPACES = frozenset({",", "thinspace", ":", ">", ";", " ", "~", "enspace", "quad", "qquad"})
_SPACE = '<mspace width="0.5em"/>'
_NOTHING = frozenset(
    {"displaystyle", "textstyle", "scriptstyle", "limits", "nolimits", "!", "/", "nonumber"}
)
_SIZES = frozenset(
    {"left", "right", "middle", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "bigm"}
    | {"Bigl", "Bigr", "Bigm", "biggl", "biggr", "Biggl", "Biggr"}
)
_WORDS = frozenset({"mathrm", "mathsf", "mathtt", "mathit", "operatorname"})  # letters as a name
_FACES = frozenset(
    {"mathbf", "mathcal", "mathscr", "mathfrak", "mathnormal", "boldsymbol", "bm", "pmb"}
)
_TEXTS = frozenset({"text", "textrm", "textnormal", "textup", "textbf", "textit", "mbox"})
_BOARD = {
    "C": "\u2102",
    "H": "\u210d",
    "N": "\u2115",
    "P": "\u2119",
    "Q": "\u211a",
    "R": "\u211d",
    "Z": "\u2124",
}
_ACCENTS = {
    **{"hat": "\u0302", "widehat": "\u0302", "bar": "\u0304", "overline": "\u0304"},
    **{"tilde": "\u0303", "widetilde": "\u0303", "vec": "\u20d7", "dot": "\u0307"},
    **{"ddot": "\u0308", "check": "\u030c", "breve": "\u0306"},
}
_LOOSE = {
    "\u0302": "^",
    "\u0304": "\u00af",
    "\u0303": "~",
    "\u20d7": "\u2192",
}  # over more than a letter
_NEGATED = {
    **{
        "=": "\u2260",
        "in": "\u2209",
        "subset": "\u2284",
        "subseteq": "\u2288",
        "equiv": "\u2262",
        "sim": "\u2241",
    },
    **{"exists": "\u2204", "mid": "\u2224", "approx": "\u2249"},
}


class _Unknown(Exception):
    """The formula holds something not known here."""


def mathml(tex: str) -> str | None:
    """The MathML of `tex`, or None where the formula is to stay as typed."""
    if not _CODE.search(tex):
        return None
    try:
        return f"<math>{_Reader(tex).row(None, 0, False)}</math>"
    except _Unknown:
        return None


def _element(name: str, text: str) -> str:
    return f"<{name}>{escape(text, quote=False)}</{name}>"


class _Reader:
    def __init__(self, tex: str) -> None:
        self.tokens = _TOKEN.findall(tex)
        self.at = 0

    def _peek(self) -> str:
        """The next piece that is no white space, "" at the end."""
        while self.at < len(self.tokens) and self.tokens[self.at].isspace():
            self.at += 1
        return self.tokens[self.at] if self.at < len(self.tokens) else ""

    def _next(self) -> str:
        piece = self._peek()
        self.at += 1
        return piece

    def row(self, end: str | None, depth: int, words: bool) -> str:
        """Everything up to `end`, or to the formula's end; `words`: letters side by side are
        one name."""
        if depth > MAX_DEPTH:
            raise _Unknown
        out = []
        while piece := self._next():
            if piece == end:
                return "".join(out)
            out.append(self._with_scripts(piece, depth, words))
        if end is not None:
            raise _Unknown
        return "".join(out)

    def _with_scripts(self, piece: str, depth: int, words: bool) -> str:
        """An atom with its index and exponent."""
        if piece in ("^", "_", "'"):  # "{}^{13}C" is typed "^{13}C" too
            self.at -= 1
            base = "<mrow></mrow>"
        else:
            base = self._atom(piece, depth, words)
        if not base:
            return ""
        lowered = raised = ""
        primes = 0
        while (sign := self._peek()) in ("^", "_", "'", "\\limits", "\\nolimits"):
            self.at += 1
            if sign == "_" and not lowered:
                lowered = self._argument(depth, words)
            elif sign == "^" and not raised:
                raised = self._exponent(depth, words)
            elif sign == "'" and not raised:
                primes += 1
            elif sign[0] != "\\":
                raise _Unknown  # "x^a^b", as TeX has it
        if primes:
            raised = f"<mrow><mo>{'\u2032' * primes}</mo>{raised}</mrow>"
        beside = piece[1:] in _LIMITS or piece[1:] in _LARGE
        both, under, over = (
            ("munderover", "munder", "mover") if beside else ("msubsup", "msub", "msup")
        )
        if lowered and raised:
            return f"<{both}>{base}{lowered}{raised}</{both}>"
        if lowered:
            return f"<{under}>{base}{lowered}</{under}>"
        return f"<{over}>{base}{raised}</{over}>" if raised else base

    def _exponent(self, depth: int, words: bool) -> str:
        start = self.at
        if self._next() == "{" and self._next() == "\\circ" and self._next() == "}":
            return "<mo>\u00b0</mo>"
        self.at = start
        if self._peek() == "\\circ":
            self.at += 1
            return "<mo>\u00b0</mo>"
        return self._argument(depth, words)

    def _argument(self, depth: int, words: bool) -> str:
        """One piece or one group: "\\frac12" is a half and "x^10" is x¹0."""
        if depth > MAX_DEPTH:
            raise _Unknown
        piece = self._next()
        if piece == "{":
            return f"<mrow>{self.row('}', depth + 1, words)}</mrow>"
        if piece in ("", "}", "^", "_", "'"):
            raise _Unknown
        if piece.isdecimal():
            return _element("mn", piece)
        written = self._atom(piece, depth + 1, False)
        if not written:
            raise _Unknown
        return written

    def _atom(self, piece: str, depth: int, words: bool) -> str:
        if piece == "{":
            return f"<mrow>{self.row('}', depth + 1, words)}</mrow>"
        if piece[0] == "\\" and len(piece) > 1:
            return self._command(piece[1:], depth, words)
        if piece.isdecimal() or (piece == "." and self._digit_at(self.at)):
            return self._number(piece)
        if piece == "~":
            return _SPACE
        if piece in ("}", "$", "%", "&", "#", "\\"):
            raise _Unknown
        if piece.isalpha():
            while words and self.at < len(self.tokens) and self.tokens[self.at].isalnum():
                piece += self.tokens[self.at]
                self.at += 1
            if words and len(piece) == 1:
                return f'<mi mathvariant="normal">{piece}</mi>'
            return _element("mi", piece)
        return _element("mo", "\u2212" if piece == "-" else piece)

    def _digit_at(self, at: int) -> bool:
        return at < len(self.tokens) and self.tokens[at].isdecimal()

    def _number(self, piece: str) -> str:
        """A number with its point, or its comma where TeX is told so: "0{,}05"."""
        number = [piece]
        while self.at < len(self.tokens):
            if self._digit_at(self.at):
                number.append(self.tokens[self.at])
                self.at += 1
            elif self.tokens[self.at] == "." and "." not in number and self._digit_at(self.at + 1):
                number.append(".")
                self.at += 1
            elif self.tokens[self.at : self.at + 3] == ["{", ",", "}"] and self._digit_at(
                self.at + 3
            ):
                number.append(",")
                self.at += 3
            else:
                break
        return _element("mn", "".join(number))

    def _command(self, name: str, depth: int, words: bool) -> str:
        if name in _LETTERS:
            return _element("mi", _LETTERS[name])
        if name in _LARGE or name in _SIGNS:
            return _element("mo", _LARGE.get(name) or _SIGNS[name])
        if name in _FUNCTIONS:
            return _element("mi", name)
        if name in _SPACES:
            return _SPACE
        if name in _NOTHING:
            return ""
        if name in _SIZES:
            if self._peek() == ".":  # "\left." draws nothing
                self.at += 1
            return ""
        if name in _TEXTS:
            return self._text()
        if name in _ACCENTS:
            return self._accented(_ACCENTS[name], depth)
        if name in _WORDS or name in _FACES:
            if name == "operatorname" and self._peek() == "*":
                self.at += 1
            if name in _FACES:
                return self._argument(depth, words)
            return self._name(depth)
        return self._shape(name, depth)

    def _name(self, depth: int) -> str:
        if self._next() != "{":
            self.at -= 1
            return self._argument(depth, True)
        return f"<mrow>{self.row('}', depth + 1, True)}</mrow>"

    def _shape(self, name: str, depth: int) -> str:
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            over = self._argument(depth, False)
            return f"<mfrac>{over}{self._argument(depth, False)}</mfrac>"
        if name == "binom":
            over = self._argument(depth, False)
            under = self._argument(depth, False)
            return (
                f'<mrow><mo>(</mo><mfrac linethickness="0">{over}{under}</mfrac><mo>)</mo></mrow>'
            )
        if name == "sqrt":
            if self._peek() != "[":
                return f"<msqrt>{self._argument(depth, False)}</msqrt>"
            self.at += 1
            index = self.row("]", depth + 1, False)
            return f"<mroot>{self._argument(depth, False)}<mrow>{index}</mrow></mroot>"
        if name in ("overset", "stackrel", "underset"):
            beside = self._argument(depth, False)
            shape = "munder" if name == "underset" else "mover"
            return f"<{shape}>{self._argument(depth, False)}{beside}</{shape}>"
        if name == "mathbb":
            letter = re.fullmatch(
                r"<mrow><m[in]>(.)</m[in]></mrow>|<m[in]>(.)</m[in]>", self._argument(depth, False)
            )
            if letter is None:
                raise _Unknown
            plain = letter[1] or letter[2]
            return _element("mi", _BOARD.get(plain, plain))
        if name == "not":
            sign = _NEGATED.get(self._next().removeprefix("\\"))
            if sign is not None:
                return _element("mo", sign)
        if name == "pmod":
            return f"<mrow><mo>(</mo><mo>mod</mo>{self._argument(depth, False)}<mo>)</mo></mrow>"
        raise _Unknown

    def _text(self) -> str:
        """The words of "\\text{...}" as typed."""
        if self._next() != "{":
            raise _Unknown
        words = []
        while self.at < len(self.tokens):
            piece = self.tokens[self.at]
            self.at += 1
            if piece == "}":
                return _element("mtext", "".join(words))
            if piece in ("\\ ", "~"):
                piece = " "
            elif piece in ("\\%", "\\$", "\\#", "\\&", "\\_"):
                piece = piece[1:]
            elif piece[0] in "\\{$":
                break
            words.append(piece)
        raise _Unknown

    def _accented(self, mark: str, depth: int) -> str:
        """A letter with its mark as one character where there is one, else the mark over the
        whole."""
        base = self._argument(depth, False)
        letter = re.fullmatch(r"(?:<mrow>)?<mi>([^<])</mi>(?:</mrow>)?", base)
        if letter is not None:
            return _element("mi", unicodedata.normalize("NFC", letter[1] + mark))
        if mark not in _LOOSE:
            raise _Unknown
        return f"<mover>{base}<mo>{_LOOSE[mark]}</mo></mover>"
