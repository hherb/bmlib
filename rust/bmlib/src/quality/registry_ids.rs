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
/// take the bare CRD number; it alone is case-insensitive (scoped inline flag,
/// so Python shares the string). The last three (INPLASY, OSF, EU CTR) are new.
pub const REGISTRY_PATTERNS: [&str; 18] = [
    r"NCT\d{8}",
    r"ISRCTN\d{8,}",
    r"EudraCT(?:[\s:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}",
    r"ACTRN\d{14}",
    r"ChiCTR[\w-]+",
    r"CTRI/\d{4}/\d+/\d+",
    r"DRKS\d{8}",
    r"JPRN-[A-Z]+\d+",
    r"KCT\d{7}",
    r"PACTR\d{15}",
    r"SLCTR/\d{4}/\d+",
    r"TCTR\d{11}",
    r"UMIN\d{9}",
    r"NTR\d{4,}",
    r"(?i:(?:PROSPERO\s*)?CRD\d{11})",
    r"INPLASY\d{9,10}",
    r"osf\.io/[a-z0-9]{5}",
    r"\d{4}-\d{6}-\d{2}-\d{2}",
];

/// Forms that are an ID only when a whole string is judged (a model-named ID,
/// whose quote backs it), never found in running text: EudraCT without its word.
pub const WHOLE_ONLY_PATTERNS: [&str; 1] = [r"\d{4}-\d{6}-\d{2}"];

/// One registry ID: its text and its span (code points, end exclusive).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RegistryMatch {
    /// The ID as written in the text.
    pub id: String,
    /// First code point of the match.
    pub start: usize,
    /// One past the last code point of the match.
    pub end: usize,
}

/// The patterns, compiled once: (searching form, whole-string form). The
/// whole-only patterns come last and are searched for nowhere, so
/// [`searching`] takes the first [`REGISTRY_PATTERNS`] entries.
///
/// In running text an ID is no part of a longer word or number (#860). The
/// boundary is ASCII on purpose: Python's and Rust's Unicode `\w` differ, and
/// an ID beside CJK text or a superscript note marker is still an ID.
fn compiled() -> &'static [(Regex, Regex)] {
    static CELL: OnceLock<Vec<(Regex, Regex)>> = OnceLock::new();
    CELL.get_or_init(|| {
        REGISTRY_PATTERNS
            .iter()
            .chain(WHOLE_ONLY_PATTERNS.iter())
            .map(|p| {
                (
                    Regex::new(&format!(r"(?-u:\b)(?:{p})(?-u:\b)"))
                        .expect("a fixed pattern compiles"),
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
        Regex::new(r"^(?:PROSPERO|EUDRACT(?:[:.#-]|NUMBERS?|NR|NO)*)").expect("fixed pattern")
    })
}

/// True if the whole stripped string matches one registry pattern.
pub fn is_registry_id(candidate: &str) -> bool {
    let stripped = crate::pyvalue::python_strip(candidate);
    compiled().iter().any(|(_, whole)| whole.is_match(stripped))
}

/// Every match in text order; where two overlap, the earlier (then longer) wins.
fn scan(text: &str) -> Vec<RegistryMatch> {
    // (byte start, byte end) from every searched pattern.
    let mut hits: Vec<(usize, usize)> = searching()
        .iter()
        .flat_map(|(search, _)| search.find_iter(text).map(|m| (m.start(), m.end())))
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

/// Upper case, whitespace removed, a leading PROSPERO or EudraCT word dropped.
fn normalise(id: &str) -> String {
    let squashed: String = id
        .chars()
        .filter(|c| !c.is_whitespace())
        .collect::<String>()
        .to_uppercase();
    prefix().replace(&squashed, "").into_owned()
}

/// [`find_registry_ids`], minus matches overlapping a `skip` span (code
/// points) and IDs equal to a `named` one after normalising. The skip filter
/// runs before the once-each rule, so an ID first seen in a skip span still
/// counts where it appears again in the body.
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
