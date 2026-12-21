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

"""Deciding whether a PDF's metadata title is the article's title (issue #56).

Real PDFs carry junk in ``/Title`` — ``"Microsoft Word - manuscript.docx"``,
``"untitled"``, a typesetter's job number, the source file's name — and
``SectionSegmenter`` used to return any non-empty value there verbatim, so
junk beat a perfectly good large-font first-page line.

The rule here is not "does this look like junk" but **"does the document
itself say this"**: a junk title has one property every shape of it shares,
whether or not anyone sampled that shape — it is not printed in the document,
and a real title is. A reject-list survives only as a backstop for junk that
*is* printed on page 1, and every member of it was earned from a measured
corpus (``scripts/sample_pdf_metadata_titles.py``,
``tests/data/pdf_metadata_titles.json``). **Run that sampler before changing
it.**

Private, and stdlib-only: nothing outside ``bmlib.fulltext`` has asked for
this, and ``fulltext`` must import on a core install (issue #64).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Mapping
from typing import Any

from bmlib.fulltext._scripts import UNSPACED_SCRIPT_RANGES

logger = logging.getLogger(__name__)


def _class_ranges(ranges: tuple[tuple[int, int], ...]) -> str:
    """*ranges* as the inside of a regex character class."""
    return "".join(f"\\U{low:08x}-\\U{high:08x}" for low, high in ranges)


#: Cyrillic and Hangul (#940), as inclusive code point ranges: their letters
#: and numbers make words as ASCII's do. Hangul is its jamo block alone: NFKD
#: spells every syllable, compatibility jamo and halfwidth jamo as conjoining
#: jamo before the pattern sees it. Rust's ``WORD_SCRIPT_RANGES`` is the same,
#: and the ``normalise/table-*`` cases of ``rust/oracle/titles_cases.json``
#: hold both languages' Unicode tables to one answer for every code point of
#: these ranges and of :data:`_GREEK_RANGE`.
_WORD_SCRIPT_RANGES: tuple[tuple[int, int], ...] = (
    (0x0400, 0x052F),  # Cyrillic, Cyrillic Supplement
    (0x1100, 0x11FF),  # Hangul Jamo
)

#: Greek and Coptic (#940). Its letters make a word only
#: :data:`_GREEK_WORD_MIN_LETTERS` or more together.
_GREEK_RANGE: tuple[int, int] = (0x0370, 0x03FF)

#: Fewer Greek letters than this together are a symbol, not a word.
#:
#: An English title uses Greek letters as symbols (``Pol α``, ``NF-κB``,
#: ``β-Thalassemia``), and the two sides often disagree about them: of the
#: corpus's 325 rows, three ``/Title`` values dropped the letter the page
#: prints and two pages print it from a symbol font, as a private-use code
#: point. All five are accepted while the letter is a separator on both
#: sides, and all five are refused if it is a word. Every one of the corpus's
#: 78 Greek runs (3 in titles, 75 on pages) is a single letter, so the corpus
#: constrains this bound only to be more than 1. 3 rather than 2 is argued,
#: not measured: ``γδ`` and ``αβ`` (T cells) are symbols too.
#:
#: The cost is to Greek itself: a word of one or two letters (``η``, ``με``,
#: ``το``) is dropped, from both sides alike, so it is neither counted nor
#: compared.
_GREEK_WORD_MIN_LETTERS = 3

#: Two characters a PDF's text gives for another (#940), each seen in a real
#: PDF's page 1 beside a record title that spells the character itself.
#: U+2206 INCREMENT is what the Adobe Glyph List calls the glyph ``Delta``, so
#: a Greek page prints ``Διεπιστημονική`` with it (doi:10.56883/aijmt.2011.511;
#: ``Ω`` and ``μ`` arrive as U+2126 and U+00B5, which NFKD already folds).
#: U+318D HANGUL LETTER ARAEA is the interpunct of Korean typesetting
#: (``코호트ㆍ레지스트리``, doi:10.56786/phwr.2022.15.43.2734) where the record
#: has U+00B7; NFKD would make it a jamo and join the two words, so it is a
#: space before NFKD sees it. Written as escapes: neither can be told from its
#: twin in a source file.
_PDF_SPELLINGS = str.maketrans({"\u2206": "\u0394", "\u318d": " "})

# A token: a run of ASCII letters and digits, of the letters and numbers of
# Cyrillic and Hangul, and of Greek words (#940), or one letter or number of a
# script written without spaces (#931), so that a Russian or a Chinese title
# has words to count and to find on page 1. Above the Basic Multilingual Plane
# the range alone decides, as in `bmlib.quality.pico_agent`'s `_WORD_TOKEN`:
# every character assigned there is Han, and Python 3.11's tables lack the
# newest.
_TOKEN_RE = re.compile(
    r"(?:[a-z0-9]"
    rf"|(?![\W_])[{_class_ranges(_WORD_SCRIPT_RANGES)}]"
    rf"|(?:(?![\W_])[{_class_ranges((_GREEK_RANGE,))}]){{{_GREEK_WORD_MIN_LETTERS},}})+"
    rf"|(?![\W_])[{_class_ranges(tuple(r for r in UNSPACED_SCRIPT_RANGES if r[1] <= 0xFFFF))}]"
    rf"|[{_class_ranges(tuple(r for r in UNSPACED_SCRIPT_RANGES if r[0] > 0xFFFF))}]"
)
# A hyphen immediately before a line break is typesetting, not spelling: the
# word continues on the next line. Anchored on the break, so an ordinary
# mid-line hyphen is left alone and `dose-response` stays two tokens.
#
# The four spellings are written as escapes rather than as themselves. Two of
# them — U+00AD SOFT HYPHEN especially — are invisible or near-invisible in a
# source file, and a character class whose members cannot be seen is one a
# later reader deletes as a duplicate of the plain `-`.
_LINE_BREAK_HYPHEN_RE = re.compile(
    "["
    "\u002d"  # HYPHEN-MINUS, the ordinary one
    "\u2010"  # HYPHEN
    "\u2011"  # NON-BREAKING HYPHEN
    "\u00ad"  # SOFT HYPHEN
    "]"
    r"\s*\n\s*"
)


#: A line holding nothing but a number is a line number or a page number.
#:
#: Preprint servers number the lines of a submitted manuscript, and PyMuPDF
#: reports each number as its own line — *between* the lines of the title it
#: sits beside. Joining them into the page text splices digits into the middle
#: of the title, so a metadata title reading "Coordinated leaf hydraulic
#: thresholds maintain virtually null stomatal safety margins…" is not
#: contained in a page reading "…virtually null 1 stomatal safety margins… 2
#: and nutrient induced…", and a perfectly good title is rejected.
#:
#: Measured: this was the *only* wrongly rejected title in 130 matched rows
#: (5 of 164 conclusive ones without it, over #503's redraw), and it is a
#: whole class of document rather than one file. Dropping these
#: lines removes text from the page side of a containment test, and a line
#: that is only a number is not part of any title. Note it does not only
#: remove: excising a line also *joins* what sat either side of it, which is
#: how the wrapped title matches — so it can create a containment the page
#: does not literally print. That is the intended effect here, not a
#: side-effect, but it is the direction to think about when widening this.
#:
#: **The corpus constrains the rule and its ``^`` anchor, and nothing else in
#: it.** Since #503 redrew the ``biorxiv`` rows from ``/pubs`` (325 rows),
#: removing the rule wrongly rejects 5 of 164 conclusive good titles and
#: dropping the ``^`` anchor 2 of 185, each failing ship rule 1 and the 3%
#: bound beside it in ``tests/test_pdf_metadata_titles.py``. Over the 235 rows
#: before it, each failed that bound alone and not the rule — the removal at 1
#: wrong rejection in 115, the ``^`` by rejecting seven truncated rows and so
#: shrinking the conclusive ones to 119 (bound 3.1%). Dropping the ``$`` anchor, and
#: moving the digit bound to 3 or to 9, still change the answer on zero rows,
#: so those rest entirely on the tests in
#: ``TestALineNumberedManuscriptStillCorroborates``; do not read a green
#: corpus run as having checked them. Both bounds are deliberate: 4 digits
#: covers continuous journal pagination, while a longer run alone on a line is
#: an accession or job number whose removal would let a title match a page
#: with its distinguishing token gone.
_LINE_NUMBER_RE = re.compile(r"^[ \t]*\d{1,4}[ \t]*$", re.MULTILINE)


def _page_text_for_matching(page_one_text: str) -> str:
    """Page 1's text with its line numbering removed."""
    return _LINE_NUMBER_RE.sub("", page_one_text)


