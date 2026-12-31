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

"""
Tests for bmlib.citations.passage_match.

Covers whitespace/case/Unicode normalisation with offset mapping, exact and fuzzy
passage location (including inserted and dropped words, text edges and
repeated phrasing), rejection of paraphrases and fabrications, the result
invariants, input validation, a seeded comparison against exhaustive search,
and the performance bound that motivated the module (the old sliding-window
matcher in CitationFinderAgent took ~30 s per citation on a 1 kB abstract).
"""

import ast
import hashlib
import math
import random
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import pytest

from bmlib.citations import passage_match
from bmlib.citations.passage_match import (
    ARTICLES,
    CONTRADICTION_RULES_VERSION,
    DIRECTION_WORDS,
    EDGE_SEARCH_MARGIN,
    MAX_CANDIDATE_REGIONS,
    NEGATION_WORDS,
    NUMBER_WORDS,
    REFINEMENT_PASSES,
    UNSPACED_NEGATIONS,
    PassageContradiction,
    PassageMatch,
    _contradiction,
    _fits_text,
    _mark_end,
    _max_edit_points,
    _tokens,
    find_passage,
    fold_char,
    normalize_with_offsets,
    occurs_once,
)
from tests.test_renderer_version import normalised_tokens

SENTENCES = [
    "Background: Atrial fibrillation is the most common sustained arrhythmia and is "
    "associated with a fivefold increase in the risk of stroke.",
    "Methods: We conducted a randomised controlled trial in 1,204 patients aged 65 "
    "years or older across 14 centres in Europe between 2015 and 2019.",
    "Patients were assigned to apixaban 5 mg twice daily or to warfarin with a target "
    "international normalised ratio of 2.0 to 3.0.",
    "The primary outcome was stroke or systemic embolism; the primary safety outcome "
    "was major bleeding according to ISTH criteria.",
    "Results: Over a median follow-up of 2.1 years, stroke or systemic embolism "
    "occurred in 1.27% per year in the apixaban group and 1.60% per year in the "
    "warfarin group (hazard ratio 0.79; 95% CI 0.66 to 0.95).",
    "Major bleeding occurred in 2.13% per year with apixaban versus 3.09% per year with warfarin.",
    "Conclusions: In elderly patients with atrial fibrillation, apixaban was superior "
    "to warfarin in preventing stroke or systemic embolism, caused less bleeding and "
    "resulted in lower mortality.",
]
ABSTRACT = " ".join(SENTENCES)
UNSPACED_SENTENCE = "主要结局是治疗后第十二周的疼痛评分并且由盲法评估者在每次随访时进行记录"
UNSPACED_TEXT_REPEATS = 25  # enough to exceed MAX_WINDOWS_SCORED characters
UNSPACED_TEXT = "患者被随机分配到两组。" + UNSPACED_SENTENCE + "。采用意向治疗分析。"
RUST_SENTENCES = (
    Path(__file__).resolve().parent.parent / "rust/bmlib/tests/data/passage_match_sentences.rs"
)

# Most windows a fuzzy search may score, whatever the text and passage length:
# per candidate region, the edge alignment, the estimated window, and per
# refinement pass every word boundary within EDGE_SEARCH_MARGIN of the two
# estimates of each edge. A bound on work rather than wall time (#533), since
# a clock fails on a loaded machine; the old implementation scored windows in
# proportion to the text and took hours on these inputs.
MAX_WINDOWS_SCORED = MAX_CANDIDATE_REGIONS * (
    2 + REFINEMENT_PASSES * 2 * 2 * (2 * EDGE_SEARCH_MARGIN + 1)
)
LONG_TEXT_REPEATS = 10

# Seeded comparison against exhaustive search over word-boundary windows.
PROPERTY_SEED = 20261017
PROPERTY_TRIALS = 60
PROPERTY_THRESHOLD = 0.95
# Allowed shortfall of find_passage's score against the exhaustive best.
PROPERTY_SCORE_TOLERANCE = 0.01


class TestNormalizeWithOffsets:
    """normalize_with_offsets() lowercases, collapses whitespace, maps back."""

    def test_collapses_and_strips_whitespace(self) -> None:
        norm, offsets = normalize_with_offsets("  Foo \n\t Bar  ")
        assert norm == "foo bar"
        assert len(offsets) == len(norm)

    def test_offsets_point_into_original(self) -> None:
        original = "A  B\nC"
        norm, offsets = normalize_with_offsets(original)
        assert norm == "a b c"
        assert [original[i] for i in offsets] == ["A", " ", "B", "\n", "C"]

    def test_length_changing_fold_keeps_offsets_aligned(self) -> None:
        # "ﬁ" folds to two code points; both must map to the same source index.
        original = "ﬁrst x"
        norm, offsets = normalize_with_offsets(original)
        assert norm == "first x"
        assert offsets[0] == offsets[1] == 0
        assert offsets[2] == 1

    def test_dotted_capital_i_folds_to_plain_i(self) -> None:
        assert normalize_with_offsets("İstanbul")[0] == "istanbul"

    def test_empty(self) -> None:
        assert normalize_with_offsets("   ") == ("", [])


class TestUnicodeFolding:
    """Typographic and Unicode variants of the same text compare equal (#291)."""

    def test_kana_voicing_is_kept(self) -> None:
        # Not an accent: "ず" is "not", "す" the ending of every verb (#946).
        for char, base in (("ず", "す"), ("ぱ", "は"), ("ガ", "カ")):
            assert fold_char(char) == unicodedata.normalize("NFD", char) != base
        assert find_passage("ｶﾞﾝ", "対象はガンである。", 0.95).exact
        assert not find_passage("かん", "対象はがんである。", 0.95).matched

    @pytest.mark.parametrize(
        ("passage", "text"),
        [
            ("Caf\u00e9 au lait was served.", "Cafe\u0301 au lait was served."),  # NFC vs NFD
            ("Cafe\u0301 au lait was served.", "Caf\u00e9 au lait was served."),  # NFD vs NFC
            ('The patient\'s "dose" was low.', "The patient\u2019s \u201cdose\u201d was low."),
            ("A dose-response effect was seen.", "A dose\u2013response effect was seen."),
            ("Effects were seen - not large.", "Effects were seen \u2014 not large."),
            ("The final efficacy was shown.", "The \ufb01nal e\ufb03cacy was shown."),
            ("Areas of 5 m2 were treated.", "Areas of 5 m\u00b2 were treated."),
            ("The treatment was effective.", "The treat\u00adment was effec\u200btive."),
        ],
    )
    def test_variants_match_exactly(self, passage: str, text: str) -> None:
        match = find_passage(passage, text, min_similarity=0.95)
        assert match.matched
        assert match.exact
        assert match.similarity == 1.0
        assert match.text == text

    def test_span_keeps_trailing_nfd_accent(self) -> None:
        # The passage ends on an accented letter that is decomposed in the source.
        text = "Served with cafe\u0301. Then tea."
        match = find_passage("served with caf\u00e9", text, min_similarity=0.95)
        assert match.text == "Served with cafe\u0301"

    def test_no_exact_match_ends_inside_a_ligature(self) -> None:
        # "The f" occurs in the folded "the final", but only by cutting "ﬁ".
        match = find_passage("The f", "The \ufb01nal result.", min_similarity=0.95)
        assert not match.exact
        assert not match.matched

    def test_returned_text_keeps_source_typography(self) -> None:
        sentence = "Mortality fell from 12% to 8% \u2014 a \u201cmarked\u201d drop."
        text = f"Background text here. {sentence} More text follows."
        match = find_passage(
            'Mortality fell from 12% to 8% - a "marked" drop.', text, min_similarity=0.95
        )
        assert match.text == sentence

    @pytest.mark.parametrize(
        ("passage", "text"),
        [
            ("The groups differed: A = B.", "The groups differed: A \u2260 B."),
            ("The value x was in S.", "The value x was \u2209 S."),
        ],
    )
    def test_negated_relation_is_not_an_exact_match(self, passage: str, text: str) -> None:
        # "≠" is "=" + U+0338; dropping the overlay would flip the meaning.
        assert not find_passage(passage, text, min_similarity=0.95).exact

    def test_superscript_minus_folds_to_hyphen(self) -> None:
        # NFKD turns "⁻" into U+2212, which must fold on to "-".
        match = find_passage(
            "Doses of 10-3 M were used.", "Doses of 10\u207b\u00b3 M were used.", 0.95
        )
        assert match.exact

    def test_fuzzy_match_over_folded_text_spans_whole_characters(self) -> None:
        text = "Intro. The \ufb01nal e\ufb03cacy was shown here today. End."
        match = find_passage("The final efficacy was clearly shown here today.", text, 0.85)
        assert match.matched
        assert not match.exact
        assert match.text == "The \ufb01nal e\ufb03cacy was shown here today."

    def test_span_keeps_nfd_accent_at_end_of_text(self) -> None:
        text = "Served with cafe\u0301"
        match = find_passage("served with caf\u00e9", text, min_similarity=0.95)
        assert match.text == text


