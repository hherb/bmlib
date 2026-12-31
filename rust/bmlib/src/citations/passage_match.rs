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

//! Locate an (LLM-copied) passage inside a source text and return the exact
//! source span.
//!
//! A port of `bmlib/citations/passage_match.py`, operation for operation, so
//! both return the same span and the same `f64` similarity. Text is folded
//! character by character (typographic quotes and dashes to ASCII, NFKD,
//! accents dropped, lowercase) and whitespace runs collapse to one space.
//! [`normalize_with_offsets`] keeps a map from every normalised `char` back to
//! the `char` of the original that produced it. **Offsets and spans are
//! Unicode code-point (`char`) indices, never bytes**, matching Python's
//! string indices so the two implementations agree exactly.
//!
//! [`find_passage`] tries an exact match of the normalised passage first (at
//! an occurrence that cuts no word and no source character, and does not start
//! just past a negation while the passage reads as a whole sentence, #950),
//! rejects a passage too long to reach the threshold, then lets short seeds of
//! the passage vote for where it starts and refines a window around the
//! best-supported locations on word boundaries. The similarity is
//! `difflib.SequenceMatcher.ratio()`; the Python module's docstring has the
//! full search strategy and cost.
//!
//! A best window reaching the threshold is still rejected when it contradicts
//! the passage (#632, #651): a differing number, negation or direction word, or
//! a word replaced or moved, the reason reported as [`PassageContradiction`]. So
//! is one that starts just past a negation while the passage reads as a whole
//! sentence (#950; an opening article a fuzzy window left out is looked past,
//! #971), and one whose exponent the passage lost ("10³" quoted as
//! "103", #528); an exact match is passed over for either, and with none left
//! the fuzzy search runs for another place, where a window that overlaps one
//! passed over is no candidate (#968) and a seed inside one does not vote (#972).
//!
//! Rust's Unicode tables (the standard library's and `unicode-normalization`'s)
//! are newer than Python's (15.1 in Python 3.13, older in 3.11 and 3.12), so
//! the two agree on text whose code points both versions assign; a character
//! assigned since can fold differently. The differential oracle refuses such
//! characters.

use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fmt;
use std::ops::Range;
use std::sync::LazyLock;

use regex::Regex;

use unicode_normalization::char::{canonical_combining_class, is_combining_mark};
use unicode_normalization::UnicodeNormalization;

use super::sequence_matcher::SequenceMatcher;
use crate::fulltext::canonical::{is_unspaced_script, CELL_SEPARATOR};
use crate::pyvalue::is_python_space;

/// Shortest seed used for voting; shorter seeds match almost anywhere.
const SEED_MIN_LENGTH: usize = 4;
/// Seeds occurring more often than this carry no location signal and are skipped.
const SEED_MAX_OCCURRENCES: usize = 64;
/// Number of distinct candidate locations refined per search.
const MAX_CANDIDATE_REGIONS: usize = 5;
/// Alternating start/end refinement passes per candidate location.
const REFINEMENT_PASSES: usize = 2;
/// Matching blocks shorter than this are ignored when estimating where the
/// passage starts and ends; short blocks also match stray text nearby.
const EDGE_BLOCK_MIN_LENGTH: usize = 2 * SEED_MIN_LENGTH;
/// Characters searched for word boundaries on either side of an estimated
/// window edge (a few words).
const EDGE_SEARCH_MARGIN: isize = 16;
/// Fewest words each piece of a quote split at its ellipses must have to be
/// located on its own: a shorter fragment ("Anxiety", "or colchicine") matches
/// somewhere in almost any paper. Python's `ELLIPSIS_PIECE_MIN_WORDS`.
pub const ELLIPSIS_PIECE_MIN_WORDS: usize = 3;
/// Shortest run of full stops that is an ellipsis. Python's `ELLIPSIS_MIN_DOTS`.
pub const ELLIPSIS_MIN_DOTS: usize = 3;
/// The ellipsis character.
const ELLIPSIS: char = '\u{2026}';
/// Left at a piece's start by the ellipsis before it ("a [...] b"): trimmed,
/// along with whitespace.
const PIECE_LEADING_TRIM: &str = ",;:)]";
/// Left at a piece's end by the ellipsis after it: trimmed, along with whitespace.
const PIECE_TRAILING_TRIM: &str = ",;:([";

const SPACE: char = ' ';

/// Typographic punctuation folded to a single ASCII character.
const TYPOGRAPHIC_FOLDS: &[(&str, char)] = &[
    ("\u{2018}\u{2019}\u{201a}\u{201b}\u{2032}\u{b4}`", '\''),
    ("\u{201c}\u{201d}\u{201e}\u{201f}\u{2033}\u{ab}\u{bb}", '"'),
    (
        "\u{2010}\u{2011}\u{2012}\u{2013}\u{2014}\u{2015}\u{2212}\u{fe58}\u{fe63}\u{ff0d}",
        '-',
    ),
];

/// Invisible characters dropped outright (soft hyphen, zero-width, BOM).
const INVISIBLE: &str = "\u{ad}\u{200b}\u{200c}\u{200d}\u{2060}\u{feff}";

/// Combining overlays that negate their base character ("≠" is "=" + U+0338);
/// kept so a negated relation never folds to its positive form.
const NEGATION_MARKS: [char; 3] = ['\u{338}', '\u{20d2}', '\u{20e5}'];

/// The kana voicing marks, kept too: they are no accents, "ず" (not) and "す"
/// (the ending of every verb) or "がん" (cancer) and "かん" being different words
/// (#946).
const KANA_VOICING_MARKS: [char; 2] = ['\u{3099}', '\u{309a}'];

/// Bump with any change to the word lists or the rules of the guard below, or
/// to how a passage is cut into tokens, since each can turn an accepted quote
/// into a rejected one or back. Python's `CONTRADICTION_RULES_VERSION`, held
/// equal by the oracle.
pub const CONTRADICTION_RULES_VERSION: u32 = 9;

/// Differing tokens that state a number without a digit (#651).
pub const NUMBER_WORDS: &[&str] = &[
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
    "hundred",
    "thousand",
    "million",
    "billion",
    "dozen",
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "half",
    "halved",
    "quarter",
    "once",
    "twice",
    "thrice",
    "double",
    "doubled",
    "triple",
    "tripled",
    "twofold",
    "threefold",
    "fourfold",
    "fivefold",
    "tenfold",
    "〇",
    "零",
    "一",
    "二",
    "两",
    "兩",
    "三",
    "四",
    "五",
    "六",
    "七",
    "八",
    "九",
    "十",
    "百",
    "千",
    "万",
    "萬",
    "亿",
    "億",
    "兆",
    "半",
    "倍",
    "双",
    "雙",
];

/// Words that may stand in for one another, or move, without changing a claim.
pub const ARTICLES: &[&str] = &["a", "an", "the"];

/// Differing tokens that negate a claim; a token ending "n't" is one too.
pub const NEGATION_WORDS: &[&str] = &[
    "absence",
    "absent",
    "cannot",
    "fail",
    "failed",
    "fails",
    "lack",
    "lacked",
    "lacking",
    "lacks",
    "neither",
    "never",
    "no",
    "non",
    "none",
    "nor",
    "not",
    "nothing",
    "without",
    "不",
    "无",
    "無",
    "未",
    "非",
    "没",
    "沒",
    "否",
    "勿",
    "毋",
    "缺",
    "欠",
    // "ず", as folding leaves it.
    "す\u{3099}",
];

/// Negations of more than one token in a script written without spaces (#946),
/// spelled as folding leaves them ("ざる" with its voicing mark apart).
pub const UNSPACED_NEGATIONS: &[&str] = &[
    "ない",
    "なく",
    "なかっ",
    "なけれ",
    "なし",
    "ません",
    "さ\u{3099}る",
    "难以",
    "難以",
];

/// The scripts written without spaces that have no word lists here (Thai, Lao,
/// Khmer, Myanmar) lie below this code point; kana and Han lie above it.
const FIRST_LISTED_UNSPACED: char = '\u{3000}';

/// Normalised punctuation that ends a clause: a word the quote adds beside it
/// replaces nothing, unless the quote has the mark there too ([`word_past`]).
const CLAUSE_ENDS: &[char] = &['.', ',', ';', ':', '!', '?', '。', '、'];

/// Normalised full stops: a passage ending on one, and not on an ellipsis,
/// reads as a whole sentence ([`starts_past_negation`]).
const SENTENCE_ENDS: &[char] = &['.', '。'];

/// Digits that are an exponent directly after an ordinary digit ([`powers`]).
const SUPERSCRIPT_DIGITS: &str = "⁰¹²³⁴⁵⁶⁷⁸⁹";

/// What a superscript citation mark may follow ([`mark_end`], #954), beside a
/// word and one of [`CLAUSE_ENDS`]: normalised, so `'` and `"` are every
/// closing quote.
const MARKED_PUNCTUATION: &str = "'\"%)";

/// Fewest letters of a word that raised digits are a citation mark after: `m²`,
/// `χ²` and `Ser¹⁵³` are shorter.
pub const MARKED_WORD_MIN_LETTERS: usize = 4;

/// Alone these may be a power (`height²`, `(T/°C)²`, `lbs/in.²`).
const POWER_DIGITS: [char; 2] = ['²', '³'];

/// Line breaks in the white space between two paragraphs.
const PARAGRAPH_LINE_BREAKS: usize = 2;

/// A differing token that is a differing token of the other side with one of
/// these in front negates it ("ineffective", "asymptomatic", "unlikely").
pub const NEGATING_PREFIXES: &[&str] = &["a", "an", "dis", "il", "im", "in", "ir", "non", "un"];

/// Shortest word (in `char`s) a negating prefix is looked for on, so "a" +
/// "n" is not "an".
pub const NEGATED_WORD_MIN_LENGTH: usize = 3;

