# bmlib.citations — Citation Markers, Styles & Reference Lists

Citation-aware document tooling. Manuscript text carries inline citation markers in the `[@id:12345:Smith2023]` format; this package parses them, numbers the cited documents in order of first appearance, formats bibliographic references in Vancouver, APA, Harvard, or Chicago style, replaces the markers with inline citations (numbered or author–date, per style), and appends a markdown reference list.

Everything is pure stdlib and pure functions over strings: no database, no network, no optional dependency group. Document metadata is supplied by the caller as a `Mapping[int, DocumentMetadata]` — the upstream bmlibrarian implementation fetched it from PostgreSQL, and that coupling was severed in the port.

## Installation

```bash
pip install bmlib          # no extras needed
```

## Quick start

```python
from bmlib.citations import DocumentMetadata, format_document

metadata = {
    1: DocumentMetadata(
        document_id=1,
        title="Statin therapy and LDL reduction",
        authors=["John Smith", "Anna Johnson"],
        journal="Journal of Lipidology",
        year=2021,
        volume="12",
        issue="3",
        pages="200-210",
        doi="10.1000/jlip.2021.001",
    ),
    2: DocumentMetadata(
        document_id=2,
        title="Cardiovascular outcomes of statins",
        authors=["Jane Doe"],
        journal="Heart Journal",
        year=2022,
        doi="10.1000/heart.2022.042",
    ),
}

text = "Statins lower LDL [@id:1:Smith2021] [@id:2:Doe2022] in most patients."
print(format_document(text, metadata))
```

Output:

```markdown
Statins lower LDL [1,2] in most patients.
---

## References

1. Smith J, Johnson A. Statin therapy and LDL reduction. *Journal of Lipidology*. 2021;12(3):200-210. doi:10.1000/jlip.2021.001

2. Doe J. Cardiovascular outcomes of statins. *Heart Journal*. 2022. doi:10.1000/heart.2022.042
```

The appended list begins directly with `\n---` (upstream-faithful), so a document that does not end with a blank line puts the `---` rule immediately under the last line — which markdown renders as a setext heading. End your text with a blank line if you want the rule to render as a rule.

`format_document(text, metadata, style=DEFAULT_CITATION_STYLE, include_reference_list=True, combine_sequential=True)` — pass `include_reference_list=False` for the replaced text alone. `build_references()` is the same operation without the appended list — it returns `(formatted_text, references)` where `references` is a `list[FormattedReference]` you can render yourself.

## The marker format

A marker is `[@id:<document_id>:<label>]`: the integer document id and a human-readable label, conventionally first-author surname plus year.

```python
from bmlib.citations import DocumentMetadata, create_citation_marker, validate_citation_marker

metadata = DocumentMetadata(document_id=12345, title="T", authors=["John Smith"], year=2023)
label = metadata.generate_label()                 # "Smith2023"
marker = create_citation_marker(12345, label)     # "[@id:12345:Smith2023]"

assert validate_citation_marker(marker) == (True, None)
assert validate_citation_marker(marker + " junk")[0] is False   # whole string must be the marker
```

`validate_citation_marker()` checks the whole string (a positive integer id, a label of at most 100 characters); `extract_document_id_from_citation()` and `extract_label_from_citation()` read one marker string and return `None` for anything else.

## Parsing utilities

All pure functions over the text, from `bmlib.citations`:

| Function | Returns |
|----------|---------|
| `parse_citations(text)` | Every marker as a `Citation` (id, label, position, text), in order of appearance |
| `unique_document_ids(text)` | Unique cited ids, order of first appearance |
| `count_citations(text)` / `count_unique_citations(text)` | Marker count / distinct-document count |
| `citation_positions(text)` | `dict[int, list[int]]` — marker offsets per document |
| `citations_in_range(text, start, end)` | Citations whose marker starts in `[start, end)` |
| `find_adjacent_citations(text)` | Markers separated only by whitespace/commas, grouped |
| `format_citation_group(citations, id_to_number)` | One group as `[1,2]`, `[1-3]`, or `[1-3,5]` |
| `replace_citation_with_number(text, document_id, number)` | One document's markers → `[N]` |
| `replace_all_citations_with_numbers(text, id_to_number)` | All mapped markers → `[N]`; unmapped markers stay |

