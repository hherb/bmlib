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

//! The PostgreSQL backend, against a **real server**.
//!
//! `tests/dialect.rs` runs the dialect rules through a simulated connection
//! because, when it was written, no PostgreSQL server was reachable. That
//! simulation cannot answer the questions this file exists for: whether a
//! neutral [`Value`] encodes into a real `BOOLEAN`, whether `SERIAL` plus
//! `RETURNING id` yields a usable id, whether a nested block is really a
//! savepoint, and whether the PostgreSQL DDL applies at all.
//!
//! # Gating
//!
//! **The default `cargo test` opens no socket.** The suite runs only when
//! `BMLIB_PG_TESTS=1`, and only in a build with `--features postgres`; without
//! the variable each test returns immediately, so the binary still reports the
//! same count (a suite that silently disappeared would be worse than one that
//! skips). The connection comes from:
//!
//! | Variable | Default |
//! |---|---|
//! | `BMLIB_PG_TESTS` | unset — set to `1` to run |
//! | `BMLIB_PG_HOST` | `127.0.0.1` |
//! | `BMLIB_PG_PORT` | `5432` |
//! | `BMLIB_PG_USER` | `$USER` |
//! | `BMLIB_PG_PASSWORD` | empty (left unset) |
//! | `BMLIB_PG_ADMIN_DB` | `postgres` |
//!
//! # Isolation
//!
//! Each test creates its **own database** and drops it on the way out. A schema
//! per test would be cheaper, but `table_exists` asks `information_schema`
//! without a schema filter — deliberately, because that is what the Python
//! original does — so two tests sharing a server would see each other's tables.
//! A database each is the smallest isolation that keeps that behaviour honest.
//!
//! Run it with:
//!
//! ```text
//! BMLIB_PG_TESTS=1 cargo test --features postgres --test postgres_live
//! ```

#![cfg(feature = "postgres")]

mod common;

use bmlib::db::{
    create_tables, execute, fetch_all, fetch_one, fetch_scalar, run_migrations, table_exists,
    transaction, Db, DbError, Dialect, Migration, Value,
};
use bmlib::params;
use bmlib::publications::models::{FullTextSource, Grant, Publication};
use bmlib::publications::schema::{ensure_schema, existing_columns};
use bmlib::publications::storage::{
    add_fulltext_source, get_publication_by_doi, insert_publication, store_publication,
    store_publication_with_record_id, StoreOutcome,
};
use common::live_pg::TestDb;

/// One scalar integer, or a panic naming what arrived instead.
fn count(db: &mut dyn Db, sql: &str) -> i64 {
    match fetch_scalar(db, sql, &[]).expect("scalar") {
        Some(Value::Int(i)) => i,
        other => panic!("expected an integer, got {other:?}"),
    }
}

// ---------------------------------------------------------------------------
// The connection
// ---------------------------------------------------------------------------

/// The connector opens a real connection and the trait reports the dialect the
/// placeholder rewriter and the DDL both key on.
#[test]
fn a_real_connection_reports_the_postgres_dialect() {
    let Some(mut t) = TestDb::new() else { return };
    assert_eq!(t.db().dialect(), Dialect::Postgres);
    assert_eq!(
        fetch_scalar(t.db(), "SELECT 1", &[]).expect("scalar"),
        Some(Value::Int(1))
    );
}

// ---------------------------------------------------------------------------
// Operations
// ---------------------------------------------------------------------------