class TestExactMatch:
    """Passages present verbatim (modulo case/whitespace) score 1.0."""

    def test_verbatim(self) -> None:
        match = find_passage(SENTENCES[4], ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert match.similarity == 1.0
        assert match.text == SENTENCES[4]
        assert ABSTRACT[match.start : match.end] == SENTENCES[4]

    def test_case_differences_return_original_case(self) -> None:
        match = find_passage(SENTENCES[0].lower(), ABSTRACT, min_similarity=0.95)
        assert match.similarity == 1.0
        assert match.text == SENTENCES[0]

    def test_whitespace_differences_return_original_whitespace(self) -> None:
        text = "Type 2 diabetes   can often be\n managed through lifestyle changes."
        passage = "Type 2 diabetes can often be managed through lifestyle changes."
        match = find_passage(passage, text, min_similarity=0.95)
        assert match.similarity == 1.0
        assert match.text == text


class TestFuzzyMatch:
    """Near-verbatim passages map onto the exact source span."""

    def test_single_edit_returns_source_sentence(self) -> None:
        passage = SENTENCES[4].replace("hazard ratio", "hazard-ratio")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert 0.95 <= match.similarity < 1.0
        assert match.text == SENTENCES[4]

    def test_span_does_not_drift_late_in_text(self) -> None:
        # Regression: the old matcher counted only non-whitespace characters
        # when mapping back, so the start drifted one char per preceding word.
        passage = SENTENCES[6].replace("lower mortality", "lower  mortality;")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert match.text.startswith("Conclusions:")
        assert match.text.endswith("mortality.")

    def test_punctuation_change(self) -> None:
        text = (
            "Aspirin reduces the risk of heart attack in patients with cardiovascular "
            "disease, however it may increase bleeding risk."
        )
        passage = text.replace("disease, however", "disease; however")
        match = find_passage(passage, text, min_similarity=0.95)
        assert match.matched
        assert match.text == text

    def test_returned_text_is_from_source_not_passage(self) -> None:
        passage = SENTENCES[2].replace("twice daily", "twice-daily")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert "twice daily" in match.text
        assert match.text in ABSTRACT

    def test_dropped_word_maps_to_full_source_sentence(self) -> None:
        passage = SENTENCES[4].replace("a median follow-up", "a follow-up")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert match.text == SENTENCES[4]

    def test_inserted_word_maps_to_source_sentence(self) -> None:
        passage = SENTENCES[3].replace("major bleeding", "major clinical bleeding")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert match.text == SENTENCES[3]

    def test_edit_in_first_word_of_text(self) -> None:
        passage = SENTENCES[0].replace("Background:", "Back-ground:")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert match.start == 0
        assert match.text == SENTENCES[0]

    def test_edit_in_last_word_of_text(self) -> None:
        passage = SENTENCES[6].replace("lower mortality.", "lower mortal-ity.")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert match.end == len(ABSTRACT)
        assert match.text == SENTENCES[6]

    def test_changed_final_punctuation_keeps_source_punctuation(self) -> None:
        # Dropping the mismatched "." would score higher; spans end on word
        # boundaries so the citation keeps the source's full last word.
        passage = SENTENCES[5].replace("warfarin.", "warfarin;")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert match.matched
        assert match.text == SENTENCES[5]

    def test_fuzzy_match_does_not_start_mid_number(self) -> None:
        # "3% per year with apixaban" only occurs inside "2.13% per year ...";
        # returning a span starting at "3%" would misquote the number.
        match = find_passage("3% per ear; with apixaban", ABSTRACT, min_similarity=0.95)
        assert not match.matched

    def test_better_match_beats_location_with_more_seed_votes(self) -> None:
        # The decoy repeats the passage's first 70% verbatim (more seed
        # votes) but ends differently; the source has scattered hyphens
        # (fewer votes) yet is the only span above the threshold.
        passage = SENTENCES[4]
        cut = int(len(passage) * 0.7)
        decoy = passage[:cut] + " an unrelated ending about placebo recipients."
        source = "".join(
            char + "-" if index % 22 == 6 and index < cut and char != " " else char
            for index, char in enumerate(passage)
        )
        text = decoy + " Filler sentence about something else entirely. " + source
        match = find_passage(passage, text, min_similarity=0.95)
        assert match.matched
        assert match.start == text.index(source)
        assert match.text == source

    def test_unicode_whitespace_in_source(self) -> None:
        text = "Mortality was lower (p\u2009<\u20090.05) with\u00a0apixaban."
        match = find_passage("(p < 0.05) with apixaban.", text, min_similarity=0.95)
        assert match.exact
        assert match.text == "(p\u2009<\u20090.05) with\u00a0apixaban."

    def test_no_edge_whitespace_around_fuzzy_span(self) -> None:
        text = "Intro.\n\nAspirin reduces the risk of heart attack in patients.\n\nOther."
        match = find_passage(
            "Aspirin reduces the risk of heart attack in pa-tients.", text, min_similarity=0.95
        )
        assert match.matched
        assert match.text == "Aspirin reduces the risk of heart attack in patients."

    def test_threshold_is_inclusive(self) -> None:
        # One substitution in 20 characters: ratio is exactly 38/40 = 0.95.
        text = "xxxxx abcdefghij klmnopqr; yyyyy"
        match = find_passage("abcdefghij klmnopqr.", text, min_similarity=0.95)
        assert match.similarity == pytest.approx(0.95)
        assert match.matched
        assert not find_passage("abcdefghij klmnopqr.", text, min_similarity=0.951).matched

    def test_fuzzy_match_is_not_exact(self) -> None:
        passage = SENTENCES[4].replace("hazard ratio", "hazard-ratio")
        assert not find_passage(passage, ABSTRACT, min_similarity=0.95).exact
        assert find_passage(SENTENCES[4], ABSTRACT, min_similarity=0.95).exact

    def test_long_passage_scores_a_bounded_number_of_windows(
        self, windows_scored: list[int]
    ) -> None:
        # The whole ~1 kB abstract, with two edits, against a ~10 kB text.
        text = " ".join(f"Section {i}. " + " ".join(SENTENCES) for i in range(LONG_TEXT_REPEATS))
        passage = ABSTRACT.replace("twice daily", "twice-daily").replace("Major", "Ma-jor")
        match = find_passage(passage, text, min_similarity=0.95)
        assert match.matched
        # A search scoring one window per text character would exceed the bound.
        assert len(text) > MAX_WINDOWS_SCORED
        assert 1 < windows_scored[0] <= MAX_WINDOWS_SCORED

    def test_long_non_matching_passage_scores_a_bounded_number_of_windows(
        self, windows_scored: list[int]
    ) -> None:
        passage = " ".join(reversed(SENTENCES))
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert not match.matched
        assert 1 < windows_scored[0] <= MAX_WINDOWS_SCORED

    def test_long_text_scores_a_bounded_number_of_windows(self, windows_scored: list[int]) -> None:
        text = " ".join(f"Section {i}. " + " ".join(SENTENCES) for i in range(LONG_TEXT_REPEATS))
        passage = SENTENCES[4].replace("hazard ratio", "hazard-ratio")
        match = find_passage(passage, text, min_similarity=0.95)
        assert match.matched
        assert match.text == SENTENCES[4]
        assert len(text) > MAX_WINDOWS_SCORED
        assert 1 < windows_scored[0] <= MAX_WINDOWS_SCORED

    def test_unspaced_text_scores_a_bounded_number_of_windows(
        self, windows_scored: list[int]
    ) -> None:
        # Every position is a word boundary there (#946).
        text = "\n\n".join(f"第{i}节。{UNSPACED_TEXT}" for i in range(UNSPACED_TEXT_REPEATS))
        match = find_passage(UNSPACED_SENTENCE.replace("并且", "并"), text, min_similarity=0.95)
        assert match.text == UNSPACED_SENTENCE
        # A search scoring one window per text character would exceed the bound.
        assert len(text) > MAX_WINDOWS_SCORED
        assert 1 < windows_scored[0] <= MAX_WINDOWS_SCORED


@pytest.fixture
def windows_scored(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count the windows ``find_passage`` scores: one ``set_seq1`` each.

    ``SequenceMatcher``'s constructor calls ``set_seq1`` too, so the count is one high,
    and a search that scored nothing reads 1: the tests ask for more.
    """
    count = [0]

    class CountingMatcher(SequenceMatcher):
        def set_seq1(self, a: str) -> None:
            count[0] += 1
            super().set_seq1(a)

    monkeypatch.setattr(passage_match, "SequenceMatcher", CountingMatcher)
    return count


def test_the_rust_tests_share_these_sentences() -> None:
    """The Rust port's copy of ``SENTENCES`` is this one (#533's review)."""
    source = RUST_SENTENCES.read_text(encoding="utf-8")
    # A Rust string's trailing backslash drops the newline and the next line's indent.
    literals = re.findall(r'"((?:[^"\\]|\\.)*)"', re.sub(r"\\\n\s*", "", source))
    assert literals == SENTENCES


class TestRejection:
    """Paraphrases and fabrications fall below the threshold."""

    def test_fabricated(self) -> None:
        match = find_passage(
            "Statins are the most effective treatment for lowering cholesterol levels.",
            ABSTRACT,
            min_similarity=0.95,
        )
        assert not match.matched
        assert match.text is None
        assert match.start is None and match.end is None
        assert match.similarity < 0.95

    def test_paraphrase(self) -> None:
        text = (
            "Liver transplantation with living related donor has been recently "
            "developed to compensate for the insufficient number of liver grafts "
            "for children."
        )
        passage = (
            "Liver transplantation with living related donors has recently been "
            "developed to address the insufficient number of liver grafts for children"
        )
        match = find_passage(passage, text, min_similarity=0.95)
        assert not match.matched
        assert match.similarity < 0.95

    def test_best_similarity_reported_on_rejection(self) -> None:
        passage = SENTENCES[4].replace("stroke or systemic embolism", "any thromboembolic event")
        match = find_passage(passage, ABSTRACT, min_similarity=0.95)
        assert not match.matched
        assert 0.5 < match.similarity < 0.95

    @pytest.mark.parametrize(
        ("passage", "text"),
        [("", ABSTRACT), ("   ", ABSTRACT), ("some passage", ""), ("ab", "xyz")],
    )
    def test_degenerate_inputs(self, passage: str, text: str) -> None:
        match = find_passage(passage, text, min_similarity=0.95)
        assert match == PassageMatch(similarity=match.similarity)
        assert not match.matched

    def test_passage_too_long_for_text_is_rejected_without_search(self) -> None:
        match = find_passage(ABSTRACT, SENTENCES[5], min_similarity=0.95)
        assert match == PassageMatch(similarity=0.0)


class TestFitsText:
    """_fits_text() bounds the passage length that can reach the threshold."""

    def test_bound(self) -> None:
        # P <= T(2-s)/s: at s=0.5, a 30-char passage fits a 10-char text.
        assert _fits_text(30, 10, 0.5)
        assert not _fits_text(31, 10, 0.5)
        assert _fits_text(10, 10, 1.0)
        assert not _fits_text(11, 10, 1.0)


class TestMaxEditPoints:
    """_max_edit_points() is 2P(1-s)/s, capped at P + T."""

    def test_bound(self) -> None:
        # 2 * 20 * 0.05 / 0.95 = 2.1..., floored.
        assert _max_edit_points(20, 1000, 0.95) == 2
        assert _max_edit_points(20, 1000, 1.0) == 0

    def test_capped_at_passage_plus_text(self) -> None:
        # 2 * 20 * 0.9 / 0.1 = 360, above P + T = 52.
        assert _max_edit_points(20, 32, 0.1) == 52

    def test_vanishing_threshold_does_not_overflow(self) -> None:
        # The quotient is infinite here; uncapped, math.floor raised OverflowError.
        assert _max_edit_points(20, 32, 1e-310) == 52
        assert find_passage("abcdefg.", "xxxx abcdefg; yyyy", 1e-310).matched


class TestPassageMatchInvariants:
    """PassageMatch rejects internally inconsistent values."""

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"similarity": 1.5},
            {"similarity": -0.1},
            {"similarity": 0.9, "start": 1, "end": 4},
            {"similarity": 0.9, "text": "abc"},
            {"similarity": 0.9, "start": 4, "end": 4, "text": ""},
            {"similarity": 0.9, "start": 0, "end": 4, "text": "abc"},
            {"similarity": 0.9, "exact": True},
            {"similarity": 0.9, "start": 0, "end": 3, "text": "abc", "exact": True},
            {
                "similarity": 0.97,
                "start": 0,
                "end": 3,
                "text": "abc",
                "contradiction": PassageContradiction.NUMBER,
            },
            # A StrEnum equals its value, so only the type check tells these apart.
            {"similarity": 0.97, "contradiction": "number"},
            {"similarity": 0.97, "contradiction": "bogus"},
            {"similarity": 0.0, "contradiction": PassageContradiction.NUMBER},
        ],
    )
    def test_inconsistent_values_raise(self, kwargs: dict) -> None:
        with pytest.raises(ValueError):
            PassageMatch(**kwargs)

    def test_consistent_values(self) -> None:
        assert PassageMatch(similarity=0.97, start=2, end=5, text="abc").matched
        assert not PassageMatch(similarity=0.3).matched
        rejected = PassageMatch(similarity=0.97, contradiction=PassageContradiction.NEGATION)
        assert not rejected.matched


def _exhaustive_best(passage: str, text: str, min_similarity: float) -> float:
    """Best similarity over every word-boundary window of admissible length."""
    norm_passage, _ = normalize_with_offsets(passage)
    norm_text, _ = normalize_with_offsets(text)
    length = len(norm_passage)
    starts = [
        i
        for i in range(len(norm_text))
        if norm_text[i] != " " and (i == 0 or norm_text[i - 1] == " ")
    ]
    ends = [
        i
        for i in range(1, len(norm_text) + 1)
        if norm_text[i - 1] != " " and (i == len(norm_text) or norm_text[i] == " ")
    ]
    shortest = length * min_similarity / (2 - min_similarity)
    longest = length * (2 - min_similarity) / min_similarity
    matcher = SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(norm_passage)
    best = 0.0
    for start in starts:
        for end in ends:
            if end - start < shortest:
                continue
            if end - start > longest:
                break
            matcher.set_seq1(norm_text[start:end])
            if matcher.quick_ratio() > best:
                best = max(best, matcher.ratio())
    return best


def _random_edits(passage: str, rng: random.Random) -> str:
    """Apply 1-3 character or word insertions/deletions/substitutions."""
    chars = list(passage)
    for _ in range(rng.randint(1, 3)):
        index = rng.randrange(len(chars))
        operation = rng.choice(["substitute", "insert", "delete", "insert_word"])
        if operation == "substitute":
            chars[index] = rng.choice("abcdefghijklmnopqrstuvwxyz,;")
        elif operation == "insert":
            chars.insert(index, rng.choice("abcdefghijklmnopqrstuvwxyz"))
        elif operation == "delete" and len(chars) > 2:
            del chars[index]
        else:
            chars[index:index] = list(" clinical")
    return "".join(chars)


def test_matches_exhaustive_search_on_random_edits() -> None:
    """Seeded property test: no missed matches, no wrong spans, near-best scores."""
    rng = random.Random(PROPERTY_SEED)
    for _ in range(PROPERTY_TRIALS):
        sentences = SENTENCES[:]
        rng.shuffle(sentences)
        text = " ".join(sentences[:4])
        word_starts = [0] + [i + 1 for i, char in enumerate(text) if char == " "]
        start = rng.choice(word_starts[:-10])
        source = text[start : start + rng.randint(40, 200)]
        passage = _random_edits(source, rng)

        best = _exhaustive_best(passage, text, PROPERTY_THRESHOLD)
        match = find_passage(passage, text, PROPERTY_THRESHOLD)

        # A window reaching the threshold is rejected when it contradicts.
        reached = match.matched or match.contradiction is not None
        assert reached == (best >= PROPERTY_THRESHOLD), passage
        if reached:
            assert match.similarity >= best - PROPERTY_SCORE_TOLERANCE, passage
        if match.matched:
            assert text[match.start : match.end] == match.text
            assert match.text == match.text.strip()


class TestExactMatchesCutNothing:
    """An exact match never starts or ends inside a word or a source character."""

    @pytest.mark.parametrize(
        ("passage", "text"),
        [
            ("HR 0.9", "The HR 0.95 (95% CI 0.8-1.1) held."),
            ("5 mg daily", "Patients received 25 mg daily."),
            ("effective in reducing mortality", "The drug was ineffective in reducing mortality."),
            ("typical presentation", "It was an atypical presentation."),
            # Ends inside one source character: "≠" precomposed and decomposed.
            ("the difference was =", "So the difference was \u2260 0 here."),
            ("the difference was =", "So the difference was =\u0338 0 here."),
            # Starts inside one: "½" folds to "1⁄2".
            ("2 dose was given", "A \u00bd dose was given."),
        ],
    )
    def test_a_cut_occurrence_is_not_exact(self, passage: str, text: str) -> None:
        match = find_passage(passage, text, min_similarity=0.95)
        assert not match.exact
        assert match.similarity < 1.0

    def test_a_cut_occurrence_close_enough_is_a_contradiction(self) -> None:
        # One character from the source's own wording, and that character
        # negates it: the window reaches the threshold and is rejected (#632).
        match = find_passage("the difference was =", "So the difference was \u2260 0.", 0.9)
        assert not match.matched and not match.exact
        assert match.similarity >= 0.9
        assert match.contradiction is PassageContradiction.NEGATION

    @pytest.mark.parametrize(
        ("passage", "text", "reason"),
        [
            ("HR 0.9", "The HR 0.95 (95% CI 0.8-1.1) held.", PassageContradiction.NUMBER),
            ("5 mg daily", "Patients received 25 mg daily.", PassageContradiction.NUMBER),
            (
                "effective in reducing mortality",
                "The drug was ineffective in reducing mortality.",
                PassageContradiction.NEGATION,
            ),
            (
                "typical presentation",
                "It was an atypical presentation.",
                PassageContradiction.NEGATION,
            ),
        ],
    )
    def test_a_cut_occurrence_reaching_the_threshold_contradicts(
        self, passage: str, text: str, reason: PassageContradiction
    ) -> None:
        match = find_passage(passage, text, min_similarity=0.8)
        assert match.similarity >= 0.8
        assert match.contradiction is reason

    def test_a_later_whole_word_occurrence_is_exact(self) -> None:
        text = "It was ineffective at first, then effective at last."
        match = find_passage("effective at", text, min_similarity=0.95)
        assert match.exact
        assert (match.start, match.text) == (34, "effective at")

    def test_punctuation_next_to_the_edge_cuts_nothing(self) -> None:
        match = find_passage("reduced mortality", "It (reduced mortality).", 0.95)
        assert match.exact and match.text == "reduced mortality"


class TestValidation:
    """Invalid arguments raise instead of silently matching."""

    @pytest.mark.parametrize(
        "threshold", [0.0, -0.1, 1.01, math.nan, math.inf, -math.inf, True, False]
    )
    def test_threshold_out_of_range(self, threshold: float) -> None:
        with pytest.raises(ValueError):
            find_passage("abc", "abc", min_similarity=threshold)

    def test_non_string_inputs(self) -> None:
        with pytest.raises(TypeError):
            find_passage(None, "abc", min_similarity=0.95)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            find_passage("abc", None, min_similarity=0.95)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("fragment", "text", "expected"),
    [
        ("stroke", "Aspirin reduced stroke.", True),
        ("stroke", "Stroke fell. Aspirin reduced stroke.", False),  # case
        ("risk was higher", "Risk was\nhigher. The risk  was higher.", False),  # whitespace
        ("risk was higher", "Risk was hi\u00adgher. Risk was higher.", False),  # soft hyphen
        ("aa", "aaa", False),  # overlapping copies
        ("heart", "Aspirin reduced stroke.", False),  # absent
        ("\u200b ", "Aspirin reduced stroke.", False),  # nothing to look for
    ],
)
def test_occurs_once(fragment: str, text: str, expected: bool) -> None:
    """Copies are counted the way find_passage compares text."""
    assert occurs_once(fragment, text) is expected


def test_occurs_once_rejects_non_strings() -> None:
    """A non-string argument raises instead of counting as absent."""
    with pytest.raises(TypeError):
        occurs_once(None, "abc")  # type: ignore[arg-type]


def test_quote_across_paragraph_break_matches_exactly() -> None:
    text = "Results\n\nAmong patients aged 75 years or older,\n\nthe hazard ratio was 0.91."
    match = find_passage(
        "Among patients aged 75 years or older, the hazard ratio was 0.91.", text, 0.95
    )
    assert match.exact
    assert match.text == "Among patients aged 75 years or older,\n\nthe hazard ratio was 0.91."


def test_repeated_quote_returns_first_occurrence() -> None:
    text = "Abstract. The effect was null. Discussion. The effect was null."
    match = find_passage("The effect was null.", text, 0.95)
    assert match.start == text.index("The effect was null.")


def test_elided_quote_is_rejected() -> None:
    first = "Patients were randomly assigned to drug X or warfarin."
    last = "Major bleeding occurred in 3.1% versus 2.2% of patients."
    filler = " ".join(SENTENCES) * 3  # about 3 000 characters between the two
    text = f"{first} {filler} {last}"
    assert not find_passage(f"{first} … {last}", text, 0.95).matched


def test_information_separators_are_whitespace() -> None:
    match = find_passage("hazard ratio", "the hazard\x1eratio was low", 0.95)
    assert match.exact and match.text == "hazard\x1eratio"


# A results sentence in #632's shape (214 characters; the issue's own was 222).
RESULTS_SENTENCE = (
    "In the intention-to-treat population, the primary outcome occurred in fewer "
    "patients in the treatment group than in the control group (hazard ratio, 0.64; "
    "95% confidence interval, 0.44 to 0.92; P=0.02) at one year."
)
RESULTS_TEXT = "Methods were standard. " + RESULTS_SENTENCE + " Adverse events were rare."


class TestContradictions:
    """A window reaching the threshold is rejected when it contradicts the passage (#632)."""

    @pytest.mark.parametrize(
        ("old", "new", "reason"),
        [
            ("ratio, 0.64", "ratio, 0.61", PassageContradiction.NUMBER),
            ("0.44 to 0.92", "0.44 to 0.29", PassageContradiction.NUMBER),
            ("P=0.02", "P=0.2", PassageContradiction.NUMBER),
            ("at one year", "at 1 year", PassageContradiction.NUMBER),
            ("occurred in fewer", "occurred in more", PassageContradiction.DIRECTION),
            ("P=0.02", "P<0.02", PassageContradiction.DIRECTION),
            ("outcome occurred", "outcome not occurred", PassageContradiction.NEGATION),
            ("outcome occurred", "outcome hasn't occurred", PassageContradiction.NEGATION),
            # A spelled-out number, replaced or left out (#651).
            ("at one year", "at two year", PassageContradiction.NUMBER),
            ("at one year", "at year", PassageContradiction.NUMBER),
            # The wrong arm named once, and a word that only looks alike (#651).
            ("in the treatment", "in the control", PassageContradiction.WORD),
            ("primary outcome", "primary income", PassageContradiction.WORD),
        ],
    )
    def test_a_harmful_edit_is_rejected(
        self, old: str, new: str, reason: PassageContradiction
    ) -> None:
        passage = RESULTS_SENTENCE.replace(old, new)
        assert passage != RESULTS_SENTENCE
        match = find_passage(passage, RESULTS_TEXT, min_similarity=0.95)
        assert not match.matched
        assert match.similarity >= 0.95
        assert match.contradiction is reason

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            ("population, the", "population, "),
            ("in the treatment", "in the the treatment"),
            ("intention-to-treat", "intention to treat"),
            ("group (hazard", "group, (hazard"),
            ("0.64", "0·64"),
            # Not a replacement: a word added, an article changed or moved, a
            # word parted by a hyphen or a space (#651).
            ("outcome occurred", "outcome event occurred"),
            ("in the treatment", "in a treatment"),
            ("the treatment group than in the control", "the the treatment group than in control"),
            ("population", "popu-lation"),
            ("interval", "inter val"),
        ],
    )
    def test_a_benign_edit_is_accepted(self, old: str, new: str) -> None:
        passage = RESULTS_SENTENCE.replace(old, new)
        assert passage != RESULTS_SENTENCE
        match = find_passage(passage, RESULTS_TEXT, min_similarity=0.95)
        assert match.matched
        assert match.text == RESULTS_SENTENCE
        assert match.contradiction is None

    def test_swapped_arms_are_rejected(self) -> None:
        # Every number stays in place; only the arms change sides (#651).
        source = "The score was 6.13 in the EI group and 6.90 in the INB group (p = 0.249)."
        passage = "The score was 6.13 in the INB group and 6.90 in the EI group (p = 0.249)."
        match = find_passage(passage, "Methods. " + source + " Rest.", 0.9)
        assert match.similarity >= 0.9
        assert match.contradiction is PassageContradiction.WORD

    def test_a_character_dropped_from_a_script_without_spaces_is_accepted(self) -> None:
        # Each character is a word there (#935), so this is a dropped word and
        # not a replaced run; the window is cut out of the paragraph (#946).
        match = find_passage(UNSPACED_SENTENCE.replace("并且", "并"), UNSPACED_TEXT, 0.95)
        assert match.text == UNSPACED_SENTENCE
        changed = find_passage(UNSPACED_SENTENCE.replace("疼痛", "疼麻"), UNSPACED_TEXT, 0.95)
        assert changed.contradiction is PassageContradiction.WORD

    def test_a_dropped_character_is_cited_whole_or_named(self) -> None:
        # Every one-character drop: the whole sentence, or the list it is on.
        reasons = {
            **dict.fromkeys("十二", PassageContradiction.NUMBER),
            "后": PassageContradiction.DIRECTION,
        }
        for at in range(1, len(UNSPACED_SENTENCE) - 1):
            passage = UNSPACED_SENTENCE[:at] + UNSPACED_SENTENCE[at + 1 :]
            match = find_passage(passage, UNSPACED_TEXT, 0.95)
            reason = reasons.get(UNSPACED_SENTENCE[at])
            assert match.contradiction is reason, passage
            assert match.text == (None if reason else UNSPACED_SENTENCE)

    @pytest.mark.parametrize(
        ("before", "after", "replaced"),
        [
            ("Of men, ", ". It ended.", False),
            ("Results\n\n", "\n\nMethods", False),  # a paragraph break ends the clause
            ("", "", False),  # so does the end of the text
            ("Results\n", "\nMethods", True),  # a line break does not
            ("TAU (", ") it", True),  # a bracket is looked past
            ("In 40 ", " 40", True),  # a number is a source word too
        ],
    )
    def test_a_word_added_at_an_edge_replaces_the_word_there(
        self, before: str, after: str, replaced: bool
    ) -> None:
        # The best window leaves out a word the quote replaced at its edge.
        source = "patients left the ward sooner than controls over twelve months of follow-up"
        text = before + source + after
        for passage in ("Now " + source, source + " now"):
            match = find_passage(passage, text, 0.9)
            assert match.similarity >= 0.9
            assert match.contradiction is (PassageContradiction.WORD if replaced else None)

    @pytest.mark.parametrize(
        ("source", "quote", "replaced"),
        [
            ("{}, fatigue, nausea. It ended.", "{}, fatigue, vomiting", True),
            ("{} vs. placebo. It ended.", "{} vs. metformin", True),
            ("{}. It ended.", "{}. Yes", True),
            ("{}. It ended.", "{}, yes", False),  # the marks differ
            ("{}. It ended.", "{} overall.", False),  # added before the mark
            ("{}.", "{}. Yes", False),  # nothing stands past it
            ("{}.\n\nMethods", "{}. Yes", False),
            ("Nausea, fatigue, {}", "Vomiting, fatigue, {}", True),
            ("It began. Aspirin: {}", "Placebo: {}", True),
            ("It began. {}", "Overall, {}", False),
            ("Results.\n\n{}", "Summary. {}", False),
        ],
    )
    def test_a_word_past_a_mark_the_quote_shares_is_replaced(
        self, source: str, quote: str, replaced: bool
    ) -> None:
        kept = "patients left the ward sooner than controls over twelve months of follow-up"
        match = find_passage(quote.format(kept), source.format(kept), 0.85)
        assert match.contradiction is (PassageContradiction.WORD if replaced else None)
        assert match.matched is not replaced

    @pytest.mark.parametrize(
        ("before", "reason"),
        [
            ("No ", PassageContradiction.NEGATION),
            ("Five ", PassageContradiction.NUMBER),
            ("Fewer ", PassageContradiction.DIRECTION),
            ("Didn't ", PassageContradiction.NEGATION),
            ("Elderly ", None),
            ("It ended.12 ", None),  # a superscript citation reads as a number
            ("Of no, ", None),  # another clause
        ],
    )
    def test_an_article_does_not_stand_in_for_a_listed_word(
        self, before: str, reason: PassageContradiction | None
    ) -> None:
        kept = "patients left the ward sooner than controls over twelve months of follow-up"
        for article in ("The ", "A "):
            match = find_passage(article + kept, before + kept, 0.9)
            assert match.contradiction is reason
            assert match.matched is (reason is None)

    def test_the_lancet_middle_dot_is_a_decimal_point(self) -> None:
        text = "Methods were standard. The hazard ratio was 0·64 in the primary analysis."
        match = find_passage("The hazard ratio was 0.64 in the primary analysis", text, 0.95)
        assert match.matched
        assert match.text == "The hazard ratio was 0·64 in the primary analysis."

    def test_a_dropped_minus_sign_is_a_number(self) -> None:
        text = "The mean change was -0.5 points on the scale over the year."
        match = find_passage(
            "The mean change was 0.5 points on the scale over the year.", text, 0.9
        )
        assert match.contradiction is PassageContradiction.NUMBER

    @pytest.mark.parametrize(
        ("old", "new", "reason"),
        [
            # The quote drops what the window says: the token is window-only.
            ("in fewer patients", "in patients", PassageContradiction.DIRECTION),
            ("0.44 to 0.92", "0.92", PassageContradiction.NUMBER),
            # The quote adds what the window does not say: passage-only.
            ("occurred in", "occurred significantly lower in", PassageContradiction.DIRECTION),
            ("(hazard ratio", "(adjusted 2 hazard ratio", PassageContradiction.NUMBER),
        ],
    )
    def test_a_one_sided_edit_is_rejected(
        self, old: str, new: str, reason: PassageContradiction
    ) -> None:
        match = find_passage(RESULTS_SENTENCE.replace(old, new), RESULTS_TEXT, 0.9)
        assert not match.matched
        assert match.contradiction is reason

    def test_a_negation_dropped_from_the_window_is_rejected(self) -> None:
        text = "Methods were standard. The intervention did not reduce mortality at one year."
        match = find_passage("The intervention did reduce mortality at one year.", text, 0.9)
        assert match.contradiction is PassageContradiction.NEGATION

    def test_raised_digits_are_a_mark_only_where_they_can_be_no_value(self) -> None:
        # (text, whether the superscript run in it is a citation mark; #954)
        cases = [
            ("mortality.¹² Later", True), ("mortality,¹² later", True), ("mortality¹²", True),
            ("mortality ¹² later", True), ("in 2010.¹² Later", True), ("by 20%¹² later", True),
            ("(Table 1)¹² later", True), ("mortality.² Later", True), ("mortality⁴ later", True),
            ("20%² later", True), ("“safe”¹² later", True), ("test¹² later", True),
            ("in 2010¹² later", False), ("10³ cells", False), ("5 m² later", False),
            ("an RCT¹² later", False), ("Ser¹⁵³ later", False), ("height² later", False),
            ("(T/°C)² later", False), ("lbs/in.² later", False), ("et al.² later", False),
            ("et al.¹² later", True), ("in 2010.² Later", True), ("mortality¹²⁻", False),
            ("glucose, ¹³C later", False),
            ("¹² Later", False), ("× 10 ³ later", False), ("mortality₁₂ later", False),
        ]  # fmt: skip
        for text, is_mark in cases:
            norm, offsets = normalize_with_offsets(text)
            at = next(i for i, c in enumerate(text) if c in "¹²³⁴⁵₁")
            end = _mark_end(text, norm, offsets, offsets.index(at))
            assert bool(end) is is_mark, text

    @pytest.mark.parametrize("marker", ["[15]", "[15, 16]", "[15–17]", "[3,4,7]"])
    def test_a_dropped_citation_marker_is_accepted(self, marker: str) -> None:
        # Mid-sentence, so the marker is inside the window and not cut off at an edge.
        sentence = RESULTS_SENTENCE.replace("control group", f"control group {marker}")
        match = find_passage(RESULTS_SENTENCE, "Methods were standard. " + sentence, 0.95)
        assert match.matched
        assert match.text == sentence

    def test_a_citation_marker_added_by_the_quote_is_accepted(self) -> None:
        passage = RESULTS_SENTENCE.replace("control group", "control group [15]")
        match = find_passage(passage, RESULTS_TEXT, 0.95)
        assert match.matched
        assert match.text == RESULTS_SENTENCE

    @pytest.mark.parametrize(
        ("source", "quote"),
        [
            ("[15]", "[16]"),
            ("[0.5]", ""),
            ("[-5]", ""),
            ("[95 ci]", ""),
            ("[2 to 5]", ""),
            ("[15", ""),
        ],
    )
    def test_a_bracket_that_is_no_marker_is_tested(self, source: str, quote: str) -> None:
        sentence = RESULTS_SENTENCE.replace("control group", f"control group {source}")
        passage = RESULTS_SENTENCE.replace("control group", f"control group {quote}".rstrip())
        match = find_passage(passage, "Methods were standard. " + sentence, 0.9)
        assert match.contradiction is PassageContradiction.NUMBER

    def test_only_the_best_window_is_checked(self) -> None:
        # A worse window agrees on the number; falling back to it would accept.
        passage = RESULTS_SENTENCE.replace("0.64", "0.61")
        worse = passage.replace("population, the", "population,").replace(
            "in the treatment", "in treatment"
        )
        assert find_passage(passage, worse, 0.95).matched
        match = find_passage(passage, RESULTS_TEXT + " " + worse, 0.95)
        assert not match.matched
        assert match.contradiction is PassageContradiction.NUMBER

    def test_negation_is_checked_before_direction(self) -> None:
        passage = RESULTS_SENTENCE.replace("outcome occurred", "outcome not occurred").replace(
            "fewer", "more"
        )
        match = find_passage(passage, RESULTS_TEXT, min_similarity=0.9)
        assert match.contradiction is PassageContradiction.NEGATION

    def test_a_number_is_checked_before_a_negation(self) -> None:
        passage = RESULTS_SENTENCE.replace("0.64", "0.61").replace(
            "outcome occurred", "outcome not occurred"
        )
        match = find_passage(passage, RESULTS_TEXT, min_similarity=0.9)
        assert match.contradiction is PassageContradiction.NUMBER

    def test_a_number_is_checked_before_a_word(self) -> None:
        passage = RESULTS_SENTENCE.replace("0.64", "0.61").replace("fewer", "more")
        match = find_passage(passage, RESULTS_TEXT, min_similarity=0.9)
        assert match.contradiction is PassageContradiction.NUMBER

    def test_a_below_threshold_window_carries_no_contradiction(self) -> None:
        passage = RESULTS_SENTENCE.replace("0.64", "0.61")
        match = find_passage(passage, RESULTS_TEXT, min_similarity=0.999)
        assert not match.matched
        assert match.contradiction is None

    def test_an_exact_match_is_never_checked(self) -> None:
        match = find_passage("did not reduce mortality", "It did not reduce mortality.", 0.95)
        assert match.exact and match.contradiction is None


