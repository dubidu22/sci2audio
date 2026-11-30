# de-17 code, tables and symbols: what to listen for

Code, tables and figures are not read; a short notice says so (D-55, D-545). Plain text has no markup, so code in a .txt is read as printed (#284, not planned); a lone dash or bullet line says nothing (#652), and dash and bullet lines are list items (#1002). German adds decimal commas inside tables and the law's paragraph signs in a list.

| Printed | Expected reading | Status |
|---|---|---|
| `Die Antworten wurden in R ausgewertet. Im Skript steht die Zahl der\nKinder je Haushalt` | a hard-wrapped paragraph: the wraps read as spaces, two sentences | handled: layout |
| `in der Variablen `anzahl_kinder`, und` | "in der Variablen anzahl_kinder, und" (the backticks are not heard) | handled: layout |
| `mit `alter <- 3` auf drei Jahre gesetzt` | "mit alter Pfeil 3", "alter wird 3", or the code as printed; today "<-" stays and the voice drops it, so the listener hears "mit alter drei auf drei Jahre" (closest: #854, fixed for Markdown inline code only; #284) | new |
| `erkennt der Ausdruck x != NA nicht` | "erkennt der Ausdruck x ungleich NA nicht"; today "!=" stays and the voice says "x gleich NA", the opposite (closest: #1429, which names "≠") | new |
| `die Funktion `is.na(x)`.` | "die Funktion is.na von x", or as printed; the voice says "is na x" | handled: layout |
| `    gewicht <- 1 / anteil[schule]\n    gewicht[gewicht > 5] <- 5   # Ausreißer kappen` | read aloud as printed, by decision (#284 closed as not planned: plain text has no code detection); today the three lines run into one sentence, "gewicht <- 1 / anteil[schule] gewicht[gewicht größer als 5] <- 5 # Ausreißer kappen summe ...", and the voice drops "<-" and "/" and says "Nummer" for the comment's "#" | handled: layout |
| `sum(gewicht * zufrieden, na.rm = TRUE)` | part of the code above; "na.rm gleich TRUE" | handled: layout |
| `+--------------+-----------+------------+\n\| Schulform    \| Antworten \| Mittelwert \|` | a notice such as "Tabelle 2 wird übersprungen.", or the rows read; never the border characters; today the whole box, borders and bars included, reaches the voice as one sentence, which says "plus plus" for the corners | new |
| `\| Grundschule  \|       412 \|        3,8 \|` | part of the table above, not heard as bars and numbers; today "Grundschule 412 3 Komma 8" inside that one sentence | new |
| `- zu wenig Auswahl an vegetarischen Gerichten,` | "zu wenig Auswahl an vegetarischen Gerichten," as a list item, the dash not heard | handled: layout |
| `- zu hohe Preise für Geschwisterkinder.` | "zu hohe Preise für Geschwisterkinder." (the last dash item) | handled: layout |
| `• Lärm in der Mensa` | "Lärm in der Mensa" as a list item, the bullet not heard | handled: layout |
| `• fehlende Trinkwasserspender\n\n–\n\nDer Gedankenstrich` | the lone en dash line says nothing and makes no empty sentence | handled: spoken |
| `- § 5 Abs. 2 SchulG (Verpflegungsangebot),` | "Paragraf 5 Absatz 2 Schulgesetz", the item read without its dash ("SchulG" may stay "Schul G") | handled: abbreviations |
| `- §§ 12–14 der Verordnung über Zuschüsse,` | "Paragrafen 12 bis 14 der Verordnung über Zuschüsse"; today "§§ 12 bis 14": the range is read, but the voice says nothing for the doubled sign, so the listener hears "zwölf bis vierzehn der Verordnung" | new |
| `- Art. 6 Abs. 1 lit. a DSGVO für` | "Artikel 6 Absatz 1 Buchstabe a DSGVO für" | handled: abbreviations |
| `Schulform     Preis   Anteil\nGrundschule   3,20    0,64\nGymnasium     4,10    0,48` | a table: a notice, or each row read on its own ("Grundschule: Preis 3 Euro 20, Anteil 0 Komma 6 4"); today "Schulform Preis Anteil Grundschule 3 Komma 2 0 0 Komma 6 4 Gymnasium ..." as one sentence | new |
| `fast einen Euro\nunter dem der Gymnasien` | "fast einen Euro unter dem der Gymnasien" (a hard wrap read as a space) | handled: layout |
