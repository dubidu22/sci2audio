# en-17 code, tables and symbols: what to listen for

Code, tables and figures are not read; a short notice says so (D-55, D-545). Plain text has no markup, so code in a .txt is read as printed (#284, not planned); a lone dash or bullet line says nothing (#652), and dash and bullet lines are list items (#1002).

| Printed | Expected reading | Status |
|---|---|---|
| `The classifier gives each recording a score between 0 and 1. In the\nscoring script` | a hard-wrapped paragraph: the wraps read as spaces, two sentences | handled: layout |
| `written as the arrow function x => x > 0.8 in the configuration file` | "the arrow function x arrow x greater than 0.8", or the code as printed; today "x implies x greater than 0.8" (closest: #854, fixed for Markdown inline code only; #284, no code detection in plain text) | new |
| `shifted by x => x + 1 before it is logged` | "shifted by x arrow x plus 1"; today "x implies x + 1" | new |
| `    for rec in recordings:\n        s = model.score(rec)` | read aloud as printed, by decision (#284 closed as not planned: plain text has no code detection); today all four lines run into one sentence, "for rec in recordings: s equals model.score(rec) if s greater than threshold: ..." | handled: layout |
| `easier to change. The variable `kept` holds pairs` | "The variable kept holds pairs" (the backticks are not heard) | handled: layout |
| `+--------+-------+-----------+\n\| Site   \| Calls \| Mean score\|` | a notice such as "Table 2 is skipped.", or the rows read; never the border characters; today the whole box, borders and bars included, reaches the voice as one sentence | new |
| `\| Dune   \|    57 \|      0.64 \|` | part of the table above, not heard as bars and numbers | new |
| `- wind on the microphone,` | "wind on the microphone," as a list item, the dash not heard | handled: layout |
| `- a recorder placed too close to water.` | "a recorder placed too close to water." (the last dash item) | handled: layout |
| `• insects close to the microphone` | "insects close to the microphone" as a list item, the bullet not heard | handled: layout |
| `• rain on the recorder housing\n\n•\n\nThe bullet on the line above` | the lone bullet line says nothing and makes no empty sentence | handled: spoken |
| `The same holds for the dash below.\n\n-\n\nA plain-text table` | the lone dash line says nothing and makes no empty sentence | handled: spoken |
| `Site    Night  Day\nMarsh   120    292\nForest  88     202` | a table: a notice, or each row read on its own; today "Site Night Day Marsh 120 292 Forest 88 202" as one sentence | new |
| `calls is about 0.4 at the marsh and 0.44 in the forest` | "about 0.4 at the marsh and 0.44 in the forest" | handled: numbers |
| `threshold = 0.8 or site_list = [marsh, forest, dune]` | "threshold equals 0.8 or site_list equals marsh, forest, dune" (the list kept, not taken for a citation) | handled: citations |
| `starts a comment: # keep quiet calls.` | "a hash sign starts a comment: hash keep quiet calls." or the hash not heard | handled: spoken |
