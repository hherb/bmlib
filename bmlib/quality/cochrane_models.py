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

"""Cochrane-aligned data models for study assessment.

Models that match the Cochrane Handbook requirements for systematic
reviews:

- **Study characteristics table** — Methods, Participants, Interventions,
  Outcomes, Notes.
- **Risk of Bias assessment** — the nine standard Cochrane RoB domains,
  each with a judgement and supporting text.

These are a strict superset of :class:`bmlib.quality.BiasRisk`: where
``BiasRisk`` records five domains as bare strings, this captures nine
domains with rationale plus the full study-characteristics table.

Reference: Cochrane Handbook for Systematic Reviews of Interventions
(https://training.cochrane.org/handbook).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from bmlib.quality._json_fields import (
    as_bool,
    as_dict,
    as_float,
    as_int,
    as_int_map,
    as_str_list,
    as_text,
    text_or,
)
from bmlib.quality.data_models import BiasRisk

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Risk of bias judgement options (Cochrane standard).
ROB_JUDGEMENT_LOW = "Low risk"
ROB_JUDGEMENT_HIGH = "High risk"
ROB_JUDGEMENT_UNCLEAR = "Unclear risk"

#: What a text field the source did not report reads as.
_NOT_REPORTED = "Not reported"

# Valid judgement values for validation.
VALID_ROB_JUDGEMENTS = {ROB_JUDGEMENT_LOW, ROB_JUDGEMENT_HIGH, ROB_JUDGEMENT_UNCLEAR}

# ``BiasRisk``'s vocabulary, weakest first.  The order *is* the severity
# ranking used when several Cochrane domains collapse onto one ``BiasRisk``
# field: "unclear" outranks "low" because an unreported domain is not a clean
# bill of health — you cannot claim low selection-bias risk when allocation
# concealment was never described.
_SEVERITY_ORDER = ("low", "unclear", "high")

# Cochrane judgement string → the word ``BiasRisk`` uses for it.
_JUDGEMENT_TO_BIAS_RISK = {
    ROB_JUDGEMENT_LOW: "low",
    ROB_JUDGEMENT_UNCLEAR: "unclear",
    ROB_JUDGEMENT_HIGH: "high",
}

# ``RiskOfBiasItem.bias_type`` → the ``BiasRisk`` field it feeds.  The 9→5
# grouping is read off the items themselves rather than written out per
# domain, so a tenth domain of an existing type collapses correctly without
# this function being touched.
_BIAS_TYPE_TO_FIELD = {
    "selection bias": "selection",
    "performance bias": "performance",
    "detection bias": "detection",
    "attrition bias": "attrition",
    "reporting bias": "reporting",
}


def _required_text(data: dict[str, Any], key: str) -> str:
    """Read a required string field, naming it when it is missing."""
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"the risk of bias item has no {key!r}")
    return value


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class RiskOfBiasJudgement(Enum):
    """Cochrane Risk of Bias judgement categories."""

    LOW = "Low risk"
    HIGH = "High risk"
    UNCLEAR = "Unclear risk"

    @classmethod
    def from_string(cls, value: str) -> RiskOfBiasJudgement:
        """Convert a string to a judgement, tolerating case and variations.

        Unknown values fall back to :attr:`UNCLEAR` (with a warning).
        """
        value_lower = value.lower().strip()

        if value_lower in ("low", "low risk", "low_risk"):
            return cls.LOW
        if value_lower in ("high", "high risk", "high_risk"):
            return cls.HIGH
        if value_lower in ("unclear", "unclear risk", "unclear_risk", "unknown"):
            return cls.UNCLEAR

        logger.warning("Unknown RoB judgement '%s', defaulting to UNCLEAR", value)
        return cls.UNCLEAR


# ---------------------------------------------------------------------------
# Risk of Bias data models
# ---------------------------------------------------------------------------


@dataclass
class RiskOfBiasItem:
    """A single risk-of-bias domain assessment.

    Attributes:
        domain: Name of the bias domain (e.g. "Random sequence generation").
        bias_type: Category of bias (e.g. "selection bias").
        judgement: One of "Low risk", "High risk", "Unclear risk".
        support_for_judgement: Text explaining the basis for the judgement.
        outcome_type: For detection bias, "subjective" or "objective".
    """

    domain: str
    bias_type: str
    judgement: str
    support_for_judgement: str
    outcome_type: str | None = None

    def __post_init__(self) -> None:
        """Warn if the judgement is not one of the allowed values."""
        if self.judgement not in VALID_ROB_JUDGEMENTS:
            logger.warning(
                "Invalid RoB judgement '%s' for domain '%s', expected one of %s",
                self.judgement,
                self.domain,
                sorted(VALID_ROB_JUDGEMENTS),
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a dict (``outcome_type`` omitted when unset)."""
        result = {
            "domain": self.domain,
            "bias_type": self.bias_type,
            "judgement": self.judgement,
            "support_for_judgement": self.support_for_judgement,
        }
        if self.outcome_type:
            result["outcome_type"] = self.outcome_type
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RiskOfBiasItem:
        """Build a :class:`RiskOfBiasItem` from a dict.

        Raises:
            ValueError: If one of the four required keys is absent or not a
                string, naming it.  A domain with no judgement is not a
                domain, and defaulting it would fabricate one.
        """
        return cls(
            domain=_required_text(data, "domain"),
            bias_type=_required_text(data, "bias_type"),
            judgement=_required_text(data, "judgement"),
            support_for_judgement=_required_text(data, "support_for_judgement"),
            outcome_type=as_text(data.get("outcome_type")),
        )


