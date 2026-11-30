# de-15 footnote marks: what to listen for

A footnote or affiliation mark is left out of the running text and its note is read after the sentence that holds the mark, introduced as "Fußnote N." (TP-05, #212, #213); a raised mass number such as ¹³C is no mark and stays. This text is plain text, so its marks are raised Unicode digits and symbols, not tagged runs; as in en-15, none of them is removed today, and a mark after a full stop or a closing quote also keeps the sentence from being cut.

| Printed | Expected reading | Status |
|---|---|---|
| `Lena Hagedorn¹,² und Jonas Brandt²*` | "Lena Hagedorn und Jonas Brandt", the affiliation marks gone; today the marks stay and the four title-block lines run together as one sentence (closest: #431, #1372) | new |
| `¹ Institut für Frühpädagogik, Nordheim` | "Institut für Frühpädagogik, Nordheim" on a line of its own, its mark gone; today the raised one stays and is run into the author line (closest: #431) | new |
| `* Korrespondierender Autor` | "Korrespondierender Autor", the asterisk gone; today kept and run into the affiliation line | new |
| `zwischen ihren Sprachen.¹ Die Fachkräfte` | "zwischen ihren Sprachen." then "Fußnote 1. Vergleiche Lindqvist 2018, Seite 44." then "Die Fachkräfte"; today the raised one stays and there is no sentence break before "Die Fachkräfte" | new |
| `sehr unterschiedlich,² und manche` | "sehr unterschiedlich, und manche", the mark gone, its note read after the sentence; today the mark stays | new |
| `Lindqvist und Okafor⁴ beschreiben` | "Lindqvist und Okafor beschreiben", the mark after a name gone; today it stays | new |
| `etwa beim Spielen bzw.¹ beim Erzählen` | "etwa beim Spielen beziehungsweise beim Erzählen"; today "bzw.¹" stays unexpanded, as the mark hides the abbreviation, and the voice spells it "b e z w" (closest: #341, which names a mark inside an abbreviation) | new |
| `sprechen, ja.“² Eine andere meinte` | the quote read, the mark after the German closing quote gone, then a new sentence "Eine andere meinte"; today the mark stays and the sentence runs on (closest: #315, closed, the same quote without a mark) | new |
| `„schneller müde“† und spielten` | "schneller müde und spielten", the dagger gone; today it stays | new |
| `seltener singen*, ließ sich nicht prüfen` | "seltener singen, ließ sich nicht prüfen", the asterisk gone; today it stays | new |
| `jeden Wechsel, d. h.⁵ jede Äußerung` | "jeden Wechsel, das heißt jede Äußerung", the mark gone; today "d. h.⁵" stays unexpanded | new |
| `Begleitende Gesten, z.¹ B. Zeigen` | "Begleitende Gesten, zum Beispiel Zeigen"; today "z.¹ B." stays as printed on both runs | open: #341 |
| `rund 1200 Kinder⁶ in 31 Einrichtungen` | "rund 1200 Kinder in 31 Einrichtungen"; today the mark stays, and the voice says "Kinder sechs" | new |
| `in drei Waldkitas.⁷ ⁸ Die Ergebnisse` | "in drei Waldkitas." then "Die Ergebnisse", both marks gone and both notes read; today both stay and the sentence runs on | new |
| `u. a. in drei Waldkitas` | "unter anderem in drei Waldkitas" | handled: abbreviations |
| `stehen in Tab. 3¹⁰ und werden` | "stehen in Tabelle 3 und werden", the mark after a table number gone (no power "3 hoch 10"); today "Tabelle 3¹⁰" with the mark kept | new |
| `beim Essen (d = 0,8)⁹ und hingen` | "beim Essen, d gleich 0 Komma 8, und hingen", the mark after the bracket gone; today it stays | new |
| `der Wechselrate, KI¹ [0,12; 0,19], ist` | "der Wechselrate, Konfidenzintervall 0 Komma 1 2 bis 0 Komma 1 9, ist"; today the interval is kept but "KI¹" stays with its mark, and the voice says "KI eins" (closest: #341, where the same shape in English loses its interval) | new |
| `vollständig beobachtet wurden;¹¹ zwei weitere` | "vollständig beobachtet wurden; zwei weitere"; today the two-digit mark stays | new |
| `mit ¹³C markiertem Dünger` | "mit Kohlenstoff-13 markiertem Dünger", or the mass number kept as printed: never dropped as a mark | handled: footnotes |
| `Das Verhältnis von ¹³C zu ¹²C ist` | the mass numbers kept ("13 C zu 12 C" or as printed) | handled: footnotes |
| `worauf wir achteten.¹³ Beide Punkte` | "worauf wir achteten." then "Beide Punkte"; today the mark stays and the sentence runs on | new |
| `¹ Vgl. Lindqvist 2018, S. 44.` | "Fußnote 1. Vergleiche Lindqvist 2018, Seite 44.", read after the sentence of its mark; today read at the end, where printed, starting with the raised one | new |
| `⁵ Anm. d. Verf.: Einzelne Fremdwörter` | "Anmerkung der Verfasser: Einzelne Fremdwörter" (or "des Verfassers", "der Verfasserin": the text does not say which); today "Anmerkung d. Verf.": "d. Verf." is no abbreviation the step knows, and the voice says "d Verf" | new |
| `¹³ Ebd., S. 12 f.\n† Gesagt im ersten Sommer` | "Ebenda, Seite 12 folgende." then the dagger note on its own; today the dagger and asterisk notes run into note 13 as one sentence | new |
