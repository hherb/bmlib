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

"""Tests for the RoB 2 assessor: the questions, reading a domain reply, and the agent."""

from __future__ import annotations

import json
import threading
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from bmlib.agents.base import JSON_CORRECTION_NOTE
from bmlib.citations import PassageContradiction
from bmlib.context_processor import ProcessingConfig, ProcessingStatus, ProcessingStoppedError
from bmlib.llm.data_types import LLMResponse
from bmlib.quality._condense import CondensationRefusedError
from bmlib.quality._full_text_agent import step_prompt_chars
from bmlib.quality.evidence_ladder import EffectScale, ReportedResult
from bmlib.quality.outcome_agent import ProposedOutcome
from bmlib.quality.pico_agent import (
    PICO_CONDENSE_CONSOLIDATION_PROMPT,
    PICO_CONDENSE_EXTRACTION_PROMPT,
)
from bmlib.quality.pico_models import PicoContradictedQuote
from bmlib.quality.rob2_agent import (
    ROB2_SYSTEM_PROMPT,
    DomainAssessment,
    DomainFailed,
    DomainResult,
    Escalation,
    EscalationFailed,
    OutcomeRob2,
    Rob2Agent,
    Rob2Digests,
    Rob2Run,
    Rob2RunError,
    Rob2RunErrorKind,
    Rob2Step,
    combine_outcome,
    domain_prompt,
    domain_prompt_chars,
    escalation_message,
    plan_rob2,
    read_domain_reply,
    read_escalation_reply,
)
from bmlib.quality.rob2_algorithm import (
    ROB2_ALGORITHM_VERSION,
    Answer,
    Domain,
    Judgement,
    questions,
)
from bmlib.quality.rob2_d5_checks import D5_FACTS
from bmlib.quality.rob2_d5_facts import (
    D5_FACTS_SYSTEM_PROMPT,
    D5_SECOND_LOOK_SYSTEM_PROMPT,
    OtherMeasurement,
    facts_prompt,
    second_look_prompt,
)
from bmlib.quality.rob2_questions import (
    D5_OUTCOME_SWITCHING,
    ESCALATION_PROMPT,
    ROB2_CONDENSE_QUERIES,
    ROB2_PROMPT_VERSION,
    condense_query,
    domain_title,
    question_text,
)

RANDOM = "Participants were randomly assigned using a computer-generated list."
CENTRAL = "Allocation was concealed by a central web-based service."
TEXT = (
    f"{RANDOM} {CENTRAL} Baseline characteristics were similar between groups. "
    "Participants and clinicians were blinded with an identical placebo. "
    "Outcome data were available for 98% of participants. "
    "The analysis followed the registered protocol, NCT00000000, at 12 weeks. "
    "The prespecified primary outcome was systolic blood pressure at 12 weeks, analysed by the "
    "prespecified analysis of covariance."
)
SIM = 0.9

#: The paper's statement of the plan, which the D5 facts below quote.
PLANNED_BP = "The prespecified primary outcome was systolic blood pressure at 12 weeks"
#: The evidence-weight tests' outcome sentences (in their paper, not this one).
PLANNED_MORTALITY = "The primary outcome was all-cause mortality at 28 days."
PLANNED_HOSPITALISATION = "The secondary outcome was hospitalisation at 28 days."
ANCOVA = "analysed by the prespecified analysis of covariance"


def d5_facts(**claims: list[str]) -> dict[str, Any]:
    """A D5 facts reply claiming each named fact with its quotes, every other fact absent."""
    return {
        "facts": {
            f.value: {"present": f.value in claims, "quotes": claims.get(f.value, [])}
            for f in D5_FACTS
        },
        "other_measurements": [],
        "main_analysis": {"differs": False, "planned": [], "reported": []},
    }


#: D5 low on the paper's word: the measure, time point and analysis stated as
#: prespecified, no dated plan cited (5.1 PY, 5.2 PN, 5.3 PN).
D5_LOW = d5_facts(
    measure_fixed=[PLANNED_BP, PLANNED_MORTALITY, PLANNED_HOSPITALISATION],
    timepoint_fixed=[PLANNED_BP, PLANNED_MORTALITY],
    analysis_fixed=[ANCOVA],
)
#: D5 with nothing stated: 5.1-5.3 NI, some concerns.
D5_CONCERNS = d5_facts()


def entry(answer: str, *quotes: Any, reasoning: Any = "Because.") -> dict[str, Any]:
    return {"answer": answer, "quotes": list(quotes), "reasoning": reasoning}


#: Answers that make each domain low.
LOW: dict[Domain, dict[str, dict[str, Any]]] = {
    Domain.D1: {"1.1": entry("Y", RANDOM), "1.2": entry("Y", CENTRAL), "1.3": entry("N")},
    Domain.D2: {
        "2.1": entry("N"),
        "2.2": entry("N"),
        "2.3": entry("NA"),
        "2.4": entry("NA"),
        "2.5": entry("NA"),
        "2.6": entry("Y"),
        "2.7": entry("NA"),
    },
    Domain.D3: {"3.1": entry("Y"), "3.2": entry("NA"), "3.3": entry("NA"), "3.4": entry("NA")},
    Domain.D4: {"4.1": entry("N"), "4.2": entry("N"), "4.3": entry("N"), "4.4": entry("NA")},
    Domain.D5: {"5.1": entry("Y"), "5.2": entry("N"), "5.3": entry("N")},
}

#: Answers that give some concerns in D1 and in D5.
CONCERNS: dict[Domain, dict[str, dict[str, Any]]] = {
    Domain.D1: {"1.1": entry("Y"), "1.2": entry("NI"), "1.3": entry("N")},
    Domain.D5: {"5.1": entry("NI"), "5.2": entry("N"), "5.3": entry("N")},
}


def reply(domain: Domain, **overrides: Any) -> dict[str, Any]:
    """The low reply for *domain*, with ids replaced (``q2_3=...`` for ``"2.3"``)."""
    answers = dict(LOW[domain])
    for key, value in overrides.items():
        question = key[1:].replace("_", ".")
        if value is None:
            answers.pop(question, None)
        else:
            answers[question] = value
    return {"answers": answers}


def read(domain: Domain, data: Any) -> DomainAssessment:
    return read_domain_reply(domain, data, TEXT, SIM)


def refused(domain: Domain, data: Any) -> str:
    with pytest.raises(ValueError) as raised:
        read(domain, data)
    return str(raised.value)


class TestTheQuestions:
    def test_every_question_has_its_own_self_contained_text(self) -> None:
        texts = [question_text(q) for d in Domain for q in questions(d)]
        assert len(texts) == 22 and len(set(texts)) == 22
        for text in texts:
            assert "NI" in text and "previous question" not in text

    def test_every_question_says_what_each_answer_means_and_when_it_applies(self) -> None:
        # 3.3 is asked on a branch too, but always answered (see the next test).
        conditional = {"2.3", "2.4", "2.5", "2.7", "3.2", "3.4", "4.3", "4.4", "4.5"}
        for question in (q for d in Domain for q in questions(d)):
            lines = question_text(question).split("\n")
            for label in ("Y:", "PY:", "PN:", "N:", "NI:"):
                assert sum(line.startswith(label) for line in lines) == 1, (question, label)
            applies = [line for line in lines if line.startswith("Applies only when:")]
            assert len(applies) == (question in conditional), question
            assert all("answer NA" in line for line in applies), question

    def test_question_3_3_is_answered_even_when_the_amount_missing_is_unknown(self) -> None:
        # Its branch can open on 3.1 NI, so the model must not steer itself to NA.
        text = question_text("3.3")
        assert "do not answer NA" in text and "does not say how many" in text

    def test_an_unknown_id_is_refused(self) -> None:
        with pytest.raises(KeyError, match="2.9"):
            question_text("2.9")

    def test_each_domain_has_a_condense_query_and_a_title(self) -> None:
        assert [d for d, _ in ROB2_CONDENSE_QUERIES] == list(Domain)
        assert all(query for _, query in ROB2_CONDENSE_QUERIES)
        assert len({domain_title(d) for d in Domain}) == 5

    def test_the_constants(self) -> None:
        assert ROB2_PROMPT_VERSION == 5
        assert '"escalate"' in ESCALATION_PROMPT and "registered" in D5_OUTCOME_SWITCHING


