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

//! Trial and review registry IDs found in a paper's text.
//!
//! Pure pattern matching, no model. [`REGISTRY_PATTERNS`] is pinned to
//! `tests/fixtures/registry_ids.json`, which Python's
//! `bmlib.quality.registry_ids` asserts against too. Offsets are code points,
//! end exclusive.

use regex::Regex;
use std::collections::HashSet;
use std::sync::OnceLock;

/// Source: bmlibrarian's `TRIAL_REGISTRY_PATTERNS`. PROSPERO is widened to
/// take the bare CRD number and the 12 digits it has issued since 2025; it
/// alone is under a case-insensitive flag throughout (inline, so Python shares
/// the string). ChiCTR's tail is ASCII: `\w` differs between Python and
/// Rust, and took the CJK word after an ID. A hyphen joins only its letter
/// group and its number (`ChiCTR-IOR-17013080`), so an ID stops at a dash
/// before a word or a second ID (`ChiCTR2000029308—the`, a typographic dash
/// read as `-`). INPLASY, OSF, IRCT, jRCT and EU CTR are new, and so are
/// JPRN's registry prefixes (`JPRN-jRCTs031180001`) and the one white space
/// between a registry's letters and its number (`NCT 05167019`, #908). The
/// second EudraCT pattern reads an EU CT number printed under that word
/// (#867); it is its own pattern, not an optional tail, so that
/// `EudraCT 2004-000123-12-001` still gives the first one's match. The two
/// EU CT patterns read an EU CT number under its own word (`EU CT`,
/// `EU-CT`, `EUCT` or `CTIS`), in its three-group form too (#926), the same
/// pair for the same reason. OSF spells out both cases (#869: its DOIs are
/// printed in capitals), because a case-insensitive flag reads U+0131 as `i`
/// in Python and not in Rust. `\x1c-\x1f` stands beside each `\s` because
/// Python's `\s` holds those four and Rust's does not.
pub const REGISTRY_PATTERNS: [&str; 23] = [
    r"NCT[\s\x1c-\x1f]?\d{8}",
    r"ISRCTN[\s\x1c-\x1f]?\d{8,}",
    r"EudraCT(?:[\s\x1c-\x1f:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}",
    r"EudraCT(?:[\s\x1c-\x1f:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}-\d{2}",
    r"(?:EU[\s\x1c-\x1f-]?CT|CTIS)(?:[\s\x1c-\x1f:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}",
    r"(?:EU[\s\x1c-\x1f-]?CT|CTIS)(?:[\s\x1c-\x1f:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}-\d{2}",
    r"ACTRN[\s\x1c-\x1f]?\d{14}",
    r"ChiCTR(?:-[A-Za-z]{2,5})?-?[0-9][A-Za-z0-9]*",
    r"CTRI/\d{4}/\d+/\d+",
    r"DRKS[\s\x1c-\x1f]?\d{8}",
    r"JPRN-[A-Za-z]+-?\d+",
    r"KCT[\s\x1c-\x1f]?\d{7}",
    r"PACTR[\s\x1c-\x1f]?\d{15}",
    r"SLCTR/\d{4}/\d+",
    r"TCTR[\s\x1c-\x1f]?\d{11}",
    r"UMIN[\s\x1c-\x1f]?\d{9}",
    r"NTR\d{4,}",
    r"(?i)(?:PROSPERO[\s\x1c-\x1f]*)?CRD[\s\x1c-\x1f]?\d{11,12}",
    r"INPLASY\d{9,10}",
    r"[Oo][Ss][Ff]\.[Ii][Oo]/[A-Za-z0-9]{5}",
    r"IRCT[\s\x1c-\x1f]?\d{12,14}N\d+",
    r"jRCT(?:[sabc]\d{9}|\d{10})",
    r"\d{4}-\d{6}-\d{2}-\d{2}",
];

/// Forms that are an ID only when a whole string is judged (a model-named ID,
/// whose quote backs it), never found in running text: EudraCT without its word,
/// and ANZCTR's `p` (prospectively registered), which a text's ID is found
/// without (#869).
pub const WHOLE_ONLY_PATTERNS: [&str; 2] = [r"\d{4}-\d{6}-\d{2}", r"ACTRN\d{14}p"];

/// Typographic dashes PDF extraction and publisher HTML print inside an ID
/// (#927): U+2010..=U+2015, the minus sign, the small and the full-width
/// hyphen-minus. Each is read as `-` before any pattern is tried, one code
/// point for one, so code-point offsets do not move and a found ID reads
/// with `-`.
pub const DASHES: &str = "\u{2010}\u{2011}\u{2012}\u{2013}\u{2014}\u{2015}\u{2212}\u{fe63}\u{ff0d}";

