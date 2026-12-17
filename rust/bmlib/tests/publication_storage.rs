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

//! Publication storage — the store path, over a real database.
//!
//! `storage_rules` diffs the pure rules against Python. This file exercises
//! what only a database can show: that the merge preserves what it promises,
//! that per-source scoping really leaves other sources alone, and that a split
//! identity consolidates rather than stranding two rows.

use bmlib::db::{open_memory, Db};
use bmlib::publications::models::{AuthorAffiliation, FullTextSource, Grant, Publication};
use bmlib::publications::schema::ensure_schema;
use bmlib::publications::storage::{
    get_author_affiliations, get_grants, get_publication_by_doi, get_publication_by_pmid,
    store_publication, store_publication_with_record_id, ReplaceError, StoreOutcome,
};

mod common;

/// The messages `storage` logged at WARNING on this thread since `start()`.
fn warnings() -> Vec<String> {
    common::log_capture::take("bmlib::publications::storage")
        .into_iter()
        .filter(|record| record.level == log::Level::Warn)
        .map(|record| record.message)
        .collect()
}

fn db() -> Box<dyn Db> {
    let mut conn = open_memory().expect("in-memory sqlite");
    ensure_schema(&mut conn).expect("schema");
    Box::new(conn)
}

fn pub_with(title: &str, source: &str) -> Publication {
    Publication::new(title, source)
}

fn count(db: &mut dyn Db, sql: &str) -> i64 {
    use bmlib::db::fetch_scalar;
    use bmlib::db::Value;
    match fetch_scalar(db, sql, &[]).expect("scalar") {
        Some(Value::Int(i)) => i,
        other => panic!("expected an integer count, got {other:?}"),
    }
}

// ---------------------------------------------------------------------------
// Dedup
// ---------------------------------------------------------------------------

/// Two records for the same paper are one row, whatever the title says — the
/// identifier is what makes them the same work.
#[test]
fn the_same_doi_is_added_once_and_merged_after() {
    let mut db = db();

    let mut a = pub_with("First title", "pubmed");
    a.doi = Some("10.1000/XYZ".to_string());
    assert_eq!(
        store_publication(&mut *db, &mut a, &[], &[], &[]).expect("store"),
        StoreOutcome::Added
    );

    let mut b = pub_with("Second title", "openalex");
    b.doi = Some("10.1000/xyz".to_string());
    assert_eq!(
        store_publication(&mut *db, &mut b, &[], &[], &[]).expect("store"),
        StoreOutcome::Merged
    );

    assert_eq!(count(&mut *db, "SELECT COUNT(*) FROM publications"), 1);
}

/// Case and prefix differ between sources, and the canonical form is what
/// makes them agree. This is the cross-source case the normaliser exists for.
#[test]
fn case_and_prefix_variants_dedup_to_one_row() {
    let mut db = db();

    let mut a = pub_with("T", "pubmed");
    a.doi = Some("10.1000/XYZ".to_string());
    store_publication(&mut *db, &mut a, &[], &[], &[]).expect("first");

    for variant in [
        "https://doi.org/10.1000/XYZ",
        "doi:10.1000/xyz",
        "  10.1000/xYz  ",
    ] {
        let mut b = pub_with("T", "other");
        b.doi = Some(variant.to_string());
        assert_eq!(
            store_publication(&mut *db, &mut b, &[], &[], &[]).expect("store"),
            StoreOutcome::Merged,
            "{variant:?} must dedup"
        );
    }
    assert_eq!(count(&mut *db, "SELECT COUNT(*) FROM publications"), 1);
}

/// A PMID identifies the same way, and the two lookups are independent so a
/// record carrying only one of them still dedups.
#[test]
fn a_pmid_dedups_without_a_doi() {
    let mut db = db();
    let mut a = pub_with("T", "pubmed");
    a.pmid = Some("12345".to_string());
    store_publication(&mut *db, &mut a, &[], &[], &[]).expect("first");

    let mut b = pub_with("T", "other");
    b.pmid = Some("  12345  ".to_string());
    assert_eq!(
        store_publication(&mut *db, &mut b, &[], &[], &[]).expect("store"),
        StoreOutcome::Merged
    );
    assert_eq!(count(&mut *db, "SELECT COUNT(*) FROM publications"), 1);
}

/// `store_publication` mutates the publication in place to hold the canonical
/// identifiers, so a caller can use the same object afterwards.
#[test]
fn the_publication_is_canonicalised_in_place() {
    let mut db = db();
    let mut a = pub_with("T", "s");
    a.doi = Some("HTTPS://DOI.ORG/10.1000/XYZ".to_string());
    a.pmid = Some("  99  ".to_string());
    store_publication(&mut *db, &mut a, &[], &[], &[]).expect("store");

    assert_eq!(a.doi.as_deref(), Some("10.1000/xyz"));
    assert_eq!(a.pmid.as_deref(), Some("99"));
}

// ---------------------------------------------------------------------------
// Merge preserves
// ---------------------------------------------------------------------------

/// "Fill, never overwrite" is the rule the docstring leads with, and the title
/// is the field it is easiest to check. A merge that overwrote would make a
/// record's title depend on which source synced last.
#[test]
fn a_merge_never_overwrites_a_populated_field() {
    let mut db = db();
    let mut a = pub_with("Original", "s");
    a.doi = Some("10.1/x".to_string());
    a.abstract_text = Some("Original abstract".to_string());
    store_publication(&mut *db, &mut a, &[], &[], &[]).expect("first");

    let mut b = pub_with("Replacement", "other");
    b.doi = Some("10.1/x".to_string());
    b.abstract_text = Some("New abstract".to_string());
    store_publication(&mut *db, &mut b, &[], &[], &[]).expect("merge");

    let found = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found");
    assert_eq!(found.title, "Original", "the title must not be overwritten");
    assert_eq!(
        found.abstract_text.as_deref(),
        Some("Original abstract"),
        "the abstract must not be overwritten"
    );
}

/// A `NULL` field *is* filled from the incoming record — that is the other half
/// of the same rule, and without it a record first seen as a bare identifier
/// would stay bare for ever.
#[test]
fn a_merge_fills_a_field_that_was_empty() {
    let mut db = db();
    let mut a = pub_with("T", "s");
    a.doi = Some("10.1/x".to_string());
    store_publication(&mut *db, &mut a, &[], &[], &[]).expect("first");
    assert!(a.abstract_text.is_none());

    let mut b = pub_with("T", "other");
    b.doi = Some("10.1/x".to_string());
    b.abstract_text = Some("Supplied later".to_string());
    b.journal = Some("J".to_string());
    store_publication(&mut *db, &mut b, &[], &[], &[]).expect("merge");

    let found = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found");
    assert_eq!(found.abstract_text.as_deref(), Some("Supplied later"));
    assert_eq!(found.journal.as_deref(), Some("J"));
}

/// The three **list** columns are not covered by `COALESCE` — they are decided
/// by `merge_json_list` and written explicitly — so "fill, never overwrite"
/// needs its own end-to-end case. A port that overwrote them would pass every
/// scalar check above and still erase authors that an earlier source supplied.
#[test]
fn a_merge_fills_list_columns_and_keeps_them_once_populated() {
    let mut db = db();
    let mut bare = pub_with("T", "s");
    bare.doi = Some("10.1/x".to_string());
    store_publication(&mut *db, &mut bare, &[], &[], &[]).expect("first");

    // A later source supplies the authors, types and keywords.
    let mut rich = pub_with("T", "other");
    rich.doi = Some("10.1/x".to_string());
    rich.authors = vec!["Smith, J".to_string()];
    rich.publication_types = vec!["RCT".to_string()];
    rich.keywords = vec!["metformin".to_string()];
    store_publication(&mut *db, &mut rich, &[], &[], &[]).expect("fill");

    let found = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found");
    assert_eq!(found.authors, vec!["Smith, J".to_string()], "filled");
    assert_eq!(found.publication_types, vec!["RCT".to_string()], "filled");
    assert_eq!(found.keywords, vec!["metformin".to_string()], "filled");

    // A third source carrying *different* values must not overwrite them.
    let mut rival = pub_with("T", "third");
    rival.doi = Some("10.1/x".to_string());
    rival.authors = vec!["Jones, A".to_string()];
    rival.keywords = vec!["aspirin".to_string()];
    store_publication(&mut *db, &mut rival, &[], &[], &[]).expect("rival");

    let found = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found");
    assert_eq!(
        found.authors,
        vec!["Smith, J".to_string()],
        "a populated author list must not be overwritten"
    );
    assert_eq!(
        found.keywords,
        vec!["metformin".to_string()],
        "a populated keyword list must not be overwritten"
    );
}