/// `?` placeholders are rewritten to `$n` and the round trip survives a real
/// server: text, integer, boolean, blob and NULL.
#[test]
fn parameters_round_trip_through_the_rewriter() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    create_tables(
        db,
        "CREATE TABLE probe (id SERIAL PRIMARY KEY, name TEXT, n INTEGER, flag BOOLEAN, data BYTEA);",
    )
    .expect("create");
    execute(
        db,
        "INSERT INTO probe (name, n, flag, data) VALUES (?, ?, ?, ?)",
        &params!["first", 42_i64, true, vec![1u8, 2, 3]],
    )
    .expect("insert");
    execute(
        db,
        "INSERT INTO probe (name, n, flag, data) VALUES (?, ?, ?, ?)",
        &[Value::Null, Value::Int(0), Value::from(false), Value::Null],
    )
    .expect("insert nulls");

    let rows =
        fetch_all(db, "SELECT name, n, flag, data FROM probe ORDER BY id", &[]).expect("select");
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0].get_str("name").expect("text"), "first");
    assert_eq!(rows[0].get_i64("n").expect("int"), 42);
    assert_eq!(rows[0].get_i64("flag").expect("bool as 0/1"), 1);
    assert_eq!(
        rows[0].get("data").expect("blob").as_blob(),
        Some(&[1u8, 2, 3][..])
    );
    assert!(rows[1].get("name").expect("column").is_null());
    assert_eq!(rows[1].get_i64("flag").expect("false"), 0);
    assert!(rows[1].get("data").expect("column").is_null());

    // The id is `SERIAL` (`int4`), so `fetch_scalar` must narrow it for us.
    assert_eq!(count(db, "SELECT COUNT(*) FROM probe"), 2);
}

/// A `SERIAL` primary key is readable and monotonic, which is what
/// `insert_publication`'s `RETURNING id` arm depends on.
#[test]
fn returning_id_yields_the_new_row() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    create_tables(db, "CREATE TABLE t (id SERIAL PRIMARY KEY, v TEXT);").expect("create");
    let first = fetch_one(
        db,
        "INSERT INTO t (v) VALUES (?) RETURNING id",
        &params!["a"],
    )
    .expect("returning")
    .expect("a row");
    let second = fetch_one(
        db,
        "INSERT INTO t (v) VALUES (?) RETURNING id",
        &params!["b"],
    )
    .expect("returning")
    .expect("a row");
    assert_eq!(first.get_i64("id").expect("id"), 1);
    assert_eq!(second.get_i64("id").expect("id"), 2);
}

/// The catalog query is scoped to `current_schema()`: a table of the same name
/// in another schema is not this schema's table.
#[test]
fn existing_columns_ignores_another_schema() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    execute(db, "CREATE SCHEMA elsewhere", &[]).expect("schema");
    execute(
        db,
        "CREATE TABLE elsewhere.publications (id INTEGER, only_there TEXT)",
        &[],
    )
    .expect("other table");
    assert!(
        existing_columns(db, "publications")
            .expect("columns")
            .is_empty(),
        "a table in another schema was read as this one's"
    );
    execute(db, "CREATE TABLE publications (id INTEGER, here TEXT)", &[]).expect("own table");
    let mut columns = existing_columns(db, "publications").expect("columns");
    columns.sort();
    assert_eq!(columns, vec!["here".to_string(), "id".to_string()]);
}

// ---------------------------------------------------------------------------
// Transactions
// ---------------------------------------------------------------------------

/// A successful block commits, and a failing one leaves nothing behind.
#[test]
fn a_transaction_commits_and_a_failure_rolls_back() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    create_tables(db, "CREATE TABLE t (v TEXT);").expect("create");

    transaction(db, |tx| {
        execute(tx, "INSERT INTO t (v) VALUES (?)", &params!["kept"])?;
        Ok(())
    })
    .expect("commit");
    assert_eq!(count(db, "SELECT COUNT(*) FROM t"), 1);

    let failed: Result<(), DbError> = transaction(db, |tx| {
        execute(tx, "INSERT INTO t (v) VALUES (?)", &params!["discarded"])?;
        Err(DbError::abort(std::io::Error::other("boom")))
    });
    assert!(failed.is_err());
    assert_eq!(count(db, "SELECT COUNT(*) FROM t"), 1);
    assert_eq!(
        fetch_scalar(db, "SELECT v FROM t", &[]).expect("scalar"),
        Some(Value::Text("kept".to_string()))
    );
}

