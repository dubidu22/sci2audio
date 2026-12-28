# sci2audio

**Turn scientific papers and books into faithful audiobooks, offline, with free local voices.**

sci2audio reads a PDF, EPUB, Markdown or plain-text file in English or German, prepares its text for listening with rules you can check and switch off, speaks it with a local voice, and writes an M4B audiobook with chapters, one MP3 per chapter, and a read-along view that highlights the original text as it is read and shows the figures and footnotes beside it. Everything runs on your own computer, unless you turn on the optional AI chooser described under Privacy.

## What it does

- **Reads** PDF, EPUB, Markdown and plain text. It finds the reading order of one- and two-column pages, leaves out running heads, page numbers and sidebars, and finds headings, footnotes, captions, tables, figures and formulas. A scanned PDF needs a text layer: sci2audio has no text recognition yet.
- **Prepares the text** with transparent rules: it joins words hyphenated at a line end, leaves out citations, URLs and DOIs, reads units, statistics, numbers and abbreviations as words where the voice would get them wrong, and replaces formulas, tables and figures, and code blocks with a short spoken notice in the text's language (English or German); for each of the three you can also choose to skip it silently or to have it read as printed. A term the paper defines, such as “Multi-Layer Perceptron (MLP)”, is said in full the first time in each chapter. Footnotes are read where their mark stands, after a short footnote hint (“Footnote 1.”) that you can word yourself in Settings. Every change is listed in a report with its reason, and each kind of change can be switched off.
- **Speaks** it with a local voice, at the speed you choose: 28 English Kokoro voices and the German voice Thorsten, with abbreviations it spells out (such as NLP) read at their own, slower pace if you like. On a Mac with an Apple chip and macOS 15 you can add two more German voices, Qwen F1 and Qwen M2 ([docs/qwen-local.md](docs/qwen-local.md)). An interrupted run picks up where it stopped.
- **Writes** one MP3 per chapter as soon as it is spoken, a read-along file and the whole book as one M4B (or MP3) with chapter marks and the cover; on request also SRT and WebVTT subtitles. In the interface, an M4B download can also include chapter marks for figures and tables with printed numbers (`<book> (figures).m4b`); the command line has no option for figure marks. The command line writes the whole book at once, the interface when you download it. Chapters you left out can be made later. The audio is labelled as AI-generated in its metadata.
- **Plays** it in a read-along view that shows the text as printed and highlights the sentence being read, from the first chapter on while the rest is still being made. Click any sentence to play from there. A figures pane beside the text shows each figure, table, formula and code block as the voice reaches it and brings it back to the top when the text refers to it, and a footnote strip below the text shows the note of the sentence being read. With Skip footnotes on (key S, off by default) the voice says only the footnote hint and goes on; an exported MP3 or M4B reads the notes in full. G and B, or the View button, show and hide the two areas.
- **Keeps what you hear:** N, Q, C and M keep a note, a quote, a card or a mark at the sentence being read. The Captures page gathers them from every document, goes through your cards with you, and saves them as a Markdown file, a CSV table or an Anki file.
- **Makes older audiobooks again:** “Regenerate…” makes an audiobook of an older version anew with the same voice, speed and chapters, and keeps your captures and your place in it.

## Principles

- **Your files stay on your computer.** No account, no upload, no telemetry. The network is used for the download of the voices, which you start yourself, and for two things that are off until you turn them on: the update check and the AI chooser, which sends single sentences to Anthropic with your own API key.
- **Faithful, not rewritten.** Every change to the text is a marked, explainable rule; nothing is summarised.
- **Free and open source** under the GNU GPL v3 or later.
- **Accessible:** the interface works with the keyboard alone and with screen readers, in English and German.

## What the rules do

A paragraph written for this README, as printed:

> Participants slept 7.5 h on average (Smith et al., 2020), and reaction times fell by 12 ms per hour of sleep (t(34) = 2.81, p < .01; 95% CI [4.1, 19.9]). Naps, e.g. after lunch, were not counted [3]. The data are available at https://example.org/sleep-data.

What sci2audio reads aloud (`sci2audio script`):

