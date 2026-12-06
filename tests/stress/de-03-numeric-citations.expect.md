# de-03 numeric citations: what to listen for

An aside citation goes without a trace; a citation the sentence needs is read as "Quelle N" or "Quellen N und M" (D-171 to D-173). A bracket that is no citation (an interval, an editorial insertion, a key no reference list labels) stays.

| Printed | Expected reading | Status |
|---|---|---|
| `in Hanglagen [1], auf Lössböden [2, 3] und in Versuchsgärten [4–7] untersucht.` | "in Hanglagen, auf Lössböden und in Versuchsgärten untersucht." | handled: citations |
| `Frühere Arbeiten [2–6, 16, 17] zeigen` | "Frühere Arbeiten zeigen" | handled: citations |
| `und wie in [26] gezeigt, ist` | "und wie in Quelle 26 gezeigt, ist" | handled: citations |
| `in den Quellen [53, 58]; [12, S. 3] gibt` | "in den Quellen 53 und 58; Quelle 12, Seite 3 gibt": the second bracket is the subject of its clause; today it goes and leaves "; gibt einen kurzen Abriss" | new |
| `die Wurzeldichte gemessen [8], [9], [11].` | "die Wurzeldichte gemessen." | handled: citations |
| `widersprechen sich: [1]–[3], [5] berichten einen kleinen Effekt, während [10] keinen findet.` | "widersprechen sich: Quellen 1 bis 3 und 5 berichten einen kleinen Effekt, während Quelle 10 keinen findet." (reads "sich: berichten …, während keinen findet." today) | new |
| `Zwei dieser Studien [1, 2]–[3] nutzten` | "Zwei dieser Studien nutzten" (reads "Studien– nutzten" today, the dash left glued) | open: #1280 |
| `stehen in den Quellen [1] oder [3].` | "stehen in den Quellen 1 oder 3." (German does not double the noun as English "references" does) | handled: citations |
| `zwischen [3] 5 und 7 K über dem Mittel` | "zwischen 5 und 7 Kelvin über dem Mittel" (reads "zwischen Quelle 3 5 und 7 Kelvin" today) | open: #1306 |
| `wuchsen die Feinwurzeln langsamer [13].` | "wuchsen die Feinwurzeln langsamer." | handled: citations |
| `bestätigte dies später (vgl. [14]), siehe` | "bestätigte dies später, siehe": the bracket of lead word and citation goes whole | handled: citations |
| `siehe [3] und [5] für die älteren` | "siehe Quellen 3 und 5 für die älteren" | handled: citations |
| `Wie [22] zeigt, waren` | "Wie Quelle 22 zeigt, waren" | handled: citations |
| `; [21] fand sogar nur zwölf Bäume` | "; Quelle 21 fand sogar nur zwölf Bäume" (reads "; fand sogar" today, the subject lost) | new |
| `Die Ergebnisse aus Quelle [4] lassen` | "Die Ergebnisse aus Quelle 4 lassen", "Quelle" said once | handled: citations |
| `endet ein Satz so.¹² Eine Aufzählung` | "endet ein Satz so. Eine Aufzählung" | open: #100 |
| `mit zwei Marken zugleich enden,³⁻⁵ und` | "zugleich enden, und" | open: #100 |
| `mitten im Satz¹⁸ stehen` | "mitten im Satz stehen" | open: #100 |
| `als Exponent in 10¹² oder` | "10 hoch 12" | handled: numbers |
| `in einem Isotop wie ¹⁴C.` | "Kohlenstoff-14", or the mark kept as printed: never dropped as a citation | handled: footnotes |
| `liegt im Intervall [0, 1] oder` | kept: "0 bis 1" or as printed | handled: citations |
| `in deutscher Schreibweise, in [0; 1], ein` | kept: a German interval with a semicolon is no citation | handled: citations |
| `wird als [7, 14] geschrieben` | kept: an interval of days, no citation (reads "als Quellen 7 und 14 geschrieben" today) | new |
| `Messwerte liegen in [0,5; 1,5], und` | kept: "in 0 Komma 5 bis 1 Komma 5", an interval of German decimals | handled: citations |
| `der Abschnitt x ∈ [0, 1], [2] und [3] mischt` | kept as printed on both runs: after a sign and an interval "[2]" and "[3]" may be values as well as citations, so none is removed (#1425 ruling) | handled: citations |
| `Kürzel wie [MH17] oder [Bra09] kommen` | kept as printed: no reference list labels them, so they are no keys (#377) | handled: citations |
| `„die Verdichtung [des Unterbodens] blieb gering“ [19].` | „die Verdichtung des Unterbodens blieb gering“, the citation gone | handled: citations |
| `In [20] wurden vierzig Parzellen beprobt` | "In Quelle 20 wurden vierzig Parzellen beprobt" | handled: citations |
| `in S. [12] 2021 nur acht.` | "in Quelle 12, Seite 2021 nur acht" or as printed; reads "in S. 2021" first and "in Seite 2021" on the second run | open: #405 |
| `Das stand schon in [12] A. Brandt griff` | "Das stand schon in Quelle 12. A. Brandt griff"; the second run reads "Quelle 12 Ampere." | open: #405 |
| `beginnen: [23]–[25] verwendeten Rammsonden` | "beginnen: Quellen 23 bis 25 verwendeten Rammsonden" (reads "beginnen: verwendeten Rammsonden" today) | new |
| `und [26, 27] arbeiteten mit Stechzylindern` | "und Quellen 26 und 27 arbeiteten mit Stechzylindern" | handled: citations |