/// The source list unions across merges, so provenance is additive and a paper
/// fetched from three sources names all three.
#[test]
fn sources_union_across_merges() {
    let mut db = db();
    for source in ["pubmed", "openalex", "biorxiv"] {
        let mut p = pub_with("T", source);
        p.doi = Some("10.1/x".to_string());
        store_publication(&mut *db, &mut p, &[], &[], &[]).expect("store");
    }
    let found = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found");
    assert_eq!(found.sources, vec!["pubmed", "openalex", "biorxiv"]);
    assert_eq!(
        found.first_seen_source, "pubmed",
        "the first source to see it stays the first"
    );
}

/// Open access is a **one-way latch**: once any source reports it, it stays.
/// A later source that cannot tell must not turn it off.
#[test]
fn open_access_latches_on_and_never_off() {
    let mut db = db();
    let mut a = pub_with("T", "s");
    a.doi = Some("10.1/x".to_string());
    store_publication(&mut *db, &mut a, &[], &[], &[]).expect("first");

    let mut open = pub_with("T", "other");
    open.doi = Some("10.1/x".to_string());
    open.is_open_access = true;
    store_publication(&mut *db, &mut open, &[], &[], &[]).expect("open");

    let mut closed = pub_with("T", "third");
    closed.doi = Some("10.1/x".to_string());
    closed.is_open_access = false;
    store_publication(&mut *db, &mut closed, &[], &[], &[]).expect("closed");

    let found = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found");
    assert!(found.is_open_access, "the latch must not be released");
}

// ---------------------------------------------------------------------------
// Split identity
// ---------------------------------------------------------------------------

/// When a DOI and a PMID point at two different rows, the incoming record
/// consolidates them rather than failing on the `UNIQUE` constraint and leaving
/// the duplicates stranded for ever.
#[test]
fn a_split_identity_consolidates_into_one_row() {
    let mut db = db();

    let mut by_doi = pub_with("DOI row", "pubmed");
    by_doi.doi = Some("10.1/x".to_string());
    by_doi.abstract_text = Some("from doi".to_string());
    store_publication(&mut *db, &mut by_doi, &[], &[], &[]).expect("doi row");

    let mut by_pmid = pub_with("PMID row", "openalex");
    by_pmid.pmid = Some("777".to_string());
    by_pmid.journal = Some("J".to_string());
    store_publication(&mut *db, &mut by_pmid, &[], &[], &[]).expect("pmid row");
    assert_eq!(count(&mut *db, "SELECT COUNT(*) FROM publications"), 2);

    // Now a record carrying both, which is what reveals the split.
    let mut both = pub_with("Both", "third");
    both.doi = Some("10.1/x".to_string());
    both.pmid = Some("777".to_string());
    common::log_capture::start();
    assert_eq!(
        store_publication(&mut *db, &mut both, &[], &[], &[]).expect("consolidate"),
        StoreOutcome::Merged
    );
    assert_eq!(warnings(), Vec::<String>::new());

    assert_eq!(
        count(&mut *db, "SELECT COUNT(*) FROM publications"),
        1,
        "the two rows must become one"
    );
    let found = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found");
    assert_eq!(found.title, "DOI row", "the DOI row is kept");
    assert_eq!(
        found.journal.as_deref(),
        Some("J"),
        "the drop row's data is folded in"
    );
    assert_eq!(found.abstract_text.as_deref(), Some("from doi"));
    assert_eq!(found.pmid.as_deref(), Some("777"));
}

// ---------------------------------------------------------------------------
// Child rows
// ---------------------------------------------------------------------------

/// Supplying grants **replaces** the stored rows for each source those rows
/// name, so a corrected grant supersedes the stale one instead of accumulating
/// beside it.
#[test]
fn grants_replace_within_their_own_source() {
    let mut db = db();
    let mut p = pub_with("T", "s");
    p.doi = Some("10.1/x".to_string());

    let first = Grant {
        source: "pubmed".to_string(),
        agency: Some("NIH".to_string()),
        grant_id: Some("R01".to_string()),
        ..Grant::default()
    };
    store_publication(&mut *db, &mut p, &[], &[first], &[]).expect("first");

    let pub_id = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found")
        .id
        .expect("id");
    assert_eq!(get_grants(&mut *db, pub_id).expect("grants").len(), 1);

    // A corrected award replaces the first rather than adding beside it.
    let corrected = Grant {
        source: "pubmed".to_string(),
        agency: Some("NIH".to_string()),
        grant_id: Some("R02".to_string()),
        ..Grant::default()
    };
    store_publication(&mut *db, &mut p, &[], &[corrected], &[]).expect("corrected");

    let grants = get_grants(&mut *db, pub_id).expect("grants");
    assert_eq!(grants.len(), 1, "the stale row must be replaced");
    assert_eq!(grants[0].grant_id.as_deref(), Some("R02"));
}

/// Two sources' funding data coexist. This is the defect the per-source scoping
/// exists for: scoping by publication alone made the stored set depend on
/// whichever source synced last.
#[test]
fn one_sources_grants_do_not_replace_anothers() {
    let mut db = db();
    let mut p = pub_with("T", "s");
    p.doi = Some("10.1/x".to_string());
    store_publication(
        &mut *db,
        &mut p,
        &[],
        &[Grant {
            source: "pubmed".to_string(),
            agency: Some("NIH".to_string()),
            ..Grant::default()
        }],
        &[],
    )
    .expect("pubmed grants");

    let pub_id = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found")
        .id
        .expect("id");

    // A *second* source's grants, stored for the same publication.
    let mut p2 = pub_with("T", "openalex");
    p2.doi = Some("10.1/x".to_string());
    store_publication(
        &mut *db,
        &mut p2,
        &[],
        &[Grant {
            source: "openalex".to_string(),
            agency: Some("Wellcome".to_string()),
            ..Grant::default()
        }],
        &[],
    )
    .expect("openalex grants");

    let grants = get_grants(&mut *db, pub_id).expect("grants");
    assert_eq!(grants.len(), 2, "both sources' grants must survive");
    let agencies: Vec<&str> = grants.iter().filter_map(|g| g.agency.as_deref()).collect();
    assert!(agencies.contains(&"NIH"));
    assert!(agencies.contains(&"Wellcome"));
}

/// Supplying **no** grants leaves the stored ones untouched — an absent
/// `<GrantList>` means the record did not carry the data, not that the funding
/// was withdrawn.
#[test]
fn an_absent_grant_supply_leaves_stored_grants_alone() {
    let mut db = db();
    let mut p = pub_with("T", "s");
    p.doi = Some("10.1/x".to_string());
    store_publication(
        &mut *db,
        &mut p,
        &[],
        &[Grant {
            source: "pubmed".to_string(),
            agency: Some("NIH".to_string()),
            ..Grant::default()
        }],
        &[],
    )
    .expect("with grants");

    let pub_id = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found")
        .id
        .expect("id");

    // Re-store with no grants at all.
    let mut again = pub_with("T", "s");
    again.doi = Some("10.1/x".to_string());
    store_publication(&mut *db, &mut again, &[], &[], &[]).expect("without grants");

    assert_eq!(
        get_grants(&mut *db, pub_id).expect("grants").len(),
        1,
        "no grants supplied means no change"
    );
}

/// An unnamed grant is refused **before** anything is written, and the whole
/// store rolls back — a partial write would leave a publication with no grants
/// and no error to explain it.
#[test]
fn an_unnamed_grant_is_refused_and_rolls_the_store_back() {
    let mut db = db();
    let mut p = pub_with("T", "s");
    p.doi = Some("10.1/x".to_string());

    let err = store_publication(
        &mut *db,
        &mut p,
        &[],
        &[Grant {
            source: String::new(),
            agency: Some("NIH".to_string()),
            ..Grant::default()
        }],
        &[],
    )
    .expect_err("refused");
    assert!(err.to_string().contains("must name the source"), "{err}");

    assert_eq!(
        count(&mut *db, "SELECT COUNT(*) FROM publications"),
        0,
        "the transaction must have rolled back"
    );
}