/// Differing tokens that state a direction or a comparison.
pub const DIRECTION_WORDS: &[&str] = &[
    "<",
    ">",
    "above",
    "after",
    "before",
    "below",
    "beneficial",
    "benefit",
    "best",
    "better",
    "decrease",
    "decreased",
    "decreases",
    "decreasing",
    "down",
    "downward",
    "earlier",
    "elevated",
    "exceed",
    "exceeded",
    "exceeds",
    "faster",
    "fell",
    "fewer",
    "fewest",
    "gain",
    "gained",
    "greater",
    "greatest",
    "harm",
    "harmful",
    "high",
    "higher",
    "highest",
    "improve",
    "improved",
    "improvement",
    "improves",
    "increase",
    "increased",
    "increases",
    "increasing",
    "inferior",
    "larger",
    "largest",
    "later",
    "least",
    "less",
    "longer",
    "loss",
    "lost",
    "low",
    "lower",
    "lowered",
    "lowest",
    "max",
    "maximum",
    "min",
    "minimum",
    "more",
    "most",
    "negative",
    "positive",
    "protective",
    "raised",
    "reduce",
    "reduced",
    "reduces",
    "reducing",
    "reduction",
    "rise",
    "rises",
    "rising",
    "rose",
    "shorter",
    "slower",
    "smaller",
    "smallest",
    "superior",
    "up",
    "upward",
    "worse",
    "worsened",
    "worsening",
    "worst",
    "\u{2191}",
    "\u{2193}",
    "\u{2264}",
    "\u{2265}",
    "\u{2266}",
    "\u{2267}",
    "\u{226a}",
    "\u{226b}",
    "\u{2a7d}",
    "\u{2a7e}",
    "高",
    "低",
    "增",
    "増",
    "加",
    "减",
    "減",
    "升",
    "昇",
    "降",
    "上",
    "下",
    "多",
    "少",
    "大",
    "小",
    "长",
    "長",
    "短",
    "优",
    "優",
    "劣",
    "好",
    "坏",
    "壞",
    "差",
    "早",
    "晚",
    "迟",
    "遲",
    "遅",
    "快",
    "慢",
    "速",
    "强",
    "強",
    "弱",
    "前",
    "后",
    "後",
    "超",
    "最",
    "正",
    "负",
    "負",
    "阳",
    "陽",
    "阴",
    "陰",
    "益",
    "害",
    "损",
    "損",
    "失",
    "善",
    "恶",
    "惡",
    "悪",
    "更",
    "较",
    "較",
    "良",
];

/// Separators joined into a number between two digits, as the token spells
/// them: Lancet's middle dot is the "." a model copies it as. A comma is not
/// one: it parts a thousands group, a European decimal or a list ("refs 3,4")
/// alike, so "3,4" and "3, 4" cut the same, and a changed digit still leaves a
/// digit token.
const DECIMAL_POINTS: [(char, char); 2] = [('.', '.'), ('\u{b7}', '.')];

/// Separators inside a bracketed citation marker ("[3,4]", "[5-7]").
const CITATION_MARKER_SEPARATORS: [&str; 2] = [",", "-"];

/// Python's `str.isdecimal`: general category Nd.
static DECIMAL_DIGIT: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\A\p{Nd}\z").expect("the Nd regex compiles"));

/// `str.isspace` as Python defines it: Unicode whitespace plus U+001C..U+001F.
fn is_py_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

/// The typographic fold for one character; `None` means "drop it".
fn typographic(c: char) -> Option<char> {
    if INVISIBLE.contains(c) {
        return None;
    }
    Some(
        TYPOGRAPHIC_FOLDS
            .iter()
            .find(|(from, _)| from.contains(c))
            .map_or(c, |&(_, to)| to),
    )
}

/// Fold one character to the form passages are compared in.
///
/// Typographic quotes and dashes become ASCII, compatibility characters are
/// decomposed (NFKD: "ﬁ" -> "fi", "²" -> "2"), accents and other combining
/// marks are dropped except negation overlays and the kana voicing marks ("ず"
/// stays distinct from "す"), whitespace is dropped, and the result is
/// lowercased. Returns an empty string for a character dropped entirely.
pub fn fold_char(c: char) -> String {
    // Fold before NFKD ("´" would decompose to a bare accent) and after it
    // (NFKD turns "⁻" into U+2212 and "‴" into primes).
    let Some(first) = typographic(c) else {
        return String::new();
    };
    first
        .nfkd()
        .filter_map(typographic)
        .filter(|&cp| {
            (NEGATION_MARKS.contains(&cp)
                || KANA_VOICING_MARKS.contains(&cp)
                || canonical_combining_class(cp) == 0)
                && !is_py_space(cp)
        })
        .flat_map(char::to_lowercase)
        .collect()
}

/// `normalize_with_offsets` over chars: `(chars, offsets)` of equal length.
pub(crate) fn normalize_chars(text: &str) -> (Vec<char>, Vec<usize>) {
    let mut chars: Vec<char> = Vec::new();
    let mut offsets: Vec<usize> = Vec::new();
    let mut pending_space: Option<usize> = None;
    for (index, c) in text.chars().enumerate() {
        if is_py_space(c) {
            if pending_space.is_none() && !chars.is_empty() {
                pending_space = Some(index);
            }
            continue;
        }
        let folded = fold_char(c);
        if folded.is_empty() {
            continue;
        }
        if let Some(at) = pending_space.take() {
            chars.push(' ');
            offsets.push(at);
        }
        // Folding can yield several code points ("ﬁ" -> "fi"); map each back.
        for cp in folded.chars() {
            chars.push(cp);
            offsets.push(index);
        }
    }
    (chars, offsets)
}

/// Fold `text` and collapse whitespace, keeping a map back to it.
///
/// Leading and trailing whitespace is dropped and every internal whitespace
/// run becomes one space. `offsets[i]` is the `char` index in `text` of the
/// character that produced the `i`-th `char` of the normalised string (for a
/// collapsed run, its first character).
pub fn normalize_with_offsets(text: &str) -> (String, Vec<usize>) {
    let (chars, offsets) = normalize_chars(text);
    (chars.into_iter().collect(), offsets)
}

/// The pieces of `quote` between its ellipses, for locating each on its own.
/// Python's `split_at_ellipses`.
///
/// A model that shortens a quote marks the cut with an ellipsis, and the
/// shortened quote is then nowhere in the paper, though every piece of it may
/// be. An ellipsis is the character "\u{2026}" or a run of three or more full
/// stops, alone or mixed. Each piece is trimmed of whitespace (Python's
/// `str.isspace`) and of what an ellipsis leaves next to it: a comma,
/// semicolon or colon, an opening bracket at its end and a closing one at its
/// start (the halves of "[...]" or "(\u{2026})"). Empty pieces are dropped, so
/// a leading or trailing ellipsis leaves one piece.
///
/// Returns the trimmed, non-empty pieces in order; empty when `quote` has no
/// ellipsis (or nothing but ellipses).
#[must_use]
pub fn split_at_ellipses(quote: &str) -> Vec<String> {
    let chars: Vec<char> = quote.chars().collect();
    let mut pieces: Vec<&[char]> = Vec::new();
    let (mut start, mut index) = (0, 0);
    while index < chars.len() {
        let mut end = index;
        while end < chars.len() && (chars[end] == '.' || chars[end] == ELLIPSIS) {
            end += 1;
        }
        let run = &chars[index..end];
        if run.contains(&ELLIPSIS) || run.len() >= ELLIPSIS_MIN_DOTS {
            pieces.push(&chars[start..index]);
            start = end;
        }
        index = end.max(index + 1);
    }
    if pieces.is_empty() {
        return Vec::new();
    }
    pieces.push(&chars[start..]);
    pieces
        .into_iter()
        .map(trim_piece)
        .filter(|piece| !piece.is_empty())
        .collect()
}

/// `piece` without the whitespace and ellipsis leftovers at its ends.
fn trim_piece(piece: &[char]) -> String {
    let (mut start, mut end) = (0, piece.len());
    while start < end
        && (is_python_space(piece[start]) || PIECE_LEADING_TRIM.contains(piece[start]))
    {
        start += 1;
    }
    while end > start
        && (is_python_space(piece[end - 1]) || PIECE_TRAILING_TRIM.contains(piece[end - 1]))
    {
        end -= 1;
    }
    piece[start..end].iter().collect()
}

/// Whether `fragment` occurs exactly once in `text`, compared after
/// normalisation on both sides. Overlapping occurrences count; an empty
/// normalised fragment is never found.
pub fn occurs_once(fragment: &str, text: &str) -> bool {
    let (needle, _) = normalize_chars(fragment);
    let (haystack, _) = normalize_chars(text);
    if needle.is_empty() {
        return false;
    }
    let mut starts = haystack.windows(needle.len()).filter(|w| *w == needle);
    starts.next().is_some() && starts.next().is_none()
}

/// An accepted span of the original text, in `char` indices.
///
/// Built only by [`find_passage`] (`#[non_exhaustive]`), so `start < end`
/// and `text` holds `end - start` characters.
#[derive(Debug, Clone, PartialEq, Eq)]
#[non_exhaustive]
pub struct PassageSpan {
    /// Start index in the original text.
    pub start: usize,
    /// End index (exclusive).
    pub end: usize,
    /// The original text's own wording for `start..end`.
    pub text: String,
}

