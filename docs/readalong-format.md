# Read-along file format (version 1)

Written by the output stage (`sci2audio.output`, issue #69) next to the audio files as
`<Book>.readalong.json`. It tells a player when each chunk of the voice is spoken and which
original words it reads, so the player (#78) can highlight the document's own block text
(OU-02, decision Q9). Output owns this format; `sci2audio.output.read_readalong` reads it. The
browser's Listen page (`sci2audio.web.player`) uses it with the audio job's `document.json`.

The file names only audio files that are complete: it is written after them. A run that
writes the book chapter by chapter (#723) rewrites it after each chapter, so while the run
goes on it lists the chapters done so far, in document order, with `m4b` set to `null`; the
times of a chapter never change when a later one is added. A run that replaces earlier
output removes the old file first.

## Example

Shown indented for reading. The file itself is compact JSON in UTF-8, with the keys in this
order.

```json
{
  "format": "sci2audio-readalong",
  "version": 1,
  "sample_rate": 24000,
  "duration": 6.6,
  "m4b": "A Study of Tones.m4b",
  "chapters": [
    {"title": "Introduction", "mp3": "A Study of Tones - 01 Introduction.mp3",
     "start": 0.0, "end": 2.45, "first_chunk": 0}
  ],
  "chunks": [
    {"chapter": 0, "start": 2.0, "end": 2.1, "block": 0, "start_char": 0, "end_char": 5},
    {"chapter": 0, "start": 2.35, "end": 2.45, "block": 0, "start_char": 6, "end_char": 11,
     "joins": true}
  ],
  "pages": [
    {"label": "xii", "block": 0, "start_char": 0}
  ]
}
```

## Fields

| Field | Meaning |
|---|---|
| `format` | Always `"sci2audio-readalong"`. |
| `version` | `1`. A reader refuses any version it does not know. |
| `sample_rate` | Sample rate of the audio in Hz. All times below were exact sample counts before rounding. |
| `duration` | Length of the whole book in seconds (the M4B). |
| `m4b` | File name of the M4B in the same folder, or `null` if no M4B was written. |
| `chapters[]` | One entry per chapter, in order. |
| `chapters[].title` | The chapter title, as given (not the cleaned file name). |
| `chapters[].mp3` | File name of the chapter's MP3 in the same folder, or `null` if no MP3s were written. |
| `chapters[].start`, `end` | Where the chapter starts and ends on the book's timeline, in seconds. A chapter starts with the chapter pause, so its first chunk starts a little later. |
| `chapters[].first_chunk` | Index into `chunks` of the chapter's first chunk. |
| `chunks[]` | One entry per chunk of the voice, in the order spoken. |
| `chunks[].chapter` | Index into `chapters`. |
| `chunks[].start`, `end` | When the chunk's speech starts and ends on the book's timeline, in seconds. The pause before a chunk belongs to no chunk. |
| `chunks[].block`, `start_char`, `end_char` | The original text the chunk reads: block index in the document, and the character offsets `[start_char, end_char)` in that block's text (a core `Span`). |
| `chunks[].joins` | Optional, added by #480 (after v1.1). `true` when the chunk goes on with the sentence of the chunk before it: the voice can speak only so much text at once, so a long sentence is cut at a clause, and each piece after the first is its own chunk. Left out when `false`; a file without it (made by an earlier sci2audio) means no chunk joins. A player can show the joined chunks as one sentence. It is never set on a chapter's first chunk and only joins a chunk to the one before it in the same block; a reader treats any other `joins` as false. |

| `pages[]` | Optional, added by #135 (after v1.5). Where each printed page starts that the source file marks in its text (an EPUB's page markers), in reading order: the whole document's, also while the book is written chapter by chapter. Left out when the file marks none (every PDF, Markdown and text file, and an EPUB without page markers). |
| `pages[].label` | The page as printed, never changed into a number: `"xii"`, `"47"`. |
| `pages[].block`, `start_char` | The place of the page's first character: block index in the document and the character offset in that block's text, as a chunk's `block` and `start_char`. A chunk is on the last page that starts at or before its own start; a chunk before the first entry is on a page the file does not name. |

## Times

- Times are in seconds, rounded to 3 decimals (1 ms).
- They count on the M4B's timeline. Inside a chapter's MP3, the time of a chunk is `chunk.start - chapter.start`.
- They assume the player decodes without a gap at the start: the AAC edit list in the M4B and the LAME header in each MP3 are honoured. ffmpeg, browsers and most players do this. A player that ignores them is about 45 ms late.

## Joined chunks

Where a long sentence was cut, the pause before the next piece is the short clause pause
(0.25 s), and the voice's own silence at the end of the first piece and at the start of the
next is left out, so the pieces sound like one sentence. The chunk times are those of the
speech that is kept, so they stay exact.

## Changes

A change that adds a field a reader may ignore keeps version 1. A change that removes a field or changes its meaning gets version 2, and this file is updated in the same pull request.

- #135 (after v1.5): optional `pages[]`. Still version 1: a reader of version 1 ignores the key, and a new reader takes a file without it as a document whose printed pages are not known.
- #480 (after v1.1): optional `chunks[].joins`. Still version 1: a reader of version 1 ignores keys it does not know, and a new reader takes a file without the key as before.
