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

"""Tests for ``bmlib.fulltext._titles`` — issue #56.

A junk metadata title has one property every shape of it shares, whether or
not anyone sampled that shape: it is not printed in the document. So the rule
is not "does this look like junk" but "does the document itself say this",
and what these tests pin is the normalisation that decides when two spellings
of a title are the same string, plus the two cases where the question cannot
be asked at all.

The measured half — which junk shapes survive corroboration, and at what rate
— lives in ``tests/test_pdf_metadata_titles.py`` against the committed
corpus. These are the unit cases.
"""

from __future__ import annotations

import logging
import unicodedata

from bmlib.fulltext._titles import accepted_metadata_title, looks_like_junk, normalise

_PAGE = "Effects of aspirin on outcomes\nJane Smith, John Doe\nAbstract\nWe studied 400 adults."


class TestTheNormaliserAbsorbsTypesettingNotMeaning:
    def test_case_and_terminal_period_do_not_separate_a_title_from_itself(self) -> None:
        assert normalise("Effects of Aspirin.") == normalise("effects of aspirin")

    def test_an_en_dash_and_a_hyphen_normalise_alike(self) -> None:
        assert normalise("dose–response") == normalise("dose-response")

    def test_diacritics_fold(self) -> None:
        assert normalise("thérapie") == normalise("therapie")

    def test_a_ligature_is_decomposed(self) -> None:
        """PyMuPDF usually decodes these, but not always, and a title that
        differs from its printed form by one glyph is still the same title."""
        assert normalise("eﬃcacy") == normalise("efficacy")

    def test_a_title_wrapped_across_lines_joins_on_a_space(self) -> None:
        assert normalise("Randomised\ncontrolled trial") == "randomised controlled trial"

    def test_a_hyphen_at_a_line_break_is_closed_up_not_spaced(self) -> None:
        """Typesetting hyphenation. Joining on a space instead leaves
        ``con trolled``, the metadata title is then not contained in the page,
        and a perfectly good title is rejected with nothing explaining it."""
        assert normalise("Randomised con-\ntrolled trial") == "randomised controlled trial"

    def test_a_real_hyphenated_word_keeps_its_two_tokens(self) -> None:
        """The line-break rule must not reach an ordinary hyphen: closing up
        ``dose-response`` mid-line would make it a token the page never has.
        """
        assert normalise("dose-response study") == "dose response study"

    def test_punctuation_and_runs_of_space_collapse(self) -> None:
        assert normalise("  Aspirin:   a  review!  ") == "aspirin a review"

    def test_text_with_no_word_characters_normalises_to_nothing(self) -> None:
        assert normalise("### —— ###") == ""


class TestAMetadataTitleIsBelievedOnlyWhereTheDocumentSaysIt:
    def test_a_title_printed_on_page_one_is_accepted(self) -> None:
        """The negative control. Without it, a rule that rejects everything
        passes every other test in this class."""
        title = "Effects of aspirin on outcomes"
        assert accepted_metadata_title({"title": title}, _PAGE) == title

    def test_a_title_the_page_never_mentions_is_rejected(self) -> None:
        assert accepted_metadata_title({"title": "Microsoft Word - ms.docx"}, _PAGE) is None

    def test_the_title_is_returned_as_given_not_as_normalised(self) -> None:
        """The normalised form is the comparison, not the value: a caller
        wants the title the document carries, capitals and punctuation
        included."""
        assert (
            accepted_metadata_title({"title": "  Effects of Aspirin on Outcomes.  "}, _PAGE)
            == "Effects of Aspirin on Outcomes."
        )

    def test_a_title_typeset_across_two_lines_is_still_corroborated(self) -> None:
        page = "Effects of aspirin\non outcomes\nJane Smith"
        title = "Effects of aspirin on outcomes"
        assert accepted_metadata_title({"title": title}, page) == title

    def test_a_blank_title_is_rejected(self) -> None:
        assert accepted_metadata_title({"title": "   "}, _PAGE) is None

    def test_a_missing_title_key_is_rejected(self) -> None:
        assert accepted_metadata_title({}, _PAGE) is None

    def test_a_title_with_no_word_characters_is_rejected(self) -> None:
        """The outcome, whichever guard delivers it. Today that is the
        backstop — zero words is fewer than three — not the dedicated
        ``if not wanted``; the test below is the one that isolates it."""
        assert accepted_metadata_title({"title": "### ###"}, _PAGE) is None

    def test_the_empty_normalisation_guard_stands_on_its_own(self, monkeypatch) -> None:
        """The one case only the ``if not wanted`` guard covers.

        It is masked twice: the backstop rejects a zero-word title first, and
        anchoring would reject it afterwards anyway — two spaces cannot occur
        in a page joined by single ones. Neither helps when the *page* is also
        empty: that takes the unrunnable-check path, which hands the title
        straight back, so an image-only scan whose ``/Title`` is "###" would
        be titled "###".

        The backstop is neutralised here so the guard is exercised alone;
        without that it sits at 0% coverage, reading exactly like the dead
        code a tidying pass deletes.
        """
        import bmlib.fulltext._titles as titles_module

        monkeypatch.setattr(titles_module, "looks_like_junk", lambda title: False)
        assert accepted_metadata_title({"title": "### ###"}, "") is None
        assert accepted_metadata_title({"title": "—•—"}, "   \n  ") is None

    def test_a_punctuation_only_title_is_rejected_on_an_empty_page(self) -> None:
        """The same case with nothing neutralised — the behaviour a caller
        actually gets, whichever guard delivers it."""
        assert accepted_metadata_title({"title": "### ###"}, "") is None

    def test_a_page_with_no_text_accepts_the_metadata_title(self) -> None:
        """An image-only scan makes corroboration a test that *cannot be run*,
        not one that failed — the same distinction the samplers draw between
        an unmeasured probe and a failed one. Rejecting here would blank the
        title of every scanned paper, whose metadata is the only title signal
        that exists."""
        title = "Effects of aspirin on outcomes"
        assert accepted_metadata_title({"title": title}, "") == title
        assert accepted_metadata_title({"title": title}, "   \n \n ") == title


