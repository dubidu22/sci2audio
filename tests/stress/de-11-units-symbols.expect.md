# de-11 units, magnitudes, symbols: what to listen for

A unit right after a number is read in words, "1" by the unit's gender and case ("nach einer Stunde"); "/" and negative exponents read "pro"; "Mio." and "Mrd." read "Millionen", "Milliarden"; "~" reads "etwa", "≈" "ungefähr" and a glued "x" "mal" (units.py, de/units.toml, D-476, D-480). A unit is not read after a label word ("Abbildung 2 A").

| Printed | Expected reading | Status |
|---|---|---|
| `Jedes Tier erhielt 3,5 mg/kg der` | "3 Komma 5 Milligramm pro Kilogramm" | handled: units |
| `eine zweite Gruppe 10 mg/kg.` | "10 Milligramm pro Kilogramm"; today left as printed ("Gruppe" is a label word, so "10" counts as a label), the voice says "em ge ka ge" | new |
| `bei 37 °C, die Raumluft wurde auf 22°C` | "37 Grad Celsius ... 22 Grad Celsius" | handled: units |
| `Luftfeuchte von 55 %.` | "55 Prozent" | handled: units |
| `förderte 0,2 ml/h über 2 Std., die` | "0 Komma 2 Milliliter pro Stunde über 2 Stunden" | handled: units |
| `nach 30 min und erneut nach 1 h.` | "30 Minuten ... nach einer Stunde" | handled: units |
| `bei 5 ‰, die Partikel waren etwa 3 µm groß` | "5 Promille ... 3 Mikrometer" | handled: units |
| `betrug 3,6 J/(kg·K), die` | "3 Komma 6 Joule pro Kilogramm pro Kelvin" | handled: units |
| `im Kanal 2,5 m s⁻¹ und` | "2 Komma 5 Meter pro Sekunde" | handled: units |
| `der Zentrifuge 9,81 m/s².` | "9 Komma 8 1 Meter pro Quadratsekunde" | handled: units (D-646) |
| `bei 1,05 g/cm³, der Druck bei 101,3 kPa, der Durchfluss bei 3 l/min.` | "Gramm pro Kubikzentimeter ... Kilopascal ... 3 Liter pro Minute" | handled: units |
| `Die Zerfallsrate betrug 2 s^−1, und` | "2 pro Sekunde" on both runs (the English twin is #1363) | handled: units |
| `die Fläche als 2 m^5 hier.` | "2 Meter hoch 5"; today "2 Meter^5 hier.", the voice says "Meter fünf" | open: #1364 |
| `maß 470 Ω bei Raumtemperatur und 2,2 kΩ im` | "470 Ohm ... 2 Komma 2 Kiloohm" | handled: units |
| `im ersten Monat 2019 kWh, ein` | "zweitausendneunzehn Kilowattstunden" (German reads the year and the count alike) | handled: units, voice |
| `legte dabei 1.250 km zurück, im Mittel mit 80 km/h.` | "1250 Kilometer ... 80 Kilometer pro Stunde" | handled: numbers N-de-2, units |
| `Ein Messtag kostete 5 € pro Tier` | "5 Euro pro Tier" | handled: units |
| `die gesamte Förderung betrug 5 Mio. €.` | "5 Millionen Euro"; today "5 Million Euro", while "5 Mio. Euro" reads "Millionen" | new |
| `Probe von ca. 5 l rechneten` | "zirka 5 Liter" | handled: abbreviations, units |
| `mit ~5 Stunden Laufzeit` | "etwa 5 Stunden" | handled: units |
| `etwa 20 GB Speicher` | "20 Ge Be", as people say it | handled: voice |
| `arbeitete 10-fach schneller` | "zehnfach" | handled: voice |
| `lief auf der Grafikkarte 10x schneller` | "10 mal schneller" | handled: units |
| `Ein 5-km-Kabel verband` | "Ein 5-Kilometer-Kabel" | handled: units |
| `der Strom 15 mA, die Abtastrate 44,1 kHz` | "15 Milliampere ... 44 Komma 1 Kilohertz" | handled: units |
| `die Drift des Sensors 0,5 ppm pro Tag` | "0 Komma 5 Pe Pe Em pro Tag" | handled: units, voice |
| `Eine Dosis von 1 mg galt` | "von einem Milligramm" | handled: units |
| `nach 1 Stunde wurde erneut gemessen` | "nach einer Stunde"; today left as printed (a word, no unit symbol), the voice says "nach eins Stunde" | new |
| `der Druck lag bei ≈ 2 bar.` | "ungefähr 2 Bar" | handled: units |
| `Bei einer Masse von 5 𝑚 im Modell` | "von 5 m im Modell": a slanted maths letter after a number is a variable, kept as printed in the script and said as its letter by the voice (#1087) | handled: unicode-clean-up |
| `fiel auf −12 °C, und` | "minus 12 Grad Celsius" | handled: units, voice |
| `das Isotop ⁴⁰K diente als Tracer` | "Kalium-40", or "40 K"; never "40 tausend"; today left as printed (#449), and the German voice drops the raised digits: only "Ka" is heard | new |
| `Der Schallpegel betrug 65 dB(A) am` | "65 De Be A" (or "Dezibel A") | handled: voice |
| `Eine Probenfläche von 2x m^2 wurde` | "2 mal m Quadrat"; today "2 mal m^2", the voice says "zwei mal em zwei" | open: #1354 |
