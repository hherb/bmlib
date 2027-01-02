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

//! The verified model download, against a loopback server only.

#![cfg(all(feature = "model-download", feature = "http-ureq"))]

use bmlib::embed::{download_model_from, download_verified, verify_model, ModelError, ModelFile};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::Path;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime};

const CONTRACT: &str = include_str!("../../../tests/fixtures/model_download.json");
const MIB: usize = 1024 * 1024;

fn body() -> Vec<u8> {
    (0..3 * MIB).map(|i| (i % 256) as u8).collect() // 3 MiB
}

fn hex(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

struct Server {
    url: String,
    requests: Arc<AtomicUsize>,
}

/// Serve `payload` to every request; a `truncate`d one declares the full
/// length but sends half, then closes.
fn serve(payload: Vec<u8>, truncate: bool) -> Server {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/m.gguf", listener.local_addr().unwrap());
    let requests = Arc::new(AtomicUsize::new(0));
    let count = Arc::clone(&requests);
    let payload = Arc::new(payload);
    std::thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut stream) = stream else { break };
            let (count, payload) = (Arc::clone(&count), Arc::clone(&payload));
            // A thread per connection, so a second download can run while
            // the first is still streaming.
            std::thread::spawn(move || {
                let mut request = [0u8; 4096];
                let _ = stream.read(&mut request);
                count.fetch_add(1, Ordering::SeqCst);
                let sent = if truncate {
                    payload.len() / 2
                } else {
                    payload.len()
                };
                let head = format!(
                    "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                    payload.len()
                );
                let _ = stream.write_all(head.as_bytes());
                let _ = stream.write_all(&payload[..sent]);
            });
        }
    });
    Server { url, requests }
}

/// Answer every request with `status` and an empty body.
fn serve_status(status: u16) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/m.gguf", listener.local_addr().unwrap());
    std::thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut stream) = stream else { break };
            let mut request = [0u8; 4096];
            let _ = stream.read(&mut request);
            let head = format!(
                "HTTP/1.1 {status} Refused\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            );
            let _ = stream.write_all(head.as_bytes());
        }
    });
    url
}

fn model(expected: &[u8]) -> ModelFile {
    ModelFile {
        repo: "r",
        revision: "0000000000000000000000000000000000000000",
        file: "m.gguf",
        size: expected.len() as u64,
        sha256: Box::leak(hex(expected).into_boxed_str()),
    }
}

fn dir_is_empty(dir: &Path) -> bool {
    std::fs::read_dir(dir).unwrap().next().is_none()
}

/// `.m.gguf.<16 hex digits>.<id>.part`, which Python's names match too.
fn is_part_name(name: &str) -> bool {
    let hex = |b: u8| matches!(b, b'0'..=b'9' | b'a'..=b'f');
    name.strip_prefix(".m.gguf.")
        .and_then(|n| n.strip_suffix(".part"))
        .and_then(|n| n.split_once('.'))
        .is_some_and(|(sha, id)| {
            sha.len() == 16
                && sha.bytes().all(hex)
                && !id.is_empty()
                && id.bytes().all(|b| b == b'-' || hex(b))
        })
}

fn names(dir: &Path) -> Vec<String> {
    let mut names: Vec<String> = std::fs::read_dir(dir)
        .unwrap()
        .map(|e| e.unwrap().file_name().into_string().unwrap())
        .collect();
    names.sort();
    names
}

fn download(
    server: &Server,
    model: &ModelFile,
    dir: &Path,
) -> Result<std::path::PathBuf, ModelError> {
    download_model_from(&server.url, model, dir, &mut |_, _| true)
}

#[test]
fn download_fetches_and_verifies() {
    let server = serve(body(), false);
    let tmp = tempdir("fetches");
    let path = download(&server, &model(&body()), &tmp).unwrap();
    assert_eq!(path, tmp.join("m.gguf"));
    assert_eq!(std::fs::read(&path).unwrap(), body());
    assert_eq!(names(&tmp), ["m.gguf"]);
}