class TestCorroborationIsAnchoredToWholeTokens:
    """Containment compares token sequences, not raw substrings.

    ``normalise`` exists to reduce both sides to tokens; an unanchored
    ``in`` test throws those boundaries away and matches inside a word. Every
    case below is a false *accept* — the direction issue #56 exists to
    prevent — and each one passed before the padding went in.
    """

    def test_a_title_starting_inside_a_page_word_is_rejected(self) -> None:
        """No page token is "art"; the match ran inside "heart"."""
        page = "A heart in medicine and other essays\nJane Smith"
        assert accepted_metadata_title({"title": "art in medicine"}, page) is None

    def test_a_title_ending_inside_a_page_word_is_rejected(self) -> None:
        page = "On the study of foobar\nJane Smith"
        assert accepted_metadata_title({"title": "the study of foo"}, page) is None

    def test_a_metadata_title_truncated_mid_word_is_rejected(self) -> None:
        """The shape that matters. Producers truncate ``/Title`` routinely —
        Word's first-line heuristic, typesetter job tickets capped at 32 or 64
        characters — and an unanchored test returned the fragment verbatim
        *and* with full confidence, so it beat the font-size fallback that
        would have recovered the complete line off the page.

        The corpus holds no such row, so this class is unmeasured rather than
        shown safe; that is why it is pinned here.
        """
        page = "Effects of aspirin on cardiovascular outcomes\nJane Smith"
        cut = "Effects of aspirin on cardiovascul"
        assert accepted_metadata_title({"title": cut}, page) is None

    def test_a_whole_token_prefix_of_the_page_title_is_still_accepted(self) -> None:
        """The negative control: anchoring must reject only *partial tokens*.
        A title that is a whole-token prefix of what page 1 prints — a
        subtitle dropped from the metadata — is corroborated exactly as
        before, and this test fails if the padding is written as an equality
        or a startswith."""
        page = "Effects of aspirin on outcomes: a randomised trial\nJane Smith"
        title = "Effects of aspirin on outcomes"
        assert accepted_metadata_title({"title": title}, page) == title

    def test_a_title_at_the_very_start_and_end_of_the_page_is_accepted(self) -> None:
        """The padding must not cost the boundary cases it brackets: a page
        whose entire text *is* the title has no space on either side of it."""
        title = "Effects of aspirin on outcomes"
        assert accepted_metadata_title({"title": title}, title) == title


