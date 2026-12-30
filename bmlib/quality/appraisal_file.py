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

"""The appraisal file: one reviewer's RoB 2 appraisals and the machine runs they met.

``docs/manual/appraisal_file.md`` is the format.  :func:`read_appraisal_file`
turns bytes into an :class:`AppraisalFile` or raises :class:`AppraisalFileError`
with the first fault as ``<path>: <reason>``; :func:`write_appraisal_file` is its
inverse and runs the reader's checks on what it writes.  Rust's
``quality::appraisal_file`` is the same module, held to the same fixture
(``tests/fixtures/appraisal_file.json``).

How the reader walks a file (the order decides which fault is reported):

* Text that is not JSON is said first, wherever it is.  Then a member name an
  object gives twice: the one whose second copy comes first in the text, at the
  object's path.
* After those two, at the top level ``format``, then ``format_version``, are read
  before any other member.  Elsewhere an object's unknown fields come first (the
  one that sorts first by code point is named), then its fields in the format's
  table order, then its cross-field rules.  List items go in order.
* A Step's (kind, domain, outcome) combination is checked as soon as the three
  are read, because its ``result`` is read by kind.
* A repeat (uuid, paired run, domain and outcome, question, overall outcome,
  step, an outcome's ``from_proposed``) is found when the later item has been
  read whole.
* An unpaired run's step outcomes are checked against its outcomes step's
  outcomes after the whole step list is read, steps in order.
* A run is held to the appraisals in the file (pairing both ways, the text, its
  step outcomes, then, as the appraisal's first paired run, the appraisal's
  ``from_proposed``) after its uuid's repeat check.

The manual's *Check order* (``docs/manual/appraisal_file.md``) lists the rest.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime
from enum import Enum
from typing import Any, NoReturn, TypeVar

from bmlib._pickling import reduce_by_state
from bmlib.quality.evidence_ladder import U32_MAX, EffectScale, Level
from bmlib.quality.rob2_algorithm import (
    ROB2_ALGORITHM_VERSION,
    Answer,
    Domain,
    Judgement,
    allowed_answers,
    questions,
)

FORMAT = "bmlib.rob_appraisals"
"""The file's ``format`` member."""

FORMAT_VERSION = 1
"""The version this reader reads; a newer file is refused."""

MAX_APPRAISAL_FILE_BYTES = 128 * 1024 * 1024
"""The largest file the reader looks at."""

MAX_WHOLE_NUMBER = 2**53 - 1
"""The largest *int* (what a JSON number holds exactly in every language)."""

MIN_HTTP_STATUS = 100
"""The least a failure's ``status`` may be (the models' own range, #894)."""

MAX_HTTP_STATUS = 599
"""The most a failure's ``status`` may be."""

MIN_SIMILARITY = 0.0
"""The least a quote's ``similarity`` may be."""

MAX_SIMILARITY = 1.0
"""The most a quote's ``similarity`` may be."""

MIN_CONSENT_VERSION = 1
"""The first consent text version; ``consent.version`` below it is refused."""

MAX_REVIEWER_NAME_CHARS = 80
"""The longest ``reviewer.name``, in code points (#984)."""

MAX_SHOWN_NAME_CHARS = 80
"""How many code points of a member name from the file a refusal shows (#984)."""

NESTING_LIMIT = 128
"""Arrays and objects nested this deep or more are refused (the top level counts as 1),
as serde_json's recursion limit does."""

U64_MAX = 2**64 - 1
"""The largest integer JSON text is read as an integer (serde_json's u64)."""

I64_MIN = -(2**63)
"""The smallest integer JSON text is read as an integer (serde_json's i64)."""

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# Each pattern is matched whole (``fullmatch``).
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_PMID = re.compile(r"[1-9][0-9]*")
_PPR = re.compile(r"PPR[0-9]+")
_DOI_PREFIX = re.compile(r"10\.[0-9]{4,9}/")
_PMC_ID = re.compile(r"PMC[0-9]+")
# What JSON lets stand in a string as it is, though it can break or garble a line.
_RAW_CONTROL = re.compile(r"[\x7f-\x9f\u2028\u2029]")
_QUESTION = re.compile(r"[1-9]\.[1-9][0-9]*")

T = TypeVar("T")
E = TypeVar("E", bound=Enum)


class AppraisalFileError(Exception):
    """Why a file was refused: ``str(error)`` is ``<path>: <reason>``.

    Attributes:
        path: Where the fault is (``file`` for the file as a whole).
        reason: What is wrong there.
        detail: Where in the bytes, when known, kept out of the message: ``byte
            <n>`` (from 0) for ``is not UTF-8``, ``line <l>, column <c>`` for ``is
            not JSON`` when the parser gives one.  Not promised equal to Rust's
            for JSON (#830).
    """

    def __init__(self, path: str, reason: str, detail: str | None = None) -> None:
        self.path = path or "file"
        self.reason = reason
        self.detail = detail
        super().__init__(f"{self.path}: {reason}")

    __reduce__ = reduce_by_state  # ``args`` holds the message, not the fields (#913)


def _fail(path: str, reason: str, detail: str | None = None) -> NoReturn:
    """Raise the refusal for *path* (empty means the file as a whole)."""
    raise AppraisalFileError(path, reason, detail)


def _shown(name: str) -> str:
    """A member name the file made up, as a refusal shows it (#984).

    The inside of its JSON string, with the control characters and line breaks
    JSON leaves as they are escaped too, so a name cannot forge a line in a log.
    Past ``MAX_SHOWN_NAME_CHARS`` code points it is cut and ends in ``…``.
    """
    text = json.dumps(name[:MAX_SHOWN_NAME_CHARS], ensure_ascii=False)[1:-1]
    text = _RAW_CONTROL.sub(lambda m: f"\\u{ord(m[0]):04x}", text)
    return f"{text}…" if len(name) > MAX_SHOWN_NAME_CHARS else text


# --- scalar readers: (value, path) -> value, or a refusal -------------------


def _text(v: Any, path: str) -> str:
    """A JSON string."""
    if not isinstance(v, str):
        _fail(path, "is not text")
    return v


def _text_plus(v: Any, path: str) -> str:
    """A non-empty JSON string."""
    if not _text(v, path):
        _fail(path, "is empty")
    return v


def _reviewer_name(v: Any, path: str) -> str:
    """A non-empty JSON string of at most ``MAX_REVIEWER_NAME_CHARS`` code points."""
    if len(_text_plus(v, path)) > MAX_REVIEWER_NAME_CHARS:
        _fail(path, f"is longer than {MAX_REVIEWER_NAME_CHARS} characters")
    return v


def _int(v: Any, path: str) -> int:
    """A whole number from 0 to 2^53-1 (a float, even ``1.0``, is not one)."""
    if isinstance(v, bool) or not isinstance(v, int):
        _fail(path, "is not a whole number")
    if v < 0:
        _fail(path, "is negative")
    if v > MAX_WHOLE_NUMBER:
        _fail(path, "is out of range")
    return v


def _num(v: Any, path: str) -> float:
    """A finite JSON number; an int is held as a float (a num is a float on the wire)."""
    if isinstance(v, bool) or not isinstance(v, int | float):
        _fail(path, "is not a number")
    try:
        x = float(v)
    except OverflowError:
        _fail(path, "is not a number")
    if x != x or x in (float("inf"), float("-inf")):
        _fail(path, "is not a number")
    return x