class TestReadingADomainReply:
    def test_a_complete_d1_reply_is_low_with_its_quotes_located(self) -> None:
        found = read(Domain.D1, reply(Domain.D1))

        assert found.domain is Domain.D1 and found.judgement is Judgement.LOW
        assert list(found.answers) == ["1.1", "1.2", "1.3"]
        assert found.answers["1.1"].answer is Answer.Y
        assert [c.text for c in found.answers["1.1"].citations] == [RANDOM]
        assert found.answers["1.1"].citations[0].start == 0
        assert found.answers["1.1"].reasoning == "Because."
        assert found.condensed is False and found.ignored == []

    def test_na_for_an_applicable_question_fails_naming_it(self) -> None:
        bad = reply(Domain.D2, q2_1=entry("Y"), q2_3=entry("NA"))
        assert refused(Domain.D2, bad) == "answers.2.3 is applicable but not answered"

    def test_an_omitted_applicable_question_fails_naming_it(self) -> None:
        assert refused(Domain.D2, reply(Domain.D2, q2_6=None)) == (
            "answers.2.6 is applicable but not answered"
        )

    def test_ni_where_the_question_allows_none_fails_naming_it(self) -> None:
        bad = reply(Domain.D3, q3_1=entry("N"), q3_2=entry("NI"))
        assert refused(Domain.D3, bad) == "answers.3.2.answer NI is not allowed for this question"

    def test_case_and_surrounding_space_are_tolerated(self) -> None:
        found = read(Domain.D1, reply(Domain.D1, q1_1=entry(" py ")))
        assert found.answers["1.1"].answer is Answer.PY

    @pytest.mark.parametrize("label", ["Unclear", "yes", "", "N.A.", "not app"])
    def test_an_answer_outside_the_set_fails(self, label: str) -> None:
        assert refused(Domain.D1, reply(Domain.D1, q1_1=entry(label))) == (
            f'answers.1.1.answer "{label}" is not one of Y, PY, PN, N, NI, NA'
        )

    @pytest.mark.parametrize("label", ["NA", " na ", "N/A", "n/a", "n / a", "Not applicable"])
    def test_every_spelling_of_not_applicable_reads_as_na(self, label: str) -> None:
        found = read(Domain.D2, reply(Domain.D2, q2_7=entry(label)))
        assert found.ignored == [] and "2.7" not in found.answers
        assert refused(Domain.D2, reply(Domain.D2, q2_6=entry(label))) == (
            "answers.2.6 is applicable but not answered"
        )

    @pytest.mark.parametrize(
        "item", [entry("Unclear"), entry(3), "Y", entry("Y", reasoning=3)], ids=str
    )
    def test_an_unreadable_entry_on_a_question_that_does_not_apply_is_ignored(
        self, item: Any
    ) -> None:
        # 2.6 is Y in the low reply, so 2.7 is not asked.
        found = read(Domain.D2, reply(Domain.D2, q2_7=item))
        assert found.judgement is Judgement.LOW
        assert found.ignored == ["2.7"] and "2.7" not in found.answers

    def test_an_unreadable_entry_on_a_question_that_applies_still_fails(self) -> None:
        bad = reply(Domain.D2, q2_6=entry("N"), q2_7=entry("Unclear"))
        assert refused(Domain.D2, bad) == (
            'answers.2.7.answer "Unclear" is not one of Y, PY, PN, N, NI, NA'
        )

    def test_an_answer_to_a_question_that_does_not_apply_is_listed_as_ignored(self) -> None:
        found = read(Domain.D2, reply(Domain.D2, q2_7=entry("Y")))
        assert found.judgement is Judgement.LOW
        assert found.ignored == ["2.7"]
        assert "2.7" not in found.answers

    def test_an_ni_answer_without_quotes_is_kept(self) -> None:
        found = read(Domain.D1, reply(Domain.D1, q1_2=entry("NI")))
        assert found.answers["1.2"].answer is Answer.NI
        assert found.answers["1.2"].citations == []
        assert found.judgement is Judgement.SOME_CONCERNS

    def test_lost_contradicted_and_dropped_quotes_each_have_their_place(self) -> None:
        lost = "Participants were followed for a year."
        changed = "Outcome data were available for 90% of participants."
        found = read(Domain.D3, reply(Domain.D3, q3_1=entry("Y", lost, changed, "  ", 7)))
        answer = found.answers["3.1"]
        assert answer.answer is Answer.Y  # the answer stands
        assert answer.quotes_not_found == [lost]
        assert answer.contradicted == [PicoContradictedQuote(changed, PassageContradiction.NUMBER)]
        assert answer.quotes_dropped == 2

    def test_an_unknown_id_fails(self) -> None:
        assert refused(Domain.D2, reply(Domain.D2, q2_9=entry("Y"))) == (
            "answers.2.9 is not a question of D2"
        )

    @pytest.mark.parametrize(
        ("bad", "message"),
        [
            ([], "expected an object"),
            ({}, "answers is not an object"),
            ({"answers": []}, "answers is not an object"),
            ({"answers": {**LOW[Domain.D1], "1.1": "Y"}}, "answers.1.1 is not an object"),
            (
                {"answers": {**LOW[Domain.D1], "1.1": {"answer": 1}}},
                "answers.1.1.answer is not text",
            ),
            (reply(Domain.D1, q1_1=entry("Y", reasoning=3)), "answers.1.1.reasoning is not text"),
        ],
    )
    def test_a_malformed_reply_names_the_field(self, bad: Any, message: str) -> None:
        assert refused(Domain.D1, bad) == message

    def test_absent_reasoning_is_empty(self) -> None:
        found = read(Domain.D1, reply(Domain.D1, q1_3={"answer": "N"}))
        assert found.answers["1.3"].reasoning == ""

    @pytest.mark.parametrize("bad", [0.0, 1.5, True, "0.9"])
    def test_a_bad_similarity_is_refused(self, bad: Any) -> None:
        with pytest.raises(ValueError, match="min_similarity"):
            read_domain_reply(Domain.D1, reply(Domain.D1), TEXT, bad)


class TestReadingAnEscalationReply:
    def test_a_decision_with_its_reasoning(self) -> None:
        assert read_escalation_reply({"escalate": True, "reasoning": "Two."}) == Escalation(
            True, "Two."
        )
        assert read_escalation_reply({"escalate": False}) == Escalation(False, "")

    @pytest.mark.parametrize(
        ("bad", "message"),
        [
            ([], "expected an object"),
            ({}, "escalate is not true or false"),
            ({"escalate": "true"}, "escalate is not true or false"),
            ({"escalate": 1}, "escalate is not true or false"),
            ({"escalate": True, "reasoning": 2}, "reasoning is not text"),
        ],
    )
    def test_anything_but_a_boolean_is_refused(self, bad: Any, message: str) -> None:
        with pytest.raises(ValueError) as raised:
            read_escalation_reply(bad)
        assert str(raised.value) == message


# --- The agent ---

OUTCOME = ProposedOutcome(
    "Systolic blood pressure",
    "12 weeks",
    ReportedResult("mean difference", EffectScale.DIFFERENCE, -4.2, -6.1, -2.3, 0.95, 412),
)
SECOND = ProposedOutcome("Diastolic blood pressure", None, None)


def _response(content: str) -> LLMResponse:
    return LLMResponse(
        content=content, model="test:model", input_tokens=1, output_tokens=1, stop_reason="stop"
    )


def make_agent(*replies: Any, **kwargs: Any) -> Rob2Agent:
    """An agent whose model answers *replies* in order (a string is sent as is)."""
    llm = MagicMock()
    responses = [_response(r if isinstance(r, str) else json.dumps(r)) for r in replies]
    llm.chat = MagicMock(side_effect=responses)
    return Rob2Agent(llm=llm, model="test:model", **kwargs)


def low_run(outcomes: int = 1) -> list[dict[str, Any]]:
    """The replies of a run in which every domain is low (D5 from facts)."""
    return [reply(Domain.D1)] + ([reply(d) for d in list(Domain)[1:4]] + [D5_LOW]) * outcomes


def sent(agent: Rob2Agent) -> list[str]:
    return [c.kwargs["messages"][-1].content for c in agent.llm.chat.call_args_list]


class ScriptedCondenser:
    """A condenser that records its queries and returns a fixed digest."""

    def __init__(self, digest: str) -> None:
        self.digest = digest
        self.queries: list[str] = []

    def condense(
        self, query: str, text: str, label: str, config: ProcessingConfig, *, stage: str
    ) -> tuple[str, list[str], ProcessingStatus]:
        self.queries.append(query)
        return self.digest, [], ProcessingStatus.COMPLETED


