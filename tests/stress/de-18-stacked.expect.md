# de-18 stacked families: what to listen for

Where a citation, a sign, a unit, an abbreviation, a statistic, a date and a link meet in one German sentence, each step must read its own piece as if the others were not there, and a second run over the script must read the same as the first (D-577). Every paragraph was run through `scripts/second_run.py de`; the rows say where the two runs differ.

| Printed | Expected reading | Status |
|---|---|---|
| `bei 5 °C (Hagedorn 2019) > 3x über dem Grundrauschen` | "5 Grad Celsius größer als 3x" on both runs (they agree in German, unlike English #1355); whether "3x" after a sign is "3 mal" or a variable is not ruled | undecided: #405 |
| `bei 2 °C [4] < 2x dagegen` | "2 Grad Celsius kleiner als 2x", the citation gone, the same on both runs; "2x" after a sign as above | undecided: #405 |
| `für −10 bis 40 °C (Brandt, 2018) ausgelegt` | "−10 bis 40 Grad Celsius ausgelegt", the citation gone (the minus sign is left to the voice) | handled: units |
| `bei ca. 20 °C [3] im Lehrerzimmer` | "bei zirka 20 Grad Celsius im Lehrerzimmer" | handled: abbreviations |
| `Lehrkräfte bzw.¹ Eltern füllten` | "Lehrkräfte beziehungsweise Eltern", the raised mark gone; today "bzw.¹" stays as printed, the mark hiding "bzw." from the abbreviations step (as #316 fixed for a superscript run, but not for a printed ¹) | open: #100 |
| `wie ihn schon Okafor et al.² verwendet` | "Okafor et al. verwendet", the raised citation mark gone; today "et al.²" as printed | open: #100 |
| `t(34) = 2,1, p < 0,05 (Brandt 2020), siehe https://example.org/daten für die Rohwerte` | "t mit 34 Freiheitsgraden gleich 2 Komma 1, p kleiner als 0 Komma 0 5, für die Rohwerte": the link goes with "siehe" | handled: links |
| `Die Effektstärke d = 0,5 [7] passt` | "d gleich 0 Komma 5 passt" | handled: citations |
| `das 95-%-KI [1,2; 3,4] [8] ist schmal` | "das 95-Prozent-Konfidenzintervall 1 Komma 2 bis 3 Komma 4 ist schmal", the citation gone | handled: statistics |
| `ebenso wie 90 % KI¹ [1,1; 2,9] für` | "90 Prozent Konfidenzintervall 1 Komma 1 bis 2 Komma 9"; today the mark hides the KI and it stays "KI¹ [1 Komma 1; 2 Komma 9]" | open: #341 |
| `fand Lindqvist (2021) mit 50 % (Okafor 2019) KI.` | "mit 50 Prozent Konfidenzintervall." (as "mit 50 % KI." reads); today "50 Prozent KI." on both runs: the removed citation hides "KI" from the statistics step. The English "CI" shape read only on a second run (#1423) | open: #1983 |
| `Die Werte (M = 4,2; SD = 1,1) [9] stiegen im Winter um 12 %.` | "(M gleich 4 Komma 2; SD gleich 1 Komma 1) stiegen im Winter um 12 Prozent." | handled: statistics |
| `lief vom 3. [5] bis 5. Mai 2021` | "vom dritten bis fünften Mai 2021" on both runs; today run 1 "vom 3. Quelle 5 bis fünften Mai", run 2 "vom dritten Quelle 5 bis fünften Mai": the citation is read as needed and the ordinal only on a second run | new |
| `erneut vom 3.–5. Mai [6] 2022` | "vom 3.–5. Mai 2022", the citation gone; a lone day before the dash stays as printed (D-562) | handled: numbers |
| `begann am 12.03. (Brandt 2020) bis 14.03.2022` | "am zwölften März bis vierzehnten März 2022"; today "am zwölften März Brandt bis ...": the year goes and the author's name stays | new |
| `laut Hagedorn (2019) 12.03. bis 20.03.2023` | "laut Hagedorn zwölften März bis zwanzigsten März 2023"; today "laut Hagedorn 12.03. bis zwanzigsten März 2023": the first date is left as printed after the removed year | new |
| `Für den Aufbau siehe S. [12] 2021, für` | "siehe S. 2021" or "Seite 2021", the same on both runs; today run 1 "siehe S. 2021", run 2 "siehe Seite 2021" | open: #405 |
| `für den Raumplan Abb. (2019). Danach` | "für den Raumplan Abbildung (2019).", a bare year after a label kept; the #405 shape "Abb. (2019)" reads the same on both runs today | handled: abbreviations |
| `die Übersicht in [12] A. Brandts Notizen` | the same on both runs ("Quelle 12, A. Brandts Notizen"); today run 2 reads "Quelle 12 Ampere." | open: #405 |
| `Vgl. Kap. 3 (2019) für die Lage` | "Vergleiche Kapitel 3 (2019) für die Lage" | handled: abbreviations |
| `Die Paare Lehrer/ [11] Schüler und` | the same on both runs; today run 1 "Lehrer/ Schüler", run 2 "Lehrer und Schüler" | open: #1422 |
| `und Tabelle / [1] Tabelle stammen` | the same on both runs; today run 1 "Tabelle / Tabelle", run 2 "Tabelle und Tabelle" | open: #1422 |
| `Sprechrate von 120 Wörtern/min (Lindqvist 2021) war` | "120 Wörtern pro Minute war das Ziel" (as "Wörter pro min" reads); today "Wörtern/min" stays as printed, with or without the citation. English "words/min" was fixed in #1237 | new |
| `innerhalb ± 5 % [3].` | "plus minus 5 Prozent [3]": a bracket after a percentage is no citation (#634 ruling) | handled: citations |
| `Kalte Räume ⇒ [10] kürzere Aufnahmen` | "Kalte Räume daraus folgt kürzere Aufnahmen" | handled: statistics |
| `und warm ⇒ ¬(Brandt 2020).` | the arrow kept as printed, nothing after the negation; today "warm daraus folgt ¬." | open: #1302 |
| `Laut Okafor (2019) 3,5 m vom Pult` | "Laut Okafor 3 Komma 5 Meter vom Pult" | handled: units |
| `nach Hagedorn (2019, S. 4) 2,5 dB stärker` | "nach Hagedorn 2 Komma 5 Dezibel stärker"; today the citation goes but "dB" stays as printed: the German units list has no "dB" (English reads "decibels") | new |
| `12 × 8 m (Okafor 2019), und 3 × 10⁴ Proben [9]` | "12 mal 8 Meter, und 3 mal 10 hoch 4 Proben" | handled: units |
| `Im Jahr 2020 [1] maß das Team 3x[2] mehr Lärm` | "Im Jahr 2020 maß das Team 3 mal mehr Lärm" on both runs; today run 1 "3 mal [2] mehr", run 2 "3 mal mehr" | open: #1360 |
| `Müller, 2020 [1] gilt nur` | "Müller, 2020 gilt nur", the same on both runs (no "2.020" as in English #1424) | handled: citations |
| `mit 70 dB(A) [13] ist laut` | "70 Dezibel A ist laut", the citation gone; today "dB(A)" as printed | new |
| `ist laut, z. B. 3.5 dB mehr` | the same on both runs; today run 1 "zum Beispiel 3.5 dB", run 2 "zum Beispiel 3 Punkt 5 dB" | open: #1409 |
| `p = 0,003 (Okafor 2019; https://doi.org/10.1234/abcd) ist der Wert` | "p gleich 0 Komma 0 0 3 ist der Wert", citation and DOI gone | handled: citations |
| `R² = 0,87 [14], siehe auch www.example.org/fits, und` | "R Quadrat gleich 0 Komma 8 7, und", the link gone with "siehe auch" | handled: links |
| `die Steigung β = −0,21 (Brandt 2020) war` | "β gleich −0 Komma 2 1 war", the citation gone; the Greek letter and the minus sign are left to the voice | handled: statistics |
