# Changelog

All notable changes to bmlib are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); bmlib follows
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **The transparency agent** (StudyAnalyzer's design
  `2026-12-09-transparency-design.md`), both languages, held together by
  `tests/fixtures/registry_ids.json` and
  `tests/fixtures/transparency_replies.json` (written by
  `scripts/make_transparency_replies.py`). Three modules, reached by module
  path and not re-exported at the `quality` root: `registry_ids` (finds
  clinical-trial and review registry IDs in a text), `transparency_models`
  (reads a reply under the strict-evidence rule: five statements, in order
  `funding`, `conflicts_of_interest`, `data_availability`,
  `author_contributions`, `registration`; no number from the model) and
  `transparency_agent` (`assess` and `recheck`; a paper too long is condensed
  or refused, never cut). They are the model's reading of the paper;
  `bmlib.transparency` remains the API analyzer.
- **A registry ID is checked against the quote given for it** (#876, both
  languages). `RegistryId.id_in_quotes()` is true when a located quote prints
  the ID; an ID the model got wrong beside a real quote is kept, and reads
  false. `registry_ids.quote_holds_id(quote, ident)` is the rule: letters and
  digits are compared, so `NCT 05167019`, `NCT# 03393013` and a EudraCT
  number with typographic hyphens hold their IDs. Nothing in the reply's
  stored form changes. Shared fixture: `quotes` in `registry_ids.json`,
  `ids_in_quotes` in `transparency_replies.json`.
- **The registry-ID patterns widen** (Python and Rust): PROSPERO accepts a
  bare `CRD` plus 11 digits, and INPLASY, OSF and EU CTR IDs are found.
  EudraCT accepts connectors between the word and the number (`number:`,
  `No.`, `-Nr.`, `#`). `is_registry_id` accepts the bare EudraCT number
  through the new public `WHOLE_ONLY_PATTERNS` (both languages), which running
  text never matches. A leading PROSPERO or EudraCT word is dropped when IDs
  are compared.
- **`is_industry_funder` is public** in `bmlib.transparency.analyzer`;
  `_is_industry_funder` stays as an alias.
- **CRediT roles in the JATS canonical text** (`jats-2`), both languages:
  the reader reads each `<role>` in an author's own `<contrib>` into
  `JATSAuthorInfo.roles` (PLOS deposits contributions only this way), and
  `canonical_from_jats` lays them out under `AUTHOR_CONTRIBUTIONS_HEADING`
  (`Author contributions`), after `Funding`, one `‹name›: ‹role›, ‹role›`
  block per author with a role. `JATS_CANONICAL_VERSION` is 2, so stored
  `jats-1` texts, and the chunks, embeddings and citations pointing into
  them, re-derive. A `<role>` is no part of a name it sits in
  (`<collab>WHO<role>Analysis</role></collab>` is `WHO`), so a collaboration
  name in `to_html()` can move: `RENDERER_VERSION` is 8, so every cached
  full text re-renders once, on its next read. Rust now cuts a marker, an
  affiliation, a roster and a role from a contributor's own name as Python
  does (a `<collab>` kept them all), so the name each block opens with is the
  same in both languages. bmlib-ffi: `JatsAuthor.roles`.

- **The Retraction Watch export in a library** (StudyAnalyzer's design
  `2026-12-08-overview-retraction-design.md` §4), both languages and the FFI:
  `Library.retraction_watch()` and `ExportStore` (a library's
  `retraction-watch/` or an app's own folder) with `list`, `save` (written
  once as `export-YYYY-MM-DD-<12 hex>.csv`), `read` (digest-checked),
  `record_use` (one `bmlib-retraction-watch-record` per installation) and
  `remove_unused`, which removes copies older than the one kept that no
  record names, and nothing while a record cannot be accounted for; `export_name`, `parse_export_name`,
  `parse_export_record`, `render_export_record`. Held together by
  `tests/fixtures/library_retraction_watch.json`. bmlib-ffi:
  `RetractionWatchStore`, `PaperLibrary.retraction_watch()`.

### Fixed

- **An oversized item cut at a sentence break is no longer skipped** (#892,
  both languages). `context_processor` took the measured overflow off the
  budget it had offered the splitter, which is right only when the splitter
  fills its budget. The chunker ends a piece at the last sentence or paragraph
  break below it, so a budget a few characters smaller returned the same
  pieces, and after four tries the item was skipped ("no split budget small
  enough to fit the decoration"; 8 of 619 long papers at the 48,000 default in
  the review that found it). An item whose text fits the limit and whose
  decorated form does not was skipped the same way. The overflow now comes off
  the longest piece the trial split actually cut, which the new
  `IterativeContextProcessor.content_chars(item)` reports for a `str` and a
  `ConsolidatedItem`, and `LLMChunkProcessor` for a scored chunk. A subclass
  that overrides `split_oversized_item()` for its own item type may override
  `content_chars()` too; one that does not keeps the old rule. A split that
  succeeded before returns the same pieces (the Rust oracle corpus is
  unchanged but for two new cases).

- **A `europepmc` record that starts matching after its day settled is fetched**
  (#858, both languages). A completed day was never fetched again three days
  after it ended, so open access granted later, a publication type added by
  later indexing and a full text dated on an old day were lost in silence. Over
  days already settled, the search `OPEN_ACCESS:Y` had gained 2,611 records on
  29 of 34 (#833's run 5; one whose text arrived on a newer day is fetched
  there, so not all were lost). `recheck_days` reaches only days inside the
  window.
  `SourceDescriptor.recheck_age_percent` (new, `0` by default) has `sync()`
  fetch a settled day again, whatever the window, once the time since its last
  fetch reaches that percentage of the age it had then. `europepmc` declares
  `EUROPEPMC_RECHECK_AGE_PERCENT = 50`: with a run a day, ages of about 3, 5, 8,
  13, 20, 31, … 364, 547 days. No other source changes.
  - **What it costs**: about 15 more days a daily run over a ledger six years
    long. A day's re-fetch is one request for a narrow query.
  - **What it leaves**: a late record can take up to half its day's age to
    arrive.
  - **On upgrading**, the first run also fetches every day already due: a
    ledger left alone for a month re-fetches each day that was under two months
    old when last fetched.
  - Held together by thirteen new `days_needing` oracle cases.
- **Many markers in one `<aff>` no longer slow the JATS reader to a crawl**
  (#883, both languages; `bmlib.fulltext.jats_parser`). Every `<sup>` read
  the affiliation's whole segment again to see whether it opened it, and
  every `<target>`'s segment was held against every cut of the `<aff>`.
  4,000 of them took 1 to 3 s in Python, growing with the square; 16,000 now
  take 0.1 to 0.3 s. What is known of a segment is kept, and the cuts are
  made once. Nothing a document reads moves: with the Python reader diffed
  against `main` over every field of the article, the HTML, the canonical
  text and every line logged, 0 of 8,118 served and 0 of 97,909 archive
  articles move, nor do 60,000 generated affiliations, so `RENDERER_VERSION`
  and `jats-4` stand.
- **Many empty elements in one paragraph no longer slow the JATS reader to
  a crawl** (#879, both languages; `bmlib.fulltext.jats_parser`). The close
  of every element without a text buffer of its own (a `<break/>`, a
  `<target/>`) normalised, and in Rust copied, its parent's whole buffer,
  which no arm reads for such an element. A `<break/>` after a marker hyphen
  (#874) also built the set of the buffer's `+` words afresh. 8,000 of them
  in one `<p>` took 6 to 27 s in Python and 0.7 to 3.3 s in Rust; now 0.03
  to 0.4 s and 2 to 142 ms. The marker check is still one scan of the buffer
  per break (`shortcut:` in `_prints_signed`, with its slowest shape).
  Nothing a document reads moves: with the Python reader diffed against
  `main` over every field of the article, the HTML, the canonical text and
  the number of warnings and errors logged, 0 of 8,118 served and 0 of 97,909
  archive articles move, so `RENDERER_VERSION` and `jats-4` stand. The same
  inside one `<aff>` is #883 (above).
- **A record a peer has just replaced is read, not called unreadable** (#898,
  both languages; from the pre-release review, and in 0.14.0 too).
  `library`'s `read_bytes` refused an open file that was not the one its
  `lstat` had seen (device and inode). Every record update is an atomic
  replace, which gives the name a new inode, so a reader between the two
  calls reported a valid record as `unreadable_record` (4 of 16,274 scans
  beside a busy writer). `find` then missed the paper under that record's
  identifiers, and another installation's save could make a second folder
  for it. The comparison is gone: since #778 the open refuses a link and the
  check on the open file refuses a FIFO, a device and a folder, so it refused
  only another regular file at the same name. The same run now shows no
  unreadable record in 31,520 scans and one folder.

- **The paragraphs and list items of one table cell are parted** (#877, both
  languages; `bmlib.fulltext.jats_parser`). A cell collected its text with
  nothing between one block and the next, so
  `<p>64 (8.5)</p><p>67 (9.6)</p>` read `64 (8.5)67 (9.6)` and a list read
  `onetwo`. The start and end of an element that stands on a line of its own
  in a cell now part the text beside them: `<p>`, `<list-item>`, `<label>`,
  `<title>`, `<subtitle>`, `<alt-title>`, `<term>`, `<term-head>`,
  `<def-head>`, `<speaker>`, `<verse-line>`, `<attrib>`, `<preformat>` and
  `<hr>`.
  - **A word broken over two paragraphs goes on**, by the rule of a
    `<break/>` (#874): `leuke-` / `mia` reads `leuke-mia` and `0-` /
    `100,000` reads `0-100,000`, as before. Every other line is parted
    whatever ends it, since a list's `-` is a bullet. **Not caught**: a
    paragraph that ends in a slash or a hyphen and breaks no word can still
    be joined (a URL ending in `/` followed by another URL, in 2 archive
    articles), and a word broken over two paragraphs with white space between
    them in the file is still parted.
  - **What moves**, diffed against `main` over every field of the article,
    the HTML and the canonical text:

    | Corpus | Articles | Move | Body cells moved |
    |---|---|---|---|
    | Served Europe PMC bundle `PMC10030002_PMC10040000.xml.gz` | 8,118 | 475 | 6,984 |
    | PMC `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` | 97,909 | 5,889 | 94,546 |
    | Served back-files (the 147 bundles below `PMC2000000`) | 55,543 | 91 | 532 |

    Every moved value is the old one with spaces inserted, all of them in
    tables (11 header cells, in 5 archive articles and one back-file; the
    rest body cells).
  - **Stored values**: `RENDERER_VERSION` is 10, so every cached full text
    re-renders once, on its next read. `JATS_CANONICAL_VERSION` is 4, so
    stored `jats-1` to `jats-3` canonical texts, and the chunks, embeddings
    and citations pointing into them, re-derive.
- **A caller driving the evidence steps itself can ask whether the design is
  covered** (#896, both languages; from the pre-release review).
  `assess_unattended` returns `NotCovered` for a cluster or crossover trial,
  but the rule was private, and `assess_outcome`'s docstring and the manual
  told a step caller to pass `start_level(design.design)`, which reads the
  study design alone and starts such a trial at `HIGH`. The trial was then
  weighed, and `evidence_weight_from_dict` refused the stored result. The rule
  is now `covered_start(design)` in `bmlib.quality.evidence_weight` and
  `bmlib.quality`; the docstring and the manual name it as the `start` to
  pass, and `None` means no outcome is asked for and no RoB 2 step is run.

- **A registry ID the model names in two spellings is one entry** (#872,
  both languages; `read_transparency_reply`). An accepted ID equal to an
  earlier one by `registry_ids`' rules (case, white space, a PROSPERO
  word, EudraCT and its connectors, ANZCTR's `p`) is folded into it: the
  first spelling is kept, with the quotes of both (each span once).
  `NCT01234567` named twice, or `ACTRN12620000034932p` and
  `ACTRN12620000034932`, were two entries. Shared fixture cases
  `folded_ids`, `folded_results`, `folded_prefix_words` and
  `refused_not_folded`.
- **A `<break/>` is white space between the words beside it** (#868, #874,
  both languages; `bmlib.fulltext.jats_parser`). The reader had no arm for
  the element, so a line break joined the words on either side:
  `Recruiting<break/>NCT04248998` in a table cell read
  `RecruitingNCT04248998`, `Men<break/>(n=375)` read `Men(n=375)`. It is now
  one space, and it reaches whatever those words reach: a table cell, a
  title, a heading, formatted prose, an affiliation, a caption, a cited
  field.
  - **A word broken at the break goes on** (#874). Directly after a word's
    hyphen (`-`, U+2010, U+2011) or slash the break adds nothing, so
    `anti-<break/>inflammatory` still reads `anti-inflammatory` and
    `and/<break/>or` reads `and/or`. A hyphen or slash that ends no word (a
    dash, a bullet, an empty value) keeps the space.
  - **The minus sign on a marker keeps its space.** In a table cell,
    `47 ER+; 25 ER-<break/>42 PR+` reads `ER- 42` and
    `D+/R-<break/>(n = 151)` reads `D+/R- (n = 151)`: a hyphen-minus after a
    word that holds an ASCII letter is a minus sign when no word goes on
    after it, or when the word is printed with a `+` somewhere in its table.
    In the archive package below, 41 spaces are kept this way in 20
    articles; 35 are a minus sign on a marker. **Not caught**: a marker
    whose own `+` is nowhere in its table, followed by a letter or digit
    (`HIV-<break/>n = 14` in a table with no `HIV+` reads `HIV-n = 14`, as
    it did before; three such breaks were found in the archive package).
  - **What moves**, diffed against `main` over every field of the article,
    the HTML and the canonical text:

    | Corpus | Articles | Hold a `<break>` | Move |
    |---|---|---|---|
    | Served Europe PMC bundle `PMC10030002_PMC10040000.xml.gz` | 8,118 | 1,524 | 1,054 |
    | PMC `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` | 97,909 | 30,487 | 18,909 |
    | Served back-files (the 147 bundles below `PMC2000000`) | 55,543 | 2,934 | 2,202 |

    Nearly all of it is table cells (in the archive package 188,620 body
    cells and 48,558 header cells; affiliations in 22 articles, body prose
    in 15, a section title in 3, the captions of four figures in one
    article). Every moved value is the old one with spaces inserted, none
    beside white space or at the value's edge, and no article without a
    `<break>` moves.
  - **Stored values**: `RENDERER_VERSION` is 9, so every cached full text
    re-renders once, on its next read. `JATS_CANONICAL_VERSION` is 3, so
    stored `jats-1` and `jats-2` canonical texts, and the chunks, embeddings
    and citations pointing into them, re-derive.
  - Found here and older than this change: #873 (a table row wider than its
    table's first rows was cut from `html_content`, which is why the HTML moves
    in 3 fewer archive articles than the canonical text), #877 and #879, the
    entries above. Left open: text the reader never read stays unread
    (`<corresp>`, `<sig>`, a short `<alt-title>`, a cell outside a
    `<table-wrap>`, #245).

- **Three printed forms of a registry ID are read** (#867, #869, both
  languages; `bmlib.quality.registry_ids`). Measured over the canonical text
  of the 97,909 articles of PMC's
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`, where `find_registry_ids`
  goes from 23,865 distinct IDs to 24,411 and no other reading moves.
  - **An OSF ID in capitals** (`10.17605/OSF.IO/ABC12`), which is how OSF's
    registration DOIs are printed: 578 IDs in 510 articles, 558 of them under
    `10.17605/`, 11 under a preprint server's DOI prefix and 9 under none
    (32 are an ID the same article also prints in lower case, now found at
    its first span). The pattern spells out both cases, since a
    case-insensitive flag reads `ı` (U+0131) as `i` in Python and not in
    Rust.
  - **An EU CT number under the EudraCT word** (`EudraCT 2023-507370-41-00`)
    is read whole. It was read as the EudraCT number `2023-507370-41`, so the
    number a model named in full was listed as found in the text and
    unnamed. Three articles print it. `EudraCT 2004-000123-12-001` still
    reads as `EudraCT 2004-000123-12`.
  - **ANZCTR's `p`** (`ACTRN12620000034932p`, a prospective registration; 23
    of the 254 ACTRN IDs printed there carry it): `is_registry_id` accepts
    the ID with its `p`, where it sent a model's copy to `refused_ids`, and
    the `p` no longer makes it a different ID from the text's, which is still
    found without the letter. `WHOLE_ONLY_PATTERNS` gains the form.
  - **U+001C to U+001F between a registry word and its number**, or inside a
    named ID, read as white space in Rust as they do in Python (Rust found no
    `EudraCT` ID across one). Found while pinning the above; no JATS text can
    hold these characters.
  - Left open: #871 (an EU CT number with and without its last two digits,
    which count resubmissions of one trial, is two IDs, so a model naming
    `2023-507370-41` for the text's `EudraCT 2023-507370-41-00` has the
    text's ID listed as unnamed) and #872 (the reply reader keeps an ID the
    model names in two spellings twice).
- **A registry ID is not cut out of a longer number or path** (#860, both
  languages). `find_registry_ids` and `registry_ids_found` took the first
  eight digits of `NCT123456789` as an ID, an EU CT number out of a longer
  run of digits, and `osf.io/prepr` out of `osf.io/preprints`. A match is
  now refused when the same kind of ASCII character runs on past it: a digit
  directly before its first digit or after its last, or a letter directly
  after its last letter. The checks are ASCII, so an ID set against CJK text
  or a superscript note marker (`NCT12345678¹`) is still found.
  - **Not a word boundary**, which the issue asked for and which was
    measured. A letter set against an ID is, in real papers, a lost space, a
    neighbouring ID or a suffix (`RecruitingNCT04248998`,
    `NCT03785964NCT04871282`, `ACTRN12620000034932p`). Over the canonical
    text of the 97,909 articles of PMC's
    `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`, `main` finds 32,115
    matches in 8,986 articles. A word boundary on both sides loses 964 of
    them in 331 articles and gains none, and 632 of those are IDs this rule
    keeps (544 `NCT`, 49 OSF, 24 `ACTRN`, 15 others). This rule refuses 144:
    39 OSF site paths, 2 runs of dates and 103 with a digit directly after.
    On the 8,118 articles of the served Europe PMC bundle
    `PMC10030002_PMC10040000` the two lose 40 and 6 of 2,303.
  - **PROSPERO's number is 11 or 12 digits** (`CRD420251058284`, as issued
    since 2025), in running text and in `is_registry_id`. The 11-digit
    pattern read a false ID out of each: 188 in that package are now read
    in full.
  - **A `ChiCTR` ID ends at an ASCII letter or digit**: it keeps no trailing
    hyphen and no CJK word set against it, a bare `ChiCTR-` is no ID
    (`is_registry_id` refuses both too), and Python and Rust no longer
    differ on `ChiCTR2100000001¹`.
  - **The cost**: an ID with a plain digit set directly against it is not
    found, since nothing tells it from a longer number. That is 54 of the
    package's 32,115 matches, most of them a reference number printed as a
    superscript (`NCT01626495` and note 57 read `NCT0162649557`).
  - #868 (a `<break/>` welds the words on either side, which is where most
    of those welded IDs come from), #867 and #869 are in the entries above.
- **A record's title, first author and origin carry no control or bidi
  characters** (#755 item 4, both languages). They are shown to people, the
  manual clear among other places, and another app may have written them: a
  right-to-left override in a title could make a "remove this folder?"
  prompt read as another paper. Each such character (Unicode Cc, U+200E,
  U+200F, U+202A-202E and U+2066-2069: the ones a folder name turns into a
  space) is now a space when a record is written and when it is read, so no
  save is refused and no record already written becomes unreadable. Nothing
  else is normalised: runs are not collapsed and edges are not trimmed. A
  record holding such a character is rewritten clean the next time its
  installation saves, records or releases a file of that paper. The
  installation's `label` is still refused. U+061C, U+2028 and U+2029 are not
  in the set (#865).
- **Removing a folder that sits at a source file's name is an `Io` error,
  not `ReadOnly`** (#857, both languages and the FFI). `remove_file` on a
  `FileRef` whose file had been replaced by a folder unlinked it, which macOS
  refuses with `EPERM`, so the library was reported read-only; Linux said
  `Io`. It now checks first and refuses with `Io` "not a regular file", as
  `read` does, on every system. Nothing was ever deleted. The shared
  `special_entries` cases now also pin that a folder at a source file's name
  fails `save` and `record_use`, that a folder at the installation's own
  record name fails `save` and `release` and is kept, that a link to a folder
  at a source file's name is removed and not followed, and the order of
  several problem kinds in one folder; `library_retraction_watch.json` pins
  that a folder in the store's `records/` withholds `remove_unused`, now
  through the FFI too.

- **A folder inside a paper folder is reported** (#855, both languages and
  the FFI). A real folder in a paper folder (`supplementary/`, say) or in its
  `records/` was dropped by a scan with no problem: in neither
  `files_on_disk` nor `problems`, although `remove_folder` deletes it with
  the paper. Each is now a `stray_folder` problem (`folder`, `name`, as
  `records/<name>` when in `records/`). Its contents are still not read, and
  a name starting with `.` is still ignored, as a file's is. The shared
  `special_entries` cases plant one of each, and a `save_scenarios` case pins
  that such a folder does not refuse a save beside it. Where the file system
  folds case (macOS, Windows), a `Records/` folder is `records/` itself, whose
  records the scan reads, and not a stray folder.

- **A scan no longer lists a file `read` refuses** (#778 items 2-4, both
  languages and the FFI). A source file that is a symbolic link, a FIFO or a
  device, and a link to a folder inside a paper folder, were listed in
  `files_on_disk` like any other file (found by `find_digest`, and an
  `unrecorded_file` when no record listed them), while `read`, `record_use`
  and `save` refuse them (`not a regular file`). Each is now a `special_file`
  problem (`folder`, `name`), in place of any `unrecorded_file`, and left out
  of `files_on_disk`; a record that is one stays an `unreadable_record`.
  `read_bytes` opens with `O_NOFOLLOW | O_NONBLOCK`, so a link swapped in after
  its `lstat` is refused rather than followed and a FIFO swapped in is refused
  rather than waited on (Unix; Windows keeps its `shortcut:`). The shared
  `special_entries` cases match a reason exactly, refuse an expectation no
  runner reads, and check `files_on_disk` for the `special_file` cases.

- **A library save beside a JATS in an encoding bmlib does not read fails
  closed** (#849, both languages). Since #762 such a JATS (one declaring
  `windows-1252`, `latin1`, `utf8`, …) does not parse, so the #766 check
  warned and passed over it, and a foreign one let the paper's files be
  filed beside it, the folder #766 refuses. `Library.save` and `record_use`
  now raise `Io` when the JATS being saved, or one a record in the folder
  lists, declares a name outside expat's six (the path names the file, or
  `papers` for the JATS being saved); nothing is written. Any other JATS
  that does not parse is still warned of. The full-text service records the
  failed keep as `library_failure` and caches the JATS instead. The new
  `refused_encoding` expectation in `jats_encodings.json` holds both
  languages' helpers together; two `library_cases.json` scenarios pin the
  refusals through Python, Rust and the FFI. `RENDERER_VERSION` and
  `JATS_CANONICAL_VERSION` are re-pinned unbumped (a refactor of the same
  refusal).

- **A bioRxiv/medRxiv `total` is read as the Rust port reads it** (#843).
  Python read the first message's `total` with `int()`, so it truncated
  `207.9` to 207 and read `207.0`, `"1_000"`, `"٣"` and totals past `i64`,
  each a promise the source never made; Rust refused them all. Python now
  takes an integer (not a `bool`) or a string of ASCII digits with an
  optional sign, trimmed of Unicode `White_Space` as Rust's `trim` is, within
  `i64`, and refuses anything else with the named "non-numeric total" error
  (a digit string past `int()`'s 4,300-digit limit raised an unnamed one, and
  a zero-padded one that Rust reads failed the day). A negative zero is 0 in
  both: serde_json reads the literal `-0` as the float `-0.0`, which Rust
  refused, and Python as the integer 0. Eleven oracle cases
  (`biorxiv_cases.json`) hold both languages to it; separator-edged totals
  (`"\x1c1"`, `"1\x1f"`) and the edges just past `i64` are pinned in Python
  only, since Rust's `repr_str` does not escape a separator and serde_json
  holds an integer past `i64` as a float.
  `scripts/sample_biorxiv_details_days.py` reads totals through the same
  function.

- **The day samplers lose no count or snapshot they could keep** (#844).
  `scripts/sample_europepmc_days.py` now does what PR #842 gave the
  `/details` sampler: a dropped connection or any 5xx answer is asked again
  (before, only 429 and 503), a count not taken is listed under `unmeasured`
  as `<search> <day>` with its reason (before, a bare query list), and the
  next run counts that day again. Both samplers name a refused snapshot's file
  for its `taken_at` (`*.<YYYYMMDDTHHMMSSZ>.unreportable.json`), so a second
  refusal no longer overwrites the only copy of the first. The `/details`
  summary flags a day that declared postings and later none (`FELL TO 0`),
  since an outage answers `"no posts found"` too. The retrying GET,
  `days_to_count`, `load_corpus`, `write_json` and the refusal's write moved
  to `scripts/_sampling.py`, with their tests. The committed Europe PMC
  corpus's three empty `unmeasured` lists became empty objects; a corpus
  whose list names a lost count is refused, since its entries end in no day.
  A Europe PMC reason for a failed status is `HTTP <code>` alone: httpx's
  message quotes the URL, and with `--email` the address, into a committed
  file.

### Added

- **`scripts/sample_biorxiv_details_days.py`**, a tenth live runner, is to
  become the evidence for `DETAILS_SETTLE_DAYS` (#759), which is still a
  bound (7) and not a measurement. Each run appends one snapshot to
  `tests/data/biorxiv_details_day_counts.json`: the `total` each `/details`
  day declares on its first page, bioRxiv and medRxiv, for every day the
  corpus holds and the last 35. Of answers with no total, only
  `"no posts found"` with an empty collection is stored, as 0; a total not
  read is listed with its reason and counted again on the next run, and a
  dropped connection or a 5xx answer is asked again first. `--summary` reads
  each day's totals by its age from the day's end at midnight UTC; `sync()`
  counts a day over at age 0.5, so a day's change is counted only from there.
  It reads the total through the fetcher's own `_declared_total`, newly
  extracted from `fetch_biorxiv`; the one change in behaviour is that an
  infinite total (`1e999`) now fails the day with the named "non-numeric
  total" error, not a bare `OverflowError`. A run takes about fifteen minutes
  (each request about 12 s). Run it on several days at several times of day
  before changing the constant. Its second run (from 2026-12-08 00:22 UTC,
  76 of 76 totals) found none of the 33 days per server counted twice from
  age 0.5 changed, so nothing moved after age 1.3; bioRxiv 2026-12-06 grew
  60 → 61 between ages 0.3 and 1.0, which the counts cannot place either
  side of 0.5.
- **`scripts/sample_europepmc_days.py`**, a ninth live runner, is the
  evidence for `EUROPEPMC_SETTLE_DAYS` and the day clause (#792). Each run
  appends one snapshot of day counts to `tests/data/europepmc_day_counts.json`
  (the first-index day, the full-text day, open-access records by index day,
  and the fetcher's own search for `OPEN_ACCESS:Y`), and `--summary` reads
  each day's counts by its age. Each search is judged alone: a run in which
  one search lost more than the unmeasured share of its counts, or counted
  the same on every day (a misspelt field or a dropped date clause, both
  answered with HTTP 200), goes to `*.unreportable.json` and exits 1. Run it
  on several days before changing either.
  Its run one day on (2026-12-07, #833) found no first-index or full-text
  day older than one day grown, but 2026-11-27 took one more open-access
  record at age 10, under the fetcher's own search, which a count cannot
  place; the run starts a `PUB_TYPE:"randomized controlled trial"` series
  to measure records that start matching for a reason other than full text.
- **The appraisal file** (`bmlib.quality.appraisal_file`; StudyAnalyzer's
  Evidence tab, design `2026-12-04-evidence-reviewers-export-design.md`;
  both languages, held together by `tests/fixtures/appraisal_file.json`,
  5 cases, 159 refusals and 36 raw refusals): format `bmlib.rob_appraisals`,
  version 1, one reviewer's RoB 2 appraisals and the machine runs paired
  with them. `read_appraisal_file(data)` returns an `AppraisalFileRead`
  (raising `AppraisalFileError` with the exact message the fixture holds);
  `write_appraisal_file(file)` builds the wire form, checks it with the
  reader's rules and returns the bytes. A quote's `role` is text, not a
  closed list, so a later prompt's new role never locks an older reader
  out; an unknown field is named as a JSON string, whole. `FORMAT` and
  `FORMAT_VERSION` come from the submodule only. Manual:
  `docs/manual/appraisal_file.md`.
  **An object that gives a member name twice is refused** (#828):
  `<the object's path>: has a repeated field "<name>"`. The first draft
  kept the last copy without a word, so a reader that keeps the first
  would have shown another file; and Python checked only the copy it kept,
  so a first copy that was not JSON to serde_json (a lone surrogate,
  nesting of 128) was read by Python and refused by Rust. Both readers now
  hold every copy to the JSON rules, say `is not JSON` first, and then name
  the repeated member whose second copy comes first in the text.
  **Records are held to each other** (#829): a mark's or quote's `text`
  must be `end - start` code points long (it is the paper's text at the
  span); where a run and the appraisal it names are both in the file, the
  appraisal must list the run in `paired_runs`, an appraisal that lists a
  run must be the one the run names, the two must be on one text
  (`paper.text.sha256`), and the run's step outcomes must index the
  appraisal's confirmed `outcomes`. A run's `kind` is still not checked
  against its `status` (StudyAnalyzer writes an incomplete, assessed run;
  `docs/DECISIONS.md`). **An outcome's `from_proposed` is held to the
  proposals** (#838): no two outcomes of an appraisal share one, and where
  the appraisal's first paired run is in the file with its outcomes step
  done, it must index that step's `outcomes`, as StudyAnalyzer's `confirm`
  requires. **A result and a status are held to the models** (#894, from
  the pre-release review): the fixture wrote `ci_level` as `95.0`, which
  `ReportedResult` refuses, and the manual named no unit, so a reader could
  not tell 0.95 from 95. The level is a fraction above 0 and below 1,
  `n_analysed` fits 32 bits, and an outcome's result is wholly `null` or one
  `ReportedResult.validate()` accepts (its measure, scale and estimate; both
  bounds or neither; a ratio above 0; the estimate within its bounds). A
  proposed outcome has a `result_error` only without a result, a failure's
  and a second look's `status` is an HTTP status (100 to 599), and a second
  look is `retryable` or has a `status` only with an `error`. Each has its
  message in the manual and its rows in the fixture; the one writer in use
  (StudyAnalyzer) builds these fields from the models and writes none of the
  shapes now refused. **A refusal says where** (#830): `AppraisalFileError.detail`,
  kept out of the message, is `byte <n>` for a file that is not UTF-8 and
  `line <l>, column <c>` for one that is not JSON (where the parser gives
  one). The writer names a `num` that is not finite (`<path>: is not a
  number`, not `file: is not JSON`). `AppraisalFile` no longer has `format`
  and `format_version`: the writer writes the constants. The manual says
  which numbers lose precision (as serde_json reads them).
- **`allowed_answers(question)`** in `bmlib.quality.rob2_algorithm` (and
  `bmlib.quality`; both languages, held together by the `allowed_answers`
  section of `tests/fixtures/rob2_algorithm.json`): the answers RoB 2 allows
  for a question, in `Answer`'s order, which is all five except that 3.2 has
  no NI. A reader's appraisal form offers exactly these instead of copying
  the rule; `domain_judgement` refuses through it (`NotAllowed`), so the rule
  lives once. An id that is not one of the 22 raises `Rob2Error` of kind
  `UnknownQuestion`.
- **RoB 2 a step at a time** (StudyAnalyzer's Evidence weight tab, design
  `2026-11-24-evidence-weight-tab-design.md` §4; both languages, held
  together by `tests/fixtures/rob2_steps.json`). `plan_rob2(outcome_count)`
  lists the steps `Rob2Agent.assess` takes (D1, then per outcome D2 to D5 and
  its escalation; none for no outcomes) as `Rob2Step`s;
  `Rob2Agent.assess_domain(...)` judges one domain per call, with a
  `Rob2Digests` the caller keeps so a paper condenses once (a failed
  condensation is not kept, so a retry condenses again; another text or
  budget starts the digests again; a wrong outcome is
  `Rob2RunErrorKind.WRONG_OUTCOME`); `escalate_outcome(...)` returns `None`,
  an `Escalation` or an `EscalationFailed`; `combine_outcome(...)` builds the
  `OutcomeRob2`. Both refuse a study that is not D1 and domains not in D2 to
  D5 order before any request, and `combine_outcome` an escalation whose
  need the domains contradict. `Rob2Step.from_dict` reads a stored step,
  and a step no plan holds is refused. `assess` is now a loop over these steps; its results, and the
  fixtures `rob2_run.json`, `rob2_replies.json` and `evidence_weight.json`,
  are unchanged. `design_prompt_chars()`, `outcome_prompt_chars()` and
  `domain_prompt_chars(domain, outcome)` measure the longest prompt each
  step sends without the title and paper, as `part_prompt_chars` does, so a
  caller can size the paper to the window (D5's omits a second look's
  label and named passages).
- **The step after `combine_outcome`, and a second look's retry info**
  (#816, both languages). `assess_outcome(start, study, outcome, rob2,
  settings)` (`bmlib.quality.evidence_weight`) takes one combined outcome
  through the ladder as `assess_unattended` does (which now calls it), so a
  caller of the steps does not copy the ladder-error rules; the step-by-step
  contract tests also check `assessed` and `paper_weight`. A failed D5 second
  look keeps `second_look_retryable` and `second_look_status` (wire
  `second_look_status_code`) beside `second_look_error` on its
  `OtherMeasurement` (`rob2_d5_facts.json` regenerated); facts stored without
  them read as not retryable and with no status, and either one set without
  an error is refused. `HTTP_STATUS_MIN` and `HTTP_STATUS_MAX` are now
  defined in `bmlib.quality._full_text_agent` and still importable from
  `rob2_agent`.
- **An `omlx` provider**: a local [oMLX](https://github.com/jundot/omlx)
  server (MLX on Apple silicon) through its OpenAI-compatible API at
  `http://127.0.0.1:8000`, keyless and free, in both languages
  (`provider_specs()` in Rust, `OmlxProvider` in Python). Models are listed
  from `/v1/models`, and the context window is that list's `max_model_len`
  (no output limit is stated). Shared cases in
  `tests/fixtures/context_window.json`.
- **A PRISMA 2020 reporting agent** (StudyAnalyzer's PRISMA tab, design
  `2026-11-18-prisma2020-tab-design.md`; both languages, held together by
  `tests/fixtures/prisma2020_checklist.json`, `prisma2020_parts.json` and a
  21-case whole-agent oracle, `rust/oracle/dump_prisma2020_agent.py`).
  - `quality.prisma2020_checklist`: the 42 items and sub-items as data, the
    checklist's wording verbatim (Page MJ et al., *BMJ* 2021;372:n71, CC BY
    4.0), each with a rubric per judgement, a condensation hint, whether it is
    one of the ten `KEY_ITEMS`, whether it may be `not_applicable`, and a
    reply-size estimate.
  - `quality.prisma2020_parts`: `plan_parts` packs items greedily, in order,
    into parts whose replies fit a budget; an item too large for a part alone
    is refused (`PartsError` `item_too_large`), never cut. `part_query` is a
    part's condensation query.
  - `quality.prisma2020_models`: `read_part_reply` judges each asked item
    under the strict-evidence rule. Every quote is located by
    `verify_quotes`, and a claim other than `not_reported` with no located
    quote, or a `not_applicable` the item does not allow, is shown as
    `not_reported` and flagged `unbacked`; a `not_reported` is never upgraded.
    An item the reply leaves out is listed in `missing`, and one it adds is
    listed in `unasked` (#807, reply order, its answer unread) with a
    WARNING, so an app can show it; an integer id reads as its digits (`7`
    as `"7"`), a negative zero as `"0"`, and one outside i64 / u64 is
    refused, as serde_json reads them. `read_suitability` reads the
    suitability reply, its `variant` kept as the model's string.
  - `quality.prisma2020_agent`: `Prisma2020Agent` with `PicoAgent`'s options
    (`num_ctx`, `stop`, `condense_progress`, and a `condenser`), whose caller
    drives the parts. `check_suitability(title, text)` (a systematic review or
    meta-analysis, a scoping, network, umbrella, rapid or living review
    included), `prepare_part(title, text, item_ids)` (the whole paper when it
    fits `max_context_chars`, else a digest made with the part's own
    `part_query`) and `assess_part(prepared, item_ids, min_similarity=)`, whose
    quotes are located in the paper, never the digest. `part_prompt_chars`
    measures the longest prompt a part sends, for a caller's budget, and
    `suitability_prompt_chars` the suitability check's, which may send the
    whole paper too; both count the `JSON_CORRECTION_NOTE` a retry after an
    unparseable reply adds.
    **Nothing is cut**: bmlibrarian's `full_text[:2000]` and `text[:3000]` are
    not ported, and text over the budget is condensed or refused. A
    condensation runs with `continue_on_error=False` and a digest whose run did
    not complete is refused (`CONDENSATION_FAILED`), so no call is judged from
    a partial digest. A `PrismaPrepared` digest records the items it was
    condensed for (`condensed_for`), and `assess_part` refuses it for others,
    so a key item re-checked alone gets a digest of its own; the whole paper
    serves any items. `PrismaError` has `PicoError`'s kinds; bad item ids, a
    digest for other items, a bad `min_similarity` and a paper prepared for
    another budget are a `ValueError` before any request. `PrismaCondenser`
    is the map-reduce over the PRISMA condensation prompts.

### Fixed

- **A Europe PMC record is fetched on the day its full text arrives** (#792).
  The `europepmc` source walked a search by first-index day alone, so a
  record that started matching after that day had settled was never fetched,
  with no line at any level. Measured on 2026-12-06, that was most of what
  the source was built for: a record gains `OPEN_ACCESS:Y` with its full
  text, and of the records of four index weeks that are open access now,
  32% to 95% got their text more than four days after the index day, and 6%
  to 19% more than ninety days after. The day is now
  `(<query>) AND (FIRST_IDATE:[<day> TO <day>] OR FT_CDATE:[<day> TO <day>])`:
  the records first indexed that day and those whose full text arrived that
  day (`fullTextReceivedDate`). A stored record is fetched again on its
  full-text day and merged, gaining its full-text source. A hit fails the
  day only when neither date is the day walked. For 2026-11-20 and
  `OPEN_ACCESS:Y AND TITLE:"sepsis"` the walk now returns 67 records where
  the old one returned 18.
  - **After upgrading, run one `sync()` over the whole range you keep.**
    0.14.0's days are no longer read (#793), so that walk fetches what
    0.14.0 missed. A day recorded by an unreleased build after #793 was
    walked by index day alone and is not fetched again; delete those
    `download_days` rows.
  - **Still not fetched**: a record that starts matching for another reason
    after both days have settled (a publication type or MeSH term added
    later, a correction). #858 (above) fetches it as the day ages.
  - `EUROPEPMC_SETTLE_DAYS` stays 3, fixed before measurement. A full-text
    day can still grow long after that (#858, under *Documentation* below).
  - `UPDATE_DATE` was measured and refused as the walk: 14,171 of 16,774
    records whose text arrived on one day carry an earlier one.
    `docs/DECISIONS.md` has that and the other options.
- **A changed Europe PMC query fetches its days again** (#793). `sync()`
  recorded `europepmc`'s days by source and day alone, so a broadened or
  corrected query never fetched the days the old one had completed, with no
  error or note, and two apps sharing a database with different queries
  blocked each other's days. A source now names the parameter its days are
  recorded under, `SourceDescriptor.ledger_param` (`europepmc`: `"query"`), and
  `sync()` records `download_days` and `download_day_parts` under
  `"<name>?<param>=sha256:<hex>"`, the SHA-256 of the value's exact UTF-8
  bytes. The query is not normalised: a missed equivalence costs one re-fetch,
  which merges, while a wrong one would lose records. A `source_configs`
  without the query (or with a non-string one, or whose entry is not a
  mapping) now skips the source with one `errors` line, where every day used
  to be recorded failed without a request. The refusal of a re-fetch that
  shrank (#346) names the row to delete for such a source, which is no longer
  under the source's name. **On upgrading**, days recorded under the plain
  name `europepmc` are no longer read, so the first run fetches its window
  again (the records merge); the old rows can be deleted. Child rows are still
  stamped with each record's own source. Both languages; Rust's `sync_source`
  takes the source's `SourceDescriptor` and names the ledger itself (#831).
- **A record linking two papers' rows no longer gives its grants,
  affiliations and full-text URLs to whichever is the DOI row** (#824, the
  maintainer's choice). When #803's rule merges a record into the DOI row,
  those now go to the one row holding no DOI or PMID that differs from the
  record's, and to neither row when both contradict it. Before, the record's
  grants and affiliations replaced the DOI row's own from the same source,
  and its full-text URLs were added there, although by #803's own reading
  the DOI row may be another paper; after #806, every re-fetch of a record
  kept apart by its DOI did that to the row it was kept apart from. Now each
  re-fetch returns them to the row its first fetch made. #803's WARNING ends
  with where they went. A grant or affiliation naming no source is still
  refused when neither row takes it. A row only the record ID finds (the
  record's own earlier keyless copy, #794) is no longer folded into the DOI
  row there: it is kept apart, with its own child rows, and the ID moves to
  the DOI row with #794's WARNING. **Data**: nothing stored moves; grants and
  affiliations already replaced stay so until the paper's own record is
  fetched again, and full-text URLs another paper's record added stay. Rust's
  `store_publication` does the same.

- **A record whose DOI (or PMID) finds a row holding a different PMID (or
  DOI) is no longer merged into it** (#806, the maintainer's choice of
  keeping it apart). This is #803's wrong DOI-PMID link with the second paper
  not yet stored: `store_publication` merged the record into the one row, and
  `COALESCE` dropped the record's other identifier with no log line, so the
  paper it named was never stored and its day completed. The record is now
  stored apart, without the identifier that row holds (its PMCID is left off
  with its PMID), and a WARNING names the row and the record's source. A
  re-fetch then finds both rows and #803's rule merges it into the DOI row;
  when that row is the one the first fetch found, it took the record's
  grants, affiliations and full-text URLs until #824 (fixed above).
  **Data**: nothing stored moves; records already merged that way stay
  merged. Rust's `store_publication` does the same.

- **A record kept apart no longer puts its title on another paper's row, and
  its caller can find the row it wrote** (#888, the pre-release review; both
  languages). The row #806 keeps apart took the record's own title, keyed by
  the other identifier, so when only that identifier was wrong the paper it
  names later merged into a row with another paper's title, for good
  (`get_publication_by_doi("10.1/b").title` gave `Paper A`). A record whose
  title is the found row's (case, accents, punctuation and white space aside)
  now merges into that row without the identifier the row contradicts, with a
  WARNING; a different or an empty title keeps it apart as before. The cost,
  accepted by the maintainer: a preprint DOI and a journal DOI on one PMID
  under one title keep only the first DOI. **Changed**: after any store,
  `pub` holds the identifiers it was stored under, so one left off its row
  (#803, #806) is `None` on `pub` too, the PMCID with the PMID. Before,
  `pub.doi` found the other paper's row. **Data**: rows already kept apart
  stay as they are.

- **A stored evidence weight's ladders are rebuilt as it is read** (#813,
  the maintainer's choice of re-deriving). `evidence_weight_from_dict()`
  (Rust `EvidenceWeight::from_json`) rebuilds each assessed outcome with
  `assess_outcome` from the design's start level, the run's D1, the outcome,
  its RoB 2 result and the stored settings, and refuses the result unless it
  matches: a ladder that contradicts its RoB 2 judgement, its result or its
  settings, a `ladder_error` where a ladder can be built, and a ladder where
  none can. The message names `ladder` when the ladder differs and
  `ladder_error` otherwise. The status is held to what `assess_unattended`
  writes too: a `not_covered` design the ladder covers, a
  `no_primary_outcome` or `assessed` design it does not, primary outcomes
  under `no_primary_outcome` and none under `assessed` are refused. So are a
  RoB 2 result named for another outcome, a `condensed` flag other than what
  the design, outcome and RoB 2 steps record, and a `paper_weight` that is
  not a number (Python read `true` as 1.0; Rust already refused it). Every
  result `assess_unattended` wrote rebuilds to itself, so **nothing stored
  goes stale**; only an edited one is refused. Thirteen new refusals in
  `tests/fixtures/evidence_weight.json`, its cases unchanged. Rewording a
  stored `ladder_error` text now needs a `LADDER_VERSION` bump. #818: Rust's
  invalid `LadderSettings` built in code (a struct literal or a field
  assignment) are now `EvidenceWeightError::InvalidSettings` before any
  request, not the `ladder_error` of every outcome that would otherwise have
  had a ladder (the crate's CHANGELOG); Python's `assess_unattended` raises
  `TypeError` before any request when `settings` is not a `LadderSettings`.
- **A record whose DOI and PMID name two stored papers no longer merges one
  into the other** (#803). When a record's DOI found one row and its PMID
  another, `store_publication` consolidated them even when either already
  held a different value of the other identifier, so one wrong DOI-PMID link
  (an OpenAlex or Europe PMC cross-reference error) deleted a paper's DOI,
  PMID and title for good, with no log line. Both rows are now kept, the
  record merges into the DOI's row without its PMID or PMCID, and a WARNING
  names both rows and the record's source. A DOI row with no PMID and a PMID
  row with no DOI are still consolidated. The record-ID move WARNING (#794)
  now names the identifiers its destination row holds, not the record's.
  **Data**: nothing stored moves; papers already merged away stay merged.
  Rust's `store_publication` does the same.
- **A record with neither DOI nor PMID is stored once, not again on every
  re-fetch** (#794). `store_publication` deduplicated by DOI and PMID alone,
  so a record with neither (an OpenAlex work, or a Europe PMC preprint,
  PMC-only, AGR, CBA or patent record) gained a row each time its day was
  fetched, and a europepmc day is fetched on every run until it settles. Each
  source's own ID now finds the row: `FetchedRecord.source_record_id`
  (OpenAlex's `"W123"`, Europe PMC's `"{source}:{id}"`), stored by `sync()` in
  the new `publication_record_ids` table through `store_publication(...,
  record_id=(source, id))`. A keyless row and the DOI or PMID row of the same
  work are consolidated once a record links them. PubMed and bioRxiv leave the
  ID `None`; their records always carry a key.
  - **A DOI or PMID outranks a record ID.** When the row an ID names holds a
    different DOI or PMID than the record (OpenAlex moving a work's ID to its
    journal version, say), the two rows are never merged: the record is stored
    by its DOI or PMID, the ID moves to that row, and a WARNING names both.
  - An ID another writer stored since the lookup fails the store rather than
    leaving an unkeyed duplicate. `sync()` refuses an empty
    `source_record_id` (the record fails, as in Rust) and logs a WARNING for
    each record it stores with no DOI, PMID or record ID.
  - **Data**: `ensure_schema()` adds the table to an existing database,
    empty. Rows already duplicated stay duplicated, and since no stored row
    carries its ID yet, each such record gains one more row on its first
    re-fetch after the upgrade; after that it is stored once. Nothing stored
    goes stale.
  - **API**: `store_publication`'s `record_id` is keyword-only and optional.
    `tests/fixtures/record_lookup.json` carries the new key.

### Changed — breaking

- `SourceDescriptor` gains `ledger_param` (#793) and `recheck_age_percent`
  (#858), declared last, so a positional construction is unaffected.
- `FetchedRecord` gains `source_record_id`, declared last, so `to_dict()`
  writes one more key and `from_dict()` refuses a dictionary without it (one an
  older `to_dict()` wrote) (#794).

### Documentation

- **A completed `europepmc` day is not yet whole, measured** (#833's sampler
  run 4, 2026-12-09; filed as #858). Counted from the day's end, no index day
  grew after it was four days old, but one full-text day did (2025-12-03, +7
  between ages 368 and 370), open-access index days grew while the same days
  unfiltered did not (records that became open access later), and a
  `PUB_TYPE:"randomized controlled trial"` search grew on 21 of 40 days at
  ages 4 to 97. No `settle_days` value covers that, so
  `EUROPEPMC_SETTLE_DAYS` stays 3; the constant's comment (both languages) and
  the manual's *Known limits* say so. A `europepmc` sync missed such records
  without `recheck_days` over the whole window until #858's fix (above). **Run 5
  (2026-12-15) found far more**, counting only days already settled when an
  earlier run counted them: the fetcher's own open-access search grew on 29 of
  34 days (+2,611 records). Of those, 1,321 are on the full-text day
  2025-12-03, whose full texts rose by 1,372 a year on; by index day the
  open-access search grew on 30 of 35 days (+1,415) and the unfiltered one on
  none.

- **The unattended evidence weight is in both quality manuals** (#811).
  `docs/manual/quality.md` gains *Unattended evidence weight*:
  `assess_unattended` and its three results, the design and outcome
  proposals, RoB 2's decision rules, the RoB 2 assessor (D5 from facts
  included), the evidence ladder and condensing long papers;
  `rust/bmlib/docs/manual/quality.md` gains the doc-tested *Evidence weight*.
  The Python page's import list is again the whole of `bmlib.quality.__all__`
  (128 names). Docs only; nothing in the API changed. The doc comments of
  Rust's `DesignAgent::new`, `OutcomeAgent::new` and `Rob2Agent::new` said
  "the Cochrane assessor's defaults", whose `max_tokens` is 4096; theirs is
  16384, and they now say so. A stored ladder was not rebuilt on read then;
  it is now (#813, under Fixed).
- **The PRISMA 2020 agent is in both quality manuals**:
  `docs/manual/quality.md` and the doc-tested
  `rust/bmlib/docs/manual/quality.md` now cover the checklist, the split,
  sizing a paper's budget, the agent's three calls, the strict-evidence rule
  and the failures. Neither page had any of it. Python's page claimed its
  import list was the whole of `bmlib.quality.__all__`, when 87 of its 128
  names appeared nowhere on the page. The other 66 are the evidence-weight
  pipeline, and the page now says it is undocumented (#811).
- **The `omlx` provider is in the manuals and the README**: its section and
  context-window row in `docs/manual/llm.md`, and the provider lists in
  `rust/bmlib/docs/manual/llm.md`, the README and `CLAUDE.md` (PR #810
  added none of them).

### Changed

- **A JATS document is read in the six encodings expat knows itself, as the
  Rust port reads it** (#762). `JATSParser` hands expat the bytes, and expat
  follows the XML declaration. For a name it does not know itself, expat
  falls back on a Python codec, so about fifty single-byte encodings were
  read (`latin1`, `windows-1252`, `koi8_r`, …). The Rust port read UTF-8
  alone, so a Latin-1 JATS that a Python app kept in a shared library was
  served by Python and refused by Rust. Both now read UTF-8, UTF-16,
  UTF-16LE, UTF-16BE, ISO-8859-1 and US-ASCII exactly as expat does
  (byte-order mark, declaration, and expat's own quirks: `ISO-8859-1` is
  believed even after a UTF-8 mark, and a document whose first or second
  byte is zero is UTF-16). `JATSParser` refuses any other declared name, a
  declaration however long, with a `SAXParseException` before expat reads
  it. A JATS in a refused encoding fails the library's #766 check closed
  (#849, under *Fixed*). Measured first: 0 of
  97,909 PMC baseline articles, 1,661 Europe PMC articles and 12 sampled
  served bundles declare anything but UTF-8 or nothing, so no known document
  moves. The shared `tests/fixtures/jats_encodings.json` (38 cases) holds
  both languages to it. `RENDERER_VERSION` and `JATS_CANONICAL_VERSION` are
  not bumped, because no document that still parses renders differently.

- `Rob2Agent.assess` now reads the stop before every domain, so a stop set
  mid-run ends the run as `STOPPED` even when its remaining steps would
  send no request (a cached failed digest); before, such a run returned
  complete although the stop was set. Nothing else about its results
  changes.

## [0.14.0] — 2026-11-17

**The shared paper library and the evidence weight.** `bmlib.library` (Rust
`bmlib::library`, bmlib-ffi's `PaperLibrary`) keeps the papers several apps
fetch in one folder the user chooses, as plain files: write-once sources
named for their digest, one record per installation, nothing deleted unless
the user asks, and every oddity a scan meets reported as a `Problem` (#754,
#763, #764, hardened by #761-#796). `FullTextService` reads and fills such a
library (`library=`, `installation=`) and finds more: JATS from PMC's AWS Open
Data bucket after NCBI's (#751), and, with `fetch_pdf_with_jats`, the PDF
beside a JATS, retried and sought again on a later hit (#739, #744, #746,
#748, #750). A caller's `pdf` source no longer ends the chain (#739).
`bmlib.quality` gains StudyAnalyzer's unattended evidence weight
(`assess_unattended`): the design and primary-outcome proposals, RoB 2 asked
one domain per call with D5 judged from facts, RoB 2's decision rules, and the
evidence ladder. Publications gain `biorxiv-details` / `medrxiv-details`
(every posting, now in a default `sync()`; #341) and the opt-in `europepmc`
(a caller's search, one first-index day at a time), and a count the delivery
contradicts fails its day (#795). `bmlib.fulltext.meca` signs and reads
requester-pays S3 for medRxiv's and bioRxiv's MECA buckets; reading a `.meca`
package is not part of it yet (#776). `canonical_from_html` caps a page's `<`
count instead of its length, so a page saved with its images inline converts
(#656).

**This is a minor bump because public APIs break**; every break is gathered
under *Changed — breaking* below. `bmlib.library` and the evidence-weight
modules are new in this release, so the breaks their entries record (a new
`Problem` kind, `ForeignJats`) concern only a caller of `main` between
releases. The Rust crate is released beside it as **0.5.0**, from the same
merge commit; its notes are in `rust/bmlib/CHANGELOG.md`.

**The data answer, which the number cannot give:**

- **Nothing a 0.13.0 caller stored goes stale.** Checked by diffing the
  constants and modules against `v0.13.0`: `RENDERER_VERSION` stays 7, so the
  full-text cache is kept (a `jats/<key>.pdf-retry` mark may now sit beside a
  JATS whose PDF is still owed). The JATS, PDF (7), Markdown (2), plain-text
  and HTML (1) canonical versions, the chunker, `EMBEDDING_RECIPE_VERSION`,
  `ensure_schema()`, the extractors' output and every stored retraction and
  transparency value are unchanged too.
- **A re-fetch labels bioRxiv and medRxiv full-text sources with their
  version.** `/details` gives an unversioned row of the same source and URL
  its version (`"1"`), and each posting stores its own URLs. Rows from `/pubs`
  keep `None`.
- **A default `sync()` stores more.** Every bioRxiv and medRxiv posting is
  fetched from the first run (several hundred records a day), and
  `download_days` gains the two `*-details` sources' rows.
- **New stored formats**, each read back checked: the library's marker and
  records (`LIBRARY_VERSION` 1, `RECORD_VERSION` 1), and the evidence weight's
  wire form (`LADDER_VERSION` `ladder/1`, `ROB2_ALGORITHM_VERSION`, and prompt
  versions design 1, outcome 1, RoB 2 5).

### Changed — breaking

Breaks recorded under *Added* and *Fixed* below, each with its argument there:

- **`ALL_SOURCES` lists `europepmc`**, which fails every day it runs without
  a `query`, so a caller passing `ALL_SOURCES` to `sync()` must configure it
  or drop it. `sync(sources=None)` leaves it out (`SourceDescriptor.opt_in`).
- **A count the delivery contradicts fails the day** (#795): records against
  a count of 0, and any negative count.
- **A caller's `pdf` source no longer ends the full-text chain** (#739): the
  JATS tiers run after it, and a JATS result carries the PDF's `pdf_url`,
  `file_path` and `pdf_download_failure`.
- **Tier 1c asks PMC's Open Data bucket** (#751), so a test that scripts the
  service's requests answers one more (the bucket's listing) wherever Europe
  PMC and NCBI give no body, and the exhaustion report counts one more source.
- **The Europe PMC search, NCBI's ID Converter and Unpaywall are read by
  `strict_json_loads`** (#753): a body `serde_json` refuses is a
  `JSONDecodeError` fault on `tier_faults`, and the tier falls through.
- **`"http-408"` may pass** (#746), so a 408 for the PDF beside JATS is retried
  and marks the JATS for a second look.
- **JSON nested past Python's stack is a `JSONDecodeError`** (#758), not a
  `RecursionError`, out of `strict_json_loads` and everything reading through
  it.
- **The zero-author log lines read "JATS parse of X: produced no authors…"**
  (#782), with a colon, so a test matching the old text needs it.

The entries below carry their own argument:

- **`sync(sources=None)` and `ALL_SOURCES` include `biorxiv-details` and
  `medrxiv-details`** (#341, see Added): a caller that syncs every source now
  fetches every bioRxiv and medRxiv posting, several hundred more records and
  about ten more pages a day. A caller listing its sources is unaffected.
- **`canonical_from_html` caps a page's `<` count, not its length** (#656;
  both languages). A page holding more than `HTML_MAX_TAGS` (666,666) `<` is
  refused unparsed; a page of any length under it is parsed. `HTML_MAX_CHARS`
  is gone; `HtmlPageTooLargeError` carries `tags` where it carried `length`
  (Rust `HtmlError::TooLarge { tags }`), and its message names the count.
  Until now every page longer than 2,000,000 code points was refused, and a
  page saved with its images and fonts inline is that long without being
  expensive: of 81 article pages saved with SingleFile from #726's DOI
  targets, 6 (7.4%, Wilson 95% 3.4-15.2%) were refused, up to 13.3 million
  code points, `data:` URIs a median 94% of each page. Each now converts, in at
  most 0.16 s and 88 MB (Python) and 41 ms (Rust, a release build); the text
  of every page that converted before is unchanged, so
  `HTML_CANONICAL_VERSION` stays 1. The cap is the old one divided by three,
  so the worst page measured at the old cap (`<i>` nested to its length, one
  `<` per three code points) is at the new one and is converted or refused in
  the time it was. The most `<` on any of the 295 real pages measured is
  6,447. A page's length is now bounded only by the parse child's
  `HTML_PARSE_MAX_BYTES` in Python (the longest page took 4.7 bytes per code
  point over the interpreter's own 29 MB, so about 220 million code points of
  such a page)
  and is linear in memory in Rust.
- **Rust's element budget is three per `<`, not one per code point** (#656):
  `max_elements(tags)` is `ELEMENTS_PER_TAG` (3) per `<` plus
  `HTML_ELEMENT_ALLOWANCE`, so padding a page with text or `data:` no longer
  raises its budget, which with the length uncapped would have let #723's
  page build gigabytes. Three is a bound above the most html5ever was measured
  to imply per `<` without rebuilding a formatting element (`<col><td>`, 2.5),
  and the tightest real page used a fifth of the budget; at the
  cap it is the budget the old rule allowed at 2,000,000 code points.
  `HtmlError::TooManyElements` gains `tags`. Stricter only for a page that
  rebuilds formatting elements: `rebuilding(40)` (122 `<`, 1,684 elements) is
  now refused by Rust, as `rebuilding(60)` was, and still converted by
  Python; no real page built more elements than its `<` count. **For
  StudyAnalyzer**: a struct literal `HtmlError::TooLarge { length: … }` (two
  tests) becomes `{ tags: … }`; `MAX_HTML_BYTES`' note on bmlib's 2 million
  code-point cap is out of date, and a saved page up to its own 22 MiB
  `MAX_HTML_BYTES` now converts unless it holds more than `HTML_MAX_TAGS` `<`.

### Added

- **A `europepmc` day-by-day sync source** (both languages; 31 shared oracle
  cases). `fetch_europepmc(client, day, *, on_record, on_progress=None, query,
  email=None)` walks a Europe PMC search one day at a time, `(<query>) AND
  FIRST_IDATE:[<day> TO <day>]`: the day Europe PMC first indexed a record
  (`firstIndexDate`), not its publication day. By first-publication day about a
  fifth of each day's records arrive more than 15 days later (2026-06-10: 1,530
  of 6,243, live probe 2026-11-16), with a tail past 180 days. Pages are
  `resultType=core`, 1,000 hits, `cursorMark` paging, one request a second.
  Each hit goes through `normalize_europepmc`, so a record Europe PMC holds the
  text of (`inEPMC` `"Y"`, with a PMC ID or `PPR` accession) carries its
  `fullTextXML` source, whatever `isOpenAccess` says. The first page's
  `hitCount` is the promise, and **any** walk that ends short of it fails the
  day: an empty page through `reconcile_delivery`'s stall rule, a cursor that
  stops (missing, empty or repeated `nextCursorMark`) with its own message.
  The shared 50% shortfall floor is not applied, because the count is the
  search's own. A `hitCount` that is not a count, a zero count with records, a
  `nextCursorMark` that is not a string, a hit that is not an object, a hit
  not first indexed on the day (Europe PMC drops the date clause of a query
  with an unbalanced bracket and answers HTTP 200), an error body, an HTTP or
  transport error, a blank query and a failing `on_record` each fail the day
  too. An empty day completes only after a second request finds the query
  matches something without the date clause; zero there is a broken query (a
  misspelt field matches nothing, also with HTTP 200). `query` is required,
  `email` optional; settle period 3 days (`EUROPEPMC_SETTLE_DAYS`), **fixed
  before measurement**, not measured (#792). `"europepmc"` joins
  `ALL_SOURCES` but is opt-in (below), so `sync()` with no sources named does
  not run it; named without a `query`, it fails its day. Known limits, each
  filed: a record that starts matching the query after its index day settled
  (one that becomes open access, say) is never fetched (#792); the day ledger
  is keyed by source and day, not query, so a changed query does not re-fetch
  settled days (#793); a record with neither DOI nor PMID is stored again on
  every re-fetch (#794). Europe PMC is run by EMBL-EBI in the UK.
- **`SourceDescriptor.opt_in`** (both languages; Python `bool = False`). A
  `sync()` with no sources named runs every registered source that is not
  opt-in. `europepmc` is the only opt-in built-in: run without a query it
  would fail every day, re-offered for ever by its settle period. Rust's sync
  takes its sources explicitly; a Rust caller choosing defaults should honour
  the field.
- **The full-text lookup's library rules, alone** (#784; both languages).
  `newest_source(scan, ids, kind)` is the file `LibraryStore.find_source_in`
  reads, not yet read, and `lists_use(scan, who, file)` the check
  `note_use_in` makes before it writes; both methods now call them, unchanged.
  `contradiction` is exported from `bmlib.fulltext` beside them. bmlib-ffi
  exposes all three with `library_ids` (`LibraryScan.newest_source`,
  `LibraryScan.lists_use`, `library_ids`, `paper_ids_contradiction`), so an
  app whose lookup chain is its own (MedicalFactChecker's Swift) reads the
  library by the service's rules instead of a copy of them.
- **bmlib-ffi runs the library fixture's `save_scenarios`, `component` and
  `special_entries`** (#765; tests only). `rust/bmlib-ffi/src/library_tests.rs`
  replays every scenario of `tests/fixtures/library_cases.json` (save,
  record_use, release, used_by, find_digest, read, remove_file and
  remove_folder, the #766 `ForeignJats` refusals among them) through
  `PaperLibrary` and `LibraryScan`, and checks the files on disk and every
  record's JSON, as bmlib's own suites do, so BioMedLit's tests can copy the
  runner. It also runs the 22 bad folder names of `component` and, on Unix,
  the 27 links, FIFOs and files of `special_entries` (#761). The two sections
  still not run through the FFI, `folder_names` and `records`, test functions
  it does not export.

- **`bmlib.fulltext.meca`: MECA bulk archives over requester-pays S3** (both
  languages; Rust feature `meca`, Python extra `meca`). medRxiv's and
  bioRxiv's MECA buckets can be read with the caller's own AWS key: `sigv4`
  signs S3 GETs (held to AWS's three published S3 examples), `s3.list_objects`
  reads one ListObjectsV2 page (a malformed object fails the page; nothing is
  skipped) and `s3.download_object` streams one object to a temporary file and
  publishes it only when its size and single-part ETag match the listing.
  Failures are an `S3Error` whose `kind` and plain-language `reason()` say
  what to do (an `AccessDenied` names the IAM permissions needed). No redirect
  is followed (it would carry the session token to another host). Rust's
  `HttpClient` gains `get_with_headers_stream` (the default refuses;
  `UreqClient` streams with a per-read limit and no redirects, so ureq is now
  `>=3.5`, and refuses a success whose body it leaves encoded). A size or
  ETag mismatch is not retryable: the same request would pay for the same
  bytes. Reading a `.meca` package is not part of this yet. Contracts:
  `tests/fixtures/s3_sigv4.json`, `tests/fixtures/s3_responses.json`.

- **The shared paper library: a file is found by its kind, and a save is
  durable when it returns** (#767, #768; both languages and bmlib-ffi;
  StudyAnalyzer's step 2 asked for both). `find_digest(scan, sha256, kind)`
  (Python `kind=None`, Rust `Option<SourceKind>`, the FFI's
  `find_digest(sha256, kind)`) finds the file stored as that kind. Without a
  kind it returned the first kind present, so a source kept as `text` resolved
  to the `markdown` file holding the same bytes. A record's entries are now
  keyed by digest *and* kind. Before, the second kind of the same bytes was
  written but never recorded, releasing either kind dropped both, and a record
  listing both was refused as unreadable. The library now syncs the directory
  after every name it makes (`F_FULLFSYNC` on macOS, `fsync` elsewhere, nothing
  yet on Windows). So when `save` returns, the file and its record survive a
  crash, and an app may drop its own copy. This costs about 26 ms per save of a
  new paper on a Mac. A folder, `records/` or record found already there is
  synced too, so a retry after a failed sync cannot return without it; a
  failed sync fails the save and says `syncing its folder`.
  `LibraryStore.note_use_in` matches the kind as well as the digest. New
  cases: `library_cases.json`'s *the same bytes as two kinds* (records), and
  *the same bytes kept as two kinds* (with a `find_digest` step), *the same
  bytes as another kind go to the folder holding them* and *two PDFs of one
  paper, one released* (`save_scenarios`). The reasoning is in
  `docs/DECISIONS.md`.

- **The shared paper library through bmlib-ffi** (Rust only; step 1c of the
  shared paper library). `PaperLibrary` and `LibraryScan` objects (not
  `Library`, which every UniFFI Kotlin binding imports from JNA), owned copies
  of the library's records, `LibraryProblem`, and `LibraryError`, whose exported
  `Display` is bmlib's wording. Also `paper_ids_canonical` and
  `installation_new`. Identifiers and installations coming in pass bmlib's
  validating constructors (`PaperIds::canonical`, `Installation::new`).
  `find_digest`, `used_by` and `release` refuse a malformed digest with
  `BadIdentifier`, where bmlib finds nothing, nobody or nothing to release.
  `used_by` is `None` for a folder the scan did not find, and otherwise a
  `FileUsers` whose `complete` is `false` when the folder holds a record the
  scan did not count.
  The crate's tests run `library_cases.json`'s identifier, installation, open,
  scan, find, find_digest, group and read cases and the sample library through
  the FFI. `FullTextService`'s library use is not exposed (the FFI's service
  is the #492 sketch).

- **`FullTextService` on a shared library** (both languages, held together by
  `tests/fixtures/fulltext_library_scenarios.json` and
  `fulltext_library_ids.json`; step 1b of the shared paper library, bmlib#755
  item 7). `FullTextService(library=, installation=)` /
  `FullTextService::with_library(library, who)` reads the library before its
  cache, keyed by the request's `pmid`, `doi` and `pmc_id` (not `identifier`; a
  value the library refuses is dropped with a warning). A JATS held there ends
  the lookup with no network: `source` is `"library"` and the library's PDF, if
  any, is the `file_path`. A library holding only a PDF still runs the JATS
  tiers, which a cached PDF did not. A held PDF is used beside the JATS
  (even with `fetch_pdf_with_jats` off) and in place of the PDF tiers and the
  caller's `pdf` entries. JATS and PDFs the chain downloads are kept in the
  library, not the cache, which keeps only the *PDF still owed* mark and the
  abstract sidecar. New on `FullTextResult`: `library_files` (the files used or
  saved) and `library_failure` (why the library could not be used: a library
  that cannot be read or written never stops a lookup; the app keeps the source
  as waiting for the library). A folder whose JATS is another paper's keeps
  nothing and is a `library_failure`. A library file is used only when a
  record listing it does not contradict the request's identifiers, so two
  papers sharing a stub PDF's folder are not given each other's files. A
  read-only library still serves the PDF it holds. With
  `fetch_pdf_with_jats`, a library JATS hit with no PDF seeks one once, in the
  lookup that first notes the JATS for this installation (needs a cache and an
  `identifier`). A lookup scans the library once, plus once per file saved.
  New: `bmlib.fulltext.library_store` (`library_ids`, `LibraryStore` with
  `scan`, `find_source_in` and `note_use_in`, `paper_info`). The service uses
  the library's JATS and PDF only. Manual: "FullTextService on a library" in
  `docs/manual/library.md` and `rust/bmlib/docs/manual/library.md`. 1c (the
  `bmlib-ffi` surface) follows.

- **`Library.save` keeps bytes once** (bmlib#755 item 7; both languages). When
  the digest is already in the library, `save` puts the use into the folder
  that holds those bytes, even if the identifiers find another folder, and
  writes nothing again. Until now such a save made a second folder for a paper
  split across two. Byte-identical files of two different papers now share one
  folder.
- **Every bioRxiv and medRxiv posting, through `/details`** (#341, both
  languages). Two new built-in sources, `biorxiv-details` and
  `medrxiv-details`, read `https://api.biorxiv.org/details/`: one record per
  posted version, filed under the day it was posted, with its `jatsxml` (an
  `xml` full-text source) and `version`. `biorxiv` and `medrxiv` still read
  `/pubs`, which lists only preprints already paired with a journal
  publication, under the publication's date: on 2024-01-15, `/details` declared
  28 medRxiv and 207 bioRxiv records against `/pubs`' 10 and 34, and recent
  weekdays post 55-99 medRxiv and 190-440 bioRxiv versions a day. They are
  separate sources, not a setting, because `download_days` is keyed by the
  source's name; the records keep `source` `"medrxiv"`/`"biorxiv"`, so the two
  populations meet on one row per DOI. **`sync(sources=None)` now includes
  them**, as `ALL_SOURCES` does, so a caller that syncs every source fetches
  every posting from now on (a caller listing its sources is unaffected).
  `fetch_biorxiv(endpoint="details")` (Rust `BiorxivFetcher::with_endpoint`,
  `Endpoint`) is the switch; `DETAILS_PAGE_SIZE` is **30**, not 100
  (measured: a walk at 100 would complete a 60-posting day holding 30), and
  `DETAILS_SETTLE_DAYS` is 7, a bound rather than a measurement.
- **A bioRxiv/medRxiv full-text source carries the record's `version`**
  (#341): `"2"` for a second posting, `None` for a `/pubs` record, which names
  none, where it was always `None`. OpenAlex fills the same field with a kind
  (`preprint`, `accepted`, `published`), so read it with the row's `source`. A
  v2 posting stored over its v1 row keeps both versions' sources, since each
  version's URLs differ; which is newest is the caller's to read from
  `version`. `add_fulltext_source` gives an existing row of the same source
  that names no version the version it is now sent, so a v1 PDF `/pubs` stored
  first takes `"1"` from `/details`; a labelled row keeps its label (both
  languages).
- **A bioRxiv/medRxiv page longer than the walk's step fails its day** (#341
  review, both endpoints, both languages). The cursor is a record offset, so
  the next page would overlap it, and the repeats counted as delivered would
  hide a stall from reconciliation. A `/details` record that names no version
  fails its day too, since it would take v1's URLs, and a `*-details` walk
  logs, reports progress and reconciles under its own source name.

- **`bmlib.library` / `bmlib::library`: a shared folder of research papers**
  (both languages, held together by `tests/fixtures/library_cases.json` and the
  sample library under `tests/fixtures/library/sample/`; the design is
  StudyAnalyzer's `2026-11-13-shared-paper-library-design.md`, step 1a). A
  folder the user chooses, in which several apps keep the papers they fetched,
  as plain files and no database: a marker `bmlib-library.json`, one folder per
  paper under `papers/`, write-once source files named
  `{kind}-{sha256[..12]}.{ext}`, and one `records/{app}-{id}.json` per
  installation, so two apps never write the same file. `open_library` /
  `Library::open`, `scan`, `find` (the whole group of folders linked by a shared
  identifier), `find_digest`, `group`, `read` (checked against the recorded
  digest), `save`, `record_use` (note a file another app saved), `release`,
  `remove_file`, `remove_folder`, `folder_name`, `canonical_ids` /
  `PaperIds::canonical`. Nothing is deleted automatically; only the two
  `remove_*` calls, made when the user asks, delete anything. A scan reports
  every oddity as a `Problem` and drops none, among them a record present only
  as an iCloud placeholder, two records of one folder disagreeing on an
  identifier (both values still find the folder) and an atomic write's leftover
  temporary (never deleted). `save`, `record_use` and `release` refuse an
  `Installation` or identifiers the validating constructors would refuse, and an
  own record evicted by iCloud (`NotDownloaded`), before writing anything; a
  caller's folder or file name that Windows would resolve elsewhere (`...`,
  `x.`, `C:`, `con`) is `BadName` on every platform. A new paper folder whose
  name another has (compared without regard to case) is numbered ` (2)` within
  150 bytes, and a folder whose records are all from a newer layout fails the
  save with `NewerRecord` rather than fork the paper. Windows device names are
  prefixed `_`. Record updates are serialised within a process; separate
  processes of one installation are out of scope. Needs no feature flag (it
  builds with `default-features = false`) and no extra. Manuals:
  `docs/manual/library.md`, `rust/bmlib/docs/manual/library.md`. 1b
  (`FullTextService` reading and filling a library) and 1c (the `bmlib-ffi`
  surface) follow.

- **PMC Open Data's JATS after NCBI's** (#751; both languages). When Europe
  PMC and NCBI give no body for a PMC ID, Tier 1c asks the bucket: the latest
  version's `PMC<n>.<v>.xml`, as its record names it, checked against the
  record's md5. `FullTextResult.source` gains `"pmc_open_data"`. It is the
  rendition NCBI's efetch serves, from a bucket served to scripts, so an
  article NCBI throttles or fails on is still read. No version, record or JATS
  is an absence; a failed listing or record, a JATS answered other than 200,
  one not matching its md5 or one that cannot be parsed is a fault on
  `tier_faults`. **Moves what a fixture
  scripts**: every case where neither Europe PMC nor NCBI gives a body answers
  one more request, the bucket's listing (11 Python tests, 9 Rust, 3
  `fulltext_source.json` cases), and the exhaustion report counts one more
  source.
- **`FullTextService.pmc_open_data_record()` and `PmcOpenDataRecord`** (#750;
  both languages, Rust `pmc_open_data_record`): the bucket's per-version
  `.json`, read in two requests, giving `is_retracted`, `is_pmc_openaccess`,
  `license_code`, `pmid`, `doi` and the JATS's and PDF's md5; `None` when the
  bucket holds no version or record. A record of another shape (a missing
  key, a field of another JSON type, a PMID that is not a positive integer
  within u64, another article or version, a file URL naming another key) is
  refused rather than guessed at, and so is a body that is not JSON as
  `serde_json` reads it (#572), or a listing that is not a `ListBucketResult`
  (which would otherwise read as naming no version). For an app that wants the
  retraction flag, which `fetch_fulltext()` does not put on its result: it
  reads the record only when it consults the bucket, so the field would be
  empty for most papers, retracted ones included (the maintainer's call,
  2026-11-13). The PDF beside JATS now reads the record in place of #748's
  second listing (the same two requests) and checks the download against its
  md5; a mismatch is a new `pdf_download_failure`, `"checksum-mismatch"`,
  which may pass (`pdf_failure_may_pass.json`). Live on 2026-11-13: PMC12609458's
  record, JATS (371,313 bytes) and PDF (2,225,123 bytes) were read and both
  files matched their md5s.

- **The PDF beside JATS from PMC's AWS Open Data bucket** (#748; both
  languages). With `fetch_pdf_with_jats` on, the PDF beside a JATS full text
  is sought, after the caller's `pdf` entries and before Europe PMC's
  `?pdf=render`, in `PMC_OPEN_DATA_BASE` (`pmc-oa-opendata`, a public bucket
  NLM provides for programmatic access): the latest version's
  `PMC<n>.<v>/PMC<n>.<v>.pdf`, found from the versions listing and the
  version's record (#750), so an article or PDF the bucket lacks is an
  absence; a listing or record that fails counts as a failed search
  (`"search-failed"`). On 2026-11-12 the publisher's,
  Europe PMC's and Unpaywall's links to PMC12609458 (CC BY) all answered a bot
  screen's 403 to bmlib, and the bucket served its PDF. A cached JATS hit whose
  mark names a PMC ID can now seek it again without a DOI or PMID. **Moves
  what a fixture scripts**: every PDF-beside-JATS case answers one more
  request, the bucket's listing.

- **The PDF beside JATS, retried and sought again** (#744; see Fixed):
  `FullTextService.pdf_retry_delay`, `PDF_BESIDE_JATS_ATTEMPTS`,
  `PDF_RETRY_DELAY`, `PDF_SEEK_AGAIN_LIMIT`, `PDF_SEARCH_FAILED`,
  `FullTextResult.pdf_failure_may_pass`, and `FullTextCache.save_pdf_retry`,
  `get_pdf_retry` and `delete_pdf_retry` (`PDF_RETRY_SUFFIX`); `delete`
  removes the mark too.
- **RoB 2's D5 from facts** (StudyAnalyzer evidence-weight design §4.6), Rust and
  Python alike; prompt version 5. D5 asks no signalling question: the model
  reports facts about the plan behind the outcome (a plan cited, dated before
  or after the data, the measure, time point and analysis set in advance, a
  switch of the outcome and its reason), the other measurements of the
  outcome the paper names, and the main analysis set against the one
  reported, each with quotes. A fact counts only when claimed, quoted, found
  in the paper and able to show it (`rob2_d5_checks`: a dated plan needs a
  date or a before-phrase, a switch the language of a change, a measure the
  outcome's name, a time point a time, and the planning check, a measure,
  time point or analysis stated as set in advance, not only described). A
  measurement with no result in the reply gets a second, narrow look; it is
  missing only when both looks find no passage with a number or a pointer to
  a figure, table or supplement, and a failed look leaves it undecided. Code
  answers 5.1-5.3 by the evidence ladder (`rob2_d5_facts.d5_answers`; RoB 2's
  "measured in only one way" N is not used) and RoB 2's algorithm judges;
  `DomainAssessment.facts` keeps the facts, and reading one back recomputes
  every verdict and refuses answers that do not follow. From the RoB 2 wording
  smoke test (StudyAnalyzer `docs/smokescreens/2026-11-10-rob2-wording.md`,
  arm F version 3 with its checks): on four models and 20 RCTs, all four give
  the same D5 judgement in 15 and 17 of 20 paper-runs, against 9 and 10 with
  the signalling questions, and small models stop answering N without a plan.
  The D5 question texts stay for a human reviewer. Contracts:
  `rob2_d5_checks.json`, `rob2_d5_facts.json` (`scripts/make_rob2_d5_fixtures.py`);
  `rob2_run.json`, `rob2_replies.json` and `evidence_weight.json` regenerated.

- **The unattended evidence-weight pipeline** (StudyAnalyzer evidence weight,
  piece 6). `assess_unattended` (`bmlib/quality/evidence_weight.py`,
  `rust/bmlib/src/quality/evidence_weight.rs`) chains the design proposal, the
  primary-outcome proposal, RoB 2 over all outcomes, the ladder per outcome and
  the paper's weight, accepting the machine's proposals as they come. Every
  step gets the same temperature, `max_tokens`, `max_retries` and condensation
  budget (Rust `AgentOptions`, whose `Default` is the agents' own; Python keyword
  arguments, `num_ctx` among them; Rust's `num_ctx` is the chat's). The full-text
  agents' (design, outcome, RoB 2) default `max_tokens` is 16384
  (`DEFAULT_MAX_TOKENS` in `_full_text_agent.py` and `full_text_agent.rs`), since
  a reasoning model's thinking counts against it: one RoB 2 domain on
  `deepseek-flash` took 8,651 output tokens and was cut at 8192. It is a ceiling,
  not a cost; a caller clips it to `model_limits` for a model that allows less.
  `PicoAgent` and the Cochrane assessor keep 4096. A design
  that is not a parallel-group RCT ends as `NotCovered` after one request; a
  trial with no primary outcome as `NoPrimaryOutcome`; otherwise `Assessed`
  holds one `AssessedOutcome` per outcome, whose `ladder` is `None` with a
  `ladder_error` when its risk of bias was not assessed, its result was refused
  or its result cannot be laddered, and the paper's weight is the largest ladder
  built. `condensed` is true if any step was. `Assessed` records the
  `ladder_version` and the `LadderSettings` it was built with, and
  `DesignProposal` / `OutcomeProposal` their `prompt_version`, so a stored
  result says which rules and wording made it; reading one back refuses another
  ladder version or settings that do not validate. `EvidenceWeightError` wraps the
  step's own `ProposalError` / `Rob2RunError`. A failed request carries
  `retryable` and `status`, derived as PICO's `PicoError` does: `ProposalError`
  (Rust `RequestFailed { message, retryable, status }`; Python only a
  `request_failed` one may carry them) and `DomainFailed` (Rust
  `DomainResult::Failed`), whose wire form gains `retryable` and `status_code`
  (`status` is already the assessed/failed tag), read back checked, so a 401
  is `retryable` false with `status` 401 and a transport failure `retryable`
  true with no `status`; a request that failed a condensation carries its
  refusal's own. The escalation question's failure carries the same pair
  (`OutcomeRob2.escalation_retryable` / `escalation_status`, wire
  `escalation_retryable` / `escalation_status_code`). Both wire fields are
  required on read. Retry only when `retryable`; 401 and 403 mean the key.
  The result has `to_dict` /
  `to_json` and a checked `evidence_weight_from_dict` / `EvidenceWeight::from_json`;
  Python gains `EvidenceLadder.from_wire` for it. Contract:
  `tests/fixtures/evidence_weight.json`, written by `scripts/make_evidence_weight.py`:
  the model's replies for each status (with a ladder, a refused result and a
  failed domain) and the result both pipelines make of them, plus wire-form
  refusals. `bmlib.quality` now exports the evidence-weight names Rust's
  `quality` module does.

- **The RoB 2 assessor** (StudyAnalyzer evidence weight, piece 4).
  `Rob2Agent` (`bmlib/quality/rob2_agent.py`, `rust/bmlib/src/quality/rob2_agent.rs`)
  asks RoB 2's signalling questions one domain per call: D1 once for the trial,
  D2-D5 once per primary outcome (`ProposedOutcome`'s name, timepoint and result
  in the prompt; the D5 prompt asks for the registered or pre-specified primary
  outcome to be compared with the reported one). `read_domain_reply` parses
  `Y/PY/PN/N/NI` (case and space tolerated; `NA`, `N/A` and `Not applicable`
  read as unanswered), decides which questions apply from the answers it can
  read before refusing anything, refuses an applicable question left unanswered,
  unreadable or answered outside what the question allows, lists answers to
  questions that do not apply (readable or not) in `ignored`, derives the
  judgement with `rob2_algorithm`, and verifies every quote against the original
  text (`quotes_not_found`, `contradicted`, `quotes_dropped` as in the other
  agents). When no domain is high and two or more have some concerns, one more
  call asks whether to escalate. A domain whose reply stays unreadable or whose
  request fails is `DomainResult::Failed` with its reason and the outcome's
  `overall` is `None` (not assessed); a failed escalation leaves `overall` `None`
  with `escalation_error`. Only a stop or refused input ends a run
  (`Rob2RunError`). A paper over the window is condensed per domain, for that
  domain's query, and flagged `condensed`. The 22 questions and the escalation
  prompt are bmlib's own (`rob2_questions`, `ROB2_PROMPT_VERSION` 4; RoB 2's
  guidance is CC BY-NC-ND 4.0 and its text is not copied): written afresh in
  bmlib's own words from the decision each question feeds; RoB 2's criteria
  necessarily show through, but its wording, examples and list order are not
  reused. Each is the
  question, when it applies (else `NA`; 3.3 is always answered, since its
  branch opens when the paper does not say how much is missing), where in the
  paper to look, and one line per answer saying what counts as Y, PY, PN, N
  and NI. Version 3 makes four answers rest on published evidence only (from a
  smoke test on 10 RCTs): 5.2 and 5.3 answer N/PN only against a plan fixed
  before the data by group were seen that leaves nothing open the result could
  have been chosen on, or when only one measurement or analysis was possible,
  and NI otherwise (a paper showing one analysis is not N); 1.3
  answers PN when only the text says the groups were alike at baseline, NI only
  when the paper says nothing about them; 3.3 answers Y/PY when dropping out
  could plausibly follow participants' health, with unreported reasons no ground
  for NI. Version 4 holds 5.1 to the same evidence: Y only for a cited plan,
  dated before the data by group were seen, that fixes the outcome's measure and
  analysis; PY when the paper shows what the plan fixes but only its own word
  dates it; NI for a bare "prespecified", a plan cited without its content, or a
  late registration (on DeepSeek, PY under version 3 in 6 of 20 runs, 1 under
  version 4). Contracts: `tests/fixtures/rob2_replies.json` and
  `tests/fixtures/rob2_run.json`, written by `scripts/make_rob2_fixtures.py`.
- **Primary outcomes and their results** (StudyAnalyzer evidence weight, piece 3).
  `OutcomeAgent` (`bmlib/quality/outcome_agent.py`,
  `rust/bmlib/src/quality/outcome_agent.rs`) asks the model for the outcomes the
  paper itself calls primary (co-primary allowed; an empty list is valid), each
  with its timepoint, quotes located in the paper and the reported
  `ReportedResult`. The model copies the interval's level as printed (`95`
  for "95% CI"); code reads a value in (1, 100) as a percentage (divided by
  `PERCENT`) and one in (0, 1) as a fraction. A result with a field that cannot
  be read (a bound printed as "NR", a null estimate, a scale outside
  `ratio`/`difference`, a level that is neither), a `result` that is not an
  object at all (a sentence instead of numbers), or one that reads but is incoherent
  (bounds the wrong way round, a ratio at or below 0) is kept out with its
  reason, naming the field, in that outcome's `result_error`; the outcome stays.
  Only a structural problem (the reply or an outcome not an object,
  `primary_outcomes` not a list, a missing name or `result` key) refuses the
  reply (`ProposalError`). Papers over the
  window are condensed once and flagged `condensed`; quotes are verified against
  the original text, with contradicted and unusable quotes kept as in the design
  proposal. Contract: `tests/fixtures/outcome_replies.json`, written by
  `scripts/make_outcome_replies.py`.
- **Trial layout and the design proposal** (StudyAnalyzer evidence weight,
  pieces 1 and 2). `RctLayout` (`parallel`, `cluster`, `crossover`, `other`;
  only `parallel` is covered), beside an unchanged `StudyDesign`. `DesignAgent`
  (`bmlib/quality/design_agent.py`, `rust/bmlib/src/quality/design_agent.rs`)
  asks the model for the paper's own design with quotes located in the paper;
  a label outside the study-design lookup (or `unknown`), a missing layout for
  an RCT, or a layout on another design is refused (`ProposalError`), never
  guessed. A paper over the window is condensed once through the new
  `QueryCondenser` seam (`LlmQueryCondenser` reuses `LlmCondenser::with_prompts`,
  now taking the query as `&str`) and flagged `condensed`; quotes are verified
  against the original text. A quote the paper contradicts keeps its reason
  (`contradicted`) and unusable quote members are counted (`quotes_dropped`).
  The plumbing shared by full-text agents lives in `quality/_full_text_agent.py`
  and `full_text_agent.rs`. Contract: `tests/fixtures/design_replies.json`.
- **Evidence ladder and the number** (StudyAnalyzer evidence weight, piece 5).
  `build_ladder`, `start_level`, `paper_weight` in
  `bmlib/quality/evidence_ladder.py` and `rust/bmlib/src/quality/evidence_ladder.rs`:
  a trial starts at `high`, loses levels for RoB 2 overall judgement and for
  imprecision (interval includes no effect, small trial, no interval; capped),
  and ends at a level whose table weight (`LadderSettings`) is the number. An
  incoherent `ReportedResult` is refused, never repaired. `LadderSettings` is
  validated in both languages, with the same messages: step counts fit 8 bits,
  `small_trial_n` 32 bits, each weight is finite and from 0 to 1, and the
  weights do not increase down the ladder (Python on construction; Rust in
  `LadderSettings::validate`, which `build_ladder` and deserialisation use).
  `settings_from_wire` / Rust's deserialisation refuse an unknown field and
  default an absent one. Contract:
  `tests/fixtures/evidence_ladder.json`, written by `scripts/make_evidence_ladder.py`.
- **RoB 2 decision rules** (StudyAnalyzer evidence weight, piece 4a). The
  official mapping tables of the 2019 guidance (Tables 1, 3-4, 6, 10, 12, 14)
  as pure functions in `bmlib/quality/rob2_algorithm.py` and
  `rust/bmlib/src/quality/rob2_algorithm.rs`: `applicable_questions`,
  `domain_judgement`, `needs_escalation_decision`, `overall_judgement`. A
  missing, disallowed or unreadable answer is refused (`Rob2Error`), never
  defaulted. Contract: `tests/fixtures/rob2_algorithm.json`, written by
  `scripts/make_rob2_algorithm.py` (hand-listed `official` cases plus every
  walk of every domain).

- **`FullTextService(fetch_pdf_with_jats=True)`** (Rust `with_fetch_pdf_with_jats(true)`) looks for a PDF once JATS is found, for an app that processes the JATS and shows the PDF (#739). Off by default, so JATS ends the search. When on, a JATS result without a saved PDF asks the caller's `pdf` entries Tier 0 did not try, then Europe PMC's free PDF, only when its search itself resolves to the PMC ID the JATS came from (an ID the ID Converter gave does not count), so the PDF is the same article's, then Unpaywall. The first PDF saved goes on the JATS result, else the first failure that may pass, else a failed search's `"search-failed"`, else the first failure (#746). A JATS hit already cached without a PDF is served as it is.
- **`scripts/sample_html_pages.py --saved-dir`, saved pages measured** (#656).
  Pages a browser saved with their resources inline, one per DOI target of
  the fetched corpus, are measured as fetched ones are, plus each page's
  `data_uri_chars`, the call's `seconds`, and, for a page over the `<` cap,
  `uncapped`: what the parse beneath the cap answers under the child's own
  limits. The corpus, `tests/data/html_saved_page_shapes.json`, holds 153
  saves made with single-file-cli 2.19.0 and headless Chrome 157 (numbers and
  URLs, no page content); 61 of them are Cloudflare's challenge page, which
  headless Chrome does not pass (Elsevier 24, SAGE 7, Karger 6, ACS
  5, OUP 4 by DOI prefix), so those publishers' saved pages are unmeasured (they fall below `ARTICLE_TEXT_CHARS`). The archived strata are
  not saved: their images' hosts are gone. `tests/test_html_page_sampler.py`
  holds both corpora's summaries to their rows.
- **`scripts/sample_html_pages.py`, the first measurement of `canonical_from_html`'s limits on real pages** (#726). It draws pages, fetches them as an app opening a `web_url` would, and reports each one's code points, `<` count, elements built (markupever's tree count, equal to the Rust sink's created count on all 187 pages of two exploratory draws), Python's verdict and the parse child's peak memory, under the samplers' shared rules (a probe not made enters no denominator; a stratum past the unmeasured threshold, or whose draw failed, is ERROR). Its corpus, `tests/data/html_page_shapes.json` (numbers and URLs, no page content), covers 142 pages served to a plain client (73 article-like) from five PubMed years' DOI landing pages, four years' free-full-text ones and six archived 1998-2007 HighWire and BMC sites. **Nothing moves; the constants stay.** Both languages accepted every page. The most elements any page built was 0.0365 per code point (median 0.0088), about 27 times under Rust's budget of one per code point plus `HTML_ELEMENT_ALLOWANCE` (since #656 three per `<`, about five times what any page needed). No page built more elements than it holds `<`, so html5ever rebuilt no formatting elements on any of them, legacy pages carrying `<font>` included (50 pages, one with 463). The longest page was 929,565 code points and the most `<` 6,447, so none is over `HTML_MAX_CHARS` (replaced by #656) or #656's `<` cap. The child peaked at 35 MB against `HTML_PARSE_MAX_BYTES`' 1 GiB. Left as it was: a small page shaped like #723's (`rebuilding(60)`, 1,261 code points) is still refused by Rust and converted by Python; no real page was. Unmeasured: pages a publisher refuses to a plain client (about half the DOI targets, SAGE, Wiley, OUP, ACS and LWW among them, recorded as `not_served`), PMC's article pages (a reCAPTCHA page for 52 of 56 requests), pages saved with `data:` images (#656's case, measured since, above), and memory under pressure (#725). Two of the eight archive strata (NEJM, JCB) are ERROR: the Wayback index answered them with something other than JSON.

### Changed

- **A quote cut with an ellipsis is located piece by piece.** `verify_quotes`
  (`bmlib/quality/pico_agent.py`, `rust/bmlib/src/quality/pico_agent.rs`), which
  every full-text agent and `PicoAgent` use, first looks for a quote whole, as
  before; a quote that is neither found nor contradicted and holds an ellipsis
  ("…" or three or more full stops, bracketed or not) is then split by the new
  `split_at_ellipses` (`bmlib.citations`, Rust `bmlib::citations`) and each piece
  is located on its own. The quote is found when every piece is, each piece a
  citation of its own (each span once); contradicted when any piece is; and
  otherwise not found as before. A piece shorter than `ELLIPSIS_PIECE_MIN_WORDS`
  (3) words would match almost anywhere, so the whole quote stays not found.
  Measured on the RoB 2 wording smoke test: gpt-oss 120B cut 174 of its 352
  unlocated quotes this way, of which the split locates about 96 and shows 5 to
  be contradicted; DeepSeek and Gemma 4 had no such quote, so nothing changes for
  them. Contract: `tests/fixtures/quote_pieces.json`.
- **A short reply of the wrong JSON shape is quoted, with the likely cause.**
  When `chat_json` asked for an object and got another shape in at most
  `SHORT_REPLY_MAX_CHARS` (40) characters, its error quotes the whole reply and
  adds `SHORT_REPLY_HINT`: a server that holds a reasoning model to JSON from its
  first token can leave it no room to think (Qwen3.8 under oMLX's JSON mode
  answered a RoB 2 domain with `[1.1]`). Rust's `ChatJsonError::WrongShape` gains
  `short_reply: Option<String>`.

### Fixed

- **A save no longer forks a paper beside a folder it cannot read** (#778
  item 1, #755 item 2 in part; both languages). A folder with a record a scan
  cannot use is invisible to `find`: its `records/` cannot be listed or
  examined (`unreadable_folder`), or a record cannot be read
  (`unreadable_record`), is not downloaded (`record_not_downloaded`), is
  misnamed (`misnamed_record`) or is newer (`newer_record`). A save under a
  revised title or another identifier then made a second folder for the
  paper. Now, when the save would make a new folder and such a folder's name
  ends in one of the paper's identifiers (`(PMID 123)`, before any ` (2)`),
  `save` raises `Io` naming the folder, or `NewerRecord` for a newer record,
  and writes nothing. A folder the save joins, the paper's own name numbered
  or not, is never refused. Not caught: a folder named by an identifier the
  save does not know (`docs/DECISIONS.md`). Five `save_scenarios` cases in
  `library_cases.json` pin it in Python, Rust and the FFI runner.

- **A count the delivery contradicts fails the day** (#795; both languages).
  `reconcile_delivery` returned clean for any `promised <= 0`, so an OpenAlex
  day whose `meta.count` was 0 beside a page of works completed unverified,
  and so did any negative count. Records delivered against a count of 0 now
  fail the day as records against no count do, and a negative count fails it
  whatever was delivered. A quiet day (nothing delivered against 0 or against
  no count) still completes, bioRxiv's total-omitting one included; no
  existing fixture changes verdict except the two below. `europepmc`
  already refused both itself. New oracle cases
  `recon/promise-negative-with-delivery`, `fetch/zero-count-with-works` and
  `fetch/negative-count` (OpenAlex), and `fetch/zero-total-with-records` and
  `fetch/negative-total` (bioRxiv); `recon/promise-zero-with-delivery` and
  `recon/promise-negative` now fail.

- **A file name that is not UTF-8 is a problem, not a listed file** (#796;
  both languages). A scan reported it in `PaperFolder.files_on_disk` (and as
  `unrecorded_file`), lossily, so a caller handing it back to `read` or
  `remove_file` had it joined to a path: it reached nothing, or a real
  sibling holding the lossy spelling, which `remove_file` then deleted. It is
  now an `undecodable_name` problem (`folder`, `name`) only, to show and ask
  the user to rename. Only Linux file systems hold one, and on Windows a name
  holding an unpaired surrogate.
- **A paper folder bmlib cannot name is reported** (#789; both languages and
  bmlib-ffi). A folder whose name `component()` refuses, such as one made under
  the device rule before #788 (`Con .x (PMID 1)`) or a user's `papers/con`,
  was scanned with no problem, while every call addressing it raised
  `BadName`. A scan now adds a `bad_folder_name` problem (`folder`) for it and
  keeps it in `folders`, so `find` still sees the paper and a save of that
  paper is refused with `BadName` instead of forking it into a second folder.
  The user renames the folder; bmlib does not. A new `save_scenarios` case,
  with a `scan` step and a `plant` step that now creates its folders, pins it
  in all three runners.
- **The library's Windows device names, whitespace and non-UTF-8 names agree
  across the languages** (#755 items 3, 5 and part of 6; both languages). A
  device name followed by spaces before the dot (`CON .txt`, which Windows
  opens as the device), `COM¹`-`COM³`, `LPT¹`-`LPT³`, `CONIN$` and `CONOUT$`
  are now refused by `component()` and get `folder_name`'s `_` prefix: the
  device-name clause of CPython 3.13's `ntpath.isreserved`. **A folder name
  can move**, only for a paper whose name begins with a word this rule now
  refuses. A folder already made under the old rule is a `bad_folder_name`
  problem (#789, above). Rust now trims identifiers and the name's author and
  title as Python's `str.strip()` does, U+001C-U+001F included, so a PMID edged
  by one is the same PMID in both. In Python, a non-UTF-8 name in a library
  folder is read lossily (U+FFFD), as Rust reads it. In both languages such a
  name is reported and never joined to a path, because a real sibling may hold
  its lossy spelling (#788's review): in `papers/` it is a `stray_entry`, in
  `records/` an `unreadable_record`, and beside the records an
  `undecodable_name` (#796, below); joined to a path, a `caf\xe9` folder's lossy name reached
  a real `caf\ufffd` beside it, scanned twice while the other was dropped
  unreported. Python used to scan such a paper folder under a surrogate-escaped
  name. The temporary-name check counts Rust's 42-byte token in bytes, as Rust
  does. Pinned by 44 new cases in `tests/fixtures/library_cases.json`. A test's
  `os.geteuid()` no longer runs at collection on Windows.
- **`FileClash.folder` is the paper folder's bare name** (#755; both
  languages, and bmlib-ffi). It held the folder's full path
  (`/…/papers/<folder>`), where `Missing`, `DigestMismatch` and the record
  errors hold the bare name, so an app comparing it with `FileRef.folder`
  never matched. A new `save_scenarios` case in
  `tests/fixtures/library_cases.json` pins it, with a `plant` step that
  damages a file in the folder; the Python, Rust and FFI runners all run it.
  The marker's clash in `open_library` is caught there and never reaches a
  caller. The same `save`'s `NotDownloaded`, when the file already there is
  evicted (dataless), named the full path too and now names the folder; only
  the marker's `NotDownloaded` still names the library's full path.
- **Rust logs an author-less article at DEBUG, as Python does** (#782). The
  port warned on every article that parsed to no authors. It now warns only
  where the article's contributor list names people, as Python's
  `_report_zero_authors` does; the quiet line is in the new
  `JatsReport::debug`. Python's two zero-author lines now read "JATS parse of
  X: produced no authors…", with the colon every other "JATS parse of" line,
  and every line of Rust's reader, carries; their levels are unchanged.
- **A library save no longer repeats a JATS's parse warnings** (#780; both
  languages). `save` and `record_use` read the identifiers of the JATS being
  saved and of every JATS in the folder they write to, and that read logged
  the parser's audit each time, so an article's warnings came again on every
  save beside it. The read now skips the audit's warnings (Python
  `JATSParser._own_identifiers`, Rust `jats_reader::parse_unwarned`, both
  private); they are logged when the article is parsed to be shown, and the
  library's reads add none. Its ERROR lines, which say bmlib misread the
  document, are still logged. The identifiers are unchanged.
- **Pinned: a library save checks only the folder it writes to** (#780; both
  languages), not every folder of the paper's linked group, for `save` and
  `record_use` alike.
- **The library refuses to file anything beside another paper's JATS** (#766;
  both languages). `Library.save` and `Library.record_use` raise the new
  `ForeignJats` (`folder`, `name`, `field`, `theirs`, `ours`) when the folder
  they would write to holds a JATS whose own identifiers contradict the
  paper's, and `save` does so too when the bytes being saved are such a JATS
  (`folder` is then `None`); nothing is written. Only `FullTextService` made
  this check before, so an app saving a file it opened by hand filled a folder
  that failed every later lookup. Every JATS a record in the folder lists is
  read and checked: one only an iCloud placeholder raises `NotDownloaded`, a
  changed one `DigestMismatch`, one that is missing (as after the manual
  clear) is passed over, and one that does not parse names no paper and is
  warned of. The same bytes saved as another kind are checked too. **Behaviour change for the
  service**: a JATS the chain fetches whose own identifiers name another paper
  is still returned but no longer kept in the library; `library_failure` says
  why. **Downstream**: StudyAnalyzer can drop its own `foreign_jats` check
  once it re-pins, and MedicalFactChecker need not write it; show
  `ForeignJats` with the manual clear of `folder`, or, when `folder` is `None`,
  as a file of another paper that is not kept. Pinned by twelve new
  `save_scenarios` in `library_cases.json` and scenario 13 of
  `fulltext_library_scenarios.json`; tests that need such a folder now plant
  it by hand (`planted` in the scenarios).
- **The shared paper library uses only real files and folders** (#761; both
  languages). Reads followed symbolic links and opened anything, so a record
  or source file that was a FIFO, or a link to `/dev/zero`, hung a scan or a
  `read` or exhausted memory, and a paper folder that was a link let `save`,
  `record_use` and `release` write outside the library and `remove_file`
  delete there. Every library read now refuses anything but a regular file
  (`lstat`, then `fstat` on the open file, which must be the file `lstat` saw)
  with the reason `not a regular file`: a scan reports such a record as
  `unreadable_record`; `read`, `record_use`, `save` and `release` fail with
  `Io`; `open` does for the marker. Folders are judged without following
  links: a linked paper folder is a `stray_entry`, every call addressing it
  fails with `Io` (`not a folder`), `remove_folder` finds it `Missing`, and
  `save` takes its name as taken and makes the next numbered folder (a plain
  file at that name used to fail the save). A linked or dangling `records/` is
  `unreadable_folder`. A linked `papers/` is refused by `open`, and by every
  later call too, since it may be swapped in after opening. An entry that
  cannot be examined (`EACCES`, `EIO`) is reported, never taken for absent.
  The library's root may still be a link. Pinned by the new `special_entries`
  section of `library_cases.json` (27 cases, Unix only), which both languages
  run.
- **JSON nested past Python's stack is a decode error** (#758, Python only).
  `strict_json_loads` refused nesting past 127 levels only after the stdlib
  decoder had built the value, so a body nested deep enough to exhaust the
  stack (measured at 100,000) raised `RecursionError` from the decoder. Full
  text recorded `RecursionError` faults where Rust records `JSONDecodeError`,
  and a library record or marker that deep crashed a scan rather than reading
  as unreadable. It is now a `JSONDecodeError` recorded as a refusal (`nested
  too deeply to decode`), so `parse_json` reports it without running the
  repair stages, as it already did for a complete reply nested 128 deep. The
  `RecursionError` catches this made dead are removed.
- **Rust `pdf` builds on Windows** (Rust only). `mupdf::Document::open` takes
  a `&str` on Windows and a `&Path` elsewhere (mupdf 0.8), so the
  `mupdf_backend` did not compile on Windows; found by BMLibrarian's Windows
  CI. A PDF whose path is not valid Unicode is refused there as an engine
  failure. The CI's Windows job now lints the `pdf` feature.

- **The shared paper library never downloads an evicted file to read it**
  (#769; both languages). macOS 14 and later, and iOS, evict a file from
  iCloud Drive (and Dropbox or OneDrive through File Provider) to a *dataless*
  file under its real name, not an `.icloud` placeholder, and a plain read
  blocks until it is downloaded, perhaps forever offline. Every library read
  now turns the calling thread's materialisation off
  (`setiopolicy_np(IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES, IOPOL_SCOPE_THREAD,
  OFF)`, the previous policy restored after) and maps the `EDEADLK` it fails
  with to what a placeholder gives: `NotDownloaded` from `read`, `save` and
  `release`, `record_not_downloaded` (`RecordNotDownloaded`) in a scan. A
  dataless file met elsewhere (the marker) is `NotDownloaded` naming its full
  folder (`save`'s comparison did too, until #755). On a device (macOS 27.2, iCloud
  Drive, evicted by `brctl evict`) the read fails at once and the file stays
  evicted; the opt-in tests `tests/test_library_dataless.py` and
  `rust/bmlib/tests/library_dataless.rs` repeat that with `BMLIB_ICLOUD_DIR`
  set. If the policy cannot be set, a warning is logged and the read goes
  ahead as before.

- **`FullTextService` reads its three remaining JSON bodies as the Rust port
  does** (#753). The Europe PMC search, NCBI's ID Converter and Unpaywall were
  decoded by httpx's `json()`, which accepts a UTF-8 BOM, `NaN`/`Infinity`, a
  number past the largest float, a lone surrogate escape and nesting past 127
  levels; `serde_json` refuses each, so one body was an answer in Python and
  a fault in Rust. They now go through `strict_json_loads`, as PMC Open Data's
  record has since #752. A refused body is a `JSONDecodeError` fault in
  `tier_faults` in both languages, and the tier falls through; a body that is
  not UTF-8 is a `UnicodeDecodeError` fault in both, where Rust had named it
  `TransportError`. A parity fix: no such body has been seen from these
  services. Nesting past Python's recursion limit still differs (#758).
- **The PDF beside JATS reports the failure a later try may cure, and a 408
  may pass** (#746), in Python and the Rust port alike. With no PDF saved,
  the result carried the first failure, so a 403 from one source then a 503
  from another read `pdf_failure_may_pass` false while the cache marked the
  JATS for a second look. It now carries the first failure that may pass,
  else `"search-failed"` when the search failed, else the first failure, so
  the mark is kept exactly when the result's failure may pass, bar the seek
  limit. A `"search-failed"` that outranks a final download keeps that
  download's `pdf_url`, and its cause is in the INFO line. `"http-408"`
  (Request Timeout) now counts as one that may pass, as it does in bmlib's
  own LLM retries, so a 408 is now retried within the run and marks the JATS
  for a second look; the fixture row is flipped.
- **The PDF sought beside JATS is retried, sought again on a later hit, and a
  failed search for it is said** (#744), in Python and the Rust port alike,
  with `fetch_pdf_with_jats` on. A download that failed for a cause that may
  pass (a download's are `request-failed`, `http-429` and any `http-5xx`) was
  tried once and the
  JATS cached, and a cache hit served it as it was, so a brief outage lost the
  PDF for that paper for good; it is now tried up to
  `PDF_BESIDE_JATS_ATTEMPTS` (3) times, waiting `PDF_RETRY_DELAY` (1 s), then
  twice that. When no PDF is saved and any failure may pass, the cache marks
  the JATS (`jats/<key>.pdf-retry`, holding the PMC ID it came from and a
  count), and a hit carrying the mark seeks the PDF again, one try per
  candidate, at most `PDF_SEEK_AGAIN_LIMIT` (3) hits, so a cause that never
  passes (a bot wall's 503) costs a bounded number of lookups. A hit counts
  itself in the mark before it seeks, and seeks only if that write succeeds,
  so a mark that cannot be updated still bounds them; a saved PDF or
  failures that are all final unmark it, as does a search that answered with
  nothing to download, and a hit without the mark makes no request. A fault in Europe PMC's search or in Unpaywall's lookup was only on
  `tier_faults`, so no PDF read as none existing; when it left no download to
  try, `pdf_download_failure` is now `"search-failed"` (`PDF_SEARCH_FAILED`),
  and a JATS found through the ID Converter after the search failed asks the
  search again for its PDF. A search fails only when it raised: one that
  answered with an unusable field is neither sent again nor called failed. A
  mark that cannot be written or removed is warned about once under its own
  key (`pdf-mark-write:<cause>`, or one beginning `pdf-mark-delete`), not as an
  unwritable cache.
  `FullTextResult.pdf_failure_may_pass` says which causes a later try may
  cure, shared with Rust by `tests/fixtures/pdf_failure_may_pass.json`;
  `fulltext_source.json` gains five cases. A retried download reports its last
  try's cause. Not covered: a JATS cached while the option was off carries no
  mark and is still served as it is (a `shortcut:`), and a failed Tier 0 PDF
  is not retried in the run, only on a later marked hit.
- **A caller's `pdf` source no longer ends the full-text chain, and a JATS result carries it** (#739), in Python and the Rust port alike. Tier 0 returned a `pdf` entry at once, downloaded or not, so the Europe PMC and PMC tiers never ran: JATS, the better text to process, was never sought once a PDF was found, and a failed download hid it outright. Seen in StudyAnalyzer with DOI 10.3390/ijms262110631: mdpi.com answered the PDF link OpenAlex gives with HTTP 403, and the user was told to download it by hand while Europe PMC serves the article's full JATS (PMC12609458). The PDF is now saved and the JATS tiers still run. JATS they find is returned with the PDF's `pdf_url`, `file_path` and any `pdf_download_failure`, so an app can process the JATS and show the PDF. A saved PDF with no JATS is returned before Tiers 1d and 2, which would only fetch another, and a failed one only once Tiers 1a to 2 have found nothing, ahead of Tier 3's link: a Tier 1d or Unpaywall PDF that also failed gives way to it rather than replacing the caller's URL and cause, and the *No full text found* WARNING names the cause (#67). A cached JATS hit now carries a PDF cached beside it as `file_path`; one that cannot be opened is reported, moved aside so the warning is not repeated on every lookup, and the hit served without it.

## [0.13.0] — 2026-11-10

**The hardening release: what 0.12.0's StudyAnalyzer pieces met on current
models, real servers and real papers, in Python and in the Rust port alike.**
The LLM layer speaks to today's models: Anthropic thinking takes the shape
each model reports (#707, #710) and Anthropic is sent no sampling parameters
(#705); the retired Anthropic and Gemini default models are replaced;
`chat_json` retries an unparseable reply with a correction note (#717),
reads JSON as the Rust port's `serde_json` does (#572; `-0` and numbers
just below `f64::MAX` still differ, #716), and retries at
temperature 0 where no temperature is sent (#708); a model's output limit is
read beside its window; a cancelled stream gives its request up at the
socket (#635, #649); and a malformed body from any provider is a
`ValueError` naming it, not a bare `TypeError` or `RecursionError` (#617,
#697, #698). **API keys live in the OS keychain** (`bmlib.secrets`, the new
`secrets` extra), one item shared with the Rust crate on every platform
(#634, #686). **A PICO or condensation failure says what it was**: whether a
retry may cure it and the HTTP status (#659, #662, #616), a quote the paper
contradicts (#647), a stop (#640, #642), progress (#609), the batches' causes
(#658), and a bmlib defect raised rather than reported as an outage (#573,
#665). `find_passage` rejects a near-verbatim match that changes a number, a
negation or a direction (#632). `canonical_from_html` is bounded in time
(#563), length (#654) and memory (#723, now in a child process). The PDF
segmenter reads Elsevier's, Frontiers' and Advent 3B2's headings and keeps
an unnamed numbered parent (#628, #636), and what MuPDF read past is
reported (#599, #619); `FullTextResult` says which tiers failed before it
(#603) and why a PDF did not extract (#604).

**This is a minor bump because public APIs break**; every break is gathered
under *Changed — breaking* below, and the argument stays in the entries under
*Added*, *Changed* and *Fixed*. The Rust crate is released beside it as
**0.4.0**, from the same merge commit; its notes are in
`rust/bmlib/CHANGELOG.md`.

**The data answer, which the number cannot give:**

- **Cached full text does not re-render**: `RENDERER_VERSION` stays 7.
- **A stored PDF canonical text is stale**: `PDF_CANONICAL_VERSION` is 7 (3
  in 0.12.0), each step measured over 1,114 local journal PDFs in its entry.
  `bmlib.embed.store` compares the converter version, so every chunk set
  embedded from a PDF reads `Stale`: re-convert, then re-index.
- **A stored Markdown canonical text is stale**: `MARKDOWN_VERSION` is 2;
  only a document with a quoted fence or a backtick in a backtick fence's
  info string reads differently, but every stored set is told stale.
- **Unchanged**: the JATS, plain-text and HTML canonical versions, the
  chunker, `EMBEDDING_RECIPE_VERSION`, `ensure_schema()`, the extractors'
  output, and every stored publication, retraction and transparency value
  (OpenAlex's abstract tie, #583, moves no well-formed record: an argument,
  not a measurement).
- **A stored PICO extraction reads as before** (`quotes_contradicted` empty,
  true of every 0.12.0 record), but a re-run may differ: a quote verified by a
  window that contradicts it is now rejected (#632, #647). A `Section` stored
  with the new `"other"` type cannot be read by 0.12.0.

### Changed — breaking

Each entry names what a caller sees change; the argument is in the entry
cited.

**`llm`**

- **The default models move** to `claude-sonnet-5-5` and
  `gemini-flash-lite-latest` (the old ones answer 404), costed at the
  provider's fallback estimate until #733.
- **Anthropic is sent no `temperature` or `top_p`** (#705), so a lowered
  temperature no longer takes effect on Claude.
- **Anthropic `think=` follows the model's reported thinking types** (#707):
  Opus 4.6 and Sonnet 4.6 move from a budget to adaptive for `True` and an
  effort level, an `int` budget for an adaptive-only model and an effort the
  model cannot take raise `ThinkingRefusedError` (a `ValueError`) before the
  chat, and a thinking chat costs one `models.retrieve` per model.
- **A reply carrying `NaN`, `Infinity`, `1e999` or an integer past binary64
  is unparseable** (#572) on the `chat_json` path and in `safe_json_loads`,
  `salvage_json_fields`, `extract_json` and `repair_json`, where Python's
  `json` read it; a refused value is final, never answered with the object
  beside it.
- **Ollama's `embed` / `embed_batch` raise `ConnectionError` only for a
  transport failure** (#697): a refusal is the `ollama.ResponseError`, a
  non-object 200 a `ValueError`.
- **The `ollama` extra requires `ollama>=0.5`** (was `>=0.3`; #617), and
  the `html` extra adds `psutil>=5.9` (#723).

**`quality`**

- **`PicoAgent` raises what no retry cures** (#573, #665): a bmlib defect,
  an unknown provider, a missing SDK or key, now also out of a condensation,
  propagate unwrapped where they were `REQUEST_FAILED`; a caller catching
  only `PicoError` now sees them. The Cochrane assessor returns `None` for a
  condensation with a defect in any batch.
- **`PicoPartState.CONTRADICTED` and `PicoErrorKind.STOPPED` are new
  members** (#647, #642), and a quote rejected as a contradiction moves from
  `quotes_not_found` to `quotes_contradicted`; `verify_quotes` returns
  `(citations, not_found, contradicted, dropped)`.
- **`PicoError` refuses a `retryable` or `status` for any kind but
  `REQUEST_FAILED`** (#659, #662).

**`citations`**

- **A fuzzy `find_passage` match that changes a number, a negation or a
  direction is rejected** (#632), keeping its similarity, so a similarity at
  or above the threshold no longer implies `matched`.

**`context_processor`**

- **The last level decides a run's status** (#616): a run whose every
  consolidation batch failed is `FAILED`, where it was `PARTIAL` with an
  empty result.
- **`ProgressInfo.current_item` counts items, not pieces** (#673).

**`fulltext`**

- **`canonical_from_html` parses in a child process** (#723): a frozen
  application gets `RuntimeError`, and a page over `HTML_MAX_CHARS`, past
  `HTML_PARSE_SECONDS` or past `HTML_PARSE_MAX_BYTES` raises
  `HtmlPageTooLargeError`, `HtmlParseTimeoutError` or `HtmlParseMemoryError`
  (each a `ValueError`; #654, #563).
- **`SectionType.OTHER` is a new member** (#628), and the segmenter's
  sections move wherever a heading is now found (pdf-4 to pdf-7).

**`embed`**

- **A download body ending short of its `Content-Length` is a
  `ModelTransportError`** (#633), where it was `SizeMismatchError`; both
  new errors are still `OSError`s.

**Rust crate** (0.4.0, published beside this; see its CHANGELOG): `sync()`
returns `Result<SyncReport, SyncError>` and takes a clock (#607, #444); a
PICO request failure is `RequestFailed { message, retryable, status }`
(#659, #662); `ChatError::Http` carries an HTTP error status (#646);
`canonical_from_html` returns `Result<_, HtmlError>` (#563, #654, #723);
`ContextWindowError::Transport` gains `status` (#664); `PicoPartState`,
`SectionType` and `FullTextError` gain variants; several structs gain fields
a literal must name.

### Added

- **A model's output limit beside its window** (StudyAnalyzer's PICO run on
  `deepseek-flash`, a thinking model whose reasoning spent its 4096-token
  `max_tokens`). `read_output_limit(provider, model, body)` reads the largest
  reply a model may give (the most `max_tokens` may ask for) from the
  metadata the window is read from: Anthropic's `max_tokens`, Gemini's
  `outputTokenLimit`, DeepSeek's `max_output_tokens`; Mistral and Ollama state
  none (`None`). `ModelLimits(window, max_output)`, `read_model_limits`,
  `fetch_model_limits` and `LLMClient.model_limits(model, provider=None)`
  read both from one request; each provider implements `model_limits`, and
  `BaseProvider.context_window` is now its `window`. Rust has the same
  (`LlmClient::model_limits`); the contract is the new `output_limits`
  section of `tests/fixtures/context_window.json`.

- **API keys in the OS keychain, in both languages** (#634, moved here from
  StudyAnalyzer, where phase 2b built it). `bmlib.secrets` and Rust's
  `bmlib::secrets` keep an app's keys, by provider, in **one** keychain item
  (service: the app's bundle id; account `API_KEYS_ACCOUNT`, `"api-keys"`)
  holding a JSON object `{provider: key}`, read once for every `get` and
  cached by `KeyBundle`, since macOS asks the user on every item read; a
  `set` or `delete` reads it again first, so another writer's key is kept. A `SecretStore`
  (`get`, `set`, `delete`) over a `Vault` (`read`, `write`, the only part
  that touches the OS); `MemorySecrets` for tests. `set` over an item that is
  not a key list (or not UTF-8) replaces it (logged), `get` and `delete`
  report it; a failed write leaves the cache; a `SecretError` never holds a
  key, nor, in Python, chains an exception that could. Its `kind`
  (`SecretErrorKind`, #689) says whether saving a key will help:
  `unreadable-item` (it replaces the item), `ambiguous-item` (two keychain
  items match; bmlib's own `KeyringVault` reports it on Linux, in both languages; `set` refuses rather than writing over
  one it cannot see) or `store` (locked, denied, no keychain), so an app
  offers "save a key to replace the damaged item" only when it is true. The OS keychain
  is `KeyringVault`: Python's through the `keyring` package (new extra
  `secrets`, in `all`) on macOS and the platform libraries it installs on
  Windows (`win32cred`) and Linux (`secretstorage`), Rust's over the `keyring` crate's v1 stores (new
  feature `keyring`, off by default, so a mobile build brings its own
  `Vault`). The item's text is read and written by `read_key_list` /
  `write_key_list`, held together with `KeyBundle`'s behaviour by
  `tests/fixtures/secret_key_list.json` (26 reads, 8 writes, 14 store
  scenarios, each failure by kind). Both languages address one item on
  macOS, Windows, Linux and the BSDs (#686, the maintainer's choices): on
  Windows the credential named by the service alone, its `UserName` the
  account (Rust through the `target` modifier; Python writes it in place,
  where `keyring.set_password` first copies the old value to
  `account@service`, keeping a deleted key), and one of that name another
  account holds refused as `store` rather than overwritten; on Linux and the
  BSDs the Secret Service item carrying just `service` and `username`
  (Python no longer adds `keyring`'s `application` attribute, which made a
  second item beside Rust's), two of them `ambiguous-item` in both
  languages. CI's new `keychain-interop` job checks Windows and Linux live,
  each language reading what the other wrote and refusing what it must.

- **Rust lists a provider's models** (#680, filed by StudyAnalyzer, whose
  Settings offer the models to pick from). `LlmClient::list_models(provider)`
  answers the provider's model ids, sorted and without duplicates, reading
  every page (Anthropic's at `limit=1000`, followed by `last_id` while
  `has_more`, at most `MAX_LISTING_PAGES`) and filtering nothing. Unlike
  Python's `LLMClient.list_models`, which answers `[]` for any failure, every
  failure is a `ListModelsError`: `UnknownProvider` and `MissingApiKey` before
  any request, `Transport { message, status }` (a 401 or 403 is a refused
  key), `Malformed`. Each page is read by the pure
  `read_model_listing(provider, body)`, in **both languages**
  (`bmlib.llm.model_listing.read_model_listing` in Python, raising
  `ModelListingError`), held together by `tests/fixtures/model_listing.json`
  (23 cases): Ollama's `models[].model`, every other provider's `data[].id`,
  a leading `models/` dropped from a Gemini id. Python's providers keep
  their own listing (the SDKs', Ollama's raw `/api/tags`) and do not call the
  reader. Rust's port had no `list_models` (HANDOVER_RUST.md §1 lists it
  among the deliberately absent calls) until a Rust caller needed it.

- **A long text's condensation reports its progress** (#609, filed by
  StudyAnalyzer, with the Rust crate). The PICO and Cochrane agents' map-reduce
  ran with no progress callback, so an app condensing a long paper could show
  nothing for minutes. **Python**: `PicoAgent` and `CochraneAssessor` take
  `condense_progress`, handed every `ProgressInfo`; `condense_text` passes it
  to `LLMChunkProcessor`. **Rust**: `LlmCondenser::with_progress(callback)`
  (both agents) and `LlmChunkProcessor::with_progress(ProgressCallback)`,
  which `new` had built with none. A callback that panics is now logged, as
  Python logs one that raises. The shared `tests/fixtures/pico_stop_num_ctx.json`
  states `expected.progress` on every case: stage, batch and level, in order.

- **A failed context-window lookup carries the HTTP status** (#664, filed by
  StudyAnalyzer's review, with the Rust crate). `ContextWindowError` gains
  `status`: the HTTP status the provider answered with, `None` where no HTTP
  answer came. An app reads the window before its first call to a model, so
  a wrong key met there looked like an outage. It is read from the SDK
  exception's `status_code` (from an `httpx.HTTPStatusError`'s response for
  Gemini's retried statuses); Gemini's and Ollama's own refusals pass theirs.
  The helper that reads it moves from the condenser to
  `bmlib.llm.utils.http_status` (the condenser and the PICO agent import it
  there). The shared `tests/fixtures/context_window.json` gains `refusals`:
  each provider's own SDK client over an `httpx.MockTransport`.

- **A PICO request failure carries the HTTP status** (#662, filed by
  StudyAnalyzer's review, with the Rust crate). `PicoError` gains `status`:
  the HTTP status the server answered a `REQUEST_FAILED` request with, `None`
  where no HTTP answer came (a connection failure, a timeout), the answer was
  unreadable, and for every other kind. #659's `retryable` said whether to
  retry and not why it failed, so an app could not tell a refused key (401,
  403) from no such model (404) without parsing the message.
  `PicoError(kind, message, retryable=False, status=None)`; pickling keeps it.
  A `retryable` or `status` given for any other kind raises `ValueError`,
  as Rust's `PicoError` holds both on `RequestFailed` alone (PR #663's review).
  It is read from the SDK exception's `status_code`, the field the
  condenser's refusal rule already reads (`_http_status`, beside
  `_is_refusal`). The shared `tests/fixtures/pico_stop_num_ctx.json` states
  `expected.status` on every `request_failed` case.

- **A streamed chat can be cancelled while it waits** (#635, filed by
  StudyAnalyzer). `chat_stream` could be stopped only from `on_delta`, which
  runs once text arrives, and a local server reads the whole prompt first: a
  paper on a 27–31B model takes minutes, during which a user's Stop did
  nothing. `LLMClient.chat_stream(..., cancel=)` takes an `Event` or a
  callable (the `Stop` type, moved to `bmlib.llm.stream` from
  `bmlib.quality.pico_agent`, which still imports it; `stop_reader` with it).
  Given one, the request is sent and read on a worker thread while the
  caller's thread looks at the cancel every 50 ms, so it returns at once with
  what arrived and `stop_reason` `"cancelled"`, its usage recorded as for a
  stop; a cancel already set sends nothing and records no usage. The request
  was **abandoned, not interrupted** until #649 (see *Fixed*: it is now given
  up at the socket). A failure the cancel overtook is logged
  at DEBUG. Without
  a cancel nothing changes. The built-in providers take `cancel` through the
  new `bmlib.llm.stream.read_stream`; `run_stream` takes `cancelled=`; a
  third-party provider whose `chat_stream` declares no `cancel` is refused one
  (`NotImplementedError`) rather than passing it to its SDK. Rust has
  `LlmClient::chat_stream_with_cancel` (see its CHANGELOG). The shared
  `tests/fixtures/chat_stream.json` gains five `cancel_after` cases (29).

- **The PICO agent sends `num_ctx` and can be stopped** (#640, #642, from
  StudyAnalyzer's plan 2c). `PicoAgent(..., num_ctx=None, stop=None)`:
  `num_ctx` reaches every request the agent makes, the condenser's included,
  so Ollama no longer loads the model with its own small window and drops the
  start of a paper; a bad value raises `ValueError` at construction, and
  `agent.num_ctx` is read-only. `stop` (a
  `threading.Event` or a zero-argument callable) is read before every request
  through the agent's `chat()`, which raises the new
  `bmlib.agents.ChatStoppedError` in place of sending; once it is set the call
  under way raises `PicoError` with the new kind `STOPPED` (`"stopped"`),
  whatever else failed (a bmlib defect or a missing SDK still propagates), and a condensation that finished while it was set
  (its digest possibly partial) is `STOPPED` too. A request already sent runs
  to its end, and a call whose request succeeded returns its result. A stop
  during the map-reduce ends it with the new
  `bmlib.context_processor.ProcessingStoppedError`, which `process()` lets
  propagate, logging nothing, rather than failing each batch left at ERROR;
  the new `BaseAgent.stop_requested()` (false unless a subclass reads a stop)
  lets `chat_json` and the processor skip the backoff before a retry the stop
  would refuse. The Rust port has `LlmChat::with_num_ctx`/`with_stop` and
  `PicoAgent::with_stop`, and the shared fixture
  `tests/fixtures/pico_stop_num_ctx.json` (16 cases over a fake Ollama HTTP
  transport — ollama-python over an `httpx.MockTransport` in Python — the real
  client and map-reduce included) holds both languages to the same
  requests, each one's `num_ctx`, and the same outcome.
- **`LLMChunkProcessor` retries a failed model request with backoff** (#641,
  rule 7): up to `CONTEXT_MODEL_ATTEMPTS` (3) tries, waiting
  `CONTEXT_MODEL_RETRY_BASE_DELAY` (1 s) and doubling, so one dropped request
  no longer costs a long paper's condensation a batch (ollama-python retries nothing;
  the Anthropic and OpenAI SDKs' own retries come first). A `ValueError`
  (every `ChatJsonError` among them), a missing SDK, `NotImplementedError`, a
  bmlib defect, `ChatStoppedError` and an HTTP refusal no retry changes are
  not retried: an exception carrying a `status_code` outside 408, 429, 500,
  502, 503, 504 and 529 (#646, the statuses Rust retries, held to agreeing by
  `pico_stop_num_ctx.json`), so a bad key, a missing model or a bad
  request costs one request and no backoff; everything else is. Only the request is
  retried, never the reading of its reply, and a `confidence` too large for a
  float reads as the default rather than failing the batch. This reaches the
  Cochrane assessor's condensation too. Rust's new `LlmContextModel` makes the
  same attempts with the same backoff and retries the same statuses, and of
  other failures only a transport one.
- **`PicoAgent.prepare` condenses a long paper once for both PICO calls**
  (#638, from StudyAnalyzer's plan 2c review). `check_suitability` and
  `extract` each condensed their own text, so a paper checked and extracted
  from one long text ran the map-reduce twice, and an `extract` retried after
  `REQUEST_FAILED` ran it again before the one request that had failed.
  `prepare(title, text)` returns a `PicoPrepared` (the stripped title, the
  text as passed, the digest or `None`, its status and notes), which
  `check_suitability_prepared` and `extract_prepared` take; quotes are still
  verified against the text, never the digest. It is frozen (its notes a
  tuple), checked on construction and stored with `to_dict`/`from_dict`,
  which refuses a title that is not stripped, an empty paper, a status or
  notes without a digest, a blank digest, a digest of an empty text and a
  digest whose status is absent or not one a digest finishes with (any
  `ProcessingStatus` but `"failed"`). One prepared for another budget — sending
  more than the agent's own, or condensed though the agent would send its text
  whole — raises `ValueError` before any request. A prepared paper's
  note says it was *condensed before the suitability check and extraction*;
  the direct calls, now routed through the same code, keep their own wording
  and send what they sent. The Rust port has the same three methods and
  `PicoPrepared` (fields behind accessors, `to_json`/`from_json` refusing
  word for word what Python refuses) and two new `PicoError` variants,
  `PreparedOverBudget` and `PreparedUnderBudget` (`"prepared_over_budget"`,
  `"prepared_under_budget"`; the enum is `#[non_exhaustive]`); the PICO oracle
  gains 23 cases, one condensing a padded text once for a check and two
  extractions after a store and reload.

- **`SectionType.OTHER`** (`"other"`, #628): a heading that names no section,
  kept because numbered subsections number from it (see *Fixed*). A bmlib
  before this release reading a stored `"other"` raises `ValueError` from
  `SectionType(...)` and `Section.from_dict`.

- **An exhausted chain raises `FullTextExhaustedError`** (#565, the raise-path
  half of #603, from hherb/StudyAnalyzer). `fetch_fulltext` with no link to
  degrade to raised a bare `FullTextError` whether its sources failed or all
  had nothing, so a caller told "something failed" from "nothing failed" by
  parsing the message. The subclass carries `faults` (the fault type names,
  in order, as `tier_faults` carries them) and `absences`; empty `faults`
  means nothing the chain asked failed, so a retry now would get the same
  answers (`absences` is 0 where nothing could be asked), and a refused
  identifier is not a fault. The message is unchanged, and
  `except FullTextError` still catches it; `"No identifiers provided"` stays
  a plain `FullTextError`. Rust's `FullTextError::Exhausted { message, faults,
  absences }` is the same, with each language's fault names (a transport
  failure is httpx's class in Python, `TransportError` in Rust), held by six
  new cases in `tests/fixtures/fulltext_source.json`.

- **`FullTextResult.tier_faults` carries the faults the chain swallowed
  before it** (#603, from hherb/StudyAnalyzer PR #23). A tier returns as soon
  as it has a result — a PDF tier as soon as it has a URL, whether or not the
  download worked — and the "No full text found … N attempts failed (…)"
  WARNING is logged only on the empty-handed exits, so a PDF returned while
  Europe PMC's and NCBI's JATS both answered 503 looked like the best a retry
  could do, the outage being at DEBUG alone. The field lists the fault type
  names that WARNING lists, in order (`["FullTextError", "FullTextError"]`
  for the two 503s), on every result the chain returns: full text, a PDF,
  an abstract, a link. A source answering that it has nothing is not a fault
  and is not listed, nor is a caller's PMID, DOI or PMC ID refused before any
  request, which the WARNING still counts and no retry changes; a cache hit has none, since no chain ran, while in Python
  a stale rendering served over a re-fetch that came back with less carries
  the re-fetch's faults. Rust's
  `FullTextResult` has the same field, `Vec<String>`; the names agree where
  the two languages name a fault alike (a non-200 is `FullTextError` in both,
  a transport failure `ConnectError` and the like in Python and
  `TransportError` in Rust). Held by four new cases of the shared
  `tests/fixtures/fulltext_source.json`, every existing case now asserting an
  empty list. Nothing stored moves; `test_renderer_version.py`'s three
  digests are re-pinned for the `models.py` edit, no version bumped.

- **`PDFBlocks.metadata_title` is the PDF's own `/Title`** (same report).
  `extract_blocks_with_warnings()` returned no metadata, so a caller
  segmenting its blocks had no title to offer and the largest line on page 1
  won: on a journal's first page, its masthead. Verbatim and unjudged, `None`
  when absent; a title that cannot be read adds a warning (read through
  MuPDF's own lookup, since PyMuPDF's `doc.metadata` reads a failed lookup as
  no title). Rust's `PdfBlocks` has the same field.

- **`FullTextResult.pdf_extraction_failure` says which side a failed PDF
  extraction is on** (#604). `ConversionResult.error_kind` (#598) stopped at
  the converter: `FullTextService` logged the message and dropped the kind, so
  a service caller could not tell *this PDF is damaged, look for another copy*
  from *the engine failed, retry*. The field holds the `PDFErrorKind` value of
  a failed conversion (`"encrypted"`, `"unreadable"`, `"engine"`,
  `"cancelled"`, `"timed-out"`), beside `pdf_download_failure` (#594). A
  failure the converter did not place, and any exception while converting or
  rendering (a vanished cache file included), is `"engine"`, the rule #598 made for an unplaced cause. `None` when the text
  extracted, when no extraction was tried (no backend included), and for a
  scan yielding no text, which is not a failure. The maintainer's choice of
  shape. The Rust port carries the same field.

- **What MuPDF reads past is reported** (#599, found reviewing
  hherb/StudyAnalyzer#21). MuPDF repairs a broken xref, and stops reading a
  page's content stream after too many syntax errors (#605's case:
  `too many syntax errors; ignoring rest of page`), with only a message. bmlib
  never read PyMuPDF's store of those messages, so a damaged PDF converted
  whole with text missing and nothing said. `PyMuPDFConverter.extract_blocks_with_warnings()`
  returns a `PDFBlocks` — the blocks `extract_blocks()` returns, and MuPDF's
  messages, warnings and the errors it reads past alike, as MuPDF words them,
  the path replaced by "the file". `convert()` ends `ConversionResult.warnings`
  with them. Both, and `extract_blocks()`, log them as one WARNING per read
  (the count, then every message; a page cut short gives a hundred), on a
  failure too, and empty PyMuPDF's process-wide store before and after, so a
  caller reading it finds it empty. A repeated warning arrives once, then as
  `... repeated N times...`, N counting the first; reading starts with a flush,
  since a warning MuPDF left counted would otherwise swallow the next read's
  first identical one (a plain `TOOLS.reset_mupdf_warnings()` keeps the count,
  measured). `is_about_the_file()` sets aside MuPDF's store race
  (`found duplicate fz_icc_link in the store`, two threads caching one item),
  which costs no text. **PyMuPDF's store is one per process**, so two PDFs read
  at once on two threads can get each other's messages (a `shortcut:` at the
  site). The Rust crate reports the same; the shared contract is
  `tests/fixtures/pdf_warnings.json` (a repaired xref, a page cut short, and
  #590's sound PDF reporting nothing), written by
  `scripts/make_pdf_warnings_fixture.py`. **Measured** over 128 journal PDFs
  held locally (no list is committed, so the figures cannot be re-derived from
  the repo), with PyMuPDF 1.28.5: 15 report anything in Python (20 messages, mostly `bogus font ...
  ascent/descent values`, but `premature end of data in flate filter` and
  `ActualText with no position. Text may be lost or mispositioned.` too). The
  canonical text does not move, so `PDF_CANONICAL_VERSION` stays 3 (re-pinned).
  `FullTextService`'s line for a PDF yielding no text no longer says *likely a
  scan*: a page cut short yields nothing too, and the converter's own line
  says which.

### Changed

- **The Anthropic and Gemini default models are ones that still answer**
  (found by release item 4's live probes, 2026-11-10; both languages).
  `claude-sonnet-4-20250514` answered 404 `not_found_error` and
  `gemini-2.0-flash` 404 *"no longer available"*, so a call naming no model
  failed in 0.12.0 too (Python `"anthropic:"`, `"gemini:"`, or `model=None`
  on the default provider; Rust a bare `"anthropic"`, `"gemini"` — the two
  read a bare name differently, #567). The defaults are
  now `claude-sonnet-5-5` and Google's alias `gemini-flash-lite-latest`
  (the maintainer's choice; `gemini-flash-latest` answered 503 under load).
  The pricing tables and Gemini's fallback list are unchanged, so the new
  defaults are costed at the provider's fallback estimate ($3/$15 per
  million tokens for Anthropic, $1/$3 for Gemini; #733). The manual's examples name the new defaults.
  Also probed, with no change needed: `think=` fills `LLMResponse.thinking`
  on Sonnet 5.5 (adaptive, and `"high"`), Haiku 5.5 and Opus 5.5 (`"low"`)
  in both languages — adaptive thinking leaves it empty on a prompt too easy
  to think about (17×23), which is the model's choice, not the request.
  The OpenAI and DeepSeek defaults answer in both languages (Python `gpt-4o`,
  Rust `gpt-4o-mini`; `deepseek-chat`). Mistral's could not be settled:
  `mistral-large-latest` answered 403 *"not available in your subscription
  tier"* on the key probed, every Mistral chat 429, and the model listing
  names `mistral-large-4` but no `-latest` alias for it.

- **`chat_json` retries at temperature 0 where the model is sent no
  temperature** (#708; both languages). A truncated or wrong-shape reply at
  temperature 0 raised at once, since greedy sampling repeats it; but
  Anthropic is sent no `temperature` since #705, and an OpenAI reasoning
  model (o1, o3, …; the Rust rule differs, #730) never was, so each samples at its API's default and a
  retry may succeed. `chat_json` now takes the normal retries there, as above
  0. New: `BaseProvider.honours_temperature(model)` (`True`; `False` for
  Anthropic and, through `_is_reasoning_model`, an OpenAI reasoning model)
  and `LLMClient.honours_temperature(model)`. The maintainer's choice,
  2026-11-09.
- **A bmlib defect in one batch of a condensation refuses the digest** (#665;
  Python only, since Rust has no defect class). A long paper's map-reduce
  whose failed batches include a defect (`TypeError`, `AttributeError`,
  `NameError`, `KeyError`, `IndexError`) or an `ImportError` used to finish
  PARTIAL when another batch succeeded, and the defect reached the caller
  only as text in the digest's note. `condense_text` now refuses that digest,
  chained to the defect, as it does for a FAILED run since #616: `PicoAgent`
  re-raises the defect, and the Cochrane assessor returns `None` where it
  returned a partial assessment.
- **`canonical_from_html` cannot run in a frozen application** (#723): it
  parses in a child Python process, which an application with no interpreter
  to start cannot have, so it raises `RuntimeError` there; and the `html`
  extra needs `psutil`. See *Fixed*.
- **A PICO quote the paper contradicts keeps its reason, and a reported part
  with no citation and at least one such quote is `CONTRADICTED`** (#647;
  both languages; **breaking**).
  Since #632 `find_passage` rejects a near-verbatim quote whose best window
  changes a number, a negation or a direction; the PICO agent used to file
  it in `quotes_not_found` beside quotes that matched nothing, so the reason
  was lost and the part read `UNVERIFIED` ("could not reproduce"). It is now
  a `PicoContradictedQuote(quote, contradiction)` in the new
  `PicoPart.quotes_contradicted` (never also in `quotes_not_found`), and a
  reported part with no citation and at least one such quote is the new
  `PicoPartState.CONTRADICTED`: the model misreported the paper.
  `to_dict()` writes `quotes_contradicted`; `from_dict()` reads a record
  without it as empty, which is true of every record 0.12.0 wrote (its
  `find_passage` rejected no quote as a contradiction).
  `verify_quotes` returns `(citations, not_found, contradicted, dropped)`
  (Rust's `QuoteCheck` likewise). A caller matching on `PicoPartState` needs
  the new member; `pico_agent_cases.json` gains `contradicted_quotes`.
- **An unparseable reply is retried with a correction, not re-sent** (#717,
  the maintainer's choice after PR #715's review). Both languages re-sent the
  identical request, so at temperature 0 a retry usually repeated the reply it
  was retrying, a refused `NaN` (#572) included. The attempts after the first
  unparseable reply in a `chat_json` call now carry `JSON_CORRECTION_NOTE` on
  the last user turn (a user turn of its own when the last is not one), via
  `bmlib.agents.with_json_correction`, and keep it whatever the later replies;
  an empty, truncated or wrong-shape reply does not add it. The retry WARNING
  ends `with the JSON correction note` when it was sent. The bad reply is not sent back, since under a fixed Ollama
  `num_ctx` it could push the start of the prompt out of the window unseen,
  and the note does not say why the reply failed, since serde_json reports a
  `NaN` as a syntax error and Rust could not match a note keyed on the cause.
  The Tier 2, Tier 3, Cochrane and PICO system prompts now end
  `…no explanation; use null, never NaN or Infinity, for a number you cannot
  give`. Rust does the same (`ChatSource::correct_json`); the PICO oracle
  compares every model call's messages, a corrected retry's included.

- **A model reply carrying a number JSON does not define is unparseable** (#572,
  the maintainer's choice of direction). Python's `json` reads `NaN`,
  `Infinity`, `-Infinity`, `1e999` (as `inf`) and an integer up to `int()`'s
  4,300 digits, where the Rust port's `serde_json` refuses them, so the same
  reply gave a result in Python (a PICO confidence of `None`) and
  `UnusableReply` in Rust. Every decode on the `chat_json` path (`parse_json`,
  `extract_json`, `extract_and_repair_json`, `repair_json`) and the public
  helpers `safe_json_loads` and `salvage_json_fields` now go through
  `bmlib.llm.utils.strict_json_loads` / `strict_json_decoder`, which refuse
  them (an integer past the binary64 range too, as `serde_json` does, measured
  on 1.0.151), and a lone surrogate escape and nesting deeper than 127 levels,
  which `serde_json` refuses too; such a reply is `ChatJsonUnparseableError`
  and retried. **A refusal is final** (PR #715's review): `parse_json`'s
  fallback stages read *another* span of the reply, so
  `[{"a": 1}, {"b": NaN}]` came back as `{"a": 1}` and
  `{"s": NaN} {"s": 0.5}` as `{"s": 0.5}`, where Rust refuses both; and the
  Anthropic and OpenAI-compatible providers' `json_mode` swap
  (`json_mode_reply`, now shared) keeps such a reply as it came rather than
  replacing it with the object beside the refused value, which also stops a
  4,300-digit integer escaping their `chat()` as a bare `ValueError`.
  `1e-999` still reads as `0.0`; an integer inside the binary64 range stays an
  exact `int` (Rust holds one outside `i64`/`u64` as a float, unchanged). The
  hooks and the surrogate-and-depth walk live in one private module,
  `bmlib/_strict_json.py`, which `publications/retraction_status.py` (its old
  second copy) now uses too. New oracle cases: thirteen in `json_cases.json`,
  seven in `pico_agent_cases.json` (`unusable_reply` in both languages). The
  readers in `quality/_json_fields.py` still refuse a non-finite value handed
  to them directly; `LLMChunkProcessor` falls back to its default confidence
  only for an integer past the double range, and clamps a `NaN` or infinity
  handed to it directly (to 0.0 and 1.0).

- **Anthropic adaptive thinking asks for the summarized trace** (#710, the
  maintainer's choice). Claude Opus 4.7 and later, Sonnet 5+, Haiku 5.5 and
  Fable default thinking's `display` to omitted, so their thinking blocks
  arrive with empty text: since #707 sent them `{"type": "adaptive"}`,
  `LLMResponse.thinking` was `None` and `chat_stream` delivered no thinking
  delta, though the model thought and was billed for it. Every adaptive
  request is now sent `{"type": "adaptive", "display": "summarized"}` (Opus
  4.6 and Sonnet 4.6 already default to it); a budget request is unchanged.
  The display changes what comes back, not what is billed. Held by
  `tests/fixtures/anthropic_thinking.json` in both languages; not probed live.

- **Anthropic thinking takes the shape the model reports** (#707; the
  maintainer's choice of the Models API over a name rule). `think=` was always
  sent as `{"type": "enabled", "budget_tokens": N}`, which Claude Opus 4.7 and
  later, Sonnet 5+, Haiku 5.5 and Fable refuse with a 400, so `think=` failed
  on every one of them. The provider now reads the model's own
  `capabilities.thinking.types` from `models.retrieve` (once per model per
  provider; a failed lookup raises the SDK's error, with a note naming the
  lookup, and is not kept; a `chat_stream` cancel already set makes none) and sends
  `{"type": "adaptive"}` where the model reports it — `True` at the model's
  default effort, an effort level the model reports (now `xhigh` and `max`
  too) as `output_config.effort`, through `extra_body` since `create()` takes
  `output_config` only from about anthropic 0.80 — and `budget_tokens` only to
  a model reporting budgets. **An `int` budget for an adaptive-only model is
  refused** (the maintainer's choice), as is an effort level the model cannot
  take (on an adaptive model one it does not report, on a model taking only
  budgets one other than `low`/`medium`/`high`) and a model reporting no
  thinking: `bmlib.llm.providers.anthropic.ThinkingRefusedError`, a
  `ValueError` whose `reason` names the rule, raised before the chat. Opus 4.6
  and Sonnet 4.6 move from a budget to adaptive for `True` and an effort level.
  The pure rule is `resolve_thinking(think, max_tokens, model_body)`; Python
  and Rust are held to `tests/fixtures/anthropic_thinking.json` (its model
  bodies follow Anthropic's documentation, not a live probe). A thinking chat
  now costs one extra request the first time per model. A falsy `think` is no
  fields for every model; a `think` of the wrong type is a `ValueError` before
  any lookup; a lookup body nested too deeply is #698's `ValueError`; a body
  naming no model (a proxy's stub) is refused naming the model asked for; and
  `ThinkingRefusedError` pickles, `reason` and all.

- **A non-streamed chat waits for its answer as a stream does** (#702, Rust;
  from StudyAnalyzer PR #100's review). `UreqClient::post_json` ran under one
  45 s limit on the whole request, so a thinking model given a large
  `max_tokens` timed out mid-answer instead of stopping at its length, and a
  retry paid for the tokens again. It now gets the stream's split:
  `timeout_seconds` for each step of sending (the host lookup included, which
  a stream's agent left unbounded), `stream_timeout_seconds` (600 s) for the
  response headers and again for the body. Every `post_json` in bmlib
  is an LLM call (`chat`, `chat_json`, the condenser's batches, Ollama's
  `/api/show` in `model_limits`); a GET keeps its 45 s. A timeout is now a
  `FetchError::Transport` naming the limit (`timed out after 600 s waiting for
  the response headers (receive response)`), where it was `timeout: receive
  response`; a stream's body still being read when its limit runs out fails
  with an `io::Error` of kind `TimedOut` saying the same (`timed out after
  600 s reading the response body (receive body)`). The body's limit is on
  its whole read, not on a pause in it. Python needs no change: the
  Anthropic and OpenAI SDKs read for 600 s by default, and Ollama's client has no timeout (a
  cancelled stream's wait is bounded since #649).
- **A PICO part loses no quote the model gave, and a part the paper omits
  may have no description** (#577, #618; both languages). A bare-string
  `quotes` (`"quotes": "Adults aged…"`) reads as a list of one, where it was
  counted as one dropped quote and the part read `UNVERIFIED`. Quotes given
  beside `reported: false` are checked rather than discarded uncounted: one
  the paper holds makes the part `VERIFIED` (its confidence then counts in
  the mean), and the rest stay in `quotes_not_found`, `quotes_dropped` and
  (#647) `quotes_contradicted`,
  so `PicoPart` no longer refuses a `NOT_REPORTED` part that carries them. A
  part that stays not reported may have a blank description (`null` or
  absent reads as `""`), where `{"description": "", "reported": false}` was
  asked again and, given twice, failed the whole extraction as
  `UNUSABLE_REPLY`. The prompts are unchanged. The oracle's
  `not_reported_with_quotes` case moves, and
  `not_reported_quotes_lost_and_no_description` is new.

- **The Rust crate logs through the `log` facade** (#688, #685), under the
  same logger names and levels as this library, so a Rust host's logger
  receives the warnings Python's `logging` already carries. Rust only; the
  detail is in its CHANGELOG.

- **`download_model` says whether a failed download is worth a retry** (#633,
  with the Rust crate). A refused request and a network fault were both a bare
  `urllib` `OSError`, a body that broke off was a `SizeMismatchError`, and a
  caller retrying with backoff retried a 404 like a dropped connection. They
  are now **`ModelStatusError`** (`.status`, `.message`; the server answered
  with a non-success status) and **`ModelTransportError`** (no connection, a
  timeout, a read that failed, or a body ending short of its
  `Content-Length`), both a **`ModelDownloadError`**, whose **`.retryable`**
  is `True` for a transport fault and for a 408, 429 or 5xx. Both are still
  `OSError`s, so an `except OSError` keeps catching them; a file-system
  failure stays a plain `OSError`, apart from them. One thing moves: a body
  ending short of its declared length was a `SizeMismatchError` and is now a
  `ModelTransportError` (a short body that declared that length is still a
  `SizeMismatchError`). The rule is held by a new `download_errors` section
  of the shared `tests/fixtures/embedding_contract.json`, which the Rust suite
  reads too.

- **`PicoAgent` no longer reports what no retry cures as `REQUEST_FAILED`**
  (#573). Every exception the request raised that was not a `ChatJsonError`
  was `REQUEST_FAILED`, which an app retries as an outage: a bmlib
  `TypeError` or `AttributeError`, an unknown provider (`ValueError`), and a
  missing Anthropic key (the SDK's `TypeError`) included. Those now propagate
  unwrapped, as does a provider SDK not installed (`ImportError`); the
  provider is resolved before any request, so an unknown one or a missing SDK
  raises whatever the text's length, while a `ValueError` the request raises
  (an SDK reading a 200 body that is not JSON) stays `REQUEST_FAILED`; a
  `TypeError`, `AttributeError`, `NameError`, `KeyError` or `IndexError` is
  read as bmlib's own defect, the deny-list `transparency` and `fulltext` use.
  Likewise a `ValueError` raised by bmlib's own code while reading a reply
  propagates, where it was re-requested and reported as `UNUSABLE_REPLY`
  ("another model may do better"): the readers raise a private subclass, and
  only that is re-asked. **This changes the "result or `PicoError`"
  contract**: a caller catching only `PicoError` now sees those exceptions.
  The maintainer's choice, over logging at ERROR and over a new kind. Since
  #616 the same holds on a text condensed first, when the defect or the
  missing key fails the condensation. The Rust port keeps
  every `ChatError` as `RequestFailed` (see `docs/DECISIONS.md`).

### Fixed

- **`canonical_from_html` no longer lets a 91 KB page take gigabytes** (#723,
  found checking #656's remedy; both languages). html5ever rebuilds every
  formatting element a closed block left open each time text follows, and elements with
  distinct attributes escape the Noah's Ark clause, so N `<b id=k>` left open
  in a closed `<div>` and then N `<div>x</div>` make it create about N²
  elements: 91 KB of page was 4.6 GB in Python and 2.8 GB in Rust parsed
  whole, the length cap admitting pages twenty times that and the 30 s
  deadline, read between chunks, coming only after an estimated 70 GB.
  markupever holds the GIL while it parses and exposes no tree sink, so
  **Python now parses in a child process** (`sys.executable`, about 60 ms per
  page; the page goes in through a temporary file and the canonical text
  comes back as JSON), **killed once its resident memory passes
  `HTML_PARSE_MAX_BYTES` (1 GiB)** with the new **`HtmlParseMemoryError`** (a
  `ValueError`; `held` and `limit` in bytes, and `length`; it pickles). That page is now
  refused in about a second. The densest pages the cap admits peaked at 69,
  175 and 181 MB (an article, 666,000 sibling `<p>`, #654's nesting), one run
  each. **`psutil` joins the `html` extra** (and `types-psutil` the `dev`
  extra) to read the child's memory. The child is started with `-P` and this
  process's `sys.path`, so a module in the caller's current directory is not
  imported in its place, and it refuses to run if it imported another
  checkout's `html.py`. A frozen application, which has no interpreter to
  start, now gets a `RuntimeError`, as does a child that fails, is killed by a
  signal (named, with a hint at an out-of-memory killer for `SIGKILL`), writes
  no answer this process can read (never a `ValueError`, which reads as a
  page refusal), or does not answer within four times `HTML_PARSE_SECONDS`
  (120 s; the slowest page measured at the cap took 13.1 s), each carrying the
  end of its standard error; an `OSError` starting it is raised as it is. A page that converts
  converts exactly as before (`HTML_CANONICAL_VERSION` stays 1). #656 (the
  cap's own cost) stays open; the `<`-count cap it weighed does not bound this
  page, which has 12,002 `<`.
- **A cancelled stream gives its request up at the socket** (#649, #652; both
  languages). A cancel returned at once but left the worker blocked in its
  socket read until the server answered, so a local server went on reading
  the prompt (minutes for a long paper on a large model, holding the GPU and
  the next request); in Python the Anthropic and OpenAI SDKs also retried
  opening the stream after the cancel, sending the prompt again, and an Ollama
  server that never answered held the worker for the life of the process. Now
  the worker's wait for the server is cut into 50 ms slices (`CANCEL_POLL_SECONDS`,
  `CANCEL_POLL_INTERVAL`) with the abandon checked between them, so once the
  caller returns (a cancel, a stop from `on_delta`, a raise) the read fails,
  nothing more is written, the connection closes, and no request is sent
  again (Python opens no new connection; Rust's retry loop sends none); a
  slice that times out has read nothing, and the wait's own limit and its
  name are kept. A write or connect already under way is not sliced and runs
  to its own timeout. A given-up body fails its next read with an `Other` I/O
  error, so one delimited by the connection's close is not read as complete.
  `ureq` 3.5's per-read limit is not honoured on a cancellable stream (bmlib
  sets none).
  Rust: a new `HttpClient::post_json_stream_with_cancel(url, body, headers,
  abandoned)`, whose default ignores the flag and calls `post_json_stream` (a
  wrapping client forwards it to keep the interrupt); `UreqClient` honours it
  with a connector on `ureq`'s `unversioned` transport API wrapping the
  default chain, so TLS is covered too. Python: `bmlib.llm.give_up`, a network
  backend wrapper each provider installs on its SDK client's connection pools
  (`install_give_up`, through httpcore's and httpcore2's private
  `pool._network_backend`; a client without one is a WARNING and keeps the old
  behaviour), active only on a stream worker's thread (`watch_this_thread`).
  `CANCEL_POLL_SECONDS` moved there; `bmlib.llm.stream` still exports it. A
  Rust stream's Anthropic thinking lookup, a GET, is not given up, and ends
  within its own timeout. The contract is the new shared
  `tests/fixtures/stream_give_up.json`: seven cases over the real stack
  against a local server that stalls or refuses.
- **The Anthropic provider sends no `temperature` or `top_p`** (#705; both
  languages, the maintainer's choice). anthropic 1.x and 2.x (2.x is what a
  fresh install resolves) have no such parameters on `Messages.create()`, so
  `chat()` and `chat_stream()` raised `TypeError` on every call before a
  request left; 2.x also sends API version `2026-10-21`, which refuses
  `temperature`, `top_p` and `top_k` on every model, so the SDK's
  `extra_body` is no way round it; and Claude Opus 4.7 and later refuse any
  of them on `2023-06-01` too, so bmlib's default `0.7` was a 400 against
  every current Opus model even on anthropic 0.x, and in Rust. The
  parameters stay in the signatures (the other providers use them) and are
  not sent to Anthropic, thinking or not, so a request samples at the API's
  defaults: on Claude 4.6 and earlier models a lowered `temperature` no
  longer takes effect. The mocked provider tests could not see it, since a
  mock accepts any keyword; a test now drives the installed SDK over a mock
  transport, and #704's strict xfail is gone.

- **A 200 nested too deeply to decode is a `ValueError` on every LLM
  provider, not a bare `RecursionError`** (#698; the maintainer's choice of
  2026-11-07). Python's `json` decodes recursively, so a body nested past the
  recursion limit (`[` × 100,000; × 1,000,000 on Python 3.14) escaped `chat()` on Anthropic, OpenAI and
  every provider over the OpenAI SDK, and Ollama's `chat()`, a stream's first
  line and `embed`/`embed_batch`, as neither the `ValueError` a non-JSON body
  raises nor the SDK's refusal. It is now `ValueError("<provider>: the
  response is nested too deeply to decode")`, the `RecursionError` its
  `__cause__`, recognised by its frames (the `json` decoder's, under httpx's
  `Response.json` — httpx2's for anthropic 2.x and openai 3.x — or directly,
  called from the provider's own SDK) by the new
  `providers.base.too_deep_body`, so a recursion bug in bmlib, or a deep
  `json.loads` bmlib makes itself, or a request too deep for the SDK to
  encode, still propagates as itself. Ollama's `model_limits` names it in its
  `ContextWindowError` and does not retry it. An Ollama *refusal* too deep to
  read is the `ollama.ResponseError` the SDK was building, its status kept,
  so `model_limits` still retries a 5xx. A model's content too deep to decode
  is unreadable content and no longer escapes `chat()`: `json_mode` falls
  back to `extract_json`, and an OpenAI-compatible tool call keeps its
  arguments as `{"_raw": ...}`. An Anthropic or OpenAI-compatible stream's
  events, and an Ollama stream's lines after the first, already reported it
  as `StreamError`, and model listing and `get_model_metadata` already fell
  back; both unchanged. Python
  only: Rust's `serde_json` refuses a body nested past 128 levels with an
  ordinary decode error (its `unbounded_depth` feature is not enabled).

- **Ollama's embedding and model-lookup calls read a body that is not a JSON
  object as `chat()` does** (#697). **Breaking for a caller catching
  `ConnectionError` from `embed`/`embed_batch`**, the maintainer's choice:
  only a transport failure (the builtin `ConnectionError` the SDK raises for
  a refused connection, or an `httpx.TransportError` such as a timeout or a
  dropped connection) is a `ConnectionError` now. A
  refusal is the `ollama.ResponseError` it is (a missing model a 404), a 200
  that is not a JSON object a `ValueError` naming its JSON type, and anything
  else (a keyword argument the SDK does not take, a bmlib defect) itself,
  where every failure was a `ConnectionError("Ollama embedding failed: ...")`
  with an ERROR line, claiming a connection failure for a server that
  answered. `OllamaProvider.model_limits`/`.context_window(model)` read the same bodies through
  #617's recogniser: a 5xx the SDK could not read is retried as a 5xx (it
  arrived as an `AttributeError` and was not), and a 200 that is not an
  object is a `ContextWindowError` naming it. `get_model_metadata` keeps its
  documented fallback to defaults on any failure, and so does the lazy
  `context_window` of a `list_models()` result.

- **An Ollama 200 that is not a JSON object is the server's failure** (#617's
  Ollama half, the maintainer's choice to close it). ollama-python reads the
  body with `cls(**body)`, and each streamed line with `part.get(...)`, so a
  JSON array, string, number, boolean or `null` raised `TypeError` or
  `AttributeError` out of `OllamaProvider.chat()` (and out of `chat_stream()`
  for the first line) — `_BUG_TYPES` members, so `PicoAgent` and the
  condenser propagated the server's answer as a bmlib defect. Both now raise
  `ValueError("ollama: the response is not a JSON object (got an array)")`,
  chained to the SDK's exception. The SDK keeps the transport: the raise is
  recognised by the frame it came from (`Client._request` or its stream's
  `inner`, in the module `ollama._client`) and its message, so a `TypeError`
  raised anywhere else, bmlib's included, propagates unchanged. It names the
  JSON type and not the bytes, which the SDK has already discarded (Rust's
  `parse_ollama_response` quotes the body). A later streamed line that is
  not an object was already a `StreamError`. **A refusal the SDK cannot read
  is the `ollama.ResponseError` it was building** (PR #692's review): its
  `ResponseError.__init__` reads the message with `json.loads(error).get(...)`,
  so a 4xx/5xx whose body is JSON but not an object (a proxy's bare
  `"bad gateway"`, `[1]`, `null`), or a streamed `{"error": X}` whose X is not
  text, raised `AttributeError` or `TypeError` from `ollama._types`. It is
  recognised by that frame and rebuilt from the frame's own arguments, so the
  status survives for `http_status()`. **The `ollama` extra now requires
  `ollama>=0.5`**: 0.3 handed bmlib the decoded body unparsed (a
  non-object 200 came back as an empty `LLMResponse`, raising nothing), and
  0.4 has no `think` keyword, so `chat(think=True)` raised `TypeError`. No
  draw has seen any of these bodies. The provider's `embed` and `show` calls
  (#697) and a body nested past the decoder (#698) followed; see their
  entries.

- **ClinicalTrials.gov no longer refuses a `User-Agent` without
  `python-httpx`, and the docs say so** (#606). Re-measured 2026-11-07: bare
  `bmlib/{version}`, `curl`, `python-requests` and a browser string all served
  200 through httpx, curl and the Rust port's client, where on 2026-09-06
  (#194) everything but the token's shape was a 403. The header is unchanged;
  the token is kept as harmless. `_user_agent.py`, the transparency manual
  and `CLAUDE.md` give both dates; the Rust half is in its CHANGELOG.

- **Two words at one position of an OpenAlex abstract are ordered by the
  word, in both languages** (#583). `_reconstruct_abstract` sorted by
  position alone, so a tie kept the index's key order, where Rust (reading
  the index as serde_json's `BTreeMap`, which has no key order to keep)
  sorted by position then word: `{"zeta": [0], "alpha": [0]}` read
  `"zeta alpha"` in Python and `"alpha zeta"` in Rust. Python now sorts the
  `(position, word)` pairs as tuples. A well-formed inverted index holds one
  word per position, so no record should move — an argument, not a
  measurement, since no OpenAlex corpus is committed; the oracle corpus
  gains the tie case (`abstract/tie-at-one-position`).

- **A fence inside a blockquote closes, a backtick in a backtick fence's
  info string opens none, and no unclosed opener costs quadratic time**
  (#548, #549, with the Rust crate). `canonical_from_markdown` stripped `>`
  only outside a fence, so a fence opened inside a quote never closed and
  swallowed the rest of the document (a heading after it lost as structure,
  its text kept). A fence opened under *n* quote markers now has up to *n*
  stripped from each line, and ends at a line carrying fewer, which is then
  read as an ordinary line, as in CommonMark. And a backtick fence's info
  string may not hold a backtick, so a line such as ```` ```code``` here ````
  is read as inline text (here a code span, `code here`) rather than opening
  a fence that swallows everything after it; a tilde fence's still may.
  `strip_inline` rescanned the rest of the text for every emphasis opener
  without a closer, every `[` without a link, every `<` opening a scheme,
  and every backtick run of a new length, so in Python `"(_a " * 20000`
  (80 kB, one paragraph) took about 61 s, `"[" * 15000 + "]"` 5.8 s,
  `"<http://a" * 9000 + " >"` (81 kB) 10.6 s, and backtick runs of every
  length from 1 to 1,399 (981 kB) 44 s. Whether a run closes emphasis depends
  on the run alone, so an opener that finds no closer now marks its delimiter
  and run length as unclosed for the rest of the walk; and a text's
  brackets, balanced parentheses, whitespace, `>` characters and backtick
  runs are indexed once per `strip_inline` call (`_InlineIndex`), so finding
  a link, an autolink's end or a code span's closer costs a few bisects. The
  shapes above take 0.02-0.04 s in Python at 80 kB (0.3 s at 981 kB), and
  milliseconds in Rust; a wall-clock test with a wide margin pins eight of
  them in each language. **The inline rewrite is exact**: 0 differences from
  `main`'s `strip_inline` over 300,000 random strings of markup tokens; and
  of 100,000 random documents built from fence, quote, heading, list, table
  and link lines, every one of the 44,643 that read differently holds a
  quoted fence or a backtick fence with a backtick in its info string
  (scratch fuzzers, not committed).
  `MARKDOWN_VERSION` is 2 (`"markdown-2"`), so a stored Markdown chunk set is
  stale; only those two kinds of document read differently. Not measured
  over a corpus (there is no local Markdown one). Eight new cases in
  `tests/fixtures/canonical_text.json` hold both languages to the rules,
  among them the inputs a mutation sweep found unpinned.

- **`FullTextSourceEntry`'s JSON is a shared contract** (#624, with the Rust
  crate, whose fetched records now hold the typed entry Python's fetchers
  already build). `tests/fixtures/fulltext_source_entry.json` pins
  `from_dict`/`to_dict`: `version` left out when unset or empty, `open_access`
  true by default, an entry without `url`, `format` or `source` refused
  (`KeyError`). No change to the Python library.

- **"Method", "Result", "Discussions" and "Experimental" are section
  headings** (#636, with the Rust crate). The PDF segmenter's pattern table
  named only "Methods", "Results", "Discussion" and "Experimental
  procedures"/"methods", so "2. Method", "3. Result", "5. Discussions",
  "2. Experimental" and "2. Experimental Section" classified as nothing (since
  #628 a numbered one was kept as `OTHER`), and `get_section(METHODS)` and
  `assess_full_text`'s required-section test missed them. They are now
  `SectionSegmenter.VARIANT_PATTERNS`, matched only as the whole heading and
  at 0.7, never searched within a line, by the maintainer's choice over
  measured alternatives. **Measured** over the 1,114 local journal PDFs
  (`~/europepmc_pdf/pdf`, blocks extracted once, segmented with and without):
  added to the main table, the new names' derived partial search moved 88
  papers, making body lines ("… can result in phagocytosis …") and titles
  ("Experimental Results and Discussions", a symposium name) headings; as
  whole headings at 1.0, 36 papers moved and 27 headings were found, none
  lost, but about 11 papers gained a bold table column header ("Genotyping
  method", "Combined result") as a heading, since #628 relaxed the size test
  for an exact name; at 0.7 a heading must pass the full test, and **18
  papers move, 8 headings are found, none is lost**, the 9 parents #636
  names are `METHODS`/`RESULTS`/`DISCUSSION` with their subsections, and one
  column header (PMC9713001's bold "Method") is a false heading that files
  its "3.1.1" under Methods. The cost is about 8 real headings the 1.0 rule
  found, a body-sized "Result" or "Method" set apart only by bold or italic,
  which stays text. 8 canonical texts move, so `PDF_CANONICAL_VERSION` is 7
  (`"pdf-7"`). Rust agrees with Python on the 36 papers carrying a variant
  name (the segmenter oracle run once over their blocks); eleven oracle cases
  hold both languages to the table.

- **A split item's progress counts once** (#673, found while pinning #609's
  progress, with the Rust crate). `ProgressInfo.current_item` added a batch's
  *pieces* while `total_items` counts the level's *items*, so one oversized
  text split into four batches read 0, 1, 2, 3 of 1 (`progress_percent` 300%)
  before `complete` read 1 of 1; an item one of whose pieces was dropped
  while packing counted twice. An item now counts once, when the batch
  holding its last piece is done; one no piece of which reached a batch, at
  once. The shared `tests/fixtures/pico_stop_num_ctx.json`'s progress lines
  gain `items <current_item>/<total_items>`.

- **Rust: a stop ends the map-reduce at the batch it stopped** (#609, found
  by pinning the progress). A batch whose call failed while
  `LlmContextModel`'s stop was set was recorded as a failure and the harness
  went on through every remaining batch (each refused unsent) to `complete`;
  Python's `ProcessingStoppedError` ends the run there. `ContextModel` and
  `IterativeContextProcessor` gain `stop_requested()` (default `false`), and
  such a run now returns `ProcessingResult::failed` with the batch unrecorded
  and no `complete` reported. The agents' outcome is unchanged (`Stopped`).

- **What MuPDF said is kept apart, and a failed read keeps it** (#619, found
  reviewing PR #614, with the Rust crate). A read that repaired a broken xref
  and then failed carried none of MuPDF's messages in Rust (the capture was
  dropped unread) and only logged them in Python; and Python's
  `ConversionResult.warnings` mixed bmlib's notes with MuPDF's, so a caller
  could pull out what the engine said only by position. Now:
  - `PDFExtractionError(kind, message, engine_messages=())` carries what
    MuPDF reported before the failure, the path replaced by "the file";
    pickling keeps it.
  - `ConversionResult.engine_messages` (declared last) holds MuPDF's
    messages, a failed result's included; `warnings` holds bmlib's notes
    only (`Page N: No extractable text`, `Failed to extract metadata: …`).
  - `PDFBlocks(blocks, warnings, metadata_title, engine_messages)`: the
    #599 messages move from `warnings` to `engine_messages`; `warnings` is
    the metadata note alone. **Breaking against `main` since #599** (not
    in a release).
  - `FullTextService`'s "no extractable text" line names the engine's
    message count, or "likely a scan", as Rust's does, instead of the first
    three of bmlib's per-page notes.

  The shared `tests/fixtures/pdf_warnings.json` gives each row
  `engine_messages` and `warnings` apart and gains `failed`: a header with
  no objects (`pdf_warnings_unreadable.pdf`), `unreadable`, with the four
  messages MuPDF gives first, the same on PyMuPDF's MuPDF 1.28.6 and
  `mupdf-sys`'s. `PDF_PINNED` is re-pinned without a version bump: the
  canonical PDF code reads neither list.
- **Ollama's plain-text `404 page not found` is a wrong address, not a
  missing model** (#667, found writing #664's fixture). Ollama answers an
  unknown route (a base URL ending `/v1`, say) with that body, and
  ollama-python falls back to the raw text for a body that is not JSON, so
  `OllamaProvider.context_window` read its "not found" as
  `NoSuchModelError`, telling the user to pull a model when the address was
  wrong. Only a JSON body whose `error` says "not found" is a missing model
  now, Rust's rule; the raw body is read off the `httpx.HTTPStatusError` the
  SDK raises from. The shared `context_window.json` uses the real body and
  gains a missing-model 404 for Ollama; Rust's code, which already read
  both alike, is unchanged.

- **A long paper's failed condensation request is the request's failure**
  (#616, with the Rust crate). `PicoAgent` condenses a text over its budget
  through `context_processor`, which reduced every exception a batch raised
  to a string, so on a long paper a 401, a 404 and an outage all came out as
  `CONDENSATION_FAILED` with no `retryable` or `status` (#659 and #662 reached
  only the agent's own request), and a bmlib defect or a missing Anthropic
  key (the SDK's `TypeError`) as an outage the manual says to retry, where on
  a short paper each propagates. The harness now keeps the exceptions:
  `ProcessingResult.batch_exceptions`, what each failed batch's
  `extract_from_batch()` raised, one per `batch_errors` entry; and
  `ProcessingResult.error`, what a FAILED run failed on (what stopped the
  harness, the failed batch's own exception under `continue_on_error=False`,
  or the last its last level raised), `None` for any other status and for a
  run no exception failed. `LLMChunkProcessor` raises `ModelCallError` (a
  `RuntimeError`, exported from `bmlib.context_processor`) chained to the
  request's exception; a prose reply cut at the output ceiling, and a
  structured reply `chat_json` refused, fail the batch as a plain
  `RuntimeError` instead, its message unchanged. `condense_text` chains its
  `CondensationRefusedError` to the worst cause, never the last merely for
  being last (PR #666's review): a bmlib defect raised anywhere in the run,
  inside the request or out of it, then a request no retry cures, then one a
  retry may. `PicoAgent` reads it as it reads a short paper's: a defect or the
  key error propagates, any other request failure is `REQUEST_FAILED` with
  the request's `retryable` and `status`, the message still naming the
  map-reduce. `CONDENSATION_FAILED` is left to a failed run no request or
  defect caused (a truncated pass, an item too large for its strategy, every
  item skipped), an empty digest and one over the budget. **The last level
  now decides a run's status**: a run whose first level succeeded and whose
  every consolidation batch failed has no result, and is FAILED (`No batch
  produced a result at level 1: …`) where it was PARTIAL with an empty
  result, which hid the consolidation's cause behind "an empty digest". A
  PARTIAL run is otherwise unchanged: its note names the causes (#658). The Cochrane assessor still returns `None` for any
  refusal. The shared `tests/fixtures/pico_stop_num_ctx.json` gains
  `status_from_request`, `malformed_from_request` and six cases (every
  condensation request refused with 401 or 404, answered 503, failing in
  transport or answered with a body that is not JSON, and a 401 followed by
  transport faults, which the worst cause decides); thirteen mutants,
  Python and Rust, plus one for the re-raise, each killed.

- **A PICO request failure says whether a retry may cure it** (#659, with the
  Rust crate, left by #646's fix). `PicoError` gains `retryable`: `True` for a
  `REQUEST_FAILED` whose cause carries no HTTP status (a connection failure, a
  timeout) or a status a retry may cure (the condenser's `_RETRIED_STATUSES`:
  408, 429, 500, 502, 503, 504, 529), `False` for a 401, a 404, any other
  refusal, a `ValueError` from the request (an unreadable 200), and every
  other kind. Until now `REQUEST_FAILED` read as "retrying may help" for a bad
  key or a missing model too, so a caller retrying it with backoff waited out
  a failure certain from the first request. The kind is unchanged.
  `PicoError(kind, message, retryable=False)`; pickling keeps it. The shared
  `tests/fixtures/pico_stop_num_ctx.json` gains six cases on a PICO request
  (401, 404, 503, 429, a transport fault, a body that is not JSON) and
  `expected.retryable`.

- **A failed condensation batch's cause reaches the caller** (#658, found in
  PR #657's review; #576, found in PR #575's). A batch that failed (a 401, a
  404, a malformed reply, retries run out) was logged at ERROR and its error
  kept on the intermediate `ExtractionResult`, but a PARTIAL run's note said
  only that the digest "may be incomplete", and a FAILED run's
  `error_message` only `"No batch produced a result: 8 failed, 0 items
  skipped"`, so a caller could not tell a bad key from an outage.
  `ProcessingResult` gains **`batch_errors`**, one message per entry of
  `failed_batches`, and the new **`summarise_batch_errors`** names each
  distinct cause once with its count, in first-seen order (the maintainer's
  choice over quoting only the first): `"2 batches failed: … 401; 1 batch
  failed: … timeout"`. A FAILED run's `error_message` now ends with it in
  parentheses, and so does the note `condense_text` writes, which `PicoAgent`
  and `CochraneAssessor` carry onto their results (`"… may be incomplete (1
  batch failed: LLM extraction failed: refused (status code: 401))."`). A run
  that only skipped oversized items keeps its old wording. With
  `use_structured_output`, a batch's message no longer carries `chat_json`'s
  `for context extraction (level L, batch N)`, which made every batch's cause
  distinct, so nothing was ever summarised once; Rust's never carried it, and
  the batch is still named in `failed_batches` and the ERROR line (PR #660's
  review). Both languages;
  `pico_stop_num_ctx.json`'s cases now assert the note (`expected.note`), and
  a mutant dropping the cause fails four Python cases and the Rust runner.
  Rust still writes no log line where a batch fails: the crate logs nothing
  anywhere.

- **`canonical_from_html` refuses a page longer than `HTML_MAX_CHARS`
  (2,000,000 code points) unparsed** (#654, found in PR #653's review), with
  the new **`HtmlPageTooLargeError`** (a `ValueError`; `length` in code
  points; it pickles); Rust's `HtmlError::TooLarge`. The deadline below is
  read between chunks, and one chunk's time grows with the depth open before
  it, which a page can build one element per three code points (`<i>`, or an
  unknown `<x>`), so a large page ran far past the budget: `<i>` nested to the
  page's length and then a chunk of `<hr>` (four characters, each closing a
  `<p>` it looks for down the whole stack) took about 8 s per million code points in Python
  (25 s at 4 million) and about 16 s in Rust (95 s at 4 million, never
  refused), five times the issue's `<span>`/`<div>` figure. The cap is the
  slower language's: at 2 million a page is converted or refused within about
  twice `HTML_PARSE_SECONDS` in Rust (41 s and 60 s measured) and that chunk
  takes about 16 s in Python. A size cap, by the maintainer's decision, over
  smaller chunks, a process per page or a depth rule. **How many real pages
  are longer is unmeasured** (no HTML page larger than 200 KB was on this
  machine); a page saved with its images inline as `data:` URIs can be, and
  the 20 MB article-shaped page #563 measured is now refused (#656 weighs
  capping tags rather than length). The shared
  contract holds the cap (`html_parse.max_code_points`).
- **`canonical_from_html` refuses a page it cannot parse in time** (#563,
  filed by StudyAnalyzer). html5ever's parse is quadratic in nesting depth
  (`<div>` nested 40,000 deep, 429 KB, took 2.6 s; a 5 MB page nested that way
  about 5 minutes), so no size cap that admits an article-sized page, the
  remedy PR #559 asked callers for, bounds it.
  The page is now fed to the parser `HTML_PARSE_CHUNK` (16,384) code points at
  a time, and one still being parsed after `HTML_PARSE_SECONDS` (30) raises the
  new **`HtmlParseTimeoutError`** (a `ValueError`; `parsed` and `length` in
  code points). A page shaped like an article converts in a fraction of that
  (20 MB with 15 MB of `data:` image: 0.25 s). A time budget rather than a
  depth count, by the maintainer's decision: markupever exposes neither
  html5ever's tokenizer nor the tree while it is built, so a depth count would
  be a model of the tree builder that a page crafted against it gets past,
  where a deadline is checked whatever makes the parse slow. It is checked
  between chunks, and one chunk's time is bounded by a page-length cap (#654,
  the entry above). The clock is wall time, so a loaded machine can refuse a
  page an idle one accepts. html5ever discards a byte-order mark at the start
  of every chunk it is fed, so bmlib now drops the page's leading one itself
  and keeps the rest, which a one-piece parse keeps too. A page that parses
  converts exactly as before (`HTML_CANONICAL_VERSION` stays 1); the shared
  contract holds both constants. `HtmlParseTimeoutError` pickles.
- **`find_passage` rejects a near-verbatim match that changes a number, a
  negation or a direction** (#632, filed by StudyAnalyzer). A one-character
  edit scores about `1 − 1/L`, so no `min_similarity` told a benign copy from
  a harmful one: in the issue's 222-character results sentence a hazard ratio
  of 0.64 copied as 0.61 scored 0.9955 and a dropped "the" 0.9909 (the
  issue's figures; the 214-character sentence the tests use gives 0.995 and
  0.991), and at
  bmlibrarian's 0.95 a changed number, an added "not" or "increased" for
  "decreased" was accepted in any sentence over about 40 characters. A fuzzy
  match whose best window reaches the threshold is now cut into words,
  numbers and symbols (a number keeps its sign and decimal point but not a
  comma, so `refs 3,4` and `refs 3, 4` read alike; Lancet's `0·64` reads as
  `0.64`, `10mg` as `10 mg`), aligned with the quote's tokens
  by `SequenceMatcher`, and **rejected** when a token left unmatched on either
  side holds a digit, negates (`NEGATION_WORDS`, a word ending `n't`, `≠`, or
  the other side's word behind one of `NEGATING_PREFIXES`: `ineffective` for
  `effective`, which the fuzzy search accepted at 0.954), or states a
  direction or comparison (`DIRECTION_WORDS`, `<`, `≥`, …). A bracketed
  citation marker the quote leaves out whole (`[12]`, `[3, 4]`, `[5-7]`, as
  canonical JATS text prints a body citation) is not tested; a changed one
  still is. The new
  **`PassageMatch.contradiction`** (`PassageContradiction`: `number`,
  `negation`, `direction`, checked in that order) says which; the match keeps
  the window's similarity and no span, so **a similarity at or above the
  threshold no longer implies `matched`**; read `matched`.
  `PassageContradiction` is exported from `bmlib.citations`. The lists are public and versioned by
  **`CONTRADICTION_RULES_VERSION`** (1), which a test pins to a digest of
  the guard's code and data. Only the best window is checked, and
  an exact match never. **What moves**: a quote `PicoAgent` used to verify by
  such a window is now rejected, and since #647 (same release) it is kept
  in `quotes_contradicted` with its reason, a part with no citation then
  reading `CONTRADICTED`. Three hand-written contract
  cases had pinned harmful accepts (`effective` for `ineffective`, `=` for `≠`
  twice) and now expect the rejection; of the oracle's 144 fuzzy-accepted
  cases, 56 are rejected (50 synthetic random edits and 6 hand-written: the
  five #527 cut cases and `=` against `≠`), each touching a digit or a
  guarded word, so a direction rather than a rate. The guard errs towards
  rejecting (a misspelt guarded word, a tense change, `didn't` for `did not`,
  `trial` against `atrial`) and does not see a reordering or a word outside
  its lists; `docs/DECISIONS.md` has the choices. Rust has the same guard,
  word for word (`bmlib::citations::PassageContradiction`), held by the shared
  fixture, 25 new contract cases and the oracle, which now also compares the
  tokens (40 cases) and the word lists; its crate-private `SequenceMatcher` is
  generic over the element type for the token alignment.

- **An unnamed numbered parent keeps its subsections** (#628, part; the
  maintainer's rule, 2026-11-02). A numbered top-level heading that names no
  section ("2 Characteristics of hypoxia") was dropped, and every subsection
  numbered from it went with it, or was filed under whatever unnumbered
  heading came earlier (an *Abstract*, a *References*, which contradict no
  number). It is now **kept as the new `SectionType.OTHER`** when the next
  heading found numbers from it, and its unnamed subsections take `OTHER` from
  it (Rust `SectionType::Other`, wire name `"other"`). It is not kept if
  another heading is found first (a line dropped as text does not end the
  hold), if it is unnumbered, or if it repeats the number of the outermost
  heading still open: a figure's "2θ degrees" axis label, read as
  "2 Theta degrees" under "2. Results", took that paper's "2.4." and "2.5." in
  the first cut. **Measured** over the 1,114 local journal PDFs
  (`~/europepmc_pdf/pdf`, one `extract_blocks` pass, segmented with and
  without the change): 49 papers move, and so do their 49 canonical texts —
  47 in their `text`, and 2 (PMC10289001, PMC10811000) in their sections'
  heading spans alone, the parent's heading having been printed as a
  paragraph of the section before; 96 parents kept, every one read by hand
  and a real section heading, and every one judged against a top-level open
  heading; 326 subsections found that were lost; **no heading lost**; and 50
  subsections move out from under a wrong Abstract (33), Introduction (6),
  References (6) or Acknowledgments (5) heading. PMC9798000's "2" and "3" now
  hold their 2.1-2.4 and 3.1-3.3.3. 9 of the parents are a name the patterns
  miss ("2. Method", "3. Result", "5. Discussions", "2. Experimental"), filed
  as #636. Rust agrees with Python on all 1,114 papers' blocks (the segmenter
  oracle test run once over them). `OTHER` prints its heading in the
  canonical text, as `FRONT_MATTER` and `UNKNOWN` do not, which is why it is
  a member of its own; its confidence is 0.0, what `match_section_type` gives
  it, and an unnamed subsection's too (a named one keeps its own). Thirteen
  new segmenter oracle cases and a canonical-text contract case hold both
  languages to it; one existing case, renamed
  `an_unnamed_parent_keeps_a_subsection_methods_does_not_number`, now keeps
  its bold "3." as `OTHER` over its italic "3.1.". Each clause of the rule,
  and each of the eight mutants PR #637's review found surviving, is
  mutation-killed in Python; the Rust port is held to the same outputs by the
  oracle cases, not mutated. **`PDF_CANONICAL_VERSION` is 6** although pdf-5
  is unreleased, unlike #629-#631, by the maintainer's choice: a downstream
  pinned to an unreleased commit since #627 may hold pdf-5 texts, and a text
  whose `text` did not move (two papers above) is told stale only by its
  version — `bmlib.embed.store` compares the converter version as well as the
  text's digest. The JATS canonical and renderer digests are re-pinned
  without a bump, an enum member moving neither.

- **An `Ita` suffix is read as italic** (#628, part). `_named_italic` (Rust
  `named_italic`) now reads a name ending in `Ita` after a lower-case letter
  or a hyphen as italic, as it reads `It` and `IT`. MuPDF flags every `Ita`
  face found in the 1,114 local PDFs italic except `MetaSerifOT-BookIta`.
  **Measured** over the same PDFs and the same extraction, with and without
  the clause: that face is the dominant font of 17 lines in one PDF
  (PMC10017001), all italic book titles in its 7 pt reference list, which now
  read as italic. **No paper segments differently**, and that PDF's canonical
  text is unchanged, so #628's guess that the face set a heading was wrong.
  Held by four new `pdf_text` oracle cases (`MetaSerifOT-BookIta`,
  `ITCGaramondStd-LtIta`, and `ArialKIta` and a bare `Ita`, which stay
  upright); the clause is mutation-killed in both languages. The
  flag-and-name oracle case now uses `ZapfHumanist601BT-Demi`, since its old
  face's name now gives the italic as well as the bold.
  `PDF_CANONICAL_VERSION` stays 5 (unreleased); its digest is re-pinned.

- **A face named bold or italic is read as one** (#628, part). MuPDF flags a
  span bold or italic from the font's own data, and leaves some faces
  unflagged that their names call bold or italic — Advent 3B2's
  `AdvOT….B`, `.I` and `.BI` (Elsevier among others; a `.B` or `.BI` face in
  223 of the 1,114 PDFs below, a `.I` or `.BI` one in 203), the `Heavy`, `Black`, `Extrabold` and `Demi`
  weights, and an italic suffix run into the family name (`MinionProIt`,
  `GulliverIT`) — so a heading set in one at the body size was body text, and
  a paper whose every heading was set that way collapsed into one *Full Text*
  section. `TextBlock.is_bold` is now the dominant span's flag **or** a name
  containing `bold`, `black` or `heavy` (any case, so `Semibold` too) or
  `Demi` but not `DemiLight` (a weight lighter than regular, in Noto Sans
  CJK, which no corpus PDF uses), or ending in `.B` or `.BI`; `is_italic` the flag or a name containing `italic`, ending in
  `.I` or `.BI`, or ending in `It`/`IT` after a lower-case letter or a hyphen.
  Each word was kept only if it adds a face the flags miss: `Bd`, `Ital` and
  `Oblique` match only faces MuPDF already flags and were left out, and
  `Medium` and `Semi` alone (`MyriadPro-SemiCn` is semi-condensed) are not
  bold. (An `Ita` suffix is read too since the entry above.) Python and
  Rust alike (`_named_bold`/`_named_italic`, Rust's
  `named_bold`/`named_italic`), held by twenty-five new `pdf_text` oracle
  cases and by the shared `pdf_extraction` fixture,
  which gains a "Discussion" heading at body size in `AdvOTtest.B` (lost
  without the rule) and an italic run in `AdvOTtest.I`; every clause is
  mutation-killed in both languages. **Measured** over the same 1,114 local
  Europe PMC PDFs, segmented from one extraction with and without the rule:
  **44 papers move, 320 heading lines gained and 30 lost**. Read by hand, 250
  gained are genuine headings, 29 the *Front Matter* section a paper opens
  once it has headings, 39 Hindawi headings run in with their paragraph's
  first words (as a flagged bold one already is; #628's run-in item), and 2
  bold table header cells ("Results", on two pages of PMC9798000); every one lost is a paper's lone
  *Full Text* placeholder. None of the 9 papers whose body face the name
  calls bold (`ZapfHumanist601BT-Demi`, `AdvTT4fa15320.B`) segments
  differently. `PDF_CANONICAL_VERSION` stays 5 (unreleased); its digest is
  re-pinned.

- **A line set in a paper's own heading face counts as bold** (#628, part).
  MuPDF flags a line bold or italic only when its font says so, and some
  journals set their headings in a face of their own that says neither —
  Frontiers' numbered subsections at about the body size, for one — so a
  numbered subsection ("3.2.2.1 Manganese", 9 pt over a 9 pt body) missed
  the 1.2× ratio and was body text. The segmenter now learns each
  paper's heading faces: the faces of the lines that are headings and name a
  section exactly, less the body's own face (the one holding the most
  characters, the first seen on a tie) and a face with no name. A line in
  one of them is held to the bold rules: a numbered line at the heading
  floor or over (the smaller of `min_heading_size` and the body size) is a
  heading, an exact section name down to 0.9 of the body size; a partial
  match still is not. Python and Rust alike, held by ten new
  `segment_document` oracle cases (every guard has its own, mutation-checked
  in both languages) and six unit tests; no existing case moved. A line of
  prose opening with a quantity numbered like a subsection reads as one in a
  heading face as it does in bold (#623's second item, now reachable through
  a face too; none in the corpus below). **Measured** over the same 1,114 local
  Europe PMC PDFs, segmented from one extraction with `main`'s rule and this
  one: 36 papers move, **177 headings are found and none lost**, every one
  read by hand and every one genuine (109 numbered subsections, 68 exact
  names such as "REFERENCES" or "AUTHOR CONTRIBUTIONS" set in the heading
  face at the body size). Two variants were refused: any line in the face
  down to 0.9 of the body found 2 more genuine headings but also took four
  axis labels ("1.0 IU/ml") and three run-in lines, and the same with a
  body-size floor lost 9 genuine headings ("SUMMARY", "Abstract") the rule
  kept finds. Only 17 of the
  177 were found before #627, so most of #628's losses remain, each with a
  cause of its own (see #628). `PDF_CANONICAL_VERSION` stays 5, pdf-5 being
  unreleased; its digest is re-pinned.

- **A long table set small no longer makes every body line a heading**
  (found smoke-testing hherb/StudyAnalyzer with an MDPI review). The body
  size the heading and title rules measure against was the median over
  *lines*; the paper's lines at ~7 pt, mostly its five-page table with one
  short cell per line, were 1,294 holding 7,877 characters, against the
  body's 523 lines and 38,300 characters at ~10 pt, so the "body" was 7 pt,
  every 10 pt body line was heading-sized, and each holding "Background:",
  "Methods:" or "Results:" became a heading. The median now counts each line
  by its characters (`median_font_size` / `_median_font_size`), an exact half
  split averages the sizes either side (so lines of one length give the old
  median), and a line with no text does not count. On that paper the body
  now measures 9.87 pt and its 31 headings are found. `PDF_CANONICAL_VERSION`
  is 5 (`"pdf-5"`). Python and Rust alike, held by the segmenter oracle
  (eight new `median_font_size` cases, among them non-ASCII text, an unsorted
  list and a fractional half; two `segment_document` cases, small table lines
  that made a body line a heading and a fallback spanning two pages; four
  `segment_document` cases where each
  16 pt heading sat over one 12 pt line now find them; two whose body was a
  placeholder shorter than their headings got a line of body text).
  **Measured** over 1,114 Europe PMC journal PDFs held locally (no list is
  committed), segmented with both medians from the same lines: 90 move.
  About 550 body lines in 60 papers are no longer headings, but about 210
  real headings in some 50 are lost, set only slightly larger than the now
  accurate body size (Cell's 8.97 pt over 8 pt, 1.12×) or bold and slightly
  smaller (9.5 pt under 10 pt), so they miss the 1.2× ratio or the floor the
  heading rules were tuned to with the line median (#628). Neither a 1.1
  ratio nor a lower floor fixed that cleanly, so **a line naming a section
  exactly** ("Results", "INTRODUCTION", "2. Methods") is now a heading at
  any size over the body, or bold or italic down to 0.9 of it; a partial
  match still needs the ratio and the floor. Against the line median and
  the old rules, the two changes move 195 papers: about 550 body-line
  headings go, 482 headings are found that were not, most a plain
  "Methods" or "References" just over the body (30 of 30 sampled are
  genuine), and 181 are lost, about half of a sample genuinely headings —
  mostly a numbered subsection set at body size, which #628 keeps open.
  Title extraction does not use the heading rule, and the real-PDF
  extraction fixture did not move; the oracle case `is_potential_header/heading-sized` (an unbolded "Methods",
  14 pt over 12 pt) now reads `true`, as its name always said.

- **A PDF set the way Elsevier sets it segments** (found smoke-testing
  hherb/StudyAnalyzer with a *Life Sciences* paper). Its headings are 8 pt
  bold in an 8 pt body, under the segmenter's 10 pt floor, so no heading was
  found and the paper read as one "Full Text" block. The floor is now capped at
  the body's median size. Numbered headings (`"2.1."`, the first part not
  starting with 0, so `"0.5 mM"` is not one) nest as subsections at their
  number's depth, an unnamed one taking its parent's type unless the parent's
  own number does not open its number; italic as well as bold sets a
  body-sized heading apart; a heading may wrap over three lines, a line whose
  first word would have fitted on the line above not being a wrap; a
  body-sized one must match exactly or be numbered, so a bold credit line is
  not Methods. A first-line indent starts a paragraph, the only paragraph
  signal in a journal set without space between paragraphs, where the line
  above ends short of the margin, so a reference list's hanging indent does
  not. Accents TeX draws as glyphs of their own over their letters
  (`"Nicol´as"`) are joined to them (`join_spacing_accents()`, which takes
  each character's box, so the blocks are read with `get_text("rawdict")`); a
  `´` typed as an apostrophe (`"Alzheimer´s"`) is kept. The pattern
  `"CRediT authorship contribution statement"` is recognised (it matched only
  partially, at 0.7). `Section.to_markdown()` renders every level of
  subsections, not only the first. `PDF_CANONICAL_VERSION` is 4 (`"pdf-4"`).
  Python and Rust alike, held by the oracle corpora, and by the extraction
  contract's PDF for the title, the accents (one typed as an apostrophe), the
  wrapped numbered heading and the indent.

- **The Rust port reads the Retraction Watch export in linear time, and
  names a skipped row's last line as Python does.** `csv::Reader` recounted
  the newlines from the start of the file for every record, so the parse was
  quadratic: building a `RetractionIndex` from the 68 MB export of 2026-11-01
  took 849 s, and the iPhone app never stored one. It counts on from the last
  record now. The count also stopped short of the record's real end (the
  record's field bytes carry no commas, quotes or terminator), so a row whose
  embedded newline sat in a late field (`Notes`) was reported a line early,
  where Python's `line_num` names the line it ended on; it counts to the
  reader's position after the record now.

- **An OpenAI-compatible server's error-shaped 200 is a `ValueError` naming
  what arrived** (#617, found in PR #615's review). `chat()` read
  `response.choices[0]` unguarded, so a 200 with `choices: []` (a content
  filter), `choices: null` beside an `error` object (OpenRouter's shape for an
  upstream failure), a body that is not JSON (the openai SDK then hands back the
  text) or a JSON array raised `IndexError`, `TypeError` or `AttributeError` —
  each a `_BUG_TYPES` member, so since #573 `PicoAgent` propagated the server's
  failure as a bmlib defect instead of `REQUEST_FAILED`. It now raises
  `ValueError("<provider>: no choices in the response (server said: …)")`,
  quoting the server's own `error.message` (as Rust's `parse_openai_response`
  does) or a bare-string `error`, and otherwise `(body: …)`, the body's first
  200 characters (as Rust's `http_error` quotes a non-2xx body). The other
  fields of a 200 that does carry a choice are read as Rust reads them, where
  a wrong-typed one raised the same way: a `usage` that is not token counts is
  0, `content` that is not text is `""` (a number reached `json.loads` under
  `json_mode`), a `tool_calls` that is not a list is none, a tool call naming
  no function is dropped, and a non-text call `id` or `finish_reason` is `""`
  or `None`. A choice with no `message`, or with content that is not text,
  reads as empty content, as in Rust, and logs a WARNING naming the provider
  and `finish_reason`. Applies to OpenAI, DeepSeek, Mistral, Gemini and
  any `OpenAICompatibleProvider`. Ollama's half followed, recognised by the
  SDK frame that raised it (the entry above).

- **An integer `sample_size` in a PICO extraction reply is kept** (#578).
  `"sample_size": 150` is the natural answer to the prompt's *"the number of
  participants"*, and was read as unstated, logged only at DEBUG; it is now
  `"150"`. A float or a `bool` is still unstated, since Python's
  `str(150.0)` is `"150.0"` where Rust's is `"150"`. Python and Rust alike.
- **A blank PICO part `description` is asked for again** (#578), as a missing
  or non-text one is: it was accepted and shown as an empty part. Python and
  Rust alike; the oracle corpus carries both cases.
- **`chat_json(max_retries=0)` makes one attempt** (#574). It made no
  request and raised `ChatJsonUnparseableError("Failed after 0 attempts:
  None")`, naming a cause that never happened. Fewer than one attempt is now
  one, which is Rust's `max_retries.max(1)`, so the two languages agree; a
  negative value is clamped the same way. Nothing in bmlib passes `0`.
- **A structured extraction whose `extracted_content` is not text is no
  content** (#570). `LLMChunkProcessor` read the field through `str()`, so a
  `null` was stored as the four-character text `"None"` at the model's own
  confidence, and an object or a list as its Python `repr`, and that text fed
  consolidation and the next level as if the model had written it. An absent
  or non-string value now reads as `""`, at confidence 0.0 and with no
  findings, logged at WARNING naming the batch; an empty extraction was
  already dropped before consolidation (`is_valid`), so the batch contributes
  nothing. An absent key used to give `""` at the model's confidence and no
  line, and now warns too. The Rust port had the same defect, storing a JSON
  `null` as the text `"null"`, and is fixed alike (it logs nothing, as the
  crate logs nothing anywhere).

## [0.12.0] — 2026-10-31

**The StudyAnalyzer release: the pieces an evidence-appraisal app needs to
read one paper closely, in Python and in the Rust port alike.**
`bmlib.fulltext.canonical` makes one canonical text per paper — one string,
every piece a code-point span — from JATS, Markdown, plain text, a segmented
PDF or an HTML page (the new `html` extra), and cuts it into sentence-aware
retrieval chunks; `assess_full_text` says whether it looks like a whole
paper. `bmlib.embed` embeds those chunks in process with
snowflake-arctic-embed-l-v2.0 from pinned, verified GGUF files (the new
`embed` extra, deliberately outside `all`) and stores and searches them per
paper, refusing a set embedded by another model or recipe. `find_passage`
locates an LLM's near-verbatim quote in its source and returns the source's
own span, which is what `PicoAgent` uses to keep only verified quotes.
`lookup_record` fetches one paper's record by PMID, DOI, PMC ID or PPR;
`retraction_status` gives one four-state verdict from the Retraction Watch
export, Crossref and PubMed, and `import_retraction_watch_export` replaces the
stored notices with one export, refusing a truncated download. The LLM layer
gains streamed chat and context windows, and condensation takes any prompts.

**PDFs got a pass of their own.** A failed extraction says whose fault it is
(#598) and can be cancelled or given a deadline (#600); the segmenter sets
running heads, footers and page numbers aside (#591); a line-end soft hyphen
joins its word (#590); a PDF download that failed says why (#594).

**This is a minor bump because public APIs break**; every break is gathered
under *Changed — breaking* below, and the argument stays in the entries under
*Added*, *Changed* and *Fixed*. The Rust crate is released beside it as
**0.3.0**, from the same merge commit; its notes are in
`rust/bmlib/CHANGELOG.md`.

**The data answer, which the number cannot give:**

- **Cached full text re-renders by itself.** `RENDERER_VERSION` is 7 (3 in
  0.11.0: #497, #514, #516, #518), so bmlib's own cache re-fetches every HTML
  or abstract entry at its next lookup. A downstream that stored the HTML
  itself, or calls `JATSParser` directly, should re-fetch or re-parse.
- **A stored PDF canonical text is stale**: `PDF_CANONICAL_VERSION` is 3
  (#590, #591). Nothing stored in 0.11.0 carries one, the module being new.
- **An OpenAlex sync now stores `pmcid`** where it stored nothing, and a
  record with one wrong-typed field is stored without that field rather than
  failing its day.
- **Re-import the Retraction Watch export** to store a notice's own PMID
  without leading zeros (#523).
- **`extract_study_type` moves** for 421 of 5,954 sampled abstracts (#453),
  for a caller that stores extractor output.
- **`ensure_schema()` is unchanged.** `bmlib.embed.store` creates its own two
  tables (`embedded_chunk_sets`, `embedded_chunks`) when first used.

### Changed — breaking

Each entry names what a caller sees change; the argument is in the entry
cited.

**`fulltext`**

- **A PDF extraction error's message moves** (#598): no path, and *"the PDF
  could not be read: …"* or *"the PDF engine failed: …"* in place of the old
  strings. `ConversionResult` gains `error_kind` (declared last) and
  `extract_blocks()` raises `PDFExtractionError`, a `ValueError` subclass, so
  an `except ValueError` still catches it. **An engine fault on one page now
  fails the whole conversion** where it cost that page alone.
- **A caller's `html` source no longer ends `FullTextService`'s chain**
  (#579): every tier that can fetch text runs first, so the call may return
  full text, and make those requests, where it returned a link.
- **Segmented PDF sections no longer carry page furniture** (#591), so
  section content moves wherever a page broke.
- **Tier 1d fetches Europe PMC's own PDF alone** (#494): `pdf_url` and
  `source` move where another site's PDF was listed first, and a call with no
  DOI may now make an Unpaywall request by the search hit's DOI.
- **An unusable cache `identifier` given alone raises `"No identifiers
  provided"`** (#485), where a blank one was a real key shared by every call
  spelling it.

**`llm`**

- **The `anthropic` extra requires `anthropic>=0.41`** (was `>=0.30`), the
  first release with `models.retrieve`.

**`context_processor`**

- **A map or reduce reply cut at `max_tokens` fails its batch** rather than
  being kept as a whole extraction, so such a run is `partial` or failed
  where it reported `completed`.

**`publications`**

- **The OpenAlex normaliser reads every field type-checked**: an empty
  `publication_date` is `None` and an `is_oa` that is not a JSON boolean is
  `False` (`bool("no")` was `True`).
- **`lookup_retractions()` raises `ValueError` for a PMID that is not
  digits** (#504), where it returned `[]`, which read as not retracted.

**`quality`**

- **`extract_study_type` reads a review by how it searched** (#453).
- **A Tier 3 result naming no study design no longer replaces a conclusive
  Tier 1** (#489), which moves stored values and `min_tier` filter results.

**Rust crate** (0.3.0, published beside this; see its CHANGELOG): `PdfTextExtractor`
returns `PdfError` and gains `_within` methods taking a `PdfLimit` (#598,
#600); `ChatRequest` gains `num_ctx`, `Protocol` an `Ollama` variant,
`ProtocolError` a `Malformed` variant, and `parse_response` takes the
request's messages; the `ollama` provider speaks `/api/chat`; `ChatError` is
`#[non_exhaustive]`; `FullTextResult` gains `pdf_download_failure` (#594);
`sync()` returns `SyncReport` rather than `SyncOutcome`; `quality::next_tier`
takes `deep_attempted` (#489).

### Added
- **A PDF extraction can be cancelled or bounded in time** (#600, found
  reviewing hherb/StudyAnalyzer#21). `PyMuPDFConverter.convert()` and
  `extract_blocks()` take `limit=PDFLimit(cancel=threading.Event,
  deadline=time.monotonic() + seconds)`, checked before each page; a reached
  limit is `PDFErrorKind.CANCELLED` or `TIMED_OUT` (a failed result, logged at
  INFO, or a raised `PDFExtractionError`), never a partial result. PyMuPDF's
  `get_text()` takes no MuPDF cookie, so a single long page runs to its end in
  Python; Rust's `PdfLimit` stops a page mid-run. The default stops never, so
  nothing moves for a caller passing none. A `PDFLimit` that could not work is
  refused when built: a `nan` or infinite deadline, a `time.time()` reading
  (decades past `time.monotonic()`), and a `cancel` that is not an `Event`.

- **A PDF-extraction contract from a PDF's bytes** (#590).
  `tests/fixtures/pdf_extraction.pdf`, written byte for byte by
  `scripts/make_pdf_extraction_fixture.py` (two pages; unembedded Helvetica,
  Helvetica-Bold and Times-Italic; two words broken at a soft hyphen through an
  `/Encoding` `/Differences` entry; a hard line-end hyphen), and
  `pdf_extraction.json`, the blocks PyMuPDF reads from it and the canonical
  text the segmenter and `canonical_from_segmented` make of them. Python's
  `tests/test_pdf_extraction_contract.py` and Rust's
  `pdf_extraction_contract.rs` both assert it, geometry within 0.01 pt since
  the two MuPDF builds are different releases; the existing contract starts
  at the `SegmentedDocument`, so nothing held the two extractions together
  before.

- **A paper's chunks, stored and searched** (StudyAnalyzer phase 1, item 8;
  spec `docs/superpowers/specs/2026-10-30-vector-store-design.md`, plan beside
  it). `bmlib.embed.store` (Rust: `bmlib::embed::store`) keeps one paper's
  chunks and their embeddings in a `bmlib.db` connection, SQLite or PostgreSQL
  (the maintainer's choice), and searches them by brute-force cosine (the
  maintainer's choice over sqlite-vec: one paper is ~50–150 chunks — an estimate,
  not measured — sqlite-vec's
  `vec0` is itself a flat scan, and it is a pre-1.0 native extension iOS and the
  App Store sandbox cannot load at run time). `index_paper` chunks, embeds and
  stores in one call (the maintainer's choice over three calls in the app),
  embedding before the write transaction opens so a failure or a cancel leaves
  the old set; `search` embeds the question and returns `ChunkHit`s, best first,
  ties to the lower chunk index. **A set is labelled with how it was made** —
  model file sha256, a new `EMBEDDING_RECIPE_VERSION`, `CHUNKER_VERSION`, the
  converter version and the text's sha256 — and a set whose label is not the
  current one is refused (`StaleChunkSetError` naming every differing field;
  the maintainer's choice over searching it anyway), since a question embedded
  by another model ranks meaninglessly and raises nothing. Vectors are stored as
  256 little-endian binary32 values (sqlite-vec's layout) and scored as binary64
  sums left to right, so both languages agree bit for bit, held by
  `tests/fixtures/vector_store.json` (`scripts/make_vector_store_fixture.py`).
  **`Embedder.from_model(model, path)`** (Rust `Embedder::load_model`) carries
  the model's identity without re-hashing the file (the maintainer's choice);
  `Embedder(path)` is unchanged and its embedder is refused by the store. The
  Rust crate's `sha2` is no longer optional. Mutation-checked in both languages:
  one gap found (Rust's length check), closed by two fixture cases. **The final
  review's fixes**: `search` reads the label and the rows in one statement (read
  apart, a re-index by another process between the two had another model's
  vectors scored as this one's, with the chunk count agreeing), and the
  question's vector is held to the stored vectors' rules (`VectorError`; Rust
  had scored a wrong-length query on a prefix). **PR #586's review**: a stored
  vector is refused unless it is a blob (Python had read SQLite's INTEGER 1024
  as 1,024 zero bytes and scored it) of unit length (one bad exponent ranked its
  chunk first at ~1e28), in both languages; a corrupt chunk count is compared by
  length before an index list is built (10^12 had exhausted memory);
  `from_model` / `load_model` refuse a file that is not `model.size` bytes
  before loading it (the F16 file loaded as Q8_0 had stored F16 vectors under
  Q8_0's sha256, and every later search passed the label — the live tests
  themselves claimed F16 for whichever file `BMLIB_EMBED_MODEL` named, and now
  take the pinned file by name), and Python's
  `Embedder.model` is read-only; `index_paper` checks the transaction mode
  before embedding (it was refused only after every chunk was embedded);
  `NotIndexedError` carries `key` as Rust does, and both custom-pickled errors
  keep their notes.
- **One paper's record by identifier** (StudyAnalyzer phase 1, item 5; spec
  `docs/superpowers/specs/2026-10-30-record-lookup-design.md`, plan beside it).
  `bmlib.publications.lookup_record()` (Rust:
  `bmlib::publications::lookup::lookup_record`) takes any of a PMID, a DOI, a
  PMC ID and a Europe PMC preprint accession (`PPR` + digits) and returns the
  paper's `FetchedRecord`, built for `FullTextService.fetch_fulltext`: getting
  as much full text as possible was the maintainer's first requirement, so
  every identifier and open-access location the record misses is a tier of the
  chain that never runs. **PubMed first** (one efetch, the matching
  `<PubmedArticle>` only, #474's rule), **OpenAlex always** (by the first of
  PMID, PMC ID, DOI — measured 2026-10-30 to answer `pmid:`, `pmcid:` and
  `doi:` alike and an unknown id with a plain 404), adding only identifiers and
  open-access locations where PubMed has the paper, and **Europe PMC for a
  `PPR` accession**, which neither other source knows; a preprint Europe PMC
  holds gains an `xml` source for its `fullTextXML`, the only route
  `FullTextService` has to it. **A preprint OpenAlex merged with its journal
  version** (bioRxiv's `10.1101/2020.03.22.002386` carries the Nature paper's
  PMID and PMC ID) returns the preprint's own record, the journal version's
  identifiers in `RecordLookup.published_version` and never in the record (the
  maintainer's choice), and a DOI or PPR lookup PubMed did not confirm carries
  neither OpenAlex's PMID nor its PMC ID, so an outage cannot decide which
  version the record names. Each source reports one of seven outcomes —
  `found`, `not_found`, `request_failed`, `unreadable`, `other_record`,
  `book_record`, `not_asked` — so an outage never reads as "no such paper", and
  one source failing still returns the others' record. Identifiers are checked
  before any request (`ValueError` naming the argument); nothing is retried.
  Python and Rust are held together by `tests/fixtures/record_lookup.json` (60
  cases, every outcome at every source that can give it), written by
  `scripts/make_record_lookup_fixture.py`. On the way: the new
  `normalize_europepmc` / `fetchers::europepmc::normalize` reads one Europe PMC
  hit (its abstract stripped of tags by rule, since the measured body carries a
  raw `&` and is not XML, and its `pmid` kept only as ASCII digits), and
  `FetchedRecord` gains `to_dict()` / `from_dict()`, which refuses a field of
  the wrong type by name. A 200's body is read as UTF-8 whatever charset it
  declares, as Rust reads it (a declared `rot13` raised `TypeError` out of the
  lookup), and a body carrying an escaped lone surrogate is `unreadable` in
  both languages (Python's raised `UnicodeEncodeError` once a DOI reached the
  URL); a caller's DOI holding one is a `ValueError`.
- **The PICO agent, with verified quotes** (StudyAnalyzer phase 1, item 7).
  `bmlib.quality.PicoAgent` (Rust: `bmlib::quality::PicoAgent`) ports
  bmlibrarian's PICO agent as two independent calls: `check_suitability()`
  (is this an intervention study with a PICO?) and `extract()` (population,
  intervention, comparison, outcome, study type, sample size). **Every part
  carries the passages that back it**: the model copies quotes, each is
  located by `find_passage` in the caller's text, and the paper's own span is
  kept. A part none of whose quotes is found is `UNVERIFIED`, its description
  kept for a reader to judge under an *Unsure* label (the maintainer's
  decision); a part the paper does not state is `NOT_REPORTED` and needs no
  quote; a single-arm study's comparison is reported, with its quote.
  `min_similarity` is required, with no default (StudyAnalyzer measures it).
  Unlike upstream, **nothing is discarded for low confidence** (upstream cut
  at 0.5), the overall confidence is bmlib's mean over the reported parts
  rather than the model's, and **nothing is truncated**: the suitability
  check no longer cuts at 3,000 characters, and oversized text is condensed
  by the Cochrane assessor's map-reduce over verbatim-quote prompts, with
  quotes still verified against the original. A failure raises `PicoError`
  (Rust: `Err(PicoError)`) naming its cause — empty input, request failed,
  truncated, unusable reply, condensation failed — so an app retries an
  outage and suggests another model for unusable replies; an outage during
  the condensation of a long text is `CONDENSATION_FAILED`, whose message
  names the failed map-reduce. A reply missing a part is asked for once more.
  A stored result is read back exactly or refused: `from_dict()` raises
  `ValueError` naming the field for anything `to_dict()` did not write
  (`"is_suitable": "no"` used to read as true), and `PicoPart` is frozen and
  `VERIFIED` exactly when it carries a citation. Held to Python by a new oracle that runs
  **whole agent runs** over scripted replies (`rust/oracle/dump_pico_agent.py`,
  34 cases), comparing results, the messages sent and every prompt constant. It caught one
  divergence: Python's `sum()` compensates its rounding on 3.12+ and not on
  3.11, so the mean is a plain left-to-right sum in both languages. Upstream's
  batch loop, exports, statistics and summary formatter are not ported (app
  concerns). Design: `docs/superpowers/specs/2026-10-30-pico-agent-design.md`.
- **`chat_json()` says which failure it was.** `BaseAgent.chat_json()` raises
  a `ChatJsonError` subclass — `ChatJsonTruncatedError`,
  `ChatJsonWrongShapeError`, `ChatJsonEmptyError`, `ChatJsonUnparseableError`
  — each still a `ValueError`, so every existing handler is untouched; the
  final raise after the retries names the last attempt's cause. The messages
  are unchanged. Rust's `ChatJsonError` already had these variants.
- **Every package's `__all__` resolves**, checked by
  `tests/test_package_exports.py` over every `bmlib` package, after this
  branch's re-sorted `bmlib.quality.__all__` briefly turned two comments into
  members and broke `from bmlib.quality import *`.
- **`_json_fields.as_float` refuses an integer past the double range.**
  Python's `json` reads an integer far past it (up to the 4,300-digit
  conversion limit), and `float()` of one past
  1.8e308 raises `OverflowError`, which escaped every quality reader (the
  Cochrane assessor's confidence too); it now reads as unstated, as infinity
  already did.
- **Condensation takes any prompts.** `bmlib.quality._condense.condense_text`
  (private) is the Cochrane assessor's condensation with its prompts, query
  and note wording as arguments, and Rust's `LlmCondenser::with_prompts`
  likewise; the Cochrane assessor's stored note is unchanged. A refused digest
  raises the private `CondensationRefusedError` naming why (the run failed,
  the digest was empty, or it is over the budget), and the line it logs is a
  WARNING where the Cochrane assessor's was an ERROR, none of the three being
  bmlib's defect. Rust's refusal strips the digest as Python's `str.strip()`
  does: `str::trim` kept U+001C–U+001F, so a digest of those alone reached the
  model in Rust and was refused in Python.
- **Streamed chat** (StudyAnalyzer phase 1, item 6). `chat_stream(…,
  on_delta)` beside `chat()` on `LLMClient` (Python: the Anthropic,
  OpenAI-compatible and Ollama providers; a third-party provider's
  `BaseProvider.chat_stream` raises `NotImplementedError` rather than fall
  back to `chat()`) and `LlmClient` (Rust). It calls `on_delta` once per
  `StreamDelta` (text, or a separated reasoning trace) and returns the same
  `LLMResponse`, recording its usage. `on_delta` returning `False`
  (`ControlFlow::Break`) stops the stream, with `stop_reason="cancelled"`, or
  the server's own when its end marker came with the last delta. A request
  refused before the stream opens raises what `chat()` would (Ollama's lazy
  stream included: a missing model is `ResponseError`, a stopped server
  `ConnectionError`). A stream that fails after it opens (an error event, a
  broken connection, an event that is not a JSON object; in Python the SDK's
  exception is the `__cause__`), carries a tool call, or ends before its end
  marker is a `StreamError` (`ChatError::Stream`), never a short answer.
  Tools are refused before sending: in Python by the client and every
  built-in provider's `chat_stream` (`NotImplementedError`), in Rust by
  `LlmClient` (`ChatError::StreamingToolsUnsupported`); a tool call that
  arrives anyway (tools sent through `extra_body`) fails the stream. The
  content is exactly what was streamed, with no `<think>` splitting or JSON
  repair; a server sending both `reasoning_content` and `reasoning` is read
  once, as `chat()` reads it. The pure reducer, `StreamState` / `run_stream`
  in `bmlib.llm.stream` (`bmlib::llm::stream`), is held to the shared
  contract `tests/fixtures/chat_stream.json` (24 cases); its five
  native-Ollama cases were Python's alone when this landed, since Rust then
  reached Ollama through its OpenAI-compatible endpoint, as its `chat()` did;
  that is no longer so (see *Context windows*, below), and all 24 run in Rust. Usage on an
  OpenAI-compatible stream is asked for only from `STREAM_USAGE_PROVIDERS`
  (`openai`, `deepseek`, `ollama`), as some servers refuse `stream_options`;
  Python logs a WARNING when usage asked for never arrives. Rust adds
  `HttpClient::post_json_stream` (refusing by default with
  `FetchError::Config`, which is not retried) and `HttpStream`; `UreqClient`
  gives each step of sending a stream's request `timeout_seconds`, and the
  response headers and then the body `stream_timeout_seconds` (600) each,
  since the 45-second global timeout would cut a long answer off and a local
  server may load the model first; `SseEvents` reads the wire;
  `LlmClient::chat_stream` retries opening (a `FetchError::Transport` or
  429/500/502/503/504/529) up to three tries with backoff from
  `retry_base_delay`, never after the first byte. Python's providers build
  `chat()`'s request in a `_request_kwargs` method both share, and every
  model entry of a provider that streams declares `supports_streaming`.
  Plan: `docs/superpowers/plans/2026-10-29-streaming-chat.md`.
- **Context windows, and Ollama's `num_ctx`** (StudyAnalyzer phase 1, item
  11). `LLMClient.context_window(model, provider=None)` (Python) and
  `LlmClient::context_window(model)` (Rust, which takes only `model`)
  return a model's window in tokens, or `None` (unknown:
  the provider did not say; never a guess). A model the provider does not
  have is `NoSuchModelError` (`ContextWindowError::NoSuchModel`; a 404 from DeepSeek, or from Ollama without "not found" in its error, is a transport error); any other
  failure is `ContextWindowError`, unlike `get_model_metadata()`, which
  swallows errors. Every number is to be read as a **total** (prompt and
  answer together), although providers state it in different terms and
  bmlib reports each as given. Sources: Anthropic `max_input_tokens` and
  Mistral `max_context_length` from `GET /v1/models/{id}`; Gemini
  `inputTokenLimit` from the native `/models/{id}`; DeepSeek from `/models`;
  Ollama from `/api/show` (`model_info[general.architecture + ".context_length"]`; `modelinfo` is accepted too); a
  number that is not a positive integer up to 2**64-1 is unknown. OpenAI
  makes no request: a table, `KNOWN_CONTEXT_WINDOWS` / `known_context_window`,
  of exact ids only (five rows, read from developers.openai.com on
  2026-10-29), so a dated suffix or other case is unknown. Held to
  `tests/fixtures/context_window.json` (5 table rows, 16 lookups, 60 metadata
  cases) in both languages. Ollama only: `num_ctx` on `chat()` and
  `chat_stream()` (Python kwarg, Rust `ChatRequest.num_ctx:
  Option<NonZeroU32>`; Python refuses a value above 2**32-1 with `ValueError`, to match), sent as `options.num_ctx` and set last, so
  `extra_body` cannot override it; other providers ignore it. Rust adds
  `HttpClient::get_with_headers` (refusing by default with
  `FetchError::Config`). **Rust's Ollama now speaks the native `/api/chat`**
  (see *Changed*), with an NDJSON stream (`ndjson_events`), so all 24
  `chat_stream.json` cases run in Rust, and `tests/fixtures/ollama_chat.json`
  (9 requests, 6 responses) holds both languages' request and response
  mapping. Python's `get_model_metadata()` / `list_models()` still report
  fallback guesses as windows: #566.
- **Canonical text from an HTML page, and a full-text check** (StudyAnalyzer
  phase 1, item 4c). `canonical_from_html(html)` in `bmlib.fulltext.canonical`
  (Rust `bmlib::fulltext::canonical`, feature `html`) parses with html5ever in
  both languages, through markupever here (new extra `html`, which `all` now
  includes) and scraper in Rust, and reads the page by fixed rules, not a
  score: script, style, navigation, forms, media, `svg`, `noembed`,
  `noframes` and any `hidden` element (but `hidden="until-found"`) are
  dropped with their content; the root is the `<article>` holding the most
  text if it holds at least half the body's (`MIN_ARTICLE_SHARE`, unmeasured,
  so a related-article card does not displace the paper), else `<main>` or
  `role="main"`, else `<body>`, else the `<html>` element less its `<head>`
  (a frameset page or a hidden body, which then has no text); the title is the first `<h1>` with text
  the walk reaches (not one in a table row), else `<meta
  name="citation_title">`, else `<title>`; `<h1>`–`<h6>` start sections at
  their level; a block element ends a paragraph and `<br>` is a space; a
  `<tr>` is a table row of its cells (`source_format` `"html"`, version
  `"html-1"`). Input is text, so decoding a page's bytes is the caller's:
  bytes raise `TypeError`, and a lone surrogate `ValueError`. Every walk is
  iterative (a page nested 5,000 deep converts without recursion, and in Rust
  on a 256 KiB stack), and every article is measured in one walk, so 4,000
  nested `<article>`s take 0.09 s where measuring each one's subtree took 19;
  parsing deep nesting is still quadratic in html5ever, so a caller
  should cap a page's size. html5lib was tried first and refused by the
  pre-PR review: it predates `<template>`, `<search>` and the byte-order-mark
  rule, so it built a different tree from html5ever's on all three. The two
  html5ever versions differ (0.40 here, 0.39 under scraper 0.27; #558
  aligns them), and 35
  `html` cases in `tests/fixtures/canonical_text.json`, starting at the HTML
  source, together with its `html_elements` lists (which both languages'
  `PRUNED` and `BLOCKS` must equal), hold them together: malformed markup, table foster-parenting,
  `<noscript>` in the head, template content, a leading BOM, legacy entities
  and astral characters among them.
  `assess_full_text(text)` judges any canonical text: `is_full_text` when a
  `methods` heading and a `results` or `discussion` one lie outside the
  abstract and the references and its body (blocks outside the abstract and references) holds at
  least `MIN_BODY_WORDS` (1,000) words; `FullTextAssessment` carries the
  section types found and the word count, so a caller can say why. A section
  nested under `Abstract` or `References` is theirs, so a structured
  abstract's `Methods` does not count. **Unmeasured**: the threshold and rule
  are a starting point, a paper without IMRaD headings fails it, and an
  abstract page can pass it (#560). `is_full_text` is computed from the other
  two fields, so no assessment carries a verdict they contradict. It exists
  because an abstract-only landing page converts as cleanly as a full-text
  page. Headings are classified by the PDF segmenter's table through
  `bmlib.fulltext.segmenter.match_section_type`, now public as in Rust.
  Contract: `tests/fixtures/full_text_assessment.json` (19 Markdown cases),
  written by `scripts/make_full_text_assessment.py`. `HTML_CANONICAL_VERSION`
  (1) is pinned against the converter and the layout; the other canonical
  pins were re-taken without a bump (a new `SourceFormat` member and a new
  segmenter function move no output). Mutation-checked in both languages (29 mutants each; every one killed but
  one equivalent per language, the root's own edges, which no consumer reads),
  and 12 more over the PR review's fixes, all killed, the Rust ones by the
  shared contract alone.
  `match_section_type` still reads a heading holding U+001C–U+001F or a
  combining mark differently in the two languages (#557, older than this).
- **Canonical text from a segmented PDF** (StudyAnalyzer phase 1, item 4b).
  `canonical_from_segmented(document)` in `bmlib.fulltext.canonical` (Rust
  `bmlib::fulltext::canonical`) lays a `SegmentedDocument` out as a
  `CanonicalText` (`source_format` `"pdf"`, version `"pdf-1"`): the
  document's title, one level-1 section per segmented section with its
  detected heading, a `subsections` entry one level deeper, paragraphs at the
  content's blank lines. Front matter and the no-headings fallback are
  untitled, their "Front Matter" and "Full Text" being bmlib's labels, so a
  quote can only be located in the paper's own text. The text is taken as the
  extraction gives it (a hyphen at a line break is kept, the lines joined by a
  space).
  Plain text's paragraph rule is now `split_paragraphs`, public in
  `bmlib.fulltext.canonical` and shared by both converters, with no change in
  output. `PDF_CANONICAL_VERSION` (1) is pinned
  in `tests/test_renderer_version.py` against the converter, the layout, the
  segmenter and the PyMuPDF line extraction, since a segmenter change moves
  the text too; the other canonical pins were re-taken without a bump (a new
  `SourceFormat` member and the refactor move no output). Python and Rust,
  held by seven `pdf` cases in `tests/fixtures/canonical_text.json` whose input
  is the `SegmentedDocument`, since PyMuPDF and PDFium extract differently.
- **Chunks of a canonical text, for retrieval** (StudyAnalyzer phase 1,
  item 3). `chunk_canonical(text, max_chars=1000, overlap_chars=100)` in
  `bmlib.fulltext.canonical` (Rust `bmlib::fulltext::canonical`) splits each
  section's blocks into sentences (a `.`, `!` or `?` before whitespace, unless
  the token before it is in `ABBREVIATIONS`: bmlibrarian's
  `adaptive_chunker_optimized.py` list as a whole-token check, plus `figs`,
  `e.g`, `i.e`, `cf`, `approx`) and packs them into `Chunk`s: a code-point
  `TextSpan` into the canonical text and the index of its section. A chunk
  never crosses a section, may cross its blocks, and never passes
  `max_chars`: a longer sentence is cut at whitespace, or at the cap where it
  has none, and nothing is dropped. The next chunk carries the previous one's
  last whole sentences that lie within `overlap_chars` of its end (never its
  first), unless they would leave the next sentence no room. `Chunk` has
  `to_dict`/`from_dict`. Sizes are bmlibrarian's
  `chunk_embedder.py`. `CHUNKER_VERSION` (1) is pinned against `chunk.py` and
  `model.py` in `tests/test_renderer_version.py`. Python and Rust, held by
  `tests/fixtures/canonical_chunks.json` (21 written cases, 20 seeded random
  ones, three refusals).
- **Canonical text: one string per paper, every piece a span** (StudyAnalyzer
  phase 1, item 4a). `bmlib.fulltext.canonical` (Rust
  `bmlib::fulltext::canonical`) converts a `JATSArticle`, Markdown or plain
  text into a `CanonicalText`: one string holding the title and each
  section's heading and blocks, separated by `"\n\n"`, with every one of
  them recorded as a code-point `TextSpan`, so chunks, citations and
  highlights all point into the same text. Each converter hands drafts to one
  `assemble`, which collapses whitespace (Unicode `White_Space` in both
  languages: Python's `isspace()` minus U+001C-U+001F), drops empty blocks
  and records the spans. A table row is a `table_row` block, its cells joined
  by a tab. JATS keeps everything `to_html()` shows apart from the metadata
  lines (abstract, body, funding, figure captions, tables as rows, references,
  the maintainer's call of 2026-10-28), with `[text](#id)` cross-reference
  links reduced to their text in every field. Only a `#` target is a link
  there, where `to_html()`'s own pattern takes any `[x](y)`, so a literal
  `[Ru(bpy)3](ClO4)` or `[1000,1300](mm)` in a caption or a cell is kept. A reference is printed after its
  deposited label (the maintainer's choice), so a body citation `[12]` finds
  reference 12 and one that formats as nothing keeps its slot; and a body
  section with neither heading nor prose passes its level to its subsections,
  which otherwise read as children of the section before it. Markdown is a hand-written
  subset in both languages (headings, lists, quotes, fences, pipe tables;
  emphasis, code, links, images, autolinks, escapes), whose emphasis neither
  opens after nor closes before a letter or digit, so `snake_case`, `IL_6` and
  `2*3*4` stay as written; a numbered item keeps its number, and a link target
  may hold balanced parentheses (a Lancet DOI's `(20)`) but whitespace only as
  `url "title"`, so a parenthetical after a bracket stays text. As in
  CommonMark, a numbered line interrupts a paragraph or a bulleted item only
  when it starts at 1, an underline under a list item is a break and not a
  heading, and a code span's backtick run closes at the next run of the same
  length. Each result names its `converter_version` (`"jats-1"`,
  `"markdown-1"`, `"plain_text-1"`); each version is pinned in
  `tests/test_renderer_version.py` to a digest of the code that computes it
  (`JATS_CANONICAL_VERSION` beside `RENDERER_VERSION`, over the reader, the
  models and the converter). `validate()` checks the layout exactly (the
  spans, each non-empty, tile the text with `"\n\n"` between them), and
  `assemble()` validates what it returns. `from_dict()` raises `ValueError`
  for any malformed value (a `bool` or a float where an integer belongs, a
  non-list, a missing span key), and Rust's `from_value` refuses the same
  list. Python and Rust in the same PR, held by
  `tests/fixtures/canonical_text.json` (39 cases and 20 refusals). The JATS half inherits the
  Rust reader's open gaps: a cited `<etal/>` (#409) is not read there.
- **`JATSTableInfo.header_rows` and `body_rows`**: a table's cell texts as
  data, in both languages and through the FFI's `JatsTable`, so the canonical
  text need not parse `html_content` back. They hold the cells as the reader
  reads them, neither padded nor cut to the column count `html_content` takes
  from the first row, and the JATS oracle now diffs them across languages. Rust gains
  `JATSReferenceInfo::formatted_citation()`, the port of Python's property,
  sharing its helpers with the HTML renderer; the JATS oracle now diffs the
  library method rather than a copy in the test. `RENDERER_VERSION` is
  re-pinned, not bumped: `to_html()` reads neither field.
- **`FullTextResult.jats_xml`: the JATS a result was rendered from** (StudyAnalyzer
  phase 1, item 9). Retrieval rendered JATS to HTML and dropped the document,
  so a caller wanting its sections had to parse bmlib's HTML back. Every JATS
  tier (Europe PMC, NCBI PMC, a fetcher's `xml` source) now hands back the
  bytes as served, on full text and on a body-less abstract, carried onto a
  PDF link with the abstract. The cache keeps it in a new `jats/` directory
  (`save_jats` / `get_jats`, and `has_html`), written ahead of the HTML entry,
  or of the abstract beside a PDF, which is skipped when the XML cannot be
  written (warned on its own key); the abstract's XML is not written over an
  HTML entry's. `delete`, `clear` and `quarantine` reach it. An HTML entry an
  earlier bmlib cached is served with `jats_xml=None` rather than re-fetched,
  and so is one whose XML cannot be read, which is moved aside (the
  maintainer's calls, 2026-10-27 and PR #545's review). Rust's bytes are always
  UTF-8, its tiers refusing any other encoding first. A PDF's bytes stay at
  `file_path`. Rust (`Option<Vec<u8>>`) and Python in the same PR, held by
  `tests/fixtures/fulltext_source.json`. `RENDERER_VERSION` is re-pinned, not
  bumped: the renderer is untouched.

- **The PDF-title sampler can tell its populations apart** (#503, part 1).
  `scripts/sample_pdf_metadata_titles.py` records each row's and each
  unmeasured attempt's PDF `url`, and stamps every journal line with
  `ROW_DEFINITIONS_VERSION` (1: `biorxiv`/`medrxiv` read `/pubs` since #325,
  and `europepmc` takes Europe PMC's own PDF since #494). A journal holding an
  entry stamped otherwise, or not at all (a hand-edited `true` or `1.0`
  included), is refused (exit 2) rather than resumed and pooled under one
  `source` label, and so is a one-population `--source` at the default `-o`,
  which would rewrite the committed corpus without the other population.
  **#503's premise is refuted for `europepmc`**: all 175 committed rows have a
  `file_name` of `<id>?pdf=render`, Europe PMC's own URL (a `PubMedCentral`
  entry ends `/pdf/?tool=EBI`, live 2026-10-25), so they are the population
  #494 draws now. The committed 60 `biorxiv` rows predate #325 and are the
  `/details` population. The corpus is unchanged and nothing in `bmlib`
  moves; whether to redraw `biorxiv` is #503's open half.
- **The extractor sampler measures PubMed's bare `Review`** (#540).
  `sample_extractor_signals.py abstracts --publication-type T` draws other
  publication types in the same three years, as a displaced draw that must
  name its own `-o`, and `LABEL_ORDER` gains `review_only` — `Review` and
  nothing more specific, last so a "case report and review of the literature"
  stays a case report. It moves 4 records of the committed abstract corpus
  from `other` to `review_only`, three of them Network Meta-Analyses. The
  displaced draw, `tests/data/extractor_abstracts_review.json` (900 abstracts,
  0 unmeasured), is committed and pinned to `extractors.py` like the other two
  corpora, so an extractor change now re-measures three. Over its 760
  `review_only` records #453's search wording moves 7, all to
  `systematic_review`: 2 were `meta_analysis`, 3 are database-searched reviews,
  1 is borderline and 1 is a narrative review misread — 1 or 2 of 760, read by
  hand (`docs/DECISIONS.md`). Nothing in `bmlib` moves.

- **`bmlib.embed`'s errors can be told apart by type, as Rust's are** (#532;
  the embedder is unreleased, so nothing shipped moves). Every embedder failure
  is still an `EmbedError` with `.index`, now raised as one of five subclasses
  mirroring the Rust variants: `EmptyTextError` (now an `EmbedError` as well
  as a `ValueError`, raised directly rather than re-wrapped; Rust
  `EmptyText`), `TextTooLongError` with `.tokens` (`TooLong`),
  `UnusableOutputError` with `.error`, the `VectorError` (`Vector`),
  `ModelLoadError` for a failed import, an unloadable file, a context llama.cpp
  will not create or a model narrower than 256 (`Load`; Rust makes its context
  per call, so it reports that one as `Decode`), and `BatchDecodeError`
  (`Decode`). A text that cannot be tokenized (a lone surrogate) is an
  `EmbedError` naming its index, where it escaped as `UnicodeEncodeError`; Rust
  cannot meet it. A model that fails its check is a `SizeMismatchError` or a
  `ChecksumMismatchError`, both `ModelVerificationError`s, `.what` now their
  class attribute. Every one survives pickling, so it crosses a process pool.
  In Rust, `EmbedError::Llama` splits into `Load` and `Decode`. `VectorError::NotScalable` still carries no
  norm (left as is: see #532's last comment).
- **`bmlib.embed.Embedder`: in-process embedding over llama-cpp-python** (new
  `bmlib[embed]` extra). `embed_documents` / `embed_query` return 256-dimension
  unit vectors, held to the shared reference vectors (cosine >= 0.999 on F16,
  0.998 on Q8_0). Nothing is truncated silently: an empty or over-long text
  raises `EmbedError` naming its index. **`embed` is not part of `all`**: it
  compiles llama.cpp, so `bmlib[all]` stays installable without a C++
  toolchain. Ask for it explicitly (`bmlib[all,embed]`).
- **`bmlib.embed`: embedding constants, vector rules and a verified model
  download.** `truncate_and_normalize`, `query_text`, `check_texts` (pinned by
  the shared `embedding_contract.json`) and `download_model`, which streams the
  pinned arctic-embed-l-v2.0 GGUF into a temporary file of its own (so
  concurrent calls are safe) and keeps nothing that fails its size or sha256.
  A `progress` hook returning `False` cancels it (`DownloadCancelled`).
  `ModelFile` refuses a revision that is not a commit, a file that is not a
  bare name and a malformed sha256.

- **`bmlib.citations.find_passage` locates an LLM's near-verbatim quote in
  its source** and returns the source's own span (`PassageMatch`: similarity,
  start, end, text, exact), with the normalisation helpers `fold_char`,
  `normalize_with_offsets` and `occurs_once`. Moved from bmlibrarian, with its
  tests and more, and held to the Rust port by the shared contract
  `tests/fixtures/passage_match.json`. One behaviour differs from upstream: an
  occurrence that starts or ends inside a word or inside one source character
  is no longer an exact match (`HR 0.9` in `HR 0.95`, `effective` in
  `ineffective`, `=` in `≠`, #527), so the search goes on to the next
  occurrence and then to the fuzzy search. A `bool` threshold is refused, and
  a vanishingly small one no longer raises `OverflowError`.
- **`import_retraction_watch_export()`: one export replaces the stored
  notices** (issues #509, #510). It parses and stores a whole Retraction Watch
  export in one transaction and **deletes the stored notices the export no
  longer carries**, as the apps' rebuilt `RetractionIndex` does, so a paper
  gets the same verdict on the desktop and in an app (the maintainer's
  choice). Measured, 2026-03 copy against the export of 2026-10-21: 6 of
  69,318 records left, 4 re-keyed and 2 retractions dropped outright, which
  `store_retraction_notices()` never deleted. A notice whose row the export
  still carries but the parser now skips is removed too: replayed through this
  function, the March copy and then the October export store 64,133 and 68,135
  notices and remove 7 — the 6 that left, and record 2558, still in the export
  with its DOI blanked to `unavailable` and its PMID to `00000000`. It refuses,
  writing nothing, an export with no usable row; one in which no notice
  carries a findable DOI, none a PMID, or none a `RetractionNature` this
  version recognises (a renamed column, #509; the first two are the Rust index
  build's rule); and a removal above 1% of the stored notices a lookup can
  find unless `allow_large_removal=True`, since the export is sorted newest
  first and a truncated download loses the oldest records. A notice nothing
  could find is removed without counting. Two imports are serialised by a lock,
  and a removal is logged at WARNING naming the records. Returns
  `RetractionImport(stored, removed)`.
  `store_retraction_notices()` is unchanged and stays for batch callers. The
  Rust desktop store follows in #520.

- **`bmlib.publications.retraction_status`: one four-state retraction
  verdict from three sources** (issue #504, for bmlibrarian_lite's three
  platforms). `retraction_status()` takes a paper's Retraction Watch evidence
  (`evidence_from_notices(lookup_retractions(...))`), its Crossref result and
  its publication types, and returns `retracted`, `concern`, `clear` or
  `unchecked`, with the deciding notice and the lookups that did not answer.
  **Clear needs the export consulted and Crossref to have served the DOI**;
  anything less, a DOI Crossref does not know included, is `unchecked` — and
  so is a lookup that returned a notice of a kind bmlib cannot read, since
  Crossref deposits misspell decisive types (`retration`,
  `expression-of-concern`). `crossref_retraction_requests()` builds batched
  `filter=doi:…` URLs (50 DOIs, at most 4,000 characters) and
  `parse_crossref_retraction_response()` reads one batch's answer (keyed by
  `crossref_key(doi)`), a failed
  batch making every DOI in it unreachable — "not JSON" meaning what
  `serde_json` refuses, so the Rust port agrees; the transport stays the
  caller's. The "a notice never flags
  itself" guard covers `publisher` relations only, because the retracted
  Surgisphere Lancet paper lists its own notices in its `update-to` (see
  `docs/DECISIONS.md`). `tests/fixtures/retraction_status.json` is the shared
  contract — 47 rule cases built from live Crossref answers and export rows
  where they exist, 24 parse and 5 request cases — which the Rust port
  asserts against and the apps are to. A served Crossref result carries its
  own DOI, and the rule reads one served for another DOI as Crossref not
  having answered, so a result filed under the wrong paper is never `clear`
  (#508; two rule cases). The Rust port follows in the same PR, with
  `RetractionIndex`, the export as one file a phone keeps, and UniFFI exports
  in `bmlib-ffi`.

### Changed
- **A PDF that cannot be extracted says whose fault it is** (#598, found
  reviewing hherb/StudyAnalyzer#21). `PyMuPDFConverter.convert()` reported
  every failure as an `error_message` string and `extract_blocks()` raised a
  bare `ValueError`, so a caller could not tell a bad file from an engine
  fault: an out-of-memory on a large PDF told the user to pick another file.
  `PDFErrorKind` (`ENCRYPTED`, `UNREADABLE`, `ENGINE`) now says which side:
  MuPDF's `FzErrorFormat`, `FzErrorSyntax` and `FzErrorUnsupported`, chained by
  PyMuPDF as the cause, are the file's (measured: a garbage file is `FORMAT` and a
  truncated one `SYNTAX`; an empty one is PyMuPDF's own `EmptyFileError`, a
  `FileDataError` with no MuPDF code, which is the file's too), and every other
  code — `SYSTEM`, `LIBRARY`, `ARGUMENT`, `LIMIT` — a `MemoryError`, and any
  cause the converter cannot place are the engine's, so an unknown fault is
  loud rather than blamed on the file; a cause that is not MuPDF's is named by
  its type. **An engine fault on one page now fails the conversion** (a
  `MemoryError`, or a MuPDF code that is not the file's): it used to cost that
  page alone, with `success=True` and no kind, which was #598's own example.
  A page failing for any other reason still costs that page alone.
  `PDFErrorKind.is_the_files` is the split, and a `ConversionResult` with
  `success=True` and an `error_kind` is refused. `ConversionResult.error_kind` carries it (declared
  last; `None` on success), and `extract_blocks()` raises
  `PDFExtractionError(kind, message)`, a `ValueError` subclass that pickles.
  **The messages move**: they no longer name the path (the caller knows it,
  and the user may never have chosen it), *"Invalid or corrupted PDF: …"* and
  *"Failed to extract text blocks from …"* become *"the PDF could not be
  read: …"* or *"the PDF engine failed: …"* carrying MuPDF's own text, and
  *"PDF is password-protected"* becomes *"…; remove the password and try
  again"*. Rust's `PdfTextExtractor` returns the same pair as `PdfError`
  (see the crate's CHANGELOG). Nothing stored moves.

- **The segmenter sets page furniture aside** (#591, `"pdf-3"`).
  `SectionSegmenter.segment_document` put a page's running head, footer,
  page number and licence stamp into the section content wherever a page
  broke, so a paragraph crossing the break was split around *"Comparison of
  the effects of ivermectin… 88"* and *"J Popul Ther Clin Pharmacol Vol
  29(1)…"* — a quote across the break could not be located, and the chunker
  indexed the boilerplate once per page. `page_furniture` /
  `drop_page_furniture` (in `bmlib.fulltext.segmenter`, Python and Rust) run
  first: a line whose text, every run of ASCII digits read as `#`, recurs at
  one height (a chain of tops each within 2 pt of the one before) on at least
  0.4 of the pages and at least three of them is a candidate, and a bare
  number only if it is its page's index plus a constant (a page number, not a
  manuscript's line numbers). A candidate is furniture only at its page's top
  or bottom edge, at most 20 lines there, so a table continued on one grid
  over pages (its decimals all read `#.#`) is kept — the PR's review found
  that case. Measured over 231 PDFs (bioRxiv/medRxiv and Unpaywall journal
  PDFs): 50,401 of 355,282 lines set aside in 212 PDFs, and no line inspected
  was content; canonical text moves in 212, every
  word lost a word of a set-aside line except a page-1 title the font-size
  fallback no longer reaches (3 PDFs, the words kept in the front matter) and
  one page number taken for a title. The median font size is now the body's,
  so in 7 PDFs a body sentence the furniture had promoted to a heading is
  prose again. Python and Rust segment the same blocks identically on all 231.
  `PDF_CANONICAL_VERSION` is 3; the PDF-bytes contract gains a third page,
  a running head and page numbers.
- **A soft hyphen that ends a line joins its word** (#590, `"pdf-2"`, the
  maintainer's call). `canonical_from_segmented` removed nothing, so a PDF
  that maps its line-end hyphens to U+00AD gave `preva\u00ad lent`, the soft
  hyphen left in the text. Each paragraph now passes through
  `join_soft_hyphens` (exported from `bmlib.fulltext.canonical`, and in Rust),
  which removes a U+00AD followed by white space together with that space; a
  soft hyphen anywhere else is kept, and a hard line-end hyphen keeps the
  existing rule (`dose- response`), since nothing in a PDF tells `dose-` from
  `random-`. `PDF_CANONICAL_VERSION` is 2, so a stored PDF canonical text reads
  as laid out by an older converter. Most PDFs typeset the break with an
  ordinary `-`: over #590's 151-PDF corpus PyMuPDF reports 198 soft hyphens,
  in 4 files. Python and Rust; `canonical_text.json` gains a case.

- **A caller's `html` source no longer ends `FullTextService`'s chain**
  (#579, found designing StudyAnalyzer's item 5). Tier 0 returned an `html`
  entry at once as a bare `web_url`, so Europe PMC, the PMC tiers, Unpaywall
  and Tier 3 never ran — and the PubMed fetcher gives every record carrying a
  DOI a `doi.org` entry (and every record carrying a PMC ID its PMC page), so
  a caller passing a synced record's stored sources, as BioMedicalNews's paper
  view does, got a publisher link where Europe PMC held the article. The first
  `html` entry is now held and used only once every tier that can fetch text
  has failed, ahead of Tier 3's generated DOI / PubMed link (the maintainer's
  decision). **What moves for a downstream**: such a call returns full text
  where any tier finds it, at the cost of the requests those tiers make, and a
  call ending on the held link now logs the chain's "No full text found"
  WARNING, as one ending on Tier 3's link always did; and where a body-less
  JATS abstract was also held, the result's `source` names where the abstract
  came from rather than the link's source, which used to be stamped on an
  abstract it did not serve. Python and Rust alike.
- **The OpenAlex normaliser reads the PMC ID, and a wrong-typed field costs
  only that field.** OpenAlex serves `ids.pmcid` as a PMC article URL with no
  `PMC` prefix (`…/pmc/articles/7745181`, measured 2026-10-30), and both
  languages dropped it, so the OpenAlex **sync now stores `pmcid`** where it
  stored nothing — for a preprint OpenAlex merged with its journal version that
  is the journal version's PMC ID, as the row's `pmid` already was. And Python
  raised `AttributeError` on any nested field of the
  wrong type (an `ids` list, a string `author`), failing the record's whole page
  and so its day, where Rust's port read the field as absent: Python now reads
  every field type-checked, as Rust does, so such a record is stored without
  that field. Also: an empty `publication_date` is `None` in Python as it was
  in Rust, and an `is_oa` that is not a JSON boolean is `False` (Python's
  `bool("no")` was `True`). 23 new oracle cases hold the two languages to agreeing.
  Found building StudyAnalyzer's item 5, which shares the normaliser.
- **A condensation pass cut at `max_tokens` fails its batch.**
  `LLMChunkProcessor`'s plain completion never read `stop_reason`, so a map or
  reduce reply that hit the output ceiling was kept as a whole extraction and
  the run reported `completed` with passages lost — likeliest for the PICO
  agent, whose map prompt asks for passages verbatim, and reachable by the
  Cochrane assessor too. Such a batch now fails (`max_tokens` or `length`, as
  `chat_json` reads them), so the run is `partial` with its note, or failed
  and refused. Rust's `ContextModel::complete` returns only the text, so its
  documented contract now says an implementation returns `Err` for one.
- **Breaking: Rust's Ollama uses `/api/chat` and Python's `anthropic` floor is
  0.41** (item 11). `ChatRequest` has a new field `num_ctx`, so a struct
  literal without `..Default::default()` no longer compiles; `Protocol` has a
  new variant `Ollama` (an exhaustive `match` breaks); `ProtocolError` has a
  new variant `Malformed(String)`; `parse_response(target, body, messages)`
  takes the request's messages (Ollama may omit token counts, which are then
  estimated at 4 characters per token, counted in code points). The `ollama`
  provider is now `/api/chat` with `options` and `think`, not
  `/v1/chat/completions`: a proxy or fake server that served only the
  OpenAI-compatible path must serve `/api/chat` and `/api/show`.
  Existing Rust `chat()` / `chat_stream()` callers on Ollama change
  silently: `extra_body` fields that only worked on the OpenAI-compatible
  endpoint (`stop`, `seed`, `response_format`, `frequency_penalty`,
  `reasoning_effort`, `max_completion_tokens`) now land at the top level of
  `/api/chat`, which ignores them (sampling knobs belong in
  `extra_body.options`, a JSON schema in `format`); `tool_choice` is no
  longer sent (Ollama's native API has none); `think` is now always sent as
  native `think` (before, only as `reasoning_effort` on a reasoning-prefix
  model), so a non-thinking model may refuse it; and
  `Protocol::models_path()` for Ollama is `/api/tags`, which returns a
  different shape. Python's `anthropic` extra
  is `>=0.41` (was `>=0.30`), the first release with `models.retrieve`.
- **`find_passage`'s long-input tests bound work, not wall time** (#533).
  The three `*_is_fast` tests in each language asserted a 2.0 s wall-clock
  budget, and Rust's `long_passage_is_fast` failed once under a parallel
  debug `cargo test` on a loaded machine (0.5 s alone). Each now counts the
  windows the search scores (Python: a counting `SequenceMatcher`
  monkeypatched in; Rust: a `#[cfg(test)]` counter in the crate-private
  matcher's `set_a`, so the three tests moved into the crate's own unit
  tests) and asserts at most `MAX_CANDIDATE_REGIONS × (2 + REFINEMENT_PASSES
  × 2 × 2 × (2 × EDGE_SEARCH_MARGIN + 1))` = 1,330, a bound independent of
  the text and passage, against a 10 kB text longer than it. Measured: 91,
  131 and 11 windows in Python (one more than Rust, `SequenceMatcher`'s
  constructor calling `set_seq1`), unchanged at 41 kB. A mutant whose
  refinement scans every word boundary in the text fails both long-text
  tests in both languages; the non-matching test does not reach refinement,
  so it bounds the alignments only. Nothing outside the tests moves.
- **The PDF-title corpus's `biorxiv` rows are a `/pubs` draw** (#503, part
  2). The 60 committed rows were drawn from `/details` on 2026-08-13, before
  #325 moved the fetcher; they are replaced by 150 drawn live from `/pubs` on
  2026-10-27 (publication days 2026-09-22 to 2026-09-27; 27 attempts
  unmeasured, 15.3%, 24 of them this machine's transport failures and 3
  oversized PDFs). The redraw seeded a fresh journal with the old journal's
  `europepmc` entries, stamped `definitions: 1` by hand since part 1 showed
  they are Europe PMC's own PDFs, and ran `--source both`; those 175 rows are
  byte-identical bar the stamp, which every corpus row now carries. The corpus
  is 325 rows (biorxiv 109 match / 30 unrelated / 11 absent). Both ship rules
  still hold: 0 of 192 conclusive good titles wrongly rejected (95% upper
  bound 2.0%, was 3.0% over 126), and 47 of 49 junk titles rejected (lower
  bound 86%); the two accepted are titles page 1 prints that bioRxiv's record
  names otherwise (a rewording, and α spelled `a`). **`looks_like_junk`'s one
  member, re-checked, still rescues no row** (it matches 30 junk titles,
  every one corroboration rejects), so it stays as defence-in-depth and
  nothing in `bmlib` moves. What the redraw does change is what the corpus
  pins: removing `_LINE_NUMBER_RE` wrongly rejects 5 of 164 conclusive good
  titles and dropping its `^` anchor 2 of 185, so both now fail
  `tests/test_pdf_metadata_titles.py` (each mutant reddens 2 tests), where
  over the first 235 rows each reddened only the 3% bound on rule 1, not the
  rule (1 of 115; 0 of 119, bound 3.1%). Its `$` anchor and
  digit bounds still move no row. The comments quoting the old corpus are
  re-measured, and one was already false: a good title did carry the
  `Appligent` creator, in both corpora.

- **`extract_study_type` reads a review by how it searched** (#453). 403 of
  the extractor sampler's 1,771 PubMed reviews read `unknown`, saying how they
  searched rather than naming themselves. `systematic_review` gains the
  keywords "systematically searched", "systematically reviewed", "systematic
  search" and "systematic literature search", two
  `STUDY_TYPE_PATTERNS["systematic_review"]` patterns reading a search of a
  named database (MEDLINE, PubMed, Embase, Cochrane, Web of Science, CINAHL,
  Scopus, PsycINFO, Google Scholar) with no full stop or semicolon between
  them, within 60 or 80 characters, and `STUDY_TYPE_EXCLUSIONS
  ["systematic_review"]`: "non-systematic", "not systematic" and a trial's
  "Evidence before this study" panel. On the random abstract draw 421 of
  5,954 move — 418 PubMed reviews (one non-systematic review leaving
  `systematic_review`), 2 Network Meta-Analyses and 1 case report with a
  literature search; reviews read `unknown` go 403 → 220 and `rct` 51 → 27,
  and 195 reviews move from `meta_analysis` to `systematic_review` at the
  same score. In full text 66 of 7,410 served articles move, 65 of them to
  `systematic_review`, and 35 of those carry no review `article-type` or
  title: a database search in the methods, a cited paper that
  "systematically reviewed", a "systematic search" of something else (#454's
  priority-first rule), a trade the maintainer took. "systematically
  identified" (0 abstracts, 8 full-text non-reviews) and the plural
  "meta-analyses" (78 full-text moves for 2 reviews) were measured and
  refused. The Rust port follows, its patterns, keywords and exclusions held
  to Python's by the transcription tests; both committed sampler corpora are
  re-measured (and the abstract corpus picks up the records whose PubMed
  publication types moved upstream). Nothing stored moves; a caller storing
  extractor output sees `study_type` move as above.

### Fixed
- **A failed PDF download says why** (#594, found by StudyAnalyzer; the
  maintainer chose a field over falling through to the next tier). A PDF tier
  — a fetcher-supplied PDF, Tier 1d's Europe PMC render, Tier 2's Unpaywall —
  downloads its `pdf_url`, and on any failure logged it and returned the
  result with `pdf_url` and no `file_path`: the shape a result has when no
  download was attempted (no cache, no `identifier`), so a caller could not
  tell a free PDF a retry would fetch from a bare link, and StudyAnalyzer told
  its user "no full text yet" as if the paper were paywalled. The download is
  not recorded on the exhaustion report, the tier returning at once.
  `FullTextResult.pdf_download_failure` (Python and Rust) now names the cause:
  `"http-<status>"`, `"not-a-pdf"`, `"request-failed"` (the request raised) or
  `"write-failed"` (the cache could not save it); `None` when the PDF was
  cached or no download was attempted. Which tier answers does not move. The
  shared `tests/fixtures/fulltext_source.json` gains a case per cause and a
  cached one, and checks the field and `file_path` in every case; each
  setting site was mutation-checked in both languages.
- **A fresh Rust cache saves its PDFs and HTML** (#592, found by
  StudyAnalyzer). Rust's `FullTextCache` creates no directory on construction,
  and `save_pdf` and `save_html`, unlike `save_jats` and `save_abstract`, never
  created theirs. So in a fresh cache built on an explicit directory
  (`default_cache()` already made both), every PDF write failed with
  `NotFound`, and the service returned a found PDF with no
  `file_path`: a caller that reads the cached file, as StudyAnalyzer does, saw
  no full text. Both saves now create their directory (a rejected PDF still
  creates none). The Rust test helpers in `tests/service.rs` and
  `tests/fulltext_source_contract.rs` pre-created `html/` and `pdfs/`, as
  Python's constructor does, which hid it; they no longer do, so the service
  tests run on a fresh cache. Python's constructor creates both, so it is
  unchanged. Rust only.
- **A stored span is the chunker's, or the set is corrupt** (#587, from PR
  #586's review). `search` checked a stored row's section and span only
  against the text's bounds, so a span rewritten in bounds — chunk 4 stored as
  `(0, 3)` — was returned as chunk 4's passage at chunk 4's score. The label
  already pins the text's bytes, `CHUNKER_VERSION` and the converter's version
  (not the sections: a hand-built text with the indexed text and converter
  version but other sections is refused as corrupt too), so `search` now rebuilds the
  chunks with `chunk_canonical` and refuses the set (`CorruptChunkSetError`,
  Rust `StoreError::Corrupt`) unless every stored `(section, start, end)` is
  the rebuilt chunk's and the set holds as many chunks as the text makes;
  each hit's section and span come from the rebuilt chunk. That also closes a
  hole the issue did not name: a set whose rows and count were both zeroed
  agreed with itself, and a text with chunks searched as none. The cost is one
  chunking pass per search (not measured). The stored spans are still written
  and compared, not dropped, so a schema change is not needed. Python and Rust.
- **Rust's chunk-store tests run on PostgreSQL too** (#588). Every
  `tests/vector_store.rs` case runs on SQLite and, in a `--features postgres`
  build with `BMLIB_PG_TESTS=1` (CI's PostgreSQL job), again on a private
  database on a real server, as `tests/test_embed_store.py` does on both
  backends: the corrupt-store paths, the empty set's LEFT JOIN, the
  embedder-failure, cancel and stale-label tests among them (36 cases). Five
  stay SQLite-only and say why: a non-blob vector (BYTEA refuses it), a version
  past `u32` (`INTEGER` cannot hold it), the per-connection `PRAGMA
  foreign_keys`, the two-connection race and the `RAISE` trigger. The huge
  chunk count is `i32::MAX` now on both, as Python's is. `postgres_live.rs`'s
  private-database harness moved to `tests/common/live_pg.rs` to be shared.

- **Rust: `ChatError` is `#[non_exhaustive]`** and gains `Stream` and
  `StreamingToolsUnsupported`: a downstream `match` listing every variant
  needs a wildcard arm, once, and later variants will not break it.
- **Rust: Anthropic's extended thinking drops `temperature` and `top_p`**,
  which the API rejects while thinking is enabled; `chat_body` sent both, so
  any Rust request with `think` set was refused. Python's provider already
  omitted them.
- **Rust: every Anthropic thinking block is kept**, joined with a blank line
  as Python's provider joins them; `parse_anthropic_response` kept only the
  first.
- **A retraction evidence date that is not ISO is refused** (#507).
  `RetractionEvidence.date` is compared as text, so a date such as
  `05/15/2020` from an app's own storage sorted as older than every ISO date
  and could let a reinstatement or a retraction decide when it should not.
  Building a `RetractionEvidence` — directly, through `from_dict`, or through
  `evidence_from_notices` for a stored `RetractionNotice` — now raises
  `ValueError` for any date that is not `None`, `""` (still undated, by
  decision) or ISO `yyyy`, `yyyy-mm` or a real `yyyy-mm-dd`. Every date bmlib
  itself produces (the export parser, the Crossref parser) already has that
  shape, so nothing stored moves; a notice a caller stored with another
  shape now raises when it is read as evidence. The Rust/FFI half is filed
  separately.
- **A caller value faking `str` as its class is refused as not text** (#500).
  `fetch_fulltext`'s `doi`, `pmid`, `pmc_id` and `identifier` checks, and
  `analyze()`'s `pmid` and `doi`, asked `isinstance(x, str)`, which trusts
  `__class__`: a `Mock(spec=str)` or a transparent proxy passed it and escaped
  `fetch_fulltext` as a `TypeError` (from the unbound `str.strip`, or the
  PMC ID regex), where only a `FullTextError` may, and reached `analyze()` as
  a `TypeError` naming `str.strip` (DOI) or a `ValueError` quoting the
  object's repr as a malformed PMID. Both modules now ask the value's real
  type (`_is_text`, restated in each and held to agreeing); `fetch_fulltext`
  sets such a value aside with the existing WARNING and goes on, and
  `analyze()` raises `TypeError`. A `str` subclass is still text, and
  `analyze()` now reads its value where it read its `__str__`, as
  `fetch_fulltext` already did. No draw has seen one, so this pins a
  direction; nothing stored moves.

- **An embedding that is NaN, infinite or zero is refused, not stored** (#530,
  from the embedder's own review; the embedder is unreleased, so nothing
  stored moves). `truncate_and_normalize` passed a non-finite value through —
  a NaN made every component NaN, an infinity a mix of 0 and NaN — and
  replaced a norm below `1e-12` by `1e-12`, so an all-zero head came back as
  a zero "unit" vector. Each would sit at a fixed end of every cosine ranking,
  silently. It now raises `VectorError` (a `ValueError`, new, also raised for
  a vector too short) for any of them, and `Embedder.embed_documents` turns it
  into an `EmbedError` naming the lowest such text's index. One norm check
  catches all three, a NaN or infinity carrying into the norm; Python also
  refuses a norm that overflows a double. The shared contract's all-zero case
  now expects an error, and six cases join it (NaN and `+inf` in the head,
  `-inf` at the last kept position, NaN in the dropped tail accepted, and the
  two `f32` values either side of the floor); every error case names its kind.
  Two neighbours from PR #534's review: a model embedding to fewer than 256
  values is refused at load, where its too-short output used to fail every
  text alike, in Python as a bare `ValueError`; and llama-cpp-python's
  `ValueError` from a NULL embedding pointer is an `EmbedError` too. The Rust
  port in the same PR: `VectorTooShort` becomes
  `VectorError { TooShort, NotScalable }`, `EmbedError` gains `Vector` (the
  first failing text in input order, as Python), and `Embedder::load` refuses
  a narrow model as `Llama` (`Load` since #532).
- **A retraction notice's own PMID is stored without leading zeros, as the
  paper's is** (#523, from PR #521's review). `notice_pmid` went through
  whitespace stripping alone, so the export's occasional padding (its paper
  column carries one padded real PMID, `00069063`) was stored padded and a
  join on the column would miss. A value that is not ASCII digits is still
  stored whitespace-stripped and not canonicalised, as the paper column
  stores one. Python and the Rust store alike;
  nothing reads the column for a verdict, so no answer moves, but a re-import
  rewrites a padded value.
- **The Rust `RetractionIndex::build` refuses an export in which no notice
  carries a nature this version recognises** (#522, from PR #521's review):
  a renamed `RetractionNature` column made every notice `Other`, and the
  index answered "not retracted" for every paper while reading as consulted.
  Python's import has refused it since #509, and now counts, as the Rust
  build does, only a notice a lookup can find: an export whose one recognised
  nature sat on an unfindable notice was imported. The Rust desktop store's
  import is to take the rule when #520 lands.

- **A download cut part-way through a row is refused, not stored.** The
  reader filled a row shorter than its header with `None` (Python) or `""`
  (Rust), so a truncated download replaced the oldest record's good notice
  with one carrying a cut DOI and no nature, which no lookup found, at no
  level. A short row now raises `ValueError`, in Python and the Rust reader
  (two oracle cases); 0 of the 69,318 rows of the 2026-03 copy and 0 of the
  73,329 of 2026-10-21 are short.

- **A padded zero PubMed ID is the export's "absent" sentinel, as `"0"` is.**
  The Retraction Watch export of 2026-10-21 writes an absent PubMed ID as
  `"00000000"` (33,800 of 73,329 paper PMIDs, 34,788 notice PMIDs, no bare
  `"0"` left), and the parser stored it as the notice's PMID — unfindable by a
  lookup, but returned as `notice.pmid`, with a WARNING calling it "not ASCII
  digits". Any run of zeros now reads as absent, in Python and the Rust reader
  (three oracle cases); a padded real PMID (`00069063`, the export's one) is
  kept. On re-import a notice carrying a DOI has its stored PMID cleared. One
  carrying nothing else was unfindable, and its row is now skipped:
  `store_retraction_notices()` never touches it again, and
  `import_retraction_watch_export()` removes it without counting it toward its
  1% guard — 2,913 of the October export's rows, which over a table an older
  bmlib filled from that export would otherwise have been refused as a
  truncated download. `lookup_retractions(pmid="000")` now refuses as "no
  usable identifier" rather than "not a PMID".
- **A cited `<source>` is whitespace-normalised, as the article's own journal
  title is** (#518, from PR #517's review). The arm stored the end-stripped
  text, so a cited journal name wrapped in the deposit kept its newline
  (`'J Am Dent\nAssoc'`) and a publisher's no-break or thin space stayed one,
  where the same name as the article's `<journal-title>` is normalised since
  #516. **Normalising it is the maintainer's choice** (`docs/DECISIONS.md`).
  Diffed against `main` with both checkouts in one process, `source` moves for
  7,360 references in 725 of 8,118 served articles and 33,705 in 3,971 of
  97,909 archive articles, most of them a genuine line break (5,351 / 26,955),
  and no other field moves; the HTML moves in 725 and 3,970. **`RENDERER_VERSION`
  is 7.** The Rust reader follows in the same PR, with one oracle case (corpus
  150).
- **Every exhibit, formula, reference and footnote `<label>` and the journal
  title are whitespace-normalised** (#516, from PR #515's review, #514's class
  one arm family over). Those arms stored the end-stripped text, so a label
  wrapped across lines kept its newline (`'Figure\n1.'`, and microPublication
  labels holding a whole title with a newline per italic run: 40 served and
  68 archive labels) and a publisher's no-break, thin or hair space stayed
  one. **Those spaces are collapsed too, by the maintainer's choice**, as
  captions and section titles already were: a no-break space is 99.6% of what
  moves (62,123 of 62,394 labels), other Unicode spaces 163. Diffed against
  `main` with both checkouts in one process, the HTML moves in 797 of 8,118
  served articles (4,811 labels: 3,592 figure, 1,110 table, 109 reference)
  and 8,137 of 97,909 archive articles (57,583 labels: 35,384 figure, 17,040
  table, 5,159 reference), and only `figures`, `tables`, `references` and the
  HTML move. The journal title, footnote markers and formula labels move in
  neither artifact; a standalone display formula prints its label in the
  section's prose, so that arm is observable and now tested. **`RENDERER_VERSION`
  is 6.** The Rust reader follows in the same PR, with one oracle case (corpus
  149).
- **An abstract section's title is whitespace-normalised, as a body section's
  is** (#514, from PR #513's review). The arm stored the end-stripped text, so
  a title wrapped across lines in the deposit reached
  `JATSAbstractSection.title` and the cached HTML with its newline and
  indentation, and a no-break space stayed one. Diffed against `main`, only
  `abstract_sections` and the HTML move: 2 of 8,118 served articles (one
  wrapped title, one no-break space) and 6 of 97,909 archive articles (all a
  no-break space, none wrapped). **`RENDERER_VERSION` is 5**, so a cache entry
  rendered before this reads as stale and is re-fetched. The Rust reader
  follows in the same PR, with one oracle case (corpus 148).
- **A title-only abstract section is kept, by decision, and both arms that
  flush one are pinned** (#498). Swift and the cross-platform spec drop a
  section that has a title and no prose, and bmlib keeps it. Measured over
  8,118 served and 97,909 archive articles, 282 / 7,083 such sections label
  the sections that follow in their own `<abstract>`: *Abstract*, *Key
  Points*, *Summary*, a second-language *Resumo*, and nested parent headings.
  Dropping them would merge two abstracts with no marker. The other 298 /
  2,410 head nothing, nearly all a graphical abstract's label, and are kept
  under the same rule. The spec and Swift follow (hherb/bmlibrarian_lite#598).
  The mid-stream arm, at a `<title>` close, used to be pinned by no test.
  **Nothing stored moves.**
- **`bmlib-ffi`'s builds no longer compile the builder's paths into the
  library** (#490). `build-xcframework.sh` builds every slice through the new
  `rust/bmlib-ffi/scripts/with-remapped-paths.sh`, which remaps the bmlib
  checkout, `CARGO_HOME` and the toolchain's sysroot (`--remap-path-prefix`,
  as `CARGO_ENCODED_RUSTFLAGS`); the README runs the Android `cargo ndk`
  build through it too. Every slice used to carry the builder's home
  directory in its panic locations, and two checkouts at different paths
  could never build the same bytes, so a CI rebuild could not be compared
  with the xcframework an app commits. Two more differences went with it:
  Apple slices are linked with a fixed install name, since ld hashed the
  absolute output path into `LC_UUID` (which `install_name_tool -id` keeps),
  and the xcframework's `Info.plist` lists its slices sorted, since
  `xcodebuild -create-xcframework` orders them at random. Measured
  2026-10-18: two checkouts at different paths build the same xcframework
  tree hash and the same Android `.so` files, none holding the home
  directory (35 strings in an unwrapped arm64 `.so`).
- **`lookup_retractions()` reads a PMID by bmlib#470's rule** (#504): it is
  stored and looked up as ASCII digits without leading zeros, so a padded
  PMID on either side matches for rows stored from now on (re-store to
  canonicalise existing rows; every PMID in the 2026-03 export copy already
  is), and a PMID that is not digits raises `ValueError` — whatever the DOI,
  since a DOI-only lookup misses a notice held under the PMID alone —
  instead of returning `[]`, which read as not retracted. Storing such a PMID
  logs a WARNING: nothing can look it up.
- **Europe PMC's injected `<sec sec-type="associated-data">` no longer prints
  the article's supplementary legends and data-availability statement a
  second time** (issue #497). Europe PMC now appends the block it used to
  inject as a `<sub-article article-type="associated-data">` as a `<sec>` at
  the end of `<body>` — a copy of every `<supplementary-material>` and of the
  data-availability section — so each reached `body_sections` and the cached
  HTML twice (PMC12755737: 96 paragraphs, 13 of them copies). The parser
  suppresses it as it suppresses a `<sub-article>`, its own `</sec>`
  included, and by its `sec-type` because that
  value is Europe PMC's and no publisher's: 0 of the 97,909 articles of
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` carry it, and none of
  the local served bundles (downloaded 2025-12) do. In a live draw of 300
  `fullTextXML` documents (2026-10-18, 100 per publication year 2026, 2024
  and 2018, not committed) 41 carried it — 39 of 2026's — every one in
  `<body>`, and diffing the parse against `main` over those 41 removes
  exactly the block's 117 paragraphs and 106 headings, loses no distinct
  paragraph, and moves none of title, DOI, figures, tables, references,
  `has_body` and the abstract. A block inside an article's own `<sec>` —
  none measured — leaves that section whole: the first cut let the block's
  close pop the enclosing section, filing its later prose untitled or under
  the parent's heading (PR #505's review). It is not counted in
  `suppressed_nested_articles`, which stays a count of nested articles, and
  logs at DEBUG. **`RENDERER_VERSION` is 4**, so a cache entry rendered
  before this reads as stale and is re-fetched. The Rust reader follows in
  the same PR, with eight oracle cases. The issue's second article,
  PMC13294358, carries no such block as served today; its +3 in the spike
  matches its three supplementary legends, which the Swift parser drops
  (hherb/bmlibrarian_lite#144). `bmlib.transparency` is not changed: it
  regexes the raw XML, where the block is a copy of text it already scans.
- **Tier 1d fetches Europe PMC's own PDF, not another host's** (issue #494).
  `_extract_free_pdf_url` took the first free `documentStyle=pdf` entry in a
  search hit's `fullTextUrlList` whatever its `site`, and Europe PMC lists
  the free PDFs it found on `PubMedCentral` (NCBI's host) and `Unpaywall`
  (a publisher's or repository's) *ahead* of its own: in a live draw of
  1,400 records (the first cursor page of 200 in each of seven source×year
  strata, 2026-10-18, not committed), all 440 carrying both had the other
  site's first — PubMedCentral in 386, Unpaywall in 54. So the
  `europepmc_pdf` tier fetched another host's PDF, that host's bot wall read
  as Europe PMC failing, and the chain ended before Unpaywall, whose tier
  handles such hosts. Only `site == "Europe_PMC"` is taken now, an entry naming no
  site is refused, and a blank `url` is skipped for a later entry (it was
  returned as `""`). **A PMID-only caller keeps another site's PDF**: Tier 2
  asks Unpaywall by the search hit's DOI when the caller gave none — the
  maintainer's choice, for the MEDLINE record whose only free PDF is another
  site's (1 of 600 in the draw; the other 162 such records were preprints, a
  PMID search never returns and whose callers presumably have a DOI) — so any PMID-only
  call that reaches Tier 2 now makes an Unpaywall request it did not make
  before; Tier 3's link stays PubMed's. **Results move**: `pdf_url` becomes
  Europe PMC's own where a record carries both, and an article whose only
  free PDF is another site's gets `source` `unpaywall` (or the chain goes
  on) where it was `europepmc_pdf`. The PDF-failure rate quoted for
  `europepmc` (0.7%) was drawn with the old extraction and is marked so. `scripts/sample_free_pdf_urls.py`'s access table is keyed
  by `site` too, and marks a row taken as `_extract_free_pdf_url` decides it
  on the entry itself — it re-derived that from the printed labels, feeding
  the `"-"` placeholder back in as a code, so a free label carrying no code
  printed `SKIPPED`. The Rust port follows in the same PR, with
  bmlibrarian_lite's seven cases (its PR 569) and one more in the oracle, and
  its PMID search gains Python's `AND SRC:MED` (#474's query half; the rest
  is #476), since a colliding record's DOI would now fetch another work.
  From PR #502's review: a search hit's DOI that is present and not a string
  is a WARNING and a recorded fault, as a mistyped `pmcid` already was; the
  exhaustion WARNING names a DOI borrowed from the hit; the access table
  marks a free own-site entry with an unusable `url` `NO-URL` rather than
  `SKIPPED` (#79's alarm) and flags a `site` it has not seen; and the PDF
  title sampler's changed population is #503.
- **A Tier 3 result naming no study design no longer replaces a conclusive
  Tier 1** (issue #489, the half of #295 PR #333 left open).
  `QualityManager.assess()` returned whatever `QualityAgent.assess()` gave
  once `use_detailed_assessment` was set, so a reply of
  `{"study_design": null}` or `"unclear"` (which the prompt's rule 3 permits
  where the text is unclear), `"unknown"` or any other label outside the
  design list, or the `unclassified()` sentinel of a failed call turned PubMed's
  *Randomized Controlled Trial* into `UNKNOWN`/`UNCLASSIFIED` (at the model's
  confidence, 0.95 in the issue), and any `min_tier` then filtered the RCT
  out. Such a result is now no answer: a discarded reply is logged at INFO
  naming the paper (the Cochrane pass's low-confidence discard is INFO too),
  the sentinel at DEBUG since its failure was reported at WARNING where it
  happened, and `as_design` names a label outside the mapping at DEBUG. The
  pipeline goes on as if Tier 3 had not been asked — a conclusive Tier 1
  stands, an inconclusive one goes to Tier 2 when it is enabled, and the
  Tier 1 result is returned otherwise. A named design, `other` included,
  still replaces Tier 1. **The same rule closes a sibling** the issue did
  not name: a failed Tier 4 with the default `use_llm_classification=True`
  fell through to Tier 2 and replaced a conclusive Tier 1 with the cheap
  classifier's answer, where the documented rule ("as if
  `use_cochrane_assessment` had not been set") returns Tier 1. Tier 3 still
  does not retry an off-schema design (bmlibrarian_lite PR #568 does): the
  reply parsed, and the system prompt's own rule 3 asks for `null` where the
  text is unclear. The Rust port's `assess()` takes the same rule, and
  `next_tier()` gains a `deep_attempted` argument (a **signature change**;
  no caller outside the crate's tests) so a caller re-entering after a
  Tier 3 naming no design is told what `assess()` does, and its
  `QualityAgent` writes the Python's two WARNINGs, where it discarded the
  error in silence and the fall-through now hides it. **Moves stored
  values** only for an assessment run with `use_detailed_assessment` or
  `use_cochrane_assessment`, and **moves filter results** with them: the
  discarded result's `is_randomized`, `is_blinded` and `sample_size` go with
  it, so a `require_blinding` filter that a `"blinded": "double"` reply with
  no design used to pass now reads Tier 1's or Tier 2's.
- **A blank `identifier` is no cache key** (issue #485, option 1, the
  maintainer's choice of 2026-10-17). `FullTextService.fetch_fulltext()`
  keyed its disk cache on `identifier` whenever it was truthy, so a
  whitespace-only one became a real key shared by every call spelling it the
  same way: a batch passing `identifier=row.doi` handed each blank-DOI row
  the article the first such row cached, as `source="cached"`, with no
  request and nothing above INFO — the one line, *Cache hit (HTML) for …*,
  naming no article. A silent wrong-article result, the worst outcome the
  module has. A blank key now reads and writes nothing, silently, the DOI's
  and the PMID's rule (#475, #478); a padded key is still used as given, so
  no existing entry moves. A key that is not text, or that carries a lone
  surrogate the key's hash cannot encode, is set aside with a WARNING
  naming what else the call goes on with, and the call goes on without the
  cache. A non-empty one of those used to raise `TypeError` /
  `UnicodeEncodeError` out of the call ahead of the cache check and every
  tier; an empty one that is not text (`0`, `b""`, `[]`) was silently no key
  and is now set aside with the WARNING too, as a DOI that is not text is. An
  unusable key cannot be looked up, so given alone it now raises
  `"No identifiers provided"`, and it is not counted on the exhaustion
  report. The PMID/DOI refusal's WARNING names the key only where the call
  uses it, and the key's hash reads the text of a `str` subclass rather than
  calling its own `encode`, which could raise or give every key one digest.
  The Rust port's `fetch_fulltext` had the same `!is_empty()` test and takes
  the same rule in the same change, blank by Python's `str.isspace`. No draw
  has measured how often a caller passes a blank key, so this pins a
  direction.

### Documentation
- **The Rust manual covers every module.** `rust/bmlib/docs/manual/` gains
  pages for `citations`, `context_processor`, `fulltext`, `publications`,
  `quality`, `transparency`, `llm`, `agents`, `templates`, `http` and
  `atomic`, beside `db` and `embed`; every `rust` block is compiled and run as
  a doctest. Writing them found two Rust defects, fixed in the crate's
  CHANGELOG: `sync()` stored a timestamp its own durability rule could not
  read, so every completed day was re-fetched on every run, and a failed
  `atomic_write` left its temporary file behind. The Python manual was audited
  against every entry below, and #571's stale documentation outside it
  (`stream.py`, `CLAUDE.md`, the Rust `llm` module doc and README) is
  corrected.

## [0.11.0] — 2026-10-17

**The largest release bmlib has cut: two months of fixes, most of them to
the JATS parser, and most of those measured against two named public
artifacts** — the 8,118 articles of Europe PMC's served bundle
`PMC10030002_PMC10040000.xml.gz` and the 97,909 of PMC's
`oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` package. `JATSParser` was
dropping content the deposit carried: unsectioned back matter (73.8% of
served articles, #224), front-matter prose (41.3%, #230/#234), every NLM
2.x `<citation>` (1,134,251 back-file references, #390), table footnotes
(45.7%, #124). It was also writing another work's values onto the article:
a related article's title in a notice (#254/#259/#152), and an inline
table's cells spliced into the sentence around it (27.4%, #243). New
fields carry what was never read: affiliations (#145), funding statements
and awards (#257/#284), `elocation_id` (#265), exhibit footnotes (#124),
`authors_truncated` (#406), and undivided names (#120/#140). **Every
rendered cache entry now carries the renderer that wrote it** (#172), so
bmlib's own cache re-fetches what an earlier version rendered.

**Two transparency defects made results wrong for every analysis they
touched.** Every Europe PMC full-text fetch was addressed wrongly and 404'd,
so every open-access paper was scored on its abstract (#184). And
ClinicalTrials.gov had refused bmlib's `User-Agent` since the endpoint was
first called, so posted results were never credited (#194). Beside those,
three new status fields say what became of each step:
`full_text_status`, `trial_results_status` and `pubmed_status`
(#161/#198/#227). A caller's PMID and DOI are checked before any request
(#470/#475).

**`publications` collects bioRxiv and medRxiv again, from a narrower
population** (#325). The preprint sources moved to `/pubs`, which serves
published preprints only, filed under the publication date, and they
revisit a day until it settles. A PubMed day over the 9,999-record session
cap is partitioned rather than refused (#96/#105). A re-fetch that shrinks
is held to the day's peak (#346). Two syncs of one day take turns (#447).
`transaction()` refuses a connection mode it cannot make atomic (#449).
The Rust port's audit fixed a further batch across `llm`, `agents`,
`quality` and `citations`, and the rule-based quality extractors were
recalibrated against a committed corpus (#294/#297/#367/#368).

**This is a minor bump because public APIs break**, which below 1.0 is
semantic versioning's channel for it. Every break is gathered under
*Changed — breaking* below. The per-change argument stays where it was
written, under *Added*, *Changed* and *Fixed*.

**The number cannot answer the data question, and here the data moves
broadly.**

- **Cached full text is re-fetched.** bmlib's own cache does this by
  itself: every HTML or abstract entry an earlier bmlib wrote carries no
  renderer stamp, so it is re-fetched at its next lookup. A downstream that
  stored the HTML itself, or calls `JATSParser` directly, should re-fetch
  or re-parse.
- **Stored transparency results should be recomputed** (#184, #194), and
  `risk_indicators` strings change (#203, #227).
- **The preprint population changes** (#325). On the first sync after
  upgrading, every unsettled completed preprint row is revisited and every
  failed one is retried.
- **`ensure_schema()` adds** the `download_days.peak_count` column and the
  `download_day_parts` table.

### Changed — breaking

Each entry names what a caller sees change; the argument is in the entry
cited. Against 0.10.0, `FullTextStatus`, `TrialResultsStatus` and
`PubMedStatus` are all new, so no change to their members is a break.

**`transparency`**

- **`analyze()` raises for a caller identifier it cannot send** (#470,
  #475). `ValueError` for a PMID that is not ASCII digits once stripped,
  is all zeros, or is a negative integer. `TypeError` for a `bool` PMID,
  for a PMID of any other non-integer type, and for a `doi` that is
  neither `None` nor a `str`. It raises at the entry, before any request,
  even with a usable identifier beside the bad one, and even when analysis
  is disabled. A blank DOI with no usable PMID now returns
  `NO_IDENTIFIER` and sends nothing.
- **`risk_indicators` strings changed** (#203, #227, #195/#206,
  #199/#307), so a downstream string-matching them breaks; read the status
  fields instead.
  - The three *"COI disclosure status unknown (…)"* variants are now one
    string, and a separate line says what became of the full text. That
    moves every analysis that did not scan full text, which is every
    closed-access paper.
  - A determinate result whose PubMed step read no record gains one
    provenance line.
  - *"Registered trial without posted results"* becomes *"Trial
    registration found; posted-results status could not be checked"*
    where ClinicalTrials.gov did not answer, or answered only in part.
  - An unreadable CrossRef `funder` or `message` no longer stores *"No
    funder information in CrossRef"*.
- **`coi_disclosed` is `None` on every `UNKNOWN` result** (#306), where it
  was `True`.
- **`TransparencyResult.from_dict()` refuses a falsy non-string status**
  (PR #469's review). That covers all four status fields, `unknown_reason`
  (shipped in 0.6.0) among them: `0`, `False` or `[]` used to load
  silently as *not recorded*.

**`fulltext`**

- **`FullTextService.fetch_fulltext()` raises where it returned a link
  built from an identifier it could not use** (#472/#478, #475).
  `FullTextError` *"Nothing retrieved and no DOI or PMID to fall back on —
  …"* is raised in three cases, each of which returned a link:
  - an unusable `pmid` given alone, which returned a PubMed link;
  - a DOI that is not text, given alone;
  - a blank or non-text DOI beside a `pmc_id` or `fulltext_sources` that
    retrieve nothing, which returned a `doi.org` link.

  A blank `pmid` or blank DOI given alone raises *"No identifiers
  provided"*. A blank or non-text DOI beside a usable PMID returns the
  PubMed link (`source="pubmed"`) where it returned `source="doi"`. A PMC
  ID passed as `pmid` is used as the `pmc_id`.
- **`FullTextCache.get_html()` and `get_abstract()` return `None` for an
  entry an earlier bmlib wrote** (#172), unstamped or stamped older,
  unless `stale_ok=True` is passed. Entries now open with a
  `<!-- bmlib-fulltext-renderer: N -->` line, which a pre-0.11.0 reader
  serves as part of the HTML.

**`db` and `publications`**

- **`transaction()` raises `TransactionModeError`** (a `ValueError`,
  #449) for psycopg2 with `autocommit` on, for Python 3.12+ `sqlite3`
  opened with `autocommit=` either way, and for any other connection not
  reporting `autocommit is False`. It raises at every level.
  `create_tables()` (and through it `ensure_schema()` and
  `run_migrations()`) and `sync()` at its entry raise the same. A mode
  changed inside a block raises `RuntimeError` as the outermost block
  exits.
- **`sync(recheck_days=True)` raises `ValueError`** (#313), where it ran
  as one day. A boolean OpenAlex `meta.count` or bioRxiv `total` now fails
  its day.
- **`biorxiv` and `medrxiv` read `/pubs`** (#325): published preprints
  only. `publication_date` is the preprint date, and the publication day
  is the new `extras["published_date"]`. A record yields one full-text
  source where it yielded two, and a record with no DOI fails its day.
- **A completed re-fetch can be stored `failed`** (#346, #446): below half
  the day's peak, while the row is not final and inside its refusal
  window. `DownloadDay` gains `peak_count`, and `DownloadDay.from_dict()`
  refuses a malformed one.

**`llm`, `agents` and `quality`** (the Rust-audit batches, PRs #329 and #333)

- **`list_providers()` omits a built-in whose SDK is not installed**
  (#303). `get_provider()` of one raises `ImportError` naming the extra,
  where it said *"Unknown provider"*. `register_provider()` keys the
  registry by the stripped, lowercased name.
- **`BaseAgent.chat_json()` no longer returns a repaired truncation**
  (#299/#300). A response that hit the output ceiling is accepted only if
  it is complete JSON as written. Otherwise it raises at temperature 0 and
  retries above it.
- **`TokenTracker.get_recent_records(0)` returns no records** (#308),
  where it returned all of them, and a negative count raises `ValueError`.
- **Several `role="system"` messages are joined for Anthropic** (#315),
  where only the last was sent.
- **`CochraneStudyAssessment.from_dict()`, `CochraneRiskOfBias` and
  `RiskOfBiasItem` raise `ValueError` naming what is missing.** Stored
  quality rows read back narrowed (a bool or non-finite score reads
  `None`, for example).
- **The extractors' public constants and matches moved** (#294, #297,
  #367). `POWER_CALCULATION_KEYWORDS`, `SAMPLE_SIZE_PATTERNS`, `CI_PATTERNS`
  and `STUDY_TYPE_EXCLUSIONS["rct"]` changed, and the `rct` keywords no
  longer match plurals. `keywords_config={"rct": []}` no longer turns
  `rct` off: pass `patterns_config={}` as well.

**`citations` and `templates`**

- **A blank or `None` author is dropped** (#296), so an inline citation
  and `generate_label()` can change. `DocumentMetadata.from_dict()` reads
  `"authors": None` as no authors, where it raised.
- **`install_defaults()` skips a dangling symlink at a destination** (#73),
  with a WARNING, where it replaced the link.

### Added

- **A stored result says what became of the PubMed step** (#227, second
  half; the first half, a DEBUG line, shipped earlier in this release). The
  PubMed record supplies the `<CoiStatement>`, `<DataBankList>` and
  `<GrantList>` signals no other source gives for a closed-access paper.
  Every path that read no record returned the same empty signals, so a
  stored result could not say whether PubMed was read, asked and unable to
  answer, or never asked. The missing-COI downgrade is free to fire on all
  three. The full-text step beside it has recorded the same distinction
  since #161.
  - **New field** `TransparencyResult.pubmed_status`, a `PubMedStatus`,
    appended last. Its members follow the branches of the step, the
    maintainer's choice over a three-member enum: `read`, `not_asked`,
    `search_failed`, `request_failed`, `no_record`, `book_record` and
    `unreadable`. Branches share a member where they make one claim, and
    members that sound alike stay apart where *"would re-running change
    this?"* answers them differently. `None` means *not recorded*, and every path this version
    writes sets the field, the three early returns included.
  - **On every determinate result, every member but `read` appends one
    provenance line** to `risk_indicators` (an `UNKNOWN` result carries its
    own indicator instead, as for the full text), also the maintainer's choice. It is keyed on the enum,
    subscripted rather than defaulted, and written after every step beside
    the full-text line, so no `<CoiStatement>` retraction can reach it.
  - **An undecodable PubMed body stores `unreadable`, not
    `request_failed`.** `_request_text` returns a `_TextBody` carrying an
    `undecodable` flag instead of folding it into `None`, on the full-text
    read's rule from PR #466: a declared non-text codec, or a `ValueError`
    from the decode, is the remote's bytes. Anything else the read raises is
    this side's failure. An empty 200 body stores `request_failed`, as an
    empty full-text body does since #190.
  - **What moves:** `pubmed_status` on every result, and `risk_indicators`
    for every determinate analysis whose PubMed step read no record — a
    DOI-only analysis of a record carrying no PMID, a preprint above all,
    and a book record among them. How often is unmeasured as a rate: the
    no-PMID branch sends no request, so no `pubmed_efetch` population can
    count it, the sampler's `source_reach` files it under `epmc-only` beside
    an efetch that was made and failed, and its `no-citation` kind does not
    tell a book from an empty set. No score, level or other field moves, and
    `_PubMedSignals` stays private.
  - **`from_dict` refuses a status that is not a string, naming the field**,
    for all four status fields (`unknown_reason`, `full_text_status`,
    `trial_results_status`, `pubmed_status`; PR #469's review). All four
    read `Enum(raw) if raw else None`, so a falsy non-string — `0`, `False`,
    `[]` — loaded as *not recorded* in silence. `null` and `""` still read
    as `None`. Nothing bmlib writes produces such a row.
  - **A PubMed body read that fails on this side of the wire says so.** Its
    WARNING read *"a body that could not be read"* whatever was raised; a
    `ValueError` now reads as a body that *could not be decoded as text
    under the charset it declares*, and anything else as *reading the body
    failed on this side of the wire*, the full-text read's two wordings.
  - **Rust:** the port carries the enum, its wire names and the field's
    serialisation, so `dump_result_dict.py` regenerates, plus `NotAsked` at
    the two early returns. Its analyzer still writes `None` on the
    analysis-built results; that is #468. Its `from_dict` now reads the four
    status fields as Python does: `""` is *not recorded* where it was
    refused, and a value that is not a string is refused where it read as
    *not recorded*. `PubMedStatus` joins the member-parity check against
    Python's table.
  - **Mutation:** 23 mutants over the new guards, all killed; the
    correctness review's own sweep found a 24th surviving (`epmc is None`
    read as falsiness, which would store `search_failed` for a 200 carrying
    `{}`), now pinned by an `epmc={}` fixture. PR #469's review found three
    more the sweep had not run: the refusal of a signal beside a status
    other than `read` was a hand-written disjunction pinned on two of its
    five fields, so deleting any of the other three terms passed the suite.
    It walks `dataclasses.fields()` now, and the test is parametrised over
    every field and every member. Two are
    equivalent by construction and were not run: the carrier's default
    status, since every `analyze()` path that reads the carrier passes
    through the merge first, and the trial-registration fallback's status,
    which nothing reads.


- **An article's structured funding is stored and rendered** (issue #284,
  filed while taking #257 and taken next; the maintainer chose two types over
  a flat one, rendering in #257's own section, and filing the recipient
  separately, **decided on 2026-09-20** with both artifacts measured).

  `<award-group>` and its children had no arm and accumulated nowhere, so
  their text reached the root buffer nothing reads: the funder, the Funder
  Registry DOI and the award number were in no field of `JATSArticle` and not
  in the HTML `FullTextService` caches, with no counter and no line. **It is
  the larger half of the funding disclosure.** Over the 8,118 served articles
  of `PMC10030002_PMC10040000.xml.gz` 3,066 carry an `<award-group>` against
  the 1,367 carrying the `<funding-statement>` #257 models, and over the
  97,909 of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` 49,652
  against 42,295 — so **2,292 served and 27,602 archive articles, 28.2% of
  each, disclose their funding structurally and in no statement**, and reached
  nothing at all.

  **`JATSArticle.funding_awards`** holds a **`JATSFundingAward`** per group —
  `sources` and `award_ids` — and each source a **`JATSFundingSource`** with a
  `name` and an `identifier`. Declared last, so a positional construction
  written before it still works. Both are lists because the content model
  repeats both and publishers deposit both repeats (737 served groups carry
  several `<award-id>` and 15 several `<funding-source>`; archive 13,072 and
  803), and either may be empty as deposited — a group naming a funder and no
  award is 2,211 of the 7,171 served groups and 30,619 of the 117,114 archive
  ones, and one naming an award and no funder 0 served and 84 archive
  (**corrected in PR #289's review**, which read `29,017 served` on both code
  sites, in the manual and here: it cannot be a subset of 7,171, and the
  served counterpart of the other half is a measured zero). A flat model
  would have dropped the second funder of a group, and one award per funder
  would have asserted a funder-to-award pairing the document does not state.
  `identifier` is a **scalar** because no `<funding-source>` on either
  artifact carries two ids (7,187 served sources, 4,181 with exactly one;
  118,023 archive, 47,869 with one), and the `institution-id-type` attribute
  is **not consulted**: its vocabulary is open and its case varies — `doi`
  20,381, `FundRef` 17,327, `funder-id` 5,276, `DOI` 3,334,
  `open-funder-registry` 490 and 1,061 with no type over the archive's ids —
  so a reader gated on one spelling would store no id for most deposits.
  `name` is the `<funding-source>`'s own text, the `<institution>`'s where it
  wraps one and the element's own where it does not (732 served sources and
  46,791 archive ones name the funder bare). The HTML renders each award as a
  line in the **same** `<section class="funding">` as the statements, after
  them: `National Institutes of Health (10.13039/100000002): R01 GM123456`,
  several funders joined with a semicolon and several numbers with a comma.
  Nothing is invented — no label, no placeholder for an absent id (#162's rule
  one field over).

  **A funder named in ordinary prose is untouched, and that is load-bearing
  rather than tidy.** Crossref tags funders as `<funding-source>` in flowing
  prose: 1,699 of them in 503 served articles sit in a `<p>` and 9,708 in
  2,595 archive ones, with `<award-id>` 176 in 50 and 6,281 in 1,832 — and 105
  `<funding-source>` and 96 `<award-id>` sit inside a `<funding-statement>`,
  which is stored text since #257. That pair is the archive's, one count per
  element, and the served artifact holds 0 of each (named in **PR #289's
  review**, where it had read as one count per artifact). So both elements join `_TEXT_ACCUMULATING` **and**
  `_INLINE_ELEMENTS`, `<elocation-id>`'s rule (#265): they take a buffer their
  arm can read and merge it back, where isolating them without the merge would
  have deleted every one of those from the sentence that prints it. Inside an
  `<award-group>` the buffer above is the root one nothing reads, so the merge
  costs that position nothing and the arms need no exception.

  **Routed by owner tests, not by an ambient flag** (#116, the module's most
  heavily argued rule). The Tag Library makes them exact: a `<funding-source>`
  and an `<award-id>` may be contained in an `<award-group>`, a
  `<funding-statement>`, a `<license-p>` or a `<p>`, and an `<institution-id>`
  in an `<institution-wrap>` and nothing else — so only a **direct child** of
  the award group is a field, the other three containers are prose, and a
  funder's id is one only at `award-group > funding-source >
  institution-wrap`. On a valid document the owner test and an ambient one
  agree, because none of those three is admitted inside an `<award-group>`:
  measured **0** disagreements over both artifacts, so it pins a direction.
  What it prevents is a recipient's affiliation id — JATS admits an
  `<institution-wrap>` there — assembled onto whichever funder closed next: a
  **wrong** registry id on a named funder, where the alternative is the blank
  this module refuses to fill by invention.

  `_AwardFrame` is a **stack** though `<award-group>` cannot nest (the Tag
  Library gives it two parents, neither reachable from inside one): expat
  enforces well-formedness alone, so a slot would have been a fifth member of
  #275, and 0 nested groups are measured on either artifact.
  `open_award_groups` joins the audit net, as `TestTheAuditNetIsComplete`
  requires. A refused award is **not counted**, unlike
  `funding_statements_dropped`: nothing here isolates a buffer prose was
  reading, so a group failing the owner test leaves its text exactly where
  `main` left it and a counter would report a loss that did not happen.

  **Blast radius**, by value across two checkouts in one process, 0 articles
  uncomparable, the comparator validated first by reproducing PR #285's own
  `body_sections` 358 and `abstract_sections` 14 against that PR's base. The
  field fills and `html_content` moves in **exactly** the 3,066 served
  articles (7,171 awards) and **exactly** the 49,652 archive ones (117,114) —
  the same counts an independent markup survey read — **no other field moves
  on either artifact**, and **every one of `main`'s HTML lines survives in
  every moved article**, so the change is an insertion throughout. 2,292 and
  27,602 of those articles gain a *Funding* section they never had. A
  downstream holding cached full text should re-fetch.

  **PR #289's review took four more, three of them wrong values rather than
  blanks** — the schema is unreleased, so they were fixed here rather than
  filed.

  *A funder deposited as two `<named-content>` kept its id out of its name.*
  Crossref and Wiley spell the pair that way instead of as an
  `<institution-wrap>`, and `<named-content>` is inline, so both children
  merged into the funder's buffer: `'Horizon 2020 Framework Programme
  10.13039/100010661'`, a string no registry holds, with `identifier` left
  empty — the one field an industry-funding check reads. This is the **only
  half with a live population**: 9 such sources in 4 of the 8,118 served
  articles and 130 in 76 of the 97,909 archive ones, of which 6 in 3 served
  articles and 84 archive ones welded. `_FUNDER_IDENTIFIER_CONTENT_TYPES`
  allow-lists the identifier spellings measured at that position, case and
  both punctuations folded; an unmeasured one falls through to the name,
  which reproduces today's behaviour rather than storing a funder's *name* as
  its registry id. The `content-type` is read although `institution-id-type`
  is not, and the two are not in tension: there the attribute would gate a
  value whose element already says it is an id, here nothing else tells the
  name from the id.

  *A `<support-source>` is a funder.* The content model is
  `((funding-source* | support-source*), ...)`, an exclusive choice, so a
  group using the second spelling carries none of the first. Unread, it filed
  an award with `sources=[]` — which this library's own docstring teaches a
  downstream to read as *the document named no funder*, a positive false
  claim about the deposit.

  *An `<award-group>` in a `<contributed-resource-group>` is the article's
  own.* The Tag Library gives the element two parents and that one is
  admitted in a `<support-group>`, so the path is valid JATS; refused, it
  reached no field, no HTML, no counter and no line at any level.
  `_FUNDING_AWARD_WRAPPERS` is a **separate** constant from the statement's,
  because a `<funding-statement>` is admitted in a `<funding-group>` and
  nothing else.

  All three are **measured 0 on both artifacts** except the `<named-content>`
  one, so they pin directions; a wrong value does not ship on a measured zero.
  The two review findings left open are **#290** (a `<funding-source>`
  wrapping two `<institution-wrap>` welds their names and drops the second
  id — the fix makes the wrap the funder unit, which reaches affiliation
  parsing) and **#291** (`identifier` holds a Funder Registry id in two
  spellings, so a consumer folds them itself; the docstring half is done
  here). Also corrected: the audit line for a stranded `<award-group>` claimed
  every later funder was assembled onto it, which was true of the ambient
  routing this issue's first commit shipped and false of the parent tests that
  replaced it; the push-site comment named the mirror image of the code beside
  it; `<institution-id>`'s arm cited `_NON_PROSE_METADATA`, a set it is no
  member of; and `_ELEMENTS_WHOSE_ARMS_READ_THE_BUFFER` was re-measured at
  **thirty-four**, having missed #257's `<funding-statement>` arm as well as
  this issue's three.

  Mutation: 16 behavioural mutants, verdicts predicted before the sweep and
  all 16 killed, plus a no-op control that survived as predicted. One was
  killed only after the sweep exposed the fixture gap it was written to find —
  the `<award-id>` arm's parent test was unpinned, the prose-inside-an-award-
  group fixture having carried a `<funding-source>` and no `<award-id>`.

  What it leaves: an `<award-group>`'s `<principal-award-recipient>` reaches
  no field (**#288**, filed with its measurement — 2,243 elements in 968
  served articles and 23,450 in 9,445 archive ones), and neither does
  `<award-name>` (2 archive elements) or a supplement's `<issue-sponsor>`
  (1 served, 45 archive), both of which ride on that decision.

- **An article's funding statement is stored and rendered** (issue #257,
  found by PR #256's review; **modelled rather than routed, decided by the
  maintainer on 2026-09-19** with both artifacts measured).

  `<funding-statement>` had no arm and accumulated nowhere, so its text
  reached the root buffer nothing reads. The article's funding disclosure was
  in no field of `JATSArticle` and not in the HTML `FullTextService` caches,
  with no counter and no line. #230's front-matter routing could not see it,
  because a statement is not a `<p>` (1 of 42,611 archive statements holds
  one directly, which is invalid in JATS 1.3, while a `<p>` reached through
  the `<open-access>` or `<fn>` the Tag Library admits there is valid; either
  way that `<p>` still routes as front prose, so such a statement is split
  between the new field and `body_sections`).
  **`JATSArticle.funding_statements`** now holds each one, in document order
  and whitespace-normalised. It is declared after `elocation_id`, so a
  positional construction written before it still works. It is read from a
  `<funding-group>` in the article's own `<article-meta>`, directly or inside
  a `<support-group>` (68 served and 543 archive statements are deposited
  that way). Those are the Tag Library's containers other than a nested
  article's `<front-stub>`, and every statement on both artifacts sits on one
  of the two paths. The HTML renders it as its own `<section
  class="funding">` headed *Funding*, after the body (whose last sections are
  usually the back matter's declarations, #224) and ahead of the figures. The
  heading is this renderer's label for a modelled field, as *Abstract* and
  *References* are, since JATS gives `<funding-group>` no `<title>`.

  **Routing it as front-matter prose was the alternative, and it was
  refused.** It would have joined the run-on rendered under
  `<h2>Abstract</h2>` (#279) and reached no field a downstream could address.

  **Blast radius**, by value across two checkouts in one process, 0 articles
  uncomparable. The comparator was validated first by reproducing PR #280's
  `body_sections` 4,783 against that PR's base. Over the 8,118 served
  articles of `PMC10030002_PMC10040000.xml.gz`, `funding_statements` fills in
  **1,367** (1,390 statements) and `html_content` moves in **exactly those**.
  Over the 97,909 of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` it
  fills in **42,295** (42,608 statements; the 3 empty ones store nothing), and
  the HTML again moves in exactly those. No other field moves on either
  artifact, and no line of `main`'s HTML is lost (a line-subsequence test).
  **Where the publisher repeats the statement in the article's prose, it now
  renders twice**, once in its section and once in that prose — mostly a
  back-matter *Funding* note or section #224 routes, sometimes a body one: 30
  served and 1,082 archive statements (the same count a pre-change
  survey read). A downstream holding cached full text should re-fetch.

  **The statement only, when this shipped.** An `<award-group>`'s funder,
  Funder Registry id and award number reached nothing, and more articles carry
  one (3,066 served, 49,652 archive) than carry a statement. That was **#284**,
  taken in the entry above and in the same unreleased block.

  **A registry id is no longer printed as prose**, anywhere (found by
  this change's correctness review; declined *everywhere* rather than in the
  statement alone, the maintainer's choice with both artifacts measured).
  JATS lets a `<funding-source>` sit inside a statement, and the Crossref
  shape wraps it as `<institution-wrap><institution>…</institution>
  <institution-id>10.13039/…</institution-id>`, so the first cut stored
  `'… Mayo Clinic 10.13039/100000871; …'` (PMC12040519), welded to the name
  where the id comes first. The same weld was already on `main` wherever
  Crossref tags a funder inside an acknowledgement, body paragraph or
  abstract. `<institution-id>` now accumulates and never merges back, except
  under a `<mixed-citation>` (#146) and in a table cell. Diffed against the
  commit before: `body_sections` moves in **358** served and **1,700** archive
  articles, `abstract_sections` in 14 / 88, `funding_statements` in 0 / 26.
  Over the served artifact every change is the deletion of an id (983 ids, 0
  other edits); the archive's changes were not classified that way, but of
  that artifact's 276,073 `<institution-id>` values only 2 are a name rather
  than an id — `'Henan Provincial Department of Education'` and `'Werner
  Siemens-Stiftung'`. Both sat in an `<award-group>` that reached no field when
  this shipped; since #284 they reach `JATSFundingSource.identifier`, so that
  field carries two values naming a funder rather than identifying one.
  The rule is a funder's id and an institution's alike — a ROR id in a
  citation is the same shape — and the deposit's own whitespace around the id
  stays, so `'Mayo Clinic ;'` can remain. **A fourth destination moves and
  this entry did not name it** (found while measuring #284 against this
  commit, with the same comparator): `authors` moves in **1** served article,
  eLife's `PMC10032659`, whose consortium `<collab>` encloses a
  `<contrib-group>` of ROR-identified members — so the name read
  `'RECOVER Mechanistic Pathway Task Forcehttps://ror.org/002pd6e78Infectious
  Disease Division…'` and now reads the consortium's name and its members'
  institutions without the ids. The rule is the one stated above and the new
  value is the better one; only the count was short.

  **A statement that is not the article's own is counted, not dropped in
  silence** (found by this PR's second review round). The buffer that isolates
  the statement is also what stops it merging into the prose around it, so a
  statement failing the owner test was a blank where `main` printed it: an
  `<ack>`'s `<p>` read `'We thank X.'` and not `'We thank X. Funded by the
  NIH.'`. `funding_statements_dropped` counts it and `_audit_parse` reports it
  once per article at WARNING — `attributions_dropped`'s rule, a blank this
  module argues for earning a line, where merging an unowned statement back
  would put a disclosure in the front-matter run-on this issue decided
  against. It owns only the drops that are drops: a `<mixed-citation>` claims
  every descendant (#146) and a table cell is filled by `characters()`
  directly (#243), so both hold the text with or without the arm, and a
  statement declined with the metadata around it is not content. Every
  position it can reach is invalid markup, measured 0 on both artifacts, so
  no line fires today.

  Mutation: 11 mutants for the field, verdicts predicted before the run and
  all matching, 10 killed — the survivor is making the element inline, an
  equivalent mutant because the buffer above a `<funding-group>` is the root
  one nothing reads, and the comment at the site says so — plus 4 for the
  counter, all killed.

- **An article's and a reference's `<elocation-id>` is stored** (issue #265,
  found by PR #263's review).

  JATS deposits `<elocation-id>`, an electronic locator such as `e0123456`,
  *in place of* a page range, and nothing in `jats_parser` read it. So an
  article paginated that way stored no locator at all — `pages` blank, and the
  journal line `FullTextService` caches reading `J 12(3) (2024)` — and neither
  `JATSReferenceInfo.formatted_citation` nor the rendered reference list printed
  one for a reference paginated that way. **`JATSArticle.elocation_id`** and
  **`JATSReferenceInfo.elocation_id`** now hold it, each declared last with a
  `""` default so a construction written before them still works. The
  article's is read at `<fpage>`'s owner path (`front > article-meta`), so a
  `<related-article>`'s, `<product>`'s, `<related-object>`'s or citation's
  `<elocation-id>` is not the article's. A reference's comes from its first
  citation element, like every structured field (#149), and only as a direct
  child of it, so a `<related-object>` or `<related-article>` nested in the
  citation does not lend the reference its locator.

  **Not folded into `pages` or `first_page`**, which a downstream reads and
  formats as a page range. **Rendered where there is no page range**: the
  journal line prints `J 12(3): e0123456 (2024)`, and `formatted_citation` and
  the reference list print `15(3):e0230000`. Three rules keep what was printed
  before wherever the locator adds nothing trustworthy:
  - **A page range wins where both are present.** 92 served and 340 archive
    references deposit both, and there neither element is reliably the
    locator: the `<elocation-id>` is, among other shapes, the `<fpage>`'s own
    value, a DOI or PII, an issue number or supplement suffix, or the true
    article number beside an issue deposited as `<fpage>`. No such reference's
    rendering moves.
  - **A locator alone does not displace the deposited `citation`.** Where the
    `<elocation-id>` is the only component a renderer would print, both
    renderers print `citation`. In `PMC12019704` a depositor put a title inside
    `<elocation-id>`, and a first cut printed it without the access date and URL
    around it. "Would print" is narrower than "populated": an `<issue>` prints
    only after a `<volume>`, so a reference tagging an issue and a locator
    defers to `citation` as well. The same displacement for every *other* lone
    component is pre-existing and filed as #268.
  - **Several `<elocation-id>`s in one citation are one locator only when each
    continues the last**: no other element closed between them, and the
    citation prints them as one run — nothing at all between them in a
    `<mixed-citation>`, whose whitespace is typeset, and nothing but whitespace
    in an `<element-citation>`, whose whitespace is indentation. 6 of the
    406,553 archive references carrying one in their first citation element
    deposit more than one: five split one locator across adjacent elements
    (`e8` `1` `72` `1` for `e81721`), and one repeats it, which is stored once.
    A part that does not continue leaves the first and is **reported once per
    article at `WARNING`**, since in an `<element-citation>` it is then in no
    field; that line fires on 0 articles in either artifact. The article's own
    arm is last writer, as `<fpage>`'s is, except that an empty
    `<elocation-id/>` does not blank the value before it.

  And **a locator no volume or issue precedes is printed bare**: the journal
  line prefixed it with `: ` regardless, so 158 served articles already rendered
  `<em>J</em> : 100-101 (2024)`, and 10 served and 1,005 archive articles would
  have rendered `: e0123456`.

  `<elocation-id>` joins `_TEXT_ACCUMULATING` so its arm reads its own text, and
  `_INLINE_ELEMENTS` so that text still lands where it did before: a
  `<related-article>` in a `<p>` or an `<article-title>` keeps its locator in the
  sentence. (A `<mixed-citation>` merges it back through its own rule, #146.)

  **Diffed against `main` with both checkouts in one process** on the final
  revision. Every public field is compared with the new keys removed. The
  branch's HTML, re-rendered with every `elocation_id` cleared, is checked to be
  byte-identical to `main`'s, allowing only the bare-locator journal line. Every
  reference whose rendering moved is checked to contain `main`'s rendering as a
  subsequence, so none lost text:

  | | served: 8,118 of `PMC10030002_PMC10040000.xml.gz` | archive: 97,909 of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` | `PMC000xxxxxx` (3,028) | `PMC001xxxxxx` (27,515) |
  |---|---|---|---|---|
  | articles storing an `elocation_id` | 4,869 (60.0%) | 81,934 (83.7%) | 710 | 5,455 |
  | references storing one | 8,549 in 1,209 articles | 406,553 in 39,449 | 16 in 4 | 924 in 564 |
  | `formatted_citation` and reference item moved | 8,457 in 1,206 | 406,211 in 39,440 | 16 in 4 | 923 in 563 |
  | journal line moved | 5,027 (158 of them a bare page range) | 81,934 | 710 | 5,455 |
  | HTML moved | 5,399 (66.5%) | 85,887 (87.7%) | 710 | 5,455 |
  | every other public field | 0 | 0 | 0 | 0 |

  The references moving are exactly those storing an `elocation_id` and no
  `first_page`, less, in the archive, the 2 whose locator is all that was
  tagged (the served artifact has none). Every HTML move
  is the journal line or a reference item, and no parse raised or logged an
  ERROR on either side. **A downstream holding cached full text should
  re-fetch**; this rides the unreleased batch that already asks it to.

  **Reviewed and mutation-tested, in three rounds.** A correctness, a claims and
  a test-coverage review ran before the PR and found four defects — the
  lone-locator displacement, the nested related work, the non-adjacent join, and
  the `<elocation-id>` in prose that accumulation alone would have dropped — and
  eleven overstated, misnamed or stale claims. A second claims review found a
  fifth defect, the adjacency test blind to an `<element-citation>` (a child
  keeping its text in a buffer of its own leaves no trace in the citation's),
  so a part now also needs no other element to have closed since the last; it
  also corrected comments crediting inline membership with keeping the locator
  in `citation`, which `_inside_mixed_citation` does. The sweep then ran 38
  mutants and a control, all killed. **PR #269's review** found three more,
  all fixed: the lone-locator rule counted `<issue>`, which no renderer prints
  without a volume, so an issue beside a lone locator printed the locator alone
  where `main` printed the citation, and the test meant to pin each field
  asserted only "not the deposited string", which the bare locator satisfied;
  the join read whitespace aside in a `<mixed-citation>`, joining `e1 e2` into
  `e1e2`; and four guards no test pinned. The rule is now held to both
  renderers' output by a walk over every field of the dataclass, the refused
  part is counted, and a 24-mutant sweep over the fixes killed every mutant. The
  fixes were diffed against the PR's previous head on all four artifacts and
  move **nothing** — neither the HTML, the article's title, volume, issue,
  pages, year, DOI, journal or locator, nor any reference's locator,
  `formatted_citation` or `citation`, in any of the 136,570 articles
  — and the instrument was first shown to reproduce the served column of this
  entry's table against `main` (4,869 articles, 8,549 references in 1,209,
  HTML 5,399). The buffer-reading net's inventory
  (`_ELEMENTS_WHOSE_ARMS_READ_THE_BUFFER`) was re-measured at twenty-eight,
  `elocation-id` the only addition. The Swift and Kotlin ports in
  `bmlibrarian_lite` read no `<elocation-id>` either (filed there as issue 272).

- **Cell text that reaches no table leaves a line** (issue #245, found while
  measuring issue #243). `<array>` is JATS's *non-floating* tabular structure —
  tabular markup with no `<table-wrap>` wrapping it — and bmlib models none of
  it, so no `_TableBuilder` opens and no `JATSTableInfo` is ever built. Defined
  by the wrapper's absence and not by the absence of a `<table>`, which is what
  the arm tests: JATS admits a `<table>` inside an `<array>`, and such a cell
  reaches the counter too. Until #243 that text still reached the buffer
  above the cell: the enclosing `<sec>`'s, where it was discarded, or the
  enclosing `<p>`'s, where it was spliced into the sentence. Isolating the
  cell's own buffer makes the loss total in the second shape too, which is the
  right direction by this module's standing preference — a blank beats a wrong
  value (#116, #162) — and is what earns the counter rather than an excuse,
  `refused_apparatus_prose`'s rule.

  `cell_text_dropped` counts the *cell*, never the character, and a cell that
  carried nothing costs nothing; `_audit_parse` reports it once per article at
  WARNING. **Measured by the counter itself**: 355 cells in 8 of the 8,118
  served articles of `PMC10030002_PMC10040000.xml.gz` — 173 of them in 3
  articles inside a `<p>`, the only shape where the loss was ever visible, and
  the other 182 in 5 articles inside a `<glossary>`, where they were already
  being discarded, so there the counter reports a loss that is pre-existing and
  was silent — and **248,720 cells in 6,726** of the 97,909 archive
  articles of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`. Every one
  is an `<array>`'s on both artifacts, so the log line names that as the
  measured cause and not as a claim about the document in hand. Nothing stored
  moves.

  **The counter is keyed on no builder being open, which is narrower than "no
  table received this cell".** An `<array>` deposited *inside* an open
  `<table-wrap>` routes into that builder instead, splicing a phantom row into
  a table the publisher never wrote that way and taking the silent branch. That
  is pre-existing and filed as issue #247 rather than fixed here; it measures 0
  of 8,118 served and 0 of 97,909 archive articles, so "every one is an
  `<array>`'s" describes what this arm has seen and not where an `<array>` may
  sit.

  **The two renditions disagree by roughly seventy-fold on this population** —
  0.1% of served articles against 6.9% of archive ones — and the two draws are
  different accession ranges, so rendition and corpus cannot be separated here.
  The served figure is the one that sizes the priority, being the bytes
  `FullTextService` is fed.

  **The counter and the deposit survey close on both artifacts.** Served, they
  agree outright at 355 in 8. On the archive the markup walk finds 251,362
  unwrapped cells, of which 2,141 are blank and 501 more, in 115 articles,
  carry their text only inside a child that takes a buffer and does not merge
  it back — so that text never reaches the cell's buffer. **Nor is it lost on
  either artifact**: every one of those children resolves to a `<p>`, whose own
  arm files the text (ahead of the enclosing sentence, which is #147's routing
  question and not a loss). That is a direction rather than a guarantee — a
  child with no arm at all, a `<list-item>` say, would be dropped here with
  nothing counted, and measures 0 on both. The remaining
  **248,720 in 6,726** is the counter, to the unit and to the article. A gap
  between two of bmlib's own counts is a defect in one of them until it is
  explained; this one was 2,642 wide before it was measured.

- **A footnote block's own heading and image are counted when they are
  dropped** (issue #238, filed by PR #237's review). #124 made an exhibit's
  footnote a destination, and two things deposited in the same block still
  reached nothing with no counter and no line: a `<table-wrap-foot>`'s or
  exhibit `<fn-group>`'s own `<title>` — *"Note:"*, *"Fontes:"* —
  refused by the `<title>` owner rule (#125, #130), and a `<graphic>` the
  footnote matter owns, refused by `_graphic_owner`'s opacity (#127). Both
  refusals are rules this module argued for, so **both drops stay** and each
  is counted and reported once per article at WARNING — `refused_apparatus_prose`'s
  rule, that a loss the module chose earns a line rather than excusing one.
  Folding the heading in as the block's lead, the shape #124 and #228 took for
  a marker and a term, is refused: a heading belongs to the *block* and the
  block is a list of notes, so the fold would either put a heading in the list
  as if it were a note or weld it onto the first note's marker and break the
  one `split` the #124 decision promises — a *wrong* value where the
  alternative is a blank, this module's standing preference. `docs/DECISIONS.md`
  records it.

  **Scoped by a deposit survey, and every exclusion has a home elsewhere.**
  The heading counter is keyed on the block's own `<title>` — parent
  `<table-wrap-foot>` or `<fn-group>` — *and* on the owner walk finding an
  exhibit, and the two guards keep different populations out: the parent a
  `<list><title>` inside a note (dropped by the same rule wherever the list
  sits), the walk every `<fn-group>` heading belonging to no exhibit — an
  unsectioned `<back>`'s, which issue #231 (below) now recovers as that
  container's own section heading rather than dropping, and a sectioned one,
  which is #125's own residual and was dropped with no counter and no line
  until PR #239's review filed it as #240. The image counter is keyed on an owner
  that *is* the footnote matter, because of the 329 footnote-matter
  `<graphic>` in the archive artifact 319 (in 70 articles) are an
  `<inline-formula>`'s — issue #175's population, a formula deposited as an
  image — and 3 a `<boxed-text>`'s, against **7 in 4 articles owned by the
  `<fn>`**; an ancestor test would have pooled all three under this issue's
  name, and every owner outside the three sets is #244's residual. **It
  counts deposits**: an `<alternatives>` pair is one image in two encodings
  and reads 2, the unit the survey counts, and its line says *graphic
  deposit(s)* rather than claiming two images. **An empty deposit costs
  nothing on either counter** — `<title/>`, a `<graphic/>` with no href —
  the rule every sibling makes, since nothing was read and the line would
  state a loss that did not happen; the first cut counted both. The block's
  own `<label>` is still dropped uncounted and is #235's.

  **Measured by the counters themselves**: **0 and 0 over the 8,118 served
  articles** of `PMC10030002_PMC10040000.xml.gz`, the rendition bmlib is
  fed, and over the 97,909 archive articles of
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` 7 headings in 4 articles
  and 7 graphic deposits in 4 — every archive heading a
  `<table-wrap-foot>`'s reading *"Note"*, *"Note:"* or *"Fontes:"*, none
  empty. The *scoped* deposit survey and the routing tally agree to the unit
  on both counters; the issue's unscoped whole-document walk agrees for the
  image (7) and not for the heading (8). The same run re-reads
  `footnote_markers_dropped` at its recorded 0 on both artifacts. **Nothing
  stored moves**: the counters add two log lines and no value.
  Eighteen mutants, seventeen killed, each by the fixture written for it —
  the three guards on each arm (empty deposit, parent or owner test, exhibit
  walk), the abstract-exhibit route, `fn-group` refused as an owner, both
  block-set members, a double increment on each counter, the audit lines
  chained, cross-gated and removed, and the image line's unit reverted. The
  survivor widens the block set to the container set, which only an
  `<fn><title>` JATS does not admit could tell apart, and is documented as
  such rather than pinned.

  **PR #239's review found four surviving mutants and two false claims**,
  all fixed above — the audit lines were independent `if`s no fixture held
  both of, the abstract-exhibit route was exercised and unpinned, `fn-group`
  as an image's direct owner was unpinned, and four documents attributed the
  `<back><fn-group>` exclusion to the parent test, which cannot make it. It
  also found five defects older than this change, each verified by parse and
  filed rather than fixed here: a sectioned `<fn-group>`'s heading dropped
  uncounted (#240), a `<graphic>`'s `<alt-text>` welded into the surrounding
  prose (#241), `<inline-graphic>` having no handler at all (#242), prose
  around an inline `<table-wrap>` absorbing the cell text (#243), and a
  `<graphic>` owned by anything but an exhibit or its footnote matter
  dropped uncounted (#244).

- **An exhibit's footnotes reach the exhibit, and the marker with them** (issue
  #124). `JATSFigureInfo` and `JATSTableInfo` gain a `footnotes: list[str]`,
  filled from a `<table-wrap-foot>`'s `<fn>` prose, from an `<fn-group>` — which
  JATS admits in both exhibits and **neither artifact deposits inside one**, 0 of
  8,118 served and 0 of 97,909 archive, so that member is spec-driven and
  unexercised rather than observed — and from the loose `<p>` deposited after the
  last marked note. `to_html()` prints them as a `<div class="fn-group">`
  after the exhibit. Nothing collected them before: the `<p>` handler drops
  exhibit internals so a cell is not printed twice, which is right for a cell
  and wrong for a note, so a table's abbreviation expansions and its per-table
  funding and disclosure notes reached nothing at all.

  **The marker is folded into the note rather than modelled**, `"a — Adjusted
  for age."`. `<sup>` is an inline element flattened into the surrounding cell,
  so the rendered body still reads `12.3a` and with two footnotes the mapping
  back is otherwise unrecoverable — a reference to nothing, which is issue
  #116's *"a swallowed marker is not a blank"* one element down, and the shape
  issue #228 settled one container over for a definition's `<term>`. #116 is
  what discarded the marker, correctly, because there was nowhere to put it;
  there is now. The separator is measured on **this** population rather than
  borrowed: of the 16,947 footnote paragraphs the markup survey reads in the
  served artifact, **2**
  contain `" — "`, against 47 containing a spaced hyphen and 4,133 a colon —
  so the em dash collides an order of magnitude less often than either
  alternative, and a consumer wanting the marker separately can split on it.
  The issue priced this as *"a `footnotes: list[str]` on both, plus
  `to_dict()`/`from_dict()` and the HTML renderer"*; neither exhibit model has
  ever had those methods, so a third of the predicted work is not there.

  **Which exhibit a note belongs to is an ancestor question, and both halves of
  the walk are load-bearing.** `_owning_exhibit_footnote` walks outward from
  the closing element and answers with whichever it meets first. Stopping at
  the exhibit keeps a `<back><fn-group><fn>` — the article's own
  competing-interest statement, which issue #224 routes to the article — out of
  whatever figure happens to be open. Requiring the footnote container *before*
  the exhibit keeps an exhibit nested inside another's footnote from inheriting
  it, and that is the half the sibling Swift port got wrong: routed on a
  parser-wide footnote **depth**, the counter still stands at the outer table's
  depth while an inner `<table-wrap>` is parsed, so the inner table's own cell
  `<p>` takes the footnote branch and is rendered twice, once in the cell and
  once below it (bmlibrarian_lite#173). A depth cannot answer a question about
  the *innermost* exhibit. Nesting measures **0 in both artifacts**, so that
  half pins a direction rather than a population — the standing this module
  gives its other structural nesting rules.

  **The caption is asked first, and that ordering is a rule.** A `<fig>` or
  `<table-wrap>` opened inside a footnote ends the owner walk on its own, so
  the two destinations can only overlap under a caption-carrying element bmlib
  does not model — a `<supplementary-material>` or `<media>` inside an `<fn>`.
  Asking the footnote first would file that element's legend as the enclosing
  table's note, a *wrong* value where the alternative is a blank; asking the
  caption first keeps `_append_caption_text`'s standing rule unconditional,
  that text inside a caption belongs to that caption's owner and to nobody
  where the owner is unmodelled. Measured **0 of 8,118 served and 0 of 97,909
  archive**, so nothing stored moves and the rule is kept for what it prevents.
  Both orderings passed the whole suite until a fixture was written for the
  overlap — it was a surviving mutant, not a reasoned choice, and it is
  recorded as one.

  **A marker read for a note that deposits no prose is given back and
  counted.** Left pending it would fold into whatever footnote prose arrived
  next — one note's marker printed on another, silently — which is #228's own
  hazard one container over and takes the same remedy `_DefinitionFrame.term`
  takes at `</def-item>`. `footnote_markers_dropped` reports once per article
  at WARNING, the `rejected_spans` granularity. **The counter is wholly
  prospective and says so**: 1 of the 10,763 `<fn>` inside an exhibit in the
  served artifact carries no prose, and 11 of 137,735 in the archive, and every
  one of those twelve carries no marker either — so it reads **0** over both
  artifacts. A direction, not a rate, which is the standing the audit's own
  predicates are given.

  **Two counts of an `<fn>`'s `<label>` differ by scope, not by disagreement.**
  3,102 of the served artifact's exhibit footnotes carry a marker (39,349
  archive); issue #235's table records 5,891 served labels owned by an `<fn>`,
  which counts **every** `<fn>` including the back-matter and author-notes ones
  that belong to no exhibit. Both are right and each now names its element set
  — the `<aff>`-against-`<aff>`+`<corresp>` correction PR #236's review had to
  make, avoided in advance this time.

  **Blast radius, diffed against `main` over all 8,118 served articles of Europe
  PMC's `PMC10030002_PMC10040000.xml.gz`.** Notes appear in **3,707 articles
  (45.7%)** — 16,935 of them, 2.37 MB, of which **2** are on a figure rather
  than a table — and `html_content` moves in exactly those 3,707, so **a
  downstream holding cached full text must re-fetch**. Everything else is
  unmoved by construction and measured to be: prose, section titles,
  `abstract_sections`, figure and table captions, `references` and `has_body`
  move in **0**, and 0 paragraphs are gained or lost. The archive artifact
  agrees on shape and scale — **190,198 notes in 45,099 of the 97,909 articles
  of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` (46.1%), 277 of them a
  figure's** — measured as a routing tally rather than diffed. The one counter
  that moves is `definition_terms_dropped`, **1,510 → 1,444 in 8 served
  articles and 10,394 → 9,468 in the archive**: a
  `<def-list>` deposited in a `<table-wrap-foot>` used to route nowhere and be
  counted as a loss, and it is now folded and filed like any other definition.
  That is the 66 the #228 entry below records as *"in a `<body>` float"*, and
  it is this change's population rather than that counter's now.

  **Two instruments were wrong, and each was caught by a count that would not
  close.** The blast-radius harness read `f.footnotes` unguarded on both sides,
  so **6,961 of 8,118 `main` rows errored** and the join reported them as
  errors rather than as a diff — visible only because the error column was
  non-zero, which is the harness-is-an-instrument lesson the #224 and #228
  entries below both record. And the markup survey that sized the population
  **over-counts by 12**: a footnote may deposit a `<def-list>` inside a `<p>`,
  and a subtree walk counts that wrapper once as itself and again as its
  definitions, whose text is all it has. The parser's own tally — 16,935 — is
  the honest one, which is why it is quoted above and the survey's 16,947 is
  quoted only for the separator, a question about the deposit rather than about
  the routing. The 12 are where #228's fold is visible inside a note:
  `"AICc — Akaike information criterion adjusted for small sample size"` where
  the subtree walk reads `"AICcAkaike information criterion…"`.

  **Mutation: 15 mutants over the walk, the fold, the two arms, the container
  set and the renderer.** The first sweep left six survivors and every one was
  a fixture gap rather than dead code. Three are worth carrying. A
  `<fn-group>`'s own heading — *"Notes"*, *"Abbreviations"* — cannot be
  separated from a note's marker by any fixture where the note carries a marker
  of its own, because the note's `</label>` overwrites the leaked heading before
  prose arrives; only an unmarked note inside a headed group separates them.
  The unspent-marker guard has the same shape one arm over: a second note
  carrying its own marker masks the leak. And `<fn-group>`'s membership in the
  container set is invisible wherever a `<table-wrap-foot>` or an `<fn>` is also
  in the walk's path, so it takes a loose `<p>` in a *figure's* group to pin it.
  Two more: `</fn>` asks the walk with the closing element included, which only
  a figure's `<fn>` can show, since a table's has `<table-wrap-foot>` above it
  either way; and the caption-first ordering above. All 15 die now.

  **Review of PR #237 found two live defects the sweep could not reach, and
  both were in what the walk did *not* ask.** A cell did not end the owner
  walk, so an `<fn>` deposited inside a `<td>` set the container flag and the
  walk carried on outward to the `<table-wrap>` — while `characters()` had
  already written that text into the open cell, `append_cell_text` being gated
  on `in_cell` alone. The note was then rendered **twice**, in the cell and
  again in the footnote block, in the string `FullTextService` caches. That is
  bmlibrarian_lite#173's own symptom reached by a different route, and the
  exact invariant the `<p>` branch's own comment claimed unconditionally. And
  the `</label>` arm assigned `pending_footnote_label` directly, so a second
  `<label>` in one `<fn>` displaced the first marker with nothing counted, and
  an **empty** one erased a good marker outright — `""` is the slot's absent
  spelling, so `</fn>` found nothing to give back either and the note rendered
  unmarked against a body still reading `12.3a`, silently. That is the `<term>`
  arm's defect forty lines down in the same method, whose comment already names
  the rule: *"a rule resting on a remembered content model is the rule this
  module keeps being caught by"*. Both populations measure **0 of 8,118 served
  and 0 of 97,909 archive**, so each pins a direction, which is the standing
  this entry already gives its nesting and caption-order rules.

  **And the documented way to recover a marker did not work.** `" — "` is also
  `_DEFINITION_SEPARATOR`; issue #228's fold runs first, so a `<def-list>` in a
  `<table-wrap-foot>` emits `"BMI — body mass index"` with no marker at all.
  Measured on what the parser **emits**, which is the population the advice is
  about: **68 of the 16,935 notes, in 10 of the 8,118 served articles**. The
  separator choice stands — it was measured on the deposit and is right there —
  but `models.py` and the manual told a consumer to split unguarded and now
  say not to. The marked-and-folded case, ambiguous either way, measures 0.

  **Four further mutants survived the whole suite**, each moving a stored value
  or a counter: taking the *outermost* exhibit rather than the innermost, which
  is the walk docstring's own headline claim; answering with the wrong exhibit
  *kind* where a figure and a table are both open; counting a note towards
  `body_paragraph_count`, which flips `has_body` on an exhibit-only body and
  would end the retrieval chain on an article with no prose; and reversing the
  mirror's branch order in `_prose_reaches_output`, which under-reports a real
  formula loss. Nine tests close them and the two defects above; all twelve
  mutants die. Six documentation figures were corrected at the same time,
  including four sites quoting the superseded survey count as the parser's own
  tally, and issue #238 records what an exhibit footnote still loses in
  silence.

- **A partly-answered posted-results check is no longer stored as a finding**
  (issue #206). `TrialResultsStatus.PARTLY_ANSWERED` is the sixth member, and
  the schema addition is free rather than cheap: `trial_results_status` is
  itself unreleased (issue #198), so this rides the recompute issues #184 and
  #194 already force. After the release it would cost a second one.

  `_check_trial_registration` walked the paper's ClinicalTrials.gov accessions
  and set `answered` on the **first** one that replied, so a single reachable
  *"no results"* outvoted any number of unreachable ones. And
  `MAX_TRIAL_IDS_TO_CHECK` sliced an unbounded list — `_parse_pubmed_signals`
  collects every ClinicalTrials.gov accession that is a well-formed NCT id —
  with no log line, no indicator, and no test of the analyzer's truncation
  (`tests/test_api_failure_sampler.py` did reference the constant; the wider
  claim first written here was false, PR #225's review). Either
  way `"Registered trial without posted results"` was stored about a paper
  whose remaining accessions bmlib had never reached, and one of those may be
  the trial with results. That is issue #194's class of false claim, narrowed
  by PR #195's tri-state rather than closed by it — the same shape as
  correcting the `User-Agent` narrowing #194 without making the `bool` honest.

  **The cap and the unanswered accession are one question**, so they are one
  member: both mean *"bmlib did not ask about every accession"*, and while
  either is true the finding has not been earned. They share
  `_INDICATOR_RESULTS_NOT_CHECKABLE` for the reason `REQUEST_FAILED` and
  `NOT_CHECKABLE` already share it — the claim a human can act on is
  identical and it puts nothing in ClinicalTrials.gov's mouth. Which cause it
  was reaches an **operator**, not a stored field: raising the cap is an
  action. *"Would re-running change this?"* — the question that does earn a
  member elsewhere — **does** discriminate here, `no` for the cap and `yes`
  for an accession that did not answer, and the first statement of this
  reasoned about the cap alone and generalised to the member, which is issue
  #191's own defect (PR #225's review). What rules a split out is that the
  walk computes `unestablished = dropped + asked - answered`, a **sum**: one
  paper can have both causes at once, so splitting would need three members or
  a second field. The residual — a downstream cannot ask *"retry, or change
  the config?"* of the stored value — is filed rather than argued away.

  **It sits on the unanswered side of the partition, and that is the
  load-bearing half.** `trial_results_compliant` is what both known
  downstreams render; `False` under `is_answered` `True` reads as *"the trial
  fell short"*, which is the unearned sentence issue #198 exists to stop
  being published.

  **The measurement decided which half mattered, and reversed the issue's own
  emphasis.** Over the 30 papers naming an accession in the 2026-09-08
  trial-enriched sampler draw, a partly-answered check is **1 of 30** and the
  cap truncates **8 of 30** — so the half that was entirely silent is the
  larger one. Read the 1 as a **floor**: that draw predates PR #213's
  correction of `TrialCheck.answered`, which counted HTTP 200 where bmlib
  counts a non-`None` return and so deflated exactly that row, while the
  truncation count derives from `found > probed` and is unaffected — which is
  why the comparison rests on the 8 (PR #225's review). The cap still bounds
  the requests; a truncated walk that did not find posted results now WARNs,
  naming how many accessions were skipped, what the cap is, and **which
  accessions they were** — the last being what raising the cap recovers, and
  what gives the line a subject. That line is gated on the walk not having
  concluded `POSTED`, because a posted result settles the paper and the
  accessions behind it cost nothing — and only the **cap** gets a line, four
  of the five ways an asked accession fails to answer already having one from
  `_request`. The fifth does not: `_json_bool` refuses a wrong-typed value in
  silence, which is issue #226 (issue #209's residual at the one site where it
  decides a stored status), and the comment claiming universal
  coverage is narrowed rather than the absence licensed by a false premise.
  How far the accession-count distribution runs past three is still
  unmeasured; `scripts/sample_api_failures.py` records each paper's count
  before the cap, so a run would answer it with one more report line.

  **PR #225's review found six further defects in this change and in the one
  below, all fixed here.** A **repeated accession** made the cap report a
  truncation that lost nothing and retract a finding ClinicalTrials.gov had
  made: `<DataBankList>` is `(DataBank+)`, so one paper naming one trial twice
  is well-formed input, and `_parse_pubmed_signals` collected the entries
  verbatim where the funders tuple twelve lines below already deduplicated and
  `_find_trial_ids` has since issue #202. Deduplicated at the parser, so the
  sampler's own truncation count is not inflated by repeats either. The
  **book branch** matched a `<PubmedBookArticle>` anywhere and was tried
  first, so a legal mixed set reported an article record at DEBUG on the
  strength of its neighbour — children now, and every child. Four mutants
  survived the whole suite and now die: deleting `root.tag ==
  _PUBMED_RECORD_SET_ROOT` (which let an empty `<eFetchResult/>` be reported
  as an empty `PubmedArticleSet` NCBI never sent), emptying
  `_PUBMED_SIGNALS_LOST`, passing `""` for the `pmid` at the one call site
  (so the whole point of the signature change was unpinned end to end), and
  substituting `len(ct_ids)` for `dropped` in the new WARNING. The first cut
  of the constant's own test asserted `_PUBMED_SIGNALS_LOST in message`, which
  the mutant satisfies vacuously — this repository's *"a log assertion must be
  unique to the line"*, turned on the assertion written to enforce it.
  `PARTLY_ANSWERED` gained the `analyze()`-level test every other member has,
  and `is_answered` gained the generic partition guard its `FullTextStatus`
  twin has carried since issue #161. Three stale counts and the misdated
  figure above were corrected in the same pass.

  **What moves:** for a paper whose results check was partial,
  `trial_results_status` moves `NOT_POSTED` → `PARTLY_ANSWERED` and
  `risk_indicators` swaps *"Registered trial without posted results"* for
  *"Trial registration found; posted-results status could not be checked"*.
  **No score moves** — neither indicator feeds the score, which a test
  asserts rather than reasons — so a reader diffing stored results should see
  no number change. One existing test asserted the reverse and is reversed
  with a comment saying so: it pinned the reading `answered = True` on the
  first reply encodes, which is what the issue is about.

- **The sampler probes the address it categorises** (issue #216, from PR
  #213's review). `scripts/sample_api_failures.py` only — no library code and
  nothing stored moves; the deliverable is the measurement, and it is what
  licenses the issue #188 fix below.

  That script categorised how bmlib *would* address each record's full text
  and never built `{EUROPEPMC_REST_BASE}/{accession}/fullTextXML`. So the
  finding issue #188's remedy rests on — *"the bare `id` 404s, three of
  three, against a `pmcid` address serving 53 kB"* — was a spot check quoted
  in four files beside a committed table that could not produce it, and the
  404's own DEBUG level rested on a hand-taken 200-probe draw in the same
  position. `europepmc_fulltext` is now the sixth endpoint: one request per
  record that offers an address, ~50 on the default draw.

  **What the script probes and what bmlib asks are two names.** They
  coincided until issue #188; a table keyed on what bmlib *asks* would then
  stop measuring the very thing that licensed the refusal, so
  `PROBED_CATEGORIES` follows the record's own offer and `id-not-an-address`
  stays a probed row.

  **Two cross-tabulations over one set of probes**: by address category, with
  both `id`-fallback categories split by `source` (issue #188's own split);
  and by `isOpenAccess`, which bmlib does not read but issue #188's second,
  larger population turns on. Recorded, not acted on — a gate narrowed on a
  floor silently loses an article that would have been served.

  **`id-only` is gone and did not become either new name.** It counted every
  record addressed by its bare `id`, which issue #188 splits into the
  accession that serves and the PMID that cannot; keeping the name for either
  half would have made a published figure mean something else without
  changing, which is this repository's own scar. Any figure quoted against
  `id-only` predates the split.

  The full-text body's shape is deliberately two values, `served` and
  `empty` — everything past that in `_fetch_europepmc_fulltext` is a
  *judgement* about the document, and an instrument does not import the
  predicate under test. And that endpoint keeps its shape table under a rule
  of its own: `shapes_reportable`'s *"a probe that reached no body is as
  uninformative as a throttled one"* was written for five endpoints at which
  a non-200 is close to unheard of, and here the 404 is the finding. That was
  the instrument's own first run reporting ERROR and flipping the exit code
  on a clean draw; the rule is withdrawn for that endpoint by a named set and
  for nothing else.

  **First run of the committed code** (2026-09-09, 123 + 60 records at the
  documented defaults; the run before it, on the pre-fix instrument, is what
  exposed the shape-rule defect above): `europepmc_fulltext` 52 probed,
  **46 not served (88.5%, all 404)**; 6 bodies served, **0 empty**, which is
  issue #190's population measured for the first time at 0 of 6.

  **That 88.5% is over every address *offered*, and is not the 404 branch's
  own denominator** — 43 of those 46 are addresses the issue #188 entry below
  stops bmlib sending. Over the addresses it still sends the same draw
  measures **3 of 9** not served, `[12.1%, 64.6%]`, and the two intervals do
  not overlap. The report prints that population as its own row since PR
  #219's review; before it the pooled share was the only served share on the
  page and four documents quoted it as the level's evidence.

  **PR #219's own review found six more.** The pooled share above is the
  largest and is corrected in place. Beside it: `_EUROPEPMC_ACCESSION_RE`
  folded no case, and the endpoint is case-insensitive — `pmc4154587` and
  `ppr1301373` each serve 200 with bytes identical to the uppercase form
  (2026-09-09), so a case-sensitive test refused an address that *serves*,
  which is the failure that guard's own comment calls worse than the request
  it saves; `FullTextStatus.NOT_ATTEMPTED`'s docstring still enumerated three
  causes and named the WARNING of the one nearest the new one, in a file the
  diff did not touch; `AddressProbe.served` meant HTTP 200 where
  `_fulltext_kind` splits a 200 into served and empty, so the address table
  and the shape table reported one probe two ways (0 empty of 6, so nothing
  published moved); a probed category no record offered now prints
  `NO POPULATION HERE` rather than vanishing, `id-accession` having drawn
  nothing; three live guards survived mutation and now die; and the test
  helper built an `id-accession` carrying `"ID-1"`, a state
  `_addressability` cannot produce, which `RecordAddressing` now refuses.
  Filed rather than fixed: issues #220, #221, #222 and #223. The address rows
  are quoted under the issue #188 entry below. Two further readings ride
  along: `pubmed_efetch` served `no-citation` for **50 of 60** bodies — the
  one silent branch of that step, now issue #218 — and `crossref`'s `funder`
  key was absent in 71 of 73 records, so the funder coercers issue #199 added
  are reached by a small minority of bodies.

- **A stored result now says what happened, once per claim** (issues #198,
  #202 and #203, all three from PR #195's review).
  `TransparencyResult.trial_results_status` is a new field carrying a new
  public enum, `TrialResultsStatus`; `risk_indicators` gains a provenance line
  and loses two indicator strings.

  **The posted-results flag was a bare `bool` for four claims** (issue #198).
  `trial_results_compliant` is `False` when ClinicalTrials.gov said no results
  are posted, when every request for the paper's accessions was refused, when
  the registration is in a registry ClinicalTrials.gov has no answer for, and
  when there is no registered trial at all. `risk_indicators` distinguishes
  three of those in prose — but prose is a list a downstream string-matches,
  and both known downstreams render the flag instead, which is how issue #194
  published *"Registered trial without posted results"* about every registered
  trial for a release.

  `TrialResultsStatus` is `FullTextStatus`'s argument (issue #161) one endpoint
  over: `POSTED` / `NOT_POSTED` are ClinicalTrials.gov's own answers,
  `REQUEST_FAILED` is nobody answering, `NOT_CHECKABLE` is a registration it
  has no answer to give for, and `NOT_REGISTERED` is nothing to ask. The
  grouping to branch on is `is_answered`, mechanised as a partition over two
  named sets so a member added later must choose a side. The last two share an
  indicator string and stay separate members because *"would re-running change
  this?"* differs, which is what results being cacheable makes worth storing.
  The flag stays as the compatibility field, `__post_init__` holds the pair to
  agreeing, and `None` means *not recorded* — no path this version writes
  leaves it unset, so `None` keeps meaning *legacy row*.

  **One indicator string carried two claims, and the retraction took both**
  (issue #203). Three branches wrote *"COI disclosure status unknown (…)"*
  whose parenthetical said what became of the full text — *"(full text
  unavailable)"*, *"(full text served but not usable)"*, *"(EuropePMC lookup
  failed)"* — and all three were in `_INDICATORS_RETRACTED_BY_PUBMED_COI`. A
  PubMed `<CoiStatement>` refutes the COI half and says nothing about the
  other, so a result could reach HIGH with a tier downgrade whose only
  human-readable line was a COI **success**, up to 30 points missing and
  nothing saying why. That is issue #193's own complaint, reintroduced through
  the retraction set.

  The issue names the outage branch; the other two have the same shape and the
  same consequence, so all three are split. The COI claim is now one line,
  *"COI disclosure status unknown"*, and what became of the full text is a
  **provenance line keyed on `FullTextStatus`** — one per member, appended
  once after every step has run, which puts it structurally beyond the
  retraction rather than merely absent from its set. Keying it on the enum
  also makes the prose as precise as the machine-readable half: *"(full text
  unavailable)"* was a claim about Europe PMC and false for `REQUEST_FAILED`,
  issue #191's defect surviving in the prose. Every member must have a line or
  be a named exclusion (`ANALYZED` is the exclusion), which
  `test_every_status_says_what_happened` pins — and the lookup is
  **subscripted**, so a member listed in neither collection raises rather than
  costing the result one line in silence.

  `NOT_ATTEMPTED`'s line says only that **no full-text request was made**. It
  read *"EuropePMC holds no open-access full text for this article"*, which
  that member's own third cause — a record carrying `inEPMC == "Y"` and no
  address for the text — contradicts outright, so the fix had reintroduced
  issues #187/#190/#191's defect in its own prose half. Keyed on the enum the
  line can only be as precise as the member, so a member covering three causes
  gets the claim true of all three; splitting the third out is issue #207.

  **This moves stored `risk_indicators` for every analysis that did not scan
  full text** — a much larger population than the outage case, since it
  includes every closed-access paper: the COI line's text changes and a
  provenance line is added. A downstream matching either string has to be
  updated, and should read `full_text_status` instead.

  **A failed Europe PMC search was re-issued** (issue #202). `_find_trial_ids`
  documented that it reuses the record `analyze()` already fetched *"so the
  same search is not issued twice per document"*, and decided that with
  `if data is None` — which is exactly what a **failed** search returns. So
  during an outage the identical failing search went out twice, and since the
  failure gained a log line in PR #195, an operator counting Europe PMC
  failures double-counted every document. Rather than thread a sentinel
  distinguishing the two `None`s, the fallback is deleted: `_find_trial_ids`
  is a module-level function over the record, with no client, so the promise
  is structural — a trial id scraped out of an abstract bmlib never received
  is not a thing that can happen. PubMed's `<DataBankList>` accessions are
  untouched, so a record with a structured accession still gets its results
  check during an outage. `scripts/sample_api_failures.py` follows it to
  module level and loses the analyzer instance it held only for this.

- **Every dropped API response now leaves a line, and an outage no longer
  looks like an answer** (issue #193, from PR #192's review, plus issue #194,
  found while measuring for it). `FullTextStatus.SEARCH_FAILED` is a new
  member; `TransparencyAnalyzer` gains a `_request` helper the five
  request-making helpers share.

  Five methods — `_query_crossref`, `_query_europepmc`, `_query_pubmed`,
  `_query_openalex` and `_check_trial_results` — each wrapped their request in
  `except Exception` → `logger.debug` → `return None`. Two silences of
  different kinds:

  - a **`_BUG_TYPES` member held at DEBUG**, which is issue #187 unfixed in
    five more places: a `TypeError` from a client that is not what the code
    assumes is bmlib being wrong, kept at a level nobody enables;
  - **a non-200 falling off the end with no line at any level.** Not a level
    problem but an absence — the `except` catches only raises, so a 429, a
    503 or a 403 simply reached `return None` and there was no DEBUG line for
    an operator to turn on.

  `_query_europepmc`'s copy is the one that gated PR #192's whole fix.
  `analyze()` calls `_check_europepmc` only when the search returned a record,
  so in a Europe PMC outage the search 503s, the full-text step is never
  reached, and the result stores `NOT_ATTEMPTED` — documented *"No request was
  made"* — at HIGH with `tier_downgrade_applied`, out of zero log lines.

  **`SEARCH_FAILED` splits that case out.** `NOT_ATTEMPTED` says no request was
  made *and Europe PMC's own answer is why*: it never claimed to hold full
  text, or it answered with no record. During an outage it answered nothing,
  so the old value put a claim in Europe PMC's mouth — issues #187/#190/#191
  exactly, one step up the call chain. The new member is not a refusal
  (nothing was served) and `test_every_status_chooses_a_side` is what made it
  pick a side. `is None` rather than falsiness decides it: a 200 carrying an
  empty object *is* Europe PMC answering, and that stays `NOT_ATTEMPTED`.
  Beside it, a fourth COI indicator — *"COI disclosure status unknown
  (EuropePMC lookup failed)"* — goes into `_INDICATORS_RETRACTED_BY_PUBMED_COI`,
  the set written for exactly the hazard of a fourth line being added to the
  appending site and not the retracting one. (Issue #203, above, then split
  that line in two: the parenthetical is a claim a `<CoiStatement>` does not
  refute, so retracting the whole of it took the outage off the record.) `risk_indicators` carried **no
  COI line at all** on this path, so a HIGH verdict with a downgrade carried no
  stated reason for the finding that drove it. (Not "was empty": CrossRef and
  PubMed can both append on the same path, and the reproduction recorded above
  is one in which CrossRef answered — corrected in PR #195's review.)

  **ClinicalTrials.gov has been refusing bmlib since it first asked** (issue
  #194). `analyze()` sets a `User-Agent` on its client, overriding httpx's,
  and that header is refused at ClinicalTrials.gov's edge with a bare 134-byte
  `403 Forbidden` page. `_check_trial_results` returned `False`, which in a
  `bool` is indistinguishable from *"this trial posted no results"* — so
  `SCORE_RESULTS_POSTED` (15) had never been awarded to any paper,
  `trial_results_compliant` was `False` on every result, and *"Registered
  trial without posted results"* was stored as a false claim about every
  registered trial analysed. Measured 2026-09-06 over thirteen header shapes:
  only the five carrying the token `python-httpx` serve 200 — `curl/8.7.1`,
  `python-requests/2.31.0`, `Python-urllib/3.11`, `Go-http-client/2.0`,
  `PostmanRuntime/7.37.0` and a browser string are all refused, and six
  alternating rounds of bmlib's header against httpx's default gave 403/200
  six times of six. `_user_agent` now **appends** httpx's own token to bmlib's
  identification rather than replacing it: CrossRef and NCBI both ask a caller
  to say who it is, and it is not a fiction — bmlib *is* httpx here. That is a
  live-only property **no test can hold**, which is why the whole suite missed
  it; `scripts/sample_api_failures.py` is the guard.

  **The levels are measured, and the measurement is what earns them.** The new
  sampler draws 180 records stratified over source × year (MED/PMC/PPR ×
  2024/2014/2004, preprints 2024/2019/2014) and 60 more for the
  separately-drawn trial population, addressing and heading every request
  exactly as this module does. It read **0 non-200s at all five endpoints** —
  CrossRef 0/73, Europe PMC search 0/180, PubMed efetch 0/60, OpenAlex 0/73,
  ClinicalTrials.gov 0/53, upper bounds 2.1%–6.8%. So no status is the
  ordinary outcome anywhere here, every non-200 warns, and the five
  `_ORDINARY_STATUSES` sets are empty **as a measurement** rather than as a
  default — pinned by `test_no_endpoint_claims_an_ordinary_status_today`, with
  the mechanism itself exercised separately so five empty sets are not untested
  wiring. The contrast is `_fetch_europepmc_fulltext`'s 404, where 81 of 81
  non-200s were 404, and the 404 is separately the majority outcome of that
  module's own gate (88 of 150 in a stratified draw) — two denominators, both
  needed, neither implying the other; over the 200-probe draw the 81 are
  40.5%. That is what earned DEBUG (the endpoint answers 500 in the 404's
  place since #457). Read the zeroes as upper bounds, not
  as proof: the population is *identifiers bmlib is handed*, which come from
  indexed records, and a caller passing an invented DOI is outside the draw.
  The ClinicalTrials.gov row is also the live confirmation of #194: 53 of 53
  serve under the corrected header, against **ten probes** on the old one — six
  alternating rounds and four accessions, all 403. Those ten are the whole of
  what was measured on the old header; an earlier draft said "the same draw
  against the old header is 403 for every probe", which claims 53 probes
  nobody took and which the sampler has no switch to take (PR #195's
  review).

  Levels: **ERROR** for a `_BUG_TYPES` member, with `exc_info`, since that can
  only mean bmlib is wrong (`jats_parser`'s level for the identical claim);
  **WARNING** for a raised request, for a non-200, and for a 200 whose body
  will not decode — the last being the remote's failure and not ours, which is
  the side `_BUG_TYPES` deliberately puts `ValueError` on, `json.JSONDecodeError`
  being one. Nothing re-raises: `analyze()` wraps none of these steps, so each
  must swallow its own request or one dead API costs the analysis.

  Two smaller corrections ride along. `_check_trial_results` used to reach
  `.get()` on a JSON body that might not be an object, so a list came back as
  `False` — a *finding* — through an `AttributeError` swallowed at DEBUG; it
  now tests the type. And the CrossRef, OpenAlex and ClinicalTrials.gov URLs
  are module constants (`CROSSREF_WORKS_URL`, `OPENALEX_WORKS_URL`,
  `CLINICALTRIALS_STUDY_URL`) beside `EUROPEPMC_REST_BASE`, together with the
  `Accept` header (`JSON_ACCEPT_HEADERS`), so the sampler provably probes what
  the analyzer requests rather than a restated literal — which is how issue
  #184 lived a whole release.

  **PR #195's review found four things the above did not reach, and they are
  part of this entry rather than a follow-up.**

  *Correcting the header did not make issue #194 honest.* It narrowed the
  false claim from *always* to *whenever ClinicalTrials.gov does not answer*,
  because `_check_trial_results` still returned a `bool` and its caller turned
  `False` into `"Registered trial without posted results"` — a persisted claim
  about the trial — for a 404, a 403, or a body that would not decode.
  Reproduced three ways: one accession 404ing, and a two-accession mix in
  which the refused one is the one *with* results. It is now a tri-state
  (`True` / `False` / `None`), and the caller distinguishes three outcomes:
  results posted, asked-and-answered-no, and **not one accession answered**,
  which gets `"Trial registration found; posted-results status could not be
  checked"` — the line a registration in another registry already gets,
  because the claim is identical and it puts nothing in ClinicalTrials.gov's
  mouth. **This moves stored values again**: a paper whose ClinicalTrials.gov
  requests all fail now carries the second indicator instead of the first.
  `TransparencyResult.trial_results_compliant` is still a bare `bool` at this
  point, so it is `False` for both — recorded in `docs/DECISIONS.md` as a
  deliberate residual, and taken as issue #198 above, in the entry at the top
  of this section.

  *The fix for issue #187 was reproduced, one layer above itself.*
  `_request_json` and `_request_text` each kept a bare `except Exception`
  around the decode and WARNed unconditionally, so a response object bmlib was
  wrong about — no `.json` at all — printed as *"CrossRef answered 200 with a
  body that is not JSON"*: a `_BUG_TYPES` member dressed as a claim about the
  remote, which is exactly the defect `_request` was given the two-level split
  to prevent. All three sites now share one `_report_swallowed_exception`,
  because the second copy of a rule is the second place to get it wrong.

  *PubMed was the one endpoint of five whose unusable 200 stayed invisible.*
  `_request_text` returns `""` for a 200 carrying nothing and `_check_pubmed`'s
  falsy test could not tell that from a request already reported, so an empty
  body was dropped in silence; a body that was not parsable XML logged at
  DEBUG, the level `_request_json`'s own docstring argues "names the wrong
  stage". Both WARN now. Not cosmetic: empty signals mean no `<CoiStatement>`,
  so nothing in `_INDICATORS_RETRACTED_BY_PUBMED_COI` is retracted and the
  missing-COI downgrade can fire — issue #193's own justification, applied to
  the path it did not take.

  *The non-200 line claimed a consequence it could not know.* It ended "that
  component is not scored", which was true for CrossRef and OpenAlex and wrong
  for the rest — a refused ClinicalTrials.gov request *manufactured* a scored
  finding, and a failed Europe PMC search gates the whole full-text step. The
  shared helper now reports the request only, and `analyze()` states what the
  outage cost, naming `document_id` and the points.

  And several comments were corrected against the code they describe. The
  unreachable-API early return still said `NOT_ATTEMPTED` was the only status
  reachable there, which this very change falsified and its own test refutes —
  dangerous less as a wrong claim than as a licence to substitute the literal
  and reinstate #193 on the one path the issue opens with. `_request`'s
  reachability comment said the flag used to be set *after* the body was read,
  which `git show main` refutes: all four helpers already set it before.
  `is_refusal`'s docstring enumerates the non-refusal side by hand and was not
  updated when `SEARCH_FAILED` joined the frozenset, while the manual was —
  now pinned by `test_the_docstring_names_every_non_refusal`.

- **`scripts/sample_api_failures.py` measured a request bmlib does not make,
  and its draw was not the one its numbers describe** (PR #195's review). Four
  corrections, all of which weaken or move the evidence the log levels rest
  on:

  - **Two of five endpoints were probed bare.** `probe()` had no `headers`
    parameter, so CrossRef and OpenAlex never received the
    `Accept: application/json` the analyzer sends — the same class of error as
    issue #194, one header over. And `_search_params` added a `pageSize` the
    analyzer never sends, on the endpoint whose failure gates issue #193's
    whole fix, while its docstring claimed to be "in the shape
    `_query_europepmc` sends". The draw's page size is now `_draw_params`,
    where it belongs to the draw.
  - **The client was not the analyzer's.** `timeout=45.0` and
    `follow_redirects=True` against the analyzer's 15.0 and httpx's default
    `False`, so a 3xx — which `FullTextStatus.REQUEST_FAILED` names explicitly
    as an outcome — was a 200 to the sampler and a dropped response to bmlib,
    and a 20-second response was a success here and a `ReadTimeout` there. The
    script could not observe the one status class the module documents.
  - **The default draw was 144 records and every table says 180.** `150 // 9`
    is 16, the invocation that produced 180 was recorded nowhere, and a reader
    re-running the documented command got a third number. `DEFAULT_TARGET` is
    180, the per-stratum count rounds up as `sample_jats_exhibits.py`'s does,
    and the default is now the committed draw.
  - **The trial population could be reshaped in silence.** `probe_trials`'
    efetch *builds* the ClinicalTrials.gov population rather than measuring
    it, and a non-200 there printed nothing, counted nothing and could not
    reach the exit code — so the headline share could not be told from a
    population thinned by NCBI throttling, which is the bias `trial_ids_for`
    exists to balance. It is reported and counted now, and `main` exits
    non-zero on it.

  Two type invariants close the rest. `ProbeOutcome` refuses an outcome
  `probe()` cannot produce — the test file was building two of them, including
  a success carrying no status — and `DrawnRecord` refuses a record with
  neither identifier, which `probe_record` used to turn into the literal
  `EXT_ID:None` and probe into the Europe PMC denominator, a request bmlib
  would never make entering the population that sets that endpoint's level.
  The headline label reads "not served" rather than "non-200", since the count
  includes exception outcomes that carry no status.

  **What it costs a downstream.** A stored result computed during a Europe PMC
  outage read `not_attempted` and now reads `search_failed`, and carries a COI
  indicator it did not carry before; `risk_indicators` is persisted, so that is
  a visible change. A downstream branching on the member rather than on
  `is_refusal` has to widen. **The #194 half moves scores**: any paper with a
  registered trial that has posted results now gains `SCORE_RESULTS_POSTED`
  (15) and loses the *"Registered trial without posted results"* indicator, so
  `transparency_score` and `risk_level` can both move, in the favourable
  direction. **Any downstream holding stored transparency results for papers
  with registered trials should recompute them.** How many papers that is has
  not been measured.

- **An attempt that got no answer now says so, instead of blaming Europe PMC**
  (issues #187, #190 and #191, all three from PR #185's and PR #189's reviews).
  `FullTextStatus.REQUEST_FAILED` is a new member, and `NOT_SERVED` narrows to
  exactly the HTTP 404.

  `NOT_SERVED` is documented as *"Requested and not served"*, and since #161 it
  is determinate, machine-readable and persisted — so each of three outcomes
  reaching it stored a claim about Europe PMC that Europe PMC never made:

  - a **bmlib defect** on the request line — a `TypeError` from a client that
    is not what the code assumes, an `httpx.InvalidURL` from an `ext_id` that
    arrived as a non-string — swallowed at DEBUG and filed as a Europe PMC
    absence (#187);
  - a **429, 503 or 403**, stored identically to the 404 whose ordinariness is
    the entire measured basis for the DEBUG level. `cache_results` defaults
    `True` and there is no retry or `Retry-After` handling anywhere in the
    package, so an outage window cached a corpus of absences indistinguishable
    from legitimately closed-access papers, each having silently lost up to 30
    points (#191);
  - an **empty HTTP 200 body**, which reached the *entirely nested* branch —
    `_strip_nested_articles("")` returns `""`, falsy but not `None` — and
    stored `ENTIRELY_NESTED`, an `is_refusal` outcome, logging the
    self-contradictory *"is entirely nested articles (0 bytes served)"*. The
    caller then persisted *"COI disclosure status unknown (full text served
    but not usable)"* for a response that carried no document: #161's own
    class of stored dishonesty, one branch it did not reach (#190).

  `REQUEST_FAILED` is the honest answer to all three — the attempt produced no
  document **and Europe PMC did not say it holds none**, which is what a 404
  says and nothing else here does. Both are `is_refusal` `False`, nothing
  having been served, so the two paths that used to read `NOT_SERVED` keep
  the *"full text unavailable"* indicator unchanged. **The empty body does
  not**, and that is the point of #190 rather than a side effect: it used to
  read `ENTIRELY_NESTED`, whose `is_refusal` is `True`, so it carried *"full
  text served but not usable"* — a claim about a response that carried no
  document. `risk_indicators` is persisted, so this is a stored-value change
  a downstream can see. ("The indicator is unchanged for every one of them"
  stood here until PR #192's review; it was true of two paths of three.)
  `test_every_status_chooses_a_side` is what forced the new member to pick a
  side rather than defaulting into the wrong one.

  **Measured, and each number names its draw.** 200 live probes of
  `fullTextXML` on 2026-09-05, stratified by source (MED/PMC/PPR) and
  publication year and addressed exactly as `_check_europepmc` addresses them
  — a cursor page being a contiguous block, an unstratified draw of
  `IN_EPMC:Y` read 48% 404 where a stratified one read 3% (PR #189). 119
  served, 81 non-200, and **81 of the 81 were 404**: so the DEBUG level is now
  measured over the whole of what its branch takes, where before it
  generalised past its own draw, and a non-404 is the ordinary outcome of
  nothing — 0 of the 81 non-200s, which is the eligible denominator (the
  other 119 served, so they could not reach that branch); a floor rather than
  a proof that Europe PMC never emits
  one. Of the 119 served, **0 carried an empty body**, the smallest being
  2,622 bytes and the median 85,925, so #190's fix is carried by the branch it
  was landing in being wrong for it rather than by a rate. Whether Europe PMC
  ever serves an empty 200 is **not measured**; the local corpora cannot
  answer it, the importer that built them having possibly discarded failures
  (#183's caveat).

  Levels, each argued at its branch: DEBUG for the 404 alone (since #457
  also a 500 for a record listed `isOpenAccess: N`); WARNING for a
  non-404, a raised request and an empty body; **ERROR** for a request raising
  a `_BUG_TYPES` member, which can only mean bmlib is wrong — the level
  `fulltext/_parse_audit.py` fixes for the identical claim. It **does not
  re-raise**, which was #187's other option: every network step in the module
  swallows its own request so one dead API cannot cost an analysis (`analyze()`
  itself wraps nothing, which is why each step must), `fulltext/service.py` —
  the precedent #187 itself cites — reports a `_BUG_TYPES` member and
  *continues* rather than raising, and making this step alone fatal would
  change what a public `analyze()` may raise while `_check_crossref`'s
  identical defect stayed swallowed. The ERROR level is `jats_parser`'s
  precedent and **not** `fulltext/service.py`'s: four documents said that
  module reports a `_BUG_TYPES` member *at ERROR*, and it does not —
  `_warn_swallowed_bug` routes through `_warn_once`, which is
  `logger.warning`, and the module contains no `logger.error` at all. It is
  the precedent for reporting-and-continuing, which is what the argument
  needs. Corrected in the review of PR #192.
  `_BUG_TYPES` is restated rather than imported, as the
  nested-article element set is, and the two copies are pinned as agreeing by
  `TestTheRestatedBugTypesMatchTheOtherModules` — a rule enforced by prose is
  not enforced.

  **What it costs a downstream:** a stored result that used to read
  `not_served` for a 503, a timeout or an empty body now reads
  `request_failed`; one that used to read `entirely_nested` for an empty body
  now reads `request_failed` and no longer carries the *"served but not
  usable"* indicator. Nothing moves for a 404, which is 81 of 81 non-200s in
  the draw above. No score, risk level or COI value moves on any path.

  **No released corpus is affected.** `FullTextStatus` itself is unreleased —
  #161 added it in this same `[Unreleased]` block — so no published version
  of bmlib has ever written `full_text_status` at all, and the narrowing of
  `not_served` to the 404 cannot be read back into anyone's stored data. The
  two meanings never ship apart, which is why `analyzer_version` is not
  bumped: only a corpus written from unreleased `main` between #161 and this
  change can hold a `not_served` that meant a 503, and it is not
  distinguishable from a 404 there. Raised in PR #192's review as a
  migration question; this is the answer.

- **A refused full text now leaves a trace in the stored result** (issue #161,
  from PR #159's own review). `FullTextStatus` — exported from
  `bmlib.transparency` and carried on `TransparencyResult.full_text_status` —
  records what became of the full-text attempt: `NOT_ATTEMPTED`, `NOT_SERVED`,
  `ANALYZED`, or one of the four refusals (`TRUNCATED`,
  `UNTERMINATED_MARKUP`, `UNCLOSED_REGION`, `ENTIRELY_NESTED`), with
  `is_refusal` for the grouping rather than an enumeration at each call site.

  Before it, several outcomes were indistinguishable in anything a caller
  stored: a non-200, a document bmlib could not segment, and one that was
  entirely nested articles all reached storage as `full_text_analyzed=False`
  and the indicator `"COI disclosure status unknown (full text unavailable)"`
  — **false** for the refusals, where Europe PMC answered HTTP 200 with a
  document. Results are cacheable (`TransparencySettings.cache_results`) and
  driven concurrently, so a refusal was stored, permanent and unmarked, while
  the score lost up to `SCORE_COI_DISCLOSED + SCORE_DATA_FULL_OPEN` = 30
  points — enough on its own to reach HIGH against the default
  `score_threshold=40` and set `tier_downgrade_applied`. *"Which of my stored
  results were computed without the full text I was served?"* was answerable
  only by grepping logs and re-joining identifiers to a corpus. The same
  argument `publications/` made for `FetchResult.note` -> `SyncReport.notes`.

  The field mirrors `unknown_reason` throughout: **declared last** for
  positional stability, serialised by value, and read defensively so results
  persisted before it existed still load — while a present-but-unrecognised
  value raises, since a member this version does not know about is a result it
  cannot interpret. `None` means *not recorded*, never `NOT_ATTEMPTED`: a
  legacy result may perfectly well carry `full_text_analyzed=True`, and
  reading that back as a determinate "nothing was attempted" would be the
  worse answer. `__post_init__` enforces the one direction it can — when the
  status is set, `ANALYZED` if and only if `full_text_analyzed`.

  The prose half moves with it: a served-and-refused document now reports
  `"COI disclosure status unknown (full text served but not usable)"`. Plus
  the two smaller things the issue names — `document_id` threaded into every
  refusal WARNING, the only field joining a log line to a stored result, and
  each message quantified with the bytes served (`len(resp.content)`, not
  `len(resp.text)`: the latter is characters, and the number exists to be
  compared against a `Content-Length`).

  All three of the COI lines written while the status is undeterminable are
  retracted together when PubMed supplies a `<CoiStatement>`, from one named
  set (`_INDICATORS_RETRACTED_BY_PUBMED_COI`). The refused line was added to
  the site that appends it and not to the site that retracts, so a
  served-and-refused full text with a PubMed statement stored *"status
  unknown"* beside *"disclosure found"* against `coi_disclosed=True` —
  permanently, in a persisted field, which is this issue's own failure mode
  inside the fix for it. `is_refusal`'s two sides are named sets and the
  partition is asserted, so a member added later cannot default to *not a
  refusal*; and no path this version writes leaves `full_text_status` at
  `None`, which is what keeps that value meaning *legacy row* alone.

  A record claiming `inEPMC="Y"` and carrying no `source`/`pmcid` to address
  it by now WARNs instead of passing silently as an ordinary closed-access
  paper.

- **Both JATS corpora are redrawn from a named public artifact, and the walk
  is scoped the way the parser is** (#138, closing over #132 and #158). Every
  exhibit figure in this file, in `CLAUDE.md`, in `docs/manual/fulltext.md`
  and in `jats_parser.py`'s comments has moved, and each moved for **three**
  reasons at once — a different sample, a different rendition, and a scoped
  walk — so no movement below may be attributed to any one of them, the
  scoping least of all, since it is the only one whose effect the corpus
  records (`unscoped`).

  *The sample is now re-derivable.* `scripts/sample_jats_exhibits.py --package`
  draws deterministically from a PMC OA baseline package, so a reader
  reconstructs the identifier list from `(packages, window, target, seed)`,
  all four of which the corpus records. Both committed corpora are 1,000-article
  draws at `seed 0` — 997 of the recent window served and all 1,000 of the
  back-filled one:
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` for 2023-2025 and
  `oa_comm_xml.PMC002xxxxxx.baseline.2025-06-26.tar.gz` for 1996-1998. The
  windows they replace were live stratified draws counted back from *today*,
  which named a sample nobody else could take — #132.

  *A candidate is dated by a regex, and the first one silently excluded an
  attributed `<year>`.* `<year>` legally carries `@iso-8601-date`,
  `@calendar` and `@content-type`, and the pattern required a bare open tag —
  so an attributed one made the article undated, and an undated article is
  **undrawable**: absent from the candidate pool, never counted as
  unmeasured, exit 0. Measured over `PMC012xxxxxx`: 17 of 97,909, every one
  `<year iso-8601-date="2025">`, every one inside the recent window, and 14
  of the 17 one contiguous journal block (PMC12085917-PMC12085930), so
  publisher-clustered rather than random. That is the same silent,
  publisher-correlated loss the whole-member read is required for, reached by
  another route, so the recent window was **redrawn** rather than documented
  as a limitation: 97,668 candidates, and the undated population now measures
  0 of 97,909 and 0 of 122,576. The back-filled package carried none and its
  corpus is untouched. Each corpus also records `unmeasured_causes` beside
  its `unmeasured` count, in the vocabulary the rendition artifact already
  used — the recent one's three are all `europepmc_unavailable`; the
  back-filled one predates the field, filling it meaning a redraw of a window
  the year fix does not touch.

  *The bytes are not the package's, and that was the plan's own premise
  disproved midway.* A baseline package holds an **archive** rendition;
  `FullTextService` feeds the parser Europe PMC's `fullTextXML`; and the two
  differ on exactly the cited populations: `last_is_thumb` **differs in 156
  of 300 compared articles, and where it differs the archive measures 0
  against 781 served** — so a corpus drawn *and* measured from a package would
  have read #117's whole ranking rule as dead code.

  **That number is scoped, and the first draft of this entry was not.**
  `rendition_delta` records a field only where the two renditions disagree, so
  an agreeing article appears nowhere in the file and summing the deltas gives
  a sum over disagreements, never a corpus total; the archive's `last_is_thumb`
  over all 300 is simply not derivable from the artifact. Nor is there a single
  mechanism to name. An earlier draft said the archive deposits one bare
  `<graphic xlink:href="…-g001">` per figure where Europe PMC synthesises an
  `.jpg`/`.gif` image-and-thumb pair; that holds for a spot-checked article and
  fails in general, `PMC12169732` depositing its own four thumbnails as
  `specific-use="thumbnail"` where Europe PMC re-labels them
  `content-type="thumb"`, both renditions measuring four. The finding is
  decisive either way — it was the statement that overreached, in the same
  release whose whole point is that a count is of what you looked for.

  `--measure-europepmc` therefore measures the
  package-drawn identifiers from the served rendition, the corpus records
  which under `window["rendition"]`, and `--compare-europepmc N` writes
  `tests/data/jats_exhibits.rendition.json`, which is the committed evidence
  for all of this.

  *The walk no longer descends into a nested article.* `<sub-article>` and
  `<response>` are skipped exactly as the parser suppresses them, so the
  counters are commensurable with what the parser sees; contributor counters
  were the worst affected, a peer-review round being the densest `<contrib>`
  construct JATS has. What the scoping removed is kept per row in `unscoped`
  rather than discarded, so the correction is measurable from the corpus
  instead of asserted: it is non-empty for exactly the 29 of 997 recent
  articles that carry a region (145 regions), and empty throughout the
  back-filled window.

  *Four rules waiting on a population now have one*, and they stay open
  because a measurement makes a rule decidable without deciding it: #142
  (`<collab>` element children) and #143 (contributor multiplicity) measure
  **empty** on both windows; #150 finds **0** `<ref>` carrying only a
  `<note>` in 52,969, one carrying a `<note>` beside other children — a
  population this draw does not reach, where the draw before it found 2;
  #147 is the one live population, 1,915 `<disp-formula>`, 1,398
  `<tex-math>` and 1,087 `<alternatives>` holding both a MathML and a TeX
  encoding.

  *One claim was overturned and two are withdrawn as unre-derivable.* The
  `<label>` direct-child premise was recorded here as **violated** on the
  served rendition; that reading is itself corrected above under #162 — the
  counter behind it never measured the premise. #127's image-only-table population cannot be
  re-measured from either corpus, the redrawn back-filled window holding no
  `<table-wrap>` at all. And the empty population behind the abstract-branch
  exhibit guard — 44 exhibits inside an `<abstract>`, none titled — was an
  ad-hoc walk over the replaced draws, which the sampler has no counter for.
  `TestTheCitedPopulationsAreWhatTheCorporaHold` pins every surviving figure,
  including the corpus headers themselves, so the next redraw fails the suite
  rather than leaving a stale number behind.

- **`JATSTableInfo.graphic_url`** (#127) — a `<table-wrap>` whose content is a
  `<graphic>` keeps its image. A scanned or typographically complex table used
  to lose its only content: the parser returned an id, a label and a caption
  over nothing, which is indistinguishable from an empty `<table-wrap>`. The
  deposit is chosen among several by the same ranking a figure's is, moved
  into a shared `_GraphicHolder` rather than written twice, because two copies
  of a rule that heavily argued are two things to keep in step. **Whether a
  table is ever deposited with several `<graphic>` has now been measured, and
  the population is empty** (#135): across the two committed draws — 2,448
  `<table-wrap>`, every one in the recent window — 92 carry a `<graphic>` of
  their own and not one carries two. So ranking and plain first-wins agree
  there and the rule is *unexercised* on tables rather than confirmed, which
  is what the comments say. Sharing it is still right; stating publisher
  behaviour as observed was not. A deposited href is stripped first: XML
  normalises a pretty-printed attribute to spaces rather than collapsing it,
  and a padded href is truthy, so it would take the ranking slot, block the
  real deposit behind it and render as a broken `src`. No instance in either
  corpus (13,624 deposits) — the guard is for a population measured empty.
  `to_html()` renders the image as an `<img>`, but **only where there is no
  `<table>` markup**: a `<table-wrap>` may carry both, and where it does the
  markup is the better rendition. The model holds the href either way.

  **The evidence for the image-only shape is historical and no longer
  re-derivable, which is worth stating rather than smoothing over.** It was
  measured on two 300-article windows: **0 of 662 tables** in the recent one
  and **11 of 93 — 11.8% [6.7-20.0]** in a draw from 1996-1998, those 11
  sitting in 2 articles from one journal where they were *every* table the
  article had (6 of 6, 5 of 5) — PMC3437083 and PMC3437093, both clinical
  papers whose data is entirely in those tables. The #138 redraw replaced both
  windows, and the new back-filled one contributes **0 `<table-wrap>` in 1,000
  articles**. (*That `oa_comm`'s 1996-1998 material is scanned page images
  with no tabular markup is an inference* from 0 tables beside 627 figures and
  3,880 `.png` deposits — no counter measures it.) That 0 is an absent
  denominator, not a measurement of
  the population, and must not be quoted as one. The recent window measures
  8 of 2,448 (0.3%), so the shape is present but rare there. The rule stands
  on the older evidence; re-taking it needs a window that actually holds
  back-filled tabular deposits.

- **`--months-ago` on `scripts/sample_jats_exhibits.py`** — the stratified
  draw can be displaced backwards by whole months. A stratified sample of
  *recent* deposits is still one window, and #127's population lives in
  back-filled material the default draw cannot see at all.

  Three rules keep a displaced draw from quietly becoming the evidence.
  **A negative offset is refused**, at the entry: `skip` is both a loop bound
  and a slice index, so `--months-ago -1` returned a single window from two
  years ago and `-24` returned none at all, each printed as a rate with a
  Wilson interval — the same shape as `sync()`'s negative `recheck_days`.
  **A displaced draw must name its own `-o`**, since the default path is the
  recent corpus and the journal follows it, so writing there would replace
  that corpus under its name or pool two windows into a number describing
  neither. And **the written corpus records its `window`**, because the strata
  are counted back from *today* and the same command run later draws a
  different sample — without it "1996-1998" lives only in prose.

- **The table side of #117's ranking is counted, and answered** (#135) —
  `tables_with_graphic`, `tables_multi_graphic`, `tables_first_is_thumb`,
  `tables_last_is_thumb` and `tables_with_both`, in their own report section
  and deliberately **not** folded into the figure counters, whose percentages
  are cited in `jats_parser` and CLAUDE.md and would be invalidated by a wider
  denominator. A row written before these carries none of them, and each would
  then sum to zero — indistinguishable from a draw in which no table deposits
  an image, which is the exact misreading #127 needed two windows to correct.
  So absence is loaded as a sentinel and reported as **NOT MEASURED**, never
  as 0%.

  The live run those counters were added for has now been made, on both
  windows, and it required **fixing the instrument first**. The counters
  walked `el.iter()`, a whole subtree, while the parser routes a `<graphic>`
  by its **owner** — the residual the issue itself named. Unscoped, four of
  ten recent-window tables "carried several deposits"; every one was the
  `<td>` cell images of two articles. Scoped to what the parser would route
  (`_owned`), no table in either draw carries a second deposit at all. The
  figure counters kept the subtree walk at this revision, their percentages
  being cited. **The argument that justified that is refuted by this branch's
  own corpora, and the scoping was left open rather than restated** (#164): it
  read "both draws record zero nested exhibits and every foreign owner is a
  `<td>`, which can only sit under a `<table-wrap>`", and the redrawn recent
  corpus holds **7 nested `<fig>`** (all `PMC12143881`) and **three** foreign
  owners — `<td>` 82, `<inline-formula>` 69, `<disp-formula>` 2, 153 graphics
  in 12 of 997 articles. An `<inline-formula>` is not confined to a
  `<table-wrap>`, so the premise that the two walks agree on the figure side
  did not hold. What that cost was **not** measured on the rendition the
  percentages are of: a spot measurement over the same drawn articles'
  *archive* bytes moved the multi-graphic figure count 77 → 58, which is the
  right order of magnitude to matter and the wrong rendition to cite. **#164
  scoped the figure side and answered it on the right rendition — 18 figures
  — in the entry above.**

- **`scripts/sample_jats_exhibits.py`** (#131), the live runner behind the
  JATS exhibit rules below — the fifth in `scripts/`, and the one to re-run
  before changing `_ARCHIVAL_MIME_SUBTYPES`, `_ARCHIVAL_EXTENSIONS`,
  `_GRAPHIC_TRANSPARENT_WRAPPERS` or the `<label>` parent test. The rules had
  shipped with their populations measured in a sibling repository and nothing
  in-tree to re-earn a list member from, which is the one thing `CLAUDE.md`
  requires of every other curated list here.

  It does **not** import the parser's predicates — a corpus labelled by the
  rule under test can only confirm that rule — and it draws a sample
  **stratified by publication month**, because a single cursor walk returns a
  contiguous block of accessions: its own first run drew 120 articles of which
  106 carried no exhibit at all.

  What it measured, over 276 open-access Europe PMC articles carrying 2,067
  exhibits, is folded into the comments at each site — and **both committed
  corpora have since been redrawn** (#138) with every counter present, so a
  reader can re-derive from the repo what that vanished draw only asserted.
  One rule keeps an **empty** population on the new evidence too: across
  **7,055** `<alternatives>` members, none declares a `mime-subtype` and none
  is archival by either test. **One moved, and matters more than it did**: the
  276-article draw found exactly one `<graphic>` owned by a non-exhibit inside
  an exhibit, which read as a population of one; the redrawn recent corpus
  finds **153, in 12 of 997 articles, over three owners** — `<td>` 82 (in 8
  articles), `<inline-formula>` 69 (3), `<disp-formula>` 2 (1).
  Since #127 gave `JATSTableInfo` a `graphic_url`, relaxing ownership would
  land a cell decoration in it as though it were the table's own rendition, so
  the rule is measured as load-bearing rather than carried against a
  hypothetical — and the spread of owners is itself the argument for keeping
  the *listed* side short and everything else opaque. The draw before this one
  over the same window also found `<chem-struct>` and `<th>`, which this one
  does not, so the owners are a set drawn from rather than a fixed list.

  **And one was recorded as overturned, wrongly** — see the #162 entry above,
  which corrects it. The claim was that the `<label>` parent rule's premise,
  **full** in all three earlier draws (2,033 / 2,033, 1,446 / 1,446, 365 /
  365), is VIOLATED on the redrawn recent corpus at 6,937 direct against 6,944
  "carrying one anywhere". `exhibits_with_descendant_label` counts an exhibit
  holding *any* `<label>` in its subtree, so that difference is the set a
  descendant-search fallback would fire on and not the premise. What the pair
  does support — 121 exhibits carrying no `<label>` of their own, in 83 of 997
  articles — is the population #162 acts on. The rule remains much the better
  of the two on the comparison the corpus does support, a depth counter
  *mis-assigning* 561 labels in 95 of those 997 articles.

- **An end-of-parse audit for the JATS handler** (#134) — new private
  `bmlib/fulltext/_parse_audit.py`. `_JATSHandler` carries two dozen stacks,
  depths and flags, and every one of them decides where content is *routed*;
  `_run_parser()` returned the handler without looking at any of them. A parse
  ending with one unbalanced produced a thin article, an article missing its
  last sections, or an article whose remaining prose was filed as caption
  text, and said nothing at all. A frozen `ParseUnwindState` — one field per
  stack or counter, every field defaulting to its clean value so a test names
  only the imbalance it is about — is read by a pure `unwind_diagnostics()`
  returning one message per imbalance, each naming what the imbalance *cost*
  rather than merely what was left open. `_run_parser()` is the one place
  `parse`, `to_html` and `parse_with_html` all funnel through, so every entry
  point is covered without any of them having to remember.

  **A net, not an input check.** `expat` rejects an unbalanced *document*, so
  nothing a publisher deposits can reach these predicates — they fire only
  when the parser is wrong. So the level is ERROR: every line is a claim that
  bmlib itself is wrong. Nothing raises — a partial article reported loudly
  beats no article, which is #129 below in the other direction.

  **And it is prospective, which the first draft of this entry got wrong.**
  #115, #123 and #130 are stack-handling defects but would each have unwound
  *clean* — #115 cleared `in_figure`/`current_figure` unconditionally at
  `</fig>`, #123's `in_caption` was a bare boolean set and cleared in matching
  pairs (and its nesting population measures empty), #130 routed a `<title>`
  by an ambient test leaving no state at all. None left residue, which is why
  all three went undetected until they were found from outside bmlib. The one
  genuine precedent is the sibling Swift port, where the same shape stranded a
  footnote counter above zero and drained every remaining paragraph in the
  document into it, one at a time, unremarked, surviving to code review. The
  module is kept for what it prevents, not for a draw that caught it.

  Two fields the issue did not name. **Unfilled exhibit slots**, because
  `build_figures()` filters the holes out and its docstring calls that filter
  unreachable — if it ever is reached, an article silently loses a figure. And
  **the routing flags, grouped into one field** rather than given one each: a
  flag is set on a start tag and cleared on the matching end tag, so if the
  end tag *arrived* and the handler failed to clear it, `element_stack` is
  empty and only the flag shows it. `current_abstract_text` is deliberately
  excluded — `</abstract>` flushes without clearing, so it is non-empty at the
  end of every article carrying an abstract, and including it would have fired
  the audit on nearly every real document.

  What caught that is the new autouse `parser_log` fixture, which **fails any
  test in `test_jats_parser.py` whose parse emits an ERROR**, making all 186
  pre-existing fixtures a false-positive check without being written as one.
  Nothing else in the module looks at logs, so a predicate firing on
  well-formed input would otherwise have shipped green and turned the ERROR
  channel into noise from its first day — the same failure the audit exists to
  end, one level up. Two named mutants confirm it has teeth: putting
  `current_abstract_text` back into `_ROUTING_FLAGS` costs 36 tests, and
  reading `excess_text_buffers` as the raw `text_stack` length costs 221.

  Membership of `_ROUTING_FLAGS` is no longer enforced by prose alone.
  `TestTheAuditNetIsComplete` walks the handler's own attributes and fails on
  any that reaches neither the audit nor a *named* exclusion — the rule the
  module states, mechanised, after review found the net already missing
  `implicit_body_section` (see Fixed below).

- **A JATS parse that yields no authors now says so** (#121) — and says which
  kind it is. An article parsing to zero authors renders HTML byte-identical
  to one that genuinely lists none, and `FullTextService` caches that HTML, so
  the correct answer and the catastrophic one persisted to disk the same way.
  #111 dropped every author from 57% of open-access articles and survived
  undetected until it was found from outside bmlib, while porting the parser
  to Swift.

  A new `front_contributor_name_count` separates the two, **gated on
  `in_front` and not on `in_contrib`**: the latter is set only once
  `_is_author_contrib` has said yes, which is precisely the routing decision
  #111 got wrong, so a counter keyed on it would go to zero in exactly the
  situation it exists to detect. `<back>` is excluded because a bibliography
  is full of surnames and none is a contributor, and a suppressed
  `<sub-article>`'s `<front>` never sets the flag, so nested contributors are
  excluded for free. It counts **every JATS spelling of a contributor's
  name** — see Fixed below for why counting only `<surname>` was itself a
  silent failure.

  **WARNING, not ERROR.** Unlike the audit beside it, this branch can fire on
  a well-formed document bmlib parsed correctly — #121's measurement (1,025
  articles, drawn during the Swift port; not reproducible from a corpus
  committed here) names `PMC12803704`, an `article-type="correction"` that is
  genuinely author-less and still carries `<front>` surnames. ERROR is
  reserved for "bmlib is wrong", and keeping that meaning exact is what the
  audit's net above depends on. A `<front>` naming no contributor at all logs
  at DEBUG.

- **The prospective half of `_inside_mixed_citation` is mechanised** (#151).
  That helper keeps its strict-ancestor slice (`element_stack[:-1]`) as
  prospective and argues it is currently harmless with a whole-method claim:
  no arm of `endElement` reads `text` for an element outside
  `_TEXT_ACCUMULATING`, so the base buffer is written and never consulted.
  The claim was true and nothing tied the two together — it is a property of
  a 500-line method asserted in one helper's docstring 300 lines away, and
  the next queued issue is exactly the shape that breaks it, since #142 wants
  a `<collab>`'s `<institution>`/`<addr-line>` children read and neither
  accumulates. Adding such an arm would fail no test; it would quietly make a
  paragraph false while the code around it still relied on the reasoning.
  `TestTheAuditNetIsComplete` is the precedent — *a rule enforced by prose is
  not enforced* — and it caught a routing flag shipping missing from the net
  it belonged in.

  `TestOnlyAnAccumulatingElementReadsTheBuffer` walks `endElement`'s arms with
  `ast` and reports every read of the buffer together with the element names
  that can reach it. **The net is keyed on the buffer, not on identifiers.**
  Five spellings reach it: `text`, `normalized_text` and `element_text` — the
  latter two being the same buffer a line either side — plus
  `self.current_text` and `self._pop_text_buffer()`. The first cut watched the
  three locals alone, and review found that `elif name in ("institution",
  "addr-line"): self.collab_address = self.current_text.strip()` — #142's own
  arm, in the spelling an implementer reasoning *"the `<collab>` buffer is
  already open"* would reach for — passed the whole suite green while making
  the slice load-bearing: a `<back>` whose `<ref-list>` is followed by an
  `<institution>` put the citation into the institution's text. Whether the
  guard fired turned on which of two synonymous forms the author typed.

  **Every outcome fails closed, which is the whole design.** A guard the
  walker cannot read is a finding in its own right rather than a read passed
  over; a read no `name` test constrains is reachable for every element and
  reported unless it is the method's *plumbing*; and the verdict is
  containment in `_TEXT_ACCUMULATING`, never overlap with it, since the
  likeliest breakage is an existing arm gaining an element rather than a new
  arm appearing. The walker raises when it cannot find the class or the
  method: *no reads* must never be an answer it can give — measured, that
  answer leaves four of the twenty tests green, one of them the invariant
  itself, which asserts an empty finding list.

  **Plumbing is recognised by what a statement does, not by what it binds.**
  A statement is exempt only when it stands under no guard, binds a buffer
  name, *and* hands the buffer to no method on the handler. Exempting on the
  binding alone — the first cut — silently allowed `text =
  self._collab_child(name, text)` wedged beside the preamble: a per-element
  hook is the natural way to add handling without disturbing a forty-branch
  `elif` chain, and it reads the buffer for every element there is. It was the
  one shape inside the method that produced no finding at all.

  Three smaller repairs from the same review. A read in an `and` guard's own
  test now inherits the operands to its left, which short-circuiting
  guarantees — crediting only the outer guards reported `elif name ==
  "journal-title" and text:` as reachable for every element, a false
  accusation whose message announces a broken invariant and whose only remedy
  would be to un-refactor correct code. `or` finishes its loop instead of
  returning at the first unconstraining operand, which used to drop an
  unreadable guard sitting to its right and, combined with the exemption
  above, turned a fail-closed reading into a green one. And tuple targets
  count as binds, so writing the preamble's two statements as one is not
  reported as two violations.

  Most of the twenty tests exist so that a green means something, a walk that
  finds nothing being a walk that passes: teeth controls in #142's own shape
  for each spelling of the buffer, an unreadable-guard control, controls for a
  read no guard constrains and for one guarded by something other than
  `name`, the guard-algebra controls, and the two raises. The positive control
  carries the **whole** inventory of arms that consume the buffer — nineteen
  elements — read as a floor: it was six while the walk saw nineteen, so
  thirty-eight of the fifty-three reads it is built from could have left
  without a word, and a *partial* extraction of one arm into a helper is a likelier
  refactor than the wholesale kind. It is a floor and not an equality so that
  #142 adding a legitimate arm stays green without anyone editing an inventory
  to let it through.

  Verified end to end in both directions against the real parser. Nine
  mutations of `endElement` are each reported by line and element — #142's arm
  in all four spellings, an existing arm widened to admit `<institution>`, an
  arm extracted into a helper, a preamble hook, a guarded rebinding, and an
  unreadable guard in an `or`'s right-hand branch — while the *permitted*
  change, that arm plus the matching `_TEXT_ACCUMULATING` membership, leaves
  all twenty green. Twelve mutants of the walker itself, twelve caught; the
  last two controls added exist because two of those twelve survived the first
  time, and the inventory's exclusion of preamble reads is pinned by a
  witness (`<abstract>` accumulates and no arm consumes it), that exclusion
  being what stops containment from being satisfied by the preamble alone. The
  synthetic controls are judged against an accumulating set of their own
  rather than the parser's: asserting `<institution>` does not accumulate is
  asserting something #142 is entitled to change, and seven controls would
  otherwise fail for the opposite of the reason they were written.

  Its sibling is a comment gap at three sites, and measuring it corrected the
  issue's own account. `element_stack[:-1]` is a *strict*-ancestor slice only
  because `element_stack.pop()` sits at the end of `endElement`, and nothing
  said so at either end. Moving the pop reddens 58 tests when placed before
  the handler arms and 65 when placed above the buffer pop at the top — and
  **only the second reaches the citation slice**, because
  `_inside_mixed_citation` is evaluated inside `_pop_text_buffer`'s own
  argument, so "moving the pop up fails it" is true only of a placement the
  issue did not name. The slice is pinned by the seven-test difference between
  those two placements: three of `TestAMixedCitationKeepsTheTextItPrints`'
  six, and **four in `TestARefCarryingSeveralCitationsKeepsThemAll`** — the
  majority of the guard, and a class an earlier draft of the comment omitted,
  which would have told a maintainer rewriting #149's tests that nothing was
  at stake. Two neighbours turn out not to ride on it at all: the `<caption>`
  parent test is made in `startElement`, where the push is what places it, and
  `<article-id>`'s is pinned by nothing, being disjoined as `parent ==
  "article-meta" or self.in_front`.

  No behaviour change: one test class and three comments.

- **`JATSArticle.suppressed_nested_articles`** — how many
  `<sub-article>`/`<response>` elements the parse skipped, a nested one
  counted separately, with a `logger.debug` naming each one's `article-type`
  as it opens. The `<sub-article>` suppression that closed #110 is otherwise
  entirely invisible: across 1,022 open-access articles parsed before and
  after, 288 lose body text and 5,520,938 characters are removed, and
  `has_body` flips on **none** of them, because it and
  `FullTextResult.content_kind` report only *total* loss. A translation
  sub-article alone can be ~90% as much text as the article itself. That 28.2%
  is a rate of articles *losing body text* on a draw held on one disk and in
  no commit; the population bounding it — how often an article carries a
  region at all — measures 29 of 997 (2.9%) in the committed recent corpus
  (#158). This is the one field that says a nested article was there at all.

- **`scripts/sample_efetch_paging.py`** — the instrument behind
  `EFETCH_MAX_RETRIEVABLE` and the fixed stride. Binary-searches the live
  backend for the largest `retstart` it serves, checks whether the straddling
  page is still clamped silently, compares a page's record elements against
  the session's own UID list, and sizes `[Date - Publication]` days against
  the cap. Run it before changing the constant or the page walk. `--partition`
  adds a second mode: it walks a real day's Entrez-date ladder and reports its
  shape — parts, depth, ESearch calls, whether the parts tiled the root
  exactly, and any Entrez date still over the cap. That is the standing
  evidence for #105's ladder, and specifically for the "no stuck Entrez date"
  claim, which is the one claim there that a future PubMed could falsify; it
  is a second, independent descent, deliberately not importing the planner it
  measures. Offline coverage in `tests/test_efetch_paging_sampler.py`, in the
  convention the other samplers follow: a probe that could not be made never
  prints as a finding — sharper here, since the measurement itself arrives as
  an HTTP 400.

### Changed

- **An open-access record whose full text Europe PMC declines answers 500
  too, and keeps `REQUEST_FAILED`** (#462, the maintainer's choice). No
  stored value moves; comments, docs and one sampler row. #457 read a 500
  as `NOT_SERVED` only for a record listed `isOpenAccess: N`, on a
  hand-taken draw that saw no open-access record answer 500, and the
  WARNING branch said it fired on nothing in a healthy draw. A run of the
  committed sampler on 2026-10-15 (`--target 720`, 525 records; its output
  is not committed) measured it: over
  the addresses bmlib sends, 37 of 37 `isOpenAccess: N` answered 500 (all
  `pmcid`), and 122 of 124 `isOpenAccess: Y` served — every one of the 122
  `pmcid` — while the 2 `PPR` preprints answered 500 and still did on one
  re-probe half an hour later, consistent with a decline rather than an
  outage. That is 0 of the 2 open-access `PPR` accessions sent, against 15
  of 15 served in the hand-taken draw of 2026-10-13: unreconciled, and both
  draws are too small to say whether the preprint half changed. They store `REQUEST_FAILED`
  at WARNING, **kept**: that member's claim, no document and Europe PMC did
  not say it holds none, is true of a 500, and one request cannot tell a
  decline from an outage, the flag reading `Y` either way. The hand-draw
  citations in `analyzer.py`, `models.py`, `CLAUDE.md`,
  `docs/DECISIONS.md` and the manual now cite the run, keeping the hand draw
  for the `PPR` half of the `N` reading, which the run did not reach, and
  for the contrary open-access `PPR` figure above.
  `scripts/sample_api_failures.py` gains `unserved_not_listed_closed`, an
  informational row naming each such address with its category, since the
  aggregate rows could not say whether the 2 were the preprints or `pmcid`
  addresses; the row prints over its own measured denominator, so a *none*
  is never read off an absent or wholly throttled population (PR #464's
  review). Its 4 mutants are killed.

- **The API sampler's line between "this script is wrong" and "the remote
  failed" is httpx's own contract, and a read timeout counts as not served**
  (#460, #459, both from PR #458's review; the maintainer chose both
  answers in session). `scripts/` and its test alone; no library code and
  nothing stored moves. Every published breakdown names an HTTP status, and
  the transport and instrument buckets were 0 on every run, so no published
  figure is known to move; no probe raised in the 2026-10-15 runs (one
  population-building efetch did, a wire failure filed alike before and
  after). httpx raises an `httpx.RequestError` for
  everything that happens on the wire, so **anything else a request raises
  is now `instrument-`**: unmeasured, an ERROR line, an exit-code term. That
  was a `_BUG_TYPES` member alone, so a `RuntimeError` from a closed client
  — or a `StreamError`, `OSError` — was a measured `exception-`, scored as
  the endpoint not serving, while the same class from reading a *body* was
  already the instrument's; the two sites now draw one line, argued at
  `Raised.kind` and `observe_body`. `exception-` keeps the rest of
  `RequestError` (`DecodingError`; `TooManyRedirects` is unreachable) and
  **a URL httpx refuses because it embeds a value the remote served that no
  URL can carry**, the one exception to the contract — `InvalidURL` for a
  control character in the path, `UnicodeEncodeError` for a lone surrogate
  anywhere — since the analyzer's request for that record fails the same
  way. Which values a request embeds is passed to `probe(served=...)` and
  tested by `unsendable`; a refusal with every served value sendable, or at
  a draw page built from constants, is the script's (PR #464's review: read
  off the class alone, `InvalidURL` was measured unconditionally, so a bad
  constant read as a 100% "not served" at exit 0, while a served surrogate,
  a `ValueError`, was filed as the script being wrong).
  Likewise a body nested past the JSON decoder (`RecursionError`) and an XML
  body decoding to a lone surrogate are the remote's unreadable body, not
  the script's; the second escaped the analyzer's own `analyze()` until
  #463's fix (below, under Fixed), so its shape is a kind of its own, `unencodable`. **The sampler
  inherited #463 on the trial path** (PR #464's review): the trial efetch's
  body goes to the analyzer's `_parse_pubmed_signals`, unguarded, so that
  body raised `UnicodeEncodeError` out of `main()` and lost the run. The
  call is guarded now — a served body's `ValueError` costs that record, as
  a population failure, and anything else is a population defect; since
  #463's fix that body yields empty signals instead, as in `analyze()`, and
  the guard is a second protection. **A read or write timeout is a new measured kind, `timeout-`**,
  counted as not served: `main()` uses the analyzer's 15 s timeout
  precisely so that a slow answer is the failure bmlib would have — a
  connection opened and nothing came in time, whoever stalled —
  and #215 had then put every timeout among the unmeasured transport
  failures, so an endpoint answering slowly up to the 20% unmeasured
  threshold printed 0% not served. A connect timeout (no server reached)
  and a pool timeout (purely local) stay `transport-`, and the status table
  says when a timeout was counted that a #215-to-#459 run would have
  excluded. **The requests that build a population take the same line**
  (#460's first half): a draw page or a trial efetch that raised in this
  script, or a draw page it could not read, is now `Draw.instrument_strata`
  / `population_defects`, reported as *"lost to a defect in this script,
  not the remote"* rather than filed beside a 503 as a stratum or an efetch
  that *"did not answer"*, including when every stratum is lost; the exit
  code flipped before and still does.
  Beside it, **a text body (`pubmed_efetch`, `europepmc_fulltext`) was read
  outside any guard**, so a response this script was wrong about raised out
  of `probe()` and `main()` and lost every request the run had spent, and so
  was the trial efetch's body; both take the `instrument-` kind now. Two
  parametrised tables that pinned the old line (`RuntimeError` and
  `OSError` as measured `exception-`, `ReadTimeout` as `transport-`) were reversed rather than deleted, and five tests that used
  a now-moved class as *the* example of an unchanged outcome were re-pointed
  to one that keeps it. A draw page's decode and its record reader are two
  `try`s, so a reader's own `ValueError` no longer prints as "body is not
  JSON". Mutation: 15 mutants over the first cut, all killed; 9 more over
  the pre-PR reviews' fixes, all killed; 26 over PR #464's review fixes,
  all killed, seven of them survivors of the review's own sweep.

- **`scripts/sample_api_failures.py` derives a probe's bucket instead of
  storing it, and its four vocabularies are named enums** (#217, #223, from
  the reviews of PRs #213 and #219). `scripts/` and its test alone; no
  library code and nothing stored moves. `ProbeOutcome` stored `cause` and
  `measured` beside `status`, though both are functions of it and of what
  the request raised. Its `__post_init__` re-parsed the `cause` string to
  check the derivation, and the design needed a new clause twice: PR #195's
  review added the clauses for `measured=True` beside an `unmeasured-`
  bucket, and an `http-429` then got past all of them until PR #213. It
  now stores a status or a `Raised` and derives `cause`, `cause_kind`,
  `measured` and `ok`, so neither state can be written; the checks left are
  a known endpoint whose body it carries, a status or a raise, and a body
  exactly when the status is 200. `Raised` holds the exception **class** and
  derives its kind by the `isinstance` test that used to be stored beside a
  type name, so `transport` beside `TypeError` — which `instrument_defects`
  would not count — cannot be written either. The address categories, the
  cause kinds and the two verdict vocabularies are `StrEnum`s: the first
  two's partitions are asserted against the enum itself, and the verdicts'
  reachability. That removes a tautology: `ALL_ADDRESS_CATEGORIES` was
  defined as the union its partition test checked. A `RecordAddressing`
  refuses a bare string, since a `StrEnum` member hashes as its value and a
  membership test would admit one, and `ReachVerdict.UNMEASURED` is counted
  by identity for the same reason. **The refactor left the report
  unchanged**, checked by recording one live run (2026-10-12, 125 + 60
  records) and replaying it through both versions, plainly and with
  injected raises, 429s and 500s: stdout and stderr were byte-identical,
  and the plain replay reproduced the live report. That replay predates
  PR #458's review, whose fixes change the report in two places, both by
  design. **A 200 whose body this script could not read is an `instrument-`
  defect**, unmeasured and in neither the status nor the shape population;
  it carried no cause before, so the exit code flipped while the
  trial-check and registration tables published the script's own defect as
  ClinicalTrials.gov or PubMed not answering (pre-existing). And **three
  ERROR lines that said an unmeasured population "was throttled" now name
  all three causes**, as the status table's already did, since a transport
  failure or a script defect is unmeasured too. Mutation: 17 mutants in the
  first sweep, all killed once a test was added for the one survivor
  (`summarise_source_reach` counting a throttled record); the review's sweep
  found four more surviving in `summarise()`'s per-kind lines and a raised
  kind nothing produced, and 15 over its fixes are all killed. That live
  run also found **#457**: Europe PMC's `fullTextXML` now answers HTTP 500
  where it answered 404, so `transparency` stores `REQUEST_FAILED` at
  WARNING for every article it holds but does not serve. Filed from the
  review: #459 (bmlib's own timeouts are outside the "not served" share)
  and #460 (a script defect while building a population is labelled as the
  remote not answering).

- **`publications.sync()` sends the library's one `User-Agent`** (#196). It
  built `bmlib/{version} (mailto:{email})` inline — byte for byte the shape
  ClinicalTrials.gov refused for a release (#194) — outside the function that
  pins the header and outside the sampler that probes it. The value now lives
  in a private, stdlib-only `bmlib/_user_agent.py` (the `_atomic.py`
  precedent), which `transparency`'s `_user_agent` delegates to, so `sync()`
  gains the trailing `python-httpx/{httpx_version}` token. That header has
  been measured against OpenAlex and PubMed's `efetch` by
  `scripts/sample_api_failures.py`; PubMed's `esearch` and bioRxiv/medRxiv,
  reached only by `sync()`, are probed by nothing.


- **The `biorxiv` and `medrxiv` sources read bioRxiv's `/pubs` endpoint, and
  a day now means the day a preprint's journal version appeared** (issue
  #325, which supersedes #323). `/details`, which listed the preprints
  *posted* on a day, answered HTTP 200 with a zero-byte body in every form
  probed (2026-09-26 and 2026-09-27: date interval, *N most recent*, *N
  days*, single DOI, `/json`, `/xml`). Every bioRxiv day therefore failed
  loudly, with an ERROR and a `failed` row (re-offered only while the
  caller's window covered it), and **no
  bioRxiv or medRxiv day had synced since**. Nothing was stored wrong.
  `/details` came back later on 2026-09-27 and serves JSON again (#386), so
  the population below is now a choice between two endpoints that answer,
  and #341 is where it would be re-made.

  **The population changed, and that was chosen, not stumbled into.**
  `/pubs` serves only preprints bioRxiv has paired with a publication:
  about 500 bioRxiv and 120 medRxiv records a week. **A preprint that is
  never published is not collected**; a source for those is #341. The
  maintainer chose this (option 2 on #325) over waiting for a posting-date
  source, since `/pubs` collected something and `/details`, at the time,
  collected nothing.
  What a downstream sees:

  - `publication_date` is the **preprint's** date (`preprint_date`), usually
    months before the day the record was fetched for. That day is the new
    `extras["published_date"]`, beside `extras["published_journal"]`.
    `extras["published"]` keeps its meaning, the journal version's DOI.
  - `/pubs` carries no `version` and no JATS path, so a record yields one
    full-text source (the `v1` PDF) rather than two.
  - `/pubs` prefixes every preprint field (`preprint_title`). Re-pointing
    the URL alone would have stored a titleless, authorless record per
    preprint with nothing raised, which is #295's shape reached through an
    endpoint. `_normalize` reads both spellings, the `/pubs` one first, and
    the tests assert each value against a record captured live.

  **`/pubs` fills each day in weeks late, so the sources declare a settle
  period.** Measured 2026-09-27 as one snapshot of weekly totals, each week
  at a different age, bioRxiv then medRxiv: 1/1 for the week just ended, 3/1
  for the week before, 350/85, 470/105, 135/32 and 237/45 for the weeks two
  to five weeks old, and a steady 450-580 / 95-160 for every week six to
  seventy-six weeks old. Under #95's boundary alone a day fetched
  the morning after it ended is durable while nearly empty, and the default
  window `[yesterday, today]` has left it behind by the next run. Every day
  would have been stored nearly empty for good. The new
  `SourceDescriptor.settle_days` (default `0`; `biorxiv` and `medrxiv`
  declare **90**, roughly twice the measured plateau) moves the durability
  boundary that many days later. `sync()` now also **re-offers every row of
  such a source that is not final — a completed day that has not settled,
  or a day whose last fetch did not complete — whatever the caller's window
  and however old it is**, since a floor would strand the days of a cron
  stopped for a season. Only rows that exist are revisited, so the window
  still decides which days a caller asked for. A failed row is included
  because these revisits are what fail: one that does overwrites the
  completed row with `failed`, and leaving that to the window abandoned the
  day after a single transient error (PR #343's review).
  `SourceDescriptor` refuses a `settle_days` that is not a whole number from
  0 to 3,650 at construction, `register_source()` checks it again, and
  `sync()` skips a source whose descriptor was changed to an unusable value
  since, with an error line. A bioRxiv record carrying no DOI under either
  spelling now fails its day: it has no identity to deduplicate on, so each
  revisit would store it again. Whether
  anything is paired after ninety days is **not measured**: that needs the
  same day observed twice, months apart.

  **Cost**: about `settle_days + c` extra requests per preprint server per
  run in steady state for a cron every *c* days, mostly one page each —
  about ninety each on a daily cron, all merged idempotently. On the first
  run after upgrading, every completed bioRxiv or medRxiv row fetched less
  than ninety days after its day ended is revisited, on each run until it
  settles: most of a daily cron's history, walked for the publication
  population for the first time. **Every failed bioRxiv or medRxiv row,
  whatever its date, is retried from `/pubs` too**, which recovers the days
  the `/details` outage failed; a day that fails permanently retries on
  every run with an ERROR, as a failed day inside the window always has. A
  re-fetch's lower count replacing a higher one was #346, fixed below.
  `pubmed` and `openalex` declare `0`, and their day selection is unchanged.
  The same out-of-window gap exists for them on a smaller scale, and
  applying the rule to every source would re-fetch every pre-0.10.0 day
  once. That is a decision filed as #342.

  Mutation: 22 mutants over the fetcher, the registry check and both sync
  rules, all killed, and four more after PR #343's review (the failed-row
  status, the after-window half of rule 5's SQL, the `date.max` guard and
  the DOI precedence). Rule 5's SQL is exercised on PostgreSQL as well as
  SQLite in `tests/test_backends.py`.

- **Ten labels in the funder corpus now agree with its own definitions**
  (issue #292). Test data and documentation only — the matcher is untouched,
  so no stored value moves.

  `tests/data/funder_names.json` defines `industry` as *"a commercial
  entity"*, and five commercial names were labelled `not_industry`:
  `Amgen`, `AstraZeneca` (whose `AstraZeneca.` twin was already `industry`,
  so the file contradicted itself), `Siemens Healthineers`, `PetroChina Major
  Science and Technology Project` and `Lån & Spar`. Five more that the string
  cannot decide became `ambiguous`, each with its reason. The labels are
  bmlibrarian_lite's full re-audit (its #394), and the file is again
  byte-identical to that repo's
  `doc/cross_platform/transparency_parity/funder_names.json` at `e3d60f5`. Of 417 entries, 35 are `industry`,
  372 `not_industry` and 10 `ambiguous` (previously 30 / 382 / 5).

  **No token reaches any of the ten**, so every `N TP / M FP` row in
  `analyzer.py` re-derives unchanged. What moves is recall's denominator:
  the matcher reads **0.909 / 0.286** (10 / 1 / 25) where it read 0.909 /
  0.333, and the substring matcher #36 replaced reads 0.357 / 0.143. The
  recall floor in `tests/test_funder_matching.py` drops from 0.30 to 0.28,
  the hundredth below the new reading — and **tighter than before**, by
  choice: 0.30 over 30 tolerated one lost true positive, while 0.28 over 35
  tolerates neither that nor one more unreached industry name, so the next
  relabel that adds one has to move the floor and say so. None of the five
  new `industry` names carries a legal suffix or field word, the ceiling that
  file already pins, and a new test asserts that; a second pins the five new
  `ambiguous` labels by name, since a swap that keeps every count passed the
  file without it. bmlibrarian_lite closed that ceiling with a curated
  brand list and a foundation guard; bmlib has not, and that is recorded in
  `ROADMAP.md` as a design question rather than done here.

- **A PubMed body that parses and carries no `PubmedArticle` says which kind
  it is** (issue #218, filed from PR #219's own live run). Diagnostics only —
  no stored value moves, and no request is added or removed.

  `_parse_pubmed_signals` returned empty signals in **silence** for such a
  document, while both of its neighbours reported: a body that will not parse
  WARNs, and an empty 200 body WARNs one level up. It is not a quiet outcome
  — empty signals mean no `<CoiStatement>`, so nothing in
  `_INDICATORS_RETRACTED_BY_PUBMED_COI` is retracted, *"COI disclosure status
  unknown"* stands, and the missing-COI downgrade is free to fire — and it
  was the *majority* outcome of the draw that finally sized it: `no-citation`
  for 50 of 60 served bodies on **2026-09-09** — the run that first carried
  that counter, the 09-08 one having reported the same bodies as plain `xml`,
  which is the defect that created it (PR #225's review). This is issue #193's
  *"check the
  diagnostic exists before arguing about its level"*, applied to the branch
  that fix did not reach.

  **One branch was three populations, and they do not share a level.** A
  single line would have repeated issue #191, whose whole finding is that a
  level measured on one population must not be applied to a wider branch —
  that draw is heavily NCBI Bookshelf, so it licenses a quiet level for book
  records and says nothing about the rest. Probed live on 2026-09-10 against
  three identifiers NCBI will not serve: a `<PubmedBookArticle>` set is
  **DEBUG** (declined by name, and nothing was lost that could have been
  had); an **empty `<PubmedArticleSet>`** at HTTP 200 — 205 bytes, what PMID
  999999999 returns — is **WARNING**, NCBI holding no record for an
  identifier that came from the caller or from `_pmid_from_epmc`; anything
  else that parses is **WARNING**, naming the root element.

  **Reading a book record would recover nothing, and that is measured rather
  than read off the DTD** — which is the issue's second question. Across 60
  `statpearls[book]` records and 100 drawn from `pubmed books[filter]`, **not
  one** carries a `<GrantList>`, a `<CoiStatement>` or a `<DataBankList>`;
  the existing comment asserted the first two from the DTD and conceded the
  third unmeasured. Read the zeroes as upper bounds over two draws NCBI's own
  search ordered.

  **The issue's own third population belongs to a request this module does not
  make.** It named `<eFetchResult><ERROR>…` at HTTP 200, which is real: an
  evicted **history session** efetch serves exactly that, probed the same day,
  and it is why `publications/fetchers/pubmed.py` refuses a root that is not a
  record set. `transparency` fetches **by id**, where the same probe read 400
  for a malformed id list and an empty record set for an id NCBI does not
  hold. Two error classes on one request shape is not every error class, so
  the unrecognised-document branch is what takes it if one arrives at 200 —
  and the two modules' comments describe different requests and must not be
  "reconciled".

  `_parse_pubmed_signals` takes the PMID now, so all four of its outcomes name
  the record. The neighbouring parse-failure WARNING named no subject at all,
  so an operator running two analyses could not tell which record produced it
  — the `subject` every request in this module already carries.

- **`"plc"` and `"pty"` join `_INDUSTRY_WORDS`, and the funder-matching
  comments now state the rule they are actually applying** (#112). The
  comments in `bmlib/transparency/analyzer.py` gave a measurement as the
  reason for each token's inclusion and exclusion — the measurements a future
  edit gets checked against — and nothing checked *them*. Eight claims were
  wrong, and not by drift: `tests/data/funder_names.json` has one commit and
  `_is_industry_funder` was byte-identical between that commit and now, so
  they were taken against a corpus revision that was never committed. They
  were internally coherent, which is why they survived: `0.917 = 11/12` and
  `0.324 = 11/34` describe one corpus holding 34 industry names, where the
  committed one then held 30, and the same revision explains the two
  constants recording what the pre-#36 matcher scored. The committed corpus
  then read **precision 0.909, recall 0.333** for this matcher and
  **0.357 / 0.167** for the one it replaced (0.909 / 0.286 and 0.357 / 0.143
  since #292 relabelled ten entries — see its entry above).

  Four further figures and one named example were wrong beyond those four
  headline readings. `"pharmaceutic"` is **3 TP / 1 FP**, not 3 TP / 0 FP —
  it holds the whole matcher's only false positive, which is what caps
  precision below 1.000, so the blanket claim that no stem has one was wrong
  at the one place it mattered. `"co"` is **4 TP / 0 FP**, not 4 TP / 1 FP,
  and the collision recorded against it (`"project co-sponsored by
  province…"`) is in no corpus entry; it stays excluded, but on a **stated**
  risk rather than a measured one, and the comment now records the true
  positive that costs — `"Merck & Co.; Merck Sharp & Dohme"`, which no other
  token reaches. The singular `"Key Laboratory"` appears **twice**, not the
  eight times recorded. And the `"pharma"` stem's five false positives were
  enumerated as "Pharmacy, Pharmacology and Pharmacogenetics, all academic":
  nothing in the corpus contains *Pharmacolog-* at all, and one of the five
  is the non-academic name `"pharmaceutic"` inherits.

  **Membership now follows four rules, and rule 4 vetoes the other three.**
  `"plc"` and `"pty"` were excluded for scoring no true positives while
  `"pharma"`, `"biotech"`, `"corp"` and `"gmbh"` were kept on exactly that
  score — so the stated rule was not the rule applied, and the next person to
  add a token could not tell which governed. The rules: corpus evidence earns
  a token (and refuses `"corporation"` at 1 TP / 1 FP); a reserved
  incorporation suffix is a **prior, not proof**, so it is kept where the
  corpus is silent; the residue of a disqualified stem is kept as a bare word
  where it cannot match more than the stem it replaced, which is what admits
  `"pharma"` and `"biotech"` — a category that had gone unnamed while the
  block claimed to cover every token; and a token colliding with a form the
  corpus cannot see is refused even where it passes the count, overriding the
  other three, which is what refuses `"ab"`, `"labs"` and the two-character
  candidates. The veto had to be written as a veto: `"ab"`, `"ag"`, `"bv"`,
  `"nv"` and `"sa"` are every bit as reserved as rule 2's members, so without
  a precedence the rules contradict each other on five tokens.

  **Rule 2 is a prior because the premise it was first written with is
  false.** "A public body cannot use the form" is not true of these suffixes:
  German and Austrian public research institutes routinely incorporate as
  GmbH (`"Forschungszentrum Jülich GmbH"`, `"Helmholtz Zentrum München
  GmbH"`) and UK charities and public bodies as companies limited by
  guarantee (`"Genome Research Limited"`), and all of them are flagged. The
  corpus holds such a name itself — `"Goethe Business School GmbH"`, labelled
  *ambiguous* as "an academic business school rather than a commercial
  research sponsor" — and because ambiguous entries are excluded from
  scoring, the `"gmbh"` row's 0 TP / 0 FP means *not scored*, never *not
  present*. Those costs are now pinned by tests rather than described, and
  #156 is the redraw that would measure them.

  Rule 2 admits `"plc"` and `"pty"`, **the one behaviour change**. Neither
  appears in the corpus at all, so no measured figure moves; what moves is
  that a funder named `"GSK plc"` is now flagged where it was not.
  `industry_funding_detected` feeds a HIGH-risk rule and HIGH downgrades a
  paper's quality tier, so stored transparency values are not comparable
  across this change for any paper with such a funder. `"plc"` is also the
  one member rule 4 reaches and does not refuse — PLC is the usual
  abbreviation of *phospholipase C*, so `"Role of PLC-gamma signalling in
  tumour invasion"` is flagged — kept because rule 4's other members collide
  with forms appearing in organisation names while this one collides with a
  research topic, though 41 of the corpus's 417 names run to ten words or
  more. Unmeasured, said so at the row, and #157 is what would settle it.

  **The correction is mechanised, because a comment cannot compute.**
  `tests/test_funder_matching.py::TestTheStatedCountsAreWhatTheCorpusHolds`
  parses the rows out of `analyzer.py` itself, and the headline table out of
  `docs/manual/transparency.md`, and re-derives all of them against the
  corpus — so a redraw fails the suite instead of leaving a stale number
  behind, and a token cannot enter either tuple without bringing its counts.
  A row now carries its own `in`/`out` and the rule that decided it, both
  checked against the tuples, because **arithmetic was never the defect**:
  counts alone stayed green while a row was moved into the refused block with
  its token still in `_INDUSTRY_WORDS`, which is #112's own shape. The
  corpus's size is asserted too — 833 drawn, 816 unique, 417 labelled, 412
  scoring, 30 industry at the time (407 and 35 since #292) — since every count is a numerator, and cutting the
  corpus to the names some token reaches reproduced all of them unchanged.
  Per-token scoring borrows the matcher's own `_compile_word_re` rather than
  hand-writing `\b…\b` a second time, a copy in which a dropped boundary
  moved four counts undetected. It fails closed: an unreadable source, a
  block whose delimiters have moved, a table reformatted out of recognition,
  or a token claimed twice all raise, because "I found nothing" must not be
  an answer it can return. The two float constants recording the pre-#36
  matcher's score are gone; that list is kept instead and scored live, so
  both sides of "it must beat what it replaced" move together. The
  `## [0.6.0]` entry below keeps the old figures as the record of what was
  believed then.

- **`register_source()` refuses `resumable=True` over a fetcher that cannot
  accept the resume keywords** (#105, review of PR #114). `sync()` reads the
  descriptor, so the mismatch used to raise `TypeError` inside the per-day
  handler — failing every day of that source, on every run, forever, at a
  place naming the day rather than the registration. A `**kwargs` parameter
  satisfies the check, since that is how the built-in fetchers absorb
  per-source configuration.

- **The PubMed page walk's fixed stride is now documented and pinned** (#96,
  closed as correct). `retstart` indexes the *session's UID list*, not the
  records delivered so far: measured against esearch's own `IdList`, a page's
  record elements are exactly the slice it named, in order. So a record
  missing from a page was requested and not returned, not postponed — and
  advancing by what arrived, as #96 proposed, would re-request the tail of
  every short page, deliver those records twice and count the duplicates as
  delivery, hiding a real shortfall from `reconcile_delivery`. No behaviour
  change; two tests now fail against that "fix".

- **`install_defaults()` says when it installs nothing** (#73, found in
  review). A `default_dir` that is not a directory — a typo, or a path that
  does not exist yet — made the method a silent no-op that reported success,
  which is the shape of the bug it exists to have fixed; it now logs a
  `WARNING`. Having configured neither directory stays at `DEBUG`, since
  that is a legitimate way to use the engine. Templates are also scanned in
  sorted order now, so which of them are installed before a failure is
  reproducible.

- **A default template is now copied byte for byte** (#73). `read_text`
  applies universal newlines and `write_text` translates back through
  `os.linesep`, so the installed file's line endings need not have been the
  source's — on *either* platform, wherever the default file's endings
  differ from the platform's convention, and not on Windows alone. Since
  bmlib ships no templates, `default_dir` is the caller's own directory and
  may hold CRLF on a POSIX host just as easily. What this buys is fidelity
  of the installed artefact for whatever tool opens it next; it is not a
  claim about what reaches a model, since the loader reads every template
  with `read_text` in any case. No stored value moves and no signature
  changes; anyone who has already installed the defaults keeps the copies
  they have, since an existing file is still skipped.

### Fixed

- **A caller's DOI is stripped, and a blank one is no DOI** (`transparency`
  and `fulltext`, #475, found by PR #473's review of #470). #470 gave a
  caller's PMID both rules and the DOI neither, so a blank DOI was truthy:
  `analyze("d", pmid="  ", doi="  ")` sent `.../works/  ` to CrossRef,
  `.../works/doi:  ` to OpenAlex and `DOI:"  "` to Europe PMC and built a
  result from whatever came back, and `fetch_fulltext(doi="  ")` searched
  Europe PMC, asked NCBI's ID Converter and Unpaywall, and returned
  `https://doi.org/  ` as the article's link. A padded DOI (`" 10.1/x\n"`)
  was sent padded at every request. The maintainer's choice
  (2026-10-17): strip surrounding whitespace, count a blank DOI as none, and
  **no shape check** — a DOI is any prefix and any suffix, so a check is easy
  to get wrong in the refusing direction (`docs/DECISIONS.md`).
  - **What a caller sees change.** `analyze()` returns `NO_IDENTIFIER` and
    sends nothing when neither identifier is usable, and raises `TypeError`
    for a `doi` that is neither `None` nor a `str` — before any request and
    whatever the settings, as for a PMID (an `int` DOI used to be
    interpolated). `fetch_fulltext()` raises `"No identifiers provided"` for
    a blank DOI given alone, where it returned a `doi.org` link; a DOI that
    is not text is set aside with a WARNING and counted once on the
    exhaustion report, as a refused PMID is (#478), so the two modules
    differ in what they do with a bad DOI and not in which DOIs are bad —
    `_normalise_doi` restates `_caller_doi` and a test holds them to
    agreeing. `_retrieve` takes a tuple of refusals where it took the PMID's
    alone. The `identifier` cache key is the caller's own and is not
    stripped: a padded one still names its own cache entry (a *blank* one
    names every blank caller's, which is older than this change and is
    #485).
  - **Three more calls that returned a link now raise or link elsewhere**
    (PR #484's review), every one a link built from a DOI that was not
    usable: a blank or non-text DOI beside a `pmc_id` or `fulltext_sources`,
    when nothing is retrieved, raises `"Nothing retrieved and no DOI or PMID
    to fall back on — …"` where it returned `https://doi.org/  `; a DOI that
    is not text given alone raises the same where it returned
    `https://doi.org/10`; and a blank or non-text DOI beside a usable PMID
    falls back to the PubMed link (`source="pubmed"`) where it returned the
    `doi.org` one (`source="doi"`). The first two belong under 0.11.0's
    breaking heading beside the blank DOI given alone.
  - **A refusal's WARNING names the article** (PR #484's review): on a call
    that succeeds by another identifier it is the refusal's only trace, and
    `Not a usable DOI: 10 is not text` names no article on its own, so both
    the DOI's and the PMID's (#478) now end `continuing without it (also
    given: identifier='10.1/x', pmc_id='PMC1')`, or `(no other identifier
    given)`, and are logged once both identifiers are read.
  - **The API sampler draws a DOI as `analyze()` sends it**:
    `scripts/sample_api_failures.py` imports `_caller_doi` as it imports
    `_caller_pmid`, and `DrawnRecord` refuses a DOI that is not already in
    that form. No draw has measured a padded or blank DOI, so this pins a
    direction. `TransparencyResult` stores no DOI, so what moves is what the
    remotes are asked, and so what an analysis reads.
  - **Rust**: the port follows in #483; the oracle does not
    exercise a caller's DOI (41 clean).

- **A JATS contributor carries its affiliations** (`fulltext`, #145).
  `JATSAuthorInfo.affiliations` was public, documented and always `[]`: the
  parser had no `<aff>` handler. It now holds each `<aff>`'s text as
  deposited, whitespace collapsed, less its `<label>`, a leading `<sup>`
  marker (Frontiers' house style, every one of 3,893 served a number) and any
  `<institution-id>`, in the order the contributor links them, each distinct
  text once. No
  separator is inserted between address elements: 61 of the ~32,000 served
  `<aff>` set two side by side, and one is `<addr-line>L</addr-line><addr-line>ondon</addr-line>`.
  A trailing `;` or `,` typed inside an `<aff>` is kept (180 of 31,606
  served); whether to strip it is #481.
  - **Who receives an `<aff>`** follows the JATS Tag Library's *Tagging
    Affiliations*, and the maintainer chose the rules for what it leaves open
    (2026-10-17). An `<aff>` inside the `<contrib>` (or its `<collab>`), or
    one an `<xref rid>` in it names, is the contributor's; the IDREF decides,
    whatever `ref-type` says. A contributor with neither inherits every
    unlinked `<aff>` standing directly in its own `<contrib-group>` (the Tag
    Library's *single group affiliation*) where no author in that group links
    one, or, failing that, every unlinked one directly in `<article-meta>`,
    never for a consortium's roster and only where no author in the article
    links anything. "Unlinked" means no contributor's `<xref>` names it, an
    editor's included; "no author links" leaves an editor's link out, since
    it names the editor's affiliation. An editor's `<aff>`, a journal's and a
    citation's reach no author.
  - **A `<target>`-anchored block is split** (the maintainer's choice): some
    publishers deposit every affiliation in one `<aff>` with a `<target id>`
    each author's link names, and each link now receives the text from its
    target to the next, the marker and a trailing `;`/`,` left out. Before
    the split these were the only unresolved links measured (111 in 13 served
    articles, 566 in 34 archive); all of them resolve now. An
    `<aff-alternatives>` is one affiliation, its first version to carry text
    read.
  - **Counted** once per article at WARNING: a declared `ref-type="aff"`
    link naming no `<aff>` (0 in both artifacts once targets resolve); a link
    whose `<aff>` carried text bmlib read as empty (1 served article, a
    marker's `<sup>` holding the institution's name, and 0
    archive); and an affiliation nothing links that no rule hands out — a
    whole `<aff>`, or one part of a `<target>` block — 15 of 8,118 served and
    188 of 97,909 archive articles, every inspected one an
    orphan id (*"Investigation performed at …"* notes, a deposited heading).
    A link naming nothing, or reading as empty, is still a link: its
    contributor inherits nothing in its place. An
    `<aff>` takes a buffer and merges back where it stands, so no other route
    moves; one inside a `<collab>` is cut from the consortium's name
    (`_NOT_A_NAMES_TEXT`). `ParseUnwindState.open_affiliations` audits the
    new frame stack.
  - **What moves**, diffed against `main` by value in one process: over the
    8,118 served articles of `PMC10030002_PMC10040000.xml.gz`, `affiliations`
    in **7,578**, 52,801 of 54,932 authors (96.1%) receiving at least one;
    over the 97,909 archive articles of
    `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`,
    **96,502**, 687,759 of 709,519 authors (96.9%). Every other field and the rendered
    HTML move in **0** in both: the cached HTML prints names only, and
    whether it should print affiliations is #480.
    `RENDERER_VERSION` goes to 3 all the same, since cutting an `<aff>` out
    of a consortium's name can move the byline (0 measured) — and, the cut
    being asked wherever a name is read, a cited `<collab>`'s
    `references[].authors` too (`['WHOGeneva']` becomes `['WHO']`;
    `references` moves in 0 articles of either artifact).
  - **The pre-PR review's two fixes**, both shapes no artifact deposits: a
    `<collab>` inside `<collab-alternatives>` keeps its `<aff>` (it was cut
    from the name and filed nowhere, silently), and a `<target>` wrapped in
    its marker's `<sup>`, `<label>` or emphasis, or deposited right after its
    `<sup>` marker, still splits its block (it had raised a false *"named no
    `<aff>`"* WARNING, or left the next segment's marker in the text). The
    34 archive blocks all deposit `<target id><sup>N</sup></target>`.
  - **PR #482's review** (five agents) found the group rule guessing where
    the article rule declined to: a group mixing linked and unlinked authors
    handed its unlinked `<aff>` to the unlinked ones, 0 served and 8 archive
    articles (`PMC12165857` gave some eighty affiliations nothing references
    to each of nine consortia). The group rule now asks its own group as the
    article rule asks the article, so those affiliations are counted: 27
    archive authors lose an affiliation they were wrongly handed (687,786 →
    687,759 receiving one), the unassigned count rises from 180 to 188
    articles, and the served bundle does not move. The
    review also found three silent losses, each now reported: a link
    resolving to empty text (two `<target>`s in one `<sup>`, two at one
    point, a `<target>` holding the affiliation itself, a marker's `<sup>`
    holding the name); an unlinked segment of a `<target>` block, which "linked"
    per `<aff>` had exempted; and an `<aff-alternatives>` whose empty first
    version hid the next. A leading `<sup>` inside an `<institution>` is cut
    as a marker, which a docstring said it was not; measured, they are
    markers, 45 of 45 served and 144 of 144 archive. The audit's `open_affiliations` docstring had been spliced into
    `open_award_groups`'.
  - **Rust**: the port follows in the same PR. Five fixtures stay
    Python-only until the port has marked spans (#432, #426): an `<aff>` in
    a `<collab>` (plain, in `<collab-alternatives>`, a roster's own group
    `<aff>`, or a cited one) and an `<xref>` in an `<aff>`.

- **`FullTextService` sends a caller's PMID canonical, and sets an unusable
  one aside** (`fulltext`, #472 and #478: #472 was filed while fixing #470,
  and #478 from PR #477's review, two reports of one defect). `pmid` reached
  the Europe PMC query (`EXT_ID:{pmid} AND SRC:MED`), the ID Converter and
  the PubMed-URL fallback as given. A padded PMID therefore found nothing:
  Europe PMC's `EXT_ID:0033301246` has 0 hits where `EXT_ID:33301246` finds
  the paper (probed 2026-10-16 for #474), and the miss was recorded as Europe
  PMC holding no record. And nothing required digits, so `"1 OR 2"` widened
  the query past its `SRC:MED` guard. `_normalise_pmid` restates
  `TransparencyAnalyzer.analyze()`'s rules,
  and a test holds the two to agreeing: surrounding whitespace stripped; a
  blank one, `None` or an integer `0` is no PMID; an integer is its digits;
  anything else must be ASCII digits, not all zeros, and is sent without its
  leading zeros. **An unusable PMID is refused, not raised** — the
  maintainer's choice, where `analyze()` raises `ValueError` (or `TypeError`
  for a value neither text nor an integer; see `docs/DECISIONS.md`): a
  `WARNING` names it, ahead of the cache check so a cache hit reports it too,
  the exhaustion report records it once, and the chain makes the requests it
  would have made with no `pmid`, as for a malformed `pmc_id` (#304). Every
  way the caller's value can fail is refused, including what its own
  `__index__` raises and an integer too long for `str()`, since anything but
  a `FullTextError` would escape ahead of Tier 0 and lose the DOI and PMC id
  with it (PR #479's review). **A PMC ID passed as `pmid`** (`PMC` and ASCII
  digits) is refused as a PMID and **used as the `pmc_id`** when none was
  given — the maintainer's choice (2026-10-17), made once PR #479's review
  found that `main` retrieved such an article: the value reached NCBI's ID
  Converter as given, which resolves a PMCID (`ids=PMC7745181` answers
  `pmid: 33301246`, probed 2026-10-16), and refusing it alone lost the
  article. A caller's `pmc_id` beside it wins. The annotation widens to
  `str | int | None`, describing what was always accepted.

  **What moves.** A padded PMID now reaches the paper's Europe PMC record,
  PMC id and free PDF. A PMC ID passed as `pmid` goes straight to Tiers 1a
  and 1c, and is no longer sent to the Europe PMC search, the ID Converter or
  the PubMed-URL fallback. Any other unusable PMID is sent nowhere: the ID
  Converter is asked by the DOI instead, and with a usable `pmc_id` and no DOI
  the Europe PMC search is not made at all. It builds no PubMed link, so a
  call carrying nothing else raises `FullTextError` (`"Nothing retrieved and
  no DOI or PMID to fall back on — …"`) where `main` returned one built from
  the value; a whitespace-only one, with nothing else given, raises `"No
  identifiers provided"`. Both are the exception the method already
  documents. On an empty-handed exit the exhaustion report counts the
  refusal as one more failed attempt (`FullTextError`), as it counts a
  malformed `pmc_id`, though no request was made. **`_PMC_ID_RE` matches
  ASCII digits only** (#472's second question): `\d` matched every Unicode
  decimal digit, so `"PMC١٢٣"` passed `_normalise_pmc_id` into a URL path; it
  is refused now like any other malformed PMC id. On `_PMID_RE` the same flag
  is **inert** — its `[0-9]` is ASCII either way — so the first cut's claim
  that the mixed-script fixture `"1١٢"` killed its removal was wrong (PR
  #479's review): that fixture pins the `[0-9]` spelling, and the analyzer's
  identical `_PMID_RE` carries the same inert flag. The review's mutation
  sweep of the new code killed 8 of 8.

- **The PubMed record read is the one asked about** (`transparency`, #474).
  `_parse_pubmed_signals` read the first `<PubmedArticle>` served whatever PMID
  it named, so an answer about another article stored that article's COI
  statement, trial registrations and grants as this paper's, at `read`, with
  no line — #470's defect, which #470 closed only at the request. It now reads
  the record whose own `MedlineCitation/PMID` is the PMID sent: a **direct
  child**, since a `<CommentsCorrections>` names other articles' PMIDs; among
  several records, the **matching one**, not the first (the maintainer's
  choice; the same wherever one record is served). Where none matches, the
  step stores the new **`PubMedStatus.OTHER_RECORD`** — the maintainer's
  choice over `UNREADABLE`, the record being readable and not this paper's —
  with the provenance line *"PubMed record not read (no record PubMed served
  carries the PMID requested)"* and a WARNING naming every PMID served.
  A record naming no PMID of its own takes it too. **A book is held to the
  same rule** by its `BookDocument/PMID` (PR #477's review): a set of books
  none of which is the one asked about is `OTHER_RECORD`, where it stored
  `BOOK_RECORD` at DEBUG, and a set whose record for the PMID is a book is
  `BOOK_RECORD` whatever else it carries, where a stray article beside it
  stored `OTHER_RECORD` of a set that carried the PMID. Where the matching
  record sits beside others, the others are named at DEBUG. No draw has seen
  any such answer; this pins a direction. Three changes ride with it, the first two
  probed live on 2026-10-16 and the maintainer's choice:
  - **PMIDs are sent without leading zeros** (`_canonical_pmid`), a caller's
    and a Europe PMC record's alike. efetch answers `0033301246`,
    `033301246` and `0000000000033301246` with `<PMID>33301246</PMID>`, and
    `01` with PMID 1, so the check needs the canonical form; and Europe PMC's
    `EXT_ID:0033301246` found 0 hits where `EXT_ID:33301246` found the paper,
    so a padded PMID-only analysis had no Europe PMC record. That was chosen
    over tolerating zeros in the comparison, which would have left it so. The
    PMID is not stored, so nothing stored changes spelling.
  - **A PMID-only Europe PMC lookup is `EXT_ID:{pmid} AND SRC:MED`**
    (`_europepmc_lookup_query`, the issue's "neighbouring hazard"). `EXT_ID:`
    matches a record's own id in every source, and `ETH` (theses, 176,799
    records), `CBA` (142,377), `HIR` (2,868) and `CIT` (624) number records
    with bare digits (each source's first page, probed). In nine of nine
    probed collisions, at ids from 367,763 to 879,929, the other source's
    record came **first** — for PMID 367763, a 1978 paper on pesticide
    metabolism, a 2003 study of soil nutrients — and every reader takes `records[0]` as
    this paper, so a PMID-only analysis scanned an unrelated work's abstract
    for COI and trial ids. With `SRC:MED` all nine returned the PubMed record
    alone, and twelve random PMIDs returned the same record as before.
  - **`FullTextService` makes the same lookup and takes the same rule**
    (`fulltext`, found by the PR's correctness review). Its Europe PMC
    search sends `pageSize=1`, so a colliding record was the only hit read: one
    carrying no `pmcid`, which lost the paper's free-PDF URL, and its PMC id
    where the ID Converter is off or misses too. Restated rather than
    imported, `fulltext` not depending on `transparency`, and held to agreeing
    by a test. Its PMID is validated and canonicalised too since #472/#478, above.

  **What moves.** For a PMID-only analysis of a PMID that is also a numeric id
  in one of those four sources, the Europe PMC record read and everything
  read from it (its abstract's COI, data-availability and trial-id scans, the
  full-text address and `full_text_status`, and so `coi_disclosed`,
  `trial_registered`, the score and `risk_indicators`), and what `FullTextService` finds for such a
  PMID; the number of such PMIDs is unmeasured, the
  four sources holding 322,668 records. A padded PMID-only analysis gains its
  Europe PMC record. `pubmed_status` (unreleased since #227) gains a member.
  Nothing else moves on any answer a probe has seen.

  **The API sampler follows.** It probes the lookup query the analyzer
  builds, imported, where it had restated `EXT_ID:{pmid}`; its agreement net
  compared the DOI lookup alone, so the restated query survived the analyzer
  gaining `AND SRC:MED` with every test green, and now compares every
  identifier shape. `_xml_kind` gains the efetch kind `other-record`, counted
  as an unusable trial-draw body, and its agreement test drives the
  analyzer's own reader where it had compared an XPath restated in the test.
  Since PR #477's review an `other-record` in the main efetch population is
  an ERROR naming the record and an exit-code term (`refutations_of_474`), as
  the same body in the trial draw already was, and the efetch kinds are a
  named partition (`_USABLE_EFETCH_KINDS`) a new kind must choose a side of.
  The Rust enum gains the wire name `other_record`; the oracle's 25 PubMed
  record cases name PMID 1, the PMID every case already asks about, so no
  expected value moves.
  The port's record check follows in #476. Mutation: 19 mutants, all
  killed; the sampler's `.strip()` mutant only after a padded-PMID fixture
  was added, and the 19th was the `FullTextService` literal. PR #477's review
  found three more surviving — the `OTHER_RECORD` line's wording, the
  efetch probe's `served=` argument, and the mixed book-and-article set —
  each now killed by a test; a sweep of 15 mutants over the review's own
  changes killed all 15, the last after a fixture naming the PMID twice.

- **A PMID is sent only as ASCII digits** (`transparency`, #470). The issue
  reported a stored-status defect: a malformed caller PMID's HTTP 400 stored
  `pubmed_status = request_failed`, which invites a retry that cannot
  succeed. **Probed before fixing, the premise held only for an id with no
  digits at all.** NCBI's efetch reads every run of digits in its `id` as a PMID
  of its own and answers 200 (2026-10-16):
  - `PMID:33301246`, `33301246abc`, `-33301246` and ` 33301246 ` serve the
    right record.
  - `33301246.5`, `33301246;1` and `1e5` serve two records.
  - `v2 33301246` serves PMID 2 *first*.
  - `PMC7745181`, a PMCID passed as a PMID, serves PMID 7745181, an unrelated
    1994 article.

  Only `abc` drew the 400. `_parse_pubmed_signals` read the first
  `<PubmedArticle>` (until #474), and Europe PMC's `EXT_ID:` search (sent unquoted) finds
  nothing for any of those shapes. So the other article's COI statement,
  trial registrations and grants were stored as this paper's, at `read`, with
  no line at any level: a **wrong value**, silent, and worse than the issue's
  defect. #188's rule applies: a request whose answer is wrong before it
  leaves is not made.
  - **A caller's PMID** is stripped of surrounding whitespace and must then
    be ASCII digits. Otherwise `analyze()` raises `ValueError` naming the
    value: at the entry, before any request, even with a DOI beside it and
    even when analysis is disabled. This was the maintainer's choice over a
    new `PubMedStatus` member: the input is the caller's, so the caller is
    told, as `sync()` refuses a bad date. Shapes NCBI happens to read as
    meant are refused too; stripping a `PMID:` prefix is a guess. A blank
    value counts as no PMID, as `""` always did. An integer is accepted as its
    digits, having always worked — anything `operator.index` accepts, so a
    NumPy or pandas integer too — and an integer `0` counts as no PMID, as it
    always did. A string of zeros raises, PMIDs starting at 1, and so does a
    negative integer. `bool` and any other type raise `TypeError`.
  - **A Europe PMC `pmid` of the wrong shape** — not ASCII digits, or all
    zeros — is the remote's, so it costs the step rather than the analysis
    (also the maintainer's choice). It is tallied by #209's coercion tally
    with its value named (*"EuropePMC pmid ('PMC7745181' is not ASCII
    digits)"*, *"EuropePMC pmid ('0' is all zeros)"*), PubMed is not asked,
    and `pubmed_status` is `not_asked`, whose stored line now reads *"no
    usable PMID was supplied or found"*: Europe PMC served one and bmlib
    refused it. The tally's WARNING now reads *"of the wrong type or
    shape"*.
  - **`re.ASCII`** on the new `_PMID_RE` and on the full-text accession
    pattern, both structured identifier fields. `\d` matches every Unicode
    decimal digit, so `PMC١٢٣` passed the full-text guard and was sent; it
    now stores `not_attempted`, as any malformed `pmcid` does. No draw has
    seen one, so this pins a direction.
  - **An NCT id in another script's digits is sent in ASCII.** An abstract is
    prose, and `NCT٠١٢٠٦٠٦٢` names trial NCT01206062 exactly. The abstract
    heuristic and `<DataBankList>` both match any decimal digits and send the
    ASCII accession, so one trial written two ways counts once towards the
    citation-list threshold. The PR's first cut put `re.ASCII` on this
    pattern too, which stored `not_registered` about such an abstract in
    silence and let a non-ASCII id drop out of that count (PR #473's
    review).
  - `scripts/sample_api_failures.py` draws a record's PMID through the
    analyzer's own `_caller_pmid`, imported, so it probes nothing `analyze()`
    would refuse. A record skipped for its PMID is counted apart
    (`Draw.refused_pmid_records`, its own report line and exit-code term):
    folded into `unusable_records`, it was reported as carrying *"neither a
    DOI nor a PMID"* beside a DOI. And the lookup body's `pmid` is read under
    an open coercion tally, so a refused one is recorded (`pmid_refusal`)
    and counted in the addressing table rather than read as absent: outside
    `analyze()` the refusal had been silent, so no draw could have counted
    one. One sampler test's surrogate-PMID row was removed, and another was
    replaced by one asserting that `DrawnRecord` refuses such a PMID.

  **What moves.** No measured population for any of these: the caller's
  input is outside every draw, and until this PR no draw could count a
  wrong-shaped Europe PMC `pmid`.
  - A downstream passing a malformed PMID now gets an exception where it got
    a result; BioMedicalNews catches per paper, so such a paper stays queued
    and logs each run.
  - A DOI-only analysis whose Europe PMC `pmid` is refused stores
    `not_asked`, with that provenance line and a WARNING, where it stored
    `read` and another article's signals (or failed a request).
  - A full-text accession in non-ASCII digits stores `not_attempted` where
    it was requested.
  - An NCT id in non-ASCII digits is now requested as ASCII; on `main` it
    went into the URL as written.

  Mutation: 19 mutants, all killed, one only after a fixture for Europe
  PMC's blank `pmid`; PR #473's review fixes, 11 more, all killed. The Rust port follows in #471. #472 is the
  same unchecked PMID in `FullTextService`, unmeasured and a decision.

- **No text body a remote serves escapes `analyze()`** (`transparency`,
  #463). `_parse_pubmed_signals` caught only `ET.ParseError`, and
  `ET.fromstring` raises `UnicodeEncodeError` — a `ValueError` — for a
  `str` carrying a lone surrogate, which httpx makes out of well-formed bytes
  served under UTF-7 (`+2AA-`) or `unicode_escape`. Probed over thirteen
  shapes on Python 3.11 and 3.13 (expat 2.8.1), that is the only refusal
  that is not a `ParseError`; it now WARNs as *"not parsable XML"*, naming
  the exception's type, and yields no PubMed signals. **The issue's remedy
  was narrower than the contract it invoked.** #199's net stopped at the
  JSON readers — its client 404s PubMed and the full text as "a different
  layer" — so no fixture ever served a surrogate to either text endpoint. A
  `str`-holding fake can express the PubMed row, but not a body whose decode
  is httpx's under the remote's charset, so a new net serves thirteen bodies
  per text endpoint through real `httpx.Response` decoding, over both
  identifier columns: **12 of 52 rows escaped on `main`, 6 per column** —
  the three surrogate rows at PubMed, and three the issue did not name: the
  full-text path read `resp.text` outside any handler, so httpx's own decode
  failure left `analyze()` for a `charset=utf-16` body with no BOM (a
  `ValueError`: `UnicodeDecodeError` on Python 3.13, a bare `UnicodeError`
  on 3.11 and 3.12) and for a codec that does not decode bytes to text
  (`rot13`'s `TypeError`, `base64`'s `AssertionError`). **New member
  `FullTextStatus.UNDECODABLE`, a refusal** — the maintainer's choice
  (2026-10-16) over `REQUEST_FAILED`, which the first cut stored on #190's
  empty-body argument: bytes arrived at HTTP 200 and the same bytes come back
  on every re-run, so a status inviting a retry would mislead. An empty body
  stays `REQUEST_FAILED` under any charset. **The correctness review found a
  false ERROR the fix opened**: `rot13`'s `TypeError` is a `_BUG_TYPES`
  member, so the type-based reporter logged *"can only mean a bmlib defect"*
  for the remote's own declaration — at the new full-text guard, and already
  at PubMed's `_request_text`. A declared non-text codec is now recognised
  before the read at both (`_non_text_charset`), whatever httpx raises; a
  `_BUG_TYPES` member raised by the read otherwise is still bmlib's, at ERROR
  with `REQUEST_FAILED`. **PR #466's review narrowed the refusal to the
  remote's bytes**: the first cut stored `UNDECODABLE` for anything the read
  raised short of a `_BUG_TYPES` member, so an unread stream (httpx's
  `ResponseNotRead`) or a `MemoryError` became a durable *"served and
  refused"*. Only a declared non-text codec or a `ValueError` from the decode
  stores it now; anything else is `REQUEST_FAILED` at WARNING, its line
  making no claim about the body. The charset test moved inside the read's
  handler at both endpoints — outside it, `resp.content` on an unread stream
  left `analyze()` — and a charset name `codecs.lookup` refuses with
  `ValueError` (a NUL) is read as unknown. Every `UNDECODABLE` line now names
  the bytes served, as every other refusal's does, and the URL. **Population: none seen.** No draw has looked, and
  probed on 2026-10-15 PubMed's `efetch` declared `charset=UTF-8` and
  Europe PMC's full text no charset (decoded as UTF-8), so neither is
  reachable unless a remote changes what it declares; a direction. **What
  moves:** nothing for a body either endpoint has been seen to serve; for
  these bodies, an exception becomes a stored result. `full_text_status` is
  itself unreleased (#161), so the new member costs a downstream nothing a
  release has not already priced. **The sampler, three ways.** Its #463 guard
  is a second protection: the trial path's surrogate body yields empty
  signals as `analyze()` does, so the record falls back to its abstract's
  accessions, and a stand-in `ValueError` keeps the guard and its exit-code
  term pinned (the issue's own comment said nothing there would need to
  change; two tests did). It filed a body httpx could not decode as *this
  script being wrong*, flipping the exit code, while bmlib reads it as the
  remote's; it is a measured `undecodable` shape kind now
  (`_remote_cannot_be_decoded`, restated rather than imported). And **every
  efetch body bmlib cannot read is one population failure** (PR #466's
  review): the first cut counted an undecodable body and not a surrogate,
  unparsable or empty one, which demote the record to the abstract
  heuristic identically — all are `unusable body (<kind>)` now, by the
  sampler's own `_xml_kind`, while `no-citation`, NCBI's answer about the
  identifier, is not counted. At the full text, an `undecodable` 200 was
  printed as `200-empty` and passed both fail-closed refutation checks; it
  is `200-undecodable` now, and a 200 carrying bytes counts against #457 and
  #188 whether or not it decoded (`AddressProbe.answered_with_bytes`).
  `unencodable` stays a kind of its own, to size a population no draw has
  seen. Mutation: 11 mutants over the first cut, 10 killed — narrowing
  `ValueError` to `UnicodeEncodeError` survives, an equivalent mutant over
  every shape probed, stated at the site — and 16 over the review's fixes,
  14 killed on the first sweep; the two survivors were fixture gaps (an
  unknown charset name read as non-text would refuse a body httpx decodes
  as UTF-8; a sampler kind function's own `ValueError` filed as the
  remote's), both pinned now. The Rust port carries the new member so its
  oracle corpus, which enumerates the enum, regenerates, and an oracle case
  now pins its provenance line (a changed string passed `cargo test`
  before); its own fetch path stores `RequestFailed` for the equivalent body
  and decodes differently, a parity gap filed as #467. **CI**: the first
  push asserted the 3.13 exception name and failed on 3.11 and 3.12; the
  test now asserts the decoder's message. A JSON `\ud800` escape in an
  industry funder's CrossRef name still reaches `risk_indicators` verbatim
  (`"Industry funder: …"`); that is a legal `str`, `json.dumps` with its
  default `ensure_ascii` stores it, and it raises only for a downstream
  writing the string to a text column itself — not filed.
- **A Europe PMC full-text 500 for a record listed `isOpenAccess: N` is
  stored as not served** (`transparency`, #457; option 2 chosen by the maintainer
  2026-10-13). Since at least 2026-10-12, when it was first seen (the
  sampler read all 404s on 2026-09-09), Europe PMC's `{accession}/fullTextXML`
  answers **HTTP 500** where it answered 404 for an article it holds and does
  not serve. The 2026-10-12 response body (quoted on the issue) is a generic
  Spring Boot error. A 404 was the only quiet `NOT_SERVED` branch, so every
  analysis of a closed-access paper began logging a WARNING and storing
  `REQUEST_FAILED`, which says no one answered and invites a retry that
  cannot succeed. Measured on 2026-10-13: the API sampler read 52 of 58
  full-text probes not served, **every one a 500**. A hand-taken scratch
  draw (not in the repo; `IN_EPMC:y`, 15 per cell) split cleanly on the
  record's own flag. Over `pmcid` addresses (2004/2014/2024), **45 of 45
  `isOpenAccess: N` answered 500 and 30 of 30 `isOpenAccess: Y` served**; the
  Y/2004 cell drew no `pmcid` record. Over `PPR` accessions, which reach the
  branch by `id`, 15 of 15 `N` answered 500 and 15 of 15 `Y` served. A 500 is
  also what a server fault looks like, so the status alone cannot decide. A
  500 for a record whose `isOpenAccess` is exactly `"N"` now stores
  `NOT_SERVED` at DEBUG, with its own log line saying why. Every other 500
  keeps `REQUEST_FAILED` at WARNING: an open-access record, one that does not
  say, or a malformed flag, which `_json_text` refuses and the per-analysis
  coercion tally reports. No closed-access record has been seen to serve (0
  of 53 under the 404 regime, 0 of 60 now; a floor, not a proof), so
  `NOT_SERVED` is the outcome every draw supports even during an outage.
  **The flag interprets an answer and never gates a request**, so nothing
  that would have served is lost; #216 refused that gate. The sampler's
  `FIELD_PATHS` gains `isOpenAccess`; the `ast` net holding it equal to the
  analyzer's reads is what caught the omission. **What moves:** against
  0.10.0, nothing, since `full_text_status` is itself unreleased (#161).
  Against `main`, `full_text_status` and its provenance line go from
  `REQUEST_FAILED` to `NOT_SERVED` for every analysis whose record is listed
  `isOpenAccess: N` and whose accession answered 500. No score moves, because
  neither branch returns text, both scan the abstract, and nothing in scoring
  reads `full_text_status`. Mutation: 8 mutants over the branch and its
  caller, all killed. A ninth, found in review (forwarding the raw flag, which
  the status alone cannot see because `["N"] == "N"` is False), is killed by
  an assertion on the coercion tally. PR #461's review added tests
  (a served `"N"` article is still analysed, a 500 carrying an error page,
  `"n"`/`" N"`/`"No"`/`"U"` staying loud, the stored provenance line end to
  end, a 501) and the sampler rows that make the split re-derivable:
  `isOpenAccess` by status over the addresses bmlib sends, and
  `refutations_of_457`, an ERROR and exit-code term for a closed-access
  address that serves. Whether an unserved open-access record also answers
  500, and so stores *"nobody answered"*, is filed as #462.
- **`transaction()` refuses a connection in a mode it cannot honour** (`db`,
  #449; option 1 chosen by the maintainer 2026-10-08). It relied on each
  driver's default transaction handling and never checked, and each other
  mode failed **silently**. On psycopg2 with `autocommit = True`, every
  statement committed on its own: measured, a write survived a failed
  outermost block, and `sync()`'s per-day `pg_advisory_xact_lock` (#447) was
  released at the end of its own statement, so #447's lost update came back.
  Only a *nested* block raised (`NoActiveSqlTransaction`). On Python 3.12+
  `sqlite3` opened with `autocommit=True`, `commit()` is a no-op, so the block
  never committed and held the write lock until the connection closed.
  `autocommit=False` (PEP 249 mode), which the issue did not name, keeps a
  transaction always open, so every block took the nested branch and never
  committed. Measured on Python 3.13 / SQLite 3.53.1, a second connection saw
  0 rows in both `sqlite3` modes. **New public function**
  `bmlib.db.require_transaction_control(conn)` raises the **new public
  exception** `bmlib.db.TransactionModeError`, a `ValueError`, for all three,
  and for any other connection whose `autocommit` is not `False` — taken for
  psycopg2's, it cannot be shown to make a block atomic. `transaction()` calls
  it at every level before the block runs, and `sync()` calls it at its
  entry, ahead of `ensure_schema()` and every request; its per-day handler
  lets the error through rather than logging it as the fetcher's failure.
  PR #450's review found three more silent paths, all closed here:
  `create_tables()` decides its commit by `transaction()`'s nesting rule, so
  on `autocommit=False` it never committed and `ensure_schema()` and
  `run_migrations()` stored nothing (measured: a reopened file held 0
  tables) — it now refuses before any DDL; `connect_sqlite()` asks for
  `LEGACY_TRANSACTION_CONTROL` by name on Python 3.12+, since Python has
  announced the default will become `autocommit=False`; and a mode changed
  *inside* a block is caught as the outermost block exits, which rolls back
  what is pending and raises `RuntimeError` (measured on `sqlite3`: an
  `isolation_level = None` or `autocommit = True` set mid-block left both
  writes of a block that raised). `sqlite3`'s legacy transaction control is
  supported at every `isolation_level`, `None` included. **Nothing stored
  moves.** A caller passing such a connection gets a `TransactionModeError`
  where it used to get writes that were not atomic (psycopg2) or never
  committed (`sqlite3`). Mutation: 8 mutants, then 13 after review, 12
  killed. The survivor, `sync()`'s own entry call, is equivalent now that
  `create_tables()` refuses first (see `docs/DECISIONS.md`); the first
  round's equivalent `return` is load-bearing now and killed.

- **A re-fetch no longer settles an unfinished day below half its peak** (`publications.sync()`,
  #346; rule chosen by the maintainer on 2026-10-06). `download_days.record_count`
  was replaced by whatever the latest fetch of a day stored, never compared
  with what earlier fetches had stored. Since #325 a bioRxiv or medRxiv day is
  fetched on every run for ninety days. If the fetch that settles a day met
  `/pubs` serving its quiet-day body (`collection: []`, no `total`), that body
  would reconcile as a clean empty day: the row would go 105 → 0 and become
  durable, and every record `/pubs` had paired to the day since the last good
  fetch would be lost, with no line at any level. No such `/pubs` incident has been observed.
  The path is real, though, and the same transition exists for any source on
  a day captured before it was over (#95).

  **New column** `download_days.peak_count` (and `DownloadDay.peak_count`):
  the most records any fetch of the day has stored since the column was first
  written, added empty to an existing database by `ensure_schema()`. `sync()` compares each fetch with it
  before writing the row:
  - a completed fetch storing fewer than `SHORTFALL_FAILURE_RATIO` (50%) of
    the peak **fails** the day, with an ERROR and a `SyncReport.errors` line,
    when the stored row is not yet final (failed, or completed before the day
    ended or settled, the test day selection uses) and the day is inside its
    **refusal window**, `settle_days` + 30 days after it ended (120 days for
    the preprint sources, 30 otherwise). The peak is kept, so the next
    quiet-day body is held to it too;
  - past the window, or on a final row (a `recheck_days` re-fetch, which is
    where a genuine upstream deletion lives), the lower count completes with a
    WARNING and a `SyncReport.notes` line naming the peak and which of the two
    let it through;
  - any other completed fetch storing fewer than the day was last *recorded*
    at — a completed row's own count, or the peak where the stored row is
    failed — completes with a note, and a failed fetch is written as before,
    its count being partial and the peak keeping the baseline.

  **PR review reshaped it** and both choices are the maintainer's. The first
  cut held a re-fetch to the stored `record_count`. That broke the upgrade:
  0.10.0's bioRxiv and medRxiv counts are of `/details`, preprints posted that
  day, which `/pubs` served 8% to 41% of on each of four probed days
  (2026-06-02: 256 against 104, each endpoint's `total`, probed by the review
  and reproduced), and rule 5 revisits every unsettled such row, so held to
  them such days would have been refused, and refused for ever, a refused row being failed and a failed preprint row being re-offered
  on every run. It also let a run of shrinks each above half of the last
  (105 → 53 → 27 → … → 1) settle a day on notes alone. A row with no peak is
  now held to nothing for a source declaring `settle_days` (#446 below holds
  one settling at once to its own count), the window ends every refusal, and the peak defeats
  the ratchet. **A second review** found the note judged against the stored
  `record_count` even where a failed or refused fetch had just written its
  own partial count there, so a partial recovery after an incident (refused
  at 0, then 60 of 105) completed with no line at any level; a failed row's
  count is no longer a baseline. It also made `_upsert_download_day` require
  the peak, a `None` there being what the rule reads as a row an earlier
  bmlib wrote.

  **What moves**: a new column, filled from the first fetch after upgrading.
  A completed re-fetch that falls below half the peak inside the window is
  stored `failed` and retried (on every run for a source declaring
  `settle_days`, otherwise while the caller's window covers it) instead of
  `completed`, and keeps its
  `download_day_parts` rows where the completed day deleted them. Every other
  shrink carries a note. Nothing stored moves for a day whose count does not
  fall, nor for a row an earlier bmlib wrote of a source declaring
  `settle_days` (one settling at once is held to its count, #446 below), and
  no publication row moves.
  The floor is the fetchers' own, fixed before measurement (#92), and the 30
  days is a margin as the settle period is. The cost: a genuine drop below
  half inside the window, most plausibly a tiny day losing its only record
  (1 → 0), is an ERROR on every run it is offered until the window ends or an
  operator deletes the day's `download_days` row, which the message says.
  **PubMed's zero-count guard changes remedy** for the same reason: deleting a
  day's `download_day_parts` rows no longer lets it complete inside the
  window, so its message and the manual now say to delete the `download_days`
  row as well. `DownloadDay.from_dict` refuses a `peak_count` that is neither
  `None` nor a non-negative integer, naming the field, rather than handing back
  a peak `sync()` would refuse to compare against; an absent key reads as
  `None`. The manual's
  `SyncReport` section, which had never listed `notes`, now does, and its
  fetcher contract says a `"completed"` walk can still be recorded failed.
  Mutation: 26 mutants over the final rule, 24 killed. Two are equivalent:
  `isinstance` for `type(...) is int` (neither driver returns a `bool` from
  an INTEGER column), and dropping `outcome.errors` from the refusal (it is
  reached only from a completed outcome, and `_resolve_day_status` adds
  errors only when it fails a day). The second review's 14 mutants were all
  killed. Tested on both backends. The Rust port gains the column and
  `DownloadDay::peak_count` here, its `from_json` refusing what Python's
  `from_dict` refuses (five new pubmodels cases), its schema and pubmodels
  corpora having gone stale; its sync still replaces the count, leaves a peak
  Python wrote as it was, and follows in #444.
- **A row an earlier bmlib wrote of a source settling at once is held to its
  own count, and two syncs of one day take turns** (`publications.sync()`,
  #446 and #447, both from PR #445's review; rules chosen by the maintainer on
  2026-10-07). **#446:** a NULL `peak_count` was held to nothing for every
  source, which is right for bioRxiv and medRxiv, whose 0.10.0 counts are of
  `/details`, and wrong for PubMed and OpenAlex, whose old count is of the
  population they still fetch: a 0.10.0 PubMed day captured before it was
  over (#95) could complete at 0, durable, on the first run after upgrading,
  with no line. For a source with `settle_days == 0` a NULL peak is now the
  row's `record_count`; a source declaring `settle_days` is held to nothing as
  before. A `record_count` bmlib could not have written, `NULL` included, is
  named at WARNING (and in `notes` when the fetch completed) and nothing is
  compared, the rule an unreadable peak already had.

  **#447:** the closing write of a day reads the stored row, judges this
  fetch against its peak, and upserts it, and nothing stopped a second sync
  of the same day reading the row in between. The issue expected SQLite to
  lose the update; **measured, it cannot** — a deferred transaction that has
  read cannot then take the write lock while another connection writes — so there the second
  sync raised `database is locked` out of `sync()`, losing the run's report.
  On PostgreSQL the second upsert wrote the peak it had computed from the
  stale read, lowering one the first sync had just raised (4 → 2), with no
  line. `TestTwoSyncsOfOneDay` forces the interleaving on two connections and
  reproduced both. Each transaction that writes a day — a part's flush and
  the closing block — now begins with `_lock_day`: a no-op `UPDATE` taking
  SQLite's one write lock, or `pg_advisory_xact_lock` on the source and day,
  which also covers a row that does not exist yet. On SQLite it also stops a
  concurrent commit refusing a store loop's write after its read, which
  `_store_records` counted as a failed record.

  **What moves**: a pre-upgrade PubMed, OpenAlex or third-party row that is
  not final and inside its 30-day window is refused, not completed, when its
  first fetch after upgrading stores fewer than half its old count; a final
  one completes with a note. Two concurrent syncs of one day wait for each
  other — on SQLite up to the connection's busy timeout, and on SQLite any
  other writer of the database can cause that wait. A wait that times out in
  the closing block now fails only that day: nothing has been written, the
  day gets an `errors` line naming its unflushed records and is left as an
  earlier run stored it, and the run goes on. The first cut let it leave
  `sync()` and lose every source's report (PR #448's review). No publication
  row moves. Mutation: 8 mutants, 8 killed, and the review's 17 more killed
  bar three equivalents; the advisory lock's key is the equivalent pair (a
  collision costs a wait, not a value). Tested on both backends, including
  two first fetches of a day with no stored row.
  The Rust port's sync rule is #444, which gains both.

- **A citation printed in prose stays in its sentence where it is typeset**
  (JATS, #391, #255; rule chosen by the maintainer). JATS admits a citation
  element in a `<p>`, and outside any `<ref>` a `<mixed-citation>`,
  `<element-citation>` or `<nlm-citation>` was cut out of the sentence whole,
  with no line at any level (a `<citation>` was merged whole by #390, below):
  its descendants merge into its
  buffer (#146), and only a `<ref>` read that buffer. Wiley's front-matter
  self-citation paragraph (`<notes><p content-type="self-citation">`) arrived
  empty and was dropped. A citation outside a `<ref>` now merges back
  exactly where a `<ref>`'s would write `citation`: a `<mixed-citation>`, or a
  `<citation>` carrying typeset text of its own. An element-only one
  (`<element-citation>`, `<nlm-citation>`, an untypeset `<citation>`) authored
  no string, so nothing of it is printed; it is now **counted**
  (`prose_citations_dropped`, one WARNING per article). Every one measured is
  an eLife-style dataset citation, and rendering those is filed as #439. Two
  readings change beside it:
  - **An element-only `<citation>` in prose** was merged whole by #390,
    running its parts together (`'Prose SmithJTitleJ Med2000 end.'`; 0
    served). It is cut and counted like an `<element-citation>` now.
  - **A `<p>` in a prose citation's `<annotation>` or `<fn>`** is the
    citation's text now and is not routed as a paragraph as well (0
    measured). Against `main` that is three readings: a `<citation>`'s note
    was printed twice and now prints once; a `<mixed-citation>`'s stood as a
    paragraph of its own and now prints inside the sentence; and an
    element-only citation's, which `main` printed as a paragraph, is now lost
    with the citation and counted with it. Whether a `<p>` is a citation's is
    asked of the open elements, not of the citation frames, so a frame a
    defect strands costs that citation and not every later paragraph; and an
    exhibit inside a citation's note keeps its own caption and footnotes.

  **Measured**, by a parser-instrumented survey and then by a two-checkout
  diff against `main` (0 uncomparable). Over the 97,909 archive articles of
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`: 4,640 printed prose
  citations in 3,753 articles, 3,541 of them #255's shape, and 455
  element-only ones in 182. Over the 8,118 served articles of
  `PMC10030002_PMC10040000.xml.gz`: 245 in 237, and 66 in 26. **What moves**:
  `html_content` in 3,753 archive and 237 served articles. `body_sections`
  moves in 3,746 / 235 (3,782 / 231 paragraphs gained, 521 / 12 changed in
  place, 0 lost, no title moved), the abstract in 169 / 2, and one archive
  figure caption gains its cited source. Every move is an insertion, and no
  other field moves. The self-citation renders among the front matter after
  the abstract (#230). `RENDERER_VERSION` goes to 2, so a populated cache
  re-fetches. **A `<citation-alternatives>` group printed in prose is one
  work** (the Tag Library admits it in a `<p>`): an element-only rendition
  beside a printed one is no loss, and the group counts once at its close.
  The review found this; counted per rendition, the WARNING claimed missing a
  citation the sentence prints (0 in either artifact). **Mutation**: 26
  mutants of the final code, 24 killed and 2 equivalent (the frame's depth
  match and the group's direct-child test), both recorded in
  `docs/DECISIONS.md`. A third equivalent, an explicit `<p>` merge, was
  removed from the code. **PR #440's review** settled four more edges, each
  0 measured: an empty rendition no longer excuses an element-only one in a
  group; a citation's own `<fn>` is not a table's footnote, whose marker was
  counted missing while the sentence printed it; an element-only citation in
  an `<array>` cell, which no table collects, is counted; and the WARNING says
  "deposited outside any `<ref>`". It ran 15 more mutants on the fixed code
  (13 killed, 2 equivalent terms removed), and filed #441 (a group of two
  typeset renditions prints both, as a `<ref>`'s `citation` does) and #442
  (an element-only citation inside a related work, invalid JATS, prints
  glue). Re-diffed against the PR before the review over both artifacts,
  the review's fixes move nothing. **The Rust port
  follows in this PR**: it pinned #391 as a reproduction, so the Python fix
  staled its corpus (JATS cases 74 → 85, two audit cases added). The
  prose-name instrument's `citation-in-prose` and `nlm-citation-in-prose`
  contexts are retired for `mixed-citation-in-prose`,
  `typeset-citation-in-prose` and `unprinted-citation-in-prose`, since a
  published name that changed its meaning would mislead a reader of an old
  table. The manual's index of counted drops also gains #257's and #413's
  lines, which it had omitted.

- **A cached rendering written before a renderer change is re-fetched
  rather than served for ever** (`fulltext`, #172; design chosen by the
  maintainer). `FullTextCache` stored `to_html()` output with nothing saying
  which renderer wrote it, and `get_html()` returned whatever was on disk. So
  no change to that output ever reached a populated cache, and almost every
  unreleased JATS fix in this section is such a change: the old entry decodes
  cleanly and looks right, and nothing in bmlib or a downstream could tell it
  from a fresh one. The manual's answer was "re-fetch", which is a documented
  limitation standing in for a fix. Now:
  - **The stamp.** Every `html/` and `abstracts/` entry opens with
    `<!-- bmlib-fulltext-renderer: N -->`, which `get_html()` and
    `get_abstract()` strip.
    - An entry stamped **older** than the new
      `bmlib.fulltext.jats_parser.RENDERER_VERSION` (1), or carrying no stamp,
      reads as `None` unless the new `stale_ok=True` is passed.
    - An entry stamped **newer** is served, so two stamp-aware versions
      sharing a directory converge rather than each discarding the other's
      writes. A reader that does not know the stamp — a bmlib before it, or the
      Rust port until #436 — serves the line as a leading HTML comment.
    - A PDF is not a rendering and is not stamped.
    - The stamp sits in the file, so an entry keeps its path: nothing is
      orphaned, and the cache key the Rust port mirrors does not move.
  - **The service re-fetches first, and keeps a stale entry for as long as
    the cache would still serve it.**
    - `FullTextService` asks, in `_check_cache`'s own order, whether what the
      cache would serve is stale: a current (or newer) HTML entry is served at
      once, a stale one sends the article to the chain, and only without HTML
      to serve is a stale abstract asked about (new
      `FullTextCache.stale_entries()`). So a stale abstract behind current full
      text never costs a request, and an unreadable one never costs the full
      text a lookup. One INFO line per re-fetched article.
    - After the chain, the cache is read again with stale entries counted. If
      that ranks above what the chain returned (full text > extracted >
      abstract > nothing on `content_kind`), or the chain raised, it is served
      exactly as the cache served it before the stamp. On a tie the chain's
      result is returned.
    - A stale entry is deleted (new `discard_stale()`, one INFO line per entry)
      only once the cache would no longer serve it: a current entry has been
      written ahead of it, or what the cache serves comes from the PDF. Never
      on the strength of what the chain *returned*, which is not what it wrote.
      Decided apart from what is returned, so an abstract behind a PDF that
      now yields text goes even when the cache's answer is served. A kept
      entry costs one retrieval per lookup and is retried; it never costs
      content.
    - It does not fall through to the next entry: beside a cached PDF, a stale
      HTML entry would return the PDF for good, and a stale abstract would
      never be re-rendered, since a PDF hit ends the chain.
    - The first cut deleted the stale entries *before* the re-fetch. PR
      review reproduced the cost: after the upgrade, one outage, a 429, or a
      Europe PMC host down while the PDF host answers, permanently lost the
      abstract cached beside a PDF, and every article of a cache used
      offline. The same review found that a read-only cache directory logged
      a false *"could not read"* WARNING for every article on every run. The
      failed delete is now outside the read guard and reported once per
      service, as itself, naming the article.
    - The second cut deleted on a comparison with what the chain returned, and
      the second review reproduced three more losses: a tie in which the chain
      found the body-less JATS abstract while the PDF tier failed (returned,
      never cached) deleted the only abstract, leaving a PDF hit with no text
      for good; a read of the cache that failed after the chain — a cached PDF
      that could not be opened, or a `FullTextCache` subclass whose `get_html`
      lacks `stale_ok` — read as "nothing older" and deleted the stale entry
      with nothing above DEBUG; and full text returned but not written (a full
      disk) deleted the stale HTML it could not replace. A read that fails now
      means "could not tell": everything is kept, the failure is reported per
      article at WARNING naming the exception, as the read guard reports one,
      and the unreadable entry is moved aside.
    - An undecodable entry still raises and is quarantined, bytes kept,
      including one found undecodable by the discard.
    - A first line that names the stamp but cannot be read as one (a BOM, a
      respaced line) is read as unstamped like a legacy entry, but its
      deletion is logged at WARNING: it may be a newer writer's spelling.
  - **The bump is mechanised** (`tests/test_renderer_version.py`).
    - It pins `RENDERER_VERSION` together with a SHA-256 of the normalised
      tokens of `jats_parser.py` and `models.py`, so any code change fails
      the test until someone decides whether it can move the output and
      re-pins.
    - Comments, docstring text, spacing and indentation width are left out
      (outside string literals: an f-string is kept as spelled), and so is the
      version's own value, so a bump is one edit. Exactly one bare
      `RENDERER_VERSION = <number>` must exist, or the test fails closed.
    - The digest is of the code, not of output over a fixture corpus. Nearly
      every JATS fix moves the output for a shape no fixed corpus held, so a
      golden digest would pass exactly the changes it exists to catch.
    - Python 3.12 tokenizes an f-string as several tokens, so each is folded
      back into one; the digest is the same on 3.11, 3.12, 3.13 and 3.14.
    - A second test fails on a bmlib import that the digest neither covers
      nor excuses, relative imports included.

  **What it costs a downstream.** Upgrading re-fetches every article whose
  HTML (or, beside a PDF, abstract) an earlier bmlib cached, at its next
  lookup. `abstracts/` is itself unreleased (#305), so a cache 0.10.0 wrote
  holds none: the abstract half applies to caches written by `main` and to
  later bumps.
  - No cached PDF is deleted. An article holding a PDF and an abstract may
    re-download its PDF during that re-fetch.
  - An article whose sources now give less than its cache holds keeps being
    retried, one retrieval per lookup, and keeps being served the older
    rendering.
  - A read-only cache can neither replace nor drop its stale entries, so it
    re-fetches its rendered articles on every lookup; where a discard is
    attempted and fails, one WARNING per service says so.
  - No field of `JATSArticle` or `FullTextResult` moves; each rendered entry
    on disk gains its stamp line.
  - HTML a downstream stored itself is not covered; record `RENDERER_VERSION`
    beside it.

  **Mutation**: on the final code, 33 mutants over the cache, the service and
  the tripwire, all killed. Getting there took five test additions:
  - three from the first sweep: a stamp with no line end, a version blanker
    accepting a non-number, and an import net that, run only on the real
    sources, could not fail;
  - one from the claims review: a staleness test at a non-zero version;
  - one from the final sweep: a tie the chain does not settle by
    overwriting.

  A 34th mutant was equivalent, and the dead line it targeted is deleted.
  After the second review, 18 more over the new discard rule, the staleness
  order, the probe and the stamp report, all killed once the probe's
  quarantine was pinned; the second review had found `_CONTENT_RANK`'s values
  unpinned, three of its mutants deleting stale full text with every test
  green. The version-pin test now also proves the digest moves when either
  real source does.
  **Rust follows** (#436).

- **A cross-reference marker, or a consortium's member roster, is not part
  of a name** (JATS, #425, #429; scope chosen by the maintainer). An `<xref>`
  is inline, so its text merged into the name around it. A cited `<collab>`
  holding nothing but a footnote marker became the author `'*'` (#425's 8
  references in 1 archive article). Another holding only a
  `supplementary-material` cross-reference became the author `'S10'`. A
  consortium's own name ended with its marker (`'ASPREE Study Group2'`,
  `'Regeneron Genetics Center4∗'`). **Every** `<xref>` in a `<collab>`,
  `<string-name>`, `<surname>` or `<given-names>` is now cut from the name,
  whatever its `ref-type`. A title cuts only note types (#423), because a
  title may carry a cross-reference a reader follows, and no type of one
  names a person or a group. A bare `<sup>` stays (`JMP® Pro`, `118th`).
  Found by the same survey, #429: a consortium's member roster
  (`<collab><contrib-group>`, which JATS admits) welded its members'
  affiliation markers, ORCID `<uri>`s, emails, `<aff>` text, `Jr.`, degrees
  and a nested group's `<on-behalf-of>` into the consortium's name. PMC10030589
  stored `'KNOW-CKD Study Group1111131111888813…for the Patient
  Recruitment99999…'`. The mechanism is #423's: the text still merges
  wherever it merged, marked by the span stack, and only the name arms read
  without it. So a `<mixed-citation>`'s `citation` string keeps a marker where
  it was typeset (`'WHOa. B.'`), and a name printed in prose keeps one too.
  `<contrib-group>` now takes a buffer so a roster arrives as one span. It
  merges back wherever it stands, so no route moves. A name the cut leaves
  empty names nobody, rather than an author `''` or an erased sibling
  `<collab>`.

  **Surveyed first**, over the served `PMC10030002_PMC10040000.xml.gz` (8,118
  articles), the archive `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`
  (97,909) and the served back-files PMC0–PMC1999999 (55,543). An `<xref>` in
  a name's own content (a roster excluded) is 2 / 34 / 2 names, every one in a
  `<collab>`, and 0 in a `<string-name>`, `<surname>` or `<given-names>`. So
  those three arms pin a direction. **Diffed against `main`** with both
  checkouts in one process (0 uncomparable; a self-check sees an unchanged
  field in every article):
  - Own `collab` moves in **24 values in 23 served articles, 174 in 144
    archive and 2 in 2 back-file**. Every move is a deletion. Reconciled
    **per article** against a markup prediction, with 0 mismatches in the
    archive and back-files. The served bundle's one predicted move that does
    not happen is a consortium declaring `contrib-type="collab"`, which is
    collected on neither side (#431).
  - By cause: served 22 roster values (21 articles) and 2 markers (2); archive
    149 roster (121) and 25 markers (23); back-file 2 markers.
  - `references[].authors` moves in **9 references in 2 archive articles**,
    each losing a phantom author.
  - `html_content` moves in **2 / 22 / 1 articles**. The cached HTML names
    the first five authors only, and this is exactly the set where a moved
    consortium is among them or a cited author moved. No other field moves.

  A figure or table `<xref>`, whose arm appends a link rather than merging,
  is marked where the link lands (found by the pre-PR review; none stands in a
  name in the three artifacts). An own `<collab>` holding nothing but a marker
  now names nobody, so #120's unnamed-contributor WARNING reports it.

  **A name's mark is its own kind, so a title does not cut it** (PR #433's
  review). A marked span carries whether it is a note's or a name's; a title
  cuts notes alone and a name cuts both. Untyped, a `<collab>` deposited in a
  title through a `<related-object>` (legal JATS 1.3) lost its `bibr` from
  the title, `'Reply to XYZ Group, a comment2'` where `main` and #423 keep
  it; a title now reads exactly as on `main` there, a roster included, less a
  member's note marker. A `<surname>` or `<given-names>` the cut would leave
  empty keeps its deposited text, since an emptied part leaves its sibling
  standing as the whole name (`'J'` for `J Smith`); both directions, 0
  measured, and neither moves a value the corpus diff above found.
  Mutation: 21 mutants at the PR's first cut, 19 killed and 2 recorded as
  equivalent; the review killed one of those on a legal route and found 8
  more surviving, so the span logic was reworked and swept again — 20
  mutants, all killed (`docs/DECISIONS.md`). Filed #434 (a cited roster's
  members become cited authors ahead of the group) and #435 (a double space
  where a roster sits mid-name), both older than this change.
  Filed: #430 (a `<collab>`'s directly held `<email>`, `<ext-link>` or
  `<on-behalf-of>` still welds; a per-element decision), #431 (a
  `contrib-type="collab"` contributor is not an author: 644 in 12 archive
  articles, 48 in 4 served) and #432 (Rust follows).
- **A note, or the marker pointing at one, is not a title's text** (JATS,
  #423, scope chosen by the maintainer). An `<xref>` is inline, so a note's
  marker merged into the title around it: the article's own `title`, and the
  `<h1>` of the cached HTML, ended `'Direct and spillover portfolio effects of
  COVID-19☆'`. Inside a citation every descendant merges (#146), so a cited
  title's own `<fn>` became part of `article_title` (`'TitleSee note'`), and a
  marker welded into an `<element-citation>`'s title too (`'Titlea'`), which
  the issue did not say. A marker is an `<xref>` whose `ref-type`, case-folded,
  is `fn`, `table-fn`, `author-notes` or `author-note` (the attribute is
  open, and the two JATS 1.3 Tag Libraries disagree: Archiving lists the
  singular, Publishing the plural, which is what deposits use); a note is
  whatever merges out of an `<fn>`. Their text still
  merges wherever it merged, now marked by a span stack parallel to
  `text_stack`, and only the `<article-title>` arm (own and cited) and the
  cited `<source>` arm read their buffer without it (the name arms joined
  them in #425, above, cutting a mark of their own kind as well). So a
  `<mixed-citation>`'s
  or typeset `<citation>`'s `citation` string still prints the note where it
  was typeset (the maintainer's choice), and body prose keeps a marker, which
  is how a reader finds the note (#124). A `<sup>☆</sup>` carrying no `<xref>`
  stays: no structure says it is a marker, and `<sup>2+</sup>` is the commoner
  title superscript; a bare marker glyph ends the own title in 0 served,
  5 archive and 1 back-file articles. A `bibr` cross-reference stays too. A cut leaves
  at most one space at its seam, and only where whitespace stood beside what
  it removed, so a cited `<source>` of `'J <xref>a</xref> Med'` stores
  `'J Med'`; that arm only strips its ends, so without the rule it kept two
  spaces, which the title arm's normalising had hidden (PR #427's review).

  **Surveyed first**: a cited `<fn>` is **0** over the served
  `PMC10030002_PMC10040000.xml.gz` (8,118 articles), the archive
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` (97,909) and the served
  back-files PMC0–PMC1999999 (55,543), and a footnote `<xref>` in a cited
  title is 1 back-file article. The issue's own shape is close to a
  direction. The population is the article's **own** title, which carries a
  note marker in 88, 628 and 98 articles. **Diffed against `main`** with both
  checkouts in one process (0 uncomparable; #413's
  `cited_page_parts_dropped` reproduces 21 / 169 / 303, so the harness reads
  the branch):
  - `title` moves in **88 served, 626 archive and 98 back-file** articles,
    reconciled per article against the survey. The archive's other 2 deposit
    an empty marker, which costs nothing.
  - Every one of the 812 moves deletes the marker and nothing else, always at
    the title's end: `†` 528, `☆` 114, `*` 95, `☆☆☆` 27, a digit `1` 24,
    and 24 more in other spellings (`∗†`, `§`, `a)`, …).
  - `references[].article_title` moves in 6 references of 1 back-file
    article, each losing a leading `*`.
  - `html_content` moves in exactly those articles (88 / 626 / 99, the
    99th being that back-file article, whose own title carries no marker),
    and no other field moves.

  Mutation: 17 mutants, 15 killed, and two equivalent ones recorded in
  `docs/DECISIONS.md`; a third, the note walk's order, is equivalent only
  while `<fn>` takes no buffer, and that is now pinned by a test. The parse
  audit gains `misaligned_note_spans`, reported at ERROR, since the span stack
  drifting from `text_stack` would cut a title at another buffer's offsets
  with no other line. A footnote `<xref>` inside a cited `<collab>` makes a
  phantom author `'*'` (8 references in 1 archive article); that is a name,
  not a title, so it is filed as #425. The Rust port follows in #426.
- **A citation nested in another citation's note is another work** (JATS,
  #414). A citation's `<annotation>` or `<fn>` holds a `<p>`, and a `<p>`
  admits a citation element or a whole `<citation-alternatives>`; the `<fn>`
  may stand in the citation, in its `<comment>`, or in almost any element
  inside it (an `<article-title>`, a `<source>`), and a citation's
  `<alternatives>` admits a `<table>`, whose `<td>` admits a citation too.
  (The issue said `<comment>`, which JATS 1.1-1.4 and NLM 2.3 do not let hold
  a citation; expat parses that shape all the same, and it is read alike.) On
  `main` such a nested citation had four effects:
  - it wrote its fields onto the reference (`volume='7'`, the nested work's);
  - its close ended the outer citation, so the outer's later fields were lost
    (`year=''`);
  - a nested `display-unstructured` part filled the reference's identifiers,
    so a later alternative's own declared DOI was refused
    (`doi='10.9/nested'`);
  - its typeset text joined `citation` twice (`'7S. See 7 2001.'`).

  Its frame is now marked `cites_another_work` at the open. Every field is
  refused, as a related work's are (#270). A nested citation's close no longer
  ends the citation it sits in. The nested text is printed once, inside the outer
  citation's own string (`'S. See 7 2001.'`) where the outer writes one — a
  `<mixed-citation>`, typeset or not, or a typeset `<citation>` — and nowhere
  where it writes none (an `<element-citation>`, `<nlm-citation>` or
  element-only `<citation>`; #146, #396), nor through a `<td>`, whose text is
  the cell's (#243) and is counted where no table receives it (#245). **Measured 0** nested citation elements of any
  spelling over the served `PMC10030002_PMC10040000.xml.gz` (8,118 articles),
  the archive `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` (97,909) and the
  served back-files PMC0–PMC1999999 (55,543), so this pins a direction.
  Diffed against `main` with both checkouts in one process, **0 articles
  move** in any field of `JATSArticle` or in `html_content`, over all three
  (0 uncomparable; #413's `cited_page_parts_dropped` reproduces 21 / 169 /
  303, so the harness reads the branch).
  Mutation: 9 mutants killed, and one equivalent recorded in
  `docs/DECISIONS.md` (counting the nested element as one of the `<ref>`'s
  parts). Two of the nine survived the first seven's tests and were found by
  PR #422's review: the nested citation's own text marking the outer frame
  typeset, and the open narrowed to the routes then named. The tests run over
  six routes, `<article-title>`'s `<fn>` and the `<td>` among them.
- **A cited page range is read by the deposit** (JATS, #413, the maintainer's
  choice). Both `<fpage>` and `<lpage>` were last writer in a reference, so a
  citation depositing more than one kept the last, silently, and where a
  second `<fpage>` carried no `<lpage>` stored a range no deposit states
  (`833-843.e5` as `e5`-`843`). Now the first complete range wins: once an
  `<lpage>` closes the range an `<fpage>` opened, a later page element is
  refused and counted
  (`cited_page_parts_dropped`, one `WARNING` per article; a repeat of a stored
  half is not counted, since it loses nothing). An `<fpage>` joined to the one
  before it by nothing but a printed range dash is that range's last page
  (`<fpage>257</fpage>-<fpage>287</fpage>`), and before a range is complete a
  later `<fpage>` still replaces the first (`47, 1288-1298`), and an
  `<lpage>` deposited ahead of any `<fpage>` gives way. A page value
  that is empty or punctuation alone states no page — so `<lpage>+</lpage>`
  ("and following") no longer prints `43-+`, and `citation` still carries it.
  - **The population**: citations carrying two or more `<fpage>` are 48 in 44
    of 8,118 served articles and 504 in 400 of 97,909 archive ones. The
    second range is right where a publisher tagged junk first (a year range,
    an ISSN, an issue as pages), which is the minority; `docs/DECISIONS.md`
    has the shapes.
  - **Blast radius**, diffed against `main` with both checkouts in one
    process, 0 articles uncomparable: served `PMC10030002_PMC10040000.xml.gz` 22
    references in 18 of 8,118 articles; archive `PMC012xxxxxx` 153 in 121 of
    97,909; served back-files (55,543 articles) 224 in 194, one of them
    #415's. Only `first_page`, `last_page` and that one `authors` move in
    `JATSArticle`, and `formatted_citation` and `html_content` with them
    (every moving article's HTML but one archive article's). By shape: 33
    dash-joined last pages, 97 open-ended hybrids and 172 closed second
    ranges giving way to the first, 21 second `<lpage>`s giving way to the
    first, and 75 punctuation pages blanked. The counter reads 21 parts in 13
    served articles, 169 in 84 archive and 303 in 150 back-file.
- **A divided `<string-name>` in an element-only citation is a name** (JATS,
  #415). Outside a `<person-group>`, an `<element-citation>` or
  `<nlm-citation>` stored the punctuation between `<surname>` and
  `<given-names>` as the author (`[',']`) or nothing, since an element-only
  citation merges no child's text into the `<string-name>`'s buffer. Its
  parts are now read as a `<name>`'s, and given names alone are a mononym. 0
  served and 0 archive; in the served back-files it gives PMC1364124's `b1`
  its author, `H.L. Lipton`. A `<mixed-citation>` keeps the verbatim reading.
- **A `<citation-alternatives>` group is read as one work** (JATS, #407). A
  `<ref>` whose group held an untagged `<mixed-citation>` and then a tagged
  `<element-citation>` kept its typeset string and lost every structured
  field: authors, title, source, year, locators, PMID and DOI. #149's
  first-wins takes the fields from a `<ref>`'s first citation element,
  because several bare elements can be several works, but a group holds
  renditions of one. Now a later alternative in the group holding the first
  element fills each field the first left empty, and never replaces one it
  tagged — except that a declared DOI or PMID replaces one the first took by
  its shape or from a `medline` number, #397's precedence across the two (the
  maintainer's choice). Three fields are one value each and are taken whole:
  `authors`, with `authors_truncated` and the editor-group flag that describe
  it; the page range, one half filling the other only where the two
  renditions agree on the half both carry; and each identifier. A bare
  citation element beside the group (before or after it), or a second
  group, keeps first-wins (0 of either in both artifacts). Inside the group a
  `display-unstructured` part is an alternative like any other and fills
  every field, not its identifiers alone (0 such parts in either artifact).
  `citation` is unchanged.
  - **The population** is the issue's shape, an untagged first alternative:
    184 served references in 6 of 8,118 articles, and 3,769 archive
    references in 84 of 97,909. Filling empties reaches further, since a
    first alternative that tagged some fields gains the rest.
  - **Blast radius**, diffed against `main` with both checkouts in one
    process, 0 articles uncomparable and only `references` moving: served
    `PMC10030002_PMC10040000.xml.gz` 239 references in 11 of 8,118
    articles; archive `PMC012xxxxxx` 5,030 in 112 of 97,909; served
    back-files (55,543 articles) 0. Every move fills an empty field. No
    reference loses or replaces a value, and the per-field counts match a
    markup survey to the unit. A filled reference renders from its fields
    wherever they name the work, as a tagged reference does, with a DOI link
    where it gained a DOI — every one of the 24 served and 44 archive DOIs
    filled. So `html_content` moves in all 11 served articles and 110 of the
    112 archive ones, the other two gaining only a PMID, which is never
    rendered.
  - **The group is one work, measured**: over the 755,753 archive and 684
    served groups, two alternatives tagging the same field disagree only in
    a translation pair (147 archive and 27 served references: title,
    source, and once a year and a volume) and in 17 archive DOIs that the
    later alternative mangles. The first is kept in both, and the refused
    value is not counted: it is another rendition of a value the reference
    holds.
  - **A translation pair fills across languages**: where the English
    rendition leaves a field empty and the other tags it, the reference takes
    the other's value, in its own script — 8 archive references in 7
    articles and 1 served, almost all an English rendition that tagged its
    journal as `<publisher-name>` gaining the journal's Chinese title. These
    are the work's own values, not wrong ones, so the fill stands.
  - **The review** (PR #412) found a range neither rendition states: served
    PMC10033239's `b43` tags `<fpage>257</fpage>-<fpage>287</fpage>` in
    English, read as first page 287 (the cited `<fpage>` was last writer,
    filed as #413), and the fill took the Chinese rendition's last page, so
    it stored `287-287`. That was the one reference the page rule left at
    `main`'s value; #413 (above) now reads the English rendition's own
    range as `257-287`. It also found that `<citation-alternatives>` nests (a
    `<mixed-citation>`'s `<annotation>` holds `<p>`, which admits it), so a
    group is read from a stack and a note's group no longer cuts the later
    alternatives off; and that an alternative's refused `<elocation-id>`
    parts were counted even where the fill discarded its whole locator,
    reporting a loss that changed nothing stored — counted now only where its
    locator is the one kept (0 references carry a locator on both sides, so
    the counter moves in no article).
  - Mutation: 23 mutants on the first cut and 18 on the review fixes, all
    killed. The first sweep's two survivors (the filled identifier's
    declaration) were a test gap: only a third alternative reads it, which
    no fixture had. Three terms that were equivalent by construction were
    removed before the sweep.
  - The Rust port follows in #411.

- **A cited `<etal/>` marks the author list truncated** (JATS, #406). A
  reference naming three authors and `<etal/>` stored three and rendered as
  the whole authorship, because both renderers print `et al.` only beyond
  three names. **New field** `JATSReferenceInfo.authors_truncated`, set by an
  `<etal/>` in an author or undeclared `<person-group>` or directly in the
  citation (an editor group's does not, and nor does the flag stand beside
  names an editor group contributed), and both renderers print `et al.`
  after the names of a truncated list whatever its length (the maintainer's
  choice). `authors` is unchanged.
  - **Blast radius**, diffed against `main` with both checkouts in one
    process, 0 articles uncomparable and no field but the new one and the
    rendering moving: served `PMC10030002_PMC10040000.xml.gz` 45,061
    references in 2,475 of 8,118 articles; served back-files (146 bundles,
    55,543 articles) 39,527 in 3,392; archive `PMC012xxxxxx` 439,057 in
    24,447 of 97,909. Every moved reference is truncated with one to three
    names; 22 / 0 / 920 truncated short ones keep their deposited string
    (a `<mixed-citation>` deferring to it) and do not move. `html_content`
    moves in exactly the articles whose references moved. Truncated
    references in all: 96,464 served (5,243 articles).
  - Mutation: 17 mutants, 14 killed. Three survive as equivalent: the
    person-group stack's pop, its emptiness guard and the `_cited_reference`
    gate each duplicate a protection beside them. Two first-sweep survivors
    (the HTML escape, the empty-author guard) were test gaps, now pinned.

- **A reference component that already ends a sentence takes no second
  mark** (JATS, #385). Both reference renderers joined their components with
  `". "`, so `et al.` printed `et al..`, a deposited `Nat Commun.` printed
  `Nat Commun.. (2020)`, and a title ending `?` printed `safe?. Lancet`.
  - **Wider than the issue.** The issue named `et al.`. Surveyed over the
    337,548 served references that render from their structured fields, a
    component followed by another ends in `.` for 168,800 `et al.` lists,
    98,131 sources, 13,294 titles, 2,598 author lists and 114 locators, in
    `?` for 4,874 and in `!` for 62. `_join_citation_parts`, one function
    for both renderers, follows a component ending in `.`, `?` or `!` with
    a bare space. The HTML renderer reads past a trailing `</em>` or `</a>`,
    so the two renderings decide on the same visible text.
  - **A deposited `,`, `;` or `:` is left as it is** (540 served components,
    almost all debris such as `Neurophysiol.,`). The join edits only what it
    adds.
  - **Blast radius**, diffed against `main` with both checkouts in one
    process, 0 uncomparable on every artifact. In every moved reference and
    every moved article's HTML, the only change is a deleted `.` after a
    `.`, `?`, `!` or closing tag. No field of `JATSArticle` moves:
    `formatted_citation` is a property.

    | artifact | references moved | articles (HTML moves in exactly these) |
    |---|---|---|
    | served `PMC10030002_PMC10040000.xml.gz` | 223,334 of 356,304 | 6,819 of 8,118 |
    | served back-files PMC0–PMC1999999 | 877,855 of 1,485,993 | 38,719 of 55,543 |
    | `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` | 3,462,932 of 5,173,762 | 92,394 of 97,909 |
    | `PMC000xxxxxx` | 52,358 of 98,382 | 2,681 of 3,028 |
    | `PMC001xxxxxx` | 486,920 of 879,300 | 22,570 of 27,515 |

    The served figure reproduces the survey to the unit (223,334 references
    in 6,819 articles). The issue's own 168,913 was of `et al.` alone, on the
    cited-name branch.
  - `test_every_call_site_passes_the_parts_it_built`'s walk accepts the
    shared joiner, and a second walk pins that both renderers return through
    it. `test_formatted_citation_et_al` asserted `"et al." in result`, which
    held for the doubled `et al..` for as long as it was printed; it asserts
    the exact string now. Mutation: 9 mutants, 9 killed. The Rust port
    follows in this PR (see #397's entry).
  - **Filed #406** while measuring: a cited `<etal/>` is read by nothing, so
    a list the deposit truncates at three names or fewer renders as the whole
    authorship.

- **A cited `<pub-id>` is read by its declared type** (JATS, #397; the rule
  **decided by the maintainer on 2026-10-01**, in two steps as the renditions
  were measured). Found re-measuring PR #394.
  - **What happened.** The arm classified a value by its shape and ignored
    `pub-id-type`: `10.` was a DOI, and seven or more digits was a PMID. So a
    declared PMID below 1,000,000, most of MEDLINE before the 1970s, was
    refused. Any other long number was taken for a PMID whatever it
    declared: a Hindawi `publisher-id` (the DOI's suffix), an `isbn`, a
    `pii`, an `arxiv` id. The arm was last writer, so a `medline` MEDLINE UI
    deposited after the real PMID replaced it, and a `pii` number replaced a
    `medline` PMID. No `<pub-id>` in a served reference omits its type.
  - **The rule** (`_classify_cited_pub_id`). `doi` is the DOI where it has
    the `10.` prefix. `pmid`/`pubmed` is the PMID where it is digits, at any
    length, and is last writer as on `main`. Under any other type, or none,
    a number is never guessed, which is `<article-id>`'s fallback rule. There
    are two exceptions:
    - A DOI shape (prefix and slash) is self-identifying, so it is taken
      whatever it declares. It never replaces a DOI the reference declared
      (`_ReferenceBuilder.doi_is_typed`).
    - A `medline` number fills the PMID only where none is set. In the served
      back-files it is usually a MEDLINE UI: 1,087 of 3,635 exceed any PMID
      ever issued, and 2,660 of 3,580 differ from the `pmid` beside them.
      Recent deposits put the real PMID there, often alone: 1,069 references
      in 459 `PMC012xxxxxx` articles and 67 served recent ones. The split is
      by era, not rendition, since `PMC001xxxxxx`'s archive deposits carry
      MUIs too. Refusing it, the first choice, lost 1,011 of the `PMC012`
      references, so it was reversed.
  - **Blast radius**, diffed against the #385 commit with both checkouts in
    one process, 0 uncomparable. Every loss and change is classified by the
    declared type of the value `main` stored.

    | artifact | PMIDs gained | PMIDs corrected | PMIDs removed | DOIs corrected |
    |---|---|---|---|---|
    | served `PMC10030002_PMC10040000.xml.gz` | 538 (418 articles) | 3 (a `pii` had replaced the `medline` PMID) | 40, all `publisher-id` | 17 (a `pii` spelling) |
    | served back-files PMC0–PMC1999999 | 11,225 (7,112) | 203: 202 a MUI that had replaced the declared PMID (13 of them a short one), 1 a `pii` number | 0 | 0 |
    | `PMC012xxxxxx` archive | 6,780 (5,243) | 54, each a stored `pii` number | 873: 769 `publisher-id`, 92 `isbn`, 12 `arxiv` | 225 |
    | `PMC000xxxxxx` | 836 (542) | 0 | 0 | 0 |
    | `PMC001xxxxxx` | 6,089 (3,927) | 203: 202 MUIs, 1 `pii` | 0 | 0 |

    No DOI is removed on any artifact. `pmid` is never rendered, so HTML
    moves only with a DOI: in 11 served and 179 archive articles. The
    back-files' 11,225 gains and 13 corrections close on the survey's 11,238
    short declared PMIDs to the unit, as `PMC001`'s 6,089 and 13 close on its
    6,102. The issue's 11,242 counts 4 more inside `<sub-article>` and
    `<response>`, which the parser suppresses. The
    served 538 is 2 short of its 540 because two sit in the second
    alternative of a `<citation-alternatives>`, which #149's first-wins
    discarded whole (#407, 184 served references; fixed in this release,
    which fills a PMID in 156 served references).
  - **Residual.** The 54 served back-file references whose only identifier
    is a `medline` number keep what `main` stored, and some of those are MUIs.
    Nothing in the value tells a MUI from a PMID.
  - **The display part follows the same precedence** (the correctness
    review). A `display-unstructured` part fills an identifier the first left
    empty. A declared value there now also replaces one taken untyped (a
    `medline` number, a shaped DOI), in either part and either order
    (`_ReferenceBuilder.pmid_is_typed`). A declared value is never replaced.
    0 of the 20,113 served display parts carry a `medline` number, so this is
    a direction. **A PMID is ASCII digits**: `str.isdigit` also accepts `²`
    and Arabic-Indic digits, and the any-length rule would have widened that.
    0 of 2,162,946 served `<pub-id>` values carry one. Neither change moves
    the blast radius above.
  - Mutation: 24 mutants, 24 killed. The two first-sweep survivors were
    unmade decisions, now pinned: which of two declared DOIs wins, and a
    display part not replacing a DOI the first part states.
  - **The Rust port follows in this PR.** It had pinned both defects as
    reproductions, and Python CI's oracle step re-derives those corpora from
    Python, so the fix made them stale. `rust/` gains
    `models::join_citation_parts` and `classify_cited_pub_id`. The corpus is
    regenerated, with the cases renamed and three added, and the
    reproduction tests are now regression tests (`rust/bmlib/CHANGELOG.md`).

- **An NLM 2.x `<citation>` is a reference** (JATS, #390; the string rule
  **decided by the maintainer on 2026-09-29**). Found in the review of PR #389
  (PR #392), which re-checked the `measure_jats_prose_names.py` instrument.
  - **What happened.** NLM Journal Publishing 2.x, the DTD most of PMC's
    back-files use, spells a reference `<citation>`. `_CITATION_ELEMENTS`
    listed JATS's two spellings only, so no field arm fired inside one. The
    `<ref>` kept its `id` and `label` and nothing else, and rendered as an
    empty `<li>`. Nothing counted or reported it.
  - **The fields.** `<citation>` now joins `_CITATION_ELEMENTS`, so the same
    arms read it, with #149's first-wins and #270's related-work refusal. NLM
    3.0's `<nlm-citation>`, still in the JATS 1.3 Archiving Tag Library, joins
    as element-only. It measures 0 in every artifact, so it pins a direction.
    A test holds it to routing exactly as `<element-citation>` does.
  - **The string is written per deposit.** The DTD makes `<citation>` mixed
    content, but PMC deposits it element-only. Over the served rendition of
    PMC0–PMC1999999 (147 Europe PMC bundles, 55,543 articles), 1,124,468 of
    1,155,505 carry no character data of their own. In
    `oa_comm_xml.PMC000xxxxxx.baseline.2025-06-26.tar.gz` all 81,681 do, and in
    `PMC001xxxxxx` 624,782 of 624,980. The issue's proposal, reading it as a
    `<mixed-citation>`, would have stored those parts run together
    (`BrownHWJH AllenCongenital…`) as `citation` for about 1.12M references:
    #314's glue in 75 times as many references as the 14,952 served
    element-only `<mixed-citation>` that carry it today. So an element-only `<citation>`
    writes no string, as an `<element-citation>` does. One carrying typeset
    text of its own writes it, as a `<mixed-citation>` does
    (`_ReferenceBuilder.citation_is_typeset`, set in `characters()`). Text in
    an `<x>`, JATS's element for generated punctuation, is the citation's own:
    1,185 of the 1,124,468 put every separator in one (PR #394's review).
    Whitespace alone is indentation, not text. 20,113 served references
    deposit a structured `<citation>` and then a
    `citation-type="display-unstructured"` one. The first supplies the fields
    and the second the string, and the second also fills an identifier the
    first left empty — the PMID, in 16,155 of the 20,113 (PR #394's review;
    the two parts disagree on an identifier in 0). A `<citation>`'s
    descendants merge into its buffer either way, because typeset-ness is
    known only at the close.
  - **A `<citation>` outside a `<ref>`** (1 served, in a figure caption) is
    merged back into the buffer around it, whole — so it stays in its
    sentence where that is a paragraph that reaches output. On `main` it took no buffer, so its
    own text stayed in the sentence while its tagged parts were cut out.
    Accumulating it without merging would have cut the lot, #391's defect
    made for this spelling. A `<mixed-citation>` in prose is #391 itself and
    is unchanged.
  - **Blast radius**, from a two-checkout comparator by value, with 0
    uncomparable on every artifact. It reproduces the issue's own column
    (3,681 references in 106 of 112 articles of `PMC100320_PMC107849.xml.gz`)
    exactly.
    - **Served PMC0–PMC1999999:** 1,134,251 references in **30,800 of
      55,543** articles (55.5%). **Every move is a gain**: 0 fields lost or
      changed, and every moved reference rendered empty on `main`. It gains
      `authors` in 1,108,914, `article_title` 1,084,230, `year` 1,100,547,
      `pmid` 901,871, `doi` 483,468 and `citation` 32,213. Against the PR's
      first head, the review's fixes move 17,163 references in 724 articles:
      1,185 gain a `citation` (the `<x>` deposits) and 15,978 a `pmid` (the
      display parts; the other 177 of the 16,155 are PMIDs of six digits or
      fewer, which the `<pub-id>` arm refuses by shape — #397). One figure
      caption moves (the prose `<citation>`). `html_content` moves in exactly
      the 30,800. No other field and no counter moves.
    - **Archive:** `PMC000xxxxxx` 81,629 references in 2,296 of 3,028
      articles, the issue's 2,296. `PMC001xxxxxx` 624,186 in 16,600 of
      27,515, of which 190 gain a `citation`.
    - **Controls:** the served recent bundle `PMC10030002_PMC10040000`
      (8,118) and `PMC012xxxxxx` (97,909) move **0**.
    - **The review's fixes move nothing in the archive packages or the
      controls**. Neither archive package carries any of the four shapes they
      act on: 0 display pairs, 0 `<x>`-only deposits, 0 citations with two
      `<elocation-id>` and 0 nested citation elements. Neither control carries
      a `<citation>` or the `display-unstructured` value. So their figures
      above stand.
  - **What is left.**
    - **#393:** an element-only citation whose text sits only in children no
      field reads still renders blank. The commonest case is a web
      reference's `<ext-link/>`, whose URL is in `xlink:href`, plus an
      access-date `<comment>`. That is 331 served `<citation>`, and 70 served
      `<element-citation>` already on `main`.
    - **#396**, the larger population round it: an element-only citation that
      does render loses the text of every child no field reads — publisher,
      place, edition, `<comment>` — with no counter. 73,959 served back-file
      references in 17,467 articles, and 10,862 `<element-citation>` in 1,900
      of the 8,118 recent served articles on `main` already.
    - **#397:** a cited PMID of six digits or fewer is refused, because the
      `<pub-id>` arm reads the shape and not `pub-id-type` — 11,242 of the
      1,190,287 served back-file reference PMIDs.
  - **Instrument.** `scripts/measure_jats_prose_names.py` follows: all four
    spellings are read citations. A non-author name in a `<citation>` is
    glued if the deposit is typeset (text of its own, or in an `<x>`) and
    dropped if it is element-only. One outside a `<ref>` is glued where it
    stands in a paragraph that reaches output, and dropped where it stands
    in a `<sec>` itself, in a `<ref-list>`'s own `<p>` (#224's refusal) or in
    `<article-meta>`. The routing-agreement test carries thirteen fixtures for
    NLM citations, five of them in the new contexts.
  - **An element-only `<citation>`'s locator parts join across indentation**,
    as an `<element-citation>`'s do; a typeset one reads whitespace between
    them as text, as a `<mixed-citation>` does (the correctness review's
    finding; `_elocation_part_continues` is passed the spelling the deposit
    reads as). Typeset-ness is known only as text arrives, so a `<citation>`
    carrying none yet is read as element-only **provisionally**: a join the
    typeset reading would refuse is recorded, and undone and counted in
    `elocation_parts_dropped` at the close if typeset text arrives after the
    parts. The first cut read it "so far" and stored `e1e2` in silence (PR
    #394's review). 0 served `<citation>` carry two `<elocation-id>`, so
    this pins a direction.
  - **Mutation:** 16 mutants, 15 killed and 1 equivalent. The equivalent one
    is the `in_ref` term in `characters()`'s test: `current_reference` is set
    and cleared at the same `<ref>` open and close. Three survived the first
    sweep. Two were unmade decisions, now pinned: an `<nlm-citation>` routes
    as an `<element-citation>` in prose too, and a `<citation>` in a
    reference's `<note><p>` is filed once, in the reference.
  - **PR #394's review** found four rules the first cut had wrong, each now
    fixed and pinned:
    - the display part's PMID;
    - `<x>` punctuation;
    - the provisional locator join;
    - a nested citation clearing the outer one's typeset flag. A frame per
      open citation element (`_CitationFrame`) now replaces the one flag
      reset at each open. 0 of 1,155,505 served `<citation>` nest.

    A further 11 mutants over those rules and the prose merge are all killed.
    The public `JATSReferenceInfo.citation` docstring now names the
    `<citation>` rule.

- **A cited `<name>` outside a `<person-group>` is an author, and a reference
  naming no work prints its deposit** (JATS; the second is #276, **decided by
  the maintainer on 2026-09-29**). Found by the survey for #382, which
  measured that issue's own shape at 0.
  - **Bare cited names.** JATS 1.3 admits `<name>` directly in both citation
    elements, and the Tag Library's own `<element-citation>` sample for
    `<name>` is that shape. But the `<surname>`, `<given-names>` and `<name>`
    arms were gated on `in_ref_person_group`, so none fired there: the
    reference stored `authors == []` and the rendered bibliography printed no
    authors. The `<string-name>` and `<collab>` arms had long read that
    position. `_cited_name_part_reference()` adds it for a part whose
    **parent** is a `<name>`, so a bare `<string-name>` carrying a `<surname>`
    child keeps its verbatim reading (`Tan J`). Both positions go through
    `_cited_reference()`, so #270's related-work refusal and #149's first-wins
    rule hold. A `<name-alternatives>` in a citation gives one author per
    spelling, as it already did inside a `<person-group>`. No reference in
    either artifact carries one, and which spelling to keep is recorded on
    #143.
  - **A cited mononym** (`<name>` carrying `<given-names>` alone, legal JATS)
    is its own author. It used to be dropped, with its given names left
    pending for the next surname: `'Madonna Smith'` for two people. It is
    flushed **at `</name>` only**. A first cut flushed at every close, and the
    comparator found that it split 21 references in 17 archive articles:
    Wiley deposits some editors across two `<person-group>`s, given names in
    one and surname in the next, and the pending given names are what
    reassemble them.
  - **#276**: #268's count let a *pair* through that names no work, such as
    `R Core Team. (2019)` for a whole software manual. Where there is a
    deposit and neither renderer would print an `article_title`, a `source`
    or a `doi`, both now print the deposit, whatever the component count. A
    pair that names the work still renders structured. `source` is admitted
    as naming a work, on #276's own reading. The new arm is a field test
    rather than a count, which is sound only while each of
    `_WORK_NAMING_FIELDS` prints on its own in both renderers; a test walks
    that. It was taken here because the names fix alone moved 62 served /
    2,675 archive references from their deposit to a structured rendering, 41
    / 2,101 of them into a pair naming no work (measured on the first cut,
    before the mononym flush was narrowed).
  - **#264**: the zero-author WARNING counted every name spelling anywhere in
    `<front>`, including another work's byline and a journal's editors. 168
    of the archive artifact's 169 WARNINGs were false. It now counts names in
    the article's own contributor list (`_names_articles_contributor`, #266's
    owner test), for every role. Each name counts once, at `<name>` rather
    than `<surname>`, so a mononym counts and a `<string-name>`'s `<surname>`
    child is not counted a second time. A `<name-alternatives>` or
    `<collab-alternatives>` is one name. Both log lines say "contributor
    list" where they said `<front>`.

  **Blast radius, diffed against `main` over four named artifacts** (both
  checkouts in one process, compared by value, 0 articles uncomparable).
  `references` is the only field of `JATSArticle` that moves, and within it
  only `authors` moves, **every move an addition** (0 names lost or
  changed). The rendered reference list moves with it, since the HTML
  `FullTextService` caches carries it:

  | | served (8,118) | archive (97,909) | `PMC000xxxxxx` (3,028) | `PMC001xxxxxx` (27,515) |
  |---|---|---|---|---|
  | references gaining authors | 31,143 in 640 | 522,232 in 10,038 | 479 in 6 | 9,746 in 255 |
  | … from none | 31,061 | 521,090 | 477 | 9,667 |
  | now printing the deposit (#276) | 873 in 312 | 16,276 in 5,186 | 3 in 2 | 17 in 8 |
  | deposit → structured, naming the work | 21 in 15 | 573 in 359 | 0 | 23 in 18 |
  | articles whose HTML moves | 931 | 13,706 | 8 | 258 |
  | zero-author WARNINGs, `main` → branch | 2 → 2 | 169 → 1 | 0 → 0 | 5 → 4 |

  **The #276 row reproduces the issue's own table exactly**: 1,701 − 828 =
  873 served and 32,024 − 15,748 = 16,276 archive. That is also what
  validates the comparator. `authors` moves without the HTML in 17
  articles, 14 archive and 3 `PMC001xxxxxx`, and each was checked. 16 of
  those references have four or more authors and gained a name past their
  second, which the renderers do not print there (they print two, then
  `et al.`). The other 2 print their deposit both before and after. The
  survey also found `et al..`, with a doubled period, in the rendered
  citation of 150,831 of 356,304 served references on `main`. That is filed
  as #385 rather than fixed here. Mutation: 31 mutants, 30 killed, and 1
  equivalent by construction; the two first-sweep survivors (the two stops
  of the dedupe walk) were closed with fixtures.

- **Another work's parts are no longer read as this work's, and stay in the
  text that prints them** (JATS: #270, #267, #271, #258, #266, and #249's
  latent half). Five pre-existing owner-test defects in `jats_parser`, each a
  **wrong value where a blank is the alternative**, answered by four small
  predicates rather than per-arm fixes:
  - **#270** — every reference field arm (`<article-title>`, `<source>`,
    `<year>`, `<volume>`, `<issue>`, `<fpage>`, `<lpage>`, `<pub-id>`, and the
    cited-name arms) was gated on the *ambient* `in_ref_citation`, so a
    `<related-object>`/`<related-article>` nested in the citation wrote its
    erratum's `99:7` over the cited work's `1:2`. `_cited_reference()` walks up
    to the nearest citation element and refuses where a related work
    (`_RELATED_WORK_ELEMENTS`) stands between — an ancestor test, not
    `<elocation-id>`'s parent test, which would refuse a `<year>` in a
    `<date>`. The related work's value is now blank; a `<mixed-citation>`
    still prints it in `citation`.
  - **#267 / #271** — `<article-title>` and its siblings accumulate and are
    not inline, so outside a citation a related work's parts were cut out of
    what printed them: a retraction notice read `titled “,”`, and a reply
    typing the work it answers inside its own title was stored as
    `'Reply to , a comment'`. A related work's descendants now merge back into
    the buffer it sits in (`_inside_related_work()`, the `<mixed-citation>`
    rule), exactly where its untagged characters already landed. The owner
    paths still refuse them as the article's fields (#254).
  - **#258** — a `<name>`/`<string-name>`/`<collab>` in a contributor's
    `<bio>` or `<author-comment>` replaced the author's own name (`Smith, Jane`
    stored as `Jones, Bob`), and the undivided-name merge refusal cut the
    latter two out of the bio paragraph. `_contrib_owns_name()` refuses a name
    with contributor prose between it and its `<contrib>`, at all four name
    arms and at the refusal; #120's roster is unchanged.
  - **#266** — a role-less `<contrib>` was an author wherever its group sat
    (the journal's editors in `<journal-meta>`, a `<supplement>`'s, a
    `<sec-meta>`'s), and any nested `<abstract>` joined `abstract_sections`.
    A `<contrib>` is collected only under an outermost `<contrib-group>` at
    `front > article-meta`, and the abstract arms read only an `<abstract>`
    directly there. A refused abstract's prose routes as its object's other
    prose does (front-matter or section prose), so it is moved, not lost.
  - **#249, second half** — the same abstract test ends the latent erasure:
    a `<fig>` carrying an `<abstract>` inside the article's own abstract used
    to open and clear the abstract state, leaving `abstract_sections` empty.
    `test_an_abstracts_own_heading_never_titles_front_matter` pinned that
    loss as a side note and now pins the intact abstract. #249's populated
    half — a body exhibit's second-language caption reaching nothing — is
    unchanged and still that issue's decision.

  **Blast radius, diffed after merge against the commit before it** (both
  checkouts in one process, compared by value, 0 articles uncomparable):
  **2 of 136,570 articles move**, over the served bundle
  `PMC10030002_PMC10040000.xml.gz` (0 of 8,118), `PMC012xxxxxx` (2 of
  97,909), `PMC000xxxxxx` (0 of 3,028) and `PMC001xxxxxx` (0 of 27,515).
  The two are #271's own retraction and correction notices, `PMC12105076`
  and `PMC12180358`: one `body_sections` paragraph each, repaired in place
  (`titled “,”` now carries the title), and `html_content` with it; no other
  field moves anywhere. The *body* half of #266's abstract rule, which
  #266's `<front>`-only walk did not cover, measures 0: every other body
  `<abstract>` is a `<fig>`'s or `<table-wrap>`'s (40 in 7 served articles,
  247 in 43 archive), #249's population, which reaches nothing before and
  after. The session that made the change could not reach the corpora.
  Mutation: 27 mutants over the new gates, all killed (four survivors of the
  first sweep closed with fixtures — two of them invalid markup separating
  the halves of `_CONTRIBUTOR_PROSE`, which valid markup never does).

- **An analysis in which PubMed is never asked says so** (#227, first half).
  A DOI-only analysis whose Europe PMC record carries no PMID skipped the
  PubMed step with no line — the fourth quiet branch of the step #218 gave
  three lines to, with the same consequence (no `<CoiStatement>`, the
  missing-COI downgrade free to fire). It logs at DEBUG now, naming the
  document and whether the record carried no PMID or the search produced no
  answer. DEBUG because the line is exact — nothing was sent, so it claims no
  remote failed — which is the level the full-text step's `NOT_ATTEMPTED`
  guard has for the same reason (#188). The stored trace, #227's second
  half, is the `pubmed_status` entry under *Added*.


- **A wrong-typed value in an API response is reported, once per analysis**
  (#209, #226). The four JSON coercers returned an empty value in silence, so
  a 200 carrying a well-formed object whose *value* was wrong moved stored
  results with no line at any level — a `{"hasResults": "no"}` stored
  `trial_results_status = request_failed` indistinguishable from an outage.
  Each coercer now tallies a *present* value of the wrong type (an absent key
  or JSON `null` is the remote not saying, and is not tallied), and
  `analyze()` logs one WARNING naming the document, every field and the type
  received. Nothing stored moves. Whether the tally should also be persisted
  on `TransparencyResult` is #209's open half.

- **The unclosed-region refusal names the region left open** (#186).
  `_strip_nested_articles` held the open regions as a stack of names — #160's
  fix — and returned a bare `None`, so the WARNING said only that *a* nested
  article was left open and an operator could not tell a `<sub-article>` from
  a `<response>` without re-fetching. It raises `_UnclosedRegionError`
  carrying the names now (`_UnterminatedMarkupError`'s shape), and the line
  reads *"(`<response>` inside `<sub-article>` left open)"*. The stored status
  is unchanged, `UNCLOSED_REGION`.


- **The Rust port's `fulltext` group: a caller's PMC ID, a cached PDF's
  abstract, and the cache key** (issues #304, #305, #309). Each returned less
  than the call had a right to, and two did so permanently.

  - **An unusable caller `pmc_id` switched off the tier that resolves one**
    (#304). Tier 1b ran only when `pmc_id` was *empty*, so `pmc_id="PMCabc"`
    or a well-formed ID Europe PMC would not serve suppressed the DOI/PMID
    search that finds the right one, and the PDF-URL recovery that re-ran
    that search discarded the PMC ID it returned — so supplying the ID
    returned strictly less than omitting it (a bare DOI link where the full
    text was available). A malformed ID is now treated as absent, recorded
    once on the exhaustion report (it was twice), and discovery runs in full,
    the ID Converter included; a well-formed one is asked of Europe PMC and
    NCBI and, only if neither has a body, **superseded** by the Europe PMC
    search hit's ID — the maintainer's decision, on the ground that the
    recovery already trusted that hit as the article, taking its free PDF
    whenever it offered one. So the converter, which that recovery never
    asked, cannot supersede a caller's ID. Logged at INFO naming both IDs,
    and where the caller's ID was served only as an abstract, the
    superseding ID's abstract replaces it. Tiers 1a/1c are one method now,
    applied to the caller's ID and to a discovered one, and the recovery
    block is gone, discovery supplying the PDF URL itself. **The PR's review
    found the first cut escaping its contract**: the comparison that decides
    a supersession ran outside every tier's `except`, so a search hit of
    `{"pmcid": 12345}` raised `AttributeError` out of `fetch_fulltext`, and a
    malformed string was dropped with no line where `main` recorded it. The
    search's ID is validated where it is read now, as the converter's
    always was: logged at WARNING, recorded as a fault, and the converter
    asked instead (`main` skipped it).
  - **A cached-PDF hit dropped the abstract its retrieval returned** (#305),
    whenever the PDF yields no text — `convert_pdfs=False`, no `bmlib[pdf]`,
    a scan — and permanently, because a PDF hit short-circuits the chain.
    The abstract is cached beside the PDF in a new `abstracts/` directory
    (`FullTextCache.save_abstract` / `get_abstract`, covered by `delete`,
    `quarantine` and `clear`), and read only on a PDF hit that yields no
    text, so it is never served as full text and never a hit on its own —
    the maintainer's choice over re-running the chain on such a hit, which
    would have made every PDF hit a network re-fetch for a
    `convert_pdfs=False` caller. The directory is created on first save, so
    a read-only cache an earlier version built still constructs, and a failed
    save has its own one-shot WARNING saying the PDF is still cached — sharing
    the cache-write warning, it claimed *"nothing is being cached"* and spent
    the key a later directory-wide fault needs. `clear()` skips an absent
    subdirectory, where a missing `pdfs/` or `html/` used to raise.
  - **The service's cache key was hashed twice for a raw identifier of 150+
    characters** (#309): `sanitize_identifier` returns up to 171 characters
    and the pass-through stopped at 160, so the file written was not the
    documented `sanitize_identifier(identifier)`, and a lookup by that key
    or by a raw identifier that is not filename-safe missed it. The bound is
    171 now (the longest filename is still 214). And **`get_pdf` returned a directory standing
    where the PDF should be as a hit**, on every run; it opens the entry and
    raises as `get_html` does, so the read guard quarantines it and the next
    run heals.

  **What moves**: for a call with a malformed or stale `pmc_id` plus a DOI or
  PMID that resolves to a served ID, `source`/`content_kind` move from a PDF,
  abstract or link to Europe PMC or NCBI full text, and that HTML is cached.
  A PDF cached from now on keeps its abstract on a text-less hit (entries
  cached earlier have no sidecar: `delete()` and re-fetch to recover it). An
  entry for an identifier of 150+ characters is re-fetched once, its old file
  orphaned until `clear()` — and so is a direct `FullTextCache` caller's
  entry for an already-safe identifier of 161-171 characters, which used to
  be hashed and now passes through. The exhaustion report counts a malformed
  caller ID once, not twice, and a malformed search ID once (it was twice)
  with the converter then asked. Unmeasured: no draw says how often a
  caller's PMC ID is stale or malformed.

  **Mutation**: 30 mutants over every new guard, all killed. Two survived a
  first sweep and have their own fixture now — first-wins for the held-back
  abstract when both sources serve only an abstract for one ID, and the
  abstract-write warning's own one-shot key.

- **Four small wrong stored values from the Rust port's audit** (issues #306,
  #307, #313, #296). Each stored or rendered a claim the run did not make, and
  none moved a score, which is why no test caught them.

  - **Every `UNKNOWN` transparency result stored `coi_disclosed=True`**
    (#306) — *"a COI statement was found"* — because none of the three early
    returns passed the field and the dataclass default is `True`. It is
    `None`, the tri-state's *could not be determined*, on all three paths now:
    a literal on the disabled and no-identifier returns, read off the carrier
    on the unreachable one as its two statuses are. A test walks `analyzer.py`'s
    source and fails on any `TransparencyResult(...)` that leaves
    `coi_disclosed`, `full_text_status` or `trial_results_status` to a
    default, since a fourth construction site would otherwise reinstate this
    with every behavioural test green. The dataclass default itself is
    unchanged (a public constructor's default). `docs/manual/transparency.md`
    documented the defect as behaviour (*"`coi_disclosed` reads `True`"*) and
    is corrected. **What moves**: every stored `UNKNOWN` row's `coi_disclosed`,
    `True` → `None`. Nothing else.
  - **A CrossRef 200 whose `message` could not be read stored *"No funder
    information in CrossRef"*** (#307). `_json_object` maps an absent, `null`,
    array or string `message` to `{}`, whose `funder` is absent, so the arm
    reserved for CrossRef *answering* that it holds nothing fired. It stores
    `_INDICATOR_FUNDERS_NOT_READABLE` now, the rule PR #208's review drew for
    an unreadable `funder`, one container up. The net's `message-is-list` row
    already sent that body and asserted only that it did not escape. **What
    moves**: that indicator string, for a malformed CrossRef body only.
  - **A boolean count was accepted as a number** (#313). OpenAlex's
    `isinstance(meta["count"], int)` passed `True`, which reached a caller's
    error line as *"delivered 0 of True records"*, and `False` completed a
    day against a promise of zero. It fails the page now, on the premise the
    comment beside the check already stated (*a count is never sent as
    one*), as `transparency`'s `_json_count` does. **Siblings were fixed with
    it**, found by grepping for the same `isinstance` and by reading the
    other fetchers' count readers: bioRxiv's `int(first["total"])` turned
    `True` into a promise of one record (the Rust port already refuses it);
    `sync(recheck_days=True)` passed the entry check as one day (it is refused
    with its own message, the float explanation beside it not describing a
    boolean); and Ollama's three context-length readers — `/api/tags`'
    `context_length`, `model_info`, and the dict-shaped `parameters.num_ctx`
    fallback the PR's review found — took a boolean as a window of 1.
    `SourceDescriptor.settle_days` already refused a boolean.
  - **The inline citation and the label counted blank author entries** (#296)
    while every reference renderer dropped them, so `["John Smith", "Anna
    Johnson", "   "]` read `(Smith et al., 2023)` beside a two-author
    reference, and `["   ", "Anna Johnson"]` read `(Unknown & Johnson,
    2023)` with the label `Unknown2023`, which `create_citation_marker()`
    writes into stored text. **All three shapes were upstream-faithful**
    (upstream's inline path counted the raw list, and gave `(Smith & Unknown,
    2023)` for a blank second author; it crashed only in `format_reference`),
    and the change was **decided by the maintainer** in favour of one author
    list per document; it is the sixth fixed upstream defect in
    `docs/DECISIONS.md`. `_named_authors` moved to `citations/models.py` so
    the label, the inline renderers and the reference renderers share one
    copy. `DocumentMetadata.from_dict()` also drops a `None` or blank entry
    from a *list*, as it always did from a string: a NULL entry otherwise
    raised `AttributeError` out of every style. A NULL *column*
    (`"authors": None`) reads as no authors: reading the list through the
    shared rule made `generate_label()` raise on it where `main` returned
    `Unknown2023` — a regression the PR's review caught — and the reference
    renderers and the three author–date inline ones used to raise `TypeError`
    on it (Vancouver's inline `[N]` never reads the list).

  **Mutation**: 23 mutants over every guard, all killed (three of them over
  the review's fixes). One survived the first sweep — the second-author lookup (`authors[1]` against the raw list's
  `metadata.authors[1]`), which only a blank in the *middle* of the list
  separates — and has its own fixture now.

- **The rule-based extractors read a grouped count whole, credit a power or
  CI bonus only on evidence of one, and keep their priority order** (issues
  #294, #297, #298, the Rust port audit's extractor group). All three were
  decided by the maintainer on a measured draw: 5,976 Europe PMC abstracts
  labelled by PubMed publication type, plus the 7,410 articles of the served
  bundle `PMC10030002_PMC10040000.xml.gz` with usable text. The extractors are
  standalone, so **nothing bmlib stores moves**. What a caller of
  `bmlib.quality.extractors` gets does. `docs/DECISIONS.md` has the argument.

  - **#294:** `find_sample_size` read `12,345 patients` as 345 and
    `n = 12,345` as 12, and a million-patient study as absent. A count grouped
    by a comma or any of six space characters is now read whole. A digit run
    inside a larger number (`2.9 patients` read 9) is never a count, a grouped
    count above `max_n` is out of bounds rather than its last group, and a
    comma not followed by three digits ends a count. `n =` is a whole word,
    since `mean = 118.45` and `median = 87.5%` ended in `n =`. A count after
    prose punctuation is read (`Of these,120 patients`). The size moves
    in 225 of 5,976 abstracts and 724 of 7,410 full texts (the audit's
    full-text count; the same rule re-derives 715, #368); every kind of move
    sampled was a correction. A number too long for `int()` returns `None`
    where a long digit run raised.
  - **#297, power:** a text denying a power calculation earned the +2.0
    bonus, and so did one merely *discussing* power. Of 22 power-positive
    abstracts only 9 reported the paper's own calculation. Bare `statistical
    power` and `power to detect` no longer count. A power stated as a quantity
    from 50% up to, not including, 100% does (`QUANTIFIED_POWER_PATTERN`),
    unless a test's ("predictive power") or a laser's (`0.6 mW`), and so do
    `power analyses`, `G*Power` and "the sample size was calculated"
    (`POWER_CALCULATION_PATTERNS`). A keyword takes a plural, so "power
    calculations were not performed" is denied. Abstracts: 16 genuine and 4
    false credits, against 9 and 13. Full text: 207 articles lose the bonus
    and 135 gain it. The evidence is now the credited mention, in the
    document's own case; a bonus earned by `statistical power`, `power to
    detect` or `calculated sample size` used to record `""`, and every other
    one a lowercased snippet.
  - **#297, CI:** no CI-positive abstract of 1,308 loses the bonus to a
    denial. What the draw found instead was the bare `CI` token crediting
    cardiac index, cochlear implant and cognitive impairment, and in full text
    curies, chemical ionization and configuration interaction. A `CI` now
    counts after a percentage (a lowercase `ci` too, and full-width `95％CI`),
    before an interval or a percentage, or beside a bound; a number alone is
    not an interval (`CI-994` is a drug). `is_denied` applies to it too. The
    bonus is lost in 16 abstracts and 92 full texts (the audit's full-text
    count; the same rule re-derives 76, #368), and reading every one of those
    found no reported interval among them, only one real denial. The
    `ci_reporting` detail now records its evidence (`find_ci_context`). A CI
    written in bmlib's own PubMed Markdown (`CI~95%~`, `95% *CI*`) or
    tag-stripped (`CI95%`) counts, and one stated with its interval is never
    denied, since "No adverse events 95% CI 0.1-0.4" is a table row's label
    beside a reported interval. That moves 1 abstract (a `CI95%` report,
    gained) and no full text.
  - **The denial rule is narrow on purpose.** A negation must be within three
    words before the mention, with only words or a percentage between and no
    blank line or preposition such as "between" or "as", or a negated verb of
    reporting must follow it; neither side reads across a blank line, "not
    only" is not a negation, and a power the study says it missed ("a power of
    80% was not achieved") is refused. The Rust port's ±40-character window
    refused 16 genuine CI reports in the abstracts ("95% CI 0.46-1.49, P =
    .92), with no difference") and found no denial. In full text this rule fires on 41 power
    and 9 CI mentions, each denying a calculation or a CI, most of them the
    study's own.
  - **The power and CI patterns backtracked catastrophically** on long
    whitespace (2,000 spaces after "power" took 51 s), a long run of
    space-separated triples made `find_sample_size` quadratic, and a long
    digit run made the new percentage-first CI pattern quadratic (5 s at
    20,000 digits). Every whitespace run is possessive now, the count's
    repeats are bounded, and a CI percentage never starts inside a number.
  - **#298 is closed as measured-empty.** A contrastive mention outranking the
    paper's own RCT description occurs in 0 of 914 RCT abstracts. Reordering
    the priority moves 8 results and improves none, and the Rust port's
    contrastive veto moves 23 on its own and improves none. The docstring now
    states the first-match rule, and a test pins it. The real gap is recall,
    #367: 584 of those 914 RCT abstracts classify `unknown`.

  API: `POWER_CALCULATION_KEYWORDS` loses `statistical power` and `power to
  detect` and gains `power analyses`. `SAMPLE_SIZE_PATTERNS` and
  `CI_PATTERNS` change their patterns. New: `POWER_CALCULATION_PATTERNS`,
  `QUANTIFIED_POWER_PATTERN`, `is_denied`, `find_ci_context`. Three Rust port
  defects found by the same draw (the exclusion window dropping the keyword,
  so a non-randomised controlled trial reads as an RCT; the ±40-character
  denial window; and the contrastive veto), plus every defect above, are
  #366. The draw's sampler came later in this release (#368, under
  *Internal*).

- **`extract_study_type` reads an RCT as its abstract describes itself, and
  no longer reads a review of RCTs as one** (issue #367). On the extractor
  sampler's committed random draw, 619 of 1,056 RCT-labelled abstracts read
  `unknown`. The RCT keywords want a contiguous phrase, and an RCT names its
  design with modifiers in between ("a randomized, double-blind,
  placebo-controlled, parallel-group study") or says what was done to its
  participants ("patients were randomized to", "we randomly assigned",
  "randomized 1:1"). The extractors are standalone, so **nothing bmlib stores
  moves**; what a caller of `bmlib.quality.extractors` gets does.

  - **`STUDY_TYPE_PATTERNS`** (new, with a `patterns_config` argument): a
    type's regular expressions, tried after its keywords and refused by the
    same exclusion window. `rct`'s read a design name ending in a singular
    "trial", "study", "design" or "experiment", and six allocation shapes.
    Each allocation pattern refuses a subject that is not a participant ("the
    order of the items was randomized", "the samples were randomized into two
    batches", "the cells were assigned randomly"), except "we randomized",
    and a model's split: a training word and a validation word in either
    order, the second ending the phrase ("into training and validation sets",
    "into test and training groups"), or one split word naming a set, cohort
    or data ("into a training set"). One split word alone is an RCT's arm, as
    in "randomized to training or control", and so is a training arm whose
    participants are tested later ("randomized to cognitive training or
    control, with testing at baseline"). "Randomly selected" is sampling and
    never counts. The pre-existing keyword "randomly assigned" still reads any
    subject.
  - **The `rct` keywords no longer match a plural** (`SINGULAR_ONLY_STUDY_TYPES`).
    "Randomized controlled trials" and "RCTs" name other papers' trials, and
    reading them is how 155 of the 184 reviews that read as `rct` did. Every
    other type keeps its plural: singular-only for all of them costs 47
    reviews their `systematic_review` reading (21 of them become
    `meta_analysis`) and 10 case reports their `case_report`.
  - **`STUDY_TYPE_EXCLUSIONS["rct"]` gains `non-random` and `not random`**,
    and the named non-random designs the design pattern would otherwise read:
    `non random`, `quasi-random`, `quasi random`, `quasirandom`, and
    `pseudo-randomi`, `pseudo randomi`, `pseudorandomi` (the design's stem
    only, since a "pseudorandom number" sequence can allocate a genuine RCT).
    Like every exclusion they veto any `rct` match that starts within the 50
    characters after them or contains them, however far the match runs. They
    move nothing on either corpus.

  On the abstract draw (5,954 records), RCT recall goes from **348 to 762 of
  1,056** (33.0% to 72.2%). The share of `rct` results that are PubMed RCTs
  goes from **57.0% (348 of 611) to 82.4% (762 of 925)**, and reviews read as
  `rct` fall from 184 to 51. 628 abstracts move. 4 RCTs are lost: 3 secondary
  analyses that name their parent trials only in the plural, and 1 design list
  ("double-blind, randomized (1:1), two parallel arms") that carries no
  subject word for the ratio form to read. 144 reviews leave `rct`: 137 go to
  `unknown` and none to a review type (#453), and 7 to other non-review types. **In full text the trade is worse.** Over the 7,410 served
  articles, 378 move. With PubMed's publication types fetched for each PMCID,
  `rct` results go from 422 to 656, while the PubMed RCTs among them go only
  from 46 to 56 of 101. Full-text typing takes the first priority match
  anywhere in the article, so a trial the paper only cites can decide it. The
  maintainer chose to ship and file that as #454. `docs/DECISIONS.md` has the
  argument and the refused alternatives.

  API: new `STUDY_TYPE_PATTERNS`, `SINGULAR_ONLY_STUDY_TYPES`, and
  `extract_study_type(..., patterns_config=None)`, appended last. A pattern
  match's `reasoning` reads `Matched pattern '<text>' indicating rct`. **Two
  behaviours a caller may rely on change.** `keywords_config={"rct": []}` no
  longer turns `rct` off, because the default patterns still run; pass
  `patterns_config={}` as well. And the singular rule follows the type's name
  whatever keywords `keywords_config` supplies, with no argument to restore
  the plural. Both
  committed sampler corpora are re-measured. The Rust port follows in the same
  PR (`rust/bmlib/CHANGELOG.md`), and a test now holds its pattern table
  byte-identical to Python's.

- **Every reader of a model's JSON in `quality/` narrows each value to the
  type its field holds** (issues #295, #310, #312, #317, #318, #319, #320,
  the Rust port audit's quality group). One rule covers all seven: **absent,
  `null` and wrong-typed all read as unstated.** `data.get(k, default)`
  returns its default only for an *absent* key. The Tier 3 and Cochrane
  prompts tell the model to answer `null` for what the text does not report,
  and Tier 2's offers it for two of its four fields. So a model obeying its
  instructions either raised or had its `null` stored in a field annotated
  `str`. A private `quality/_json_fields.py` states the rule once. The Tier 2
  classifier, Tier 3, the Cochrane assessor and the Cochrane section models
  all read through it. One value is still stringified, deliberately: a
  risk-of-bias judgement is only ever looked up in the judgement vocabulary,
  and an unrecognised one already maps to "Unclear risk" with
  `RiskOfBiasJudgement.from_string`'s WARNING.

  **#295 was the one with a real cost, and it had been closed with no Python
  fix.** Only the Rust port's `llm_parsers` fixed it; the issue was reopened
  on 2026-09-26 (UTC). A `null` `design_characteristics`, `bias_risk` or
  `study_design` raised inside Tier 3's `_parse_data`. So did a `null`
  `quality_score` or `confidence`, a fourth and fifth site the issue did not
  list. The parse runs after `chat_json` has returned, so no retry ran, and
  `assess()`'s broad `except` returned `unclassified()`. **`QualityManager`
  lets Tier 3 replace Tier 1**, so a paper its PubMed metadata classified
  conclusively as an RCT came back `UNKNOWN` at score 0. Two more replies took
  the assessment down the same way: a `sample_size` of `Infinity`, which
  `json.loads` accepts, raised `OverflowError`, which the `sample_size`
  reader's `except (ValueError, TypeError)` does not catch; and a non-numeric
  `quality_score` raised `ValueError` out of a `float()` call with no `try`
  at all.

  **#320: a boolean is not a number.** `int(True)` is 1, so a flag became a
  measured sample size in a field the filter reads. `float(True)` is `1.0`, so
  a boolean confidence was the most confident answer there is, in both LLM
  tiers and in `CochraneAssessor`'s `_clamped_confidence`. There,
  `min(1.0, max(0.0, nan))` also recorded a `NaN` as a measured `0.0`. All of
  these now read as unstated: `None`, or the tier's documented default.
  `strengths` and `limitations` keep only their string members, and a
  non-string `evidence_level` is `None`. A design flag (`is_randomized` and
  its siblings) is now a JSON boolean or `None`. A string there used to pass
  `require_randomization`, whose test is `not is_randomized`: `"no"`, and
  `"unclear"` (the word the Tier 3 prompt offers for anything unclear), both
  admitted a paper as randomised.

  **#317, #318, #319: the Cochrane readers.** `_as_dict` caught a `null`
  *section*, never a `null` *field*, so `"setting": null` rendered as
  `Setting: None`. Every section field is now narrowed, and a missing required
  text reads `"Not reported"`. A numeric `evidence_level` is `None` rather than
  comparing unequal to every level string (#318). `assessment_notes` keeps
  its string members (#319): the old check covered the container, not the
  elements, and a `1` or a `null` was rendered as a note. A risk-of-bias
  domain's numeric `support_for_judgement` and the table's numeric `methods`
  are no longer stringified.

  **#310: a partial `cochrane_assessment` reads back.**
  `QualityAssessment.to_dict()` deliberately writes a non-model
  `cochrane_assessment` through verbatim, and `from_dict()` raised `KeyError`
  on it, losing every Tier 1-3 field beside it.
  `CochraneStudyCharacteristics.from_dict` now requires no key. Its identity
  fields are the caller's and are read verbatim, `study_id` included, which
  defaults to `"Not reported"` only when absent or `null`. An unreadable
  `created_at` reads as absent: `fromisoformat` raised `TypeError` for a
  non-string and `ValueError` for a bad string. `CochraneStudyAssessment.from_dict`
  still requires both sections, and now raises a `ValueError` naming what is
  missing, as do `CochraneRiskOfBias` and `RiskOfBiasItem`. **The maintainer
  chose the verbatim round trip**: `QualityAssessment.from_dict` keeps a
  Cochrane dict that is not a complete assessment as the dict it was. It does
  not raise, and it does not fill in nine "Unclear risk" domains, which is
  what the Rust port does and which `docs/DECISIONS.md` refuses as a
  fabricated assessment. The same method's `bias_risk` is now tested for type
  rather than presence, since `"bias_risk": null` raised `AttributeError`.

  **#312**: `format_complete_assessment_markdown` rendered its summary block
  only for a score or an evidence level, so a confidence set on its own never
  appeared. The guard now names all three fields the block renders.

  **What moves.** Two populations, and neither is measured.

  - *New assessments*, made from a reply carrying any shape above. A Tier 3
    paper that was `UNCLASSIFIED` is now classified, and the stored
    confidences, counts, flags, lists and levels listed above change.
  - *Stored rows read back.* `from_dict` narrows too, so a row written under
    `main` moves as it loads:
    - a `"setting": null` reads `"Not reported"`;
    - a boolean or non-finite Cochrane score or confidence reads `None`;
    - a numeric `evidence_level` reads `None`, and non-string notes are
      dropped;
    - a numeric string in a Cochrane count or score is now parsed, where the
      raw value used to be kept;
    - a row whose `cochrane_assessment` is partial now loads instead of
      raising;
    - a row whose risk-of-bias item holds a non-string required field loads
      that assessment as a plain dict instead of the model.

  A stored empty string still reads back as `""`.

  **How often a model sends any of these is not measured**, because bmlib
  holds no corpus of model replies. A refused value that was present is
  logged at DEBUG and not higher for that reason: the reader this replaced
  dropped `"45 participants"` in silence, and a WARNING would be a level set
  without a population. **Two differences from the Rust port are deliberate**
  and filed as #332: its `clamped_confidence` reproduces `true` → `1.0` and
  `NaN` → `0.0`, and its `CochraneStudyAssessment::from_json` defaults an
  absent risk of bias to nine "Unclear risk" domains.

  132 new tests in `tests/test_quality_narrowing.py`. Mutation: 62 mutants,
  covering every branch of the helpers and at least one call site of each
  helper in each module, all killed. Two sweeps each left one survivor, a
  wrong-typed required risk-of-bias field and a wrong-typed `outcome_type`,
  and each now has a test of its own. The first reviews found that the
  string-flag claim above had been written backwards (with a test that used
  `"yes"`, the one string that cannot show the defect) and that `created_at`
  and `bias_risk` still escaped. All three are fixed.

- **Seven `llm/` and `agents/` defects the Rust port's audit filed** (issues
  #299, #300, #301, #302, #303, #308, #315 — found while porting, filed
  rather than fixed there, since that port leaves the Python library alone).

  **#299 and #300 are one change and have to ship together.** A truncated
  array of objects, `'[{"a": 1}, {"b": 2'`, could not be repaired:
  `_fix_truncated_json` appended every `]` and then every `}`, which is the
  reverse of the opening order only while every `[` precedes every `{`. Repair
  failed, `parse_json()` fell through to its fragment stage and returned
  `{"a": 1}`, **dropping every sibling without an error** — at the moment the
  model hit its output ceiling, and the same shape `agents/base.py`'s own
  comment names as the loss the stage order prevents (the comment's example
  closes its last object, which repaired already; only an open one failed). The closers are now a
  stack, innermost first, and a quote is escaped by backslash **parity**
  (looking two characters back read three backslashes and a quote as closing
  the string). **But fixing that alone widened #300**: `chat_json()`'s
  truncation shortcut asked whether a response that hit the ceiling *parsed*,
  and `parse_json()` repairs — so `{"summary": "The study found that
  metformin` was returned as a complete string field and `{"n": 12` as a
  number the stream never finished. Four existing truncation tests (five
  pytest items, one parametrised) were passing only because their content was the interleaved shape #299 could not
  repair; with #299 fixed they returned the repair as the answer. The shortcut
  now accepts JSON that is complete **as written** — a direct parse or a whole
  span, no repair and no fragment (`_try_parse_complete`) — and anything else
  is the truncation it is: raised at temperature 0, retried above it. A
  response that stopped *normally* is still repaired and returned, with
  `parse_json()`'s WARNING. A truncated bare scalar is refused on that path
  too, as `parse_json()` refuses one.

  **#301** — `OLLAMA_HOST=localhost:11434/ollama`, the reverse-proxy form,
  was read as scheme `localhost` and the provider refused to construct: the
  host:port exemption anchored the digits at the end of the string, a
  regression from the `file://`/`data:` guard whose test covered only the bare
  form. The digits are a port wherever the authority ends — end of string,
  path, query or fragment — which is how the SDK's `_parse_host` reads it
  (pinned against it). `file:///…`, `data:…` and a non-numeric port with a
  path are still refused.

  **#302** — `LLMClient.list_models()`, `test_connection()` and
  `get_provider_info()` looked the raw name up in the lowercase registry, so
  `list_models("Ollama")` answered `[]` and `test_connection("Anthropic")`
  `False`, each through a broad `except` that turned a capital letter into
  "no models", and `get_provider_info("Ollama")` raised *"Unknown provider"*. `_get_provider` — the one place every entry point reaches the
  registry — now folds the name, so the configuration kept under `"ollama"`
  (an `ollama_host`) is found too rather than a second, unconfigured provider
  being built.

  **#303** — `list_providers()` always returned all six built-ins: every
  provider imports its SDK lazily inside `_get_client()`, so the module import
  registration wrapped in `except ImportError` never failed, and the manual's
  *"with only `bmlib[ollama]` installed, `list_providers()` returns
  `["ollama"]`"* was false. Registration now probes each SDK with
  `importlib.util.find_spec` (a module already in `sys.modules` counts, since
  `find_spec` raises for a stub whose `__spec__` is `None`; a `None` entry,
  the interpreter's own import block, does not), from one table
  naming each provider's SDK and extra, and `get_provider()` of a built-in
  whose SDK is missing raises `ImportError` naming the extra rather than
  *"Unknown provider"*. Two neighbours in the same function: `register_provider()`
  did not register the built-ins first, so overriding one *before any lookup*
  was silently reverted by the first lookup — the defect
  `publications/fetchers/registry.py` already fixed for `register_source()` —
  and it kept a mixed-case name as given, which `chat()`, lowercasing the
  provider of `"MyProv:model"`, could never route to. Both are fixed; the
  registry is keyed by the stripped, lowercased name everywhere. **And one
  neighbour the probe made worse**: each provider's `_get_client()` answered
  an `ImportError` with *"package not installed. Install with: pip install
  …"*. With an absent SDK now filtered out at registration, that branch is
  reached mostly by an SDK that is present and fails to import — a missing
  dependency of its own, a version skew — so the message became false in the commonest case that still reaches it
  (a provider constructed directly, bypassing the registry, can still meet an
  absent SDK there, and the new wording covers both), prescribing a reinstall that answers "Requirement already
  satisfied". It now reports the exception it caught (chained with `from`),
  and Ollama's `test_connection()` the same, per the "report what was raised"
  rule `FullTextService`'s guard already follows. **A second one, found by
  the review**: `LLMClient.get_provider_info()` wraps nothing, so once the
  probe left an SDK-less built-in out of the registry it raised `ImportError`
  for exactly the provider whose `setup_instructions` a caller most wants to
  show. None of its fields needs the SDK, so it now builds such a provider
  from its class directly (`_builtin_class`) rather than through the
  registry.

  **#308** — `TokenTracker.get_recent_records(0)` returned every record
  (`records[-0:]` is the whole list); it returns none, and a negative count,
  which silently dropped the oldest records, raises `ValueError`.

  **#315** — `_convert_messages_to_anthropic` assigned the system prompt in
  its loop, so of several `role="system"` messages only the last reached
  Anthropic — silently, and on that provider alone, since the OpenAI path
  emits every message. They are joined by a blank line, empty ones adding no
  separator.

  **What moves for a caller**: `list_providers()` shrinks on an installation
  missing an SDK, and a lookup of such a provider raises `ImportError` at
  `get_provider()` rather than at the first request; `chat_json()` raises (at
  temperature 0) or retries on truncated output it used to return repaired;
  `get_recent_records(-n)` raises. Nothing stored moves. Mutation: 25 mutants
  over the changed guards, 24 killed; the survivor — popping any opener on a
  mismatched closer — is equivalent, since a closer that does not match makes
  the prefix unparseable whatever is appended, and the site says so.

- **A container's own heading titles its own section** (issue #231, opened by
  the review of #224 and left standing by #228, #230 and #234; the rule and
  the lazy flush were **decided by the maintainer on 2026-09-17 and 2026-09-18**, with
  both artifacts measured).

  Issues #224 and #230 routed the unsectioned prose `<back>` and `<front>`
  carry into `body_sections` — funding acknowledgements, competing-interest
  statements, data-availability notes, abbreviation lists — and every
  container's run arrived **untitled and merged with its neighbours'**. An
  `<ack>`, an `<fn-group>` and a `<glossary>` concatenated into one section
  with no heading anywhere in it, so a reader of the HTML `FullTextService`
  caches could not tell the funding statement from the competing-interest
  declaration from the abbreviations. The heading was in the document —
  `<ack><title>Acknowledgements</title>` — and the `<title>` owner rule (#125,
  #130) dropped it. That rule is right about the *rename*: an `<ack>` is not a
  `<sec>` and must not retitle one. Keeping the heading is a different
  question, and it had not been asked.

  A container's own `<title>` now titles the prose **its own element** holds.
  **Nothing is invented** — #116 refused to derive a footnote's marker from
  its position and #162 a figure's number from its index, both values the
  document does not carry, where this one is the publisher's own — and prose
  under no heading keeps an untitled section. **Keyed on the deposited
  heading, never on "each child of the container"**: a bare `<p>` *is* a
  child of `<body>`, so a per-child boundary would file one section per
  paragraph, while two `<app>` elements in one untitled `<app-group>` each
  keep the name the publisher gave them.

  **The flush is lazy and keyed on identity.** A heading's frame does nothing
  until prose is routed under it; an implicit section is opened under the
  innermost live frame and accepts prose only while that same frame — compared
  by identity — is still innermost. So an untitled `<fn-group>`'s
  competing-interest note after an `<ack>` opens its own section rather than
  rendering under *Acknowledgements*, two sibling `<notes>` each headed *Notes*
  stay two sections, and a heading that titles nothing ends nothing. The first
  design flushed on *reading* a heading, and PR #280's review measured what
  that cost: it cut the untitled run around every heading that titled nothing
  — a `<kwd-group>`'s *Keywords* above all — in **71** of the 8,118 served
  articles (70 of them carrying a `<kwd-group>` heading) and **599** archive
  boundaries, **none visible in the HTML**, which is why `body_sections` moved
  in 2 served and 275 archive articles where the rendering did not. Under the
  lazy flush both gaps are **0**. It would also have printed a container's
  heading twice around a nested element's own heading, a shape measured 0 on
  both artifacts. `_HeadingFrame` is frozen, compared by identity and has no
  defaults — a defaulted `owner_depth` of 0 is the one value that can never
  pop — and one helper, `_implicit_section_for_prose`, opens every implicit
  section, which closes a hole the review found: the `<body>` slot's own copy
  of the builder call was pinned by nothing.

  **The case for the rule**, a block survey on `main`'s handler, joined per
  article by occurrence index to a walk of the same bytes, each container-level
  block counted once: `<back>` blocks deposit a heading in **11,857 of 17,384
  (68.2%)** served (`PMC10030002_PMC10040000.xml.gz`) and **220,491 of 298,656
  (73.8%)** archive (`oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`),
  `<front>` in 475 of 3,743 (12.7%) and 7,196 of 53,722 (13.4%); on `main`,
  3,645 of 6,974 served `<back>` sections (52.3%) merged two or more blocks,
  and 53,720 of 89,339 archive. `<body>` is quoted as counts rather than a
  share, its unsectioned prose being mostly bare `<p>` with no block to head
  it: the blocks there that do head themselves are `<def-list>` elements, 5
  served and 967 archive. **The first cut of these figures could not be
  re-derived** (PR #280's review): it pooled the three slots into one 55.3% /
  63.0% over a denominator that counted a pseudo-block per run of loose
  `<body>` prose, and it counted a block once *per section* — so 31 archive
  `<back>` blocks cut by a nested `<sec>` counted twice or more, the 44
  separating 298,700 from 298,656.

  **Blast radius, both checkouts loaded in one process**, compared *by value*,
  the field list from `dataclasses.fields`, **0 uncomparable and 0 errored**
  on either artifact: `body_sections` is the **only** field of `JATSArticle`
  that moves — 4,783 of 8,118 served (58.9%) and 74,363 of 97,909 archive
  (76.0%) — and `html_content` moves in **exactly** those articles. **0
  paragraphs are gained, 0 lost, and no article's paragraph multiset moves at
  all**; 14,460 and 254,898 headings are recovered, **0 lost**. *Acknowledgements*,
  *Competing interests*, *Funding*, *Acknowledgments*, *Author contributions*,
  *Data availability* and *Abbreviations* lead the served list; *Author
  Contributions*, *Conflicts of Interest*, *Acknowledgments*, *Data
  Availability Statement*, *Acknowledgements*, *Institutional Review Board
  Statement*, *Informed Consent Statement* and *Abbreviations* the archive's.
  A downstream holding cached full text must re-fetch. Adjacent sections
  carrying one heading rise from 13 to 22 served articles, **all ten new pairs
  two sibling `<notes>`** each depositing it — kept apart deliberately, the
  document having deposited two blocks.

  **The comparator's first run was wrong and said so itself**: six fields
  "moved" in ~80% of the corpus under a change that cannot touch any of them,
  because two checkouts define different classes and `dataclasses.__eq__`
  returns `NotImplemented` across them. It compares by value and refuses to
  run unless it can see an **unchanged** field.

  **Scope.** A heading under an open `<sec>` is still dropped — 206 served, of
  which `<fn-group>` 180: #240, whose title names only that owner. A
  `<ref-list>`'s heading is refused with its prose (#224) and goes nowhere,
  while `to_html` renders a fixed *References* — #281, filed rather
  than fixed at the maintainer's choice. And the gate reads `"abstract"` off
  the element stack rather than the `in_abstract` flag, which an `<abstract>`
  nested in a float clears while the article's own is still open (#249's
  shape) — the one position where this recovery could have put a wrong
  heading over abstract prose; measured 0 on both artifacts.

  **What titles nothing is measured, not counted.** 4,584 of 19,044 frames
  served (24.1%) and 43,749 of 298,645 archive (14.6%) never open a section:
  every `<kwd-group>` (3,153 / 27,351), keywords being modelled nowhere; an
  umbrella `<notes>` whose inner `<fn-group>` heads its own prose (1,155 /
  11,821) — *Declarations* over *Competing interests*, the outer heading lost
  where the inner is recovered; an `<app>` whose content is all sectioned (43 /
  1,830). None costs the article anything it had on `main`, and a WARNING on
  3,174 of 8,118 served articles would be noise by #235's argument, so the
  umbrella heading is filed as #282 rather than counted.

  `open_container_headings` joins the audit net, and its docstring says what it
  catches and what it does not: one stray element on the stack makes a heading
  frame pop *one container late* — titling the next container's prose — and
  reads zero in this field, being reported instead by `open_elements`; only
  enough stray elements that no later close lands on the owner's depth strand
  a frame outright. Both halves are pinned.

  **Mutation: 22 mutants over the full suite, each with its verdict predicted
  before the run**; 21 matched — 14 killed, including a control, and 7
  recorded equivalents at their sites. The surprise is `eq=True` on
  `_HeadingFrame`, which survives because the comparison is written `is`: the
  two are independent protections, and breaking both is killed by exactly the
  sibling-headings test. Tests: 4,269 passing, `main` collecting 4,300 and
  this branch 4,332.

  **Front matter is the half this cannot reach**: `<author-notes>` deposits a
  heading in 25 of 2,444 served blocks, and the front element depositing one
  most often — `<kwd-group>` — heads no routable prose, so front prose still
  follows the abstract's paragraphs under `<h2>Abstract</h2>` in 2,899 served
  and 43,282 archive articles: #279, which wants a rendering answer.

- **One structured component is never a citation** (issue #268, found by the
  review of #265 and pre-existing on `main`; the rule was **decided by the
  maintainer on 2026-09-17**).

  `JATSReferenceInfo.formatted_citation` and the rendered reference list
  assemble a reference from its structured fields and printed the deposited
  `citation` only where **no** field would print at all. A `<mixed-citation>`
  tagging just one of its children therefore printed that child *in place of*
  the whole deposited string — `PMC12000051` rendered `(2023)` for an IRENA
  report whose name, publisher and URL the deposit carries, `PMC12000049`
  `C Müller, N Kutzbach` for a work the rendering then never names, and
  `PMC12000005` `Asian Pacific Journal of Cancer Prevention` for a citation
  carrying a URL. A **wrong value**, and in the string `FullTextService`
  caches, since the reference list is part of the HTML.

  The fallback now takes **fewer than two**. Over references carrying a
  deposited string that render structured — 174,458 in the served artifact and
  2,975,128 in the archive one — it moves 828 (346 of 8,118 articles) and
  15,748 (5,573 of 97,909): an author list alone in 443 / 5,510, a title in
  155 / 2,125, a DOI in 96 / 3,157, a year in 74 / 3,567, a source in 51 /
  1,334, and a locator in 9 / 55 — that last row being the locator *shapes*
  #265 left printing their run, a `<volume>`, an `<issue>` or an `<fpage>`
  beside an `<elocation-id>`, and **not** the bare locator #265 fixed, which
  already falls back on `main` and so moves nothing. Every row is a row of
  what moved: the six sum to 828 and 15,748 exactly.

  **Blast radius, diffed against `main` over four named artifacts** in one
  process, the field list derived from `dataclasses.fields`, 0 articles that
  could not be compared: references move in 828 / 15,748 / 9 / 7,691 of the
  served, archive, `PMC000xxxxxx` and `PMC001xxxxxx` artifacts, in 346 / 5,573
  / 6 / 1,054 articles, and **no other field of `JATSArticle` moves in any of
  them**. For the two artifacts an independent routing tally covers, the
  served and archive ones, the two agree to the unit. Two details rather than rounded off: the **HTML** moves in one more
  served article and five more archive ones, which is the same rule through a
  renderer that decorates — where the one component's text *is* the whole
  deposit the model's value does not change while the HTML stops decorating
  it, a `<source>` losing its `<em>` and a whole-deposit `doi:<doi>` its
  `<a href>`, which are the complete pair, the other four components being
  emitted plain-escaped by both renderers; and **three references of the 24,276 that move get the same
  information less tidily rather than more of it**, their whole deposit being
  the component in the run-together form `citation` documents
  (`'BlockB LMehtaTOrtizG M'` for `'B L Block, T Mehta, G M Ortiz'`, `'2009'`
  for `'(2009)'`). Nothing is lost there, but the rule's usual argument does
  not hold for them, and they are the price of not having a text test.

  **One loss is traded rather than avoided**: a reference whose one component
  is a `doi` gave up its `<a href="https://doi.org/…">`, so 96 served and
  3,157 archive references are plain text in the cached HTML where they were
  a link. The DOI *text* is never lost — a populated `doi` means the
  `<pub-id>` was inside the deposit now being printed (#149's first-wins
  arms), except where #407 fills it from another rendition of the group, and
  none of the 24 served and 44 archive DOIs it fills is printed from the
  deposit — and the deposit names the work the bare `doi:` run did not.
  Linkifying a DOI inside a deposited string is filed as **#278**.

  Issue #268's own archive column reads 15,743 against this tally's 15,748,
  and its archive *articles* cell 5,571 against 5,573 — consistent with each
  other, +5 references landing in +2 articles. The served and `PMC001xxxxxx`
  columns reproduce the issue's exactly; the archive difference is +3
  `authors` and +2 `year`, and it is not a revision of bmlib — `da443c4`, the
  commit the issue's numbers were taken against, tallies 15,748 with
  *identical* per-reference identities. Three candidate explanations were
  tested against the corpus and refuted (a never-printed field counted as a
  component, a normalised rather than exact comparison, and a commit between
  the two), and the issue's script is not in the repo, so it is not
  attributable further.

  **The count comes from the renderer, not from a list of fields.** Each
  renderer passes the length of the parts list it has just built to
  `JATSReferenceInfo._defers_to_the_deposit`, which replaces
  `_carries_only_an_elocation_id` — a hand-written list that drifted in the
  commit that wrote it, listing `issue`, which neither renderer prints without
  a `volume` (PR #269's review). `volume` and `first_page` are the same trap
  from the other side: two populated fields, one printed run (`15:123`), and a
  locator with no work attached is what the rule refuses. So two rows of
  `test_a_lone_locator_is_judged_by_what_the_renderers_print` are **reversed
  rather than removed** — a reference tagging a `<volume>` or an `<fpage>`
  beside an `<elocation-id>` printed `15:e7` or `5` and prints its deposit now
  — and the model's field walk holds the **two renderers to each other**
  instead of holding a list to them.

  **The issue's second candidate was refuted by measurement rather than
  declined.** *"The structured rendering drops text the deposit has"*, taken
  as "a deposit word no component holds", moves 168,054 served references
  (96.3%) and 2,794,571 archive ones (93.9%), and there is no threshold to
  retreat to: coverage as a share of the deposit's words is smooth, with
  one-component references spread across every decile on both artifacts and
  six-component ones clustered at 0.7-1.0 (98.8% served, 99.2% archive). `<comment>`, `<edition>`, `<publisher-name>`, an
  access date and a URL are all text this module does not model, so a rule
  firing on a residue makes `formatted_citation` the deposit for almost every
  `<mixed-citation>` — which is what `citation` is already for. A flat
  threshold at three components was refused for a different reason: it moves
  3,119 served and 52,253 archive references, but only by also flipping
  `authors`+`article_title` (507 / 4,838) and `authors`+`doi` (28 / 289),
  which read as citations — two members of a larger set of pairs, so they are
  what rules the threshold out rather than the whole of its 2,291 / 36,505
  increment — and nothing measures why the line would fall at three. The residual — a *pair* naming no work, `authors`+`year` at 841
  served / 15,028 archive — is filed as **#276** rather than taken, since it
  needs a second claim (that a title, a source or a DOI names a work and
  authors, a year and a locator do not) and `source` is its weakest member.

- **The article's year is a date it was published** (issue #261, found by a
  control mutant while fixing #254/#259, and **decided by the maintainer on
  2026-09-15 — option 3**).

  `JATSArticle.year` was the first `<pub-date>` the document deposited,
  whatever that date's declared type — and PMC deposits two types that name no
  publication at all: `nihms-submitted`, the day an author manuscript reached
  NIH, and `pmc-release`, the day the embargo lifts. Either could be the
  stored year, in the field a downstream keys, sorts and formats citations
  from: `PMC12000893` stored 2025 from `nihms-submitted` where its `ppub` is
  2023. A **wrong value**, and neither loud nor rare — a `pmc-release` date
  sits in 3,739 of the served artifact's 19,175 `<pub-date>` elements and
  supplied the stored year in 1,047 of its 8,118 articles, a
  `nihms-submitted` one in 58 more.

  Document order still picks, and a date declaring a type ending `-submitted`
  or `-release` is now passed over, so the next one decides. It is a
  **suffix** rather than those two names because `@pub-type` is CDATA and the
  vocabulary is open: across four named artifacts the whole of it is `epub`,
  `collection`, `pmc-release`, `ppub`, `pub`, `nihms-submitted`, `epreprint`,
  `ecorrected`, `epub-ppub`, `preprint` and `update`, and those two are the
  only members the suffixes reach — so the refusal is narrow by measurement as
  well as by intent. The type is read from `@pub-type` or, in the JATS 1.1+
  spelling, `@date-type` (968 served and 22,021 archive `<pub-date>` declare
  it that way; none of those carries a refused value, so that half pins a
  direction), case-folded as this module folds `pub-id-type` and
  `contrib-type`. The two spellings' value sets overlap without matching: the
  1.1+ form moves the electronic/print distinction into `@publication-format`,
  so `pub` occurs only there and `epub` only under `pub-type`, which is why
  both are read and neither alone would do.

  **Where the refusal leaves the article with no year at all it is counted and
  reported once per article at WARNING** — the granularity and level
  `rejected_spans` settled for #129 — gated on the *loss* and not on the
  refusal. A refused date is merely the first one deposited in **1,105 of the
  8,118 served articles** (13.6%, about one in seven), so a line per refusal
  would be a line about no loss at all — which is why the shared counter
  #228's comment proposed was refused on measurement by #235. Measured 0
  articles losing a year on every artifact, so the line is wholly
  prospective; every article measured deposits another dated `<pub-date>`.

  **Blast radius**, diffed against `main` field by field with both checkouts
  in one process: the year moves in **183 of the 8,118** served articles of
  `PMC10030002_PMC10040000.xml.gz`, **456 of the 97,909** archive articles of
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` and **0** of the 3,028
  and 27,515 back-filled ones of the `PMC000xxxxxx` and `PMC001xxxxxx`
  packages. **No other field of `JATSArticle` moves anywhere**, the rendered
  HTML moves in exactly those articles (the journal line prints the year), and
  the year moves to blank in none of them. A markup survey over the same four
  artifacts agrees with the routing diff to the article. The two back-filled
  packages measure zero for a reason worth stating rather than as a bare zero,
  and it is **not** that a refused date is never first there — it is first in
  16 of 3,028 and 95 of 27,515 of them. It is that the next dated `<pub-date>`
  states the same year: those 16 reappear under `collection` and the 95 under
  `ppub` and `epub`, so nothing stored moves.

  **The ordering question is deliberately still open and is now issue #273**:
  which of several *publication* dates the year should be. The measurement
  that prompted filing it is that the stored year is the issue's in almost
  every back-filled article (99.4% and 99.8%) and an electronic date in most
  recent ones (82.6% archive, 63.8% served) — the same field, two meanings,
  decided by where the depositor put the element. `test_the_first_publication_date_deposited_decides_the_year` still
  pins document order, now with two accepted types, and is to be reversed if
  that issue decides against it.

- **An empty repeated `<fpage>`, `<volume>` or `<issue>` no longer blanks the
  article's value** (issue #272, found by PR #269's review).

  Those three arms are last writer and wrote unconditionally, so an empty
  second element replaced a good value with nothing — a page range losing its
  `<lpage>` half with it. `<lpage>` has always refused an empty value and
  `<elocation-id>` was given the same guard when it was written (#265); this
  is that guard in the three arms that lacked it. `<article-meta>` admits one
  of each, so the shape is invalid markup: an *empty* repeat measures 0 of the
  served and 0 of the archive articles (#272's own tally; a non-empty second
  element is measured nowhere), and the diff above moves `volume`, `issue` and
  `pages` in 0 articles of all four artifacts. A direction, not a population.

  **The guard needed a second rule beside it, found by this PR's correctness
  review.** `<lpage>` appended to `self.pages` whenever *some* page value was
  stored, so a second `<lpage>` extended a range the first had already closed
  — `100-101-201`, the value `docs/DECISIONS.md` calls a range no document
  states. Pre-existing, and the empty-`<fpage>` guard *widened* it: blanking
  `pages` used to hide it, so `<fpage>100</fpage><lpage>101</lpage><fpage/>`
  followed by `<lpage>201</lpage>` went from a blank to that corruption —
  trading a blank for a corruption, the direction this module refuses. An
  `<lpage>` now completes only the range its own `<fpage>` opened, which also
  closes the pre-existing doubled-`<lpage>` shape; a second `<fpage>` opens a
  new range, so `100-101` then `200-201` still stores `200-201`. 0 articles on
  all four artifacts either way. An *empty* `<fpage/>` opens no range and
  closes none, so `<fpage>100</fpage><fpage/><lpage>201</lpage>` stores
  `100-201`, the only range that document states.

  **And a refused `<lpage>` is counted** (`last_pages_dropped`, one WARNING
  per article), raised by this PR's silent-failure review. The arm discards a
  page number the document deposited; `<lpage>` is not inline, so unlike a
  refused `<elocation-id>` part nothing else carries the text, and leaving it
  silent traded `main`'s *visible* corruption for an invisible drop — which is
  the rule `refused_apparatus_prose` states and `elocation_parts_dropped`
  applied one arm over at the same measured population of zero. Both refused
  shapes reach it, including an `<lpage>` with no `<fpage>` at all, which
  `main` refused just as silently; an empty `<lpage/>` deposits no page number
  and counts nothing. Measured 0 articles over the served and archive
  artifacts, so the line is wholly prospective.

- **The article's own metadata is read only where the article deposits it**
  (issues #254 and #259, filed reviewing #230, and #152).

  `JATSArticle.title`, `volume`, `issue`, `pages` and `year` were written by
  any element of that name *somewhere inside* `<article-meta>` that was not in
  a `<ref>`. Among what JATS nests there, three things carry the same child
  names — a `<related-article>` after `<title-group>`, a book review's
  `<product>`, and a `<mixed-citation>` in abstract prose — so an editorial, a
  correction or a commentary took **the related paper's title**, a back-file
  article took **its companion's**, and a Wiley
  retraction notice, which cites the retracted paper in its `<abstract><p>`,
  took **the retracted paper's title, volume and issue** and a page range no
  document carries (`2010-2019-587`, the `<lpage>` arm appending). A **wrong
  value** each time, in the fields a downstream keys, matches and formats
  citations from, and on exactly the notices a literature tool must not
  confuse with their subject.

  **Each field is now read only at its owner path**, the wrappers taken
  element by element from the JATS 1.3 Tag Library: `front > article-meta >
  title-group` for the title, `> pub-date` (or its `<string-date>`) for the
  year, `front > article-meta` for the `<fpage>` and `<lpage>`, and the same or
  a `<volume-issue-group>` for the volume and issue. `<journal-title>` reads
  `front > journal-meta > journal-title-group`, and `<article-id>` `front >
  article-meta` — issue #152, whose guard was `parent == "article-meta" or
  self.in_front`, neither half pinned and the two not equivalent. Both
  measure **0** non-owner firings outside a nested article on every artifact
  below, so they join the rule for consistency and not for a population;
  but the `in_front` half *was* reachable by valid markup, since JATS 1.3
  admits an `<article-id>` in a `<pub-history><event>` — another version's
  identifier, a preprint's DOI, which would have replaced the article's typed
  DOI. Each wrapper is optional where the article's own container holds the
  value bare:
  the NLM 2.x `<journal-meta><journal-title>` is the **majority** spelling in
  the back-files (2,309 of 3,028 articles in `PMC000xxxxxx`, 16,771 of 27,515
  in `PMC001xxxxxx`), and a bare `<article-title>` or `<year>` is invalid,
  measured nowhere, and admitted because nothing else there could own it. No
  other dated element — a `<history>` date, a `<pub-history>` event's, another
  work's — stands in for a missing `<pub-date>` year (every measured article
  carries one, so no value moves), and where the article carries no `<fpage>`
  of its own, `pages` stays blank rather than taking a citation's or a related
  article's. The `<fpage>` arm is **last writer** now: its `and not self.pages`
  guard only ever kept a later citation's page off the article's, the owner
  path does that, and on a doubled range — invalid markup no article in the
  four artifacts deposits — the guard stored `100-101-201` where last writer
  stores `200-201`. The handler's `in_article_meta` flag had no reader left
  and is gone, with its audit entry.

  **Measured at the arms before the fix** (the parser's own `endElement`,
  instrumented, recording each firing's ancestor path and whether it changed a
  value, nested articles and references aside), then **diffed against `main`
  with both checkouts in one process**, and re-diffed after each round of
  review fixes with identical results:

  | moves | served: 8,118 of `PMC10030002_PMC10040000.xml.gz` | archive: 97,909 of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` | `PMC000xxxxxx` (3,028) | `PMC001xxxxxx` (27,515) |
  |---|---|---|---|---|
  | `title` | 95 | 1,115 | 529 (17.5%) | 1,667 |
  | `volume` | 2 | 171 | 0 | 4 |
  | `issue` | 0 | 145 | 0 | 10 |
  | `pages` | 2 | 84 (58 set from nothing) | 0 | 17 (15 set from nothing) |
  | `year`, `journal`, `doi`, `pmc_id`, `pmid` | 0 | 0 | 0 | 0 |
  | HTML | 96 | 1,138 | 529 | 1,667 |

  HTML moves in exactly the union of the metadata movers on all four, and
  authors, both section lists, figures, tables, references and `has_body` move
  in **0** — the `<h1>` and the journal line are the rendered half, so **a
  downstream holding cached full text should re-fetch**. By the moving
  article's own type, the archive's 1,115 titles are 402 editorials, 394
  corrections, 256 retractions, 38 commentaries, 13 expressions of concern
  and 2 book reviews among others; of the archive's 1,126 title-overwriting
  firings, 952 were a `<related-article>`, 172 an abstract citation and 2 a
  `<product>`. `PMC000xxxxxx`'s 529 are 520 `companion` related articles (418
  research articles, 101 `other` and 1 editorial) and 9 corrections. Two gaps
  between the survey's last-writer tally and the diff were each traced to one
  shape, a non-owner writing back the article's own value: `PMC12008015`'s own volume
  22 is overwritten by the first cited work's 20 and written back by the
  second's 22 (171 against 172), and three `PMC001` articles carry a companion
  `<related-article>`, another DOI, whose title equals the article's own
  (1,667 against 1,670). The back-files are the archive rendition; in two
  early served bundles (`PMC100320_PMC107849` and `PMC110703_PMC119861`, 429
  articles) no non-owner firing changed a value — surveyed, not diffed.

  **Mutation**: 33 mutants on the guards, the helpers, the path constants and
  the wrapper lists — each owner test swapped for the old gate or for a
  one-shape exclusion, a root-anchored `_owned_by`, each wrapper list emptied —
  all killed, plus two re-measurements of the `element_stack.pop()` placement:
  240 and 252 tests now redden, against 179 and 191 at `5424198`, where its
  comment still quoted the 58 and 65 of an earlier revision. Every mutant the
  test-coverage review found surviving now has a test — a wrapped root such as
  NCBI efetch's `<pmc-articleset>`, a related article's own volume and pages,
  the `<lpage>` guards, a stray `<article-meta>` with nothing set first, a
  review round's full `<front>` — and the claims review corrected sixteen
  statements, five of them false, before the PR. The PR's own review found six
  more surviving the whole suite, each now killed: an exclusion list of the
  three reproduced shapes in place of the title's, volume's or year's owner
  test, since no fixture deposited a `<related-object>` or an
  `<element-citation>` (every container the Tag Library admits is now
  deposited, after the article's own values and where it leaves them blank,
  and a citation in `<author-notes>` ahead of them); the volume and issue arms
  turned first writer, the fixture claiming last writer having held one
  `<volume-issue-group>`; and the `<fpage>` guard above, removed rather than
  pinned. A `<pub-history>` PMID and PMC ID are pinned beside its DOI, and a
  review round's closes are pinned blanking the journal and pages too. Of the
  first cut's two survivors, one was a fixture gap and one an unmade decision: the year arm's
  pre-existing `and not self.year`, pinned by nothing — first writer among the
  `<pub-date>`s stored a manuscript submission (`nihms-submitted`) year
  whatever the date's declared type, filed as **#261** and pinned by a test.
  That entry's own figures were superseded before release by the #261 entry
  above, which decides the question and restates the populations against the
  four named artifacts; the test was **kept** rather than reversed, and the
  reversal now belongs to #273. The Swift and Kotlin ports carry the same
  ambient gates.

- **Front-matter prose reaches the article, and a front-matter section carries
  its prose** (issues #230 and #234, both filed while reviewing #224's
  routing).

  `_append_prose` admitted `<body>` and, since #224, `<back>`; prose in
  `<front>` fell past every branch with **no counter and no line**. That is
  where JAMA deposits *"Funding/Support"* and *"Role of the Funder/Sponsor"*
  as bare `<author-notes><p>`, where `<fn fn-type="COI-statement">` sits, and
  where PLOS puts its data-availability `<notes>` — the material #224 routes
  when a publisher puts it in `<back>`. Beside it (#234), a `<sec>` in front
  matter was already appended to `body_sections`, ahead of the body, **titled
  and empty**: a *"Data availability"* or *"Competing interests"* heading with
  its statement dropped, which reads as the article declaring nothing there.

  **Routed in document order, with no special case** — the maintainer's choice
  once the numbers were in, over a separate `front_matter` field and over a
  counter with routing deferred. A third implicit-section slot flushes at
  `</front>` and at each front `<sec>`, so loose front-matter prose forms
  untitled sections in document order — **ahead of the body** in
  `body_sections`, rendered just after the abstract — and a front `<sec>`
  keeps its paragraphs. A `<trans-abstract>` routes the same way — it is
  sometimes the only English abstract an article carries — and stays out of
  `abstract_sections`. `fn-type="edited-by"` boilerplate (*"Edited by: …"*;
  2,443 of the 6,280 served `<author-notes>` runs, 41,431 of the 81,810
  archive ones) is not filtered: that would decide by an attribute vocabulary.
  `has_body` still counts `<body>` alone, and a `<permissions><license><p>` is
  still declined as metadata — a refusal that is now load-bearing for the 19
  archive licences, each the article's own in `<article-meta>`. **The `<ref-list>` refusal
  applies in `<front>` as in `<back>`**, since `<front>` admits `<notes>` and
  `<notes>` admits a `<ref-list>`: the first cut routed that apparatus as
  prose on a comment's claim that JATS admits none there, which the claims
  review refuted. No artifact deposits one, and diffed against the commit
  before, the refusal moves 0 of the 8,118 served and 0 of the 97,909 archive
  articles.

  **A paragraph the publisher deposits twice is rendered twice.** Springer
  puts *"Open Access funding enabled and organized by …"* in both
  `<funding-group><open-access>` and a `<back><notes>`, so 108 served and
  2,984 archive articles now carry some paragraph twice in `body_sections` —
  2,844 of the archive ones that line, the rest a sentence such as *"These
  authors contributed equally"* deposited in two places. Nothing is
  deduplicated: dropping a repeat by its text would decide which of two
  deposits is the article's.

  **Measured at the drop**, with the parser's own predicates and every run
  checked against a before/after fingerprint of every destination (0
  mismatches), a `<p>` in a table cell excluded since `characters()` files the
  cell: **9,328 runs in 3,350 of the 8,118 served articles** of
  `PMC10030002_PMC10040000.xml.gz` (41.3%, 1.08 million characters) and
  **114,519 in 46,737 of the 97,909** of
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` (47.7%, 12.1 million).
  By owner, served / archive: `<author-notes>` 6,280 /
  81,810 (9,865 archive `COI-statement` runs in 9,645 articles), `<notes>` 833
  / 13,988, `<def-list>` 1,441 / 9,280, `<funding-group>` 304 / 5,328,
  `<trans-abstract>` 318 / 3,059, `<title-group>` 73 / 538, `<contrib-group>`
  (`<bio>`) 73 / 516, `<fn-group>` 6 / 0. Every owner is an input under test. The empty front
  sections were 263 served and 3,099 archive; **0 remain empty** on either.

  **Blast radius, diffed against `main` with both checkouts in one process**:
  prose moves in **3,350 served** and **46,737 archive** articles, **every
  move an insertion** — 9,332 and 114,549 paragraphs, 1.09 and 12.1 million
  characters (1.12 and 12.4 MB as UTF-8) — and `html_content` moves in exactly
  those, so **a downstream holding cached full text should re-fetch**.
  `abstract_sections`, `figures`, `tables`, `references`, authors, metadata,
  `has_body` and every non-empty section title move in **0**, with 0 audit
  ERRORs on either side. Reconciled per article against the tally, not in
  total: the diff exceeds it by 4 served and 30 archive paragraphs, in 1 and 7
  articles, and every one is an empty string — a front `<sec>`'s `<p>` holding
  only an author photo, kept by the sectioned branch's `keep_empty` and skipped
  by the renderer. Its characters exceed the tally's because the tally counts a
  run before #228 folds a definition term into it: everything up to a ` — ` in
  an inserted paragraph is at most 11,367 and 66,749 characters, and the diff
  less that is 1,078,900 and 12,073,209 — the tally's 1.08 and 12.1 million.
  Both figures were quoted as MB until PR #256's review; they count
  characters.

  **`definition_terms_dropped` loses its main population**: 1,444 → 3 served
  and 9,468 → 23 archive, the 1,441 and 9,445 front-matter terms now folded
  (14,174 and 153,226 folds, re-measured, closing on the same totals). What is
  left is exactly the `<def-item>` depositing no `<def>`, **per article** on
  both artifacts — an identity the counter's comment could previously only
  call a coincidence of totals. Its routing test moved to a `<floats-group>`
  shape so it cannot go vacuous.

  **Mutation**: 14 mutants on the change, 12 dying first time. One survivor
  was a fixture gap — the routing predicate's back-before-front order, pinned
  by a `<back>` nested in a `<front>` keeping its `<ref-list>` refusal, and
  then made moot when the review's `<front><notes><ref-list>` finding put back
  and front under one rule. A control mutant dropping `in_back` from
  `_prose_reaches_output`'s section conjunction **survived too**, a
  pre-existing unpinned guard, and a formula under a sectioned back
  `<ref-list>` now pins it. **`in_front` in the same conjunction was recorded
  as equivalent by construction, and it is not** (PR #256's review, four
  reviewers independently): that held until the `<front><notes><ref-list>`
  fix gave front matter the `<ref-list>` test, after which dropping it lost an
  `<attrib>` and a definition term under a sectioned front `<ref-list>` and
  reported a filed formula as dropped — with every test in the module passing.
  The formula test now runs per container, and
  `test_prose_under_a_sectioned_reference_list_is_filed_whole` asserts the
  lost content for both; only `in_body` is equivalent. A well-formed fixture
  interleaving loose front prose with two front `<sec>`s pins document order,
  which only the DTD-invalid nesting tests reached before. A sectioned `has_body`
  fixture was added ahead of the sweep for the mutant that planning showed
  would survive.

  **Not taken, and filed**: a `<floats-group>` sits in none of the three
  containers, so non-float content in it still falls past every branch — 30
  runs in 9 served articles (28 in 8 a `<boxed-text>`'s, 2 in 1 a
  `<table-wrap-group>` caption's) and 925 in 192 archive (894 in 184 and a
  `<fig-group>` caption's 31 in 8) — with the same empty-heading shape after
  the body (3 and 116 `<sec>`): #253, a position decision of its own. The tests that used `<front>` as the example of prose reaching nothing
  now use that shape. Issue #233 (a formula merged into a dropped `<p>`) loses
  its front-matter population and keeps the float and `<floats-group>` ones.

  **Pinned rather than changed: front matter renders under the Abstract
  heading.** An untitled section gets no heading (#30), so in the cached HTML
  the front section's paragraphs follow the abstract's under
  `<h2>Abstract</h2>` — `abstract_sections` itself stays clean. An unsectioned
  `<body>` already did this on `main`; the maintainer chose to settle untitled
  sections for body, back and front together under #231, and a test now pins
  the exact markup so that fix changes it on purpose.

  **Found by the reviews and filed**: #254, a `<related-article>`'s
  `<article-title>` overwriting `JATSArticle.title` — pre-existing and
  independent of this change, but a wrong value in 94 of the 8,118 served
  articles, a retraction notice parsed with the retracted paper's title among
  them; and #255, a Wiley self-citation `<p><mixed-citation>` in front matter
  that arrives empty and is still dropped with no line (231 served articles).

- **An object's metadata is not prose, and an attribution is filed where it is
  printed** (issues #241 and #248, filed by the reviews of PRs #239 and #246).

  `<alt-text>`, `<long-desc>`, `<object-id>`, `<permissions>` and `<attrib>`
  accumulated nowhere and had no arm, so `characters()` appended their text to
  whatever buffer was open above the object — for an exhibit deposited inside
  a `<p>`, the sentence: `'BeforeTable 2after.'`, and PMC10030262 read `'…in
  Tables 2.Table 2Table 3'`. And because `characters()` also writes a table
  cell directly, an image in a cell put its description in the rendered table,
  `'12.3Image 1'`. A **wrong value** where a blank was the alternative.
  Counted over the 8,118 served articles of `PMC10030002_PMC10040000.xml.gz`,
  by each text-bearing element's nearest accumulating ancestor with suppressed
  regions skipped: 4,018 `<alt-text>` in 522 articles reached a `<p>`'s buffer
  and 67 (in 9) a cell; over the 97,909 archive articles of
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`, 15,792 (in 2,160) and 462
  (in 49). #248's own 3,877 in 537 counted six element types inside an exhibit
  inside a `<p>`, a different predicate. The `<alt-text>` values are
  placeholders almost throughout — `"Fig. 1"`, `"Image 1"`, `"Multimedia
  component 1"`, a figure's DOI — and an archive `<permissions>` typically reads
  `"© 2024 WILEY-VCH GmbH"`. **That is not true of every member**: 5 of the 7
  served `<long-desc>` are genuine descriptions, and 5 served `<permissions>`
  on a figure inside a `<p>` are a stock-photo credit. They are declined all
  the same, having welded into the sentence on `main`; whether a figure's
  credit or description should be routed as `<attrib>` is, is issue #251.

  **The four metadata elements are declined: three routes, three guards.**
  `_NON_PROSE_METADATA` joins `_TEXT_ACCUMULATING`, which isolates every child
  that *merges* — #243's argument for a cell. It cannot stop a child that
  *routes*: a `<p>` inside `<license>` (modelled `(p)+` before `<license-p>`)
  goes through its own arm whatever buffer surrounds it, so `_append_prose`
  refuses prose under this metadata and `_prose_reaches_output` mirrors the
  refusal. And a cell is written by `characters()` and by the formula arm
  directly, bypassing every buffer, so both now go through one
  `_offer_cell_text`, which holds the text back. The cells are a population
  (the 67 and 462 above, which buffer membership does not reach); the `<p>`
  route and the formula half of the cell route measure 0 outside
  `<article-meta>` and pin directions. Declined metadata adds to no counter.
  **Two ancestors keep it, on every route** (`_TEXT_CLAIMING_ELEMENTS`): a
  `<mixed-citation>`, under #146's rule that every descendant is the citation's
  text, and an `<xref>`, where an image that *is* the reference would otherwise
  leave the link label empty and have `"Figure"` invented for it. One predicate,
  `_inside_declined_metadata`, walks from the root and serves the cell, the
  prose routes and the formula counter, so under either claimer the parse is
  `main`'s. No member lands in either in the two artifacts. And a formula's
  image `<alt-text>` is kept a third way, as that formula's rendition of last
  resort (`_FormulaFrame.alt_text`), read only where no LaTeX renders and the
  buffer is empty — so an image-only formula whose deposit spells it out keeps
  the text `main` printed, while a MathML formula no longer welds the image's
  alt-text beside its own encoding (0 in both artifacts).

  **`<attrib>` is routed, not discarded, which is where this departs from both
  issues' suggested resolution.** An attribution is typeset — an interview
  quote's `"(P2, CP)"`, a figure's `"Source: Authors' elaboration."`, a table's
  abbreviation list — and `main` was already losing most of it in silence: a
  quote or exhibit standing in a `<sec>` put its attribution in that section's
  unread buffer. Of the archive's 5,266 quote attributions 3,844 (217 articles)
  went that way and 2 more with no buffer open, against 1,331 (94) welded into
  a sentence and 89 in cells, so discarding would have made the majority's
  loss total. It now routes as a `<p>` does — a quote's attribution becomes the
  paragraph after the quote, one in a `<table-wrap-foot>` a table note — and an
  exhibit's attribution, or its image's, is appended to that exhibit's
  `footnotes`: `_append_prose` could not file it inside a float. Four positions
  take it first: under a `<mixed-citation>` or an `<xref>` it is that element's
  text, under declined metadata it is declined, and in a table cell — an
  `<array>`'s included, so #245's counter sees it — it is the cell's. Three
  further differences from a `<p>`: an empty one adds nothing; it never spends
  a pending footnote marker or definition term (it closes before the `<p>`
  around it, and would take the word meant for that paragraph) unless it is
  the whole of its note, when `</fn>` folds the marker into it; and one that
  reaches nothing is **counted** (`attributions_dropped`, one WARNING per
  article) — an attribution owned by an element bmlib does not model inside a
  float welded into the sentence on `main` and is a blank here. The counter
  reads 0 over both artifacts. **Every `<attrib>` is accounted for**: of the archive's 6,343, 5,378
  become paragraphs, 677 figure notes, 192 table notes, 89 stay in the cell
  holding their quote and 7 are empty; the served artifact's 385 split 239 /
  125 / 21.

  **Blast radius, diffed against `main` with both checkouts loaded in one
  process.** Served: rendered HTML moves in **584 of 8,118 (7.2%)**, against 585
  whose structured fields move. Paragraphs move in 577 — 3,200 stripped in
  place, 239 attribution paragraphs inserted (in 15 articles, equal to the
  routing tally), and 11 dropped, each an unsectioned paragraph whose whole
  content was metadata. 121 abstract sections move, one per article, each a
  graphical abstract losing its image placeholder: 84 now read empty where they
  read `"Image 1"` or `"ga1"`, 37 keep a summary the placeholder had welded
  onto. 125 figure notes and 21 table notes are added, and 12 tables' cells are
  stripped. Section titles, figure and table labels, captions and graphics,
  `references`, `has_body` and every drop counter move in **0**. Archive: HTML
  moves in **3,098 of 97,909 (3.2%)**, against 3,101; 13,414 paragraphs are
  stripped, 5,358 inserted and 16 dropped (7 whose whole text was an
  attribution now in a footnote, 9 wholly metadata); 563 abstract sections are
  stripped, and 18 graphical abstracts whose only text was their figure's
  attribution lose that section, the text moving to the figure's `footnotes`;
  6 figure captions in 4 articles lose an `<inline-graphic>`'s placeholder
  (`"colostrum (Image 1)"` becomes `"colostrum ()"`, part of #242's population); 5
  articles lose an empty implicit section title and none a non-empty one.
  **Every count was reconciled, not just reported.** The archive prose tally
  exceeds the inserted paragraphs by 20, all traced per article: an enclosing
  unsectioned `<p>` that held only the object already carried the attribution
  as a whole paragraph (PMC12175162's twelve author-photo credits), or the
  alignment paired two resulting empty paragraphs arbitrarily. The HTML
  shortfalls (1 served, 3 archive) are each an enclosing paragraph become `""`,
  which the renderer skips. A second comparator run after the review fixes
  below reproduced every figure. **A downstream holding cached full text should
  re-fetch.**

  **Mutation: 26 mutants and 2 pairs in the first sweep, 10 more after review.**
  Four first-sweep survivors were fixture gaps: dropping `long-desc` or
  `object-id` from the named set alone (the cell test is now parametrised over
  all four), an ambient `current_figure` test in place of the parent test
  (killed by a `<table-wrap>` placed directly in a `<fig>`, a shape deposited
  once in the served artifact), and an un-normalised quote attribution. **PR
  review then found five shapes the sweep could not see**, each legal JATS at 0
  measured population: an image credit inside a note's or definition's `<p>`
  took the marker or term (`'BMI — Credit: X.'`); an image-only `<xref>` lost
  its label to the invented `"Figure"`; a figure's image credit reached nothing
  inside the float; an attribution in a `<mixed-citation>` was filed twice; and
  the mirror *paired with* the formula counter's subtraction survived, which
  had been written down as equivalent — true in a section, false in a float or
  in `<front>`, where only the subtraction stands between a declined formula and
  a WARNING claiming a loss. All five are fixed and pinned, the refusal is now
  exercised for every member (narrowing it to `<permissions>` had survived),
  and the ten mutants aimed at the new guards all die but one: `fold_marker=False`
  on the exhibit branches, where no marker can be pending. The mirror alone
  remains an equivalent mutant, each of its consumers carrying a protection of
  its own. The buffer-reading inventory was re-measured at twenty-six elements —
  `disp-formula`, `inline-formula`, `tex-math` and `term` had been read by arms
  added since it was taken and were never listed — and at twenty-seven once
  `<alt-text>` gained its arm.

  **A second review found the exception reaching one route of three**, and
  five edge shapes beside it, all at 0 measured population. The `<xref>` and
  `<mixed-citation>` exception lived at the buffer pop alone, so a cell lost
  `See Figure 1` to `See` while four documents said the parse under an
  `<xref>` was exactly `main`'s; declining every `<alt-text>` emptied an
  image-only formula (`'where is the rate.'`, and a labelled display formula
  rendered as nothing with its `(1)`); an image credit that was the whole of a
  note lost the marker behind a WARNING saying no prose was filed; an
  `<attrib>` under an `<xref>` brought back the invented label; one in an
  `<array>`'s cell became a paragraph while `cell_text_dropped` fell to zero;
  and one owned by an unmodelled element inside a float was dropped with no
  line. All are fixed as above. **Diffed against the commit before, over all
  8,118 served and 97,909 archive articles, nothing moves** — every field and
  the rendered HTML identical, and `attributions_dropped` 0 throughout — so the
  blast radius above stands. Mutation over the new guards: 20 mutants, five
  surviving the first sweep. Three were unpinned rules (first alt-text wins,
  its normalisation, which of several credits takes the marker); one was a
  defect — the cell walk ended at a `<fig>` as well as a `<table-wrap>`, but
  `characters()` offers text to the innermost open *table*, so it would have
  counted as lost an attribution sitting in the cell; and `</alt-text>`'s
  declined-metadata condition could not be separated from its absence, the
  fallback being read only for an empty buffer, so it is gone. The resweep's
  one survivor, the walk's stop at an inner `<table-wrap>`, took a fixture of
  its own; all 21 mutants of the final sweep die.

  **Filed and recorded rather than fixed.** Issue #251: some declined metadata
  is printed content (the `<long-desc>` and figure-credit measurements above).
  Issue #252: an image credit inside a caption's or an abstract's `<p>` is
  routed ahead of the paragraph containing it, so the one string reads `'G src
  Cap end.'` where `main` read `'Cap G src end.'`; a nested `<p>` has always
  done the same, no ordering inside one string is clean, and the choice should
  serve both (0 in both artifacts for `<attrib>`). Issue #249: an `<abstract>` inside
  a `<fig>` or `<table-wrap>` — a second-language caption, 247 deposits in the
  archive and 40 served — reaches nothing, and its open resets the article's
  abstract state, so one inside the article's own `<abstract>` would erase it
  (0 in both artifacts, so a direction). #241's `<caption>` half is #137's rule
  with an empty population for a `<graphic>` owner, and the measurement posted
  to #137 sizes that issue for the first time: 3,155 served and 58,263 archive
  `<supplementary-material>` legend paragraphs, and 6,443 and 27,705 `<media>`
  ones, are filed as article prose without their titles. #241's `<label>` half
  is #235's. Whether the now-isolated `<alt-text>` should feed `<img alt>` is
  #173's question, and the measurement posted there cuts against it: 2,390 of
  2,491 served figure-level ones are placeholders.

- **A cell's text is the cell's own** (issue #243, filed by PR #239's review).

  `characters()` delivered every cell's text to the open buffer *as well as* to
  the cell, so a `<table-wrap>` deposited inside a `<p>` — legal JATS, and
  7,248 such deposits sit in 2,237 of the 8,118 served articles of
  `PMC10030002_PMC10040000.xml.gz` — spliced the table's numbers into the
  sentence around it:
  `<p>Before<table-wrap>…12.3…</table-wrap>after.</p>` stored
  `'Before12.3after.'` in `body_sections` and in the HTML `FullTextService`
  caches, and an exhibit opened inside a footnote's `<p>` gave the outer note
  `'a — See12.3'`. A **wrong value** where a blank was the alternative, which
  is what puts it ahead of the drops filed beside it.

  **The hold is the cell's own text buffer, not a test in `characters()`.** The
  issue proposed the latter, mirroring the formula hold one line up, and it
  reaches two of the four routes *found* — raw character data, and an inline
  run merging back. It leaves the other two and makes one of them *worse*: an
  `<xref>` builds its link from the buffer the hold would have emptied, and the
  arm's own `text or "Figure"` fallback then fires, so the paragraph gains
  `'[Figure](#f1)'` in place of `'[Fig 1](#f1)'` — an **invented** label, which
  is #162's own symptom and worse than the blank it replaces. And the formula
  arm appends its chosen rendition through an `_append_text` that
  `characters()` never sees. Enumerating the arms that merge is the list #116
  established cannot be completed by inspection, so the argument is about the
  fifth route nobody has found rather than about these four.

  `td`/`th` join `_TEXT_ACCUMULATING` instead: the cell takes a buffer at its
  open, every child that merges back merges into *that*, and `</td>` pops it
  and drops it, the cell itself filling `_TableBuilder.current_cell_text` from
  `characters()` directly. Accumulating in order to discard is not by itself
  unusual here — `<sec>`, `<abstract>`, `<caption>`, `<def>`, `<list-item>`,
  `<person-group>`, `<element-citation>`, `<alt-title>` and `<kwd>` all take a
  buffer no arm consumes — and one arm does consult a cell's, for emptiness
  alone, to decide whether an unmodelled cell lost anything (#245). Its
  *content* is read nowhere. Membership needs one exclusion of its own:
  `_inside_mixed_citation()` was the single path by which a cell's buffer could
  still merge, and left to it the drop would rest on the absence of an
  `<array>` under a `<mixed-citation>` rather than on the code — so the pop
  carries `not is_cell` beside the terms `_FORMULA_PARTS` and
  `_UNDIVIDED_NAME_ELEMENTS` already earn. Measured 0 such cells over both
  artifacts, so that pins a direction.

  The paragraph then reads `'Beforeafter.'` — **of the cells**, which is the
  `<fig>` shape's own long-standing answer. It is not clean of everything an
  inline exhibit holds: an `<alt-text>`, `<attrib>`, `<long-desc>`,
  `<object-id>`, `<copyright-statement>` or `<copyright-year>` accumulates
  nowhere and still welds into the sentence, in 537 of the 8,118 served
  articles (3,877 runs, `<alt-text>` 3,765 of them). That is pre-existing, is
  untouched here, and is issue #248, neighbouring #241 — answered by the entry
  above. Spacing round a merged
  block is #147's open question and is not touched here either.

  **The population is far larger than the issue supposed, and it is a routing
  diff rather than a markup walk.** Diffed against `main` over all 8,118 served
  articles of `PMC10030002_PMC10040000.xml.gz`: a paragraph moves in **2,222
  (27.4%)** — 6,356 stripped in place, 10 dropped outright, **0 unexplained** —
  and `html_content` moves in exactly those 2,222. `abstract_sections`, figure
  and table captions, exhibit footnotes, `references`, every table's own
  `html_content` and `has_body` move in **0**. Over the 97,909 archive articles
  of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` a paragraph moves in
  **21,377 (21.8%)** — 50,042 stripped, 286
  dropped, 0 unexplained — and that rendition also moves 11 abstracts and
  1 figure caption, the two destinations the served bundle happens
  not to exercise. **A downstream holding cached full text should re-fetch.**

  **The diff's own predicate is a claim, and the first one was wrong.** A
  `difflib` opcode walk over a list whose every member changed aligns
  arbitrarily: it reported 15 paragraphs lost, one of which is present and
  merely stripped. This change can only *remove* characters from a paragraph,
  and remove the paragraph outright when the cell text was all it held, so the
  honest predicate is a character-level subsequence test walked with two
  pointers — which reads 10 dropped and 0 unexplained.

  The 10 are each a `<p>` whose only content was the table. Three are Springer
  and Adis *"Key Points"* panels deposited as a one-column table, and every one
  of them is present in `JATSArticle.tables` with proper rows — so on `main`
  that content was stored **twice**, once as the table and once run together
  into prose. Six articles also lose a section title, and all six lose an
  *empty* one: the untitled implicit section whose only paragraph was the cell
  text. No named heading moves — checked at archive scale too, where **68 titles in
  68 articles** are lost and **0** of them is non-empty. Each unit is stated
  because the two coincide on both artifacts (6 in 6 served) and a bare "68"
  read either way.

  **The deposit survey says where the shape lives, and one gap needed
  explaining.** 7,248 `<table-wrap>` sit inside a `<p>` in 2,237 of the 8,118
  served articles, and a `<p>` is the only text-reading buffer that carries one
  — 0 in a `<caption>`, 0 in an `<fn>`, 0 nested inside another exhibit. The
  survey counts 2,223 articles with a cell under a reading buffer against the
  diff's 2,222: the one article over is a paper whose single inline table holds
  one *empty* cell, so there was nothing to strip. A gap between two of bmlib's
  own counts is a defect in one of them until it is explained.

  Beside it, issue #245 is what the fix newly makes total rather than partial —
  see the entry above.

- **A definition carries the word it defines** (issue #228, this repo's first
  issue filed from a measurement rather than from a review — the survey issue
  #224 needed turned it up.)

  `<def-item>` pairs a `<term>` with a `<def>`, and the `<def>`'s `<p>` routes
  as ordinary prose while the `<term>`'s buffer was popped and discarded — so
  an abbreviations list arrived as *"messenger RNA / odds ratio /
  reverse-transcriptase polymerase chain reaction"*, definitions with no words
  defined. Pre-existing in `<body>`, and multiplied in `<back>` by the routing
  issue #224 added, `<glossary>` being one of the larger containers it
  reaches.

  **The term is folded into the definition's own paragraph** —
  `"mRNA — messenger RNA"` — rather than modelled. That is what this module
  already does with a `<list>`, whose `<list-item>` contributes no text of its
  own while its `<p>` becomes a paragraph, and it is the shape issue #124
  proposes for a footnote marker: one answer for three containers instead of
  three public fields. A `definitions` field on `JATSBodySection` would be a
  new public shape every downstream must learn *and* would move the
  definitions out of `paragraphs`, so stored values would move twice for one
  recovery.

  **The population, over two named public artifacts.** 14,186 `<def-item>` in
  965 of the 8,118 served articles of Europe PMC's
  `PMC10030002_PMC10040000.xml.gz`, and 153,256 in 9,813 of the 97,909 archive
  articles of PMC's `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz`.
  Every one of them carries exactly one `<term>`, and every `<term>` in both
  is a direct child of its `<def-item>`, so the parent test this arm uses pins
  a direction rather than a population.

  **What the routing does with them.** 12,667 terms folded in 840 of the 8,118
  served articles and 142,855 in 8,978 of the 97,909 archive ones; 1,510 and
  10,394 dropped, in 128 and 844 articles. **Three counts close on both
  artifacts**: fold plus drop equals the terms carrying a word — 12,667 +
  1,510 = 14,177 = 14,186 − 9 empty, and 142,855 + 10,394 = 153,249 =
  153,256 − 7 — so the markup walk, the fold counter and the drop counter
  agree to the unit and the partition sums to its own denominator.

  **Blast radius, from a diff over all 8,118 served articles.** A paragraph
  moves in **840 articles (10.3%)** and **12,667 paragraphs change in place**
  — every move is a change in place, with **0 paragraphs gained and 0 lost**,
  the totals identical at 329,733 either side. `html_content` moves in the
  same 840 (+86,253 bytes), so **a downstream holding cached full text should
  re-fetch**. `has_body`, section titles, `abstract_sections`, figure and
  table captions and `references` move in **0**.

  The routing tally and the diff agree exactly on both numbers, and their
  agreeing is what caught a defect in the diff harness: it flattened
  `body_sections` without recursing into subsections, which hid 48% of the
  corpus's paragraphs and read 839 moved articles where 840 had moved. Two of
  bmlib's own counts never settle in favour of the weaker one.

  **A term whose definition routes nowhere is lost with it, and now leaves a
  line.** The fold is spent only on a paragraph that is *accounted for*:
  `_append_prose` has three outcomes, not two — filed, refused as bibliography
  apparatus and counted, or fallen past every branch with no counter at all,
  which was `<front>` until issue #230 routed it (the entry for that change
  records what the counter was left with). Consuming the term in the third case would
  hand it to a paragraph nobody sees and leave the new counter reading zero
  over the population it exists to size; consuming it on the refusal keeps one
  loss to one count, the rule PR #232's review had to correct for a
  `<disp-formula>`. `definition_terms_dropped` counts what is left — 1,510
  terms in 128 of the 8,118 served articles — and `_audit_parse` reports it
  once per article at WARNING, the granularity and the level `rejected_spans`
  (#129), `formulas_dropped` (#177) and `refused_apparatus_prose` (#224) all
  settled.

  Where those 1,510 sit is measured **at the drop** and not inferred from the
  markup, a `<front><abstract>`'s definition list being *folded* into the
  abstract rather than lost: 1,441 in `<front>` (issue #230), 66 in a `<body>`
  float with no `<caption>` open (the definition dropped as exhibit furniture,
  which is issue #124's container), and 3 in `<back>` outside a float, where
  prose does route — so the only way there is to deposit no routable prose at
  all. The served bundle also holds exactly 3 items carrying no `<def>` — a
  coincidence of counts and not a checked identity at the time, written as
  *"the same 3"* until PR #236's review; nothing then verified the two sets are
  one, and the archive offered no cross-check, its 10,394 drops never having
  been decomposed this way against 23 items with no `<def>`. (Issue #230's
  entry checks that identity per article on both artifacts, once front matter
  routes.) None was reached by a second `<term>` displacing the first.

  **The shared label-or-term counter issue #228's own comment proposed is
  refused on measurement**, and filed with its table as issue #235. An
  unfiled `<label>` — one whose owner is not a formula, a `<fig>`, a
  `<table-wrap>` or a `<ref>` — reaches 6,225 of the 8,118 served articles
  (76.7%) and 86,516 of the 97,909 archive ones (88.4%), where each of the
  four counters it would sit beside fires on a small minority; and its owners
  are **at least four** separate questions with four answers. Those four leave
  ~4,190 of the 62,226 unaccounted, the largest remainder a
  `<supplementary-material>`'s own label (2,998 served, 42,901 archive —
  comparable to `<corresp>`), so the split is a floor on the number of
  questions rather than a partition — the exhaustive
  phrasing was PR #236's review. The `<aff>`/`<corresp>` row is 25,332, of
  which 23,077 is the `<aff>` alone; the narrower figure is the one
  `jats_parser.py` states, and the two differ by `<corresp>`'s 2,255 rather
  than by any disagreement.

  A stack of pending terms rather than a slot, because a `<def>` admits a
  `<def-list>`; `ParseUnwindState.open_definition_items` audits it. A stranded
  frame costs one of two opposite things — carrying a word it welds that onto
  the next paragraph of any kind to arrive, carrying none it masks the
  enclosing item's term and suppresses its fold — and the diagnostic names
  both, as `open_contribs` names its own.

  **Three corrections from PR #236's review, one of them behavioural.**

  *The fold is scoped to the definition's own prose.* JATS admits a `<fig>` or
  `<table-wrap>` inside a `<def>`, whose `<caption>` is the first prose to
  reach output while the item is open — so the term was folded onto
  `JATSFigureInfo.caption` / `JATSTableInfo.caption`, a public field `to_html`
  renders and `FullTextService` caches, while the definition went without it:
  a *wrong* value where the alternative is a blank, silent and uncounted, and
  a third way out of the partition above. `_DefinitionFrame` now captures
  `len(figure_stack) + len(table_stack)` at the open and the fold is refused
  where that has grown, the term staying pending to be counted at
  `</def-item>`. A depth rather than a flag, because a `<def-list>` *inside* a
  caption is legitimate and common and must still fold. **0 of 14,186 served
  `<def-item>` and 0 of 153,395 archive ones hold a float inside their
  `<def>`** (whole-document walks, so the wider denominator), so nothing
  stored moves and the rule pins a direction.

  *A `<term>` that reaches no frame is counted.* One whose parent is not a
  `<def-item>` was read and discarded in silence, so the partition closed only
  because neither corpus deposits one — a property of the draw, not of the
  code. It is counted now, on the rule that counting is not parsing.

  *The separator's evidence is the terms themselves.* A first cut argued the
  em dash from `tests/data/funder_names.json`, a `transparency` corpus of
  funder organisation names — the wrong population in the position this module
  reserves for a rule's evidence. Measured on the `<term>` corpora instead:
  174 of 14,177 served and 1,597 of 153,388 archive terms contain a colon (164
  and 1,401 end in one), against **0 and 0** containing `" — "`.

- **Unsectioned back-matter prose reaches the article** (issue #224, filed by
  the maintainer from a JATS parity check against the Swift port in BioMedLit
  — the first open issue here not filed by a PR reviewing an earlier fix. It
  is *not* the first that loses content the document carries: issue #124 is
  open, predates it by eighteen days, and drops table and figure footnote prose
  entirely.)

  `_append_prose`'s unsectioned branch was gated on `in_body` alone. `<sec>`
  is optional in `<back>` as well, and `<ack>`, `<notes>`, `<fn-group>`,
  `<app>`, `<glossary>` and `<bio>` routinely hold a `<p>` directly — which is
  where funding acknowledgements and competing-interest statements live, so
  every one of them was dropped. The Swift port routes both and its own
  comment names the same consequence.

  **The population is the largest this module has measured, and it is a tally
  of what the routing does rather than of what the markup holds.** Counted by
  instrumenting `_append_prose` itself, over the 8,118 served articles of
  Europe PMC's named OA package `PMC10030002_PMC10040000.xml.gz`, **5,990
  (73.8%) gain at least one such paragraph** — 40,342 paragraphs, 5.91 MB of
  prose. Over the 97,909 articles of PMC's
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` (the archive
  rendition), **82,058 (83.8%)** and 541,481 paragraphs. By the `<back>` child
  that owns them, served / archive: `<fn-group>` 13,650 / 147,635, `<notes>`
  10,286 / 192,002, `<glossary>` 10,693 / 113,468, `<ack>` 4,892 / 61,319,
  `<app-group>` 618 / 24,741, `<bio>` 203 / 2,316. Neither corpus is committed
  here, so both are quoted from their named public artifacts rather than
  re-derived by a test — but every row is an input under test, one case per
  container, because a table quoted in six files and driven by four cases is
  the shape `TestTheStatedCountsAreWhatTheCorpusHolds` exists to break.

  **The first cut of that table was a raw-XML walk and did not survive its own
  arithmetic.** It counted paragraphs this branch never reaches — whitespace-
  only ones, and `<p>` inside a back-matter float — so every row was
  overstated, its archive rows summed to 136 fewer than the total printed
  beside them, and the two figures it gave for the same population, 40,645
  encountered against 40,341 inserted, were never reconciled. Both columns now
  sum to their own totals exactly. A count is of what you looked for.

  **And the two instruments now agree, which is the check the first cut
  skipped.** Re-derived over all 8,118 served articles by parsing each one
  twice, once on `main` and once here: the routing tally and the corpus diff
  both read **5,990 articles and 40,342 paragraphs**, on the same article set,
  with `main`'s paragraph list a subsequence of this branch's in all 5,990. So
  the earlier blast-radius row — 5,989 / 40,341 / 6,977 `body_sections`, and
  the 2,324 the prefix test reported — was one article short throughout, its
  harness having skipped one, and the gap that left between the tally and the
  diff was the harness rather than the two measuring different events. Two of
  bmlib's own counts never settle in favour of the weaker one, and here they
  do not have to: they are the same number.

  **`<ref-list>` is the one refusal, and it is a misfiling rule rather than a
  taste.** A `<ref>`'s `<note>` and a `<ref-list>`'s own `<p>` are bibliography
  apparatus: sampled from the served package they read *"Faculty Opinions
  Recommendation"* ten times in one article, *"Papers of special note have
  been highlighted as: ..."*, and bare DOI fragments. Appended to
  `body_sections` they become paragraphs of an article that never carried
  them — a corruption where the alternative is a blank, which is this module's
  own preference (issues #116, #162) — and issue #150, which puts a note-only
  `<ref>` where it belongs, would then be left with its content misfiled
  rather than missing and its symptom invisible. 163 paragraphs in 39 of the
  8,118 served articles (0.40% of the 40,505 offered to this branch), 1,311 in
  293 of the 97,909 archive ones (0.24%). It is also the one place this module
  and the Swift port deliberately differ, filed there so a later parity check
  does not "reconcile" it — though the note is asymmetric: this side carries it
  in code and in `docs/DECISIONS.md`, that side only as its own open issue.

  **And it is reported.** `refused_apparatus_prose` counts it and `_audit_parse`
  emits one WARNING per article, the granularity `rejected_spans` (#129) and
  `formulas_dropped` (#177) both settled. Leaving it silent would have been the
  wrong answer twice over: on `main` this prose was incidental collateral of a
  branch gated on `in_body`, while here the refusal is named and argued, which
  earns a line rather than excusing one — and #150 is a downstream that cannot
  learn the content existed without it. A `<disp-formula>` refused by the same
  rule goes to the same counter and **not** to `formulas_dropped`, or a policy
  this module chose would print as a gap in it.

  **One counting site, and a first cut had two.** The `<disp-formula>` arm
  incremented `refused_apparatus_prose` and then called `_append_prose`, whose
  own refusal arm re-evaluated the same predicate on the same state and
  incremented it again — so one refused formula reported as two, in the
  counter this change added so a downstream could size the loss. The arm now
  *subtracts* the refusal from `formulas_dropped` and counts nothing itself.
  What let it ship is that both WARNING tests asserted the substring and never
  the number; they assert the count now, and the mutant that restores the
  second increment reddens one of them. Measured live at **0 occurrences** in
  both corpora, so no published figure moves — but the shape is reachable from
  valid JATS and it is the PR's own fixture that exercises it. The line also
  reads *"item(s)"* rather than *"paragraph(s)"* now, a rendition not being a
  paragraph.

  **Review-round corrections to the measurements, re-derived rather than
  argued.** Parsing all 8,118 served articles twice, once on `main` and once
  here, the routing tally and the corpus diff **agree exactly** — 5,990
  articles and 40,342 paragraphs, on the same article set, with `main`'s
  paragraph list a subsequence of this branch's in all 5,990. The blast-radius
  row first published here was one article short throughout (5,989 / 40,341 /
  6,977 sections, and the 2,324 the prefix test reported), its harness having
  skipped one; corrected above. The `<glossary>` archive count is **113,468**,
  not the 113,444 that reached `ROADMAP.md` and `HANDOVER.md` from issue
  #228's body — 113,468 is the value the archive column sums with.

  **The rule is scoped to the unsectioned branch**, which "the one refusal"
  reads wider than. Prose under an open `<sec>` never reaches the predicate, so
  a `<ref-list>` inside a `<back>` `<sec>` keeps its apparatus, and so does one
  in `<body>`. Both are pre-existing and both measure near-empty — 0 apparatus
  paragraphs in 0 of the 8,118 served articles, 1 in 1 of the 97,909 archive
  ones — so it is a scope to state, not a hole to close.

  Nothing else is refused, because every other container here already routes
  this way *inside* `<body>` — a `<def-list>`'s `<def><p>` in a body `<sec>`
  reaches that section today — so refusing one in `<back>` would make the same
  markup mean two different things depending on where the publisher put it.
  `<glossary>` is routed on that argument even though it arrived without its
  `<term>` (#228, since answered) and #231 is what the resulting untitled
  section costs a reader.

  An **ancestor** test on `element_stack` rather than the `in_ref_list` flag:
  JATS permits a `<ref-list>` inside a `<ref-list>`, and the flag is a bare
  boolean the inner close clears, which would re-admit the outer list's
  remaining apparatus — issue #115 one element family over.

  **`has_body` is untouched, and that is the load-bearing half.**
  `body_paragraph_count` still counts `<body>` prose alone, so an article that
  is front matter plus back matter is still body-less and `FullTextService`
  still holds it back rather than caching it and going no further. Diffed
  against `main` over all 8,118 articles of the served package: `has_body`,
  `figures`, `tables`, `references` and `abstract_sections` move in **0**
  articles.

  **A pending section per container, because one would have hidden a defect in
  the other.** `</body>` and `</back>` each flush unsectioned prose. Held in
  one slot, a `</body>` flush that failed would leave its prose pending, the
  `<back>` that follows would append to the same builder, and `</back>` would
  emit the pair as one section — the article silently losing the boundary
  between its body and its acknowledgements, with nothing stranded for
  `_audit_parse` to report. At least 73.8% of the served corpus carries a
  `<back>` — that is the share gaining prose, so a `<back>` holding only a
  `<ref-list>` is not in it and the true share is higher — so
  almost every document would mask it. `_flush_implicit_section` picks its slot
  from `in_body` / `in_back`, which is what makes each arm's flush-before-clear
  ordering load-bearing rather than decorative — it was neither while the
  helper emptied whatever was pending, and a comment asserted otherwise for two
  revisions.

  **Blast radius, measured by diffing a corpus rather than argued from the
  call graph.** Prose moves in **5,990 of 8,118 articles (73.8%)**, and in
  every one of them `main`'s paragraph list is a **subsequence** of this
  branch's — 40,342 paragraphs and 5.91 MB inserted, **0 lost, 0 altered**.
  `body_sections` gains 6,978 entries and `html_content`, which is what
  `FullTextService` caches, moves in the same 5,990. A downstream holding
  cached full text should re-fetch.

  **The larger half of issue #177 is answered by this.** That issue contained
  a rendered `<disp-formula>` in an unsectioned `<back>` — 192 in 23 of the
  97,909 archive articles — as `formulas_dropped`, and named the remedy it
  deliberately did not take: *"giving `<back>` prose an implicit section the
  way `<body>` has one"*. Those formulas now reach the article, and the test
  that pinned the containment is reversed with a comment saying which issue
  overturned it. What is left of #177 is its second, latent shape — a formula
  inside a `<fig>`/`<table-wrap>` with no `<caption>` open, measured 0 in both
  corpora — which now has a test of its own so the counter cannot go quietly
  vacuous.

- **A request whose answer is known before it leaves is not made** (issue
  #188, filed from PR #189's review and blocked until PR #213's instrument
  sized it).

  `_check_europepmc` addresses the full text with `record["pmcid"] or
  record["id"]`. For a `PMC` record and for a `PPR` preprint that fallback is
  the accession; for a `MED` record carrying no `pmcid` it is the **PMID**,
  and a PMID addresses nothing at `fullTextXML`. Two costs, and the second
  persists: a rate-limited request per such analysis, whose 404 was
  determined before it left, and a stored `FullTextStatus.NOT_SERVED` —
  documented *"requested and not served"* — for an address **bmlib chose**
  rather than one Europe PMC declined. That is the issue #187/#190/#191
  defect once more: a claim in Europe PMC's mouth that only their 404 to a
  real address makes.

  A request is now made only for an identifier matching `(?:PMC|PPR)\d+`.
  Anything else stores `NOT_ATTEMPTED` and logs at DEBUG.

  **`NOT_ATTEMPTED` rather than a member of its own**, and the reading is
  exact: the member says *"no request was made, and Europe PMC's own answer
  is why"*, and the record **is** their answer — it names no accession for
  this article. Issue #207 is the observation that the same member's sibling
  cause (a record claiming `inEPMC: Y` and carrying nothing at all) makes
  that sentence false; this cause makes it true. Two guards, two levels, one
  status: that one is malformed and WARNs, this one is ordinary and does not.

  **A shape test, not a `source` allow-list.** The measurement reads *"the
  record's own `source` is what separates them"*, which is true and is not
  the rule that got written: the two agree on every population drawn, and
  they differ where an accession-shaped identifier arrives under a source
  nobody has enumerated — where the allow-list refuses a fetch that would
  have worked. It is **not** a deletion of the `or id` fallback either:
  `SRC:PPR AND IN_EPMC:Y` is 75,841 records whose only address is that `id`.

  **Measured, with a denominator, by the sampler change above** (2026-09-09,
  123 records at the documented defaults): **0 of 43** bare-`id` addresses
  served, 95% CI `[0.0%, 8.2%]`, against **6 of 9** accession addresses. The
  fix drops 43 of the 52 full-text requests that draw would have made — one
  per 35.0% of records analysed. Read the 0 as an upper bound rather than a
  proof: those 43 are a contiguous cursor page's worth of `SRC:MED` records,
  and the issue's own evidence is that such records are NCBI Bookshelf
  chapters whose `bookid` is not addressable here either.

  **The larger population beside it is recorded and not acted on.** The same
  probes cross-tabulate by `isOpenAccess` — the flag bmlib does not read, and
  the one that would actually predict whether `fullTextXML` serves — at `N`
  0 of 3 and `Y` 6 of 49. Three probes settle nothing, and a gate narrowed on
  a floor silently loses an article that would have been served.

  **Stored values move**, which is why this was filed rather than folded into
  issue #184. Every such record's `full_text_status` moves `NOT_SERVED` →
  `NOT_ATTEMPTED`, and its provenance line moves from *"EuropePMC served none
  for this article"* to *"no EuropePMC full-text request was made"*. Where the
  request was refused or dropped rather than answered it moves
  `REQUEST_FAILED` → `NOT_ATTEMPTED` instead, and a WARNING stops being
  emitted for it. Nothing else moves: no full text was scanned on either
  path, so the score, `coi_disclosed` and `data_availability_level` are what
  they were. (This named only the 404 transition, which is the modal case and
  not the whole of it — PR #219's review.)

- **No JSON shape a remote can send escapes the public `analyze()`** (issue
  #199, from PR #195's review; corrected and completed by PR #208's review).
  `analyze()` documents that a dead or misbehaving API costs a *component*
  and not the analysis, and it wraps none of its steps — so anything a reader
  raises leaves a public method.

  **Measured against `main` with the corpus this branch commits**
  (`_HOSTILE_BODIES`, 43 bodies × 2 identifier columns = 86 rows):
  **48 rows escape, 24 in each column** — 40 `AttributeError`, 6 `TypeError`,
  2 `KeyError`, every one a `_BUG_TYPES` member, so had they been caught one
  layer down they would have been reported as a bmlib defect they are not.
  Per column that is 20 / 3 / 1. *A first cut of this entry said 23 = 18 + 4 +
  1; no committed instrument re-derived it, the `18` was the count of `.get()`
  escapes carried into the exception tally, and the corpus had grown since.
  Quote the figures above, which the suite reproduces.*

  **The escapes divide by where a guard can go, not by the expression.** The
  issue names four consumers calling `.get()` on an undecoded body — 18 of
  the 24 per column. **Six** are not a `.get()` at all: two `.lower()` calls,
  two `>` comparisons, and `result[0]` raising `KeyError: 0` for an object
  and `TypeError` for a scalar. *A first cut said five, counting the two
  `result[0]` shapes as one.*

  **Twelve: the body is not a JSON object.** JSON's top level may be an
  array, a string, a number, `true` or `null`; the four *truthy* shapes at
  three endpoints are the twelve, `null`/`[]`/`false`/`0` being refused a step
  earlier by the callers' own `if cr:` / `elif epmc:` / `if oa:` and
  ClinicalTrials.gov having been guarded already. `_request_json` promises an
  object now — `dict[str, Any] | None` — and reports a non-object 200 at
  WARNING, naming the type **and the URL**, in the voice it already uses for a
  body that will not parse. The refusal belongs at that layer by `_request`'s
  own rule read the other way round: that helper pushes the *consequence* out
  to its callers because each loses something different, while the *body* is
  this layer's subject already. It also makes `_query_crossref`,
  `_query_europepmc` and `_query_openalex`'s existing `dict | None`
  annotations **true** — they were false, and invisible to mypy only because
  `_request_json` returned `Any`. An endpoint whose 200 legitimately carries
  an array wants its own helper rather than a flag on this one, which is
  `_request_text`'s rule about `headers` one method down.

  **Twelve: a value inside the object has the wrong type.** No boundary guard
  reaches these — the object arrived and a value is wrong — so they are read
  through coercers at the point of use. `_json_object` replaces
  `x.get("k", {})`, which returns its default only for an **absent** key: a
  key present with `null`, or with an array, hands the reader the wrong type
  and the next `.get()` raises, which is the same shape as the defect
  recorded against `fulltext`'s `_extract_free_pdf_url` one package over
  (there the `None` is *iterated* and raises `TypeError`; same cause,
  different exception). `_json_text` replaces `(x.get("k") or "")`, which
  rescues `null` and passes an object straight through to the `.lower()`
  after it. `_json_count` excludes `bool` although it is an `int` in Python,
  or `"cited_by_count": true` awards `SCORE_CITED` for a body that stated no
  count at all.

  **`_json_bool` is the fourth coercer and was measured differently** (PR
  #208's review): a wrong-typed boolean **raises nothing**, so no contract net
  can see it. `bool("no")` is `True`, so ClinicalTrials.gov stating *no
  results* was stored as `TrialResultsStatus.POSTED` with
  `trial_results_compliant=True` and `SCORE_RESULTS_POSTED` awarded — a false
  claim in the affirmative about a trial, at the exact site issue #194 made
  one for a whole release — and `{"is_oa": "false"}` awarded
  `SCORE_OPEN_ACCESS`. Both are truthy strings, so `bool()` **inverts** the
  remote's answer rather than merely losing it. `None` is its absent value
  rather than `False`, which the existing tri-state absorbs with no new
  vocabulary: `_check_trial_registration` already routes it to
  `REQUEST_FAILED` + `_INDICATOR_RESULTS_NOT_CHECKABLE`. An **absent**
  `hasResults` deliberately keeps its old `False`, that being a well-formed
  body whose stored value this change does not move — filed as issue #210.

  **`_epmc_records` truncates the record list; it does not filter it** (PR
  #208's review). Europe PMC returns best-match-first and every reader takes
  `records[0]` as *this paper*, so an index is a rank: a filter whose head
  record was malformed silently promoted the one behind it and made a
  **different article** the subject — its trial accession, its PMID sent on to
  efetch, its abstract scanned for COI. That is worse than the `KeyError` it
  replaced, which at least said so.

  **The helper serves three readers, and the third was missed.** Its own
  docstring said *two* — `_check_europepmc` and `_find_trial_ids` — while
  `_pmid_from_epmc` kept its hand-rolled copy, so four `_BUG_TYPES` members
  still escaped a public `analyze()` on **any DOI-only analysis**: 2
  `AttributeError`, 1 `KeyError`, 1 `TypeError`. `analyze()` reads `pmid or
  _pmid_from_epmc(epmc)`, so supplying a PMID short-circuits the reader
  entirely, and every row of the first net supplied one — the escapes redden 4
  rows in the DOI-only column against this branch's own first commit, and 0 in
  the other. **The identifier is now an axis of the net**, with its own
  anti-vacuity assertion that the record-derived PMID actually reached
  `_check_pubmed`; the endpoint-level assertion could not see this, EuropePMC
  having been requested either way.

  That rule is now **mechanised rather than stated**:
  `TestOnlyTheHelperWalksTheEuropePMCResultList` walks `analyzer.py` with
  `ast` and fails on any function outside `_epmc_records` naming
  `resultList`, docstrings excluded. *A rule enforced by prose is not
  enforced* — `TestTheAuditNetIsComplete`'s lesson one package over, and this
  rule had already slipped in the commit that wrote it down.

  **A body that was served is not reported as one that carried nothing.**
  CrossRef's funder branch was two-way, so a `funder` arriving as
  `{"name": "Acme Pharmaceuticals Inc"}` stored *"No funder information in
  CrossRef"* — a false claim about a record that named an industry funder. It
  splits three ways now: absent or empty gets `_INDICATOR_NO_FUNDER_INFO`,
  and an unreadable shape gets `_INDICATOR_FUNDERS_NOT_READABLE`, which is
  issue #191's rule one endpoint over and the distinction
  `_INDICATOR_RESULTS_NOT_CHECKABLE` already draws. For the same reason a
  record's `source` and `pmcid`/`id` are coerced before they are interpolated
  into a URL: a mistyped accession is truthy, so it used to spend a
  rate-limited request on `.../{'a': 1}/fullTextXML` and store the 404 as
  `FullTextStatus.NOT_SERVED` — a claim in Europe PMC's mouth for a URL bmlib
  mangled.

  `_check_trial_results`' own `isinstance(data, dict)` is reached only for
  `None` now, and is **kept rather than narrowed**: the second of two
  independent protections at the one site where an unusable body did not
  merely raise but published a false finding about a trial for a whole
  release (issue #194) — the redundancy issue #203 argues for, at the place
  with the worst measured cost. That defence was itself unpinned until PR
  #208's review — narrowing it to `data is None` passed the entire suite,
  `_request_json` having closed the only path that reached it — so
  `test_an_unusable_body_is_refused_at_this_site_too` stubs the boundary,
  which is the only way left to exercise what it defends.

  **The net is the deliverable, not the guards.** It drives `analyze()` with
  every one of these bodies at every endpoint, on both identifier shapes, and
  asserts the contract — keyed on what must hold rather than on the
  expression that happened to break.

  **A contract net is blind to a value read *wrongly* without raising.**
  Mutation testing found the first instance and PR #208's review found three
  more. Dropping the `isinstance` on CrossRef's `funder` credits CrossRef
  with funder information it did not send — 15 points, silently — because an
  object is truthy and iterates into its keys; `hasResults` and `is_oa` are
  the two above. Every one is now pinned by an assertion on what the analysis
  *concluded*, and the `hasResults` row uses `"no"` rather than the `"yes"`
  it first used — the one string whose truthiness coincides with the correct
  answer, so it could never have failed.

  **What moves.** Nothing moves for a well-formed body except through
  `_json_count`: `"cited_by_count": true` and `3.5` are well-formed JSON
  objects that did not raise, and both now score 5 points lower. *A first cut
  of this entry said "nothing stored moves" and offered "no draw has seen
  these endpoints answer 200 with a non-object" as the reason — an argument
  that reaches only the twelve top-level escapes, the value-level ones being
  objects by construction.* For malformed bodies, stored values move by
  design at every site above. And **no draw has looked**: nothing in this
  repo measures the shape of a 200 body, `ProbeOutcome` carrying HTTP
  statuses only — filed as issue #211.

- **Every Europe PMC full-text fetch 404'd, so the module scored every
  open-access paper on its abstract** (issue #184, found while measuring for
  issue #183 rather than by review). `_fetch_europepmc_fulltext` built
  `.../rest/{source}/{ext_id}/fullTextXML` — a two-segment path Europe PMC
  answers with its own HTTP 404 (their CORS headers, `content-length: 0`, so
  theirs and not a proxy's). The form that serves is the single-segment one
  `bmlib.fulltext.service` has always used, so the two modules disagreed and
  `transparency` was the broken one.

  Measured against the live API rather than read off the documentation: the
  single-segment form serves HTTP 200 for `PMC12900525`, `PMC3258128`,
  `PMC10030002`, `PMC13426601` and six `PPR` accessions, while
  `{source}/{ext_id}`, the bare numeric id and the PMID all 404 — as do the
  sibling two-segment endpoints `textMinedTerms` and `supplementaryFiles`, so
  it is the path *shape* and not one endpoint or one article. **An article is
  addressed by its Europe PMC accession alone**, and that accession is **not a
  PMCID**: 75,760 of Europe PMC's 12,220,678 `IN_EPMC:Y` records — 0.62%, from
  their own hit counts rather than a draw — are preprints carrying no `pmcid`
  at all, addressed by a `PPR…` accession that `fulltext`'s
  `_normalise_pmc_id` would reject. So the two modules now **agree on the
  base** and deliberately not on the identifier; a test pins the first and
  would fail on the second. They agree by assertion, not by sharing: each
  still holds its own literal (`transparency`'s `EUROPEPMC_REST_BASE`,
  `fulltext`'s `EUROPE_PMC_BASE`), because importing across would be the
  runtime dependency `transparency` deliberately does not have. What the one
  new constant unified is this module's **own** two literals — the search call
  and the full-text call, which is where the drift happened.

  The guard beside it lost its `source` half at the same time. It refused to
  fetch unless *both* `source` and `ext_id` were present, which was right
  while the source was a path segment and is over-strict now that it addresses
  nothing — a guard kept past its reason refuses a fetch that would work.
  `source` still names the subject of every log line.

  **Stored values are not comparable across this fix**, and the radius is
  measured by diffing real analyses rather than argued from the call graph.
  48 articles drawn `IN_EPMC:Y AND OPEN_ACCESS:Y AND HAS_DOI:Y`, stratified
  across two sources and four publication years, each analysed twice in one
  process — once as it is, once with the full-text step forced to the
  `NOT_SERVED` that `main` produces once every request 404s, with every other
  API hit for real both times. All 48 reached full text, and:

  | field | moves | note |
  |---|---|---|
  | `full_text_analyzed`, `full_text_status`, `risk_indicators` | 48 (100%) | |
  | `coi_disclosed` | 32 (67%) | `None` → `True` in 19, `None` → `False` in 13 |
  | `transparency_score` | 20 (42%) | `+10` in 19, `+20` in 1; never negative |
  | `risk_level` | 5 (10%) | HIGH → MEDIUM in all five |
  | `tier_downgrade_applied` | 5 (10%) | `1` → `0` in all five |
  | `data_availability_level` | 4 (8%) | `unknown` → `not_available` 3, → `full_open` 1 |
  | `industry_funding_detected` / `_confidence` | 1 (2%) | |

  No article in the draw was scored worse. **That is a property of the draw
  and not a guarantee**: the fix makes the missing-COI downgrade *reachable*,
  since `coi_disclosed` could never previously be set `False`, and a paper
  scoring above `score_threshold` whose full text carries no COI statement can
  now be downgraded where before it could not. Every one of the 13 that became
  a determinate `False` here was already HIGH on score alone (15-20 against a
  threshold of 40), so none of them moved. The five indicator lines that
  appear or vanish are `"COI disclosure status unknown (full text
  unavailable)"` (32), `"COI disclosure found in PubMed record"` (16), `"No
  COI disclosure found in full text"` (13), `"Data explicitly not available"`
  (3) and `"Industry ties disclosed in COI statement"` (1).

  Because the draw requires an open-access record with a DOI, those are
  per-article effects **over articles whose full text the fix restores** and
  not rates over an arbitrary corpus. How large that population is depends on
  the caller's own mix; probed separately over 150 `IN_EPMC:Y` records, no
  `isOpenAccess: N` record served (0 of 53) and `isOpenAccess: Y` still 404'd
  in 35 of 97.

  **Traffic and per-analysis latency move too**, which is a consequence of
  restoring the step rather than of any choice in it, and is not visible in
  the table above. Every one of these requests used to be answered with a
  0-byte 404; each now downloads a full JATS body and lexes it —
  `PMC3258128`, `PMC10030002` and `PMC12900525` measure 94 kB, 99 kB and
  164 kB. A caller analysing a large open-access corpus should expect roughly
  100 kB per article where it previously paid nothing, plus one
  `_strip_nested_articles` pass over it; the 0.35 s inter-request floor is
  unchanged, so throughput is not.

  **The test is the remedy for the silence, not the log line.** A non-200 was
  then the one outcome that deliberately did not warn — narrowed to the 404
  alone by #191, below — so the defect was invisible
  for its whole life; issue #184 proposed raising that level, arguing a 404
  under `inEPMC: Y` is Europe PMC contradicting itself. **That is refuted by
  the measurement above**: `inEPMC` says Europe PMC *holds* the text where
  `fullTextXML` serves the open-access subset of it, so a non-200 is the
  ordinary majority outcome for the gate this module uses and a WARNING would
  fire on every closed-access paper analysed. The URL is logged at DEBUG
  instead — it is what named the defect — and the level is pinned in both
  directions. (That argument is of **404s**, and #191 below narrowed the
  branch to match it: a 429, a 503 and a 403 now WARN.)

  What could have caught it is a test, and there was none: `_FakeFullTextClient`
  matched `url.endswith("/fullTextXML")` and `_RecordingClient` — the fake
  reached through `analyze()`, so the end-to-end path — matched the looser
  `"fullTextXML" in url`. **Both** URL forms satisfy either, so tests that each
  looked like a full-text test asserted nothing about the path. Measured, and
  each number says which tree it is of: with the suffix match, reintroducing
  the defect passes **236 of `main`'s 236**; with both fakes matching the whole
  URL it reddens **52 of this branch's 249**, of which **43 predate the
  branch**. That is the `parser_log` fixture's trick one module over — a net
  that costs nothing because existing tests become URL checks without being
  rewritten — plus **thirteen** new tests: the URL literal, the source's
  absence from it, a `PPR` accession passing through unnormalised, the
  `record["pmcid"] or record["id"]` fallback in both directions, a record
  naming no source and one naming no accession, the subject rendering in both
  directions, the two modules' bases, the search endpoint, and the DEBUG line's
  URL, level and absence of a warning.

  Filed rather than folded in: **issue #188**, a record carrying no PMC
  accession is still fetched by PMID — which never serves — and stores
  `NOT_SERVED` for the guaranteed 404, where `NOT_ATTEMPTED` is the honest
  value. The closed-access population above is recorded there too, both being
  requests whose outcome is known before they are made.

- **A body truncated between tags was scanned as a complete article** (issue
  #183, from PR #182's own review, and the half of issue #160 that fix does
  not reach). Such a body opens no unterminated construct, leaves no region
  open and empties nothing, so all three existing checks passed it. Scanned as
  a whole article it yielded `coi_disclosed=False` with the indicator `"No COI
  disclosure found in full text"` — for a disclosure that was in the lost tail
  — which is the missing-COI HIGH downgrade fired on evidence that does not
  exist, **with nothing logged at any level**. Where issue #160's half is loud
  and merely costs the article its full text, this one was silent and scored
  it wrong. It is now refused, WARNed, and fallen back from like every other
  refusal, which leaves COI *unknown* rather than absent.

  **The issue's own remedy is refuted by measurement.** It proposed
  `xml.rstrip().endswith("</article>")`; trailing comments, PIs and whitespace
  after the root are legal XML, and **1,727 of the 97,909 archive articles
  (1.76%) and 23 of the 8,118 served ones (0.28%)** end
  `</article><!--requester-ID …-->`, so that check refuses complete articles
  at a real rate. Testing for the **presence** of the end tag instead is
  cheaper and exact — a truncation removes the tail and the root's end tag is
  in the tail — and refuses **0 of the 97,909 archive articles**. That zero is
  of the archive half alone: the served draw is one concatenation split into
  articles on `</article>`, so containment there is true by construction and
  pooling the two into a single 106,027 would report a tautology as evidence.
  The 1,727/23 counts above are unaffected, measuring the gap *between* one
  article's end tag and the next article's opener. `</sub-article>` does not
  contain the substring, so what the strip removes cannot affect it. It is still not a well-formedness check, which would be
  the second parse PR #159 and PR #182 both declined.

  **The four refusals are ordered most-specific-first, and the order is
  load-bearing.** A truncated body can satisfy several at once — truncation is
  the cause and the rest are symptoms — and each of the other three knows
  something this one does not. Ahead of the lex it would make issue #160's
  construct-and-offset message unreachable for the input that most often
  produces it — a *corrupted* body still carries `</article>` and reaches the
  lex; ahead of the entirely-nested report it would make that unreachable too,
  a body of nothing but `<sub-article>` carrying no `</article>` either. Three
  ordering tests pin it.

  One residual is stated rather than implied: httpx raises on a Content-Length
  or chunked-framing mismatch, so reaching this needs a proxy that truncates
  *and* re-frames. Whether Europe PMC ever serves a legitimately partial body
  at HTTP 200 is **not measured**, and the local served draw is not evidence
  either way: its articles were split on `</article>`, and it was written by an
  importer that may have discarded failures. Narrow, not zero.

- **The nested-article lexer assumed well-formed input in two ways that cost
  the article, and enforced neither** (issue #160, from PR #159's own review).
  `_strip_nested_articles` in `bmlib/transparency/analyzer.py` documented its
  input as *"a `fullTextXML` body as Europe PMC served it"* and left both
  consequences of that assumption unhandled. Neither is reachable from a
  publisher's deposit — **0 of 98,789 articles across both corpora** carries
  either shape — but both are reachable from a truncated HTTP-200 body, which
  is a network product rather than a deposit.

  **An end tag now closes only the element that opened the region.** As a bare
  depth, `</response>` closed a region a `<sub-article>` had opened, and the
  rest of the outer round came back as this article's prose — issue #119's own
  defect, reached through the fix for it. The regions are a stack of names; a
  mismatch closes nothing, so a region left open by one is refused like any
  other.

  **A construct that never terminates refuses the document.** Each of the four
  skip branches scanned to end-of-string when its terminator was absent while
  the scan retried at every later opener, so the lex was quadratic: measured
  here at 33.6s for 256 kB of a repeated `<!DOCTYPE a[` and 33.3s for 224 kB
  of an unterminated tag, every doubling costing about four times the last
  (the issue's own 22.9s is the first shape on another machine), against
  4-9 ms for the corpus's three largest well-formed articles (2.9-3.4 MB). `_HTTP_TIMEOUT_SECONDS` bounds the request and nothing bounded
  this, so such a body did not fail — it stalled, reaching neither the refusal
  nor the warning. Being slow was not the whole of it: with no branch
  matching, the unterminated construct's own content was then read as this
  article's markup, which is what those four branches exist to prevent.
  Refusing at the first opener costs one failed scan and stops; the same
  shapes now take 0.001-0.004s. It is **not** a well-formedness check —
  nothing here would notice a mismatched `<p>` — and neither fix needs a
  constant drawn from a corpus, which the issue's other two remedies (a size
  cap, a multiple of the input length) both did.

  The refusal is a private exception rather than the `None` the function
  already returns, because the two are different claims: an unclosed region is
  a document bmlib will not segment, and this is a document that did not
  arrive. Each WARNs in its own words, naming the construct and the offset;
  collapsing them onto one return value would put issue #161's shape one level
  down. `TransparencyAnalyzer` behaviour is otherwise unchanged — the analysis
  falls back to the abstract exactly as it does for an unclosed region.

  **The literal `<` sits outside the new branch's capturing group, and that is
  worth 7.2x.** `sre` derives a prefix for the whole pattern only when every
  top-level branch opens with the same literal, and then skips from `<` to `<`
  rather than trying the pattern at every position; a branch opening with a
  group defeats that analysis silently. Three configurations over 7.8 MB of
  real articles, and they must be kept apart: **13.4 ms** with no refusal
  branch, **26.6 ms** with it and the literal outside the group, **191 ms**
  with it inside. So the *placement* penalty is 191/26.6 = **7.2x**, and the
  guard's own cost against having none is **1.9x** (0.17 to 0.31 ms on a
  median article) — for a function called once per analysis behind four to six
  HTTP round trips. Multiplying the two together gives the 14x an earlier
  draft of this entry claimed, which compared the misplaced guard against no
  guard at all and so counted the 1.9x twice. Factoring the alternatives
  inside the group recovers ~8% of the penalty and not the penalty. The two
  forms differ by two characters and both pass every behavioural test, so
  `test_every_branch_of_the_lexer_opens_with_the_literal` is what stands
  between them. Re-measured on a re-derivable draw — the first 880 articles of
  `PMC10030002_PMC10040000.xml.gz`, 90.8 MB, nine interleaved runs — 165 to
  297 to 1,959 ms, so 1.80x and 6.6x; the ratios move with the sample and with
  the run (drift reached 27% on one machine), the ordering does not.

  **Review of this change corrected its own account of itself, and added two
  guards.** Three configurations were being reported as two: "13.5 ms with the
  literal outside" is the *no-guard* baseline, so the headline "14x" compared
  the misplaced guard against having none and counted the guard's own 1.9x a
  second time. Both figures were right and both labels were wrong in seven
  files, which no arithmetic check catches — only naming the configurations
  does. Two mutants also survived the suite: one letting a `<response>`-opened
  region close on any end tag (the fixture exercised `<sub-article>` only, and
  the mutant re-admitted reviewer prose verbatim), and one widening the call
  site's `except` to `except Exception`, which is the swallow PR #159 moved
  that call out of the request handler to avoid. Both are pinned now, and the
  refusal branch's non-tag half is **derived** from `_UNTERMINATED_OPENER_NAMES`
  so its `'tag'` fallback is provable rather than hand-enumerated — an
  alternative added to one and not the other used to come out labelled `'tag'`
  with the branch count still 6. Issue **#183** was filed for the half of the
  truncation hazard this change does not reach: a body cut *between* tags opens
  no unterminated construct, so it is scanned as complete and manufactures a
  missing-COI finding, silently.

  **Blast radius is a diff, not an argument**: lexing every article of both
  corpora with and without the change — all 97,909 of PMC's `oa_comm`
  `PMC012xxxxxx` baseline package (archive rendition) and all 880 of a Europe
  PMC draw (served rendition) — **0 of 98,789 outputs differ and not one
  article is refused**. That also measures the contract itself, over 25x the
  3,880 articles the issue sampled.

- **A counter redefined in place is invisible to every sentinel, and a stale
  journal pooled with it** (found reviewing PR #180). #164 changed four
  *first-generation* counters — `figures_with_graphic`,
  `figures_multi_graphic`, `last_is_thumb`, `first_is_thumb` — from a
  whole-subtree walk to the owner-scoped one **under their own names**. Every
  mechanism in `scripts/sample_jats_exhibits.py` detects an *absent* field: a
  generation is a set of names a stale row does not carry, and `NOT_MEASURED`
  is what that absence loads as. `_journal_disagreement` compared
  `(source, rendition, draw)` — everything about *which identifiers* a run
  asked for and nothing about what the sampler did with them — so a journal
  written by the previous commit for the same package, window and seed
  resumed **cleanly** and its rows pooled with fresh ones. Reproduced
  half-stale over the real recent corpus, section 4 printed `2,664  57.9%`:
  neither the owner-scoped 2,658 nor the subtree 2,676, above a heading
  asserting `owner-scoped`, with the only marker a `NOT MEASURED` line naming
  the companion generation. The corpus filename stayed protected — the sixth
  generation's sentinel forces exit 1 — so the artifact was safe and the
  number a maintainer *reads* was not, which is the half the instrument
  exists for. `_COUNTER_DEFINITIONS_VERSION` is a fourth journal-identity
  axis, stamped in the header and compared like the other three; **bump it
  whenever an existing counter starts counting something else**, since no test
  can detect a change of meaning. Renaming the four was refused: the names are
  the corpus's own keys, so a rename regenerates both corpora and moves every
  figure again, destroying exactly the "only the walk moved" attribution #164
  was able to make.

  Four smaller instrument defects came out of the same review.
  **A report section is gated on every counter it *reads*** — the rule #164
  established for 14b — now enforced by an `ast` walk over `print_report`
  (`TestEverySectionIsGatedOnEveryCounterItReads`, with a negative control
  that reverts 14b's gate and requires the walk to name `tex_math`) rather
  than by one hand-written scenario, and `_pct` returns `NOT MEASURED` on a
  sentinel at either end instead of raising a bare `math domain error` out of
  the report. The converse held too: section 4's gate named #162's counter,
  which it does not read. **`Totals.articles_where` raises on a type it does
  not know**, the silent zero it was rewritten to remove having simply moved
  to the next type — `unscoped` is a plain `dict` and read as carried by **0**
  articles over a corpus holding 29 non-empty ones. **`ArticleMeasurement.
  from_dict` is as strict as the write**: a key naming no field used to become
  a phantom attribute that `to_dict` round-tripped into the committed corpus
  where `TestEveryCounterIsInAGeneration` could not see it, and a count
  carrying a string was summed by `sum_of` and skipped by `articles_where`.
  And **`_TRANSPARENT_WRAPPERS` is a scope, not a judgement** — grouped with
  `_ARCHIVAL_HINTS`/`_THUMB_PATTERN`, which must *differ* from the parser's
  sets so a corpus cannot merely confirm the rule under test, while since #164
  it decides every #117 share; it is pinned as identical to the parser's now.
  Beside them, a run that can measure nothing — every drawn identifier already
  journalled at an older generation — says to delete the journal rather than
  repeating "re-run to fill it" at exit 1 for ever.

- **Stale cross-corpus sums** (found reviewing PR #180). The back-filled
  window going 997 → 1,000 reconciled every per-window figure and neither
  figure cited as a **sum over both**: "1,994 articles" (997 + 1,000 = 1,997)
  in `bmlib/fulltext/jats_parser.py` ×5, `bmlib/fulltext/models.py`,
  `CLAUDE.md`, `ROADMAP.md`, `CHANGELOG.md` and a test docstring, and
  "12,650 `<contrib>`" (7,798 + 4,861 = 12,659) in four files — one of them
  eleven lines above an assertion of `(7798, 4861)`, a file contradicting
  itself. `models.py` is the sharpest instance: the paragraph below it exists
  to record that the *previous* redraw's reconciliation missed that docstring.
  Both sums are now asserted against the corpora, which is the guard that was
  missing — a cross-window sum is exactly the figure a per-window assertion
  cannot see.

- **The #162 label owners were measured, committed, and printed nowhere**
  (found reviewing PR #180). `unlabelled_exhibit_label_owners` exists so the
  seven exhibits' labels need not be read out of `label_parents`, which pools
  every exhibit in the draw — and `print_report`'s section 1 still told the
  reader *"Section 2 says what those labels belong to"*, which is that pooling.
  Section 1 prints the owners now (`{fn: 9, list-item: 67}`, in 7 articles)
  and points at them. `docs/DECISIONS.md` records that the refutation is
  re-derivable from the corpus rather than resting on the 2026-09-02 live
  fetch of seven articles. Section 4's companion block prints the subtree
  *count* (2,676) and not only its share, labels the difference as what the
  subtree **overcounted** — `subtree - scoped` is non-negative by
  construction, so the old `{:+d}` could only ever print `+18` for a
  reduction — and says how many articles the scoping changes (**4 of 997**,
  each losing every multi-graphic figure it had), since a bare total reads as
  diffuse where this is a per-publisher property.

- **The figure-side graphic walk counted what the parser does not route**
  (#164). `scripts/sample_jats_exhibits.py` scoped its **table** counters to
  the owner test the parser uses when #135 was answered, and left the
  **figure** ones on a whole-subtree `el.iter()` walk, because every share
  #117 cites was of that walk and re-scoping them silently would have
  invalidated each one. The argument that the asymmetry cost nothing was
  refuted by the corpora committed in PR #163 and is not restated: it read
  *"both committed draws record zero nested exhibits and every foreign owner
  is a `<td>`, which can only sit under a `<table-wrap>`"*, and the recent
  window holds **7 nested `<fig>`** — all in `PMC12143881`, eLife's figure
  supplements — and **three** foreign owners, `<td>` 82, `<inline-formula>`
  69 and `<disp-formula>` 2. An `<inline-formula>` sits wherever prose does,
  including in a figure's own caption, so it is confined to no exhibit at all.

  **What the scoping costs, on the rendition the shares are of: 18 figures.**
  `figures_multi_graphic` goes 2,676 → 2,658 and 58.1% → **57.8%**
  [56.3-59.2], each inside the other's interval. The other three counters do
  not move at all — `figures_with_graphic` stays 4,602, `last_is_thumb` 2,639
  and `first_is_thumb` 0 — and the back-filled window is untouched by the
  scoping on every count (its own totals do move with the redraw, which served
  three more articles: see below). So #117's ranking rule keeps its evidence: around half of all figures
  carry several deposits and end on a thumbnail, and none deposits one first.

  **That is not the size #164 expected, and the reason is a denominator.** The
  issue's spot check over the same articles' *archive* bytes moved the
  multi-graphic count 77 → 58 and read as "large enough to matter". The
  absolute correction is almost identical on the two renditions — 19 figures
  there, 18 here — but the archive holds 77 multi-graphic figures against the
  served rendition's 2,676, so the same handful of figures is a quarter of one
  population and two thirds of one percent of the other. *A share is of a
  denominator, and the rendition chooses the denominator.*

  **Both readings are kept per row**, which is what makes this a measurement
  rather than a silent application. A redraw ordinarily moves the sample, the
  served bytes and the walk at once, and PR #163's own rule is that three
  simultaneous causes make a movement unattributable — so
  `_FIGURE_SCOPE_COUNTERS` records what the subtree walk said beside what the
  parser routes. Two of the three did not move here: the recent window's 997
  identifiers are the previous draw's, and every counter the scoping does not
  touch came back **identical**. That is a property of one redraw, not a
  promise, which is exactly why the companions are per-row.

  Beside it, **what owns a `<label>` inside an exhibit carrying none of its
  own** — the set a descendant-search fallback would fire on, and the whole of
  what refuted #162. Settling that cost a live fetch of the seven articles,
  because the corpus held the counts and not the owners. It holds them now:
  **7 exhibits in 7 articles, whose labels are 9 `<fn>` markers and 67
  `<list-item>` bullets** — the two containers #116 was about, not one of them
  an exhibit's own label, so the fallback would corrupt 7 of 7.

  The back-filled window is redrawn too and Europe PMC served all of it, so
  that corpus is now **1,000 articles** where it was 997; its 627 figures and
  0 `<table-wrap>` are unchanged, the three added articles carrying neither.

- **A counter generation reached the registry and not the sentinel** — found
  while testing the above, and live on both committed corpora.
  `ArticleMeasurement.from_dict` splatted a hand-written list of generation
  tuples *beside* `_COUNTER_GENERATIONS` rather than reading it, and
  `_FORMULA_ROUTING_COUNTERS` — registered by the commit that added it — never
  reached that list. Every row of both corpora, written before that generation
  existed, therefore loaded its three integer counters at `0` instead of at
  `NOT_MEASURED`; `print_report` read them as measured, and section 14b printed
  `<tex-math> inside a <td>/<th>: 0  0.0%` over a population nothing had
  counted — on the very population #147's live-corruption fix rests on
  (24,476 deposits in 856 of 97,909 articles). That is exactly the collapse
  the sentinel exists to prevent, and `TestEveryCounterIsInAGeneration` could
  not catch it: it checks the registry, and the registry was right.

  The registry is the single source now, and
  `TestASentinelReachesEveryGenerationsCounters` checks the other end. A
  `Counter` field takes no sentinel — there is no negative dict, and
  `counter_of` would raise updating from an `int` — so a generation is
  detectable as absent through its *integer* counters, and none consists of
  anything else. And **a section is gated on every counter it reads**, not on
  the generation it is named after: 14b divides by `tex_math`, which belongs
  to the generation before it, so a row fresh for the routing counters and
  stale for the waiting ones reached `wilson()` with `n = -1` and raised out
  of the report, losing the other fourteen sections with it. The mutation
  sweep found that one — six of seven mutants died to the tests as written,
  and the survivor was the gate.

  **The counters this unblocked corrected a figure in `jats_parser.py`.**
  `_DISPLAY_FORMULA_MERGE_PARENTS` cited 116,623 of 150,598 (77.4%) display
  formulas sitting inside a `<p>`, measured over the *archive* bytes of the
  whole `PMC012xxxxxx` package and written down as though it described what
  the parser is fed. On Europe PMC's `fullTextXML` the recent corpus measures
  **714 of 1,915 (37.3%)**, with `<sec>` the commoner parent at 1,199 — and
  the 880-article served draw the same fix quotes measured 201 of 654 (30.7%).
  The two served measurements agree and the archive is the outlier, so a `<p>`
  is the **minority** parent on the bytes that reach this code. The routing
  rule is unaffected, both parents being handled; only the share and the
  "commonest shape" wording were wrong for this rendition.

- **An article carrying a `Counter` population counted as none of them.**
  `Totals.articles_where` borrowed `_as_count`, which flattens a `Counter` to
  `0` so that `Totals.measured` stops raising on one — a right answer to a
  different question. Every `Counter`-backed population therefore read as
  carried by no article, and the report printed
  `<title> inside a <sec>, owned elsewhere: 411   in 0 articles   0.0%` over a
  population the corpus holds in more than a hundred. Only the report was
  wrong, the prose figures being derived from the corpus rows directly — but a
  maintainer running the sampler is the whole audience the instrument has. The
  test beside it did not catch it because its fixture populates no `Counter`
  at all, so the assertion held for the wrong reason.

- **A formula reaches the prose that contains it** (#147). Two constructs lost
  their content, in the two ways a text-accumulating element can. `<tex-math>`
  accumulates a buffer and is not inline, so an `<inline-formula>` merged an
  empty one and the sentence rendered with a hole in it. `<disp-formula>`
  accumulates with no handler at all, so a display equation was popped and
  discarded whole — its LaTeX, its MathML **and** the `(1)` that body prose
  goes on to cross-reference.

  The rule is **choose one rendition, at the formula element**, held until the
  formula closes because either encoding may be deposited first — 4,377 of the
  package's 188,473 both-encoding formulas are MathML-first, though **in 37 of
  its 97,909 articles at ~118 apiece**, so that is one publisher's house style
  rather than a rate and a 997-article draw expects none of it. The
  measurement is what rules out the obvious alternative: 1,087 formulas in the
  committed recent corpus, and 188,473 across PMC's `oa_comm_xml.PMC012xxxxxx`
  baseline package, carry a LaTeX *and* a MathML encoding of one expression,
  so adding `<tex-math>` to `_INLINE_ELEMENTS` would print each of them twice.
  LaTeX wins where a `<tex-math>` arrived; the formula's own buffer serves
  otherwise, and *otherwise* is the common case rather than a fallback — it
  carries the MathML flattening (10,202 against 1,398 `<tex-math>` in that
  corpus), a formula deposited as ordinary `<italic>`/`<sub>`/`<sup>` markup
  (71 of the 141 encoding-less display formulas in an 880-article local
  draw), and a MathML deposit bound to some prefix other than `mml`, which
  therefore keeps exactly its old behaviour instead of depending on a literal
  prefix match the way #128 does.

  **The LaTeX is a whole document, not an expression**, which is why the fix
  is not a merge. 99.9% of 4,422 sampled deposits in that package are
  `\documentclass[12pt]{minimal}` … `\begin{document}` …, so merging the
  element's text raw would inject some 300 characters of `\usepackage` lines
  per formula — worse than the drop it replaces. Every one of the 7,769 sampled
  *document-wrapped* deposits carries exactly one
  `\begin{document}`/`\end{document}` pair, and
  so do 147 of 147 in two articles fetched live from Europe PMC, the rendition
  bmlib is actually fed. 96.0% of the bodies already carry `$$…$$` and 3.7%
  `$…$`, so the depositor's own delimiters are kept and a pair is added only
  where there is none.

  **A live corruption went with it**, and no buffer rule reaches it: a table
  cell collects its text in `characters()`, not from a buffer, so the LaTeX
  document was pasted into the rendered table verbatim — 24,476 `<tex-math>`
  in 856 of that package's 97,909 articles sit inside a `<td>` or a `<th>`.
  The cell now takes the same one rendition the prose does.

  Two routing rules, both measured. A `<disp-formula>` inside a `<p>` is
  **merged into that paragraph** — 116,623 of the package's 150,598 (77.4%)
  and 201 of the local draw's 654 sit there, and emitted as a paragraph of its
  own each would land *ahead* of the paragraph it interrupts, the enclosing
  `<p>` not having closed yet. One deposited as a block child stands as its
  own paragraph, routed exactly as a `<p>` is, prefixed by its `<label>`
  (1,459 of the corpus's 1,915 display formulas carry one). And the number is
  printed **only** where the equation stands apart: merged into a sentence a
  bare number is not read as a number, which over the local corpus gave
  `'as shown in eqn (2):2 τ = kn'` — a coefficient the deposit does not
  contain — and, for consecutive equations,
  `'NH3 + H2O → NH4+ + OH−2 Al3+ + 3OH− → Al(OH)33 Al(OH)3'`. A corruption is
  worse than a blank (#116, #162).

  A formula holding nothing renders as nothing: 140 of the corpus's display
  formulas hold nothing but a `<graphic>` once a `<label>` is set aside — the
  population the counter actually measures, which does not require a label and
  which at least 12 of the 140 do not carry — and no text-taking rule recovers
  those. Emitting the label alone would be #162's defect, a number standing
  for content that is not there. An inline formula keeps the spacing the
  deposit gave it, the module's own `_text_with_formatting` rule (a run's edge
  whitespace is re-emitted outside its markers); a merged display formula gets
  one space either side, because a block deposit has no spacing of its own to
  keep and welds without it.

  **Moves stored values**, measured by diffing parsed output against `main`
  rather than reasoned from the call graph — and the first statement of it
  counted only what its metric could see. "433 paragraphs gained, none lost,
  abstracts/tables/citations zero" was of an 880-article draw nobody can
  re-take, and *gained/lost* is structurally blind to a paragraph that changed
  in place, which is the commoner effect. Re-measured over the 880 articles of
  Europe PMC's named OA package `PMC10030002_PMC10040000.xml.gz`: prose moves
  in **34** articles, abstracts in **3**, the `html_content` that
  `FullTextService` caches in **12**, and figure and table captions in **17**
  and **5** — captions being a public field the earlier statement named
  nowhere. Paragraphs: 1 gained, **0 lost**, **159 changed in place**. Tables
  moving is the point rather than a surprise, each of those 12 being the LaTeX
  preamble leaving a rendered cell; zero there was never consistent with the
  24,476 `<tex-math>` in a `<td>`/`<th>` cited two paragraphs above.

  `formula_stack` joins `_parse_audit`'s net, which demanded it:
  `TestTheAuditNetIsComplete` failed on the new stack before a line of the
  audit was written. `scripts/sample_jats_exhibits.py` gains a counter
  generation for the three populations the *fix* rests on — where a
  `<disp-formula>` is deposited, which encoding a both-encoding formula
  deposits first, and what a `<tex-math>` actually holds — so the next redraw
  re-derives them rather than leaving them in a throwaway script. Those five
  counters are **not** in either committed corpus yet, so the package figures
  above stay non-re-derivable until the next redraw, and `print_report` prints
  `NOT MEASURED` for that section against the corpora as they stand.

  **Six defects found reviewing the above, three of which moved stored
  values.** Each is a rule the docstrings stated and no fixture exercised.

  - *An equation number in a table cell was discarded.* A formula in a cell is
    never "standalone", so the label was read and never printed, while
    `characters()` had stopped delivering it — a regression against `main`. A
    cell is a slot, not a sentence: all 40 labelled display formulas measured
    in a cell (8 of 97,909 articles) sit in a cell whose whole content is the
    number and the equation, PMC12164272's Table 2 being a reaction-number
    column the prose cross-references.
  - *An inline formula emitted display delimiters.* 98.6% of 20,251 inline
    `<tex-math>` bodies carry `$$…$$`, which is the `minimal`-documentclass
    converter's artifact and not a claim about context — so `'×'` rendered as
    `'$$\times$$'` in a figure caption. A display pair on an inline formula is
    now re-spelled `$…$`; the rule is one-directional, and a body of several
    delimited runs (`$a$ + $b$`) is left alone.
  - *An empty `<tex-math>` suppressed the encoding beside it.* The list was
    tested for presence rather than for a rendition, so `'Before Vmax after.'`
    became `'Before after.'`.
  - *Several `<tex-math>` printed the expression twice*, the outcome the design
    exists to prevent. The first that renders now wins.
  - *A deposit carrying `\begin{document}` and no `\end{document}`* fell
    through to the bare-expression path and delimited its own preamble — both
    failures this rule prevents, in one string.
  - *A rendered formula could reach no section, caption or cell and be dropped
    in silence.* Now counted and reported once per article at WARNING
    (`formulas_dropped`); routing it is #177. 192 in 23 of 97,909 articles.

  Filed rather than fixed: **#178**, whether LaTeX should win for a
  *both-encoding inline* formula at all, where it replaces prose that was
  already correct in 20,046 formulas against the 205 it recovers.

- **`JATSTableInfo.graphic_url`'s cited populations are the committed ones**
  (found while fixing #147). The docstring still quoted the pre-#138 draw —
  600 articles, 755 tables, 11 image-only "all in the back-filled window" and
  5 carrying both — where the redrawn corpora hold 1,997 articles and 2,448
  `<table-wrap>`, of which **8** are image-only and **84** carry both, every
  one in the recent window. It had come to say the opposite of the evidence in
  both directions: the back-filled window holds no `<table-wrap>` at all, and
  "both" is the commoner rendition. PR #163 reconciled `jats_parser.py`,
  `CLAUDE.md`, `ROADMAP.md`, `CHANGELOG.md` and `docs/manual/` and did not
  walk this file; the mechanised check asserts the corpus against literals in
  the test, so it cannot catch prose drifting away from it.

- **No number is invented for an exhibit the publisher did not number** (#162,
  and the reading of #138's corpus that filed it). `to_html()` rendered
  `fig.label or f"Figure {i + 1}"` and `tbl.label or f"Table {i + 1}"`, so an
  exhibit deposited without a `<label>` was given one. That is #116's own
  symptom — a swallowed label is not a blank, it is an invented value —
  reached from the other side, and worse than a blank for #116's own reason:
  the invented number is the *index*, so it does not merely add a number but
  **collides with a real one**. A paper whose first figure is an unnumbered
  schematic rendered two exhibits as `Figure 1`.

  **Measured, and derivable from two first-generation counters of the
  committed recent corpus**: 7,058 exhibits carry 6,937 direct-child `<label>`
  elements, so **121 exhibits in 83 of 997 articles (1.7% and 8.3%)** were
  given a number the deposit does not carry. The redrawn back-filled window
  measures 0 of 627. Both kinds are reached — at least 7 of the 121 are a
  `<fig>` and at least 11 a `<table-wrap>`, from the articles whose rows hold
  none of the other kind. **Moves stored values**: the heading, the `<img>`
  `alt` and, where the deposit carries neither label nor caption, the
  `<figcaption>` element itself all change in the HTML `FullTextService`
  caches, for 83 of every 997 recent articles. The anchor id keeps its
  `fig{i + 1}` fallback — that is a link target this renderer owns, never a
  claim about the document — and `alt` falls back to the caption, which is
  text the deposit does carry, and then to the empty string.

  **The issue as filed said something else, and the corpus refutes it.** It
  reported the `<label>` direct-child premise **violated** — 6,937 direct
  against 6,944 "carrying one anywhere" — and leaned toward a bounded
  descendant search as the remedy. `exhibits_with_descendant_label` counts an
  exhibit holding *any* `<label>` anywhere in its subtree, so that difference
  is the set such a fallback would **fire** on, not the set carrying its own
  label indirectly; reading it as the premise is *a count is of what you
  looked for* one more time, inside the instrument built to check it. Fetched
  from Europe PMC (2026-09-02), all seven of the named exhibits are a
  `<table-wrap>` carrying no `<label>` **and no `<caption>`**, and every label
  below them is a `<table-wrap-foot><fn>` marker (`*`, `**`, the empty string)
  or a `<list-item>` bullet inside a cell (`1.`, `-`, `•`) — the two
  containers #116 was about. A descendant search would have corrupted **7 of
  7**. Four are deposited under ids their publisher reserves for an unnumbered
  table (`array1`, `array2`, `utbl0001`), so the absent label is the deposit's
  intent rather than an omission. The premise is therefore neither refuted nor
  confirmed by the corpus: deciding it needs a rule for which descendant label
  would have been the exhibit's own, and that is the rule under test.

  The instrument says so now rather than printing a verdict it cannot
  support — and only the half it cannot. `print_report` prints the exhibits
  with no label of their own and, separately, how many of those hold a label
  below, in place of `PREMISE VIOLATED`. But `direct` is a subset of
  `descendant` by construction, so a zero difference is a sound one-directional
  all-clear, and removing it along with the over-claim left the report with no
  content-level line that changes between draws. It is kept, phrased as what
  was measured rather than as a verdict, in both the `<label>` and `<caption>`
  sections — the latter's equality (6,938 / 6,938 recent) being the measured
  result that certifies #123's premise, not the coincidence an earlier draft
  called it. The claim is corrected in `jats_parser.py`, `CLAUDE.md`,
  `ROADMAP.md`, the sampler's module docstring and here.

  The all-clear needed a second guard of its own, which is the same error one
  step further out: a draw carrying no `<label>` — or no `<caption>` — anywhere
  satisfies the zero test vacuously, and the back-filled window does exactly
  that on `<caption>` (0 of 627). Both sections now distinguish "no exhibit
  holds one below" from "this draw carries none at all", the latter worded
  `NO POPULATION HERE` rather than borrowing `NOT MEASURED`, which is reserved
  for a row generation predating a counter.

  Two consequences are filed rather than fixed: the cached HTML this moves has
  no version stamp to invalidate it (#172), and a figure's `alt` now duplicates
  its own `<figcaption>` verbatim (#173).

- **Six ways the exhibit sampler reported more than it measured** (#165-#170,
  from the review of PR #163). Each is a case of the instrument being trusted
  past what it had established, which is the class this whole branch exists to
  remove; each is pinned by a test that was mutation-verified to fail without
  the fix. No committed figure moves — every one of these was reachable rather
  than triggered, and the two corpora carry **0** sentinels between them.

  *Three path guards failed open* (#165). `_is_package_path` tested the gzip
  magic bytes alone, so a `.tar.gz` that is a gzipped non-tar passed
  `_validate_args`, reached `package_candidates`, and raised `PackageError`
  there — uncaught anywhere in the module, and after the journal header had
  been written. `iter_package_articles` globbed `*.xml` one level deep for a
  directory while walking tar members at any depth, so one artifact unpacked
  and packed yields different candidate sets and so a different `draw()` under
  the same `(packages, window, target, seed)` — the reproducibility claim
  itself, resting on an unstated premise that the real packages are flat. And
  both `DEFAULT_OUTPUT` guards used raw `PurePath` equality, so
  `-o "$PWD/tests/data/jats_exhibits.json"` with the back-filled package
  **overwrote the committed recent corpus at exit 0**; no journal is committed,
  so on a fresh clone `_journal_disagreement` cannot catch that either.
  `_names_default_corpus` resolves both sides, the rule `_package_location`
  already applies for exactly this reason.

  *A well-formed non-JATS body was measured as an article* (#166).
  `measure_article` read `ET.fromstring` succeeding as "this is the article",
  so an HTML error page served at HTTP 200 by a proxy or CDN produced a valid
  row with every counter at zero — added, journalled, and entering every
  denominator. On `--compare-europepmc` an outage was counted as a *rendition
  disagreement*, which is the population `jats_exhibits.rendition.json` is
  committed as evidence for. The corpora legitimately hold all-zero rows, so
  nothing downstream can tell the two apart afterwards. A root-element test on
  the local name, so a namespaced deposit is still accepted.

  *A permanent failure was filed as a transient one* (#167).
  `compare_renditions` used falsiness where `_measure_and_journal` uses
  `is None` — with a nine-line comment arguing why — so a served body that
  arrived whole and would not parse was recorded as `europepmc_unavailable`,
  telling a reader to re-run for an article no re-run recovers. A third cause,
  `served_unparseable`, and the same falsiness corrected in `main`'s live
  branch.

  *The `NOT_MEASURED` sentinel escaped into the canonical corpus* (#168).
  `print_report` printed `NOT MEASURED` for a counter generation the rows
  predate and returned `True` regardless, so that corpus reached the canonical
  `-o` path — not `*.unreportable.json` — at exit 0, with `-1` inline and no
  header marker. Beside it, `articles_where` used truthiness, and `-1` is
  truthy, so a row that measured *nothing* counted as an article that carries
  the thing, while `sum_of` subtracted it: two cited numbers moving in
  opposite directions, neither self-cancelling and neither looking like a
  sentinel. `measured` also raised `TypeError` on all eleven `Counter` fields.
  Now `_unmeasured_generations` makes the return value mean what the docstring
  says and names the gap in the corpus header, `_as_count` makes both
  accessors total, and `TestEveryCounterIsInAGeneration` walks the dataclass in
  both directions — the `TestTheAuditNetIsComplete` precedent, applied where
  the rule had lived in prose.

  *The corpus held rows its own header did not explain* (#169). Every
  journalled row was written under this run's `window`, and `target` is
  deliberately outside the draw identity so a top-up resumes — so `--target
  300` over a journal of 1,000 wrote `"target": 300` above 1,000 rows, and a
  reader following this module's own recipe got 300 identifiers against a file
  holding 1,000. Growing was safe only by accident: `random.sample` is
  prefix-nested at the committed pool size and not at 2,000. Rows outside the
  draw now leave the corpus and stay in the journal, so nothing measured is
  lost and the top-up workflow is undisturbed. `Totals.articles` is derived
  from `len(rows)`, the reconcile being exactly the operation that moved one
  and not the other.

  *A short hold overwrote the rendition artifact* (#170).
  `_comparison_reportable` guards the served side against `held` and nothing
  guarded `held` against `requested`, so a run holding 12 of 300 wrote
  `compared: 12` to the canonical name at exit 0 — the headline this repo
  quotes off that file silently becoming a 12-article claim. The comparison is
  still computed and kept; only the name is refused.

  Two more, neither a defect today. An **undated article** is now named on
  stderr rather than dropped from the candidate pool in silence — the shape the
  `_YEAR_RE` fix took, whose population measures **0 of 220,485** across both
  packages, so this is a net for the next cause rather than a live one. And
  `article_year`'s **whole-document scope** — the one thing in this branch not
  scoped to what the parser routes, so a `<sub-article>`'s own `<pub-date>`
  decides the parent's window under `min` — is now stated rather than
  accidental, and measured at 0 of 3,385 region-carrying articles.

  Test gaps closed alongside them, each mutation-verified: the lazy
  `<pub-date>` regex that produced the first draw's articles "published in
  1861" had a regression test whose fixture could not distinguish the defect;
  `_fetch` was 100% unexercised, including its non-200 guard; `fullTextXML`
  was unpinned at all three call sites, so the wrong Europe PMC resource would
  have produced a full corpus of all-zero rows; no test drove a refusal through
  `main`, so `if refusal is not None:` → `if False:` survived; `nested_tables`
  had never been shown able to fire, making the cited "0 nested `<table-wrap>`"
  tautological; and `_looks_archival`'s `mime-subtype` branch never returned
  `True` in any test, so half of "archival by either test" was unexercised.

- **A reviewer's disclosure answered for the article** (#119).
  `TransparencyAnalyzer` never consumes `JATSParser` output: it fetches
  `fullTextXML` itself and scans the raw string, so every `<sub-article>` and
  `<response>` region — a peer-review round, an author response, a translated
  full text, a meeting abstract, Europe PMC's injected `associated-data` block
  — was read as the article's own text. Reviewers write in exactly the
  vocabulary these scans hunt for: a round's "the reviewers declare no
  competing interests" became *this paper's* COI disclosure, its data statement
  *this paper's* data-availability level, and an "employee of" line an industry
  tie the paper never disclosed. `_fetch_europepmc_fulltext()` now removes
  those regions before returning, which is the one door the full text enters
  through, so the tagged-COI match, the cue-phrase scan, the data-availability
  patterns and the industry-COI extraction all read a string that has to be the
  article's.

  The two-element set and its completeness argument are `jats_parser`'s — of
  JATS's ~295 elements exactly three admit `<front>`/`<front-stub>` and
  `<body>`, the third being `<article>`, and the disjunction is what makes the
  count three, `<response>` admitting `<front-stub>` only — **restated rather
  than imported**, so `bmlib.transparency`
  depends on nothing in `bmlib.fulltext` — a tuple rather than the parser's
  frozenset, because it is joined into a regex alternation and needs a
  deterministic order, and `TestTheRestatedSetMatchesTheParsers` is what keeps
  the two in step, a rule enforced by prose not being enforced. It is a
  **depth**, not a flag,
  because JATS nests these and an inner end tag would otherwise re-admit the
  rest of the outer round as article prose. And because a literal `<` can only
  open markup in well-formed XML, a comment, a CDATA section, a processing
  instruction and the DOCTYPE internal subset are the *complete* set of places
  the characters `<sub-article` can appear without being a start tag; all four
  are lexed as tokens, which is what makes the scan exact rather than a list of
  hazards someone thought of. (The converse does not hold for `>`, legal
  unescaped in an attribute value and a system literal, nor for `]` in an
  entity's replacement text, so the tag and doctype branches step over quoted
  literals rather than scanning to the first `>`.) An **unclosed region returns
  nothing at all** and the analysis falls back to the abstract, with one
  `WARNING`: scanning the tail is the defect itself, and dropping it silently
  manufactures "No COI disclosure found in full text", which — absent a PubMed
  `<CoiStatement>` — is the finding that triggers the missing-COI HIGH-risk
  rule. An unmatched *end* tag **at depth 0** is not an imbalance in that sense
  — no nested prose reaches the scans through one — so it costs the article
  nothing; one *inside* a region names an element that did not open it, so
  since issue #160 it closes nothing and the region is refused like any other.
  Only a document expat would reject can carry either.
  A document that is **entirely** nested articles WARNs too, rather than
  returning the empty string the caller would read as "nothing was served".
  The element names are matched with a negative lookahead rather than `\b` —
  `-`, `.` and `:` are all legal in an XML name and all word boundaries, so
  `<response-note>` and `<sub-article-x>` matched and stripped prose no JATS
  element owns — and interpolated through `re.escape`. The two groups the loop
  reads are **named**: positional ones made the "is this a tag?" test a
  property of the pattern's shape, so a group added to any earlier branch would
  have made a comment look like a start tag with nothing failing. And the strip
  runs *outside* the `try` wrapping the HTTP call: it is bmlib's own
  computation, so anything it raises is a bmlib defect, and inside that handler
  it would have been logged at DEBUG as "fetch failed" and reported to the
  caller as "EuropePMC served nothing".

  **Stored transparency values are not comparable across this change** for a
  paper whose Europe PMC full text carries a nested article. Measured over
  PMC's `oa_comm` baseline package `PMC012xxxxxx` (2025-06-26, 97,909
  open-access articles): 3,382 (3.45%) carry a region this removes — 3,377 a
  `<sub-article>`, and 5 more a top-level `<response response-type="reply">`
  with no `<sub-article>` at all — and 602 of those, 0.61% of the corpus, have
  at least one scan output move once the regions go: 499 the data-availability
  level, 125 the COI cue phrase (4 of them flipping the stored
  `coi_disclosed`, the tagged section usually still firing), 6 the industry-COI
  signal — `industry_funding` and `industry_confidence`, not only the indicator
  string — and 1 the tagged section itself. None of the five `<response>`
  articles is among the 602, so that element is **rare rather than absent**.
  Nesting is exercised rather than defensive: 98 of the 3,382 carriers nest.
  Two paths measure empty — none of the 97,909 leaves a region open, and none
  is emptied by the removal (all 3,389 carriers keep their `<body>`, the least
  retaining 32.2% of its bytes). The lexer's four skip tokens have no measured
  population on the module's own input: the comment token fires on 3 *archive*
  deposits, Springer commenting out an `<authorqueries>` block whose `<aq>`
  children carry `<response>` elements, but Europe PMC's `fullTextXML` serves
  those same three with no comments at all.

- **A `<ref>` carrying several citation elements lost all but the last, and
  welded their authors into one byline** (#149). JATS admits several citation
  elements in one `<ref>`, and both close arms assigned
  `JATSReferenceInfo.citation` unconditionally, so every part but the last was
  discarded. The structured fields did the opposite — scalars were last-wins
  while `authors` *accumulated* — so one reference reported 40 authors and
  rendered `"A. Ricci, J. S. K. Clark, et al."`, two people from two different
  papers presented as one paper's byline.

  **Measured before the rule was picked**: 216 such references in 21 of 880
  local PMC articles, and **not one uses `<citation-alternatives>`** — every
  case is bare siblings, so this is never "the same reference deposited
  twice". Two shapes, both a single bibliography entry as printed:

  - **149 with each part labelled** — RSC's `(a)`/`(b)`/`(c)`: several distinct
    works under one bibliography number;
  - **61 unlabelled** — one reference *split*, its tail (a URL, an
    `[Online]. Available:` note) deposited as a second element.

  The second shape is what rules out emitting one `JATSReferenceInfo` per
  part: it would split a single work into a work plus a bare URL. So a `<ref>`
  remains one reference, `references` keeps its length, and:

  **The parts are joined with nothing between them**, because that is what the
  deposit holds — the character data between consecutive citation elements is
  empty in **586 of 586** occurrences. Each part's *raw* text is kept and the
  whole normalised once at `</ref>`, the module's "strip once, at the outermost
  call" rule, which preserves the space in front of `(b)` while not inventing
  one in front of `, [Online]`.

  **The structured fields come from the first part.** Every field arm is gated
  on `in_ref_citation`, so leaving it unset for the later parts is the whole of
  first-wins. For a split reference the first part *is* the work; for a
  multi-part one it is work `(a)`, and `citation` still carries all of them.
  Nothing is discarded — bmlib simply stops assembling one reference out of
  several different works. 86 references drew fields from more than one part.

  **And a part's marker is no longer the reference's number.** The `<label>`
  arm's reference branch was gated on the ambient `in_ref` flag — the very
  routing #116 established is wrong, missing on this one branch — so RSC's
  `(a)`/`(b)` overwrote the reference's own label, last one winning. It is a
  parent test now, like the `<fig>` and `<table-wrap>` branches beside it.
  Measured: 158 references in 14 articles, and **nought** where a real
  reference label was overwritten, so the entire population was a number the
  publisher never wrote on a reference that has none — #116's own symptom,
  an invented value rather than a blank. The markers are not lost; they sit in
  `citation`, where the deposit puts them.

  Found in the review of PR #148, and settled with a measurement rather than a
  preference: `<citation-alternatives>` at 0 of 216 is what killed the
  one-reference-per-part option, and the empty separator at 586 of 586 is what
  chose the join.

- **A `<mixed-citation>`'s rendered string lost every non-inline child**
  (#146). `JATSReferenceInfo.citation` is built from the `<mixed-citation>`
  text buffer, and a child that accumulates a buffer of its own without
  merging it back has its text *taken and not returned*. `<person-group>`,
  `<article-title>`, `<source>`, `<year>`, `<volume>`, `<issue>`, `<fpage>`,
  `<lpage>` and `<pub-id>` are all in that state — which is the whole of a
  standard NLM deposit — so the string bmlib rendered was whatever direct
  character data was left over: the punctuation between the children.

  ```
  deposit  : Smith, J, Doe, A. An observed effect. J Med. 2020;10(2):100-109. doi: 10.1/xyz.
  citation : '. . . ;():-. doi: .'      # before
  citation : 'Smith, J, Doe, A. An observed effect. J Med. 2020;10(2):100-109. doi: 10.1/xyz.'
  ```

  A `<mixed-citation>` is JATS's *mixed content* citation — the marked-up
  parts with the depositor's own punctuation between them, deposited as they
  typeset it — so every descendant's text is the citation's too, and `citation`
  now holds that whole string in document order.

  **The rule is a property of the context, not of the element.** PR #141 fixed
  this same shape for `<collab>` and `<string-name>` by adding them to
  `_INLINE_ELEMENTS`, which was right there because those two carry a name
  wherever they appear. It cannot serve here: an `<article-title>` in
  `<article-meta>` is the *article's* own title, and merging it unconditionally
  would append it to whatever buffer happened to be open. So the merge is
  conditioned on a `<mixed-citation>` being open above the element — an
  *ancestor* test rather than the parent test the module usually makes
  (`<label>`, `<caption>`, `<article-id>`), because mixed content is inherited
  down the whole subtree: a `<surname>` sits inside `<name>` inside
  `<person-group>`, and each merge composes into the one above.

  **`<element-citation>` is deliberately excluded, and leaves `citation`
  empty.** That content model is element-only, so the depositor authored no
  string and the whitespace between children is insignificant; concatenating
  them yields a run-together word or the depositor's indentation as a
  separator. Assembling a reference for display is a citation-style decision,
  and `formatted_citation` is where this library makes it.

  Excluding it from the *merge* turned out to be necessary and not sufficient,
  which the review of this PR established. A child bmlib does not accumulate
  never withheld a buffer to begin with — its characters go straight to
  whatever is open — so a routine book deposit carrying `<edition>`,
  `<publisher-loc>` and `<publisher-name>` produced `'3rd edAmsterdamElsevier'`:
  precisely the run-together word the exclusion exists to avoid, and the
  opposite of the empty string it was documented to leave. So the close arm
  writes `citation` for `<mixed-citation>` **only**. That also settles a `<ref>`
  carrying both spellings — legal as bare siblings and inside
  `<citation-alternatives>` — where the unconditional write was
  last-writer-wins and an `<element-citation>` deposited second wiped the
  string the publisher did typeset. Several `<mixed-citation>` in one `<ref>`
  was left as a modelling decision rather than a defect fix at this point in
  the work, and is the entry above — settled in the same PR by measuring the
  population.

  **What moves for a caller, measured rather than reasoned.** The first
  account of this was wrong in the direction that matters — it said every
  structured field was already correct and only the fallback rendering could
  move. Diffing this branch against `main` over 880 local PMC articles /
  20,770 references gives:

  | | references | articles |
  |---|---|---|
  | `citation` rebuilt from the merge | 3,541 | — |
  | `citation` emptied (element-only leak removed) | 958 | 84 |
  | `citation` changed, total | 4,499 (21.7%) | 191 |
  | `authors` changed | 502 (2.4%) | 14 |
  | rendered HTML changed | 576 (2.77%) | 23 |

  `authors` is a structured field and it moves, because the `<surname>` and
  `<given-names>` arms are gated on `in_ref_person_group`: a cited
  `<string-name>` deposited outside a `<person-group>` — Wiley's house style —
  had no arm fire at all, so the merge is the only route by which the name is
  collected. On `main` those references held `[]`, or entries like
  `[',', ',', ',']` and `[', Jr.']`; they now hold names. So a downstream
  holding cached full text should re-fetch for `authors` as well as for
  `citation`.

  That path needed one repair of its own before it was safe: the `<collab>`
  and `<string-name>` reference arms append the element's buffer directly,
  end-stripped only, so a name the publisher wrapped across lines arrived as
  the literal `'J.\nTan'` — a line break mid-name, in a public list and in the
  cached HTML. Both arms normalise now, as every other author on that list
  already did via `finish_current_author()`.

  Found in the review of PR #141. Walking the other paths the merge rule
  reaches turned up two more things. A cross-reference to a figure or table is
  *replaced* by a `[text](#rid)` link rather than merged, and nothing pinned
  that: dropping the suppression passed the whole suite while emitting
  `Figure 1[Figure 1](#f1)` into body prose. It has tests now. And the same
  taken-and-not-returned shape lost a `<tex-math>` formula from the prose
  around it and a `<disp-formula>` from the article outright — filed as #147,
  since delimiting LaTeX in prose is a decision rather than one more member of
  a set. **#147 is fixed in this same unreleased window, and the citation path
  is not the exception this entry used to name**: `_FORMULA_PARTS` is
  subtracted from the merge after the ancestor test, so a `<tex-math>` in a
  `<mixed-citation>` is rendered by the formula arm like any other — one
  rendition, delimited, no preamble. The 0 of 10,671 `<mixed-citation>` across
  227 articles and 0 in the local corpus sizes an unexercised path, which is
  all it ever sized.

- **A contributor whose name arrived undivided was dropped** (#120, #140).
  JATS names a contributor with `(name | string-name | collab | …)` and bmlib
  read only the first: `_AuthorBuilder.build()` refused anything without a
  `<surname>` and the call site dropped it without a word. A `<collab>`
  consortium author — *"the INHERIT Trial Group"*, *"NIH-ManNAc Study Team"* —
  therefore vanished from **34 of the 1,025 open-access articles drawn in the
  PR #118 review (3.3%)** — a count of `<contrib>` elements carrying no
  `<surname>`, which is a set both undivided spellings share, so it is a rate
  for neither of them alone — and an
  article naming every contributor with `<string-name>` parsed to **no authors
  at all**. Each came back as a well-formed shorter list, which reads as "this
  article credits nobody" rather than as a parser that looked in the wrong
  place.

  Both are now collected, verbatim, each in a field of its own —
  `JATSAuthorInfo.collab` and `JATSAuthorInfo.string_name`. Verbatim because
  splitting *"Ahmed Al-Rashid"* into a surname and given names is a decision
  about particles, multi-word surnames and name order, assumed rather than
  measured and undetectable by the caller once stored; and out of `surname`
  because that field is sorted and de-duplicated on, where an organisation is
  indistinguishable from a person. `full_name` prefers a structured name over
  both, since a `<contrib>` carrying a `<name>` *and* a `<collab>` is *"Smith,
  on behalf of the Y Group"*.

  **This moves what a corpus holds.** Those authors now appear in
  `JATSArticle.authors` and in the `<p class="authors">` line of the HTML
  `FullTextService` caches, so stored full text is not comparable across the
  upgrade. Both spellings now also reach `JATSReferenceInfo.authors` when
  cited, gated on the whole citation rather than on `<person-group>` — JATS
  admits either as a direct child of `<mixed-citation>`. **A contributor may
  now carry an empty `surname`**, where before a collaboration produced no
  entry at all, so code reading it unconditionally should read `full_name` or
  branch on `collab` / `string_name`.

  Four things the extraction needed beyond the two fields, three of them
  shapes this module has been caught by before. **`<contrib>` is a stack**,
  with `in_contrib` and `current_author` derived from it: a `<collab>` may
  carry a `<contrib-group>` of the collaboration's own members, so a
  `<contrib>` opens inside another, and held as one slot each member overwrote
  the consortium's builder while its close cleared the flag — #115 one element
  family over. A *non-author* `<contrib>` pushes a `None` frame, because
  skipping the push lets an editor's end tag pop the author's own, and reading
  the nearest builder instead of the top of the stack writes that editor's
  surname into the consortium; one fixture kills both, and both were live
  mutants. **A contributor is listed where its `<contrib>` opened**, the
  exhibits' reserve-and-fill, or a consortium is listed behind the members it
  encloses — and the reservation is *given back* where the `<contrib>` names
  nobody, so an unfilled slot keeps meaning "never closed" and cannot make the
  audit ERROR on the well-formed `<anonymous/>`. **`<string-name>` accumulates
  a text buffer and merges it back**: accumulating so its close reads its own
  text rather than the ancestor's, inline so a `<mixed-citation>` printing a
  bare one keeps that author in the citation string it renders. Its own text
  fills the field only when no structured name arrived, since JATS lets
  `<string-name>` carry `<surname>` and `<given-names>` children and the
  buffer then holds only the punctuation between them — and testing `surname`
  alone short-circuits, so the guard reads `given_names` too. The merge is
  **refused while any `<contrib>` is open**: the nearest accumulating ancestor
  of a roster member is the enclosing `<collab>`, so an unconditional merge
  appended every member to the consortium's own name. `<collab>` joined
  `<string-name>` in `_INLINE_ELEMENTS` at the same time, having had the same
  defect all along — it was accumulating and not inline, so a consortium-
  authored reference lost its author from the rendered citation string.

  On the reference side the divided shape needs a **flush** rather than a
  refusal. Appending the element's own buffer put a bare `","` in
  `references[].authors` *ahead* of the name it belongs to, and rendered it
  into the reference list; and since only `</name>` and `</person-group>`
  finish a pending cited author — neither of which closes between two adjacent
  `<string-name>` — the first of two divided siblings collapsed onto the
  second, which was a silent loss of a cited author predating this work.

  The end-of-parse audit gains `open_contribs` and `unfilled_author_slots`,
  each naming what its imbalance costs — `TestTheAuditNetIsComplete` forced the
  accounting *decision* the moment the stack existed (its exclusion sets are
  name lists, so it can demand that someone choose and not that a field
  appear), which is #134's mechanism working as
  intended. A `<contrib>` from which no name could be read is counted and
  reported **once per article at WARNING** from `_audit_parse` rather than
  dropped in silence, which is what kept both spellings invisible for as long
  as they were — the level and granularity `rejected_spans` settled for the
  same reasons (#129), and emitted at end of parse so it can name the article.
  It reports that *bmlib read no name*, never that the document carried none:
  `<on-behalf-of>` is a fourth spelling, JATS-legal and still unextracted
  (#144), and an article naming its only contributor that way reached the
  **quiet** branch of the zero-author detector until that spelling was added to
  `front_contributor_name_count`. `JATSAuthorInfo.is_named` now defines "did
  any spelling arrive?" on the public type — deliberately not a raising
  `__post_init__`, which would be #129 exactly.

  `JATSAuthorInfo.affiliations` is marked **reserved**: it is public,
  documented, and has never been populated, since the parser has no `<aff>`
  handler (#145).

  **The rule is spec-driven, and the population is not measured here.** JATS
  says the name is undivided; refusing to split it is the same "measured, not
  assumed" rule the rest of this module runs on, and no rate changes it.
  `scripts/sample_jats_exhibits.py` gained the counters that answer how much
  of a corpus each spelling reaches (section 11: the spelling vocabulary,
  nested `<contrib>`, `<collab>` rosters, and articles naming every
  contributor undivided), and **the #138 redraw has now run them**, scoped so
  a peer-review `<sub-article>`'s reviewers no longer inflate a count the
  parser never sees. Across 12,659 `<contrib>` in the two committed corpora:
  `<collab>` names 14 contributors (all in the recent window:
  0.18% [0.11-0.30] of *that* window's 7,798)
  and **`<string-name>` none at all** — 0 of 12,659, upper
  bound 0.03%, which is a measured absence rather than an omission, the
  vocabulary being open. **No** `<contrib>` nests inside another, **no**
  `<collab>` carries a roster, and 2 of 997 recent articles name every
  contributor undivided. The first two were 20 and 1 in the draw this one
  replaced, and `<on-behalf-of>` 1 against 0 here — populations this window
  does not reach rather than ones it refutes. So the rules stand on the spec, as they always did, and the two
  spellings now have populations of very different sizes rather than none.
  The 3.3% above is still #120's own figure, from the PR #118 review rather
  than from a committed corpus, and it counted `<contrib>` elements carrying
  no `<surname>` — a set both spellings share — so it remains a rate for
  neither of them alone and should not be quoted for either. Section 11's
  spelling vocabulary is deliberately **open**: every non-excluded child of a
  `<contrib>` is counted under its own name, because against a closed list an
  unforeseen spelling falls into `(none)` and is reported as a contributor
  naming nobody — #121's mis-certification inside the instrument built to
  detect the next #120. It is that openness which makes the `<string-name>`
  zero readable as a zero.

- **A malformed `colspan` cost the whole article** (#129). `colspan` is CDATA
  in JATS, so `colspan="two"` — or `"1.5"`, or a whitespace-only value — is
  well-formed markup, and `startElement` read it with a bare `int()`. The
  `ValueError` propagated out of the SAX callback and out of
  `JATSParser.parse()`, and every call site in `fulltext/service.py` sits
  under a tier-level `except Exception` logging at DEBUG — so one malformed
  attribute on one cell lost the entire article, and the tier chain then
  reported it as *unavailable from that source*, which is a far larger claim
  than "this table has a bad span". `_read_span()` falls back to 1 and names
  the value at DEBUG. `rowspan` needs no companion — this module never reads
  it — and a negative or zero value needs none either, since `start_cell`
  already clamps with `max(1, …)`. An empty `colspan=""` is still normalised
  ahead of the parse rather than reported: it is an absent value, not a
  malformed one, and reporting it would stop DEBUG distinguishing the values
  worth looking at.

  **Both halves of that were wrong, and review caught them before release.**

  *A refused span is not cosmetic.* The first draft justified DEBUG on the
  grounds that "a cell spanning one column instead of two is a cosmetic defect
  in one table". It is not: `_build_html_table` fixes the column count from
  the **first** row and `_pad_row` pads short rows at the **end**, so a span
  rendered as 1 instead of 2 does not blank a cell — it slides every later
  cell in that row one column left. Under headings `Group | n | Mean | SD`, a
  row the document wrote as `Mean=42, SD=7.1` renders as `n=42, Mean=7.1,
  SD=''`: wrong numbers under the right headings, with no visual tell, cached
  to disk by `FullTextService` and read downstream by an LLM as fact. Refused
  spans are now counted on the handler and reported **once per article at
  WARNING** from `_audit_parse` — once per article because a 40-cell table
  emitted 40 identical lines, and WARNING rather than ERROR because a
  publisher's deposit *can* reach this one, unlike the audit beside it, so
  raising it to ERROR would spend the "an ERROR here means bmlib is wrong"
  contract the audit depends on.

  *And the bound was on the wrong end.* `_read_span` guarded the value `int()`
  **refuses** and left the value it **accepts** unbounded, while
  `_TableBuilder.end_cell` materialises `colspan - 1` empty strings per cell.
  A 305-byte document declaring `colspan="20000000"` rendered a 320 MB
  `html_content` at ~2.1 GB peak RSS in 2.4 s — which `FullTextService` then
  wrote to its disk cache — and a larger value raises `MemoryError` out of the
  SAX callback, which is #129 verbatim: `MemoryError` is not a `_BUG_TYPES`
  member, so `_warn_swallowed_bug` never fires and the chain reports the
  article as unavailable in silence. `_MAX_COLSPAN = 1000` bounds it, matching
  the `MAX_HEADING_LEVEL` idiom already in the file; no real table is a
  thousand columns wide, so the bound costs nothing a document plausibly
  meant.

- **The audit's own net had a hole, and its ERROR channel a false positive**
  (#134, found in review of this PR).

  `implicit_body_section` — the single-slot builder holding unsectioned
  `<body>` prose, structurally identical to `current_author` and
  `current_reference`, which were both listed — was **missing from
  `_ROUTING_FLAGS`**. Stranded, the article loses that prose outright while
  `has_body` stays `True` (`body_paragraph_count` already counted it), so
  neither the model nor the audit said anything: exactly the silent loss the
  module was written to catch. It was covered only *transitively*, by
  `in_body` being cleared on the adjacent line — an accident of layout, not a
  property anything asserted. Added, and the rule that governs the list is now
  mechanised rather than stated.

  `current_article_id_type` was **set unconditionally and cleared
  conditionally**: the open sets it for every `<article-id>`, while the clear
  sat two levels inside `if parent == "article-meta" or self.in_front:`. An
  `<article-id>` outside `<article-meta>`/`<front>` — JATS-invalid, but this
  parser is deliberately lenient about invalid markup — stranded it, and the
  audit then reported a **correctly parsed** article as a bmlib defect. A
  false accusation twice over, since a stale value mis-routes nothing (the
  next open overwrites it). The clear is dedented to the branch, which is a
  parse no-op: the value is read only above that line.

- **A zero-author parse no longer certifies what it did not check** (#121,
  found in review of this PR). The detector separated "mis-routed" from
  "genuinely author-less" by counting `<surname>` in `<front>` — but JATS
  names a contributor with `(name | string-name | collab | anonymous | …)`,
  and bmlib extracts only `<name>`. So the two spellings it does not extract
  both landed in the quiet DEBUG branch and were reported as *genuinely*
  author-less: `<collab>` (#120), which loses some authors, and
  **`<string-name>` (#140, filed), which loses every one of them**. Counting
  surnames alone, an article whose entire author list was dropped read as an
  article that had none — the precise failure #121 exists to end.

  `front_surname_count` becomes `front_contributor_name_count` and counts all
  three spellings, so both shapes now take the WARNING branch. Counting is not
  parsing: extracting either remains open. And the quiet branch now reports
  its **evidence** rather than a conclusion — "its `<front>` named no
  contributor via `<surname>`, `<string-name>` or `<collab>`" instead of "the
  article appears genuinely author-less".

- **A `<title>` renamed the section it sat in, and a `<caption>` was routed by
  the wrong exhibit** (#125, #130, #123) — one defect wearing three hats.
  A `<title>` was routed by "is a section open?" and a `<caption>`'s prose by
  "is an exhibit open?", when both belong to the element that encloses them.
  The `<label>` parent test settled the same question in #116, and the
  argument carries: it needs no enumeration of the elements involved, which is
  what made this uncloseable by inspection.

  **`<sec>` is far from the only JATS element carrying a `<title>`.**
  `<fn-group>` is modelled `(label?, title?, (fn|p)+)`, and `<ref-list>`,
  `<glossary>`, `<app>`, `<boxed-text>` and every `<caption>` carry one too.
  Any of them renamed the enclosing section — leaving not a blank but a
  heading the publisher never wrote, which is why it survived so long.
  eLife's *Additional information* section holds an `<fn-group>` per
  contribution type, so PMC8754430's heading was overwritten twice and the
  last one won (#125); a `<boxed-text><caption><title>` at section level did
  the same (#130), and there the caption's `<p>` children still reach the
  section, so that half corrupts without losing anything.

  **Measured, and this half is not a small population.** Counting only a
  `<title>` that a `<sec>` was open for and that no exhibit already excluded:
  **411 titles in 104 of 997 recent articles — 10.4% [8.7-12.5]** — owned by
  a `<caption>` (387, in 94 articles), a **`<def-list>`** (12, in 12) and an
  `<fn-group>` (12, in 3). The `<def-list>` is the parent test's argument
  restated: every draw taken has turned up an owner neither issue mentions,
  the window this one replaced offering a **`<list>`**, and no enumeration
  written from #125 and #130 would have held either. #125's own `<fn-group>`
  shape is in *this* draw, where it was in neither of the two before it, and
  also reproduces on PMC8754430 — 12 titles in 3 articles is a floor for that
  shape rather than a rate. The redrawn back-filled window carries none,
  holding no `<caption>` at all.

  Both shapes were checked end to end against the real deposits, old parser
  against new. PMC8754430's back matter section reads *Author contributions*
  before and *Additional information* after; PMC12755737's reads *Analysis of
  10 Candidate Orphan Proteins Per AlphaFold Confidence Category.* before —
  a `<supplementary-material>` caption's lead — and *Supporting information*
  after.

  **`in_caption` was a stored boolean, so #123's two halves failed together.**
  A `<caption>` nested inside a figure's own was appended to the figure *and*
  its close cleared the flag, dropping the figure's caption tail after it. A
  depth counter fixes only the second: the inner legend's owner is not an
  exhibit bmlib models, so counted rather than named it still lands on the
  figure. The state is therefore a stack **of owners**. Both of that half's
  populations were **empty in every draw before the final redraw and are not
  now**: 6 `<caption>` of 8,111 recent nest inside another, and 6 inside an
  exhibit are owned by a `<supplementary-material>` rather than by the exhibit
  enclosing them. All twelve are one article — eLife's PMC12143881, which also
  carries every nested `<fig>` in the window — depositing its figure
  supplements as captioned `<supplementary-material>` inside the `<fig>` they
  belong to. That is the shape earlier comments asserted and no draw could
  find, so both halves are exercised by a committed corpus rather than only
  argued for, and as one publisher's house style rather than as a rate. (The
  seven-article corpus in the sibling Swift repository deposits its supplements
  as nested `<fig>` instead, so eLife uses both shapes.) The premise
  the rule rests on measures **full** — 6,938 of 6,938 exhibits carry a
  direct-child `<caption>` — so the parent can never come up empty where the
  old rule found something, and that is a measured result rather than a
  symmetry with the `<label>` premise, which the same redraw broke. The
  back-filled window contributes to neither count, holding **0 `<caption>`**:
  its zeroes are an absent denominator.

  `_innermost_exhibit()` and `_ExhibitFrame.open_seq` go with it: their only
  caller was caption routing, and naming the owner is exact where "the
  innermost exhibit open anywhere above" was merely usually right.

  **The exhibit test the parent rule replaced on the section branch stays on
  the abstract branch.** JATS admits a `<fig>` and a `<table-wrap>` inside an
  `<abstract>` — a graphical abstract — and the `if in_figure or
  in_table_wrap:` that used to open the whole `<title>` arm swallowed every
  title inside one. Routing by parent replaced that arm, so without an
  explicit guard a `<table-wrap-foot><fn-group><title>` in an abstract flushes
  the pending abstract section and installs itself as the next heading,
  splitting the abstract and re-attributing the prose after it: #125 one
  branch over, and the worse half of it, since `abstract_sections` is rendered
  into the HTML `FullTextService` caches while `body_sections` reaches no
  bmlib path at all. Caught in review of this change, before release. The
  population **measured empty** — 44 exhibits inside an `<abstract>`, none
  carrying a `<title>` — but that was an ad-hoc walk over the two 300-article
  draws #138 has since replaced, and `scripts/sample_jats_exhibits.py` carries
  no counter for it, so the 44 is **not re-derivable from the repo** and the
  next reader must re-measure rather than trust it. The guard is kept for the
  reason the `<alternatives>` archival tiers are: an empty population is not
  an impossible one, and what it prevents is silent and, through the cache,
  permanent.

  **Behaviour change for a caller of `JATSParser`.** A section renamed by a
  footnote group, a boxed text or a list keeps its own heading, and the
  usurping title is dropped rather than relocated — it was never a heading and
  bmlib models none of those containers. Only the `<title>`: a section-level
  `<caption>`'s `<p>` children never enter the exhibit branch and still reach
  the section's prose, which is issue #137. A figure caption truncated by a
  nested one comes back whole. `JATSArticle.body_sections` and
  `.figures`/`.tables` therefore move for roughly one article in ten; nothing
  a bmlib *sync* stores is affected, since no bmlib path carries them.

- **A nested `<fig>` dropped its parent figure** (#115). eLife wraps every
  figure supplement inside the figure it belongs to — the convention that
  motivated the issue, though the measurement below counts every publisher's
  nesting, not eLife's share. `current_figure` was
  a single slot: the inner `<fig>` overwrote the parent's builder, the inner
  `</fig>` emitted the child and cleared the slot, and the parent's own
  `</fig>` then found nothing to build. The parent figure — label, caption and
  graphic — was lost outright. **Measured, and none of the rates survives the
  #138 redraw:** the original survey put nesting at 19.6% of 225 open-access
  Europe PMC articles and a later 276-article draw at **0.7%** (2 articles,
  both eLife, losing 6 of 12 and 5 of 11 figures); neither draw is in the
  repo. The two committed corpora reproduce the **shape** for the first time
  and refute both rates: **7 nested `<fig>` and 0 nested `<table-wrap>` across
  1,997 articles**, every one of the seven in a single eLife article
  (`PMC12143881`, 7 of its 19 figures). One article in 1,997 is a fact about
  which publishers a draw catches rather than a rate, so neither 19.6% nor
  0.7% is re-derivable here — but the house style they describe is, and this
  is the first committed evidence that exercises the stack at all.
  Separately, PMC8754430 carries 12 and
  the parser returned 9, the three missing ones being exactly those with
  supplements. `in_figure` was cleared by the inner close too, so whatever the
  parent had left was read under the enclosing `<sec>`'s rules and reprinted
  as article prose, reaching `body_sections`, `has_body` and the rendered
  HTML — and so any downstream scan over parser output. Not
  `bmlib.transparency`, which regexes the raw XML itself and never sees
  `JATSParser`; that exposure is **#119**.

  The open figures are now a **stack**, with `in_figure` and `current_figure`
  derived from it rather than stored, so a stored flag cannot be reintroduced
  by a later early return. The other half is **slot reservation**: the entry
  in the figure list is reserved when `<fig>` opens and filled when it closes,
  because an exhibit is *built* at its end tag but has to be *listed* at its
  start. Plain pop-and-append restores the parent and still fails, listing
  every supplement ahead of the figure that contains it, so a test that only
  counts figures does not tell the two apart.

  `current_table` was the same single slot and is fixed the same way: a
  `<table-wrap>` opened inside another's `<table-wrap-foot>` lost the outer
  table entirely. Unmeasured, unlike the figure case, but structural — and
  found only because the figure fix was being pinned.

- **A `<table-wrap-foot><fn><label>` overwrote the table's own number**
  (#116). A footnote carries its marker — `a`, `b`, `*` — as its own
  `<label>`, and every `<label>` was routed on the ambient "am I in a
  figure/table?" flags, so the last footnote marker won. PMC12661592's single
  table reported its label as `"a"`. **Measured:** 27 of 225 surveyed articles
  (12.0%) carry a labelled `<table-wrap-foot><fn>`; `<fig>` has the identical
  hole, JATS admitting `<fn>` there too. An overwritten label is not inert
  either — the marker is rendered as the exhibit's own number, so the symptom
  is a *wrong* number rather than a blank. (The renderer used to substitute
  `Table {i + 1}` / `Figure {i + 1}` for an exhibit carrying no label of its own;
  #162 removed that, so mis-routing is now the only route to an invented
  number.)

  **The label is now routed by its parent element**, `<label>` being a direct
  child of the exhibit it numbers. That replaced a first cut which counted
  footnote depth: the depth needed an enumeration of every container whose
  `<label>` is not the exhibit's, and review showed the enumeration could not
  be completed by inspection — an `<fn-group>` directly inside a `<fig>` (no
  `<table-wrap-foot>` to wrap it), a `<disp-formula>`'s `(1)`, a `<media>`'s
  `Video 1` and eLife's `<supplementary-material>` `Figure 1-source data 1`
  each still overwrote the number, with a different plausible-looking wrong
  answer. Asking the parent needs no enumeration, and is exact where the depth
  was merely close: an exhibit opened *inside* a footnote keeps its own label,
  because its `<label>`'s parent is the exhibit either way. The marker itself
  is discarded rather than held, which is correct only because bmlib captures
  no footnote prose for it to belong to; that gap is filed as **#124**.

- **A figure with several `<graphic>` resolved to the thumbnail** (#117). The
  last deposit won, and publishers commonly emit the full image first and a
  thumbnail second. **Measured:** 58.0% of the 959 figures in the same
  225-article survey *that carry a `<graphic>` at all* carry more than one,
  and 52.9% end on a thumbnail, so the majority of figures resolved to a
  preview.

  Both figures are **superseded and neither is re-derivable** — the
  225-article survey is in no commit. `jats_parser.py`'s `_GraphicHolder`
  says so at the site and carries the redrawn measurement in its place:
  57.8% of recent figures carrying several `<graphic>` and 99.3% of *those*
  ending on a thumbnail, and 44.0% / all 276 of the back-filled ones, with 0%
  depositing a thumbnail first in either (the second share was printed over
  every figure until #181, as 57.3% and 44.0%). The shape of the finding —
  around half of all figures carrying several, nearly all of those ending on
  a thumbnail, never one first — is what reproduces across every draw taken;
  the share is not.

  Position cannot decide it, because the two multi-graphic conventions
  disagree about order: a thumbnail is deposited *last* (PLOS, Springer) while
  an `<alternatives>` archival master is deposited *first*. First-wins was
  correct for every article measured, but it inverts wherever a master is
  deposited first, trading the thumbnail for a TIFF no renderer displays —
  unmeasured, and no corpus instance exists. The deposits
  are **ranked** instead — `ARCHIVAL < THUMBNAIL < FULL` — and one is accepted
  only when it is *strictly* better, which is what makes the first win among
  equals. "Thumbnail" is read from `content-type` **or** `specific-use` as a
  lowercased substring, neither attribute being case-controlled; **a thumbnail
  is never inferred from the file extension**, since every thumbnail in the
  corpus is a `.gif` only because PLOS and Springer both deposit that way, and
  elsewhere a `.gif` is the one image a figure has.

- **An undeclared archival master beat the web image beside it.** Found
  reviewing the #117 fix above, and a regression that fix introduced:
  `mime-subtype` is optional, so an `<alternatives>` TIFF that declares none
  ranked `FULL`, and — deposited first, under the strictly-better rule that
  makes the first win among equals — permanently beat the JPEG that followed.
  The pre-#117 "keep the last" resolved that case correctly.

  **An archival master *is* now inferred from the extension** (`.tif`,
  `.tiff`, `.eps`, `.ps`), and the asymmetry with the thumbnail rule above is
  deliberate rather than an exception to it: a first deposit is accepted
  whatever its rank, so demoting a master can only ever break a tie against a
  real web image, while a `.gif` rule would discard the only image a figure
  has. A lone master is still the figure's image, which is the test that pins
  the difference.

- **A nested exhibit's `<graphic>` was donated to the figure enclosing it.**
  The sibling of the entry below, and the one it missed: `<label>` and caption
  text were moved onto the exhibit stacks, but `<graphic>` kept asking
  `current_figure` — "the innermost figure open anywhere above". A `<graphic>`
  held by a nested `<table-wrap>`, `<fn>` or `<supplementary-material>` was
  offered to the enclosing figure, and #117's strictly-better rule is what
  made it stick: both deposits rank `FULL`, so the foreign href arriving first
  beat the figure's own for good, where "keep the last" had overwritten it.

  A `<graphic>` is now routed by its owning element, with `<alternatives>` —
  a wrapper around several encodings of one image — and `<p>` — prose flow,
  which holds an image without owning it — transparent. The `<p>` member is
  load-bearing rather than defensive: JATS admits `<p>` inside `<fig>`, and
  without it a figure whose graphic is wrapped in prose loses it outright.
  Same
  principle as the `<label>` parent test, and for the same reason: no
  enumeration of the containers that may hold a `<graphic>`. A table's own
  `<graphic>` was left with nowhere to go, `JATSTableInfo` having no graphic
  field, and was dropped with a DEBUG line naming the href and the table. That
  model gap was filed as **#127** and is fixed above, in this same release.

- **An inner exhibit's label and caption went to the exhibit enclosing it.**
  Found while pinning #116's exhibit-scoped label rule, and the same defect
  one level up: `<label>` and caption text asked whether a
  figure was open *anywhere above* before considering the table, so a
  `<table-wrap>` inside a figure's footnote lost its own number and legend to
  the figure. Both now route to the innermost open exhibit, which among
  properly nested elements is simply the one that opened last.

- **Every author dropped when the contributor role is declared on the group**
  (#111). `JATSParser` collected a `<contrib>` only where it carried
  `contrib-type="author"`. JATS lets the role be declared once on the
  enclosing `<contrib-group>` instead, leaving the children bare — and that
  is the dominant form in PMC: measured over 79 random open-access articles,
  45 (57.0%) parsed with **zero** authors while their XML carried surnames in
  `<front>`, a separate 249-article sample putting it at 60.6%. It failed as
  a well-formed empty list, so it read as "this article lists no authors"
  rather than as a parser looking in the wrong place. The group's
  `content-type` is now read and a bare `<contrib>` inherits it. Five rules,
  each pinned by a named test, of which the sample earns two. **Measured:** a
  contributor's own `contrib-type` decides on its own, so an `editor` inside
  an author group stays an editor and an `author` inside an editor group is
  still collected (33 of the 79 rely on it); and a group naming any other
  role is taken at its word, since the `content-type="editor"` group beside
  the author group appears in 23 of them and collecting it would be a new
  defect rather than a wider fix. **Not measured** — #111's sample contains
  no instance of any of these, so each rests on convention: a group declaring
  nothing is authors; an empty attribute declares nothing rather than
  declaring "not an author", which read as a declaration is the same silent
  loss for a document whose only fault is a stray empty attribute; and the
  comparison folds case, which the JATS Tag Library itself asks for on its
  `@article-type` page (*"JATS recommends a case-insensitive search for such
  values"* — written of a different attribute, so precedent rather than
  citation), which is the module's own habit (`pub-id-type` is folded a few
  handlers below), and which cannot cost anything, a role that is not
  `author` in any casing being excluded either way while an unfolded `Author`
  drops the group.

  The role is held as a **stack** of the open groups, innermost declared
  winning. A single value was wrong twice over, because `<collab>` legally
  contains a `<contrib-group>` — that is how a collaboration's member roster
  is tagged: the inner group's close cleared the enclosing group's
  declaration, so an `editor` group's own remaining members were collected as
  this article's authors, and the roster itself fell back to the
  authors-by-default rule. Popping restores the enclosing role and empties
  the stack at the outermost close, which is what a `<contrib>` with no
  enclosing group at all needs — out of place for JATS, and so exactly what a
  lenient parse must still answer for. Nothing here validates JATS, so that
  input has to be answered for.

- **A `<sub-article>`'s metadata and prose taken as the article's own**
  (#110). JATS lets a `<sub-article>` carry a complete `<front>` and `<body>`,
  and PLOS was observed depositing each peer-review round that way — PLOS,
  eLife, BMJ Open and F1000 all publish review histories as a matter of
  policy; every handler fired again inside one, into the same accumulators.
  PMC12774363 parsed as title "Associated Data", DOI
  `10.1371/journal.pgen.1012008.r006` — the sixth review round's, real and
  resolvable, so it does not 404 — and 230 body paragraphs of which about 180
  are reviewer correspondence, in exactly the funding, conflict and
  data-availability vocabulary a transparency scan hunts for. (That prose
  does *not* reach `bmlib.transparency`, which fetches and regexes the raw
  XML itself and never sees `JATSParser` output — the exposure there was
  real but separate, and is removed on the raw string, above.) Uncommon and
  severe rather than widespread — and **which population a rate is of decides
  what it means** (#158). Peer-review deposits specifically measured 4 of 249
  random open-access articles (1.6%), on a draw that is in no commit. The
  figure this repo can re-derive is a different one — how often an article
  *carries* a nested-article region at all, of any kind: **29 of 997 (2.9%
  [2.0-4.1]) in `tests/data/jats_exhibits.json`** and 0 of 1,000 in the
  back-filled corpus. That is the quantity bounding "loses body text", since
  an article can only lose content to a region it carries; it bounds nothing
  about peer review, a translation `<sub-article>` costing an article its
  prose while depositing no review round.

  Its interval overlaps the 3,382 of 97,909 (3.45%) `bmlib.transparency`
  counts over the same PMC `oa_comm` baseline package — **but the two read
  different renditions**, transparency the archive bytes and the sampler the
  `fullTextXML` the parser is fed, and `jats_exhibits.rendition.json` records
  Europe PMC *adding* regions in 5 of 300 articles (27 archive against 32
  served). The added element is the injected `associated-data` block named
  above — spot-checked live in three of those five rather than read off the
  artifact, which records counts and no `article-type`; each of the three
  gains exactly one `<sub-article article-type="associated-data">`. So
  they corroborate each other across a known difference rather than being one
  source. None of these is a rate *inside* the publishers that deposit review
  histories as policy, where it is far higher — the population is not random,
  which is why one number cannot serve for all four questions.

  `<sub-article>` and `<response>` now open a suppressed region in which no
  handler fires. The set of two is complete, and structurally so: of JATS's
  ~295 elements exactly three admit `<front>`/`<front-stub>` and `<body>`,
  and the third is `<article>` itself. The suppression is structural rather
  than driven by `@article-type`, which is `CDATA #IMPLIED` and whose four
  published vocabularies disagree — publishers deposit values in none of them
  (eLife's `decision-letter`, the F1000 platform's `response`), so no
  allow-list of types could have decided it. Peer review is not the only
  thing suppressed: `<sub-article>` also carries the alternative-language
  full text (SciELO's `article-type="translation"`), meeting abstracts, and
  Europe PMC's own injected `associated-data` block, which is absent from
  PMC's copy of the same record.

  A **depth** rather than a flag, since JATS permits a nested article inside
  one and a flag cleared by the inner close re-admits the rest of the outer;
  measured, 16 of 16 nested occurrences in one sample are a `reviewer-report`
  containing a `response`. Suppressed on the **opening** tags as well as the
  closes that write the outputs: an open leaves state behind, and for a
  nested article placed before the article's own `<body>` a nested `<sec>`
  whose close never comes pops nothing, so the article's section was filed as
  a subsection of a review round's and never flushed — losing the entire body
  to a document that is merely out of order rather than malformed. A float is
  worse: `<fig>`/`<table-wrap>` set flags the suppressed close never clears,
  and the leftover flag swallows the rest of the parse.

  The closing half is load-bearing on an **ordinarily ordered** document too,
  which is why it has its own tests rather than riding on the opening half's.
  Most handlers are already inert inside a suppressed region — they need
  `in_front`, `in_article_meta`, `in_body` or a non-empty section stack, none
  of which the suppressed open set. Two are not: `</abstract>` flushes its
  buffer without clearing it and only the opening tag clears, so a nested one
  re-emits the article's own abstract a second time; and `<article-id>` falls
  through to the shape-matching fallback when its type is absent or
  unrecognised, which would let a review round's identifier answer for the
  article's.

  The element and text stacks keep running, so the two stay balanced across
  the skipped region. `characters()` is the third thing that keeps running,
  and it is now guarded in its own right: text delivered by neither
  `startElement` nor `endElement` — character data sitting *directly* inside
  a nested article rather than in a child that pushes a buffer of its own —
  otherwise landed in whichever buffer was open above, which is the article's
  own paragraph. Unreachable in valid JATS, where a nested article's only
  parents are `<article>` and `<sub-article>`; reachable on input that is
  merely well-formed, which this module answers for rather than rejects.

- **Four ways a partitioned PubMed day could still report success it did not
  have** (#105, all found by the review of PR #114, each reproduced end to end
  before being fixed). A day recorded `completed` is never re-offered, so each
  of these lost records permanently and silently.

  A **derived count of zero dropped a range nobody had counted.** The ladder
  derives every right-hand child by subtraction, which holds only while both
  counts describe one instant, and planning spends one ESearch per split — so
  a range whose count grew between its parent's probe and its own left
  `n - left` at or below zero, and the arm that cheaply prunes a range
  *measured* empty discarded it. It is the one wrong derivation nothing
  downstream repairs: any other error still yields a part, and a part
  re-counts itself when its session opens, but a zero yields no part at all,
  so the range is never visited and every part planned around it reconciles
  perfectly. A six-record day fetched five and returned `completed` with
  neither note nor error. Non-positive derived counts are now measured; a
  strictly negative one, which cannot be stale but only impossible, also logs
  a warning.

  A **part whose count collapsed to a small non-zero number was checkpointed
  as clean.** The guard was written as exactly `== 0`, and its own argument
  never depended on that: a part reporting 1 where planning measured 5,000 was
  walked, delivered its 1, and reconciled that 1 against itself. Eight of
  twenty parts collapsing 10 → 1 completed a day holding 128 of 200 records.
  The fetch-time count is now reconciled against the planned one with the
  existing floor.

  A **day-level count of zero sealed a partially-fetched day and deleted the
  evidence.** Partitioning made that day reachable, and `sync()` drops a day's
  part rows the moment it completes — so a soft zero turned 20 checkpointed
  parts and 130,000 records into `completed` at `record_count=0` with no part
  rows, empty `errors` and empty `notes`. A zero contradicted by this day's own
  checkpoints now fails, naming what contradicts it.

  A **part's session ESearch failing had no test**, and mutating its
  `return failed(...)` to `continue` passed the whole suite — the same silent
  shape, in the most frequent request class on a partitioned day. It also
  reported no cause: a bare `ConnectionError` stringifies to nothing, so the
  day failed forever saying `part edat:a:b: `. Both handlers here now report
  the exception type.

- **A stored part checkpoint is read as strictly as a stored day** (#105).
  `PartCheckpoint.from_dict` used `str()` and `int()`, so a missing column
  raised `KeyError` and a null raised `TypeError` — neither caught by the
  documented `except ValueError` — and `str(None)` became the literal
  `"None"`, deserialising a null `part_key` into a key that matches no plan,
  which degrades resume to re-fetching every unfinished day with nothing
  raised. `PartCheckpoint` now validates on construction, and `_load_day_parts`
  — which runs *before* the per-day handler, inside a loop carrying only a
  `finally` — no longer lets one malformed row escape `sync()` and leave the
  whole multi-source run with no `SyncReport` at all.

- **A day is no longer refused on a number no ESearch returned** (#105). A
  parent counted higher than its children really hold parks the surplus on the
  right, and the root reaches 2100, so it walked down a structurally empty tail
  to a single future date claiming tens of thousands of records —
  `_UnsplittableDayError` named that derived figure and the day was re-fetched
  on every later run over a range PubMed has never indexed anything into. A
  single date is now measured before the day is refused on it: a phantom
  measures 0 and disappears, a date merely overstated becomes an ordinary
  part, and what remains is genuinely unsplittable with a measured count. A
  planning range that *is* one date is exempt, which is the re-partition path
  — measuring there is what `known_count` exists to prevent.

- **An over-cap day is no longer refused for want of a session it does not
  use** (#105). The history-session guard ran ahead of the branch that
  partitions the day, and `_fetch_partitioned` opens a session per part.


- **A PubMed day larger than 9,999 records is now fetched in parts, not
  walked into a wall** (#105, found measuring #96). NCBI's search backend
  serves only the first 9,999 records of a history session — `retstart=9999`
  is HTTP 400, and a page whose window crosses the boundary is *silently*
  clamped to it (`retstart=9500&retmax=500` → 499 records at HTTP 200).
  0.10.0's `fetch_pubmed` paged on regardless, asked for record 10,000, and
  failed the day with `Client error '400 Bad Request'` after twenty pointless
  requests, naming neither the cause nor the remedy. One day-size did **not**
  fail: a day of *exactly* 10,000 records never asks for a `retstart` above
  9,998, so it walked to its natural end, was silently clamped to 9,999
  delivered, cleared the shortfall floor, and was recorded `completed` —
  durable, never re-offered, one record lost with only a note.

  Both cases are now closed the same way. A day whose `[Date - Publication]`
  count exceeds what one session serves is partitioned into Entrez-date
  (`[EDAT]`) ranges — the fixed root `1900/01/01–2100/12/31`, recursively
  halved until every part is under the cap — and each part is walked as an
  ordinary day-walk with its own session, its own count and the existing
  stall and shortfall rules, after which the day's whole delivery is
  reconciled against the day's own count as well. A range rather than a facet
  because disjointness and coverage have to hold structurally: a record
  carries several publication types, so `AND pt1` / `AND pt2` fetches it
  twice and inflates delivery past the day's own count, which is what would
  hide a real shortfall. Before any record is fetched the root is verified to
  cover the day (`count(day AND root) >= count(day)`); short fails the day,
  because records outside the ladder are in no part's promise and every part
  would otherwise reconcile perfectly while the day is silently incomplete. A
  part whose own count comes back below half what planning measured fails the
  day too, rather than being walked at the lower number: two of bmlib's own
  measurements disagree, the weaker one does not decide, and letting such
  parts through was silent at a scale the day-level reconcile does not catch.
  The 10,000-record day is routed down that same path — its ten-thousandth
  record is requested with the rest — so the cap no longer refuses a day, and
  no longer silently truncates one. That is a statement about the cap and not
  a promise that a day arrives whole: a walk that comes up short but still
  clears the `SHORTFALL_FAILURE_RATIO` floor completes the day on a note here
  exactly as it does for every other source, and the cap has simply stopped
  being one of the things that can cause it. That floor is the one threshold
  in bmlib fixed before measurement, and partitioning raises what it exposes
  by roughly 24×: a `completed` PubMed day used to be able to lack at most
  4,999 records, where a 242,216-record day can now be `completed` missing
  some 121,000. The rule did not change, the population it applies to did —
  which is what makes issue #92 more urgent than when it was filed.

  **This is not an edge case in the field bmlib queries.** Measured
  2026-08-20: every first-of-month `[Date - Publication]` day holds
  49,543–90,571 records (a record carrying only a year and month is indexed
  at day 1) and every 1 January holds 212,439–315,282, against a median
  ordinary day of 4,890.

  **What it costs, which is the question a version number does not answer.**
  For a 242,216-record day (2024/01/01, its count and 37-part ladder measured
  live 2026-08-21): 40 planning ESearches, measured; one session ESearch per
  part, so 37, arithmetic over the measured part count, since **no session
  ESearch was ever issued**; and ~503 EFetch pages derived from the record
  count and the 500-record page size, **rounded up per part** rather than over
  the day, since `_walk_session` pages one part at a time — bounded 485–521,
  where 485 is what a single session would have cost — ≈**580 requests**, and
  at roughly 4 KB a record about **1 GB**. Everything after the planning ESearches is
  arithmetic and has not been confirmed by a full fetch. A six-year
  backfill window holds some 72 such days (66 month firsts at 49,543–90,571
  and 6 January firsts at 212,439–315,282), so roughly **6.2M records and
  ~25 GB — once**. Once, because the day is then `completed` and never
  offered again, where refusing it — the interim containment this supersedes,
  never released — re-offered the day on every run for the life of the
  installation and stored nothing at all. If that is not the trade you want
  for a given window, narrow the window: there is no flag, because an opt-in
  leaves "no publication is missed" false by default for exactly the
  operators least likely to find the flag.

  **A partitioned day resumes.** Each part's records are stored at its own
  boundary — which is also what keeps such a day out of memory — in one
  transaction with its checkpoint where it earned one, so a checkpoint can
  never attest to records a rollback discarded, and an interrupted run does
  not repeat the parts that finished. Flushing and checkpointing are separate
  questions: a part that came up short of its own promise without failing is
  still flushed, and is deliberately not checkpointed.
  A part is skipped on a later run only if its key is checkpointed
  **and** its count still matches what this run's plan reports — a part that
  has gained records since is re-walked, since skipping it would lose them
  permanently and silently. Skipped parts are credited to the day's
  reconciliation and to `download_days.record_count`, so a day fetched across
  three runs is not recorded as holding only the last run's share.

  **New storage:** a `download_day_parts` table, created by `ensure_schema()`
  through `CREATE TABLE IF NOT EXISTS` on both backends — an existing
  database gains it on the next call, with no migration script. Its rows
  describe an *unfinished* day: they are deleted in the same transaction that
  records the day `completed`, so a day that finished leaves nothing behind
  and what is in the table names the days a re-run will resume.

  **New public API:** `SourceDescriptor.resumable: bool = False`, and a
  `PartCheckpoint` dataclass (exported from `bmlib.publications`) describing
  one finished part — `part_scheme`, `part_key`, `promised`, `record_count`.
  `sync()` passes the per-part resume keywords only to a fetcher whose
  descriptor declares `resumable`. The default is `False` because
  `register_source()` is public: a third-party fetcher written against an
  earlier bmlib does not accept those keywords, and passing one would raise
  inside the per-day handler and record a working source's day as failed.

  **The cap is still a hard-coded 9,999.** One NCBI *raises* now costs
  unnecessary partitioning rather than a refusal — more requests, no records
  lost, and nothing logged above INFO; one it *lowers* is still not reliably
  caught, since for a band up to `EFETCH_PAGE_SIZE` wide no page is ever
  requested past the new limit and the part completes on a shortfall note.
  `scripts/sample_efetch_paging.py` is what detects either, and its
  `--partition` mode is the standing evidence for the ladder; see
  `docs/DECISIONS.md` for the measured band.

  **This dissolves #107** rather than answering it. That issue asked whether
  a known-permanent refusal should have a `SyncReport` field of its own,
  because a six-year backfill's ~72 structural days meant `errors` never
  returned to empty and an operator alerting on non-emptiness was paged from
  day one. That population no longer exists. What is left is one case the
  ladder cannot reach — a **single Entrez date** holding more than the cap,
  which cannot be split further — and that day is still `failed`, still
  re-offered, and still an `errors` line on every run. It is not a structural
  population, though: no such date occurred in six ladder walks over five
  real over-cap days. So `errors` returns to empty in the ordinary case, and
  if a later measurement finds stuck days are common, #107's `blocked` field
  is the right answer and the issue should be reopened.
- **An identifier is read from the type the document declares, not from its
  shape.** `JATSParser` took *any* `<article-id>` beginning `10.` as the DOI
  when its `pub-id-type` was absent or unrecognised, overwriting a DOI already
  read from `pub-id-type="doi"`. SAGE stamps every article it publishes with a
  filename-form copy of the DOI — the slash replaced by an underscore — under
  `pub-id-type="publisher-id"`, and puts it *after* the real one, so the wrong
  value always won: PMC12759138 parsed as `10.1177_20552076251406653` where
  its DOI is `10.1177/20552076251406653`. Two guards, either of which alone
  would fix that document, because neither is sufficient in general. A value
  that arrived under `pub-id-type="doi"` is **authoritative** and the shape
  fallback may no longer replace it — so document order cannot decide, which
  matters for a companion or collection DOI that is perfectly well-formed and
  would still pass any shape test. And the fallback now requires DOI *shape*,
  a `10.` prefix **and** a slash — the prefix and suffix of a DOI are joined
  by one and it is not optional — so the underscore form fails on its own
  merits even in a document carrying no typed DOI at all. `pmcid-ver`,
  `pmcaid` and `pmcaiid` were already recognised-and-ignored and needed no
  change; there is now a test that pins it, against a document carrying no
  plain `pmc`, since in one that does the fallback would decline the versioned
  id anyway and the test could not tell recognition from arriving second.
  Found porting the fix to BioMedLit (bmlibrarian_lite #142).

- **An untyped `PMC…` article-id no longer overwrites the PMC id** — the same
  defect one branch down, found while fixing the DOI. The typed branch stores
  `pmc_id` only `if not self.pmc_id`, and `JATSParser(known_pmc_id=…)` seeds
  it — which is how `FullTextService` passes the id it fetched by — but the
  untyped fallback assigned unconditionally, so an `<article-id>` under any
  unrecognised type could replace both.


- **A default template is installed atomically, or not at all** (#73).
  `TemplateEngine.install_defaults()` copied each default template with a
  bare `write_text` guarded by `if not dest.exists()`. A copy interrupted
  partway — a full disk, a killed process — left a truncated template that
  the guard then reported as installed, so it was never repaired. Jinja2
  renders whatever survived: a prompt missing its second half is not a
  `TemplateNotFound`, it is a prompt that renders and is sent to a model,
  with nothing logged and `install_defaults()` reporting success. The write
  now goes through the temp-file + `os.replace` publish that #70 gave the
  full-text cache, so a faulted copy publishes nothing and the next call
  installs it — the guard itself needed no change, the write being atomic is
  what makes it correct. Found while fixing #70 and deliberately kept
  separate, because the fix wanted a decision rather than two lines.

- **A user's symlinked template is no longer replaced by the default**
  (#73, found in review of this change). `dest.exists()` follows symlinks,
  so a symlink whose target is missing — a prompt kept on a volume that is
  unmounted at startup, or in a dotfiles repo not yet cloned — reads as
  absent, and the atomic publish replaces *the link* rather than writing
  through it as the old `write_text` did. The user's prompt was gone, the
  default was in its place, and the only trace was an `INFO` line
  indistinguishable from an ordinary first install. Such a destination is
  now skipped and reported at `WARNING`, since rendering falls back to the
  default with the user's own version unreachable.

- **A failed write names the file you asked for** (#73, found in review).
  The failing syscall operates on the temporary file `atomic_write` stages
  through, so `OSError.filename` named a path the caller never chose and
  that the cleanup had already removed — and at `fsync`, the failure the
  helper is built around, it named nothing at all. `FullTextService`
  interpolates that exception into the one warning it emits for a failed
  cache write, so an operator was handed a filename that was not on disk.
  Both cases now name the target. Behaviour visible to `except OSError:` is
  otherwise unchanged: same type, same `errno`.

### Documentation

- **bioRxiv's `/details` answers again, and the docs said it answers
  nothing** (#386). `/details` served an empty 200 on 2026-09-26 and early
  on 2026-09-27, which is why #325 moved the preprint sources to `/pubs`. It
  came back later on 2026-09-27. Re-probed 2026-10-01, the date-interval
  shape the fetcher builds serves 64,657 bytes for bioRxiv 2024-01-15,
  declaring 207 records against `/pubs`' 34, and 75,608 for medRxiv. The
  module and `BASE_URL` docstrings, `CLAUDE.md`, `docs/DECISIONS.md`, the
  manual, the ROADMAP row and #325's entry below said, in the present tense,
  that it answers nothing. They now record the restoration, and that staying
  on `/pubs` is #341's product decision rather than a repair. No code
  changes.

- **#117's thumbnail share is reported over its own population** (#181).
  `scripts/sample_jats_exhibits.py` counts `last_is_thumb` only for figures
  carrying several `<graphic>`, and printed it over every figure carrying one,
  so the 57.3% cited in five files read as a second share of the population
  the 57.8% is of. Over its own population it is **99.3%** [98.9-99.5] recent
  and **276 of 276** back-filled: essentially every multi-deposit figure ends
  on a thumbnail, which is what the ranking rule rests on. `print_report`
  sections 4 and 5 divide by `figures_multi_graphic` / `tables_multi_graphic`
  now; no stored counter moves and nothing is redrawn. A corpus test rebuilds
  each cited share from its counter pair, in the report and in
  `_GraphicHolder.offer_graphic`'s prose, since the count assertions were all
  right while the division was wrong.


- **`docs/manual/llm.md` documented `LLMClient.generate` and
  `LLMClient.embed` twice each** (#86), a second block having been appended
  after *Tool Calling* rather than merged. One section each now: `generate`
  keeps its example, and `embed` keeps the accurate *"the default provider's
  **chat** default model"* wording and gains the second copy's *Returns* line
  and example.

- **`install_defaults()` says why it reserves no `NAME_MAX` headroom** (#103).
  `atomic_write` asks callers building filenames from unbounded input to leave
  38 characters for its temporary name, and `fulltext.cache` does; a
  template's name comes from the caller's own source tree, so capping and
  hashing it would silently rename the template out of `render()`'s reach.
  The residual — a default template named past ~217 characters failing with
  `ENAMETOOLONG` — is loud and names the template. Documented at both sites
  rather than changed.

- **An absent `hasResults` returning `False` is settled, not deferred**
  (#210). The comment and its pinning test said *"an absent key means
  unanswered"* and then reported a finding; the sampler has since measured the
  shape at 0 of 55 served ClinicalTrials.gov bodies, so `False` moves nothing
  on the evidence and the prose now says that, and which pin to move if a
  re-run ever sees it.


- **The manual documented a log level that had been replaced, and indexed
  two of ten WARNING channels.** `docs/manual/fulltext.md` stated that a
  `<contrib>` naming nobody *"logs at DEBUG"* — the per-`<contrib>` line that
  was replaced when the counter landed, for the reasons `rejected_spans`
  settled at #129: too quiet to be #120's other half, 200 identical lines on
  an author list of 200 `<xref>`-only contribs, and, emitted from
  `endElement`, naming an article whose `<article-id>` had not been read yet.
  It is one WARNING per article now, and the page says so.

  Beside it, *"What the parser tells you when it goes wrong"* is the section a
  reader reaches **from** a log line, and of the ten WARNING channels
  `_audit_parse` now emits it named two — `colspan` and the `<contrib>` line
  above — beside the audit's ERROR and the zero-author pair. The other eight
  (#124, #177, #224, #228, #238 ×2, #241/#248, #245) were each already argued
  where its rule is, under *Supported JATS elements*, and none was reachable
  from the section that indexes them. All ten are now tabulated there with
  the issue that introduced them, together with
  the three properties they share — WARNING because a deposit reaches every
  one of them, once per article because one glossary carries fifty terms, and
  phrased as what bmlib did rather than as a claim about the document. The
  table is twelve rows now: #265's `<elocation-id>` counter was added to
  `_audit_parse` without a row, and #261's joins it.

- **`README.md` and `docs/manual/index.md` are reconciled with the package.**
  Both listed the `dev` extra as *"pytest, pytest-cov, ruff"*, which has been
  untrue since the type gate landed (#81) and mypy and `types-psycopg2` joined
  it — and the gate is the one command whose scope lives in `pyproject.toml`,
  so a reader following the README installed an environment that could not run
  it. Both also listed four of the five APIs `TransparencyAnalyzer.analyze()`
  queries, omitting the PubMed `efetch` step that supplies the structured
  `<CoiStatement>`, `<DataBankList>` and `<GrantList>` signals Europe PMC
  cannot give for a closed-access paper.

  `README.md` omitted `bmlib.citations` from its module table entirely, where
  `index.md` has carried it since the package landed; it has a row and a
  worked example now, the example run against the library rather than written
  from memory. Both pages describe the full-text chain as starting at
  caller-supplied sources rather than at Europe PMC, name section
  segmentation, and name reasoning traces (`think=`) among the LLM client's
  features. The README's development section now points at the CI-pinned ruff
  and at the PostgreSQL half of `tests/test_backends.py`, which skips silently
  without a DSN and is where SQLite-only SQL hides. `index.md`'s architecture
  principles gain the two conventions that hardened since they were written —
  the call-site optional-dependency guard with its PEP 562 package half, and
  the atomic publish — plus the rule the WARNING channels above are an
  instance of: a silent loss is a defect.

### Internal

- **The extractor audit's draw is a committed sampler, and two committed
  corpora hold what `extractors.py` returns on it** (#368).
  `scripts/sample_extractor_signals.py` measures `find_sample_size`,
  `has_power_calculation`, `has_ci_reporting` and `extract_study_type` over
  Europe PMC abstracts in twenty-one strata, with PubMed's publication type as
  ground truth, and offline over the served bundle
  `PMC10030002_PMC10040000.xml.gz`. A corpus records identifiers, publication
  types, a SHA-256 of the text and its length, and the four signals, never the
  text. `remeasure` re-fetches and diffs, setting apart a record whose text
  moved upstream and one whose publication types moved.
  `tests/test_extractor_sampler.py` fails on any edit to `extractors.py`, a
  comment-only one included, until both corpora are re-measured. **Nothing
  bmlib stores or returns moves.**

  **Validated by re-taking the audit's own draw** (`--draw relevance`). It
  found the same 5,976 PMIDs and, against the pre-#370 extractors, 225 size,
  18 power and 17 CI moves — PR #370's figures to the unit (its 16 CI moves
  plus the one its review added). The re-take's own corpus is not committed:
  those figures are that run's output. The full-text
  population (7,410 of 8,118) and its power moves (207 lost, 135 gained)
  reproduce too, but PR #370's 724 size and 92 CI moves do not: 715 and 76 at
  its final commit, and neither number at any of its eight commits.

  **The committed draw is random**, a seeded 300 a stratum from each whole
  population (312,831 records summed over the strata), because a first page
  by relevance is an ordering, not a sample. It moves #367's headline:
  `unknown` for 619 of the draw's 1,056 RCT-labelled abstracts, **58.6%
  [55.6-61.6]**, its years unweighted, against 63.1% on the relevance page.

  **Europe PMC's cursor walk is not reliable at this size**, which the
  sampler's reconciliation found on its first live run. A walk repeats some
  records and misses as many, or ends short: 16 faulty walks in 12 strata of
  the committed run, and the largest stratum faulty three walks running in an
  earlier one (both from those runs' stderr; a stratum row records its walks'
  faults only since the review below). The population is therefore the union
  of successive walks, reconciled to `hitCount` and refused if the count moves
  or the union overshoots.

  **`PUB_TYPE` is a phrase search**, so every stratum draws types the audit's
  six labels do not name: 244 of 5,954 records carry none of them, 214 from
  the "Clinical Trial" strata (protocols, phase-specific and veterinary
  trials) and 30 from four others (network meta-analyses, veterinary RCTs and
  observational studies, and 2 carrying only the JATS article type
  `systematic-review`). The report shows what they carry. Which label they
  deserve is #451.

  Review: a short lookup page now marks its missing PMIDs `failed`, not
  `absent`; an instrument defect is raised rather than filed as a hole; an
  ERROR stratum suppresses the pooled rows; and each stratum records a digest
  of its population. Mutation: 27 mutants, all killed, after three fixture
  gaps were closed. One mutant ran a live draw from an "offline" test and
  wrote over the corpus, so the test module now refuses the real client.

  A second review (five agents) found the commands that write a corpus
  barely tested — 26 of 31 mutants survived, among them a "random" draw
  taking the whole population and an unreportable draw written over the
  committed corpus — and these, all fixed:
  - A lookup page repeating a record, or carrying one the batch did not ask
    for, still filed a missing PMID as Europe PMC's `absent`, which
    `remeasure --write` persisted. A malformed `abstractText` or
    `pubTypeList` is now `failed`, not `no-abstract`; a record with no
    publication type is a `no-types` hole, where it was labelled `other`.
  - The digest pinned this checkout's `extractors.py` while the functions
    came from whatever `import bmlib` resolved to, so a worktree on the main
    checkout's venv could stamp one file's digest on another's output.
    Measuring commands now refuse that case.
  - `remeasure` exits non-zero on any failed lookup, not only with `--write`;
    it reports publication-type moves, and tells a hole on one side from one
    on both.
  - A zero population needs two agreeing walks, and a corpus in which no
    stratum holds a record is ERROR. Any draw other than the committed one is
    refused at the committed path, and `fulltext --write` over an existing
    corpus diffs against it first and refuses another artifact's.
  - `load_corpus` checks every row and stratum, `Signals` and `Fetched` refuse
    states no producer makes, a relevance page repeating a record is refused,
    only a transport failure is filed as a hole, and a bundle article the
    split welded or one carrying no `<abstract>` or `<body>` is caught: 634 of
    the 708 articles under the threshold carry neither, so it drops 74 on
    length.
  - `enumerate_population`, which no command called, is gone; its tests now
    drive `walk_once` and `walk_until_reconciled`.

  Mutation: 44 mutants, 42 killed; the 2 that survived were redundant
  clauses, now deleted. Re-running the full-text half read 0 moves.

- **`scripts/measure_jats_prose_names.py` reads a `<citation-alternatives>`
  group as the parser does, and runs the parser's state to do it** (#417,
  from #407). The walk marked every citation element after a `<ref>`'s first
  as *later*, so the names of a later alternative were filed
  `element-citation-unread` (dropped) where, since #407, the parser reads
  them into the alternative and stores them in an empty author list.
  Instrument only: no library code changes and **nothing stored moves**.

  **The issue's own remedy was too wide.** It proposed never marking an
  alternative in the first's group as later. But `fill_empty_fields_from`
  takes the author list whole and only into an empty one, so beside a first
  rendition that stored an author the later one's names are discarded;
  reading them all as *read* would have filed those as read.

  **The first mirror of that condition was wrong both ways**, which PR #438's
  review found: it guessed "the reference has an author" from the path ("a
  first rendition's part carries text"), while `finish_current_author`
  appends only where a surname arrived or a name closes — given names in a
  `<person-group>` wait for a surname and are lost without one, and a
  `<string-name>` read verbatim round an empty `<surname/>` stores its own
  text. So `walk` now **runs the parser's reference arms event for event**:
  one open reference, its citation frames and numbering (a nested citation
  uncounted), the groups, the person-group flag, every name close that writes
  the author list, the fill at an alternative's close and the flush at
  `</ref>`. A holder is *read* when its text reached an author the reference
  stores; otherwise it falls to its citation element's context. The buffer a
  name arm reads follows the parser's merge rule over its routing sets
  (`_TEXT_ACCUMULATING`, `_INLINE_ELEMENTS` and the rest), and all twelve sets
  the script restates are now **pinned identical to the parser's** by the
  test file.

  **Pre-existing disagreements, fixed alongside** (found by the same review,
  each now a fixture held to the parser):
  - **`contributor-own` filed a declined contributor as read.** A non-author
    `<contrib>` — an academic editor, or one outside `front > article-meta`
    (#111, #266) — is now `contributor-declined` (dropped): **1,609** names in
    787 of 8,118 served articles and **49,067** in 33,086 of 97,909 archive
    ones, which the parser stores nowhere (reconciled below). And the first spelling of a
    contributor's `<name-alternatives>`, which the parser overwrites with the
    last (#143), is `contributor-overwritten`: **146** in 17 served articles
    and **167** in 24 archive ones.
  - **Given names awaiting a surname that never comes were filed read**: 8
    served and 24 archive holders, now `mixed-citation-glued`.
  - **A cell outside any `<table-wrap>` is dropped wherever it stands**, a
    prose citation's included (the PR's `citation-cell` became
    `isolated-cell`); a related work's or a prose `<citation>`'s names in a
    `<ref-list>`'s own `<p>` or a `<floats-group>` are not printed (#224,
    #253); and a `<ref>` nested in another, whose reference the parser never
    builds, is `reference-discarded`. All three measure **0** on both
    artifacts.
  - `classify` decided by the *innermost* citation element, so a citation
    nested in an `<element-citation>`'s note read as glued; the `<ref>`'s own
    citation element decides now (#414).

  **What moved**, against `main`'s script. Served (`PMC10030002_PMC10040000.xml.gz`):
  948 names in 6 of 8,118 articles move from dropped to read through #407's
  fill. Archive (`oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`): 22,208 in 88
  of 97,909. With the corrections above, the dropped total goes 7,248 →
  8,055 and 94,932 → 121,958. The 88 archive articles are 81 (3,453
  references in which a name moves) whose first alternative carries no
  element, and 42 (1,437) whose first is tagged but stores no author; 35
  carry both. The same element-free shape over every reference, moved or
  not, gives 81 / 3,482; #407 quoted 84 / 3,769, which did not reproduce — a
  fact about two scripts, not about the parser.

  **Reconciled both ways against the real parser** over both artifacts, each
  holder's surname looked up in what the parser stored for its reference, or
  among the article's authors: **0** holders filed *read* that the parser did
  not store, of 1,456,681 served and 23,348,458 archive holders checked (1,699
  archive ones stored welded, `ArribereJA`, are found only as a substring).
  Filed otherwise yet present: 5 served and 78 archive, and every one of the
  23 inspected is a person the parser stored through another holder or
  spelling (`Giorgi Rossi` beside `Rossi`; a first rendition's undivided
  `<string-name>` beside a later part's `<name>`) — which a surname lookup
  cannot tell apart, so the 78 are an upper bound.

  Tests: one fixture per context, and a several-holder table checking every
  holder's fate by its own marker — stored as an author for *read*, printed
  elsewhere for *kept*/*glued*, absent for *dropped*, which the old check
  (present anywhere) could not tell apart. 56 mutants of the final code, 54
  killed; the two equivalents are commented at their sites — the flush at
  `</ref>` (nothing is pending there in a well-formed document) and the
  collected test on a contributor's parts (a declined contributor's holders
  are never read as overwritten). Six more found code equivalent by
  construction, which was removed rather than kept untestable: three merge
  terms no cited name can reach, a redundant nested flag, and two raw-or-cut
  choices that "does the holder print anything" replaced.

- **`scripts/sample_api_failures.py` probes what `analyze()` sends and
  scores only the remote's failures as the remote's** (#214, #215, #221).
  The PubMed probe derives its PMID the way `analyze()` does — `pmid or
  _pmid_from_epmc(<the lookup body>)`, imported — so a DOI-only record whose
  lookup carries a PMID enters the `pubmed_efetch` population instead of being
  scored `epmc-only`. A raised request is bucketed `instrument-` (a
  `_BUG_TYPES` member: unmeasured, an ERROR line, an exit-code term),
  `transport-` (an `httpx.TransportError`: unmeasured) or, for anything else,
  the measured `exception-` it always was; the status table names what it
  excluded, which counted as *not served* before — 0 on every run so far, so
  no published figure moves. And a served `id-not-an-address` address, which
  would refute #188's guard, is now an ERROR naming the records and a
  non-zero exit rather than one more share.


- **`TransparencyAnalyzer._request` is typed `httpx.Response | None`** (#200),
  under `TYPE_CHECKING` as `fulltext/service.py` does, so a typo on the
  response is a mypy error while `client: Any` — what lets the suite inject
  fakes — and the optional import stay as they were. `_request_text`'s
  `str(resp.text)` was the redundant cast it now visibly is.


- **The sampler now reads the *shape* of a 200 body, not only its status**
  (issue #211, from PR #208's review, with rider counters for issues #204,
  #206, #207, #210 and #188). `scripts/sample_api_failures.py` only: no
  library code changes and **nothing stored moves**. What it produced is a
  measurement, and it moved four open decisions and found a fifth defect.

  **The claim had no instrument.** PR #208 added four coercers to
  `transparency/analyzer.py` and priced them with *"no draw has seen these
  endpoints answer 200 with a non-object"*. Nothing here could support that:
  `ProbeOutcome` carried `endpoint`, `status`, `cause` and `measured` — HTTP
  statuses alone — and had never decoded a body, so the sentence was a count
  of what nobody looked for.

  `BodyShape` records each served body's top-level JSON type and, for every
  field the analyzer reads, that field's type over the bodies where its parent
  made it reachable. **The field list is derived, not restated**:
  `TestTheFieldListIsEveryFieldTheAnalyzerReads` walks `analyzer.py` with
  `ast` and holds the two sets *equal*, because the list written into issue
  #211's own text was already missing `source`, read by `_check_europepmc`
  since PR #208 coerced it into the full-text URL. The walk fails closed on a
  literal `.get()` in a function no endpoint claims, and carries an
  anti-vacuity floor. **Two element steps and not one**, because the module
  does two different things with a list: `_check_crossref` iterates every
  funder where all three `_epmc_records` callers take `records[0]`, so one
  sentinel would be wider than the code on one endpoint and narrower on the
  other. A field reachable in no served body says so rather than vanishing, or
  *"never wrong-typed"* and *"never asked"* print alike. `pubmed_efetch` is
  shaped too — `xml` / `empty` / `not-xml` — those being the two branches
  whose WARNING levels issue #193's status draw could not speak to.

  Four decisions blocked on a count ride on the same bodies at no extra
  request, and `trial_ids_for` now returns every accession with
  `probe_trials` applying `MAX_TRIAL_IDS_TO_CHECK` where bmlib applies it —
  capped at both ends, issue #206's count could never be taken. The address
  category restates the one literal it cannot import, the `inEPMC == "Y"` gate
  inline in `_check_europepmc`, so
  `TestTheAddressCategoryAgreesWithWhatTheAnalyzerDoes` drives both over the
  same bodies and compares which accession each would ask with; it cannot
  separate `not-claimed` from `unaddressable`, both making no request and both
  storing `NOT_ATTEMPTED`, and that indistinguishability **is** issue #207.

  **The first run (2026-09-08, 124 + 60 records) found every served body
  well-formed** — 0 non-object and 0 undecodable across the four JSON
  endpoints, 0 `not-xml` at `efetch`, and 0 empty at all five (CrossRef 74,
  EuropePMC 124, PubMed efetch 60, OpenAlex 74, ClinicalTrials.gov 55 bodies
  served; `pubmed_efetch` is XML, so "non-object" is not a category it has) — so no coercer added by PR #208 was observed to fire, and its
  *"nothing stored moves for a well-formed body"* is now measured rather than
  assumed. Read every share below with issue #212: two `SRC:PMC` strata
  contributed no record and a third kept 4 of 20, so the draw is MED+PPR plus
  four `PMC/2014` records — 60 + 60 + 4.

  Also measured: `hasResults` absent in **0 of 55** CT.gov bodies, which
  settles issue #210 in favour of the existing `False`; `unaddressable` **0 of
  124** and `neither` source answering **0 of 124**, which are issues #207's
  and #204's own populations and argue against both schema changes; the
  accession cap truncating **8 of the 30** papers in the 60-record trial draw
  that named an accession, against a partly-answered check of **1 of 30**, which are issue #206's two halves and reverse its emphasis; and
  the first non-200 this sampler has ever recorded, a single CT.gov 404 of 56
  probes, leaving every `_ORDINARY_STATUSES` set empty as before.

  **The largest finding is issue #188's, which was blocked on exactly this
  draw**: 43 of 124 records (34.7%), and 43 of the 53 claiming `inEPMC: Y`
  (81%), carry no `pmcid` and are addressed by the record's bare `id` — a URL
  that 404s, three of three probed, against a `pmcid` address serving 53 kB.
  All 84 such records in a 150-record `SRC:MED` draw are NCBI Bookshelf
  chapters, and a `bookid` is not addressable through `fullTextXML` either
  (three of three), so there is no full text to recover and the remedy is to
  stop asking. The `PPR` half of the same expression is confirmed
  load-bearing: 75,841 `SRC:PPR AND IN_EPMC:Y` records (2026-09-08; the 75,760
  quoted for #184 is the earlier draw of the same population), 50 of 50 sampled
  carrying no `pmcid`, and their `id` serves.

  Every new population reports ERROR rather than a share when it has none and
  can **flip the exit code on its own**, which is what
  `test_each_rider_populations_verdict_reaches_the_exit_code` pins — they are
  ANDed into two names rather than six. The shape term's first test
  passed for the wrong reason — with every probe 404ing the rider terms fire
  together — so its fixture now fails one endpoint only; the three
  record-level terms no fixture separates from the probe-level `is_reportable`
  are pinned on the wire instead.

  **PR #213's own review found the instrument reproducing three defects it
  exists to measure, and four guards pinned by nothing.** Every one is now
  mutation-verified — 24 edits, 24 killed.

  *Reported as the remote's fault when it was the script's.* A non-object
  EuropePMC 200 came back `no-record`, a category documented as EuropePMC
  answering and holding nothing, where bmlib refuses such a body at
  `_request_json` and stores `FullTextStatus.SEARCH_FAILED` — a loud failure
  read as a quiet absence, inside the denominator #207 and #188 are decided
  on. `observe_body` wrapped `resp.json()` in a bare `except Exception`, so a
  response object the script was wrong about printed a **valid** JSON body as
  `not-json`: `_report_swallowed_exception`'s defect one layer up, now split
  the same way, with the instrument's own kind, an ERROR line and an
  exit-code term. And `draw_records` read the envelope through
  `.get("resultList", {}).get("result", [])` — the idiom `_json_object`
  replaces, which printed *"unreadable body"* for a `resultList: null` that
  decoded perfectly — with the record loop outside the `try`, so a
  wrong-typed element raised out of `main` and discarded every paced request
  the run had already spent. It reads through `_epmc_records` now, and
  coerces each identifier, a mistyped one having been truthy enough to probe.

  *Measured on a population that was not there.* `shapes_reportable`'s whole
  floor was `bool(shapes)`, so one served body out of 180 printed `100.0%`
  with no interval while the status table above honestly reported the
  endpoint failing 99.4% of its probes — a non-200 is the measurement for
  that table and a hole for this one, so the module's own threshold now
  applies to it, and each top-level row carries its Wilson interval.
  `addressing_reportable` accepted a wholly `no-record` population, printing
  *"a full-text request would be made for 0 of 180"* at exit 0 — every drawn
  record came from that same API, so that is the lookup failing, not a
  finding. `_xml_kind` folded into `xml` the one efetch branch that is
  **silent** — a body that parses and carries no `PubmedArticle`, which is
  NCBI's error envelope and every Bookshelf PMID, so #188's own population —
  and it is now `no-citation`. `TrialCheck.answered` counted HTTP 200 where
  bmlib counts *"did `_check_trial_results` return non-`None`"*, inflating
  `complete` and deflating the two rows #206 turns on, and it is the
  wrong-typed-boolean shape `_json_bool` exists for. A draw thinned short of
  emptying a stratum reached no exit-code term at all.

  *Types.* `UNADDRESSED_CATEGORIES` names the complement so a sixth category
  must choose a side — `FullTextStatus.is_refusal`'s rule, which
  `ADDRESSED_CATEGORIES` was not following; `UNMEASURED` replaces a literal
  decided at seven sites across two vocabularies; `_THROTTLE_STATUSES` is
  shared with `probe`, an `http-429` having satisfied every clause and put a
  throttled probe into the failure share as a *failure*; `TrialCheck` gained
  the counter ordering that was its whole meaning in prose; `BodyShape`
  builds `fields` through a dict, and refuses a decoded object body carrying
  no category.

  *Prose.* Four claims were factually wrong and are corrected here and in
  `CLAUDE.md`, `HANDOVER.md`, `ROADMAP.md` and the manual: the draw is 60 MED
  + 60 PPR + **4 `PMC/2014`**, not "MED+PPR", which the report's own "7
  strata" says; `DEFAULT_TARGET`'s comment claimed the default *is* the
  measured draw when the run kept 124 of 180 — the invocation is
  re-derivable and the count is not, and EuropePMC's live search makes the
  draw itself unrepeatable either way; `draw_records`' contract promised at
  least `target` records "when every stratum answers", which that run had;
  and the module docstring's exit contract did not say a clean run now exits
  1. *"Every count is 0 today"* beside the not-served label was made false by
  this run's single CT.gov 404.

- **A stratum that answers and contributes no record is a hole too** (issue
  #212, found by the run above). `DrawnRecord` refuses a record carrying
  neither a DOI nor a PMID, correctly — `analyze()` accepts nothing else — and
  a `SRC:PMC` record carries neither, its only identifier being the PMCID. So
  `PMC/2024` and `PMC/2004` drew twenty records apiece and kept none, while
  the report read *"124 records over 7 strata"* with `failed_strata` empty and
  the run exited `0`: a source-and-year spread the sample does not have, which
  is the thing `summarise_draw` exists to prevent. The existing guard could
  not see it because it tests the *page*, and the loss happens one level down.
  `Draw.unusable_strata` names such a stratum, `summarise_draw` reports it as
  an ERROR, and the exit code carries it — so **the script now exits non-zero
  on a clean run** until issue #212's choice of population is made, which is
  honest and is the reason it is worth making.

- `_atomic_write` is promoted out of `fulltext/cache.py` into a new
  top-level private module, `bmlib/_atomic.py`, and is now
  `atomic_write` — the leading underscore moves to the module, matching
  `scripts/_sampling.py`. It was promoted rather than copied because the
  four load-bearing details in its docstring (the `fsync`, the UUID in the
  temporary name, the 0666 mode, the guarded cleanup) were each earned by
  #70's review, and that is exactly the knowledge that must not exist in two
  copies free to drift. Nothing public moves and the module depends on the
  standard library alone. Two things change for anyone reading logs: the
  cleanup's DEBUG line now logs under `bmlib._atomic` rather than
  `bmlib.fulltext.cache`, and its message drops the word "cache" now that
  the helper serves two packages — so a filter keyed on either the logger
  name or the old text needs updating.

- `tests/test_atomic.py` is new. The four load-bearing details stay pinned
  at the two call sites, where the behaviour is delivered; what the helper
  gained a test file for is the handful of guarantees no call site can see —
  the 38-character temporary-name overhead that `fulltext.cache`'s filename
  cap is arithmetic over (its own test has 41 characters of slack, so it
  cannot catch the two drifting apart), and the exception the caller gets
  back.

## [0.10.0] — 2026-08-15

**One family, seven issues: a sync day that reported success it did not
have.** `sync()` writes `status='completed'` to `download_days`, and
`_days_needing_fetch()` does not offer that day again once it is past — so
every one of #88, #89, #90, #91, #95, #98 and #99 lost the day's records
permanently rather than losing a request, with nothing logged above INFO.
Three kinds of cause, closed in three rounds, each round raised by the review
of the one before it. **The walk was never reconciled against the count the
source itself gave** (#88, reproduced on PubMed at `Count=5000` serving an
error document → `completed`, 0 records; and on OpenAlex at `meta.count`
5,000 delivering one work), and neither was the envelope it arrived in.
**A status the table did not recognise was read as success** (#89), a record
that failed to store did not fail its day (#90), and OpenAlex reported a
decode error as somebody else's problem (#91). And **a day was certified
before it had ended** (#95) — the instance needing no API malfunction at all,
firing on every ordinary run: a 09:00 cron durably lost the following 15
hours of indexing, and no reconciliation rule can see it, because the
source's own count agreed at 09:00. One rule replaces the old *today* special
case: a completed day is durable only once it was fetched at or after **12:00
UTC on the following day**, the instant day *D* has ended in every timezone.

The last round (#98, #99) is the rule **refusing to guess its own inputs** —
`DownloadDay.from_dict()` no longer substitutes *now* for an absent
`downloaded_at`, which is the most durable-looking value the rule can be
handed, and `sync()` validates its window at the entry rather than raising
`OverflowError` from inside day selection and losing the whole multi-source
run's `SyncReport`. Its own review round then found that guard checked
*values* where the dangerous inputs were *types*: `datetime` subclasses
`date`, so `date_to=datetime.now()` satisfied mypy, defeated every value
check, and on **both** ends raised nothing at all — writing
`download_days.date` values with a time component that no date-keyed lookup
can ever match.

Alongside the family, **CI now checks types** (#81). bmlib ships `py.typed`,
telling every downstream its annotations may be relied on, while CI ran ruff
alone — a downstream's own mypy run was the first thing in the world to check
them. The gate found one real defect (an efetch history-session hole
indistinguishable from a quiet day) and eighteen annotation errors.

**This is a minor bump because three changes reach a public API**, not
because anything stored moved: `DownloadDay.from_dict()` raises where it
defaulted (#98); a third-party fetcher's unrecognised status is recorded
`failed` rather than coerced to `completed` (#89), a behaviour change at the
`register_source()` extension point; and `bmlib[pdf]` floors
`pymupdf>=1.28.2`.

**The number cannot answer the data question, and here it is a real cost.**
Nothing stored moves — but **on the first run after upgrading, expect the
whole window to be re-fetched once**, because every row a previous release
wrote was written while its own day was current and none of them is durable
under the new rule (measured at 29 of 29 days for a 30-day window, per
source). It is one-off, self-correcting and idempotent (`store_publication()`
merges), but a wide window across several sources will make that run much
longer and may meet a source's rate limiter. Steady-state, the default window
now costs two day-fetches per run rather than one, which is the fix working.

### Added

- **CI checks types (#81).** bmlib ships `py.typed`, which tells every
  downstream that its annotations are meant to be relied on — a guarantee
  CI never verified, since it ran ruff only and none of `E, F, I, N, W, UP`
  catches a type error. A downstream's own mypy run was the first thing in
  the world to check them. A `types` job now runs mypy over the same
  3.11/3.12/3.13 range `requires-python` advertises (no `python_version` is
  set, so each entry checks against its own interpreter), with mypy pinned
  in the `dev` extra the way ruff is pinned in the workflow and the
  settings in `pyproject.toml`, so CI and a developer run the identical
  command. Beyond mypy's defaults: `disallow_untyped_defs` — without it an
  unannotated function is skipped in silence, so the gate would pass a file
  carrying no annotations at all, which is the exact hole `py.typed` denies
  — plus `warn_unused_ignores`, `warn_redundant_casts` and
  `warn_unreachable`. Anything deliberately unchecked carries an inline
  `# type: ignore[code]` with its reason at the site rather than a
  per-module override, because `warn_unused_ignores` reports the inline
  form the day it goes stale and would never report the override. bmlib
  has no untyped imports left — see the `pymupdf` entry under *Changed*.

### Fixed

- **`sync()` lost the whole run's report on an out-of-range input (#99).**
  `date_to=date.max` and an extreme `recheck_days` each raised
  `OverflowError` from inside day selection — the first from the loop's own
  `current += timedelta(days=1)`, the second from
  `today - timedelta(days=recheck_days)`. `sync()`'s `try` carries only a
  `finally`, so it escaped the whole multi-source run and took the
  `SyncReport` with it, before a single record was fetched and for every
  source rather than for one day. A new `_validate_window()` rejects both at
  `sync()`'s entry — before any source is touched and before the HTTP client
  is built — raising `ValueError` naming the offending parameter.
  Deliberately **not** an `except OverflowError` at the helpers: that would
  convert a caller bug into a day that quietly looks like it needs no fetch,
  which is the failure mode the rest of this family exists to remove. A
  negative `recheck_days`, until now swallowed in silence by
  `recheck_days > 0` and so delivering the opposite of what was asked, is
  rejected too. An **empty** window (`date_from` after `date_to`) is
  deliberately still accepted and now pinned by its own test: it is what the
  ordinary incremental-sync idiom produces once it has caught up
  (`date_from = last_synced + 1 day`, `date_to = today`), and it writes no
  row and claims no day. Pre-existing — the `date.max` case predates every
  rule in this family.

  Review of this fix found the guard answered a narrower question than it
  claimed, and it now **validates types as well as ranges**, on `date_from`
  as well as `date_to`. `datetime` subclasses `date`, so
  `sync(date_to=datetime.now())` satisfied every type checker and defeated
  every value check (`datetime.max == date.max` is `False`); mixed with a
  `date` it raised `TypeError` and lost the run's report, and on *both* ends
  it raised nothing at all — writing `download_days.date` values carrying a
  time component that no date-keyed lookup can ever match, so the day was
  re-fetched forever and the table filled with rows nothing reads. A `str`
  date, the type `DownloadDay.date` and `FetchResult.date` both use, escaped
  as `AttributeError`. And `recheck_days=float('nan')` slipped both range
  checks — every comparison against it is false — then disabled rechecking in
  silence, the same failure the negative case had just closed.

- **A fetcher that returned a non-`FetchResult` killed the whole run.**
  The `except Exception` around the fetcher call absorbed one
  that *raises*; one that *returns* — successfully — something without a
  `.status`, the shape a forgotten `return` produces, reached
  `_resolve_day_status` outside that handler. The `AttributeError` propagated
  through the `finally` and out of `sync()`, losing every source's
  `SyncReport` while leaving earlier days committed. `register_source()` is
  public, so the caller getting this wrong is a third party. The return value
  is now type-checked inside the existing handler's reach and recorded as a
  failed day, naming the offending type.

- **A day fetched *as* today synced as a complete day (#95).**
  `_days_needing_fetch()` re-offered `today` unconditionally and checked
  nothing about *when* a completed day had been fetched, so a day captured
  as today was stored `completed` and — being neither `today` nor `failed`
  tomorrow — was never offered again at the documented default
  `recheck_days=0`. With `sync()`'s default window of `[yesterday, today]`,
  a 09:00 cron durably lost whatever was indexed over the following 15
  hours. Nothing in the #88 family can catch it: the source's own count
  agreed at 09:00, because the walk really did deliver everything that
  existed then. One rule now replaces the special case — a completed day is
  durable only once it was fetched at or after **12:00 UTC on the following
  day**, the instant day *D* has ended in every timezone (UTC−12 is the last
  to finish it). The hour is not a safety margin: it is equally the point
  beyond which "now" can no longer fall inside day *D* anywhere on earth,
  which is why the rule *subsumes* the `today` branch rather than
  approximating it, and why the wall clock no longer *decides* whether a
  completed day is done — it is read only as an upper bound, which can move
  the answer towards a re-fetch and never away from one. Both cheaper rules
  are unsafe and not hypothetically — all three built-in sources are US-based
  (UTC−5 to UTC−8), so comparing UTC *dates* would call a fetch at 00:30 UTC
  on *D+1* durable while PubMed's own day *D* still had four and a half hours
  to run, and comparing *local* dates is up to 16 hours out for a machine in
  Sydney. Every day in a window is judged against its own boundary, not the
  window's first. A `downloaded_at` that cannot be *read* fails closed with a
  WARNING naming the row — the naive case in particular must not reach the
  comparison, since `aware >= naive` raises `TypeError` from inside day
  selection and would abort a whole sync rather than cost one merged
  re-fetch — and one that reads cleanly but sits in the future cannot be
  *true* and fails closed as well, since a restored backup or a bad RTC would
  otherwise make every affected day durable forever, which is this issue over
  again. `last_verified_at` is now read through the same kind of guard, laxer
  because only its calendar date is used: read raw, a corrupt value raised
  `ValueError` from inside day selection and killed the whole multi-source run
  before a single record was fetched, `SyncReport` and all. **Behaviour change
  to expect:** under the default window each day is now fetched once more, on
  *D+1* — two day-fetches per run rather than one, which is the fix — and a
  caller passing a window of three days or more whose run happens before 12:00
  UTC pays one more again; a run at or after 12:00 UTC pays nothing.
  **On the first run after upgrading, expect the whole window to be
  re-fetched once**: every row the previous release stored was written while
  its own day was current, so none of them is durable under the new rule
  (measured at 29 of 29 days for a 30-day window, per source). It is one-off
  and self-correcting, but a wide window across several sources will make that
  run much longer and may meet a source's rate limiter.
  `store_publication()` merges, so all of it is idempotent. This does **not**
  address late *indexing*, which is what `recheck_days` is for. 19 tests; 10 mutations, 10 caught.

- **A fetch that stopped short synced as a quiet day (#88).** Every built-in
  fetcher learns a record count before walking pages — PubMed's `<Count>`,
  OpenAlex's `meta.count`, bioRxiv's `messages[0].total` — and none of them
  compared it against what arrived. A walk that stopped early therefore
  returned `status="completed"`, `sync()` wrote the day to `download_days` as
  done, and `_days_needing_fetch()` did not offer it again once it was in the
  past (with `recheck_days` at its default): the records are permanently
  absent, with nothing logged above INFO. Reproduced on PubMed
  (`Count=5000`, efetch serving an error document: `completed`, 0 records,
  `error=None`, 11 HTTP calls) and on OpenAlex (`meta.count` 5,000, one work,
  no `next_cursor`). The comparison now lives once in
  `publications/fetchers/_reconcile.py` and applies **three rules that differ
  in kind**. A *stalled* walk — a page delivering nothing while the source's
  own count says records remain — is broken outright and carries no
  threshold; it is also the only rule that catches a history session expiring
  on the last page of a long walk, so every fetcher computes and passes it.
  *Unreconcilable* delivery — records arrived against no count at all —
  cannot be shown to have finished and so cannot complete, while nothing
  delivered against no count is the ordinary quiet day. And a walk that ended
  naturally but came up short is judged against a floor,
  `SHORTFALL_FAILURE_RATIO = 0.5`, with a smaller gap logged at WARNING,
  completed, and returned as `FetchResult.note` — which `sync()` collects
  into the new `SyncReport.notes`, apart from `errors`, since that day will
  not be retried and is otherwise invisible after the run.

  The floor rather than strict inequality is the load-bearing choice: a day
  recorded `failed` is re-offered on **every** later run, so failing on a gap
  that is benign *and permanent* re-fetches and re-merges that whole day for
  the rest of an installation's life, growing with the date range. Benign
  causes are real — a record withdrawn between search and fetch, an index
  moving under a long walk. Unlike bmlib's other thresholds, this one is
  **fixed before measurement** and says only what can be argued without data;
  #92 is the follow-up that measures the per-source distribution and tightens
  it, and until it runs `0.5` must not be read as a measured value.

  Two supporting changes. Each fetcher now **checks its envelope** instead of
  reading it through `.get()` defaults, since an HTTP-200 error body is
  otherwise indistinguishable from a day with no publications: PubMed refuses
  an efetch response that is not a `PubmedArticleSet`, carrying NCBI's own
  error text into the message and stopping the walk instead of paging on
  (10 useless requests on the measured day, of which up to 9 follow the
  stall); OpenAlex requires `results` to be a list and `meta` an object with
  a numeric `count`; and bioRxiv refuses a body carrying **neither** a
  `collection` key **nor** messages — one making no claim about the day at
  all. bioRxiv's guard is deliberately not `isinstance(data.get("collection"),
  list)`: it reports a quiet day by omitting `total`, and whether it also
  omits `collection` is unmeasured, so requiring that key risks failing every
  quiet day on every run for ever. One case stays indistinguishable from a
  quiet day — an error body carrying messages and no collection — and #94 is
  the sampler that would measure bioRxiv's real shapes and close it. And
  PubMed reconciles **delivered elements** rather than parsed records:
  efetch delivers `<PubmedBookArticle>` elements the fetcher deliberately
  skips, so counting parsed records would report a phantom shortfall on every
  day carrying a book chapter — and then re-fetch that day forever. Delivery
  counts those two element names rather than every child of the set, since
  `<DeleteCitation>` is also legal and counting it both masks a shortfall and
  stops an otherwise-empty page from registering as a stall.

  One previously-accepted OpenAlex response changes verdict: a first page
  with `"meta": null` used to complete (a guard added so it could not raise
  `AttributeError` mid-walk). It now fails. The no-crash invariant is
  unchanged and still pinned by its own test.
- **`sync()` converted a fetcher's failure into a durable success (#89).**
  The status was read through a denylist — anything not exactly `"failed"`
  became `"completed"` — so a fetcher reporting failure in any other spelling
  had that failure written to `download_days` as success. The error still
  reached the transient `SyncReport`, which is the worst combination: the run
  looks noisy while the database looks clean, and the database is what the
  next run consults. It is now an allowlist: a status that is neither
  `"completed"` nor `"failed"` is logged and recorded as failed, and named in
  `SyncReport.errors`. Failing closed is right because `register_source()` is
  a documented extension point, and a third-party fetcher is exactly the
  caller who will not know the convention. `_days_needing_fetch()` now reads
  the same way — anything that is not `"completed"` is re-offered — so a
  status the table does not recognise costs a re-fetch instead of silently
  counting as done. The validated status is typed
  `DayStatus = Literal["completed", "failed"]` from `_resolve_day_status`
  through `_upsert_download_day`, which makes writing a third value into
  `download_days` a type error; `FetchResult.status` stays a bare `str`,
  since it is a boundary value from a public extension point and narrowing it
  would break third-party fetchers under their own type checker.
- **A day whose records failed to store was recorded `completed` with an
  empty error list (#90).** `day_failed` was counted and logged per record but
  never influenced the day's stored status, and `errors` was appended to only
  when the *fetch* reported an error — so a day where every record raised was
  stored as done with `record_count=0`, never retried, and `SyncReport.errors`
  was empty. The only trace was per-record log lines plus an aggregate counter
  naming neither the source nor the day. Any store failure now records the day
  `failed` and appends `"{source}/{date}: N record(s) failed to store"`;
  retrying is safe because `store_publication()` merges. The per-record
  handler stays broad — one bad record must not lose the batch — but now logs
  the exception **type** and the day, so a `TypeError` affecting every record
  no longer reads as bad data from the source. Worth knowing: a record the
  storage layer will never accept pins its day into a retry on every run,
  loudly rather than silently.
- **An OpenAlex decode error was attributed to the wrong layer (#91).**
  `response.json()` sat outside the `try` guarding the HTTP call, so a
  malformed body escaped `fetch_openalex()` entirely and was caught by
  `sync()`'s generic handler, which logs it as "Fetcher raised". The day was
  still retried, so this cost diagnosis rather than data. Moved inside the
  guard; the other two fetchers were checked and already decode inside theirs.
  The record loop is now guarded the same way, since `isinstance(results,
  list)` passes for a list of non-objects and `_normalize` then raised out of
  the fetcher for the identical wrong-layer report.
- **Diagnostics that vanished when the message was empty.** `SyncReport`
  collected a day's error through a truthiness test, so `str(OSError())` —
  the empty string — was dropped entirely: a deterministic failure retried
  the day on every run while the report showed no errors at all. It is now an
  `is not None` test. Alongside it, the three remaining handlers that
  reported a bare `str(exc)` now name the exception type, and the bioRxiv and
  OpenAlex fetchers log their failures instead of only returning them.
- **A PubMed day with no history session synced as an empty day.**
  `_esearch()` returns `(count, web_env, query_key)` with both session
  values `str | None`, and `fetch_pubmed()` guarded only `count == 0`. A
  response carrying a count but no `WebEnv`/`QueryKey` left both `None`,
  which httpx encodes as an empty parameter — so every efetch page asked
  NCBI for `WebEnv=` and got back a document holding no `PubmedArticle`.
  Measured on a 5,000-record day: 11 requests, 10 of them useless, and a
  result of `status="completed"` with 0 records and `error=None` — a broken
  fetch wearing the shape of a quiet day, which a caller cannot tell from
  one. It now returns `failed`, naming what was missing, before any page is
  requested. Found by the type gate above, which is what the gate is for.
- **A search NCBI rejected synced as a day with no publications.** The same
  failure as above, one step earlier and past that guard. `_esearch()` read
  the count as `int(_text(root.find("Count")) or "0")`, and `_text()`
  returns `None` for an absent element as well as an empty one — so an
  NCBI `<ERROR>` document (unknown db, invalid term, throttled key: all
  answered with HTTP 200 and no `<Count>`) became a count of 0 and returned
  `completed` at the `count == 0` branch, which sits *before* the
  history-session guard. `sync` then wrote the day to `download_days` as
  done and never retried it, so the records were permanently absent with
  nothing logged above INFO. An absent or non-numeric `<Count>` now raises,
  which the existing handler turns into `failed`, and NCBI's own error text
  is carried into the message. A genuine `<Count>0</Count>` still completes.

### Changed

- **`sync()` reports a window reaching into the future.** A day
  that has not ended cannot satisfy the durability rule — which needs a fetch
  at or after 12:00 UTC on the following day — so every future day was stored
  `completed` and re-offered on every subsequent run, for the life of the
  installation, at no log level and in no field of the `SyncReport`.
  Permanent *and* invisible is the pair the shortfall rule and
  `FetchResult.note` exist to break up, so this takes the same answer: a
  `SyncReport.notes` line and a WARNING. Rejecting the window was weighed and
  refused — the past half of a window ending tomorrow is perfectly fetchable,
  and raising would discard it too.

- **`DownloadDay.from_dict()` raises on an absent `downloaded_at` instead of
  substituting now (#98).** `_parse_datetime(None)` returns *now*, which is
  the single most durable-looking value the day-durability rule above can be
  handed: a row deserialised that way reads as fetched at the latest possible
  instant, so the day is never offered again. That is #95's own failure mode
  reached from the model side, and it fails **open** while the SQL path now
  fails closed on the same column — the model must not disagree with the rule
  about what an absent value means. The column is `NOT NULL` in both DDLs, so
  a dict lacking it did not come from the database. `from_dict()` now raises
  `ValueError` for an absent *or* null value, via a new strict
  `_require_datetime()` beside `_parse_datetime()`.

  **No behaviour changes today**: `sync()` reads `download_days` with raw SQL
  and never goes through the model, which is why this was filed separately
  from #97 rather than folded into it. The guard exists so that wiring the
  model onto the selection path later cannot inherit a fail-open default with
  nothing to catch it.

  Two things are deliberately *not* changed, both pinned by tests so they are
  not later "tidied" into consistency: the dataclass **default** still stamps
  now, because a freshly constructed `DownloadDay` describes a fetch that has
  just happened; and `from_dict()` does not re-judge a timestamp it can read
  — a naive or future value deserialises fine, since faithful deserialisation
  is the model's contract and usability is the rule's. `Publication`'s
  `created_at` / `updated_at` keep the old defaulting for the same reason:
  nothing decides whether work may be skipped from them.

  Review of this fix found the advertised contract was not the delivered one.
  `_require_datetime()` delegated to `_parse_datetime()`, so a non-`str`
  escaped as **`TypeError`** out of `fromisoformat` — a caller writing the
  documented `except ValueError` got an uncaught crash — and an unreadable
  string reported `Invalid isoformat string: ''`, naming neither the column
  nor the row. A plain `date` was the live trap: `isinstance(datetime_value,
  date)` is true but the converse is not, so it looked accepted and was not.
  Every rejection is now a `ValueError` naming the field. Nothing here could
  fail open — the durability rule refuses all of these values — so this is a
  contract fix rather than a safety one.

- **Eighteen annotation errors fixed** alongside the gate, none of which
  changes behaviour. The gate reports 20 errors in 10 files against the
  previous release; two are the PubMed defect above, and these are the rest.
  Nine were one decision: a `**kwargs: object` bag splatted into a callee
  that still has a typed named parameter *the call does not itself fill*
  cannot be checked — `object` is the stricter annotation and that is
  precisely why it fails, since a parameter declared `str | None` will not
  accept an `object`. Four such bags become `Any`; the eighteen that fill
  every named parameter, or are only inspected or forwarded untyped, keep
  `object`. (Being splatted is not on its own the trigger: `LLMClient.chat`
  and `LLMClient.embed` are splatted and correctly stay `object`.)
  `_FallbackLoader.get_source()` declared `tuple[str, str, callable]`,
  naming the builtin *function*, so that element asserted nothing; it is
  narrower than jinja2's `Optional[Callable[[], bool]]`, since this loader
  always supplies both, and is now spelled `Callable[[], bool]`.
  `QualityTier.__lt__` and a helper in `BiasRisk.from_dict` carried no
  annotations at all, and `__lt__` now narrows with `isinstance` rather
  than `self.__class__ is other.__class__` — identical on every possible
  argument, an `Enum` with members being unsubclassable. The OpenAlex
  fetcher's `cursor` is declared `str | None` (inferred `str`, it made
  `while cursor is not None` read as always-true and the return below it
  dead), a redeclared `result` in `text_utils.py` is annotated once, and a
  stale `# type: ignore[arg-type]` in `retractions.py` that `hasattr`
  narrowing had made unnecessary is gone. The remaining two are the untyped
  `fitz` import, fixed by the `pymupdf` change below rather than suppressed,
  and `_reject_unusable_stream()`'s `TextIOBase` guard, which is
  `# type: ignore[unreachable]` with its reason at the site — the annotation
  is a request and the guard exists for the caller who ignores it.
- **`bmlib[pdf]` now requires `pymupdf>=1.28.2`, and the converter imports
  `pymupdf` rather than the legacy `fitz` alias.** PyMuPDF added `py.typed`
  in 1.27.1, but writes it only into the `pymupdf` package — the modules
  copied into `fitz/` are never covered — so importing the alias costs a
  `# type: ignore[import-untyped]` that no future release can retire, and
  that ignore switches off type checking for all of `pdf_converter.py`.
  Measured: under the alias mypy does not report a call to a non-existent
  PyMuPDF attribute; under `import pymupdf` it is an `attr-defined` error.
  `>=1.27.1` is the minimum the type reason justifies (the module name
  arrived in 1.24.3); the floor is set at the then-current release instead.

## [0.9.1] — 2026-08-13

Four issues in the full-text retrieval path — #79, #68, #72 and #56 — all of
the same family as 0.9.0's: a failure that reported as a success, or a
success that reported nothing at all. Five smaller fixes found while
reviewing them are listed below with the four. Tier 1d was discarding about 95% of the free PDFs it exists to find,
because it recognised only the rarer of Europe PMC's two labels for "free";
a PDF that then failed to download was swallowed at `DEBUG`, so a caller who
asked for text and got a bare link could not tell a full disk from a
publisher 404; a bmlib defect raised by every PMC tier hid behind an
unrelated tier that still worked, degrading a whole corpus while reporting
success; and a PDF's metadata title beat the title printed on page 1, so a
typesetter's job number was stored as an article's title.

Two of these were closed by **measuring** rather than by reasoning, and both
instruments ship with the release. `scripts/sample_free_pdf_urls.py` sets
#68's log levels from observed failure rates and is the evidence behind #79's
allow-list; `scripts/sample_pdf_metadata_titles.py` built a 235-PDF corpus
(`tests/data/pdf_metadata_titles.json`) against which #56's acceptance rule
was scored — under a rule fixed before the corpus was collected. Not one of
the junk shapes issue #56 proposed appears in that corpus.

**One change moves what downstream stores**, and only one: #79 makes many
more articles come back with `pdf_url` / `file_path` / extracted text instead
of a bare link, so a corpus's stored full text is not comparable across the
upgrade and outbound traffic to Europe PMC rises. Nothing else here changes a
stored value. The single API addition, `ConversionResult.title`, is purely
additive and declared last.

### Added

- **`ConversionResult.title`** — the document's title where page 1
  corroborates the metadata's claim to it, and `None` otherwise (#56).
  Purely additive, declared last so positional construction stays stable.
  **`metadata["title"]` is unchanged** and stays a verbatim record of what the
  PDF says, junk and all: `creator` and `producer` sit beside it unmodified,
  so sanitising one key would make the dict lie about its neighbours, and a
  caller debugging provenance needs the original. Read `result.title` for the
  judged answer.

- **`scripts/sample_pdf_metadata_titles.py`** — the instrument behind the rule
  above, and `scripts/_sampling.py`, which now shares the per-host pacer, the
  clamped `Retry-After` and `wilson()` between both live samplers rather than
  letting a rule learned from a bad run exist in two copies.

  A bioRxiv attempt records the **posting day** it came from, and an unmeasured
  one also records a `cause` and an `attempts` count. Without the day, a
  resumed run could not retry what it had lost: that walk covers
  `[today-30, today-49]` recomputed from `date.today()`, so it slides a day per
  calendar day and after 20 shares nothing with the window that produced the
  journal — an unmeasured attempt stayed open by design but became
  unreachable, permanently inflating the population's unmeasured share with no
  escape but deleting the journal and losing every good row. Days owed a retry
  are now walked before the fresh window and in addition to it, so retrying old
  work never costs the run its budget for new work. `MAX_UNMEASURED_ATTEMPTS`
  bounds the tail: a retired attempt stops being offered but keeps being
  counted, and `summarise()` names how many were retried out.

- **`scripts/sample_free_pdf_urls.py` now measures the access-label
  distribution** it was already cited as the evidence for. It read neither
  `availability` nor `availabilityCode`, so a maintainer following the
  instruction to run it before changing `_FREE_PDF_AVAILABILITY_CODES` got a
  failure-rate table and no evidence either way. It counts every
  `documentStyle=pdf` entry by `(availability, availabilityCode)` and marks
  each row taken/SKIPPED — counted **before** the allow-list filters, since a
  distribution counted after it could only ever confirm it, and #79 was
  precisely a value that never appeared in what bmlib accepted.

  Three further corrections to the instrument: a 429/503 in the Unpaywall
  *resolution* phase is now unmeasured rather than invisible (that is where
  that API's limiter bites, and a throttled resolution phase printed as a
  confident rate over whatever got through first); `Retry-After` is clamped
  at a maximum as well as at zero, since an honoured `86400` is a run that
  prints nothing, gets killed, and loses every population — the same loss the
  zero clamp was reasoned about preventing; and `ProbeOutcome.ok` becomes a
  property of `cause`, because `ok=True` beside `cause="http-403"`
  constructed happily and would silently lower the rate that sets a
  production log level. bioRxiv now honours `--target`, and `main()` exits
  non-zero when any population printed `ERROR`.

### Changed

- **Europe PMC's free PDFs are now taken under their common label, not just
  their rare one** (#79). `_extract_free_pdf_url` accepted
  `availability == "Free"` only. Measured over 600 recent MEDLINE records,
  that is the rare label: of 326 `documentStyle=pdf` entries, 312 (95.7%) read
  `"Open access"` and 14 (4.3%) read `"Free"` — both the identical
  `?pdf=render` URL on the identical host. Tier 1d was silently discarding
  about 95% of the PDFs it exists to find; there is no log line for "a PDF
  entry was seen and not taken." It now allow-lists on `availabilityCode`
  (`OA`, `F`), falls back to the display string only for an entry carrying no
  code, and rejects a present-but-unknown code rather than trusting the label
  — an unknown value must under-credit, not risk a paywalled download. **This
  moves what downstream stores**: many more articles now come back with
  `pdf_url` / `file_path` / extracted text instead of a bare link, so a
  corpus's stored full text is not comparable across the change, and outbound
  traffic to Europe PMC rises, since PDFs the old code skipped are now
  downloaded.

### Fixed

- **A junk PDF metadata title no longer beats the title on the page** (#56).
  `SectionSegmenter._extract_title()` returned any truthy `metadata["title"]`
  verbatim, so a typesetter's job number won over a perfectly good large-font
  first-page line. The issue proposed a reject-list of junk shapes; ground
  truth turned out to be free — every free PDF comes from a record that
  already states the article's title — so the rule was **measured** instead:
  a metadata title is believed only where page 1 prints it. Both sides
  normalise to lowercase alphanumeric tokens (line-break hyphenation closed
  up, line numbers dropped, NFKD, combining marks removed), which absorbs
  case, the terminal period, en-dash versus hyphen, ligatures, diacritics and
  a wrapped title's line break, while rejecting a string the paper never
  states. Containment is **anchored to whole tokens**: an unanchored substring
  test matches inside a word, in the accepting direction, so a `/Title`
  truncated mid-word — which producers emit routinely — was returned verbatim
  *and* beat the font-size fallback that would have recovered the whole line.
  Anchoring changes no verdict on any of the 235 measured rows.

  Measured over **235 real PDFs** (`tests/data/pdf_metadata_titles.json`;
  Europe PMC 175, bioRxiv 60), against a rule fixed before the corpus was
  collected: **0 of 126 conclusive good titles wrongly rejected** (ceiling
  1%; 95% CI [0%, 3.0%]) and **34 of 35 junk titles rejected** (floor 80%;
  95% CI [85.5%, 99.5%]). Both rules are thresholds, so both need the
  interval and not just the point estimate — and the two answer differently.
  The junk floor holds at confidence: its lower bound clears 80%. The
  wrong-rejection ceiling does **not** — 126 rows bound that rate at about
  3%, roughly triple the 1% named, so the corpus establishes ≤3% and a reader
  should not take ≤1% as measured. The one junk title
  accepted is not junk — the PDF's title reads "Drive" where the record reads
  "Drives", so the rule sided with the document in front of it. Where a junk
  title is rejected, the font-size fallback returns *some* title in 44% of
  cases (15 of 34) and nothing in the rest — but it returns one line, so what
  it recovers is the title's **first line** (38%, 13 of 34) and **never the
  complete record title** (0 of 34). A missing title is the intended trade,
  since a junk title is asserted as fact by a document the caller trusts.

  Two findings the issue could not have guessed. **Nearly 40% of Europe PMC's
  publisher-typeset PDFs carry no metadata title at all**, so the affected
  population is smaller than it looks. And **not one of the shapes the issue
  proposed** — `.docx`, `"untitled"`, the file stem — appears anywhere in the
  235; what appears is typesetter output: bare Appligent AppendPDF job
  numbers (14 of bioRxiv's 16 junk titles), Arbortext job numbers with page
  ranges (`"ma5c03166 1..10"`), QuarkXPress's `"Layout 1"`, InDesign template
  codes, an InDesign source filename, and a journal name truncated mid-word.
  A reject-list written from the issue's examples would have caught none of
  them.

  The reject-list survives only as a **backstop** for junk the document does
  print, and exactly one member earned its place under the same rule: a title
  of fewer than three words. It rejects `"Nepal Journ"` — a journal name in a
  running header, which page 1 genuinely prints, so corroboration has nothing
  to object to — and rejects no row whose metadata title matched its record;
  the shortest genuine title measured is five words. Short article titles do
  exist in the wild, so that member's false-positive risk is bounded by the
  corpus rather than disproven, and a title it rejects still falls through to
  the font heuristic.

  **Every rejection is logged at `DEBUG` with its reason and the offending
  title.** The four reasons collapse into one `None` at the API — every caller
  asks a binary question and would discard a richer answer — so the log is
  where the operator asking "why did bmlib drop the good title on this paper"
  gets an answer. Without it, a code path whose whole job is rejecting things
  said nothing at any level.

  **Not a behaviour change for stored data**: `SectionSegmenter` has no
  consumer inside bmlib yet, and the converter's change is a new field.

- **A failed PDF download is no longer invisible** (#68).
  `_download_and_cache_pdf` swallowed a non-200 response, a failed
  magic-byte validation, and any exception, all at `DEBUG` — so with
  `convert_pdfs=True` the caller asked for text, got a bare `pdf_url`, and
  could not tell a full disk from a publisher 404. The two server-side
  causes are now reported per `(tier, cause)`, at a level chosen from a
  measured rate against a rule fixed beforehand: under 5% of attempts, a
  per-article `WARNING`; at or above it, one line per `(tier, cause)` plus
  per-article `DEBUG`. Measured with `scripts/sample_free_pdf_urls.py
  --target 150 --per-host-interval 4.0`: `europepmc` 0.7% failed (n=150, 95%
  CI [0.1%, 3.7%], 1 transport exception), `unpaywall` 64.3% failed (n=28,
  95% CI [45.8%, 79.3%], 4 HTTP 403 + 14 not-a-pdf), `biorxiv` 0.7% failed
  (n=150, 95% CI [0.1%, 3.7%], 1 transport exception). Europe PMC and
  bioRxiv had **zero** server-side failures — every one of the 18 counted
  above is Unpaywall's, and 14 of those are landing pages rather than PDFs —
  so Unpaywall's rate, whose CI lower bound is roughly 9x the threshold,
  selected the one-shot variant. The exception path (a lost network, a full
  disk) is separate and needed no measurement: it fails every article once
  it starts failing, so it is one-shot per `(tier, exception type)`
  regardless of the rate rule. `_save_pdf_to_cache` now returns
  `tuple[str | None, Literal["saved", "write-failed", "not-a-pdf"]]` so a
  failed cache *write* is reported as a write failure rather than blamed on
  the publisher's bytes. `FullTextCache.save_pdf`'s own magic-byte rejection
  drops to `DEBUG` with it: at `WARNING` it emitted a line per article for
  the dominant measured failure — Unpaywall landing pages, 14 of 28 probes —
  behind a message promising the report was one-shot, defeating the one-shot
  for the very cause the 5% rule selected it for.

  Both keys are built from a bounded `origin` — `"europepmc_pdf"`,
  `"unpaywall"` or `"known_source"`, written out at each of the three call
  sites — rather than from `result.source`. For Tiers 1d and 2 those
  coincide, but a Tier 0 `source` comes from the fetcher's
  `FullTextSourceEntry`, and OpenAlex derives it from the location's venue
  display name: one distinct, remote-data-derived string per journal or
  repository, which would turn "reported once" into one warning per article
  over a bulk sync. The source still appears in the message, so the first
  report names the specific venue. The message says the report is one-shot
  without asserting the failure is common: #79 makes `europepmc_pdf` the
  dominant emitter, and Europe PMC measured zero server-side failures.

- **A bmlib bug no longer hides behind a tier that still works** (#72).
  `_TierFailures.describe()` is consulted only on total exhaustion, so an
  `AttributeError` raised by every PMC tier — the shape a `JATSArticle` API
  change takes — with Unpaywall still healthy silently degraded a whole
  corpus from structured JATS to bare links, reporting success throughout.
  `_TierFailures` gains an `on_bug` callback fired at the moment a
  defect-shaped exception is swallowed, not at an exit: every exit-based
  alternative is the defect itself, since the next early return would
  silently re-break it. `_BUG_TYPES` deny-lists `TypeError`,
  `AttributeError`, `NameError`, `KeyError`, `IndexError` — a deny-list
  because the legitimate failures are varied (`FullTextError`,
  `httpx.HTTPError`, `OSError`, ...) while the always-a-defect set is small;
  `ValueError` and `SyntaxError` are deliberately excluded, since
  `json.JSONDecodeError` *is* a `ValueError` and
  `xml.etree.ElementTree.ParseError` *is* a `SyntaxError`, so either would
  misreport an ordinary malformed remote response as a bmlib defect.
  `WARNING`, once per `(service, exception type)` — a defect that hits one
  tier hits it for every article, so per-article would be unreadable exactly
  when it mattered, but a second, different defect still gets its own line.
  `on_bug` is a mandatory field, not an optional one: an unwired callback is
  not a quieter channel but total silence, since `describe()` is read only at
  the exit this case never reaches. `_TierFailures.unreported()` is the
  deliberate opt-out for direct helper calls and tests.

- **A malformed `fullTextUrlList` is skipped, not reported as a bmlib defect.**
  `_extract_free_pdf_url` iterated `.get("fullTextUrl", [])`, which is `None`
  rather than `[]` for a key present with a JSON null, and the resulting
  `TypeError` is a `_BUG_TYPES` member — so Europe PMC's malformed bytes were
  reported as a defect in bmlib *and* spent the one-shot `bug:TypeError` slot
  a later genuine defect needs. `_entry_is_free` guards its own two reads the
  same way; this is the container one level up.

- **A cache-write failure is reported per cause, not per site.** The key was
  the bare literal `"cache-write"` while `_warn_once`'s own documented rule is
  to name the cause. Both writers catch bare `Exception` and funnel here, so a
  transient `OSError` early in a run permanently silenced a genuine bmlib
  `TypeError` inside `save_pdf` — held at `DEBUG`, which is the failure mode
  #72 exists to fix — and, in the other order, presented a type error to the
  operator as a full disk.

- **An unquarantinable cache entry is reported** — the last swallow-to-`DEBUG`
  of a bmlib defect in `fulltext/service.py`. The consequence is permanent:
  the corrupt entry stays in the lookup path, so the per-article "could not
  read the cached full text" warning repeats every run for that article for
  ever, and an undecodable HTML entry keeps hiding a good PDF behind it. The
  operator saw the symptom on every run and never the cause.

- **A failing text extraction is no longer reported as a failed download.**
  `_attach_pdf_text` ran under `_download_and_cache_pdf`'s handler, after
  `result.file_path` was set, so an exception escaping it produced "there is
  no file and no extracted text" about an article whose file was cached and on
  the result — and a defect-shaped exception was filed as a transport fault.
  It now reports as the defect it is and keeps the cached PDF, since the
  download did succeed.

## [0.9.0] — 2026-08-10

Five fixes, every one of them in the full-text retrieval path and every one of
them the kind a bugfix release exists for: a failure that looked like a
success. A headline 0.8.0 addition — the stdlib-only `SectionSegmenter` —
turned out to be unreachable for anyone who installed core bmlib; an exhausted
retrieval chain returned a result byte-identical to a paywalled paper's; a
cache file truncated by a full disk was served as a complete article forever
after; one corrupt entry aborted a whole bulk sync; and a cache directory that
could not be created killed `FullTextService` construction outright, on a run
that would have succeeded without a cache at all.

None was found by a failing test. Three came out of reviewing the previous fix
in the chain — #70 and #71 from #67's, #75 from #74's — and #64 from
smoke-testing the published 0.8.0 wheel in a venv holding nothing else.

**Nothing stored moves.** No score, no parsed value and no cached content
changes shape, so unlike 0.6.0 through 0.8.0 — which each moved stored values,
compounding — this release needs no re-sync. The only new output is log lines,
and a retrieval that succeeds without a cache fault emits none of them. A
cache that cannot be written to or read back now warns on a run that otherwise
succeeds, which is the point of those two fixes.

**A minor bump, for a release that is only bugfixes.** Three of the fixes
change a public API — `save_html`/`save_pdf` raise where they used to write a
partial file, `sanitize_identifier()`'s output moves for a long identifier,
and `FullTextService.cache` is now nullable. "Nothing stored moves" is a
statement about *data*, not about the API, and bmlib's downstream pins are
written on the convention that a minor bump is the one that may change the
API. A patch number would have delivered all three to anyone on a `<0.9.0`
range with no decision on their part.

**Four API notes.** `save_html`/`save_pdf` now raise `OSError` where they
previously wrote a partial file — a break for a *direct* `FullTextCache`
caller only, both `FullTextService` call sites having already reported a
failed cache write. `quarantine()` is new. `sanitize_identifier()` caps its
readable prefix at 160 characters, and this one reaches every caller rather
than only a direct one, since `fetch_fulltext()` builds its cache key through
it: an entry cached under a longer identifier is orphaned and re-fetched once.
The fourth reaches anyone who dereferences the attribute:
**`FullTextService.cache` is now `FullTextCache | None`**, so
`service.cache.clear()` wants a `None` check.
Because bmlib ships `py.typed`, a downstream running mypy or pyright sees a
new error on that line even though bmlib's own ruff-only CI does not.

**One note for operators.** #70 closes the window in which a truncated cache
entry is *written*; it does not detect one already on disk, and a truncation
of English-language prose usually lands on an ASCII boundary and decodes
perfectly. A cache written by an older version is best cleared once.

### Added

- **`fulltext` extra** (`pip install bmlib[fulltext]`, httpx), included in
  `all`. The manual previously sent readers to `bmlib[publications]` — a
  publication-ingestion extra — for a PDF segmenter. `pdf` stays separate:
  bundling pymupdf would duplicate an existing extra and drag a ~20 MB binary
  wheel onto anyone who only wants JATS retrieval. `publications` and
  `transparency` keep their own httpx, so no existing install changes.

### Changed

- **`FullTextService.cache` is now `FullTextCache | None`** (#75). It is `None`
  only when the `cache` argument was omitted *and* the default could not be
  built — a caller who passes a cache always gets it back. Code that calls a
  method on the attribute (`service.cache.clear()`) needs a `None` check, and
  because bmlib ships `py.typed`, a downstream running mypy or pyright will
  see a new error on that line even though bmlib's own CI, which runs ruff
  only, does not. Flagged separately from the fix below because the break is
  latent: it never fires on a developer machine or in CI, only in the broken
  environment where the operator already has a problem, and there it turns a
  `FileExistsError` naming the cache directory into an `AttributeError` far
  from its cause.

### Fixed

- **A total full-text retrieval failure no longer reads as "no free full
  text"** (#67). `fetch_fulltext()` wraps each of the swallowers on its path
  in `except Exception` that logs at `DEBUG` and moves on — right in itself,
  since an unreachable Unpaywall must not cost the DOI fallback — but the only
  `WARNING` on the path sat inside the `if abstract_only is not None:` branch,
  so the *more* complete the failure, the quieter it got. A caller who had
  lost the network, hit a bmlib bug or misconfigured the service received
  `source="doi"`, `html=None`, `content_kind="none"` for every paper in a
  corpus — byte-identical to the legitimate outcome for a paywalled paper —
  with nothing above `DEBUG` to say so. Attempts on the tier chain are now
  accounted for — the download half of the PDF tier is deliberately not, since
  every one of its call sites returns immediately after it and it could never
  feed the report (#68) — and the warning moved out to cover every
  empty-handed exit, sorting what happened into the two buckets that read
  differently: `3 attempts failed (ConnectError)` is a broken network,
  `3 sources had nothing` is an ordinary paywalled paper, and
  `TypeError`/`AttributeError` among the failures is a bug. `FullTextResult`
  is unchanged, and a successful retrieval emits no exhaustion warning.

- **An unreachable source no longer counts as an absence** (#67). Two things
  made a broken chain look like a paywalled one even with the report above.
  Both resolvers signalled an HTTP failure by *returning* what an empty result
  set returns, so a Europe PMC or NCBI outage was counted as nothing having
  happened. Both now raise, but only one raises to its caller: the search
  resolver's `FullTextError` reaches the callers that already caught it, and
  they record the fault, while the ID converter's is caught by its own handler,
  which records the fault and still returns `None` — a caller that already
  holds a free-PDF URL by that point must not be made to pay for the converter
  being down. And `FullTextError` was raised alike for `Unpaywall HTTP 503`
  and `DOI not found in Unpaywall`, so an outage and a paper nobody serves for
  free produced byte-identical summaries. The absences now raise
  `FullTextUnavailableError`, a subclass, so nothing that catches
  `FullTextError` is affected; it is an internal signal and never escapes
  `fetch_fulltext()`. An article 404 is an absence from
  *every* source — Europe PMC, NCBI, Unpaywall and a fetcher-supplied URL
  alike, where all four used to raise the same `FullTextError` a 5xx did —
  since a stored source URL going stale is ordinary, and counting it as broken
  inflates the one bucket the summary asks the operator to act on. A 404 from
  a *search* endpoint stays a fault: Europe PMC answers "no such paper" with
  HTTP 200 and an empty list, so a 404 there means the API path is wrong.

- **A call whose identifiers all failed is no longer told it gave none**
  (#67). With a `pmc_id` or `fulltext_sources` but no `doi`/`pmid`, an
  exhausted chain raised `FullTextError("No identifiers provided")` and
  skipped the summary entirely — the same misdirection as the bug above, on
  the one path with no result to return. It now reports the failures and says
  what was actually missing.

- **A cache that cannot be written to says so, once** (#67, same file).
  `_cache_html` swallowed every exception at `DEBUG`, so a read-only cache
  directory or a full disk meant the whole corpus was silently re-fetched over
  the network on every run, permanently. The first failed write now emits a
  `WARNING` naming what was raised; later ones stay at `DEBUG`, since the
  cause is a property of the directory rather than of the article — the
  one-shot pattern the missing-`bmlib[pdf]` warning already used. HTML and PDF
  writes share that one warning: the PDF write was folded into the download's
  own handler, so it was reported as "PDF download failed" and never reached
  the warning at all — leaving a corpus served mostly by Unpaywall, which
  never writes HTML, completely silent.

- **A truncated cache file is no longer written** (#70, found reviewing #67's
  fix). `save_html` and `save_pdf` wrote with a bare
  `write_text`/`write_bytes` and `get_html` read back with no validation, so a
  disk that filled mid-write — one of the two causes the warning above names —
  left a truncated file that decodes perfectly and was then returned as
  `content_kind="fulltext"` from `source="cached"` on every later run, with no
  log at any level: `quality/` would score a paper whose Methods and Results
  do not exist. Strictly worse than #67, which lost data in a shape resembling
  absence. Both writes now go to a uniquely-named temporary file beside the
  target and are published with `os.replace`, so a failed write leaves the
  previous entry or nothing. The headline says *written* deliberately: this
  closes the window rather than detecting an entry already truncated on disk,
  and a real truncation of English-language prose usually lands on an ASCII
  boundary and decodes fine, so `clear()` is the remedy for a cache an older
  version wrote. Several details are load-bearing, and each has a named test
  except `O_BINARY`, which no run off Windows can observe:
  the `fsync` before the replace is not durability theatre — under delayed
  allocation the `write(2)` that `flush()` issues returns success and ENOSPC
  reaches userspace only at `fsync`, so without it `os.replace` would publish
  a file whose blocks were never written; the temporary name carries a UUID,
  because the loser of a race between two processes would otherwise unlink the
  winner's in-flight temp file and leave neither having cached anything;
  `O_BINARY` is added where the platform has it, since a descriptor `os.open`
  leaves in the CRT's default text mode would rewrite every LF in a cached PDF
  as CRLF on Windows; the mode is 0666 filtered by the umask — exactly what
  `write_bytes` requests, and neither `tempfile.mkstemp`'s 0600 nor 0644,
  both of which silently break a cache directory shared between users; and the
  cleanup's own `unlink` is guarded so it cannot replace the exception it is
  tidying up after. `sanitize_identifier` now truncates its readable prefix,
  since the temporary name is 38 characters longer than the entry's and a long
  identifier would otherwise fail a write that used to succeed. `save_html`
  and `save_pdf` now raise `OSError` where they previously wrote a partial
  file — both call sites in `FullTextService` already report a failed cache
  write, so a retrieval is unaffected, and both docstrings carry a `Raises:`
  section for direct callers.

- **A corrupt cache entry no longer aborts the run** (#71, same review).
  `_check_cache` was called unguarded and `get_html` does a bare `read_text`,
  so an entry truncated mid-multibyte-sequence raised `UnicodeDecodeError`
  straight out of `fetch_fulltext()`: it broke the documented
  `FullTextError`-only contract, contradicted #67's own new bullet that a bad
  cache does not fail a retrieval, and was a hard stop where re-fetching over
  the network was available — one bad file made a paper permanently
  unfetchable and took a bulk sync down mid-corpus. A cache *read* is now
  best-effort exactly as a cache write is. The guard is deliberately broad: a
  decode failure is only the shape it was reported in, and a file the process
  cannot read raises `OSError` instead, so narrowing it to `UnicodeDecodeError`
  restores the bug — pinned by its own test after mutation testing found the
  first cut survived that narrowing. It reports the exception type as well as
  its message, so a bmlib bug does not read as an ordinary bad file. Warned
  per article rather than once per service, unlike the write warning above: an
  unwritable directory is a property of the directory, an unreadable file is a
  property of that file. The unreadable entry is not deleted but **moved aside**
  to a `.corrupt` name by the new `FullTextCache.quarantine()`: leaving it in
  place healed only when the re-fetch happened to return JATS full text, since
  an article served as a PDF never rewrites the HTML entry and the undecodable
  entry is read first — so it hid the freshly cached PDF behind it and the
  article warned and re-downloaded on every run, forever. `delete()` and
  `clear()` now also remove an entry that is not a regular file, which is the
  corrupt shape an operator is most likely to meet and the one both of them
  previously failed on.

- **A cache directory that cannot be created no longer aborts construction**
  (#75, found reviewing PR #74). `FullTextCache.__init__`'s three `mkdir`
  calls were unguarded and ran inside `FullTextService.__init__` whenever no
  cache was passed, so a file standing where the cache directory should be —
  or a read-only parent, or a full disk — took down a run that had every
  chance of succeeding without a cache. It was the last place *`FullTextService`
  touches the cache* that was not best-effort: a failed write already warned
  once (#67) and a failed read already fell through to the network (#71). The
  default construction now warns once, naming what was raised, and leaves
  `service.cache` as `None`; retrieval proceeds and caches nothing. A
  `FullTextCache` constructed *directly* still raises — that caller asked for
  a cache specifically, and degrading would return an object whose every
  method then failed one at a time instead of failing once at construction.
  The scoping in that first sentence is meant literally: `FullTextCache`'s own
  methods are unchanged and still raise to a direct caller, so "the cache is
  best-effort" is true of the service, not of the class.
  The warning says what the degraded run costs rather than only that it is
  degraded — a PDF is fetched *into* the cache, so with no cache there is no
  download at all and a PDF-only article comes back as a bare URL. That is
  lost content, not merely repeated traffic, and an operator told only that
  "nothing will be cached" would go looking for a network fault. It names
  `cache=FullTextCache(cache_dir=...)` as the remedy, as the missing-`bmlib[pdf]`
  warning already names its extra.
  The guard catches `RuntimeError` as well as `OSError`, because
  `_default_cache_dir()` runs before any `mkdir` and calls `Path.home()`,
  which raises the former where there is no `HOME` and no passwd entry — an
  ordinary distroless container — so `except OSError` would have fixed the
  reported shape and left the same defect one layer up. It is not
  `except Exception`: inside that one constructor `RuntimeError` has exactly
  one *source*, so the guard stays narrow enough that a bmlib bug still
  surfaces as one — pinned by a test that raises a `ValueError` from the
  constructor and demands it escape, since widening a guard catches strictly
  more and no test that merely uses the cache could fail on it.
  `FullTextService.__init__`'s `Raises:` section, which documented only
  `ImportError`, becomes accurate rather than needing a new entry. One log
  line changes: `_download_and_cache_pdf`'s `self.cache` check was dead code —
  `FullTextCache` is always truthy and `self.cache` could not be `None` — and
  reaching it now would have printed "no identifier was given" when an
  identifier had been given, so the two conditions are split. The no-cache one
  logs at `DEBUG`, the construction warning having already named that exact
  consequence, and unlike its sibling it is *not* gated on `convert_pdfs`: the
  download is skipped either way, so `file_path` is lost even for the caller
  who turned extraction off precisely because they wanted the file.

- **`bmlib.fulltext` imports on a core install** (#64). `fulltext/__init__.py`
  eagerly re-exported `service`, whose top-level `import httpx` was the last
  unguarded optional import in bmlib — and since importing a submodule imports
  its parent package first, it gated everything beside it. Measured against the
  published 0.8.0 wheel in a venv holding only `bmlib`, `jinja2` and
  `markupsafe`, **one fresh interpreter per module**: **ten** modules across two
  packages raised a bare `ModuleNotFoundError`. All seven of `bmlib.fulltext.*`,
  including the pure-dataclass `models` and the stdlib-only `SectionSegmenter`
  — one of 0.8.0's headline additions, documented as standalone and making no
  HTTP request — plus `publications.fetchers.{pubmed,biorxiv,openalex}`, which
  borrow one dataclass from `models` and take an injected HTTP client rather
  than importing httpx themselves. `FullTextService` and `FullTextError` now
  resolve through a PEP 562 `__getattr__`, as `bmlib.context_processor` already
  does for its LLM-backed half; the public API and `__all__` are unchanged, and
  the same probe now reports **69 importable, 0 not**. What deferring adds over
  the guarded import below — which restores importability by itself, as
  mutation testing showed — is that `import bmlib.fulltext` does not load
  `service` at all, so no future top-level import in that module can gate the
  parser, the models or the segmenter again.

- **Constructing `FullTextService` without httpx names the extra.** The import
  moved out of the module top level into `_require_httpx()`, called first thing
  in `__init__` so the failure lands at construction rather than on the first
  request, and again in `_http_get` where the client is actually built. The
  module is deliberately **not** stored on the instance: a module object cannot
  be pickled, so holding one would have broken handing a configured service to
  a process pool, and reading it back as instance state would let anything that
  reached `_http_get` without running `__init__` fail with an `AttributeError`
  that the tier chain swallows at DEBUG. The check is the first statement, so a
  failed construction leaves no cache directory behind.

- **A broken httpx is no longer reported as an absent one.** `except
  ImportError` also catches the `ModuleNotFoundError` a *present* httpx raises
  for its own missing dependency, so the message now reports what was actually
  raised — `httpx is required for full-text retrieval, but importing it failed
  (…). Install with: pip install bmlib[fulltext]`. Asserting the cause instead
  prescribed a `pip install` that answers "Requirement already satisfied" and
  changes nothing, leaving the reader to run it, see success, retry and hit the
  identical error. This is the reasoning `_attach_pdf_text` already spells out
  for the analogous PyMuPDF case.

- **`dir()` on `bmlib.fulltext` and `bmlib.context_processor` no longer hides
  the submodules.** Both `__dir__` implementations returned `__all__` alone,
  which added the two deferred names while dropping `cache`, `models`,
  `segmenter` and every dunder — breaking REPL completion for
  `bmlib.fulltext.models` and shrinking `inspect.getmembers()`. They now return
  the union. Resolved lazy names are also bound into `globals()`, as PEP 562
  recommends, so repeat access skips `__getattr__` entirely.

## [0.8.0] — 2026-08-08

Phase 2 of the bmlibrarian port, complete — four ports in one release. A new
pure-stdlib `bmlib.citations` numbers and formats reference lists in four
styles; `SectionSegmenter` turns a PDF's text lines into typed sections;
`CochraneAssessor` becomes the quality pipeline's Tier 4, condensing an
oversized paper to an evidence digest rather than truncating it; and the
PubMed fetcher grafts on `<GrantList>` and `<AffiliationInfo>` as child rows
while ending the silent truncation of every title that carried markup.

Everything is additive, so a minor bump. But **three of the four move stored
values**, and they compound: the PubMed change alters every synced title and
abstract, a Cochrane-enriched assessment reports different bias domains, and
a PDF that previously "converted" to empty text is now a failure. Anything
persisting these should re-sync or accept a mix; each entry below says what
moved.

### Added

- **`bmlib.citations`** — citation-marker parsing, four citation styles, and
  reference-list building, ported from bmlibrarian's `writing` package
  (Phase 2 row 4 of the porting analysis). `parse_citations()` and friends
  read the `[@id:12345:Smith2023]` marker format as pure functions;
  `CitationFormatter` renders references and inline citations in Vancouver,
  APA, Harvard, or Chicago style; `build_references()` /
  `format_document()` number citations by order of first appearance,
  combine adjacent markers (`[1-3]`), and append a markdown reference list,
  with document metadata injected by the caller as
  `Mapping[int, DocumentMetadata]` instead of fetched from a database. Five
  upstream defects fixed, each with a named regression test: a
  semicolon-separated author string of inverted names was shattered into
  fragments (`"Smith, John; Doe, Jane"` became four authors); marker
  validation anchored only the start, so trailing junk validated;
  author–date styles (APA/Harvard/Chicago) received numeric `[N]` inline
  citations against an unnumbered reference list; APA/Chicago author
  blocks doubled the terminal period (`"Williams, B.."`); and a
  whitespace-only author entry crashed every style's reference formatting
  with an `IndexError` (blank entries are now dropped). The app-editor
  pieces (`document_store`, `WritingDocument`, autosave/editor constants)
  were deliberately not ported.
- **PDF section segmenter** (`bmlib.fulltext.SectionSegmenter`) — Phase 2
  row 8 of the bmlibrarian port. `segment_document()` turns a PDF's text
  lines into a `SegmentedDocument` of typed, titled `Section`s, located by
  heading detection (font size against the document's median, bold as the
  rescue for body-sized headings) and an anchored pattern table covering
  every producible `SectionType`. Three content-losing upstream defects are
  fixed, each with a named regression test: everything before the first
  detected heading was silently dropped (now a `FRONT_MATTER` section at
  0.5 confidence); a heading with no body vanished along with its heading
  text (now reported with empty content); and the partial-match fallback
  compared regex *source* against the heading as literal text, which killed
  every multi-word pattern and classified a heading "A" as ABSTRACT (now an
  unanchored, word-bounded search of the same compiled pattern, at 0.7).
  Enum members no pattern could produce were not ported from upstream
  (`MATERIALS_AND_METHODS`, `CONCLUSIONS` — duplicates of the members that
  own their patterns), or were given patterns instead (`APPENDIX`); `TITLE`
  stays, reserved for callers. "Financial disclosure(s)" classifies as
  `CONFLICTS` in both numbers — the singular once sat in `FUNDING`'s list
  too, so the two numbers landed in different sections, decided by dict
  order. `TextBlock`, `Section` and `SegmentedDocument` carry
  `to_dict()`/`from_dict()` for JSON-safe persistence of a segmentation.
- **`PyMuPDFConverter.extract_blocks()`** and the `LayoutExtractor`
  protocol (`bmlib.fulltext`) — one `TextBlock` per text *line*, not per
  span. PyMuPDF starts a new span at every font change, so upstream's
  span-level extraction shattered a mixed-font heading ("2." + "Materials
  and Methods") into fragments no anchored pattern could match, and split
  sentences at every italic word. Font attributes come from the line's
  dominant span, so a superscript marker cannot restyle a line. Declared as
  a protocol rather than on the `PDFConverter` ABC so a backend that cannot
  report line geometry is not forced to fake it. Raises on a corrupt file
  rather than returning a partial list — unlike `convert()`, whose partial
  text is useful, a partial block list is indistinguishable from a sparse
  PDF.
- **Cochrane assessment agent** (`bmlib.quality.CochraneAssessor`) — Phase 2
  row 9 of the bmlibrarian port, and the producer `cochrane_models.py` has
  been waiting for since 0.4.0. `assess()` turns a title and text into a
  `CochraneStudyAssessment`: the Cochrane Handbook's five-section
  study-characteristics table plus a judgement and supporting text for each of
  the nine Risk-of-Bias domains. Text larger than the configured context is
  first reduced to an evidence digest by `bmlib.context_processor`, so the
  nine-domain judgement is always made once, over content that fits —
  enforced by measuring the digest itself rather than trusting
  `ProcessingStatus` to imply it, since a `TRUNCATED` run names the harness's
  recursion ceiling, not the size of what it produced. `condensed_from_chars`
  says when condensation happened and `condensation_status` says how it
  finished (`"completed"`, `"partial"`, `"truncated"`), because a judgement
  made over a digest — especially an incomplete one — is weaker evidence than
  one made over the paper. Truncating instead was rejected: allocation
  concealment and blinding live in Methods and attrition in Results, so a
  head-of-string cut drops exactly the evidence the domains rest on. Failure
  returns `None`, not an all-"Unclear risk" stand-in that would be
  indistinguishable from a real assessment.
- **`collapse_risk_of_bias()`** — the nine Cochrane domains reduced to the
  five `BiasRisk` domains, closing the `BiasRisk` ↔ `CochraneRiskOfBias` gap.
  The grouping is derived from each item's own `bias_type` rather than written
  out per domain; where several collapse onto one field the worst wins, with
  `unclear` outranking `low` because an unreported domain is not a clean bill
  of health. An unrecognised `bias_type` raises rather than returning a
  `BiasRisk` that looks complete.
- **`QualityFilter(use_cochrane_assessment=True)`** and a `full_text=` keyword
  on `QualityManager.assess()`. The Cochrane pass *enriches* a classification
  rather than replacing it — the classification supplies the study design,
  quality tier/score and confidence a Cochrane assessment does not produce,
  the Cochrane pass supplies the bias detail no classification tier can see —
  and attaches the full assessment to the new
  `QualityAssessment.cochrane_assessment`. Which classification depends on
  Tier 1: a confident metadata result is the base and Tier 2 is skipped, but
  an inconclusive one is not, because enriching it would return
  `study_design=UNKNOWN` at score 0.0 and confidence 0.0 with a full
  nine-domain bias table attached — worse than the Tier 2 answer the caller
  had enabled. So when Tier 1 is inconclusive and `use_llm_classification` is
  set (the default), the cheap classifier runs first and its result is the
  base. That is the common path for preprints, which carry no PubMed
  publication types at all. Neither `evidence_level` nor `confidence` is
  copied across: both are foreign vocabularies (Cochrane's `evidence_level`
  is free-form model text against the classification's Oxford CEBM, and
  `overall_confidence` describes the model's certainty about blinding and
  allocation concealment, not about the `study_design` the classification
  already supplied); both stay reachable on the attached object. A successful
  pass supersedes Tier 3 when both are requested; a *failed* pass falls
  through to Tier 3 and then Tier 2 exactly as if the flag had not been set,
  rather than returning the Tier 1 result outright — "supersedes" means "runs
  instead of, when it works", not "suppresses even on failure". With neither
  Tier 3 nor Tier 2 requested a failed pass still ends at the Tier 1 result,
  unchanged. Additive: `assessment_tier=4` is new, the flag is off by
  default, and no stored value moves.

  Six upstream defects were fixed in the port, each with a named regression
  test: `min_confidence` was accepted and never read; `success_rate` could
  only ever report 1.0, because the attempt total was incremented on the
  success path alone; judgement strings bypassed
  `RiskOfBiasJudgement.from_string()`, so a model answering `"low"` rather
  than `"Low risk"` stored an invalid value that `get_summary_counts()` then
  skipped, silently reporting eight domains of nine; `overall_confidence` was
  unclamped, so a model reporting 1.4 outranked every honest result; a reply
  carrying no `risk_of_bias` section at all was accepted and turned into nine
  fabricated defaults; and the study label was derived by
  `first_author.split()[-1]`, which reads "van der Berg" as "Berg".
- **PubMed grants and author affiliations** (`bmlib.publications.Grant`,
  `AuthorAffiliation`) — Phase 2 row 11 of the bmlibrarian port, and the last
  Phase 2 row. The PubMed fetcher now reads `<GrantList>` awards and
  `<AffiliationInfo>` affiliations, and both are persisted: two new tables,
  `publication_grants` and `publication_affiliations`, created by
  `ensure_schema()` on both backends, read back by the new `get_grants()` and
  `get_author_affiliations()`. They are child rows of a publication, following
  the `FullTextSource` precedent, so `Publication` and its `to_dict()`
  contract are unchanged; the new `FetchedRecord.grants` and
  `FetchedRecord.author_affiliations` are declared last, for positional
  stability. Affiliations are stored one row per *(author, affiliation)* pair
  rather than upstream's nested grouping — the relational shape, which makes
  "which papers have an author at this institution?" a join rather than a scan
  through nested JSON (only `publication_id` is indexed; an index suiting a
  search *by* institution is the consumer's to add) — and
  carry the author's `position` in the `<AuthorList>`, because first-author
  and senior-author affiliation are the conflict-of-interest signals and the
  name alone cannot recover the ordering.

  Both tables carry a `source` column, and storage is **replace-per-source**:
  a record's rows replace the stored rows for the source that asserted them
  and leave every other source's alone, so re-syncing PubMed cannot disturb
  what OpenAlex found. That gives idempotent re-syncs and self-correcting
  updates while letting two sources coexist — scoping by publication alone
  made the stored set depend on whichever source synced last, flip-flopping on
  every sync with no error and no warning, which matters because OpenAlex's
  API does carry funder data. `sync()` stamps the column from the record's own
  source rather than each fetcher setting it, so a new fetcher cannot forget.
  A record carrying no rows at all still leaves everything alone: an absent
  `<GrantList>` means the record did not carry the data, not that the funding
  was withdrawn. A row naming *no* source raises `ValueError` rather than
  being stored, because scoping is the whole mechanism: an unnamed row is
  unreachable, so no later sync can replace it and each one stacks a
  correctly-labelled duplicate beside it. The check is in the storage layer
  rather than left to the `NOT NULL` column because the column rejects `None`
  while `""` — the dataclass default, and so the value a forgetful caller
  actually produces — was stored happily.

  There is no UNIQUE constraint on the natural key, deliberately — every
  column of a grant proper is nullable and both backends treat NULL as
  *distinct* in a unique index, so it would protect nothing while appearing
  to. Nothing is left for one to catch: exact repeats are collapsed at parse
  time, since PubMed emits a `<Grant>` block verbatim twice often enough to
  matter (31 of 575 entries across 200 NIH-funded records, affecting 14 of
  them), and stored separately they inflate every count of a paper's funders.

  Two upstream defects fixed, each with a named regression test: a grant
  naming neither an agency nor an award id was stored as a row identifying no
  award, and affiliations named their author `"Smith John"` while the author
  list said `"Smith, John A"`, so joining the two was guesswork — one pass
  over `<AuthorList>` now formats both. Which elements are read with the
  formatting walker below is decided by NLM's DTD rather than by eye:
  `<Affiliation>` is declared with the same `(%text;)*` content model as
  `<ArticleTitle>`, so it gets the walker too — a trailing superscript
  footnote marker would otherwise truncate the institution, and a *leading*
  one would drop the affiliation row entirely. Upstream's `is_retracted` was
  deliberately not ported: `publication_types` already carries "Retracted
  Publication" verbatim, `bmlib.publications.retractions` answers the question
  authoritatively, and upstream treats RefType `RetractionOf` as retracted
  when it marks an article as *being* the retraction notice.

### Changed

- **PubMed titles and abstracts preserve inline markup, and abstracts are
  Markdown.** `_text()` read `el.text`, which is the text *before the first
  child element*, so any PubMed title carrying markup was truncated there and
  the loss was silent: `"Effects of H<sub>2</sub>O and <i>E. coli</i> on
  outcomes"` parsed as `"Effects of H"`. Titles drive dedup display, quality
  assessment and citation building, and chemical formulas and italicised
  species names are ordinary in PubMed titles. Titles and abstracts are now
  read with a mixed-content walker that maps `<b>`/`<i>`/`<sup>`/`<sub>`
  to Markdown, and each `AbstractText` becomes a `**LABEL:** text` section
  separated by a blank line, with the label taken from `Label` *or*
  `NlmCategory` — reading only `Label` dropped the heading from every section
  labelled the other way, running it into its neighbour.

  Prose taken from the document is escaped (`` \ ` * ~ ^ ``), so a field
  *declared* Markdown cannot be re-read as markup it never carried. Without
  this the change would corrupt values that were fine before: `CYP2C19 (*1,
  *2, *3, *17 alleles)`, the standard star-allele notation, renders as
  `(<em>1, </em>2, …)`, and the `~` of "AUC ~ 0.80" pairs with the next one to
  subscript half a sentence — a hazard the `~x~` mapping itself created. The
  escape set is measured against 3,403 real titles and abstract sections: it
  alters 0.35% of them and removes every construct a CommonMark parser found,
  while also escaping `_` and `[`/`]` churned 4.3% and fixed nothing further
  (intraword `_` is inert in CommonMark, and a bare `[…]` is not a link).

  `<u>`/`<underline>` is **not** mapped, and passes through undecorated.
  Markdown has no underline — `__x__` is *strong* emphasis, so mapping `<u>`
  to it renders underlined text identically to `<b>` while asserting the
  source said "bold", which is exactly the ambiguity `<sub>`/`<sup>` earned
  their Pandoc markers to avoid. Underline is presentational, unlike a
  subscript, so dropping it loses nothing a reader needs.

  A second upstream defect fixed on the way: upstream stripped whitespace at
  every recursion level, so the space inside `<b>Randomised </b><b>trial</b>`
  vanished and the runs welded into `**Randomised****trial**`, which is broken
  Markdown rather than merely ugly text. Leaving the space where it sits is no
  better — CommonMark requires an emphasis delimiter to be adjacent to
  non-whitespace — so a run's edge whitespace is re-emitted *outside* its
  markers, giving `**Randomised** **trial**`.

  **Not comparable with previously stored values.** Every synced PubMed title
  and abstract changes shape: titles because they were being truncated,
  abstracts because they gain recovered `NlmCategory` labels, blank-line
  section breaks, and `CO~2~` / `m^2^` where the old flattening produced an
  ambiguous `CO2` / `m2`. Anything persisting abstracts should re-sync or
  accept the mix.

### Fixed

- **A password-protected PDF is a failed conversion, not an empty successful
  one** (#57). `PyMuPDFConverter.convert()` returned `success=True` with
  `text=""`, `converted_pages=0` and only warnings to show for it: PyMuPDF
  opens an encrypted document without its password and fails only on *use*,
  so metadata extraction and every page's `get_text()` failed inside the
  handlers that exist to stop one bad page aborting the rest. A caller
  testing `success` alone therefore read an unreadable file as a paper that
  happens to contain no text — and the two need different responses, since
  one is worth retrying from another source and the other is not.
  `convert()` now checks `doc.needs_pass` immediately after opening and
  returns `success=False` with `error_message="PDF is password-protected"`.
  `extract_blocks()` gets the same explicit check: it already raised on such
  a file, but only because `get_text()` failed of its own accord, under
  PyMuPDF's message naming two causes at once ("document closed or
  encrypted") — and had that call ever stopped raising it would have
  returned `[]`, which is precisely what a legitimate image-only scan
  returns. The test is `needs_pass`, not `is_encrypted`: an *owner* password
  restricts permissions without blocking reads, so such a file is encrypted
  and converts perfectly. Four regression tests, each guard paired with that
  owner-password negative control.

## [0.7.0] — 2026-08-04

Two new capabilities and two widened ones. `bmlib.publications` can answer
"is this paper retracted?"; the new `bmlib.context_processor` works through
more content than one context window holds; `bmlib.fulltext` reaches PMC
through a second resolver and reads NCBI's own copy; and the transparency
analyzer credits data deposition that PubMed reports in a structured field
rather than only what a paper's prose happens to say.

No public signature changed incompatibly and nothing was removed, so the bump
is minor. **Four changes move stored values**, none of them behind a flag:

- `transparency_score` rises and `data_availability_level` strengthens — the
  two sources are merged by rank, so it can only move up — for papers whose
  PubMed record names a deposition repository.
- `trial_registered` becomes `True` and `transparency_score` rises by 20 for
  papers registered in `JMACCT`, `REPEC` or `UMIN CTR`, which
  `_TRIAL_REGISTRY_NAMES` did not recognise.
- `risk_indicators` collapses a funder CrossRef names repeatedly to a single
  line; no score and no risk level moves with it.
- `FullTextResult.source` gains `"ncbi_pmc"`, and papers that previously fell
  through to a bare DOI link can now return real full text.

Each entry below says exactly who is affected. Retraction Watch and
`context_processor` are purely additive — a new module each, nothing existing
changed.

### Added

- **Retraction Watch notices: answer "is this paper retracted?"** Ported from
  bmlibrarian (Phase 2 row 10 of the porting analysis). A biomedical
  literature tool must not present a retracted paper as evidence, and bmlib
  had no way to tell. `parse_retraction_watch_csv()` streams the
  Crossref-distributed export (65 MB, 71,306 rows) into `RetractionNotice`
  records; `store_retraction_notices()` upserts them on Retraction Watch's own
  `record_id`, so re-importing the monthly file updates rather than
  duplicates; `lookup_retractions()` returns every notice about one paper,
  newest first, and the pure `is_retracted()` reduces them to a boolean.

  Purely additive — a new table and a new module, nothing existing changed, so
  no stored value moves.

  This is deliberately **not** a registered source fetcher. Fetchers are a
  date-keyed feed protocol producing publications; a retraction notice
  annotates a paper that is usually not in the caller's `publications` table
  at all.

  A row describes **two** papers, so both identifier pairs are kept under
  names that say which is which: `doi`/`pmid` are always the retracted paper,
  `notice_doi`/`notice_pmid` the notice.

  Five defects in the upstream implementation are fixed, each pinned by a
  regression test named for it:

  1. **The PMID match path was dead.** Its candidate column tuple contained
     none of the export's real names (`OriginalPaperPubMedID`,
     `RetractionPubMedID`), so every row matched `None`.
  2. **A failed encoding attempt duplicated every row already read.** The row
     accumulator was created outside the encoding retry loop and never
     cleared, so `utf-8` failing part-way through left those rows in place and
     the next encoding appended the whole file again. The port scans the
     whole file through an incremental decoder before committing to an
     encoding, then streams it once with that choice — so a decode failure
     is caught before the first row is ever yielded, and a partially-read
     accumulator can no longer exist to be duplicated.
  3. **A byte-order mark hid the first column.** `utf-8` was tried before
     `utf-8-sig`; on a BOM'd file it succeeds and glues the BOM to the first
     field name, so `Record ID` became unfindable.
  4. **Every row was stored as retracted** — including Corrections,
     Expressions of Concern, and Reinstatements, which are the opposite.
  5. **Missing identifiers are truthy sentinels.** The export writes `0` for
     an absent PubMed ID (46.04% of rows) and `Unavailable`/`unavailable` for
     an absent DOI, none of them falsy, so a truthiness test accepts them and
     collapses tens of thousands of unrelated notices onto a single fake key.

  The retraction rule is deliberately not "latest notice wins": scanning
  newest-first, only a Retraction or a Reinstatement decides, because a
  correction does not undo a retraction. 52 papers in the live export are
  retracted while carrying a later Correction or Expression of Concern.

  Every way this feature can degrade rather than fail is reported, because
  each one degrades into an import that looks successful:

  - `lookup_retractions()` rejects the same sentinels the parser does, so
    `pmid="0"` or `doi="Unavailable"` raises rather than returning `[]` — a
    caller whose own PMID column stores `"0"` for "absent" would otherwise
    read a paper it knows nothing about as not retracted.
  - Falling back off `utf-8-sig` to `cp1252` or `latin-1` logs at `WARNING`.
    Neither fallback can fail, so one corrupt byte would otherwise re-read
    the whole export under an encoding that mis-renders every non-ASCII
    character in 66,000 rows, in silence.
  - A `RetractionNature` value this version cannot map logs at `WARNING`,
    once per distinct value. `is_retracted()` reads `OTHER` as evidence of
    nothing, so a reworded `"Retraction"` upstream would answer "not
    retracted" for every paper in the file.
  - A malformed CSV raises `ValueError` naming the last line read whole,
    rather than a bare `csv.Error` reading as a bmlib bug.
  - A stream that is text rather than binary, or not seekable, raises at the
    call rather than at the first iteration — which for the documented usage
    means at the caller's mistake rather than from inside
    `store_retraction_notices()`'s open transaction.

- **`context_processor`: process more content than one context window holds.**
  Ported from bmlibrarian (Phase 1 item 2, issue #49). Hierarchical
  map-reduce: batch the items to fit, extract from each batch, then feed the
  extractions back in as items and repeat until what remains fits in a single
  context. The alternative — truncating — loses information silently and
  leaves no way to tell an answer drawn from everything apart from one drawn
  from the first 4,000 characters.

  `IterativeContextProcessor` is the harness and has **no LLM dependency**: it
  is batching, recursion, consolidation, progress and failure accounting over
  caller-supplied items. Subclasses supply `format_item()` and
  `extract_from_batch()`. `LLMChunkProcessor` is a ready-made subclass that
  runs every model call through a `BaseAgent`, so token accounting, retries
  and JSON repair are the ones the rest of bmlib uses; it accepts plain
  strings or `(text, score)` tuples, the shape a semantic search returns.
  Upstream's equivalent called the raw Ollama client directly and was
  rewritten rather than copied. `create_prisma_chunk_processor` was
  deliberately not ported: PRISMA 2020 is an application concept.

  `bmlib.llm.text_utils.process_with_map_reduce()` is the shallow case of this
  — one map, one reduce, over one string — and stays. The processor uses
  `TextChunker` from that module when it has to split an oversized item, so
  pieces break on paragraph and sentence boundaries instead of mid-word.

  Four defects in the upstream implementation are fixed in the port, each
  pinned by a regression test named for it:

  1. **The bin-packing ran twice per level.** `process()` re-ran the whole
     packing purely to record the batch count in its statistics —
     re-formatting every item, re-splitting every oversized one, and
     re-emitting every skip and split log line, so the logs claimed twice the
     skips that happened. `_process_level()` now returns the count it has.
  2. **Split pieces were measured before formatting.** Pieces were cut to
     `max_chars` of *raw* content but measured after `format_item()` added its
     decoration, so a piece cut to exactly the limit exceeded it — breaking
     the one guarantee `max_context_chars` makes. The overflow is now measured
     and the budget reduced by exactly that much, then verified.
  3. **`OversizedItemStrategy.TRUNCATE` double-decorated.** It truncated the
     *formatted* item and returned it as an ordinary item, which the batcher
     then decorated again — over the limit once more, by the width of the
     second decoration.
  4. **Boundary items were measured at the wrong index.** The item that
     *starts* a new batch was measured with the outgoing batch's index, so
     `total_chars` under-counted wherever `format_item()` renders the index.
     Items are now measured at the position they land in, and `total_chars`
     equals the length of the content the extractor receives.

  Two upstream shapes were changed rather than carried over.
  `estimate_item_size()` is not ported — the batcher must call `format_item()`
  on every item anyway, so the estimate saved nothing while letting the
  oversized decision and the packing measurement disagree, which is how an
  underestimated item was never split and silently overflowed its batch. And
  the recursion now wraps results in a `ConsolidatedItem` instead of an
  anonymous `(content, metadata)` tuple, which makes upstream's
  `format_consolidated_item()` live code: it was defined and never called, so
  every subclass had to sniff tuple shapes inside `format_item()` to tell a
  consolidated result from one of its own items.

  `ProcessingConfig` is frozen, and rejects an `overlap_chars` above half of
  `max_context_chars`. The stride of a split is the difference between them,
  and the piece count grows without bound as it shrinks: one below the
  window, a split advances a character at a time, so a megabyte-long item
  becomes a million batches and a million model calls with nothing to warn
  the caller. Half is the largest overlap keeping the piece count within
  twice its minimum.

  Review of the port closed a further set of defects, each with a regression
  test verified by reverting the fix:

  - **`ProgressInfo.progress_percent` could never be anything but 0.0.**
    Nothing ever set `current_item`. `_process_level()` now counts items off
    as their batch completes — and counts an item dropped by the oversized
    strategy the moment the batcher drops it, since no extraction will reach
    it and a bar waiting for one would never fill.
  - **A query containing the literal `{content}` had the batch spliced into
    it.** Prompt rendering chained two `str.replace` calls, so the second ran
    over what the first substituted — doubling a prompt sized to fit exactly,
    which is the overflow the module exists to prevent. Substitution is now
    a single pass.
  - **A run that lost every item reported "All batches failed" and a
    `success_rate` of 1.0.** With every item dropped as oversized, no batch
    was ever built: the message named a failure that had not happened, and
    the ratio read as a clean run. The message now names both counts, and
    `success_rate` answers 0.0 when a batch-less run lost something and 1.0
    only when there was nothing to lose.
  - **The strict `FAIL` strategy was reported as an unexpected error**, with
    a full traceback, though it is the configuration doing exactly what it
    was asked. It raises `OversizedItemError` — still a `ValueError`, as
    documented — which `process()` reports plainly.
  - **`CONCATENATE` and `WEIGHTED` disagreed about the same results.** The
    former averaged only confidences above zero, so a batch the extractor had
    no confidence in *raised* the merged confidence. Every valid result now
    counts under both.
  - **`process()` kept its statistics on the instance**, so two concurrent
    runs on one processor interleaved and each could return the other's
    counts. They are a local.
  - `batch_metadata["item_indices"]` and the result's `source_indices` were
    both the `Batch`'s own list, and merging a lone result copied it
    shallowly. Nothing handed to a caller now shares a list with anything
    else.
  - Importing the package eagerly re-exported `LLMChunkProcessor`, and with
    it `BaseAgent`, `bmlib.templates` and jinja2 — over half the import cost
    for callers wanting only the LLM-free harness. A :pep:`562` `__getattr__`
    defers it, making the "no LLM dependency" claim true of the package and
    not merely of `base.py`.
  - `("text", True)` rendered as `score 1.00`, `bool` being an `int`. A
    boolean is no longer taken for a relevance score.

- **`fulltext`: a second source for PMC ID resolution, and NCBI as a full-text
  tier.** `FullTextService` could reach a PMC ID exactly one way — Europe PMC's
  search, gated on `inEPMC == "Y"`, which requires Europe PMC *both* to have
  indexed the paper and to hold its full text. A paper in PMC failing either
  condition skipped Tiers 1a/1b and fell through to Unpaywall or a bare DOI
  link. Two changes close that:

  `_resolve_pmc_id_via_idconv()` asks NCBI's ID Converter — the authoritative
  DOI/PMID→PMCID mapping, which depends on neither condition — but only when
  the Europe PMC search reported no PMC ID or could not be reached at all.
  Second, never first: that one search also returns the free-PDF URL the
  render tier needs, so asking the converter first would cost a request on
  every lookup or forfeit that URL. But it is consulted even when that search
  raised — a search that failed is when a second, independent resolver is
  worth most. It is asked by PMID when there is one, DOI otherwise, and never
  raises.

  `_fetch_ncbi_pmc()` becomes a new **Tier 1c**, reading NCBI's own copy via
  E-utilities `efetch` for whichever PMC ID is in hand — the caller's or a
  discovered one. Europe PMC serves the corpus its `inEPMC` flag describes;
  NCBI serves PMC itself, so this answers where Europe PMC cannot. It sits
  ahead of the free-PDF tier (renumbered to **1d**) because structured JATS
  beats a PDF that needs the optional `bmlib[pdf]` extra to read at all. An
  efetch reply carrying neither body nor abstract — what a publisher who does
  not release XML produces — raises rather than becoming a near-empty
  last-resort abstract.

  A PMC ID is now validated as `PMC\d+` in both PMC fetch helpers, at the point
  where it becomes a URL path rather than at each of the three places it
  arrives from.

  New constructor parameter `ncbi_api_key`, **declared last** for positional
  stability, sent with both NCBI requests. As with
  `TransparencyAnalyzer.pubmed_api_key` it changes which NCBI allowance the
  requests draw on, not bmlib's own pacing — the package still throttles
  nothing.

  **Moves stored values, not behind a flag:** `FullTextResult.source` gains
  `"ncbi_pmc"`, and results that were `content_kind="abstract"` or a bare
  `web_url` can now be `"fulltext"`. A caller who supplies `pmc_id` whose
  Europe PMC XML fails, or looks up an identifier Europe PMC cannot resolve,
  pays one or two extra requests in exactly the cases that previously ended at
  Unpaywall or Tier 3. Closes #47. Design:
  `docs/superpowers/specs/2026-08-02-pmc-id-resolution-fallback-design.md`.

- **`transparency`: `<DataBankList>` deposition accessions now score as
  data-availability evidence.** `bmlib.transparency` decided data availability
  by scanning full text for seven substrings (`"zenodo"`, `"figshare"`,
  `"dryad"`, `"github"`, `"available upon request"`, `"upon reasonable
  request"`, `"not available"`) — a paper that deposited its sequences in
  GenBank and said so in a structured field earned nothing unless one of
  those words happened to appear in its prose, and a closed-access paper has
  no full text to scan at all. `_parse_pubmed_signals()` now also collects
  `DataBankName` values against a curated allow-list drawn from
  [NLM's published vocabulary](https://www.nlm.nih.gov/bsd/medline_databank_source.html):
  `_DEPOSITION_DATABANK_LEVELS` maps each repository to the level a deposit
  into it establishes — BioProject, dbVar, Dryad, figshare, GenBank, GEO, PDB
  and SRA nominate `full_open`; dbGaP nominates only `on_request`, since its
  data needs Data Access Committee approval. A mapping rather than a
  set-per-level so that adding a repository has to state what a deposit into
  it is worth instead of inheriting the generous default. NLM's remaining
  names — dbSNP, GDB, OMIM, PIR,
  the three PubChem tables, RefSeq, SWISSPROT, UniMES, UniParc, UniProtKB,
  UniRef — are curated *reference* databases and score nothing (an OMIM
  number says the paper is about a known condition, not that these authors
  shared data of their own); a `<DataBank>` entry needs at least one
  non-blank accession to count.

  `data_level` now has two producers — this one and Europe PMC's existing
  prose scan — so `_Analysis` gained `note_data_level()`: each sub-step
  nominates a level and the strongest wins by rank (`_DATA_LEVEL_RANK`:
  `unknown` < `not_available` < `on_request` < `full_open`), mirroring the
  rule `industry_confidence` already follows. The winning level's points are
  now awarded once, by a new `_score_data_availability()` called from
  `analyze()` after every sub-step has run, rather than by the step that
  finds the level — with two producers, scoring at the point of discovery
  would double-count or spend points on a level a later nomination beats.
  PubMed's deposits are also reported verbatim as a new `risk_indicators`
  line, `Data deposited: GENBANK, PDB`, written whenever PubMed reported a
  deposit — even when the level it nominated lost the merge.

  **Moves stored values, not behind a flag:** `transparency_score` rises by
  10 or 20 for papers whose PubMed record names a deposition repository the
  prose scan missed. `data_availability_level` can move off
  `"not_available"`, which can in turn lift a `HIGH` result the
  industry-funding + restricted-data rule produced — `calculate_risk_level()`
  treats `"not_available"` as restricted. It can also move off `"unknown"`,
  but `"unknown"` was never restricted, so that move cannot affect the
  industry-funding rule; it can still turn a score-threshold `HIGH` into
  something else, since the added points can carry the score past
  `score_threshold`. And `"Data explicitly not available"` moves to the end
  of `risk_indicators` (it is now appended by `_score_data_availability()`
  after every step has run, rather than by the step that found the level),
  with `"Data deposited: …"` a new line alongside it. See
  `docs/superpowers/specs/2026-08-01-databank-data-deposition-design.md` for
  the rejected alternatives — a fifth `"deposited"` level distinct from
  `full_open`, scoring inside `note_data_level()` with a refund pass, and
  PubMed awarding only the diff against Europe PMC.

- **`scripts/sample_databank_names.py` — measures the two `DataBankName`
  allow-lists against real PubMed records.** `_TRIAL_REGISTRY_NAMES` and
  `_DEPOSITION_DATABANK_LEVELS` are curated from NLM's published vocabulary,
  and curation is the part that goes stale: the script counts records per
  candidate name, reads the literal spelling off the XML, and reports how
  bmlib classifies each — so a repository NLM adds shows up as `unclassified`
  with a non-zero count, and a member earning nothing shows up as dead weight.
  It also reports the *level* a deposit establishes, since that is a mapping
  rather than a membership test. Candidates include the deliberate exclusions
  (OMIM, RefSeq, dbSNP, PubChem-\*, the UniProt family): their counts are the
  evidence for leaving them out. A live runner like
  `scripts/sample_funder_names.py`, but covered offline by
  `tests/test_databank_sampler.py`, which pins the one property that makes its
  table trustworthy — a failed request never prints as a finding.

### Changed

- **`transparency`: `analyze()`'s accumulators moved onto one `_Analysis`
  carrier.** Ten values were passed into each sub-step and unpacked back out of
  a 4-to-6-element tuple, where element order was the only thing binding a
  value to its name — so a mis-ordered unpacking was a silent, type-compatible
  swap, and adding one signal meant widening several signatures. All five
  sub-steps now mutate the carrier and return `None`. `SCORE_FUNDER_INFO` is
  spent through a named `award_funder_info()` method, which makes "award this
  component at most once" a mechanism rather than a convention two call sites
  had to remember. Internal only: no public signature changed
  ([#37](https://github.com/hherb/bmlib/issues/37)).
- **`transparency`: a funder named repeatedly by CrossRef now yields one
  `Industry funder: X` indicator, not one per award record.** CrossRef emits
  one record per award, so an organisation funding several awards on a paper
  repeated in `risk_indicators`. PubMed's grant list already deduplicated;
  both sources now go through the same `note_industry_funder()` and follow the
  same rule. No score, no `industry_funding_detected` and no risk level moves
  — only the length of `risk_indicators` for affected papers.

### Fixed

- **`transparency`: `_TRIAL_REGISTRY_NAMES` was missing three registry names
  PubMed actually emits** — `JMACCT`, `REPEC`, and NLM's own spelling of
  UMIN's registry, `"UMIN CTR"` (bmlib had only the hyphenated
  `"umin-ctr"`, so the exact-match test failed on the string PubMed sends;
  both spellings are now kept, since the hyphenated form appears in older
  records). A paper registered in any of the three silently lost
  `SCORE_TRIAL_REGISTERED`. **Moves stored values:** `trial_registered`
  becomes `True` and `transparency_score` rises by 20 for affected papers;
  a paper registered in one of the three with no NCT id credited in its
  abstract also gains a new `risk_indicators` line, `"Trial registration
  found; posted-results status could not be checked"`, from the
  `_check_trial_registration` branch that `registration_not_checkable` now
  reaches for these names. Found while curating the deposition allow-lists
  above against NLM's vocabulary table; it is a pre-existing bug rather than
  part of that feature, so it gets its own entry.

## [0.6.0] — 2026-07-30

The largest release since 0.4.0. `bmlib.publications` runs on PostgreSQL,
`FullTextService` reads PDFs, `BaseAgent` gained per-agent metrics and
embeddings, the transparency analyzer queries PubMed, and the JSON extraction
path was consolidated and two silent-truncation defects fixed.

No public signature changed incompatibly and nothing was removed, so the bump
is minor. **Three behaviour changes make stored results non-comparable**, none
of them behind an opt-in flag: transparency scores can rise (the PubMed step),
`industry_funding_detected` moves in *both* directions (the measured funder
matcher), and an unfenced or truncated array of objects now extracts whole
where it used to arrive as its first element. See **Compatibility** at the end
of this section for exactly who is affected.

### Added

- **`bmlib.publications` works on PostgreSQL.** `schema.py`, `storage.py` and
  `sync.py` were SQLite-only (`?` placeholders, `cur.lastrowid`,
  `UPDATE OR IGNORE`, `AUTOINCREMENT`) even though `bmlib.db` has supported
  both backends all along. Every statement is now written for both, and
  `ensure_schema()` picks the matching DDL. The behaviour is pinned by
  `tests/test_backends.py`, which runs each test against both backends.
- `bmlib.db.is_sqlite()`, `placeholder()` and `placeholders()` — the backend
  detection every dual-dialect module needs, promoted out of the private
  helpers in `db/migrations.py`.
- `publications.pmcid` — a column, a `Publication` field, and the conversion
  in `sync._record_to_publication()`. `FetchedRecord.pmc_id` was being dropped
  on store, so full-text retrieval could not use the PMC id a fetcher had
  already found. `ensure_schema()` adds the column to databases created by an
  earlier bmlib. The field is declared **last** on the dataclass, not beside
  `pmid` where it reads best: `Publication` is constructed positionally by
  downstream projects, so any other placement would shift every following
  argument and land a caller's `abstract` in `pmcid` with no error anywhere.
  Pinned by `test_positional_construction_is_stable_across_versions`.
- `bmlib.db.transaction_depth()` / `owns_commit()` — how many `transaction()`
  blocks the calling thread has open on a connection.
- Opt-in PostgreSQL test coverage: set `BMLIB_TEST_POSTGRESQL_DSN` to run the
  two-backend suite against a live server. Unset, those parameterisations skip
  and the suite is unchanged. CI runs it against a `postgres:16` service on
  every matrix entry, with `BMLIB_REQUIRE_POSTGRESQL=1` so a missing or broken
  DSN fails the build instead of skipping behind a green check.
- **`FullTextService` extracts a retrieved PDF's text into
  `FullTextResult.html`**, so a PDF-only article can be read inline. Needs the
  `bmlib[pdf]` extra and a cached PDF (that is, an `identifier`); opt out with
  `FullTextService(convert_pdfs=False)`. `pdf_url` and `file_path` stay
  populated, since extraction recovers prose but not figures, tables or
  layout. This closes the ROADMAP item that had the converter standalone.
- `fulltext.render_html()` — renders extracted PDF text as HTML, stripping
  repeated page furniture (running heads, footers, publisher watermarks) by a
  frequency rule that needs no per-publisher knowledge, and reflowing
  hard-wrapped lines back into paragraphs.
- `FullTextResult.content_kind` — says whether `html` holds a real article
  (`"fulltext"`), only an abstract (`"abstract"`), or prose extracted from a
  PDF (`"extracted"`). Code that scores or summarises an article should branch
  on this rather than on `html` being set.
- `JATSArticle.has_body` — whether `<body>` carried actual prose. It counts
  body paragraphs rather than `body_sections`, because back-matter sections
  land in the latter and a "Data Availability" section was otherwise passing
  for an article body.
- `JATSParser.parse_with_html()` — parses once and returns both the article
  and its HTML, instead of the two SAX passes `parse()` + `to_html()` cost.
- `ConversionResult.page_texts` — the text of each page that yielded any.
  Page boundaries are what let `render_html()` spot repeated furniture.
- `bmlib.agents.PerformanceMetrics` — thread-safe per-agent call accounting
  (prompt/completion/total tokens, request and retry counts, wall time),
  independent of the process-wide `TokenTracker`: `PerformanceMetrics` answers
  "what did this agent do", `TokenTracker` answers "what has this process
  spent". `BaseAgent` gained the matching accessors — `metrics` (an
  independent snapshot), `reset_metrics()`, `start_metrics()`,
  `stop_metrics()`, and `format_metrics_report()`. `chat()` times every call
  and records it into the metrics only on success; a call that raises records
  nothing, so a burst of failures cannot deflate `tokens_per_second`.
- `BaseAgent.embed()` / `embed_batch()` / `test_connection()`, and the
  `embedding_model` constructor parameter. `embedding_model` is declared
  **last**, after `max_tokens`, so existing positional construction is
  unaffected. Embedding calls are deliberately excluded from
  `PerformanceMetrics` — mixing them into `tokens_per_second`, a figure about
  generation throughput, would distort it.
- `BaseAgent.chat_json(..., retry_context: str = "")` — a label naming the
  task being attempted, folded into every retry, error, and failure message,
  including the temperature-0 truncation raise. Empty by default, so existing
  log lines are unchanged for callers that do not pass it.
- `bmlib.llm.utils.iter_json_spans()` — the locator now shared by
  `extract_json()` and `extract_and_repair_json()` (see Changed, below).
  Yields JSON candidate spans best-first without validating them: fenced
  ` ```json ` blocks, other JSON-shaped fences, remaining fences, balanced
  `{...}`/`[...]` spans, brace-only spans nested inside an already-yielded
  span, and — only when nothing balanced, i.e. truncated output — the text
  from the first opener to the end.
- `bmlib.llm.json_repair.salvage_json_fields()` — recovers individually named
  fields from a response `extract_and_repair_json()` gives up on entirely.
  Two-phase per key, both phases bounded: a fast `raw_decode` pass over the
  first `MAX_SALVAGE_MATCHES` (200) matches, then at most one `repair_json`
  attempt, at the last match, if no fast attempt succeeded. Both bounds
  matter, because every failed decode scans forward to the end of the
  document and a repetition-looping model — the failure mode salvage exists
  for — is what produces thousands of matches: unbounded repair made 3,000
  matches take 135s, and an unbounded fast pass left the whole function
  quadratic at ~1.0s for 50,000 matches. Bounded, that case is ~0.08s. Never
  raises on malformed text — including `RecursionError`, which `raw_decode()`
  throws rather than `ValueError` on input nested past the interpreter's stack
  limit; returns `{}` when nothing is found. Not wired into `parse_json()` —
  silently returning partial data would turn a loud failure into a quiet wrong
  answer, so callers opt in after catching the `ValueError`.
- **`TransparencyAnalyzer` queries PubMed, and `pubmed_api_key` finally does
  something** (closes #18). The parameter has always been accepted and never
  read — the port from bmlibrarian dropped the client that used it. There is
  now one E-utilities `efetch` request per analysis at most, placed after
  Europe PMC (so a DOI-only analysis can reuse the PMID from the record
  already fetched) and before ClinicalTrials.gov (so a structured accession
  can feed the posted-results check). No PMID from either source and the step
  is skipped entirely. It contributes three signals, all publisher-supplied
  structured metadata, each closing a gap Europe PMC leaves on closed-access
  papers:
  - `<CoiStatement>` establishes a COI disclosure with no full text to scan.
    A *missing* statement never demotes `coi_disclosed` from `None` to
    `False`: it means the publisher supplied none, not that the paper carries
    none, and `False` would trigger the missing-COI downgrade on no evidence.
  - `<DataBankList>` trial-registry accessions are trusted directly, skipping
    the abstract heuristic's registration-cue window and two-id cap — those
    exist only because scraping NCT ids out of prose cannot tell a paper's own
    registration from a review's citation list, which a databank entry
    already distinguishes. Registration in a registry other than
    ClinicalTrials.gov now counts too, with a distinct indicator, since its
    posted-results status cannot be looked up there.
  - `<GrantList>` gives a PMID-only analysis its first funder signal; an
    industry agency carries `DEFAULT_INDUSTRY_CONFIDENCE`, the same as a
    CrossRef funder record, both being structured metadata.

  What the key buys, stated precisely: NCBI meters unkeyed E-utilities traffic
  at 3 requests/second per IP and keyed traffic at 10 requests/second per key,
  so passing it moves bmlib's request out of the bucket the calling
  application's own E-utilities traffic already competes for. It does not
  change bmlib's own pacing, which stays on the 350 ms interval shared with
  the other APIs.
- `TransparencyUnknownReason` (`DISABLED` / `NO_IDENTIFIER` / `UNREACHABLE`)
  and `TransparencyResult.unknown_reason` (closes #21). `analyze()` returns
  `UNKNOWN` at score 0 for three unrelated reasons, and telling them apart
  meant matching `risk_indicators` prose — documentation, not API. The
  strings stay for humans. Set if and only if `risk_level` is `UNKNOWN`:
  `calculate_risk_level()` never returns `UNKNOWN`, so every one comes from a
  known early return. Serialised by value like `risk_level`, and the *key* is
  read defensively on the way back in, so results persisted before the field
  existed still load — a present-but-unrecognised value still raises, exactly
  as `risk_level` does. `__post_init__` enforces the invariant in the one
  direction that cannot collide with those legacy results: a reason on a
  non-`UNKNOWN` result raises `ValueError`, while an `UNKNOWN` without a
  reason is accepted. Declared **last** on the dataclass, for the same reason
  as `Publication.pmcid`.
- **`require_dict` on `BaseAgent.parse_json()` and `chat_json()`** (part of
  #33) — opt-in strictness for callers that need a JSON object rather than
  whatever the model happened to emit. `parse_json(require_dict=True)` raises
  `ValueError` naming the shape it got. `chat_json(require_dict=True)` treats a
  wrong shape as a retryable failure inside its existing backoff loop, so a
  model that answered with an array gets up to `max_retries` attempts at a
  usable answer — **except at temperature 0**, where it raises on the first
  one, mirroring the truncation path: greedy sampling returns the same array
  from the same messages, so the retry is provably futile. The shape failure is
  reported separately from `"unparseable response"`: the response *was* valid
  JSON, just the wrong shape, and `chat_json()` runs its own `isinstance` check
  rather than message-sniffing a `ValueError` to tell the two apart. Both
  return paths are covered, including the truncation path's `_try_parse()`
  shortcut. `@overload` on `Literal[True]` narrows the return to `dict` for
  strict callers, so the widened annotation costs them no `isinstance`
  friction; CI runs ruff only, so the `@overload`/`@staticmethod` stacking
  order was verified once against mypy outside the build. A **third overload
  taking a plain `bool`** keeps `require_dict=self.strict` type-checkable —
  mypy does not expand `bool` into `Literal[True] | Literal[False]` to match
  one of the other two, so without it a caller holding a runtime flag gets
  "no overload variant matches" and no way to satisfy it.
- **`allow_fragments` on `bmlib.llm.utils.extract_json()`** — when False the
  last-resort second walk is skipped, so *text* comes back unchanged rather
  than an object dug out of the inside of a span. A caller that can *repair*
  has something better to try than a fragment; `BaseAgent.parse_json()` is the
  one caller that does. The providers' `json_mode` path takes the default,
  since it has no repair stage.

### Changed

- **`extract_json()` prefers a whole span over a nested fragment** (part of
  #33). The acceptance policy is split out as a private `_first_acceptable()`
  and run twice: once over whole spans only, and — only when nothing there
  parsed — once more with the nested-object stage enabled. An object dug out
  of the inside of another span is now a last resort rather than a preference,
  so a response whose JSON is an **array of objects** is returned whole where
  it was previously reduced to its first element.

  The non-dict fallback within each walk is *ranked* rather than
  first-parseable: a span that is a list holding at least one object beats any
  other non-dict span. Without that, an incidental parseable span earlier in
  the response (`'[] and [{"a": 1}]'`) would be accepted by the first walk, the
  second walk would never run, and the caller would receive unrelated data
  that parses cleanly and survives every downstream shape check — a worse
  failure than the truncation being fixed.

  `extract_and_repair_json()` deliberately has **no** equivalent second walk.
  Validating a nested fragment reports what is there; repairing one closes
  brackets around it and fabricates a structure the model never emitted.
- **`BaseAgent.parse_json()` and `chat_json()` are annotated `dict | list`**
  (closes #33). They always returned whatever the response parsed to, so a
  model answering with a top-level array handed back a list; the annotation
  now says so. Raising on a non-dict was considered and rejected: it would
  have hidden the fragment loss above rather than repairing it — and
  inconsistently, since `parse_json()` tries `json.loads(text)` first, so a
  bare array would have raised while the same array in prose came back as its
  first element and passed as a dict. It would also lock out the array-shaped
  agents queued for the bmlibrarian port. Callers needing an object say so
  with `require_dict` instead; `_try_parse()` widens to `dict | list | None`
  to match.

  `dict | list` is now the whole contract and is **enforced**, not merely
  annotated: a response that parses to a bare scalar — `42`, `"done"`,
  `true`, `null` — raises `ValueError` naming the type it got, where it used
  to be handed back past an annotation that excluded it. A scalar is not a
  structured answer to a `json_mode` request, and returning one only defers
  the failure to the caller's first subscript. Inside `chat_json()` it
  surfaces as an ordinary unparseable response and is retried.
- **`BaseAgent.parse_json()` defers the nested fragment past its repair
  stage.** It now asks `extract_json()` for whole spans only, tries repair,
  and re-asks with fragments allowed only if repair also failed. A *truncated*
  array of objects — `'[{"a": 1}, {"b": 2}'` — never balances, so extraction
  could only ever offer the first object: taking it dropped the sibling and
  skipped repair's truncation WARNING, while repair closes the bracket and
  recovers the whole array. This is the same silent loss the whole-span
  preference fixes one level up, on the shape most likely to arrive that way.
  `'[{"a": 1}, invalid junk]'` — nothing whole to recover — still returns the
  fragment.
- **`extract_json()` and `extract_and_repair_json()` are rebuilt on the
  shared locator `iter_json_spans()`** (closes #17). Behaviour deltas fall
  out of the consolidation:
  - Bare top-level arrays are now visible to `extract_json()` — previously an
    unfenced `[...]` response with no object anywhere fell through to the
    raw, unparsed input.
  - **Dict preference (`extract_json()` only):** when a response contains a
    **top-level** object alongside an incidental array, `extract_json()`
    returns the object, because the object is what a `json_mode` caller
    actually asked for. This is not new: the pre-consolidation brace-only scan
    was object-only, so it already returned `{"a": 1}` for
    `extract_json('[1, 2] then {"a": 1}')`. What *is* new is that a **fenced**
    candidate now outranks dict preference — a fence is the model's own
    delimitation of its answer, so a fenced JSON array must not be reduced to
    an object plucked from inside it by a later, unfenced stage — and that the
    preference no longer extends to an object reachable only from *inside*
    another span; see "prefers a whole span over a nested fragment" below.
  - **Fence priority (`extract_json()` only):** a ` ```json `-tagged fence now
    wins over an earlier untagged fence, instead of whichever fence comes
    first in document order winning regardless of its language tag.
    `extract_and_repair_json()` already prioritised ` ```json ` fences before
    this branch, so this delta is new only for `extract_json()`.
  - `extract_and_repair_json()` now walks candidates instead of staking
    everything on a single span: a candidate that fails to parse or repair no
    longer ends the search, so the next one gets a chance. With
    `repair=False`, this raises a plain `ValueError` on the final exhausted
    candidate where the pre-consolidation code re-raised the original
    `json.JSONDecodeError`. `JSONDecodeError` subclasses `ValueError`, so
    `except ValueError` callers are unaffected; `except json.JSONDecodeError`
    specifically no longer catches it.
  - `iter_json_spans()` yields no span twice, compared by text rather than
    position. The stages overlap — stages 4 and 5 rescan fence interiors as
    plain text, so every fenced body reached the balanced scan a second time
    — and a repeated candidate only buys a second run of `repair_json()`'s
    attempt loop on a span that has already failed.
  - `RecursionError` is caught alongside `JSONDecodeError` wherever a
    candidate is decoded — in `extract_json()`, `extract_and_repair_json()`
    and `BaseAgent.parse_json()`. `json.loads()` descends recursively, so
    text nested past the interpreter's stack limit (`'{"j": ' * 20000`, the
    shape a repetition-looping model emits) blows the stack rather than
    failing to decode, and each of those functions documents a
    never-raise-or-`ValueError` contract that the escape broke.
    `extract_json()` is the one that matters: it runs unconditionally on
    every `json_mode` response in both the Anthropic and OpenAI-compatible
    providers, and the stage-6 tail candidate hands it the whole nested run
    where the pre-consolidation brace scan found nothing balanced and
    returned the input untouched.
- `BaseAgent.parse_json()` now logs a WARNING when its repair stage is what
  rescued the response — repair closes brackets, so a truncated response can
  parse into a valid but incomplete object, and the log line says so.
- `PerformanceMetrics.elapsed_time_seconds` is measured on `time.monotonic()`
  rather than as a difference of the `time.time()` timestamps in `start_time`
  / `end_time`, which remain absolute so a caller can still render them as
  dates. A wall-clock difference can be distorted — or made negative — by an
  NTP step or a DST change mid-run, and `format_report()` prints this figure
  directly against `total_wall_time_seconds`, which `BaseAgent` accumulates
  from `time.monotonic()`; two clocks either side of that comparison is how
  "12.3s elapsed (14.1s in requests)" gets printed. `snapshot()` carries the
  monotonic marks across; an instance rebuilt by `from_dict()` has none —
  they are not meaningful between processes, so they are not serialised —
  and falls back to the timestamp difference.
- `TransparencyResult.trial_registered` can now be `True` for a registration
  in a registry other than ClinicalTrials.gov, which PubMed's `<DataBankList>`
  makes visible for the first time. `trial_results_compliant` stays `False`
  there — ClinicalTrials.gov has no answer for an ISRCTN number — so the
  indicator says `"Trial registration found; posted-results status could not
  be checked"` rather than the misleading `"Registered trial without posted
  results"`. Read the indicator, not the flag, to tell "checked and absent"
  from "not checkable". The line names the consequence rather than the cause
  because it also covers a *ClinicalTrials.gov* registration whose accession
  was unusable, for which "registered outside ClinicalTrials.gov" would be
  false.
- A COI disclosure found in PubMed retracts the two full-text COI indicators
  (`"No COI disclosure found in full text"`, `"COI disclosure status unknown
  (full text unavailable)"`) rather than leaving them to contradict
  `coi_disclosed=True`, and appends `"COI disclosure found in PubMed record"`
  in their place.

### Fixed

- **Industry-funder matching was punctuation-dependent, and measurably
  imprecise** (closes #36). `_INDUSTRY_KEYWORDS` tested substrings, so `"inc."`
  had to carry its trailing dot as a crude word-boundary substitute — and
  therefore missed an NLM-normalised `"Pfizer Inc"`. The list is now split into
  substring stems and whole-word terms behind one `_is_industry_funder()`
  predicate, used by both structured funder sources.

  The recalibration was **measured** rather than assumed, because
  `industry_funding_detected` feeds a HIGH-risk rule and HIGH applies
  `tier_downgrade_amount`. Against 833 real names sampled from CrossRef
  `funder[].name` and PubMed `<Grant><Agency>` (`scripts/sample_funder_names.py`,
  a live runner outside the pytest suite), 417 of them hand-labelled and
  committed as `tests/data/funder_names.json`:

  | Matcher | Precision | Recall |
  |---|---|---|
  | Substring (before) | 0.400 | 0.176 |
  | Split (now) | 0.917 | 0.324 |

  The corpus overturned two members that looked obviously right:
  - `"pharma"` scored 3 true positives against 5 false ones, reaching
    `"Faculty of Pharmacy"`, `"Pharmacogenetics …"` and `"Clinical Pharmacy"`.
    Narrowed to `"pharmaceutic"`, which keeps every true positive; the bare
    word is retained separately for `"Novartis Pharma AG"`.
  - `"biotech"` scored 0 true positives against 4 false ones — an Indian
    ministry department and a UK research council. *Biotechnology* names a
    field, not a company type. Only the bare word survives.

  Added on measured evidence: `"llc"`, `"incorporated"`, `"limited"` (2/1/1 true
  positives, no false ones; `\binc\b` cannot reach `"Incorporated"`). Rejected
  on it: `"co"` (collides with the English prefix) and `"corporation"` (US
  non-profits use it). `"ab"` and `"labs"` passed the count but were excluded
  because they collide with province codes and national laboratories, which the
  corpus happens not to contain — costing two true positives, named in the
  source comment.

  **Detection moves in both directions**, so stored `industry_funding_detected`
  values and the scores derived from them are not comparable across this change.
  Papers funded by `"… Inc"`, `"… LLC"`, `"… Limited"` or `"… Incorporated"`
  start being flagged; papers whose only match was a pharmacy department, a
  biotechnology ministry or a research council stop being flagged. The second
  group is the larger one, and every one of them was a false positive.
- **`extract_json()` silently dropped every sibling of an unfenced array of
  objects** (part of #33). `iter_json_spans()` offers the array at stage 4 and
  the object nested inside it at stage 5, and the dict preference accepted the
  fragment — so `'[{"a": 1}, {"b": 2}]'` in prose returned `{"a": 1}` with no
  error anywhere. See the two-walk policy under **Changed** for the fix, and
  **Compatibility** for who is affected.
- **A wrong-shaped response cost the two quality tiers a whole assessment.**
  `StudyClassifier.classify()` and `QualityAgent.assess()` hand `chat_json()`'s
  result to a `_parse_data()` that calls `.get()`, so a list raised
  `AttributeError` into a broad `except Exception` and degraded the paper to
  `UNCLASSIFIED` — no retry, and nothing in the log naming the shape. Both now
  pass `require_dict=True`, and both run at temperature > 0, so the wrong shape
  buys up to three attempts at a usable answer instead of one silent failure.
  Note the cost on the other side: `assess_batch()` is a serial loop and the
  backoff is a blocking `sleep`, so a model that answers *every* request with
  the wrong shape now spends 3 calls plus ~3s per paper where it spent 1 call
  and no sleep.
- **A truncated array of objects reached the caller as its first element.**
  `require_dict=True` was no defence: `chat_json()`'s truncation branch asked
  `_try_parse()` first, `parse_json()`'s extraction stage returned the object
  dug out of the unbalanced array, and the result passed the `isinstance`
  check as a dict — so the response came back as `{"a": 1}` on the first
  attempt with no truncation error and no repair WARNING, under a comment
  claiming the JSON "happens to be complete". `parse_json()` now holds the
  fragment back until repair has had its turn; repair closes the bracket and
  recovers the whole array.
- **An unsectioned JATS `<body>` lost all its prose.** `<sec>` is optional
  inside `<body>`, but the handler recorded a `<p>` only when a section was
  open, so an article whose body is bare `<p>` children was parsed as having
  no body at all — the paragraphs reached neither `body_sections` nor the
  rendered HTML. Since `has_body` landed, that also cost a permanent cache
  miss: `FullTextService` read such an article as abstract-only, declined to
  cache it, and re-fetched it on every request. Loose prose now becomes a
  `JATSBodySection` with an empty `title` — no heading is invented — flushed
  at each `<sec>` boundary so document order survives and real sections stay
  top-level instead of nesting inside it. Empty paragraphs are dropped, so a
  whitespace-only `<body>` still reports no body.
- **Figure and table captions were lost whenever the figure sat inside a
  `<sec>`** — the ordinary PMC layout. JATS carries caption body in `<p>` and
  the caption lead in `<title>`, the same elements that carry section prose
  and section headings, and the handler routed them by whichever `in_*` flag
  was set rather than by the enclosing `<caption>`. Inside a section the
  section branch won, so `JATSFigureInfo.caption` and `JATSTableInfo.caption`
  came back empty, the caption text was reprinted as article prose, and a
  `<caption><title>` **renamed the enclosing section** after the figure.
  Captions are now routed on `<caption>` itself and survive in every document
  shape. Non-caption `<p>` inside a figure or table — cell text, table
  footnotes — no longer leaks either: cells reach the rendered table through
  `characters()`, so passing them on had been duplicating them into
  `body_sections` and counting them towards `has_body`, and outside a `<sec>`
  appending them to the caption.
- **A body-less JATS document was mistaken for full text.** medRxiv's
  `jatsxml` URL serves, for some preprints, a document made of `<front>` and
  `<back>` alone. It returns HTTP 200 and parses cleanly, so the retrieval
  chain — which sorts `xml` ahead of `pdf` — treated it as a successful
  retrieval, never tried the PDF holding the actual article, and cached the
  abstract-only rendering permanently. Body presence varies per paper rather
  than per publisher, so this is fixed generically: such a document is now
  detected, never cached, and held back as a last resort while the chain keeps
  looking. If nothing better turns up it is returned with any resolved link
  attached, so the reader gets the abstract *and* somewhere to go.
- **Text extracted from a PDF was produced once and then lost.** Only the PDF
  bytes were cached, so a second `fetch_fulltext()` for the same identifier
  returned a bare `file_path` and the inline article text silently
  disappeared. A cached PDF hit now re-derives it.
- **A missing abstract killed the whole scoring batch.** A record with no
  abstract arrives as `None` from a nullable column, and both LLM tiers sliced
  it unguarded, so a `TypeError` escaped the assessment and took every later
  paper down with it. Both tiers now tolerate a `None` title or abstract. With
  *both* missing they return `unclassified()` without calling the model, since
  an empty prompt yields not an empty answer but an invented one that nothing
  downstream can tell from a real assessment.
- **The Tier 2 classifier's token budget could not be raised.** `classify()`
  repeated `temperature` and `max_tokens` at the call site, silently
  overriding the constructor. The classification JSON is ~50 tokens, but small
  local models preface it with commentary despite being asked for JSON alone,
  and the 256-token ceiling truncated the preamble and lost the JSON with it —
  affected papers fell back to `UNCLASSIFIED` with only a warning. The
  overrides are gone and the budget is now 1024, matching the assessor. Both
  agents carry their tuned sampling as constructor defaults, so it holds
  however they are built rather than only via `QualityManager`.
- **A PDF that yielded no text failed silently.** `PyMuPDFConverter.convert()`
  reports failure in its result rather than raising, so a corrupt PDF, an
  image-only scan, or a partial extraction all passed unlogged. Each is now
  reported at WARNING, and a partial extraction is flagged rather than
  attached as if it were the whole article.
- **`render_html()` collapsed a document into a single paragraph** when fewer
  than a tenth of its lines ran full width — a reference list, a table, a
  two-column extraction. The wrap-width estimate landed on a stub line, so no
  line ever counted as short enough to end a paragraph.
- **`fetch_scalar()` always returned `None` on PostgreSQL.** psycopg2's
  `RealDictRow` is keyed by column name, so `row[0]` raised `KeyError` and was
  swallowed by the fallback. It now reads the first value on dict-like rows.
- **`transaction()` now nests on PostgreSQL**, via savepoints, as it already
  did on SQLite. Previously an inner block committed connection-wide, so a
  batch's partial writes could not be rolled back — `publications.sync()`'s
  one-commit-per-day batching silently degraded to one commit per record.
  Nesting is detected from bmlib's own open-block count, *not* psycopg2's
  transaction status: psycopg2 opens a transaction on the first statement of
  any kind, so a bare `SELECT` would have made every following block look
  nested and stop committing. Un-nested blocks commit exactly as before.
  The count is kept per *(thread, connection)*: nesting describes one call
  stack, and counting by connection alone let a block open on one thread make
  an unrelated outermost block on another thread look nested — that block
  opened a savepoint, never committed, and its write was lost silently.
- `create_tables()` no longer commits mid-migration on PostgreSQL, so a
  migration that fails part-way rolls back whole. It already behaved this way
  on SQLite.
- `ensure_schema()` looks for existing columns in `current_schema()` only.
  `information_schema.columns` spans every schema the connected user can see,
  so on a database shared with another consumer the check could answer about
  *their* `publications` table — reporting `pmcid` present, skipping the
  `ALTER`, and failing the next write on the missing column.

### Documentation

- `docs/manual/fulltext.md` carried the `## PDF Conversion` section **twice**,
  with overlapping but non-identical content, so every converter API change
  had to be made in two places or the page contradicted itself — which it
  did: one copy called the converter a standalone module "nothing in the
  retrieval chain calls", while the Module layout table above it correctly
  said the service extracts a retrieved PDF's text. The two copies are merged
  into one, keeping the fuller reference and folding in the `page_texts` and
  `render_html()` material the other copy held alone. A stray cache-key
  paragraph that had been duplicated into the same region, restating what
  "Cache keys" already covers, is gone too.
- `docs/manual/transparency.md` contradicted itself on thread safety: the
  constructor section said "do not share one analyzer across threads" —
  guidance from before 0.4.0 made it thread-safe — while the concurrency
  section 300 lines below correctly recommended sharing one instance. The
  stale sentence is gone. A paragraph about the COI fallback window's known
  limitation also appeared twice, in slightly different words; the two are
  merged.

### Added — development tooling

- `scripts/sample_funder_names.py` — samples funder names live from CrossRef and
  PubMed to build the labelled corpus behind `_is_industry_funder()`. A live
  runner outside the pytest suite, like `scripts/smoke_test_tool_calling.py`;
  the suite consumes only its committed, hand-labelled output, so tests stay
  offline.

### Compatibility

No public signature changed and nothing was removed. SQLite behaviour is
byte-for-byte unchanged — the full pre-existing suite passes untouched. On
PostgreSQL the changes above are strictly fixes to paths that were broken or
absent. Databases created by an earlier bmlib pick up the new `pmcid` column
on the next `ensure_schema()` call, which `sync()` makes for you.

This section is otherwise about additive and fix-only changes, but the JSON
extraction deltas above (dict/fence-priority ordering and the whole-span
preference in `extract_json()`; walk-past-a-bad-candidate policy in
`extract_and_repair_json()`) are the first **behaviour** change here on a
genuinely hot path: both `bmlib/llm/providers/anthropic.py` and
`openai_compat.py` call `extract_json()` on every `json_mode` response,
unconditionally, not from an opt-in code path.

**Who is affected by the whole-span preference.** In `extract_json()` — the
function the two providers call — exactly one response shape: an **array of
objects sitting unfenced in prose**. Such a response now arrives whole where it
previously arrived as its first element. Two neighbouring shapes are unchanged
there — a fenced array already came back whole, and a bare array parses at the
provider's own `json.loads()` guard and never reaches `extract_json()` at all —
and an array of scalars had no nested candidate to lose to. Code that relied on
receiving the first element will now receive a list; `BaseAgent` callers wanting
the old dict-or-nothing guarantee should pass `require_dict=True`, which turns
the wrong shape into a diagnosed retry rather than a silent truncation.

**A second shape changes through `BaseAgent.parse_json()` only:** a **truncated**
array of objects, `'[{"a": 1}, {"b": 2}'`. It never balances, so `extract_json()`
still has only the first object to offer and is unchanged for the providers —
but `parse_json()` now lets its repair stage go first, so the response arrives
as the whole array with the usual possibly-truncated WARNING instead of as
`{"a": 1}` in silence. Under `require_dict=True` the recovered list is the wrong
shape, so it becomes a diagnosed retry — this is the one case where adding
`require_dict=True` can turn a previously "successful" call into a raise. That
call was returning a single record out of two.

`parse_json()` and `chat_json()` return `dict | list` where they were annotated
`-> dict`. No runtime behaviour changed for a response that parses to an
object, and nothing was removed — the annotation was always wrong for an array
response, which is what #33 reported. The one narrowing is that `dict | list`
is now enforced: a bare scalar response raises where it used to be returned.

Two details worth knowing when upgrading:

- **`ensure_schema()` is required after upgrading, not optional.** Reads
  tolerate a database that has not been through it — `storage` treats a
  post-release column as absent rather than raising — but writes name every
  column and will fail on one the database lacks. `sync()` calls it for you;
  code that goes straight to `store_publication()` must call it itself.
- `Publication` gained a field. Positional construction and `from_dict()` on a
  dict serialised by an older bmlib both behave exactly as before.
- `TransparencyResult` likewise gained `unknown_reason`, declared last, so
  positional construction is unaffected and a dict without the key loads with
  it set to `None`.

The transparency analyzer's behaviour does change, in ways worth planning for
even though no signature did:

- **One more outgoing request per analysis** (~0.35 s of enforced interval)
  whenever a PMID is available, which is most of the time. An analysis with
  neither a supplied PMID nor one in the Europe PMC record costs exactly what
  it did before.
- **Scores can go up.** A closed-access paper that previously scored 0 for COI
  and funding can now earn both from PubMed metadata, which may move a paper
  across `score_threshold` and out of HIGH. Stored scores from an earlier
  bmlib are not comparable with new ones for the same paper.
- `coi_disclosed` can now be `True` where it was `None`, and `False` is
  correspondingly rarer: it now means neither the full text nor PubMed had a
  statement.
- **`industry_funding_detected` moves in both directions** with the #36 matcher
  recalibration — see **Fixed** for the measured numbers. Papers matched only by
  a pharmacy department, a biotechnology ministry or a research council stop
  being flagged (all false positives); papers funded by `"… Inc"` without a dot,
  or by an LLC, stop being missed. Precision rose from 0.400 to 0.917 on the
  labelled corpus, so the net effect is fewer spurious tier downgrades.

## [0.5.1] — 2026-07-21

All changes are confined to `bmlib/llm/providers/ollama.py`. No public
signature changed incompatibly; `list_models()` gained an optional keyword.

### Changed

- **`OllamaProvider.list_models()` now costs one HTTP request** regardless of
  how many models are installed, instead of one `/api/show` per model. On a
  server with 139 models the call went from minutes to 64 ms. It reads
  `/api/tags` as raw JSON rather than through the `ollama` SDK, whose Pydantic
  model silently drops the per-model `capabilities` array and
  `details.context_length`.
- `list_models()` results are cached for `CACHE_TTL_SECONDS` (60); pass the new
  `force_refresh=True` to bypass the cache. The cache is cleared only on a
  successful fetch, so a refused connection no longer discards accumulated
  results.
- Models whose `/api/tags` entry omits `context_length` return metadata whose
  `context_window` — and `capabilities.max_context_window` — resolves via a
  memoised `show()` call on first read, not at list time. `__repr__` renders
  `<unresolved>` rather than fetching, so logging a model list stays free.
  These objects degrade to plain `ModelMetadata` / `ProviderCapabilities` when
  copied, pickled, or passed through `dataclasses.replace()`. This is the only
  place in bmlib where attribute access performs I/O.

### Fixed

- **Capability flags from `list_models()` were always `False`.**
  `supports_function_calling` and `supports_vision` are now derived from the
  `/api/tags` capabilities array. They are a **lower bound**: `/api/show`,
  reached via `get_model_metadata()`, reports a superset for these two flags
  (across 139 local models, tags reported 77 tool-capable against show's 102,
  and 32 vision-capable against 44). Filter by capability with
  `get_model_metadata()` when completeness matters — but note it is
  authoritative only when its `show()` call succeeds; for a cloud model on a
  server with cloud disabled, `show()` returns 403 and the fallback is
  *weaker* than the listing.
- **Context windows resolved to the 8192 fallback for every model.**
  `_extract_context_window` looked up `model_info`, which `ShowResponse`
  declares as `modelinfo` with `model_info` only as an alias, so on a real SDK
  response the lookup returned `None`. Real windows (131072, 128000, …) now
  resolve. The string-valued `parameters` fallback was dead for the same
  reason and now works.
- `get_model_metadata()` hardcoded its capability flags to `False`, so it
  contradicted `list_models()` for the same model. It now derives them from
  `ShowResponse.capabilities`.
- GGUF emits both `<arch>.context_length` and
  `<arch>.rope.scaling.original_context_length` — 9 of 139 models carry both,
  differing by up to two orders of magnitude. The exact key now wins outright
  instead of the first loose "context" match, removing a dependence on key
  emission order.

### Security

- `OLLAMA_API_KEY` is no longer leaked across a redirect. `urllib` re-sends
  every header to any host on redirect, so a gateway answering `/api/tags`
  with a 302 elsewhere received the bearer token in full. The raw fetch now
  builds an opener that strips `Authorization` when the target origin differs,
  matching the SDK path; same-origin redirects keep it.
- `OLLAMA_HOST` is restricted to HTTP(S). `urlopen` honours whatever scheme it
  is given, so `OLLAMA_HOST=file://…` read a local path straight into
  `json.loads`.
- Scheme-less `OLLAMA_HOST` values work again. `urlsplit` reads the
  conventional `localhost:11434` as scheme `localhost`; a `<word>:<digits>`
  form is now treated as host:port.

## [0.5.0] — 2026-07-20

### Added

- **Batch embedding.** `LLMClient.embed_batch(texts, model=..., max_batch_size=None)`
  embeds many texts per provider round-trip instead of one request per text,
  returning a new `BatchEmbeddingResponse` (`embeddings` — one vector per input
  in input order, `model`, `dimensions`, `input_tokens` summed across requests).
  Measured on 32 chunks against a local Ollama server: 0.59 s batched vs 4.48 s
  looped (7.6×). `BaseProvider.embed_batch()` is a concrete default raising
  `NotImplementedError`, mirroring `embed()`, so third-party providers are
  unaffected; only Ollama overrides it. Batching is bounded — texts are sent in
  groups of at most `max_batch_size` (Ollama default:
  `DEFAULT_EMBED_BATCH_SIZE = 256`) so a large corpus does not become one
  enormous request; pass `max_batch_size=len(texts)` to force a single
  round-trip. Not atomic: if a later group fails, vectors already computed for
  earlier groups are discarded with the exception. A vector-count mismatch
  raises `ValueError`; request failure raises `ConnectionError` as before.
- Ollama `embed()` / `embed_batch()` now forward `**kwargs` verbatim to the
  ollama SDK (`truncate`, `options`, `keep_alive`); previously they were
  accepted and silently discarded, so `truncate=False` could not be set.
- **Thinking/reasoning support across providers.** `LLMResponse` gained an
  optional `thinking` field (appended after `tool_calls`, so positional
  construction is unaffected) carrying the model's reasoning trace separated
  from `content`. The `think` kwarg on `LLMClient.chat()` is now interpreted
  by every built-in provider, not just Ollama: `bool` toggles thinking, a
  `"low"`/`"medium"`/`"high"` string sets effort, an `int` sets a token
  budget. Ollama forwards `think` natively and extracts `message.thinking`;
  Anthropic enables extended thinking (`budget_tokens` clamped to
  `[1024, max_tokens - 1]`, sampling params omitted as the API requires) and
  extracts `thinking` content blocks; OpenAI-compatible providers send
  `reasoning_effort` for effort strings on reasoning models and extract
  `reasoning_content` / `reasoning` response fields, with an opt-in
  `<think>…</think>` content split for local servers that emit reasoning
  inline. Callers that never pass `think` see identical requests and
  untouched `content`. Known limitation: Anthropic thinking does not compose
  with multi-turn tool loops (thinking blocks are not round-tripped into
  follow-up requests) — see `docs/manual/llm.md` and ROADMAP.md.
- OpenAI-compatible providers accept an `extra_body` kwarg forwarded verbatim
  to the SDK, as the escape hatch for server-specific parameters (e.g. vLLM's
  `chat_template_kwargs`).

### Changed — breaking

- **Ollama embeddings moved to the `/api/embed` endpoint, changing vector
  scale.** `OllamaProvider.embed()` previously called the deprecated
  `/api/embeddings` endpoint, which returned **raw** vectors; it now delegates
  to `embed_batch()` and so uses `/api/embed`, which returns **L2-normalised**
  vectors. This keeps `embed(t)` and `embed_batch([t]).embeddings[0]` in
  permanent agreement — keeping the old endpoint for single embeds would have
  made them disagree in scale forever.

  Cosine similarity is scale-invariant and is unaffected. **Raw dot-product or
  Euclidean (L2) comparisons are affected**, and the failure is silent: mixing
  vectors stored before this change with vectors produced after it degrades
  retrieval quality with no exception and no warning. If your store uses a
  non-cosine distance metric, **re-embed the corpus**. Callers on cosine
  similarity need do nothing.

## [0.4.0] — 2026-07-19

### Changed — breaking

- **`bmlib.db.transaction()` no longer commits when joining an open
  transaction** (SQLite savepoint path). Previously, a `transaction(conn)`
  block entered while the connection already held uncommitted writes would
  call `conn.commit()` on success, committing the caller's pending writes
  along with its own. Now the block joins via a savepoint and the owner of
  the enclosing transaction commits. Code that relied on `transaction()` as
  a durability checkpoint after bare `execute()` writes must commit
  explicitly (or wrap the whole batch in an outer `transaction()`). The same
  applies to `run_migrations()` when called with a transaction already open.
  On PostgreSQL the old connection-wide commit behaviour is unchanged (no
  savepoint nesting is implemented there).
- **`bmlib.publications.sync()` buffers each day's records and stores them
  after the fetch.** The `on_record` callback now fires while the fetcher
  streams, *before* the record is stored — callbacks must not expect to read
  the record back from the database. Writes cost one commit per day instead
  of one per statement, and SQLite's write lock is no longer held across
  network I/O; in exchange, a day's records are held in memory during the
  fetch.
- `TransparencyAnalyzer._check_europepmc()` now returns a 6-tuple (adds
  `industry_coi`).

### Added

- transparency: industry conflict-of-interest detection in full-text
  COI/disclosure statements — negation-aware, scoped to the COI region, with
  a guard for non-industry contexts (university/government employment,
  editorial boards). ORs into `industry_funding_detected` at moderate
  confidence (#7).
- llm: embedding support in the LLM abstraction layer (`LLMClient.embed()`,
  `EmbeddingResponse`). Implemented by the Ollama provider; other providers
  inherit `BaseProvider.embed()`, which raises `NotImplementedError`.
- llm: tool calling — `LLMClient.chat()` accepts `tools` and `tool_choice`,
  with the new `LLMToolDefinition` and `LLMToolCall` data types,
  `LLMResponse.tool_calls`, and `LLMMessage.tool_calls` / `tool_call_id` for
  multi-turn tool conversations. Implemented for Anthropic, Ollama, and the
  OpenAI-compatible providers (OpenAI, DeepSeek, Mistral, Gemini). Passing
  `tools` to a provider that does not support them raises
  `NotImplementedError` before any network call. Ollama accepts but ignores
  `tool_choice` — its native API has no equivalent.
- llm: `supports_tools()` — public probe for the tool-calling allowlist, so
  callers can test support for a provider name or `"provider:model"` string
  without catching `NotImplementedError`.
- db: nested `transaction()` blocks on SQLite are now composable (savepoint
  join; the outer block owns the commit).
- llm: `bmlib.llm.json_repair` — repairs malformed LLM JSON (single quotes,
  trailing/missing commas, unescaped control chars, truncation, unquoted
  keys) via `repair_json()`, `safe_json_loads()`, `extract_and_repair_json()`.
  `BaseAgent.parse_json()` now uses it as a last-resort fallback. Ported from
  bmlibrarian.
- llm: `bmlib.llm.text_utils` — boundary-aware text chunking (`TextChunk`,
  `TextChunker`, `chunk_text`) that never drops text, plus map-reduce /
  rolling-summary long-document processing and document-text helpers. Ported
  and consolidated from bmlibrarian's two chunkers.
- quality: `bmlib.quality.cochrane_models` and `cochrane_formatter` —
  Cochrane-aligned nine-domain Risk-of-Bias models with judgement + rationale,
  the full study-characteristics table, and Markdown/HTML renderers. A strict
  superset of `BiasRisk`. Ported from bmlibrarian.
- quality: `bmlib.quality.extractors` and `scoring_models` — rule-based
  (LLM-free) study-type detection with exclusion-context guarding and
  sample-size scoring, producing `DimensionScore` audit trails. Ported from
  bmlibrarian's paper_weight.
- fulltext: `bmlib.fulltext.pdf_converter` — pluggable PDF→text conversion
  (`ConversionResult`, `PDFConverter`, `get_converter`, `list_converters`)
  with a PyMuPDF backend behind the new optional `bmlib[pdf]` extra. Ported
  from bmlibrarian.

### Fixed

- transparency: a JATS-tagged COI section now counts as `coi_disclosed=True`
  even when its wording contains no cue phrase — the tag is structural proof
  of a disclosure; the cue-phrase scan remains the fallback for untagged text
  (#13).
- llm: `list_models()` on the Anthropic and OpenAI-compatible providers now
  returns a copy of the cached model list; mutating a returned list no longer
  corrupts the cache for subsequent callers (#12).
- publications: batched database commits — one commit per stored publication
  and one per synced day instead of one per statement (#8).
- llm: `get_llm_client()` singleton creation is now thread-safe; the
  openai-compat `list_models()` caches a successful-but-empty response for
  the TTL instead of re-hitting the API every call; the Anthropic provider
  warns (once per model per instance) when an unknown model id falls back to
  estimated pricing (#9).
- fulltext: `FullTextCache` sanitizes identifiers internally, so a raw DOI or
  path-traversal string cannot write outside the cache directory;
  already-safe identifiers keep their exact filenames (#9).
- publications: the OpenAlex fetcher tolerates a `"meta": null` page instead
  of raising `AttributeError` (#9).
- agents: `chat_json()` now fails fast with the real cause when a response is
  truncated at the `max_tokens` ceiling, instead of reporting a generic
  "unparseable response". At `temperature == 0.0` it raises immediately —
  greedy sampling reproduces the identical truncation, so retrying only pays
  for it again; above 0.0 it retries, since a different sample may fit. A
  response that is complete JSON despite hitting the ceiling is returned
  rather than rejected. Truncation detection covers Anthropic's
  `stop_reason="max_tokens"` and the OpenAI-compatible `"length"`, and empty
  responses are now treated as retryable transport errors.
- fulltext: cache keys are now `{sanitized}_{sha1[:10]}`, so DOIs that
  differed only in characters the sanitizer collapsed (for example
  `10.1/a:b` and `10.1/a/b`) no longer share a cache file and serve each
  other's full text.
- fulltext: JATS parsing no longer drops abstract sections, mislabels table
  headers, or loses figure and table captions.
- fulltext: the final fallback result is labelled `source="pubmed"` rather
  than `"doi"` when it resolves to a PubMed URL.
- db: `create_tables()` no longer uses SQLite's `executescript()`, whose
  implicit `COMMIT` broke a surrounding `transaction()` block and left
  migrations non-atomic. Statements are split and executed individually.
- llm: provider names are normalised to lowercase in client routing, so
  `"Anthropic:claude-..."` resolves like `"anthropic:claude-..."`.
- llm: JSON extraction handles responses containing multiple objects and
  braces inside strings.
- llm: OpenAI reasoning models receive `max_completion_tokens` instead of the
  rejected `max_tokens`.
- llm: the Ollama provider no longer clobbers a legitimate zero token count
  when recording usage.
- quality: the Tier 1 metadata filter no longer misclassifies study designs
  from ambiguous PubMed publication types, and `QualityAssessment` records
  `is_randomized` from the new `DESIGN_TO_RANDOMIZED` mapping, so
  `QualityFilter.require_randomization` recognises a Tier 1/2 RCT instead of
  rejecting it.
- transparency: conflict-of-interest detection and the ClinicalTrials.gov
  posted-results check were both under-detecting — the latter requested
  `ResultsSection` but read `resultsSection`. The analyzer now returns an
  `UNKNOWN` risk level with score 0 when no external API was reachable,
  rather than letting an all-zero score read as HIGH risk.
- publications: full-text sources are no longer silently dropped during sync.
- publications: the bioRxiv fetcher records the correct PDF version, and the
  PubMed fetcher handles non-numeric month names in publication dates.
- publications: `fetch_pubmed()` now populates `publication_types` from
  `PublicationTypeList`. It never did, yet the free Tier 1 quality filter
  classifies study design from exactly that field — so every synced PubMed
  record skipped the free tier and fell through to the paid LLM classifier.
- publications: `register_source()` now registers the built-ins before
  writing its entry, so registering under a built-in name actually overrides
  it. Previously an override installed before the first lookup was silently
  reverted the moment lazy registration ran.
- publications: the three built-in fetchers annotated `on_record` as
  `Callable[[dict], None]` while passing a `FetchedRecord`; the annotations
  now match the behaviour, which is unchanged.
- transparency: `TransparencyAnalyzer` is now safe to share across threads,
  which is what makes `settings.max_concurrent_analyses` usable. Rate-limit
  state is mutex-guarded (the interval throttles a shared remote API, so it
  must apply across threads); reachability is held per-thread, since it
  describes a single analysis. Previously two concurrent `analyze()` calls
  contaminated each other: a thread whose APIs were all down inherited a
  concurrent thread's success and was scored 0 / HIGH instead of UNKNOWN,
  wrongly triggering a tier downgrade.
- transparency: `settings.enabled` is now honoured. `enabled=False`
  short-circuits `analyze()` before any HTTP — and before the `httpx` import,
  so a disabled analyzer does not require the optional extra. It was
  previously ignored and analysis ran regardless.
- transparency: `TransparencyResult.to_dict()` now round-trips
  `full_text_analyzed`. Dropping it made a persisted `coi_disclosed=False`
  uninterpretable, since that value only means "scanned and absent" when the
  full text really was read.
- transparency: removed the unreachable `resultsSection` fallback in
  `_check_trial_results()`. The request is narrowed to `fields=hasResults`,
  so no other key can come back; the fallback implied a robustness it could
  not provide.
- db: `create_tables()` now parses `CREATE TRIGGER ... BEGIN ... END;`.
  Splitting on the semicolons inside a trigger body handed SQLite a fragment
  and raised `OperationalError: incomplete input`. Nesting counts
  `BEGIN`/`CASE` against `END`, so a `CASE ... END` inside a body does not
  close it early and a bare `BEGIN;` is not mistaken for one.

### Documented

- transparency: `TransparencySettings` now states which fields the analyzer
  honours and which are orchestration hints for the calling application
  (`filtering_enabled`, `max_concurrent_analyses`, `cache_results` — the
  library analyses one document per call and does no filtering, threading,
  or caching of its own).
- transparency: `outcome_switching_detected` is documented as reserved and
  always `False`. Deciding it means comparing a trial's pre-registered
  primary outcomes against those reported; it is kept in the schema so
  persisted results need no migration when detection lands.

## [0.3.0]

Never released. The version string was bumped in-tree when embedding support
landed, but no release was cut; those changes ship as part of 0.4.0 above.

## [0.2.1] and earlier

No changelog was kept; see the git history.