@pytest.fixture(autouse=True)
def _no_backoff() -> Any:
    with patch("bmlib.agents.base.time.sleep"):
        yield


def assessed(result: DomainAssessment | DomainFailed) -> DomainAssessment:
    assert isinstance(result, DomainAssessment), result
    return result


class TestTheAgent:
    def test_one_outcome_is_five_calls_in_domain_order(self) -> None:
        agent = make_agent(*low_run())

        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)

        assert agent.llm.chat.call_count == 5
        prompts = sent(agent)
        for prompt, domain in zip(prompts[:4], list(Domain)[:4], strict=True):
            assert domain_title(domain) in prompt and TEXT in prompt
        # D5 is asked for facts, not its signalling questions (design §4.6).
        assert prompts[4] == facts_prompt("A trial", TEXT, OUTCOME)
        assert "Systolic blood pressure" not in prompts[0]
        assert all("Systolic blood pressure" in p and '"estimate":-4.2' in p for p in prompts[1:])
        assert all(D5_OUTCOME_SWITCHING not in p for p in prompts)
        systems = [c.kwargs["messages"][0].content for c in agent.llm.chat.call_args_list]
        assert systems == [ROB2_SYSTEM_PROMPT] * 4 + [D5_FACTS_SYSTEM_PROMPT]
        assert run.algorithm_version == ROB2_ALGORITHM_VERSION
        assert run.prompt_version == ROB2_PROMPT_VERSION
        assert assessed(run.study).judgement is Judgement.LOW
        [only] = run.outcomes
        assert only.outcome == "Systolic blood pressure"
        assert [assessed(d).domain for d in only.domains] == list(Domain)[1:]
        assert only.escalation is None and only.overall is Judgement.LOW

    def test_two_outcomes_are_nine_calls(self) -> None:
        agent = make_agent(*low_run(2))
        run = agent.assess("A trial", TEXT, [OUTCOME, SECOND], min_similarity=SIM)
        assert agent.llm.chat.call_count == 9
        assert [o.outcome for o in run.outcomes] == [OUTCOME.name, SECOND.name]
        assert "Diastolic blood pressure" in sent(agent)[5]
        assert all(o.overall is Judgement.LOW for o in run.outcomes)

    @pytest.mark.parametrize(
        ("escalate", "overall"), [(True, Judgement.HIGH), (False, Judgement.SOME_CONCERNS)]
    )
    def test_two_some_concerns_ask_a_sixth_question(
        self, escalate: bool, overall: Judgement
    ) -> None:
        replies = [{"answers": CONCERNS[Domain.D1]}] + [reply(d) for d in list(Domain)[1:4]]
        replies += [D5_CONCERNS, {"escalate": escalate, "reasoning": "R."}]
        agent = make_agent(*replies)

        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)

        assert agent.llm.chat.call_count == 6
        assert sent(agent)[5].startswith(ESCALATION_PROMPT)
        [only] = run.outcomes
        assert only.escalation == Escalation(escalate, "R.")
        assert only.overall is overall

    def test_an_unreadable_escalation_reply_leaves_the_outcome_not_assessed(self) -> None:
        replies = [{"answers": CONCERNS[Domain.D1]}] + [reply(d) for d in list(Domain)[1:4]]
        replies += [D5_CONCERNS, {"escalate": "yes"}, {"escalate": "yes"}]
        agent = make_agent(*replies)

        [only] = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM).outcomes

        assert agent.llm.chat.call_count == 7
        assert only.escalation is None and only.overall is None
        assert only.escalation_error is not None and "escalate" in only.escalation_error

    @pytest.mark.parametrize(
        ("code", "retryable", "status"), [(401, False, 401), (503, True, 503), (None, True, None)]
    )
    def test_a_failed_escalation_request_says_whether_to_retry_and_the_status(
        self, code: int | None, retryable: bool, status: int | None
    ) -> None:
        failure = ConnectionError("down")
        if code is not None:
            failure.status_code = code  # type: ignore[attr-defined]
        replies = [{"answers": CONCERNS[Domain.D1]}] + [reply(d) for d in list(Domain)[1:4]]
        replies += [D5_CONCERNS]
        agent = make_agent(*replies)
        responses = list(agent.llm.chat.side_effect)
        agent.llm.chat.side_effect = [*responses, failure]

        with patch("bmlib.agents.base.time.sleep"):
            [only] = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM).outcomes

        assert only.escalation_error is not None
        assert (only.escalation_retryable, only.escalation_status) == (retryable, status)

    def test_an_unreadable_escalation_is_not_retryable(self) -> None:
        replies = [{"answers": CONCERNS[Domain.D1]}] + [reply(d) for d in list(Domain)[1:4]]
        replies += [D5_CONCERNS, {"escalate": "yes"}, {"escalate": "yes"}]
        [only] = (
            make_agent(*replies).assess("A trial", TEXT, [OUTCOME], min_similarity=SIM).outcomes
        )
        assert (only.escalation_retryable, only.escalation_status) == (False, None)

    def test_an_unreadable_domain_fails_alone(self) -> None:
        bad = {"answers": {"3.1": entry("Unclear")}}
        replies = [reply(Domain.D1), reply(Domain.D2), bad, bad, reply(Domain.D4)]
        agent = make_agent(*replies, D5_LOW)

        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)

        assert agent.llm.chat.call_count == 6
        [only] = run.outcomes
        failed = only.domains[1]
        assert isinstance(failed, DomainFailed) and failed.domain is Domain.D3
        assert "answers.3.1.answer" in failed.reason
        assert [assessed(only.domains[i]).domain for i in (0, 2, 3)] == [
            Domain.D2,
            Domain.D4,
            Domain.D5,
        ]
        assert only.overall is None and only.escalation is None

    def test_a_failed_request_fails_that_domain_alone(self) -> None:
        agent = make_agent(*low_run())
        responses = list(agent.llm.chat.side_effect)
        agent.llm.chat.side_effect = [responses[0], ConnectionError("down"), *responses[2:]]

        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)

        [only] = run.outcomes
        assert isinstance(only.domains[0], DomainFailed) and only.domains[0].domain is Domain.D2
        assert only.overall is None
        assert assessed(only.domains[3]).judgement is Judgement.LOW

    @pytest.mark.parametrize(
        ("code", "retryable", "status"), [(401, False, 401), (503, True, 503), (None, True, None)]
    )
    def test_a_failed_domain_says_whether_to_retry_and_the_status(
        self, code: int | None, retryable: bool, status: int | None
    ) -> None:
        failure = ConnectionError("down")
        if code is not None:
            failure.status_code = code  # type: ignore[attr-defined]
        agent = make_agent(*low_run())
        responses = list(agent.llm.chat.side_effect)
        agent.llm.chat.side_effect = [responses[0], failure, *responses[2:]]

        with patch("bmlib.agents.base.time.sleep"):
            run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)

        failed = run.outcomes[0].domains[0]
        assert isinstance(failed, DomainFailed)
        assert (failed.retryable, failed.status) == (retryable, status)

    def test_an_unreadable_domain_is_not_retryable(self) -> None:
        bad = {"answers": {}}
        agent = make_agent(bad, bad, *[reply(d) for d in list(Domain)[1:]])
        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert isinstance(run.study, DomainFailed)
        assert (run.study.retryable, run.study.status) == (False, None)

    def test_a_request_that_failed_the_condensation_carries_the_refusals_status(self) -> None:
        refused = ConnectionError("HTTP 401")
        refused.status_code = 401  # type: ignore[attr-defined]

        class Refusing(ScriptedCondenser):
            def condense(self, query: str, *args: Any, **kwargs: Any) -> Any:
                raise CondensationRefusedError("the map-reduce failed") from refused

        text = TEXT + " " + "Filler sentence about nothing. " * 20
        agent = make_agent(
            condenser=Refusing("unused"), condense_config=ProcessingConfig(max_context_chars=200)
        )

        run = agent.assess("A trial", text, [OUTCOME], min_similarity=SIM)

        domains = [run.study] + [d for o in run.outcomes for d in o.domains]
        assert all(isinstance(d, DomainFailed) for d in domains)
        assert {(d.retryable, d.status) for d in domains if isinstance(d, DomainFailed)} == {
            (False, 401)
        }

    @pytest.mark.parametrize("bad", ["401", 99, 600, True, 4.5])
    def test_a_stored_failure_with_a_bad_status_is_refused(self, bad: Any) -> None:
        stored = DomainFailed(Domain.D2, "x", False, 401).to_dict()
        stored["status_code"] = bad
        with pytest.raises(ValueError, match="status_code"):
            DomainFailed.from_dict(stored)

    def test_a_stored_failure_without_retryable_is_refused(self) -> None:
        stored = DomainFailed(Domain.D2, "x").to_dict()
        del stored["retryable"]
        with pytest.raises(ValueError, match="retryable"):
            DomainFailed.from_dict(stored)

    def test_a_failed_study_domain_leaves_every_outcome_not_assessed(self) -> None:
        bad = {"answers": {}}
        agent = make_agent(bad, bad, *[reply(d) for d in list(Domain)[1:]])
        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert isinstance(run.study, DomainFailed) and run.study.domain is Domain.D1
        assert run.outcomes[0].overall is None

    def test_a_stop_between_domain_calls_ends_the_run(self) -> None:
        stop = threading.Event()
        replies = iter(_response(json.dumps(r)) for r in low_run())

        def answer(**kwargs: Any) -> LLMResponse:
            if agent.llm.chat.call_count == 2:
                stop.set()
            return next(replies)

        agent = make_agent(*low_run(), stop=stop)
        agent.llm.chat.side_effect = answer
        with pytest.raises(Rob2RunError) as raised:
            agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert raised.value.kind is Rob2RunErrorKind.STOPPED
        assert agent.llm.chat.call_count == 2

    @pytest.mark.parametrize(
        ("text", "outcomes", "similarity", "kind"),
        [
            (TEXT, [], SIM, Rob2RunErrorKind.NO_OUTCOMES),
            ("  ", [OUTCOME], SIM, Rob2RunErrorKind.EMPTY_INPUT),
            (TEXT, [OUTCOME], 0.0, Rob2RunErrorKind.INVALID_SIMILARITY),
        ],
    )
    def test_a_refused_call_sends_nothing(
        self, text: str, outcomes: list[ProposedOutcome], similarity: float, kind: Any
    ) -> None:
        agent = make_agent(*low_run())
        with pytest.raises(Rob2RunError) as raised:
            agent.assess("A trial", text, outcomes, min_similarity=similarity)
        assert raised.value.kind is kind
        agent.llm.chat.assert_not_called()

    def test_assess_domain_asks_one_domain(self) -> None:
        agent = make_agent(reply(Domain.D3))
        result = agent.assess_domain(
            Domain.D3, " A trial ", TEXT, OUTCOME, min_similarity=SIM, digests=Rob2Digests()
        )
        assert sent(agent) == [domain_prompt(Domain.D3, "A trial", TEXT, OUTCOME)]
        whole = make_agent(*low_run()).assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert result == whole.outcomes[0].domains[1]

    def _two_outcomes_d2(
        self, condenser: ScriptedCondenser, digests: list[Rob2Digests]
    ) -> Rob2Agent:
        text = TEXT + " " + "Filler sentence about nothing. " * 20
        agent = make_agent(
            reply(Domain.D2),
            reply(Domain.D2),
            condenser=condenser,
            condense_config=ProcessingConfig(max_context_chars=200),
        )
        for outcome, held in zip([OUTCOME, SECOND], digests, strict=True):
            agent.assess_domain(
                Domain.D2, "A trial", text, outcome, min_similarity=SIM, digests=held
            )
        return agent

    def test_a_digest_is_reused_for_the_same_domain(self) -> None:
        condenser = ScriptedCondenser("A digest.")
        held = Rob2Digests()
        self._two_outcomes_d2(condenser, [held, held])
        assert len(condenser.queries) == 1

    def test_a_fresh_digests_condenses_again(self) -> None:
        condenser = ScriptedCondenser("A digest.")
        self._two_outcomes_d2(condenser, [Rob2Digests(), Rob2Digests()])
        assert len(condenser.queries) == 2

    _LONG = TEXT + " " + "Filler sentence about nothing. " * 20

    class _Failing(ScriptedCondenser):
        """Raises each of ``failures`` in turn, then returns the digest."""

        def __init__(self, digest: str, *failures: BaseException) -> None:
            super().__init__(digest)
            self.failures = list(failures)

        def condense(self, query: str, *args: Any, **kwargs: Any) -> Any:
            self.queries.append(query)
            if self.failures:
                raise self.failures.pop(0)
            return self.digest, [], ProcessingStatus.COMPLETED

    @staticmethod
    def _down() -> CondensationRefusedError:
        cause = ConnectionError("down")
        cause.status_code = 503  # type: ignore[attr-defined]
        refused = CondensationRefusedError("the model is down")
        refused.__cause__ = cause
        return refused

    def test_a_failed_digest_is_not_kept_by_the_caller_s_digests(self) -> None:
        condenser = self._Failing("unused", *[CondensationRefusedError("does not fit")] * 2)
        agent = make_agent(
            condenser=condenser, condense_config=ProcessingConfig(max_context_chars=200)
        )
        held = Rob2Digests()
        for outcome in (OUTCOME, SECOND):
            result = agent.assess_domain(
                Domain.D2, "A trial", self._LONG, outcome, min_similarity=SIM, digests=held
            )
            assert isinstance(result, DomainFailed) and result.domain is Domain.D2
        assert len(condenser.queries) == 2
        agent.llm.chat.assert_not_called()

    def test_a_retryable_condensation_failure_succeeds_on_retry(self) -> None:
        condenser = self._Failing("A digest.", self._down())
        agent = make_agent(
            reply(Domain.D2),
            condenser=condenser,
            condense_config=ProcessingConfig(max_context_chars=200),
        )
        held = Rob2Digests()
        first, second = (
            agent.assess_domain(
                Domain.D2, "A trial", self._LONG, OUTCOME, min_similarity=SIM, digests=held
            )
            for _ in range(2)
        )
        assert isinstance(first, DomainFailed)
        assert (first.retryable, first.status) == (True, 503)
        assert assessed(second).condensed
        assert len(condenser.queries) == 2

    class _LosingABatch(ScriptedCondenser):
        """Says its first digest lost a batch, then returns whole ones; keeps each config."""

        def __init__(self, digest: str) -> None:
            super().__init__(digest)
            self.configs: list[ProcessingConfig] = []

        def condense(self, query: str, text: str, label: str, config: Any, *, stage: str) -> Any:
            self.queries.append(query)
            self.configs.append(config)
            lost = len(self.queries) == 1
            status = ProcessingStatus.PARTIAL if lost else ProcessingStatus.COMPLETED
            return self.digest, ["a note"] if lost else [], status

    def test_a_digest_that_lost_a_batch_is_refused_and_not_kept(self) -> None:
        # #906: the result cannot say the digest is incomplete, so it is no digest.
        condenser = self._LosingABatch("A digest.")
        agent = make_agent(
            reply(Domain.D2),
            condenser=condenser,
            condense_config=ProcessingConfig(max_context_chars=200),
        )
        held = Rob2Digests()
        first, second = (
            agent.assess_domain(
                Domain.D2, "A trial", self._LONG, OUTCOME, min_similarity=SIM, digests=held
            )
            for _ in range(2)
        )
        assert isinstance(first, DomainFailed)
        assert first.reason.endswith(
            "could not be condensed to fit 200 characters: part of the text was left out of"
            " the digest (status: partial)"
        )
        assert (first.retryable, first.status) == (False, None)
        assert assessed(second).condensed
        assert len(condenser.queries) == 2
        assert agent.llm.chat.call_count == 1
        # The run is asked to end at its first failed batch, the budget unchanged.
        assert [(c.continue_on_error, c.max_context_chars) for c in condenser.configs] == [
            (False, 200)
        ] * 2

    def test_a_batch_the_provider_refuses_fails_the_domain_as_its_request(self) -> None:
        # #906, through the agent's own condenser: one chunk's requests fail, the others
        # succeed. The digest of the others is not judged, and a retry condenses again.
        text = (
            TEXT
            + " "
            + "Filler sentence about nothing. " * 20
            + "LOST CHUNK. "
            + "Filler sentence about nothing. " * 20
        )
        down = [True]

        def answer(**kwargs: Any) -> LLMResponse:
            messages = kwargs["messages"]
            if messages[0].role == "system":
                return _response(json.dumps(reply(Domain.D2)))
            if down[0] and "LOST CHUNK" in messages[-1].content:
                error = ConnectionError("down")
                error.status_code = 503  # type: ignore[attr-defined]
                raise error
            return _response("Participants were randomised.")

        agent = make_agent(
            reply(Domain.D2), condense_config=ProcessingConfig(max_context_chars=600)
        )
        agent.llm.chat.side_effect = answer
        held = Rob2Digests()

        def ask() -> Any:
            return agent.assess_domain(
                Domain.D2, "A trial", text, OUTCOME, min_similarity=SIM, digests=held
            )

        first = ask()
        assert isinstance(first, DomainFailed)
        assert (first.retryable, first.status) == (True, 503)
        asked = [c.kwargs["messages"][0].role for c in agent.llm.chat.call_args_list]
        assert "system" not in asked  # the domain's question was never sent
        down[0] = False
        assert assessed(ask()).condensed

    def test_assess_keeps_a_failed_digest_for_the_run(self) -> None:
        refusals = [CondensationRefusedError("does not fit")] * 5
        condenser = self._Failing("unused", *refusals)
        agent = make_agent(
            condenser=condenser, condense_config=ProcessingConfig(max_context_chars=200)
        )
        run = agent.assess("A trial", self._LONG, [OUTCOME, SECOND], min_similarity=SIM)
        assert len(condenser.queries) == 5  # once per domain, not per outcome
        assert all(isinstance(d, DomainFailed) for o in run.outcomes for d in o.domains)
        agent.llm.chat.assert_not_called()

    def test_a_stop_during_condensation_is_not_kept(self) -> None:
        condenser = self._Failing("A digest.", ProcessingStoppedError("stopped"))
        agent = make_agent(
            reply(Domain.D2),
            condenser=condenser,
            condense_config=ProcessingConfig(max_context_chars=200),
        )
        held = Rob2Digests()
        with pytest.raises(Rob2RunError) as raised:
            agent.assess_domain(
                Domain.D2, "A trial", self._LONG, OUTCOME, min_similarity=SIM, digests=held
            )
        assert raised.value.kind is Rob2RunErrorKind.STOPPED
        result = agent.assess_domain(
            Domain.D2, "A trial", self._LONG, OUTCOME, min_similarity=SIM, digests=held
        )
        assert assessed(result).condensed
        assert len(condenser.queries) == 2

    @pytest.mark.parametrize("change", ["text", "budget"])
    def test_digests_start_again_for_another_paper_or_budget(self, change: str) -> None:
        condenser = ScriptedCondenser("A digest.")
        other = self._LONG + " More." if change == "text" else self._LONG
        budget = 300 if change == "budget" else 200
        held = Rob2Digests()
        for text, window in ((self._LONG, 200), (other, budget), (other, budget)):
            agent = make_agent(
                reply(Domain.D2),
                condenser=condenser,
                condense_config=ProcessingConfig(max_context_chars=window),
            )
            agent.assess_domain(
                Domain.D2, "A trial", text, OUTCOME, min_similarity=SIM, digests=held
            )
        assert len(condenser.queries) == 2

    @pytest.mark.parametrize(
        ("text", "similarity", "kind"),
        [
            ("  ", SIM, Rob2RunErrorKind.EMPTY_INPUT),
            (TEXT, 0.0, Rob2RunErrorKind.INVALID_SIMILARITY),
        ],
    )
    def test_assess_domain_refuses_its_input_before_any_request(
        self, text: str, similarity: float, kind: Rob2RunErrorKind
    ) -> None:
        agent = make_agent(*low_run())
        with pytest.raises(Rob2RunError) as raised:
            agent.assess_domain(
                Domain.D2,
                "A trial",
                text,
                OUTCOME,
                min_similarity=similarity,
                digests=Rob2Digests(),
            )
        assert raised.value.kind is kind
        agent.llm.chat.assert_not_called()

    def test_a_stop_during_a_second_look_stops_the_step(self) -> None:
        stop = threading.Event()
        replies = iter(_response(json.dumps(r)) for r in [_d5_with_measurements(), _NOT_FOUND])

        def answer(**kwargs: Any) -> LLMResponse:
            stop.set()
            return next(replies)

        agent = make_agent(stop=stop)
        agent.llm.chat.side_effect = answer
        with pytest.raises(Rob2RunError) as raised:
            agent.assess_domain(
                Domain.D5, "A trial", TEXT, OUTCOME, min_similarity=SIM, digests=Rob2Digests()
            )
        assert raised.value.kind is Rob2RunErrorKind.STOPPED
        assert agent.llm.chat.call_count == 1

    def test_a_stop_set_before_the_call_is_stopped(self) -> None:
        stop = threading.Event()
        stop.set()
        agent = make_agent(stop=stop, condense_config=ProcessingConfig(max_context_chars=20))
        with pytest.raises(Rob2RunError) as raised:
            agent.assess_domain(
                Domain.D2, "A trial", TEXT, OUTCOME, min_similarity=SIM, digests=Rob2Digests()
            )
        assert raised.value.kind is Rob2RunErrorKind.STOPPED
        agent.llm.chat.assert_not_called()

    @pytest.mark.parametrize(("domain", "outcome"), [(Domain.D1, OUTCOME), (Domain.D4, None)])
    def test_the_wrong_outcome_is_refused(
        self, domain: Domain, outcome: ProposedOutcome | None
    ) -> None:
        agent = make_agent(*low_run())
        with pytest.raises(Rob2RunError) as raised:
            agent.assess_domain(
                domain, "A trial", TEXT, outcome, min_similarity=SIM, digests=Rob2Digests()
            )
        assert raised.value.kind is Rob2RunErrorKind.WRONG_OUTCOME
        assert str(raised.value) == "D1 is assessed for the trial, D2-D5 for an outcome"
        agent.llm.chat.assert_not_called()

    def test_a_paper_over_the_window_is_condensed_per_domain(self) -> None:
        text = TEXT + " " + "Filler sentence about nothing. " * 20
        condenser = ScriptedCondenser("A digest.")
        agent = make_agent(
            *low_run(2),
            condenser=condenser,
            condense_config=ProcessingConfig(max_context_chars=200),
        )

        run = agent.assess("A trial", text, [OUTCOME, SECOND], min_similarity=SIM)

        assert condenser.queries == [query for _, query in ROB2_CONDENSE_QUERIES]
        assert all("A digest." in p and "Filler sentence" not in p for p in sent(agent))
        domains = [run.study] + [d for o in run.outcomes for d in o.domains]
        assert all(assessed(d).condensed for d in domains)
        # Quotes are verified against the original text, not the digest.
        assert [c.text for c in assessed(run.study).answers["1.1"].citations] == [RANDOM]

    def test_a_failed_condensation_fails_its_domain_once_and_is_not_retried(self) -> None:
        class Refusing(ScriptedCondenser):
            def condense(self, query: str, *args: Any, **kwargs: Any) -> Any:
                self.queries.append(query)
                raise CondensationRefusedError("the digest does not fit")

        text = TEXT + " " + "Filler sentence about nothing. " * 20
        condenser = Refusing("unused")
        agent = make_agent(
            condenser=condenser, condense_config=ProcessingConfig(max_context_chars=200)
        )

        run = agent.assess("A trial", text, [OUTCOME, SECOND], min_similarity=SIM)

        # One attempt per domain, cached for the second outcome; no question is sent.
        assert condenser.queries == [query for _, query in ROB2_CONDENSE_QUERIES]
        agent.llm.chat.assert_not_called()
        domains = [run.study] + [d for o in run.outcomes for d in o.domains]
        assert all(
            isinstance(d, DomainFailed) and "could not be condensed" in d.reason for d in domains
        )
        assert [o.overall for o in run.outcomes] == [None, None]

    def test_a_paper_that_fits_is_sent_whole(self) -> None:
        agent = make_agent(*low_run())
        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert not assessed(run.study).condensed


