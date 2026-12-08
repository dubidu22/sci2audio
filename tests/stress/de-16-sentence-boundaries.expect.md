# de-16 sentence boundaries: what to listen for

Each script line is one sentence: a full stop, question mark or exclamation mark ends it before a capital, a digit or an opening mark, but not after a German abbreviation, a title or an initial before a name; after an ordinal or a unit with a full stop only a sentence opener of `data/de/sentence_openers.toml` starts a new sentence, since German capitalises every noun (D-98, D-530, D-719). Listen for a pause in the middle of a name or a citation and for two sentences run together.

| Printed | Expected reading | Status |
|---|---|---|
| `begann am 3. Mai 2023` | "am dritten Mai 2023", no cut after "3." | handled: numbers |
| `endete im 3. Quartal. Danach prüften` | "im dritten Quartal.", then a new sentence "Danach prüften ..." | handled: utterances |
| `Danach prüften Prof. Dr. Hagedorn` | "Professor Doktor Hagedorn", no cut | handled: abbreviations |
| `und Dr. med. Brandt die Protokolle` | "und Doktor medizin Brandt die Protokolle" (or "Dr. med." read as one title), no cut; today "Dr. med." is left as printed and the line is cut after "med.", so "Brandt die Protokolle ..." starts a sentence of its own | new |
| `dauerte 2 Std. Danach folgte` | "2 Stunden.", then a new sentence "Danach folgte ..." | handled: utterances |
| `etwa 15 Min. Die Kinder` | "etwa 15 Minuten.", then a new sentence | handled: utterances |
| `wobei Frau Dipl.-Päd. H. Lindqvist jede Gruppe` | "Frau Diplompädagogin H. Lindqvist", no cut; today "Dipl.-Päd." stays as printed and the sentence is cut after it, before the initial | new |
| `ca. 240 Kinder aus Nr. 5 bis Nr. 9 der` | "zirka 240 Kinder aus Nummer 5 bis Nummer 9", no cut | handled: abbreviations |
| `Wie Müller et al. (2019) Bildung verstehen, prägte` | "Wie Müller et al. Bildung verstehen, prägte ...", one sentence, no cut before the noun "Bildung" | handled: utterances (#488) |
| `z. B. Schulen in freier Trägerschaft` | "zum Beispiel Schulen", no cut before the noun | handled: abbreviations |
| `d. h. Kinder der zweiten Klasse` | "das heißt Kinder", no cut | handled: abbreviations |
| `Tonaufnahmen usw. Die Kategorien` | "Tonaufnahmen und so weiter.", then a new sentence "Die Kategorien ..." | handled: utterances |
| `von Okafor (2018), S. 12 f. Die Kodierung` | "von Okafor, Seite 12 folgende.", then a new sentence | handled: abbreviations |
| `auf § 4 Abs. 2. Abs. 3 regelt` | "auf § 4 Absatz 2.", then a new sentence "Absatz 3 regelt ..." (the same label twice, #479); "§" is left to the voice | handled: utterances |
| `(Abbildung 1. Die Verteilung ist rechtsschief.) und` | a cut after "Abbildung 1." inside the bracket, the same as without it; the shape #1313 names, which cuts right today | handled: utterances |
| `lag bei 4,2 Minuten. Das Maximum` | "4 Komma 2 Minuten.", then a new sentence | handled: numbers |
| `sagte: „Das Buch war viel zu lang.“ Ein Junge` | the sentence ends after the closing „…“ quote | handled: utterances |
| `seien „genau richtig“. Eine Lehrerin` | the sentence ends after the full stop outside the quote | handled: utterances |
| `„Wer liest heute vor?“ ‚Ich!‘, rief` | a cut after "vor?“" before the low single quote, which opens a sentence as „ does | handled: utterances (#1314) |
| `zögerte lange. ‚Muss ich wirklich laut lesen?‘, fragte` | a cut after "lange." before "‚Muss" | handled: utterances (#1314) |
| `Warum lasen manche Kinder langsamer als erwartet? Die Antwort` | a cut after "?" | handled: utterances |
| `nicht einfach! Ein Teil` | a cut after "!" | handled: utterances |
| `denn am Vormittag lasen die meisten Kinder` | one sentence of over 400 characters, cut once for the voice at a comma before "weil" (a clause opener), heard as a short pause | handled: utterances |
| `Hagedorn u. a. (2021) Kapitel 4 beschreibt` | "Hagedorn und andere Kapitel 4 beschreibt", no cut before the noun "Kapitel" | handled: abbreviations |
