# de-01 character residue: what to listen for

Text copied out of a PDF viewer keeps ligatures, maths letters, spacing accents and invisible characters; each is read as the plain letter it stands for, and an invisible character is not heard at all (D-153). German adds Umlaute set as a spacing diaeresis, before or after their letter, and an ß misread as a Greek beta.

| Printed | Expected reading | Status |
|---|---|---|
| `Vorgehen von G¨obel und Hagedorn, deren ¨Ubersicht` | "Vorgehen von Göbel und Hagedorn, deren Übersicht" (spacing diaeresis before a small and a capital letter) | handled: characters |
| `in der dritten Auﬂage vorliegt` | "in der dritten Auflage vorliegt" (ligature ﬂ across the compound seam) | handled: characters |
| `412 Sch¨ulerinnen und Sch¨uler` | "412 Schülerinnen und Schüler" | handled: characters |
| `die Universit¨at Nordheim` | "die Universität Nordheim" | handled: characters |
| `Der Einﬂuss des Elternhauses` | "Der Einfluss des Elternhauses" | handled: characters |
| `in ﬁnanziell schwächeren Familien deutlich ¨ofter` | "in finanziell schwächeren Familien deutlich öfter" | handled: characters |
| `¨Arztinnen und ¨Arzte der` | "Ärztinnen und Ärzte der" (capital Ä from a spacing diaeresis) | handled: characters |
| `„Strasse“ statt „Straße“ und „gross“ statt „groß“` | "Strasse statt Straße und gross statt groß": ss for ß is a spelling, read as printed and sounding the same | handled: as printed |
| `Die Fuβnote zur Stichprobe und die Maβnahme` | "Die Fußnote zur Stichprobe und die Maßnahme"; today the Greek beta stays, and the voice reads "Fuβnote" in English as "fu beta note" | new |
| `Frau STRAẞER leitete` | "Frau Straßer leitete" (capital Eszett U+1E9E) | handled: as printed |
| `Die Lesezeit 𝑡 wurde in Minuten gemessen, die Lesemenge 𝑚 in Seiten` | "Die Lesezeit t wurde in Minuten gemessen, die Lesemenge m in Seiten" (maths italic letters) | handled: characters |
| `das Modell 𝐲 = 𝐗𝛃 + 𝜀 schätzt` | "das Modell y gleich X beta plus epsilon schätzt" (maths bold and italic Greek letters) | handled: characters |
| `die Menge ℕ der Klassenstufen` | "die Menge N der Klassenstufen" (double-struck N) | handled: characters |
| `Der Median stieg von 3,4 auf 3,9 Seiten` | "von 3 Komma 4 auf 3 Komma 9 Seiten" | handled: numbers |
| `Die Ableitung f´(t) der Lesekurve` | "Die Ableitung f Strich von t der Lesekurve"; today "f(t)": the acute used as a prime is dropped | open: #1330 |
| `die Fehlerrate als 10˙−3 und` | "10 hoch minus 3"; today "10˙−3" stays and the voice says "zehn dot minus drei" | open: #1395 |
| `eine Konstante als c`, beides` | "eine Konstante als c, beides" (or "c Gravis"); today the lone grave stays in the script | open: #1332 |
| `Das Wort Lese​förderung enthält` | "Das Wort Leseförderung" (a zero-width space U+200B inside the compound) | handled: characters |
| `der Name Lind⁠qvist einen Wortverbinder` | "der Name Lindqvist" (a word joiner U+2060 inside the name) | handled: characters |
| `der Lese­kompetenz­test trägt zwei weiche Trennstriche` | "der Lesekompetenztest" (two soft hyphens U+00AD inside the compound) | handled: characters |
| `zusammen 12 000 Bücher` | "zwölftausend Bücher" (a thin space as thousands separator) | handled: as printed |
| `im Mittel also gut 1 300 je Schule` | "gut eintausenddreihundert je Schule" (a narrow no-break space U+202F as thousands separator) | handled: as printed |
| `im Mittel 1,8 km lang` | "1 Komma 8 Kilometer lang" (a thin space before the unit) | handled: units |
| `auf S. 14 der Vorlage steht z. B. der Hinweis` | "auf Seite 14 der Vorlage steht zum Beispiel der Hinweis" (a no-break space after "S.", a narrow no-break space inside "z. B.") | handled: abbreviations |
| `Der Stoﬀ der Lesestunden war oﬀen gewählt, die Treﬀerquote` | "Der Stoff der Lesestunden war offen gewählt, die Trefferquote" | handled: characters |
| `lag bei 87 %, und das Leseproﬁl` | "lag bei 87 Prozent, und das Leseprofil" | handled: characters |
| `etwa bei Mu¨ller und Scho¨nfeld` | "etwa bei Müller und Schönfeld" (the diaeresis after its letter, as some PDFs set it); today it stays, and the voice says "Mu Trema ller" | new |
| `Brandt und Sch¨afer kamen` | "Brandt und Schäfer kamen" | handled: characters |