class TestTheOneBackstopMember:
    """A title of fewer than three words is not an article title.

    Measured over the 325 real PDFs in ``tests/data/pdf_metadata_titles.json``:
    it rejects no row whose metadata title matched its record, and the shortest
    genuine title measured is five words.

    It is kept as **defence-in-depth, not as a member the corpus still earns**.
    The one row that admitted it — "Nepal Journ" — is now rejected by anchored
    containment on its own, so the threshold rescues nothing corroboration does
    not already reject. What it still covers is a short but *complete* junk
    string page 1 prints, which anchoring cannot catch; the corpus shows no
    such row, so that cover is argued rather than measured. See the constant's
    own comment in ``bmlib/fulltext/_titles.py``.
    """

    def test_the_row_that_admitted_the_member_is_rejected(self) -> None:
        """The row the threshold was earned on. It is now over-determined —
        anchored containment rejects "Nepal Journ" too, since "journ" is not
        the whole token "journal" — so this pins the outcome, not the member.
        ``test_the_backstop_alone_rejects_a_short_printed_title`` below is the
        one that isolates the member itself.
        """
        page = "Nepal Journal of Medical Sciences\nEffects of aspirin on outcomes\nJane Smith"
        assert accepted_metadata_title({"title": "Nepal Journ"}, page) is None

    def test_the_backstop_alone_rejects_a_short_printed_title(self) -> None:
        """The cover anchoring does *not* provide, and the only case that
        isolates this member: a short junk string page 1 prints in full, as
        whole tokens. Corroboration accepts it — the page really does say
        "Layout 1" — so the threshold is the only thing rejecting it.

        Delete ``_MIN_TITLE_WORDS`` and this is the test that fails.
        """
        page = "Layout 1\nEffects of aspirin on outcomes\nJane Smith"
        assert accepted_metadata_title({"title": "Layout 1"}, page) is None

    def test_a_bare_job_number_is_junk(self) -> None:
        assert looks_like_junk("52561798") is True

    def test_a_two_word_title_is_junk(self) -> None:
        assert looks_like_junk("Layout 1") is True

    def test_a_three_word_title_is_not(self) -> None:
        """The threshold sits below every genuine title in the corpus, whose
        shortest is five words — not tuned up against the junk."""
        assert looks_like_junk("Aspirin in stroke") is False

    def test_a_real_title_is_not_junk(self) -> None:
        """The negative control on the backstop itself."""
        assert looks_like_junk("Effects of aspirin on outcomes") is False

    def test_the_backstop_is_consulted_before_the_page(self, monkeypatch) -> None:
        import bmlib.fulltext._titles as titles_module

        monkeypatch.setattr(titles_module, "looks_like_junk", lambda title: True)
        # Both a page that prints the title and a page with no text at all:
        # neither may rescue a title the backstop has rejected.
        metadata = {"title": "Effects of aspirin"}
        assert accepted_metadata_title(metadata, "Effects of aspirin") is None
        assert accepted_metadata_title(metadata, "") is None


class TestARejectionSaysWhy:
    """``str | None`` is the right return — every caller asks one binary
    question — but it collapses four unrelated reasons into one ``None``, and
    the party who wanted them is the human debugging why a title vanished from
    one PDF. DEBUG is where they get them.

    Each assertion matches a phrase unique to the line that emits it. A bare
    substring like the title itself would pass against any of the six, which
    is exactly the vacuous log assertion this repo has been bitten by.
    """

    @staticmethod
    def _reason(caplog) -> str:
        return " | ".join(record.getMessage() for record in caplog.records)

    def test_a_junk_shape_says_so(self, caplog) -> None:
        with caplog.at_level(logging.DEBUG, logger="bmlib.fulltext._titles"):
            accepted_metadata_title({"title": "Layout 1"}, _PAGE)
        assert "matched a known junk shape" in self._reason(caplog)

    def test_an_uncorroborated_title_says_it_is_not_printed(self, caplog) -> None:
        with caplog.at_level(logging.DEBUG, logger="bmlib.fulltext._titles"):
            accepted_metadata_title({"title": "Microsoft Word - ms.docx"}, _PAGE)
        assert "is not printed on page 1" in self._reason(caplog)

    def test_an_unreadable_page_is_distinguished_from_an_empty_one(self, caplog) -> None:
        """The two uncheckable cases answer oppositely, so a reader debugging
        a blank title has to be able to tell which one fired."""
        title = "Effects of aspirin on outcomes"
        with caplog.at_level(logging.DEBUG, logger="bmlib.fulltext._titles"):
            accepted_metadata_title({"title": title}, None)
        assert "could not be read" in self._reason(caplog)

        caplog.clear()
        with caplog.at_level(logging.DEBUG, logger="bmlib.fulltext._titles"):
            accepted_metadata_title({"title": title}, "")
        assert "carries no text" in self._reason(caplog)

    def test_an_accepted_title_logs_no_rejection(self, caplog) -> None:
        """The negative control. Every phrase above must be absent when the
        page corroborates, or the assertions are matching noise."""
        with caplog.at_level(logging.DEBUG, logger="bmlib.fulltext._titles"):
            assert accepted_metadata_title({"title": "Effects of aspirin on outcomes"}, _PAGE)
        assert "rejected" not in self._reason(caplog)


