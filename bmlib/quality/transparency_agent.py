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

"""The model's reading of a paper's transparency statements, and the agent that asks.

Not :mod:`bmlib.transparency`, the API analyzer, which asks CrossRef and PubMed.
This module asks a model what the paper's own text says about funding,
conflicts of interest, data availability, author contributions and
registration: one call over the full text (:meth:`TransparencyAgent.assess`),
and, for a statement judged ``not_reported`` over a condensed paper, the same
question for that statement alone over a digest made for it
(:meth:`TransparencyAgent.recheck`).  The reply is read by
:func:`~bmlib.quality.transparency_models.read_transparency_reply`, which locates
every quote in the paper as passed with :func:`bmlib.citations.find_passage`.

Nothing is truncated: a paper over the window is condensed once, keeping the
sentences that bear on the statements asked, and the reply says it was
(``condensed_from_chars``).  Quotes are verified against the original text,
never the digest.  The prompts ask for no score, quality or confidence.
Reached by module path, not re-exported at the ``quality`` root.

The prompts are shared with Rust's ``quality::transparency_agent`` through
``tests/fixtures/transparency_replies.json`` (written by
``scripts/make_transparency_replies.py``).
"""

from __future__ import annotations

import logging
from typing import Any

from bmlib.quality._full_text_agent import (
    LABEL_CHARS,
    AgentFailure,
    _FullTextAgent,
    check_min_similarity,
    step_prompt_chars,
)
from bmlib.quality.design_agent import ProposalError, ProposalErrorKind
from bmlib.quality.transparency_models import (
    ALL_STATEMENTS,
    Statement,
    TransparencyReply,
    read_transparency_reply,
)

__all__ = [
    "EMPTY_DIGEST_EXPLANATION",
    "STATEMENT_DEFINITIONS",
    "TRANSPARENCY_CONDENSE_QUERY",
    "TRANSPARENCY_PROMPT_VERSION",
    "TRANSPARENCY_SYSTEM_PROMPT",
    "TRANSPARENCY_TASK_PROMPT",
    "TransparencyAgent",
    "transparency_prompt_chars",
]

logger = logging.getLogger(__name__)

#: Bumped whenever the prompts below change, so a stored reading says which
#: wording produced it.
TRANSPARENCY_PROMPT_VERSION = 1

#: Where the question has the asked statements' definitions put in.
STATEMENTS_PLACEHOLDER = "{statements}"

#: The system turn.
TRANSPARENCY_SYSTEM_PROMPT = """\
You are an expert in research transparency, open science and publication ethics.

CRITICAL RULES:
1. Base everything ONLY on what is ACTUALLY PRESENT in the text
2. DO NOT invent, assume or fabricate any information
3. Judge only what the paper itself says; never what you know of the authors or the journal
4. Return ONLY valid JSON, no explanation"""

#: The question, with the reply shape; ``{statements}`` is filled with each
#: asked statement's definition, and the paper follows it.
TRANSPARENCY_TASK_PROMPT = """\
Assess how fully the research paper below reports the transparency statements \
listed here. Extract ONLY information that is ACTUALLY PRESENT in the text. \
The statements may sit anywhere: end-matter, author notes, footnotes, \
acknowledgements, the methods or the abstract.

For each statement give:
- statement: its name, exactly as listed
- judgement: "reported", "partly_reported" or "not_reported" as defined for \
it below (only "registration" may also be "not_applicable")
- explanation: one or two sentences saying why
- quotes: 1-3 passages copied VERBATIM from the paper that support your \
judgement. Copy them character for character; do not paraphrase, shorten \
with ellipses, or join sentences. A statement judged "not_reported" needs no \
quote.
- data_level: for data_availability only, how open the data are as the paper \
says: "open" (a public repository or openly downloadable), "on_request" \
(from the authors on request), "restricted" (access under conditions such as \
ethics or a data-use agreement) or "not_available" (the paper says they are \
not available). Null when the paper does not say, and for every other \
statement.

The statements:

{statements}

Beside the statements, list the facts that belong to the statements asked:
- funders (funding): each funder the paper names, with the passages that \
name it
- conflicts (conflicts_of_interest): each conflict the paper declares, with \
the author it concerns (null if the paper does not say whose) and the \
passages that declare it. Do not list "none declared"; that is a judgement.
- registry_ids (registration): each registry identifier the paper gives for \
this study, exactly as printed, with the passages that give it. Do not list \
identifiers of other studies.
Leave a list empty when the paper gives none, or when its statement is not \
asked.

Give exactly one entry in "statements" for each statement listed above, \
each once and no others, and facts only for the listed statements. \
Respond with JSON in exactly this shape, where the words in angle brackets \
stand for values you choose:

{
    "statements": [
        {
            "statement": "<one of the listed statements>",
            "judgement": "<one of the four judgements>",
            "explanation": "<one or two sentences>",
            "quotes": ["<a passage copied verbatim from the paper>"],
            "data_level": null
        }
    ],
    "funders": [
        {
            "name": "National Heart Foundation",
            "quotes": ["This study was funded by the National Heart Foundation."]
        }
    ],
    "conflicts": [
        {
            "author": "A. Smith",
            "declared": "consulting fees from Acme Pharma",
            "quotes": ["A. Smith reports consulting fees from Acme Pharma."]
        }
    ],
    "registry_ids": [
        {
            "id": "NCT01234567",
            "quotes": ["The trial was registered at ClinicalTrials.gov (NCT01234567)."]
        }
    ]
}"""