def _bool(v: Any, path: str) -> bool:
    """A JSON true or false."""
    if not isinstance(v, bool):
        _fail(path, "is not true or false")
    return v


def _pattern(regex: re.Pattern[str], reason: str) -> Callable[[Any, str], str]:
    """A reader of text that must match *regex* whole."""

    def read(v: Any, path: str) -> str:
        """Read *v* at *path* as text matching the pattern."""
        if not regex.fullmatch(_text(v, path)):
            _fail(path, reason)
        return v

    return read


def _time(v: Any, path: str) -> str:
    """A UTC time ``YYYY-MM-DDTHH:MM:SSZ`` that exists on the calendar."""
    reason = "is not a UTC time (YYYY-MM-DDTHH:MM:SSZ)"
    if not _TIME.fullmatch(_text(v, path)):
        _fail(path, reason)
    try:
        datetime.strptime(v, _TIME_FORMAT)
    except ValueError:
        _fail(path, reason)
    return v


def _doi(v: Any, path: str) -> str:
    """A DOI ``10.NNNN/...`` with no ASCII capital (A-Z).

    Only ASCII case is checked: case mapping elsewhere follows each runtime's
    Unicode tables, which differ between Python and Rust versions.
    """
    prefix = _DOI_PREFIX.match(_text(v, path))
    suffix = v[prefix.end() :] if prefix else ""
    # Not ``\S``: Python and Rust disagree on U+001C..U+001F, so the suffix is checked by hand.
    if (
        not suffix
        or any("A" <= c <= "Z" for c in v)
        or any(c.isspace() or unicodedata.category(c) == "Cc" for c in suffix)
    ):
        _fail(path, "is not a lower-case DOI")
    return v


_uuid = _pattern(_UUID, "is not a UUID")
_sha256 = _pattern(_SHA256, "is not a lower-case SHA-256")
_pmid = _pattern(_PMID, "is not a PMID")
_ppr = _pattern(_PPR, "is not a preprint accession")
_pmc_id = _pattern(_PMC_ID, "is not a PMC ID")
_question = _pattern(_QUESTION, "is not a question id")


def _enum(cls: type[E]) -> Callable[[Any, str], E]:
    """A reader of one of *cls*'s wire values (``is not one of a, b, ...``)."""

    def read(v: Any, path: str) -> E:
        """Read *v* at *path* as one of the enum's wire values."""
        if isinstance(v, str):
            for member in cls:
                if member.value == v:
                    return member
        _fail(path, "is not one of " + ", ".join(str(m.value) for m in cls))

    return read


def _count(v: Any, path: str) -> int:
    """A whole number that fits 32 bits, as the models hold a count of people."""
    n = _int(v, path)
    if n > U32_MAX:
        _fail(path, "is out of range")
    return n


def _http_status(v: Any, path: str) -> int:
    """An HTTP status, 100 to 599."""
    n = _int(v, path)
    if not MIN_HTTP_STATUS <= n <= MAX_HTTP_STATUS:
        _fail(path, "is not an HTTP status")
    return n


def _level(v: Any, path: str) -> float:
    """A confidence level as a fraction above 0 and below 1 (0.95, never 95)."""
    x = _num(v, path)
    if not 0 < x < 1:
        _fail(path, "is not above 0 and below 1")
    return x


def _similarity(v: Any, path: str) -> float:
    """A number from 0 to 1."""
    x = _num(v, path)
    if not MIN_SIMILARITY <= x <= MAX_SIMILARITY:
        _fail(path, "is not between 0 and 1")
    return x


def _object(v: Any, path: str) -> dict[str, Any]:
    """A JSON object, carried as data (its members unchecked)."""
    if not isinstance(v, dict):
        _fail(path, "is not an object")
    return v


# --- the object reader -------------------------------------------------------

LOST_FIELDS = ("quotes", "quotes_not_found", "quotes_contradicted", "quotes_dropped")
"""The members of Lost, merged into the object that has them."""


def _names(cls: type) -> tuple[str, ...]:
    """A type's wire members: its fields, with ``lost`` standing for ``LOST_FIELDS``."""
    out: list[str] = []
    for f in fields(cls):
        out.extend(LOST_FIELDS if f.name == "lost" else [f.name])
    return tuple(out)


class _Obj:
    """One JSON object being read: its path and members, unknown members refused."""

    def __init__(self, data: Any, path: str, cls: type, *, defer_unknown: bool = False) -> None:
        if not isinstance(data, dict):
            _fail(path, "is not an object")
        self.data: dict[str, Any] = data
        self.path = path
        self.names = _names(cls)
        if not defer_unknown:
            self.refuse_unknown()

    def refuse_unknown(self) -> None:
        """Refuse the unknown member that sorts first by code point, as :func:`_shown`."""
        unknown = sorted(set(self.data) - set(self.names))
        if unknown:
            _fail(self.path, f'has an unknown field "{_shown(unknown[0])}"')

    def at(self, name: str) -> str:
        """The path of member *name*."""
        return f"{self.path}.{name}" if self.path else name

    def raw(self, name: str) -> Any:
        """Member *name* as decoded; ``is missing`` when absent (``null`` is present)."""
        if name not in self.data:
            _fail(self.at(name), "is missing")
        return self.data[name]

    def field(self, name: str, read: Callable[[Any, str], T], optional: bool = False) -> Any:
        """Member *name* through *read*; ``None`` is allowed when *optional*."""
        v = self.raw(name)
        if v is None and optional:
            return None
        return read(v, self.at(name))

    def items(self, name: str) -> list[tuple[Any, str]]:
        """The items of list member *name* with their paths."""
        v = self.raw(name)
        if not isinstance(v, list):
            _fail(self.at(name), "is not a list")
        return [(item, f"{self.at(name)}[{i}]") for i, item in enumerate(v)]

    def list(self, name: str, read: Callable[[Any, str], T]) -> tuple[T, ...]:
        """List member *name*, each item through *read*."""
        return tuple(read(item, path) for item, path in self.items(name))


def _no_repeat(seen: dict[Any, str], key: Any, path: str) -> None:
    """Remember *key* at *path*; refuse it when already seen (naming the first's path)."""
    if key in seen:
        _fail(path, f"repeats {seen[key]}")
    seen[key] = path


class _Wire:
    """Mixin: ``to_dict`` is the wire form, members in declaration (table) order."""

    def to_dict(self) -> dict[str, Any]:
        """The JSON-ready dict of this record (``Lost`` merged in, enums as text).

        A ``num`` is a float, or the int it was if too large for one, which the
        reader refuses.
        """
        return _to_wire(self)


def _to_wire(v: Any) -> Any:
    """The wire form of any value of this module."""
    if is_dataclass(v) and not isinstance(v, type):
        out: dict[str, Any] = {}
        for f in fields(v):
            w = _to_wire(getattr(v, f.name))
            if isinstance(w, int) and not isinstance(w, bool) and "float" in str(f.type):
                # A num field is always written as a float; one too large for a float
                # stays an int, for the writer's check to name its field (#830).
                try:
                    w = float(w)
                except OverflowError:
                    pass
            if f.name == "lost":
                out.update(w)
            else:
                out[f.name] = w
        return out
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, list | tuple):
        return [_to_wire(x) for x in v]
    return v