#: Two other measurements the paper names, neither with a result in the reply.
_MEASUREMENTS = [
    {"label": "SBP at 24 weeks", "named": ["Baseline characteristics were similar"], "result": []},
    {
        "label": "SBP at 52 weeks",
        "named": ["Participants and clinicians were blinded"],
        "result": [],
    },
]
_NOT_FOUND = {"found": False, "quotes": []}
_FOUND = {"found": True, "quotes": ["Outcome data were available for 98% of participants."]}


def _d5_with_measurements() -> dict[str, Any]:
    return {**D5_LOW, "other_measurements": _MEASUREMENTS}


class TestD5FromFacts:
    def test_d5_is_one_facts_call_answered_by_the_rules(self) -> None:
        agent = make_agent(*low_run())
        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert agent.llm.chat.call_count == 5
        assert "Facts:" in sent(agent)[4] and "Questions:" not in sent(agent)[4]
        d5 = assessed(run.outcomes[0].domains[3])
        assert d5.domain is Domain.D5 and d5.facts is not None
        assert {q: a.answer for q, a in d5.answers.items()} == {
            "5.1": Answer.PY,
            "5.2": Answer.PN,
            "5.3": Answer.PN,
        }
        assert d5.judgement is Judgement.LOW

    def test_a_measurement_without_a_result_gets_a_second_look_in_list_order(self) -> None:
        replies = low_run()[:-1] + [_d5_with_measurements(), _NOT_FOUND, _FOUND]
        agent = make_agent(*replies)
        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert agent.llm.chat.call_count == 7
        assert '"SBP at 24 weeks"' in sent(agent)[5] and '"SBP at 52 weeks"' in sent(agent)[6]
        d5 = assessed(run.outcomes[0].domains[3])
        assert d5.facts is not None
        first, second = d5.facts.measurements
        assert first.missing() and second.reported()
        assert d5.answers["5.2"].answer is Answer.PY
        assert d5.judgement is Judgement.HIGH

    def test_a_quote_the_second_look_lost_is_kept_on_its_measurement(self) -> None:
        # #956: it vanished, so the reader never saw that a quote was refused.  Review of PR 959:
        # it is added after the first look's, and a found: false reply's lost quote is kept too.
        early, lost = "First look lost this.", "A passage the paper does not hold."
        wrong = "Outcome data were available for {}% of participants."
        named = [*_MEASUREMENTS[0]["named"], early, 7, wrong.format(91)]
        facts = {
            **D5_LOW,
            "other_measurements": [{**_MEASUREMENTS[0], "named": named}, _MEASUREMENTS[1]],
        }
        mixed = {"found": True, "quotes": [*_FOUND["quotes"], lost, wrong.format(90), 5]}
        denied = {"found": False, "quotes": [lost]}
        replies = low_run()[:-1] + [facts, mixed, denied]
        run = make_agent(*replies).assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        d5 = assessed(run.outcomes[0].domains[3])
        assert d5.facts is not None
        first, second = d5.facts.measurements
        assert first.reported()
        assert (first.quotes_not_found, first.quotes_dropped) == ([early, lost], 2)
        assert first.contradicted == [
            PicoContradictedQuote(wrong.format(n), PassageContradiction.NUMBER) for n in (91, 90)
        ]
        assert second.missing() and second.second_look == []
        assert (second.quotes_not_found, second.contradicted, second.quotes_dropped) == (
            [lost],
            [],
            0,
        )

    @pytest.mark.parametrize(
        ("code", "retryable", "status"), [(401, False, 401), (503, True, 503), (None, True, None)]
    )
    def test_a_failed_second_look_leaves_its_measurement_undecided(
        self, code: int | None, retryable: bool, status: int | None
    ) -> None:
        replies = low_run()[:-1] + [_d5_with_measurements(), _FOUND]
        agent = make_agent(*replies)
        responses = list(agent.llm.chat.side_effect)
        down = ConnectionError("down")
        if code is not None:
            down.status_code = code  # type: ignore[attr-defined]
        agent.llm.chat.side_effect = [*responses[:5], down, responses[5]]
        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        d5 = assessed(run.outcomes[0].domains[3])
        assert d5.facts is not None
        first = d5.facts.measurements[0]
        assert first.second_look is None and first.second_look_error
        # #816: the caller backs off on a transient failure and stops on a refused key.
        assert (first.second_look_retryable, first.second_look_status) == (retryable, status)
        assert not first.missing()
        assert d5.answers["5.2"].answer is Answer.PN

    def test_a_found_without_a_quote_found_leaves_the_measurement_undecided(self) -> None:
        # Review: "found" on the model's word alone counted as missing at both looks.
        unbacked = {"found": True, "quotes": ["A passage the paper does not hold."]}
        replies = low_run()[:-1] + [_d5_with_measurements(), unbacked, unbacked, _FOUND]
        run = make_agent(*replies).assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        d5 = assessed(run.outcomes[0].domains[3])
        assert d5.facts is not None
        first = d5.facts.measurements[0]
        assert first.undecided() and not first.missing()
        # #956: the error names the quote refused.
        assert first.second_look_error == (
            "RoB 2 D5 of 'A trial', second look at 'SBP at 24 weeks': 2 replies could not be read: "
            "found is true but no quote was found in the paper: "
            'not found: "A passage the paper does not hold."'
        )
        assert (first.second_look_retryable, first.second_look_status) == (False, None)
        assert d5.answers["5.2"].answer is Answer.PN

    def test_a_found_false_beside_a_quote_in_the_paper_is_asked_again(self) -> None:
        # #960: the reply contradicts itself; the flag made the measurement missing (5.2 PY, High)
        # over a quote that is in the paper.  Asked again, then the measurement is undecided.
        denied = {"found": False, "quotes": _FOUND["quotes"]}
        replies = low_run()[:-1] + [_d5_with_measurements(), denied, _NOT_FOUND, _FOUND]
        agent = make_agent(*replies)
        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert agent.llm.chat.call_count == 8
        d5 = assessed(run.outcomes[0].domains[3])
        assert d5.facts is not None
        assert d5.facts.measurements[0].missing()

        unbacked = {"found": True, "quotes": ["A passage the paper does not hold."]}
        replies = low_run()[:-1] + [_d5_with_measurements(), denied, unbacked, _FOUND]
        run = make_agent(*replies).assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        d5 = assessed(run.outcomes[0].domains[3])
        assert d5.facts is not None
        first = d5.facts.measurements[0]
        assert first.undecided() and not first.missing()
        # #958: the error names every refusal, not only the last.
        assert first.second_look_error == (
            "RoB 2 D5 of 'A trial', second look at 'SBP at 24 weeks': 2 replies could not be read: "
            "reply 1: found is false but a quote was found in the paper: "
            'found: "Outcome data were available for 98% of participants."; '
            "reply 2: found is true but no quote was found in the paper: "
            'not found: "A passage the paper does not hold."'
        )
        assert d5.answers["5.2"].answer is Answer.PN

    def test_a_stop_between_second_looks_ends_the_run(self) -> None:
        stop = threading.Event()
        scripted = low_run()[:-1] + [_d5_with_measurements(), _NOT_FOUND, _FOUND]
        replies = iter(_response(json.dumps(r)) for r in scripted)

        def answer(**kwargs: Any) -> LLMResponse:
            if agent.llm.chat.call_count == 6:
                stop.set()
            return next(replies)

        agent = make_agent(*scripted, stop=stop)
        agent.llm.chat.side_effect = answer
        with pytest.raises(Rob2RunError) as raised:
            agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        assert raised.value.kind is Rob2RunErrorKind.STOPPED
        assert agent.llm.chat.call_count == 6

    def test_an_unreadable_facts_reply_fails_d5_naming_the_field(self) -> None:
        bad = {**D5_LOW, "main_analysis": {"differs": "no"}}
        agent = make_agent(*low_run()[:-1], bad, bad)
        run = agent.assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        [only] = run.outcomes
        failed = only.domains[3]
        assert isinstance(failed, DomainFailed) and failed.domain is Domain.D5
        assert "main_analysis.differs" in failed.reason
        assert assessed(only.domains[0]).judgement is Judgement.LOW
        assert only.overall is None

    def test_an_over_window_paper_sends_d5s_digest_to_the_facts_call_and_the_second_looks(
        self,
    ) -> None:
        text = TEXT + " " + "Filler sentence about nothing. " * 20
        condenser = ScriptedCondenser("A digest.")
        replies = low_run()[:-1] + [_d5_with_measurements(), _NOT_FOUND, _NOT_FOUND]
        agent = make_agent(
            *replies, condenser=condenser, condense_config=ProcessingConfig(max_context_chars=200)
        )
        run = agent.assess("A trial", text, [OUTCOME], min_similarity=SIM)
        assert all("A digest." in p and "Filler sentence" not in p for p in sent(agent)[4:])
        d5 = assessed(run.outcomes[0].domains[3])
        assert d5.condensed
        # Quotes are verified against the original text, not the digest.
        assert d5.facts is not None and d5.facts.measurements[0].counts()

    def test_a_run_with_facts_round_trips_and_answers_must_follow_from_them(self) -> None:
        replies = low_run()[:-1] + [_d5_with_measurements(), _NOT_FOUND, _FOUND]
        run = make_agent(*replies).assess("A trial", TEXT, [OUTCOME], min_similarity=SIM)
        data = json.loads(json.dumps(run.to_dict()))
        assert Rob2Run.from_dict(data) == run
        d5 = data["outcomes"][0]["domains"][3]
        d5["answers"]["5.2"]["answer"] = "PN"
        d5["judgement"] = "low"
        with pytest.raises(ValueError, match="facts"):
            DomainAssessment.from_dict(d5)