/// A nested block is a savepoint: its failure rolls back only its own writes
/// and leaves the outer block usable.
#[test]
fn a_failed_inner_block_rolls_back_only_itself() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    create_tables(db, "CREATE TABLE t (v TEXT);").expect("create");

    transaction(db, |tx| {
        execute(tx, "INSERT INTO t (v) VALUES (?)", &params!["outer"])?;
        let inner: Result<(), DbError> = transaction(tx, |inner| {
            execute(inner, "INSERT INTO t (v) VALUES (?)", &params!["inner"])?;
            Err(DbError::abort(std::io::Error::other("boom")))
        });
        assert!(inner.is_err(), "the inner block must report its failure");
        // The outer block is still usable after the savepoint rolled back.
        execute(tx, "INSERT INTO t (v) VALUES (?)", &params!["after"])?;
        Ok(())
    })
    .expect("outer commit");

    let rows = fetch_all(db, "SELECT v FROM t ORDER BY v", &[]).expect("select");
    let seen: Vec<&str> = rows.iter().filter_map(|r| r.get_str("v").ok()).collect();
    assert_eq!(seen, vec!["after", "outer"]);
}

// ---------------------------------------------------------------------------
// Migrations
// ---------------------------------------------------------------------------

/// The runner creates its version table with PostgreSQL's own `NOW()` default,
/// applies a migration once, and records it.
#[test]
fn migrations_apply_once_on_postgres() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();

    let migrations = || {
        vec![Migration::new(1, "create mig_test", |tx| {
            create_tables(
                tx,
                "CREATE TABLE mig_test (id SERIAL PRIMARY KEY, note TEXT);",
            )
        })]
    };
    assert_eq!(run_migrations(db, migrations()).expect("first run"), 1);
    assert_eq!(run_migrations(db, migrations()).expect("second run"), 0);
    assert!(table_exists(db, "mig_test").expect("exists"));

    // `applied_at` is a real PostgreSQL TIMESTAMP with a server-side default;
    // nothing reads it, but the insert must not need it either.
    assert_eq!(count(db, "SELECT COUNT(*) FROM schema_version"), 1);
}

// ---------------------------------------------------------------------------
// The publications store
// ---------------------------------------------------------------------------

/// The full schema applies, a record stores, and the second sight of the same
/// DOI merges rather than duplicating — with the `BOOLEAN` open-access flag
/// latching on through the merge.
#[test]
fn the_publications_schema_stores_and_merges() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    ensure_schema(db).expect("schema");
    ensure_schema(db).expect("schema is idempotent");

    let mut first = Publication::new("First title", "pubmed");
    first.doi = Some("10.1000/XYZ".to_string());
    first.is_open_access = false;
    assert_eq!(
        store_publication(db, &mut first, &[], &[], &[]).expect("store"),
        StoreOutcome::Added
    );

    let mut second = Publication::new("Second title", "openalex");
    second.doi = Some("10.1000/xyz".to_string());
    second.is_open_access = true;
    assert_eq!(
        store_publication(db, &mut second, &[], &[], &[]).expect("store"),
        StoreOutcome::Merged
    );

    assert_eq!(count(db, "SELECT COUNT(*) FROM publications"), 1);
    let stored = get_publication_by_doi(db, "10.1000/XYZ")
        .expect("read")
        .expect("a row");
    assert!(stored.is_open_access, "the flag must latch on, not reset");
    assert!(stored.sources.contains(&"pubmed".to_string()));
    assert!(stored.sources.contains(&"openalex".to_string()));
}

