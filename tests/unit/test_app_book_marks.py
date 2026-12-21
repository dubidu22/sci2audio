"""Chapter marks for figures and tables in the app's whole-book builder (#2476)."""

from __future__ import annotations

import errno
import json
import threading
from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from audio_fakes import FakeVoice
from output_helpers import chapters_of, ffmetadata
from test_web_figures import figure_epub, figure_pdf
from test_web_pane import MARKDOWN
from test_web_player import readalong, record

from sci2audio.app import (
    JobCancelledError,
    JobError,
    JobSettings,
    OutputExistsError,
    build_book,
    find_chapters,
    run_audio_job,
)
from sci2audio.app.audiobook import DOCUMENT_RECORD
from sci2audio.app.book import item_chunk
from sci2audio.app.playable import RECORD, read_record
from sci2audio.core import AudioChunk, BlockKind, Document, Section, Span, to_data
from sci2audio.extraction import read_epub, read_markdown, read_pdf
from sci2audio.layout import build_document
from sci2audio.output import BookKind, Ffmpeg, Pause, Spoken, find_ffmpeg
from sci2audio.testing.documents import make_document
from sci2audio.web.player import build_view

IEEE_TITLE = "Hearing the Outline Numbered Headings in Spoken Papers"
CORPUS_IEEE = (
    Path(__file__).resolve().parents[1] / "corpus" / "papers" / "sci2audio-ieee-sample.pdf"
)


def _make_figured_book(folder: Path, chapters: tuple[int, ...] = (0, 1)) -> Path:
    """Make an audiobook from a Markdown document with a labelled figure, a labelled table,
    an unlabelled figure, a formula, and a second chapter with a labelled figure."""
    # Markdown doesn't automatically attach caption.label for every figure, so we use
    # `figure_pdf()` or write a small synthetic document.json + audio job; here we run a
    # real audio job on `CORPUS_IEEE` or a custom Markdown + patched document.json?
    # Better: use `run_audio_job` on `CORPUS_IEEE` OR build a real job with a document that
    # has exact blocks we want to test!
    path = folder / "in" / "paper.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(CORPUS_IEEE.read_bytes())
    settings = JobSettings(chapters=chapters, output_folder=folder / "out")
    run_audio_job(path, settings, folder / "work", voice=FakeVoice().source())
    return path


def _spoken_from_spans(spans: Sequence[tuple[int, int, int]]) -> tuple[Spoken, ...]:
    return tuple(
        Spoken(
            AudioChunk(Span(block, start, end), f"chunks/00/{'0' * 64}.wav", 0.5), Pause.SENTENCE
        )
        for block, start, end in spans
    )


def _check_agrees_with_pane(document: Document, skipped_silently: bool) -> None:
    """Every placeholder item in `document` gets the exact same chunk from `item_chunk`
    (Decision 4) as from the figures pane's `show_events`."""
    if skipped_silently:
        spans = [
            (n, 0, len(block.text))
            for n, block in enumerate(document.blocks)
            if block.kind is not BlockKind.FURNITURE and not block.is_placeholder
        ]
        played = record(
            chunks=len(spans),
            skipped_silently=frozenset({"tables-and-figures", "formulas", "code"}),
        )
    else:
        spans = [
            (n, 0, len(block.text))
            for n, block in enumerate(document.blocks)
            if block.kind is not BlockKind.FURNITURE
        ]
        played = record(chunks=len(spans))

    chapters = find_chapters(document)
    # Build per-chapter ranges of spans
    ra = readalong(spans)
    # Reconstruct chapters in readalong matching find_chapters
    chapter_starts: list[tuple[int, int]] = []  # (doc_chapter_index, first_chunk)
    for chap in chapters:
        first = next((i for i, (b, _, _) in enumerate(spans) if chap.start <= b < chap.end), None)
        if first is not None:
            chapter_starts.append((chap.index, first))

    view = build_view(document, played, ra)
    pane_chunk_by_block = {
        event.block: event.chunk for event in view.shows if event.reason == "placed"
    }

    for idx, (chap_idx, first) in enumerate(chapter_starts):
        stop = chapter_starts[idx + 1][1] if idx + 1 < len(chapter_starts) else len(spans)
        chap = chapters[chap_idx]
        chap_spoken = _spoken_from_spans(spans[first:stop])
        for b in range(chap.start, chap.end):
            if document.blocks[b].is_placeholder and b in pane_chunk_by_block:
                local_chunk = item_chunk(document, chap, chap_spoken, b)
                assert first + local_chunk == pane_chunk_by_block[b], (
                    f"block {b} ({document.blocks[b].kind}): "
                    f"item_chunk={first + local_chunk} != pane={pane_chunk_by_block[b]}"
                )


