# en-02 line-end hyphens: what to listen for

A hyphen at a line end only splits a word unless the word is a compound; a hard wrap is read as a space, and a blank or space-only line ends a paragraph (TP-02, D-149 to D-152).

| Printed | Expected reading | Status |
|---|---|---|
| `for polishing pads has been\nslow.` | "has been slow." (a hard wrap is read as a space) | handled: layout |
| `describe its develop-\nment in vague terms` | "describe its development in vague terms" | handled: line-end hyphens |
| `in pre-\nand post-test sessions` | "in pre- and post-test sessions" (a suspended hyphen keeps its space) | handled: line-end hyphens |
| `on the same scale through-\nout` | "on the same scale throughout" | handled: line-end hyphens |
| `it becomes non-differen-\ntiable` | "it becomes non-differentiable" (the text prints "differentiable" elsewhere) | handled: line-end hyphens |
| `the slope on the x-\naxis jumps` | "the slope on the x-axis jumps" | handled: line-end hyphens |
| `Lindqvist-\nBrandt preferred` | "Lindqvist-Brandt preferred" (a double name, capital after the break) | handled: line-end hyphens |
| `a state-of-the-\nart pad` | "a state-of-the-art pad" | handled: line-end hyphens |
| `A data-\ndriven estimate` | "A data-driven estimate" | handled: line-end hyphens |
| `	New pads need` | "New pads need", a paragraph of its own (it starts with a tab) | handled: layout |
| `a burn-\nin period of two days` | "a burn-in period of two days"; today "a burnin period" | open: #1336 |
| `the self-\nhood of a pad` | "the selfhood of a pad"; today "self-hood" (a [[miss]] in line-end-hyphens-en.toml) | new |
| `We\ncounted 1234 mi-\nce in the dust traps` | "We counted 1,234 mice in the dust traps" (the split word is joined before "mi" could be read as a unit) | handled: line-end hyphens, units |
| `rooms were sealed.\n   \nThe line above holds only spaces` | a paragraph break: the line holding only spaces ends the paragraph | handled: layout |
| `starts\nwith a tab. Readers of the raw file` | "starts with a tab." then a new sentence "Readers of the raw file"; today no sentence break, as "tab." is taken for the abbreviation of "Table" | new |
| `A co-\nauthor of the workshop survey` | "A co-author of the workshop survey" ("coauthor" sounds the same) | handled: line-end hyphens |
| `Montoya, re-\nviewed every record` | "Montoya, reviewed every record" | handled: line-end hyphens |
| `and the passed-\nthrough records` | "and the passed-through records"; today "passedthrough" (a [[miss]] in line-end-hyphens-en.toml) | new |
| `Signals from domain-\nadaptive filters` | "Signals from domain-adaptive filters"; today "domainadaptive" (a [[miss]] in line-end-hyphens-en.toml) | new |
| `tested for age­\ning as well` | "tested for ageing as well" (a soft hyphen U+00AD at the line end) | handled: characters |
| `sheet on age­\n[4]` | "sheet on age", the citation gone and the soft hyphen with its line break | handled: citations |