class TestTheWireForm:
    def _run(self) -> Rob2Run:
        replies = [{"answers": CONCERNS[Domain.D1]}] + [reply(d) for d in list(Domain)[1:4]]
        replies += [D5_CONCERNS, {"escalate": True, "reasoning": "R."}]
        bad = {"answers": {}}
        replies += [reply(Domain.D2), bad, bad, reply(Domain.D4), D5_LOW]
        return make_agent(*replies).assess("A trial", TEXT, [OUTCOME, SECOND], min_similarity=SIM)

    def test_a_run_round_trips(self) -> None:
        run = self._run()
        data = json.loads(json.dumps(run.to_dict()))
        assert Rob2Run.from_dict(data) == run
        assert data["study"]["status"] == "assessed"
        assert data["outcomes"][1]["domains"][1] == {
            "status": "failed",
            "domain": "D3",
            "reason": data["outcomes"][1]["domains"][1]["reason"],
            "retryable": False,
            "status_code": None,
        }

    @pytest.mark.parametrize(
        ("change", "word"),
        [
            (lambda d: d.update(algorithm_version="other"), "algorithm_version"),
            (lambda d: d.update(prompt_version=True), "prompt_version"),
            (lambda d: d.update(prompt_version=-1), "prompt_version"),
            (lambda d: d["study"].update(domain="D2"), "study"),
            (lambda d: d["study"].update(status="maybe"), "status"),
            (lambda d: d["study"].update(judgement="high"), "judgement"),
            (lambda d: d["study"].update(condensed="no"), "condensed"),
            (lambda d: d["study"]["answers"].pop("1.2"), "1.2"),
            (lambda d: d["study"]["answers"]["1.1"].update(answer="py"), "answer"),
            (lambda d: d["study"]["answers"]["1.1"].update(quotes_dropped=True), "quotes_dropped"),
            (lambda d: d["study"]["answers"]["1.1"].update(reasoning=None), "reasoning"),
            (lambda d: d["study"]["answers"]["1.1"].update(citations={}), "citations"),
            (lambda d: d["study"]["answers"].update({"1.9": {}}), "1.9"),
            (lambda d: d["study"].update(ignored=["1.1"]), "ignored"),
            (lambda d: d["outcomes"][0].update(outcome=3), "outcome"),
            (lambda d: d["outcomes"][0]["domains"].pop(), "domains"),
            (lambda d: d["outcomes"][0].update(overall="low"), "overall"),
            (lambda d: d["outcomes"][1].update(overall="low"), "overall"),
            (lambda d: d["outcomes"][0].update(escalation=None), "overall"),
            (lambda d: d["outcomes"][0]["escalation"].update(escalate="yes"), "escalate"),
            (
                lambda d: d["outcomes"][1].update(escalation={"escalate": True, "reasoning": ""}),
                "escalation",
            ),
            (lambda d: d["outcomes"][0].update(escalation_error="x"), "escalation_error"),
            (lambda d: d["outcomes"][1]["domains"][1].update(reason=None), "reason"),
            (lambda d: d["outcomes"][1]["domains"][1].pop("status_code"), "status_code"),
            (lambda d: d["outcomes"][0].pop("escalation_status_code"), "escalation_status_code"),
            (lambda d: d["outcomes"][0].pop("escalation_retryable"), "escalation_retryable"),
            (lambda d: d["outcomes"][0].update(escalation_retryable=True), "escalation_retryable"),
            (
                lambda d: d["outcomes"][0].update(escalation_status_code=99),
                "escalation_status_code",
            ),
        ],
    )
    def test_from_dict_refuses_what_the_reader_refuses(self, change: Any, word: str) -> None:
        data = json.loads(json.dumps(self._run().to_dict()))
        change(data)
        with pytest.raises(ValueError) as raised:
            Rob2Run.from_dict(data)
        assert word in str(raised.value)

    def test_an_outcome_alone_refuses_a_bad_shape(self) -> None:
        with pytest.raises(ValueError, match="domains"):
            OutcomeRob2.from_dict(
                {"outcome": "x", "domains": {}, "escalation": None, "overall": None}
            )