def normalise(text: str) -> str:
    """Reduce *text* to the form both sides of the corroboration test compare in.

    Line-break hyphenation is closed up first; the text is then decomposed to
    NFKD, its combining marks dropped, lowercased, and reduced to its tokens
    joined by single spaces. A token is a run of ASCII letters and digits, of
    the letters and numbers of Cyrillic and Hangul, and of Greek letters three
    or more together (#940). That absorbs the differences which separate a
    correct metadata title from its printed form — case, the terminal period
    metadata usually drops, en-dash versus hyphen, ligatures, diacritics, and
    the line break a wrapped title carries — while keeping every difference
    that changes what the string says. Three consequences of the fold in
    those scripts: ``й`` reads as ``и`` (as ``é`` reads as ``e``), a final
    ``ς`` reads as ``σ`` (a title set in capitals has no final sigma to tell
    apart), and a Hangul syllable is compared as its jamo. Two characters a
    PDF prints for another are read as the one meant
    (:data:`_PDF_SPELLINGS`).

    A letter or number of a script written without spaces (Han, kana, Thai;
    see :data:`~bmlib.fulltext.canonical.UNSPACED_SCRIPT_RANGES`) is a token
    of its own, so ``"新冠病毒"`` normalises to ``"新 冠 病 毒"`` (#931). Every
    other letter outside ASCII is still a separator: ``ø``, Arabic, Hebrew,
    and a Greek letter alone or in a pair, which is a symbol (``TGF-β``,
    ``γδ``; see :data:`_GREEK_WORD_MIN_LETTERS`).

    Args:
        text: A metadata title, or a page's text with newlines.

    Returns:
        The normalised form, possibly empty when *text* holds no letter or
        number of ASCII or of the scripts above.
    """
    closed = _LINE_BREAK_HYPHEN_RE.sub("", text).translate(_PDF_SPELLINGS)
    decomposed = unicodedata.normalize("NFKD", closed)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(_TOKEN_RE.findall(stripped.lower().replace("ς", "σ")))


