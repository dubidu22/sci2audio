"""Extraction: record what a PDF, EPUB, Markdown or text file holds as `core.Content` (D-63).

Pipeline stage; may import only ``sci2audio.core``. Extraction decides nothing: reading order,
headings and page furniture are the layout stage's work. A book's cover image is offered
apart from the content, per format (D-313), and so are a PDF page's regions and an EPUB's
pictures, for the player (#293), and an EPUB's formulas as MathML rebuilt from allow-lists
(#2474) and a Markdown file's as the TeX it holds (#2475). `legibility` measures how
readable each page's text is, for the app to decide on (#442).
"""

from sci2audio.extraction.cover import Cover, CoverDropped, DropReason, PictureFile
from sci2audio.extraction.epub import (
    extract_epub,
    extract_epub_cover,
    extract_epub_formulas,
    extract_epub_picture,
    find_epub_cover,
    read_epub,
)
from sci2audio.extraction.errors import ExtractionError, ReadCancelled
from sci2audio.extraction.legibility import PageLegibility, legibility
from sci2audio.extraction.markdown import (
    extract_markdown,
    extract_markdown_formulas,
    markdown_data_pictures,
    read_markdown,
)
from sci2audio.extraction.pdf import (
    Region,
    extract_pdf,
    extract_pdf_cover,
    extract_pdf_regions,
    read_pdf,
    read_pdf_labels,
    region_scale,
)
from sci2audio.extraction.text import extract_text, read_text

__all__ = [
    "Cover",
    "CoverDropped",
    "DropReason",
    "ExtractionError",
    "PageLegibility",
    "PictureFile",
    "ReadCancelled",
    "Region",
    "extract_epub",
    "extract_epub_cover",
    "extract_epub_formulas",
    "extract_epub_picture",
    "extract_markdown",
    "extract_markdown_formulas",
    "extract_pdf",
    "extract_pdf_cover",
    "extract_pdf_regions",
    "extract_text",
    "find_epub_cover",
    "legibility",
    "markdown_data_pictures",
    "read_epub",
    "read_markdown",
    "read_pdf",
    "read_pdf_labels",
    "read_text",
    "region_scale",
]