/// Affiliations are ordered by author position, which is what makes the first
/// and senior authors findable at the ends.
#[test]
fn affiliations_come_back_in_author_order() {
    let mut db = db();
    let mut p = pub_with("T", "s");
    p.doi = Some("10.1/x".to_string());

    let rows: Vec<AuthorAffiliation> = [("Third, C", 2), ("First, A", 0), ("Second, B", 1)]
        .iter()
        .map(|(author, position)| AuthorAffiliation {
            source: "pubmed".to_string(),
            author: (*author).to_string(),
            affiliation: "Uni".to_string(),
            position: *position,
            ..AuthorAffiliation::default()
        })
        .collect();

    store_publication(&mut *db, &mut p, &[], &[], &rows).expect("store");
    let pub_id = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found")
        .id
        .expect("id");

    let stored = get_author_affiliations(&mut *db, pub_id).expect("affiliations");
    let authors: Vec<&str> = stored.iter().map(|a| a.author.as_str()).collect();
    assert_eq!(authors, vec!["First, A", "Second, B", "Third, C"]);
}

// ---------------------------------------------------------------------------
// Full-text sources
// ---------------------------------------------------------------------------

/// Full-text locations **accumulate** across sources, and a repeat of the same
/// `(publication_id, url)` pair is a no-op rather than an error — which is what
/// makes re-storing idempotent.
#[test]
fn fulltext_sources_accumulate_and_dedupe_on_url() {
    let mut db = db();
    let mut p = pub_with("T", "s");
    p.doi = Some("10.1/x".to_string());

    let sources = vec![
        FullTextSource::new(0, "europepmc", "http://a", "xml"),
        FullTextSource::new(0, "unpaywall", "http://b", "pdf"),
    ];
    store_publication(&mut *db, &mut p, &sources, &[], &[]).expect("store");

    let pub_id = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found")
        .id
        .expect("id");
    assert_eq!(
        count(
            &mut *db,
            &format!("SELECT COUNT(*) FROM fulltext_sources WHERE publication_id = {pub_id}")
        ),
        2
    );

    // Re-store the same two, plus one new: the duplicates are no-ops.
    let mut again = pub_with("T", "s");
    again.doi = Some("10.1/x".to_string());
    let more = vec![
        FullTextSource::new(0, "europepmc", "http://a", "xml"),
        FullTextSource::new(0, "doi", "http://c", "html"),
    ];
    store_publication(&mut *db, &mut again, &more, &[], &[]).expect("re-store");

    assert_eq!(
        count(
            &mut *db,
            &format!("SELECT COUNT(*) FROM fulltext_sources WHERE publication_id = {pub_id}")
        ),
        3,
        "the duplicate URL is not inserted twice"
    );
}

/// `/pubs` stores bioRxiv's v1 PDF with no version; `/details` later sends the
/// same URL as version "1" (#341), and the row takes it. Another source's row,
/// or one already labelled, is left as it stands, and none of it is an insert.
#[test]
fn a_version_labels_the_same_sources_unversioned_row_only() {
    use bmlib::db::fetch_all;
    use bmlib::publications::storage::add_fulltext_source;

    let mut db = db();
    let mut p = pub_with("T", "s");
    p.doi = Some("10.1/x".to_string());
    store_publication(&mut *db, &mut p, &[], &[], &[]).expect("store");
    let id = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("lookup")
        .expect("found")
        .id
        .expect("id");
    let add = |db: &mut dyn Db, source: &str, url: &str, version: Option<&str>| {
        add_fulltext_source(db, id, source, url, "pdf", version).expect("add")
    };
    assert!(add(&mut *db, "medrxiv", "http://x/v1.pdf", None));
    assert!(add(&mut *db, "openalex", "http://x/oa", None));
    assert!(add(&mut *db, "medrxiv", "http://x/v2.pdf", Some("2")));

    for (url, version) in [
        ("v1.pdf", Some("1")),
        ("oa", Some("1")),
        ("v2.pdf", Some("3")),
        ("v1.pdf", None),
    ] {
        assert!(!add(
            &mut *db,
            "medrxiv",
            &format!("http://x/{url}"),
            version
        ));
    }

    let rows: Vec<(String, String, Option<String>)> = fetch_all(
        &mut *db,
        "SELECT source, url, version FROM fulltext_sources ORDER BY url",
        &[],
    )
    .expect("rows")
    .iter()
    .map(|row| {
        (
            row.get_str("source").expect("source").to_string(),
            row.get_str("url").expect("url").to_string(),
            row.get("version")
                .expect("version")
                .as_str()
                .map(str::to_string),
        )
    })
    .collect();
    assert_eq!(
        rows,
        [
            ("openalex", "http://x/oa", None),
            ("medrxiv", "http://x/v1.pdf", Some("1")),
            ("medrxiv", "http://x/v2.pdf", Some("2")),
        ]
        .map(|(s, u, v)| (s.to_string(), u.to_string(), v.map(str::to_string)))
    );
}

// ---------------------------------------------------------------------------
// Lookup
// ---------------------------------------------------------------------------

/// The lookups normalise their argument, so a caller querying with any case or
/// prefix variant finds the canonical stored row.
#[test]
fn lookups_normalise_their_argument() {
    let mut db = db();
    let mut p = pub_with("T", "s");
    p.doi = Some("10.1000/XYZ".to_string());
    p.pmid = Some("42".to_string());
    store_publication(&mut *db, &mut p, &[], &[], &[]).expect("store");

    for variant in [
        "10.1000/xyz",
        "https://doi.org/10.1000/XYZ",
        "doi:10.1000/xyz",
    ] {
        assert!(
            get_publication_by_doi(&mut *db, variant)
                .expect("lookup")
                .is_some(),
            "{variant:?} must find the row"
        );
    }
    assert!(get_publication_by_pmid(&mut *db, "  42  ")
        .expect("lookup")
        .is_some());
    assert!(get_publication_by_doi(&mut *db, "10.9999/nope")
        .expect("lookup")
        .is_none());
}

// ---------------------------------------------------------------------------
// A record with neither DOI nor PMID (#794)
// ---------------------------------------------------------------------------

fn keyed(
    db: &mut dyn Db,
    doi: Option<&str>,
    pmid: Option<&str>,
    title: &str,
    record_id: Option<(&str, &str)>,
) -> StoreOutcome {
    let mut p = pub_with(title, "openalex");
    p.doi = doi.map(str::to_string);
    p.pmid = pmid.map(str::to_string);
    store_publication_with_record_id(db, &mut p, &[], &[], &[], record_id).expect("store")
}

fn rows(db: &mut dyn Db) -> (i64, i64) {
    (
        count(db, "SELECT COUNT(*) FROM publications"),
        count(db, "SELECT COUNT(*) FROM publication_record_ids"),
    )
}

#[test]
fn a_keyless_record_is_stored_once_by_its_record_id() {
    let mut db = db();
    let id = Some(("europepmc", "PPR:PPR123"));
    assert_eq!(keyed(&mut *db, None, None, "P", id), StoreOutcome::Added);
    assert_eq!(keyed(&mut *db, None, None, "P", id), StoreOutcome::Merged);
    assert_eq!(keyed(&mut *db, None, None, "P", id), StoreOutcome::Merged);
    assert_eq!(rows(&mut *db), (1, 1));
}

#[test]
fn one_id_in_two_sources_names_two_records() {
    let mut db = db();
    keyed(&mut *db, None, None, "P", Some(("openalex", "W1")));
    keyed(&mut *db, None, None, "P", Some(("europepmc", "W1")));
    assert_eq!(rows(&mut *db), (2, 2));
}

#[test]
fn a_keyless_row_joins_the_doi_row_once_the_record_gains_a_doi() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), None, "By DOI", None);
    keyed(&mut *db, None, None, "Keyless", Some(("openalex", "W1")));
    assert_eq!(rows(&mut *db).0, 2);

    keyed(
        &mut *db,
        Some("10.1/x"),
        None,
        "P",
        Some(("openalex", "W1")),
    );

    assert_eq!(rows(&mut *db), (1, 1));
    let kept = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("read")
        .expect("row");
    assert_eq!(kept.title, "By DOI");
}