class TestTokens:
    """What the contradiction guard compares."""

    @pytest.mark.parametrize(
        ("text", "tokens"),
        [
            ("hazard ratio, 0.64; 95% ci", ["hazard", "ratio", ",", "0.64", ";", "95", "%", "ci"]),
            ("1,204 patients", ["1", ",", "204", "patients"]),
            ("refs 3,4", ["refs", "3", ",", "4"]),
            ("refs 3, 4", ["refs", "3", ",", "4"]),
            ("[15-17]", ["[", "15", "-", "17", "]"]),
            ("0·64", ["0.64"]),
            ("a change of -0.5", ["a", "change", "of", "-0.5"]),
            ("-3 at the start", ["-3", "at", "the", "start"]),
            ("(+2)", ["(", "+2", ")"]),
            ("aged 18-65 years", ["aged", "18", "-", "65", "years"]),
            ("10mg and 10 mg", ["10", "mg", "and", "10", "mg"]),
            ("didn't", ["didn't"]),
            ("patients' data", ["patients", "'", "data"]),
            ("x ≠ y", ["x", "≠", "y"]),
            ("p<0.05.", ["p", "<", "0.05", "."]),
            ("version 2.", ["version", "2", "."]),
            # One token per character in a script without spaces (#651).
            ("第12周 ace受体", ["第", "12", "周", "ace", "受", "体"]),
            # No space parts such a character from a signed number (#946).
            ("为-0.5分", ["为", "-0.5", "分"]),
            ("为0-5分", ["为", "0", "-", "5", "分"]),
            ("", []),
        ],
    )
    def test_cuts(self, text: str, tokens: list[str]) -> None:
        assert _tokens(text) == tokens

    def test_unspaced_terms_are_spelled_as_text_is_folded(self) -> None:
        # Folding drops a dakuten, so an unfolded entry could never match (#946).
        for term in {*NUMBER_WORDS, *NEGATION_WORDS, *DIRECTION_WORDS, *UNSPACED_NEGATIONS}:
            assert normalize_with_offsets(term)[0] == term

    def test_every_listed_word_is_one_token(self) -> None:
        for word in NEGATION_WORDS | NUMBER_WORDS | DIRECTION_WORDS | ARTICLES:
            assert _tokens(word) == [word]

    def test_every_unspaced_negation_is_seen_when_dropped(self) -> None:
        for phrase in UNSPACED_NEGATIONS:
            whole = ["x", *_tokens(phrase), "y"]
            for at in range(1, len(whole) - 1):
                dropped = [*whole[:at], *whole[at + 1 :]]
                assert _contradiction(dropped, whole) is PassageContradiction.NEGATION

    @pytest.mark.parametrize(
        ("passage", "window"),
        [
            ("effective", "ineffective"),
            ("asymptomatic", "symptomatic"),
            ("likely", "unlikely"),
            ("significant", "nonsignificant"),
            ("fit", "unfit"),
        ],
    )
    def test_a_negating_prefix_on_either_side_negates(self, passage: str, window: str) -> None:
        reason = PassageContradiction.NEGATION
        assert _contradiction([passage, "x"], [window, "x"]) is reason
        assert _contradiction([window, "x"], [passage, "x"]) is reason

    def test_a_prefix_on_a_short_word_is_not_a_negation(self) -> None:
        assert _contradiction(["at", "x"], ["t", "x"]) is PassageContradiction.WORD
        assert _contradiction(["inn", "x"], ["inns", "x"]) is PassageContradiction.WORD

    @pytest.mark.parametrize(
        ("extra", "reason"),
        [
            ("not", PassageContradiction.NEGATION),
            ("2", PassageContradiction.NUMBER),
            ("less", PassageContradiction.DIRECTION),
        ],
    )
    def test_unmatched_tokens_on_either_side_count(
        self, extra: str, reason: PassageContradiction
    ) -> None:
        assert _contradiction(["did", "reduce"], ["did", extra, "reduce"]) is reason
        assert _contradiction(["did", extra, "reduce"], ["did", "reduce"]) is reason
        assert _contradiction(["did", "reduce"], ["did", "reduce"]) is None

    def test_negation_outranks_direction(self) -> None:
        reason = _contradiction(["did", "not", "reduce", "more"], ["did", "reduce", "less"])
        assert reason is PassageContradiction.NEGATION

    @pytest.mark.parametrize(
        ("passage", "window", "reworded"),
        [
            ("in the inb group", "in the ei group", True),  # replaced
            ("group a improved", "group b improved", True),  # "a" is a name here
            ("inb group and", "the group and", True),  # a name for an article
            ("sex and age", "age and sex", True),  # moved
            ("x was seen", "was seen x", True),  # moved
            ("a group and x", "the group and x", False),  # articles
            ("the x and y", "x and the y", False),  # an article moved
            ("x and and y", "x and y", False),  # doubled
            ("x y", "x also y", False),  # dropped
            ("x anti body y", "x antibody y", False),  # parted
            ("x + / - y", "x ± y", False),  # symbols only
            ("x : y ,", "x , y :", False),  # punctuation moved
        ],
    )
    def test_a_replaced_or_moved_word_is_a_contradiction(
        self, passage: str, window: str, reworded: bool
    ) -> None:
        reason = PassageContradiction.WORD if reworded else None
        assert _contradiction(passage.split(), window.split()) is reason
        assert _contradiction(window.split(), passage.split()) is reason

    def test_one_word_left_out_or_doubled_is_never_a_replaced_one(self) -> None:
        # The greedy alignment must not read a benign edit as a moved word.
        for sentence in SENTENCES:
            words = _tokens(normalize_with_offsets(sentence)[0])
            for at, word in enumerate(words):
                for edited in (words[:at] + words[at + 1 :], words[:at] + [word] + words[at:]):
                    assert _contradiction(edited, words) is not PassageContradiction.WORD
                    assert _contradiction(words, edited) is not PassageContradiction.WORD

    @pytest.mark.parametrize(
        ("passage", "window", "reason"),
        [
            # No stemming, no typo tolerance (docs/DECISIONS.md, #632).
            (["increases"], ["increased"], PassageContradiction.DIRECTION),
            (["did", "not"], ["didn't"], PassageContradiction.NEGATION),
            (["superioer"], ["superior"], PassageContradiction.DIRECTION),
            (["tumor"], ["tumour"], PassageContradiction.WORD),
        ],
    )
    def test_a_near_spelling_is_not_forgiven(
        self, passage: list[str], window: list[str], reason: PassageContradiction
    ) -> None:
        assert _contradiction([*passage, "x"], [*window, "x"]) is reason