# --- small parts ---------------------------------------------------------------


@dataclass(frozen=True)
class Producer(_Wire):
    """The app that wrote the file."""

    app: str
    app_version: str
    bmlib_version: str

    @classmethod
    def from_dict(cls, data: Any, path: str) -> Producer:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("app", _text_plus),
            o.field("app_version", _text_plus),
            o.field("bmlib_version", _text_plus),
        )


class ExportKind(Enum):
    """Whether an export sends what changed or everything."""

    INCREMENTAL = "incremental"
    FULL = "full"


@dataclass(frozen=True)
class ExportInfo(_Wire):
    """The export: who and when."""

    uuid: str
    kind: ExportKind
    exported_at: str
    producer: Producer

    @classmethod
    def from_dict(cls, data: Any, path: str) -> ExportInfo:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("uuid", _uuid),
            o.field("kind", _enum(ExportKind)),
            o.field("exported_at", _time),
            o.field("producer", Producer.from_dict),
        )


class Expertise(Enum):
    """A reviewer's declared expertise."""

    STUDENT = "student"
    TRAINEE = "trainee"
    SPECIALIST = "specialist"
    METHODOLOGIST = "methodologist"


@dataclass(frozen=True)
class Consent(_Wire):
    """What the reviewer agreed to, and when."""

    version: int
    given_at: str
    name_included: bool

    @classmethod
    def from_dict(cls, data: Any, path: str) -> Consent:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        version = o.field("version", _int)
        if version < MIN_CONSENT_VERSION:
            _fail(o.at("version"), "is not a known version")
        return cls(version, o.field("given_at", _time), o.field("name_included", _bool))


@dataclass(frozen=True)
class Reviewer(_Wire):
    """The reviewer; ``name`` is text exactly when ``consent.name_included``."""

    uuid: str
    name: str | None
    expertise: Expertise
    consent: Consent

    @classmethod
    def from_dict(cls, data: Any, path: str) -> Reviewer:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        uuid = o.field("uuid", _uuid)
        name = o.field("name", _reviewer_name, optional=True)
        expertise = o.field("expertise", _enum(Expertise))
        consent = o.field("consent", Consent.from_dict)
        if (name is not None) != consent.name_included:
            _fail(o.at("name"), "must be text exactly when consent.name_included is true")
        return cls(uuid, name, expertise, consent)


@dataclass(frozen=True)
class TextRef(_Wire):
    """The canonical text a record is about, by converter version and SHA-256."""

    converter_version: str
    sha256: str

    @classmethod
    def from_dict(cls, data: Any, path: str) -> TextRef:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(o.field("converter_version", _text_plus), o.field("sha256", _sha256))


@dataclass(frozen=True)
class PaperRef(_Wire):
    """A paper by identifiers (any may be absent) and its text's SHA-256."""

    pmid: str | None
    ppr: str | None
    doi: str | None
    pmc_id: str | None
    title: str | None
    text: TextRef

    @classmethod
    def from_dict(cls, data: Any, path: str) -> PaperRef:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("pmid", _pmid, optional=True),
            o.field("ppr", _ppr, optional=True),
            o.field("doi", _doi, optional=True),
            o.field("pmc_id", _pmc_id, optional=True),
            o.field("title", _text, optional=True),
            o.field("text", TextRef.from_dict),
        )


@dataclass(frozen=True)
class LadderStepRecord(_Wire):
    """One step of an evidence ladder."""

    reason: str
    judgement: Judgement | None
    n: int | None
    threshold: int | None
    levels: int

    @classmethod
    def from_dict(cls, data: Any, path: str) -> LadderStepRecord:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("reason", _text_plus),
            o.field("judgement", _enum(Judgement), optional=True),
            o.field("n", _int, optional=True),
            o.field("threshold", _int, optional=True),
            o.field("levels", _int),
        )


@dataclass(frozen=True)
class LadderRecord(_Wire):
    """An evidence ladder as stored."""

    start: Level | None
    level: Level | None
    weight: float | None
    error: str | None
    steps: tuple[LadderStepRecord, ...]

    @classmethod
    def from_dict(cls, data: Any, path: str) -> LadderRecord:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("start", _enum(Level), optional=True),
            o.field("level", _enum(Level), optional=True),
            o.field("weight", _num, optional=True),
            o.field("error", _text_plus, optional=True),
            o.list("steps", LadderStepRecord.from_dict),
        )


# --- the reviewer's side -------------------------------------------------------


def _check_span(o: _Obj, start: int, end: int, text: str) -> None:
    """A mark's or quote's span: ``end`` after ``start``, ``text`` the span's length.

    ``text`` is the paper's text at the span, so it is ``end - start`` code points.
    """
    if end <= start:
        _fail(o.at("end"), "is not after start")
    if len(text) != end - start:
        _fail(o.at("text"), "is not end - start code points long")


@dataclass(frozen=True)
class Mark(_Wire):
    """The span of the paper a reviewer marked (code points into the canonical text)."""

    start: int
    end: int
    text: str

    @classmethod
    def from_dict(cls, data: Any, path: str) -> Mark:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        start, end = o.field("start", _int), o.field("end", _int)
        text = o.field("text", _text_plus)
        _check_span(o, start, end, text)
        return cls(start, end, text)


@dataclass(frozen=True)
class SourcesUsed(_Wire):
    """Which sources beside the paper the reviewer used for an answer."""

    protocol: bool
    registry: bool
    supplement: bool

    @classmethod
    def from_dict(cls, data: Any, path: str) -> SourcesUsed:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("protocol", _bool), o.field("registry", _bool), o.field("supplement", _bool)
        )


def _check_rules(o: _Obj, domain: Domain, question: str, answer: Answer | None) -> None:
    """The current RoB 2 rules: *question* is one of the domain's, *answer* is allowed for it."""
    if question not in questions(domain):
        _fail(o.at("question"), f"is not a question of {domain.value}")
    if answer is not None and answer not in allowed_answers(question):
        _fail(o.at("answer"), f"is not allowed for {question}")


@dataclass(frozen=True)
class ReaderAnswer(_Wire):
    """A reviewer's answer to one signalling question."""

    question: str
    answer: Answer | None
    mark: Mark | None
    used: SourcesUsed

    @classmethod
    def from_dict(
        cls, data: Any, path: str, *, domain: Domain | None = None, rules_known: bool = False
    ) -> ReaderAnswer:
        """Read and check the wire form at *path*; *domain* with *rules_known* adds the rules."""
        o = _Obj(data, path, cls)
        question = o.field("question", _question)
        answer = o.field("answer", _enum(Answer), optional=True)
        mark = o.field("mark", Mark.from_dict, optional=True)
        used = o.field("used", SourcesUsed.from_dict)
        if rules_known and domain is not None:
            _check_rules(o, domain, question, answer)
        return cls(question, answer, mark, used)


