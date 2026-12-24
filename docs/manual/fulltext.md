# bmlib.fulltext — Full-Text Retrieval, JATS Parsing & PDF Conversion

Full-text retrieval for biomedical literature. Provides a multi-tier retrieval chain (caller-supplied sources → Europe PMC → NCBI PMC → Unpaywall → DOI/PubMed), a SAX-based JATS parser that converts PubMed Central XML to structured data or HTML, a disk cache for downloaded content, and a pluggable PDF-to-text converter that the retrieval chain uses to make a PDF-only article readable inline.

## Installation

```bash
pip install bmlib                   # JATSParser, FullTextCache, SectionSegmenter, models
pip install bmlib[fulltext]         # + FullTextService retrieval (httpx)
pip install bmlib[pdf]              # + PDF → text conversion (pymupdf)
pip install bmlib[html]             # + canonical_from_html() (markupever; 0.12.0)
```

Only `FullTextService` needs `httpx`, and it is resolved on first access, so `import bmlib.fulltext` loads no httpx and does not even load `service` — the parser, the models, the cache and the segmenter all import on core bmlib alone. Constructing the service without the extra raises `ImportError: httpx is required for full-text retrieval, but importing it failed (No module named 'httpx'). Install with: pip install bmlib[fulltext]`. The parenthesised cause is what was actually raised, so a *broken* httpx install is not misreported as an absent one. `pymupdf` is required **only** for `PyMuPDFConverter`; everything else in the module works without it.

## Module layout