# What CONTRADICTION_RULES_VERSION versions: the guard's functions and the data
# they read. A rule someone has to remember to bump is pinned, as
# RENDERER_VERSION is (tests/test_renderer_version.py).
_GUARD_FUNCTIONS = (
    "find_passage",
    "_tokens",
    "_tokens_beside",
    "_word_past",
    "_contradiction",
    "_is_negation",
    "_starts_past_negation",
    "_powers",
    "_mark_end",
    "_letters_before",
    "_marked_tokens",
    "_touches_negation",
    "_is_unlisted_script",
    "_negates",
    "_rewords",
    "_without_citation_markers",
    "_citation_marker_end",
    "_is_mark",
    "_is_word_char",
    "_is_letter",
)
_GUARD_DATA = (
    "NEGATION_WORDS",
    "UNSPACED_NEGATIONS",
    "NEGATING_PREFIXES",
    "NEGATED_WORD_MIN_LENGTH",
    "DIRECTION_WORDS",
    "NUMBER_WORDS",
    "ARTICLES",
    "_DECIMAL_POINTS",
    "_CITATION_MARKER_SEPARATORS",
    "_FIRST_LISTED_UNSPACED",
    "_CLAUSE_ENDS",
    "_SENTENCE_ENDS",
    "_SUPERSCRIPT_DIGITS",
    "_MARKED_PUNCTUATION",
    "MARKED_WORD_MIN_LETTERS",
    "_POWER_DIGITS",
    "ELLIPSIS_MIN_DOTS",
    "CELL_SEPARATOR",
    "_PARAGRAPH_LINE_BREAKS",
    "_NEGATION_MARKS",
    "_KANA_VOICING_MARKS",
)
CONTRADICTION_RULES_PINNED = (9, "1d01fc5a393ec3fb16f4366142ac5bf77b1f04b3a71084786288bfd499f3154c")


