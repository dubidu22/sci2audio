# de-06 abbreviations: what to listen for

An abbreviation the voice would spell or clip is read in full where its entry in `data/de/abbreviations.toml` says it is meant (TP-08, #113, D-476); case tells "S." (Seite, Satz) from "s." (siehe), and a full stop that ends the sentence still ends it.

| Printed | Expected reading | Status |
|---|---|---|
| `drei Textsorten, z. B. Sachtexten` | "drei Textsorten, zum Beispiel Sachtexten" | handled: abbreviations |
| `zweimal vorgelegt, d. h. einmal laut` | "das heißt einmal laut" | handled: abbreviations |
| `die Reihenfolge wurde bzw. war je Klasse` | "wurde beziehungsweise war" | handled: abbreviations |
| `Untersucht wurden u. a. die Lesegeschwindigkeit` | "Untersucht wurden unter anderem die Lesegeschwindigkeit" | handled: abbreviations |
| `i. d. R. lasen die Kinder ca. drei Minuten` | "in der Regel lasen die Kinder zirka drei Minuten" | handled: abbreviations |
| `wurde ggf. eine kürzere Fassung genutzt (vgl. S. 12 und Abb. 3).` | "gegebenenfalls … (vergleiche Seite 12 und Abbildung 3)." | handled: abbreviations |
| `folgt Kap. 4 des Leitfadens` | "folgt Kapitel 4 des Leitfadens" | handled: abbreviations |
| `stehen in Tab. 2.` | "stehen in Tabelle 2." | handled: abbreviations |
| `der Erlass Nr. 5 des Ministeriums` | "der Erlass Nummer 5 des Ministeriums" | handled: abbreviations |
| `§ 5 Abs. 2 S. 1 der Schulordnung` | "Paragraf 5 Absatz 2 Satz 1 der Schulordnung": "S." after a paragraph's number is "Satz" | handled: abbreviations |
| `das Urteil Az. 13 W 17/12 beruft.` | "das Urteil Aktenzeichen 13 W 17/12 beruft": no "Watt" and no sentence end (#243, #406) both hold, but "Az." stays as printed for the voice to spell | new |
| `bei Hagedorn (Hrsg.), Lesen lernen, 3. Aufl., S. 45 ff., und` | "bei Hagedorn (Herausgeber), Lesen lernen, dritte Auflage, Seite 45 folgende, und" | handled: abbreviations |
| `kürzer auf S. 112 f. desselben Bandes` | "auf Seite 112 folgende desselben Bandes" | handled: abbreviations |
| `Märchen, Sachtexte, Rätsel usw. Danach` | "und so weiter.", then a new sentence | handled: abbreviations |
| `zur Stimmung etc. Die Fragen selbst` | "et zetera.", then a new sentence | handled: abbreviations |
| `im Anhang abgedruckt (s. u.), die` | "(siehe unten), die" | handled: abbreviations |
| `bereits beschrieben (s. o.).` | "(siehe oben)." | handled: abbreviations |
| `Nach Klasse 3 s. u. ist die Streuung` | reads "Nach Klasse 3 siehe unten ist" today; whether "s." after a number is "siehe" or "Sekunden" is the owner's call | undecided: #1370 |
| `was m. E. am Wechsel der Lehrkraft liegt` | "was meines Erachtens am Wechsel der Lehrkraft liegt": "m. E." is in no list and stays as printed | new |
| `von Prof. Dr. Lindqvist und` | "von Professor Doktor Lindqvist und" | handled: abbreviations |
| `und Dr. h. c. Brandt; die Ehrendoktorwürde` | "und Doktor honoris causa Brandt; die Ehrendoktorwürde", one sentence; today "Dr. h. c." stays as printed and the script cuts a sentence before "Brandt" | new |
| `Die Klassen 4 m. E. und 2 h. c. bilden` | "4 meines Erachtens" or as printed; reads "4 m. E." today | undecided: #1370 |
| `und 2 h. c. bilden keine eigene Gruppe` | reads "2 Stunden. c. bilden" today: the "h." taken as a unit, with a full stop after it | open: #1370 |
| `für den Wert/n.s. keinen Hinweis` | "für den Wert und nicht signifikant keinen Hinweis", the slash between two words read "und" (D-816) | handled: abbreviations |
| `und für Kap.I. Teil der Erhebung` | "Kapitel I. Teil der Erhebung" on both runs, the numeral left as printed as after the spaced "Kap. I." (#976) | handled: abbreviations, numbers N-de-10 (#1338) |
| `in Abschn. 5 ausführlich dargestellt` | "in Abschnitt 5 ausführlich dargestellt" | handled: abbreviations |
| `lasen im Mittel ca. 20 % langsamer` | "zirka 20 Prozent langsamer" | handled: abbreviations |
| `aus Klasse 4, insb. bei Gedichten.` | "insbesondere bei Gedichten." | handled: abbreviations |
| `Lesen im Verbund, Bd. 2, Nr. 3, S. 7–9, sowie` | "Band 2, Nummer 3, Seite 7 bis 9, sowie" | handled: abbreviations |
| `bei Hagedorn u. a. 2019.` | "bei Hagedorn und andere 2019.": "u. a." before a year after a name | handled: abbreviations |
| `Die Abweichungen sind allg. klein und lassen sich v. a. auf` | "allgemein klein … vor allem auf" | handled: abbreviations |
| `etwa „LF“ für Leseflüssigkeit oder „SuS“ für` | kept as printed: the paper's own short forms; whether to explain them where read is not ruled on | undecided: #346 |
| `Zu den Lesezeiten s. Tab. 4, zu den Fehlern vgl. Abb. 5 und Anh. B.` | "siehe Tabelle 4, … vergleiche Abbildung 5 und Anhang B." | handled: abbreviations |
