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

//! Is the PDF's metadata title the article's title?
//!
//! A PDF's `/Title` is often the *file's* name, a running header, or the
//! software that produced it — so it is believed only where page 1 corroborates
//! it, and only after a backstop has rejected shapes known to be junk.
//!
//! # Two rejections, and their order is load-bearing
//!
//! The junk backstop is consulted **before** page 1, so a document that cannot be
//! corroborated at all does not thereby get a free pass for a shape already known
//! to be junk.
//!
//! # Two uncheckable cases, deliberately opposite
//!
//! The distinction is the one a sampler draws between an unmeasured probe and a
//! failed one:
//!
//! * a page **read as empty** accepts the title — corroboration is then a test
//!   that could not be run, and rejecting would blank the title of every
//!   image-only scan, where the metadata is the only title signal there is;
//! * a page that **could not be read** rejects it — that is a test that
//!   *failed*, not one that was inapplicable, and a fault is not evidence. It is
//!   precisely where there is least reason to trust anything the file claims
//!   about itself.
//!
//! The backstop applies in both, so an unrunnable check is never a free pass.

use std::sync::LazyLock;

use regex::Regex;

use crate::fulltext::canonical::UNSPACED_SCRIPT_RANGES;
use crate::pyvalue::is_python_space;

/// A title of fewer than this many words is not an article title.
///
/// **Retained as defence-in-depth, not as a member the corpus currently earns.**
/// It was earned by exactly one row of 235 — `"Nepal Journ"`, a journal name
/// truncated mid-word in a running header, which page 1 really does print —
/// under the membership rule in [`looks_like_junk`]. Anchored containment now
/// rejects that row on its own, so re-measured over the corpus this threshold
/// rescues **nothing** corroboration does not already reject.
///
/// What it still covers, and anchoring does not: a short but *complete* junk
/// string that page 1 genuinely prints — a footer reading `"Layout 1"`.
/// Anchoring only catches junk cut mid-token. The corpus shows no such row, so
/// that cover is **argued rather than measured**.
///
/// A title rejected here is not lost: it falls through to the font-size
/// heuristic, which for a genuinely short title printed large returns it anyway.
pub const MIN_TITLE_WORDS: usize = 3;

/// The widest run of digits that may be a line or page number.
///
/// Four digits covers continuous journal pagination, while a longer run alone on
/// a line is an accession or job number whose removal would let a title match a
/// page with its distinguishing token gone.
pub const MAX_LINE_NUMBER_DIGITS: usize = 4;

/// Cyrillic (with its Supplement) and Hangul (#940), as inclusive code point
/// ranges: their letters and numbers make words as ASCII's do. Hangul is its
/// jamo block alone, because NFKD spells every syllable, compatibility jamo
/// and halfwidth jamo as conjoining jamo before `TOKEN` sees it. The Python's
/// `_WORD_SCRIPT_RANGES`; the `normalise/table-*` oracle cases hold both
/// languages' Unicode tables to one answer for every code point of these
/// ranges and of [`GREEK_RANGE`].
const WORD_SCRIPT_RANGES: [(u32, u32); 2] = [(0x0400, 0x052F), (0x1100, 0x11FF)];

/// Greek and Coptic (#940). Its letters make a word only
/// [`GREEK_WORD_MIN_LETTERS`] or more together.
const GREEK_RANGE: (u32, u32) = (0x0370, 0x03FF);

/// Fewer Greek letters than this together are a symbol, not a word.
///
/// An English title uses Greek letters as symbols (`Pol α`, `NF-κB`,
/// `β-Thalassemia`), and the two sides often disagree about them: of the
/// corpus's 325 rows, three `/Title` values dropped the letter the page prints
/// and two pages print it from a symbol font, as a private-use code point. All
/// five are accepted while the letter is a separator on both sides, and all
/// five are refused if it is a word. Every one of the corpus's 78 Greek runs is
/// a single letter, so the corpus constrains this bound only to be more than 1.
/// **3 rather than 2 is argued, not measured**: `γδ` and `αβ` (T cells) are
/// symbols too.
///
/// The cost is to Greek itself: a word of one or two letters (`η`, `με`, `το`)
/// is dropped, from both sides alike, so it is neither counted nor compared.
pub const GREEK_WORD_MIN_LETTERS: usize = 3;

