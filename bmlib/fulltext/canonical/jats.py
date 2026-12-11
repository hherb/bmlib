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

"""A parsed JATS article to canonical text.

Everything :meth:`JATSParser.to_html` shows, apart from the author, journal and
identifier lines (metadata held elsewhere), in the same order: the abstract,
the body with its back matter, funding, figure captions, tables as plain rows,
and references. The headings ``Abstract``, ``Funding``, ``Figures``,
``Tables`` and ``References`` are the labels ``to_html`` already prints for
those modelled fields; no other heading is invented, so prose the document
heads with nothing stays an untitled section.

One addition ``to_html`` does not show: the contributors' roles
(``JATSAuthorInfo.roles``), under ``Author contributions`` after ``Funding``,
one block per contributor with a role, ``‹name›: ‹role›, ‹role›``. PLOS
deposits its CRediT contributions only as ``<role>`` elements, so without them
the text would read as reporting none.

The reader writes a ``[text](#id)`` link for a cross-reference into whatever
field holds it (body, abstract, captions, notes, funding), so every text read
from the article goes through :func:`strip_links`. Only a target starting with
``#`` is a link: ``to_html``'s own pattern takes any ``[x](y)``, which in a
caption or a cell is as often chemistry or an interval (``[Ru(bpy)3](ClO4)``).

A body section with no heading and no prose is a wrapper the layout drops, so
its subsections take its level rather than reading as children of whatever
section precedes it. A reference is printed after its deposited label, so a
body citation ``[12]`` finds reference 12 even where an earlier reference
printed nothing but its label.

A figure and a table are laid out where ``to_html`` puts them, after the body:
:class:`~bmlib.fulltext.models.JATSArticle` keeps exhibits in lists of their
own, not at the point the body cites them.
"""

from __future__ import annotations

import re

from bmlib.fulltext.canonical.model import (
    TOP_LEVEL,
    BlockDraft,
    CanonicalText,
    SectionDraft,
    SourceFormat,
    assemble,
    normalise_whitespace,
)
from bmlib.fulltext.jats_parser import _format_award
from bmlib.fulltext.models import JATSArticle, JATSBodySection

#: Bumped whenever this converter, :func:`assemble` or the JATS reader can lay
#: an article out differently. ``tests/test_renderer_version.py`` pins it
#: beside ``RENDERER_VERSION``, since a reader change can move both.
JATS_CANONICAL_VERSION = 4

#: The labels ``to_html`` prints for the modelled fields that carry no heading.
ABSTRACT_HEADING = "Abstract"
FUNDING_HEADING = "Funding"
#: The heading the contributors' roles are laid out under (not a ``to_html`` label).
AUTHOR_CONTRIBUTIONS_HEADING = "Author contributions"
FIGURES_HEADING = "Figures"
TABLES_HEADING = "Tables"
REFERENCES_HEADING = "References"

#: A cross-reference link as the reader writes it: ``[text](#rid)``, the
#: ``rid`` verbatim (an IDREFS, so it may hold a space but never ``)``).
_XREF_LINK = re.compile(r"\[([^\]]+)\]\(#[^)]*\)")


def strip_links(text: str) -> str:
    """*text* with each ``[text](#id)`` link the reader wrote reduced to its text."""
    return _XREF_LINK.sub(r"\1", text)


def canonical_from_jats(article: JATSArticle) -> CanonicalText:
    """Convert a parsed JATS *article* to its canonical text.

    Order: title; ``Abstract`` with each abstract section beneath it; the body
    sections, nested by level; ``Funding`` (statements, then awards);
    ``Author contributions``, one block per contributor with a role;
    ``Figures`` and ``Tables``, each exhibit a section headed by its label;
    ``References``, one block per reference, its label first.

    A table carries rows only as the reader fills them; a
    :class:`~bmlib.fulltext.models.JATSTableInfo` built by hand with
    ``html_content`` alone lays out as its caption and notes.
    """
    sections: list[SectionDraft] = []
    sub_level = TOP_LEVEL + 1

    def para(text: str) -> BlockDraft:
        return BlockDraft.paragraph(strip_links(text))

    if article.abstract_sections:
        sections.append(SectionDraft(ABSTRACT_HEADING, TOP_LEVEL))
        sections.extend(
            SectionDraft(strip_links(part.title), sub_level, [para(part.content)])
            for part in article.abstract_sections
        )
    for body in article.body_sections:
        sections.extend(_body_sections(body, TOP_LEVEL))
    funding = [para(s) for s in article.funding_statements]
    funding += [para(_format_award(a)) for a in article.funding_awards]
    if funding:
        sections.append(SectionDraft(FUNDING_HEADING, TOP_LEVEL, funding))
    contributions = [
        para(f"{a.full_name}: {', '.join(a.roles)}") for a in article.authors if a.roles
    ]
    if contributions:
        sections.append(SectionDraft(AUTHOR_CONTRIBUTIONS_HEADING, TOP_LEVEL, contributions))
    if article.figures:
        sections.append(SectionDraft(FIGURES_HEADING, TOP_LEVEL))
        for figure in article.figures:
            texts = [figure.caption, *figure.footnotes]
            sections.append(
                SectionDraft(strip_links(figure.label), sub_level, [para(t) for t in texts])
            )
    if article.tables:
        sections.append(SectionDraft(TABLES_HEADING, TOP_LEVEL))
        for table in article.tables:
            rows = [
                BlockDraft.row([strip_links(c) for c in r])
                for r in (*table.header_rows, *table.body_rows)
            ]
            sections.append(
                SectionDraft(
                    strip_links(table.label),
                    sub_level,
                    [para(table.caption), *rows, *(para(f) for f in table.footnotes)],
                )
            )
    if article.references:
        sections.append(
            SectionDraft(
                REFERENCES_HEADING,
                TOP_LEVEL,
                [para(f"{r.label} {r.formatted_citation}") for r in article.references],
            )
        )
    return assemble(
        strip_links(article.title),
        sections,
        SourceFormat.JATS,
        f"{SourceFormat.JATS.value}-{JATS_CANONICAL_VERSION}",
    )


def _body_sections(section: JATSBodySection, level: int) -> list[SectionDraft]:
    """*section* and its subsections, depth first, links stripped.

    A section :func:`assemble` will drop (no heading, no prose) passes its own
    level to its subsections.
    """
    title = strip_links(section.title)
    paragraphs = [strip_links(p) for p in section.paragraphs]
    dropped = not normalise_whitespace(title) and not any(map(normalise_whitespace, paragraphs))
    out = [SectionDraft(title, level, [BlockDraft.paragraph(p) for p in paragraphs])]
    for sub in section.subsections:
        out.extend(_body_sections(sub, level if dropped else level + 1))
    return out
