# en-18 stacked families: what to listen for

Where a citation, a sign, a unit, an abbreviation, a statistic and a link meet in one sentence, each step must read its own piece as if the others were not there, and a second run over the script must read the same as the first (D-577).

| Printed | Expected reading | Status |
|---|---|---|
| `at 5 °C (Okafor, 2019) > 3x the noise floor` | the same on both runs ("3 times the noise floor"); today run 1 "greater than 3x", run 2 "greater than 3 times" | open: #1355 |
| `at 2 °C [4] < 2x the floor` | "2 degrees Celsius less than 2 times the floor", the citation gone | handled: citations |
| `rated for −10 to 40 °C (Brandt, 2018), and` | "minus 10 to 40 degrees Celsius," | handled: units |
| `in the range 4–8 °C [5, 6] throughout` | "4 to 8 degrees Celsius throughout" | handled: units |
| `Okafor et al.¹ report the same drop` | "Okafor et al. report the same drop", the raised citation mark gone; today "et al.¹" as printed | open: #100 |
| `as do Lindqvist et al.² for wooden rooms` | "Lindqvist et al. for wooden rooms" | open: #100 |
| `t(34) = 2.1, p < .05 (Brandt, 2020), see https://example.org/data for the raw scores` | "t of 34 equals 2.1, p less than .05, for the raw scores": the link goes with "see" (links rule 4) | handled: links |
| `d = 0.5 [7], matches` | "d equals 0.5, matches" | handled: citations |
| `95% CI [1.2, 3.4] [8] is narrow` | "95% confidence interval 1.2 to 3.4 is narrow", the citation gone | handled: statistics |
| `as is 90% CI¹ [1.1, 2.9] for the outdoor takes` | "90% confidence interval 1.1 to 2.9"; today the mark hides the CI and it stays "CI¹ [1.1, 2.9]" | open: #341 |
| `with 50% (Okafor, 2019) CI.` | the same on both runs; today run 1 "50% CI.", run 2 "50% confidence interval ." | open: #1423 |
| `See S. [12] 2021 for the original setup` | "See S. 2021", the same on both runs | handled: citations |
| `Fig. 3 (2019) for the room plan` | "Figure 3 (2019)", a bare year after a label kept | handled: abbreviations |
| `the review in [12] A. Brandt's notes` | the same on both runs ("reference 12, A. Brandt's notes"); today run 2 reads "reference 12 amperes." | open: #405 |
| `measured 12 × 8 m (Okafor, 2019) and` | "12 times 8 metres and" | handled: units |
| `3 × 10⁴ samples were taken per room [9].` | "3 times 10 to the power of 4 samples were taken per room." | handled: numbers |
| `Where xy < 2x held, the recording` | read the same on both runs (today both "2 times"); whether "2x" after a sign is a variable is not ruled | undecided: #405 |
| `Cold rooms ⇒ [10] shorter takes` | "Cold rooms implies shorter takes" | handled: statistics |
| `and warm ⇒ ¬(Brandt, 2020).` | the arrow kept as printed, nothing after the negation; today "warm implies ¬." | open: #1302 |
| `The pairs people/ [11] groups and` | the same on both runs; today run 1 "people/ groups", run 2 "people and groups" | open: #1422 |
| `and Table / [1] Table were copied` | the same on both runs; today run 1 "Table / Table", run 2 "Table and Table" | open: #1422 |
| `A rate of 120 words/min (Lindqvist, 2021) was the target` | "120 words per minute was the target" | handled: slashes |
| `within ± 5% [3].` | "plus or minus 5% [3]": a bracket after a percentage is no citation (#634 ruling) | handled: citations |
| `4,250 sec-\nonds, and the shortest 0.5 min (Okafor, 2019) [2].` | "4,250 seconds, and the shortest 0.5 minutes." | handled: hyphens |
| `In 2020 [1] the team` | "In 2020 the team" | handled: citations |
| `measured 3x[2] more noise outdoors` | the same on both runs; today run 1 "3 times [2] more", run 2 "3 times more" | open: #1360 |
| `Jones, 2020 [1] holds for indoor rooms only` | "Jones, 2020 holds" on both runs, the year of an author-year citation | handled: numbers |
| `A speaker at 70 dB (A) [13] is loud` | "70 decibels A is loud" | handled: units |
| `p = .003 (Okafor, 2019; https://doi.org/10.1234/abcd) is the value` | "p equals .003 is the value" | handled: citations |
| `R² = .87 [14], see also www.example.org/fits, and` | "R squared equals .87, and" | handled: links |
| `β = −0.21 (Brandt, 2020) was steeper` | "beta equals minus 0.21 was steeper" | handled: statistics |