@dataclass(frozen=True)
class ReaderDomain(_Wire):
    """The reviewer's answers and judgement for one domain (and outcome, but D1)."""

    domain: Domain
    outcome: int | None
    answers: tuple[ReaderAnswer, ...]
    derived: Judgement | None
    override: Judgement | None
    note: str | None

    @classmethod
    def from_dict(cls, data: Any, path: str, *, n_outcomes: int, rules_known: bool) -> ReaderDomain:
        """Read and check the wire form at *path* (*n_outcomes* of the appraisal)."""
        o = _Obj(data, path, cls)
        domain = o.field("domain", _enum(Domain))
        outcome = o.field("outcome", _int, optional=True)
        seen: dict[str, str] = {}
        answers = []
        for item, p in o.items("answers"):
            a = ReaderAnswer.from_dict(item, p, domain=domain, rules_known=rules_known)
            _no_repeat(seen, a.question, f"{p}.question")
            answers.append(a)
        derived = o.field("derived", _enum(Judgement), optional=True)
        override = o.field("override", _enum(Judgement), optional=True)
        note = o.field("note", _text, optional=True)
        if domain is Domain.D1 and outcome is not None:
            _fail(o.at("outcome"), "must be null for D1")
        if domain is not Domain.D1 and outcome is None:
            _fail(o.at("outcome"), "must be an outcome index")
        if outcome is not None and outcome >= n_outcomes:
            _fail(o.at("outcome"), "is not an index into outcomes")
        return cls(domain, outcome, tuple(answers), derived, override, note)


@dataclass(frozen=True)
class ReaderOverall(_Wire):
    """The reviewer's overall judgement and ladder for one outcome."""

    outcome: int
    escalate: bool | None
    derived: Judgement | None
    override: Judgement | None
    ladder: LadderRecord | None

    @classmethod
    def from_dict(cls, data: Any, path: str, *, n_outcomes: int) -> ReaderOverall:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        outcome = o.field("outcome", _int)
        escalate = o.field("escalate", _bool, optional=True)
        derived = o.field("derived", _enum(Judgement), optional=True)
        override = o.field("override", _enum(Judgement), optional=True)
        ladder = o.field("ladder", LadderRecord.from_dict, optional=True)
        if outcome >= n_outcomes:
            _fail(o.at("outcome"), "is not an index into outcomes")
        return cls(outcome, escalate, derived, override, ladder)


class VersionKind(Enum):
    """The first record, or one made after the machine's answer was shown."""

    FIRST_RECORD = "first_record"
    AFTER_REVEAL = "after_reveal"


@dataclass(frozen=True)
class AppraisalVersion(_Wire):
    """One saved version of an appraisal."""

    number: int
    kind: VersionKind
    algorithm_version: str
    ladder_version: str
    created_at: str
    frozen_at: str | None
    closed_at: str | None
    domains: tuple[ReaderDomain, ...]
    overalls: tuple[ReaderOverall, ...]

    @property
    def rules_known(self) -> bool:
        """Whether this version was made under the rules this bmlib knows."""
        return self.algorithm_version == ROB2_ALGORITHM_VERSION

    @classmethod
    def from_dict(cls, data: Any, path: str, *, index: int, n_outcomes: int) -> AppraisalVersion:
        """Read and check the wire form at *path*, the *index*-th of its appraisal."""
        o = _Obj(data, path, cls)
        number = o.field("number", _int)
        kind = o.field("kind", _enum(VersionKind))
        algorithm_version = o.field("algorithm_version", _text_plus)
        ladder_version = o.field("ladder_version", _text_plus)
        created_at = o.field("created_at", _time)
        frozen_at = o.field("frozen_at", _time, optional=True)
        closed_at = o.field("closed_at", _time, optional=True)
        known = algorithm_version == ROB2_ALGORITHM_VERSION
        domains: list[ReaderDomain] = []
        first: dict[tuple[Domain, int | None], str] = {}
        for item, p in o.items("domains"):
            d = ReaderDomain.from_dict(item, p, n_outcomes=n_outcomes, rules_known=known)
            _no_repeat(first, (d.domain, d.outcome), p)
            domains.append(d)
        overalls: list[ReaderOverall] = []
        first_overall: dict[int, str] = {}
        for item, p in o.items("overalls"):
            ov = ReaderOverall.from_dict(item, p, n_outcomes=n_outcomes)
            _no_repeat(first_overall, ov.outcome, f"{p}.outcome")
            overalls.append(ov)
        if number != index:
            _fail(o.at("number"), f"is not {index}")
        if kind is not (VersionKind.FIRST_RECORD if index == 0 else VersionKind.AFTER_REVEAL):
            _fail(o.at("kind"), f"must be {'first_record' if index == 0 else 'after_reveal'}")
        return cls(
            number,
            kind,
            algorithm_version,
            ladder_version,
            created_at,
            frozen_at,
            closed_at,
            tuple(domains),
            tuple(overalls),
        )


def _check_result(o: _Obj, outcome: AppraisalOutcome | OutcomeRecord) -> None:
    """Hold an outcome's result to what ``ReportedResult.validate()`` accepts (#894).

    A result is wholly absent, or has its measure, scale and estimate; then
    both bounds or neither, a ratio above 0, and the estimate within its bounds.
    """
    estimate, low, high = outcome.estimate, outcome.ci_low, outcome.ci_high
    if outcome.measure is None or outcome.scale is None or estimate is None:
        parts = (outcome.measure, outcome.scale, estimate, low, high)
        if any(part is not None for part in (*parts, outcome.ci_level, outcome.n_analysed)):
            _fail(o.path, "has a result without its measure, scale or estimate")
        return
    if low is not None and high is None:
        _fail(o.at("ci_low"), "is given without ci_high")
    if high is not None and low is None:
        _fail(o.at("ci_high"), "is given without ci_low")
    if outcome.scale is EffectScale.RATIO:
        for name, value in (("estimate", estimate), ("ci_low", low), ("ci_high", high)):
            if value is not None and value <= 0:
                _fail(o.at(name), "is not above 0 on the ratio scale")
    if low is not None and low > estimate:
        _fail(o.at("ci_low"), "is above estimate")
    if high is not None and high < estimate:
        _fail(o.at("ci_high"), "is below estimate")


@dataclass(frozen=True)
class AppraisalOutcome(_Wire):
    """An outcome the reviewer confirmed for the appraisal."""

    name: str
    timepoint: str | None
    measure: str | None
    scale: EffectScale | None
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    ci_level: float | None
    n_analysed: int | None
    from_proposed: int | None

    @classmethod
    def from_dict(cls, data: Any, path: str) -> AppraisalOutcome:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        outcome = cls(
            o.field("name", _text_plus),
            o.field("timepoint", _text, optional=True),
            o.field("measure", _text, optional=True),
            o.field("scale", _enum(EffectScale), optional=True),
            o.field("estimate", _num, optional=True),
            o.field("ci_low", _num, optional=True),
            o.field("ci_high", _num, optional=True),
            o.field("ci_level", _level, optional=True),
            o.field("n_analysed", _count, optional=True),
            o.field("from_proposed", _int, optional=True),
        )
        _check_result(o, outcome)
        return outcome