/// Why a window that reached the threshold was rejected all the same.
///
/// Checked in declaration order, so a window differing in a number and a word
/// reports [`Number`](Self::Number).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[non_exhaustive]
pub enum PassageContradiction {
    /// A differing token holds a digit (a value, a sign, a decimal point) or
    /// is one of [`NUMBER_WORDS`] ("two" for "twenty"). Or the source's number
    /// has an exponent that the passage runs into the number ("103" for "10³";
    /// #528).
    Number,
    /// A differing token negates: one of [`NEGATION_WORDS`], part of one of
    /// [`UNSPACED_NEGATIONS`], a word ending "n't", a negated relation such as
    /// "≠", or the other side's word with one of [`NEGATING_PREFIXES`]
    /// ("ineffective" for "effective"). Or the passage reads as a whole
    /// sentence and its place in the source starts just past a listed word, a
    /// word ending "n't" or a negated relation (#950).
    Negation,
    /// A differing token is one of [`DIRECTION_WORDS`] ("increased",
    /// "lower", "<", "≥" ...).
    Direction,
    /// A word is replaced by another ("the INB group" for "the EI group") or
    /// moved (two arms swapped), an article aside (#651); a word is added at
    /// the quote's start or end where the source has another; or any letter
    /// differs in a script without word lists (Thai, Lao, Khmer, Myanmar;
    /// #946).
    Word,
}

impl PassageContradiction {
    /// The name Python's `PassageContradiction` gives the value.
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Number => "number",
            Self::Negation => "negation",
            Self::Direction => "direction",
            Self::Word => "word",
        }
    }
}

/// Result of [`find_passage`].
///
/// Built only by [`find_passage`] (`#[non_exhaustive]`), so the invariants
/// Python's `PassageMatch.__post_init__` checks hold by construction.
#[derive(Debug, Clone, PartialEq)]
#[non_exhaustive]
pub struct PassageMatch {
    /// Best similarity found, in `[0, 1]`: 1.0 for a passage found verbatim
    /// after normalisation; 0.0 when no candidate location was found at all
    /// or the passage is too long to reach the threshold. Reported even when
    /// the match is rejected.
    pub similarity: f64,
    /// The matched span, or `None` when the match was rejected.
    pub span: Option<PassageSpan>,
    /// The normalised passage occurs verbatim in the normalised text,
    /// starting and ending on whole words and whole source characters, and
    /// that occurrence was accepted (one passed over under #950 or #528 is
    /// not). Only ever set with a span and a similarity of 1.0.
    pub exact: bool,
    /// Why the best window was rejected although it reached the threshold.
    /// Only ever set without a span; with similarity 1.0 on a verbatim passage
    /// whose every occurrence starts just past a negation (#950) or has an
    /// exponent the passage lost (#528), and that was accepted at no other
    /// place (#968).
    pub contradiction: Option<PassageContradiction>,
}

impl PassageMatch {
    /// Whether a span was accepted: at or above the threshold, and not
    /// contradicting.
    pub fn matched(&self) -> bool {
        self.span.is_some()
    }

    fn rejected(similarity: f64) -> Self {
        Self {
            similarity,
            span: None,
            exact: false,
            contradiction: None,
        }
    }
}

/// A `min_similarity` outside `(0, 1]`, or NaN.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct InvalidSimilarity(pub f64);

impl fmt::Display for InvalidSimilarity {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "min_similarity must be in (0, 1], got {}", self.0)
    }
}

impl std::error::Error for InvalidSimilarity {}

/// Find the best-scoring span of `text` it can locate for `passage`.
///
/// An exact match (after normalisation) is returned as the raw source span;
/// an occurrence that would start or end inside a word ("HR 0.9" in
/// "HR 0.95") or inside one source character ("=" in "≠") is not exact, and
/// the search moves on to the next occurrence and then to the fuzzy search.
/// An occurrence that starts just past a negation is passed over too when the
/// passage reads as a whole sentence (it ends on a full stop that is no
/// ellipsis, or opens with a capital the source does not have there; #950). If
/// every occurrence is such a one the fuzzy search runs for another place
/// (#968: the paper may say the same without the negation, a comma apart; a
/// window that overlaps one of those occurrences is no candidate), and unless
/// it accepts one the match is rejected with similarity 1.0 and
/// [`PassageContradiction::Negation`]. A fuzzy match whose window starts so is
/// rejected the same way, with its own similarity where no occurrence was
/// passed over; an opening article the window left out is looked past (#971).
/// A clause quoted without either sign ("differ significantly" from "did not
/// differ significantly") is accepted.
///
/// An occurrence is passed over in the same way, and a fuzzy match rejected,
/// with [`PassageContradiction::Number`] when the source's number has an
/// exponent that the passage writes as ordinary digits ("103" for "10³";
/// #528). The other way round is accepted: a text read from a PDF, or from
/// JATS before #952's fix, has often lost the exponent itself, and a passage
/// that has it is right.
///
/// A fuzzy match starts and ends on word boundaries (unless no boundary lies
/// near an estimated edge). The match is accepted when the best similarity
/// reaches `min_similarity` and the best window does not contradict the
/// passage (then `contradiction` says how, see [`PassageContradiction`]); its
/// span then holds the original source wording. A rejection after an exact
/// occurrence was passed over is that occurrence's: similarity 1.0 and its
/// reason, whatever the best window's own (#968).
/// A similarity of 0.0 means no candidate location was found: no fragment of
/// the passage occurs in the text, or every one that does occurs more than
/// `SEED_MAX_OCCURRENCES` times.
///
/// # Errors
///
/// [`InvalidSimilarity`] if `min_similarity` is outside `(0, 1]` or NaN.
pub fn find_passage(
    passage: &str,
    text: &str,
    min_similarity: f64,
) -> Result<PassageMatch, InvalidSimilarity> {
    // Negated so NaN is refused too.
    if !(min_similarity > 0.0 && min_similarity <= 1.0) {
        return Err(InvalidSimilarity(min_similarity));
    }
    let (norm_passage, passage_offsets) = normalize_chars(passage);
    let (norm_text, offsets) = normalize_chars(text);
    if norm_passage.is_empty() || norm_text.is_empty() {
        return Ok(PassageMatch::rejected(0.0));
    }

    // Collected once: every occurrence passed over reads it again.
    let original: Vec<char> = text.chars().collect();
    let first = passage.chars().nth(passage_offsets[0]);
    let passage_chars: Vec<char> = passage.chars().collect();
    let passage_powers = powers(
        &passage_chars,
        &norm_passage,
        &passage_offsets,
        0..norm_passage.len(),
        true,
    );
    let loses_exponent = |window: Range<usize>| {
        powers(&original, &norm_text, &offsets, window, false)
            .iter()
            .any(|(number, count)| *count > passage_powers.get(number).copied().unwrap_or(0))
    };
    let mut found = exact_at(&norm_passage, &original, &norm_text, &offsets, 0);
    let mut passed_over = Vec::new();
    let (mut past_negation, mut lost_exponent) = (false, false);
    while let Some(at) = found {
        let end = at + norm_passage.len();
        if loses_exponent(at..end) {
            lost_exponent = true;
        } else if starts_past_negation(
            first,
            &norm_passage,
            &original,
            &norm_text,
            &offsets,
            at,
            false,
        ) {
            past_negation = true;
        } else {
            return Ok(accepted(&original, &offsets, at, end, 1.0, true));
        }
        passed_over.push(at);
        found = exact_at(&norm_passage, &original, &norm_text, &offsets, at + 1);
    }
    if !fits_text(norm_passage.len(), norm_text.len(), min_similarity) {
        return Ok(PassageMatch::rejected(0.0));
    }
    // Past the occurrences passed over the search goes on (#968), and a
    // place it cannot accept leaves their verdict standing.
    let rejected = |similarity: f64, contradiction: Option<PassageContradiction>| {
        let (similarity, contradiction) = if lost_exponent {
            (1.0, Some(PassageContradiction::Number))
        } else if past_negation {
            (1.0, Some(PassageContradiction::Negation))
        } else {
            (similarity, contradiction)
        };
        PassageMatch {
            contradiction,
            ..PassageMatch::rejected(similarity)
        }
    };

    let max_edits = max_edit_points(norm_passage.len(), norm_text.len(), min_similarity);
    let mut matcher = SequenceMatcher::new(&norm_passage);

    let (mut best_similarity, mut best_start, mut best_end) = (0.0, 0, 0);
    for anchor in candidate_anchors(&norm_passage, &norm_text, max_edits, &passed_over) {
        let (similarity, start, end) = refine_window(
            &mut matcher,
            &norm_text,
            anchor,
            norm_passage.len(),
            max_edits + 1,
            min_similarity,
        );
        // A window that overlaps an occurrence passed over is that place again
        // (a symbol before it, a word into it, or on over a citation mark), and
        // no candidate.
        let overlaps = |&at: &usize| at < end && start < at + norm_passage.len();
        if similarity > best_similarity && !passed_over.iter().any(overlaps) {
            (best_similarity, best_start, best_end) = (similarity, start, end);
        }
    }

    if best_similarity < min_similarity {
        return Ok(rejected(best_similarity, None));
    }
    let quoted_tokens = tokens(&norm_passage);
    let window_tokens = tokens(&norm_text[best_start..best_end]);
    // The window may leave out the article the passage opens with (#971).
    let past_article = window_tokens.first() != quoted_tokens.first()
        && quoted_tokens
            .first()
            .is_some_and(|word| ARTICLES.contains(&word.as_str()));
    let reason = if loses_exponent(best_start..best_end) {
        Some(PassageContradiction::Number)
    } else {
        let before = tokens_before(&original, &norm_text, &offsets, best_start);
        let after = tokens_after(&original, &norm_text, &offsets, best_end);
        contradiction(
            &quoted_tokens,
            &window_tokens,
            &before,
            &after,
            &BTreeSet::new(),
        )
        .and_then(|reason| {
            // Read again with its citation marks known, so that nothing accepted
            // without this reading is rejected by it (#954).
            let (window, marks) =
                marked_tokens(&original, &norm_text, &offsets, best_start..best_end);
            if marks.is_empty() {
                return Some(reason);
            }
            let whole = 0..norm_passage.len();
            let (quoted, _) = marked_tokens(&passage_chars, &norm_passage, &passage_offsets, whole);
            contradiction(&quoted, &window, &before, &after, &marks)
        })
    }
    .or_else(|| {
        // A comma the passage drops must not be what gets it past the rule.
        starts_past_negation(
            first,
            &norm_passage,
            &original,
            &norm_text,
            &offsets,
            best_start,
            past_article,
        )
        .then_some(PassageContradiction::Negation)
    });
    if reason.is_some() {
        return Ok(rejected(best_similarity, reason));
    }
    Ok(accepted(
        &original,
        &offsets,
        best_start,
        best_end,
        best_similarity,
        false,
    ))
}