/// `text` with every [`DASHES`] character replaced by `-`.
fn fold_dashes(text: &str) -> String {
    text.chars()
        .map(|c| if DASHES.contains(c) { '-' } else { c })
        .collect()
}

/// One registry ID: its text and its span (code points, end exclusive).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RegistryMatch {
    /// The ID as written in the text, with `-` for a typographic dash ([`DASHES`]).
    pub id: String,
    /// First code point of the match.
    pub start: usize,
    /// One past the last code point of the match.
    pub end: usize,
}

/// The patterns, compiled once: (searching form, whole-string form). The
/// whole-only patterns come last and are searched for nowhere, so
/// [`searching`] takes the first [`REGISTRY_PATTERNS`] entries.
fn compiled() -> &'static [(Regex, Regex)] {
    static CELL: OnceLock<Vec<(Regex, Regex)>> = OnceLock::new();
    CELL.get_or_init(|| {
        REGISTRY_PATTERNS
            .iter()
            .chain(WHOLE_ONLY_PATTERNS.iter())
            .map(|p| {
                (
                    Regex::new(p).expect("a fixed pattern compiles"),
                    Regex::new(&format!("^(?:{p})$")).expect("a fixed pattern compiles"),
                )
            })
            .collect()
    })
}

/// The compiled patterns that are searched for in running text.
fn searching() -> &'static [(Regex, Regex)] {
    &compiled()[..REGISTRY_PATTERNS.len()]
}

/// A leading registry word and its connectors, which do not tell IDs apart.
fn prefix() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    CELL.get_or_init(|| {
        Regex::new(r"^(?:PROSPERO|(?:EUDRACT|EU-?CT|CTIS)(?:[:.#-]|NUMBERS?|NR|NO)*)")
            .expect("fixed pattern")
    })
}

/// ANZCTR's `p` after the number, upper-cased as [`normalise`] meets it.
fn anzctr_p() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    CELL.get_or_init(|| Regex::new(r"^(ACTRN\d{14})P$").expect("fixed pattern"))
}

/// True if the whole stripped string matches one registry pattern.
///
/// One white space between a letter and a digit is closed up first (#908):
/// papers print `NCT 05167019` and a model names the ID as printed. No other
/// white space is, so `ChiCTR is good` and `NCT 0516 7019` are refused. A
/// typographic dash reads as `-` ([`DASHES`], #927).
pub fn is_registry_id(candidate: &str) -> bool {
    static CELL: OnceLock<Regex> = OnceLock::new();
    let letter_space_digit =
        CELL.get_or_init(|| Regex::new(r"([A-Za-z])[\s\x1c-\x1f]([0-9])").expect("fixed pattern"));
    let folded = fold_dashes(crate::pyvalue::python_strip(candidate));
    let stripped = letter_space_digit.replace_all(&folded, "${1}${2}");
    compiled()
        .iter()
        .any(|(_, whole)| whole.is_match(&stripped))
}

/// True if `text[start..end]` (bytes, a non-empty match) is cut out of a
/// longer number or path (#860).
///
/// That is: an ASCII digit directly before its first digit or directly after
/// its last (`NCT123456789`), or an ASCII letter directly after its last
/// letter (`osf.io/prepr` of `osf.io/preprints`). A word boundary is not the
/// test, on purpose: a letter against an ID's first letter, or after its last
/// digit, is a lost space or a suffix (`RecruitingNCT04248998`,
/// `ACTRN12620000034932p`), which real papers print far more often than a
/// longer token. The figures are in `docs/DECISIONS.md` (*quality*, #860).
fn cut_from_longer(text: &str, start: usize, end: usize) -> bool {
    let both = |a: Option<char>, b: Option<char>, kind: fn(&char) -> bool| {
        a.as_ref().is_some_and(kind) && b.as_ref().is_some_and(kind)
    };
    let id = &text[start..end];
    let (before, first) = (text[..start].chars().next_back(), id.chars().next());
    let (last, after) = (id.chars().next_back(), text[end..].chars().next());
    both(before, first, char::is_ascii_digit)
        || both(last, after, char::is_ascii_digit)
        || both(last, after, char::is_ascii_alphabetic)
}