@dataclass(frozen=True)
class Appraisal(_Wire):
    """One reviewer's appraisal of one paper, with its versions."""

    uuid: str
    paper: PaperRef
    blind: bool
    expertise_at_start: Expertise | None
    started_at: str
    confirmed_at: str | None
    revealed_at: str | None
    saved_at: str | None
    set_aside_at: str | None
    design: str | None
    rct_layout: str | None
    outcomes: tuple[AppraisalOutcome, ...]
    paired_runs: tuple[str, ...]
    compared_run: str | None
    versions: tuple[AppraisalVersion, ...]

    @classmethod
    def from_dict(cls, data: Any, path: str) -> Appraisal:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        uuid = o.field("uuid", _uuid)
        paper = o.field("paper", PaperRef.from_dict)
        blind = o.field("blind", _bool)
        expertise = o.field("expertise_at_start", _enum(Expertise), optional=True)
        started_at = o.field("started_at", _time)
        confirmed_at = o.field("confirmed_at", _time, optional=True)
        revealed_at = o.field("revealed_at", _time, optional=True)
        saved_at = o.field("saved_at", _time, optional=True)
        set_aside_at = o.field("set_aside_at", _time, optional=True)
        design = o.field("design", _text_plus, optional=True)
        rct_layout = o.field("rct_layout", _text_plus, optional=True)
        outcomes: list[AppraisalOutcome] = []
        seen_from: dict[int, str] = {}
        for item, p in o.items("outcomes"):
            oc = AppraisalOutcome.from_dict(item, p)
            if oc.from_proposed is not None:
                _no_repeat(seen_from, oc.from_proposed, f"{p}.from_proposed")
            outcomes.append(oc)
        paired: list[str] = []
        seen: dict[str, str] = {}
        for item, p in o.items("paired_runs"):
            run = _uuid(item, p)
            _no_repeat(seen, run, p)
            paired.append(run)
        compared = o.field("compared_run", _uuid, optional=True)
        versions = tuple(
            AppraisalVersion.from_dict(item, p, index=i, n_outcomes=len(outcomes))
            for i, (item, p) in enumerate(o.items("versions"))
        )
        if compared is not None and compared not in paired:
            _fail(o.at("compared_run"), "is not one of paired_runs")
        return cls(
            uuid,
            paper,
            blind,
            expertise,
            started_at,
            confirmed_at,
            revealed_at,
            saved_at,
            set_aside_at,
            design,
            rct_layout,
            tuple(outcomes),
            tuple(paired),
            compared,
            versions,
        )


# --- the machine's side ----------------------------------------------------------


@dataclass(frozen=True)
class QuoteRecord(_Wire):
    """A quote found in the paper: the paper's own span, never the model's copy.

    ``role`` (what the quote was for, such as ``quote`` or ``second_look``) is
    text, not a closed list: the prompts name the roles, and a later prompt's
    new role must not lock an older reader out.
    """

    role: str
    text: str
    start: int
    end: int
    similarity: float
    exact: bool

    @classmethod
    def from_dict(cls, data: Any, path: str) -> QuoteRecord:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        role = o.field("role", _text_plus)
        text = o.field("text", _text_plus)
        start, end = o.field("start", _int), o.field("end", _int)
        similarity = o.field("similarity", _similarity)
        exact = o.field("exact", _bool)
        _check_span(o, start, end, text)
        return cls(role, text, start, end, similarity, exact)


@dataclass(frozen=True)
class ContradictedRecord(_Wire):
    """A quote the paper contradicts."""

    quote: str
    contradiction: str

    @classmethod
    def from_dict(cls, data: Any, path: str) -> ContradictedRecord:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(o.field("quote", _text_plus), o.field("contradiction", _text_plus))


@dataclass(frozen=True)
class Lost(_Wire):
    """What happened to the model's quotes; merged into the object that has them."""

    quotes: tuple[QuoteRecord, ...]
    quotes_not_found: tuple[str, ...]
    quotes_contradicted: tuple[ContradictedRecord, ...]
    quotes_dropped: int

    @classmethod
    def read(cls, o: _Obj) -> Lost:
        """Read the Lost members of *o* (which has already refused unknown members)."""
        return cls(
            o.list("quotes", QuoteRecord.from_dict),
            o.list("quotes_not_found", _text_plus),
            o.list("quotes_contradicted", ContradictedRecord.from_dict),
            o.field("quotes_dropped", _int),
        )


@dataclass(frozen=True)
class DesignResult(_Wire):
    """The result of a design step."""

    design: str
    rct_layout: str | None
    reasoning: str
    lost: Lost

    @classmethod
    def from_dict(cls, data: Any, path: str) -> DesignResult:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("design", _text_plus),
            o.field("rct_layout", _text_plus, optional=True),
            o.field("reasoning", _text),
            Lost.read(o),
        )


@dataclass(frozen=True)
class OutcomeRecord(_Wire):
    """An outcome the machine proposed."""

    name: str
    timepoint: str | None
    measure: str | None
    scale: EffectScale | None
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    ci_level: float | None
    n_analysed: int | None
    result_error: str | None
    lost: Lost

    @classmethod
    def from_dict(cls, data: Any, path: str) -> OutcomeRecord:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        outcome = cls(
            o.field("name", _text_plus),
            o.field("timepoint", _text, optional=True),
            o.field("measure", _text, optional=True),
            o.field("scale", _enum(EffectScale), optional=True),
            o.field("estimate", _num, optional=True),
            o.field("ci_low", _num, optional=True),
            o.field("ci_high", _num, optional=True),
            o.field("ci_level", _level, optional=True),
            o.field("n_analysed", _count, optional=True),
            o.field("result_error", _text_plus, optional=True),
            Lost.read(o),
        )
        _check_result(o, outcome)
        if outcome.result_error is not None and outcome.estimate is not None:
            _fail(o.at("result_error"), "is given with a result")
        return outcome


@dataclass(frozen=True)
class OutcomesResult(_Wire):
    """The result of an outcomes step."""

    outcomes: tuple[OutcomeRecord, ...]

    @classmethod
    def from_dict(cls, data: Any, path: str) -> OutcomesResult:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(o.list("outcomes", OutcomeRecord.from_dict))


@dataclass(frozen=True)
class MachineAnswerRecord(_Wire):
    """The machine's answer to one signalling question (never ``null``)."""

    question: str
    answer: Answer
    reasoning: str
    lost: Lost

    @classmethod
    def from_dict(
        cls, data: Any, path: str, *, domain: Domain, rules_known: bool
    ) -> MachineAnswerRecord:
        """Read and check the wire form at *path*; *rules_known* adds the RoB 2 rules."""
        o = _Obj(data, path, cls)
        question = o.field("question", _question)
        answer = o.field("answer", _enum(Answer))
        reasoning = o.field("reasoning", _text)
        lost = Lost.read(o)
        if rules_known:
            _check_rules(o, domain, question, answer)
        return cls(question, answer, reasoning, lost)


@dataclass(frozen=True)
class FactRecord(_Wire):
    """A fact the machine collected for domain 5."""

    fact: str
    claimed: bool
    verdict: str
    lost: Lost

    @classmethod
    def from_dict(cls, data: Any, path: str) -> FactRecord:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("fact", _text_plus),
            o.field("claimed", _bool),
            o.field("verdict", _text_plus),
            Lost.read(o),
        )


