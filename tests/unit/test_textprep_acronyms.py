"""The definitions a paper makes of its own terms, `Long Form (ABBR)` (#346, #1701) and
`ABBR (Long Form)` (#1702), in English and German: the strict match of the spec's decisions 4
to 6. Anything looser defines nothing."""

import pytest

from sci2audio.textprep.acronyms import Definition, find_definitions


def _found(text: str, language: str = "en") -> list[tuple[str, str]]:
    return [(found.short, found.long) for found in find_definitions(text, language)]


@pytest.mark.parametrize(
    ("text", "short", "long"),
    [
        ("We train a Multi-Layer Perceptron (MLP).", "MLP", "Multi-Layer Perceptron"),
        ("We use natural language processing (NLP) here.", "NLP", "natural language processing"),
        # the long form is the shortest that fits
        (
            "the Privacy Policy Language Understanding Evaluation (PLUE) benchmark",
            "PLUE",
            "Policy Language Understanding Evaluation",
        ),
        # a small word gives a letter or none
        ("a Region of Interest (ROI) is drawn", "ROI", "Region of Interest"),
        ("the Internet of the Things (IT) is", "IT", "Internet of the Things"),
        ("in terms of distance to agreement (DTA) differences", "DTA", "distance to agreement"),
        # the parts of a hyphenated word are words
        ("a named-entity recognition (NER) dataset", "NER", "named-entity recognition"),
        (
            "a probabilistic context-free grammar (PCFG).",
            "PCFG",
            "probabilistic context-free grammar",
        ),
        # ... and a part after a hyphen may give no letter
        (
            "with non-negative matrix factorization (NMF)",
            "NMF",
            "non-negative matrix factorization",
        ),
        # a lower-case letter of the short form is a word's first letter too
        (
            "functional Magnetic Resonance Imaging (fMRI)",
            "fMRI",
            "functional Magnetic Resonance Imaging",
        ),
        # no space, a line break, or a second bracket after it
        ("Verb Phrase Ellipsis(VPE)", "VPE", "Verb Phrase Ellipsis"),
        ("the orbital Hall effect\n(OHE) is", "OHE", "orbital Hall effect"),
        ("Verb Phrase Ellipsis (VPE)(Bos and Spenader, 2011):", "VPE", "Verb Phrase Ellipsis"),
    ],
)
def test_a_long_form_before_a_bracket_with_its_letters_is_a_definition(
    text: str, short: str, long: str
) -> None:
    assert _found(text) == [(short, long)]


def test_a_definition_says_where_its_long_form_and_its_bracket_stand() -> None:
    text = "We train a Multi-Layer Perceptron (MLP). The MLP has two layers."
    assert find_definitions(text, "en") == [
        Definition(
            "MLP",
            "Multi-Layer Perceptron",
            plural=False,
            start=11,
            bracket=33,
            inside=35,
            rest=38,
            end=39,
            plain="Multi-Layer Perceptron",
        )
    ]
    assert text[33:39] == " (MLP)"
    assert text[35:38] == "MLP"


def test_a_definition_with_the_short_form_first_says_where_both_stand() -> None:
    text = "We train an MLP (Multi-Layer Perceptron) on it."
    (found,) = find_definitions(text, "en")
    assert found == Definition(
        "MLP",
        "Multi-Layer Perceptron",
        plural=False,
        start=12,
        bracket=15,
        inside=17,
        rest=39,
        end=40,
        short_first=True,
        plain="Multi-Layer Perceptron",
    )
    assert (text[12:15], text[15:17], text[17:39]) == ("MLP", " (", "Multi-Layer Perceptron")


