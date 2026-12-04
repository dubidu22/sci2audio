# en-11 units, magnitudes, symbols: what to listen for

A unit right after a number is read in words, singular after exactly "1"; "/" and negative exponents read "per"; a glued K, M or bn reads "thousand", "million", "billion"; "~" reads "about", "≈" "approximately" and a glued "x" "times" (units.py, units.toml, D-236 to D-242). A unit is not read after a label word ("Figure 2 A").

| Printed | Expected reading | Status |
|---|---|---|
| `Each animal received 3.5 mg/kg of the test compound` | "3.5 milligrams per kilogram" | handled: units |
| `and a second group 10 mg/kg.` | "10 milligrams per kilogram"; today left as printed ("group" is a label word, so "10" counts as a label), the voice spells "M G slash K G" | new |
| `was held at 37 °C, and the cage air at 22°C` | "37 degrees Celsius ... 22 degrees Celsius" | handled: units |
| `with a humidity of 55 %.` | "55 percent" | handled: voice |
| `The infusion pump delivered 0.2 mL/h` | "0.2 millilitres per hour" | handled: units |
| `the tracer, 5 µg in 2 µL of saline` | "5 micrograms in 2 microlitres" | handled: units |
| `after 30 min and again after 2 h.` | "30 minutes ... 2 hours" | handled: units |
| `The specific heat came to 4.2 J/(kg·K)` | "4.2 joules per kilogram per kelvin" | handled: units |
| `over the samples was 2.5 m s⁻¹.` | "2.5 metres per second" | handled: units |
| `such as 300 K marks the furnace` | "300 kelvin" | handled: units |
| `the potassium isotope ⁴⁰K was used` | "potassium-40", or as printed ("forty K"); never "40 thousand" | handled: units (#449) |
| `The decay rate was 2 s^−1, and` | "2 per second" on both runs; today "2 s to the power of minus 1", then "2 seconds to the power of minus 1" | open: #1363 |
| `the mesh area 2 m^5 in one faulty input file` | "2 metres to the power of 5" | handled: units |
| `A beam of 2x m^2 was assumed` | "2 times m squared" (the #1354 shape reads so today) | handled: units |
| `The resistance of the probe was 470 Ω at room temperature and 2.2 kΩ when cold.` | "470 ohms ... 2.2 kilohms" | handled: units |
| `The lab used 2019 kWh in its first month` | "2,019 kilowatt hours"; today the year reading "twenty nineteen kilowatt hours" | open: #1349 |
| `at a cost of 5 € per day` | "5 euros per day" | handled: voice |
| `Particle sizes were near 3 µm, and the salt content of the buffer was 5 ‰.` | "3 micrometres ... 5 per mille" | handled: units |
| `A 5-km cable linked` | "A 5-kilometre cable" | handled: units |
| `Our crawler indexed 441K apps and 2.3M reviews, about 1.2bn words` | "441 thousand apps and 2.3 million reviews, about 1.2 billion words" | handled: units |
| `gave a 10x speedup over the serial one` | "a 10 times speedup" | handled: units |
| `A run took ~5 hours on 64 cores, ∼ 20 GB of memory and roughly 3 TB of disk.` | "about 5 hours ... about 20 gigabytes ... 3 terabytes" | handled: units |
| `The voltage was 3.3 V, and the current 15 mA.` | "3.3 volts ... 15 milliamperes" | handled: units |
| `A mass of 5 𝑚 in the model is a variable` | "a mass of 5 m in the model": a slanted maths letter after a number is a variable, kept as printed in the script and said as its letter by the voice (#1087) | handled: unicode-clean-up |
| `and a value of 2 n is twice the sample size` | "2 n" | handled: units |
| `The pressure in the chamber was 101.3 kPa, and the flow 3 L/min.` | "101.3 kilopascals ... 3 litres per minute" | handled: units |
| `The density, 1.05 g/cm³, matches` | "1.05 grams per cubic centimetre" | handled: units |
| `the acceleration, 9.81 m/s², is standard` | "9.81 metres per second squared" | handled: units |
| `logged at 98.6 °F, and a cable of 12 m was entered` | "98.6 degrees Fahrenheit ... 12 metres" in an en-GB or plain en job, "meters" in an en-US job | open: #114 |
| `The noise floor was −90 dBm, the sampling rate 44.1 kHz, and the sensor drift 0.5 ppm per day.` | "minus 90 D B M ... 44.1 kilohertz ... 0.5 P P M" | handled: units, voice |
| `A dose of 1 mg was the minimum, and 1.5 mg the usual.` | "1 milligram ... 1.5 milligrams" | handled: units |
| `An angle of 45° separated the beams, and the pressure was ≈ 2 bar.` | "45 degrees ... approximately 2 bars" | handled: units |