/// A repeated `(publication_id, url)` is skipped by `ON CONFLICT … DO NOTHING`
/// rather than duplicated — the insert form that lost its spaces in the port.
#[test]
fn a_repeated_fulltext_url_is_not_duplicated() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    ensure_schema(db).expect("schema");
    let publication = Publication::new("A paper", "pubmed");
    let id = insert_publication(db, &publication, "2026-01-01T00:00:00+00:00").expect("insert");

    assert!(
        add_fulltext_source(db, id, "pubmed", "https://example.test/x", "xml", None)
            .expect("first insert")
    );
    assert!(
        !add_fulltext_source(db, id, "pubmed", "https://example.test/x", "xml", None)
            .expect("second insert"),
        "the same (publication_id, url) must not insert twice"
    );
    assert_eq!(count(db, "SELECT COUNT(*) FROM fulltext_sources"), 1);
}

/// A split identity — one row carrying the DOI, another the PMID — consolidates
/// when a record carries both, moving the drop row's children onto the keep row.
///
/// This is the path whose SQL was mangled by lost line-continuation spaces: the
/// `DELETE … ?AND …` and `UPDATE … ?WHERE …` statements only run here, so only
/// a live server could show it.
#[test]
fn a_split_identity_consolidates_its_children() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    ensure_schema(db).expect("schema");

    let mut doi_row = Publication::new("DOI row", "pubmed");
    doi_row.doi = Some("10.1000/split".to_string());
    let doi_source = FullTextSource::new(0, "pubmed", "https://example.test/doi", "xml");
    let doi_grant = Grant {
        id: None,
        publication_id: 0,
        source: "pubmed".to_string(),
        agency: Some("Agency A".to_string()),
        grant_id: None,
        country: None,
    };
    store_publication(db, &mut doi_row, &[doi_source], &[doi_grant], &[]).expect("store DOI row");

    let mut pmid_row = Publication::new("PMID row", "pubmed");
    pmid_row.pmid = Some("12345678".to_string());
    let pmid_source = FullTextSource::new(0, "pubmed", "https://example.test/pmid", "pdf");
    let pmid_grant = Grant {
        id: None,
        publication_id: 0,
        source: "pubmed".to_string(),
        agency: Some("Agency B".to_string()),
        grant_id: None,
        country: None,
    };
    store_publication(db, &mut pmid_row, &[pmid_source], &[pmid_grant], &[])
        .expect("store PMID row");
    assert_eq!(count(db, "SELECT COUNT(*) FROM publications"), 2);

    // A record carrying both identifiers joins the two rows.
    let mut both = Publication::new("Both identifiers", "openalex");
    both.doi = Some("10.1000/split".to_string());
    both.pmid = Some("12345678".to_string());
    assert_eq!(
        store_publication(db, &mut both, &[], &[], &[]).expect("consolidate"),
        StoreOutcome::Merged
    );

    assert_eq!(count(db, "SELECT COUNT(*) FROM publications"), 1);
    // Both URLs moved onto the surviving row.
    assert_eq!(count(db, "SELECT COUNT(*) FROM fulltext_sources"), 2);
    assert_eq!(
        count(
            db,
            "SELECT COUNT(DISTINCT publication_id) FROM fulltext_sources"
        ),
        1
    );
    // The two grants share a source, so the drop row's was discarded rather than
    // duplicated — the branch the lost space would have broken.
    assert_eq!(count(db, "SELECT COUNT(*) FROM publication_grants"), 1);
}

// ---------------------------------------------------------------------------
// The vector store
// ---------------------------------------------------------------------------

/// An embedder that needs no model. `tests/vector_store.rs` runs the store's
/// rules on this server too; this round trip is the smoke test beside them.
struct ConstantEmbedder;

impl bmlib::embed::store::ChunkEmbedder for ConstantEmbedder {
    fn model(&self) -> Option<&bmlib::embed::ModelFile> {
        Some(&bmlib::embed::ARCTIC_EMBED_L_V2_F16)
    }

    fn embed_documents(
        &mut self,
        texts: &[&str],
    ) -> Result<Vec<Vec<f32>>, bmlib::embed::store::BoxError> {
        Ok(texts.iter().map(|t| unit(t.len())).collect())
    }

    fn embed_query(&mut self, _query: &str) -> Result<Vec<f32>, bmlib::embed::store::BoxError> {
        Ok(unit(3))
    }
}