/// Every match in text order; where two overlap, the earlier (then longer)
/// wins. A match cut out of a longer number or path is no match
/// ([`cut_from_longer`]). The text's typographic dashes read as `-`
/// ([`DASHES`]), so a match's `id` has `-` where the text may print another
/// dash; one code point stands for one, so the offsets are the text's.
fn scan(text: &str) -> Vec<RegistryMatch> {
    let text = &fold_dashes(text);
    // (byte start, byte end) from every searched pattern.
    let mut hits: Vec<(usize, usize)> = searching()
        .iter()
        .flat_map(|(search, _)| search.find_iter(text).map(|m| (m.start(), m.end())))
        .filter(|&(start, end)| !cut_from_longer(text, start, end))
        .collect();
    hits.sort_by_key(|&(s, e)| (s, std::cmp::Reverse(e)));
    // Byte offset -> code point offset, as find_passage does for its spans.
    let cp = |byte: usize| text[..byte].chars().count();
    let mut out = Vec::new();
    let mut last_end = 0;
    for (start, end) in hits {
        if start < last_end {
            continue;
        }
        last_end = end;
        out.push(RegistryMatch {
            id: text[start..end].to_string(),
            start: cp(start),
            end: cp(end),
        });
    }
    out
}

/// Each distinct ID (after normalising) once, at its first span.
fn distinct(matches: impl IntoIterator<Item = RegistryMatch>) -> Vec<RegistryMatch> {
    let mut seen: HashSet<String> = HashSet::new();
    matches
        .into_iter()
        .filter(|m| seen.insert(normalise(&m.id)))
        .collect()
}

/// Every registry ID in text order, each distinct ID (after normalising) once at its first span.
///
/// Where two patterns match overlapping text, the earlier (then longer) wins.
pub fn find_registry_ids(text: &str) -> Vec<RegistryMatch> {
    distinct(scan(text))
}

/// An EU CT number's fourth group, which counts the resubmissions of one
/// application (#871): `2023-507370-41-00` and `2023-507370-41` are one ID.
fn eu_ct_counter() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    CELL.get_or_init(|| Regex::new(r"^(\d{4}-\d{6}-\d{2})-\d{2}$").expect("fixed pattern"))
}

/// The form two IDs are compared in: [`bare`], and no EU CT number's fourth group (#871).
pub(crate) fn normalise(id: &str) -> String {
    eu_ct_counter().replace(&bare(id), "$1").into_owned()
}

/// Upper case, `-` for a dash, no whitespace (Python's), no leading registry
/// word (PROSPERO, EudraCT or EU CT's, [`prefix`]), no ANZCTR `p`.
fn bare(id: &str) -> String {
    let squashed: String = fold_dashes(id)
        .chars()
        .filter(|c| !crate::pyvalue::is_python_space(*c))
        .collect::<String>()
        .to_uppercase();
    let bare = prefix().replace(&squashed, "");
    anzctr_p().replace(&bare, "$1").into_owned()
}

/// True if `quote` prints the registry ID `id` (#876).
///
/// Only letters and digits are compared, without case, whatever stands between
/// them, because papers print `NCT 05167019`, `NCT# 03393013` and EudraCT
/// numbers with a typographic hyphen. What the comparison of IDs drops is not
/// asked for (a PROSPERO, EudraCT or EU CT word, ANZCTR's `p`, an EU CT
/// number's fourth group, #871): a quote that prints `2023-507370-41` or
/// `2023-507370-41-01` holds `2023-507370-41-00`, the same ID. An ID cut out
/// of a longer number or word is not held, by the rule [`find_registry_ids`]
/// searches by. A string [`is_registry_id`] refuses is held by no quote.
pub fn quote_holds_id(quote: &str, id: &str) -> bool {
    if !is_registry_id(id) {
        return false;
    }
    let chars: Vec<String> = normalise(id)
        .to_lowercase()
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || !c.is_ascii())
        .map(String::from)
        .collect();
    let digit = |c: Option<&String>| c.is_some_and(|c| c.as_bytes()[0].is_ascii_digit());
    let before = if digit(chars.first()) {
        "(?:^|[^0-9])"
    } else {
        ""
    };
    let after = if digit(chars.last()) {
        "(?:$|[^0-9])"
    } else {
        "(?:$|[^a-z])"
    };
    Regex::new(&format!("{before}{}{after}", chars.join("[^a-z0-9]*")))
        .expect("letters and digits compile")
        .is_match(&quote.to_lowercase())
}

/// [`find_registry_ids`], minus matches overlapping a `skip` span (code
/// points) and IDs equal to a `named` one after normalising. The skip filter
/// runs before the once-each rule, so an ID first seen in a skip span still
/// counts where it appears again in the body.
///
/// `named` are IDs [`is_registry_id`] accepts: a refused one (`nct01234567`)
/// is compared all the same, and would take the text's ID off the list (#876).
pub fn registry_ids_found(
    text: &str,
    named: &[String],
    skip: &[(usize, usize)],
) -> Vec<RegistryMatch> {
    let named: HashSet<String> = named.iter().map(|n| normalise(n)).collect();
    distinct(scan(text).into_iter().filter(|m| {
        !named.contains(&normalise(&m.id)) && !skip.iter().any(|&(s, e)| m.start < e && s < m.end)
    }))
}
