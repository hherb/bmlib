# bmlib (Rust) — Manual

**Crate version 0.6.0** | **License: AGPL-3.0-or-later** | **MSRV 1.85 (edition 2021)**

The Rust port of the Python [`bmlib`](../../../../docs/manual/index.md): a
database abstraction over SQLite and PostgreSQL, citation-marker parsing and
reference formatting, PubMed / bioRxiv / medRxiv / OpenAlex / Europe PMC
(opt-in) ingestion with deduplication, retraction lookup, JATS XML, PDF and
HTML full-text handling, canonical text, medRxiv / bioRxiv MECA archives, a
shared paper library, a tiered study-quality assessment pipeline with
full-text agents (PICO, PRISMA 2020, transparency statements, RoB 2 and the
evidence weight), transparency analysis, in-process embedding, API keys in the
OS keychain, and an LLM client with streaming and malformed-JSON repair.

The pages describe `main`. Version 0.6.0 is released with Python's 0.15.0.
Version 0.5.0 was cut with Python's 0.14.0 and never published, so crates.io
goes from 0.4.0 to 0.6.0, and a reader coming from 0.4.0 needs both sections
of [`CHANGELOG.md`](../../CHANGELOG.md), which also holds what is on `main`
since.

This manual is the usage guide: what each module is for, how its pieces fit
together, and where it differs from the Python library. The item-level
reference is the rustdoc (`cargo doc -p bmlib --open`), which every public
item carries. Every `rust` block in these pages is compiled and run as a
doc-test, so an example that stops matching the API fails `cargo test`.

## Install

```bash
cargo add bmlib
cargo add bmlib --features pdf,html,postgres,embed
# A build that owns its storage and its transport (the mobile apps, through
# rust/bmlib-ffi): neither SQLite's C build nor rustls/ring is compiled.
cargo add bmlib --no-default-features
```

### Features

| Feature | Default | Adds | Enables |
|---|---|---|---|
| `sqlite` | on | `rusqlite` (SQLite bundled) | `db::open_memory`, `db::open_path`, the `Db` impl for `rusqlite::Connection` |
| `http-ureq` | on | `ureq` | `bmlib::http::UreqClient`, the real `HttpClient`. Without it a caller injects its own transport |
| `pdf` | off | `mupdf`, `mupdf-sys` | PDF → text with MuPDF, the engine PyMuPDF binds. Compiled from source and linked statically (a C compiler and libclang) |
| `html` | off | `scraper`, `ego-tree`, `html5ever` | `fulltext::canonical`'s HTML → canonical text (html5ever, as Python's `html` extra) |
| `meca` | off | `hmac` | `fulltext::meca`: SigV4 signing and the S3 transport for medRxiv's / bioRxiv's requester-pays MECA archives, as Python's `meca` extra |
| `postgres` | off | `postgres` | `db::connect_postgresql`. `Dialect::Postgres`, the placeholder rewriter and the PostgreSQL DDL are always present |
| `model-download` | off | nothing | `embed::verify_model`, `ModelError` and (with `http-ureq`) the pinned, sha256-verified download, without llama.cpp. `embed` implies it |
| `embed` | off | `llama-cpp-2` | `embed::Embedder` and model verification; the download also needs `http-ureq`. Builds llama.cpp (cmake and a C++ compiler) |
| `embed-metal` | off | `embed` + llama.cpp's Metal backend | Names Metal explicitly; on macOS `embed` already uses it |
| `keyring` | off | `keyring` (v1 stores) | `secrets::KeyringVault`, the OS keychain. The rest of `secrets` needs no feature |

The constants and pure rules of every module (the embedding vector rules, the
canonical-text model, the JSON repair, the citation formatter) need no feature.

## Modules