def test_the_d5_prompt_names_the_outcome_and_the_switching_check() -> None:
    prompt = domain_prompt(Domain.D5, "A trial", TEXT, OUTCOME)
    assert D5_OUTCOME_SWITCHING in prompt
    assert all(f"{q}: {question_text(q)}" in prompt for q in questions(Domain.D5))
    assert "Timepoint: 12 weeks" in prompt
    assert "Timepoint: not stated" in domain_prompt(Domain.D2, "A trial", TEXT, SECOND)
    assert "Reported result: none extracted" in domain_prompt(Domain.D2, "A trial", TEXT, SECOND)
    with pytest.raises(ValueError, match="D1"):
        domain_prompt(Domain.D1, "A trial", TEXT, OUTCOME)
    with pytest.raises(ValueError, match="D2"):
        domain_prompt(Domain.D2, "A trial", TEXT, None)


def test_the_plan_is_d1_then_each_outcomes_domains_and_escalation() -> None:
    plan = plan_rob2(2)
    assert [s.to_dict() for s in plan][:6] == [
        {"kind": "domain", "domain": "D1", "outcome": None},
        {"kind": "domain", "domain": "D2", "outcome": 0},
        {"kind": "domain", "domain": "D3", "outcome": 0},
        {"kind": "domain", "domain": "D4", "outcome": 0},
        {"kind": "domain", "domain": "D5", "outcome": 0},
        {"kind": "escalation", "domain": None, "outcome": 0},
    ]
    assert len(plan) == 1 + 2 * 5


