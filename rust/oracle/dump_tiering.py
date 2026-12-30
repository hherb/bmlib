#!/usr/bin/env python3
"""Dump bmlib's Tier 1 tables and tiering rule, for the Rust port.

The tables are read out of the module rather than retyped, so the port's
transcription cannot silently drift: every key, every design and the priority
order are compared as data.
"""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace

from _oracle import logged

from bmlib.quality.cochrane_models import (
    CochraneStudyAssessment,
    create_default_cochrane_risk_of_bias,
)
from bmlib.quality.data_models import QualityAssessment, QualityFilter, StudyDesign
from bmlib.quality.manager import METADATA_ACCEPTANCE_THRESHOLD, QualityManager
from bmlib.quality.metadata_filter import (
    METADATA_HIGH_CONFIDENCE,
    PUBMED_TYPE_TO_DESIGN,
    TYPE_PRIORITY,
    _normalize_type,
    classify_from_metadata,
)


def render(assessment: QualityAssessment) -> dict:
    return {
        "study_design": assessment.study_design.name,
        "quality_tier": assessment.quality_tier.value,
        "quality_score": assessment.quality_score,
        "confidence": assessment.confidence,
        "assessment_tier": assessment.assessment_tier,
        "extraction_method": assessment.extraction_method,
        "is_randomized": assessment.is_randomized,
    }


def tier(spec):
    """A scripted tier's answer: Python's failure sentinel plus what the case names."""
    answer = QualityAssessment.unclassified()
    for name, value in (spec or {}).items():
        setattr(answer, name, StudyDesign(value) if name == "study_design" else value)
    return answer


def assess(a):
    """The whole pipeline, each deeper tier answering what the case scripts."""
    cochrane = None
    if a.get("cochrane_study_id") is not None:
        cochrane = CochraneStudyAssessment.from_dict(
            {
                "study_characteristics": {"study_id": a["cochrane_study_id"]},
                "risk_of_bias": create_default_cochrane_risk_of_bias().to_dict(),
            }
        )
    manager = QualityManager.__new__(QualityManager)
    manager.classifier = SimpleNamespace(classify=lambda title, abstract: tier(a.get("tier2")))
    manager.assessor = SimpleNamespace(assess=lambda title, abstract: tier(a.get("tier3")))
    manager.cochrane = SimpleNamespace(assess=lambda title, text: cochrane)
    return manager.assess(
        a["title"],
        "abstract",
        publication_types=a["publication_types"],
        filter_settings=QualityFilter(**a["filter"]),
    )


def run(case):
    fn = case["fn"]
    a = case.get("args", {})
    if fn == "assess":
        return render(assess(a))
    if fn == "classify":
        return render(classify_from_metadata(a["publication_types"]))
    raise ValueError(f"unknown fn {fn!r}")


def main() -> int:
    payload = {
        "constants": {
            "METADATA_HIGH_CONFIDENCE": METADATA_HIGH_CONFIDENCE,
            "METADATA_ACCEPTANCE_THRESHOLD": METADATA_ACCEPTANCE_THRESHOLD,
        },
        "type_to_design": [[k, v.name] for k, v in PUBMED_TYPE_TO_DESIGN.items()],
        "type_priority": list(TYPE_PRIORITY),
        "normalized_lookup": {_normalize_type(k): k for k in PUBMED_TYPE_TO_DESIGN},
        "default_filter": {
            "use_metadata_only": QualityFilter().use_metadata_only,
            "use_llm_classification": QualityFilter().use_llm_classification,
            "use_detailed_assessment": QualityFilter().use_detailed_assessment,
            "use_cochrane_assessment": QualityFilter().use_cochrane_assessment,
        },
    }
    cases = json.load(sys.stdin)
    out = []
    for case in cases:
        with logged("bmlib.quality") as lines:
            try:
                item = {"name": case["name"], "ok": True, "value": run(case)}
            except Exception as exc:  # noqa: BLE001 - the oracle records failures too
                item = {
                    "name": case["name"],
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
        out.append({**item, "logged": lines})
    json.dump(
        {"tables": payload, "cases": out}, sys.stdout, indent=2, sort_keys=True, ensure_ascii=False
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