@dataclass(frozen=True)
class SecondLook(_Wire):
    """Whether a second look at a measurement was asked, and how it ended."""

    asked: bool
    retryable: bool
    error: str | None
    status: int | None

    @classmethod
    def from_dict(cls, data: Any, path: str) -> SecondLook:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        look = cls(
            o.field("asked", _bool),
            o.field("retryable", _bool),
            o.field("error", _text_plus, optional=True),
            o.field("status", _http_status, optional=True),
        )
        if look.error is None and (look.retryable or look.status is not None):
            _fail(path, "is retryable or has a status without an error")
        return look


@dataclass(frozen=True)
class MeasurementRecord(_Wire):
    """A measurement the machine looked at for domain 5."""

    label: str
    second_look: SecondLook
    lost: Lost

    @classmethod
    def from_dict(cls, data: Any, path: str) -> MeasurementRecord:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("label", _text_plus),
            o.field("second_look", SecondLook.from_dict),
            Lost.read(o),
        )


@dataclass(frozen=True)
class AnalysisRecord(_Wire):
    """Whether the analysis differs from the plan."""

    differs: bool
    lost: Lost

    @classmethod
    def from_dict(cls, data: Any, path: str) -> AnalysisRecord:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(o.field("differs", _bool), Lost.read(o))


@dataclass(frozen=True)
class D5Record(_Wire):
    """What the machine looked at for domain 5."""

    facts: tuple[FactRecord, ...]
    measurements: tuple[MeasurementRecord, ...]
    analysis: AnalysisRecord | None

    @classmethod
    def from_dict(cls, data: Any, path: str) -> D5Record:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.list("facts", FactRecord.from_dict),
            o.list("measurements", MeasurementRecord.from_dict),
            o.field("analysis", AnalysisRecord.from_dict, optional=True),
        )


@dataclass(frozen=True)
class DomainRecord(_Wire):
    """The result of a domain step."""

    judgement: Judgement
    ignored: tuple[str, ...]
    facts_outcome: str | None
    answers: tuple[MachineAnswerRecord, ...]
    d5: D5Record | None

    @classmethod
    def from_dict(cls, data: Any, path: str, *, domain: Domain, rules_known: bool) -> DomainRecord:
        """Read and check the wire form at *path*, the result of a *domain* step."""
        o = _Obj(data, path, cls)
        judgement = o.field("judgement", _enum(Judgement))
        ignored = o.list("ignored", _question)
        facts_outcome = o.field("facts_outcome", _text_plus, optional=True)
        seen: dict[str, str] = {}
        answers = []
        for item, p in o.items("answers"):
            a = MachineAnswerRecord.from_dict(item, p, domain=domain, rules_known=rules_known)
            _no_repeat(seen, a.question, f"{p}.question")
            answers.append(a)
        if o.raw("d5") is not None and domain is not Domain.D5:
            _fail(o.at("d5"), "is only for D5")
        d5 = o.field("d5", D5Record.from_dict, optional=True)
        return cls(judgement, ignored, facts_outcome, tuple(answers), d5)


class EscalationState(Enum):
    """How the escalation question went."""

    NOT_NEEDED = "not_needed"
    ASKED = "asked"
    FAILED = "failed"


@dataclass(frozen=True)
class EscalationResult(_Wire):
    """The result of an escalation step."""

    escalation: EscalationState
    escalate: bool | None
    reasoning: str | None
    overall: Judgement | None
    ladder: LadderRecord | None

    @classmethod
    def from_dict(cls, data: Any, path: str) -> EscalationResult:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("escalation", _enum(EscalationState)),
            o.field("escalate", _bool, optional=True),
            o.field("reasoning", _text, optional=True),
            o.field("overall", _enum(Judgement), optional=True),
            o.field("ladder", LadderRecord.from_dict, optional=True),
        )


StepResult = DesignResult | OutcomesResult | DomainRecord | EscalationResult
"""A step's result; which one follows the step's ``kind``."""


class StepKind(Enum):
    """What a step of a machine run does."""

    DESIGN = "design"
    OUTCOMES = "outcomes"
    DOMAIN = "domain"
    ESCALATION = "escalation"


class StepStatus(Enum):
    """Where a step stands."""

    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class StepFailure(_Wire):
    """Why a step failed."""

    message: str
    retryable: bool
    status: int | None

    @classmethod
    def from_dict(cls, data: Any, path: str) -> StepFailure:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("message", _text_plus),
            o.field("retryable", _bool),
            o.field("status", _http_status, optional=True),
        )


def _valid_step(kind: StepKind, domain: Domain | None, outcome: int | None) -> bool:
    """Whether (kind, domain, outcome) is one of the combinations a step may have."""
    if kind in (StepKind.DESIGN, StepKind.OUTCOMES):
        return domain is None and outcome is None
    if kind is StepKind.DOMAIN:
        if domain is Domain.D1:
            return outcome is None
        return domain is not None and outcome is not None
    return domain is None and outcome is not None


@dataclass(frozen=True)
class RunStep(_Wire):
    """One step of a machine run.

    ``outcome`` indexes the confirmed ``outcomes`` of the appraisal the run is
    paired with, or, for an unpaired run, its own outcomes step's ``outcomes``.
    """

    kind: StepKind
    domain: Domain | None
    outcome: int | None
    status: StepStatus
    condensed: bool | None
    failure: StepFailure | None
    result: StepResult | None

    @classmethod
    def from_dict(cls, data: Any, path: str, *, rules_known: bool) -> RunStep:
        """Read and check the wire form at *path* (*rules_known* of its run)."""
        o = _Obj(data, path, cls)
        kind = o.field("kind", _enum(StepKind))
        domain = o.field("domain", _enum(Domain), optional=True)
        outcome = o.field("outcome", _int, optional=True)
        if not _valid_step(kind, domain, outcome):
            _fail(path, "is not a valid step (kind, domain, outcome)")
        status = o.field("status", _enum(StepStatus))
        condensed = o.field("condensed", _bool, optional=True)
        failure = o.field("failure", StepFailure.from_dict, optional=True)
        raw = o.raw("result")
        if status is StepStatus.FAILED and failure is None:
            _fail(o.at("failure"), "is missing on a failed step")
        if failure is not None and status is StepStatus.DONE:
            _fail(o.at("failure"), "is only for a pending or failed step")
        if (status is StepStatus.DONE) != (raw is not None):
            _fail(o.at("result"), "must be present exactly when status is done")
        result: StepResult | None = None
        if raw is not None:
            p = o.at("result")
            if kind is StepKind.DESIGN:
                result = DesignResult.from_dict(raw, p)
            elif kind is StepKind.OUTCOMES:
                result = OutcomesResult.from_dict(raw, p)
            elif kind is StepKind.DOMAIN:
                assert domain is not None
                result = DomainRecord.from_dict(raw, p, domain=domain, rules_known=rules_known)
            else:
                result = EscalationResult.from_dict(raw, p)
        return cls(kind, domain, outcome, status, condensed, failure, result)


class RunStatus(Enum):
    """Whether a machine run went all the way."""

    INCOMPLETE = "incomplete"
    COMPLETE = "complete"


class RunKind(Enum):
    """How far a run got, set as soon as it is known, whatever its ``status``.

    An incomplete run may be assessed: a failed second look keeps a run with every
    step done incomplete.  So ``kind`` is not checked against ``status``.
    """

    NOT_COVERED = "not_covered"
    NO_PRIMARY_OUTCOME = "no_primary_outcome"
    ASSESSED = "assessed"