@pytest.mark.parametrize("skipped_silently", [False, True], ids=["notices", "silent"])
def test_item_chunk_matches_pane_show_events_on_pane_docs_and_corpus_paper(
    skipped_silently: bool,
) -> None:
    docs = [
        build_document(read_pdf(figure_pdf(), "paper.pdf")),
        build_document(read_epub(figure_epub(), "book.epub")),
        build_document(read_markdown(MARKDOWN, "notes.md")),
        build_document(read_pdf(CORPUS_IEEE.read_bytes(), CORPUS_IEEE.name)),
    ]
    for document in docs:
        _check_agrees_with_pane(document, skipped_silently)


def test_marks_for_labelled_figure_and_table_only_and_shared_chunk_joins_labels(
    tmp_path: Path,
) -> None:
    """Marks are created for labelled FIGURE and TABLE blocks in included chapters only;
    formulas, unlabelled figures, items in excluded chapters, and items at chunk 0 get none;
    two items at one chunk share one mark with both labels."""
    # Build a synthetic document with:
    # Chapter 0 ("Methods"):
    #   block 0: heading "Methods" (chunk 0)
    #   block 1: paragraph "Intro." (chunk 1)
    #   block 2: figure (labelled "Fig. 1") -> skipped silently (no chunk)
    #   block 3: caption describing 2, label "Fig. 1" (no chunk)
    #   block 4: table (labelled "TABLE II") -> skipped silently (no chunk)
    #   block 5: caption describing 4, label "TABLE II" (no chunk)
    #   block 6: paragraph "After both." (chunk 2) -> both Fig. 1 and TABLE II land on chunk 2!
    #   block 7: formula "E = mc^2" (label "(1)") -> chunk 3 (no mark: formula)
    #   block 8: figure (unlabelled) -> chunk 4 (no mark: no label)
    #   block 9: figure (labelled "Fig. 3") -> chunk 5 (gets its own mark)
    #   block 10: caption describing 9, label "Fig. 3"
    # Chapter 1 ("Excluded"):
    #   block 11: heading "Excluded"
    #   block 12: figure (labelled "Fig. 4")
    #   block 13: caption describing 12, label "Fig. 4"
    # Run a real audio job on a plain Markdown first to get valid chunks/work folder,
    # then test `build_book` on a real job whose document.json + spoken match.
    # Even cleaner: run a real audio job on `CORPUS_IEEE` with chapters (0, 1) and check
    # its real marks, AND test the exact synthetic cases by running `build_book` on a
    # prepared work folder!
    from sci2audio.app.book import _chapter_marks

    doc = make_document(
        [
            ("heading", "Methods"),
            ("paragraph", "Intro."),
            ("figure", "Fig 1"),
            ("caption", "Fig. 1: First."),
            ("table", "a b"),
            ("caption", "TABLE II: Second."),
            ("paragraph", "After both."),
            ("formula", "E = mc^2 (1)"),
            ("figure", "Unlabelled"),
            ("figure", "Fig 3"),
            ("caption", "Fig. 3: Third."),
            ("heading", "Excluded"),
            ("figure", "Fig 4"),
            ("caption", "Fig. 4: Fourth."),
        ],
        sections=[Section("Methods", 1, 0, 11), Section("Excluded", 1, 11, 14)],
    )
    # Attach labels and describes on captions
    blocks = list(doc.blocks)
    blocks[3] = replace(blocks[3], describes=2, label="Fig. 1")
    blocks[5] = replace(blocks[5], describes=4, label="TABLE II")
    blocks[7] = replace(blocks[7], label="(1)")
    blocks[10] = replace(blocks[10], describes=9, label="Fig. 3")
    blocks[13] = replace(blocks[13], describes=12, label="Fig. 4")
    doc = replace(doc, blocks=tuple(blocks))

    chapters = find_chapters(doc)
    # Chunks in chapter 0: blocks 0, 1, 6, 7, 8, 9 (blocks 2 and 4 are skipped silently)
    chap0_spoken = _spoken_from_spans(
        [
            (0, 0, len(doc.blocks[0].text)),  # chunk 0
            (1, 0, len(doc.blocks[1].text)),  # chunk 1
            (6, 0, len(doc.blocks[6].text)),  # chunk 2 (Fig. 1 and TABLE II both land here)
            (7, 0, len(doc.blocks[7].text)),  # chunk 3 (formula)
            (8, 0, len(doc.blocks[8].text)),  # chunk 4 (unlabelled figure)
            (9, 0, len(doc.blocks[9].text)),  # chunk 5 (Fig. 3)
        ]
    )
    marks, count = _chapter_marks(doc, chapters[0], "Methods", chap0_spoken)
    assert count == 3
    assert [(m.title, m.chunk) for m in marks] == [
        ("Fig. 1, TABLE II · Methods", 2),
        ("Fig. 3 · Methods", 5),
    ]

    # An item at chunk 0 gets no mark
    doc_first = make_document(
        [("figure", "Fig 1"), ("caption", "Fig. 1: At start."), ("paragraph", "Text.")],
    )
    b0 = list(doc_first.blocks)
    b0[1] = replace(b0[1], describes=0, label="Fig. 1")
    doc_first = replace(doc_first, blocks=tuple(b0))
    first_spoken = _spoken_from_spans([(0, 0, 5), (2, 0, 5)])
    marks0, count0 = _chapter_marks(doc_first, find_chapters(doc_first)[0], "Intro", first_spoken)
    assert marks0 == ()
    assert count0 == 0


