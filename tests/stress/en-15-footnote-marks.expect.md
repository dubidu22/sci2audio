# en-15 footnote marks: what to listen for

A footnote or affiliation mark is left out of the running text and its note is read after the sentence that holds the mark (TP-05, #213); a raised mass number such as ¹³C is no mark and stays. This text is plain text, so its marks are raised Unicode digits and symbols, not tagged runs.

| Printed | Expected reading | Status |
|---|---|---|
| `Hanna Lindqvist¹,² and Tomas Okafor²*` | "Hanna Lindqvist and Tomas Okafor", the affiliation marks gone; today the marks stay and the four title-block lines run together as one sentence (closest: #431, #1372) | new |
| `¹ Institute for Corvid Studies, Northvale` | "Institute for Corvid Studies, Northvale" on a line of its own, its mark gone; today the raised one stays (closest: #431) | new |
| `* Corresponding author` | "Corresponding author", the asterisk gone; today kept and run into the affiliation line | new |
| `the length of the day.¹ In captivity` | "the length of the day." then "Footnote 1. This holds for wild ravens ..." then "In captivity"; today the raised one stays and there is no sentence break before "In captivity" | new |
| `lasts longer,² and some birds` | "lasts longer, and some birds", the mark gone, its note read after the sentence; today the mark stays | new |
| `never finish it at all.³ Brandt` | "never finish it at all." then a new sentence "Brandt ..."; today the mark stays and the sentence runs on | new |
| `Brandt and Montoya⁴ described` | "Brandt and Montoya described", the mark after a name gone; today it stays | new |
| `labelled with ¹³C and followed` | "labelled with carbon-13", or the mass number kept as printed: never dropped as a mark | handled: footnotes |
| `The ratio of ¹³CO₂ to ¹²CO₂ in the breath` | the mass numbers kept ("13 C O 2 to 12 C O 2" or as printed) | handled: footnotes |
| `received ¹⁵N instead` | "received nitrogen-15", or the mass number kept as printed | handled: footnotes |
| `"a slow shedding that never quite stops."⁵ One keeper` | the quote read, the mark after the closing quote gone, then a new sentence "One keeper"; today the mark stays and the sentence runs on | new |
| `"look ragged by midsummer"† and seemed` | "look ragged by midsummer and seemed", the dagger gone; today it stays | new |
| `call less often*, could not be checked` | "call less often, could not be checked", the asterisk gone; today it stays | new |
| `CI¹ [12, 19] days, is wide` | "confidence interval 12 to 19 days, is wide"; today "CI¹ days": the interval is removed as a citation | open: #341 |
| `eleven birds only,⁶ and two of them` | "eleven birds only, and two of them"; today the mark stays | new |
| `before the moult ended.⁷ ⁸ We report` | "before the moult ended." then "We report", both marks gone; today both stay and the sentence runs on | new |
| `large (d = 1.4)⁹ and did not depend` | "large, d equals 1.4, and did not depend", the mark after the bracket gone (not an exponent); today it stays | new |
| `the age of the bird.¹⁰ Older birds` | "the age of the bird." then "Older birds"; today the two-digit mark stays and the sentence runs on | new |
| `about 3 mm per day,¹¹ close to` | "about 3 millimetres per day, close to"; today the mark stays after the comma | new |
| `twenty minutes;¹² and the scales` | "twenty minutes; and the scales"; today the mark stays | new |
| `¹ This holds for wild ravens` | "Footnote 1. This holds for wild ravens ...", read after the sentence of its mark; today read at the end, where printed, starting with the raised one | new |
| `¹³ The scales were checked against a reference weight.\n† Said in the first summer` | two notes, each read on its own ("Footnote 13 ...", "Footnote dagger ..."); today the dagger and asterisk notes run into note 13 | new |
