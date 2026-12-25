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

"""Rule-based (LLM-free) extractors for paper characteristics.

Pure functions that estimate study characteristics with keyword and regex
heuristics: study-type detection with exclusion-context guarding, sample-size
extraction with logarithmic scoring, and power-calculation / confidence-interval
signals. They produce :class:`bmlib.quality.scoring_models.DimensionScore`
objects with a full audit trail, and make a cheap pre-filter or fallback for
the LLM-based tiers in :mod:`bmlib.quality`.

Every signal reads a citation mark (``trial¹²``) as spaces (issue #957): a
JATS or HTML text prints one in raised digits (#952), which are word
characters, so it hid the phrase it is set against
(:func:`bmlib.quality._words.without_marks`). The evidence a signal records is
the text's own, marks included.

All functions are stateless and can be tested in isolation.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from typing import Any

from bmlib.quality._words import RAISED_DIGITS, without_marks
from bmlib.quality.scoring_models import (
    DIMENSION_SAMPLE_SIZE,
    DIMENSION_STUDY_DESIGN,
    DimensionScore,
)

# Priority order for study-type detection (highest evidence level first).
# quasi_experimental is checked BEFORE rct so "non-randomized trial" does not
# match RCT keywords like "randomized trial".
STUDY_TYPE_PRIORITY = [
    "systematic_review",
    "meta_analysis",
    "quasi_experimental",
    "rct",
    "pilot_feasibility",
    "interventional_single_arm",
    "cohort_prospective",
    "cohort_retrospective",
    "case_control",
    "cross_sectional",
    "case_series",
    "case_report",
]

# Default study-type keywords.
DEFAULT_STUDY_TYPE_KEYWORDS = {
    # A review that says how it searched rather than what it is (issue #453).
    "systematic_review": [
        "systematic review",
        "systematic literature review",
        "systematically searched",
        "systematically reviewed",
        "systematic search",
        "systematic literature search",
    ],
    "meta_analysis": ["meta-analysis", "meta analysis", "pooled analysis"],
    "quasi_experimental": [
        "non-randomized trial",
        "non-randomised trial",
        "nonrandomized trial",
        "nonrandomised trial",
        "quasi-experimental",
        "quasi experimental",
        "single-arm trial",
        "single arm trial",
        "open-label trial",
    ],
    "rct": [
        "randomized controlled trial",
        "randomised controlled trial",
        "RCT",
        "randomized trial",
        "randomised trial",
        "random allocation",
        "randomly assigned",
        "double-blind randomized",
        "double-blind randomised",
    ],
    "pilot_feasibility": [
        "pilot study",
        "pilot trial",
        "feasibility study",
        "feasibility trial",
        "proof-of-concept study",
        "proof of concept study",
    ],
    "interventional_single_arm": [
        "open-label",
        "open-labeled",
        "open label",
        "open labeled",
        "single-arm trial",
        "single-arm study",
        "single arm trial",
        "single arm study",
        "prospective protocol",
        "prospective intervention",
        "uncontrolled trial",
        "non-randomized trial",
        "non-randomised trial",
        "before-and-after study",
        "pre-post study",
        "pretest-posttest",
    ],
    "cohort_prospective": [
        "prospective cohort",
        "prospective study",
        "longitudinal cohort",
        "followed prospectively",
        "prospective follow-up",
        "prospective observation",
    ],
    "cohort_retrospective": ["retrospective cohort", "retrospective study"],
    "case_control": ["case-control", "case control study"],
    "cross_sectional": ["cross-sectional", "cross sectional study", "prevalence study"],
    "case_series": ["case series", "case-series"],
    "case_report": ["case report", "case study"],
}

# Regular expressions a study type also matches, beside its keywords (issue
# #367). Matched against the lowercased text, so every pattern is lowercase.
# The RCT keywords want a contiguous phrase, and an RCT abstract seldom writes
# one: it names its design with the modifiers in between ("a randomized,
# double-blind, placebo-controlled, parallel-group study") or says what was done
# to its participants ("patients were randomized to", "we randomly assigned",
# "randomized 1:1"). On the extractor sampler's random draw these, with the
# keywords' singular rule below, took RCT recall from 348 to 762 of 1,056
# abstracts and the share of ``rct`` results that are RCTs from 57% to 82%; in
# full text they also credit trials a paper only cites (#454, ``docs/DECISIONS.md``).
#
# A design name: "randomized", any run of the words an RCT describes itself
# with, then a singular "trial", "study", "design" or "experiment" — the plural
# names other papers' trials, as the keywords' singular rule says.
_RCT_DESIGN_MODIFIER = (
    r"(?:(?:double|single|triple)[\s-]+(?:blind(?:ed)?|mask(?:ed)?|dummy)"
    r"|(?:placebo|sham|active|vehicle|saline|positive)[\s-]+(?:and[\s-]+\w+[\s-]+)?controlled"
    r"|control(?:led)?|clinical|prospective|comparative|pilot|paired|balanced|blinded|masked"
    r"|(?:multi|two|three|four|\d)[\s-]*(?:arm(?:ed)?|way|period|group|treatment|sequence)"
    # "multi" is not among the counts before "centre": "multicenter" would then
    # parse two ways, and a run of them backtracked exponentially.
    r"|(?:two|three|four|\d)[\s-]*(?:centre|center)"
    r"|parallel(?:[\s-]+(?:group|arm|design))?|cross[\s-]*over|cluster|split[\s-]+mouth"
    r"|within[\s-]+subjects?|single[\s-]+(?:dose|cent(?:er|re))"
    r"|(?:\d+|one|two|three|four|six|eight|twelve)[\s-]+(?:week|month|day|year)"
    r"|multi[\s-]*cent(?:er|re|ric)(?:ed)?|multi[\s-]*national|international"
    r"|open[\s-]+label(?:ed)?|phase\s+(?:[iv]+|\d)[ab]?(?:/(?:[iv]+|\d)[ab]?)?"
    r"|non[\s-]*inferiority|superiority|equivalence|pragmatic|intervention|dietary|feeding"
    r"|field|community[\s-]+based|vaccine|interventional|bioequivalence)"
)
# What else "were randomized" or "were randomly divided" has for a subject: an
# order of presentation, a dataset, the cells of an assay. The served full text
# holds all of these ("the order of the items was randomized", "the data were
# randomly divided"), and none is a participant allocated to an arm. The word
# tested is the one before the verb (or before a parenthetical after it), so
# "the order of presentation was randomized" is refused by "presentation".
_NOT_A_PARTICIPANT = (
    r"(?:data|datasets?|samples?|specimens?|orders?|sequences?|labels?|cells?|lines?|sets?"
    r"|images?|items?|stimuli|trials|blocks?|sessions?|experiments?|events?|conditions?"
    r"|tasks?|questions?|slides?|sections?|wells?|plates?|positions?|locations?|population"
    r"|presentation)"
)
_AUXILIARY = r"(?:were|was|are|is|be|being|been)"
# A split into a training and a validation set is a model's, not an allocation
# ("patients were randomly divided into training and validation cohorts", "into
# a training set"). Refused: a training word and a validation word in either
# order, the second ending the phrase (a set, cohort, group or sample noun,
# punctuation or a parenthesis follows it), or one split word naming a set,
# cohort or data. One word alone is an RCT's arm ("randomized to training or
# control", "to a test or a control diet"), and so is a training arm whose
# participants are tested later ("randomized to cognitive training or control,
# with testing at baseline"). Both orders and the ending move 0 records on
# either corpus; they rest on fixtures (PR #455's review).
_SPLIT_FIRST = r"(?:training|derivation|development|discovery)"
_SPLIT_SECOND = r"(?:validation|test(?:ing)?)"
_SPLIT_END = r"(?=\s*+(?:(?:sub)?sets?|cohorts?|data(?:sets?)?|groups?|samples?|[,.;()]|$))"
_NOT_A_DATA_SPLIT = (
    rf"(?![^.;]{{0,60}}\b(?:{_SPLIT_FIRST}\b[^.;]{{0,40}}\b{_SPLIT_SECOND}\b{_SPLIT_END}"
    rf"|{_SPLIT_SECOND}\b[^.;]{{0,40}}\b{_SPLIT_FIRST}\b{_SPLIT_END}"
    r"|(?:training|validation|test(?:ing)?)\s++(?:sets?|cohorts?|data(?:sets?)?)\b))"
)
_PARTICIPANTS = (
    r"(?:patients|participants|subjects|adults|children|women|men|volunteers|individuals)"
)
# The word before an allocation's verb, when it is the subject: not a
# non-participant, and not an auxiliary, since the pattern reading "<subject>
# were randomized" takes those and guards the word before it. Each pattern
# opens with a lookahead for its own literal, so this test runs only where it
# can matter: tried at every word, it was what made the Rust port's engine give
# up on a long article.
_SUBJECT = rf"\b(?!(?:{_NOT_A_PARTICIPANT}|{_AUXILIARY})\b)[a-z]++(?:\s++\([^()]{{0,80}}\))?\s++"
_BEFORE = r"\b(?=[a-z]++(?:\s++\([^()]{0,80}\))?\s++"
# A bibliographic database a review searches (issue #453): "we searched PubMed,
# Embase and CINAHL", "a search of MEDLINE", "MEDLINE and Embase were searched".
# No full stop or semicolon may fall between the two, within 60 characters (80
# before "was/were searched"), so a methods section's "searched the records."
# and a later "PubMed" do not pair; a "?", "!", ":" or line break does not stop
# the window, and an abbreviation's full stop does. On the sampler's random
# abstract draw these, the search keywords and their exclusions move 421 of
# 5,954 abstracts: 418 PubMed reviews (one, a "non-systematic literature
# review", leaving systematic_review), 2 Network Meta-Analyses (a type the
# labels do not name) and 1 case report; reviews read as unknown go 403 -> 220
# and as rct 51 -> 27. In full text 66 of 7,410 move, 65 of them to
# systematic_review, and 35 of those 65 carry neither a review article-type nor
# "review" in the title: methods that searched a database, a cited paper that
# "systematically reviewed", a "systematic search" of something else. That is
# the priority-first rule of #454, a trade the maintainer took. The plural
# "meta-analyses" was measured and refused: in full text it moved 78 articles
# for 2 reviews (``docs/DECISIONS.md``).
_REVIEW_DATABASE = (
    r"(?:medline|pubmed|embase|cochrane|web\s+of\s+science|cinahl|scopus|psycinfo"
    r"|google\s+scholar)"
)
STUDY_TYPE_PATTERNS = {
    "systematic_review": [
        rf"\b(?:searched|search(?:es)?\s+of)\b[^.;]{{0,60}}?\b{_REVIEW_DATABASE}\b",
        rf"\b{_REVIEW_DATABASE}\b[^.;]{{0,80}}\b(?:was|were)\s+searched\b",
    ],
    "rct": [
        rf"\brandomi[sz]ed(?:[\s,()-]++(?:and\s++)?{_RCT_DESIGN_MODIFIER})*[\s,()-]++"
        r"(?:trial|study|design|experiment)\b",
        # "Patients were randomized", "were randomly allocated".
        rf"{_BEFORE}{_AUXILIARY}\b)"
        rf"(?!{_NOT_A_PARTICIPANT}\b)[a-z]++(?:\s++\([^()]{{0,80}}\))?\s++{_AUXILIARY}\s++"
        r"(?:(?:then|subsequently|also|prospectively|equally)\s++)?"
        rf"(?:randomi[sz]ed|randomly\s++(?:assigned|allocated|divided|split))\b{_NOT_A_DATA_SPLIT}",
        # "Patients randomized to placebo".
        rf"{_BEFORE}randomi[sz]ed\s++(?:to|into|between)\b)"
        rf"{_SUBJECT}randomi[sz]ed\s++(?:to|into|between)\b{_NOT_A_DATA_SPLIT}",
        rf"\bwe\s++(?:randomi[sz]ed|randomly\s++(?:assigned|allocated|divided|split))\b"
        rf"{_NOT_A_DATA_SPLIT}",
        # "The trial randomized 360 patients", "and randomized 1:1".
        rf"{_BEFORE}randomi[sz]ed\s++[(\d])"
        rf"{_SUBJECT}randomi[sz]ed\s++(?:\(?\d+\s*+:\s*+\d+\)?"
        rf"|\d+\s++(?:\w+\s++){{0,3}}?{_PARTICIPANTS}){_NOT_A_DATA_SPLIT}",
        # "Patients were assigned randomly".
        rf"{_BEFORE}(?:{_AUXILIARY}\s++)?(?:assigned|allocated)\s++randomly\b)"
        rf"(?!(?:{_NOT_A_PARTICIPANT}|{_AUXILIARY})\b)[a-z]++(?:\s++\([^()]{{0,80}}\))?\s++"
        rf"(?:{_AUXILIARY}\s++)?(?:assigned|allocated)\s++randomly\b{_NOT_A_DATA_SPLIT}",
        # "161 volunteers randomly allocated to".
        rf"{_BEFORE}randomly\s++(?:allocated|assigned)\s++to\b)"
        rf"{_SUBJECT}randomly\s++(?:allocated|assigned)\s++to\b{_NOT_A_DATA_SPLIT}",
    ],
}

# Study types whose keywords do not match a plural (issue #367). A paper names
# its own design in the singular; "randomized controlled trials" and "RCTs" name
# other papers' trials, which is how a review of RCTs read as one.
SINGULAR_ONLY_STUDY_TYPES = frozenset({"rct"})

# Keywords that EXCLUDE a match for specific study types. If any exclusion
# pattern appears near the keyword, the match is rejected.
STUDY_TYPE_EXCLUSIONS = {
    # A search that denies being systematic, and the "Research in context" panel
    # in which a trial reports the search behind its own question (PR #539's
    # review). Not "no systematic": a review's motivation says "no systematic
    # review has been undertaken", which cost 3 reviews on the abstract draw.
    "systematic_review": [
        "non-systematic",
        "nonsystematic",
        "non systematic",
        "not systematic",
        "evidence before this study",
    ],
    "rct": [
        "non-randomized",
        "non-randomised",
        "nonrandomized",
        "nonrandomised",
        "not randomized",
        "not randomised",
        "without randomization",
        "without randomisation",
        "quasi-experimental",
        "quasi experimental",
        # "non-random allocation" and "not randomly allocated" (issue #367).
        "non-random",
        "not random",
        # A named non-random design: "non randomized", "quasi-randomized",
        # "pseudo-randomised". The design pattern reads "randomized" after the
        # space or hyphen, so without these "a quasi-randomized controlled
        # study" read as rct. "pseudo" takes only the design's "randomi[sz]ed"
        # stem: a "pseudorandom number generator" can allocate a genuine RCT.
        # They move 0 records on either corpus and rest on fixtures (PR #455's
        # review).
        "non random",
        "quasi-random",
        "quasi random",
        "quasirandom",
        "pseudo-randomi",
        "pseudo randomi",
        "pseudorandomi",
    ],
}

# How far before a keyword to search for an exclusion pattern (characters).
EXCLUSION_CONTEXT_WINDOW = 50

# Default study-type hierarchy scores.
DEFAULT_STUDY_TYPE_HIERARCHY = {
    "systematic_review": 10.0,
    "meta_analysis": 10.0,
    "rct": 8.0,
    "quasi_experimental": 7.0,
    "pilot_feasibility": 6.5,
    "interventional_single_arm": 7.0,
    "cohort_prospective": 6.0,
    "cohort_retrospective": 5.0,
    "case_control": 4.0,
    "cross_sectional": 3.0,
    "scoping_review": 3.0,
    "narrative_review": 2.5,
    "expert_opinion": 2.0,
    "case_series": 2.0,
    "case_report": 1.0,
}

# A count as a paper deposits it (issue #294). The patterns used to capture
# ``(\d+)``, which cannot span a thousands separator, so "12,345 patients" read
# as 345 and "n = 12,345" as 12. The separators are the ones a 5,976-abstract
# Europe PMC draw deposits beside a count: a comma (192), and the space family —
# an ASCII space (8, every one a genuine grouping), a thin space (3), a no-break
# space (2), a punctuation space and a hair space (1 each); a narrow no-break
# space is added as the last member of that family. A period is not one of
# them: "2.9 patients" is a decimal, and the one
# period-grouped count in the draw ("35.020 patients") is refused rather than
# guessed at. The lookarounds are what refuse it: a count never starts inside a
# larger numeric token, nor ends before a decimal part, a digit or a comma
# group, so a fragment is not captured at all, where ``(\d+)`` returned the
# digits after a decimal point (0.32 -> 32). A comma followed by anything but
# three digits is a list separator and ends the count ("n=120,45% female").
# A period or comma refuses a start only after a digit, where it is part of a
# number: after a word it is prose punctuation ("Of these,120 patients").
# The repeats are bounded: unbounded, a long run of space-separated triples
# made every triple a start scanning to the end (quadratic), and a long enough
# number reached ``int()``'s 4,300-digit limit and raised.
_COUNT = (
    r"(?<!\d)(?<!\d[.,])"
    r"(\d{1,3}(?:,\d{3}){1,4}|\d{1,3}(?:[ \u00a0\u2008\u2009\u200a\u202f]\d{3}){1,4}|\d{1,15})"
    r"(?!\.\d|,\d{3}|\d)"
)

# What makes a "10" a power of ten and no count (issue #957): a raised digit or
# sign directly after it, which ``without_marks`` would else read as a space.
# Of the counts in the 97,909 articles of PMC's ``PMC012xxxxxx`` package that
# an "n =" introduces and a digits-only ``<sup>`` follows, the 13 that read
# "10" are a power in 12 ("N = 10⁶ cycles", "n = 10¹⁵ cm⁻³"), and the 65 that
# read anything else are every one a table's footnote mark on a real count
# ("N = 1,457¹"), so no other count is refused.
_EXPONENT = frozenset(RAISED_DIGITS + "⁺⁻")

# Sample-size regex patterns (matched case-insensitively, so "n =" covers "N =").
# Each captures one ``_COUNT``; ``find_sample_size`` strips the separators.
# ``n`` is a whole word: without the boundary, "mean = 118.45" and
# "postintervention = 733.88" each ended in "n =" (20 abstracts of 5,976, and
# the returned size in 4).
SAMPLE_SIZE_PATTERNS = [
    rf"\bn\s*=\s*{_COUNT}",
    rf"{_COUNT}\s+participants",
    rf"{_COUNT}\s+subjects",
    rf"{_COUNT}\s+patients",
    rf"sample\s+size\s+of\s+{_COUNT}",
    rf"total\s+of\s+{_COUNT}\s+(?:participants|subjects|patients)",
    rf"enrolled\s+{_COUNT}\s+(?:participants|subjects|patients)",
    rf"recruited\s+{_COUNT}\s+(?:participants|subjects|patients)",
]

# Power-calculation keywords: phrases that name the calculation itself (issue
# #297). "statistical power" and "power to detect" were members and are not:
# of 22 power-positive abstracts in the draw only 9 reported the paper's own
# calculation, and most of the other 13 were these two phrases *discussing*
# power — "low statistical power", "future studies with sufficient statistical
# power", "insufficient power to detect". A power the study states as a number
# is ``QUANTIFIED_POWER_PATTERN``'s. Each space in a keyword matches any run of
# whitespace, since deposits write "power\u00a0analysis", and a keyword takes a
# plural "s" as a whole word — matched inside "calculations", it left an "s"
# the denial after it could not read past.
POWER_CALCULATION_KEYWORDS = [
    "power calculation",
    "power analysis",
    "power analyses",
    "sample size calculation",
    "calculated sample size",
]

# The same claim in shapes a phrase list cannot hold: the power-analysis program
# ("calculated using G*Power", "G*Power3.1"), and the phrase written the other
# way round ("the sample size was calculated"). "determined" is not among the
# verbs — "the sample size was determined by the number of eligible patients"
# is the opposite claim.
POWER_CALCULATION_PATTERNS = [
    r"\bG\s*\*\s*Power(?![a-z])",
    r"\bsample\s+sizes?\s+(?:was|were|has\s+been|had\s+been)\s+(?:calculated|computed)\b",
]

# A power the study states as a quantity: "80% power", "80% statistical power",
# "a statistical power of 80 %", "power of 0.80", "power (0.80)". The quantity
# is range-checked by ``_is_a_study_power`` — a calculation sets power at 50%
# and below 100% — which is what keeps a cycling abstract's "mean power of
# 1.0%" out. A test's "predictive power of 88%" is not a study's power either
# (``_NOT_A_STUDY_POWER``), and nor is a laser's "power of 0.6 mW": a fraction
# followed by a unit of watts is refused. A table's "Power 91.82%" or a laser
# "operated at 80% power" still reads as one; nothing in the text says it is not.
# ``\u200b`` sits among the spaces because the draw deposits "80\u00a0\u200b%".
# Every whitespace run is possessive: three adjacent optional runs backtracked
# cubically, 51 s for 2,000 spaces after "power".
QUANTIFIED_POWER_PATTERN = (
    r"(?<![\d.])(?P<pct>\d{1,3}(?:\.\d+)?)[\s\u200b]*+%[\s\u200b]*+(?:statistical\s++)?power\b"
    r"|\bpower[\s\u200b]*+(?:(?:of|=|:|was|at)[\s\u200b]*+)?\(?[\s\u200b]*+"
    r"(?:at\s++least[\s\u200b]++)?"
    r"(?:(?P<pct2>\d{1,3}(?:\.\d+)?)[\s\u200b]*+%"
    r"|(?P<frac>0?\.\d+)(?![\d%])(?![\s\u200b]*+[mk\u03bc\u00b5]?W\b))"
)

# The word before a quantified power that makes it a test's or a model's rather
# than a study's: "predictive power of 88%", "diagnostic power of 85%".
_NOT_A_STUDY_POWER = re.compile(
    r"\b(?:predictive|discriminat\w*|diagnostic|explanatory|prognostic)[\s-]*$", re.IGNORECASE
)

# Markup a deposit may put between the parts of a CI report: "95% <i>CI</i>",
# "CI<sub>95%</sub>", or bmlib's own Markdown — emphasis, and the ``~95%~`` and
# ``^95%^`` its PubMed fetcher writes for ``<sub>`` and ``<sup>``.
_CI_MARKUP = r"(?:\s|<[^>]+>|[*_~^])*+"

# Confidence-interval patterns (issue #297). A bare "CI" token used to count on
# its own, and credited 16 abstracts in the draw that report no interval: 11
# are a cardiac index, a cochlear implant, cognitive impairment or a chronicity
# index, the rest contrast-induced AKI, a group label and the like. In full text
# it also credited curies ("Ci/mmol"), chemical ionization, configuration
# interaction and a drug-combination index. A "CI" now counts after a
# percentage ("95% CI", full-width "95％CI" too), before an interval or a
# percentage ("CI 1.1-2.0", "CI 0.566; 0.807", "CI: ±0.4%", "CI 95%",
# "CI-95%"), or beside a bound ("Lower CI", a table's column header). A number
# alone is not an interval: "CI-994" is a drug, "CI of 2.4 L/min" a cardiac
# index and "CI = 0.617" a phylogenetic consistency index. The case keeps
# "cis-9" and "Ci/mmol" out; after a percentage a lowercase "ci" is allowed, but
# not "cis". The bare-numeric bracket/range forms require a decimal point in
# both numbers so integer citation markers like "[12, 15]" and year ranges like
# "(2010-2015)" do not count as CI reporting. Whitespace runs are possessive, as
# in ``QUANTIFIED_POWER_PATTERN`` and for the same reason. A tag-stripped
# "CI95%" counts: a "CI" directly before a percentage has no word boundary
# after it. A percentage never starts inside a number, which is also what keeps
# a long digit run linear (5 s at 20,000 digits without the lookbehind).
CI_PATTERNS = [
    r"confidence\s+intervals?",
    rf"(?<![\d.])\d+(?:\.\d+)?\s*+[%\uff05]\s*+-?{_CI_MARKUP}(?-i:CIs?|ci)(?![a-z])",
    rf"(?<!\w)(?-i:CIs?)(?:\b|(?=\d{{2}}(?:\.\d+)?\s*+[%\uff05])){_CI_MARKUP}(?:of\s++)?[:=,\uff1a]?\s*+"
    r"(?:-?\d{2}(?:\.\d+)?\s*+[%\uff05]"
    r"|[\[(]?\s*+(?:\u00b1\s*+\d|[-\u2212\u2013]?\d+(?:[.\u00b7]\d+)?\s*+%?\s*+"
    r"(?:[-\u2010\u2212\u2013~\uff5e,;]|to\b)\s*+[-\u2212\u2013]?\d))",
    r"\b(?:lower|upper)[\s-]++(?-i:CIs?)\b|(?<!\w)(?-i:CIs?)[\s-]++(?:lower|upper|limits?|bounds?)\b",
    r"\[\s*\d+\.\d+\s*,\s*\d+\.\d+\s*\]",
    r"\(\s*\d+\.\d+\s*-\s*\d+\.\d+\s*\)",
]

# A "CI" followed by the interval or percentage it reports (``CI_PATTERNS[2]``);
# ``_states_its_interval`` reads it to exempt a stated interval from a denial.
_CI_STATED = re.compile(CI_PATTERNS[2], re.IGNORECASE)

# A denial that governs a mention (issue #297): a negation at most three words
# before it, with nothing but words in between, or a negated verb of reporting
# straight after it. Narrow on purpose. A confidence interval is reported next
# to exactly the vocabulary a wider window reads — "HR 0.96, 95% CI 0.46-1.49),
# with no difference" — and a +-40-character window of the Rust port's refused
# 16 genuine CI reports in the draw while finding no real denial. A percentage
# counts as a word between ("did not report 95% confidence intervals"), and a
# label's colon may precede the after-denial ("Power calculation: not
# performed"). Two things end the reach, each from a false denial in the served
# full text: a blank line, which separates table cells and paragraphs ("Death
# without rehospitalisation / SHR / 95% CI" is three column headers), and a
# preposition attaching the mention to the noun the negation governs ("no
# overlap between the 95% CI", "not significant as the 95% CIs crossed unity").
# "by", "on" and "using" are not among them: "not predetermined by a power
# calculation" is a denial. "not only" is not a negation ("we not only
# performed a power calculation"). The blank-line rule holds on both sides, so
# a table's "95% CI" header does not read the next cell's "Not reported". The
# verbs after a mention include a target the study says it missed ("a power of
# 80% was not achieved"), which reports no calculation.
_DENIAL_GAP = r"(?=\s)[^\S\n]*\n?[^\S\n]*"
_DENIAL_SPACE = r"[^\S\n]*\n?[^\S\n]*"
_DENIED_BEFORE = re.compile(
    r"\b(?:no|not(?![^\S\n]+only\b)|without|neither|nor|never|cannot)"
    rf"(?:{_DENIAL_GAP}"
    r"(?:(?!(?:between|as|than|within|across|of|in|at|from|with|over|among)\b)[a-z-]+"
    r"|\d+(?:\.\d+)?[^\S\n]*%)){0,3}"
    rf"{_DENIAL_GAP}$",
    re.IGNORECASE,
)
_DENIED_AFTER = re.compile(
    rf"^{_DENIAL_SPACE}(?:\([^()]{{1,20}}\){_DENIAL_SPACE})?(?::{_DENIAL_SPACE})?"
    r"(?:(?:was|were|is|are|has|have|had|been|be|could|would|can|may|might|will|should"
    rf"|did|does|do){_DENIAL_GAP})*"
    rf"(?:not|never|cannot){_DENIAL_GAP}(?:(?:been|be){_DENIAL_GAP})?"
    r"(?:performed|reported|calculated|conducted|done|provided|given|stated|available"
    r"|presented|described|carried\s+out|undertaken|achieved|reached|attained)\b",
    re.IGNORECASE,
)

# How far either side of a mention ``is_denied`` reads. It bounds the work, and
# it also bounds the reach: three long words can put a negation beyond it
# ("at most three words" holds of words that fit), and a window cut inside a
# word is trimmed to the next boundary so the cut does not make a word of its
# own (``is_denied``).
_DENIAL_LOOKAROUND = 80


def _iter_keyword_positions(text: str, keyword: str, plural: bool = True) -> Iterator[int]:
    """Yield start offsets of whole-word occurrences of *keyword* in *text*.

    A match must start and end at a word boundary, and an optional plural "s"
    is tolerated unless *plural* is false, so the keyword "case report" matches
    "case reports" and the keyword "rct" does not match "infarct".
    """
    pattern = rf"(?<!\w){re.escape(keyword)}{'s?' if plural else ''}(?!\w)"
    for match in re.finditer(pattern, text):
        yield match.start()


def extract_text_context(
    text: str, keyword: str, context_chars: int = 50, keyword_pos: int | None = None
) -> str:
    """Return a snippet of *text* around an occurrence of *keyword*.

    Uses the first occurrence unless *keyword_pos* gives the offset of a
    specific one. Adds ellipses where the snippet is truncated. Returns ``""``
    if the keyword is not present.
    """
    if keyword_pos is None:
        keyword_pos = text.find(keyword)
    if keyword_pos == -1:
        return ""

    start = max(0, keyword_pos - context_chars)
    end = min(len(text), keyword_pos + len(keyword) + context_chars)

    context = text[start:end]
    if start > 0:
        context = "..." + context
    if end < len(text):
        context = context + "..."

    return context


def prepare_extractor_search_text(document: dict[str, Any]) -> str:
    """Choose the best text from *document* for rule-based extraction.

    Prefers a substantial ``full_text`` (longer than the abstract), otherwise
    falls back to ``abstract`` + ``methods_text``.
    """
    full_text = document.get("full_text", "") or ""
    abstract = document.get("abstract", "") or ""
    methods = document.get("methods_text", "") or ""

    if full_text and len(full_text) > len(abstract):
        return full_text

    return f"{abstract} {methods}"


def find_sample_size(text: str, min_n: int = 5, max_n: int = 1_000_000) -> int | None:
    """Find the sample size in *text*, returning the largest plausible match.

    A count grouped with commas or spaces is read whole ("12,345", "20 882"),
    and a digit run inside a larger number — the digits after a decimal point,
    or one group of a count — is never captured on its own (issue #294). A
    count with a footnote or citation mark on it is a count ("N = 1,457¹"),
    and a "10" with a raised digit or sign on it is a power of ten and none
    ("n = 10³ cells", issue #957).

    Args:
        text: Text to search.
        min_n: Minimum valid sample size.
        max_n: Maximum valid sample size.

    Returns:
        The largest matched size within ``[min_n, max_n]``, or ``None``.
    """
    found_sizes = []
    read = without_marks(text)
    for pattern in SAMPLE_SIZE_PATTERNS:
        for match in re.finditer(pattern, read, re.IGNORECASE):
            if match.group(1) == "10" and text[match.end(1) : match.end(1) + 1] in _EXPONENT:
                continue
            size = int(re.sub(r"\D", "", match.group(1)))
            if min_n <= size <= max_n:
                found_sizes.append(size)

    if not found_sizes:
        return None

    return max(found_sizes)


def calculate_sample_size_score(n: int, log_multiplier: float = 2.0) -> float:
    """Score a sample size on a 0-10 scale as ``log10(n) * log_multiplier``."""
    if n <= 0:
        return 0.0

    score = math.log10(n) * log_multiplier
    return min(10.0, max(0.0, score))


def is_denied(text: str, start: int, end: int) -> bool:
    """Return whether the mention at ``text[start:end]`` is denied.

    A denial governs the mention: a negation at most three words before it
    ("no power calculation", "did not perform a formal power calculation",
    "did not report 95% confidence intervals"), or a negated verb of reporting
    right after it ("confidence intervals were not reported"). Only words or a
    percentage may stand between; a blank line or a preposition such as
    "between" or "as" ends the reach ("no overlap between the 95% CI" is not a
    denial), and so does punctuation, so a CI reported after "no significant
    difference (OR 1.2," is still a CI. ``has_ci_reporting`` also never refuses a
    CI stated with its interval, whatever stands before it (issue #297). A
    citation mark on the mention or on a word beside it reads as spaces, so
    "power calculation¹² was not performed" is denied (issue #957).

    Args:
        text: Text containing the mention.
        start: Offset of the mention's first character.
        end: Offset just past the mention's last character.
    """
    return _is_denied(without_marks(text), start, end)


def _is_denied(text: str, start: int, end: int) -> bool:
    """:func:`is_denied` for a *text* already read by ``without_marks``."""
    window_start = max(0, start - _DENIAL_LOOKAROUND)
    before = text[window_start:start]
    if window_start > 0 and re.match(r"\w", text[window_start - 1]):
        # A window cut inside a word would make its tail a word of its own:
        # "casino" cut to "no". A cut on a word boundary keeps its first word.
        before = re.sub(r"^\w+", "", before)
    after = text[end : end + _DENIAL_LOOKAROUND]
    return bool(_DENIED_BEFORE.search(before) or _DENIED_AFTER.match(after))


def _is_a_study_power(match: re.Match[str]) -> bool:
    """Whether a quantified-power match states a power a calculation would set."""
    if _NOT_A_STUDY_POWER.search(match.string[max(0, match.start() - 30) : match.start()]):
        return False
    pct = match.group("pct") or match.group("pct2")
    value = float(pct) / 100 if pct is not None else float(match.group("frac"))
    return 0.5 <= value < 1.0


def _find_power_mention(text: str) -> re.Match[str] | None:
    """Return the first power-calculation mention that is not denied, if any."""
    candidates: list[re.Match[str]] = []
    text = without_marks(text)
    for keyword in POWER_CALCULATION_KEYWORDS:
        pattern = r"\b" + r"\s+".join(re.escape(word) for word in keyword.split()) + r"s?\b"
        candidates.extend(re.finditer(pattern, text, re.IGNORECASE))
    for pattern in POWER_CALCULATION_PATTERNS:
        candidates.extend(re.finditer(pattern, text, re.IGNORECASE))
    candidates.extend(
        match
        for match in re.finditer(QUANTIFIED_POWER_PATTERN, text, re.IGNORECASE)
        if _is_a_study_power(match)
    )
    candidates.sort(key=lambda match: match.start())
    return next((m for m in candidates if not _is_denied(text, m.start(), m.end())), None)


def _states_its_interval(text: str, match: re.Match[str]) -> bool:
    """Whether the CI *match* carries the interval or percentage it reports.

    "No adverse events 95% CI 0.1-0.4" and "Never smokers 95% CI 1.0-1.4" are a
    table row's label beside a reported interval: nothing can deny a CI that
    states its own bounds.
    """
    stated = _CI_STATED.search(text, match.start(), match.end() + _DENIAL_LOOKAROUND)
    return stated is not None and stated.start() < match.end()


def _find_ci_mention(text: str) -> re.Match[str] | None:
    """Return the first confidence-interval report that is not denied, if any."""
    text = without_marks(text)
    candidates = sorted(
        (m for pattern in CI_PATTERNS for m in re.finditer(pattern, text, re.IGNORECASE)),
        key=lambda match: match.start(),
    )
    return next(
        (
            m
            for m in candidates
            if _states_its_interval(text, m) or not _is_denied(text, m.start(), m.end())
        ),
        None,
    )


def _mention_context(text: str, match: re.Match[str] | None) -> str:
    """Return a snippet around *match*, or ``""`` when there is none."""
    if match is None:
        return ""
    return extract_text_context(text, match.group(0), keyword_pos=match.start())


def has_power_calculation(text: str) -> bool:
    """Return whether *text* reports the study's own power calculation.

    Counts a calculation phrase (``POWER_CALCULATION_KEYWORDS``,
    ``POWER_CALCULATION_PATTERNS``) or a power stated as a quantity from 50% up
    to, not including, 100% (``QUANTIFIED_POWER_PATTERN``), and refuses a
    mention a denial governs (:func:`is_denied`). A discussion of
    power — "low statistical power" — is not a calculation (issue #297).
    """
    return _find_power_mention(text) is not None


def find_power_calc_context(text: str) -> str:
    """Return a snippet around the mention that earns the power bonus, or ``""``.

    It is the same mention :func:`has_power_calculation` credits, so a bonus
    never records empty evidence.
    """
    return _mention_context(text, _find_power_mention(text))


def has_ci_reporting(text: str) -> bool:
    """Return whether *text* reports confidence intervals.

    Tests ``CI_PATTERNS`` and refuses a mention a denial governs
    (:func:`is_denied`), unless the mention states its interval or percentage
    ("No difference 95% CI 0.9-1.5" is a report). A bare "CI" counts after a
    percentage ("95% CI"), before an interval or a percentage ("CI 1.1-2.0",
    "CI 95%"), or beside a bound ("Lower CI"); a number alone does not make it
    one ("CI 2.4" is a cardiac index), since the token also names a cochlear
    implant and cognitive impairment (issue #297).
    """
    return _find_ci_mention(text) is not None


def find_ci_context(text: str) -> str:
    """Return a snippet around the mention that earns the CI bonus, or ``""``."""
    return _mention_context(text, _find_ci_mention(text))


def has_exclusion_pattern(
    text: str,
    keyword: str,
    exclusion_patterns: list[str],
    context_window: int = EXCLUSION_CONTEXT_WINDOW,
    keyword_pos: int | None = None,
) -> bool:
    """Return whether an exclusion pattern appears just before *keyword*.

    Prevents false positives such as "non-randomized trial" matching as RCT
    when searching for "randomized trial". Checks the first occurrence unless
    *keyword_pos* gives the offset of a specific one.

    Args:
        text: Full (lowercase) text being searched.
        keyword: The matched (lowercase) keyword.
        exclusion_patterns: Patterns that should invalidate the match.
        context_window: Characters before the keyword to inspect.
        keyword_pos: Offset of the occurrence to check (default: first).
    """
    if keyword_pos is None:
        keyword_pos = text.find(keyword)
    if keyword_pos == -1:
        return False

    start_pos = max(0, keyword_pos - context_window)
    context_before = text[start_pos : keyword_pos + len(keyword)]

    return any(exclusion.lower() in context_before for exclusion in exclusion_patterns)


def _study_type_matches(
    text: str, read: str, keywords: list[str], patterns: list[str], plural: bool = True
) -> Iterator[tuple[str, int, str]]:
    """Yield ``(matched text, offset, label)`` for one study type's keywords, then its patterns.

    *read* is *text* as ``without_marks`` reads it: the search runs on it, and
    a pattern's matched text is *text*'s own.
    """
    for keyword in keywords:
        keyword_lower = keyword.lower()
        for pos in _iter_keyword_positions(read, keyword_lower, plural):
            yield keyword_lower, pos, f"keyword '{keyword}'"
    for pattern in patterns:
        for match in re.finditer(pattern, read):
            matched = text[match.start() : match.end()]
            yield matched, match.start(), f"pattern '{matched}'"


def extract_study_type(
    document: dict[str, Any],
    keywords_config: dict[str, list[str]] | None = None,
    hierarchy_config: dict[str, float] | None = None,
    priority_order: list[str] | None = None,
    exclusions_config: dict[str, list[str]] | None = None,
    patterns_config: dict[str, list[str]] | None = None,
) -> DimensionScore:
    """Detect study type by keyword matching, with exclusion-context guarding.

    Searches ``full_text`` when available (else abstract + methods) and tries
    each type in priority order (systematic review > quasi-experimental > RCT >
    …), rejecting matches whose exclusion patterns fire. **The first type with
    any surviving match wins**: a lower-priority type is never consulted once a
    higher one has matched, so a clean description of the paper's own design
    loses to any unexcluded mention of a higher-priority type, a contrastive
    one included ("in contrast to quasi-experimental designs"). That shape
    measured 0 of 914 RCT abstracts, and reordering the priority cost more than
    it recovered — see ``docs/DECISIONS.md`` (issue #298). Keywords match whole
    words only, so "RCT" does not match "infarct", and take an optional plural
    "s" except for the types in ``SINGULAR_ONLY_STUDY_TYPES`` ("RCTs" names
    other papers' trials) — a rule that follows the type's *name*, whatever
    keywords ``keywords_config`` supplies for it. After its keywords a type
    tries its ``STUDY_TYPE_PATTERNS`` (``patterns_config``; ``{}`` turns them
    off), which read an RCT's design as its abstract writes it (issue #367); so
    ``keywords_config={"rct": []}`` alone no longer turns ``rct`` off, and
    ``patterns_config`` replaces the default table rather than adding to it. Every
    occurrence is tried, so one excluded mention does not suppress a later
    clean one. Returns a :class:`DimensionScore` for
    the study-design dimension with an audit trail; defaults to "unknown" at a
    neutral score when nothing matches.
    """
    if keywords_config is None:
        keywords_config = DEFAULT_STUDY_TYPE_KEYWORDS
    if hierarchy_config is None:
        hierarchy_config = DEFAULT_STUDY_TYPE_HIERARCHY
    if priority_order is None:
        priority_order = STUDY_TYPE_PRIORITY
    if exclusions_config is None:
        exclusions_config = STUDY_TYPE_EXCLUSIONS
    if patterns_config is None:
        patterns_config = STUDY_TYPE_PATTERNS

    search_text = prepare_extractor_search_text(document).lower()
    read = without_marks(search_text)

    for study_type in priority_order:
        exclusions = exclusions_config.get(study_type, [])
        for matched, pos, label in _study_type_matches(
            search_text,
            read,
            keywords_config.get(study_type, []),
            patterns_config.get(study_type, []),
            plural=study_type not in SINGULAR_ONLY_STUDY_TYPES,
        ):
            if exclusions and has_exclusion_pattern(
                search_text, matched, exclusions, keyword_pos=pos
            ):
                continue

            score = hierarchy_config.get(study_type, 5.0)
            dimension_score = DimensionScore(
                dimension_name=DIMENSION_STUDY_DESIGN,
                score=score,
            )
            dimension_score.add_detail(
                component="study_type",
                value=study_type,
                contribution=score,
                evidence=extract_text_context(search_text, matched, keyword_pos=pos),
                reasoning=f"Matched {label} indicating {study_type.replace('_', ' ')}",
            )
            return dimension_score

    dimension_score = DimensionScore(dimension_name=DIMENSION_STUDY_DESIGN, score=5.0)
    dimension_score.add_detail(
        component="study_type",
        value="unknown",
        contribution=5.0,
        reasoning="No study type keywords matched - assigned neutral score",
    )
    return dimension_score


def extract_sample_size_dimension(
    document: dict[str, Any],
    scoring_config: dict[str, float] | None = None,
) -> DimensionScore:
    """Extract sample size and score it, with power/CI bonuses.

    Applies logarithmic scoring to the extracted size, then adds bonuses when
    a power calculation and/or confidence intervals are reported (capped at
    10). Returns a :class:`DimensionScore` with an audit trail; a score of 0
    when no sample size is found.
    """
    if scoring_config is None:
        scoring_config = {
            "log_multiplier": 2.0,
            "power_calculation_bonus": 2.0,
            "ci_reported_bonus": 0.5,
        }

    log_multiplier = scoring_config.get("log_multiplier", 2.0)
    power_bonus = scoring_config.get("power_calculation_bonus", 2.0)
    ci_bonus = scoring_config.get("ci_reported_bonus", 0.5)

    search_text = prepare_extractor_search_text(document)
    sample_size = find_sample_size(search_text)

    if sample_size is None:
        dimension_score = DimensionScore(dimension_name=DIMENSION_SAMPLE_SIZE, score=0.0)
        dimension_score.add_detail(
            component="extracted_n",
            value="not_found",
            contribution=0.0,
            reasoning="No sample size could be extracted from text",
        )
        return dimension_score

    base_score = calculate_sample_size_score(sample_size, log_multiplier)
    dimension_score = DimensionScore(dimension_name=DIMENSION_SAMPLE_SIZE, score=base_score)
    dimension_score.add_detail(
        component="extracted_n",
        value=str(sample_size),
        contribution=base_score,
        reasoning=f"Log10({sample_size}) * {log_multiplier} = {base_score:.2f}",
    )

    if has_power_calculation(search_text):
        dimension_score.score = min(10.0, dimension_score.score + power_bonus)
        dimension_score.add_detail(
            component="power_calculation",
            value="yes",
            contribution=power_bonus,
            evidence=find_power_calc_context(search_text),
            reasoning=f"Power calculation mentioned, bonus +{power_bonus}",
        )

    if has_ci_reporting(search_text):
        dimension_score.score = min(10.0, dimension_score.score + ci_bonus)
        dimension_score.add_detail(
            component="ci_reporting",
            value="yes",
            contribution=ci_bonus,
            evidence=find_ci_context(search_text),
            reasoning=f"Confidence intervals reported, bonus +{ci_bonus}",
        )

    return dimension_score


def get_extracted_sample_size(dimension_score: DimensionScore) -> int | None:
    """Return the numeric sample size recorded in a sample-size dimension."""
    if not dimension_score.details:
        return None

    extracted_value = dimension_score.details[0].extracted_value
    if extracted_value and extracted_value.isdigit():
        return int(extracted_value)
    return None


def get_extracted_study_type(dimension_score: DimensionScore) -> str | None:
    """Return the study-type string recorded in a study-design dimension."""
    if not dimension_score.details:
        return None
    return dimension_score.details[0].extracted_value
