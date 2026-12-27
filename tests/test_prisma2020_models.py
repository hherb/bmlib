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

"""Reading a PRISMA 2020 part's reply under the strict-evidence rule."""

from __future__ import annotations

import logging

import pytest

from bmlib import quality
from bmlib.quality import prisma2020_models, rob2_algorithm
from bmlib.quality.prisma2020_models import (
    PrismaJudgement,
    read_part_reply,
    read_suitability,
    shown_judgement,
)

TEXT = "Methods. We searched MEDLINE and Embase from inception to March 2020."
QUOTE = "We searched MEDLINE and Embase from inception to March 2020"


def test_the_package_exports_prismas_judgement_beside_rob2s() -> None:
    # #911: the two enums shared the name.
    assert "PrismaJudgement" in quality.__all__
    assert quality.PrismaJudgement is prisma2020_models.PrismaJudgement
    assert quality.Judgement is rob2_algorithm.Judgement


def _reply(*items: dict) -> dict:
    return {"items": list(items)}


def _entry(item_id: str, judgement: str, quotes: list[str] | None = None) -> dict:
    return {"id": item_id, "judgement": judgement, "explanation": "why", "quotes": quotes or []}


@pytest.mark.parametrize(
    "claim",
    [
        PrismaJudgement.REPORTED,
        PrismaJudgement.PARTLY_REPORTED,
        PrismaJudgement.REPORTED_ELSEWHERE,
        PrismaJudgement.NOT_APPLICABLE,
    ],
)
def test_unbacked_claim_is_not_reported(claim: PrismaJudgement) -> None:
    assert shown_judgement(claim, 0, False) == (PrismaJudgement.NOT_REPORTED, True)


def test_backed_claim_stands() -> None:
    assert shown_judgement(PrismaJudgement.PARTLY_REPORTED, 1, False) == (
        PrismaJudgement.PARTLY_REPORTED,
        False,
    )


def test_not_applicable_needs_the_flag() -> None:
    assert shown_judgement(PrismaJudgement.NOT_APPLICABLE, 1, False) == (
        PrismaJudgement.NOT_REPORTED,
        True,
    )
    assert shown_judgement(PrismaJudgement.NOT_APPLICABLE, 1, True) == (
        PrismaJudgement.NOT_APPLICABLE,
        False,
    )


def test_not_reported_is_never_upgraded() -> None:
    part = read_part_reply(_reply(_entry("7", "not_reported", [QUOTE])), ["7"], TEXT, 0.85)
    row = part.items[0]
    assert row.model_judgement is PrismaJudgement.NOT_REPORTED
    assert row.judgement is PrismaJudgement.NOT_REPORTED
    assert row.unbacked is False
    assert len(row.citations) == 1


def test_backed_item_is_read_with_its_citation() -> None:
    part = read_part_reply(_reply(_entry("7", "reported", [QUOTE])), ["7"], TEXT, 0.85)
    row = part.items[0]
    assert row.id == "7"
    assert (row.judgement, row.unbacked) == (PrismaJudgement.REPORTED, False)
    assert row.to_dict()["judgement"] == "reported"


def test_a_contradicted_quote_backs_nothing() -> None:
    # Close enough to be found, but the year is changed (#632): it is no citation, so the
    # claim is shown not_reported, and the quote is kept with its reason (#912).
    quote = "We searched MEDLINE and Embase from inception to March 2021"
    part = read_part_reply(_reply(_entry("7", "reported", [quote])), ["7"], TEXT, 0.85)
    row = part.items[0]
    assert (row.model_judgement, row.judgement, row.unbacked) == (
        PrismaJudgement.REPORTED,
        PrismaJudgement.NOT_REPORTED,
        True,
    )
    assert row.citations == [] and row.quotes_not_found == []
    assert [(q.quote, q.contradiction.value) for q in row.quotes_contradicted] == [
        (quote, "number")
    ]


def test_not_applicable_follows_each_rows_flag() -> None:
    # The real rows: 7 may not be not_applicable, 13d may (it has a synthesis to lack).
    text = (
        "We did not assess the certainty of the evidence. "
        "Because no study reported the outcome, no meta-analysis was done."
    )
    reply = _reply(
        _entry("7", "not_applicable", ["We did not assess the certainty of the evidence"]),
        _entry("13d", "not_applicable", ["no meta-analysis was done"]),
    )
    seven, thirteen_d = read_part_reply(reply, ["7", "13d"], text, 0.85).items
    assert (seven.judgement, seven.unbacked) == (PrismaJudgement.NOT_REPORTED, True)
    assert len(seven.citations) == 1
    assert (thirteen_d.judgement, thirteen_d.unbacked) == (PrismaJudgement.NOT_APPLICABLE, False)


def test_missing_item_is_listed() -> None:
    part = read_part_reply(_reply(_entry("7", "reported", [QUOTE])), ["7", "8"], TEXT, 0.85)
    assert part.missing == ["8"]
    assert [row.id for row in part.items] == ["7"]


def test_extra_item_is_listed_unasked() -> None:
    reply = _reply(_entry("7", "reported", [QUOTE]), _entry("99", "reported"))
    part = read_part_reply(reply, ["7"], TEXT, 0.85)
    assert [row.id for row in part.items] == ["7"]
    assert part.unasked == ["99"]
    assert part.to_dict()["unasked"] == ["99"]


