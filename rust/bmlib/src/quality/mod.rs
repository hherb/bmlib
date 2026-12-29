// bmlib — shared library for biomedical literature tools
// Copyright (C) 2024-2026 Dr Horst Herb
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

//! Tiered quality assessment.
//!
//! A port of `bmlib/quality/` (3,768 Python lines).
//!
//! | Python | Here | Status |
//! |---|---|---|
//! | `quality/scoring_models.py` | [`scoring_models`] | ported |
//! | `quality/data_models.py` | [`data_models`] | ported |
//! | `quality/cochrane_models.py` | [`cochrane_models`] | ported |
//! | `quality/cochrane_formatter.py` | [`cochrane_formatter`] | ported |
//! | `quality/extractors.py` | [`extractors`] | ported (fixes #294, #297, #298) |
//! | `quality/manager.py` | [`manager`] | ported |
//! | `quality/metadata_filter.py` | [`metadata_filter`] | ported (Tier 1) |
//! | the two `_parse_data` halves | [`llm_parsers`] | ported (fixes #295) |
//! | `quality/_json_fields.py` | `json_fields` (private) | ported (#332, #958) |
//! | `quality/study_classifier.py` | [`study_classifier`] | ported (Tier 2) |
//! | `quality/quality_agent.py` | [`quality_agent`] | ported (Tier 3) |
//! | `quality/cochrane_assessor.py` | [`cochrane_assessor`] | ported (Tier 4) |
//! | `quality/rob2_algorithm.py` | [`rob2_algorithm`] | ported (evidence weight, piece 4a) |
//! | `quality/evidence_ladder.py` | [`evidence_ladder`] | ported (evidence weight, piece 5) |
//! | `quality/_full_text_agent.py` | [`full_text_agent`] | ported (evidence weight, pieces 1-4) |
//! | `quality/design_agent.py` | [`design_agent`] | ported (evidence weight, pieces 1, 2) |
//! | `quality/outcome_agent.py` | [`outcome_agent`] | ported (evidence weight, piece 3) |
//! | `quality/rob2_questions.py` | [`rob2_questions`] | ported (evidence weight, piece 4) |
//! | `quality/rob2_agent.py` | [`rob2_agent`] | ported (evidence weight, piece 4) |
//! | `quality/rob2_d5_checks.py` | [`rob2_d5_checks`] | ported (evidence weight, D5 from facts) |
//! | `quality/rob2_d5_facts.py` | [`rob2_d5_facts`] | ported (evidence weight, D5 from facts) |
//! | `quality/evidence_weight.py` | [`evidence_weight`] | ported (evidence weight, piece 6) |
//! | `quality/prisma2020_checklist.py` | [`prisma2020_checklist`] | on par (PRISMA 2020, the checklist) |
//! | `quality/prisma2020_parts.py` | [`prisma2020_parts`] | on par (PRISMA 2020, the split) |
//! | `quality/prisma2020_models.py` | [`prisma2020_models`] | on par (PRISMA 2020, reading a reply) |
//! | `quality/prisma2020_agent.py` | [`prisma2020_agent`] | on par (PRISMA 2020, the agent) |
//! | `quality/registry_ids.py` | [`registry_ids`] | new in bmlib, on par (transparency, registry IDs) |
//! | `quality/transparency_models.py` | [`transparency_models`] | new in bmlib, on par (transparency, reading a reply) |
//! | `quality/transparency_agent.py` | [`transparency_agent`] | new in bmlib, on par (transparency, the agent) |
//!
//! The three LLM tiers do not own a client. Each takes a
//! [`agent_chat::JsonChat`] — the message-carrying form of
//! [`crate::agents::ChatSource`] — so the retry, truncation and
//! `require_dict` rules stay in [`crate::agents::chat_json`] and the tiers are
//! driven by a scripted source in a test. Their answer **readers** are pure
//! functions ([`llm_parsers`] for tiers 2 and 3,
//! [`cochrane_assessor::parse_cochrane_assessment`] for Tier 4), which is what
//! the differential oracle pins.
//!
//! The rule-based extractors and the Cochrane formatters are **standalone** in
//! the Python library too: nothing in the tiered pipeline imports them, and
//! there is no conversion between [`scoring_models::DimensionScore`] and
//! `QualityAssessment`. Wiring the extractors in as a free pre-filter ahead of
//! Tier 1 is open work in the Python repo; this port mirrors the current state
//! rather than pre-empting that decision.
//!
//! `cochrane_assessor._condense`'s map-reduce half is ported now — the harness
//! is `context_processor`'s and the binding is
//! [`cochrane_assessor::LlmCondenser`], the production
//! [`cochrane_assessor::Condenser`]. The assessor keeps the rules the Python
//! applies to whatever a condenser returns, so a caller who supplies their own
//! is judged by the same ones.
//!
//! # The condensation seam
//!
//! Round 46 closed the last of the gaps this module's port left. Two defects
//! were behind it: the harness's rendering hooks (`format_item` and
//! `format_consolidated_item`) had **no call site** in the crate, so a processor
//! that decorates a consolidation level could not be written; and
//! `split_to_fit` underflowed, panicking on a decoration wider than the budget.
//! Both are fixed, and `LlmChunkProcessor` is the class that needed them.

