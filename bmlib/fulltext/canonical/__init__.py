# bmlib — shared library for biomedical literature tools
# Copyright (C) 2024-2026 Dr Horst Herb
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""One canonical text per paper, from JATS, Markdown, plain text, a PDF or HTML, and its chunks.

See :mod:`bmlib.fulltext.canonical.model` for the layout and the offset unit.
"""

from bmlib.fulltext.canonical.assess import (
    MIN_BODY_WORDS,
    UNSPACED_SCRIPT_RANGES,
    FullTextAssessment,
    assess_full_text,
    count_words,
    is_unspaced_script,
)
from bmlib.fulltext.canonical.chunk import (
    ABBREVIATIONS,
    CHUNKER_VERSION,
    DEFAULT_MAX_CHARS,
    DEFAULT_OVERLAP_CHARS,
    Chunk,
    chunk_canonical,
    is_abbreviation,
    sentence_spans,
)
from bmlib.fulltext.canonical.html import (
    HTML_CANONICAL_VERSION,
    HTML_MAX_TAGS,
    HTML_PARSE_CHUNK,
    HTML_PARSE_MAX_BYTES,
    HTML_PARSE_SECONDS,
    HtmlPageTooLargeError,
    HtmlParseMemoryError,
    HtmlParseTimeoutError,
    canonical_from_html,
)
from bmlib.fulltext.canonical.jats import (
    JATS_CANONICAL_VERSION,
    canonical_from_jats,
    strip_links,
)
from bmlib.fulltext.canonical.markdown import (
    MARKDOWN_VERSION,
    canonical_from_markdown,
    strip_inline,
)
from bmlib.fulltext.canonical.model import (
    BLOCK_SEPARATOR,
    CELL_SEPARATOR,
    TOP_LEVEL,
    BlockDraft,
    BlockKind,
    CanonicalBlock,
    CanonicalSection,
    CanonicalText,
    SectionDraft,
    SourceFormat,
    TextSpan,
    assemble,
    is_white_space,
    normalise_whitespace,
)
from bmlib.fulltext.canonical.pdf import (
    PDF_CANONICAL_VERSION,
    canonical_from_segmented,
    join_soft_hyphens,
)
from bmlib.fulltext.canonical.plain import (
    PLAIN_TEXT_VERSION,
    canonical_from_plain_text,
    split_lines,
    split_paragraphs,
)

__all__ = [
    "ABBREVIATIONS",
    "BLOCK_SEPARATOR",
    "CELL_SEPARATOR",
    "CHUNKER_VERSION",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_OVERLAP_CHARS",
    "HTML_CANONICAL_VERSION",
    "HTML_MAX_TAGS",
    "HTML_PARSE_CHUNK",
    "HTML_PARSE_MAX_BYTES",
    "HTML_PARSE_SECONDS",
    "JATS_CANONICAL_VERSION",
    "MARKDOWN_VERSION",
    "MIN_BODY_WORDS",
    "PDF_CANONICAL_VERSION",
    "PLAIN_TEXT_VERSION",
    "TOP_LEVEL",
    "UNSPACED_SCRIPT_RANGES",
    "BlockDraft",
    "BlockKind",
    "CanonicalBlock",
    "CanonicalSection",
    "CanonicalText",
    "Chunk",
    "FullTextAssessment",
    "HtmlPageTooLargeError",
    "HtmlParseMemoryError",
    "HtmlParseTimeoutError",
    "SectionDraft",
    "SourceFormat",
    "TextSpan",
    "assemble",
    "assess_full_text",
    "canonical_from_html",
    "canonical_from_jats",
    "canonical_from_markdown",
    "canonical_from_plain_text",
    "canonical_from_segmented",
    "chunk_canonical",
    "count_words",
    "is_abbreviation",
    "is_unspaced_script",
    "is_white_space",
    "join_soft_hyphens",
    "normalise_whitespace",
    "sentence_spans",
    "split_lines",
    "split_paragraphs",
    "strip_inline",
    "strip_links",
]
