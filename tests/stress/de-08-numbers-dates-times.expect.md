# de-08 German numbers, dates and times: what to listen for

The German voice reads whole numbers, counts and most years itself; the numbers step reads what it gets wrong: the decimal comma, the thousands point, years 1100 to 1999, ranges, ordinals and dates with the ending the word before asks for, and times (numbers_de.py N-de-1 to N-de-8). Every reading must be the same on a second run (D-577).

| Printed | Expected reading | Status |
|---|---|---|
| `begann am 3. Mai 2019 und` | "am dritten Mai 2019" | handled: numbers N-de-5 |
| `am 12.03.2020 abgeschlossen` | "am zwölften März 2020" | handled: numbers N-de-6 |
| `vom 1. bis 3. März 2019 in Kassel` | "vom ersten bis dritten März 2019" | handled: numbers N-de-4, N-de-5 |
| `am 3.4.-5.4.2019 in Göttingen` | "am dritten April bis fünften April 2019" | handled: numbers N-de-4, N-de-6 |
| `begannen um 13:30 Uhr` | "um 13 Uhr 30" | handled: numbers N-de-8 |
| `bereits um 9.15 Uhr` | "um 9 Uhr 15" | handled: numbers N-de-8 |
| `ein Termin am 3. 4. Mai musste` | "am dritten vierten Mai"; today "am dritten vierter Mai", the second ordinal with its own ending | open: #1374 |
| `ein anderer am 3. 3–4. Mai fiel` | "am dritten, dritten bis vierten Mai" on both runs; today "am 3. 3 bis 4. Mai", then "am 3. 3 bis vierten Mai" on the second run | open: #1375 |
| `(Abgabe am 3.4. ⇒ Mai verlegt)` | "am dritten April daraus folgt Mai" on both runs, as "am 3. April ⇒ Mai" reads | handled: numbers N-de-6 (#1383) |
| `trägt das Datum 03/04/2019,` | by the document's locale, in German "dritten April 2019"; today left as printed, the voice says "null drei null vier zweitausendneunzehn" | open: #131 |
| `Am 2019-06-14 lag die Rücklaufquote erst bei 1/12.` | "Am vierzehnten Juni 2019 ... bei 1 von 12" on both runs (the #1128 shape, a fraction after an ISO date, reads right here) | handled: numbers N-de-6, N-de-7 |
| `Insgesamt gingen 1.234 Protokolle ein` | "1234", "eintausendzweihundertvierunddreißig" | handled: numbers N-de-2 |
| `weitere 1 234 Bögen` | "1234 Bögen" (a thin space groups the digits); the voice reads it whole | handled: voice |
| `Im Jahr 1998 hatte Hagedorn` | "neunzehnhundertachtundneunzig" | handled: numbers N-de-3 |
| `die 1998 Proben umfasste` | the count "eintausendneunhundertachtundneunzig Proben" | handled: voice |
| `aus den 1990er Jahren` | "neunzehnhundertneunziger Jahren" | handled: numbers N-de-3 |
| `im Wintersemester 2018/19.` | "zweitausendachtzehn neunzehn", as German speakers say it | handled: voice |
| `Der 21. Teilnehmer` | "Der einundzwanzigste Teilnehmer" | handled: numbers N-de-5 |
| `erst der 100. Bogen` | "der hundertste Bogen" | handled: numbers N-de-5 |
| `bei 2,45 Stunden pro Woche` | "2 Komma 4 5 Stunden" | handled: numbers N-de-1 |
| `Hördauer bei −0,32. Rund` | "minus 0 Komma 3 2" | handled: numbers N-de-1, voice |
| `Rund 5 % der Protokolle` | "5 Prozent" | handled: units |
| `weitere 12,5 % wurden` | "12 Komma 5 Prozent" | handled: numbers N-de-1, units |
| `(Max.452,5)` | "Maximal 452 Komma 5" on both runs; today "Maximal 452,5" (the voice says "vierhundertzweiundfünfzig, fünf"), then "452 Komma 5" on the second run | open: #1339 |
| `Angaben wie z. B. 3.5 aus` | one reading on both runs; today "zum Beispiel 3.5" (the voice says "drei fünf"), then "3 Punkt 5" on the second run | open: #1409 |
| `von 0,0 bis 10,0, wobei 7,50 als` | "0 Komma 0 bis 10 Komma 0 ... 7 Komma 5 0", the trailing zero kept | handled: numbers N-de-1, N-de-4 |
| `auf 5,5 Mio. Euro über` | "5 Komma 5 Millionen Euro" | handled: units |
| `rund 1,2 Mrd. Euro für Medien` | "1 Komma 2 Milliarden Euro" | handled: units |
| `auf § 12 der Benutzungsordnung` | "Paragraf 12" | handled: voice |
| `auf §§ 3–5 des Landesbibliotheksgesetzes` | "Paragrafen 3 bis 5"; today "§§ 3 bis 5", the voice says nothing for "§§": "drei bis fünf" | new |
| `mit R in Version 3.10;` | "Version 3 Punkt 10", never "3 Komma 1 0" | handled: numbers N-de-1 |
| `in der 2. und 3. Auflage leicht` | "in der zweiten und dritten Auflage"; today "zweiten und dritte Auflage", the second ordinal loses the ending of the first | new |
| `nach der 3. Auflage, S. 112–118,` | "nach der dritten Auflage, Seite 112 bis 118" | handled: numbers N-de-4, N-de-5, abbreviations |
| `für die Jahre 2010–2015 auf` | "2010 bis 2015" | handled: numbers N-de-4 |