def test_build_book_with_figure_marks_reuse_side_by_side_and_rebuild_on_chapter_add(
    tmp_path: Path,
) -> None:
    _make_figured_book(tmp_path, chapters=(0, 1, 2))
    # Plain build first
    plain = build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B)
    assert plain.path.name == f"{IEEE_TITLE}.m4b"
    assert plain.figure_marks == 0

    # With figure_marks=True: creates `<book> (figures).m4b` side by side with plain
    marked = build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B, figure_marks=True)
    assert marked.path.name == f"{IEEE_TITLE} (figures).m4b"
    assert not marked.reused
    assert marked.figure_marks > 0
    assert plain.path.is_file()
    assert marked.path.is_file()
    assert any("·" in title for _, _, title in chapters_of(ffmetadata(marked.path)))

    # Second build with figure_marks=True reuses it
    stamp = marked.path.stat().st_mtime_ns
    again = build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B, figure_marks=True)
    assert again.reused
    assert again.path == marked.path
    assert again.figure_marks == marked.figure_marks
    assert again.path.stat().st_mtime_ns == stamp

    # Plain build still reuses the plain file
    plain_again = build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B)
    assert plain_again.reused
    assert plain_again.path == plain.path

    # Adding another chapter rebuilds the figures file
    before = marked.path.read_bytes()
    _make_figured_book(tmp_path, chapters=(3,))
    rebuilt = build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B, figure_marks=True)
    assert not rebuilt.reused
    assert rebuilt.path == marked.path
    assert rebuilt.path.read_bytes() != before


def test_mp3_with_figure_marks_raises_value_error(tmp_path: Path) -> None:
    _make_figured_book(tmp_path, chapters=(0,))
    with pytest.raises(ValueError, match="M4B"):
        build_book(tmp_path / "work", tmp_path / "out", BookKind.MP3, figure_marks=True)


