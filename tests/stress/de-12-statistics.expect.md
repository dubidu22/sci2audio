# de-12 statistics: what to listen for

The notation of a German results section is read as German words (TP-11, #130): comparison signs as "gleich", "kleiner als", a df bracket as "mit … Freiheitsgraden", "KI" as "Konfidenzintervall" with its pair "1 Komma 2 bis 3 Komma 4"; the numbers stay digits with "Komma" for the decimal comma, and statistic letters are left to the voice. German writes a p value with or without its leading zero (",05" and "0,05"), and both must read.

| Printed | Expected reading | Status |
|---|---|---|
| `teil, davon N = 87 in der` | "N gleich 87" | handled: statistics |
| `nahmen n = 1.024 Studierende` | "n gleich 1024 Studierende", the thousands point read as part of the number | handled: statistics |
| `bei M = 3,2; SD = 0,4, im schnellen` | "M gleich 3 Komma 2; SD gleich 0 Komma 4" | handled: statistics |
| `bedeutsam, t(34) = 2,1, p < ,05, und` | "t mit 34 Freiheitsgraden gleich 2 Komma 1, p kleiner als 0 Komma 0 5"; today the df bracket reads, but "p < ,05" reaches the voice as printed: a value without its leading zero is no number to the step | new |
| `von mittlerer Größe, d = 0,5.` | "d gleich 0 Komma 5" | handled: statistics |
| `t (34) = 2,4, p = ,003, bestätigte` | "t mit 34 Freiheitsgraden gleich 2 Komma 4, p gleich 0 Komma 0 0 3"; today "p = ,003" as printed | new |
| `F(2, 57) = 4,31, p = ,018, η² = ,13.` | "F mit 2 und 57 Freiheitsgraden gleich 4 Komma 3 1, p gleich …, Eta-Quadrat gleich …"; today "p = ,018" and "Eta-Quadrat = ,13": the sign before a leading comma is not read | new |
| `Werte unter p ≤ ,001 gelten` | "p kleiner oder gleich 0 Komma 0 0 1"; today "p ≤ ,001" as printed | new |
| `und p > ,10 werten wir` | "p größer als 0 Komma 1 0"; today "p > ,10" as printed | new |
| `liest p < 0,05 und p = 0,003; beide` | "p kleiner als 0 Komma 0 5 und p gleich 0 Komma 0 0 3" | handled: statistics |
| `der Varianz, R² = ,87, während` | "R Quadrat gleich 0 Komma 8 7"; today "R Quadrat = ,87" | new |
| `das Tempo allein R2 = ,61 erreichte` | "R Quadrat gleich …" (a superscript lost in the PDF); today "R Quadrat = ,61" | new |
| `signifikant, χ²(1) = 3,84, p = ,05.` | "Chi-Quadrat mit 1 Freiheitsgrad gleich 3 Komma 8 4, p gleich 0 Komma 0 5"; today the p value as printed | new |
| `Hörminute, OR = 2,1, 95%-KI [1,2; 3,4].` | "Odds Ratio gleich 2 Komma 1, 95% Konfidenzintervall 1 Komma 2 bis 3 Komma 4" | handled: statistics |
| `OR = 1,8, KI [1,1; 2,9], und` | "Odds Ratio gleich 1 Komma 8, Konfidenzintervall 1 Komma 1 bis 2 Komma 9" | handled: statistics |
| `Okafor (2021) berichtet für Schülerinnen und Schüler 95 % KI [0,9; 2,6]` | "Okafor berichtet … 95 Prozent Konfidenzintervall 0 Komma 9 bis 2 Komma 6", the year gone | handled: statistics |
| `Die Mittelwerte (MW) und Standardabweichungen (SA) der` | "(M W)", "(S A)": abbreviations left to the voice | handled: voice |
| `dort steht MW = 41,5 neben SA = 7,2 für` | "MW gleich 41 Komma 5 neben SA gleich 7 Komma 2", the letters spelled by the voice | handled: statistics |
| `negativ vorher, β = −0,21, SE = 0,07` | "Beta gleich minus 0 Komma 2 1", the Greek letter left to the voice | handled: statistics |
| `90%-KI [−0,30; −0,06]` | "90% Konfidenzintervall minus 0 Komma 3 0 bis minus 0 Komma 0 6" (trailing zero kept, D-184) | handled: statistics |
| `blieb dagegen n. s., ebenso` | "nicht signifikant"; today "n. siehe": "s." read as the abbreviation "siehe" | open: #1343 |
| `des Geschlechts (n. s.).` | "(nicht signifikant)"; today "(n. siehe)" | open: #1343 |
| `der Wert/n.s. ohne weitere Angabe` | "Wert, nicht signifikant" or left as printed; today "Wert/n.siehe" | open: #1343 |
| `Lindqvist und Brandt (2020) fanden in einer ähnlichen Stichprobe r = ,32,` | "Lindqvist und Brandt fanden … r gleich 0 Komma 3 2"; today the year goes but "r = ,32" stays as printed | new |
| `Replikation r(48) = ,29.` | "r mit 48 Freiheitsgraden gleich 0 Komma 2 9"; today "r mit 48 Freiheitsgraden = ,29" | new |
| `bei 0,3 ± 0,1 Punkten` | "0 Komma 3 plus minus 0 Komma 1 Punkten" | handled: statistics |
| `war F(2, 114) < 1, und` | "F mit 2 und 114 Freiheitsgraden kleiner als 1" | handled: statistics |
| `bei Md = 41 min, der Interquartilsabstand bei IQR = 22 min.` | "Md gleich 41 Minuten … IQR gleich 22 Minuten" | handled: statistics |
| `(alle ps < ,01)` | "alle ps kleiner als 0 Komma 0 1"; today "alle ps < ,01" as printed | new |
| `Im Vergleich 0,05 < p < 0,10 sprechen` | "0 Komma 0 5 kleiner als p kleiner als 0 Komma 1 0" | handled: statistics |
| `setzten wir 1 − β = ,80 an` | "1 minus Beta gleich 0 Komma 8 0"; today the whole run reaches the voice as printed: the spaced "−" is not read, nor "=" before a leading comma | new |
| `mit \|d\| ≥ 0,3 empfehlen` | "Betrag von d größer oder gleich 0 Komma 3"; today the bars reach the voice as printed | new |
| `Der Bayes-Faktor BF₁₀ = 0,4 sprach` | "B F eins null gleich 0 Komma 4"; today the subscript digits reach the voice as printed | new |
| `ein Intervall mit 90% (Brandt, 2018) KI.` | "mit 90% Konfidenzintervall." on both runs; today run 1 "90% KI.", run 2 "90% Konfidenzintervall ." | open: #1423 |
| `betrug R²adj = ,85.` | "R Quadrat adjustiert gleich 0 Komma 8 5"; today "R²adj = ,85" as printed | new |
