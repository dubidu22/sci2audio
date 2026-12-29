# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- In Prepare, open My abbreviations to keep a local list of your own meanings. The voice uses them where the paper gives no definition. You can change a meaning, pronunciation or frequency for just one document. Listen remembers the terms used to make each audiobook (#347).

### Changed

- The Library explains how to check a first document without a voice and puts “Continue listening” beside your saved time. Prepare groups changes by what you’ll hear and shows an example of each (#2607, #2608, #2609).
- When a voice fails to load, you can check its files or choose another voice. While the audiobook is being made, sentence counts are available on demand. When it’s ready, you can save a single M4B or MP3 directly from the completion screen (#2605, #2606, #2615).
- Listen keeps capture labels visible on smaller screens, explains the empty Figures pane, distinguishes playing from enlarging a figure and avoids repeating the book title. Settings puts listening preferences before advanced narration options (#2610, #2611, #2612, #2613, #2614).

### Fixed

- German comparisons after a link and derivation arrows before several signs now read consistently when citations disappear (#2262, #2280).
- A unit before a raised charge now reads in full on the first pass, as in “1 cm²⁺” (#2839).

- A raised digit before x keeps its power and sign together. A hidden soft hyphen before X no longer leaves an accent after “times” or “mal” (#2833, #2287).

- Comparisons beside removed citations and links now read consistently. In English, a negative number after an arrow keeps its spoken “minus” when a citation drops out (#2255, #2265, #2266, #2272, #2290).
- In WebKit, pausing just after a jump to a saved position now holds until you resume. Pressing Space again plays from that position (#2679).
- Operators, the signs of sets and logic, primes and check marks are read as words ("÷", "·", "∈", "∀", "x′"); the voices used to skip them (#2698, #2701, #2703).
- Hats, bars, tildes and dots over symbols are read ("x̄" as "x bar", "θ̂" as "theta hat"), and so is "ℏ" (#2709, #2726).
- The English voice no longer skips some negative numbers ("-3") and signs between symbols (#2705). The minus of "CD8- cells" and "Cl⁻" and the equals sign after "Ca²⁺" are said (#2724, #2735).
- Names such as "Nguyễn" and the letters "ϵ" and "ϕ" are spoken, no longer spelled out as code numbers (#2707).
- Amounts are read with their currency: "US$5m" as "5 million US dollars", "¥500" as "500 yen", German "$5" as "5 Dollar" (#2710).
- "9:00–17:00" is no longer read as a ratio, "50/60 Hz" and "5/10 patients" no longer as fractions; "5/7 days" is "5 out of 7 days" (#2694, #2725, #2764).
- Doses, concentrations and yields are read as rates ("10 mg/patient", "4 t/ha"), "10,000 g" as "times g", "1/2 mm" as "half a millimetre", and "2 N HCl", "3 T scanner" and "10 kDa" with the right unit.
- A letter that starts a name after a number is no longer read as a unit ("2 K-means runs") (#2732).
- Heights, coordinates, bit rates, "5′→3′", program versions, "§§", "Henry VIII", "Fig. 3A–C" and "L4–L5" are read in words, and "his/her" is "his or her" (#2728, #2761, #2764).
- German: about 45 more short forms, addresses ("Hauptstr. 5", "Frankfurt/Main"), quarters, time ranges and ordinals ("im 19. und 20. Jahrhundert") are read in full, and "KI" is no longer "Konfidenzintervall" in texts about artificial intelligence.
- A word split at the end of a line that opens with a drop capital is read as one word (#2650).
- A text-step plugin that is refused can no longer run code on the job's own thread (#2431).
- A unit compound split across lines keeps its hyphen. For example, “10 km-” followed by “long” now reads “10 kilometre-long”. Split words such as “minutes” still join (#2164).
- A date next to an arrow printed in pieces now reads in the document’s regional order on the first pass. For example, “⇐=03/02/2019” gives “3 February 2019” in British English (#2119).

## [1.6.1] - 2026-12-29

A fix for installations with uv or pipx: since 17 December 2026 a new one had no English voice. The Mac app, the Windows installer and the Linux files were never affected. One reading error is fixed too, on every system. Nothing else changed. Feedback is very welcome: [open a tester report](https://github.com/dubidu22/sci2audio/issues/new?template=tester-report.yml).

### Download

| Your computer | File | Size |
|---|---|---|
| Mac with an Apple chip, macOS 14 (Sonoma) or newer | `sci2audio-1.6.1-macos-arm64.dmg` | about 400 MB |
| Windows 10 (1809 or newer) or 11, 64-bit | `sci2audio-1.6.1-windows-x64-setup.exe` | about 290 MB |
| Linux x86_64 (Ubuntu 22.04, Debian 12, Fedora 36 or newer) | `sci2audio-1.6.1-linux-x86_64.AppImage` | about 450 MB |
| Ubuntu 22.04, Debian 12 or newer, as a package | `sci2audio_1.6.1_amd64.deb` | about 490 MB |
| Fedora 39 or newer, as a package | `sci2audio-1.6.1-1.x86_64.rpm` | about 500 MB |

Intel Macs are not supported: PyTorch has no builds for them. `SHA256SUMS.txt` lists every file's checksum; `gh attestation verify <file> --repo dubidu22/sci2audio` checks that this repository's release workflow built it. With uv instead: `uv tool install sci2audio` (see the README).

### Updating

- **uv:** `uv tool upgrade sci2audio`. **pipx:** `pipx upgrade sci2audio`. Either one also puts the right PyTorch version in place, and the English voices load again.
- **The installers:** quit sci2audio, then install the new file over the old one. On a Mac, drag the new sci2audio onto Applications and choose Replace.
- Your voices, library, captures, settings and audiobooks stay. As after every update, the audiobooks you have play as before, but the Listen page no longer marks the changes in their text and offers "Regenerate…" for them. Only an audiobook whose abbreviations were not read out needs that (see Fixed).

### First start

The installers are not signed with a paid certificate, so the first start warns once:

- **macOS:** open the app, click Done, then **System Settings → Privacy & Security → Open Anyway** (or run `xattr -dr com.apple.quarantine /Applications/sci2audio.app`).
- **Windows:** "Windows protected your PC" → **More info → Run anyway**. The installer needs no administrator rights.
- **Linux:** `chmod +x` the AppImage and run it, or install the package (`sudo apt install ./<file>.deb`, `sudo dnf install ./<file>.rpm`); it opens in your browser, with **Quit sci2audio** in the menu.

### Fixed

- A new installation with uv or pipx gets a PyTorch version the English voices load with. Since 17 December 2026 it got version 2.16, and every new English audiobook stopped with "the voice could not be loaded". German voices were not affected (#3004).
- An "i" of another alphabet in a short form ("ı.e.", as some PDFs give it) no longer leaves every abbreviation of the document unread (#2932).

## [1.6.0] - 2026-12-26

See the figures while you listen. The Listen page now opens with a figures pane beside the text, where each figure, table, formula and code block appears as the voice reaches it, and a footnote strip below, which shows the note being read; "Skip footnotes" passes over the notes' texts. An audiobook an older version made can be made again with one button, and its captures and your place in it are kept. Terms a paper defines are said in full, about 280 fixes make numbers, units, citations and signs read as a person would read them, and Macs with an Apple chip can add two more German voices. Also new: cards for review and for Anki, "Open with" from the file manager, a `.deb` and an `.rpm` for Linux, and an optional AI chooser, off until you turn it on. Feedback is very welcome: [open a tester report](https://github.com/dubidu22/sci2audio/issues/new?template=tester-report.yml).

### Download

| Your computer | File | Size |
|---|---|---|
| Mac with an Apple chip, macOS 14 (Sonoma) or newer | `sci2audio-1.6.0-macos-arm64.dmg` | about 400 MB |
| Windows 10 (1809 or newer) or 11, 64-bit | `sci2audio-1.6.0-windows-x64-setup.exe` | about 290 MB |
| Linux x86_64 (Ubuntu 22.04, Debian 12, Fedora 36 or newer) | `sci2audio-1.6.0-linux-x86_64.AppImage` | about 450 MB |
| Ubuntu 22.04, Debian 12 or newer, as a package | `sci2audio_1.6.0_amd64.deb` | about 490 MB |
| Fedora 39 or newer, as a package | `sci2audio-1.6.0-1.x86_64.rpm` | about 500 MB |

Intel Macs are not supported: PyTorch has no builds for them. `SHA256SUMS.txt` lists every file's checksum; `gh attestation verify <file> --repo dubidu22/sci2audio` checks that this repository's release workflow built it. With uv instead: `uv tool install sci2audio` (see the README).

### First start

The installers are not signed with a paid certificate, so the first start warns once:

- **macOS:** open the app, click Done, then **System Settings → Privacy & Security → Open Anyway** (or run `xattr -dr com.apple.quarantine /Applications/sci2audio.app`). To replace an older version, quit it, drag the new sci2audio onto Applications and choose Replace.
- **Windows:** "Windows protected your PC" → **More info → Run anyway**. The installer needs no administrator rights.
- **Linux:** `chmod +x` the AppImage and run it, or install the package (`sudo apt install ./<file>.deb`, `sudo dnf install ./<file>.rpm`); it opens in your browser, with **Quit sci2audio** in the menu.

The first audiobook asks to download the voices: English (Kokoro and a spaCy model, about 355 MB) and German (Thorsten, about 330 MB), from huggingface.co and github.com, each file shown with its size and licence first. If you used 1.5.0, they are there already. The two Qwen voices are a download of their own (about 4.4 GB) that nothing starts but its button. Apart from the update check and the AI chooser, which are off until you turn them on, these downloads are the only time sci2audio uses the internet.

Audiobooks go to `Documents/sci2audio`; the voice files, library, captures and settings stay in your user folders. Uninstalling keeps all of them; [docs/installing.md](docs/installing.md) lists where they are, step by step for each system.

### Coming from 1.5.0

Your voices, library, captures, settings and audiobooks stay, and no command, option or exit code was removed. What is different:

- **The Listen page looks different.** Figures, tables, formulas and code blocks stand in the pane beside the text, not in the text, and the side panel (Changes, Chapters, Captures) stays closed until you press P. Minimise the pane, and they are back in the text (#2300, #2302).
- **New audiobooks sound different.** The new reading rules and the full terms ("Acronyms" on the Prepare page, on by default) apply to what is made from now on. An audiobook you have plays as before. Chapters you add to one are read by the new rules, the earlier chapters are not: "Regenerate…" makes them all alike.
- **Making an audiobook again deletes the files the new one replaces**, once the new one is complete: only files sci2audio wrote itself and you have not changed. 1.5.0 left them in the folder (#2407, #2451).
- **Zotero is no longer offered** where captures are saved as files. Markdown and the CSV table are (#1050).
- **Once you have written a card**, 1.5.0 can't read that document's captures any more, should you go back to it (#1690).
- **Starting sci2audio twice** (the app or `sci2audio ui`) shows the running one instead of a second server (#641).
- **A settings file edited by hand** whose `output_folder` is not a full path gets the default folder and a warning (#1620).
- **Text-step plugins** need no change: the contract is still version 1. Two things are new: a plugin whose finalizers keep making reference cycles is reported as failed, and an edit that touches a note's footnote hint is dropped (`docs/plugins.md`, #961, #2332).

### Known limits

- Linux opens in the browser, not a window of its own.
- The Qwen voices need a Mac with an Apple chip and macOS 15, and read German only. Cancelling their download starts it over the next time, and there is no button to remove them ([docs/qwen-local.md](docs/qwen-local.md) says how).
- "Skip footnotes" works in sci2audio's own player. The MP3 and M4B files read every note; to leave them out there, turn on "Footnote texts" on the Prepare page.
- "Regenerate…" is for audiobooks made in the interface; one made with `sci2audio convert` is made again with `--overwrite`. The chapter marks for figures and tables are in the interface only too.
- Formulas are drawn from an EPUB's MathML and from `$$…$$` in Markdown. A PDF's formulas are shown as a picture of the page.
- A scanned PDF needs a text layer: sci2audio has no text recognition.
- The update check is off until you turn it on in Settings; it only shows a link to the release page and never installs anything.
- Windows: if your user name holds a letter outside ASCII, such as "ö", and Windows keeps no short name for the folder, the voices can't start; sci2audio says so.
- Plugins can add text steps, not voices.

### Source

sci2audio is GPL-3.0-or-later. Each installer carries a `licenses` folder. `sci2audio-1.6.0.tar.gz` and `sci2audio-1.6.0-sources.tar` (FFmpeg, LAME, espeak-ng, the build script of the bundled ffmpeg, and the AppImage runtime with the libfuse and squashfuse it links) on this page are the complete source.

### Added

- The figures pane (#2297, #2298, #2300, #2303, #2304, #2472): each figure, table, formula and code block appears beside the text when the voice reaches it, the newest first and large, and comes back to the top when the text refers to it again. A click on one plays from its place, and "Enlarge" opens it over the window while the voice reads on. While the pane is shown, a one-line notice with "Shown beside" stands in the text. It works on audiobooks you already have, and on one still being made.
- The footnote strip (#2309, #2311, #2313, #2314): the note of the sentence being read stands below the text, with arrows to earlier and later notes. Notes left out on the Prepare page show there too, marked as not read.
- "Skip footnotes" (#2307, #2308, #2315, #2316), a switch in the strip and the key S: the voice says "Footnote 1." and goes on after the note's text. "Play this footnote" plays a single one and comes back to your place.
- Arrange the Listen page as you like (#2299, #2301, #2310, #2312, #2317 to #2326): the pane and the strip can be resized and minimised with the pointer or the keyboard, G and B show or hide them, the View button (on macOS and Windows also the window's View menu) switches them, and "Reset layout" goes back to the default. Your choice is remembered for all documents; Settings has a Layout section.
- Capture from the figures pane (#2470, #2471): "Capture" on an item keeps it as a note, quote, card or mark, without waiting for the voice to reach its caption.
- Formulas are drawn as formulas (#2474, #2475): in the figures pane, in its enlarged view and in the notice in the text, from an EPUB's MathML and a Markdown file's `$$…$$`. They were shown as a line of plain letters. Older audiobooks show them too, and nothing is loaded from the internet.
- Make an older audiobook again with this version (#2344, #2346, #2349, #2350, #2351): the library, the document page and the Listen page say which version made an audiobook, and "Regenerate…" makes it anew in its place with the same voice, speed and chapters. Your captures are kept, and you go on at the sentence you stopped at. Before it starts you see how long it will take; sentences that did not change can come from the speech cache. If you stop it, "Finish regenerating…" completes it.
- Terms are said in full (#1701 to #1705, #1747): where a paper defines "Multi-Layer Perceptron (MLP)", you hear "Multi-Layer Perceptron, abbreviated as MLP," and after that the full term the first time in each chapter and "MLP" from then on. On the Prepare page you choose how often (the first 1 to 5 times, in each chapter or in the audiobook) or switch "Acronyms" off; the command line has `--acronym-full-uses` and `--acronym-scope`. The text on screen stays as printed. German papers get "Transport-Layer-Security, kurz TLS,", and wherever a plural, an article or a German ending is not certain, the short form is read as printed.
- A glossary of the abbreviations a paper defines, in the Listen page's side panel; point at one in the text to see its long form (#1706).
- Two more German voices on Macs with an Apple chip and macOS 15 (#2572, #2574): Qwen F1 (female) and Qwen M2 (male), chosen in Step 2 of a German document. "Download Qwen" on the Voices page shows the size, the sources and every file's licence before you press it, fetches about 4.4 GB (allow 6 GB of free space) and creates both voices on your Mac. They speak offline. Thorsten stays the default.
- Cards (#1690, #1691, #703, #1727): C keeps the sentence being read as a card with your own words on its back. The Captures page goes through your cards one at a time, with "Again" and "Got it", and lets you edit a card's back or a note's text there.
- More ways to take captures with you (#1692, #1048, #1049): an Anki file with your cards, "Copy" for the Markdown text, and "Save as…", which lets you choose the folder and name in your system's dialog. A removed capture can be put back with "Restore" while the page is open (#704).
- Chapter marks for figures and tables in the M4B (#2476): tick "Chapter marks for figures and tables too" where you download the audiobook, and your player lists "Figure 3 · Methods" like a chapter. Nothing is spoken again, and the file stands beside the plain one.
- Leave out without a word (#2327, #2328, #2329, #2330, #2331): for formulas, tables and figures, and code blocks, "Skip silently" is a third choice beside the spoken notice and "Read as printed". The command line has `--skip-silently`. In the player, the figures pane flashes when the voice passes such an item; Settings can make that a soft sound or nothing (#2340, #2341).
- Your own footnote hint (#2333, #2334, #2336): Settings changes what is said before a note, "Footnote 1.", for each language, or leaves it out.
- Prepare shows how many chapters you chose, how many changes you’ll hear, the voice and its speed. Jump straight to review changes, preview the voice or set up audiobook creation. If your choices need a fresh analysis, the summary links to it (#2603).
- Voices shows the standard download, remaining size, sources and consent before the catalogue. Open it from a document to see the recommended voice for its language, then return to preview with your chapter selection and order intact (#2604).
- An optional AI chooser, off by default (#1645, #1689, #1707): where a rule cannot tell from the letters which reading is meant (a citation or a date, a year or a count, a unit or a variable), one of Anthropic's Claude models chooses among the readings the rule offers. It never writes text. It needs your own Anthropic API key, which Settings can keep in the system keychain, and a spending limit for each document, proposed before anything is sent. It sends only the sentence with the spot and one either side to `api.anthropic.com`, and the report names every spot it decided. The installers include what it needs; with uv or pip install `sci2audio[ai]`. On the command line it runs only with `--ai`. Without it everything works offline as before.
- Open with sci2audio (#640, #1728, #1746): PDF, EPUB, Markdown and text files can be opened with sci2audio from the Finder, the Windows Explorer and Linux file managers, as one more choice, never as the default. The file opens in the running sci2audio, or starts it.
- Linux packages (#643): a `.deb` (Ubuntu 22.04, Debian 12 or later) and an `.rpm` (Fedora 39 or later) beside the AppImage, with the command `sci2audio` and an entry in the application menu. They need no other package and use no network; removing one keeps your audiobooks, voices and settings.
- Printed page numbers (#135, #1718, #41): an EPUB that marks the pages of its printed edition keeps them, so the Listen page, the report and a capture name the page as printed ("p. xii"). A PDF page that prints no number takes the label the file gives it.
- `sci2audio listen` plays the chapters made so far of a `convert` that was stopped or is still running (#1530).

### Changed

- While an audiobook plays, the Listen page keeps the sentence being read in the middle of the window, sentence by sentence. The switch for it is in Settings, under Listening, and takes the place of "Scroll with the reading" in the side panel (#2624).
- "Continue listening" plays on from where you stopped; it used to open the page paused (#2624).
- One sci2audio runs at a time: starting it again brings the running one's window forward, or opens its page in the browser. Command-line jobs and `sci2audio listen` work as before (#641).
- A document's language tag decides more (#114, #131): a text marked as American English reads "5 km" as "5 kilometers" and "03/12/2019" as "March 12, 2019"; one marked as British reads "5 kilometres" and "3 December 2019". A text marked only as English keeps the date as printed.
- With "Code blocks" switched off, each line of code is read on its own, with a pause after it (#292).
- The Prepare page shows only the kinds of change the text has and folds the rest (#1513), and offers its three choices in the same words everywhere (#2469). The library lists the document opened last first and gives each document's actions a line of their own (#1514).
- The speech cache is marked so that Time Machine and other backup tools skip it (#531).
- The installers bring FFmpeg 9.0.3 (#2620).

### Fixed

What you hear, in groups of about 280 fixes. Each example was read wrongly by 1.5.0:

- **Citations that carry the sentence** are read, others go without a trace: "In 2019, [2] showed this" reads "reference 2 showed this" where the subject was missing; "See [1]–[3]" reads "references 1 to 3", not "reference 1–"; "[3] and/or [5]" loses neither reference; the German "Es gilt [2] oder [3]" reads "Quellen 2 oder 3" (#622, #623, #1396, #1426, #2015, #2139, #2151, #2580, #2591 and others). A bracket that gives a date, such as "(Spring and May 2019)", stays (#925). Raised citation numbers and the affiliation numbers after authors' names are no longer read as numbers (#100, #431).
- **Units:** "5 µmol" and "3 nmol" read "micromoles" and "nanomoles"; "2 s^−1" reads "2 per second"; "3 m/s^2" reads "3 metres per second squared"; "°C" without a number reads "degrees Celsius"; in German "3 mM" reads "3 Millimolar" and "3 m^4" reads "3 Meter hoch 4" (#1363, #1364, #2176, #2382, #2577, #2588, #2593 and others).
- **Numbers, powers and dates:** "1920x1080" reads "1920 by 1080", not "times"; "10⁴–10⁶ K" reads both powers; "4096 MB" reads "4,096 megabytes"; a German year such as "1998" is said as a year in more places (#1037, #822, #563, #1688 and others).
- **Statistics:** "t (34) = 2.1" and "X2(1) = 3.84" read "t of 34 equals 2.1" and "chi-square of 1 equals 3.84"; the German "95-%-KI" reads "95-Prozent-Konfidenzintervall" (#1120, #2041 and others).
- **Signs, arrows and slashes:** a "≤" before a citation that is left out reads "less than or equal to"; "pros/cons" reads "pros and cons" (#653, #1233, #1896 and others).
- **Abbreviations and Roman numerals:** the German "n.s." reads "nicht signifikant" (it was "n.siehe"), "s.u." reads "siehe unten" (it was "s.und"), "m. E." reads "meines Erachtens"; "Phase I and X-rays" is no longer "10-rays" (#1343, #1992, #1993, #1300 and others).
- **Links, accents and split words:** no empty quotes, brackets or stray full stops stay where a link was left out, more accents a PDF draws apart are read right, and more words split at a line end are joined or keep their hyphen as they should (#899, #837, #127, #423, #1870, #2123 and others).
- Many of these came out differently when a script was read a second time; they now read the same on both runs.

What sci2audio finds in a file:

- Formulas in EPUBs (#2479, #1954, #1943, #2032): a display formula is announced with its number, and the words around it are read; a table that only lays out equations is announced as its formulas, not as a table; the TeX a formula carries for programs is never read aloud. In PDFs, a proof's displayed formulas are found one by one, also in more maths fonts.
- Formulas inside a sentence and in Markdown (#2479, #2601): a fraction in an EPUB's text reads "1 half", no longer "12", and "mc²" reads "m c squared"; a `$$…$$` formula in a Markdown file is announced also directly under a line of text, in a list, in a quotation or inside a sentence, and its dollar signs are no longer read; an EPUB in which a table holds only the number of the equation before it can be analysed.
- PDFs (#1068, #1764, #1808, #1763, #1699, #1698, #1942, #1941, #2098 and others): headings over a small abstract or reference list, and IEEE headings set at body size, are found; text that wraps around a figure is read as text, and a sentence runs on past a figure, a note or a page break; plot labels, a table of contents that runs over pages, preprint and journal lines and page banners are no longer read; code listings in R papers are code blocks; more PDFs whose fonts carry no letters can be read, in Times and Arial italics too; a PDF that lost only its last line opens (#2104).
- Pictures in EPUBs and Markdown files show in the player, GIF and WebP too, and a GIF or WebP cover reaches the MP3 and M4B (#581, #579, #134, #1121). In an EPUB, a caption above its table or listing belongs to that one (#2473).

In the app:

- Player: Pause holds when pressed during a jump (#2521), playback goes on when a jump lands near a chapter's end (#2524), quick presses of Previous each go one sentence back (#2486), and the text stays with the voice after a jump or a resume, also in a book with long chapters, where the page and the bar in the margin could stand in another chapter's text (#2457, #2624).
- An audiobook with chapter files deleted, moved or renamed plays the chapters left, says what is missing and offers to make it again, on every page and in the library (#770, #1069, #1244, #1296, #1531, #1638).
- The time left keeps moving while a long chapter's files are written (#1061), and Pause and Cancel on the making card no longer move under the pointer (#2523).
- `convert --with-script` after a stop writes only what is missing, and never a script that does not match the audiobook (#115, #1252, #1294).
- Windows: a user name with a letter outside ASCII, such as "ö", no longer leaves you without a voice where Windows has a short name for the folder (#755), and the window's SmartScreen checks are off also when sci2audio is started as administrator (#644).
- Accessibility: switches and sliders are larger targets (#1588, #1611), Settings works in Windows' high-contrast colours (#2468), the focus stays where you moved it when a job ends (#1147, #2024), and a screen reader hears each sentence in the document's language (#2402).

### Security

- The browser opens at a start page only you can read, so the key of the running sci2audio no longer appears in a command line other users of the computer could see (#117).

## [1.5.0] - 2026-11-26

Listen while the audiobook is made, and keep what you hear. In the interface the first chapter plays as soon as it is spoken, while the rest is still being made; chapters left out can be made later, and the whole book is one file you download when you want it. While you listen, N, Q and M keep a note, a quote or a mark at the sentence being read; the Captures page gathers them from every document and saves them as files. Markers from 1.4 carry over. Also new: an update check you can turn on, text-step plugins, PDFs whose fonts carry no letters, and many layout and reading fixes. For everyone who tried 1.4; your voices, library and settings stay. Feedback is very welcome: [open a tester report](https://github.com/dubidu22/sci2audio/issues/new?template=tester-report.yml).

### Download

| Your computer | File | Size |
|---|---|---|
| Mac with an Apple chip, macOS 14 (Sonoma) or newer | `sci2audio-1.5.0-macos-arm64.dmg` | about 380 MB |
| Windows 10 (1809 or newer) or 11, 64-bit | `sci2audio-1.5.0-windows-x64-setup.exe` | about 280 MB |
| Linux x86_64 (Ubuntu 22.04, Debian 12, Fedora 36 or newer) | `sci2audio-1.5.0-linux-x86_64.AppImage` | about 430 MB |

Intel Macs are not supported: PyTorch has no builds for them. `SHA256SUMS.txt` lists every file's checksum; `gh attestation verify <file> --repo dubidu22/sci2audio` checks that this repository's release workflow built it. With uv instead: `uv tool install sci2audio` (see the README).

### First start

The installers are not signed with a paid certificate, so the first start warns once:

- **macOS:** open the app, click Done, then **System Settings → Privacy & Security → Open Anyway** (or run `xattr -dr com.apple.quarantine /Applications/sci2audio.app`). To replace an older version, quit it, drag the new sci2audio onto Applications and choose Replace.
- **Windows:** "Windows protected your PC" → **More info → Run anyway**. The installer needs no administrator rights.
- **Linux:** `chmod +x` the AppImage and run it; it opens in your browser, with **Quit sci2audio** in the menu.

The first audiobook asks to download the voices: English (Kokoro and a spaCy model, about 355 MB) and German (Thorsten, about 330 MB), from huggingface.co and github.com, each file shown with its size and licence first. If you used 1.4, they are there already. Apart from the update check you can turn on, that is the only time sci2audio uses the internet, and only when you agree.

Audiobooks go to `Documents/sci2audio`; the voice files, library, captures and settings stay in your user folders. Uninstalling keeps all of them; [docs/installing.md](docs/installing.md) lists where they are, step by step for each system.

### Known limits

- Linux opens in the browser, not a window of its own.
- The update check is off until you turn it on in Settings; it only shows a link to the release page and never installs anything.
- Windows: started "as administrator", the app's window runs Microsoft SmartScreen's checks of the pages it shows (all on your own computer, 127.0.0.1); started normally, as the Start menu does, sci2audio switches them off (#644).
- Windows: the installer always installs into your user folder (`%LOCALAPPDATA%\Programs\sci2audio`, with no choice of folder), so when your Windows user name holds a letter outside ASCII, such as "ö", there is no voice at all, English or German. sci2audio says so instead of ending without a word (#755).
- Plugins can add text steps, not voices: a voice engine can be checked against the contract, but no job can use it yet.
- Captures are saved as files into a folder whose full path you type; there is no folder picker.

### Source

sci2audio is GPL-3.0-or-later. Each installer carries a `licenses` folder. `sci2audio-1.5.0.tar.gz` and `sci2audio-1.5.0-sources.tar` (FFmpeg, LAME, espeak-ng, the build script of the bundled ffmpeg, and the AppImage runtime with the libfuse and squashfuse it links) on this page are the complete source.

### Added

- Each chapter can be played as soon as it is spoken (#723): the audio job writes a chapter's MP3, its read-along part and, when they are switched on, its subtitles before it starts the next chapter, each file whole or not at all. A stopped or paused run keeps the chapters it finished, and a new run or Resume speaks none of them again.
- Start listening while the rest of the book is made (#724, #1054, #1059, #1065): once the first chapter is ready, the making card offers "Start listening". The Listen page shows every chosen chapter as generated, being generated or not generated, and grows without a reload. At the end of a chapter playback goes on into the next one, or pauses with "The next chapter is still being generated." and goes on by itself once it is ready; a screen reader hears "Chapter 3 is ready.". Read-along, the listening position and captures work on a book that is still growing. The making card fills a bar for each chapter as its sentences are spoken, names the chapter and how far it is, and says "Saving chapter 1 of 4" while that chapter's file is written. After a restart, or on Resume before the voice has loaded, the Listen tab opens on the chapters already made.
- Download the whole audiobook as one file (#725): the library row and the Listen page have "Download the audiobook…", as an M4B (chapter marks and the cover, for audiobook apps) or one MP3 (chapter marks, for almost any player). It is built from the spoken chapters, with no speech run again, shows its progress and can be cancelled, and leaves no half file. It is kept until the chapters change. When some chosen chapters are not made yet, the box names them and offers the ready ones as a file whose name says partial.
- Make the other chapters later (#726, #810): the project and the Listen page list every chapter of the book with its state. A chapter not made yet has "Generate", and the project has "Generate the remaining chapters"; both use the voice, speed and text settings the other chapters were made with. If you changed those settings since, sci2audio says what differs and lets you choose "Keep the earlier settings" or "Make every chapter again"; nothing is mixed silently. Chapters always play and download in the book's order, whatever order they were made in.
- The same on the command line (#725, #726, #766, #784, #808, #810): `sci2audio convert` run again with other `--chapters` adds only the chapters not made yet to the audiobook. When the settings differ from the earlier chapters' it stops with exit code 7; `--keep-settings` makes the new chapters with the earlier settings, `--overwrite` makes every chapter again. `--with-script` writes the script and report for the chapters the audio holds, with the settings they were made with. An unknown chapter number is named.
- Capture while you listen (#397, #888, #921, #934, #955): N keeps a note at the sentence being read, Q a quote, M a mark, as do the Note, Quote and Mark buttons in the dock. Pressed in the first 1.2 s of a sentence, they belong to the one that just ended. A quote or a mark saves at once without pausing, with a toast that offers Undo (and the page, for a PDF); Q or M again on the same sentence removes it. A note pauses the voice and opens a box in the panel: Ctrl+Enter (⌘+Enter on a Mac) saves, Esc cancels. Each capture gets a flag at the edge of the text and a tick on the timeline; the panel's Captures tab lists them. Settings has a switch for a short sound on each capture.
- The Captures page (#398, #1012): a new item in the side bar lists the marks, notes and quotes of every document, by document in reading order, filtered by type and document. "Listen from here" plays each from its sentence. A capture whose sentence the current audiobook does not read, or cannot be found, or whose document has no audiobook now, is listed as such and kept as it is. Remove takes a capture out at once, with Undo in the toast.
- Save captures as files (#399, #975, #990, #1003, #1014): from the Captures page, the captures shown go into a Markdown file (for Obsidian: each document a heading, each sentence a quote, your note under it) or a CSV table (document, type, page, sentence and note, for a spreadsheet or Anki's own import), in a folder you name. Sentences and quotes are the printed text. A file of that name is replaced only after you say so, and a file another program holds, a missing or refused folder or a full disk is named. Nothing leaves your computer.
- Captures in the library (#418, #962, #1000, #1023): a Captures column between Listened and Opened, and a strip under each shelf item, give each type's count with its icon. Removing a document says how many captures go with it.
- Markers from 1.4 carry over (#475, #396, #875, #910, #887): the first time a document's captures are read, each marker becomes a mark, or a note when it has text, at the same sentence with its time. `markers.json` is left as it is, and a file that cannot be carried over is named and left untouched.
- An update check you can turn on in Settings (#217): once a day it asks GitHub for the newest version's number and shows a link to its release page. It is off by default, sends nothing but the request itself, and never downloads or installs anything; the privacy page says what it sends.
- Text-step plugins: other Python packages can add text steps through the `sci2audio.text_steps` entry point. The public interface is `sci2audio.textprep.api` (contract version 1). Plugins run after the built-in steps of their stage, follow the category switches, and are listed in the report. A plugin that fails to load, raises, takes longer than 60 s or changes the document is left out with a problem in the report, and the job goes on. `docs/plugins.md` shows how to write one and check it, and a voice engine, with the conformance suite in `sci2audio.testing` (#216, #203).
- `sci2audio script` and `sci2audio convert` take `--no-plugins` to run a job with the built-in text steps only; the report says so (#667). An audiobook's record names the text-step plugins that made it (#669).
- The read-along shows the edits of the text-step plugins the audiobook was made with (#666), the document page lists the plugins an analysis ran with (#668), and the privacy page says what an installed plugin can do and lists the installed ones (#685).
- A PDF whose fonts carry no letters at all, only glyph numbers (Acrobat Distiller after a PDF organiser), is read again when its fonts are Times New Roman, Arial or their likes: sci2audio recognises the letters from the glyphs' shapes, compared with the drawings of the open fonts that have the same widths (Tinos, Arimo, Cousine, Caladea, Carlito). A letter it cannot tell for sure is left out rather than guessed, and a font it cannot read well enough keeps today's text, so such a file is still stopped or warned about. The report and the Prepare page name the pages read this way and say the text may hold mistakes (#618, #442).

### Changed

- In the interface the audio job writes the chapters only; the whole book is built when you download it (#723, #725). `sci2audio convert` still writes the M4B and the MP3s at once.
- A chapter's number in its file name and track number is its place among the book's chapters, not among the chosen ones, so chapters made later fit in without renaming (#725).
- Inline code (Markdown backticks, an EPUB's `<code>`, a word set in a typewriter font in a PDF's prose) is read as printed: no text step changes it. Code that holds only a link is still left out with the link (#854, #879, #880).
- The arrows ⇒, ⇐ and ⇔ between two operands are read as words ("implies", "is implied by", "if and only if"; in German "daraus folgt", "folgt aus", "genau dann, wenn"); a long arrow printed as "=⇒" is one arrow, not "equals" (#796, #590).
- The Settings page's list of single keys names N, Q and M too (#397).
- An install with uv can use Python 3.13; pipx and pip cannot, as the Kokoro packages accept only Python before 3.13. On 3.13 only the fast tests run, on Linux and without voices (#792).

### Fixed

- In a PDF whose fonts carry no letters, digits, commas, periods, brackets, "ü" and "ß" are no longer dropped from the text (#618).
- Accents a PDF draws apart from their letter are read with it: names such as "Marasović" and "Šmejkal" keep their accent, and braces reaching below a line no longer join it to the next line of a reference (#125, #126).
- Headings: ruled and list-numbered headings (#181), IEEE section numbers "I." to "XII." with lettered subsections (#49), third-level "1)" headings and "1) Word:" run-in heads (#798, #826, #918, #963), part headings such as "Part IV" of any word (#993, #1008), mixed-case headings in text files (#812), a title line inside a text paragraph (#570), and an abbreviation before a heading no longer ends the sentence there (#827).
- Columns and figures: columns of running text inside a column are found (#32, #866, #872); a centred heading atop a short column stays in it (#735); a figure in the gutter or atop a middle column is read between the columns with its labels and caption, without cutting the paragraph beside it (#873, #895, #905, #906, #916, #932, #933, #938, #945, #958, #966, #1017); plots without a caption and their labels, and tables without rules on a two-column page, are read where they belong (#54, #55, #56, #59).
- Lists and code: list dashes before quotes, brackets and digits open their item, hyphen lists are list items and dash columns in tables stay cells (#832, #856, #859, #985, #1002); three-digit list labels in plain text and the printed markers of tagged list items are kept (#571, #917); code under a full paragraph line, a lone indented code line, and code inside an EPUB note are code, judged once per document (#599, #603, #787, #794, #890).
- Dates and references: a date stays in its reference entry in Vancouver, Chicago, APA and numbered lists, and a month line inside a running sentence stays in its paragraph, in English and German (#848, #893, #900, #903, #908, #922, #930, #942, #947, #981, #995).
- A line with two inline fractions side by side stays one paragraph (#648, #819), and a listing's indented part after a page break keeps its indent in the player (#612).
- A page with only a small picture is no longer named as a scanned page (#605).
- A file that names a text encoding which cannot read it (such as punycode) is read as UTF-8; on Python 3.13 its chapter lost its text (#587). The command line's help and its error for a wrong choice read the same on Python 3.12 and 3.13 (#1025, #1029).
- Readings: a sentence of only dashes, bullets or quote marks is no longer spoken or shown as a sentence of its own (#652); no two joining words are left around a removed link (#628, #629); a dating bracket of a season, a term or a period ("(Spring 2020)") is read, not removed as a citation (#588, #595); a raised exponent reads as a power, so "10⁴K" is no "104 thousand" (#576, #589); "2019 × 3" reads "2,019 times 3" (#871).
- German readings: edition years after "Ausgabe", "Stand" or a colon (#591, #782, #806), raised powers before a unit letter or after a bracket (#815), Roman numeral lists such as "Kapitel I. und II." and "Kapitel I." (#976, #996).
- Many readings came out differently when the script was read a second time; these now read the same on both runs, in English and German: signs and arrows beside "3x", four-digit numbers before a sign, dates after a dash or before a colon, clock times, ordinals before a fraction, and more (#816, #843, #844, #870, #924, #957, #970, #972, #984, #988, #997, #1010, #1021, #1053, #1078, #1082).
- Player: two quick steps keep their place in the audio (#720); the speed panel keeps its clicks in Safari (#699); a position saved at the very end of a chapter is kept (#779); two position saves at once, or one while an audiobook is made, no longer fail (#763, #790, #839); a silent bullet of an older audiobook steps with its item (#869).
- A project folder name the audiobook folder's disk refuses (an older disk or a network share) is made again from its old characters, never taking over an existing folder (#584).
- Windows: a file being replaced by another write at the same moment is tried again instead of failing with "access denied", and a refused rename says the file exists (#828, #850, #860); two writes of the script at once no longer share a temporary file (#778).
- The voice refuses an espeak-ng data folder whose path is too long with an error, instead of ending sci2audio (#663).
- Ctrl-C or Cancel while a PDF's reader starts ends the job as cancelled, not as an unreadable file (#367, #803), and a read whose end another thread noticed first ends with its result, not "still running" (#440).
- A text-step plugin whose import or set-up hangs no longer stops sci2audio from starting: loading gives up after 30 s and lists the plugin as a problem (#684). Several plugins in one package whose import hangs wait the 30 s once, not once each (#694).
- A text-step plugin can no longer stop or hang a job through what its `find` returns or raises: its edits, its error and its copies of the document and the context are read inside the guard, under its time limit, and the job gets only plain copies (#693, #804).
- macOS: a quit from the Dock, with Cmd-Q or by an Apple Event writes "stopped" to the start-up log (#717).

### Security

- Every answer of the interface's server also carries a `Permissions-Policy` that switches off the browser features the interface does not use, and `Cross-Origin-Embedder-Policy: require-corp` (#172).
- Broken or hostile files cost less: a PDF's drawings are limited to 50,000 per document and 10,000 per page, a tenth of before, so a PDF at those limits needs under 50 MB of memory instead of about 500 MB; a PDF over them that 1.4 read is now refused as too large (#355); a text file with a paragraph of more than 4,000,000 characters is refused, and an EPUB table of contents of more than 200,000 elements is left out (#607, #608).
- Saved captures cannot run as formulas: a CSV cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return is written so a spreadsheet reads it as text (#399).

## [1.4.1] - 2026-11-21

A fix for the Mac: sci2audio 1.4.0 did not open from Finder or the Dock. Nothing else changed; if 1.4.0 works for you on Windows or Linux, you need not update. Feedback is very welcome: [open a tester report](https://github.com/dubidu22/sci2audio/issues/new?template=tester-report.yml).

### Download

| Your computer | File | Size |
|---|---|---|
| Mac with an Apple chip, macOS 14 (Sonoma) or newer | `sci2audio-1.4.1-macos-arm64.dmg` | about 380 MB |
| Windows 10 (1809 or newer) or 11, 64-bit | `sci2audio-1.4.1-windows-x64-setup.exe` | about 280 MB |
| Linux x86_64 (Ubuntu 22.04, Debian 12, Fedora 36 or newer) | `sci2audio-1.4.1-linux-x86_64.AppImage` | about 430 MB |

Intel Macs are not supported: PyTorch has no builds for them. `SHA256SUMS.txt` lists every file's checksum; `gh attestation verify <file> --repo dubidu22/sci2audio` checks that this repository's release workflow built it. With uv instead: `uv tool install sci2audio` (see the README).

### First start

The installers are not signed with a paid certificate, so the first start warns once:

- **macOS:** open the app, click Done, then **System Settings → Privacy & Security → Open Anyway** (or run `xattr -dr com.apple.quarantine /Applications/sci2audio.app`). To replace 1.4.0, drag the new sci2audio onto Applications and choose Replace.
- **Windows:** "Windows protected your PC" → **More info → Run anyway**. The installer needs no administrator rights.
- **Linux:** `chmod +x` the AppImage and run it; it opens in your browser, with **Quit sci2audio** in the menu.

### Fixed

- The macOS app opens its window again when started from Finder or the Dock: 1.4.0's app bundle started the command line, which quit at once without a window (#716).

## [1.4.0] - 2026-11-19

The first release made for other people to try. sci2audio turns scientific texts (PDF, EPUB, Markdown, plain text) into faithful audiobooks, in English and German, entirely on your computer. It now comes as an installer for each system. Feedback is very welcome: [open a tester report](https://github.com/dubidu22/sci2audio/issues/new?template=tester-report.yml).

### Download

| Your computer | File | Size |
|---|---|---|
| Mac with an Apple chip, macOS 14 (Sonoma) or newer | `sci2audio-1.4.0-macos-arm64.dmg` | about 380 MB |
| Windows 10 (1809 or newer) or 11, 64-bit | `sci2audio-1.4.0-windows-x64-setup.exe` | about 280 MB |
| Linux x86_64 (Ubuntu 22.04, Debian 12, Fedora 36 or newer) | `sci2audio-1.4.0-linux-x86_64.AppImage` | about 430 MB |

Intel Macs are not supported: PyTorch has no builds for them. `SHA256SUMS.txt` lists every file's checksum; `gh attestation verify <file> --repo dubidu22/sci2audio` checks that this repository's release workflow built it. With uv instead: `uv tool install sci2audio` (see the README).

### First start

The installers are not signed with a paid certificate, so the first start warns once:

- **macOS:** open the app, click Done, then **System Settings → Privacy & Security → Open Anyway** (or run `xattr -dr com.apple.quarantine /Applications/sci2audio.app`).
- **Windows:** "Windows protected your PC" → **More info → Run anyway**. The installer needs no administrator rights.
- **Linux:** `chmod +x` the AppImage and run it; it opens in your browser, with **Quit sci2audio** in the menu.

The first audiobook asks to download the voices: English (Kokoro and a spaCy model, about 355 MB) and German (Thorsten, about 330 MB), from huggingface.co and github.com, each file shown with its size and licence first. That is the only time sci2audio uses the internet, and only when you agree.

Audiobooks go to `Documents/sci2audio`; the voice files, library and settings stay in your user folders. Uninstalling keeps all of them; [docs/installing.md](docs/installing.md) lists where they are, step by step for each system.

### Known limits

- Linux opens in the browser, not a window of its own.
- No update check: look at the release page for a new version.
- Windows: started "as administrator", the app's window runs Microsoft SmartScreen's checks of the pages it shows (all on your own computer, 127.0.0.1); started normally, as the Start menu does, sci2audio switches them off (#644).
- The plugin interface for other voices and text steps is not public yet.

### Source

sci2audio is GPL-3.0-or-later. Each installer carries a `licenses` folder. `sci2audio-1.4.0.tar.gz` and `sci2audio-1.4.0-sources.tar` (FFmpeg, LAME, espeak-ng, the build script of the bundled ffmpeg, and the AppImage runtime with the libfuse and squashfuse it links) on this page are the complete source.

### Added since 1.0.0

- Any speed in steps of 0.01 (#651): the player's speed button in the dock opens the usual speeds (0.75× to 2×) and a field for any speed from 0.50× to 3.00×, typed with a comma or a point ("1,07"), stepped by 0.01 with the arrow keys, 0.10 with Page Up and Down, and 0.05 with its − and + buttons or the − and + keys. The player remembers the speed for the next time. The voice's speed (document page and Settings) moves in steps of 0.01 too, with the same field beside its slider. Speeds always show two decimals in the page's language.
- The app (#215, D-797): `sci2audio-app` shows sci2audio in a window of its own on macOS and Windows (pywebview, with the extra `sci2audio[window]`), on the same local server as `sci2audio ui`. Closing the window stops sci2audio; while an audiobook is being made it asks first. Where there is no window engine (Linux, or Windows without WebView2) the app opens the browser instead: the rail then has “Quit sci2audio”, and sci2audio stops by itself after 15 minutes in which nothing asked for anything while no audiobook is being made. The app writes a short start-up log (when it started and stopped, its version, and why it could not start; no requests, keys or file names), which the privacy page names.
- Installers for testers (#215, #13, D-797, D-798): a `.dmg` for Macs with Apple Silicon, a `setup.exe` for Windows 10 and 11 (for one person, no administrator rights; uninstalling keeps your audiobooks, voice files and settings) and an AppImage for Linux (opens in the browser, with Quit). Nothing to install besides: Python, sci2audio and an audio-only FFmpeg are inside. The voice files are still downloaded on first use, when you ask. They are not signed with a paid certificate, so macOS and Windows warn on the first start. Each release attaches them with SHA256SUMS.txt, build provenance attestations and the source of the programs inside.
- Pages that hold only pictures are named (#186): when some pages of a PDF are scans without text, the report, the document page (in English or German) and the command line name them ("Pages 12–18 hold no text, only pictures (scanned pages?), so nothing on them is read."), instead of saying only that a figure is skipped. A blank page is not named.
- A PDF whose text can't be read is not voiced (#442, #187): when a PDF's fonts give only glyph numbers or wrong letters instead of its text (a font that lost its Unicode map, as Acrobat Distiller can leave it) on pages that hold most of the document, the document page says so, names the pages in English or German, and "Make the audiobook" stays blocked; the command line stops with exit code 5 and the pages named, before any voice is loaded, so no audiobook of nonsense is made. A document where such pages are fewer is voiced, and the report and the document page name those pages so you can leave their chapters out (D-762).
- The Working Reader, part 1 (#385, #387, #388; D-663, D-670 to D-673): the interface takes on its new design. A binder-cobalt rail on the left replaces the header and footer on every page: Library (with the number of documents), Open a document, Voices, and at its foot Settings and Privacy; a running job shows there under "Reading and recent" with how far it is. The interface speaks in Atkinson Hyperlegible and the text in Literata, both bundled with sci2audio (SIL Open Font License 1.1), so nothing is loaded from the internet. A new Settings page holds the appearance (as the system, light or dark), the interface language (moved here from the header), the default audiobook folder and speed of the voice, and "Announce the sentence being read to screen readers" (off; used by the coming Listen page). Light and dark colours, keyboard use and reduced motion are checked on every page.
- German voice (#211, VA-07): Kokoro Thorsten (`dm_thorsten`), the Kokoro model fine-tuned by Thorsten-Voice on the CC0 Thorsten-Voice dataset (Apache-2.0), reads German texts offline; pronunciation by espeak-ng, no text rewritten in the voice (D-467, D-470). The voice download comes in one pack per language (`voices download --language`), a job needs only its own language's pack, and a text is read by the chosen voice if it speaks the text's language, else by that language's default voice (D-468, D-469). The German weights are renamed on load and checked weight by weight, because kokoro 0.9.4 would otherwise skip some of them silently and speak noise.
- The text's language is guessed when the file states none (#219): sci2audio counts common German and English words over the whole text and reads it in German or English when one outnumbers the other at least 3 to 1 (at least 20 such words), so an untagged German PDF gets the German voice and the German rules without `--language de` (D-494, D-495). A file tagged English or German whose text is clearly the other language is read in the text's language, with a warning (D-496). Your language setting always wins. The report, the command line and the document page say where the language came from; a text too short or too mixed to tell is read in English with a warning (D-497 to D-500).
- A real German paper in the test corpus (#235): "PrivacyScore" by Maass, Laubach and Herrmann (arXiv 1705.08889, CC BY 4.0), with its hand-checked truth file, so German layout is tested on a real file (D-511, D-512). Reading it showed three layout gaps, now fixed: running heads of a text set in a small type area on bigger paper (the LNI template of German computer science) are found, because when nothing is printed in the paper's top tenth the first printed row counts as the page's top (D-502 to D-505); German captions ("Abb. 1:", "Tabelle 2:", "Tab.", "Algorithmus") name their figures and tables in any document (D-506); and footnote marks set as raised figures in the notes' own size start their notes (D-507).

- Notices in German (#212): in a German text the spoken notices and footnote introductions are German: "Tabelle 2 wird übersprungen.", "Abbildung 1 und Tabelle 2 werden übersprungen.", "Formel 4 wird übersprungen.", "Eine Abbildung wird übersprungen.", "Fußnote 1."; a short caption label such as "Abb. 3" is named in full. Footnote marks printed as raised figures in the text's own size, after a German closing quote, or as a "*" for a note marked "∗" are now left out of the running text too, so the German corpus paper reads none of its 30 marks aloud; English texts read exactly as before (D-517 to D-524). The document page has a "Language of the text" choice (automatic, English or German) in the check form: it applies to that document after "Update the analysis" and is not remembered for the next one; on the command line `--language` does the same.

- Footnotes are read where they are marked (#213): a footnote is read right after the sentence that holds its mark ("It works. Footnote 1. A note. It holds."), not at the foot of the column or the end of the document, so it comes while you still remember what it explains. A note marked in one chapter and printed in another is read, cut and counted in its mark's chapter, the report lists each move ("read after its mark (page 3)"), and the read-along player shows the note after the paragraph it is read in. A sentence ends where the voice would end it: "et al.", "Fig." or a German "3." end none. A note whose mark is not found, or whose mark stands only inside another note, is read where it is printed, as before; switching off "Footnotes" reads the marks and leaves the notes where printed, and "Footnote texts" still leaves all notes out (D-558).

- Subtitles (#214, OU-04): with "Also write subtitles (SRT and WebVTT)" on the document page, or `--subtitles` on the command line, sci2audio writes an `.srt` and a `.vtt` file next to each chapter MP3 and next to the M4B. They show the text as the voice speaks it, notices and spoken replacements included, on the read-along file's own times: a cue never runs across two sentences, holds at most two lines of 42 characters, and a long sentence is split after a ";", ":" or ",". The choice is off by default and remembered with the other settings; `--no-subtitles` switches a remembered choice off for one run (D-606). See `docs/subtitles.md`.
- Page progress and a quick cancel while a PDF is read (#343, #344): the job page shows "reading the file, page 120 of 400" and fills its progress bar, and the command line shows "Reading page 120 of 400" (one line per tenth of the book without a terminal, nothing with `-q`). Cancelling an audiobook job, or pressing Ctrl-C, while a PDF is read now stops its reader at once and frees its place for the next read; the job ends as cancelled, never as a damaged file. Each step's time limit stays exactly 60 seconds (D-623).
- Spelled-out abbreviations at your own pace (#295): the voice spells an all-capitals word it does not know, such as "NLP" or "LSTM", and the English voice did so at 6 to 7 letters a second, faster than its ordinary speech. A new setting "Spelled-out abbreviations" (Normal, Slower, Slowest; `--letter-pace` on the command line) slows only those letters, to about 4.5 and 3.3 letters a second in English; the rest of the sentence keeps its pace and the script stays as printed. Words the voice says as words ("BERT" in German, "NASA") are not slowed. Normal is the default and sounds as before (D-554).
- A speed control in the player (#152): the read-along player's bar has a Speed choice (0.75× to 2×) that works in every browser, keeps the voice's pitch, stays when the next chapter starts, after a jump and on the M4B, and the highlight follows at every speed. It is separate from the voice's own speed when the audiobook is made.
- The player remembers where you stopped (#153): the listening position is kept in the document's working folder, so the next time you start sci2audio the listen page offers "Continue from 3:12" or "Start from the beginning". It never starts playing by itself. Making the audiobook again forgets the position.
- Listen to an audiobook from the command line (#154): `sci2audio listen paper.pdf` opens what `sci2audio convert paper.pdf` made in the read-along player, with the text, in your browser. Name the folders as for `convert` (`-o`, `--work-folder`); the command checks the audiobook there first and says what is wrong ("the audiobook files are not in …", "made from another version of paper.pdf"). The interface only plays it: it serves that audiobook's files from those two folders and nothing else, and offers no document page for it.
- Choose the order of the chapters (#119): on the document page every chapter in the list has "Move up" and "Move down" buttons, and the audiobook reads the chosen chapters in the order of the list; on the command line `--chapters 3,1` reads chapter 3 first. When the order is not the printed one, the report and the listening script say so ("Read in the chosen order, not as printed: 3. Results, 1. Introduction."). The order is not remembered for the next document, as the choice of chapters is not.
- German abbreviations, symbols and units are read in full (#113): "z. B." reads "zum Beispiel", "S. 12" "Seite 12", "5 km" "5 Kilometer", "1 kg" "ein Kilogramm", from German word lists with case, gender and "u. a." before a year ("Müller und andere"); English reads as before.
- German numbers, dates and statistics are read as German says them (#130, #243): "2,45" reads "2 Komma 4 5", ranges read "bis", "am dritten Mai", "ein halb", "17 von 20", "3 zu 1", "13 Uhr 30", "10 hoch minus 4", "p kleiner als", "t mit 34 Freiheitsgraden"; a court file number such as "Az. 13 W 17/12" no longer reads "13 Watt".
- German links and citations are removed or read as German writes them (#101): "Die Daten sind unter https://x.org/d verfügbar." reads "Die Daten sind verfügbar.", an access note such as "(abgerufen am 12.03.2020)" goes with its link, and German author-year citations with "u. a.", "S." and "vgl." are left out as English ones are.
- German sentences end where German ends them (#227, #229): an ordinal or an abbreviation left as printed no longer cuts a sentence, and "Die Messung dauerte 2 Std. Danach …" is two sentences, as "2 Mio. Euro" stays one.
- More German readings (#230, #231, #233, #250, #264, #265, #358): a unit after "per", "pro" or "je" reads as a word ("pro Std." is "pro Stunde"), "f." after a page number reads "folgende", "p. a." reads "pro Jahr", and legal forms such as "i. S. v." and "i. V. m." are read in full instead of spelled.
- Code blocks are skipped with one notice (#280): "A code block is skipped." ("Ein Codeblock wird übersprungen."), instead of reading code line by line; the player shows the code under the notice, and the new category "Code blocks" switches it off. Code listings in PDFs and EPUBs are found as code blocks.
- A code listing is named by its caption and skipped once (#281, #283): a caption such as "Listing 3: ..." (German "Listing" or "Quelltext") now names the code block next to it, so the voice says "Listing 3 is skipped." instead of "A code block is skipped.", and a listing that runs over a page break in a PDF is one code block with one notice, not two.
- The player shows a PDF's code with its indentation (#282): the lines of a code listing are indented as the page prints them (the arguments of a call four spaces in, for example), measured from where each line starts on its page; the listening script and the audiobook are unchanged.
- Alphanumeric citation keys are read as citations (#254) when the reference list prints them as its entry labels: "[MH17]", "[Knu84]" or "[GKL+19]" are then left out as an aside, or read "reference MH17" where the sentence needs them. Without such a list, and for look-alikes such as "PM10", the bracket stays as printed. A reference list printed without a heading is left out too, when its entries count up from "[1]" to the end of the document (#92).
- PDFs are read in a separate process with limits (#185, #28): a damaged or hostile PDF can no longer take all memory or hang the app. The reader stops above 1 GB, each step (opening, each page, the outline) may take 60 seconds, and a page with more than 100,000 drawings and pictures, or a file with more than 500,000, is refused with a clear message. A reader that cannot start says so, and its start-up does not count against the first step (D-616).
- The player shows figures, tables and formulas where their notice is read (#293): in a PDF, the notice box holds a picture of that part of the page, rendered on your computer in the PDF reader's own limited process and kept in the project's folder (at most 64 MB, removed with the project); in an EPUB, the picture the book holds (JPEG or PNG). Each picture carries the file's alternative text, else its caption, else the notice. The text stays the page to read and steer: a picture is no stop for the keys, and a click on it plays from the notice. Markdown pictures and books opened with `sci2audio listen` show none yet (D-771).

### Changed since 1.0.0

- Each document's audiobook goes into a folder of its own (#469, #552; D-749, D-750): in the audiobook folder you chose (by default Documents/sci2audio), a document's chapters, M4B, read-along and subtitle files go into a folder named after it, such as "paper"; a name already taken gets "paper (2)". sci2audio records in the document's `project.json` which files it wrote there, with their size and checksum, so it can later tell them from files you put there or changed. Its other data stays in sci2audio's own data folder; documents opened in an earlier version move there once, on the first start (#532).
- Removing a document from the library deletes its audiobook files too, after a warning (#470, #569; D-751, D-754): the box names the folder and how many files go, and "Keep the audiobook files" keeps them all. Only files sci2audio wrote into the document's own folder and that are unchanged since are deleted, and the folder goes only once nothing else is in it; a file you put there or changed, a link, and an audiobook made before each document had its own folder are never deleted, and the message after the removal says where files stayed.

- An EPUB's publisher pages are not chosen by default (#190): its imprint, colophon, copyright page, table of contents or index (tagged as such in the file) are left out of the chapters read, as the reference list is; you can choose them again. The title page, preface, chapters, epilogue and endnotes stay chosen. In The Time Machine, Imprint, Colophon and Uncopyright are left out. The document page's chapter list says why ("publisher's page, not read by default"), and the report JSON marks such a chapter with `"publisher": true` (#376).
- CI no longer runs when a label is added to a pull request: each label used to start a new run that cancelled the run of the same commit and left a red "CI passed" check on it (#360). The label `ci:full` now starts one run by hand on the PR's branch, on Linux, macOS and Windows, which no later run cancels. "CI passed" still fails whenever a job it needs was cancelled, skipped or failed (D-620).

### Fixed since 1.0.0

- A fraction printed inside a line of running text is read in its line (#322): its denominator, which a PDF can list after the rest of the line, no longer starts a paragraph of its own after it, and each numerator is read just before its denominator. A piece only counts as a denominator when it starts under its bar and the bar lies inside the line; a table's rule under its header row, or a word beside a brace, does not.
- Pages with very many drawings lay out quickly (#354): a page of 100,000 small rectangles, the most a page may hold, took about 40 s to lay out and now takes about 3 s, and a page of many separate marks no longer slows down with each mark; the figures found are the same.
- Small lines at the top of a page, and small caption lines at the foot, are read unless they really are running heads (#156): a continued table header or an "Algorithm 1" caption set smaller than the text at the top of a page is no longer dropped from the listening script; small running heads and footers on most pages are still left out.
- EPUB and Markdown files with broken markup read the same on every Python version: sci2audio now brings its own copy of Python's HTML parser, whose handling of broken markup had changed in Python's security releases (#175, D-777).
- A picture in an indented (pretty-printed) EPUB paragraph is placed before the paragraph's text, as a browser shows it, not after it, and a link to the place just before the picture leads to the picture (#328, D-777).
- EPUB and Markdown files can no longer make sci2audio work for minutes or take gigabytes of memory: a book holds at most 2,000,000 tags, comments and declarations, one tag at most 1,000,000 characters, a paragraph (and a picture's SVG title or a table of contents entry) at most 4,000,000 characters, and a Markdown paragraph or block between blank lines at most 4,000,000 characters; a file past a limit is refused with a message that names it (#329, D-777, D-783). A table of contents past one of these limits is left out and the book is read without it.
- A Markdown image's description is read as its text only: since markdown-it-py 4.3 it kept HTML tags such as `<b>` and line breaks, which the figure notice would have read aloud (#602).
- A list of citation brackets such as "[1], [2] and [3]" is read as one citation, subject citations in nested brackets keep every name, and "and" before a removed link at the end of a list goes with it (#414, #415, #402).
- "Make the audiobook" on a document page opened just as its analysis ends waits for the finished analysis (#299): such a page showed the report and the button while it still followed the analysis, and the analysis's end reloaded it in the middle of the start, so you stayed on the document page and your choices were not remembered. The button now becomes available once the page has the finished analysis, and the start always goes on to the audiobook's job page.
- The player no longer shows the text of an earlier audiobook (#407): where a new read-along file had the same size and time as the old one (Windows' clock can give two writes the same time), the player kept highlighting the old text. The player now also tells the files apart by their identity, and reads a file changed in the last two seconds afresh.
- German "Abs. 2. Abs. 3" ends its sentence after the first number (#479): a number between the same word twice ("Absatz 2. Absatz 3", "Art. 3. Art. 4") is that word's number, so the voice pauses there as after "Satz 2. Satz 3". A long sentence is no longer cut between the words of a reading (#482), such as "unter anderem", "3 Komma 5 Prozent", "for example" or "less than or equal to", also when the script is read again.
- An edit that removes an invisible character no longer quotes as empty (#207): the report and the document page show a zero-width space, a soft hyphen or another invisible format character as its code point, "⟨U+200B⟩", so "“” → left out" now reads "“⟨U+200B⟩” → left out".
- German brackets of a season, a term or a noun before a year stay in the text (#483): "(Sommer 2019)", "(Wintersemester 2019)" or "(Ausgabe 2018)" were removed as if they were citations; now they are read as printed. A name that is also a noun, such as "(Koch 2019)", is still left out as a citation, and so is "(Sommer et al. 2019)" or "(vgl. Sommer 2019)".
- German years and times before a date read the same on a second run (#536, #557): "im Jahr 1998. Jahr" keeps "98." as part of the year instead of reading "achtundneunzigstes" on a second run, and "um 13:30 Uhr 3. Mai" reads "13 Uhr 30 dritter Mai", the same reading the date gets without the time before it.
- An arrow printed as two glyphs is read as one arrow (#527): PDF text often gives a long arrow as "←−" or "−→", which the voices said as "left minus" or "minus right", and the "−" before a number was read "minus" ("β ←minus 0"). Now both languages say "left arrow" or "right arrow" ("Linkspfeil", "Rechtspfeil"). A raised "−1" right after a bracket, as in "(I − P)−1", is no longer turned into "minus 1" by sci2audio; the voice still says "minus one" there, since without the raise it may as well be "f(x) minus 1" (#589).
- Raised mass numbers in a paper's title are read (#448): a raised number before an affiliation's first word is taken for an affiliation mark only after the author line (a mark after a name, or a footnote mark after a name, earlier in the title block), so a title such as "¹³CO and C¹⁸O observations" or "Mapping ¹²CO, ¹³CO" keeps its mass numbers, while the marks of the author and affiliation lines still go.
- A title with a character newer than your Mac knows no longer fails (#493): macOS refuses a file name holding a character its own Unicode table does not have yet, which can happen with a brand-new emoji on an older system. Opening such a file, its analysis and its audiobook now keep the name without that character (or "document" when nothing is left) instead of failing; a file already there under that name is never replaced without your choice to replace the audiobook.
- Hidden runs and raised mass numbers no longer change a reading (#445, #449): a hidden run or a page-break marker between a number and its unit, inside a statistic or inside an abbreviation is read as the text without it, on the first run and on a second; a number before its unit on the next line reads the unit; and a raised mass number before "K" (potassium-40, "⁴⁰K") is no longer read "40 thousand", while a plain "40K" still is.
- A PDF page with glyph-number text keeps its table, figure and formula notices (#574): on a page whose text comes partly from a font with no Unicode source, next to a captioned table or figure or a numbered formula, the step that reads "Table 2 is skipped." failed, and the document's notices were left out. They are read again.
- Turned PDF pages read as shown (#537, #543): on a page shown turned (`/Rotate`), text, pictures and drawings were placed on the unturned page, outside the page's own box; they now stand where the page shows them, so it reads as an upright page does. A crop box now also cuts off the sheet when the page takes its media box from the page tree, so a scanned spread reads only its own half on each page, and words of a scan's text layer skewed slightly either side of level stay on one line.
- A too-large PDF on a busy Windows machine gets the size message (#485): reading it could stop with a "BrokenPipeError" or "Windows Error 0xe0000008" instead of "reading it needs more than 1 GB of memory".
- Contents pages with their page numbers at the left edge, and page labels from running heads (#529, #535): a table of contents under "Contents", "Table of Contents", "Inhalt" or "Inhaltsverzeichnis" that prints each page number before its entry, as a journal issue does, is found and not read, as one with the numbers at the right edge is. A page number printed in a running head ("PrivacyScore 3") gives its page that printed page number in the report.
- Titles and lists in text files (#466): a short title line and the subtitle under it are two paragraphs, and lines opening with "- ", "* " or "• ", or a run of two or more numbered lines counting up ("1.", "2."), are list items, instead of all running into one sentence. A lone "1." line stays text, as a German date does.
- Resume after Pause goes on where the voice stopped (D-733): when the audiobook replaced an earlier one, Resume stopped at "The audiobook files exist already" and asked again, next to a button that freed the speech cache. Resume now keeps the run's own choice to replace, so it continues with the sentences already spoken. "Replace these files" says that the spoken sentences are kept and no longer offers to free the cache, and "Free the speech cache" now opens a confirm that says what it deletes before it deletes anything.
- The pieces of a long sentence sound like one sentence (#480): the voice can speak only so much at once, so a long sentence is cut at a clause and each piece is spoken alone. Each piece used to keep the voice's own silence before and after it, about 0.6 to 0.8 s at the cut. That silence is now left out at a cut and a short clause pause of 0.25 s takes its place, as at a comma; between whole sentences nothing changes. The read-along file marks a piece that goes on with the sentence before it (`"joins": true`, still version 1, so earlier versions read the file as before). Make an audiobook again to hear it; the spoken sentences are reused from the cache.
- A cut sentence is one sentence on the Listen page (#480): its pieces are marked as one, with one bar in the margin, also in Focus listening; Next and Previous sentence (and the arrow keys) step over it whole, Previous restarts it from its start, and a click plays it from its start. M sets one marker on the whole sentence, whichever piece is being read, and M again removes it; within 1.2 s of a later piece M marks this sentence, not the one before. The marker's tick on the timeline stands at the sentence's start. An audiobook made before this looks and steps as before.
- Citations read the same on a second pass (#305, #306, #308, #309, #291, D-577): a bracket next to or around one that is not read, or one whose link is removed, is now judged on the text without them, as a second pass over the script would. "Lee (Smith, 2019) (2019)" reads "Lee", "(Smith, 2019, https://example.org)" is not read, and "(see (Smith, 2019) (2019))" goes whole. A ";", "," or "and" left at a bracket's edge goes with what was removed, so "(; 2019)", "(see and Lee, 2019)" and "(x,)" are no longer heard (#272, #259). A citation glued between a full stop and a number stays as printed, so the two never join into a decimal. A nest of citations of any depth, such as "(see (see (Smith, 2019) (2019)) (2019))", is decided in one pass, and the work on one paragraph's brackets is capped at a fixed multiple of its length, so a deep nest cannot stall a job; a nest still undecided at the cap stays as printed (D-588, D-599).
- Footnote marks and German closing quotes read the same on a second pass (#315, #316, D-577): in German a sentence that ends in a closing quote ("Er sagte „ja.“ Dann ...") is cut there, so a note marked after it is read after that sentence, not at the end of the paragraph; the single guillemets ›…‹ and ‹…› count too. A footnote mark glued after an abbreviation, a unit or a number's full stop no longer hides it from the abbreviation, number, unit and statistics rules: "bzw.¹" reads "beziehungsweise", "z. B.¹" "zum Beispiel", "e.g.¹" "for example", "5 kg¹" "5 kilograms", and "Abschnitt 2.¹ Dann" no longer "2 Punkt". A mark inside a multi-part abbreviation ("z.¹ B.") still does (#341). With the "Footnotes" category switched off the marks stay and are read as before; text steps learn which categories are switched off from the new `StepContext.switched_off` field (D-595). English sentences are cut as before.
- Numbers read the same on a second pass (#304, #310, #318, D-577): a fraction after a minus sign ("−1/2") is read as a fraction on the first pass too, and "~" before a hyphen broken at a line end reads "about". In German, a date without its year before "1/2" or "1/3" is read ("am dritten April ein halb Tag"), and a range of two dotted dates where one or both have no year is read with "bis" when the first date is read: "3.4.-5.4.2019" is "dritten April bis fünften April 2019", "3.4.2019-5.4." is "dritten April 2019 bis fünften April". A day alone before the dash ("3.–5.4.2019") stays as printed.
- German dates, section numbers and caption labels read the same on a second pass (#334, #349, #249, D-605, D-615): a range of two dotted dates with a spaced en dash, an em dash or a spaced hyphen is read with "bis" and the second date in the dative, as the unspaced forms are: "3.4.2019 – 5.4." reads "dritten April 2019 bis fünften April". A number after the "Punkt" of a section number read aloud ("1 Punkt 2 Punkt 3. Tag") is no ordinal; after the word "Punkt" itself ("Der Punkt 3. Mai") it is, as before. A German notice names a figure or table as its caption reads the label's numbers: "Tabelle 2 Punkt 1 wird übersprungen.", "Abbildung 1 Punkt 2 bis 1 Punkt 4", "Abbildung 3 Komma 1", and a label the caption keeps as printed ("Tabelle 2.1a") stays so.
- Minus signs and powers read the same on a second pass (#336, #340, #210, D-605): a minus sign at a line end with its number on the next line reads "minus" ("−↵5" is "minus 5", "~−↵5" is "about minus 5"). A power whose exponent groups its thousands reads the whole exponent: "10^250 000 000" is "10 to the power of 250,000,000". A power of ten whose minus exponent runs into a caret power ("10−410^2") stays as printed.
- Units and signs read the same on a second pass (#320, #321, #335, D-605): an "x" after "equals", "less than or equal to" or "greater than or equal to" is the variable, as after "=", "≤" and "≥" ("Let f(x) = 4x." reads "equals 4x"); after a bare "less than" or "greater than" it still reads "times", as prose says "less than 2x slower". In German, "resp." joins labels as "bzw." does, so "1 resp. 2 V" reads "1 respektive 2 V", not "2 Volt". A unit after a fraction is left as printed on a second pass too ("3/4 s⁻¹", "17/20 kg").
- Links, citation nests and closing quotes read the same on a second pass (#326, #337, #338, #339, #278, #342, D-605, D-630): a link glued to the next bracket ends at its own closing bracket, so "(see https://x.org)(results)" keeps "(results)"; a join word, ";" or a spaced "/" left at a bracket's start after a removed link goes with it, and a bracket that stays after the link keeps the space before it ("Text (see https://x.org)(more)" reads "Text (more)"). A numeric citation after a removed citation or link is judged where the removal stood: "As shown in (see https://x.org) [12]" reads "As shown in reference 12", and "Ref. (Smith, 2019) [12]" reads "Reference 12". A year shell around a removed citation goes with it, so "((Smith, 2019) 2020) found it." reads "found it.", not "( 2020) found it.", and a nest that is a sentence's subject keeps its first citation's names. In German, an abbreviation before a closing quote keeps its full stop when the next word starts with a capital, so „usw.“ Dann reads „und so weiter.“ Dann and the sentence ends at the quote.
- Text, Markdown and EPUB files too large to read safely are refused with a clear message before they take gigabytes of memory (#174, #158): a text file of more than 500,000 lines, a Markdown file of more than 250,000 lines or 500,000 marks that can start markup (such as `*`, `_`, `` ` ``, `[`, `<`), and a book of more than 1,000,000 lines and pieces of text. Real books are far below these limits. Children of an element with many tags now share one copy of them, so such a chapter takes a tenth of the memory. An EPUB cover whose header asks for more than 10,000 pixels on a side or 25 megapixels is left out, as a cover over 20 MB already is, because decoding it could cost 2 GB in each run that opens it (#165) (D-579).
- For plugin authors: `sci2audio.testing.rebuilt_from_script`, which rebuilds a document from a first run's script for a second-run check, keeps a label a step rewrote, as the script reads it ("Abb. 1" spelled out becomes "Abbildung 1"), instead of dropping it; so a second run names the figure as the first did, and the second-run check now covers every corpus paper (#324, D-578). A label whose words were all removed still goes.
- A language tag as files often write it is read as the language it names (#237): "en_US" counts as en-US, "eng", "deu" and "ger" as en and de, and "und", "zxx", "mul", "mis" or a value that is no tag (such as "x-default") as no stated language, so the text's language is guessed. Before, "en_US" was taken as a language of its own and kept a German text from being read in German (D-513 to D-515).
- A grant or award number in brackets is not read (#285): a bracket that holds only codes with five digits or more, such as "(0801700)" or "(DMS-1912345)", goes with a marked edit instead of being read as a long number.
- The read-along shows a word joined at a line end without its hyphen (#286): "con-tributing" shows as "contributing", as the voice says it; a hyphen that stays, as in "COVID-19", shows as printed.
- An inline fraction reads its numerator and denominator apart (#202): a fraction bar drawn between them keeps the space PDFium gives, so "µB equals eℏ 2me" no longer runs them into one word.
- German texts read the same on a second pass (#253, #266, #269, #271, #303): rare numbers, an aside of decimal intervals, a decimal before a glued percent sign, a nested citation and a dotted date glued to a dash no longer read differently when the script is read again.
- A deep nest of brackets costs again what it did before the bracketed-identifier rule (#313).
- The job page's buttons wait for their click handlers (#177): "Replace these files", "Free the speech cache", "again" and "Cancel" are drawn disabled until the page's script runs, so an early click is never lost.

### Development

- macOS and Windows tests run on pushes to `main` and `release/*`, by hand, and on a pull request labelled `ci:full`; every pull request runs on Linux (D-580).
- The mutation run copies the scripts and README the tests read and fails when it breaks; tests pin the text-step behaviour it found unpinned (#80).
- Text-step and extraction timing tests compare against a baseline run, the text-step ones on CPU time, so a busy runner does not decide them (#274, #276, #294, #298).
- The pasted-text browser test waits until the document page has stopped reloading before its accessibility check, and is no longer quarantined (#365).

## [1.0.0] - 2026-11-14

The first release. sci2audio turns a scientific text (PDF, EPUB, Markdown or plain text, in English) into a faithful audiobook on your own computer: a listening script with every change marked and explained, MP3 files per chapter and an M4B with chapters, and a read-along player that highlights the original text. Everything runs offline after one voice download you start yourself.

### Added

#### Reading files

- PDF extraction (#23): records each page's text lines with font, size, bold, italic and position, its pictures and drawings, and the file's metadata as `Content`, deciding nothing (D-63, D-65); damaged, empty and password-protected files are refused with a clear message.
- Bold and italic from CM-Super and EC font names (#45), the T1 Computer Modern of most LaTeX papers, read from the cut in the name (`SFBX1095`, `SFTI1095`) as the cm-super font files define it.
- Outline in `Content` (#24, part 1): `Content.outline` keeps the file's own outline (PDF bookmarks, later an EPUB's table of contents) as `OutlineEntry`s with title as stored, level and target page, in the file's order, as a hint for headings (D-262 to D-266).
- PDF bookmarks (#24, part 2): PDF extraction records the file's bookmarks in `Content.outline`, in the file's order with their levels and target pages, titles exactly as stored; a GoTo action counts as a target, and a damaged outline gives what could be read without failing the file (D-266 to D-268).
- Content without positions (#73, part 1): `Page.order` keeps the stored order of lines and pictures where items have no boxes (EPUB, Markdown), `Picture.ref` where the file stores an image, and `OutlineEntry.item` the item an outline entry's anchor points at; all empty by default, so PDF content is unchanged (D-309 to D-311).
- EPUB extraction (#73, part 2, IN-02): each spine document becomes a page, each block element a text line with its markup as tags (element names, ids, `epub:type`, roles, language, links resolved to the item they point at), bold and italic from the HTML default rendering, pictures with their place, path and alternative text, the table of contents (navigation document or NCX) as the outline, and the package's title, authors, date, identifier and language, with the standard library only (D-304 to D-312). Damaged, encrypted, DRM-protected and oversized EPUBs are refused with a clear message (D-315). Cover images for the audiobook (OU-01): the cover an EPUB declares, or a PDF's first page as a PNG (D-313).
- Markdown and plain text (#74, IN-03): Markdown is read as CommonMark with tables, strikethrough, footnotes, dollar maths and front matter, through the same page reader as EPUB; a text file's encoding is guessed and `Source` names how its bytes were read (D-337 to D-352). Broken, oversized and binary files are refused with a clear message.
- Hostile and broken PDFs (#5, IN-01): golden files for the corpus papers and a set of broken files; scanned pages without a text layer, files cut short, locked files and files built to exhaust memory or time are refused with a message that says why, inside item and time limits (D-393 to D-404, D-419).

#### Layout: reading order, blocks and sections

- Layout (#21, IN-01): a new pipeline stage turns the extracted `Content` into a `Document` in reading order (D-63, D-67). Page furniture (running heads, page numbers, footers, line numbers, side stamps, a printed table of contents, a sidebar) is found and kept apart with its role, and each page's printed page number is kept as its label (#31). Columns are found band by band and read one after the other. Lines split by extraction are joined again, and paragraphs continue across columns and pages (#27).
- Block kinds and sections (#21): headings with their levels and printed numbers, and the section tree; footnotes with their marks, one block per note (#37); captions with their labels and list items with their markers; tables, figures and algorithms as placeholders their captions name (#38, #51); display formulas as placeholders with their printed numbers, a formula across both columns read once (#34).
- Outline as a heading hint (#24, part 3): layout uses the file's outline after the font rules: an entry adds a heading the font rules missed when exactly one paragraph on its page has its title as its whole text, and never removes a heading or changes its level; a single top entry naming the document is skipped (D-270 to D-272).
- A space between line pieces only where the page prints one (#36): a footnote mark, subscript or stacked script no longer reads as a word of its own.
- Running heads (#33): a body-size line at the top or bottom of two pages is a running head only when its exact text repeats on most pages, so "Algorithm 1" or a repeated table header stays in the text.
- Loose rules and marks (#58, #123, #163): a rule or small mark drawn inside a line stays in that line's block and no longer cuts its paragraph; a drawing on an algorithm caption's line stays with that caption.
- A heading with a rule drawn under it across the text width is a level-1 heading (#48).
- Documents without positions (#75, IN-02, IN-03): EPUB, Markdown and text are read from their tags (headings, paragraphs, lists, tables, figures, notes), not with the PDF rules; any EPUB navigation is furniture (D-405 to D-418, D-429). Blocks stay in page order after a paragraph is cut (#196).

#### Text rules: what the listener hears

- Text-step interface (#63, PE-10): text steps propose marked edits (remove, replace, pause, ask) with a reason, and the runner applies them in a fixed order; nothing rewrites text silently and nothing summarises (D-57). Every rule can be switched off by its category. The listening script is cut into utterances the voice can speak, keeping each one's place in the original text for read-along.
- Furniture, formulas, tables, figures, footnotes and the reference list (#64): page furniture is left out; formulas, tables and figures get a short spoken notice that names them; footnotes are read where their mark stands, as "Footnote 1." and its text; the reference list is left out by default.
- Characters and hyphenation (#65, IN-04): ligatures, mathematical letters and digits, soft hyphens and stray accents read as plain letters; a word hyphenated at a line end is joined again by one written rule, checked on every line-end hyphen of the corpus papers (TP-02).
- Citations, URLs, DOIs and e-mail addresses (#66): numbered and author-year citations, links, DOIs, arXiv numbers and e-mail addresses are left out with a marked edit, and the sentence around them still reads (D-167 to D-176). Footnote marks in EPUB and Markdown are tied to their notes by link tags (#189).
- Abbreviations, symbols and units (#68): read as words only where the voice would read them wrong ("e.g.", "Fig.", "mg/kg", "m²"), measured on the voice itself first (D-227 to D-243).
- Numbers, dates and statistics (#67): comparison operators, ± and minus signs, ranges, counts, powers of ten, test statistics with their degrees of freedom, R² and χ², confidence intervals and odds ratios read as the voice should; ordinary numbers, years and dates are left to the voice, which reads them well (D-176 to D-190).
- An abbreviation glued to a bracket no longer ends a sentence (#91).
- Reading rules sharpened in review (#109, #110, #145, #151, #159, #160): a URL cut at a line end no longer swallows an ordinary word on the next line ("and", "the"); a name with "the", "a" or "an" before it keeps its year in brackets ("the Olympics (2016)"); a bracket that holds only a citation and its lead words goes whole ("(See Smith (2019).)"); confidence intervals joined by "and", "or" or a comma are all read as intervals; units glued to a number or behind characters that are not spoken are read on the first run; an accent set apart from its letter and a size such as "5 x86K" read the same on every run.
- First German rules, ahead of v1.1 (#96, #221): German line-end hyphens (suspended hyphens before "und", "oder" and the like stay; split words are joined) and German reference-list titles ("Literatur", "Quellen", "Bibliographie" and others) when the job's language is German.

#### Voice

- Kokoro English voice (#18): the voice plugin contract and Kokoro plugin copied from Abogen (MIT, D-52) on PyTorch (D-48), 28 English voices with speed and a preview sample, 16-bit mono WAV files for the output stage, and one user-started download of everything needed offline (model, voices, spaCy English model), pinned by checksum and safe to interrupt (D-47, VA-03, VA-04). Conformance suite for voices in `sci2audio.testing`; nightly speech-recognition round trip and speed benchmark.
- Speed script and performance budget (#11, VA-02): `scripts/speed.py` measures the voice on the CPU and on the GPU (MPS), `docs/baseline.md` holds the budget, and the nightly run keeps the script working.

#### Audiobook

- Output (#69, OU-01, OU-03): one MP3 per chapter and one M4B with chapter marks, cover, title, authors, language and a label that says the voice is AI-generated; the read-along file ties each sentence to its place in the audio. ffmpeg comes with the `imageio-ffmpeg` package, with an ffmpeg on PATH as a fallback.
- The script job (#70, UC-01, UC-03): a file in, the listening script and a report of every change out, without a voice; chapters are the document's top-level sections, chosen by number. The report numbers chapters from 1, as the interface and the command line do (#104), and shows a line break inside a quoted edit as “↵” (#118).
- The audio job (#71, WI-02, VA-04): a file in, the audiobook out, entirely offline; an interrupted run resumes from its speech cache. The time left is estimated from a cost per spoken chunk fitted on the run (#136, D-380 to D-383).
- EPUB files in the app (#73, part 3, IN-02, OU-01): the script and audio jobs, the command line and the web interface read `.epub` files; the audio job writes the file's cover (an EPUB's declared cover, a PDF's first page) to the working folder and puts it into every MP3 and the M4B. A file without a usable cover, or a cover that cannot be written, gives an audiobook without one, never a failed job (D-313).
- Markdown files, text files and pasted text in the jobs, the command line and the interface (#74).

#### Command line

- Command line (#72, WI-03): `sci2audio script`, `convert` (resumes an interrupted run), `voices` with `voices download` (shows every file, size, licence and host and asks first, VA-03) and `clean`; chapters counted from 1, text-step categories switched with `--on`/`--off`, the settings file read as defaults, documented exit codes, Ctrl-C stops after the current sentence (D-210 to D-226). CI runs `sci2audio script` on a corpus PDF on Linux, macOS and Windows on every PR; a nightly test runs `sci2audio convert` with the real voice, killed and resumed (PE-02).

#### Interface and player

- Local server and job API (#76): `sci2audio ui` serves the interface on 127.0.0.1 only, at a port the system picks, behind a start-up token, with Host, Origin and Sec-Fetch-Site checks against other pages in the browser (D-192 to D-194). A JSON API under `/api/v1` opens files and pasted text, runs the pre-analysis, keeps the settings, lists the voices and starts the voice download only with consent to the exact download shown (D-197 to D-203), with progress as server-sent events. FastAPI's built-in OpenTelemetry is switched off (D-195). Tested with TestClient and Schemathesis (#7).
- The interface (#77, UC-01 to UC-03, AQ-01): a start page to open a file and see the documents opened before; a document page in three steps (check the analysis and its report, choose chapters and what is read, make the audiobook); the voice download with consent to the exact files shown; progress and a time estimate while it works; a job page with the result. Every page works with the keyboard alone and passes axe-core checks, in Chromium, Firefox and WebKit (#8, #205).
- Read-along player (#78, OU-02): a Listen page per document plays the audiobook chapter by chapter and shows the original text as printed, highlighting the sentence being read, scrolling with it until you scroll away, and playing from any sentence you click; skipped formulas, tables and figures show the notice the audiobook reads, printed page numbers mark where pages start, and a line names the synthetic voice. Every control is a button for the keyboard, nothing is announced while it plays, and the files are served only from the folder the audiobook was written to after checking they belong to it (D-294 to D-303).
- English and German interface and the privacy page (#79, AQ-02, AQ-03): every interface string in one table per language with the same keys (`web/strings/en.toml`, `de.toml`); the language comes from a switch on every page (remembered in a cookie), else the browser's language, else English (D-288 to D-292). Spoken words and the app's own messages stay English and are marked as such for screen readers (D-50, D-291). `/privacy` states what stays on the computer, with the download hosts and folders of the running server (D-293).
- Removing a document (#120, AQ-03, WI-02): the start page and each document's page offer “Remove this document”, a disclosure that says what goes (the copy of the file, its analysis and the speech cache, with their size) and what stays (the audiobook, in its folder, and the file you opened); the press of its button removes the document's whole working folder and nothing outside it. `DELETE /api/v1/documents/{id}` answers 409 while a job works on the document, here or in another process, and a removal that fails part-way names what is left and keeps the document listed for another try (D-353 to D-363).

#### Privacy and security

- Nothing leaves your computer: no account, no upload, no telemetry, no crash reports. The only network access is the voice download you start, pinned by checksum. The server binds to 127.0.0.1 only.
- OWASP ZAP baseline scan (#12, AQ-03): `scripts/zap_scan.py` starts the server with the test fakes, walks the main flow in Chromium through ZAP in English and German (open files, analysis, voice download, preview, audiobook, player, every API route, the 401 and 421 answers), lets ZAP crawl it, and fails on any High or Medium alert, on a Low one not accepted with a reason in `scripts/zap/accepted.toml`, and on any route or page language it never saw (D-364 to D-372). It runs in its own workflow on PRs that touch the server, nightly and by hand; the release checklist asks for its last run on `main`.

#### Development

- Project setup (#1): package layout in layers, CI on Linux, macOS and Windows, licence and layer checks, contributor and agent guidelines.
- Testing pipeline (#2, D-58): property-based tests (Hypothesis), golden files (syrupy), security checks (Ruff security rules, pip-audit, zizmor), nightly slow tests and benchmarks, manual mutation testing (mutmut), release checklist and listening-test template.
- Sample corpus and ground truth (#3, #16): seven openly licensed papers and one EPUB with hand-written truth files of what a listener should hear; layout and text steps are measured against them.
- Development and process (no change for users): core data objects for extracted content and the reading document (#17); corpus truth sentences with footnote marks and inline maths (#39); test strategies that build overlapping spans (#47); axe-core waits for the page's stylesheet (#129); the same-day quarantine of flaky tests (D-374) and the fixes that emptied it (#138, #147, #157, #161, #166); layout properties for sections without positions and tagged base levels (#195, #199); review, merge and plan rules for agents in `CLAUDE.md` (D-68 to D-72, D-80).
- The release workflow installs the built package on Linux, macOS and Windows and runs it on a corpus PDF before it publishes to PyPI, then installs the release from PyPI on all three (#80).

[Unreleased]: https://github.com/dubidu22/sci2audio/compare/v1.6.1...HEAD
[1.6.1]: https://github.com/dubidu22/sci2audio/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/dubidu22/sci2audio/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/dubidu22/sci2audio/compare/v1.4.1...v1.5.0
[1.4.1]: https://github.com/dubidu22/sci2audio/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/dubidu22/sci2audio/compare/v1.0.0...v1.4.0
[1.0.0]: https://github.com/dubidu22/sci2audio/releases/tag/v1.0.0