#[test]
fn final_path_is_absent_until_the_rename() {
    let server = serve(body(), false);
    let tmp = tempdir("atomic");
    let mut seen = Vec::new();
    download_model_from(&server.url, &model(&body()), &tmp, &mut |_, _| {
        seen.push(names(&tmp));
        true
    })
    .unwrap();
    for listing in &seen {
        let [temp] = listing.as_slice() else {
            panic!("{listing:?}")
        };
        assert!(is_part_name(temp), "{temp}");
    }
    assert_eq!(names(&tmp), ["m.gguf"]);
}

#[test]
fn a_concurrent_download_cannot_corrupt_the_file() {
    let server = serve(body(), false);
    let tmp = tempdir("concurrent");
    let m = model(&body());
    let mut started = false;
    // A second call runs to completion mid-way through the first.
    download_model_from(&server.url, &m, &tmp, &mut |_, _| {
        if !started {
            started = true;
            download(&server, &m, &tmp).unwrap();
        }
        true
    })
    .unwrap();
    assert_eq!(server.requests.load(Ordering::SeqCst), 2);
    assert_eq!(std::fs::read(tmp.join("m.gguf")).unwrap(), body());
    assert_eq!(names(&tmp), ["m.gguf"]);
}

#[test]
fn a_model_file_that_cannot_pin_is_refused() {
    let server = serve(body(), false);
    let tmp = tempdir("invalid");
    let mut escaping = model(&body());
    escaping.file = "../m.gguf";
    let mut branch = model(&body());
    branch.revision = "main";
    let mut upper = model(&body());
    upper.sha256 = "19227ACECDAEAD5B4272216BDA90C9025FA25C243F2ABFFE755CF89C7FC1B719";
    for (bad, field) in [(escaping, "file"), (branch, "revision"), (upper, "sha256")] {
        match download(&server, &bad, &tmp).unwrap_err() {
            ModelError::Invalid(m) => assert!(m.starts_with(field), "{m}"),
            other => panic!("{other:?}"),
        }
    }
    assert_eq!(server.requests.load(Ordering::SeqCst), 0);
    assert!(dir_is_empty(&tmp));
}

#[test]
fn download_skips_verified_file() {
    let server = serve(body(), false);
    let tmp = tempdir("skips");
    std::fs::write(tmp.join("m.gguf"), body()).unwrap();
    download(&server, &model(&body()), &tmp).unwrap();
    assert_eq!(server.requests.load(Ordering::SeqCst), 0);
}

#[test]
fn download_truncated_body_leaves_no_model() {
    let server = serve(body(), true);
    let tmp = tempdir("truncated");
    let err = download(&server, &model(&body()), &tmp).unwrap_err();
    // The connection closed short of Content-Length: the network's fault.
    assert!(matches!(err, ModelError::Transport(_)), "{err:?}");
    assert!(err.is_retryable());
    // Kept for the next attempt, under no final name.
    let [part] = names(&tmp).try_into().unwrap();
    assert!(is_part_name(&part), "{part}");
    let half = body().len() / 2;
    assert_eq!(std::fs::read(tmp.join(part)).unwrap(), body()[..half]);
}

#[test]
fn a_refused_request_is_a_status_error() {
    for (status, retryable) in [(404, false), (503, true)] {
        let url = serve_status(status);
        let tmp = tempdir(&format!("status-{status}"));
        let err = download_model_from(&url, &model(&body()), &tmp, &mut |_, _| true).unwrap_err();
        match &err {
            ModelError::Status { status: s, .. } => assert_eq!(*s, status),
            other => panic!("{other:?}"),
        }
        assert_eq!(err.is_retryable(), retryable);
        assert!(dir_is_empty(&tmp));
    }
}

#[test]
fn no_connection_is_a_transport_error() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/m.gguf", listener.local_addr().unwrap());
    drop(listener); // nothing listens on the port now
    let tmp = tempdir("refused");
    let err = download_model_from(&url, &model(&body()), &tmp, &mut |_, _| true).unwrap_err();
    assert!(matches!(err, ModelError::Transport(_)), "{err:?}");
    assert!(err.is_retryable());
    assert!(dir_is_empty(&tmp));
}

