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

"""Tests for the verified model download, against a loopback server only."""

from __future__ import annotations

import dataclasses
import hashlib
import http.client
import json
import logging
import os
import pickle
import re
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

import bmlib.embed._parts as parts_module
import bmlib.embed.model as model_module
from bmlib.embed import (
    ARCTIC_EMBED_L_V2_F16,
    ChecksumMismatchError,
    DownloadCancelled,
    ModelDownloadError,
    ModelFile,
    ModelStatusError,
    ModelTransportError,
    ModelVerificationError,
    SizeMismatchError,
    download_model,
    verify_model,
)

BODY = bytes(range(256)) * (3 * 1024 * 4)  # 3 MiB
CONTRACT = json.loads((Path(__file__).parent / "fixtures" / "model_download.json").read_text())
CONTRACT_BODY = (bytes(range(251)) * (CONTRACT["body_length"] // 251 + 1))[
    : CONTRACT["body_length"]
]
PART_NAME = r"\.m\.gguf\.[0-9a-f]{16}\.[0-9a-f-]+\.part"


class _Server(ThreadingHTTPServer):
    body = BODY
    truncate = False
    status = 200
    requests = 0


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        server = self.server
        assert isinstance(server, _Server)
        server.requests += 1
        if server.status != 200:
            self.send_response(server.status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(server.body)))
        self.end_headers()
        self.wfile.write(server.body[: len(server.body) // 2] if server.truncate else server.body)
        self.close_connection = True

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[_Server]:
    srv = _Server(("127.0.0.1", 0), _Handler)
    # The default poll of 0.5 s is what each test would wait for at its shutdown.
    thread = threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _model(server: _Server, body: bytes = BODY) -> ModelFile:
    class _Local(ModelFile):
        def url(self) -> str:
            return f"http://127.0.0.1:{server.server_address[1]}/m.gguf"

    return _Local(
        repo="r",
        revision="0" * 40,
        file="m.gguf",
        size=len(body),
        sha256=hashlib.sha256(body).hexdigest(),
    )


def test_download_fetches_and_verifies(server: _Server, tmp_path: Path) -> None:
    path = download_model(_model(server), tmp_path)
    assert path == tmp_path / "m.gguf" and path.read_bytes() == BODY
    assert [p.name for p in tmp_path.iterdir()] == ["m.gguf"]


def test_final_path_is_absent_until_the_rename(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, bool]] = []
    real_replace = os.replace

    def replace(src: Path, dst: Path) -> None:
        seen.append((Path(src).name, Path(dst).exists()))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    download_model(_model(server), tmp_path)
    [(temp, final_existed)] = seen
    assert re.fullmatch(PART_NAME, temp)
    assert not final_existed


def test_a_concurrent_download_cannot_corrupt_the_file(server: _Server, tmp_path: Path) -> None:
    model = _model(server)
    nested: list[Path] = []

    def start_another(done: int, total: int) -> None:
        if not nested:  # a second call runs to completion mid-way through the first
            nested.append(download_model(model, tmp_path))

    download_model(model, tmp_path, start_another)
    assert server.requests == 2
    assert (tmp_path / "m.gguf").read_bytes() == BODY
    assert [p.name for p in tmp_path.iterdir()] == ["m.gguf"]


def test_download_skips_verified_file(server: _Server, tmp_path: Path) -> None:
    (tmp_path / "m.gguf").write_bytes(BODY)
    download_model(_model(server), tmp_path)
    assert server.requests == 0


def test_download_truncated_body_leaves_no_model(server: _Server, tmp_path: Path) -> None:
    server.truncate = True  # the connection closes short of Content-Length
    with pytest.raises(ModelTransportError, match="broke off") as info:
        download_model(_model(server), tmp_path)
    assert info.value.retryable
    [part] = tmp_path.iterdir()  # kept for the next attempt, under no final name
    assert re.fullmatch(PART_NAME, part.name) and part.read_bytes() == BODY[: len(BODY) // 2]


def test_download_short_body_with_matching_length_is_size_mismatch(
    server: _Server, tmp_path: Path
) -> None:
    server.body = BODY[: len(BODY) // 2]
    with pytest.raises(SizeMismatchError) as info:
        download_model(_model(server, BODY), tmp_path)
    assert (info.value.expected, info.value.actual) == (len(BODY), len(BODY) // 2)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("status", "retryable"), [(404, False), (503, True)])
def test_a_refused_request_is_a_status_error(
    server: _Server, tmp_path: Path, status: int, retryable: bool
) -> None:
    server.status = status
    with pytest.raises(ModelStatusError) as info:
        download_model(_model(server), tmp_path)
    assert (info.value.status, info.value.retryable) == (status, retryable)
    assert isinstance(info.value, OSError)
    assert list(tmp_path.iterdir()) == []


def test_no_connection_is_a_transport_error(server: _Server, tmp_path: Path) -> None:
    model = _model(server)
    server.shutdown()
    server.server_close()  # nothing listens on the port now
    with pytest.raises(ModelTransportError) as info:
        download_model(model, tmp_path)
    assert info.value.retryable and isinstance(info.value.__cause__, OSError)
    assert list(tmp_path.iterdir()) == []


def test_a_read_failure_mid_body_is_a_transport_error(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reset(self: http.client.HTTPResponse, amt: int | None = None) -> bytes:
        raise ConnectionResetError(54, "Connection reset by peer")

    monkeypatch.setattr(http.client.HTTPResponse, "read", reset)
    with pytest.raises(ModelTransportError) as info:
        download_model(_model(server), tmp_path)
    assert isinstance(info.value.__cause__, ConnectionResetError)
    assert list(tmp_path.iterdir()) == []


def test_a_file_system_failure_is_not_a_download_error(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(fd: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError, match="No space") as info:
        download_model(_model(server), tmp_path)
    assert not isinstance(info.value, ModelDownloadError)
    assert list(tmp_path.iterdir()) == []


def test_download_oversized_body_fails_early(server: _Server, tmp_path: Path) -> None:
    model = _model(server, BODY[: 1024 * 1024])  # server sends 3 MiB, 1 MiB expected
    with pytest.raises(SizeMismatchError) as info:
        download_model(model, tmp_path)
    assert info.value.what == "size"
    assert info.value.actual == f"more than {model.size}"  # the in-stream check, not the final one
    assert list(tmp_path.iterdir()) == []


def test_download_wrong_bytes_is_checksum_error(server: _Server, tmp_path: Path) -> None:
    model = dataclasses.replace(_model(server), sha256="0" * 64)
    with pytest.raises(ChecksumMismatchError) as info:
        download_model(model, tmp_path)
    assert info.value.what == "sha256"
    assert info.value.expected == "0" * 64
    assert info.value.actual == hashlib.sha256(BODY).hexdigest()
    assert list(tmp_path.iterdir()) == []


def test_existing_mismatched_file_is_refetched(
    server: _Server, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "m.gguf").write_bytes(b"stale")
    with caplog.at_level(logging.WARNING, logger="bmlib.embed.model"):
        download_model(_model(server), tmp_path)
    assert server.requests == 1 and (tmp_path / "m.gguf").read_bytes() == BODY
    assert "fetching it again" in caplog.text


def test_existing_same_size_corrupt_file_is_refetched(server: _Server, tmp_path: Path) -> None:
    (tmp_path / "m.gguf").write_bytes(bytes(len(BODY)))
    download_model(_model(server), tmp_path)
    assert server.requests == 1 and (tmp_path / "m.gguf").read_bytes() == BODY


def test_mismatched_file_is_gone_even_when_the_refetch_fails(
    server: _Server, tmp_path: Path
) -> None:
    (tmp_path / "m.gguf").write_bytes(bytes(len(BODY)))
    server.truncate = True
    with pytest.raises(ModelTransportError):
        download_model(_model(server), tmp_path)
    assert not (tmp_path / "m.gguf").exists()


def test_progress_reports_reach_size(server: _Server, tmp_path: Path) -> None:
    seen: list[tuple[int, int]] = []
    download_model(_model(server), tmp_path, lambda done, total: seen.append((done, total)))
    assert seen[-1] == (len(BODY), len(BODY))
    assert [d for d, _ in seen] == sorted(d for d, _ in seen)


def test_progress_false_cancels(server: _Server, tmp_path: Path) -> None:
    calls: list[int] = []

    def cancel(done: int, total: int) -> bool:
        calls.append(done)
        return False

    with pytest.raises(DownloadCancelled):
        download_model(_model(server), tmp_path, cancel)
    assert len(calls) == 1
    assert list(tmp_path.iterdir()) == []


def test_an_interrupt_leaves_no_part_file(server: _Server, tmp_path: Path) -> None:
    def interrupt(done: int, total: int) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        download_model(_model(server), tmp_path, interrupt)
    assert list(tmp_path.iterdir()) == []


def test_verify_model_checksum_mismatch(tmp_path: Path, server: _Server) -> None:
    (tmp_path / "m.gguf").write_bytes(bytes(len(BODY)))
    with pytest.raises(ChecksumMismatchError) as info:
        verify_model(tmp_path / "m.gguf", _model(server))
    assert info.value.what == "sha256"
    assert info.value.actual == hashlib.sha256(bytes(len(BODY))).hexdigest()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("revision", "main"),
        ("file", "../m.gguf"),
        ("file", "/abs/m.gguf"),
        ("file", "sub\\m.gguf"),
        ("file", ".."),
        ("file", ""),
        ("size", 0),
        ("sha256", "A" * 64),
        ("sha256", "0" * 63),
    ],
)
def test_model_file_refuses_what_cannot_pin(field: str, value: object) -> None:
    with pytest.raises(ValueError, match=field):
        dataclasses.replace(ARCTIC_EMBED_L_V2_F16, **{field: value})


def test_verify_model_size_mismatch(tmp_path: Path, server: _Server) -> None:
    (tmp_path / "m.gguf").write_bytes(b"x")
    with pytest.raises(SizeMismatchError) as info:
        verify_model(tmp_path / "m.gguf", _model(server))
    assert (info.value.what, info.value.expected, info.value.actual) == ("size", len(BODY), 1)


def test_both_mismatches_are_verification_errors() -> None:
    assert issubclass(SizeMismatchError, ModelVerificationError)
    assert issubclass(ChecksumMismatchError, ModelVerificationError)
    assert (SizeMismatchError.what, ChecksumMismatchError.what) == ("size", "sha256")


@pytest.mark.parametrize(
    "error",
    [
        SizeMismatchError(Path("m.gguf"), 3, "more than 3"),
        ChecksumMismatchError(Path("m.gguf"), "0" * 64, "1" * 64),
        ModelStatusError(404, "Not Found"),
        ModelTransportError("timed out"),
    ],
    ids=type,
)
def test_a_mismatch_survives_pickling(error: Exception) -> None:
    # A worker process's error reaches its pool pickled.
    back = pickle.loads(pickle.dumps(error))
    assert (type(back), back.args, vars(back)) == (type(error), error.args, vars(error))


class _ScriptedHandler(BaseHTTPRequestHandler):
    """Give the contract's answers in order, and note each request's Range."""

    def do_GET(self) -> None:  # noqa: N802
        server: Any = self.server
        server.ranges.append(self.headers["Range"])
        self.close_connection = True
        answer = server.answers.pop(0) if server.answers else {"status": 500}
        self.send_response(answer["status"])
        if answer["status"] not in (200, 206):
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = CONTRACT_BODY[answer["start"] :]
        self.send_header("Content-Length", str(len(body)))
        if answer["status"] == 206:
            total = len(CONTRACT_BODY)
            self.send_header("Content-Range", f"bytes {answer['start']}-{total - 1}/{total}")
        self.end_headers()
        self.wfile.write(body[: answer["break_after"]])

    def log_message(self, *args: object) -> None:
        pass


@pytest.mark.parametrize("case", CONTRACT["cases"], ids=lambda c: c["name"])
def test_the_part_file_contract(case: dict[str, Any], server: _Server, tmp_path: Path) -> None:
    server.RequestHandlerClass = _ScriptedHandler
    scripted: Any = server
    scripted.answers, scripted.ranges = list(case["answers"]), []
    model = _model(server, CONTRACT_BODY)
    if case["final_is_verified"]:
        (tmp_path / "m.gguf").write_bytes(CONTRACT_BODY)
    for part in case["parts"]:
        path = tmp_path / part["name"].replace("{sha}", model.sha256[:16])
        source = CONTRACT_BODY if part["good"] else b""
        path.write_bytes(source[: part["bytes"]].ljust(part["bytes"], b"\0"))
        written = time.time() - part["age_hours"] * 3600
        os.utime(path, (written, written))

    outcome = "ok"
    try:
        download_model(model, tmp_path, lambda done, total: not case["cancel"])
    except ModelTransportError:
        outcome = "transport"
    except ModelStatusError:
        outcome = "status"
    except DownloadCancelled:
        outcome = "cancelled"

    assert (outcome, scripted.ranges) == (case["outcome"], case["ranges"])
    final = tmp_path / "m.gguf"
    assert final.exists() == (outcome == "ok")
    if outcome == "ok":
        assert final.read_bytes() == CONTRACT_BODY
    left = sorted(p.stat().st_size for p in tmp_path.iterdir() if p != final)
    assert left == case["left_bytes"]


def test_a_continued_download_reports_the_bytes_it_had(server: _Server, tmp_path: Path) -> None:
    server.truncate = True
    with pytest.raises(ModelTransportError):
        download_model(_model(server), tmp_path)
    server.RequestHandlerClass = _RestHandler
    seen: list[int] = []
    download_model(_model(server), tmp_path, lambda done, total: seen.append(done))
    assert seen[0] > len(BODY) // 2 and seen[-1] == len(BODY)


class _RestHandler(_Handler):
    """Honour the Range header, whatever it asks for."""

    def do_GET(self) -> None:  # noqa: N802
        start = int(re.fullmatch(r"bytes=(\d+)-", self.headers["Range"]).group(1))  # type: ignore[union-attr]
        self.send_response(206)
        self.send_header("Content-Length", str(len(BODY) - start))
        self.send_header("Content-Range", f"bytes {start}-{len(BODY) - 1}/{len(BODY)}")
        self.end_headers()
        self.wfile.write(BODY[start:])
        self.close_connection = True


def test_a_killed_process_leaves_a_part_the_next_download_continues(
    server: _Server, tmp_path: Path
) -> None:
    # #1008: no handler runs, so only the operating system can say the part is free.
    model = _model(server)
    script = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from bmlib.embed import ModelFile, download_model\n"
        "class Local(ModelFile):\n"
        "    def url(self): return sys.argv[1]\n"
        "def stop(done, total):\n"
        "    print(done, flush=True)\n"
        "    time.sleep(60)\n"
        "m = Local('r', '0' * 40, 'm.gguf', int(sys.argv[2]), sys.argv[3])\n"
        "download_model(m, Path(sys.argv[4]), stop)\n"
    )
    args = [model.url(), str(model.size), model.sha256, str(tmp_path)]
    with subprocess.Popen(
        [sys.executable, "-c", script, *args], stdout=subprocess.PIPE, text=True
    ) as child:
        assert child.stdout is not None
        had = int(child.stdout.readline())
        [left] = tmp_path.iterdir()
        # While the process lives its part is not taken: this call fetches its own.
        download_model(model, tmp_path)
        assert left.exists()
        (tmp_path / "m.gguf").unlink()
        child.kill()
    server.RequestHandlerClass = _RestHandler
    seen: list[int] = []
    download_model(model, tmp_path, lambda done, total: seen.append(done))
    assert had < seen[0] <= had + model_module.BLOCK_SIZE
    assert [p.name for p in tmp_path.iterdir()] == ["m.gguf"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows renames no open file")
def test_a_part_published_while_it_was_being_claimed_is_left_alone(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The lock is won on a file that its owner has just renamed to the final
    # name: building on it would write into a verified model.
    model = _model(server)
    part = tmp_path / f".m.gguf.{model.sha256[:16]}.a.part"
    part.write_bytes(BODY)
    real_lock = parts_module._try_lock
    moved: list[bool] = []

    def lock(handle: Any) -> bool:
        if not moved:
            moved.append(True)
            os.replace(part, tmp_path / "elsewhere")
        return real_lock(handle)

    monkeypatch.setattr(parts_module, "_try_lock", lock)
    download_model(model, tmp_path)
    assert server.requests == 1
    assert (tmp_path / "elsewhere").read_bytes() == BODY


def test_without_file_locks_a_download_works_and_keeps_no_part(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unsupported(handle: Any) -> bool:
        raise OSError(45, "Operation not supported")

    monkeypatch.setattr(parts_module, "_try_lock", unsupported)
    server.truncate = True
    with pytest.raises(ModelTransportError):
        download_model(_model(server), tmp_path)
    assert list(tmp_path.iterdir()) == []  # no later call could tell it is free
    server.truncate = False
    download_model(_model(server), tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["m.gguf"]