/// A unit vector along one axis.
/// A keyless record is found again by its record ID, and a record that later
/// gains a DOI folds the keyless row into the DOI row (#794) — the join and
/// `ON CONFLICT` run on PostgreSQL too.
#[test]
fn a_record_id_dedups_and_consolidates() {
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    ensure_schema(db).expect("schema");

    let mut doi_row = Publication::new("By DOI", "pubmed");
    doi_row.doi = Some("10.1/x".to_string());
    store_publication(db, &mut doi_row, &[], &[], &[]).expect("store DOI row");
    for _ in 0..2 {
        let mut keyless = Publication::new("Keyless", "openalex");
        store_publication_with_record_id(db, &mut keyless, &[], &[], &[], Some(("openalex", "W1")))
            .expect("store keyless row");
    }
    assert_eq!(count(db, "SELECT COUNT(*) FROM publications"), 2);

    let mut linked = Publication::new("Linked", "openalex");
    linked.doi = Some("10.1/x".to_string());
    store_publication_with_record_id(db, &mut linked, &[], &[], &[], Some(("openalex", "W1")))
        .expect("store linked record");

    assert_eq!(count(db, "SELECT COUNT(*) FROM publications"), 1);
    assert_eq!(count(db, "SELECT COUNT(*) FROM publication_record_ids"), 1);
}

fn unit(axis: usize) -> Vec<f32> {
    let mut v = vec![0.0; bmlib::embed::EMBEDDING_DIM];
    v[axis % bmlib::embed::EMBEDDING_DIM] = 1.0;
    v
}

#[test]
fn vector_store_round_trip() {
    use bmlib::embed::store::{delete_paper, ensure_schema, index_paper, search, StoreError};
    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    ensure_schema(db).expect("schema");
    ensure_schema(db).expect("schema is idempotent");
    let text = bmlib::fulltext::canonical::canonical_from_plain_text("One.\n\nTwo two.", "T");
    let count = index_paper(db, "k", &text, &mut ConstantEmbedder, None).expect("index");
    assert!(count >= 1);
    let hits = search(db, "k", &text, "q", &mut ConstantEmbedder, 5).expect("search");
    assert_eq!(hits.len(), count);
    let mut other = text.clone();
    other.converter_version = "plain-99".to_string();
    assert!(matches!(
        search(db, "k", &other, "q", &mut ConstantEmbedder, 5),
        Err(StoreError::Stale(_))
    ));
    delete_paper(db, "k").expect("delete");
    assert!(matches!(
        search(db, "k", &text, "q", &mut ConstantEmbedder, 5),
        Err(StoreError::NotIndexed(_))
    ));
}

// ---------------------------------------------------------------------------
// The day's lock (#447 in Rust, #607)
// ---------------------------------------------------------------------------

/// **A day's lock serialises two sessions, and its key is Python's**: the same
/// `hashtext('bmlib.download_days:<source>')` and the day's proleptic ordinal
/// (`date(2024, 6, 10).toordinal()` is 739047), so a Python and a Rust sync of
/// one database wait for each other. Another day is not blocked, and the lock
/// goes with the transaction holding it.
#[test]
fn a_days_lock_is_held_until_its_transaction_ends() {
    use bmlib::publications::sync::lock_day;
    let Some(mut t) = TestDb::new() else { return };
    let mut other = t.another();
    let day = chrono::NaiveDate::from_ymd_opt(2024, 6, 10).expect("date");
    let next = day.succ_opt().expect("date");

    let mut holder = t.db().begin().expect("begin");
    lock_day(&mut *holder, "pubmed", day).expect("the first lock");
    let ours = fetch_one(
        &mut *holder,
        "SELECT objid FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid() \
         AND classid = hashtext('bmlib.download_days:pubmed')::oid",
        &[],
    )
    .expect("pg_locks")
    .expect("the lock is listed");
    assert_eq!(ours.get_i64("objid").expect("objid"), 739_047);

    execute(&mut *other, "SET lock_timeout = '100ms'", &[]).expect("timeout");
    {
        let mut waiter = other.begin().expect("begin");
        let refused = lock_day(&mut *waiter, "pubmed", day);
        assert!(refused.is_err(), "the second session waits for the first");
        waiter.rollback().expect("rollback");
    }
    {
        let mut waiter = other.begin().expect("begin");
        lock_day(&mut *waiter, "pubmed", next).expect("another day is not blocked");
        lock_day(&mut *waiter, "biorxiv", day).expect("another source is not blocked");
        waiter.commit().expect("commit");
    }

    holder.commit().expect("release");
    let mut waiter = other.begin().expect("begin");
    lock_day(&mut *waiter, "pubmed", day).expect("free once the holder commits");
    waiter.commit().expect("commit");
}