`CITATION_PATTERN` is the compiled regex every function above uses — `\[@id:(\d+):([^\]]+)\]`, group 1 the id digits and group 2 the label — for callers scanning text themselves.

## Citation styles

`CitationStyle` has four members; `DEFAULT_CITATION_STYLE` is `VANCOUVER`. One reference formatted per style, from the same metadata:

```
Vancouver: 1. Smith J, Johnson A, Williams B. Title of the article. *Journal Name*. 2023;45(2):123-134. doi:10.1234/example
APA:       Smith, J., Johnson, A., & Williams, B. (2023) Title of the article. *Journal Name*, *45*(2), 123-134. https://doi.org/10.1234/example
Harvard:   Smith, J., Johnson, A. and Williams, B. (2023) 'Title of the article', *Journal Name*, 45(2), pp. 123-134. doi: 10.1234/example.
Chicago:   Smith, John, Anna Johnson, and Brian Williams. 2023. "Title of the article." *Journal Name* 45 (2): 123-134. https://doi.org/10.1234/example.
```

Inline citations follow the style too: Vancouver renders `[N]`, APA `(Smith et al., 2023)`, Harvard `(Smith and Johnson, 2023)`, Chicago `(Smith et al. 2023)`. Author lists truncate beyond `MAX_AUTHORS_BEFORE_ET_AL` (6) authors, each style in its own shape (Vancouver/Harvard append `et al`, APA elides the middle authors with `...` and keeps the last).

The `CitationFormatter` facade selects the style at runtime:

```python
from bmlib.citations import CitationFormatter, CitationStyle, DocumentMetadata

metadata = DocumentMetadata(document_id=7, title="T", authors=["John Smith"], year=2023)
formatter = CitationFormatter(CitationStyle.APA)
formatter.format_inline_citation(metadata)   # "(Smith, 2023)"
formatter.style = CitationStyle.VANCOUVER    # switch in place
formatter.format_inline_citation(metadata, number=4)   # "[4]"
```

The style classes (`VancouverFormatter`, `APAFormatter`, `HarvardFormatter`, `ChicagoFormatter`) are public for callers that want exactly one style; each subclasses the abstract `BaseFormatter`, whose two abstract methods — `format_reference(metadata, number=None)` and `format_inline_citation(metadata, number=None)` — are what a custom style implements. `CitationFormatter` adds `format_reference_list(references)` (the markdown list `format_document()` appends), and its class methods `get_available_styles()` and `get_style_description(style)` support building a style picker.

`author_surname(author)` is the surname rule every style and `generate_label()` share: everything before the comma for `"Surname, Firstname"`, the last word for `"Firstname Surname"` (so `"John van Smith"` gives `"Smith"` — particles survive only in the inverted form), and `"Unknown"` for a blank name.

Journal names are italicised with markdown asterisks — the output is markdown, not plain text.

## Building reference lists

`build_references(text, metadata, style=DEFAULT_CITATION_STYLE, combine_sequential=True)`:

- **Numbering** is by order of first appearance in the text, and repeats reuse their number.
- **Adjacent markers** (separated only by whitespace/commas) combine in Vancouver output: `[1] [2] [3]` → `[1-3]`; pass `combine_sequential=False` for `[1,2,3]`.
- **Author–date styles** replace each marker with the style's inline citation — `(Doe & Roe, 2022)` — not a number.
- **A cited id missing from `metadata`** yields a visible `N. [Document N not found]` placeholder reference rather than disappearing. Its inline marker becomes `[N]` in Vancouver; in author–date styles the marker stays verbatim, since an author–date citation needs the metadata's surname.

```python
from bmlib.citations import build_references, find_missing_documents

formatted, references = build_references(text, metadata)
for reference in references:
    print(reference.number, reference.formatted_text)

missing = find_missing_documents(text, metadata)   # one Citation per unresolved marker
```

Check `find_missing_documents()` before publishing output — a placeholder in a reference list is visible, but it is still a placeholder.

## Locating quoted passages *(0.12.0)*

LLMs asked to quote a passage "verbatim" often change whitespace, case or a punctuation mark. `find_passage()` finds where the quote really is in the source and returns the source's own wording for that span, so you can store the original text instead of the model's copy.

```python
from bmlib.citations import find_passage

match = find_passage(llm_quote, full_text, min_similarity=0.95)
if match.matched:
    print(match.start, match.end, match.text, match.exact)
```