#[test]
fn download_short_body_with_matching_length_is_size_mismatch() {
    let full = body();
    let server = serve(full[..full.len() / 2].to_vec(), false);
    let tmp = tempdir("short");
    match download(&server, &model(&full), &tmp).unwrap_err() {
        ModelError::SizeMismatch { expected, actual } => {
            assert_eq!(
                (expected, actual),
                (full.len() as u64, full.len() as u64 / 2)
            );
        }
        other => panic!("{other:?}"),
    }
    assert!(dir_is_empty(&tmp));
}

#[test]
fn download_oversized_body_fails_early() {
    let server = serve(body(), false); // 3 MiB sent, 1 MiB expected
    let tmp = tempdir("oversized");
    let err = download(&server, &model(&body()[..MIB]), &tmp).unwrap_err();
    match err {
        ModelError::SizeMismatch { expected, actual } => {
            assert_eq!(expected, MIB as u64);
            assert!(actual > expected && actual < 3 * MIB as u64, "{actual}");
        }
        other => panic!("{other}"),
    }
    assert!(dir_is_empty(&tmp));
}

#[test]
fn download_wrong_bytes_is_checksum_error() {
    let server = serve(body(), false);
    let tmp = tempdir("checksum");
    let mut wrong = model(&body());
    wrong.sha256 = "0000000000000000000000000000000000000000000000000000000000000000";
    match download(&server, &wrong, &tmp).unwrap_err() {
        ModelError::ChecksumMismatch { expected, actual } => {
            assert_eq!(expected, wrong.sha256);
            assert_eq!(actual, hex(&body()));
        }
        other => panic!("{other}"),
    }
    assert!(dir_is_empty(&tmp));
}

#[test]
fn existing_mismatched_file_is_refetched() {
    let server = serve(body(), false);
    let tmp = tempdir("refetch");
    std::fs::write(tmp.join("m.gguf"), b"stale").unwrap();
    download(&server, &model(&body()), &tmp).unwrap();
    assert_eq!(server.requests.load(Ordering::SeqCst), 1);
    assert_eq!(std::fs::read(tmp.join("m.gguf")).unwrap(), body());
}

#[test]
fn existing_same_size_corrupt_file_is_refetched() {
    let server = serve(body(), false);
    let tmp = tempdir("corrupt");
    std::fs::write(tmp.join("m.gguf"), vec![0u8; body().len()]).unwrap();
    download(&server, &model(&body()), &tmp).unwrap();
    assert_eq!(server.requests.load(Ordering::SeqCst), 1);
    assert_eq!(std::fs::read(tmp.join("m.gguf")).unwrap(), body());
}

#[test]
fn mismatched_file_is_gone_even_when_the_refetch_fails() {
    let server = serve(body(), true);
    let tmp = tempdir("refetch-fails");
    std::fs::write(tmp.join("m.gguf"), vec![0u8; body().len()]).unwrap();
    assert!(download(&server, &model(&body()), &tmp).is_err());
    assert!(!tmp.join("m.gguf").exists());
}

#[test]
fn progress_reports_reach_size() {
    let server = serve(body(), false);
    let tmp = tempdir("progress");
    let mut seen: Vec<(u64, u64)> = Vec::new();
    let m = model(&body());
    download_model_from(&server.url, &m, &tmp, &mut |d, t| {
        seen.push((d, t));
        true
    })
    .unwrap();
    let size = body().len() as u64;
    assert_eq!(seen.last(), Some(&(size, size)));
    assert!(seen.windows(2).all(|w| w[0].0 <= w[1].0));
}

#[test]
fn panicking_progress_leaves_no_part_file() {
    let server = serve(body(), false);
    let tmp = tempdir("panic");
    let m = model(&body());
    let caught = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        let _ = download_model_from(&server.url, &m, &tmp, &mut |_, _| panic!("boom"));
    }));
    assert!(caught.is_err());
    assert!(dir_is_empty(&tmp));
}

