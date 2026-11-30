# en-07 English numbers: what to listen for

The voice reads plain numbers, years and dates; the numbers step reads only what it gets wrong: minus signs, ranges, four-digit counts, trailing zeros, ISO dates and grouped digits (numbers.py N1 to N4, N9, N10). Label and version numbers keep their reading (#150).

| Printed | Expected reading | Status |
|---|---|---|
| `The survey ran from 2010–15 at` | "from 2010 to 15" | handled: numbers N2 |
| `enrolled 1234 participants, of whom 1,180` | "1,234 participants": a count, not "twelve thirty-four" | handled: numbers N3 |
| `Recruitment began on 2019-03-12 at` | "on 12 March 2019" | handled: numbers N9 |
| `had been seen in 1998; that clinic later contributed 1998 samples` | the year "nineteen ninety-eight", then the count "1,998 samples" | handled: numbers N3 |
| `Ages ranged from 18-25 in the student arm to 3–5 decades older` | "from 18 to 25 ... 3 to 5 decades" | handled: numbers N2 |
| `spent 2.50 per day` | "2 point 5 0": the trailing zero kept | handled: numbers N4 |
| `the archive holds 50 000 records` | "50,000 records" (a thin space groups the digits) | handled: numbers N10 |
| `roughly 12.5% of them incomplete` | "12.5 percent" | handled: voice |
| `anxiety was −.32, and the mean change was −0.47 points` | "minus point 3 2 ... minus 0.47" | handled: numbers N1 |
| `the 21st percentile of the third site was close to the 1st percentile` | "twenty-first ... first" | handled: voice |
| `the 2nd and 3rd waves differed by under 4%` | "second and third ... 4 percent" | handled: voice |
| `Some 2000 forms arrived after the deadline, and in 2000 the postal` | "two thousand" both times | handled: voice |
| `All analyses used Python 3.10 with` | "Python 3 point 10", never "3 point 1" | handled: numbers (#150) |
| `at version v2.1.3, pinned in the lock file as 2.1.3;` | "version 2 point 1 point 3"; today the voice drops the points: "v two one three ... two one three" | new |
| `Sections 3.10–3.20 of the protocol` | "Sections 3 point 10 to 3 point 20"; today "3.10 to 3.20", which the voice reads "3 point 1 to 3 point 2" | open: #1380 |
| `and Figure 2.10 kg shows the weight distribution` | "Figure 2 point 10 kg" on both runs; the second run reads "kilograms" | open: #1377 |
| `identifiers such as ID 004417 were` | "ID 0 0 4 4 1 7", digit by digit; today the leading zeros go: "four thousand four hundred seventeen" | new |
| `the help line, 0800 555 0193, was staffed` | digit by digit, "0 8 0 0, 5 5 5, 0 1 9 3"; today "eight hundred, five hundred fifty-five, one ninety-three" | new |
| `A form signed 03/04/2019 was read` | a date by the document's locale; today left as printed, read "three zero four twenty nineteen" | open: #131 |
| `Of 1234 cases checked twice, 97.5 percent agreed.` | "1,234 cases" | handled: numbers N3 |
| `The budget came to 1,234,567 in local currency, about 0.8 million` | "one million two hundred thirty-four thousand ...", "0.8 million" | handled: voice |
| `and the 2019 kg of returned paper` | "the 2,019 kilograms"; today "the 2019 kilograms", read as a year (a count before a unit after "the"; #563 reads "2019 kg" without "the") | new |
| `Over 2019 people answered the final question` | "over 2,019 people"; today the year reading "twenty nineteen people" | new |
| `between 2001–2005 by 1.1%` | "between 2001 and 2005"; today "between 2001 to 2005" | new |
| `the seed was 42, and run number 17 of 20 failed` | "42 ... 17 of 20" | handled: voice |
| `The 1990s saw the first such survey` | "the nineteen-nineties" | handled: voice |
| `appeared in the mid-2000s` | "the mid two-thousands" | handled: voice |
| `asked about income above 100,000.` | "one hundred thousand" | handled: voice |
