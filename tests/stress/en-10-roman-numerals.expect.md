# en-10 Roman numerals: what to listen for

A Roman numeral after a keyword such as "Phase", "Type", "War", "Chapter" or "Section" reads as a number (numbers.py R1, D-185); a run of them reads as a list or a range. A lone "I" after a lowercase word is the pronoun, and a letter glued into a word ("X-rays") is no numeral.

| Printed | Expected reading | Status |
|---|---|---|
| `in the years after World War II, when` | "World War 2" | handled: numbers R1 |
| `passed through Phase I, Phase II and Phase III before` | "Phase 1, Phase 2 and Phase 3" | handled: numbers R1 |
| `went on to Phase IV surveillance` | "Phase 4" | handled: numbers R1 |
| `Our sample covers Phases I–III only` | "Phases 1 to 3" | handled: numbers R1 |
| `split into Volume II and Volume III, and Book IV holds` | "Volume 2 and Volume 3, and Book 4" | handled: numbers R1 |
| `Chapter I. describes the archive and Chapter II. the coding rules` | "Chapter 1 describes ... Chapter 2 the coding rules", no sentence end after the numeral | handled: numbers R1 |
| `Chapters I. — II. together form` | "Chapters 1 to 2", read whole as "Chapters I — II" is; the full stop after "II." ends no sentence | handled: numbers R1 (#1300) |
| `Section IV gives the statistical model, and Appendix III lists` | "Section 4 ... Appendix 3" | handled: numbers R1 |
| `Table II summarises the trials by phase, and Figure III shows` | "Table 2 ... Figure 3" | handled: numbers R1 |
| `begin with Part I and skip Part II.` | "Part 1 and skip Part 2" | handled: numbers R1 |
| `A Type I error rejects` | "A Type 1 error" | handled: numbers R1 |
| `Type I and Type II errors trade against` | "Type 1 and Type 2 errors" | handled: numbers R1 |
| `In Study II we set the first rate at five percent, and in Experiment III` | "Study 2 ... Experiment 3" | handled: numbers R1 |
| `Stage II tumours were excluded, as were Grade III lesions, while Class IV devices` | "Stage 2 ... Grade 3 ... Class 4" | handled: numbers R1 |
| `a hospital founded under Louis XIV and refounded` | "Louis the Fourteenth"; today left as printed, the voice spells "X I V" | new |
| `a hand that I can still read with some effort, and I have transcribed` | the pronoun "I" both times | handled: numbers R1 |
| `In Phase I and X-rays the archive is thin` | "Phase 1 and X-rays" | handled: numbers R1 (#1300) |
| `and X-ray reports were filed apart` | "X-ray reports" | handled: numbers R1 |
| `The notes for Trial II and Trial III are complete, and so is the ledger for Level IV wards.` | "Trial 2 and Trial 3 ... Level 4 wards" | handled: numbers R1 |
| `issued as part III of a series` | "part 3" | handled: numbers R1 |
| `calls the second wave of trials Wave II, and` | "Wave 2"; today left as printed ("wave" is no keyword), the voice spells "I I" | new |
| `speaks of Henry VIII as the model` | "Henry the Eighth"; today left as printed, the voice spells "V I I I" | new |
| `Pope John XXIII appears once` | "Pope John the Twenty-third"; today left as printed, the voice spells "X X I I I" | new |
| `as in the part I think matters most` | the pronoun: "the part I think", no "part 1" | handled: numbers R1 |
| `in Tier II and Tier III of the project` | "Tier 2 and Tier 3" | handled: numbers R1 |
| `listed in Sections II and III of the appendix` | "Sections 2 and 3" | handled: numbers R1 |
| `a summary of Chapters III–V closes` | "Chapters 3 to 5" | handled: numbers R1 |
| `in the boxes marked I to XII.` | "boxes marked 1 to 12"; today left as printed, the voice reads "I to X I I" | new |