@dataclass
class CochraneRiskOfBias:
    """Complete Cochrane Risk of Bias assessment across nine domains.

    Selection bias (4): random sequence generation, allocation concealment,
    baseline outcome measurements, baseline characteristics. Performance bias
    (1): blinding of participants and personnel. Detection bias (2): blinding
    of outcome assessment, split by subjective/objective outcomes. Attrition
    bias (1): incomplete outcome data. Reporting bias (1): selective reporting.
    """

    random_sequence_generation: RiskOfBiasItem
    allocation_concealment: RiskOfBiasItem
    baseline_outcome_measurements: RiskOfBiasItem
    baseline_characteristics: RiskOfBiasItem
    blinding_participants_personnel: RiskOfBiasItem
    blinding_outcome_assessment_subjective: RiskOfBiasItem
    blinding_outcome_assessment_objective: RiskOfBiasItem
    incomplete_outcome_data: RiskOfBiasItem
    selective_reporting: RiskOfBiasItem

    def to_dict(self) -> dict[str, Any]:
        """Serialise all nine domains to a dict."""
        return {
            "random_sequence_generation": self.random_sequence_generation.to_dict(),
            "allocation_concealment": self.allocation_concealment.to_dict(),
            "baseline_outcome_measurements": self.baseline_outcome_measurements.to_dict(),
            "baseline_characteristics": self.baseline_characteristics.to_dict(),
            "blinding_participants_personnel": self.blinding_participants_personnel.to_dict(),
            "blinding_outcome_assessment_subjective": (
                self.blinding_outcome_assessment_subjective.to_dict()
            ),
            "blinding_outcome_assessment_objective": (
                self.blinding_outcome_assessment_objective.to_dict()
            ),
            "incomplete_outcome_data": self.incomplete_outcome_data.to_dict(),
            "selective_reporting": self.selective_reporting.to_dict(),
        }

    def to_list(self) -> list[RiskOfBiasItem]:
        """Return the domains as a list in Cochrane table order."""
        return [
            self.random_sequence_generation,
            self.allocation_concealment,
            self.baseline_outcome_measurements,
            self.baseline_characteristics,
            self.blinding_participants_personnel,
            self.blinding_outcome_assessment_subjective,
            self.blinding_outcome_assessment_objective,
            self.incomplete_outcome_data,
            self.selective_reporting,
        ]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CochraneRiskOfBias:
        """Build a :class:`CochraneRiskOfBias` from a dict.

        Raises:
            ValueError: If any of the nine domains is absent or not an
                object, naming it.  Nine domains is what the type promises,
                and an "Unclear risk" stand-in would be indistinguishable
                from a real judgement.
        """
        domains: dict[str, RiskOfBiasItem] = {}
        # Derived from the dataclass rather than restated, so a domain added
        # to the type cannot be one this reader never asks for.
        for name in (f.name for f in fields(cls)):
            raw = data.get(name)
            if not isinstance(raw, dict):
                raise ValueError(f"the risk of bias has no {name!r} domain")
            domains[name] = RiskOfBiasItem.from_dict(raw)
        return cls(**domains)

    def get_summary_counts(self) -> dict[str, int]:
        """Count how many domains fall into each judgement category."""
        counts = {
            ROB_JUDGEMENT_LOW: 0,
            ROB_JUDGEMENT_HIGH: 0,
            ROB_JUDGEMENT_UNCLEAR: 0,
        }
        for item in self.to_list():
            if item.judgement in counts:
                counts[item.judgement] += 1
        return counts


