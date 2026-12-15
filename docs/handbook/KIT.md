# Chapter kit for the sci2audio handbook

You write ONE chapter of a clickable documentation web page ("the handbook") that teaches the owner of
sci2audio how his own project works. The shell (navigation rail, styles, scripts) already exists. You
deliver only the chapter's inner HTML: a fragment, no `<html>`, `<head>`, `<body>`, `<style>` or `<script>`.

## Reader and voice

- The reader decided the product but did not write the code. He is smart and not a specialist. Teach.
- Address him as "you". Short sentences. Plain words. Explain every technical word the first time it
  appears (one clause is enough), then use the real name from the code so he can find it.
- Picture or example first, prose second. Every section opens with a diagram, a specimen, a table or a
  stepper, and only then explains. A paragraph has at most 4 sentences. No walls of text.
- Prefer a real example from the brief (quoted exactly) over a description of what something does.
- Facts come only from your brief (already fact-checked) or from the repository itself if you look
  something up. Never invent a number, a name, a path or an example. If unsure, leave it out.
- No emoji. No uppercase labels. No "simply", "just", "powerful", "robust", "seamless". No em-dash asides.
- Do not mention this kit, the brief, "agents", or how the handbook was made.

## Hard HTML rules

- Well-formed HTML: close every non-void element, double-quote every attribute, escape `<`, `>` and `&`
  in text and inside `<code>` (`&lt;` `&gt;` `&amp;`).
- No `style` attributes, no `<style>`, no `<script>`, no event attributes, no `<iframe>`, no external
  links or images. The only images allowed are the screenshots listed below.
- Use only the classes defined here. Anything else will render unstyled.
- `id` attributes: only on `<section class="sec">`, and each must start with your chapter id plus a
  hyphen (chapter `layout` -> `layout-order`). Use lowercase letters, digits and hyphens only.
- Headings: one `<h1>` in the chapter head, `<h2>` per section, `<h3>` inside sections, `<h4>` in cards
  and callouts.
