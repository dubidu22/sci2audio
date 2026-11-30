# de-10 Roman numerals: what to listen for

A Roman numeral after a keyword such as "Band", "Kapitel", "Teil", "Phase", "Typ" or "Stufe" reads as a number (numbers_de.py N-de-10); a run of them reads as a list or a range. Left as printed, a numeral is read by the voice as "römisch vierzehn", which is wrong for a ruler's name, a century or an ordinal ("im III. Quartal").

| Printed | Expected reading | Status |
|---|---|---|
| `Band II behandelt die Zeit` | "Band 2" | handled: numbers N-de-10 |
| `unter Ludwig XIV., Band III` | "unter Ludwig dem Vierzehnten, Band 3"; today the name is left as printed and the voice says "Ludwig römisch vierzehn" | new |
| `die Regierung Friedrichs II. von Preußen` | "Friedrichs des Zweiten"; today the voice says "Friedrichs römisch zwei" | new |
| `Band I gilt als verschollen` | "Band 1" | handled: numbers N-de-10 |
| `In Kapitel IV des zweiten Bandes` | "Kapitel 4" | handled: numbers N-de-10 |
| `in Kapitel I. die Herkunft` | "in Kapitel 1 die Herkunft", no sentence end after the numeral | handled: numbers N-de-10 (#976) |
| `Die Überschrift „Kapitel 1 — II“ in` | a misprint: "Kapitel 1 — 2" or as printed; today left as printed, the voice says "Kapitel eins, römisch zwei" | handled: voice |
| `Die Kapitel I. — II. bilden zusammen` | the run read whole ("Kapitel 1 bis 2") or left whole (#1300); today left whole, the voice says "Kapitel römisch eins, römisch zwei" | handled: numbers N-de-10 |
| `Abschnitt II.3 entspricht` | "Abschnitt 2 Punkt 3"; today left as printed, the voice says "Abschnitt römisch zwei drei" | new |
| `unserem Kapitel V, und` | "Kapitel 5" | handled: numbers N-de-10 |
| `in der Fußnote zu Kap.I. Teil 2 verweist` | "zu Kapitel 1, Teil 2" on both runs; today "Kapitel 1." with a sentence end before "Teil", then "Kapitel erster Teil 2" on the second run | open: #1338 |
| `unter Papst Johannes XXIII., in dem` | "unter Papst Johannes dem Dreiundzwanzigsten"; today the voice says "Johannes römisch dreiundzwanzig" | new |
| `von I bis XII geführt` | "von 1 bis 12"; today left as printed, the voice says "I bis römisch zwölf" | new |
| `Auch Friedrich II. selbst` | "Friedrich der Zweite"; today "Friedrich römisch zwei" | new |
| `in Band II, Kapitel VI liegen` | "Band 2, Kapitel 6" | handled: numbers N-de-10 |
| `In Phase I wurden alle Einträge erfasst, in Phase II kodiert und in Phase III` | "Phase 1 ... Phase 2 ... Phase 3" | handled: numbers N-de-10 |
| `Die Phasen I–III dauerten` | "Die Phasen 1 bis 3" | handled: numbers N-de-10 |
| `wie oft ein Typ-I-Fehler auftrat` | "Typ-1-Fehler", "Typ eins Fehler"; today left as printed, the voice says the letter "I" | new |
| `wie oft ein Fehler vom Typ II. Für` | "vom Typ 2"; today left as printed before the full stop that ends the sentence ("Typ II," is read), the voice says "Typ römisch zwei" | new |
| `Für die Fehler vom Typ I und Typ II ergaben` | "Typ 1 und Typ 2" | handled: numbers N-de-10 |
| `regelt Art. III der Stiftungssatzung` | "Artikel 3", or "Artikel römisch drei" as German readers say an article number; today "Artikel III", read "Artikel römisch drei" | handled: abbreviations, voice |
| `an Art. 5 Abs. 3 GG anlehnt` | "Artikel 5 Absatz 3 Ge Ge" | handled: abbreviations, voice |
| `unter Karl V. erstmals` | "unter Karl dem Fünften"; today left as printed, the voice says "Karl Vau" | new |
| `aus dem XVIII. Jahrhundert.` | "aus dem achtzehnten Jahrhundert"; today a sentence ends after "XVIII." and the voice says "römisch achtzehn. Jahrhundert" | new |
| `etwa „im IV. Jahr Ludwigs XV.“` | "im vierten Jahr Ludwigs des Fünfzehnten"; today a sentence ends after "IV." and the voice says "im römisch vier. Jahr Ludwigs römisch fünfzehn" | new |
| `soll im III. Quartal beginnen` | "im dritten Quartal"; today a sentence ends after "III." and the voice says "im römisch drei. Quartal" | new |
| `Zu Phase I und X-Strahlen-Aufnahmen` | "Phase 1 und X-Strahlen-Aufnahmen"; today "Phase 1 und 10-Strahlen-Aufnahmen" | open: #1300 |
| `signierte mit „V. I.“, und` | the initials as printed, "Vau I" | handled: numbers N-de-10 |
| `das Kürzel CD bezeichnet` | "Ce De", no numeral | handled: numbers N-de-10 |
| `Die Signatur Hs. XLII dagegen` | "Handschrift 42"; today "Hs. XLII", the voice says "ha es römisch zweiundvierzig" | new |
| `der Reihe C stärker beschädigt sind als die der Reihe D.` | the letters "Ce" and "De", no numerals | handled: numbers N-de-10 |
| `für die Bände I bis III eine Reinigung` | "die Bände 1 bis 3"; today left as printed ("Bände" is no keyword, and "Band I bis III" is left too), the voice says "I bis römisch drei" | new |
