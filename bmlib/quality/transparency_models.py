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

"""The model's reading of a paper's transparency statements, as a reply.

Not :mod:`bmlib.transparency`, the API analyzer, which asks CrossRef and PubMed.
This is what a model says it finds in the paper's own text: five statements
(funding, conflicts of interest, data availability, author contributions,
registration), each judged and quoted, and the facts that belong to them
(funders, conflicts, registry IDs).

The strict-evidence rule is the one PRISMA's agent keeps: a claim with no
located quote is shown as ``not_reported`` and flagged ``unbacked``.  Only
``registration`` may be ``not_applicable``.  The judgements are this module's
own (:class:`StatementJudgement`, #911): PRISMA's ``reported_elsewhere`` is not
one of them.  The reply holds no number, and none is read.  Reached by module
path, not re-exported at the ``quality`` root.

Rust's ``rust/bmlib/src/quality/transparency_models.rs`` is the same.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from bmlib.quality._full_text_agent import UnreadableReplyError
from bmlib.quality.pico_agent import verify_quotes
from bmlib.quality.pico_models import PicoCitation, PicoContradictedQuote, _read
from bmlib.quality.registry_ids import _normalise, is_registry_id, quote_holds_id
from bmlib.transparency.analyzer import is_industry_funder

logger = logging.getLogger(__name__)


class Statement(StrEnum):
    """A transparency statement the model is asked about."""

    FUNDING = "funding"
    CONFLICTS_OF_INTEREST = "conflicts_of_interest"
    DATA_AVAILABILITY = "data_availability"
    AUTHOR_CONTRIBUTIONS = "author_contributions"
    REGISTRATION = "registration"

    def condense_query(self) -> str:
        """What a digest must keep, verbatim, to judge this statement alone (the re-check)."""
        return _CONDENSE_QUERIES[self]


#: Each statement's condensation query; Rust's ``Statement::condense_query``.
_CONDENSE_QUERIES: dict[Statement, str] = {
    Statement.FUNDING: (
        "Keep verbatim every sentence that says who funded or supported the study, wherever "
        "it sits (for example the title page, abstract, end-matter, acknowledgements, author "
        "notes, footnotes or the methods): funding or financial-support statements, grants "
        "and grant numbers, sponsors, the role of the funder, and statements of no funding."
    ),
    Statement.CONFLICTS_OF_INTEREST: (
        "Keep verbatim every sentence that declares or denies the authors' conflicts or "
        "competing interests, wherever it sits (for example end-matter, acknowledgements, "
        "author notes, footnotes, the methods or the title page): disclosure statements (per "
        "author or general), consulting fees, employment, shares, honoraria and statements of"
        " none."
    ),
    Statement.DATA_AVAILABILITY: (
        "Keep verbatim every sentence that says whether and how the study's data, code or "
        "materials can be had, wherever it sits (for example end-matter, acknowledgements, "
        "author notes, footnotes, the methods, the abstract or supplementary material): data "
        "availability statements, repositories and accession numbers, requests to the "
        "authors, access restrictions, and statements that data are not available."
    ),
    Statement.AUTHOR_CONTRIBUTIONS: (
        "Keep verbatim every sentence that says what each author did, wherever it sits (for "
        "example end-matter, acknowledgements, author notes, footnotes, the methods or the "
        "title page): author contribution statements, CRediT roles, initials with tasks, and "
        "who designed, collected, analysed or wrote."
    ),
    Statement.REGISTRATION: (
        "Keep verbatim every sentence that names the study's design (trial, systematic "
        "review, observational study, case report, laboratory study) and every sentence about"
        " registration or a protocol, wherever it sits (for example the title, abstract, "
        "methods, end-matter, acknowledgements or footnotes): registry names, registry IDs, "
        "PROSPERO, OSF, INPLASY, ClinicalTrials.gov, and statements that the study was not "
        "registered."
    ),
}

ALL_STATEMENTS: tuple[Statement, ...] = tuple(Statement)
"""Every statement, in the order the reply and the display use."""


class StatementJudgement(StrEnum):
    """How fully the paper makes a statement (the reply's vocabulary)."""

    REPORTED = "reported"
    PARTLY_REPORTED = "partly_reported"
    NOT_REPORTED = "not_reported"
    NOT_APPLICABLE = "not_applicable"


class DataLevel(StrEnum):
    """How open the paper says its data are."""

    OPEN = "open"
    ON_REQUEST = "on_request"
    RESTRICTED = "restricted"
    NOT_AVAILABLE = "not_available"


@dataclass
class Quoted:
    """What verifying one item's quotes found (PICO's four results).

    ``unbacked`` is true when no quote was located.
    """

    citations: list[PicoCitation] = field(default_factory=list)
    quotes_not_found: list[str] = field(default_factory=list)
    quotes_contradicted: list[PicoContradictedQuote] = field(default_factory=list)
    quotes_dropped: int = 0

    def unbacked(self) -> bool:
        """True when no quote was located in the paper."""
        return not self.citations

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-ready dict."""
        return {
            "citations": [c.to_dict() for c in self.citations],
            "quotes_not_found": list(self.quotes_not_found),
            "quotes_contradicted": [q.to_dict() for q in self.quotes_contradicted],
            "quotes_dropped": self.quotes_dropped,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Quoted:
        """Rebuild from :meth:`to_dict` output.

        Raises:
            ValueError: A field is absent or of the wrong type.
        """
        return cls(
            citations=[PicoCitation.from_dict(c) for c in _read(data, "citations", list)],
            quotes_not_found=[str(q) for q in _read(data, "quotes_not_found", list)],
            quotes_contradicted=[
                PicoContradictedQuote.from_dict(q) for q in _read(data, "quotes_contradicted", list)
            ],
            quotes_dropped=_read(data, "quotes_dropped", int),
        )


def _quoted(value: object, text: str, min_similarity: float) -> Quoted:
    """Verify a reply's ``quotes`` against the paper."""
    citations, not_found, contradicted, dropped = verify_quotes(value, text, min_similarity)
    return Quoted(citations, not_found, contradicted, dropped)


def _fold_quoted(into: Quoted, other: Quoted) -> None:
    """Add *other*'s results to *into*: each span once, as one item's are."""
    spans = {(c.start, c.end) for c in into.citations}
    into.citations += [c for c in other.citations if (c.start, c.end) not in spans]
    into.quotes_not_found += other.quotes_not_found
    into.quotes_contradicted += other.quotes_contradicted
    into.quotes_dropped += other.quotes_dropped


@dataclass
class StatementAssessment:
    """One statement as shown: the model's claim, and what the evidence allows."""

    statement: Statement
    model_judgement: StatementJudgement
    judgement: StatementJudgement
    unbacked: bool
    explanation: str
    data_level: DataLevel | None
    quoted: Quoted

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-ready dict."""
        return {
            "statement": self.statement.value,
            "model_judgement": self.model_judgement.value,
            "judgement": self.judgement.value,
            "unbacked": self.unbacked,
            "explanation": self.explanation,
            "data_level": None if self.data_level is None else self.data_level.value,
            "quoted": self.quoted.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StatementAssessment:
        """Rebuild from :meth:`to_dict` output.

        Raises:
            ValueError: A field is absent, of the wrong type, or not a known word.
        """
        level = _read(data, "data_level", str, nullable=True)
        return cls(
            statement=Statement(_read(data, "statement", str)),
            model_judgement=StatementJudgement(_read(data, "model_judgement", str)),
            judgement=StatementJudgement(_read(data, "judgement", str)),
            unbacked=_read(data, "unbacked", bool),
            explanation=_read(data, "explanation", str),
            data_level=None if level is None else DataLevel(level),
            quoted=Quoted.from_dict(_read(data, "quoted", dict)),
        )


@dataclass
class Funder:
    """A funder the paper names; ``industry`` is the name predicate's call, not the model's."""

    name: str
    industry: bool
    quoted: Quoted

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-ready dict."""
        return {"name": self.name, "industry": self.industry, "quoted": self.quoted.to_dict()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Funder:
        """Rebuild from :meth:`to_dict` output.

        Raises:
            ValueError: A field is absent or of the wrong type.
        """
        return cls(
            _read(data, "name", str),
            _read(data, "industry", bool),
            Quoted.from_dict(_read(data, "quoted", dict)),
        )


@dataclass
class Conflict:
    """A conflict of interest the paper declares, for one author when it says which."""

    author: str | None
    declared: str
    quoted: Quoted

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-ready dict."""
        return {"author": self.author, "declared": self.declared, "quoted": self.quoted.to_dict()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Conflict:
        """Rebuild from :meth:`to_dict` output.

        Raises:
            ValueError: A field is absent or of the wrong type.
        """
        return cls(
            _read(data, "author", str, nullable=True),
            _read(data, "declared", str),
            Quoted.from_dict(_read(data, "quoted", dict)),
        )


@dataclass
class RegistryId:
    """A registry ID the model named, that :func:`is_registry_id` accepts.

    ``quoted`` says only that its quotes are in the paper;
    :meth:`id_in_quotes` says whether one of them prints this ID.
    """

    id: str
    quoted: Quoted

    def id_in_quotes(self) -> bool:
        """True when a located quote, as the paper words it, prints this ID (#876).

        False for an ID with no located quote, and for one the model got wrong
        beside a real quote: neither is verified.
        """
        return any(quote_holds_id(c.text, self.id) for c in self.quoted.citations)

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-ready dict."""
        return {"id": self.id, "quoted": self.quoted.to_dict()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RegistryId:
        """Rebuild from :meth:`to_dict` output.

        Raises:
            ValueError: A field is absent or of the wrong type.
        """
        return cls(_read(data, "id", str), Quoted.from_dict(_read(data, "quoted", dict)))


@dataclass
class TransparencyReply:
    """A read reply: the statements, in the order asked, and their facts.

    ``refused_ids`` are registry IDs the model named that no registry pattern
    accepts, kept as given.
    """

    statements: list[StatementAssessment] = field(default_factory=list)
    funders: list[Funder] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    registry_ids: list[RegistryId] = field(default_factory=list)
    refused_ids: list[str] = field(default_factory=list)
    condensed_from_chars: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-ready dict."""
        return {
            "statements": [s.to_dict() for s in self.statements],
            "funders": [f.to_dict() for f in self.funders],
            "conflicts": [c.to_dict() for c in self.conflicts],
            "registry_ids": [r.to_dict() for r in self.registry_ids],
            "refused_ids": list(self.refused_ids),
            "condensed_from_chars": self.condensed_from_chars,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TransparencyReply:
        """Rebuild from :meth:`to_dict` output.

        Raises:
            ValueError: A field is absent, of the wrong type, or not a known word.
        """
        return cls(
            statements=[StatementAssessment.from_dict(s) for s in _read(data, "statements", list)],
            funders=[Funder.from_dict(f) for f in _read(data, "funders", list)],
            conflicts=[Conflict.from_dict(c) for c in _read(data, "conflicts", list)],
            registry_ids=[RegistryId.from_dict(r) for r in _read(data, "registry_ids", list)],
            refused_ids=[str(i) for i in _read(data, "refused_ids", list)],
            condensed_from_chars=_read(data, "condensed_from_chars", int, nullable=True),
        )


def _type(value: object) -> str:
    """The type name a refusal message uses (Python's, which Rust mirrors)."""
    return type(value).__name__


def _text(value: object, what: str, *, required: bool = False) -> str | None:
    """A reply's text field; ``None`` when absent unless *required*; other types are refused."""
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise UnreadableReplyError(f"{what} is a {_type(value)}, not text")
    return value


def _entries(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """A reply's list of objects, empty when absent."""
    value = data.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise UnreadableReplyError(f"{key} is a {_type(value)}, not a list")
    for entry in value:
        if not isinstance(entry, dict):
            raise UnreadableReplyError(f"an entry of {key} is a {_type(entry)}, not an object")
    return value


def _word(value: object, what: str, words: type[StrEnum], prefix: str = "") -> Any:
    """One of an enum's words, or a refusal quoting what the reply said."""
    if not isinstance(value, str):
        raise UnreadableReplyError(f"{prefix}{what} is a {_type(value)}, not text")
    try:
        return words(value)
    except ValueError:
        raise UnreadableReplyError(
            f"{prefix}unknown {what} {json.dumps(value, ensure_ascii=False)}"
        ) from None


def _read_statement(
    entry: dict[str, Any], statement: Statement, text: str, min_similarity: float
) -> StatementAssessment:
    """One statement's entry, under the strict-evidence rule."""
    name = statement.value
    claimed = _word(entry.get("judgement"), "judgement", StatementJudgement, f"{name}: ")
    level = entry.get("data_level")
    if level is not None and statement is not Statement.DATA_AVAILABILITY:
        logger.warning(
            "transparency reply has a data_level for %s, which is not read; only "
            "data_availability has one",
            name,
        )
        level = None
    quoted = _quoted(entry.get("quotes"), text, min_similarity)
    unbacked = claimed is not StatementJudgement.NOT_REPORTED and (
        quoted.unbacked()
        or (
            claimed is StatementJudgement.NOT_APPLICABLE and statement is not Statement.REGISTRATION
        )
    )
    return StatementAssessment(
        statement=statement,
        model_judgement=claimed,
        judgement=StatementJudgement.NOT_REPORTED if unbacked else claimed,
        unbacked=unbacked,
        explanation=_text(entry.get("explanation"), f"{name}: explanation") or "",
        data_level=None if level is None else _word(level, "data_level", DataLevel, f"{name}: "),
        quoted=quoted,
    )


def read_transparency_reply(
    data: object, asked: list[Statement], text: str, min_similarity: float
) -> TransparencyReply:
    """Read a reply and verify every quote against *text*.

    Exactly the *asked* statements must come back, each once.  Facts belong to
    a statement: funders to ``funding``, conflicts to ``conflicts_of_interest``,
    registry IDs to ``registration``.  Facts of a statement not asked are
    dropped with a WARNING.  A registry ID no pattern accepts is listed in
    ``refused_ids``.  An accepted ID equal to an earlier one by the registry
    rules (case, white space, a PROSPERO word, EudraCT and its connectors,
    ANZCTR's ``p``) is folded into it: the first spelling is kept, with both
    IDs' quotes (#872).
    An accepted ID its quotes do not print is kept too;
    :meth:`RegistryId.id_in_quotes` tells it apart (#876).
    A ``data_level`` on a statement other than ``data_availability`` is
    dropped with a WARNING, unread.  ``industry`` comes from
    :func:`~bmlib.transparency.analyzer.is_industry_funder`, never the model.

    Raises:
        UnreadableReplyError: A ``ValueError`` naming what is wrong: a shape,
            an unknown, repeated, unasked or missing statement, an unknown
            judgement, ``reported_elsewhere``, an unknown data level (only on
            ``data_availability``), or a fact without
            its text.  The message lets a re-ask name it.
    """
    if not isinstance(data, dict):
        raise UnreadableReplyError(f"reply is a {_type(data)}, not an object")
    entries = data.get("statements")
    if not isinstance(entries, list):
        raise UnreadableReplyError(f"statements is a {_type(entries)}, not a list")
    by_statement: dict[Statement, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise UnreadableReplyError(f"a statement is a {_type(entry)}, not an object")
        statement = _word(entry.get("statement"), "statement", Statement)
        if statement not in asked:
            raise UnreadableReplyError(f"statement {statement.value} was not asked")
        if statement in by_statement:
            raise UnreadableReplyError(f"duplicate statement {statement.value}")
        by_statement[statement] = entry
    reply = TransparencyReply()
    for statement in asked:
        entry = by_statement.get(statement)
        if entry is None:
            raise UnreadableReplyError(f"statement {statement.value} is missing")
        reply.statements.append(_read_statement(entry, statement, text, min_similarity))

    def facts(key: str, owner: Statement) -> list[dict[str, Any]]:
        if owner in asked:
            return _entries(data, key)
        if data.get(key) not in (None, []):
            logger.warning(
                "transparency reply has %s, but %s was not asked; they are not read",
                key,
                owner.value,
            )
        return []

    for e in facts("funders", Statement.FUNDING):
        name = _text(e.get("name"), "a funder's name", required=True) or ""
        if not name.strip():
            raise UnreadableReplyError("a funder's name is blank")
        reply.funders.append(
            Funder(name, is_industry_funder(name), _quoted(e.get("quotes"), text, min_similarity))
        )
    for e in facts("conflicts", Statement.CONFLICTS_OF_INTEREST):
        reply.conflicts.append(
            Conflict(
                _text(e.get("author"), "a conflict's author"),
                _text(e.get("declared"), "a conflict's declared", required=True) or "",
                _quoted(e.get("quotes"), text, min_similarity),
            )
        )
    kept: dict[str, RegistryId] = {}
    for e in facts("registry_ids", Statement.REGISTRATION):
        raw = _text(e.get("id"), "a registry id", required=True) or ""
        if not is_registry_id(raw):
            reply.refused_ids.append(raw)
            continue
        quoted = _quoted(e.get("quotes"), text, min_similarity)
        first = kept.get(_normalise(raw))
        if first is None:
            kept[_normalise(raw)] = RegistryId(raw.strip(), quoted)
            reply.registry_ids.append(kept[_normalise(raw)])
        else:
            _fold_quoted(first.quoted, quoted)
    return reply
