# bmlib API Manual

**Version 0.16.0** | **License: AGPL-3.0-or-later** | **Python >=3.11**

bmlib is a shared Python library for biomedical literature tools. It provides LLM abstraction, quality assessment (including full-text agents that locate every quote the model gives in the paper), transparency analysis, full-text retrieval and canonical text, in-process embedding, a shared paper library, database utilities, and publication ingestion/sync.

This manual describes `main`. A section marked *(unreleased)* is on `main` but not yet on PyPI; [`CHANGELOG.md`](../../CHANGELOG.md#unreleased) lists those. 0.16.0 moves no stored text, but a stored `find_passage` verdict may no longer hold (`CONTRADICTION_RULES_VERSION` is 9). 0.15.0 moved stored data: `RENDERER_VERSION` is 13, `JATS_CANONICAL_VERSION` 8, `HTML_CANONICAL_VERSION` 2 and `PDF_CANONICAL_VERSION` 9, so after an upgrade from 0.14.0 cached full texts re-render and stored JATS, HTML and PDF canonical texts re-derive.

A Rust port lives in `rust/bmlib/`; its manual is [`rust/bmlib/docs/manual/`](../../rust/bmlib/docs/manual/index.md).

## Installation

```bash
# Core (only jinja2 dependency)
pip install bmlib

# Editable development install (the project uses uv, never bare pip)
uv pip install -e ".[all,dev]"
```

### Optional dependency groups

| Group            | Install command                    | Provides                                  |
|------------------|------------------------------------|--------------------------------------------|
| `anthropic`      | `pip install bmlib[anthropic]`     | Anthropic Claude API provider              |
| `ollama`         | `pip install bmlib[ollama]`        | Ollama local model provider                |
| `openai`         | `pip install bmlib[openai]`        | OpenAI, DeepSeek, Mistral, Gemini, oMLX and OpenAI-compatible providers |
| `postgresql`     | `pip install bmlib[postgresql]`    | PostgreSQL database backend                |
| `transparency`   | `pip install bmlib[transparency]`  | Transparency analysis (httpx)              |
| `publications`   | `pip install bmlib[publications]`  | Publication ingestion and sync (httpx)     |
| `fulltext`       | `pip install bmlib[fulltext]`      | `FullTextService` retrieval (httpx). The JATS parser, the models and `SectionSegmenter` need nothing beyond core |
| `meca`           | `pip install bmlib[meca]`          | `bmlib.fulltext.meca`'s S3 transport (httpx): listing and downloading medRxiv's / bioRxiv's MECA archives. Signing and reading S3's replies need nothing beyond core |
| `pdf`            | `pip install bmlib[pdf]`           | PDF → text conversion (pymupdf)            |
| `html`           | `pip install bmlib[html]`          | `canonical_from_html()` — an HTML page's main content as canonical text (markupever, html5ever) *(0.12.0)* |
| `embed`          | `pip install bmlib[embed]`         | `bmlib.embed.Embedder` (llama-cpp-python; compiles llama.cpp, so not in `all`) *(0.12.0)* |
| `secrets`        | `pip install bmlib[secrets]`       | `bmlib.secrets.KeyringVault`, API keys in the OS keychain (keyring) *(0.13.0)* |
| `dev`            | `pip install bmlib[dev]`           | pytest, pytest-cov, ruff, mypy, types-psycopg2, types-psutil |
| `all`            | `pip install bmlib[all]`           | Every runtime extra above but `embed` (**not** `dev`)  |

## Module Overview

bmlib is organised into thirteen modules, each with a focused responsibility (`bmlib.fulltext.meca`
has its own row, but is part of `fulltext`, so the table has fourteen rows):

| Module | Description | Documentation |
|--------|-------------|---------------|
| [`bmlib.db`](database.md) | Thin database abstraction over DB-API connections (SQLite + PostgreSQL) | [database.md](database.md) |
| [`bmlib.llm`](llm.md) | Unified LLM client with pluggable providers — chat, streamed chat and context windows *(0.12.0)*, tool calling, embeddings, reasoning traces, JSON repair, text chunking | [llm.md](llm.md) |
| [`bmlib.templates`](templates.md) | Jinja2-based prompt template engine with directory fallback | [templates.md](templates.md) |
| [`bmlib.agents`](agents.md) | Base class for LLM-driven tasks | [agents.md](agents.md) |
| [`bmlib.context_processor`](context_processor.md) | Hierarchical map-reduce over content that exceeds one context window | [context_processor.md](context_processor.md) |
| [`bmlib.quality`](quality.md) | 4-tier quality assessment pipeline (metadata → LLM classifier → deep assessment → Cochrane risk of bias), rule-based extractors, PICO extraction with verified quotes *(0.12.0)*, the unattended evidence weight of a randomised trial — design, primary outcomes, RoB 2 and the evidence ladder *(0.14.0)*, RoB 2 a step at a time, the PRISMA 2020 agent, the transparency agent and registry IDs, and the appraisal file *(0.15.0)* | [quality.md](quality.md), [appraisal_file.md](appraisal_file.md), [agreement.md](agreement.md) |
| [`bmlib.transparency`](transparency.md) | Multi-API transparency analysis (CrossRef, Europe PMC, PubMed, OpenAlex, ClinicalTrials.gov). The model's own reading of a paper's statements is `quality`'s [transparency agent](quality.md#transparency-agent-0150) | [transparency.md](transparency.md) |
| [`bmlib.publications`](publications.md) | Publication ingestion, deduplication, storage, and multi-source sync (PubMed, bioRxiv, medRxiv, OpenAlex, and the opt-in `europepmc` for your own search *(0.14.0)*); Retraction Watch notices; one paper's record by identifier and a four-state retraction verdict *(0.12.0)* | [publications.md](publications.md) |
| [`bmlib.fulltext`](fulltext.md) | Tiered full-text retrieval (a shared library *(0.14.0)*, caller-supplied sources, Europe PMC, Unpaywall, DOI), JATS XML parsing, PDF conversion, section segmentation, disk caching; `bmlib.fulltext.canonical` — one canonical text per paper from JATS, Markdown, plain text, a segmented PDF or HTML, with retrieval chunks *(0.12.0)* | [fulltext.md](fulltext.md) |
| [`bmlib.citations`](citations.md) | Citation-marker parsing, Vancouver/APA/Harvard/Chicago formatting, reference-list building, locating an LLM's quoted passage *(0.12.0)* (pure stdlib) | [citations.md](citations.md) |
| [`bmlib.embed`](embeddings.md) | *(0.12.0)* In-process text embedding (arctic-embed-l-v2.0 GGUF via llama-cpp-python), verified model download, a paper's chunks stored and searched | [embeddings.md](embeddings.md) |
| [`bmlib.secrets`](secrets.md) | *(0.13.0)* API keys by provider in one OS keychain item, read once for `get`s and cached; the same item as Rust's (#686) | [secrets.md](secrets.md) |
| [`bmlib.fulltext.meca`](meca.md) | medRxiv / bioRxiv MECA bulk archives over requester-pays S3: SigV4 signing, listing, verified downloads *(0.14.0)* (Rust `bmlib::fulltext::meca`, feature `meca`) | [meca.md](meca.md) |
| [`bmlib.library`](library.md) | A shared folder of research papers several apps read and write: write-once source files, one record per installation, scan, find, read, save *(0.14.0)*; a shared copy of the Retraction Watch export (`ExportStore`) *(0.15.0)* (pure stdlib; Rust `bmlib::library`) | [library.md](library.md) |

The appraisal file (a reviewer's RoB 2 appraisals and machine runs as one JSON file, `bmlib.quality.appraisal_file`) has its own page: [appraisal_file.md](appraisal_file.md). So has agreement between raters, computed from such files (`bmlib.quality.agreement`, *(0.15.1)*): [agreement.md](agreement.md).

Developers: [`CLAUDE.md`](../../CLAUDE.md) holds the conventions and each module's rules in short, [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md) the argument and measurements behind them, and [`docs/DECISIONS.md`](../DECISIONS.md) the behaviours that look like bugs but were investigated and kept.

## Architecture Principles

- **Pure functions in reusable modules.** Database operations take a DB-API connection as the first argument. State lives in the caller, not the library.
- **No ORM.** Explicit SQL via `bmlib.db` helpers.
- **Dataclass models** with `to_dict()` / `from_dict()` for serialisation.
- **Optional dependencies guarded at the call site**, never at module top level, so importing a module never drags in an extra. The guard has to hold of the *package* too: importing a submodule imports its parent first, so `fulltext` and `context_processor` resolve their extra-bearing exports through a PEP 562 `__getattr__`. The JATS parser, the `fulltext` models and `SectionSegmenter` therefore import on a core install; only `FullTextService` needs `bmlib[fulltext]`.
- **Provider-agnostic LLM layer.** Model strings use the format `"provider:model_name"` for routing.
- **A file bmlib writes for a user is published, never written in place.** Cache entries and installed templates are written to a temporary file, `fsync`ed, and `os.replace`d, so an interrupted write leaves the previous file or none — never a truncated one that decodes cleanly and is then trusted forever.
- **A quote must be found in the paper.** Every full-text agent (PICO, PRISMA 2020, transparency, design, outcomes, RoB 2) locates each quote the model gives in the text you passed, with [`find_passage`](citations.md), and returns the paper's own span; a quote not found is reported, never used. PRISMA 2020 and the transparency agent show a judgement no located quote backs as not reported. Text too long for the model is condensed once, never cut.
- **A silent loss is a defect.** Where a rule drops content that was in the source, the drop is counted and reported rather than excused: see the JATS parser's per-article WARNING channels in [fulltext.md](fulltext.md#what-the-parser-tells-you-when-it-goes-wrong), and `SyncReport.notes` in [publications.md](publications.md).

## Quick Start

### Database

```python
from bmlib.db import connect_sqlite, execute, fetch_all, transaction

conn = connect_sqlite("~/.myapp/data.db")
with transaction(conn):
    execute(conn, "INSERT INTO papers (doi, title) VALUES (?, ?)", ("10.1101/x", "A paper"))
rows = fetch_all(conn, "SELECT * FROM papers")
```

### LLM

```python
from bmlib.llm import LLMClient, LLMMessage

client = LLMClient(default_provider="ollama")
response = client.chat(
    messages=[LLMMessage(role="user", content="Summarise this paper.")],
    model="ollama:medgemma4B_it_q8",
    json_mode=True,
)
print(response.content)
```

### Quality Assessment

```python
from bmlib.llm import LLMClient
from bmlib.quality import QualityManager, QualityFilter

llm = LLMClient()
manager = QualityManager(
    llm=llm,
    classifier_model="anthropic:claude-haiku-5-5",
    assessor_model="anthropic:claude-sonnet-5-5",
)

assessment = manager.assess(
    title="A Randomized Controlled Trial of ...",
    abstract="We conducted a double-blind RCT ...",
    publication_types=["Randomized Controlled Trial"],
)
print(assessment.study_design, assessment.quality_tier)
```

### Publication Sync

```python
from datetime import date
from bmlib.db import connect_sqlite
from bmlib.publications import sync

conn = connect_sqlite("publications.db")
report = sync(
    conn,
    sources=["pubmed", "biorxiv"],
    # An ordinary week. A window containing a first-of-month meets a day of
    # tens of thousands of records — see publications.md.
    date_from=date(2025, 3, 3),
    date_to=date(2025, 3, 9),
    email="researcher@example.com",
)
print(f"Added: {report.records_added}, Merged: {report.records_merged}")
```

### Full-Text Retrieval

```python
from bmlib.fulltext import FullTextService

service = FullTextService(email="researcher@example.com")

# Passing identifier= enables the built-in disk cache (platform default dir).
result = service.fetch_fulltext(
    pmc_id="PMC7614751", doi="10.1234/example", identifier="PMC7614751"
)

if result.html:
    print(result.html[:200])
```

### Transparency Analysis

```python
from bmlib.transparency import TransparencyAnalyzer

analyzer = TransparencyAnalyzer(email="researcher@example.com")
result = analyzer.analyze("doc-001", doi="10.1038/s41586-024-00001-0")
print(result.transparency_score, result.risk_level)
```