- Links to other chapters: `<a href="#CHAPTER-ID">`. To a section: `<a href="#its-section-id">` (only your
  own sections, since you cannot know the others' ids). Chapter ids:
  `start` (overview), `product` (product and journey), `architecture` (layers, core, app),
  `extraction`, `layout`, `text-steps` (the text-step framework), `reading-rules` (how things are
  spoken), `voices` (voices and output files), `interface` (web interface and window), `tests`,
  `delivery` (CI, integration branch, release), `glossary`.

## Chapter skeleton (keep this order)

```html
<header class="ch-head">
  <h1>Layout</h1>
  <p class="lead">One or two sentences saying what this part does and why you should care.</p>
  <ul class="stats">
    <li><b>10</b><span>block kinds</span></li>
  </ul>
</header>

<section class="sec" id="layout-picture"><h2>In one picture</h2> ...the single most explanatory diagram... </section>
<section class="sec" id="layout-why"><h2>Why it exists</h2> ... </section>
<section class="sec" id="layout-how"><h2>How it works, step by step</h2> ...a stepper... </section>
<section class="sec" id="layout-ideas"><h2>Key ideas</h2> ...cards... </section>
... 3 to 7 topic sections of your own, each built around a visual or real examples ...
<section class="sec" id="layout-data"><h2>The data it handles</h2> ... </section>
<section class="sec" id="layout-files"><h2>The files</h2> ...files table... </section>
<section class="sec" id="layout-decisions"><h2>Decisions and their reasons</h2> ... </section>
<section class="sec" id="layout-traps"><h2>Easy to get wrong</h2> ... </section>
<section class="sec" id="layout-check"><h2>Check yourself</h2> ...6 to 8 questions... </section>
<section class="sec" id="layout-words"><h2>Words used here</h2> ...dl.terms... </section>
```

Use 3 to 5 stats, all real numbers. State no count that moves with nearly every PR (lines, files,
tests, strings) anywhere in a chapter: it is wrong within days. A count of what a reader looks up
(steps, categories, routes, capture kinds) is fine when `tests/unit/test_handbook.py` holds it to
the code (#2444). Aim for 3,000 to 4,500 words of visible text plus the visuals. Cover
everything important in the brief; depth goes into `details.more` blocks so the main line stays light.

## Components

### Callouts
```html
<aside class="callout plain"><h4>In plain words</h4><p>...</p></aside>
<aside class="callout example"><h4>Example</h4><p>...</p></aside>
<aside class="callout warn"><h4>Easy to get wrong</h4><p>...</p></aside>
<aside class="callout why"><h4>Why it is built this way</h4><p>... <span class="chip">D-57</span></p></aside>
```

### Flow (boxes joined by arrows; wraps on narrow screens)
```html
<ol class="flow">
  <li><b>Read the file</b><span>PDF, EPUB, Markdown or text becomes Content</span><code>extraction/pdf.py</code></li>
  <li class="now"><b>Find the layout</b><span>Blocks in reading order</span></li>
  <li class="ghost"><b>Plugins</b><span>Optional</span></li>
</ol>
```
`<ol class="flow down">` stacks the boxes vertically (good for more than 5 steps or long text).
`li.now` = the one this chapter is about (yellow). `li.ghost` = optional or skipped (dashed).
`<span>` and `<code>` inside an item are optional.

### Stepper (click through one step at a time; use for "how it works")
```html
<div class="stepper">
  <article data-step="Open the file">
    <p>What happens, in plain words.</p>
    <p class="where"><code>extract_pdf</code> in <code>extraction/pdf.py</code></p>
  </article>
  <article data-step="Split into pages"> ...any components... </article>
</div>
```
`data-step` is a short title (2 to 5 words). 5 to 12 steps. Any component may sit inside a step.

### Tabs
```html
<div class="tabs">
  <article data-tab="English"> ... </article>
  <article data-tab="German"> ... </article>
</div>
```

### Specimen: printed text and what is spoken (the handbook's signature; use many)
```html
<figure class="spec">
  <div class="printed"><p>Participants slept 7.5 <mark>h</mark> on average <del>(Smith et al., 2020)</del>.</p></div>
  <div class="spoken"><p>Participants slept 7.5 <ins>hours</ins> on average.</p></div>
  <figcaption>From <code>README.md</code>. The citation is left out; the unit is spoken in full.</figcaption>
</figure>
```
In `.printed`: `<del>` marks text that is not read, `<mark>` marks text that is read differently.
In `.spoken`: `<ins>` marks the words spoken in its place. The labels "Printed" and "Spoken" are added
by the styles. Text quoted from a paper is always inside `.printed`, `.spoken` or `<q class="paper">`.

### Pairs table (many short before/after examples)
```html
<div class="scroll"><table class="grid pairs">
  <thead><tr><th>Printed</th><th>Spoken</th><th>Rule</th></tr></thead>
  <tbody>
    <tr><td class="p">3.5 mg/kg</td><td class="p">3.5 milligrams per kilogram</td><td>Units</td></tr>
  </tbody>
</table></div>
```

### Live specimen (switches that turn kinds of change on and off; at most 2 per chapter)
```html
<figure class="live">
  <p class="src">Participants slept 7.5 <span data-cat="Numbers and units" data-say="hours">h</span> on average<span data-cat="Citations" data-say=""> (Smith et al., 2020)</span>.</p>
  <figcaption>Switch a kind of change off to hear the printed text instead.</figcaption>
</figure>
```
Each `<span data-cat data-say>` is one edit: `data-cat` is the switch it belongs to, `data-say` what is
spoken instead (empty = left out). The shell draws the switches, the printed view and the spoken view.

### Cards (a grid of short, equal items: concepts, kinds, parts)
```html
<div class="cards">
  <article class="card"><h4>Block</h4><p>One piece of the page: a paragraph, a heading, a table.</p><p class="where"><code>core/document.py</code></p></article>
</div>
```
`<div class="cards two">` forces two wide columns. Do not nest cards.

### Tables
```html
<div class="scroll"><table class="grid">
  <thead><tr><th>Kind</th><th class="num">Count</th><th>Meaning</th></tr></thead>
  <tbody><tr><td><code>remove</code></td><td class="num">12</td><td>...</td></tr></tbody>
</table></div>
```
Always wrap a table in `<div class="scroll">`. Numeric cells get `class="num"`.

### Files table (the module map)
```html
<div class="scroll"><table class="grid files">
  <thead><tr><th>File</th><th>What it does</th></tr></thead>
  <tbody><tr><td><code>layout/order.py</code></td><td>Reading order across columns.</td></tr></tbody>
</table></div>
```
List every file of your area, grouped with `<tr class="group"><th colspan="2">Group name</th></tr>` rows
when there are more than 10. No line counts: they move with every PR (#2444). An older chapter's
`<td class="num" data-bar="705">705</td>` column still draws a bar for each.

### Bars (compare sizes)
```html
<ul class="bars" data-unit="routes">
  <li data-v="9"><span>Documents</span></li>
  <li data-v="3"><span>Voices</span></li>
</ul>
```
The shell prints the number and draws the bar. `data-unit` on the `<ul>` names the unit. The same
rule as for stats holds: no sizes that move with every PR.

### Layers (a stack; top depends on bottom)
```html
<div class="layers">
  <div class="layer"><b>cli</b><span>The command line</span></div>
  <div class="layer group">
    <div class="cell"><b>extraction</b></div><div class="cell now"><b>layout</b></div><div class="cell"><b>textprep</b></div>
  </div>
  <div class="layer base"><b>core</b><span>Shared data objects</span></div>
</div>
```

### Timeline
```html
<ol class="timeline">
  <li><time>14 Nov 2026</time><b>1.0.0</b><p>First release, for English texts.</p></li>
</ol>
```

### Folder tree
```html
<pre class="tree">working folder/
├── chunks/          spoken pieces, kept for a quick resume
└── chapters.json    which chapters are made
</pre>
```

### Code and data shapes
```html
<pre class="code"><code>{"format": "sci2audio-readalong", "version": 1}</code></pre>
```
Short and real. Explain each field next to it, in a table or a `<dl class="terms">`.

### Chips
`<span class="chip">D-57</span>` for a decision, `<span class="chip">#723</span>` for an issue,
`<span class="chip ok">on by default</span>`, `<span class="chip warn">warns</span>`,
`<span class="chip bad">stops the job</span>`. `<kbd>N</kbd>` for a key.

### Decisions list
```html
<dl class="decisions">
  <dt><span class="chip">D-581</span> PDFs are read in a separate process</dt>
  <dd>A broken PDF can then crash or hang only the reader, never the app.</dd>
</dl>
```

### Terms (also collected into the handbook's glossary; define 8 to 16 per chapter)
```html
<dl class="terms">
  <dt>Block</dt><dd>One piece of a page in reading order: a paragraph, a heading, a table.</dd>
</dl>
```

### Check yourself
```html
<details class="check"><summary>Why does an edit carry a reason?</summary><p>So the report can say why ...</p></details>
```
Questions test understanding ("what happens if ...", "why ..."), not recall of numbers.

### Go deeper (detail that would slow the main line)
```html
<details class="more"><summary>The exact thresholds</summary> ...any components... </details>
```

### Two columns
`<div class="cols"> <div>...</div> <div>...</div> </div>` (stacks on narrow screens).

### Screenshots (interface chapter and product chapter only)
```html
<figure class="screen"><img src="screens/library.jpg" alt="The library with three papers" loading="lazy" width="1100" height="688"><figcaption>The library. From the design prototype of 20 Nov 2026.</figcaption></figure>
```
Available files (all 1100 x 688, all from the design prototype, not the shipped interface; say so in each
caption): `library.jpg`, `library-firstrun-de.jpg`, `prepare.jpg`, `making.jpg`, `failed.jpg`,
`listen-1280.jpg`, `listen-dark.jpg`, `focus.jpg`, `captures.jpg`, `captures-anki-offline-dark.jpg`,
`voices.jpg`, `settings.jpg`, `desktop.jpg`.

### Drawn diagrams (inline SVG, when boxes-and-arrows components cannot show it: a page with two columns
and its reading order, a timeline of audio chunks, a branch graph, a state machine)
```html
<figure class="diagram">
  <svg viewBox="0 0 800 320" role="img" aria-label="A two-column page; arrows show the reading order">
    <rect class="box" x="20" y="20" width="200" height="60" rx="4"/>
    <rect class="box soft" x="20" y="100" width="200" height="60" rx="4"/>
    <rect class="box hl" x="260" y="20" width="200" height="60" rx="4"/>
    <rect class="box dash" x="260" y="100" width="200" height="60" rx="4"/>
    <text class="t b" x="120" y="55" text-anchor="middle">Heading</text>
    <text class="t s" x="120" y="135" text-anchor="middle">a small grey note</text>
    <text class="t r" x="360" y="55" text-anchor="middle">Text from the paper</text>
    <path class="line arrow" d="M220 50 H260"/>
    <path class="line dash" d="M120 80 V100"/>
  </svg>
  <figcaption>What the picture shows, in one sentence.</figcaption>
</figure>
```
SVG rules: always a `viewBox` 800 wide (height as needed), no `width`/`height` attributes on `<svg>`, no
`style`, no `fill`/`stroke`/`font-*` attributes: use only these classes.
- Shapes: `box` (paper fill, ink outline), add `soft` (grey fill), `hl` (yellow: the thing in focus),
  `tint` (pale blue: a group), `dash` (dashed: optional or absent), `bad` (red wash), `ok` (outline only).
  Capture colours, only when the picture is about captures: `note`, `quote`, `card`, `mark`.
- Lines: `line` (ink, no fill), add `arrow` for an arrowhead at the end, `dash` for dashed, `thin`.
- Text: `t` (interface text, 14px), add `b` bold, `s` small and grey, `r` serif for text from a paper,
  `m` monospace. Position with `x`, `y`, `text-anchor`. Keep every label inside the viewBox and at least
  8px away from lines and box edges. A label must fit its box: about 7px per character at 14px.
- Keep it legible at 400px wide: no more than about 12 boxes, no text smaller than class `s`.