class TestALineNumberedManuscriptStillCorroborates:
    """Preprint servers number the lines of a submitted manuscript, and
    PyMuPDF reports each number as its own line — *between* the lines of the
    title it sits beside.

    Measured over 130 matched rows, this was the only wrongly rejected title,
    and it is a whole class of document rather than one file: every
    line-numbered preprint whose title wraps. Over #503's ``/pubs`` redraw
    it is 5 of 164 conclusive matched rows, enough that ship rule 1 now fails
    without it (over the first 235 rows only the 3% bound beside it did); its
    ``$`` anchor and digit bounds still rest on
    these tests alone.
    """

    def test_a_title_split_by_line_numbers_is_accepted(self) -> None:
        page = (
            "Coordinated leaf hydraulic thresholds maintain virtually null\n"
            "1\n"
            "stomatal safety margins in poplar despite genetic variation\n"
            "2\n"
            "and nutrient-induced phenotypic plasticity\n"
            "3\n"
            "Authors: D Chassagnaud, L Bezon\n"
        )
        title = (
            "Coordinated leaf hydraulic thresholds maintain virtually null stomatal "
            "safety margins in poplar despite genetic variation and nutrient-induced "
            "phenotypic plasticity"
        )
        assert accepted_metadata_title({"title": title}, page) == title

    def test_a_hyphenated_word_split_across_a_numbered_break_still_closes_up(self) -> None:
        """The two rules have to compose: the line number is removed first,
        and the hyphen then meets the break it was always adjacent to."""
        page = "Randomised con-\n7\ntrolled trial\n"
        assert accepted_metadata_title({"title": "Randomised controlled trial"}, page) == (
            "Randomised controlled trial"
        )

    def test_a_number_inside_a_line_is_not_stripped(self) -> None:
        """Only a line that is *nothing but* a number goes. "Phase 3 trial of
        BNT162b2" must keep every token it has."""
        page = "Phase 3 trial of BNT162b2\nJane Smith\n"
        assert accepted_metadata_title({"title": "Phase 3 trial of BNT162b2"}, page) == (
            "Phase 3 trial of BNT162b2"
        )

    def test_a_line_starting_with_a_number_is_not_stripped(self) -> None:
        """The ``$`` anchor. ``^[ \\t]*\\d{1,4}.*$`` — strip any line *starting*
        with a number — survived the whole suite, because the existing guard
        puts its number mid-line.

        A wrapped title whose continuation begins with a numeral is common
        ("30-day mortality…", "2019 novel coronavirus…", "5-year survival…"),
        and under that mutation the line is deleted from the page side and a
        perfectly good title is rejected. The corpus carries 238 match-bucket
        page-1 lines of this shape as affiliation markers ("1Department of…"),
        so it is only luck that none of them lands inside a title.
        """
        page = "Effects of aspirin on\n30-day mortality after stroke\nJane Smith"
        title = "Effects of aspirin on 30-day mortality after stroke"
        assert accepted_metadata_title({"title": title}, page) == title

    def test_a_four_digit_line_number_is_stripped(self) -> None:
        """The upper bound. ``\\d{1,3}`` survived the suite; continuous journal
        pagination reaches four digits routinely, and the corpus holds three
        standalone four-digit lines."""
        page = "Randomised controlled\n1024\ntrial of aspirin"
        title = "Randomised controlled trial of aspirin"
        assert accepted_metadata_title({"title": title}, page) == title

    def test_a_longer_run_of_digits_is_left_alone(self) -> None:
        """The lower bound, and the reason there is one. ``\\d{1,9}`` also
        survived — but a five-digit-plus run alone on a line is an accession
        or a job number, not pagination, and deleting it would let a metadata
        title match a page whose distinguishing token had been removed."""
        page = "85603982\nEffects of aspirin on outcomes"
        title = "85603982 Effects of aspirin"
        assert accepted_metadata_title({"title": title}, page) == title

    def test_a_page_of_only_line_numbers_still_reads_as_having_no_text(self) -> None:
        """Stripping must not turn a page into an empty one that then accepts
        an uncorroborated title by the image-only-scan rule... which is
        exactly what it does, and is correct: a page whose entire extractable
        content is line numbers carries no title to check against either."""
        assert accepted_metadata_title({"title": "Effects of aspirin"}, "1\n2\n3\n") == (
            "Effects of aspirin"
        )


