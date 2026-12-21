#!/usr/bin/env python3
# bmlib — shared library for biomedical literature tools
# Copyright (C) 2024-2026 Dr Horst Herb
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Count the section headings that papers in languages other than English print.

Issue #932: every pattern in ``SectionSegmenter.SECTION_PATTERNS`` is English,
so ``assess_full_text`` never finds *Methods* in a paper headed 方法 or
Methoden. This walk gives the table its other languages' rows from real
papers rather than from a dictionary.

**The unit is an article** whose root ``<article>`` carries an ``xml:lang``
other than ``en`` (no attribute is read as English, JATS's default). For each,
the titles of the ``<sec>`` elements directly under ``<body>`` and of each
``<ref-list>`` (a reference list's heading) are counted once per article,
lowercased and with white space collapsed, by the article's language. Nested
``<sec>`` titles are left out: the IMRaD headings the table needs are the
top-level ones, and a subsection's heading is the paper's own wording.

Each artifact is a directory of ``.xml``/``.nxml`` files or a tar of them (a
PMC OA package). The output is JSON on standard output: per language, the
article count and every heading with the number of articles printing it and
up to three of their file names. The exit status is non-zero when any
artifact had a non-English document that would not parse, or held no document
at all, so a run that measured nothing does not print zeros at exit 0.

Usage (from the repository root)::

    .venv/bin/python scripts/measure_heading_languages.py \\
        ~/pmc_archive/packages/oa_comm_xml.PMC000xxxxxx.baseline.2025-06-26.tar.gz \\
        > headings.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tarfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

#: How many bytes of a document are searched for the root's ``xml:lang``. The
#: root tag of every PMC deposit opens within its first kilobytes (after the
#: XML declaration and the DOCTYPE).
HEAD_BYTES = 4096

#: How many file names are kept per heading, as examples to open by hand.
EXAMPLES_PER_HEADING = 3

_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
_ROOT_LANG_RE = re.compile(rb"<article\b[^>]*?\bxml:lang\s*=\s*[\"']([^\"']+)[\"']", re.DOTALL)
_SPACE_RE = re.compile(r"\s+")


def documents(artifact: Path) -> Iterator[tuple[str, bytes]]:
    """Yield ``(name, bytes)`` for every JATS document in *artifact*."""
    if artifact.is_dir():
        for path in sorted(artifact.rglob("*")):
            if path.suffix in {".xml", ".nxml"} and path.is_file():
                yield str(path.relative_to(artifact)), path.read_bytes()
        return
    with tarfile.open(artifact, "r|*") as tar:
        for member in tar:
            if not member.isfile() or not member.name.endswith((".xml", ".nxml")):
                continue
            handle = tar.extractfile(member)
            if handle is not None:
                yield member.name, handle.read()


def root_language(head: bytes) -> str:
    """The ``xml:lang`` of the ``<article>`` opening in *head*, lowercased; ``en`` if none."""
    found = _ROOT_LANG_RE.search(head)
    return found.group(1).decode("ascii", "replace").strip().lower() if found else "en"


def heading_text(element: ET.Element | None) -> str:
    """*element*'s whole text, lowercased, white space collapsed; ``""`` for none."""
    if element is None:
        return ""
    return _SPACE_RE.sub(" ", "".join(element.itertext())).strip().lower()


def article_headings(root: ET.Element) -> set[str]:
    """The top-level body ``<sec>`` titles and the ``<ref-list>`` titles of one article."""
    found: set[str] = set()
    body = root.find("body")
    if body is not None:
        for sec in body.findall("sec"):
            found.add(heading_text(sec.find("title")))
    for ref_list in root.iter("ref-list"):
        found.add(heading_text(ref_list.find("title")))
    found.discard("")
    return found


def measure(artifacts: list[Path]) -> tuple[dict[str, object], int]:
    """Walk *artifacts*; return the JSON-ready tally and the number of faults."""
    articles: Counter[str] = Counter()
    headings: dict[str, Counter[str]] = defaultdict(Counter)
    examples: dict[tuple[str, str], list[str]] = defaultdict(list)
    faults = 0
    for artifact in artifacts:
        seen = 0
        for name, data in documents(artifact):
            seen += 1
            language = root_language(data[:HEAD_BYTES])
            if language == "en":
                continue
            try:
                root = ET.fromstring(data)
            except ET.ParseError as err:
                faults += 1
                print(f"{artifact.name}: {name}: {err}", file=sys.stderr)
                continue
            # The regex read the head; the parse is the authority.
            language = (root.get(_XML_LANG) or "en").strip().lower()
            if language == "en":
                continue
            articles[language] += 1
            for heading in article_headings(root):
                headings[language][heading] += 1
                kept = examples[(language, heading)]
                if len(kept) < EXAMPLES_PER_HEADING:
                    kept.append(name)
        if seen == 0:
            faults += 1
            print(f"{artifact}: no document", file=sys.stderr)
    tally: dict[str, object] = {
        language: {
            "articles": count,
            "headings": [
                {"heading": h, "articles": n, "examples": examples[(language, h)]}
                for h, n in headings[language].most_common()
            ],
        }
        for language, count in articles.most_common()
    }
    return tally, faults


def main() -> int:
    """Parse the arguments, run the walk and print its JSON."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("artifacts", nargs="+", type=Path)
    tally, faults = measure(parser.parse_args().artifacts)
    json.dump(tally, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