#[test]
fn progress_false_cancels() {
    let server = serve(body(), false);
    let tmp = tempdir("cancel");
    let mut calls = 0;
    let err = download_model_from(&server.url, &model(&body()), &tmp, &mut |_, _| {
        calls += 1;
        false
    })
    .unwrap_err();
    assert!(matches!(err, ModelError::Cancelled), "{err:?}");
    assert_eq!(calls, 1);
    assert!(dir_is_empty(&tmp));
}

#[test]
fn verify_model_checksum_mismatch() {
    let tmp = tempdir("verify-sha");
    let zeros = vec![0u8; body().len()];
    std::fs::write(tmp.join("m.gguf"), &zeros).unwrap();
    match verify_model(&tmp.join("m.gguf"), &model(&body())).unwrap_err() {
        ModelError::ChecksumMismatch { actual, .. } => assert_eq!(actual, hex(&zeros)),
        other => panic!("{other}"),
    }
}

#[test]
fn verify_model_size_mismatch() {
    let tmp = tempdir("verify");
    std::fs::write(tmp.join("m.gguf"), b"x").unwrap();
    match verify_model(&tmp.join("m.gguf"), &model(&body())).unwrap_err() {
        ModelError::SizeMismatch { expected, actual } => {
            assert_eq!((expected, actual), (body().len() as u64, 1));
        }
        other => panic!("{other}"),
    }
}

