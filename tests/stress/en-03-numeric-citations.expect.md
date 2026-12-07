# en-03 numeric citations: what to listen for

An aside citation goes without a trace; a citation the sentence needs is read as "reference N" (D-171 to D-173). A bracket that is no citation stays.

| Printed | Expected reading | Status |
|---|---|---|
| `lecture halls [1], in cars [2, 3] and on long flights [4–7].` | "lecture halls, in cars and on long flights." | handled: citations |
| `Earlier work [2–6, 16, 17] found` | "Earlier work found" | handled: citations |
| `as shown in [26], the drop` | "as shown in reference 26, the drop" | handled: citations |
| `See Refs. [53, 58] for two reviews` | "See references 53 and 58 for two reviews" | handled: citations |
| `; [12, p. 3] gives a short history` | "; reference 12, page 3 gives a short history" (the subject of its clause) | new |
| `[8], [9], [11].` | gone: "rather than attention." | handled: citations |
| `Their results disagree: [1]–[3], [5] report a small effect, whereas [10] reports none.` | "Their results disagree: references 1 to 3 and 5 report a small effect, whereas reference 10 reports none." | new |
| `Two of these studies [1, 2]–[3] used` | "Two of these studies used" | open: #1280 |
| `See references [1] or [3] for` | "See references 1 or 3 for" | handled: citations |
| `values between [3] 5 and 7 K` | "values between 5 and 7 kelvin" | handled: citations |
| `helped recall [14][15], while` | "helped recall, while" | handled: citations |
| `The authors of [17] go further` | "The authors of reference 17 go further" | handled: citations |
| `ends like this.¹²` | "ends like this." | open: #100 |
| `two marks at once,³⁻⁵ and` | "two marks at once, and" | open: #100 |
| `inside a clause¹⁸ before` | "inside a clause before" | open: #100 |
| `an exponent such as 10¹²` | "10 to the power of 12" | handled: numbers |
| `an isotope such as ¹⁴C` | "carbon-14", or the mark kept as printed: never dropped as a citation | handled: footnotes |
| `A probability p lies in [0, 1]` | kept: "in 0 to 1" or as printed | handled: citations |
| `an interval of days is written [7, 14]` | kept: an interval is no citation | new |
| `x ∈ [0, 1], [2] and [3] mixes` | kept as printed on both runs: after a sign and an interval "[2]" and "[3]" may be values as well as citations, so none is removed (#1425 ruling) | handled: citations |
| `such as [MH17] and [Lee+20] also` | kept as printed: no reference list labels them, so they are no keys (#377) | handled: citations |
| `"the effect [of pace] was small" [19].` | "the effect of pace was small", the citation gone | handled: citations |
| `In [20] the authors` | "In reference 20 the authors" | handled: citations |
| `; [21] used twelve.` | "; reference 21 used twelve." | new |
| `As [22] notes, small samples` | "As reference 22 notes, small samples" | new |
| `numbers: [23]–[25] all used headphones` | "numbers: references 23 to 25 all used headphones" | new |
| `and [26, 27] used loudspeakers` | "and references 26 and 27 used loudspeakers" | handled: citations |
