# en-05 links: what to listen for

A URL, DOI, arXiv id or e-mail address is never spelled out; it goes, and the sentence around it is repaired so no "available at ." or "Contact:." is left (TP-07, D-167 to D-170).

| Printed | Expected reading | Status |
|---|---|---|
| `available at https://data.example.org/listening/v2/recordings.zip.` | "available." | handled: links |
| `a public repository (https://code.example.com/okafor/tablespeak) and` | "a public repository and" | handled: links |
| `mirrored at www.example.org/mirror/tablespeak, and` | "mirrored, and" | handled: links |
| `fetched from https://code.example.com/okafor/tablespeak/archive?tag=v1.4&format=tar.` | "fetched." | handled: links |
| `archived under doi:10.1000/xyz123 and` | "archived and" | handled: links |
| `its own identifier (DOI: 10.5555/tables.2026.0417).` | "its own identifier." | handled: links |
| `the main data set is https://doi.org/10.5555/tables.2026.0417, which resolves` | a reading that leaves the verb whole, e.g. "the main data set is a DOI link, which resolves"; reads "the main data set is, which resolves" today | new |
| `The preprint of this paper is arXiv:2101.01234v2 and an earlier` | "The preprint of this paper is on arXiv and an earlier ..." or similar; reads "The preprint of this paper is and an earlier" today | new |
| `posted as arXiv:2012.09876.` | "posted." | handled: links |
| `a workshop note [https://notes.example.org/fig-build] and` | "a workshop note and" | handled: links |
| `longer report (see https://reports.example.com/2025/fig-build.pdf for details).` | "longer report." | handled: links |
| `See https://notes.example.org/proofs for the proof that every list of cells ends` | the sentence's words kept, e.g. "A proof that every list of cells ends ..." is online; reads a fragment "for the proof that every list of cells ends ..." glued to the sentence before today (the short-purpose twin loses its whole sentence, #1411) | new |
| `Okafor, at a.okafor@example.org, and` | "Okafor, and" | handled: links |
| `to {lindqvist,brandt}@example.com.` | "questions about the code." (the address and its "to" go) | handled: links |
| `Contact: data-desk@example.org.` | gone whole: a label sentence that only holds its address | handled: links |
| `Brandt (brandt@example.org) before` | "Brandt before" | handled: links |
| `»https://schule.example.org/projekt«Haverkamp and lists` | "Haverkamp and lists": the link and its marks go, the glued name stays | handled: links |
| `Neither the school nor https://partner.example.org nor the funder` | "Neither the school nor the funder" | handled: links |
| `from https://forms.example.org/consent?id=42&lang=en, and` | "a template, and" | handled: links |
| `as in "https://quotes.example.org/a." and "https://quotes.example.org/b." Then` | "Some tools print a link inside quotation marks. Then the sentence goes on.": the two quoted links are one run, and "as in" and the comma before it go with it (#2123) | handled: links |
| `a closing bracket (https://brackets.example.org/x)).` | "a closing bracket." | handled: links |
| `A short address such as example.org/t may also` | "A short address such as this may also ..." or the address kept; reads "A short address such may also" today: the "as" of "such as" goes with the link | new |
| `as here: example.com.` | kept as printed today (a bare domain without a path is no link to the step); "example dot com" is short enough to hear | handled: links |
