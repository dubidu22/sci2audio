# de-09 powers, ratios, fractions: what to listen for

Powers read "hoch" ("x Quadrat" after a letter), ratios read "zu", fractions "ein halb", "2 Drittel" or "17 von 20", and "×" reads "mal" (numbers_de.py N-de-7 to N-de-9, units.py). A sign the voice drops ("·", "^", "/") must not stand alone.

| Printed | Expected reading | Status |
|---|---|---|
| `zwischen 10² und 10⁶ Zellen` | "zwischen 10 hoch 2 und 10 hoch 6 Zellen" | handled: numbers N-de-9 |
| `im Mittel bei 2,5 · 10³.` | "2 Komma 5 mal 10 hoch 3"; today "2 Komma 5 · 10 hoch 3", and the voice drops the middle dot: "zwei Komma fünf zehn hoch drei" | new |
| `sank sie auf 3 · 10⁻⁴ des` | "3 mal 10 hoch minus 4"; today "3 · 10 hoch minus 4", the voice drops the dot: "drei zehn hoch minus vier" | new |
| `nur auf 3 × 10−4. Als` | "3 mal 10 hoch minus 4" | handled: numbers N-de-9, units |
| `Als Abbruchschwelle galt 10^-2, wie` | "10 hoch minus 2"; today left as printed before the comma (the voice says "zehn zwei"), though "10^-2 hier" is read | new |
| `schwankte über 10⁴–10⁶ K, im` | "10 hoch 4 bis 10 hoch 6 Kelvin" | handled: numbers N-de-4, N-de-9 |
| `über 10⁴−10⁶ K, was wir` | the same range, "10 hoch 4 bis 10 hoch 6 Kelvin" | handled: numbers N-de-4, N-de-9 (#1288) |
| `im Verhältnis 3:1 mit Pufferlösung` | "3 zu 1" | handled: numbers N-de-8 |
| `die Kontrollen im Verhältnis 1 : 4.` | "1 zu 4"; today left as printed, the voice says "eins vier" | new |
| `zeigten 17/20 ein Wachstum` | "17 von 20" | handled: numbers N-de-7 |
| `in der zweiten Serie nur 2/3.` | "2 Drittel" | handled: numbers N-de-7 |
| `Etwa ½ der Kolonien` | "ein halb" | handled: voice |
| `¾ der übrigen hatten` | "drei Viertel" | handled: voice |
| `und 3½ Stunden nach` | "drei ein halb Stunden" (or "dreieinhalb") | handled: voice |
| `reichte von 1:10 bis 1:10 000.` | "von 1 zu 10 bis 1 zu 10 000"; today "von 1 Uhr 10 bis 1 zu 10 000", the first ratio read as a time | new |
| `Die Trefferquote lag bei 1/3, also` | "ein Drittel" | handled: numbers N-de-7 |
| `mit 1920 × 1080 Bildpunkten` | "1920 mal 1080" | handled: units |
| `auf 512x512 zugeschnitten` | "512 mal 512" | handled: units (#1037) |
| `eine Fläche von 4 mm² ab` | "4 Quadratmillimeter" | handled: units |
| `wie x², ihr Volumen wie x³,` | "x Quadrat ... x hoch 3" | handled: numbers N-de-9 |
| `und die Dichte fällt wie 1/x.` | "1 durch x"; today left as printed, the voice says "eins x" | new |
| `setzten wir t^0,5 an,` | "t hoch 0 Komma 5"; today left as printed, the voice says "te null fünf" | new |
| `für späte Zeiten t^(1/3).` | "t hoch ein Drittel"; today "t^(ein Drittel)", the voice drops the caret | new |
| `die Fundamentalmatrix (I − P)⁻¹, deren` | "I minus P, hoch minus 1" | handled: numbers N-de-9 |
| `größter Eintrag 4,2 × 10⁵ betrug` | "4 Komma 2 mal 10 hoch 5" | handled: numbers N-de-9, units |
| `Als Gewichtsfunktion dient e^{-x};` | "e hoch minus x"; today left as printed, the voice says "e x" | new |
| `beträgt 2^10 Sekunden.` | "2 hoch 10 Sekunden" | handled: numbers N-de-9 |
| `bei −2,1 zwischen 10³ und 10⁵ Zellen` | "minus 2 Komma 1 zwischen 10 hoch 3 und 10 hoch 5" | handled: numbers N-de-1, N-de-9 |
| `von 10⁻⁷ bis 10⁻⁶ m und` | "10 hoch minus 7 bis 10 hoch minus 6 Meter" | handled: numbers N-de-9, units |
| `im Maßstab 1:25 000 kartiert` | "1 zu 25 000" | handled: numbers N-de-8 |
| `die Chancen stehen also 19:1 gegen` | "19 zu 1" | handled: numbers N-de-8 |
| `Ein Volumen von 2 m³ Sediment` | "2 Kubikmeter" | handled: units |