/// What a token of the contradiction guard is made of.
#[derive(Clone, Copy, PartialEq, Eq)]
enum TokenKind {
    Letters,
    Number,
    Symbol,
}

/// Python's `str.isdecimal` for one character.
fn is_decimal(c: char) -> bool {
    DECIMAL_DIGIT.is_match(c.encode_utf8(&mut [0; 4]))
}

/// The spelling a decimal separator takes inside a number, if `c` is one.
fn decimal_point(c: char) -> Option<char> {
    DECIMAL_POINTS
        .iter()
        .find(|&&(from, _)| from == c)
        .map(|&(_, to)| to)
}

/// A word character that is not a decimal digit.
fn is_letter(c: char) -> bool {
    is_word_char(c) && !is_decimal(c)
}

/// Cut normalised text into the words, numbers and symbols the contradiction
/// guard compares, as Python's `_tokens` does.
///
/// A word is a run of letters (an apostrophe between two letters joins it), or
/// one character of a script written without spaces, as in [`cuts`]. A number
/// is a run of decimal digits, joined across a "." or middle dot between two
/// digits (the middle dot spelled "."; a comma parts it, so "1,204" is three
/// tokens), and opened by a "+" or "-" directly before a digit when no word
/// character precedes it but one of a script written without spaces ("为-0.5"). A letter and a digit always part. Every other
/// character is a token of its own, and a combining mark joins whichever token
/// it follows.
pub(crate) fn tokens(text: &[char]) -> Vec<String> {
    let mut tokens = Vec::new();
    let mut current = String::new();
    let mut kind: Option<TokenKind> = None;
    for (index, &c) in text.iter().enumerate() {
        let before = index.checked_sub(1).map(|i| text[i]);
        let after = text.get(index + 1).copied();
        let after_decimal = after.is_some_and(is_decimal);
        let mut c = c;
        let (extends, char_kind) = if !current.is_empty() && is_combining_mark(c) {
            (true, kind)
        } else if c == SPACE {
            (false, None)
        } else if is_decimal(c) {
            (kind == Some(TokenKind::Number), Some(TokenKind::Number))
        } else if is_word_char(c) {
            let joins =
                !is_unspaced_script(c) && !current.chars().next().is_some_and(is_unspaced_script);
            (
                kind == Some(TokenKind::Letters) && joins,
                Some(TokenKind::Letters),
            )
        } else if let (Some(TokenKind::Number), true, Some(point)) =
            (kind, after_decimal, decimal_point(c))
        {
            c = point;
            (true, kind)
        } else if kind == Some(TokenKind::Letters) && c == '\'' && after.is_some_and(is_letter) {
            (true, kind)
        } else if (c == '+' || c == '-')
            && after_decimal
            && !before.is_some_and(|b| is_word_char(b) && !is_unspaced_script(b))
        {
            (false, Some(TokenKind::Number))
        } else {
            (false, Some(TokenKind::Symbol))
        };
        if extends {
            current.push(c);
            continue;
        }
        if !current.is_empty() {
            tokens.push(std::mem::take(&mut current));
        }
        kind = char_kind;
        if char_kind.is_some() {
            current.push(c);
        }
    }
    if !current.is_empty() {
        tokens.push(current);
    }
    tokens
}

/// Whether `word` is `other` with a negating prefix ("ineffective", "effective").
fn negates(word: &str, other: &str) -> bool {
    other.chars().count() >= NEGATED_WORD_MIN_LENGTH
        && NEGATING_PREFIXES
            .iter()
            .any(|prefix| word.strip_prefix(prefix) == Some(other))
}

/// The exclusive end of the superscript citation mark starting at `text[at]`,
/// or `None` if none does (#954).
///
/// A mark is a whole run of superscript digits after punctuation
/// (`mortality.¹²`) or a word (`mortality¹²`), a space between them or not. What
/// the text cannot tell from a value is none: digits after a digit (`10³`,
/// `2010¹²`) or a word too short to be told from a unit or a symbol (`m²`,
/// `Ser¹⁵³`), a lone `²` or `³` after any word, a closing bracket or a short
/// word's full stop (`height²`, `lbs/in.²`, but `et al.²` too), and digits that a
/// letter, a digit or a sign follows (`¹³C`).
fn mark_end(original: &[char], text: &[char], offsets: &[usize], at: usize) -> Option<usize> {
    let raised = (at..text.len())
        .take_while(|&index| SUPERSCRIPT_DIGITS.contains(original[offsets[index]]))
        .count();
    let end = at + raised;
    if raised == 0
        || text
            .get(end)
            .is_some_and(|&next| is_word_char(next) || "+-".contains(next))
    {
        return None;
    }
    let edge = if at > 0 && text[at - 1] == SPACE {
        at - 1
    } else {
        at
    };
    let letters = letters_before(&text[..edge]);
    let before = *text[..edge].last()?;
    if letters < MARKED_WORD_MIN_LETTERS
        && !CLAUSE_ENDS.contains(&before)
        && !MARKED_PUNCTUATION.contains(before)
    {
        return None;
    }
    if raised == 1 && POWER_DIGITS.contains(&original[offsets[at]]) {
        let abbreviated = (1..MARKED_WORD_MIN_LETTERS).contains(&letters_before(&text[..edge - 1]));
        if letters > 0 || before == ')' || (before == '.' && abbreviated) {
            return None;
        }
    }
    Some(end)
}

/// How many letters `text` ends on, counted to [`MARKED_WORD_MIN_LETTERS`].
fn letters_before(text: &[char]) -> usize {
    text.iter()
        .rev()
        .take(MARKED_WORD_MIN_LETTERS)
        .take_while(|&&letter| is_letter(letter))
        .count()
}

/// The tokens of `text[range]`, each superscript citation mark one of its own,
/// and the indices of those that are marks (#954).
///
/// [`tokens`] alone joins a mark to the number before its full stop
/// (`in 2010.¹²` is `2010.12`).
fn marked_tokens(
    original: &[char],
    text: &[char],
    offsets: &[usize],
    range: Range<usize>,
) -> (Vec<String>, BTreeSet<usize>) {
    let (mut found, mut marks) = (Vec::new(), BTreeSet::new());
    let (mut at, mut cut) = (range.start, range.start);
    while at < range.end {
        if let Some(end) = mark_end(original, text, offsets, at) {
            let end = end.min(range.end);
            found.extend(tokens(&text[cut..at]));
            marks.insert(found.len());
            found.push(text[at..end].iter().collect());
            (at, cut) = (end, end);
        } else {
            at += 1;
        }
    }
    found.extend(tokens(&text[cut..range.end]));
    (found, marks)
}

/// The source's tokens before a window's `start`, nearest first, up to its next
/// word, as Python's `_tokens_beside`: the best window leaves out a source word
/// the passage replaced at its very start or end, so the guard must see what
/// stood there. They stop at the first space past a word or number, a
/// paragraph break or the end of the text.
fn tokens_before(original: &[char], text: &[char], offsets: &[usize], start: usize) -> Vec<String> {
    let reach = reach_of_word(original, text, offsets, (0..start).rev());
    let mut beside = tokens(&text[start - reach..start]);
    beside.reverse();
    beside
}

/// The source's tokens after a window's exclusive `end` (see
/// [`tokens_before`]): "group B" is located as "group", and the source goes on
/// "A".
fn tokens_after(original: &[char], text: &[char], offsets: &[usize], end: usize) -> Vec<String> {
    let reach = reach_of_word(original, text, offsets, end..text.len());
    tokens(&text[end..end + reach])
}

/// How many characters along `indices` come before the first space past a word
/// or number, a paragraph break or the end of the text.
fn reach_of_word(
    original: &[char],
    text: &[char],
    offsets: &[usize],
    indices: impl Iterator<Item = usize>,
) -> usize {
    let mut word_seen = false;
    let mut reach = 0;
    for index in indices {
        if text[index] == SPACE {
            let gap = &original[offsets[index]..offsets[index + 1]];
            let breaks = gap.iter().filter(|&&c| c == '\n').count();
            if word_seen || breaks >= PARAGRAPH_LINE_BREAKS {
                break;
            }
        }
        word_seen = word_seen || is_word_char(text[index]);
        reach += 1;
    }
    reach
}

/// Whether `token` ends on a word character: a word or a number.
fn is_word(token: &str) -> bool {
    token.chars().next_back().is_some_and(is_word_char)
}

/// Whether `token` is one of [`CLAUSE_ENDS`].
fn ends_clause(token: &str) -> bool {
    let mut chars = token.chars();
    chars.next().is_some_and(|c| CLAUSE_ENDS.contains(&c)) && chars.next().is_none()
}

/// Whether `token` negates on its own: a listed word, "...n't", or a negated
/// relation.
fn is_negation(token: &str) -> bool {
    NEGATION_WORDS.contains(&token)
        || token.ends_with("n't")
        || token.chars().any(|c| NEGATION_MARKS.contains(&c))
}