@dataclass(frozen=True)
class RunVersions(_Wire):
    """The prompt, algorithm and ladder versions a run used; settings are carried as data."""

    design_prompt: int
    outcome_prompt: int
    rob2_prompt: int
    algorithm: str
    ladder: str
    ladder_settings: dict[str, Any]

    @classmethod
    def from_dict(cls, data: Any, path: str) -> RunVersions:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        return cls(
            o.field("design_prompt", _int),
            o.field("outcome_prompt", _int),
            o.field("rob2_prompt", _int),
            o.field("algorithm", _text_plus),
            o.field("ladder", _text_plus),
            o.field("ladder_settings", _object),
        )


def _check_own_outcomes(steps: list[RunStep], paths: list[str]) -> None:
    """An unpaired run's step outcomes index its own done outcomes step's outcomes.

    A paired run's steps index the appraisal's confirmed outcomes instead
    (``_check_pairing``, when the appraisal is in the file).  An unpaired run is
    checked only once its outcomes step is done: before that it has no outcomes to
    index.
    """
    proposed = next(
        (s.result.outcomes for s in steps if isinstance(s.result, OutcomesResult)), None
    )
    if proposed is None:
        return
    for s, path in zip(steps, paths, strict=True):
        if s.outcome is not None and s.outcome >= len(proposed):
            _fail(f"{path}.outcome", "is not an index into outcomes")


def _check_pairing(
    run: MachineRun,
    path: str,
    appraisals: list[Appraisal],
    named: dict[str, int],
    listing: dict[str, list[int]],
) -> None:
    """A run against the appraisals in the file (read after its uuid's repeat check).

    A run's ``appraisal``, when in the file, must list the run in its
    ``paired_runs`` and be on the same text, and the run's step outcomes index its
    confirmed ``outcomes``; every appraisal in the file that lists the run must be
    the one the run names.  When the run is that appraisal's first paired run and
    its outcomes step is done, each confirmed outcome's ``from_proposed`` indexes
    the step's ``outcomes`` (#838).  A record not in the file is not checked.

    *named* is each appraisal's index by uuid (the uuids are unique by then), and
    *listing* the indexes, in file order, of the appraisals whose ``paired_runs``
    names a run: looked up, not scanned, so a file is not read in time quadratic
    in its records (#907).
    """
    at = f"{path}.appraisal"
    k = named.get(run.appraisal) if run.appraisal is not None else None
    listed = listing.get(run.uuid, [])
    if k is not None and k not in listed:
        _fail(at, f"names appraisals[{k}], whose paired_runs leaves this run out")
    for other in listed:
        if other != k:
            _fail(at, f"is not appraisals[{other}].uuid, whose paired_runs names this run")
    if k is None:
        return
    a = appraisals[k]
    if run.paper.text.sha256 != a.paper.text.sha256:
        _fail(f"{path}.paper.text.sha256", f"differs from appraisals[{k}].paper.text.sha256")
    for j, s in enumerate(run.steps):
        if s.outcome is not None and s.outcome >= len(a.outcomes):
            _fail(f"{path}.steps[{j}].outcome", "is not an index into outcomes")
    if a.paired_runs[0] != run.uuid:
        return
    for j, s in enumerate(run.steps):
        if isinstance(s.result, OutcomesResult):
            for i, oc in enumerate(a.outcomes):
                if oc.from_proposed is not None and oc.from_proposed >= len(s.result.outcomes):
                    _fail(
                        f"appraisals[{k}].outcomes[{i}].from_proposed",
                        f"is not an index into {path}.steps[{j}].result.outcomes",
                    )


@dataclass(frozen=True)
class MachineRun(_Wire):
    """One machine run over one paper."""

    uuid: str
    paper: PaperRef
    model: str
    created_at: str
    status: RunStatus
    kind: RunKind | None
    too_long: bool
    versions: RunVersions
    appraisal: str | None
    steps: tuple[RunStep, ...]

    @classmethod
    def from_dict(cls, data: Any, path: str) -> MachineRun:
        """Read and check the wire form at *path*."""
        o = _Obj(data, path, cls)
        uuid = o.field("uuid", _uuid)
        paper = o.field("paper", PaperRef.from_dict)
        model = o.field("model", _text_plus)
        created_at = o.field("created_at", _time)
        status = o.field("status", _enum(RunStatus))
        kind = o.field("kind", _enum(RunKind), optional=True)
        too_long = o.field("too_long", _bool)
        versions = o.field("versions", RunVersions.from_dict)
        appraisal = o.field("appraisal", _uuid, optional=True)
        known = versions.algorithm == ROB2_ALGORITHM_VERSION
        items = o.items("steps")
        steps: list[RunStep] = []
        seen: dict[tuple[StepKind, Domain | None, int | None], str] = {}
        for item, p in items:
            s = RunStep.from_dict(item, p, rules_known=known)
            _no_repeat(seen, (s.kind, s.domain, s.outcome), p)
            steps.append(s)
        if appraisal is None:
            _check_own_outcomes(steps, [p for _, p in items])
        return cls(
            uuid,
            paper,
            model,
            created_at,
            status,
            kind,
            too_long,
            versions,
            appraisal,
            tuple(steps),
        )


# --- the file ----------------------------------------------------------------------


@dataclass(frozen=True)
class AppraisalFile(_Wire):
    """A whole appraisal file; ``format`` and ``format_version`` are written as
    :data:`FORMAT` and :data:`FORMAT_VERSION`, the only ones read."""

    export: ExportInfo
    reviewer: Reviewer
    appraisals: tuple[Appraisal, ...]
    machine_runs: tuple[MachineRun, ...]

    @classmethod
    def from_dict(cls, data: Any, path: str = "") -> AppraisalFile:
        """Read and check the wire form: ``format`` and ``format_version`` first."""
        o = _Obj(data, path, cls, defer_unknown=True)
        o.names = ("format", "format_version", *o.names)  # written as constants, not fields
        if o.raw("format") != FORMAT:
            _fail(o.at("format"), f"is not {FORMAT}")
        version = o.raw("format_version")
        if isinstance(version, bool) or not isinstance(version, int):
            _fail(o.at("format_version"), "is not a whole number")
        if version > FORMAT_VERSION:
            _fail(
                o.at("format_version"),
                f"{version} is newer than this reader's {FORMAT_VERSION}; update bmlib",
            )
        if version < FORMAT_VERSION:
            _fail(o.at("format_version"), "is not a known version")
        o.refuse_unknown()
        export = o.field("export", ExportInfo.from_dict)
        reviewer = o.field("reviewer", Reviewer.from_dict)
        appraisals: list[Appraisal] = []
        seen: dict[str, str] = {}
        for item, p in o.items("appraisals"):
            a = Appraisal.from_dict(item, p)
            _no_repeat(seen, a.uuid, f"{p}.uuid")
            appraisals.append(a)
        named = {a.uuid: k for k, a in enumerate(appraisals)}
        listing: dict[str, list[int]] = {}
        for k, a in enumerate(appraisals):
            for paired in a.paired_runs:
                listing.setdefault(paired, []).append(k)
        runs: list[MachineRun] = []
        seen_runs: dict[str, str] = {}
        for item, p in o.items("machine_runs"):
            r = MachineRun.from_dict(item, p)
            _no_repeat(seen_runs, r.uuid, f"{p}.uuid")
            _check_pairing(r, p, appraisals, named, listing)
            runs.append(r)
        return cls(export, reviewer, tuple(appraisals), tuple(runs))

    def to_dict(self) -> dict[str, Any]:
        """The JSON-ready dict of the file, ``format`` and ``format_version`` first."""
        return {"format": FORMAT, "format_version": FORMAT_VERSION, **_to_wire(self)}