def test_no_outcome_plans_nothing() -> None:
    assert plan_rob2(0) == []


# --- The escalation and the outcome, apart ---


def _concerns_replies() -> list[Any]:
    """The five replies of one outcome whose D1 and D5 have some concerns."""
    replies = [{"answers": CONCERNS[Domain.D1]}] + [reply(d) for d in list(Domain)[1:4]]
    return [*replies, D5_CONCERNS]


def _domains_of(agent: Rob2Agent) -> tuple[DomainResult, list[DomainResult]]:
    """D1, then D2-D5 of ``OUTCOME``, asked one at a time as a caller would."""
    held = Rob2Digests()
    study = agent.assess_domain(Domain.D1, "A trial", TEXT, None, min_similarity=SIM, digests=held)
    domains = [
        agent.assess_domain(d, "A trial", TEXT, OUTCOME, min_similarity=SIM, digests=held)
        for d in list(Domain)[1:]
    ]
    return study, domains


def test_escalation_is_asked_when_the_rule_needs_it() -> None:
    agent = make_agent(*_concerns_replies(), {"escalate": True, "reasoning": "R."})
    study, domains = _domains_of(agent)
    assert agent.llm.chat.call_count == 5

    asked = agent.escalate_outcome("A trial", OUTCOME, study, domains)

    assert asked == Escalation(True, "R.")
    assert sent(agent)[5] == escalation_message(OUTCOME, study, domains)
    assert agent.llm.chat.call_count == 6
    combined = combine_outcome(OUTCOME, study, domains, asked)
    assert combined.escalation == asked and combined.overall is Judgement.HIGH


def test_escalation_is_not_needed_when_a_domain_failed() -> None:
    agent = make_agent(*_concerns_replies())
    _, domains = _domains_of(agent)
    failed = DomainFailed(Domain.D1, "down")

    assert agent.escalate_outcome("A trial", OUTCOME, failed, domains) is None

    assert agent.llm.chat.call_count == 5
    assert combine_outcome(OUTCOME, failed, domains, None).overall is None