| Module | Contents | Python page | Rust page |
|---|---|---|---|
| `db` | `Db` trait over SQLite and PostgreSQL, one `Row`/`Value` type, savepoint-nesting transactions, migrations, placeholder rewriting | [database.md](../../../../docs/manual/database.md) | [db.md](db.md) |
| `citations` | `[@id:N:Label]` markers, Vancouver / APA / Harvard / Chicago, reference lists, `find_passage` | [citations.md](../../../../docs/manual/citations.md) | [citations.md](citations.md) |
| `context_processor` | Hierarchical map-reduce over content larger than one context window | [context_processor.md](../../../../docs/manual/context_processor.md) | [context_processor.md](context_processor.md) |
| `fulltext` | Tiered retrieval (a shared library first, when given), JATS parsing and rendering, PDF → text, section segmentation, disk cache, canonical text and chunks | [fulltext.md](../../../../docs/manual/fulltext.md) | [fulltext.md](fulltext.md) |
| `fulltext::meca` | medRxiv / bioRxiv MECA archives over requester-pays S3: SigV4 signing, listing, verified downloads (feature `meca`) | [meca.md](../../../../docs/manual/meca.md) (both languages) | — |
| `publications` | Fetchers, storage deduplicated by DOI, PMID or the source's own record ID, date-range sync, Retraction Watch, `RetractionIndex`, retraction status | [publications.md](../../../../docs/manual/publications.md) | [publications.md](publications.md) |
| `quality` | Metadata classification, LLM classifier, deep assessment, Cochrane risk of bias, rule-based extractors; the full-text agents that locate every quote the model gives in the paper: PICO, PRISMA 2020, the transparency agent (with registry IDs) and the evidence weight (design, primary outcomes, RoB 2, the evidence ladder) | [quality.md](../../../../docs/manual/quality.md) | [quality.md](quality.md) |
| `quality::appraisal_file` | A reviewer's RoB 2 appraisals and machine runs as one JSON file, read and written on par with Python | [appraisal_file.md](../../../../docs/manual/appraisal_file.md) (both languages) | — |
| `quality::agreement` | *(unreleased)* How far reviewers and models agree on RoB 2, from their appraisal files | [agreement.md](../../../../docs/manual/agreement.md) (both languages) | — |
| `transparency` | CrossRef / Europe PMC / PubMed / OpenAlex / ClinicalTrials.gov → a 0–100 transparency score | [transparency.md](../../../../docs/manual/transparency.md) | [transparency.md](transparency.md) |
| `llm` | `LlmClient` over the OpenAI-compatible, Anthropic and Ollama wire protocols; streaming; context windows; JSON repair; chunking; token tracking | [llm.md](../../../../docs/manual/llm.md) | [llm.md](llm.md) |
| `agents` | `chat_json`'s retry/truncation loop and per-agent metrics (no `BaseAgent` type) | [agents.md](../../../../docs/manual/agents.md) | [agents.md](agents.md) |
| `embed` | arctic-embed-l-v2.0 GGUF in process, pinned and verified model files, vector rules, a paper's chunks stored and searched | [embeddings.md](../../../../docs/manual/embeddings.md) | [embed.md](embed.md) |
| `secrets` | API keys by provider in one OS keychain item, read once for `get`s and cached; the same item as Python's (#686) | [secrets.md](../../../../docs/manual/secrets.md) | [secrets.md](secrets.md) |
| `templates` | `{{ variable }}` prompt templates with a user/default directory lookup | [templates.md](../../../../docs/manual/templates.md) | [templates.md](templates.md) |
| `http` | `UreqClient`, the one implementation of `HttpClient` that goes out | — | [http.md](http.md) |
| `atomic` | `atomic_write`: publish a file so no partial version is visible | — | [atomic.md](atomic.md) |
| `library` | A shared folder of research papers several apps read and write: write-once source files, one record per installation, scan, find, read, save; a shared copy of the Retraction Watch export | [library.md](../../../../docs/manual/library.md) | [library.md](library.md) |

Every module has a page. `fulltext::meca`, `quality::appraisal_file` and
`quality::agreement` are described for both languages on their Python pages.
The item-level reference is still the rustdoc.

## Conventions across the crate

**Same names, Rust spelling.** A Python function keeps its name
(`fetch_scalar`, `find_passage`, `chunk_canonical`); a type keeps its name
where it was already a type (`LLMMessage`, `CanonicalText`). Where Python
returned `None` for "absent", Rust returns `Option`; where Python raised,
Rust returns `Result` with one error enum per module (`DbError`,
`ChatError`, `FetchError`, `EmbedError`, …). Those enums that may grow are
`#[non_exhaustive]`, so match them with a wildcard arm.

**Synchronous, with the transport injected.** Nothing is `async`. Every
fetcher, the LLM client and the transparency analyzer take an
`HttpClient` (`bmlib::publications::fetchers::HttpClient`) rather than
building one, which is what lets them be tested without a network:
`bmlib::http::UreqClient` is the real one, and a test or a host application
(the mobile apps, through `rust/bmlib-ffi`) supplies its own. Likewise every
database function takes `&mut dyn Db`.

**Logged through the `log` facade.** Every warning is a
[`log`](https://docs.rs/log) record whose target is the Python module's logger
name (`bmlib.secrets`, `bmlib.fulltext.service`, …) at Python's level, so a
host filters both languages alike and its logger (`env_logger`,
`tauri-plugin-log`) receives them; a packaged app keeps no stderr (#688). With
no logger installed nothing is printed, where Python's `logging` still writes
a WARNING to stderr. Tests read the records with
`tests/common/log_capture.rs`, as Python's `caplog` does.

**Equivalent to a corrected Python.** Where the Python library is wrong, the
port implements the intended behaviour and says so in the module that does.
What is deliberately *kept* is the Python repository's
[`docs/DECISIONS.md`](../../../../docs/DECISIONS.md), the register of
investigated non-fixes: those are specification, not defects.

**Held to Python by tests, not by reading.** Two mechanisms:

- *Shared contract fixtures* under the repository's `tests/fixtures/`
  (`canonical_text.json`, `passage_match.json`, `retraction_status.json`,
  `embedding_contract.json`, …), asserted by both test suites.
- *The differential oracle*: corpora under `rust/oracle/` and
  `rust/bmlib/tests/data/`, regenerated from the live Python library by the
  `oracle/dump_*.py` drivers (`scripts/rerun_rust_oracle.py`), which the Rust
  tests must match case by case (`db`'s is `tests/db_oracle.rs`, beside
  named tests run under both dialects).

## Testing

```bash
cargo test                      # opens no socket
cargo test --features pdf       # + the MuPDF tests and the PDF-bytes contract
BMLIB_PG_TESTS=1 cargo test --features postgres --test postgres_live
BMLIB_LIVE_TESTS=1 cargo test --test live_network -- --test-threads=1
```

The PostgreSQL, network and embedder suites are gated on an environment
variable and return immediately without it. The live suite needs
`--test-threads=1`: NCBI rate-limits by source address. `rust/README.md` has
the full list, including the embedder and the end-to-end sync run.
