# en-01 character residue: what to listen for

Text copied out of a PDF viewer keeps ligatures, maths letters, spacing accents and invisible characters; each is read as the plain letter it stands for, and an invisible character is not heard at all (D-153).

| Printed | Expected reading | Status |
|---|---|---|
| `The ﬁrst calibration run used the oﬀset table` | "The first calibration run used the offset table" (ligatures ﬁ, ﬀ) | handled: characters |
| `of Garc´ıa and G¨obel, which lists one coeﬃcient` | "of García and Göbel, which lists one coefficient" (spacing acute on a dotless i, spacing diaeresis, ligature ﬃ) | handled: characters |
| `We reﬂect the ﬂow of each channel` | "We reflect the flow of each channel" | handled: characters |
| `a linear map 𝐀𝐱 on ℝ³, where 𝑥 is the raw reading` | "a linear map A x on R three (or R cubed), where x is the raw reading" (maths bold and italic letters, double-struck R) | handled: characters |
| `and 𝐀 is a 3 × 3 matrix ﬁtted` | "and A is a 3 by 3 (or 3 times 3) matrix fitted" | handled: characters |
| `Sensor 7 reported values` | "Sensor 7 reported values" (a no-break space between word and number) | handled: characters |
| `and sensor 9 lost its clock` | "and sensor 9 lost its clock" (a thin space) | handled: characters |
| `Brandt and Sch¨afer proposed a ﬁx` | "Brandt and Schäfer proposed a fix" | handled: characters |
| `the window length 𝑛 is taken` | "the window length n is taken" (maths italic n) | handled: characters |
| `the cali­bration converges` | "the calibration converges" (a soft hyphen U+00AD inside the word) | handled: characters |
| `and the con­vergence is monotone` | "and the convergence is monotone" (a soft hyphen U+00AD inside the word) | handled: characters |
| `The drift term follows f´(x) = 2ax + b` | "The drift term follows f prime of x equals 2ax plus b"; today "f(x)": the acute used as a prime is dropped | open: #1330 |
| `so the slope f´ at zero is simply b` | "so the slope f prime at zero is simply b"; today "the slope f at zero" | open: #1330 |
| `after the constant, a`, as printed` | "after the constant, a, as printed" (or "a grave"); today the lone grave stays and is read | open: #1332 |
| `the cross-reference ´¸cf. Table 2 in front` | "the cross-reference compare Table 2 in front" (an accent before another accent that makes no one character with it and the letter is not read, #1350) | handled: characters |
| `and a power as 3˙−3 where` | "3 to the minus 3" or "3 minus 3"; today "3˙minus 3", and "3ṁinus 3" on the second run | open: #1395 |
| `The word mea​surement holds a zero-width space` | "The word measurement" (a zero-width space U+200B inside the word) | handled: characters |
| `the name Lindq⁠vist holds a word joiner` | "the name Lindqvist" (a word joiner U+2060 inside the name) | handled: characters |
| `the figure 12 000 uses a no-break space` | "the figure twelve thousand" (a no-break space as thousands separator) | handled: numbers |
| `The value 0.5 mm uses a thin space` | "The value 0.5 millimetres" (a thin space before the unit) | handled: units |
| `the bold vector 𝐯 and the italic scalar 𝜆 obey 𝐀𝐯 = 𝜆𝐯` | "the bold vector v and the italic scalar lambda obey A v equals lambda v" | handled: characters |
| `the script letter ℒ names the loss` | "the script letter L names the loss" | handled: characters |
| `The double-struck ℕ stands for` | "The double-struck N stands for" | handled: characters |
| `the ﬄ in baﬄing and the ﬃ in eﬃcient` | "the ffl in baffling and the ffi in efficient" | handled: characters |
| `in the word ﬆrong` | "in the word strong" (the rare ﬆ ligature) | handled: characters |
| `Montoya and ¸Celik reached` | "Montoya and Çelik reached" (a spacing cedilla before its capital) | handled: characters |
| `with a diﬀerent sensor family` | "with a different sensor family" | handled: characters |