@pytest.mark.parametrize(
    ("text", "short", "long", "plural"),
    [
        ("We train an MLP (Multi-Layer Perceptron) here.", "MLP", "Multi-Layer Perceptron", False),
        ("the ROI (Region of Interest) is", "ROI", "Region of Interest", False),
        ("PLMs (pre-trained language models) are", "PLM", "pre-trained language models", True),
        (
            "an MLP (Multi-Layer Perceptron; Rosenblatt, 1958) is",
            "MLP",
            "Multi-Layer Perceptron",
            False,
        ),
        ("an MLP\n(Multi-Layer Perceptron) is", "MLP", "Multi-Layer Perceptron", False),
        (
            "the PLUE (Policy Language Understanding Evalua-\ntion) is",
            "PLUE",
            "Policy Language Understanding Evalua- tion",
            False,
        ),
    ],
)
def test_a_short_form_before_a_bracket_with_its_long_form_is_a_definition(
    text: str, short: str, long: str, plural: bool
) -> None:
    (found,) = find_definitions(text, "en")
    assert (found.short, found.long, found.plural, found.short_first) == (short, long, plural, True)


@pytest.mark.parametrize(
    "text",
    [
        # the bracket must hold the long form and nothing before it, all of whose words fit
        "an MLP (the Multi-Layer Perceptron) is",
        "an MLP (a Multi-Layer Perceptron) is",
        "the PLUE (Privacy Policy Language Understanding Evaluation) is",
        "an MLP (Multi-Layer big Perceptron) is",
        "an MLP (Multi-Layer Perceptron of) is",
        "an MLP (see Multi-Layer Perceptron) is",
        "an MLP (Multi-Layer Perceptron is",  # never closed
        # the short form is a word of its own with at least two capitals
        "an eMLP-MLP (Multi-Layer Perceptron) is",
        "the Mlp (Multi-Layer Perceptron) is",
        "the T5A (text-to-text transformer) is",
        "the XML (eXtensible Markup Language) is",
        "the MLP (2 layers) is",
    ],
)
def test_a_short_form_first_with_anything_looser_defines_nothing(text: str) -> None:
    assert _found(text) == []


@pytest.mark.parametrize(
    ("text", "short", "long"),
    [
        (
            "ob die Transport-Layer-Security (TLS) korrekt ist",
            "TLS",
            "Transport-Layer-Security",
        ),
        ("das Domain-Name-System (DNS) ist alt", "DNS", "Domain-Name-System"),
        (
            "mit HTTP Strict Transport Security (HSTS) gesichert",
            "HSTS",
            "HTTP Strict Transport Security",
        ),
        ("Content-Distribution-Networks (CDNs) liefern", "CDN", "Content-Distribution-Networks"),
        # German small words give a letter or none
        ("der Verband der Elektrotechnik (VDE) prüft", "VDE", "Verband der Elektrotechnik"),
        (
            "die Gesellschaft für Informatik und Recht (GIR) tagt",
            "GIR",
            "Gesellschaft für Informatik und Recht",
        ),
        ("ob TLS (Transport-Layer-Security) korrekt ist", "TLS", "Transport-Layer-Security"),
    ],
)
def test_a_german_definition_is_the_same_strict_match_with_german_small_words(
    text: str, short: str, long: str
) -> None:
    assert _found(text, "de") == [(short, long)]


@pytest.mark.parametrize(
    "text",
    [
        # letters from inside a compound define nothing in German either (#1702)
        "gemäß § 903 des Bürgerlichen Gesetzbuches (BGB) gilt",
        "nach dem Strafgesetzbuch (StGB) strafbar",
        "das Telemediengesetz (TMG) gilt",
        "die Datenschutz-Grundverordnung (DSGVO) gilt",
        "nach § 9 Bundesdatenschutz (BDSG) gilt",
        "das Gesetz gegen den unlauteren Wettbewerb (UWG) gilt",
        "die Transportverschlüsselung (STARTTLS) fehlt",
    ],
)
def test_a_german_short_form_from_inside_a_compound_defines_nothing(text: str) -> None:
    assert _found(text, "de") == []


