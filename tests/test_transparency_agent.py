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

"""Tests for the transparency agent: ``assess``, ``recheck`` and the prompts they send."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from bmlib.agents.base import JSON_CORRECTION_NOTE
from bmlib.context_processor import (
    ExtractionResult,
    LLMChunkProcessor,
    ProcessingConfig,
    ProcessingResult,
    ProcessingStatus,
)
from bmlib.llm.data_types import LLMResponse
from bmlib.quality.design_agent import ProposalError, ProposalErrorKind
from bmlib.quality.pico_agent import (
    PICO_CONDENSE_CONSOLIDATION_PROMPT,
    PICO_CONDENSE_EXTRACTION_PROMPT,
)
from bmlib.quality.transparency_agent import (
    EMPTY_DIGEST_EXPLANATION,
    STATEMENT_DEFINITIONS,
    TRANSPARENCY_CONDENSE_QUERY,
    TRANSPARENCY_PROMPT_VERSION,
    TRANSPARENCY_SYSTEM_PROMPT,
    TRANSPARENCY_TASK_PROMPT,
    TransparencyAgent,
    transparency_prompt_chars,
)
from bmlib.quality.transparency_models import (
    ALL_STATEMENTS,
    Statement,
    StatementAssessment,
    StatementJudgement,
)

FIXTURE = Path(__file__).parent / "fixtures" / "transparency_replies.json"
FUNDING = "This study was funded by the National Heart Foundation."
REGISTRATION = "The trial was registered as NCT01234567 before enrolment."
TEXT = f"{FUNDING} {REGISTRATION}"
SIM = 0.9


def entry(statement: Statement, judgement: str = "not_reported", **extra: Any) -> dict[str, Any]:
    return {
        "statement": statement.value,
        "judgement": judgement,
        "explanation": "why",
        "quotes": [],
        "data_level": None,
        **extra,
    }


def whole_reply() -> dict[str, Any]:
    """A reply to all five statements: funding and registration reported."""
    entries = [
        entry(s, "reported", quotes=[FUNDING]) if s is Statement.FUNDING else entry(s)
        for s in ALL_STATEMENTS
    ]
    return {"statements": entries, "funders": [], "conflicts": [], "registry_ids": []}


def one_reply(statement: Statement) -> dict[str, Any]:
    return {
        "statements": [entry(statement, "reported", quotes=[REGISTRATION])],
        "funders": [],
        "conflicts": [],
        "registry_ids": [],
    }


def _response(content: str) -> LLMResponse:
    return LLMResponse(
        content=content, model="test:model", input_tokens=1, output_tokens=1, stop_reason="stop"
    )


class ScriptedCondenser:
    """A condenser that records its query and text and returns a fixed digest."""

    def __init__(self, digest: str, status: ProcessingStatus = ProcessingStatus.COMPLETED) -> None:
        self.digest = digest
        self.status = status
        self.calls: list[tuple[str, str]] = []

    def condense(
        self, query: str, text: str, label: str, config: ProcessingConfig, *, stage: str
    ) -> tuple[str, list[str], ProcessingStatus]:
        self.calls.append((query, text))
        return self.digest, [], self.status


def make_agent(*replies: Any, **kwargs: Any) -> TransparencyAgent:
    llm = MagicMock()
    responses = [_response(r if isinstance(r, str) else json.dumps(r)) for r in replies]
    llm.chat = MagicMock(side_effect=responses + [responses[-1]] * 20)
    return TransparencyAgent(llm=llm, model="test:model", **kwargs)


def sent_messages(agent: TransparencyAgent) -> list[Any]:
    """The messages of every request the agent made."""
    return [c.kwargs["messages"] for c in agent.llm.chat.call_args_list]


@pytest.fixture(autouse=True)
def _no_backoff() -> Any:
    with patch("bmlib.agents.base.time.sleep"):
        yield


def test_assess_whole_paper() -> None:
    agent = make_agent(whole_reply())

    reply = agent.assess("A trial", TEXT, min_similarity=SIM)

    assert [s.statement for s in reply.statements] == list(ALL_STATEMENTS)
    assert reply.condensed_from_chars is None
    sent = sent_messages(agent)[0]
    assert sent[0].content == TRANSPARENCY_SYSTEM_PROMPT
    assert TEXT in sent[-1].content and "Paper Title: A trial" in sent[-1].content
    assert all(STATEMENT_DEFINITIONS[s] in sent[-1].content for s in ALL_STATEMENTS)
    assert "{statements}" not in sent[-1].content
    assert [c.text for c in reply.statements[0].quoted.citations] == [FUNDING]


def test_assess_condenses_once() -> None:
    text = TEXT + " " + "Filler sentence about nothing. " * 20
    condenser = ScriptedCondenser("A digest that does not contain the quote.")
    agent = make_agent(
        whole_reply(),
        condenser=condenser,
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    reply = agent.assess("A trial", text, min_similarity=SIM)

    assert condenser.calls == [(TRANSPARENCY_CONDENSE_QUERY, text.strip())]
    assert reply.condensed_from_chars == len(text.strip())
    assert len(sent_messages(agent)) == 1
    assert "A digest that does not" in sent_messages(agent)[0][-1].content


def test_recheck_condenses_with_statement_query() -> None:
    text = TEXT + " " + "Filler sentence about nothing. " * 20
    condenser = ScriptedCondenser("A digest.")
    agent = make_agent(
        one_reply(Statement.REGISTRATION),
        condenser=condenser,
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    reply = agent.recheck("A trial", text, Statement.REGISTRATION, min_similarity=SIM)

    assert condenser.calls == [(Statement.REGISTRATION.condense_query(), text.strip())]
    assert reply.condensed_from_chars == len(text.strip())
    assert reply.statements[0].judgement.value == "reported"


def test_the_judgement_is_the_transparency_agents_own_type() -> None:
    # #911: PrismaJudgement is PRISMA's alone, and its fifth word is not one of these.
    reply = make_agent(one_reply(Statement.REGISTRATION)).recheck(
        "A trial", TEXT, Statement.REGISTRATION, min_similarity=SIM
    )

    statement = reply.statements[0]
    for read in (statement, StatementAssessment.from_dict(statement.to_dict())):
        assert type(read.model_judgement) is StatementJudgement
        assert type(read.judgement) is StatementJudgement
    assert "reported_elsewhere" not in list(StatementJudgement)


def test_recheck_over_a_fitting_text_asks_the_whole_text() -> None:
    condenser = ScriptedCondenser("unused")
    agent = make_agent(one_reply(Statement.REGISTRATION), condenser=condenser)

    reply = agent.recheck("A trial", TEXT, Statement.REGISTRATION, min_similarity=SIM)

    assert condenser.calls == [] and reply.condensed_from_chars is None
    assert TEXT in sent_messages(agent)[0][-1].content


def test_recheck_asks_one_statement() -> None:
    agent = make_agent(whole_reply())

    with pytest.raises(ProposalError) as raised:
        agent.recheck("A trial", TEXT, Statement.REGISTRATION, min_similarity=SIM)

    prompt = sent_messages(agent)[0][-1].content
    assert STATEMENT_DEFINITIONS[Statement.REGISTRATION] in prompt
    assert all(STATEMENT_DEFINITIONS[s] not in prompt for s in ALL_STATEMENTS[:-1])
    # A five-statement reply is unreadable: it names statements that were not asked.
    assert raised.value.kind is ProposalErrorKind.UNREADABLE
    assert "was not asked" in str(raised.value)


def test_quotes_are_located_in_the_whole_text_not_the_digest() -> None:
    text = "Preamble. " * 30 + TEXT + " " + "Filler sentence about nothing. " * 20
    agent = make_agent(
        whole_reply(),
        condenser=ScriptedCondenser("A digest."),
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    reply = agent.assess("A trial", text, min_similarity=SIM)

    [citation] = reply.statements[0].quoted.citations
    assert text[citation.start : citation.end] == FUNDING
    assert citation.start > 0


def test_nothing_is_cut() -> None:
    text = TEXT + " " + "x" * 200_000
    condenser = ScriptedCondenser("A digest.")
    agent = make_agent(
        whole_reply(), condenser=condenser, condense_config=ProcessingConfig(max_context_chars=500)
    )

    agent.assess("A trial", text, min_similarity=SIM)

    assert condenser.calls[0][1] == text.strip()  # the condenser got all of it
    prefix = text.strip()[:500]
    for messages in sent_messages(agent):
        assert all(prefix not in m.content for m in messages)  # no request holds a cut of it


def test_a_stop_set_before_the_call_sends_nothing() -> None:
    stop = threading.Event()
    stop.set()
    agent = make_agent(whole_reply(), stop=stop)
    with pytest.raises(ProposalError) as raised:
        agent.assess("A trial", TEXT, min_similarity=SIM)
    assert raised.value.kind is ProposalErrorKind.STOPPED
    with pytest.raises(ProposalError):
        agent.recheck("A trial", TEXT, Statement.FUNDING, min_similarity=SIM)
    agent.llm.chat.assert_not_called()


def test_empty_input_and_invalid_similarity_send_nothing() -> None:
    agent = make_agent(whole_reply())
    with pytest.raises(ProposalError) as raised:
        agent.assess("A trial", "   ", min_similarity=SIM)
    assert raised.value.kind is ProposalErrorKind.EMPTY_INPUT
    with pytest.raises(ProposalError) as raised:
        agent.recheck("A trial", None, Statement.FUNDING, min_similarity=SIM)
    assert raised.value.kind is ProposalErrorKind.EMPTY_INPUT
    for bad in (0.0, 1.5):
        with pytest.raises(ProposalError) as raised:
            agent.assess("A trial", TEXT, min_similarity=bad)
        assert raised.value.kind is ProposalErrorKind.INVALID_SIMILARITY
    agent.llm.chat.assert_not_called()


def test_partial_digest_is_refused() -> None:
    from bmlib.quality._condense import CondensationRefusedError

    class OverBudget:
        """What the map-reduce raises for a partial digest over the budget."""

        def condense(self, *args: Any, **kwargs: Any) -> Any:
            raise CondensationRefusedError(
                "the digest is 300 characters, over the 200-character budget (status: partial)"
            )

    text = TEXT + " " + "Filler sentence about nothing. " * 20
    agent = make_agent(
        whole_reply(),
        condenser=OverBudget(),
        condense_config=ProcessingConfig(max_context_chars=200),
    )
    with pytest.raises(ProposalError) as raised:
        agent.assess("A trial", text, min_similarity=SIM)
    assert raised.value.kind is ProposalErrorKind.CONDENSATION_FAILED
    assert "partial" in str(raised.value)
    agent.llm.chat.assert_not_called()


class _LostABatch:
    """A condenser whose digest lost a batch (#906)."""

    def condense(self, *args: Any, **kwargs: Any) -> Any:
        return "A digest.", ["a note"], ProcessingStatus.PARTIAL


def test_a_digest_that_lost_a_batch_is_refused() -> None:
    text = TEXT + " " + "Filler sentence about nothing. " * 20
    agent = make_agent(
        whole_reply(),
        condenser=_LostABatch(),
        condense_config=ProcessingConfig(max_context_chars=200),
    )
    with pytest.raises(ProposalError) as raised:
        agent.assess("A trial", text, min_similarity=SIM)
    assert raised.value.kind is ProposalErrorKind.CONDENSATION_FAILED
    assert "part of the text was left out of the digest (status: partial)" in str(raised.value)
    agent.llm.chat.assert_not_called()


def test_a_truncated_digest_that_fits_is_used() -> None:
    """A run stopped at the recursion ceiling read every batch, so no text was lost."""

    class Truncated:
        def condense(self, *args: Any, **kwargs: Any) -> Any:
            return "A digest.", ["a note"], ProcessingStatus.TRUNCATED

    text = TEXT + " " + "Filler sentence about nothing. " * 20
    agent = make_agent(
        whole_reply(),
        condenser=Truncated(),
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    reply = agent.assess("A trial", text, min_similarity=SIM)

    assert reply.condensed_from_chars == len(text.strip())
    assert "A digest." in sent_messages(agent)[0][-1].content


def test_an_unreadable_reply_is_asked_twice_then_refused() -> None:
    agent = make_agent({"statements": "none"})
    with pytest.raises(ProposalError) as raised:
        agent.assess("A trial", TEXT, min_similarity=SIM)
    assert raised.value.kind is ProposalErrorKind.UNREADABLE
    assert agent.llm.chat.call_count == 2


def test_a_failed_request_is_reported() -> None:
    agent = make_agent(whole_reply())
    agent.llm.chat = MagicMock(side_effect=ConnectionError("down"))
    with pytest.raises(ProposalError) as raised:
        agent.assess("A trial", TEXT, min_similarity=SIM)
    assert raised.value.kind is ProposalErrorKind.REQUEST_FAILED
    assert (raised.value.retryable, raised.value.status) == (True, None)


def test_the_prompts_ask_for_no_number() -> None:
    for word in ("score", "confidence", "quality"):
        assert word not in TRANSPARENCY_TASK_PROMPT.lower()
    assert TRANSPARENCY_PROMPT_VERSION == 1


def test_every_statement_has_a_definition_and_a_condense_query() -> None:
    for statement in ALL_STATEMENTS:
        assert statement.value in STATEMENT_DEFINITIONS[statement]
        assert statement.condense_query()
    assert len({s.condense_query() for s in ALL_STATEMENTS}) == len(ALL_STATEMENTS)
    registration = STATEMENT_DEFINITIONS[Statement.REGISTRATION]
    assert "PROSPERO" in registration and "not_applicable" in registration
    assert "whatever the design" in registration


def test_prompts_match_fixture() -> None:
    prompts = json.loads(FIXTURE.read_text(encoding="utf-8"))["prompts"]
    assert prompts["prompt_version"] == TRANSPARENCY_PROMPT_VERSION
    assert prompts["system_prompt"] == TRANSPARENCY_SYSTEM_PROMPT
    assert prompts["task_prompt"] == TRANSPARENCY_TASK_PROMPT
    assert prompts["condense_query"] == TRANSPARENCY_CONDENSE_QUERY
    assert prompts["definitions"] == {s.value: STATEMENT_DEFINITIONS[s] for s in ALL_STATEMENTS}
    assert prompts["condense_queries"] == {s.value: s.condense_query() for s in ALL_STATEMENTS}
    assert prompts["empty_digest_explanation"] == EMPTY_DIGEST_EXPLANATION


def test_transparency_prompt_chars_counts_the_longest_sent_prompt() -> None:
    for asked in (list(ALL_STATEMENTS), [Statement.REGISTRATION]):
        definitions = "\n\n".join(STATEMENT_DEFINITIONS[s] for s in asked)
        question = TRANSPARENCY_TASK_PROMPT.replace("{statements}", definitions)
        question += "\n\nPaper Title: \n\nPaper Text:\n"
        sent = len(TRANSPARENCY_SYSTEM_PROMPT) + len(question)
        sent += len("\n\n") + len(JSON_CORRECTION_NOTE)
        assert transparency_prompt_chars(asked) == sent
        for query in [TRANSPARENCY_CONDENSE_QUERY, *(s.condense_query() for s in asked)]:
            condensing = max(
                len(t.replace("{query}", query).replace("{content}", ""))
                for t in (PICO_CONDENSE_EXTRACTION_PROMPT, PICO_CONDENSE_CONSOLIDATION_PROMPT)
            )
            assert len(question) >= condensing


def _map_reduce(content: str, status: ProcessingStatus, stop: Any = None) -> Any:
    """Stand in for the map-reduce run by the agent's own condenser (``condense_text``)."""

    def process(*args: Any, **kwargs: Any) -> ProcessingResult:
        if stop is not None:
            stop.set()
        return ProcessingResult(
            final_result=ExtractionResult(content=content, confidence=1.0),
            status=status,
            total_items_processed=1,
            batches_created=1,
            recursion_levels_used=0,
            successful_batches=1,
        )

    return patch.object(LLMChunkProcessor, "process", side_effect=process)


def _long_text() -> str:
    return TEXT + " " + "Filler sentence about nothing. " * 20


def test_a_recheck_whose_digest_is_empty_reads_not_reported(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """#909: every batch read and nothing kept means the paper holds nothing on it."""
    text = _long_text()
    agent = make_agent(whole_reply(), condense_config=ProcessingConfig(max_context_chars=200))
    case = next(
        c
        for c in json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
        if c["name"] == "nothing_found"
    )

    with (
        _map_reduce(" \n ", ProcessingStatus.COMPLETED),
        caplog.at_level(logging.INFO, logger="bmlib.quality.transparency_agent"),
    ):
        reply = agent.recheck("A trial", text, Statement.DATA_AVAILABILITY, min_similarity=SIM)

    assert reply.to_dict() == {**case["expected"], "condensed_from_chars": len(text.strip())}
    agent.llm.chat.assert_not_called()
    assert [
        r.getMessage()
        for r in caplog.records
        if r.name == "bmlib.quality.transparency_agent" and r.levelno == logging.INFO
    ] == [
        "the transparency re-check of data_availability of 'A trial': the condensed paper"
        " holds nothing on it, read as not_reported"
    ]
    # An answer, not a failure: nothing claims one (#925).
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_a_recheck_reads_an_empty_digest_of_a_truncated_run() -> None:
    """A run stopped at the recursion ceiling read every batch (#906)."""
    agent = make_agent(whole_reply(), condense_config=ProcessingConfig(max_context_chars=200))

    with _map_reduce("", ProcessingStatus.TRUNCATED):
        reply = agent.recheck("A trial", _long_text(), Statement.FUNDING, min_similarity=SIM)

    assert [s.judgement.value for s in reply.statements] == ["not_reported"]


def test_an_empty_digest_that_lost_a_batch_is_still_refused() -> None:
    """#906 holds: an empty digest of a run that lost a batch proves nothing."""
    agent = make_agent(whole_reply(), condense_config=ProcessingConfig(max_context_chars=200))

    with (
        _map_reduce("", ProcessingStatus.PARTIAL),
        pytest.raises(ProposalError) as raised,
    ):
        agent.recheck("A trial", _long_text(), Statement.FUNDING, min_similarity=SIM)

    assert raised.value.kind is ProposalErrorKind.CONDENSATION_FAILED
    assert "empty digest" in str(raised.value)
    agent.llm.chat.assert_not_called()


def test_assess_still_refuses_an_empty_digest() -> None:
    agent = make_agent(whole_reply(), condense_config=ProcessingConfig(max_context_chars=200))

    with (
        _map_reduce("", ProcessingStatus.COMPLETED),
        pytest.raises(ProposalError) as raised,
    ):
        agent.assess("A trial", _long_text(), min_similarity=SIM)

    assert raised.value.kind is ProposalErrorKind.CONDENSATION_FAILED
    assert "the map-reduce produced an empty digest" in str(raised.value)


def test_a_stop_during_an_empty_recheck_wins() -> None:
    stop = threading.Event()
    agent = make_agent(
        whole_reply(), stop=stop, condense_config=ProcessingConfig(max_context_chars=200)
    )

    with (
        _map_reduce("", ProcessingStatus.COMPLETED, stop),
        pytest.raises(ProposalError) as raised,
    ):
        agent.recheck("A trial", _long_text(), Statement.FUNDING, min_similarity=SIM)

    assert raised.value.kind is ProposalErrorKind.STOPPED


def test_assess_refuses_an_empty_digest_from_a_callers_condenser() -> None:
    """#922: a caller's condenser does not pass through ``condense_text``; as in Rust."""
    agent = make_agent(
        whole_reply(),
        condenser=ScriptedCondenser(" \n "),
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    with pytest.raises(ProposalError) as raised:
        agent.assess("A trial", _long_text(), min_similarity=SIM)

    assert raised.value.kind is ProposalErrorKind.CONDENSATION_FAILED
    assert str(raised.value).endswith("the map-reduce produced an empty digest")
    agent.llm.chat.assert_not_called()


@pytest.mark.parametrize(
    ("digest", "status", "reason"),
    [
        ("A digest.", ProcessingStatus.FAILED, "the condenser's run failed"),
        ("", ProcessingStatus.FAILED, "the condenser's run failed"),
        (
            "x" * 201,
            ProcessingStatus.COMPLETED,
            "the digest is 201 characters, over the 200-character budget (status: completed)",
        ),
    ],
    ids=["failed", "failed-and-empty", "oversized"],
)
def test_assess_refuses_what_a_callers_condenser_could_not_condense(
    digest: str, status: ProcessingStatus, reason: str
) -> None:
    """#922: every rule of Rust's ``condense_checked``, in its order, for a caller's condenser."""
    agent = make_agent(
        whole_reply(),
        condenser=ScriptedCondenser(digest, status),
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    with pytest.raises(ProposalError) as raised:
        agent.assess("A trial", _long_text(), min_similarity=SIM)

    assert raised.value.kind is ProposalErrorKind.CONDENSATION_FAILED
    assert str(raised.value).endswith(f": {reason}")
    agent.llm.chat.assert_not_called()


def test_a_recheck_refuses_an_empty_digest_from_a_callers_condenser_that_failed() -> None:
    """A failed run is no answer, empty or not: Rust refuses it before looking at the digest."""
    agent = make_agent(
        whole_reply(),
        condenser=ScriptedCondenser("", ProcessingStatus.FAILED),
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    with pytest.raises(ProposalError) as raised:
        agent.recheck("A trial", _long_text(), Statement.FUNDING, min_similarity=SIM)

    assert raised.value.kind is ProposalErrorKind.CONDENSATION_FAILED
    assert str(raised.value).endswith(": the condenser's run failed")
    agent.llm.chat.assert_not_called()


def test_a_callers_digest_is_stripped_before_it_is_measured_and_sent() -> None:
    """As ``condense_text`` strips its own, and Rust strips every condenser's."""
    digest = "x" * 200
    agent = make_agent(
        whole_reply(),
        condenser=ScriptedCondenser(f"\n  {digest}  \n"),
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    agent.assess("A trial", _long_text(), min_similarity=SIM)

    (messages,) = sent_messages(agent)
    assert f"\n  {digest}" not in messages[-1].content
    assert digest in messages[-1].content


def test_a_recheck_reads_an_empty_digest_from_a_callers_condenser_as_nothing_found() -> None:
    agent = make_agent(
        whole_reply(),
        condenser=ScriptedCondenser(""),
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    reply = agent.recheck("A trial", _long_text(), Statement.FUNDING, min_similarity=SIM)

    assert [(s.judgement.value, s.explanation) for s in reply.statements] == [
        ("not_reported", EMPTY_DIGEST_EXPLANATION)
    ]
    agent.llm.chat.assert_not_called()


def test_a_recheck_refuses_an_empty_digest_from_a_callers_condenser_that_lost_a_batch() -> None:
    agent = make_agent(
        whole_reply(),
        condenser=ScriptedCondenser("", ProcessingStatus.PARTIAL),
        condense_config=ProcessingConfig(max_context_chars=200),
    )

    with pytest.raises(ProposalError) as raised:
        agent.recheck("A trial", _long_text(), Statement.FUNDING, min_similarity=SIM)

    assert raised.value.kind is ProposalErrorKind.CONDENSATION_FAILED
    assert str(raised.value).endswith("the map-reduce produced an empty digest")
    agent.llm.chat.assert_not_called()
