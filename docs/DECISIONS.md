# Deliberate non-fixes — do not "fix" these

Each entry below was investigated and closed as correct. Reopening one wastes
a session. Entries marked "argued inline" carry their full reasoning as
comments in the named source file; the entry here is the pointer, not the
argument — write new entries in that shape, and put the argument where the
code is.

Split out of `HANDOVER.md` on 2026-08-09, which the register had grown to
dominate. `HANDOVER.md` is for what still needs doing; this file is for what
must not be re-done.

## Transparency

- **`_NESTED_ARTICLE_ELEMENTS` is restated here, not imported from
  `bmlib.fulltext.jats_parser`** (#119). Both modules make the same rule —
  nothing inside a `<sub-article>` or `<response>` is this article's — from the
  same structural argument, and the parser states it in full. It is duplicated
  on purpose: `bmlib.transparency` depends on nothing in `bmlib.fulltext`
  today, and reaching across packages for a module-private name to save two
  strings would trade that for nothing. Do not "deduplicate" them; if the rule
  itself changes, change both, and read the parser's comment first — it carries
  the argument.
- **The full text is stripped, not parsed** (#119). The obvious tidier fix is
  to feed `JATSParser` output to the scans, and it is wrong here: the COI scan
  matches on JATS containers (`<fn fn-type="COI-statement">` is structural
  proof of a disclosure regardless of wording, issue #13), which a parse throws
  away. Stripping keeps every calibration and changes only what is in scope.
  Metric test:
  `tests/test_transparency.py::TestANestedArticleIsNotThisArticles`.
- **An unclosed nested article costs the whole full text, on purpose** (#119).
  `_strip_nested_articles` returns `None` and the analysis falls back to the
  abstract, so `coi_disclosed` can never be set `False` — it may still be set
  `True` from the abstract, and it is only the `False` that triggers the
  downgrade. Do not "recover" the tail: keeping it is the defect the fix exists
  to remove, and dropping it silently manufactures "No COI disclosure found in
  full text" — the finding that, absent a PubMed `<CoiStatement>`, triggers the
  missing-COI HIGH-risk rule. An unmatched *end* tag **at depth 0** is
  deliberately **not** treated the same way, since no nested prose reaches the
  scans through one; one *inside* a region names an element that did not open
  it, so since #160 it closes nothing and the region is refused like any
  other. Only a document expat would reject can carry either — 0 of 98,789
  articles across both corpora does. Two paths measure empty over all 97,909
  articles in the `oa_comm` `PMC012xxxxxx` baseline — none leaves a region
  open, and none is emptied by the removal — so both guard a truncated body
  rather than a shape anyone has
  seen. **The lexer's four skip tokens have no measured population on this
  module's input at all**: the comment token fires on 3 *archive* deposits,
  where Springer comments out an `<authorqueries>` block whose `<aq>` children
  carry `<response>` elements, but Europe PMC's `fullTextXML` serves those same
  three with no comments and carries one in 0 of an 880-article draw against
  25.6% of the archive. Keep all four for the structural argument; do not cite
  a population for them.
- **The refusal branch's `<` must stay outside its group** (#160). The lexer's
  fifth branch — a bare opener, which refuses a construct that never
  terminates — is written `<(?P<unterminated>!--|…)` and not
  `(?P<unterminated><!--|…)`. `sre` derives a prefix for the whole pattern only
  when every top-level branch begins with the same literal, and then skips from
  `<` to `<` instead of trying the pattern at every position; a branch opening
  with a group defeats that analysis silently. Three configurations over 7.8 MB
  of real articles, and the labels are load-bearing: **13.4 ms** with no
  refusal branch, **26.6 ms** with it and the literal outside, **191 ms** with
  it inside. The *placement* penalty is therefore **7.2x** — not the 14x an
  earlier draft gave, which was 191 against the no-guard baseline and so
  counted the guard's own 1.9x a second time. Factoring the alternatives
  *inside* the group recovers ~8% of the penalty and not the penalty, so it is
  the group boundary and not the shape of what follows. The two forms differ
  by two characters and both pass every behavioural test, so the guard is
  `tests/test_transparency.py::TestMarkupTheContractDoesNotDescribe::test_every_branch_of_the_lexer_opens_with_the_literal`.
  Correctly placed the branch still costs 1.9x on well-formed input, which is
  the accepted price of bounding a 33.6s stall.
- **An unterminated construct raises rather than returning `None`** (#160).
  `_strip_nested_articles` has two refusals and they are different claims: an
  unclosed region is a document bmlib will not segment, and an unterminated
  comment, CDATA section, PI, doctype or tag is a document that did not
  arrive — an HTTP 200 is not a promise the whole body came with it. Both fall
  back to the abstract, and each WARNs in its own words, naming the construct
  and the offset. Do not collapse them onto one return value: that is #161's
  shape one level down, and the caller cannot re-derive which without lexing
  the body a second time. The raise is caught at the one call site, on its own
  line, deliberately outside the `except` that wraps the request — anything
  *else* this computation raises is still a bmlib defect and must not be
  swallowed.
- **`_INDUSTRY_STEMS` and `_INDUSTRY_WORDS` must not be merged into one
  list**, and neither may be extended without re-running
  `scripts/sample_funder_names.py` against `tests/data/funder_names.json` —
  the corpus *removed* intuitive members (`pharma`, `biotech`) on measured
  false positives. Metric test:
  `tests/test_funder_matching.py::TestAgainstTheLabelledCorpus`.
- **Membership follows four rules, rule 4 overrides the other three, and the
  rows beside them are under test** (#112). Corpus evidence earns a token; a
  reserved incorporation suffix is a **prior, not proof**, so it is kept where
  the corpus is silent; the residue of a disqualified stem is kept as a bare
  word where it cannot match more than the stem it replaced (`pharma`,
  `biotech`, which satisfy neither of the first two); and a token colliding
  with something the corpus cannot see is refused even when it passes the
  count, vetoing the other three (`ab`, `labs`, `co`). Do not "simplify" this
  back to *0 TP means excluded* — that reading is what left `plc`/`pty` out
  while `corp` and `gmbh` stayed in on the same score. Do not restate rule 2
  as "a public body cannot use the form" either: that premise is false, it was
  corrected in the review of PR #155, and the counterexamples are pinned by
  `tests/test_funder_matching.py::TestTheKnownFalsePositivesAreKnown`
  (`Forschungszentrum Jülich GmbH`, `Genome Research Limited`, and the
  corpus's own ambiguous-labelled `Goethe Business School GmbH`). #156 is the
  redraw that would measure it. Every row in those comments — its counts, its
  `in`/`out` and the rule it cites — and the headline table in
  `docs/manual/transparency.md` are re-derived by
  `tests/test_funder_matching.py::TestTheStatedCountsAreWhatTheCorpusHolds`,
  which parses them out of the source files themselves, so a row is an input
  under test and not a copy of one. **Arithmetic was never the defect**: the
  first cut of that class checked counts alone and stayed green while a row
  was moved into the refused block with its token still in `_INDUSTRY_WORDS`.
  It also asserts the corpus's own size, because every count is a numerator
  and a corpus cut to the names some token reaches reproduces all of them.
- **`plc` is kept although rule 4 reaches it** (#112, review of PR #155). PLC
  is the usual abbreviation of *phospholipase C*, so `"Role of PLC-gamma
  signalling in tumour invasion"` is flagged. It stays because rule 4's other
  members collide with forms appearing in *organisation* names while this one
  collides with a research topic — but 41 of the corpus's 417 names run to ten
  words or more, so topic strings do reach this field. Unmeasured, pinned by
  `TestTheKnownFalsePositivesAreKnown`, and #157 is what would settle it. Do
  not quote the distinction as measured, and do not silently drop the token:
  refusing it is a behaviour change of the same class as admitting it was.
- **`co` stays out on a stated risk, not a measured one** (#112). It scores
  4 TP / 0 FP against the committed corpus and the collision once recorded
  against it (`"project co-sponsored by province…"`) is not in that corpus at
  all. It is refused because `\bco\b` reaches *co-sponsored*, *co-funded*
  and *Co-operative* in the wild, at the price of one true positive no other
  token reaches, `"Merck & Co.; Merck Sharp & Dohme"`. Re-deciding it needs a
  corpus that contains the collision, not a re-reading of this one.
- **`_is_industry_funder()` is deliberately not applied to COI prose**;
  `_INDUSTRY_COI_KEYWORDS` stays separate — org suffixes match far too
  freely in running text.
- **Every `analyze()` sub-step takes `_Analysis`, mutates it, and returns
  `None`** — one step threading a value while four mutate is the
  inconsistency that makes the next contributor guess. Pinned by
  `test_the_merge_applies_both_of_its_branches_to_one_list`.
- **The data-deposition rank-merge machinery** (`_DATA_LEVEL_RANK`,
  `note_data_level()`, `_DEPOSITION_DATABANK_LEVELS`) is argued inline in
  `transparency/analyzer.py`. Two rules: every producible level must be a
  key of the ranking or `note_data_level()` raises by design; the deposition
  list deliberately excludes reference-only databases (dbSNP, OMIM, RefSeq…).
  Three tests in `test_transparency.py` pin it.
- **A bmlib defect in the full-text request logs ERROR and does not raise**
  (#187). `_fetch_europepmc_fulltext` classifies what `client.get` raised
  against a restated `_BUG_TYPES` and logs a `TypeError`/`AttributeError`/
  `NameError`/`KeyError`/`IndexError` at ERROR, since those can only mean
  bmlib is wrong — but it still returns rather than propagating, which was the
  issue's other option. Three reasons, and re-raising undoes all three: every
  network step in the module swallows its own request, so one dead API cannot
  cost an analysis (`analyze()` itself wraps nothing, which is why each step
  must); `fulltext/service.py` — the precedent #187 itself cites — reports a
  `_BUG_TYPES` member through `on_bug` and continues, rather than raising —
  **at WARNING, not ERROR**: `on_bug` is `_warn_swallowed_bug`, which routes
  through `_warn_once`, and that module has no `logger.error` at all, so it is
  the precedent for continuing and `jats_parser` is the precedent for the
  level (PR #192's review); and making *this* step alone fatal changes what
  a public `analyze()` may raise while `_check_crossref`'s identical defect stays
  swallowed one method away. The ERROR is what an operator acts on; the stored
  `REQUEST_FAILED` is what the result is audited by afterwards. Tests:
  `TestAnAttemptThatGotNoAnswerSaysSo::test_a_bmlib_defect_is_reported_as_one`
  and `::test_a_bmlib_defect_does_not_cost_the_analysis`.
- **`_BUG_TYPES` is restated here too, not imported from
  `bmlib.fulltext.service`** (#187). The `_NESTED_ARTICLE_ELEMENTS` decision
  above, one constant over, and for the same reason. Unlike the samplers'
  predicates — which must *differ* from the code under test — the two copies
  must **agree**: this is one claim about Python's exception hierarchy, not a
  judgement about anyone's data, and the drift that matters is one-sided (a
  type added to `fulltext`'s copy alone goes on being held at DEBUG here). So
  it is pinned rather than left to prose:
  `tests/test_transparency.py::TestTheRestatedBugTypesMatchTheOtherModules`.
  What is load-bearing is what the list *excludes* — `ValueError` carries
  `json.JSONDecodeError`, `SyntaxError` carries `ET.ParseError`,
  `RuntimeError` carries `RecursionError`, and `OSError` is the environment —
  so adding any of the four would report a remote-data failure as a bmlib
  defect and break the ERROR level's meaning from the other side. **The
  exclusions are pinned by `isinstance`, never by `not in _BUG_TYPES`**
  (PR #192's review): a membership test sees only the names it was given,
  so replacing `KeyError, IndexError` with their shared base `LookupError`
  in *both* copies passed the whole suite — the agreement test saw two
  edited copies agreeing and the exclusion test saw a name nobody had told
  it about, while the deny-list had silently widened to every `LookupError`
  subclass. Test the relation the code uses.
- **`analyzer_version` is deliberately not bumped for the `NOT_SERVED`
  narrowing** (#191, raised in PR #192's review). Narrowing a published
  enum member's meaning is normally a migration problem: a stored
  `not_served` written before the change may have been a 503, and after
  it the member is documented as *"Europe PMC answered HTTP 404"*, so a
  consumer joining an existing corpus would read legacy rows as 404s —
  the failure mode `full_text_status=None` exists to prevent one field
  up. It does not arise here, and the reason is release scope rather
  than design: `FullTextStatus` was added by #161 in the **same
  release, 0.11.0**, so no published version of bmlib wrote the field
  with the old meaning and the two meanings never shipped apart. Only a
  corpus written from unreleased `main` between #161 and #191 can hold
  the old meaning, and nothing distinguishes it there. Do not re-open
  this as a compatibility gap — but note that the argument expired the
  moment `FullTextStatus` shipped in 0.11.0: a *later* narrowing of any member
  needs the bump, and `analyzer_version` has never been moved off `1.0`.
- **The empty-body guard is `not served`, never `not served.strip()`** (#190).
  It sits at the status dispatch, above all four refusals, because an empty
  body is not a claim about a document's shape — nothing arrived to have one.
  Tightening it to `.strip()` looks like the same test and is not: a body of
  whitespace *did* arrive, and moving the boundary makes the entirely-nested
  branch unreachable for a document whose nested regions strip out leaving
  whitespace. Pinned both ways —
  `::test_an_empty_body_is_not_a_refusal_that_did_not_happen` and
  `::test_a_whitespace_only_body_is_still_entirely_nested_not_empty` — and
  the second is what a mutant flips.
- **`NOT_SERVED` is Europe PMC's *not served* and nothing else** (#191) —
  the 404, and since #457 a 500 for an `isOpenAccess: N` record (see the
  #457 entry below). It used to take every
  non-200 and every raised request, which generalised the DEBUG level's own
  measurement past what that measurement looked for. Do not re-widen it to
  save a branch: a 429, a 503 or a 403 is not Europe PMC saying it holds no
  full text for this article, and with `cache_results` defaulting `True` and
  no retry anywhere in `transparency/`, an outage window that stores
  `NOT_SERVED` caches absences indistinguishable from legitimately
  closed-access papers. Measured 2026-09-05 over 200 stratified live probes:
  81 of 81 non-200s were 404, so every non-200 the quiet branch has been seen
  to take is one and the loud one fires on nothing in a healthy draw (a draw
  that predates the endpoint answering 500 in the 404's place). That
  draw addressed records as `_check_europepmc` addressed them *before* #188,
  so it is over a superset of what this branch now takes — the committed
  instrument reports the narrowed population separately (3 of 9 on
  2026-09-09), and what the level actually rests on is that an
  `isOpenAccess: N` record with a good accession still 404s, 0 of 53.
- **An address is recognised by its shape, not by the record's `source`**
  (#188). The measurement that sized this reads *"the accession expression is
  right for `PPR` and never right for `MED`, and the record's own `source` is
  what separates them"*, which is true and is not the rule that got written.
  The two agree on every population drawn; they differ where an
  accession-shaped identifier arrives under a source nobody has enumerated,
  and there the allow-list refuses a fetch that would have worked. That is the
  loss this issue's own comment calls worse than the wasted request it saves,
  and it is `_check_europepmc`'s dropped `source` guard (#184) waiting to
  happen again. `fullmatch` on `(?:PMC|PPR)\d+`, so `"PMC123\n"` is not an
  address — `fulltext/service.py`'s `_PMC_ID_RE` for the same reason, and the
  two modules still deliberately disagree about the identifier. Do not
  "simplify" this into a `source` test, and do not delete the `or id`
  fallback: 75,841 `SRC:PPR AND IN_EPMC:Y` records have no other address.
- **It stores `NOT_ATTEMPTED` rather than a member of its own** (#188). The
  member reads *"no request was made, and Europe PMC's own answer is why"*,
  and the record **is** Europe PMC's answer: it names no accession for this
  article. That reading is exact here — which is precisely what #207 says it
  is not for the sibling cause one guard up (a record claiming `inEPMC: Y` and
  carrying nothing at all, which is malformed and WARNs). Two guards, two
  levels, one status. Do not fold the two guards together to save a branch:
  the levels are the difference, and this one fired for 43 of the 123 records
  of a source-stratified draw where that one measured 0 of 124. (A share of
  that draw, not a rate over a caller's corpus, which follows its source mix
  and is not measured.)
- **The full-text endpoint keeps its shape table on a rule the other five do
  not get** (#216, from that instrument's own first run).
  `shapes_reportable`'s second rule — *"a probe that reached no body is as
  uninformative as a throttled one"* — was written for five endpoints at which
  a non-200 is close to unheard of. `europepmc_fulltext` is the one whose gate
  (`inEPMC`) is deliberately wider than what it serves; applying the rule
  reported ERROR and flipped the exit code on a clean run. **Two mechanisms
  produce that 46 of 52 and only one is the gate**: 3 of the 9 accession
  addresses 404 because `inEPMC` is wider than the open-access subset, and
  the other 43 are `id-not-an-address` probes the script deliberately keeps
  making after #188 stopped bmlib making them. The exception is right either
  way, and the majority is the second mechanism — so *"a 404 is the ordinary
  majority outcome"* must not be carried out of this row. The exception is a
  named set of exactly one member (asserted), it drops only that rule
  (throttling and the empty-population floor still apply), and every row
  carries its Wilson interval, so a distribution over six bodies prints as
  one; it **is** the `bool(shapes)` floor PR #213 removed, restored here and
  nowhere else, and the interval is what makes it safe. Do not generalise the
  exception to another endpoint without a draw saying its non-200 is ordinary
  — that is #191's rule one instrument over.
- **The five `_ORDINARY_STATUSES` sets are empty as a measurement, not as a
  placeholder** (#193). A status is quiet only where a draw measured it to be
  that endpoint's ordinary outcome, which is #191's rule stated forward
  instead of backward. `scripts/sample_api_failures.py` read 0 non-200s at
  all five endpoints over 240 drawn records (2026-09-06; upper bounds
  2.1%–6.8%), so nothing has earned one and every non-200 warns. Do not
  populate a set to quieten a log — run the sampler.
  `::test_no_endpoint_claims_an_ordinary_status_today` is the gate, and the
  mechanism is exercised separately so five empty sets are not mistaken for
  wiring that does not work.
- **`TransparencyResult.trial_results_compliant` is a bare `bool` and `False`
  covers two claims; the *step* no longer does** (#193, #194, and PR #195's
  review, which reopened this entry). It first read that
  `_check_trial_results`' own `bool` was a deliberate residual because #194
  had been fixed by correcting the header. That was wrong on its own terms:
  correcting the header narrowed the false claim from *always* to *whenever
  ClinicalTrials.gov does not answer* and left the conflation intact, so a
  404, a 403 or an unusable body still made the caller store *"Registered
  trial without posted results"* — a persisted claim about the trial that
  bmlib has no evidence for. The remedy cost six lines and needed no new
  vocabulary, `_INDICATOR_RESULTS_NOT_CHECKABLE` having existed all along for
  the other-registry case, so the deferral was resting on a cost comparison
  ("the `FullTextStatus` argument one endpoint over") that overstated it.
  `_check_trial_results` is now `True` / `False` / `None`, and the caller
  reports three outcomes — **four since #206**, which added
  `PARTLY_ANSWERED`; this entry is reopened in place rather than left counting
  three, the convention this register keeps.

  **The residual was taken too, one session later** (#198). It was recorded
  here as *"not worth a schema change today"* — `trial_results_compliant` is
  `False` for *"asked and answered no"* and for *"could not be checked"*
  alike, `risk_indicators` distinguishes them, and no downstream was newly
  wrong. Two things overturned that. The read it asks of a downstream is one
  neither known downstream makes (both render the flag), which is precisely
  how #194 published a false claim for a release; and the schema was already
  moving in the same unreleased batch, so the recompute a downstream owes for
  #184 and #194 covers this field for free, where after a release it would
  cost a second one. **The cost of a schema addition is not a constant — it
  depends on what else is unreleased beside it**, and this entry priced it as
  though it were.
- **`_find_trial_ids` takes the record and cannot fetch, and the fallback is
  not coming back** (#202). It was a method taking a client, falling back to
  its own Europe PMC search when no record was passed — which reads as
  convenience and was in fact a defect, since `epmc is None` is what a
  *failed* search returns, so an outage issued the identical failing search
  twice per document and (after PR #195) reported it twice. Restoring the
  fallback restores that: the two `None`s are indistinguishable at the
  signature, and no sentinel is needed once the parameter is mandatory.
  `analyze()` is the only caller and has always had the record in hand. A
  trial id scraped out of an abstract bmlib never received is not a thing that
  can happen.
- **The provenance line is appended after every step, not where the status is
  decided** (#203). It reads like misplaced code — the status is set deep in
  the full-text path and the line is appended near the end of `analyze()` —
  and moving it is what reintroduces the defect. `_merge_pubmed_signals`
  retracts indicators, so a line appended before it is inside the retraction
  window and protected only by staying out of
  `_INDICATORS_RETRACTED_BY_PUBMED_COI` — set membership, which is exactly
  what went wrong in #161 and again in #193. Appending afterwards makes the
  protection structural. Measured, and stated per edit rather than in the
  aggregate (PR #205's review): both single-edit mutants are *behaviourally*
  equivalent, but only one is unobserved — moving the append above
  `_merge_pubmed_signals` survives all 411 of `test_transparency.py`, while
  putting a provenance line into the retraction set reddens 2. Never appending
  it at all reddens 5, and breaking both protections together reddens the 3
  written for it.
- **`REQUEST_FAILED` and `NOT_CHECKABLE` share one indicator string and are
  still two enum members** (#198). It looks like the vocabulary disagreeing
  with itself. The prose deliberately does not split them — *"posted-results
  status could not be checked"* is the identical claim and puts nothing in
  ClinicalTrials.gov's mouth, and nothing downstream can act on the difference
  in a sentence — while the enum must, because *"would re-running change
  this?"* is `yes` for one and `no` for the other, results are cacheable, and
  nothing in `transparency/` retries. Prose is for a human deciding what a
  score means; the enum is for a caller deciding what to re-run. The same
  division `FullTextStatus` makes between `NOT_SERVED` and `REQUEST_FAILED`.
- **The sampler uses the analyzer's client, not a sampler one** (PR #195's
  review). It opened with `timeout=45.0, follow_redirects=True` where
  `analyze()` uses `_HTTP_TIMEOUT_SECONDS` and httpx's default `False`, so a
  3xx — which `FullTextStatus.REQUEST_FAILED` names explicitly as an outcome —
  was a 200 to the sampler and a dropped response to bmlib, and a slow reply
  succeeded here and timed out there. A measurement taken under a laxer
  transport policy than the code uses is a measurement of a different client,
  which is the same failure as measuring a different URL or a different
  header. `follow_redirects=False` is written out rather than left to the
  default, because here it is a decision.
- **`_user_agent` appends `python-httpx`, and keeps it** (#194, #606).
  On 2026-09-06 ClinicalTrials.gov's edge refused every other header shape
  measured — `curl`, `python-requests`, `Python-urllib`, `Go-http-client`,
  `PostmanRuntime` and a browser string included — with a bare 134-byte 403,
  so the token was the whole reason step 6 of the pipeline worked. On
  2026-11-07 every shape probed served 200 (#606). Do not "tidy" the token
  out anyway: it costs nothing and the edge's rule may come back. It is appended to bmlib's identification rather than
  replacing it, since CrossRef and NCBI both ask a caller to name itself, and
  it is true — bmlib *is* httpx here. **No test can hold this**, every test in
  the suite mocking its client, which is exactly why the 403 survived a whole
  release; the sampler is the guard, and the unit tests only stop the token
  being dropped by a tidy-up.
- **The sampler imports the analyzer's URLs and header, against the rule its
  siblings follow** (#193). Every other live runner in `scripts/` is forbidden
  from importing the predicate it measures, because a corpus labelled by the
  rule under test can only confirm that rule. Neither import here is such a
  predicate: this script's subject *is* the request, so a restated literal
  would measure somebody else's endpoint — which is precisely how #184 lived a
  release, and #194 the same thing in a header.
  `TestTheSamplerProbesWhatTheAnalyzerRequests` drives both and diffs, rather
  than asserting that a constant was imported, which a restated literal
  passes.
- **Four more, each argued where it lives and each with a test naming it:**
  `TransparencySettings.filtering_enabled` / `max_concurrent_analyses` /
  `cache_results` are caller-owned orchestration hints, not dead code;
  `outcome_switching_detected` stays reserved and always `False` (kept in the
  schema so persisted results need no migration when detection lands); a
  PubMed record with no `<CoiStatement>` leaves `coi_disclosed` alone (absence
  means the publisher supplied none); and `<DataBankList>` accessions are
  validated as `NCT\d{8}` before becoming a URL, though an entry failing
  validation still counts as registered — registration is separate from
  followability.

- **`_check_trial_results` keeps its `isinstance(data, dict)` although
  `_request_json` now guarantees one** (#199). Since `_request_json` returns
  `dict[str, Any] | None`, that branch is reachable only for `None`, so it
  reads as dead code a `data is None` would say more plainly. It is kept as
  the second of two independent protections at the one site in the module
  where an unusable body did not merely raise but **published a false finding
  about a trial for a whole release** (#194) — the redundancy #203 argues for,
  placed where the measured cost of getting it wrong is worst. The comment at
  the site was rewritten when the guard moved; do not narrow it back on the
  grounds that mypy proves it redundant, because what it defends against is a
  future change to `_request_json`'s promise, which mypy would happily accept.
  **PR #208's review found this entry unenforced** — narrowing it passed the
  entire suite, `_request_json` having closed the only path that reached it
  with a non-object — so `test_an_unusable_body_is_refused_at_this_site_too`
  stubs the boundary, which is the only way left to exercise what the guard
  defends. The prose is the argument; the test is the enforcement.

- **`_request_json` promises a JSON *object*, and an endpoint that legitimately
  serves an array must get its own helper rather than a flag on this one**
  (#199). All four endpoints this helper serves answer with objects — PubMed
  is the fifth endpoint the module calls and reads XML through
  `_request_text`, so it is not one of them (PR #208's review) — and every
  reader here uses `.get()`, so narrowing the return type made three existing
  `dict | None` annotations true rather than adding a claim. Widening it back
  to `Any` — or adding an `allow_array=` parameter — reopens the 12 escapes
  the narrowing closed, for every caller and not only the new one. This is
  `_request_text`'s rule about `headers` one method up: add the second helper
  when the second endpoint arrives, not before.

- **The JSON coercers are coercers and not reporting guards** (#199).
  `_json_object`, `_json_text`, `_json_count` and `_epmc_records` return an
  empty value rather than logging, which reads as swallowing. The request
  itself has already been reported at `_request_json`, and a value of the
  wrong type is the *absence* of the value that was asked for — exactly what
  every reader here already does with an absent key. Adding a line per
  coerced value would emit one per field of every malformed body, which is
  the 200-identical-lines shape `jats_parser` settled.
  **Two corrections from PR #208's review.** The original entry said the
  request *"has already been reported at `_request_json`"*, which is false for
  precisely the case the coercers exist to handle: a 200 carrying a
  well-formed object whose *value* is wrong is reported nowhere, at no level.
  And `jats_parser` settled the 200-lines problem by **counting and reporting
  once per article at WARNING** (`rejected_spans`, `formulas_dropped`), not by
  silence — so that precedent rules out a line *per field*, not reporting.
  The silence is therefore a choice and not a consequence, and the
  per-analysis tally the precedent actually suggests is filed as #209 rather
  than argued away here. **Taken** *(0.11.0)*: a present-but-wrong-typed
  value is tallied at the coercer and `analyze()` reports the tally once, at
  WARNING, naming each field and the type received; `None` (absent or JSON
  `null`) is not a coercion. The tally is a `ContextVar` rather than a field
  on `_Analysis`, because the reads sit in pure functions several frames below
  any carrier. **Not taken**: persisting it on `TransparencyResult` — #209's
  open question, a schema addition decided on purpose rather than in passing.
  #226 (a wrong-typed `hasResults` storing `REQUEST_FAILED` with no line) is
  closed by the log half alone.
- **The three ways a PubMed body can carry no `PubmedArticle` do not share a
  level** (#218). One DEBUG line would have been the cheap reading of the
  issue and would have repeated #191 exactly: the draw that sized the branch
  — `no-citation` for 50 of 60 served bodies on **2026-09-09**, the run that
  first carried the counter; quoting it against the 09-08 draw attributes a
  reading to an instrument that could not produce it — is heavily NCBI
  Bookshelf, so
  it licenses a quiet level for **book records** and says nothing about the
  other two. A book record is declined by name and carries none of the three
  signals (0 of 60 `statpearls[book]` and 0 of 100 `pubmed books[filter]`,
  probed 2026-09-10), so nothing is lost and it is DEBUG. An empty
  `<PubmedArticleSet>` means NCBI holds no record for an identifier bmlib was
  given or derived, which is a fact about the identifier and WARNING. Anything
  else that parses is a document bmlib does not recognise, also WARNING, with
  the root element named. Do not fold them back together, and do not read the
  50 of 60 as a rate: a stratum is one contiguous cursor page.
- **`<PubmedBookArticle>` stays unread, and the reason is now a measurement
  rather than a DTD reading** (#218's second question). The old comment
  asserted from the DTD that a book carries no `<CoiStatement>` and no
  `<DataBankList>`, and conceded `<GrantList>` was being given up unmeasured.
  Across 160 live book records not one carries any of the three. Reversing
  this means changing
  `tests/test_transparency.py::TestABookRecordCarriesNoneOfTheSignals`, which
  exists so the decision cannot be re-opened by inspection.
- **`<eFetchResult><ERROR>` at HTTP 200 is a different request's shape**
  (#218). Both the issue and `scripts/sample_api_failures.py` named it as a
  population reaching the no-citation branch, and the claim is not wrong — it
  is about the **history-session** efetch, which is why
  `publications/fetchers/pubmed.py` refuses a root that is not a record set,
  and probing an evicted session on 2026-09-10 reproduced it at 200.
  `transparency` fetches **by id**, where the same probe read 400 for a
  malformed id list (which id was not recorded; of the shapes #470's probe sent on 2026-10-16, only the digit-free `abc` drew a 400) and an empty
  record set for an id NCBI does not hold. So
  nothing was built for it here; the unrecognised-document branch takes it if
  some other error class turns out to arrive at 200, two classes on one
  request shape not being every class. Do not "reconcile" the two modules'
  comments by changing either — they describe different requests.
- **The truncated accession list and the unanswered accession are one status
  member, and only the first gets a line** (#206). Both mean bmlib did not ask
  about every accession, so neither leaves `NOT_POSTED`'s claim about the
  paper earned; they share `TrialResultsStatus.PARTLY_ANSWERED` and
  `_INDICATOR_RESULTS_NOT_CHECKABLE` for the reason `REQUEST_FAILED` and
  `NOT_CHECKABLE` already share a string. The question that does earn a
  separate member elsewhere — *"would re-running change this?"* — separates
  nothing here: a re-run under the same cap truncates identically. The **log**
  splits them because raising the cap is an action an operator can take, and
  an unanswered accession already has a line from `_request`.
- **`PARTLY_ANSWERED` is on the unanswered side of the partition** (#206).
  ClinicalTrials.gov did answer for some accessions, so the answered side
  looks defensible; it is not. `is_answered` exists so a downstream knows
  whether `trial_results_compliant` means what it says, and both known
  downstreams render that flag — `False` under `is_answered` `True` is
  read as *"the trial fell short"*, the unearned sentence #198 exists to stop
  being published.
- **The cap is reported, not raised** (#206). `MAX_TRIAL_IDS_TO_CHECK = 3`
  bounds requests per paper, and how far the accession-count distribution runs
  past three is unmeasured — `scripts/sample_api_failures.py` records each
  paper's count before the cap, so a run would answer it with one more report
  line; `summarise_trial_checks` prints the verdict distribution and the
  truncated share, not the distribution of the count. What the 2026-09-08
  **trial-enriched** draw did establish is that the cap truncates 8 of 30
  papers naming an accession against a partly-answered check of 1 of 30, which
  reverses the issue's own emphasis. Read the 1 as a **floor**: that draw
  predates PR #213's correction of `TrialCheck.answered`, which counted HTTP
  200 where bmlib counts a non-`None` return and so deflated exactly that row,
  while the truncation count derives from `found > probed` and is unaffected —
  which is why the comparison rests on the 8. Do not raise the constant on
  that evidence: it sizes *how often* the cap bites and not *by how much*.
- **The cap's WARNING is gated on the walk not having concluded `POSTED`**
  (#206). A posted result settles the paper, so the accessions behind it cost
  nothing and a line there would be noise on the one outcome beyond doubt. It
  is deliberately **not** gated on the resulting status: a walk where nobody
  answered reaches `REQUEST_FAILED` and the truncation is still real, and
  hiding it behind an outage would conflate two causes calling for different
  actions. Metric test:
  `tests/test_transparency.py::TestAPartialResultsCheckIsNotAFinding`.
- **A repeated accession is deduplicated at the parser** (#206, PR #225's
  review). MEDLINE's `<DataBankList>` is `(DataBank+)` and each `<DataBank>`
  carries its own `<AccessionNumberList>`, so one paper naming one trial twice
  is well-formed input — the shape `publications/` already collapses for
  `<Grant>` at 31 of 575 entries across 200 records. While `answered` was a
  `bool` and the cap was silent it cost only a redundant request; #206 made
  `len(ct_ids)` a WARNING's denominator and `dropped` the thing that decides
  `PARTLY_ANSWERED`, so four entries naming one trial reported a truncation
  that lost nothing and retracted a `NOT_POSTED` ClinicalTrials.gov had
  answered for every distinct trial the paper named. That is #206's own false
  claim in the mirror, manufactured by its fix. It is fixed at
  `_parse_pubmed_signals` rather than at the walk because the field is what
  the sampler reads too, so the instrument's own truncation count would
  otherwise be inflated by repeats; `_find_trial_ids`, the other producer, has
  deduplicated since #202, and the walk therefore receives a clean list from
  both. Order-preserving: the cap slices by the paper's own order.
- **The cap's WARNING names the accessions it dropped** (#206, PR #225's
  review). They are the whole of what raising the cap would recover, and
  without them the line had no subject at all — in the same commit whose other
  half threads a PMID through `_parse_pubmed_signals` for exactly that reason,
  and in a module whose `TransparencySettings.max_concurrent_analyses` makes
  interleaved lines the expected case.
- **The book branch tests children, and every child** (#218, PR #225's
  review). `.//PubmedBookArticle` matched a book anywhere in the document and
  was tried first, so a legal mixed set — `PubmedArticleSet` is
  `(PubmedArticle | PubmedBookArticle)*` — reported an article record carrying
  no `<MedlineCitation>` at DEBUG on the strength of its book neighbour. The
  160-record draw licensing that level is of responses that **are** book
  records, which is narrower than *"carries one"*, so the descendant test was
  #191's defect inside #218's own fix. A document whose own root is the book
  element takes the unrecognised-document branch: NCBI wraps every record in a
  set, so bmlib has no measured reading of a bare one.
- **`TrialResultsStatus.PARTLY_ANSWERED` merges its two causes because they
  co-occur, not because the usual criterion merges them** (#206, PR #225's
  review). *"Would re-running change this?"* is `no` for the cap and `yes` for
  an accession that did not answer, so the criterion that earns
  `REQUEST_FAILED` and `NOT_CHECKABLE` separate members does discriminate here
  — the first draft of the argument reasoned about the cap alone and
  generalised to the member, which is #191 one more time. What rules a split
  out is that the walk computes `unestablished = dropped + asked - answered`,
  a **sum**: one paper can have both causes at once, so splitting needs three
  members or a second field. The residual is real and filed: a downstream
  doing selective backfill cannot ask *"retry, or change the config?"* of the
  stored value.
- **A full-text 500 is `NOT_SERVED` only for a record listed not open
  access, and `isOpenAccess` gates nothing** (#457, option 2 chosen by the
  maintainer 2026-10-13; argued inline at the 500 branch of
  `_fetch_europepmc_fulltext`). Since at least 2026-10-12 (first seen then)
  Europe PMC answers 500 where it answered 404 for an article it does not
  serve, with a generic error body carrying nothing that tells it from a
  server fault. Do not map **every** 500 to `NOT_SERVED`: that stores an
  outage as Europe PMC's answer, the false claim #187 removed, for
  open-access records that serve (122 of 124 over the addresses bmlib
  sends, a run of the committed sampler on 2026-10-15). And do not map a 500 for
  an **open-access** record to `NOT_SERVED` either (#462, kept by the
  maintainer 2026-10-15): the same run saw 2 of 124, both preprints — 0 of
  the 2 open-access `PPR` accessions sent, against 15 of 15 served in a
  hand-taken draw of 2026-10-13, unreconciled — and
  `REQUEST_FAILED` — no document, and Europe PMC did not say it holds none —
  is true of a 500, while one request cannot tell a decline from an outage. Do not turn the flag into a
  **gate** either (skip the request for `isOpenAccess: N`): that is the
  narrowing #216 refused, since a floor is not a proof and a gate loses an
  article that would have served, where interpreting an answer loses nothing.
  `"N"` is matched exactly, as `inEPMC` is against `"Y"`. **The cost is
  accepted, not overlooked**: a genuine outage, and a URL bmlib builds
  wrongly, are now silent for every `"N"` record — the endpoint answers 500
  for any single-segment identifier — and the remaining live signal is an
  open-access record's 500, which still WARNs. The URL is held by
  `TestTheFullTextUrlIsTheOneEuropePmcServes`, and the sampler's
  `refutations_of_457` fails closed on a closed-access address that serves.
  Tests: `tests/test_transparency.py::TestAFiveHundredForAClosedAccessRecordIsNotServed`.
- **A full-text body httpx cannot decode is the refusal `UNDECODABLE`, not
  `REQUEST_FAILED`** (#463; the maintainer's choice, 2026-10-16). Argued
  inline at the body read in `_fetch_europepmc_fulltext` and on the member
  in `models.py`. Bytes arrived at HTTP 200 and the same bytes come back on
  every re-run, so `REQUEST_FAILED`'s *"re-running may change this"* would
  mislead; #190's empty-body argument does not reach it, since something
  arrived. Do not "simplify" it into `REQUEST_FAILED`, and do not widen it
  either: only a declared codec that does not decode bytes to text, or a
  `ValueError` from the decode, is the remote's bytes. Anything else the
  read raises (an unread stream, a `MemoryError`) is this side's and stores
  `REQUEST_FAILED` (PR #466's review). An empty body stays `REQUEST_FAILED`
  under any charset. The body is decoded under the charset the remote
  declares, not sniffed from the XML declaration or forced to UTF-8, so a
  UTF-8 document mislabelled `charset=utf-16` or `charset=rot13` is
  refused: honouring the label is the choice, and no draw has seen one. The
  Rust port stores `RequestFailed` for the equivalent body, filed as #467.
  Tests:
  `tests/test_transparency.py::TestABodyNoParserCanBeHandedIsReported::test_an_undecodable_full_text_body_is_a_refusal`
  and `::test_a_read_failing_on_this_side_is_not_the_remotes_refusal`.

## Repository process

- **Squash, rebase and merge commits are all enabled on purpose — do not
  disable two of them to protect the release tag** (#78, closed 2026-08-13).
  The old release recipe required `--merge` so the tag landed on `main`'s
  first-parent line, and #78 proposed enforcing that with one
  `gh api -X PATCH`. Measured before acting: **8 of the last 40 merged PRs
  landed as single-parent commits** (#60, #62, #63, #65, #66, #69, #74, #76),
  each collapsing a 3–7 commit branch, so squash is a deliberate habit for
  ordinary feature PRs and not an accident waiting to bite. GitHub cannot
  condition the merge method on the branch — `allow_squash_merge` is
  repo-wide and no ruleset rule expresses "release PRs must be merge
  commits" — so enforcement would have cost the habit to protect one PR a
  month.

  **The requirement was removed rather than enforced.** `main`'s tip is on
  `main`'s first-parent line under every merge strategy, so the recipe tags
  `main`'s tip after `git pull --ff-only`. The two guards it carries replace
  a constraint that never checked what mattered: `HEAD == origin/main`
  catches a stale local `main`, and grepping `__version__` at the tag target
  catches tagging a commit that does not carry the version — which is the
  failure `release.yml` would otherwise find *after* the release is public
  and the version burned. Neither is something a merge method could have
  caught. The recipe is in `docs/RELEASING.md`.

  The `protect_main` ruleset is a separate thing and closes none of this: it
  covers deletion, non-fast-forward pushes and code scanning, and is silent
  on merge strategy.

## Type checking (#81)

- **`**kwargs: object` and `**kwargs: Any` coexist on purpose — do not make
  the 25 sites uniform.** Seven bags are `Any`, eighteen are `object`. The
  trigger is narrower than "is it splatted?", and getting it wrong in either
  direction is why this entry exists: a bag needs `Any` when it is splatted
  into a callee that still has **a typed named parameter the call does not
  itself fill**. `object` is the stricter annotation and cannot survive that
  case — a parameter declared `str | None` will not accept an `object`, so
  `**dict[str, object]` makes the forwarding call *unchecked* rather than
  checked. It produced nine of the errors #81 fixed.

  "Splatted" alone does not decide it. `LLMClient.chat` and `LLMClient.embed`
  are both splatted into typed signatures and both correctly keep `object`,
  because they pass every named parameter of the callee explicitly and the
  residual can only land on the callee's own `**kwargs: object`. A reader
  applying the looser rule would "fix" two sites that are already right.

  The seven: `agents/base.py`, `llm/client.py` (×2, `generate` and
  `embed_batch`), `llm/providers/get_provider()` — where the rule is written
  out and which the other three point back to — plus `providers/ollama.py`
  (×3, at the two `ProviderCapabilities`/`ModelMetadata` subclass
  constructors and `embed`), which predate #81 and obey the same rule.

  What the widening does **not** cost is the boundary: `object` already
  accepts every keyword argument a caller can pass, so the two annotations
  are indistinguishable from outside. The loss is confined to the body, and
  all seven bodies only forward. That is what makes keeping the other
  eighteen at `object` worth doing rather than merely tidy — and why
  widening them would weaken annotations that cost nothing today, while
  narrowing the seven re-breaks the calls.
- **`_reject_unusable_stream()`'s `isinstance(handle, io.TextIOBase)` is
  unreachable per the annotation, and stays.** Nothing can subclass both
  `IO[bytes]` and `TextIOBase`, so `warn_unreachable` calls the body dead. The
  annotation is a request, not an enforcement, and the guard exists for the
  caller who passes `open(path)` in text mode — which the signature's `str |
  Path` branch makes a plausible slip. Deleting it to satisfy the checker
  restores a failure inside `codecs` reading "can't concat str to bytes",
  which names nothing the caller did. Argued inline; carries
  `# type: ignore[unreachable]`.
- **Deliberately-unchecked code takes an inline `# type: ignore[code]`, never
  a per-module `ignore_missing_imports` override.** `warn_unused_ignores`
  reports an inline ignore the day it stops suppressing anything; it can never
  report a stale override. #81 removed a stale `# type: ignore[arg-type]` in
  `retractions.py` that this setting caught. bmlib now has **no untyped
  imports at all** — see the next bullet.
- **`pdf_converter.py` imports `pymupdf`, not the legacy `fitz` alias, and
  the `pdf` extra floors at a release that ships `py.typed`.** PyMuPDF added
  the marker in 1.27.1, but `setup.py` writes it only into the `pymupdf`
  package; the three modules it copies into `fitz/` are never covered. So
  `import fitz` costs a `# type: ignore[import-untyped]` that **no PyMuPDF
  release can ever retire**, and that ignore switches off type checking for
  the whole module — verified: under the alias, a call to a non-existent
  PyMuPDF attribute is not reported; under `import pymupdf` it is an
  `attr-defined` error. This is the case the previous bullet's convention
  cannot handle, because the ignore would never go stale and so would never
  be revisited. The floor is `>=1.28.2` (current when set); `>=1.27.1` is
  the minimum the type reason justifies, with the module name itself
  arriving in 1.24.3.
- **`fetch_pubmed()`'s `count == 0` return stays *ahead* of the
  history-session guard, and that is only safe because `_esearch()` refuses
  an absent `<Count>`.** With `usehistory=y` NCBI returns a session even for
  a zero-hit day, so an empty day legitimately needs no session and must
  report `completed` — moving the guard first turns every quiet day into a
  `failed` fetch that `sync` retries forever. But the ordering means
  anything that reaches `count == 0` bypasses the guard entirely, which is
  how a rejected search used to sync as a quiet day: `_text()` returns
  `None` for an absent element and `or "0"` made an `<ERROR>` document a
  count of zero. The two decisions hold each other up — keep the ordering,
  keep the refusal, and do not collapse the refusal back into `or "0"`.
  Pinned by `test_a_rejected_search_is_not_reported_as_a_quiet_day` and
  `test_a_genuinely_empty_day_still_completes`; both verified by mutation.
- **mypy must run in the dev venv, and `uv run mypy` takes no arguments.**
  Every extra but psycopg2 ships its own `py.typed` — that one is covered by
  `types-psycopg2` in the `dev` extra — so against a bare interpreter mypy
  reports the optional imports *and `jinja2`, a core dependency*, as missing
  stubs. #81 opened claiming 24 errors in 15 files because of exactly this.
  Installing the extras took it to 22 in 11; adding `types-psycopg2`, which
  #81 also did, retires the two `psycopg2` errors and leaves **20 in 10** —
  which is what re-running the gate against `main` in a `.[all,dev]` venv
  reproduces today. Scope and settings live in `pyproject.toml` so the bare
  command is what CI's `types` job runs.

## Positional stability

- **`Publication.pmcid`, `BaseAgent.__init__`'s `embedding_model`, and
  `TransparencyResult.unknown_reason` are each declared last** on their
  dataclass/signature — downstream projects construct positionally, and any
  other placement shifts every following argument silently. Pinned by
  `test_positional_construction_is_stable_across_versions`.

## db / llm / agents

- **PostgreSQL transaction nesting is detected from bmlib's own open-block
  count, not psycopg2's status**, keyed by *(thread, `id(conn)`)* — see
  docs/ARCHITECTURE.md for why both parts are load-bearing.
- **`transaction()` refuses an autocommit connection rather than adapting to
  it** (#449, option 1 chosen by the maintainer 2026-10-08). It does this for
  psycopg2 `autocommit = True` and for Python 3.12+ `sqlite3`'s
  `autocommit=True` *and* `autocommit=False`. Do not "support" a mode by
  issuing a `BEGIN` (the issue's option 2), or by counting depth for
  `sqlite3`'s PEP 249 mode. Each is a second commit path that
  `_is_nested`, `owns_commit()` and `create_tables()` would all have to agree
  with. `connect_sqlite()` and `connect_postgresql()` never produce these
  modes, and a refusal costs the caller one line where adapting would cost
  every reader of this module a second model. **`autocommit=False` is refused
  though the issue named only `True`**: measured, it reads every block as
  nested, so nothing ever commits. That is the same silence, so it gets the
  same remedy. **A connection that is not `sqlite3`'s must report
  `autocommit is False`** (PR #450's review): absent or non-bool, it cannot
  show the block would be atomic, and a non-delegating wrapper round a
  psycopg2 connection with autocommit on is #449's own silent case, so it is
  refused rather than trusted — do not relax it to "refuse only `True`".
  **`create_tables()` refuses too**, because its commit test *is*
  `transaction()`'s nesting rule and fails on the same connections. **The
  outermost block re-checks on exit** and raises `RuntimeError`; it is not a
  test for every early end of a transaction (an in-block `commit()` followed
  by more DML under the default `isolation_level` reopens one implicitly and
  is indistinguishable), and is not meant to be. `sync()`'s own entry call is
  an **equivalent mutant** now: `ensure_schema()`'s first act is
  `create_tables()`, which refuses first. It is kept so the refusal at
  `sync()`'s entry does not rest on that ordering, and
  `test_sync_refuses_before_the_schema_and_before_any_fetch` pins the
  behaviour either way. Pinned by
  `test_backends.py::TestAConnectionTransactionCannotHonourIsRefused` and,
  in `test_db.py`, `TestSqliteTransactionControl`,
  `TestAConnectionThatIsNotSqlitesMustReportAutocommitOff`,
  `TestTheSchemaHelpersAreRefusedToo`, `TestConnectSqliteAsksForLegacyControl`
  and `TestAModeChangedInsideABlockIsCaughtOnExit`.
- **The Ollama raw `/api/tags` path re-implements httpx's safety defaults on
  purpose** (HTTP(S)-only scheme, bearer token stripped across cross-origin
  redirects, `"<word>:<digits>"` read as host:port). Each has a regression
  test naming it.
- **The JSON extractors prefer a whole span to a nested fragment in three
  places** (argued inline in `llm/utils.py`, `llm/json_repair.py`,
  `agents/base.py` — all guarding #33's silent truncation), **a fenced
  candidate wins on parse alone**, **`parse_json()` enforces `dict | list`**
  (a bare scalar raises → retry inside `chat_json()`), **`require_dict` has
  a third `bool` overload** (mypy does not expand `bool` into the two
  `Literal`s; CI runs ruff only, so nothing catches its removal), and
  **`salvage_json_fields()` bounds both passes with `RecursionError` caught
  wherever a candidate is decoded**. `iter_json_spans()` dedupes candidates by
  text, not position. Eleven tests pin these — seven in
  `test_json_extraction.py` (from `TestExtractJsonPrefersWholeSpans`) and four
  in `test_agents.py`.
- **`PerformanceMetrics.elapsed_time_seconds` reads `time.monotonic()`**,
  not the wall-clock timestamps it stores; `snapshot()` must copy the
  monotonic marks by hand (`init=False`). Model-inference and prompt-eval
  timers are deliberately omitted — no provider reports them through bmlib.
  Pinned by `test_elapsed_survives_a_wall_clock_step` and
  `test_snapshot_carries_the_monotonic_marks`.

## llm — what a call costs (#996, #733)

The maintainer's calls of 2027-01-01; the design is
`docs/superpowers/specs/2027-01-01-llm-pricing-design.md`.

- **An unknown price is `None`, never an estimate.** A guess read like a
  measurement: Gemini's default model was costed at $1 in, where Google charges
  $0.30. Do not add a fallback rate. `unpriced_calls` is what keeps a total
  honest, so it goes wherever the total goes.
- **bmlib fetches no price by itself.** Only the app's call to
  `refresh_prices` does, once when a key is saved and once at each start, and
  only for the provider it names. A library that calls a third party unasked
  tells it who runs which app. For the same reason the request has a
  `User-Agent` of its own, without `user_agent()`'s contact address.
- **OpenRouter, asked with its `providers=` filter.** Without the filter a row
  holds the price of whichever host OpenRouter picked. **It ignores a filter
  name it does not know, without an error**, and sends all its models (measured
  2027-01-01), so a reply that holds all five authors is refused whole. It is
  not a check to simplify away: every price in such a reply looks right.
- **A name is matched whole, whatever its capitals, or as an alias its provider
  documents**: a dated Anthropic id, Mistral's and Gemini's `-latest`, DeepSeek's
  old names. OpenAI's dated versions can differ in price, so `gpt-4o-2024-05-13`
  is not `gpt-4o`.
- **The price file has a lock of its own.** Every chat takes the lock on the
  prices in use, so that one is never held during I/O: a stalled disk would hang
  the chats.
- **A row with a condition bmlib cannot judge is left out whole**, and so is one
  with a fee per call. Its base price alone would be wrong at some hour.
- **A price in the built-in table comes from the provider's own page**, with its
  date, never copied from OpenRouter. So a cached price a page does not state is
  absent there, and `scripts/check_llm_prices.py` does not compare it: Mistral
  states none for Small 4, and OpenRouter turns Google's hourly storage fee into
  a cache-write price.
- **A long-prompt price holds from 272,001 tokens in the table and from 272,000
  in OpenRouter's list.** The providers say "above". It is one token.
- **DeepSeek's peak holds on Chinese public holidays too**, where DeepSeek
  charges the lower rate. bmlib has no holiday calendar, and a cost on such a day
  is at most twice too high.
- **No OpenRouter price is committed.** The fixtures' prices are invented, since
  its terms forbid copying the list.
- **A cancelled stream has no cost**: its counts are partial.

Pinned by `tests/fixtures/llm_prices.json`, which both languages assert, and by
`test_llm_pricing.py` and `rust/bmlib/tests/llm_pricing.rs`.

## llm — OpenAI's reasoning models (#999, #730)

The maintainer's calls of 2027-01-01. OpenAI ends `gpt-4o`, `gpt-4o-mini`,
`gpt-4.1` and `gpt-4.1-mini` on 2027-01-14, and every later model probed refused
the request bmlib sent. Probed live on 2027-01-01 on `/v1/chat/completions`, one
request a cell:

| Models | `max_tokens` | `temperature` 0 | tools, no effort | tools, effort `none` | tools, effort `low` |
|---|---|---|---|---|---|
| `gpt-4o-mini`, `gpt-4.1-mini` | taken | taken | taken | 400 | 400 |
| `gpt-5.1`, `gpt-5.2` | 400 | taken | taken | taken | taken |
| `gpt-5.4`, `gpt-5.4-mini` | 400 | taken | taken | taken | 400 |
| `gpt-5.5` | 400 | 400 | taken | taken | 400 |
| `gpt-5.6-luna`, `-terra`, `-sol`; `gpt-6-luna`, `gpt-6-sol`, `gpt-6.1-terra` | 400 | 400 | **400** | taken | 400 |
| `gpt-6-astra`, `gpt-6.1-sol`, `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6.3-astra` | 400 | 400 | 400 | 400 | 400 |
| `chat-latest` | 400 | 400 | taken | 400 | 400 |

`gpt-5-search-api` refused bmlib's request too, naming `temperature`; it takes no
tools. The pro, codex, nano and cyber models were not probed.

- **The reasoning models are named, not "all but gpt-4"**: the o-series, `gpt-5`
  to `gpt-9` and `chat-latest`. Inverting the rule would cover `gpt-10` too, but
  callers point this provider at their own servers through `base_url`, and one
  that ignores `max_completion_tokens` would answer with no limit at all.
- **Only for the `openai` provider** (#730). Rust applied its rule to any
  OpenAI-style provider, so `deepseek:o3-mini` was sent different bodies.
- **`gpt-5.1` to `gpt-5.4` are sent no `temperature` though they take one.** One
  rule for all of them; nothing is lost, since every chat with them failed before.
- **Tools are sent effort `none`, also to the models that refuse it.** Those take
  no tools on this endpoint whatever is sent, and a list of them would be out of
  date with the next release. The cost is OpenAI's message, which names an
  effort the caller never asked for; the manual says what it means.
- **`think=False` is not sent as `none`**: the larger models refuse it, and
  nobody has asked. `think="none"` does it where the model allows.
- **The default is `gpt-6-luna` in both languages**, OpenAI's own replacement for
  both old defaults, at $0.10 / $0.50. At its default effort its replies fit the
  ceilings of the study classifier, the quality agent, the Cochrane assessor, PICO
  and RoB 2 domains 1 to 4: 192 calls over 24 ROBoto2 papers, none over its
  ceiling and none failed, the nearest PICO's longest at 3,031 of 4,096 tokens.
  The other agents were not run. **Measured against the larger models on
  2027-01-02** (`spikes/openai-models/FINDINGS.md`, 48 trials): it agreed with the
  experts on 71.4% of answers, `gpt-6.2-sol` on 69.9% and `gpt-6.1-terra` on
  67.0%, at a sixteenth and an eighth of their cost.

Pinned by `tests/fixtures/openai_request.json`, which both languages assert.

## context_processor

- **The batcher measures the string it will actually send; it never assumes
  a size.** Three tempting arithmetic shortcuts each re-break
  `max_context_chars` the way upstream did; the invariant is
  `Batch.total_chars == len(_format_batch_content(batch, config))`.
  `estimate_item_size()` was deliberately not ported — it let the oversized
  decision disagree with the packing measurement.
- **Six more load-bearing "simplifications" refused**, each with a named test
  in `test_context_processor.py` / `test_llm_chunk_processor.py`: `_render()`
  substitutes in one regex pass (two-pass `.replace()` splices the batch into
  a query containing `{content}`); the package `__init__` reaches
  `llm_processor` through PEP 562 `__getattr__` (a plain re-export drags
  jinja2 into the LLM-free harness); `process()` keeps statistics in a local,
  not on `self`; `success_rate` cannot return 1.0 for a batch-less run that
  dropped everything; the recursion wraps results in `ConsolidatedItem`, not
  a tuple (what made upstream's `format_consolidated_item()` dead code), and
  `min_items_for_recursion` stopping at one result is correct; and
  `LLMChunkProcessor` renders with `str.replace`, not `str.format` (templates
  legitimately hold literal braces).

## fulltext — retrieval and JATS

- **`_JATSHandler.endElement` tests `in_figure or in_table_wrap` before any
  prose branch, and routes the caption's own content by the open
  `<caption>`'s owner (`caption_stack`)** — asking about the section first
  blanks the caption and renames the section; the same branch deliberately
  drops non-caption `<p>` inside figures/tables. The owner replaced a stored
  `in_caption` boolean in issue #123, which both mis-routed a nested
  caption and truncated the enclosing one at its close. Pinned by
  `TestJATSParserCaptionScoping` and
  `TestJATSParserUnsectionedBodyFurniture`.
- **NCBI's ID Converter is consulted *after* the Europe PMC search** (the
  search also carries the free-PDF URL) **but *outside* the search's
  `except`, in its own statement** — a search that raised is exactly when a
  second resolver is worth its request, and one enclosing handler would
  swallow the error before the converter was reached. A converter-discovered
  PMC ID is tried at Europe PMC even when the search said `inEPMC="N"`, since
  a stale flag is one reason the converter exists. Two tests in
  `test_fulltext_service.py` pin it, starting at
  `test_the_converter_is_consulted_when_the_search_itself_failed`.
- **`_fetch_ncbi_pmc()` raises on a reply with neither body nor abstract** —
  efetch answers a publisher-withheld article with a stub that is HTTP 200
  and parses cleanly; returned instead of raised, it becomes near-empty HTML
  labelled `content_kind="abstract"`. Pinned by
  `test_a_stub_with_no_article_raises` and
  `test_a_body_less_article_with_an_abstract_is_returned`.

## fulltext — a JATS document is read in expat's own six encodings (#762)

- **Both languages read UTF-8, UTF-16, UTF-16LE, UTF-16BE, ISO-8859-1 and
  US-ASCII, as expat reads them, and refuse every other declared name.**
  Python's expat reads any other name through a Python codec (about fifty
  single-byte ones). Rust followed none of them: it read strict UTF-8. Of
  the issue's two answers, "decode by the declaration in Rust" and "refuse in
  both", the maintainer chose this middle one (2026-12-08). It admits the
  issue's Latin-1 case without porting fifty codec tables and Python's alias
  rules, for documents no corpus holds (0 of 97,909 PMC baseline articles
  and 1,661 Europe PMC ones declare anything but UTF-8 or nothing). **Do not
  "simplify" Rust's `decode` to strict UTF-8 or Python's pre-check away**:
  either reopens the split. Do not widen the list to `windows-1252` or
  `latin1` in one language alone.
- **Expat's quirks are kept, not tidied.** A declaration of `ISO-8859-1`
  after a UTF-8 byte-order mark is believed (the bytes are read as Latin-1).
  A document is UTF-16 by a UTF-16 mark, or else by a zero first byte
  (big-endian) or second byte (little-endian), as expat's `initScan` detects
  it, so BOM-less UTF-16 opening with whitespace is read too (PR #848's
  review). The declaration is read up to its `?>` however long it is (the
  first version read 512 bytes, and the two languages split past them). Each
  is a case in `tests/fixtures/jats_encodings.json`, measured against
  Python's expat before it was written down.
- **`utf8` (no hyphen) is refused by bmlib's rule, not by expat.** It is not
  one of expat's own names: Python's expat reads it through the `utf_8` codec
  one byte at a time, so a pure-ASCII document parses and only a non-ASCII
  one fails. bmlib refuses it outright, as any name outside the six.
- **A JATS in a refused encoding fails the library's #766 check closed**
  (#849; the maintainer's choice, 2026-12-08, of the issue's three options).
  Warned of and skipped, as any JATS that does not parse is, a foreign one
  would be filed beside, the folder #766 exists to refuse; Python used to
  read it and refuse the save. So `save` and `record_use` raise `Io` (no new
  error variant) when the JATS being saved, or one a record in the folder
  lists, declares a name outside the six: `papers/<folder>/<name>` for a
  folder's JATS, `papers` for the one being saved, which has no folder yet;
  nothing is written. Only the declared name decides
  (`_refused_encoding` / `jats_reader::refused_encoding`, held together by
  `refused_encoding` in `jats_encodings.json`): bytes that do not decode
  under one of the six did not parse before #762 either, and are still
  warned of. **Do not "simplify" it into the broad parse-failure warning**,
  and do not read such a document's identifiers through a Python codec
  (the issue's option 2): Rust cannot, and the languages would split again.
  The full-text service needs nothing of its own: its keep fails, which it
  records as `library_failure` and caches the JATS instead.
- **A processing instruction named `xml` in any case is refused in both
  languages** (#850), wherever it stands, as expat refuses it (XML 1.0,
  section 2.6); roxmltree read `<?XML …?>` as an ordinary one, so Rust read
  a document Python refused. `xml-stylesheet` and the like are not reserved.
  Rust checks the parsed tree, since `decode` looks for a lower-case
  `<?xml` only, as expat's own declaration does. roxmltree takes the
  declaration only from `<?xml ` with a space, so a tab, CR or LF there is
  made a space before the parse; otherwise the check would refuse a
  declaration expat reads.
- **Python refuses with `SAXParseException`**, the type expat raises for
  every other malformed document, so the full-text tiers record one fault
  name in both languages (Rust's tiers already named a parse failure so).
  Before, Python raised `LookupError` for an unknown name and `ValueError`
  for a multi-byte one. Pinned by `tests/test_jats_encoding_contract.py` and
  `rust/bmlib/tests/jats_encoding_contract.rs`.

## fulltext — a formula is not one more `_INLINE_ELEMENTS` member (#147)

**Do not "fix" a dropped formula by adding `<tex-math>` to
`_INLINE_ELEMENTS`,** and do not print an equation number on a formula that
was merged into a sentence. Both look like the one-line version of the fix and
both are refuted by the corpus.

*The merge prints the formula twice.* 1,087 formulas in the committed recent
corpus and 188,473 across PMC's `oa_comm_xml.PMC012xxxxxx` baseline package
carry a LaTeX **and** a MathML encoding of one expression. MathML accumulates
no buffer, so its leaf text is already in the formula's own; merging the LaTeX
back as well emits both. The encodings are therefore held and one is chosen at
the formula's end tag, which also makes the choice independent of the order
they were deposited in — and that order does vary, though **say which
population that is**: 4,377 of the package's 188,473 both-encoding formulas
are MathML-first, sitting in **37 of its 97,909 articles** at ~118 apiece. It
is a house style, not a rate; a 997-article draw expects none, a random
4,000-article one measured 2, and the rule stands on the content model
admitting either order rather than on the count.

*And it prints a LaTeX document, not an expression.* 99.9% of 4,422 sampled
deposits are `\documentclass[12pt]{minimal}`, a run of `\usepackage` lines,
then `\begin{document}` — some 300 characters of preamble per formula, which
is worse than the drop it replaces. Every one of the 7,769 sampled
*document-wrapped* deposits carries exactly one
`\begin{document}`/`\end{document}` pair, and so do 147
of 147 in two articles fetched live from Europe PMC, so the body is
extractable; 96.0% of those bodies already carry `$$…$$` and 3.7% `$…$`, so
the depositor's own delimiters are kept rather than a second pair added.

*MathML needs no membership either*, and deliberately has none: it is why the
change is small, and it is what makes a MathML deposit bound to a prefix other
than `mml` keep exactly its old behaviour instead of depending on a literal
prefix match the way #128 does.

**The equation number is printed only where the equation stands apart.** A
`<disp-formula>` inside a `<p>` is merged into that paragraph, and emitted
separately each would land *ahead* of the paragraph it interrupts, the
enclosing `<p>` not having closed. How large that population is **depends on
the rendition, and this entry cited the wrong one**: 116,623 of 150,598
(77.4%) is over the *archive* bytes of the whole `PMC012xxxxxx` package, where
the served rendition `FullTextService` actually hands the parser measures
714 of 1,915 (37.3%) in the committed recent corpus and 201 of 654 (30.7%) in
the 880-article served draw — the two served measurements agreeing, the
archive the outlier, and a `<p>` therefore the *minority* parent on the bytes
that reach this code. The rule turns on neither share: both parents are
routed, one by merging and one by emitting a paragraph.
Printing the `<label>` there produced, over 880 local articles,
`'as shown in eqn (2):2 τ = kn'`, where `2 τ` is a coefficient the deposit
does not contain, and — for consecutive equations —
`'NH3 + H2O → NH4+ + OH−2 Al3+ + 3OH− → Al(OH)33 Al(OH)3'`, where each number
welds onto the previous formula and changes the chemistry. A corruption is
worse than a blank (#116, #162), and the prose introducing a merged equation
names its number in nearly every case anyway.

**A merged display formula gets one space either side; an inline one gets
whatever the deposit gave it.** The asymmetry is the point: a block deposit
has no spacing of its own to keep (the renderer supplies the line break), so
merged verbatim it welds onto the prose; an inline formula's separation is
often written *inside* the element — `<inline-formula> k </inline-formula>mer`
— and normalising without re-emitting it welded `'EndMatrix represents'` and
`'−minus 0.505'` into single words. That second rule is the module's own,
already written down for `_text_with_formatting`.

**But a cell is a slot, not a sentence, and there the number stays.** The
paragraph above is about prose, and applying it to a `<td>` was a regression
found in review: `characters()` used to deliver the label to the cell, so
withholding the formula's text took the equation number with it. All 40
labelled display formulas measured in a cell — 8 of the package's 97,909
articles — sit in a cell whose entire content is the number and the equation.
PMC12164272's Table 2 is a reaction-number column whose rows the body prose
cross-references by number; PMC12120668's tables 4, 6, 7 and 8 carry 18
equation numbers the same way. There is no surrounding sentence for the number
to weld into, which is the whole of why the prose rule does not reach it.

**Do not "keep the depositor's delimiters" for an inline formula.** The first
cut did, on the argument that re-spelling would invent a claim about the
deposit. It does not: measured over one Europe PMC package, **98.6% of 20,251
inline `<tex-math>` bodies carry `$$…$$`** (86 carry `$…$`, 203 none), and an
inline formula cannot genuinely be 98.6% display math — the
`minimal`-documentclass converter emits that wrapper for both contexts, so the
pair carries no information about which one. Left verbatim it rendered `'×'`
as `'$$\times$$'` inside a figure caption. A display pair on an inline formula
is therefore re-spelled `$…$`. The rule is **one-directional** — an inline pair
on a display formula is left alone, because a display delimiter inside a
sentence breaks the line while an inline one on a formula standing alone merely
under-styles it — and a body carrying several delimited runs (`$a$ + $b$`) is
left alone too, its outer characters not being one pair around one expression.

**Read the two document markers independently.** Requiring both let a deposit
carrying only `\begin{document}` fall through to the bare-expression path,
which then delimited the preamble and merged it into the prose:
`'$$\documentclass…\begin{document}$$E=mc^2$$'` — the outcome this whole entry
exists to prevent, *plus* the doubled pair the delimiter rule prevents, in one
string. 0 unpaired deposits measured in both corpora, so this is severity and
not frequency.

**Among several `<tex-math>`, the first that renders wins.** `<alternatives>`
holds alternative encodings of one expression, so joining them printed it
twice — the outcome this entry's opening argument says the design exists to
prevent. And the list is tested for a *rendition*, not for presence: an empty
or preamble-only deposit used to short-circuit the buffer that held the MathML
flattening, so `'Before Vmax after.'` became `'Before after.'`. Both
populations measure **0** across both corpora and 0 of 501,132 formulas in the
package, so both rules are stated rather than confirmed.

**A rendition that reaches nowhere is counted, not dropped.** `_append_prose`
has five branches and no fallthrough, so a standalone `<disp-formula>` reaching
none of them is built and lost. Not a regression — `main` discarded the whole
element — which is exactly why it is counted: `formulas_dropped` reports once
per article at WARNING, the granularity and level `rejected_spans` settled for
#129.

**#224 took the larger half of #177, and this paragraph used to say the
opposite.** It named the unsectioned-`<back>` shape (192 formulas in 23 of
97,909 articles) as the live population and gave the reason for leaving it
open: *"giving `<back>` an implicit section would move every unsectioned
`<back>` `<p>` as well, which reaches `has_body`."* Both halves were overturned
by the branch for #224 — `<back>` now has an implicit section, and it
deliberately does **not** reach `has_body`, `body_paragraph_count` still
counting `<body>` alone. See that issue's own entry below before concluding
anything from this one. What is left of #177 is two latent shapes: a formula
inside a float with no `<caption>` open (0 measured in both committed corpora),
and one standing outside `<front>`, `<body>` and `<back>` altogether — a
`<floats-group>`'s `<boxed-text>` (#253) — which is unmeasured. Front matter
was on that list until #230 routed it.
A formula refused as bibliography apparatus goes to `refused_apparatus_prose`
instead, or a chosen policy prints as a gap in itself. And the counter does not
see a formula merged into a `<p>` that is itself dropped, which is **#233**.

**Still open: whether LaTeX should win for a both-encoding *inline* formula
at all** (#178). For a display formula the preference is unambiguous — `main`
dropped the element whole — but inline it *replaces* text that already reached
the prose correctly, in **20,046 formulas against the 205 it recovers**
(8,000-article package draw). #174 is the case for it (flattened MathML loses
spacing and brackets); the case against is that `body_sections` is read as
prose by consumers that do not render LaTeX.

Pinned by `test_jats_parser.py::TestAFormulaReachesTheProseThatContainsIt`
(30 tests) and `::TestTheFormulaRulesTheReviewCorrected` (15 more, every one
mutation-verified), and by the `formula routing (#147)` counter generation in
`scripts/sample_jats_exhibits.py`, which is what makes the three package
populations above re-derivable at the next redraw — they are **not**
re-derivable from the committed corpora today, which carry no row for those
five counters.

## fulltext — back-matter prose routes, and `<ref-list>` is the one refusal (#224)

**Do not "reconcile" this with the Swift port, and do not widen it to
`<ref-list>`.** `_append_prose`'s unsectioned branch reads
`self._unsectioned_prose_is_the_articles()`, which is `in_body or (in_back and
no <ref-list> ancestor)`. The Swift port in BioMedLit widens the same branch to
a bare `inBody || inBack`, so a parity check finds a real difference here and
it is deliberate on this side.

**Why the refusal.** A `<ref>`'s `<note>` and a `<ref-list>`'s own `<p>` are
bibliography apparatus, not article prose. Sampled from Europe PMC's OA
package `PMC10030002_PMC10040000.xml.gz` they read *"Faculty Opinions
Recommendation"* ten times over in one article, *"Papers of special note have
been highlighted as: • of interest"*, bare DOI fragments, and a chemistry
paper's supporting-information note attached to the reference it belongs to.
Appended to `body_sections` each becomes a paragraph of an article that never
carried one — a corruption where the alternative is a blank, which is the
preference #116 and #162 already settled here. And #150 is the issue that puts
a note-only `<ref>` where it belongs: routing it into the prose now would leave
its content misfiled rather than missing, and its symptom invisible.

**What it costs**: 163 paragraphs in 39 of 8,118 served articles, 0.40% of the
40,505 the unsectioned branch is offered; 1,311 in 293 of 97,909 archive ones,
0.24% of 542,792. The first statement of this said 191 / 0.47% and 1,354 /
0.25%; those came from a raw-XML walk, which counts paragraphs the branch never
reaches — whitespace-only ones and `<p>` inside a back-matter float — so the
figures above are instrumented at `_append_prose` instead, and the per-container
rows now sum to their own totals, which the archive column did not. Ask what the
code routes, not what the markup holds.

**And it is reported.** `refused_apparatus_prose` counts it and `_audit_parse`
emits one WARNING per article, the granularity `rejected_spans` (#129) and
`formulas_dropped` (#177) both settled. Silence was the wrong answer twice
over: on `main` this prose was incidental collateral of a branch gated on
`in_body`, while here the refusal is named and argued, which earns a line
rather than excusing one — and #150 is a downstream that cannot learn the
content existed without it. WARNING, not ERROR, because a publisher's deposit
reaches it. A `<disp-formula>` refused by the same rule goes to the same
counter and **not** to `formulas_dropped`, or a policy this module chose would
print as a gap in it.

**The rule is scoped to the unsectioned branch, and "the one refusal" reads
wider than that.** Prose under an open `<sec>` never reaches the predicate, so
a `<ref-list>` inside a `<back>` `<sec>` keeps its apparatus, and so does one
in `<body>`, where `in_body` answers first. Both are pre-existing and both
measure near-empty — 0 apparatus paragraphs in 0 of 8,118 served articles, 1
in 1 of 97,909 archive ones — so this is a scope to state, not a hole to
close. Widening the refusal to the sectioned branch would need a population
first.

**Nothing else is refused, and that is not an oversight.** Every other
container here already routes this way *inside* `<body>` — a `<def-list>`'s
`<def><p>` in a body `<sec>` reaches that section today — so refusing one in
`<back>` would make identical markup mean two different things depending on
where the publisher put it. `<glossary>` is a large such population (10,693
served, second of six on that rendition and third on the archive one) and is
routed for exactly that reason, even though it arrived without its `<term>`
(#228, since answered) and #231 is what the resulting untitled section cost a
reader (also since answered: the `<glossary>`'s own `<title>` now heads it).
Those were defects of their own, not an argument for dropping the definition
too.

**It is an ancestor test on `element_stack`, not `in_ref_list`.** JATS permits
a `<ref-list>` inside a `<ref-list>`; the flag is a bare boolean the inner
close clears, and it would then re-admit the outer list's remaining apparatus
— #115 one element family over. Pinned by
`test_a_nested_reference_list_is_refused_to_its_end`.

**The strict-ancestor slice is prospective**, like `_inside_mixed_citation`'s.
`_append_prose` is reached from the `<p>` and `<disp-formula>` arms only, so
the excluded element is never the `<ref-list>` being tested for: dropping the
slice survives the whole suite, and it was the one survivor of this change's
eight-mutant sweep. Kept so a third caller does not inherit a rule nobody
restated.

**A slot per container, and one slot would have hidden a defect in the
other.** `</body>` and `</back>` each flush unsectioned prose. Held in one
slot, a `</body>` flush that failed would leave its prose pending, `<back>`
would append to the same builder, and `</back>` would emit the pair as one
section — the article silently losing the boundary between its body and its
acknowledgements, with nothing stranded for `_audit_parse` to report. 73.8% of
the served corpus carries a `<back>` — that is the share gaining prose, so a
`<back>` holding only a `<ref-list>` is not counted and the true share is
higher — so almost every document would mask it.
`_flush_implicit_section` therefore picks its slot from `in_body` / `in_back`,
which is what makes each arm's flush-before-clear ordering load-bearing rather
than decorative — it was neither when the helper emptied whatever was pending,
and a comment claimed otherwise for two revisions. Pinned by
`TestTheBodySlotCannotBeEmptiedByTheBackFlush`.

**`has_body` is untouched and must stay untouched.** `body_paragraph_count`
counts `<body>` prose alone, so a front-matter-plus-back-matter document is
still body-less and `FullTextService` still holds it back rather than caching
it. `test_back_matter_alone_is_still_not_a_body` is the guard; the mutant that
counts back paragraphs dies there.

## fulltext — the article's own metadata is read at its owner path (#254, #259, #152)

The metadata arms (`<article-title>`, `<year>`, `<volume>`, `<issue>`,
`<fpage>`, `<lpage>`, `<article-id>`, `<journal-title>`) test an exact path on
`element_stack` through `_owned_by` / `_in_own_metadata`, not
`in_front and in_article_meta`. Eight choices in that change look like things
to tidy, and are not.

**The wrapper lists come from the Tag Library, and two of them are not
obvious.** `_YEAR_WRAPPERS` holds `pub-date > string-date` beside `pub-date`,
because JATS 1.3's `<pub-date>` admits `<string-date>` and that admits
`<year>`; `_VOLUME_ISSUE_WRAPPERS` holds `<volume-issue-group>`, which JATS
1.1+ admits in `<article-meta>` for an article published across several
issues. The first cut read neither and passed every test: both are the
article's own values, the ambient gate had read them, and no artifact
measured deposits either. Dropping one looks like removing dead weight; it is
refusing a legal shape. Pinned by
`test_a_year_in_a_publication_dates_string_date_is_read` and
`test_a_volume_and_issue_in_a_volume_issue_group_are_read`. What is *not* a
wrapper is as deliberate: `<related-article>`, `<related-object>` and
`<product>` hold `<article-title>`, `<year>`, `<volume>`, `<issue>`, `<fpage>`
and `<lpage>` too (not `<article-id>` or `<journal-title>`), and they are the
other works — as is a citation in abstract or author-note prose, mixed or
element. `test_another_works_fields_do_not_overwrite_the_articles` and
`test_another_works_fields_do_not_fill_what_the_article_left_blank` deposit
all five containers; with only the three the issues reproduce, an exclusion list naming
them in place of the title's owner test passed the whole suite.

**A bare `<article-title>` or `<year>` directly in `<article-meta>` is read.**
Tightening to wrapper-only (`title-group`, `pub-date`) looks stricter and costs
nothing measurable — no artifact holds the bare shape — but the rule the fix
exists to enforce is *"not another work's value"*, and a bare child of the
article's own `<article-meta>` has no other owner; every element that belongs
to another work sits one level deeper, inside it. The shared
`tests/fixtures/sample_article.xml` deposits its title bare, so the whole
retrieval chain's tests lean on it (8 tests across the parser and service
files failed under a wrapper-only rule, before the explicit test existed). The
same helper is what `<journal-title>` needs for a real spelling: NLM 2.x
deposits it bare in `<journal-meta>` — 2,309 of 3,028 articles in
`oa_comm_xml.PMC000xxxxxx`, 16,771 of 27,515 in `PMC001xxxxxx`, and 107 of 112
in the early served bundle `PMC100320_PMC107849`. Pinned by
`test_a_title_and_year_deposited_without_their_wrapper_are_still_read` and
`test_the_journal_title_is_read_in_either_spelling`.

**No other dated element stands in for a missing `<pub-date>` year.** First
writer under the ambient gate let the first dated element anywhere in
`<article-meta>` become the year where no `<pub-date>` preceded it: a received
or accepted `<history>` date, a `<pub-history>` event's, or another work's. None
is the publication year, and a blank is this module's preference over a wrong
value. No value moves: every article in the four artifacts measured carries a
`<pub-date>` year. Pinned by
`test_no_other_date_stands_in_for_a_missing_publication_date`, one case per
shape.

**Which `<pub-date>` decides is document order among the dates that name a
publication** (#261, decided by the maintainer on 2026-09-15 — option 3). A
date whose declared type ends `-submitted` or `-release` is passed over, which
refuses PMC's `nihms-submitted` (an author manuscript reaching NIH) and
`pmc-release` (the embargo lifting) and nothing else in the measured
vocabulary. A **suffix** and not those two names because `@pub-type` is CDATA:
the whole vocabulary across four artifacts is `epub`, `collection`,
`pmc-release`, `ppub`, `pub`, `nihms-submitted`, `epreprint`, `ecorrected`,
`epub-ppub`, `preprint` and `update`, so the rule is narrow by measurement as
well as by intent, and a value arriving in the JATS 1.1+ `@date-type` spelling
is judged the same way (0 refused values in that spelling, so a direction).
The year moves in 183 of 8,118 served and 456 of 97,909 archive articles, in 0
of the two back-filled packages, and to blank in none.

**That back-file zero is not because a refused date is never first there.** It
is first in 16 of 3,028 (`PMC000xxxxxx`) and 95 of 27,515 (`PMC001xxxxxx`).
Nothing moves because the *next* dated `<pub-date>` states the same year — the
16 reappear under `collection`, the 95 under `ppub` (93) and `epub` (2). The
"never first there" reading was the first draft's, refuted by this PR's own
claims review and corrected in `CHANGELOG.md` while it survived here and in
`CLAUDE.md` until PR #274's review; a zero whose reason is wrong is the shape
this register exists to stop being re-litigated.

**Which of the remaining *publication* dates decides is still open, as #273.**
Option 3 fixed the wrong value and left that question deliberately unanswered;
`test_the_first_publication_date_deposited_decides_the_year` still pins
document order, now with two accepted types, and is to be **reversed**, not
deleted, if #273 decides against it. Deleting `and not self.year` passed the
whole suite until that test existed.

**The refusal is counted only where it costs the article its year**
(`non_publication_years_refused`, one WARNING per article). Counting every
refusal would fire on one served article in seven — a refused date is the
first one deposited in 1,105 of 8,118 (13.6%), of which a `pmc-release` date
supplies the stored year in 1,047 and a `nihms-submitted` one in 58 — which is
#235's argument against a diagnostic that reports no loss. Note the share is
of the population *this counter counts*: 1,105, not the 1,047 row, which four
documents quoted as the whole until PR #274's review, and not the 3,739
(46.1%) that merely *carry* a refused dated `<pub-date>` somewhere. #235's own
population was 76.7%, so what transfers is "a line about no loss" and not the
majority. The loss itself is 0 articles on all four
artifacts, every one of them depositing another dated `<pub-date>`, so the
line is wholly prospective. Pinned by
`test_an_article_dated_only_by_a_refused_date_keeps_no_year` and
`test_a_refusal_that_costs_the_article_nothing_is_not_reported`.

**The `<fpage>` arm is last writer, and the year arm's first-writer guard is
not its model.** `pages` carried `and not self.pages` from the ambient gate,
where it kept a later citation's or related article's page off the article's.
The owner path does that job now, which left the guard firing only on a second
`<fpage>` of the article's own — which the `<article-meta>` model does not
admit (`(((fpage, lpage?)?, page-range?) | elocation-id)?`); no article in the
four artifacts deposits two `<fpage>`s, or two `<lpage>`s. On that invalid
shape the guard was worse than nothing: `100-101` then `200-201` stored
`100-101-201`, and two `<fpage>`s then one `<lpage>` stored `100-201`, ranges
neither document states, where last writer stores `200-201` for both. Restoring it
looks like consistency with the year; it is a guard kept past its reason, and
the year's first writer is a rule about *which date* is the article's (#261,
#273) rather than a precedent for repeated values.
Pinned by `test_a_doubled_page_range_stores_a_range_the_document_states`.

**But an *empty* repeat does not blank the value** (#272). Last writer is
about a second value the document states; an empty element states none, and
writing it cost the article its volume, issue or whole page range. `<lpage>`
has always refused an empty value and `<elocation-id>` was given the same
guard with #265, so this is that guard in the three arms of the *page and
number* group that lacked it — 0 articles on the served and archive artifacts,
and 0 field moves in the diff over all four, so a direction and not a
population. **"The three arms that lacked it" is a scope and not an
inventory**: `title` and `journal` are last-writer arms with no empty guard
either, so an empty repeated `<article-title>` or `<journal-title>` still
blanks the stored value. Neither repeats at the owner path in any artifact,
and `title` is written from `normalized_text` rather than `text`, so extending
the guard there is a separate question nobody has needed to answer
(PR #274's review). Pinned by
`TestAnEmptyRepeatedValueKeepsTheOneBeforeIt`, whose second half keeps the
last-writer rule above pinned in the same place.

**And an `<lpage>` completes the range its own `<fpage>` opened, never a
closed one.** That arm tested `self.pages`, which says only that *some* page
value is stored — so a second `<lpage>` appended to a range the first had
already closed, giving `100-101-201`, the value this file two paragraphs up
calls a range no document states. Pre-existing, and #272's empty-`<fpage>`
guard *widened* it: blanking `pages` used to hide the defect, so
`<fpage>100</fpage><lpage>101</lpage><fpage/><lpage>201</lpage>` went from a
blank on `main` to that corruption — trading a blank for a corruption, which
is the direction this module refuses (#116, #162). `page_range_awaits_last_page`
is set by an `<fpage>` that writes and cleared by the `<lpage>` that closes
its range; a second `<fpage>` opens a new one, so `100-101` then `200-201`
still stores `200-201`. Both shapes are invalid markup measuring 0 on all four
artifacts, so this pins a direction. An **empty** `<fpage/>` neither opens a
range nor closes one, so `<fpage>100</fpage><fpage/><lpage>201</lpage>` stores
`100-201` — the only range that document states, the empty element having
stated no first page — which is the empty rule applied to the flag as well as
to the value, and is not the `100-201` two paragraphs up: there two *non-empty*
`<fpage>`s were deposited and the stored range mixed the first with the second's
last page. The flag is **bookkeeping, not routing state**, and legitimately
True at the end of an article paginated by an `<fpage>` with no `<lpage>` — so
it is named in `TestTheAuditNetIsComplete`'s `_NOT_ROUTING`, beside
`doi_is_typed`, rather than audited; that shape is legal JATS and measures 0
articles on all four artifacts (served 3,235 of 3,235 `<fpage>`-bearing
articles also deposit an `<lpage>`), so the exclusion rests on the structural
argument and not on sparing a population. Found by PR #274's correctness
review; pinned by `test_a_second_last_page_does_not_extend_a_closed_range`,
`test_a_first_page_carrying_a_hyphen_still_opens_one_range` — without which
nothing separated the flag from any predicate over `self.pages` — and
`test_a_foreign_first_page_does_not_open_the_articles_range`, since `main`'s
`self.pages` guard gave the ownership protection incidentally and the flag had
to inherit it explicitly.

**A refused `<lpage>` is counted** (`last_pages_dropped`, one WARNING per
article). The arm discards a page number the document deposited, `<lpage>` is
not inline so nothing else carries the text, and the refusal is one this
module argued for — which is the rule `refused_apparatus_prose` states and
`elocation_parts_dropped` applied one arm over at the same measured population
of zero. Leaving it silent traded a *visible* corruption on `main`
(`100-101-201`) for an invisible drop, which is what "a chosen policy must not
print as a gap in itself" forbids; the manual's "every drop is counted" was
already asserting the line before it existed. Both refused shapes reach it,
including an `<lpage>` with no `<fpage>` at all, which `main` refused just as
silently. An empty `<lpage/>` deposits no page number and so counts nothing.
Measured 0 articles on the served and archive artifacts, so it is wholly
prospective. Raised by PR #274's silent-failure review; pinned by
`test_a_last_page_that_completes_no_range_is_counted_and_reported`.

**A document holding several `<article>` elements is still one article.** The
year arm's `not self.year` used to contain the year inside the first
`<article>`; the refusal lets a refused first article fall through to the
second's date. That is a property the parser already has for `title`,
`volume` and `pages`, which are last writer across the whole document — an
NCBI `<pmc-articleset>` wrapper is handled (the owner path is a suffix), but
one holding *two* articles has no defined answer, and `FullTextService` feeds
it one. Noted rather than fixed, and measured nowhere: no artifact deposits
two.

**The path is a suffix, not anchored at the root.** A wrapper around `<article>`
changes nothing — NCBI's efetch, `FullTextService`'s tier 1c, serves
`<pmc-articleset><article>`, and a root-anchored rewrite blanked every metadata
field of such a document while passing every test that existed at the time
(`test_a_wrapper_around_the_article_changes_nothing` pins it now). The price is
that a nested `<sub-article>`'s `<front>` matches `front > article-meta` exactly
as the article does. The round's own text never reaches a buffer —
`characters()` is suppressed there — so what the nested-article suppression in
`endElement`, tested before any arm, alone now stops is the round's closes
**blanking** the article's last-writer fields (title, volume, issue, pages,
journal) with empty strings; under the ambient gate the unset flags were a
second, independent protection.
Accepted because that guard is tested before every arm and pinned (four tests
redden without it, `test_a_review_rounds_front_matter_leaves_the_articles_alone`
among them), and a root anchor would refuse a wrapped document to buy back a
protection the guard already gives.

**`<article-id>` has no disjunction left, chosen without a population.** Issue
#152 asked which half of `parent == "article-meta" or self.in_front` the module
meant and wanted a draw first. The draw is empty both ways — every
`<article-id>` outside a nested article, on every artifact, sits directly in
`<front><article-meta>` — so the rule is chosen for agreeing with its
neighbours: one owner path for the whole family. The `in_front` half was not
only reachable by invalid markup, as #152 supposed: JATS 1.3 admits
`<article-id>` in a `<pub-history><event>`, where it identifies another
version (a preprint's DOI), and a typed DOI there would have replaced the
article's — as would a PMID, while a PMC ID there would have filled one the
article left blank. Pinned by
`test_a_publication_history_events_identifier_is_not_this_articles` (valid,
one case per identifier type),
`test_an_identifier_elsewhere_in_front_is_not_this_articles` and
`test_metadata_outside_front_supplies_nothing` (both DTD-invalid).

**A related article's title is refused, not modelled.** A `<related-article>`
names the work an editorial, correction, retraction or commentary is about —
and, in the back-files, a research article's companion — and a
`related_articles` field would carry real information. Nothing asks for it,
and the defect was a wrong value in `title`, which refusal fixes completely.
Add the field when a consumer needs it; do not read the refusal as a loss
nobody noticed.

## fulltext — an `<elocation-id>` is a locator of its own, printed only where there is no page range (#265)

`JATSArticle.elocation_id` and `JATSReferenceInfo.elocation_id` hold the
electronic locator JATS deposits in place of a page range. Eight choices look
like things to tidy, and are not. The first cut carried three defects that
review found (the lone-locator fallback, the nested related work, the
non-adjacent join), which is why several of these are about what *not* to
store — and PR #269's review found two of those fixes still wrong in part (the
lone-locator rule's field list, the join's whitespace), so read those two
paragraphs before simplifying either.

**It is not folded into `pages` or `first_page`.** Folding looks simpler, and
it would make every consumer's locator non-empty at once. But `pages` is what a
downstream reads and formats *as a page range* — splits on the hyphen, prints
`pp.` in front of — and `e0123456` is not one, so folding trades a blank for a
wrong value in the field a citation formatter keys on. A caller wanting one
locator reads `pages or elocation_id`, which is what the renderers do.

**A page range wins wherever both are present, and the `<elocation-id>` is
kept rather than dropped.** `<article-meta>` admits one or the other
(`(((fpage, lpage?)?, page-range?) | elocation-id)?`) and no article in the
four artifacts #265 measured deposits both, so for the article this is a
direction. A citation may deposit both — 92 references in the served artifact,
340 in the archive — and there **neither element is reliably the locator**. By a
shape test the `<elocation-id>` is the `<fpage>`'s own value (33 / 41) or a DOI
or PII (43 / 112, a floor: the regex misses `0.1016/…` and `https://doi.org/…`
spellings). The other 16 / 187 are a mix, read by hand, that includes OUP and
SAGE item ids, the issue number beside a range (`24` beside `1883-90`), a
supplement suffix (`e8` after `2188-2201`), a PLOS id beside a PDF page count
(`e0114219` beside `1-19`), a locator split between the two elements (`e00162` +
`20`), junk in either element (`In press`, `et al`), and the true article number
beside an issue deposited as `<fpage>` (`1109` beside an `<fpage>` of `10`). Preferring the
`<elocation-id>` repairs that last shape and breaks the DOI and PII rows.
Printing the range is also what was printed before the field existed, so **no
reference depositing both changes its rendering** — in #265's own diff, the
references moving are exactly those carrying an `<elocation-id>` and no
`<fpage>`, less the 2 archive references whose locator is all that was tagged
(below). That describes #265's diff and not current behaviour: #268 widened
the fallback to any one printed component, so a `<volume>` or `<issue>`
beside the locator now keeps its deposit too (the 9 / 55 locator row there). Pinned
by `test_a_page_range_is_printed_ahead_of_an_elocation_id` (the model),
`test_a_references_page_range_is_rendered_ahead_of_its_elocation_id` (the
reference list) and `test_a_page_range_is_rendered_ahead_of_an_elocation_id`
(the journal line).

**A locator alone does not displace the deposited citation.** Both renderers
printed `citation` only when no structured component would print (the rule at
the time; #268 widened it to fewer than two), and the first cut
counted the new locator as one — so a `<mixed-citation>` whose one tagged child
is an `<elocation-id>` rendered that child alone. In `PMC12019704` (2 archive
references, 0 served) the depositor put a *title* there, and the access date
and URL left the cached HTML. Where the locator is the only component a
renderer would print and `citation` is not empty, both renderers print
`citation`; an `<element-citation>` leaves `citation` empty, and there the
locator is all there is. **The rule's field list was what a renderer prints on
its own, not every field a reference populates.** `issue` prints only after a
`volume`, `last_page` only after a `first_page`, and `pmid` never. The list
first carried `issue`, so a reference tagging an issue and a locator printed
the bare locator where `main` printed the whole string — a regression PR
#269's review found (0 references in the four artifacts, so a direction),
which the per-field test had pinned in the wrong direction by asserting only
"not the deposited string".

**There is no list any more: #268 generalised this rule to every lone
component and replaced `_carries_only_an_elocation_id` with a count of the
parts each renderer built** (`_defers_to_the_deposit`), which is the entry
below — read it before touching either renderer, and do not reintroduce a
field list to "restore" this paragraph. What survives here is the locator's
own half: `volume` and `first_page` are inside the `_volume_info` run rather
than beside it — the volume *prefixing* the locator and a page range
*replacing* it, which is this module's own "a page range wins where both are
present" rule twenty lines up, so "joining" it would be wrong for `first_page`
either way — and a reference tagging either of them and an `<elocation-id>` is
therefore *one* component, which **now** prints its deposit where it printed
`15:e7` or `5` before. That is what two rows of
`test_a_lone_locator_is_judged_by_what_the_renderers_print` were reversed to
say; they are the two shapes this change flipped, not two it left alone. The same displacement was **pre-existing** for every
other lone component — an author list or a bare `(2019)` printed instead of
the whole deposited string — and was filed as #268 rather than widened here,
since widening it moved stored HTML for a population #265 did not otherwise
touch. Pinned by
`test_a_lone_elocation_id_does_not_displace_the_deposited_citation`,
`test_an_issue_beside_a_lone_elocation_id_does_not_displace_the_citation`,
`test_a_lone_elocation_id_defers_to_the_deposited_citation` and
`test_a_lone_locator_is_judged_by_what_the_renderers_print` (exact output from
both renderers, one case per field).

**A reference's own `<elocation-id>` is a direct child of its citation
element.** The reference arm was first gated on `in_ref_citation` alone, which
is ambient: JATS 1.3 admits `<related-object>` and `<related-article>` inside
both citation elements, and their locator became the reference's. Every
reference's own `<elocation-id>` in both artifacts (8,549 served, 406,553
archive) is a direct child, so the parent test is exact on the data; nested ones
measure 0, so it pins a direction. The `<fpage>` and `<volume>` arms, and every
other structured-field arm of a reference, shared the ambient gate and were not
changed here (#270, 0 on both artifacts) — since fixed by an *ancestor* test,
`_cited_reference()`, because a parent test is exact for this element alone (a
`<year>` may sit in a `<date>`). This arm keeps its parent test. Pinned by
`test_a_related_works_locator_inside_a_citation_is_not_the_references`.

**Several `<elocation-id>`s in one citation are joined only when each continues
the last; a repeat of the whole is skipped; a part that does not continue is
counted; the article's own is last writer.**
6 of the 406,553 archive references carrying one in their first citation
element deposit more than one: five
split one locator across adjacent elements with nothing between them (`e8` `1`
`72` `1` for `e81721`, `e2016276` `118` for `e2016276118`, in two articles),
which `citation` prints as one word, and one repeats it (`i5239` twice). Last
writer stored `1` and first writer `e8`. So a part is appended only where
**two** tests hold: no other element has closed since the last part
(`_ReferenceBuilder.elocation_may_continue`), and the citation prints the two
as one run (`_elocation_part_continues`). Each catches what the other cannot.
The run test catches text printed between parts in a `<mixed-citation>`; the
close catches a child that keeps its text in a buffer of its own, such as a
`<source>`, which leaves no trace in the citation's buffer. (That buffer is not
merged text alone: a child this module does not accumulate, such as
`<publisher-name>`, writes straight into it — #146's leak — but its close parts
the locators either way, which is why the close is the test that holds in both
spellings.) A second claims review found the run test alone blind: an
`<element-citation>` depositing
`<elocation-id>e1</elocation-id><source>J</source><elocation-id>e2</elocation-id>`
stored `e1e2`.

**Whitespace is judged by the spelling, not ignored.** The first rule compared
the buffer whitespace aside, so a `<mixed-citation>` printing `e1 e2` stored
`e1e2`, the locator no document states that the rule exists to refuse (PR #269's
review). In a `<mixed-citation>` whitespace is typeset text, so the buffer, less
the closing part's own trailing whitespace, must end with the joined locator
exactly — whitespace between the parts, or at a part's inner edge, parts them,
while a part's own inner whitespace (`quiz 380`) is in both sides. In an
`<element-citation>` the whitespace between children is insignificant
indentation and cannot say two parts were printed apart, so it is still ignored
there; only a close parts them. All five split references are
`<mixed-citation>` deposits with nothing at all between the parts, so both
readings join them, and the fixes move nothing on any of the four artifacts.
Two smaller shapes follow from the same argument: a child closing *inside* a
part (a `<sup>` in an `<elocation-id>`, which the Tag Library models as text
only, 0 measured) does not part it, and an empty part reads nothing, so it
neither stores, re-arms the continuation, nor counts.

Otherwise the first part is kept, as a `<ref>`'s first citation part is (#149):
a second locator set apart, an erratum's, is 0 in the archive, and only 1
multi-locator `<element-citation>` was measured (the repeat). **Keeping it is
counted** (`elocation_parts_dropped`, one WARNING per article, 0 on all four
artifacts): the part is still in `citation` for a `<mixed-citation>`, but an
`<element-citation>` writes no `citation`, so there it is in no field, and a
drop the module chose earns a line (`refused_apparatus_prose`'s rule). The
repeat skip cannot tell a duplicate from a locator split into equal halves
(`1` `1` for `11` stores `1`); none of the six is that shape, and a repeat is
not counted, losing nothing. The rule is about *citations* because that is
where the shape is: the article's arm keeps the `<fpage>` arm's last writer
rather than concatenating two values no measured article shows adjacent —
except that an empty `<elocation-id/>` does not blank the value before it, the
`<lpage>` arm's guard — which the `<fpage>`, `<volume>` and `<issue>` arms
lacked until #272 gave it to them too (0 on both artifacts either way). Pinned by
`test_several_elocation_ids_in_one_citation_are_one_locator` (four shapes, both
spellings), `test_a_second_locator_the_citation_prints_apart_is_not_joined`
(four shapes, with the counter and its WARNING),
`test_whitespace_after_the_last_part_does_not_part_it_from_the_one_before`,
`test_an_element_citations_indentation_does_not_part_its_locators`,
`test_a_child_inside_a_part_does_not_part_it_from_the_one_before`,
`test_an_empty_part_does_not_rejoin_two_locators_an_element_parted`,
`test_an_element_between_two_locators_in_an_element_citation_parts_them` and
`test_the_articles_last_elocation_id_is_kept`.

**`<elocation-id>` is inline, not merely accumulating.** Its arm must read its
own text (`TestOnlyAnAccumulatingElementReadsTheBuffer`), so it joins
`_TEXT_ACCUMULATING`; a member that is not inline takes its text *out* of the
buffer it used to land in. The first cut argued that away by measurement — on
`main`, over both named artifacts and `PMC000xxxxxx`, every `<elocation-id>` sat
in `<article-meta>`, a citation, or a nested article, none in bare prose or in a
`<related-article>`, `<product>` or `<related-object>` — but the loss was real
for valid markup the draw did not contain: a `<related-article>` in a `<p>` or
in an `<article-title>` dropped its locator from the sentence. Inline makes it
structural: the text lands exactly where it did before the arm existed, and the
arm only reads it. Its `<article-title>`, `<fpage>` and `<volume>` siblings
dropped in that shape, pre-existing (#271: 0 served, 2 archive retraction
and correction notices losing the related paper's title), until #271 merged
every descendant of a related work back (`_inside_related_work()`) rather than
making each inline — inline would have merged them in `<article-meta>` and in
a citation too, where their arms read them. Pinned by
`test_an_elocation_id_in_another_work_in_prose_stays_in_the_prose`.

**A locator with no volume or issue is printed bare.** The journal line
prefixed its locator with `: ` whatever preceded it, so a page-range article
with no `<volume>` or `<issue>` read `<em>J</em> : 100-101 (2024)` — 158 of the
8,118 served articles on `main`. Fixed with this change rather than filed, since
storing the `<elocation-id>` would have spread the shape to 10 served and 1,005
archive articles; bare is what `formatted_citation` already gives a reference.
It moves those 158 journal lines, which is the whole of this change's movement
outside the locator itself. Pinned by
`test_a_locator_with_no_volume_or_issue_is_printed_bare`, whose issue-only case
keeps the separator.

## fulltext — one structured component is never a citation (#268)

`JATSReferenceInfo.formatted_citation` and `jats_parser._format_ref_html`
assemble a reference from its structured fields and print the deposited
`citation` instead where **fewer than two** of those fields would print at all
— and, where there is no deposit, print the lone component, which is the
`<element-citation>` case the last paragraph here is about.
Issue #265 made that rule for a lone `<elocation-id>`; this is the same rule
for every component, and it was **pre-existing on `main`** — a `<mixed-citation>`
tagging one child rendered that child *in place of* the whole deposited string.
`PMC12000051` printed `(2023)` for an IRENA report, `PMC12000049`
`C Müller, N Kutzbach` for a work it then never named, and `PMC12000005`
`Asian Pacific Journal of Cancer Prevention` for a citation carrying a URL.

**The threshold is one, and the alternatives were measured rather than
argued.** Over references carrying a deposited string that render structured —
174,458 in the served artifact and 2,975,128 in the archive one — the rule
shipped here moves 828 (346 of 8,118 articles) and 15,748 (5,573 of 97,909).
The issue's own second candidate, *"the structured rendering drops text the
deposit has"*, is **refuted by measurement**: taken as "a deposit word no
component holds" it moves 168,054 of the served references (96.3%) and
2,794,571 of the archive ones (93.9%), and there is no threshold to retreat to
— coverage, as a share of the deposit's words, is smooth *on both artifacts*,
with one-component references spread across every decile (served 279 down to
22, archive 5,990 down to 222) and six-component ones clustered at 0.7-1.0
(98.8% and 99.2%). Nearly every deposit carries a word no field holds, because
`<comment>`, `<edition>`, `<publisher-name>`, an access date and a URL are all
text this module does not model, and a rule firing on them would make
`formatted_citation` the deposit for almost every `<mixed-citation>` — which
is the field's *other* half, the one `citation` already answers. A flat
threshold at three was refused for a different reason: it moves 3,119 served and
52,253 archive references, but only by also flipping pairs that read as
citations — `authors`+`article_title` (507 / 4,838) and `authors`+`doi`
(28 / 289), two members of a larger set of pairs, so those two are what
rules it out rather than the whole of the 2,291 / 36,505 increment — and
nothing measures why the line would fall at three.

**The residual is a pair that names no work, and it is filed rather than
taken.** `authors`+`year` renders `R Core Team. (2019)` for a manual it does
not name (841 served / 15,028 archive), and `locator`+`year` renders
`(2021). 635-642` (8 / 415). A rule reaching those — "fall back unless a
title, a source or a DOI is populated" — would move 1,701 served and 32,024
archive references, and it is a *second* rule rather than a wider reading of
this one. The maintainer chose the count; see #276.

**Taken since, as that second rule** (#276, decided by the maintainer on
2026-09-29). It became due when a structured `<name>` deposited directly in a
citation began to reach `authors`: that fix alone moved 62 served and 2,675
archive references from their deposit to a structured rendering, 41 and 2,101
of them into a pair naming no work. Where there is
a deposit and no `article_title`, `source` or `doi` would print, both
renderers print the deposit, whatever the count. Diffed against `main` it
moves 873 served and 16,276 archive references, #276's own figures to the
unit. `source` is admitted on the issue's reading; refusing it would print the
deposit for every book or report citation tagged by its `<source>`, and
`source`+`year` still renders a journal and a year for a paper it does not
name. That residual is known, and it is not refused. The field test is sound only
because each member prints on its own in both renderers. Unlike `issue`, the
drift above, each is pinned by walking the set against both renderers.

**The count comes from the renderer, not from a list of fields.** Each renderer
passes `len(parts)` — the list it has just built — to
`JATSReferenceInfo._defers_to_the_deposit`, so "what would print" is not a
claim about the fields that can be wrong. Its ancestor,
`_carries_only_an_elocation_id`, *was* such a list and drifted in the commit
that wrote it: it listed `issue`, which neither renderer prints without a
`volume`, so a reference tagging an issue beside a locator printed the bare
locator (PR #269's review). `volume` and `first_page` are the same trap from
the other side — two populated fields and one printed run, `15:123` — and a
rule counting populated fields would render a locator with no work attached,
which is precisely what #265 refused. Do not "simplify" the parameter away
into a property that re-derives the count.

**Two rows of `test_a_lone_locator_is_judged_by_what_the_renderers_print` are
reversed, not removed.** `volume` and `first_page` beside a locator printed
`15:e7` and `5` before this change and print the deposit now; they pinned the
old decision and pin the new one. `TestOneComponentNeverDisplacesTheDeposit`
replaces the field walk: it no longer holds a list to the renderers — there is
none — but holds the **two renderers to each other**, field by field, since
they build their parts separately and a field added later must contribute a
part to both or to neither.

**With no parts at all the deposit is printed whether or not there is one**,
which is what both renderers did before either issue: an `<element-citation>`
leaves `citation` empty, and a reference tagging one component there prints
that component, being all there is. Two different claims, so two tests:
`test_formatted_citation_fallback` is the zero-part case *with* a deposit, and
`test_an_element_citations_lone_locator_is_rendered_in_both` is the
**one**-part case *without* one. The remaining corner — zero parts and no
deposit — is pinned by nothing, and needs nothing: both spellings of the
predicate return the empty string there, which is why the first arm of the
disjunction is an equivalent mutant and is marked prospective at the site
(PR #277's review measured it: `printed_part_count < 2 and bool(self.citation)`
passes the whole suite). Do not read the arm's survival of a delete-an-arm
mutant as evidence it is observable.

**Blast radius, diffed against `main` over four named artifacts** in one
process, with the field list derived from `dataclasses.fields` and 0 articles
that could not be compared:

| artifact | articles | references moved | `formatted_citation` moves in | HTML moves in |
|---|---|---|---|---|
| Europe PMC's `PMC10030002_PMC10040000.xml.gz` | 8,118 | 828 | 346 | 347 |
| `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26.tar.gz` | 97,909 | 15,748 | 5,573 | 5,578 |
| `oa_comm_xml.PMC000xxxxxx…` | 3,028 | 9 | 6 | 6 |
| `oa_comm_xml.PMC001xxxxxx…` | 27,515 | 7,691 | 1,054 | 1,054 |

**No other field of `JATSArticle` moves in any of them**, and for the two
artifacts an independent routing tally covers — the served and archive ones —
the reference counts agree to the unit. Two things in that
table are worth stating rather than rounding off.

**The HTML moves in one more served article and five more archive ones than
`formatted_citation` does**, and it is the same rule seen through a renderer
that decorates: where the one component's *text is* the whole deposit — a
`<source>` holding `A. Region Europe, And Segment Forecasts, 2021–2028` and
nothing else — the model's value does not change, while the HTML stops
decorating it. Not a third behaviour, and not a drift between the renderers:
each still defers on the same reference. **Two components can reach that
subset and the first account of it named one**: a `<source>` loses its `<em>`,
and a whole-deposit `doi:<doi>` loses its `<a href>` (PR #277's review). Those
two are the *complete* pair, the other four components being emitted
plain-escaped by both renderers, so the enumeration is closed rather than a
list of the cases someone thought of — but which of the two fired in those six
articles is not measured.

**A reference whose one component is a `doi` loses its hyperlink, and that is
the one loss this rule trades for.** `_format_ref_html` emitted
`<a href="https://doi.org/…">doi:…</a>` and now emits the escaped deposit, so
96 served and 3,157 archive references become plain text in the string
`FullTextService` caches. The DOI *text* is never lost — the structured field
arms are first-wins on the reference's first citation element (#149), so a
populated `doi` means the `<pub-id>` was inside the deposit that is now
printed (except where #407 fills it from another rendition in the group; none
of the 24 served and 44 archive DOIs it fills is printed from the deposit) —
and the deposit names the work, which the bare `doi:` run did not.
Linkifying a DOI found in a deposited string is a separate change with its own
population, filed as **#278** rather than taken here. Pinned by the `doi` row
of `test_the_field_alone_never_displaces_the_deposit`, so the trade is held
rather than incidental.

**Three references of the 24,276 that move get the same information *less
tidily*, not more of it** — two served and one archive. Their whole deposit is
the component, in the run-together form `citation`'s own docstring documents
(`'BlockB LMehtaTOrtizG M'` where the structured rendering read
`'B L Block, T Mehta, G M Ortiz'`; `'2009'` where it read `'(2009)'`). Nothing
is lost — the deposit is what the publisher typeset — but the rule's usual
argument, that the deposit says more, does not hold for these three, and they
are the price of not having a text test. See the coverage measurement above
for why a text test was refused.

**The issue's own archive column reads 15,743 and this tally reads 15,748**,
and its archive *articles* cell 5,571 against 5,573 — the two gaps are
consistent with each other, +5 references landing in +2 articles.
The served and `PMC001xxxxxx` columns reproduce the issue's exactly (828 / 346
and 7,691 / 1,054), and the archive difference is +3 `authors` and +2 `year`.
It is not a revision of bmlib: `da443c4`, the commit the issue's numbers were
taken against, tallies 15,748 with *identical* per-reference identities. Three
candidate explanations were tested against the corpus and refuted — a
never-printed field (`pmid`, `issue`, `last_page`) counted as a component
(0 such references), a normalised rather than exact comparison against the
deposit (0), and a commit between the two (none). The issue's script is not in
the repo, so it is not attributable further; quote 15,748.

## fulltext — a reference's join, and how a cited `<pub-id>` is read (#385, #397)

**A deposited trailing `,`, `;` or `:` still takes the `". "` after it**
(#385). The join no longer doubles a mark after a component ending in `.`,
`?` or `!`, and it looks as if it should tidy `Neurophysiol.,. (2020)` too.
It does not. Those 540 served components are the deposit's own debris, and
treating one as a sentence ending would edit a value the publisher
deposited, not just what the join adds. The test
`test_a_deposits_trailing_comma_is_not_a_sentence_ending` pins it.

**A cited `<pub-id>` is read by its declared type, and a number is never
guessed** (#397, the maintainer's choice, 2026-10-01). This looks like it
throws away PMIDs the shape test used to find. What it throws away is
numbers that were never PMIDs. 769 `publisher-id` values in the
`PMC012xxxxxx` archive were Hindawi article numbers (the DOI's suffix), and
92 `isbn`, 54 `pii` and 12 `arxiv` values had been stored as the PMID. The
served windows have the same shapes: 40 recent Hindawi `publisher-id`s
removed, and 3 recent and 1 back-file `pii` numbers, each stored over a
`medline` PMID, corrected. No DOI is removed on any artifact. No served
`<pub-id>` in a reference omits its type, so the untyped branch is a
direction. **A DOI shape is the exception**: a `10.` prefix *and* a slash
is self-identifying, so a `pii` holding one is still the DOI (the slash
refuses SAGE's underscore form, as `_classify_article_id` does). It never
replaces a declared DOI, which moves 225 archive and 17 served references
from a `pii`'s spelling to the declared one.

**`medline` is neither declared nor refused. It fills an empty PMID only.**
In back-file deposits it is usually a MEDLINE UI: over the served back-files
1,087 of 3,635 exceed any PMID ever issued, and 2,660 of the 3,580
references carrying a declared `pmid` as well carry a different value under
`medline`. The arm was last writer, so 202 of those stored the MUI (and 202
in `PMC001xxxxxx`). Recent deposits put the real PMID there, often alone:
1,069 references in 459 of `PMC012xxxxxx`'s 97,909 articles, 67 served
recent ones. The split is by era, not rendition. Refusing `medline` outright
was the first choice and lost 1,011 of the `PMC012` references, so it was
reversed once both eras were measured. **Do not make it a declared PMID** (a
MUI would win again), and **do not refuse it** (recent PMIDs go). The
residual is the 54 served back-file references whose only identifier is a
`medline` number: some are MUIs, and they keep what `main` stored. The
`display-unstructured` part keeps the same precedence: it fills an empty
identifier, and a declared value there also replaces an untyped one
(`pmid_is_typed`, `doi_is_typed`).

## fulltext — a note, or its marker, is not a title's text (#423)

**A title field reads its buffer without a note or a note's marker**, while
the text still merges wherever it merged. The scope, the article's own `title`
as well as the issue's cited one, and the field-only reading were both the
maintainer's choice (2026-10-03), made once the survey was in. A cited `<fn>`
is 0 over the three artifacts (161,570 articles), and the own title carries a
marker in 88 / 628 / 98 articles. Five choices that look like omissions:

- **The `citation` string keeps the note.** It is the reference as typeset
  (#146), and PR #422 settled that a `<mixed-citation>` prints its notes. So
  the text is marked in the buffer rather than kept out of it. Keeping it out
  of the string too would have been simpler code and a different rule.
- **Body prose keeps the marker.** A paragraph is a sentence, and `12.3a` is
  how a reader finds the table note (#124). Only the `<article-title>` arm
  (own and cited) and the cited `<source>` arm call `_without_notes`, and,
  since #425, the four name arms.
- **A type, not a glyph.** A bare `<sup>*</sup>` with no `<xref>` is a marker
  too, but no structure says so, and `<sup>2+</sup>` is the commoner title
  superscript. It is 1 served own title, a `*` standing mid-title; a bare
  marker glyph *ends* the own title in 0 served, 5 archive (`†` 3, `§`,
  `✰`) and 1 back-file article, counted by an element walk that tells a
  `<sup>` wrapping an `<xref>` from one wrapping nothing — the survey's flat
  rows cannot, and read through them the population looks like 18 / 138 / 8
  (PR #427's review filed #428 on that and withdrew it). The served bundle's 19 marker
  superscripts that do wrap an `<xref>` are dropped with it (the span moves
  down through the `<sup>`'s merge). A `bibr` `<xref>` (2 archive own titles) and
  an untyped one stay in the title. `@ref-type` is open, and the two JATS 1.3
  Tag Libraries disagree on the author-note value: Archiving lists
  `author-note`, Publishing `author-notes`, which is what deposits use. Both
  are listed, and the value is folded as `pub-id-type` is.
- **Nothing is counted.** A marker points at a note that is filed elsewhere
  (`<author-notes>` and `<fn-group>` route as prose, #230 and #224). In a
  citation that writes a string, the marker is still printed there. In an
  element-only one, a cited `<fn>`'s `<p>` is already counted as refused
  apparatus where #224 refuses it, an unsectioned `<ref-list>` (#224's
  WARNING, whose wording is #424); under an open `<sec>` it routes as prose.
- **Names are not titles.** A footnote `<xref>` in a cited `<collab>` makes a
  phantom author `'*'` (8 references in 1 archive article). That is #425,
  which needed its own survey of contributors' `<collab>` first, and is the
  next entry.

- **A cut leaves at most one space at its seam** (PR #427's review). The
  whitespace either side of a removed note, and the whitespace between a
  pretty-printed `<fn>`'s children (which merges unmarked, `<fn>` taking no
  buffer), are one seam, kept as a single space where any stood and none
  where none did. The cited `<source>` arm only stripped its ends then, so
  without the rule `'J <xref>a</xref> Med'` stored `'J  Med'`; normalising
  that arm instead would also have moved every source with a line break of
  its own, which `main` kept. It normalises since #518 (below), which hides
  the two-sided seam there; an own contributor's `<collab>`, which only
  strips, still shows it. Measured over the three artifacts, the rule moves
  no stored value beyond what the plain cut moved. A title that is nothing
  but a marker is now `''`, which is the title the document carries (none
  measured).
- **The span stack is audited** (`misaligned_note_spans`, ERROR).
  `excess_text_buffers` reads `text_stack` alone, and a span list too many
  would hand every later title another buffer's offsets, cut without a word.
  Nothing raises in `_without_notes`: an exception out of a SAX callback
  costs the article (#129).

**Two equivalent mutants, recorded rather than pinned.** (1) `_merges_as_note`
stops its walk at the nearest accumulating ancestor. Walking past it differs
only for a title buffer that sits *below* an `<fn>`, and such buffers exist
(a citation printed in a body `<fn>`'s `<p>` stands outside any `<ref>`,
#391's shape; a `<related-object>`'s `<article-title>` may sit in a `<p>`,
#267), so the reason this entry first gave, that no legal document has one,
was wrong. What makes it equivalent is that both arms write only through
`_cited_reference()` or `_in_own_metadata`, and a title below an `<fn>`
reaches neither: the first is `None` outside a `<ref>`, and inside one an
`<fn>` can hold a citation only as another work's, whose every field #414
refuses; the second wants `<article-meta>`. #425 added four more callers, the
name arms, which re-opened the argument (PR #433's review). They write only
through `_cited_reference()` or a contributor's own name
(`_contrib_owns_name`). On legal JATS 1.3 a name stands below an `<fn>` only
through a `<related-object>` in the note's `<p>`, the `<fn>` itself in a
`<collab>`, and that name writes neither: run against the walk-past mutant,
`<collab>X Group<fn><p>See <related-object><collab>Y Group<sup>1</sup>
</collab> and <string-name>…</string-name></related-object>.</p></fn></collab>`
gives the same `authors` and `citation`, own and cited. (`<surname>` and
`<given-names>` hold text alone, and `<string-name>` is not admitted in a
`<p>`.) (2) `_pop_text_buffer`'s one-buffer branch resets
the base spans. That branch runs only when an element closes with one buffer
on the stack, and every accumulating element pushes at its open, so expat
makes it unreachable. It is kept so that the span stack cannot drift from
`text_stack`. A third, the walk asking `_NOTE_ELEMENTS` before
`_TEXT_ACCUMULATING`, is equivalent only while the two are disjoint, and that
is pinned rather than recorded, since `<fn>` taking a buffer is a plausible
change that would make it live in silence. Pinned by
`TestANoteIsNotPartOfATitle`.

## fulltext — a marker, or a member roster, is not part of a name (#425, #429)

**A name arm reads its buffer without any `<xref>` and without a member
roster**: `<collab>`, `<string-name>`, `<surname>` and `<given-names>`
(`_NAME_ELEMENTS`), own and cited. It uses #423's span stack, so the text still
merges wherever it merged. The scope was the maintainer's choice
(2026-10-03), made once the survey was in. Choices that look like omissions
or oversights:

- **Every `<xref>`, not #423's note types.** A title may carry a
  cross-reference a reader follows (a `bibr` stays in a title). No
  `ref-type` names a person or a group. The survey turned up the non-note
  types welding the same way: `aff` (`'Regeneron Genetics Center4∗'`, 1
  served and 3 archive consortia), and a cited `<collab>` holding only a
  `supplementary-material` cross-reference, stored as the author `'S10'`
  (archive PMC12040166). An untyped `<xref>` is cut too, and so is a figure
  or table `<xref>`, whose arm appends a `[text](#rid)` link in place of
  merging: `_append_link` marks it where the link lands (found by the pre-PR
  review; none stands in a name in the three artifacts).
- **A name's mark is its own kind, so a title does not cut it** (PR #433's
  review). A marked span carries whether it is a note's or a name's
  (`_MarkedSpan`); a title arm cuts notes alone and a name arm cuts both. The
  first cut kept one kind, so a title cut whatever a name had marked:
  `<article-title>` admits `<related-object>`, which admits `<collab>`, whose
  parts merge into the title (#271), and `'Reply to <collab>XYZ
  Group<xref ref-type="bibr">1</xref></collab>, a comment<xref>2</xref>'`
  read `'Reply to XYZ Group, a comment2'` — the `bibr` cut inside the name
  and kept outside it. Typed, the title reads as on `main`, a roster included;
  a roster merging whole keeps the note spans inside it, so a title still cuts
  a member's `fn` marker, and a name arm joins the overlap.
- **Every `<xref>` and `<contrib-group>` is marked, not only one under a
  name.** With typed spans an ancestor test cannot be observed: only a name
  arm cuts a name's span, and a name arm's buffer holds only its own
  descendants' spans. The first cut's ancestor test and `_append_link`'s gate
  were each unpinned for that reason (the gate's mutant cut every figure link
  from every title, with the suite green), so both went rather than being
  recorded as equivalent. The cost is a span per `<xref>` in prose, which
  nothing reads.
- **`<surname>`/`<given-names>` were included at 0 measured.** That pins a
  direction, so that one rule covers every element that spells a name. The
  tests use non-note markers, because with an `fn` marker #423's rule marks it
  on its own, and dropping `surname` from the set survived the first sweep.
- **A name part the cut would empty keeps its deposit** (PR #433's review).
  `<surname><xref>Smith</xref></surname><given-names>Jane</given-names>`
  stored `('', 'Jane')` and the cited author `'J'`: an emptied part leaves its
  sibling standing as the whole name, a wrong value where `main`'s was right,
  and silent, the contributor still counting as named. JATS gives both parts
  text alone, so this is 0 measured. A `<collab>` or `<string-name>` is a
  whole name and is treated the other way, emptied to name nobody: that is
  what the measured population is (`'*'`, `'S10'`).
- **A bare `<sup>` stays.** In names it is `®` and ordinals (28 cited archive
  `<collab>`s, `JMP® Pro`, `118th congress`). The one archive article
  depositing a numeral as `<sup>` after cited surnames (`Bokhari<sup>1</sup>`,
  PMC12018018) keeps it, for #423's reason: no structure says it is a marker.
- **The roster rides on the same mechanism (#429).** `<contrib-group>`
  joins `_TEXT_ACCUMULATING` so that everything a roster merges or holds as
  raw text arrives as one span. That is a member's `<xref>`, `<uri>` and
  `<email>`, which take a buffer and merge back, and a nested group's
  `<on-behalf-of>` and the characters of a member's `<aff>`, `<suffix>` and
  `<degrees>`, which take none. It is not made inline, because
  `_DISPLAY_FORMULA_MERGE_PARENTS` is built from `_INLINE_ELEMENTS`. A
  member's own `<collab>`/`<string-name>` was already refused its merge
  (#120), which for an own roster is now a second protection that no test
  can see alone; what it still decides by itself is a cited roster member's
  name, kept out of `citation`, and that is #434's question with the
  members' place in `references[].authors` (cut from the group's own name
  here, and still cited authors ahead of it). An own member's `<surname>`
  never merged; a cited roster's does, under #146, and is cut from the
  group's name with the roster. A roster sitting mid-name leaves a double
  space when it merges nothing (#435).
- **What a `<collab>` holds directly is left for #430.** `<email>` (1 served,
  2 archive), `<ext-link>` (1 / 13) and `<on-behalf-of>` (0 / 4) still weld.
  Each is a different question: an email is plainly not a name, while a
  cited group's `<ext-link>` may be the work's locator. #431 is the
  neighbouring role question: a `contrib-type="collab"` contributor is not
  collected at all.
- **No new counter.** A marker points at something filed elsewhere, and a
  roster's members are collected as authors in their own right. One existing
  line does fire: an own `<collab>` holding nothing but a marker now names
  nobody, so #120's once-per-article WARNING reports a contributor bmlib read
  no name from, which is true of it (on `main` it was the author `'*'`, in
  silence). None was measured; every own marker in the survey sits beside a
  consortium's name. Where it is the article's only contributor, #121's
  zero-author line fires too, and its *"most likely routed elsewhere"* reads
  wrongly for that shape. A cited `<collab>` or `<string-name>` the cut empties
  is counted nowhere, deliberately: every one measured (9, in 2 archive
  articles) is a phantom author correctly removed, so a counter would report
  nothing but correct removals — #235's argument against a diagnostic that
  reports no loss.

**No equivalent mutant is recorded.** The first cut recorded two. The ancestor
test's `element_stack[:-1]` went with the ancestor test. The `<contrib-group>`'s
merge-back term was argued equivalent on every legal route, and PR #433's
review killed it on one: a `<collab>`'s own buffer merges onward when the
`<collab>` sits in a related work in a title, so without the term a roster
leaves the title (`test_a_roster_in_a_title_stays_and_its_note_marker_does_not`).
The rework was swept again with 20 mutants, the review's 8 survivors among
them, and all 20 are killed. Pinned by `TestAMarkerIsNotPartOfAName`.

## fulltext — a citation nested in another's note cites another work (#414)

**A citation element opened while another of the same `<ref>` is open is
another work**, whatever its spelling, its `citation-type` or the group it sits
in. A citation's `<annotation>` or `<fn>` holds a `<p>`, and a `<p>` admits
every citation element and a whole `<citation-alternatives>`; the `<fn>` may
stand in the citation, in its `<comment>`, or in almost any element inside it
(an `<article-title>`, a `<source>`, an `<italic>`), and a citation's
`<alternatives>` admits a `<table>` whose `<td>` admits a citation too (the
last two found in PR #422's review, where narrowing the open to the first
routes survived the suite — so no route is enumerated in code). The issue, and the #394 entry below until
this one, said a `<comment>` holds the citation directly: the Tag Library
admits a citation element in a `<comment>` in none of JATS 1.1-1.4 or NLM
2.3, though expat parses that shape and it is read alike. Before #414 the frame
stack (PR #394's review) kept the outer citation's own state, but the rest of
the citation state was not keyed on it: the nested work's fields were written
onto the reference, its close cleared `in_ref_citation` so the outer's later
fields were dropped, a nested `display-unstructured` part filled the
reference's identifiers (a frame's role was computed per element, never
inherited), and its typeset text joined `citation` twice. Its frame now carries
`cites_another_work`, and the role is decided once at the open. **Measured 0**
nested citation elements of any spelling in the served bundle, the archive
package and the served back-files (161,570 articles; the survey finds both of
the issue's fixtures), so it pins a direction. Three choices that look like
omissions:

- **Its fields are refused and not counted.** A related work nested in a
  citation (#270) is refused the same way and uncounted. Where the outer
  citation writes a string (a `<mixed-citation>`, typeset or not, or a typeset
  `<citation>`), the nested work's text is still printed inside it; where it
  writes none, the work reaches nothing and nothing counts it, which is #396's
  population (the shape is recorded there). Through a `<td>` the text is the
  cell's (#243), and #245's `cell_text_dropped` counts it.
- **Its text is not a part of `citation`.** In an outer citation that writes
  a string its text is already in that citation's buffer, so appending it as a
  part printed it twice. In one that writes none (an `<element-citation>`, an
  `<nlm-citation>`, an element-only `<citation>`) no string is written (#146), and
  a part of the nested work's alone would have *been* the reference's string,
  which is a wrong value. What an element-only citation's `<comment>` holds
  reaching no field is #396, and this decision does not narrow it.
- **It is not counted as one of the `<ref>`'s citation elements.** That is
  for readability and nothing else: `citation_element_count` is only ever
  compared to 1, and a nested element always opens after the first, so
  counting it is an equivalent mutant (recorded, not pinned).

Pinned by `TestACitationNestedInACitationIsAnotherWork`.

## fulltext — a cited page range is read by the deposit (#413), and a divided `<string-name>` in an element-only citation is a name (#415)

**The first complete range wins, and a dash-joined `<fpage>` is a last page**
(#413, the maintainer's choice, 2026-10-03). Both cited page arms were last
writer, so a citation depositing two `<fpage>` kept the second, silently. A
markup survey over the citations carrying two or more `<fpage>` — 48 in 44 of
the 8,118 served articles and 504 in 400 of the 97,909 archive ones — split
them into shapes no single rule reads right, so there are three. (The
issue's 57 and 533 came from a pattern that also matched across a
commented-out citation template at the head of a `<ref-list>`, `<!--
<mixed-citation>… -->`: stripping comments removes 9 served and 28 archive
*matches*, and one archive citation of the remaining 505 stands outside any
`<ref>`, PMC12041333's, so is never read as a reference — 57 − 9 = 48 and
533 − 28 − 1 = 504.)

- **A range is complete once an `<lpage>` closes the one an `<fpage>` opened,
  and a later page element is refused.** Last writer stored a range no deposit states wherever a second
  `<fpage>` carried no `<lpage>` — `833-843.e5` as `e5`-`843`, `931-935;
  discussion 935` as `935-935` (8 served, 43 archive) — and where both ranges
  were closed it stored the second. The first range is the cited work's in
  nearly every open-ended one (`.e5` supplements, Roman-numeral front matter,
  a discussion's page, a stray year) and in most closed ones: a discussion, a
  quiz, an erratum, a duplicate, an ISSN tagged as a range, and in the served
  back-files MEDLINE's multi-part paginations (`247-263; discussion 263-266`,
  Shannon's `379-423, 623-656`). The second is right where junk was tagged
  first (`1-7. 14, 1033-1039`, a year range, an issue tagged as pages) — the
  minority, and a wrong value either way round for the rule that loses.
  **Only an `<fpage>` opens a range**: an `<lpage>` deposited before any
  (`(<lpage>Academic Press</lpage>), pp. <fpage>251</fpage>-<lpage>276</lpage>`,
  `<lpage>10</lpage><fpage>411</fpage><lpage>6</lpage>`) gives way to the one
  that closes the range, as under last writer. A first cut that tested both
  halves for presence completed the range from that stray value and refused
  the real last page in 3 archive references (the PR's claims review).
- **An `<fpage>` joined to the one before it by a printed range dash alone is
  that range's last page** (`<fpage>257</fpage>-<fpage>287</fpage>`, served
  PMC10033239's `b43`). Only where no element closed between the two, since
  `<fpage>5</fpage>, <issue>5</issue>-<fpage>9</fpage>` ends with the same
  text — an `<x>` holding the dash parts them too, which the one back-file
  instance needs (`No: <fpage>282</fpage><x>–</x><fpage>1</fpage><x>–</x>
  <lpage>353</lpage>`, a book number then pages 1-353) — and only where the
  citation prints the dash, so an
  `<element-citation>`'s adjacent `<fpage>138</fpage><fpage>50</fpage>` keeps
  last writer: nothing printed says *range* there, and its siblings include
  an article number followed by the page (`5266`, `1`-`23`). **The join is
  read from where the first `<fpage>`'s text ended**, the buffer's depth and
  length recorded at its close: searched over the whole buffer for the first
  page, a dash and the second, text printed between them and ending in the
  first page's value joined too — `<fpage>2</fpage>, suppl 12-<fpage>40</fpage>`
  stored `2-40`, a range nothing prints (PR #418's review, three reviewers
  independently). Anchoring moved no reference in any of the three
  artifacts, so the figures below stand; it closes a direction.
- **Otherwise an incomplete range's first page is replaced**, as before: `47,
  1288-1298` (an article number, then the range) and `e184146:e0184146`.
  Unlike a refusal the replacement is **not counted**: it is `main`'s last
  writer kept, not a value this change chose to refuse. In a mixed-content
  citation the replaced value is still printed in `citation`; in an
  element-only one it is in no field — 0 served, 20 values in 11 archive
  articles and 160 in 59 back-file ones, tallied at the replacement. Whether
  to count it is **#419** (PR #418's review).

**A refused value is counted, a repeated one is not** (`cited_page_parts_dropped`,
one WARNING per article, the `<elocation-id>` arm's granularity and its rule
that a repeat of the whole loses nothing). The repeat exemption is measured
rather than tidy: archive PMC12021685 repeats its own `<lpage>` in 41 of its
68 references (`<lpage>458</lpage> <lpage>458</lpage>` among them), and
counting repeats put the archive total at 510 against 173 without them (both
measured on a first cut, before the punctuation rule and the stray-`<lpage>`
rule; the final count is 169). The line says what bmlib stored and not that the page
is missing from the article, since a `<mixed-citation>` still prints it. A
later `<citation-alternatives>` rendition's refusals count only where its
range is the one the reference keeps (`_CitationFrame.page_parts_withheld`,
#407's locator rule). **A value of punctuation alone states no page**
(15 cited values in 12 archive articles: `<lpage>` `+` 8, `&`, `*'` and `-`
once each, `<fpage>` `▪▪` 3 and `•••` once):
read as a page, `-` completed `1226-` and refused the `34` after it, a
regression on last writer that the first diff of this change found.

**Blast radius**, diffed against `main` with both checkouts in one process, 0
articles uncomparable, and only the reference page fields, one `authors` and
the cached HTML moving: the served
artifact `PMC10030002_PMC10040000.xml.gz` moves 22 references in 18 of 8,118
articles, the archive `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` 153 in
121 of 97,909, and the served back-files (PMC0–PMC1999999) 224 in 194 of
55,543, one of them #415's. By shape over all three: a dash-joined `<fpage>`
read as the last page 33 (4 served, 29 archive), an open-ended hybrid
replaced by the first range 97, a closed second range replaced by the first
172, a second `<lpage>` giving way to the first 21, and a page of
punctuation alone blanked 75 (`&` 34, `+` — "and following" — 29, `.` 5,
and placeholders such as `▪▪`). Where the deposit is element-only that `+`
is now in no field. `html_content` moves in every moving article but one
archive one. `cited_page_parts_dropped` counts 21 parts in 13 served
articles, 169 in 84 archive and 303 in 150 back-file.

**#415: in an element-only citation a `<string-name>`'s parts are read as a
`<name>`'s**, outside a `<person-group>` — directly in the citation, or in its
`<comment>` (a translator), where a `<name>` has always been read. Outside a `<person-group>` a `<string-name>` is read
verbatim, because in a mixed-content citation its children merge their text
back and the buffer is the name as typeset (`Tan J`). An `<element-citation>`
or `<nlm-citation>` merges nothing, so the buffer was the punctuation between
the parts — `authors == [',']` — or nothing. Reading the parts structurally
was preferred over refusing a letterless name, which would only store
nothing. It flushes as a `<name>` does, so given names alone are a mononym;
inside a `<person-group>` they still wait, which is what reassembles Wiley's
editors split across two groups. Measured 0 served and 0 archive, and 1 in
the 55,543 served back-file articles: PMC1364124's `b1`, which stored no
author where it deposits `H.L. Lipton`. NLM 2.x's `<citation>` keeps the
verbatim reading, its children merging as a `<mixed-citation>`'s do (#390).
A `<string-name>` tagging only some parts and leaving the rest bare
(`Tan <given-names>J</given-names>`) loses the bare text in this position,
where `main` lost the tagged half — 0 in all three artifacts, so a direction;
**#420** asks whether to count it (PR #418's review).

## fulltext — a `<citation-alternatives>` group is one work (#407)

**Inside the group that holds a `<ref>`'s first citation element, a later
alternative fills every structured field the first left empty** (#407, the
maintainer's choice, 2026-10-02). `<citation-alternatives>` holds renditions
of one work by definition, so #149's argument for first-wins (several bare
parts can be several works) does not reach it. Before this, an untagged
`<mixed-citation>` first discarded every field of the `<element-citation>`
beside it: 184 served references in 6 of 8,118 articles and 3,769 archive
references in 84 of 97,909. Filling empties reaches further than that shape,
since a first alternative that tagged some fields gains the rest: 239 served
references in 11 articles and 5,030 archive references in 112 gain at least
one field, every move filling an empty one.

**Fill, never replace, and three fields are one value each.** Where two
alternatives both tag a field they agree, except in two shapes: a
translation (an English `<mixed-citation>` beside one declaring no language,
147 archive and 27 served references, title, source, and once a year and
volume) and 17 archive DOIs the later alternative mangles
(`…/ASSET/IMAGES/LARGE/….jpeg`). Keeping the first is right in both. **The
refused value is not counted**, though this module counts a value it drops:
it is another rendition of a value the reference holds, not content the
article loses, and a line per translation pair would be #235's noise. For
the same reason an alternative's refused `<elocation-id>` parts count only
where its locator is the one kept (`_CitationFrame.elocation_parts_withheld`):
beside the first's, the whole locator is a refused rendition, and counting
its parts reported a loss that changed nothing stored (0 references carry a
locator on both sides, so a direction).
`authors` is taken whole or not at all, with its `authors_truncated` and
editor flags, so a person is never listed twice. **So is the page range**
(PR #412's review): one half fills the other only where the two renditions
agree on the half both carry, because served PMC10033239's `b43` read first
page 287 from its English rendition (two `<fpage>`, last writer, until #413
read the second as the range's last page) and took last page 287 from the
Chinese one, storing `287-287`, a range neither states — 1 served reference,
0 archive. An identifier follows #397's
precedence across the two (a declared value replaces an untyped one and is
never replaced), as the display part does, through the one
`_ReferenceBuilder.offer_identifier`.

**A translation pair fills across languages, and that stands.** Where the
English rendition leaves a field empty and the other tags it, the reference
takes the other's value in its own script: 8 archive references in 7
articles and 1 served, almost all an English rendition that tagged its
journal as `<publisher-name>` and gains the journal's Chinese title. Gating
the fill on a matching `xml:lang` was weighed and refused: these are the
work's own values, not wrong ones, and the gate would trade them for blanks.
(PR #412's review first sized this at 33 archive and 12 served; its
instrument patched the fill per file without restoring it, so one
reference was reported once per file a worker parsed.)

**A `display-unstructured` part inside the group is an alternative**, and
fills every field, where outside it fills identifiers alone (#390). The
group's own definition is the stronger statement. 0 such parts in either
artifact, so pinned as a direction
(`test_a_display_part_in_the_group_fills_every_field`).

**Scoped to the first part's own group.** A bare citation beside the group
(before or after it), or a second group, is not known to be the same work,
and keeps first-wins. Neither shape measures: 0 references carry a bare
citation beside a group, and 0 carry two groups, in either artifact. The
group is read from a stack of open groups, not from the latest opened:
`<citation-alternatives>` nests, a `<mixed-citation>`'s `<annotation>`
holding `<p>`, which admits it, and numbered by the latest group a note's
own group cut every later alternative off (PR #412's review; a direction).

**Not the string.** `citation` still joins every typeset part. In the 27
served and 154 archive groups carrying two typeset renditions, that join
reads as the publisher's own bilingual reference in the served examples
inspected (the Chinese in brackets after the English), so it is not doubled
text.

## fulltext — a cited `<etal/>` marks the author list truncated (#406)

**An editor group's `<etal/>` is deliberately ignored, and `authors` never
gains an `et al.` entry** (#406, the maintainer's choice, 2026-10-01: a
boolean field, and `et al.` printed after any truncated list). `authors`
already holds editors' names too, so it is not a clean author list, but
the flag is: only an `<etal/>` in an author or undeclared `<person-group>`,
or directly in the citation, sets it. A sentinel string in `authors` would
be a wrong value for a consumer counting authors. The type is read per
group (`person_group_types`, a stack), so an author `<etal/>` after an
editor group still counts. Measured over the served bundle, an editor
group's `<etal/>` is 71 of about 96,000 `<etal/>` tags (tags, not
references), so the rule changes little, but without it a truncated editor
list would print `et al.` after the authors.

**The mirror image is refused the same way** (PR #410's review): `authors`
holds editors' names, and `et al.` is printed after the whole list, so an
author `<etal/>` beside an editor group that named anybody printed `A, E, et
al.` — after the editor. The flag is withheld where any typed non-author
group contributed names (`other_group_named`, decided when the group closes,
so the order of the two groups does not matter), and where there are no names
at all. The cost is a truncation not reported for a reference that carries
both — the behaviour before #406 — and its frequency is unmeasured.

## fulltext — an NLM `<citation>` writes its string only where the deposit is typeset (#390)

NLM 2.x's `<citation>` is mixed content by its DTD, and `<mixed-citation>`
writes `JATSReferenceInfo.citation` from whatever it holds. `<citation>` does
not, unless it carries character data of its own, directly or in an `<x>`
(`_ReferenceBuilder.citation_is_typeset`). **This looks like an inconsistency
and is the maintainer's choice (2026-09-29), made with the numbers in:**

- **PMC deposits `<citation>` element-only.** Served PMC0–PMC1999999 has
  1,124,468 of 1,155,505 carrying no text of their own. `PMC000xxxxxx` has
  81,681 of 81,681, and `PMC001xxxxxx` 624,782 of 624,980. The string of an
  element-only one is its parts run together (`BrownHWJH AllenCongenital…`),
  and writing it would put #314's glue into about 1.12M references. That was
  the issue's own proposal.
- **"Never" was the other option, and it loses the typeset minority.** 10,909
  served references carry a single typeset `<citation>`, and 20,113
  more a `display-unstructured` one after the structured one. Six more are in
  other shapes, which closes the 31,028 that gained a string on the PR's first
  head. Another 1,185 put every separator in an `<x>` (below), which makes
  32,213. Their string is the only full account of the work.

**Do not extend the rule to `<mixed-citation>` here.** Its element-only
deposits (14,952 of 35,805 served in the same range) glue today. Whether
they should stop is #314's decision, and it moves stored values that
`<citation>` never had.

**Text in an `<x>` is typeset text** (PR #394's review). `<x>` is JATS's
element for generated punctuation. 1,185 served `<citation>` carry nothing
directly and put every separator in one (`<x>, </x>`). Every one of them also
carries a `<comment>` that no field reads: a publisher, "editors", the volume
a chapter appeared in. Read as element-only they lost that text, and read as
typeset they keep it, with #314's usual name glue. Only `<x>` counts, not any
child: text in a field child is not punctuation of the citation's own, and
counting it would make every deposit typeset.

**The display part fills an empty identifier; this is not a hole in #149.**
First-wins takes every structured field from a `<ref>`'s first citation
element, because several parts can be several works (RSC's `(a)`/`(b)`). A
later part declaring `citation-type="display-unstructured"` says otherwise:
it is PMC's typeset rendering of the work its sibling tags. 16,155 of the
20,113 served pairs deposit their PMID only there. In 177 of those the PMID
has six digits or fewer, which the `<pub-id>` arm refused by shape until #397
made it read the declared type (above). The two parts disagree on an
identifier in 0 pairs. So the display part fills an
identifier (`pmid`, `doi`) only where the first left it empty, and nothing
else (`_CitationFrame.fills_identifiers`, with `_cited_reference`'s
related-work walk). **Do not widen it to the other fields.** The first part
tags them, and its fields are what `formatted_citation` is built from. A
`<citation-alternatives>` group is the one place every field is filled, and
for a different reason (#407, above).

**A locator join made before the deposit shows itself is provisional.** Whether
the whitespace between two `<elocation-id>` parts was printed depends on
whether the `<citation>` is typeset, and that is known only once its text
arrives. A citation carrying none yet is read as element-only, and a join the
typeset reading would refuse is recorded on its frame. If typeset text arrives
after the parts, the join is undone at the close, keeping the first and
counting the rest in `elocation_parts_dropped`, the `<mixed-citation>`
reading. The first cut read the flag "so far" and stored `e1e2` in silence,
while the CHANGELOG described the reading this now implements. 0 served
`<citation>` carry two `<elocation-id>`, so this pins a direction.

**A frame per open citation element, not one flag.** JATS admits a citation
inside another's `<annotation>` or `<fn>`, through a `<p>`, or a `<td>` of
its `<alternatives>` (this said `<comment>` until #414; no DTD of JATS 1.1-1.4
or NLM 2.3 admits one there). A flag cleared at every open made the inner
open forget the outer's text, and the outer then wrote no string. 0 of
1,155,505 served `<citation>` nest, and 0 in either archive package, so this
is a direction too. The nested field overwrite beside it (the inner work's
`<source>` onto the reference), older than #390 and shared by a nested
`<mixed-citation>`, was #414's, fixed there.

**Whitespace alone is not typeset text.** A pretty-printed element-only
deposit carries indentation between its children, and that is layout, not
punctuation. The descendants merge into the `<citation>`'s buffer whether or
not it proves typeset, because typeset-ness is known only at the close. For
the element-only majority that buffer is then discarded, so an `<attrib>` or
a declined `<alt-text>` inside one is claimed and dropped rather than routed.
Both measure 0.

`<nlm-citation>` is element-only by its content model and routes exactly as
`<element-citation>` does. That includes prose, where both are cut out of the
sentence, and are counted there since #391 (the entry below); the test pins
the equivalence (`test_an_nlm_citation_routes_as_an_element_citation_does`).
A `<citation>` outside a `<ref>` was merged back whole by #390 (PR #394), typeset or
not, and #391 narrowed that to a typeset one: an element-only one ran its parts
together in the sentence (`'Prose SmithJTitleJ Med2000 end.'`, 0 served), and
is now cut and counted like an `<element-citation>`. Where it merges, it stays
in its sentence where that buffer is a paragraph reaching output, and is lost
with the buffer where it is not (a `<sec>`'s own, `<article-meta>`, a
`<ref-list>`'s `<p>`, which #224 refuses).

## fulltext — a citation printed in prose stays in its sentence where it is typeset (#391, #255)

**Do not make an element-only prose citation print its buffer, and do not drop a
typeset one.** A citation element outside any `<ref>` merges back into the
sentence exactly where a `<ref>`'s would write `JATSReferenceInfo.citation` — a
`<mixed-citation>`, or a `<citation>` carrying text of its own
(`_ProseCitationFrame.prints`) — so one rule reads the same in a reference
list and in a paragraph. **The maintainer's choice (2026-10-05)**, over
modelling prose citations as a field and over dropping them with a count:

- **It was a silent cut.** Its descendants merge into its buffer (#146) and
  nothing outside a `<ref>` read that buffer, so the citation vanished from
  its sentence with no line. Wiley's front-matter self-citation `<p>` (#255)
  arrived empty and was dropped.
- **Measured** (a parser-instrumented survey, then a two-checkout diff against
  `main`, 0 uncomparable): 4,640 printed prose citations in 3,753 of the
  97,909 archive articles of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`,
  3,541 of them #255's shape, and 245 in 237 of the 8,118 served articles of
  `PMC10030002_PMC10040000.xml.gz`. 1 archive `<mixed-citation>` of the 4,640
  is untypeset and prints its glue, as a `<ref>`'s does (#314). Every move is
  an insertion: `html_content` in 3,753 / 237 articles, `body_sections` in
  3,746 / 235, the abstract in 169 / 2, one archive figure caption, nothing
  else.
- **An element-only one is counted, not assembled.** It authored no string,
  and concatenating its fields is #314's glue; assembling one is a citation
  style this module makes only in `formatted_citation`, for a reference. All
  455 archive (182 articles) and 66 served (26) are eLife-style dataset
  citations, so the counter (`prose_citations_dropped`) is a real population,
  and the WARNING says what bmlib did. Rendering them is **#439**.

**The count asks the frame, not the buffer.** An element-only deposit's
fields (`<source>`, `<year>`, `<surname>`) each take a buffer of their own and
merge nothing back, so the citation's own buffer is empty at its close even
when every word of it is lost. A first cut tested the buffer and missed a
citation built only of fields. `_ProseCitationFrame.carries_text` is set by
character data arriving while the frame is innermost, and by a nested citation
that merged into it — so an element-only citation wrapped round a typeset one
is one loss and one count, and two nested element-only ones are counted once
each only where each carried text of its own.

**A `<p>` inside a prose citation is the citation's text.** Through an
`<annotation>` or `<fn>`, it merges into a mixed-content citation
(`_inside_mixed_citation`), and the `<p>` arm no longer routes it as a
paragraph as well (0 measured, a direction). Against `main` that is three
readings, not one "double print removed": a `<citation>`'s note, merged whole
by #390, printed twice and now prints once; a `<mixed-citation>`'s, cut on
`main`, stood as a paragraph of its own and now prints inside the sentence;
and an **element-only** citation's, which `main` printed as a paragraph, is
now lost with the citation and counted with it. This is the prose half of
#424's question, which stays open for a `<ref>`'s note.

**Asked of `element_stack`, never of the frame stack**
(`_paragraph_is_a_prose_citations`). The first cut routed a `<p>` only while
`prose_citation_stack` was empty, so a frame a defect strands withheld every
later paragraph — body, abstract, caption, footnote — and could flip
`has_body`, while the audit line named a smaller cost (PR #440's review, found
by four of five reviewers). The walk **ends at a `<fig>` or `<table-wrap>`**:
an exhibit inside a citation's note routes its own caption and footnotes as it
does inside a `<ref>`'s citation, where the caption is also the citation's text
by #146's rule. Walked through, the caption went into the sentence and
`JATSFigureInfo.caption` was blank where `main` kept it. Do not "simplify" the
gate back to the stack; `test_a_stranded_prose_citation_frame_costs_only_its_citation`
strands one with `element_stack` balanced and pins that nothing else moves.

**A `<citation-alternatives>` group printed in prose is one work** (PR
review). The Tag Library admits the group in a `<p>`, `<td>`, `<th>`,
`<title>` and `<license-p>`, and counted per rendition, an element-only
rendition beside a typeset one made the WARNING claim missing a citation the
sentence prints. The group takes a frame (`_ProseCitationFrame.group`) and is
counted once at its close, only where no rendition was printed — #407's rule
for a `<ref>`'s group, outside one. 0 in either artifact, so a direction.

**PR #440's review settled four more edges**, each 0 measured and so a
direction. (a) A group rendition is `printed` only where it **carried text**:
`printed` came from the merge flag, an empty buffer merges nothing, and a
`<mixed-citation/>` beside an element-only rendition hid its loss. (b)
`_owning_exhibit_footnote` **stops at a citation element**: a citation's own
`<fn>` is its note, printed in its string, and walked past, its `<label>` was
held as the table note's marker and counted missing at `</fn>`. (c) The cell
exclusion asks for a cell **a table is collecting**: an `<array>`'s cell has no
builder, so an element-only citation there reached nothing and no counter
(#245's sees only the cell's own buffer). (d) The WARNING says "outside any
`<ref>`" (a `<ref-list>`'s own `<p>` is counted, beside its paragraph's
`refused_apparatus_prose` — two counters of two units) and "authoring no string
of their own" (an element-only citation round a typeset one takes that text
with it). A group of two typeset renditions printing both is parity with a
`<ref>`'s `citation` and is **#441**; an element-only citation inside a related
work (invalid JATS) printing glue is **#442**.

**Five equivalents: two kept and recorded, three removed.** (1) `_closing_prose_citation`'s depth match:
JATS admits neither a `<ref>` nor a nested article inside a citation, the
`<ref>` arm is asked first, and a suppressed region reaches no arm, so taking
the top of the stack survives the suite. It is kept so a frame is never tied to
whichever citation closes next. (2) A first cut also merged a prose citation's
`<p>` explicitly; under a mixed-content citation it merges anyway, and under an
element-only one the text is discarded either way, so the term was removed.
(3) The group's direct-child test: the group's content model admits citation
elements only as children. (4) The group close's `carries_text` guard on
propagating to an enclosing citation, once (a) made `printed` imply it —
removed. (5) A `<citation-alternatives>` term in the `<p>` gate's walk: the
group admits only citation elements, which the walk meets first — removed.

Pinned by `TestACitationInProseIsPrintedWhereItIsTypeset`,
`TestTheAuditCapturesWhatItReports::test_a_prose_citation_left_open_is_captured`
and `::test_a_stranded_prose_citation_frame_costs_only_its_citation`,
and in the Rust port by `a_citation_in_prose_stays_where_it_is_typeset` and the
`prose/391-*` and `prose/255-*` corpus cases.

## fulltext — front-matter prose routes into `body_sections`, ahead of the body, with no special case (#230, #234)

**Do not move front matter after the body, into a field of its own, or back
out of the article.** `_unsectioned_prose_is_the_articles` admits `in_front`
under the same `<ref-list>` test as `in_back`, `_append_prose`'s section branch
admits `in_front`, and a third implicit slot flushes ahead of each front
`<sec>` and at `</front>` — so front-matter prose lands **ahead of the body**
in `body_sections`, in document order, and renders just after the abstract. That position was the
maintainer's choice once the numbers were in, over two alternatives priced
against the same measurement: a new `front_matter` field (a public shape every
downstream learns, and it would move the front `<sec>`s already in
`body_sections` out again, so stored values move twice), and a counter with
routing deferred (the content stays lost in 41.3% and 47.7% of articles, and a WARNING on
nearly half of all documents is noise). **#234 is the reason there was no
fourth option**: a `<sec>` in front matter was *already* filed into
`body_sections`, ahead of the body, titled and empty — 263 served and 3,099
archive, every one — so the position was decided before this change and only
its prose was missing. Admitting the wrapper and refusing the content is the
split #234 says must not stand.

**Why route at all.** JAMA deposits *"Funding/Support"* and *"Role of the
Funder/Sponsor"* as bare `<author-notes><p>`, `<fn fn-type="COI-statement">`
sits in `<author-notes>`, and PLOS puts data availability in
`<front><notes>` — the material #224 routes when it sits in `<back>`, so
identical markup meant two things by position. Measured at the drop with the
parser's own predicates, every run fingerprinted against every destination (0
mismatches) and a `<p>` in a table cell excluded: 9,328 runs in 3,350 of the
8,118 served articles of `PMC10030002_PMC10040000.xml.gz` (41.3%), and 114,519
in 46,737 of the 97,909 of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`
(47.7%); `<author-notes>` 6,280 / 81,810, of which 9,865 archive runs are
`COI-statement` fns in 9,645 articles.

**Do not filter the editorial boilerplate.** `fn-type="edited-by"` (*"Edited
by: …"*, *"Reviewed by: …"*) alone is 2,443 of the 6,280 served
`<author-notes>` runs and 41,431 of the 81,810 archive ones, and *"This article
was submitted to …"* sits beside it under `fn-type="other"`, uncounted. It is
routed all the same: `fn-type` is an
attribute vocabulary, and this module has declined to decide by one everywhere
else (`article-type` for nested articles, #110). A filter would also need a
list someone maintains, and an unlisted value would decide silently.

**Do not special-case `<trans-abstract>`.** It routes like any other front
matter (its sections were among #234's empty headings). It is not a duplicate
to refuse — sometimes it is the English version of a non-English abstract and
the only abstract a reader can use — and it stays out of `abstract_sections`,
where nothing marks which language an entry is in. Pinned by
`test_a_translated_abstract_is_routed_like_other_front_matter`.

**`has_body` is untouched**, in both branches: `body_paragraph_count` counts
`<body>` alone, so a front-plus-back document is still held back by
`FullTextService`. The sectioned branch counts independently of the
unsectioned one, so each has its own guard
(`test_front_matter_alone_is_still_not_a_body`,
`test_a_front_matter_section_alone_is_still_not_a_body`); the second was
written ahead of the mutation sweep, because planning it showed a mutant
widening only the sectioned count would survive without it.

**A slot per container, and the orders agree.** `_append_prose` picks its
slot body, back, front, and `_flush_implicit_section` empties them in the same
order; each pairing is pinned by a nested fixture (`..._inside_a_front_...`),
since only a nesting sets two flags at once. `_unsectioned_prose_is_the_articles`
answers `in_body` first and then applies one rule to `<back>` and `<front>`
alike, so its order between those two is equivalent — it was not, briefly: a
first cut answered `in_front` with no `<ref-list>` test, a mutant asking front
first survived, and the fixture written for it
(`test_a_back_inside_a_front_keeps_its_reference_list_refusal`) pinned an order
the claims review then made moot by finding that `<front>` admits a
`<ref-list>` (below). `implicit_front_section` is in `_ROUTING_FLAGS`, and a missing
`</front>` flush is stranded and reported rather than laundered into `<body>`.

**`in_body` in `_prose_reaches_output`'s section conjunction is an equivalent
mutant by construction, and is kept; `in_back` and `in_front` decide there and
are pinned.** The predicate's final line, `_unsectioned_prose_is_the_articles`,
answers `in_body` whether or not a section is open, so dropping it from the
conjunction changes no answer. It refuses a `<ref-list>`'s prose in `<back>`
and in `<front>`, where a `<ref-list>` under a `<sec>` keeps its apparatus — so
without either flag a formula filed into that section is reported dropped, and
an `<attrib>` or a definition term there is lost outright. `in_back` was
pre-existing and unpinned until this change's control mutant survived.
**`in_front` was recorded here, and in six other places, as equivalent** — true
when it was measured, false from the commit that put `<front>` under the
`<ref-list>` rule, and caught by PR #256's review with the mutant passing every
test in the module. Both flags are now pinned, per container, by
`test_a_formula_under_a_sectioned_reference_list_is_not_reported_dropped` and
`test_prose_under_a_sectioned_reference_list_is_filed_whole`. `in_body` stays so
the predicate reads branch for branch against `_append_prose`. **An equivalence
claim is a claim about the code around the flag**, so a later commit to that
code re-opens it.

**The object-metadata refusal is now load-bearing.** All 19 archive `<p>`
inside a `<permissions>` sit in `<article-meta>`, where they fell past every
branch whatever the refusal said; routed front matter would file each
article's licence among its front-matter paragraphs without it
(`test_a_front_matter_licence_paragraph_is_still_declined`).

**The `<ref-list>` refusal applies in `<front>` too — do not narrow it back
to `<back>`.** `<front>` admits `<notes>` and `<notes>` admits a `<ref-list>`,
so the bibliography apparatus #224 refuses can arrive in front matter. The
first cut said JATS admits none there and filed *"Faculty Opinions
Recommendation"* as article prose; the claims review refuted the premise. No
artifact deposits one — diffed against the commit before, the refusal moves 0
of 8,118 served and 0 of 97,909 archive articles — so it pins a direction
(`test_a_front_matter_reference_list_keeps_its_apparatus_out`).

**A paragraph the publisher deposits twice is rendered twice — do not
deduplicate it.** Springer deposits *"Open Access funding enabled and
organized by …"* in `<funding-group><open-access><p>` and again in a back
`<notes>`, so routing front matter makes 108 served and 2,984 archive articles
carry some paragraph twice in `body_sections` (2,844 of the archive ones that
line; the rest a sentence like *"These authors contributed equally"* deposited
in two places). A text-keyed dedupe would decide which deposit is the
article's, and would also drop a sentence legitimately repeated; neither is
this module's call to make silently. Found by the correctness review; measured
by diffing against `main`, a paragraph counted where it occurs more often on the
branch than on `main`. That count is of `body_sections` alone, so it misses the
same shape against the abstract, which PR #256's review found: in **16 archive
articles (0 served)** a paragraph inserted into `body_sections` equals a
paragraph of the article's own `abstract_sections` — a short abstract's
*"Linked article: …"* or *"This article is a Commentary on …"* (Wiley), or a
bare trial registration number, repeated in a front `<notes>` or `<fn>` — and
renders twice under the Abstract heading. Same rule, same reason. (Exact
paragraph equality; two review instruments matching on substrings counted 21
and 22.)

**Front matter renders under the Abstract heading, and that is #279's to
change — do not add a front-only separator.** An untitled section gets no
heading (#30), so the front section's paragraphs follow the abstract's under
`<h2>Abstract</h2>` in the cached HTML. An unsectioned `<body>` already did the
same on `main`, so a front-only boundary would render identical untitled
sections two ways; the maintainer chose to settle body, back and front together
rather than for front alone.

**#231 settled it and deliberately left this standing**, which is why the
issue number here moved and the pinned markup did not. #231's answer is to
recover the heading a container *deposited*, and front matter rarely deposits
one — `<author-notes>` in **25 of 2,444** served blocks carrying prose, front
blocks overall in 12.7% against `<back>`'s 68.2% — while the front element
depositing one most often, `<kwd-group>`, heads no prose this parser routes. So
there is little there to recover, and what is left is a rendering question with
its own blast radius: any answer that closes the abstract moves `html_content`
for every article carrying one (6,870 served), not only for the **2,899 served
and 43,282 archive** articles whose front matter runs on under
`<h2>Abstract</h2>` on this branch. That is #279, and it was filed quoting
3,447 / 47,528 — #231's own pre-change measurement, which pooled unsectioned
`<body>` prose in and predates the front headings #231 recovers. Re-measured on
this branch, body prose runs on under the abstract in 540 / 4,460 articles, of
which 150 / 1,877 carry front run-on too, so the two figures overlap and do
not subtract. `test_front_matter_renders_under_the_abstract_heading_until_279_decides`
pins the exact markup, since the ordering test beside it passes with or without
a separator.

**A container's heading is recovered, not derived** (#231).
`<ack><title>Acknowledgements</title>` is a heading the publisher wrote, and the
`<title>` owner rule (#125, #130) dropped it — rightly as to the *rename*, since
an `<ack>` is not a `<sec>` and must not retitle one, and wrongly as to keeping
it, which is a different question that had not been asked. Do not read this as
a reversal of #116 and #162: those refused to **derive** a value — a footnote
marker from a position, a figure number from an index — and prose
under no heading still gets an untitled section here.

**Keyed on the deposited heading, never on "each child of the container".**
A bare `<p>` *is* a direct child of `<body>`, so a per-child boundary makes one
section per paragraph; and two `<app>` elements inside one untitled
`<app-group>` (none of the 95 served ones carrying prose deposit a heading on
the group) would share a section under a per-child rule while each keeps its
own name under this one. It also needs no list of container elements, which is
the thing #116's and #125's owner rules are both about being unable to complete
by inspection.

**The flush is lazy — do not "restore" flushing on reading a heading.** A
heading's frame does nothing until prose is routed under it; an implicit
section accepts prose only while the frame it was opened under is still the
innermost one, and ends when prose arrives under a different frame. The first
design flushed at the `</title>` and again at the owner's close, and PR #280's
review measured what that cost: every heading titling nothing — a
`<kwd-group>`'s *Keywords* above all — cut the untitled run around it, in 71
served articles (70 of them carrying a `<kwd-group>` heading) and 599 archive
boundaries, **none visible in the HTML**, so `body_sections` moved where no
reader could see a reason. Under the lazy flush `body_sections` moves in
exactly the articles whose HTML does. A frame that titles nothing now leaves no
trace, which is why four of the gate's terms (the float, `section_stack`, the
declined metadata and the `<ref-list>` refusal) are recorded equivalents at the
site: no prose in those positions reaches an implicit section, so a heading
wrongly admitted there could title nothing. The float term is also the second
of two protections keeping an exhibit footnote block's heading out, behind
#238's arm taking it first — each alone an equivalent mutant, their joint one
killed (PR #280's second review). Only the abstract term decides — see below.

**Frames compare by identity, and two sibling containers depositing one
heading stay two sections.** `_HeadingFrame` is `eq=False`, so `builder.heading
is heading` and a natural `==` agree. Compared by value, two sibling `<notes>`
each headed *Author Contributions* would merge; the document deposited two
blocks, and adjacent sections carrying one heading rise from 13 to 22 served
articles against `main`, **all ten new pairs** that shape (classified on the
branch). Do not deduplicate them.

**The gate reads `"abstract"` off the element stack, not the `in_abstract`
flag.** The flag is one boolean over possibly-nested `<abstract>` elements, and
an `<abstract>` inside a float within the article's own (#249's shape — every
one of the 22 served and 158 archive headings the float term refuses is owned
by an `<abstract>`) clears it while the outer one is open. Read from the flag,
the gate would admit the abstract's next section heading over abstract prose
that has fallen to the front implicit section — the one position where this
recovery could produce a wrong value. Measured 0 on both artifacts, so a
direction; the element stack cannot go stale. Since #266 only an `<abstract>`
directly in `front > article-meta` touches the flag at all, so the shape no
longer arises from nesting; the stack read stays as the second protection.

**What titles nothing is measured, and deliberately not counted.** 4,584 of
19,044 served frames (24.1%) and 43,749 of 298,645 archive (14.6%) never open a
section: every `<kwd-group>` (3,153 / 27,351), keywords being modelled nowhere;
an umbrella `<notes>` whose inner container heads its own prose (1,155 /
11,821); an `<app>` whose content is all sectioned (43 / 1,830). None costs the
article anything it had on `main`, and a WARNING on 3,174 of 8,118 served
articles is noise by #235's argument. The umbrella heading is the one genuine
loss among them and is #282. A second `<title>` in one element — the
displacement the type review asked to count, since `hold_footnote_label` counts
a displaced marker at the same measured zero — is part of this population
rather than a population of its own (0 of 173,994 served and 0 of 2,465,840
archive elements carry two), and it costs nothing a reader would miss unless no
prose came between the two headings.

**Two scopes, each keeping a different population out.** With a `<sec>` open
the prose reaches that section, so a heading inside it is still dropped — 206
served and 1,691 archive, `<fn-group>` 85-87% of them and the rest a
`<statement>`, `<def-list>`, `<list>` or `<verse-group>`: #240, whose title
names only the first. And an unsectioned `<ref-list>`'s heading is refused
with its prose (#224) — 6,920 served, 89,246 archive, of the 6,922 / 89,255
`<ref-list>` depositing one, the rest sitting under a `<sec>` — and goes
nowhere, while `to_html`
renders a fixed *References*: #281, filed rather than fixed at the
maintainer's choice.

**`open_container_headings` catches the rarer failure and says so.** One stray
element on the stack makes a frame pop one container late, titling the next
container's prose, and reads zero here — `open_elements` reports it instead.
Only enough stray elements that no later close lands on the owner's depth
strand a frame outright. Both halves are pinned. What keeps a review round's
`<ack>` heading off the host article's competing-interest note is the **push**
being suppressed — the `<title>` arm is an `elif` of the nested-article test —
while the pop's own nested-article guard is a recorded equivalent, kept for
`def_item_stack`'s reason.

**`<floats-group>` is not routed here, deliberately.** It sits in none of the
three containers, so non-float content in it still falls past every branch —
30 runs in 9 served articles (28 in 8 a `<boxed-text>`'s, 2 in 1 a
`<table-wrap-group>` caption's) and 925 in 192 archive (894 in 184 and a
`<fig-group>` caption's 31 in 8) — with #234's empty-heading shape after the
body (3 and 116 `<sec>`). Routing it by document
order would put a *"Research in context"* panel after the back matter, which is
a presentation decision of its own: #253. The tests that used `<front>` as
*the* example of prose reaching nothing now use this shape.

**Blast radius, diffed against `main` in one process over both artifacts**:
prose moves in 3,350 served and 46,737 archive articles, **every move an
insertion** (subsequence in all), 9,332 and 114,549 paragraphs gained;
`html_content` moves in exactly those; `abstract_sections`, `figures`,
`tables`, `references`, authors, metadata, `has_body` and non-empty section
titles move in 0; 0 audit ERRORs either side. Reconciled **per article**
against the tally: the diff exceeds it by 4 served and 30 archive (in 1 and 7
articles), every one an empty paragraph — a front `<sec>`'s `<p>` holding only
an author photo, kept by the sectioned branch's `keep_empty` and skipped by the
renderer. `definition_terms_dropped` falls by 1,441 served and 9,445 archive.

## fulltext — a definition's term is folded in, and the counter is not widened to labels (#228)

**Do not model a definition list, and do not widen
`definition_terms_dropped` to a `<label>`.** Both look like the obvious next
step and both were decided against on measurement.

**Why the term joins the paragraph rather than a field.** A `<def-item>`
pairs a `<term>` with a `<def>` whose `<p>` routes as ordinary prose, and this
module models no definition list — exactly as it models no `<list>`, whose
`<list-item>` contributes no text of its own while its `<p>` becomes a
paragraph. Folding the term in as `"mRNA — messenger RNA"` costs no public
field, no `to_dict` change and no renderer branch, and it is the shape #124
proposes for a footnote marker, so one answer serves three containers. A
`definitions` field on `JATSBodySection` would be a new public shape every
downstream has to learn *and* would move the definitions out of `paragraphs`,
so stored values would move twice for one recovery.

**Why the fold is gated on two predicates rather than done unconditionally.**
`_append_prose` has three outcomes, not two: it files the prose, it refuses it
as bibliography apparatus and counts that, or it falls past every branch with
no counter and no line at all. That third case was `<front>`, which was #230 and
where the measured population of an unfilable term lived. Consuming the term
there would spend it on a paragraph nobody ever sees and leave the new counter
reading zero over the one population it exists to size. **Since #230 routed
front matter** the third case is a `<floats-group>`'s `<boxed-text>` (#253),
and the counter's measured population is exactly the `<def-item>` depositing
no `<def>`, per article: 3 served and 23 archive, with 14,174 and 153,226
folded — both halves instrumented again, and closing on the same totals.

**Three counts close on both artifacts.** Fold plus drop equals the terms that
carry a word: **12,733 folded and 1,444 dropped** against 14,186 − 9 empty
served, **143,781 and 9,468** against 153,256 − 7 archive — the post-#124
figures, both halves instrumented on that revision. (Pre-#124 they read 12,667
/ 1,510 and 142,855 / 10,394; post-#230 14,174 / 3 and 153,226 / 23, as the
paragraph above records.) A table of counters owes that,
and it is what caught #224's archive column summing 136 short of its own total.

**#124 moved the split and the partition was re-measured rather than
re-derived — on both artifacts.** An exhibit's footnote is a destination now,
so a `<def-list>` deposited in a `<table-wrap-foot>` is folded where it used to
be dropped: the served row reads **12,733 folded and 1,444 dropped in 120
articles**, summing to the same 14,177, and the archive row **143,781 and
9,468**, summing to the same 153,249. The archive half was left at its
pre-#124 values through PR #237's review, recoverable only by the arithmetic
this paragraph forbids — and that arithmetic would have been **wrong by 14**,
which only re-measuring showed. Both halves are instrumented counts on that revision — the
fold through `_prefix_pending_definition_term`, the drop through
`definition_terms_dropped` — because arithmetic over a known move of 66 is
exactly the derivation this file tells a reader not to trust.

**Where the drops are is measured at the drop, not inferred from the markup** —
a `<front><abstract>`'s definition list is *folded* into the abstract, and a
region walk over `<term>` elements cannot tell that from a loss. Of the 1,510
dropped in 128 of the 8,118 served articles: **1,441 in `<front>`** (#230 —
**those left this counter when #230 routed front matter**, 9,445 of the archive
drops with them),
**66 in a `<body>` float with no `<caption>` open** (the definition dropped as
exhibit furniture — which is #124's container, and **those 66 left this counter
when #124 landed**: an exhibit's footnote is a destination now, so the served
figure is 1,444 in 120 articles and this paragraph records the measurement as
it was taken), and **3 in `<back>` outside a float** — where back-matter prose does route, so the only way to reach the drop
is to deposit no routable prose at all, and 3 is also the number of served
items carrying no `<def>`. **0** were reached by a second `<term>` displacing
the first. Consuming it on the *refusal* is the opposite
choice for the opposite reason: that loss already has a line, and counting the
term as well would report one loss twice, which is precisely what PR #232's
review had to correct for a `<disp-formula>`.

**Why the counter is a `<term>` and not "a label or term".** #228's own
comment asked for the wider one, on the good argument that a `<fn>`'s `<label>`
is the same kind of drop. Measured by owner, an unfiled `<label>` — one whose
owner is not a formula, a `<fig>`, a `<table-wrap>` or a `<ref>` — reaches
**6,225 of 8,118 served articles (76.7%)** and **86,516 of 97,909 archive ones
(88.4%)**, where each of the four counters it would sit beside fires on a
small minority. A WARNING on three articles in four is noise, and noise is
how the ERROR channel was nearly spent one level up. The owners are also **at
least four** questions with four answers — a numbered `<sec>`'s number (19,462
served), a footnote marker (5,891, #124's), an `<aff>`/`<corresp>`
cross-reference marker (25,332, which #145 resolves rather than prints) and a
`<list-item>` bullet (7,351, presentational). Filed with the full table as
#235.

**"At least four" is meant literally, and the row has two scopes.** Those four
sum to 58,036 against the 62,226 measured, leaving ~4,190 — the largest single
remainder a `<supplementary-material>`'s own label — 2,998 served and 42,901
archive, comparable to `<corresp>` — which no issue names. And the `<aff>`/`<corresp>` row is 25,332 where `jats_parser.py`
states 23,077: the same row under a narrower scope, differing by `<corresp>`'s
2,255 exactly. Both figures were correct and neither named its element set,
which read as a contradiction (PR #236's review); both name it now.

**A stack of pending terms, not a slot.** A `<def>` admits a `<def-list>`, so
definition items nest; held as one value the inner term overwrote the outer
and the inner close cleared it, which is #115 one element family over. The
audit carries `open_definition_items` for the same reason it carries every
other stack: it has a **depth**, and `stuck_flags` is a tuple of names built
by truthiness, so seven stranded items would report as one name. It was
written here as *"its cost is a wrong value rather than a missing one"*, which
does not discriminate — `open_captions`, `open_contribs`,
`excess_text_buffers` and `stuck_flags` itself each document a misrouting too
— and a stranded frame in fact costs one of two **opposite** things: carrying
a word it welds that onto the next paragraph of any kind to arrive, carrying
none it masks the enclosing item's term and suppresses its fold for the rest
of the parse. The diagnostic names both, as `open_contribs` names its own.

## fulltext — the fold is scoped to the definition's own prose (#228, PR #236)

**A pending `<term>` may not be spent on an exhibit's caption.** The fold
hands the word to whatever prose `_append_prose` routes next while the
`<def-item>` is open, and that is ambient routing state rather than ownership.
JATS admits a `<fig>` or `<table-wrap>` inside a `<def>` — `%def-model;` reaches
`%block-display.class;` — and its `<caption>` is the first prose to reach
output, so the term landed on `JATSFigureInfo.caption` / `JATSTableInfo.caption`
and the definition went without it. A *wrong* value in a public field that
`to_html` renders and `FullTextService` caches, silent and uncounted, and a
third way out of the fold/drop partition.

`_DefinitionFrame` captures `len(figure_stack) + len(table_stack)` at the open
and the fold is refused where the depth has grown. Three things about that
shape are load-bearing:

- **A depth, not a flag.** A `<def-list>` sitting *inside* a caption is
  legitimate and common — a figure legend defining its own abbreviations — and
  there the exhibit opened *before* the item, so the depth is unchanged and
  the fold proceeds. A boolean "is a float open?" refuses both directions.
- **Derived from the two exhibit stacks, not from `element_stack` names.** It
  is the same pair `in_figure` and `in_table_wrap` derive from, so the guard
  cannot drift from the routing it guards. A name scan is a second spelling of
  the same question, and this module's own history is of two spellings
  disagreeing.
- **The refused term stays pending and is counted at `</def-item>`**, or the
  scope test trades a wrong value for a missing one nobody is told about.

**The population is empty on both artifacts** — 0 of 14,186 served
`<def-item>` and 0 of 153,395 archive ones hold a float inside their `<def>`
(whole-document walks, so the archive denominator is the unscoped 153,395 and
not the 153,256 the parser sees; a zero over the wider set is a zero over the
subset) — so this pins a direction and not a population, the standing the `<term>`
parent test one arm over is given. "No instance" is not "cannot happen", and
what it prevents is silent, permanent and a corruption rather than a blank.

**A `<term>` that reaches no frame is counted too.** One whose parent is not a
`<def-item>` was read and discarded in silence, so the partition closed only
because neither corpus deposits one — 0 of 14,186 served and 0 of 153,395
archive `<term>` have any other parent. That is a property of the draw and not
of the code, and the routing question (which frame owns this word?) is
separate from the accounting question (did bmlib lose a word?), which is
`_report_zero_authors`' own rule: counting is not parsing. `<index-term>` is
the other JATS parent a `<term>` may have, bmlib extracts none, so counting
one is honest rather than over-reporting.

## fulltext — an exhibit's footnotes, and four rules a later session may want to undo (#124)

**The marker is folded into the note's string, not modelled beside it.** A
`JATSFootnote(label, text)` would keep `"a"` machine-readable, and it is
refused: the sibling Swift port's normative spec
(`doc/cross_platform/jats_parsing.md`) specifies `footnotes: list[string]` with
`"a — text"`, this is the shape #228 settled one container over for a
definition's `<term>`, and neither exhibit model has ever carried
`to_dict()`/`from_dict()` — so a fourth public type would be a new serialisation
surface for a value a consumer can recover with one `split`. The separator is
measured on this population and not borrowed: **2 of 16,947** served footnote
paragraphs already contain `" — "`, against **47** with a spaced hyphen and
**4,133** with a colon. Do not "improve" the fold into a type without the
downstream that needs it and a redraw of that table.

**The caption is asked before the footnote, and the order is a rule rather than
a preference.** A `<fig>` or `<table-wrap>` opened inside a footnote ends the
owner walk on its own, so the two destinations overlap only under a
caption-carrying element bmlib does not model — a `<supplementary-material>` or
`<media>` inside an `<fn>`. Footnote-first files that element's legend as the
enclosing table's note: a *wrong* value where the alternative is a blank.
Caption-first keeps `_append_caption_text`'s standing rule unconditional, that
text inside a caption belongs to that caption's owner and to nobody where the
owner is unmodelled. Measured **0 of 8,118 served and 0 of 97,909 archive**, so
it pins a direction and moves nothing stored — and it was a *surviving mutant*
before it was a decision, both orderings passing the whole suite until
`test_an_unmodelled_captions_legend_is_not_the_tables_note` was written for the
overlap.

**`_owning_exhibit_footnote` takes an `including_self` switch because two
different questions ask it.** Prose asks *"are my ancestors a footnote of an
exhibit?"* and takes the strict-ancestor slice, `element_stack.pop()` sitting at
the end of `endElement`. `</fn>` asks *"which exhibit is this footnote's?"*,
where the closing element **is** the container — and a `<fig><fn>` has no other,
so the strict slice answers `None` for exactly the shape a figure deposits and
the unspent marker goes uncounted there. Collapsing the two passes every table
fixture, `<table-wrap-foot>` being an ancestor of the closing `<fn>` either way.

**`<fn-group>` is a member of `_EXHIBIT_FOOTNOTE_CONTAINERS` in its own right,
and it is spec-driven and unexercised — the comment says so rather than
implying a population.** **0 of 8,118 served and 0 of 97,909 archive articles
deposit an `<fn-group>` inside an exhibit at all**, which is the opposite of
what five files said before the draw was taken. It is kept because removing it
is not free: JATS models it `(label?, title?, (fn|p)+)`, so a loose `<p>` may
sit directly in the group, and in a `<fig>` — which has no foot element and may
carry no `<fn>` — nothing else in the walk's path answers. Removing it passes
every fixture that does not deposit that exact shape, which is why one does.
Its own `<label>` is still dropped by the rule #116 set — #235's, noted there
by PR #239's review — and its own `<title>` by #125/#130's, the heading now
counted (#238, the entry below), where this
paragraph first said the residual was *"not worth filing"* on a zero that was
measured for the `<fn-group>` alone: a `<table-wrap-foot>`'s heading is
deposited 7 times in 4 of 97,909 archive articles.

**The nesting rules stand on their argument, not on a draw.** No exhibit opens
inside another's footnote in either artifact, so requiring the container
*before* the exhibit pins a direction. It is kept because what it prevents is
silent and permanent, and because the sibling port shipped the opposite: routed
on a parser-wide footnote depth, the counter stands at the outer table's depth
while an inner `<table-wrap>` is parsed, and the inner table's cell `<p>` is
rendered twice, once in the cell and once below it (bmlibrarian_lite#173). The
sibling port **fixed** #173 before this was written — `inInnermostExhibitFootnote`
is its shipped routing and the depth survives only for the unwind audit — so
read the depth account as what that port shipped once, not as what it does
(PR #237's review).

**A cell ends the owner walk, and that arm is not optional.** JATS admits an
`<fn>` inside a `<td>`, and without it the walk sets `saw_container` on that
`<fn>` and keeps going outward to the `<table-wrap>` — while `characters()`
has already delivered the same text to `append_cell_text`, which is gated on
`in_cell` alone. The note is then rendered twice, in the cell and again in the
footnote block, which is bmlibrarian_lite#173's own symptom reached by a
different route and the exact invariant the `<p>` branch exists to hold. The
module solves the same collision for a formula in a cell by *withholding* the
cell text until one rendition is chosen; a footnote has no such hold, so the
walk refuses and the cell keeps what it always had. Measured **0 of 8,118
served and 0 of 97,909 archive**, so it pins a direction — and it shipped as a
live double-print through a first round of review, caught only by asking what
each child of an `<fn>` does rather than by any fixture.

**A displaced footnote marker is counted, never overwritten.** The `</label>`
arm assigned `pending_footnote_label` directly, so a second `<label>` in one
`<fn>` put the second marker on the first note's prose with nothing counted,
and an **empty** one erased a good marker outright — `""` being the slot's
absent spelling, `</fn>` then had nothing to give back either, so the note
rendered unmarked against a body still reading `12.3a` with no line at any
level. That is the `<term>` arm's own defect one container over, forty lines
down in the same method, whose comment already says why: *"a rule resting on a
remembered content model is the rule this module keeps being caught by"* —
expat validates no content model, and `(label?, …)` makes a second `<label>`
invalid rather than ill-formed. `hold_footnote_label` makes the class the sole
writer of its own slot and returns what it displaced. Measured **0 of 8,118
served and 0 of 97,909 archive** `<fn>` carrying two labels; an empty `<label>`
alone is deposited (3 served, 11 archive) and costs nothing, there being no
marker to displace.

**Do not tell a consumer to split a note on the separator.** `" — "` is also
`_DEFINITION_SEPARATOR`, and #228's fold runs first, so a `<def-list>` in a
`<table-wrap-foot>` emits `"BMI — body mass index"` with no marker at all:
**68 of the 16,935 notes this parser files, in 10 of the 8,118 served
articles**. The separator was chosen honestly — 2 of 16,947 *deposited*
paragraphs contain it, against 47 with a spaced hyphen and 4,133 with a colon
— but that is a measurement of the deposit and the advice is about the
*emitted* string, which is the population a first cut did not look at. The
em dash stays: changing it would break the one thing that is right about it,
and the fold's own collision is the same string by construction, so no third
separator removes the ambiguity without also removing #228's.

## fulltext — a footnote block's heading and image are counted, not folded (#238)

**The two drops stay.** A `<table-wrap-foot>`'s or exhibit `<fn-group>`'s own
`<title>` is refused by the `<title>` owner rule (#125, #130) — bmlib models no
container that carries a heading, and that rule is what stops an `<fn-group>`'s
title renaming a section — and a `<graphic>` owned by the footnote matter is
refused by `_graphic_owner`'s opacity (#127), which keeps a nested supplement's
image off the figure enclosing it. Each is counted and reported once per
article at WARNING (`footnote_headings_dropped`, `footnote_graphics_dropped`),
which is `refused_apparatus_prose`'s rule for a loss the module chose. The
issue's own suggested resolution.

**Folding the heading in is refused, on shape and not on population.** #124
folds a marker into its note and #228 a term into its definition, each into the
one string it belongs to. A heading belongs to the *block*, and
`footnotes: list[str]` is a list of notes: folded as its own entry, *"Note:"*
is indistinguishable from an unmarked note; welded onto the first note it
reads `"Note: a — A note."` and the `split` the #124 decision promises hands
back `"Note: a"` as the marker. Both are a *wrong* value where the alternative
is a blank, the preference #116 and #162 settled. A `footnotes_title` field
would be a new public shape for a value measured **0 of 8,118 served** and 7 in
4 of 97,909 archive articles; reopen it with the downstream that reads it.

**The image counter is scoped to the footnote matter's own `<graphic>`, not to
every one inside it.** The deposit survey read 329 footnote-matter images in
the archive: 319 in 70 articles owned by an `<inline-formula>`, which is #175's
population; 3 in 2 owned by a `<boxed-text>`, dropped wherever the box sits;
and 7 in 4 owned by the `<fn>`. An ancestor test pools all three under #238's
name and hands #175 a counter it never asked for; every owner outside the
three sets is #244's residual. The heading counter is keyed on the block's
own `<title>` *and* on the owner walk finding an exhibit, for the matching
reason, and the two guards keep different populations out: the parent a
`<list><title>` inside a note, the same drop as one in body prose; the walk
every `<fn-group>` heading belonging to no exhibit, of which an unsectioned
`<back>`'s is a container's — #231, since answered: it now titles that
container's own section rather than being dropped, so this counter's exclusion
is what keeps the *exhibit's* heading out of that rule and not merely out of
this count — and a sectioned one is #125's own residual (#240). Four documents attributed the second exclusion to the parent test,
which cannot make it — `fn-group` *is* in the set — until PR #239's review.
Every exclusion is pinned; the mutants that widen any die to exactly one
fixture each.

**The image counter counts deposits, and an empty deposit costs nothing on
either.** An `<alternatives>` pair is one image in two encodings, transparent
to the owner walk, and reaches the arm twice, so the counter reads 2 — the
unit the deposit survey counts and the unit every `<graphic>` figure here is
in — and the line names it, *graphic deposit(s)*, rather than claiming two
images are missing. Counting per group would need handler state (which
`<alternatives>` has already counted), for a number that reaches a log line
and no stored value, and would put the counter and the survey in different
units. Re-tallied after the guards landed: none of the archive's 7 deposits
sits in an `<alternatives>` and every one carries an href, so the two
readings agree on this draw and the unit is chosen on shape. An empty `<title/>` or an href-less `<graphic/>` is not
counted: nothing was read, so the line would state a loss that did not
happen — `offer_graphic`'s rule for the same deposit one branch up and
`hold_footnote_label`'s for an empty marker. The first cut counted both (PR
#239's review); none of the archive's 7 headings is empty, so the tally did
not move.

**Two counters rather than one**, because the two losses call for different
actions, each may be answered separately later, and a shared counter left
reading only the other half would be `_COUNTER_DEFINITIONS_VERSION`'s scar —
a published figure that changes meaning without changing.

## fulltext — a cell's text is isolated at the buffer, not held in `characters()` (#243, #245)

**Do not replace the `td`/`th` membership of `_TEXT_ACCUMULATING` with a test
in `characters()`.** That is the issue's own suggested resolution, mirroring
the formula hold three lines up, and it is the narrower fix for a rule that has
four routes. Raw character data and an inline run merging back (`<italic>`,
`<sup>`) are reached by it. An `<xref>` is not: it *replaces* its text with a
link built from the popped buffer, and the arm's own `text or "Figure"`
fallback then fires, so emptying that buffer leaves `'[Figure](#f1)'` in the
paragraph — an **invented** label where a real one stood, which is #162's own
symptom and worse than the blank it would replace. Nor is a formula: its arm
appends the one rendition it chose through its own `_append_text`, which
`characters()` never sees. Enumerating the arms that merge is the list #116
established cannot be completed by inspection, so the argument is about the
fifth route nobody has found and not about these four; the membership answers
an arm added later as well.
`test_a_cross_reference_in_a_cell_does_not_reach_the_paragraph` is the fixture
that separates the two remedies — of the new fixtures it is the only one whose
assertions differ under the rejected hold.

**The two members accumulate so that their children have somewhere to merge,
and the buffer is then discarded.** A cell fills
`_TableBuilder.current_cell_text` from `characters()` directly, so its buffer
carries nothing any arm wants: it exists to be what every child that *does*
merge back merges into, and `</td>` pops it and drops it. One arm consults it,
and only for emptiness — `</td>` tests it to decide whether an unmodelled cell
lost anything (#245). Its *content* is read nowhere, which is the claim that
matters and the one an earlier draft of this entry overstated as "no arm reads
it".

Accumulating in order to discard is not by itself unusual here: `<sec>`,
`<abstract>`, `<caption>`, `<def>`, `<list-item>`, `<person-group>`,
`<element-citation>`, `<alt-title>` and `<kwd>` all take a buffer no arm
consumes, two of them documented as such in this very module. What is
particular to a cell is *why* — its children route to a builder rather than to
the article.

**The membership needs one exclusion of its own, and it is explicit rather
than inherited.** `td`/`th` are not in `_INLINE_ELEMENTS`, so
`_inside_mixed_citation()` was the single remaining path by which a cell's
buffer could merge, and that helper is a bare ancestor test by design (#146).
Left to it, the drop would have been guaranteed by the absence of an `<array>`
or `<table-wrap>` under a `<mixed-citation>` rather than by the code: where one
appeared, the cell's text would reach `JATSReferenceInfo.citation` **and** the
cell — #243's own splice in a public field, plus the doubled rendition
`_FORMULA_PARTS` exists to prevent — and for the unmodelled half
`cell_text_dropped` would report content missing from an article that was
sitting in a public list. So the pop carries `not is_cell` beside the terms
`_FORMULA_PARTS` and `_UNDIVIDED_NAME_ELEMENTS` already earn. Measured 0 cells
under a `<mixed-citation>` over both named artifacts, so it pins a direction.

**The paragraph reads `'Beforeafter.'` — of the cells — and neither the
missing space nor what else an exhibit holds is a defect here.** A block
merged into a sentence welds without a space either side; that is
`_pad_as_deposited`'s known gap and issue #147's open question, identical for a
`<disp-formula>` deposited the same way. Fixing it in this arm would answer it
for one of the two shapes and leave the module with two spacings for one rule.
And the sentence is clean of cells, not of exhibit internals: an `<alt-text>`,
`<attrib>`, `<long-desc>`, `<object-id>`, `<copyright-statement>` or
`<copyright-year>` accumulated nowhere and still welded in, measured at 537 of
8,118 served articles and filed as #248 beside #241 — answered since, see the
next entry. Do not read the `'Beforeafter.'` claim wider than cells.

**An `<array>`'s cell text is dropped, not routed back to the prose** (#245).
The tempting "fix" is to keep the old splice where no `_TableBuilder` is open,
since nothing else carries that content. It is wrong for this module's
standing reason: the splice is a run-together string the publisher never wrote
— `'…outcomes.CharacteristicValueAge*(year)73.3(7.05)…'` — and a blank beats a
wrong value (#116, #162, and #224's `<ref-list>` refusal). The drop is counted
instead (`cell_text_dropped`), and modelling `<array>` is filed as its own
question. Measured: 355 cells in 8 of 8,118 served articles, 173 of them in
3 articles where the splice was visible at all and the other 182 in 5 where
the text was already being discarded.

**The counter is keyed on no builder being open, which is narrower than "no
table received this cell", and that scope is deliberate here rather than
overlooked.** An `<array>` deposited *inside* an open `<table-wrap>` routes
into that builder, splicing a phantom row into a table the publisher never
wrote that way and taking the silent branch. It is pre-existing, measures 0 of
8,118 served and 0 of 97,909 archive articles, and is filed as #247 rather
than fixed alongside — so "every one is an `<array>`'s" describes what the arm
has seen and not where an `<array>` may sit.

## fulltext — an object's metadata is declined, an attribution is routed (#241, #248)

**Do not "complete" the fix by discarding `<attrib>` with the other four.**
That is both issues' own suggested resolution, and it is right for
`<alt-text>`, `<long-desc>`, `<object-id>` and `<permissions>`, whose text
nobody typesets as a sentence of the article. It is wrong for `<attrib>`,
which is printed: an interview quote's `"(P2, CP)"`, a figure's `"Source:
Authors' elaboration."`, a table's abbreviation list. And `main` was already
losing most of it in silence — a quote or exhibit standing in a `<sec>` put its
attribution in the section's unread buffer — so discarding the rest would have
made a partial silent loss total: of the archive artifact's 5,266 quote
attributions 3,844 (in 217 articles) were lost that way and 2 more with no
buffer open, against 1,331 (in 94) welded into a sentence and 89 in cells.
Routing was chosen over
discard-and-count once those numbers were in. **Count every text-bearing
element when sizing this**: a first cut counted only attributions with text of
their own, missed those whose text sits wholly in an `<italic>` or `<xref>`, and
put the population at 5,072.

**An `<attrib>` routes as a `<p>`, once what it credits and where it stands
have been asked.** Through `_append_prose` a quote's attribution is the
paragraph after the quote and one in a `<table-wrap-foot>` a table note via
#124's owner walk. Ahead of that, in order: under a `<mixed-citation>` or an
`<xref>` it is that element's text (merged at the pop, so routing it again
stored it twice or, under an `<xref>`, left the label empty for `"Figure"` to
be invented); an exhibit's own attribution is that exhibit's note (below);
under declined metadata it is declined; and in a table cell it is the cell's
text — `characters()` holds it already, and for an `<array>`'s cell it goes back
to the buffer so #245's `cell_text_dropped` counts that cell rather than a
paragraph being filed out of it. **The cell walk ends at a `<table-wrap>` and
not at a `<fig>`**, because `characters()` offers text to the innermost open
*table*: a figure in a cell leaves its contents in the cell, while a table in a
cell takes them. Ending at both counted an attribution sitting in the cell as
lost (found by mutation). An attribution that reaches nothing after all that —
one owned by an unmodelled element inside a float, say — is counted
(`attributions_dropped`, WARNING), where the `<p>` beside it is not:
`formulas_dropped`'s precedent for content routed for the first time. An
exhibit's attribution — or its image's, the parent being walked past a
`<graphic>` as `_graphic_owner` walks — would reach neither destination that
method offers inside a float, so the arm files it among that exhibit's
`footnotes`, which render below it. The parent and not the ambient
`current_figure`: inside a `<fig>` every descendant sees a figure open, and a
nested `<table-wrap>`'s attribution would become the figure's note
(`test_an_attribution_in_a_table_nested_in_a_figure_is_the_tables`; a
`<table-wrap>` directly in a `<fig>` is deposited once in the served artifact).
`footnotes`, not `caption`, because an attribution sits below the exhibit where
its notes are printed, and the caption is what a direct-child `<caption>`
deposits (#123). Beside `keep_empty=False`, **it spends no pending footnote
marker or definition term**, because an image credit inside a note's `<p>`
closes before that `<p>` and took the marker — `['a — Credit: X.', 'Adjusted
for age.']`, the body's `12.3a` pointing at the credit. **Except where the
credit is the whole of the note**: then `</fn>` folds the marker into the first
credit (`_FootnoteHolder.unmarked_credit_slot`), which is what `main` stored;
giving it back left an unmarked note and a WARNING saying no prose was filed.
Every shape in this paragraph and the one above was found by PR review or
mutation at 0 measured population. **Do not "tidy" an image credit inside a
caption's or an abstract's `<p>` into place**: routed, it lands ahead of the
paragraph and reorders the one string (`'G src Cap end.'`), merged in place it
welds mid-sentence, and a nested `<p>` has always done the first — issue #252
is the choice, and it should serve both. The accounting closes: of the archive's 6,343 `<attrib>`, 5,378
become paragraphs, 677 figure notes, 192 table notes, 89 stay in their cell and
7 are empty. Figure and table notes equal the diff's insertions to the unit on
both artifacts, and so do paragraphs on the served one; on the archive the
prose tally exceeds inserted paragraphs by 20, every one traced (an enclosing
paragraph that already held the attribution alone, or arbitrary pairing of two
empty paragraphs).

**Three routes carry metadata into the article, so there are three guards.**
Membership of `_TEXT_ACCUMULATING` isolates every child that *merges* — #243's
argument for a cell. It cannot stop a child that *routes*: a `<p>` inside
`<license>` (modelled `(p)+` before `<license-p>`) goes through its own arm to
`_append_prose` whatever buffer surrounds it, so that method refuses prose
under this metadata. And a cell is written by `characters()` and by the formula
arm directly, bypassing every buffer, so both go through `_offer_cell_text`.
**The two that looked redundant are the `_append_prose` refusal and the formula
half of `_offer_cell_text`**: both measured 0 outside `<article-meta>` (all 19
archive `<p>` in a `<permissions>` sit there, where the paragraph fell past
every branch anyway; no formula sits in any member). Do not remove them on
that strength — nothing else closes either route — and **the first is a
population since #230 routed front matter**: it is now what keeps those 19
licences out of their articles' prose. The `characters()` half of
the cell guard is not redundant at all: 67 served and 462 archive cells.

**`_prose_reaches_output` mirrors the refusal, and on its own that is an
equivalent mutant — but its protections differ by consumer.** For the
definition fold, the refusal running ahead of the fold is a second, independent
protection: removing the mirror and moving the refusal below the fold together
redden `test_a_definition_term_is_not_spent_on_a_refused_paragraph`. For the
`<disp-formula>` counter the explicit subtraction in the arm is **the**
protection: in a section the mirror is what makes the predicate answer `False`
at all, but in a float or in `<front>` it answers `False` whatever the mirror
says, so only the subtraction stands between a declined formula and a WARNING
claiming a loss. A first cut called the mirror and the subtraction "one
protection, so removing both is equivalent", which was true only of the
sectioned fixture; the in-float fixture now kills that pair. The mirror stays
because a predicate named "would this be filed?" that answers `True` where
nothing is filed is the lie the mirror exists to prevent.

**Declined metadata adds to no counter of its own**, unlike `cell_text_dropped`
or `refused_apparatus_prose`. Those count content the article carried; this is
a text alternative, an identifier and a licence. The `<alt-text>` is measured
almost entirely as placeholders (`"Fig. 1"`, `"Image 1"`, a DOI), and a line
reporting that bmlib declined `"Image 1"` would tell nobody about a loss. **That
is not true of every member, and the decision does not rest on it being so**:
5 of the 7 served `<long-desc>` are genuine descriptions, and 5 served figure
`<permissions>` inside a `<p>` are a stock-photo credit. On `main` those welded
into the sentence the figure interrupts, so declining them replaces a wrong
value with a blank; routing them as `<attrib>` is routed is #251, which needs a
rule telling a per-image credit from 53 served tables' publisher licence line.
(An invalid `<def-list>` inside a `<license>` still reaches #228's term counter,
which counts terms, not metadata.)

**Two ancestors keep the metadata's text, on every route, and under either the
parse is `main`'s** — a third, NLM 2.x's `<citation>`, joined them with #390
and keeps it only where the citation is typeset, an element-only one's buffer
being discarded whole (0 in the served back-files; see the #390 entry). Under a
`<mixed-citation>` it merges, #146 having settled
that every descendant is the citation's text; whether an `<object-id>` there is
printed (arguably) or an `<alt-text>` is (no) is not something a zero
population decides. Under an `<xref>` it merges too: an `<xref>` replaces its
text with a link label and invents `"Figure"` for an empty one, so isolating
the `<alt-text>` of an image that *is* the reference turned `[Figure 1](#f1)`
into `[Figure](#f1)` — an invented label, #162's symptom, found by PR review.
The price is `main`'s weld where an `<xref>` holds text *and* an image
(`[Fig. 1icon](#f1)`). No member lands in either place in the two artifacts.
**"Every route" is the load-bearing half.** The first cut kept the exception at
the buffer pop alone, and a table cell — filled by `_offer_cell_text` with no
buffer between — lost `See Figure 1` to `See` while this entry said `main`'s
parse was unchanged (PR #250's second review). `_inside_declined_metadata`
answers for every route and **walks from the root**, the first claimer or
member met deciding: two independent `any` tests would keep the text of an
`<xref>` *inside* a declined `<alt-text>`.

**A formula's image `<alt-text>` is a third keeper, as a field and not a
merge.** Declining every `<alt-text>` took it out of the formula's buffer, so an
image-only formula whose deposit spells it out rendered `'where is the rate.'`,
and a labelled display one nothing at all, its `(1)` with it.
`_FormulaFrame.alt_text` is read only where no LaTeX renders and the buffer is
empty. Do not
simplify it to merging the `<alt-text>` back under a formula: a MathML formula
carrying an image as well would then print one expression twice
(`'where xalpha is.'`, `main`'s weld), the outcome `_FORMULA_ELEMENTS` exists to
prevent. 0 in both artifacts.

**Not used for `<img alt>` either.** That is #173's decision, and the
measurement posted there cuts against it on the bytes this parser is fed: 2,390
of 2,491 served figure-level `<alt-text>` are placeholders. A `<graphic>`-level
one is 99% descriptive, but only the archive rendition deposits it.

## fulltext — an exhibit with no `<label>` gets no fallback search (#162)

**Do not add a descendant search when an exhibit carries no direct-child
`<label>`.** It looks obviously right — the corpus appears to say 7 exhibits
"carry a label only indirectly" — and it is refuted by 100% of that
population.

The appearance comes from the instrument. `exhibits_with_descendant_label`
counts an exhibit holding **any** `<label>` in its subtree, so
`descendant - direct` is the set a descendant search would *fire* on, never
the set carrying its own label indirectly. Printed as `PREMISE VIOLATED`, that
difference read as seven exhibits losing a label they had.

All seven were fetched from Europe PMC (2026-09-02): `PMC12011025`,
`PMC12111618`, `PMC12115352`, `PMC12149983`, `PMC12154067`, `PMC12159547`,
`PMC12177175`. **That fetch is no longer what this rests on** (#164): the
sampler records `unlabelled_exhibit_label_owners` per row, so the corpus now
holds the owners as well as the counts — **9 `<fn>` and 67 `<list-item>` over
those seven exhibits, in those same seven articles** — and `print_report`
prints them in section 1 instead of pointing a reader at `label_parents`,
which pools every exhibit in the draw and buries them among its 330 `<fn>`
and 225 `<list-item>`. Re-derive the refutation from
`tests/data/jats_exhibits.json` rather than re-fetching for it. Every one is a
`<table-wrap>` carrying **no `<label>` and no `<caption>`**, and every label
below it is a `<table-wrap-foot><fn>` marker
(`*`, `**`, the empty string) or a `<list-item>` bullet inside a cell (`1.`,
`-`, `•`) — the two containers #116 was about, and the two a depth counter
mis-assigns 561 labels from across the same 997 articles. A descendant search
would have corrupted **7 of 7**. Four of the seven are deposited under ids
their publisher reserves for an unnumbered table (`array1`, `array2`,
`utbl0001`), so the missing label is the deposit's intent.

So the parent rule's premise is **neither refuted nor confirmed** by the
committed corpus: deciding it needs a rule for which of an exhibit's
descendant labels *would* have been its own, and that is the rule under test.
It stands on its argument, and the sampler now prints the two populations it
can support instead of the verdict it cannot — but only the half it cannot.
`direct` is a subset of `descendant` by construction, so a zero difference
*does* prove no exhibit carries its label indirectly; that direction is kept,
phrased as what was measured rather than as `PREMISE HOLDS`, because removing
it left the report with no content-level line that changes between draws. The
`<caption>` section has the identical asymmetry, and its equality on the
recent corpus (6,938 / 6,938) is the measured result certifying #123's
premise, not the coincidence an earlier draft called it.

What the counters *do* support is why `to_html()` changed: 121 exhibits of
7,058, in 83 of 997 recent articles, carry no `<label>` of their own, and each was
given an invented `Figure {i + 1}` / `Table {i + 1}` — worse than a blank for
#116's own reason, since the invented number is the *index* and so collides
with a real one. Pinned by
`test_jats_parser.py::TestAnUnlabelledExhibitIsNotGivenANumber` and
`test_jats_exhibit_sampler.py::test_an_exhibit_with_no_label_of_its_own_is_a_measured_population`.

## fulltext — importable on a core install (#64, PR #66)

**docs/ARCHITECTURE.md argues this one in full**, under "Optional dependencies guarded
at the call site". What it omits:

- **Both halves of the fix stay, and the reason is counter-intuitive — read
  the mutation table in
  `docs/superpowers/specs/2026-08-08-fulltext-import-without-httpx-design.md`
  before removing either.** They overlap: once httpx moved into
  `FullTextService.__init__`, restoring the eager re-export gated nothing and
  **no test failed**. The deferral's own contribution is that
  `import bmlib.fulltext` never loads `service`, so no future top-level import
  there can gate the parser, models or segmenter again;
  `test_importing_the_package_does_not_load_the_service` isolates it, written
  *because* mutation testing found nothing else did.
- **`_http_get` had no test at all** until that review — all ~45 tests in the
  file patch it, so replacing its body with `raise AssertionError` left the
  suite green. `TestHttpGet` covers it now.
- **`fulltext = ["httpx>=0.25"]` is httpx only**; `pdf` stays separate (a
  ~20 MB wheel for anyone who only wants JATS).
  `test_the_extra_the_error_message_names_is_a_real_one` reads
  `Provides-Extra` from the installed metadata, so the message and
  `pyproject.toml` cannot drift apart.

## fulltext — the exhausted-chain report (#67, PR #69)

- **The warning belongs outside the `if abstract_only is not None:` branch,
  and that placement is the whole fix.** Inside it, the *more* complete
  failure was the quieter one. Mutation testing confirms it: putting the
  warning back inside the branch — the original bug — fails two tests.
- **Faults and absences are counted apart, and that is the discrimination
  the report exists to make.** `N attempts failed (ConnectError)` is a lost
  network; `N sources had nothing` is an ordinary paywalled paper; a
  `TypeError` among the faults is a bug. A single count could not say this.
- **The first cut still printed the reassuring line during a total outage,
  for two reasons worth remembering.** (1) Both resolvers reported an HTTP
  failure by *returning* `(None, None)` — which is also what an empty result
  set returns — so a 503 incremented nothing. A swallowed exception is not
  the only way a tier goes wrong; anything reporting failure in the same
  shape as absence has this bug. (2) `FullTextError` was raised alike for
  `Unpaywall HTTP 503` and `DOI not found in Unpaywall`. Hence
  `FullTextUnavailableError`, and hence `note_absence()`.
- **The counter says *attempts*, never tiers.** `_try_known_sources` records
  once per fetcher-supplied source, so it is not bounded by the chain's eight
  tiers — "9 tiers raised" was emittable from a run that attempted four.
- **`_download_and_cache_pdf`'s *download* half is deliberately not wired to
  the counter.** All three call sites return immediately after it, so a
  recorded failure could never be reported; threading it would be dead
  plumbing that reads as coverage. A comment at the handler says so, since
  the other eight swallowers were wired. This is not the same as saying the
  failure goes unreported — #68 gave that half its own keyed one-shot
  warning, which is a separate channel from the exhaustion report and reaches
  the operator on a run that otherwise succeeds. See the #68 entries below. Its *cache-write* half was
  split out into `_save_pdf_to_cache`: an unwritable directory is not a
  download failure, and folding the two left a PDF-only corpus with no cache
  warning at all.
- **`_resolve_pmc_id_via_idconv` takes `failures` as *optional*** because of
  its fourteen direct callers in the tests, which have no report to feed it.
  Not "because it swallows its own exceptions": Tier 0 swallows too and takes
  the parameter as required.
- **A successful retrieval emits no *exhaustion* warning** — pinned by two
  controls, one where nothing fails and one where an attempt fails and a
  later tier recovers. The narrow wording is deliberate: a success may still
  warn about an unwritable cache or an unextractable PDF.
- **A 404 is an absence from an *article* endpoint and a fault from a
  *search* endpoint.** Europe PMC answers "no such paper" with HTTP 200 and
  an empty list, so a 404 on the search path means the API moved; on an
  article path it means the paper is not there, which for a stored fetcher
  URL is ordinary staleness. Three of the four article fetchers called it a
  fault until review caught it.
- **`describe()`'s wording is pinned at its source**, not only through a tier
  chain. It is a documented interface — the manual tells operators to grep
  for it — and asserting it through `fetch_fulltext` left the singular branch
  untested and the counts matched by substring, where `"13 attempts failed"`
  satisfies `"3 attempts failed"`.

## fulltext — the cache is written atomically (#70, #71, PR #74)

**The helper itself now lives in `bmlib/_atomic.py` as `atomic_write()`**,
promoted out of `fulltext/cache.py` by #73 when `templates/` turned out to
need the identical publish. Everything below still holds of it word for word
— that is the point of having promoted it rather than copied it — and every
test named below still lives where it did. What the promotion added is
`tests/test_atomic.py`, which pins the few guarantees that belong to the
helper rather than to either call site: the 38-character temporary-name
overhead the cap below is arithmetic over, and the exception the caller gets
back.

Each of these looks like a line worth simplifying, and each re-opens the bug.
All are pinned by a named test in `test_fulltext_cache.py` /
`test_fulltext_service.py`, and every one was verified by mutation — review of
the first cut found two bullets here whose named test did not exist, and one
whose stated reason was wrong, so the claim is meant literally.

- **The `os.fsync()` before `os.replace` is not durability theatre.** Under
  delayed allocation the `write(2)` that `flush()` issues *returns success* on
  a disk about to fill; the blocks are allocated at writeback and ENOSPC
  reaches userspace only at `fsync`. Without it `os.replace` publishes a file
  whose blocks were never written, which is #70 again one layer down. The
  `flush()` is needed for a separate reason — `os.fsync` acts on the
  descriptor, so anything still in Python's `BufferedWriter` is not covered.
  Removing the two lines fails four tests. Note what those four *can* pin:
  delayed allocation is not observable from userspace, so they assert that
  `os.fsync` is called, not the kernel behaviour making it necessary. A
  refactor reaching the same guarantee via `O_DSYNC` would break them while
  being correct.
- **The temp file's name carries a UUID — but not for the reason first
  given.** Two processes cannot interleave into one temp file: `O_EXCL`
  already stops that. The real hazard is that the loser of the race runs the
  cleanup handler and unlinks the *winner's* in-flight file, whose
  `os.replace` then fails with `FileNotFoundError`, leaving neither writer
  having cached anything. Mutating the UUID to `os.getpid()` survived the
  whole suite *and* ruff until
  `test_two_writers_racing_on_one_article_do_not_destroy_each_other` was
  added.
- **The mode is `0o666` filtered by the umask, not `tempfile.mkstemp`'s
  0600 — and not `0o644` either.** A cache directory shared between users
  otherwise breaks silently: the second user cannot read what the first
  cached, re-fetches everything, and replaces the file with one the first then
  cannot read. `0o666` is what `write_bytes` requests, so the umask does the
  narrowing; the first cut requested `0o644`, which is the same bug a step
  smaller — it drops the group-write bit a umask of 002 grants, which is
  precisely the shared-group case, and it made the pinning test fail under
  that umask while passing under 022.
- **`os.open` adds `O_BINARY` where the platform has it.** Windows only, and
  a no-op elsewhere via `getattr(os, "O_BINARY", 0)`. Without it the CRT opens
  the descriptor in text mode — `os.fdopen(fd, "wb")` cannot undo that, since
  only `io.FileIO`'s path-opening branch sets the flag — and every LF in a
  cached PDF is written as CRLF, which is #70's own failure mode restored on
  one platform. The `PDF_MAGIC` fixture carries LF and CRLF bytes so the
  round-trip assertions are able to see it.
- **The cleanup's `unlink` is itself guarded.** `missing_ok=True` covers only
  `ENOENT`; an unlink failing for any other reason replaces the original
  exception, and that exception is what `FullTextService` interpolates into
  the one warning an operator sees — reporting a full disk as a permissions
  problem.
- **`sanitize_identifier` truncates its readable prefix.** The temp name is 38
  characters longer than the entry's, which lowered the effective `NAME_MAX`
  ceiling to ~217 and made a long identifier fail a write a bare `write_text`
  had completed. That per-article fault then tripped the once-per-service
  "nothing is being cached" warning — untrue, and it silences the
  directory-wide fault that warning exists to report. The prefix is only there
  to be read; the hash over the whole raw identifier carries the collision
  guarantee.
- **`save_html`/`save_pdf` raise rather than swallowing.** Both
  `FullTextService` call sites already report a failed cache write (#67), and
  a caller told nothing would believe the article was cached. Both docstrings
  carry a `Raises:` section, because for a direct caller this is a real change
  and not a relocation: under delayed allocation `write_text` *returned a
  path* in exactly the case that now raises.
- **#71's guard is `except Exception`, and narrowing it restores the bug.** A
  decode failure is only the shape #71 was reported in; a cached file the
  process cannot read raises `OSError` instead. Mutation testing found the
  first cut *survived* narrowing to `UnicodeDecodeError` — the extra test
  (`test_an_entry_that_fails_for_any_other_reason_falls_through_too`, which
  puts a directory where the file should be, so it raises for root too) exists
  because of that.
- **The guard reports the exception *type*, not just its message.** The same
  reason `_TierFailures` does: a `TypeError` printed under a sentence about an
  unreadable file reads as a bad cache entry rather than the bmlib bug it is,
  and a bare `OSError()` renders as an empty pair of brackets.
- **The unreadable file is not deleted — it is moved aside.** Deleting a
  user's data on a read error is a larger action than the bug asks for, so a
  failed re-fetch must leave the evidence. But leaving it *in place* does not
  work: the first cut justified that on "a successful re-fetch overwrites it",
  which holds only when the chain returns JATS full text. An article served as
  a PDF writes `pdfs/` and never touches `html/`, and since the undecodable
  HTML entry is read *first*, it hides the freshly cached PDF behind it — the
  article then warns and re-downloads on every run, forever. `quarantine()`
  renames it to `.corrupt`: out of the lookup path, still on disk. Only
  entries that actually fail to read are moved, pinned by a negative control.
- **`_remove` handles an entry that is not a regular file.** The corrupt shape
  the #71 test itself constructs is a directory standing where the file should
  be, and both documented ways to clear it failed on it: `delete()` raised and
  `clear()` skipped it silently, while the warning told the operator to go and
  delete that file.
- **That warning is per article, where the *write* warning is once per
  service.** An unwritable directory is a property of the directory; an
  unreadable file is a property of that one file. Pinned with two *different*
  corrupt articles rather than two runs over one, since a run now heals the
  entry it could not read. It is also not counted on #67's exhaustion report:
  the cache is not a retrieval attempt, and the line already says more than
  that report's two buckets could.
- **`_attach_pdf_text` catches everything `get_converter()` can raise, not
  just `ImportError`.** `_check_cache` re-extracts a cached PDF, so it runs
  inside #71's guard: narrowed, a `ValueError` for an unknown backend name (or
  anything a third-party backend's `__init__` raises) escaped this method and
  surfaced two frames up as "could not read the cached full text" — blaming a
  cached PDF that read perfectly, and re-downloading it into the identical
  deterministic fault.
- **#70's fix is prospective, and that is accepted.** It stops a truncated
  entry being *written*; it does not detect one already on disk. A real
  truncation of English-language biomedical HTML almost always lands on an
  ASCII boundary and decodes perfectly, so such an entry is still served as
  `content_kind="fulltext"` with nothing logged. Detecting it needs a length
  or checksum sidecar beside every entry — a cache format change, for a
  window that closes as entries are rewritten. Not done; `clear()` is the
  remedy for a cache written by an older version.

## templates — install_defaults writes atomically (#73)

The same defect as #70, found in a second place, which is what made
`atomic_write` shared rather than copied. Four choices here read as
tidy-ups and are not; all four are pinned by
`test_templates.py::TestInstallingDefaultsIsAtomic`, and six mutations were
run against it, six caught.

Read this section knowing that **bmlib ships no templates of its own** —
there is no `bmlib/templates/defaults/`, and `package-data` is `py.typed`
alone. `default_dir` is always the caller's own prompt directory, which is
what makes the second and fourth bullets matter rather than being theoretical.

- **`if not dest.exists()` was left exactly as it was.** It looks like the
  bug — it is the line that turns one truncated file into a permanently
  truncated file — but it is not what needed fixing, and "repair a template
  that looks wrong" is not implementable: a user edit is the whole point of
  the user directory, so a file differing from the default is the *expected*
  state and cannot be told from a truncated one. Making the write atomic is
  what makes the guard true: a faulted copy publishes nothing, so `dest`
  does not exist and the next call installs it. Reverting the write to
  `write_text` fails both of the original tests.
- **The copy is bytes, not text.** `src.read_text()` applies universal
  newlines and `write_text` translates back through `os.linesep`, so the
  installed template's line endings need not be the source's. **This is not
  Windows-only, and the round trip is not lossless on POSIX** — an earlier
  draft of this entry said it was, and the CRLF fixture in
  `test_a_template_is_copied_byte_for_byte` fails *here*, on Linux CI,
  against a re-encoding implementation. Both platforms corrupt, in opposite
  directions; the round trip preserves bytes only where the source's endings
  already match the platform's, and `default_dir` belongs to the caller, so
  they need not. What the change buys is fidelity of the installed
  **artefact**, for whatever editor or tool the user opens it with. It is
  deliberately *not* a claim about what reaches a model — `_FallbackLoader`
  reads every template with `read_text` too, so Jinja2 sees `\n` either way,
  and "a prompt is sent verbatim" was the wrong reason for a right change.
  An implementation that is atomic but still re-encodes fails that one test
  and nothing else.
- **A dangling symlink at the destination is skipped, not published over.**
  This is the one line the atomic publish *made* necessary rather than
  fixed. `exists()` follows symlinks, so one pointing at a missing target
  reads as absent — and `os.replace` then replaces the link itself, where
  the `write_text` it replaced wrote *through* the link and raised
  `FileNotFoundError`. A user who symlinks a prompt at a volume that is
  unmounted at startup came back, before the guard, to find the link gone
  and the default in its place, announced by an `INFO` line indistinguishable
  from an ordinary first install. Skipping is right rather than "install
  anyway": the link is the user's stated intent about where that prompt
  lives, and this method's whole job is to not overwrite the user. It is
  `WARNING` rather than silent because rendering then falls back to the
  default with the user's own version unreachable, which is exactly the
  substitution the guard exists to make visible. Note that the cache side
  has the same exposure by construction and does *not* guard: `save_pdf` /
  `save_html` overwrite unconditionally, a cache entry is bmlib's own
  storage rather than a user's file, and `clear()` would unlink such a
  symlink regardless.
- **`OSError` propagates, aborting the templates after the one that
  failed.** Collecting the errors and continuing looks kinder and is worse:
  the next call installs whatever is still missing, so the loop is already
  self-repairing, and a caller who cannot write is better told once than
  handed a partial installation and a summary. This is the same call
  `save_html` / `save_pdf` make. Review of the first cut found this bullet
  *unpinned* — both original tests installed a single template, so an
  implementation that rolled every success back on failure, the exact
  opposite of the documented contract, passed them both.
  `test_a_faulted_copy_leaves_the_ones_already_installed_alone` is the
  three-template case that closes it, and it is also why the scan is now
  `sorted()`: which templates are left uninstalled has to be reproducible
  before it can be asserted.

One thing deliberately *not* asserted: the fault is injected at `os.fsync`,
so on the unfixed code the test fails with `DID NOT RAISE` rather than by
finding a truncated file. That is honest rather than convenient — the
unfixed code has no `fsync` to fault, and a test faulting `write` instead
would pass against an implementation that omits the `fsync` and so
publishes a file whose blocks were never written. The directory is asserted
*empty*, not merely free of `scoring.txt`, because a leftover temporary file
is the other way this can go wrong: dropping the cleanup `unlink` fails that
assertion and nothing else in the suite.

The other thing an error injection cannot reach is the **killed process**,
which is half of what the issue names. Injecting at `fsync` only proves the
tidy-up: with nothing to overwrite, a plain `open(dest, "wb")` that unlinks
on failure is indistinguishable from an atomic publish *after the fact*, and
review confirmed by mutation that such an implementation passed every test
in the class. They differ only while the bytes are in flight, which is
precisely what survives `SIGKILL`, so
`test_the_destination_never_exists_until_it_is_complete` asserts on that
instant instead — the target name is absent, and the bytes are staged under
another name, at the moment `os.replace` is called. Without it the house
rule in CLAUDE.md ("a new writer of user-visible files uses this helper") is
unenforced at the very call site it was written for.

## fulltext — the Rust audit's cache and PMC-ID group (#304, #305, #309)

Three choices here were **decided by the maintainer** (2026-09-27) and each
reads as something to tidy back.

- **A well-formed caller PMC ID that gives no full text at either Europe
  PMC or NCBI is superseded by the Europe PMC search hit's ID** (#304). A
  caller's ID is a stronger identity claim than a search hit, which is why
  the issue called this a decision rather than a bug. It is taken on the
  ground that the claim was already being overridden: the PDF-URL recovery
  this replaced re-ran the same search for a failed ID and trusted that hit
  as the article, taking its free-PDF URL whenever it offered one, so
  fetching the hit's XML makes no new identity claim. **That ground does not
  reach the ID Converter**, which the recovery never asked — so the
  converter is not consulted once a usable caller ID has failed
  (`test_the_converter_does_not_supersede_a_stale_id`), and do not widen it
  without asking the maintainer: that would be a new decision. The caller's
  ID is asked of **both** sources first, a rediscovered copy of it is not
  re-fetched (compared in its normalised spelling), a supersession is
  logged at INFO naming both IDs, and where the caller's ID was served only
  as an abstract the superseding ID's abstract replaces it — the PDF comes
  from that same hit, and #305's sidecar would otherwise cache a stale
  article's abstract beside it for good. A *malformed* ID makes no claim and
  is treated as absent, discovery running in full exactly as with no ID
  (`test_a_malformed_id_still_reaches_the_converter`), and recorded once on
  the exhaustion report, where Tier 1a and Tier 1c used to record it twice.
- **The held-back abstract is cached beside the PDF, in `abstracts/`**
  (#305), not by treating a text-less PDF hit as a miss. A miss re-runs the
  network chain on every call for a `convert_pdfs=False` caller — every PDF
  hit — which makes the PDF cache useless to them. The "never cache an
  abstract" rule stands in the sense it was made: nothing in `html/` is an
  abstract, and the sidecar is read only on a hit on the PDF beside it, so
  it cannot make an abstract permanent — the PDF hit already short-circuits
  the chain for good. A separate directory, not an `.abstract.html` suffix in
  `html/`, because a suffix collides with a direct caller's identifier
  ending `.abstract`. **Created on first save, never at construction**: a
  cache an earlier bmlib built has no such directory, and creating it in
  `__init__` made a read-only cache that serves hits today raise
  (`test_a_read_only_cache_from_an_older_version_still_constructs`). Entries
  cached before the change have no sidecar and keep returning
  `content_kind="none"` until deleted and re-fetched. **A failed sidecar
  write has its own warning key**, not `_warn_cache_write_failed`'s: the PDF
  was cached, so that warning's *"nothing is being cached"* is false there,
  and spending its one-shot key silences a later directory-wide fault of the
  same exception type
  (`test_a_failed_abstract_save_leaves_the_directory_warning_free`).
- **The pass-through bound is the longest sanitized key (171), not the
  prefix cap (160)** (#309), so the code matches the manual's "never
  double-hashed" rather than the manual being changed to describe a double
  hash. The `NAME_MAX` arithmetic behind the 160 was always over the whole
  key, so the longest name is still 214. The cost is one re-fetch for an
  identifier of 150+ characters and an orphaned file that `clear()` removes —
  and the same for a direct caller's already-safe identifier of 161-171
  characters, which used to be hashed and now passes through.
- **`get_pdf` opens the entry and raises** where it cannot (#309), the
  `get_html` contract, so the service's read guard quarantines it. Returning
  `None` instead would send the chain to re-download into a path
  `os.replace` cannot publish over (a directory), trip the once-per-service
  "nothing is being cached" warning, and leave the entry in place.

## fulltext — an unusable PMID is refused, not raised (#472, #478)

**Decided by the maintainer** (2026-10-16), and it reads as an inconsistency
to tidy: `TransparencyAnalyzer.analyze()` raises `ValueError` for a PMID that
is not ASCII digits (#470), while `FullTextService.fetch_fulltext()` refuses
the same PMID and carries on.

- **The two agree on which PMIDs are usable and differ only in what they do
  with one that is not.** `_normalise_pmid` restates `_caller_pmid`'s rules
  (whitespace stripped, a blank one or integer `0` no PMID, an integer read as
  its digits, ASCII digits not all zeros, leading zeros dropped), and
  `test_the_restated_rule_agrees_with_the_analyzers` holds the two to the same
  canonical form and the same refusals. Restated, not imported, because
  `transparency` is not a dependency of `fulltext`, as with the `SRC:MED`
  rule (#474).
- **Why not raise here.** The analyzer raises because a caller is told about
  bad input at its entry — `_caller_pmid` records that as `sync()`'s rule for
  a bad date — and it does so even when a DOI is given, though that DOI's
  Europe PMC record could supply a PMID of its own. This chain has a DOI, a
  PMC id and known sources to try, and a raise would cost the article
  whatever they could still find: the one downstream measured
  (BioMedicalNews, `bmnews/gui/routes/papers.py`) shows a reader every
  exception from `fetch_fulltext()` as *"unavailable"* — a `FullTextError`
  with no log line at all, anything else with a logged traceback. So the
  raise would have lost the article, and as a `FullTextError` it would have
  done so in silence.
- **The refusal is total.** Every way the caller's value can fail is a
  `FullTextError` — a raising or non-integer `__index__`, an integer too long
  for `str()`, a value whose `repr` cannot be printed — since anything else
  escapes ahead of Tier 0 and costs exactly what refusing exists to keep
  (PR #479's review; `test_whatever_the_callers_integer_raises_is_a_refusal`).
  The analyzer raises for the same values, so the two still agree on which
  PMIDs are bad.
- **A PMC ID passed as `pmid` is used as the `pmc_id`** when none was given
  (**decided by the maintainer**, 2026-10-17). PR #479's first cut refused it
  with the rest, and its review found that `main` retrieved such an article:
  the value reached NCBI's ID Converter as given, and the converter resolves a
  PMCID (`ids=PMC7745181` answered `pmid: 33301246`, probed 2026-10-16), so
  refusing it alone turned a retrieved article into `"Nothing retrieved"`.
  `PMC` and ASCII digits name a PMC record and nothing else — no PMID carries
  the prefix — so this reads the caller's value rather than guessing at it.
  It still logs the refusal at WARNING (the caller's data is still wrong), is
  not counted on the exhaustion report (it was used), and gives way to a
  caller's `pmc_id` (`test_a_pmc_id_passed_as_a_pmid_gives_way_to_the_callers_pmc_id`).
- **Why a WARNING, where a malformed `pmc_id` logs at DEBUG (#304).** A
  refused PMID is a fault in the caller's data, and a lookup by another
  identifier that succeeds would otherwise hide it for good. The exhaustion
  report, the only other place it shows, is written only when nothing is
  retrieved. The refusal is checked **ahead of the cache check**, so it is
  reported however the call ends, a cache hit included
  (`test_a_refused_pmid_is_reported_on_a_cache_hit`): a caller passing
  `identifier` gets every later lookup from the cache, and checking at Tier 0,
  as the first cut did, left the value unreported for as long as the entry
  lived. Whether `pmc_id` should be raised to WARNING by the same argument has
  not been decided.
- **A refused PMID counts as an identifier given**, as a malformed `pmc_id`
  does. A call carrying nothing else therefore ends with the exhaustion
  report and `"Nothing retrieved and no DOI or PMID to fall back on — …"`, not
  `"No identifiers provided"`, and it builds no PubMed link from the value
  (`test_a_refused_pmid_alone_is_an_exhausted_chain_not_an_empty_call`). The
  report counts it as one failed attempt (`FullTextError`) though no request
  was made, which is how it already counted a malformed `pmc_id`.
- **The retrieval chain never sees the caller's raw value.** `fetch_fulltext`
  reads it and hands `_retrieve` the canonical PMID and the refusal, so every
  request and every log line below names the PMID that was sent
  (`test_every_log_line_names_the_canonical_pmid`). The first cut read it at
  Tier 0 and kept both spellings in scope, which left one equivalent mutant
  at the discovery gate and the exhaustion report naming the padded value.

## transparency and fulltext — a caller's DOI is not shape-checked (#475)

**Decided by the maintainer** (2026-10-17), and it reads as a gap beside the
PMID guard: a caller's PMID must be ASCII digits (#470, #478), while a DOI is
only stripped, and a blank one counted as none.

- **Why no shape check.** A DOI is `10.` plus a registrant code, a slash, and
  a suffix the registrant chooses with almost no constraint, so any check
  narrow enough to catch a mistake refuses some real DOI, and a refused DOI
  costs the analysis its CrossRef and OpenAlex components and the full-text
  chain its Unpaywall tier and its link. The PMID is different in kind:
  efetch reads every run of digits in a PMID as a PMID of its own, so a
  malformed one fetches another article (#470); nothing comparable is known
  of a DOI, and whatever is left after stripping is sent as given
  (`test_transparency.py::TestACallerDoiIsStrippedAndABlankOneIsNone::test_no_shape_is_refused`;
  `fulltext`'s side through the agreement test's `"not a doi"` case).
- **What is checked is the type.** Stripping needs text, so `analyze()`
  raises `TypeError` for a DOI that is neither `None` nor a `str`, at the
  entry, as `_caller_pmid` rules; `fetch_fulltext()` sets it aside with a
  WARNING and goes on, for the reason its PMID refusal is not raised (the
  entry above). `_normalise_doi` restates `_caller_doi`, and
  `test_fulltext_service.py::TestTheCallersDoiIsStrippedAndABlankOneIsNone::test_the_restated_rule_agrees_with_the_analyzers`
  holds them to agreeing.

## fulltext — a padded cache key is not stripped (#485)

**Decided by the maintainer** (2026-10-17, option 1 of three), and it reads
as a missed step beside the DOI and the PMID, which are both stripped:
`_cache_key` counts a blank `identifier` as none, by `_normalise_doi`'s blank
test, and hashes a padded one **as given**.

- **Why not strip.** `sanitize_identifier`'s digest is over the raw string,
  so `" 10.1/x "` and `"10.1/x"` name two entries today. Stripping would
  re-point every padded key at its stripped neighbour's entry, moving which
  entry an existing cache resolves to, where a blank key named everyone's
  and had to move. Pinned by
  `test_fulltext_service.py::TestABlankCacheKeyIsNoCacheKey::test_a_padded_key_stays_the_callers_own`
  (kills the strip) and its Rust twin `a_padded_identifier_stays_the_callers_own_key`.
- **Why a blank key is silent.** As a blank DOI is: a batch passing
  `identifier=row.doi` meets one on every record carrying no DOI, so a line
  per row would be noise. Pinned by `test_a_blank_key_reads_no_entry`'s
  empty `caplog`.
- **Why an unusable key is not a refusal.** It is set aside with a WARNING
  but kept out of `refusals`: it cannot be looked up, so it retrieves
  nothing, and counting it would turn *"No identifiers provided"* into
  *"Nothing retrieved…"* for a call naming no article. Pinned by
  `test_an_unusable_key_alone_is_no_identifier`.

## fulltext — the renderer stamp on rendered cache entries (#172)

The stamp's place and the tripwire's kind were **decided by the maintainer**
(2026-10-04). Each choice below reads as something to tidy back.

- **The stamp is a first line inside the file, not part of the filename.**
  A version in the name would leave old entries orphaned until `clear()`,
  would require `delete()` to sweep every version, and would move the cache
  key the Rust port mirrors. In the file, an entry keeps its path and a
  re-fetch replaces it. The cost is a file format: a reader opening an entry
  directly sees one HTML comment. The spelling is pinned literally in
  `test_fulltext_cache.py`'s `_stamp`, not imported, because it is a format
  another reader is to implement: the Rust port shares the layout and does
  not read the stamp yet (#436), so until then it serves the line as a
  leading HTML comment, as a bmlib before the stamp does.
- **Older is stale, newer is served** (`_is_stale`). Do not "tighten" this
  to inequality. Two stamp-aware bmlib versions sharing a directory, or this
  library and a port that lags it once the port reads the stamp, would then
  each discard the other's writes and re-fetch for ever; under "older" they
  converge on the newer rendering.
  Pinned by `test_an_entry_from_a_newer_renderer_is_served` (kills `!=`) and
  `test_staleness_is_judged_against_the_running_version` (kills a hard-coded
  `1`, which nothing else would notice: `cache.py` is outside the digest).
- **A stale entry sends the article to the chain; it does not fall through
  to the next entry.** `_check_cache` reads HTML, then PDF, then (on a
  text-less PDF hit) the abstract. Falling through would return the PDF for
  good beside a stale HTML entry, and would never re-render a stale abstract
  beside a PDF, a PDF hit ending the chain. Pinned by
  `test_a_stale_html_entry_does_not_fall_through_to_the_pdf`.
- **Staleness is asked in `_check_cache`'s order, not of every entry**
  (`_serves_stale_rendering`). A current or newer HTML entry is served at
  once and a stale one decides the lookup, the abstract unread either way;
  only without HTML to serve is the abstract asked. Do not "simplify" this to
  `bool(stale_entries())`: that re-fetched over current full text for a stale
  abstract behind it, let an older process overwrite a newer one's full text
  that way, and let an undecodable abstract cost good full text a lookup
  (`test_current_html_beside_a_stale_abstract_is_served_without_a_request`,
  `test_a_newer_html_entry_is_not_re_fetched_over`, and the two
  `test_an_undecodable_abstract_does_not_cost_*`).
- **What is returned and what is deleted are separate decisions**
  (`_retrieve_over_stale`), both made from a read of the cache *after* the
  chain. Returned: the older rendering when it ranks above the chain's result
  on `content_kind`, or the chain raised; a tie returns the chain's result.
  Deleted: a stale entry, only once the cache would no longer serve it. Do
  not "simplify" either back:
  - *Discarding first* was the first cut. PR review reproduced the cost: one
    failed re-fetch after the upgrade lost the abstract cached beside a PDF
    permanently, and every article of a cache used offline.
  - *Discarding on the comparison* — "the chain did at least as well" — was
    the second. What the chain returns is not what it wrote, and the second
    review reproduced three losses: a tie on an abstract the chain found
    while the PDF tier failed, returned but never cached
    (`test_a_tie_the_chain_did_not_cache_keeps_the_stale_abstract`); full
    text returned and not written (`test_a_failed_html_write_keeps_the_stale_html`);
    and a cache read that failed after the chain, which read as "nothing
    older" (`test_a_probe_that_cannot_read_keeps_everything_and_says_so`).
    Whether an entry is still served is a fact on disk; it needs no rank,
    and it is decided apart from what is returned, or a stale abstract
    behind a PDF that now yields text keeps the article re-fetched for good
    whenever the cache's answer is the one served
    (`test_a_stale_abstract_nobody_reads_goes_even_when_the_cache_is_served`).
  - *A failed read is "could not tell"*: everything is kept, and it is
    reported per article at WARNING naming the exception, as the read guard
    reports one — a `TypeError` there is a defect, not a file changing
    underneath the lookup.

  The price is that an article whose sources give less than its cache holds,
  or whose fresh result the chain could not cache, is re-fetched on every
  lookup while its stale entry is still served — retrievals, never content.
  `_CONTENT_RANK`'s order is pinned in both directions by
  `test_a_fresh_abstract_does_not_replace_stale_full_text`,
  `test_fresh_extracted_text_does_not_replace_stale_full_text` and
  `test_fresh_extracted_text_beats_a_stale_abstract_still_served`, and its
  keys against `ContentKind` by `test_every_content_kind_is_ranked`.
- **Discarded means deleted, not moved aside as `quarantine()` moves a
  corrupt entry.** A corrupt entry is evidence of a fault; a stale one is an
  ordinary rendering the cache no longer serves. An *undecodable* stale entry
  raises from `stale_entries()`, so it still reaches the quarantine path and
  keeps its bytes — and one found undecodable by `discard_stale()` itself is
  moved aside too (`test_an_entry_undecodable_at_the_discard_is_moved_aside`).
  A first line naming the stamp unreadably (a BOM, a respaced line) is read
  as unstamped, but deleting it is logged at WARNING rather than INFO, since
  it may be a newer writer's spelling
  (`test_a_malformed_stamp_is_discarded_at_warning`).
- **The discard is outside the read guard.** Inside it, a read-only cache
  turned a failed delete into a *"could not read"* WARNING for every article
  on every run. It is now its own once-per-service WARNING naming the first
  article and the exception, whether a read or a removal raised it
  (`test_a_read_only_cache_is_reported_once_and_as_itself`). A read-only
  cache cannot replace or drop its stale entries, so it re-fetches its
  rendered articles on every lookup. That is accepted: it is what such a
  cache already did for any entry it could not write.
- **A stale abstract behind a PDF that now yields text is deleted**: the
  cache no longer serves it, the PDF answering first. It matters again only
  if extraction is later switched off or `bmlib[pdf]` removed, and keeping
  it would leave the article stale and re-fetched on every lookup. That is
  the narrower loss (`test_a_stale_abstract_the_cache_no_longer_serves_is_discarded`).
- **A stamp with no line end after it is stale.** Every write ends the
  stamp's line, so a file that is the stamp alone is not one bmlib wrote.
- **The tripwire digests the code, not the output.** A golden digest of
  `to_html()` over fixtures fires only for shapes the fixtures carry, and
  nearly every JATS fix is for a shape no fixed corpus held. The price is
  that a change which cannot move the output (a rename, a refactor) is still
  re-pinned without a bump. That is a line of friction against a silent
  stale cache.
- **The digest leaves out the version's own value** (`_without_the_version`).
  Otherwise the constant moves the digest it is pinned beside, and every bump
  is two edits in a fixed order. It fails closed unless exactly one bare
  `RENDERER_VERSION = <number>` stands on its own line: none, two, or one
  written as an annotation or an expression (`1 + 1`) alone is refused rather
  than half-blanked. A further assignment of another shape beside the bare
  one is not refused — the digest then covers it, which errs strict.
- **`_parse_audit` is out of the digest by name** (`NOT_RENDERING`). It is
  pure: it turns an unwind state into diagnostic strings, which
  `jats_parser._audit_parse` logs, and nothing it returns reaches
  `_build_html`. A new bmlib import from either renderer module has to be
  added to the digest or to that set, or
  `test_the_digest_covers_every_module_the_renderer_imports` fails.

## fulltext — the service degrades but the cache still raises (#75)

`FullTextService` survives a cache directory it cannot create;
`FullTextCache(cache_dir=...)` constructed directly still raises. **This
asymmetry is deliberate — do not "make it consistent".** A caller who
constructs a cache asked for one specifically, and returning an object whose
every method then fails one at a time is worse than failing once, clearly, at
construction. Pinned by
`test_fulltext_cache.py::TestADirectlyConstructedCacheStillRaises`, which is
the only thing standing between the decision and a silent tidy-up.

Three further choices, each with a named test and each verified by mutation:

- **The guard catches `RuntimeError` as well as `OSError`.** Not defensive
  padding: `_default_cache_dir()` runs before any `mkdir` and calls
  `Path.home()`, which raises `RuntimeError` where there is no `HOME` and no
  passwd entry. Narrowing to `OSError` fixes the shape #75 was reported in and
  leaves the identical defect one layer up —
  `test_a_home_directory_that_cannot_be_determined_is_survived` fails under
  exactly that mutation.
- **It does not catch `Exception`.** Inside that one constructor
  `RuntimeError` has exactly one *source*, so the pair stays narrow enough
  that a bmlib bug still surfaces as one. Widening a guard catches strictly
  more, so no test that merely uses the cache can fail on it — which is why
  `test_an_unexpected_error_from_the_cache_still_propagates` exists and does
  nothing else: it raises a `ValueError` from the constructor and demands it
  escape. Without it this bullet was prose with nothing behind it.
- **No fallback cache location, and no writability probe.** Relocating to a
  temp directory surprises a caller who set `cache_dir` deliberately, and a
  cache that vanishes on reboot looks like one that never hits; probing would
  be TOCTOU and would litter the operator's cache directory with a file that
  is not an article. Pinned by
  `test_a_file_in_the_way_leaves_a_service_with_no_cache` (a relocating guard
  leaves `service.cache` set) and
  `test_nothing_is_written_where_the_cache_would_have_gone`, which asserts the
  directory holds nothing but the blocking file.

**`test_retrieval_still_works_with_no_cache` asserts the retrieval logs
nothing at `WARNING` or above. That assertion is not log tidiness — it is the
only thing pinning the two `self.cache is not None` guards.** Delete either
one and the retrieval still succeeds: `_check_cache(None, ...)` raises
`AttributeError` into #71's best-effort read handler and `_cache_html` raises
into #67's write handler, so the whole suite stays green and the only symptom
is a pair of WARNINGs blaming the environment for a bmlib bug, per article,
per run — the exact failure those two issues exist to prevent. Measured: with
both guards removed and the assertion absent, 1774 tests pass. Do not relax it
to "no errors" or drop it as noise.

**A read-only cache directory splits between #75 and #67, and the boundary is
not where it looks.** `FullTextCache.__init__` makes *three* `mkdir` calls and
only the first is suppressed by `exist_ok=True`, so a read-only root whose
`pdfs/` and `html/` do not yet exist raises `PermissionError` from the second
— #75's degrade, not #67's warn-once. #67 is reached only when the
subdirectories already exist and the *write* fails: an unwritable subdirectory,
or a full disk. Measured, not reasoned: `mkdir(exist_ok=True)` on a `0o555`
root gives `PermissionError: [Errno 13] … /pdfs`. The earlier version of this
entry claimed the whole read-only case was #67's and used that to justify the
no-probe non-goal; the non-goal stands on the two reasons above without it.

One consequence worth not undoing: **the three *post-check* cache helpers take
the cache as a parameter** rather than reading `self.cache`. Once `self.cache`
became optional their precondition — "the caller checked" — was a comment a
caller could forget; as a parameter the narrowing and the use sit in one
function body, where a type checker can discharge it. Note what that does and
does not claim: nothing in this repo checks it, since CI runs ruff and not
mypy, so unlike `sync._stamp_source()` — which raises `ValueError` at runtime —
the guarantee here is one a downstream's checker gets and a reader can verify
locally. `_cache_html` and `_download_and_cache_pdf` are deliberately *not*
in the set: they are the sites that do the checking, and giving them the same
shape would push one branch out into their seven unconditional call sites.

## fulltext — the free-PDF tier and what it reports (#68, #72, #79, PR #80)

- **The free-PDF allow-list is answerable to the records, not to taste.**
  `_FREE_PDF_AVAILABILITY_CODES` allow-lists `availabilityCode` (`OA`, `F`)
  and consults the `availability` display string *only* for an entry carrying
  no code; a present-but-unknown code is rejected without reading the label,
  because an unknown value must under-credit rather than risk a paywalled
  download. **Run `scripts/sample_free_pdf_urls.py` before changing either
  list** — #79 was precisely a value (`"Open access"`, 95.7% of free-PDF
  entries) that never appeared in what bmlib accepted, and the sampler counts
  the distribution *before* the allow-list filters for that reason: counted
  after it, it could only ever confirm the list. Pinned by
  `test_fulltext_service.py::TestFreePDFAvailability`.
- **Both access fields are type-checked before the membership test, and that
  is not defensive padding.** `x in frozenset` *hashes* `x`, so a JSON object
  where a string was expected raises `TypeError` — a `_BUG_TYPES` member,
  which would report Europe PMC's malformed bytes as a bmlib defect *and*
  spend the one-shot `bug:TypeError` slot a later real defect needs.
  `_extract_free_pdf_url` guards the container one level up for the same
  reason: `.get("fullTextUrl", [])` returns `None`, not `[]`, for a key
  present with a JSON null.
- **Tier 1d takes an entry by its `site`, never by its host or its order**
  (#494). Europe PMC's `fullTextUrlList` lists free PDFs on `Unpaywall` and
  `PubMedCentral` *ahead* of its own (a live draw of 1,400 records, the first
  cursor page of 200 in each of seven source×year strata, 2026-10-18, not
  committed: all 440 carrying both, 386 of them PubMedCentral-first), and
  #79's premise — every
  accepted entry is a Europe PMC URL on the same host — holds of
  `site == "Europe_PMC"` alone (745 of 745 on `europepmc.org`: 739 `?pdf=render`
  and 6 a preprint's `fulltextRepo`). An entry naming no site is refused, since
  it may be another host's; none was seen. **A PMID-only caller reaches another site's PDF
  through Tier 2 by the search hit's DOI** — the maintainer's choice over
  accepting the loss or keeping a fallback to other sites, sized at 1 MEDLINE
  record in 600 (163 records carried only another site's PDF, but 162 were
  preprints, which a PMID search never returns and whose callers presumably have a DOI — not measured): the hit is already
  trusted as the article for its PMC ID and PDF, Tier 2 is the tier built for
  other hosts, and the PDF is then labelled by the tier that found it.
  Only Tier 2 borrows the DOI; Tier 3's link stays the caller's. Pinned by
  `TestTier1dTakesEuropePMCsOwnCopy`.
- **`_BUG_TYPES` is a deny-list, and `ValueError`/`SyntaxError` are
  deliberately outside it.** `json.JSONDecodeError` *is* a `ValueError` and
  `xml.etree.ElementTree.ParseError` *is* a `SyntaxError`, so admitting
  either would file an ordinary malformed remote response as a bmlib defect.
  A deny-list because the legitimate failures are varied while the
  always-a-defect set is small. Argued inline at `_BUG_TYPES`.
- **`on_bug` fires at the moment the exception is swallowed, and is a
  mandatory field.** Every exit-based alternative is the defect itself:
  `describe()` is read only on total exhaustion, which is the exit this case
  never reaches, so the next early return would silently re-break it. An
  unwired callback is not a quieter channel but total silence — hence no
  default. `_TierFailures.unreported()` is the deliberate opt-out for direct
  helper calls and tests. Pinned by
  `TestASwallowedBugDoesNotStayAtDebug` and
  `test_a_record_cannot_be_built_without_deciding_about_on_bug`.
- **The one-shot warning keys are built from a bounded `origin` written out
  at each call site, never from `result.source`.** Tier 0's `source` comes
  from the fetcher's `FullTextSourceEntry`, and OpenAlex derives it from the
  location's venue display name: one distinct, remote-data-derived string per
  journal, which turns "reported once" into one warning per article over a
  bulk sync. The source still appears in the message.
- **A `_warn_once` key names the *cause*, not the site.** `"cache-write"` as
  a bare literal let a transient `OSError` early in a run permanently silence
  a genuine `TypeError` inside `save_pdf` — the failure #72 exists to fix —
  and, in the other order, presented a type error to the operator as a full
  disk. Pinned by `test_html_and_pdf_write_failures_share_one_warning` and
  its per-cause companions.
- **`FullTextCache.save_pdf`'s own magic-byte rejection sits at `DEBUG` on
  purpose.** At `WARNING` it emitted a line per article for the dominant
  measured failure — Unpaywall landing pages, 14 of 28 probes — underneath a
  message promising the report was one-shot, defeating the one-shot for the
  very cause the 5% rule selected it for. The article-level detail is still
  there at `DEBUG`; `TestThePerArticleDetailThatTheWarningPromises` pins it.
- **The `WARNING`-level split is a measured rate against a rule fixed
  beforehand**, not a preference: under 5% of attempts, per-article
  `WARNING`; at or above it, one line per `(tier, cause)` plus per-article
  `DEBUG`. Re-deciding it means re-running the sampler, not re-reading the
  code. The *exception* path is one-shot per `(tier, exception type)`
  regardless of the rate, because it fails every article once it starts
  failing.

## fulltext — a PDF's metadata title (#56, PRs #82, #83)

The argument lives in `bmlib/fulltext/_titles.py`, which is unusually heavily
commented for that reason. The entries here are the pointers.

- **`metadata["title"]` stays verbatim; the judged answer is
  `ConversionResult.title`.** Sanitising the one key would make the dict lie
  about `creator` and `producer` beside it, and a caller debugging provenance
  needs the original string, junk and all.
- **The reject-list has exactly one member, and a shape the corpus never
  showed does not become a member however obvious it looks.** That is the
  reject-list this design exists to avoid — not one of the shapes issue #56
  proposed (`.docx`, `"untitled"`, the file stem) appears anywhere in the 235
  measured PDFs, nor in the 325 of #503's redraw. **Run `scripts/sample_pdf_metadata_titles.py` before
  changing it.** `_MIN_TITLE_WORDS` is now kept as defence-in-depth rather
  than as a member the corpus earns — anchored containment rejects the row
  that admitted it — and says so at its definition;
  `TestTheOneBackstopMember` pins both halves.
- **`looks_like_junk` takes the title alone.** It carried the whole metadata
  dict against the day a member wanted `creator` or `producer`, but an
  argument added for a member the corpus never earned is the same species of
  speculation as the reject-list entry. Re-adding it is one line, here and at
  the single call site; what the measurement actually said about `creator` is
  recorded above `_MIN_TITLE_WORDS`, so the next reader does not re-derive it
  and reach the opposite conclusion.
- **Containment is anchored to whole tokens — do not simplify it back to
  `wanted in page`.** `normalise` exists to produce tokens, and a bare
  substring test throws those boundaries away in the *accepting* direction:
  a `/Title` truncated mid-word, which producers emit routinely, matched the
  page it was cut from and then beat the fallback that would have recovered
  the whole line. Pinned by `TestCorroborationIsAnchoredToWholeTokens`.
- **An empty page accepts and an unreadable page rejects.** The asymmetry is
  the distinction the samplers draw between an unmeasured probe and a failed
  one: a page read as carrying no text makes corroboration a test that
  *cannot be run* — rejecting would blank the title of every image-only scan
  — while a page whose extraction *raised* is a test that failed, and a fault
  is where there is least reason to trust what a file claims about itself.
  The backstop applies in both, so an unrunnable check is never a free pass.
- **The empty-normalisation guard is masked twice and still load-bearing
  once.** The backstop rejects a zero-word title before it and anchoring
  would reject one after — but neither covers a title normalising to nothing
  against a page that is *also* empty, which would otherwise hand back
  `"###"` as an image-only scan's title. Argued inline;
  `test_the_empty_normalisation_guard_stands_on_its_own` pins it.
- **`_LINE_NUMBER_RE`'s details rest on its unit tests, not on the corpus.**
  Dropping its `$` anchor or moving either digit bound changes the answer on
  zero rows, so a green corpus run has *not* checked those —
  `TestALineNumberedManuscriptStillCorroborates` has. Both digit bounds are
  deliberate and argued at the pattern. The rule itself and its `^` anchor are
  corpus-constrained: since #503's `/pubs` redraw (325 rows) removing either
  fails ship rule 1 (5 of 164, 2 of 185 conclusive good titles rejected), and
  over the first 235 rows each already failed the 3% bound on rule 1 (1 of
  115; 0 of 119, bound 3.1%) — an entry here said "four mutations changed
  nothing", naming three, one of them the `^`.
- **`accepted_metadata_title` returns `str | None` and sends its four
  rejection reasons to the log.** Every caller asks one binary question and
  would discard a richer answer; the one party who wants the reasons is the
  human debugging why a title vanished from one PDF, and `DEBUG` is where
  they get them. `TestARejectionSaysWhy` pins each line, with a control that
  an accepted title logs no rejection.
- **The sampler deliberately does not import `_titles.normalise`, and a
  future refactor must not "deduplicate" the two.** A corpus labelled by the
  rule under test can only ever confirm that rule. For the same reason the
  sampler writes to `*.unreportable.json` when a population trips the
  unmeasured-share threshold: a throttled run must not replace evidence a
  later reader takes as measured.
- **A bioRxiv attempt records its posting *day* rather than the run pinning
  its window.** Pinning would make one date range serve both "what am I
  sampling" and "what do I owe", and those diverge by a day every day.
  `MAX_UNMEASURED_ATTEMPTS` retires an attempt from being *offered* while it
  keeps being *counted*, in `tally_previous` and in the ERROR rule — because
  forgetting it is the silent loss the accounting exists to prevent.

## fulltext — the PDF converter (PR #60)

- **A password-protected PDF is rejected on `doc.needs_pass`, never on
  `doc.is_encrypted`.** An *owner* password restricts permissions without
  blocking reads, so such a file is encrypted and converts perfectly;
  widening the check to `is_encrypted` would reject it. Both guards carry an
  owner-password negative control for exactly that
  (`test_an_owner_password_alone_does_not_block_conversion` /
  `..._extraction`), so neither is a check that cannot fail.
- **`extract_blocks()` keeps its explicit check even though it already
  raised** — it raised only because `get_text()` failed of its own accord,
  and had that stopped, it would have returned `[]`, exactly what an
  image-only scan returns. The general lesson, and the reason #57 existed:
  `except` blocks written to keep one bad page from aborting the rest will
  also absorb a whole-file failure, and the result reports as a success.

## fulltext — PDF section segmenter (PR #55)

- **`TextBlock` is one PDF *line*, not a span, with font attributes from the
  dominant span** (most non-whitespace characters, ties to the first).
  PyMuPDF starts a new span at every font change, so upstream's span-level
  blocks shattered a mixed-font heading into fragments no anchored pattern
  could match. Pinned by `test_a_heading_split_across_spans_is_one_block` and
  `test_a_superscript_marker_does_not_restyle_the_line`.
- **Nothing is dropped for being empty or unclassified**, each with a named
  test: front matter is a 0.5-confidence section (if the real first heading
  was missed, it has swallowed the introduction); a heading with no body is
  reported with `content == ""`; and `SectionType.TITLE` and
  `SegmentedDocument.authors` are reserved, not dead (the
  `outcome_switching_detected` precedent). `Section.subsections` was too,
  until `"pdf-4"` nested numbered headings into it.
- **`extract_blocks()` raises where `convert()` returns a failed result** —
  a partial block list is indistinguishable from a sparse PDF, so degrading
  would be silent, where `converted_pages` says how partial a conversion was.
  Pinned by `test_a_corrupt_pdf_raises_rather_than_degrading`.
- **A negative vertical gap (column/page boundary) inserts no paragraph
  break** — a PDF gives no signal distinguishing a paragraph continuing
  across a page from one ending at it. The `height == 0` degenerate-bbox case
  is acknowledged in `_join_blocks` and left.
- **CONFLICTS owns the disclosure family, in both numbers** — listing the
  singular under FUNDING put the two numbers of one heading in different
  sections, decided by dict iteration order. A comment wards off re-adding it.
- **One spec-level limit is documented in `docs/manual/fulltext.md` rather
  than fixed:** the 0.7 partial-match pass can fire on a heading-sized bold
  figure caption ("Fig. 3 Study results" → RESULTS); a body-sized one is
  refused since `"pdf-4"`, which must match exactly or be numbered. Callers
  check `Section.confidence`. The second limit recorded here,
  `min_heading_size` as an absolute 10.0 floor silencing a small-print
  layout, was fixed in `"pdf-4"` by capping the floor at the body median.

## citations (merged, PR #58)

**Argued in full in `docs/manual/citations.md` and
`docs/superpowers/specs/2026-08-06-citations-port-design.md` — read them
before "correcting" anything here.** Upstream's *code* is the output spec,
not its docstrings, where the two disagree. Five upstream-faithful oddities
are kept rather than unified (per-style empty-title rendering, the ambiguous
bare inverted `authors` string, `"\n---"` with no leading blank line,
`"Smithn.d."`, `author_surname("Jan van der Berg") == "Berg"`), each pinned
by a test naming it. Two deliberate departures: `Citation` compares by all
fields, and marker ids stay `int` only. Six upstream defects were fixed,
the fifth from PR #58's review — a whitespace-only author entry crashed every
style with `IndexError` — and the sixth by the maintainer's decision on issue
#296 (2026-09-27): the inline citation and `generate_label()` counted the raw
author list, so a blank *first* author rendered `(Unknown & Johnson, 2023)`,
a blank second one `(Smith & Unknown, 2023)` and a trailing one turned two
authors into *et al.* All three were upstream-faithful — upstream's inline
path counted the raw list and crashed only in `format_reference` — so the
sixth is a departure from upstream's code rather than a defect in it, made
anyway because the fifth fix had made the reference list drop the same entry
and one document then had two author lists. **Do not restore the raw count
for fidelity's sake.**

## publications — PubMed metadata graft (PR #59)

**docs/ARCHITECTURE.md argues most of this port in full — read it there, and do not
re-derive any of it.** "Replace-per-source child rows" settles the `source`
column and scoped delete, `_stamp_source()`, the `ValueError` on an unnamed
row, the absent UNIQUE constraint, the empty guard and `_consolidate_rows()`;
"Markdown, measured against the markup" settles the mixed-content walker,
strip-once, edge whitespace outside the markers, `Label` **or**
`NlmCategory`, the measured escape set, and `<u>`. Each is pinned by a named
test on both backends, several verified by mutation. Only what it omits:

- **PubMed repeats a `<Grant>` block verbatim** — 31 of 575 entries across 200
  NIH-funded records — so `_parse_grants()` collapses exact repeats, keeping
  first-occurrence order. Two grants differing in any field are two grants.
- **`position` indexes `<AuthorList>`, not `Publication.authors`** — it counts
  the `<CollectiveName>` consortia that `authors` skips, so the two differ in
  length whenever one is present and `authors[a.position]` is the wrong way to
  resolve an affiliation's author (match on `author`). What position is *for*
  — first or senior author — is right either way. Accepted knock-on: a
  consortium stating an affiliation loses it, since recording it would put an
  `author` in the table that is absent from `authors`, breaking the one join
  the column exists for. Pinned by
  `test_position_indexes_the_xml_author_list_not_the_authors_field`.
- **`store_publication()` does not write `publication_id` back onto the
  `Grant` / `AuthorAffiliation` objects it is given**, unlike `pub`, which it
  mutates in place and documents as such (the `FullTextSource` precedent). The
  failure would be silent — the field reads `0`, a plausible id rather than an
  obvious sentinel. Pinned by `test_the_caller_s_objects_are_not_mutated`.
- **`is_retracted` and upstream's `_extract_date` were not ported.**
  `publication_types` already carries "Retracted Publication",
  `retractions.py` answers authoritatively, and upstream reads RefType
  `RetractionOf` (this article *is* the notice) as retracted. `_parse_pubdate`
  is strictly better than `_extract_date`, which defaults a missing month and
  day to `01` — inventing precision — and swallows every failure bare.
- **`~x~` / `^x^` are Pandoc extensions, knowingly.** A renderer without them
  shows the tildes literally; the alternative flattened `CO<sub>2</sub>` and
  `CO<sup>2</sup>` to the same ambiguous `CO2`. Documented in the manual.
- **Which elements get the formatting walker is decided by NLM's DTD.**
  `ArticleTitle`, `AbstractText` and `Affiliation` are declared `(%text;)*` —
  `#PCDATA | b | i | sup | sub | u` — so all three use
  `_text_with_formatting`. `Journal/Title`, `DescriptorName` and
  `PublicationType` are `(#PCDATA)`, genuine leaves, and keep plain `.text`.
  Do not widen or narrow this list by eye; check the DTD.

## publications — a completed day is a durable claim (#88–#91, PR #93)

**docs/ARCHITECTURE.md's "A completed day is a durable claim" argues this in full — read
it there.** It settles the two-rules-of-different-kinds split, why the
shortfall rule is a floor rather than strict inequality, why PubMed counts
delivered elements, why each envelope is checked rather than defaulted, and
why `sync()`'s status handling is an allowlist. Every guard below is pinned by
a named test and was verified by mutation. Only what it omits:

- **A small shortfall completes, and that is not an oversight.** Making
  `reconcile_delivery` strict — any shortfall fails — is the obvious
  "simplification" and it is a real defect: a `failed` day is re-offered by
  `_days_needing_fetch()` on *every* later run, so a gap that is benign and
  permanent re-fetches and re-merges the whole day for the rest of an
  installation's life, growing with the date range. Pinned by
  `test_a_small_shortfall_completes` and its per-fetcher twins.
- **"A completed day is never offered again" is shorthand, not the rule.**
  `_days_needing_fetch()` also re-offers a completed day that was fetched
  before the day was over, and one whose `recheck_days` window has passed.
  Neither weakens the argument — the default is `recheck_days=0`, and a past
  day fetched after it ended is what the reconciliation rules protect — but
  the unqualified form is false and was written into six documents in #88's
  first round. The `today` half of it was its own defect, **#95**, now fixed;
  see the next entry.
- **`SHORTFALL_FAILURE_RATIO = 0.5` is fixed before measurement**, unlike
  every other threshold in bmlib. Do not cite it as measured and do not
  tighten it by taste — **#92** is the sampler that would earn a different
  number. The docstring says so; keep that paragraph honest if the number
  moves. **#105 raised what that unmeasured floor exposes by roughly 24×,
  and did not touch the constant.** Before it, no PubMed day above 9,999
  records was walked at all, so a `completed` PubMed day could lack at most
  4,999 records; now every part of a partitioned day may be up to half short
  without failing, and the day's total is judged against the same floor, so a
  242,216-record day can be `completed` missing some 121,000. The rule is
  unchanged and the population it applies to is not — which is the argument
  for #92 being more urgent than when it was filed, and equally the reason
  #105 did not quietly move the number instead.
- **The floor is exclusive.** Delivering exactly half passes. Pinned by
  `test_exactly_the_floor_completes`, which exists because `<` versus `<=`
  here is a one-character edit no other test notices.
- **`stalled` is not redundant with the floor**, though most reproductions
  trip both. It is the only rule that catches a session expiring on a *late*
  page — 500 of 1,000 clears the floor. Pinned by
  `test_a_session_dying_on_a_late_page_fails` and
  `test_an_empty_page_with_only_a_few_records_outstanding_fails`, written
  after mutation showed the earlier tests survived removing it.
- **bioRxiv's envelope check is deliberately the weakest of the three, and
  the obvious tightening is wrong.** It refuses a body carrying *neither* a
  `collection` key *nor* messages — one making no claim about the day — and
  does **not** require a list `collection`. The first round of #88 wrote
  `data.get("collection", [])` guarded by an `isinstance`, which only fires
  when the key is present and non-list, so `{"error": ...}` and `{}` still
  completed as quiet days: the very bug the guard was added for.
  `isinstance(data.get("collection"), list)` is the tempting fix and is
  **not** safe: bioRxiv is known to report a quiet day by omitting `total`,
  but whether it also omits `collection` was never measured for `/details`
  (for `/pubs`, 6 of 6 quiet days sent `collection: []` on 2026-09-27 —
  six days, not a guarantee), and a wrong tightening fails every quiet day
  on every run for ever. The residual —
  an error body carrying messages and no collection still reads as quiet —
  is irreducible without knowing the `messages[0].status` vocabulary.
  **#94** is the sampler that would measure both and let this be tightened.
  Pinned by `test_a_body_carrying_neither_a_collection_nor_messages_fails`
  and `test_a_quiet_day_completes_whether_or_not_it_sends_a_collection`,
  which asserts *both* possible quiet-day shapes so the guard cannot come to
  depend on the unmeasured answer.
- **An absent count is `None`, never `0`.** `promised=0` is a source saying
  the day is empty; `promised=None` is a source saying nothing. Since #795
  only an empty delivery satisfies either (records against a count of 0 fail,
  and so does any negative count), so the verdicts agree, but the failure
  still names which one the source sent. bioRxiv's `records_total or 0`
  collapsed the two, which silently disabled *both* the shortfall and the
  stalled rules — the stalled flag is conditioned on knowing the total — so a
  first page carrying records and no `total` followed by an empty page
  completed as a whole day. Records delivered against `None` now fail; nothing
  delivered against `None` is the quiet day and passes. Pinned by
  `test_records_delivered_without_a_total_cannot_complete` and its negative
  control `test_nothing_delivered_against_no_count_is_a_quiet_day`.
- **Every fetcher must compute `stalled` itself.** It defaults to `False`,
  which is the value that *disables* the strongest rule, and OpenAlex took
  that default through #88's first round — so the one source whose cursor can
  be invalidated mid-walk was judged by the floor alone, and 600 of 1,000
  completed. An empty page also ends the walk, which additionally bounds a
  loop that `while cursor is not None` does not. Pinned by
  `test_a_walk_that_stops_serving_mid_count_fails` and
  `test_an_empty_page_ends_the_walk_rather_than_repeating_it`.
- **PubMed counts delivered records by element name, not by child count.**
  `len(list(root))` counts every child of `<PubmedArticleSet>`, and
  `<DeleteCitation>` is a legal one. Counting it as delivery is wrong twice:
  it inflates the count so a real shortfall clears the floor, and it makes a
  page carrying nothing else fail the `delivered == 0` stall test. The
  book-chapter test cannot catch this — it separates *delivered* from
  *parsed*, which any child-counting expression also satisfies. Pinned by
  `test_a_page_of_delete_citations_is_not_delivery`.
- **A shortfall that completes is returned, not only logged.** Up to half a
  day's records can go missing on that path, and the day is never re-offered,
  so a log line is not a surface any caller can query afterwards.
  `FetchResult.note` carries it to `SyncReport.notes`, deliberately *not* to
  `errors`: an error names a day that will be retried, a note names one that
  will not. Pinned by `test_a_short_day_that_completes_is_reported`.
- **An OpenAlex page emits its valid records before the page is refused**, so
  a first page with `"meta": null` fails with `record_count=1`, not 0. Those
  records were already handed to `on_record` and are stored; the day is
  retried regardless. The ordering of the three checks in the loop is what
  makes that true — do not "tidy" them into one block.
- **A permanently-unstorable record pins its day into a retry on every run.**
  Accepted knowingly (#90): loud — an ERROR and a `SyncReport.errors` line
  each time — beats a day silently missing a record it holds by name. The
  alternative considered and rejected was failing only on a *total* store
  failure.
- **The per-record `except Exception` in `sync()` stays broad.** One bad
  record must not lose the batch. What changed is that it logs the exception
  *type*, which is what tells a bmlib defect from bad source data; narrowing
  the guard instead would abort the day. Pinned by
  `test_the_store_failure_log_names_the_exception_type`.

## publications — a day fetched before it ended is not durable (#95)

`_days_needing_fetch()` re-offers a completed day whose `downloaded_at`
precedes **12:00 UTC on the following day**, which replaced an unconditional
`if current == today` branch. The manual's *When a day is over* argues it in
full. What is easy to get wrong later:

- **The 12:00 is not a safety margin, and must not be "simplified" to a date
  comparison.** Day *D* ends last in UTC−12, whose midnight is noon UTC on
  *D+1*. PubMed, bioRxiv/medRxiv and OpenAlex are US-based (UTC−5 to
  UTC−8), so comparing UTC *dates* calls a fetch at 00:30 UTC on *D+1* durable while
  PubMed's day *D* still has four and a half hours to run (US Eastern in
  winter; three and a half on daylight time, and longer still for a
  Pacific-time source); comparing *local* dates is up to 16 hours out for a
  machine in Sydney. Europe PMC (PR #790) is run by EMBL-EBI in the UK
  (UTC+0, UTC+1 in summer), ends its day before them, and is covered by the
  same boundary. Pinned by
  `test_a_second_before_noon_utc_the_next_day_is_not` and
  `test_an_offset_timestamp_is_compared_as_an_instant_not_as_a_wall_clock`.
  **Both figures were rounded wrong in the first round** — "five hours" and
  "15 hours" — across five documents; they are arithmetic, so check them
  rather than copying them.
- **The comparison is `>=`.** A fetch at exactly the boundary saw the whole
  day everywhere. `<` versus `<=` here is a one-character edit only
  `test_noon_utc_the_next_day_is_late_enough` notices, which is why it exists
  — the same reason `test_exactly_the_floor_completes` does. That claim was
  **false when first written**: the negative control beside it,
  `test_a_day_fetched_after_it_ended_everywhere_is_not_offered_again`, used
  the identical boundary timestamp, so the two tests were the same test twice
  and died to the same mutation. The control now sits days past the boundary.
  A test asserting it is the sole pin for something is worth checking against
  its neighbours before it is believed.
- **Every day in a window is judged against its own boundary.** Passing
  `date_from` where the loop passes `current` **survived the entire suite**
  when this landed, because all eleven of the rule's tests used a one-day
  window — and it silently reintroduces #95 for any cron after 12:00 UTC.
  Pinned by `test_each_day_in_a_window_is_judged_against_its_own_boundary`.
  The general lesson: a rule that selects over a range needs at least one test
  whose range has more than one answer in it.
- **Removing the `today` branch was not a simplification for its own sake.**
  That instant is also exactly the point beyond which "now" cannot fall inside
  day *D* anywhere, so the timestamp rule *subsumes* the special case rather
  than approximating it — and with it gone, the wall clock no longer *decides*
  whether a completed day is done, which is what makes the rule testable
  without faking the clock. It is still read, but only as the upper bound
  below, which can move the answer towards a re-fetch and never away from one.
  Pinned by `test_today_is_still_offered_although_the_special_case_is_gone`.
- **A `downloaded_at` that cannot be read fails closed, and "unusable" is
  three shapes, not one.** Naive, unparseable, and not-a-string all mean the
  same thing to the rule; the naive case is the one that would otherwise raise
  `TypeError` from inside day selection and abort a whole sync before a record
  was fetched. Not-a-string is the shape a change of the PostgreSQL DDL to a
  real timestamp type would produce, which
  `test_the_durability_rule_can_read_what_each_backend_stores` guards from the
  other side — a **CI-only** guard, since that failure is reachable only
  through psycopg2 and the SQLite half proves nothing `test_sync.py` does not.
- **A `downloaded_at` that reads cleanly but cannot be true fails closed too,
  and that gap was live for a round.** A fetch cannot have happened in the
  future, so a restored backup, a bad RTC or an external writer could put a
  past-the-boundary timestamp on a running day and every such day read durable
  forever. The guard was loud about a value it could not parse and silent
  about one asserting the day was fetched tomorrow — #95's own failure mode.
  `_CLOCK_SKEW_TOLERANCE` is five minutes and is **a fixed choice, not a
  measured one**; unlike `SHORTFALL_FAILURE_RATIO` it is bounded on both sides
  by an asymmetry rather than by taste — too tight costs one merged re-fetch,
  too loose loses a day permanently — which is the argument for keeping it
  small rather than generous. Pinned by
  `test_a_timestamp_from_the_future_is_not_read_as_durable` and its negative
  control `test_a_clock_a_few_minutes_fast_is_still_believed`.
- **`last_verified_at` gets its own reader, deliberately laxer.** Only the
  calendar date is used, so a naive value is perfectly usable here where it is
  not for the durability rule; routing it through `_read_aware_timestamp`
  would fail closed on every naive row and re-fetch the whole window on every
  run for a `recheck_days` caller. What the two share is why they exist: read
  raw — as this column was for a round after #95 landed — a corrupt value
  raises `ValueError` from inside day selection, which escapes `sync()` (whose
  `try` carries only a `finally`) and kills the whole multi-source run before
  a single record is fetched, `SyncReport` and all. That is worse than the
  per-day losses the rest of these rules guard against, because it is total.
  A stored `NULL` is **not** unusable — it is the documented "never verified"
  state — so it rechecks without a warning; warning on it would fire for every
  row of a fresh install and tune the real warning out. Pinned by
  `test_an_unusable_last_verified_at_rechecks_rather_than_raising`,
  `test_a_non_string_last_verified_at_rechecks_rather_than_raising` and
  `test_a_null_last_verified_at_rechecks_without_warning`. The non-string case
  needs its own test even though `downloaded_at` short-circuits before rule 4
  is reached: a DDL change moving *both* columns never gets here, only one
  moving this column alone does — and without the test, removing the
  `isinstance` guard survived the whole suite while turning a recheck into a
  `TypeError` that aborts the run.
- **It does not fix late indexing, and must not be stretched to.** A record
  that appears for day *D* three days later is not covered by any rule about
  when *D* ended. `recheck_days` is what exists for that.
- **The extra re-fetch is the fix working, not a cost to optimise away** — but
  state it correctly. Under the default window `[yesterday, today]` it is
  exactly one extra per run, two rather than one, since day *D* is offered
  again on *D+1*. A window of three days or more, run before 12:00 UTC, pays
  one more (three); it does not grow with the window beyond that, and vanishes
  for a run at or after 12:00 UTC. On the **first run after upgrading** it is
  larger and one-off: every row the old code stored was written while its own
  day was current, so none is durable and the whole window is re-fetched once
  — measured at 29 of 29 days for a 30-day window, per source. All merged by
  `store_publication()`. The first round of docs said this "costs nothing
  under the default window", which is the one claim here that was simply
  arithmetic and wrong.
- **The default two-day window never certifies a day for a run before 12:00
  UTC**, and that is a property of the window, not a defect in the rule. Day
  *D* is fetched on *D*, re-fetched on *D+1* at the same hour — still short of
  its own boundary — and then the window slides past it. No records are lost:
  the *D+1* fetch happens after day *D* ended for every built-in source. But
  the row is left permanently non-durable, so a caller who later widens the
  window re-fetches it. Running at or after 12:00 UTC, or with a window of
  three days or more, settles every day.

## publications — what the durability rule refuses to guess (#98, #99)

Both were raised by the review of PR #97, both pre-existing, and both are
about the same thing from opposite ends: a value the day-durability rule
cannot honestly read. Argued inline in `publications/models.py`
(`_require_datetime`) and `publications/sync.py` (`_validate_window`).

- **`DownloadDay.from_dict()` raises on an absent `downloaded_at` rather than
  defaulting it to now (#98)** — the column is `NOT NULL` in both DDLs, so a
  dict lacking it did not come from the database, and *now* is the single most
  durable-looking value `_day_was_over_when_fetched()` can be handed. The SQL
  path fails **closed** on that column (unreadable, or in the future); the
  model must not disagree with the rule about what an absent value means. The
  other two options were weighed and rejected: returning `None` makes the
  field `datetime | None`, a typing break on a `py.typed` package that pushes
  the decision onto every caller for a state none of them can do anything
  about; keeping the default and logging leaves the fail-open in place, and
  "logged but wrong" is exactly what the #88–#95 family is a register of.
  Pinned by `TestDownloadDayRequiresTheTimestampTheRuleReads`.
- **The dataclass default that stamps now is deliberately kept**, and the
  asymmetry with `from_dict()` is the point: a freshly constructed
  `DownloadDay` describes a fetch that has just happened, while `from_dict()`
  deserialises a row that was already stored. Pinned by
  `test_constructing_a_row_still_stamps_now`, or nothing would notice it being
  "tidied" into consistency.
- **`from_dict()` does not re-judge a timestamp it *can* read** — naive, or in
  the future, both deserialise fine. Faithful deserialisation is the model's
  contract and usability is the rule's; duplicating the rule here would reject
  rows the database legitimately holds and which the rule already answers by
  re-fetching. `test_a_stored_timestamp_is_read_verbatim` is the negative
  control for the ordinary value, and
  `test_a_naive_or_future_timestamp_still_deserialises` pins the two cases
  the claim actually rests on — the review that added it found the claim
  unpinned, since neither of the two named values was covered by anything.
- **Every rejection is a `ValueError` naming the field.** Delegating straight
  to `_parse_datetime` did not deliver the contract the docstring advertised:
  a non-`str` escaped as `TypeError` out of `fromisoformat`, so a caller
  writing the documented `except ValueError` got an uncaught crash, and an
  unreadable string raised `Invalid isoformat string: ''` — which names
  neither the column nor the row, leaving a bulk deserialiser nothing to
  report. A plain `date` is the trap worth naming: `isinstance(datetime_value,
  date)` is true but the converse is not, so it looked accepted and was not.
  Nothing here could ever fail *open* — the durability rule refuses every one
  of these values — so this is a contract fix, not a safety one.
- **`Publication.created_at` / `updated_at` keep the same defaulting
  `from_dict()` just lost**, on purpose. Nothing decides whether work may be
  skipped from them, so *now* is a harmless default there and a load-bearing
  one for `downloaded_at`. The fix is scoped to the column a rule reads.
- **`sync()` validates `date_from`, `date_to` and `recheck_days` at its
  entry, and the helpers do not catch `OverflowError` (#99)** — an `except
  OverflowError` around the arithmetic converts a caller bug into a day that
  quietly looks like it needs no fetch, which is the failure mode this whole
  family exists to remove. A negative `recheck_days`, until now silently
  swallowed by `recheck_days > 0`, is rejected for the same reason.
- **The guard is a *type* check as well as a range check, and the type half
  is the one that matters most.** `datetime` subclasses `date`, so
  `sync(date_to=datetime.now())` satisfies the annotation and every type
  checker, and no value check can see it — `datetime.max == date.max` is
  `False`. Mistaking `datetime.now()` for `date.today()` is a likelier slip
  than any input #99 originally named, and it fails in two shapes: mixed with
  a `date` it raises `TypeError` from the comparison and loses the run's
  report; on **both** ends it raises *nothing*, and writes
  `download_days.date` values carrying a time component that no date-keyed
  lookup can ever match. That row is re-fetched for the life of the
  installation and the table accumulates rows nothing reads. The silent shape
  is why this is a type check and not another value check, and why it is
  worth spending a branch on an input the annotation already claims to
  exclude. `float('nan')` is the same lesson on the other parameter: it slips
  both range checks, because every comparison against it is `False`, and then
  disables rechecking in silence. Pinned by
  `test_a_datetime_window_never_reaches_the_download_days_table` and
  `test_a_recheck_days_that_is_not_a_whole_number_is_refused`.
- **Not every rejection is guarding an exception, and the docs must not say
  it is.** Two of them — a negative `recheck_days`, and `nan` — walked fine
  and were swallowed silently. An earlier draft of `docs/manual/publications.md`
  summarised the table as "each previously raised `OverflowError`", two lines
  below a row saying one of them was silently ignored. The distinction is the
  entire point of the write-up: two were a total run loss, two are silent
  no-ops, one is silent corruption.
- **A window reaching into the *future* is NOT rejected; it returns a
  `SyncReport.notes` line and logs a WARNING.** `_day_was_over_when_fetched()`
  needs a fetch at or after 12:00 UTC on the following day, which a day that
  has not happened can never satisfy — so the row is stored `completed` and
  re-offered on every run forever, and until now at no log level and in no
  field of the report. Permanent *and* invisible is the pair the shortfall
  rule and `FetchResult.note` exist to break up, so this takes the same
  answer they do. Rejecting was weighed and refused: the past half of a
  window ending tomorrow is perfectly fetchable, and raising would discard it
  along with the unreachable half. Pinned by
  `TestAWindowReachingIntoTheFutureSaysSo`, whose negative control keeps the
  ordinary `date_to=today` window quiet.
- **A fetcher that returns a non-`FetchResult` fails its own day, not the
  run.** The `except Exception` around the call already absorbed a fetcher
  that *raises*; one that *returns* — successfully — something without a
  `.status` reached `_resolve_day_status` outside that handler, and the
  `AttributeError` propagated through the `finally` and out of `sync()`,
  losing every source's report while leaving earlier days committed.
  `register_source()` is public, so the caller getting this wrong is a third
  party; this is the same allowlist reasoning that already records an
  unrecognised `status` as failed. Pinned by
  `TestAFetcherThatBreaksItsContractFailsOnlyItsDay`.
- **An *empty* window (`date_from` after `date_to`) is deliberately NOT
  rejected**, and this is the entry most likely to be re-opened, since it sits
  one line from three validations that do raise. It is what the ordinary
  incremental-sync idiom produces the moment it has caught up —
  `date_from = last_synced + 1 day`, `date_to = today` — so raising would turn
  a caller that is simply up to date into a crashing one. Unlike every
  rejection above it writes no row and claims no day, so it loses nothing.
  `test_an_empty_window_is_still_the_ordinary_way_to_ask_for_nothing` is the
  sole pin, verified by mutation: adding the rejection fails that test and no
  other.
- **The boundaries are pinned from both sides, and the placement is pinned at
  all.** The first round's mutation set was chosen from the same mental model
  as the code, so it contained no boundary-shift and no call-relocation
  mutant: `recheck_days=10**9` against a bound of ~739,842 left every value
  in between indistinguishable — including one that accepts a `recheck_days`
  which really does overflow — and moving `_validate_window` below the
  `httpx.Client` build passed the entire suite, though the client is created
  *outside* the `try` whose `finally` closes it, so a raise there strands the
  pool. `test_the_deepest_recheck_the_calendar_allows_is_accepted`,
  `test_one_day_deeper_than_the_calendar_is_rejected`,
  `test_a_window_ending_one_day_earlier_still_runs` and
  `test_the_window_is_refused_before_an_http_client_is_built` close those.
  The lesson generalises: a mutation set written by the author of the guard
  tends to test that the guard *exists*, not that it is *correctly bounded*
  or *correctly placed*.

## publications — how far a PubMed history session can be walked (#96, #105)

Issue #96 asked whether `fetch_pubmed`'s `range(0, count, EFETCH_PAGE_SIZE)`
skips records: `retstart` advances by the page size *requested*, so a short
non-empty page would seem to leave the records between what arrived and the
next offset never asked for. It was found by reading, not reproduced, and it
is **closed as correct** — but measuring it to answer that turned up a
different defect at the same call site, which is #105. Both are argued inline
in `fetchers/pubmed.py`; `scripts/sample_efetch_paging.py` is the instrument.
`--skip-day-sizes` re-runs the three **session** probes in a fixed 23 requests
(1 esearch + 2 bounds + 17 binary-search steps + 1 straddle + 2 slice); the
day-size populations need a full run, about 150 requests at `--days 120`. Two
figures below the sampler does **not** reproduce, and both say so where they
appear: the 500-of-500 walk was a one-off probe, and the `[EDAT]` comparison
has no flag — `measure_day_sizes` always asks for `[Date - Publication]`, and
a test pins that it cannot ask for anything else.

- **`retstart` indexes the session's UID list, not the records delivered.**
  Measured 2026-08-20: a page's record elements are exactly that slice of
  esearch's own `IdList`, in document order, `<PubmedBookArticle>` entries
  included — 50 of 50, and again 500 of 500 across a full 13-page walk of a
  6,403-record day (6,403 delivered, 6,403 promised). The 50 is what the
  sampler re-runs; the 13-page walk was an ad-hoc probe on 2026-08-19 and is
  deliberately not in it, since it downloads ~25 MB for no extra evidence. So
  a record missing from
  a page is a UID the server had nothing to return for, not one postponed to
  the next page: it *was* requested. **Advancing by what arrived would be the
  bug**, not the fix — it would re-request the tail of every short page,
  deliver those records twice, and count the duplicates as delivery, which is
  exactly what would hide a real shortfall from `reconcile_delivery`. Pinned
  by `TestTheWalkIsIndexedByTheSetNotByWhatArrived`, whose two tests fail
  against #96's proposed fix.
- **The session serves only its first 9,999 records** (#105), and says so:
  `retstart=9999` is HTTP 400 — *"'retstart' cannot be larger than 9998. For
  PubMed, ESearch can only retrieve the first 9,999 records matching the
  query. To obtain more than 9,999 PubMed records, consider using EDirect…"*.
  The quiet half matters more: a page whose window crosses the boundary is
  **clamped without a word** — `retstart=9500&retmax=500` returned 499 records
  at HTTP 200. So "walk as far as the server will go" is not a safe fallback;
  the last page it yields is indistinguishable from a day missing a record.
- **Under `[Date - Publication]`, the field bmlib queries, that cap is not an
  edge case — it is a second population.** A record carrying only a year and a
  month is indexed at day 1 of that month and one carrying only a year at 1
  January, so those days are structurally enormous. Measured 2026-08-20:
  **0 of 58 ordinary days** were over the cap (median 4,890, max 8,150) and
  **16 of 16 month firsts and 1 Januarys** were (median 73,266, max 315,282 —
  month firsts 49,543–90,571, 1 January 212,439–315,282). A 60-day sync window
  meets 2. Measuring `[EDAT]` instead gives 4 of 120 days, none above 12,096 —
  so the largest day the right field finds is 26× the largest the wrong one
  does (315,282 against 12,096). The wrong field understates the magnitude by
  that much and attributes to load spikes what the indexing convention does.
  Worth stating because that is the reading a reader reproduces if they sample
  the field the *name* suggests; it was a one-off probe on 2026-08-20 and the
  sampler has no flag to repeat it.
- **An over-cap day was refused before a single record was fetched — and that
  is now history, kept because the reasoning still binds the one case left.**
  Such a day cannot be `completed` — that would durably lose the remainder,
  which is the whole point of the family above — so it was `failed`, and a
  failed day is re-offered on *every* later run, which also meant
  `SyncReport.errors` never returned to empty while such a day was in the
  window (issue #107, dissolved rather than answered — see the partitioning
  entries below). That made the only real question what the doomed run costs.
  Walking first would buy the first 9,999 records once and then
  re-fetch them forever: a six-year backfill carries some 72 structural days,
  ~3 GB per run, storing nothing new. Refusing costs one esearch. The
  trade-off was deliberate and was the maintainer's call: **while it stood,
  those days had no records at all rather than the reachable 9,999** — a
  containment, not a fix, and "no publication is missed" was false for as long
  as one was in the window. **#105 has since landed and partitions such a day
  into sub-queries that each fit**, so the refusal now applies only where the
  ladder cannot reach: a single Entrez date over the cap. The absolute rather
  than the fraction is still the right way to read the loss it was containing:
  9,999 is a fifth only of the *smallest* structural day, a seventh of the
  median month first and a thirty-second of 1 January.
- **Before the containment, an over-cap day *mostly* failed anyway —
  inscrutably.** The walk asked for record 10,000, `raise_for_status()` fired
  on the 400 before the body was read, and the day failed with `Client error
  '400 Bad Request'`: the right verdict, reached after twenty pointless
  requests, naming neither the cause nor the remedy. **With one exception, and
  it is the one that matters.** A day of *exactly* 10,000 records never issues
  a `retstart` above 9,998 — `range(0, 10000, 500)` stops at 9,500 — so it
  never met the 400 at all. It walked to its natural end, its last page was
  silently clamped to 499, and it delivered 9,999 against a promise of 10,000:
  a shortfall of one record in ten thousand, far above
  `SHORTFALL_FAILURE_RATIO`, so the day was recorded **`completed`** —
  durable, never re-offered, one record lost with only a note. Finding that is
  what made the containment worth having: it moved exactly one day-size from
  *silent* success to loud failure, closing a durable loss rather than merely
  improving an error message. **All of that is now history too.** #105 has
  landed, `count > EFETCH_MAX_RETRIEVABLE` routes to `_fetch_partitioned`, and
  a day of exactly 10,000 records is partitioned like any other over-cap day —
  its ten-thousandth record is requested with the rest, so no day-size is
  refused on the cap any more, and none is silently clamped into completing
  short of its promise. Both halves of that are claims about the cap, not a
  guarantee that a day arrives whole: a walk still completes on a note when it
  comes up short while clearing `SHORTFALL_FAILURE_RATIO`, as it does for
  every source. The bullet is kept because the silent-clamp mechanism it
  documents is still what the page walk is written around, and because a
  reader who finds this page while wondering why the walk looks the way it
  does should not have to rediscover the 10,000-record case to learn that it
  was real.
- **The cap is a hard-coded 9,999 and that is a cost, not an oversight.** If
  NCBI *raises* it, bmlib partitions days it could now have walked in one
  session — extra ESearches and one session per part, with no record lost and
  nothing logged above INFO, which is why that direction is acceptable. (Until
  #105 it was acceptable for the opposite reason: bmlib *refused* those days,
  loudly, in an ERROR naming the cap. The change made that direction cheaper
  and quieter, so it is now the sampler and not a log line that would tell
  you.) If NCBI
  *lowers* it, the guard does **not** reliably fail closed, and it is worth
  being exact rather than reassuring about why. The walk meets a 400 only when
  it *requests* a page starting past the live limit, so for any count between
  the lowered cap and the next page boundary — a band up to `EFETCH_PAGE_SIZE`
  wide — no page is ever requested past it: the straddling page is silently
  clamped, the walk ends naturally, and the shortfall is at most 499 records,
  which is far above the failure floor, so the day completes on a note.
  Simulated against a cap of 4,750, counts 4,751–5,000 all completed having
  lost up to 250 records apiece and only 5,200 upwards raised the 400. What
  makes the *current* pairing safe is that 9,999 sits exactly one below a
  500-record page boundary — a coincidence of the two constants, not a
  property of the design. **`scripts/sample_efetch_paging.py` is therefore the
  real guard against a moved cap**, in either direction: re-run it before
  touching either constant, and it reports agreement or `DISAGREES` against
  the live backend.

The rest of this section is #105's fix — the partitioning that replaced that
refusal — and the choices inside it that read as arbitrary and are not. The
full argument is in
`docs/superpowers/specs/2026-08-21-pubmed-day-partitioning-design.md`.

- **Why an Entrez-date range, and not a facet.** Any predicate `P` splits a
  day into `AND P` and `NOT P`, which is disjoint and covering by
  construction — but only if `P` is something every record either satisfies or
  does not, *and* both halves are subdividable by the same step. The facets a
  reader reaches for first fail one of those, and the first failure is the
  dangerous one. **Publication type, MeSH term**: a record carries several, so
  `AND pt1` and `AND pt2` overlap, the same record is fetched twice, and
  delivery is inflated *past the day's own count* — which is exactly what
  would hide a real shortfall from `reconcile_delivery`, the guard this whole
  family exists to keep working. **Journal, language**: can be absent, and the
  vocabulary is unbounded and heavily skewed, so a ladder over one neither
  terminates predictably nor covers. **`NOT P` chains generally**: the
  complement of a facet value is not itself subdividable by the same
  mechanism, so the recursion has no uniform step. A numeric range has both
  properties as arithmetic: `[lo, mid]` and `[mid+1, hi]` tile `[lo, hi]`, and
  each half is the same kind of thing as its parent, so one step recurses to
  any depth. Entrez date is the range every record has exactly one of — and,
  because a structural day's records were indexed across decades, it shards
  such a day well rather than piling it into one bucket.
- **The ladder root is a fixed `1900/01/01 – 2100/12/31`, not derived from the
  target day.** Deriving it would mean assuming how far before or after
  publication a record may be indexed, which is the thing the root probe
  exists to *verify*. Sibling counts come from subtraction (`right = parent −
  left`) rather than a second ESearch, which is sound only because the halves
  tile — measured below, not assumed. A zero-count range is skipped rather
  than recursed, so the decades at either end of the root that hold nothing
  cost no further requests.

The ladder was measured before it was implemented, and again afterwards — the
second time by a descent that deliberately does not import the one it measures
(`scripts/sample_efetch_paging.py --partition`), since a corpus labelled by
the rule under test can only confirm that rule. Every probe is against the
live backend on 2026-08-21:

| Day | Probed by | Count | Root probe | Parts | Depth | ESearch calls | Sum of parts | Stuck |
|---|---|---|---|---|---|---|---|---|
| 2025/01/01 | sampler | 266,421 | = day count | 44 | 13 | 51 | exact | 0 |
| 2024/01/01 | design | 242,216 | = day count | 37 | 13 | 40 | exact | 0 |
| 2024/01/01 | sampler | 242,216 | = day count | 37 | 13 | 40 | exact | 0 |
| 2023/01/01 | sampler | 257,836 | = day count | 41 | 13 | 44 | exact | 0 |
| 2020/01/01 | design | 234,972 | = day count | 37 | 13 | 40 | exact | 0 |
| 2015/01/01 | design | 227,173 | = day count | 36 | 13 | 40 | exact | 0 |

Four things that establishes, each of which the design would otherwise be
assuming: that an `[EDAT]` range term composes with a `[Date - Publication]`
term at all; that the root **covers**, since `count(day AND root)` equalled
`count(day)` on every day probed; that the halves **tile exactly**, since the
leaves summed to the root with no residue, which is what makes subtraction
sound and double-counting absent; and that the ladder **terminates well above
its floor** — depth 13 of the ~17 halvings the root span allows, and no single
Entrez date over the cap on any day probed. The design's own run measured the
largest leaf at 9,931 and a single Entrez day of 2024/01/01 at 2,026 records.
Both bounds matter: leaves sit *just* under the cap by construction, since
halving stops the moment a part fits, which is why a part re-checks its own
count when its session opens and re-partitions rather than walks if it has
crossed the cap since planning.

- **The root probe tolerates long and refuses short, and the asymmetry is the
  same one that governs the day total.** Short (`root < day`) fails the day:
  records of this day are indexed outside the ladder, they are in no part's
  promise, and so every part would reconcile perfectly while the day is
  silently incomplete — the exact durable, invisible loss #88–#95 exist to
  prevent. Long (`root > day`) proceeds: the two counts are two ESearches at
  two instants, and a record indexed between them is stamped EDAT=today, which
  is *inside* the range, so it inflates rather than hides. Requiring equality
  would fail a correct ladder on ordinary drift, and the day-total reconcile
  still judges what actually arrived.
- **A removal between the two root counts also reads as short, and fails the
  day. That is accepted, not overlooked.** The alternative is a tolerance
  band, which would be a second threshold nothing has measured — bmlib already
  carries one (`SHORTFALL_FAILURE_RATIO`'s 0.5, which issue #92 exists to
  measure), and that is one more than is comfortable. The verdict is
  recoverable rather than durable: a failed day is re-offered on the next run,
  which re-probes, so a genuine removal costs one re-planned day and not a
  record.
- **`part_key` is opaque to storage, and the cost of that is a silent
  re-fetch.** The storage layer does not know how a fetcher partitions, so a
  second rung — or another fetcher splitting some other way — needs no schema
  change; typed `edat_lo`/`edat_hi` columns would bake one fetcher's scheme
  into the shared schema. What it costs is worth naming, because it is the
  worst kind: the skip rule is a **string comparison**, so a key format that
  drifts between releases matches nothing, resume degrades to re-fetching
  every unfinished day in full, and *nothing is raised* — a cost with no
  error. Two things answer that, and both must be kept: `_part_key()` is the
  one constructor for the string, with a test pinning its exact output
  literally; and the `part_scheme` column records which scheme wrote the key,
  so a scheme change is visible in the data and stale rows can be recognised
  and dropped deliberately rather than silently mismatching. `part_scheme` is
  written on every row and read back into `PartCheckpoint`, but **nothing
  branches on it** — that is the point of it, not an oversight, and a future
  scheme change is what it is waiting for.
- **A part is not checkpointed unless it reconciled clean, and not unless
  every one of its records stored — but it is always *flushed*.** Three rules,
  all fail-closed, all learned in review of this change. Flushing is the one
  that is unconditional, and separating it from checkpointing was the third
  round's fix: the callback that hands a finished part to `sync()` is the only
  thing that empties the record buffer, so calling it only for a part that
  reconciled clean made the per-part memory bound conditional on the source
  behaving. A degraded NCBI returning 37 short-but-not-failing parts of a
  242,216-record day would then hold every one of those 242,216 records in
  memory at once — the exact peak the per-part flush exists to remove, reached
  precisely when the source is misbehaving. The callback therefore carries
  `PartCheckpoint | None`: the records are stored either way, and the
  checkpoint is what the part has to earn. The two remaining rules are what it
  earns them against. A part that reconciled with a *note* delivered
  short of its own promise without clearing the failure floor; checkpointing
  it would let a later run skip it and credit the full `promised` it never
  delivered, manufacturing the records the note was reporting missing — and
  that later run would carry no note at all, since this run's note dies with
  it if a subsequent part fails. A part holding a record that would not store
  is the same shape: the store failure records the day `failed`, so it is
  re-offered, and a checkpoint written beside the gap would make that retry
  skip the one part holding the missing record. `_store_records` swallows a
  record's own exception so one bad record cannot lose the batch, which is
  precisely why the failure count has to be read back and acted on at the
  checkpoint boundary.
- **A part that reports 0 records having been measured non-empty at planning
  fails the day; it is not dropped.** Two of bmlib's own measurements
  disagree — planning counted this Entrez-date range at *n* > 0, the part's
  own session ESearch now says 0 — and the weaker one does not get to decide.
  Dropping it at INFO was silent at a scale nothing downstream catches:
  fourteen such parts of a 37-part day still deliver 62% of the day, which
  clears the day-level floor, so the day would be `completed`, never
  re-offered, and ~92,000 records permanently absent behind one shortfall
  note. The asymmetry is what settles it — a part that *delivers* 1 of 5,000
  fails the day, so a part that *claims* 0 having been measured at 5,000
  thirty seconds earlier cannot pass. It is reconciled like any other part
  (`delivered=0` against the *planned* promise), which always fails. **The
  cost is a re-fetch of one day**, and it is bounded: the parts already walked
  are checkpointed, and a range that genuinely emptied returns no partition at
  all when the next run plans the day, so it self-heals in one extra day-fetch.
  One residual, named so it is not re-discovered as a bug — and not confined to
  a re-plan. A re-plan carries `known_count` forward from the part's own session
  ESearch while its child counts come from fresh planning probes, so a count
  that *shrank* between the two hands the surplus to a right-hand child by
  subtraction — but `_plan_partitions`'s `descend` derives every right-hand
  child's count the same way (`right = n - left`), so the **first** plan carries
  the identical exposure, not only a re-plan. A reviewer reproduced it on a
  first plan: one record withdrawn immediately after the root probe — a benign
  cause `fetchers/_reconcile.py` itself names — parks the surplus on a
  structurally empty tail leaf such as `edat:2050-10-02:2100-12-31 promised=1,
  actual=0`, because the ladder's root spans 1900–2100. That day previously
  completed on a one-record note; it now fails. The verdict stands — failing
  closed beats the silent loss — and the case is recoverable the same way the
  root probe's own removal is: the next run re-plans from fresh probes, the
  phantom does not recur, the parts already checkpointed are skipped, and the
  day completes. But "recoverable" is not "cheap": a day that partitions at all
  is already over 9,999 records, so the re-fetch this costs is up to ~580
  requests and ~1 GB, not the one day-fetch the phrase implies.

  **Narrowed by the review of PR #114, in the two directions where the
  derivation is unrecoverable rather than merely wrong.** A phantom that
  reaches a *single date* is now measured before the day is refused on it, so
  the `edat:2050-10-02:2100-12-31` shape above measures 0 and disappears
  instead of failing the day — the surplus walks down the empty tail to a leaf
  and dies there. And a derived count of **zero** is measured rather than
  trusted anywhere in the descent, because it is the one derivation nothing
  downstream can repair: any other error still yields a part, and a part
  re-counts itself when its session opens, but a zero yields no part at all, so
  the range is never visited, every part planned around it reconciles
  perfectly, and the shortfall reaches only the day total — where anything
  under the floor completes on a note, durably. Reproduced end to end before
  the fix: a six-record day fetched five, returned `completed`, and carried
  neither note nor error.

  What is *not* narrowed, and stays exactly as recorded above: a phantom whose
  derived count is positive and lands on a range wide enough to become a part
  without reaching a leaf. That part's own ESearch reports 0 when its session
  opens, and the day fails there. Measuring every derived count at plan time
  would close it, at one ESearch per part — some 37 more on a 37-part day —
  and the verdict above already prefers the loud failure to that standing cost.

  Measured cost of what *was* changed: +3 planning probes on a synthetic
  401,500-record, 64-part day (68 → 71), and 24 on a day whose records all
  share one Entrez date. Not re-measured against the live backend, so the
  "40 planning ESearches" in the table above is the ladder **as it was
  measured** and the current one spends a little more.
- **A planning ESearch failure is a returned `FetchResult`, not a raise.** The
  ladder's counting probes are ordinary ESearch requests and fail like any
  other — a 500, a dropped connection, an `<ERROR>` document `_esearch`
  reports as a `ValueError`. `sync()` absorbs a raise and fails the day either
  way, so this costs no records; what it costs is coherence. The under-cap
  path returns `failed` for exactly this, and one public function answering
  the same transient with a return value or an exception depending on how
  large the day happened to be is a contract with a hole in it — the manual's
  own table of what a partitioned day returns lists return values only. Both
  planning call sites (first plan, and the re-plan a part triggers) now return
  it.
- **The PubMed FTP baseline is not the route, and this is recorded so it is
  not re-derived.** NCBI's own 400 suggests EDirect, and the annual baseline
  plus daily update files at `ftp.ncbi.nlm.nih.gov/pubmed/` are the documented
  way to retrieve in bulk. They lose here on three counts. The baseline is the
  **whole corpus** (~37M records, tens of GB) with no publication-date
  selectivity, so reaching one day's 242,216 records means reading all 37M and
  discarding 99.3% of them — two orders of magnitude worse, per day, than the
  ~562 requests the ladder costs (its ESearches measured, its EFetch pages
  arithmetic over the record count; the comparison survives either way). It
  only wins for a *full-corpus* load, at which point `download_days`' entire
  per-day model is beside the point and the question is no longer "how does
  this fetcher walk a day" but "does bmlib have a second ingestion mode",
  which is a product decision and not this fix. And it has no path at all for
  the ordinary incremental case, which is what `sync()` is. A whole-corpus
  ingestion mode remains open as its own question; nothing in #105 forecloses
  it.
- **A part's own count is reconciled against planning's with the existing
  floor, not with `== 0`.** The rule shipped in #105 refused a part whose
  session ESearch reported zero where planning had measured records, on the
  ground that two of bmlib's own measurements disagree and the weaker one does
  not decide. The review of PR #114 found the argument never depended on the
  collapsed count being *zero*: a part reporting 1 where planning measured
  5,000 was walked, delivered its 1, reconciled that 1 against **itself** —
  which always passes — and was checkpointed as clean. Reproduced: 8 of 20
  parts collapsing 10 → 1 completed the day holding 128 of 200 records, with
  eight parts recorded as having reconciled cleanly. The asymmetry settles it
  unchanged: a part that *delivers* 1 of 5,000 fails the day, so a part that
  *claims* 1 cannot pass. It reuses `SHORTFALL_FAILURE_RATIO` rather than
  demanding equality, because two requests at two instants routinely differ by
  a record and a day recorded `failed` is re-fetched for the life of the
  installation; and a part collapsing to 0 still always fails, since no planned
  part promises fewer than one record. A checkpoint now requires **both**
  reconciles clean, for the reason the delivery one already did: a note dies
  with the run that produced it, so checkpointing a short part lets a later run
  skip it and report no note at all.
- **A day-level count of zero does not overrule that day's own checkpoints.**
  The same rule one level up, where partitioning had newly made it reachable: a
  run can leave a day `failed` with most of its parts stored and checkpointed,
  and if the day-level ESearch then answers a soft zero — the mechanism the
  part-level rule exists for — `fetch_pubmed` completed the day at zero records
  without consulting `completed_parts`, while `sync()` deleted the day's part
  rows in the same transaction. The write that lost the records destroyed the
  checkpoints that would have made re-fetching them cheap. Reproduced: 20
  checkpointed parts and 130,000 records became `completed` at `record_count=0`
  with no part rows, empty `errors`, empty `notes`, and the day was never
  offered again. It fails instead, and the message carries the part count and
  record total because the remedy — deleting the rows if the day really was
  withdrawn — is a judgement an operator makes from it. A quiet day with no
  stored parts is untouched, which is what keeps this from being a blanket
  refusal of every empty day. The accepted cost is that a day PubMed genuinely
  empties stays `failed` until an operator drops its rows — its part rows and,
  since #346, its `download_days` row, whose `peak_count` the next fetch is
  otherwise held to inside the day's refusal window; PubMed emptying a
  120,000-record day is not a thing it does, and the alternative is the silent
  permanent loss above.
- **An over-cap day is partitioned before the history session is checked.** The
  session opened by the day-level ESearch is unused on the partitioned path —
  `_fetch_partitioned` opens one per part — so a count without a `WebEnv` was
  costing a day that was perfectly fetchable, and a failed day is re-offered on
  every later run. The guard still stands for the under-cap path, and if the
  anomaly is not transient each part's own session guard fails the day anyway.
- **`resumable=True` is checked against the fetcher's signature at
  registration.** `sync()` reads the *descriptor* to decide whether to pass the
  three resume keywords, so a descriptor declaring more than its fetcher
  accepts raised `TypeError` inside the per-day handler — recording every day
  of the range `failed`, on every run, forever. Loud, but once per day rather
  than once per mistake, and at a place naming the day instead of the
  registration. A `**kwargs` parameter satisfies the check, since that is how
  the built-in fetchers absorb per-source configuration, and a callable with no
  introspectable signature falls through to the old behaviour rather than being
  refused on an absence of evidence.
- **`PartCheckpoint` is read as strictly as `DownloadDay`, and guarded at the
  same place.** It is the other model on the day-selection path, and #98/#99's
  rules had not been carried across. `from_dict` used `str()` and `int()`,
  which accept everything: a missing column raised `KeyError` and a null raised
  `TypeError` — neither caught by the documented `except ValueError` — a bad
  value reported `invalid literal for int()`, naming neither column nor row,
  and `str(None)` became the literal `"None"`, so a null `part_key`
  deserialised into a key matching no plan and resume degraded to re-fetching
  every unfinished day with nothing raised. `__post_init__` refuses what cannot
  describe a finished part, but imposes **no** `record_count <= promised` rule:
  `promised` counts record elements the server delivered and `record_count`
  those the fetcher parsed, so the two are not commensurable — the conflation
  `_EFetchPage` exists to prevent. And `_load_day_parts` ran *before* the
  per-day handler, inside a source loop carrying only a `finally`, so one
  malformed row escaped `sync()` and left the whole multi-source run with no
  `SyncReport` at all — reproduced with a text value in `promised`, which
  SQLite stores into `INTEGER NOT NULL` without complaint. It fails the day
  instead. Failing *safe* — proceeding with no checkpoints — was rejected:
  fetching a day from scratch would be correct, but recording it `completed` on
  a run that could not read what an earlier run stored is recording success
  over an unknown, and `completed` is never re-offered.

## publications — retractions

- **`bmlib.publications.retractions` has no downloader** (the Crossref
  endpoint 504s freely), **is not a fetcher and never will be without a
  protocol change** (a notice annotates a paper usually not in the caller's
  table — see the design doc's "Why this is not a fetcher"), **is not wired
  into `transparency/` or `quality/`** (both are scoring changes moving
  stored values), and **has no `is_paper_retracted()` wrapper** (keeping the
  pure rule separable from the I/O is what makes it testable).
- **Two values measured against the live export, not reasoned about**: the
  `%m/%d/%Y` / `%d/%m/%Y` ambiguity resolves US-first (confirmed by same-file
  dates whose day exceeds 12), and `_ABSENT_IDENTIFIER_VALUES` holds exactly
  the literals `{"0", "unavailable"}` — a third literal needs its own
  measurement.
- **Any run of zeros is the `"0"`** (bmlib#510's session), one structural
  rule beside those literals, measured for `"00000000"` and generalised: the
  export of 2026-10-21 writes an absent PubMed ID as `"00000000"` (33,800 of
  73,329 paper PMIDs, 34,788 notice PMIDs) and no bare `"0"` is left, so the
  literal stored a bogus PMID on every one of them (unfindable,
  `_canonical_pmid` stripping it to nothing, but returned as `notice.pmid`,
  and a WARNING calling it "not ASCII digits"). Real PMIDs stay unpadded but
  for one, `00069063`, which is kept. A rule over zeros rather than a third
  literal, since there is no PMID 0 however it is padded; in Python and Rust
  alike.
- **A whole export replaces the table** (bmlib#510, the maintainer's choice,
  2026-10-21). `import_retraction_watch_export()` deletes the stored notices
  the new export no longer carries, as the apps' rebuilt `RetractionIndex`
  does; `store_retraction_notices()` stays upsert-only for batch callers.
  Measured, 2026-03 copy against the export of 2026-10-21: 6 of 69,318
  records left — 4 re-keyed (same paper, same nature, a new Record ID) and 2
  retractions dropped outright, neither DOI anywhere in the new file. The
  import removes **every stored notice not among the export's usable rows**, so
  a seventh, record 2558, goes too: still in the October export, but with its
  DOI blanked to `unavailable` and its PMID to `00000000`, which the apps'
  index cannot find either. **The removal is refused above 1% of the stored
  notices a lookup can find** unless the caller passes
  `allow_large_removal=True` (the maintainer's choice of guard): the export is
  sorted by Record ID, newest first (73,328 of 73,328 adjacent pairs), so a
  download truncated on a row boundary loses the oldest records, exactly what a
  replace would then delete. 1% is about 107 times the seven-month churn (6 of
  the 64,133 notices the March copy stores) and was **fixed before a monthly
  series was measured** — do not cite it as measured, and measure consecutive
  months before tightening it. A notice nothing could find counts on neither
  side of the share: the first import over a table an older bmlib filled from
  the padded export removes 2,913 such notices, and counted they would refuse
  a complete export as truncated. A download cut part-way through a row is
  refused structurally instead, as a row shorter than the header (0 short rows
  in either measured export), since that row's Record ID is still carried and
  no share can see it. It also refuses an export in which no notice carries a
  findable DOI, none a PMID (bmlib#509, the Rust index build's rule) or none a
  `RetractionNature` this version recognises; the check belongs to the whole
  import, a batch with no PMID being ordinary for `store_retraction_notices()`.

## publications — retraction status from three sources (#504)

- **The "a notice never flags itself" guard covers `publisher` relations
  only** (the maintainer's choice, 2026-10-18), where the issue worded it
  for every source. Live Crossref, 2026-10-18: the retracted Surgisphere
  Lancet paper `10.1016/s0140-6736(20)31180-6` lists its notices `…31324-6`
  and `…31174-0` in its **own** retraction `update-to`, so the guard as
  worded drops both of its retractions and Crossref alone reads it as a
  concern. Over three `sample=100` draws of `filter=update-type:retraction`
  — 300 notices, 310 notice→paper pairs, since a notice can retract several
  papers — the worded guard cost 1–3 retracted papers per draw and protected
  about one of the 300 notices; Retraction Watch's
  relations were directed correctly in every case seen. Residual: a
  publisher-only symmetric deposit with no Retraction Watch record reads
  clear unless the export has it (1 of 310 pairs, `10.2166/ws.2023.091`).
  Pinned by `surgisphere_lancet_paper_crossref_alone`.
- **A DOI Crossref does not know is `unchecked`, not `clear`** (the
  maintainer's choice, matching bmlibrarian_lite's spec). `unanswered`
  names Crossref, and the parse result says `not_known` rather than
  `unreachable`, so a caller can tell that asking again will not help.
  Consistent with a paper with no DOI, which can never be clear either.
- **The apps keep the export as a Rust-built `RetractionIndex` file**, not
  in SQLite (the maintainer's choice): `bmlib-ffi` deliberately builds
  without bundled SQLite, and option (b), an index bmlib publishes, needs
  hosting and a monthly release job. The desktop keeps Python's existing
  `retraction_notices` table, so Python has no index. An index that will not
  open, and a lookup with no usable identifier (`RetractionIndex::lookup`
  returns `None`), are "not consulted", never "no notices"; an index that
  would hold no notice is refused at build and at open, and so is one
  holding an entry whose keys are not in the canonical form a lookup uses
  (open shares build's rule rather than trusting the file), and a build in
  which no notice carries a paper DOI, or none a PMID — a renamed column,
  which would answer "no notices" for every lookup by the other identifier
  (63,373 and 32,208 of the 2026-03 copy's 69,318 rows carry one) — or none
  a nature this version recognises, every notice then reading `Other` and
  every paper "not retracted" (#522, Python's #509 rule). A
  download truncated on a row boundary cannot be told from a smaller export;
  the FFI README tells an app to compare `notice_count()` with the index it
  replaces.
- **`retraction_status()` takes the lookups' results, not an `answered`
  set**, where the issue sketched `(evidence, own_doi, own_update_to,
  sources_answered)`. Deriving "did Crossref answer?" from the parse result
  inside the rule is what stops five implementations disagreeing on whether
  `not_known` counts; the shared fixture runs every rule case through the
  Crossref parser for the same reason.
- **The deciding entry is fixed by the evidence, not its order** (notice
  DOI, then record ID, after source preference): the desktop's SQL order and
  the app's index order differ, and a stable sort would have shown different
  notices for one paper.
- **The Python parser decodes the body as UTF-8 itself** rather than handing
  bytes to `json.loads`, which would also sniff UTF-16 and UTF-32 where
  `serde_json` does not.
- **A PMID is canonical on both sides of `lookup_retractions`** (bmlib#470's
  rule: ASCII digits, leading zeros dropped), in Python and in the Rust port,
  when a notice is stored and when one is looked up; a PMID that is not
  digits is refused at lookup — **whatever the DOI** (PR #506's second
  review): dropped beside a good DOI, the lookup missed a notice held under
  the PMID alone and still read as consulted. A sentinel (`"0"`) beside a
  DOI is "no PMID" and is not refused. Before, a padded PMID on one side
  only found nothing, and a non-digit one found nothing, and either read as
  "not retracted" — while the Rust index called the second "not consulted".
  Every PMID in the export is canonical today (0 of the 32,208 PMIDs in the
  2026-03 copy's 69,318 rows is padded or carries a non-digit), so
  canonicalising on store moves no row; a table stored before this change
  keeps whatever it was given, and re-storing canonicalises it. Storing a
  non-digit PMID logs a WARNING, since nothing can look it up. Found by PR
  review; five oracle cases.
- **Undated is oldest, for the label too.** An unreadable Crossref date and
  the always-undated PubMed label both lose to any dated reinstatement. That
  is the issue's own rule ("a reinstatement dated later"), kept as written;
  `label_beaten_by_a_later_reinstatement` pins it.
- **`""` stays undated; every other non-ISO date is refused** (#507, the
  maintainer's choice, 2026-10-23). `RetractionEvidence.__post_init__`
  raises `ValueError` for a date that is not `None`, `""`, `yyyy`, `yyyy-mm`
  or a real `yyyy-mm-dd`, so an app's own `05/15/2020` cannot sort as the
  oldest date and let the wrong notice decide. `""` keeps PR #506's reading
  (the shared fixture pins it), so the Rust port's behaviour on every fixture
  case is unchanged. Python only: the FFI's `retraction_status` would have to
  return a `Result`, an API change for the apps, filed for the Rust side.
- **Look a paper up by its PMID as well as its DOI.** 5,886 of the 67,845
  retractions (8.7%) in the 73,283-row export of 2026-10-18 carry no DOI, so
  a DOI-only lookup can miss a notice the export holds under a PMID and still
  count as consulted. The manual says so; the rule cannot know.
- **A lookup that returned a notice of a kind bmlib cannot read has not
  answered** (PR #506's second review). The first cut kept an unknown
  Crossref `type` as `other`, decided nothing, and called the paper clear —
  a negative finding from an input it could not read. Crossref's
  `update-type` facet (`filter=is-update:true`, 2026-10-18, 479,847 update
  records) lists 34 values: the twelve its deposit schema enumerates
  (`common5.3.1.xsd`), case variants, and misspellings of decisive types
  (`retration`, `retracion`, `expression-of-concern`) beside non-types
  (`err`, `comment`, `68818`). So the five inert schema types bmlib did not
  know (`corrigendum` 8,886, `addendum` 1,750, `clarification` 509,
  `new_version` 44,918, `new_edition` 10,898 records) became kinds that
  decide nothing, and anything else is `other`, which leaves its lookup in
  `unanswered`: the paper reads unchecked, never clear, while a retraction
  beside it still decides. An export nature bmlib does not know is read the
  same way (`RetractionNature.OTHER`; 0 rows today). Hyphens are not folded
  to underscores: `expression-of-concern` (6 records) is unchecked, not
  guessed. The kinds partition into five roles — Python names each group and
  a test asserts they cover the enum, Rust's `RetractionKind::role` is one
  exhaustive match — so a kind added later has to choose.
- **Dates compare as ISO text**, so a less precise date sorts before a more
  precise one in the same period (`"2021"` before `"2021-01-05"`). Against
  a reinstatement that is the equal-date rule's answer anyway (it can only
  follow a retraction); against a concern it keeps the concern. Pinned by
  `a_year_only_retraction_and_a_dated_reinstatement` and
  `a_concern_after_a_year_only_reinstatement`. **An undated reinstatement
  lifts no concern**, even an undated one, and `""` is undated
  (`an_undated_reinstatement_lifts_no_concern`, `an_empty_date_is_undated`
  — the second was a Python/Rust divergence, Rust reading `""` as a date
  and calling the paper clear).
- **"Not JSON" is `serde_json`'s reading.** Python's `json` also accepts an
  out-of-range number (as `inf`), an integer literal past the largest float,
  a lone surrogate escape and nesting past 127 levels (serde_json 1.0.151's
  limit, measured), each of which `serde_json` refuses; Python refuses them
  too, so one body never gives Python `served` and Rust `unreachable`.
  Likewise an integer `record-id` past u64, and two items for one DOI fail
  in both. Four parse cases each.
- **Not fixed here, and filed:** an evidence `date` is not checked for ISO
  shape at the FFI or `from_dict` boundary (#507); a `CrossrefResult` did
  not carry its DOI, so a result filed under the wrong paper was not caught
  (#508, since fixed: a served result carries it, and one for another DOI
  is no answer); Python's import path had no "a whole identifier column is missing"
  refusal, which the Rust index build has (#509, since fixed by
  `import_retraction_watch_export()`); and records Retraction Watch drops
  between monthly exports stayed in the desktop's table while the app's
  index rebuilds without them (#510, since fixed by the same function). No Record ID repeats in the
  2026-03 copy (0 of 69,318 rows), so the other half of that divergence has
  no population today.

## quality — Cochrane assessor (merged, PR #54)

Full reasoning in `docs/superpowers/specs/2026-08-05-cochrane-assessor-design.md`
and `docs/manual/quality.md`; every claim below has a named test.

- **Nothing is fabricated to fill a gap:** `assess()` returns `None` on
  failure rather than nine defaulted "Unclear risk" domains;
  `collapse_risk_of_bias()` raises on an unrecognised `bias_type` rather than
  skipping it into a `BiasRisk` that looks complete; `unclear` outranks `low`
  in its worst-wins reduction; `_enrich_with_cochrane()` does not copy
  Cochrane's `evidence_level` onto the assessment's; `study_id` comes from the
  caller, never parsed from an author list.
- **`_ASSESSMENT_ATTEMPTS = 2`, not 1 or 3** — `chat_json()` already retries
  inside each attempt; two keeps the worst case at six model calls.
- **Oversized text is condensed in exactly two passes** — digest, then one
  nine-domain judgement, no per-chunk verdicts to merge (blinding needs the
  whole Methods in view) — and **`_condense()` checks `len(digest)` against
  the budget, not `ProcessingStatus`**: `TRUNCATED` names the recursion
  ceiling, not the size of what it produced (a 21,269-char digest was measured
  emerging from a 200-char budget). Carries a negative control,
  `test_the_guard_does_not_reject_a_digest_that_actually_fits`.

## quality — reading a model's JSON (issues #295, #310, #312, #317-#320)

The rule and every site are in `bmlib/quality/_json_fields.py`; the tests are
`tests/test_quality_narrowing.py`.

- **A partial `cochrane_assessment` is read back as the dict it was** (#310,
  the maintainer's choice, 2026-09-27). `QualityAssessment.to_dict()` writes a
  non-model value through verbatim, so `from_dict()` has three options for one
  that is not a complete assessment, and two were refused. Raising loses every
  Tier 1-3 field on the row. Nine defaulted "Unclear risk" domains is the
  fabrication the bullet above refuses; the Rust port read an absent section
  that way until #332, and now refuses it as Python does.
  So the field holds a `CochraneStudyAssessment` only when one was complete.
  Do not "fix" it to always hold the model.
  `test_the_issues_reproduction` pins it. It rests on
  `CochraneStudyAssessment.from_dict` raising `ValueError`, and nothing else,
  for any *dict* it is given (`TestAnIncompleteAssessmentIsRefusedByName`, six
  tests). That is why an unreadable `created_at` reads as absent rather than
  raising. As a `ValueError` it would quietly demote a complete assessment to
  a plain dict, and as a `TypeError` it would escape.
- **A refused model value is logged at DEBUG, not WARNING.** No draw of model
  replies exists to set a level from, and the readers this replaced dropped the
  commonest wrong type (`"45 participants"` for a count) in silence. Two
  WARNINGs predate the rule and are kept: `_clamped_confidence`'s, and
  `RiskOfBiasJudgement.from_string`'s for an unrecognised judgement. The
  assessor still stringifies a judgement before that lookup. It is never
  stored as text: anything outside the vocabulary becomes "Unclear risk".
- **A number is not stringified into a stored text field**, and a string is
  not coerced into a boolean. `str(5)` is an `evidence_level` nobody named,
  and `bool("no")` is `True`. Both read as unstated. A numeric *string* is
  parsed into a count or a score, as `int()`/`float()` always did in the two
  LLM tiers. For the Cochrane counts and scores that is new: `main` kept the
  raw value.
- **An empty string is kept on read-back**: `text_or` defaults only a
  non-string, as the `data.get(k, default)` it replaced did. The Cochrane
  assessor reads the model's own empty answer as unstated
  (`as_text(...) or default`), as its `str(x or default)` did.
- **`CochraneStudyCharacteristics`'s identity fields are not narrowed,
  `study_id` included.** They are the caller's, not the model's, and a caller
  who stored a `pmid` or a `study_id` as an `int` would lose it to `as_text`.
  `study_id` defaults only when it is absent or `null`. `created_at` is the
  exception, because it is parsed rather than stored.

- **A Tier 3 result naming no design is discarded, not retried** (#489).
  `QualityManager` falls through past it as past a failed Tier 4, so a
  conclusive Tier 1 stands and an inconclusive one goes to Tier 2. Its
  bias detail, strengths and limitations go with it, and so do
  `is_randomized`, `is_blinded` and `sample_size`, which `passes_filter`
  reads: kept beside Tier 1's design they would be the deep tier's account
  of a paper it could not classify. `QualityAgent` does not re-ask the
  model, as bmlibrarian_lite PR #568 does, because the reply parsed and the
  system prompt's rule 3 asks for `null` or `"unclear"` where the text is
  unclear, so neither is off the schema. A label outside the design list is,
  and is not retried either: nothing has measured how often one occurs, the
  DEBUG line `as_design` writes naming it is what a draw would count, and a
  recurring one is answered by extending `STUDY_DESIGN_MAPPING`, not by a
  second call. A retry is a second capable-model call on every such paper;
  nothing has measured how often one would name a design. **`other` is an
  answer**, though it maps to `UNCLASSIFIED` and so still fails any
  `min_tier`: the model classified the paper, and overruling a named design
  with Tier 1 is a different rule from treating no answer as none. The
  discard is INFO and the sentinel DEBUG, not one WARNING: the branch is two
  populations, and the sentinel's failure is already a WARNING where it
  happened (`docs/SESSION-RULES.md`, #218). `TestATier3ResultNamingNoDesignIsNoAnswer` pins the fall-through,
  and `rust/bmlib/tests/tiering.rs` the port's.

## quality — the rule-based extractors' three signals (#294, #297, #298)

All three were decided by the maintainer (2026-09-28), each on the
recommended option, once a draw was in front of them. **The abstracts**: 5,999
Europe PMC `SRC:MED` English abstracts (5,976 unique PMIDs), the first 300 by
relevance in each of twenty strata — seven PubMed publication types
(`Randomized Controlled Trial`, `Controlled Clinical Trial`, `Clinical Trial`,
`Observational Study`, `Systematic Review`, `Meta-Analysis`, `Case Reports`) ×
2006 / 2014 / 2023, less `Observational Study` 2006, which has no records;
`Controlled Clinical Trial` 2023 returned 299, hence 5,999 rows — with the
publication type as ground truth. **The full text**: the 7,410 articles of
the served bundle `PMC10030002_PMC10040000.xml.gz` whose abstract and body,
tag-stripped, hold at least 500 characters. Figures below are over unique
abstracts unless they say rows. The tests are in `tests/test_extractors.py`.
**The draw is re-takeable since #368** (`scripts/sample_extractor_signals.py
abstracts --draw relevance`), and re-taking it on 2026-10-09 reproduced it: the
same 5,976 unique PMIDs, and against the pre-#370 extractors **225 size, 18
power and 17 CI moves** (16 here plus the one PR #370's review added), with the
old code crediting power in 22 and a CI in 1,308 — every abstract move and
credit count below to the unit. What a re-take cannot reproduce is stated as
the audit's own: the hand-read verdicts (genuine against false credits), the
counts under rules that were considered and not adopted, and the keyword-level
"584 of 914 RCT abstracts match none", a different quantity from the re-take's
577 of 914 reading `unknown`. The full-text population reproduces too (7,410), and its power
moves exactly (207 lost, 135 gained), but **its 724 size and 92 CI moves do not**:
the same rule gives 715 and 76 at PR #370's final commit, and none of the
eight commits that touched the module gives 724 or 92. Quote those two as
the audit's, not as re-derivable. The committed evidence is now a random
draw, recorded in the next entry.

- **#298 is closed as measured-empty, and the priority order is kept.** The
  issue's shape, an RCT abstract contrasting itself with quasi-experimental
  designs, occurs in **0 of 914** RCT abstracts (914 rows, every one a
  unique PMID). Both remedies were
  measured and neither improves one result. Putting `rct` ahead of
  `quasi_experimental` moves 8: five non-randomised trials and two reviews
  become `rct`, and the one abstract labelled RCT that becomes `rct` describes
  itself as a "nonrandomized controlled single arm trial". The Rust port's
  clause-level contrastive veto (`compared with`, `in contrast to`, …
  disqualifying any type's match) moves 23 on its own and improves none,
  because `compared with` is ordinary RCT prose ("a randomized controlled trial
  of A compared with placebo"). What changed is the docstring, which read as if
  a clean lower-priority match were always reachable;
  `TestTheFirstTypeInPriorityOrderWins` pins the decision. **Do not reorder the
  priority** without re-running the draw. The one RCT the priority order seemed
  to lose (`a randomized, prospective, open-label trial`) classifies
  `quasi_experimental` through that type's own keyword `open-label trial` *and*
  matches no RCT keyword; 584 of the 914 RCT abstracts match none. That was
  issue 367, answered by patterns rather than keywords in its own entry below.
- **The exclusion window includes the keyword.** `has_exclusion_pattern` reads
  `text[start : keyword_pos + len(keyword)]`. `_iter_keyword_positions` finds
  `randomized controlled trial` *inside* `non-randomized controlled trial` (the
  hyphen is a word boundary), so the exclusion that must fire is the one
  containing the keyword. This shipped in 0.10.0 and did not change; it is
  recorded because the Rust port ended its window at the keyword and read 28
  abstracts as RCTs, 27 of them among the 896 unique `Controlled Clinical
  Trial` abstracts (issue 366). `test_the_window_includes_the_keyword_itself`
  pins it.
- **A power bonus needs the study's own calculation, not a mention of power**
  (#297). The issue asked for a negation guard. The draw moved the remedy: of 22
  power-positive abstracts only 9 reported the paper's own calculation, and a
  negation word catches 1 of the other 13, which *discuss* power ("low
  statistical power", "future studies with sufficient statistical power", the
  original trials' calculations). So bare `statistical power` and `power to
  detect` left `POWER_CALCULATION_KEYWORDS` — which does not reach the last
  of those: "derived from power calculation data of the original trials"
  (PMID 25074869) is a keyword match and still one of the 4 false credits.
  A power stated as a quantity from 50% up to, not including, 100% counts
  instead (`QUANTIFIED_POWER_PATTERN`),
  as do `G*Power` and "the sample size was calculated"
  (`POWER_CALCULATION_PATTERNS`). A keyword takes a plural. On the abstracts
  that credits **16 genuine calculations and 4 false, against 9 and 13**. In
  full text 207 articles lose the bonus and 135 gain it. Of the losses, 184
  carry no calculation phrase — a random 20 are all discussions of power — and
  23 are denials. Of a random 25 gains, 24 are calculations and 1 a neural
  network's learning-rate schedule (`power = 0.9`). **The 50% floor is a
  convention, not a measurement**: a calculation sets power at 80% or 90%, and
  the floor exists to refuse a cycling paper's "mean power of 1.0%". A power
  after "predictive", "diagnostic", "explanatory", "discriminative" or
  "prognostic", or a fraction followed by watts, is not a study's; a table's
  "Power 91.82%" or a laser "operated at 80% power" still reads as one, since
  nothing in the text says otherwise.
- **A CI bonus needs a confidence interval, not the letters CI** (#297). **No
  CI-positive abstract of 1,308 loses the bonus to a denial**: the draw holds
  one denied CI mention ("no confidence interval given"), in an abstract that
  reports a CI elsewhere. What the draw found instead was the bare `\bCI\b`
  token crediting 16 abstracts that report no interval — 11 a cardiac index, a
  cochlear implant, cognitive impairment or a chronicity index, the rest
  contrast-induced AKI, a group label and the like. In full text 92 articles
  lose the bonus (the audit's count; the same rule re-derives 76, #368); every
  one of the 92 was read, and 91 are other abbreviations (curies,
  microscope models, chemical ionization, configuration interaction, a
  phylogenetic consistency index) and 1 a real denial. A `CI` now counts after a
  percentage, before an interval or a percentage, or beside a bound; a number
  alone is not an interval (`CI-994` is a drug). The first cut of that interval
  test lost four real full-text CIs (a semicolon between the bounds, a
  percentage on each, `CI-95%`), which the rule now reads. The case keeps
  `cis-9` out, except that a lowercase `ci` counts after a percentage.
- **A denial must govern the mention** (#297). `is_denied` refuses a mention
  with a negation at most three words before it — words or a percentage in
  between, no blank line and no preposition attaching the mention to another
  noun — or a negated verb of reporting straight after it. It is this narrow
  because a CI is reported next to exactly the vocabulary a wider window reads:
  the Rust port's ±40-character window refused 16 genuine CI reports in the
  abstracts ("95% CI 0.46-1.49, P = .92), with no difference") and found no
  denial. Letting a percentage sit between a negation and its CI briefly made
  table column headers and "no overlap between the 95% CI" deny a reported CI in
  full text; the blank-line and preposition rules are what refuse those. In
  full text the rule fires on 41 power mentions in 39 articles and 9 CI mentions
  in 6. Every mention it refuses denies a calculation or a CI: most the study's
  own ("No sample size calculation was performed"), some other studies' ("four
  studies did not conduct a priori power analyses"), one a checklist rubric and
  two statements that no method exists. A denied mention never cancels a later
  credited one.
- **A count never starts inside a larger number** (#294). The issue asked for
  comma groupings. The draw's separators beside a count are a comma (192), an
  ASCII space (8), a thin space (3), a no-break space (2), a punctuation space
  and a hair space (1 each), and all of them group; so does a narrow no-break
  space. The ASCII space is the one that could join two numbers ("week 12 150
  patients"), and it is kept on measurement: in full text it groups 100
  captured counts and every one printed was a genuine grouping (`N = 92 632`).
  A period does not group: "2.9 patients" is a decimal, and the one
  period-grouped count ("35.020 patients") is refused rather than guessed at.
  The lookarounds do the refusing: `(\d+)` returned the digits after a decimal
  point (`0.32 patients` read 32), a grouped count above `max_n` now reads as
  out of bounds rather than as its last group, and a comma not followed by
  three digits ends a count (`n=120,45% female` reads 120). `'` and `/` are not
  guarded (`8/116 patients` reads 116). The repeats are bounded, since
  unbounded they made a long run of triples quadratic and a long enough number
  raised out of `int()`. `n =` became a whole word at the same time: "mean =
  118.45" and "postintervention = 733.88" ended in `n =` in 20 abstracts,
  deciding the size in 4, and in full text the rule also drops chromosome
  counts ("2n = 32"). 225 abstract sizes and 724 full-text sizes move (the
  724 is the audit's count; the rule re-derives 715, #368); a
  sample of every kind of move read as a correction.
- **Every whitespace run in the power and CI patterns is possessive.** Three
  adjacent optional runs backtracked cubically: 2,000 spaces after "power"
  took 51 s and after "CI" 16 s. `test_long_runs_of_whitespace_or_digits_stay_fast`
  pins it. The percentage-first CI pattern starts no `\d+` inside a number
  (`(?<![\d.])`), since without it a digit run was quadratic: 5 s at 20,000
  digits, 129 s at 100,000.
- **PR #370's review: six corrections, measured against the PR's own head.**
  Over the same two populations they move **1 of 5,976 abstracts** (a
  `CI95%` report gains the CI bonus) **and 0 of 7,410 full texts**, so each
  rests on its shape, not on a population.
  - A CI in bmlib's own PubMed Markdown counts: the fetcher writes `<sub>` as
    `~95%~` and `<i>` as `*CI*`, and `_CI_MARKUP` read `*`/`_` but not
    `~`/`^`. So does a tag-stripped `CI95%` (a `CI` directly before a
    percentage), which has no word boundary before the digits.
  - **A CI stated with its interval is never denied** (`_states_its_interval`).
    A negation within three words of a mention carrying its own bounds is a
    table row's label ("No adverse events 95% CI 0.1-0.4", "Never smokers"),
    not a denial: nothing can deny a CI that states its interval. A mention
    stating no interval is still refused, so a table header "Variable Yes No
    OR 95% CI P" is still read as denied — a direction, since it only costs
    the bonus when no other CI in the text survives.
  - The after-side reads no further across a blank line than the before-side
    does, so a table's "95% CI" header does not take the next cell's "Not
    reported"; it takes modal verbs and "been"/"be" after the negation ("has
    not been performed", "could not be attained"); and it refuses a power the
    study says it missed ("a power of 80% was not achieved").
  - "not only" is not a negation ("We not only performed a power
    calculation").
  - A count after prose punctuation is read (`Of these,120 patients`): the
    lookbehind refuses a period or comma only after a digit.
  - **"with" stays among the prepositions that end a denial's reach, and the
    measurement does not decide it.** It leaves "The study was not designed
    with 80% power" credited; removing it moves 0 of 5,976 abstracts and 0 of
    7,410 full texts. The test pinning it pins a direction.

## quality — RCT recall, and what the patterns refuse (#367)

The maintainer chose to ship (2026-10-12) once the full-text trade below was
in front of them. Every figure is over the sampler's committed random draw
(5,954 abstracts, labelled by PubMed type), unless it names the served
bundle `PMC10030002_PMC10040000.xml.gz` (7,410 articles). For the full text,
PubMed publication types were fetched from Europe PMC for every PMCID
(2026-10-11, all 7,410 typed). That was a scratch measurement, so nothing
in the repo re-derives the full-text label columns.

**Which figures the committed corpora re-derive.** They record each record's
labels and the shipped signals, not its text. So the before-and-after figures
(recall, precision, the moves, reviews read as `rct`, the 144 reviews
released) re-derive from `main`'s and this branch's corpus files. The
counterfactuals do not: the patterns switched off, singular-only for every
type, the 155 of 184, the 209 of 403, the 159 / 80 / 27 / 12 / 4 and 31 / 27
/ 16 / 4 rows, the 3 + 1 lost RCTs, the 11 RCTs a stricter split guard cost,
and the subject tally. Those were taken on the draw's texts cached in a
scratch directory, re-fetchable with `remeasure`'s fetch, and nothing in the
repo holds them (PR #455's review).

- **What ships.**
  - `STUDY_TYPE_PATTERNS["rct"]` reads a design name ending in a singular
    "trial", "study", "design" or "experiment", and six allocation shapes.
  - The `rct` keywords stop matching a plural (`SINGULAR_ONLY_STUDY_TYPES`).
  - The exclusions gain `non-random` and `not random`, and the named
    non-random designs (below).

  On abstracts, RCT recall goes 348 → 762 of 1,056. The share of `rct`
  results that are PubMed RCTs goes 57.0% → 82.4%, from 611 results to 925.
  Reviews read as `rct` go 184 → 51.

  628 abstracts move. 4 RCTs are lost:
  - 3 are secondary analyses that name their parent trials only in the
    plural.
  - 1 is a design list, "double-blind, randomized (1:1), two parallel arms",
    which carries no subject word for the ratio form's guard to accept.
    Recovering it needs a special case for one record, and was left.
- **The singular rule is `rct`'s alone.** With the patterns off, it moves
  reviews read as `rct` 184 → 29 for 7 RCTs (348 → 341). Singular-only for
  every type also costs 47 reviews their `systematic_review` reading (21 of
  them become `meta_analysis`) and 10 case reports their `case_report`.

  The change releases 144 reviews from `rct`. 137 go to `unknown` and none
  to a review type, because their wording is one no review keyword reads
  ("meta-analyses", "systematically searched", a named database); the other
  7 go to non-review types (3 `case_series`, 2 `case_report`, 1
  `cohort_retrospective`, 1 `pilot_feasibility`). Reviews read `unknown`
  number 403 now against 275 before, and 209 of the 403 use review wording
  no keyword reads. #453 has it, with its precision unmeasured.
- **What the allocation patterns refuse.** Each is from a false credit in the
  served full text or the PR's review.
  - **A subject that is not a participant**: an order, a dataset, samples,
    cells, cell lines, items, stimuli, a presentation.
    - Each allocation pattern but "we randomized" tests the word before its
      verb, or before the auxiliary, or before a parenthetical after it.
    - The pattern reading "<subject> were randomized" takes every auxiliary
      form, so the others refuse a word that is one.
    - The first cut guarded two of the six. The review's "the samples were
      randomized into two batches" and "the cells were assigned randomly"
      read `rct` through the other four.
    - The pre-existing keyword "randomly assigned" still reads any subject.
    - The evidence was a tally over non-RCT full text of the word before an
      auxiliary and a randomisation verb. It was led by `mice` 121 but held
      `samples` 11, `data` 11, `dataset` 7 and `order` 4. Among RCT abstracts
      it was `patients` 130 and `participants` 51.
  - **A model's split**, within 60 characters: a training word (training,
    derivation, development, discovery) and a validation word (validation,
    test, testing) in either order within 40 characters, the second ending
    the phrase — a set, cohort, group or sample noun, punctuation, a
    parenthesis or the end of the text follows it — or one split word naming
    a set, cohort or data ("a training set"). One split word alone is not
    refused, because it is an RCT's arm: "randomized to training or control",
    "to a test or a control diet". The first cut refused any one of the
    words, which cost 11 PubMed RCT abstracts, at least 8 of them genuine
    allocations.
    - The shipped first version read the two words in one order only and
      took any second word, so "into test and training groups" read `rct`
      and "randomized to cognitive training or control, with testing at
      baseline" read `unknown` (PR #455's review). Both orders and the
      ending move 0 of 5,954 abstracts and 0 of 7,410 full texts, so they
      rest on fixtures. The ending admits a parenthesis because "training (n
      = 103) and validation (n = 48) cohorts" is a split; without it, that
      one record read `rct`.
  - **"Randomly selected"**, which is sampling. It was in the first draft's
    verb list.
- **The engine costs, both found by the PR's review.**
  - "multicenter" matched two modifier alternatives, so a run of them before
    a failing terminal backtracked exponentially: 6 s at 24 repeats in
    Python. The counted alternative no longer takes "multi" before "centre".
  - Tried at every word, the subject test exhausted `fancy-regex`'s default
    backtrack limit in the Rust port on 73k characters of prose, and
    `.flatten()` dropped the error, so a long article read `unknown`. Each
    pattern now opens with a lookahead for its own literal. The port also
    raises the limit and reports an engine error at ERROR rather than
    dropping it, which covers the sample-size, power and CI patterns that
    hit the same limit by 219k.
- **Refused on measurement: "placebo-controlled" and "double-blind" without
  a randomization stem.** 159 of the 619 RCTs `unknown` on `main` carry no
  `random` stem.
  - Of a random 8, five were secondary analyses or sub-studies that never
    say how the trial allocated. The other three describe a
    placebo-controlled or double-blind trial without the word, one of them
    a fixed-order within-subject design.
  - Matching `placebo[\s-]controlled` against `main`'s unknowns would gain
    80 RCT abstracts, against 27 `Controlled Clinical Trial`, 12 review and
    4 clinical-trial abstracts.
  - On top of what ships it would gain 31 of the 256 RCTs still `unknown`,
    against 27, 16 and 4.
  - `Controlled Clinical Trial` is PubMed's type for a trial that may not be
    randomized.
- **Kept, knowingly: a randomized animal experiment reads as `rct`.**
  "Pigs were randomly divided into two groups" is an allocation, and the
  existing keyword "randomly assigned" already credited the same shape. The
  vocabulary has no animal-study type.
- **The full-text trade (#454).** 378 of 7,410 articles move. `rct` results
  go 422 → 656, and the PubMed RCTs among them only 46 → 56 of 101. Of the
  rest, 6,571 articles carry none of the six labelled types, and many 2023
  articles are not yet MEDLINE-indexed, so the miss rate is unknown. A
  hand-read of the moves found own-design RCTs beside cited ones, plus
  animal experiments. Full-text typing already credited a cited RCT through
  the keywords, which is why the question is filed as a design one and not
  a pattern one.
- **The exclusions read a window, not a word.** An exclusion vetoes any
  `rct` match that starts within the 50 characters after it, or contains it,
  however far the match runs: `has_exclusion_pattern` reads `text[pos - 50 :
  pos + len(match)]`.
  - `nonrandom` was dropped before it shipped. A mutant removing it survived
    because no fixture reached it. It is reachable, but it would refuse an
    RCT drawn from a nonrandom sample ("From a nonrandom sample, patients
    were randomized"), and it moved nothing on either corpus.
  - `non-random` carries the same cost, and is kept for the keyword "random
    allocation" inside "non-random allocation".
  - `non-random` and `not random` move 0 of 5,954 abstracts and 0 of 7,410
    full texts, so they rest on their fixtures.
  - **The named non-random designs were added by PR #455's review**:
    `non random`, `quasi-random`, `quasi random`, `quasirandom`,
    `pseudo-randomi`, `pseudo randomi` and `pseudorandomi`. The design
    pattern reads `\brandomi[sz]ed` after a space or hyphen, so "a
    quasi-randomized controlled study" and "a non randomized controlled
    study" read `rct` where `main` read `unknown`. They move 0 records on
    either corpus.
    - `pseudo` takes only the design's stem. In the served full text
      "pseudorandom" is mostly a stimulus order or a number generator, and a
      "pseudorandom number" sequence can allocate a genuine RCT. Every
      "quasi-random" occurrence in either corpus was a design label, so that
      one takes the bare stem.
    - A joined form leaves no word boundary before "randomized", so the
      design pattern never reaches it. It refuses an allocation inside its
      window ("in this quasirandomized study, patients were randomized"),
      which is what its fixture pins.
- **Mutation: 23 mutants on the first PR's code, 23 killed, and 18 on PR
  #455's review fixes, 18 killed**, the Rust-transcription test filtered
  out, since it fails on any edit to a Python pattern. These are the
  data-split guard on each of its six patterns, both halves of each subject
  guard, and every new exclusion and denylist word. Earlier sweeps' 5
  survivors were each a fixture gap and each has its fixture. The lookaheads
  are speed-only, so a mutant removing one changes no outcome.
- **The Rust table is held to Python's by a test**
  (`TestTheRustPortTranscribesThePatterns`), not only by the oracle. The
  oracle replays behaviour cases (636 now) and cannot see an edit no case
  reaches. The test also refuses a table element outside any `concat!`, and
  a second one holds the exclusion list and the singular rule.
- **The Rust engine (PR #455's review).** A search `fancy-regex` gives up on
  is reported with the signal it was for and the text's length. The
  denial and not-a-study-power checks answer "refuse" on an engine error,
  where they used to answer "no match" and credit a mention the text denies.
  `extract_study_type` matches lazily, as Python's generator does, so it
  searches no further than Python would. That the signal still returns a
  determinate answer after an engine error is #456, a design question.

## quality — a review read by how it searched, and the refused plural (#453)

Decided by the maintainer once both corpora were measured; PR #539's review
narrowed the keywords and added exclusions. Argued inline at
`_REVIEW_DATABASE` and `STUDY_TYPE_EXCLUSIONS` in
`bmlib/quality/extractors.py`.

- **What ships.** Four `systematic_review` keywords ("systematically
  searched", "systematically reviewed", "systematic search", "systematic
  literature search") and two `STUDY_TYPE_PATTERNS["systematic_review"]`
  patterns reading a search of a named database ("we searched PubMed,
  Embase", "a search of MEDLINE", "MEDLINE and Embase were searched"). **The
  window is not a sentence**: no full stop or semicolon may fall between the
  search and the database, within 60 characters (80 before "was/were
  searched"), so a "?", "!", ":" or line break does not end it and an
  abbreviation's full stop does. On the random abstract draw 421 of 5,954
  move: 418 PubMed reviews (417 gaining a review type, and one "non-systematic
  literature review" losing it), 2 Network Meta-Analyses (a type `LABEL_ORDER`
  did not then name; their bare `Review` labels them `review_only` since #540)
  and 1 case report with a literature search. Reviews read
  `unknown` go 403 → 220 and `rct` 51 → 27; 195 reviews move `meta_analysis`
  → `systematic_review`, the same label and the same score.
- **"systematically identified" is refused** (PR #539's review): it moved 0
  abstracts and 8 full-text articles, none of them a review — gene families,
  patients found by ICD code, "these points were not systematically
  identified". Pinned by `TestAReviewIsReadByHowItSearched`.
- **"systematically reviewed" is kept, knowingly.** It reads 15 reviews on the
  abstract draw (without it 7 would read `unknown`, 2 a primary design and
  6 `meta_analysis`) against 9 full-text articles, mostly a cited paper's review ("Akbar et
  al. systematically reviewed") or a chart review. The ROADMAP passes the
  extractor abstracts; the known false positives are pinned.
- **Exclusions, and the one refused.** `STUDY_TYPE_EXCLUSIONS
  ["systematic_review"]` is "non-systematic", "nonsystematic", "non
  systematic", "not systematic" and "evidence before this study", the last
  being the Lancet family's "Research in context" panel, in which a trial
  reports the search behind its own question — 5 served articles read as
  reviews by it, one a phase 3 RCT. On abstracts they move 1 record (the
  non-systematic review above); in full text they return 6 articles to their
  own design and take 1 narrative review out of `systematic_review`, where
  #454's priority-first rule then reads its excluded "case reports". **"no
  systematic" is not one**: a review's motivation says "no systematic review
  has been undertaken", which refused 3 reviews of the abstract draw.
- **The full-text cost was taken.** 66 of 7,410 served articles move, 65 of
  them to `systematic_review`, and 30 of those 65 carry a `review-article` or
  `systematic-review` `article-type`, or "review" or "bibliometric" in the
  `<title-group>` text (a proxy: the bundle carries no PubMed label). The
  other 35 are 28 research articles, 3 case reports, a brief report, a letter,
  an editorial and a data paper: a database search in the methods, a cited
  paper's review, a "systematic search" of something other than the
  literature — #454's priority-first rule, which is why the ROADMAP says to
  pass the extractor abstracts.
- **The plural "meta-analyses" is refused** (with "metaanalysis",
  "meta-analytic"). On abstracts it added 43 reviews for 3 non-reviews (two
  observational studies citing earlier meta-analyses, one trial reporting
  "a set of meta-analyses" of its own); in full text it moved 78 articles for
  2 reviews. Measured before PR #539's review narrowed the keywords. Reverse it
  knowingly: `tests/test_extractors.py::TestAReviewIsReadByHowItSearched` pins
  the refusal.
- **A narrative review is rarely misread** (#540, measured 2026-10-24 on a
  displaced draw, `tests/data/extractor_abstracts_review.json`: 300 PubMed
  `Review` abstracts a year, 2006/2014/2023). Of the 760 labelled
  `review_only` (`Review` and no more specific type), #453 moves 7, all to
  `systematic_review`: 2 were `meta_analysis` already, 3 are database-searched
  reviews (one a two-reviewer extraction, one an integrative review "by a
  systematic search", one leaving `rct`), 1 is borderline (a "literature
  review" stating its databases and 61 included articles) and 1 is a narrative
  review whose "systematic search" was a laboratory's, in 2006 — 1 or 2 of 760
  (0.1-0.3%, upper bound 1.0%), read by hand. 21 more `review_only` records
  read `systematic_review` without #453. `review_only` is not "narrative":
  before PubMed's `Systematic Review` type (2019), a systematic review often
  carries `Review` alone.
- The counterfactuals (each component alone, the plural's figures, the
  keyword and exclusion variants) were taken on the draw's texts cached in a
  scratch directory and the served bundle; nothing in the repo holds them.
  The shipped figures and the title proxy re-derive from `main`'s and this
  branch's corpus files and the bundle.

## scripts — the extractor sampler (#368)

`scripts/sample_extractor_signals.py` re-takes the populations the extractor
decisions above were taken on, and three committed corpora
(`tests/data/extractor_abstracts.json`, `tests/data/extractor_fulltext.json`
and #540's displaced `Review` draw, `tests/data/extractor_abstracts_review.json`)
record what the current `extractors.py` returns on them.
`test_the_committed_corpus_was_measured_by_these_extractors` fails on any edit
to that module until all are re-measured, so a change ships with its moves.
The maintainer kept both halves of that pin (2026-10-10), the full-text
half's need for the local bundle included. The pin is of the module's raw
bytes, so a comment-only edit counts. The first runs, on 2026-10-10 —
`remeasure` live, `fulltext --baseline` offline — each read 0 moves and 0
moved texts; PR #452's review fixes re-ran the full-text half (2026-10-11)
and read 0 moves again.

- **The committed abstract draw is random, not the audit's relevance page.**
  Each of the twenty-one strata is enumerated whole (312,831 records summed
  over the strata — a record in two strata is counted in both — 2026-10-09)
  and 300 PMIDs sampled per stratum from the sorted pool with a
  seed per stratum, so the draw depends on the population and the seed and the
  corpus carries each population's digest. The relevance page is kept as
  `--draw relevance`, for validation, and refused at the committed path. **It
  moves #367's headline**: on the random draw `extract_study_type` returns
  `unknown` for **619 of 1,056** RCT-labelled abstracts, **58.6% [55.6-61.6]**,
  against **577 of 914, 63.1% [60.0-66.2]** on the relevance re-take — a
  majority either way, so #367 stands, but quote the random figure. Both are
  of the RCT-labelled abstracts *in that draw*, its three years unweighted, and
  not a rate for PubMed's RCTs.
- **The population is a union of cursor walks.** Europe PMC's cursor walk
  repeats some records and misses as many, or ends short. One run had 11
  faulty walks in 7 strata, and Case Reports 2023 (54,486) faulty three walks
  running; the committed run had 16 in 12 strata. Both counts are from those
  runs' stderr, which nothing kept: the committed corpus records only how many
  walks each stratum took, and a stratum row has recorded its walks' faults
  (`walk_faults`) only since PR #452's review. Each faulty walk misses
  different records, so walks are unioned until the union holds exactly
  `hitCount` PMIDs (`WALK_ATTEMPTS = 6`). The draw is refused if the count
  moves between walks or the union overshoots. The committed run reconciled
  every stratum, nine of them on a second walk and one on a third. **A
  population of zero needs two walks that agree** (PR #452's review): one
  empty answer is also what a transient empty response looks like, and one
  stratum is genuinely empty (`Observational Study` 2006), so a zero is
  confirmed rather than refused. A corpus in which *no* stratum holds a record
  — what a query Europe PMC stopped understanding looks like — is ERROR.
- **The labels are the audit's, exact PubMed types, and a phrase search
  draws past them.** `PUB_TYPE:` is a phrase search, so every stratum draws
  types the six labels do not name: 244 of the 5,954 measured records carry
  none of them. **214** come from the `Clinical Trial` strata ("Clinical Trial
  Protocol" 92, "Clinical Trial, Phase I/II/III", veterinary trials), and 30
  from four others — 13 from the RCT strata ("Randomized Controlled Trial,
  Veterinary"), 9 from `Meta-Analysis` ("Network Meta-Analysis"), 6 from
  `Observational Study` (its veterinary type) and 2 from `Systematic Review`,
  which carry Europe PMC's JATS article type `systematic-review` and no
  PubMed type (`pubTypeList` mixes the two vocabularies). The report prints
  what they carry instead of folding them in. Which label each deserves is a
  decision, not a count (#451).
- **The text is the audit's, not every caller's.** Abstracts are Europe PMC's
  `abstractText` with its HTML; bmlib's PubMed fetcher stores escaped
  Markdown. Full text is every `<abstract>` then every `<body>`, tags to
  spaces, entities decoded — of six strippings tried, the only one giving the
  audit's 7,410, and wider than the article's own text (a `<sub-article>`'s
  body is in it). **Of the 708 articles below the threshold, 634 carry no
  `<abstract>` and no `<body>` the rule matches** (counted since PR #452's
  review, header `no_text_elements`): the threshold drops 74 articles on
  length, and the rest have nothing for the rule to read. Counted apart so a
  rendition the patterns stop matching shows as such rather than as short
  articles.
- **Identifiers, not text.** A row holds the PMID or PMCID, the publication
  types, a SHA-256 of the text read, its length and the four signals.
  `remeasure` re-fetches and diffs, counting a record whose hash moved apart
  from what the code moved and a record whose publication types moved apart
  from both — the types are the confusion's ground truth, and PubMed
  retro-types records — and fails while any lookup failed, refusing `--write`,
  since a transient hole written over a measured row thins the corpus below
  the threshold that would report it.
- **Only Europe PMC's answer is written as one** (PR #452's review). A
  lookup page vouches for a PMID it omits (`absent`) only where it delivered
  every record it counted, each a distinct PMID of the batch; counted raw, a
  page repeating one record, or carrying one the batch did not ask for, filed
  the missing PMID as `absent` and `remeasure --write` persisted it. A
  malformed `abstractText` or `pubTypeList` is likewise this run's `failed`,
  not `no-abstract`; a record carrying no publication type is `no-types`, a
  hole like `no-abstract`, where it used to be labelled `other` in the
  confusion as if PubMed had said so.
- **The code measured is this checkout's** (PR #452's review). The corpora
  are pinned to `bmlib/quality/extractors.py` beside the script, but the
  functions come from whatever `import bmlib` resolves to — under a worktree
  on the main checkout's venv, another checkout's file — so a re-measure
  could stamp one file's digest on another's output and pass the pin. Every
  measuring command refuses to run when the two differ, and the digest is of
  the imported file.
- **Every write names what it replaces.** A draw other than the committed one
  (`--draw relevance`, another `--seed` or `--per-stratum`) is refused at the
  committed path, and `fulltext --write` over an existing corpus diffs
  against it first and refuses one of another artifact.

## publications — bioRxiv's `/pubs` and the settle period (#325)

- **The preprint sources read `/pubs`, which collects published preprints
  only.** The maintainer chose this on #325 (option 2), over failing loudly
  until a posting-date source exists. `/details` answered an empty 200 in every
  form when the choice was made; it came back later on 2026-09-27 and serves
  JSON again (re-probed 2026-10-01, #386). #341 settled it on 2026-11-14 by
  reading both: `biorxiv`/`medrxiv` stay on `/pubs`, and the `*-details`
  sources collect every posting, unpublished preprints included.
- **`/details` is two more sources, not a setting on the old two** (#341).
  `download_days` is keyed by the source's name, so an `endpoint` key in a
  source's config would let a day completed under `/pubs` read as completed for
  `/details`, and those postings would never be fetched. A name of its own
  gives each population its own ledger and its own `settle_days`. The records
  keep `source="biorxiv"`/`"medrxiv"`, so both meet on one row per DOI. The
  maintainer chose that `sync(sources=None)` includes them, like any built-in.
  `test_each_registered_source_reads_its_endpoint` (Rust
  `each_biorxiv_source_reads_its_own_endpoint`) pins the wiring.
- **The page size is per endpoint, and the walk still stops at a short page.**
  `/details` serves 30 records a page, `/pubs` 100 (measured 2026-11-13).
  Walking until an empty page, or until the declared total is met, would not
  depend on the size, but it would also turn `/pubs`' tolerated shortfall (6 of
  10 on a short page) into a further request and a stall — a tightening of
  #92's rule that needs its sampler first. The gated live suite asserts the
  `/details` size instead (`the_biorxiv_path_fetches_from_the_live_endpoint`).
  A page *longer* than the size fails its day (PR #760's review): the cursor
  is a record offset, so the next page would overlap it, and the repeats,
  counted as delivered, would hide a stall from reconciliation
  (`test_a_page_longer_than_the_step_fails_the_day`).
- **`_normalize` reads both field spellings, the `/pubs` one first.** It is
  not dead code: the `*-details` sources read `/details` (#341). It keeps
  every `/details` fixture in the suite meaningful, and a present-but-empty `/pubs` value falls
  through, so an empty prefixed field never hides a populated plain one.
  `test_the_prefixed_name_wins_where_both_are_present` and
  `test_an_empty_prefixed_value_does_not_hide_the_other_spelling` pin both
  directions.
- **Ninety settle days is a margin over a measurement, not a measurement.**
  In one snapshot of weekly totals (each week at a different age, no week
  watched filling) the plateau begins somewhere between about 36 and 49
  days, and ninety is roughly twice that. Whether anything is still paired after ninety days is not measured,
  because it needs the same day observed twice, months apart. Tightening it
  without that measurement trades a few requests per run for a permanent loss.
- **Rule 5 revisits rows outside the window, whatever their age.** A floor
  ("the last `settle_days` days") would strand the days a stopped cron
  fetched early, and those are exactly the incomplete ones. In steady state
  there are about `settle_days + c` completed rows there for a cron every
  *c* days, because each run settles every row old enough. `test_an_unsettled_day_is_offered_however_old_it_is`
  pins it.
- **Rule 5 revisits only rows that exist, and a failed row is one of them.**
  The window still decides which days a caller asked for
  (`test_only_rows_that_exist_are_revisited`). A row whose status is not
  `completed` is re-offered because rule 5 is what fetches these days: a
  revisit that fails overwrites `completed` with `failed`, and the first
  cut, which left a failed row outside the window "to the window, as for
  every source", abandoned the day after one transient error, losing every
  record `/pubs` filed under it afterwards. PR #343's review reproduced it
  three times; `test_a_revisit_that_fails_does_not_strand_the_day` pins it.
  A day that fails permanently retries on every run with an ERROR, the cost
  `sync()` already accepts inside the window. For a source that settles at
  once, a failed row outside the window is still left to the window
  (`test_a_failed_day_outside_the_window_is_left_to_the_window_when_nothing_settles`).
- **Rule 5 applies only to sources declaring `settle_days > 0`**, although
  the same gap exists for PubMed on a smaller scale. For PubMed it would
  re-fetch every pre-0.10.0 day once, since the old code stored every day of
  a daily cron as non-durable. That is a decision, filed as #342.
  `test_a_source_settling_at_once_ignores_rows_outside_the_window` pins the
  current behaviour, so lifting the guard is a visible choice.
- **`settle_days` is refused at construction, checked again at registration,
  and checked where `sync()` reads it.** The descriptor is read inside day
  selection, where a raise escapes every per-day handler, and it is a mutable
  dataclass that `get_source()` hands out live — so a value changed after
  registration reaches day selection, and a negative one would raise nothing
  and move #95's boundary *earlier*. `sync()` skips that source with an error
  line rather than guessing a value. A `bool` is refused although it is an
  `int`, because `True` would read as a one-day settle. The upper bound
  (3,650) keeps `timedelta(days=settle_days)` constructible. The comparison
  itself is a difference of two datetimes, so no stored row near `date.max`
  can overflow it: the first cut added the settle period to the day, and a
  `date_to` of 9999-12-30, which `sync()` accepts, then raised out of day
  selection on every later run (PR #343's review).

## publications — a re-fetch is held to the day's peak (#346)

- **The maintainer chose the rule on 2026-10-06, twice.** First, from the
  issue's three options, option 3 generalised: refuse a shrink below the
  floor while the stored row is not final, note every other shrink. Then,
  once PR review had shown that rule failing on upgrade and never ending, a
  **`peak_count` column** as the baseline and a **refusal window** of
  `settle_days` + 30 days. The rejected options: failing every shrink, where
  a genuine permanent shrink retries for ever; noting only, where the day can
  still settle on the weaker count; zeroing the legacy counts once, which
  needs a once-only marker this schema deliberately does not keep; and
  bounding the refusal by the settle period alone, which lets the issue's own
  D+91 settling fetch through.
- **The baseline is a new column, not `record_count`.** Two reasons, both
  found by review. 0.10.0's bioRxiv and medRxiv `record_count` is a
  `/details` count, preprints posted that day, and `/pubs` reaches 8% to 41% of it (each endpoint's `total`, probed by the review on
  2026-10-06 and reproduced the same day: biorxiv 2026-06-02 256 against 104,
  2026-08-20 408 against 32; medrxiv 2026-06-02 125 against 25, 2026-08-20
  103 against 8); rule 5
  revisits every unsettled such row, so held to it such days are refused,
  on four probes out of four and on none measured otherwise. A
  NULL peak — the value `_ensure_columns` gives an existing row — is held to
  nothing for a source declaring `settle_days`
  (`test_a_row_an_earlier_bmlib_wrote_of_a_settling_source_is_held_to_nothing`);
  since #446 one settling at once is held to its row's `record_count` (next
  entry). And a
  baseline that is the latest count lets 105 → 53 → 27 → … → 1 erode a day on
  notes (`test_a_run_of_small_shrinks_is_held_to_the_peak`). `record_count`
  goes back to meaning what the latest fetch stored, failed or not.
- **The window must outlast the settling fetch and must end.** A refused row
  is failed, and rule 5 re-offers a failed preprint row on every run, so
  without an end a genuine shrink is an ERROR for the life of the
  installation. Thirty days past the settle period is a margin over an
  incident's plausible length, not a measurement.
  `test_the_window_ends_settle_plus_grace_after_the_day_ended` pins the
  boundary to the second, from the same `_settled_by` arithmetic as #95's.
- **"Not final" is the test day selection uses**, read silently: `completed`
  (an allowlist) and settled by its `downloaded_at`, which must be readable
  and not in the future. A PubMed or OpenAlex day captured before it was over
  (#95) is held to the same rule as an unsettled preprint day. A refused
  PubMed day is offered only while the window covers it, the gap #342 is
  about; it is left `failed`, not durable.
- **The floor is `SHORTFALL_FAILURE_RATIO`** (the partition walk's precedent,
  where `== 0` let 5,000 → 1 pass), fixed before measurement; #92 measures
  it. Its cost is stated rather than avoided: a genuine drop below half
  inside the window, most plausibly 1 → 0, errors on every run it is offered
  until the window ends or an operator deletes the row. The message names
  that remedy, as PubMed's zero-count guard does, and that guard's remedy now
  needs the same row deleted
  (`test_the_named_remedy_lets_a_day_that_really_shrank_complete`).
- **A refused day keeps its part checkpoints.** Clearing them would force a
  full re-walk of a partitioned day on every refused run, and keeping them is
  not a trap: a part is skipped only while the plan's count matches its
  checkpoint (`test_a_refused_partitioned_day_keeps_its_parts_and_recovers`).
- **A note is judged against what the day was last *recorded* at, not the
  latest stored count** (PR #445's second review). `record_count` means what
  the latest fetch stored, failed or not, so after a refusal (0) or a 503's
  partial page a recovery to anything short of the peak compared at or above
  it and completed with no line at any level — refused at 0, then 60 of 105.
  A completed row's own count is the baseline, so a shrink is noted once and
  not again at every later fetch of the same count, and a failed row's (or an
  unreadable one's) is replaced by the peak
  (`test_a_partial_recovery_after_a_refusal_is_noted_against_the_peak`,
  `test_a_recorded_shrink_is_noted_once`). The test that pinned an unreadable
  `record_count` being passed over in silence was reversed, not deleted. Below
  the floor the note names the peak and says which of *final* and *past the
  window* let it through: the first is plausibly a genuine upstream deletion,
  the second plausibly the incident, and SESSION-RULES (#218) says a branch
  that is two populations is split before it is levelled. Both stay WARNING,
  a completed day's level; neither is measured.
- **`_upsert_download_day` requires the peak.** It overwrites the column, and
  `NULL` is the one value the rule reads as a row an earlier bmlib wrote —
  held to nothing for a source declaring `settle_days`, to its latest count
  otherwise (#446) — so a defaulted argument let a future caller switch the
  protection off for a day, or swap the peak for that count, in silence. Not a SQL `max()`: SQLite's scalar `max(NULL, x)` is `NULL` where
  PostgreSQL's `GREATEST` ignores it.
- **`DownloadDay.from_dict` refuses a peak bmlib could not have written**,
  by `sync()`'s own `type(...) is int` test and not `_require_count`'s, which
  reads a digit string: a model handing back `"105"` would hold a value the
  rule refuses to compare against. An absent key is `None`, a dict an earlier
  `to_dict` produced having no peak. The Rust `from_json` mirrors it; it used
  `get_opt_i64`, which read a wrong-typed peak as `None`, silently.
- **Two residuals were filed rather than fixed, and the next session fixed
  both** (#446, #447; the next entry). A legacy NULL-peak row of a source
  whose population did not change was held to nothing too; and two
  concurrent syncs of one day could lower a peak.
- **An unreadable peak is named, in a note too, and passed over.** bmlib
  writes only ints or NULL there, and comparing against anything else would
  invent a baseline; a log line alone left the day findable only in logs.
- **Two equivalent mutants are on the record.** `isinstance` for `type(...)
  is int`: neither driver returns a `bool` from an INTEGER column, so the
  stricter test is kept for a value written by something else. And dropping
  `outcome.errors` from the refusal's error list: the refusal is reached only
  from a completed outcome, and `_resolve_day_status` adds errors only when it
  fails a day; the spread is kept so a future completed outcome carrying
  errors does not lose them.
- **The Rust port carries the column and the field in this PR, and the rule
  follows in #444.** The schema and pubmodels corpora went stale with the DDL
  and `DownloadDay`, so the port had to follow that far; `dump_sync.py`
  covers day selection and `_resolve_day_status`, not the hold, and stayed
  clean through the `_settled_by` refactor. (#444 landed on 2026-11-09, and
  `dump_sync.py` covers the hold now: its `judge_peak` cases.)

## publications — a legacy row and two syncs of one day (#446, #447)

- **A NULL peak of a source settling at once is its row's `record_count`**
  (#446, the maintainer's choice of 2026-10-07, the issue's option 1). The
  reason #346 held a NULL peak to nothing is that 0.10.0's bioRxiv and medRxiv
  counts are of `/details`; PubMed's and OpenAlex's are of the population
  their fetchers still store (#105's partitioning only lets an over-cap day
  grow), so a 0.10.0 PubMed day captured before it was over could complete at
  0 on the first fetch after upgrading, durable, with no line. **The proxy is
  `settle_days == 0`**: exact for the built-ins, the two sources whose
  population changed being the two declaring it; a third-party source
  declaring it is held to nothing, as every source was before, and one that
  does not is seeded, bmlib having changed nothing about what it fetches. A
  legacy *failed* row is seeded too, its count being records it stored, the
  same reason a failed fetch raises the peak. A count bmlib could not have
  written, `NULL` included, is named at WARNING and nothing is compared, the
  unreadable peak's rule. Rejected: a WARNING on any shrink of a NULL-peak row
  (it fires once on most upgraded preprint days), and leaving it. Pinned by
  `test_a_legacy_row_of_a_source_settling_at_once_is_held_to_its_count` and,
  the other direction,
  `test_a_row_an_earlier_bmlib_wrote_of_a_settling_source_is_held_to_nothing`.
  An *unreadable* peak does not take the seed's route, whatever the source:
  seeded, the day was refused against a count the WARNING had just said is not
  compared (PR #448's review, a mutant the suite let through until
  `test_an_unreadable_peak_is_named_and_not_compared` took `pubmed` too).
- **Every write transaction of a day takes a lock first** (#447, the
  maintainer chose locking over a monotone upsert). The issue expected SQLite
  to lose the update; **measured, it cannot**: a deferred transaction that
  has read cannot then take the write lock while another connection writes —
  in WAL its snapshot is stale once the other commits, in the rollback
  journal the two lock upgrades deadlock — and both read as `database is
  locked`, so the second sync raised out of `sync()` with the whole run's
  report. PostgreSQL, at READ COMMITTED, wrote
  the peak it had computed from the stale read: 4 → 2, no line.
  `TestTwoSyncsOfOneDay` forces that interleaving on two connections and
  reproduced both before the fix. It needed the second sync parked in its
  fetcher *before* the first's block opened: started later, `sync()`'s own
  `ensure_schema` DDL waits for the open transaction and serialises the
  whole run, and the first draft passed on unfixed code for that reason.
- **SQLite takes its one write lock with a no-op `UPDATE`**, which takes it
  even when no row matches — measured by hand on both journal modes, and again
  by PR #448's review on SQLite 3.46.0; the WAL case with no row is pinned by
  `TestTwoSyncsOfOneDay`'s `no row` parameter, which on PostgreSQL is the
  case the advisory lock is for and, unlocked, ends `completed` at 0. Not `BEGIN
  IMMEDIATE`: `transaction()` owns the `BEGIN`, and a nested block cannot
  issue one. **PostgreSQL takes `pg_advisory_xact_lock` keyed on the source
  and the day.** Not `SELECT … FOR UPDATE`, which cannot lock a row that does
  not exist: two first fetches would both read no row. Not `LOCK TABLE`,
  which would serialise every source's tail. `hashtext` is undocumented and
  only has to be stable within one server; a collision — with another day, or
  with another application's two-key advisory lock in the same database —
  costs a wait, not a value, so mutating the key to a constant is invisible
  to every test and is not a defect.
- **The lock is taken in the part flush as well as the closing block**, ahead
  of the store loop. Not needed for the peak; on SQLite it also stops a
  concurrent commit refusing a `store_publication` write after its own read,
  which `_store_records` swallowed as a failed record. The cost is that a
  store loop now holds the write lock from its first statement rather than
  its first write, which on SQLite it took within a record anyway. A wait
  longer than the connection's busy timeout (sqlite3's default is 5 seconds),
  or than a PostgreSQL `lock_timeout`, raises. In a part's flush, which the
  fetcher calls, it reaches the per-day handler and fails the day.
- **In the closing block a lock that cannot be had costs the day, not the
  run's report** (PR #448's review). The first cut let it leave `sync()`, as
  a failed day-status write always has — but on SQLite the lock is the
  database's one write lock, so *any* writer holding it past the timeout
  reached there, and the run lost every source's `SyncReport`, which is what
  #99's family exists to prevent. The lock is the block's first statement, so
  nothing has been written when it fails: the block rolls back, the day gets
  an ERROR and an `errors` line naming its unflushed records, and the run
  goes on. The row is left as an earlier run stored it — no row or a failed
  one is offered again; a completed day being rechecked keeps its completion.
  Only the lock is caught: a later failure in the block may follow a partial
  write and propagates as before. Pinned on both backends by
  `test_a_day_whose_lock_cannot_be_had_costs_the_day_and_not_the_report`.
- **A `sync()` run inside a caller's own transaction holds its locks to the
  caller's commit.** Each per-day block is then a savepoint, so on PostgreSQL
  the advisory locks accumulate across the run, network fetches included,
  and two such runs walking sources in different orders can deadlock, which
  PostgreSQL detects and raises out of `sync()`. Not new: the row locks on
  `download_days` and `publications` allowed the same before #447, and
  `sync()` is built to own its per-day commits. **On SQLite the lock does not
  serialise such a run** unless the caller's transaction already holds the
  write lock: it has read (`ensure_schema`, day selection) before the first
  `_lock_day`, so its snapshot is pinned, and a concurrent writer's commit
  makes the later lock fail with `database is locked` — #447's SQLite
  symptom. The closing block's lock failure being caught, that is an
  unrecorded day with an `errors` line, not a lost report.
- **Mutation: 8 mutants, 8 killed** (either branch of the lock, the call in
  either transaction, the flush's lock in a block of its own, found by
  review, the seed always, never, and silent on an unreadable count). The key's two components are the equivalent pair above.
  PR #448's review ran 14 more, all killed but four: seeding an unreadable
  peak (killed since, above); `settle_days <= 0` (equivalent,
  `check_settle_days` refuses a negative); the key from the source alone
  (equivalent, a collision); and the SQLite lock as `UPDATE … WHERE 0`
  (equivalent, the statement still takes the lock). The closing block's
  caught lock failure adds three, all killed: the lock never taken, its
  failure propagating, and its line left out of `errors`.

## publications — a record ID never merges two papers (#794, PR #802)

- **A DOI or PMID outranks a source's record ID.** The row the record ID
  finds joins the record's DOI or PMID row only when its DOI and PMID are each
  missing or equal to the record's and to those rows'. One that differs is
  kept apart, the record is stored by its DOI or PMID alone, the ID is
  re-pointed at the row the record lands on, and a WARNING names both rows.
  It reads like a missed merge, and may leave a stale row when OpenAlex only
  corrected a wrong DOI; that is the deliberate cost. Merging deleted one
  paper's DOI and title for good (PR #802's review: a bioRxiv preprint folded
  into its journal version when OpenAlex moved its `W…` ID there, the
  preprint's day long settled). A stale row loses nothing. Pinned on both
  backends by `test_an_id_now_naming_another_doi_never_merges_two_papers`, its
  PMID and new-DOI siblings, and `test_an_id_row_with_the_same_or_no_doi_still_joins`
  for the other direction; Rust's `publication_storage.rs` has the same names.
- **The record ID is inserted plainly, not `ON CONFLICT DO NOTHING`.** With
  one writer the conflict cannot arise (a found ID is already on the row, or
  consolidation moved it). With two writers it means another connection
  stored the ID since this store's lookup. Ignoring it left this store's row
  unkeyed, a duplicate for good; raising rolls the store back and fails the
  record, the way a DOI race already does. Pinned by
  `test_an_id_stored_meanwhile_by_another_writer_fails_the_store`.

## publications — a source's days are recorded per query (#793)

- **The query is not normalised** before it is hashed into the ledger name
  (`europepmc?query=sha256:<hex>`), not even for outer whitespace or case. Two
  spellings of one search get two ledgers, and the second walk re-fetches days
  the first completed. That reads as waste, and is the cheap side of the
  asymmetry: a re-fetch merges, while a normalisation that equated two
  different searches would call a day done that one of them never fetched.
  Pinned by `test_a_query_differing_only_in_spacing_is_another_ledger`.
- **A digest, not the query text**, so the name has a fixed length and no
  character a log line or `LIKE` pattern would read specially. The cost is
  that a reader of `download_days` cannot see the query; hash it to find it.
- **The option of storing the query and refusing a run whose query differs**
  (#793's second option) was not taken: it makes a changed query an error
  instead of a fetch, so the new query's days stay unfetched until someone
  deletes rows by hand, the containment 0.14.0 documented.
- **A config without the parameter skips the source** with one `errors` line
  instead of recording each day failed without a request (what happened
  before): without a name there is no ledger to read or write, and a row
  under a guessed one would be taken as done for a search that never ran.
  Pinned by `test_without_a_query_string_the_source_is_skipped_unfetched` and
  Rust's `without_a_query_europepmc_is_skipped_unfetched`.
- **Rows a 0.14.0 `sync()` wrote under the plain name `europepmc` are left
  alone**, neither migrated nor deleted: no query is recorded with them, so
  there is nothing to migrate them to, and nothing is deleted automatically.
  The first run after upgrading re-fetches its window.

## publications — a Europe PMC day includes the full texts that arrived on it (#792)

- **The day clause is `FIRST_IDATE:[d TO d] OR FT_CDATE:[d TO d]`, one search
  and one ledger row per day**, not a second walk with a ledger of its own.
  Europe PMC counts the OR exactly as the union (24,486 = 8,938 + 15,624 - 76
  for `OPEN_ACCESS:Y` on 2026-11-20), so the walk's promise is still one
  `hitCount`. It reads as a walk that fetches stored records twice, and it
  does: a record is fetched on its index day and again when its text arrives.
  The second fetch is the point (it is when a search asking for open access
  first matches) and it merges.
- **Not a walk by `UPDATE_DATE`** (the issue's first option). Of 16,774
  records whose full text arrived on 2026-11-20, 14,171 carry an
  `UPDATE_DATE` before that day, so the field does not move when a record
  becomes open access. `INDEX_DATE` matched every range asked of the one
  record probed, so it selects nothing.
- **Not a longer settle period.** Ninety days, as bioRxiv has, would re-fetch
  ninety days on every run and still lose the 6% to 19% of open-access records
  whose text arrives later than that.
- **Not a periodic re-walk of settled days as the default.** It is the only
  remedy that catches a record starting to match for any reason, and it costs
  the whole window on every cycle. It stays the caller's choice
  (`recheck_days`). What it would catch beyond full text was unmeasured then;
  #858 has #833's counts since. **Superseded by #858** (below): a re-walk at
  growing intervals is the default, at a fraction of that cost.
- **`EUROPEPMC_SETTLE_DAYS` stays 3 and stays "fixed before measurement".**
  The fix shipped before a full-text day's filling was measured over time,
  which `docs/SESSION-RULES.md` says not to do (#325). The maintainer chose it
  on 2026-12-06 with that stated, because the loss it ends was measured and
  large and the risk it leaves (a text stamped with an already settled day)
  was not then known to occur. #833's runs show that it does (2025-12-03
  gained 1,379 texts a year on), which no settle period covers: #858 (below).
- **The ledger name did not change.** A day completed under the old clause
  means less than one completed now, but 0.14.0's rows are already unread
  (#793), so only a build between #793 and this change wrote rows that are
  both read and narrower. The manual says to delete them.
- Pinned by the oracle's `fetch/record-whose-full-text-came-on-the-day`, its
  two refusals and the two cases where one date is odd and the other is the
  day; by `test_query_gets_the_day_as_an_index_day_or_a_full_text_day`,
  `test_a_record_whose_full_text_came_on_the_day_is_taken`,
  `test_a_record_of_another_day_fails_the_day` and
  `test_a_stored_record_seen_again_on_its_full_text_day_gains_its_full_text`;
  and by Rust's `page_params_carry_the_day_clause`.

## publications — a settled Europe PMC day is fetched again as it ages (#858)

Chosen by the maintainer on 2026-12-16; design
`docs/superpowers/specs/2026-12-16-europepmc-recheck-design.md`.

- **At growing intervals, not a fixed one.** A day is due once the time since
  its last fetch reaches half the age it had then, so each day costs a number of
  fetches that grows with the logarithm of its age. Re-fetching everything
  younger than N days on every run costs N fetches a run and still misses the
  gains #833 saw at age 376.
- **No count first.** Asking for the `hitCount` and walking only a changed day
  saves only a very broad search; a topic's day is one request either way. A
  count is blind to one record added and one removed, and a walk also refreshes
  the stored records.
- **Whatever the window, and by default.** The default window is
  `[yesterday, today]`, so a rule looking only inside it, as `recheck_days`
  does, would never reach an old day. Only days with a row are offered.
- **A whole percentage, not a factor of 1.5**: both languages then compare
  exactly alike, and Rust's descriptor keeps `Eq`. It needs a settle period,
  because a day fetched as it ends has age 0 and would be due on every run.
- **50 is a choice, not a measurement.** 25 finds a late record sooner for about
  twice the fetches (27 days a run against 15 over six years); 100 costs about 9.
- **The re-fetch of a final day is not refused when it stores far fewer**
  (#346's rule, unchanged): it completes on the lower count with a note. That
  reads as a hole, since the rule now runs unasked, but a stored record is never
  deleted and the day comes up again, so an outage costs a delay.
- Pinned by the oracle's `recheck-age/*` cases, by
  `TestASettledDayIsFetchedAgainAsItAges` (`test_sync.py`, and `test_backends.py`
  on both backends) and by Rust's `a_settled_day_is_fetched_again_as_it_ages`.

## publications — a DOI and a PMID naming two papers never merge them (#803)

- **The record merges into the DOI row, the PMID row is kept apart, and
  nothing fails.** When either the DOI row or the PMID row holds a different
  value of the other identifier, the record's DOI-PMID link is wrong (an
  OpenAlex or Europe PMC cross-reference error), and neither identifier
  outranks the other. Consolidating, as before, folded one paper into the
  other through `COALESCE`, deleting its DOI, PMID and title for good, its day
  long settled. Failing the record instead (the other option the issue
  offered) would re-offer its day on every run for as long as the source keeps
  the bad link. The DOI row is chosen because the DOI row is already the one
  kept in a consolidation; the record's PMID is left off it, since the PMID
  row holds it under `UNIQUE`. Its PMCID is left off too: it came with the
  same link, and on the DOI row it could fetch the other paper's full text;
  the row that owns it gets it from its own records. It reads like a missed
  merge and repeats its WARNING on every re-fetch of the bad record; that is
  the cost. A DOI row with no PMID beside a PMID row with no DOI is still
  consolidated: nothing says they are two papers. The record ID, if any,
  follows the record to the DOI row (the #794 rule above, applied to the
  kept-apart row). Pinned on both backends by
  `TestADoiAndAPmidNamingTwoPapersNeverMergeThem` in `tests/test_backends.py`
  (the cases where only one row holds the other identifier, and the
  still-consolidated case, among them), and in Rust's `publication_storage.rs`
  by `a_doi_and_a_pmid_naming_two_keyed_papers_never_merge_them` and its three
  siblings.
- **One row found, holding a different other identifier: the record is kept
  apart (#806, the maintainer's choice).** The record is stored without the
  identifier that row holds under `UNIQUE` (its PMCID left off with its PMID,
  as above), and a WARNING names the row. Merging, as before, dropped the
  record's other identifier through `COALESCE`, so the paper it named was
  never stored and its day completed. A WARNING alone would have contained
  that, not fixed it. A preprint DOI and a journal DOI on one PMID are treated
  the same way: they may be one paper, but merging would lose one DOI, and a
  duplicate loses nothing. **A re-fetch may not return to the row kept
  apart**: the record's DOI and PMID now find two rows, so the rule above
  merges it into the DOI row and logs #803's WARNING. Where the found row
  held the DOI, that is the found row: it takes the record's empty fields
  and its record ID (moved back with #794's WARNING), but not its grants,
  affiliations or full-text URLs (next item). Where the found row held the
  PMID, the DOI row is the one kept apart, so a re-fetch returns to it. That
  reads like inconsistency; making the first fetch match would mean merging
  it into the DOI row, which is the loss this fixes. Pinned on both backends
  by `TestARecordWhoseOtherIdentifierAnotherRowContradictsIsKeptApart` in
  `tests/test_backends.py`, and in Rust's `publication_storage.rs` by
  `a_doi_row_with_another_pmid_keeps_the_records_pmid_apart` and the other
  tests of its group but #824's three.
- **Unless the record carries the found row's title: then it merges into that
  row (#888, the maintainer's choice of 2026-12-17).** "A duplicate loses
  nothing" did not hold. The row kept apart took the record's own title,
  abstract and authors, keyed by the other identifier. When the record
  described the found row's paper and only its other identifier was wrong,
  that row was one paper's metadata under another paper's PMID (or DOI), and
  that paper's own record later merged into it: the merge fills and never
  overwrites, so `get_publication_by_doi` answered with the wrong title for
  good. 0.14.0 did not do this. A record whose title is the found row's is
  therefore that row's paper, and merges into it without the identifier the
  row contradicts (its PMCID left off with its PMID), with a WARNING. **The
  accepted cost**: a preprint DOI and a journal DOI on one PMID under one
  title lose the second DOI again, as before #806. **Titles are compared by
  `_title_key`**: `find_passage`'s fold (case, accents, typographic dashes and
  quotes; the one Rust is already held to), then ASCII punctuation and white
  space dropped, so PubMed's closing full stop and its Markdown marks do not
  count. Not `str.isalnum`, which Rust's `char::is_alphanumeric` disagrees
  with (#553). A title that folds to nothing matches nothing: an empty title
  says nothing about whose paper it is. **Not "merge whenever one row is
  found"**: with different titles the record may be the other paper's, which
  is #806's loss. Pinned on both backends by
  `TestARecordWithTheFoundRowsTitleIsThatRowsPaper`, and in Rust by
  `a_doi_row_with_the_records_title_takes_it_without_its_pmid` and the five
  tests after it.
- **After a store, the caller's record holds the identifiers it was stored
  under (#888).** `store_publication` returns no id, so a caller finds its row
  by `pub.doi` or `pub.pmid` (BioMedicalNews does, DOI first). An identifier
  left off the row (#803, #806, the item above) stayed on `pub` and found the
  other paper's row. It is now `None` on `pub` too, the PMCID with the PMID.
  PR 823's review had pinned the opposite ("the caller's record keeps its own
  DOI") with no argument recorded; those three assertions are reversed. One
  identifier always remains, so `sync`'s unkeyed-record check is unaffected.
- **The record's grants, affiliations and full-text URLs go to the row that
  agrees with it, not to the DOI row (#824, the maintainer's choice).** When
  #803's rule fires, they go to the one row holding no DOI or PMID that
  differs from the record's (at most one can), and to neither when both
  contradict it; the WARNING ends with which. The DOI row took them before,
  and its same-source grants and affiliations were replaced by another
  paper's, on every re-fetch once #806 kept a record apart by its DOI. **Not
  "always the PMID row"**, the issue's wording of this option: in #806's
  PMID case the PMID row is the old row, another paper, and the first fetch
  put the record's child rows on the DOI row. The agreeing row is the one
  the first fetch made in both cases. **Not "write none" for every such
  merge**: that would drop them for a record #806 kept apart. When both rows
  contradict the record, which paper it describes is unknown, so writing
  them anywhere could replace a paper's own; a sourceless grant or
  affiliation is still refused there. **The scalar merge and the record ID
  are unchanged**: the DOI row still takes the record's empty fields and its
  record ID. **A row only the record ID finds is kept apart, not folded into
  the DOI row** (found in #824's review): it is the record's own earlier
  keyless copy (#794), and folding it into a DOI row that may be another
  paper sent its full-text URLs and grants there while this fetch's went to
  the agreeing row. Not folded into the agreeing row either: consolidation
  would carry the record ID there, and the next re-fetch would move it back
  to the DOI row. A duplicate row loses nothing; the ID moves to the DOI row
  with #794's WARNING. Pinned on both backends by
  `test_a_re_fetch_s_child_rows_go_to_the_row_its_first_fetch_made`,
  `test_when_both_rows_contradict_it_neither_takes_its_child_rows`,
  `test_a_child_row_naming_no_source_is_refused_though_none_is_stored` and
  `test_a_row_only_the_record_id_finds_is_not_folded_into_the_doi_row` in
  `tests/test_backends.py`, and in Rust's `publication_storage.rs` by the
  same names without `test_` (`a_re_fetchs_…` for the first).

## fulltext — a JATS contributor's affiliations (#145)

`JATSAuthorInfo.affiliations` is read from `<aff>`. These choices read as
oddities; each was decided, the inheritance rules, the block split and the
field-only scope by the maintainer (2026-10-17), the rest in review.

- **An unlinked `<aff>` is inherited, and only in two places.** A contributor
  with no explicit link (an `<aff>` it holds, or one an `<xref rid>` in it
  names) inherits every unlinked `<aff>` standing directly in its own
  `<contrib-group>` — the Tag Library's *single group affiliation*, "placed
  just inside the end of the `<contrib-group>`, thus marking it as the
  affiliation for all" — but only where **no author in that group** links
  anything; and, failing that, every unlinked one directly in
  `<article-meta>`, never for a consortium's roster and only where **no
  author in the article** links anything. Where some authors link and one
  `<aff>` is left unlinked, the deposit has not said whose it is: it reaches
  nobody and is counted (`unassigned`, WARNING), 15 of 8,118 served and
  188 of 97,909 archive articles, every inspected one an
  orphan id. Do not widen either rule to "everyone without a link": the 11
  served mixed articles would then hand an *"Investigation performed at …"*
  note or a deposited heading to whichever authors happen to carry no
  `<xref>`. The group half is PR #482's review and the same argument: the
  first cut guarded only the article rule, so a group mixing linked and
  unlinked authors handed its unlinked `<aff>` to the unlinked ones — 0
  served articles and 8 archive ones (27 authors), one of them
  (`PMC12165857`) giving some eighty affiliations nothing references to each
  of nine consortia.
  **"Unlinked" means no contributor's `<xref>` names it, an editor's
  included**, because PMC deposits *linked* affiliations inside the
  `<contrib-group>` too (16,248 of the served bundle's group-level `<aff>`),
  so a placement test alone hands every author every affiliation; but
  **"anyone links" asks of authors only**, since an editor's link names the
  editor's affiliation and says nothing about the authors'. Pinned by
  `test_a_linked_aff_in_the_group_is_not_inherited`,
  `test_an_unlinked_article_aff_reaches_nobody_where_anyone_links`,
  `test_an_unlinked_group_aff_reaches_nobody_where_a_group_member_links` and
  `test_an_editors_link_does_not_stop_the_authors_inheriting`.
- **A link that finds nothing, or nothing to read, is still a link.** A
  declared `ref-type="aff"` link naming no `<aff>` bmlib read, and a link
  whose `<aff>` or `<target>` segment reads as empty though the `<aff>`
  carried text, each say the deposit gives this contributor a linked
  affiliation, so neither lets it inherit one the deposit gave nobody; both
  are counted (PR #482's review — the first cut let the first inherit and
  reported neither the second's loss nor its contributor). The empty read
  is 1 served article (`PMC10033251`, a marker's `<sup>` carrying the
  institution's name) and 0 archive ones; unresolved links
  measure 0 in both. A `<target>` block is counted **per segment**, and the
  text before its first target as one more, since "linked" per `<aff>`
  exempted every unlinked piece of a block one author linked.
- **A consortium's roster inherits nothing from the article.** Its members sit
  in a `<contrib-group>` nested in the `<collab>` — not a top-level group — so
  the article rule passes them over; inheriting the article's would give every
  consortium member the named authors' department. An unlinked `<aff>` in the
  roster's own group still reaches its members by the group rule.
  `test_a_consortiums_roster_does_not_inherit_the_articles_aff` and
  `test_a_rosters_own_group_aff_reaches_its_members`.
- **The IDREF decides, not `ref-type`.** An XML ID names one element, so a
  link naming an `<aff>` is one whatever it declares (0 served links named an
  `<aff>` under another type). Only a link *declaring* `aff` and naming
  nothing is counted, since a `corresp` or `fn` link naming no `<aff>` is
  not an affiliation link at all. Only `<xref rid>` is read: 322 archive
  `<contrib>` carry an `@rid` (369 IDREFs), and the 242 naming an `<aff>` are
  each named by an `<xref>` in the same contributor too, the other 127 naming
  a `<contrib>` (77) or a `<collab>` (50) (PR #482's review), so reading it
  would add nothing measured.
- **A `<target>` block is split, and an `<aff-alternatives>` gives its first
  version to carry text.** One `<aff>` holding every affiliation with a
  `<target id>` per author (13 served, 34 archive articles) gives each link
  the text from its target to the next (the maintainer's choice, over handing
  each author the whole block); the target's marker and a trailing `;`/`,`
  are list apparatus. An `<aff-alternatives>` is *versions of one*
  affiliation (the Tag Library: three spellings of a university are not three
  universities), so one is read: the first, as deposited, which for a Chinese
  journal is the Chinese spelling — unless it files no text, when the next is
  read (`<tex-math>`'s *first that renders*, #147; PR #482's review). A
  `<target>` may sit inside its marker's `<sup>`, `<label>` or emphasis, or
  follow its `<sup>`, and still anchors its segment (PR review; every
  measured block deposits `<target id><sup>N</sup></target>`, so a
  direction). Choosing by `xml:lang` would be a language preference no caller
  has stated.
- **Text is kept as deposited; no separator is inserted.** 61 of ~32,000
  served `<aff>` set two address elements with nothing between them, and one
  is `<addr-line>L</addr-line><addr-line>ondon</addr-line>`, so a rule
  repairing the others corrupts it. A trailing `;`/`,` typed inside an `<aff>`
  is likewise kept (#481). A leading `<sup>` is cut as a marker — every one
  of the 3,893 served directly in the `<aff>` is a number — but a later one is
  text (`Ca<sup>2+</sup>`). **One inside an `<institution>` or `<addr-line>`
  is cut too**: those take no buffer, so the offset test cannot see them, and
  measured they are markers all the same — 45 of 45 served and 144 of 144
  archive, each a letter, a number or an asterisk opening the institution's
  name (PR #482's review corrected a docstring that said otherwise).
- **The field only; the HTML is unchanged** (the maintainer's choice). The
  byline prints names, so affiliations move no `html_content` in either
  artifact; rendering them is #480. `RENDERER_VERSION` still went to 3,
  because an `<aff>` inside a `<collab>` (or one in `<collab-alternatives>`)
  is now cut from the consortium's name, which the byline prints — and from a
  cited `<collab>`'s `references[].authors`, `_NOT_A_NAMES_TEXT` being asked
  wherever a name is read (0 measured either way).
- **One guard is an equivalent mutant by design, and one was redundant.** A
  `<contrib-group>` gets a serial only inside the article's own list, so a
  journal-meta group's `<aff>` gets no record (`_affiliation_placement`
  answers `None`); without that check it would get a record whose group no
  author shares, which `_resolve_affiliations` then never hands out and the
  unassigned count skips — the second protection behind the first. A guard
  against a `<sup>` inside a `<target>` was redundant, that `<sup>` lying
  inside the target's own cut, and is gone in both languages.
- **Five fixtures are Python-only.** The Rust port has no marked spans
  (#432, #426), so an `<aff>` in a `<collab>` (plain, in
  `<collab-alternatives>`, a roster's own group `<aff>`, or a cited one) and
  an `<xref>` in an `<aff>` are not in the oracle; the port's
  `CHANGELOG.md` names the divergences.

## fulltext — Europe PMC's injected `associated-data` `<sec>` (#497)

- **`<sec sec-type="associated-data">` is suppressed by its type**, the one
  exception to the rule that a nested region is decided by its element and
  never by a type attribute (argued inline at `_INJECTED_SEC_TYPE` in
  `bmlib/fulltext/jats_parser.py`). The value is Europe PMC's, not a
  publisher's: 0 of 97,909 archive articles carry it and 41 of 300 served
  ones do, every paragraph a copy of the article's own. Do not widen it to
  other `sec-type` values or to `<sub-article>`'s `article-type`, and do not
  count it in `suppressed_nested_articles`, which counts nested articles.
  Its own `</sec>` is suppressed with it (PR #505's review). Metric tests:
  `tests/test_jats_parser.py::TestEuropePMCsInjectedAssociatedDataIsNotTheArticle`.

## fulltext — a title-only abstract section is kept (#498)

- **An abstract section with a title and no prose is kept as a titled, empty
  `JATSAbstractSection` wherever it sits**: flushed at a later `<title>` and
  at `</abstract>` alike. This was the maintainer's choice on 2026-10-19,
  over dropping only the ones that head nothing, and over Swift's and the
  spec's drop-all (hherb/bmlibrarian_lite#598 brings those into line).
  Measured over 8,118 served (`PMC10030002_PMC10040000.xml.gz`) and 97,909
  archive (`PMC012xxxxxx`) articles: 580 / 9,493 such sections.
  - 282 / 7,083 label the sections that follow in their own `<abstract>`.
    These are an abstract-level `<title>` or an empty first `<sec>`:
    *Abstract* (192 / 5,740, the issue's BMJ PMC13295835 among them), *Key
    Points* (22 / 370), *Summary*, *Resumo* / *Resumen* / *Résumé*,
    Springer's *Key messages*, and 4 nested parent headings. Dropping them
    merges a Key Points abstract or a second-language one into the main one
    with no marker.
  - 298 / 2,410 head nothing, nearly all a graphical abstract's label
    (*Graphical abstract*, *Central illustration*, *Visual abstract*), and
    they render as an empty `<strong>…:</strong>` line. They are kept under
    the same rule.

  Do not drop either kind, and do not filter by title text (*Abstract*
  duplicating the renderer's heading is a rendering question). Test:
  `tests/test_jats_parser.py::TestJATSParserAbstract::test_every_title_only_section_is_kept`,
  which reddens for either arm's guard narrowed to prose alone.

## fulltext — a label's no-break space is collapsed (#516)

- **The exhibit, formula, reference and footnote `<label>` arms and
  `<journal-title>` store the whitespace-normalised text, and a publisher's
  no-break, thin or hair space (`Figure 1`, `Fig. 1`, `Arce et al.
  (1997)`) becomes a plain space.** The
  maintainer's choice on 2026-10-21, over collapsing only runs that carry a
  line break. A no-break space alone is 99.6% of the labels the fix moves
  (62,123 of 62,394: 57,407 of 57,583 in 8,137 of 97,909 `PMC012xxxxxx`
  articles, 4,716 of 4,811 in 797 of 8,118 served
  `PMC10030002_PMC10040000.xml.gz` ones), other Unicode spaces 163, against
  108 genuinely wrapped labels. Captions, section titles and (since #514) abstract
  titles already collapsed them, so keeping them in a label alone would be a
  second whitespace rule for one field.

  Do not restore the no-break space as a typographic hint, in the model or the
  HTML. Test:
  `tests/test_jats_parser.py::TestAnExhibitsLabelComesFromItsOwnElement::test_a_wrapped_label_is_whitespace_normalised`.
  The cited `<source>` arm, a citation's journal name, follows the same rule
  since #518 (next entry).

## fulltext — a cited `<source>` is whitespace-normalised (#518)

- **A citation's `<source>` stores the whitespace-normalised text, as the
  article's own `<journal-title>` has since #516**, so one journal name reads
  one way whether the article publishes in it or cites it. The maintainer's
  choice on 2026-10-21, over keeping the end-strip PR #427's entry had kept as
  a scope choice and over collapsing only runs that carry a line break.
  Diffed against `main` with both checkouts in one process: `source` moves for
  7,360 of 332,261 cited sources in 725 of 8,118 served
  (`PMC10030002_PMC10040000.xml.gz`) articles and 33,705 of 4,910,118 in 3,971
  of 97,909 archive (`PMC012xxxxxx`) ones, and no other field moves. Unlike
  the labels, most of it is a genuine line break (5,351 served, 26,955 archive:
  `'J Am Dent\nAssoc'`), then a no-break space (2,000 / 6,590), other Unicode
  spaces (9 / 158) and a double space (0 / 2).

  Do not restore the end-strip for a cited name alone. Test:
  `tests/test_jats_parser.py::TestANoteIsNotPartOfATitle::test_a_wrapped_cited_source_is_whitespace_normalised`.

## citations — `find_passage` in Python and Rust (#527)

- **An exact match never starts or ends inside a word or one source
  character.** Upstream accepted the first normalised occurrence, so `HR 0.9`
  matched `HR 0.95`, `effective` matched `ineffective` and `=` matched `≠`,
  each at similarity 1.0 with `exact=True`. An edge cuts when the characters
  on either side come from one source character, when the one after it is a
  combining mark, or when both are letters, digits or marks. The search then
  goes on to the next occurrence and to the fuzzy search, which scores the
  source's whole word. Over the oracle corpus this moves 13 of 224
  `find_passage` cases, every one a quote that cuts something, including
  `paper_length/exact`, whose 1,500-character slice starts mid-word. Test:
  `tests/test_passage_match.py::TestExactMatchesCutNothing`.
- **"Word character" is restated in Rust, not shared.** Python's is
  `str.isalnum()` or general category M; Rust's is `is_alphanumeric()` or
  `is_combining_mark()`, less U+1F150..=U+1F189. Over every code point a fold
  can produce, those 52 negative circled and squared Latin letters are the only
  difference: Rust counts them as Other_Alphabetic and Python does not. Do not
  drop the exclusion. Test: the contract case
  `symbol-letter-is-not-a-word-character` in `tests/fixtures/passage_match.json`.
- **The edit bound is capped at `P + T` in both languages.** Candidate offsets
  lie in `(-P, T)`, so a larger bound changes no result: the 18 capped
  low-threshold oracle cases agree with the uncapped code. The cap also keeps a
  subnormal threshold, whose quotient is infinite, from raising
  `OverflowError` in Python. Rust used to cap at the call site while Python
  raised. Test: `tests/test_passage_match.py::TestMaxEditPoints`.
- **Kept for now:** a quote whose seeds are all too common is rejected at 0.0
  (#529), an open issue, not a settled choice. That a superscript digit folds
  to a plain one is kept, less the exponent rule below (#528).

## citations — `find_passage`'s contradiction guard (#632)

- **Only the best window is checked; a contradicted one is not replaced by a
  worse one.** Picking the best window that does not contradict would accept,
  say, *"mortality decreased in the treated arm"* for a quote about the
  control arm when the best window says *"increased in the control arm"*.
  That is a wrong citation too, and a rejection only costs the caller an
  unverified quote. Test:
  `tests/test_passage_match.py::TestContradictions::test_only_the_best_window_is_checked`.
- **Any unmatched guarded token rejects, whichever side it is on, with no
  stemming and no typo tolerance.** So a tense change (`increases` for
  `increased`), `didn't` for `did not` and a misspelt `superioer` are rejected
  as well. A model copying a quote rarely misspells. Tolerating a near
  spelling would accept `increase`/`increases`, which is right, but also
  `increased`/`decreased`, which score 0.78 against each other. Tests:
  `TestTokens::test_a_near_spelling_is_not_forgiven`,
  `TestTokens::test_unmatched_tokens_on_either_side_count`.
- **`a`/`an` are negating prefixes despite `trial`/`atrial`.** They are what
  catches `symptomatic`/`asymptomatic`, `typical`/`atypical` and
  `septic`/`aseptic`. The prefix must sit on a word of at least
  `NEGATED_WORD_MIN_LENGTH` (3) characters, so `t`/`at` is not a negation.
  Test: `TestTokens::test_a_negating_prefix_on_either_side_negates`.
- **`over` and `under` are not direction words.** Dropping one reverses no
  claim, and the lists are a choice to reject where a word does. (`during` for
  `over` was called a benign swap here until #651, which rejects it as a
  replaced word.) Change a list or a cutting rule only with a
  bump of `CONTRADICTION_RULES_VERSION`, in both languages; the oracle's
  `contradiction-rules` case holds the lists equal, and
  `test_the_contradiction_rules_version_moves_with_the_rules` fails on any
  change to the guard's code or data until the version is re-pinned.
- **A number is a token of its own, signed and with its decimal point.**
  Joining it to a neighbouring letter would make `10mg` against `10 mg` a
  numeric change. A Lancet middle dot between digits reads as `.`, because a
  model copies it that way. **A comma parts a number** (PR #648's review): it
  is a thousands separator, a European decimal or a list separator alike, and
  joined, `refs 3,4` against `refs 3, 4` (a whitespace difference) was a
  numeric change. Parting it costs no detection, since a changed digit still
  leaves a differing digit token. `1,000` against `1000` is still rejected, a
  formatting change judged not worth an exception. A sign stays joined only
  directly before its digit, so `- 0.5` against `-0.5` is rejected too:
  joining across the space would read `18 - 65` as a negative number. Test:
  `TestTokens::test_cuts`.
- **A bracketed citation marker left out whole is not tested** (PR #648's
  review). Canonical JATS text prints a body citation as the publisher typeset
  it, `[12]`, and a model quoting the sentence often drops it, which the
  digit rule rejected as `number`. A run of `[`, whole numbers parted by `,`
  or `-`, and `]`, unmatched whole on either side, is skipped. A changed
  marker (`[15]` for `[16]`) is still a number, as is any bracket holding
  anything else (`[0.5]`, `[2 to 5]`, `[95% CI ...]`). Not covered: a
  parenthesised marker (`(12)` is as often a count) and a superscript one that
  reaches the text as plain digits (a PDF's `20%12`). One printed raised is
  this section's last item (#954).
  Tests:
  `TestContradictions::test_a_dropped_citation_marker_is_accepted`,
  `test_a_citation_marker_added_by_the_quote_is_accepted`,
  `test_a_bracket_that_is_no_marker_is_tested`.
- **Any word replaced by another, or moved, rejects** (#651, the maintainer's
  call of 2026-12-23; it reverses #632's "a reordering is not caught"). The
  issue asked for the arm swap (0.986 in a 210-character sentence) and the
  spelled-out number. Measured first: naming the wrong arm **once** scored
  0.993 and `preoperatively` for `postoperatively` 0.989, among harmless
  edits (0.982 to 0.991), so a rule for swaps alone left the worse case and no
  usable threshold. With it, StudyAnalyzer's 118 labelled quotes part cleanly
  (highest unguarded reject 0.976, lowest accept 0.982). The cost, accepted: a
  misspelling, a spelling variant (`tumor`), `alpha` for `α`, and every
  paraphrase, whatever the threshold. Do not add typo tolerance: `EI` and
  `INB`, or `preoperatively`, are near spellings too.
- **What is not a replacement**: a word only left out, added or doubled; an
  article for an article (but `INB` for `the`, or `group B` for `group A`, is
  one, so articles are not simply dropped before aligning); a word parted by a
  hyphen or a space, as a PDF's line break leaves it. The words are aligned on
  their own, since changed punctuation shifted the greedy alignment and made
  an unmoved word look moved. Not covered: an article swapped with its
  neighbour (`control the group`) can read as a moved word; a replacement the
  alignment splits around a matching word reads as a drop and an add. Tests:
  `TestTokens::test_a_replaced_or_moved_word_is_a_contradiction`,
  `test_one_word_left_out_or_doubled_is_never_a_replaced_one`.
- **A word added at the window's edge is a replacement when the source has a
  word there** (found with #946; it completes #651). The best window leaves out
  a source word the quote replaced at its very start or end, since that scores
  higher, so `randomised to group B` was accepted for `group A` (0.991 in a
  107-character quote) as an added word. The clause decides: a full stop,
  comma, colon or paragraph break (two line breaks; one is a PDF's line end)
  beside the window means nothing stood there, **unless the quote has the same
  mark there** and so goes on past it as the source does (PR #948's review):
  `fatigue, vomiting` for `fatigue, nausea`, `vs. metformin` for `vs. placebo`,
  `S. pneumoniae` for `S. aureus`. A full stop is no exception, since nothing
  tells an abbreviation's from a sentence's; the cost is that a word invented
  past the sentence's end (`... to EI. Yes`) rejects too. Brackets are looked
  past (`(TAU)` for `(EI)`). An article added at the start is accepted, one at
  the end is not, since a quote ending on `a` names something (`group A`). The
  article is not accepted where the source's word there is on a list
  (`The treatment` for `No treatment`, PR #948's review); a digit there is let
  by, since a superscript citation folds to one
  (`standard.12 Patients`). Not covered: a listed word further off (`The` for
  `Not all`), and a clause mark the quote changes as well (`TAU, compared` for
  `EI; compared`). Tests:
  `TestContradictions::test_a_word_added_at_an_edge_replaces_the_word_there`,
  `test_a_word_past_a_mark_the_quote_shares_is_replaced`,
  `test_an_article_does_not_stand_in_for_a_listed_word`.
- **Chinese and Japanese have word lists; Thai, Lao, Khmer and Myanmar reject
  any changed letter** (#946, the maintainer's call of 2026-12-23, over
  rejecting any changed character in all six and over accepting as English
  does). Once the fuzzy search could cut a window there, a quote dropping `不`
  or turning `十二` into `二` would have been cited, as it already was where the
  sentence was a paragraph of its own. The lists are single characters, matched
  wherever they stand, so `小` in `小时` or `ず` in `必ず` rejects too: 6 of the 73
  one-character drops in the oracle corpus's two Chinese sentences and 10 of
  the 82 in its two Japanese ones (the `unspaced_dropped` cases). **They were
  written from the languages and checked on made-up sentences, not on real
  papers.** Not covered: a negation written otherwise (`困難`, `ぬ`). Tests:
  `TestContradictions::test_a_dropped_character_is_cited_whole_or_named`,
  `TestTokens::test_unspaced_terms_are_spelled_as_text_is_folded`.
- **The kana voicing marks are not accents** (PR #948's review). Folding
  dropped them with the accents, so `ず` ("not") read as `す`, every verb's
  ending, and a list of the kana before it missed most verbs (`生じず`, `含まず`,
  `用いず`): a quote saying that serious events *did* occur was accepted at
  0.992. `がん` also matched `かん` exactly. `fold_char` keeps U+3099 and U+309A.
  Tests: `TestUnicodeFolding::test_kana_voicing_is_kept` and the contract case
  `dropped-zu-after-any-stem`.
- **A sign directly after a character written without spaces is its number's**
  (PR #948's review). Chinese and Japanese put no space before a number, so
  `为-0.5` was cut as `为`, `-`, `0.5` and a dropped minus was a dropped symbol,
  accepted at 0.988. The cost: a hyphen dropped from `白细胞介素-6` rejects.
  Test: `TestTokens::test_cuts`.
- **A quote that starts just past a negation is rejected when it reads as a
  whole sentence** (#950, the maintainer's call of 2026-12-23, over leaving it
  and over rejecting every such match). `Prespecified ... adverse events ...
  were observed in either group.` is word for word in a trial's `No
  prespecified ...`, so it was an exact match, which nothing checked, and it
  was cited with the claim reversed (#949's quote, with `The` in front, was
  already rejected). Rejecting every match past a negation would cost `did not
  <q>differ significantly between the groups</q>`, a right citation in a
  common form. So the quote must present itself as a sentence: it ends on a
  full stop (`.` or `。`), or it opens with a capital where the source has
  none. Then the source's word directly before it is tested: one of
  `NEGATION_WORDS`, a word ending `n't`, or a negated relation. A clause mark,
  a paragraph break or a table cell's end (the canonical text's tab) between
  the two means the word is not the quote's; a hyphen is looked past
  (`Non-significant`), and so is any other symbol that is no clause mark.
  - **An ellipsis is no full stop** (PR 951's review). `…` folds to `...`, so
    `did not <q>differ significantly between the two treatment groups…</q>`,
    accepted at 0.97 before the rule, was rejected by it, and `verify_quotes`
    stops at a contradiction before it splits the quote at its ellipses. A
    quote ending on `ELLIPSIS_MIN_DOTS` full stops or more says that it goes
    on. The capital still decides: `Adverse events were observed…` rejects.
  - **An exact occurrence** that fails is passed over and the next is tried.
    **With none left the fuzzy search runs for another place** (#968, the
    maintainer's call of 2026-12-27, over correcting PR 966's "no quote
    accepted before is rejected"). Until then the match was rejected there: no
    window scores above those occurrences, and the guard never falls back to a
    worse one. But #954 made `serious adverse events increased mortality` an
    exact occurrence in `No serious adverse events increased mortality¹²`, so
    a quote the fuzzy search had found further on, a comma apart and not
    negated, was rejected. That place is found again
    (`exact-past-a-negation-then-near`, `issue_968_the_issues_quote`), and so
    is one never found before, on plain words (`-then-near-on-plain-words`,
    `issue_968_exact_then_near`).
    - **A window that overlaps an occurrence passed over is no candidate**
      (PR 970's review; the cases are `exact-past-a-negation-then-near-…`).
      The fuzzy search finds the place passed over again, in four ways:
      - at 1.0 on plain words, where it would always be the best window
        (`-on-plain-words`);
      - as `… mortality12` at 0.977 where a citation mark follows, since the
        refinement cannot end a window before the mark; there it outscores a
        place without a negation three commas apart, at 0.966
        (`-below-the-marked-window`);
      - a symbol before it, `(serious …` or `Non-significant …`: a fuzzy
        window starts after a space, an exact occurrence after a bracket or a
        hyphen too (`-with-that-place-in-brackets`,
        `-with-that-place-hyphenated`);
      - a word into it, for the same reason. **This one was accepted**, its
        own start being past an article and not a negation:
        `Non-a priori analyses were reported …` was cited for
        `A priori analyses were reported …`, which `main` rejects
        (`-a-word-into-that-place`, and `-past-a-dash`). The first cut
        excluded only a window that starts on the occurrence, which a window
        never does past a hyphen.

      A place that shares a character with an occurrence passed over is out
      with it (`issue_968_near_inside_a_passage_that_repeats_itself` is found
      beside one, not in it).
    - **A seed inside a place passed over does not vote** (#972, PR 978). Each
      such place is verbatim, so while they voted each took one of the
      `MAX_CANDIDATE_REGIONS` (5) candidates, and with five of them a
      near-verbatim place was never tried
      (`issue_972_five_passed_over_then_near`). A seed is left out by where it
      is found, not by the start it votes for: at a low threshold the
      clustering radius exceeds the passage, and leaving out by start would
      take a clean place beside the occurrence with it.
      - **An accepted match can become a rejection**, for two reasons. A place
        that was crowded out scores higher and contradicts the quote, and only
        the best window is judged (below;
        `exact-past-a-negation-four-times-then-near-outranked-past-a-negation`).
        Or, **at a low threshold, the clean place is lost**: beside an
        occurrence passed over, the one start left is its own, the alignment
        around it reaches the verbatim place, and the refined window overlaps
        that and is dropped
        (`exact-past-a-negation-then-near-directly-before-it-at-a-low-threshold`,
        found on `main` at 0.70, rejected here; found by both at 0.85).
        Accepted because it fails closed and step 3 is best-effort at low
        thresholds anyway.
      - **Measured** (2026-12-31, a script outside this repository) on 278,199
        generated quotes and texts, one to nine verbatim repeats and one to six
        near places, thresholds 0.5 to 0.95, against `main`: 15,813 rejected
        there are accepted, 1,606 accepted are rejected and 1,674 are cited
        from another place. A better place was lost in 815 and 86 of the last
        two, mostly at 0.5 and 0.6; one at 0.80, and none in the 83,513
        pairs at 0.85 and above. The texts are made up: no real quote of this
        shape has been met.
      - **Not covered** (#529): a seed that occurs more than
        `SEED_MAX_OCCURRENCES` (64) times is dropped before the skip, so 64
        verbatim repeats and one near place are still rejected
        (`issue_972_sixty_four_passed_over_leave_no_seed_to_vote`).
        `CONTRADICTION_RULES_VERSION` 9.
    - **Not this rule's** (#971, fixed since; *A fuzzy match's window*,
      below): with no exact occurrence, a fuzzy window that leaves out the
      quote's opening article starts past the article, so
      `Non-a priori … reported in …` was cited at 0.98 for
      `A priori … reported, in …`.
    - **The rest of the fuzzy search is as ever.** Only its best window is
      judged, so a second place past a negation that scores above a place
      without one still rejects (`issue_968_near_best_window_only`).
    - **When that search accepts nothing the verdict is the occurrences'**:
      similarity 1.0 and `NEGATION`, whatever the best window's own similarity
      or contradiction (`exact-past-a-negation-then-near-contradicted`,
      `-under-the-threshold`, `-past-a-negation`). So the only result that
      moves is a rejection at 1.0 that becomes an accepted near match.
    - **The cost**: the fuzzy search now runs for such a quote, where the
      rejection was immediate (the module docstring has its cost).
    - **Not changed**: the same quote without its capital is still cited,
      exact, from the sentence after `No`
      (`issue_968_clause_cited_past_the_negation`): #950's limit, a clause
      quoted without either sign.
    - **Measured** (2026-12-27, a script outside this repository) on 40,000
      generated quotes and texts (a lead with or without a negation, a citation
      mark, an exponent, commas; one to three sentences; thresholds 0.9 to
      0.98), through the matcher before PR 966, `main` and this change. None
      accepted before PR 966 is rejected. 93 that `main` rejected are accepted
      again. 1,266 differ from `main`, each a rejection at 1.0 (994 `NEGATION`,
      272 `NUMBER`) that is now an accepted near match. Those counts are of
      the first cut, which excluded only a window starting on the occurrence.
      **The overlap rule** (2026-12-28, PR 970's review, 60,000 more generated
      pairs with the negation joined by a hyphen, dash, slash or bracket as
      well as a space, thresholds 0.3 to 0.98): none accepted before PR 966
      is rejected; 2,387 differ from `main`, each a rejection at 1.0 (2,110
      `NEGATION`, 277 `NUMBER`) now accepted; no accepted span overlaps an
      occurrence passed over. The first cut accepted 168 that did: 151 are
      rejected again and 17 are found elsewhere, and 288 it rejected are
      found. The texts are made up: no real quote of this shape has been met
      (PR 966's 4,420 articles held none).
  - **A fuzzy match's window** is tested at its start in the same way (the
    pre-PR review): with the rule on the exact path alone, the same quote with
    one comma dropped, or without the source's `[12]`, was still cited at
    0.99. Only the best window is tested, as for every contradiction, so an
    equally worded place further on is not tried
    (`issue_950_fuzzy_best_window_only`).
    - **An opening article the window left out is looked past** (#971, found
      by PR 970's review, on `main` before it). A fuzzy window starts after a
      space. Where the source joins a negation to the article (`Non-a priori
      …`, `No—the …`, `not/an …`) the best window therefore starts one word
      in, and the word before it is the article:
      `Non-a priori analyses were reported in …` was cited at 0.98 for
      `A priori analyses were reported, in …`. When the quote opens with an
      article and the window does not open with that word, the source's
      article before the window is looked past and the word before it is
      tested (`near-past-a-negation-glued-to-an-article-left-out`,
      `-slash-before-an-article-left-out`). Each condition keeps a right
      citation:
      - a window that kept its article is tested as before, so
        `The results were reported, in …` is still cited from
        `In hepatitis non-A the results were reported in …`, where the `A`
        is a name (`near-past-a-negation-glued-to-a-name-article-kept`);
      - a quote that opens with no article is tested as before, so a list
        item quoted with its dash, `- Results were reported, in …`, is still
        cited from `… non-A results were reported in …`
        (`-glued-to-a-name-quote-opening-on-a-dash`).

      **Not covered**: a quote that leaves the article out altogether
      (`Priori analyses were reported, in …` from `Non-a priori …`,
      `issue_971_quote_without_the_article`). The negation is then a word
      further off, as in `No such …` below, and telling the article `a` from
      the name `A` would need the source's case. **Measured on generated text
      only** (2026-12-28, 40,000 pairs, the script not committed): 3,561
      differ from `main`, each accepted there and `NEGATION` here at the same
      similarity, and each has a negation joined to an article directly
      before `main`'s window. None joined to another word (`Then-a`, `pre-`,
      `group A/`) moves, and no rejection becomes a match. No real quote of
      this shape has been met. `CONTRADICTION_RULES_VERSION` 8.
  - **The cost: a clause quoted with its closing full stop inside the answer's
    own negation** (`did not <q>differ between the groups.</q>`) is rejected,
    and so is one after `without`, `cannot`, `failed` or `lack`, which the list
    holds too. An abbreviation's stop counts as a full stop
    (`... and control vs.`). `no` for "number" before a digit rejects
    (`Grant no 12345 was awarded.`). The Chinese characters are matched
    wherever they stand, so a sentence quoted from just past `南非` (South
    Africa) rejects, and a Japanese `ず` before a quote rejects although it
    negates the clause that ends there. Outside canonical text a single line
    break is no paragraph break (it is a PDF's line end), so a `none` ending
    the line before rejects.
  - **Measured** on StudyAnalyzer's 121 labelled quotes against its two fixture
    papers (2026-12-23, a script outside this repository): no verdict changes.
    45 of the quotes are exact matches; 37 of those end on a full stop and
    none opens with a capital its paper lacks, so the full stop is the sign
    that decides. In its real trial (`real_rct.xml`) the rule's own walk finds
    a negation before 54 of 5,607 word starts. No model's answers were
    measured for how often a clause is quoted that way.
  - **Not covered**: a quote without a full stop that starts on a word the
    source capitalises too (`Kaplan-Meier estimates were reported`) or on a
    digit (`30-day deaths occurred`); a full stop inside a closing quote mark
    or bracket (`... in either group."`); a negation further off (`No such
    ...`); one of `UNSPACED_NEGATIONS` (`难以`); a number or a
    direction before the quote (`Fewer patients ...`); and the same at
    the quote's end (`... increased` from `... increased less`, or a Japanese
    negation, which follows its verb).

  Tests: the contract cases `exact-past-a-negation-*` and
  `near-past-a-negation-*`; the oracle's `issue_950_*` and `issue_968_*`
  cases hold each cost and each limit above as it is.
- **A quote that runs the source's exponent into its number is rejected, never
  the reverse** (#528). `103` was an exact match for `10³`. The maintainer
  chose on 2026-12-24 to refuse a superscript digit on one side against a plain
  one on the other; a survey taken after that call halved it. In 4,990 article
  bodies of `PMC012xxxxxx` an unsigned power of ten is a JATS `<sup>` 4,093
  times and Unicode 239 times, and the readers printed `10<sup>3</sup>` as `103`
  (until #952), so refusing `10³` against a source's `103` would refuse the quote
  that is right. The maintainer confirmed the one way the same day, with #952
  decided: a text stored before that fix, or read from a PDF, still reads `103`.
  (A signed one, 2,093 and 8 times, read `10-3`: not affected.)
  - **An exponent is a run of superscript digits directly after an ordinary
    digit.** The fold is kept (over the issue's options 2 and 3, which change
    every superscript), so `m2`/`m²`, `10-3`/`10⁻³`, `SO42-`/`SO₄²⁻` (a
    subscript is no ordinary digit) and `mortality.12`/`mortality.¹²` match
    exactly as before: run into the text they make no other number. A footnote
    mark after a value (`0.0184` for `0.018⁴`) rejects, which is right.
  - **In the quote, any digit but a superscript one is a base** (PR 953's
    review): `SO₄²⁻` for a source's `SO4²⁻` keeps the superscript, and the
    ordinary-digit test read on both sides called it lost.
  - **It rejects as #950 does**: an exact occurrence is passed over for the
    next, and a fuzzy match's best window is tested. With none left the fuzzy
    search runs without the places passed over, as for a negation (#968). The
    maintainer's call named the negation alone; the exponent has the same
    defect from the same cause (`Counts of 103 cells fell`, found at a later
    `counts of 103 cells, fell` before PR 966, was rejected for the
    `10³ cells fell¹²` before it), so it follows
    (`exponent-lost-then-near*`). When that search accepts nothing, `NUMBER`
    is reported before `NEGATION`, as the enum declares them
    (`issue_968_exponent_lost_both_verdicts_number_first`).
  - **Not covered**: `10^3` for `10³` rejects although it is right, as it did
    before (its digits are cut differently); the exponent moved between two
    numbers whose last digits are alike (`10³ and 103` for `103 and 10³`,
    `1.52 and 2.5²` for `1.5² and 2.52`) passes; a subscript base (`101₂`) or a
    circled digit (`10③`) still folds. A formula whose source has an ordinary
    digit before the charge is held to the rule: `SO42-` is refused for
    `SO4²⁻`, though not for `SO₄²⁻` (the review's draw of about 29,000 PMC
    article bodies held no `SO4²⁻`-like formula in Unicode, and `SO4<sup>2−</sup>`,
    which #952 prints so, has 1 like it in 4,000). So is `5½` for a source's
    `5¹⁄₂`, wrongly; how often it occurs is not measured.

  Tests: the contract cases `exponent-*`, `signed-exponent-flattened` and
  `superscript-*`; the oracle's `issue_528_*` cases hold the limits, and
  `issue_968_exponent_lost_*` the search past an occurrence passed over.
- **A superscript citation mark left out whole is not tested, where the text
  can tell it from a value** (#954, the maintainer's call of 2026-12-26: after
  a word or punctuation, never directly after a digit, never a unit). Since
  #952 a JATS or HTML text prints a mark raised, but `m²` and `mortality¹²` are
  both digits after a word. **Measured** on the digits-only `<sup>` in the body
  paragraphs of 25,000 articles (the first 5,000 of five `oa_comm` packages:
  `PMC002`, `005`, `008`, `011`, `012`; a script outside this repository). One
  that wraps an `<xref>` is a mark (109,803); any other (72,351) is a value, or
  a mark its deposit does not link.

  | Raised digits that no letter or sign follows, after | Marks | Others |
  |---|---|---|
  | a digit | 2,111 | 13,694 |
  | a word of 1 to 3 letters | 3,581 | 32,457 |
  | a word of 4 or more letters, a lone `²` or `³` | 1,236 | 481 |
  | a word of 4 or more letters, any other run | 30,298 | 720 |
  | `)`, a lone `²` or `³` | 121 | 253 |
  | `)`, any other run | 3,263 | 72 |
  | `.` `,` `;` `:` `%` or a closing quote mark | 55,524 | 396 |

  So the fourth, sixth and seventh rows are marks and the others are not.
  Of the 1,188 others in those rows, the ones looked at are note numbers and
  unlinked marks, and values set against a protein's or gene's name
  (`mCherry¹²⁹`, `LPEL³⁸⁷`).
  - **A full stop does not always end a sentence**: the second measurement
    found `lbs/in.²`, the unit in a BMI's definition, forgiven. A lone `²` or
    `³` after the full stop of a word of 1 to 3 letters is a power too. The
    cost is `et al.²` and a sentence that ends on a short word.
  - **The gain, measured** on 4,420 `PMC012xxxxxx` articles, by dropping every
    linked mark from sentences of 40 to 400 characters without a `[`, at 0.98:
    of 1,268 rejected as `NUMBER` before, 946 are accepted; 27 more fall under
    the threshold. No sentence accepted before was rejected or moved. Of 4,381
    sentences rejected for another raised number dropped, 26 are now accepted,
    most of those looked at unlinked marks or note numbers. Not measured: how often a real answer
    drops a mark.
  - **The guard reads the window a second time, with its marks known, only if
    the first reading contradicts**, so this can accept a quote and never
    reject one. The second reading cuts a mark as a token of its own:
    `in 2010.¹²` is otherwise the number `2010.12`. Each mark is judged alone,
    so a quote may keep one and leave out the next.
  - **An exact match may end where a mark begins** (`lowered mortality` from
    `lowered mortality¹²`), as it may before a full stop. Such an occurrence
    can be one that #950 or #528 passes over, which cost a quote found
    elsewhere before; #968 (above) is the fix.
  - **Not covered**: a list or range in one `<sup>` (`1,2`, `12-14`), which the
    readers print plain; a range of two marks (`¹²–¹⁴`), since a dash follows
    the first; a mark after a short word (`RCT¹²`, `follow-up¹²`). A mark costs
    similarity, as a bracketed one does, so a short quote without it can fall
    under the threshold (29 characters at 0.98 do).

  Tests: `TestContradictions::test_raised_digits_are_a_mark_only_where_they_can_be_no_value`,
  the contract cases `mark-*`, `marks-*` and `*-dropped`; the oracle's
  `issue_954_*` cases hold the limits.

## quality — what a PICO request failure is, and two reply fields (#573, #578)

- **In Python, only the provider failing is `REQUEST_FAILED`; what no retry
  cures propagates unwrapped.** The maintainer's choice on 2026-10-31, over
  logging a bmlib defect at ERROR and over a new kind. `PicoAgent._ask`
  re-raises a `_BUG_TYPES` member (restated from `transparency`, held to
  agreeing by `tests/test_transparency.py`) and an `ImportError` (a provider
  SDK that will not import), and `_check_provider` refuses an unknown provider
  (`ValueError`) and an uninstalled SDK before any request, so both raise
  whatever the text's length. A `ValueError` the request itself raises is not
  re-raised: an SDK reading a 200 body that is not JSON raises one, which is
  the remote's (PR #615's review; the first cut re-raised every `ValueError`).
  Since #616 the same holds on a text condensed first, when the condensation
  fails: the harness keeps what each failed batch raised
  (`ProcessingResult.batch_exceptions`), and the worst decides — a defect or
  the key error raised anywhere in the run propagates, then a request no retry
  cures and then one a retry may are `REQUEST_FAILED`, never the last batch's
  merely for being last (PR #666's review). A defect raised in a
  condensation that still produced a digest from its other batches (PARTIAL)
  refuses that digest and propagates too (#665): a defect may depend on one
  batch's content, so the others succeeding proves nothing about it. A missing
  Anthropic key raises `TypeError` from the SDK and so propagates too: a
  configuration error, not a bmlib defect, but no retry cures it either. The
  readers raise a private `_UnreadableReplyError`, and only that is re-asked,
  so a `ValueError` from bmlib's own code while reading a reply propagates
  rather than being requested again as the model's fault. Tests:
  `tests/test_pico_agent.py::TestTheExtraction::test_what_no_retry_cures_propagates`,
  `test_an_unknown_provider_is_refused_before_any_request`,
  `test_a_value_error_from_the_request_is_request_failed` and
  `test_a_defect_while_reading_propagates_and_is_not_re_asked`.
- **Rust keeps every `ChatError` as `RequestFailed`**, an unknown provider and a
  missing key included: `JsonChat` flattens the typed `ChatError` to a string
  shared with the Cochrane tiers, and Rust has no exception to propagate (its
  bmlib defect is a panic). Do not "fix" the divergence in one language alone;
  the maintainer chose to document it. Since #659 Rust's `RequestFailed` says
  `retryable: false` for those (and for a refusal), so a caller retrying it
  no longer retries them; Python's `PicoError.retryable` follows the same
  rule for what reaches `REQUEST_FAILED` there.
- **An integer `sample_size` is kept as its digits; a float or a `bool` is
  unstated.** Python's `str(150.0)` is `"150.0"` where Rust's is `"150"`, so a
  float is refused in both rather than spelt two ways. An integer past 64 bits
  is refused in Rust (serde_json reads it as a float) and kept in Python, a
  `shortcut:` at the site. Test: the oracle cases `sample_size_integer` and
  `sample_size_float`.
- **A blank `description` is refused and re-asked, as a non-text one is**,
  whatever the part's `reported`: it shows nothing. Tests: the oracle case
  `blank_description_then_whole` (`reported: true`), and for both values of
  `reported` `TestReadingAReply::test_a_blank_description_raises_as_null_does`
  and Rust's `a_blank_description_is_refused_as_null_is`. Whether the prompt
  should ask for a description on a part not reported is #618.

## quality — a contradicted PICO quote and the part's state (#647)

- **A parallel list and a state of its own**, the maintainer's choice on
  2026-11-09: a quote `find_passage` rejects as a contradiction (#632) is a
  `PicoContradictedQuote` in `PicoPart.quotes_contradicted`, never also in
  `quotes_not_found`, and a reported part with no citation and at least one
  is `CONTRADICTED`.
- **A found quote outranks a contradicted one, and `reported: false` stands
  beside one.** The state ladder is `NOT_REPORTED`, then `VERIFIED`, then
  `CONTRADICTED`, then `UNVERIFIED`, so a `VERIFIED` or `NOT_REPORTED` part
  may carry contradicted quotes, read from the list and not the state. A
  found quote makes a `reported: false` part reported (#577) where a
  contradicted one does not: the paper holds the first and refutes the
  second. Do not "fix" either by reading the state alone. Tests:
  `tests/test_pico_agent.py::TestReadingAReply::test_a_found_quote_outranks_a_contradicted_one`,
  `test_not_reported_keeps_a_contradicted_quote_and_its_state`, and the
  oracle case `contradicted_quotes`.
- **A `CONTRADICTED` part's confidence counts in `overall_confidence`**, as an
  `UNVERIFIED` one's does: only `NOT_REPORTED` is kept out. This follows the
  existing rule and was not decided separately. Test:
  `TestWhatAReplyGives::test_a_contradicted_part_counts_in_the_mean`.

## fulltext — an HTML page's parse bounded by memory, not by a model of html5ever (#723)

html5ever rebuilds every formatting element a closed block left open each
time text follows, so a page can have it create elements with the square of its
length (91 KB: 4.6 GB in Python, 2.8 GB in Rust). Each language bounds what is
*built*, because nothing read from the page bounds it: #656's `<`-count cap
admits that page (12,002 `<`), and a pre-scan cannot know the list of active
formatting elements without being the tree builder. Decided by the maintainer
(2026-11-09), each against its alternative:

- **Python parses in a child process, killed past `HTML_PARSE_MAX_BYTES`**,
  not in-process. markupever holds the GIL for a whole `process()` call (a
  watchdog thread ticked twice in 1.2 s) and exposes no tree sink, so nothing
  in this process can run while the memory grows. Do not "simplify" it back
  in-process. Its memory is read with **psutil** (the `html` extra), over
  hand-written per-OS calls. The page goes in **through a temporary file, not
  a pipe**: `Popen.communicate()` writes its input only on the call that
  passes it, so retried after a timeout it left the child waiting for the
  rest of its page for ever. The child is started with `-P` and this
  process's `sys.path`, and refuses to run if it imported another `html.py`
  than the parent's (PR #724's review: with `-c` alone a `json.py` in the
  caller's current directory ran in it). Cost: about 60 ms per page, and a frozen
  application cannot convert HTML (a `RuntimeError`). Tests:
  `tests/test_canonical_html.py::TestTheParseRunsInAChildHeldToItsMemory`.
- **Rust counts the elements its sink creates and feeds the page in pieces of
  64 code points**, not a panic out of the sink caught by `catch_unwind`.
  Read only between 16,384-code-point chunks the count would come about 5.5
  million elements (about 1 GB) late on #723's page, one chunk holding about
  1,365 of its rebuilds; a piece of 64 holds about five of them, and about
  sixteen on `<p>x` (4 code points a rebuild). Small
  pieces cost 5.6 ms against 4.4 ms on a 486 KB page. Tests:
  `a_page_rebuilding_its_formatting_elements_is_stopped_by_its_count` and
  `the_element_count_refuses_one_past_the_budget` in
  `rust/bmlib/src/fulltext/canonical/html.rs`.
- **The two languages refuse by different measures** (bytes held against
  elements created), so the shared `html_parse` contract holds neither limit.
- **`HTML_MAX_CHARS` is gone** (#656, below): the page's `<` count is capped
  instead, and Rust's budget is three elements per `<` rather than one per
  code point.
- **Measured on real pages, and neither budget moves** (#726,
  `scripts/sample_html_pages.py`, `tests/data/html_page_shapes.json`). Of 142
  pages served to a plain client (73 articles, legacy `<font>` pages
  included), none built more than 0.0365 elements per code point, and none
  more elements than it holds `<`. So the Rust budget was about 27 times what
  any page needed (since #656, three per `<`, about five times on the 295
  pages of both corpora), and Python's child peaked at 35 MB of its 1 GiB. The two
  languages disagree only on pages shaped like #723's (since #656 from
  `rebuilding(40)`, 122 `<`, refused by Rust, converted by Python), and no
  real page was. Do not widen `HTML_ELEMENT_ALLOWANCE` or `ELEMENTS_PER_TAG`,
  or base the budget on the length again, to close that gap without a real
  page that needs it; re-run the sampler first.

## fulltext — an HTML page capped by its `<` count, not its length (#656)

#654's cap refused every page longer than 2,000,000 code points, to bound one
chunk's parse time. A page saved with its images and fonts inline is long
without being expensive. Measured with SingleFile on the DOI targets of #726's
corpus (`tests/data/html_saved_page_shapes.json`, the sampler's
`--saved-dir`): 6 of 81 article pages (7.4%, Wilson 95% 3.4-15.2%) were over
it, up to 13.3 million code points, `data:` URIs a median 94% of each page. All 6
converted beneath the cap in 0.16 s and 88 MB at most in Python and 41 ms in
Rust (a release build). The remedy, a `<` cap with Rust's budget based on
`<`, was the maintainer's choice (2026-11-10); the factor, the names and the
version are this PR's, each against its alternative:

- **The cap is on `<`, `HTML_MAX_TAGS` = 666,666**, not on the length and not
  on a parsed tag count. Only a tag opens an element, so the depth a chunk's
  time grows with is bounded by the `<` read, and counting a character needs
  no tokenizer. A `<` in text or in an attribute counts too, which only errs
  towards refusing. 666,666 is the old cap divided by three, so the worst page
  measured at the old cap (`<i>` nested to the page's length) is exactly at
  the new one and its timing still holds. The most `<` on any of 295 real
  pages was 6,447. Tests: `test_a_page_past_the_tag_cap_is_refused_unparsed`
  (Rust `a_page_past_the_cap_is_refused_unparsed`) and
  `a_page_long_with_data_uris_is_converted`, in both languages.
- **Rust's element budget is `3 × tags + HTML_ELEMENT_ALLOWANCE`**
  (`ELEMENTS_PER_TAG`), not one per code point. With the length uncapped, a
  page padded with text or `data:` would otherwise raise its own budget, and
  #723's page could then build gigabytes. Three is a bound above the most
  html5ever was measured to imply per `<` without rebuilding a formatting
  element (`<col><td>`, 2.5; nested `<table><td>`, 2.0; the tightest real page
  used a fifth of the budget), and at the cap it is the
  memory the old budget allowed at 2,000,000 code points (1,999,998 against
  2,000,000). It is stricter only for pages that rebuild formatting elements:
  `rebuilding(40)` is now refused by Rust and still converted by Python. No
  real page built more elements than its `<` count. Tests:
  `padding_a_page_buys_it_no_element_budget`,
  `the_most_html5ever_implies_per_tag_is_within_the_budget`,
  `a_small_rebuilding_page_is_refused_by_its_tags`.
- **A page's length is bounded by memory alone.** Python's child is killed past
  `HTML_PARSE_MAX_BYTES` (the longest saved page took 4.7 bytes per code point
  over the interpreter's own 29 MB, the six 4.6-9.2, so about 220 million code
  points of such a page); Rust holds a copy linear in the page's length, which
  the caller already holds once. No length cap is kept beside the `<` cap.
- **The names stay; the field moves.** `HtmlPageTooLargeError` and
  `HtmlError::TooLarge` still say a page was too large to parse, now in `<`:
  the field is `tags` (was `length`), and `TooManyElements` gains `tags`. A
  match on `TooLarge { .. }` keeps compiling; a struct literal does not.
- **`HTML_CANONICAL_VERSION` stays 1.** A page that converted converts the same
  (all 153 saved pages' text and element counts are unchanged); a page refused
  before has no stored text to make stale.

## quality — the appraisal file refuses a repeated member name (#828)

The rule is in `docs/manual/appraisal_file.md` (*Reading JSON*, *Messages*,
*Check order*); the rows named are `raw_refusals` of
`tests/fixtures/appraisal_file.json`, which both languages assert.

- **The repeat is said before `format` and `format_version`.** A version-2
  file that repeats a name is told about the repeat, not to update bmlib: a
  text that repeats a name has no one reading, whatever version it claims.
  Rows "repeated field in a newer file" and "repeated field in another
  format's file".
- **Two copies with the same value are refused too**, and names are compared
  as serde_json reads them: escapes read, no case folding, no Unicode
  normalisation. Rows "repeated field", "repeated field, spelled with an
  escape" and "names that differ in case are not a repeat".
- **Rust parses the text twice.** `Value` keeps the last copy only, and
  building the `Value` in the second walk's visitor would re-do serde_json's
  own reading. Argued inline at `refuse_repeated`; `HANDOVER.md` says when to
  come back to it. Its `is not JSON` fallback is unreachable after the first
  parse and stays as the fail-closed answer; a visitor that refused a valid
  file would fail the fixture's cases.
- **The dot is left out where the path so far is empty**, so an empty name at
  the top adds nothing (`file`). The path only has to be the same in both
  languages; how a name in it is shown is #984's, below. Rows
  "repeated field under an empty name" and "repeated field below an empty
  name".
- **Python's `_refuse_repeated` does not recurse**, as `_check_json` does
  not: a file nested 127 deep read by a deep caller would otherwise raise a
  bare `RecursionError`. Do not widen the reader's `except` over it instead,
  since that file is JSON. Test:
  `test_a_repeat_at_the_deepest_nesting_needs_none_of_the_callers_stack`.

## quality — what the appraisal file holds records to across the file (#829)

#829 asked, of four cross-record rules, for a check or a line saying it is
not checked. Three became refusals: a span's text length, a paired run's step
outcomes, and pairing both ways with the text (rows of
`tests/fixtures/appraisal_file.json` whose names start "mark text", "quote
text", "paired run", "appraisal names" and "unpaired run"). The fourth rule,
and the unpaired half of the second, stay unchecked on purpose; the fixture's
case "held across records" reads both:

- **A run's `kind` is not checked against its `status`.** `kind` is how far
  the run got, set as soon as it is known. StudyAnalyzer, the format's
  writer, exports `(incomplete, assessed)`: a failed second look keeps a run
  whose steps are all done incomplete (its `export_map.rs`,
  `a_run_maps_whole`). Refusing it would refuse that app's own files. Run C4
  is incomplete and assessed.
- **An unpaired run whose outcomes step is not done has its step outcomes
  unchecked**, as does a paired run whose appraisal is not in the file: there
  are no outcomes to index. StudyAnalyzer plans a run's D2-D5 steps only once
  its outcomes are known, so such a step does not arise from it; a refusal
  would be a guess at another writer's states. Runs C5 (its appraisal not in
  the file) and C6 (unpaired, outcomes step pending) carry step outcome 5.

The three that are checked rest on StudyAnalyzer's own rules: a mark's and a
quote's text is sliced from the canonical text at its span (`wording`),
`paired_runs` is every run whose `appraisal_id` is the appraisal (so pairing
is symmetric by construction), `create_run` refuses a paired run on another
canonical text, and confirmed outcomes never change. The span length is
counted in code points; two refusals pin it against a UTF-8 byte count and
a UTF-16 unit count. Only the text's `sha256` is compared, never the rest of
the paper: C4's identifiers, title and `converter_version` differ from its
appraisal's. A paired run's step outcomes index the appraisal's outcomes,
not its own proposals: C4 proposed one outcome and its D2 step reads
outcome 1 of its appraisal's two.

## quality — an outcome's `from_proposed` in the appraisal file (#838)

An appraisal's confirmed outcome names, in `from_proposed`, the machine
proposal it came from. Two rules became refusals: no two outcomes of one
appraisal share a `from_proposed` (rows "from_proposed repeated…"), and,
where the appraisal's **first** paired run is in the file with its outcomes
step done, each `from_proposed` is below that step's outcome count (rows
"from_proposed … past …"). Both are StudyAnalyzer's own `confirm` rules
(`appraisal_store.rs`, `check_outcomes`).

- **"First" is `paired_runs[0]`, read literally.** StudyAnalyzer's `confirm`
  reads the proposals of the appraisal's latest paired run, but before
  confirmation an appraisal has only one (`evidence.rs` creates a paired run
  only when none exists, and a re-paired run, which has no outcomes step, needs
  a confirmed appraisal). So the run `confirm` read is the first in
  `paired_runs` (oldest first). The fixture's case "held across records" has
  A5, whose first paired run C8 has not proposed yet and whose second, C7,
  proposed one outcome: A5's `from_proposed` 3 stands. Do not widen the
  check to "any paired run with proposals".
- **Not checked**: an appraisal whose first paired run is not in the file
  (an incremental export), or whose outcomes step is pending, failed or
  absent (there is nothing to index, as for a run's step outcomes, #829),
  and a `from_proposed` on an appraisal with no paired run, which
  StudyAnalyzer cannot write but a refusal would be a guess at another
  writer's states. A null `from_proposed` (an outcome the reader added) is
  never a repeat: A5 holds two.

## quality — the appraisal file holds a result and a status to the models (#894)

The rule is in `docs/manual/appraisal_file.md` (*An outcome's result*, the
types *level*, *count* and *status*, and *Messages*); the rows are the 31 of
`tests/fixtures/appraisal_file.json` that `result_refusals()` in
`scripts/make_appraisal_file.py` builds, and the case "range edges" holds
the values each range still lets through.

- **`ci_level` is a fraction, and 95 is refused, not divided.** The outcome
  agent reads a model's reply "as printed" and divides a value in (1, 100) by
  100; that is a reading of free text. The file is written from
  `ReportedResult`, which holds a fraction, so a 95 in a file is a writer's
  fault and guessing its unit would hide it.
- **A result is wholly absent or whole.** `measure`, `scale` and `estimate`
  come together because `ReportedResult` cannot be built without them; a
  bound, a level or a count without them has no model to load into. Do not
  relax this to "each number checked alone": the point is that every result a
  file holds loads.
- **The Rust fields stay `Option<u64>`** for `n_analysed` and `status`. The
  range is checked on reading and writing; narrowing the types would break
  StudyAnalyzer's `export_map.rs` for no gain.
- **`asked` is not held to `error`.** StudyAnalyzer writes `asked` true for a
  look that failed, but that is its own state and no model rule; only
  `retryable` and `status` without an `error` are refused, as
  `rob2_d5_facts` refuses them.
- **The HTTP range is a second pair of constants** (`MIN_HTTP_STATUS`,
  `MAX_HTTP_STATUS`) because `appraisal_file` imports no agent module;
  `test_the_status_range_is_the_models_own` holds them to
  `_full_text_agent`'s.

## quality — agreement between raters: what reads as an oversight

`bmlib.quality.agreement`, both languages; the design is StudyAnalyzer's
`2026-12-28-agreement-view-design.md`, which left these to the builder
(2026-12-29).

- **A paper whose records disagree on an identifier is left out whole**, though
  they share another. The records may be of two papers, and a comparison across
  two papers would count as disagreement. A record that would not have been
  compared (not blind, say) can cause this too: it also links the others to the
  paper. So the list names every record, and a wrong identifier can be found
  and corrected. Tests:
  `test_a_paper_with_conflicting_identifiers_is_left_out_whole`,
  `test_a_conflict_names_the_record_that_brings_it_though_not_used`.
- **A failed or partial newest run is not filled from an older one**, so a new
  run can lower the number of comparisons. Filling would mix two runs into a
  record nobody made. But a run that names no outcome is no record, so a run
  that failed at its first step hides nothing. Tests:
  `test_what_the_newest_run_did_not_assess_is_not_filled_from_an_older_one`,
  `test_a_run_without_usable_outcomes_is_left_out`.
- **Questions of a domain only one rater assessed are not in `only_a` or
  `only_b`.** Those say that a question did not apply to the other; the domain's
  own verdict carries the gap. Test:
  `test_a_domain_one_did_not_assess_leaves_its_questions_out`.
- **`Tally.papers` is a list of papers, not a number**, because numbers do not
  add up: four humans who rated one paper are four comparisons of one paper.
- **A name in an older file is not shown once the latest leaves it out.** The
  reviewer may have withdrawn it. Test:
  `test_a_name_withdrawn_from_the_latest_file_is_not_shown`.
- **`risk_answer` has no 'none'.** The design allowed for questions without a
  direction. The guidance's boxes of signalling questions (pages 17, 28, 29,
  45, 54, 63 and 64) colour all 22. Test:
  `test_the_risk_answer_agrees_with_the_rules`, which holds the table to the
  decision rules, transcribed apart from it.
- **No percentage and no kappa** (the design's §2): the counts are what either
  would be computed from.

## quality — the appraisal file's two length limits (#984)

Both are the maintainer's call (2026-12-30), and the rows named are in
`tests/fixtures/appraisal_file.json`.

- **A reviewer's name is refused past 80 code points**, not cut: a cut name
  would be written back as another name. It is a person's name (a model is a
  run's `model`), and 80 is what StudyAnalyzer allows its own reviewers,
  counted the same way, so no file it writes is refused. The writer refuses a
  longer one too. Row "reviewer name of 81 characters"; the case "range edges"
  holds one of 80.
- **A member name is shown to 80 code points and escaped, in the path too.**
  The cut comes before the escaping, so no escape is halved; one rule serves
  path and reason, so a quote or a backslash in a path is escaped as well.
  Every other text a refusal holds is bmlib's own. Rows "unknown field name…"
  and "repeated field below a name with line breaks".
- **Not limited**: the whole path (at most 126 names, each cut), and the other
  texts a host may show (an outcome's name, a run's `model`).

## quality — what the appraisal file's refusals say, and its numbers (#830)

#830 asked for four things after PR #827's review. All four were the
maintainer's call (2026-12-07):

- **A refusal's position is `detail`, kept out of the message.** The
  message `<path>: <reason>` is the fixture's contract, so a position in it
  would have to agree across languages, and it cannot: Python's `colno`
  counts code points and serde_json's `column()` bytes, the two parsers stop
  at different points, and Python's NaN, number, nesting and surrogate
  refusals come from hooks and a walk after parsing, with no position. Only
  `byte <n>` for `is not UTF-8` is the same in both, pinned by each
  language's unit tests on the same inputs (the fixture cannot hold bytes
  that are not UTF-8). Tests:
  `test_not_utf8_says_at_which_byte` / `not_utf8_says_at_which_byte`.
- **The writer names a `num` that is not finite.** Python dumps the dict,
  runs the reader on the bytes (size cap first, as Rust), and only when that
  says `file: is not JSON`, or the dump fails, runs the fields' checks on
  the dict to name the `num`; a field checked before the size cap would say
  something other than Rust for a file over it. Rust writes a non-finite
  `num` as text, only while `write_appraisal_file` serializes (a
  thread-local flag, cleared by a drop guard), so the reader refuses it at
  its path. A plain `serde_json::to_vec` of the types still fails, as
  before. A NaN inside `ladder_settings`, which only Python can hold, is
  still `file: is not JSON`. One case still differs: a file over the size
  cap that also holds a non-finite `num` is named by its `num` in Python,
  which cannot dump it to measure it, and by its size in Rust. Tests:
  `test_writer_checks_the_size_cap_before_the_fields`,
  `test_writer_names_a_num_that_is_not_finite`,
  `the_writer_names_a_similarity_that_is_not_finite`.
- **Numbers stay as lossy as serde_json.** Refusing an integer past 64 bits
  would need Rust's second walk over the text to spot such literals, since
  serde_json hands back an `f64`; both languages already lose the same
  digits, so the manual says so (*Reading JSON*, *Precision*) instead.
- **`AppraisalFile` has no `format` or `format_version`.** They could hold
  only the constants, and a writer that set `format_version = 2` got the
  reader's "update bmlib" for its own file. Rust's error fields are private
  (`path()`, `reason()`, `detail()`; `Display` is the message), so no error
  can say one thing in its message and another in its fields.

## quality — a registry ID is refused by what runs on past it, not at a word boundary (#860)

The issue asked for `\b` on both sides of each pattern. PR #866 first did
that, and its review measured it and took it out. Argued inline at
`_cut_from_longer` in `bmlib/quality/registry_ids.py` (`cut_from_longer` in
Rust). Every case named below is in `tests/fixtures/registry_ids.json`, which
both languages replay.

- **What ships.** A match is refused when the same kind of ASCII character
  runs on past it: a digit directly before its first digit or after its last
  (`NCT123456789`, `12004-000123-12-00`), or a letter directly after its last
  letter (`osf.io/prepr` of `osf.io/preprints`). Cases
  `inside_a_longer_number` and `a_longer_osf_path`.
- **Do not add a word boundary.** Measured over the canonical text of the
  97,909 articles of PMC's `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`:
  `main` found 32,115 matches in 8,986 articles, and an ASCII word boundary
  on both sides lost 964 of them in 331 articles and gained none. This rule
  keeps 632 of the 964 (544 `NCT`, 49 OSF, 24 `ACTRN`, 15 others): an ID
  welded to a word or to the next ID by a `<break/>` (#868) or a lost space
  (`RecruitingNCT04248998`, `NCT03785964NCT04871282`), ANZCTR's `p` for a
  prospective registration (`ACTRN12620000034932p`), an OSF preprint DOI's
  `_v1`. Of the other 332, 188 are PROSPERO numbers now read in full and 144
  are refused by this rule too. On the served Europe PMC bundle
  `PMC10030002_PMC10040000` (8,118 articles) the boundary lost 40 of 2,303
  matches, this rule 6. Case `a_letter_against_an_id_does_not_hide_it`.
- **A letter before an ID's first letter is no reason, a letter after its
  last letter is.** The first is a lost space nearly wherever it was found
  (one DOI suffix, `SIRA.INTR0104`, still reads as `NTR0104`, as on `main`).
  The second can only happen to the OSF pattern (every other one ends in a
  digit, or takes the letters itself), and there it is a site path: all 39
  such matches in the package (`osf.io/preprints/…`, `osf.io/registries`).
- **The cost is the digit rule's, and the issue asks for it.** Of the 103
  package matches refused for a digit directly after, 45 are one article's
  `ENCT00000457686` identifiers, 3 are PROSPERO numbers longer than 12
  digits and 1 is a run of binary digits. The other 54 are real IDs with a
  reference number printed as a superscript behind them (`NCT01626495` and
  note 57 read `NCT0162649557`) or a mistyped digit. Nothing in the text
  tells those from a longer number. The other 41 refusals are the 39 OSF
  paths and 2 runs of dates read as an EU CT number.
- **The checks are ASCII.** An ID set against CJK text or a superscript
  marker (`NCT12345678¹`) is found, and the two languages have no Unicode
  class to disagree on. Case `non_ascii_neighbours_do_not_hide_an_id`. The
  patterns' own `\d` is still Unicode in both.
- **PROSPERO takes 11 or 12 digits**, since it has issued 12 since 2025
  (`CRD420251058284`): 188 package matches are read in full where the
  11-digit pattern gave a false ID. **ChiCTR's class is ASCII and ends at a
  letter or digit**: `\w` took the CJK word after an ID and a trailing
  hyphen, and differs between Python and Rust (`¹`). Cases
  `prospero_twelve_digits` and `chictr_ends_at_an_ascii_letter_or_digit`.
- **Left open.** One OSF case is unpinned: five characters ending in a
  letter and followed by a digit are still an ID. #867 and #869 are settled
  in the next section.

## quality — IRCT, jRCT, and a registry ID printed with a space (#908)

The maintainer's choice on 2026-12-17. The cases named are in
`tests/fixtures/registry_ids.json`; the figures are distinct IDs per article
over the canonical text of the 97,909 articles of PMC's
`oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`: 24,404 on `main`, 24,778
now, in 282 articles, of which 202 had no ID before. No ID found on `main`
is lost, and no article failed to parse.

- **IRCT and jRCT are found** (97 and 70 IDs, in 77 and 56 articles), and
  **JPRN takes its registries' own prefixes** (11 IDs in 3 articles:
  `JPRN-jRCT…`, `JPRN-jRCTs…`, `JPRN-JapicCTI-…`). The shapes are the ones
  the corpus prints: `IRCT` with 12 to 14 digits, `N` and a number; `jRCT`
  with 10 digits, or `s`, `a`, `b` or `c` and 9. Both are case-sensitive, as
  `NCT` is. Cases `irct`, `jrct`, `jprn_registries`.
- **A `JPRN-` prefix is not folded away**: `JPRN-jRCT2031200001` and
  `jRCT2031200001` are two IDs, as `JPRN-UMIN000012345` and `UMIN000012345`
  already were. Not asked for; a paper printing both is listed twice.
- **`NCT` is found with one white space before the number** (113 IDs in 74
  articles; a sample of 14 read by hand were all registrations). The ID is
  the text as printed (`NCT 05167019`) and equal to `NCT05167019`. Only
  white space: punctuation (`NCT# 03393013`) is left to `quote_holds_id`.
  Two spaces, and a space inside the number, are not read. Case
  `nct_then_a_space`.
- **Nine more registries take the same white space.** The figures came
  after the `NCT` choice, and the maintainer accepted the nine on
  2026-12-18. PROSPERO's `CRD` (30 IDs), ISRCTN (22), UMIN (14), ACTRN (6),
  DRKS (5), PACTR (4), KCT (1), IRCT (1) and TCTR (0): 83 IDs, each read by
  hand, all registrations. The rule is a registry whose ID is letters and
  then a set count of digits. ChiCTR (its pattern takes any letters), NTR
  (four digits or more), INPLASY and jRCT are left out; a model naming one
  with a space is still accepted by `is_registry_id`. Case
  `a_space_after_the_registry_letters`.
- **`is_registry_id` closes up one white space between a letter and a
  digit, not all white space.** A model is asked to name an ID as printed,
  so `NCT 05167019` and `ISRCTN 12345678` are accepted. Removing every white
  space would accept `ChiCTR is good`, since ChiCTR's pattern takes letters,
  and `NCT 0516 7019`. Case `a_space_between_the_letters_and_the_digits`.
  `refused_not_folded` (`transparency_replies.json`) now refuses
  `NCT0123 4567`, which still normalises to the accepted ID beside it.
- #871 (an EU CT number without its last two digits) is not answered here;
  it is settled in the next section.

## quality — an EU CT number is one ID with and without its fourth group (#871)

The maintainer's call on 2026-12-18. The cases named are in
`tests/fixtures/registry_ids.json`.

- **IDs are compared without an EU CT number's fourth group.** EMA's CTIS
  sponsor handbook (EMA/186412/2021, version 6.5.1 of 14 December 2026,
  §2.7.2, read in full this time) says a resubmitted application "will
  maintain the same EU CT number, apart from the last two digits which will
  correspond to the number of times the application has been resubmitted
  (e.g.: from 2025-123456-12-00 to 2025-123456-12-01)". So
  `2023-507370-41`, `-41-00` and `-41-01` name one trial. `_normalise`
  (Rust's `normalise`) drops the group; `find_registry_ids` reports the
  first span, as printed there, so which spelling is reported follows the
  text's order (cases `eu_ct_number_without_its_counter_first`,
  `eu_ct_number_with_its_counter_first`, `eu_ct_number_resubmitted`). A
  model naming `2023-507370-41` or `-41-01` for the text's `-41-00` no
  longer has the text's ID listed as unnamed (cases
  `eu_ct_number_named_without_its_counter`,
  `eu_ct_number_named_with_another_counter`), and the reply reader folds the
  two (`folded_prefix_words`, `transparency_replies.json`).
- **Every four-group number is folded, not only one whose second group
  starts with 5.** A legacy EudraCT number has three groups (year, sequence,
  check digits), so a fourth group exists only in the EU CT format, and the
  handbook's own example (`2025-123456-12`) does not start with 5. Case
  `eudract` is re-pinned: `2004-000123-12` and `2004-000123-12-00` are one ID.
- ~~**`quote_holds_id` still asks for the fourth group.**~~ Reversed the same
  day (section *quality — words in scripts without spaces, and an EU CT quote
  without its fourth group*): a quote holds an EU CT number with or without
  its fourth group, as the IDs are compared.
- **Measured**: of the 97,909 articles of PMC's
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`, 17 hold a four-group
  number in their XML (ASCII hyphens; a typographic hyphen is not searched
  for by either rule); in their canonical text `find_registry_ids` gives the
  same 39 IDs before and after, so no article prints one number in two
  forms. The change shows where a model names a number in another form than
  the text prints, which the corpus cannot count.
- **Left open** (#926): `EU CT number 2023-507370-41` is still not found in
  running text (case `eu_ct_word_not_read` pins that): the three-group form is
  searched for only under the EudraCT word, and an `EU CT` word pattern would
  be new. Since taken in *quality — an EU CT word, typographic dashes, and
  Han at a quote's edge*; the case is now `eu_ct_word_read`.

## quality — three printed forms of a registry ID (#867, #869)

Each choice below reads as a missed simplification. The cases named are in
`tests/fixtures/registry_ids.json`; the figures are distinct IDs per article
over the canonical text of the 97,909 articles of PMC's
`oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26` (23,865 on `main`, 24,411
now, no article failing to parse).

- **Two EudraCT patterns, not one with an optional `-\d{2}` tail.** The
  second reads an EU CT number printed under the EudraCT word (3 articles;
  the issue had found none in the served bundle). With an optional tail,
  `EudraCT 2004-000123-12-001` matches up to `-00`, #860's digit rule refuses
  that, and nothing is found; as two patterns the longer is refused and the
  shorter stands, as on `main`. Case
  `eudract_before_a_tail_that_is_no_eu_ct_number`. The overlap rule (the
  earlier match, then the longer) is unchanged. The second pattern takes the
  first one's connectors: case `eu_ct_number_connectors`, which holds the
  three forms the package prints.
- **OSF's pattern spells out `[Oo][Ss][Ff]`, with no `(?i)`.** Under a
  case-insensitive flag Python reads `ı` (U+0131) and `İ` (U+0130) as `i`
  and Rust does not, and both read `ſ` and the Kelvin sign as `s` and `k`.
  Case `osf_letters_are_ascii`. 578 IDs in capitals are found, 558 under
  `10.17605/`; 11 sit under a preprint server's DOI prefix, and the pattern
  cannot tell a preprint from a registration in either case. 32 of the 578
  are an ID the same article also prints in lower case, so the count of
  distinct IDs rises by 546; each of the 3 EU CT numbers stands where a
  EudraCT number stood.
- **ANZCTR's `p` is accepted only when a whole string is judged**, and
  dropped when IDs are compared. A `p?` on the searched pattern would refuse
  `ACTRN…p` followed by a letter (a lost space), which is found today. A
  second searched pattern would still find it, but would report one ID with
  its `p` before a full stop and without it before a letter. The pattern is
  case-sensitive, as `ACTRN` is. The comparison is not, as for every ID, so
  a named `actrn…P` equals the text's ID though `is_registry_id` refuses it:
  case `a_named_id_is_compared_without_case`. Only ANZCTR drops a trailing
  `P`, and only one: cases `only_anzctr_drops_a_p` and
  `anzctr_named_with_another_tail`.
- **`\x1c-\x1f` stands beside each `\s`.** Python's `\s` and `str.split`
  hold U+001C to U+001F and Rust's do not, so the shared pattern names them
  and Rust's `normalise` uses `is_python_space`. Cases
  `pythons_white_space_in_both_languages` and
  `all_four_of_pythons_extra_spaces`.
- **Left open.** #871: an EU CT number's last two digits count the
  resubmissions of one trial, and an ID with and without them is two IDs
  here (case `eudract`, since the module was written). So a model naming
  `2023-507370-41` for a text's `EudraCT 2023-507370-41-00` has the text's
  ID listed as unnamed. Before #867 that happened to a model naming the
  number as printed. Two readings are unpinned, and no paper is known to
  print either: an upper-case OSF match takes the five letters of a
  registry word set against it (`osf.io/ACTRN12620000034932` reads
  `osf.io/ACTRN`), and a skip span over only an EU CT number's last group
  drops the whole ID.
- **The reply reader folds an ID named twice** (#872): an accepted ID
  equal to an earlier one by `normalise` is added to it, the first
  spelling kept with both quote lists (each span once). The reader folds
  rather than exporting the normal form, so an app keyed on
  `RegistryId.id` needs no rule of its own. Refused IDs are kept as given,
  each.
  Cases `folded_ids`, `folded_results`, `folded_prefix_words` and
  `refused_not_folded` (`tests/fixtures/transparency_replies.json`).
- **An ID its quotes do not print is kept, and said to be unverified**
  (#876, the maintainer's call of 2026-12-15): a model may name
  `ACTRN12620000034999p` and quote a real sentence that prints
  `ACTRN12620000034932`. `RegistryId.id_in_quotes` asks whether a located
  quote, as the paper words it, prints the ID. It is derived, not a field
  of the reply: a stored reply needs no migration and is judged too.
  - `quote_holds_id` compares letters and digits only, whatever stands
    between them. In the 8,118 served articles of
    `PMC10030002_PMC10040000.xml.gz`, of about 1,590 IDs with a registry
    word 24 stand a space after it (`NCT 05167019`) and 6 punctuation
    (`NCT# 03393013`, `ISRCTN; 27286448`), and 1 of 14 EudraCT numbers has
    typographic hyphens: a search for the ID as named would call each
    unverified. Every one of the 2,383 IDs `registry_ids` finds there is
    held by its surroundings, and none is with its last digit changed.
  - An EU CT number without its last two digits is held by a quote that
    prints them, since the quote does print what was named; the other way
    round is not. Whether the two are one ID stays #871 (since settled:
    one ID, and a quote must still print the fourth group).
  - A refused ID passed as `named` to `registry_ids_found` still hides the
    text's: no caller passes one, so the docstring says not to.

## quality — the agents that cannot say a digest is partial refuse it (#906)

The maintainer's choice on 2026-12-17. Both points read as an inconsistency.

- **The RoB 2, design, outcome and transparency agents refuse a `PARTIAL`
  digest; PICO keeps one.** A PICO result carries `condensation_status` and a
  note, so a reader sees that part of the paper was not read. The four agents'
  results say only `condensed`, so a RoB 2 judgement made from a digest that
  lost a batch read as one made from the whole paper. `_condense_once` (Rust's
  `condense_once`) asks the run to end at its first failed batch
  (`continue_on_error=False`), so the loss is reported as the request that
  failed, with `retryable` and `status`. A digest that still comes back
  `PARTIAL` (a caller's own condenser, or items skipped) is refused as
  `CONDENSATION_FAILED`. A failure is not kept in a `Rob2Digests`, so a retry
  of the step condenses again; before, the partial digest was kept and a retry
  sent no request. Do not add a status field to the four results instead: the
  appraisal file and the evidence weight would each need a rule for it.
- **`TRUNCATED` is not refused here, though PRISMA refuses it.** A truncated
  run stopped at the recursion ceiling with every batch read, and
  `condense_text` already refuses a digest over the budget, so one that fits
  lost no text. `Prisma2020Agent` refuses any status but `COMPLETED`, a rule
  of its own design and older than this one. It is not widened to the other
  agents, and not narrowed.
- Tests: `tests/test_rob2_agent.py::TestTheAgent::test_a_digest_that_lost_a_batch_is_refused_and_not_kept`
  and `test_a_batch_the_provider_refuses_fails_the_domain_as_its_request`,
  `test_a_digest_that_lost_a_batch_is_refused` in `test_design_agent.py`,
  `test_outcome_agent.py` and `test_transparency_agent.py`; Rust's
  `a_digest_that_lost_a_batch_is_refused_and_the_run_told_to_end_at_it`
  (`full_text_agent.rs`) and `a_digest_that_lost_a_batch_is_refused_and_not_kept`
  (`rob2_agent.rs`).

## quality — one bad PRISMA judgement, and a quote too short to back a claim (#910)

The maintainer's choices on 2026-12-18, both found by the pre-release review
of 2026-12-17.

- **An item whose judgement is not one of the five strings is `missing`, not
  the whole part unreadable.** `read_part_reply` raised for one item's
  `"partially_reported"` or `"Reported"`, so ten good answers were lost with
  it, and the re-ask sent the identical request. The item is now listed in
  `missing`, as one the reply left out is, and logged at WARNING with the
  value. Do not fold case or near-misses into a judgement instead: a
  judgement is the model's word, shown beside the paper's span, and a
  guessed one would be bmlib's. Tests:
  `tests/test_prisma2020_models.py::test_an_unknown_judgement_costs_its_item_only`
  and Rust's `an_unknown_judgement_costs_its_item_only`.
- **A quote must hold two word tokens, or be one ID, to back a claim.**
  `"quotes": ["."]` was found in any paper, so any claim was shown backed.
  `verify_quotes` (Rust's twin) lists a shorter quote under
  `quotes_not_found`, unsearched, with an INFO log naming the reason. A word
  token was a maximal run of Unicode letters and numbers (Python's `\w`
  without the underscore, Rust's `[\p{L}\p{N}]+`), and still is outside the
  scripts written without spaces; one token mixing letters (`L`) and decimal
  digits (`Nd`) is an ID and enough alone. The floor is a floor, not a measure
  of evidence: `"the results"` passes it. It is placed in `verify_quotes` so
  every agent gets it at once; it is not a `PassageContradiction`, which says
  the paper refutes a quote, and not `quotes_dropped`, a count that would lose
  the quote's text. Measured on StudyAnalyzer's own stored runs (79 PICO and
  177 RoB 2/design/outcome citations, real model quotes): none falls under the
  floor; the shortest RoB 2 quote holds three words. A script written without
  spaces was one token per run, so a Chinese or Japanese quote read as too
  short; the next section gives such scripts a word per character. Neither
  change moves a prompt version: the prompts are unchanged, and only how a
  reply is read moved. Tests: the `floor_cases` and the verify case
  `too-short-quotes-are-not-searched` of `tests/fixtures/quote_pieces.json`,
  read by both languages.

## quality — words in scripts without spaces, and an EU CT quote without its fourth group (#910, #871)

The maintainer's calls on 2026-12-18, on the two points the #910 and #871
PRs left to sign off.

- **In a script written without spaces, each character is a word.** Han, the
  Japanese kana, Thai, Lao, Khmer and Myanmar (`UNSPACED_SCRIPT_RANGES` in
  `bmlib.fulltext.canonical`, twelve inclusive code point ranges, the same in
  Rust) put no space between words, so a run-based count read a Chinese
  sentence as one word. Three rules count that way now: `quote_is_too_short`
  (a letter or number of such a script is a token on its own, so `"研究"` passes
  the floor and `"研"` does not), `count_words` (`"研究ACE2"` is three words;
  `assess_full_text`'s `body_words`) and the ellipsis rule of `verify_quotes`,
  whose pieces are now counted by `count_words` in both languages. Before,
  they were split at Python's white space, which includes U+001C–U+001F, so a
  piece holding one of those counts differently now: one word fewer where it
  joins two words, one more where it stands alone. Han is split per character
  as Unicode's default word boundaries (UAX #29) split it. Above the BMP the
  floor counts a character of the ranges by its range alone, since every
  character assigned there is a Han letter: Python 3.11's tables (Unicode 14)
  lack Extensions H and I, which Rust's regex (Unicode 16) holds. The BMP
  ranges' letters and numbers are the same from Unicode 14 to 16 (measured on
  Python 3.11 to 3.14 in PR #933's review). **Shortcut**: a word of kana,
  Thai, Lao, Khmer or Myanmar spans several characters, so their counts run
  high, and `count_words` also counts each combining mark and each punctuation
  mark in the ranges (`"ที่"` is three words), where the floor counts letters
  and numbers only (`"ที่"` is one token, too short). A dictionary segmenter
  (ICU) would count them right, once a paper in those scripts is measured.
  Hangul is written with spaces and is not in the list; Extension J (Unicode
  17) is outside the ranges. Three neighbours are left open: the PDF metadata
  title's three-word junk rule counts by white space (#931, a converter
  change, `pdf-8`); the heading table that `assess_full_text` needs is English
  only, so a paper headed in another language is not full text whatever its
  length (#932); and `find_passage` reads a run of Han as one word at an exact
  match's edges, so a quoted phrase inside a Chinese sentence is not found
  unless punctuation bounds it (#935; since taken in *quality — an EU CT
  word, typographic dashes, and Han at a quote's edge*).
- **A quote holds an EU CT number with or without its fourth group.**
  `quote_holds_id` compares the ID by `_normalise`, as `find_registry_ids` and
  `registry_ids_found` do (#871), not by `_bare`: a quote printing
  `2023-507370-41` or `2023-507370-41-01` holds `2023-507370-41-00`, the same
  application. A quote that runs the number into more digits
  (`2023-507370-4100`) does not hold it, which is new for the four-group ID
  (`_bare` dropped the hyphen and read it as the ID), and one printing another
  third group (`-42`) still does not. Quotes
  `eu_ct_number_printed_without_its_tail` and
  `eu_ct_number_with_another_counter` are re-pinned to `true`; three new
  quotes pin the refusals.
- **Tests**: `unspaced_script_ranges`, eleven `floor_cases` and the verify
  cases `unspaced-script-pieces`, `unspaced-script-short-piece` (a
  two-character Han piece is under the ellipsis floor) and
  `python-whitespace-piece-floor` in `tests/fixtures/quote_pieces.json`; case
  `unspaced-script-words` in `tests/fixtures/full_text_assessment.json`; the
  quotes above in `tests/fixtures/registry_ids.json`; every range's ends
  counted by `test_each_character_of_an_unspaced_script_is_a_word` and its
  Rust twin.

## quality — an EU CT word, typographic dashes, and Han at a quote's edge (#926, #927, #935)

The maintainer's calls on 2026-12-19, taken from the rules the session
proposed; none was measured on a corpus first (the maintainer's call: the
issues asked for a measurement).

- **An EU CT number under its own word** (#926). Two patterns,
  `(?:EU[\s\x1c-\x1f-]?CT|CTIS)` and EudraCT's connectors before the
  three-group number, and the same with the fourth group: a pair, not an
  optional tail, for EudraCT's reason (`EU CT 2023-507370-41-001` gives the
  three-group match, case `eu_ct_word_before_a_tail_that_is_no_counter`).
  The words are `EU CT`, `EU-CT`, `EUCT` and `CTIS`, upper case only.
  `EUCTR2004-000123-12-GB`, the EU Clinical Trials Register's form, is not
  read (`R` is no connector); it would be a pattern of its own. `_PREFIX`
  drops the word, so `EU CT 2023-507370-41` and the bare number are one ID
  (case `eu_ct_word_named_bare`). A bare three-group number in running text
  is still not searched for.
- **A typographic dash reads as `-`** (#927). `DASHES` (U+2010 to U+2015,
  U+2212, U+FE63, U+FF0D) are folded before any pattern is tried, not added
  to each pattern's class: one place, and every pattern that spells `-`
  takes them. Folding is one code point for one, so offsets stand. The found
  ID's `id` reads with `-` (the folded form), which is what `_bare` compares
  anyway; the source's own characters are at the offsets. `is_registry_id`
  and `_bare` fold too, so a model naming `EudraCT 2004–000123–12` is
  accepted and is the text's ID. `quote_holds_id` already compared the
  quote's letters and digits only; the ID's dashes pass its
  `is_registry_id` check by the same fold. U+00AD, the soft hyphen, is not a
  dash here (an `is_id` entry of case `typographic_dashes` pins its
  refusal), nor are U+2E3A/B and U+FE58 (not in the proposal; unmeasured).
- **ChiCTR's pattern is narrowed with the fold** (PR #938's review; the
  maintainer's call of 2026-12-19). `ChiCTR[A-Za-z0-9_-]*[A-Za-z0-9]` let any
  `-` continue an ID, so once en and em dashes read as `-`,
  `ChiCTR2000029308—the` gave `ChiCTR2000029308-the` and an en-dash range of
  two IDs gave one (an ASCII hyphen did so on `main` already). Now
  `ChiCTR(?:-[A-Za-z]{2,5})?-?[0-9][A-Za-z0-9]*`: one letter group, then the
  number, then letters and digits with no dash. Measured over the canonical
  text of the 422 articles of `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`
  whose bytes print `chictr` in any case: the IDs printed are `ChiCTR` and 9
  or 10 digits, or `ChiCTR-` and a group of 3 or 4 capitals (`IOR`, `TRC`,
  `TNRC` …) and 8 or 9 digits. Against the PR's previous head, one ID moves
  in one article, the false `ChiCTR-ID` (from `ChiCTR-ID: ChiCTR2100053…`),
  and no other registry's ID moves; against `main`, the fold's 9 dashed
  ChiCTR IDs in 8 articles are kept. No article in it prints a dash running
  into a word after an ID, so the case is pinned by
  `chictr_stops_at_a_dash_before_a_word`, not by the corpus. A comma inside
  the number (`ChiCTR-ROC-17,012,944`) is read as `ChiCTR-ROC-17`, as
  before.
- **Han at an exact match's edge** (#935). `_cuts` (Rust's `cuts`) lets an
  edge stand between two word characters when either is of a script written
  without spaces (`is_unspaced_script`). The proposal was "both"; "either"
  was taken while building, because `12周的疼痛` inside `第12周的疼痛`
  starts between Han and a digit, a boundary for UAX #29 too (each Han
  character is a word), and "both" would have refused it. A Latin word or a
  number still cannot be cut beside Han (`CE2受体` in `研究ACE2受体`; `2周`
  in `12周`), since its own other side is a spaced-script pair.
  **Shortcut**, the one `count_words` takes: a word of kana, Thai, Lao,
  Khmer or Myanmar spans several characters, so a match may start or end
  inside one (case `thai-edge-inside-a-word-shortcut` pins it). A segmenter
  (ICU) would close that once such papers are measured. The fuzzy search's
  windows are cut there too since #946.
- **Tests**: the cases above in `tests/fixtures/registry_ids.json` (and its
  new `dashes` key, asserted in both languages) and six cases in
  `tests/fixtures/passage_match.json`, hand-written.

## quality — a re-check whose digest is empty reads `not_reported` (#909)

The maintainer's call on 2026-12-18, of two options: read it as
`not_reported`, or give it an error kind of its own for an app to word.

- **Why `not_reported` and not an error.** A re-check is asked only after the
  whole-paper question read a condensed paper's statement `not_reported`, to
  see whether the statement is really absent. The condense prompt keeps only
  what bears on the statement and says nothing of what is absent, so an empty
  digest of a run that read every batch is that answer. An error kind would
  have left every app to turn it back into `not_reported`.
- **Only a run that lost nothing.** `condense_text` raises `EmptyDigestError`
  (and so, for a caller's own condenser, does `_FullTextAgent._condense`,
  #922; Rust: `CondenseRefusal.empty`) with the run's status; the agent reads it
  only when the status is not `PARTIAL`, and a `FAILED` run is refused before
  the digest is looked at. `TRUNCATED` counts as lost nothing, as in #906's
  entry. A stop set during the condensation still wins.
- **Only `recheck`.** `assess` asks all five statements, and a paper that
  bears on none of them is more likely a condensation gone wrong than a paper
  with no front or end matter, so it still refuses the empty digest as
  `CONDENSATION_FAILED`. So do the design, outcome and RoB 2 agents.
- **No question is sent.** A prompt over an empty paper is judged as no paper
  (the reason `condense_text` refuses one), so the reply is built, not asked:
  each asked statement `not_reported`, no quote, `EMPTY_DIGEST_EXPLANATION`,
  read through `read_transparency_reply` like a model's reply, with
  `condensed_from_chars` set. `registration` reads `not_reported`, not
  `not_applicable`, as the whole-paper question already read it.
- Tests: `test_a_recheck_whose_digest_is_empty_reads_not_reported` and its
  neighbours in `tests/test_transparency_agent.py`, Rust's
  `a_recheck_whose_digest_is_empty_reads_not_reported` and neighbours in
  `transparency_agent.rs`, both held to the fixture case `nothing_found`.

## fulltext — a `<break/>` is white space, unless a word goes on (#868, #874)

One arm in `startElement` (`start_element` in Rust) gives the open buffer a
space and the open table cell a mark that is settled when the table ends.
Pinned by `TestALineBreakIsWhiteSpace`, `TestAWordBrokenAtALineBreakGoesOn`,
Rust's `a_line_break_is_white_space` and
`a_word_broken_at_a_line_break_goes_on`, the shared fixture's
`jats/line-breaks` and the oracle cases `inline/break-868/...` and
`inline/break-874/...`. What reads as an oversight:

- **Where `characters()` sends a space, and nowhere else.** A table cell is
  filled by `characters()` and not from a buffer, and a formula holds its
  text back there. The arm writes to the same two places by the same tests
  (the open buffer; the cell through `_offer_cell_text`, unless a formula is
  open), so the break reaches what the words beside it reach, and inside a
  nested article it reaches nothing.
- **No list of the elements it is legal in.** The Archiving Tag Library of
  JATS 1.1 to 1.4 admits it in 45 elements (`<td>`, `<th>`, the titles, the
  inline formatting elements, `<aff>`, `<corresp>`, `<sig>`) and not
  directly in `<p>`. A deposit that puts one there is read the same way,
  and a rule keyed on the parent would leave those words joined. The other
  side of that: an identifier that held one would gain a space (a PMID
  `123<break/>45` reads `123 45`, where it read `12345`). No identifier,
  year, volume or page moves in any of the three corpora, so that is a
  direction and not a population.
- **A word broken after a hyphen or a slash goes on (#874).** Directly
  after a word's hyphen (`-`, U+2010, U+2011) or slash the break adds
  nothing: `anti-<break/>inflammatory` reads `anti-inflammatory` and
  `Density/<break/>(kg)` reads `Density/(kg)`, as on every release before.
  A space everywhere would add 351,899 spaces to the stored fields of PMC's
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`; the rule leaves out
  3,330 of them in 1,169 articles (832 after a hyphen in 373 articles,
  2,498 after a slash in 843). A hyphen or slash that ends no word (after
  white space, after another of them, or alone in its cell: a dash, a
  bullet, an empty value) keeps the space. Other dashes are no joiner: a
  soft hyphen (U+00AD), an en dash or a minus sign (U+2212) before a break
  keeps the space (`1.2–<break/>3.4` reads `1.2– 3.4`). The archive
  package holds none of the three, literal or as a reference, directly
  before a `<break`, so that is a direction, not a measured population
  (PR #875's pre-merge review).
- **The minus sign on a marker keeps its space, and a cell decides when
  its table ends.** `47 ER+; 25 ER-<break/>42 PR+` must not read `ER-42`. A
  hyphen-minus directly after a word that holds an ASCII letter is a minus
  sign when no word goes on after it (the cell ends, or what follows is not
  a letter or digit: `D+/R-<break/>(n = 151)`), or when the word is printed
  with a `+` somewhere in its table. Both need text the stream has not
  read yet (the `+` stands in a later row in `WRF-<break/>BUN inc+`), so a
  cell is handed a mark (U+0000, which no XML text can hold) and
  `_TableBuilder.build()` settles every mark before anything renders the
  rows. A first cut that looked back along the row only kept 20 of the 41
  spaces listed next.
- **What it keeps, read one by one.** In the archive package 41 spaces are
  kept after a word's hyphen, in 20 articles: 35 are a minus sign on a
  marker (`pN- (n = 244)`, `HIV- (n = 14)`, `PCR+/EIA- N = 98`), one is a
  deletion (`7q- -11q23`), five are not signs (`amygdalas- (2 ml /Kg/d)`, a
  primer, a `tex-math` rendition, `Mi- % Crostrain`, `nT- (n Patients)`).
  In the served bundle `PMC10030002_PMC10040000.xml.gz`, which the rule was
  not designed on, 5 are kept in 3 articles and all five are minus signs
  (`OSI- N=98`, `LGE- IVS 13 mm`, `DR+DKD- (n=1483)`).
- **What it misses.** A marker whose own `+` is nowhere in its table,
  followed by a letter or digit, is joined, as before #868. Reading the
  146 joined archive breaks that have a capital-letter word before the
  hyphen or a `+` near it found three, in two articles
  (`HIV-<break/>n = 14` twice, in a table that prints no `HIV+`, and
  `O111:H-<break/>O121:H19`); the other 686 were not read. `CD4-<break/>CD8+`
  is the same case, and none was seen. Reading the next word's sign instead
  gave one hit in the archive package, a false one
  (`CoupleMDA-<break/>iattn+`).
- **Its costs.** A compound broken after a word the table also prints with
  a `+` gains a space (`ER-<break/>negative` beside an `ER+`); none of the
  41 is one. A hyphen used as a dash at a line's end is joined
  (`MD-<break/>Second ear` reads `MD-Second ear`), and a word hyphenated
  only for the line keeps its hyphen (`Metro-nidazole`), both as before
  #868.
- **A number and a lone Greek letter are no marker**, so `50-<break/>59`
  beside a `50+` stays a range and `β-<break/>(1→3)-glucan` a name. A
  marker may end in a non-ASCII letter (`ERα-`).
- **A letter or digit is read from ranges, not the Unicode tables**
  (`_is_word_char`): ASCII letters and digits, and every other character
  outside U+0080 to U+00BF, U+00D7, U+00F7, U+1680, U+2000 to U+2BFF and
  U+3000 to U+303F. Python's `str.isalnum` and Rust's `is_alphanumeric`
  disagree on some code points and move with the Unicode version; the
  ranges are the same in both whatever they were built with.
- **The table's `+` words are collected once**, and the word before a
  hyphen is read by walking back, not by a regular expression. The pre-PR
  review timed the first shape: 50 s for a table of 4,000 rows with one
  hyphen break a row, and seconds for one long run of letters before a
  hyphen. Both are 0.1 s or less now.
- **Outside a cell the text before the break decides, at once.** A buffer
  has several readers and none of them is the place to settle a mark, so
  there the rule reads only the open buffer and never what follows. Known
  from the review: `<p>anti-<italic><break/>inflammatory</italic></p>`
  keeps the space (the italic's buffer is empty), a table note does not
  see its table's `+`, and a `<fig>` caption inside a cell can read a
  break one way where the cell reads it the other. In the archive package
  the rule changes a value outside a cell in one article.
- **One space, and no normalising beside it.** Measured by diffing against
  `main`, leaf by leaf over every field of the article, the HTML and the
  canonical text: 1,054 of the 8,118 articles of the served bundle move,
  18,909 of the 97,909 of the archive package and 2,202 of the 55,543 in
  the 147 served bundles below `PMC2000000`. Every moved value is the old
  one with U+0020 inserted, none beside white space, at a string's end or
  against a tag in the HTML; no article without a `<break>` moves, none
  fails to parse and the WARNING and ERROR records are the same text. The
  comparator reproduces the issue's own figure (577 served articles with a
  break directly between two ASCII letters or digits).
- **Text the reader never read stays unread.** Of those 577, 5 do not move:
  their breaks stand in a `<corresp>`, a `<sig>` or a short `<alt-title>`,
  whose text reaches no field. In the back-files, 3 more stand in a cell
  outside any `<table-wrap>` (#245's drop).
- **The HTML moves in 3 fewer archive articles than the canonical text**
  (18,884 and 18,887). The three hold their breaks in cells of a row wider
  than the table's first rows, which `html_content` cut until #873 (below).
  The rows and the canonical text kept them.

## fulltext — the blocks of a table cell are parted (#877)

No element's start or end gave a cell white space, so a block that ended inside
it left nothing behind and `<p>64 (8.5)</p><p>67 (9.6)</p>` read
`64 (8.5)67 (9.6)`. `_part_cell_text` acts at the start and the end of every
element in `_CELL_LINE_ELEMENTS`, and the gap it asks for is written before the
cell's next text. Pinned by `TestTheBlocksOfACellAreParted`, Rust's
`the_blocks_of_a_cell_are_parted`, the shared fixture's `jats/cell-blocks` and
the oracle case `inline/cell-blocks-877/...`. What reads as an oversight:

- **A `<p>`'s edge is a `<break/>`, and no other line's is.** Deposits break a
  word over two paragraphs of a cell as they do over two lines, so a
  paragraph's edge takes #874's mark and its rule. Where a paragraph ends in
  a word and a hyphen or slash and the next starts with a letter or digit (43
  boundaries in 16 articles of the served bundle, 301 in 133 of PMC's
  `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`), nearly all that were read
  go on: `leuke-` / `mia`, `0-` / `100,000`, `Trimethoprim/` /
  `Sulfamethoxazole`. All the served ones were read, and in the archive
  package the 49 with a letter before a hyphen and a random sample of the
  rest. The same characters at a `<label>`'s or a `<list-item>`'s edge are a
  list's bullet (`-Fever-Nausea-Vomiting`, 3,250 boundaries in 189 archive
  articles), so there the gap is always a space, and it wins over a
  paragraph's at the same place.
- **A paragraph's edge beside a `<break/>` is one break.** Two marks side by
  side would settle the first as a break that no word follows, so
  `<p>leuke-<break/></p><p>mia</p>` would read `leuke- mia` where it read
  `leuke-mia` before #877 (found by the pre-merge review, in no measured
  article). Two `<break/>`s stay two: an empty line ends the word (#874).
- **What it misses.** A paragraph that ends in a hyphen or slash and breaks
  no word is joined, as before, unless #874's rule reads the hyphen as a dash
  or a marker's minus sign (`R-` / `(n = 151)` is parted): a URL ending in
  `/` before another URL (4 boundaries in 2 archive articles, 3 in 2 served),
  and a trailing dash (`Older Adults who fell-` / `Hospital Admission`). And
  a word broken over two paragraphs gets a space where the deposit has white
  space between them (`<p>leuke-</p>` and `<p>mia</p>` on two lines of the
  file), as before and as after a `<break/>`.
- **The set was read from the Tag Library, not from the corpus.** The text of
  the lists, quotes, verse, speeches, statements, notes and questions that
  the Archiving Tag Library of JATS 1.4 admits in `<td>` and `<th>` stands in
  the members of the set, `<p>` and `<preformat>` among them. The two corpora
  above join text only at `<p>`, `<list-item>`, `<label>`, `<attrib>` and the
  `<list>` and `<disp-quote>` around them; the rest pin a direction. `<list>`,
  `<disp-quote>`, `<fn>` and the other containers of these lines are absent
  because a member's edge stands where theirs does. `<list-item>` is the one
  container in the set, for the firmer gap. `<hr>` holds no text and parts
  what it stands between: one header cell of the served back-files read
  `High exposurea`, a note's marker joined to the word above the rule.
- **`<disp-formula>` is absent** because its rendering carries its own spaces
  (`x $$y$$ z`), and **`<code>`** because JATS deposits it inside a sentence
  as well as on lines of its own.
- **Not parted, and in no article of the archive package**: the lines of an
  `<address>` inside a quote or a paragraph, two `<chem-struct>` side by side,
  and the text on either side of an exhibit or a formula of which nothing
  reaches the cell (a `<table-wrap>`, a `<fig>` or a `<disp-formula>` holding
  only an image).
- **Nothing is parted where the line's text never reaches the cell**: a
  credit's `<p>` inside `<permissions>`, a `<label>` inside a formula, a
  nested article. These are the tests the `<break/>` arm makes.
- **Two lines of the gap's code survive mutation.** Dropping the test for an
  empty cell, or the reset when a cell opens, writes a gap at a cell's start,
  where it is stripped. They stay: the first keeps a mark out of every
  `<td><p>…</p></td>`, the second keeps one cell's state out of the next.
- **What moves**: 475 of 8,118 served, 5,889 of 97,909 archive and 91 of
  55,543 back-file articles, by a diff against `main` over every field, the
  HTML and the canonical text. Every moved value is the old one with white
  space inserted, every one belongs to a table, no article without a member
  of the set in a cell moves, none fails to parse and the WARNING and ERROR
  counts are the same.

## fulltext — the tables of one `<table-wrap>` are panels (#873)

Argued at `_TableBuilder.panels` and `_build_html_table`. Pinned by
`TestEveryTableOfATableWrapIsReadWhole`, Rust's
`every_table_of_a_table_wrap_is_read_whole`, the shared fixture's
`jats/table-panels` and the oracle case `inline/panels-873/...`. What reads as
an oversight:

- **A later panel's header rows are in `body_rows`** (the maintainer's
  decision, 2026-12-16). `header_rows + body_rows` is then every row in the
  document's order, which is what the canonical text prints, and no field is
  added, so no Rust struct literal and no FFI record breaks. A list of panels
  on `JATSTableInfo` would be more exact and was declined for that break.
  `html_content` does mark each panel's header, as `<th>` in a `<table>` of
  its own.
- **`<alternatives>` is not read as alternatives here.** The Tag Library
  means it for substitutable versions of one object. All 86 wraps of the
  archive package `PMC012xxxxxx` that hold several `<table>`s with at least
  one in an `<alternatives>`, and all 3 of the served bundle, hold tables of
  different text. The ones read (the 12 whose tables share most words, 14 more
  articles and the 3 served) hold panels beside the table's image, men and
  women or parts (a) and (b). Keeping one would lose the others' numbers.
- **The width counts text, not cells.** The first header row and the first
  body row count whole, as before; any other row counts up to its last cell
  with text. Publishers give a full-width row any `colspan` that is wide
  enough, and counting its empty cells would print blank columns. An
  over-declared `colspan` *before* a cell with text still prints them, in 5
  archive tables (`PMC12121408` `tab1` is the widest, 43 columns, 13 blank):
  cutting them would cut the cell.
- **A panel without a header is not given the one above.** 53 later panels in
  31 archive articles have none while the first has one. Some are one table
  the publisher split (`PMC12063114`), others have columns of their own, and 45
  of the 53 are as wide as the first, so the width does not tell them apart. A
  missing heading can be looked up above; a wrong one cannot be seen. The other
  way round, a first panel without a header leaves `header_rows` empty though a
  later panel has one (15 tables in 11 archive articles, 5 of them one-row
  colour legends in `PMC12072072`).
- **Only a table's first row can head it without a `<thead>`.** A later row of
  `<th>` cells was moved above the rows before it, in 1 archive article (a
  blank row).
- **A `<table>` inside a cell starts no panel.** No article measured holds
  one. Its rows join the table around it, as before, because a panel opened
  there would leave the rows after it without their header.
- **What moves**: 129 of 8,118 served, 1,491 of 97,909 archive and 97 of 55,543
  back-file articles. The comparator reproduces the issue's own counts (22
  articles and 570 cells served, 201 and 4,949 archive) and a separate count
  over the markup (156 wraps with several `<table>`s in 125 served articles,
  1,953 in 1,466 archive). In every table the rows are the same rows, and the
  HTML holds exactly their cells with text. In 5 archive articles the rows move
  and the canonical text does not: they only change places with blank rows,
  which print nothing.
- **`rowspan` is not this change**: #885, the next section.

## fulltext — a cell that spans rows is repeated in each (#885)

Argued at `_lay_out_rows`. Pinned by `TestARowspanIsRead`, Rust's
`a_rowspan_is_read`, the shared fixture's `jats/table-rowspan` and the oracle
case `inline/rowspan-885/...`. What reads as an oversight:

- **The text is repeated, where a `colspan`'s other columns are empty** (the
  maintainer's decision, 2026-12-17, over an empty cell). A row then reads whole
  on its own, for a model and for a chunk that starts mid-table. The cost is
  that the canonical text prints a word more often than the paper does, so a
  quote of a spanning cell can match in several rows.
- **A blank row stays blank.** A repeated label alone would print a row that
  reports nothing, where the canonical text printed none. A row without cells
  is not printed either, though it counts as one of the rows spanned.
- **A contradicted span is not followed, and counted.** Two shapes: a row whose
  every cell spans two rows above a row that is whole (`PMC10032559` `TAB2`,
  where following it set "Diabetes … 76%" and "Pneumonia … 92%" side by side in
  one row), and a covered cell deposited again as an empty one (`PMC10035427`
  `table-3`). 139 tables in 107 articles of the three corpora.
  The rule asks that the filled row pass the table's edge, and that its own
  cells be exactly as wide as the table or the spans cover every column with
  text (`PMC12084668` Table 2, whose header spans two wider rows of results). A
  row merely wider is filled (`PMC12076221`, a triangular matrix), and so is
  one merely narrower than the table: of nine such archive tables read, the
  spans are right in five, whose rows end in one empty cell too many.
- **The table's width is read off the rows no span covers**, the whole table
  being read first. The widest row *so far* was tried, and refused the spans of
  10 more archive tables, right ones among them: the first header row of
  `PMC12183662`'s declares fewer columns than the table has.
- **An empty cell the table has room for is read as a cell.** `PMC12061706`
  Table 13 prints covered cells again as empty ones under a header with one
  blank column too many, so its rows are shifted one column, as a browser shows
  them. 11 archive articles have rows of this shape, and in the other 10 the
  empty cell is a column of its own: a rule that mended the one would shift them.
- **What moves**: 2,452 of 8,118 served, 33,135 of 97,909 archive and 841 of
  55,543 back-file articles (74,063 tables). None of those tables had rows
  all of one width before, and 73,314 do now. In every row the old cells
  with text stand in their order, no article without a `rowspan` above 1 moves,
  and no field but the tables does. #885 counted 4,653 served tables from the
  markup, those with a cell of text standing left of its column; the 4,892 also
  hold the tables where only a last column was missing.
- **The bounds are far from any deposit.** The largest article repeats 163,000
  characters of the 2,000,000, the largest table is padded with 1,180 cells
  of the 100,000, and none of the 16 million `rowspan`s in the served bundle and
  the archive is malformed, 0 or above 200.

## fulltext — a title in a script without spaces, and headings in other languages (#931, #932)

The maintainer's calls of 2026-12-20: fix #931 though it needs `pdf-8`, and
give #932 the headings of other languages in the segmenter's table (not a
wider list in `assess_full_text` alone), from a survey of real papers.

- **#931's remedy as filed would not have worked.** The issue proposed
  counting the title with `count_words`, but `normalise` keeps only
  `[a-z0-9]+` runs, so a Chinese title was already the empty string before
  any count. Instead each letter or number of a script written without
  spaces is a token of its own in `normalise` (the PICO agent's rule: above
  the BMP the range alone decides), so `looks_like_junk` counts each letter
  or number as a word (as `count_words` does for Han; unlike it, punctuation
  such as `・` is not counted) and corroboration finds it on page 1 by whole
  characters. `UNSPACED_SCRIPT_RANGES` moved to the leaf
  `bmlib.fulltext._scripts`, as `_titles` importing `canonical.assess` would
  be a cycle (the canonical package imports the segmenter, which imports
  `_titles`). **Left as a limit**: anchoring holds only at a run's edge, so a
  `/Title` cut inside a run of Han is accepted (a `shortcut:` note and a
  test); Greek, Cyrillic and Hangul titles still normalise to nothing, as the
  Rust port's note on its token pattern already chose (until #940, the
  section after this one). Nothing was measured: the
  title corpus (`tests/data/pdf_metadata_titles.json`) holds no CJK row.
- **#932: the survey.** `scripts/measure_heading_languages.py` over the 13
  `oa_comm_xml` baseline packages of 2025-06-26: 16,207 articles whose
  `<article>` has an `xml:lang` other than `en` (de 4,295, fr 4,239, zh 3,574,
  pt 2,160, es 1,401, ru 335, ko 68, nl 45, pl 40, it 20, ja 12, and 18 in seven
  others), and their top-level `<sec>` and `<ref-list>` titles. A member is a
  heading of one of the table's types that at least 2 of those articles print
  (with the segmenter's numbering and punctuation stripped from the script's
  output by hand; the script itself only lowercases and collapses white space);
  the most printed are `literatur` 3,976, `fazit für die praxis` 1,834,
  `références` 2,621, `résultats` 1,482, `讨论` 1,593, `结果` 1,490,
  `referências` 2,042 and `заключение` 299. Japanese's 12 papers are too few to
  count, so the IMRaD headings they print (はじめに, 緒言, 序論, 方法, 結果,
  考察, 結論, おわりに, 参考文献) are members whole. Korean is absent: its PMC
  papers head their sections in English (61 of 68). Unaccented spellings printed
  by 2 or more (`methodes`, `metodo`, `discussao`) are members too.
  `zusammenfassung und ausblick` (24) is a conclusion, as the member
  `fazit und ausblick` is; plain `zusammenfassung` stays an abstract, as
  `summary` is in English: in the survey it heads a closing summary (66, in JATS
  the abstract is not a body section), but in a German PDF it heads the abstract
  on page 1, and the table serves the PDF. 112 patterns in all.
- **Not members**: case-report headings (`Anamnese`, `Patient et
  observation` 1,494, `病例资料`, `Relato de caso`), which have no type in
  the table and fail the IMRaD check in English too; `展望`, `Ausblick`
  (outlook); `临床资料` (clinical data: a methods section in a study, the case
  in a report).
- **What it moves.** `assess_full_text`'s heading rule (*Methods* and *Results*
  or *Discussion*) holds for 7,062 of the 16,207 articles, against 113 before,
  and no article that held it loses it. Over the 97,431 English-tagged articles
  of `PMC012xxxxxx` (599,991 headings), 5 headings move, 18 times in all, each a
  non-English heading in an `en`-tagged paper (`referências` 14, `références`,
  `discusión`, `método`, `introdução`); no English heading moves. The canonical
  JATS, Markdown, plain-text and HTML texts carry no section type (only the PDF
  converter reads the table), so #932 bumps `pdf-` alone, not every converter as
  the issue expected; the verdict of `assess_full_text` moves for every format.
- **NFC before matching.** `match_section_type` normalises the heading to NFC,
  so an accent that arrives decomposed meets the table's composed `é`. A
  trailing full-width colon is dropped like `:` (`参考文献：`, 11 articles);
  the other full-width marks were not seen, so they are not.
- **Rust reads a heading as Python does** (found in review, older than
  #932). Python's `\b` counts a number of category No (`①`, `¹`) as a word
  character and a combining mark as not, the reverse of `regex`'s Unicode
  `\b`, and its case-insensitive match equates `ı` with `i`. Rust's partial
  pass now tests for a non-word neighbour explicitly (every pattern starts
  and ends with a letter, so that is `\b` exactly), and folds `ı` to `i`; the
  oracle pins `①方法`, `Résultats¹`, `Methods¹`, `ıntroduction` and a
  combining mark. Python's reading stands: a footnote mark glued to a
  heading hides it from the partial pass in both.
- **No CJK default title is refused on an image-only page.** `新建文档`
  ("New Document") is accepted there, as an English default title with
  three words is: `looks_like_junk`'s members are earned from the title
  corpus, which holds no CJK row (pinned by a test).
- **The partial pass and Han.** No `\b` falls inside a run of Han, so the
  word-bounded search never finds `方法` in `研究方法论`, and compound
  headings (`结果与讨论`, `讨论及文献复习`, `总结与展望`) are members of their
  own. Roman numbering is not stripped, so `ii. 方法` is found at 0.7.

## fulltext — a PDF title in Cyrillic, Greek or Korean (#940)

The maintainer's call of 2026-12-22: these titles are read, in both
languages, with a `pdf-` bump (`pdf-9`); the method was left open.

- **Not every Unicode letter, as the issue suggested, and not every Greek
  letter.** The first cut let a token hold any letter of the three scripts.
  Over the title corpus (`tests/data/pdf_metadata_titles.json`, 325 rows)
  that refused five rows accepted today, four of them `match` rows: in
  PMC12786485, PMC12787331 and PMC12838782 the `/Title` dropped the Greek
  letter the page prints (`-Thalassemia` for `β-Thalassemia`), and in
  10.1101/2024.08.08.607175 and 10.64898/2026.08.17.745327 the page prints
  `α` from a symbol font, as U+F061. They match only while the letter is a
  separator on both sides. All 78 Greek runs in the corpus (3 in titles, 75
  on pages) are one letter long. So **a Greek letter is a word character
  only three or more together** (`_GREEK_WORD_MIN_LETTERS`), and with that
  no row's verdict, title or junk reading moves. The corpus constrains the
  bound only to be more than 1; 3 rather than 2 is argued from `γδ` and `αβ`
  (T cells), not measured. The price is a Greek word of one or two letters
  (`η`, `με`, `το`), dropped from both sides alike: do not "fix" that by
  lowering the bound without re-running the corpus.
- **Only the three scripts.** `ø`, `ß`, Arabic, Hebrew and Devanagari still
  separate (pinned by `test_other_scripts_still_separate`). Widening to
  `[^\W_]+` would have moved every title with a letter NFKD does not fold,
  and the two languages' Unicode tables would have had to agree everywhere;
  over three blocks they are compared code point by code point
  (`normalise/table-*` in `rust/oracle/titles_cases.json`, identical under
  Python 3.11, 3.12 and 3.13 and in Rust).
- **Hangul is compared as jamo.** NFKD spells a syllable as its conjoining
  jamo, so the token class is the jamo block alone and a PDF that stores
  jamo matches one that stores syllables. The normalised form is not meant
  to be shown.
- **A final sigma is a sigma.** Rust lowercases by character and has no
  word end; Python's `str.lower()` applies the final-sigma rule. Folding `ς`
  to `σ` makes the two agree and makes a title set in capitals match.
- **Two characters are read as the one a PDF means by them**, each from a
  real page: U+2206 INCREMENT for `Δ` (the Adobe Glyph List's name for the
  glyph `Delta`; doi:10.56883/aijmt.2011.511) and U+318D HANGUL LETTER ARAEA
  as a separator (Korean typesetting's interpunct, where the record has
  U+00B7; doi:10.56786/phwr.2022.15.43.2734). An araea that is a vowel of a
  Middle Korean word is thereby a separator too; no such title was seen.
- **Rust's `is_combining_mark` follows Python.** It named four blocks; a
  Cyrillic titlo (U+0483) lies in none, so the word around it split in Rust
  alone. It now asks for a canonical combining class, as
  `unicodedata.combining` does, which also stops an enclosing circle
  (U+20DD, class 0) from joining two words in Rust alone.
- **What was measured, and what was not.** 54 open-access PDFs found through
  Crossref on 2026-12-22 (12 Russian, 12 Ukrainian, 12 Bulgarian, 6 Greek, 12
  Korean; a Greek publisher's site refused the downloads, hence 6). On the
  46 whose page 1 has text, the record's title is found on page 1 in 40
  (none on `main`); the other six print a cover (2) or an English title
  first (3), or the record title carries `&amp;` (1). **Only 2 of the 54
  carry a `/Title` in their own script** (40 are empty, 12 hold a file name,
  a job name or an English title): one real Greek title, now accepted, and
  one word-processor file name in Hangul on an image-only page, now accepted
  unchecked, as an ASCII file name of three words already is. So the tests
  use real record titles against real pages, and the corpus still holds no
  row in these scripts: the acceptance rate of real `/Title` values there is
  not measured (#944: the sampler labels such a row since PR #992, but has no
  population to draw one from).
- **Left as a limit**: a Cyrillic letter typed for a Latin one inside an
  English word (`Аmygdala`, 3 of 97,904 titles in `PMC012xxxxxx`) now joins
  its word instead of splitting it; both sides read it alike.
- **Left as a limit: a Korean title wrapped inside a word is refused.**
  Korean typesetting breaks a line between any two syllables, with no hyphen
  to say so, and a line break always separates two tokens (`비\n교` is not
  `비교`). None of the 54 PDFs was refused for it, so the rule is not widened
  for it (a `shortcut:` note at the containment test, both languages).
- **Rust closes a hyphenated line break as Python does** (found in review,
  older than #940). Python's `\s*\n\s*` takes the whole run of whitespace;
  Rust took one line break and spaces, tabs and CRs, so a line number inside
  the break (`слу-\n12\nчай`, which leaves a blank line once it is cut) or a
  no-break space kept the word split in Rust alone. Python's reading stands
  where it costs a title too: a compound broken at its own hyphen around a
  line number (`anti-\n1\ntumor`) closes to `antitumor`, so the corpus's
  10.64898/2026.05.07.723520, which Rust alone accepted, is now refused by
  both, as `anti-\ntumor` always was.

## library — a shared folder of plain files (step 1a of the shared paper library)

The design is StudyAnalyzer's `docs/superpowers/specs/2026-11-13-shared-paper-library-design.md`;
this records the choices made building it that a later session may want to
undo.

- **Plain files, no database.** A library is shared by apps that may be on
  different machines, written through iCloud, Dropbox or Syncthing, and read by
  a person in a file manager. A SQLite file in a synced folder is corrupted by
  the first two concurrent writers; files that are written once, or written by
  one installation only, cannot be. Do not add an index database "for speed":
  a scan of a few thousand small folders is the cost, and an index is a second
  store to disagree with the first.
- **Source files are write-once and named for their content.**
  `{kind}-{sha256[..12]}.{ext}`: the same bytes of one kind are the same file,
  so two apps fetching one paper at once write one file, and a sync service
  never has two versions to choose between. `save` never overwrites; other bytes
  under that name are `FileClash`, which means a damaged file (48 bits of
  digest), not a collision. `read` checks the full digest every time, so a
  half-synced or edited file is `DigestMismatch`, never used.
- **A record's entry is a file, its digest and kind together** (#767). The
  same bytes saved as text and as Markdown are two files, and each gets its own
  entry; `release` drops only the kind given, and `parse_record` refuses only
  the same file listed twice. Keyed by digest alone, the second kind was
  written but never recorded, and releasing either kind dropped both.
  `find_digest` takes an optional kind; `save` still asks without one, since
  bytes are kept in the folder already holding them, whatever their kind.
  `used_by(sha256)` is left a question about the bytes: an installation using
  either kind is listed, which errs toward keeping a file.
- **A save is durable when it returns** (#768). `atomic_write` syncs a file's
  data, not its name, which is enough for a cache. But StudyAnalyzer deletes its
  own copy once `save` returns, so the library syncs the directory after every
  name it makes: the file, the record, `records/`, the folder, and `papers/` and
  the marker on open. A file, folder, `records/` or record found already there
  is synced too, since it may be another writer's that is not yet synced, or one
  whose own sync failed and is now being retried; a retry must not return
  without the sync the failed call never made. On macOS the call is
  `F_FULLFSYNC` (Rust's `sync_all` there; Python calls `fcntl` to match), which
  also flushes the drive's cache and so covers the data that Python's
  `atomic_write` synced with a plain `fsync`. A failed sync fails the save. The
  file is then visible, but the caller keeps its copy, and the error says
  `syncing its folder`. That holds on a file system that refuses the sync
  (`ENOTSUP` from `F_FULLFSYNC` on some network shares, `EINVAL` from a
  directory `fsync` on some FUSE mounts): every save there fails, on purpose.
  PostgreSQL and SQLite tolerate the refusal, but neither has a caller about to
  delete its own copy; a library on such a share is better refused loudly than
  trusted. This costs about 26 ms per save of a new paper here (32 ms against
  6.5, a Mac's SSD, 100 saves). Windows is a no-op for now; it is owed with the
  Windows build (HANDOVER).
- **One record per installation.** `records/{app}-{id}.json` is written only by
  the installation it names, so there is nothing to merge and no lock between
  machines. The cost is that "who uses this file" is the union of the records.
  Within one process the read-modify-write of a record is serialised by a
  process-wide lock; **separate processes of one installation are out of
  scope** (an app has one process per installation).
- **`record_use` notes a file already there, through `save`'s merge.** An app
  that opens a file another installation saved lists it in its own record
  without the bytes in hand. The file is read (digest-checked) first, so only a
  file present in this library can be noted, and the merge is `save`'s, under
  the same lock. Its origin is copied from a record that lists the file, or
  left empty: the caller does not know where another app fetched it from.
- **Nothing is deleted automatically.** Researchers keep sources for years and
  a sync service makes a deletion on one machine a deletion everywhere. There
  is no eviction, expiry or cache directory. `release` removes one
  installation's use of a file and leaves the file; `remove_file` and
  `remove_folder` are the user's explicit clear. Removing something already
  gone is `Missing`, not success, so a stale `FileRef` is never read as done.
- **A paper is the union of folders whose records share an identifier, and
  `find` returns the whole group.** Two apps can create folders before either
  knows the other's identifier; a later record that carries both links them.
  `find` returns every folder of the linked group, not only those sharing an
  identifier with the query, so `save` lands in a folder of the paper.
- **Every record's identifiers count for `find` and `group`, and a conflict is
  reported.** Two records of one folder can disagree (two PMIDs). Both values
  link the folder, so an identifier that lost the conflict still finds it and
  the same bytes never get a second folder; the scan reports
  `ConflictingIds { folder, field }` rather than resolve it silently.
  `PaperFolder::ids` keeps the first record's value, for display only.
- **`save` rescans the library on every call.** Measured in Python at 4,000
  folders: 0.52 s per save, nearly all of it the scan; `group`, which was
  O(n²) (2.1 s there), now maps each identifier value to the first folder
  holding it and is linear (3 ms). Accepted for step 1a, where a save follows a
  user's action. When step 1b saves per download, or libraries pass about 5,000
  papers, let the caller pass the `Scan` it already holds.
- **Folder-name clashes are decided by the code, not the file system.** A new
  name is compared under Unicode case folding (lower-case of NFC), so the same
  library behaves the same on a case-sensitive Linux disk and a case-insensitive
  Mac and moves between them. A clashing name takes ` (2)`, ` (3)`, fitted so
  the whole stays within 150 bytes. A same-named folder is reused when its
  records share an identifier or it has no readable record yet (another
  writer's claim in progress, or a crash's leftover). A same-named folder whose
  records are **all** from a newer layout is neither reused nor numbered:
  `save` fails with `NewerRecord`. A newer app's folder carrying our paper's
  name almost surely holds our paper, and a second silent store is the failure
  this design exists to prevent. The price is that an old app cannot save a
  different paper whose name collides until it is updated.
- **A Windows device name is prefixed `_` after the length fit**, keeping one
  byte of the budget for it, so a name valid on Windows is also within 150
  bytes. The list and the rule are the device-name clause of CPython 3.13's
  `ntpath.isreserved` (the part before the first dot, trailing spaces dropped;
  `COM¹`-`COM³`, `LPT¹`-`LPT³`, `CONIN$`, `CONOUT$`), which errs towards
  refusing; `COM0` is not on it (#755).
- **A folder whose name `component()` refuses is reported and kept, not
  addressed** (#789). One named under the old device rule (`Con .x (PMID 1)`),
  or a user's `papers/con`, is a `bad_folder_name` problem and stays in
  `folders`, so `find` sees its paper and `save`, `read`, `record_use`,
  `release` and `remove_*` raise `BadName` until the user renames it. Dropping it from
  `folders` would let `save` fork the paper into a second folder (#778 item 1's
  failure). Addressing it by its listed name would skip the device check that
  protects Windows, where `Con .x` opens the console. bmlib does not rename it
  itself, because the other installations' records sit inside it and a rename
  is the user's call, like any removal. Pinned by a `save_scenarios` case in
  `library_cases.json`, in Python, Rust and the FFI runner.
- **A save refuses to fork a paper beside a folder it cannot read, judged by
  the folder's name** (#778 item 1, #755 item 2; the maintainer's pick,
  2026-11-17). A record a scan cannot use is invisible to `find`: the
  folder's `records/` cannot be listed or examined, or the record cannot be
  read, is evicted by iCloud, is misnamed or is newer than this code. A save
  under the same name already joins its folder (or fails writing there). One
  under a revised title, or knowing the paper by another identifier, made a
  second folder. Now, when the save would make a new folder and such a
  folder's name ends in one of the paper's identifiers, `save` fails with
  `Io` naming it (`NewerRecord` for a newer record, as for the paper's own
  folder), and nothing is written. The name is the only evidence left, and
  every name bmlib writes for a paper with an identifier ends in one, so it
  catches a revised title. Only the create step asks, so a folder the save
  joins, the paper's own name numbered or not (#798's review), is unchanged.
  Rejected: refusing every save while any folder is unreadable (one bad
  folder or one evicted record would stop all saves), and accepting the fork
  (a second store of the paper, the failure the design exists to prevent).
  **Known miss**: a save that knows only an identifier the name does not
  carry (a DOI-only save beside a PMID-named folder) still forks, as does a
  folder a user renamed or a name cut short of its identifier. Reading an
  identifier from a name never chooses a folder, only refuses. Pinned by five
  `save_scenarios` cases (an evicted, a corrupt, a misnamed and a newer
  record, and the paper's own numbered folder) in all three runners, and by
  unreadable-folder tests in each language.
- **Whitespace is Python's `str.strip()` in both languages**, U+001C-U+001F
  included, as everywhere else the port follows Python: Rust strips identifiers
  and the name's author and title with `pyvalue::python_strip`, and so does its
  shared `normalize_doi` / `normalize_pmid` (#755).
- **A name that is not UTF-8 is read lossily in both languages** (U+FFFD for
  each bad sequence, Rust's `to_string_lossy`), here the one direction Python
  follows Rust, whose names are `String`s (#755). On Windows a lone surrogate
  still gives three U+FFFD in Python and one in Rust (HANDOVER's owed list).
  **Such a name is reported and never joined to a path** (#788's review): a
  real sibling may hold its lossy spelling, and the join reached that sibling,
  so a scan listed it twice and dropped the other folder unreported. It is a
  `stray_entry` in `papers/`, an `unreadable_record` in `records/` and an
  `undecodable_name` beside them, kept out of `files_on_disk` so a caller
  cannot hand it back to `read` or `remove_file` (#796; it was an
  `unrecorded_file` listed among the files), and `save`'s name-clash check
  skips it (its bytes cannot equal a UTF-8 name's). Pinned by each language's
  own tests, since only Linux file systems hold such names (and Windows, for a
  name holding an unpaired surrogate) and the fixture runs everywhere.
- **An iCloud placeholder (`.name.icloud`) is a user's file when opening.** A
  folder holding only placeholders is not empty, so a library is never started
  inside someone's papers; it costs a refusal where the user must pick another
  folder. `read` reports a placeholder as `NotDownloaded`, not `Missing`.
- **An evicted own record stops a save.** When Optimize Storage has left only
  `.<app>-<id>.json.icloud`, `save` and `release` fail with `NotDownloaded`
  and write nothing, and a scan reports the placeholder as
  `RecordNotDownloaded`. Treating it as absent would write a one-file record
  that replaces the real one when it is downloaded. The cost is that a save
  waits for iCloud. macOS 14 and later evict to dataless files with the real
  name rather than `.icloud` names; see the next item.
- **A dataless file is not downloaded to be read** (#769, the maintainer's
  option 3 of four). Checked on a device (macOS 27.2, iCloud Drive): a plain
  read of an evicted file downloads it (3 MB in 1.1 s online) and offline would
  block. Each read turns materialisation off on its own thread
  (`setiopolicy_np`, thread scope, so the host's other reads keep the default),
  reads, and restores the thread's policy; the read fails at once with
  `EDEADLK`, read as `NotDownloaded` (a record: as a placeholder record). This
  was chosen over checking `SF_DATALESS` first (no race between the check and
  the read) and over reading with a deadline (a read never waits for the
  network). A policy that cannot be set is logged and the read goes ahead with
  the default, so a failure there costs the old blocking read, not every read.
- **An atomic write's temporary is reported, never deleted.** Both languages'
  temporaries (Rust's `{name}.bmlib-tmp-uuid4hex…`, Python's
  `.{name}.{hex}.tmp`) are left out of every listing, so they are neither
  source files nor records nor a reason for `open` to call a folder taken, and
  a scan reports each as `LeftoverTemp`. Any one is reported, not only a stale
  one: telling an in-flight write from a crash's leftover would need a clock
  rule, and the app can show it as harmless.
- **A scan never fails on one bad folder and drops nothing.** Every oddity is a
  `Problem` (an unreadable, newer, misnamed or not-downloaded record, an
  unrecorded, leftover-temporary or special file, an unreadable folder, a stray
  entry or folder, a bad folder name, an undecodable name) for the app to show.
  A name starting with `.` (and `IGNORED_NAMES`) is the one exception, file or
  folder. A stray folder's contents are not read, and it hides no record: bmlib
  never writes a folder there, so it is not one of the problems that refuse a
  save beside the folder (`_hidden_because`) or leave `used_by` incomplete
  (bmlib-ffi's `uncounted_record`). Pinned by the `library_cases.json`
  scenario "a folder named for the paper whose records/ holds only a stray
  folder ..." (#855). Where `records` answers but no entry has that exact name,
  the file system folds case and the entry matching it in ASCII case is
  `records/` itself, read, so it is not a stray folder an app might offer to
  delete; on a case-sensitive file system `Records/` is one (both pinned by
  `test_a_case_variant_records_is_records_itself_where_the_file_system_folds_case`,
  in both languages).
- **A negative zero is read as 0** for a record's `size` and `year`, in both
  languages, so a record re-renders to the same bytes.
- **A record's display text is cleaned, its label refused** (#755 item 4). A
  title, first author or origin holding a control or bidi character, or a
  line or paragraph separator, has each one written and read as a space: the
  characters a folder name turns into a space, one for one (a folder name
  also collapses runs and trims its edges; display text does not). Refusing them, as the label is, would fail a save
  for a real title holding a newline (`save` re-reads the record before
  writing it). It would also make a record 0.14.0 wrote unreadable: the
  installation's own is then put aside as `.corrupt` and replaced by one
  that lists none of its files, and another installation's refuses a save
  that would make a new folder beside it (#778). An installation chooses its
  own label, so refusing that cost it nothing when the rule was new
  (widening the set later does, below). Pinned by the `records` cases
  "control and bidi characters in display text read as spaces (#755)" and
  "the edges of the display-text character set (#755)", by
  `display_text_is_written_clean` and by
  `a_record_holding_a_bidi_character_is_rewritten_clean_by_the_next_save`,
  in both languages. **The set also holds U+061C, U+2028 and U+2029** (#865
  point 1; the maintainer's call of 2026-12-27): the Arabic letter mark is a
  bidi control as U+200F is, and most renderers break the line at the two
  separators. The one set was widened, not a second one made for display
  text and folder names, so the label refuses them too. The cost is the one
  argued against above for a title: a record whose installation's label
  holds one of the three, which 0.14.0 accepted, is no longer read. None is
  expected in a machine's name, but no library was searched for one. Pinned
  by six cases named for #865 in `library_cases.json`. **A record that held
  a bidi control is a scan problem** (#865 point 2; the maintainer's call of
  2026-12-28): `bidi_control`, once per record and field, since a scan keeps
  every oddity and another app's record carrying an override is the hostile
  case the cleaning exists for. A WARNING was the cheaper answer and was
  not taken: a scan would repeat it on every pass over an unchanged record.
  It is raised for a bidi control only, so a newline in a title 0.14.0
  wrote stays silent, and only for a record the scan uses. It hides no
  record, so it refuses no save (#778) and leaves the FFI's
  `FileUsers.complete` true. `parse_record` and `Record` are unchanged; the
  scan reads through `read_record`. **A blank title or first author is a
  gap** (#865 point 3, the same day's call): one made only of replaced
  characters is stored as a space, and `_merge_paper` filled a gap only
  where the value was missing, so the space kept a real title out for good.
  The merge fills it when the save gives a value, which also repairs a
  record that already holds one; with none given the blank stays, so a
  record is not rewritten to say less. Blank is `str.strip()` leaving
  nothing (Rust's `python_strip`), so a title of spaces alone is a gap too.
  Storing nothing for a blank result was the other answer and was not
  taken: it leaves the records already written stuck. Pinned by four
  `save_scenarios` named for #865, in both languages and through the FFI.
- **Links inside the library are refused; the root may be one** (#761). A
  record, source file or marker is read only if `lstat` says it is a regular
  file, and the open file must be a regular file too (`fstat`). **The open
  file need not be the one `lstat` saw** (#898). #761 also compared device and
  inode off Windows, and that refused a record a peer had just replaced: every
  record update is an atomic replace, which gives the name a new inode, so a
  reader between the two calls called a valid record unreadable (4 of 16,274
  scans beside a busy writer, and a forced interleaving forked the paper).
  Since #778 the open itself refuses a link and the `fstat` test a FIFO, device
  or folder, so the comparison refused only another regular file at the name,
  which a read a moment later returns anyway. Do not put it back, and do not
  replace it with a retry (a second replace can land in the same gap). Pinned
  by `a_file_replaced_between_the_lstat_and_the_open_is_read` in both
  languages. A paper folder or `records/`
  counts as a folder only if it is one itself (a Windows junction counts as a
  link), and `papers/` is checked on every scan, every call that addresses a
  file and `remove_folder`, not only by `open`. So a sync service or another app
  cannot make a save write, or a remove delete, outside the library. The root is
  reached through links, because a user may well keep the library behind one,
  and anything at it is the user's choice. `remove_folder` reports a linked
  paper folder as `Missing` and deletes nothing: it is not a paper's folder, and
  the user can remove the link. An `Io` with a fixed reason
  (`not a regular file`, `not a folder`) was chosen over a new error kind, so
  the FFI and the apps need no new arm. Only nothing being there (`ENOENT`,
  `ENOTDIR`) reads as absent. Any other `lstat` failure is reported (a scan's
  `unreadable_folder`, otherwise `Io` or `ReadOnly`), because reading it as
  absent dropped a folder's records and let a save pass over the paper's own
  folder (PR #777's review; what a save does with an unreadable folder is the
  save-fork rule, #778 item 1). A FIFO, or a link to one, swapped in between the
  `lstat` and the open used to block that open; since #778 both languages open
  with `O_NOFOLLOW | O_NONBLOCK` on Unix (Rust through `libc`, whose constants
  are per platform, so none is written by hand), and each has a test of that
  moment (Rust swaps the entry in through a test hook, Python fakes the
  `lstat`'s answer). On Windows a link swapped in is still followed: neither
  flag exists there (the `shortcut:` in `read_bytes`). A scan reports a source
  file `read` would refuse as `special_file` and leaves it out of
  `files_on_disk` (#778), so the two never disagree. Pinned by
  `library_cases.json`'s `special_entries`, and by each language's own tests
  where an error's text differs between them.

### FullTextService on a library (step 1b)

- **`save` keeps bytes once** (the maintainer, #755 item 7). When the digest is
  already in the library, `Library.save` puts the use into the folder holding
  those bytes, even if the identifiers find another folder, and writes no second
  copy of the same kind (another kind is its own file, #767). This amends design
  §4.3's "callers look it up first": `save` does it for every caller. The cost:
  byte-identical files of two different papers (a stub PDF) put both papers'
  records in one folder. So the service uses a library file only when at least
  one record listing it names the paper without contradicting the request's
  identifiers (absent agrees, the rule the JATS check uses): one paper is never
  given a file only the other's records list. The split paper (a DOI-only
  folder, a PMID-only request) still passes. This was chosen over reversing
  #755-7, which would bring back second folders.
- **An unreachable or read-only library does not stop a lookup** (the
  maintainer). The service warns, sets `library_failure` and runs as without a
  library, so the app keeps the source as waiting for the library (design
  §4.6). The cache is a staging area then, not a second store.
- **The library is keyed by the request's identifiers, not `identifier`**,
  each made canonical on its own; a refused value is dropped with a WARNING
  naming the field. No valid identifier means no library and no flag, since
  that is not a failure.
- **A JATS hit is parsed and rendered on every lookup.** No HTML render is
  stored for a library paper, so no stale-render rule applies.
- **The service handles only JATS and PDF.** The library's HTML, Markdown and
  text files are for the app to find through the library API (amends design
  §4.5's last sentence for bmlib).
- **`save` still rescans per call.** A lookup scans the library once (the
  JATS and PDF lookups and the notes of their use share that scan), plus one
  scan per file saved, plus one when a held PDF is used later in the chain;
  noting a file not yet in this installation's record reads that one folder
  again. The `shortcut:` stays, its trigger now "a scan's cost shows in a
  lookup's time". A scan passed in would go stale after the lookup's first save
  and create a second folder.
- **`file_path` points into the library** for a library PDF, after the bytes
  passed `Library.read`'s digest check; the extractor reads that path as it
  reads a cache path.
- **A folder whose JATS is another paper's keeps nothing in the library and is
  a `library_failure`.** A record is a claim, not proof (design §4.4); the
  request's identifiers would file new bytes in that folder, and the app must
  learn the source was not kept so it can show the folder. Silently caching
  would lose it.
- **`save` and `record_use` make that check themselves, for every caller, and
  for the JATS being saved too** (#766; the maintainer, 2026-11-14 and
  2026-11-15). A typed `ForeignJats` rather than a public check the apps call
  first: a check every app must remember is one an app forgets, and
  StudyAnalyzer had already written it once. The JATS being saved is checked
  because one save of a wrong JATS into a fresh folder is how such a folder
  comes about; so the service now serves, but does not keep, a JATS the chain
  fetched whose own identifiers contradict the request's (scenario 13 of
  `fulltext_library_scenarios.json`). Only the folder the call writes to is
  checked, not every folder `find` returns (pinned since #780 by
  `test_only_the_folder_written_to_is_checked`, Rust's
  `only_the_folder_written_to_is_checked`). The identifiers are read by the
  service's parse without its audit's warnings (`JATSParser._own_identifiers`,
  Rust `jats_reader::parse_unwarned`), since a folder's JATS is re-read on
  every save beside it and its warnings are logged when it is parsed to be
  shown (#780); its ERROR lines are kept, since each says the read the check
  rests on is wrong (pinned by
  `test_reading_a_jats_for_its_identifiers_repeats_no_audit` and its Rust
  namesake, and `test_reading_a_jats_for_its_identifiers_keeps_the_audits_errors`).
  Every JATS a record lists is read
  (digest-checked), not only those in `files_on_disk`: that list leaves out
  iCloud placeholders, so an evicted foreign JATS would pass unseen; one that
  cannot be read now fails the call (`NotDownloaded`, `DigestMismatch`), one
  that is missing (`Missing`, as after the manual clear) is passed over, and
  one that does not parse names no paper and is warned of, as for the service.
  Only a JATS being saved is passed over as already checked: the same bytes
  saved as another kind skip nothing, or saving a foreign JATS's bytes as text
  would land beside it. The field is the library's name
  (`pmcid`), not the request's (`pmc_id`) the service's message uses. Both
  languages read the JATS in expat's six encodings alone (#762), so one
  declaring any other encoding fails the check closed with `Io` (#849, the
  #762 entry above).
  Pinned by `library_cases.json`'s seven #766 and two #849 `save_scenarios` and by
  `test_library_save.py` / `library_save.rs` (the evicted and changed JATS, an
  unreadable PDF beside, an evicted JATS saved again).
- **A held library PDF makes Tier 0 skip the caller's `pdf` entries.** The PDF
  is already in hand (design §4.5). The cost: a caller's newer PDF is not
  fetched while the library holds one.
- **A library JATS that does not parse is a warning, not a `library_failure`.**
  The library worked and the file is bad; the app gets the chain's result
  anyway.
- **A malformed `saved_at` ranks last** when choosing among a paper's files, so
  one bad record never beats a good one, and the year is bounded to `i32`.
- **A file ranks by the earliest `saved_at` among the records listing it.**
  Noting a use stamps the time of the note, so the latest stamp would make an
  old file noted late beat a newer one.
- **A read-only library still serves the PDF it holds.** Its bytes passed the
  digest check; a failed note of its use sets `library_failure` and ends the
  library's use for the call, as for a JATS hit, but does not cost a download.
- **A library JATS hit seeks its PDF once for an app that wants PDFs.** When
  the library holds no PDF, `fetch_pdf_with_jats` is on and the cache has no
  mark, the lookup that first notes the JATS in this installation's record
  seeks the PDF as a first download would, and keeps one found in the library.
  The record is the "sought once" state: a later hit without a mark asks
  nothing, as a cached JATS hit does, so no cache state was added. It needs a
  cache and an `identifier`, as the mark does; a lookup whose note fails seeks
  nothing, since nothing would bound the next lookup's seek.
- **A library holding only a PDF still runs the JATS tiers**, which a cached
  PDF did not cost: JATS is the better text, so a PDF does not end a lookup.

### The library through bmlib-ffi (step 1c)

- **Only the `library` module is exposed**, not `FullTextService`'s use of it.
  MedicalFactChecker fetches through its own Swift chain, and the FFI's
  `BmlibFullTextService` is a sketch in no shipped binary (#492), so
  `with_library`, `library_files` and `library_failure` wait for the transport.
- **`scan()` returns an object** (`LibraryScan`) that answers `find`,
  `find_digest`, `group` and `used_by` in Rust. A large library is not copied
  across the boundary for every find. It is a snapshot: a save does not change
  it.
- **What comes in goes through bmlib's validating constructors**
  (`PaperIds::canonical`, `Installation::new`). Raw identifiers are accepted
  and come back canonical. A refusal is bmlib's own `BadIdentifier` or
  `BadInstallation`.
- **`PaperFolder` carries its merged `ids`**, and `used_by` is a scan method,
  so no app re-implements either. It returns `None` for a folder the scan did
  not find: an empty list there would read as "nobody uses this file", which is
  what an app asks before offering to remove it. For the same reason it returns
  `FileUsers { installations, complete }`, and `complete` is `false` when the
  folder holds a record the scan did not count: unreadable, newer, misnamed,
  not downloaded, a `records/` that could not be listed, or a temp in
  `records/` (a record not yet written in full). Otherwise a folder whose
  other installation's record is an iCloud placeholder would read as unused.
  The rule is an exhaustive match on bmlib's `Problem`, so a new variant must
  choose a side. Pinned by
  `every_problem_variant_decides_whether_uses_are_complete` and
  `scan_matches_the_fixture`.
- **`find_digest`, `used_by` and `release` refuse a malformed digest** with
  `BadIdentifier` (field `"sha256"`). bmlib's own `find_digest` returns `None`
  (its fixture case "a digest that is not 64 hex digits"), `used_by` an empty
  list, and `release` succeeds without changing the record. An app stores the
  digest and passes it back, so a digest it mis-stored (upper case, padded)
  would otherwise read as "not in the library", "nobody uses it" or
  "released", and nothing would say why. `read` and `record_use` need no check:
  a wrong digest there is a visible `DigestMismatch`. Pinned by
  `find_find_digest_and_group_match_the_fixture`, `scan_matches_the_fixture`
  and `save_use_release_and_remove_round_trip`.
- **The error keeps bmlib's cases, fields and wording.** Paths and
  `&'static str` fields become strings. `Display` is exported, and is bmlib's
  text, reached by converting back. UniFFI 0.32.2 generates Swift's
  `description` for an error without declaring `CustomStringConvertible`, so
  the app adds that one-line extension for `errorDescription` to use it.
- **Not exported**: `parse_record`, `render_record`, `folder_name` and
  `sha256_hex`. `save` names folders and hashes the bytes, and records are
  the library's business.

### A folder picked on a phone (#1009)

StudyAnalyzer's iOS design (`docs/superpowers/specs/2027-01-01-ios-design.md`
there, §4.1 and §4.3, approved 2027-01-01) sets the rule; these are the choices
made building it.

- **Two calls, not a flag.** `open_in` (`open_library_in`) is for a fresh pick
  and may make a library; `find_in` (`find_library_in`) is for a folder
  remembered from an earlier pick and never makes one, so a library that is
  gone is reported. An app cannot pass the wrong flag at launch.
- **A damaged or newer marker is not passed over.** A picked folder whose
  marker is refused fails; the rule does not go on to its `Paper library`, and
  makes none beside a library it could not read.
- **A folder inside a library is refused as `NotALibrary`**, with the reason in
  words, not as a new error kind: an app shows it as it shows any folder it
  cannot use. It is tested only when a library would be made; a library that is
  already there is used wherever it lies.
- **How the inside of a library is known.** A folder above the picked one
  (links resolved) holds a marker; or the picked folder holds a record a
  library writes, a paper's or the Retraction Watch folder's, so it is a
  `records/`; or its own `records/` does, so it is a paper's folder or the
  Retraction Watch folder; or a folder in it has such a `records/`, so it is a
  library's `papers/`. A name alone (`papers`, `records`) is not evidence: a
  user, or another app, may have such a folder.
- **Other apps' files are barely read.** The picked folder is typically *On
  My iPhone*, which holds every app's folders. Only `.json` files are read,
  in the picked folder and in folders named `records` (its own, and those of
  the folders in it), and only up to `MAX_RECORD_PROBE_BYTES` (1 MiB; a
  record is a few kilobytes): the first cut read every file there whole, and a
  1 GB recording cost 1 GB of memory (the PR's review). A larger file, and one
  that cannot be read or parsed, is no evidence.
- **Not seen on a device**: on iOS the grant ends at the picked folder, so the
  folders above are expected not to be examinable there, and a folder that
  cannot be examined is no evidence. A folder inside another app's library
  that holds no readable record, **an empty one above all** (the `papers/` of
  a library with no paper yet), therefore passes on a phone and gets a library
  of its own; the app's *Made a new paper library* message is what tells the
  user.
- **A false refusal that is accepted**: a paper's folder copied out of a
  library into the picked folder, records and all, reads as a library's
  `papers/`.
- **Not tested**: a picked folder that cannot be listed (`Io`; it needs a
  folder without read permission, which root ignores).
- **The desktop's rule is unchanged**: `open` still makes an empty folder the
  library itself.

## fulltext — a script's digits are printed as its own (#952)

The JATS reader and the HTML converter ran `10<sup>3</sup>` into `103`, in what
a reader sees and what a model is given. The maintainer chose on 2026-12-24 to
print **every** digits-only `<sup>` and `<sub>` in Unicode's characters (`m²`,
`H₂O`, a citation's `mortality.¹²`), over the exponents alone and over keeping
it, knowing that it moves far more text.

- **Digits with at most one sign, before or after them.** Of 4,000 article files
  of `PMC012xxxxxx` (seed 952), 69,994 `<sup>` in 2,783 hold digits alone, 11,952
  in 668 a signed exponent (`−5`) and 2,879 in 261 a charge (`2+`). The charge is
  in the rule because the subscript beside it is: `SO₄2−` reads worse than
  `SO₄²⁻`. The signs are the spellings met there: `+`, `-`, U+2010 to U+2013 and
  U+2212. Every minus becomes `⁻`, and white space inside is kept (`10⁻ ³`).
- **Any other script is left run into the text**, since Unicode has no comma and
  few letters to print it with: `1,2` (5,791 `<sup>` that are lists or ranges;
  97 of all lists follow a digit, `J5` + `71,72`), `a`, `th`, `2.5`. In JATS prose
  a `<sup>` holding a figure's or table's `<xref>` is left too, since by then it
  holds a link (`5[3](#f1)`), so the canonical text would read `53`; none stood
  in 20,000 archive articles.
- **The element's whole text decides, whatever inline markup holds it**, so a
  citation reads the same as `<sup><xref>12</xref></sup>` (15,043) and
  `<xref><sup>12</sup></xref>`.
- **Applied where the element closes, on two routes**: its text buffer, and a
  table cell, which collects its text past every buffer and must read a nested
  script or a `<break/>` inside one as prose does. The translation is one
  character for one, so Python's marked spans hold; Rust's are bytes and are
  moved with the text.
- **No field is exempt.** An identifier would be damaged by it (a DOI with a
  `⁴`), but JATS gives those elements text alone, and no digits-only script stood
  in a `<pub-id>`, `<article-id>`, `<volume>`, `<issue>`, `<fpage>`, `<lpage>`,
  `<elocation-id>` or `<year>` in the 4,000 files.
- **The blast radius is the digits and nothing else**: 1,324 of 2,000 articles
  (seed 953) move, and with the scripts folded back every field of every article
  is what it was. Rust prints as many script characters as Python in each.
- **The HTML converter reads only the innermost of nested scripts**, so
  `10<sup>2<sup>+</sup></sup>` is `102+` there and `10²⁺` in JATS: a page's
  nesting depth is whatever its author makes it, and re-reading the text at every
  level would cost its square. A block inside a script ends a paragraph, so the
  script is left (`ab3`); in a heading or a cell it is a space, and is not
  (`10 ³`).
- **A printed digit is a word character to the line-break rule**
  (`_is_word_char`, PR #955's review), as the plain digit was:
  `PD-L<sub>1</sub>-<break/>(n = 20)` keeps its space and
  `anti-<break/><sup>18</sup>F` gains none. A literal `²` is read so too.
- **Rust's extractor and D5 patterns read a word as Python's do** (PR #955's
  review). `\w` holds `¹` in Python and not in Rust's engines, so
  `randomized controlled trial¹²` was an RCT in Rust alone. Python's reading
  stands, as #932 settled for headings: the mark hides the keyword, as `trial12`
  did. #957 then changed what both read (the next section); the word classes
  are still Python's.
- **Not covered**: MathML's `<msup>` (#174: a number raised to a number without
  TeX beside it, 143 in 37 of the 4,000 files), and a PDF, whose raised glyph
  reaches the text as a plain digit.

Tests: `TestAScriptsDigitsArePrintedAsItsOwn`; the `script_digits/*` cases of
`rust/oracle/jats_text_cases.json` hold the rule in both languages, and the
contract cases `jats/script-digits` and `html/script-digits` where it applies.

## quality — a citation mark hides no phrase (#957)

Since #952 a JATS or HTML text prints a citation mark in raised digits
(`trial¹²`), and they are word characters, so the mark hid the phrase it is set
against from every pattern that ends on `\b`: `randomized controlled trial¹²`
was no RCT, `80% power¹²` no power calculation, `fixed in 2019¹²` no date. The
extractors and the RoB 2 D5 checks now read a mark as spaces
(`bmlib.quality._words.without_marks`, Rust `quality::extractors::without_marks`).
What reads like an omission is each a choice:

- **A mark is a run of raised digits that no letter, digit or underscore
  follows.** The first cut read every raised or lowered digit as a space, and a
  diff against `main` over the canonical text of 6,120 `PMC012xxxxxx` articles
  (every sixteenth file) found it wrong twice in the four articles that moved:
  `N ₅₀ = 363 Mb` (a genome's N50) and `AT% ¹⁵N = 99%` (an isotope) each read as
  a sample size. So a lowered digit is left, being part of its symbol (`N₅₀`,
  `H₂O`, `n₁`, `CI₉₅`), and so is a raised digit before a letter, a mass number.
  With the rule as it stands two of the 6,120 move, each by a design named
  beside a mark (`a systematic review³ located …`), and no sample size, power
  or CI answer does.
- **Spaces, and not "no word character"**, which the issue suggested. The
  tables hold three places where a `\w` run took the mark by accident and the
  match went on past it (`discriminat\w*` before a power, the word between
  `and` and `controlled`, the words between a count and its participants).
  Read as no word character the mark would have ended those matches:
  `discriminative¹ power of 80%` would have become a study's power. As spaces
  nothing found before is lost, a denial reads past the mark (`power
  calculation¹² was not performed`), and no pattern changes in either language.
- **As many characters as the text**, one space for each digit, so an offset
  found in what is read is an offset into the text, and the evidence a signal
  records is the text's own, marks included.
- **A `10` with a raised digit or sign on it is no count**, and every other
  marked count is one. Of the counts in the package's 97,909 articles that an
  `n =` introduces and a digits-only `<sup>` follows, the 13 that read `10` are
  a power of ten in 12 (`N = 10⁶ cycles`, `n = 10¹⁵ cm⁻³`), and the 65 that
  read anything else are every one a table's footnote mark on a real count
  (`N = 1,457¹`). The one `10` that is a count (`Cluster 4 n=10¹`) stands
  beside larger ones, and the largest is what is returned.
- **A mark inside a study-type keyword still hides it** (`randomized¹
  controlled trial`): a keyword's words are one space apart, and the mark's
  space makes two. A pattern, whose gaps are `\s+`, reads past it.
- **The cost**: a cited paper's design beside its mark is now read, and the
  first type in priority order wins wherever it is named (#454), so a paper
  citing `a systematic review³` may be typed by it. Both articles that moved
  are that case.
- **Not covered**: a mark in square brackets was never hidden; a PDF's raised
  digit reaches the text as a plain one and cannot be told from the number
  (`trial12`); registry IDs (`registry_ids`, #860's cost) and the section
  headings are other modules.

Tests: `TestACitationMarkHidesNoPhrase` and `test_a_citation_mark_hides_no_word`;
the `957/*` and `952/*` cases of `rust/oracle/quality_cases.json` and the marked
quotes of `tests/fixtures/rob2_d5_checks.json` hold both languages to it.

## quality — a reply that contradicts itself is asked for again, and every refusal is named (#960, #958)

The maintainer's calls of 2026-12-26, Python and Rust.

- **A D5 second look that says `found: false` beside a quote that is in the
  paper is refused** (#960's option 2), as `found: true` with no quote found
  is: asked for once more, then the measurement is undecided and
  `second_look_error` names the passage. The prompt asks for `found: false`
  *with no quotes*, so the reply contradicts itself.
- **Why the quote does not count** (option 1, PICO's rule, #577): the check
  on a found quote, `shows_result`, is one ASCII digit or a pointer. A model
  that answers `found: false` and quotes the naming sentence (`measured at 6
  and 12 weeks`) would turn a missing measurement into a reported one, which
  hides selective reporting. Undecided fails closed: 5.2 is not answered from
  it either way.
- **Why the flag does not stand** (the old behaviour, and option 3): the
  measurement read missing, 5.2 PY and D5 High, over a quote the paper
  holds. Keeping the quote for the reader needs a field `reported()` does not
  read, so the stored facts and the appraisal file would move.
- **Any quote found refuses the reply**, whether or not `shows_result` would
  accept it: the reader does not judge which of the reply's two statements
  the model meant.
- **The cost**: one more request for such a reply, and a model that always
  fills `quotes` leaves every such measurement undecided. **Not measured**:
  how often a real model answers `found: false` with quotes.
- **When every reply is refused, the final error names each refusal** (#958's
  option 2), in every agent's retry: `reply 1: …; reply 2: …`. Two replies
  refused for one and the same reason name it once, so the common case reads
  as it did and a stored message for it does not move. A refusal's own text
  may hold `; ` (the quotes it lists), so `reply 2: ` is the mark between the
  two, not the semicolon.
- **Not taken**: #958's option 3. A refused reply's quotes are named in the
  error only, and a refused first reply followed by a good one still leaves
  no trace but the WARNING both languages log.
- **Not done, and open in #958**: a refused first reply followed by a request
  that fails (the transport, a cut-off or an unparseable reply). The error is
  the failed request's own, with its `retryable` and status, and the refusal
  is in the WARNING only. Since #960 a `found: false` reply with a quote
  found can take this path, where its lost quotes were stored before. Naming
  the refusal there needs a message an app would pin, so it is a decision.

Tests: `test_the_second_look`,
`test_a_found_false_beside_a_quote_in_the_paper_is_asked_again`,
`test_two_replies_refused_for_different_reasons_are_both_named`; the
`second_looks` of `tests/fixtures/rob2_d5_facts.json` hold both languages to
the reader's messages.