#[test]
fn three_rows_one_work_become_one() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), None, "By DOI", None);
    keyed(&mut *db, None, Some("9"), "By PMID", None);
    keyed(&mut *db, None, None, "Keyless", Some(("openalex", "W1")));
    assert_eq!(rows(&mut *db).0, 3);

    keyed(
        &mut *db,
        Some("10.1/x"),
        Some("9"),
        "P",
        Some(("openalex", "W1")),
    );

    assert_eq!(rows(&mut *db), (1, 1));
    let kept = get_publication_by_doi(&mut *db, "10.1/x")
        .expect("read")
        .expect("row");
    assert_eq!(
        (kept.title.as_str(), kept.pmid.as_deref()),
        ("By DOI", Some("9"))
    );
}

/// The DOI and the record ID find the same row: it must not be consolidated
/// into itself, which would delete it.
#[test]
fn a_re_fetch_of_a_keyed_record_keeps_its_row_and_children() {
    let mut db = db();
    let mut p = pub_with("P", "openalex");
    p.doi = Some("10.1/x".to_string());
    let fts = [FullTextSource::new(0, "oa", "http://x/1", "pdf")];
    store_publication_with_record_id(&mut *db, &mut p, &fts, &[], &[], Some(("openalex", "W1")))
        .expect("store");

    let outcome = keyed(
        &mut *db,
        Some("10.1/x"),
        None,
        "P",
        Some(("openalex", "W1")),
    );

    assert_eq!(outcome, StoreOutcome::Merged);
    assert_eq!(rows(&mut *db), (1, 1));
    assert_eq!(count(&mut *db, "SELECT COUNT(*) FROM fulltext_sources"), 1);
}

#[test]
fn a_row_keeps_every_id_it_was_given() {
    let mut db = db();
    keyed(
        &mut *db,
        Some("10.1/x"),
        None,
        "P",
        Some(("openalex", "W1")),
    );
    keyed(
        &mut *db,
        Some("10.1/x"),
        None,
        "P",
        Some(("europepmc", "PPR:PPR1")),
    );

    keyed(&mut *db, None, None, "Again", Some(("openalex", "W1")));
    keyed(
        &mut *db,
        None,
        None,
        "Again",
        Some(("europepmc", "PPR:PPR1")),
    );

    assert_eq!(rows(&mut *db), (1, 2));
}

#[test]
fn an_empty_record_id_is_refused_before_anything_is_written() {
    let mut db = db();
    for record_id in [("", "W1"), ("openalex", "")] {
        let mut p = pub_with("P", "openalex");
        let err =
            store_publication_with_record_id(&mut *db, &mut p, &[], &[], &[], Some(record_id))
                .expect_err("refused");
        assert!(matches!(err, ReplaceError::EmptyRecordId));
    }
    assert_eq!(rows(&mut *db), (0, 0));
}

fn papers(db: &mut dyn Db) -> Vec<(String, Option<String>, Option<String>)> {
    let text = |row: &bmlib::db::Row, key: &str| {
        row.get(key).expect("column").as_str().map(str::to_string)
    };
    bmlib::db::fetch_all(
        db,
        "SELECT title, doi, pmid FROM publications ORDER BY id",
        &[],
    )
    .expect("rows")
    .iter()
    .map(|row| {
        (
            text(row, "title").expect("title"),
            text(row, "doi"),
            text(row, "pmid"),
        )
    })
    .collect()
}

fn owner(db: &mut dyn Db, record_id: &str) -> i64 {
    count(
        db,
        &format!(
            "SELECT publication_id FROM publication_record_ids WHERE record_id = '{record_id}'"
        ),
    )
}

fn paper(
    title: &str,
    doi: Option<&str>,
    pmid: Option<&str>,
) -> (String, Option<String>, Option<String>) {
    (
        title.to_string(),
        doi.map(str::to_string),
        pmid.map(str::to_string),
    )
}

#[test]
fn the_pmid_row_is_kept_before_the_record_id_row() {
    let mut db = db();
    keyed(&mut *db, None, Some("9"), "By PMID", None);
    keyed(&mut *db, None, None, "Keyless", Some(("openalex", "W1")));

    keyed(&mut *db, None, Some("9"), "P", Some(("openalex", "W1")));

    assert_eq!(papers(&mut *db), [paper("By PMID", None, Some("9"))]);
}

/// The source moves its ID to a work whose DOI already has its own row
/// (OpenAlex merging a preprint into its journal version): the row the ID
/// first named keeps its DOI, and the ID follows the record's DOI.
#[test]
fn an_id_now_naming_another_doi_never_merges_two_papers() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), None, "Preprint", None);
    keyed(
        &mut *db,
        Some("10.1/x"),
        None,
        "P",
        Some(("openalex", "W1")),
    );
    keyed(&mut *db, Some("10.1/y"), None, "Journal", None);

    let outcome = keyed(
        &mut *db,
        Some("10.1/y"),
        None,
        "P",
        Some(("openalex", "W1")),
    );

    assert_eq!(outcome, StoreOutcome::Merged);
    assert_eq!(
        papers(&mut *db),
        [
            paper("Preprint", Some("10.1/x"), None),
            paper("Journal", Some("10.1/y"), None)
        ]
    );
    assert_eq!(owner(&mut *db, "W1"), 2);
}

#[test]
fn an_id_now_naming_a_new_doi_adds_the_paper() {
    let mut db = db();
    keyed(
        &mut *db,
        Some("10.1/x"),
        None,
        "Preprint",
        Some(("openalex", "W1")),
    );

    let outcome = keyed(
        &mut *db,
        Some("10.1/y"),
        None,
        "Journal",
        Some(("openalex", "W1")),
    );

    assert_eq!(outcome, StoreOutcome::Added);
    assert_eq!(
        papers(&mut *db),
        [
            paper("Preprint", Some("10.1/x"), None),
            paper("Journal", Some("10.1/y"), None)
        ]
    );
    assert_eq!(owner(&mut *db, "W1"), 2);
}

#[test]
fn an_id_now_naming_another_pmid_never_merges_two_papers() {
    let mut db = db();
    keyed(&mut *db, None, Some("1"), "First", Some(("openalex", "W1")));
    keyed(&mut *db, None, Some("2"), "Second", None);

    keyed(&mut *db, None, Some("2"), "P", Some(("openalex", "W1")));

    assert_eq!(
        papers(&mut *db),
        [
            paper("First", None, Some("1")),
            paper("Second", None, Some("2"))
        ]
    );
    assert_eq!(owner(&mut *db, "W1"), 2);
}

/// The record names no DOI, but the PMID row it joins has one, and the ID's
/// row has another: folding them would lose one DOI.
#[test]
fn an_id_row_conflicting_with_the_pmid_rows_doi_is_kept() {
    let mut db = db();
    keyed(
        &mut *db,
        Some("10.1/x"),
        None,
        "ID row",
        Some(("openalex", "W1")),
    );
    keyed(&mut *db, Some("10.1/y"), Some("2"), "PMID row", None);

    keyed(&mut *db, None, Some("2"), "P", Some(("openalex", "W1")));

    assert_eq!(
        papers(&mut *db),
        [
            paper("ID row", Some("10.1/x"), None),
            paper("PMID row", Some("10.1/y"), Some("2"))
        ]
    );
    assert_eq!(owner(&mut *db, "W1"), 2);
}

#[test]
fn an_id_row_with_the_same_or_no_doi_still_joins() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), None, "By DOI", None);
    keyed(
        &mut *db,
        None,
        Some("9"),
        "ID row",
        Some(("openalex", "W1")),
    );

    keyed(
        &mut *db,
        Some("10.1/x"),
        Some("9"),
        "P",
        Some(("openalex", "W1")),
    );

    assert_eq!(
        papers(&mut *db),
        [paper("By DOI", Some("10.1/x"), Some("9"))]
    );
}

/// `sync` keys a stored record by its source's ID, so a keyless record
/// fetched three times is one row (Python's
/// `test_a_keyless_record_is_found_again_by_its_record_id`).
#[test]
fn sync_stores_a_keyless_record_once_by_its_record_id() {
    use bmlib::publications::models::FetchedRecord;
    use bmlib::publications::sync::store_records;
    let mut db = db();
    let mut record = FetchedRecord::new("P", "europepmc");
    record.source_record_id = Some("PPR:PPR1".to_string());

    let counts = store_records(
        &mut *db,
        "europepmc",
        &[record.clone(), record.clone(), record],
    )
    .expect("store");

    assert_eq!(counts, (1, 2, 0));
    assert_eq!(rows(&mut *db), (1, 1));
}