def test_document_with_nothing_to_mark_gives_plain_m4b(tmp_path: Path) -> None:
    path = tmp_path / "in" / "plain.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# One\n\nJust words.\n", encoding="utf-8", newline="\n")
    settings = JobSettings(output_folder=tmp_path / "out")
    run_audio_job(path, settings, tmp_path / "work", voice=FakeVoice().source())

    built = build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B, figure_marks=True)
    assert built.path.name == "plain.m4b"
    assert built.figure_marks == 0
    assert not built.reused

    # Calling again reuses the plain file
    again = build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B, figure_marks=True)
    assert again.reused
    assert again.path == built.path
    assert again.figure_marks == 0


def test_missing_or_foreign_document_json_raises_decision_11_error(tmp_path: Path) -> None:
    _make_figured_book(tmp_path, chapters=(0, 1))
    doc_path = tmp_path / "work" / DOCUMENT_RECORD

    # Foreign document.json (too short for chunk spans)
    tiny = make_document([("paragraph", "x")])
    doc_path.write_text(json.dumps(to_data(tiny)), encoding="utf-8")
    with pytest.raises(
        JobError, match="the text of this audiobook cannot be read; download it without the figures"
    ):
        build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B, figure_marks=True)
    assert not list((tmp_path / "out").glob("*.m4b"))

    # Missing document.json
    doc_path.unlink()
    with pytest.raises(
        JobError, match="the text of this audiobook cannot be read; download it without the figures"
    ):
        build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B, figure_marks=True)
    assert not list((tmp_path / "out").glob("*.m4b"))


def test_chapters_json_without_figures_field_reads_and_plain_omits_it(tmp_path: Path) -> None:
    _make_figured_book(tmp_path, chapters=(0,))
    build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B)
    raw = json.loads((tmp_path / "work" / RECORD).read_text(encoding="utf-8"))
    assert "figures" not in raw["built"][0]
    record = read_record(tmp_path / "work")
    assert record is not None
    assert record.built[0].figures == ""


class _FullDisk(Ffmpeg):
    def run(self, args: Sequence[str], feed: Iterable[bytes] = ()) -> str:
        for _ in feed:
            break
        Path(args[-1]).write_bytes(b"half")
        raise OSError(errno.ENOSPC, "No space left on device", args[-1])


def test_faults_cancel_and_full_disk_leave_earlier_files_untouched(tmp_path: Path) -> None:
    _make_figured_book(tmp_path, chapters=(0, 1, 2))
    plain = build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B)
    plain_bytes = plain.path.read_bytes()

    # Cancel midway
    cancel = threading.Event()
    with pytest.raises(JobCancelledError):
        build_book(
            tmp_path / "work",
            tmp_path / "out",
            BookKind.M4B,
            figure_marks=True,
            progress=lambda _: cancel.set(),
            cancel=cancel,
        )
    assert sorted(p.name for p in (tmp_path / "out").glob("*.m4b")) == [f"{IEEE_TITLE}.m4b"]
    assert plain.path.read_bytes() == plain_bytes

    # Full disk
    with pytest.raises(JobError, match="No space left on device"):
        build_book(
            tmp_path / "work",
            tmp_path / "out",
            BookKind.M4B,
            figure_marks=True,
            ffmpeg=_FullDisk(find_ffmpeg()),
        )
    assert sorted(p.name for p in (tmp_path / "out").glob("*.m4b")) == [f"{IEEE_TITLE}.m4b"]
    assert plain.path.read_bytes() == plain_bytes


def test_foreign_figures_file_is_refused(tmp_path: Path) -> None:
    _make_figured_book(tmp_path, chapters=(0, 1, 2))
    theirs = tmp_path / "out" / f"{IEEE_TITLE} (figures).m4b"
    theirs.write_bytes(b"someone else's file")
    with pytest.raises(OutputExistsError, match="not made from this project"):
        build_book(tmp_path / "work", tmp_path / "out", BookKind.M4B, figure_marks=True)
    assert theirs.read_bytes() == b"someone else's file"