pub mod agent_chat;
pub mod agreement;
pub mod appraisal_file;
pub mod cochrane_assessor;
pub mod cochrane_formatter;
pub mod cochrane_models;
pub mod data_models;
pub mod design_agent;
pub mod evidence_ladder;
pub mod evidence_weight;
pub mod extractors;
pub mod full_text_agent;
mod json_fields;
pub mod llm_parsers;
pub mod manager;
pub mod metadata_filter;
pub mod outcome_agent;
pub mod pico_agent;
pub mod pico_models;
pub mod prisma2020_agent;
pub mod prisma2020_checklist;
pub mod prisma2020_models;
pub mod prisma2020_parts;
pub mod quality_agent;
pub mod registry_ids;
pub mod rob2_agent;
pub mod rob2_algorithm;
pub mod rob2_d5_checks;
pub mod rob2_d5_facts;
pub mod rob2_questions;
pub mod scoring_models;
pub mod study_classifier;
pub mod transparency_agent;
pub mod transparency_models;

pub use agent_chat::{
    format_template, JsonChat, LlmChat, LlmContextModel, CONTEXT_MODEL_ATTEMPTS,
    CONTEXT_MODEL_JSON_RETRIES, STOPPED_MESSAGE,
};
pub use cochrane_assessor::{
    parse_cochrane_assessment, render_condense_consolidation, render_condense_extraction,
    AssessOptions, CochraneAssessor, CochraneStats, Condenser, LlmCondenser, StudyInput,
    COCHRANE_RESPONSE_FORMAT, COCHRANE_SYSTEM_PROMPT, COCHRANE_TASK_PROMPT,
    CONDENSE_CONSOLIDATION_PROMPT, CONDENSE_EXTRACTION_PROMPT, CONDENSE_QUERY,
    DEFAULT_CONDENSE_THRESHOLD_CHARS,
};
pub use cochrane_formatter::{
    domain_label, escape_html, format_complete_assessment_markdown,
    format_multiple_assessments_markdown, format_risk_of_bias_html, format_risk_of_bias_markdown,
    format_risk_of_bias_summary_markdown, format_study_characteristics_html,
    format_study_characteristics_markdown, get_cochrane_css, judgement_css_class, judgement_symbol,
    COCHRANE_CSS, MD_BOLD_END, MD_BOLD_START, MD_ITALIC_END, MD_ITALIC_START,
};
pub use cochrane_models::{
    bias_type_to_field, collapse_risk_of_bias, create_default_cochrane_risk_of_bias,
    create_default_risk_of_bias_item, judgement_to_bias_risk, CochraneInterventions, CochraneNotes,
    CochraneOutcomes, CochraneParticipants, CochraneRiskOfBias, CochraneStudyAssessment,
    CochraneStudyCharacteristics, RiskOfBiasItem, RiskOfBiasJudgement, UnknownBiasType,
    ASSESSMENT_VERSION, ROB_DOMAINS, ROB_JUDGEMENT_HIGH, ROB_JUDGEMENT_LOW, ROB_JUDGEMENT_UNCLEAR,
    SEVERITY_ORDER, VALID_ROB_JUDGEMENTS,
};
pub use data_models::{
    design_to_randomized, design_to_score, design_to_tier, designs_per_tier, study_design_from_str,
    BiasRisk, QualityAssessment, QualityFilter, QualityTier, RctLayout, StudyDesign,
    VALID_BIAS_VALUES,
};
pub use design_agent::{
    design_prompt_chars, read_design_reply, DesignAgent, DesignProposal, LlmQueryCondenser,
    ProposalError, QueryCondenser, DESIGN_CONDENSE_QUERY, DESIGN_PROMPT_VERSION,
    DESIGN_SYSTEM_PROMPT, DESIGN_TASK_PROMPT,
};
pub use evidence_ladder::{
    build_ladder, paper_weight, start_level, EffectScale, EvidenceLadder, LadderReason,
    LadderSettings, LadderStep, Level, ReportedResult, LADDER_VERSION,
};
pub use evidence_weight::{
    assess_outcome, assess_unattended, covered_start, AgentOptions, AssessedOutcome,
    EvidenceWeight, EvidenceWeightError,
};
pub use extractors::{
    calculate_sample_size_score, extract_sample_size_dimension, extract_study_type,
    extract_text_context, find_ci_context, find_power_calc_context, find_sample_size,
    get_extracted_sample_size, get_extracted_study_type, has_ci_reporting, has_exclusion_pattern,
    has_power_calculation, is_denied, iter_keyword_positions, parse_number,
    prepare_extractor_search_text, CI_PATTERNS, COUNT, DEFAULT_STUDY_TYPE_HIERARCHY,
    DEFAULT_STUDY_TYPE_KEYWORDS, DENIAL_LOOKAROUND, EXCLUSION_CONTEXT_WINDOW,
    POWER_CALCULATION_KEYWORDS, POWER_CALCULATION_PATTERNS, SAMPLE_SIZE_PATTERNS,
    SINGULAR_ONLY_STUDY_TYPES, STUDY_TYPE_EXCLUSIONS, STUDY_TYPE_PATTERNS, STUDY_TYPE_PRIORITY,
};
pub use outcome_agent::{
    outcome_prompt_chars, read_outcome_reply, OutcomeAgent, OutcomeProposal, ProposedOutcome,
    OUTCOME_CONDENSE_QUERY, OUTCOME_PROMPT_VERSION, OUTCOME_SYSTEM_PROMPT, OUTCOME_TASK_PROMPT,
};
pub use pico_agent::{
    quote_is_too_short, read_extraction, read_part, read_suitability, verify_quotes, PicoAgent,
    QuoteCheck, EXTRACTION_RESPONSE_FORMAT, EXTRACTION_TASK_PROMPT,
    PICO_CONDENSE_CONSOLIDATION_PROMPT, PICO_CONDENSE_EXTRACTION_PROMPT, PICO_CONDENSE_QUERY,
    PICO_PARTS, PICO_SYSTEM_PROMPT, QUOTE_MIN_WORDS, SUITABILITY_RESPONSE_FORMAT,
    SUITABILITY_TASK_PROMPT,
};
pub use pico_models::{
    PicoCitation, PicoContradictedQuote, PicoError, PicoExtraction, PicoPart, PicoPartState,
    PicoPrepared, PicoSuitability,
};
// The two suitability prompts stay under `prisma2020_agent`: PICO's share
// their names.
pub use prisma2020_agent::{
    part_prompt_chars, suitability_prompt_chars, Prisma2020Agent, PrismaCondenser, PrismaError,
    PrismaPrepared, PART_RESPONSE_FORMAT, PART_TASK_PROMPT, PRISMA_CONDENSE_CONSOLIDATION_PROMPT,
    PRISMA_CONDENSE_EXTRACTION_PROMPT, PRISMA_SYSTEM_PROMPT, SUITABILITY_CONDENSE_QUERY,
};
pub use prisma2020_checklist::{ChecklistItem, ChecklistSection, CHECKLIST, KEY_ITEMS};
pub use prisma2020_models::{
    read_part_reply, shown_judgement, ItemAssessment, PartAssessment, PrismaJudgement, Suitability,
};
pub use prisma2020_parts::{part_query, plan_parts, PartPlan, PartsError, PART_OVERHEAD_CHARS};
pub use quality_agent::{QualityAgent, ASSESSMENT_SYSTEM_PROMPT, ASSESSMENT_USER_TEMPLATE};
pub use rob2_agent::{
    combine_outcome, domain_prompt, domain_prompt_chars, escalation_message, plan_rob2,
    read_domain_reply, read_escalation_reply, rob2_overall, DomainAssessment, DomainResult,
    Escalation, MachineAnswer, OutcomeRob2, Rob2Agent, Rob2Digests, Rob2Escalation, Rob2Run,
    Rob2RunError, Rob2Step, NOT_APPLICABLE, ROB2_DOMAIN_PROMPT, ROB2_SYSTEM_PROMPT,
};
pub use rob2_algorithm::{
    allowed_answers, applicable_questions, domain_judgement, needs_escalation_decision,
    overall_judgement, questions, Answer, Answers, Domain, Judgement, Rob2Error, Scope,
    ROB2_ALGORITHM_VERSION,
};
pub use scoring_models::{
    AssessmentDetail, DimensionScore, ALL_DIMENSIONS, DIMENSION_METHODOLOGICAL_QUALITY,
    DIMENSION_REPLICATION_STATUS, DIMENSION_RISK_OF_BIAS, DIMENSION_SAMPLE_SIZE,
    DIMENSION_STUDY_DESIGN,
};
pub use study_classifier::{StudyClassifier, CLASSIFIER_SYSTEM_PROMPT, CLASSIFIER_USER_TEMPLATE};