/// A record's grants and affiliations are stamped with the **record's** source,
/// as Python's `_stamp_source(record.grants, record.source)`, not the name the
/// sync ran under (`biorxiv-details` delivers `biorxiv` records).
#[test]
fn sync_stamps_child_rows_with_the_records_own_source() {
    use bmlib::publications::models::{AuthorAffiliation, FetchedRecord, Grant};
    use bmlib::publications::sync::store_records;
    let mut db = db();
    let mut record = FetchedRecord::new("P", "biorxiv");
    record.doi = Some("10.1/x".to_string());
    record.grants = vec![Grant {
        id: None,
        publication_id: 0,
        source: String::new(),
        agency: Some("NIH".to_string()),
        grant_id: None,
        country: None,
    }];
    record.author_affiliations = vec![AuthorAffiliation {
        id: None,
        publication_id: 0,
        source: String::new(),
        author: "A".to_string(),
        affiliation: "Uni".to_string(),
        position: 0,
    }];

    store_records(&mut *db, "biorxiv-details", &[record]).expect("store");

    for table in ["publication_grants", "publication_affiliations"] {
        let sources = bmlib::db::fetch_all(
            &mut *db,
            &format!("SELECT DISTINCT source FROM {table}"),
            &[],
        )
        .expect("read");
        assert_eq!(sources.len(), 1, "{table}");
        assert_eq!(
            sources[0].get("source").ok(),
            Some(&bmlib::db::Value::Text("biorxiv".to_string())),
            "{table}"
        );
    }
}

/// An empty ID fails the record, as in Python: stored unkeyed it would
/// duplicate on every re-fetch (#794).
#[test]
fn sync_fails_a_record_with_an_empty_record_id() {
    use bmlib::publications::models::FetchedRecord;
    use bmlib::publications::sync::store_records;
    let mut db = db();
    let mut record = FetchedRecord::new("P", "europepmc");
    record.source_record_id = Some(String::new());

    let counts = store_records(&mut *db, "europepmc", &[record]).expect("store");

    assert_eq!(counts, (0, 0, 1));
    assert_eq!(rows(&mut *db), (0, 0));
}

// A record whose DOI and PMID find two rows, either of which holds a different
// value of the other identifier, names two papers (#803): neither row is folded
// into the other, and the record merges into the DOI's row without its PMID or
// PMCID.

/// The #803 line, for publications 1 and 2 with the given identifiers, and
/// the publication taking the record's child rows, if any.
fn two_papers(doi_row: (&str, &str), pmid_row: (&str, &str), children: Option<i64>) -> String {
    let children = match children {
        Some(id) => format!("its grants, affiliations and full-text URLs go to publication {id}"),
        None => "both contradict it, so neither takes its grants, affiliations or full-text URLs"
            .to_string(),
    };
    format!(
        "DOI 10.1/x and PMID 9 from openalex name two papers; the record merges into \
         publication 1 (doi {}, pmid {}) without its PMID or PMCID, and publication 2 \
         (doi {}, pmid {}) is kept apart; {children}",
        doi_row.0, doi_row.1, pmid_row.0, pmid_row.1
    )
}

#[test]
fn a_doi_and_a_pmid_naming_two_keyed_papers_never_merge_them() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), Some("5"), "Paper A", None);
    keyed(&mut *db, Some("10.1/y"), Some("9"), "Paper B", None);
    let mut bad = pub_with("Bad link", "openalex");
    bad.doi = Some("10.1/x".into());
    bad.pmid = Some("9".into());
    bad.pmcid = Some("PMC9".into());
    bad.journal = Some("Cell".into());

    common::log_capture::start();
    let outcome = store_publication(&mut *db, &mut bad, &[], &[], &[]).expect("store");

    assert_eq!(outcome, StoreOutcome::Merged);
    assert_eq!(
        papers(&mut *db),
        [
            paper("Paper A", Some("10.1/x"), Some("5")),
            paper("Paper B", Some("10.1/y"), Some("9"))
        ]
    );
    assert_eq!(
        count(
            &mut *db,
            "SELECT COUNT(*) FROM publications WHERE journal = 'Cell' AND doi = '10.1/x'"
        ),
        1
    );
    // The PMCID came with the wrong link, so it is not given to Paper A.
    assert_eq!(
        count(
            &mut *db,
            "SELECT COUNT(*) FROM publications WHERE pmcid IS NOT NULL"
        ),
        0
    );
    // The caller's record holds what it was stored under, so its DOI finds the
    // row and nothing on it finds Paper B's (#888).
    assert_eq!(ids(&bad), (Some("10.1/x"), None, None));
    assert_eq!(
        warnings(),
        [two_papers(("10.1/x", "5"), ("10.1/y", "9"), None)]
    );
}

/// The plain merge would write PMID 9 onto the DOI row, which the PMID row
/// already holds.
#[test]
fn a_doi_row_without_a_pmid_does_not_take_the_other_papers() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), None, "Paper A", None);
    keyed(&mut *db, Some("10.1/y"), Some("9"), "Paper B", None);

    common::log_capture::start();
    keyed(&mut *db, Some("10.1/x"), Some("9"), "P", None);

    assert_eq!(
        papers(&mut *db),
        [
            paper("Paper A", Some("10.1/x"), None),
            paper("Paper B", Some("10.1/y"), Some("9"))
        ]
    );
    assert_eq!(
        warnings(),
        [two_papers(("10.1/x", "None"), ("10.1/y", "9"), Some(1))]
    );
}

#[test]
fn a_pmid_row_without_a_doi_is_kept_when_the_doi_row_has_a_pmid() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), Some("5"), "Paper A", None);
    keyed(&mut *db, None, Some("9"), "Paper B", None);

    keyed(&mut *db, Some("10.1/x"), Some("9"), "P", None);

    assert_eq!(
        papers(&mut *db),
        [
            paper("Paper A", Some("10.1/x"), Some("5")),
            paper("Paper B", None, Some("9"))
        ]
    );
}

#[test]
fn the_record_id_follows_the_record_to_the_doi_row() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), Some("5"), "Paper A", None);
    keyed(
        &mut *db,
        Some("10.1/y"),
        Some("9"),
        "Paper B",
        Some(("openalex", "W1")),
    );

    common::log_capture::start();
    keyed(
        &mut *db,
        Some("10.1/x"),
        Some("9"),
        "P",
        Some(("openalex", "W1")),
    );

    assert_eq!(
        papers(&mut *db),
        [
            paper("Paper A", Some("10.1/x"), Some("5")),
            paper("Paper B", Some("10.1/y"), Some("9"))
        ]
    );
    assert_eq!(owner(&mut *db, "W1"), 1);
    // The move names the identifiers the DOI row holds, not the record's.
    assert_eq!(
        warnings(),
        [
            two_papers(("10.1/x", "5"), ("10.1/y", "9"), None),
            "Record ID openalex:W1 moves from publication 2 (doi 10.1/y, pmid 9) to 1 \
             (doi 10.1/x, pmid 5); the two are kept apart"
                .to_string()
        ]
    );
}

/// The keyless row is the record's own earlier copy (#794). Folded into the
/// DOI row, its URL and grants went to another paper, while this fetch's went
/// to the PMID row (#824 review).
#[test]
fn a_row_only_the_record_id_finds_is_not_folded_into_the_doi_row() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/x"), Some("5"), "Paper A", None);
    keyed(&mut *db, None, Some("9"), "Paper B", None);
    let store = |db: &mut dyn Db, doi: Option<&str>, pmid: Option<&str>, title: &str, tag: &str| {
        let mut p = pub_with(title, "openalex");
        p.doi = doi.map(str::to_string);
        p.pmid = pmid.map(str::to_string);
        let fts = [FullTextSource::new(
            0,
            "oa",
            format!("http://x/{tag}"),
            "pdf",
        )];
        let grants = [Grant {
            source: "openalex".into(),
            agency: Some(format!("NIH-{tag}")),
            ..Grant::default()
        }];
        store_publication_with_record_id(db, &mut p, &fts, &grants, &[], Some(("openalex", "W1")))
            .expect("store")
    };
    store(&mut *db, None, None, "Keyless", "early");

    common::log_capture::start();
    store(&mut *db, Some("10.1/x"), Some("9"), "P", "now");

    let no_affiliations = |(title, grants, _, urls): Children| (title, grants, urls);
    assert_eq!(
        children(&mut *db)
            .into_iter()
            .map(no_affiliations)
            .collect::<Vec<_>>(),
        [
            ("Paper A".to_string(), vec![], vec![]),
            (
                "Paper B".to_string(),
                vec!["NIH-now".to_string()],
                vec!["http://x/now".to_string()]
            ),
            (
                "Keyless".to_string(),
                vec!["NIH-early".to_string()],
                vec!["http://x/early".to_string()]
            ),
        ]
    );
    assert_eq!(owner(&mut *db, "W1"), 1);
    assert_eq!(
        warnings(),
        [
            two_papers(("10.1/x", "5"), ("None", "9"), Some(2)),
            "Record ID openalex:W1 moves from publication 3 (doi None, pmid None) to 1 \
             (doi 10.1/x, pmid 5); the two are kept apart"
                .to_string()
        ]
    );
}