def _guard_digest() -> str:
    """SHA-256 over the guard's code (docstrings and comments aside) and data.

    Tokens, not ``ast.dump``, whose output changed in Python 3.13: the digest
    must agree on every interpreter CI runs.
    """
    source = Path(passage_match.__file__).read_text(encoding="utf-8")
    functions = {
        node.name: node
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name in _GUARD_FUNCTIONS
    }
    assert set(functions) == set(_GUARD_FUNCTIONS)
    parts = []
    for name in _GUARD_FUNCTIONS:
        segment = ast.get_source_segment(source, functions[name])
        assert segment is not None
        parts.append(repr(normalised_tokens(segment)))
    for name in _GUARD_DATA:
        value = getattr(passage_match, name)
        if isinstance(value, dict):
            value = sorted(value.items())
        elif isinstance(value, frozenset):
            value = sorted(value)
        parts.append(f"{name}={value!r}")
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def test_the_contradiction_rules_version_moves_with_the_rules() -> None:
    """Fails on any change to the guard until the version is bumped (or not) and re-pinned."""
    assert (CONTRADICTION_RULES_VERSION, _guard_digest()) == CONTRADICTION_RULES_PINNED


@pytest.mark.parametrize("repeats", [5, 6, 20])
@pytest.mark.parametrize("clean_first", [False, True])
def test_passed_over_occurrences_do_not_crowd_out_clean_place(
    repeats: int, clean_first: bool
) -> None:
    """Regression test for #972: passed-over occurrences must not cast seed votes."""
    quote = "Serious adverse events increased mortality in the older patients"
    negated = "No serious adverse events increased mortality in the older patients¹². "
    clean = "In men serious adverse events, increased mortality in the older patients."
    text = f"{clean} {repeats * negated}" if clean_first else f"{repeats * negated}{clean}"

    match = passage_match.find_passage(quote, text, 0.95)
    assert match.matched
    assert match.text == "serious adverse events, increased mortality in the older patients."
    assert match.contradiction is None
    assert match.similarity >= 0.95


@pytest.mark.parametrize(("skipped", "kept"), [(0, 1), (1, 0)])
def test_only_the_seeds_inside_a_passed_over_occurrence_lose_their_vote(
    skipped: int, kept: int
) -> None:
    """A seed at an occurrence's first position is skipped, one just past its end votes."""
    quote = "alpha beta gamma delta epsilon"
    text = f"some words before {quote}{quote}"  # back to back: no space between
    starts = [text.index(quote), text.index(quote) + len(quote)]
    anchors = passage_match._candidate_anchors(quote, text, 0, passed_over=[starts[skipped]])
    assert anchors == [starts[kept]]