#: What each judgement means for each statement (design §4.2), as the prompt
#: states it.
STATEMENT_DEFINITIONS: dict[Statement, str] = {
    Statement.FUNDING: """\
funding: who paid for the study.
  - reported: the paper names its funders, or says explicitly that there was no funding
  - partly_reported: a vague mention only (for example "supported by industry")
  - not_reported: nothing about funding""",
    Statement.CONFLICTS_OF_INTEREST: """\
conflicts_of_interest: the authors' declared conflicts or competing interests.
  - reported: a statement for each author, or an explicit "none"
  - partly_reported: a generic or incomplete statement
  - not_reported: no declaration""",
    Statement.DATA_AVAILABILITY: """\
data_availability: whether and how the data can be had.
  - reported: the paper says whether the data can be had and how, at any level \
of openness (open, on request, restricted or not available)
  - partly_reported: the paper says data exist or are available, but gives no route to them
  - not_reported: nothing about the data""",
    Statement.AUTHOR_CONTRIBUTIONS: """\
author_contributions: what each author did.
  - reported: each author's role is given (CRediT or similar)
  - partly_reported: roles for some authors only
  - not_reported: no roles given""",
    Statement.REGISTRATION: """\
registration: whether the study was registered. This applies to \
trials (a trial registry such as ClinicalTrials.gov, ISRCTN, the EU CTR or \
ANZCTR) and to systematic reviews (a protocol registry such as PROSPERO, OSF \
or INPLASY; PRISMA 2020 item 24a). For any other design (observational, case \
report, laboratory) it is "not_applicable": quote the sentence that shows the \
design. A registration the paper does report counts as reported whatever the \
design.
  - reported: a registry and an ID
  - partly_reported: a registry, or "registered", without an ID
  - not_reported: a trial or systematic review with no registration given
  - not_applicable: any other design, with the quote that shows it""",
}

#: What the condensation keeps when all five statements are asked.
TRANSPARENCY_CONDENSE_QUERY = (
    "Every sentence that bears on the paper's transparency statements, kept verbatim, "
    "wherever it sits (end-matter, author notes, footnotes, acknowledgements, methods, "
    "abstract): who funded the study; the authors' conflicts or competing interests; "
    "whether and how the data can be had; what each author contributed; and the study's "
    "design with any registration, registry name or registry ID."
)


#: The explanation of a statement a re-check found nothing on (#909): the
#: paper, condensed for that statement alone, kept no passage.
EMPTY_DIGEST_EXPLANATION = (
    "The paper, condensed for this statement alone, held no passage about it."
)


def _nothing_found_reply(asked: list[Statement]) -> dict[str, Any]:
    """The reply that reads every *asked* statement as ``not_reported``, no quote (#909).

    What a re-check answers when the condensation kept nothing; read through
    :func:`read_transparency_reply` like a model's reply.
    """
    return {
        "statements": [
            {
                "statement": s.value,
                "judgement": "not_reported",
                "explanation": EMPTY_DIGEST_EXPLANATION,
                "quotes": [],
                "data_level": None,
            }
            for s in asked
        ],
        "funders": [],
        "conflicts": [],
        "registry_ids": [],
    }


def _question(asked: list[Statement]) -> str:
    """The question for the *asked* statements, with their definitions put in."""
    definitions = "\n\n".join(STATEMENT_DEFINITIONS[s] for s in asked)
    return TRANSPARENCY_TASK_PROMPT.replace(STATEMENTS_PLACEHOLDER, definitions)


def transparency_prompt_chars(asked: list[Statement]) -> int:
    """The characters of the longest prompt a step asking *asked* sends, without the paper.

    The system prompt plus the longer of the question (as sent, with an empty
    title and paper) and the condensation prompts for the longest of the
    queries a step may use, each as a retry after an unparseable reply sends
    it.  A caller subtracts it from the window when sizing the paper's budget.
    """
    question = f"{_question(asked)}\n\nPaper Title: \n\nPaper Text:\n"
    queries = [TRANSPARENCY_CONDENSE_QUERY, *(s.condense_query() for s in asked)]
    longest = max(queries, key=len)
    return step_prompt_chars([(TRANSPARENCY_SYSTEM_PROMPT, question)], longest)