/// The numbers in `text[range]` that have an exponent, spelled "10^3", each with
/// how often it occurs (#528), as Python's `_powers`.
///
/// Folding makes "10³" and "103" equal, a thousand and a hundred and three. An
/// exponent is a run of superscript digits directly after an ordinary digit, so
/// the "²" of "m²" is none, nor the "²" of "SO₄²⁻", the "³" of "10⁻³" or the
/// citation in "mortality.¹²": run into the text they make no other number.
/// In the passage (`quoted`) any digit but a superscript one is a base: "SO₄²⁻"
/// for the source's "SO4²⁻" has not lost the "²".
fn powers(
    original: &[char],
    text: &[char],
    offsets: &[usize],
    range: Range<usize>,
    quoted: bool,
) -> HashMap<String, usize> {
    let mut found = HashMap::new();
    let mut number = String::new();
    for at in range.clone() {
        if is_decimal(text[at]) {
            // A superscript digit is not decimal, so only the exponent's first
            // digit opens it.
            if !number.is_empty()
                && SUPERSCRIPT_DIGITS.contains(original[offsets[at]])
                && (is_decimal(original[offsets[at - 1]])
                    || (quoted && !SUPERSCRIPT_DIGITS.contains(original[offsets[at - 1]])))
            {
                number.push('^');
            }
            number.push(text[at]);
        }
        if !is_decimal(text[at]) || at + 1 == range.end {
            if number.contains('^') {
                *found.entry(std::mem::take(&mut number)).or_insert(0) += 1;
            }
            number.clear();
        }
    }
    found
}

/// Whether the passage reads as a sentence that the source, at `at` (where an
/// occurrence or a fuzzy match's window starts), negates (#950), as Python's
/// `_starts_past_negation`. "Adverse events were observed." occurs word for
/// word in "No adverse events were observed.", and a reader takes it for the
/// opposite claim. A clause quoted inside the answer's own negation ("did not
/// differ significantly") is right, though, so only a passage that presents
/// itself as a whole sentence is tested: it ends on a full stop (an ellipsis
/// is none), or it opens with a capital (`first`, the passage's first
/// character as written) where the source has none. Then the source's word
/// directly before `at`, in the same clause, table cell and paragraph, must be
/// a negation ([`is_negation`]). Any symbol but a clause mark is looked past
/// (the hyphen of "Non-significant", a bracket, a quote mark); a word or number
/// between the two, a citation marker's too, ends the walk, so a negation
/// further off is not seen. With `past_article` (a fuzzy match's window left
/// out the article the passage opens with) the source's article before `at` is
/// looked past too (#971): "A priori analyses were reported, in ..." is located
/// in "Non-a priori analyses were reported in ..." as "priori ...", since a
/// window starts after a space and the "a" is joined to the "Non-".
fn starts_past_negation(
    first: Option<char>,
    passage: &[char],
    original: &[char],
    text: &[char],
    offsets: &[usize],
    at: usize,
    past_article: bool,
) -> bool {
    let capitalised =
        first.is_some_and(char::is_uppercase) && !original[offsets[at]].is_uppercase();
    // An ellipsis folds to full stops, and says the passage goes on.
    let ends_sentence = passage.last().is_some_and(|c| SENTENCE_ENDS.contains(c))
        && !passage.ends_with(&['.'; ELLIPSIS_MIN_DOTS]);
    if !capitalised && !ends_sentence {
        return false;
    }
    // A "No" in the table cell before answers that cell's own row heading.
    for gap in (0..at).rev().take_while(|&gap| !is_word_char(text[gap])) {
        let between = &original[offsets[gap]..offsets[gap + 1]];
        if text[gap] == SPACE && between.contains(&CELL_SEPARATOR) {
            return false;
        }
    }
    tokens_before(original, text, offsets, at)
        .iter()
        .find(|&token| {
            let article = past_article && ARTICLES.contains(&token.as_str());
            (is_word(token) && !article) || ends_clause(token)
        })
        .is_some_and(|token| is_word(token) && is_negation(token))
}

/// The source word that a word the passage adds at a window's edge stands in
/// for, as Python's `_word_past`. `beside` holds the source's tokens past that
/// edge, `added` the passage's past the last one matched there and `unmatched`
/// the window's own. None if the passage adds no word there or the clause ends
/// before the source's next one. A clause mark ends it unless the passage has
/// the mark there too: "fatigue, nausea" quoted as "fatigue, vomiting" goes on
/// past the comma as the source does. Brackets, quotes and dashes are looked
/// past.
fn word_past<'a>(
    beside: &'a [String],
    added: &[String],
    unmatched: &[String],
) -> Option<&'a String> {
    if !added.iter().any(|token| is_word(token)) || unmatched.iter().any(|token| ends_clause(token))
    {
        return None;
    }
    beside
        .iter()
        .find(|&token| is_word(token) || (ends_clause(token) && !added.contains(token)))
        .filter(|&token| is_word(token))
}

/// Whether `tokens[start..end]` holds any part of one of
/// [`UNSPACED_NEGATIONS`], as Python's `_touches_negation`: "認められない"
/// quoted as "認められい" is no less a changed negation than one that loses
/// the whole "ない".
fn touches_negation(tokens: &[String], start: usize, end: usize) -> bool {
    start < end
        && UNSPACED_NEGATIONS.iter().any(|phrase| {
            let phrase = self::tokens(&phrase.chars().collect::<Vec<_>>());
            ((start + 1).saturating_sub(phrase.len())..end)
                .any(|at| tokens.get(at..at + phrase.len()) == Some(&phrase[..]))
        })
}

/// Whether `c` is a letter of an unspaced script without word lists (Thai,
/// Lao ...). Nothing tells a harmless change from a dropped "not" there, so
/// any counts.
fn is_unlisted_script(c: char) -> bool {
    c < FIRST_LISTED_UNSPACED && is_unspaced_script(c) && is_letter(c)
}

/// Whether a window's tokens contradict the passage's, as Python's
/// `_contradiction`: the tokens are aligned (the window as `a`, the passage as
/// `b`) and every token left unmatched, on either side, is tested, except a
/// citation marker left unmatched whole, bracketed or one of `marks` (a quote
/// dropping the source's "[12]" changes no claim); then [`rewords`]. `before`
/// and `after` are the source's tokens beside the window ([`tokens_before`]): a
/// word the passage adds there replaces the source's. `marks` are the indices
/// of the window's tokens that are superscript marks ([`marked_tokens`]).
fn contradiction(
    passage: &[String],
    window: &[String],
    before: &[String],
    after: &[String],
    marks: &BTreeSet<usize>,
) -> Option<PassageContradiction> {
    let (passage_ids, window_ids) = token_ids(passage, window);
    let mut matcher = SequenceMatcher::new(&passage_ids);
    matcher.set_a(&window_ids);
    let (mut window_only, mut passage_only): (Vec<&str>, Vec<&str>) = (Vec::new(), Vec::new());
    let mut negated = false;
    let (mut window_at, mut passage_at) = (0, 0);
    let blocks = matcher.matching_blocks();
    for block in &blocks {
        let unmarked: Vec<&str> = (window_at..block.a)
            .filter(|at| !marks.contains(at))
            .map(|at| window[at].as_str())
            .collect();
        window_only.extend(without_citation_markers(&unmarked));
        let added: Vec<&str> = passage[passage_at..block.b]
            .iter()
            .map(String::as_str)
            .collect();
        passage_only.extend(without_citation_markers(&added));
        negated = negated
            || touches_negation(window, window_at, block.a)
            || touches_negation(passage, passage_at, block.b);
        (window_at, passage_at) = (block.a + block.size, block.b + block.size);
    }
    let first = &blocks[0];
    let head = &passage[..first.b];
    let word_before = word_past(before, head, &window[..first.a]);
    // The last block is a sentinel; before it stands the last that matched, if any.
    let last = &blocks[blocks.len().saturating_sub(2)];
    let word_after = word_past(
        after,
        &passage[last.b + last.size..],
        &window[last.a + last.size..],
    );
    // `rewords` lets an article added at the start by, so a listed word it stands
    // in for is tested here ("The treatment" for "No treatment"). A digit there
    // may be a superscript citation, so it is not.
    let is_number = |word: &&String| word.chars().next_back().is_some_and(is_decimal);
    window_only.extend(
        word_before
            .filter(|word| !is_number(word))
            .map(String::as_str),
    );
    let differing = || window_only.iter().chain(&passage_only).copied();
    if differing().any(|token| NUMBER_WORDS.contains(&token) || token.chars().any(is_decimal)) {
        return Some(PassageContradiction::Number);
    }
    let prefixed = window_only.iter().any(|one| {
        passage_only
            .iter()
            .any(|other| negates(one, other) || negates(other, one))
    });
    if negated || differing().any(is_negation) || prefixed {
        return Some(PassageContradiction::Negation);
    }
    if differing().any(|token| DIRECTION_WORDS.contains(&token)) {
        return Some(PassageContradiction::Direction);
    }
    let unlisted = differing().any(|token| token.chars().next().is_some_and(is_unlisted_script));
    (unlisted || rewords(passage, window, word_before.is_some(), word_after.is_some()))
        .then_some(PassageContradiction::Word)
}