/// A fresh empty directory under the system temp dir (no `tempfile` dependency).
fn tempdir(tag: &str) -> std::path::PathBuf {
    let dir = std::env::temp_dir().join(format!("bmlib-embed-{}-{tag}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn download_verified_fetches_a_non_huggingface_file() {
    const SHA_ABC: &str = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
    let server = serve(b"abc".to_vec(), false);
    let tmp = tempdir("verified");
    let path = download_verified(&server.url, "x.bin", 3, SHA_ABC, &tmp, &mut |_, _| true).unwrap();
    assert_eq!(path, tmp.join("x.bin"));
    assert_eq!(std::fs::read(&path).unwrap(), b"abc");

    let wrong = "0".repeat(64);
    let tmp = tempdir("verified-bad");
    let err = download_verified(&server.url, "x.bin", 3, &wrong, &tmp, &mut |_, _| true);
    assert!(
        matches!(err, Err(ModelError::ChecksumMismatch { .. })),
        "{err:?}"
    );
    assert!(!tmp.join("x.bin").exists());

    let err = download_verified(&server.url, "../x", 3, SHA_ABC, &tmp, &mut |_, _| true);
    assert!(matches!(err, Err(ModelError::Invalid(_))), "{err:?}");
}

/// Give `answers` in order, one per connection, and note each `Range` header.
fn serve_script(answers: Vec<Value>, file: Vec<u8>) -> (String, Arc<Mutex<Vec<Option<String>>>>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/m.gguf", listener.local_addr().unwrap());
    let ranges = Arc::new(Mutex::new(Vec::new()));
    let seen = Arc::clone(&ranges);
    std::thread::spawn(move || {
        let mut answers = answers.into_iter();
        for stream in listener.incoming() {
            let Ok(mut stream) = stream else { break };
            let mut request = [0u8; 4096];
            let n = stream.read(&mut request).unwrap_or(0);
            let request = String::from_utf8_lossy(&request[..n]).into_owned();
            seen.lock().unwrap().push(request.lines().find_map(|line| {
                let (name, value) = line.split_once(':')?;
                name.eq_ignore_ascii_case("range")
                    .then(|| value.trim().to_string())
            }));
            let answer = answers.next().unwrap_or_else(|| json!({"status": 500}));
            let status = answer["status"].as_u64().unwrap();
            if status != 200 && status != 206 {
                let head = format!(
                    "HTTP/1.1 {status} Refused\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                );
                let _ = stream.write_all(head.as_bytes());
                continue;
            }
            let start = answer["start"].as_u64().unwrap() as usize;
            let body = &file[start..];
            let mut head = format!(
                "HTTP/1.1 {status} Sent\r\nContent-Length: {}\r\nConnection: close\r\n",
                body.len()
            );
            if status == 206 {
                let total = file.len();
                head += &format!("Content-Range: bytes {start}-{}/{total}\r\n", total - 1);
            }
            head += "\r\n";
            let sent = answer["break_after"]
                .as_u64()
                .map_or(body.len(), |n| n as usize);
            let _ = stream.write_all(head.as_bytes());
            let _ = stream.write_all(&body[..sent]);
        }
    });
    (url, ranges)
}

#[test]
fn the_part_file_contract() {
    let contract: Value = serde_json::from_str(CONTRACT).unwrap();
    let length = contract["body_length"].as_u64().unwrap() as usize;
    let file: Vec<u8> = (0..length).map(|i| (i % 251) as u8).collect();
    let model = model(&file);
    let cases = contract["cases"].as_array().unwrap();
    assert!(!cases.is_empty());
    for case in cases {
        let name = case["name"].as_str().unwrap();
        let tmp = tempdir(name);
        let final_path = tmp.join("m.gguf");
        if case["final_is_verified"] == true {
            std::fs::write(&final_path, &file).unwrap();
        }
        for part in case["parts"].as_array().unwrap() {
            let part_name = part["name"].as_str().unwrap();
            let path = tmp.join(part_name.replace("{sha}", &model.sha256[..16]));
            let mut bytes = if part["good"] == true {
                file.clone()
            } else {
                Vec::new()
            };
            bytes.resize(part["bytes"].as_u64().unwrap() as usize, 0);
            std::fs::write(&path, bytes).unwrap();
            let age = Duration::from_secs(part["age_hours"].as_u64().unwrap() * 3600);
            let open = std::fs::File::options().write(true).open(&path).unwrap();
            open.set_modified(SystemTime::now() - age).unwrap();
        }
        let (url, ranges) = serve_script(case["answers"].as_array().unwrap().clone(), file.clone());

        let cancel = case["cancel"] == true;
        let outcome = match download_model_from(&url, &model, &tmp, &mut |_, _| !cancel) {
            Ok(path) => {
                assert!(std::fs::read(path).unwrap() == file, "{name}");
                "ok"
            }
            Err(ModelError::Transport(_)) => "transport",
            Err(ModelError::Status { .. }) => "status",
            Err(ModelError::Cancelled) => "cancelled",
            Err(other) => panic!("{name}: {other:?}"),
        };

        assert_eq!(case["outcome"], outcome, "{name}");
        assert_eq!(
            case["ranges"],
            json!(*ranges.lock().unwrap()),
            "{name}: the requests"
        );
        assert_eq!(final_path.exists(), outcome == "ok", "{name}");
        let mut left: Vec<u64> = names(&tmp)
            .iter()
            .filter(|n| *n != "m.gguf")
            .map(|n| std::fs::metadata(tmp.join(n)).unwrap().len())
            .collect();
        left.sort_unstable();
        assert_eq!(case["left_bytes"], json!(left), "{name}: what is left");
    }
}

#[test]
fn a_running_downloads_part_is_neither_taken_nor_removed() {
    let server = serve(body(), false);
    let tmp = tempdir("held");
    let m = model(&body());
    let mut checked = false;
    download_model_from(&server.url, &m, &tmp, &mut |_, _| {
        if !checked {
            checked = true;
            let [held] = names(&tmp).try_into().unwrap();
            download(&server, &m, &tmp).unwrap();
            // Both paths look: this one, and the one that finds the model verified.
            assert_eq!(names(&tmp), [held.as_str(), "m.gguf"]);
            download(&server, &m, &tmp).unwrap();
            assert_eq!(names(&tmp), [held.as_str(), "m.gguf"]);
        }
        true
    })
    .unwrap();
    assert!(checked);
    assert_eq!(names(&tmp), ["m.gguf"]);
}