class TestATitleInAScriptWithoutSpaces:
    """#931: each letter of a script written without spaces is a word.

    Before, ``normalise`` kept only ``[a-z0-9]`` runs, so a Chinese title
    normalised to nothing and was refused however long it was.
    """

    def test_each_han_character_is_a_token(self) -> None:
        assert normalise("新冠病毒研究") == "新 冠 病 毒 研 究"

    def test_han_beside_latin_splits_at_the_script(self) -> None:
        assert normalise("COVID-19患者") == "covid 19 患 者"

    def test_kana_punctuation_is_a_separator_not_a_word(self) -> None:
        """The katakana middle dot is punctuation, so it separates and is not
        counted; プ folds to フ as NFKD drops its mark, as it drops an accent."""
        assert normalise("ケア・プラン") == "ケ ア フ ラ ン"

    def test_a_han_title_of_three_characters_or_more_is_not_junk(self) -> None:
        assert looks_like_junk("新冠病毒") is False

    def test_a_three_character_han_title_is_not_junk(self) -> None:
        """The floor itself: three characters are three words."""
        assert looks_like_junk("糖尿病") is False

    def test_above_the_bmp_the_range_alone_decides(self) -> None:
        """U+2EBF0 (Extension I) and U+323AF, the last code point of the range,
        are tokens though Python 3.11's tables lack them; U+323B0 (Extension J)
        lies past the range and separates."""
        assert normalise("\U0002ebf0\U000323af\U000323b0") == "\U0002ebf0 \U000323af"

    def test_a_default_title_on_an_image_only_page_is_accepted(self) -> None:
        """As in English: with no page text to check against, only a measured
        junk shape is refused, and the corpus holds no CJK default title
        (``looks_like_junk``'s members are earned, not listed)."""
        assert accepted_metadata_title({"title": "新建文档"}, "") == "新建文档"

    def test_a_two_character_han_title_is_junk(self) -> None:
        """The three-word floor counts characters here, as it counts words in English."""
        assert looks_like_junk("研究") is True

    def test_a_chinese_title_printed_on_page_one_is_accepted(self) -> None:
        page = "中华医学杂志\n新冠肺炎患者的研究\n张三"
        title = "新冠肺炎患者的研究"
        assert accepted_metadata_title({"title": title}, page) == title

    def test_a_chinese_title_the_page_never_prints_is_rejected(self) -> None:
        page = "中华医学杂志\n糖尿病的治疗\n张三"
        assert accepted_metadata_title({"title": "新冠肺炎患者的研究"}, page) is None

    def test_a_title_cut_inside_a_run_of_han_is_accepted(self) -> None:
        """The known limit (the shortcut note in ``accepted_metadata_title``):
        no word boundary falls inside Han, so anchoring cannot catch the cut."""
        page = "重症新冠肺炎患者的研究"
        assert accepted_metadata_title({"title": "新冠肺炎患者"}, page) == "新冠肺炎患者"