// ---------------------------------------------------------------------------
// One row found, holding a different other identifier (#806)
// ---------------------------------------------------------------------------

/// The #806 line for the found row, numbered `id`, given as (doi, pmid).
fn kept_apart(record: &str, id: i64, row: (&str, &str), held: &str, left_off: &str) -> String {
    format!(
        "{record} name two papers; publication {id} (doi {}, pmid {}) holds the {held}, \
         so the record is stored apart without {left_off}",
        row.0, row.1
    )
}

/// A record's identifiers after a store: (doi, pmid, pmcid).
fn ids(p: &Publication) -> (Option<&str>, Option<&str>, Option<&str>) {
    (p.doi.as_deref(), p.pmid.as_deref(), p.pmcid.as_deref())
}

fn pmcids(db: &mut dyn Db) -> Vec<Option<String>> {
    bmlib::db::fetch_all(db, "SELECT pmcid FROM publications ORDER BY id", &[])
        .expect("rows")
        .iter()
        .map(|row| {
            row.get("pmcid")
                .expect("column")
                .as_str()
                .map(str::to_string)
        })
        .collect()
}

#[test]
fn a_doi_row_with_another_pmid_keeps_the_records_pmid_apart() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/a"), Some("111"), "Paper A", None);
    let mut bad = pub_with("Paper B", "openalex");
    bad.doi = Some("10.1/a".into());
    bad.pmid = Some("222".into());
    bad.pmcid = Some("PMC2".into());
    let fts = [FullTextSource::new(0, "oa", "http://x/b", "pdf")];

    common::log_capture::start();
    let outcome = store_publication(&mut *db, &mut bad, &fts, &[], &[]).expect("store");

    assert_eq!(outcome, StoreOutcome::Added);
    assert_eq!(
        papers(&mut *db),
        [
            paper("Paper A", Some("10.1/a"), Some("111")),
            paper("Paper B", None, Some("222"))
        ]
    );
    assert_eq!(pmcids(&mut *db), [None, Some("PMC2".to_string())]);
    assert_eq!(
        count(
            &mut *db,
            "SELECT publication_id FROM fulltext_sources WHERE url = 'http://x/b'"
        ),
        2
    );
    // The caller's record holds what it was stored under: its DOI would find
    // Paper A's row (#888).
    assert_eq!(ids(&bad), (None, Some("222"), Some("PMC2")));
    assert_eq!(
        warnings(),
        [kept_apart(
            "DOI 10.1/a and PMID 222 from openalex",
            1,
            ("10.1/a", "111"),
            "DOI",
            "it"
        )]
    );
}

/// A preprint DOI on the PMID row, the journal DOI on the record: one paper,
/// perhaps, but merging would lose a DOI either way.
#[test]
fn a_pmid_row_with_another_doi_keeps_the_records_doi_apart() {
    let mut db = db();
    let mut preprint = pub_with("Preprint", "openalex");
    preprint.doi = Some("10.1101/a".into());
    preprint.pmid = Some("111".into());
    preprint.pmcid = Some("PMC1".into());
    store_publication(&mut *db, &mut preprint, &[], &[], &[]).expect("store");
    let mut journal = pub_with("Journal", "openalex");
    journal.doi = Some("10.1/b".into());
    journal.pmid = Some("111".into());
    journal.pmcid = Some("PMC1".into());

    common::log_capture::start();
    let outcome = store_publication(&mut *db, &mut journal, &[], &[], &[]).expect("store");

    assert_eq!(outcome, StoreOutcome::Added);
    // The caller's record holds what it was stored under (#888).
    assert_eq!(ids(&journal), (Some("10.1/b"), None, None));
    // The PMCID goes with the PMID, which the first row holds.
    assert_eq!(
        papers(&mut *db),
        [
            paper("Preprint", Some("10.1101/a"), Some("111")),
            paper("Journal", Some("10.1/b"), None)
        ]
    );
    assert_eq!(pmcids(&mut *db), [Some("PMC1".to_string()), None]);
    assert_eq!(
        warnings(),
        [kept_apart(
            "DOI 10.1/b and PMID 111 from openalex",
            1,
            ("10.1101/a", "111"),
            "PMID",
            "its PMID or PMCID"
        )]
    );
}

/// The PMCID came with the PMID, which names the found row's paper, so the
/// row kept apart does not take it, and the found row is not merged into (the
/// rule #803 follows for the DOI row).
#[test]
fn a_pmcid_the_pmid_row_lacks_is_left_off_too() {
    let mut db = db();
    keyed(&mut *db, Some("10.1101/a"), Some("111"), "Preprint", None);
    let mut journal = pub_with("Journal", "openalex");
    journal.doi = Some("10.1/b".into());
    journal.pmid = Some("111".into());
    journal.pmcid = Some("PMC9".into());

    store_publication(&mut *db, &mut journal, &[], &[], &[]).expect("store");

    assert_eq!(
        papers(&mut *db),
        [
            paper("Preprint", Some("10.1101/a"), Some("111")),
            paper("Journal", Some("10.1/b"), None)
        ]
    );
    assert_eq!(pmcids(&mut *db), [None, None]);
}

#[test]
fn a_missing_or_equal_other_identifier_still_merges() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/a"), None, "Paper A", None);
    keyed(&mut *db, None, Some("333"), "Paper C", None);

    common::log_capture::start();
    let outcomes = [
        keyed(&mut *db, Some("10.1/a"), Some("111"), "P", None),
        keyed(&mut *db, Some("10.1/a"), Some("111"), "P", None),
        keyed(&mut *db, None, Some("111"), "P", None),
        keyed(&mut *db, Some("10.1/c"), Some("333"), "P", None),
    ];

    assert_eq!(outcomes, [StoreOutcome::Merged; 4]);
    assert_eq!(
        papers(&mut *db),
        [
            paper("Paper A", Some("10.1/a"), Some("111")),
            paper("Paper C", Some("10.1/c"), Some("333"))
        ]
    );
    assert!(warnings().is_empty());
}

/// Once kept apart, the record's DOI and PMID find two rows, so #803's rule
/// decides: the DOI row takes it, and no row is merged away.
#[test]
fn a_re_fetch_finds_both_rows_and_merges_by_the_two_row_rule() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/a"), Some("111"), "Paper A", None);
    keyed(&mut *db, Some("10.1/a"), Some("222"), "Paper B", None);
    keyed(&mut *db, Some("10.1101/c"), Some("333"), "Preprint", None);
    keyed(&mut *db, Some("10.1/d"), Some("333"), "Journal", None);
    let before = papers(&mut *db);

    common::log_capture::start();
    let outcomes = [
        keyed(&mut *db, Some("10.1/a"), Some("222"), "P", None),
        keyed(&mut *db, Some("10.1/d"), Some("333"), "P", None),
    ];

    assert_eq!(outcomes, [StoreOutcome::Merged; 2]);
    assert_eq!(papers(&mut *db), before);
    // The found row held the DOI: the re-fetch goes back to it (1), not to the
    // row kept apart (2). It held the PMID: the re-fetch goes to the row kept
    // apart (4).
    assert_eq!(
        warnings(),
        [
            "DOI 10.1/a and PMID 222 from openalex name two papers; the record merges into \
             publication 1 (doi 10.1/a, pmid 111) without its PMID or PMCID, and \
             publication 2 (doi None, pmid 222) is kept apart; its grants, affiliations \
             and full-text URLs go to publication 2",
            "DOI 10.1/d and PMID 333 from openalex name two papers; the record merges into \
             publication 4 (doi 10.1/d, pmid None) without its PMID or PMCID, and \
             publication 3 (doi 10.1101/c, pmid 333) is kept apart; its grants, \
             affiliations and full-text URLs go to publication 4"
        ]
    );
}