| Submodule | Contents | Part of the retrieval chain? |
|-----------|----------|------------------------------|
| `service` | `FullTextService`, `FullTextError` | Yes |
| `jats_parser` | `JATSParser` | Yes — used by the service to render XML |
| `cache` | `FullTextCache`, `sanitize_identifier()` | Yes — the service constructs one by default |
| `models` | `FullTextResult`, `ContentKind`, `FullTextSourceEntry`, `SegmentedDocument`, `Section`, `TextBlock`, `SectionType`, all `JATS*` dataclasses | Yes |
| `pdf_converter` | `ConversionResult`, `PDFConverter`, `PDFErrorKind`, `PDFExtractionError`, `PDFLimit` *(these three new in 0.12.0)*, `PDFBlocks`, `is_about_the_file()` *(these two new in 0.13.0, #599)*, `LayoutExtractor`, `PyMuPDFConverter`, `get_converter()`, `list_converters()`, `render_html()` | Yes — the service extracts a retrieved PDF's text |
| `segmenter` | `SectionSegmenter`, heading-detection patterns, `match_section_type()` *(public since 0.12.0)*, `page_furniture()` / `drop_page_furniture()` *(0.12.0)* | Standalone — segments the text lines from `PyMuPDFConverter.extract_blocks()`; `assess_full_text()` classifies headings with `match_section_type()` |
| `canonical` *(0.12.0)* | `CanonicalText`, `canonical_from_jats()`, `canonical_from_markdown()`, `canonical_from_plain_text()`, `canonical_from_segmented()`, `canonical_from_html()`, `assess_full_text()`, `chunk_canonical()`, `assemble()` | Standalone — see [Canonical text](#canonical-text-0120) |

> **A retrieved PDF is extracted into `FullTextResult.html`.**
> When the `bmlib[pdf]` extra is installed, the retrieval chain runs a cached PDF through `render_html()` and puts the result in [`FullTextResult.html`](#fulltextresult) with `content_kind="extracted"`. Two conditions apply: extraction happens only *after* the PDF is cached, so `fetch_fulltext()` must be given an `identifier`; and without the extra the result simply carries no HTML. Opt out with `FullTextService(convert_pdfs=False)`.
>
> `pdf_url` and `file_path` stay populated either way — extraction recovers the prose but not figures, tables or layout, so the original PDF is still worth offering.

## Imports

```python
from bmlib.fulltext import (
    # Service (resolved on first access; needs bmlib[fulltext])
    FullTextService,
    FullTextError,
    FullTextExhaustedError,
    FullTextUnavailableError,
    # Parser
    JATSParser,
    # Cache
    FullTextCache,
    # PDF conversion
    ConversionResult,
    LayoutExtractor,
    PDFConverter,
    PyMuPDFConverter,
    get_converter,
    list_converters,
    render_html,
    # Section segmentation
    SectionSegmenter,
    Section,
    SectionType,
    SegmentedDocument,
    TextBlock,
    # Data models
    ContentKind,
    FullTextResult,
    FullTextSourceEntry,
    PmcOpenDataRecord,      # PMC Open Data metadata (0.14.0 — #750)
    JATSArticle,
    JATSAuthorInfo,
    JATSAbstractSection,
    JATSBodySection,
    JATSFigureInfo,
    JATSTableInfo,
    JATSFundingAward,
    JATSFundingSource,
    JATSReferenceInfo,
)
```

The list above is the complete `bmlib.fulltext.__all__` (29 names). A few public symbols are **not** re-exported at package level and must be imported from their submodule:

```python
from bmlib.fulltext.cache import sanitize_identifier
from bmlib.fulltext.pdf_converter import CONVERTER_PYMUPDF, DEFAULT_CONVERTER
from bmlib.fulltext.jats_parser import RENDERER_VERSION
from bmlib.fulltext.segmenter import match_section_type
```

The canonical-text API is its own subpackage, `bmlib.fulltext.canonical`, and is not re-exported from `bmlib.fulltext`; see [Canonical text](#canonical-text-0120) for its 40 names.

---

## Quick Start

### Retrieve full text for a paper

```python
from bmlib.fulltext import FullTextService, FullTextError

service = FullTextService(email="researcher@example.com")

try:
    result = service.fetch_fulltext(
        pmc_id="PMC7614751",
        doi="10.1234/example",
        pmid="34567890",
        identifier="10.1234/example",   # enables the disk cache
    )
except FullTextError as e:
    print(f"No identifiers to work with: {e}")
else:
    print(result.source)     # "europepmc", "unpaywall", "cached", ...
    if result.html:
        print(result.html[:200])   # Parsed HTML from JATS XML
    if result.file_path:
        print(result.file_path)    # Locally cached PDF
    if result.pdf_url:
        print(result.pdf_url)      # Open-access PDF URL
    if result.web_url:
        print(result.web_url)      # Publisher or PubMed landing page
```

### Parse JATS XML directly

```python
from pathlib import Path
from bmlib.fulltext import JATSParser

xml_bytes = Path("article.xml").read_bytes()   # bytes, not str

# Get structured data
article = JATSParser(xml_bytes).parse()
print(article.title)
print(article.authors[0].full_name)
for sec in article.abstract_sections:
    print(f"  {sec.title}: {sec.content[:80]}...")

# Get HTML rendering
html = JATSParser(xml_bytes, known_pmc_id="PMC7614751").to_html()
```

### Cache downloaded content

```python
from bmlib.fulltext import FullTextCache

# Uses platform-appropriate default directory
cache = FullTextCache()

# Or specify a custom directory
cache = FullTextCache(cache_dir="/data/fulltext_cache")

# Cache HTML from Europe PMC
cache.save_html(result.html, identifier="PMC7614751")

# Later, retrieve it
html = cache.get_html("PMC7614751")

# Cache a PDF
path = cache.save_pdf(pdf_bytes, identifier="10.1234/example")

# Retrieve cached PDF path
pdf_path = cache.get_pdf("10.1234/example")
```

### Convert a PDF to text

```python
from pathlib import Path
from bmlib.fulltext import get_converter

result = get_converter().convert(Path("paper.pdf"))
if result.success:
    print(result.text)
```

---

## FullTextService

Retrieves full text from several sources, falling back through a fixed sequence.

```python
class FullTextService:
    def __init__(
        self,
        email: str,
        timeout: float = 30.0,
        cache: FullTextCache | None = None,
        convert_pdfs: bool = True,
        ncbi_api_key: str | None = None,
        fetch_pdf_with_jats: bool = False,
    ) -> None: ...

    def fetch_fulltext(
        self,
        *,
        fulltext_sources: list[FullTextSourceEntry] | None = None,
        pmc_id: str | None = None,
        doi: str | None = None,
        pmid: str | int | None = "",
        identifier: str | None = None,
    ) -> FullTextResult: ...

    def pmc_open_data_record(self, pmc_id: str) -> PmcOpenDataRecord | None: ...
```

`fetch_fulltext()` retrieves; `pmc_open_data_record()` reads one article's
metadata from PMC's AWS Open Data bucket (below) *(0.14.0 — #750)*.

| Parameter | Type | Description |
|-----------|------|-------------|
| `email` | `str` | Contact email, required by the Unpaywall API. No default — always supply a real address |
| `timeout` | `float` | HTTP request timeout in seconds (default `30.0`) |
| `cache` | `FullTextCache \| None` | Cache instance. When `None`, a default `FullTextCache()` is constructed — and if that directory cannot be created, the service warns once and runs uncached rather than raising, so `service.cache` may be `None` |
| `convert_pdfs` | `bool` | Extract a retrieved PDF's text into `html` (default `True`). Requires `bmlib[pdf]`, and only applies once the PDF is cached — so `fetch_fulltext()` must be given an `identifier` **and** the service must have a cache. `pdf_url` stays set either way; `file_path` too, whenever the PDF was actually downloaded |
| `ncbi_api_key` | `str \| None` | Optional NCBI API key (default `None`), sent with the Tier 1b′ and Tier 1c requests. Moves them into the key's 10 requests/second allowance instead of the 3/s shared by everything on the IP. It does **not** change bmlib's pacing — the package still throttles nothing |
| `fetch_pdf_with_jats` | `bool` | Whether to look for a PDF once JATS full text is found (default `False`, so JATS ends the search), for an app that processes the JATS and shows the PDF *(#739)*. A PDF the caller's `fulltext_sources` gave rides on the JATS either way. When on, the caller's `pdf` entries not yet tried are asked, then the JATS's PMC ID in PMC's AWS Open Data bucket *(#748)*, then Europe PMC's free PDF (only when its search itself resolves to the PMC ID the JATS came from, so the PDF is the same article's), then Unpaywall; the first PDF saved goes on the JATS result, else the first failure that may pass, else a failed search's `"search-failed"`, else the first failure *(#746)*. A download that fails for a cause that may pass is tried again with backoff, and when no PDF is saved and any failure may pass the cache marks the JATS so a later hit seeks the PDF again *(#744)*; any other cached JATS hit is served as it is. Declared last, so positional construction stays stable |

### `pmc_open_data_record()` *(0.14.0 — #750)*

The latest version's record in PMC's AWS Open Data bucket (`PMC_OPEN_DATA_BASE`):
the listing of the article's versions, then that version's `PMC<n>.<v>.json`, two
requests. It returns a `PmcOpenDataRecord` (`bmlib.fulltext`, `to_dict()` /
`from_dict()`): `pmc_id`, `version`, `pmid`, `doi`, `is_retracted` (whether PMC
lists the article as retracted), `is_pmc_openaccess`, `license_code` (`"CC BY"`,
or `None` where PMC names none), and `xml_md5` / `pdf_md5`, the md5 of the
version's JATS and PDF, `None` for a file the version lacks. `None` when the
bucket holds no version of the article or no record for its latest, as for most
articles outside PMC's open-access subset. It raises `FullTextError` on a
malformed PMC ID, a listing or record answered other than 200 (a missing
record's 404 aside), and a record that is not JSON or not of the shape read (a
field of another JSON type, a record naming another article or version, a file
URL naming another key); a failed request raises httpx's error (Rust:
`FullTextError::Other` for all of them). Read only on request, so a caller that
wants `is_retracted` asks for it: `fetch_fulltext()` reads the record only when it
consults the bucket, and puts nothing of it on the result.

### `fetch_fulltext()`

All arguments are **keyword-only**.

| Parameter | Type | Description |
|-----------|------|-------------|
| `fulltext_sources` | `list[FullTextSourceEntry] \| None` | Known source URLs from a publication fetcher — tried first (Tier 0) |
| `pmc_id` | `str \| None` | PubMed Central ID (e.g. `"PMC7614751"`) — triggers Tier 1a, and Tier 1c if Europe PMC gives no body for it. A bare numeric ID is prefixed with `PMC`; anything that is not then `PMC` followed by ASCII digits (*ASCII since 0.11.0 — #472*) is rejected before it reaches a URL, and the chain makes exactly the requests it would have made with no `pmc_id` *(0.11.0)* — the refusal is recorded once on the exhaustion report, and with no `doi` or `pmid` the call raises `"Nothing retrieved…"` rather than `"No identifiers provided"`, since an identifier was given. A well-formed ID that no source serves does not stop the chain resolving one from `doi`/`pmid` either — see Tier 1b |
| `doi` | `str \| None` | Digital Object Identifier — drives Tiers 1b, 1b′, 2 and 3. Surrounding whitespace is stripped and a blank one counts as none, so a blank `doi` given alone raises `"No identifiers provided"` where it returned `https://doi.org/  `; its shape is not checked, and a value that is not text is **refused, not raised**, as a refused `pmid` is (a `WARNING`, one count on the exhaustion report). `TransparencyAnalyzer.analyze()` applies the same rule and raises `TypeError` for a DOI that is not text *(0.11.0 — #475)*. Text means a `str` or a subclass, asked of the value's real type: an object only claiming `str` as its class (`Mock(spec=str)`, a proxy) is refused as not text, for `pmc_id`, `pmid` and `identifier` too, where it escaped as `TypeError` *(0.12.0 — #500)* |
| `pmid` | `str \| int \| None` | PubMed ID — used for the Tier 1b and 1b′ lookups (the converter prefers it over the DOI) and as the final fallback URL. ASCII digits, not all zeros, **sent without its leading zeros** — Europe PMC finds nothing for `EXT_ID:0033301246` where `EXT_ID:33301246` finds the paper. Surrounding whitespace is stripped, and a blank one, `None` or an integer `0` counts as none; an integer is read as its digits. Anything else (`"1 OR 2"`, `"0"`, `1.5`) is **refused, not raised** *(0.11.0 — #472, #478)*: a `WARNING` names it — checked before the cache, so a cache hit reports it too — the exhaustion report records it once, and the chain makes exactly the requests it would have made with no `pmid` — as for a malformed `pmc_id`, and so with nothing else that retrieves the call raises `"Nothing retrieved…"`. **A PMC ID passed as `pmid`** (`"PMC7745181"`: `PMC` and ASCII digits) is refused as a PMID and **used as the `pmc_id`** when none was given, logged at `WARNING` and not counted on the report; before #478 it reached the ID Converter as given, which resolves a PMCID, and a caller's `pmc_id` beside it wins. `TransparencyAnalyzer.analyze()` raises `ValueError` (or `TypeError` for a value neither text nor an integer) for the same PMIDs; the two agree on which PMIDs are usable, and differ in what they do with one that is not (see `docs/DECISIONS.md`) |
| `identifier` | `str \| None` | Cache key, typically the DOI. **Disk caching only happens when this is supplied**; without it nothing is read from or written to the cache. It is used as given, padding included; a blank or whitespace-only one counts as none, silently, and one that is not text (`0` and `b""` included) or carries a lone surrogate is set aside with a `WARNING` and the call goes on without the cache — given alone, it raises `"No identifiers provided"`, since a key that cannot be looked up retrieves nothing *(0.12.0 — #485: a blank key used to be one cache entry shared by every call passing it, so one row's article was served for another's)* |

**Returns:** `FullTextResult` — always populated with at least a `source` and one of `html` / `pdf_url` / `web_url` / `file_path`.

**Raises:** `FullTextError`, in exactly two cases, both needing no usable `doi` and no usable `pmid`; the second is its subclass `FullTextExhaustedError` *(0.13.0 — #565)*:

- `"No identifiers provided"` — `fulltext_sources`, `pmc_id`, `doi` and `pmid` are all empty, a blank or whitespace-only `pmid` or `doi` being empty *(`doi` since 0.11.0 — #475)*, whatever `identifier` says *(an unusable one raised `TypeError` before #485)*. Raised before any request, and before the warning below, since nothing was asked of any source.
- `FullTextExhaustedError`, `"Nothing retrieved and no DOI or PMID to fall back on — <summary>"` — its `faults` (the fault type names the tiers swallowed, in order, as `tier_faults` carries them on a returned result) and `absences` (how many sources answered and had nothing) say what the summary does, less the refused identifiers it counts as failed attempts, so a caller need not parse it: **empty `faults` means nothing the chain asked failed, and a retry now would get the same answers** — every source asked had nothing (`absences > 0`), or none could be asked (`absences == 0`); a non-empty one means a retry may succeed, though a malformed remote answer or a bmlib defect (`TypeError`) is a fault a retry will not cure. A refused identifier is not a fault (#603), so a refused `pmid` given alone raises with both empty, while the summary reads `1 attempt failed (FullTextError)`. A `pmc_id`, `fulltext_sources`, a refused `pmid` or a refused `doi` *was* given and the chain exhausted, leaving no link to degrade to. It used to raise the message above, which sent the reader looking for a missing argument that was not missing. Every individual tier failure is swallowed and logged at `DEBUG` (with `exc_info=True`), then the next tier is tried — but a chain that ends up empty-handed reports itself at `WARNING` (see "Telling a failure from an absence" below). A refused `pmid` or `doi` is the one kind of input fault logged at `WARNING` on its own, before the cache check and any tier, the line naming the identifiers the call still gives (`also given: identifier='10.1/x', pmc_id='PMC1'` — a blank or unusable `identifier` is not named, the call not using it *(0.12.0 — #485)*), since on a call that succeeds by another identifier it is the refusal's only trace *(0.11.0 — #478, #475)*.

### Retrieval sequence

The chain is longer than three tiers. In order:

| Step | Condition | Action | `source` on success |
|------|-----------|--------|---------------------|
| Cache | a usable `identifier` given | Look up `sanitize_identifier(identifier)`; an article holding an entry an older renderer wrote is re-fetched first, and that entry served only if the re-fetch returns less *(0.11.0)*; HTML is checked before PDF, and an HTML hit carries a PDF cached beside it as `file_path` *(#739)*, and with `fetch_pdf_with_jats` on, one without a PDF whose mark says an earlier try may pass seeks it again *(#744)*. A PDF hit that yields no text returns the abstract its retrieval paired it with, cached beside it *(0.11.0)* | `"cached"` |
| Tier 0 | `fulltext_sources` given | Try entries in priority order `xml` (0) > `pdf` (1), unknown formats last (99); the first `html` entry is **held**, not returned *(0.12.0 — #579)*, and so is the first `pdf` entry saved, else the first that failed to download *(#739)* | `entry.source` (e.g. `"biorxiv"`) |
| Tier 1a | A usable `pmc_id` given | `GET .../{PMCxxxx}/fullTextXML`, parsed to HTML by `JATSParser`; Tier 1c follows for the same ID if there is no body | `"europepmc"` |
| Tier 1b | A usable `doi` or `pmid` given, and no usable `pmc_id` — or one that gave no full text at any source *(0.11.0)* | Europe PMC search (`resultType=core&pageSize=1`, query `DOI:{doi}` else `EXT_ID:{pmid} AND SRC:MED`, the `SRC:MED` *0.11.0 — #474*: other Europe PMC sources number records with bare digits, and a colliding record came first; the PMID canonical, an unusable one never sent — #478); the PMC ID is used only if `inEPMC == "Y"` and it is `PMC` followed by ASCII digits (anything else is logged at `WARNING` and recorded as a fault), then fetched as in 1a and 1c — unless it is the caller's own ID, already tried. One that differs **supersedes** the caller's, logged at `INFO` naming both (#304): the step this replaced already trusted this search hit as the article, taking its free PDF whenever it offered one, so fetching its XML makes no new identity claim. Where the caller's ID was served only as an abstract, the superseding ID's abstract replaces it. The search also yields the free-PDF URL Tier 1d needs | `"europepmc"` |
| Tier 1b′ | The search reported no usable PMC ID, **or the search itself failed** — and there is no usable `pmc_id`: a converter answer never supersedes a caller's ID, since nothing before #304 trusted one over it *(0.11.0)* | NCBI's [ID Converter](https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/), asked by PMID when there is a usable one and DOI otherwise. Consulted *second* — the Europe PMC search returns the PMC ID and the free-PDF URL in one request, so asking the converter first would cost a request on every lookup or forfeit that URL. But it is consulted even when that search raised, since a second independent resolver is worth most exactly then. A record that is `status: error`, not `live`, or carries a PMC ID failing `PMC\d+` (ASCII digits, *0.11.0 — #472*) resolves to nothing | — |
| Tier 1c | A PMC ID is in hand — the caller's, or one either resolver found — and Europe PMC gave no body for it. Tried for each ID straight after its Tier 1a, so the caller's ID is asked of every source before anything supersedes it | `GET eutils…/efetch.fcgi?db=pmc&id={digits}&retmode=xml`, parsed by `JATSParser`. Europe PMC serves the corpus its `inEPMC` flag describes; NCBI serves PMC itself. A reply carrying neither body nor abstract — efetch's answer for an article whose publisher does not release XML — is treated as a failure, not as an abstract. When NCBI gives no body either, PMC's AWS Open Data bucket: the latest version's JATS as its record (`pmc_open_data_record()`) names it, checked against the record's md5 *(0.14.0 — #751)*. No version, record or JATS is an absence; a failed listing or record, a JATS answered other than 200, one not matching its md5, or one that cannot be parsed is a fault | `"ncbi_pmc"`, `"pmc_open_data"` |
| Tier 1c′ | A Tier 0 `pdf` entry was saved (or, with no cache or no `identifier`, left a URL with no failure) and no tier found JATS *(#739)* | Return it; Tiers 1d and 2 are skipped, since they would only fetch another PDF | `entry.source` |
| Tier 1d | A free PDF render URL was found | Take the first `fullTextUrlList` entry whose `site` is `"Europe_PMC"` *(0.12.0 — #494: Europe PMC also lists free PDFs on `PubMedCentral` (NCBI's host) and `Unpaywall` (a publisher's or repository's), and lists them **first** — all 440 records of a 1,400-record live draw carrying both — so the tier fetched another host's PDF under this label; an entry naming no site is refused, and a blank `url` is skipped for a later entry)*, with `documentStyle == "pdf"` and an accepted availability — `availabilityCode` `OA` or `F`, falling back to the `availability` display string (`"Open access"`/`"Free"`) only for an entry carrying no code; a present-but-unknown code is rejected outright — download and cache it | `"europepmc_pdf"` |
| Tier 2 | A usable `doi` given, or else a DOI on the Tier 1b search hit *(0.12.0 — #494: another site's free PDF is left to this tier, so a PMID-only caller reaches it here; the maintainer's choice)* | Unpaywall `GET .../{doi}?email=...`; picks `best_oa_location.url_for_pdf` or `.url`, else iterates `oa_locations`; downloads and caches | `"unpaywall"` |
| Tier 2′ | A Tier 0 `pdf` entry failed to download, and Tiers 1d and 2 found no PDF that downloaded *(#739)* | Return it: `pdf_url` and `pdf_download_failure` set, no file. A Tier 1d or Tier 2 PDF that also failed gives way to it, and the chain logs the *No full text found* WARNING, naming the cause | `entry.source` |
| Tier 3 | A Tier 0 `html` entry was held *(0.12.0 — #579)* | Return its URL | `entry.source` |
| Tier 3′ | A usable `doi` given | Return `https://doi.org/{doi}` | `"doi"` |
| Final | a usable `pmid` given | Return `https://pubmed.ncbi.nlm.nih.gov/{pmid}/`, the PMID canonical *(0.11.0 — #478; before it, a PMID now refused built this link from the value as passed)* | `"pubmed"` |
| — | no held `html` entry and no usable `doi` or `pmid`, and nothing was retrieved | `raise FullTextError` — `"No identifiers provided"` when nothing at all was given, otherwise `FullTextExhaustedError`, a message naming the missing fallback and summarising the failures, with its `faults` and `absences` *(0.13.0 — #565)* | — |

Within Tier 0, an `xml` entry is fetched and JATS-parsed into HTML, a `pdf` entry sets `pdf_url` and is downloaded into the cache, and ends nothing *(#739)*: JATS is the better text to process and a PDF the better one to show, so the JATS tiers still run, and a JATS result they find carries the PDF's `pdf_url`, `file_path` and any `pdf_download_failure`. With `fetch_pdf_with_jats` on (off by default, so JATS ends the search), a JATS result found without a saved PDF goes on to seek one: the caller's `pdf` entries if Tier 0 tried none, then the latest version's PDF in PMC's AWS Open Data bucket (`PMC_OPEN_DATA_BASE`, a public bucket NLM provides for programmatic access, read by the JATS's own PMC ID with no search; the article's versions and then the latest version's record, as `pmc_open_data_record()` reads them, so an article, record or PDF the bucket lacks is an absence, and a listing or record that fails counts as a failed search; the PDF is checked against the record's md5, a mismatch being `"checksum-mismatch"` *(0.14.0 — #750)*) *(#748: on 2026-11-12 the publisher's, Europe PMC's and Unpaywall's links to one CC BY article all answered a bot screen's 403 to bmlib, and the bucket served it)*, then Europe PMC's free PDF, only when its search itself resolves to the PMC ID the JATS came from (not the ID Converter), then Unpaywall; the first saved PDF goes on the JATS result, else the first failure that may pass, else a failed search's `"search-failed"`, else the first failure, so the cache's mark is kept exactly when the result's `pdf_failure_may_pass` is true, bar the seek limit *(#746: a 403 then a 503 reported the 403, final, while the JATS was marked)*. A download that fails for a cause that may pass (`FullTextResult.pdf_failure_may_pass`) is tried up to `PDF_BESIDE_JATS_ATTEMPTS` (3) times, waiting `PDF_RETRY_DELAY` (1 s), then twice that, and reports its last try's cause; a failed search that left no download that may pass is `"search-failed"`. A JATS found through the ID Converter after Europe PMC's search failed asks the search again for its PDF. When no PDF is saved and any failure may pass, the cache marks the JATS (`FullTextCache.save_pdf_retry`, holding the PMC ID it came from and a count), and a hit carrying the mark seeks the PDF again, one try per candidate, its search's and Unpaywall's faults on `tier_faults`, at most `PDF_SEEK_AGAIN_LIMIT` (3) hits. The hit counts itself in the mark before it seeks, and seeks only if that write succeeds, so a mark that cannot be updated (a read-only or full cache) still bounds the requests. The mark goes once a PDF is saved, every failure is final, a search answers with nothing to download, or the limit is reached; a hit that can try nothing (no `pdf` source, no DOI and no PMC ID) leaves it. Europe PMC's search has failed only when it raised: one that answered with an unusable field is neither sent again nor called failed. A cached JATS hit without the mark is served as it is *(#744)*. A saved PDF is returned only when no JATS was found, and a failed one only once Tiers 1a to 2 have come back empty-handed, a failed Tier 1d or Tier 2 download included *(#739: a `pdf` entry used to return at once, so a publisher's 403 hid the JATS Europe PMC serves)*. An `html` entry is held and becomes the result's `web_url` only once every later tier has failed to fetch text, ahead of Tier 3's DOI link — HTML sources are never fetched or cached. *(0.12.0 — #579: an `html` entry used to return at once and end the chain, so the `doi.org` and PMC-page links the PubMed fetcher gives every record put a publisher link ahead of Europe PMC's full text.)*

Every "downloads and caches" above is conditional on there being somewhere to put the file. When `fetch_fulltext()` was given no usable `identifier` (none, a blank one, or one set aside), or `service.cache is None` (see [the operational notes](#operational-notes)), the PDF tiers set `pdf_url` and stop there: no request is made and `file_path` stays unset. The tier still counts as having produced a result, so the chain does not fall through to the next one.

### Operational notes

- **No rate limiting.** The package sleeps for nothing and throttles nothing. Callers hitting Europe PMC, NCBI or Unpaywall in bulk must implement their own pacing. This matters most for NCBI: Tiers 1b′ and 1c add up to two NCBI requests per lookup that misses at Europe PMC, and NCBI enforces its limit — 3 requests/second per IP, or 10 with an `ncbi_api_key` — by blocking, where the other sources are more forgiving. Setting the key raises the ceiling; it does not add pacing.
- **No environment variables.** The two credential-like inputs are both constructor arguments: the Unpaywall contact email (also sent to NCBI as the `email` E-utilities parameter) and the optional `ncbi_api_key`. Neither is read from the environment.
- **One client per request.** Every HTTP call goes through an internal helper that opens a fresh `httpx.Client` with `follow_redirects=True`. There is no connection pooling across calls.
- **PDF download failure is non-fatal, and now reported (#68).** When a PDF cannot be downloaded or fails magic-byte validation, the result is still returned with `pdf_url` set, so the URL remains a usable fallback; only `file_path` is left unset. If a body-less JATS document was seen earlier in the chain, its abstract is merged into that result rather than discarded, so the caller gets an abstract plus a link instead of a bare link. Three distinct outcomes, previously all logged at `DEBUG` and so silent at every level above it, are now told apart:

  ```
  Could not download a europepmc_pdf PDF (HTTP 404; first seen at https://europepmc.org/articles/PMC1234567?pdf=render). The URL is left on the result, but there is no file and no extracted text. This is reported once — run with DEBUG logging to see every affected article.

  Could not download a unpaywall PDF (the response is not a PDF; first seen at https://.../landing-page). The URL is left on the result, but there is no file and no extracted text. This is reported once — run with DEBUG logging to see every affected article.

  Could not download a unpaywall PDF (ConnectError: ...). The URL is left on the result, but there is no file and no extracted text, and this will affect every article served this way. Further ConnectError failures will not be repeated.
  ```

  The first two — a non-200 response and a payload that fails magic-byte validation (Unpaywall's usual failure: a landing page rather than a PDF) — are server-side outcomes reported once per `(tier, cause)`, with the per-article detail staying at `DEBUG`. The level was set from a measured rate, not by taste, against a rule fixed beforehand: under 5% of attempts a per-article `WARNING` is affordable, at or above it a bulk run's log would be drowned exactly when it mattered. Measured with `scripts/sample_free_pdf_urls.py`: `europepmc` 0.7% failed (drawn before #494, so with the first free entry whatever its site — which host was not recorded), `unpaywall` 64.3% failed (14 of its 18 failures landing pages, the other 4 HTTP 403), `biorxiv` 0.7% failed — see CHANGELOG for the full figures and confidence intervals. The third — any exception, meaning the environment rather than the server (a lost network, a full disk) — needed no measurement, since it fails every article once it starts failing, and is reported once per `(tier, exception type)` regardless of the rate rule above. A failed cache *write* is reported through the cache-write warning below instead of either of these: `_save_pdf_to_cache` tells a failed write apart from a failed validation, so a read-only cache directory is never blamed on the publisher's bytes.

  **The key is the downloading tier — `europepmc_pdf`, `unpaywall` or `known_source` — not the `source` the message names.** For Tiers 1d and 2 those coincide, but a Tier 0 `source` comes from the fetcher's `FullTextSourceEntry`, and OpenAlex derives it from the location's venue display name: one distinct string per journal or repository. Keyed on that, the "reported once" above would be one warning *per article* over a bulk sync — potentially at the arbitrary-repository population Unpaywall draws from, which measured worst at 64.3%; Tier 0 shares that population for an OpenAlex-supplied link, though the one Tier 0 population actually sampled (bioRxiv, serving its own host) measured 0.7%. The venue still appears in the message text, so the first report names it.

  The message says the report is one-shot; it does not say the failure is common, and the difference is deliberate. Widening Tier 1d's availability allow-list (#79) made `europepmc_pdf` the dominant emitter of this line, and Europe PMC recorded **zero** server-side failures in the measurement above.

- **A swallowed bmlib defect is reported immediately, not only once the chain is fully exhausted (#72).** `TypeError`, `AttributeError`, `NameError`, `KeyError` and `IndexError` are held to mean a defect in bmlib itself rather than a remote-data or environment failure — `ValueError` and `SyntaxError` are deliberately excluded from that list, since `json.JSONDecodeError` *is* a `ValueError` and `xml.etree.ElementTree.ParseError` *is* a `SyntaxError`, and both of those are ordinary remote-data failures rather than bugs. The list is knowingly over-inclusive in the other direction: a malformed payload *can* provoke one of these — `data.get("resultList", {}).get("result", [])` raises `AttributeError` when Europe PMC returns a non-dict there — and the answer is that such a case is a missing shape check, which is a bmlib defect too. The message describes what happened rather than accusing the article. Previously, an exception of this shape was swallowed exactly like any other tier failure, so it surfaced only inside the exhaustion summary's "attempts failed" bucket (see below) — and that summary is consulted only on *total* exhaustion. An `AttributeError` from every PMC tier, with Unpaywall still healthy, therefore degraded a whole corpus from structured JATS to bare links while reporting success throughout. It now emits its own `WARNING` at the moment the exception is swallowed, independent of whether a later tier goes on to succeed:

  ```
  A full-text tier failed with AttributeError (no attribute 'has_body'), which bmlib does not raise deliberately — this is a defect, possibly provoked by an unexpected API response. Full text may be silently degraded for every article in this run while later tiers keep succeeding. Run with DEBUG logging for the traceback and please report it; further AttributeError failures will not be repeated.
  ```

  Once per `(service, exception type)`: a defect that hits one tier hits it for every article in the run, so per-article would be unreadable exactly when it mattered most, but a second, different defect still gets its own line rather than hiding behind the first.
- **PDF text extraction is best-effort and logged.** A missing `bmlib[pdf]` extra, a corrupt PDF, or a scan with no extractable text all leave `html` unset and emit a `WARNING`; a partial extraction is attached but flagged. Nothing here aborts a retrieval.
- **Extracted PDF text is not cached; it is re-derived.** Only body-carrying JATS HTML is written to the HTML cache, so a cached HTML hit always means full text. A cached *PDF* hit re-runs extraction on the local file, so a second `fetch_fulltext()` returns the same `html` and `content_kind` as the first.
- **A cached PDF keeps the abstract it was returned with** *(0.11.0)*. Where the retrieval cached a PDF while holding a body-less JATS abstract back — whether or not the PDF yielded text that time — the abstract is written to `abstracts/` beside the PDF, and a later PDF hit that yields no text — `convert_pdfs=False`, no `bmlib[pdf]`, a scan — returns it with `content_kind="abstract"`. Before this, that hit returned `content_kind="none"`, and since a PDF hit short-circuits the chain the abstract never came back (#305). It is never read on its own: without the PDF beside it, it is not a hit, so a later retrieval can still find the whole article.
- **An entry rendered by an older bmlib is re-fetched, and kept while the cache would still serve it** *(0.11.0, #172)*. The cache check asks, in its own order, whether what it would serve was rendered by an older renderer (see [FullTextCache](#fulltextcache)): a current (or newer) HTML entry is served at once; a stale one sends the article to the chain; only without HTML to serve is a stale abstract asked about (`stale_entries()`). So a stale abstract behind current full text costs nothing, and an unreadable one never costs that full text a lookup. A re-fetched article gets one `INFO` line saying why — after an upgrade, one per article with a cached HTML or abstract entry.
  - After the chain, the cache is read again with stale entries counted. If that ranks above what the chain returned, on `content_kind` (full text over extracted text over an abstract over nothing), or the chain found nothing at all, it is served exactly as the cache served it before the stamp existed (`source="cached"`). On a tie the chain's result is returned, being current.
  - A stale entry is deleted (`discard_stale()`) only once the cache would no longer serve it: a current entry has been written ahead of it, or what the cache serves now comes from the PDF. What the chain *returned* is not what it wrote — a body-less JATS abstract found while the PDF tier fails is returned but not cached, and full text may fail to be written — so a kept entry costs one retrieval per lookup and is retried, never content.
  - A read of the cache that fails after the chain means "could not tell": everything is kept, and it is reported per article at `WARNING` naming the exception, as an ordinary cache-read failure is, with the unreadable entry moved aside.
  - Falling through to the next entry would be wrong in both places a stale one can sit: a stale HTML entry beside a cached PDF would return the PDF for good, and a stale abstract beside a PDF hit would never be rendered again, since a PDF hit ends the chain.
  - Deleting the stale entries *before* the re-fetch — the first cut — made one failed re-fetch after an upgrade permanent, and deleting them on a comparison with what the chain returned — the second — lost the same abstract on a tie.
  - A discard that fails (a read-only cache directory) is reported with one `WARNING` per service, naming the first article and the exception. Such a cache can neither replace nor drop its stale entries, so it re-fetches its rendered articles on every lookup.
  - **This covers bmlib's own cache only.** HTML a downstream stored itself (`FullTextResult.html` in its own database, say) is not stamped, and the "a downstream holding cached full text should re-fetch" notes below still apply to it — compare against `RENDERER_VERSION` to decide.
- **Caching is opt-in per call.** The service normally holds a `FullTextCache`, but reads and writes only occur when a usable `identifier` is passed — not a blank one *(#485)*.
- **A cache directory that cannot be *created* does not fail construction.** When the service builds the default cache itself and the directory cannot be made — a file standing where it should be, a read-only parent, no determinable home directory — it emits one `WARNING` naming what was raised, sets `service.cache` to `None`, and retrieves without caching. Retrieval never needed a cache, so aborting there would have taken down a run that had every chance of succeeding. A cache you construct and pass in yourself still raises; see [FullTextCache](#fulltextcache).
- **Without a cache, a PDF is not downloaded at all.** This is the half of the degraded state worth knowing before you rely on it, and the `WARNING` above says so: a PDF is fetched *into* the cache, so with `service.cache is None` the download is skipped, `file_path` is never set, and `convert_pdfs` has nothing to extract from. A PDF-only article therefore comes back carrying `pdf_url` alone — lost content, not merely repeated network traffic. JATS full text is unaffected: it still parses and is still returned, only the write is skipped. The per-article line about the skipped download stays at `DEBUG`, since the construction warning already named the consequence; it is *not* gated on `convert_pdfs`, because `file_path` is lost whatever that flag says.
- **A cache that cannot be written to is reported once.** A read-only cache directory or a full disk does not fail a retrieval — the content is already in hand — but it means every later run re-fetches the whole corpus over the network. The first failed write emits a `WARNING` naming what was raised; the rest stay at `DEBUG`, since the cause is a property of the directory rather than of the article. HTML and PDF writes share the one warning, so a PDF-only corpus is not left silent. A failed write of the abstract kept beside a PDF has its own one-shot warning *(0.11.0)*, saying the PDF is still cached — it is not the directory-wide fault, and must not spend that warning. A failed write of the JATS XML has its own too *(0.12.0)*: `jats/` is created on first save, so an older cache whose root is read-only fails there while `pdfs/` writes fine, and the HTML (or abstract) rendered from it is then not cached either. So does the PDF mark *(#744)*: one that cannot be written is warned under `pdf-mark-write:<cause>`, one that cannot be removed under a `pdf-mark-delete` key, neither as the directory-wide fault.
- **A cache entry is never half-written.** Every write — HTML, PDF and the abstract beside a PDF — goes to a temporary file and are published with `os.replace`, so a write that fails partway leaves the previous entry — or nothing — rather than a truncated article. This matters because a truncated HTML file decodes perfectly and would then be served as `content_kind="fulltext"` from `source="cached"` on every later run, with nothing logged at any level: `quality/` would score a paper whose Methods and Results do not exist. Note the scope: this closes the window in which such an entry is *written*. It does not detect one already on disk — a truncation of English-language prose usually lands on an ASCII boundary and decodes fine — so a cache written by bmlib before 0.9.0 is best cleared once.
- **A cache entry that cannot be *read* does not fail the retrieval either.** An entry corrupted by something outside bmlib — a killed process, a manual edit, a filesystem fault — is reported with a `WARNING` naming the cache key and the exception type, and the retrieval chain runs as though the cache had missed. Unlike the write warning above this is emitted per article, because the cause is a property of that one file. The bad entry is not deleted, but it *is* renamed with a `.corrupt` suffix, which takes it out of the lookup path while leaving the bytes for you to inspect. Leaving it in place was not viable: only a re-fetch that returns JATS full text overwrites the HTML entry, so an article served as a PDF kept warning and re-downloading on every run — the undecodable entry is read first, so it hid the freshly cached PDF behind it. `clear()` sweeps the `.corrupt` files up.

### Telling a failure from an absence

Most papers have no free full text, and for those the chain legitimately ends at Tier 3 with a bare link. A caller who has lost the network, hit a bmlib bug or misconfigured the service gets a result of exactly the same shape — so `fetch_fulltext()` emits one `WARNING` whenever it comes up empty-handed, and that line carries the evidence needed to tell the two apart:

```
No full text found for doi=10.1/x pmid=456 — nothing was retrieved; 3 attempts failed (ConnectError)
No full text found for doi=10.1/x pmid=456 — nothing was retrieved; 3 sources had nothing
No full text found for doi=10.1/x pmid=456 — returning the abstract only; 2 attempts failed (OSError); 1 source had nothing
```

Read it in two halves. The first says what came back — one of three:

- `nothing was retrieved` — the chain fell through to a DOI or PubMed link.
- `returning the abstract only` — a body-less JATS document was held back earlier and is returned with the link hung off it.
- `nothing was retrieved and there is no link to fall back on` — no usable `doi` or `pmid`, so there is nothing to degrade to and `fetch_fulltext()` raises `FullTextExhaustedError` after this line.

The second half sorts what happened into two buckets, and only one of them is worth acting on:

- **`N sources had nothing`** — that many sources answered, and answered that they hold no free full text. This is the ordinary outcome for a paywalled paper, and a corpus of these lines is not a problem.
- **`N attempts failed (types…)`** — that many attempts could not get an answer. `ConnectError` or `ReadTimeout` across a corpus is a network or firewall problem; a bare `FullTextError` is a source returning a 5xx or unparseable data, or a caller identifier refused before any request (a malformed `pmc_id`, or a refused `pmid` or `doi` — each with its own `WARNING` naming it); `TypeError` or `AttributeError` is a bug worth reporting. A bug of that shape does not wait for this summary to say so: it gets its own immediate `WARNING`, described under "Operational notes" above, the moment it is swallowed — which is what lets it surface even when a later tier goes on to succeed and this exhaustion summary is never reached.

The two are decided by exception class, not by wording: `FullTextUnavailableError` (a subclass of `FullTextError`) is what a source raises when it answered and has nothing, and a source that reports an absence by *returning* is counted in the same bucket. So an Unpaywall 404 and an Unpaywall 503 no longer look alike.

The word is **attempts**, not tiers: Tier 0 makes one attempt per fetcher-supplied source, so the number is not bounded by the chain's eight tiers. Which attempt failed, and its traceback, stays at `DEBUG` on `bmlib.fulltext.service`.

`no attempt reported a failure` is the remaining case: nothing raised and no source reported an absence, which happens when every attempt returned something — a body-less JATS document, say — rather than failing.

A successful retrieval emits no *exhaustion* warning. It may still warn about something else: a cache it could not write to, or a PDF whose text would not extract.

---

## FullTextResult

Result of a full-text retrieval attempt.

```python
@dataclass
class FullTextResult:
    source: str                    # see table below
    html: str | None = None        # Rendered article HTML
    pdf_url: str | None = None     # Open-access PDF URL
    web_url: str | None = None     # Publisher / PubMed website URL
    file_path: str | None = None   # Local cached file path
    content_kind: ContentKind = "none"   # what `html` actually is
    jats_xml: bytes | None = None  # the JATS `html` was rendered from *(0.12.0)*
    pdf_download_failure: str | None = None  # why a PDF tier left no file *(0.12.0)*
    pdf_extraction_failure: str | None = None  # why its text did not extract *(0.13.0)*
    tier_faults: list[str] = []    # faults the chain swallowed before it *(0.13.0)*
```

### `tier_faults` *(0.13.0)*

The type names of the faults the tier chain swallowed before this result, in
the order they happened (#603) — the names the *No full text found* WARNING
lists, which is logged only when the chain comes back empty-handed. A tier
returns as soon as it has a result, a Europe PMC or Unpaywall PDF tier as soon as it has a URL, so a
PDF returned (or failed to download, see `pdf_download_failure`) while Europe
PMC's and NCBI's JATS both answered 503 carries `["FullTextError",
"FullTextError"]`: the better sources were down, and a retry may do more than
fetch the same PDF. Set on every result the chain returns — full text, a PDF,
an abstract, a link — and an empty list where nothing failed. A source
answering that it has nothing is not a fault and is not listed, nor is a
caller's PMID, DOI or PMC ID refused before any request: the WARNING counts
it, but no retry changes the caller's own input. A cache hit
carries none, no chain having run for it, except the search's when a JATS
hit's PDF is sought again (#744); a stale rendering served because
the re-fetch came back with less carries the re-fetch's faults, which are why
it was served. Rust's `FullTextResult` has the same field,
`Vec<String>`; a non-200 is `"FullTextError"` in both languages, a transport
failure is httpx's own name (`"ConnectError"`, `"ReadTimeout"`) in Python and
`"TransportError"` in Rust.

### `pdf_download_failure` *(0.12.0)*

Why a PDF tier (a fetcher-supplied PDF, Europe PMC's render, Unpaywall) that
tried to download `pdf_url` came back without a `file_path` (#594), so a free
PDF a retry may fetch is not mistaken for a bare link. Since #739 it can also
sit on a JATS full-text result, describing the PDF that rides on it:

| Value | What happened |
|-------|---------------|
| `"http-<status>"` | The server answered with that non-200 status (`"http-503"`) |
| `"not-a-pdf"` | It answered 200 with a body that is not a PDF — often a landing page or a bot wall |
| `"request-failed"` | The request failed before any answer: a timeout, a reset, DNS. In Python, also a defect in bmlib itself, which a retry will not cure |
| `"write-failed"` | The PDF arrived and the cache could not save it |
| `"checksum-mismatch"` | Only from PMC's Open Data bucket: the PDF's bytes do not match the md5 its record gives *(0.14.0 — #750)*. A transfer cut short or a copy being replaced gives one, so it may pass |
| `"search-failed"` | Only beside JATS, with `fetch_pdf_with_jats`: the search for a PDF (Europe PMC's, PMC Open Data's listing or record, Unpaywall's) failed, and no download was tried *(#744)* or none that failed may pass *(#746)*; a `pdf_url` beside it is a download that failed finally, its cause in the INFO log line |

`pdf_failure_may_pass` *(#744)* says whether a later try may get the PDF:
true for the causes an outage gives, `"request-failed"`, `"search-failed"`,
`"checksum-mismatch"` *(0.14.0 — #750)*, `"http-408"` *(#746)*, `"http-429"` and any `"http-5xx"`, false otherwise
and for `None`. Some true ones never pass (a bot wall's 503; in Python a
defect in bmlib is `"request-failed"` too), which is why the retries and
second looks are bounded (`tests/fixtures/pdf_failure_may_pass.json` holds
the rule for both languages).

`None` when the PDF was cached, and when no download was attempted at all —
no cache, or no `identifier` to key one by — which, like every non-PDF tier,
leaves `pdf_url` alone on the result as before. Rust's `FullTextResult` has
the same field, `Option<String>`, with the same values.

### `pdf_extraction_failure` *(0.13.0)*

Why extracting the text of the cached PDF failed (#604), as a
[`PDFErrorKind`](#pdf-conversion) value, so a caller can tell *this PDF is
damaged, look for another copy* from *the engine failed, retry*:

| Value | What happened |
|-------|---------------|
| `"encrypted"`, `"unreadable"` | The file's fault: it needs a password, or is damaged, truncated or unsupported. Another copy is the remedy |
| `"engine"` | Not the file's: the same PDF may read later or elsewhere. Also a failure the backend did not place, and any exception while converting or rendering the text (a cache file that vanished included) |
| `"cancelled"`, `"timed-out"` | A limit the backend was given was reached. `FullTextService` gives the built-in backend none, so only a third-party converter can report these |

`None` when the text was extracted, when no extraction was attempted
(`convert_pdfs=False`, an earlier tier's text, no PDF backend usable — that
one is warned about once), and when the PDF opened and yielded no text, a
scan, which is not a failure. Rust's `FullTextResult` has the same field,
`Option<String>`, with the same values; there `PdfExtractError::Conversion`
carries the `PdfError` whose kind it is, and a `PdfText` with `success`
false, which names no kind, is `"engine"`.

### `jats_xml` *(0.12.0)*

The JATS document `html` was rendered from, byte for byte as served, so a
caller can build its own structure from it rather than parse bmlib's HTML
back (`JATSParser(result.jats_xml)` reads the bytes as expat does, in UTF-8,
UTF-16, UTF-16LE, UTF-16BE, ISO-8859-1 or US-ASCII, and refuses any other
declared name, as Rust does, #762; both keep the bytes as served, so
`jats_xml` need not be UTF-8). Set for `"fulltext"` and `"abstract"`
results that came from JATS, including a cache hit on an HTML entry, or an
abstract beside a PDF, this version wrote. `None` for extracted PDF text, a
link, and a cache hit on an entry an earlier bmlib wrote or whose XML cannot
be read back (it is served, not re-fetched; an unreadable XML is warned about
and moved aside). A PDF's own bytes are the file at `file_path`, which needs a
cache and an `identifier` as any PDF download does.

### `content_kind`

`html` being set does **not** mean you have the article. `content_kind` says
which of three quite different things it holds:

| Value | `html` holds | Notes |
|-------|--------------|-------|
| `"fulltext"` | A JATS document that had a `<body>` | The real thing |
| `"abstract"` | A body-less JATS rendering — abstract and metadata only | Returned only as a last resort, when no tier found the article. Never cached as full text; kept only beside a cached PDF, and read back only on a hit on that PDF which yields no text *(0.11.0)*. `web_url` is attached so the reader has somewhere to go |
| `"extracted"` | Prose recovered from a PDF | No figures, tables or layout, and possibly not every page — `pdf_url`/`file_path` remain worth offering |
| `"none"` | Nothing — `html` is `None` | |

Code that scores, summarises or analyses an article should check
`content_kind == "fulltext"` rather than `if result.html`. Some publishers
(medRxiv among them) serve a JATS document made of `<front>` and `<back>`
alone: it returns HTTP 200 and parses cleanly, but there is no article in it.

The `source` values the service can emit:

| `source` | Meaning | Typically populated |
|----------|---------|---------------------|
| `"cached"` | Served from the disk cache | `html` or `file_path` |
| *fetcher name* | A Tier 0 `FullTextSourceEntry` — the entry's own `source` string, e.g. `"biorxiv"`, `"medrxiv"`, `"pmc"`, `"publisher"` | `html`, or `pdf_url` (+ `file_path`), or `web_url` |
| `"europepmc"` | JATS XML from Europe PMC, rendered to HTML | `html` (+ `pdf_url`/`file_path` of a PDF riding on it, #739) |
| `"europepmc_pdf"` | Free PDF render URL from Europe PMC | `pdf_url` (+ `file_path` if cached) |
| `"ncbi_pmc"` | Tier 1c — NCBI's own copy of the PMC article, via E-utilities `efetch`. Distinct from a Tier 0 entry whose fetcher named itself `"pmc"` | `html` (+ `pdf_url`/`file_path` of a PDF riding on it, #739) |
| `"pmc_open_data"` | Tier 1c — the PMC article's JATS from PMC's AWS Open Data bucket, when Europe PMC and NCBI gave no body *(0.14.0 — #751)* | `html` (+ `pdf_url`/`file_path` of a PDF riding on it, #739) |
| `"unpaywall"` | Open-access PDF located via Unpaywall | `pdf_url` (+ `file_path` if cached) |
| `"doi"` | DOI resolution fallback | `web_url` |
| `"pubmed"` | PubMed landing-page fallback | `web_url` |

The dataclass comment lists only `europepmc`, `unpaywall`, `doi`, `pubmed`, `cached`; treat the table above as authoritative, since Tier 0, Tier 1c and Tier 1d also emit values.

---

## FullTextSourceEntry

A known full-text source URL discovered by a publication fetcher, consumed by `FullTextService` as Tier 0.

```python
@dataclass
class FullTextSourceEntry:
    url: str
    format: str                    # "pdf", "xml", "html"
    source: str                    # e.g. "biorxiv", "medrxiv", "pmc", "publisher"
    open_access: bool = True
    version: str | None = None     # e.g. "preprint", "accepted", "published"

    def to_dict(self) -> dict[str, Any]: ...
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FullTextSourceEntry: ...
```

`to_dict()` omits `version` when it is falsy. `from_dict()` defaults `open_access` to `True` and `version` to `None`.

```python
from bmlib.fulltext import FullTextService, FullTextSourceEntry

sources = [
    FullTextSourceEntry(url="https://.../v1.full.pdf", format="pdf", source="biorxiv"),
    FullTextSourceEntry(url="https://.../v1.source.xml", format="xml", source="biorxiv"),
]

# The XML entry is tried first regardless of list order.
result = FullTextService(email="me@example.com").fetch_fulltext(
    fulltext_sources=sources,
    doi="10.1101/2024.01.01.573000",
)
```

---

## JATSParser

SAX-based parser for JATS (Journal Article Tag Suite) XML, the standard format used by PubMed Central and Europe PMC. Ported from the Swift BioMedLit library. It is the only public symbol in `jats_parser`.

```python
class JATSParser:
    def __init__(self, data: bytes, known_pmc_id: str = "") -> None: ...

    def parse(self) -> JATSArticle: ...
    def to_html(self) -> str: ...
```

| Parameter | Type | Description |
|-----------|------|-------------|
| `data` | `bytes` | Raw JATS XML content — **bytes, not `str`** |
| `known_pmc_id` | `str` | Optional PMC ID, used to resolve a figure's or table's `<graphic>` href at render time. A bare numeric ID is prefixed with `PMC` |

**Encodings** *(#762)*: the bytes are decoded as expat decodes them, by the byte-order mark and the XML declaration, in the six encodings expat knows itself: UTF-8, UTF-16, UTF-16LE, UTF-16BE, ISO-8859-1 and US-ASCII. Any other declared name (`windows-1252`, `latin1`, `utf8`, `Shift_JIS`, …) raises `xml.sax.SAXParseException` before expat reads the document; before, it raised `LookupError` or `ValueError`, or was read through a Python codec. The Rust port's `jats_reader::decode` follows the same rule. Apart from the XML declaration at the very start, a processing instruction whose target is `xml` in any case (`<?XML …?>` anywhere, `<?xml …?>` after the start) is refused, as expat refuses it; Rust's reader refuses it too *(unreleased, #850)*.

**Security:** external entity loading is disabled on the SAX parser (`feature_external_ges` and `feature_external_pes` are both set to `False`), so hostile XML cannot pull in external resources.

**Performance:** `parse()` and `to_html()` each run a *fresh* SAX pass over the stored bytes. Calling both on the same instance parses the document twice — use `parse_with_html()`, which parses once and returns `(JATSArticle, str)`.

### `parse()` → `JATSArticle`

Returns a structured `JATSArticle` containing all parsed metadata, abstract sections, body sections, figures, tables, and references.

### `to_html()` → `str`

Returns an HTML string with semantic markup:
- `<h1>` title, `<h2>` section headings
- `<p class="authors">` with author list
- `<p class="journal-info">` with journal, volume, year
- `<p class="identifiers">` with linked DOI, PMC, PMID
- `<h2>Abstract</h2>` with `<strong>` section labels
- `<h2>`–`<h6>` for nested body sections
- `<figure>` with `<img>`, and a `<figcaption>` where the deposit carries a label or a caption, for figures
- `<div class="table-container">` with `<table>` for tables, or an `<img>` where the table was deposited only as an image
- `<ol class="references">` for bibliography

**Which rendering this is has a number** *(0.11.0, #172)*:
`bmlib.fulltext.jats_parser.RENDERER_VERSION`, bumped with any change that can
move this output for any document. `FullTextCache` stamps every rendered entry
with it, so a bump re-fetches what the cache holds rather than serving the
superseded rendering; a downstream storing the HTML itself can record it beside
the HTML for the same purpose. An abstract section's title is
whitespace-normalised, as a body section's is *(0.12.0, #514)*.
So is an exhibit's, a formula's, a reference's and a footnote's `<label>`, and
the journal title: a no-break, thin or hair space the publisher put between
`Figure` and `1` reads as a plain space, as it already did in a caption
*(0.12.0, #516)*. So is a cited `<source>`, the journal a reference names
*(0.12.0, #518)*. A `<break/>` is white space between the words beside it
*(unreleased, #868)*: `Recruiting<break/>NCT04248998` in a table cell read
`RecruitingNCT04248998`, and the same in a title, a heading, an affiliation
and a cited field. A word broken there after a hyphen or a slash goes on
(`anti-<break/>inflammatory` reads `anti-inflammatory`), and in a table cell
the minus sign on a marker keeps its space (`ER-<break/>42` beside an `ER+`
reads `ER- 42`) *(unreleased, #874)*. The paragraphs, list items, labels and
titles inside one table cell are parted too: `<p>64 (8.5)</p><p>67 (9.6)</p>`
read `64 (8.5)67 (9.6)`. A word broken over two paragraphs goes on, as at a
`<break/>` *(unreleased, #877)*. Table cells with text past the first rows'
width are no longer cut, and several `<table>`s in one `<table-wrap>` render as
one `<table>` each *(unreleased, #873)*. A `rowspan` is read: its cell's text
stands in every row it covers *(unreleased, #885)*. The digits of a `<sup>` or
`<sub>`, with at most one sign, are printed as Unicode's own characters:
`10<sup>3</sup>` reads `10³`, where it read `103`, and `Ca<sup>2+</sup>` reads
`Ca²⁺`; any other script (`1,2`, `a`) is run into the text beside it
*(unreleased, #952)*. `RENDERER_VERSION` is **13** at this writing: 4 for
#497's `associated-data` section, 5 for #514, 6 for #516, 7 for #518, 8 for a
`<role>` that is no part of the name it sits in, 9 for #868 and #874, 10 for
#877, 11 for #873, 12 for #885 and 13 for #952 (8 to 13 unreleased), so a cache
written by an earlier release is re-fetched once after an upgrade.

**An exhibit the publisher did not number is rendered without one** *(changed,
0.11.0 — #162)*. `to_html()` used to fill a missing `<label>` with
`Figure {i + 1}` / `Table {i + 1}`, which states a number the document does
not carry — and, being the *index*, collides with a real one: a paper whose
first figure is an unnumbered schematic rendered two exhibits as `Figure 1`.
Measured on the committed recent corpus, 121 exhibits of 7,058, in 83 of 997
articles, carry no `<label>` of their own. Such an exhibit now renders its caption
and content with no heading, the `<img>` `alt` falls back to the caption and
then to the empty string, and the `<figcaption>` is omitted where the deposit
gives it nothing to hold. The anchor id keeps its `fig{i + 1}` fallback — that
is a link target this renderer owns, not a claim about the document. This is
the rule `to_html()` already applied to an unsectioned `<body>`, whose prose
is rendered with no heading because none is invented — it simply was not
applied to exhibits. **A downstream holding cached full text should
re-fetch**; the change reaches the HTML `FullTextService` caches.

### `parse_with_html()` → `tuple[JATSArticle, str]`

Parses once and returns both representations. Prefer this over calling
`parse()` and `to_html()` in turn, which runs two SAX passes over the same
bytes. The service uses it to render a document and check `has_body` in one
pass.

### Supported JATS elements

| JATS element | Parsed as |
|-------------|-----------|
| `front/article-meta` | Title, year, volume, issue, pages and identifiers, each at its own path — see below *(0.11.0, #254, #259, #152)*; the `<elocation-id>` locator *(0.11.0, #265)* |
| `front/journal-meta` | Journal title, in a `<journal-title-group>` or bare — see below |
| `contrib-group` / `contrib` | Authors — the role may be declared on either, see below |
| `abstract/sec/title/p` | Structured abstract sections |
| `body/sec/title/p` | Body sections with nesting |
| `body/p` (no enclosing `<sec>`) | A titleless body section — see below |
| `fig/graphic/label/caption` | Figures, keeping the `<graphic>` href as deposited |
| `caption/title` + `caption/p` | Caption text, space-joined in document order |
| `table-wrap/thead/tbody/tr/th/td` | Tables (rendered as HTML `<table>`) |
| `table-wrap/graphic` | A table deposited as an image — see below |
| `ref-list/ref/element-citation` | Structured references |
| `ref-list/ref/mixed-citation` | Structured references, plus the deposited string — see below |
| `ref-list/ref/citation` (NLM 2.x) | Structured references, plus the string where the deposit is typeset — see below *(0.11.0, #390)* |
| `ref-list/ref/nlm-citation` (NLM 3.0) | Structured references, as `element-citation` *(0.11.0, #390)* |
| `p/mixed-citation`, `p/citation` outside a `<ref>` | A `<mixed-citation>`, or a typeset `<citation>`, is printed in the sentence; an element-only one is counted — see below *(0.11.0, #391, #255)* |
| `inline-formula` / `disp-formula` | Formulas, as one chosen encoding — see below *(0.11.0, #147)* |
| `bold/italic/sub/sup/monospace` | Inline formatting; a `sub` or `sup` of digits as Unicode's characters *(unreleased, #952)* |
| `break` | White space between the words beside it, wherever they land; nothing directly after a word's hyphen or slash, unless the hyphen is the minus sign on a marker *(unreleased, #868, #874)* |
| `xref` | Cross-reference anchor links |
| `sub-article`, `response` | **Ignored** — a whole article of its own, see below |
| `sec[@sec-type="associated-data"]` | **Ignored** — Europe PMC's injected copy of the supplementary legends and data-availability statement, see below *(0.12.0, #497)* |

> **The contributor role may be declared on the group.** JATS spells it two
> ways: `<contrib contrib-type="author">`, and `content-type="author"` on the
> enclosing `<contrib-group>` with bare `<contrib>` children. The second is the
> dominant form in PMC — reading only the first dropped every author from
> roughly three open-access articles in five *(0.11.0, #111)*. A
> contributor's own `contrib-type` decides on its own, so an `editor` inside an
> author group stays an editor and an `author` inside an editor group is still
> collected; only a `<contrib>` declaring nothing inherits the group. A group
> naming any other role is taken at its word, so the `content-type="editor"`
> group that commonly sits beside the author group does not become authors.
> Those two rules are the ones #111's sample earns; the remaining three rest
> on convention, the sample carrying no instance of any of them. A group
> declaring nothing inherits the group enclosing it, and at the outermost
> level that means authors; an empty attribute (`contrib-type=""`) counts as
> declaring nothing rather than as declaring "not an author"; and the
> comparison folds case, which the JATS Tag Library asks for on its
> `@article-type` page (*"JATS recommends a case-insensitive search for such
> values"* — written of a different attribute, so precedent rather than
> citation), which matches the module's own habit of folding `pub-id-type`,
> and which cannot cost anything: a role that is not `author` in any casing
> is excluded either way, while an unfolded `Author` drops the group.
>
> The enclosing role is a *stack*, because `<collab>` may contain a
> `<contrib-group>` — a collaboration's member roster. Innermost declared
> wins, so a bare roster inside an `editor` group stays editors. Held as one
> value, the roster's close cleared the enclosing group's declaration and its
> remaining members were collected as this article's authors.
>
> The **contributors themselves are a stack for the same reason**
> *(0.11.0, #120)*: that roster means a `<contrib>` opens inside another,
> so a single builder was overwritten by each member and the collaboration's
> own end tag found nothing to build. A contributor is listed where its
> `<contrib>` *opened* rather than where it closed, which is what keeps a
> consortium ahead of the members it encloses.

> **The article's own metadata is read only where the article deposits it**
> *(0.11.0, #254, #259, #152)*. `title` comes from `front/article-meta/title-group`,
> `year` from `front/article-meta/pub-date`, `volume`, `issue` and `pages`
> from `<volume>`, `<issue>`, `<fpage>` and `<lpage>` directly in
> `front/article-meta`, the identifiers from `<article-id>` there, and
> `journal` from `front/journal-meta` (inside a `<journal-title-group>` or,
> as NLM 2.x deposits it, bare). The JATS wrappers are honoured — a year in
> `<pub-date><string-date>`, a volume or issue in `<volume-issue-group>` —
> and so is a value deposited bare in the article's own container. What else
> of those names is nested inside `<article-meta>` is not read: another work's
> (a `<related-article>` used to give an editorial, correction or commentary
> the related paper's title, and a back-file article its companion's; a citation in a retraction notice's abstract gave the notice
> the retracted paper's title, volume and issue), or a `<history>` date. Two
> consequences to know: `pages` is blank for an article paginated by
> `<elocation-id>` alone, where a citation's or related article's range used
> to fill it — its locator is `elocation_id` instead *(0.11.0, #265)* —
> and `year` is blank where no `<pub-date>` carries one — no other
> date stands in. **A downstream holding cached full text should
> re-fetch**; the `<h1>` and the journal line of the cached HTML move with
> the fields.

> **Authors, abstracts and reference fields are the owning work's too**
> *(0.11.0, #266, #258, #270, #267, #271)*. `authors` is read from the
> `<contrib-group>` at `front/article-meta` (and the rosters and roles inside
> it, as before) — not the journal's editors in `<journal-meta>`, a
> `<supplement>`'s or a `<sec-meta>`'s contributors — and never from a name
> printed in a contributor's `<bio>` or `<author-comment>`.
> `abstract_sections` is read from an `<abstract>` directly in
> `front/article-meta`; an object's own abstract (a
> `<supplementary-material>`'s, a figure's) is routed as that object's other
> prose is, and no longer erases the article's when it sits inside it. A
> reference's structured fields are its cited work's, never those of a
> `<related-object>` or `<related-article>` nested in the citation, nor of a
> citation nested in its `<annotation>` or `<fn>` (or a `<td>` of its
> `<alternatives>`), which cites another work and is printed once, inside the
> citation's own string where that citation writes one — a
> `<mixed-citation>`, or a typeset `<citation>` *(0.11.0, #414)*.
> And a
> related work's parts stay in the text that prints them — a retraction
> notice keeps the retracted paper's title in its sentence, a reply keeps the
> work it answers in its own `title`.

> **A title does not carry a note or its marker** *(0.11.0, #423)*. A
> footnote `<xref>` (`ref-type` `fn`, `table-fn`, `author-notes` or
> `author-note`) used to end the article's own `title`, and the `<h1>` of the
> cached HTML, with its marker (`'…COVID-19☆'`): 88 of 8,118 served
> articles, 626 of 97,909 archive. A reference's `article_title` and `source`
> leave out the same markers and any `<fn>` deposited inside them, a note set
> off by spaces leaving one space where it stood. A `<mixed-citation>`'s or
> typeset NLM `<citation>`'s `citation` string still prints both where they
> were typeset, and body prose keeps a marker after the value it annotates. A
> superscript carrying no `<xref>` (`<sup>☆</sup>`) is kept, since nothing
> tells it from `<sup>2+</sup>` (0 served and 5 archive own titles end in
> one; a `<sup>` wrapping the `<xref>` leaves with it).

> **A name does not carry a cross-reference marker or a member roster**
> *(0.11.0, #425, #429)*. Any `<xref>` inside a `<collab>`,
> `<string-name>`, `<surname>` or `<given-names>` used to end the name with
> its marker. A cited `<collab>` holding only a footnote marker became the
> author `'*'`, and a consortium's name read `'ASPREE Study Group2'`. A
> consortium carrying its member roster (`<collab><contrib-group>`) took the
> members' markers, ORCIDs, affiliations and degrees into its own `collab`
> value. Both are cut from the name, own and cited: 24 own `collab` values in
> 23 of 8,118 served articles and 174 in 144 of 97,909 archive, and 9 cited
> authors in 2 archive articles. A `<mixed-citation>`'s `citation` string
> still prints a marker where it was typeset, a title holding a name keeps
> that name's cross-reference (the title rule cuts notes alone), and a
> superscript carrying no `<xref>` (`JMP® Pro`) stays. A `<surname>` or
> `<given-names>` the cut would leave empty keeps its deposited text. A
> consortium's own `<aff>` is cut the same way *(0.11.0, #145)*:
> `<collab>WHO<aff>Geneva</aff></collab>` is the contributor `WHO` with the
> affiliation `Geneva`, and a cited one is the author `'WHO'` in
> `references[].authors` (0 measured in either artifact).

> **`year` is a date the article was published** *(0.11.0, #261)*. Among
> the article's own `<pub-date>` elements the first deposited still decides,
> but a date whose declared type (`@pub-type`, or the JATS 1.1+ `@date-type`)
> ends `-submitted` or `-release` is passed over: PMC deposits
> `nihms-submitted`, the day an author manuscript reached NIH, and
> `pmc-release`, the day its embargo lifts, and either used to become the
> stored year. The year moves for 183 of 8,118 served and 456 of 97,909
> archive articles, and to blank for none — but where an article's only dated
> `<pub-date>` names such a date, `year` is blank and the parser says so at
> WARNING (0 articles measured). Which of several *publication* dates should
> decide — the electronic one or the issue's — is open as #273: today it is
> whichever the depositor put first, which in back-filled material is the
> issue's and in recent material the electronic one.

> **An empty repeated `<fpage>`, `<volume>` or `<issue>` keeps the value
> before it** *(0.11.0, #272)*. Those arms are last writer, so an empty
> second element used to blank a good value (and a page range its `<lpage>`
> half with it). `<lpage>` and `<elocation-id>` already refused one. Beside
> that, an `<lpage>` now completes only the range its own `<fpage>` opened, so
> a second one no longer extends a closed range to `100-101-201`, and one that
> completes no open range is counted and reported at WARNING rather than
> dropped in silence. Both shapes are invalid markup no measured article
> deposits, so nothing moves and the line is prospective.

> **A `<sub-article>` is a different article, and is skipped entirely**
> *(0.11.0, #110)*. JATS lets one carry a complete `<front>` and `<body>`
> of its own. PLOS was observed depositing each peer-review round that way,
> and PLOS, eLife, BMJ Open and F1000 all publish review histories as a
> matter of policy — but peer review is not the only use: `<sub-article>`
> also carries the alternative-language full text (SciELO's
> `article-type="translation"`), meeting abstracts, and Europe PMC's own
> injected `associated-data` block, which is absent from PMC's copy of the
> same record. Nothing inside a `<sub-article>` or a `<response>` reaches
> `JATSArticle`: not its DOI (a review round's is real and resolvable, so it
> fails silently rather than 404ing), not its title, not its authors, not its
> abstract, not its references, not its figures or tables, and not its prose.
>
> The suppression is **structural** — by element and by depth, never by
> `article-type`. That attribute is `CDATA #IMPLIED`, its four published
> vocabularies disagree, and publishers deposit values in none of them
> (eLife's `decision-letter`, the F1000 platform's `response`), so no
> allow-list of types could decide it correctly. The set of two elements is
> complete for the same structural reason: of JATS's ~295 elements exactly
> three admit `<front>`/`<front-stub>` and `<body>`, and the third is
> `<article>` itself.
>
> Nested articles nest, so the suppression counts depth rather than setting a
> flag, and it applies to the opening tags as well as the closing ones: an
> open leaves parser state behind, which for a nested article placed before
> the article's own `<body>` cost the article its whole body. Character data
> is guarded separately, since it is delivered by neither handler.
> Sub-article prose does not count towards [`has_body`](#jatsarticle), and
> [`suppressed_nested_articles`](#jatsarticle) reports how many were skipped
> — without it the removal is invisible, because `has_body` and
> `content_kind` report only *total* loss.
>
> **Europe PMC now injects the `associated-data` block as a `<sec>`**
> *(0.12.0, #497)*: a `<sec sec-type="associated-data">` at the end of
> `<body>`, holding a copy of every `<supplementary-material>` and of the
> data-availability section, so each legend and the statement reached
> `body_sections` and the cached HTML twice. It gets the same suppression,
> its own `</sec>` included, but keyed on its `sec-type` — the one exception
> to the structural rule above, because that value is Europe PMC's and no
> publisher's (0 of the 97,909 articles of PMC's
> `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` package carry it). It is
> not counted in `suppressed_nested_articles`, not being a nested article.
> In a live draw of 300 articles (2026-10-18), 41 carried it, and all 117 of
> their paragraphs were verbatim paragraphs of the article's own `<body>`.
>
> This does **not** protect [`bmlib.transparency`](transparency.md), which
> fetches and regexes the raw XML itself and never sees `JATSParser` output.
> That module makes the same rule for itself, on the raw string — see [The
> full text is the article's
> own](transparency.md#the-full-text-is-the-articles-own) *(0.11.0)*.
> Change one and read the other.

> **`<sec>` is optional inside `<body>`.** Prose in bare `<p>` children of
> `<body>` is collected into a `JATSBodySection` with an empty `title` — no
> heading is invented, so `to_html()` renders the paragraphs without one.
> Loose prose is flushed at each `<sec>` boundary, so an article that mixes
> the two keeps its document order and real sections stay top-level rather
> than becoming subsections of the loose prose. Such paragraphs count towards
> [`has_body`](#jatsarticle); empty ones are dropped, so a `<body>` holding
> only whitespace still reports no body.

> **`<sec>` is optional inside `<back>` too** *(0.11.0, #224)*. `<ack>`,
> `<notes>`, `<fn-group>`, `<app>`, `<glossary>` and `<bio>` routinely hold a
> `<p>` directly, and that prose was dropped — which is where funding
> acknowledgements and competing-interest statements live, so a reader was
> blind to declarations the article did make. It now reaches `body_sections`
> as its own untitled section, flushed at `</back>` exactly as `<body>`'s is
> at `</body>`. Each container keeps its own pending section, so body prose
> and back matter cannot be joined.
>
> **It does not count towards [`has_body`](#jatsarticle)**, which still counts
> `<body>` prose alone: an article that is front matter plus back matter is
> not an article, and `FullTextService` must go on looking for the real one.
>
> **`<ref-list>` is the one refusal.** A `<ref>`'s `<note>` and a
> `<ref-list>`'s own `<p>` are bibliography apparatus — *"Faculty Opinions
> Recommendation"*, *"Papers of special note have been highlighted as: ..."*,
> bare DOI fragments — and appending them to `body_sections` would put
> paragraphs in the article that the publisher never wrote there. They stay
> dropped, which is 0.40% of the paragraphs offered to this branch, and the
> parser logs one WARNING per article naming how many. The rule applies where
> no section is open, so a `<ref-list>` inside a `<back>` `<sec>` is not
> refused; that shape measures 0 of 8,118 served articles.
>
> Measured over the 8,118 served articles of Europe PMC's OA package
> `PMC10030002_PMC10040000.xml.gz`: **5,990 (73.8%) gain at least one such
> paragraph**, 40,342 in all. Over the 97,909 articles of PMC's
> `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`, 82,058 (83.8%) and
> 541,481. Both are counted inside the routing rather than by walking the
> markup, so they exclude paragraphs this branch never reaches. Diffed against
> the previous behaviour over the served package, prose moves in 5,990 of
> 8,118 articles and every move is an insertion — nothing is lost or altered,
> and `has_body`, `figures`, `tables`, `references` and `abstract_sections`
> move in none of them. **`html_content` moves in all 5,990**, so a caller
> holding cached full text should re-fetch.
>
> **A `<glossary>`'s section carries its heading** *(0.11.0, #231)* —
> see the entry on container headings below. It did not when this routing
> first landed, which was the part of the gain that was not unambiguously an
> improvement.

> **Front matter reaches the article too** *(0.11.0, #230, #234)*.
> `<front>` holds prose that is not metadata: JAMA deposits
> *"Funding/Support"* and *"Role of the Funder/Sponsor"* as bare
> `<author-notes><p>`, a `<fn fn-type="COI-statement">` sits in
> `<author-notes>`, and PLOS puts its data availability statement in
> `<front><notes>`. All of it was dropped with no counter and no line — the
> same material the entry above routes when a publisher puts it in `<back>`.
> It now reaches `body_sections` in document order, **ahead of the body** and
> so rendered just after the abstract: each run of loose front-matter prose
> forms one untitled section, flushed at `</front>` and at each front `<sec>`,
> and each `<sec>` is its own — so author notes, a one-section translated
> abstract and a later note arrive as three sections in that order.
>
> **What routes is prose in a `<p>`.** A `<funding-group>`'s
> `<funding-statement>` is not one. It used to reach no field, in 16.5% of the
> served package below and 42.1% of the archive one, and it is now *modelled*
> rather than routed: `JATSArticle.funding_statements`, rendered as its own
> *Funding* section *(0.11.0, #257)* rather than joining the front-matter
> run-on under the abstract. `<custom-meta>` impact and competing-interest
> statements and the article's `<subtitle>` still reach nothing (#260).
>
> **A `<sec>` in front matter used to arrive as a heading with nothing under
> it**, ahead of the body — a translated abstract's *"Objectif"*, an author's
> biography, a *"Data availability"* heading without its statement (#234):
> 263 in the served package below and 3,099 in the archive one, every one
> empty. Its paragraphs now arrive with it, and none is left empty in either.
>
> There is no special case. A `<trans-abstract>` routes like any other
> front-matter prose — it is sometimes the only English abstract an article
> carries — and stays out of `abstract_sections`, where nothing would say
> which language an entry is in. Editorial notes such as *"Edited by: …"*
> (`fn-type="edited-by"`: 39% of the served package's `<author-notes>` runs
> and 51% of the archive's) route too: a filter on `fn-type` would decide by
> an attribute vocabulary, which this parser declines everywhere else. The
> article's own licence (`<article-meta><permissions><license><p>`) is still
> declined as metadata, a
> `<ref-list>`'s apparatus is refused in `<front>` exactly as in `<back>`
> (`<notes>` admits one), and [`has_body`](#jatsarticle) still counts `<body>`
> alone.
>
> **A paragraph the publisher deposits twice is rendered twice.** Springer
> puts its *"Open Access funding enabled and organized by …"* line in both the
> front `<funding-group>` and a back `<notes>`, so some articles now carry that
> paragraph twice — 108 of the served package below and 2,984 of the archive
> one. The same happens beside the abstract: in 16 archive articles (none
> served) a short abstract's paragraph — Wiley's *"Linked article: …"*, a trial
> registration number — is repeated in a front `<notes>` or `<fn>`, so it
> renders twice under the Abstract heading. bmlib does not deduplicate by
> text, which would mean deciding which deposit is the article's.
>
> Diffed against the previous behaviour over the 8,118 served articles of
> `PMC10030002_PMC10040000.xml.gz`, prose moves in **3,350 (41.3%)** — 9,332
> paragraphs, 1.09 million characters — and over the 97,909 articles of
> `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` in **46,737 (47.7%)**,
> 114,549 paragraphs and 12.1 million characters. Every move is an insertion, and
> `abstract_sections`, `figures`, `tables`, `references`, authors and
> `has_body` move in none, nor is any non-empty section title gained or lost
> (the untitled front-matter sections are new).
> **`html_content` moves in every one of those articles**, so a caller holding
> cached full text should re-fetch.

> **A container's own heading titles its own section** *(0.11.0, #231)*.
> The two entries above route unsectioned `<back>` and `<front>` prose into
> `body_sections`, and every container's run arrived **untitled and merged
> with its neighbours'**: an `<ack>`, an `<fn-group>` and a `<glossary>`
> concatenated under no heading at all, so a reader of `html_content` could
> not tell the funding acknowledgement from the competing-interest statement
> from the abbreviations list. The heading was in the document —
> `<ack><title>Acknowledgements</title>` — and the `<title>` owner rule
> dropped it, rightly, since an `<ack>` is not a `<sec>` and must not
> *rename* one. Refusing the rename and keeping the heading are different
> questions, and only the first had been answered.
>
> A container's own `<title>` now titles the prose **its own element** holds:
>
> ```xml
> <back>
>   <ack><title>Acknowledgements</title><p>Funded by the Example Foundation.</p></ack>
>   <fn-group><fn><p>The authors declare no competing interests.</p></fn></fn-group>
>   <glossary><title>Abbreviations</title>…</glossary>
> </back>
> ```
>
> becomes three sections — `("Acknowledgements", …)`, `("", …)` and
> `("Abbreviations", …)` — rather than one untitled section holding all of it.
>
> **Nothing is invented.** A figure is given no number it does not carry
> (#162) and a footnote's marker is not derived from its position (#116);
> this is the opposite case — the publisher wrote the heading and bmlib was
> throwing it away — and prose under no heading keeps an untitled section.
> The rule is keyed on the *deposited heading* rather than on "each child of
> `<back>`": a bare `<p>` is a child of `<body>`, so a per-child rule would
> make one section per paragraph, and two `<app>` elements inside one
> untitled `<app-group>` would share a section instead of keeping their own
> names.
>
> **A section ends when prose arrives under a different heading.** The next
> untitled container's prose therefore opens its own section rather than
> rendering under *Acknowledgements*; two sibling containers depositing the
> same heading stay two sections, because the document deposited two blocks;
> and a heading that titles nothing — a `<kwd-group>`'s *Keywords*, which heads
> no prose this parser keeps — ends nothing, so it cannot split the untitled
> run around it.
>
> Measured on both named artifacts. Of the container-level blocks whose prose
> reached one of these sections on the previous version, `<back>` blocks
> deposit a heading in **68.2%** (11,857 of 17,384) served and **73.8%**
> (220,491 of 298,656) archive, `<front>` blocks in 12.7% and 13.4%. Diffed
> against that version, `body_sections` is the **only** field that moves —
> 4,783 of 8,118 served articles and 74,363 of 97,909 archive ones — and **no
> paragraph is gained, lost or altered**: the prose is re-partitioned and
> titled, never rewritten, and no section title is lost. 14,460 and 254,898
> headings are recovered. **`html_content` moves in exactly those articles**,
> so a caller holding cached full text should re-fetch.
>
> **Scope, and three things this does not do.** With a `<sec>` open the prose
> reaches that section and an `<fn-group>`'s heading inside it is still
> dropped — that is #240. A `<ref-list>`'s heading is not recovered either,
> its prose being refused as bibliography apparatus, and the reference list is
> still rendered under a fixed *References* whatever the document titled it:
> #281. And an umbrella container whose inner container heads its own
> prose — *Declarations* over *Competing interests* — keeps only the inner
> heading: #282.
>
> **Front matter is the half this does not reach**: `<author-notes>` deposits
> a heading in 25 of 2,444 served blocks, and the front element depositing one
> most often, `<kwd-group>`, heads no routable prose. So front prose still
> follows the abstract's own paragraphs under `<h2>Abstract</h2>` with no
> heading between them, in 2,899 served articles. There is little deposited
> there to recover, so it needs a rendering answer instead: issue #279.

> **A definition carries the word it defines** *(0.11.0, #228)*. A
> `<def-list>` pairs a `<term>` with a `<def>`, and the `<def>`'s `<p>` routed
> as ordinary prose while the `<term>` reached no handler at all — so an
> abbreviations list rendered as *"messenger RNA / odds ratio /
> reverse-transcriptase polymerase chain reaction"*, definitions with no words
> defined. The term is now folded into the definition's own paragraph,
> `"mRNA — messenger RNA"`, which is what this module already does with a
> `<list>`, whose `<list-item>` contributes no text of its own and whose `<p>`
> becomes a paragraph. No model or field changes.
>
> Pre-existing in `<body>` and multiplied in `<back>` by the routing above.
> Measured over two named public artifacts: 14,186 `<def-item>` in 965 of the
> 8,118 served articles and 153,256 in 9,813 of the 97,909 archive ones, each
> carrying exactly one `<term>` and every `<term>` a direct child of its
> `<def-item>`.
>
> A term whose definition routes nowhere is lost with it, and is counted and
> reported once per article at WARNING, so the loss leaves a trace rather than
> none. That used to mean front matter in practice; since front matter routes
> (#230, above) a definition reaches nothing only where nothing is filed — a
> `<floats-group>`'s `<boxed-text>` (#253), or a float with no caption open —
> and on both artifacts the terms counted are, article by article, exactly
> those of a `<def-item>` depositing no `<def>` at all — 3 in the served
> package and 23 in the archive one — so no definition was lost there. The counter is
> deliberately **not** widened to a `<label>` this parser reads and files
> nowhere — that reaches 77% of served articles and divides into at least four
> separate questions, which is #235.
>
> **The word goes to the definition, never to a figure or table beside it.**
> JATS admits a `<fig>` or `<table-wrap>` inside a `<def>`, and its caption is
> prose that arrives while the definition item is still open — so the term
> would land on `JATSFigureInfo.caption` or `JATSTableInfo.caption` and the
> definition would go without it. The fold is refused wherever an exhibit
> opened inside the item, and the term is counted instead. A `<def-list>`
> sitting *inside* a caption is the other direction and still folds, that
> being where a figure legend defines its own abbreviations. Neither committed
> artifact deposits the first shape: 0 of 14,186 served `<def-item>` and 0 of
> 153,395 archive ones.
>
> **The fold is one-way, and splitting arbitrary paragraphs on the separator
> is not a supported way back.** No term in either artifact contains `" — "`
> (0 of 14,177 served, 0 of 153,388 archive), so the separator is
> unambiguous *within* a paragraph already known to be a definition — but
> nothing marks which paragraphs those are, and ordinary prose carries the
> same sequence often enough that scanning for it mis-identifies roughly one
> paragraph in 1,400. Read the definitions as prose, or read the JATS.

> **Captions belong to their figure or table, wherever it sits.** JATS carries
> caption body in `<p>` and the caption lead in `<title>` — the same elements
> that carry section prose and section headings — so a `<fig>` inside a `<sec>`
> (the ordinary PMC layout), one floated directly under `<body>` after the last
> section, and one in back matter all resolve the same way: the text lands in
> `JATSFigureInfo.caption` / `JATSTableInfo.caption`, never in the enclosing
> section's paragraphs or title. A `<caption>` holding both a `<title>` and one
> or more `<p>` is space-joined in document order.
>
> The caption goes to the element that **opened** it, not to whichever exhibit
> is open above it *(0.11.0, #123)*. `<boxed-text>`, `<media>` and
> `<supplementary-material>` all admit a `<caption>` of their own, including
> inside a `<fig>`; bmlib models none of them, so such a caption is held by
> nothing rather than appended to the figure, and a caption nested inside
> another no longer truncates the enclosing one.

> **A section's title comes from its own `<sec>`** *(0.11.0, #125, #130)*.
> `<fn-group>`, `<ref-list>`, `<glossary>`, `<app>`, `<boxed-text>` and every
> `<caption>` carry a `<title>` too, and one nested inside a section used to
> replace that section's heading — leaving not a blank but text that was never
> a heading. `JATSBodySection.title` now holds only the `<sec>`'s own; a title
> belonging to something bmlib does not model is dropped rather than
> relocated. Measured at 411 titles in 104 of 997 recent open-access articles
> (10.4%), owned by a `<caption>` (387), a `<def-list>` (12) and an
> `<fn-group>` (12).

> **A table may be deposited as an image.** A `<table-wrap>` whose content is
> a `<graphic>` — a scanned or typographically complex table — puts its href in
> `JATSTableInfo.graphic_url`, chosen among several deposits by the same
> ranking a figure's is *(0.11.0, #127)*. It used to be dropped,
> and the table came back as an id, a label and a caption over nothing —
> indistinguishable from an empty `<table-wrap>`.
>
> Everything else inside a `<fig>` or `<table-wrap>` is furniture and is kept
> out of the prose: table cell text reaches `html_content` through the table
> renderer and is not repeated into `body_sections`. Nothing inside a figure
> or table counts towards [`has_body`](#jatsarticle), so a `<body>` carrying
> only a captioned figure still reports no body.
>
> **The `body_sections` half of that has only just become true**
> *(0.11.0, #243)*. A `<table-wrap>` may be deposited *inside* a `<p>`,
> and every cell's text was then delivered to the paragraph as well as to the
> table: `<p>Before<table-wrap>…12.3…</table-wrap>after.</p>` stored
> `'Before12.3after.'`. It is the ordinary shape rather than an edge case —
> 7,248 such deposits in 2,237 of 8,118 served articles — and the paragraph
> now reads `'Beforeafter.'`, as the equivalent `<fig>` shape always has.
> `has_body` is unaffected and moves in no article on either artifact.
> **A downstream holding cached full text should re-fetch**: a paragraph
> moves in 2,222 of those 8,118 articles.
>
> Two things it does **not** clean up. Spacing round a block merged into a
> sentence is a separate open question (#147) — the paragraph welds, with no
> space either side. And the paragraph is clean of the exhibit's *cells*, not
> of everything it holds: an `<alt-text>`, `<attrib>`, `<long-desc>`,
> `<object-id>`, `<copyright-statement>` or `<copyright-year>` still welded
> into the sentence, in 537 of those 8,118 articles — answered separately
> below (#248, #241). Where the
> table was the paragraph's whole content the paragraph is now an empty
> string rather than absent, which adds 697 of them across 283 articles;
> rendered HTML skips them.
>
> **Cell text with no table to receive it is counted** *(0.11.0, #245)*.
> `<array>` — JATS's non-floating tabular markup, with no `<table-wrap>`
> wrapping it — is not modelled, so its cells reach nothing at all. In 3 of
> the 8 served articles that carry one they used to leave a run-together
> string in the surrounding paragraph; in the other 5 the text was already
> being discarded in silence. Either way they now leave a WARNING naming the
> count, and nothing in the article. 355 cells in 8 of the 8,118 served
> articles.

> **An object's metadata is not prose, and an attribution is filed where it
> is printed** *(0.11.0, #241, #248)*. An exhibit's or image's
> `<alt-text>`, `<long-desc>`, `<object-id>` and `<permissions>` block used to
> weld into whatever surrounded the object: `'BeforeTable 2after.'` for a
> table deposited inside a paragraph, `'12.3Image 1'` in a table cell, a
> graphical abstract whose whole content read `"ga1"`. The `<alt-text>` values
> are almost always placeholders — `"Fig. 1"`, `"Image 1"`, a figure's DOI —
> and the rest is mostly a publisher copyright line, so they now reach no
> paragraph, caption, footnote, abstract or cell. Nothing is counted, since
> this is metadata declined rather than content lost. A few are real content —
> a genuine `<long-desc>`, a stock-photo credit — and are declined all the
> same, having welded into the sentence before; issue #251 asks whether to
> route those. Under two elements the text is kept exactly as before, on every
> route including a table cell: a `<mixed-citation>`, where every descendant
> is that citation's text, and a cross-reference (`<xref>`), where an image
> that *is* the reference supplies the link's label — without it the label
> would read an invented `"Figure"`. And a formula deposited as an image keeps
> the image's `<alt-text>` as its text, where it has no other encoding. Neither
> artifact deposits these elements in any of those places.
>
> An `<attrib>` is different: it is typeset. An interview quote's
> `"(P2, CP)"`, a figure's `"Source: Authors' elaboration."` or a table's
> abbreviation list is content, and it used to be lost outright wherever its
> quote or exhibit stood in a section — 3,844 of the archive artifact's 5,266
> quote attributions. It is now routed as a paragraph would be: a quote's
> attribution becomes the paragraph after the quote, one in a
> `<table-wrap-foot>` a table note, and an exhibit's attribution (or its
> image's) is appended to that exhibit's `footnotes`, so `to_html()` prints it
> below the figure or table. **`footnotes` is in document order**, so an image
> credit inside a marked note is listed ahead of that note's prose, and it
> does not take the marker — `['Credit: X.', 'a — Adjusted for age.']` —
> unless the credit is all the note holds, when it does. It never takes a
> definition's term. In a table cell an attribution is the cell's text, and
> one that reaches nothing — an attribution owned by an element bmlib does not
> model, inside a figure — is reported once per article at WARNING (0 in both
> artifacts). Every `<attrib>` in both
> named artifacts is accounted for: of the archive's 6,343, 5,378 become
> paragraphs, 677 figure notes, 192 table notes, 89 stay in the table cell that
> holds their quote and 7 are empty.
>
> What moves, diffed against the previous version over the 8,118 served
> articles of `PMC10030002_PMC10040000.xml.gz`: rendered HTML in **584
> (7.2%)**; paragraphs in 577 — 3,200 stripped in place, of metadata or of a
> welded attribution, 239 attribution paragraphs added, and 11 dropped whose
> whole content was metadata; abstract sections in 121, each a graphical
> abstract losing its image placeholder — 84 now empty where they read
> `"Image 1"` or `"ga1"`, 37 keeping a summary sentence the placeholder had
> welded onto; 125 figure notes and 21 table notes added; 12 tables' cells
> stripped. Section titles, captions, references and `has_body` move in none.
> Over the 97,909 archive articles, HTML moves in 3,098 (3.2%), 6 figure
> captions lose an inline image's placeholder (`"colostrum (Image 1)"` becomes
> `"colostrum ()"`), and 18 graphical abstracts whose only text was their
> figure's attribution lose that abstract section, the text moving to the
> figure's `footnotes`. **A downstream holding cached full text should
> re-fetch.**

> **An exhibit's footnotes are its own content** *(0.11.0, #124)*. A
> `<table-wrap-foot>`'s `<fn>` prose used to be dropped with the cells — it
> reached neither the rendered table, nor the caption, nor the article — so a
> table's abbreviation expansions and its per-table funding and disclosure
> notes were lost. They now fill `JATSFigureInfo.footnotes` /
> `JATSTableInfo.footnotes`, and `to_html()` prints them as a
> `<div class="fn-group">` after the exhibit.
>
> **The marker comes with the note**, folded in as `"a — Adjusted for age."`.
> A `<sup>` holding a letter is flattened into the cell it sits in, so the
> rendered body still reads `12.3a` (a digit reads `12.3¹`, *unreleased*,
> #952); with two footnotes, dropping the marker makes the mapping back
> unrecoverable, which is a reference to nothing rather than a blank. The em
> dash was chosen by measuring the deposit: 2 of 16,947 served notes already
> contain `" — "`, against 47 with a spaced hyphen and 4,133 with a colon.
>
> **Do not split on the separator to recover the marker.** The same string
> separates a definition's term from its definition (#228), and that fold runs
> first, so an abbreviations list deposited in a `<table-wrap-foot>` arrives as
> `"BMI — body mass index"` with no marker at all — 68 of the 16,935 notes
> this parser files, in 10 of the 8,118 served articles. Split only where the
> prefix is marker-shaped, or read the deposit.
>
> Three containers reach it: a `<table-wrap-foot>`, an `<fn>`, and an
> `<fn-group>` — and, since #241 and #248, an exhibit's own `<attrib>` with no
> container at all, carrying no marker. A loose `<p>` in a `<table-wrap-foot>` or an `<fn-group>` — the
> general note after the last marked footnote — is collected too, with no
> marker; a `<p>` inside a labelled `<fn>` gets that note's marker. Neither
> measured artifact deposits an `<fn-group>` inside an exhibit at all (0 of
> 8,118 served and 0 of 97,909 archive articles), so that container is
> defensive rather than observed. A footnote belonging to no exhibit, such as a
> `<back><fn-group><fn>`, is the article's and reaches `body_sections`
> instead — and its own marker is *not* kept, the fold being scoped to an
> exhibit's notes. An `<fn>` deposited inside a `<td>` is left to the cell,
> which already renders it.
>
> A marker bmlib could file no prose for is given back rather than carried onto
> the next note, and reported once per article at WARNING. **A downstream
> holding cached full text must re-fetch**: `html_content` moves for every
> article gaining a note, which is 3,707 of the 8,118 served ones (45.7%).
>
> Two things deposited in the same block are still dropped, each by a rule
> the parser holds elsewhere, and each is now counted and reported once per
> article at WARNING rather than in silence *(0.11.0, #238)*: the block's
> own `<title>` (a `<table-wrap-foot><title>Note:</title>`, refused by the
> owner rule that keeps a container's heading from becoming a section's) and
> a `<graphic>` the footnote matter itself owns (refused by the rule that
> keeps a nested element's image off the enclosing figure). The image line
> counts *graphic deposits*: an `<alternatives>` pair is one image in two
> encodings and reads 2. An empty `<title/>` or a `<graphic/>` with no href
> is not counted, nothing having been read. Both measure 0 over the 8,118
> served articles and a handful over the 97,909 archive ones — 7 headings in
> 4 articles and 7 deposits in 4 — so on the rendition bmlib is fed the
> lines are prospective. Three neighbouring drops are not these lines: a
> formula deposited as an image inside a note is issue #175's, an image owned
> by anything but an exhibit or its footnote matter is #244's, and the
> block's own `<label>` is #235's — all three unreported today.

> **A formula reaches the prose that contains it** *(0.11.0, #147)*. A
> `<tex-math>` used to be taken from the sentence around it and dropped, and a
> `<disp-formula>` dropped outright — LaTeX, MathML and the `(1)` that body
> prose cross-references. Both now reach `body_sections` and the rendered
> HTML, as **one** encoding: a formula deposited as both LaTeX and MathML (the
> common case where LaTeX appears at all) would otherwise print twice.
>
> What you get:
>
> - **LaTeX** where the deposit carries a `<tex-math>`, as the expression
>   alone. Publishers deposit a whole LaTeX document — `\documentclass`, a run
>   of `\usepackage` lines, then `\begin{document}` — and bmlib extracts what
>   is between `\begin{document}` and `\end{document}`, taking whichever of the
>   two markers is present so a truncated deposit cannot leak its preamble into
>   your prose. The delimiters the depositor wrote are kept, **except that a
>   display pair (`$$…$$`, `\[…\]`) on an *inline* formula is re-spelled
>   `$…$`**: 98.6% of inline deposits carry `$$…$$`, which is the converter's
>   artifact rather than a statement about context, and left alone it renders a
>   multiplication sign in a caption as `$$\times$$`. A formula that stands
>   alone keeps whatever pair it was given. Where there is no pair, one is
>   added to match the context.
>
>   Where a formula carries several `<tex-math>`, the first that renders to
>   anything is used — they are alternative encodings of one expression, not
>   parts of it.
> - **The MathML flattened to its leaf text** otherwise, undelimited, exactly
>   as an inline MathML formula has always reached the prose. This is lossy:
>   `<mml:mspace>` and `<mml:mfenced>` carry their spacing and brackets as
>   attributes, so a flattened formula can run words together or lose its
>   parentheses. It is what the document holds, not a rendering of it.
> - **Nothing** for a formula deposited as an image alone — bmlib invents no
>   placeholder and no bare equation number for it.
>
> Where the equation lands depends on where it was deposited. A
> `<disp-formula>` inside a `<p>` joins that paragraph, because emitted
> separately it would appear *before* the paragraph it interrupts; one
> deposited as a block child of a `<sec>` becomes a paragraph of its own,
> prefixed by its `<label>`. **A merged formula carries no number** — inside a
> sentence a bare `2` reads as part of the expression rather than as the
> equation's number.
>
> A formula inside a table cell reaches `html_content` the same way, as its one
> rendition. Before this change the cell was given the LaTeX document
> verbatim, preamble and all. **A display formula in a cell does keep its
> number**, unlike one merged into a sentence: a cell is a slot rather than a
> sentence, and in every measured case the number is the column's own datum —
> a reaction- or equation-number column the body prose refers back to.
>
> Two limitations worth knowing. A display equation deposited somewhere bmlib
> cannot file it — a float with neither a `<caption>` open nor a footnote
> around it, or anywhere outside `<front>`, `<body>` and `<back>`, such as a
> `<floats-group>`'s `<boxed-text>` — is dropped, and
> logged once per article at `WARNING` (issue #177). An appendix with no
> `<sec>` used to be the third such place and now reaches the article, as the
> back-matter note above describes; an exhibit's footnote used to be the
> fourth and now reaches that exhibit's `footnotes`. One shape
> is *not* logged: a formula merged into a paragraph that is itself dropped
> goes with the paragraph and no counter sees it (issue #233). And
> where a formula carries both encodings, the LaTeX replaces the MathML text
> that previously reached the prose; that is higher fidelity for a renderer and
> worse for a consumer reading the text as prose, which is issue #178.

> **A malformed span costs its own row, not the article** *(0.11.0,
> #129)*. `colspan` is CDATA in JATS, so `colspan="two"` — and
> `colspan="20000000"` — are both well-formed markup. A non-numeric value used
> to raise a `ValueError` out of the parse, which
> [`FullTextService`](#fulltextservice) swallowed at DEBUG and reported as the
> article being unavailable from that source, so one bad attribute on one cell
> lost the whole article. A span is now refused — treated as one column — when
> it will not parse as an integer **or when it exceeds 1000 columns**, the
> latter because the parser materialises `colspan - 1` empty cells, so an
> unbounded value costs hundreds of megabytes of rendered HTML (which is then
> cached) or a `MemoryError` that loses the article exactly as before.
>
> A refused span is reported once per article at WARNING, because it is not
> cosmetic: it shifts every later cell in its row one column left. See *What
> the parser tells you when it goes wrong* below. A `rowspan` is refused by the
> same rule *(unreleased, #885)*, which shifts cells in the rows below.

### What the parser tells you when it goes wrong

*(0.11.0, #134, #121, #129, and the per-drop counters listed below)*

Nothing here changes what a correct parse returns. These log channels were
added because the parser used to fail in ways that look exactly like success —
a thin article and a complete one are the same shape, and `FullTextService`
caches either.

There are three kinds of line, and the level tells you which: **ERROR** means
bmlib unwound wrong and is a defect to report; **WARNING** means content was
deposited and is not in the result, whether a rule refused it or nothing was
open to receive it; **DEBUG** is the evidence behind a quiet answer, kept for
when you need to check one.

> **An unbalanced parse logs at ERROR.** The handler carries two dozen stacks,
> depths and flags, and each decides where content is *routed*, so one left
> unbalanced yields a thin article, an article missing its last sections, or
> an article whose remaining prose was filed as caption text. Every entry
> point is audited, and each imbalance logs one line naming what it cost.
>
> **An ERROR from `bmlib.fulltext.jats_parser` is a bmlib defect, not a bad
> document.** `expat` rejects unbalanced XML before the parse returns, so no
> deposit can provoke one. Please report it, with the article's identifier —
> which every such line names as far as the document allows, falling back to
> the title and then to a fixed "carrying no identifier or title" for a
> document supplying neither. Nothing is raised: you still get whatever the
> parse managed, which is why the line matters.

> **A parse yielding no authors logs at WARNING** — but only where the
> article's own contributor list named someone, which means they were most
> likely routed elsewhere. An article whose list names nobody logs at DEBUG
> instead. The distinction exists because the two used to be
> indistinguishable: a broken parse and a correct one both render author-less
> HTML, and `FullTextService` caches it.
>
> **The list is the article's own, not the whole of `<front>`** *(0.11.0,
> #264)*: the outermost `<contrib-group>` in `<article-meta>`, read for every
> role, including the ones bmlib does not collect as authors. `<front>` also
> holds a retraction notice's retracted paper, a citation in abstract prose
> and a journal's editors, and counting those made 168 of the 169 WARNINGs
> over the 97,909 articles of
> `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` false. With the
> owner test that artifact logs 1, and the 8,118 served articles of
> `PMC10030002_PMC10040000.xml.gz` log the same 2 they did. Each name counts
> once — a `<string-name>`'s `<surname>` child and the members of a
> `<name-alternatives>` or `<collab-alternatives>` are that one name — and a mononym `<name>` carrying `<given-names>`
> alone counts too.
>
> **"Named" covers every JATS spelling** — `<name>`, `<string-name>`,
> `<collab>` and `<on-behalf-of>` — not just `<surname>`. When the counter was written bmlib
> extracted authors only from `<name>`, so a `<contrib-group>` built from
> `<string-name>` lost all of them and one built from `<collab>` lost some;
> counting surnames alone put both in the quiet branch and reported them as
> genuinely author-less. Both are extracted now *(0.11.0, #120, #140)*,
> and the counter is deliberately not narrowed to match: it counts the
> spelling rather than the extraction, so it can still report the next
> contributor bmlib fails to collect.
>
> **A `<contrib>` naming nobody is counted and reported once per article at
> WARNING** *(0.11.0, #120, #140)*, and is dropped — a `<contrib>`
> carrying only an `<xref>`, or an `<anonymous/>` contributor, which is
> well-formed JATS with no name to collect. The contributor is still dropped,
> since nothing can be built from one that names nobody; what changed is that
> the drop leaves a trace, because dropping it in silence is what kept the two
> spellings above invisible for as long as they were. It was a per-`<contrib>`
> DEBUG line first, which was too quiet to be #120's other half, became 200
> identical lines on an author list of 200 `<xref>`-only contribs, and —
> emitted from `endElement` — named an article whose `<article-id>` had not
> been read yet. The once-per-article form is the one the `colspan` counter
> had already settled (#129).
>
> The line says **bmlib read no name**, never that the document carried none.
> That is the distinction the two spellings above each disproved once, and
> `<on-behalf-of>` is a fourth spelling that is JATS-legal and still
> unextracted (#144) — so a conclusion about the document would be the same
> claim that certified `<collab>`- and `<string-name>`-only articles
> author-less.

> **A `colspan` or `rowspan` this parser will not honour logs at WARNING**, once
> per article, naming how many there were. This is *not* cosmetic: a
> refused `colspan` is rendered as one column, and because short rows are padded at
> the end, every later cell in that row sits one column left of where the
> document put it — so a results row reading `Mean=42, SD=7.1` renders as
> `n=42, Mean=7.1, SD=''`. WARNING rather than ERROR because a deposit *can*
> provoke it, unlike the audit above. A span is refused when it will not parse
> as an integer, or when it exceeds 1000 columns or rows — see the note on `colspan`
> earlier in this page.

> **Every drop is counted and reported once per article at WARNING.** The
> `colspan` line above is one of eighteen, and they are all the same shape. Where
> the audit reports bmlib unwinding wrong, these report content that *was* in
> the deposit and is not in the result — because a rule refused it, or because
> no destination was open to file it in. Each is argued where its rule is,
> under [Supported JATS elements](#supported-jats-elements); this is the index
> from a log line back to it.
>
> | What the line reports | Issue |
> |-----------------------|-------|
> | `colspan` and `rowspan` values this parser would not honour | #129, #885 |
> | table rows read as deposited, not fitting their table under the `rowspan`s over them *(unreleased)* | #885 |
> | table rows at which the open `rowspan`s were dropped, one document's repeated text being bounded *(unreleased)* | #885 |
> | `<contrib>`s collected as an author that yielded no name bmlib could read | #120, #140 |
> | display formulas rendered but reaching no section, caption, cell or footnote | #177 |
> | `<ref-list>` items refused as bibliography apparatus rather than article prose | #224 |
> | `<def-list>` terms that reached no definition this parser could file | #228 |
> | footnote markers read for an exhibit footnote bmlib filed no prose for | #124 |
> | headings of an exhibit's footnote block, read and filed nowhere | #238 |
> | graphic deposits in an exhibit's footnote matter, read and filed nowhere | #238 |
> | table cells whose text reached no table — an `<array>` in every case measured | #245 |
> | attributions read and filed nowhere | #241, #248 |
> | `<funding-statement>`s that are not the article's own, stored nowhere | #257 |
> | citations deposited outside any `<ref>` that are element-only, so nothing of them stays in the sentence *(0.11.0)* | #391 |
> | `<elocation-id>` parts that did not continue the reference's own locator | #265 |
> | cited `<fpage>`/`<lpage>` values arriving after their citation's page range was complete | #413 |
> | `<pub-date>` years refused as non-publication dates, where the article deposits no other | #261 |
> | `<lpage>` values that completed no page range this parser had open | #272 |
>
> **WARNING rather than ERROR throughout**, for the reason the `colspan` line
> gives: a publisher's deposit reaches every one of them, so none of them can
> mean *"bmlib is wrong"* the way an ERROR from the audit does. Spending that
> contract on a drop a deposit can provoke is what would make the audit
> unreadable.
>
> **Once per article rather than once per occurrence**, which the `<contrib>`
> counter settled: one glossary carries fifty terms, one reference list ten
> apparatus paragraphs, and ten identical lines are read as noise and then
> filtered out. Each line names the article and a count, so the unit it counts
> is worth reading: the footnote-graphic line counts *deposits*, so an
> `<alternatives>` pair encoding one image reports 2.
>
> **One of them is gated on the loss rather than on the refusal.** A
> `<pub-date>` naming a non-publication date is the *first* one deposited in
> about one served article in seven *(0.11.0, #261)* — 1,105 of 8,118,
> 13.6% — and in all of them the article deposits another date and keeps a
> year, so that line fires only where the refusal leaves `year` blank. A line
> per refusal would be noise, which is the argument that refused a shared
> unfiled-`<label>` counter (#235); what transfers from #235 is "a line about
> no loss", not its measured majority, that population being 76.7%. Read the
> share carefully: 13.6% is how often a refused date is first, while 46.1% of
> served articles *carry* one somewhere.
>
> **Each says what bmlib did, never what the document held.** *"Refused as
> bibliography apparatus"* is a claim about this parser's rule; *"the article
> had no acknowledgements"* would be a claim about the publisher, and the
> whole point of a refusal is that the content **was** deposited. Several of
> these mark a loss bmlib **chose** — the `<ref-list>` refusal, the footnote
> block's heading and image — and they are reported for that reason rather
> than excused by it: a chosen policy that prints as a gap is
> indistinguishable from a bug.
>
> A quiet run is therefore the normal one. If you are ingesting at scale and
> want to know which articles are lossy, these lines are the whole answer —
> and none of them aborts anything, so the article you get is whatever the
> parse managed.

---

## JATSArticle

Complete parsed article data. The first fifteen fields are required — construct it via `JATSParser.parse()` rather than by hand. `has_body` defaults to `False`, so a hand-built article reports "no body" unless it says otherwise.

```python
@dataclass
class JATSArticle:
    title: str
    authors: list[JATSAuthorInfo]
    journal: str
    volume: str
    issue: str
    pages: str
    year: str
    doi: str
    pmc_id: str
    pmid: str
    abstract_sections: list[JATSAbstractSection]
    body_sections: list[JATSBodySection]
    figures: list[JATSFigureInfo]
    tables: list[JATSTableInfo]
    references: list[JATSReferenceInfo]
    has_body: bool = False
    suppressed_nested_articles: int = 0
    elocation_id: str = ""
    funding_statements: list[str] = field(default_factory=list)
    funding_awards: list[JATSFundingAward] = field(default_factory=list)
```

**`has_body`** is `True` when `<body>` held at least one non-empty `<p>`
inside a `<sec>` — that is, body prose that survived parsing. It is what lets
`FullTextService` tell a real article from a body-less document that parses
cleanly but carries only the abstract.

It deliberately counts body paragraphs rather than `body_sections`, because
back-matter sections land in the latter too: a "Data Availability" section
would otherwise pass for an article body. It tracks what survived parsing
rather than what the XML contained, and the default is `False`, so a
hand-built `JATSArticle` reports "no body" unless it says otherwise.
Unsectioned prose does count: a `<p>` sitting directly in `<body>` with no
enclosing `<sec>` is collected into an untitled section, so an article of
that shape is not mistaken for an abstract-only one. Unsectioned prose in
`<back>` reaches the same untitled-section treatment *(0.11.0, #224)* and
deliberately does **not** count, for the reason back-matter sections do not:
acknowledgements and competing-interest statements are not a body. Front
matter — author notes, a translated abstract, a front `<sec>` — reaches
`body_sections` ahead of the body *(0.11.0, #230)* and does not count
either, whether sectioned or not.

**`suppressed_nested_articles`** is how many `<sub-article>`/`<response>`
elements the parse skipped, a nested one counted separately. Nothing inside
them is this article's, so they contribute nothing to the fields above — but
they can hold most of a document's prose, and dropping that changes neither
`has_body` nor `FullTextResult.content_kind`, which between them report only
*total* loss. Measured across 1,022 open-access articles parsed before and
after the #110 fix, 288 lose body text and 5,520,938 characters are removed,
and `has_body` flips on none of them. **That 28.2% is a rate of articles
*losing body text*, on a draw that is in no commit** — the population it
bounds, and the one this repo can re-derive, is how often an article *carries*
a region at all: 29 of 997 (2.9%) in `tests/data/jats_exhibits.json` and 0 of
1,000 in the back-filled corpus. That interval overlaps the 3,382 of 97,909
(3.45%) counted by `bmlib.transparency` over the same PMC `oa_comm` baseline
package — but the two read *different renditions*, transparency the archive
bytes and the sampler the `fullTextXML` this parser is fed, and Europe PMC
adds regions in 5 of 300 compared articles, so they corroborate each other
across a known difference rather than being one measurement. The rate is
a per-publisher property, so a draw weighted to publishers that deposit review
histories as policy can honestly be an order of magnitude higher (#158). This
is the one field that says a nested article was there at all; each one is also
logged at `DEBUG` with its `article-type` as it opens.

**`elocation_id`** is the article's own `<elocation-id>` *(0.11.0, #265)*:
the electronic locator JATS deposits *in place of* a page range, so in valid
JATS — and in every article measured — `pages` is blank where it is set. Most
recent open-access articles are paginated this way (4,869 of the 8,118 served
articles of `PMC10030002_PMC10040000.xml.gz`, 81,934 of the 97,909 of
`oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`), and before this field
they stored no locator at all. It is not folded into `pages`, which you may be
formatting as a page range, and `e0123456` is not one; a caller wanting one
locator reads `pages or elocation_id`. The rendered journal line prints it where
`pages` is blank (`J 12(3): e0123456 (2024)`), and prints a locator bare where no
volume or issue precedes it. It is read at the same owner path as `<fpage>`, so
a `<related-article>`'s, `<product>`'s or citation's `<elocation-id>` is not the
article's. Declared last with a default, so a `JATSArticle` built by hand before
it existed still constructs.

**`funding_statements`** holds the article's own `<funding-statement>`s, in
document order, whitespace-normalised *(0.11.0, #257)*. Before it a
funding disclosure reached no field and not the cached HTML: no statement
reached the article in 1,337 of the 8,118 served articles of
`PMC10030002_PMC10040000.xml.gz` and 41,260 of the 97,909 of
`oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`. It is read from a
`<funding-group>` in the article's own `<article-meta>`, directly or inside a
`<support-group>`, so a nested article's funding is not the article's. The
HTML renders it as its own `<section class="funding">` headed *Funding*, after
the body — whose last sections are the back matter's declarations — and ahead
of the figures. **It holds the statement only**: an `<award-group>`'s funder,
Funder Registry id and award number reach `funding_awards` below *(0.11.0,
#284)*, and an `<institution-wrap>`'s `<institution-id>` is not printed text,
so it is left out of the statement. **That decline is not scoped to the statement**: an `<institution-id>`
anywhere — Crossref tags funders this way in acknowledgements and body prose
too — no longer reaches `body_sections` (358 served and 1,700 archive
articles) or `abstract_sections` (14 / 88), so those stored values move. A
`<mixed-citation>`, which claims every descendant as typeset, and a table
cell, which holds its own text, keep it. Where a publisher repeats the
sentence in the article's prose as well — mostly a back-matter *Funding* note
or section — it is here *and* in `body_sections`, as deposited: 30 served and
1,082 archive statements. A `<p>` inside a statement still routes as
front-matter prose, so such a statement is split between the two: directly
inside one that is invalid in JATS 1.3 and is 1 archive statement, while a
`<p>` reached through the `<open-access>` or `<fn>` JATS admits there is valid
and splits the same way. A statement that is **not** the article's own reaches
no field at all and is counted, with one WARNING per article naming how many:
every such position is invalid markup, measured 0 on both artifacts.
Declared after `elocation_id`, for the same reason.

**`funding_awards`** holds the article's own `<award-group>`s, in document
order *(0.11.0, #284)*: who funded the work, their registry id, and the
award numbers. **It is the larger half of the funding disclosure**, and it
reached nothing at all before — 3,066 of the 8,118 served articles of
`PMC10030002_PMC10040000.xml.gz` carry an award against the 1,367 carrying a
statement, and 49,652 of the 97,909 archive articles of
`oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` against 42,295, so
**2,292 served and 27,602 archive articles (28.2% of each) disclose their
funding structurally and in no statement**. It is read at the same owner path
as the statement, so a nested article's funding is not the article's.

Each award is a `JATSFundingAward` holding `sources` and `award_ids`, and each
source a `JATSFundingSource` holding a `name` and an `identifier`. Both lists
because the content model repeats both and publishers deposit both repeats
(737 served groups carry several `<award-id>` and 15 several
`<funding-source>`; archive 13,072 and 803), and **either may be empty as
deposited**: a group naming a funder and no award is 2,211 of the 7,171
served groups and 30,619 of the 117,114 archive ones, and one naming an award
and no funder 0 served and 84 archive. (Both halves read *served* until PR
#289's review — 29,017 cannot be a subset of 7,171, and the served
counterpart of the second is a measured zero the wording hid.) `identifier`
is a scalar because no `<funding-source>` on either artifact carries two ids,
and the `institution-id-type` attribute is not consulted: its vocabulary is
open and its case varies (`doi` 20,381, `FundRef` 17,327, `funder-id` 5,276,
`DOI` 3,334, `open-funder-registry` 490, absent 1,061 over the archive's ids),
so a reader gated on one spelling would store no id for most deposits — and
the value itself separates the namespaces. It is the **deposit verbatim**, so
a Funder Registry id arrives both bare and URL-wrapped (2,697 against 2,369
served, 27,149 against 23,632 archive) and a consumer matching on
`10.13039/` should fold the two (#291). `name` is
the `<funding-source>`'s own text, which is the `<institution>`'s where it
wraps one and the element's own where it does not (732 served sources and
46,791 archive ones name the funder bare).

The HTML renders each award as a line in the *same* `<section
class="funding">` as the statements, after them:
`National Institutes of Health (10.13039/100000002): R01 GM123456`, several
funders joined with a semicolon and several numbers with a comma. Nothing is
invented — an award naming no funder prints its number alone, and a funder
with no number prints alone — so for the 28.2% above the section exists
because of this field. A downstream holding cached full text should re-fetch.

**A funder named in ordinary prose is untouched.** Crossref tags funders as
`<funding-source>` inside a `<p>`, and 1,699 of them in 503 served articles
and 9,708 in 2,595 archive ones do sit there (with `<award-id>` 176 in 50 and
6,281 in 1,832); those elements now take a buffer so this field can be read
from them, and merge it back so the sentence keeps them, exactly as
`<elocation-id>` does. **An `<award-group>`'s `<principal-award-recipient>`
reaches no field** (#288), and neither does `<award-name>` (2 archive
elements), an `<award-desc>`, a `<principal-investigator>` (0 on either
artifact) or a supplement's `<issue-sponsor>` (1 served, 45 archive).

**Two spellings of each half are read.** A group names its funder with a
`<funding-source>` *or* a `<support-source>` — the content model
`((funding-source* | support-source*), ...)` is an exclusive choice, so a
group using the second carries none of the first, and reading only
`<funding-source>` filed an award with `sources=[]`, which says the document
named no funder. And the funder's name and registry id are deposited either
as `<institution-wrap><institution>`/`<institution-id>` or as two sibling
`<named-content>`; the second is Crossref's and Wiley's, and since
`<named-content>` is inline both used to merge, welding the id onto the name
(`'Horizon 2020 Framework Programme 10.13039/100010661'`) and leaving
`identifier` empty. A `<named-content>` is read as the id only where its
`content-type` is a measured funder-identifier spelling and its parent is an
award's own funder — everywhere else the element is ordinary inline markup
and keeps its text in the sentence. Both were found by PR #289's review; the
`<named-content>` one is the only half with a live population (9 sources in 4
served articles, 130 in 76 archive ones).

**A `<funding-source>` wrapping two `<institution-wrap>`** welds their names
and drops the second id — measured 0 on both artifacts, filed as #290.

### JATSAuthorInfo

```python
@dataclass
class JATSAuthorInfo:
    surname: str = ""
    given_names: str = ""
    affiliations: list[str] = field(default_factory=list)  # each <aff>'s text (0.11.0, #145)
    collab: str = ""       # a collaboration, not a person       (0.11.0, #120)
    string_name: str = ""  # an undivided personal name          (0.11.0, #140)
    roles: list[str] = field(default_factory=list)  # each <role>'s text, e.g. CRediT

    @property
    def full_name(self) -> str: ...  # "John A Smith"; the collaboration or the
                                     # undivided name where there is no
                                     # structured name at all
    @property
    def is_named(self) -> bool: ...  # did any spelling of a name arrive?
```

> **`affiliations` holds the contributor's affiliations** *(0.11.0,
> #145)* — each the text of one `<aff>` as deposited, whitespace collapsed,
> less its `<label>`, a leading `<sup>` marker and any `<institution-id>`, in
> the order the contributor links them, each distinct text once. Who receives
> an `<aff>` follows the JATS Tag Library's *Tagging Affiliations*:
>
> - an `<aff>` inside the `<contrib>` (or its `<collab>`), or one an
>   `<xref rid>` in it names, is that contributor's — always, whatever else
>   the deposit holds;
> - a contributor with neither inherits every **unlinked** `<aff>` standing
>   directly in its own `<contrib-group>` (*single group affiliation*) — but
>   only where no author in that group links one;
> - failing that, every unlinked `<aff>` directly in `<article-meta>` — but
>   never for a consortium's roster, and only where no author in the article
>   links anything (an editor's link names the editor's affiliation and does
>   not count).
>
> Where some authors link, the deposit has not said whose an unlinked `<aff>`
> is, so it reaches nobody and is reported. A link that finds nothing, or
> finds an `<aff>` it takes no text from, is still a link: that contributor
> inherits nothing in its place.
>
> A block holding every affiliation with a `<target id>` per author is split
> at its targets, and an `<aff-alternatives>` gives one affiliation, its first
> version to carry text. An editor's, a journal's or a citation's `<aff>`
> reaches no author.
> **Empty means the deposit gave this contributor none bmlib could place**,
> not that it has none: 96.1% of the authors of 8,118 served articles and
> 96.9% of 97,909 archive ones receive at least one. Three things are each
> reported once per article at WARNING: a declared aff link naming nothing, a
> link to an `<aff>` that carried text bmlib read as empty (a `<target>`
> holding the affiliation itself, or a marker's `<sup>` carrying the name),
> and an affiliation — a whole `<aff>`, or one part of a `<target>` block —
> nobody receives. The cached HTML does not print affiliations (#480), and a trailing
> `;`/`,` typed inside an `<aff>` is kept (#481).

> **A name that arrives undivided is kept undivided** *(0.11.0, #120,
> #140)*. JATS names a contributor with `(name | string-name | collab | …)`
> and only the first divides into parts. `<collab>` names a group — *"the
> INHERIT Trial Group"* — and `<string-name>` a person the depositor did not
> split. Each has a field of its own rather than being folded into `surname`,
> because that field is what downstream code sorts and de-duplicates on, and
> an organisation sitting in it is indistinguishable from a person.
>
> Both are held **as deposited and never split**, less any cross-reference
> marker and a consortium's member roster *(0.11.0, #425, #429)*.
> Deriving a surname from *"Ahmed Al-Rashid"* means deciding about particles,
> multi-word surnames and name order — a guess the caller cannot detect once it is stored. If you need
> *"Smith J"*, you have the string and can make that decision knowing you are
> making one.
>
> Emptiness is the predicate: `bool(author.collab)` asks *is this an
> organisation?* and `bool(author.string_name)` asks *is this name undivided,
> so must it not be treated as a surname?* `full_name` prefers a structured
> name over both, because a `<contrib>` carrying a `<name>` **and** a
> `<collab>` is *"Smith, on behalf of the Y Group"* — the person is the
> contributor and the collaboration is an attribution attached to them.
>
> **This changes what a corpus holds.** Before it, a `<collab>` consortium
> author was dropped (34 of the 1,025 open-access articles drawn in the PR
> #118 review lost at least one contributor — a count of `<contrib>` elements
> carrying no `<surname>`, so not a rate for either spelling alone) and
> an article naming every contributor with `<string-name>` parsed to *no
> authors at all*. Both now appear in `JATSArticle.authors` and in the
> `<p class="authors">` line of the rendered HTML that `FullTextService`
> caches, so stored full text is not comparable across the upgrade.
>
> **A contributor may now carry an empty `surname`.** Before this, a
> collaboration produced no entry at all, so code reading `surname`
> unconditionally never saw one: `sorted(authors, key=lambda a: a.surname)`
> now front-loads consortia and `a.surname[0]` now raises. Read `full_name`,
> or branch on `collab` / `string_name`.
>
> A `<string-name>` cited in a reference now also reaches
> `JATSReferenceInfo.authors`, where a `<collab>` already did — both gated on
> the whole citation, so either spelling counts as a direct child of
> `<mixed-citation>` as well as inside a `<person-group>`. A `<string-name>`
> that *divides* into `<surname>` and `<given-names>` fills those instead, and
> the element's own text — the punctuation between them — is not an author.
>
> **A structured `<name>` does too, wherever the citation deposits it**
> *(0.11.0)*. JATS admits `<name>` directly in both citation elements —
> the Tag Library's own `<element-citation>` sample is that shape — and bmlib
> read a cited `<name>` only inside a `<person-group>`, so such a reference
> stored no authors and the rendered bibliography printed none. A `<name>`
> carrying only `<given-names>` (a mononym) is its own author now, where it
> was dropped and its given names attached to the next cited surname. A
> `<string-name>` outside a group keeps its verbatim reading (`Tan J`) in a
> `<mixed-citation>`, where its parts' text is the name as typeset; in an
> `<element-citation>` or `<nlm-citation>`, which typeset nothing, its parts
> are read as a `<name>`'s *(0.11.0, #415)* — the verbatim reading there
> was the punctuation between them, a bare `,` as the author.

### JATSAbstractSection

```python
@dataclass
class JATSAbstractSection:
    title: str     # e.g. "Background", "Methods", "Results"
    content: str   # Section text
```

> `content` may be empty: a title with no prose is kept as its own section
> *(0.12.0, #498, a decision)*. Most such titles label the sections that
> follow in their abstract (*Key Points*, *Summary*, a second-language
> *Resumo*). The rest are nearly all a graphical abstract's label; where its
> image is deposited as a `<fig>`, it is in `figures`.

### JATSBodySection

```python
@dataclass
class JATSBodySection:
    title: str
    paragraphs: list[str] = field(default_factory=list)
    subsections: list[JATSBodySection] = field(default_factory=list)
```

### JATSFigureInfo

```python
@dataclass
class JATSFigureInfo:
    id: str                        # XML id for cross-references
    label: str                     # e.g. "Figure 1"
    caption: str
    graphic_url: str | None = None # The <graphic> href, as deposited
    footnotes: list[str] = ...     # <fn> notes (marker folded in) and <attrib> credits
```

### JATSTableInfo

```python
@dataclass
class JATSTableInfo:
    id: str
    label: str                     # e.g. "Table 1"
    caption: str
    html_content: str = ""         # Pre-rendered HTML, one <table> per <table> deposited
    graphic_url: str | None = None # The <graphic> href, as deposited
    footnotes: list[str] = ...     # <table-wrap-foot> notes (marker folded in) and <attrib> credits
    header_rows: list[list[str]] = ...  # header rows, cell texts as read, unpadded (0.12.0)
    body_rows: list[list[str]] = ...    # body rows (<tfoot> too), read as header_rows (0.12.0)
```

`graphic_url` on both is the href **as the document deposited it**, which for
Europe PMC is usually a bare filename. `to_html()` resolves it against the
article's PMC id at render time; a caller reading the field itself gets the
raw value and resolves it however it needs to.

A `<table-wrap>` may carry a `<table>`, a `<graphic>`, or both, so
`html_content` and `graphic_url` are independent. `to_html()` renders the
markup where there is any and the image only otherwise — where a table
carries both, the markup is the better rendition and showing both renders one
table twice.

**A `<table-wrap>` may also carry several `<table>`s** *(changed, unreleased,
#873)*: the panels of one table, each usually with a header of its own.
`html_content` then holds one `<table>` per panel, in the document's order.
`header_rows` is the first panel's header, and `body_rows` holds everything
after it in order, so a later panel's header rows stand among the body rows,
directly above the rows they head. `header_rows + body_rows` is every row as
the document orders it, which is how the canonical text prints them. They used
to be pooled, all the header rows before all the body rows, so a second
panel's numbers stood under no heading of their own. Panels grouped in an
`<alternatives>` are read the same way. A panel deposited without a header
prints without one, some being the panel above continued; where that is the
first panel, `header_rows` is empty.

**A cell that spans rows is repeated in each row it covers** *(changed,
unreleased, #885)*. With `<td rowspan="2">Mortality</td>` over a Drug and a
Placebo row, the rows read `Mortality | Drug | 5` and `Mortality | Placebo |
12`, in `header_rows`, `body_rows`, `html_content` and the canonical text.
`rowspan` used to be ignored, so the second row read `Placebo | 12` and its
cells stood one column to the left, under the wrong headings. A cell that also
spans columns has its text in the first of them, as ever. No span leaves its
`<thead>`, `<tbody>` or `<tfoot>`, and `rowspan="0"` runs to the end of it. A
repeated text is one the paper prints once, so a count of a word in a table
can come out higher than in print. Three cases are not filled:

- a row whose cells are all empty stays blank, and one without cells is not
  printed;
- a row that the covered cells would push past the table's edge is read as
  deposited, since the markup contradicts itself there: its own cells are
  exactly as wide as the table, or it is covered in every column with text.
  Such rows are counted in one WARNING per article;
- past 2,000,000 repeated characters in one document, the open spans are
  dropped, with a WARNING.

### JATSFundingAward and JATSFundingSource

```python
@dataclass
class JATSFundingSource:
    name: str = ""                 # The <funding-source>'s own text
    identifier: str = ""           # Its <institution-id>, usually a Funder Registry DOI


@dataclass
class JATSFundingAward:
    sources: list[JATSFundingSource] = ...
    award_ids: list[str] = ...     # The <award-id>s, as deposited
```

One `<award-group>` each *(0.11.0, #284)*. See `funding_awards` above for
the populations, the rendering and why each field has the shape it has.

### JATSReferenceInfo

```python
@dataclass
class JATSReferenceInfo:
    id: str
    label: str
    citation: str                            # <mixed-citation> text; see below
    authors: list[str] = field(default_factory=list)
    article_title: str = ""
    source: str = ""                         # Journal name
    year: str = ""
    volume: str = ""
    issue: str = ""
    first_page: str = ""
    last_page: str = ""
    doi: str = ""
    pmid: str = ""
    elocation_id: str = ""                   # e.g. "e0230000"; see below
    authors_truncated: bool = False          # the deposit closed the author list with <etal/>

    @property
    def formatted_citation(self) -> str: ...
```

`formatted_citation` joins the populated components with `". "`. More than three authors collapse to `"first, second, et al."`; three or fewer are listed in full, followed by `et al.` where the deposit truncated the list *(0.11.0, #406)*.

**`authors_truncated`** *(0.11.0, #406)* is True where the cited work's author `<person-group>` (or an undeclared one, or the citation itself) closes with `<etal/>`, unless an editor group (or any other typed group) also named people — `authors` holds those names too, and `et al.` would then stand after the editors — or there are no names at all. `authors` stays names only, so counting it counts people; the flag is the deposit's statement that the list is not the whole authorship. An `<etal/>` closing an editor group (or any other typed group) does not set it. Both renderers print `et al.` after the names of a truncated list whatever its length: `F Tonon, S Bella, F Giudici, et al.` where they printed `F Tonon, S Bella, F Giudici`.

**A component that already ends a sentence is followed by a space, not a second mark** *(0.11.0, #385)*. `et al.` always ends in one, and deposits end a source (`Nat Commun.`), a title (`…in mammalian cells.`, `Is it safe?`) or an initial (`Vanier, C. H.`) in one too, so the join printed `et al..`, `Nat Commun.. (2020)` and `safe?. Lancet` — in 223,334 of the served artifact's 356,304 references (6,819 of 8,118 articles). A component ending in `.`, `?` or `!` now takes a bare space; one ending in a deposited `,`, `;` or `:` (540 served components, almost all debris such as `Neurophysiol.,`) is printed as deposited with the `". "` after it, since the join edits only what it adds. The rendered reference list follows the same rule on the text inside its `<em>` and `<a>`, so the two renderings read alike; the cached HTML of every affected article moves by those deleted periods and nothing else.

**`doi` and `pmid` are read from the `<pub-id>`'s declared `pub-id-type`** *(0.11.0, #397)*. `pmid`/`pubmed` gives the PMID where the value is digits, at any length — a PMID below 1,000,000 used to be refused as too short to be one — and `doi` the DOI where it has the `10.` prefix. Under most other types a number is never taken: a `publisher-id` (Hindawi's is its DOI's suffix), a `pii` or an `isbn` used to be stored as the PMID. A `medline` number is the real PMID in recent deposits and usually a MEDLINE UI in back-file ones, and nothing in the value tells which, so it fills the PMID only where the reference declares none: a declared PMID wins in either order, which is what stops a MEDLINE UI deposited after the real PMID replacing it, and a recent reference carrying its PMID under `medline` alone keeps it. A value shaped like a DOI (a `10.` prefix and a slash) is taken whatever it declares, but never replaces a DOI the reference declared.

**Where fewer than two structured components would print, it returns the raw `citation` string unchanged** *(0.11.0, #268)* — one component is not a citation, and the deposited string says more. Where there is no deposited string to return, a lone component is still printed, being all there is: an `<element-citation>`'s content model is element-only, so it authors none (see `citation` below). A `<mixed-citation>` that tags just its `<year>` used to render `(2023)` in place of a whole IRENA report, one that tags just its `<person-group>` an author list for a work it then never names, and one that tags just its `<source>` a bare journal name for a citation carrying a URL. The rendered reference list is part of the HTML `FullTextService` caches, so those were the cached values too. It affects 828 of the 174,458 references in the served artifact that carry a deposited string and render structured (346 of 8,118 articles) and 15,748 of 2,975,128 in the archive one (5,573 of 97,909); the same rule was made for a lone `<elocation-id>` by #265 and this generalises it. **Nor, where there is a deposited string, do components that name no work, however many** *(0.11.0, #276)*: a rendering that prints no `article_title`, `source` or `doi` returns the deposit, so `R Core Team. (2019)` no longer stands in for a whole software manual, nor `(2021). 635-642` for a paper it never names. Two components still earn the structured rendering wherever one of them names the work (`authors` and `article_title`, `authors` and `doi`), and `source` counts as naming it, although for a journal article it is the container rather than the work. Diffed against `main`, it moves 873 references in the served artifact and 16,276 in the archive one, which is exactly #276's own measurement. One affordance is traded for the work being named: in the rendered reference list a reference whose only component is a `doi` printed `<a href="https://doi.org/…">doi:…</a>` and now prints its escaped deposit, so 96 served and 3,157 archive references are plain text where they were a link. The DOI *text* is not lost — it is inside the deposit being printed — and linkifying it is filed as #278.

"Would print" is narrower than "is populated", and the difference is load-bearing here: an `issue` is printed only after a `volume`, a `last_page` only after a `first_page`, and a `pmid` never, while `volume`, `issue`, `first_page`, `last_page` and `elocation_id` all feed one printed run, so a reference tagging a volume *and* a first page prints `15:123` — one component, and a locator with no work attached — and gets its deposited string too.

**`elocation_id`** is the cited work's `<elocation-id>`, the electronic locator a
journal gives an article in place of a page range *(0.11.0, #265)*. It is
read from the reference's first citation element, like every structured field,
and only where it is a direct child of that element, so a `<related-object>`'s
or `<related-article>`'s locator nested in the citation is not the reference's.
`formatted_citation` and the rendered reference list print it where
`first_page` is blank (`PLoS One. (2020). 15(3):e0230000`). Two rules keep what
was printed before the field existed:

- **A page range wins where both are present.** Where a citation deposits both,
  neither is reliably the locator: the `<elocation-id>` may be the `<fpage>`'s
  own value, a DOI or PII, an issue number or supplement suffix beside the
  range, or the true article number beside an issue deposited as `<fpage>`,
  among other shapes. Both fields hold what was deposited, so read both if you
  format citations yourself.
- **A locator alone does not displace the deposited string.** Where the
  `<elocation-id>` is the only component either would print and `citation` is
  not empty, both print `citation`; a depositor put a whole title inside
  `<elocation-id>`, and printing it alone would lose the rest of the reference.
  So a reference tagging only an `<issue>` and an `<elocation-id>` prints its
  `citation` too, the issue printing nowhere without a volume — as does one
  tagging a `<volume>` or an `<fpage>` beside it, both of those being inside
  the one printed run rather than beside it: a volume prefixes the locator and
  a page range replaces it. This is now the general rule above rather than a
  rule about locators *(0.11.0, #268)*.

Several `<elocation-id>`s in one citation are one locator only when each
continues the last — the shape of a locator split across adjacent elements
(`e8` `1` `72` `1` for `e81721`) — and a repeat of the whole is stored once.
A part continues the last where no other element closed between them and the
citation prints the two as one run. In a `<mixed-citation>` that means nothing
at all between them, whitespace included, since whitespace there is typeset
(`e1 e2` is two locators); in an `<element-citation>` the whitespace between
children is indentation and is ignored. A part that does not continue — a
second locator set apart, an erratum's say — leaves the first, and is reported
once per article at `WARNING`, since in an `<element-citation>` it is then in
no field at all.

**`first_page` and `last_page` are the citation's first complete page range**
*(0.11.0, #413)*. A citation can deposit more than two page elements — a
discussion's pages after the article's (`240-247; discussion 247-248`), a
supplement (`833-843.e5`), an erratum, a duplicate — and both fields used to
take the last one deposited, so `833-843.e5` stored `e5` as the first page
beside `843` as the last, a range nobody printed. Now, once an `<lpage>` has
closed the range an `<fpage>` opened, a later `<fpage>` or `<lpage>` is
refused, and reported once per article at `WARNING` (a repeat of a stored
half is not, since it loses nothing). Before the range is complete both are
still last writer: a later `<fpage>` replaces the first, so `47, 1288-1298` —
an article number, then the range — keeps `1288`-`1298`, and an `<lpage>`
deposited ahead of any `<fpage>` gives way to the one that closes the range. Two depositor errors are read for what was printed: an
`<fpage>` joined to the one before it by nothing but a range dash is that
range's last page (`<fpage>257</fpage>-<fpage>287</fpage>` is `257`-`287`),
and a page value of punctuation alone (`<lpage>+</lpage>`) states no page.
An `<element-citation>` prints no dash, so two adjacent `<fpage>` there still
keep the second. Where the first range is not the cited work's own — a
publisher that tagged a year range or an ISSN first — the fields hold it
anyway, and `citation` still holds what was typeset.

> **`citation` holds a `<mixed-citation>`'s whole text** *(0.11.0, #146)*
>
> A `<mixed-citation>` is JATS's *mixed content* citation: the marked-up parts
> with whatever the depositor put between them. `citation` is now every
> descendant's text, in document order.
>
> Before this it was whatever direct character data was left after the
> children had been read — the punctuation alone. `<person-group>`,
> `<article-title>`, `<source>`, `<year>`, `<volume>`, `<issue>`, `<fpage>`,
> `<lpage>` and `<pub-id>` each took a text buffer and did not merge it back,
> which is the whole of a standard NLM deposit, so it rendered as
> `'. . . ;():-. doi: .'`.
>
> **It is not "the reference as the publisher typeset it", and the difference
> matters when you render it.** A separator is often in the publisher's
> stylesheet rather than the deposit, so adjacent elements with nothing
> between them concatenate — `<surname>`/`<given-names>` and repeated
> `<pub-id>` most often, measured at 13.2% of 3,798 citations carrying at
> least one such pair (`Andersen R, Newman JF.Societal and individual…`).
> Read `citation` where the publisher's own wording matters, and
> `formatted_citation` where consistent presentation does.
>
> **An `<element-citation>` deposit leaves `citation` empty, deliberately.**
> That content model is element-only: the depositor authored no string, and
> the whitespace between the children is insignificant, so concatenating them
> would yield either a run-together word or the depositor's indentation as a
> separator. The parser enforces that rather than inheriting it — only a
> `<mixed-citation>`, or a typeset NLM `<citation>`, writes the field —
> because a child bmlib does not accumulate never withheld a buffer to begin
> with, and a book's `<edition>`,
> `<publisher-loc>` and `<publisher-name>` produced exactly the run-together
> word this paragraph gives as the reason for the exclusion. Where a `<ref>`
> carries both spellings, the `<mixed-citation>` wins whatever the deposit
> order.
>
> **NLM 2.x's `<citation>` is read by its deposit** *(0.11.0, #390)*. It
> is how most of PMC's back-files spell a reference. Nothing read it before
> this, so every reference carrying one kept its `id` and `label` and nothing
> else, and rendered blank. Over the served back-files (55,543 articles,
> PMC0–PMC1999999) 1,134,251 such references, in 30,800 articles, now gain
> fields. The DTD makes it mixed content, but PMC deposits it element-only in
> all but a few percent: 1,124,468 of the 1,155,505 served carry no character
> data of their own. So an element-only `<citation>` fills the structured
> fields and leaves `citation` empty, as an `<element-citation>` does. One
> carrying typeset text of its own also writes the string, as a
> `<mixed-citation>` does. Punctuation in an `<x>` counts as its own (1,185
> served deposits put every separator there). Whitespace alone does not.
> 20,113 served references deposit a structured `<citation>` followed by a
> `citation-type="display-unstructured"` one. The first supplies the fields
> and the second the string. The second also supplies an identifier the first
> left empty: the PMID, in 16,155 of the 20,113. NLM 3.0's `<nlm-citation>` is
> element-only by its content model and is read as an `<element-citation>`. A
> `<citation>` printed in a paragraph outside a `<ref>` follows the rule below.
>
> **A citation printed in prose stays in its sentence where it is typeset**
> *(0.11.0, #391, #255)*. JATS admits a citation element in a `<p>`, and
> outside a `<ref>` a `<mixed-citation>`, `<element-citation>` or
> `<nlm-citation>` used to be cut out of the sentence whole, with no line (a
> `<citation>` was merged whole, its parts run together where element-only) —
> including Wiley's front-matter self-citation paragraph, which arrived
> empty and was dropped. The rule is the one `citation` follows inside a `<ref>`:
> a `<mixed-citation>`, or a `<citation>` carrying typeset text of its own, is
> printed where it stands; an element-only one (`<element-citation>`,
> `<nlm-citation>`, an untypeset `<citation>`) authored no string, so nothing of
> it is printed, and it is counted and reported once per article at WARNING. No
> reference is built from a prose citation. A `<p>` in a prose citation's
> `<annotation>` or `<fn>` is that citation's text and is not a paragraph of the
> article as well: it prints inside the sentence with a typeset citation, and
> under an element-only one — where it used to stand as a paragraph of its own
> — it is lost with the citation and counted with it. An exhibit inside a
> citation's note keeps routing its own caption and footnotes, and a citation's
> own `<fn>` is not a table's footnote. Measured over the 97,909 archive articles of
> `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`: 4,640 printed prose
> citations in 3,753 articles, 3,541 of them the self-citation, and 455
> element-only ones in 182 — every element-only one an eLife-style dataset
> citation in a back-matter `<sec>` (*"The following dataset was generated:"*);
> over the 8,118 served articles of `PMC10030002_PMC10040000.xml.gz`, 245 in 237
> and 66 in 26. **What moves**: `html_content` in 3,753 archive and 237 served
> articles, every move an insertion — `body_sections` in 3,746 / 235 (3,782 /
> 231 paragraphs gained, 521 / 12 changed in place, none lost), the abstract in
> 169 / 2, one archive figure caption — and no other field. The self-citation
> renders among the front matter after the abstract (#230), with #314's glue
> (`SmithJ`) wherever the deposit prints a name's parts with nothing between
> them. Rendering an element-only one, from its fields as `formatted_citation`
> does for a reference, is #439.
>
> **A `<ref>` may carry several citation elements, and all of them are kept**
> *(0.11.0, #149)*. JATS admits several, and each used to overwrite the
> last. They are now joined with nothing between them — which is what the
> deposit holds, the character data between them measuring empty in 586 of 586
> occurrences — and the **structured fields come from the first part**, since
> assembling across parts welded a byline out of several different works (one
> reference reported 40 authors). A `<ref>` is still one `JATSReferenceInfo`:
> 61 of the 216 measured cases are a single reference whose URL tail was
> deposited separately, so splitting per part would break a work in two.
> Relatedly, a part's own `<label>` — RSC deposits `(a)`, `(b)`, `(c)` — is no
> longer mistaken for the reference's number; it stays in `citation`, where the
> publisher put it.
>
> **Inside `<citation-alternatives>`, the parts are one work** *(0.11.0,
> #407)*. The group holds renditions of one reference, so a later alternative
> fills each structured field the first left empty, and never replaces one it
> tagged — except that a declared DOI or PMID replaces one the first took by
> its shape or from a `medline` number, the precedence a single citation
> already follows. An untagged `<mixed-citation>` followed by a tagged
> `<element-citation>` used to keep its string and lose every field. Now it
> keeps the string and gains the authors, title, source, year, locators, PMID
> and DOI, so it renders from those fields wherever they name the work, as a
> tagged reference does. `authors` is taken whole from one alternative, and
> the page range from one too, unless the two agree on the half both carry.
> A bare citation element beside the group, or a second group, is still read
> first-wins. A translation pair can fill across languages: an English
> rendition that left its journal untagged takes the journal's title from
> the other rendition, in that rendition's script.
>
> **What moved, measured.** Against the previous release over 880 local PMC
> articles / 20,770 references: `citation` for 4,499 (21.7%) in 191 articles
> — 3,541 rebuilt by the merge, 958 in 84 articles emptied of an
> `<element-citation>` leak — `authors` for 502 in 14 articles, and rendered
> `<ol class="references">` HTML for 576 in 23.
> `authors` moves because `<surname>` and `<given-names>` are only read inside
> a `<person-group>`, so a cited `<string-name>` deposited outside one — Wiley
> deposits this way — previously yielded `[]` or punctuation-only entries.
> **If you hold cached full text, re-fetch for `authors` as well as
> `citation`.**

---

## FullTextCache

Disk cache for downloaded PDFs and parsed HTML, organised into `pdfs/` and `html/` subdirectories, plus `abstracts/` for the abstract a cached PDF was returned with *(0.11.0)* and `jats/` for the JATS XML an HTML entry was rendered from *(0.12.0)*. `FullTextService` writes the XML first and skips the HTML (or the abstract beside a PDF) when that fails, so an entry it writes is written only once its XML is on disk; it does not write an abstract's XML where an HTML entry is present, whose own XML `jats/` holds. `jats/` is created by the first `save_jats()`, and the XML is not stamped. Two processes caching one article at once can still pair one fetch's HTML with the other's XML; the writes are atomic, not locked.

**The constructor raises if it cannot create those directories** — a file standing where the directory should be, a read-only parent, a full disk. `FullTextService` does *not*: when it builds the default cache itself and that fails, it warns once and runs uncached, leaving `service.cache` as `None`. The asymmetry is deliberate. A caller who constructs a `FullTextCache` asked for a cache specifically, and handing back an object whose every method then failed one at a time would be worse than failing once, clearly, here.

With a shared library set on the service (`library=`), the cache keeps only the *PDF still owed* mark and the abstract kept beside a PDF; JATS and PDFs go to the library. See [FullTextService on a library](library.md#fulltextservice-on-a-library).

**A rendered entry carries the renderer that wrote it** *(0.11.0, #172)*. `html/` and `abstracts/` hold [`to_html()`](#to_html--str) output, which moves whenever the parser or the renderer changes — nearly every JATS fix in 0.11.0 moves it. An entry written before such a change decodes cleanly and looks right, so until this stamp nothing could tell it from a fresh one and it was served for ever. Each rendered entry now opens with one line naming the renderer version that wrote it:

```html
<!-- bmlib-fulltext-renderer: 1 -->
<h1>Article title</h1>
…
```

`get_html()` and `get_abstract()` strip the line again, and return `None` for an entry stamped with an **older** version than `bmlib.fulltext.jats_parser.RENDERER_VERSION` — including every entry written by a bmlib before the stamp, which carries none — unless called with `stale_ok=True`. An entry stamped **newer** is served, so two stamp-aware bmlib versions (or this library and a port that lags it, once the port reads the stamp) sharing one directory converge on the newer rendering rather than each discarding the other's writes. A reader that does not know the stamp — a bmlib before it, or the Rust port until #436 — serves the line as a leading HTML comment. A first line that names the stamp but cannot be read as one (a BOM, a respaced line) is read as unstamped, and its deletion is logged at `WARNING`, since it may be a newer writer's spelling. `stale_entries()` reports the stale entries and `discard_stale()` deletes them; how `FullTextService` uses the two is in [the operational notes](#operational-notes). A PDF is the publisher's bytes rather than a rendering, and is not stamped. **Upgrading therefore re-fetches every article whose HTML (or, beside a PDF, abstract) an earlier bmlib cached**, at its next lookup. `abstracts/` is itself new in 0.11.0 (#305), so a cache written by 0.10.0 holds none. No cached PDF is deleted, though an article holding a PDF and an abstract may re-download its PDF in that re-fetch.

Note that it makes **three** `mkdir` calls — the root, then `pdfs/` and `html/`, each with `exist_ok=True`, so only a directory that cannot be created raises. `abstracts/` is created by the first `save_abstract()` and `jats/` by the first `save_jats()` *(0.12.0)*, not here, so a cache an earlier bmlib built — read-only, perhaps — still constructs. So a read-only root whose subdirectories do not yet exist raises here, at construction; it is not the "unwritable cache" case reported once on the first failed write. That case is reached when the subdirectories already exist and the write itself fails — an unwritable subdirectory, or a full disk.

```python
class FullTextCache:
    def __init__(self, cache_dir: str | Path | None = None) -> None: ...

    # PDF operations
    def save_pdf(self, data: bytes, identifier: str) -> str | None: ...
    def get_pdf(self, identifier: str) -> str | None: ...

    # HTML operations
    def save_html(self, html: str, identifier: str) -> str: ...
    def get_html(self, identifier: str) -> str | None: ...

    # The abstract a cached PDF was returned with (new in 0.11.0)
    def save_abstract(self, html: str, identifier: str) -> str: ...
    def get_abstract(self, identifier: str) -> str | None: ...

    # The JATS an HTML entry was rendered from, as served (0.12.0)
    def save_jats(self, data: bytes, identifier: str) -> str: ...
    def get_jats(self, identifier: str) -> bytes | None: ...
    def has_html(self, identifier: str) -> bool: ...  # present, readable or not (0.12.0)

    # The PDF beside JATS, to seek again (#744)
    def save_pdf_retry(self, identifier: str, pmc_id: str | None, seeks: int = 0) -> str: ...
    def get_pdf_retry(self, identifier: str) -> tuple[str, int] | None: ...
    def delete_pdf_retry(self, identifier: str) -> None: ...

    # Shared
    def stale_entries(self, identifier: str) -> list[str]: ...   # new in 0.11.0
    def discard_stale(self, identifier: str) -> list[str]: ...   # new in 0.11.0
    def quarantine(self, identifier: str) -> list[str]: ...
    def delete(self, identifier: str) -> None: ...
    def clear(self) -> None: ...
```

### Methods

| Method | Returns | Description |
|--------|---------|-------------|
| `save_pdf(data, id)` | `str \| None` | Save PDF bytes; returns the path, or `None` (with a warning log) if the data is not a valid PDF. Raises `OSError` if the write fails |
| `get_pdf(id)` | `str \| None` | Returns the cached file path, or `None`. Opens the entry first and raises `OSError` if it cannot be — a directory standing where the PDF should be used to be returned as a hit on every run (#309) *(0.11.0)* |
| `save_html(html, id)` | `str` | Save an HTML string as UTF-8, behind the renderer stamp *(0.11.0)*; returns the file path. Raises `OSError` if the write fails |
| `get_html(id, *, stale_ok=False)` | `str \| None` | Returns the cached HTML content without its stamp, or `None` — also `None` for an entry an older renderer wrote, unless `stale_ok`; such an entry stays on disk until `discard_stale()` *(0.11.0)* |
| `save_abstract(html, id)` | `str` | Save the abstract a PDF was paired with, in `abstracts/`, behind the renderer stamp; returns the file path. Raises `OSError` if the directory cannot be created or the write fails *(0.11.0)* |
| `get_abstract(id, *, stale_ok=False)` | `str \| None` | Returns that abstract, or `None`; stale and raising exactly as `get_html()` is *(0.11.0)* |
| `save_jats(data, id)` | `str` | Save the JATS bytes an HTML entry (or an abstract beside a PDF) was rendered from, as served, in `jats/`; not stamped, since it is the publisher's bytes and not a rendering. Returns the file path. Raises `OSError` if the directory cannot be created or the write fails *(0.12.0)* |
| `get_jats(id)` | `bytes \| None` | Returns those bytes, or `None` — also beside an HTML entry an earlier bmlib wrote, which cached no XML. Raises `OSError` if the entry cannot be read; `FullTextService` reports that, moves it aside and serves the HTML with `jats_xml=None` *(0.12.0)* |
| `save_pdf_retry(id, pmc_id, seeks=0)` | `str` | Mark the cached JATS as owing a PDF a later hit seeks again (`jats/<key>.pdf-retry`: the PMC ID, empty for `None`, then the count of hits that have sought it). Returns the file path. Raises `OSError` if the directory cannot be created or the write fails *(#744)* |
| `get_pdf_retry(id)` | `tuple[str, int] \| None` | `(pmc_id, seeks)`, or `None` with no mark. Raises `OSError` if it cannot be read, `ValueError` if it is not UTF-8, has fewer than two newline-terminated lines, or a second line that is not a count *(#744)* |
| `delete_pdf_retry(id)` | `None` | Remove the mark, if any. Raises `OSError` if it cannot be removed *(#744)* |
| `has_html(id)` | `bool` | Whether an HTML entry is on disk, readable or not; reads nothing, so a stale or unreadable entry counts. The service asks it so an abstract's XML never replaces an HTML entry's in `jats/` *(0.12.0)* |
| `stale_entries(id)` | `list[str]` | The rendered entries for the identifier (HTML, then abstract) an older renderer wrote; reads only. A current or newer entry and the PDF are never stale. Raises as `get_html()` does — an undecodable entry is `quarantine()`'s case, not a stale one *(0.11.0)* |
| `discard_stale(id)` | `list[str]` | Delete those entries; returns the paths removed, each logged at `INFO`. Raises as `stale_entries()` does, and `OSError` if an entry cannot be removed — a read-only cache directory *(0.11.0)* |
| `quarantine(id)` | `list[str]` | Rename any entry for the identifier that cannot be read to `<name>.corrupt`; returns the paths moved. A readable entry is left alone |
| `delete(id)` | `None` | Remove every cached entry for the identifier — HTML, PDF, abstract and JATS *(JATS since 0.12.0)*, and the PDF mark *(#744)* (missing ones are ignored) |
| `clear()` | `None` | Remove everything directly inside `pdfs/`, `html/`, `abstracts/` and `jats/` *(0.12.0)*, including `.corrupt` and leftover temporary files. A subdirectory that is absent is skipped — `abstracts/` and `jats/` exist only once used — where a missing `pdfs/` or `html/` used to raise *(0.11.0)* |

PDF validation uses magic-byte checking against `PDF_MAGIC_BYTES = b"%PDF"`. Non-PDF data is **rejected with a warning log and a `None` return** — no exception is raised.

All five saves are **atomic**: the bytes go to a uniquely-named temporary file beside the target and are published with `os.replace`, so a write that runs out of space raises `OSError` and leaves the previous entry intact instead of a truncated one. The temporary file is dot-prefixed and removed on failure; `clear()` sweeps up any left by a killed process. The file's permissions are those an ordinary write would produce (0666 filtered by the umask), so a cache directory shared between users keeps working.

**Every save can raise `OSError`**, and for a direct caller this is a real change rather than a relocation: a bare `write_text` under delayed allocation *returned a path* on a disk that was about to fill, leaving a truncated file behind. `FullTextService` catches it at every call site and reports it once per service.

Reads carry no such guarantee, and **`get_html()`, `get_abstract()` and `get_pdf()` can raise** — a file corrupted by something other than bmlib fails its UTF-8 decode, and an entry that is not a readable file fails to open. `FullTextService` guards its own read, falls through to the network, and calls `quarantine()` so the next run is a clean miss; a direct caller of `FullTextCache` sees the error and can call `quarantine()` itself.

The cache has **no TTL, no size limit, and no eviction policy.** Entries live until `delete()` or `clear()` is called, or the directory is removed. Long-running processes should prune it themselves.

### Cache keys

Cache filenames are derived by `sanitize_identifier()`:

```python
from bmlib.fulltext.cache import sanitize_identifier

sanitize_identifier("10.1/a:b")   # "10.1_a_b_3f15c10f6c"
sanitize_identifier("10.1/a/b")   # "10.1_a_b_0f7d1c325e"
```

```python
safe   = re.sub(r"[^\w.\-]", "_", raw)[:160]
digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
return f"{safe}_{digest}"
```

The readable prefix is kept for debuggability; the ten-character digest of the **raw** identifier makes the key collision-free. The prefix is capped at 160 characters because the atomic write's temporary name adds 38 more, which would otherwise put a long identifier over `NAME_MAX` and fail a write that used to succeed. Truncation cannot cause a collision — the digest is taken over the whole raw identifier — but it does change the key for an identifier longer than that, so an entry cached for one by an older version is orphaned and re-fetched once.

> **This replaces a plain `re.sub(r"[^\w.\-]", "_", raw)` key, which was a correctness bug.**
> Every character outside `[\w.\-]` mapped to `_`, so distinct DOIs such as `10.1/a:b` and `10.1/a/b` collapsed onto the same cache file — and a lookup for one could return the **wrong article's** full text. Old cache files written under the un-hashed scheme are not found by the new key and are simply re-fetched; delete them or clear the cache directory to reclaim the space.

A second layer, applied inside *every* cache method, decides whether to sanitize at all: an identifier that already matches `[\w.\-]+` in full and is at most 171 characters long — the longest key `sanitize_identifier()` returns — passes through **unchanged**, and anything else is run through `sanitize_identifier()`. Two consequences:

- `FullTextService` sanitizes once before calling the cache, and the already-safe result passes through untouched — the key is never double-hashed. *(0.11.0)* Until #309 the bound was the 160-character prefix alone, so every key for a raw identifier of 150 characters or more **was** hashed a second time, and a lookup by `sanitize_identifier(identifier)` — or by a raw identifier that is not itself filename-safe — missed the entry the service wrote. Such entries are now orphaned and re-fetched once; `clear()` removes them. The raised bound also moves a **direct** caller's entry for an already-safe identifier of 161-171 characters, which used to be hashed and now passes through verbatim, orphaning the old file the same way. A safe raw identifier and the service's key for it remain two different files, as the directory layout below says.
- A direct caller who passes a raw DOI containing `/` cannot escape the cache directory. This is defence in depth, not the primary path.

### Default cache directory

When `cache_dir` is not specified, the cache uses a platform-appropriate default:

| Platform | Default path |
|----------|-------------|
| macOS (`Darwin`) | `~/Library/Caches/bmlib/fulltext_cache/` |
| Windows | `~/AppData/Local/bmlib/fulltext_cache/`, falling back to `~/.cache/bmlib/fulltext_cache/` if that directory does not exist |
| Linux / other | `~/.cache/bmlib/fulltext_cache/` |

Despite the module docstring's reference to the XDG convention, **no environment variable is read at all** — neither `XDG_CACHE_HOME` on Linux nor `%LOCALAPPDATA%` on Windows. Every path above is built from `Path.home()`. Set `cache_dir` explicitly if you need to honour either.

That matters beyond pedantry: `Path.home()` raises `RuntimeError` — not `OSError` — where the home directory cannot be determined, which on POSIX means no `HOME` and no passwd entry, as in a distroless container. (On Windows the lookup consults `USERPROFILE`, then `HOMEDRIVE` + `HOMEPATH`, and never `HOME`.) `FullTextService` catches that alongside the directory errors and degrades to no caching; a `FullTextCache()` constructed directly propagates it. Passing `cache_dir` avoids the call entirely.

### Directory layout

```
fulltext_cache/
├── pdfs/
│   ├── 10.1234_example_7ddfc9f2f4.pdf
│   └── 10.1101_2024.01.01.573000_75b26bb777.pdf
├── html/
│   ├── 10.1234_example_7ddfc9f2f4.html
│   └── PMC7614751.html
├── abstracts/            (created on first use)
│   └── 10.1101_2024.01.01.573000_75b26bb777.html
└── jats/                 (created on first use; 0.12.0)
    ├── 10.1234_example_7ddfc9f2f4.xml
    └── 10.1234_example_7ddfc9f2f4.pdf-retry   (a PDF to seek again; #744)
```

Every file in `html/` and `abstracts/` opens with the renderer stamp line described above *(0.11.0)*; a file in `pdfs/` is the PDF as served, and one in `jats/` the XML as served.

The hashed names come from `FullTextService`, which always sanitizes the `identifier` it is given. The bare `PMC7614751.html` is what a direct `cache.save_html(html, "PMC7614751")` produces — the identifier already matches `[\w.\-]+`, so it is used verbatim. The same string routed through the service would instead land in `PMC7614751_158cdf8b74.html`, so pick one access path per identifier and stay with it.

---

## PDF Conversion

Pluggable PDF-to-text conversion behind a stable `ConversionResult`, prioritising completeness of extracted text over formatting.

> **Also reachable through the retrieval chain.** `FullTextService` runs a cached PDF through `render_html()` and puts the prose in [`FullTextResult.html`](#fulltextresult) — see [Module layout](#module-layout) for the conditions. This section documents the direct API: `get_converter()` is the entry point, and you invoke it on a file path yourself.

The only built-in backend is `PyMuPDFConverter`, which needs the optional `pymupdf` dependency. **Importing `bmlib.fulltext` or `bmlib.fulltext.pdf_converter` never requires PyMuPDF** — the import is deferred to `PyMuPDFConverter.__init__`, so the cost is only paid when a converter is actually constructed.

### Registry

```python
CONVERTER_PYMUPDF = "pymupdf"
DEFAULT_CONVERTER = CONVERTER_PYMUPDF

def get_converter(name: str = DEFAULT_CONVERTER) -> PDFConverter: ...
def list_converters() -> list[str]: ...
```

| Function | Returns | Description |
|----------|---------|-------------|
| `get_converter(name)` | `PDFConverter` | An initialised converter (default `"pymupdf"`) |
| `list_converters()` | `list[str]` | Names of all registered converters — currently `["pymupdf"]` |

**Raises:** `ValueError` for an unknown name (`Unknown converter: '<name>'. Available converters: pymupdf`), or `ImportError` propagated from the converter's constructor when its optional dependency is missing (`Install with: pip install bmlib[pdf]`).

> **The converter registry is private and has no registration function.**
> Unlike the [LLM provider registry](llm.md) (`register_provider()`) and the publication fetcher registry (`bmlib.publications.register_source()`), `pdf_converter` exposes no public hook. Adding a backend means editing the module-level `_CONVERTER_REGISTRY` dict in `bmlib/fulltext/pdf_converter.py`. A third-party `PDFConverter` subclass is perfectly usable — just instantiate and call it directly; `get_converter()` will not find it.

### ConversionResult

```python
@dataclass
class ConversionResult:
    success: bool
    text: str
    format: str                    # "plaintext" or "markdown"
    page_count: int
    converted_pages: int
    char_count: int
    warnings: list[str] = field(default_factory=list)
    converter_name: str = ""
    converter_version: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None
    page_texts: list[str] = field(default_factory=list)
    title: str | None = None       # 0.9.1
    error_kind: PDFErrorKind | None = None  # 0.12.0
    engine_messages: list[str] = field(default_factory=list)  # 0.13.0, #619

    @property
    def is_complete(self) -> bool: ...
    @property
    def completion_ratio(self) -> float: ...
    def __str__(self) -> str: ...
```

| Member | Semantics |
|--------|-----------|
| `is_complete` | `success and page_count == converted_pages and char_count > 0` |
| `completion_ratio` | `converted_pages / page_count`, or `0.0` when `page_count == 0` |
| `__str__` | `ConversionResult(SUCCESS, complete, 12/12 pages, 41893 chars, converter=pymupdf)` |

`format` is documented as `"plaintext"` or `"markdown"`, but **`PyMuPDFConverter` always emits `"plaintext"`** — no built-in backend produces markdown. The field exists for future backends such as `pymupdf4llm`.

**`page_texts`** holds the text of each page *that yielded any*, in order. A
page with no extractable text (an image-only scan) contributes no entry, so
this is **not indexable by page number** and its length can be less than
`page_count`. It exists because page boundaries are what let `render_html()`
recognise furniture that repeats across pages. A backend that cannot report
pages separately leaves it empty.

**`title`** (0.9.1) is the document's title where page 1 corroborates the
metadata's claim to it, and `None` otherwise — the same rule the segmenter
applies, described under [How the title is chosen](#how-the-title-is-chosen-091).
**Read this rather than `metadata["title"]`**, which stays a verbatim record
of what the PDF says, junk and all: a caller debugging provenance needs the
raw string, and `creator`/`producer` sit beside it unmodified. A PDF whose
metadata title is `"Microsoft Word - manuscript.docx"` therefore has
`result.title is None` and `result.metadata["title"] == "Microsoft Word -
manuscript.docx"`.

### `render_html(result: ConversionResult) -> str`

Renders extracted PDF text as readable HTML — a fragment of `<p>` elements,
escaped. Returns `""` when the conversion failed or produced no text.

Two heuristics, both publisher-agnostic:

- **Repeated-line stripping.** A line appearing on at least
  `REPEATED_LINE_RATIO` (0.6) of the pages is treated as a running head,
  footer or watermark and dropped. `ceil()` and a floor of
  `REPEATED_LINE_MIN_PAGES` (3) push the effective share higher on short
  documents — 100% at 3 pages, 75% at 4 — converging on 0.6 as the page count
  grows. Below 3 pages nothing is stripped, since a repeat is as likely to be
  prose. Lines are counted once per page, so a phrase repeating *within* one
  page is not mistaken for furniture.
- **Paragraph reflow.** A PDF carries no paragraph marks: text wraps hard at
  the column edge, so a line falling below `PARAGRAPH_BREAK_RATIO` (0.85) of
  the column width is where the paragraph ended. The width is estimated as
  the 90th-percentile line length, which discards over-long outliers; when
  fewer than a tenth of the lines run full width — a reference list, a table,
  a two-column extraction — that estimate lands on a stub and the longest
  line is used instead.

It recovers prose, not layout: figures, tables and formatting are lost, which
is why `FullTextService` keeps `pdf_url` and `file_path` populated alongside
the extracted `html`.

### PDFConverter

Abstract base class for converter backends.

```python
class PDFConverter(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def version(self) -> str: ...

    @abstractmethod
    def convert(self, pdf_path: Path) -> ConversionResult: ...

    def validate_pdf_path(self, pdf_path: Path) -> None: ...
```

`validate_pdf_path()` is concrete and shared by subclasses. It raises:

| Condition | Exception | Message |
|-----------|-----------|---------|
| Path does not exist | `FileNotFoundError` | `PDF file not found: {path}` |
| Path is not a file | `ValueError` | `Path is not a file: {path}` |
| Suffix is not `.pdf` (compared case-insensitively) | `ValueError` | `File is not a PDF: {path}` |

### PyMuPDFConverter

```python
class PyMuPDFConverter(PDFConverter):
    def __init__(self) -> None: ...   # raises ImportError if pymupdf is missing
```

| Member | Value |
|--------|-------|
| `name` | `"pymupdf"` |
| `version` | PyMuPDF's `pymupdf.version[0]` |

Conversion behaviour:

- The document is opened with `with pymupdf.open(...)`, so it is closed even if extraction raises mid-way.
- Metadata extraction is **best-effort**: it maps to the keys `title`, `author`, `subject`, `keywords`, `creator`, `producer`, `creation_date`, `modification_date`. On failure it appends a `Failed to extract metadata: {e}` warning and leaves `metadata` empty rather than aborting.
- A page whose text is whitespace-only (an image-only scan, say) **still counts as converted** but adds the warning `Page {n}: No extractable text`. Watch for this: `is_complete` can be `True` for a scanned PDF that yielded almost no text — check `char_count` and `warnings` too.
- A page that raises adds `Page {n}: Extraction failed - {e}` and does **not** increment `converted_pages`, so `completion_ratio` drops below 1.0.
- Page texts are joined with `"\n\n"`.
- A failure to open or read the document returns `success=False`, keeping the running `converted_pages`, with `error_kind` saying which side it is on and `error_message` a sentence fit to show a user that **never names the path** *(0.12.0, #598)*. `PDFErrorKind.UNREADABLE` (`"the PDF could not be read: …"`) is the file's: MuPDF's `FzErrorFormat`, `FzErrorSyntax` or `FzErrorUnsupported` chained as the cause (a garbage file is `FORMAT`, a truncated one `SYNTAX`), or PyMuPDF's own `FileDataError` with no MuPDF cause (an empty file is PyMuPDF's `EmptyFileError`). `PDFErrorKind.ENGINE` (`"the PDF engine failed: …"`) is everything else — `FzErrorSystem` (out of memory, a syscall), `FzErrorLibrary`, `FzErrorArgument`, `FzErrorLimit`, a `MemoryError`, and any cause the converter cannot place (named by its type), so an unknown fault is reported loudly rather than blamed on the file. An engine fault on a page — a `MemoryError`, or a MuPDF code that is not the file's — fails the whole conversion; a page failing for any other reason costs that page alone, as a warning. `PDFErrorKind.is_the_files` is the split a caller acts on, and a successful result never carries an `error_kind`. Before #598 the message was `"Invalid or corrupted PDF: {e}"` for any `FileDataError`, path included, and a caller could not tell an out-of-memory from a bad file.
- A PDF needing a password to open returns `success=False` with `error_kind=PDFErrorKind.ENCRYPTED` and `error_message="the PDF is password-protected; remove the password and try again"` (it was `"PDF is password-protected"` before #598). PyMuPDF opens such a file without the password and only fails on use, so without this check every page failed inside the per-page handler and the file came back as a *success* carrying no text — a caller testing `success` alone read an unreadable file as a paper with no text. The test is `doc.needs_pass`, not `doc.is_encrypted`: an owner password restricts permissions without blocking reads, and such a file converts normally.
- `convert(pdf_path, *, limit=None)` and `extract_blocks(pdf_path, *, limit=None)` take a `PDFLimit(cancel: threading.Event | None = None, deadline: float | None = None)` *(0.12.0, #600)*, `deadline` a `time.monotonic()` reading. It is checked **before each page**: a reached limit is a failed result (`convert`, `error_kind` `CANCELLED` or `TIMED_OUT`, `text=""`, logged at INFO since the caller asked for it) or a raised `PDFExtractionError` (`extract_blocks`), never a partial one; a cancel outranks a passed deadline. `PDFLimit` refuses, when built, a `nan` or infinite deadline, a `time.time()` reading (decades past `time.monotonic()`) and a `cancel` that is not an `Event`, each of which would otherwise stop nothing or fail as the engine's fault. PyMuPDF's `get_text()` takes no MuPDF cookie, so one long page runs to its end here — Rust's `PdfLimit` stops a page while it runs. The default stops never, and `FullTextService` passes none.
- **What MuPDF reads past is reported** *(#599)*: a broken xref it repaired, a page it stopped after too many syntax errors (`too many syntax errors; ignoring rest of page`), a font with bogus metrics. MuPDF fails none of these, so the text can be short and only its messages say so. They are `engine_messages`, kept apart from bmlib's own notes in `warnings` (`Page N: No extractable text`, `Failed to extract metadata: …`) so a caller can tell what the engine said *(#619)*: `convert()` returns them on `ConversionResult.engine_messages`, a failed result included, and `extract_blocks_with_warnings(pdf_path, *, limit=None)` returns a `PDFBlocks(blocks, warnings, metadata_title, engine_messages)`, `metadata_title` being the PDF's own `/Title`, verbatim, or `None` (a title MuPDF cannot read is logged at WARNING on a line of its own and is `warnings`' one note, `Failed to extract metadata: …`; pass it to `segment_document()` as `metadata["title"]`, which believes it only where page 1 prints it; without it, the largest line on page 1 may be a journal's masthead); those two and `extract_blocks()` log them as one WARNING per read (the count, then every message), on a failure too, with the path replaced by "the file" in each message. A read that fails raises a `PDFExtractionError` carrying them as its `engine_messages` (a garbage file: `trying to repair broken xref`, `repairing PDF document`, then *no objects found*); Rust's `PdfError` carries the same, and `tests/fixtures/pdf_warnings.json` pins both. A repeated warning arrives once, then as `... repeated N times...`, N counting the first. Each read empties PyMuPDF's process-wide store (`TOOLS.mupdf_warnings()`) before and after, so a caller reading that store itself finds it empty. `is_about_the_file()` sets aside MuPDF's `found duplicate … in the store`, two threads caching one item. PyMuPDF keeps one store per process, so two PDFs read at once on two threads can get each other's messages.
- Exceptions from `validate_pdf_path()` **propagate** — a missing or non-PDF path raises rather than returning a failed `ConversionResult`.

### Example

```python
from pathlib import Path
from bmlib.fulltext import get_converter, list_converters

print(list_converters())            # ['pymupdf']

converter = get_converter()         # default: "pymupdf"
print(converter.name, converter.version)

result = converter.convert(Path("paper.pdf"))

if not result.success:
    print("conversion failed:", result.error_message)
else:
    print(result)                   # ConversionResult(SUCCESS, complete, 12/12 pages, ...)
    print(f"{result.completion_ratio:.0%} of pages, {result.char_count} chars")
    print(result.metadata.get("title", ""))
    for warning in result.warnings:
        print("warning:", warning)
    for message in result.engine_messages:
        print("MuPDF:", message)

    if result.is_complete:
        print(result.text[:500])
```

Guarding the optional dependency:

```python
from bmlib.fulltext import get_converter

try:
    converter = get_converter("pymupdf")
except ImportError:
    converter = None   # pip install bmlib[pdf] to enable
```

---

## Section Segmentation

Split a PDF's text into the standard sections of a biomedical paper —
abstract, introduction, methods, results, discussion, funding, conflicts,
data availability, and the rest of `SectionType`. Extraction needs
`bmlib[pdf]`; the segmenter itself is pure and works on any
`list[TextBlock]`.

```python
from pathlib import Path
from bmlib.fulltext import SectionSegmenter, SectionType, get_converter

converter = get_converter("pymupdf")
blocks = converter.extract_blocks(Path("paper.pdf"))       # list[TextBlock]
document = SectionSegmenter().segment_document(blocks)     # SegmentedDocument

methods = document.get_section(SectionType.METHODS)
if methods is not None:
    print(methods.title, methods.confidence)
    print(methods.content[:200])

print(document.to_markdown())
```

### Page furniture *(0.12.0)*

Before anything else, `segment_document` sets aside **page furniture**
(#591): running heads, footers, page numbers and licence stamps, which
otherwise land inside the section content wherever a page breaks — splitting
the paragraph that crosses the break, and putting the same boilerplate into a
retrieval index once per page. `page_furniture(blocks)` returns the indexes
it sets aside and `drop_page_furniture(blocks)` the rest, both in
`bmlib.fulltext.segmenter` (not re-exported). A line is a candidate when its
text with every run of ASCII digits read as `#` ("Page 3 of 12" and "Page 4
of 12" agree) recurs at one height on at least `FURNITURE_PAGE_RATIO` (0.4)
of the pages and on at least `FURNITURE_MIN_PAGES` (3) of them. One height is
a chain: lines with that text, in order of their top, each within
`FURNITURE_Y_TOLERANCE` (2 pt) of the one before, so a head that creeps down
the pages is still one. A bare number is a candidate only if it is its page's
index plus a constant, so a page number is furniture and a manuscript's line
numbers are not. A candidate is furniture only at its **page's edge** — the
candidates from the top of the page down to its first other line, and from
the bottom up — so a table continued on one grid over pages ("0.12" and "3.4"
both read `#.#`) is kept wherever a line of the page lies above and below it,
and more than `FURNITURE_MAX_EDGE_LINES` (20) at one edge are the page's own
content. A line whose `y` is not finite is never furniture. With the furniture
gone, a paragraph a page break interrupted reads on, the page-boundary gap
being negative.

The rule was measured over 231 PDFs (150 bioRxiv/medRxiv, 80 open-access
journal PDFs reached through Unpaywall, one *J Popul Ther Clin Pharmacol*
article): it sets aside 50,401 of 355,282 lines in 212 of them; the edge rule
keeps 380 the share rule alone would have taken — furniture the edge rule
misses, on a page whose text runs past it: bioRxiv's stamp for nearly all, and
a few running heads and page numbers — and the longest edge run of furniture
is 13 lines. The furniture found recurs on 0.35 to 1.0 of a document's pages (an
odd/even running head at 0.43–0.46; below 0.4 it is kept, as bioRxiv's stamp
on a document's landscape pages is), content repeating at one height on at
most 0.27, and moving the threshold from 0.3 to 0.6 moves the lines set aside
by 2%. Not measured, and possible: a figure's label alone at a fixed place at
the top of its own page, on 40% of a document's pages (figures at the end, one
per page), is set aside as furniture, its legend kept. Because the furniture no
longer sits in the body, the **median font size** the heading and title rules
compare against is the body's: in 7 of the 231 PDFs a body sentence the old
median (dragged to 8 pt by bioRxiv's stamp) had promoted to a heading is
prose again, and in 3 the font-size title fallback no longer clears 1.5× the
median (the title stays in the front matter; pass the known title as
`metadata["title"]`). A metadata title is checked against page 1's text
without its furniture, so one printed on page 1 only as its running head is no
longer found there. A running head on fewer than three pages — an odd/even
head in a document of five pages or fewer — is not caught.

### How sections are found

A line is a candidate heading when its font size clears the document's
median by the configured factor (`font_size_threshold`, default 1.2) — or
fails that but is bold or italic — and it is short (≤100 characters) and
contains at least one letter. A line's font must also reach the floor
`min_heading_size` (a constructor parameter, default 10.0), **capped at the
body's median size** *(0.13.0, `"pdf-4"`)*: a journal set in 8 pt sets its
headings in 8 pt bold, which the plain 10 pt floor refused, so such a paper
had no headings at all. **A line naming a section exactly** ("Results",
"INTRODUCTION", "2. Methods") needs less *(0.13.0, `"pdf-5"`, #628)*: any
size above the body's, or bold or italic down to 0.9 of it
(`_EXACT_HEADING_FLOOR_RATIO`). Cell sets its headings unbolded at 8.97 pt over
an 8 pt body (1.12×), and others set bold 9.5 pt headings under a 10 pt body;
both missed the ratio or the floor once the body size was measured by
characters. A partial match keeps both, since that is how a body line naming a
section became a heading. Candidate headings are classified against an
anchored, case-insensitive pattern table (`"3.  Results"` matches: leading
numbering and trailing punctuation are stripped first, after NFC). Besides
English, the table holds the headings papers in German, French, Spanish,
Portuguese, Italian, Dutch, Polish, Russian, Chinese and Japanese print
*(unreleased, `"pdf-8"`, #932*: `Methoden`, `Résultats`, `材料与方法`,
`参考文献`, `考察` …), each one counted in PMC's open-access papers in that language. A heading no
anchored pattern claims is tried against a few less common names, as the
whole heading only and at 0.7 *(0.13.0, `"pdf-7"`, #636)*: "Method",
"Result", "Discussions", "Experimental" and "Experimental Section"
(`SectionSegmenter.VARIANT_PATTERNS`). They are never searched within a line,
since `"result"` is a common word, and they get no relaxed size test, since
a bold "Method" or "Result" table column header is common: over the 1,114
local PDFs 18 papers move, 8 headings found and none lost, the 9 numbered
parents #628 kept as `OTHER` now `METHODS`, `RESULTS` or `DISCUSSION` with
their subsections, and one bold column header ("Method", PMC9713001) a
false heading. A body-sized "Result" set apart only by bold stays text.
Then comes a second, word-bounded partial pass at 0.7
confidence (`"Supplementary materials online"` → `SUPPLEMENTARY`), but only
when it is heading-sized or numbered: a body-sized line set apart only by
bold or italic must match exactly or carry a section number, since the
partial pass reads a bold credit line ("Methodology. A. Smith: ...") as
Methods. The median counts each line by its characters *(0.13.0,
`"pdf-5"`)*: a table set small, one short cell per line, can outnumber the
body's lines while holding a fraction of its text, and a median over lines
then took the table's size for the body's, so every body line was
heading-sized and each naming a section ("Methods: Five databases ...")
became a heading. Where the characters split exactly in half, the sizes
either side are averaged, and a line with no text does not count. Measured
over 1,114 local journal PDFs against the line median and the rules before
#628, the two changes together move 195 papers: about 550 body lines are no
longer headings, 482 headings are found that were not (most of them a plain
"Methods" or "References" just over the body), and 181 are lost, of which a
sample reads as genuine about half the time — mostly a numbered subsection
("3.3.1 Nitroimidazole") set at body size, which only a partial match names.

**A line in the paper's own heading face counts as bold** *(0.13.0,
`"pdf-5"`, #628)*. MuPDF flags bold and italic from the font's own flags,
and some journals set headings in a face of their own that is flagged
neither and whose name says nothing either (Frontiers' numbered subsections,
for one).
The faces of the lines that are headings and name a section exactly — less
the body's own face, the one holding the most characters, and a face with no
name — are the paper's heading faces, and a line in one is judged as a bold
line would be: a numbered one at the heading floor or over (the smaller of
`min_heading_size` and the body size) is a heading, an exact section name
down to 0.9 of the body size. Over the same 1,114 PDFs this finds 177
headings in 36 papers and loses none. Like a bold line, a line in a heading
face that opens with a quantity numbered like a subsection reads as one, a
line of prose included (#623). What it does not reach: a heading run in
with its first sentence on one line, and bold back matter set under 0.9 of
the body.

**A face named bold or italic is read as one** *(0.13.0, `"pdf-5"`,
#628)*. MuPDF leaves some faces unflagged that their names call bold or
italic: Advent 3B2's `AdvOT….B`, `.I` and `.BI` (Elsevier and others),
`Heavy`, `Black`, `Extrabold` and `Demi` weights, and an italic suffix run
into the family name (`MinionProIt`, `GulliverIT`): a `.B` or `.BI` face
in 223 of the 1,114 PDFs, a `.I` or `.BI` one in 203. A block is bold when
its dominant span is flagged bold **or** its font's name contains `bold`,
`black` or `heavy` (any case, so `Semibold` too), or `Demi` but not
`DemiLight` (lighter than regular, in Noto Sans CJK), or ends in `.B` or
`.BI`; italic when flagged italic or its name contains `italic` (any case),
ends in `.I` or `.BI`, or ends in `It`, `IT` or `Ita` only after a
lower-case letter or a hyphen. `Medium` and `Semi` alone (`SemiCn` is
semi-condensed) are not bold, and an `IT` or `Ita` closing a run of capitals
is an acronym. Of the `Ita` faces in the 1,114 PDFs, MuPDF flags all but
`MetaSerifOT-BookIta` italic; it sets 17 lines in one PDF, all book titles in
the reference list, and reading it moves no paper's sections. The span's
flags are left as MuPDF set them; only the block reads the name. Over the
same 1,114 PDFs, 44 papers move: 320 heading lines are gained, 250 of them
genuine headings, 29 the *Front Matter* section a paper opens once it has
headings, 39 Hindawi headings run in with their paragraph's first words (as a
flagged bold one already is), and 2 bold table header cells ("Results", on
two pages of PMC9798000); the 30 lost are each a paper's lone *Full Text*
placeholder. Of the about 2,500 faces in those PDFs, a wider word list
(`Bd`, `Ital` and `Oblique` among its words) calls 926 bold, of which MuPDF
flags 814, and 347 italic, of which it flags 248; the rule keeps only the
words that add a face the flags miss. None of the 9 papers whose body face
the name calls bold segments differently.

**Numbered headings nest** *(0.13.0)*. A heading opening with a section
number (`"2."`, `"2.1."`, `"2.1.3"`, each part one or two digits, the first
not starting with 0, then a letter) sits at that number's depth; an
unnumbered one is top level. A heading goes into the `subsections` of the
nearest earlier heading that is shallower, so `"2.1. Patients"` is a
subsection of `"2. Materials and methods"`. A subsection that names no
section (`"2.1. Patients"` names none) takes its parent's type and
confidence, unless the parent's own number does not open its number: after
an unnamed `"3. Metformin lowers glucose"` set as body text, a
`"3.1. Fasting glucose"` is text of `"2. Materials and methods"` rather than a
Methods subsection. **A numbered top-level heading that names none is kept
as an `OTHER` section when the next heading found numbers from it**
*(0.13.0, `"pdf-6"`, #628)*, and its unnamed subsections take `OTHER`
from it — so where `"3. Metformin lowers glucose"` is set as a heading
itself, it is an `OTHER` section with `"3.1. Fasting glucose"` as its
subsection. Before, the parent was dropped and every subsection numbered from
it with it, or filed under whatever unnumbered heading came earlier (an
*Abstract*, a *References*), since an unnumbered parent contradicts no number:
PMC9798000 lost 19. Such a heading is not kept if another heading is found
before its first subsection (a line dropped as text does not count), nor if
it is unnumbered, nor if it repeats the number of the outermost heading still
open (a figure's `"2θ degrees"` axis label under `"2. Results"` is read as
`"2 Theta degrees"`). Over the 1,114
local journal PDFs this keeps 96 such parents in 49 papers, every one read by
hand and a real section heading, finds 326 subsections that were lost, loses
no heading, and moves 50 subsections out from under the wrong parent; 9 of the
parents are a heading whose name the patterns miss (`"2. Method"`,
`"3. Result"`, `"5. Discussions"`, `"2. Experimental"`). Its confidence is
0.0, what `match_section_type` gives it, and its unnamed subsections take
that too; a named one keeps its own.
A bold quantity numbered like a subsection (`"2.5 mg/kg"` under
`"2."`) still reads as one; `"0.5 mM"` does not. A heading may **wrap** over
up to three lines in all, the continuation lines sharing its font, size,
weight, slant and page, starting at most 1.5 line heights below the line
above (top to top) on its left edge, carrying no number of their own, and
opening with a word that would not have fitted on the line above — so a
short italic `"2.1. Hypothesis"` does not take the italic body under it.
Their text is joined by a space into the title. A first line that matches a
pattern exactly is a whole heading. A 0.7 match is a lower-confidence
candidate — a heading-sized bold "Summary of findings" line or figure caption
can produce one — so callers reasoning about section content should check
`Section.confidence` and filter to 1.0 for certainty; a subsection that takes
its parent's type takes its confidence too. Duplicate
section types are possible; `get_section()` returns the first.
`match_section_type(text)` *(0.12.0; it was a private method)* is that
classification for a heading that did not come from a PDF: `(type, 1.0)` for
an anchored match, `(type, 0.7)` for a variant or a partial one,
`(SectionType.UNKNOWN, 0.0)` for none.

Sections are the text between consecutive headings. Four rules:

| Situation | Result |
|---|---|
| Text before the first heading | A `FRONT_MATTER` section, confidence 0.5 |
| No headings detected at all | One `UNKNOWN` section titled "Full Text", confidence 0.5 |
| A numbered top-level heading naming no section, a subsection numbered from it next | An `OTHER` section, confidence 0.0 *(0.13.0)* |
| A heading directly followed by another | Reported with `content == ""`, not dropped |

A section's content is its lines joined by `"\n"`, with a blank line at each
paragraph boundary: a vertical gap over 1.5× the line's height, or *(0.13.0)*
a **first-line indent** — a line set in from the line above by ½ to 4 ems,
the line above ending short of its right edge as a paragraph's last line
does, and the line after it back at the left edge — which journals set
without space between paragraphs use instead. A hanging indent (a reference
list) is not one: a reference's first line wraps at the margin, and its
further wrapped lines stay set in. A paragraph whose last line happens to
fill the measure gets no break.

### `TextBlock` granularity

`extract_blocks()` emits one `TextBlock` per text **line**. PyMuPDF starts
a new span at every font change, so span-level blocks would shatter a
mixed-font heading into fragments no anchored pattern can match. Font
attributes (`font_size`, `font_name`, `is_bold`, `is_italic`) are those of
the line's *dominant* span — the one contributing the most non-whitespace
characters — so a superscript reference marker cannot restyle its line;
`is_bold` and `is_italic` are its flags or its font's name (see above,
*0.13.0*).
A spacing accent drawn as a glyph of its own over the letter after it, as TeX
sets them (`"Nicol´as"`), is joined to the letter (`"Nicolás"`) where Unicode
has the pair as one character (`join_spacing_accents()`, *0.13.0*). The
letter must start left of the accent's middle, read from each character's
box (the blocks come from `get_text("rawdict")`), so a `´` typed as an
apostrophe (`"Alzheimer´s"`), a backtick quoting code and a ring used as a
degree sign, each followed one advance on, are kept. In a local draw of 401
PDFs (not committed), 1,403 accents in 41 of them sat over their letter and
105 in 31 did not.

`extract_blocks()` **raises** (`FileNotFoundError`, `ValueError`) rather
than returning a partial result. A file that cannot be read raises
`PDFExtractionError` *(0.12.0, #598)* — a `ValueError` subclass, so an
existing `except ValueError` still catches it — whose `kind` is the
`PDFErrorKind` `convert()` reports and whose message is `convert()`'s
`error_message`, the path left out (it was `ValueError("Failed to extract
text blocks from {path}: {e}")`). Its `engine_messages` are what MuPDF
said before the failure *(#619)*, empty where it said nothing. It pickles
with all three. Rust's `PdfTextExtractor` returns the same as
`PdfError { kind, message, engine_messages }`.
Unlike `convert()`, whose partial text is
useful, a partial block list is indistinguishable from a sparse PDF. A
page with no extractable text simply contributes no blocks. A
password-protected PDF is rejected by the same explicit `needs_pass` check
`convert()` uses — it already raised, but only because `get_text()` failed
of its own accord, under a message naming two causes at once; an extraction
that stopped raising would have returned `[]`, which is exactly what an
image-only scan returns.

Blocks arrive in the PDF's *content-stream* order. For born-digital
papers that is almost always reading order — column by column — but a
PDF whose stream interleaves its columns will interleave here too, and
the section boundaries the segmenter draws from these blocks inherit
that ordering.

Only `PyMuPDFConverter` implements extraction; test for the capability
with `isinstance(converter, LayoutExtractor)`.

### `SegmentedDocument`

| Field / method | Notes |
|---|---|
| `title` | The metadata title **where page 1 corroborates it**, else the largest first-page line when it clears the median font size by 1.5× — see below |
| `authors` | **Reserved** — never populated today |
| `sections` | Flat list, document order; `Section.subsections` is likewise reserved |
| `metadata` | Whatever was passed to `segment_document()`, stored as-is |
| `get_section(t)` | First section of that type, or `None` — an empty-content section means the heading exists with no body |
| `to_markdown()` | Title, authors, then each section preceded by a `---`/bold-uppercase-title banner before its `##` heading |
| `to_dict()` / `from_dict()` | JSON-safe round trip (`SectionType` serialises as its value); on `TextBlock` and `Section` too. `metadata` rides along as-is, so it is JSON-safe only if what the caller passed in was |

`segment_document()`'s `metadata` argument is optional; only `title` and
`file_path` are read from it.

#### How the title is chosen (0.9.1)

Real PDFs put junk in `/Title` — `"Microsoft Word - manuscript.docx"`,
`"untitled"`, the typesetter's job number — and the segmenter used to return
any non-empty value there verbatim, so junk beat a perfectly good large-font
first-page line (issue #56).

A metadata title is now believed only where **the document itself prints it**.
Both sides are normalised — line-break hyphenation closed up, **lines holding
nothing but a number dropped**, then NFKD, combining marks dropped,
lowercased, reduced to `[a-z0-9]+` tokens joined by single spaces (each
letter of a script written without spaces, Han, kana or Thai, is a token of
its own *(unreleased, `"pdf-8"`, #931)*, so a Chinese title of three
characters or more has three words or more and is found on page 1 like any
other) — and the title is accepted when page 1's normalised text contains it
**as whole tokens**. That absorbs case, the terminal period metadata usually
drops, en-dash versus hyphen, ligatures, diacritics and the line break a
wrapped title carries, while rejecting a string the paper never states.

**Cyrillic, Greek and Korean titles** *(unreleased, `"pdf-9"`, #940)*: a
token may also hold Cyrillic and Hangul letters, and Greek letters three or
more together, so a Russian, Ukrainian, Greek or Korean title has words to
count and to find. What that means in each script:

- **Cyrillic**: `й` reads as `и` and `ё` as `е`, as `é` reads as `e` (NFKD
  splits off the mark, on both sides alike).
- **Greek**: accents are dropped and a final `ς` reads as `σ`, so a title
  set in capitals matches. **A Greek letter alone or in a pair is still a
  separator**, because English titles use them as symbols (`TGF-β`, `γδ`)
  and the `/Title` often drops them or the page prints them from a symbol
  font; the price is that a Greek word of one or two letters (`η`, `με`) is
  neither counted nor compared. A `Δ` the page prints as U+2206 INCREMENT is
  read as `Δ`.
- **Korean**: a syllable is compared as its jamo, however the PDF spells it,
  and U+318D `ㆍ` between two words is the interpunct it is typeset as. A
  title the page wraps inside a word, as Korean typesetting does without a
  hyphen, is refused: a line break separates two tokens.

Every other letter outside ASCII still separates: `ø` and `ß`, Arabic,
Hebrew, Devanagari. A title wholly in one of those scripts normalises to
nothing and is refused.

The line-number step matters more than it sounds: preprint servers number the
lines of a submitted manuscript and PyMuPDF reports each number as its own
line, *between* the lines of the title beside it — so without it every
line-numbered preprint whose title wraps is rejected.

Three consequences worth knowing:

- **A page 1 with no extractable text accepts the metadata title.** An
  image-only scan makes corroboration a test that *cannot be run*, not one
  that failed, and the metadata is then the only title signal there is.
- **A page 1 that could not be read at all rejects it.** A page whose
  extraction raised, or a document with no pages, is a test that *failed* —
  the opposite case, and the one with the least reason to trust what the file
  says about itself.
- **A rejected title falls through to the font heuristic**, which may return
  the largest first-page line or nothing at all. Note the fallback returns one
  *line*: measured over the corpus it recovers the title's first line in 38%
  of rejections and never the complete record title. Losing a title is the
  intended trade: a junk title is asserted as fact by a document the caller
  trusts, while a wrongly rejected one is usually recovered off the page.

Containment is anchored to whole tokens rather than being a bare substring
test. Unanchored, a `/Title` truncated mid-word — which producers emit
routinely — matched the page it was cut from, and was then returned verbatim
*and* with enough confidence to beat the fallback that would have recovered
the whole line.

**Every rejection is logged at `DEBUG`, with its reason and the offending
title** — `bmlib.fulltext._titles`. The four reasons (blank or word-less,
a known junk shape, a page that could not be read, a title page 1 does not
print) collapse into one `None` at the API, because every caller asks a
binary question; the operator asking "why did bmlib drop the good title on
this paper" gets the answer from the log instead.

The rule and its reject-list backstop are measured against
`tests/data/pdf_metadata_titles.json`, a corpus of real Europe PMC and
bioRxiv PDFs collected by `scripts/sample_pdf_metadata_titles.py`. **Run that
sampler before changing either.** Its 175 `europepmc` rows predate #494 but are
Europe PMC's own PDFs all the same (each `file_name` is `<id>?pdf=render`); its
150 `biorxiv` rows were drawn from `/pubs` on 2026-10-27 *(0.12.0)*,
replacing 60 drawn from `/details` before #325. Every row carries a
`definitions` stamp, and rows written since #503 the PDF's `url`; the sampler
refuses to resume a journal written before #503.

---

## Canonical text *(0.12.0)*

`bmlib.fulltext.canonical` turns a paper, whatever its format, into **one
string** and records the title, every heading and every block as a span into
it, so everything that points into the paper (retrieval chunks, citations,
highlights) points into the same text. Rust has the same API under
`bmlib::fulltext::canonical`; `tests/fixtures/canonical_text.json` holds the
two together.

```python
from bmlib.fulltext import JATSParser
from bmlib.fulltext.canonical import (
    canonical_from_jats, canonical_from_markdown, canonical_from_plain_text,
)

doc = canonical_from_jats(JATSParser(xml_bytes).parse())
doc.text                                  # the whole canonical text
title = doc.title_span and doc.span_text(doc.title_span)  # None when untitled
for section in doc.sections:              # flat, in order; level 1 is top
    heading = section.heading_span and doc.span_text(section.heading_span)
    for block in section.blocks:          # kind: "paragraph" or "table_row"
        print(section.level, heading, block.kind.value, doc.span_text(block.span))
doc.converter_version                     # "jats-8"
```

- **Spans count Unicode code points**, half-open `[start, end)`: Python's
  string indices and Rust's `char`s. A byte offset differs from the first
  non-ASCII character (`é`), a UTF-16 (JavaScript) one from the first
  character outside the Basic Multilingual Plane (`𝛽`); convert at your own
  boundary.
- **Layout**: title, then each section's heading (if any) and its blocks,
  every piece separated by `BLOCK_SEPARATOR` (`"\n\n"`), which belongs to no
  span; the spans and separators cover the whole text exactly. Whitespace
  runs collapse to one space (Unicode `White_Space`). An
  empty block is dropped, and so is a section left with neither heading nor
  blocks; a heading with no blocks is kept. A table row's cells are joined by
  `CELL_SEPARATOR` (a tab), so `find_passage` matches a quote that separates
  them with spaces.
- **JATS**: title; `Abstract` with each abstract part as a level-2 section;
  the body sections, nested by level, back matter included (a section with
  neither heading nor prose is dropped and its subsections take its level);
  `Funding` (statements, then awards); `Author contributions` (one
  `‹name›: ‹role›, ‹role›` block per author with a `<role>`, as PLOS deposits
  CRediT); `Figures` (each figure a level-2 section headed by its label:
  caption, notes); `Tables` (label: caption, header rows, body rows, notes);
  `References`, one block per reference, its deposited label followed by its
  `formatted_citation` (so a body citation `[12]` finds reference 12, and a
  reference that formats as nothing keeps its label). These headings, except
  `Author contributions`, are the labels `to_html()` prints; nothing else is
  invented, so unheaded prose is an untitled section. Exhibits follow the
  body, as in `to_html()`. Cross-reference links (`[Fig 1](#f1)`) read as
  their text wherever the reader wrote them: body, abstract, captions, notes,
  funding. Only a `#` target is a link, so a literal `[Ru(bpy)3](ClO4)` in a
  caption or a cell is kept.
- **Markdown**: a small subset, hand-written in both languages: ATX and setext
  headings (a level-1 heading before any content is the title), paragraphs,
  list items (one block each; a bullet loses its marker, a number keeps it,
  and a numbered line interrupts a paragraph or a bulleted item only when it
  starts at 1, so a wrapped `2019.` stays in its sentence; an underline under
  a list item is a break, not a heading), `>` quotes, fenced code (inline
  markup not stripped; its lines collapse to one paragraph like any other;
  inside a quote its `>` markers are stripped and it ends at a line carrying
  fewer of them, and a line opening a backtick fence whose info string holds
  a backtick is read as inline text instead,
  as in CommonMark — *(0.13.0)*, `"markdown-2"`, #548),
  pipe tables (rows; the delimiter row after a table's first row is dropped)
  and thematic breaks (dropped). A link's target may hold balanced
  parentheses, as a Lancet DOI's `(20)` does, but whitespace only as
  `url "title"`, so `[1](see Smith (2019))` stays text. A link with empty
  text leaves nothing, as it renders.
  Inline emphasis, code spans (a backtick run closes at the next run of the
  same length), links, images, autolinks and backslash escapes are stripped to
  their text; emphasis neither opens after nor closes before a letter or
  digit, so `snake_case`, `IL_6` and `2*3*4` stay as written (Python's
  `str.isalnum` and Rust's `char::is_alphanumeric` differ for a few marks and
  symbols such as `Ⓐ`, so emphasis next to one may be read differently).
  HTML is kept as text. A paragraph of unclosed openers (`(_a `, `[a `,
  `<http://a` or backtick runs of growing length, repeated) no longer costs
  quadratic time *(0.13.0, #549)*; 80 kB of the first took about a minute
  before.
- **Plain text**: one untitled section, paragraphs separated by blank lines
  (`split_paragraphs`); the title, if known, is passed in.
- **PDF**: `canonical_from_segmented(SectionSegmenter().segment_document(blocks,
  metadata))` takes the segmenter's `SegmentedDocument`, so it needs no PDF
  library itself. The title is the document's (a title passed as
  `metadata["title"]` is used when page 1 prints it); each section is a
  level-1 section headed by the heading the segmenter detected, a hand-built
  `subsections` entry one level deeper; front matter and the no-headings
  fallback are untitled, since "Front Matter" and "Full Text" are bmlib's
  labels and not the paper's; paragraphs are the content's blank-line runs.
  The text is the extraction's: a table's cells may run together, a hyphen at
  a line break is kept with a space after it (`dose- response`), and a title
  read off page 1 is often in the front matter too. A **soft** hyphen
  (U+00AD) followed by white space inside a paragraph is removed with that
  space (`preva\u00ad` / `lent` gives `prevalent`; `join_soft_hyphens`), since
  it says the word was broken; only a PDF that maps its breaks to U+00AD
  carries one *(0.12.0, `"pdf-2"`)*. Both languages extract with MuPDF —
  Python through PyMuPDF, Rust through the `mupdf` crate (PDFium until #590,
  *0.12.0*) — so two fixtures hold them together: one from the
  `SegmentedDocument` on (its `to_dict()` form), and `pdf_extraction.json`
  from a committed PDF's bytes to the blocks and the canonical text. The two
  MuPDF builds are different releases (the crate bundles 1.27.2, `pymupdf`
  is at 1.28 or later), so a line's box may differ slightly, and over #590's
  151-PDF corpus 143 PDFs gave identical lines; the rest differ in combining
  accents placed before or after a space, in glyphs with no Unicode, and in
  the boxes of lines holding a maths font.
- **HTML** (extra `html`; Rust feature `html`): `canonical_from_html(html)`
  takes the page as text and reads it by fixed rules. Script, style,
  navigation (`nav`, `aside`), forms, media, `svg`, `template`, `noscript`,
  `noembed`, `noframes` and any element with a `hidden` attribute (but
  `hidden="until-found"`, collapsed content a reader can still find) are
  dropped with their content. The root is the `<article>` holding the most
  text (the first on a tie) if it holds at least half the body's text
  (`MIN_ARTICLE_SHARE`, unmeasured; a related-article card marked up as an
  `<article>` beside the paper does not displace it), else the first `<main>`
  or `role="main"` element, else `<body>`. The title is the
  first `<h1>` with text that the walk over the root reaches (not one inside a
  table row), which is then not a section, else `<meta
  name="citation_title">`, else `<title>`; a page with no `<body>` (a
  frameset) or a hidden one is read from its `<html>` element less its
  `<head>`, so it has a title and no text. `<h1>`–`<h6>` start a section at
  their level, content before the first one is an untitled level-1 section, a
  block element (`p`, `div`, `li`, `section`, `figcaption`, …) ends the
  running paragraph, inline markup runs on (a `<sup>` or `<sub>` of digits in
  Unicode's characters, `10³`, *unreleased*, #952), and `<br>` is a space. A
  `<tr>` is a table row of its `<td>`/`<th>` cells. Both languages parse with html5ever
  (through markupever in Python, scraper in Rust), so a malformed page builds
  the same tree in both; the versions differ (0.40 and 0.39), and the shared
  fixture holds them together from the HTML source. Pass text: bytes raise
  `TypeError` (markupever would decode them lossily). Every walk is iterative,
  so deep nesting costs no stack. html5ever's own parse is quadratic in
  nesting depth, which no size cap admitting an article-sized page bounds, so
  the page is parsed in chunks of `HTML_PARSE_CHUNK` code points and one still
  being parsed after `HTML_PARSE_SECONDS` (30) raises `HtmlParseTimeoutError`
  (a `ValueError`, so catch it first; Rust returns `HtmlError::TimedOut`).
  The clock is read between chunks, and one chunk's own time grows with the
  depth open before it, which only a tag deepens, so a page holding more than
  `HTML_MAX_TAGS` (666,666) `<` is refused unparsed with
  `HtmlPageTooLargeError` (also a `ValueError`, its `tags` the count; Rust
  `HtmlError::TooLarge { tags }`) *(0.14.0)*. At that count the worst page
  measured is converted or refused within about twice the budget (#654). A
  page's length is not capped *(0.14.0)*: until #656 a page longer than
  2,000,000 code points was refused, and 6 of 81 article pages saved with
  SingleFile were, their images and fonts inline as `data:` URIs, which hold
  no `<` (the longest 13.3 million code points; each saved page converts in at most
  0.16 s and 88 MB, and the most `<` on any of 295 real pages is 6,447). The clock is wall time, so a loaded machine
  can refuse a page an idle one accepts, and a timeout is worth retrying
  elsewhere; a page too large is not. html5ever also rebuilds every
  formatting element a closed block left open each time text follows, so a page of 91 KB
  can have it build elements with the square of its length, gigabytes of them
  (#723). Python therefore parses in a child process (`sys.executable`; a
  frozen application gets a `RuntimeError`), killed once it holds more than
  `HTML_PARSE_MAX_BYTES` (1 GiB) with `HtmlParseMemoryError` (a `ValueError`),
  which needs `psutil`, in the `html` extra. Rust counts the elements it
  creates and stops past `ELEMENTS_PER_TAG` (3) per `<` plus
  `HTML_ELEMENT_ALLOWANCE` (`HtmlError::TooManyElements`, which carries `tags`;
  `HtmlError` is `#[non_exhaustive]`) *(0.14.0)*; until #656 the budget was
  one per code point, which a page could raise by padding. On 295 real pages,
  142 fetched and 153 saved, none created more elements than its `<` count and
  the child's peak was 88 MB, so neither limit decided one; a small page shaped
  like #723's can still be refused by Rust and converted by Python
  *(0.14.0)*. Neither is worth retrying.
  A page with neither `<article>` nor `<main>` may contribute its site name as
  the title.
- **Is it the whole paper?** A publisher's abstract page converts as cleanly as
  its full-text page. `assess_full_text(text)` reads any canonical text and
  returns a `FullTextAssessment`: `is_full_text`, the `section_types` its
  headings were classified as (by `bmlib.fulltext.segmenter.match_section_type`)
  and `body_words`. The headings may be in any of the languages the table holds
  (#932). It is a paper when a *Methods* heading and a *Results* or *Discussion*
  one lie outside the abstract and the references, and the blocks outside the
  abstract and the references hold at least `MIN_BODY_WORDS` (1,000) words. A
  section nested under *Abstract* (or *References*) is theirs, so a structured
  abstract's own *Methods* does not count. The threshold is **unmeasured**, and
  a paper without IMRaD headings (a case report, a letter) fails, so treat
  `False` as "ask", not as proof. `True` is not proof either: a landing page
  whose *Cited by* or *Similar articles* list is long enough can pass (#560).
- **Versions**: `converter_version` is `"<format>-<n>"` from
  `JATS_CANONICAL_VERSION`, `MARKDOWN_VERSION`, `PLAIN_TEXT_VERSION`,
  `PDF_CANONICAL_VERSION` (which moves with the segmenter too: `"pdf-3"` sets
  page furniture aside, *0.12.0*; `"pdf-4"` caps the heading floor at the
  body size, takes italic as well as bold, refuses a partial match at body
  size, nests numbered headings, wraps headings, joins spacing accents and
  breaks paragraphs at first-line indents, *0.13.0*; `"pdf-5"` measures
  the body size by characters, not lines, *0.13.0*; `"pdf-6"` keeps an
  unnamed numbered top-level heading its subsections number from, as
  `OTHER`, *0.13.0*; `"pdf-7"` names "Method", "Result", "Discussions"
  and "Experimental" headings, *0.13.0*; `"pdf-8"` names headings in ten
  other languages and reads a title in a script without spaces, #931 and
  #932, *unreleased*; `"pdf-9"` reads a title in Cyrillic, Greek or Korean,
  #940, *unreleased*) and `HTML_CANONICAL_VERSION`. `"jats-8"` and `"html-2"`
  print a script's digits as Unicode does (`10³`, #952, *unreleased*). A
  stored canonical text whose version is older than the current one may be
  laid out differently now; what to do about that is the caller's call.
- **Storing it**: `to_dict()` / `from_dict()` (Rust: serde, and
  `CanonicalText::from_value`, which validates). `validate()` checks the
  layout exactly: every span non-empty, in order, separated by
  `BLOCK_SEPARATOR` alone, and covering the text to its end; `assemble()`
  validates what it returns. A malformed stored value raises `ValueError`
  (Rust: `CanonicalError`), both languages refusing the same list
  (`refusals` in the shared fixture).

### Chunks for retrieval *(0.12.0)*

`chunk_canonical(text, max_chars=DEFAULT_MAX_CHARS, overlap_chars=DEFAULT_OVERLAP_CHARS)`
splits a `CanonicalText` into `Chunk`s for embedding, section by section in
document order. A `Chunk` is the `section_index` it lies in and a `TextSpan`
into the canonical text, so a hit points into the same text as everything else.

```python
from bmlib.fulltext.canonical import CHUNKER_VERSION, canonical_from_markdown, chunk_canonical

doc = canonical_from_markdown(
    "# A trial\n\n## Methods\n\nWe enrolled 40 patients (see Fig. 2). Dose was 5 mg.\n\n"
    "## Results\n\nMortality fell."
)
for chunk in chunk_canonical(doc, max_chars=40, overlap_chars=20):
    heading = doc.sections[chunk.section_index].heading_span
    print(doc.span_text(heading), "|", doc.span_text(chunk.span))
# Methods | We enrolled 40 patients (see Fig. 2).
# Methods | Dose was 5 mg.
# Results | Mortality fell.
```

- **Sentences**: a block splits at a `.`, `!` or `?` followed by whitespace,
  unless the token before the mark (leading `([{"'“‘` stripped, ASCII only,
  compared lower-case) is in `ABBREVIATIONS` — bmlibrarian's
  `adaptive_chunker_optimized.py` list as a whole-token check, plus `figs`,
  `e.g`, `i.e`, `cf` and `approx`. So `(see Fig. 2)` does not end a sentence.
- **Packing**: a section's sentences are packed in order into chunks of at
  most `max_chars` code points. A chunk never crosses a section, may cross its
  blocks, and starts and ends on non-whitespace. `max_chars` is a **hard cap**,
  unlike bmlibrarian's: a longer sentence is cut at whitespace, or at the cap
  where it has none (counting code points, so a cut can part a combining mark
  from its letter). Nothing is dropped — every non-whitespace code point of
  every block lies in some chunk.
- **Overlap**: the next chunk starts with the previous one's last whole
  sentences that lie within `overlap_chars` of its end (never its first
  sentence), unless they would leave the next sentence no room.
- **Not chunked**: the title and the headings; reach a chunk's heading through
  `section_index`. A text of a title and headings alone gives no chunks.
- **Sizes**: `DEFAULT_MAX_CHARS` (1000) and `DEFAULT_OVERLAP_CHARS` (100),
  bmlibrarian's `chunk_embedder.py`. `ValueError` if `max_chars < 1`,
  `overlap_chars` is negative or not below `max_chars`, either is not an
  `int` (a `bool` included), or the text fails `validate()`.
- **Storing them**: `Chunk.to_dict()` / `from_dict()`
  (`{"section_index": …, "span": {"start": …, "end": …}}`; `ValueError` for a
  malformed value or a negative index). A chunk does not carry
  `CHUNKER_VERSION` (1, pinned in `tests/test_renderer_version.py` and bumped
  whenever any chunk can move); store it beside the canonical text's
  `converter_version`, since either moving makes a stored chunk and its
  embedding stale. Python and Rust are held together by
  `tests/fixtures/canonical_chunks.json`.

### Canonical model reference *(0.12.0)*

All model types are frozen dataclasses except `SectionDraft`.

| Name | What it is |
|------|------------|
| `CanonicalText` | `text`, `title_span: TextSpan \| None`, `sections: tuple[CanonicalSection, ...]`, `source_format`, `converter_version`. `span_text(span)` (`ValueError` outside the text), `spans()` (every span, title first, in order), `validate()`, `to_dict()` / `from_dict()` |
| `CanonicalSection` | `level` (`TOP_LEVEL` is 1), `heading_span: TextSpan \| None`, `blocks: tuple[CanonicalBlock, ...]`. Sections are a flat list in document order; one nests under the nearest earlier section with a lower `level`, and levels may skip (Markdown `#` then `###`) |
| `CanonicalBlock` | `kind: BlockKind`, `span: TextSpan` |
| `TextSpan` | `start`, `end`: half-open code-point range. Construction raises `ValueError` unless both are `int` and `0 <= start <= end`; `to_dict()` / `from_dict()` |
| `BlockKind` | `PARAGRAPH` (`"paragraph"`), `TABLE_ROW` (`"table_row"`) |
| `SourceFormat` | `JATS`, `MARKDOWN`, `PLAIN_TEXT`, `PDF`, `HTML`; the value is the `converter_version` prefix (`"plain_text"`, …) |
| `BlockDraft` | A block before layout: `kind`, `text`. `BlockDraft.paragraph(text)`; `BlockDraft.row(cells)` normalises each cell and joins them with `CELL_SEPARATOR`, keeping an empty cell's place (a row of empty cells is an empty block, dropped) |
| `SectionDraft` | `heading` (`""` for none), `level`, `blocks: list[BlockDraft]` |
| `assemble(title, sections, source_format, converter_version)` | The one layout every converter hands its drafts to: collapses whitespace in title, headings and paragraphs, drops empty blocks and sections left with neither heading nor blocks, records every span, and returns a validated `CanonicalText` (`ValueError` for a level below `TOP_LEVEL`). A caller with its own format can use it too |
| `BLOCK_SEPARATOR`, `CELL_SEPARATOR`, `TOP_LEVEL` | `"\n\n"`, `"\t"`, `1` |

```python
from bmlib.fulltext.canonical import TOP_LEVEL, BlockDraft, SectionDraft, SourceFormat, assemble

doc = assemble(
    "My  paper",
    [SectionDraft("Results", TOP_LEVEL, [
        BlockDraft.paragraph("Mortality\n fell."),
        BlockDraft.row(["Arm", " n "]),
    ])],
    SourceFormat.PLAIN_TEXT,
    "plain_text-1",
)
doc.text   # 'My paper\n\nResults\n\nMortality fell.\n\nArm\tn'
```

The helpers the converters share are public too:

| Name | Does |
|------|------|
| `is_white_space(ch)` | Unicode `White_Space`, as Rust decides it: `str.isspace()` less U+001C–U+001F |
| `normalise_whitespace(text)` | Each run of `is_white_space` characters to one space, then trimmed |
| `count_words(text)` | Runs of non-`is_white_space` characters, each character of a script written without spaces (`is_unspaced_script`, `UNSPACED_SCRIPT_RANGES`: Han, kana, Thai, Lao, Khmer, Myanmar) a word on its own; what `body_words` counts |
| `split_lines(text)` | Lines, `\r\n` and a lone `\r` read as `\n` |
| `split_paragraphs(text)` | `BlockDraft` paragraphs separated by blank (whitespace-only) lines, each line joined by a space; plain text's and the PDF converter's rule |
| `strip_inline(text)` | Inline Markdown markup removed (emphasis, code spans, links, images, autolinks, escapes), as the Markdown converter reads it |
| `strip_links(text)` | Each `[text](#id)` cross-reference link the JATS reader wrote reduced to its text; a link whose target does not start with `#` is kept |
| `sentence_spans(text, span)` | The sentences of `text[span.start:span.end]` by the chunker's rule, as spans into `text`, each starting and ending on non-whitespace |
| `is_abbreviation(text, start, mark)` | Whether the token before `text[mark]`, not reaching back past `start`, is in `ABBREVIATIONS` |
| `ABBREVIATIONS` | The chunker's frozenset of abbreviation tokens (lower-case, no final `.`) |

## FullTextError, FullTextUnavailableError and FullTextExhaustedError

```python
class FullTextError(Exception):
    """Error during full-text retrieval."""


class FullTextUnavailableError(FullTextError):
    """A source answered, and it has no free full text for this article."""


class FullTextExhaustedError(FullTextError):
    """The chain retrieved nothing and has no link to fall back on (#565)."""
    faults: list[str]   # fault type names the tiers swallowed, in order
    absences: int       # sources that answered and had nothing
```

All three are defined in `bmlib.fulltext.service` and exported from `bmlib.fulltext`. `FullTextError` is used in two ways:

- **Internally**, by the fetch helpers to signal a failed attempt (`Europe PMC HTTP 503`, `Unpaywall HTTP 500`, and so on). These are caught by `fetch_fulltext()`, logged individually at `DEBUG`, and never reach the caller — though their *number* and type reach the log at `WARNING` if the whole chain then comes up empty.
- **Externally**, from `fetch_fulltext()` itself, when nothing was retrieved and neither a `doi` nor a `pmid` is available for a fallback URL. See **Raises** under `fetch_fulltext()` for the two messages.

`FullTextUnavailableError` is the subclass raised where a source *answered* and had nothing: any 404 from Europe PMC, NCBI, Unpaywall or a fetcher-supplied URL, an Unpaywall record with no OA location, an NCBI reply carrying no article at all. It is an **internal signal and never escapes** — every tier swallows it, and neither of `fetch_fulltext()`'s own raises is one. It exists so the exhaustion summary can separate "this paper is paywalled" from "this source is down", which one type could not do (`Unpaywall HTTP 503` and `DOI not found in Unpaywall` were both plain `FullTextError`). Nothing that catches `FullTextError` is affected by the split.

`FullTextExhaustedError` *(0.13.0 — #565)* is the subclass `fetch_fulltext()` raises for an exhausted chain with no link to degrade to. Read `faults` rather than the message: empty means nothing the chain asked failed (a refused identifier is not a fault, #603), so a retry now would get the same answers; non-empty means a retry may succeed. It pickles with its fields and anything added to it (a note). Rust's `FullTextError::Exhausted { message, faults, absences }` is the same, with the fault names `tier_faults` uses in each language: a non-200 is `FullTextError` in both, while a transport failure is httpx's class name in Python (`ConnectError`) and `TransportError` in Rust — so branch on whether `faults` is empty, not on the names.

Helpers called directly (e.g. `JATSParser`) may raise their own exceptions unchanged.

---

## Integration Example

The service, cache and — separately — the PDF converter, in one workflow. The service already extracts a cached PDF into `html` when `bmlib[pdf]` is installed (`content_kind="extracted"`); the explicit conversion below covers `convert_pdfs=False` or a missing extra.

```python
from pathlib import Path

from bmlib.fulltext import FullTextError, FullTextService, get_converter

service = FullTextService(
    email="lab@university.edu",
    cache=None,          # a default FullTextCache() is created, or None if it cannot be
)

def get_fulltext_text(doi: str, pmc_id: str = "", pmid: str = "") -> str | None:
    """Return article text, preferring parsed HTML and falling back to PDF text."""
    try:
        result = service.fetch_fulltext(
            pmc_id=pmc_id or None,
            doi=doi or None,
            pmid=pmid,
            identifier=doi,      # required for the disk cache to engage
        )
    except FullTextError:
        return None

    # Best case: JATS XML rendered to HTML (also written to the cache).
    if result.html:
        return result.html

    # A PDF was downloaded and cached — convert it ourselves.
    if result.file_path:
        conversion = get_converter().convert(Path(result.file_path))
        if conversion.success and conversion.char_count > 0:
            return conversion.text

    # Only a URL is available (pdf_url or web_url); nothing to extract.
    return None
```

Bulk callers should add their own delay between `fetch_fulltext()` calls — bmlib does no rate limiting.