@pytest.mark.parametrize(
    ("text", "short", "rest"),
    [
        # the ruling of 4 Dec 2026 on #1701: the short form is the bracket's first item
        (
            "recurrent neural network grammars (RNNGs; Dyer et al., 2016; Kuncoro et al., 2017)",
            "RNNG",
            "; Dyer et al., 2016; Kuncoro et al., 2017",
        ),
        ("a Multi-Layer Perceptron (MLP, Rosenblatt 1958) is", "MLP", ", Rosenblatt 1958"),
        ("a Multi-Layer Perceptron (MLP; see Smith (2019)) is", "MLP", "; see Smith (2019)"),
    ],
)
def test_a_bracket_may_go_on_after_the_short_form_with_a_semicolon_or_comma(
    text: str, short: str, rest: str
) -> None:
    (found,) = find_definitions(text, "en")
    assert found.short == short
    assert text[found.rest : found.end] == rest + ")"


def test_a_word_split_at_a_line_end_is_one_word_of_the_long_form() -> None:
    text = "the Pol-\nicy Language Understanding Evalua-\ntion (PLUE) benchmark"
    (found,) = find_definitions(text, "en")
    assert (found.short, found.long) == ("PLUE", "Pol- icy Language Understanding Evalua- tion")
    again = find_definitions("Policy Language Understanding Evaluation (PLUE)", "en")[0]
    assert found.key == again.key


def test_a_bracket_with_a_plural_s_defines_the_short_form_without_it() -> None:
    text = "pre-trained language models (PLMs) mostly use"
    (found,) = find_definitions(text, "en")
    assert (found.short, found.long, found.plural) == ("PLM", "pre-trained language models", True)
    singular = find_definitions("a pre-trained language model (PLM)", "en")[0]
    assert found.key == singular.key


@pytest.mark.parametrize(
    "text",
    [
        "The MLP has two layers.",  # no bracket
        "our model (MLP) is small",  # no long form before it
        "a verb-phrase ellipsis (VP ellipsis) requires",  # the bracket holds more
        "a Multi-Layer Perceptron (MLP: Rosenblatt, 1958) is",  # goes on with no ";" or ","
        "a Multi-Layer Perceptron (MLP / perceptron) is",
        "a Multi-Layer Perceptron (MLP; Rosenblatt, 1958 is",  # never closed
        "a Multi-Layer Perceptron (Rosenblatt, 1958; MLP) is",  # not the first item
        "a text-to-text transformer (T5A) is",  # a digit
        "115 Online Privacy Policies (OPP-115)",
        "a Convolutional Network (ConvNet) is",  # letters from inside a word
        "the eXtensible Markup Language (XML)",
        "the European Society for Radiotherapy and Oncology (ESTRO)",
        "the Telemediengesetz (TMG) applies",
        "a Multi-Layer Perceptron (Mlp)",  # fewer than two capitals
        "a very long form of words (ABCDEFGHIJK)",  # more than ten letters
        "a Multi-Layer, Perceptron (MLP)",  # a comma inside the long form
        "Multi-Layer. Perceptron (MLP)",
        "a Multi-Layer Perceptron of (MLP)",  # a small word gives no last letter
        "a Multi-Layer big Perceptron (MLP)",  # a word that gives no letter
        "a pre-Multi Layer Perceptron (MLP)",  # the long form starts inside a hyphenated word
        "GPT-3 models (GPT)",
        "the product is defined as: (AB)",
    ],
)
def test_anything_looser_defines_nothing(text: str) -> None:
    assert _found(text) == []


def test_each_definition_of_a_text_is_found_in_order() -> None:
    text = (
        "The orbital Hall effect (OHE), a flow of orbital angular momentum (OAM), is seen in "
        "transition metal dichalcogenides (TMDs)."
    )
    assert _found(text) == [
        ("OHE", "orbital Hall effect"),
        ("OAM", "orbital angular momentum"),
        ("TMD", "transition metal dichalcogenides"),
    ]


def test_a_language_without_its_small_words_here_has_no_definitions() -> None:
    assert _found("Transport-Layer-Security (TLS)", "fr") == []
    assert _found("Transport-Layer-Security (TLS)", "de-AT") == [
        ("TLS", "Transport-Layer-Security")
    ]
    assert _found("Multi-Layer Perceptron (MLP)", "en-GB") == [("MLP", "Multi-Layer Perceptron")]


