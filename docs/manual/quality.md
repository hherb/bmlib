# bmlib.quality — Quality Assessment Pipeline

Tiered quality assessment pipeline for biomedical publications, inspired by the Oxford Centre for Evidence-Based Medicine (CEBM) evidence hierarchy. The pipeline escalates from free metadata checks to increasingly capable LLM assessments:

- **Tier 1:** PubMed metadata classification (free, instant)
- **Tier 2:** LLM study-design classification (cheap model, ~$0.001/doc)
- **Tier 3:** Deep methodological assessment (capable model, ~$0.003/doc)
- **Tier 4:** Cochrane-aligned assessment — nine-domain risk of bias plus the study-characteristics table (capable model; opt in via `QualityFilter(use_cochrane_assessment=True)`, off by default)

Tier 2 runs by default when Tier 1's metadata result is not confident enough (`use_llm_classification=True`); Tiers 3 and 4 are opt-in via [`QualityFilter`](#qualityfilter). Tier 3 supersedes every shallower tier when requested, rather than running alongside it — provided its result names a study design; one that names none is discarded *(0.12.0, #489)*; Tier 4 supersedes Tier 3, but still needs a classification tier to supply the `study_design` it does not produce itself — see [Cochrane assessment](#cochrane-assessment). Alongside the pipeline, the module ships two toolkits that remain **standalone**: Cochrane table formatters, and rule-based (LLM-free) extractors with an audit-trail scoring model.

