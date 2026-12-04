"""The label check for documents (#1547): the rows on which the rules that decide what a
figure's label is disagree. Beside `scripts/settle_check.py`.

    uv run python scripts/label_check.py tests/corpus/papers/acl2023-hardt-ellipsis.pdf
    uv run python scripts/label_check.py --most 40 tests/corpus/papers/*.pdf
    uv run python scripts/label_check.py tests/corpus/label-check/*.pdf

`tests/corpus/label-check/` holds papers kept for this check alone (#1600).

Prints the totals, each pair of rules (rows they disagree on, of the rows both were asked
about) over all the documents and on each page, and every row the rules disagree on, with
its document, page, text and each rule's answer (`sci2audio.testing.labels`). Exit status 1
if the rules disagree on any row.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sci2audio.core import Content
from sci2audio.extraction import extract_epub, extract_markdown, extract_pdf, extract_text
from sci2audio.testing import LabelReport, describe_labels, label_check

READERS = {
    ".pdf": extract_pdf,
    ".epub": extract_epub,
    ".md": extract_markdown,
    ".markdown": extract_markdown,
    ".txt": extract_text,
}


def content_of(path: Path) -> Content:
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        raise SystemExit(f"{path}: not a PDF, EPUB, Markdown or text file")
    return reader(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("documents", nargs="+", type=Path, metavar="DOCUMENT")
    parser.add_argument("--most", type=int, help="list at most this many disagreements")
    args = parser.parse_args()
    reports: dict[str, LabelReport] = {
        path.name: label_check(content_of(path)) for path in args.documents
    }
    print("\n".join(describe_labels(reports, args.most)))
    return 1 if any(report.disagreements for report in reports.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