/// Store a record with one PubMed grant, affiliation and full-text URL, each
/// named by `tag`.
fn keyed_with_children(
    db: &mut dyn Db,
    doi: &str,
    pmid: &str,
    title: &str,
    tag: &str,
) -> StoreOutcome {
    let mut p = pub_with(title, "openalex");
    p.doi = Some(doi.into());
    p.pmid = Some(pmid.into());
    let fts = [FullTextSource::new(
        0,
        "oa",
        format!("http://x/{tag}"),
        "pdf",
    )];
    let grants = [Grant {
        source: "pubmed".into(),
        agency: Some(format!("NIH-{tag}")),
        ..Grant::default()
    }];
    let affiliations = [AuthorAffiliation {
        source: "pubmed".into(),
        author: format!("Au {tag}"),
        affiliation: "Uni".into(),
        ..AuthorAffiliation::default()
    }];
    store_publication(db, &mut p, &fts, &grants, &affiliations).expect("store")
}

/// Each row's title with its grants' agencies, its affiliations' authors and
/// its full-text URLs.
type Children = (String, Vec<String>, Vec<String>, Vec<String>);

fn children(db: &mut dyn Db) -> Vec<Children> {
    let rows = bmlib::db::fetch_all(db, "SELECT id, title FROM publications ORDER BY id", &[])
        .expect("rows");
    rows.iter()
        .map(|row| {
            let id = row.get_i64("id").expect("id");
            let urls = bmlib::db::fetch_all(
                db,
                "SELECT url FROM fulltext_sources WHERE publication_id = ? ORDER BY url",
                &[bmlib::db::Value::Int(id)],
            )
            .expect("urls")
            .iter()
            .map(|r| {
                r.get("url")
                    .expect("url")
                    .as_str()
                    .expect("text")
                    .to_string()
            })
            .collect();
            (
                row.get("title")
                    .expect("title")
                    .as_str()
                    .expect("text")
                    .to_string(),
                get_grants(db, id)
                    .expect("grants")
                    .into_iter()
                    .map(|g| g.agency.expect("agency"))
                    .collect(),
                get_author_affiliations(db, id)
                    .expect("affiliations")
                    .into_iter()
                    .map(|a| a.author)
                    .collect(),
                urls,
            )
        })
        .collect()
}

fn with_children(title: &str, tag: &str) -> Children {
    (
        title.into(),
        vec![format!("NIH-{tag}")],
        vec![format!("Au {tag}")],
        vec![format!("http://x/{tag}")],
    )
}

/// #824: by #803's rule the re-fetch merges into the DOI row, which in the
/// first case is Paper A. Before #824 that replaced Paper A's same-source
/// grants and affiliations with Paper B's and added B's full-text URL to it;
/// now each paper keeps its own. The re-fetch carries new children, so storing
/// them nowhere would fail too.
#[test]
fn a_re_fetchs_child_rows_go_to_the_row_its_first_fetch_made() {
    let mut db = db();
    keyed_with_children(&mut *db, "10.1/a", "111", "Paper A", "A");
    keyed_with_children(&mut *db, "10.1101/c", "333", "Preprint", "P");
    // The first fetch keeps each apart (#806), then a re-fetch.
    for n in ["", "2"] {
        keyed_with_children(&mut *db, "10.1/a", "222", "Paper B", &format!("B{n}"));
        keyed_with_children(&mut *db, "10.1/d", "333", "Journal", &format!("J{n}"));
    }

    let re_fetched = |title: &str, tag: &str| -> Children {
        (
            title.into(),
            vec![format!("NIH-{tag}2")],
            vec![format!("Au {tag}2")],
            vec![format!("http://x/{tag}"), format!("http://x/{tag}2")],
        )
    };
    assert_eq!(
        children(&mut *db),
        [
            with_children("Paper A", "A"),
            with_children("Preprint", "P"),
            re_fetched("Paper B", "B"),
            re_fetched("Journal", "J"),
        ]
    );
}

#[test]
fn when_both_rows_contradict_it_neither_takes_its_child_rows() {
    let mut db = db();
    keyed_with_children(&mut *db, "10.1/a", "111", "Paper A", "A");
    keyed_with_children(&mut *db, "10.1/b", "222", "Paper B", "B");

    let outcome = keyed_with_children(&mut *db, "10.1/a", "222", "P", "X");

    assert_eq!(outcome, StoreOutcome::Merged);
    assert_eq!(
        children(&mut *db),
        [with_children("Paper A", "A"), with_children("Paper B", "B")]
    );
}

#[test]
fn a_child_row_naming_no_source_is_refused_though_none_is_stored() {
    for grants in [true, false] {
        let mut db = db();
        keyed(&mut *db, Some("10.1/a"), Some("111"), "Paper A", None);
        keyed(&mut *db, Some("10.1/b"), Some("222"), "Paper B", None);
        let before = papers(&mut *db);
        let mut p = pub_with("X", "openalex");
        p.doi = Some("10.1/a".into());
        p.pmid = Some("222".into());
        // A journal the merge would write: still unset, so it rolled back.
        p.journal = Some("Cell".into());
        let grant = [Grant::default()];
        let affiliation = [AuthorAffiliation::default()];
        let (grant, affiliation): (&[Grant], &[AuthorAffiliation]) = if grants {
            (&grant, &[])
        } else {
            (&[], &affiliation)
        };

        let err = store_publication(&mut *db, &mut p, &[], grant, affiliation)
            .expect_err("a sourceless row");

        assert!(matches!(err, ReplaceError::MissingSource(_)), "{err:?}");
        assert_eq!(papers(&mut *db), before);
        assert_eq!(
            count(
                &mut *db,
                "SELECT COUNT(*) FROM publications WHERE journal IS NOT NULL"
            ),
            0
        );
    }
}

#[test]
fn the_record_id_moves_to_the_row_kept_apart() {
    let mut db = db();
    keyed(
        &mut *db,
        Some("10.1/a"),
        Some("111"),
        "Paper A",
        Some(("openalex", "W1")),
    );

    common::log_capture::start();
    keyed(
        &mut *db,
        Some("10.1/a"),
        Some("222"),
        "Paper B",
        Some(("openalex", "W1")),
    );

    assert_eq!(owner(&mut *db, "W1"), 2);
    assert_eq!(
        warnings(),
        [
            kept_apart(
                "DOI 10.1/a and PMID 222 from openalex",
                1,
                ("10.1/a", "111"),
                "DOI",
                "it"
            ),
            "Record ID openalex:W1 moves from publication 1 (doi 10.1/a, pmid 111) to 2 \
             (doi None, pmid 222); the two are kept apart"
                .to_string()
        ]
    );

    // A re-fetch finds both rows, so #803's rule takes the record, and its
    // record ID, back to the DOI row.
    keyed(
        &mut *db,
        Some("10.1/a"),
        Some("222"),
        "Paper B",
        Some(("openalex", "W1")),
    );

    assert_eq!(owner(&mut *db, "W1"), 1);
    assert_eq!(
        warnings().last().map(String::as_str),
        Some(
            "Record ID openalex:W1 moves from publication 2 (doi None, pmid 222) to 1 \
             (doi 10.1/a, pmid 111); the two are kept apart"
        )
    );
}

#[test]
fn a_keyless_row_the_record_id_finds_takes_the_record() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/a"), Some("111"), "Paper A", None);
    keyed(&mut *db, None, None, "Keyless", Some(("openalex", "W2")));

    common::log_capture::start();
    let outcome = keyed(
        &mut *db,
        Some("10.1/a"),
        Some("222"),
        "P",
        Some(("openalex", "W2")),
    );

    assert_eq!(outcome, StoreOutcome::Merged);
    assert_eq!(
        papers(&mut *db),
        [
            paper("Paper A", Some("10.1/a"), Some("111")),
            paper("Keyless", None, Some("222"))
        ]
    );
    // The keyless row does not conflict, so no record ID moves.
    assert_eq!(
        warnings(),
        [kept_apart(
            "DOI 10.1/a and PMID 222 from openalex",
            1,
            ("10.1/a", "111"),
            "DOI",
            "it"
        )]
    );
}

