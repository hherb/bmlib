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

"""The shared JATS encoding contract (#762): bytes decoded as expat decodes them, six names."""

from __future__ import annotations

import codecs
import json
import xml.sax
from pathlib import Path
from typing import Any

import pytest

from bmlib.fulltext.jats_parser import JATSParser, _refused_encoding

_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "jats_encodings.json").read_text(encoding="utf-8")
)
_BOMS = {
    "": b"",
    "utf-8": codecs.BOM_UTF8,
    "utf-16-le": codecs.BOM_UTF16_LE,
    "utf-16-be": codecs.BOM_UTF16_BE,
}


def _document(case: dict[str, Any]) -> bytes:
    text = (case["declaration"] or "") + _FIXTURE["template"].replace("{title}", case["title"])
    return _BOMS[case["bom"]] + text.encode(case["encode"])


@pytest.mark.parametrize("case", _FIXTURE["cases"], ids=lambda c: c["name"])
def test_contract_case(case: dict[str, Any]) -> None:
    parser = JATSParser(_document(case))
    if case["expect"].get("refused"):
        # One type for every refusal, the fault name Rust's tiers record too.
        with pytest.raises(xml.sax.SAXParseException):
            parser.parse()
    else:
        assert parser.parse().title == case["expect"]["title"]


@pytest.mark.parametrize("case", _FIXTURE["cases"], ids=lambda c: c["name"])
def test_contract_refused_encoding(case: dict[str, Any]) -> None:
    """The name the library's identifier check fails closed on (#849), or none."""
    assert _refused_encoding(_document(case)) == case["expect"].get("refused_encoding")


def test_the_fixture_keeps_its_cases() -> None:
    assert len(_FIXTURE["cases"]) >= 35
    assert sum("refused_encoding" in c["expect"] for c in _FIXTURE["cases"]) >= 9


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xfe<\x00a\x00/\x00>\x00\x00",  # an odd byte count
        b"\xff\xfe\x00\xd8<\x00a\x00/\x00>\x00",  # a lone high surrogate (U+D800)
    ],
)
def test_utf16_bytes_that_do_not_decode_are_refused(data: bytes) -> None:
    """The twin of Rust's test of the same name: expat refuses both."""
    with pytest.raises(xml.sax.SAXParseException):
        JATSParser(data).parse()


def test_a_refused_name_is_refused_before_expat_reads_it() -> None:
    """Expat would read a Python codec's name through the codec; the refusal says why."""
    data = b'<?xml version="1.0" encoding="latin1"?><article><body><p>Caf\xe9</p></body></article>'
    with pytest.raises(xml.sax.SAXParseException, match="latin1"):
        JATSParser(data).parse()


@pytest.mark.parametrize(
    "data",
    [
        b"<article><body><?XmL x?><p>x</p></body></article>",
        b"<article><body><p>x</p></body></article><?Xml x?>",
    ],
)
def test_a_processing_instruction_named_xml_is_refused_anywhere(data: bytes) -> None:
    """The twin of Rust's test of the same name (#850): expat refuses the target in any case."""
    with pytest.raises(xml.sax.SAXParseException):
        JATSParser(data).parse()