/// Reduce `text` to the form both sides of the corroboration test compare in.
///
/// Line-break hyphenation is closed up first; the text is then decomposed,
/// its combining marks dropped, lowercased, and reduced to its tokens (runs of
/// ASCII letters and digits, of Cyrillic and Hangul and of Greek words, and
/// each letter or number of a script written without spaces: see `TOKEN`)
/// joined by single spaces, so `"新冠病毒"` is `"新 冠 病 毒"` (#931). That
/// absorbs the differences which separate a correct metadata title from its
/// printed form — case, the terminal period metadata usually drops, en-dash
/// versus hyphen, ligatures, diacritics, and the line break a wrapped title
/// carries — while keeping every difference that changes what the string says.
///
/// Three consequences of the fold in Cyrillic, Greek and Hangul (#940): `й`
/// reads as `и` (as `é` reads as `e`), a final `ς` reads as `σ`, and a Hangul
/// syllable is compared as its jamo. The final sigma is folded by name because
/// the two languages lowercase `Σ` differently (`char::to_lowercase` knows no
/// word end, Python's `str.lower()` does), and because a title set in capitals
/// has no final sigma to tell apart.
///
/// Two characters a PDF's text gives for another are read as the one meant,
/// each seen in a real PDF's page 1 beside a record title that spells the
/// character itself. U+2206 INCREMENT is what the Adobe Glyph List calls the
/// glyph `Delta`, so a Greek page prints `Διεπιστημονική` with it (`Ω` and `μ`
/// arrive as U+2126 and U+00B5, which NFKD already folds). U+318D HANGUL
/// LETTER ARAEA is the interpunct of Korean typesetting where the record has
/// U+00B7; NFKD would make it a jamo and join the two words, so it is a space
/// before NFKD sees it.
#[must_use]
pub fn normalise(text: &str) -> String {
    let closed: String = close_line_break_hyphens(text)
        .chars()
        .map(|c| match c {
            '\u{2206}' => '\u{0394}',
            '\u{318d}' => ' ',
            other => other,
        })
        .collect();
    let stripped = strip_combining_marks(&closed);
    let lowered: String = stripped
        .chars()
        .flat_map(char::to_lowercase)
        .map(|c| if c == 'ς' { 'σ' } else { c })
        .collect();
    TOKEN
        .find_iter(&lowered)
        .map(|m| m.as_str())
        .collect::<Vec<_>>()
        .join(" ")
}

/// A token: a run of ASCII letters and digits, of the letters and numbers of
/// Cyrillic and Hangul ([`WORD_SCRIPT_RANGES`]) and of Greek letters
/// [`GREEK_WORD_MIN_LETTERS`] or more together (#940), or one letter or number
/// of a script written without spaces (#931; [`UNSPACED_SCRIPT_RANGES`]), so
/// that a Russian or a Chinese title has words to count and to find on page 1.
/// Above the Basic Multilingual Plane the range alone decides, as in the PICO
/// agent's `WORD_TOKEN`.
///
/// **Every other non-ASCII letter is a separator**: an Arabic or Hebrew title
/// normalises to nothing and is refused as junk, a Greek letter alone or in a
/// pair is a symbol, and a ligature NFKD does not decompose (`æ`) splits the
/// token it sits in.
static TOKEN: LazyLock<Regex> = LazyLock::new(|| {
    let ranges = |keep: fn(&(u32, u32)) -> bool| -> String {
        UNSPACED_SCRIPT_RANGES
            .iter()
            .filter(|r| keep(r))
            .map(|(low, high)| format!("\\x{{{low:X}}}-\\x{{{high:X}}}"))
            .collect()
    };
    let bmp = ranges(|&(_, high)| high <= 0xFFFF);
    let astral = ranges(|&(low, _)| low > 0xFFFF);
    let class = |spans: &[(u32, u32)]| -> String {
        let spans: String = spans
            .iter()
            .map(|(low, high)| format!("\\x{{{low:X}}}-\\x{{{high:X}}}"))
            .collect();
        format!("[[\\p{{L}}\\p{{N}}]&&[{spans}]]")
    };
    let word = class(&WORD_SCRIPT_RANGES);
    let greek = class(&[GREEK_RANGE]);
    Regex::new(&format!(
        "(?:[a-z0-9]|{word}|{greek}{{{GREEK_WORD_MIN_LETTERS},}})+\
         |[[\\p{{L}}\\p{{N}}]&&[{bmp}]]|[{astral}]"
    ))
    .expect("a fixed pattern")
});