/// Whether a word of the window is replaced by another, or moved, in the
/// passage (#651), as Python's `_rewords`: a stretch between two matching
/// blocks holds different words on both sides, or a word is left out in one
/// and added in another. A word only left out, added or doubled is neither,
/// unless it is added where the window ends and the source goes on: it stands
/// in for the source's next word. An article may change, and a word may be
/// parted ("treat-ment"). The words are aligned on their own, so changed
/// punctuation cannot shift the alignment.
fn rewords(passage: &[String], window: &[String], word_before: bool, word_after: bool) -> bool {
    let words = |tokens: &[String]| -> Vec<String> {
        let is_word = |t: &&String| t.chars().next().is_some_and(is_letter);
        tokens.iter().filter(is_word).cloned().collect()
    };
    let (passage, window) = (words(passage), words(window));
    let (passage_ids, window_ids) = token_ids(&passage, &window);
    let mut matcher = SequenceMatcher::new(&passage_ids);
    matcher.set_a(&window_ids);
    let is_article = |word: &String| ARTICLES.contains(&word.as_str());
    let (mut dropped, mut added): (Vec<&String>, Vec<&String>) = (Vec::new(), Vec::new());
    let (mut window_at, mut passage_at) = (0, 0);
    for block in matcher.matching_blocks() {
        let old = &window[window_at..block.a];
        let new = &passage[passage_at..block.b];
        if old.is_empty() && !new.is_empty() {
            // An "a" the quote ends on is a name ("group A"), never an article.
            if word_after && block.a == window.len() && block.b == passage.len() {
                return true;
            }
            let at_start = window_at == 0 && passage_at == 0;
            if word_before && at_start && !new.iter().all(is_article) {
                return true;
            }
        }
        (window_at, passage_at) = (block.a + block.size, block.b + block.size);
        if old.concat() == new.concat() || old.iter().chain(new).all(is_article) {
            continue;
        }
        if !old.is_empty() && !new.is_empty() {
            return true;
        }
        dropped.extend(old);
        added.extend(new);
    }
    dropped
        .iter()
        .any(|word| !is_article(word) && added.contains(word))
}

/// The passage's and the window's tokens as ids, equal tokens sharing one:
/// the matcher needs `Copy` elements and a `String` is not one.
fn token_ids(passage: &[String], window: &[String]) -> (Vec<usize>, Vec<usize>) {
    let mut ids: HashMap<String, usize> = HashMap::new();
    let mut id_of = |token: &String| -> usize {
        let next = ids.len();
        *ids.entry(token.clone()).or_insert(next)
    };
    let passage = passage.iter().map(&mut id_of).collect();
    (passage, window.iter().map(id_of).collect())
}

/// `tokens` less every bracketed citation marker in them ("[12]", "[3, 4]",
/// "[5-7]"), as Python's `_without_citation_markers`: "[", whole numbers
/// parted by "," or "-", then "]". "[0.5]", "[-5]" and "[95% ci ...]" are not
/// markers.
fn without_citation_markers<'a>(tokens: &[&'a str]) -> Vec<&'a str> {
    let mut kept = Vec::new();
    let mut at = 0;
    while at < tokens.len() {
        match citation_marker_end(tokens, at) {
            Some(end) => at = end,
            None => {
                kept.push(tokens[at]);
                at += 1;
            }
        }
    }
    kept
}

/// End of the bracketed citation marker starting at `tokens[at]`, if one does.
fn citation_marker_end(tokens: &[&str], mut at: usize) -> Option<usize> {
    if tokens[at] != "[" {
        return None;
    }
    at += 1;
    while at + 1 < tokens.len() && !tokens[at].is_empty() && tokens[at].chars().all(is_decimal) {
        if tokens[at + 1] == "]" {
            return Some(at + 2);
        }
        if !CITATION_MARKER_SEPARATORS.contains(&tokens[at + 1]) {
            return None;
        }
        at += 2;
    }
    None
}

/// First occurrence of `passage` in `text`, from `from`, whose edges cut nothing (see
/// [`cuts`]): an occurrence inside a word or one source character does not
/// say what the source says. One that ends where a superscript citation mark
/// starts ([`mark_end`]) cuts nothing.
fn exact_at(
    passage: &[char],
    original: &[char],
    text: &[char],
    offsets: &[usize],
    from: usize,
) -> Option<usize> {
    let mut found = find_from(text, passage, from);
    while let Some(at) = found {
        let end = at + passage.len();
        if !cuts(text, offsets, at)
            && (!cuts(text, offsets, end) || mark_end(original, text, offsets, end).is_some())
        {
            return Some(at);
        }
        found = find_from(text, passage, at + 1);
    }
    None
}

/// Whether a window edge at `index` of normalised `text` cuts into something:
/// the characters either side come from one source character ("ﬁ", "≠"),
/// the one after it is a combining mark (it belongs to the one before), or
/// both are word characters, unless one of them is of a script written
/// without spaces ([`is_unspaced_script`], #935): there each character is a
/// word (UAX #29 splits Han so), so a quoted phrase may start or end inside a
/// run of Han, or between Han and a digit. An edge at either end of the text
/// cuts nothing.
fn cuts(text: &[char], offsets: &[usize], index: usize) -> bool {
    if index == 0 || index >= text.len() {
        return false;
    }
    let (before, after) = (text[index - 1], text[index]);
    offsets[index - 1] == offsets[index]
        || is_combining_mark(after)
        || (is_word_char(before)
            && is_word_char(after)
            && !(is_unspaced_script(before) || is_unspaced_script(after)))
}

/// Letters, digits and combining marks, as Python's `str.isalnum()` or
/// general category M. Rust's `is_alphanumeric` also counts the negative
/// circled and squared Latin letters (U+1F150..=U+1F189, Other_Alphabetic
/// symbols no fold decomposes), which Python does not; every other code
/// point of the folded alphabet agrees.
pub(crate) fn is_word_char(c: char) -> bool {
    is_combining_mark(c) || (c.is_alphanumeric() && !('\u{1f150}'..='\u{1f189}').contains(&c))
}

/// Whether a passage this long could reach the threshold against the text.
///
/// A window `W` of the text matches at most `W` characters, so
/// `ratio <= 2W / (P + W) <= 2T / (P + T)`; that bound reaches `s` only when
/// `P <= T(2-s)/s`. Lengths are of the normalised strings.
pub(crate) fn fits_text(passage_length: usize, text_length: usize, min_similarity: f64) -> bool {
    passage_length as f64 * min_similarity <= text_length as f64 * (2.0 - min_similarity)
}

/// Upper bound on edit points in a window scoring `>= min_similarity`.
///
/// With `ratio = 2M / (P + W)` and the longest admissible window
/// `W = P(2-s)/s`, unmatched characters on both sides total at most
/// `(1-s)(P+W) = 2P(1-s)/s`. Each is at most one edit point, and the
/// alignment offset can drift by at most that much along the window.
///
/// Capped at `P + T`: candidate offsets lie in `(-P, T)`, so a larger bound
/// changes no result, and the cap keeps a vanishingly small threshold (whose
/// quotient is infinite) finite.
pub(crate) fn max_edit_points(
    passage_length: usize,
    text_length: usize,
    min_similarity: f64,
) -> usize {
    // Python's order of operations, so the floor is bit-identical.
    let bound = (2 * passage_length) as f64 * (1.0 - min_similarity) / min_similarity;
    bound.min((passage_length + text_length) as f64).floor() as usize
}

/// Python's `text.find(needle, from)` over chars (`needle` non-empty).
fn find_from(text: &[char], needle: &[char], from: usize) -> Option<usize> {
    text.get(from..)?
        .windows(needle.len())
        .position(|window| window == needle)
        .map(|at| at + from)
}

/// Rank text offsets where the passage plausibly starts, by seed votes.
///
/// A seed found inside one of the occurrences `passed_over` (their start
/// offsets) casts no vote (#972). Returns up to `MAX_CANDIDATE_REGIONS` offsets
/// (possibly negative), strongest first, more than `max_edits` apart.
fn candidate_anchors(
    passage: &[char],
    text: &[char],
    max_edits: usize,
    passed_over: &[usize],
) -> Vec<isize> {
    let seed_length = SEED_MIN_LENGTH.max(passage.len() / (max_edits + 1));
    // Sorted by offset, as Python's `sorted(votes)`.
    let mut votes: BTreeMap<isize, usize> = BTreeMap::new();
    for seed_start in (0..(passage.len() + 1).saturating_sub(seed_length)).step_by(seed_length) {
        let seed = &passage[seed_start..seed_start + seed_length];
        for position in occurrences(text, seed) {
            if passed_over
                .iter()
                .any(|&at| (at..at + passage.len()).contains(&position))
            {
                continue;
            }
            *votes
                .entry(position as isize - seed_start as isize)
                .or_insert(0) += 1;
        }
    }
    if votes.is_empty() {
        return Vec::new();
    }

    // Indels shift the offset by up to max_edits, splitting one location's
    // votes over neighbouring offsets: score each offset by its neighbourhood.
    let radius = max_edits as isize;
    let offsets: Vec<isize> = votes.keys().copied().collect();
    let mut cumulative = vec![0];
    for count in votes.values() {
        cumulative.push(cumulative[cumulative.len() - 1] + count);
    }
    let neighbourhood = |offset: isize| {
        let low = offsets.partition_point(|&o| o < offset - radius);
        let high = offsets.partition_point(|&o| o <= offset + radius);
        cumulative[high] - cumulative[low]
    };

    // Python's stable sort by (-neighbourhood, -votes) over ascending offsets.
    let mut ranked: Vec<(Reverse<usize>, Reverse<usize>, isize)> = offsets
        .iter()
        .map(|&offset| {
            (
                Reverse(neighbourhood(offset)),
                Reverse(votes[&offset]),
                offset,
            )
        })
        .collect();
    ranked.sort_unstable();
    let mut chosen: Vec<isize> = Vec::new();
    for (_, _, offset) in ranked {
        if chosen.iter().all(|&kept| (offset - kept).abs() > radius) {
            chosen.push(offset);
            if chosen.len() == MAX_CANDIDATE_REGIONS {
                break;
            }
        }
    }
    chosen
}

/// Positions of `seed` in `text`; empty if it occurs more than
/// `SEED_MAX_OCCURRENCES` times (too common to locate).
fn occurrences(text: &[char], seed: &[char]) -> Vec<usize> {
    let mut positions = Vec::new();
    let mut found = find_from(text, seed, 0);
    while let Some(position) = found {
        if positions.len() == SEED_MAX_OCCURRENCES {
            return Vec::new();
        }
        positions.push(position);
        found = find_from(text, seed, position + 1);
    }
    positions
}