def test_unasked_ids_keep_the_reply_s_order_and_spelling(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # #807: an app shows these, so they are the reply's own ids, off the
    # checklist or not, an integer read as its digits as an asked one is.
    reply = _reply(
        _entry("99", "reported"),
        _entry("7", "reported", [QUOTE]),
        {**_entry("5", "reported"), "id": 5},
        _entry("13a", "not_reported"),
    )
    with caplog.at_level(logging.WARNING, logger="bmlib.quality.prisma2020_models"):
        part = read_part_reply(reply, ["7"], TEXT, 0.85)
    assert part.unasked == ["99", "5", "13a"]
    assert [row.id for row in part.items] == ["7"]
    assert part.missing == []
    assert [
        r.getMessage()
        for r in caplog.records
        if r.name == "bmlib.quality.prisma2020_models" and r.levelno == logging.WARNING
    ] == [
        f"PRISMA reply has item {item_id!r}, which was not asked; its answer is not read"
        for item_id in ["99", "5", "13a"]
    ]


def test_an_unasked_answer_is_not_read() -> None:
    # Checking it would turn a harmless extra into a re-ask of the whole part.
    bad = {"id": "99", "judgement": "maybe", "explanation": 5, "quotes": 7}
    part = read_part_reply(_reply(_entry("7", "reported", [QUOTE]), bad), ["7"], TEXT, 0.85)
    assert [row.id for row in part.items] == ["7"]
    assert part.unasked == ["99"]


def test_an_unasked_id_given_twice_is_unreadable() -> None:
    reply = _reply(_entry("99", "reported"), {**_entry("99", "reported"), "id": 99})
    with pytest.raises(ValueError, match="duplicate item id '99'"):
        read_part_reply(reply, ["7"], TEXT, 0.85)


def test_a_negative_zero_id_is_read_as_0() -> None:
    # serde_json reads the literal ``-0`` as ``-0.0``, which Rust reads as "0".
    part = read_part_reply(_reply({**_entry("0", "reported"), "id": -0.0}), ["7"], TEXT, 0.85)
    assert (part.unasked, part.missing) == (["0"], ["7"])


@pytest.mark.parametrize("big", [2**64, -(2**63) - 1])
def test_an_integer_id_outside_i64_and_u64_is_unreadable(big: int) -> None:
    # serde_json holds it as a float, which Rust refuses.
    with pytest.raises(ValueError, match="out of range"):
        read_part_reply(_reply({**_entry("7", "reported"), "id": big}), ["7"], TEXT, 0.85)


def test_the_integer_id_range_ends_are_read() -> None:
    reply = _reply(
        {**_entry("a", "reported"), "id": 2**64 - 1}, {**_entry("b", "reported"), "id": -(2**63)}
    )
    part = read_part_reply(reply, ["7"], TEXT, 0.85)
    assert part.unasked == [str(2**64 - 1), str(-(2**63))]


def test_a_reply_of_only_asked_items_lists_none_unasked() -> None:
    part = read_part_reply(_reply(_entry("7", "reported", [QUOTE])), ["7", "8"], TEXT, 0.85)
    assert part.unasked == []
    assert part.to_dict()["unasked"] == []


@pytest.mark.parametrize("bad", ["maybe", "Reported", "partially_reported", None, 3, ["reported"]])
def test_an_unknown_judgement_costs_its_item_only(
    bad: object, caplog: pytest.LogCaptureFixture
) -> None:
    # #910: one bad word used to discard the whole part.
    reply = _reply({**_entry("7", "reported"), "judgement": bad}, _entry("8", "reported", [QUOTE]))
    with caplog.at_level(logging.WARNING, logger="bmlib.quality.prisma2020_models"):
        part = read_part_reply(reply, ["7", "8"], TEXT, 0.85)
    assert part.missing == ["7"]
    assert [row.id for row in part.items] == ["8"]
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING] == [
        f"PRISMA reply has item '7' with unknown judgement {bad!r}; the item is read as missing"
    ]


def test_duplicate_id_is_unreadable() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        read_part_reply(_reply(_entry("7", "reported"), _entry("7", "reported")), ["7"], TEXT, 0.85)


def test_integer_id_is_read_as_its_digits() -> None:
    # Ruling 8: ``"id": 7`` is the likeliest model slip; a re-ask would cost a part.
    entry = {**_entry("7", "reported", [QUOTE]), "id": 7}
    part = read_part_reply(_reply(entry), ["7"], TEXT, 0.85)
    assert [row.id for row in part.items] == ["7"]
    assert part.missing == []


@pytest.mark.parametrize("bad", [True, 7.0, None, ["7"]])
def test_other_id_types_are_unreadable(bad: object) -> None:
    with pytest.raises(ValueError, match="id"):
        read_part_reply(_reply({**_entry("7", "reported"), "id": bad}), ["7"], TEXT, 0.85)


def test_items_must_be_a_list() -> None:
    with pytest.raises(ValueError, match="items"):
        read_part_reply({"items": "no"}, ["7"], TEXT, 0.85)


@pytest.mark.parametrize(
    ("sr", "ma", "suitable"), [(True, False, True), (False, True, True), (False, False, False)]
)
def test_suitable_is_sr_or_ma(sr: bool, ma: bool, suitable: bool) -> None:
    result = read_suitability(
        {
            "is_systematic_review": sr,
            "is_meta_analysis": ma,
            "document_type": "x",
            "variant": None,
            "rationale": "r",
            "confidence": 0.9,
        }
    )
    assert result.is_suitable is suitable


def test_variant_kept_as_given() -> None:
    reply = {
        "is_systematic_review": True,
        "is_meta_analysis": False,
        "document_type": "SR",
        "variant": "Living SR (odd)",
        "rationale": "r",
        "confidence": 3,
    }
    result = read_suitability(reply)
    assert result.variant == "Living SR (odd)"
    assert result.confidence == 1.0
    assert result.to_dict()["variant"] == "Living SR (odd)"


def test_suitability_flag_must_be_boolean() -> None:
    with pytest.raises(ValueError, match="is_systematic_review"):
        read_suitability({"is_systematic_review": "yes", "is_meta_analysis": False})
