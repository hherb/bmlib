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

//! The shared library-module contract: canonical identifiers, installations
//! and folder names, from `tests/fixtures/library_cases.json` — the file
//! Python's `tests/test_library_contract.py` asserts against.

use bmlib::library::{
    find, find_digest, folder_name, folder_name_numbered, group, parse_record, render_record,
    sha256_hex, FileRef, Installation, Library, LibraryError, PaperIds, PaperInfo, Problem,
    RecordProblem, SourceKind, CORRUPT_SUFFIX, MAX_FOLDER_NAME_BYTES, MAX_RECORD_PROBE_BYTES,
};
use std::path::Path;

use serde_json::Value;

const FIXTURE: &str = include_str!("../../../tests/fixtures/library_cases.json");

fn section(name: &str) -> Vec<Value> {
    let root: Value = serde_json::from_str(FIXTURE).expect("fixture is JSON");
    root[name]
        .as_array()
        .unwrap_or_else(|| panic!("section {name}"))
        .clone()
}

fn opt(case: &Value, key: &str) -> Option<String> {
    case[key].as_str().map(str::to_owned)
}

/// The `field` of an identifier or installation error, to compare with the fixture.
fn error_field(err: &LibraryError) -> &'static str {
    match err {
        LibraryError::BadIdentifier { field, .. } | LibraryError::BadInstallation { field, .. } => {
            field
        }
        other => panic!("unexpected error {other}"),
    }
}

#[test]
fn canonical_ids_match_the_fixture() {
    for case in section("canonical_ids") {
        let got = PaperIds::canonical(
            case["pmid"].as_str(),
            case["doi"].as_str(),
            case["pmcid"].as_str(),
        );
        match case["error"].as_str() {
            Some(field) => {
                assert_eq!(error_field(&got.unwrap_err()), field, "{}", case["name"]);
            }
            None => {
                let ids = got.unwrap_or_else(|e| panic!("{}: {e}", case["name"]));
                let want = &case["expect"];
                assert_eq!(ids.pmid, opt(want, "pmid"), "{}", case["name"]);
                assert_eq!(ids.doi, opt(want, "doi"), "{}", case["name"]);
                assert_eq!(ids.pmcid, opt(want, "pmcid"), "{}", case["name"]);
            }
        }
    }
}

#[test]
fn installations_match_the_fixture() {
    for case in section("installations") {
        let got = Installation::new(
            case["app"].as_str().unwrap(),
            case["id"].as_str().unwrap(),
            case["label"].as_str().unwrap(),
        );
        match case["error"].as_str() {
            Some(field) => {
                assert_eq!(error_field(&got.unwrap_err()), field, "{}", case["name"]);
            }
            None => {
                let inst = got.unwrap_or_else(|e| panic!("{}: {e}", case["name"]));
                assert_eq!(inst.record_file_name(), case["expect"].as_str().unwrap());
            }
        }
    }
}

fn folder_cases() -> Vec<(Value, PaperInfo)> {
    section("folder_names")
        .into_iter()
        .map(|case| {
            let info = PaperInfo {
                ids: PaperIds {
                    pmid: opt(&case, "pmid"),
                    doi: opt(&case, "doi"),
                    pmcid: opt(&case, "pmcid"),
                },
                title: opt(&case, "title"),
                year: case["year"].as_i64().map(|y| y as i32),
                first_author: opt(&case, "first_author"),
            };
            (case, info)
        })
        .collect()
}

/// The case's name: numbered when it has an `n`, else the plain one.
fn plain_or_numbered(case: &Value, info: &PaperInfo) -> String {
    match case["n"].as_u64() {
        Some(n) => folder_name_numbered(info, n as u32),
        None => folder_name(info),
    }
}

#[test]
fn numbered_one_is_the_plain_name() {
    let (_, info) = folder_cases().remove(0);
    assert_eq!(folder_name_numbered(&info, 1), folder_name(&info));
}

#[test]
fn folder_names_match_the_fixture() {
    for (case, info) in folder_cases() {
        assert_eq!(
            plain_or_numbered(&case, &info),
            case["expect"].as_str().unwrap(),
            "{}",
            case["name"]
        );
    }
}

#[test]
fn folder_name_is_at_most_150_bytes() {
    assert_eq!(MAX_FOLDER_NAME_BYTES, 150);
    for (case, info) in folder_cases() {
        assert!(
            plain_or_numbered(&case, &info).len() <= MAX_FOLDER_NAME_BYTES,
            "{}",
            case["name"]
        );
    }
}

