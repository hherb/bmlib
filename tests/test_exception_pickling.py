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

"""Every exception class bmlib defines survives a pickle round trip (#913).

A process pool pickles what a worker raised. ``BaseException.__reduce__``
rebuilds an error by calling its class with ``args``, which holds only the
message, so a class whose ``__init__`` takes its fields failed to rebuild and
the pool died with a ``TypeError`` in place of the error. The walk below finds
every module-level class, so a new one cannot be added without a sample here.
"""

from __future__ import annotations

import importlib
import inspect
import pickle
import pkgutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

import bmlib
from bmlib import secrets
from bmlib.agents import base as agents_base
from bmlib.context_processor import base as cp_base
from bmlib.context_processor import data_types as cp_types
from bmlib.context_processor import llm_processor
from bmlib.db import transactions
from bmlib.embed import embedder, model, store, vectors
from bmlib.fulltext import library_store, pdf_converter, service
from bmlib.fulltext.canonical import html
from bmlib.fulltext.meca import s3
from bmlib.library import errors as lib
from bmlib.library import records
from bmlib.llm import context_window, json_repair, model_listing, openrouter_prices, stream
from bmlib.llm.providers import anthropic
from bmlib.publications import retraction_status
from bmlib.publications.fetchers import pubmed
from bmlib.quality import (
    _condense,
    _full_text_agent,
    appraisal_file,
    design_agent,
    evidence_weight,
    pico_agent,
    pico_models,
    prisma2020_agent,
    prisma2020_parts,
    rob2_agent,
    rob2_algorithm,
)
from bmlib.transparency import analyzer

sync = importlib.import_module("bmlib.publications.sync")  # the package's ``sync`` is the function

_PROPOSAL = design_agent.ProposalError(
    design_agent.ProposalErrorKind.REQUEST_FAILED, "boom", retryable=True, status=503
)
_ROB2_RUN = rob2_agent.Rob2RunError(rob2_agent.Rob2RunErrorKind.NO_OUTCOMES, "none")