#: A title of fewer than this many words is not an article title.
#:
#: **Retained as defence-in-depth, not as a member the corpus currently
#: earns.** It was earned by exactly one row of the first 235 — ``"Nepal
#: Journ"``, a journal name truncated mid-word in a running header, which
#: page 1 really does print — under the membership rule in
#: :func:`looks_like_junk`. Anchored containment now rejects that row on its
#: own (``journ`` is not ``journal``), so re-measured over the corpus this
#: threshold rescues **nothing** corroboration does not already reject, and it
#: would not ship today under the rule that first admitted it. Re-checked over
#: the 325 rows of #503's redraw: it matches 30 junk titles (27 bare job
#: numbers, ``"Tagged Pdf"``, ``"Nepal Journ"``, ``"Layout 1"``) and still
#: rescues none.
#:
#: What it still covers, and anchoring does not: a short but *complete* junk
#: string that page 1 genuinely prints — a footer reading ``"Layout 1"``.
#: Anchoring only catches junk cut mid-token. The corpus shows no such row, so
#: that cover is argued rather than measured; it is stated here so the next
#: maintainer is not misled into thinking the threshold is load-bearing.
#:
#: Two things this does not claim. Short article titles exist in the wild
#: ("Malaria", "Retraction"), and the corpus contains none — the shortest
#: genuine title measured is five words — so the false-positive risk here is
#: *bounded* by the corpus rather than disproven. And a title rejected here is
#: not lost: it falls through to the font-size heuristic, which for a genuinely
#: short title printed large returns it anyway. Both are why the threshold is
#: low rather than "tuned".
#:
#: The member the corpus most obviously suggests, and why it is not here: the
#: junk clusters hard by ``creator``. 27 of bioRxiv's 30 junk titles carry
#: ``creator: "Appligent AppendPDF Pro 5.5"`` (14 of 16 before #503's
#: redraw), and one good title does too — and every one of those 27 is
#: *already* rejected by corroboration, so a member on it would clear no row
#: and fails the membership rule on its own terms. (``producer`` is not the
#: signal: ``Appligent`` appears in it zero times.) Recorded so the next
#: reader does not re-derive it and reach the opposite conclusion.
_MIN_TITLE_WORDS = 3


def looks_like_junk(title: str) -> bool:
    """Whether *title* is a known junk shape, regardless of what page 1 says.

    The backstop to corroboration, for junk the document *does* print — a
    running header, a job number repeated in the footer. Every member is
    earned from ``tests/data/pdf_metadata_titles.json`` under the rule that it
    must reject at least one measured junk title corroboration accepted, and
    no measured good one; a shape the corpus never showed does not become a
    member however obvious it looks, which is the reject-list this design
    exists to avoid. **Re-run the sampler before changing this.**

    Consulted *before* page 1 (see :func:`accepted_metadata_title`), so a
    document that cannot be corroborated at all does not thereby get a free
    pass for a shape already known to be junk.

    Takes the title alone. It carried the whole ``metadata`` dict for a while,
    against the day a member wanted ``creator`` or ``producer`` — but an
    argument added for a member the corpus never earned is the same species of
    speculation as a reject-list entry added because it looks obvious, which
    is the thing this design exists to avoid. It also made the declared
    dependency wider than the real one, and no test pinned that the result did
    not vary with the dict. Re-adding it is one line, here and at the single
    call site. What the measurement actually said is recorded above
    :data:`_MIN_TITLE_WORDS`.

    Args:
        title: The metadata title, stripped.

    Returns:
        ``True`` when the title matches a measured junk shape.
    """
    return len(normalise(title).split()) < _MIN_TITLE_WORDS


