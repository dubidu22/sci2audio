# en-06 abbreviations: what to listen for

An abbreviation the voice would spell or clip is read in full where its entry in `data/en/abbreviations.toml` says it is meant (TP-08, D-227 to D-235); the ones the voice already reads right ("vs.", "etc.", "et al.") stay, and a full stop that ends the sentence still ends it.

| Printed | Expected reading | Status |
|---|---|---|
| `three speeds, i.e. slow, medium` | "three speeds, that is slow, medium" | handled: abbreviations |
| `Recall fell with speed (Fig. 2a)` | "(Figure 2a)" | handled: abbreviations |
| `short ones (Figs. 3–5).` | "(Figures 3 to 5)." | handled: abbreviations |
| `The fitted curve follows Eq. (8), and` | "follows Equation (8), and" | handled: abbreviations |
| `in Eqs. 9 and 10 give` | "in Equations 9 and 10 give" | handled: abbreviations |
| `the derivation runs through Eqs. (3)–(5).` | "Equations 3 to 5": the range of bracketed numbers stays "(3)–(5)" in the script, where a plain "3–5" reads "3 to 5" | new |
| `Approx. two thirds of` | "Approximately two thirds of" (capital kept) | handled: abbreviations |
| `cf. Sect. 4.2 and` | "compare Section 4.2 and" | handled: abbreviations |
| `the full counts in Tab. S3.` | "Table S3." | handled: abbreviations |
| `held fixed, e.g. the voice` | "held fixed, for example the voice" | handled: abbreviations |
| `between sessions, e.g., the time of day` | "for example, the time of day" | handled: abbreviations |
| `the order of the tables, etc. The speed effect` | "etcetera" by the voice, and the sentence ends after it | handled: abbreviations |
| `was approx. 12 per cent` | "approximately 12 per cent" | handled: abbreviations |
| `and ca. 4 per cent` | "and circa 4 per cent" | handled: abbreviations |
| `short ones, resp. for the first` | "respectively for the first" | handled: abbreviations |
| `Okafor et al. report a similar gap, and so do Brandt et al., although` | "et al" by the voice, no sentence end after either | handled: abbreviations |
| `Effects were tested w.r.t. the medium speed.` | "with respect to the medium speed." | handled: abbreviations |
| `medium and slow was n.s. at the usual level` | "not significant at the usual level": "n.s." is in no list and stays as printed | new |
| `row 3) was n.s. The same test` | "was not significant. The same test", the sentence ending after it (it does end there today; "n.s." stays as printed) | new |
| `the second block (Supp. Fig. 3) gave` | "(Supplementary Figure 3) gave": "Supp." is not read in full and the script cuts a sentence after it | new |
| `Fast vs. slow is the contrast` | "Fast versus slow" by the voice | handled: abbreviations |
| `to Suppl. Fig. 7 and App. B.` | "to Supplementary Figure 7 and Appendix B." | handled: abbreviations |
| `with older listeners (Exp. 2), and` | "(Experiment 2), and" | handled: abbreviations |
| `a third (Expt. 3) used children` | "(Experiment 3) used children": "Expt." is not read in full and the script cuts a sentence after it | new |
| `Prof. Okafor ran both.` | "Professor Okafor ran both." | handled: abbreviations |
| `at the medium speed. In Thm. 1 we show` | "In Theorem 1 we show" | handled: abbreviations |
| `the model of Sec. III under` | "Section 3 under" | handled: abbreviations |
| `viz. at the medium speed` | "namely at the medium speed" | handled: abbreviations |
| `mild conditions, s.t. the rate` | "such that the rate" | handled: abbreviations |
| `tables with nested headers etc. Each of these` | "etcetera.", then a new sentence | handled: abbreviations |
| `maps, charts, etc. A reader` | "etcetera.", then a new sentence | handled: abbreviations |
| `the speeds (approx. 140, 170 and 200 words per minute)` | "(approximately 140, 170 and 200 words per minute)" | handled: abbreviations |
| `the scores of the slow/n.s. group` | "of the slow, not significant group"; stays "slow/n.s." as printed today (its German twin "Wert/n.s." is #1343) | new |