@dataclass(frozen=True)
class AppraisalFileRead:
    """What reading a file gives.

    Attributes:
        file: The file.
        rules_not_checked: The uuids (appraisals first, in file order) whose RoB 2
            rules were not checked because their algorithm version is not this
            bmlib's :data:`ROB2_ALGORITHM_VERSION`: an appraisal with any such
            version, a run whose ``versions.algorithm`` differs.
    """

    file: AppraisalFile
    rules_not_checked: list[str]


def _refuse_constant(name: str) -> NoReturn:
    """``json.loads``'s hook for NaN, Infinity and -Infinity: JSON has none."""
    raise ValueError(name)


def _parse_int(text: str) -> int | float:
    """``json.loads``'s hook for integers, as serde_json reads them.

    An integer in 0..=2^64-1 or -2^63..-1 stays an integer; ``-0`` and any other
    integer becomes a float (and a float that is not finite is refused).
    """
    if text == "-0":
        return -0.0
    n = int(text)
    if I64_MIN <= n <= U64_MAX:
        return n
    return _parse_float(text)


def _parse_float(text: str) -> float:
    """``json.loads``'s hook for numbers with a fraction or exponent: finite only."""
    x = float(text)
    if x != x or x in (float("inf"), float("-inf")):
        raise ValueError(text)
    return x


class _Repeated(dict[str, Any]):
    """An object that gives a member name twice, with every pair as it was written."""

    def __init__(self, pairs: list[tuple[str, Any]]) -> None:
        super().__init__(pairs)
        self.pairs = pairs


def _object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """``json.loads``'s hook for an object: one that repeats a name keeps every copy."""
    members = dict(pairs)
    return members if len(members) == len(pairs) else _Repeated(pairs)


def _check_json(root: Any) -> bool:
    """Refuse (as ``ValueError``) what serde_json would: nesting too deep, text that is not UTF-8.

    Walks without recursing, through every copy of a repeated member (serde_json
    checks each as it parses).  A lone surrogate in a string or a member name
    cannot be encoded to UTF-8; a container at depth ``NESTING_LIMIT`` or more is
    too deep.

    Returns:
        Whether an object gives a member name twice.
    """
    repeated = False
    stack: list[tuple[Any, int]] = [(root, 1)]
    while stack:
        v, depth = stack.pop()
        if isinstance(v, str):
            v.encode("utf-8")
        elif isinstance(v, list | dict):
            if depth >= NESTING_LIMIT:
                raise ValueError("nested too deep")
            if isinstance(v, dict):
                repeated = repeated or isinstance(v, _Repeated)
                for key, item in v.pairs if isinstance(v, _Repeated) else v.items():
                    key.encode("utf-8")
                    stack.append((item, depth + 1))
            else:
                stack.extend((item, depth + 1) for item in v)
    return repeated


def _join_path(path: Any) -> str:
    """The text of a path held as parent links: ``None``, or (its parent's, a name or index).

    A name is written as :func:`_shown` gives it.
    """
    parts: list[str | int] = []
    while path is not None:
        path, part = path
        parts.append(part)
    text = ""
    for part in reversed(parts):
        if isinstance(part, int):
            text = f"{text}[{part}]"
        else:
            text = f"{text}.{_shown(part)}" if text else _shown(part)
    return text


def _refuse_repeated(root: Any) -> None:
    """Refuse the repeated member name whose second copy comes first in the text (#828).

    The path is the object's.  Walks without recursing, as :func:`_check_json`
    does, so the reader needs no more of the caller's stack for a deep file.  A
    path is held as parent links and joined only for the refusal, so a long name
    over a long list costs no copy of the name per item (#907).
    """
    # (value, its path), or (a repeated name, its object's path, True): a refusal
    # that waits until the members written before the second copy have been walked.
    stack: list[tuple[Any, Any, bool]] = [(root, None, False)]
    while stack:
        v, path, refuse = stack.pop()
        if refuse:
            _fail(_join_path(path), f'has a repeated field "{_shown(v)}"')
        found: list[tuple[Any, Any, bool]] = []
        if isinstance(v, list):
            found = [(item, (path, i), False) for i, item in enumerate(v)]
        elif isinstance(v, dict):
            seen: set[str] = set()
            for key, item in v.pairs if isinstance(v, _Repeated) else v.items():
                if key in seen:
                    found.append((key, path, True))
                    break
                seen.add(key)
                found.append((item, (path, key), False))
        stack.extend(reversed(found))


def read_appraisal_file(data: bytes) -> AppraisalFileRead:
    """Read an appraisal file.

    Raises:
        AppraisalFileError: The first fault, ``<path>: <reason>``.
    """
    if len(data) > MAX_APPRAISAL_FILE_BYTES:
        _fail("", f"is larger than {MAX_APPRAISAL_FILE_BYTES} bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        _fail("", "is not UTF-8", f"byte {exc.start}")
    try:
        wire = json.loads(
            text,
            parse_constant=_refuse_constant,
            parse_int=_parse_int,
            parse_float=_parse_float,
            object_pairs_hook=_object_pairs,
        )
        repeated = _check_json(wire)
    except json.JSONDecodeError as exc:
        _fail("", "is not JSON", f"line {exc.lineno}, column {exc.colno}")
    # NaN, a number too large, nesting too deep, a lone surrogate: no position
    except (ValueError, RecursionError):
        _fail("", "is not JSON")
    if repeated:
        _refuse_repeated(wire)
    file = AppraisalFile.from_dict(wire)
    unchecked = [a.uuid for a in file.appraisals if not all(v.rules_known for v in a.versions)]
    unchecked += [
        r.uuid for r in file.machine_runs if r.versions.algorithm != ROB2_ALGORITHM_VERSION
    ]
    return AppraisalFileRead(file, unchecked)


def write_appraisal_file(file: AppraisalFile) -> bytes:
    """The UTF-8 JSON of *file*, after the reader's own checks on it.

    Raises:
        AppraisalFileError: What :func:`read_appraisal_file` would say of it.  A
            ``num`` that is not finite is named, ``<path>: is not a number``;
            what cannot be written elsewhere is ``file: is not JSON``.
    """
    wire: dict[str, Any] | None = None
    data: bytes | None = None
    try:
        wire = file.to_dict()
        data = json.dumps(wire, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    # a num not finite, NaN in ladder_settings, a lone surrogate, a value JSON cannot hold
    except (ValueError, TypeError, RecursionError, OverflowError):
        pass
    try:
        if data is None:
            _fail("", "is not JSON")
        read_appraisal_file(data)  # the reader's checks, on the very bytes (size cap first)
    except AppraisalFileError as exc:
        if wire is not None and exc.reason == "is not JSON":
            AppraisalFile.from_dict(wire)  # names a num not finite or too large (#830)
        raise
    return data