#[test]
fn source_kinds_round_trip() {
    for (kind, name, ext) in [
        (SourceKind::Pdf, "pdf", "pdf"),
        (SourceKind::Jats, "jats", "xml"),
        (SourceKind::Html, "html", "html"),
        (SourceKind::Markdown, "markdown", "md"),
        (SourceKind::Text, "text", "txt"),
    ] {
        assert_eq!(kind.as_str(), name);
        assert_eq!(kind.extension(), ext);
        assert_eq!(SourceKind::parse(name), Some(kind));
    }
    assert_eq!(SourceKind::parse("PDF"), None);
    assert_eq!(CORRUPT_SUFFIX, ".corrupt");
}

#[test]
fn merging_fills_gaps_and_names_conflicts() {
    let a = PaperIds::canonical(Some("1"), None, Some("PMC5")).unwrap();
    let b = PaperIds::canonical(Some("2"), Some("10.1/x"), Some("5")).unwrap();
    assert!(a.shares_any(&b));
    let (m, conflicts) = a.merged(&b);
    assert_eq!(m.pmid.as_deref(), Some("1"));
    assert_eq!(m.doi.as_deref(), Some("10.1/x"));
    assert_eq!(conflicts, vec!["pmid"]);
    assert!(!a.shares_any(&PaperIds::default()));
    assert!(PaperIds::default().is_empty());
}

#[test]
fn records_match_the_fixture() {
    for case in section("records") {
        let name = case["name"].as_str().unwrap();
        let got = parse_record(case["text"].as_str().unwrap());
        match (case["expect"].as_str().unwrap(), got) {
            ("ok", Ok(rec)) => {
                assert_eq!(
                    rec.files.len() as u64,
                    case["files"].as_u64().unwrap(),
                    "{name}"
                );
                assert_eq!(
                    render_record(&rec),
                    case["rendered"].as_str().unwrap(),
                    "{name}"
                );
            }
            ("newer", Err(RecordProblem::Newer(v))) => {
                assert_eq!(u64::from(v), case["version"].as_u64().unwrap(), "{name}");
            }
            ("unreadable", Err(RecordProblem::Unreadable(why))) => {
                assert!(!why.is_empty(), "{name}: a reason is given");
            }
            (want, got) => panic!("{name}: wanted {want}, got {got:?}"),
        }
    }
}

#[test]
fn render_then_parse_round_trips() {
    for case in section("records") {
        if case["expect"] == "ok" {
            let rec = parse_record(case["text"].as_str().unwrap()).unwrap();
            assert_eq!(parse_record(&render_record(&rec)).unwrap(), rec);
        }
    }
}