@pytest.mark.parametrize(
    ("text", "language", "short", "long"),
    [
        # the ruling of 4 Dec 2026 on #1747: a long form printed as a list of three or more
        # items, each of whose words gives a letter, with "and"/"or" before its last item
        (
            "on Western, Educated, Industrialized, Rich, and Democratic (WEIRD) samples",
            "en",
            "WEIRD",
            "Western, Educated, Industrialized, Rich, and Democratic",
        ),
        (
            "Western, Educated, Industrialized, Rich and Democratic (WEIRD)",
            "en",
            "WEIRD",
            "Western, Educated, Industrialized, Rich and Democratic",
        ),
        (
            "set Specific, Measurable, Achievable, Relevant, Time-bound (SMART) goals",
            "en",
            "SMART",
            "Specific, Measurable, Achievable, Relevant, Time-bound",
        ),
        ("Findable, Accessible, Interoperable, or Reusable (FAIR)", "en", "FAIR", None),
        # an item of several words, each of which gives a letter, and a line break
        (
            "Strengths, Weaknesses,\nOpportunities, and Threats (SWOT)",
            "en",
            "SWOT",
            "Strengths, Weaknesses, Opportunities, and Threats",
        ),
        ("Natural Language, Vision, and Speech (NLVS) work", "en", "NLVS", None),
        (
            "Ziele, die spezifisch, messbar, attraktiv, realistisch und terminiert (SMART) sind",
            "de",
            "SMART",
            "spezifisch, messbar, attraktiv, realistisch und terminiert",
        ),
        ("Bund, Länder, Kreise oder Gemeinden (BLKG)", "de", "BLKG", None),
    ],
)
def test_a_long_form_printed_as_a_list_defines_its_short_form(
    text: str, language: str, short: str, long: str | None
) -> None:
    (found,) = find_definitions(text, language)
    assert found.short == short
    expected = long or text[: text.index(" (")]
    assert found.long == expected
    assert text[found.start : found.bracket].split() == expected.split()


@pytest.mark.parametrize(
    ("text", "language"),
    [
        # two items are no list
        ("a Multi-Layer, Perceptron (MLP)", "en"),
        ("Rich, and Democratic (RD)", "en"),
        # the list word gives no letter
        ("Rich, Old, and Rare (ROAR)", "en"),
        ("Bund, Länder oder Gemeinden (BLOG)", "de"),
        # a word that gives no letter, a small word too
        ("Western, Educated, very Rich, and Democratic (WERD)", "en"),
        ("Western, Educated, Industrialized, Rich, and Democratic (WEIRDX)", "en"),
        ("Rules of Law, Order, and Justice (RLOJ)", "en"),
        # "and" or "or" before an item that is not the last one
        ("Western and Educated, Industrialized, Rich (WEIR)", "en"),
        ("Western, Educated, Industrialized and Rich, Democratic (WEIRD)", "en"),
        ("Western, and Educated, and Industrialized (WEI)", "en"),
        # a list across a sentence's end, or with anything but a comma between items
        ("Western. Educated, Industrialized, Rich, and Democratic (WEIRD)", "en"),
        ("Western; Educated, Industrialized, Rich, and Democratic (WEIRD)", "en"),
        ("Western ,Educated, Industrialized, Rich, and Democratic (WEIRD)", "en"),
        ("Western,Educated, Industrialized, Rich, and Democratic (WEIRD)", "en"),
        # a list word in the wrong language
        ("Western, Educated, Industrialized, Rich, und Democratic (WEIRD)", "en"),
        # the short form comes first: its bracket's first item ends at the first comma
        ("WEIRD (Western, Educated, Industrialized, Rich, and Democratic) samples", "en"),
    ],
)
def test_a_list_that_is_not_a_long_form_defines_nothing(text: str, language: str) -> None:
    assert _found(text, language) == []


def test_a_long_form_printed_as_a_list_is_the_same_long_form_without_its_commas() -> None:
    listed = "Western, Educated, Industrialized, Rich and Democratic (WEIRD)"
    plain = "Western Educated Industrialized Rich and Democratic (WEIRD)"
    assert find_definitions(listed, "en")[0].key == find_definitions(plain, "en")[0].key
