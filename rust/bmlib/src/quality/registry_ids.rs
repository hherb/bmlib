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
/// take the bare CRD number; it alone is case-insensitive (inline flag, so
/// Python shares the string). The last three (INPLASY, OSF, EU CTR) are new.
pub const REGISTRY_PATTERNS: [&str; 18] = [
    r"NCT\d{8}",
    r"ISRCTN\d{8,}",
    r"EudraCT\s*\d{4}-\d{6}-\d{2}",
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
    r"(?i)(?:PROSPERO\s*)?CRD\d{11}",
    r"INPLASY\d{9,10}",
    r"osf\.io/[a-z0-9]{5}",
    r"\d{4}-\d{6}-\d{2}-\d{2}",
];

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

/// The patterns, compiled once: (searching form, whole-string form).
fn compiled() -> &'static [(Regex, Regex)] {
    static CELL: OnceLock<Vec<(Regex, Regex)>> = OnceLock::new();
    CELL.get_or_init(|| {
        REGISTRY_PATTERNS
            .iter()
            .map(|p| {
                (
                    Regex::new(p).expect("a fixed pattern compiles"),
                    Regex::new(&format!("^(?:{p})$")).expect("a fixed pattern compiles"),
                )
            })
            .collect()
    })
}

/// True if the whole stripped string matches one registry pattern.
pub fn is_registry_id(candidate: &str) -> bool {
    let stripped = candidate.trim();
    compiled().iter().any(|(_, whole)| whole.is_match(stripped))
}

/// Every registry ID in text order, each distinct ID (after normalising) once at its first span.
///
/// Where two patterns match overlapping text, the earlier (then longer) wins.
pub fn find_registry_ids(text: &str) -> Vec<RegistryMatch> {
    // (byte start, byte end, id) from every pattern.
    let mut hits: Vec<(usize, usize, &str)> = compiled()
        .iter()
        .flat_map(|(search, _)| {
            search
                .find_iter(text)
                .map(|m| (m.start(), m.end(), m.as_str()))
        })
        .collect();
    hits.sort_by_key(|&(s, e, _)| (s, std::cmp::Reverse(e)));
    // Byte offset -> code point offset, as find_passage does for its spans.
    let cp = |byte: usize| text[..byte].chars().count();
    let mut out = Vec::new();
    let mut seen: HashSet<String> = HashSet::new();
    let mut last_end = 0;
    for (start, end, id) in hits {
        if start < last_end || !seen.insert(normalise(id)) {
            continue;
        }
        last_end = end;
        out.push(RegistryMatch {
            id: id.to_string(),
            start: cp(start),
            end: cp(end),
        });
    }
    out
}

/// Upper case with all whitespace removed, for comparing IDs.
fn normalise(id: &str) -> String {
    id.chars()
        .filter(|c| !c.is_whitespace())
        .collect::<String>()
        .to_uppercase()
}

/// [`find_registry_ids`], minus matches overlapping a `skip` span (code
/// points) and IDs equal to a `named` one after normalising.
pub fn registry_ids_found(
    text: &str,
    named: &[String],
    skip: &[(usize, usize)],
) -> Vec<RegistryMatch> {
    let named: HashSet<String> = named.iter().map(|n| normalise(n)).collect();
    find_registry_ids(text)
        .into_iter()
        .filter(|m| {
            !named.contains(&normalise(&m.id))
                && !skip.iter().any(|&(s, e)| m.start < e && s < m.end)
        })
        .collect()
}