> Participants slept 7.5 hours on average, and reaction times fell by 12 milliseconds per hour of sleep (t of 34 equals 2.81, p less than .01; 95% confidence interval 4.1 to 19.9). Naps, for example after lunch, were not counted. The data are available.

The report next to the script lists all 13 changes, each with the text as printed, what is read instead and why. Three of its lines, without the page, chapter and step:

```text
“(Smith et al., 2020)” → left out. Reason: citation "(Smith et al., 2020)" is not read (TP-03).
“at https://example.org/sleep-data” → left out. Reason: URL "https://example.org/sleep-data" is not read; "at" before it goes too, so the sentence still reads (TP-07).
“ms” → read as “milliseconds”. Reason: "ms" read as "milliseconds".
```

Numbers such as "7.5" and ".01" stay as printed: the voice reads them well.

## Installing

sci2audio runs on Macs with Apple chips (macOS 14 or newer), Windows and Linux. Intel Macs are not supported, because PyTorch no longer publishes builds for them.

### The installers (the easy way)

Download the file for your system from the [latest release](https://github.com/dubidu22/sci2audio/releases/latest): a `.dmg` for macOS, a `setup.exe` for Windows, an AppImage, a `.deb` or an `.rpm` for Linux. Python, sci2audio and ffmpeg are inside. The installers are not signed with a paid certificate, so macOS and Windows warn the first time; [docs/installing.md](docs/installing.md) shows how to get past that once, where your files go, and how to check a download.

The first time it asks to download the voices (the Kokoro model, its English voices and a spaCy English model, about 355 MB; the German voice Thorsten by Thorsten-Voice, about 330 MB). It shows every file with its size and licence first and downloads only after you agree. The two Qwen voices for Macs are a separate download of about 4.4 GB (allow 6 GB of free space), which only their own button on the Voices page starts. After that, sci2audio works without a network.

Tried it? [Tell us how it went](https://github.com/dubidu22/sci2audio/issues/new?template=tester-report.yml).

### With uv (for the command line)

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) (0.13.8 or newer), a tool that installs Python programs together with the Python they need.
2. Install sci2audio:

   ```bash
   uv tool install sci2audio                      # macOS (Apple chips) and Windows
   uv tool install sci2audio --torch-backend cpu  # Linux: 1.3 GB instead of 5.6 GB
   ```

   On Linux the plain command also works; it installs the PyTorch build with NVIDIA GPU libraries.

   With pipx instead of uv, use Python 3.12.16 or newer in the 3.12 series (`pipx install --python python3.12 sci2audio`): the Kokoro packages do not yet declare support for newer Python versions, and older 3.12 releases read some broken HTML and Markdown differently.

3. Start it:

   ```bash
   sci2audio ui
   ```

   This opens the interface in your browser; it stays on this computer. The first time, it asks to download the voices (the Kokoro model, its English voices and a spaCy English model, about 355 MB; the German voice Thorsten by Thorsten-Voice, about 330 MB). It shows every file with its size and licence first and downloads only after you agree; `sci2audio voices download --language en` or `--language de` fetches one language only. A text is read by a voice of its own language: German texts by Thorsten (or a Qwen voice you added), English texts by the chosen English voice. After that, sci2audio works without a network.

With uv, ffmpeg, which writes the MP3 and M4B files, comes with sci2audio (through the `imageio-ffmpeg` package); the installers bring an audio-only ffmpeg of their own. If that build is missing for your system, sci2audio uses an `ffmpeg` on your PATH.

To update: `uv tool upgrade sci2audio`. To remove: `uv tool uninstall sci2audio`, then delete the folders listed on the privacy page.

## Command line

```bash
sci2audio voices download            # once: shows the files, sizes and licences, then asks
sci2audio script paper.pdf           # the listening script and a report of every change
sci2audio convert paper.pdf          # the audiobook: M4B with chapters, MP3s, read-along file
sci2audio listen paper.pdf           # play it in the browser with the text, sentence by sentence
```

`script` needs no voice and lists the chapters; choose them with `--chapters 1,3-5` (counted from 1, read in the order given, so `3,1` reads chapter 3 first; or `all`; by default every chapter but the reference list and an EPUB's publisher's pages). Switch a kind of text handling off with `--off citations` (read as printed) or on with `--on footnote-texts` (leave the notes out); formulas, tables and figures, and code blocks can also be left out with no spoken notice: `--skip-silently tables-and-figures` (the report still lists them); `sci2audio script --help` lists the categories. A term the text defines (“Multi-Layer Perceptron (MLP)”) is said in full the first time it is heard in each chapter and as printed after that: `--acronym-full-uses 1` to `5` and `--acronym-scope chapter|audiobook` change that. `convert` takes the same options and `--voice`, `--speed`, `--letter-pace normal|slower|slowest` (how fast spelled-out abbreviations such as NLP are read), `--format both|m4b|mp3` and `--with-script`.

Files go next to the input file, or into the folder given with `-o`; existing files are replaced only with `--overwrite` (once the new audiobook is whole, files of the old one that its chapters no longer use are deleted, unless you changed them). Run `convert` again with other `--chapters` to add chapters to the audiobook: the chapters made before are kept, and `--keep-settings` makes the new ones with the settings the others were made with. If `convert` is stopped (Ctrl-C, a crash, a closed laptop), run the same command again: the sentences already spoken are kept in a speech cache in sci2audio's data folder, and `sci2audio clean paper.pdf` removes it. `listen` takes the same `-o` and `--work-folder` as `convert` and only plays what `convert` made there: of a `convert` that was stopped, or is still running, the chapters made so far. The command line takes its defaults from the settings saved by the interface and never changes them; `--ignore-settings` uses the built-in defaults.

**My abbreviations** in Prepare opens the settings folder. **Open folder** creates an empty `abbreviations.toml` if needed. Edit the UTF-8 file in a text editor. Keep `version = 1` at the top. Add one `[[entry]]` per term with each field on its own line. Use `language = "en"` or `language = "de"`, then `short` and `meaning` with your own quoted text. The short form needs two to ten letters including two capitals. Optional `say = "letters"` spells it out, `"word"` reads it as a word and `"voice"` leaves it to the voice.

Choose **Reload and analyse** after saving. A definition in the paper takes priority. Conflicting definitions keep their uses short. Existing audiobooks keep the meanings they were made with. The CLI uses the same file unless you pass `--ignore-settings`. Only matched entries are recorded with an audiobook. No meanings come with the app.

**Edit this document’s glossary** in Listen opens the document controls in Prepare. Choose a language and type the exact short form. Set a meaning, how often to say it in full, or how to pronounce it. Blank fields inherit the paper or list settings. Save, then reload and analyse to review. Reset removes the document entry. These choices live in `glossary-overrides.json` in the working folder and apply to that document alone. A local meaning wins even if the paper gives conflicting definitions. Written definitions and grammar safeguards still apply. Make the audiobook again to hear the changes.

The AI chooser (see Privacy) runs only for a command given `--ai`, whatever the saved settings say. `sci2audio script paper.pdf --ai` counts the spots the rules are unsure of and prints what asking would cost with each model and the limit it would propose; it sends nothing. `sci2audio convert paper.pdf --ai` asks before the voice starts, within a spending limit for the document: the proposed one, which lets every request through, or your own with `--ai-limit DOLLARS`; `--ai-model ID` chooses the model. It prints the estimate and the limit first, the tokens and the cost so far while it asks, and the total at the end. Without a key (in `ANTHROPIC_API_KEY`, or stored in Settings, which the command line reads from the system keychain only under `--ai`) or without the `ai` extra, when the limit is reached or when the service fails, it says so, the rules decide the remaining spots, and the exit code stays 0. Answers are stored with the document, so a second run asks only about what is new.

Exit codes, for scripts:

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | failed for another reason (a write, the disk, ffmpeg, the voice, the download, or "no" to the download) |
| 2 | a bad option or value |
| 3 | the file does not exist or is not a file |
| 4 | a file type sci2audio can't read |
| 5 | the file is damaged, protected or can't be opened, or its text can't be read |
| 6 | the voice files are not installed (`sci2audio voices download`) |
| 7 | output files exist (add `--overwrite`), or the audiobook's chapters were made with other settings (add `--keep-settings` or `--overwrite`) |
| 8 | another sci2audio job is working on this file |
| 130 | stopped with Ctrl-C |

## Privacy

sci2audio is a program on your computer, not an online service. Nobody receives your data, neither its makers nor anyone else.

- Unless you turn something on, it sends nothing anywhere: no telemetry, no usage statistics, no crash reports, no account.
- It uses the network only for the voice downloads you start, after showing every file, its size and licence, for the AI chooser if you turn it on (see below), and for the update check if you turn it on in Settings: then once a day one request to GitHub for the newest version's number, with nothing sent but the request itself. It is off by default and never downloads or installs anything.
- The AI chooser is off by default. Where a rule cannot tell from the letters which reading is meant (a citation or a date, a year or a count, a unit or a variable), it lets a Claude model choose among the readings the rule offers; it never writes text. It needs the optional `ai` extra (`pip install "sci2audio[ai]"`; the installers include it), an API key of your own Anthropic account, and a spending limit you set for the document; without any of these nothing is sent and the rules decide as before. For each such spot it sends the sentence that holds it, one sentence either side, the text's language, the rule's question and its options to `api.anthropic.com`, and nothing else of the document. Anthropic bills your account by use. The answers are kept with the document, so a second run asks nothing, and the report names every spot a model decided. You store the key in Settings once the chooser is on: sci2audio keeps it in the system keychain (the macOS Keychain, the Windows Credential Manager or a Secret Service on Linux), never in a file of its own, and looks there only while the chooser is on. A key in the environment variable `ANTHROPIC_API_KEY` comes first (`docs/installing.md` says how to set it on each system). In the interface you turn the chooser on in Settings; the Prepare page then shows how many such spots the text has and what asking would cost, and proposes the spending limit, before anything is sent.
- The interface's server listens only on 127.0.0.1, with a key that is new for each start, and refuses requests from other web pages. The pages load nothing from the internet.
- Text-step plugins you install are other people's code: they run inside sci2audio without a sandbox and, like any Python package, could use the network or read files. The report and the document page name every plugin a job ran with; `--no-plugins` runs a command-line job without loading them, and uninstalling a plugin's package and restarting sci2audio switches it off in the interface.
- Your files, their analysis, the speech cache, the settings and the voice stay in folders on your computer. The interface's privacy page (`/privacy`) names them and says how to remove them.

## Development

You need a recent [uv](https://docs.astral.sh/uv/) (0.13.8 or newer; older ones do not know Python 3.12.16). `.python-version` pins Python 3.12.16, which uv downloads on the first `uv sync`; CI and the release workflow use the same uv-managed Python, never a runner's own (D-378).

```bash
uv sync                       # install the project and development tools
uv run pytest -m "not slow and not benchmark and not browser"   # fast tests
uv run pytest -m browser       # the interface in a browser (after `uv run playwright install chromium`)
uv run ruff check             # lint
uv run lint-imports           # layer rules
uv run pre-commit install     # run checks before every commit
```

**On macOS, keep the clone outside folders iCloud syncs** (Desktop and Documents, when "Desktop & Documents" is on in iCloud Drive). The sync can set the macOS hidden flag on the `.pth` files in `.venv`, and Python 3.12 skips hidden `.pth` files. Then `uv run sci2audio` fails with `No module named 'sci2audio'` some time after a `uv sync` that worked (#255). `chflags -R nohidden .venv` fixes it at once. Stray copies named "… 2" come from the same sync. Installing from PyPI or with an installer is not affected: those files live outside your folders.

See [CONTRIBUTING.md](CONTRIBUTING.md) for how work is planned and reviewed.

## Licence

GPL-3.0-or-later, see [LICENSE](LICENSE). Third-party components and their licences are listed in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). Audio made with sci2audio is labelled as AI-generated in its metadata, and the player names the synthetic voice.

Only convert texts you are allowed to use. sci2audio does not remove copy protection.

## Problems and ideas

Please open an [issue](https://github.com/dubidu22/sci2audio/issues). For a text that is read wrongly, include the sentence as printed, what sci2audio read, and, if you can, the report line for it. The changes in each release are in [CHANGELOG.md](CHANGELOG.md).