/// Close a hyphen that sits immediately before a line break.
///
/// A hyphen before a break is **typesetting, not spelling**: the word continues
/// on the next line. Anchored on the break, so an ordinary mid-line hyphen is
/// left alone and `dose-response` stays two tokens.
///
/// Four hyphen spellings are recognised, and the soft hyphen especially is
/// invisible in a source file — a class whose members cannot be seen is one a
/// later reader deletes as a duplicate of the plain `-`.
#[must_use]
pub fn close_line_break_hyphens(text: &str) -> String {
    let chars: Vec<char> = text.chars().collect();
    let mut out = String::with_capacity(text.len());
    let mut index = 0;
    while index < chars.len() {
        let ch = chars[index];
        if is_hyphen(ch) {
            // Python's `\s*\n\s*`: the whole run of whitespace, where it holds a
            // line break. A line number cut from the page leaves a blank line
            // here, so the run may hold more than one.
            let run = chars[index + 1..]
                .iter()
                .take_while(|c| is_python_space(**c))
                .count();
            let after = index + 1 + run;
            if chars[index + 1..after].contains(&'\n') {
                // The hyphen and the break go and the word joins up.
                index = after;
                continue;
            }
        }
        out.push(ch);
        index += 1;
    }
    out
}

/// Whether `ch` is one of the four hyphen spellings.
#[must_use]
pub fn is_hyphen(ch: char) -> bool {
    matches!(ch, '\u{002d}' | '\u{2010}' | '\u{2011}' | '\u{00ad}')
}

/// Remove every line that holds nothing but a number.
///
/// Preprint servers number the lines of a submitted manuscript, and a PDF reader
/// reports each number as its own line — *between* the lines of the title it sits
/// beside. Joining them into the page text splices digits into the middle of the
/// title, so a metadata title reading *"Coordinated leaf hydraulic thresholds
/// maintain virtually null stomatal safety margins…"* is not contained in a page
/// reading *"…virtually null 1 stomatal safety margins… 2 and nutrient
/// induced…"*, and a perfectly good title is rejected.
///
/// Measured: this was the **only** wrongly rejected title in 130 matched rows,
/// and it is a whole class of document rather than one file.
///
/// Note it does not only remove: excising a line also **joins** what sat either
/// side of it, which is how the wrapped title matches — so it can create a
/// containment the page does not literally print. That is the intended effect,
/// not a side-effect.
///
/// **The corpus constrains none of this.** Four independent mutations of the
/// digit bound change the answer on zero of 235 rows, so do not read a green
/// corpus run as having checked it.
#[must_use]
pub fn page_text_for_matching(page_one_text: &str) -> String {
    let mut out = String::with_capacity(page_one_text.len());
    for (index, line) in page_one_text.split('\n').enumerate() {
        if index > 0 {
            out.push('\n');
        }
        let trimmed = line.trim_matches(|c| c == ' ' || c == '\t');
        let is_number = !trimmed.is_empty()
            && trimmed.len() <= MAX_LINE_NUMBER_DIGITS
            && trimmed.chars().all(|c| c.is_ascii_digit());
        if !is_number {
            out.push_str(line);
        }
    }
    out
}

/// Whether `title` is a known junk shape, regardless of what page 1 says.
///
/// The backstop to corroboration, for junk the document *does* print — a running
/// header, a job number repeated in the footer. Every member is earned from a
/// measured corpus under the rule that it must reject at least one measured junk
/// title corroboration accepted, and no measured good one; **a shape the corpus
/// never showed does not become a member however obvious it looks**, which is the
/// reject-list this design exists to avoid.
#[must_use]
pub fn looks_like_junk(title: &str) -> bool {
    normalise(title).split_whitespace().count() < MIN_TITLE_WORDS
}

/// Why a metadata title was refused.
///
/// The public function returns `Option<String>` — every caller asks one binary
/// question and would discard a richer answer — but that collapses four unrelated
/// reasons, and the one party who wanted them is the human debugging why a title
/// vanished from one PDF. This enum is for a caller that wants to log them.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TitleRefusal {
    /// The metadata carried no title, or only whitespace.
    Absent,
    /// It matched a shape known to be junk.
    JunkShape,
    /// It holds no word characters at all.
    Wordless,
    /// Page 1 could not be read, so the title could not be corroborated.
    PageUnreadable,
    /// Page 1 carried text, and the title is not printed on it.
    NotPrinted,
}

/// The PDF's own metadata title, where the document corroborates it.
///
/// `page_one_text` is page 1's text, newline-separated:
///
/// * `Some("")` when page 1 was read and carried no text — an image-only scan;
/// * `None` when page 1 could not be read *at all*.
///
/// The two are **deliberately opposite** — see the module comment — and the
/// backstop applies in both, so an unrunnable check is never a free pass.
#[must_use]
pub fn accepted_metadata_title(
    metadata_title: Option<&str>,
    page_one_text: Option<&str>,
) -> Option<String> {
    accepted_metadata_title_why(metadata_title, page_one_text).ok()
}