- **Forgiven:** case, whitespace (including line breaks and paragraph breaks), typographic quotes and dashes, accents (but not the voicing marks of kana: `がん` is not `かん`, *0.15.0*, #946), compatibility forms (ligatures, superscripts, full-width characters), and invisible characters. A superscript or subscript digit compares equal to the plain digit, so `m2` matches `m²` and `10-3` matches `10⁻³` exactly; the one exception is an exponent that would run into its number (`103` for `10³`), below.
- **Not forgiven:** a paraphrase falls below the threshold and is rejected. So is a quote with a long elided stretch (`first … last`, relative to the quote's length); a short elided stretch can still reach the threshold, and the span then includes the elided text. A quote that occurs twice returns the first occurrence.
- **Whole words only, for an exact match:** an occurrence that starts or ends inside a word (`HR 0.9` in `HR 0.95`, `effective` in `ineffective`) or inside one source character (`=` in `≠`, `f` in `ﬁ`, `2` in `½`) is not exact. The search moves on to the next occurrence and then to the fuzzy search, which scores the source's whole word: `HR 0.9` against `HR 0.95` is 12/13 ≈ 0.92, rejected at 0.95. Where the fuzzy score does reach the threshold, the contradiction guard below rejects it: a quote ending on `=` where the source has `≠` scores 0.98 and is rejected as a negation. *(0.15.0, #935)* In a script written without spaces (`bmlib.fulltext.canonical.is_unspaced_script`: Han, kana, Thai, Lao, Khmer, Myanmar) each character is a word, so an edge beside such a character cuts nothing: `主要结局` is found inside `…。主要结局是第12周的疼痛。`, and so is `12周的疼痛`, while `2周` is not (it starts inside `12`). A word of kana or Thai spans several characters, so there an exact match may start or end inside a word, the shortcut `count_words` takes. A fuzzy match may start or end beside such a character too *(0.15.0, #946)*.
- **Contradictions are not forgiven** *(0.13.0)* (#632). A one-character edit scores about `1 − 1/L` for a quote of `L` characters, so no threshold tells a dropped "the" (0.991 in a 214-character results sentence) from a hazard ratio of 0.64 copied as 0.61 (0.995). So a fuzzy match whose best window reaches the threshold is checked once more: the quote and the window are cut into words, numbers and symbols, the two token lists are aligned, and the match is **rejected** when a token left unmatched on either side
  - holds a digit or is one of `NUMBER_WORDS` (`number`; the words *0.15.0*, #651: `two` for `twenty`, `first`, `half`, `double`, …): a changed value, a dropped minus sign (`-0.5` is one token, `18-65` three), a changed decimal point. Lancet's middle dot (`0·64`) reads as `.`, `10mg` and `10 mg` read alike, and so do `3,4` and `3, 4` (a comma parts a number). A changed citation marker (`[16]` for `[15]`) is tested, but a bracketed one the quote leaves out whole (`[12]`, `[3, 4]`, `[5-7]`) is not. Nor is a superscript one left out *(0.15.0, #954)*, where it can be no value: `mortality.` for a source's `mortality.¹²`, after punctuation, a closing quote mark or bracket, `%`, or a word of `MARKED_WORD_MIN_LETTERS` (4) letters or more. Raised digits after a digit (`2010¹²`, `10³`) or a shorter word (`m²`, `RCT¹²`), before a letter or a sign (`¹³C`), and a lone `²` or `³` after any word, a closing bracket or a short word's full stop (`height²`, `lbs/in.²`, `et al.²`) are tested as numbers, and so are a parenthesised marker and one that reached the text as plain digits (a PDF's). **An exponent the quote runs into its number** *(0.15.0, #528)* rejects too: `103` where the source has `10³`, a superscript digit directly after an ordinary one. An exact occurrence is passed over for the next. With none left the fuzzy search runs for another place *(0.15.0, #968)*, and unless it accepts one the match comes back with similarity 1.0 and `number`. The other way round is accepted, since a text read from a PDF, or from JATS before #952's fix, has often lost the exponent itself: `10³` is found in a source that says `103`, and the span shows the source's `103`. `10^3` for `10³` is rejected, as it was before;
  - negates (`negation`): one of `NEGATION_WORDS` (`not`, `no`, `never`, `without`, `absent`, …), a word ending `n't`, a negated relation such as `≠`, or the other side's word with one of `NEGATING_PREFIXES` in front (`ineffective` for `effective`, `asymptomatic`, `unlikely`, `nonsignificant`);
  - states a direction or a comparison (`direction`): one of `DIRECTION_WORDS` (`increased`, `decreased`, `higher`, `lower`, `more`, `less`, `superior`, `before`, …) or a comparison symbol (`<`, `>`, `≤`, `≥`, `↑`, `↓`, …);
  - is a word replaced by another, or moved (`word`, *0.15.0*, #651): `the INB group` for `the EI group`, the two arms of a trial swapped, `preoperatively` for `postoperatively`. A word only left out, added or doubled is accepted, and so are a changed or moved article (`ARTICLES`: `a`, `an`, `the`) and a word parted by a hyphen or a space (`treat-ment`). In a script written without spaces each character is a word. A word added at the quote's very start or end counts as a replacement when the source has a word there in the same clause *(0.15.0, #946)*: `randomised to group B` for `randomised to group A` is otherwise located as `randomised to group`. So does one added past a clause mark the quote shares with the source: `fatigue, vomiting` for `fatigue, nausea`, or `vs. metformin` for `vs. placebo`. An article added at the start is accepted, unless the source has a listed word there (`The treatment` for `No treatment`).

  **Chinese and Japanese** *(0.15.0, #946)*: the three lists also hold single characters (`十`, `半`; `不`, `无`; `高`, `低`, `前`, `后`, …), and `UNSPACED_NEGATIONS` the negations of several (`ない`, `なかっ`, `难以`, …), so a quote that drops `不` or turns `十二` into `二` is rejected while one that drops the `且` of `并且` is accepted. A listed character inside a harmless word (`一般`, `小时`, `少なくとも`, `必ず`) rejects too. A sign directly after such a character belongs to its number, so a minus dropped from `为-0.5` is rejected, and so is the hyphen dropped from `白细胞介素-6`. **Thai, Lao, Khmer and Myanmar** have no lists, so there any changed letter rejects (`word`), and only spacing, punctuation and what folding drops is forgiven.

  The match then comes back with `matched` false, the window's own similarity, and `contradiction` naming the first of those four that applies (similarity 1.0 and the occurrence's reason instead, where an exact occurrence was passed over; below). Only the best window is checked: the guard never falls back to a worse window, which could be the wrong citation too. An exact match is checked for a lost exponent (above) and for one thing more *(0.15.0, #950)*: an occurrence that starts just past a negation is passed over when the quote reads as a whole sentence, which is when it ends on a full stop (`.` or `。`; an ellipsis, `…` or three full stops, is none, since it says the quote goes on) or opens with a capital where the source has none. `Adverse events were observed.` is word for word in `No adverse events were observed.` and says the opposite. The word tested is the source's word directly before the occurrence (one of `NEGATION_WORDS`, a word ending `n't`, or a negated relation such as `≠`; a hyphen is looked past, so `Non-significant` counts), and a clause mark, a paragraph break or a table cell's end (a tab) between the two lets the occurrence by. The next exact occurrence is tried. With none left the fuzzy search runs for another place *(0.15.0, #968)*, since the paper may say the same further on without the negation, a comma apart: `Serious adverse events increased mortality` is found in `… serious adverse events, increased mortality …` past a `No serious adverse events increased mortality¹²`. A window that overlaps an occurrence passed over is no candidate: it is that place again, a symbol before it, a word into it or on over a citation mark. Unless that search accepts another place the match comes back with `matched` false, similarity 1.0 and `negation` (the occurrences' verdict, whatever the best window's own similarity or reason). Only its best window is judged, as ever. However many occurrences are passed over, the others are still tried *(unreleased, #972)*, up to the 64 repeats past which a fragment is too common to locate (#529); at a threshold below about 0.85 a place directly beside one passed over can be missed, and the match is then rejected. A fuzzy match is tested the same way at its window's start, so the same quote with a comma dropped is rejected too, with its own similarity where no occurrence was passed over. Where the quote opens with an article that the window left out, the source's article before the window is looked past *(0.15.0, #971)*: `A priori analyses were reported, in …` is located in `Non-a priori analyses were reported in …` from `priori` on, and is rejected for the `Non-` joined to the `a`. A clause quoted without either sign (`differ significantly between the groups` from `did not differ significantly …`) is accepted, since an answer may negate it in its own words; quoted with its closing full stop it is rejected, and so is one after `without`, `cannot`, `failed` or `lack`, or one that ends on an abbreviation's stop (`… and control vs.`). Not seen: a negation further off (`No such …`, or `Non-a priori …` quoted without its `a`), one of `UNSPACED_NEGATIONS`, a quote that opens on a digit or on a word the source capitalises too and has no full stop, and a full stop inside a closing quote mark. The guard errs towards rejecting: a misspelt guarded word (`superioer`), a tense change (`increases` for `increased`), a contraction (`didn't` for `did not`) or a dropped `a` (`trial` against `atrial`) is rejected too, and so is a misspelling or a spelling variant of any word (`tumor` for `tumour`), so a threshold low enough to reach a paraphrase finds it and rejects it. A word left out, or added inside the quote, is not caught unless it is in the lists or in Thai, Lao, Khmer or Myanmar: a dropped `significantly` passes in a quote long enough for the threshold. The lists and the cutting rules are versioned by `CONTRADICTION_RULES_VERSION` (9 *(unreleased)*; 8 before #972, 7 before #971, 6 before #968, 5 before #954, 4 before #528, 3 before #950, 2 before #946, 1 before #651), so a caller that stores verification results can tell which rules made them.
- **`similarity` 0.0** means no candidate location was found at all: the passage or the text is empty, the passage is too long to reach the threshold, none of its fragments occur there, or every fragment that does occur is too common (more than 64 times) to locate it. The last is a false reject when a window would have cleared the threshold (#529). A near miss reports its real similarity below `min_similarity`.
- `exact` is true when the normalised quote occurs verbatim on whole words and whole source characters (similarity 1.0) and that occurrence was accepted: one passed over for the negation before it *(0.15.0, #950)* or for its exponent *(0.15.0, #528)* is not exact.
- `min_similarity` must be in `(0, 1]`; anything else, NaN, or a `bool` (which would pass as `1.0`) is a `ValueError`. A `passage` or `text` that is not a `str` is a `TypeError`.

`find_passage(passage, text, min_similarity)` returns a `PassageMatch`, a frozen dataclass:

| Field | Type | Meaning |
|-------|------|---------|
| `similarity` | `float` | Best similarity found, in `[0, 1]` — reported even when the match is rejected |
| `start` | `int \| None` | Start index of the span in the original `text`; `None` when rejected |
| `end` | `int \| None` | End index (exclusive); `None` when rejected |
| `text` | `str \| None` | `text[start:end]` — the source's own wording; `None` when rejected |
| `exact` | `bool` | Found verbatim after normalisation, on whole words and whole source characters, and accepted there; only ever with similarity 1.0 |
| `contradiction` | `PassageContradiction \| None` | *(0.13.0)* Why a window that reached the threshold was rejected: `NUMBER`, `NEGATION`, `DIRECTION` or *(0.15.0, #651)* `WORD` (a `StrEnum`: `"number"`, `"negation"`, `"direction"`, `"word"`); *(0.15.0)* with similarity 1.0 for a verbatim quote whose every occurrence starts just past a negation (`NEGATION`, #950) or has an exponent the quote lost (`NUMBER`, #528), and that was accepted at no other place (#968); `None` otherwise |

`matched` is a property, `text is not None`. Construction enforces the invariants: `start`, `end` and `text` are all set (a non-empty span whose length is `len(text)`) or all `None`, `exact` needs similarity 1.0 and a span, and `contradiction` must be a `PassageContradiction` and needs no span and a similarity above 0 — anything else is a `ValueError`. A similarity at or above the threshold does not imply `matched` any more: read `matched`.

The normalisation is public, for callers that need to compare text the way the search does:

| Function | Returns |
|----------|---------|
| `fold_char(char)` | One character folded: typographic quotes and dashes to ASCII, NFKD (`"ﬁ"` → `"fi"`, `"²"` → `"2"`), combining marks dropped except negation overlays (`"≠"` stays `"≠"`), lowercased; `""` for a character dropped entirely (a combining mark, soft hyphen, zero-width character) |
| `normalize_with_offsets(text)` | `(normalised, offsets)`: every character folded, ends trimmed, each internal whitespace run one space; `offsets[i]` is the index in `text` of the character that produced `normalised[i]` (`"  A  ﬁx"` → `("a fix", [2, 3, 5, 5, 6])`) |
| `occurs_once(fragment, text)` | Whether the normalised `fragment` is non-empty and occurs exactly once in the normalised `text`. Overlapping occurrences and occurrences inside a longer word count, so it asks whether a fragment is unambiguous, not whether `find_passage` would match it. `TypeError` for a non-string |
| `split_at_ellipses(quote)` *(0.14.0)* | The pieces of `quote` between its ellipses (`…`, or three or more full stops, alone, mixed or bracketed as `[...]` / `(…)`), each trimmed of whitespace and of the comma, semicolon, colon or bracket half an ellipsis leaves beside it; `[]` when there is no ellipsis. `bmlib.quality.verify_quotes` locates a quote that is not in the paper whole piece by piece with it: found when every piece of at least `ELLIPSIS_PIECE_MIN_WORDS` (3) words (by `count_words`, a character of a script without spaces a word) is, contradicted when any piece is |

This section applies to the Rust crate too: `bmlib::citations::find_passage` returns the same span and the same similarity as Python, held to it by the shared fixture `tests/fixtures/passage_match.json` and a differential oracle, for text whose code points both Unicode versions assign (Rust's tables are newer than Python's, and a character assigned since can fold differently). In Rust the span is `Option<PassageSpan>` (`start`, `end`, `text`) and its offsets are `char` indices (Unicode code points, as Python's string indices), not byte offsets; an invalid `min_similarity` (or NaN) is an `Err(InvalidSimilarity)`; `contradiction` is an `Option<PassageContradiction>` (`as_str()` gives Python's value), and the word lists are `&[&str]` constants of the same names, held equal to Python's by the oracle.

The Rust manual's [citations page](../../rust/bmlib/docs/manual/citations.md) has a compiled example.

## Differences from bmlibrarian

*(0.12.0)* `find_passage` came from bmlibrarian's `utils/passage_match.py` with one behaviour change: upstream accepted an exact match that started or ended inside a word or inside one source character (`HR 0.9` in `HR 0.95`, `=` in `≠`), and bmlib does not (see above). The rest of this section is about the 2026-08 port of the citation markers and reference builder.

The port is output-faithful to upstream's code, with six defects fixed (each carries a named regression test) and the app-editor pieces left behind. Full reasoning: `docs/superpowers/specs/2026-08-06-citations-port-design.md`.

- `DocumentMetadata.from_dict()` no longer shatters a semicolon-separated author string of inverted names (`"Smith, John; Doe, Jane"` was four authors upstream). A *lone* inverted name as a bare string (`"Smith, John"`, no semicolon) is inherently ambiguous and still splits into two authors — pass `authors` as a list when exactness matters.
- `validate_citation_marker()` validates the whole string; upstream anchored only the start, so trailing junk validated.
- Author–date styles get author–date inline citations; upstream replaced markers with `[N]` in every style.
- APA/Chicago author blocks no longer double the terminal period (`"Williams, B.."`).
- A whitespace-only author entry no longer crashes reference formatting (upstream raised `IndexError` in every style); blank entries are dropped, and an all-blank list reads "Unknown author".
- *(0.11.0)* **The inline citation and the label drop blank entries too** (issue #296). They counted the raw list, so `["John Smith", "Anna Johnson", "   "]` read `(Smith et al., 2023)` beside a reference naming two, and `["   ", "Anna Johnson"]` read `(Unknown & Johnson, 2023)` with the label `Unknown2023` — which `create_citation_marker()` writes into stored text. All of it was upstream-faithful — upstream counted the raw list in all three cases — `(Smith et al., 2023)`, `(Unknown & Johnson, 2023)` and, for a blank second author, `(Smith & Unknown, 2023)` — and crashed only in `format_reference`, for a blank in any position — and was decided in favour of one author list per document. `from_dict()` now drops a `None` or blank entry from a *list* as it always did from a string, since a `None` entry otherwise raised `AttributeError` out of every reference renderer and every author–date inline one; and it reads a `None` *list* (a NULL column) as no authors, where those renderers raised `TypeError`.
- The stateless parser class became module functions; `Citation` compares by all fields (upstream: by `document_id` alone); `WritingDocument`, `DocumentVersion`, `document_store`, and the editor/autosave constants were not ported.
