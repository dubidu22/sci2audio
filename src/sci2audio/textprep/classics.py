"""Ancient authors and their works as scholars shorten them: "Hom. Il. 1.1" is "Homer, Iliad
1, 1", and "Pl. Resp. 514a" "Plato, Republic 514a", no "respectively" (#3027). A work counts only
after its author, and both only before a number, since "Pol.", "Od." and "Rep." are other words'
short forms too. The authors and works are the usual ones of the dictionaries of antiquity; one
that could be two works ("Phaed.") is not listed."""

from __future__ import annotations

import re
from functools import cache
from typing import NamedTuple


class _Author(NamedTuple):
    """How an author is printed (patterns), and by the language the name and each work's."""

    printed: tuple[str, ...]
    name: dict[str, str]
    works: tuple[tuple[str, str, str], ...] = ()  # printed (a pattern), English, German


_AUTHORS = (
    _Author(
        (r"Hom\.",),
        {"en": "Homer", "de": "Homer"},
        ((r"Il\.", "Iliad", "Ilias"), (r"Od\.", "Odyssey", "Odyssee")),
    ),
    _Author(
        (r"Pl\.", r"Plat\."),
        {"en": "Plato", "de": "Platon"},
        (
            (r"Resp\.", "Republic", "Politeia"),
            (r"Rep\.", "Republic", "Politeia"),
            (r"Symp\.", "Symposium", "Symposion"),
            (r"Phd\.", "Phaedo", "Phaidon"),
            (r"Phdr\.", "Phaedrus", "Phaidros"),
            (r"Tht\.", "Theaetetus", "Theaitetos"),
            (r"Tim?\.", "Timaeus", "Timaios"),
            (r"Le?g\.", "Laws", "Nomoi"),
            (r"Ap\.", "Apology", "Apologie"),
            (r"Prt\.", "Protagoras", "Protagoras"),
            (r"Go?rg\.", "Gorgias", "Gorgias"),
            (r"Soph\.", "Sophist", "Sophistes"),
        ),
    ),
    _Author(
        (r"Arist\.", r"Aristot\."),
        {"en": "Aristotle", "de": "Aristoteles"},
        (
            (r"Eth\.\sNic\.", "Nicomachean Ethics", "Nikomachische Ethik"),
            (r"Eth\.\sEud\.", "Eudemian Ethics", "Eudemische Ethik"),
            (r"Pol\.", "Politics", "Politik"),
            (r"Meta?ph\.", "Metaphysics", "Metaphysik"),
            (r"Poet\.", "Poetics", "Poetik"),
            (r"Phy?s?\.", "Physics", "Physik"),
            (r"Rh(?:et)?\.", "Rhetoric", "Rhetorik"),
            (r"Cat\.", "Categories", "Kategorien"),
        ),
    ),
    _Author((r"Hdt\.",), {"en": "Herodotus", "de": "Herodot"}),
    _Author((r"Thuc\.", r"Thuk\."), {"en": "Thucydides", "de": "Thukydides"}),
    _Author((r"Polyb\.",), {"en": "Polybius", "de": "Polybios"}),
    _Author((r"Paus\.",), {"en": "Pausanias", "de": "Pausanias"}),
    _Author((r"Diod\.\sSic\.", r"Diod\."), {"en": "Diodorus Siculus", "de": "Diodor"}),
    _Author((r"Liv\.",), {"en": "Livy", "de": "Livius"}),
    _Author(
        (r"Verg\.", r"Virg\."),
        {"en": "Virgil", "de": "Vergil"},
        (
            (r"Aen\.", "Aeneid", "Aeneis"),
            (r"[Gg](?:eorg)?\.", "Georgics", "Georgica"),
            (r"[Ee]cl\.", "Eclogues", "Eklogen"),
        ),
    ),
    _Author(
        (r"Ov\.",),
        {"en": "Ovid", "de": "Ovid"},
        ((r"[Mm]et\.", "Metamorphoses", "Metamorphosen"), (r"[Ff]ast\.", "Fasti", "Fasti")),
    ),
    _Author(
        (r"Cic\.",),
        {"en": "Cicero", "de": "Cicero"},
        (
            (r"[Oo]ff\.", "De officiis", "De officiis"),
            (r"[Ff]in\.", "De finibus", "De finibus"),
            (r"[Rr]ep\.", "De re publica", "De re publica"),
            (r"[Ll]eg\.", "De legibus", "De legibus"),
            (r"[Tt]usc\.", "Tusculan Disputations", "Tusculanae disputationes"),
            (r"[Aa]tt\.", "Letters to Atticus", "Briefe an Atticus"),
        ),
    ),
    _Author(
        (r"Tac\.",),
        {"en": "Tacitus", "de": "Tacitus"},
        (
            (r"[Aa]nn\.", "Annals", "Annalen"),
            (r"[Hh]ist\.", "Histories", "Historien"),
            (r"Germ\.", "Germania", "Germania"),
            (r"Agr\.", "Agricola", "Agricola"),
        ),
    ),
    _Author(
        (r"Caes\.",),
        {"en": "Caesar", "de": "Caesar"},
        (
            (r"B\.?\s?[Gg](?:all)?\.", "Gallic War", "Gallischer Krieg"),
            (r"B\.?\s?[Cc]iv?\.", "Civil War", "Bürgerkrieg"),
        ),
    ),
    _Author(
        (r"Plut\.",), {"en": "Plutarch", "de": "Plutarch"}, ((r"Mor\.", "Moralia", "Moralia"),)
    ),
)
_A_PLACE = r"(?=\s\d)"  # both are read only where a place in the work follows
_PAIR = r"(?=\s[1-9]\d{0,2}[.,:]\d)"  # an author of one work, by book and chapter


@cache
def names(language: str) -> tuple[tuple[re.Pattern[str], str], ...]:
    """The rules that read an author and a work: a pattern with the group "short", its words."""
    rules = []
    for author in _AUTHORS:
        name = author.name[language]
        for printed in author.printed:
            for work, english, german in author.works:
                title = english if language == "en" else german
                rules.append(
                    (rf"(?<![\w.])(?P<short>{printed},?\s{work}){_A_PLACE}", f"{name}, {title}")
                )
            if not author.works:
                rules.append((rf"(?<![\w.])(?P<short>{printed}){_PAIR}", name))
        for work, english, german in author.works:  # "Plato, Resp. 514a"
            title = english if language == "en" else german
            rules.append((rf"\b{name},?\s(?P<short>{work}){_A_PLACE}", title))
    return tuple((re.compile(pattern), words) for pattern, words in rules)


@cache
def places(language: str) -> str:
    """A pattern for an author and a work before a book and a chapter, printed or read: their
    "1.1" and "1,1" are no decimals."""
    found = []
    for author in _AUTHORS:
        name = author.name[language]
        for work, english, german in author.works:
            title = english if language == "en" else german
            found.append(rf"(?:{'|'.join((*author.printed, name))}),?\s(?:{work}|{title})")
        if not author.works:
            found.append(rf"(?:{'|'.join((*author.printed, name))})")
    return "|".join(found)