/// As [`accepted_metadata_title`], saying **why** a title was refused.
///
/// # Errors
///
/// [`TitleRefusal`] naming which of the five reasons applied.
pub fn accepted_metadata_title_why(
    metadata_title: Option<&str>,
    page_one_text: Option<&str>,
) -> Result<String, TitleRefusal> {
    let title = metadata_title.unwrap_or_default().trim().to_string();
    if title.is_empty() {
        return Err(TitleRefusal::Absent);
    }
    // Asked **before** page 1, so a document that cannot be corroborated at all
    // does not thereby get a free pass for a shape already known to be junk.
    if looks_like_junk(&title) {
        return Err(TitleRefusal::JunkShape);
    }
    let wanted = normalise(&title);
    if wanted.is_empty() {
        return Err(TitleRefusal::Wordless);
    }
    let Some(page_one_text) = page_one_text else {
        // A test that **failed**, not one that was inapplicable: a fault is not
        // evidence, and this is where there is least reason to trust the file.
        return Err(TitleRefusal::PageUnreadable);
    };
    let page = normalise(&page_text_for_matching(page_one_text));
    if page.is_empty() {
        // A test that **could not be run**. Rejecting would blank the title of
        // every image-only scan, where the metadata is the only signal there is.
        return Ok(title);
    }
    // Anchored, so a title is not "contained" in a page that merely carries it
    // as a prefix of a longer word.
    //
    // shortcut: a script written without spaces has a token per character, so
    // anchoring holds only at a run's edge: a /Title cut inside a run of Han
    // ("新冠肺炎患者" on a page printing "重症新冠肺炎患者的研究") is accepted.
    // Upgrade (match whole printed lines there) once a measured CJK row shows
    // a truncated /Title (#931).
    //
    // shortcut: Korean is typeset with line breaks inside a word and no hyphen,
    // and a break always separates here, so a Korean title wrapped that way is
    // refused. Upgrade (compare Hangul without its spaces) once a measured
    // Korean /Title is lost to it (#940).
    if format!(" {page} ").contains(&format!(" {wanted} ")) {
        return Ok(title);
    }
    Err(TitleRefusal::NotPrinted)
}

/// Decompose compatibility characters and drop combining marks.
///
/// **NFKD plus a mark-strip, which is exactly what the Python's
/// `unicodedata.normalize("NFKD", …)` followed by a combining test does** — taken
/// from `unicode-normalization` rather than hand-rolled, and that is a deliberate
/// departure from the port's "hand-roll it if it is small" rule.
///
/// It is not small: the fold from a precomposed character to its base plus marks
/// covers about **1,900** characters, and a partial table fails **silently in the
/// dangerous direction** — two spellings of one title compare unequal, so a good
/// title is dropped with only a DEBUG line to say why, and a reviewer cannot see
/// the missing row because the symptom is an absence.
///
/// The first cut of this file *was* a hand-rolled table, guessed from the block
/// structure of Latin Extended-A. The oracle refuted it on both sides at once:
/// it folded `Ł` to `l` where NFKD leaves it alone, and it left `Đ` unfolded
/// where NFKD strips it to `D`. Both would have shipped as a title silently
/// accepted or refused.
///
/// **It adds no folds of its own.** NFKD does *not* expand the ligatures — `æ`
/// stays `æ`, and `ß` stays `ß` — so neither does this, and a "helpful" `æ` → `ae`
/// here would be a spelling the source tells apart.
#[must_use]
pub fn strip_combining_marks(text: &str) -> String {
    use unicode_normalization::UnicodeNormalization;
    text.nfkd().filter(|c| !is_combining_mark(*c)).collect()
}

/// Whether `ch` is a combining mark this module drops.
///
/// **A character with a canonical combining class**, which is what the Python's
/// `unicodedata.combining(c)` asks. It was four named blocks until #940, and
/// that differed from Python both ways: a Cyrillic titlo (U+0483) or a mark of
/// the Combining Diacritical Marks Supplement (U+1DC4) was kept and split the
/// word it sat in, and an enclosing circle (U+20DD, class 0) was dropped and
/// joined two.
#[must_use]
pub fn is_combining_mark(ch: char) -> bool {
    unicode_normalization::char::canonical_combining_class(ch) != 0
}