#[test]
fn open_matches_the_fixture() {
    for case in section("open") {
        let name = case["name"].as_str().unwrap();
        let base = std::env::temp_dir().join(format!("bmlib-open-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        let root = base.join("root");
        if let Some(entries) = case["entries"].as_array() {
            std::fs::create_dir_all(&root).unwrap();
            for e in entries {
                if let Some(d) = e["dir"].as_str() {
                    std::fs::create_dir_all(root.join(d)).unwrap();
                } else {
                    std::fs::write(
                        root.join(e["file"].as_str().unwrap()),
                        e["text"].as_str().unwrap(),
                    )
                    .unwrap();
                }
            }
        }
        let got = Library::open(&root);
        match (case["expect"].as_str().unwrap(), got) {
            ("created" | "opened", Ok(lib)) => {
                assert_eq!(lib.root(), root, "{name}");
                assert!(root.join("papers").is_dir(), "{name}: papers/");
                if let Some(want) = case["marker"].as_str() {
                    let text = std::fs::read_to_string(root.join("bmlib-library.json")).unwrap();
                    assert_eq!(text, want, "{name}");
                }
            }
            ("newer", Err(LibraryError::NewerLibrary { version })) => {
                assert_eq!(version, case["version"].as_u64().unwrap(), "{name}");
            }
            ("not_a_library", Err(LibraryError::NotALibrary { .. }))
            | ("unreachable", Err(LibraryError::Unreachable { .. })) => {}
            (want, got) => panic!("{name}: wanted {want}, got {got:?}"),
        }
        let _ = std::fs::remove_dir_all(&base);
    }
}

/// Build a fixture case's `entries` under `root` (a `file` with its parent
/// folders); `null` entries leave `root` missing.
fn build_entries(root: &Path, case: &Value) {
    let Some(entries) = case["entries"].as_array() else {
        return;
    };
    std::fs::create_dir_all(root).unwrap();
    for e in entries {
        if let Some(d) = e["dir"].as_str() {
            std::fs::create_dir_all(root.join(d)).unwrap();
        } else {
            let path = root.join(e["file"].as_str().unwrap());
            std::fs::create_dir_all(path.parent().unwrap()).unwrap();
            std::fs::write(path, e["text"].as_str().unwrap()).unwrap();
        }
    }
}

/// `root` itself for an empty `rel`, else the path below it.
fn below(root: &Path, rel: &str) -> std::path::PathBuf {
    if rel.is_empty() {
        root.to_owned()
    } else {
        root.join(rel)
    }
}

#[test]
fn open_in_matches_the_fixture() {
    for (i, case) in section("open_in").iter().enumerate() {
        let name = case["name"].as_str().unwrap();
        let base = std::env::temp_dir().join(format!("bmlib-open-in-{i}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        let root = base.join("root");
        build_entries(&root, case);
        let picked = below(&root, case["picked"].as_str().unwrap());
        let got = match case["op"].as_str().unwrap() {
            "open_in" => Library::open_in(&picked).map(|c| (c.library, Some(c.made))),
            "find_in" => Library::find_in(&picked).map(|library| (library, None)),
            other => panic!("{name}: unknown op {other}"),
        };
        let want = &case["expect"];
        match got {
            Ok((library, made)) => {
                assert!(want["error"].is_null(), "{name}: wanted {want}");
                let at = below(&root, want["library"].as_str().unwrap());
                assert_eq!(library.root(), at, "{name}");
                assert_eq!(made, want["made"].as_bool(), "{name}: made");
            }
            Err(err) => {
                let kind = match &err {
                    LibraryError::NotALibrary { reason, path } => {
                        if let Some(wanted) = want["reason"].as_str() {
                            assert_eq!(reason, wanted, "{name}");
                        }
                        if let Some(at) = want["at"].as_str() {
                            assert_eq!(path, &below(&root, at), "{name}: the folder named");
                        }
                        "not_a_library"
                    }
                    LibraryError::NewerLibrary { version } => {
                        assert_eq!(Some(*version), want["version"].as_u64(), "{name}");
                        "newer"
                    }
                    LibraryError::Unreachable { .. } => "unreachable",
                    LibraryError::Io { .. } => "io",
                    other => panic!("{name}: unexpected {other:?}"),
                };
                assert_eq!(Some(kind), want["error"].as_str(), "{name}: {err:?}");
            }
        }
        // What the call left on disk: a refusal and `find_in` make nothing.
        if let Some(after) = case["after"].as_array() {
            let after: Vec<&str> = after.iter().map(|p| p.as_str().unwrap()).collect();
            assert_eq!(tree(&root), after, "{name}: the tree afterwards");
        }
        let _ = std::fs::remove_dir_all(&base);
    }
}

/// A fresh folder for one test, and a record's JSON padded with spaces to
/// `len` bytes, written as `records/big.json` in it.
fn folder_with_padded_record(tag: &str, len: u64) -> std::path::PathBuf {
    let base = std::env::temp_dir().join(format!("bmlib-open-in-{tag}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&base);
    std::fs::create_dir_all(base.join("records")).unwrap();
    let mut text = r#"{"format": "bmlib-library-record", "version": 1}"#.to_owned();
    text.push_str(&" ".repeat(usize::try_from(len).unwrap() - text.len()));
    std::fs::write(base.join("records/big.json"), text).unwrap();
    base
}

#[test]
fn a_file_too_large_to_be_a_record_is_not_read() {
    // At the limit the record is read, and the folder is a paper's.
    let base = folder_with_padded_record("at-limit", MAX_RECORD_PROBE_BYTES);
    assert!(matches!(
        Library::open_in(&base),
        Err(LibraryError::NotALibrary { .. })
    ));
    let _ = std::fs::remove_dir_all(&base);
    // One byte more and it is some app's large file: not read, so no evidence.
    let base = folder_with_padded_record("past-limit", MAX_RECORD_PROBE_BYTES + 1);
    assert!(Library::open_in(&base).unwrap().made);
    let _ = std::fs::remove_dir_all(&base);
}

#[cfg(unix)]
#[test]
fn a_link_into_a_library_is_refused() {
    let base = std::env::temp_dir().join(format!("bmlib-open-in-link-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&base);
    let library = Library::open(&{
        std::fs::create_dir_all(base.join("lib")).unwrap();
        base.join("lib")
    })
    .unwrap();
    let link = base.join("link");
    std::os::unix::fs::symlink(library.root().join("papers"), &link).unwrap();
    assert!(matches!(
        Library::open_in(&link),
        Err(LibraryError::NotALibrary { .. })
    ));
    assert_eq!(
        tree(&base.join("lib")),
        ["bmlib-library.json", "papers/"],
        "nothing is made through the link"
    );
    let _ = std::fs::remove_dir_all(&base);
}

/// The sample library copied to a fresh temporary directory (nothing writes into the fixture).
/// Returns the base directory to remove and the opened library.
fn sample_library(tag: &str) -> (std::path::PathBuf, Library) {
    fn copy(from: &std::path::Path, to: &std::path::Path) {
        std::fs::create_dir_all(to).unwrap();
        for entry in std::fs::read_dir(from).unwrap() {
            let entry = entry.unwrap();
            let target = to.join(entry.file_name());
            if entry.file_type().unwrap().is_dir() {
                copy(&entry.path(), &target);
            } else {
                std::fs::copy(entry.path(), target).unwrap();
            }
        }
    }
    let base = std::env::temp_dir().join(format!("bmlib-sample-{tag}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&base);
    let root = base.join("sample");
    copy(
        &std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/fixtures/library/sample"),
        &root,
    );
    let lib = Library::open(&root).unwrap();
    (base, lib)
}

fn id_value(ids: &PaperIds) -> Value {
    serde_json::json!({"pmid": ids.pmid, "doi": ids.doi, "pmcid": ids.pmcid})
}

/// A scan problem as the fixture writes it, its `reason` included.
fn problem_json(p: &Problem) -> Value {
    use serde_json::json;
    match p {
        Problem::UnreadableRecord {
            folder,
            file,
            reason,
        } => json!({"kind": "unreadable_record", "folder": folder, "file": file, "reason": reason}),
        Problem::UnreadableFolder { folder, reason } => {
            json!({"kind": "unreadable_folder", "folder": folder, "reason": reason})
        }
        Problem::LeftoverTemp { folder, name } => {
            json!({"kind": "leftover_temp", "folder": folder, "name": name})
        }
        Problem::RecordNotDownloaded { folder, file } => {
            json!({"kind": "record_not_downloaded", "folder": folder, "file": file})
        }
        Problem::ConflictingIds { folder, field } => {
            json!({"kind": "conflicting_ids", "folder": folder, "field": field})
        }
        Problem::BidiControl {
            folder,
            file,
            field,
        } => json!({"kind": "bidi_control", "folder": folder, "file": file, "field": field}),
        Problem::NewerRecord {
            folder,
            file,
            version,
        } => json!({"kind": "newer_record", "folder": folder, "file": file, "version": version}),
        Problem::MisnamedRecord { folder, file } => {
            json!({"kind": "misnamed_record", "folder": folder, "file": file})
        }
        Problem::UnrecordedFile { folder, name } => {
            json!({"kind": "unrecorded_file", "folder": folder, "name": name})
        }
        Problem::StrayEntry { name } => json!({"kind": "stray_entry", "name": name}),
        Problem::BadFolderName { folder } => json!({"kind": "bad_folder_name", "folder": folder}),
        Problem::UndecodableName { folder, name } => {
            json!({"kind": "undecodable_name", "folder": folder, "name": name})
        }
        Problem::SpecialFile { folder, name } => {
            json!({"kind": "special_file", "folder": folder, "name": name})
        }
        Problem::StrayFolder { folder, name } => {
            json!({"kind": "stray_folder", "folder": folder, "name": name})
        }
    }
}

#[test]
fn scan_matches_the_fixture() {
    let (base, lib) = sample_library("scan");
    let scan = lib.scan().unwrap();
    let want = &section("scan")[0]["expect"];
    let folders: Vec<Value> = scan
        .folders
        .iter()
        .map(|f| {
            let used_by: serde_json::Map<String, Value> = f
                .records
                .iter()
                .flat_map(|r| r.files.iter())
                .map(|e| {
                    let who: Vec<String> = f
                        .used_by(&e.sha256)
                        .iter()
                        .map(|i| format!("{}-{}", i.app, i.id))
                        .collect();
                    (e.sha256.clone(), serde_json::json!(who))
                })
                .collect();
            serde_json::json!({
                "folder": f.folder,
                "ids": id_value(&f.ids()),
                "records": f.records.iter().map(|r| serde_json::json!({
                    "app": r.installation.app,
                    "id": r.installation.id,
                    "files": r.files.iter().map(|e| e.name.clone()).collect::<Vec<_>>(),
                })).collect::<Vec<_>>(),
                "files_on_disk": f.files_on_disk,
                "used_by": used_by,
            })
        })
        .collect();
    assert_eq!(Value::Array(folders), want["folders"]);
    let problems: Vec<Value> = scan
        .problems
        .iter()
        .map(|p| {
            let mut v = problem_json(p);
            if let Some(reason) = v.as_object_mut().unwrap().remove("reason") {
                assert!(!reason.as_str().unwrap().is_empty());
            }
            v
        })
        .collect();
    assert_eq!(Value::Array(problems), want["problems"]);
    let _ = std::fs::remove_dir_all(base);
}

#[test]
fn find_matches_the_fixture() {
    let (base, lib) = sample_library("find");
    let scan = lib.scan().unwrap();
    for case in section("find") {
        let ids = PaperIds::canonical(
            case["pmid"].as_str(),
            case["doi"].as_str(),
            case["pmcid"].as_str(),
        )
        .unwrap();
        let got: Vec<&str> = find(&scan, &ids)
            .iter()
            .map(|f| f.folder.as_str())
            .collect();
        let want: Vec<&str> = case["expect"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap())
            .collect();
        assert_eq!(got, want, "{}", case["name"]);
    }
    let _ = std::fs::remove_dir_all(base);
}

#[test]
fn find_digest_matches_the_fixture() {
    let (base, lib) = sample_library("find-digest");
    let scan = lib.scan().unwrap();
    for case in section("find_digest") {
        let sha = case["sha256"].as_str().unwrap();
        let got = find_digest(&scan, sha, None);
        let want = case["expect"].as_object().map(|w| FileRef {
            folder: w["folder"].as_str().unwrap().to_owned(),
            name: w["name"].as_str().unwrap().to_owned(),
            sha256: sha.to_owned(),
            kind: SourceKind::parse(w["kind"].as_str().unwrap()).unwrap(),
        });
        assert_eq!(got, want, "{}", case["name"]);
    }
    let _ = std::fs::remove_dir_all(base);
}

#[test]
fn group_matches_the_fixture() {
    let (base, lib) = sample_library("group");
    let scan = lib.scan().unwrap();
    for case in section("group") {
        let got: Value = serde_json::json!(group(&scan));
        assert_eq!(got, case["expect"], "{}", case["name"]);
    }
    let _ = std::fs::remove_dir_all(base);
}

#[test]
fn read_matches_the_fixture() {
    let (base, lib) = sample_library("read");
    for case in section("read") {
        let f = &case["file"];
        let file = FileRef {
            folder: f["folder"].as_str().unwrap().to_owned(),
            name: f["name"].as_str().unwrap().to_owned(),
            sha256: f["sha256"].as_str().unwrap().to_owned(),
            kind: SourceKind::parse(f["kind"].as_str().unwrap()).unwrap(),
        };
        let name = &case["name"];
        match (case["expect"].as_str().unwrap(), lib.read(&file)) {
            ("ok", Ok(bytes)) => {
                assert_eq!(sha256_hex(&bytes), case["bytes_sha256"], "{name}");
            }
            (
                "digest_mismatch",
                Err(LibraryError::DigestMismatch {
                    expected, found, ..
                }),
            ) => {
                assert_eq!(expected, case["expected"].as_str().unwrap(), "{name}");
                assert_eq!(found, case["found"].as_str().unwrap(), "{name}");
            }
            ("not_downloaded", Err(LibraryError::NotDownloaded { .. }))
            | ("missing", Err(LibraryError::Missing { .. }))
            | ("bad_name", Err(LibraryError::BadName { .. })) => {}
            (want, got) => panic!("{name}: wanted {want}, got {got:?}"),
        }
    }
    let _ = std::fs::remove_dir_all(base);
}

/// Every file and folder under `root` (folders with a trailing slash), sorted.
fn tree(root: &std::path::Path) -> Vec<String> {
    fn walk(root: &std::path::Path, dir: &std::path::Path, out: &mut Vec<String>) {
        for entry in std::fs::read_dir(dir).unwrap() {
            let path = entry.unwrap().path();
            let rel = path
                .strip_prefix(root)
                .unwrap()
                .to_string_lossy()
                .replace('\\', "/");
            if path.is_dir() {
                out.push(format!("{rel}/"));
                walk(root, &path, out);
            } else {
                out.push(rel);
            }
        }
    }
    let mut out = Vec::new();
    walk(root, root, &mut out);
    out.sort();
    out
}

fn paper_info(p: &Value) -> PaperInfo {
    PaperInfo {
        ids: PaperIds::canonical(p["pmid"].as_str(), p["doi"].as_str(), p["pmcid"].as_str())
            .unwrap(),
        title: opt(p, "title"),
        year: p["year"].as_i64().map(|y| y as i32),
        first_author: opt(p, "first_author"),
    }
}

fn installation(step: &Value) -> Installation {
    Installation::new(
        step["app"].as_str().unwrap(),
        step["id"].as_str().unwrap(),
        "Test Mac",
    )
    .unwrap()
}

/// `YYYY-MM-DDTHH:MM:SSZ`.
fn is_saved_at(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() == 20
        && b[19] == b'Z'
        && [4, 7].iter().all(|&i| b[i] == b'-')
        && b[10] == b'T'
        && [13, 16].iter().all(|&i| b[i] == b':')
        && b.iter()
            .enumerate()
            .all(|(i, c)| [4, 7, 10, 13, 16, 19].contains(&i) || c.is_ascii_digit())
}

/// `got`'s value, or, when `step` expects an error, the check that it is that one.
/// An `io` error names its `path` relative to the library `root`; its reason is
/// not compared.
fn refused<T>(name: &str, step: &Value, root: &Path, got: Result<T, LibraryError>) -> Option<T> {
    let want = &step["expect"];
    if !want.is_object() {
        return Some(got.unwrap_or_else(|e| panic!("{name}: {e}")));
    }
    let got = match got {
        Err(LibraryError::ForeignJats {
            folder,
            name: file,
            field,
            theirs,
            ours,
        }) => serde_json::json!({
            "error": "foreign_jats", "folder": folder, "name": file, "field": field,
            "theirs": theirs, "ours": ours,
        }),
        Err(LibraryError::FileClash { folder, name: file }) => {
            serde_json::json!({"error": "file_clash", "folder": folder, "name": file})
        }
        Err(LibraryError::BadName { name: refused }) => {
            serde_json::json!({"error": "bad_name", "name": refused})
        }
        Err(LibraryError::NewerRecord {
            folder,
            file,
            version,
        }) => {
            serde_json::json!({"error": "newer_record", "folder": folder, "file": file, "version": version})
        }
        Err(LibraryError::Io { path, .. }) => {
            let rel = path.strip_prefix(root).unwrap_or(&path);
            serde_json::json!({"error": "io", "path": rel.to_string_lossy().replace('\\', "/")})
        }
        Err(e) => panic!("{name}: {e}"),
        Ok(_) => panic!("{name}: not refused"),
    };
    assert_eq!(&got, want, "{name}");
    None
}

#[test]
fn save_scenarios_match_the_fixture() {
    for case in section("save_scenarios") {
        let name = case["name"].as_str().unwrap();
        let base = std::env::temp_dir().join(format!(
            "bmlib-save-{}-{}",
            std::process::id(),
            name.replace(|c: char| !c.is_ascii_alphanumeric(), "_")
        ));
        let _ = std::fs::remove_dir_all(&base);
        std::fs::create_dir_all(&base).unwrap();
        let lib = Library::open(&base).unwrap();
        let mut saved: Vec<Option<FileRef>> = Vec::new();
        for step in case["steps"].as_array().unwrap() {
            let of = |s: &Value| saved[s["of"].as_u64().unwrap() as usize].clone().unwrap();
            let mut made = None;
            match step["op"].as_str().unwrap() {
                "save" => {
                    made = refused(
                        name,
                        step,
                        lib.root(),
                        lib.save(
                            &installation(step),
                            &paper_info(&step["paper"]),
                            step["text"].as_str().unwrap().as_bytes(),
                            SourceKind::parse(step["kind"].as_str().unwrap()).unwrap(),
                            step["origin"].as_str().unwrap(),
                        ),
                    );
                }
                "plant" => {
                    let path = base.join(step["path"].as_str().unwrap());
                    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
                    std::fs::write(path, step["text"].as_str().unwrap()).unwrap();
                }
                "scan" => {
                    let scan = lib.scan().unwrap();
                    let folders: Vec<&str> =
                        scan.folders.iter().map(|f| f.folder.as_str()).collect();
                    assert_eq!(
                        serde_json::json!(folders),
                        step["expect"]["folders"],
                        "{name}"
                    );
                    let problems: Vec<Value> = scan.problems.iter().map(problem_json).collect();
                    assert_eq!(Value::Array(problems), step["expect"]["problems"], "{name}");
                }
                "release" => lib.release(&installation(step), &of(step)).unwrap(),
                "record_use" => {
                    let got =
                        lib.record_use(&installation(step), &paper_info(&step["paper"]), &of(step));
                    refused(name, step, lib.root(), got);
                }
                "remove_file" => {
                    let got = lib.remove_file(&of(step));
                    if step["expect"] == "missing" {
                        assert!(matches!(got, Err(LibraryError::Missing { .. })), "{name}");
                    } else {
                        got.unwrap();
                    }
                }
                "remove_folder" => {
                    let got = lib.remove_folder(step["folder"].as_str().unwrap());
                    if step["expect"] == "bad_name" {
                        assert!(matches!(got, Err(LibraryError::BadName { .. })), "{name}");
                    } else if step["expect"] == "missing" {
                        assert!(matches!(got, Err(LibraryError::Missing { .. })), "{name}");
                    } else {
                        got.unwrap();
                    }
                }
                "read" => assert!(
                    matches!(lib.read(&of(step)), Err(LibraryError::Missing { .. })),
                    "{name}"
                ),
                "used_by" => {
                    let file = of(step);
                    let scan = lib.scan().unwrap();
                    let mut users: Vec<String> = scan
                        .folders
                        .iter()
                        .filter(|f| f.folder == file.folder)
                        .flat_map(|f| f.used_by(&file.sha256))
                        .map(|i| format!("{}-{}", i.app, i.id))
                        .collect();
                    users.sort();
                    assert_eq!(serde_json::json!(users), step["expect"], "{name}");
                }
                "find_digest" => {
                    let kind = step["kind"].as_str().map(|k| SourceKind::parse(k).unwrap());
                    let want = step["expect"]
                        .as_u64()
                        .map(|i| saved[i as usize].clone().unwrap());
                    let got = find_digest(&lib.scan().unwrap(), &of(step).sha256, kind);
                    assert_eq!(got, want, "{name}");
                }
                other => panic!("unknown step {other}"),
            }
            saved.push(made);
        }
        let want = &case["expect"];
        assert_eq!(serde_json::json!(tree(&base)), want["paths"], "{name}");
        for (rel, record) in want["records"].as_object().unwrap() {
            let mut got: Value =
                serde_json::from_str(&std::fs::read_to_string(base.join(rel)).unwrap()).unwrap();
            for entry in got["files"].as_array_mut().unwrap() {
                let at = entry.as_object_mut().unwrap().remove("saved_at").unwrap();
                assert!(is_saved_at(at.as_str().unwrap()), "{name}: {at}");
            }
            assert_eq!(&got, record, "{name}: {rel}");
        }
        let _ = std::fs::remove_dir_all(&base);
    }
}

#[test]
fn component_matches_the_fixture() {
    // A folder the bad names could reach on Windows (`x.` is `x` there, `...` is
    // `papers` itself) is planted; no bad name may remove or read anything.
    let base = std::env::temp_dir().join(format!("bmlib-component-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&base);
    std::fs::create_dir_all(&base).unwrap();
    let lib = Library::open(&base).unwrap();
    std::fs::create_dir_all(base.join("papers/x")).unwrap();
    std::fs::write(base.join("papers/x/keep"), "planted").unwrap();
    let before = tree(&base);
    for case in section("component") {
        let (name, value) = (&case["name"], case["value"].as_str().unwrap());
        let file = FileRef {
            folder: value.to_owned(),
            name: "keep".to_owned(),
            sha256: sha256_hex(b"planted"),
            kind: SourceKind::Text,
        };
        let got = (lib.remove_folder(value), lib.read(&file).map(|_| ()));
        match case["expect"].as_str().unwrap() {
            "bad_name" => assert!(
                matches!(
                    got,
                    (
                        Err(LibraryError::BadName { .. }),
                        Err(LibraryError::BadName { .. })
                    )
                ),
                "{name}: {got:?}"
            ),
            _ => assert!(
                matches!(
                    got,
                    (
                        Err(LibraryError::Missing { .. }),
                        Err(LibraryError::Missing { .. })
                    )
                ),
                "{name}: {got:?}"
            ),
        }
    }
    assert_eq!(tree(&base), before);
    let _ = std::fs::remove_dir_all(&base);
}

/// Every entry under `dir` with its bytes (`None` for a folder).
#[cfg(unix)]
fn outside(dir: &std::path::Path) -> std::collections::BTreeMap<String, Option<Vec<u8>>> {
    let mut out = std::collections::BTreeMap::new();
    for rel in tree(dir) {
        let bytes = (!rel.ends_with('/')).then(|| std::fs::read(dir.join(&rel)).unwrap());
        out.insert(rel, bytes);
    }
    out
}

/// One paper is saved, then one of its entries is replaced by a FIFO, or moved
/// outside the library and linked back to (same bytes, so only the link is
/// refused, #761), or a link to a folder outside (#778) or a real folder holding
/// a file (#855) is planted at a name that was free. Unix only: Windows needs
/// Developer Mode for a link and has no FIFOs.
#[cfg(unix)]
#[test]
fn special_entries_match_the_fixture() {
    for case in section("special_entries") {
        let name = case["name"].as_str().unwrap();
        let base = std::env::temp_dir().join(format!(
            "bmlib-special-{}-{}",
            std::process::id(),
            name.replace(|c: char| !c.is_ascii_alphanumeric(), "_")
        ));
        let _ = std::fs::remove_dir_all(&base);
        let (root, out) = (base.join("lib"), base.join("outside"));
        std::fs::create_dir_all(&root).unwrap();
        std::fs::create_dir_all(&out).unwrap();
        let lib = Library::open(&root).unwrap();
        let who = Installation::new("studyanalyzer", "aaaa", "Test Mac").unwrap();
        let other = Installation::new("medicalfactchecker", "bbbb", "Test Mac").unwrap();
        let paper = paper_info(&serde_json::json!(
            {"pmid": "111", "year": 2024, "first_author": "Smith", "title": "Metformin"}
        ));
        let save = || lib.save(&who, &paper, b"pdf bytes one", SourceKind::Pdf, "unit test");
        let file = save().unwrap();
        let target = root.join(case["replace"].as_str().unwrap());
        if case["with"] == "linked_folder" || case["with"] == "linked_folder_instead" {
            if case["with"] == "linked_folder" {
                assert!(!target.exists(), "{name}");
            } else {
                std::fs::remove_file(&target).unwrap();
            }
            std::os::unix::fs::symlink(&out, &target).unwrap();
        } else if case["with"] == "symlink" || case["with"] == "dangling_symlink" {
            let moved = out.join(target.file_name().unwrap());
            std::fs::rename(&target, &moved).unwrap();
            std::os::unix::fs::symlink(&moved, &target).unwrap();
            if case["with"] == "dangling_symlink" {
                std::fs::remove_dir_all(&moved).unwrap();
            }
        } else if case["with"] == "folder" || case["with"] == "folder_instead" {
            if case["with"] == "folder" {
                assert!(!target.exists(), "{name}");
            } else {
                std::fs::remove_file(&target).unwrap();
            }
            std::fs::create_dir(&target).unwrap();
            std::fs::write(target.join("inner.json"), b"{}").unwrap();
        } else if case["with"] == "several" {
            // Five problems of four kinds, named so byte order is not the scan's order (#857).
            std::fs::create_dir(target.join("records/sub")).unwrap();
            std::fs::write(
                target.join(".notes.txt.0123456789abcdef0123456789abcdef.tmp"),
                b"half",
            )
            .unwrap();
            std::fs::create_dir(target.join("zz")).unwrap();
            let made = std::process::Command::new("mkfifo")
                .arg(target.join("yy"))
                .status()
                .unwrap();
            assert!(made.success(), "{name}: mkfifo");
            std::fs::write(target.join("aa"), b"mine").unwrap();
        } else if case["with"] == "file" {
            std::fs::remove_dir_all(&target).unwrap();
            std::fs::write(&target, b"not a folder").unwrap();
        } else {
            assert_eq!(case["with"], "fifo", "{name}");
            std::fs::remove_file(&target).unwrap();
            let made = std::process::Command::new("mkfifo")
                .arg(&target)
                .status()
                .unwrap();
            assert!(made.success(), "{name}: mkfifo");
        }
        let before = outside(&out);
        let want = &case["expect"];
        // A key no runner reads would check nothing.
        for key in want.as_object().unwrap().keys() {
            assert!(
                [
                    "error",
                    "reason",
                    "folder",
                    "folders",
                    "problems",
                    "files_on_disk"
                ]
                .contains(&key.as_str()),
                "{name}: unknown expectation {key}"
            );
        }
        let got: Result<Option<String>, LibraryError> = match case["op"].as_str().unwrap() {
            "scan" => {
                let scan = lib.scan().unwrap();
                let folders: Vec<&str> = scan.folders.iter().map(|f| f.folder.as_str()).collect();
                assert_eq!(serde_json::json!(folders), want["folders"], "{name}");
                let problems: Vec<Value> = scan.problems.iter().map(problem_json).collect();
                assert_eq!(Value::Array(problems), want["problems"], "{name}");
                if !want["files_on_disk"].is_null() {
                    let on_disk: Vec<Vec<String>> = scan
                        .folders
                        .iter()
                        .map(|f| f.files_on_disk.clone())
                        .collect();
                    assert_eq!(serde_json::json!(on_disk), want["files_on_disk"], "{name}");
                }
                Ok(None)
            }
            "read" => lib.read(&file).map(|_| None),
            "record_use" => lib.record_use(&other, &paper, &file).map(|()| None),
            "save" => save().map(|f| Some(f.folder)),
            "release" => lib.release(&who, &file).map(|()| None),
            "remove_file" => lib.remove_file(&file).map(|()| None),
            "remove_folder" => lib.remove_folder(&file.folder).map(|()| None),
            "open" => Library::open(&root).map(|_| None),
            other => panic!("unknown op {other}"),
        };
        match (want["error"].as_str(), got) {
            (Some("io"), Err(LibraryError::Io { reason, .. })) => {
                if let Some(exact) = want["reason"].as_str() {
                    assert_eq!(reason, exact, "{name}");
                }
            }
            (Some("missing"), Err(LibraryError::Missing { .. })) => {}
            (None, Ok(folder)) => assert_eq!(folder.as_deref(), want["folder"].as_str(), "{name}"),
            (_, got) => panic!("{name}: got {got:?}"),
        }
        assert_eq!(outside(&out), before, "{name}");
        let planted = case["with"] == "folder" || case["with"] == "folder_instead";
        if planted && case["op"] != "remove_folder" {
            assert_eq!(
                std::fs::read(target.join("inner.json")).unwrap(),
                b"{}",
                "{name}"
            );
        }
        let removing = case["op"] == "remove_file" || case["op"] == "remove_folder";
        if removing && case["expect"].get("error").is_none() {
            assert!(std::fs::symlink_metadata(&target).is_err(), "{name}");
        }
        let _ = std::fs::remove_dir_all(&base);
    }
}