# ---------------------------------------------------------------------------
# Study characteristics data models
# ---------------------------------------------------------------------------


@dataclass
class CochraneParticipants:
    """Participants section of the Cochrane study-characteristics table."""

    setting: str
    population: str
    inclusion_criteria: list[str] | None = None
    exclusion_criteria: list[str] | None = None
    total_participants: int | None = None
    group_sizes: dict[str, int] | None = None
    baseline_characteristics_reported: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a dict."""
        return {
            "setting": self.setting,
            "population": self.population,
            "inclusion_criteria": self.inclusion_criteria,
            "exclusion_criteria": self.exclusion_criteria,
            "total_participants": self.total_participants,
            "group_sizes": self.group_sizes,
            "baseline_characteristics_reported": self.baseline_characteristics_reported,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CochraneParticipants:
        """Build from a dict, defaulting missing text to "Not reported".

        *Missing* covers ``null`` and a wrong type as well as an absent key
        (#317): the Cochrane prompt tells the model to answer ``null`` for
        what the text does not report, and ``data.get(k, default)`` returns
        its default only for an absent key, so ``"setting": null`` rendered as
        ``"Setting: None"``.  Every field below is narrowed to its annotated
        type (:mod:`bmlib.quality._json_fields`).
        """
        return cls(
            setting=text_or(data.get("setting"), _NOT_REPORTED, "setting"),
            population=text_or(data.get("population"), _NOT_REPORTED, "population"),
            inclusion_criteria=as_str_list(data.get("inclusion_criteria"), "inclusion_criteria"),
            exclusion_criteria=as_str_list(data.get("exclusion_criteria"), "exclusion_criteria"),
            total_participants=as_int(data.get("total_participants"), "total_participants"),
            group_sizes=as_int_map(data.get("group_sizes"), "group_sizes"),
            baseline_characteristics_reported=bool(
                as_bool(
                    data.get("baseline_characteristics_reported"),
                    "baseline_characteristics_reported",
                )
            ),
        )

    def format_for_table(self) -> str:
        """Format participant info for the characteristics table."""
        lines = [f"Setting: {self.setting}", "", self.population]

        if self.total_participants:
            if self.group_sizes:
                group_str = ", ".join(f"{k}: {v}" for k, v in self.group_sizes.items())
                lines.append(f"N={self.total_participants} ({group_str})")
            else:
                lines.append(f"N={self.total_participants}")

        return "\n".join(lines)


@dataclass
class CochraneInterventions:
    """Interventions section of the Cochrane study-characteristics table."""

    description: str
    intervention_groups: list[str] | None = None
    control_description: str | None = None
    duration: str | None = None
    setting: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a dict."""
        return {
            "description": self.description,
            "intervention_groups": self.intervention_groups,
            "control_description": self.control_description,
            "duration": self.duration,
            "setting": self.setting,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CochraneInterventions:
        """Build from a dict, defaulting a missing description.

        Narrowed as :meth:`CochraneParticipants.from_dict` is.
        """
        return cls(
            description=text_or(data.get("description"), _NOT_REPORTED, "description"),
            intervention_groups=as_str_list(data.get("intervention_groups"), "intervention_groups"),
            control_description=as_text(data.get("control_description"), "control_description"),
            duration=as_text(data.get("duration"), "duration"),
            setting=as_text(data.get("setting"), "setting"),
        )


@dataclass
class CochraneOutcomes:
    """Outcomes section of the Cochrane study-characteristics table."""

    description: str
    primary_outcomes: list[str] | None = None
    secondary_outcomes: list[str] | None = None
    outcome_timepoints: list[str] | None = None
    outcome_assessment_methods: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a dict."""
        return {
            "description": self.description,
            "primary_outcomes": self.primary_outcomes,
            "secondary_outcomes": self.secondary_outcomes,
            "outcome_timepoints": self.outcome_timepoints,
            "outcome_assessment_methods": self.outcome_assessment_methods,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CochraneOutcomes:
        """Build from a dict, defaulting a missing description.

        Narrowed as :meth:`CochraneParticipants.from_dict` is.
        """
        return cls(
            description=text_or(data.get("description"), _NOT_REPORTED, "description"),
            primary_outcomes=as_str_list(data.get("primary_outcomes"), "primary_outcomes"),
            secondary_outcomes=as_str_list(data.get("secondary_outcomes"), "secondary_outcomes"),
            outcome_timepoints=as_str_list(data.get("outcome_timepoints"), "outcome_timepoints"),
            outcome_assessment_methods=as_str_list(
                data.get("outcome_assessment_methods"), "outcome_assessment_methods"
            ),
        )


@dataclass
class CochraneNotes:
    """Notes section of the Cochrane study-characteristics table.

    Captures follow-up, funding, conflicts of interest, ethics, and trial
    registration — the transparency-relevant metadata Cochrane requires.
    """

    follow_up_periods: list[str] | None = None
    funding_source: str | None = None
    conflicts_of_interest: str | None = None
    ethical_approval: str | None = None
    trial_registration: str | None = None
    publication_status: str | None = None
    additional_notes: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a dict."""
        return {
            "follow_up_periods": self.follow_up_periods,
            "funding_source": self.funding_source,
            "conflicts_of_interest": self.conflicts_of_interest,
            "ethical_approval": self.ethical_approval,
            "trial_registration": self.trial_registration,
            "publication_status": self.publication_status,
            "additional_notes": self.additional_notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CochraneNotes:
        """Build from a dict.

        Narrowed as :meth:`CochraneParticipants.from_dict` is.
        """
        return cls(
            follow_up_periods=as_str_list(data.get("follow_up_periods"), "follow_up_periods"),
            funding_source=as_text(data.get("funding_source"), "funding_source"),
            conflicts_of_interest=as_text(
                data.get("conflicts_of_interest"), "conflicts_of_interest"
            ),
            ethical_approval=as_text(data.get("ethical_approval"), "ethical_approval"),
            trial_registration=as_text(data.get("trial_registration"), "trial_registration"),
            publication_status=as_text(data.get("publication_status"), "publication_status"),
            additional_notes=as_str_list(data.get("additional_notes"), "additional_notes"),
        )

    def format_for_table(self) -> str:
        """Format the notes for the characteristics table."""
        lines = []

        if self.follow_up_periods:
            lines.append(f"Follow-up at {', '.join(self.follow_up_periods)}")
        if self.funding_source:
            lines.append(f"Funding: {self.funding_source}")
        if self.conflicts_of_interest:
            lines.append(f"Conflicts of interest: {self.conflicts_of_interest}")
        if self.ethical_approval:
            lines.append(f"Ethical approval: {self.ethical_approval}")
        if self.trial_registration:
            lines.append(f"Trial registration: {self.trial_registration}")
        if self.publication_status:
            lines.append(f"Publication status: {self.publication_status}")
        if self.additional_notes:
            lines.extend(self.additional_notes)

        return "\n\n".join(lines) if lines else "No additional notes"


@dataclass
class CochraneStudyCharacteristics:
    """The complete Cochrane study-characteristics table for one study.

    Five sections — Methods, Participants, Interventions, Outcomes, Notes —
    plus optional identifying metadata.
    """

    study_id: str
    methods: str
    participants: CochraneParticipants
    interventions: CochraneInterventions
    outcomes: CochraneOutcomes
    notes: CochraneNotes

    document_id: int | None = None
    document_title: str | None = None
    pmid: str | None = None
    doi: str | None = None
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        """Stamp a UTC creation time when none was supplied."""
        if self.created_at is None:
            self.created_at = datetime.now(UTC)

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a dict (``created_at`` as ISO 8601)."""
        return {
            "study_id": self.study_id,
            "methods": self.methods,
            "participants": self.participants.to_dict(),
            "interventions": self.interventions.to_dict(),
            "outcomes": self.outcomes.to_dict(),
            "notes": self.notes.to_dict(),
            "document_id": self.document_id,
            "document_title": self.document_title,
            "pmid": self.pmid,
            "doi": self.doi,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CochraneStudyCharacteristics:
        """Build from a dict produced by :meth:`to_dict`, or a partial one.

        No field is required (#310).  ``study_id``, ``methods`` and the four
        sections were read by direct index while the five identity fields
        beside them used ``.get()``, so a partial ``cochrane_assessment`` —
        which :meth:`QualityAssessment.to_dict` deliberately writes through —
        could not be read back.  A missing text reads ``"Not reported"``, as
        its siblings' does, and a missing section is that section's own
        defaults.  The identity fields are the caller's, not the model's, so
        they are read verbatim — ``study_id`` included, defaulting only when
        absent or ``null`` — except ``created_at``, which is parsed: one that
        is not an ISO 8601 string reads as absent (and ``__post_init__``
        stamps the time, as it always did for an absent one) rather than
        raising ``TypeError`` or ``ValueError`` out of a table whose every
        other field was readable.
        """
        study_id = data.get("study_id")
        return cls(
            study_id=_NOT_REPORTED if study_id is None else study_id,
            methods=text_or(data.get("methods"), _NOT_REPORTED, "methods"),
            participants=CochraneParticipants.from_dict(
                as_dict(data.get("participants"), "participants")
            ),
            interventions=CochraneInterventions.from_dict(
                as_dict(data.get("interventions"), "interventions")
            ),
            outcomes=CochraneOutcomes.from_dict(as_dict(data.get("outcomes"), "outcomes")),
            notes=CochraneNotes.from_dict(as_dict(data.get("notes"), "notes")),
            document_id=data.get("document_id"),
            document_title=data.get("document_title"),
            pmid=data.get("pmid"),
            doi=data.get("doi"),
            created_at=_read_created_at(data.get("created_at")),
        )


def _read_created_at(value: object) -> datetime | None:
    """Parse a stored ``created_at``, or ``None`` when it does not parse."""
    if not value:
        return None
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    logger.debug("Reading created_at %r as absent: not an ISO 8601 string", value)
    return None


# ---------------------------------------------------------------------------
# Complete Cochrane assessment
# ---------------------------------------------------------------------------


@dataclass
class CochraneStudyAssessment:
    """A complete Cochrane-aligned study assessment.

    Combines the study-characteristics table with the nine-domain risk-of-bias
    assessment, plus optional overall scoring metadata (a superset of the
    Cochrane template).
    """

    study_characteristics: CochraneStudyCharacteristics
    risk_of_bias: CochraneRiskOfBias

    overall_quality_score: float | None = None  # 0-10 scale
    overall_confidence: float | None = None  # 0-1 scale
    evidence_level: str | None = None  # e.g. "Level 2 (moderate-high)"
    assessment_notes: list[str] | None = None

    assessment_version: str = "2.0.0"

    # Set to the original character count when the text was condensed by
    # ``bmlib.context_processor`` before assessment; ``None`` when the paper
    # went to the model whole.  A judgement made over an LLM-condensed digest
    # is weaker evidence than one made over the paper, so it says so rather
    # than leaving the caller to infer it.  Declared last: downstream projects
    # construct this positionally.
    condensed_from_chars: int | None = None

    # The ``ProcessingStatus`` value (``"completed"``, ``"partial"``,
    # ``"truncated"``) the condensation pass finished with, when the text was
    # condensed; ``None`` when it was not.  A ``"partial"`` condensation means
    # one or more extraction batches failed after retries, so whole sections
    # of the paper are absent from the digest the nine-domain judgement ran
    # over — a fact the model's own ``overall_confidence`` cannot know, since
    # it is a property of the pipeline, not of the paper.  Before this field,
    # that fact lived only as a sentence appended to ``assessment_notes``,
    # mixed in with the model's own prose and unparseable by a caller; the
    # prose note is still added, for a human reader, alongside this
    # structured one.  Declared last, after ``condensed_from_chars``:
    # downstream projects construct this positionally.
    condensation_status: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a dict."""
        return {
            "study_characteristics": self.study_characteristics.to_dict(),
            "risk_of_bias": self.risk_of_bias.to_dict(),
            "overall_quality_score": self.overall_quality_score,
            "overall_confidence": self.overall_confidence,
            "evidence_level": self.evidence_level,
            "assessment_notes": self.assessment_notes,
            "assessment_version": self.assessment_version,
            "condensed_from_chars": self.condensed_from_chars,
            "condensation_status": self.condensation_status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CochraneStudyAssessment:
        """Build from a dict produced by :meth:`to_dict`.

        The two sections are the required fields: an assessment with neither
        is not an assessment, and nine "Unclear risk" domains filled in for an
        absent ``risk_of_bias`` would be a fabricated one.  The optional
        fields are narrowed to their annotated types, so a number is not an
        ``evidence_level`` (#318) and a list keeps only its string notes
        (#319).

        Raises:
            ValueError: If either section is absent or not an object, or the
                risk of bias is incomplete, naming what is missing.
                :meth:`QualityAssessment.from_dict` relies on this being the
                one exception an incomplete dict raises.
        """
        characteristics = data.get("study_characteristics")
        if not isinstance(characteristics, dict):
            raise ValueError("the assessment has no study_characteristics section")
        risk_of_bias = data.get("risk_of_bias")
        if not isinstance(risk_of_bias, dict):
            raise ValueError("the assessment has no risk_of_bias section")
        return cls(
            study_characteristics=CochraneStudyCharacteristics.from_dict(characteristics),
            risk_of_bias=CochraneRiskOfBias.from_dict(risk_of_bias),
            overall_quality_score=as_float(data.get("overall_quality_score")),
            overall_confidence=as_float(data.get("overall_confidence")),
            evidence_level=as_text(data.get("evidence_level")),
            assessment_notes=as_str_list(data.get("assessment_notes")),
            assessment_version=text_or(data.get("assessment_version"), "2.0.0"),
            condensed_from_chars=data.get("condensed_from_chars"),
            condensation_status=data.get("condensation_status"),
        )

    @property
    def study_id(self) -> str:
        """The study identifier (from the characteristics table)."""
        return self.study_characteristics.study_id

    @property
    def document_id(self) -> int | None:
        """The document id (from the characteristics table), if any."""
        return self.study_characteristics.document_id


# ---------------------------------------------------------------------------
# Factory functions
# ---------------------------------------------------------------------------


def create_default_risk_of_bias_item(
    domain: str,
    bias_type: str,
    outcome_type: str | None = None,
) -> RiskOfBiasItem:
    """Create an "Unclear risk" item for when information is unavailable."""
    return RiskOfBiasItem(
        domain=domain,
        bias_type=bias_type,
        judgement=ROB_JUDGEMENT_UNCLEAR,
        support_for_judgement="Not reported or insufficient information to assess",
        outcome_type=outcome_type,
    )


def create_default_cochrane_risk_of_bias() -> CochraneRiskOfBias:
    """Create a RoB assessment with all nine domains set to "Unclear risk"."""
    return CochraneRiskOfBias(
        random_sequence_generation=create_default_risk_of_bias_item(
            "Random sequence generation", "selection bias"
        ),
        allocation_concealment=create_default_risk_of_bias_item(
            "Allocation concealment", "selection bias"
        ),
        baseline_outcome_measurements=create_default_risk_of_bias_item(
            "Baseline outcome measurements", "selection bias"
        ),
        baseline_characteristics=create_default_risk_of_bias_item(
            "Baseline characteristics", "selection bias"
        ),
        blinding_participants_personnel=create_default_risk_of_bias_item(
            "Blinding of participants and personnel", "performance bias"
        ),
        blinding_outcome_assessment_subjective=create_default_risk_of_bias_item(
            "Blinding of outcome assessment (subjective outcomes)",
            "detection bias",
            outcome_type="subjective",
        ),
        blinding_outcome_assessment_objective=create_default_risk_of_bias_item(
            "Blinding of outcome assessment (objective outcomes)",
            "detection bias",
            outcome_type="objective",
        ),
        incomplete_outcome_data=create_default_risk_of_bias_item(
            "Incomplete outcome data", "attrition bias"
        ),
        selective_reporting=create_default_risk_of_bias_item(
            "Selective reporting", "reporting bias"
        ),
    )


def collapse_risk_of_bias(rob: CochraneRiskOfBias) -> BiasRisk:
    """Reduce the nine Cochrane domains to the five :class:`BiasRisk` domains.

    Each :class:`RiskOfBiasItem` already names its target through
    ``bias_type``, so the grouping is derived rather than hard-coded: four
    domains feed ``selection``, two feed ``detection``, and one each feeds
    ``performance``, ``attrition`` and ``reporting``.

    Where several domains collapse onto one field the **worst wins**, ranked
    ``high`` > ``unclear`` > ``low``.  Judgements are normalised through
    :meth:`RiskOfBiasJudgement.from_string` first, so an item carrying
    ``"low"`` rather than ``"Low risk"`` is not miscounted as unclear.

    A ``BiasRisk`` field with no contributing item — which only happens for a
    hand-built :class:`CochraneRiskOfBias` missing one of its nine standard
    domains, since the nine bmlib itself produces always cover all five
    ``bias_type`` categories — keeps ``BiasRisk``'s own ``"unclear"`` default
    rather than being set explicitly.  That is a different failure from the
    one the raise below guards: an unrecognised ``bias_type`` would silently
    *drop evidence that was reported*, while an absent field here reports
    exactly what it is — nothing was reported for that domain, which is what
    "unclear" already means.

    Args:
        rob: The nine-domain assessment to reduce.

    Returns:
        The five-domain equivalent.

    Raises:
        ValueError: If any item's ``bias_type`` is not one of the five
            Cochrane categories.  Silently dropping it would return a
            ``BiasRisk`` that looks complete and is not.
    """
    worst: dict[str, int] = {}

    for item in rob.to_list():
        target = _BIAS_TYPE_TO_FIELD.get(item.bias_type.strip().lower())
        if target is None:
            raise ValueError(
                f"Cannot collapse domain {item.domain!r}: unknown bias_type "
                f"{item.bias_type!r}. Expected one of {sorted(_BIAS_TYPE_TO_FIELD)}."
            )
        judgement = RiskOfBiasJudgement.from_string(item.judgement).value
        rank = _SEVERITY_ORDER.index(_JUDGEMENT_TO_BIAS_RISK[judgement])
        if rank > worst.get(target, -1):
            worst[target] = rank

    return BiasRisk(**{target: _SEVERITY_ORDER[rank] for target, rank in worst.items()})