/// **A sync on a real server writes the peak and refuses a shrink**, the lock
/// and the stored-row read running inside the day's transaction.
#[test]
fn a_sync_on_postgres_records_and_holds_the_peak() {
    use bmlib::publications::fetchers::{
        FetchError, FetchOutcome, FetchRequest, FetchSink, Fetcher,
    };
    use bmlib::publications::models::{FetchedRecord, SourceDescriptor, SyncReport};
    use bmlib::publications::sync::{ledger_name, sync_source, SyncRequest};

    struct Delivers(usize);
    impl Fetcher for Delivers {
        fn fetch(
            &self,
            _: &FetchRequest,
            sink: &mut dyn FetchSink,
        ) -> Result<FetchOutcome, FetchError> {
            for i in 0..self.0 {
                sink.record(FetchedRecord::new(format!("Record {i}"), "pubmed"));
            }
            Ok(FetchOutcome {
                promised: Some(self.0 as i64),
                ..FetchOutcome::completed(self.0 as i64)
            })
        }
    }

    let Some(mut t) = TestDb::new() else { return };
    let db = t.db();
    ensure_schema(db).expect("schema");
    let day = chrono::NaiveDate::from_ymd_opt(2024, 6, 10).expect("date");
    // A keyed source (#793), so its ledger name is not its source's: the rows
    // are read and written under it on a real server too. Settle 90 keeps the
    // day unfinished, so it is offered again.
    let mut descriptor = SourceDescriptor::new("pubmed", "PubMed", "a stub")
        .with_settle_days(90)
        .expect("settle period");
    descriptor.ledger_param = Some("query".into());
    let configs = std::collections::BTreeMap::from([(
        "pubmed".to_string(),
        std::collections::BTreeMap::from([("query".to_string(), "aspirin".to_string())]),
    )]);
    let ledger = ledger_name(&descriptor, configs.get("pubmed")).expect("ledger");
    let request = SyncRequest {
        sources: vec!["pubmed".into()],
        date_from: day,
        date_to: day,
        recheck_days: 0,
        configs: &configs,
    };
    let now = chrono::DateTime::parse_from_rfc3339("2024-06-11T13:00:00Z")
        .expect("instant")
        .with_timezone(&chrono::Utc);

    let mut report = SyncReport::default();
    sync_source(
        db,
        &descriptor,
        &Delivers(4),
        &request,
        &|| now,
        &mut report,
    )
    .expect("first");
    sync_source(
        db,
        &descriptor,
        &Delivers(0),
        &request,
        &|| now,
        &mut report,
    )
    .expect("second");

    let row = fetch_one(
        db,
        "SELECT status, record_count, peak_count FROM download_days WHERE source = ?",
        &[bmlib::db::Value::Text(ledger.clone())],
    )
    .expect("select")
    .expect("a row");
    assert_eq!(row.get_str("status").expect("status"), "failed");
    assert_eq!(row.get_i64("record_count").expect("count"), 0);
    assert_eq!(row.get_i64("peak_count").expect("peak"), 4);
    assert_eq!(report.errors.len(), 1, "{:?}", report.errors);
}