# At least one instance of every class but NEVER_BUILT, each field set away from its default.
SAMPLES: list[BaseException] = [
    agents_base.ChatJsonEmptyError("empty"),
    agents_base.ChatJsonError("bad"),
    agents_base.ChatJsonTruncatedError("cut"),
    agents_base.ChatJsonUnparseableError("garbled"),
    agents_base.ChatJsonWrongShapeError("shape"),
    agents_base.ChatStoppedError("stopped"),
    cp_base._BatchFailedError("batch"),
    cp_types.OversizedItemError("big"),
    cp_types.ProcessingStoppedError("stopped"),
    llm_processor.ModelCallError("call"),
    transactions.TransactionModeError("mode"),
    embedder.BatchDecodeError("decode"),
    embedder.ModelLoadError("load"),
    embedder.TextTooLongError(3, 9000),
    embedder.UnusableOutputError(2, vectors.VectorError("nan")),
    model.ChecksumMismatchError(Path("m.gguf"), "aa", "bb"),
    model.DownloadCancelled("cancelled"),
    model.ModelDownloadError("download"),
    model.ModelStatusError(404, "gone"),
    model.ModelTransportError("transport"),
    model._StalePartError("stale"),
    model.SizeMismatchError(Path("m.gguf"), 10, 20),
    store.ChunkSetError("set"),
    store.CorruptChunkSetError("corrupt"),
    store.IndexingCancelled("cancelled"),
    store.NotIndexedError("pmid:1"),
    store.StaleChunkSetError(["model", "recipe"]),
    store.UnidentifiedEmbedderError("who"),
    vectors.EmbedError("embed", index=4),
    vectors.EmptyTextError(5),
    vectors.VectorError("vector"),
    html.HtmlPageTooLargeError(70000),
    html.HtmlParseMemoryError(900, 100, 800),
    html.HtmlParseTimeoutError(50, 100),
    library_store.LibraryStoreFailure("store"),
    s3.S3Error(s3.S3ErrorKind.ACCESS_DENIED, "denied", status=403, code="AccessDenied"),
    pdf_converter.PDFExtractionError(pdf_converter.PDFErrorKind.ENGINE, "engine", ["warn"]),
    service.FullTextError("fulltext"),
    service.FullTextExhaustedError("exhausted", ["tier: down"], 2),
    service.FullTextUnavailableError("unavailable"),
    lib.BadIdentifier("doi", "nope"),
    lib.BadInstallation("app", "empty"),
    lib.BadName("con"),
    lib.DigestMismatch("folder", "a.pdf", "aa", "bb"),
    lib.FileClash("folder", "a.pdf"),
    lib.ForeignJats("folder", "a.xml", "pmid", "1", "2"),
    lib.Io(Path("/x"), "disk full"),
    lib.LibraryError("library"),
    lib.Missing("folder", "a.pdf"),
    lib.NewerLibrary(9),
    lib.NewerRecord("folder", "rec.json", 7),
    lib.NotALibrary(Path("/x"), "no marker"),
    lib.NotDownloaded("folder", "a.pdf"),
    lib.ReadOnly(Path("/x")),
    lib.Unreachable(Path("/x"), "offline"),
    records.RecordProblem("newer", "why", 3),
    context_window.ContextWindowError("window", provider="ollama", model="m", status=500),
    context_window.NoSuchModelError("none", provider="ollama", model="m", status=404),
    json_repair.JSONRepairError("repair"),
    model_listing.ModelListingError("listing"),
    openrouter_prices.PriceListError("prices"),
    anthropic.ThinkingRefusedError("refused", reason="not-supported"),
    stream.StreamError("stream"),
    pubmed._RootNotCoveringError("root"),
    pubmed._UnsplittableDayError(date(2024, 1, 2), 12000),
    retraction_status._UnreadableItemError("item"),
    sync._DayLockUnavailableError("lock"),
    sync._DayPartsUnreadableError("parts"),
    _condense.CondensationRefusedError("refused"),
    _condense.EmptyDigestError("empty", cp_types.ProcessingStatus.PARTIAL),
    _full_text_agent.UnreadableReplyError("reply"),
    appraisal_file.AppraisalFileError("a.json", "bad", "detail"),
    _PROPOSAL,
    evidence_weight.EvidenceWeightError(_PROPOSAL),
    evidence_weight.EvidenceWeightError(_ROB2_RUN),
    pico_agent._UnreadableReplyError("reply"),
    pico_models.PicoError(pico_models.PicoErrorKind.REQUEST_FAILED, "down", True, 429),
    prisma2020_agent.PrismaError(
        prisma2020_agent.PrismaErrorKind.REQUEST_FAILED, "down", True, 429
    ),
    prisma2020_parts.PartsError("item_too_long", "7a", 900, 800),
    _ROB2_RUN,
    rob2_agent._CallFailedError("call", retryable=True, status=502),
    rob2_algorithm.Rob2Error(
        "answer_not_allowed", question="1.1", answer=rob2_algorithm.Answer.PY, value="x"
    ),
    secrets.SecretError("locked", secrets.SecretErrorKind.AMBIGUOUS_ITEM),
    analyzer._UnclosedRegionError(("sub-article", "response")),
    analyzer._UnterminatedMarkupError("markup"),
]


# A base that cannot be built: its ``__init__`` reads ``what``, which only its subclasses set.
NEVER_BUILT: set[type[BaseException]] = {model.ModelVerificationError}


def _defined_exception_classes() -> set[type[BaseException]]:
    """Every exception class defined in a bmlib module."""
    found: set[type[BaseException]] = set()
    for info in pkgutil.walk_packages(bmlib.__path__, "bmlib."):
        module = importlib.import_module(info.name)
        for obj in vars(module).values():
            if (
                inspect.isclass(obj)
                and issubclass(obj, BaseException)
                and obj.__module__ == info.name
            ):
                found.add(obj)
    return found


def _state(exc: BaseException) -> Any:
    """What an error carries: its type, message, ``args`` and typed fields, nested errors alike.

    A field's type is compared too: a ``StrEnum`` member equals its string, ``True`` equals 1.
    """
    fields = {
        k: _state(v) if isinstance(v, BaseException) else (type(v), v) for k, v in vars(exc).items()
    }
    return type(exc), str(exc), exc.args, fields


def test_every_class_has_a_sample() -> None:
    assert _defined_exception_classes() == {type(e) for e in SAMPLES} | NEVER_BUILT


@pytest.mark.parametrize("exc", SAMPLES, ids=lambda e: type(e).__qualname__)
def test_it_survives_a_round_trip(exc: BaseException) -> None:
    exc.add_note("a note")
    back = pickle.loads(pickle.dumps(exc))
    assert _state(back) == _state(exc)


def test_an_attribute_may_refer_back_to_the_error() -> None:
    exc = lib.LibraryError("library")
    exc.me = exc  # a cycle, as a downstream subclass may make

    back = pickle.loads(pickle.dumps(exc))

    assert back.me is back
