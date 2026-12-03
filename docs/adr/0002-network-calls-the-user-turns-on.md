---
status: accepted
---

# A network call needs the user's switch; an AI chooser may decide readings the rules cannot

sci2audio made no network call but a download the user started and the update check the user turned on. The rules of the text steps cannot settle a reading that hangs on what a sentence means: a citation or a date in "(Sommer, 2019)" (#1247, #1284), a year or a count in "March 12, 2019 patients" (#1500), a unit or a variable in "2 𝑚 + 1" (#1087). About 20 of the 84 open textprep issues were of this kind on 3 Dec 2026, and each costs a ruling, a rule and its second-run cases. A language model can settle them: on a first measurement of 47 such sentences Claude Opus 5.5 chose right in 44, wrong in none and answered "unsure" in 3 that a person cannot settle either. So the hard rule "no network calls" becomes "no network call the user has not turned on", and an optional chooser lets a model pick among the readings a rule wrote. Proposed by Colin on 3 Dec 2026 and ruled by him the same day (#1645: "yes to all seven", "develop it now").

The measurement is small: its wanted answers were written from the issues and Colin's rulings, and zero wrong in 47 only rules out an error rate above roughly 6%.

## What was decided

- **The rule.** Every feature that makes a network call is off by default and has its own switch, which says what is sent and to whom. No telemetry, analytics or crash upload, as before. Nothing paid is needed to use sci2audio; a user may bring their own API key.
- **Doubts beside edits.** A text step that knows a reading hangs on meaning reports a doubt beside its edits and keeps the decision it makes today. A doubt names a span of the printed text, a question and two to four options, all written by the rule, and which option the rule takes by itself. No built-in step emits an `ask` edit, and `core` is unchanged; the addition is to the text-step interface (a step may report doubts, the step context carries choices), which plugins written against the present interface still meet.
- **The chooser.** With the switch on, the chooser answers a doubt with one of the rule's options, "none" or "unsure", and nothing else: the answer is bound by a JSON schema, so it cannot hold script text. A chosen option is applied by running the steps again with the choice; the rule itself writes the edits of that reading, each a marked edit with a reason under the rule's own step id (D-57), and the report names the spots a model decided and the model. There is no step of the chooser's own.
- **Everything else leaves the rule's choice.** "None", "unsure", a refusal, an answer that is cut off or is not the schema's, an error, a timeout, a missing key, a missing SDK, a limit that was not set and a limit that was reached all read what the rule reads today. The job always finishes. A refused request is split in two once; what is still refused is not sent again for this document, and no second model is tried.
- **Stored answers.** Every answer is stored with the document, keyed by the model, the sentences sent, the question and the options, and replayed: a second run reads the same and makes no request (D-577), and the Listen page and a finished audiobook rebuild the script from the stored answers alone. A failure and a spot the limit left out are never stored, so they are asked again.
- **Layers.** No stage makes the call. `textprep` reports doubts and takes choices through its context; the chooser, the decider interface and the Claude client live in `app`. The real client is handed in at the two entry points (the command line, the server launch) and is never a default, so no other code path can reach the network. The pipeline still never stops to ask the user.
- **What is sent, and to whom.** For each doubt: the sentence that holds the span with the span marked, one sentence either side from the same block, the language, the rule's question and its options. Never the whole document, the file name or anything about the user. A document's doubts go in a few requests, not one each. The one host is `api.anthropic.com`; base-URL, token and proxy variables of the environment play no part.
- **The key.** It is read from the environment variable `ANTHROPIC_API_KEY` and nowhere else: never a settings field, never written to a file, a report or a log.
- **The model.** Claude Opus 5.5 by default, the cheapest of four measured with no wrong choice; settable to another model the program has a price for (Claude Haiku 5.5 in this version). The model is part of an answer's key, so another model's answers are not replayed as its own.
- **Costs.** Anthropic bills the user's own key by use. Before generation starts, with no request made, a document shows its number of unsure spots, an estimated cost and a proposed spending limit; no request is sent before a limit is set. The limit counts everything the document has spent so far, and a request whose worst case would pass it is not sent: the spots left keep the rule's choice and the report says so. The proposed limit is the sum of every request's worst case, so accepting it cuts no request. A limit below the proposal warns what stays undecided and recommends Claude Haiku 5.5 with its estimate; the user may still go on. While the job runs, the job page and the command line show spots decided, tokens and cost so far after each reply. Dollars are tokens times a price table shipped with the program, shown as "about" with the table's date; no request fetches prices.
- **Off is as before.** With the switch off, which is the default, nobody reads a doubt, nothing is sent and every output is byte-identical. The command line runs the chooser only with an explicit option, whatever the settings file says.
- **Tests.** No network in tests and no key: the decider is a fake, the Claude client is tested against a mock transport, and golden files, the regression cases and the corpus comparison run with the chooser off.

## Considered options

- **Alternative readings on `Edit`, or an `ask` edit that carries them** (the issue's first draft and the triage notes): rejected. In each of the first three doubts one side has no edit today (a date is not removed, a year is not read as a count, an italic letter is no unit), so a carrier edit would add outcomes, and so change reports, with the chooser off; and one reading can take several edits, which one edit with alternatives cannot express.
- **A local model** (llama.cpp, Ollama): keeps everything offline, but adds gigabytes of weights under the licence gate and was not measured. The decider interface leaves room for it.
- **Claude drives sci2audio over MCP**: fits starting conversions and reading results, not a call from inside the pipeline. A separate idea.
- **The model writes or rewrites script text**: refused; it breaks D-57.
- **More rules**: the path so far; each ambiguity costs a ruling and second-run cases, and the next paper brings a new shape.

## Consequences

- "Entirely offline" stays true by default but is no longer absolute: `CLAUDE.md`, the README and the privacy page say so.
- The `anthropic` SDK becomes an optional dependency under the licence gate; the installers do not bundle it in this version.
- A listener with the chooser on may hear a reading a model chose; the report names each.
- A model's answer may differ from one run of the model to the next; the stored answers, not the model, are what make a document read the same twice.
- The cost figures rest on provisional constants until the owner's calibration run with a real key.
- Not built here: a checker that flags sentences the rules broke (a separate issue), doubts from plugins, a monthly spending total, a keychain entry for the key.