/// **A day's close waits for the lock and then judges the row the holder
/// committed** (#447). Session B fetches the day while A, holding the day's
/// lock, records it completed at a peak of 100. B's close must wait, read A's
/// row, and keep its peak; a close that read the stored row before taking the
/// lock would judge no row and write a peak of 10 over A's.
#[test]
fn a_days_close_waits_for_the_lock_and_judges_what_the_holder_committed() {
    use bmlib::publications::fetchers::{
        FetchError, FetchOutcome, FetchRequest, FetchSink, Fetcher,
    };
    use bmlib::publications::models::{FetchedRecord, SourceDescriptor, SyncReport};
    use bmlib::publications::sync::{lock_day, sync_source, upsert_download_day, SyncRequest};

    /// Delivers its records once A holds the lock, so B's close is the one to wait.
    struct AfterTheLock(std::sync::Mutex<std::sync::mpsc::Receiver<()>>);
    impl Fetcher for AfterTheLock {
        fn fetch(
            &self,
            _: &FetchRequest,
            sink: &mut dyn FetchSink,
        ) -> Result<FetchOutcome, FetchError> {
            self.0
                .lock()
                .expect("lock")
                .recv()
                .expect("A holds the lock");
            for i in 0..10 {
                sink.record(FetchedRecord::new(format!("Record {i}"), "pubmed"));
            }
            Ok(FetchOutcome {
                promised: Some(10),
                ..FetchOutcome::completed(10)
            })
        }
    }

    let Some(mut t) = TestDb::new() else { return };
    ensure_schema(t.db()).expect("schema");
    let day = chrono::NaiveDate::from_ymd_opt(2024, 6, 10).expect("date");
    let now = chrono::DateTime::parse_from_rfc3339("2024-06-11T13:00:00Z")
        .expect("instant")
        .with_timezone(&chrono::Utc);
    let stamp = now.to_rfc3339_opts(chrono::SecondsFormat::Micros, false);

    let connect = t.connector();
    let (locked, wait_for_lock) = std::sync::mpsc::channel();
    let holder = std::thread::spawn(move || {
        let mut a = connect();
        let mut tx = a.begin().expect("begin");
        lock_day(&mut *tx, "pubmed", day).expect("A's lock");
        locked.send(()).expect("signal");
        // Long enough for B's close to be waiting on the lock.
        std::thread::sleep(std::time::Duration::from_millis(500));
        upsert_download_day(&mut *tx, "pubmed", day, "completed", 100, 100, &stamp)
            .expect("A's row");
        tx.commit().expect("A commits");
    });

    let configs = std::collections::BTreeMap::new();
    let request = SyncRequest {
        sources: vec!["pubmed".into()],
        date_from: day,
        date_to: day,
        recheck_days: 0,
        configs: &configs,
    };
    let mut report = SyncReport::default();
    sync_source(
        t.db(),
        &SourceDescriptor::new("pubmed", "PubMed", "a stub"),
        &AfterTheLock(std::sync::Mutex::new(wait_for_lock)),
        &request,
        &|| now,
        &mut report,
    )
    .expect("B");
    holder.join().expect("A");

    let row = fetch_one(
        t.db(),
        "SELECT status, record_count, peak_count FROM download_days WHERE source = 'pubmed'",
        &[],
    )
    .expect("select")
    .expect("a row");
    assert_eq!(row.get_str("status").expect("status"), "completed");
    assert_eq!(row.get_i64("record_count").expect("count"), 10);
    assert_eq!(
        row.get_i64("peak_count").expect("peak"),
        100,
        "A's peak is kept"
    );
    assert!(report.errors.is_empty(), "{:?}", report.errors);
    assert_eq!(
        report.notes,
        [
            "pubmed/2024-06-10: stored 10 record(s) where an earlier fetch stored 100; recording \
          the lower count, the day being already final"
        ]
    );
}