> **The Cochrane half is wired in; the formatters and extractors are not.**
> `QualityManager` now imports `cochrane_assessor` and `cochrane_models` alongside `data_models`, `metadata_filter`, `study_classifier`, and `quality_agent`. Tier 3 (`QualityAgent`) still produces only the five-domain [`BiasRisk`](#biasrisk) — never a [`CochraneRiskOfBias`](#cochraneriskofbias) — but Tier 4 (`CochraneAssessor`) produces the nine-domain table directly, and [`collapse_risk_of_bias()`](#collapse_risk_of_bias) is the conversion function from `CochraneRiskOfBias` to `BiasRisk` that used not to exist. See [Cochrane assessment](#cochrane-assessment) below. `cochrane_formatter` and `extractors` remain untouched: no tier calls them, and there is still no conversion between [`DimensionScore`](#dimensionscore) and [`QualityAssessment`](#qualityassessment). Render Cochrane tables and call the extractors yourself.

## Module layout

| Submodule | Contents | Wired into the pipeline? |
|-----------|----------|--------------------------|
| `data_models` | `StudyDesign`, `QualityTier`, `BiasRisk`, `QualityAssessment`, `QualityFilter`, design mappings | Yes |
| `metadata_filter` | Tier 1 — `classify_from_metadata()` | Yes |
| `study_classifier` | Tier 2 — `StudyClassifier` | Yes |
| `quality_agent` | Tier 3 — `QualityAgent` | Yes |
| `cochrane_assessor` | Tier 4 — `CochraneAssessor` | Yes |
| `manager` | `QualityManager` orchestrator | Yes |
| `pico_agent` | `PicoAgent` — the PICO breakdown, its parts backed by verified quotes *(0.12.0)* | **No — called directly** |
| `pico_models` | `PicoExtraction`, `PicoPart`, `PicoSuitability`, `PicoError` *(0.12.0)*, `PicoPrepared` *(0.13.0)* | **No — produced by `pico_agent`** |
| `prisma2020_checklist` | `CHECKLIST`, `ChecklistItem`, `ChecklistSection`, `KEY_ITEMS` — the PRISMA 2020 checklist as data *(0.15.0)* | **No — read by `prisma2020_agent`** |
| `prisma2020_parts` | `plan_parts`, `PartPlan`, `PartsError`, `part_query` — a run split to a reply budget *(0.15.0)* | **No — called directly** |
| `prisma2020_models` | `read_part_reply`, `shown_judgement`, `ItemAssessment`, `PartAssessment`, `PrismaJudgement`, `Suitability` *(0.15.0)* | **No — produced by `prisma2020_agent`** |
| `prisma2020_agent` | `Prisma2020Agent` — PRISMA 2020 reporting, a part at a time, every judgement backed by a located quote *(0.15.0)* | **No — called directly** |
| `design_agent` | `DesignAgent`, `DesignProposal`, `ProposalError`, `QueryCondenser` — the paper's own design and RCT layout *(0.14.0)* | **No — called by `assess_unattended`, or directly** |
| `outcome_agent` | `OutcomeAgent`, `OutcomeProposal`, `ProposedOutcome` — the primary outcomes and their results *(0.14.0)* | **No — called by `assess_unattended`, or directly** |
| `rob2_algorithm` | RoB 2's decision rules: `Answer`, `Domain`, `Judgement`, `domain_judgement`, `overall_judgement` *(0.14.0)* | **No — read by `rob2_agent`** |
| `rob2_agent` | `Rob2Agent`, `Rob2Run`, `OutcomeRob2`, `DomainAssessment` — RoB 2, one call per domain *(0.14.0)* | **No — called by `assess_unattended`, or directly** |
| `rob2_questions`, `rob2_d5_facts`, `rob2_d5_checks` | RoB 2's questions in bmlib's words; D5 from facts *(0.14.0)* | **No — read by `rob2_agent`** |
| `evidence_ladder` | `build_ladder`, `EvidenceLadder`, `LadderSettings`, `ReportedResult`, `paper_weight` *(0.14.0)* | **No — called by `assess_unattended`, or directly** |
| `evidence_weight` | `assess_unattended` — paper to evidence weight, unattended *(0.14.0)* | **No — called directly** |
| `cochrane_models` | Nine-domain RoB + study-characteristics dataclasses, plus `collapse_risk_of_bias()` | **Yes — produced by `cochrane_assessor`, bridged onto `BiasRisk`** |
| `cochrane_formatter` | Markdown / HTML Cochrane table renderers | **No — standalone** |
| `extractors` | Rule-based, LLM-free extraction functions | **No — standalone** |
| `scoring_models` | `AssessmentDetail`, `DimensionScore` audit trail | **No — standalone** |

## Imports

```python
from bmlib.quality import (
    QualityManager,
    QualityAssessment,
    QualityFilter,
    QualityTier,
    StudyDesign,
    BiasRisk,
    DESIGN_TO_TIER,
    DESIGN_TO_SCORE,
    # Cochrane-aligned models
    CochraneAssessor,
    CochraneStudyAssessment,
    CochraneStudyCharacteristics,
    CochraneRiskOfBias,
    CochraneParticipants,
    CochraneInterventions,
    CochraneOutcomes,
    CochraneNotes,
    RiskOfBiasItem,
    RiskOfBiasJudgement,
    collapse_risk_of_bias,
    create_default_cochrane_risk_of_bias,
    create_default_risk_of_bias_item,
    # Rule-based extractors + audit-trail scoring models
    AssessmentDetail,
    DimensionScore,
    extract_study_type,
    extract_sample_size_dimension,
    # The PICO agent (0.12.0)
    PICO_PARTS,
    PicoAgent,
    PicoCitation,
    PicoContradictedQuote,  # (0.13.0, #647)
    PicoError,
    PicoErrorKind,
    PicoExtraction,
    PicoPart,
    PicoPartState,
    PicoPrepared,  # (0.13.0)
    PicoSuitability,
    verify_quotes,
    QUOTE_MIN_WORDS,  # (0.15.0, #910) shared by every quote-checking agent
    quote_is_too_short,
    # The PRISMA 2020 agent (0.15.0)
    CHECKLIST,
    KEY_ITEMS,
    PART_OVERHEAD_CHARS,
    ChecklistItem,
    ChecklistSection,
    ItemAssessment,
    PartAssessment,
    PrismaJudgement,
    PartPlan,
    PartsError,
    Prisma2020Agent,
    PrismaCondenser,
    PrismaError,
    PrismaErrorKind,
    PrismaPrepared,
    Suitability,
    part_prompt_chars,
    part_query,
    plan_parts,
    read_part_reply,
    shown_judgement,
    suitability_prompt_chars,
    # The unattended evidence weight (0.14.0)
    assess_unattended,
    evidence_weight_from_dict,
    Assessed,
    AssessedOutcome,
    EvidenceWeight,
    EvidenceWeightError,
    NoPrimaryOutcome,
    NotCovered,
    assess_outcome,  # (0.15.0) one outcome's ladder, as the pipeline builds it
    covered_start,   # (0.15.0, #896) the start level the pipeline uses
    # ... its design and outcome proposals
    DESIGN_CONDENSE_QUERY,
    DESIGN_PROMPT_VERSION,
    DESIGN_SYSTEM_PROMPT,
    DESIGN_TASK_PROMPT,
    DesignAgent,
    DesignProposal,
    LlmQueryCondenser,
    OUTCOME_CONDENSE_QUERY,
    OUTCOME_PROMPT_VERSION,
    OUTCOME_SYSTEM_PROMPT,
    OUTCOME_TASK_PROMPT,
    OutcomeAgent,
    OutcomeProposal,
    ProposalError,
    ProposalErrorKind,
    ProposedOutcome,
    QueryCondenser,
    RctLayout,
    design_prompt_chars,
    outcome_prompt_chars,
    read_design_reply,
    read_outcome_reply,
    # ... RoB 2's rules and its assessor
    DOMAINS_ALL,
    NOT_APPLICABLE,
    ROB2_ALGORITHM_VERSION,
    ROB2_DOMAIN_PROMPT,
    ROB2_SYSTEM_PROMPT,
    Answer,
    Answers,
    Domain,
    DomainAssessment,
    DomainFailed,
    DomainResult,
    Escalation,
    EscalationFailed,
    Judgement,  # RoB 2's; PRISMA's is PrismaJudgement
    MachineAnswer,
    OutcomeRob2,
    Rob2Agent,
    Rob2Digests,
    Rob2Error,
    Rob2Run,
    Rob2RunError,
    Rob2RunErrorKind,
    Rob2Step,
    Scope,
    applicable_questions,
    combine_outcome,
    domain_judgement,
    domain_prompt,
    domain_prompt_chars,
    escalation_message,
    needs_escalation_decision,
    overall_judgement,
    plan_rob2,
    questions,
    read_domain_reply,
    read_escalation_reply,
    rob2_overall,
    allowed_answers,
    risk_answer,  # (0.15.1)
    # ... and the evidence ladder
    LADDER_VERSION,
    EffectScale,
    EvidenceLadder,
    LadderReason,
    LadderSettings,
    LadderStep,
    Level,
    ReportedResult,
    build_ladder,
    paper_weight,
    start_level,
    # The appraisal file (0.15.0; its own page, appraisal_file.md)
    read_appraisal_file,
    write_appraisal_file,
    MAX_APPRAISAL_FILE_BYTES,
    AppraisalFile,
    AppraisalFileError,
    AppraisalFileRead,
    # ... and the records it holds
    AnalysisRecord,
    Appraisal,
    AppraisalOutcome,
    AppraisalVersion,
    Consent,
    ContradictedRecord,
    D5Record,
    DesignResult,
    DomainRecord,
    EscalationResult,
    EscalationState,
    ExportInfo,
    ExportKind,
    Expertise,
    FactRecord,
    LadderRecord,
    LadderStepRecord,
    Lost,
    MachineAnswerRecord,
    MachineRun,
    Mark,
    MeasurementRecord,
    OutcomeRecord,
    OutcomesResult,
    PaperRef,
    Producer,
    QuoteRecord,
    ReaderAnswer,
    ReaderDomain,
    ReaderOverall,
    Reviewer,
    RunKind,
    RunStatus,
    RunStep,
    RunVersions,
    SecondLook,
    SourcesUsed,
    StepFailure,
    StepKind,
    StepStatus,
    TextRef,
    VersionKind,
)
```

The list above is the complete `bmlib.quality.__all__` (190 names). Everything else must be imported from its submodule:

```python
from bmlib.quality.cochrane_formatter import format_complete_assessment_markdown
from bmlib.quality.cochrane_models import ROB_JUDGEMENT_LOW, VALID_ROB_JUDGEMENTS
from bmlib.quality.data_models import DESIGN_TO_RANDOMIZED, STUDY_DESIGN_MAPPING
from bmlib.quality.evidence_ladder import settings_from_wire, settings_to_wire
from bmlib.quality.extractors import find_sample_size, get_extracted_study_type
from bmlib.quality.metadata_filter import classify_from_metadata
from bmlib.quality.prisma2020_checklist import item
from bmlib.quality.prisma2020_models import read_suitability
from bmlib.quality.quality_agent import QualityAgent
from bmlib.quality.rob2_agent import d5_assessment, domain_result_from_dict
from bmlib.quality.rob2_d5_facts import d5_answers
from bmlib.quality.rob2_questions import ROB2_PROMPT_VERSION, question_text
from bmlib.quality.scoring_models import ALL_DIMENSIONS, DIMENSION_SAMPLE_SIZE
from bmlib.quality.study_classifier import StudyClassifier
```

In particular, **none** of the `cochrane_formatter` functions and **none** of the `DIMENSION_*` constants are re-exported at package level.

---

## Enums

### `StudyDesign`

Enumeration of biomedical study design types.

```python
class StudyDesign(Enum):
    SYSTEMATIC_REVIEW = "systematic_review"
    META_ANALYSIS = "meta_analysis"
    RCT = "rct"
    COHORT_PROSPECTIVE = "cohort_prospective"
    COHORT_RETROSPECTIVE = "cohort_retrospective"
    CASE_CONTROL = "case_control"
    CROSS_SECTIONAL = "cross_sectional"
    CASE_SERIES = "case_series"
    CASE_REPORT = "case_report"
    GUIDELINE = "guideline"
    EDITORIAL = "editorial"
    LETTER = "letter"
    COMMENT = "comment"
    OTHER = "other"
    UNKNOWN = "unknown"
```

---

### `QualityTier`

Evidence quality tier. Higher value = stronger evidence. Supports comparison operators (`<`, `>`, `<=`, `>=`).

```python
class QualityTier(Enum):
    UNCLASSIFIED = 0
    TIER_1_ANECDOTAL = 1       # case reports, editorials, letters
    TIER_2_OBSERVATIONAL = 2   # cross-sectional, case-control
    TIER_3_CONTROLLED = 3      # cohort studies
    TIER_4_EXPERIMENTAL = 4    # RCTs
    TIER_5_SYNTHESIS = 5       # systematic reviews, meta-analyses
```

**Example:**

```python
assert QualityTier.TIER_4_EXPERIMENTAL > QualityTier.TIER_2_OBSERVATIONAL
assert QualityTier.TIER_5_SYNTHESIS >= QualityTier.TIER_4_EXPERIMENTAL
```

---

## Mappings

### `DESIGN_TO_TIER`

Maps `StudyDesign` to `QualityTier`:

| Study Design | Quality Tier |
|-------------|-------------|
| `SYSTEMATIC_REVIEW`, `META_ANALYSIS`, `GUIDELINE` | `TIER_5_SYNTHESIS` |
| `RCT` | `TIER_4_EXPERIMENTAL` |
| `COHORT_PROSPECTIVE`, `COHORT_RETROSPECTIVE` | `TIER_3_CONTROLLED` |
| `CASE_CONTROL`, `CROSS_SECTIONAL` | `TIER_2_OBSERVATIONAL` |
| `CASE_SERIES`, `CASE_REPORT`, `EDITORIAL`, `LETTER`, `COMMENT` | `TIER_1_ANECDOTAL` |
| `OTHER`, `UNKNOWN` | `UNCLASSIFIED` |

### `DESIGN_TO_SCORE`

Maps `StudyDesign` to default numeric scores (0–10):

| Study Design | Default Score |
|-------------|--------------|
| Systematic review / Meta-analysis | 9.0 |
| Guideline | 8.5 |
| RCT | 8.0 |
| Prospective cohort | 6.0 |
| Retrospective cohort | 5.0 |
| Case-control | 4.5 |
| Cross-sectional | 4.0 |
| Case series | 3.0 |
| Case report | 2.0 |
| Editorial / Letter | 1.5 |
| Comment | 1.0 |
| Other / Unknown | 0.0 |

### `DESIGN_TO_RANDOMIZED`

Maps `StudyDesign` to randomization status (`dict[StudyDesign, bool | None]`). Not exported at package level — import from `bmlib.quality.data_models`.

| Study Design | `is_randomized` |
|-------------|-----------------|
| `RCT` | `True` |
| `COHORT_PROSPECTIVE`, `COHORT_RETROSPECTIVE`, `CASE_CONTROL`, `CROSS_SECTIONAL`, `CASE_SERIES`, `CASE_REPORT`, `EDITORIAL`, `LETTER`, `COMMENT` | `False` |
| Any other design (absent key → `.get()` returns `None`) | `None` |

`SYSTEMATIC_REVIEW`, `META_ANALYSIS`, `GUIDELINE`, `OTHER`, and `UNKNOWN` are deliberately absent: the design alone does not determine randomization (a systematic review may synthesise RCTs or observational studies).

Both `QualityAssessment.from_metadata()` and `QualityAssessment.from_classification()` populate `is_randomized` from this mapping, so `QualityFilter(require_randomization=True)` now recognises an RCT identified at Tier 1 or Tier 2 instead of rejecting it for a missing flag.

```python
from bmlib.quality import QualityAssessment, QualityFilter, StudyDesign

rct = QualityAssessment.from_metadata(StudyDesign.RCT)
assert rct.is_randomized is True
assert rct.passes_filter(QualityFilter(require_randomization=True))

review = QualityAssessment.from_metadata(StudyDesign.SYSTEMATIC_REVIEW)
assert review.is_randomized is None
```

---

## Data Models

### `BiasRisk`

Cochrane Risk-of-Bias assessment across five domains. For the nine-domain variant with per-domain judgement and rationale, see [`CochraneRiskOfBias`](#cochraneriskofbias) below — a strict superset of this model.

```python
@dataclass
class BiasRisk:
    selection: str = "unclear"     # "low", "unclear", or "high"
    performance: str = "unclear"
    detection: str = "unclear"
    attrition: str = "unclear"
    reporting: str = "unclear"
```

| Method | Description |
|--------|-------------|
| `to_dict() -> dict[str, str]` | Serialise to dictionary. |
| `from_dict(data: dict) -> BiasRisk` | Deserialise from dictionary. Invalid values default to `"unclear"`. |

---

### `QualityAssessment`

Result from any tier of the quality pipeline.

```python
@dataclass
class QualityAssessment:
    assessment_tier: int = 0             # 0=unclassified, 1=metadata, 2=classifier, 3=deep
    extraction_method: str = "none"
    study_design: StudyDesign = StudyDesign.UNKNOWN
    quality_tier: QualityTier = QualityTier.UNCLASSIFIED
    quality_score: float = 0.0           # 0–10
    evidence_level: str | None = None    # Oxford CEBM level (1a, 1b, 2a, ..., 5)
    is_randomized: bool | None = None
    is_controlled: bool | None = None
    is_blinded: str | None = None        # none / single / double / triple
    is_prospective: bool | None = None
    is_multicenter: bool | None = None
    sample_size: int | None = None
    confidence: float = 0.0              # 0–1
    bias_risk: BiasRisk | None = None
    strengths: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    extraction_details: list[str] = field(default_factory=list)
    transparency_result: Any = None
    original_quality_tier: QualityTier | None = None
    transparency_adjusted: bool = False
    cochrane_assessment: Any = None      # CochraneStudyAssessment, set by Tier 4
```

`cochrane_assessment` is typed `Any` rather than `CochraneStudyAssessment | None` for the same reason `transparency_result` is: naming the type here would make `data_models` import `cochrane_models`, which imports `data_models` back for `BiasRisk`. Declared last, so positional construction stays stable.

#### Factory Methods

| Method | Description |
|--------|-------------|
| `QualityAssessment.unclassified()` | Create an empty/unclassified assessment (all defaults). |
| `QualityAssessment.from_metadata(design, confidence=0.9)` | Create a Tier 1 assessment from PubMed metadata. Sets `extraction_method="pubmed_metadata"` and derives `quality_tier`, `quality_score`, and `is_randomized` from the design mappings. |
| `QualityAssessment.from_classification(study_design, confidence=0.7, sample_size=None, is_blinded=None)` | Create a Tier 2 assessment from LLM classification. Sets `extraction_method="llm_classifier"` and derives the same three fields. |

#### Instance Methods

| Method | Description |
|--------|-------------|
| `passes_filter(qfilter: QualityFilter) -> bool` | Check if this assessment passes the given filter criteria. |
| `to_dict() -> dict[str, Any]` | Serialise to a JSON-safe dictionary. |
| `from_dict(data: dict) -> QualityAssessment` | Deserialise from a dictionary. |

`to_dict()` is **lossy**: it omits `extraction_details`, `transparency_result`, and `original_quality_tier`, and includes `"bias_risk"` and `"cochrane_assessment"` only when each is set (via their own `to_dict()`). A `from_dict(to_dict(x))` round-trip therefore drops those three always-omitted fields, but does carry a set `cochrane_assessment` through — `from_dict()` rebuilds it with `CochraneStudyAssessment.from_dict()`, and a dict without the key loads it back as `None`. *(0.11.0)* A `cochrane_assessment` that is **not** a complete assessment — a partial dict a caller assigned, which `to_dict()` writes through verbatim, or any non-dict value — is loaded back **as the value it was**, so the round trip is exact. It is not filled in with nine "Unclear risk" domains, which would be a fabricated assessment, and it no longer raises and costs every Tier 1-3 field beside it (#310). Read the field as `Any`: it holds a `CochraneStudyAssessment` only when one was complete. A `bias_risk` that is `null` or not an object loads as `None`; it used to raise `AttributeError`.

`passes_filter()` skips the `min_sample_size` check when `sample_size` is `None` — an assessment with an unknown sample size passes a size filter rather than failing it.

---

### `QualityFilter`

User-configurable filter thresholds for controlling which tiers are enabled and what passes.

```python
@dataclass
class QualityFilter:
    min_tier: QualityTier | None = None
    require_randomization: bool = False
    require_blinding: bool = False
    min_sample_size: int | None = None
    use_metadata_only: bool = False
    use_llm_classification: bool = True
    use_detailed_assessment: bool = False
    use_cochrane_assessment: bool = False
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `min_tier` | `QualityTier \| None` | `None` | Minimum quality tier to pass. |
| `require_randomization` | `bool` | `False` | Require `is_randomized=True` to pass. |
| `require_blinding` | `bool` | `False` | Require blinding (not `None` or `"none"`) to pass. |
| `min_sample_size` | `int \| None` | `None` | Minimum sample size to pass. |
| `use_metadata_only` | `bool` | `False` | Stop at Tier 1 (metadata only). |
| `use_llm_classification` | `bool` | `True` | Enable Tier 2 (LLM classifier). |
| `use_detailed_assessment` | `bool` | `False` | Enable Tier 3 (deep assessment). |
| `use_cochrane_assessment` | `bool` | `False` | Enable Tier 4 (Cochrane assessment). Supersedes Tier 3 when both are set, and runs Tier 2 first when Tier 1 was inconclusive, for the `study_design` it does not produce itself — see [Cochrane assessment](#cochrane-assessment). |

**Example:**

```python
# Only show RCTs and higher
strict_filter = QualityFilter(
    min_tier=QualityTier.TIER_4_EXPERIMENTAL,
    require_randomization=True,
    require_blinding=True,
    min_sample_size=50,
    use_llm_classification=True,
    use_detailed_assessment=True,
)

if assessment.passes_filter(strict_filter):
    print("High-quality evidence")
```

---

## QualityManager

Orchestrates the tiered assessment pipeline.

### Constructor

```python
class QualityManager:
    def __init__(
        self,
        llm: LLMClient,
        classifier_model: str,
        assessor_model: str,
        template_engine: TemplateEngine | None = None,
    ) -> None
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `llm` | `LLMClient` | *(required)* | LLM client for Tier 2, Tier 3 and Tier 4 assessments. |
| `classifier_model` | `str` | *(required)* | Model string for Tier 2 classification (cheap/fast, e.g. `"anthropic:claude-3-haiku-20240307"`). |
| `assessor_model` | `str` | *(required)* | Model string for Tier 3 deep assessment *and* Tier 4 Cochrane assessment (capable, e.g. `"anthropic:claude-sonnet-5-5"`). One model parameter serves both — a second buys nothing until someone needs the two to differ. |
| `template_engine` | `TemplateEngine \| None` | `None` | Optional template engine for custom prompts. |

---

### `QualityManager.assess`

```python
def assess(
    self,
    title: str | None,
    abstract: str | None,
    *,
    publication_types: Sequence[str] = (),
    filter_settings: QualityFilter | None = None,
    full_text: str | None = None,
) -> QualityAssessment
```

Run the tiered assessment pipeline for a single paper.

**Assessment flow:**

1. **Tier 1 (metadata)** always runs first, via `classify_from_metadata(publication_types)`. Free and instant.
2. If `use_metadata_only` is `True`, the Tier 1 result is returned immediately — no LLM call.
3. The Tier 1 result is *confident* when its `confidence >= 0.9` (`METADATA_ACCEPTANCE_THRESHOLD`) **and** its `quality_tier` is not `UNCLASSIFIED`. A confident result is returned as-is unless `use_detailed_assessment` or `use_cochrane_assessment` is `True`.
4. **Tier 4 (Cochrane assessment):** if `use_cochrane_assessment` is `True`, `CochraneAssessor.assess()` runs against `full_text` (falling back to `abstract` when `full_text` is absent). **On success** it *enriches* a classification rather than replacing it — see [Cochrane assessment](#cochrane-assessment) for what that means — and **Tier 3 is skipped entirely**, since Tier 4 is deeper than Tier 3 exactly as Tier 3 is deeper than Tier 2. **Tier 2 is skipped only when Tier 1 was confident.** A Cochrane assessment produces no `study_design`, so the result it enriches has to carry one: when Tier 1 was inconclusive and `use_llm_classification` is `True` (the default), `StudyClassifier.classify()` runs and *its* result is what the Cochrane data is merged into. That case is not an edge — a bioRxiv or medRxiv record has no PubMed publication types at all, so Tier 1 is inconclusive for exactly the papers whose full text makes a Cochrane pass worth paying for. With `use_llm_classification=False` the caller has declined the cheap tier, and the (unclassified) Tier 1 result is enriched as-is. **On failure** (`CochraneAssessor.assess()` returns `None`, e.g. a transport error) there is no result to supersede anything with, so execution falls through to steps 5-8 exactly as if `use_cochrane_assessment` had not been set — a failed Cochrane pass must not cancel the Tier 3 assessment a caller separately asked for.
5. **Tier 3 (deep assessment):** otherwise, if `use_detailed_assessment` is `True`, `QualityAgent.assess()` runs and its result is returned **if it names a study design** — any label that maps to one, `other` included. Such a result supersedes the classifier, so Tier 2 is not run first and then discarded. A result whose `study_design` is `UNKNOWN` is no answer: `null` or `"unclear"` (which the prompt's rule 3 permits where the text is unclear), `"unknown"` or any other label outside the design list (logged at DEBUG by `as_design`, naming it), or the `unclassified()` sentinel a failed call returns. The pipeline goes on to step 6 as if Tier 3 had not been asked, so Tier 2 *does* run after it when Tier 1 was inconclusive; a discarded reply is logged at INFO naming the paper, the sentinel at DEBUG, its failure having been reported at WARNING where it happened *(0.12.0, #489)*. The discarded result's `is_randomized`, `is_blinded` and `sample_size` go with it, so a `require_*` filter reads the result that replaced it. Before, it replaced the Tier 1 result, so a PubMed-tagged RCT came back `UNCLASSIFIED` and was filtered out by any `min_tier`.
6. **A confident Tier 1 stands** when a deeper tier was asked for and gave no answer — a failed Tier 4, or a Tier 3 naming no design — exactly as it would have had that tier not been asked *(0.12.0, #489)*. Before, a failed Tier 4 with the default `use_llm_classification=True` handed a conclusive Tier 1 to the classifier.
7. **Tier 2 (classifier):** otherwise, if `use_llm_classification` is `True` (the default), `StudyClassifier.classify()` runs and its result is returned.
8. Otherwise the Tier 1 result is returned as a fallback — including when Tier 4 was requested but failed and neither Tier 3 nor Tier 2 is enabled.

A *successful* Tier 4 pass never runs alongside Tier 3 in the same call, and runs alongside Tier 2 only to obtain the `study_design` it cannot produce itself. Tier 2, and a Tier 3 result that names a design, *replace* the Tier 1 result outright; a successful Tier 4 *merges* into whichever classification it has (see below) — the one tier that does not discard the classification it followed. A **failed** Tier 4 pass produced nothing to merge, so it is not a fourth tier that ran and lost: the pipeline falls through, and Tier 3 may still run, a conclusive Tier 1 stand or Tier 2 run in that same call, exactly as they would have without `use_cochrane_assessment` set.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `title` | `str \| None` | *(required)* | Paper title. May be `None`. |
| `abstract` | `str \| None` | *(required)* | Paper abstract. May be `None` — sources omit it often enough that the LLM tiers work around the gap rather than raising. |
| `publication_types` | `Sequence[str]` | `()` | PubMed publication type strings (e.g. `["Randomized Controlled Trial"]`). |
| `filter_settings` | `QualityFilter \| None` | `None` | Controls which tiers are enabled. Defaults to `QualityFilter()`. |
| `full_text` | `str \| None` | `None` | The paper's full text, for the Cochrane pass (Tier 4 only). Falls back to `abstract` when absent — a weak risk-of-bias assessment beats none. |

**Returns:** `QualityAssessment`

**Example:**

```python
from bmlib.llm import LLMClient
from bmlib.quality import QualityManager, QualityFilter

llm = LLMClient()
manager = QualityManager(
    llm=llm,
    classifier_model="anthropic:claude-3-haiku-20240307",
    assessor_model="anthropic:claude-sonnet-5-5",
)

# Tier 1 only (instant, free)
result = manager.assess(
    title="...",
    abstract="...",
    publication_types=["Randomized Controlled Trial"],
    filter_settings=QualityFilter(use_metadata_only=True),
)

# Tier 1 + Tier 2 (default)
result = manager.assess(
    title="...",
    abstract="...",
)

# Tier 3 deep assessment (supersedes Tier 2 when it names a design — see step 5)
result = manager.assess(
    title="...",
    abstract="...",
    filter_settings=QualityFilter(use_detailed_assessment=True),
)

# Tier 4 Cochrane assessment (supersedes Tier 3 — see "Cochrane assessment" below)
result = manager.assess(
    title="...",
    abstract="...",
    full_text="...",
    filter_settings=QualityFilter(use_cochrane_assessment=True),
)
```

---

### `QualityManager.assess_batch`

```python
def assess_batch(
    self,
    papers: list[dict],
    *,
    filter_settings: QualityFilter | None = None,
    progress_callback: Callable[[int, int, QualityAssessment], None] | None = None,
) -> list[QualityAssessment]
```

Assess a batch of papers. Each dict in `papers` should have `"title"` and `"abstract"` keys, and optionally `"publication_types"` and `"full_text"` (read for the Tier 4 Cochrane pass).

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `papers` | `list[dict]` | *(required)* | List of paper dicts. |
| `filter_settings` | `QualityFilter \| None` | `None` | Controls which tiers are enabled. |
| `progress_callback` | `Callable \| None` | `None` | Called with `(current_index, total, assessment)` after each paper. |

**Returns:** `list[QualityAssessment]` in the same order as input.

**Example:**

```python
papers = [
    {"title": "Paper A", "abstract": "...", "publication_types": ["Meta-Analysis"]},
    {"title": "Paper B", "abstract": "..."},
    {"title": "Paper C", "abstract": "...", "publication_types": ["Case Reports"]},
]

results = manager.assess_batch(
    papers,
    filter_settings=QualityFilter(use_llm_classification=True),
    progress_callback=lambda i, total, a: print(f"  [{i}/{total}] {a.study_design.value}"),
)
```

---

## Tier 1: Metadata Classification

The function `classify_from_metadata` is used internally by `QualityManager` but is also available for direct use:

```python
from bmlib.quality.metadata_filter import classify_from_metadata

result = classify_from_metadata(["Randomized Controlled Trial", "Multicenter Study"])
print(result.study_design)  # StudyDesign.RCT
print(result.quality_tier)  # QualityTier.TIER_4_EXPERIMENTAL
print(result.confidence)    # 0.9
```

Matching is case-insensitive and normalises hyphens and underscores, so `"systematic review"`, `"Systematic Review"`, and `"systematic-review"` all match.

**Confidence:** a type found in the priority list scores `METADATA_HIGH_CONFIDENCE` (0.9). A known type *not* in the priority list scores `0.9 * 0.8 = 0.72` — below the manager's acceptance threshold, so such a record falls through to LLM classification. No match at all returns `QualityAssessment.unclassified()`.

### Supported PubMed Publication Types

The following PubMed publication types are mapped to study designs (resolved in priority order):

| PubMed Publication Type | Study Design |
|------------------------|--------------|
| Systematic Review | `SYSTEMATIC_REVIEW` |
| Meta-Analysis | `META_ANALYSIS` |
| Randomized Controlled Trial, Controlled Clinical Trial, Clinical Trial, Clinical Trial (Phase I–IV), Pragmatic Clinical Trial, Equivalence Trial | `RCT` |
| Cohort Study, Longitudinal Study, Prospective Study | `COHORT_PROSPECTIVE` |
| Retrospective Study | `COHORT_RETROSPECTIVE` |
| Case-Control Study | `CASE_CONTROL` |
| Cross-Sectional Study, Twin Study, Validation Study | `CROSS_SECTIONAL` |
| Case Reports | `CASE_REPORT` |
| Practice Guideline, Guideline, Consensus Development Conference | `GUIDELINE` |
| Editorial | `EDITORIAL` |
| Letter | `LETTER` |
| Comment | `COMMENT` |
| Review, Published Erratum, Retracted Publication | `OTHER` |

Cohort designs precede case-control in the priority list, so a paper tagged with both resolves to the stronger (cohort) design.

**Deliberately unmapped:** `"Multicenter Study"`, `"Comparative Study"`, and `"Observational Study"`. The first two are organisational or generic attributes rather than designs. `"Observational Study"` is PubMed's catch-all for non-experimental studies whose specific subtype was not indexed, so mapping it to prospective cohort asserted a tier and a prospectivity the evidence did not support, at high confidence. Records carrying only such tags fall through to LLM classification.

---

## Tier 2: Study Classifier

```python
class StudyClassifier(BaseAgent):
    def __init__(self, *args, temperature: float = 0.1, max_tokens: int = 1024, **kwargs)
    def classify(self, title: str | None, abstract: str | None) -> QualityAssessment
```

The `StudyClassifier` (subclass of `BaseAgent`) uses a cheap/fast LLM to classify study design from title + abstract. The abstract is truncated to `MAX_ABSTRACT_CHARS` (3000). Any exception — including JSON-repair failure after retries — is logged and yields `QualityAssessment.unclassified()` rather than propagating.

Either argument may be `None` — sources omit abstracts often enough, and a nullable database column delivers the gap that way. A missing abstract is worked around rather than raised, so one gappy record cannot abort a caller's batch. When *both* are missing there is nothing to classify, so no LLM call is made and `QualityAssessment.unclassified()` is returned: an empty prompt does not produce an empty answer, and a fabricated classification is indistinguishable downstream from a real one.

The classifier's budget is far above the ~50 tokens its JSON needs because small local models preface it with commentary despite being asked for JSON alone; a tight ceiling truncates the preamble and loses the JSON with it, leaving every paper `UNCLASSIFIED`.

It returns structured JSON with:

- `study_design`: One of the `StudyDesign` enum values
- `confidence`: 0.0–1.0
- `sample_size`: Integer or null
- `blinding`: `"none"`, `"single"`, `"double"`, `"triple"`, or null

The classifier focuses on the paper's own methodology (e.g. "we conducted", "this study") and ignores referenced studies (e.g. "a previous meta-analysis found").

*(0.11.0)* **Every value is read as its type or not at all** — the rule both LLM tiers and the Cochrane assessor share (#295, #320). Absent, `null` and wrong-typed all mean *unstated*: a `null` or non-string `study_design` is `UNKNOWN` (as is a label outside the design list, which *(0.12.0)* is logged at DEBUG naming it, #489), a `confidence` that is `null`, a boolean, non-finite or *(0.12.0)* an integer past the double range (which used to raise `OverflowError` out of the reader) takes the default `0.5` (`float(True)` is `1.0`, the most confident answer there is), and a boolean `sample_size` is `None` rather than `int(True)`'s `1`. A refused value that was present is logged at DEBUG, naming the field.

---

## Tier 3: Deep Assessment

```python
class QualityAgent(BaseAgent):
    def assess(self, title: str | None, abstract: str | None) -> QualityAssessment
```

The `QualityAgent` (subclass of `BaseAgent`) uses a capable LLM for comprehensive assessment including:

- Study design classification
- Quality score (1–10)
- Oxford CEBM evidence level
- Design characteristics (randomized, controlled, blinded, prospective, multicenter)
- Sample size
- Cochrane Risk-of-Bias across 5 domains — a populated [`BiasRisk`](#biasrisk), **not** a [`CochraneRiskOfBias`](#cochraneriskofbias)
- Methodological strengths and limitations
- Confidence score

The abstract is truncated to `MAX_ABSTRACT_CHARS` (4000). The result carries `assessment_tier=3` and `extraction_method="llm_deep_assessment"`. As with Tier 2, any exception yields `QualityAssessment.unclassified()`, either argument may be `None`, and both missing short-circuits to `unclassified()` without an LLM call.

*(0.11.0)* Values are narrowed as Tier 2's are, and **a `null` no longer raises** (#295). The prompt tells the model to answer `null` for what the text does not report, and a `null` `design_characteristics`, `bias_risk`, `study_design`, `quality_score` or `confidence` used to raise inside the parse — after `chat_json` had returned, so no retry ran and the paper came back `unclassified()`, which `QualityManager` then let **replace** a conclusive Tier 1 result (*(0.12.0)* it no longer does: a Tier 3 result naming no design is discarded, #489 — see [`QualityManager.assess`](#qualitymanagerassess), step 5). Now a `null` section is empty, a design flag (`is_randomized` and its siblings) is a JSON boolean or `None` — never a string, which *passed* `require_randomization` (its test is `not is_randomized`, so `"no"` and `"unclear"` both admitted a paper as randomised) — `evidence_level` is a string or `None`, and `strengths`/`limitations` keep only their string members.

This tier is the most expensive and should be used selectively.

Both agents override `BaseAgent`'s generic `temperature=0.3, max_tokens=4096` with their own defaults — `0.1 / 1024` for the classifier, `0.2 / 4096` for the assessor (*(unreleased, #995)* 1024 before, which cut a thinking model short). The defaults live on the agents rather than at the call site or in `QualityManager`, so they hold however an agent is constructed; a caller can still override either through the constructor.

---

## Cochrane-Aligned Models

`bmlib.quality.cochrane_models` provides dataclasses matching the Cochrane Handbook's *Characteristics of included studies* and *Risk of bias* tables. These are the **classic RoB 1 / Cochrane Handbook domains** — selection, performance, detection, attrition, and reporting bias. They are **not** RoB 2 signalling questions, **not** ROBINS-I, and **not** GRADE.

> **No longer standalone.** [`CochraneAssessor`](#cochrane-assessment) (Tier 4) produces these types from a title and text, and [`collapse_risk_of_bias()`](#collapse_risk_of_bias) converts a `CochraneRiskOfBias` to a [`BiasRisk`](#biasrisk) — the conversion this note used to say did not exist. You can still build the models yourself from your own extraction step (nothing requires going through the assessor) and render them with the [formatters](#cochrane-formatters), which remain a separate, standalone toolkit.

### Judgement Constants

```python
ROB_JUDGEMENT_LOW = "Low risk"
ROB_JUDGEMENT_HIGH = "High risk"
ROB_JUDGEMENT_UNCLEAR = "Unclear risk"

VALID_ROB_JUDGEMENTS = {ROB_JUDGEMENT_LOW, ROB_JUDGEMENT_HIGH, ROB_JUDGEMENT_UNCLEAR}
```

Note the capitalisation and the `" risk"` suffix: these are **not** the same vocabulary as `BiasRisk`, which uses bare lowercase `"low"` / `"unclear"` / `"high"`.

### `RiskOfBiasJudgement`

```python
class RiskOfBiasJudgement(Enum):
    LOW = "Low risk"
    HIGH = "High risk"
    UNCLEAR = "Unclear risk"

    @classmethod
    def from_string(cls, value: str) -> RiskOfBiasJudgement
```

`from_string()` is tolerant of case and common variants (`"low"`, `"low risk"`, `"low_risk"`; `"unclear"`, `"unknown"`, …). An unrecognised value logs a warning and falls back to `UNCLEAR`.

**This enum is not used by any other model in the module** — `RiskOfBiasItem.judgement` is a plain `str`. Treat `RiskOfBiasJudgement` as a normalisation helper for untrusted input, then store `.value`:

```python
from bmlib.quality import RiskOfBiasJudgement

judgement = RiskOfBiasJudgement.from_string("LOW RISK").value  # "Low risk"
```

### `RiskOfBiasItem`

A single risk-of-bias domain assessment.

```python
@dataclass
class RiskOfBiasItem:
    domain: str                     # e.g. "Random sequence generation"
    bias_type: str                  # e.g. "selection bias"
    judgement: str                  # one of VALID_ROB_JUDGEMENTS
    support_for_judgement: str      # text explaining the basis
    outcome_type: str | None = None # for detection bias: "subjective" | "objective"
```

`__post_init__` **warns** on a judgement outside `VALID_ROB_JUDGEMENTS` — it does not raise, and the invalid value is kept.

| Method | Description |
|--------|-------------|
| `to_dict() -> dict[str, Any]` | Serialise. `outcome_type` is omitted when falsy. |
| `from_dict(data: dict) -> RiskOfBiasItem` | Deserialise. `domain`, `bias_type`, `judgement`, and `support_for_judgement` are required strings; one absent or of another type raises `ValueError` naming it *(0.11.0; was a bare `KeyError`)*. |

### `CochraneRiskOfBias`

Nine required `RiskOfBiasItem` fields, in declaration order:

| Field | Bias type | Notes |
|-------|-----------|-------|
| `random_sequence_generation` | selection bias | |
| `allocation_concealment` | selection bias | |
| `baseline_outcome_measurements` | selection bias | |
| `baseline_characteristics` | selection bias | |
| `blinding_participants_personnel` | performance bias | |
| `blinding_outcome_assessment_subjective` | detection bias | `outcome_type="subjective"` |
| `blinding_outcome_assessment_objective` | detection bias | `outcome_type="objective"` |
| `incomplete_outcome_data` | attrition bias | |
| `selective_reporting` | reporting bias | |

Four selection-bias domains, one performance, two detection (split by outcome type), one attrition, one reporting.

| Method | Description |
|--------|-------------|
| `to_dict() -> dict[str, Any]` | Serialise all nine domains. |
| `to_list() -> list[RiskOfBiasItem]` | The nine domains in canonical Cochrane table order. |
| `from_dict(data: dict) -> CochraneRiskOfBias` | Deserialise. All nine keys are required objects; a missing one raises `ValueError` naming the domain *(0.11.0)*. |
| `get_summary_counts() -> dict[str, int]` | Domain counts keyed by the three judgement constants. |

### Study Characteristics Sections

```python
@dataclass
class CochraneParticipants:
    setting: str
    population: str
    inclusion_criteria: list[str] | None = None
    exclusion_criteria: list[str] | None = None
    total_participants: int | None = None
    group_sizes: dict[str, int] | None = None
    baseline_characteristics_reported: bool = False

@dataclass
class CochraneInterventions:
    description: str
    intervention_groups: list[str] | None = None
    control_description: str | None = None
    duration: str | None = None
    setting: str | None = None

@dataclass
class CochraneOutcomes:
    description: str
    primary_outcomes: list[str] | None = None
    secondary_outcomes: list[str] | None = None
    outcome_timepoints: list[str] | None = None
    outcome_assessment_methods: list[str] | None = None

@dataclass
class CochraneNotes:
    follow_up_periods: list[str] | None = None
    funding_source: str | None = None
    conflicts_of_interest: str | None = None
    ethical_approval: str | None = None
    trial_registration: str | None = None
    publication_status: str | None = None
    additional_notes: list[str] | None = None
```

All four have `to_dict()` and `from_dict()`. `from_dict()` defaults missing required text to `"Not reported"` (`setting` and `population` on `CochraneParticipants`; `description` on `CochraneInterventions` and `CochraneOutcomes`). *(0.11.0)* **Missing means absent, `null` or the wrong type alike** (#317), while a stored empty string still reads back as `""`: every field is read as its annotated type or not at all, so `"setting": null` — which the Cochrane prompt tells the model to send for anything unreported — reads `"Not reported"` rather than rendering `Setting: None`; a list keeps only its string members; a count refuses a boolean; `group_sizes` keeps only the entries whose values read as counts; and `baseline_characteristics_reported` is `False` unless it is a JSON `true`.

| Method | Description |
|--------|-------------|
| `CochraneParticipants.format_for_table() -> str` | Renders `Setting: …`, a blank line, the population, and an `N=…` line (with per-group breakdown when `group_sizes` is set). |
| `CochraneNotes.format_for_table() -> str` | Renders the populated fields as blank-line-separated blocks, or `"No additional notes"` when all are empty. |

### `CochraneStudyCharacteristics`

```python
@dataclass
class CochraneStudyCharacteristics:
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
```

`__post_init__` stamps `datetime.now(UTC)` when `created_at` is `None`. `to_dict()` writes `created_at` as an ISO 8601 string; `from_dict()` parses it back with `datetime.fromisoformat()`.

*(0.11.0)* `from_dict()` requires no key (#310): a missing or unreadable `methods` reads `"Not reported"`, and a missing section reads as that section's own defaults. The identity fields are the caller's and are read verbatim, `study_id` included, which defaults to `"Not reported"` only when absent or `null`. The exception is `created_at`: one that is not an ISO 8601 string reads as absent, so `__post_init__` stamps the current time, rather than raising.

### `CochraneStudyAssessment`

```python
@dataclass
class CochraneStudyAssessment:
    study_characteristics: CochraneStudyCharacteristics
    risk_of_bias: CochraneRiskOfBias
    overall_quality_score: float | None = None   # 0–10
    overall_confidence: float | None = None      # 0–1
    evidence_level: str | None = None            # e.g. "Level 2 (moderate-high)"
    assessment_notes: list[str] | None = None
    assessment_version: str = "2.0.0"
    condensed_from_chars: int | None = None      # original length, if condensed before assessment
    condensation_status: str | None = None       # ProcessingStatus value, if condensed before assessment
```

| Member | Description |
|--------|-------------|
| `to_dict() -> dict[str, Any]` | Serialise the whole assessment. |
| `from_dict(data: dict) -> CochraneStudyAssessment` | Deserialise; `assessment_version` defaults to `"2.0.0"`. *(0.11.0)* Raises `ValueError` naming what is missing when `study_characteristics` or `risk_of_bias` is absent or not an object, or the risk of bias is incomplete — the one exception an incomplete dict raises. The optional fields are narrowed: a non-string `evidence_level` is `None` (#318), `assessment_notes` keeps only its strings (#319), and a boolean or non-finite score or confidence is `None`. |
| `study_id` *(property)* | Delegates to `study_characteristics.study_id`. |
| `document_id` *(property)* | Delegates to `study_characteristics.document_id`. |

`condensed_from_chars` is set by [`CochraneAssessor`](#cochrane-assessment) to the original character count when the text was reduced to an evidence digest before assessment, and left `None` when the paper went to the model whole — see [Cochrane assessment](#cochrane-assessment). `condensation_status` carries the `ProcessingStatus` value (`"completed"`, `"partial"`, `"truncated"`) the condensation pass finished with, alongside `condensed_from_chars`, and is likewise `None` when the text was not condensed — the machine-readable counterpart of the human-readable note `assess()` also appends to `assessment_notes` when condensation degraded. Both are declared last, so positional construction stays stable across versions.

### Factory Functions

| Function | Description |
|----------|-------------|
| `create_default_risk_of_bias_item(domain, bias_type, outcome_type=None) -> RiskOfBiasItem` | An `"Unclear risk"` item with `support_for_judgement="Not reported or insufficient information to assess"`. |
| `create_default_cochrane_risk_of_bias() -> CochraneRiskOfBias` | All nine domains `"Unclear risk"`, with the canonical domain names and bias types. |

Start from `create_default_cochrane_risk_of_bias()` and overwrite the domains you can actually judge — this guarantees the nine required fields are present and correctly labelled.

---

## Cochrane assessment

`bmlib.quality.cochrane_assessor` is the producer `cochrane_models.py` was missing: `CochraneAssessor`, a `BaseAgent` subclass that turns a title and text into a `CochraneStudyAssessment` — the Handbook's five-section study-characteristics table plus a judgement and supporting text for each of the nine Risk of Bias domains. It is Tier 4 of the pipeline, reachable through `QualityManager` behind `QualityFilter(use_cochrane_assessment=True)`.

### `CochraneAssessor`

```python
class CochraneAssessor(BaseAgent):
    def __init__(
        self,
        llm: LLMClient,
        model: str,
        template_engine: TemplateEngine | None = None,
        temperature: float = 0.1,
        max_tokens: int = 16384,
        condense_config: ProcessingConfig | None = None,
        condense_progress: ProgressCallback | None = None,  # (0.13.0, #609)
    ) -> None
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `llm` | `LLMClient` | *(required)* | The LLM client to use. |
| `model` | `str` | *(required)* | Full model string (`"provider:model_name"`). A capable model — the reply carries a nine-domain judgement plus a five-section extraction in one pass. |
| `template_engine` | `TemplateEngine \| None` | `None` | For parity with the other quality agents. This agent's prompts are module constants, not templates. |
| `temperature` | `float` | `0.1` | Low by default, for consistency between runs. |
| `max_tokens` | `int` | `16384` | Output ceiling. Larger than Tier 3's, since the reply carries nine judgements with their supporting text plus the whole characteristics table. A reasoning model's thinking counts against it, so *(unreleased, #995)* it is no longer `4096`. Pass less for a model that allows less. |
| `condense_config` | `ProcessingConfig \| None` | `None` | Governs the map-reduce pass that runs when *text* is larger than one context. See "Condensing oversized text" below. |
| `condense_progress` | `ProgressCallback \| None` | `None` | *(0.13.0, #609)* Handed every `ProgressInfo` that map-reduce reports (`starting`, `batching`, `extracting` per batch, `recursing`, `complete`), so a caller can show how far a long text got. One that raises is logged and the run goes on. |

### `CochraneAssessor.assess`

```python
def assess(
    self,
    title: str | None,
    text: str | None,
    *,
    study_id: str | None = None,
    pmid: str | None = None,
    doi: str | None = None,
    document_id: int | None = None,
    min_confidence: float = 0.0,
) -> CochraneStudyAssessment | None
```

Assess one study against the Cochrane template. Either `title` or `text` may be `None`; with **both** missing there is nothing to assess and no model call is made — left to itself, the model returns a fully-formed nine-domain judgement for a paper it was told nothing about.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `title` | `str \| None` | *(required)* | The paper's title. |
| `text` | `str \| None` | *(required)* | The text to assess — full text or abstract. Full text gives a real risk-of-bias assessment; an abstract gives a weak one. |
| `study_id` | `str \| None` | `None` | Cochrane's "Author Year" study label. Unset, it falls back to `"Study {document_id}"` and then to the title — no surname is guessed from an author list. |
| `pmid` | `str \| None` | `None` | PubMed id, recorded on the characteristics table. |
| `doi` | `str \| None` | `None` | DOI, recorded on the characteristics table. |
| `document_id` | `int \| None` | `None` | The caller's own row id. |
| `min_confidence` | `float` | `0.0` | Reject an assessment whose `overall_confidence` falls below this. Zero rejects nothing. Only a *reported* confidence below the bar is rejected — an assessment whose confidence could not be parsed (`overall_confidence is None`) is kept regardless of `min_confidence`; an unknown confidence is not treated as a low one. *(0.11.0)* A boolean or non-finite confidence counts as unparseable: `true` used to read as `1.0` and pass every bar, and `NaN` as a measured `0.0`. |

**Returns:** the assessment, or `None` if it could not be made. `None` rather than an all-"Unclear risk" stand-in: that would be indistinguishable from a real assessment in which the model genuinely judged every domain unclear, and anything persisting results would store the fabrication permanently. `assess()` returns `None` when: both `title` and `text` are empty; condensing oversized text fails, produces an empty digest, or produces a digest that still exceeds `condense_config.max_context_chars` after condensing (checked by measuring the digest itself, not by trusting `ProcessingStatus` — see "Condensing oversized text" below); the model call itself fails (a transport error, or a reply that still will not parse as JSON after `chat_json()`'s own retries); the model's reply parses but carries no `risk_of_bias` section, after both of `assess()`'s own attempts; or a reported `overall_confidence` falls below `min_confidence`.

**Example:**

```python
from bmlib.llm import get_llm_client
from bmlib.quality import CochraneAssessor, collapse_risk_of_bias

assessor = CochraneAssessor(
    llm=get_llm_client(),
    model="anthropic:claude-sonnet-5-5",
)

assessment = assessor.assess(
    title="Hospital at home for chronic heart failure",
    text=full_text,                 # or the abstract, if that is all there is
    study_id="Andrei 2011",
    pmid="21234567",
    doi="10.1000/example",
)

if assessment is None:
    ...                             # nothing was assessed; see the log
else:
    print(assessment.risk_of_bias.get_summary_counts())
    print(collapse_risk_of_bias(assessment.risk_of_bias))
    if assessment.condensed_from_chars:
        print(f"judged from a digest of {assessment.condensed_from_chars} chars")
```

`CochraneAssessor` also has `assess_batch(studies, *, min_confidence=0.0, progress_callback=None) -> list[CochraneStudyAssessment]` — a convenience loop over `assess()` that takes a dict per study (keyed by `assess()`'s own parameter names) and returns only the studies that succeeded — and `get_stats() -> dict[str, Any]`, which reports `total_assessments`, `successful_assessments`, `failed_assessments`, `parse_failures` and a derived `success_rate`; `successful_assessments + failed_assessments == total_assessments` always holds, so a batch that failed outright reports `success_rate=0.0` rather than the `1.0` an increment-on-success-only counter would give.

### Condensing oversized text

Text longer than `condense_config.max_context_chars` is reduced to an evidence digest by `bmlib.context_processor.LLMChunkProcessor` before assessment, so the nine-domain judgement is always made **once**, over content that fits — no per-chunk judgements are made and none have to be merged. Truncating instead was rejected: allocation concealment and blinding live in Methods and attrition in Results, so a head-of-string cut drops exactly the evidence the domains rest on.

Left unset, `condense_config` defaults to `ProcessingConfig(max_context_chars=DEFAULT_CONDENSE_THRESHOLD_CHARS)`, where `DEFAULT_CONDENSE_THRESHOLD_CHARS` is **48,000 characters** — roughly 12k tokens, chosen so a whole research paper usually passes through uncondensed while still leaving room in a 32k-token window for the ~4k-character prompt and a 4096-token answer. `ProcessingConfig`'s own default (4,000 characters — see `bmlib.context_processor`) would condense almost every full text and most long abstracts, which is why the assessor overrides it rather than taking the harness default.

When condensation ran, `CochraneStudyAssessment.condensed_from_chars` is set to the original character count; it is `None` when the paper went to the model whole. A judgement made over an LLM-condensed digest is weaker evidence than one made over the paper, so the result says so rather than leaving the caller to infer it.

**The digest is not trusted to fit just because `ProcessingStatus` is not `FAILED`.** `bmlib.context_processor` reports `TRUNCATED` when its own recursion ceiling is reached — that names the ceiling, not the size of the digest it hands back, and `_merge_results()` returns whatever the last level held once the ceiling is hit, oversized or not. So `CochraneAssessor` measures `len(digest)` against `condense_config.max_context_chars` itself before ever building the assessment prompt; if the digest still does not fit, `assess()` returns `None` rather than sending a digest the provider might then truncate a second time, silently, at whatever byte its own limit happens to fall. Each refusal — the run failed, the digest was empty, or it is still over the budget — is logged at WARNING as *"Could not condense the text of …: …"*, naming why *(0.12.0; it was an ERROR, though none of the three is bmlib's defect)*: on `bmlib.quality._condense`, and the empty digest on `bmlib.quality.cochrane_assessor` *(0.15.0, #925: `condense_text` leaves that one's level to its caller, since a transparency re-check reads it as an answer)*. `CochraneStudyAssessment.condensation_status` records the `ProcessingStatus` value (`"completed"`, `"partial"`, `"truncated"`) whenever condensation *did* produce a usable digest — the machine-readable form of the same note `assess()` appends to `assessment_notes` in prose when the run was not a clean `"completed"`.

### `collapse_risk_of_bias()`

```python
def collapse_risk_of_bias(rob: CochraneRiskOfBias) -> BiasRisk
```

Reduces the nine Cochrane domains to the five [`BiasRisk`](#biasrisk) domains — the conversion the "Cochrane-Aligned Models" section above used to say did not exist. The grouping is read off each [`RiskOfBiasItem`](#riskofbiasitem)'s own `bias_type` rather than written out per domain: four domains feed `selection`, two feed `detection`, and one each feeds `performance`, `attrition` and `reporting`.

Where several domains collapse onto one field, **the worst wins**, ranked `high` > `unclear` > `low` — `unclear` outranks `low` because an unreported domain is not a clean bill of health; you cannot claim low selection-bias risk when allocation concealment was never described. Judgements are normalised through `RiskOfBiasJudgement.from_string()` first, so an item carrying `"low"` rather than `"Low risk"` is not miscounted as unclear.

Raises `ValueError` if any item's `bias_type` is not one of the five Cochrane categories — silently dropping it would return a `BiasRisk` that looks complete and is not.

### Wired into `QualityManager` — Tier 4

`QualityFilter(use_cochrane_assessment=True)` routes `QualityManager.assess()` through `CochraneAssessor` instead of Tier 3 — which is skipped entirely, exactly as a Tier 3 result naming a design skips Tier 2. `QualityManager.assess()` gained a `full_text: str | None = None` keyword for this: the Cochrane pass reads `full_text`, falling back to `abstract` when it is absent (a weak risk-of-bias assessment beats none).

The Cochrane pass **enriches** a classification rather than replacing it: the classification supplies `study_design`, `quality_tier`, `quality_score` and `confidence`, which a Cochrane assessment does not produce; the Cochrane pass supplies `bias_risk` (via `collapse_risk_of_bias()`) and the full `cochrane_assessment` object, which no classification tier can see. On success the returned `QualityAssessment` carries `assessment_tier=4`, `extraction_method="llm_cochrane_assessment"`, and `cochrane_assessment` set to the `CochraneStudyAssessment`.

**Which classification it enriches depends on Tier 1.** A confident Tier 1 result is the base and Tier 2 is skipped. An inconclusive one is not: because a Cochrane assessment produces no `study_design` of its own, enriching an unclassified Tier 1 result would return `study_design=UNKNOWN` at `quality_score=0.0` and `confidence=0.0` with a full nine-domain bias table attached — worse than the Tier 2 answer the caller had enabled. So when Tier 1 is inconclusive and `use_llm_classification` is `True` (the default), the cheap classifier runs first and its result is the base. This is the common path for preprints: a bioRxiv or medRxiv record has no PubMed publication types at all, so Tier 1 is inconclusive for exactly the papers whose full text makes a Cochrane pass worth paying for. With `use_llm_classification=False` the caller has declined that tier, and the unclassified Tier 1 result is enriched as-is. Tier 3 is superseded either way — it is the expensive tier whose work the Cochrane pass actually replaces.

Two fields are deliberately **not** copied across. `evidence_level` is free-form model text on the Cochrane side against an Oxford CEBM level on the classification side — different vocabularies. `confidence` is not touched either: `CochraneStudyAssessment.overall_confidence` describes how sure the model was about the nine bias-risk domains, not about the `study_design` / `quality_tier` / `quality_score` that still come from the classification after enrichment, so overwriting `confidence` with it would let a caller's `if a.confidence >= t: trust a.study_design` pattern discard a highly-confident classification because the model was merely middling-sure about blinding. Both values stay reachable at `result.cochrane_assessment.evidence_level` and `result.cochrane_assessment.overall_confidence`.

If `CochraneAssessor.assess()` returns `None` — a routine transport failure, not a decision — `QualityManager.assess()` does **not** return the Tier 1 result outright. It falls through into the Tier 3 check, then to a confident Tier 1 result or the Tier 2 check, exactly as if `use_cochrane_assessment` had not been set: "Cochrane supersedes Tier 3" means "runs instead of, when it works", not "suppresses even on failure", so a transport error must not cancel a Tier 3 assessment the caller separately asked for, or send an otherwise-eligible-for-Tier-2 paper back UNCLASSIFIED. *(0.12.0, #489)* A confident Tier 1 result now stands after a failed Cochrane pass, where it used to be handed to the classifier under the default `use_llm_classification=True`. So a failed Cochrane pass ends at the Tier 1 result unless Tier 3 was asked for and names a design, or Tier 1 was inconclusive and `use_llm_classification` runs Tier 2 — `assessment_tier` staying at whatever Tier 1 produced (`0` unclassified, `1` classified) rather than becoming `4` is what tells that outcome apart from a Tier 4 success.

**Example:**

```python
from bmlib.quality import QualityFilter, QualityManager

manager = QualityManager(
    llm=get_llm_client(),
    classifier_model="anthropic:claude-haiku-4-5-20251001",
    assessor_model="anthropic:claude-sonnet-5-5",
)

result = manager.assess(
    title=paper["title"],
    abstract=paper["abstract"],
    full_text=paper["full_text"],
    publication_types=paper["publication_types"],
    filter_settings=QualityFilter(use_cochrane_assessment=True),
)

result.assessment_tier        # 4 (on success)
result.study_design           # from Tier 1, or Tier 2 when Tier 1 was inconclusive
result.bias_risk              # five domains, collapsed from the nine
result.cochrane_assessment    # the full table + RoB, or None if Tier 4 failed
```

---

## PICO agent *(0.12.0)*

`PicoAgent` (`bmlib.quality.pico_agent`) breaks a study down into its **P**opulation, **I**ntervention, **C**omparison and **O**utcome, plus study type and sample size. It is a port of bmlibrarian's PICO agent (StudyAnalyzer item 7) with one difference that matters: **every part carries the passages of the paper that back it**, located by [`find_passage`](citations.md) in the text you passed. A citation is the paper's own span and wording, never the model's copy. The design is `docs/superpowers/specs/2026-10-30-pico-agent-design.md`.

It answers two questions, as two independent calls:

```python
from bmlib.quality import PicoAgent, PicoError, PicoErrorKind, PicoPartState

agent = PicoAgent(llm=client, model="anthropic:claude-sonnet-5-5")

suitability = agent.check_suitability(title, abstract)   # is there a PICO at all?
if not suitability.is_suitable:
    print(suitability.study_type, suitability.rationale)  # e.g. a systematic review

try:
    pico = agent.extract(title, full_text, min_similarity=0.9)
except PicoError as exc:
    if exc.kind is PicoErrorKind.REQUEST_FAILED and exc.retryable:
        ...  # the provider was unreachable or overloaded: retry later
    elif exc.status in (401, 403):
        ...  # the provider refused the key (exc.status: the HTTP status, #662)

for name in ("population", "intervention", "comparison", "outcome"):
    part = getattr(pico, name)
    if part.state is PicoPartState.UNVERIFIED:
        print(f"Unsure: the model could not reproduce {name} from the text")
    elif part.state is PicoPartState.CONTRADICTED:
        print(f"Warning: the model misreported {name}:", part.quotes_contradicted)
    print(part.description, [(c.start, c.end) for c in part.citations])
```

The extraction can run whatever the check answered: a reader may ask for it anyway.

### `PicoAgent`

```python
PicoAgent(
    llm: LLMClient,
    model: str,
    template_engine: TemplateEngine | None = None,   # unused; accepted as every agent does
    temperature: float = 0.1,
    max_tokens: int = 4096,
    condense_config: ProcessingConfig | None = None,  # max_context_chars defaults to 48,000
    num_ctx: int | None = None,                       # (0.13.0, #640) Ollama's window
    stop: threading.Event | Callable[[], bool] | None = None,  # (0.13.0, #642)
    condense_progress: ProgressCallback | None = None,          # (0.13.0, #609)
)

check_suitability(title: str | None, text: str | None) -> PicoSuitability
extract(title: str | None, text: str | None, *, min_similarity: float) -> PicoExtraction

# (0.13.0, #638) condense once, ask both questions and retry over the result
prepare(title: str | None, text: str | None) -> PicoPrepared
check_suitability_prepared(prepared: PicoPrepared) -> PicoSuitability
extract_prepared(prepared: PicoPrepared, *, min_similarity: float) -> PicoExtraction
```

- **`min_similarity` is required and has no default.** It is `find_passage`'s threshold: how close a quote must be to a span of the text to count as found. It is set by measurement, by the caller. A value outside (0, 1], NaN or a `bool` raises `ValueError` before any request.
- *(0.15.0, #910)* **A quote too short to back a claim is not searched.** `"."` or `"the"` is found in any paper, so it would back anything. A quote must hold at least `QUOTE_MIN_WORDS` (2) word tokens, runs of Unicode letters and numbers, or be one token that mixes letters and decimal digits, as an ID does (`NCT01234567`). `quote_is_too_short` says which; a shorter quote is listed in `quotes_not_found`, and logged at INFO with the reason. The rule is `verify_quotes`', so it holds for every agent that locates quotes: PICO, PRISMA 2020, the design, outcome and RoB 2 steps, D5's facts and transparency. A one-word quote such as a funder's name alone (`"Wellcome"`) no longer backs a claim. In a script written without spaces (Han, kana, Thai, Lao, Khmer, Myanmar: `bmlib.fulltext.canonical.UNSPACED_SCRIPT_RANGES`) each letter or number is a token of its own, so `"研究"` backs a claim and `"研"` does not.
- **Citation offsets are code points into `text` exactly as passed**, so `text[c.start:c.end]` is the passage to highlight. Quotes are searched in `text` only, never in `title`; a caller who wants a title quote found puts the title in `text` (a `CanonicalText.text` already starts with it).
- **The caller chooses the text.** An abstract keeps the suitability check cheap; the full text gives the extraction its evidence.
- *(0.13.0, #640)* **`num_ctx`** is sent with every request the agent makes, the condenser's included, so Ollama loads the model with that window rather than its own, often much smaller, default (and does not drop the start of a paper that would not fit). `None` sends none; other providers ignore it. A value that is not an `int` in 1..2³²−1 (a `bool` included) raises `ValueError` at construction.
- *(0.13.0, #642)* **`stop`** is read before every request, the condenser's included, through the agent's `chat()`, which raises `ChatStoppedError` (from `bmlib.agents`) in place of sending. Once it is set the call under way raises `PicoError` `STOPPED`, whatever else went wrong (a request that failed, an unusable reply, a condensation that failed or finished partial); what propagates unwrapped (a bmlib defect, a missing SDK) still does. A request already sent runs to its end, and a call that then succeeds returns its result, so a caller that must not keep it reads the stop again. A callable must not raise. A stop during the map-reduce ends it there, logging nothing (`ProcessingStoppedError`, which the agent reports as `STOPPED`).
- *(0.13.0, #609)* **`condense_progress`** is handed every `ProgressInfo` the condensation of a long text reports, as `CochraneAssessor`'s is; a text that fits reports none, and a stop ends the reports with the batch it stopped. `tests/fixtures/pico_stop_num_ctx.json` pins the reports in both languages (Rust: `LlmCondenser::with_progress`).

### What a part reports

| `PicoPartState` | Meaning |
|---|---|
| `VERIFIED` | At least one of the model's quotes was found. `citations` holds the paper's spans; any quotes not found are kept verbatim in `quotes_not_found`, so an app can say *"1 quote could not be found in the paper"*, and *(0.13.0, #647)* any the paper contradicts in `quotes_contradicted`. |
| `UNVERIFIED` | The model described the part but none of its quotes was found (and none was contradicted), or it gave none. **The `description` is kept**: show it under an *Unsure* label and let the reader decide. |
| `CONTRADICTED` | *(0.13.0, #647)* The model described the part, none of its quotes was found, and at least one is the paper's own passage with a number, a negation, a direction or *(0.15.0, #651)* another word changed (`find_passage` rejected it as a contradiction, #632). The model misreported the paper rather than failing to quote it, so show it apart from *Unsure*. `quotes_contradicted` holds each such quote with its reason. |
| `NOT_REPORTED` | The model says the paper does not state this part. An honest absence, needing no quote, and *(0.13.0, #618)* its `description` may be blank (`null` or absent reads as `""`). A single-arm study's comparison is *reported* ("no comparison group", with its quote). *(0.13.0, #577)* Quotes given beside `reported: false` are still checked: one the paper holds makes the part `VERIFIED` (the model contradicted itself and the paper backs the part, so a blank description is then refused and asked again), and the rest stay in `quotes_not_found`, `quotes_dropped` and *(0.13.0, #647)* `quotes_contradicted`. |

`PicoPart` carries `description`, `state`, `confidence` (clamped to 0–1, `None` when unreadable), `citations` (`PicoCitation`: `start`, `end`, `text`, `similarity`, `exact`), `quotes_not_found`, *(0.13.0, #647)* `quotes_contradicted` (`PicoContradictedQuote`: `quote`, and `contradiction`, a `PassageContradiction`: `NUMBER`, `NEGATION`, `DIRECTION` or `WORD`; on a `VERIFIED`, `CONTRADICTED` or `NOT_REPORTED` part, never an `UNVERIFIED` one, and never also in `quotes_not_found`; a stored record without the key reads as empty) and `quotes_dropped` (quotes that were not usable text: not a string, blank, or a `quotes` value that was neither a list nor a string; *(0.13.0, #577)* a bare string reads as a list of one).

`PicoExtraction` adds `study_type` and `sample_size` (plain strings, not verified; *(0.13.0, #578)* an integer `sample_size` reply is kept as its digits, `150` → `"150"`, where a float or a `bool` is unstated) and `overall_confidence`: the mean of the confidences of the parts that are reported and carry one, so a correctly identified absence does not pull it down; `None` when none does. **Nothing is discarded for low confidence**, unlike upstream's 0.5 cut.

`PicoSuitability` requires only `is_suitable` of the model; `is_intervention_study`, `has_comparison`, `study_type`, `confidence` and `rationale` are `None` when absent or of the wrong type.

Both results carry `condensed_from_chars` (the stripped text's length in characters), `condensation_status` and `notes`, as `CochraneStudyAssessment` carries `condensed_from_chars`, `condensation_status` and `assessment_notes`.

**A stored result is read back exactly or refused.** `from_dict()` reads what `to_dict()` wrote and raises `ValueError` naming the field for anything else: a field absent or of the wrong type (`"is_suitable": "no"`, a confidence given as `"0.9"`, `notes` as a string), a citation whose span breaks `PassageMatch`'s rules, or an `overall_confidence` that is not the mean of its parts. `PicoPart` is frozen and checked on construction: it is `VERIFIED` exactly when it carries a citation, and its confidence is `None` or a number in [0, 1].

### Failures

A call returns its result or raises `PicoError`, whose `kind` (`PicoErrorKind`) says why — unless what failed is no outage (below):

| Kind | Cause | What helps |
|---|---|---|
| `EMPTY_INPUT` | Title and text both empty; no request made | Pass the paper |
| `REQUEST_FAILED` | The request raised: the provider unreachable or refusing | Retry later when `retryable` *(0.13.0, #659)*: a connection failure, a timeout or a status in 408, 429, 500, 502, 503, 504, 529. A 401, a 404 or an unreadable answer is `retryable=False`: fix the key, the model's name or the provider. *(0.13.0, #662)* `status` is the HTTP status the server answered with (401/403 a refused key, 404 no such model), `None` where no HTTP answer came |
| `TRUNCATED` | The reply hit `max_tokens` | Raise `max_tokens` |
| `UNUSABLE_REPLY` | Empty, unparseable, not a JSON object, or missing a required field after the retries | Another model |
| `CONDENSATION_FAILED` | Too long for one context, and the map-reduce produced no digest that fits though no request failed it; the message says why — a pass was truncated, an item was too large for the oversized strategy or every item was skipped, the digest was empty, or it is still over the budget. *(0.13.0, #616)* A request that failed the map-reduce is `REQUEST_FAILED`, with its `retryable` and `status`, the message naming the map-reduce; when several did, a refusal no retry cures is reported over an outage a retry may cure | A larger budget or `max_tokens`, or another model |
| `STOPPED` *(0.13.0, #642)* | The caller's `stop` was set; nothing more was sent | Nothing: the caller asked for it |

Every kind but `EMPTY_INPUT` chains the exception that caused it as `__cause__`: the provider's exception, the `ChatJson*Error`, the last reply's reading problem, or the condensation's refusal. A reply missing a part, one whose `description` is not text or *(0.13.0, #578)* is blank, or a suitability reply without a boolean `is_suitable` is asked for again once, as the Cochrane assessor retries an unusable parse.

**What no retry or other model can cure is not a `PicoError`** *(0.13.0, #573)*. It propagates unwrapped, so an app does not retry it as an outage: a bmlib defect (`TypeError`, `AttributeError`, `NameError`, `KeyError`, `IndexError`, or a `ValueError` raised by bmlib's own code while reading a reply, which is no longer re-requested as the model's fault), an unknown provider (`ValueError`) and a provider SDK not installed (`ImportError`), both refused before any request is made, and a missing Anthropic API key (the SDK raises `TypeError`). A `ValueError` the request itself raises is still `REQUEST_FAILED`: an SDK reading a 200 body that is not JSON raises one, which is the remote's. *(0.13.0, #616)* On a text condensed first, a bmlib defect or the missing key that fails the condensation propagates too, as it does when the text is sent whole, whichever batch it hit (*(0.13.0, #665)* in a condensation whose other batches still produced a digest too; the Cochrane assessor, which returns `None` for any refused condensation, then returns `None`); `ProcessingResult.batch_exceptions` keeps what each failed batch raised, and `LLMChunkProcessor` raises `ModelCallError`, chained to the request's exception, for a batch whose request failed. The Rust port differs here: it has no exception to propagate, so an unknown provider or a missing key is `RequestFailed` there (see `docs/DECISIONS.md`).

### Long papers

Nothing is truncated. Text over `condense_config.max_context_chars` is condensed first by the [Cochrane assessor's map-reduce](#condensing-oversized-text), over prompts that ask for **verbatim** passages; the extraction then runs once over the digest. *(0.13.0, #641)* Each map or reduce request that fails is retried with backoff by `LLMChunkProcessor` (`CONTEXT_MODEL_ATTEMPTS`, 3 tries, from `CONTEXT_MODEL_RETRY_BASE_DELAY`, 1 s, doubling); a `ValueError`, a missing SDK, a bmlib defect, a stop and an HTTP refusal no retry changes are not retried — of HTTP statuses only one in Rust's `RETRYABLE_STATUSES` (408, 429, 500, 502, 503, 504, 529) is, and a failure carrying no status (a connection error, a timeout, ollama's `-1`) still is, so a bad key, a missing model or a bad request fails its batch at once *(0.13.0, #646)*. A map or reduce reply cut at `max_tokens` fails its batch, so a digest that lost passages is marked `partial` (with a note) or refused, never stored as `completed`. **Quotes are always verified against the original text**, so a quote the digest paraphrased is caught and its part is `UNVERIFIED`, or `CONTRADICTED` where the digest changed a number, a negation or a direction *(0.13.0, #647)*.

**Condense once** *(0.13.0, #638)*. `check_suitability` and `extract` each condense their own text, so a paper checked and extracted from the same long text, or an extraction retried after `REQUEST_FAILED`, runs the map-reduce again every time — minutes on a small window. `prepare(title, text)` does it once and returns a `PicoPrepared`; `check_suitability_prepared` and `extract_prepared` take it and make one request each:

```python
prepared = agent.prepare(title, full_text)        # EMPTY_INPUT, CONDENSATION_FAILED or REQUEST_FAILED
suitability = agent.check_suitability_prepared(prepared)
pico = agent.extract_prepared(prepared, min_similarity=0.9)   # retry this alone
store(json.dumps(prepared.to_dict()))             # and PicoPrepared.from_dict later
```

`PicoPrepared` holds the stripped `title`, the `text` as passed (quotes are verified against it, so it is stored too), the `digest` (`None` when the text is sent whole), `condensation_status` and `notes`, and gives `sent` and `condensed_from_chars`; every result made from it carries its status, notes and length. Its note names both calls (*condensed before the suitability check and extraction*), where the two direct calls keep their own wording. It is frozen (`notes` is a tuple) and checked on construction, so `from_dict()` refuses a title that is not stripped, an empty paper, a status or notes without a digest, a blank digest, a digest of an empty text, and a digest whose status is absent or not one a digest finishes with (any `ProcessingStatus` but `"failed"`). A `PicoPrepared` made for another budget raises `ValueError` before any request: one sending more characters than the agent's own budget (prepared by an agent with a larger one), and one condensed though its text fits the agent's budget whole (prepared by an agent with a smaller one, whose digest would lose what this agent can send). Prepare it with the agent that will use it. An unknown provider is checked first and raises its own `ValueError`.

### The Rust port

`bmlib::quality::PicoAgent` is the same agent: `check_suitability(&str, &str)` and `extract(&str, &str, min_similarity)` return `Result<_, PicoError>`, whose `kind()` is the Python enum's value (and `"invalid_similarity"` and *(0.13.0)* `"prepared_over_budget"` and `"prepared_under_budget"` for the three cases Python raises as `ValueError`). *(0.13.0, #659)* `RequestFailed { message, retryable, status }` carries `ChatError::is_retryable` of the failed call, as Python's `retryable`; an unknown provider and a missing key are `retryable: false`. *(0.13.0, #662)* `status` is `ChatError::Http`'s status, as Python's `status` (`None` for no HTTP answer); `ChatJsonError::Transport` carries both, from `ChatSource::last_failure_retryable` and `last_failure_status`. *(0.13.0, #638)* `prepare(&str, &str)`, `check_suitability_prepared(&PicoPrepared)` and `extract_prepared(&PicoPrepared, min_similarity)` are Python's, `PicoPrepared`'s fields read through accessors, with `to_json`/`from_json` refusing what Python's `from_dict` refuses, word for word. Oversized text needs a condenser, `PicoAgent::pico_condenser(model, temperature, max_tokens)`; without one it is `CondensationFailed`. *(0.13.0, #616)* A condensation request that failed the run is `RequestFailed`, through `ContextModel::last_request_failure` (default `None`, which keeps a condenser naming no request `CondensationFailed`), the batch's `ModelCallError { message, request }` and `ProcessingResult::error`. A `ContextModel` must return `Err` for a completion that stopped at the output ceiling, since only the implementation sees the stop reason. *(0.13.0, #640–#642)* The production pair is `LlmChat::new(&client, model)` for the agent and `LlmContextModel::new(&client, model)` for its condenser, each `.with_num_ctx(window)` and `.with_stop(&flag)`; `LlmContextModel` retries what `ChatError::is_retryable` says a retry may cure (a `ChatError::Transport`, or a `ChatError::Http` whose status is in `RETRYABLE_STATUSES`, *(0.13.0, #646)*) up to `CONTEXT_MODEL_ATTEMPTS` tries from `LlmClient::retry_base_delay`, never once stopped, and reads a structured reply through `chat_json`. `PicoAgent::with_stop(&flag)` makes any error while the flag is set, and a condensation that finished while it was set, `PicoError::Stopped` (`"stopped"`), carrying the failure's message. *(0.15.0, #963)* A request refused by the chat's own stop or failed while it was set, and a condensation that ended while its model's was, are the agent's stopped error too in every full-text agent, whether or not the agent was given the flag. `LlmChat` and `LlmContextModel` are `#[non_exhaustive]`: build them with `new` and the `with_` methods. `tests/fixtures/pico_stop_num_ctx.json` holds both languages to the same requests, each request's `num_ctx` and the same outcome over a fake Ollama transport. The Rust result models have no `from_json`, so the refusals on reading a stored result are Python's. The prompts are byte-identical, and `rust/bmlib/tests/pico_oracle.rs` holds the two languages to the same results and the same messages over scripted model replies.

## PRISMA 2020 agent *(0.15.0)*

`Prisma2020Agent` (`bmlib.quality.prisma2020_agent`) judges how fully a systematic review reports each item of the [PRISMA 2020 checklist](https://www.prisma-statement.org/prisma-2020-checklist). It was built for StudyAnalyzer's PRISMA tab. As with [`PicoAgent`](#pico-agent-0120), **every judgement must be backed by the paper**: each quote the model gives is located by [`find_passage`](citations.md) in the text you passed, and a claim that no located quote backs is shown as `not_reported`.

The checklist is too long for one reply, so a run is split into **parts** that each fit the model's output budget. The caller drives the calls, so it can store each part as it finishes:

```python
from bmlib.quality import CHECKLIST, Prisma2020Agent, PrismaError, PrismaErrorKind, plan_parts

agent = Prisma2020Agent(llm=client, model="anthropic:claude-sonnet-5-5")

suitability = agent.check_suitability(title, full_text)
if not suitability.is_suitable:
    print(suitability.document_type, suitability.rationale)  # e.g. "RCT"

for plan in plan_parts(CHECKLIST, 12_000):          # the reply budget, in characters
    ids = list(plan.item_ids)
    try:
        prepared = agent.prepare_part(title, full_text, ids)  # whole, or condensed for these ids
        part = agent.assess_part(prepared, ids, min_similarity=0.9)
    except PrismaError as exc:
        if exc.kind is PrismaErrorKind.TRUNCATED:
            ...  # the reply was cut: plan this part again with a smaller budget
        raise
    for row in part.items:
        print(row.id, row.judgement, row.unbacked, [(c.start, c.end) for c in row.citations])
    print("missing", part.missing, "unasked", part.unasked)  # ask the missing ones again
    store(plan.label(), part.to_dict())
```

The prompts carry the checklist's own wording: Page MJ et al., *BMJ* 2021;372:n71, CC BY 4.0. The names, guidance, condensation hints and reply estimates are bmlib's own.

### The checklist

`CHECKLIST` is a tuple of the 42 items and sub-items (`"1"` to `"27"`, with `"10a"`, `"13d"` and so on), in checklist order. Each is a frozen `ChecklistItem`:

| Field | Meaning |
|---|---|
| `id` | The item number as the checklist prints it, e.g. `"13d"` |
| `section` | A `ChecklistSection`: `TITLE`, `ABSTRACT`, `INTRODUCTION`, `METHODS`, `RESULTS`, `DISCUSSION` or `OTHER_INFORMATION` |
| `name` | A short name, e.g. *Synthesis methods: synthesis method* |
| `wording` | The checklist's text, verbatim |
| `guidance` | A rubric: what each judgement means for this item |
| `condense_hint` | What a digest must keep to judge the item (see `part_query` below) |
| `key` | Whether the item is one of the ten `KEY_ITEMS` |
| `may_be_not_applicable` | Whether `not_applicable` is a valid judgement here (14 items, e.g. `"12"`, `"13a"`–`"13f"`, `"21"`) |
| `reply_chars` | The estimated size of one item's reply, 900 to 1,400 characters |

`KEY_ITEMS` is `("7", "11", "18", "13d", "20b", "14", "21", "15", "22", "24a")`, the items an app may re-check alone. `item(id)` (from `bmlib.quality.prisma2020_checklist`) returns one row, or `None`.

### Splitting a run into parts

```python
plan_parts(items: Sequence[ChecklistItem], reply_budget_chars: int) -> list[PartPlan]
part_query(items: Sequence[ChecklistItem]) -> str
```

`plan_parts` packs items greedily, in the order given. A part takes the next item while `PART_OVERHEAD_CHARS` (400, the reply's JSON frame) plus the items' `reply_chars` stays within the budget. Pass the whole checklist for a run, or a subset to re-check some items. **Nothing is cut.** An item that cannot fit a part even alone raises `PartsError` (`kind` `"item_too_large"`, with `id`, `needed` and `budget`) before any part is returned. The whole checklist makes 13 parts at 4,000 characters, 6 at 8,000 and 4 at 12,000.

`PartPlan.item_ids` is a tuple of ids. `PartPlan.label()` names the part for a screen: `"Methods 7–9"` within a section, `"Title 1 – Methods 7"` across sections (en dashes), `"Methods 13d"` for one item. `part_query` is the condensation query for a part: its items' `condense_hint`s joined by `"; "`.

### Sizing the paper's budget

A run's paper budget is the model's window less the prompt around the paper and the reply. Two functions measure the prompt, without the paper and its title:

```python
part_prompt_chars(item_ids: Sequence[str]) -> int     # the longest prompt a part sends
suitability_prompt_chars() -> int                     # the suitability check's (2,940)
```

Each is the system prompt plus the longest of the question and the two condensation prompts. Each counts the `JSON_CORRECTION_NOTE` that a retry after an unparseable reply adds. Ids not on the checklist add nothing. The suitability check may send the whole paper, so a budget for a whole run takes the larger of `suitability_prompt_chars()` and its parts' `part_prompt_chars`. Set it as `condense_config.max_context_chars`.

### `Prisma2020Agent`

```python
Prisma2020Agent(
    llm: LLMClient,
    model: str,
    template_engine: TemplateEngine | None = None,    # unused; accepted as every agent does
    temperature: float = 0.1,
    max_tokens: int = 16384,                           # a part's reply is long
    condense_config: ProcessingConfig | None = None,   # max_context_chars defaults to 48,000
    num_ctx: int | None = None,                        # Ollama's window, as PicoAgent's
    stop: threading.Event | Callable[[], bool] | None = None,
    condense_progress: ProgressCallback | None = None,
    condenser: QueryCondenser | None = None,           # defaults to PrismaCondenser(self)
    max_retries: int = 3,                              # chat_json's attempts per question
)

check_suitability(title: str | None, text: str | None) -> Suitability
prepare_part(title: str | None, text: str | None, item_ids: Sequence[str]) -> PrismaPrepared
assess_part(prepared: PrismaPrepared, item_ids: Sequence[str], *, min_similarity: float) -> PartAssessment
```

- **`check_suitability`** asks whether the paper is a systematic review or meta-analysis, including a scoping, network, umbrella, rapid or living review. Pass the abstract or the whole paper. Nothing is cut: text over the budget is condensed with `SUITABILITY_CONDENSE_QUERY`.
- **`prepare_part`** returns the paper ready for one part: whole when it fits `condense_config.max_context_chars`, else a digest made with `part_query` of those items. A digest **serves only the items it was condensed for** (`PrismaPrepared.condensed_for`). `assess_part` raises `ValueError` if it is given other items, since a digest gathered for one part may lack what another needs. A paper sent whole serves any items. To re-check one key item of a condensed part, prepare it for that item alone.
- **`assess_part`** asks the model to judge each item and quote the paper. Every quote is located in `prepared.text`, the paper as passed, **never the digest**. So citation offsets are code points into the string you will highlight.
- **`min_similarity`** is required, as for `PicoAgent`. A value outside (0, 1], NaN or a `bool` raises `ValueError` before any request.
- **Item ids** are refused with `ValueError` before any request when they are a bare string, empty, repeated or not on the checklist.
- **`num_ctx`, `stop` and `condense_progress`** behave as `PicoAgent`'s: sent, read or reported for every request, the condenser's included. Once the stop is set, the call under way raises `STOPPED`.
- **A `PrismaPrepared` made for another budget** raises `ValueError` before any request, as a `PicoPrepared` does: prepare it with the agent that will use it. It holds the `paper` (a `PicoPrepared`, its `title`, `text`, `sent`, `condensed_from_chars`, `condensation_status` and `notes` read through) and `condensed_for`. It has no `to_dict`. Store the results, not the prepared paper.

### What an item reports

The model answers each item with one of five judgements (`PrismaJudgement`): `reported`, `partly_reported`, `not_reported`, `reported_elsewhere` (a pointer to a supplement, protocol or registry record) or `not_applicable`. **The judgement shown is the model's only when the evidence allows it** (`shown_judgement`):

| The model says | Shown as | `unbacked` |
|---|---|---|
| `not_reported` | `not_reported`, whatever its quotes | `False` |
| any other, with no quote located | `not_reported` | `True` |
| `not_applicable`, on an item where `may_be_not_applicable` is false | `not_reported` | `True` |
| any other, with at least one quote located | the model's judgement | `False` |

The rule only ever downgrades. A `not_reported` is never upgraded because a quote was located, unlike PICO's `NOT_REPORTED` part (#577). A reviewer sees the model's own word beside the paper's span.

`ItemAssessment` carries `id`, `model_judgement` (what the model said), `judgement` (what is shown), `unbacked`, `explanation`, `citations` (`PicoCitation`s into the paper), `quotes_not_found`, `quotes_contradicted` and `quotes_dropped`, with PICO's meanings.

`PartAssessment` carries:

- `items`, in the order the ids were asked.
- `missing`: asked ids the reply left out, for the caller to ask again. *(0.15.0, #910)* An item whose judgement is not one of the five strings (`"Reported"`, `"partially_reported"`, `null`) is listed here too, and logged at WARNING with the value; the part's other items are kept. Before, one such item made the whole part unreadable.
- `unasked`: ids the reply answered though they were not asked, in reply order and as spelled (#807). Their answers are not read, and each is logged at WARNING.
- `condensed_from_chars`, `condensation_status` and `notes`, as PICO's results carry them.

An integer id in a reply reads as its digits (`7` as `"7"`, `-0` as `"0"`). One outside the 64-bit range is unreadable, as Rust's `serde_json` reads it.

`Suitability` carries `is_systematic_review`, `is_meta_analysis`, `is_suitable` (either of the two), `document_type`, `variant` (the model's string, e.g. `"scoping_review"`, or `None`), `rationale`, `confidence` (clamped to 0–1, 0.0 when unreadable), and the condensation fields. Every result has `to_dict()`, and none has a `from_dict()` yet.

### Failures

A call returns its result or raises `PrismaError`, whose `kind` (`PrismaErrorKind`) has PICO's values and meanings: `EMPTY_INPUT`, `REQUEST_FAILED` (with `retryable` and `status`), `TRUNCATED`, `UNUSABLE_REPLY`, `CONDENSATION_FAILED` and `STOPPED`. See [PICO's failures](#failures). Two differ in what helps:

- `TRUNCATED` on a part: the reply hit `max_tokens`. Split the part (plan it with a smaller budget) or raise `max_tokens`.
- `UNUSABLE_REPLY`: no reply parsed as a JSON object within `chat_json`'s retries, or two replies in a row parsed but could not be read. A reply cannot be read when `items` is not a list, an entry is not an object, an id is absent or repeated, or a suitability reply lacks a boolean `is_systematic_review` or `is_meta_analysis`. *(0.15.0, #910)* An item whose judgement is not one of the five is listed in `missing` instead. The re-ask happens once, after a WARNING from `bmlib.quality._full_text_agent`.

A caller's mistake is a `ValueError` before any request, as listed above. What no retry can cure (a bmlib defect, an unknown provider, a missing SDK) propagates unwrapped, as from `PicoAgent`.

### Long papers

Text over `condense_config.max_context_chars` is condensed by the [Cochrane map-reduce](#condensing-oversized-text), over prompts asking for **verbatim** passages (`PRISMA_CONDENSE_EXTRACTION_PROMPT`, `PRISMA_CONDENSE_CONSOLIDATION_PROMPT`). PRISMA is stricter than PICO here:

- Each condensation runs with `continue_on_error=False`, so one failed batch fails the run.
- **A digest whose run did not complete is refused** as `CONDENSATION_FAILED`, so no item is ever judged from a partial digest. PICO keeps a `partial` digest with a note.

Each part condenses for its own items, so a long paper costs one map-reduce per part. `PrismaCondenser` is the default condenser. Pass your own `QueryCondenser` as `condenser=`.

### The Rust port

`bmlib::quality::Prisma2020Agent` is the same agent, its prompts byte-identical: `Prisma2020Agent::new(&mut chat)` with `PicoAgent`'s builders, returning `Result<_, PrismaError>`. Where Python raises `ValueError`, Rust returns `PrismaError::InvalidItems`, `InvalidSimilarity`, `PreparedOverBudget` or `PreparedUnderBudget`, and `PartsError` is wrapped as `PrismaError::Parts`. Oversized text needs a condenser (`PrismaCondenser::new(&context_model, temperature, max_tokens)`). Without one it is `CondensationFailed`. See the [Rust manual](../../rust/bmlib/docs/manual/quality.md#prisma-2020). `tests/fixtures/prisma2020_checklist.json` and `prisma2020_parts.json` pin the checklist and the split in both languages, and `rust/oracle/dump_prisma2020_agent.py` holds the whole agent to the same results and messages over scripted replies.

## Transparency agent *(0.15.0)*

`TransparencyAgent` (`bmlib.quality.transparency_agent`) reads what a paper says about five statements: `funding`, `conflicts_of_interest`, `data_availability`, `author_contributions` and `registration`. It was built for StudyAnalyzer's Transparency tab. It is the model's reading of the paper, and so differs from [`bmlib.transparency`](transparency.md), the API analyzer that scores a paper from CrossRef, Europe PMC and the registries. Reach the modules by path (`bmlib.quality.transparency_agent`, `bmlib.quality.transparency_models`, `bmlib.quality.registry_ids`); the `quality` root does not re-export them.

The strict-evidence rule is PRISMA's: each quote the model gives is located by [`find_passage`](citations.md) in the text you passed, and a judgement no located quote backs is shown `not_reported` and flagged `unbacked`. Only `registration` may be judged `not_applicable`, and that too needs a located quote (the one that shows the design). The judgements (`StatementJudgement`, not PRISMA's type) are `reported`, `partly_reported`, `not_reported` and `not_applicable`; PRISMA's `reported_elsewhere` is refused in this reply. **The reply holds no number**, and none is read.

```python
from bmlib.quality.transparency_agent import TransparencyAgent
from bmlib.quality.transparency_models import Statement

agent = TransparencyAgent(llm=client, model="anthropic:claude-sonnet-5-5")
reply = agent.assess(title, full_text, min_similarity=0.9)       # all five statements
for s in reply.statements:
    print(s.statement, s.judgement, s.unbacked, s.data_level)
for f in reply.funders:
    print(f.name, f.industry)                                     # industry: bmlib's own rule
one = agent.recheck(title, full_text, Statement.FUNDING, min_similarity=0.9)
```

`assess` asks all five statements; `recheck` asks one, condensed for it alone if the paper does not fit. Text over `condense_config.max_context_chars` is condensed once by the [Cochrane map-reduce](#condensing-oversized-text); nothing is cut. *(0.15.0, #906)* A digest that lost part of the paper is refused, as the design agent refuses one: the step fails as the request that lost it, or as `CONDENSATION_FAILED`. *(0.15.0, #909)* A `recheck` whose condensation read every batch and kept nothing reads the statement `not_reported`, with no quote and `EMPTY_DIGEST_EXPLANATION` as its explanation, and sends no question: the condensation keeps only what bears on the statement, so the paper holds nothing on it. `assess` refuses an empty digest as `CONDENSATION_FAILED`. Errors are `ProposalError`, as for the design agent. `transparency_prompt_chars(asked)` measures the prompt around the paper.

### The reply

`TransparencyReply` holds `statements` (one `StatementAssessment` per statement asked: `judgement`, the model's own `model_judgement`, `unbacked`, `explanation`, `data_level`, and the located quotes), and the facts that belong to the statements asked: `funders` (`name`, and `industry` from `is_industry_funder`, never the model), `conflicts` (`author`, `declared`) and `registry_ids`. Exactly the statements asked must come back, each once. Facts of a statement not asked, and a `data_level` on any statement but `data_availability`, are dropped with a WARNING. `data_level` is `open`, `on_request`, `restricted` or `not_available`.

### Registry IDs

`find_registry_ids(text)` finds trial and review IDs (ClinicalTrials.gov, ISRCTN, EudraCT, ANZCTR, ChiCTR, CTRI, DRKS, JPRN, KCT, PACTR, SLCTR, TCTR, UMIN, NTR, PROSPERO, INPLASY, OSF, EU CTR, IRCT, jRCT) as `RegistryMatch(id, start, end)`, code points, each distinct ID once. An ID is not cut out of a longer number or path: a match with an ASCII digit directly before its first digit or after its last, or an ASCII letter directly after its last letter, is no ID (`NCT123456789` and `osf.io/preprints` hold none). A letter set against an ID otherwise does not hide it (`RecruitingNCT04248998`, `ACTRN12620000034932p`), since real papers print that far more often than a longer token. An OSF ID is read in either case (`10.17605/OSF.IO/ABC12` holds `OSF.IO/ABC12`, the same ID as `osf.io/abc12`), and an EU CT number printed under the EudraCT word is read whole (`EudraCT 2022-500123-12-00`). *(0.15.0, #926)* So is one printed under its own word, `EU CT`, `EU-CT`, `EUCT` or `CTIS`, in its three-group form too (`EU CT number 2023-507370-41`, `CTIS 2022-500124-13-01`). *(0.15.0, #927)* A typographic dash in an ID (U+2010 to U+2015, the minus sign, U+FE63, U+FF0D; `DASHES`) reads as `-`: `EudraCT 2004‑000123‑12` is found, and its `id` reads `EudraCT 2004-000123-12`, at the same offsets. `is_registry_id` and the comparison of IDs read it the same way. A leading `PROSPERO`, `EudraCT` or EU CT word, and the connectors after it (`number:`, `No.`, `-Nr.`), do not make an ID distinct. *(0.15.0, #871)* Nor does an EU CT number's fourth group, which counts the resubmissions of one application: `2023-507370-41`, `2023-507370-41-00` and `2023-507370-41-01` are one ID, reported at its first span as printed there. *(0.15.0, #908)* An ID printed with one white space between its registry's letters and its number is found as printed (`NCT 05167019`, `ISRCTN 12345678`, `CRD 42020123456`), and is the same ID as `NCT05167019`. That holds for ClinicalTrials.gov, ISRCTN, ANZCTR, DRKS, KCT, PACTR, TCTR, UMIN, PROSPERO and IRCT, whose IDs are letters and then a set count of digits; not for ChiCTR, NTR, INPLASY or jRCT. A JPRN ID keeps its registry's prefix (`JPRN-jRCTs031180001`, `JPRN-JapicCTI-132123`), and is not the same ID as the bare `jRCTs031180001`. `is_registry_id(s)` judges a whole string, and takes two forms running text is not searched for: the bare `2004-000123-12` a model names, and ANZCTR's `ACTRN12620000034932p` (the `p` of a prospective registration), which is the same ID as the text's `ACTRN12620000034932`. *(0.15.0, #908)* It closes up one white space between a letter and a digit first, so an ID a model names as printed is accepted (`NCT 05167019`, `ISRCTN 12345678`); no other white space is (`NCT 0516 7019` and `NCT  05167019` are refused). `registry_ids_found(text, named, skip)` lists what the text holds that the model did not name and outside the `skip` spans. A model's ID no pattern accepts is listed in `refused_ids`, not kept. An accepted ID the model names again, in the same spelling or another equal by the same rules (`NCT01234567` twice, `ACTRN12620000034932p` and `ACTRN12620000034932`), is one entry: the first spelling, with the quotes of both.

A located quote does not show that the ID is right: a model can quote a real sentence and get a digit of its ID wrong. `RegistryId.id_in_quotes()` is true when one of the located quotes prints the ID, by `quote_holds_id(quote, ident)`, which compares letters and digits only (`NCT 01234567` and `NCT# 01234567` hold `NCT01234567`; `NCT012345678` does not). An EU CT number's fourth group is not asked for, as IDs are compared without it (#871): a quote printing `2023-507370-41` or `2023-507370-41-01` holds `2023-507370-41-00`. Show an ID that reads false as not verified.

### The Rust port

`bmlib::quality::transparency_agent::TransparencyAgent` is the same agent, its prompts byte-identical, with `assess` and `recheck` returning `Result<_, ProposalError>`; see the [Rust manual](../../rust/bmlib/docs/manual/quality.md#transparency-agent). `tests/fixtures/registry_ids.json` pins the patterns and the finding rules, and `tests/fixtures/transparency_replies.json` (built byte for byte by `scripts/make_transparency_replies.py`) pins the reader and the prompts, in both languages.

## Unattended evidence weight *(0.14.0)*

`assess_unattended` (`bmlib.quality.evidence_weight`) turns a randomised trial's full text into one number: how much weight its evidence deserves. It was built for StudyAnalyzer's evidence weight. The pipeline has five steps, and each is also usable on its own:

1. **The design** ([`DesignAgent`](#the-design-proposal)). The paper's own study design and, for a randomised trial, its layout. Anything but a parallel-group RCT stops here.
2. **The primary outcomes** ([`OutcomeAgent`](#the-primary-outcomes)). The outcomes the paper itself calls primary, each with the result it reports. A trial with none stops here.
3. **RoB 2** ([`Rob2Agent`](#the-rob-2-assessor)). Cochrane's risk-of-bias tool, one model call per domain: D1 once for the trial, D2 to D5 for each primary outcome. Code, not the model, turns the answers into judgements ([`rob2_algorithm`](#rob-2-decision-rules)).
4. **The evidence ladder** ([`build_ladder`](#the-evidence-ladder)). A GRADE-style ladder per outcome: it starts at `high` and steps down for risk of bias and imprecision. Pure code, no model.
5. **The paper's weight** (`paper_weight`). The largest weight among the outcomes' ladders.

"Unattended" means the machine's proposals are accepted as they come. An app where a reader confirms each step calls the pieces directly instead. As with [`PicoAgent`](#pico-agent-0120), every quote the model gives is located by [`find_passage`](citations.md) in the text you passed, and citation offsets are code points into that text.

```python
from bmlib.quality import (
    Assessed,
    EvidenceWeightError,
    LadderSettings,
    NoPrimaryOutcome,
    NotCovered,
    assess_unattended,
    evidence_weight_from_dict,
)

try:
    weight = assess_unattended(
        client,
        "anthropic:claude-sonnet-5-5",
        settings=LadderSettings(),         # the shipped ladder; every number can be tuned
        title=title,
        text=full_text,
        min_similarity=0.9,
    )
except EvidenceWeightError as exc:
    cause = exc.cause                      # the step's own ProposalError or Rob2RunError
    if getattr(cause, "retryable", False):
        ...                                # a request failed and a retry may cure it
    raise

if isinstance(weight, NotCovered):
    print("not a parallel-group RCT:", weight.design.design, weight.design.rct_layout)
elif isinstance(weight, NoPrimaryOutcome):
    print("the paper names no primary outcome")
else:
    print("paper weight", weight.paper_weight)   # None when no ladder could be built
    for one in weight.assessed:
        if one.ladder is None:
            print(one.outcome.name, "no ladder:", one.ladder_error)
        else:
            print(one.outcome.name, one.rob2.overall, one.ladder.level, one.ladder.weight)

store(json.dumps(weight.to_dict()))        # and evidence_weight_from_dict later
```

For a trial with one primary outcome, every reply readable the first time, and no step that needs condensing, no second look in D5 and no escalation question, that is seven requests: the design, the outcomes, D1, D2, D3, D4 and D5. A reply that cannot be read is asked once more (when both are refused, the error names each refusal, as `reply 1: …; reply 2: …` where the reasons differ; *0.15.0*, #958), and D5 takes a second look at each other measurement whose result it did not find.

### `assess_unattended`

```python
assess_unattended(
    llm_client: LLMClient,
    model: str,
    *,
    settings: LadderSettings,
    title: str | None,
    text: str | None,
    min_similarity: float,
    stop: threading.Event | Callable[[], bool] | None = None,
    condenser: QueryCondenser | None = None,
    temperature: float = 0.1,
    max_tokens: int = 16384,
    max_retries: int = 3,
    condense_config: ProcessingConfig | None = None,   # max_context_chars defaults to 48,000
    num_ctx: int | None = None,
) -> NotCovered | NoPrimaryOutcome | Assessed
```

- **Every option reaches all three agents** (design, outcomes, RoB 2). One model answers every step.
- **`settings` is required.** The ladder's numbers are the caller's choice, so a stored result records them (below).
- **`max_tokens` defaults to 16,384** for every full-text agent (design, outcome, RoB 2, PRISMA) and *(unreleased, #995)* the Cochrane assessor, since a reasoning model's thinking counts against it. It is a ceiling, not a cost. Clip it to the model's own limit where that is lower. `PicoAgent` keeps 4,096.
- **`min_similarity`, `num_ctx`, `stop`** behave as `PicoAgent`'s. A `min_similarity` outside (0, 1], NaN or a `bool` is refused before any request.

`EvidenceWeight` is the union of the three results:

| Result | When | Holds |
|---|---|---|
| `NotCovered` | The design is not an RCT, or an RCT whose layout is not `parallel`. Only the design was asked (one request, unless it was condensed or re-asked). | `design` |
| `NoPrimaryOutcome` | A parallel-group RCT in which the model found no primary outcome. RoB 2 was not asked. | `design`, `outcomes` (empty, but it may say it was condensed) |
| `Assessed` | A parallel-group RCT taken through every step. | `design`, `outcomes`, `run` (the `Rob2Run`), `assessed` (one `AssessedOutcome` per outcome, in order), `paper_weight`, `condensed`, `ladder_version`, `settings` |

**A failure is never a score.** An `AssessedOutcome` has a `ladder`, or `None` with the reason in `ladder_error`. There is no ladder when the outcome's RoB 2 overall judgement is `None` (a domain or the escalation question failed; the error names which), when its reported result was refused (`result_error`), or when `build_ladder` refused the result. An outcome whose paper reports no effect at all still gets a ladder: it steps down for having no interval. `paper_weight` is the largest weight among the ladders built, `None` when there are none. `condensed` is true when the model saw a digest in any step.

**A stored result is read back exactly or refused.** `to_dict()` writes the wire form Rust's `serde` writes, tagged by `status` (`"not_covered"`, `"no_primary_outcome"` or `"assessed"`). `evidence_weight_from_dict()` reads any of the three back. It raises `ValueError` for an unknown status, a field absent or of the wrong type, a `ladder_version` other than `LADDER_VERSION`, settings that do not validate, outcomes, RoB 2 results and assessed outcomes that do not match one for one, an outcome with both a ladder and a ladder error (or neither), a `no_primary_outcome` or `assessed` result whose design the ladder does not cover, and a `paper_weight` that is not the largest ladder weight. Each part re-checks its own rules as it is read (see each step below), so a stored result whose judgements do not follow from its answers is refused. **Each stored ladder or ladder error is rebuilt from its inputs** *(0.15.0)* (`assess_outcome` over the design's start level, the run's D1, the outcome, its RoB 2 result and the stored settings) and the result is refused unless it matches, so a ladder that contradicts its RoB 2 judgement, its result or its settings, a ladder error where a ladder can be built, and a ladder where none can are all refused, naming `ladder` when the ladder differs and `ladder_error` otherwise (#813). The status is held to what `assess_unattended` writes as well: a `not_covered` design the ladder covers, a `no_primary_outcome` design it does not or one with primary outcomes, and an `assessed` result with none are refused. So are a RoB 2 result named for another outcome, a `condensed` other than what the design, outcome and RoB 2 steps record, and a `paper_weight` that is not a number. `assess_unattended` raises `TypeError` before any request when `settings` is not a `LadderSettings` (Rust's `InvalidSettings`, #818).

`EvidenceWeightError` means a step could not be made at all, and `cause` is that step's own error: a `ProposalError` from the design or outcome step, or a `Rob2RunError` from RoB 2 (a stop, or input refused before any request). Retry only when `cause.retryable` is true; a `ProposalError` carries `status` too, and 401 or 403 means the key. A domain that fails inside RoB 2 is **not** an `EvidenceWeightError`: it is recorded in the run, and the outcome gets no ladder. What no retry can cure (an unknown provider, a missing SDK, a bmlib defect) propagates unwrapped, as from `PicoAgent`.

### The design proposal

```python
DesignAgent(
    llm: LLMClient,
    model: str,
    template_engine: TemplateEngine | None = None,    # unused; accepted as every agent does
    temperature: float = 0.1,
    max_tokens: int = 16384,
    condense_config: ProcessingConfig | None = None,   # max_context_chars defaults to 48,000
    num_ctx: int | None = None,
    stop: threading.Event | Callable[[], bool] | None = None,
    condense_progress: ProgressCallback | None = None,
    condenser: QueryCondenser | None = None,           # defaults to LlmQueryCondenser(self, condense_progress)
    max_retries: int = 3,                              # chat_json's attempts per question
)

propose(title: str | None, text: str | None, *, min_similarity: float) -> DesignProposal
read_design_reply(data: dict, text: str, min_similarity: float) -> DesignProposal
```

The model names the design of the study the paper reports, not of the studies it cites, as one of the labels in `DESIGN_TASK_PROMPT`. For an RCT it also names the layout, an `RctLayout`:

| `RctLayout` | Meaning | Covered by RoB 2's core questions |
|---|---|---|
| `PARALLEL` | Participants randomised individually to parallel groups | Yes (`is_covered()`) |
| `CLUSTER` | Groups of participants randomised | No |
| `CROSSOVER` | Each participant receives the arms in turn | No |
| `OTHER` | Any other randomised layout | No |

`RctLayout` sits beside `StudyDesign`, which is unchanged, so the tiers and their stored values are not moved.

`DesignProposal` carries `design` (a `StudyDesign`, never `UNKNOWN`), `rct_layout` (set exactly when the design is `RCT`), `citations`, `quotes_not_found`, `contradicted` (as PICO's `quotes_contradicted`), `quotes_dropped` (a count), `reasoning`, `condensed` and `prompt_version` (`DESIGN_PROMPT_VERSION`, 1).

**A design is never guessed.** `read_design_reply` refuses a label the study-design lookup does not know (or `unknown`), a missing layout on an RCT, a layout on another design, and a layout that is not one of the four. The agent asks once more, then fails with `UNREADABLE`.

### The primary outcomes

```python
OutcomeAgent(...)   # DesignAgent's arguments

propose(title: str | None, text: str | None, *, min_similarity: float) -> OutcomeProposal
read_outcome_reply(data: dict, text: str, min_similarity: float) -> OutcomeProposal
```

The model lists only the outcomes the paper itself calls primary (co-primary outcomes included), never one it judges important. An empty list is a valid answer. `OutcomeProposal` carries `outcomes`, `condensed` and `prompt_version` (`OUTCOME_PROMPT_VERSION`, 1).

Each `ProposedOutcome` carries `name`, `timepoint` (`None` if the paper does not say), `result`, `result_error`, `citations`, `quotes_not_found`, `contradicted` and `quotes_dropped`. The `result` is a `ReportedResult` (see [the ladder](#the-evidence-ladder)), or `None` when the paper reports no effect estimate.

**A bad result costs only that outcome's result.** The model copies the interval's level as printed, so a level in (1, 100) is read as a percentage (95 is 0.95) and one in (0, 1) as a fraction. A result that cannot be read (a bound printed as "NR", a null estimate, a scale that is neither `ratio` nor `difference`, a level that is neither), a `result` that is not an object, and one that reads but is incoherent (bounds the wrong way round, a ratio at or below 0) leave `result` `None` and give the reason, naming the field, in `result_error`. The outcome itself stays. Only a structural problem refuses the reply: the reply or an outcome not an object, `primary_outcomes` not a list, an outcome with no name or a blank one, a `timepoint` that is not text, or an outcome without a `result` key.

### Proposal failures

Both agents raise `ProposalError`, whose `kind` is a `ProposalErrorKind`:

| Kind | Cause |
|---|---|
| `EMPTY_INPUT` | The text is empty; no request was made |
| `INVALID_SIMILARITY` | `min_similarity` is not a number in (0, 1]; no request was made |
| `REQUEST_FAILED` | A request failed or was refused. `retryable` and `status` are set as on `PicoError` (only this kind carries them) |
| `UNREADABLE` | No reply could be read after the re-ask, a reply was cut at `max_tokens`, or it named something outside the allowed set |
| `CONDENSATION_FAILED` | The paper did not fit and could not be condensed to fit |
| `STOPPED` | The caller's stop was set |

### RoB 2 decision rules

`bmlib.quality.rob2_algorithm` holds the mapping tables of the RoB 2 guidance of 22 August 2019 (the parallel-group tool, effect of assignment) as pure functions, with no model and no wording. `ROB2_ALGORITHM_VERSION` names them.

```python
from bmlib.quality import Answer, Domain, Judgement, applicable_questions, domain_judgement
from bmlib.quality import needs_escalation_decision, overall_judgement

domain_judgement(Domain.D1, {"1.1": Answer.Y, "1.2": Answer.PY, "1.3": Answer.N})
# Judgement.LOW

applicable_questions(Domain.D2, {"2.1": Answer.N, "2.2": Answer.N})
# ['2.1', '2.2', '2.6']: 2.3-2.5 do not apply, and 2.7 waits for 2.6's answer

five = [Judgement.LOW, Judgement.SOME_CONCERNS, Judgement.SOME_CONCERNS, Judgement.LOW, Judgement.LOW]
needs_escalation_decision(five)            # True: none high, two with some concerns
overall_judgement(five, escalate=False)    # Judgement.SOME_CONCERNS
```

| Name | What it is |
|---|---|
| `Answer` | `Y`, `PY`, `PN`, `N`, `NI`. `Answer.parse` ignores case and surrounding space. `"NA"` is not an answer: a question that does not apply is not answered |
| `Judgement` | `LOW`, `SOME_CONCERNS`, `HIGH` (PRISMA's is another type, `PrismaJudgement`) |
| `Domain`, `DOMAINS_ALL` | `D1` to `D5`. `scope()` is a `Scope`: `STUDY` for D1 (randomisation), `OUTCOME` for the rest |
| `Answers` | A mapping from question id (`"2.3"`) to `Answer`; a question not asked is absent |
| `questions(domain)` | The domain's question ids, in order (22 in all) |
| `allowed_answers(question)` | The answers RoB 2 allows for a question, in `Answer`'s order: all five, but 3.2 has no NI. A form offers these; `domain_judgement` refuses any other (`NotAllowed`). An id outside the 22 raises `Rob2Error` (`UnknownQuestion`) |
| `risk_answer(question)` | *(0.15.1)* Which side of a question points to a risk of bias: `Answer.Y` (for Y and PY) or `Answer.N` (for N and PN), as the guidance colours them. An unknown id raises as in `allowed_answers` |
| `applicable_questions(domain, answers)` | The questions to ask, given the answers so far. A question whose prerequisite is unanswered is not listed |
| `domain_judgement(domain, answers)` | The domain's judgement. Answers to questions that do not apply are ignored |
| `needs_escalation_decision(five)` | True when no domain is high and two or more have some concerns: the guidance then leaves the overall judgement to the assessor |
| `overall_judgement(five, escalate=None)` | The overall judgement from the five domain judgements, D1 first. `escalate` decides between some concerns and high when an escalation decision is needed |

**Nothing is defaulted.** A refusal is a `Rob2Error` (a `ValueError`) whose `kind` names it, as Rust's variants do: `MissingAnswer` (an applicable question unanswered; `question`), `UnknownQuestion` (an id outside the domain; `question`), `NotAllowed` (3.2 does not allow NI; `question`, `answer`), `UnreadableAnswer` (`value`) and `EscalationUndecided` (an escalation decision needed and `escalate` is `None`).

### The RoB 2 assessor

```python
Rob2Agent(...)   # DesignAgent's arguments

assess(title: str | None, text: str | None, outcomes: Sequence[ProposedOutcome],
       *, min_similarity: float) -> Rob2Run
```

The model answers RoB 2's signalling questions one domain per call: D1 once for the trial, then D2, D3, D4 and D5 for each outcome in turn, each outcome's name, time point and result in the prompt. The 22 questions are in bmlib's own words (`bmlib.quality.rob2_questions`, `ROB2_PROMPT_VERSION` 5). RoB 2's guidance is CC BY-NC-ND 4.0, so its text is not copied. Each question says when it applies, where in the paper to look, and what counts as each answer.

`read_domain_reply(domain, data, text, min_similarity)` reads one domain's reply:

- An answer is `Y`, `PY`, `PN`, `N` or `NI`, in any case. `NA`, `N/A` and `Not applicable` read as unanswered.
- It first refuses a reply or `answers` that is not an object, and an id that is not one of the domain's questions.
- Which questions apply is then decided from the answers that can be read, before anything else is refused.
- It refuses an applicable question left unanswered (or `NA`), an answer that cannot be read, and an answer the question does not allow. The message names the field (`answers.2.3.answer`).
- Answers to questions that do not apply are left out, readable or not, and their ids listed in `ignored`.
- `domain_judgement` gives the judgement, and every quote is located in the text as passed, never in a digest.

**D5 asks no signalling question.** The model reports facts about the plan behind the outcome instead, each with quotes: a plan cited, dated before or after the data, the measure, time point and analysis fixed in advance, and a switch of the outcome with its reason. It also lists the other measurements of the outcome the paper names, and sets the main analysis against the one reported. A fact counts only when the model claims it, one of its quotes is found in the paper, and the quote can show it (`bmlib.quality.rob2_d5_checks`: a dated plan needs a date or a before-phrase, a switch the language of a change, a measure the outcome's name, a time point a time, and a measure, time point or analysis must be stated as set in advance; *(0.15.0)* a citation mark set against a word, `2019¹²`, reads as spaces and hides nothing, #957). A measurement with no result in the reply gets a second, narrow look. It counts as missing only when neither look finds a passage with a number or a pointer to a figure, table or supplement; a failed look leaves it undecided. Code then answers 5.1 to 5.3 (`rob2_d5_facts.d5_answers`) and RoB 2's rules judge. The assessment keeps the facts in `facts`.

When an outcome needs an escalation decision, one more call asks the model whether the concerns together warrant high risk of bias (`escalation_message`, `read_escalation_reply`).

A `Rob2Run` carries `algorithm_version`, `prompt_version`, `study` (D1) and `outcomes`, one `OutcomeRob2` per outcome in the order given. Each `OutcomeRob2` carries:

- `outcome`, the outcome's name.
- `domains`, D2 to D5 in order. Each is a `DomainResult`: a `DomainAssessment` (`domain`, `answers` by id, each a `MachineAnswer`, `judgement`, `condensed`, `ignored`, and for D5 `facts`) or a `DomainFailed` (`domain`, `reason`, `retryable`, `status`).
- `escalation`, an `Escalation` (`escalate`, `reasoning`), or `None` when none was needed or it could not be had.
- `overall`, the overall judgement (`rob2_overall`), or `None`, "not assessed", when any of D1 to D5 failed or a needed escalation could not be had. It is never guessed.
- `escalation_error`, `escalation_retryable` and `escalation_status`, when the escalation question failed.

`MachineAnswer` carries `answer`, `citations`, `quotes_not_found`, `contradicted`, `quotes_dropped` and `reasoning`. The answer stands even when its quotes are not found.

**A failing domain does not end the run.** A domain whose reply stays unreadable after the re-ask, or whose request or condensation fails, is a `DomainFailed`, logged at WARNING, and the other domains go on. A failed D1 leaves every outcome's `overall` `None`. Only a stop or refused input ends the run, as a `Rob2RunError` whose `kind` is a `Rob2RunErrorKind`: `EMPTY_INPUT`, `NO_OUTCOMES`, `INVALID_SIMILARITY` (all before any request) or `STOPPED`.

**A stored run is re-checked as it is read.** `Rob2Run.from_dict` refuses another `algorithm_version`, a study that is not D1, an escalation given where none is asked, and an `overall` that does not follow from the domains. Reading a `DomainAssessment` back recomputes its judgement from its answers, refuses an answer to a question that does not apply, and for a D5 stored with its facts recomputes the answers from them. `domain_result_from_dict` and `d5_assessment` are in `bmlib.quality.rob2_agent`. `domain_prompt` builds the user turn of D1-D4 (D5's are `facts_prompt` and `second_look_prompt`, in `bmlib.quality.rob2_d5_facts`), and `ROB2_SYSTEM_PROMPT` and `ROB2_DOMAIN_PROMPT` are the fixed text around it.

### RoB 2 a step at a time

`assess` runs the whole plan at once. An app that shows progress, lets the reader stop and resume, or keeps each domain as it arrives drives the same steps itself. `plan_rob2(outcome_count)` lists them, in `assess`'s order: D1 once, then for each outcome D2 to D5 and its escalation. It is empty for no outcomes. A `Rob2Step` has `kind` (`"domain"` or `"escalation"`), `domain` (`None` for an escalation), `outcome` (an index into the outcomes you pass, `None` for D1) and `to_dict()`, whose wire form `tests/fixtures/rob2_steps.json` pins in both languages.

```python
from bmlib.quality import Rob2Digests, combine_outcome, plan_rob2

digests = Rob2Digests()                  # one paper's condensations; a new one condenses again
study, domains = None, {}
for step in plan_rob2(len(outcomes)):
    if step.kind == "domain":
        outcome = None if step.outcome is None else outcomes[step.outcome]
        result = agent.assess_domain(
            step.domain, title, text, outcome, min_similarity=0.9, digests=digests
        )
        if step.outcome is None:
            study = result
        else:
            domains.setdefault(step.outcome, []).append(result)
    else:
        i = step.outcome
        escalation = agent.escalate_outcome(title, outcomes[i], study, domains[i])
        rob2 = combine_outcome(outcomes[i], study, domains[i], escalation)
```

- `assess_domain` makes one domain's requests: more than one when a reply is retried or re-asked, when the paper is condensed first, and for D5 one second look per other measurement that names no result. It returns a `DomainAssessment` or a `DomainFailed`, as `assess` records them. After its input checks and before any request it reads the stop, so a stop set between two calls ends the next as a `Rob2RunError` `STOPPED`; `assess` does the same. A `WRONG_OUTCOME` refusal (before any request) means D1 was given an outcome, or D2-D5 none.
- `escalate_outcome(title, outcome, study, domains)` returns `None` when no question is needed, an `Escalation` the model's answer, or an `EscalationFailed` (`reason`, `retryable`, `status`). `combine_outcome` turns the outcome's four domains and that answer into its `OutcomeRob2`, with `overall` computed exactly as `assess` does. Both refuse a `study` that is not D1, or domains that are not D2, D3, D4, D5 in order (`ValueError`), before any request. **Run the escalation step again whenever its outcome's D1 or any of its D2-D5 is run again**: it sends no request when the question is not needed, and an escalation kept from the earlier domains may no longer fit the new ones. `combine_outcome` refuses a stale one (`ValueError`) only where the need for the question has changed: an answer or a failure where the domains do not call for the question, or `None` where they do. Where both sets call for it, it cannot tell, so the caller runs the escalation again. `escalate_outcome` also checks the model's provider before anything else, so an unknown one raises `ValueError`, even where no question is needed, rather than coming back as an `EscalationFailed`.
- `assess_outcome(start, study, outcome, rob2, settings)` (`bmlib.quality.evidence_weight`) is the step after `combine_outcome`: the outcome's `AssessedOutcome`, with its ladder or the reason there is none, exactly as `assess_unattended` builds it. `start` is `covered_start(design)` (`bmlib.quality.evidence_weight`), the rule `assess_unattended` returns `NotCovered` on: it is `None` for a design with no `start_level`, and for a randomised trial whose layout is not parallel-group, and then no outcome is asked for and no RoB 2 step is run. Do not pass `start_level(design.design)`: it reads the study design alone, so it starts a cluster or crossover trial at `HIGH`, and an `assessed` result built from it is refused by `evidence_weight_from_dict` (#896). The paper's weight is `paper_weight` of the ladders built.
- A failed second look in D5 keeps `second_look_error` with `second_look_retryable` and `second_look_status` (written as `second_look_status_code`) on its `OtherMeasurement`, as a `DomainFailed` does, so the caller can back off on a passing failure and stop on a refused key (401, 403). Facts stored before those two fields read as not retryable and with no status.
- When a second look's reply is read, its quotes not found, contradicted or unusable are added to its `OtherMeasurement`'s `quotes_not_found`, `contradicted` and `quotes_dropped`, after the first look's (#956). A reply is read when it says `found: true` and at least one of its quotes is found, or says `found: false` and none of its quotes is found. A `found: true` reply with no quote found is asked for again, and so is a `found: false` reply with a quote that is found in the paper *(0.15.0, #960)*: it contradicts itself, and the flag alone would make a measurement missing that the paper may report. When both replies are refused the measurement is undecided, and `second_look_error` names each reply's quotes and why (`reply 1: …; reply 2: …`; two replies refused for the same reason name it once, #958). A refused reply's quotes are not added to the measurement's lists. They are named in that error; where the next reply is read, or the next request fails, they are in the WARNING only (#958).
- The `Rob2Digests` is the caller's to keep for one paper within one process, so later steps reuse its condensations. A failed condensation is not kept, so retrying the step condenses again (inside `assess` it is kept for the run). Given another text or condensation budget, the digests start again. They are not stored, so a Continue from storage condenses again.
- `Rob2Step.to_dict()` and `Rob2Step.from_dict(data)` store and read a step. Constructing or reading a step no plan holds (D1 with an outcome, D2-D5 without one, an escalation with a domain) raises `ValueError`.
- Size the paper to the window before a step with `design_prompt_chars()`, `outcome_prompt_chars()` and `domain_prompt_chars(domain, outcome)`: the characters of the longest prompt the step sends without the title and paper, counted as `part_prompt_chars` counts (a retry's correction note included). `domain_prompt_chars` raises `ValueError` for a wrong outcome. D5's measure leaves out a second look's measurement label and named passages, which vary with the paper's reply.

### The evidence ladder

```python
start_level(design: StudyDesign) -> Level | None
build_ladder(start: Level, rob_overall: Judgement, result: ReportedResult | None,
             settings: LadderSettings) -> EvidenceLadder
paper_weight(ladders: list[EvidenceLadder]) -> float | None
```

Pure functions, no model (`bmlib.quality.evidence_ladder`, `LADDER_VERSION` `"ladder/1"`). `start_level` is `Level.HIGH` for an RCT and `None` (not covered) for every other design; it does not look at a trial's layout, which `covered_start(design)` does. `Level` is `HIGH`, `MODERATE`, `LOW` or `VERY_LOW`.

`build_ladder` takes these steps down:

| Step (`LadderReason.kind`) | When | Levels (`LadderSettings`, default) |
|---|---|---|
| `risk_of_bias` | Always, for the RoB 2 overall judgement | 0 for low, `some_concerns_steps` (1), `high_steps` (2) |
| `no_interval` | No result, or no interval | `no_interval_steps` (1) |
| `crosses_no_effect` | The interval includes no effect (1.0 on a ratio, 0.0 on a difference) | `crosses_no_effect_steps` (1) |
| `small_trial` | Fewer analysed than `small_trial_n` (400) | `small_trial_steps` (1) |
| `sample_size_unknown` | The number analysed is not reported | 0: shown, costs nothing |

The imprecision steps together cost at most `max_imprecision_steps` (2), the cap trimming the last steps first, and the level never drops below `VERY_LOW`. The end level's table weight is the number: `weight_high` 1.0, `weight_moderate` 0.7, `weight_low` 0.4, `weight_very_low` 0.1.

```python
from bmlib.quality import EffectScale, Judgement, LadderSettings, Level, ReportedResult, build_ladder

result = ReportedResult("mean difference", EffectScale.DIFFERENCE, -1.2,
                        ci_low=-3.0, ci_high=0.6, ci_level=0.95, n_analysed=150)
ladder = build_ladder(Level.HIGH, Judgement.SOME_CONCERNS, result, LadderSettings())
ladder.level, ladder.weight
# (Level.VERY_LOW, 0.1): some concerns 1, crosses no effect 1, small trial 1
```

`EvidenceLadder` carries `start`, `steps` (each a `LadderStep`: `reason`, `levels`), `level` and `weight`. `to_wire()` and `EvidenceLadder.from_wire()` are its wire form; `from_wire()` alone does not re-derive its steps (`evidence_weight_from_dict()` does).

`ReportedResult` carries `measure` (free text), `scale` (an `EffectScale`: `RATIO` or `DIFFERENCE`), `estimate`, and optionally `ci_low`, `ci_high`, `ci_level` (a fraction) and `n_analysed`. **An incoherent result is refused, never repaired**: `validate()`, which `build_ladder` calls, raises `ValueError` naming the field for bounds given alone, a number that is not finite, `ci_low <= estimate <= ci_high` not holding, a ratio value at or below 0, a `ci_level` outside (0, 1), or an `n_analysed` that is not a whole number fitting 32 bits.

`LadderSettings` is frozen and checked on construction, with Rust's messages: step counts fit 8 bits, `small_trial_n` 32 bits, each weight is a finite number from 0 to 1, and the weights do not increase down the ladder. `settings_to_wire` and `settings_from_wire` (in `bmlib.quality.evidence_ladder`) are its wire form; reading defaults an absent field and refuses an unknown one. **`small_trial_n` is GRADE's rule-of-thumb optimal information size, a default to tune, not a measurement.**

### Long papers

Nothing is truncated. Each of the three agents condenses a paper over `condense_config.max_context_chars` by the verbatim-passage map-reduce `PicoAgent` uses, gathering what its own question needs: `DESIGN_CONDENSE_QUERY`, `OUTCOME_CONDENSE_QUERY`, and one query per RoB 2 domain (condensed once per domain per `Rob2Digests`, one per `assess`). Quotes are always located in the original text. Each result says whether the model saw a digest (`condensed`), and `Assessed.condensed` is true when any step did. *(0.15.0, #906)* A digest that lost part of the paper is refused, because these results cannot say so: the condensation ends at its first failed batch and the step fails as that request (`REQUEST_FAILED`, with `retryable` and `status`), and a digest that still comes back `partial` is `CONDENSATION_FAILED`. Neither is kept in a `Rob2Digests`, so a retry condenses again.

The condenser is a seam. `QueryCondenser` is a protocol with one method, `condense(query, text, label, config, *, stage)`, returning `(digest, notes, status)`. `LlmQueryCondenser(agent, progress=None)` is the default, the map-reduce over the agent's own model, stop and `num_ctx`. Pass your own as `condenser=`, to `assess_unattended` or to any agent, for a cheaper model or a cached digest. *(0.15.0, #922)* What your condenser returns is checked as the default's is, after stripping: a failed run, an empty digest and a digest over `max_context_chars` fail the step `CONDENSATION_FAILED` (a RoB 2 domain comes back `DomainFailed`), except that a transparency `recheck` reads an empty digest `not_reported` when the run neither failed nor lost a batch.

### The Rust port

`bmlib::quality::evidence_weight::assess_unattended` is the same flow, its prompts byte-identical. `assess_unattended` takes one `AgentOptions` (whose `Default` is the agents' own) for every step, where the agents themselves take builders, and `num_ctx` belongs to the chat. Where Python raises `ValueError`, Rust returns an error variant; the wire forms are the same key for key, and `EvidenceWeight::from_json` refuses what `evidence_weight_from_dict` refuses. See the [Rust manual](../../rust/bmlib/docs/manual/quality.md#evidence-weight). Contracts hold the two languages together: `tests/fixtures/rob2_algorithm.json`, `evidence_ladder.json`, `design_replies.json`, `outcome_replies.json`, `rob2_replies.json`, `rob2_run.json`, `rob2_d5_checks.json`, `rob2_d5_facts.json` and `evidence_weight.json`.

A reviewer's appraisals and the machine runs paired with them travel as one file, read and written by `bmlib.quality.appraisal_file` in both languages: see [the appraisal file](appraisal_file.md). How far the raters in such files agree is `bmlib.quality.agreement` *(0.15.1)*: see [agreement](agreement.md).

## Cochrane Formatters

`bmlib.quality.cochrane_formatter` renders `cochrane_models` objects as Cochrane Handbook tables. Module-level functions only, no classes. **None are re-exported from `bmlib.quality`** — import from the submodule.

| Function | Returns |
|----------|---------|
| `format_study_characteristics_markdown(study_chars: CochraneStudyCharacteristics) -> str` | The two-column *Study characteristics* table, headed by `### {study_id}`. |
| `format_risk_of_bias_markdown(rob: CochraneRiskOfBias) -> str` | The three-column *Risk of bias* table (Bias / Authors' judgement / Support for judgement). |
| `format_complete_assessment_markdown(assessment: CochraneStudyAssessment) -> str` | Characteristics + risk of bias, plus an *Assessment Summary* block when a score, a confidence or an evidence level is set (*0.11.0*: a confidence set on its own used to leave the block out, #312), and a *Notes* block when `assessment_notes` is non-empty. |
| `format_multiple_assessments_markdown(assessments: list[CochraneStudyAssessment], title: str = "Characteristics of included studies") -> str` | One `## {title}` document, each assessment separated by a `---` rule. |
| `format_risk_of_bias_summary_markdown(assessments: list[CochraneStudyAssessment]) -> str` | A cross-study matrix (domains × studies) using `+` (low), `-` (high), `?` (unclear), with a legend. Returns `"No assessments to summarize."` for an empty list. |
| `format_study_characteristics_html(study_chars) -> str` | The same table as HTML. Values are HTML-escaped and newlines become `<br>`. |
| `format_risk_of_bias_html(rob) -> str` | The RoB table as HTML, with per-cell classes `judgement-low` / `judgement-high` / `judgement-unclear`. |
| `get_cochrane_css() -> str` | The `COCHRANE_CSS` stylesheet (a complete `<style>` element) for the HTML output. |

Markdown formatting tokens are exposed as `MD_BOLD_START`, `MD_BOLD_END`, `MD_ITALIC_START`, `MD_ITALIC_END`.

`format_risk_of_bias_summary_markdown()` transposes `to_list()` across assessments with `zip(..., strict=True)`, so every assessment must carry all nine domains — which `CochraneRiskOfBias` guarantees by construction.

**Example — build an assessment and render it:**

```python
from bmlib.quality import (
    CochraneInterventions,
    CochraneNotes,
    CochraneOutcomes,
    CochraneParticipants,
    CochraneStudyAssessment,
    CochraneStudyCharacteristics,
    RiskOfBiasItem,
    create_default_cochrane_risk_of_bias,
)
from bmlib.quality.cochrane_formatter import (
    format_complete_assessment_markdown,
    format_risk_of_bias_summary_markdown,
)
from bmlib.quality.cochrane_models import ROB_JUDGEMENT_LOW

characteristics = CochraneStudyCharacteristics(
    study_id="Andrei 2011",
    methods="Randomised controlled trial, parallel groups, 12-month follow-up",
    participants=CochraneParticipants(
        setting="Three university hospitals, Romania",
        population="Adults aged 65+ admitted with acute heart failure",
        total_participants=240,
        group_sizes={"intervention": 120, "control": 120},
        baseline_characteristics_reported=True,
    ),
    interventions=CochraneInterventions(
        description="Nurse-led hospital-at-home programme versus usual inpatient care",
        duration="30 days",
    ),
    outcomes=CochraneOutcomes(
        description="All-cause mortality, readmission, cost per patient",
        primary_outcomes=["All-cause mortality at 12 months"],
    ),
    notes=CochraneNotes(
        follow_up_periods=["6 months", "12 months"],
        funding_source="University research grant",
        trial_registration="NCT01234567",
    ),
    pmid="21234567",
)

# Start from all-unclear, then overwrite the domains you can judge.
rob = create_default_cochrane_risk_of_bias()
rob.random_sequence_generation = RiskOfBiasItem(
    domain="Random sequence generation",
    bias_type="selection bias",
    judgement=ROB_JUDGEMENT_LOW,
    support_for_judgement="Computer-generated randomisation sequence.",
)

assessment = CochraneStudyAssessment(
    study_characteristics=characteristics,
    risk_of_bias=rob,
    overall_quality_score=7.5,
    overall_confidence=0.8,
    evidence_level="Level 2 (moderate-high)",
    assessment_notes=["Allocation concealment not described."],
)

print(format_complete_assessment_markdown(assessment))
print(rob.get_summary_counts())          # {'Low risk': 1, 'High risk': 0, 'Unclear risk': 8}
print(format_risk_of_bias_summary_markdown([assessment]))
```

The `format_complete_assessment_markdown()` output begins:

```markdown
### Andrei 2011

*Study characteristics*

| **Characteristic** | **Description** |
|---|---|
| Methods | Randomised controlled trial, parallel groups, 12-month follow-up |
| Participants | Setting: Three university hospitals, Romania |
| | Adults aged 65+ admitted with acute heart failure |
| | N=240 (intervention: 120, control: 120) |
| Interventions | Nurse-led hospital-at-home programme versus usual inpatient care |
| Outcomes | All-cause mortality, readmission, cost per patient |
| Notes | Follow-up at 6 months, 12 months |
| | Funding: University research grant |
| | Trial registration: NCT01234567 |
```

For HTML output, emit `get_cochrane_css()` once per page and then the table fragments:

```python
from bmlib.quality.cochrane_formatter import (
    format_risk_of_bias_html,
    format_study_characteristics_html,
    get_cochrane_css,
)

page = "\n".join([
    get_cochrane_css(),
    format_study_characteristics_html(assessment.study_characteristics),
    format_risk_of_bias_html(assessment.risk_of_bias),
])
```

---

## Rule-Based Extractors

`bmlib.quality.extractors` provides stateless, **LLM-free** pure functions that estimate study characteristics with keyword and regex heuristics. They cost nothing and need no network access.

> **Standalone.** No tier calls these, and their output is a [`DimensionScore`](#dimensionscore), not a `QualityAssessment` — there is no conversion between the two. Use them as your own pre-filter or offline fallback.

### Input Shape

Every extractor takes a `document` dict. Three keys are recognised — `full_text`, `abstract`, `methods_text` — and all are optional.

```python
def prepare_extractor_search_text(document: dict[str, Any]) -> str
```

Returns `full_text` when it is present and longer than the abstract; otherwise `f"{abstract} {methods_text}"`.

### Study Type Detection

```python
def extract_study_type(
    document: dict[str, Any],
    keywords_config: dict[str, list[str]] | None = None,
    hierarchy_config: dict[str, float] | None = None,
    priority_order: list[str] | None = None,
    exclusions_config: dict[str, list[str]] | None = None,
    patterns_config: dict[str, list[str]] | None = None,
) -> DimensionScore
```

Tries each study type in `STUDY_TYPE_PRIORITY` order and returns on the first keyword or pattern match that survives exclusion checking. Keywords match whole words with an optional trailing plural `"s"`, so `"case report"` matches `"case reports"` but `"RCT"` does not match `"infarct"`. *(0.11.0)* The `rct` keywords are the exception (`SINGULAR_ONLY_STUDY_TYPES`): a paper names its own design in the singular, and *"randomized controlled trials"* or *"RCTs"* name other papers' trials, which is how a review pooling RCTs read as one (#367). Every occurrence of a keyword is tried, so one excluded mention does not suppress a later clean one.

*(0.11.0)* **A type also matches its `STUDY_TYPE_PATTERNS`** (`patterns_config`; pass `{}` for keywords alone), tried after its keywords. `rct`'s read an RCT the way its abstract describes itself (#367):

- A design name: *"randomized"*, then any run of the words a trial describes itself with, then a singular *"trial"*, *"study"*, *"design"* or *"experiment"* (*"a randomized, double-blind, placebo-controlled, parallel-group study"*, *"a randomized control trial"*).
- An allocation: *"patients were randomized to"*, *"were randomly allocated"*, *"we randomized"*, *"randomized 1:1"*, *"trial randomized 360 patients"*, *"assigned randomly"*. Each but *"we randomized"* is refused when the word before its verb is not a participant (*"the order of the items was randomized"*, *"the samples were randomized into two batches"*). Each is refused when the split is a model's: a training word and a validation word in either order, the second ending the phrase, or one split word naming a set, cohort or data (*"divided into training and validation sets"*, *"into test and training groups"*, *"into a training set"*). One split word alone is an arm (*"randomized to training or control"*), and so is a training arm whose participants are tested later (*"randomized to cognitive training or control, with testing at baseline"*). *"Randomly selected"* is sampling and never counts. The older keyword *"randomly assigned"* reads any subject.

*(0.12.0)* `systematic_review` has two, which read a review by how it searched (#453): a search of a named bibliographic database with no full stop or semicolon between the two, within 60 characters, or 80 before *"was/were searched"* (*"we searched PubMed, Embase and CINAHL"*, *"a search of MEDLINE"*, *"MEDLINE and Embase were searched"*), beside the keywords *"systematically searched"*, *"systematically reviewed"*, *"systematic search"* and *"systematic literature search"*. A `systematic_review` match is refused after *"non-systematic"* (also spelled *"nonsystematic"* and *"non systematic"*), *"not systematic"* or a trial's *"Evidence before this study"* panel; *"no systematic"* is deliberately not an exclusion, since a review's motivation says *"no systematic review has been undertaken"*. On the sampler's random draw, PubMed reviews read `unknown` go from 403 to 220 of 1,771 and those read `rct` from 51 to 27, for 1 non-review abstract (a case report) and 2 Network Meta-Analyses, a type the labels did not then name (their bare `Review` reads `review_only` since #540). In full text, 66 of 7,410 served articles move, and 35 of the 65 that become `systematic_review` carry no sign of being a review: a database search in the methods, a cited paper that *"systematically reviewed"*, a *"systematic search"* of something else (#454). A narrative review is rarely misread: on a displaced draw of 900 PubMed `Review` abstracts, of the 760 carrying `Review` and no more specific type the new wording moves 7, all to `systematic_review`, of which 1 or 2 are misreads (#540). The plural *"meta-analyses"* is deliberately not a keyword. See `docs/DECISIONS.md`.

On the extractor sampler's random draw, the patterns and the singular rule take RCT recall from 348 to 762 of 1,056 abstracts. Of all `rct` results, the share that are PubMed RCTs rises from 57% to 82%. In full text, any match anywhere in the article counts, so a trial the paper only cites can decide its type (#454). See `docs/DECISIONS.md`.

**The first type with any surviving match wins.** A lower-priority type is never consulted once a higher one has matched. So the paper's own clean description of its design loses to any unexcluded mention of a higher-priority type, including a contrastive one (*"In contrast to quasi-experimental designs, this randomized controlled trial …"* classifies as `quasi_experimental`). That shape measured 0 of 914 RCT abstracts, and reordering the priority cost more than it recovered. See `docs/DECISIONS.md` (#298). The commoner way an RCT was missed was recall: 584 of those 914 abstracts matched no keyword at all (#367, answered by the patterns above).

`quasi_experimental` is checked **before** `rct` so that "non-randomized trial" is not captured by the RCT keyword "randomized trial". `STUDY_TYPE_EXCLUSIONS` provides a second guard. For `rct`, patterns such as `"non-randomized"`, `"not randomised"` and `"quasi-experimental"` (and *(0.11.0)* `"non-random"`, `"not random"` and the named non-random designs `"non random"`, `"quasi-random"` and `"pseudo-randomi…"`) reject the keyword or pattern match when they appear in the window running from `EXCLUSION_CONTEXT_WINDOW` (50) characters before the match through the match's end. The window includes the keyword because `"randomized controlled trial"` is found *inside* `"non-randomized controlled trial"`.

When nothing matches, the result is a `DimensionScore` of `5.0` with a detail whose `extracted_value` is `"unknown"`.

> **The extracted study type is not a `StudyDesign`.** `extract_study_type()` returns raw strings from its own vocabulary, three of which — `"quasi_experimental"`, `"pilot_feasibility"`, `"interventional_single_arm"` — have **no** corresponding `StudyDesign` member. There is no 1:1 mapping, and `STUDY_DESIGN_MAPPING` will resolve those three to `StudyDesign.UNKNOWN`. Handle them explicitly if you need to bridge to the tiered pipeline's vocabulary.

**Configuration constants** (all but `SINGULAR_ONLY_STUDY_TYPES` overridable via the keyword arguments):

| Constant | Description |
|----------|-------------|
| `STUDY_TYPE_PRIORITY` | 12 study types in resolution order, highest evidence first. |
| `DEFAULT_STUDY_TYPE_KEYWORDS` | `dict[str, list[str]]` of trigger phrases per study type. |
| `STUDY_TYPE_PATTERNS` | *(0.11.0)* `dict[str, list[str]]` of lowercase regular expressions per study type, tried after its keywords (`rct`, and *(0.12.0)* `systematic_review`). |
| `SINGULAR_ONLY_STUDY_TYPES` | *(0.11.0)* Study types whose keywords do not match a plural (`{"rct"}`). Not overridable by argument. |
| `STUDY_TYPE_EXCLUSIONS` | Patterns that invalidate a match (`rct`, and *(0.12.0)* `systematic_review`). |
| `EXCLUSION_CONTEXT_WINDOW` | `50` — characters before a keyword searched for exclusions. |
| `DEFAULT_STUDY_TYPE_HIERARCHY` | 15 study types → scores 0–10. Includes `scoping_review`, `narrative_review`, and `expert_opinion`, which have no keywords and so are only reachable via a custom `keywords_config`. |

### Sample Size Extraction

```python
def extract_sample_size_dimension(
    document: dict[str, Any],
    scoring_config: dict[str, float] | None = None,
) -> DimensionScore
```

Default `scoring_config`:

```python
{"log_multiplier": 2.0, "power_calculation_bonus": 2.0, "ci_reported_bonus": 0.5}
```

Scores `log10(n) * log_multiplier`, then adds the power-calculation and confidence-interval bonuses where those signals are present. The running score is capped at `10.0` after each bonus. When no sample size is found, the score is `0.0` and the single detail has `extracted_value="not_found"`. *(0.11.0)* Each bonus detail records the mention that earned it as `evidence_text`, in the document's own case.

*(0.11.0)* **What earns each bonus** (#297, measured on 5,976 abstracts and 7,410 full texts; `docs/DECISIONS.md` has the figures, and `scripts/sample_extractor_signals.py` measures both populations — the abstracts as a seeded random draw, the audit's own relevance page only with `--draw relevance` — #368):

- **Power** needs the study's own calculation, not a mention of power. A phrase naming the calculation counts (`POWER_CALCULATION_KEYWORDS`: `"power calculation"`, `"power analysis"`, `"power analyses"`, `"sample size calculation"`, `"calculated sample size"`, each space matching any whitespace). Each keyword also matches its plural. So do `POWER_CALCULATION_PATTERNS` (`G*Power`, "the sample size was calculated") and a power stated as a quantity from 50% up to, not including, 100% (`QUANTIFIED_POWER_PATTERN`: "80% power", "a statistical power of 80 %", "power of 0.80"). Bare "statistical power" and "power to detect" do not count: in the draw most such mentions *discussed* power ("low statistical power"). A power after "predictive", "diagnostic", "explanatory", "discriminative" or "prognostic" is a test's, and a fraction followed by watts ("0.6 mW") a laser's, so neither counts. A table's "Power 91.82%" still does, since nothing in the text says it is not a study's.
- **CI** needs a confidence interval, not the letters. "Confidence interval(s)" counts, and so does `CI`/`CIs` after a percentage ("95% CI", "95% ci", full-width "95％CI"), before an interval or a percentage ("CI 1.1-2.0", "CI 0.566; 0.807", "CI<sub>95%</sub>", bmlib's own Markdown "CI~95%~", a tag-stripped "CI95%", "CI-95%") or beside a bound ("Lower CI"). A decimal pair in brackets or a parenthesised decimal range also counts. A number alone is not an interval, so "CI-994" (a drug) and "CI of 2.4 L/min" (a cardiac index) do not count, nor does a bare "cardiac index (CI)". Away from a percentage the token is case-sensitive, which keeps "cis-9" and "Ci/mmol" out.
- **A denied mention earns nothing.** A mention is refused where a negation stands at most three words before it ("no formal power calculation", "did not report 95% confidence intervals"), or a negated verb of reporting follows it ("confidence intervals were not reported", "Power calculation: not performed", "a power of 80% was not achieved"). Only words or a percentage may stand between; a blank line (on either side) or a preposition such as "between" or "as" ends the reach, so "no overlap between the 95% CI" is not a denial, and neither is "not only". Punctuation ends it too, so a CI after "no significant difference (OR 1.2," still earns the bonus. A CI stated with its interval is never denied: "No adverse events 95% CI 0.1-0.4" is a table row's label beside a reported interval. One denied mention never cancels a later credited one.
- *(0.15.0)* **A citation mark hides nothing** (#957). A text read from JATS or HTML prints a `<sup>` of digits in Unicode's characters (`trial¹²`), which are word characters, so a mark set against a phrase hid it from every signal, the study type included. A run of raised digits that no letter, digit or underscore follows now reads as spaces: `"randomized controlled trial¹² in adults"` is an RCT, `"80% power¹² to detect"` a power calculation, and `"power calculation¹² was not performed"` is denied. The evidence a signal records is the text's own, marks included. Left as they were: a raised digit before a letter (the mass number of `¹⁵N`), a lowered digit (`N₅₀`, `H₂O`, `n₁`), which is part of its symbol, and any other number outside ASCII (`①`, `½`). A mark *inside* a study-type keyword still hides it (`"randomized¹ controlled trial"`): a keyword's words are one space apart.

### Helper Functions

| Function | Description |
|----------|-------------|
| `find_sample_size(text, min_n=5, max_n=1_000_000) -> int \| None` | Runs the eight `SAMPLE_SIZE_PATTERNS` case-insensitively and returns the **largest** match within bounds, or `None`. *(0.11.0)* A count grouped by a comma or a space (ASCII, no-break, thin, narrow no-break, punctuation or hair) is read whole (`"12,345"`, `"20 882"`). A digit run inside a larger number is never a count, so `"2.9 patients"` gives nothing rather than 9, and a grouped count over `max_n` is out of bounds rather than its last group. A comma not followed by three digits ends a count (`"n=120,45% female"` reads 120), while a comma or period after a word is prose punctuation (`"Of these,120 patients"` reads 120). `n =` must be a whole word, so `"mean = 118"` is not a sample size (#294). *(0.15.0)* A count with a footnote or citation mark on it is a count (`"N = 1,457¹"`), and a `10` with a raised digit or sign on it is a power of ten and none (`"n = 10³ cells"`, `"N = 10⁶ cycles"`; #957). |
| `calculate_sample_size_score(n, log_multiplier=2.0) -> float` | `log10(n) * log_multiplier`, clamped to 0–10. Returns `0.0` for `n <= 0`. |
| `has_power_calculation(text) -> bool` | *(0.11.0)* Whether the text reports the study's own power calculation: see *What earns each bonus* above. |
| `find_power_calc_context(text) -> str` | *(0.11.0)* Snippet around the mention `has_power_calculation` credits, or `""`. |
| `has_ci_reporting(text) -> bool` | *(0.11.0)* Tests `CI_PATTERNS`, refusing a denied mention. The bare bracket/range forms require decimal points, so citation markers like `[12, 15]` and year ranges like `(2010-2015)` do not count. |
| `find_ci_context(text) -> str` | *(0.11.0)* Snippet around the mention `has_ci_reporting` credits, or `""`. |
| `is_denied(text, start, end) -> bool` | *(0.11.0)* Whether a denial governs the mention at `text[start:end]`: the rule both bonuses use. |
| `has_exclusion_pattern(text, keyword, exclusion_patterns, context_window=EXCLUSION_CONTEXT_WINDOW, keyword_pos=None) -> bool` | Whether an exclusion pattern appears just before `keyword`. Checks the first occurrence unless `keyword_pos` is given. |
| `extract_text_context(text, keyword, context_chars=50, keyword_pos=None) -> str` | Snippet around an occurrence, with ellipses where truncated. Returns `""` if absent. |
| `get_extracted_sample_size(dimension_score) -> int \| None` | Reads the numeric `n` back out of a sample-size `DimensionScore` (first detail only). |
| `get_extracted_study_type(dimension_score) -> str \| None` | Reads the study-type string back out of a study-design `DimensionScore` (first detail only). |

**Example — extract both dimensions with the audit trail:**

```python
from bmlib.quality import extract_sample_size_dimension, extract_study_type
from bmlib.quality.extractors import get_extracted_sample_size, get_extracted_study_type

document = {
    "abstract": (
        "In this randomized controlled trial we enrolled 450 patients with "
        "type 2 diabetes. A power calculation indicated 400 participants were "
        "required. The hazard ratio was 0.72 (95% CI 0.55-0.94)."
    ),
}

design = extract_study_type(document)
print(design.dimension_name, design.score)      # study_design 8.0
print(get_extracted_study_type(design))         # rct

size = extract_sample_size_dimension(document)
print(size.dimension_name, round(size.score, 2))  # sample_size 7.81
print(get_extracted_sample_size(size))            # 450

for detail in size.details:
    print(f"{detail.component}: {detail.extracted_value} "
          f"(+{detail.score_contribution}) — {detail.reasoning}")
# extracted_n: 450 (+5.306425027550687) — Log10(450) * 2.0 = 5.31
# power_calculation: yes (+2.0) — Power calculation mentioned, bonus +2.0
# ci_reporting: yes (+0.5) — Confidence intervals reported, bonus +0.5
```

Exclusion guarding in action:

```python
>>> get_extracted_study_type(extract_study_type({"abstract": "A non-randomized trial of X"}))
'quasi_experimental'
```

---

## Scoring Models

`bmlib.quality.scoring_models` holds the audit-trail dataclasses that the extractors populate. There are no enums — the dimension vocabulary is a set of string constants.

> **Standalone.** `QualityAssessment` does not carry `DimensionScore` objects, and nothing converts between them.

### Dimension Constants

```python
DIMENSION_STUDY_DESIGN = "study_design"
DIMENSION_SAMPLE_SIZE = "sample_size"
DIMENSION_METHODOLOGICAL_QUALITY = "methodological_quality"
DIMENSION_RISK_OF_BIAS = "risk_of_bias"
DIMENSION_REPLICATION_STATUS = "replication_status"

ALL_DIMENSIONS = [...]  # the five above, in that order
```

Only the first two are produced by the shipped extractors; the other three are reserved for callers implementing their own dimensions. None of these constants are re-exported from `bmlib.quality`.

### `AssessmentDetail`

One audit-trail entry for a scored component.

```python
@dataclass
class AssessmentDetail:
    dimension: str                    # e.g. "sample_size"
    component: str                    # e.g. "power_calculation"
    extracted_value: str | None       # e.g. "450"
    score_contribution: float         # points contributed
    evidence_text: str | None = None  # excerpt from the paper
    reasoning: str | None = None      # explanation for the score
```

| Method | Description |
|--------|-------------|
| `to_dict() -> dict[str, Any]` | Serialise all six fields. |
| `from_dict(data: dict) -> AssessmentDetail` | Deserialise. `dimension`, `component`, and `score_contribution` are required keys. |

Note that `extracted_value` is a `str | None`: numeric values are stored as strings (hence `get_extracted_sample_size()` converting back with `.isdigit()`).

### `DimensionScore`

One dimension's score plus its contributing entries.

```python
@dataclass
class DimensionScore:
    dimension_name: str
    score: float                                    # typically 0–10
    details: list[AssessmentDetail] = field(default_factory=list)
```

| Method | Description |
|--------|-------------|
| `add_detail(component, value, contribution, evidence=None, reasoning=None) -> None` | Append an `AssessmentDetail`, stamping `dimension` from `dimension_name`. Does **not** modify `score` — adjust it yourself. |
| `to_dict() -> dict[str, Any]` | Serialise, including all details. |
| `from_dict(data: dict) -> DimensionScore` | Deserialise; `details` defaults to `[]` when absent. |

**Example — a custom dimension with a round-trip:**

```python
from bmlib.quality import DimensionScore
from bmlib.quality.scoring_models import DIMENSION_RISK_OF_BIAS

dimension = DimensionScore(dimension_name=DIMENSION_RISK_OF_BIAS, score=0.0)
dimension.add_detail(
    component="allocation_concealment",
    value="described",
    contribution=3.0,
    evidence="sealed opaque envelopes were used",
    reasoning="Adequate concealment described",
)
dimension.score += 3.0

restored = DimensionScore.from_dict(dimension.to_dict())
assert restored == dimension
```