/// Choose the best-scoring window near an anchor offset.
///
/// Aligns the passage against `text` around the anchor (`slack` on either
/// side) to estimate where it starts and ends, then, starting from the word
/// boundaries nearest those estimates, alternately moves the start, then the
/// end, to the best nearby word boundary. Refinement is skipped when the
/// alignment matches too few characters for any window to reach
/// `min_similarity`. Returns `(similarity, start, end)` in normalised indices.
fn refine_window(
    matcher: &mut SequenceMatcher,
    text: &[char],
    anchor: isize,
    passage_length: usize,
    slack: usize,
    min_similarity: f64,
) -> (f64, usize, usize) {
    let length = text.len();
    let (starts, ends, aligned) = edge_estimates(matcher, text, anchor, passage_length, slack);
    let start_candidates = near_boundaries(word_starts, text, starts, 0, length - 1);
    let end_candidates = near_boundaries(word_ends, text, ends, 1, length);
    let mut best_start = closest(&start_candidates, starts.0);
    let viable_ends: Vec<usize> = end_candidates
        .iter()
        .copied()
        .filter(|&end| end > best_start)
        .collect();
    let mut best_end = if viable_ends.is_empty() {
        closest(&[(best_start + passage_length).min(length)], ends.1)
    } else {
        closest(&viable_ends, ends.1)
    };
    let mut best = similarity(matcher, text, best_start, best_end, -1.0);
    // A window matching M characters scores at most 2M / (P + M); `aligned` is
    // difflib's count for the wider region, so this skips regions that are
    // almost surely too dissimilar.
    if ((2 * aligned) as f64) < min_similarity * (passage_length + aligned) as f64 {
        return (best, best_start, best_end);
    }
    for _ in 0..REFINEMENT_PASSES {
        for &start in &start_candidates {
            if start < best_end {
                let score = similarity(matcher, text, start, best_end, best);
                if score > best {
                    (best, best_start) = (score, start);
                }
            }
        }
        for &end in &end_candidates {
            if end > best_start {
                let score = similarity(matcher, text, best_start, end, best);
                if score > best {
                    (best, best_end) = (score, end);
                }
            }
        }
    }
    (best, best_start, best_end)
}

/// Word boundaries within `EDGE_SEARCH_MARGIN` of either estimate, sorted;
/// the estimates clamped to `lowest..=highest` when no boundary lies near
/// them (e.g. inside one very long token).
fn near_boundaries(
    boundaries: fn(&[char], isize, isize) -> BTreeSet<usize>,
    text: &[char],
    estimates: (isize, isize),
    lowest: usize,
    highest: usize,
) -> Vec<usize> {
    let mut found = BTreeSet::new();
    for estimate in [estimates.0, estimates.1] {
        found.extend(boundaries(
            text,
            estimate - EDGE_SEARCH_MARGIN,
            estimate + EDGE_SEARCH_MARGIN,
        ));
    }
    if found.is_empty() {
        found = [estimates.0, estimates.1]
            .into_iter()
            .map(|estimate| estimate.max(lowest as isize).min(highest as isize) as usize)
            .collect();
    }
    found.into_iter().collect()
}

/// The candidate nearest `target` (the lower one on ties).
fn closest(candidates: &[usize], target: isize) -> usize {
    *candidates
        .iter()
        .min_by_key(|&&candidate| ((candidate as isize - target).abs(), candidate))
        .expect("at least one candidate")
}

/// Estimate where the passage starts and ends near an anchor.
///
/// The passage is aligned against `text` from `slack` before the anchor to
/// `slack` past the anchored end. Returns `((start_low, start_high),
/// (end_low, end_high), aligned)`: edge estimates in normalised indices (not
/// clamped to the text; both pairs are the anchored window edges when the
/// alignment has no substantial block), and the number of passage characters
/// aligned.
fn edge_estimates(
    matcher: &mut SequenceMatcher,
    text: &[char],
    anchor: isize,
    passage_length: usize,
    slack: usize,
) -> ((isize, isize), (isize, isize), usize) {
    let (p, slack) = (passage_length as isize, slack as isize);
    let low = (anchor - slack).max(0);
    let high = (anchor + p + slack).min(text.len() as isize);
    matcher.set_a(window(text, low, high));
    let all_blocks = matcher.matching_blocks();
    let aligned = all_blocks.iter().map(|block| block.size).sum();
    let blocks: Vec<_> = all_blocks
        .iter()
        .filter(|block| block.size >= EDGE_BLOCK_MIN_LENGTH)
        .collect();
    let (Some(first), Some(last)) = (blocks.first(), blocks.last()) else {
        let anchored_end = anchor + p;
        return ((anchor, anchor), (anchored_end, anchored_end), aligned);
    };
    let first_at = low + first.a as isize;
    let last_end = low + (last.a + last.size) as isize;
    let unmatched_tail = p - (last.b + last.size) as isize;
    (
        (first_at - first.b as isize, first_at),
        (last_end, last_end + unmatched_tail),
        aligned,
    )
}

/// Python's `text[start:end]` for non-negative bounds.
fn window(text: &[char], start: isize, end: isize) -> &[char] {
    let start = (start.max(0) as usize).min(text.len());
    let end = (end.max(0) as usize).clamp(start, text.len());
    &text[start..end]
}

/// Ratio of the passage against `text[start..end]`, or `floor` when the cheap
/// upper bounds show the window cannot beat it.
fn similarity(
    matcher: &mut SequenceMatcher,
    text: &[char],
    start: usize,
    end: usize,
    floor: f64,
) -> f64 {
    matcher.set_a(window(text, start as isize, end as isize));
    if matcher.real_quick_ratio() <= floor || matcher.quick_ratio() <= floor {
        return floor;
    }
    matcher.ratio()
}

/// Whether a word ends at `before` and the next starts at `after`: at a space,
/// and beside any character of a script written without spaces (each is a word,
/// as in [`cuts`]), a mark staying with its letter (#946).
fn parts_words(before: char, after: char) -> bool {
    before == SPACE
        || after == SPACE
        || ((is_unspaced_script(before) || is_unspaced_script(after)) && !is_combining_mark(after))
}

/// Indices in `low..=high` where a word starts in normalised `text`.
fn word_starts(text: &[char], low: isize, high: isize) -> BTreeSet<usize> {
    let (low, high) = (low.max(0), high.min(text.len() as isize - 1));
    (low..=high)
        .map(|index| index as usize)
        .filter(|&index| {
            text[index] != SPACE && (index == 0 || parts_words(text[index - 1], text[index]))
        })
        .collect()
}

/// Exclusive indices in `low..=high` where a word ends in normalised `text`.
fn word_ends(text: &[char], low: isize, high: isize) -> BTreeSet<usize> {
    let (low, high) = (low.max(1), high.min(text.len() as isize));
    (low..=high)
        .map(|index| index as usize)
        .filter(|&index| {
            text[index - 1] != SPACE
                && (index == text.len() || parts_words(text[index - 1], text[index]))
        })
        .collect()
}