class TransparencyAgent(_FullTextAgent):
    """Asks a model what a paper says about its transparency statements.

    Takes the arguments of :class:`~bmlib.quality._full_text_agent._FullTextAgent`:
    the client, the model, sampling, the condensation budget, ``num_ctx``, a
    ``stop`` and an optional :class:`~bmlib.quality.design_agent.QueryCondenser`.
    """

    def _error(
        self,
        failure: AgentFailure,
        message: str,
        retryable: bool = False,
        status: int | None = None,
    ) -> Exception:
        """Name *failure* as the shared :class:`ProposalError`."""
        return ProposalError(ProposalErrorKind(failure.value), message, retryable, status)

    def assess(
        self, title: str | None, text: str | None, *, min_similarity: float
    ) -> TransparencyReply:
        """Ask all five statements over the paper, condensing it once if it does not fit.

        Args:
            title: The paper's title.
            text: The paper's full text.  Citation offsets are code points into
                it, exactly as passed.
            min_similarity: How close a quote must be to a span of *text*.

        Returns:
            The reply; ``condensed_from_chars`` is the stripped text's length in
            code points when the model saw a digest, else ``None``.

        Raises:
            ProposalError: Naming why no reading could be made.
            ValueError: The model's provider is unknown.
            ImportError: The provider's SDK is not installed.
        """
        return self._ask(
            title,
            text,
            list(ALL_STATEMENTS),
            TRANSPARENCY_CONDENSE_QUERY,
            min_similarity,
            "the transparency assessment",
        )

    def recheck(
        self,
        title: str | None,
        text: str | None,
        statement: Statement,
        *,
        min_similarity: float,
    ) -> TransparencyReply:
        """Ask one *statement* over the paper, condensed for it alone if it does not fit.

        A text that fits the window is asked whole, without condensing.  The
        arguments, result and errors are those of :meth:`assess`, but for one
        case (#909): when the condensation reads every batch and keeps nothing,
        the paper holds nothing on *statement*, and the reply reads it
        ``not_reported`` (no quote, :data:`EMPTY_DIGEST_EXPLANATION`), with no
        request to the model.  :meth:`assess` refuses that digest as
        ``CONDENSATION_FAILED``, as a run that lost a batch is here too.
        """
        return self._ask(
            title,
            text,
            [statement],
            statement.condense_query(),
            min_similarity,
            f"the transparency re-check of {statement.value}",
            empty_ok=True,
        )

    def _ask(
        self,
        title: str | None,
        text: str | None,
        asked: list[Statement],
        query: str,
        min_similarity: float,
        stage: str,
        *,
        empty_ok: bool = False,
    ) -> TransparencyReply:
        """The flow both questions share: check, condense once if over budget, ask, read.

        With *empty_ok*, a digest the condensation left empty, every batch
        read, answers each statement asked ``not_reported`` without a request
        (#909): a prompt over an empty paper would be judged as no paper.
        """
        try:
            similarity = check_min_similarity(min_similarity)
        except ValueError as exc:
            raise ProposalError(ProposalErrorKind.INVALID_SIMILARITY, str(exc)) from exc
        original = text or ""
        stripped = original.strip()
        title = (title or "").strip()
        if not stripped:
            raise ProposalError(ProposalErrorKind.EMPTY_INPUT, "the paper's text is empty")
        self._check_provider()
        self._raise_if_stopped()

        sent, condensed_from = stripped, None
        if len(stripped) > self.condense_config.max_context_chars:
            sent = self._condense_once(title, stripped, query, stage, empty_ok=empty_ok)
            condensed_from = len(stripped)
            # Only a caller that asked for an empty answer gets one, whatever condenser made it.
            if empty_ok and not sent:
                logger.info(
                    "%s of %r: the condensed paper holds nothing on it, read as not_reported",
                    stage,
                    title[:LABEL_CHARS],
                )
                reply = read_transparency_reply(
                    _nothing_found_reply(asked), asked, original, similarity
                )
                reply.condensed_from_chars = condensed_from
                return reply

        prompt = f"{_question(asked)}\n\nPaper Title: {title}\n\nPaper Text:\n{sent}"
        label = f"{stage} of {title[:LABEL_CHARS]!r}"
        reply = self._ask_until_readable(
            TRANSPARENCY_SYSTEM_PROMPT,
            prompt,
            lambda data: read_transparency_reply(data, asked, original, similarity),
            label,
        )
        reply.condensed_from_chars = condensed_from
        return reply