def accepted_metadata_title(metadata: Mapping[str, Any], page_one_text: str | None) -> str | None:
    """The PDF's own metadata title, where the document corroborates it.

    Every rejection is logged at DEBUG with the reason and the offending
    title. The return type is deliberately ``str | None`` — every caller asks
    one binary question and would discard a richer answer — but that collapses
    four unrelated reasons, and the one party who wanted them is the human
    debugging why a title vanished from one PDF. The log is where they get
    them, rather than a result type nothing would read.

    Args:
        metadata: The converter's metadata dict; only ``title`` is read.
        page_one_text: Page 1's text, newline-separated. ``""`` when page 1
            was read and carried no text — an image-only scan. ``None`` when
            page 1 could not be read *at all*: its extraction raised, or the
            document has no pages.

    Returns:
        The metadata title as the document gives it, stripped of surrounding
        whitespace — or ``None`` when it is blank, holds no word characters,
        is a known junk shape, could not be checked because of a fault, or is
        absent from a page that had text to check it against.

        The two uncheckable cases are deliberately opposite, and the
        distinction is the one the samplers draw between an unmeasured probe
        and a failed one:

        * A page **read as empty** accepts the title. Corroboration is then a
          test that could not be run, and rejecting would blank the title of
          every image-only scan — where the metadata is the only title signal
          there is.
        * A page that **could not be read** rejects it. That is a test that
          failed, not one that was inapplicable, and a fault is not evidence:
          it is precisely where there is least reason to trust anything the
          file claims about itself.

        The backstop applies in both, so an unrunnable check is never a free
        pass.
    """
    raw = metadata.get("title")
    title = str(raw).strip() if raw else ""
    if not title:
        logger.debug("No metadata title to judge (%r)", raw)
        return None
    if looks_like_junk(title):
        logger.debug("Metadata title matched a known junk shape, rejected: %r", title)
        return None
    wanted = normalise(title)
    if not wanted:
        # Masked twice over, and still load-bearing in one case. The backstop
        # rejects a zero-word title before this is reached, and anchoring
        # would reject it after — `f" {''} "` is two spaces, which cannot
        # occur in a page joined by single ones.
        #
        # What neither covers: an empty-normalising title against a page that
        # is *also* empty. That falls to the unrunnable-check path below,
        # which hands the title back — so without this guard an image-only
        # scan whose /Title is "###" gets "###" as its title. The backstop is
        # documented as revisable and anchoring is a property of one
        # expression, so this stays rather than resting on either.
        logger.debug("Metadata title holds no word characters, rejected: %r", title)
        return None
    if page_one_text is None:
        # The check failed rather than being inapplicable — see Returns.
        logger.debug("Page 1 could not be read, so %r is not corroborated", title)
        return None
    page = normalise(_page_text_for_matching(page_one_text))
    if not page:
        logger.debug("Page 1 carries no text, so %r is accepted unchecked", title)
        return title
    # Both sides padded, so containment is anchored to whole tokens.
    #
    # `normalise` exists to produce tokens, and a bare `wanted in page`
    # throws those boundaries away again — matching inside a word, in the
    # *accepting* direction. Two shapes it let through: a title whose first
    # token is a suffix of a page token ("art in medicine" corroborated by a
    # page printing "A heart in medicine"), and — the one that matters — a
    # `/Title` truncated mid-word, which producers emit routinely and which
    # was then returned verbatim *and* beat the font-size fallback that would
    # have recovered the whole line.
    #
    # Measured: anchoring changes no verdict on any of the 325 corpus rows,
    # so this costs nothing already accounted for. The corpus holds no
    # `truncated` row, so that class is unmeasured rather than shown safe —
    # which is why the rule is tightened here rather than left to the corpus.
    #
    # shortcut: a script written without spaces has a token per character, so
    # anchoring holds only at a run's edge: a /Title cut inside a run of Han
    # ("新冠肺炎患者" on a page printing "重症新冠肺炎患者的研究") is accepted.
    # Upgrade (match whole printed lines there) once a measured CJK row shows
    # a truncated /Title (#931).
    #
    # shortcut: Korean is typeset with line breaks inside a word and no hyphen,
    # and a break always separates here, so a Korean title wrapped that way is
    # refused. Upgrade (compare Hangul without its spaces) once a measured
    # Korean /Title is lost to it (#940).
    if f" {wanted} " in f" {page} ":
        return title
    # The one heuristic rejection, and so the one worth a reader's attention:
    # the others are properties of the string, this is a judgement about the
    # document. `_MIN_TITLE_WORDS` records that the false-positive risk here
    # is bounded by the corpus rather than disproven.
    logger.debug("Metadata title is not printed on page 1, rejected: %r", title)
    return None
