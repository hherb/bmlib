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

"""Tests for ``scripts/measure_heading_languages.py`` (issue #932's instrument)."""

from __future__ import annotations

import importlib.util
import sys
import tarfile
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "measure_heading_languages.py"
_spec = importlib.util.spec_from_file_location("bmlib_heading_language_survey", _PATH)
if _spec is None or _spec.loader is None:  # pragma: no cover - the script is in-tree
    raise ImportError(f"cannot load the instrument from {_PATH}")
survey = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = survey
_spec.loader.exec_module(survey)


def article(lang: str | None, *titles: str, ref_title: str = "", nested: str = "") -> bytes:
    """A JATS article in *lang* whose body has a top-level ``<sec>`` per title."""
    attr = f' xml:lang="{lang}"' if lang else ""
    inner = f"<sec><title>{nested}</title></sec>" if nested else ""
    secs = "".join(f"<sec><title>{t}</title><p>x</p>{inner}</sec>" for t in titles)
    refs = f"<back><ref-list><title>{ref_title}</title></ref-list></back>" if ref_title else ""
    return f'<?xml version="1.0"?><article{attr}><body>{secs}</body>{refs}</article>'.encode()


class TestRootLanguage:
    def test_the_attribute_is_read_and_lowercased(self) -> None:
        assert survey.root_language(article("DE", "Methoden")) == "de"

    def test_no_attribute_is_english(self) -> None:
        assert survey.root_language(article(None, "Methods")) == "en"


class TestMeasure:
    def test_top_level_headings_are_counted_once_per_article(self, tmp_path: Path) -> None:
        first = article(
            "de", "Methoden", "  Ergebnisse ", "Methoden", ref_title="Literatur", nested="Statistik"
        )
        (tmp_path / "a.xml").write_bytes(first)
        (tmp_path / "b.nxml").write_bytes(article("de", "Methoden"))
        (tmp_path / "c.xml").write_bytes(article("en", "Methods"))
        tally, faults = survey.measure([tmp_path])
        assert faults == 0
        assert set(tally) == {"de"}
        de = tally["de"]
        assert de["articles"] == 2
        counts = {h["heading"]: h["articles"] for h in de["headings"]}
        # Nested <sec> titles are not counted; white space is collapsed.
        assert counts == {"methoden": 2, "ergebnisse": 1, "literatur": 1}

    def test_a_tar_package_is_read(self, tmp_path: Path) -> None:
        member = tmp_path / "PMC1.xml"
        member.write_bytes(article("zh", "结果"))
        package = tmp_path / "p.tar.gz"
        with tarfile.open(package, "w:gz") as tar:
            tar.add(member, arcname="PMC000xxxxxx/PMC1.xml")
        tally, faults = survey.measure([package])
        assert (faults, tally["zh"]["headings"][0]["heading"]) == (0, "结果")

    def test_an_unparseable_document_and_an_empty_artifact_are_faults(self, tmp_path: Path) -> None:
        (tmp_path / "full").mkdir()
        (tmp_path / "full" / "bad.xml").write_bytes(b'<article xml:lang="fr"><body>')
        (tmp_path / "empty").mkdir()
        _, faults = survey.measure([tmp_path / "full", tmp_path / "empty"])
        assert faults == 2

    def test_the_parse_decides_the_language_and_lowercases_it(self, tmp_path: Path) -> None:
        """The head regex is a filter; the parsed attribute files the article."""
        (tmp_path / "a.xml").write_bytes(article("DE", "Methoden"))
        tally, _ = survey.measure([tmp_path])
        assert set(tally) == {"de"}


class TestMain:
    def test_a_fault_exits_non_zero_and_a_clean_run_zero(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "empty").mkdir()
        (tmp_path / "good").mkdir()
        (tmp_path / "good" / "a.xml").write_bytes(article("fr", "Résultats"))
        monkeypatch.setattr(sys, "argv", ["measure", str(tmp_path / "empty")])
        assert survey.main() == 1
        monkeypatch.setattr(sys, "argv", ["measure", str(tmp_path / "good")])
        assert survey.main() == 0
        assert '"résultats"' in capsys.readouterr().out