def test_a_failed_escalation_is_kept_with_its_reason() -> None:
    failure = ConnectionError("down")
    failure.status_code = 503  # type: ignore[attr-defined]
    agent = make_agent(*_concerns_replies())
    agent.llm.chat.side_effect = [*agent.llm.chat.side_effect, failure]
    study, domains = _domains_of(agent)

    with patch("bmlib.agents.base.time.sleep"):
        failed = agent.escalate_outcome("A trial", OUTCOME, study, domains)

    assert isinstance(failed, EscalationFailed)
    assert (failed.retryable, failed.status) == (True, 503) and "down" in failed.reason
    combined = combine_outcome(OUTCOME, study, domains, failed)
    assert combined.escalation is None and combined.overall is None
    assert combined.escalation_error == failed.reason
    assert (combined.escalation_retryable, combined.escalation_status) == (True, 503)


def test_a_stop_during_the_escalation_stays_a_stop() -> None:
    stop = threading.Event()
    agent = make_agent(*_concerns_replies(), {"escalate": True}, stop=stop)
    study, domains = _domains_of(agent)
    stop.set()
    with pytest.raises(Rob2RunError) as raised:
        agent.escalate_outcome("A trial", OUTCOME, study, domains)
    assert raised.value.kind is Rob2RunErrorKind.STOPPED


def test_the_steps_give_assess_s_run() -> None:
    outcomes = [OUTCOME, SECOND]
    replies = [*_concerns_replies(), {"escalate": False, "reasoning": "R."}, *low_run(2)[5:]]
    whole = make_agent(*replies).assess("A trial", TEXT, outcomes, min_similarity=SIM)

    agent = make_agent(*replies)
    held = Rob2Digests()
    study: DomainResult | None = None
    done: dict[int, list[DomainResult]] = {}
    results: list[OutcomeRob2] = []
    for step in plan_rob2(len(outcomes)):
        if step.kind == "domain":
            assert step.domain is not None
            proposed = None if step.outcome is None else outcomes[step.outcome]
            result = agent.assess_domain(
                step.domain, "A trial", TEXT, proposed, min_similarity=SIM, digests=held
            )
            if step.outcome is None:
                study = result
            else:
                done.setdefault(step.outcome, []).append(result)
        else:
            assert step.outcome is not None and study is not None
            index = step.outcome
            escalation = agent.escalate_outcome("A trial", outcomes[index], study, done[index])
            results.append(combine_outcome(outcomes[index], study, done[index], escalation))
    assert study is not None
    run = Rob2Run(whole.algorithm_version, whole.prompt_version, study, results)

    assert run.to_dict() == whole.to_dict()


def test_combine_outcome_refuses_domains_out_of_order() -> None:
    agent = make_agent(*low_run())
    study, domains = _domains_of(agent)
    with pytest.raises(ValueError, match="D2"):
        combine_outcome(OUTCOME, study, domains[::-1], None)
    with pytest.raises(ValueError, match="D2"):
        combine_outcome(OUTCOME, study, domains[:3], None)


def test_combine_outcome_refuses_an_escalation_the_domains_do_not_call_for() -> None:
    needing = make_agent(*_concerns_replies())
    study, domains = _domains_of(needing)
    low = make_agent(*low_run())
    low_study, low_domains = _domains_of(low)
    answer = Escalation(True, "R.")
    failed = EscalationFailed("down", True, 503)

    with pytest.raises(ValueError, match="none is asked"):
        combine_outcome(OUTCOME, low_study, low_domains, answer)
    with pytest.raises(ValueError, match="no escalation is asked"):
        combine_outcome(OUTCOME, low_study, low_domains, failed)
    with pytest.raises(ValueError, match="need the escalation"):
        combine_outcome(OUTCOME, study, domains, None)
    assert combine_outcome(OUTCOME, study, domains, failed).escalation_error == "down"


@pytest.mark.parametrize("needed", [True, False])
def test_escalate_outcome_refuses_an_unknown_provider_before_any_request(needed: bool) -> None:
    agent = make_agent(*(_concerns_replies() if needed else low_run()))
    study, domains = _domains_of(agent)
    agent.llm._get_provider = MagicMock(side_effect=ValueError("Unknown provider 'nosuch'"))
    with pytest.raises(ValueError, match="nosuch"):
        agent.escalate_outcome("A trial", OUTCOME, study, domains)
    assert agent.llm.chat.call_count == 5


def test_a_study_that_is_not_d1_is_refused() -> None:
    agent = make_agent(*_concerns_replies(), {"escalate": True})
    study, domains = _domains_of(agent)
    with pytest.raises(ValueError, match="^the study's domain is not D1$"):
        agent.escalate_outcome("A trial", OUTCOME, domains[0], domains)
    with pytest.raises(ValueError, match="^the study's domain is not D1$"):
        combine_outcome(OUTCOME, domains[0], domains, None)
    assert agent.llm.chat.call_count == 5


def test_escalate_outcome_refuses_domains_out_of_order_before_any_request() -> None:
    agent = make_agent(*_concerns_replies(), {"escalate": True})
    study, domains = _domains_of(agent)
    for bad in (domains[::-1], domains[:3]):
        with pytest.raises(ValueError, match="D2"):
            agent.escalate_outcome("A trial", OUTCOME, study, bad)
    assert agent.llm.chat.call_count == 5


_CORRECTION = len("\n\n") + len(JSON_CORRECTION_NOTE)


def _condensing(query: str) -> int:
    """The longer condensation prompt for *query*, with empty content."""
    return max(
        len(t.replace("{query}", query).replace("{content}", ""))
        for t in (PICO_CONDENSE_EXTRACTION_PROMPT, PICO_CONDENSE_CONSOLIDATION_PROMPT)
    )


def test_domain_prompt_chars_counts_the_sent_prompt() -> None:
    sent = len(ROB2_SYSTEM_PROMPT) + len(domain_prompt(Domain.D3, "", "", OUTCOME)) + _CORRECTION
    assert domain_prompt_chars(Domain.D3, OUTCOME) == sent
    assert sent >= len(ROB2_SYSTEM_PROMPT) + _condensing(condense_query(Domain.D3)) + _CORRECTION
    assert domain_prompt_chars(Domain.D1, None) == (
        len(ROB2_SYSTEM_PROMPT) + len(domain_prompt(Domain.D1, "", "", None)) + _CORRECTION
    )


def test_domain_prompt_chars_refuses_an_outcome_that_does_not_match() -> None:
    with pytest.raises(ValueError):
        domain_prompt_chars(Domain.D1, OUTCOME)
    with pytest.raises(ValueError):
        domain_prompt_chars(Domain.D2, None)


def test_d5_counts_the_larger_of_facts_and_second_look() -> None:
    facts = len(D5_FACTS_SYSTEM_PROMPT) + len(facts_prompt("", "", OUTCOME))
    look = OtherMeasurement(label="", named=[], result=[])
    second = len(D5_SECOND_LOOK_SYSTEM_PROMPT) + len(second_look_prompt("", "", OUTCOME, look))
    assert domain_prompt_chars(Domain.D5, OUTCOME) == max(facts, second) + _CORRECTION


@pytest.mark.parametrize(
    ("kind", "domain", "outcome", "message"),
    [
        ("bogus", None, 0, "kind is not domain or escalation"),
        ("domain", Domain.D2, -1, "outcome is not an index"),
        ("domain", Domain.D2, True, "outcome is not an index"),
        ("domain", Domain.D1, 0, "D1 is judged for the trial, D2-D5 for an outcome"),
        ("domain", Domain.D2, None, "D1 is judged for the trial, D2-D5 for an outcome"),
        ("domain", None, 0, "a domain step names no domain"),
        ("escalation", Domain.D3, 0, "an escalation step names an outcome and no domain"),
        ("escalation", None, None, "an escalation step names an outcome and no domain"),
    ],
)
def test_a_step_no_plan_holds_is_refused(
    kind: Any, domain: Domain | None, outcome: Any, message: str
) -> None:
    with pytest.raises(ValueError) as raised:
        Rob2Step(kind, domain, outcome)
    assert str(raised.value) == message


def test_step_prompt_chars_takes_the_longest_ask_and_the_condensation() -> None:
    query = condense_query(Domain.D2)
    assert step_prompt_chars([("S", "q")], query) == 1 + _condensing(query) + _CORRECTION
    long = "q" * (_condensing(query) + 7)
    asks = [("S", "q"), ("SS", long)]
    assert step_prompt_chars(asks, query) == 2 + len(long) + _CORRECTION