class TestATitleInGreekCyrillicOrHangul:
    """#940: the letters of Greek, Cyrillic and Hangul join a word.

    Before, each was a separator, so a Russian, Ukrainian, Greek or Korean
    title normalised to nothing and was refused however long it was. Every
    title here is a real article's, as its Crossref record gives it, and every
    page is page 1 of that article's PDF as PyMuPDF reads it (read
    2026-12-22); ``tests/data/pdf_metadata_titles.json`` holds no row in
    these scripts.
    """

    #: Генетика, 2019, doi:10.1134/s001667581908006x.
    RUSSIAN = "Молекулярно-генетическое исследование фенилкетонурии у пациентов из Грузии"

    #: Нервно-мышечные болезни, 2023, doi:10.17650/2222-8721-2023-13-4-30-48.
    RUSSIAN_WRAPPED = (
        "Безопасность и эффективность авалглюкозидазы альфа по сравнению с "
        "алглюкозидазой альфа у пациентов с болезнью Помпе с поздним началом: "
        "рандомизированное многоцентровое исследование III фазы COMET"
    )
    RUSSIAN_WRAPPED_PAGE = (
        "30\n4’2023\nТОМ 13    VOL. 13\nНервно-мышечные БО Л Е З Н И\n"
        "Neuromuscular DISEASES\nОригинальные исследования | Original reports\n"
        "Безопасность и эффективность авалглюкозидазы \n"
        "альфа по сравнению с алглюкозидазой альфа  \n"
        "у пациентов с болезнью Помпе с поздним \n"
        "началом: рандомизированное многоцентровое \n"
        "исследование III фазы COMET*\n"
        "Дж. Диас-Манера1–3, П.С. Кишнани4, Х. Кушлаф5"
    )

    #: Шпитальна хірургія, 2017, doi:10.11603/2414-4533.2017.4.8313.
    UKRAINIAN = (
        "Клінічна ефективність у віддалений період відновлювального лікування "
        "хворих з ішемічною хворобою серця після хірургічної реваскуляризації хворих"
    )
    UKRAINIAN_PAGE = (
        "ISSN 1681–2778. ШПИТАЛЬНА ХІРУРГІЯ. Журнал імені Л. Я. Ковальчука. 2017. № 4\n"
        "27\nОРИГІНАЛЬНІ ДОСЛІДЖЕННЯ\nУДК 616.12-005.4-06-089\n"
        "DOI 10.11603/2414-4533.2017.4.8313\n© О. В. КОЛОДЕНКО \n"
        "Клінічна ефективність у віддалений період відновлювального \n"
        "лікування хворих з ішемічною хворобою серця після хірургічної \n"
        "реваскуляризації хворих\n"
        "Мета роботи: вивчити клінічну ефективність у віддалений період"
    )

    #: Psychology: the Journal of the Hellenic Psychological Society, 2023,
    #: doi:10.12681/psy_hps.30963.
    GREEK = (
        "Καθυστερημένη αναζήτηση φροντίδας στην κατάθλιψη. "
        "Αντιλήψεις ασθενών με καταθλιπτική διαταραχή"
    )

    #: Το Βήμα του Ασκληπιού, 2015, doi:10.18780/va.v14i1.482: the PDF's own
    #: ``/Title``, the one real metadata title in Greek among 54 PDFs read.
    GREEK_METADATA = (
        "Γνώσεις και στάσεις των επαγγελματιών υγείας στη χρήση των εναλλακτικών θεραπειών"
    )
    GREEK_METADATA_PAGE = (
        "ΤΟ ΒΗΜΑ ΤΟΥ ΑΣΚΛΗΠΙΟΥ® \nΤόμος 14, Τεύχος 1 (Ιανουάριος - Μάρτιος 2015) \n"
        "Σελίδα | 61  \n \nISSN: 2241-6005 \n_ΕΡΕΥΝΑ_ \n \n"
        "Γνώσεις και στάσεις των επαγγελματιών υγείας στη χρήση των \n"
        "εναλλακτικών θεραπειών \n"
        "Ανδρικόπουλος Αλέξανδρος1, Ρεκλείτη Μαρία2, Σαρίδη Μαρία3"
    )

    #: Approaches, 2011, doi:10.56883/aijmt.2011.511. Its page prints Δ as
    #: U+2206 INCREMENT and μ as U+00B5 MICRO SIGN.
    GREEK_INCREMENT = (
        "Μουσικοτροπώντας: Η Μουσική Πράξη ως Υγεία και Θεραπεία "
        "μέσα από μια Διεπιστημονική Προοπτική"
    )
    GREEK_INCREMENT_PAGE = (
        "© Approaches / ΕΕΜΑΠΕ 2011 \n ISSN: 1791-9622 \n \n91 \n \n"
        "Μουσικοτροπώντας: Η Μουσική Πράξη ως \n"
        "Υγεία και Θεραπεία \u00b5έσα από \u00b5ια \n"
        "\u2206ιεπιστη\u00b5ονική Προοπτική \n"
        "Γιώργος Τσίρης & \u2206ή\u00b5ητρα Παπασταύρου \nΠερίληψη "
    )

    #: Public Health Weekly Report, 2025, doi:10.56786/phwr.2025.18.33.1.
    KOREAN = "쯔쯔가무시증 환자 신고 기준 개정 전‧후의 환자 현황 비교"
    KOREAN_PAGE = (
        "www.phwr.org\u2003 Vol 18, No 33, 2025\n1223\n서      론\n"
        "쯔쯔가무시증(scrub typhus)은 쯔쯔가무시균(Orientia \n"
        "tsutsugamushi)에 감염된 털진드기의 유충이 성장을 위해 숙\n"
        "주동물(사람 등)에 붙어 체액을 섭취하는 과정에서 감염되는 \n"
        "급성 발열성 질환이다.\n"
        "쯔쯔가무시증 환자 신고 기준 개정 전‧후의 환자 현황 비교\n"
        "남호진1 \n, 임슬기1 "
    )

    #: Public Health Weekly Report, 2022, doi:10.56786/phwr.2022.15.43.2734.
    #: The record has U+00B7 MIDDLE DOT where the page has U+318D HANGUL
    #: LETTER ARAEA.
    KOREAN_ARAEA = "뇌졸중 환자 코호트\u00b7레지스트리 구축을 통한 질환 관리 연구 성과"
    KOREAN_ARAEA_PAGE = (
        "www.phwr.org  Vol 15, No 43, 2022\n2734\n서      론\n"
        "뇌졸중 환자 코호트\u318d레지스트리 구축을 통한 질환 관리 연구 성과\n"
        "이응준1, 김도연2, 정한영1"
    )

    def test_a_russian_title_keeps_its_words(self) -> None:
        """й folds to и as é folds to e: NFKD splits off the breve, and both
        sides of the comparison lose it alike."""
        assert normalise(self.RUSSIAN) == (
            "молекулярно генетическое исследование фенилкетонурии у пациентов из грузии"
        )
        assert normalise("Клинический случай") == "клиническии случаи"

    def test_a_greek_title_keeps_its_words_without_their_accents(self) -> None:
        assert normalise(self.GREEK) == (
            "καθυστερημενη αναζητηση φροντιδασ στην καταθλιψη "
            "αντιληψεισ ασθενων καταθλιπτικη διαταραχη"
        )

    def test_a_greek_word_of_one_or_two_letters_is_dropped(self) -> None:
        """The price of the symbol rule below: ``με`` above, ``η`` and ``το``
        here, from the title and the page alike."""
        assert normalise("Η υγεία και το παιδί") == "υγεια και παιδι"

    def test_a_final_sigma_is_a_sigma(self) -> None:
        """A page that sets the title in capitals has no final sigma to tell
        apart, and Rust lowercases Σ to σ wherever it stands; ς is read as σ
        so that the capitals and the running text agree in both languages."""
        assert normalise(self.GREEK.upper()) == normalise(self.GREEK)
        assert normalise("ΦΡΟΝΤΙΔΑΣ") == normalise("φροντίδας") == "φροντιδασ"

    def test_a_korean_title_keeps_its_words(self) -> None:
        """NFKD spells a syllable as its jamo, so the comparison form is jamo;
        composed again it is the title's words. ‧ (U+2027) separates."""
        assert unicodedata.normalize("NFC", normalise(self.KOREAN)) == (
            "쯔쯔가무시증 환자 신고 기준 개정 전 후의 환자 현황 비교"
        )

    def test_a_syllable_and_its_jamo_are_one_spelling(self) -> None:
        """A PDF may spell 한 as one syllable or as three conjoining jamo."""
        assert normalise("\ud55c\uae00 연구") == normalise(
            "\u1112\u1161\u11ab\u1100\u1173\u11af 연구"
        )

    def test_a_greek_letter_alone_or_in_a_pair_is_a_symbol(self) -> None:
        """As before #940: an English title's α and γδ still separate."""
        assert normalise("TGF-β1 signalling") == "tgf 1 signalling"
        assert normalise("NF-κB and IFNγ in γδ T cells") == "nf b and ifn in t cells"
        assert normalise("ΑΒΓ") == "αβγ"

    def test_a_title_whose_metadata_lost_its_greek_letter_is_still_accepted(self) -> None:
        """Rows PMC12786485 and 10.1101/2024.08.08.607175 of the corpus: the
        ``/Title`` dropped the β the page prints, and a page prints α from a
        symbol font as U+F061. Both are accepted today and stay so."""
        title = "Ineffective Erythropoiesis Markers in -Thalassemia: A Systematic Review"
        page = "Ineffective Erythropoiesis Markers in β-Thalassemia: A\nSystematic Review"
        assert accepted_metadata_title({"title": title}, page) == title
        title = "FACT-(H3-H4) complex stimulates Pol α activity to coordinate DNA synthesis"
        page = "FACT-(H3-H4) complex stimulates Pol \uf061 activity to coordinate DNA\nsynthesis"
        assert accepted_metadata_title({"title": title}, page) == title

    def test_letters_and_digits_of_these_scripts_join_ascii_in_one_word(self) -> None:
        assert normalise("COVID-19 у детей") == "covid 19 у детеи"
        assert normalise("Οι ασθενείς με COVID19λοίμωξη") == "ασθενεισ covid19λοιμωξη"
        assert normalise("ИЛ-6 и IgG4-связанные") == "ил 6 и igg4 связанные"

    def test_punctuation_inside_the_ranges_still_separates(self) -> None:
        """The ranges hold more than letters: the Greek question mark and ano
        teleia, the Cyrillic thousands sign."""
        assert normalise("ναι\u037eοχι\u0387ίσως") == "ναι οχι ισωσ"
        assert normalise("а\u0482б") == "а б"

    def test_a_combining_cyrillic_mark_is_dropped_not_a_separator(self) -> None:
        """U+0483 COMBINING CYRILLIC TITLO has a combining class, as an accent has."""
        assert normalise("а\u0483б") == "аб"

    def test_other_scripts_still_separate(self) -> None:
        """Only these three gained tokens: a letter NFKD does not fold to
        ASCII still splits its word, and Arabic, Hebrew and Devanagari still
        normalise to nothing."""
        assert normalise("Bjørn Æsop Straße") == "bj rn sop stra e"
        assert normalise("دراسة سريرية") == ""
        assert normalise("מחקר קליני") == ""
        assert normalise("नैदानिक अध्ययन") == ""

    def test_titles_of_three_words_are_not_junk(self) -> None:
        for title in (self.RUSSIAN, self.UKRAINIAN, self.GREEK, self.KOREAN):
            assert looks_like_junk(title) is False, title

    def test_a_two_word_title_is_junk_as_in_english(self) -> None:
        assert looks_like_junk("Клинический случай") is True
        assert looks_like_junk("Κλινική μελέτη") is True
        assert looks_like_junk("환자 현황") is True

    def test_a_russian_title_wrapped_over_five_lines_is_accepted(self) -> None:
        assert (
            accepted_metadata_title({"title": self.RUSSIAN_WRAPPED}, self.RUSSIAN_WRAPPED_PAGE)
            == self.RUSSIAN_WRAPPED
        )

    def test_a_ukrainian_title_wrapped_over_three_lines_is_accepted(self) -> None:
        assert (
            accepted_metadata_title({"title": self.UKRAINIAN}, self.UKRAINIAN_PAGE)
            == self.UKRAINIAN
        )

    def test_a_korean_title_printed_on_page_one_is_accepted(self) -> None:
        assert accepted_metadata_title({"title": self.KOREAN}, self.KOREAN_PAGE) == self.KOREAN

    def test_a_greek_metadata_title_wrapped_over_two_lines_is_accepted(self) -> None:
        assert (
            accepted_metadata_title({"title": self.GREEK_METADATA}, self.GREEK_METADATA_PAGE)
            == self.GREEK_METADATA
        )

    def test_a_delta_printed_as_the_increment_sign_is_a_delta(self) -> None:
        assert normalise("\u2206ιεπιστη\u00b5ονική") == normalise("Διεπιστημονική")
        assert (
            accepted_metadata_title({"title": self.GREEK_INCREMENT}, self.GREEK_INCREMENT_PAGE)
            == self.GREEK_INCREMENT
        )

    def test_an_increment_sign_alone_is_still_a_symbol(self) -> None:
        assert normalise("\u22069-THC and \u2206\u2206Ct") == "9 thc and ct"

    def test_an_araea_between_two_words_is_an_interpunct(self) -> None:
        """NFKD would make it the jamo U+119E and join the two words."""
        assert normalise(self.KOREAN_ARAEA_PAGE.split("\n")[3]) == normalise(self.KOREAN_ARAEA)
        assert (
            accepted_metadata_title({"title": self.KOREAN_ARAEA}, self.KOREAN_ARAEA_PAGE)
            == self.KOREAN_ARAEA
        )

    def test_a_greek_title_set_in_capitals_is_accepted(self) -> None:
        """The page here is the title in capitals, not a PDF's page: no PDF
        read set its title so."""
        page = "ΨΥΧΟΛΟΓΙΑ\n" + self.GREEK.upper() + "\nΠερίληψη"
        assert accepted_metadata_title({"title": self.GREEK}, page) == self.GREEK

    def test_a_title_the_page_never_prints_is_rejected(self) -> None:
        """Another article's page: before #940 both sides kept only their
        Latin words, so a page sharing those would have matched."""
        assert accepted_metadata_title({"title": self.RUSSIAN}, self.UKRAINIAN_PAGE) is None
        assert accepted_metadata_title({"title": self.UKRAINIAN}, self.RUSSIAN_WRAPPED_PAGE) is None
        assert accepted_metadata_title({"title": self.KOREAN}, self.UKRAINIAN_PAGE) is None

    def test_a_title_cut_inside_a_word_is_rejected(self) -> None:
        """Anchoring holds here as in English: these scripts have word edges."""
        cut = self.UKRAINIAN[: self.UKRAINIAN.index("відновлювального") + 6]
        assert cut.endswith("віднов")
        assert accepted_metadata_title({"title": cut}, self.UKRAINIAN_PAGE) is None