// ---------------------------------------------------------------------------
// The found row's title makes the record that row's paper (#888)
// ---------------------------------------------------------------------------

/// The #888 line for the found row, numbered `id`, given as (doi, pmid).
fn merged_by_title(record: &str, id: i64, row: (&str, &str), held: &str, left_off: &str) -> String {
    format!(
        "{record} name two papers; publication {id} (doi {}, pmid {}) holds the {held} and \
         the record's title, so the record merges into it without {left_off}",
        row.0, row.1
    )
}

/// A record kept apart (#806) took its own title to a row keyed by the other
/// identifier, so the paper that identifier names later merged into a row with
/// another paper's title. With the found row's title it is that row's paper.
#[test]
fn a_doi_row_with_the_records_title_takes_it_without_its_pmid() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/a"), Some("111"), "Paper A", None);
    let mut linked = pub_with("Paper A", "openalex");
    linked.doi = Some("10.1/a".into());
    linked.pmid = Some("222".into());
    linked.pmcid = Some("PMC2".into());
    linked.abstract_text = Some("A's".into());
    let fts = [FullTextSource::new(0, "oa", "http://x/a", "pdf")];

    common::log_capture::start();
    let outcome = store_publication(&mut *db, &mut linked, &fts, &[], &[]).expect("store");

    assert_eq!(outcome, StoreOutcome::Merged);
    assert_eq!(
        papers(&mut *db),
        [paper("Paper A", Some("10.1/a"), Some("111"))]
    );
    assert_eq!(pmcids(&mut *db), [None]);
    // The record's fields fill the row it describes.
    let a = get_publication_by_doi(&mut *db, "10.1/a")
        .expect("lookup")
        .expect("row");
    assert_eq!(a.abstract_text.as_deref(), Some("A's"));
    assert_eq!(
        count(&mut *db, "SELECT publication_id FROM fulltext_sources"),
        1
    );
    assert_eq!(
        warnings(),
        [merged_by_title(
            "DOI 10.1/a and PMID 222 from openalex",
            1,
            ("10.1/a", "111"),
            "DOI",
            "its PMID or PMCID"
        )]
    );

    // The paper PMID 222 names arrives as its own record, under its own title.
    assert_eq!(
        keyed(&mut *db, Some("10.1/b"), Some("222"), "Paper B", None),
        StoreOutcome::Added
    );
    assert_eq!(
        papers(&mut *db),
        [
            paper("Paper A", Some("10.1/a"), Some("111")),
            paper("Paper B", Some("10.1/b"), Some("222"))
        ]
    );
}

#[test]
fn a_pmid_row_with_the_records_title_takes_it_without_its_doi() {
    let mut db = db();
    keyed(&mut *db, Some("10.1101/a"), Some("111"), "One trial", None);
    let mut journal = pub_with("One trial", "openalex");
    journal.doi = Some("10.1/b".into());
    journal.pmid = Some("111".into());
    journal.pmcid = Some("PMC1".into());

    common::log_capture::start();
    let outcome = store_publication(&mut *db, &mut journal, &[], &[], &[]).expect("store");

    assert_eq!(outcome, StoreOutcome::Merged);
    assert_eq!(
        papers(&mut *db),
        [paper("One trial", Some("10.1101/a"), Some("111"))]
    );
    // The PMCID came with the PMID, which is the row's own.
    assert_eq!(pmcids(&mut *db), [Some("PMC1".to_string())]);
    assert_eq!(
        warnings(),
        [merged_by_title(
            "DOI 10.1/b and PMID 111 from openalex",
            1,
            ("10.1101/a", "111"),
            "PMID",
            "its DOI"
        )]
    );
}

#[test]
fn the_titles_are_compared_folded() {
    for (stored, incoming) in [
        // PubMed's full stop, case, a doubled space.
        ("Paper A.", "paper  a"),
        // Markdown, a typographic hyphen.
        (
            "*In vivo* imaging of \u{3b2}-cells",
            "In vivo imaging of \u{3b2}\u{2010}cells",
        ),
        // NFD, a ligature, a dash for a colon.
        (
            "Caf\u{e9} \u{fb01}ndings: a review",
            "Cafe\u{301} findings \u{2014} a review",
        ),
    ] {
        let mut db = db();
        keyed(&mut *db, Some("10.1/a"), Some("111"), stored, None);

        assert_eq!(
            keyed(&mut *db, Some("10.1/a"), Some("222"), incoming, None),
            StoreOutcome::Merged,
            "{stored:?} / {incoming:?}"
        );
        assert_eq!(
            papers(&mut *db),
            [paper(stored, Some("10.1/a"), Some("111"))]
        );
    }
}

#[test]
fn a_different_or_an_empty_title_still_keeps_the_record_apart() {
    for (stored, incoming) in [
        ("Paper A", "Paper B"),
        ("Paper A", "Paper A: a correction"),
        // No title says nothing about whose paper it is,
        ("", ""),
        // nor does one that folds to nothing.
        ("...", "?!"),
    ] {
        let mut db = db();
        keyed(&mut *db, Some("10.1/a"), Some("111"), stored, None);

        assert_eq!(
            keyed(&mut *db, Some("10.1/a"), Some("222"), incoming, None),
            StoreOutcome::Added,
            "{stored:?} / {incoming:?}"
        );
        assert_eq!(
            papers(&mut *db),
            [
                paper(stored, Some("10.1/a"), Some("111")),
                paper(incoming, None, Some("222"))
            ]
        );
    }
}

/// The store returns no id, so a caller finds the row by the record's
/// identifiers. One left off the row found another paper's row (#888).
#[test]
fn the_callers_record_holds_the_identifiers_it_was_stored_under() {
    type Ids = (
        Option<&'static str>,
        Option<&'static str>,
        Option<&'static str>,
    );
    let cases: [(&str, (&str, &str), Ids); 4] = [
        // Kept apart by the DOI row: the row has no DOI.
        (
            "Paper B",
            ("10.1/A", "222"),
            (None, Some("222"), Some("PMC2")),
        ),
        // Kept apart by the PMID row: the row has no PMID or PMCID.
        ("Paper B", ("10.1/b", "111"), (Some("10.1/b"), None, None)),
        // Merged by its title: the found row's own identifiers aside, as stored.
        ("Paper A", ("10.1/A", "222"), (Some("10.1/a"), None, None)),
        (
            "Paper A",
            ("10.1/b", "111"),
            (None, Some("111"), Some("PMC2")),
        ),
    ];
    for (title, (doi, pmid), stored_as) in cases {
        let mut db = db();
        keyed(&mut *db, Some("10.1/a"), Some("111"), "Paper A", None);
        let mut p = pub_with(title, "openalex");
        p.doi = Some(doi.into());
        p.pmid = Some(pmid.into());
        p.pmcid = Some("PMC2".into());
        p.abstract_text = Some("the record's".into());

        store_publication(&mut *db, &mut p, &[], &[], &[]).expect("store");

        assert_eq!(ids(&p), stored_as, "{title} {doi} {pmid}");
        let mut found = Vec::new();
        if let Some(doi) = &p.doi {
            found.push(get_publication_by_doi(&mut *db, doi).expect("lookup"));
        }
        if let Some(pmid) = &p.pmid {
            found.push(get_publication_by_pmid(&mut *db, pmid).expect("lookup"));
        }
        let abstracts: Vec<Option<String>> = found
            .into_iter()
            .map(|row| row.expect("row").abstract_text)
            .collect();
        assert_eq!(
            abstracts,
            [Some("the record's".to_string())],
            "{title} {doi} {pmid}"
        );
    }
}

/// #803: the record merges into the DOI row without its PMID or PMCID.
#[test]
fn a_record_merged_beside_two_papers_rows_holds_the_doi_rows_identifiers() {
    let mut db = db();
    keyed(&mut *db, Some("10.1/a"), Some("111"), "Paper A", None);
    keyed(&mut *db, Some("10.1/b"), Some("222"), "Paper B", None);
    let mut p = pub_with("P", "openalex");
    p.doi = Some("10.1/a".into());
    p.pmid = Some("222".into());
    p.pmcid = Some("PMC2".into());

    store_publication(&mut *db, &mut p, &[], &[], &[]).expect("store");

    assert_eq!(ids(&p), (Some("10.1/a"), None, None));
}