/// Map a normalised window (`start < end`) back onto whole characters of the
/// original text (`chars`), trimming whitespace at its edges.
fn accepted(
    chars: &[char],
    offsets: &[usize],
    start: usize,
    end: usize,
    similarity: f64,
    exact: bool,
) -> PassageMatch {
    let mut original_start = offsets[start];
    // Extend up to the next kept character so marks folded to nothing (an
    // NFD accent after the last letter) stay in the span; a window ending
    // inside a multi-code-point fold ("ﬁ") keeps the whole character.
    let next_kept = offsets.get(end).copied().unwrap_or(chars.len());
    let mut original_end = (offsets[end - 1] + 1).max(next_kept);
    // A window edge on a collapsed space maps to raw whitespace: trim it.
    let span = &chars[original_start..original_end];
    original_start += span.iter().take_while(|&&c| is_py_space(c)).count();
    original_end -= span.iter().rev().take_while(|&&c| is_py_space(c)).count();
    PassageMatch {
        similarity,
        span: Some(PassageSpan {
            start: original_start,
            end: original_end,
            text: chars[original_start..original_end].iter().collect(),
        }),
        exact,
        contradiction: None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::citations::sequence_matcher::WINDOWS_SET;
    use serde_json::{json, Value};

    // TestFitsText and TestMaxEditPoints, from tests/test_passage_match.py.

    include!("../../tests/data/passage_match_sentences.rs");

    const LONG_TEXT_REPEATS: usize = 10;

    /// Most windows a fuzzy search may score, whatever the text and passage
    /// length: per candidate region, the edge alignment, the estimated window,
    /// and per refinement pass every word boundary within `EDGE_SEARCH_MARGIN`
    /// of the two estimates of each edge. A bound on work rather than wall time
    /// (#533), since a clock fails on a loaded machine; Python's
    /// `MAX_WINDOWS_SCORED` is the same formula.
    const MAX_WINDOWS_SCORED: usize = MAX_CANDIDATE_REGIONS
        * (2 + REFINEMENT_PASSES * 2 * 2 * (2 * EDGE_SEARCH_MARGIN as usize + 1));

    fn abstract_text() -> String {
        SENTENCES.join(" ")
    }

    fn long_text() -> String {
        (0..LONG_TEXT_REPEATS)
            .map(|i| format!("Section {i}. {}", SENTENCES.join(" ")))
            .collect::<Vec<_>>()
            .join(" ")
    }

    /// `find_passage`'s result and the number of windows it scored.
    fn find_counting(passage: &str, text: &str) -> (PassageMatch, usize) {
        WINDOWS_SET.with(|n| n.set(0));
        let m = find_passage(passage, text, 0.95).expect("a valid threshold");
        (m, WINDOWS_SET.with(|n| n.get()))
    }

    #[test]
    fn long_passage_scores_a_bounded_number_of_windows() {
        // The whole ~1 kB abstract, with two edits, against a ~10 kB text.
        let text = long_text();
        let passage = abstract_text()
            .replace("twice daily", "twice-daily")
            .replace("Major", "Ma-jor");
        let (m, windows) = find_counting(&passage, &text);
        assert!(m.matched());
        // A search scoring one window per text character would exceed the bound.
        assert!(text.chars().count() > MAX_WINDOWS_SCORED);
        assert!(windows > 0 && windows <= MAX_WINDOWS_SCORED, "{windows}");
    }

    #[test]
    fn long_non_matching_passage_scores_a_bounded_number_of_windows() {
        let mut reversed = SENTENCES;
        reversed.reverse();
        let (m, windows) = find_counting(&reversed.join(" "), &abstract_text());
        assert!(!m.matched());
        assert!(windows > 0 && windows <= MAX_WINDOWS_SCORED, "{windows}");
    }

    #[test]
    fn long_text_scores_a_bounded_number_of_windows() {
        let text = long_text();
        let passage = SENTENCES[4].replace("hazard ratio", "hazard-ratio");
        let (m, windows) = find_counting(&passage, &text);
        assert!(m.matched());
        assert_eq!(m.span.as_ref().map(|s| s.text.as_str()), Some(SENTENCES[4]));
        assert!(text.chars().count() > MAX_WINDOWS_SCORED);
        assert!(windows > 0 && windows <= MAX_WINDOWS_SCORED, "{windows}");
    }

    #[test]
    fn unspaced_text_scores_a_bounded_number_of_windows() {
        // Every position is a word boundary there (#946).
        let sentence = "主要结局是治疗后第十二周的疼痛评分并且由盲法评估者在每次随访时进行记录";
        let text = (0..25)
            .map(|i| format!("第{i}节。患者被随机分配到两组。{sentence}。采用意向治疗分析。"))
            .collect::<Vec<_>>()
            .join("\n\n");
        let (m, windows) = find_counting(&sentence.replace("并且", "并"), &text);
        assert_eq!(m.span.as_ref().map(|s| s.text.as_str()), Some(sentence));
        assert!(text.chars().count() > MAX_WINDOWS_SCORED);
        assert!(windows > 0 && windows <= MAX_WINDOWS_SCORED, "{windows}");
    }

    #[test]
    fn fits_text_bound() {
        // P <= T(2-s)/s: at s=0.5, a 30-char passage fits a 10-char text.
        assert!(fits_text(30, 10, 0.5));
        assert!(!fits_text(31, 10, 0.5));
        assert!(fits_text(10, 10, 1.0));
        assert!(!fits_text(11, 10, 1.0));
    }

    #[test]
    fn only_the_seeds_inside_a_passed_over_occurrence_lose_their_vote() {
        // Back to back, so that one copy's end is the other's first position.
        let quote: Vec<char> = "alpha beta gamma delta epsilon".chars().collect();
        let lead: Vec<char> = "some words before ".chars().collect();
        let text = [lead.as_slice(), &quote, &quote].concat();
        let starts = [lead.len(), lead.len() + quote.len()];
        for (skipped, kept) in [(0, 1), (1, 0)] {
            let anchors = candidate_anchors(&quote, &text, 0, &[starts[skipped]]);
            assert_eq!(anchors, [starts[kept] as isize], "skipped {skipped}");
        }
    }

    #[test]
    fn max_edit_points_bound() {
        assert_eq!(max_edit_points(20, 1000, 0.95), 2);
        assert_eq!(max_edit_points(20, 1000, 1.0), 0);
        // 2 * 20 * 0.9 / 0.1 = 360, above P + T = 52.
        assert_eq!(max_edit_points(20, 32, 0.1), 52);
        assert_eq!(max_edit_points(20, 32, 1e-310), 52);
    }

    fn contradiction_of(passage: &[&str], window: &[&str]) -> Option<PassageContradiction> {
        let owned = |tokens: &[&str]| tokens.iter().map(|t| t.to_string()).collect::<Vec<_>>();
        contradiction(&owned(passage), &owned(window), &[], &[], &BTreeSet::new())
    }

    // TestTokens' prefix and side tests, from tests/test_passage_match.py.

    #[test]
    fn a_negating_prefix_on_either_side_negates() {
        let negation = Some(PassageContradiction::Negation);
        for (word, prefixed) in [
            ("effective", "ineffective"),
            ("asymptomatic", "symptomatic"),
            ("likely", "unlikely"),
            ("significant", "nonsignificant"),
            ("fit", "unfit"),
        ] {
            assert_eq!(contradiction_of(&[word, "x"], &[prefixed, "x"]), negation);
            assert_eq!(contradiction_of(&[prefixed, "x"], &[word, "x"]), negation);
        }
    }

    #[test]
    fn a_prefix_on_a_short_word_is_not_a_negation() {
        let word = Some(PassageContradiction::Word);
        assert_eq!(contradiction_of(&["at", "x"], &["t", "x"]), word);
        assert_eq!(contradiction_of(&["inn", "x"], &["inns", "x"]), word);
    }

    #[test]
    fn a_replaced_or_moved_word_is_a_contradiction() {
        for (passage, window, reworded) in [
            ("in the inb group", "in the ei group", true), // replaced
            ("group a improved", "group b improved", true), // "a" is a name here
            ("inb group and", "the group and", true),      // a name for an article
            ("sex and age", "age and sex", true),          // moved
            ("x was seen", "was seen x", true),            // moved
            ("a group and x", "the group and x", false),   // articles
            ("the x and y", "x and the y", false),         // an article moved
            ("x and and y", "x and y", false),             // doubled
            ("x y", "x also y", false),                    // dropped
            ("x anti body y", "x antibody y", false),      // parted
            ("x + / - y", "x ± y", false),                 // symbols only
            ("x : y ,", "x , y :", false),                 // punctuation moved
        ] {
            let split = |text: &'static str| text.split(' ').collect::<Vec<_>>();
            let reason = reworded.then_some(PassageContradiction::Word);
            let (passage, window) = (split(passage), split(window));
            assert_eq!(contradiction_of(&passage, &window), reason, "{passage:?}");
            assert_eq!(contradiction_of(&window, &passage), reason, "{window:?}");
        }
    }

    #[test]
    fn unmatched_tokens_on_either_side_count() {
        for (extra, reason) in [
            ("not", PassageContradiction::Negation),
            ("2", PassageContradiction::Number),
            ("less", PassageContradiction::Direction),
        ] {
            let with = ["did", extra, "reduce"];
            assert_eq!(contradiction_of(&["did", "reduce"], &with), Some(reason));
            assert_eq!(contradiction_of(&with, &["did", "reduce"]), Some(reason));
        }
        assert_eq!(
            contradiction_of(&["did", "reduce"], &["did", "reduce"]),
            None
        );
    }

    #[test]
    fn negation_outranks_direction() {
        assert_eq!(
            contradiction_of(
                &["did", "not", "reduce", "more"],
                &["did", "reduce", "less"]
            ),
            Some(PassageContradiction::Negation)
        );
    }

    #[test]
    fn a_near_spelling_is_not_forgiven() {
        // No stemming, no typo tolerance (docs/DECISIONS.md, #632).
        for (passage, window, reason) in [
            (
                &["increases", "x"][..],
                &["increased", "x"][..],
                PassageContradiction::Direction,
            ),
            (
                &["did", "not", "x"][..],
                &["didn't", "x"][..],
                PassageContradiction::Negation,
            ),
            (
                &["superioer", "x"][..],
                &["superior", "x"][..],
                PassageContradiction::Direction,
            ),
            (
                &["tumor", "x"][..],
                &["tumour", "x"][..],
                PassageContradiction::Word,
            ),
        ] {
            assert_eq!(contradiction_of(passage, window), Some(reason));
        }
    }

    #[test]
    fn a_citation_marker_is_dropped_only_whole() {
        let kept = |tokens: &[&str]| without_citation_markers(tokens).join(" ");
        assert_eq!(kept(&["a", "[", "12", "]", "b"]), "a b");
        assert_eq!(kept(&["[", "3", ",", "4", "-", "7", "]"]), "");
        assert_eq!(kept(&["[", "0.5", "]"]), "[ 0.5 ]");
        assert_eq!(kept(&["[", "2", "to", "5", "]"]), "[ 2 to 5 ]");
        assert_eq!(kept(&["[", "15"]), "[ 15");
        assert_eq!(kept(&["[", "]"]), "[ ]");
    }

    /// The differential oracle's cases for the two crate-private bounds and the
    /// contradiction guard's tokens; the integration test
    /// `tests/passage_match_oracle.rs` runs the rest.
    #[test]
    fn bounds_agree_with_python() {
        let cases: Value =
            serde_json::from_str(include_str!("../../tests/data/passage_match_cases.json"))
                .expect("cases parse");
        let expected: Value =
            serde_json::from_str(include_str!("../../tests/data/passage_match_expected.json"))
                .expect("expected parse");
        let mut checked = 0;
        for (case, want) in cases
            .as_array()
            .expect("a list")
            .iter()
            .zip(expected.as_array().expect("a list"))
        {
            let args = &case["args"];
            let size = |key: &str| args[key].as_u64().expect("a size") as usize;
            let similarity = || args["min_similarity"].as_f64().expect("a threshold");
            let got = match case["fn"].as_str() {
                Some("fits_text") => json!(fits_text(
                    size("passage_length"),
                    size("text_length"),
                    similarity()
                )),
                Some("max_edit_points") => json!(max_edit_points(
                    size("passage_length"),
                    size("text_length"),
                    similarity()
                )),
                Some("tokens") => json!(tokens(
                    &normalize_chars(args["text"].as_str().expect("a text")).0
                )),
                _ => continue,
            };
            assert_eq!(got, want["value"], "case {}", case["name"]);
            checked += 1;
        }
        assert!(checked > 0, "no bound cases in the corpus");
    }
}
