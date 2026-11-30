# de-02 line-end hyphens: what to listen for

A hyphen at a line end only splits a word unless it belongs to the word: a compound written with a hyphen, a name, an abbreviation before its compound, or a suspended hyphen before "und" or "oder" (Ergänzungsstrich), which keeps its space. A hard wrap is read as a space, and a blank or space-only line ends a paragraph (TP-02, #96, #240).

| Printed | Expected reading | Status |
|---|---|---|
| `Seine\nSchulen, Personen und Zahlen` | "Seine Schulen, Personen und Zahlen" (a hard wrap is read as a space) | handled: layout |
| `der Datenschutz-Grundverord-\nnung müssen` | "der Datenschutz-Grundverordnung müssen" (a hyphenated compound split again, #240) | handled: line-end hyphens |
| `die Bildungs-\nforschung ist` | "die Bildungsforschung ist" (a compound split at its seam, the hyphen goes) | handled: line-end hyphens |
| `Angebote der Kinder-\noder Jugendhilfe` | "Angebote der Kinder- oder Jugendhilfe" (a suspended hyphen keeps its space) | handled: line-end hyphens |
| `über eine E-Mail-\nAdresse der Eltern` | "über eine E-Mail-Adresse der Eltern" | handled: line-end hyphens |
| `schriftlicher Einwilli-\ngung` | "schriftlicher Einwilligung" | handled: line-end hyphens |
| `Die Fachkräfte der Sozial-\nund Kulturpädagogik` | "Die Fachkräfte der Sozial- und Kulturpädagogik" | handled: line-end hyphens |
| `mit einem Max-\nPlanck-Institut` | "mit einem Max-Planck-Institut" | handled: line-end hyphens |
| `einem DFG-\ngeförderten Verbund` | "einem DFG-geförderten Verbund" (an abbreviation before a small letter: the hyphen stays) | handled: line-end hyphens |
| `Verbund aus Baden-\nWürttemberg` | "Verbund aus Baden-Württemberg" | handled: line-end hyphens |
| `in\neiner deutsch-\nfranzösischen Vergleichsstudie` | "in einer deutsch-französischen Vergleichsstudie" (an adjective pair, #223) | handled: line-end hyphens |
| `Fragen zur Corona-\nPandemie gestrichen` | "Fragen zur Corona-Pandemie gestrichen" | handled: line-end hyphens |
| `für die Lehramts-\nstudierenden` | "für die Lehramtsstudierenden" | handled: line-end hyphens |
| `die Vor-\nund Nachteile` | "die Vor- und Nachteile" | handled: line-end hyphens |
| `	Die Teilnahme an den Nachmittagsangeboten` | "Die Teilnahme an den Nachmittagsangeboten", a paragraph of its own (it starts with a tab) | handled: layout |
| `An Schu-\nlen mit gebundenem Ganztag` | "An Schulen mit gebundenem Ganztag" | handled: line-end hyphens |
| `die Hälfte der Schüler-\ninnen und Schüler` | "die Hälfte der Schülerinnen und Schüler" (not "Schüler- innen": "innen" is no word that "und" could pair with) | handled: line-end hyphens |
| `die Anmeldungen\nim Herbst ab-\nund im Frühjahr wieder zunahmen` | "im Herbst ab- und im Frühjahr wieder zunahmen" (a suspended prefix on a line of its own) | handled: line-end hyphens |
| `eine 100-\nprozentig vorhersehbare Folge` | "eine 100-prozentig vorhersehbare Folge" (a number before its compound) | handled: line-end hyphens |
| `anders gelöst wird.\n   \nDie Zeile oben enthält nur Leerzeichen` | a paragraph break: the line holding only spaces ends the paragraph | handled: layout |
| `Im Sach-\nunterricht wurden` | "Im Sachunterricht wurden" | handled: line-end hyphens |
| `im Deutsch-\nund Mathematikunterricht` | "im Deutsch- und Mathematikunterricht" | handled: line-end hyphens |
| `Die 3-\njährigen Modellprojekte` | "Die 3-jährigen Modellprojekte", "dreijährigen" | handled: line-end hyphens |
| `dass Druck-\nerzeugnisse wie Elternbriefe` | "dass Druckerzeugnisse wie Elternbriefe" | handled: line-end hyphens |
| `von der Ich-\nPerspektive der Kinder` | "von der Ich-Perspektive der Kinder" | handled: line-end hyphens |
| `eine Kollegin aus der\nSPD-\nFraktion des Gemeinderats` | "eine Kollegin aus der SPD-Fraktion des Gemeinderats", one sentence; today the hyphen is kept right, but the short all-capitals line "SPD-" is taken for a title line and the paragraph is cut after it, so "Fraktion des Gemeinderats sah das ähnlich." becomes a paragraph of its own (closest: #570, closed) | new |
| `Auch das Geschlechter-\nverhältnis` | "Auch das Geschlechterverhältnis" | handled: line-end hyphens |
| `für den Daten-\nschutz.` | "für den Datenschutz." | handled: line-end hyphens |
| `die Kurz- und Lang-\nzeitwirkungen` | "die Kurz- und Langzeitwirkungen" (a split word after a suspended hyphen) | handled: line-end hyphens |
