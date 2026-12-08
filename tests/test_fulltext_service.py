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

"""Tests for bmlib.fulltext.service."""

import contextlib
import copy
import errno
import importlib.metadata
import json
import logging
import os
import pickle
import pkgutil
import subprocess
import sys
from pathlib import Path
from typing import get_args
from unittest.mock import MagicMock, Mock, patch

import httpx
import pytest

import bmlib.fulltext
from bmlib.fulltext.cache import FullTextCache
from bmlib.fulltext.jats_parser import RENDERER_VERSION
from bmlib.fulltext.models import (
    ContentKind,
    FullTextResult,
    FullTextSourceEntry,
    PmcOpenDataRecord,
)
from bmlib.fulltext.pdf_converter import ConversionResult, PDFErrorKind
from bmlib.fulltext.service import (
    _CONTENT_RANK,
    NCBI_IDCONV_URL,
    PDF_BESIDE_JATS_ATTEMPTS,
    PDF_RETRY_DELAY,
    PDF_SEEK_AGAIN_LIMIT,
    PMC_OPEN_DATA_BASE,
    FullTextError,
    FullTextExhaustedError,
    FullTextService,
    FullTextUnavailableError,
    _extract_free_pdf_url,
    _is_text,
    _latest_open_data_version,
    _normalise_doi,
    _normalise_pmc_id,
    _normalise_pmid,
    _sanitize_identifier,
    _TierFailures,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _idconv_miss() -> MagicMock:
    """NCBI's ID Converter with no record for the identifier."""
    resp = MagicMock()
    resp.status_code = 200
    resp.content = json.dumps({"status": "ok", "records": []}).encode()
    return resp


def _ncbi_miss() -> MagicMock:
    """NCBI's efetch with nothing for this PMC ID."""
    resp = MagicMock()
    resp.status_code = 404
    return resp


def _open_data_miss() -> MagicMock:
    """PMC's Open Data bucket listing no version of this PMC ID (#751)."""
    resp = MagicMock()
    resp.status_code = 200
    resp.content = (FIXTURES / "pmc_open_data_absent.xml").read_bytes()
    return resp


class TestFetchEuropePMC:
    def test_success(self):
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = xml_data

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=mock_response):
            result = service.fetch_fulltext(pmc_id="PMC123", doi=None, pmid="456")

        assert result.source == "europepmc"
        assert result.html is not None
        assert "<h1>" in result.html

    def test_404_falls_through(self):
        mock_404 = MagicMock()
        mock_404.status_code = 404
        # Search for PDF render URL (returns no free PDF)
        mock_search_no_pdf = MagicMock()
        mock_search_no_pdf.status_code = 200
        mock_search_no_pdf.content = json.dumps(
            {"resultList": {"result": [{"pmcid": "PMC123", "inEPMC": "Y"}]}}
        ).encode()
        mock_unpaywall_404 = MagicMock()
        mock_unpaywall_404.status_code = 404

        service = FullTextService(email="test@example.com")
        # PMC XML 404 -> NCBI 404 -> Open Data none -> search (no PDF) -> Unpaywall 404 -> DOI
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                mock_404,
                _ncbi_miss(),
                _open_data_miss(),
                mock_search_no_pdf,
                mock_unpaywall_404,
            ],
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test", pmid="456")

        assert result.source == "doi"
        assert result.web_url == "https://doi.org/10.1/test"


class TestDiscoverPMCID:
    def test_discovers_pmc_id_from_doi(self):
        """When no PMC ID given, search Europe PMC by DOI and fetch fulltext."""
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()

        # Search response: paper is in EPMC with a PMCID
        mock_search = MagicMock()
        mock_search.status_code = 200
        mock_search.content = json.dumps(
            {"resultList": {"result": [{"pmcid": "PMC999", "inEPMC": "Y", "doi": "10.1/test"}]}}
        ).encode()

        # Fulltext XML response
        mock_xml = MagicMock()
        mock_xml.status_code = 200
        mock_xml.content = xml_data

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", side_effect=[mock_search, mock_xml]):
            result = service.fetch_fulltext(pmc_id=None, doi="10.1/test", pmid="")

        assert result.source == "europepmc"
        assert result.html is not None

    def test_discovers_pmc_id_from_pmid(self):
        """When no PMC ID or DOI, search Europe PMC by PMID."""
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()

        mock_search = MagicMock()
        mock_search.status_code = 200
        mock_search.content = json.dumps(
            {"resultList": {"result": [{"pmcid": "PMC888", "inEPMC": "Y"}]}}
        ).encode()
        mock_xml = MagicMock()
        mock_xml.status_code = 200
        mock_xml.content = xml_data

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", side_effect=[mock_search, mock_xml]):
            result = service.fetch_fulltext(pmc_id=None, doi=None, pmid="12345")

        assert result.source == "europepmc"

    def test_not_in_epmc_falls_through(self):
        """Paper found in search but not in EPMC -> skip to Unpaywall."""
        mock_search = MagicMock()
        mock_search.status_code = 200
        mock_search.content = json.dumps(
            {"resultList": {"result": [{"pmcid": None, "inEPMC": "N", "doi": "10.1/test"}]}}
        ).encode()
        mock_unpaywall_404 = MagicMock()
        mock_unpaywall_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[mock_search, _idconv_miss(), mock_unpaywall_404],
        ):
            result = service.fetch_fulltext(pmc_id=None, doi="10.1/test", pmid="")

        assert result.source == "doi"
        assert result.web_url == "https://doi.org/10.1/test"


class TestFetchUnpaywall:
    def test_success(self):
        mock_pmc_404 = MagicMock()
        mock_pmc_404.status_code = 404

        # Search for PDF render URL (returns no free PDF)
        mock_search_no_pdf = MagicMock()
        mock_search_no_pdf.status_code = 200
        mock_search_no_pdf.content = json.dumps(
            {"resultList": {"result": [{"pmcid": "PMC123", "inEPMC": "Y"}]}}
        ).encode()

        unpaywall_json = {
            "best_oa_location": {
                "url_for_pdf": "https://example.com/paper.pdf",
                "url": "https://example.com/paper",
                "host_type": "publisher",
                "license": "cc-by",
            }
        }
        mock_unpaywall = MagicMock()
        mock_unpaywall.status_code = 200
        mock_unpaywall.content = json.dumps(unpaywall_json).encode()

        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                mock_pmc_404,
                _ncbi_miss(),
                _open_data_miss(),
                mock_search_no_pdf,
                mock_unpaywall,
            ],
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test", pmid="456")

        assert result.source == "unpaywall"
        assert result.pdf_url == "https://example.com/paper.pdf"


class TestFetchDOIFallback:
    def test_no_pmc_no_unpaywall(self):
        # No PMC ID -> discovery search returns no match -> Unpaywall fails -> DOI fallback
        mock_search_empty = MagicMock()
        mock_search_empty.status_code = 200
        mock_search_empty.content = json.dumps({"resultList": {"result": []}}).encode()
        mock_unpaywall_404 = MagicMock()
        mock_unpaywall_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[mock_search_empty, _idconv_miss(), mock_unpaywall_404],
        ):
            result = service.fetch_fulltext(pmc_id=None, doi="10.1/test", pmid="456")
        assert result.source == "doi"
        assert result.web_url == "https://doi.org/10.1/test"

    def test_no_identifiers(self):
        service = FullTextService(email="test@example.com")
        with pytest.raises(FullTextError):
            service.fetch_fulltext(pmc_id=None, doi=None, pmid="")


class TestKnownSources:
    def test_jats_xml_source_tried_first(self):
        """When fulltext_sources contains XML, fetch and parse it."""
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = xml_data

        sources = [
            FullTextSourceEntry(
                url="https://medrxiv.org/paper.pdf", format="pdf", source="medrxiv"
            ),
            FullTextSourceEntry(url="https://medrxiv.org/jats.xml", format="xml", source="medrxiv"),
        ]

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=mock_response):
            result = service.fetch_fulltext(fulltext_sources=sources)

        assert result.source == "medrxiv"
        assert result.html is not None
        assert "<h1>" in result.html

    def test_xml_fails_falls_to_pdf(self):
        """If XML fetch fails, PDF source should be returned."""
        mock_fail = MagicMock()
        mock_fail.status_code = 500

        sources = [
            FullTextSourceEntry(url="https://biorxiv.org/jats.xml", format="xml", source="biorxiv"),
            FullTextSourceEntry(
                url="https://biorxiv.org/paper.pdf", format="pdf", source="biorxiv"
            ),
        ]

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=mock_fail):
            result = service.fetch_fulltext(fulltext_sources=sources, doi="10.1/test")

        assert result.pdf_url == "https://biorxiv.org/paper.pdf"

    def test_all_known_fail_falls_to_europepmc(self):
        """If all known sources fail, existing discovery chain runs."""
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()
        mock_fail = MagicMock()
        mock_fail.status_code = 500
        mock_epmc = MagicMock()
        mock_epmc.status_code = 200
        mock_epmc.content = xml_data

        sources = [
            FullTextSourceEntry(url="https://broken.org/jats.xml", format="xml", source="broken"),
        ]

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", side_effect=[mock_fail, mock_epmc]):
            result = service.fetch_fulltext(
                fulltext_sources=sources,
                pmc_id="PMC123",
            )

        assert result.source == "europepmc"

    def test_no_sources_backwards_compatible(self):
        """Without fulltext_sources, existing behavior is unchanged."""
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = xml_data

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=mock_response):
            result = service.fetch_fulltext(pmc_id="PMC123")

        assert result.source == "europepmc"

    def test_html_source_returns_web_url(self):
        """An html source with nothing else to try is the link, and is not fetched."""
        sources = [
            FullTextSourceEntry(
                url="https://pmc.ncbi.nlm.nih.gov/PMC123/", format="html", source="pmc"
            ),
        ]

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get") as http_get:
            result = service.fetch_fulltext(fulltext_sources=sources)

        assert result.source == "pmc"
        assert result.web_url == "https://pmc.ncbi.nlm.nih.gov/PMC123/"
        assert http_get.call_count == 0

    def test_an_html_source_does_not_stop_the_pmc_tier(self):
        # #579: an html entry used to return at once, so PubMed's doi.org link
        # beat Europe PMC's full text for every record carrying a DOI.
        served = MagicMock(status_code=200, content=(FIXTURES / "sample_article.xml").read_bytes())
        sources = [
            FullTextSourceEntry(url="https://doi.org/10.1/x", format="html", source="publisher"),
        ]

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=served):
            result = service.fetch_fulltext(fulltext_sources=sources, pmc_id="PMC123")

        assert result.source == "europepmc"
        assert result.web_url is None
        assert result.html

    def test_an_html_source_is_the_link_when_nothing_else_serves(self, caplog):
        sources = [FullTextSourceEntry(url="https://ex/page", format="html", source="pmc")]

        service = FullTextService(email="test@example.com")
        with (
            patch.object(service, "_http_get", return_value=MagicMock(status_code=500)) as http_get,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(fulltext_sources=sources, doi="10.1/x")

        assert any(
            r.getMessage().startswith(
                "No full text found for doi=10.1/x pmid= — nothing was retrieved;"
            )
            for r in caplog.records
        )

        assert http_get.call_count > 0  # the tiers after Tier 0 were asked
        # The caller's link, ahead of Tier 3's https://doi.org/10.1/x.
        assert (result.source, result.web_url) == ("pmc", "https://ex/page")

    def test_the_first_html_source_is_the_one_held(self):
        sources = [
            FullTextSourceEntry(url="https://ex/first", format="html", source="a"),
            FullTextSourceEntry(url="https://ex/second", format="html", source="b"),
        ]

        service = FullTextService(email="test@example.com")
        result = service.fetch_fulltext(fulltext_sources=sources)

        assert (result.source, result.web_url) == ("a", "https://ex/first")

    def test_a_held_link_rides_on_a_held_abstract(self):
        bodyless = MagicMock(
            status_code=200, content=(FIXTURES / "abstract_only_article.xml").read_bytes()
        )
        sources = [
            FullTextSourceEntry(url="https://ex/page", format="html", source="pmc"),
            FullTextSourceEntry(url="https://ex/jats.xml", format="xml", source="medrxiv"),
        ]

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=bodyless):
            result = service.fetch_fulltext(fulltext_sources=sources)

        assert result.content_kind == "abstract"
        assert result.web_url == "https://ex/page"
        # The abstract's own source; the link's ("pmc") was stamped on it before #579.
        assert result.source == "medrxiv"

    def test_a_pdf_source_that_fails_does_not_stop_the_pmc_tier(self, tmp_path):
        # #739: a pdf entry returned at once even when its download failed, so
        # a publisher's 403 (MDPI's) hid the JATS Europe PMC serves.
        jats = MagicMock(status_code=200, content=(FIXTURES / "sample_article.xml").read_bytes())

        def served(url, *args, **kwargs):
            return MagicMock(status_code=403) if url == "https://pub/x.pdf" else jats

        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(service, "_http_get", side_effect=served) as http_get:
            result = service.fetch_fulltext(
                fulltext_sources=sources, pmc_id="PMC123", identifier="10.1/x"
            )

        assert http_get.call_args_list[0].args[0] == "https://pub/x.pdf"  # it was tried
        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        # What was learnt of the PDF rides on the JATS.
        assert (result.pdf_url, result.pdf_download_failure) == ("https://pub/x.pdf", "http-403")
        assert result.file_path is None

    def test_a_saved_pdf_source_rides_on_the_jats_found_after_it(self, tmp_path):
        # #739: JATS is what gets processed, the PDF what gets shown, so a
        # saved PDF no longer ends the search for JATS.
        jats = MagicMock(status_code=200, content=(FIXTURES / "sample_article.xml").read_bytes())
        pdf = MagicMock(status_code=200, content=TestCacheIntegration.PDF_MAGIC)

        def served(url, *args, **kwargs):
            return pdf if url == "https://pub/x.pdf" else jats

        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", side_effect=served):
            result = service.fetch_fulltext(
                fulltext_sources=sources, pmc_id="PMC123", identifier="10.1/x"
            )

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert result.jats_xml
        assert result.pdf_url == "https://pub/x.pdf"
        assert result.file_path is not None and result.file_path.endswith(".pdf")
        assert result.pdf_download_failure is None

        # A later lookup is served from the cache with both.
        with patch.object(service, "_http_get") as http_get:
            again = service.fetch_fulltext(identifier="10.1/x")
        http_get.assert_not_called()
        assert (again.source, again.content_kind) == ("cached", "fulltext")
        assert again.file_path == result.file_path

    def test_a_saved_pdf_source_is_the_answer_when_no_jats_is_found(self, tmp_path):
        pdf = MagicMock(status_code=200, content=TestCacheIntegration.PDF_MAGIC)

        def served(url, *args, **kwargs):
            return pdf if url == "https://pub/x.pdf" else MagicMock(status_code=404)

        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(service, "_http_get", side_effect=served) as http_get:
            result = service.fetch_fulltext(
                fulltext_sources=sources, pmc_id="PMC123", doi="10.1/x", identifier="10.1/x"
            )

        asked = [c.args[0] for c in http_get.call_args_list]
        assert any("PMC123" in url for url in asked)  # the JATS tiers ran
        assert not any("unpaywall" in url for url in asked)  # no second PDF sought
        assert (result.source, result.pdf_url) == ("publisher", "https://pub/x.pdf")
        assert result.file_path is not None

    def test_an_unreadable_pdf_beside_a_cached_jats_hit_costs_only_the_pdf(self, tmp_path, caplog):
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        cache.save_html("<p>Body</p>", _sanitize_identifier("10.1/x"))
        with (
            patch.object(cache, "get_pdf", side_effect=PermissionError("denied")),
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.html, result.file_path) == ("cached", "<p>Body</p>", None)
        assert any("Could not open the PDF cached beside" in r.getMessage() for r in caplog.records)

    def test_an_unreadable_pdf_beside_a_cached_jats_hit_is_moved_aside(self, tmp_path, caplog):
        # Left in place, it was warned about on every lookup for good, as
        # `_read_cached_jats`'s sibling case was before it quarantined (#545).
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        cache_id = _sanitize_identifier("10.1/x")
        cache.save_html("<p>Body</p>", cache_id)
        cache.save_pdf(TestCacheIntegration.PDF_MAGIC, cache_id)
        pdf_path = Path(cache.get_pdf(cache_id))
        pdf_path.unlink()
        pdf_path.mkdir()  # a directory standing where the PDF should be

        with caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"):
            first = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            second = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (first.source, first.file_path) == ("cached", None)
        assert (second.source, second.html, second.file_path) == ("cached", "<p>Body</p>", None)
        warned = [r for r in caplog.records if "Could not open the PDF cached beside" in r.message]
        assert len(warned) == 1
        assert pdf_path.with_name(f"{pdf_path.name}.corrupt").is_dir()

    def test_a_failed_pdf_source_is_the_answer_when_nothing_else_serves(self, tmp_path, caplog):
        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with (
            patch.object(service, "_http_get", return_value=MagicMock(status_code=403)),
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(fulltext_sources=sources, identifier="10.1/x")

        assert (result.source, result.pdf_url) == ("publisher", "https://pub/x.pdf")
        assert result.pdf_download_failure == "http-403"
        # Every tier came back empty-handed, so #67's summary is owed here too.
        assert any(
            r.getMessage().startswith(
                "No full text found for doi=None pmid= — returning the caller's PDF link, "
                "whose download failed (http-403);"
            )
            for r in caplog.records
        )

    def test_a_failed_pdf_source_outranks_a_later_tiers_failed_pdf(self, tmp_path):
        # Unpaywall's link is a landing page as often as not: its `not-a-pdf`
        # replaced the caller's own URL and 403, and is no better an answer.
        def served(url, *args, **kwargs):
            if url == "https://pub/x.pdf":
                return MagicMock(status_code=403)
            if url.startswith("https://api.unpaywall.org/"):
                reply = MagicMock(status_code=200)
                reply.content = json.dumps(
                    {"best_oa_location": {"url_for_pdf": "https://repo/land"}}
                ).encode()
                return reply
            if url == "https://repo/land":
                return MagicMock(status_code=200, content=b"<html>landing</html>")
            if url == NCBI_IDCONV_URL:
                return _idconv_miss()
            return MagicMock(status_code=404)

        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(service, "_http_get", side_effect=served) as http_get:
            result = service.fetch_fulltext(
                fulltext_sources=sources, doi="10.1/x", identifier="10.1/x"
            )

        assert "https://repo/land" in [c.args[0] for c in http_get.call_args_list]  # it was tried
        assert (result.source, result.pdf_url) == ("publisher", "https://pub/x.pdf")
        assert result.pdf_download_failure == "http-403"

    @staticmethod
    def _no_jats(render=None, unpaywall_pdf=None, saved=()):
        """An ``_http_get`` with no JATS anywhere: a search hit for PMC123, PDFs by URL."""

        def served(url, *args, **kwargs):
            if url in saved:
                return MagicMock(status_code=200, content=TestCacheIntegration.PDF_MAGIC)
            if "/search?" in url:
                hit = {"pmcid": "PMC123", "inEPMC": "Y"}
                if render:
                    hit["fullTextUrlList"] = {
                        "fullTextUrl": [
                            {
                                "site": "Europe_PMC",
                                "documentStyle": "pdf",
                                "availability": "Free",
                                "url": render,
                            }
                        ]
                    }
                reply = MagicMock(status_code=200)
                reply.content = json.dumps({"resultList": {"result": [hit]}}).encode()
                return reply
            if url.startswith("https://api.unpaywall.org/") and unpaywall_pdf:
                reply = MagicMock(status_code=200)
                reply.content = json.dumps(
                    {"best_oa_location": {"url_for_pdf": unpaywall_pdf}}
                ).encode()
                return reply
            return MagicMock(status_code=403 if url == "https://pub/x.pdf" else 404)

        return served

    def test_a_failed_pdf_source_gives_way_to_europe_pmcs_pdf(self, tmp_path):
        render = "https://europepmc.org/render/PMC123.pdf"
        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        served = self._no_jats(render=render, saved=(render,))
        with patch.object(service, "_http_get", side_effect=served):
            result = service.fetch_fulltext(
                fulltext_sources=sources, doi="10.1/x", identifier="10.1/x"
            )

        assert (result.source, result.pdf_url, result.pdf_download_failure) == (
            "europepmc_pdf",
            render,
            None,
        )
        assert result.file_path is not None

    def test_a_failed_pdf_source_outranks_europe_pmcs_failed_pdf(self, tmp_path):
        render = "https://europepmc.org/render/PMC123.pdf"
        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(service, "_http_get", side_effect=self._no_jats(render=render)) as get:
            result = service.fetch_fulltext(fulltext_sources=sources, pmid="123", identifier="123")

        assert render in [c.args[0] for c in get.call_args_list]  # it was tried, and 404'd
        assert (result.source, result.pdf_url) == ("publisher", "https://pub/x.pdf")
        assert result.pdf_download_failure == "http-403"

    def test_a_failed_pdf_source_gives_way_to_unpaywalls_pdf(self, tmp_path):
        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        served = self._no_jats(unpaywall_pdf="https://oa/x.pdf", saved=("https://oa/x.pdf",))
        with patch.object(service, "_http_get", side_effect=served):
            result = service.fetch_fulltext(
                fulltext_sources=sources, doi="10.1/x", identifier="10.1/x"
            )

        assert (result.source, result.pdf_url, result.pdf_download_failure) == (
            "unpaywall",
            "https://oa/x.pdf",
            None,
        )

    def test_a_saved_pdf_source_is_returned_before_europe_pmcs_pdf(self, tmp_path):
        render = "https://europepmc.org/render/PMC123.pdf"
        sources = [FullTextSourceEntry(url="https://pub/ok.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        served = self._no_jats(render=render, saved=("https://pub/ok.pdf", render))
        with patch.object(service, "_http_get", side_effect=served) as http_get:
            result = service.fetch_fulltext(
                fulltext_sources=sources, doi="10.1/x", identifier="10.1/x"
            )

        assert render not in [c.args[0] for c in http_get.call_args_list]
        assert (result.source, result.pdf_url) == ("publisher", "https://pub/ok.pdf")

    def test_tier0_stops_at_the_first_saved_pdf(self, tmp_path):
        pdf = MagicMock(status_code=200, content=TestCacheIntegration.PDF_MAGIC)
        sources = [
            FullTextSourceEntry(url="https://pub/first.pdf", format="pdf", source="a"),
            FullTextSourceEntry(url="https://pub/second.pdf", format="pdf", source="b"),
        ]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(service, "_http_get", return_value=pdf) as http_get:
            result = service.fetch_fulltext(fulltext_sources=sources, identifier="10.1/x")

        assert [c.args[0] for c in http_get.call_args_list] == ["https://pub/first.pdf"]
        assert (result.source, result.pdf_url) == ("a", "https://pub/first.pdf")

    def test_tier0_keeps_the_first_failure(self, tmp_path):
        def served(url, *args, **kwargs):
            return MagicMock(status_code=403 if url == "https://pub/first.pdf" else 503)

        sources = [
            FullTextSourceEntry(url="https://pub/first.pdf", format="pdf", source="a"),
            FullTextSourceEntry(url="https://pub/second.pdf", format="pdf", source="b"),
        ]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(service, "_http_get", side_effect=served) as http_get:
            result = service.fetch_fulltext(fulltext_sources=sources, identifier="10.1/x")

        assert "https://pub/second.pdf" in [c.args[0] for c in http_get.call_args_list]
        assert (result.source, result.pdf_download_failure) == ("a", "http-403")

    def test_a_saved_pdf_source_rides_on_jats_found_by_a_discovered_pmc_id(self, tmp_path):
        # A DOI-only caller, the common PubMed case: the search finds PMC123.
        jats = MagicMock(status_code=200, content=(FIXTURES / "sample_article.xml").read_bytes())
        no_jats = self._no_jats(saved=("https://pub/ok.pdf",))

        def served(url, *args, **kwargs):
            return jats if url.endswith("/PMC123/fullTextXML") else no_jats(url)

        sources = [FullTextSourceEntry(url="https://pub/ok.pdf", format="pdf", source="publisher")]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(service, "_http_get", side_effect=served):
            result = service.fetch_fulltext(
                fulltext_sources=sources, doi="10.1/x", identifier="10.1/x"
            )

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert result.pdf_url == "https://pub/ok.pdf"
        assert result.file_path is not None and result.file_path.endswith(".pdf")

    def test_a_later_pdf_source_is_tried_after_one_that_fails(self, tmp_path):
        def served(url, *args, **kwargs):
            if url == "https://pub/second.pdf":
                return MagicMock(status_code=200, content=TestCacheIntegration.PDF_MAGIC)
            return MagicMock(status_code=403)

        sources = [
            FullTextSourceEntry(url="https://pub/first.pdf", format="pdf", source="a"),
            FullTextSourceEntry(url="https://pub/second.pdf", format="pdf", source="b"),
        ]
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(service, "_http_get", side_effect=served):
            result = service.fetch_fulltext(fulltext_sources=sources, identifier="10.1/x")

        assert (result.source, result.pdf_url) == ("b", "https://pub/second.pdf")
        assert result.pdf_download_failure is None
        assert result.file_path is not None


class TestLatestOpenDataVersion:
    """``_latest_open_data_version``: the version a PMC Open Data listing names (#748)."""

    @staticmethod
    def _listing(*prefixes: str) -> str:
        """A ``delimiter=/`` listing for ``PMC123.``, naming *prefixes*."""
        common = "".join(f"<CommonPrefixes><Prefix>{p}</Prefix></CommonPrefixes>" for p in prefixes)
        return f"<ListBucketResult><Prefix>PMC123.</Prefix>{common}</ListBucketResult>"

    def test_the_largest_version_by_number(self):
        listing = self._listing("PMC123.1/", "PMC123.10/", "PMC123.2/")
        assert _latest_open_data_version(listing, "PMC123") == 10

    def test_another_article_whose_id_extends_this_one_is_not_read(self):
        assert _latest_open_data_version(self._listing("PMC1231.4/"), "PMC123") is None

    def test_an_empty_listing_names_no_version(self):
        # Its own <Prefix>PMC123.</Prefix> echo is no version.
        assert _latest_open_data_version(self._listing(), "PMC123") is None


# A key a record case deletes rather than sets (#752 review).
_DELETED = object()


class TestPmcOpenDataRecord:
    """``pmc_open_data_record``: a version's ``.json`` in PMC's Open Data bucket (#750)."""

    RECORD = json.loads((FIXTURES / "pmc_open_data_record.json").read_text(encoding="utf-8"))

    @staticmethod
    def _answers(*bodies: tuple[int, bytes]) -> list[MagicMock]:
        answers = []
        for status, body in bodies:
            answers.append(MagicMock(status_code=status, content=body))
        return answers

    def _lookup(self, *bodies: tuple[int, bytes]) -> tuple[object, list[str]]:
        urls: list[str] = []
        answers = iter(self._answers(*bodies))

        def get(url: str, **kwargs: object) -> MagicMock:
            urls.append(url)
            return next(answers)

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", side_effect=get):
            return service.pmc_open_data_record("123"), urls

    def _versions(self) -> tuple[int, bytes]:
        return 200, (FIXTURES / "pmc_open_data_versions.xml").read_bytes()

    def test_the_latest_versions_record_is_read(self):
        record, urls = self._lookup(self._versions(), (200, json.dumps(self.RECORD).encode()))
        assert record == PmcOpenDataRecord(
            pmc_id="PMC123",
            version=10,
            pmid="456",
            doi="10.1/open",
            is_retracted=False,
            is_pmc_openaccess=True,
            license_code="CC BY",
            xml_md5="c2c199fb4ed79ff17438764763676f71",
            pdf_md5="abe57a6643460397192ff69ffce75752",
        )
        assert urls[1] == f"{PMC_OPEN_DATA_BASE}/PMC123.10/PMC123.10.json"
        assert PmcOpenDataRecord.from_dict(record.to_dict()) == record

    @pytest.mark.parametrize(
        ("change", "field_name"),
        [
            ({"version": "10"}, "version"),
            ({"version": True}, "version"),
            ({"pmc_id": 123}, "pmc_id"),
            ({"pmid": 456}, "pmid"),
            ({"is_retracted": "false"}, "is_retracted"),
            ({"xml_md5": "ABC"}, "xml_md5"),
            ({"pdf_md5": "a" * 31}, "pdf_md5"),
        ],
    )
    def test_from_dict_refuses_to_guess(self, change, field_name):
        record, _ = self._lookup(self._versions(), (200, json.dumps(self.RECORD).encode()))
        with pytest.raises(ValueError, match=f"PmcOpenDataRecord: {field_name}$"):
            PmcOpenDataRecord.from_dict({**record.to_dict(), **change})

    @pytest.mark.parametrize("field_name", ["pmc_id", "pmid", "pdf_md5"])
    def test_from_dict_refuses_a_missing_field(self, field_name):
        record, _ = self._lookup(self._versions(), (200, json.dumps(self.RECORD).encode()))
        data = record.to_dict()
        del data[field_name]
        with pytest.raises(ValueError, match=f"PmcOpenDataRecord: {field_name}$"):
            PmcOpenDataRecord.from_dict(data)

    def test_no_version_is_no_record_and_one_request(self):
        record, urls = self._lookup((200, (FIXTURES / "pmc_open_data_absent.xml").read_bytes()))
        assert record is None
        assert urls == [f"{PMC_OPEN_DATA_BASE}/?list-type=2&prefix=PMC123.&delimiter=/"]

    def test_a_missing_record_is_no_record(self):
        assert self._lookup(self._versions(), (404, b""))[0] is None

    @pytest.mark.parametrize("status", [403, 500, 503])
    def test_a_record_answered_otherwise_is_a_failure(self, status):
        with pytest.raises(FullTextError, match=f"HTTP {status}"):
            self._lookup(self._versions(), (status, b""))

    @pytest.mark.parametrize(
        "body",
        [
            b"<html>",
            b"\xff",
            b"\xef\xbb\xbf{}",  # a BOM
            b'{"title": "\\ud800"}',  # a lone surrogate, in a field never read
            b'{"title": NaN}',
        ],
    )
    def test_a_record_that_is_not_json_is_a_failure(self, body):
        # Not JSON as serde_json reads it, so Rust refuses the same bodies (#572).
        with pytest.raises(FullTextError, match="is not JSON"):
            self._lookup(self._versions(), (200, body))

    def test_a_listing_that_is_not_one_is_a_failure(self):
        # Read as a listing, it would name no version: an absence (#752 review).
        with pytest.raises(FullTextError, match="is not a ListBucketResult"):
            self._lookup((200, b"<html>A proxy's page</html>"))

    _URL = "s3://pmc-oa-opendata/PMC123.10/PMC123.10.pdf?md5="
    _ANOTHER = " names another article or version"

    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            ({"pmcid": "PMC124"}, _ANOTHER),
            ({"version": 9}, _ANOTHER),
            ({"version": 11}, _ANOTHER),
            ({"version": -1}, _ANOTHER),
            ({"version": True}, ": unexpected version"),  # not 1, not "another version"
            ({"is_retracted": None}, ": unexpected is_retracted"),
            ({"is_retracted": "false"}, ": unexpected is_retracted"),
            ({"is_pmc_openaccess": 1}, ": unexpected is_pmc_openaccess"),
            ({"pmid": "456"}, ": unexpected pmid"),
            ({"pmid": True}, ": unexpected pmid"),
            ({"pmid": 0}, ": unexpected pmid"),
            ({"pmid": -5}, ": unexpected pmid"),
            ({"pmid": 2**64}, ": unexpected pmid"),  # past Rust's u64
            ({"doi": 10}, ": unexpected doi"),
            ({"license_code": ["CC BY"]}, ": unexpected license_code"),
            *(
                ({name: _DELETED}, f": no {name}")
                for name in (
                    "pmcid",
                    "version",
                    "pmid",
                    "doi",
                    "is_retracted",
                    "is_pmc_openaccess",
                    "license_code",
                    "xml_url",
                    "pdf_url",
                )
            ),
            (
                {"pdf_url": "s3://pmc-oa-opendata/PMC123.9/PMC123.9.pdf?md5=" + "a" * 32},
                ": unexpected pdf_url",
            ),
            (
                {"pdf_url": "s3://pmc-oa-opendata/PMC123.10/other.pdf?md5=" + "a" * 32},
                ": unexpected pdf_url",
            ),
            ({"pdf_url": "a" * 32}, ": unexpected pdf_url"),  # an md5 alone names no file
            ({"pdf_url": _URL + "A" * 32}, ": unexpected pdf_url"),
            ({"pdf_url": _URL + "a" * 31}, ": unexpected pdf_url"),
            ({"pdf_url": _URL + "a" * 33}, ": unexpected pdf_url"),
            ({"pdf_url": _URL + "a" * 32 + "&x=1"}, ": unexpected pdf_url"),
            ({"pdf_url": _URL[: -len("?md5=")]}, ": unexpected pdf_url"),
            ({"xml_url": _URL + "a" * 32}, ": unexpected xml_url"),
            ({"xml_url": 5}, ": unexpected xml_url"),
        ],
        ids=lambda case: repr(case)[:60],
    )
    def test_a_record_not_of_the_shape_read_is_refused(self, change, reason):
        record = {**self.RECORD, **change}
        record = {name: value for name, value in record.items() if value is not _DELETED}
        with pytest.raises(FullTextError) as refused:
            self._lookup(self._versions(), (200, json.dumps(record).encode()))
        assert str(refused.value).startswith(f"PMC Open Data record PMC123.10{reason}")

    def test_a_record_that_is_not_an_object_is_refused(self):
        with pytest.raises(FullTextError, match="is not an object"):
            self._lookup(self._versions(), (200, b"[]"))

    def test_absent_files_and_fields_left_null_are_none(self):
        record = {**self.RECORD, "pmid": None, "doi": None, "license_code": None}
        record |= {"pdf_url": None, "xml_url": None, "is_retracted": True}
        found, _ = self._lookup(self._versions(), (200, json.dumps(record).encode()))
        assert (found.pmid, found.doi, found.license_code) == (None, None, None)
        assert (found.pdf_md5, found.xml_md5, found.is_retracted) == (None, None, True)

    def test_a_malformed_pmc_id_makes_no_request(self):
        service = FullTextService(email="test@example.com")
        with (
            patch.object(service, "_http_get", side_effect=AssertionError("no request")),
            pytest.raises(FullTextError, match="Not a usable PMC ID"),
        ):
            service.pmc_open_data_record("PMC12a")


class TestPdfWithJats:
    """``fetch_pdf_with_jats``: JATS to process, a PDF to show (#739)."""

    RENDER = "https://europepmc.org/render/PMC123.pdf"
    JATS = (FIXTURES / "sample_article.xml").read_bytes()

    @classmethod
    def _route(cls, search_pmcid="PMC123", unpaywall_pdf=None, pdf_status=None, hit_doi=None):
        """An ``_http_get`` answering by URL: JATS for PMC123, a search hit, PDFs.

        PMC Open Data lists no article (#748), so the PDFs are Europe PMC's
        and Unpaywall's.
        """
        pdf_status = pdf_status or {}

        def answer(url, *args, **kwargs):
            if url.startswith(f"{PMC_OPEN_DATA_BASE}/?"):
                return MagicMock(status_code=200, content=b"<ListBucketResult></ListBucketResult>")
            if url in pdf_status:
                status = pdf_status[url]
                return MagicMock(status_code=status, content=TestCacheIntegration.PDF_MAGIC)
            if url.endswith("/PMC123/fullTextXML"):
                return MagicMock(status_code=200, content=cls.JATS)
            if "/search?" in url:
                hit = {"pmcid": search_pmcid, "inEPMC": "Y"}
                if hit_doi:
                    hit["doi"] = hit_doi
                hit["fullTextUrlList"] = {
                    "fullTextUrl": [
                        {
                            "site": "Europe_PMC",
                            "documentStyle": "pdf",
                            "availability": "Free",
                            "url": cls.RENDER,
                        }
                    ]
                }
                reply = MagicMock(status_code=200)
                reply.content = json.dumps({"resultList": {"result": [hit]}}).encode()
                return reply
            if url.startswith("https://api.unpaywall.org/") and unpaywall_pdf:
                reply = MagicMock(status_code=200)
                reply.content = json.dumps(
                    {"best_oa_location": {"url_for_pdf": unpaywall_pdf}}
                ).encode()
                return reply
            return MagicMock(status_code=404)

        return answer

    def _service(self, tmp_path, on):
        service = FullTextService(
            email="test@example.com",
            cache=FullTextCache(cache_dir=tmp_path),
            fetch_pdf_with_jats=on,
        )
        service.pdf_retry_delay = 0  # the backoff's schedule has its own test
        return service

    def _mark(self, tmp_path):
        return tmp_path / "jats" / f"{_sanitize_identifier('10.1/x')}.pdf-retry"

    def test_a_failure_that_may_pass_is_retried_with_doubling_waits(self, tmp_path):
        service = FullTextService(
            email="test@example.com",
            cache=FullTextCache(cache_dir=tmp_path),
            fetch_pdf_with_jats=True,
        )
        route = self._route(pdf_status={self.RENDER: 503})
        with (
            patch.object(service, "_http_get", side_effect=route) as http_get,
            patch("bmlib.fulltext.service.time.sleep") as sleep,
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        asked = [c.args[0] for c in http_get.call_args_list]
        assert asked.count(self.RENDER) == PDF_BESIDE_JATS_ATTEMPTS
        assert [c.args[0] for c in sleep.call_args_list] == [PDF_RETRY_DELAY, 2 * PDF_RETRY_DELAY]
        assert result.pdf_download_failure == "http-503"

    def test_a_final_failure_is_not_retried(self, tmp_path):
        service = self._service(tmp_path, on=True)
        route = self._route(pdf_status={self.RENDER: 403})
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        assert [c.args[0] for c in http_get.call_args_list].count(self.RENDER) == 1
        assert result.pdf_download_failure == "http-403"
        assert not self._mark(tmp_path).exists()  # a later hit seeks nothing

    def test_a_pdf_sought_again_and_saved_ends_the_mark(self, tmp_path):
        service = self._service(tmp_path, on=True)
        with patch.object(
            service, "_http_get", side_effect=self._route(pdf_status={self.RENDER: 503})
        ):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        assert self._mark(tmp_path).read_text(encoding="utf-8") == "PMC123\n0\n"

        with patch.object(
            service, "_http_get", side_effect=self._route(pdf_status={self.RENDER: 200})
        ):
            again = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        assert (again.source, again.pdf_download_failure) == ("cached", None)
        assert again.file_path is not None
        assert not self._mark(tmp_path).exists()

        with patch.object(service, "_http_get") as http_get:
            third = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        http_get.assert_not_called()
        assert third.file_path == again.file_path

    def test_a_hit_tries_once_and_the_mark_ends_after_its_limit(self, tmp_path):
        service = self._service(tmp_path, on=True)
        failing = self._route(pdf_status={self.RENDER: 503})
        with patch.object(service, "_http_get", side_effect=failing):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        for seeks in range(1, PDF_SEEK_AGAIN_LIMIT + 1):
            with patch.object(service, "_http_get", side_effect=failing) as http_get:
                hit = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
            assert [c.args[0] for c in http_get.call_args_list].count(self.RENDER) == 1
            assert (hit.source, hit.pdf_download_failure) == ("cached", "http-503")
            marked = self._mark(tmp_path).exists()
            assert marked == (seeks < PDF_SEEK_AGAIN_LIMIT), seeks
        with patch.object(service, "_http_get") as http_get:
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        http_get.assert_not_called()

    def test_a_marked_hit_that_can_try_nothing_keeps_the_mark(self, tmp_path):
        service = self._service(tmp_path, on=True)
        with patch.object(
            service, "_http_get", side_effect=self._route(pdf_status={self.RENDER: 503})
        ):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        # A mark naming no PMC ID, as a Tier 0 xml entry's JATS leaves it: a
        # PMC ID alone could be sought in PMC Open Data (#748).
        service.cache.save_pdf_retry("10.1/x", None, 0)
        before = self._mark(tmp_path).read_text(encoding="utf-8")
        with patch.object(service, "_http_get") as http_get:
            service.fetch_fulltext(identifier="10.1/x")  # no DOI or PMID to search by
        http_get.assert_not_called()
        assert self._mark(tmp_path).read_text(encoding="utf-8") == before

    def test_a_mark_that_cannot_be_written_is_warned_under_its_own_key(self, tmp_path, caplog):
        service = self._service(tmp_path, on=True)
        with (
            patch.object(
                service, "_http_get", side_effect=self._route(pdf_status={self.RENDER: 503})
            ),
            patch.object(FullTextCache, "save_pdf_retry", side_effect=PermissionError("ro")),
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        assert result.content_kind == "fulltext"
        messages = [r.getMessage() for r in caplog.records]
        assert any("Could not write the PDF mark" in m for m in messages)
        assert not any("nothing is being cached" in m for m in messages)

    def test_a_marked_hit_seeks_nothing_with_the_option_off(self, tmp_path):
        cache = FullTextCache(cache_dir=tmp_path)
        on = self._service(tmp_path, on=True)
        with patch.object(on, "_http_get", side_effect=self._route(pdf_status={self.RENDER: 503})):
            on.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        off = FullTextService(email="test@example.com", cache=cache)
        with patch.object(off, "_http_get") as http_get:
            result = off.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        http_get.assert_not_called()
        assert (result.source, result.file_path) == ("cached", None)
        assert self._mark(tmp_path).exists()  # kept for a service that has it on

    def test_an_unreadable_mark_is_removed_and_the_hit_served(self, tmp_path, caplog):
        service = self._service(tmp_path, on=True)
        with patch.object(service, "_http_get", side_effect=self._route()):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        self._mark(tmp_path).mkdir()  # a directory where the mark belongs

        with (
            patch.object(service, "_http_get") as http_get,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        http_get.assert_not_called()
        assert (result.source, result.content_kind) == ("cached", "fulltext")
        assert any("Could not read the PDF mark" in r.getMessage() for r in caplog.records)
        assert not self._mark(tmp_path).exists()

    @pytest.mark.parametrize("text", [b"PMC123\nx\n", b"\xff\n0\n"], ids=["count", "utf8"])
    def test_a_malformed_mark_is_removed_and_the_hit_served(self, tmp_path, text):
        service = self._service(tmp_path, on=True)
        with patch.object(service, "_http_get", side_effect=self._route()):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        self._mark(tmp_path).write_bytes(text)

        with patch.object(service, "_http_get") as http_get:
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        http_get.assert_not_called()
        assert (result.source, result.content_kind) == ("cached", "fulltext")
        assert not self._mark(tmp_path).exists()

    def test_a_marked_hit_whose_failure_is_now_final_ends_the_mark(self, tmp_path):
        service = self._service(tmp_path, on=True)
        with patch.object(
            service, "_http_get", side_effect=self._route(pdf_status={self.RENDER: 503})
        ):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        assert self._mark(tmp_path).exists()

        with patch.object(service, "_http_get", side_effect=self._route()):  # the PDF now 404s
            hit = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        assert (hit.source, hit.pdf_download_failure) == ("cached", "http-404")
        assert not self._mark(tmp_path).exists()

    def test_a_marked_hit_whose_search_answers_with_no_pdf_ends_the_mark(self, tmp_path):
        # No DOI, and the hit names another article: the search and PMC Open
        # Data's listing (#748) are the only requests, and both answered, so
        # the mark must not outlive them.
        service = self._service(tmp_path, on=True)
        with patch.object(service, "_http_get", side_effect=self._route()):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        service.cache.save_pdf_retry("10.1/x", "PMC123", 0)

        route = self._route(search_pmcid="PMC999")
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            hit = service.fetch_fulltext(pmc_id="PMC123", pmid="12345", identifier="10.1/x")

        asked = [c.args[0] for c in http_get.call_args_list]
        assert ["/search?" in url for url in asked] == [True, False]
        assert asked[1].startswith(PMC_OPEN_DATA_BASE)
        assert (hit.source, hit.pdf_download_failure) == ("cached", None)
        assert not self._mark(tmp_path).exists()

    def test_a_marked_hit_carries_its_search_faults(self, tmp_path):
        service = self._service(tmp_path, on=True)
        with patch.object(service, "_http_get", side_effect=self._route()):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        service.cache.save_pdf_retry("10.1/x", "PMC123", 0)

        with patch.object(service, "_http_get", side_effect=httpx.ConnectError("down")):
            hit = service.fetch_fulltext(pmc_id="PMC123", pmid="12345", identifier="10.1/x")

        assert (hit.source, hit.pdf_download_failure) == ("cached", "search-failed")
        assert hit.tier_faults == ["ConnectError", "ConnectError"]  # the search, Open Data
        assert self._mark(tmp_path).read_text(encoding="utf-8") == "PMC123\n1\n"

    def test_a_hit_that_cannot_count_itself_does_not_seek(self, tmp_path, caplog):
        service = self._service(tmp_path, on=True)
        failing = self._route(pdf_status={self.RENDER: 503})
        with patch.object(service, "_http_get", side_effect=failing):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        with (
            patch.object(service, "_http_get", side_effect=failing) as http_get,
            patch.object(FullTextCache, "save_pdf_retry", side_effect=PermissionError("ro")),
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            for _ in range(PDF_SEEK_AGAIN_LIMIT + 2):
                hit = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        http_get.assert_not_called()
        assert (hit.source, hit.content_kind) == ("cached", "fulltext")
        messages = [r.getMessage() for r in caplog.records]
        assert any("Could not write the PDF mark" in m for m in messages)

    def test_a_mark_that_cannot_be_removed_still_bounds_the_seeks(self, tmp_path, caplog):
        service = self._service(tmp_path, on=True)
        failing = self._route(pdf_status={self.RENDER: 503})
        with patch.object(service, "_http_get", side_effect=failing):
            service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")
        with (
            patch.object(service, "_http_get", side_effect=failing) as http_get,
            patch.object(FullTextCache, "delete_pdf_retry", side_effect=PermissionError("ro")),
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            for _ in range(PDF_SEEK_AGAIN_LIMIT + 3):
                service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        # The last seek would remove the mark, which fails, so it is not made.
        asked = [c.args[0] for c in http_get.call_args_list]
        assert asked.count(self.RENDER) == PDF_SEEK_AGAIN_LIMIT - 1
        messages = [r.getMessage() for r in caplog.records]
        assert any("Could not remove the PDF mark" in m and "stays in place" in m for m in messages)
        assert not any("Could not write the PDF mark" in m for m in messages)

    def test_a_failed_search_alone_is_said(self, tmp_path):
        # Unpaywall answers that it has no free PDF, which is no failure: the
        # search's 503 alone makes the result "search-failed".
        service = self._service(tmp_path, on=True)
        route = self._route()

        def answer(url, *args, **kwargs):
            if "/search?" in url:
                return MagicMock(status_code=503)
            return route(url)

        with patch.object(service, "_http_get", side_effect=answer):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        assert result.pdf_download_failure == "search-failed"
        assert self._mark(tmp_path).read_text(encoding="utf-8") == "PMC123\n0\n"

    def test_a_search_that_answered_with_a_bad_field_is_not_asked_again(self, tmp_path):
        # A non-string DOI is a fault recorded while the search answered, not
        # a failed search: its PDF is taken, and the search is not re-sent.
        service = self._service(tmp_path, on=True)
        route = self._route(hit_doi=12345, pdf_status={self.RENDER: 200})
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(pmid="12345", identifier="10.1/x")

        assert ["/search?" in c.args[0] for c in http_get.call_args_list].count(True) == 1
        assert (result.content_kind, result.pdf_download_failure) == ("fulltext", None)
        assert result.file_path is not None

    def test_it_is_off_by_default_and_jats_ends_the_search(self, tmp_path):
        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        assert service.fetch_pdf_with_jats is False
        route = self._route(pdf_status={self.RENDER: 200})
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        assert result.content_kind == "fulltext"
        assert (result.pdf_url, result.file_path) == (None, None)
        assert http_get.call_count == 1  # the JATS, nothing after it

    def test_on_europe_pmcs_pdf_of_the_same_article_rides_on_the_jats(self, tmp_path):
        service = self._service(tmp_path, on=True)
        route = self._route(pdf_status={self.RENDER: 200})
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert result.pdf_url == self.RENDER
        assert result.file_path is not None and result.file_path.endswith(".pdf")
        # Europe PMC's PDF ahead of Unpaywall's, which is not asked.
        assert not any("unpaywall" in c.args[0] for c in http_get.call_args_list)

    def test_on_another_articles_pdf_is_never_taken(self, tmp_path):
        # The search resolves the DOI to another PMC ID: its PDF is not this JATS's.
        service = self._service(tmp_path, on=True)
        route = self._route(search_pmcid="PMC999", pdf_status={self.RENDER: 200})
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x", identifier="10.1/x")

        assert self.RENDER not in [c.args[0] for c in http_get.call_args_list]
        assert result.content_kind == "fulltext"
        assert result.file_path is None

    def test_on_tier_1bs_search_is_not_asked_again(self, tmp_path):
        service = self._service(tmp_path, on=True)
        route = self._route(pdf_status={self.RENDER: 200})
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        asked = [c.args[0] for c in http_get.call_args_list]
        assert len([url for url in asked if "/search?" in url]) == 1
        assert (result.source, result.pdf_url) == ("europepmc", self.RENDER)

    def test_on_a_failed_unpaywall_lookup_is_recorded(self, tmp_path):
        sources = [FullTextSourceEntry(url="https://pub/x.xml", format="xml", source="publisher")]
        service = self._service(tmp_path, on=True)

        def answer(url, *args, **kwargs):
            if url == "https://pub/x.xml":
                return MagicMock(status_code=200, content=self.JATS)
            raise httpx.ConnectError("down")

        with patch.object(service, "_http_get", side_effect=answer):
            result = service.fetch_fulltext(
                fulltext_sources=sources, doi="10.1/x", identifier="10.1/x"
            )

        assert result.content_kind == "fulltext"
        assert result.tier_faults == ["ConnectError"]
        # Unpaywall's failure alone is a failed search (#744).
        assert result.pdf_download_failure == "search-failed"
        assert self._mark(tmp_path).read_text(encoding="utf-8") == "\n0\n"

        # A mark naming no PMC ID is sought again through Unpaywall alone.
        oa = "https://oa/x.pdf"
        route = self._route(unpaywall_pdf=oa, pdf_status={oa: 200})
        with patch.object(service, "_http_get", side_effect=route):
            hit = service.fetch_fulltext(
                fulltext_sources=sources, doi="10.1/x", identifier="10.1/x"
            )
        assert (hit.source, hit.pdf_download_failure, hit.pdf_url) == ("cached", None, oa)
        assert not self._mark(tmp_path).exists()

    def test_on_a_hit_seeks_a_known_pdf_source_again(self, tmp_path):
        sources = [
            FullTextSourceEntry(url="https://pub/x.xml", format="xml", source="publisher"),
            FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher"),
        ]
        service = self._service(tmp_path, on=True)

        def answer(status):
            def get(url, *args, **kwargs):
                if url == "https://pub/x.xml":
                    return MagicMock(status_code=200, content=self.JATS)
                if url == "https://pub/x.pdf":
                    return MagicMock(status_code=status, content=TestCacheIntegration.PDF_MAGIC)
                return MagicMock(status_code=404)

            return get

        with patch.object(service, "_http_get", side_effect=answer(503)):
            first = service.fetch_fulltext(fulltext_sources=sources, identifier="10.1/x")
        assert first.pdf_download_failure == "http-503"
        assert self._mark(tmp_path).exists()

        with patch.object(service, "_http_get", side_effect=answer(200)):
            hit = service.fetch_fulltext(fulltext_sources=sources, identifier="10.1/x")
        assert (hit.source, hit.pdf_download_failure) == ("cached", None)
        assert hit.file_path is not None
        assert not self._mark(tmp_path).exists()

    def test_on_a_pmc_id_only_the_id_converter_gave_takes_no_search_pdf(self, tmp_path):
        # The search hit names no PMC ID, so it never resolved to the one the
        # JATS came from: the ID Converter's answer is not the search's.
        route = self._route(pdf_status={self.RENDER: 200})

        def answer(url, *args, **kwargs):
            if "/search?" in url:
                reply = route(url)
                body = json.loads(reply.content)
                body["resultList"]["result"][0]["inEPMC"] = "N"
                reply.content = json.dumps(body).encode()
                return reply
            if url == NCBI_IDCONV_URL:
                reply = MagicMock(status_code=200)
                reply.content = json.dumps(
                    {"status": "ok", "records": [{"pmcid": "PMC123"}]}
                ).encode()
                return reply
            return route(url)

        service = self._service(tmp_path, on=True)
        with patch.object(service, "_http_get", side_effect=answer) as http_get:
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        asked = [c.args[0] for c in http_get.call_args_list]
        assert any(url.endswith("/PMC123/fullTextXML") for url in asked)  # the converter's ID
        assert self.RENDER not in asked
        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert result.file_path is None

    def test_a_pdf_left_a_url_for_want_of_an_identifier_is_not_called_saved(self, caplog):
        # With no cache key nothing is downloaded, so nothing is saved.
        service = FullTextService(email="test@example.com", fetch_pdf_with_jats=True)
        route = self._route(pdf_status={self.RENDER: 200})
        with (
            patch.object(service, "_http_get", side_effect=route),
            caplog.at_level(logging.INFO, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/x")

        assert (result.pdf_url, result.file_path) == (self.RENDER, None)
        assert not any("saved beside the JATS" in r.getMessage() for r in caplog.records)
        assert any(
            r.getMessage() == "PDF from europepmc_pdf put on the JATS full text, unsaved"
            for r in caplog.records
        )

    def test_on_a_known_pdf_source_left_untried_is_fetched(self, tmp_path):
        sources = [
            FullTextSourceEntry(url="https://pub/x.xml", format="xml", source="publisher"),
            FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher"),
        ]
        service = self._service(tmp_path, on=True)
        route = self._route(pdf_status={"https://pub/x.pdf": 200})

        def answer(url, *args, **kwargs):
            if url == "https://pub/x.xml":
                return MagicMock(status_code=200, content=self.JATS)
            return route(url)

        with patch.object(service, "_http_get", side_effect=answer):
            result = service.fetch_fulltext(fulltext_sources=sources, identifier="10.1/x")

        assert (result.source, result.content_kind) == ("publisher", "fulltext")
        assert result.pdf_url == "https://pub/x.pdf"
        assert result.file_path is not None

    def test_on_unpaywall_is_asked_last(self, tmp_path):
        # The caller's untried PDF first; Unpaywall only once it has failed.
        sources = [
            FullTextSourceEntry(url="https://pub/x.xml", format="xml", source="publisher"),
            FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher"),
        ]
        service = self._service(tmp_path, on=True)
        route = self._route(
            unpaywall_pdf="https://oa/x.pdf",
            pdf_status={"https://pub/x.pdf": 403, "https://oa/x.pdf": 200},
        )

        def answer(url, *args, **kwargs):
            if url == "https://pub/x.xml":
                return MagicMock(status_code=200, content=self.JATS)
            return route(url)

        with patch.object(service, "_http_get", side_effect=answer) as http_get:
            result = service.fetch_fulltext(
                fulltext_sources=sources, doi="10.1/x", identifier="10.1/x"
            )

        asked = [c.args[0] for c in http_get.call_args_list]
        assert asked[:2] == ["https://pub/x.xml", "https://pub/x.pdf"]
        assert asked[2].startswith("https://api.unpaywall.org/v2/10.1%2Fx?")
        assert asked[3:] == ["https://oa/x.pdf"]
        assert result.content_kind == "fulltext"
        assert (result.pdf_url, result.pdf_download_failure) == ("https://oa/x.pdf", None)
        assert result.file_path is not None

    def test_on_a_saved_pdf_source_is_kept(self, tmp_path):
        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = self._service(tmp_path, on=True)
        route = self._route(pdf_status={"https://pub/x.pdf": 200, self.RENDER: 200})
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(
                fulltext_sources=sources, pmc_id="PMC123", doi="10.1/x", identifier="10.1/x"
            )

        assert self.RENDER not in [c.args[0] for c in http_get.call_args_list]
        assert result.content_kind == "fulltext"
        assert result.pdf_url == "https://pub/x.pdf"

    def test_on_a_pmid_only_caller_asks_unpaywall_by_the_hits_doi(self, tmp_path):
        service = self._service(tmp_path, on=True)
        route = self._route(
            hit_doi="10.1/hit",
            unpaywall_pdf="https://oa/x.pdf",
            pdf_status={self.RENDER: 503, "https://oa/x.pdf": 200},
        )
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(pmc_id="PMC123", pmid="123", identifier="123")

        asked = [c.args[0] for c in http_get.call_args_list]
        assert self.RENDER in asked  # the search ran, by the PMID
        assert any(url.startswith("https://api.unpaywall.org/v2/10.1%2Fhit?") for url in asked)
        assert (result.pdf_url, result.pdf_download_failure) == ("https://oa/x.pdf", None)

    def test_on_another_articles_doi_is_never_asked_of_unpaywall(self, tmp_path):
        # The PMID's search hit is PMC999, not the JATS's PMC123: its DOI is another's.
        service = self._service(tmp_path, on=True)
        route = self._route(
            search_pmcid="PMC999",
            hit_doi="10.9/other",
            unpaywall_pdf="https://oa/other.pdf",
            pdf_status={"https://oa/other.pdf": 200},
        )
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(pmc_id="PMC123", pmid="123", identifier="123")

        assert not any("unpaywall" in c.args[0] for c in http_get.call_args_list)
        assert result.content_kind == "fulltext"
        assert (result.pdf_url, result.file_path) == (None, None)

    def test_on_when_no_pdf_saves_and_none_may_pass_the_first_failure_rides(self, tmp_path):
        # One that may pass would outrank it (#746, fixture case
        # pdf-beside-jats-reports-the-failure-that-may-pass).
        sources = [FullTextSourceEntry(url="https://pub/x.pdf", format="pdf", source="publisher")]
        service = self._service(tmp_path, on=True)
        route = self._route(pdf_status={"https://pub/x.pdf": 403, self.RENDER: 404})
        with patch.object(service, "_http_get", side_effect=route) as http_get:
            result = service.fetch_fulltext(
                fulltext_sources=sources, pmc_id="PMC123", doi="10.1/x", identifier="10.1/x"
            )

        asked = [c.args[0] for c in http_get.call_args_list]
        assert self.RENDER in asked  # it was sought
        assert asked.count("https://pub/x.pdf") == 1  # the failed one is not asked again
        assert result.content_kind == "fulltext"
        assert (result.pdf_url, result.pdf_download_failure) == ("https://pub/x.pdf", "http-403")
        assert result.file_path is None


class TestFullTextSourceEntry:
    def test_to_dict_and_from_dict(self):
        entry = FullTextSourceEntry(
            url="https://example.com/paper.pdf",
            format="pdf",
            source="biorxiv",
            open_access=True,
            version="preprint",
        )
        d = entry.to_dict()
        assert d == {
            "url": "https://example.com/paper.pdf",
            "format": "pdf",
            "source": "biorxiv",
            "open_access": True,
            "version": "preprint",
        }
        restored = FullTextSourceEntry.from_dict(d)
        assert restored == entry

    def test_from_dict_legacy_without_open_access(self):
        """Old dicts without open_access should default to True."""
        legacy = {"url": "https://example.com/a.xml", "format": "xml", "source": "medrxiv"}
        entry = FullTextSourceEntry.from_dict(legacy)
        assert entry.open_access is True
        assert entry.version is None

    def test_to_dict_omits_none_version(self):
        entry = FullTextSourceEntry(url="https://x.com/a.pdf", format="pdf", source="test")
        d = entry.to_dict()
        assert "version" not in d


class TestFullTextError:
    def test_no_identifiers_message(self):
        err = FullTextError("No identifiers provided")
        assert "No identifiers" in str(err)


class TestSanitizeIdentifier:
    def test_doi_sanitized(self):
        # Readable prefix is preserved (a collision-proof hash is appended).
        assert _sanitize_identifier("10.1234/test.paper-1").startswith("10.1234_test.paper-1_")

    def test_slashes_replaced(self):
        result = _sanitize_identifier("10.1101/2024.01.15.123456")
        assert "/" not in result

    def test_safe_chars_preserved(self):
        result = _sanitize_identifier("simple_name-1.0")
        assert result.startswith("simple_name-1.0_")

    def test_distinct_identifiers_do_not_collide(self):
        # Two DOIs that sanitise to the same prefix must map to different keys.
        a = _sanitize_identifier("10.1/a:b")
        b = _sanitize_identifier("10.1/a/b")
        assert a != b

    def test_deterministic(self):
        assert _sanitize_identifier("10.1/a:b") == _sanitize_identifier("10.1/a:b")


class TestCacheIntegration:
    """Tests for FullTextCache integration in FullTextService."""

    PDF_MAGIC = b"%PDF-1.4 fake content for testing"

    def test_cached_html_returned_without_network(self, tmp_path):
        """If HTML is in the disk cache, return it immediately."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html("<h1>Cached</h1>", _sanitize_identifier("10.1234/test"))

        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get") as mock_get:
            result = service.fetch_fulltext(
                doi="10.1234/test",
                identifier="10.1234/test",
            )
            mock_get.assert_not_called()

        assert result.source == "cached"
        assert result.html == "<h1>Cached</h1>"

    def test_cached_pdf_returned_without_network(self, tmp_path):
        """If PDF is in the disk cache, return file_path immediately."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF_MAGIC, _sanitize_identifier("10.1234/test"))

        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get") as mock_get:
            result = service.fetch_fulltext(
                doi="10.1234/test",
                identifier="10.1234/test",
            )
            mock_get.assert_not_called()

        assert result.source == "cached"
        assert result.file_path is not None
        assert result.file_path.endswith(".pdf")

    def test_fetched_jats_html_saved_to_cache(self, tmp_path):
        """After fetching JATS XML from Europe PMC, HTML is saved to disk cache."""
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = xml_data

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", return_value=mock_response):
            result = service.fetch_fulltext(
                pmc_id="PMC123",
                identifier="10.1234/test",
            )

        assert result.source == "europepmc"
        cached_html = cache.get_html(_sanitize_identifier("10.1234/test"))
        assert cached_html is not None
        assert "<h1>" in cached_html

    def test_pdf_downloaded_and_cached(self, tmp_path):
        """When Unpaywall returns a PDF URL, the PDF is downloaded and cached."""
        # Europe PMC search returns nothing
        mock_search_empty = MagicMock()
        mock_search_empty.status_code = 200
        mock_search_empty.content = json.dumps({"resultList": {"result": []}}).encode()

        # Unpaywall returns a PDF URL
        mock_unpaywall = MagicMock()
        mock_unpaywall.status_code = 200
        mock_unpaywall.content = json.dumps(
            {"best_oa_location": {"url_for_pdf": "https://example.com/paper.pdf"}}
        ).encode()

        # PDF download response
        mock_pdf = MagicMock()
        mock_pdf.status_code = 200
        mock_pdf.content = self.PDF_MAGIC

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(
            service,
            "_http_get",
            side_effect=[mock_search_empty, _idconv_miss(), mock_unpaywall, mock_pdf],
        ):
            result = service.fetch_fulltext(
                doi="10.1234/test",
                identifier="10.1234/test",
            )

        assert result.source == "unpaywall"
        assert result.pdf_url == "https://example.com/paper.pdf"
        assert result.file_path is not None
        assert result.file_path.endswith(".pdf")
        # Verify file on disk
        assert Path(result.file_path).exists()

    def test_invalid_pdf_rejected_keeps_url(self, tmp_path):
        """If downloaded PDF data is invalid, file_path stays None but pdf_url remains."""
        mock_search_empty = MagicMock()
        mock_search_empty.status_code = 200
        mock_search_empty.content = json.dumps({"resultList": {"result": []}}).encode()

        mock_unpaywall = MagicMock()
        mock_unpaywall.status_code = 200
        mock_unpaywall.content = json.dumps(
            {"best_oa_location": {"url_for_pdf": "https://example.com/paper.pdf"}}
        ).encode()

        # Invalid PDF data (HTML error page)
        mock_pdf = MagicMock()
        mock_pdf.status_code = 200
        mock_pdf.content = b"<html>Access Denied</html>"

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(
            service,
            "_http_get",
            side_effect=[mock_search_empty, _idconv_miss(), mock_unpaywall, mock_pdf],
        ):
            result = service.fetch_fulltext(
                doi="10.1234/test",
                identifier="10.1234/test",
            )

        assert result.source == "unpaywall"
        assert result.pdf_url == "https://example.com/paper.pdf"
        assert result.file_path is None

    def test_no_identifier_skips_caching(self, tmp_path):
        """Without identifier, caching is bypassed entirely."""
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = xml_data

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", return_value=mock_response):
            result = service.fetch_fulltext(pmc_id="PMC123")

        assert result.source == "europepmc"
        # Nothing cached since no identifier was provided
        assert not list((tmp_path / "html").iterdir())

    def test_known_source_xml_cached(self, tmp_path):
        """JATS XML from known sources is also cached."""
        xml_data = (FIXTURES / "sample_article.xml").read_bytes()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = xml_data

        sources = [
            FullTextSourceEntry(
                url="https://medrxiv.org/jats.xml",
                format="xml",
                source="medrxiv",
            ),
        ]

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", return_value=mock_response):
            result = service.fetch_fulltext(
                fulltext_sources=sources,
                identifier="10.1234/test",
            )

        assert result.source == "medrxiv"
        assert cache.get_html(_sanitize_identifier("10.1234/test")) is not None

    def test_known_source_pdf_downloaded_and_cached(self, tmp_path):
        """PDF from known sources is downloaded and cached."""
        mock_pdf = MagicMock()
        mock_pdf.status_code = 200
        mock_pdf.content = self.PDF_MAGIC

        sources = [
            FullTextSourceEntry(
                url="https://medrxiv.org/paper.pdf",
                format="pdf",
                source="medrxiv",
            ),
        ]

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", return_value=mock_pdf):
            result = service.fetch_fulltext(
                fulltext_sources=sources,
                identifier="10.1234/test",
            )

        assert result.source == "medrxiv"
        assert result.file_path is not None
        assert Path(result.file_path).exists()


class TestBodylessJATS:
    """A JATS document with no <body> carries only the abstract.

    medRxiv's ``jatsxml`` URL serves such a document for some preprints. It
    returns HTTP 200 and parses cleanly, so it must not be mistaken for a
    successful full-text retrieval — the PDF holds the actual article.
    """

    PDF_MAGIC = b"%PDF-1.4 fake pdf content"

    @staticmethod
    def _sources() -> list[FullTextSourceEntry]:
        """The two entries medRxiv's fetcher records for a preprint."""
        return [
            FullTextSourceEntry(
                url="https://medrxiv.org/paper.full.pdf",
                format="pdf",
                source="medrxiv",
            ),
            FullTextSourceEntry(
                url="https://medrxiv.org/paper.source.xml",
                format="xml",
                source="medrxiv",
            ),
        ]

    def test_falls_through_to_pdf(self, tmp_path):
        """A body-less XML must not shadow the PDF that has the real text."""
        mock_xml = MagicMock()
        mock_xml.status_code = 200
        mock_xml.content = (FIXTURES / "abstract_only_article.xml").read_bytes()

        mock_pdf = MagicMock()
        mock_pdf.status_code = 200
        mock_pdf.content = self.PDF_MAGIC

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", side_effect=[mock_xml, mock_pdf]):
            result = service.fetch_fulltext(
                fulltext_sources=self._sources(),
                identifier="10.1234/test",
            )

        # The PDF wins, and its URL travels with the result so a caller can
        # always offer the original (figures, layout) alongside any text.
        assert result.pdf_url == "https://medrxiv.org/paper.full.pdf"
        assert result.file_path is not None

    def test_abstract_only_html_is_not_cached(self, tmp_path):
        """The abstract-only render must not poison the disk cache."""
        mock_xml = MagicMock()
        mock_xml.status_code = 200
        mock_xml.content = (FIXTURES / "abstract_only_article.xml").read_bytes()

        mock_pdf = MagicMock()
        mock_pdf.status_code = 200
        mock_pdf.content = self.PDF_MAGIC

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", side_effect=[mock_xml, mock_pdf]):
            service.fetch_fulltext(
                fulltext_sources=self._sources(),
                identifier="10.1234/test",
            )

        cached = cache.get_html(_sanitize_identifier("10.1234/test"))
        assert cached is None or "Data Availability" not in cached

    def test_used_as_last_resort(self, tmp_path):
        """With nothing better available, the abstract still beats nothing."""
        mock_xml = MagicMock()
        mock_xml.status_code = 200
        mock_xml.content = (FIXTURES / "abstract_only_article.xml").read_bytes()

        xml_only = [
            FullTextSourceEntry(
                url="https://medrxiv.org/paper.source.xml",
                format="xml",
                source="medrxiv",
            ),
        ]

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        # XML first, then the Europe PMC search that finds nothing.
        mock_search = MagicMock()
        mock_search.status_code = 200
        mock_search.content = json.dumps({"resultList": {"result": []}}).encode()
        with patch.object(
            service, "_http_get", side_effect=[mock_xml, mock_search, _idconv_miss(), mock_search]
        ):
            result = service.fetch_fulltext(
                fulltext_sources=xml_only,
                doi="10.1234/test",
                identifier="10.1234/test",
            )

        assert result.html is not None
        assert "Why More Doctors" in result.html
        assert result.content_kind == "abstract"

    def test_last_resort_carries_the_resolved_link(self, tmp_path):
        """The abstract is worth more paired with a link than alone."""
        mock_xml = MagicMock()
        mock_xml.status_code = 200
        mock_xml.content = (FIXTURES / "abstract_only_article.xml").read_bytes()

        xml_only = [
            FullTextSourceEntry(
                url="https://medrxiv.org/paper.source.xml", format="xml", source="medrxiv"
            ),
        ]
        mock_search = MagicMock()
        mock_search.status_code = 200
        mock_search.content = json.dumps({"resultList": {"result": []}}).encode()

        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(
            service, "_http_get", side_effect=[mock_xml, mock_search, _idconv_miss(), mock_search]
        ):
            result = service.fetch_fulltext(
                fulltext_sources=xml_only, doi="10.1234/test", identifier="10.1234/test"
            )

        assert result.web_url == "https://doi.org/10.1234/test"

    def test_last_resort_abstract_is_never_cached(self, tmp_path):
        """Caching it would make the abstract permanent for this identifier."""
        mock_xml = MagicMock()
        mock_xml.status_code = 200
        mock_xml.content = (FIXTURES / "abstract_only_article.xml").read_bytes()

        xml_only = [
            FullTextSourceEntry(
                url="https://medrxiv.org/paper.source.xml", format="xml", source="medrxiv"
            ),
        ]
        mock_search = MagicMock()
        mock_search.status_code = 200
        mock_search.content = json.dumps({"resultList": {"result": []}}).encode()

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(
            service, "_http_get", side_effect=[mock_xml, mock_search, _idconv_miss(), mock_search]
        ):
            service.fetch_fulltext(
                fulltext_sources=xml_only, doi="10.1234/test", identifier="10.1234/test"
            )

        assert cache.get_html(_sanitize_identifier("10.1234/test")) is None

    def test_abstract_is_merged_into_a_pdf_that_yielded_no_text(self, tmp_path):
        """A PDF entry counts as success on its URL alone.

        When the download fails there is no text and no file — returning that
        bare link would discard an abstract already in hand.
        """
        mock_xml = MagicMock()
        mock_xml.status_code = 200
        mock_xml.content = (FIXTURES / "abstract_only_article.xml").read_bytes()

        dead_pdf = MagicMock()
        dead_pdf.status_code = 404
        dead_pdf.content = b""

        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", side_effect=[mock_xml, dead_pdf]):
            result = service.fetch_fulltext(
                fulltext_sources=self._sources(), identifier="10.1234/test"
            )

        assert result.pdf_url == "https://medrxiv.org/paper.full.pdf"
        assert result.file_path is None
        assert result.html is not None
        assert "Why More Doctors" in result.html
        assert result.content_kind == "abstract"


class TestBodylessEuropePMC:
    """Europe PMC serves body-less JATS too, on both of its paths.

    The known-PMC-ID tier additionally has to mark the attempt as failed so
    the free-PDF lookup below it still runs.
    """

    @staticmethod
    def _bodyless() -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "abstract_only_article.xml").read_bytes()
        return resp

    @staticmethod
    def _search(pmcid: str | None = None, pdf_url: str | None = None) -> MagicMock:
        hit: dict = {}
        if pmcid:
            hit["pmcid"] = pmcid
            hit["inEPMC"] = "Y"
        if pdf_url:
            hit["fullTextUrlList"] = {
                "fullTextUrl": [
                    {
                        "site": "Europe_PMC",
                        "documentStyle": "pdf",
                        "availability": "Free",
                        "url": pdf_url,
                    }
                ]
            }
        resp = MagicMock()
        resp.status_code = 200
        resp.content = json.dumps({"resultList": {"result": [hit] if hit else []}}).encode()
        return resp

    def test_known_pmc_id_falls_through_to_the_free_pdf(self, tmp_path):
        """A body-less XML must not shadow the PDF render URL beneath it."""
        pdf = MagicMock()
        pdf.status_code = 200
        pdf.content = b"%PDF-1.4 fake pdf content"

        service = FullTextService(email="test@example.com", cache=FullTextCache(cache_dir=tmp_path))
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                self._bodyless(),
                _ncbi_miss(),
                _open_data_miss(),
                self._search(pdf_url="https://europepmc.org/x.pdf"),
                pdf,
            ],
        ):
            result = service.fetch_fulltext(
                pmc_id="PMC123", doi="10.1234/test", identifier="10.1234/test"
            )

        assert result.source == "europepmc_pdf"
        assert result.pdf_url == "https://europepmc.org/x.pdf"

    def test_known_pmc_id_body_less_xml_is_not_cached(self, tmp_path):
        """It must not become the permanent answer for this identifier."""
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                self._bodyless(),
                _ncbi_miss(),
                _open_data_miss(),
                self._search(),
                self._search(),
            ],
        ):
            result = service.fetch_fulltext(
                pmc_id="PMC123", doi="10.1234/test", identifier="10.1234/test"
            )

        assert cache.get_html(_sanitize_identifier("10.1234/test")) is None
        assert result.content_kind == "abstract"

    def test_discovered_pmc_id_body_less_xml_is_not_full_text(self, tmp_path):
        """The discovery path needs the same guard as the known-ID path."""
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        # search (discovers PMC999) -> body-less XML -> unpaywall miss
        unpaywall = MagicMock()
        unpaywall.status_code = 404
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                self._search(pmcid="PMC999"),
                self._bodyless(),
                _ncbi_miss(),
                _open_data_miss(),
                unpaywall,
            ],
        ):
            result = service.fetch_fulltext(doi="10.1234/test", identifier="10.1234/test")

        assert result.content_kind == "abstract"
        assert cache.get_html(_sanitize_identifier("10.1234/test")) is None
        assert result.web_url == "https://doi.org/10.1234/test"


class TestPDFTextExtraction:
    """The seam that carries a PDF's extracted text into ``result.html``.

    ``render_html`` is unit-tested in ``test_pdf_converter``; what matters
    here is that ``fetch_fulltext`` actually reaches it, honours
    ``convert_pdfs``, marks what it produced, and survives a backend that is
    absent or fails.
    """

    PDF_MAGIC = b"%PDF-1.4 fake pdf content"

    @staticmethod
    def _sources() -> list[FullTextSourceEntry]:
        return [
            FullTextSourceEntry(
                url="https://medrxiv.org/paper.full.pdf", format="pdf", source="medrxiv"
            ),
        ]

    @staticmethod
    def _conversion(text: str = "Extracted article prose from the PDF.") -> ConversionResult:
        return ConversionResult(
            success=True,
            text=text,
            format="plaintext",
            page_count=1,
            converted_pages=1,
            char_count=len(text),
            page_texts=[text],
        )

    def _stub_converter(self, conversion: ConversionResult) -> MagicMock:
        converter = MagicMock()
        converter.convert.return_value = conversion
        return converter

    def _fetch(self, tmp_path, get_converter, **service_kwargs):
        pdf = MagicMock()
        pdf.status_code = 200
        pdf.content = self.PDF_MAGIC
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), **service_kwargs
        )
        with (
            patch.object(service, "_http_get", return_value=pdf),
            patch("bmlib.fulltext.service.get_converter", get_converter),
        ):
            return service, service.fetch_fulltext(
                fulltext_sources=self._sources(), identifier="10.1234/test"
            )

    def test_text_is_attached_and_the_original_survives(self, tmp_path):
        """Extraction recovers prose, not figures — the PDF stays on offer."""
        _, result = self._fetch(
            tmp_path, MagicMock(return_value=self._stub_converter(self._conversion()))
        )

        assert "Extracted article prose" in (result.html or "")
        assert result.content_kind == "extracted"
        assert result.pdf_url == "https://medrxiv.org/paper.full.pdf"
        assert result.file_path is not None

    def test_convert_pdfs_false_opts_out(self, tmp_path):
        get_converter = MagicMock(return_value=self._stub_converter(self._conversion()))
        _, result = self._fetch(tmp_path, get_converter, convert_pdfs=False)

        assert result.html is None
        assert result.content_kind == "none"
        assert result.file_path is not None
        get_converter.assert_not_called()

    def test_a_missing_pdf_extra_is_survivable(self, tmp_path):
        """Without bmlib[pdf] the caller still gets the PDF itself."""
        _, result = self._fetch(
            tmp_path, MagicMock(side_effect=ImportError("Install with: pip install bmlib[pdf]"))
        )

        assert result.html is None
        assert result.file_path is not None

    def test_a_failed_conversion_leaves_no_html(self, tmp_path):
        """convert() reports failure in its result rather than raising."""
        failed = ConversionResult(
            success=False,
            text="",
            format="plaintext",
            page_count=3,
            converted_pages=0,
            char_count=0,
            error_message="Invalid or corrupted PDF",
        )
        _, result = self._fetch(tmp_path, MagicMock(return_value=self._stub_converter(failed)))

        assert result.html is None
        assert result.content_kind == "none"
        # A failure the backend did not place is the engine's (#604).
        assert result.pdf_extraction_failure == "engine"

    @pytest.mark.parametrize("kind", list(PDFErrorKind), ids=str)
    def test_a_failed_conversion_says_which_side_it_is_on(self, tmp_path, kind):
        """#604: the converter's kind reaches the service's caller."""
        failed = ConversionResult(
            success=False,
            text="",
            format="plaintext",
            page_count=1,
            converted_pages=0,
            char_count=0,
            error_message="it failed",
            error_kind=kind,
        )
        _, result = self._fetch(tmp_path, MagicMock(return_value=self._stub_converter(failed)))

        assert result.pdf_extraction_failure == kind.value

    def test_a_converter_that_raises_is_an_engine_failure(self, tmp_path):
        converter = MagicMock()
        converter.convert.side_effect = RuntimeError("backend exploded")
        _, result = self._fetch(tmp_path, MagicMock(return_value=converter))

        assert result.pdf_extraction_failure == "engine"
        assert result.file_path is not None

    def test_no_failure_where_nothing_failed(self, tmp_path):
        """A success, a scan, no backend and extraction off all leave it ``None``."""
        empty = ConversionResult(
            success=True,
            text="",
            format="plaintext",
            page_count=1,
            converted_pages=1,
            char_count=0,
        )
        cases = [
            (MagicMock(return_value=self._stub_converter(self._conversion())), {}),
            (MagicMock(return_value=self._stub_converter(empty)), {}),
            (MagicMock(side_effect=ImportError("no extra")), {}),
            (
                MagicMock(return_value=self._stub_converter(self._conversion())),
                {"convert_pdfs": False},
            ),
        ]
        for run, (get_converter, kwargs) in enumerate(cases):
            _, result = self._fetch(tmp_path / f"run{run}", get_converter, **kwargs)
            assert result.pdf_extraction_failure is None

    def test_a_scanned_pdf_yielding_no_text_is_reported(self, tmp_path, caplog):
        """An image-only scan extracts cleanly to nothing — say so."""
        empty = ConversionResult(
            success=True,
            text="",
            format="plaintext",
            page_count=2,
            converted_pages=2,
            char_count=0,
            warnings=["Page 1: No extractable text", "Page 2: No extractable text"],
        )
        with caplog.at_level("WARNING"):
            _, result = self._fetch(tmp_path, MagicMock(return_value=self._stub_converter(empty)))

        assert result.html is None
        assert "no extractable text" in caplog.text.lower()
        assert "likely a scan; no warnings reported" in caplog.text

    def test_no_text_the_engine_explained_is_not_called_a_scan(self, tmp_path, caplog):
        """The cause is what MuPDF said, not bmlib's per-page notes (#619)."""
        empty = ConversionResult(
            success=True,
            text="",
            format="plaintext",
            page_count=1,
            converted_pages=1,
            char_count=0,
            warnings=["Page 1: No extractable text"],
            engine_messages=["repairing PDF document", "too many syntax errors"],
        )
        with caplog.at_level("WARNING"):
            self._fetch(tmp_path, MagicMock(return_value=self._stub_converter(empty)))

        assert "the PDF engine reported 2 message(s), logged on their own line" in caplog.text
        assert "likely a scan" not in caplog.text

    def test_a_partial_extraction_is_flagged(self, tmp_path, caplog):
        """Text covering half the pages must not pass for a whole article."""
        partial = ConversionResult(
            success=True,
            text="Only the first page came through here.",
            format="plaintext",
            page_count=4,
            converted_pages=1,
            char_count=38,
            page_texts=["Only the first page came through here."],
        )
        with caplog.at_level("WARNING"):
            _, result = self._fetch(tmp_path, MagicMock(return_value=self._stub_converter(partial)))

        assert result.html is not None
        assert "incomplete" in caplog.text.lower()

    def test_a_cache_hit_still_carries_the_extracted_text(self, tmp_path):
        """Regression: the text used to be produced once and then lost.

        Only the PDF bytes are cached, so a second fetch returned a bare
        ``file_path`` and the inline article text silently disappeared the
        moment a paper was viewed twice.
        """
        get_converter = MagicMock(return_value=self._stub_converter(self._conversion()))
        service, first = self._fetch(tmp_path, get_converter)

        with patch("bmlib.fulltext.service.get_converter", get_converter):
            second = service.fetch_fulltext(
                fulltext_sources=self._sources(), identifier="10.1234/test"
            )

        assert second.source == "cached"
        assert second.html == first.html
        assert second.content_kind == "extracted"
        assert second.file_path is not None

    def test_cached_jats_html_is_reported_as_full_text(self, tmp_path):
        """Only body-carrying JATS is ever written to the HTML cache."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html("<h1>Article</h1>", _sanitize_identifier("10.1234/test"))
        service = FullTextService(email="test@example.com", cache=cache)

        result = service.fetch_fulltext(identifier="10.1234/test")

        assert result.content_kind == "fulltext"


class TestIDConverter:
    """NCBI's ID Converter — the second source for a PMC ID.

    Europe PMC's search only reports a PMC ID when it *both* indexed the paper
    and flagged its full text as available there. The converter depends on
    neither, so it is what rescues a paper Europe PMC's index missed. It is
    third-party text on the way to a URL, and it is consulted on a path that
    already holds a free-PDF URL, so the two properties that matter are that a
    malformed id never reaches a URL and that a failure here costs nothing
    that was already found.
    """

    @staticmethod
    def _reply(**fields: object) -> MagicMock:
        """One converter record, as the API returns it."""
        resp = MagicMock()
        resp.status_code = 200
        resp.content = json.dumps({"status": "ok", "records": [fields]}).encode()
        return resp

    def test_a_pmcid_is_returned(self):
        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=self._reply(pmcid="PMC7614751")):
            assert (
                service._resolve_pmc_id_via_idconv(
                    doi="10.1/test", failures=_TierFailures.unreported()
                )
                == "PMC7614751"
            )

    def test_the_pmid_is_preferred_when_both_are_known(self):
        """A PMID is an exact key; a DOI is text whose formatting is what missed."""
        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=self._reply(pmcid="PMC1")) as mock_get:
            service._resolve_pmc_id_via_idconv(
                doi="10.1/test", pmid="12345", failures=_TierFailures.unreported()
            )

        assert mock_get.call_args.kwargs["params"]["ids"] == "12345"

    def test_the_doi_is_used_when_there_is_no_pmid(self):
        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=self._reply(pmcid="PMC1")) as mock_get:
            service._resolve_pmc_id_via_idconv(doi="10.1/test", failures=_TierFailures.unreported())

        assert mock_get.call_args.kwargs["params"]["ids"] == "10.1/test"

    def test_no_identifier_makes_no_request(self):
        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get") as mock_get:
            assert service._resolve_pmc_id_via_idconv(failures=_TierFailures.unreported()) is None
            mock_get.assert_not_called()

    def test_an_error_record_resolves_to_nothing(self):
        """``status: error`` is how the converter reports an id it cannot map."""
        service = FullTextService(email="test@example.com")
        reply = self._reply(status="error", errmsg="invalid article id")
        with patch.object(service, "_http_get", return_value=reply):
            assert (
                service._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())
                is None
            )

    def test_a_record_no_longer_live_resolves_to_nothing(self):
        """``live: "false"`` means PMC no longer serves it — the fetch would fail."""
        service = FullTextService(email="test@example.com")
        reply = self._reply(pmcid="PMC123", live="false")
        with patch.object(service, "_http_get", return_value=reply):
            assert (
                service._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())
                is None
            )

    @pytest.mark.parametrize("pmcid", ["../../etc/passwd", "PMC123\n"])
    def test_a_malformed_pmcid_is_refused(self, pmcid):
        """It would otherwise be interpolated into a URL path unchecked.

        The trailing newline is the case an anchored ``match()`` misses: ``$``
        matches before it. This site checks the regex directly rather than
        through ``_normalise_pmc_id``, so it needs its own coverage.
        """
        service = FullTextService(email="test@example.com")
        reply = self._reply(pmcid=pmcid)
        with patch.object(service, "_http_get", return_value=reply):
            assert (
                service._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())
                is None
            )

    def test_an_empty_record_list_resolves_to_nothing(self):
        service = FullTextService(email="test@example.com")
        resp = MagicMock()
        resp.status_code = 200
        resp.content = json.dumps({"status": "ok", "records": []}).encode()
        with patch.object(service, "_http_get", return_value=resp):
            assert (
                service._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())
                is None
            )

    def test_a_failed_request_resolves_to_nothing(self):
        service = FullTextService(email="test@example.com")
        resp = MagicMock()
        resp.status_code = 500
        with patch.object(service, "_http_get", return_value=resp):
            assert (
                service._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())
                is None
            )

    def test_a_transport_failure_is_not_raised(self):
        """It is called where a free-PDF URL is already in hand.

        Letting the exception out would leave the enclosing ``except`` to
        swallow it and skip the rest of the block — trading a working PDF tier
        for a failed converter lookup.
        """
        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", side_effect=RuntimeError("connection reset")):
            assert (
                service._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())
                is None
            )

    def test_unparseable_json_resolves_to_nothing(self):
        service = FullTextService(email="test@example.com")
        resp = MagicMock()
        resp.status_code = 200
        resp.content = b"not json"
        failures = _TierFailures.unreported()
        with patch.object(service, "_http_get", return_value=resp):
            assert service._resolve_pmc_id_via_idconv(pmid="99", failures=failures) is None
        assert failures.faults == ["JSONDecodeError"]  # a fault, not an absence

    def test_the_api_key_is_sent_only_when_configured(self):
        without = FullTextService(email="test@example.com")
        with patch.object(without, "_http_get", return_value=self._reply(pmcid="PMC1")) as mock_get:
            without._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())
        assert "api_key" not in mock_get.call_args.kwargs["params"]

        with_key = FullTextService(email="test@example.com", ncbi_api_key="secret")
        with patch.object(
            with_key, "_http_get", return_value=self._reply(pmcid="PMC1")
        ) as mock_get:
            with_key._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())
        assert mock_get.call_args.kwargs["params"]["api_key"] == "secret"

    def test_the_caller_is_identified_to_ncbi(self):
        """NCBI asks for tool and email on every request."""
        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=self._reply(pmcid="PMC1")) as mock_get:
            service._resolve_pmc_id_via_idconv(pmid="99", failures=_TierFailures.unreported())

        params = mock_get.call_args.kwargs["params"]
        assert params["tool"] == "bmlib"
        assert params["email"] == "test@example.com"


class TestNCBIPMCFetch:
    """NCBI's own copy of a PMC article, via ``efetch db=pmc``.

    Europe PMC's ``fullTextXML`` endpoint serves the corpus its ``inEPMC``
    flag describes. When that flag says no — or the article store simply does
    not have it — NCBI is the source that does, and it is reachable with the
    same PMC ID.
    """

    def test_full_text_is_parsed(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "sample_article.xml").read_bytes()

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=resp):
            html, has_body, xml = service._fetch_ncbi_pmc("PMC123")

        assert has_body is True
        assert "<h1>" in html
        assert xml == resp.content

    def test_the_numeric_id_is_sent(self):
        """efetch's documented form for db=pmc is the digits alone."""
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "sample_article.xml").read_bytes()

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=resp) as mock_get:
            service._fetch_ncbi_pmc("PMC123")

        params = mock_get.call_args.kwargs["params"]
        assert params["id"] == "123"
        assert params["db"] == "pmc"

    def test_a_bare_numeric_id_is_accepted(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "sample_article.xml").read_bytes()

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=resp) as mock_get:
            service._fetch_ncbi_pmc("123")

        assert mock_get.call_args.kwargs["params"]["id"] == "123"

    def test_a_malformed_pmc_id_never_reaches_a_url(self):
        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get") as mock_get:
            with pytest.raises(FullTextError):
                service._fetch_ncbi_pmc("../../etc/passwd")
            mock_get.assert_not_called()

    def test_a_stub_with_no_article_raises(self):
        """A non-OA reply parses cleanly into nothing.

        Returned rather than raised, it would be promoted to the last-resort
        abstract — near-empty HTML labelled ``content_kind="abstract"``, worse
        than the DOI link it displaced and permanent for a caller that
        persists results.
        """
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "ncbi_pmc_stub.xml").read_bytes()

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=resp):
            with pytest.raises(FullTextError):
                service._fetch_ncbi_pmc("PMC123")

    def test_a_body_less_article_with_an_abstract_is_returned(self):
        """Front matter carrying a real abstract is worth having.

        This is the case the stub guard must not swallow: it is the same
        body-less document Europe PMC serves, and the caller holds it back as
        a last resort exactly as it does there.
        """
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "abstract_only_article.xml").read_bytes()

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=resp):
            html, has_body, _xml = service._fetch_ncbi_pmc("PMC123")

        assert has_body is False
        assert html

    def test_a_failed_request_raises(self):
        resp = MagicMock()
        resp.status_code = 503

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", return_value=resp):
            with pytest.raises(FullTextError):
                service._fetch_ncbi_pmc("PMC123")

    def test_the_api_key_is_sent_only_when_configured(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "sample_article.xml").read_bytes()

        without = FullTextService(email="test@example.com")
        with patch.object(without, "_http_get", return_value=resp) as mock_get:
            without._fetch_ncbi_pmc("PMC123")
        assert "api_key" not in mock_get.call_args.kwargs["params"]

        with_key = FullTextService(email="test@example.com", ncbi_api_key="secret")
        with patch.object(with_key, "_http_get", return_value=resp) as mock_get:
            with_key._fetch_ncbi_pmc("PMC123")
        assert mock_get.call_args.kwargs["params"]["api_key"] == "secret"


class TestPMCIDValidation:
    """``PMC\\d+`` enforced where the id becomes a URL, not where it arrives."""

    def test_a_bare_number_is_prefixed(self):
        assert _normalise_pmc_id("123") == "PMC123"

    def test_a_prefixed_id_is_unchanged(self):
        assert _normalise_pmc_id("PMC123") == "PMC123"

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "PMC",
            "PMC12a",
            "pmc123",
            "PMC123/../etc",
            "PMC 123",
            "http://x/PMC123",
            # `$` matches before a trailing newline, so an anchored match()
            # would let this through into a URL path.
            "PMC123\n",
            # Arabic-Indic digits, bare and prefixed: `\d` matches every
            # Unicode decimal digit without `re.ASCII` (#472).
            "PMC١٢٣",
            "١٢٣",
        ],
    )
    def test_anything_else_raises(self, value):
        with pytest.raises(FullTextError):
            _normalise_pmc_id(value)

    def test_europe_pmc_validates_too(self):
        """One guard, both fetch helpers — Europe PMC's id is third-party too."""
        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get") as mock_get:
            with pytest.raises(FullTextError):
                service._fetch_europepmc("../../etc/passwd")
            mock_get.assert_not_called()


class TestPMCIDFallbackChain:
    """Where the two new steps sit in the chain, and what they must not cost.

    The order is the load-bearing part. Europe PMC's search returns the PMC ID
    *and* the free-PDF URL in one request, so the converter is consulted only
    after that search comes back without an id — never before it.
    """

    @staticmethod
    def _search(pmcid: str | None = None, pdf_url: str | None = None) -> MagicMock:
        hit: dict = {}
        if pmcid:
            hit["pmcid"] = pmcid
            hit["inEPMC"] = "Y"
        if pdf_url:
            hit["fullTextUrlList"] = {
                "fullTextUrl": [
                    {
                        "site": "Europe_PMC",
                        "documentStyle": "pdf",
                        "availability": "Free",
                        "url": pdf_url,
                    }
                ]
            }
        resp = MagicMock()
        resp.status_code = 200
        resp.content = json.dumps({"resultList": {"result": [hit] if hit else []}}).encode()
        return resp

    @staticmethod
    def _idconv(pmcid: str | None = None) -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        records = [{"pmcid": pmcid}] if pmcid else []
        resp.content = json.dumps({"status": "ok", "records": records}).encode()
        return resp

    @staticmethod
    def _xml(name: str = "sample_article.xml") -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / name).read_bytes()
        return resp

    def test_the_converter_rescues_a_search_that_found_nothing(self):
        """Europe PMC's index missed it; NCBI's mapping did not."""
        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[self._search(), self._idconv("PMC999"), self._xml()],
        ):
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.source == "europepmc"
        assert result.content_kind == "fulltext"

    def test_the_converter_is_not_consulted_when_the_search_found_an_id(self):
        """It costs a request, so it is spent only where the service gave up."""
        service = FullTextService(email="test@example.com")
        with patch.object(
            service, "_http_get", side_effect=[self._search(pmcid="PMC1"), self._xml()]
        ) as mock_get:
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.source == "europepmc"
        assert mock_get.call_count == 2

    def test_a_converter_failure_does_not_cost_the_free_pdf_url(self):
        """The search already paid for that URL before the converter ran.

        No ``identifier``, so there is no cache and ``_download_and_cache_pdf``
        returns before making a request — two mocks, not three.
        """
        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                self._search(pdf_url="https://europepmc.org/x.pdf"),
                RuntimeError("connection reset"),
            ],
        ):
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.source == "europepmc_pdf"
        assert result.pdf_url == "https://europepmc.org/x.pdf"

    def test_ncbi_is_tried_for_a_caller_supplied_id(self):
        """The gap is the same whoever found the id — Tier 1a gets it too."""
        epmc_404 = MagicMock()
        epmc_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", side_effect=[epmc_404, self._xml()]):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test")

        assert result.source == "ncbi_pmc"
        assert result.content_kind == "fulltext"

    def test_ncbi_is_tried_for_a_converter_discovered_id(self):
        epmc_404 = MagicMock()
        epmc_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[self._search(), self._idconv("PMC999"), epmc_404, self._xml()],
        ):
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.source == "ncbi_pmc"

    def test_ncbi_full_text_beats_the_free_pdf_beneath_it(self):
        """Structured JATS outranks a PDF that needs an optional extra to read."""
        epmc_404 = MagicMock()
        epmc_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                epmc_404,
                self._xml(),
                self._search(pdf_url="https://europepmc.org/x.pdf"),
            ],
        ) as mock_get:
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test")

        assert result.source == "ncbi_pmc"
        # The PDF-recovery search was never reached: NCBI answered first.
        assert mock_get.call_count == 2

    def test_an_ncbi_stub_does_not_become_the_last_resort_abstract(self):
        """The stub carries no text; the DOI link it would displace is better."""
        epmc_404 = MagicMock()
        epmc_404.status_code = 404
        unpaywall_404 = MagicMock()
        unpaywall_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                epmc_404,
                self._xml("ncbi_pmc_stub.xml"),
                self._search(),
                unpaywall_404,
            ],
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test")

        assert result.source == "doi"
        assert result.html is None

    def test_the_converter_is_consulted_when_the_search_itself_failed(self):
        """A transport failure at Europe PMC must not suppress the second source.

        A search that raised is exactly when an independent resolver earns its
        request. Folding the converter back inside the search's ``except``
        would skip it here — the enclosing handler would swallow the error and
        leave the block before the converter was reached.
        """
        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[RuntimeError("connection reset"), self._idconv("PMC999"), self._xml()],
        ):
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.source == "europepmc"
        assert result.content_kind == "fulltext"

    def test_an_ncbi_abstract_becomes_the_last_resort(self):
        """A body-less NCBI reply carrying a real abstract is worth holding back.

        ``("ncbi_pmc", "abstract")`` is a new pair a caller can persist, so it
        is pinned through the chain and not only at ``_fetch_ncbi_pmc``. It is
        reachable only when Europe PMC *raised* rather than returning body-less
        — otherwise ``abstract_only`` is already filled from there.
        """
        epmc_404 = MagicMock()
        epmc_404.status_code = 404
        unpaywall_404 = MagicMock()
        unpaywall_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[
                epmc_404,
                self._xml("abstract_only_article.xml"),
                self._search(),
                unpaywall_404,
            ],
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test")

        assert result.source == "ncbi_pmc"
        assert result.content_kind == "abstract"
        assert result.html
        # The DOI link is hung off the abstract rather than displacing it.
        assert result.web_url == "https://doi.org/10.1/test"

    def test_ncbi_is_not_tried_without_a_pmc_id(self):
        """Neither the caller nor either resolver produced one."""
        unpaywall_404 = MagicMock()
        unpaywall_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with patch.object(
            service,
            "_http_get",
            side_effect=[self._search(), self._idconv(), unpaywall_404],
        ) as mock_get:
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.source == "doi"
        assert mock_get.call_count == 3


class TestHttpGet:
    """The one method that actually builds an httpx client.

    Every other test in this file patches ``_http_get`` itself, so its body is
    otherwise never executed — measured: replacing it with an unconditional
    ``raise AssertionError`` left the whole suite green, which is how the
    ``self._httpx`` indirection reached review unpinned.
    """

    def _fake_httpx(self, response):
        """An httpx stand-in whose ``Client()`` context yields a mock client."""
        client = MagicMock()
        client.get.return_value = response
        fake = MagicMock()
        fake.Client.return_value.__enter__.return_value = client
        return fake, client

    def test_the_client_carries_the_configured_timeout_and_follows_redirects(self):
        """``follow_redirects`` is load-bearing, not decoration.

        The DOI tier resolves through ``doi.org``, which answers with a 302 to
        the publisher; without this the chain would store the redirect stub.
        """
        response = MagicMock()
        fake_httpx, client = self._fake_httpx(response)

        service = FullTextService(email="test@example.com", timeout=12.5)
        with patch("bmlib.fulltext.service._require_httpx", return_value=fake_httpx):
            result = service._http_get("https://example.org/x", params={"a": "1"})

        assert result is response
        fake_httpx.Client.assert_called_once_with(timeout=12.5, follow_redirects=True)
        client.get.assert_called_once_with("https://example.org/x", params={"a": "1"})

    def test_the_client_is_closed_even_when_the_request_raises(self):
        """The ``with`` block owns the socket; a raising GET must not leak it."""
        fake_httpx, client = self._fake_httpx(MagicMock())
        client.get.side_effect = RuntimeError("connection reset")

        service = FullTextService(email="test@example.com")
        with patch("bmlib.fulltext.service._require_httpx", return_value=fake_httpx):
            with pytest.raises(RuntimeError, match="connection reset"):
                service._http_get("https://example.org/x")

        fake_httpx.Client.return_value.__exit__.assert_called_once()


# --- Package imports (issue #64) --------------------------------------------

#: Prelude that makes ``httpx`` unimportable, as a core-only install would.
#:
#: A ``sys.meta_path`` finder rather than a ``sys.modules`` sentinel, so the
#: failure is the ``ModuleNotFoundError`` a real absent dependency raises
#: rather than the "halted; None in sys.modules" ``ImportError`` a sentinel
#: produces.
_MASK_HTTPX = """
import sys


class _NoHttpx:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "httpx" or fullname.startswith("httpx."):
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None


sys.meta_path.insert(0, _NoHttpx())
for _name in [m for m in sys.modules if m == "httpx" or m.startswith("httpx.")]:
    del sys.modules[_name]
"""


def _fulltext_modules() -> list[str]:
    """Every module in ``bmlib.fulltext``, enumerated rather than listed.

    Seven of the ten modules that were unimportable in a core-only install
    before #64's fix live here; ``_FETCHER_MODULES`` below holds the other
    three. Measured one fresh interpreter per module, since a failed import
    leaves the half-initialised parent in ``sys.modules`` and its siblings
    then falsely read as fine.

    **Enumerated, because a hand-written list is a guard that stops guarding.**
    It was a fixed list of the seven modules that existed when #64 was fixed,
    so a module added afterwards was covered by nothing — and a top-level
    ``import httpx`` in it would have re-broken the whole package on a core
    install with no test failing, which is #64 exactly. ``bmlib/fulltext``'s
    directory is walked instead, private modules included: the convention is a
    property of the package, and ``_titles`` gates its importers as surely as
    a public module would.
    """
    package = Path(bmlib.fulltext.__file__).parent
    names = ["bmlib.fulltext"]
    # Walked, not iterated: a subpackage's own modules (``canonical.model``)
    # gate their importers as surely as a top-level one does.
    names += sorted(
        info.name for info in pkgutil.walk_packages([str(package)], prefix="bmlib.fulltext.")
    )
    return names


_FULLTEXT_MODULES = _fulltext_modules()

#: The collateral half: each imports ``bmlib.fulltext.models`` for one
#: dataclass, and all three take an injected HTTP client rather than importing
#: httpx themselves.
_FETCHER_MODULES = [
    "bmlib.publications.fetchers.biorxiv",
    "bmlib.publications.fetchers.openalex",
    "bmlib.publications.fetchers.pubmed",
]


def _run(body: str, *, mask_httpx: bool = True, env: dict[str, str] | None = None):
    """Run ``body`` in a fresh interpreter, optionally with httpx masked.

    A subprocess because ``sys.modules`` in this process already holds httpx
    and every module under test — the trap that under-reported the defect when
    it was first measured.

    ``env`` is merged **over** the caller's environment rather than replacing
    it. Replacing drops ``PYTHONPATH``, which is the only way bmlib is
    reachable in an uninstalled checkout, and on Windows drops the
    ``USERPROFILE``/``HOMEPATH`` pair that :meth:`pathlib.Path.home` reads
    there — leaving a home-redirecting test asserting against a directory
    nothing could ever have been written to.
    """
    prelude = _MASK_HTTPX if mask_httpx else ""
    return subprocess.run(
        [sys.executable, "-c", prelude + body],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **env} if env else None,
    )


class TestPackageImports:
    """What importing the package requires, and what it still offers.

    Issue #64: ``fulltext/__init__.py`` eagerly re-exported the service, whose
    top-level ``import httpx`` gated the whole subpackage — including the
    pure-dataclass ``models`` and the stdlib-only ``SectionSegmenter``.
    """

    def test_the_mask_itself_blocks_httpx(self):
        """Negative control: without this, every masked test below is vacuous.

        Four of the tests in this class run under the mask. A mask that
        silently failed to mask would let all four pass on a machine where
        httpx is installed, which is every machine that runs this suite.
        """
        completed = _run("import httpx\n")

        assert completed.returncode != 0
        assert "No module named 'httpx'" in completed.stderr

    def test_the_stdlib_only_modules_import_without_httpx(self):
        """Every module in the package, each in its own fresh interpreter."""
        for name in _FULLTEXT_MODULES:
            completed = _run(f"import {name}\n")
            assert completed.returncode == 0, f"{name}: {completed.stderr}"

    def test_the_module_list_is_derived_from_the_package(self):
        """The control on the loop above.

        ``_FULLTEXT_MODULES`` is enumerated, so an enumeration that silently
        returned nothing — a moved package, a changed ``__file__`` — would make
        that loop pass over an empty list and report a guarantee it never
        checked. Pinned against the package's own contents, and against the
        two modules whose top-level imports are the ones that would break it:
        ``service`` (httpx) and ``pdf_converter`` (PyMuPDF).
        """
        package = Path(bmlib.fulltext.__file__).parent
        on_disk = set()
        for path in package.rglob("*.py"):
            parts = path.relative_to(package).with_suffix("").parts
            if parts[-1] == "__init__":
                parts = parts[:-1]
            if parts:
                on_disk.add(".".join(parts))

        assert _FULLTEXT_MODULES[0] == "bmlib.fulltext"
        assert {n.removeprefix("bmlib.fulltext.") for n in _FULLTEXT_MODULES[1:]} == on_disk
        assert "bmlib.fulltext.canonical.model" in _FULLTEXT_MODULES
        assert "bmlib.fulltext.service" in _FULLTEXT_MODULES
        assert "bmlib.fulltext.pdf_converter" in _FULLTEXT_MODULES

    def test_the_segmenter_is_reachable_from_the_package_without_httpx(self):
        """The reported symptom: a segmenter that makes no HTTP request.

        It imports ``re``, ``statistics``, ``typing`` and
        ``bmlib.fulltext.models``, and is documented as standalone.
        """
        completed = _run(
            "from bmlib.fulltext import SectionSegmenter\nprint(SectionSegmenter.__module__)\n"
        )

        assert completed.returncode == 0, completed.stderr
        assert completed.stdout.strip() == "bmlib.fulltext.segmenter"

    def test_the_fetchers_import_without_httpx(self):
        """Collateral damage, in its own test so a regression names itself.

        Each fetcher imports ``bmlib.fulltext.models`` for
        ``FullTextSourceEntry`` and so inherited the gate. None imports httpx
        itself — all three take an injected client, and ``sync()`` builds the
        default one behind its own deferred import.
        """
        for name in _FETCHER_MODULES:
            completed = _run(f"import {name}\n")
            assert completed.returncode == 0, f"{name}: {completed.stderr}"

    def test_the_service_names_the_extra_when_httpx_is_missing(self, tmp_path):
        """Constructing the service without httpx is the guarded ImportError.

        Not the bare ``ModuleNotFoundError`` the eager import raised — the
        class name is the discriminator, since ``ModuleNotFoundError`` is a
        subclass of ``ImportError`` and an ``except ImportError`` would catch
        both.

        The home directory is redirected because the constructor otherwise
        creates a default ``FullTextCache`` on disk; asserting it stayed
        *entirely* empty pins the guard as the **first** statement, so a
        failed construction leaves nothing behind. Emptiness rather than three
        named paths, because ``_default_cache_dir()`` picks a different one per
        platform (``Library/Caches`` on darwin, ``AppData/Local`` on Windows,
        ``.cache`` elsewhere) and naming a subset lets the assertion pass
        vacuously wherever it guessed wrong. ``USERPROFILE`` is set alongside
        ``HOME`` since :meth:`pathlib.Path.home` reads only the former on
        Windows.
        """
        home = tmp_path / "home"
        home.mkdir()
        completed = _run(
            "from bmlib.fulltext import FullTextService\n"
            "try:\n"
            "    FullTextService(email='test@example.com')\n"
            "except ImportError as e:\n"
            "    print(type(e).__name__)\n"
            "    print(e)\n"
            "else:\n"
            "    print('NO ERROR')\n",
            env={"HOME": str(home), "USERPROFILE": str(home)},
        )

        assert completed.returncode == 0, completed.stderr
        kind, message = completed.stdout.strip().splitlines()[:2]
        assert kind == "ImportError", f"expected the guarded error, got {kind}"
        assert "bmlib[fulltext]" in message
        assert not any(home.iterdir()), f"construction left {list(home.iterdir())}"

    def test_a_broken_httpx_is_not_reported_as_an_absent_one(self, tmp_path):
        """The guard reports what was raised instead of asserting the cause.

        ``except ImportError`` also catches the ``ModuleNotFoundError`` a
        *present* httpx raises for its own missing dependency, and an
        ``ImportError`` raised inside httpx on a version skew. Diagnosing
        either as "not installed" sends the reader to ``pip install
        bmlib[fulltext]``, which reports "Requirement already satisfied" and
        changes nothing — so they run it, see success, retry, and get the
        identical error. ``_attach_pdf_text`` spells out the same reasoning
        for PyMuPDF.
        """
        shim = tmp_path / "shim"
        shim.mkdir()
        (shim / "httpx.py").write_text(
            "raise ImportError(\"cannot import name 'HTTPTransport' from 'httpx._core'\")\n"
        )
        completed = _run(
            "from bmlib.fulltext import FullTextService\n"
            "try:\n"
            "    FullTextService(email='test@example.com')\n"
            "except ImportError as e:\n"
            "    print(e)\n"
            "    print(type(e.__cause__).__name__)\n",
            mask_httpx=False,
            env={"PYTHONPATH": os.pathsep.join([str(shim), os.environ.get("PYTHONPATH", "")])},
        )

        assert completed.returncode == 0, completed.stderr
        message, cause = completed.stdout.strip().splitlines()[:2]
        assert "HTTPTransport" in message, f"the real cause was dropped: {message}"
        assert "bmlib[fulltext]" in message
        assert cause == "ImportError"

    def test_the_service_survives_pickling_and_deep_copying(self, tmp_path):
        """It retains no module object, which nothing can pickle.

        A configured service is exactly what a bulk caller hands to a
        ``ProcessPoolExecutor``; holding the httpx module on the instance made
        that a ``TypeError: cannot pickle 'module' object`` far from its cause.
        """
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), timeout=7.0
        )

        restored = pickle.loads(pickle.dumps(service))

        assert restored.email == "test@example.com"
        assert restored.timeout == 7.0
        assert restored.cache.cache_dir == tmp_path
        assert copy.deepcopy(service).email == "test@example.com"

    def test_the_extra_the_error_message_names_is_a_real_one(self):
        """Otherwise the message and the packaging can drift apart silently.

        ``_require_httpx`` prescribes ``pip install bmlib[fulltext]`` as a
        string; nothing else ties that name to ``pyproject.toml``.
        """
        extras = importlib.metadata.metadata("bmlib").get_all("Provides-Extra") or []

        assert "fulltext" in extras
        assert "all" in extras

    def test_importing_the_package_does_not_import_httpx(self):
        """Lazy, not merely importable — measured where httpx *is* installed.

        Every other test here masks httpx, so all of them would still pass if
        the package imported it eagerly on a machine that has it. This one
        catches that.
        """
        completed = _run(
            "import sys\nimport bmlib.fulltext\nprint('httpx' in sys.modules)\n",
            mask_httpx=False,
        )

        assert completed.returncode == 0, completed.stderr
        assert completed.stdout.strip() == "False"

    def test_importing_the_package_does_not_load_the_service(self):
        """What the PEP 562 indirection buys, stated on its own.

        The guarded import in ``FullTextService.__init__`` already makes the
        package importable without httpx, so the test above passes with or
        without ``__getattr__`` — found by mutation, and the reason this test
        exists. What deferring adds is that ``service`` is not loaded until
        someone asks for it, which is what keeps the guarantee structural: no
        future top-level import in that module can gate the parser, the models
        or the segmenter again.
        """
        completed = _run(
            "import sys\n"
            "import bmlib.fulltext\n"
            "print('bmlib.fulltext.service' in sys.modules)\n"
            "bmlib.fulltext.FullTextService\n"
            "print('bmlib.fulltext.service' in sys.modules)\n",
            mask_httpx=False,
        )

        assert completed.returncode == 0, completed.stderr
        # Not loaded by the import; loaded by the first attribute access.
        assert completed.stdout.split() == ["False", "True"]

    def test_the_service_is_still_reachable_from_the_package(self):
        """Deferred, not removed: the import path callers use must not change."""
        from bmlib.fulltext import FullTextError, FullTextService

        assert FullTextService.__module__ == "bmlib.fulltext.service"
        assert FullTextError.__module__ == "bmlib.fulltext.service"

    def test_the_deferred_names_are_still_exported(self):
        import bmlib.fulltext as package

        assert "FullTextService" in package.__all__
        assert "FullTextError" in package.__all__
        assert "FullTextExhaustedError" in package.__all__
        assert package.FullTextExhaustedError is FullTextExhaustedError

    def test_a_name_the_package_does_not_have_still_raises(self):
        """``__getattr__`` must not swallow a typo into something falsy."""
        import bmlib.fulltext as package

        with pytest.raises(AttributeError, match="no attribute 'not_a_real_name'"):
            package.not_a_real_name

    def test_dir_lists_the_deferred_names_without_hiding_anything(self):
        """The default ``__dir__`` omits them — they are not attributes yet.

        Adding them by returning ``__all__`` alone would trade one omission
        for a larger one: the submodules and every dunder disappear, breaking
        REPL completion for ``bmlib.fulltext.models``. Both halves are
        asserted, since the presence check alone passes under the narrowing.
        """
        import bmlib.fulltext as package

        listed = dir(package)
        assert {"FullTextService", "FullTextError"} <= set(listed)
        assert {"cache", "models", "jats_parser", "segmenter"} <= set(listed)
        assert "__name__" in listed

    def test_a_resolved_name_is_bound_and_not_re_resolved(self):
        """PEP 562's own recommendation: cache the lookup in ``globals()``.

        Pinned because the binding is what keeps repeat attribute access off
        this code path, and what puts the name in ``__dict__`` for tooling
        that reads it directly.
        """
        completed = _run(
            "import bmlib.fulltext as p\n"
            "print('FullTextService' in vars(p))\n"
            "p.FullTextService\n"
            "print('FullTextService' in vars(p))\n",
            mask_httpx=False,
        )

        assert completed.returncode == 0, completed.stderr
        assert completed.stdout.split() == ["False", "True"]


class TestTheFailureSummaryReadsCorrectly:
    """``_TierFailures.describe()`` at its source, not through a tier chain.

    The wording is a documented interface — ``docs/manual/fulltext.md`` tells
    operators to grep for it — so it is pinned where it is produced. Reached
    only through ``fetch_fulltext``, three of its four shapes were asserted by
    loose substring and the singular branch not at all.
    """

    def test_nothing_recorded_says_so_without_claiming_an_absence(self):
        """Reachable when every attempt returned something, just not full text.

        It must not read as "every source answered that it had nothing" —
        that is a claim about sources this object never saw.
        """
        assert _TierFailures.unreported().describe() == "no attempt reported a failure"

    def test_one_fault_is_singular(self):
        failures = _TierFailures.unreported()
        failures.record(OSError("network is down"))
        assert failures.describe() == "1 attempt failed (OSError)"

    def test_many_faults_are_counted_and_their_types_sorted_and_deduplicated(self):
        """Types are a set for the reader's benefit; the count is not."""
        failures = _TierFailures.unreported()
        failures.record(OSError("a"))
        failures.record(TypeError("b"))
        failures.record(OSError("c"))
        assert failures.describe() == "3 attempts failed (OSError, TypeError)"

    def test_an_absence_is_counted_apart_from_a_fault(self):
        """The distinction the whole report exists to draw."""
        failures = _TierFailures.unreported()
        failures.record(FullTextUnavailableError("no OA copy"))
        failures.note_absence()
        assert failures.describe() == "2 sources had nothing"

    def test_faults_and_absences_are_reported_side_by_side(self):
        failures = _TierFailures.unreported()
        failures.record(OSError("down"))
        failures.record(FullTextUnavailableError("no OA copy"))
        assert failures.describe() == "1 attempt failed (OSError); 1 source had nothing"

    def test_an_unavailable_error_is_an_absence_not_a_fault(self):
        """``FullTextUnavailableError`` subclasses ``FullTextError`` — the
        sorting must key on the subclass, not on the base."""
        failures = _TierFailures.unreported()
        failures.record(FullTextError("Unpaywall HTTP 503"))
        failures.record(FullTextUnavailableError("DOI not found in Unpaywall"))
        assert failures.faults == ["FullTextError"]
        assert failures.absences == 1


class TestAnExhaustedChainReportsItself:
    """Issue #67 — a total retrieval failure must not read as "no free full text".

    Every tier swallows its own exception at DEBUG and moves on, which is
    right: a dead Unpaywall must not cost the DOI fallback. What it cost was
    that the *more* complete the failure, the quieter it got — a caller who
    had lost the network saw a normal-looking result for every paper in a
    corpus, with nothing above DEBUG to say so.
    """

    def test_a_chain_where_every_attempt_failed_says_so_and_counts_them(self, caplog):
        """The case that was silent: every attempt raised, nothing came back."""
        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", side_effect=OSError("network is down")),
        ):
            result = service.fetch_fulltext(doi="10.1/test", pmid="456")

        # The result itself is unchanged — the chain still degrades to a link.
        assert result.source == "doi"
        assert result.content_kind == "none"

        # Anchored, not a bare substring: "13 attempts failed" contains
        # "3 attempts failed", and Tier 0 records once per fetcher-supplied
        # source, so a two-digit count is reachable in production.
        assert "nothing was retrieved; 3 attempts failed (OSError)" in caplog.text
        # And on the result, which is what a caller can branch on (#603).
        assert result.tier_faults == ["OSError", "OSError", "OSError"]
        # Three attempts are made on this path: the Europe PMC search, the ID
        # Converter, and Unpaywall. The PDF-render lookup does not run — it is
        # gated on xml_failed, which only the Tier 1a block sets, and Tier 1a
        # is skipped without a pmc_id.
        assert "had nothing" not in caplog.text

    def test_a_chain_that_was_offered_nothing_reports_absences_not_failures(self, caplog):
        """The control: the same empty-handed result, a different cause.

        Every source answers, and answers that it has nothing. Point 2 of the
        issue — "all nine raised" must read differently from "all nine
        returned empty" — is exactly this pair of tests, and the pair only
        works if the two produce different text.
        """
        empty_search = MagicMock()
        empty_search.status_code = 200
        empty_search.content = json.dumps({"resultList": {"result": []}}).encode()
        unpaywall_404 = MagicMock()
        unpaywall_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(
                service,
                "_http_get",
                side_effect=[empty_search, _idconv_miss(), unpaywall_404],
            ),
        ):
            result = service.fetch_fulltext(doi="10.1/test", pmid="456")

        assert result.source == "doi"
        # Same three attempts as the test above, same empty-handed result —
        # and it must not say anything failed.
        assert "nothing was retrieved; 3 sources had nothing" in caplog.text
        assert "failed" not in caplog.text
        assert result.tier_faults == []

    def test_an_unreachable_source_is_a_failure_not_an_absence(self, caplog):
        """The regression this pair was blind to.

        Every source returning HTTP 503 is a lost network or a firewall. Both
        resolvers used to report it by returning ``None`` — the same thing an
        empty result set returns — so a total outage produced the summary that
        means "an ordinary paywalled paper", which is issue #67 verbatim.
        """
        down = MagicMock()
        down.status_code = 503

        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=down),
        ):
            result = service.fetch_fulltext(doi="10.1/test", pmid="456")

        assert result.source == "doi"
        assert "3 attempts failed (FullTextError)" in caplog.text
        assert "had nothing" not in caplog.text
        assert result.tier_faults == ["FullTextError", "FullTextError", "FullTextError"]

    def test_the_abstract_only_exit_carries_the_same_report(self, caplog):
        """The one warning that already existed keeps working, and gains the count.

        It used to be the *only* warning on this path, which is what made the
        total failure quieter than the partial one — so its count is asserted
        exactly, not by a substring both branches satisfy.
        """
        body_less = MagicMock()
        body_less.status_code = 200
        body_less.content = (FIXTURES / "abstract_only_article.xml").read_bytes()
        unpaywall_404 = MagicMock()
        unpaywall_404.status_code = 404

        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(
                service,
                "_http_get",
                # Every request the chain makes is supplied. Letting the list
                # run out instead made StopIteration the second recorded type,
                # so the only multi-type summary in the suite was a mock
                # artefact and the count moved whenever a tier was added.
                side_effect=[
                    body_less,  # Tier 1a: Europe PMC, abstract but no body
                    OSError("network is down"),  # Tier 1c: NCBI PMC
                    OSError("network is down"),  # Tier 1c: PMC Open Data's listing
                    OSError("network is down"),  # Tier 1b: Europe PMC search
                    # No Tier 1b′: a well-formed caller ID may be superseded
                    # by the search hit alone (#304), so the converter is not
                    # asked once it has failed.
                    unpaywall_404,  # Tier 2: Unpaywall has no OA copy
                ],
            ),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test")

        assert result.content_kind == "abstract"
        assert (
            "returning the abstract only; 3 attempts failed (OSError); 1 source had nothing"
            in caplog.text
        )
        assert result.tier_faults == ["OSError", "OSError", "OSError"]

    def test_a_successful_retrieval_reports_nothing(self, caplog):
        """Negative control: the warning is not simply always emitted."""
        full_text = MagicMock()
        full_text.status_code = 200
        full_text.content = (FIXTURES / "sample_article.xml").read_bytes()

        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=full_text),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123")

        assert result.content_kind == "fulltext"
        assert caplog.text == ""
        assert result.tier_faults == []

    def test_a_chain_that_failed_and_then_recovered_stays_silent(self, caplog):
        """Stronger than the control above, which never fails an attempt.

        A per-attempt warning would put a line into every bulk run for every
        transient blip on a chain that went on to succeed. Only exhaustion is
        worth a WARNING.
        """
        full_text = MagicMock()
        full_text.status_code = 200
        full_text.content = (FIXTURES / "sample_article.xml").read_bytes()
        idconv_hit = MagicMock()
        idconv_hit.status_code = 200
        idconv_hit.content = json.dumps({"records": [{"pmcid": "PMC123", "live": "true"}]}).encode()

        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(
                service,
                "_http_get",
                # The Europe PMC search blips; the ID Converter recovers the
                # PMC ID and Europe PMC then serves the article.
                side_effect=[OSError("transient"), idconv_hit, full_text],
            ),
        ):
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.content_kind == "fulltext"
        assert caplog.text == ""
        # Silent in the log, and still on the result: the blip a caller may
        # want to know about without a WARNING per transient fault (#603).
        assert result.tier_faults == ["OSError"]

    def test_a_pdf_returned_after_the_structured_sources_failed_says_they_did(self, caplog):
        """Issue #603's own case: the PDF tier returns, so nothing is logged.

        Europe PMC's and NCBI's JATS both answer 503, as do PMC Open Data's
        listing (#751) and Tier 1d's PDF. The chain ends at the PDF tier,
        before the exhaustion report, so only ``tier_faults`` tells the caller
        the better sources were down and a retry may do more than fetch the
        same PDF.
        """
        down = MagicMock()
        down.status_code = 503
        search = MagicMock()
        search.status_code = 200
        search.content = json.dumps(
            {
                "resultList": {
                    "result": [
                        {
                            "pmcid": "PMC123",
                            "inEPMC": "N",
                            "fullTextUrlList": {
                                "fullTextUrl": [
                                    {
                                        "site": "Europe_PMC",
                                        "documentStyle": "pdf",
                                        "availabilityCode": "OA",
                                        "url": "https://ex/a.pdf",
                                    }
                                ]
                            },
                        }
                    ]
                }
            }
        ).encode()
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        with (
            caplog.at_level("WARNING"),
            patch.object(
                service,
                "_http_get",
                # Tier 1a, Tier 1c's two, the Europe PMC search, Tier 1d's download.
                side_effect=[down, down, down, search, down],
            ),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test", identifier="x")

        assert (result.source, result.pdf_url) == ("europepmc_pdf", "https://ex/a.pdf")
        assert result.tier_faults == ["FullTextError", "FullTextError", "FullTextError"]
        assert "No full text found" not in caplog.text

    def test_a_cache_hit_carries_no_faults(self, tmp_path):
        """No chain ran, so a cached result has nothing to report (#603)."""
        cache = FullTextCache(tmp_path)
        cache.save_html("<p>cached</p>", _sanitize_identifier("10.1/test"))
        service = FullTextService(email="test@example.com", cache=cache)
        with patch.object(service, "_http_get", side_effect=AssertionError("no request")):
            result = service.fetch_fulltext(doi="10.1/test", identifier="10.1/test")

        assert result.source == "cached"
        assert result.tier_faults == []

    def test_the_faults_keep_the_order_they_happened_in(self):
        """Not the WARNING's ``sorted(set(...))``, which every one-name case passes.

        The first request fails in transport and every later one answers 503,
        so a sorted list would put ``FullTextError`` first.
        """
        down = MagicMock()
        down.status_code = 503
        answers = iter([OSError("network is down")])

        def http_get(*args: object, **kwargs: object) -> MagicMock:
            for exc in answers:
                raise exc
            return down

        service = FullTextService(email="test@example.com")
        with patch.object(service, "_http_get", side_effect=http_get):
            result = service.fetch_fulltext(doi="10.1/test", pmid="456")

        assert result.tier_faults == ["OSError", "FullTextError", "FullTextError"]

    def test_a_call_with_identifiers_that_all_failed_does_not_blame_the_caller(self, caplog):
        """The third empty-handed exit, which reported nothing at all.

        With a ``pmc_id`` and no DOI or PMID there is no fallback URL, so the
        chain raises. It used to raise ``No identifiers provided`` — an
        identifier *was* provided — and skipped the summary entirely, which is
        the same misdirection as #67 on the one path that has no result to
        return.
        """
        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", side_effect=OSError("network is down")),
            pytest.raises(FullTextError, match="no DOI or PMID to fall back on"),
        ):
            service.fetch_fulltext(pmc_id="PMC123")

        assert "3 attempts failed (OSError)" in caplog.text

    def test_a_call_with_no_identifiers_at_all_still_says_so(self, caplog):
        """The documented escaping case keeps its message — and stays quiet.

        An empty call is not an exhausted chain: no source was asked
        anything, so summarising the attempts would describe a run that never
        happened.
        """
        service = FullTextService(email="test@example.com")
        with caplog.at_level("WARNING"):
            with pytest.raises(FullTextError, match="No identifiers provided") as raised:
                service.fetch_fulltext()

        assert caplog.text == ""
        # Not the exhaustion error, nor the internal absence signal (#565).
        assert type(raised.value) is FullTextError

    def test_an_article_404_is_an_absence_from_every_source(self, caplog):
        """One status code must not land in two buckets for the same reason.

        Europe PMC mapped an article 404 to an absence while NCBI and the
        fetcher-URL helper mapped it to a fault, so a paper both PMC endpoints
        404 on reported failures beside its absences — putting an ordinary
        stale URL into the bucket the manual tells operators to act on.

        A *search* endpoint is the exception, and deliberately so: Europe PMC
        answers "no such paper" with HTTP 200 and an empty result list, so a
        404 there means the API path is wrong, which is a fault. Hence the
        one failed attempt below, and PMC Open Data's listing, a bucket
        listing that cannot 404 for a missing article (#751), the second.
        """
        missing = MagicMock()
        missing.status_code = 404

        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=missing),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", doi="10.1/test")

        assert result.source == "doi"
        # Europe PMC, NCBI and Unpaywall each answered "not here"; only the
        # render-URL search and the bucket's listing count as broken.
        assert "2 attempts failed (FullTextError); 3 sources had nothing" in caplog.text

    def test_a_fetcher_supplied_url_that_404s_is_an_absence(self, caplog):
        """Tier 0's own 404, which used to be a fault.

        A stored source URL going stale is ordinary — bioRxiv reorganises,
        a publisher moves a path — and counting it as a failure inflated the
        actionable bucket for every corpus with fetcher-supplied sources.
        """
        missing = MagicMock()
        missing.status_code = 404
        sources = [FullTextSourceEntry(source="biorxiv", url="http://x/a.xml", format="xml")]

        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=missing),
        ):
            service.fetch_fulltext(fulltext_sources=sources, pmid="456")

        # The Tier 0 entry is the absence. The two faults are the Europe PMC
        # search and the ID Converter, both endpoint 404s — see the test above
        # for why those stay faults.
        assert "2 attempts failed (FullTextError); 1 source had nothing" in caplog.text


class TestACorruptCacheEntryDoesNotAbortTheRun:
    """A cache read is best-effort, exactly as a cache write is (#71).

    ``_check_cache`` was called unguarded and ``get_html`` does a bare
    ``read_text``, so a file truncated mid-multibyte-sequence raised
    ``UnicodeDecodeError`` straight out of ``fetch_fulltext()`` — a hard stop
    where re-fetching over the network was available, and one bad file made a
    paper permanently unfetchable.
    """

    CACHE_ID = _sanitize_identifier("10.1234/test")

    def _cache_holding_a_corrupt_entry(self, tmp_path) -> FullTextCache:
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html("<p>whatever was there before</p>", self.CACHE_ID)
        path = tmp_path / "html" / f"{self.CACHE_ID}.html"
        # Truncated mid-multibyte-sequence: what a killed process, a full
        # disk or a filesystem fault leaves behind.
        path.write_bytes("<p>Ω</p>".encode()[:4])
        return cache

    @staticmethod
    def _full_text_response() -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "sample_article.xml").read_bytes()
        return resp

    def test_the_corrupt_entry_really_is_unreadable(self, tmp_path):
        """Negative control: without it every test below could be vacuous."""
        cache = self._cache_holding_a_corrupt_entry(tmp_path)

        with pytest.raises(UnicodeDecodeError):
            cache.get_html(self.CACHE_ID)

    def test_an_unreadable_entry_falls_through_to_the_network(self, tmp_path):
        cache = self._cache_holding_a_corrupt_entry(tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)

        with patch.object(service, "_http_get", return_value=self._full_text_response()):
            result = service.fetch_fulltext(pmc_id="PMC123", identifier="10.1234/test")

        assert result.source == "europepmc"
        assert result.content_kind == "fulltext"

    def test_the_unreadable_entry_is_warned_about(self, tmp_path, caplog):
        """Per article, unlike the write warning.

        A failed *write* is a property of the directory, so it is said once;
        an unreadable file is a property of that one file, and naming it is
        what lets an operator find it.

        Two *different* corrupt articles are used rather than two runs over
        one, because a run heals the entry it could not read. Once-per-service
        gating would suppress the second line, which is the regression this
        guards; asserting a single warning from a single fetch would not.
        """
        cache = self._cache_holding_a_corrupt_entry(tmp_path)
        other = _sanitize_identifier("10.1234/other")
        cache.save_html("<p>x</p>", other)
        (tmp_path / "html" / f"{other}.html").write_bytes("<p>Ω</p>".encode()[:4])
        service = FullTextService(email="test@example.com", cache=cache)

        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=self._full_text_response()),
        ):
            service.fetch_fulltext(pmc_id="PMC123", identifier="10.1234/test")
            service.fetch_fulltext(pmc_id="PMC123", identifier="10.1234/other")

        warnings = [r for r in caplog.records if "Could not read the cached" in r.message]
        assert len(warnings) == 2
        assert {self.CACHE_ID, other} == {w.args[0] for w in warnings}

    def test_the_warning_names_the_exception_type(self, tmp_path, caplog):
        """So a bmlib bug does not read as an ordinary bad file.

        ``%s`` on the exception renders its message alone, and an
        ``AttributeError`` printed under a sentence about an unreadable cache
        file is #72's failure in miniature. ``_TierFailures`` renders the type
        for exactly this reason, and a bare ``OSError()`` would otherwise
        print an empty pair of brackets.
        """
        cache = self._cache_holding_a_corrupt_entry(tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)

        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=self._full_text_response()),
        ):
            service.fetch_fulltext(pmc_id="PMC123", identifier="10.1234/test")

        assert "UnicodeDecodeError" in caplog.text

    def test_an_entry_that_fails_for_any_other_reason_falls_through_too(self, tmp_path):
        """The guard is deliberately broad, and narrowing it restores the bug.

        A decode error is only the shape #71 was reported in. A cached file
        the process cannot read — wrong permissions, an I/O fault, a path
        that is not a regular file — fails with an ``OSError`` instead, and a
        guard written for ``UnicodeDecodeError`` alone would let that abort
        the run exactly as before. Provoked with a directory standing where
        the file should be, which raises for every user including root.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        (tmp_path / "html" / f"{self.CACHE_ID}.html").mkdir()
        service = FullTextService(email="test@example.com", cache=cache)

        with patch.object(service, "_http_get", return_value=self._full_text_response()):
            result = service.fetch_fulltext(pmc_id="PMC123", identifier="10.1234/test")

        assert result.source == "europepmc"
        assert result.content_kind == "fulltext"

    def test_a_successful_re_fetch_replaces_the_bad_entry(self, tmp_path):
        """Which is why the guard does not delete the file it could not read."""
        cache = self._cache_holding_a_corrupt_entry(tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)

        with patch.object(service, "_http_get", return_value=self._full_text_response()):
            service.fetch_fulltext(pmc_id="PMC123", identifier="10.1234/test")

        assert "<h1>" in (cache.get_html(self.CACHE_ID) or "")

    def test_a_readable_entry_is_still_served_from_cache(self, tmp_path):
        """Negative control: the guard does not swallow good cache hits."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html("<h1>Cached</h1>", self.CACHE_ID)
        service = FullTextService(email="test@example.com", cache=cache)

        with patch.object(service, "_http_get") as mock_get:
            result = service.fetch_fulltext(pmc_id="PMC123", identifier="10.1234/test")
            mock_get.assert_not_called()

        assert result.source == "cached"


class TestACorruptCacheEntryHeals:
    """Falling through to the network is not enough on its own.

    "A successful re-fetch overwrites it" holds only when the chain returns
    JATS full text. An article served as a PDF writes ``pdfs/`` and never
    touches ``html/``, and because the undecodable HTML entry is consulted
    *first*, the freshly cached PDF is unreachable behind it — so the article
    warns and re-downloads on every run, permanently. The unreadable entry is
    therefore moved aside rather than left in place.
    """

    CACHE_ID = _sanitize_identifier("10.1234/test")
    PDF_MAGIC = b"%PDF-1.4 fake content for testing"

    def _cache_holding_a_corrupt_entry(self, tmp_path) -> FullTextCache:
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html("<p>whatever was there before</p>", self.CACHE_ID)
        (tmp_path / "html" / f"{self.CACHE_ID}.html").write_bytes("<p>Ω</p>".encode()[:4])
        return cache

    def _resolve_via_unpaywall_pdf(self, service) -> object:
        search_empty = MagicMock()
        search_empty.status_code = 200
        search_empty.content = json.dumps({"resultList": {"result": []}}).encode()
        unpaywall = MagicMock()
        unpaywall.status_code = 200
        unpaywall.content = json.dumps(
            {"best_oa_location": {"url_for_pdf": "https://example.com/paper.pdf"}}
        ).encode()
        pdf = MagicMock()
        pdf.status_code = 200
        pdf.content = self.PDF_MAGIC
        return patch.object(
            service,
            "_http_get",
            side_effect=[search_empty, _idconv_miss(), unpaywall, pdf],
        )

    def test_an_article_served_as_a_pdf_is_cached_on_the_next_run(self, tmp_path):
        cache = self._cache_holding_a_corrupt_entry(tmp_path)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)

        with self._resolve_via_unpaywall_pdf(service):
            first = service.fetch_fulltext(doi="10.1234/test", identifier="10.1234/test")
        assert first.source == "unpaywall"

        with patch.object(service, "_http_get") as mock_get:
            second = service.fetch_fulltext(doi="10.1234/test", identifier="10.1234/test")
            mock_get.assert_not_called()

        assert second.source == "cached"
        assert second.file_path is not None

    def test_the_unreadable_bytes_are_kept_beside_the_cache(self, tmp_path):
        """Moved aside, not deleted — a failed re-fetch leaves the evidence."""
        cache = self._cache_holding_a_corrupt_entry(tmp_path)
        corrupt = (tmp_path / "html" / f"{self.CACHE_ID}.html").read_bytes()
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)

        with self._resolve_via_unpaywall_pdf(service):
            service.fetch_fulltext(doi="10.1234/test", identifier="10.1234/test")

        aside = tmp_path / "html" / f"{self.CACHE_ID}.html.corrupt"
        assert aside.read_bytes() == corrupt

    def test_a_retrieval_that_also_fails_does_not_lose_the_entry(self, tmp_path):
        """Negative control: nothing is destroyed when the network is down too."""
        cache = self._cache_holding_a_corrupt_entry(tmp_path)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)

        with patch.object(service, "_http_get", side_effect=OSError("network down")):
            service.fetch_fulltext(doi="10.1234/test", identifier="10.1234/test")

        assert (tmp_path / "html" / f"{self.CACHE_ID}.html.corrupt").exists()

    def test_a_broken_pdf_backend_is_not_blamed_on_the_cache(self, tmp_path):
        """``_check_cache`` re-extracts, so a converter fault reaches its guard.

        Narrowed to ``ImportError``, a ``ValueError`` from ``get_converter()``
        escaped ``_attach_pdf_text`` entirely and surfaced two frames up as
        "could not read the cached full text" — discarding a cached PDF that
        read perfectly, and re-downloading it into the identical deterministic
        fault. It is reported where it happens instead.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF_MAGIC, self.CACHE_ID)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=True)

        with (
            patch("bmlib.fulltext.service.get_converter", side_effect=ValueError("no such")),
            patch.object(service, "_http_get") as mock_get,
        ):
            result = service.fetch_fulltext(doi="10.1234/test", identifier="10.1234/test")
            mock_get.assert_not_called()

        assert result.source == "cached"
        assert result.file_path is not None


class TestCacheWriteFailuresAreReported:
    """A cache that cannot be written to means every run re-fetches — say so once."""

    @staticmethod
    def _service_with_an_unwritable_cache(tmp_path) -> FullTextService:
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html = MagicMock(side_effect=OSError("read-only file system"))
        return FullTextService(email="test@example.com", cache=cache)

    @staticmethod
    def _full_text_response() -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "sample_article.xml").read_bytes()
        return resp

    def test_a_failed_cache_write_is_warned_about(self, tmp_path, caplog):
        service = self._service_with_an_unwritable_cache(tmp_path)
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=self._full_text_response()),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", identifier="10.1/test")

        # The retrieval itself still succeeds — the content is already in hand.
        assert result.content_kind == "fulltext"
        assert "cache" in caplog.text.lower()
        # Report what was raised rather than asserting the cause, as the
        # conventions require of every guarded optional path.
        assert "read-only file system" in caplog.text

    def test_a_real_full_disk_is_reported_the_same_way(self, tmp_path, caplog, monkeypatch):
        """The seam #70 actually changed, exercised without a mock.

        Every other test in this class fakes the failure by replacing
        ``save_html`` outright, so the real ``atomic_write`` never runs in a
        service-level test at all — and #70 turned ``save_html`` from a method
        that never raised into one that does. Faulting ``os.fsync`` instead
        drives the genuine path: the write raises, the retrieval still
        succeeds, and nothing is left in the cache directory.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)

        def no_space(fd: int) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(os, "fsync", no_space)

        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=self._full_text_response()),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", identifier="10.1/test")

        assert result.content_kind == "fulltext"
        assert "No space left on device" in caplog.text
        assert cache.get_html(_sanitize_identifier("10.1/test")) is None
        assert list((tmp_path / "html").iterdir()) == []

    def test_the_cache_write_warning_is_said_once(self, tmp_path, caplog):
        """The cause is a property of the directory, not of the article.

        Warning per article would put one line per paper into a bulk run's
        log; the ``bmlib[pdf]`` warning set the one-shot precedent.
        """
        service = self._service_with_an_unwritable_cache(tmp_path)
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", return_value=self._full_text_response()),
        ):
            for n in range(3):
                service.fetch_fulltext(pmc_id="PMC123", identifier=f"10.1/test-{n}")

        assert len([r for r in caplog.records if "cache" in r.getMessage().lower()]) == 1

    def test_a_failed_pdf_cache_write_is_warned_about_too(self, tmp_path, caplog):
        """The half that was silent.

        An unwritable directory stops PDFs caching exactly as it stops HTML,
        and a corpus served mostly by Unpaywall never writes HTML at all — so
        a warning only the HTML path could emit stayed silent for precisely
        the callers it was meant to reach. Worse, the failure was folded into
        the download's own handler and logged as "PDF download failed", which
        names the wrong thing.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf = MagicMock(side_effect=OSError("read-only file system"))
        service = FullTextService(email="test@example.com", cache=cache)

        empty_search = MagicMock()
        empty_search.status_code = 200
        empty_search.content = json.dumps({"resultList": {"result": []}}).encode()
        unpaywall = MagicMock()
        unpaywall.status_code = 200
        unpaywall.content = json.dumps(
            {"best_oa_location": {"url_for_pdf": "http://x/a.pdf"}}
        ).encode()
        pdf = MagicMock()
        pdf.status_code = 200
        pdf.content = b"%PDF-1.4 fake"

        with (
            caplog.at_level("WARNING"),
            patch.object(
                service, "_http_get", side_effect=[empty_search, _idconv_miss(), unpaywall, pdf]
            ),
        ):
            result = service.fetch_fulltext(doi="10.1/test", identifier="10.1/test")

        # The PDF URL is still returned — only the caching failed.
        assert result.pdf_url == "http://x/a.pdf"
        assert result.file_path is None
        assert "read-only file system" in caplog.text

    def test_html_and_pdf_write_failures_share_one_warning(self, tmp_path, caplog):
        """One unwritable directory, one line — not one per format."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html = MagicMock(side_effect=OSError("read-only file system"))
        cache.save_pdf = MagicMock(side_effect=OSError("read-only file system"))
        service = FullTextService(email="test@example.com", cache=cache)

        empty_search = MagicMock()
        empty_search.status_code = 200
        empty_search.content = json.dumps({"resultList": {"result": []}}).encode()
        unpaywall = MagicMock()
        unpaywall.status_code = 200
        unpaywall.content = json.dumps(
            {"best_oa_location": {"url_for_pdf": "http://x/a.pdf"}}
        ).encode()
        pdf = MagicMock()
        pdf.status_code = 200
        pdf.content = b"%PDF-1.4 fake"

        with caplog.at_level("WARNING"):
            with patch.object(service, "_http_get", return_value=self._full_text_response()):
                service.fetch_fulltext(pmc_id="PMC123", identifier="10.1/html")
            with patch.object(
                service, "_http_get", side_effect=[empty_search, _idconv_miss(), unpaywall, pdf]
            ):
                service.fetch_fulltext(doi="10.1/test", identifier="10.1/pdf")

        assert len([r for r in caplog.records if "full-text cache" in r.getMessage()]) == 1


class TestAnUncreatableCacheDirectoryDoesNotAbortConstruction:
    """#75 — the last place in fulltext/ where the cache was not best-effort.

    Everywhere else already degrades: a failed write warns once (#67), a
    failed read falls through to the network and quarantines the entry (#71).
    The one place it was fatal is the one place the caller has done nothing
    wrong yet.

    The faults below are real filesystem and stdlib faults, not a stubbed
    constructor, so each test exercises the exception the platform actually
    raises rather than one chosen to match the guard.
    """

    @staticmethod
    def _default_dir_at(path, monkeypatch) -> Path:
        """Point the default cache location at ``path``, and return it.

        Every test here goes through this one seam so a rename of
        ``_default_cache_dir`` breaks them together rather than breaking the
        negative controls separately from what they control.
        """
        monkeypatch.setattr("bmlib.fulltext.cache._default_cache_dir", lambda: path)
        return path

    @classmethod
    def _blocked_default_dir(cls, tmp_path, monkeypatch) -> Path:
        """Point the default cache location at a file, and return it."""
        blocker = tmp_path / "notadir"
        blocker.write_text("I am a file, not a directory")
        return cls._default_dir_at(blocker, monkeypatch)

    def test_a_file_in_the_way_leaves_a_service_with_no_cache(self, tmp_path, monkeypatch):
        """Also the "no fallback location" half of the decision.

        A guard that relocated to a temp directory would leave
        ``service.cache`` set, so this fails under that change too.
        """
        self._blocked_default_dir(tmp_path, monkeypatch)

        service = FullTextService(email="test@example.com")

        assert service.cache is None

    def test_a_usable_default_directory_still_yields_a_cache(self, tmp_path, monkeypatch):
        """Negative control for every ``cache is None`` assertion here.

        A guard that returned ``None`` unconditionally — or a fault that never
        fired — would satisfy those assertions while proving nothing.
        """
        self._default_dir_at(tmp_path / "fresh", monkeypatch)

        service = FullTextService(email="test@example.com")

        assert isinstance(service.cache, FullTextCache)

    def test_an_unexpected_error_from_the_cache_still_propagates(self, monkeypatch):
        """The upper bound on the guard, which prose alone cannot hold.

        ``except (OSError, RuntimeError)`` is deliberately not
        ``except Exception``: inside that one constructor ``RuntimeError`` has
        exactly one source, so a bmlib bug must still surface as one. Widening
        the guard catches strictly more, so nothing already here can fail on
        it — this is the test that does.
        """

        def _exploding_cache():
            raise ValueError("a bmlib bug, not an environment fault")

        monkeypatch.setattr("bmlib.fulltext.service.FullTextCache", _exploding_cache)

        with pytest.raises(ValueError, match="a bmlib bug"):
            FullTextService(email="test@example.com")

    def test_a_home_directory_that_cannot_be_determined_is_survived(self, monkeypatch):
        """The half ``except OSError`` alone would miss.

        ``_default_cache_dir()`` runs before any ``mkdir`` and calls
        ``Path.home()``, which raises ``RuntimeError`` — not ``OSError`` —
        when there is no ``HOME`` and no passwd entry, which is an ordinary
        distroless container.
        """
        monkeypatch.setattr(os.path, "expanduser", lambda p: p)
        # Precondition: assert the mechanism, so a future Python changing how
        # Path.home() resolves fails loudly here instead of leaving the test
        # passing for the wrong reason.
        with pytest.raises(RuntimeError):
            Path.home()

        service = FullTextService(email="test@example.com")

        assert service.cache is None

    def test_the_warning_names_what_was_raised(self, tmp_path, monkeypatch, caplog):
        """A bmlib bug must not read as an ordinary environment fault (#71).

        ``str()`` on a ``FileExistsError`` carries the errno and the path but
        never the class name, so the type is interpolated separately.
        """
        blocker = self._blocked_default_dir(tmp_path, monkeypatch)

        with caplog.at_level("WARNING"):
            FullTextService(email="test@example.com")

        assert "FileExistsError" in caplog.text
        assert str(blocker) in caplog.text
        # Says what it costs the operator, in the words the unwritable-cache
        # warning already uses — the same fault with the same consequence.
        assert "re-fetch" in caplog.text.lower()

    def test_the_warning_names_the_cost_and_a_remedy(self, tmp_path, monkeypatch, caplog):
        """ "Nothing will be cached" alone understates the degraded run.

        A PDF is fetched *into* the cache, so with no cache it is not fetched
        at all and a PDF-only article comes back as a bare URL. That is lost
        content, not repeated traffic, and an operator told only about caching
        would go looking for a network fault. The remedy is named because it
        is the one sentence that ends the problem, as
        :meth:`_attach_pdf_text`'s warning already does for ``bmlib[pdf]``.
        """
        self._blocked_default_dir(tmp_path, monkeypatch)

        with caplog.at_level("WARNING"):
            FullTextService(email="test@example.com")

        assert "bare URL" in caplog.text
        assert "cache_dir" in caplog.text

    def test_a_caller_supplied_cache_never_reaches_the_guard(self, tmp_path, monkeypatch):
        """An explicit cache is used as given, fault in the default or not."""
        self._blocked_default_dir(tmp_path, monkeypatch)
        supplied = FullTextCache(cache_dir=tmp_path / "mine")

        service = FullTextService(email="test@example.com", cache=supplied)

        assert service.cache is supplied

    def test_retrieval_still_works_with_no_cache(self, tmp_path, monkeypatch, caplog):
        """Degrading must degrade, not relocate the crash to the first fetch.

        Every ``self.cache`` use site is already guarded, so no new plumbing
        was needed — but "already guarded" is a claim about code that had
        never run, since ``self.cache`` could not be ``None`` before #75.
        This is what executes it.

        The silence assertion is what *pins* those guards, and it is not a
        stylistic preference about logs. Delete either
        ``self.cache is not None`` check and the retrieval still succeeds:
        ``_check_cache(None, ...)`` raises ``AttributeError`` into #71's
        best-effort read handler and ``_cache_html`` raises into #67's write
        handler, so the only symptom is a pair of WARNINGs blaming the
        environment for a bmlib bug — per article, per run. That is the exact
        failure those two issues exist to prevent, and without this assertion
        the whole suite stays green through it.
        """
        self._blocked_default_dir(tmp_path, monkeypatch)
        service = FullTextService(email="test@example.com")
        assert service.cache is None

        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "sample_article.xml").read_bytes()

        # The construction warning above is expected; only the retrieval is
        # required to be quiet.
        caplog.clear()
        with (
            caplog.at_level(logging.DEBUG),
            patch.object(service, "_http_get", return_value=resp),
        ):
            result = service.fetch_fulltext(pmc_id="PMC123", identifier="10.1/test")

        assert result.source == "europepmc"
        assert result.content_kind == "fulltext"
        assert result.html is not None

        noisy = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
        assert noisy == []

    def test_nothing_is_written_where_the_cache_would_have_gone(self, tmp_path, monkeypatch):
        """Nothing is created, and the blocking file is left exactly as it was.

        A guard that swallowed the fault but left a half-built cache behind
        would pass every assertion above. This is also the "no writability
        probe" half of the decision: a probe would litter the operator's cache
        directory with a file that is not an article, and this asserts the
        directory holds nothing but what the test put there.
        """
        blocker = self._blocked_default_dir(tmp_path, monkeypatch)
        service = FullTextService(email="test@example.com")

        resp = MagicMock()
        resp.status_code = 200
        resp.content = (FIXTURES / "sample_article.xml").read_bytes()

        with patch.object(service, "_http_get", return_value=resp):
            service.fetch_fulltext(pmc_id="PMC123", identifier="10.1/test")

        assert blocker.is_file()
        assert blocker.read_text() == "I am a file, not a directory"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["notadir"]

    @staticmethod
    def _unpaywall_pdf_only() -> list[MagicMock]:
        """Europe PMC finds nothing; Unpaywall offers a free PDF."""
        search = MagicMock()
        search.status_code = 200
        search.content = json.dumps({"resultList": {"result": []}}).encode()

        unpaywall = MagicMock()
        unpaywall.status_code = 200
        unpaywall.content = json.dumps(
            {"best_oa_location": {"url_for_pdf": "https://example.com/paper.pdf"}}
        ).encode()
        return [search, _idconv_miss(), unpaywall]

    def test_a_pdf_left_as_a_url_does_not_blame_a_missing_identifier(
        self, tmp_path, monkeypatch, caplog
    ):
        """The one dead branch that starts lying once it is reachable.

        ``if not cache_id or not self.cache:`` logged "no identifier was
        given" for both. With a failed cache and an identifier in hand that is
        simply false, and it is the only line the operator gets about why a
        PDF they asked to have extracted was left as a URL.
        """
        self._blocked_default_dir(tmp_path, monkeypatch)
        service = FullTextService(email="test@example.com", convert_pdfs=True)

        caplog.clear()
        with (
            caplog.at_level(logging.DEBUG),
            patch.object(service, "_http_get", side_effect=self._unpaywall_pdf_only()),
        ):
            result = service.fetch_fulltext(doi="10.1/test", identifier="10.1/test")

        assert result.pdf_url == "https://example.com/paper.pdf"
        assert "no identifier was given" not in caplog.text
        assert "cache could not be created" in caplog.text

    def test_the_no_cache_pdf_line_stays_at_debug(self, tmp_path, monkeypatch, caplog):
        """It repeats per article, and construction already said it.

        ``caplog.text`` cannot tell DEBUG from WARNING, so the test above
        would pass just as well if this line were promoted — and a bulk run
        would then carry one operator-visible line per paper restating the
        startup warning. The sibling "no identifier" line stays at INFO
        because nothing warned about an identifier the caller had not passed.
        """
        self._blocked_default_dir(tmp_path, monkeypatch)
        service = FullTextService(email="test@example.com", convert_pdfs=True)

        caplog.clear()
        with (
            caplog.at_level(logging.DEBUG),
            patch.object(service, "_http_get", side_effect=self._unpaywall_pdf_only()),
        ):
            service.fetch_fulltext(doi="10.1/test", identifier="10.1/test")

        matched = [r for r in caplog.records if "cache could not be created" in r.getMessage()]
        assert [r.levelno for r in matched] == [logging.DEBUG]

    def test_the_no_cache_pdf_line_is_not_gated_on_convert_pdfs(
        self, tmp_path, monkeypatch, caplog
    ):
        """The caller who turned extraction off is the one who wanted the file.

        The ``convert_pdfs`` gate on the sibling branch is right there — that
        message is *about* extraction. Here the download is skipped either
        way, so ``file_path`` is lost whatever the flag says, and gating the
        only diagnostic on it leaves that caller with nothing at any level.
        """
        self._blocked_default_dir(tmp_path, monkeypatch)
        service = FullTextService(email="test@example.com", convert_pdfs=False)

        caplog.clear()
        with (
            caplog.at_level(logging.DEBUG),
            patch.object(service, "_http_get", side_effect=self._unpaywall_pdf_only()),
        ):
            result = service.fetch_fulltext(doi="10.1/test", identifier="10.1/test")

        assert result.file_path is None
        assert "cache could not be created" in caplog.text

    def test_no_cache_and_no_identifier_reports_the_cache(self, tmp_path, monkeypatch, caplog):
        """Which diagnostic wins when both are absent, now that both can be.

        Splitting the old single guard made the order a decided behaviour. The
        cache is reported because it is the fault the caller cannot fix per
        call: passing an ``identifier`` would change nothing here.
        """
        self._blocked_default_dir(tmp_path, monkeypatch)
        service = FullTextService(email="test@example.com", convert_pdfs=True)

        caplog.clear()
        with (
            caplog.at_level(logging.DEBUG),
            patch.object(service, "_http_get", side_effect=self._unpaywall_pdf_only()),
        ):
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.pdf_url == "https://example.com/paper.pdf"
        assert "cache could not be created" in caplog.text
        assert "no identifier was given" not in caplog.text

    def test_a_genuinely_missing_identifier_still_says_so(self, tmp_path, caplog):
        """Negative control: the message above is suppressed, not deleted.

        Without this, deleting the "no identifier was given" line outright
        would pass the test above while losing a real diagnostic.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=True)

        with (
            caplog.at_level("INFO"),
            patch.object(service, "_http_get", side_effect=self._unpaywall_pdf_only()),
        ):
            result = service.fetch_fulltext(doi="10.1/test")

        assert result.pdf_url == "https://example.com/paper.pdf"
        assert "no identifier was given" in caplog.text


class TestFreePDFAvailability:
    """Issue #79 — Tier 1d accepted ``availability == "Free"`` only.

    Europe PMC labels a ``fullTextUrl`` entry with a display string *and* a
    short code, and "Free" is the rare label. Measured over 600 recent
    MEDLINE records (``scripts/sample_free_pdf_urls.py``), of 326 entries with
    ``documentStyle == "pdf"``: 312 were "Open access" (95.7%) and 14 were
    "Free" (4.3%). Both are the identical ``?pdf=render`` URL on the identical
    host, so the tier was discarding about 95% of the PDFs it exists to find,
    with nothing logged at any level.
    """

    @staticmethod
    def _hit(
        style: str = "pdf",
        availability: object = "Open access",
        code: object = "OA",
        url: str = "https://ex/a.pdf",
    ) -> dict[str, object]:
        """One search hit carrying a single ``fullTextUrl`` entry.

        One builder for every test in this class, so a rejection test cannot
        pass because its fixture was malformed in some unrelated way — the
        acceptance tests use the same builder and would fail too.

        *Both* access fields are typed ``object`` rather than ``str | None``,
        because both are read from remote JSON and both are type-checked
        before being hashed. Typed narrowly, the malformed-code case could not
        be written at all — which is how the ``isinstance(code, str)`` guard
        came to be unpinned while its ``availability`` twin was covered.
        """
        entry: dict[str, object] = {"site": "Europe_PMC", "documentStyle": style, "url": url}
        if availability is not None:
            entry["availability"] = availability
        if code is not None:
            entry["availabilityCode"] = code
        return {"fullTextUrlList": {"fullTextUrl": [entry]}}

    def test_an_open_access_pdf_is_taken(self) -> None:
        """The 95.7% case that was being discarded."""
        assert _extract_free_pdf_url(self._hit()) == "https://ex/a.pdf"

    def test_a_free_pdf_is_still_taken(self) -> None:
        """The 4.3% case that already worked — the widening must not narrow."""
        hit = self._hit(availability="Free", code="F")
        assert _extract_free_pdf_url(hit) == "https://ex/a.pdf"

    def test_a_subscription_entry_is_rejected(self) -> None:
        """The whole point of an allow-list: never download a paywalled PDF."""
        hit = self._hit(availability="Subscription required", code="S")
        assert _extract_free_pdf_url(hit) is None

    def test_an_entry_with_no_code_falls_back_to_the_label(self) -> None:
        """Every entry in the 1,263-entry sample carried a code; nothing
        documents that they must, so the display string stays a fallback."""
        hit = self._hit(code=None)
        assert _extract_free_pdf_url(hit) == "https://ex/a.pdf"

    def test_an_empty_code_falls_back_to_the_label_rather_than_rejecting(self) -> None:
        """``if isinstance(code, str) and code:`` — the ``and code`` half.

        An empty ``availabilityCode`` is not a code bmlib failed to
        recognise; it is an entry that carried none, so it takes the display
        string's fallback. Nothing else in this class distinguishes that from
        ``if isinstance(code, str):``, which would reject this entry outright.
        """
        hit = self._hit(availability="Open access", code="")
        assert _extract_free_pdf_url(hit) == "https://ex/a.pdf"

    def test_a_non_string_availability_is_rejected_without_raising(self) -> None:
        """A malformed payload is an entry to skip, not a bmlib defect.

        ``x in frozenset`` hashes ``x``, so an ``availability`` arriving as a
        JSON object raised ``TypeError: unhashable type: 'dict'`` — and
        ``TypeError`` is in ``_BUG_TYPES``, so issue #72's new warning would
        have accused bmlib of a defect over Europe PMC's bytes.
        """
        hit = self._hit(availability={"value": "Open access"}, code=None)
        assert _extract_free_pdf_url(hit) is None

    def test_a_non_string_code_falls_back_to_the_label_without_raising(self) -> None:
        """The ``isinstance(code, str)`` half, which nothing else drives.

        A code arriving as a JSON object is not a code bmlib failed to
        recognise — it carries no access claim to under-credit — so it is read
        as no code at all and the label decides. Without the guard, ``x in
        frozenset`` hashes the dict and raises ``TypeError: unhashable type``,
        which is in ``_BUG_TYPES``: Europe PMC's malformed bytes would be
        reported as a bmlib defect, and would spend the one-shot
        ``bug:TypeError`` slot that a later real defect needs.
        """
        hit = self._hit(availability="Open access", code={"value": "OA"})
        assert _extract_free_pdf_url(hit) == "https://ex/a.pdf"

    def test_a_non_string_code_beside_a_paywalled_label_is_still_rejected(self) -> None:
        """The negative control for the fallback above: the label really decides."""
        hit = self._hit(availability="Subscription required", code={"value": "OA"})
        assert _extract_free_pdf_url(hit) is None

    def test_a_null_fulltexturl_is_skipped_rather_than_raising(self) -> None:
        """``.get(k, [])`` returns ``None``, not ``[]``, for a key present with a null.

        Iterating that raises ``TypeError`` — the same ``_BUG_TYPES`` false
        accusation ``_entry_is_free`` guards its own two reads against, one
        level up in the same payload.
        """
        assert _extract_free_pdf_url({"fullTextUrlList": {"fullTextUrl": None}}) is None
        assert _extract_free_pdf_url({"fullTextUrlList": {"fullTextUrl": 7}}) is None
        assert _extract_free_pdf_url({"fullTextUrlList": {}}) is None

    def test_a_free_entry_behind_a_paywalled_one_is_still_found(self) -> None:
        """The loop must keep looking, not stop at the first entry it cannot take.

        Real ``fullTextUrlList`` payloads carry several entries. First-match-
        wins would discard every render URL sitting behind a paywalled
        sibling — issue #79's failure mode in another guise — and every other
        test in this class drives a single-entry list.
        """
        hit: dict[str, object] = {
            "fullTextUrlList": {
                "fullTextUrl": [
                    {
                        "site": "Europe_PMC",
                        "documentStyle": "pdf",
                        "availability": "Subscription required",
                        "availabilityCode": "S",
                        "url": "https://publisher/paywalled.pdf",
                    },
                    {
                        "site": "Europe_PMC",
                        "documentStyle": "pdf",
                        "availability": "Open access",
                        "availabilityCode": "OA",
                        "url": "https://ex/free.pdf?pdf=render",
                    },
                ]
            }
        }
        assert _extract_free_pdf_url(hit) == "https://ex/free.pdf?pdf=render"

    def test_an_unknown_code_is_rejected_even_when_the_label_looks_free(self) -> None:
        """The under-credit rule, and the reason the code is authoritative.

        A future code bmlib has never seen must cost a retrieval rather than
        risk a paywalled download, so a present-but-unknown code is *not*
        allowed to fall back to the label it happens to carry.
        """
        hit = self._hit(availability="Open access", code="OA2")
        assert _extract_free_pdf_url(hit) is None

    def test_a_non_pdf_entry_is_rejected_however_free(self) -> None:
        """``documentStyle`` still gates: the HTML entry is not a PDF."""
        hit = self._hit(style="html")
        assert _extract_free_pdf_url(hit) is None

    def test_an_open_access_render_url_now_reaches_the_pdf_tier(self) -> None:
        """End to end: the tier fires where it used to fall through to a link."""
        search = MagicMock()
        search.status_code = 200
        search.content = json.dumps(
            {"resultList": {"result": [dict(self._hit(), inEPMC="N")]}}
        ).encode()
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        with patch.object(service, "_http_get", side_effect=[search, _idconv_miss()]):
            result = service.fetch_fulltext(doi="10.1/test", identifier=None)

        assert result.source == "europepmc_pdf"
        assert result.pdf_url == "https://ex/a.pdf"


class TestTier1dTakesEuropePMCsOwnCopy:
    """Issue #494 — Tier 1d took the first free PDF whatever its ``site``.

    Europe PMC's ``fullTextUrlList`` also lists free PDFs on ``Unpaywall``
    (a publisher's or repository's host) and ``PubMedCentral`` (NCBI's), *ahead* of its own:
    in a live draw of 1,400 records stratified by source and year
    (2026-10-18), all 440 carrying both had the other site's first, so the
    ``europepmc_pdf`` tier fetched another host's PDF. The extraction cases are
    bmlibrarian_lite's ``europepmc_free_pdf.json`` rule (hherb/bmlibrarian_lite#569).
    """

    @staticmethod
    def _entry(site: object, url: object = "https://europepmc.org/a?pdf=render") -> dict:
        entry: dict[str, object] = {"documentStyle": "pdf", "availabilityCode": "OA", "url": url}
        if site is not None:
            entry["site"] = site
        return entry

    @staticmethod
    def _hit(*entries: dict, **fields: object) -> dict[str, object]:
        return {"fullTextUrlList": {"fullTextUrl": list(entries)}, **fields}

    @pytest.mark.parametrize("other", ["Unpaywall", "PubMedCentral"])
    def test_another_sites_entry_listed_first_yields_to_europe_pmcs(self, other) -> None:
        hit = self._hit(
            self._entry(other, "https://www.frontiersin.org/a.pdf"),
            self._entry("Europe_PMC"),
        )
        assert _extract_free_pdf_url(hit) == "https://europepmc.org/a?pdf=render"

    def test_only_an_unpaywall_entry_gives_none(self) -> None:
        hit = self._hit(self._entry("Unpaywall", "https://www.medrxiv.org/a.full.pdf"))
        assert _extract_free_pdf_url(hit) is None

    @pytest.mark.parametrize("site", [None, "", {"name": "Europe_PMC"}, "europe_pmc"])
    def test_an_entry_naming_no_own_site_is_rejected_without_raising(self, site) -> None:
        """Absent, blank, mistyped or differently cased: it may be another host's."""
        assert _extract_free_pdf_url(self._hit(self._entry(site))) is None

    def test_a_preprints_fulltext_repo_url_is_accepted(self) -> None:
        url = "https://europepmc.org/api/fulltextRepo?pprId=PPR1&type=FILE&fileName=a.pdf"
        assert _extract_free_pdf_url(self._hit(self._entry("Europe_PMC", url))) == url

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_a_blank_url_is_skipped_for_a_later_one(self, blank) -> None:
        hit = self._hit(self._entry("Europe_PMC", blank), self._entry("Europe_PMC"))
        assert _extract_free_pdf_url(hit) == "https://europepmc.org/a?pdf=render"

    @staticmethod
    def _service_searching(hit: dict) -> FullTextService:
        """A service whose Europe PMC search returns *hit* and nothing else answers."""

        def route(url: str, **_: object) -> MagicMock:
            if "/search?" in url:
                resp = MagicMock()
                resp.status_code = 200
                resp.content = json.dumps({"resultList": {"result": [hit]}}).encode()
                return resp
            return _idconv_miss()

        service = FullTextService(email="test@example.com")
        service._http_get = MagicMock(side_effect=route)  # type: ignore[method-assign]
        return service

    def test_a_pmid_only_caller_reaches_another_hosts_pdf_through_unpaywall(self) -> None:
        """The loss the fix would cost without the hit's DOI: a MEDLINE record whose
        only free PDF is another site's (1 of 600 in the draw), which a caller
        with a DOI reaches through Tier 2 anyway."""
        hit = self._hit(self._entry("Unpaywall", "https://pub/a.pdf"), doi=" 10.1/hit ")
        service = self._service_searching(hit)
        with patch.object(service, "_fetch_unpaywall", return_value="https://pub/a.pdf") as up:
            result = service.fetch_fulltext(pmid="123")

        up.assert_called_once_with("10.1/hit")
        assert (result.source, result.pdf_url) == ("unpaywall", "https://pub/a.pdf")

    def test_the_callers_doi_wins_over_the_hits(self) -> None:
        hit = self._hit(self._entry("Unpaywall", "https://pub/a.pdf"), doi="10.1/hit")
        service = self._service_searching(hit)
        with patch.object(service, "_fetch_unpaywall", return_value="https://pub/a.pdf") as up:
            service.fetch_fulltext(doi="10.1/caller")

        up.assert_called_once_with("10.1/caller")

    @pytest.mark.parametrize("hit_doi", [None, "", "  "])
    def test_no_hit_doi_asks_unpaywall_nothing_and_says_nothing(self, hit_doi, caplog) -> None:
        """Absent or blank is no DOI, by `_normalise_doi`'s rule (#475), and no fault."""
        fields = {} if hit_doi is None else {"doi": hit_doi}
        service = self._service_searching(self._hit(**fields))
        with patch.object(service, "_fetch_unpaywall") as up, caplog.at_level("WARNING"):
            result = service.fetch_fulltext(pmid="123")

        up.assert_not_called()
        assert result.web_url == "https://pubmed.ncbi.nlm.nih.gov/123/"
        assert "unusable DOI" not in caplog.text
        assert "attempt failed" not in caplog.text

    @pytest.mark.parametrize("hit_doi", [{"doi": "10.1/x"}, 7, ["10.1/x"]])
    def test_a_mistyped_hit_doi_is_a_reported_fault(self, hit_doi, caplog) -> None:
        """The `pmcid` sibling's rule: dropped quietly, a PMID-only caller lost Tier 2
        behind an exhaustion report reading "no attempt reported a failure"."""
        service = self._service_searching(self._hit(doi=hit_doi))
        with patch.object(service, "_fetch_unpaywall") as up, caplog.at_level("WARNING"):
            service.fetch_fulltext(pmid="123")

        up.assert_not_called()
        assert f"Europe PMC search returned an unusable DOI: {hit_doi!r}" in caplog.text
        assert "1 attempt failed (FullTextError)" in caplog.text

    def test_a_mistyped_hit_doi_costs_the_hit_nothing_else(self, caplog) -> None:
        """Its PMC ID and its own PDF survive, and no bmlib defect is reported."""
        hit = self._hit(self._entry("Europe_PMC"), doi={"v": "10.1/x"})
        service = self._service_searching(hit)
        with patch.object(service, "_download_and_cache_pdf"), caplog.at_level("WARNING"):
            result = service.fetch_fulltext(pmid="123")

        assert (result.source, result.pdf_url) == (
            "europepmc_pdf",
            "https://europepmc.org/a?pdf=render",
        )
        assert [r.getMessage() for r in caplog.records] == [
            "Europe PMC search returned an unusable DOI: {'v': '10.1/x'}"
        ]

    def test_the_hit_doi_is_read_only_for_a_caller_without_one(self) -> None:
        """Pinned apart from `doi or hit_doi`, the second of the two protections."""
        service = self._service_searching(self._hit(doi="10.1/hit"))
        found = service._resolve_pmc_id_and_pdf_url(
            doi="10.1/caller", failures=_TierFailures.unreported()
        )
        assert found == (None, None, None)

    def test_the_link_stays_the_callers_own_when_unpaywall_fails(self) -> None:
        """Only Tier 2 borrows the hit's DOI; Tier 3's link is still PubMed's."""
        service = self._service_searching(self._hit(doi="10.1/hit"))
        with patch.object(service, "_fetch_unpaywall", side_effect=FullTextError("no OA")) as up:
            result = service.fetch_fulltext(pmid="123")

        up.assert_called_once_with("10.1/hit")
        assert result.web_url == "https://pubmed.ncbi.nlm.nih.gov/123/"

    def test_the_exhaustion_report_names_the_borrowed_doi(self, caplog) -> None:
        """Reported against `doi=None`, the failing DOI was at DEBUG alone."""
        service = self._service_searching(self._hit(doi="10.1/hit"))
        with (
            patch.object(service, "_fetch_unpaywall", side_effect=FullTextError("no OA")),
            caplog.at_level("WARNING"),
        ):
            service.fetch_fulltext(pmid="123")

        assert (
            "No full text found for doi=None pmid=123 (Unpaywall asked by the search hit's "
            "DOI 10.1/hit) — nothing was retrieved; 1 attempt failed (FullTextError)"
        ) in caplog.text


class TestWarnOnce:
    """The one-shot mechanism shared by #68's exception path and #72's bug path.

    Both failure modes hit every article in a run when they hit at all, so
    per-article is never right for either; and both need *per-cause* keys, so
    a second distinct fault is not hidden by the first — the "the more complete
    the failure, the quieter it gets" shape #67 existed to fix.
    """

    def test_the_same_key_warns_once(self, caplog: pytest.LogCaptureFixture) -> None:
        service = FullTextService(email="test@example.com")
        with caplog.at_level("WARNING"):
            service._warn_once("k", "something went wrong: %s", "detail")
            service._warn_once("k", "something went wrong: %s", "detail")
        assert caplog.text.count("something went wrong") == 1

    def test_different_keys_each_warn(self, caplog: pytest.LogCaptureFixture) -> None:
        """The reason it is a keyed set and not a boolean."""
        service = FullTextService(email="test@example.com")
        with caplog.at_level("WARNING"):
            service._warn_once("a", "first fault")
            service._warn_once("b", "second fault")
        assert "first fault" in caplog.text
        assert "second fault" in caplog.text

    def test_two_services_do_not_share_suppression(self, caplog: pytest.LogCaptureFixture) -> None:
        """Per service, like the booleans it replaces — not process-wide."""
        one = FullTextService(email="test@example.com")
        two = FullTextService(email="test@example.com")
        with caplog.at_level("WARNING"):
            one._warn_once("k", "the fault")
            two._warn_once("k", "the fault")
        assert caplog.text.count("the fault") == 2


class TestASwallowedBugDoesNotStayAtDebug:
    """Issue #72 — ``describe()`` is consulted at one exit: total exhaustion.

    A bug that every PMC tier hits, papered over by one tier that still works,
    was reported nowhere. The scenario: an ``AttributeError`` from every PMC
    tier — the shape a ``JATSArticle`` API change takes — with Unpaywall
    healthy. Every article in a corpus silently drops from structured JATS to a
    bare ``pdf_url``, and the library reports success.
    """

    @staticmethod
    def _unpaywall_ok() -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        resp.content = json.dumps({"best_oa_location": {"url_for_pdf": "https://e/a.pdf"}}).encode()
        return resp

    def _run(
        self, service: FullTextService, exc: BaseException, caplog: pytest.LogCaptureFixture
    ) -> object:
        """Europe PMC's search raises *exc*; Unpaywall then succeeds."""
        with (
            caplog.at_level("WARNING"),
            patch.object(
                service,
                "_http_get",
                side_effect=[exc, _idconv_miss(), self._unpaywall_ok()],
            ),
        ):
            return service.fetch_fulltext(doi="10.1/test")

    def test_an_attribute_error_is_reported_even_though_a_later_tier_succeeds(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The issue verbatim."""
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        result = self._run(service, AttributeError("no attribute 'has_body'"), caplog)

        assert result.source == "unpaywall"  # the run still "succeeds"
        assert "AttributeError" in caplog.text
        assert "defect" in caplog.text

    def test_a_type_error_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        self._run(service, TypeError("str expected"), caplog)
        assert "TypeError" in caplog.text

    def test_a_network_error_is_not_reported_as_a_defect(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The control. An unreachable host is not a bmlib bug, and #67's
        exhaustion report already covers it."""
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        self._run(service, OSError("network is down"), caplog)
        assert "defect" not in caplog.text

    def test_a_malformed_json_body_is_not_reported_as_a_defect(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """``json.JSONDecodeError`` **is** a ``ValueError``.

        This is why ``ValueError`` can never be a member of ``_BUG_TYPES``:
        every JSON decode of a malformed body raises one, and they are
        ordinary remote-data failures.
        """
        import json

        service = FullTextService(email="test@example.com", convert_pdfs=False)
        self._run(service, json.JSONDecodeError("bad", "doc", 0), caplog)
        assert "defect" not in caplog.text

    def test_malformed_xml_is_not_reported_as_a_defect(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """``ET.ParseError`` **is** a ``SyntaxError``.

        The companion exclusion, and the less obvious of the two: "a
        SyntaxError is always a bug" is intuitive and exactly backwards here.
        """
        import xml.etree.ElementTree as ET

        service = FullTextService(email="test@example.com", convert_pdfs=False)
        self._run(service, ET.ParseError("mismatched tag"), caplog)
        assert "defect" not in caplog.text

    def test_two_different_defect_types_are_both_reported(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Per type, not per service: the second must not hide behind the first."""
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        with (
            caplog.at_level("WARNING"),
            patch.object(
                service,
                "_http_get",
                side_effect=[
                    AttributeError("first"),
                    _idconv_miss(),
                    TypeError("second"),
                ],
            ),
        ):
            service.fetch_fulltext(doi="10.1/test")

        assert "AttributeError" in caplog.text
        assert "TypeError" in caplog.text
        assert caplog.text.count("which bmlib does not raise deliberately") == 2

    def test_the_same_defect_type_is_reported_once_per_service(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A defect that hits every article must not produce a line per article."""
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        for _ in range(3):
            with (
                caplog.at_level("WARNING"),
                patch.object(service, "_http_get", side_effect=AttributeError("boom")),
            ):
                service.fetch_fulltext(doi="10.1/test")

        assert caplog.text.count("which bmlib does not raise deliberately") == 1

    def test_an_unreported_record_still_files_the_fault(self) -> None:
        """``unreported()`` is silent, not inert: the exhaustion report is unaffected."""
        failures = _TierFailures.unreported()
        failures.record(TypeError("boom"))
        assert failures.faults == ["TypeError"]

    def test_a_record_cannot_be_built_without_deciding_about_on_bug(self) -> None:
        """The wiring is mandatory, so a new call site cannot omit it silently.

        An unwired ``on_bug`` is not a quieter channel — ``describe()`` is read
        only on total exhaustion, which is precisely the exit issue #72's case
        never reaches — so a defaulted ``None`` would have left the one wiring
        that matters optional. Opting out has to be spelled ``unreported()``.
        """
        with pytest.raises(TypeError):
            _TierFailures()  # type: ignore[call-arg]


class TestAFailedPDFDownloadIsReported:
    """Issue #68 — three distinct outcomes, all swallowed at DEBUG.

    A non-200 for a URL some tier just declared a free PDF, a magic-byte
    rejection, and any exception at all. With ``convert_pdfs=True`` the caller
    asked for text and got none, and a full disk across a 10,000-paper run
    looked exactly like 10,000 publishers 404ing.

    The three stay distinguishable in the message: reporting a read-only
    directory as "PDF validation failed" is the mistake ``_save_pdf_to_cache``
    already avoids between a failed write and a failed validation.
    """

    @staticmethod
    def _service(tmp_path: Path) -> FullTextService:
        return FullTextService(
            email="test@example.com",
            cache=FullTextCache(cache_dir=tmp_path),
            convert_pdfs=False,
        )

    def _fetch(
        self,
        service: FullTextService,
        response_or_exc: object,
        caplog: pytest.LogCaptureFixture,
    ) -> FullTextResult:
        search = MagicMock()
        search.status_code = 200
        search.content = json.dumps(
            {
                "resultList": {
                    "result": [
                        {
                            "inEPMC": "N",
                            "fullTextUrlList": {
                                "fullTextUrl": [
                                    {
                                        "site": "Europe_PMC",
                                        "documentStyle": "pdf",
                                        "availabilityCode": "OA",
                                        "url": "https://e/a.pdf",
                                    }
                                ]
                            },
                        }
                    ]
                }
            }
        ).encode()
        with (
            caplog.at_level("DEBUG"),
            patch.object(
                service, "_http_get", side_effect=[search, _idconv_miss(), response_or_exc]
            ),
        ):
            return service.fetch_fulltext(doi="10.1/test", identifier="10.1/test")

    def test_a_404_is_reported_as_an_http_failure(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Asserted on text unique to the WARNING, not merely on ``"404"``.

        The helper captures at DEBUG, and the pre-existing
        ``logger.debug("PDF download failed (%s) for %s", "http-404", ...)``
        line already contains "404" — so the bare substring stayed green with
        the whole ``_warn_once`` call deleted from
        ``_report_pdf_download_failure``. "Could not download" appears in no
        other line, and only the WARNING renders the status as ``HTTP 404``
        rather than as the key fragment ``http-404``.
        """
        resp = MagicMock()
        resp.status_code = 404
        result = self._fetch(self._service(tmp_path), resp, caplog)

        assert result.pdf_url == "https://e/a.pdf"
        assert result.file_path is None
        assert "Could not download" in caplog.text
        assert "HTTP 404" in caplog.text

    def test_a_landing_page_is_reported_as_not_a_pdf(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """HTTP 200 whose body is HTML — the Unpaywall failure mode."""
        resp = MagicMock()
        resp.status_code = 200
        resp.content = b"<!DOCTYPE html><html>not a pdf</html>"
        self._fetch(self._service(tmp_path), resp, caplog)

        assert "not a PDF" in caplog.text
        # Messages only: caplog.text carries line numbers, and `service.py:2404` holds "404".
        assert not any("404" in r.getMessage() for r in caplog.records)

    def test_a_network_failure_is_reported_as_an_exception(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Asserted on WARNING-unique text for the same reason as the 404 case.

        ``"OSError"`` alone is satisfied by the ``exc_info=True`` traceback on
        the DEBUG line below the warning. This test is backstopped by
        ``test_an_exception_is_warned_once_per_origin_and_type``, so it was a
        redundancy rather than a hole — tightened anyway, so no test in this
        class asserts on text a different log line also emits.
        """
        self._fetch(self._service(tmp_path), OSError("no route to host"), caplog)
        assert "Could not download" in caplog.text
        assert "Further OSError failures will not be repeated" in caplog.text

    def test_an_exception_is_warned_once_per_origin_and_type(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A lost network fails every article, so this can never be per-article
        — the one cause whose cadence needed no measurement.

        Asserted on text unique to the WARNING rather than
        ``"no route to host"``: the DEBUG line right below the warning logs
        with ``exc_info=True``, and the traceback text repeats
        ``"no route to host"`` on every one of the three iterations, so that
        substring's count is never 1 regardless of suppression.
        """
        service = self._service(tmp_path)
        with caplog.at_level("WARNING"):
            for _ in range(3):
                self._fetch(service, OSError("no route to host"), caplog)
        assert caplog.text.count("Further OSError failures will not be repeated") == 1

    def test_a_successful_download_reports_nothing(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The control: a working download must stay quiet."""
        resp = MagicMock()
        resp.status_code = 200
        resp.content = b"%PDF-1.7\n" + b"x" * 100
        result = self._fetch(self._service(tmp_path), resp, caplog)

        assert result.file_path is not None
        assert "not a PDF" not in caplog.text
        assert "Could not download" not in caplog.text

    def test_a_failed_cache_write_is_not_reported_as_a_bad_pdf(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The distinction the signature change exists for.

        ``_save_pdf_to_cache`` returned ``None`` for both a failed write and a
        failed validation, so reporting on ``None`` alone would blame a
        read-only directory on the publisher's bytes.
        """
        service = self._service(tmp_path)
        resp = MagicMock()
        resp.status_code = 200
        resp.content = b"%PDF-1.7\n" + b"x" * 100
        with patch.object(service.cache, "save_pdf", side_effect=OSError("read-only file system")):
            self._fetch(service, resp, caplog)

        assert "nothing is being cached" in caplog.text
        assert "not a PDF" not in caplog.text

    def test_two_different_causes_from_the_same_tier_are_both_reported(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Per (origin, cause), not per origin.

        The exact regression that bit this plan's Task 4: a test that could
        not fail if the key collapsed to just the origin, since a single
        failing case would still pass with a fixed or origin-only key. Driven
        through two distinct causes — an HTTP failure, then a landing page —
        from the same tier, and both messages must appear.
        """
        service = self._service(tmp_path)
        not_found = MagicMock()
        not_found.status_code = 404
        landing_page = MagicMock()
        landing_page.status_code = 200
        landing_page.content = b"<!DOCTYPE html><html>not a pdf</html>"

        self._fetch(service, not_found, caplog)
        self._fetch(service, landing_page, caplog)

        assert "HTTP 404" in caplog.text
        assert "not a PDF" in caplog.text


class TestTheDownloadFailureKeyspaceIsBounded:
    """The one-shot is only one-shot if its keyspace cannot grow with the corpus.

    ``_report_pdf_download_failure`` originally keyed on ``result.source``.
    That is a constant for Tier 1d (``"europepmc_pdf"``) and Tier 2
    (``"unpaywall"``), but Tier 0 sets it from a fetcher-supplied
    :class:`FullTextSourceEntry`, and OpenAlex derives that from the
    location's **venue display name** — one distinct, remote-data-derived
    string per journal or repository.

    So a bulk sync over an OpenAlex-fed corpus warned once *per article*, each
    line claiming the report was one-shot, at the site with the worst measured
    failure rate: Tier 0's PDF locations are the same arbitrary-repository
    population as Unpaywall's, measured at 64.3% failure with 14 of 28 being
    landing pages. That is precisely the drowned bulk log the pre-registered
    5% rule and the live sampler existed to prevent.

    The fix is a bounded ``origin`` written out at each of the three call
    sites, so the key's value set is an enumeration rather than a function of
    the data. The venue still appears in the *message*, so the first report
    loses nothing.
    """

    @staticmethod
    def _service(tmp_path: Path) -> FullTextService:
        return FullTextService(
            email="test@example.com",
            cache=FullTextCache(cache_dir=tmp_path),
            convert_pdfs=False,
        )

    @staticmethod
    def _fetch_from(service: FullTextService, source: str, response: object) -> FullTextResult:
        """Drive Tier 0 with one fetcher-supplied PDF entry named *source*."""
        entry = FullTextSourceEntry(url=f"https://ex/{source}.pdf", format="pdf", source=source)
        with patch.object(service, "_http_get", side_effect=[response]):
            return service.fetch_fulltext(fulltext_sources=[entry], identifier=f"10.1/{source}")

    def test_two_venues_failing_the_same_way_are_reported_once(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Two OpenAlex-shaped venue names, one identical HTTP failure.

        Keyed on ``result.source`` this warns twice — and, over a real
        corpus, once per article.
        """
        service = self._service(tmp_path)
        not_found = MagicMock()
        not_found.status_code = 404

        with caplog.at_level("WARNING"):
            first = self._fetch_from(service, "The Lancet", not_found)
            second = self._fetch_from(service, "Zenodo", not_found)

        # Both articles still come back with their URL as a fallback.
        assert first.pdf_url == "https://ex/The Lancet.pdf"
        assert second.pdf_url == "https://ex/Zenodo.pdf"
        assert caplog.text.count("Could not download") == 1

    def test_the_first_report_still_names_the_specific_venue(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Bounding the *key* must not cost the reader the detail.

        The guard against "fix" it by dropping the source from the message
        too, which would leave an operator with no idea which repository
        failed.
        """
        service = self._service(tmp_path)
        not_found = MagicMock()
        not_found.status_code = 404

        with caplog.at_level("WARNING"):
            self._fetch_from(service, "The Lancet", not_found)

        assert "The Lancet" in caplog.text

    def test_two_venues_raising_the_same_exception_are_reported_once(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The exception path builds its own key and had the same defect."""
        service = self._service(tmp_path)

        with caplog.at_level("WARNING"):
            self._fetch_from(service, "The Lancet", OSError("no route to host"))
            self._fetch_from(service, "Zenodo", OSError("no route to host"))

        assert caplog.text.count("Could not download") == 1

    def test_a_different_tier_is_still_reported_separately(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The negative control, and a deliberate property: bounding the key
        must not collapse it to the cause alone.

        Unpaywall's landing-page noise suppressing a Europe PMC report is the
        outcome the per-origin half of the key exists to prevent, so a Tier 0
        failure must not silence the identical failure from Tier 2.
        """
        service = self._service(tmp_path)
        not_found = MagicMock()
        not_found.status_code = 404
        empty_search = MagicMock()
        empty_search.status_code = 200
        empty_search.content = json.dumps({"resultList": {"result": []}}).encode()
        unpaywall = MagicMock()
        unpaywall.status_code = 200
        unpaywall.content = json.dumps(
            {"best_oa_location": {"url_for_pdf": "https://u/a.pdf"}}
        ).encode()

        with caplog.at_level("WARNING"):
            self._fetch_from(service, "The Lancet", not_found)
            with patch.object(
                service,
                "_http_get",
                side_effect=[empty_search, _idconv_miss(), unpaywall, not_found],
            ):
                result = service.fetch_fulltext(doi="10.1/unpaywall", identifier="10.1/unpaywall")

        # The Unpaywall tier really did reach its download, rather than the
        # chain ending somewhere earlier and the count passing by accident.
        assert result.source == "unpaywall"
        assert caplog.text.count("Could not download") == 2


class TestASecondDistinctFaultIsStillReported:
    """The other half of every one-shot: suppression must not become silence.

    Each ``_warn_once`` key names a *cause*, not just a site, so a second
    different fault at the same site is still reported. Four of the six keys
    had that half pinned; these are the two that did not, plus the
    cache-write key, which named no cause at all.
    """

    @staticmethod
    def _service(tmp_path: Path) -> FullTextService:
        return FullTextService(
            email="test@example.com",
            cache=FullTextCache(cache_dir=tmp_path),
            convert_pdfs=False,
        )

    @staticmethod
    def _download(service: FullTextService, response_or_exc: object, n: int) -> None:
        """Drive Tier 0's download once, with *n* distinguishing the article."""
        entry = FullTextSourceEntry(url=f"https://ex/{n}.pdf", format="pdf", source="repo")
        with patch.object(service, "_http_get", side_effect=[response_or_exc]):
            service.fetch_fulltext(fulltext_sources=[entry], identifier=f"10.1/{n}")

    def test_two_different_http_statuses_from_one_tier_are_both_reported(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """404 then 403 — the realistic Unpaywall sequence, per the measured table.

        Keyed per origin rather than per ``(origin, status)``, the 403 is
        silently suppressed. Nothing drove two statuses from one tier before:
        the existing two-causes test pairs a 404 with a magic-byte rejection,
        which survives a status-independent key.
        """
        service = self._service(tmp_path)
        not_found = MagicMock()
        not_found.status_code = 404
        forbidden = MagicMock()
        forbidden.status_code = 403

        with caplog.at_level("WARNING"):
            self._download(service, not_found, 1)
            self._download(service, forbidden, 2)

        assert "HTTP 404" in caplog.text
        assert "HTTP 403" in caplog.text

    def test_the_same_http_status_twice_is_still_reported_once(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The negative control: keying by status must not defeat the one-shot."""
        service = self._service(tmp_path)
        not_found = MagicMock()
        not_found.status_code = 404

        with caplog.at_level("WARNING"):
            self._download(service, not_found, 1)
            self._download(service, not_found, 2)

        assert caplog.text.count("Could not download") == 1

    def test_two_different_exception_types_from_one_tier_are_both_reported(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A ConnectError storm must not hide a later ReadTimeout.

        The sampler's own live run recorded both types. The existing test
        drives the same ``OSError`` three times, pinning only the
        suppressing half.
        """
        service = self._service(tmp_path)
        with caplog.at_level("WARNING"):
            self._download(service, OSError("network down"), 1)
            self._download(service, TimeoutError("slow"), 2)

        assert "OSError" in caplog.text
        assert "TimeoutError" in caplog.text

    def test_two_different_cache_write_failures_are_both_reported(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The cache-write key named the site and not the cause.

        Both writers catch bare ``Exception`` and funnel here, so a transient
        ``OSError`` permanently silenced a genuine bmlib ``TypeError`` inside
        ``save_pdf`` — held at DEBUG, which is the failure mode issue #72
        exists to fix. It also left the operator reading a type error as a
        full disk and checking directory permissions that were fine.
        """
        service = self._service(tmp_path)
        assert service.cache is not None
        with caplog.at_level("WARNING"):
            with patch.object(service.cache, "save_html", side_effect=OSError("disk full")):
                service._cache_html("<p>a</p>", b"<article/>", "10.1/a")
            with patch.object(service.cache, "save_html", side_effect=TypeError("bmlib bug")):
                service._cache_html("<p>b</p>", b"<article/>", "10.1/b")

        assert "OSError: disk full" in caplog.text
        assert "TypeError: bmlib bug" in caplog.text

    def test_the_same_cache_write_failure_twice_is_still_reported_once(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        service = self._service(tmp_path)
        assert service.cache is not None
        with (
            caplog.at_level("WARNING"),
            patch.object(service.cache, "save_html", side_effect=OSError("disk full")),
        ):
            service._cache_html("<p>a</p>", b"<article/>", "10.1/a")
            service._cache_html("<p>b</p>", b"<article/>", "10.1/b")

        assert caplog.text.count("Could not write to the full-text cache") == 1

    def test_no_html_entry_is_written_when_its_xml_cannot_be(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An HTML entry is written only once its JATS is on disk.

        Otherwise a hit on it would hand a caller that builds its own
        structure from the XML nothing to build from, for good. Reported on
        its own key: ``jats/`` is created on first save, so an older cache
        whose root is read-only fails here while ``pdfs/`` writes fine, and
        "nothing is being cached" would be false.
        """
        service = self._service(tmp_path)
        assert service.cache is not None
        with (
            caplog.at_level("WARNING"),
            patch.object(service.cache, "save_jats", side_effect=OSError("disk full")),
        ):
            service._cache_html("<p>a</p>", b"<article/>", "10.1/a")
            service._cache_html("<p>b</p>", b"<article/>", "10.1/b")

        assert service.cache.get_html("10.1/a") is None
        assert caplog.text.count("Could not cache JATS XML (OSError: disk full)") == 1
        assert "nothing is being cached" not in caplog.text

    def test_two_different_pdf_backend_failures_are_both_reported(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The backend warning was widened from one boolean to one key per type."""
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=True
        )
        with caplog.at_level("WARNING"):
            with patch(
                "bmlib.fulltext.service.get_converter", side_effect=ImportError("no pymupdf")
            ):
                service._attach_pdf_text("/tmp/a.pdf", FullTextResult(source="s"))
            with patch(
                "bmlib.fulltext.service.get_converter", side_effect=RuntimeError("broken build")
            ):
                service._attach_pdf_text("/tmp/b.pdf", FullTextResult(source="s"))

        assert "ImportError" in caplog.text
        assert "RuntimeError" in caplog.text


class TestEveryDefectShapedTypeIsReported:
    """``_BUG_TYPES``' *exclusions* were pinned; three of its five members were not.

    Removing ``KeyError``, ``IndexError`` or ``NameError`` left the suite
    green, and ``KeyError`` is the member most likely to be argued away later
    as "remote data".
    """

    @staticmethod
    def _run(exc: BaseException, caplog: pytest.LogCaptureFixture) -> None:
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        with caplog.at_level("WARNING"), patch.object(service, "_http_get", side_effect=exc):
            service.fetch_fulltext(doi="10.1/test")

    @pytest.mark.parametrize(
        "exc",
        [
            TypeError("boom"),
            AttributeError("boom"),
            NameError("boom"),
            KeyError("boom"),
            IndexError("boom"),
        ],
        ids=lambda e: type(e).__name__,
    )
    def test_each_member_is_reported_as_a_defect(
        self, exc: BaseException, caplog: pytest.LogCaptureFixture
    ) -> None:
        self._run(exc, caplog)
        assert "which bmlib does not raise deliberately" in caplog.text

    def test_an_unbound_local_error_is_carried_in_by_name_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The inheritance the ``_BUG_TYPES`` comment claims, actually exercised."""
        self._run(UnboundLocalError("boom"), caplog)
        assert "which bmlib does not raise deliberately" in caplog.text

    def test_a_tier_zero_defect_is_reported_too(self, caplog: pytest.LogCaptureFixture) -> None:
        """Every other #72 test drives the Europe PMC search swallow site.

        ``on_bug`` is wired once and threaded through several helpers, so a
        second swallow site is what would catch a future helper building its
        own record.
        """
        service = FullTextService(email="test@example.com", convert_pdfs=False)
        entry = FullTextSourceEntry(url="https://ex/a.xml", format="xml", source="repo")
        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_http_get", side_effect=AttributeError("boom")),
        ):
            # No DOI or PMID to fall back on, so the chain exhausts and raises;
            # the report under test is emitted at the swallow, well before it.
            with pytest.raises(FullTextError):
                service.fetch_fulltext(fulltext_sources=[entry], identifier="10.1/a")

        assert "which bmlib does not raise deliberately" in caplog.text


class TestThePerArticleDetailThatTheWarningPromises:
    """The message says "run with DEBUG logging to see every affected article".

    Nothing checked that a *suppressed* article's URL still reaches DEBUG, so
    folding the debug line inside ``_warn_once`` would have broken the
    message's own promise silently — the same defect class as #68 itself.
    """

    @staticmethod
    def _service(tmp_path: Path) -> FullTextService:
        return FullTextService(
            email="test@example.com",
            cache=FullTextCache(cache_dir=tmp_path),
            convert_pdfs=False,
        )

    @staticmethod
    def _download(service: FullTextService, response_or_exc: object, url: str) -> None:
        entry = FullTextSourceEntry(url=url, format="pdf", source="repo")
        with patch.object(service, "_http_get", side_effect=[response_or_exc]):
            service.fetch_fulltext(fulltext_sources=[entry], identifier=url)

    def test_a_suppressed_server_side_failure_still_names_its_article_at_debug(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        service = self._service(tmp_path)
        not_found = MagicMock()
        not_found.status_code = 404

        with caplog.at_level("DEBUG"):
            self._download(service, not_found, "https://ex/first.pdf")
            self._download(service, not_found, "https://ex/second.pdf")

        assert caplog.text.count("Could not download") == 1
        assert "https://ex/first.pdf" in caplog.text
        assert "https://ex/second.pdf" in caplog.text

    def test_a_suppressed_exception_still_names_its_article_at_debug(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        service = self._service(tmp_path)
        with caplog.at_level("DEBUG"):
            self._download(service, OSError("down"), "https://ex/first.pdf")
            self._download(service, OSError("down"), "https://ex/second.pdf")

        assert caplog.text.count("Could not download") == 1
        assert "https://ex/first.pdf" in caplog.text
        assert "https://ex/second.pdf" in caplog.text


class TestTheDownloadReportsOnlyWhatItIsResponsibleFor:
    """Two boundaries the download's failure message must not cross."""

    @staticmethod
    def _service(tmp_path: Path, convert_pdfs: bool = False) -> FullTextService:
        return FullTextService(
            email="test@example.com",
            cache=FullTextCache(cache_dir=tmp_path),
            convert_pdfs=convert_pdfs,
        )

    def test_a_failed_write_is_not_reported_as_a_download_failure_at_all(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The strengthened form: not merely "not a bad PDF", but not the publisher's.

        The earlier test asserted only that ``"not a PDF"`` was absent, so an
        added ``write-failed`` report would have passed it. A read-only
        directory is the environment's fault and ``_warn_cache_write_failed``
        already names it correctly.
        """
        service = self._service(tmp_path)
        assert service.cache is not None
        ok = MagicMock()
        ok.status_code = 200
        ok.content = b"%PDF-1.7 real pdf"
        entry = FullTextSourceEntry(url="https://ex/a.pdf", format="pdf", source="repo")

        with (
            caplog.at_level("WARNING"),
            patch.object(service.cache, "save_pdf", side_effect=OSError("read-only")),
            patch.object(service, "_http_get", side_effect=[ok]),
        ):
            result = service.fetch_fulltext(fulltext_sources=[entry], identifier="10.1/a")

        assert "nothing is being cached" in caplog.text
        assert "Could not download" not in caplog.text
        assert "not a PDF" not in caplog.text
        assert result.file_path is None
        assert result.pdf_url == "https://ex/a.pdf"

    def test_a_failing_extraction_is_reported_as_a_defect_not_a_failed_download(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Extraction runs after the file is cached, so it is not the download's.

        Under the download's handler, anything escaping ``_attach_pdf_text``
        produced "there is no file and no extracted text" about an article
        whose file is cached and on the result, and a ``_BUG_TYPES`` exception
        was filed as a transport fault rather than as the defect it is.
        ``_attach_pdf_text`` guards its own backend and conversion, so an
        escape is a bmlib defect.
        """
        service = self._service(tmp_path, convert_pdfs=True)
        ok = MagicMock()
        ok.status_code = 200
        ok.content = b"%PDF-1.7 real pdf"
        entry = FullTextSourceEntry(url="https://ex/a.pdf", format="pdf", source="repo")

        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_attach_pdf_text", side_effect=TypeError("bmlib bug")),
            patch.object(service, "_http_get", side_effect=[ok]),
        ):
            result = service.fetch_fulltext(fulltext_sources=[entry], identifier="10.1/a")

        assert "Could not download" not in caplog.text
        assert "which bmlib does not raise deliberately" in caplog.text
        assert result.file_path is not None

    def test_a_failing_extraction_does_not_cost_the_cached_pdf(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The download succeeded; failing to read the file must not undo that.

        Letting the exception reach the tier handler would report it correctly
        and then lose a perfectly good cached PDF — and, with no DOI to fall
        back on, cost the caller the whole retrieval.
        """
        service = self._service(tmp_path, convert_pdfs=True)
        ok = MagicMock()
        ok.status_code = 200
        ok.content = b"%PDF-1.7 real pdf"
        entry = FullTextSourceEntry(url="https://ex/a.pdf", format="pdf", source="repo")

        with (
            caplog.at_level("WARNING"),
            patch.object(service, "_attach_pdf_text", side_effect=AttributeError("bmlib bug")),
            patch.object(service, "_http_get", side_effect=[ok]),
        ):
            result = service.fetch_fulltext(fulltext_sources=[entry], identifier="10.1/a")

        assert Path(result.file_path or "").exists()
        assert result.pdf_url == "https://ex/a.pdf"

    def test_a_rejected_non_pdf_is_reported_once_by_the_service_not_per_article(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """``FullTextCache.save_pdf`` must not WARN behind the service's one-shot.

        This is the dominant measured failure — 14 of Unpaywall's 28 probes —
        and the cause the pre-registered 5% rule selected the one-shot for. A
        WARNING inside the cache emitted a line per article for exactly it,
        while the service's message promised the report was one-shot.
        """
        service = self._service(tmp_path)
        landing_page = MagicMock()
        landing_page.status_code = 200
        landing_page.content = b"<!DOCTYPE html><html>not a pdf</html>"

        with caplog.at_level("WARNING"):
            for n in range(3):
                entry = FullTextSourceEntry(url=f"https://ex/{n}.pdf", format="pdf", source="repo")
                with patch.object(service, "_http_get", side_effect=[landing_page]):
                    service.fetch_fulltext(fulltext_sources=[entry], identifier=f"10.1/{n}")

        assert caplog.text.count("Could not download") == 1
        assert "Rejected non-PDF data" not in caplog.text

    def test_the_rejection_is_still_visible_at_debug(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The negative control: demoting it must not delete it."""
        cache = FullTextCache(cache_dir=tmp_path)
        with caplog.at_level("DEBUG"):
            assert cache.save_pdf(b"<!DOCTYPE html>", "10.1/a") is None
        assert "Rejected non-PDF data" in caplog.text


class TestAnUnquarantinableCacheEntryIsReported:
    """The last swallow-to-DEBUG of a bmlib defect in this module (issue #72).

    Its consequence is permanent, not cosmetic: the corrupt entry stays in the
    lookup path, so the per-article "could not read the cached full text"
    warning repeats every run for that article for ever, and an undecodable
    HTML entry keeps hiding a good PDF behind it. At DEBUG the operator sees
    that symptom on every run and never its cause.
    """

    def test_a_cache_without_quarantine_is_reported_once(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=False
        )
        assert service.cache is not None
        with (
            caplog.at_level("WARNING"),
            patch.object(service.cache, "quarantine", side_effect=AttributeError("no quarantine")),
        ):
            service._quarantine_cache_entry(service.cache, "10.1/a")
            service._quarantine_cache_entry(service.cache, "10.1/b")

        assert caplog.text.count("Could not move an unreadable cache entry aside") == 1
        assert "AttributeError" in caplog.text

    def test_a_second_distinct_quarantine_failure_is_still_reported(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=False
        )
        assert service.cache is not None
        with caplog.at_level("WARNING"):
            with patch.object(service.cache, "quarantine", side_effect=OSError("read-only")):
                service._quarantine_cache_entry(service.cache, "10.1/a")
            with patch.object(service.cache, "quarantine", side_effect=TypeError("bmlib bug")):
                service._quarantine_cache_entry(service.cache, "10.1/b")

        assert "OSError" in caplog.text
        assert "TypeError" in caplog.text

    def test_quarantining_never_raises_out_of_the_handler(self, tmp_path: Path) -> None:
        """The contract the method exists for: tidying must not break the caller."""
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=False
        )
        assert service.cache is not None
        with patch.object(service.cache, "quarantine", side_effect=RuntimeError("boom")):
            service._quarantine_cache_entry(service.cache, "10.1/a")


class _Remote:
    """An HTTP stub that routes by URL and records every request, in order.

    The fallback-chain tests above feed ``side_effect`` lists, which pin the
    request *count* as a side effect of the order; the tests below are about
    *which* identifier each request addresses, so they route instead.
    """

    SEARCH = "europepmc/webservices/rest/search"
    OPEN_DATA = "pmc-oa-opendata.s3.amazonaws.com/?list-type=2"

    def __init__(
        self,
        *,
        served: dict[str, str | bytes] | None = None,
        search_pmcid: object = None,
        search_pdf: str | None = None,
        idconv_pmcid: str | None = None,
        pdf_bytes: bytes | None = None,
        ncbi: str | None = None,
    ) -> None:
        self.served = served or {}
        self.ncbi = ncbi
        self.search_pmcid = search_pmcid
        self.search_pdf = search_pdf
        self.idconv_pmcid = idconv_pmcid
        self.pdf_bytes = pdf_bytes
        self.urls: list[str] = []

    @staticmethod
    def _response(status: int, *, data: object = None, content: bytes = b"") -> MagicMock:
        resp = MagicMock()
        resp.status_code = status
        resp.content = content if data is None else json.dumps(data).encode()
        return resp

    def __call__(self, url: str, **kwargs: object) -> MagicMock:
        self.urls.append(url)
        if url.endswith("/fullTextXML"):
            pmcid = url.rsplit("/", 2)[-2]
            if pmcid in self.served:
                served = self.served[pmcid]
                body = served if isinstance(served, bytes) else (FIXTURES / served).read_bytes()
                return self._response(200, content=body)
            return self._response(404)
        if self.SEARCH in url:
            hit: dict = {}
            if self.search_pmcid:
                hit.update(pmcid=self.search_pmcid, inEPMC="Y")
            if self.search_pdf:
                hit["fullTextUrlList"] = {
                    "fullTextUrl": [
                        {
                            "site": "Europe_PMC",
                            "documentStyle": "pdf",
                            "availabilityCode": "OA",
                            "url": self.search_pdf,
                        }
                    ]
                }
            return self._response(200, data={"resultList": {"result": [hit] if hit else []}})
        if "efetch" in url and self.ncbi:
            return self._response(200, content=(FIXTURES / self.ncbi).read_bytes())
        if "idconv" in url:
            records = [{"pmcid": self.idconv_pmcid}] if self.idconv_pmcid else []
            return self._response(200, data={"status": "ok", "records": records})
        if url == self.search_pdf and self.pdf_bytes is not None:
            return self._response(200, content=self.pdf_bytes)
        if self.OPEN_DATA in url:  # the bucket holds no version of any article (#751)
            return self._response(200, content=(FIXTURES / "pmc_open_data_absent.xml").read_bytes())
        return self._response(404)

    def xml_requests(self) -> list[str]:
        """The PMC IDs whose Europe PMC XML was asked for, in order."""
        return [u.rsplit("/", 2)[-2] for u in self.urls if u.endswith("/fullTextXML")]

    def searches(self) -> int:
        return sum(self.SEARCH in u for u in self.urls)


class TestAnUnusableCallerPMCIDDoesNotSuppressDiscovery:
    """A caller's PMC ID used to switch off the tier that resolves one (#304).

    Tier 1b ran only when ``pmc_id`` was *empty*, so an ID Europe PMC would not
    serve suppressed the search that would have found the right one, and the
    PDF-URL recovery that re-ran that search discarded the PMC ID it returned.
    Supplying an unusable identifier returned strictly less than omitting it.

    Two cases, decided separately. A malformed ID makes no identity claim at
    all, so the chain runs as though none had been given. A well-formed one
    that neither Europe PMC nor NCBI will serve does make a claim, and the
    discovered ID is fetched only after it has failed — the maintainer's
    decision, on the ground that the recovery already used the PDF URL from
    that same search hit, so fetching its XML is the claim the PDF already
    made and not a new one.
    """

    def _service(self, remote: _Remote) -> FullTextService:
        service = FullTextService(email="test@example.com")
        service.cache = None
        service._http_get = remote  # type: ignore[method-assign]
        return service

    def test_a_malformed_id_is_resolved_from_the_doi(self, caplog):
        remote = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")

        with caplog.at_level(logging.INFO, logger="bmlib.fulltext.service"):
            result = self._service(remote).fetch_fulltext(pmc_id="PMCabc", doi="10.1/x")

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert remote.xml_requests() == ["PMC1"]
        # Nothing was superseded: a malformed ID is treated as no ID at all.
        assert "superseded" not in caplog.text

    def test_a_malformed_id_is_resolved_like_no_id_at_all(self):
        """The control from the issue: the same stub, no ``pmc_id``, same requests."""
        with_bad = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")
        without = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")

        self._service(with_bad).fetch_fulltext(pmc_id="PMCabc", doi="10.1/x")
        self._service(without).fetch_fulltext(doi="10.1/x")

        assert with_bad.urls == without.urls

    def test_a_malformed_id_is_one_failure_on_the_report_not_two(self, caplog):
        """It was refused by Tier 1a and again by Tier 1c; it is one fault."""
        remote = _Remote()

        with caplog.at_level(logging.WARNING), pytest.raises(FullTextError) as excinfo:
            self._service(remote).fetch_fulltext(pmc_id="PMCabc")

        assert "1 attempt failed (FullTextError)" in str(excinfo.value)
        assert remote.urls == []

    def test_a_stale_id_is_superseded_by_the_one_the_doi_resolves_to(self):
        remote = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")

        result = self._service(remote).fetch_fulltext(pmc_id="PMC999", doi="10.1/x")

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert remote.xml_requests() == ["PMC999", "PMC1"]

    def test_the_callers_id_is_tried_everywhere_before_it_is_superseded(self):
        """Europe PMC, NCBI and PMC Open Data, for the caller's ID, ahead of the search."""
        remote = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")

        self._service(remote).fetch_fulltext(pmc_id="PMC999", doi="10.1/x")

        kinds = [
            "epmc:" + u.rsplit("/", 2)[-2]
            if u.endswith("/fullTextXML")
            else "ncbi"
            if "efetch" in u
            else "search"
            if _Remote.SEARCH in u
            else "opendata"
            if _Remote.OPEN_DATA in u
            else u
            for u in remote.urls
        ]
        assert kinds == ["epmc:PMC999", "ncbi", "opendata", "search", "epmc:PMC1"]

    def test_the_supersession_names_both_ids(self, caplog):
        remote = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")

        with caplog.at_level(logging.INFO, logger="bmlib.fulltext.service"):
            self._service(remote).fetch_fulltext(pmc_id="PMC999", doi="10.1/x")

        lines = [r.getMessage() for r in caplog.records if "superseded" in r.getMessage()]
        assert len(lines) == 1
        assert "PMC999" in lines[0] and "PMC1" in lines[0]

    def test_the_converter_does_not_supersede_a_stale_id(self):
        """Only the search hit may: the recovery this replaced never asked the converter.

        The decision's ground is that the old recovery already trusted the
        search hit as the article. An ID Converter answer was never trusted
        over a caller's ID, so accepting one would be a new identity claim.
        """
        remote = _Remote(served={"PMC1": "sample_article.xml"}, idconv_pmcid="PMC1")

        result = self._service(remote).fetch_fulltext(pmc_id="PMC999", doi="10.1/x")

        assert result.source == "doi"
        assert remote.xml_requests() == ["PMC999"]
        assert not any("idconv" in u for u in remote.urls)

    def test_a_malformed_id_still_reaches_the_converter(self):
        """A malformed ID is no ID: discovery runs in full, 1b′ included."""
        with_bad = _Remote(served={"PMC1": "sample_article.xml"}, idconv_pmcid="PMC1")
        without = _Remote(served={"PMC1": "sample_article.xml"}, idconv_pmcid="PMC1")

        result = self._service(with_bad).fetch_fulltext(pmc_id="PMCabc", doi="10.1/x")
        self._service(without).fetch_fulltext(doi="10.1/x")

        assert result.source == "europepmc"
        assert with_bad.urls == without.urls
        assert any("idconv" in u for u in with_bad.urls)

    def test_the_same_id_rediscovered_is_not_fetched_twice(self):
        """A body-less caller ID that the DOI resolves back to costs no refetch."""
        remote = _Remote(served={"PMC1": "abstract_only_article.xml"}, search_pmcid="PMC1")

        result = self._service(remote).fetch_fulltext(pmc_id="PMC1", doi="10.1/x")

        assert result.content_kind == "abstract"
        assert remote.xml_requests() == ["PMC1"]
        assert sum("efetch" in u for u in remote.urls) == 1

    def test_the_first_abstract_seen_is_the_one_held_back(self):
        """Europe PMC's, when both sources serve only an abstract for one ID.

        First-wins is the rule every tier follows, so an earlier tier's
        rendering is never replaced by a later one's.
        """
        remote = _Remote(
            served={"PMC1": "abstract_only_article.xml"}, ncbi="abstract_only_article.xml"
        )

        result = self._service(remote).fetch_fulltext(pmc_id="PMC1")

        assert (result.source, result.content_kind) == ("europepmc", "abstract")

    def test_a_bare_number_is_the_same_id_as_its_prefixed_form(self):
        """``123`` and ``PMC123`` name one article; rediscovering it is no supersession."""
        remote = _Remote(served={"PMC123": "abstract_only_article.xml"}, search_pmcid="PMC123")

        self._service(remote).fetch_fulltext(pmc_id="123", doi="10.1/x")

        assert remote.xml_requests() == ["PMC123"]

    def test_a_rediscovered_id_is_compared_in_its_normalised_spelling(self):
        """A resolver answering ``123`` for the caller's ``PMC123`` names the same article.

        Europe PMC's search has not been seen to drop the prefix, and the ID
        Converter's answer is validated as ``PMC\\d+``; this pins the
        comparison rather than a population.
        """
        remote = _Remote(served={"PMC123": "abstract_only_article.xml"}, search_pmcid="123")

        self._service(remote).fetch_fulltext(pmc_id="PMC123", doi="10.1/x")

        assert remote.xml_requests() == ["PMC123"]

    @pytest.mark.parametrize("pmcid", [12345, True, {"id": "PMC1"}, ["PMC1"]])
    def test_a_search_answering_a_non_string_id_does_not_escape(self, pmcid):
        """``fetch_fulltext`` raises ``FullTextError`` alone; a remote's type is no bug of ours.

        Found by PR review: the comparison that decides a supersession ran
        outside every tier's ``except``, so ``{"pmcid": 12345}`` escaped as
        ``AttributeError`` where ``main`` reported it and returned the link.
        """
        remote = _Remote(
            search_pmcid=pmcid, idconv_pmcid="PMC1", served={"PMC1": "sample_article.xml"}
        )

        result = self._service(remote).fetch_fulltext(doi="10.1/x")

        # Unusable, so recorded and handed on to the ID Converter.
        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert remote.xml_requests() == ["PMC1"]

    def test_a_caller_id_of_the_wrong_type_is_treated_as_absent(self):
        remote = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")

        result = self._service(remote).fetch_fulltext(pmc_id=12345, doi="10.1/x")  # type: ignore[arg-type]

        assert result.source == "europepmc"

    def test_a_malformed_id_from_the_search_is_a_fault_not_silence(self, caplog):
        """Europe PMC answering garbage must not read as an ordinary paywalled paper."""
        remote = _Remote(search_pmcid="PMCabc")

        with caplog.at_level(logging.WARNING):
            self._service(remote).fetch_fulltext(doi="10.1/x")

        assert "Europe PMC search returned an unusable PMC ID: 'PMCabc'" in caplog.text
        assert "1 attempt failed (FullTextError)" in caplog.text
        # ...and the converter, an independent resolver, is still asked.
        assert any("idconv" in u for u in remote.urls)

    def test_a_superseding_ids_abstract_replaces_the_superseded_ones(self):
        """The PDF comes from the discovered ID's hit, so its abstract is the one paired.

        Found by PR review: first-wins kept the stale ID's abstract beside the
        discovered hit's PDF, and #305's sidecar then cached that pairing.
        """
        stale = (FIXTURES / "abstract_only_article.xml").read_bytes()
        found = stale.replace(b"Why More Doctors", b"Why Fewer Doctors")
        remote = _Remote(served={"PMC999": stale, "PMC1": found}, search_pmcid="PMC1")

        result = self._service(remote).fetch_fulltext(pmc_id="PMC999", doi="10.1/x")

        assert result.content_kind == "abstract"
        assert "Why Fewer Doctors" in (result.html or "")

    def test_an_earlier_tiers_abstract_is_not_replaced_by_a_supersession(self):
        """Only the superseded ID's own abstract gives way; first-wins holds otherwise."""
        stale = (FIXTURES / "abstract_only_article.xml").read_bytes()
        found = stale.replace(b"Why More Doctors", b"Why Fewer Doctors")
        remote = _Remote(served={"PMC1": found}, search_pmcid="PMC1")
        sources = [FullTextSourceEntry(source="biorxiv", url="https://x/a.xml", format="xml")]
        service = self._service(remote)

        def get(url, **kwargs):
            if url == "https://x/a.xml":
                return _Remote._response(200, content=stale)
            return remote(url, **kwargs)

        service._http_get = get  # type: ignore[method-assign]
        result = service.fetch_fulltext(fulltext_sources=sources, pmc_id="PMC999", doi="10.1/x")

        assert result.source == "biorxiv"
        assert "Why More Doctors" in (result.html or "")

    def test_the_callers_id_still_wins_where_it_is_served(self):
        """Negative control: a working ID costs no search at all."""
        remote = _Remote(served={"PMC999": "sample_article.xml"}, search_pmcid="PMC1")

        result = self._service(remote).fetch_fulltext(pmc_id="PMC999", doi="10.1/x")

        assert result.source == "europepmc"
        assert remote.searches() == 0

    def test_a_stale_id_still_finds_the_free_pdf(self):
        """What the old recovery block was for survives its replacement."""
        remote = _Remote(search_pdf="https://europepmc.org/x.pdf")

        result = self._service(remote).fetch_fulltext(pmc_id="PMC999", doi="10.1/x")

        assert result.source == "europepmc_pdf"
        assert result.pdf_url == "https://europepmc.org/x.pdf"
        assert remote.searches() == 1


class TestACachedPDFKeepsItsAbstract:
    """A cached-PDF hit returned less than the retrieval that wrote it (#305).

    A body-less JATS render is held back and paired with a PDF that yields no
    text — ``convert_pdfs=False``, no ``bmlib[pdf]``, a scan. The PDF is cached
    and the abstract deliberately is not, so the next call hit the PDF, got no
    text out of it, and returned ``content_kind="none"`` without a request:
    the chain that produced the abstract never ran again. The abstract is now
    kept beside the PDF and read only on such a hit.
    """

    PDF = b"%PDF-1.4 not really a pdf"

    def _remote(self) -> _Remote:
        return _Remote(
            served={"PMC1": "abstract_only_article.xml"},
            search_pmcid="PMC1",
            search_pdf="https://europepmc.org/x.pdf",
            pdf_bytes=self.PDF,
        )

    def _twice(self, tmp_path, *, convert_pdfs: bool, get_converter=None):
        service = FullTextService(
            email="test@example.com",
            cache=FullTextCache(cache_dir=tmp_path),
            convert_pdfs=convert_pdfs,
        )
        service._http_get = self._remote()  # type: ignore[method-assign]
        patches = (
            patch("bmlib.fulltext.service.get_converter", get_converter)
            if get_converter is not None
            else contextlib.nullcontext()
        )
        with patches:
            first = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            with patch.object(service, "_http_get") as mock_get:
                second = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
                mock_get.assert_not_called()
        return first, second

    def test_with_extraction_off(self, tmp_path):
        first, second = self._twice(tmp_path, convert_pdfs=False)

        assert (first.source, first.content_kind) == ("europepmc_pdf", "abstract")
        assert (second.source, second.content_kind) == ("cached", "abstract")
        assert second.html == first.html
        assert second.file_path == first.file_path

    def test_with_a_pdf_that_yields_no_text(self, tmp_path):
        converter = MagicMock()
        converter.convert.return_value = ConversionResult(
            success=False,
            text="",
            format="plaintext",
            page_count=0,
            converted_pages=0,
            char_count=0,
            error_message="Invalid or corrupted PDF",
        )
        first, second = self._twice(
            tmp_path, convert_pdfs=True, get_converter=MagicMock(return_value=converter)
        )

        assert first.content_kind == "abstract"
        assert second.content_kind == "abstract"
        assert second.html == first.html

    def test_extracted_text_still_beats_the_abstract(self, tmp_path):
        """The abstract is the fallback on a hit, as it was on the retrieval."""
        text = "Extracted article prose from the PDF."
        converter = MagicMock()
        converter.convert.return_value = ConversionResult(
            success=True,
            text=text,
            format="plaintext",
            page_count=1,
            converted_pages=1,
            char_count=len(text),
            page_texts=[text],
        )
        first, second = self._twice(
            tmp_path, convert_pdfs=True, get_converter=MagicMock(return_value=converter)
        )

        assert first.content_kind == second.content_kind == "extracted"
        assert "Extracted article prose" in (second.html or "")

    def test_the_abstract_is_never_served_as_full_text(self, tmp_path):
        """The ``html/`` rule stands: only a body-carrying render lives there."""
        self._twice(tmp_path, convert_pdfs=False)

        assert list((tmp_path / "html").iterdir()) == []

    def test_an_abstract_with_no_pdf_beside_it_is_not_a_hit(self, tmp_path):
        """Read only on a PDF hit — alone it would make the abstract permanent."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_abstract("<p>stale abstract</p>", _sanitize_identifier("10.1/x"))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        remote = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")
        service._http_get = remote  # type: ignore[method-assign]

        result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")

    def test_nothing_is_kept_when_no_pdf_was_cached(self, tmp_path):
        """The abstract is a companion to a cached file, not a cache of its own."""
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=False
        )
        remote = self._remote()
        remote.pdf_bytes = b"<html>a landing page</html>"
        service._http_get = remote  # type: ignore[method-assign]

        result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert result.content_kind == "abstract"
        assert result.file_path is None
        assert not (tmp_path / "abstracts").exists()

    def test_an_unwritable_abstract_costs_the_retrieval_nothing(self, tmp_path, caplog):
        """Reported through the shared cache-write warning, like the other two."""
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=False
        )
        service._http_get = self._remote()  # type: ignore[method-assign]
        assert service.cache is not None

        with (
            caplog.at_level(logging.WARNING),
            patch.object(service.cache, "save_abstract", side_effect=OSError("read-only")),
        ):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert result.content_kind == "abstract"
        assert (
            "Could not cache the abstract, or the JATS XML it was rendered from, beside a "
            "cached PDF (OSError: read-only)" in caplog.text
        )
        # Not the directory-wide warning: the PDF was cached, and that
        # warning's one-shot key must stay free for a fault that is.
        assert "nothing is being cached" not in caplog.text

    def test_a_failed_abstract_save_leaves_the_directory_warning_free(self, tmp_path, caplog):
        """A later directory-wide fault of the same type is still reported.

        Found by PR review: sharing the cache-write key, an older cache whose
        read-only root refuses ``abstracts/`` spent the one-shot warning, and a
        later ``html/`` write failing the same way was then silent.
        """
        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=False
        )
        service._http_get = self._remote()  # type: ignore[method-assign]
        assert service.cache is not None

        with (
            caplog.at_level(logging.WARNING),
            patch.object(service.cache, "save_abstract", side_effect=OSError("abstracts")),
            patch.object(service.cache, "save_html", side_effect=OSError("html")),
        ):
            service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            service._http_get = _Remote(  # type: ignore[method-assign]
                served={"PMC2": "sample_article.xml"}, search_pmcid="PMC2"
            )
            service.fetch_fulltext(doi="10.1/y", identifier="10.1/y")

        assert "Could not write to the full-text cache (OSError: html)" in caplog.text

    def test_an_undecodable_abstract_on_a_pdf_hit_heals(self, tmp_path, caplog):
        """Read through the same guard as the HTML entry, so it is moved aside."""
        first_service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=False
        )
        first_service._http_get = self._remote()  # type: ignore[method-assign]
        first_service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
        key = _sanitize_identifier("10.1/x")
        (tmp_path / "abstracts" / f"{key}.html").write_bytes("<p>Ω</p>".encode()[:4])

        service = FullTextService(
            email="test@example.com", cache=FullTextCache(cache_dir=tmp_path), convert_pdfs=False
        )
        service._http_get = self._remote()  # type: ignore[method-assign]
        with caplog.at_level(logging.WARNING):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert result.content_kind == "abstract"
        assert f"Could not read the cached full text for {key} (UnicodeDecodeError" in caplog.text
        assert (tmp_path / "abstracts" / f"{key}.html.corrupt").exists()


class TestAnUnreadableCachedPDFHeals:
    """A directory standing where the cached PDF should be (#309).

    ``get_pdf`` returned it as a hit, extraction swallowed the failure, and the
    same bogus ``source="cached"`` result came back on every run. It now raises
    like ``get_html``, so the read guard moves the entry aside and the chain
    re-fetches.
    """

    def test_the_entry_is_moved_aside_and_the_chain_runs(self, tmp_path, caplog):
        cache = FullTextCache(cache_dir=tmp_path)
        key = _sanitize_identifier("10.1/x")
        (tmp_path / "pdfs" / f"{key}.pdf").mkdir()
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        remote = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")
        service._http_get = remote  # type: ignore[method-assign]

        with caplog.at_level(logging.WARNING):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert (tmp_path / "pdfs" / f"{key}.pdf.corrupt").is_dir()
        assert not (tmp_path / "pdfs" / f"{key}.pdf").exists()
        assert f"Could not read the cached full text for {key} (IsADirectoryError" in caplog.text


class TestTheServiceWritesTheDocumentedKey:
    """``sanitize_identifier(identifier)`` is the filename, however long (#309)."""

    @pytest.mark.parametrize("length", [10, 150, 300])
    def test_a_long_doi_is_cached_under_its_documented_key(self, tmp_path, length):
        doi = "10.1234/" + "a" * length
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote(  # type: ignore[method-assign]
            served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1"
        )

        service.fetch_fulltext(doi=doi, identifier=doi)

        assert (tmp_path / "html" / f"{_sanitize_identifier(doi)}.html").is_file()
        assert cache.get_html(doi) is not None


def _extracting(text: str = "Extracted article prose from the PDF.") -> MagicMock:
    """A ``get_converter`` stand-in whose converter extracts *text* from any PDF."""
    converter = MagicMock()
    converter.convert.return_value = ConversionResult(
        success=True,
        text=text,
        format="plaintext",
        page_count=1,
        converted_pages=1,
        char_count=len(text),
        page_texts=[text],
    )
    return MagicMock(return_value=converter)


_NO_TEXT = ConversionResult(
    success=False,
    text="",
    format="plaintext",
    page_count=0,
    converted_pages=0,
    char_count=0,
    error_message="Invalid or corrupted PDF",
)


class TestAnEntryFromAnOlderRendererIsRefetched:
    """A superseded rendering is re-fetched, and kept while the cache still serves it (#172).

    Every entry an earlier bmlib wrote carries no renderer stamp, so after an
    upgrade each one reads as stale. The service runs the chain as it would
    for an article never cached; what that writes carries the current stamp,
    so the next call is an ordinary hit. Where the chain returns less than the
    stale rendering would serve, that rendering is served. A stale entry is
    deleted only once the cache would no longer serve it, never because of
    what the chain returned, which is not what it wrote. Falling
    through to the next entry instead would be worse in both places a stale
    entry can sit: a stale HTML entry beside a cached PDF would hand back the
    PDF and never re-fetch the JATS, and a stale abstract beside a PDF hit
    would never be re-rendered at all, since a PDF hit ends the chain.
    """

    CACHE_ID = _sanitize_identifier("10.1/x")
    PDF = b"%PDF-1.4 not really a pdf"

    @staticmethod
    def _supersede(path: str) -> None:
        Path(path).write_text("<h1>Rendered before the stamp</h1>", encoding="utf-8")

    def test_a_stale_html_entry_is_refetched_and_then_served(self, tmp_path):
        cache = FullTextCache(cache_dir=tmp_path)
        self._supersede(cache.save_html("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")  # type: ignore[method-assign]

        first = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
        with patch.object(service, "_http_get") as mock_get:
            second = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            mock_get.assert_not_called()

        assert (first.source, first.content_kind) == ("europepmc", "fulltext")
        assert "Rendered before the stamp" not in (first.html or "")
        assert (second.source, second.html) == ("cached", first.html)

    def test_a_stale_html_entry_does_not_fall_through_to_the_pdf(self, tmp_path):
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        self._supersede(cache.save_html("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")  # type: ignore[method-assign]

        result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")

    def test_a_stale_abstract_beside_a_pdf_is_rendered_again(self, tmp_path):
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        stale = cache.save_abstract("<p>x</p>", self.CACHE_ID)
        self._supersede(stale)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(  # type: ignore[method-assign]
            served={"PMC1": "abstract_only_article.xml"},
            search_pmcid="PMC1",
            search_pdf="https://europepmc.org/x.pdf",
            pdf_bytes=self.PDF,
        )

        first = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
        with patch.object(service, "_http_get") as mock_get:
            second = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            mock_get.assert_not_called()

        assert first.content_kind == "abstract"
        assert "Rendered before the stamp" not in (first.html or "")
        assert (second.source, second.content_kind, second.html) == (
            "cached",
            "abstract",
            first.html,
        )

    def test_an_outage_serves_the_stale_abstract_and_keeps_it(self, tmp_path):
        """The correctness review's case: deleting first made one outage permanent.

        The abstract beside a PDF is reachable only through a PDF hit, which
        ends the chain, so a stale one deleted before a failed re-fetch never
        came back. It is served as the cache served it before the stamp, kept,
        and replaced once the sources answer.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        stale = cache.save_abstract("<p>x</p>", self.CACHE_ID)
        self._supersede(stale)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)

        service._http_get = _Remote()  # type: ignore[method-assign]
        during = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (during.source, during.content_kind) == ("cached", "abstract")
        assert during.html == "<h1>Rendered before the stamp</h1>"
        assert cache.stale_entries(self.CACHE_ID) == [stale]

        service._http_get = _Remote(  # type: ignore[method-assign]
            served={"PMC1": "abstract_only_article.xml"},
            search_pmcid="PMC1",
            search_pdf="https://europepmc.org/x.pdf",
            pdf_bytes=self.PDF,
        )
        after = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
        with patch.object(service, "_http_get") as mock_get:
            settled = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            mock_get.assert_not_called()

        assert after.content_kind == "abstract"
        assert "Rendered before the stamp" not in (after.html or "")
        assert cache.stale_entries(self.CACHE_ID) == []
        assert (settled.source, settled.html) == ("cached", after.html)

    def test_the_stale_abstract_served_through_an_outage_carries_its_faults(self, tmp_path):
        """#603 on this path: the outage is why the old copy was served.

        Every source answers 503, so the re-fetch comes back with nothing and
        the stale abstract is served. That is not a cache hit, since the chain
        ran, and the caller has to be able to tell it from the best a retry
        can do.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        self._supersede(cache.save_abstract("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        down = MagicMock()
        down.status_code = 503

        with patch.object(service, "_http_get", return_value=down):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("cached", "abstract")
        assert result.tier_faults == ["FullTextError", "FullTextError", "FullTextError"]

    def test_a_stale_html_entry_keeps_its_own_xml_over_an_abstracts(self, tmp_path):
        """The stale HTML is served over a PDF and an abstract, with the XML it came from.

        ``jats/`` holds one document per key, so an abstract's XML written
        beside the PDF would have been handed back as the HTML's.
        """
        own = b"<article>the HTML's own</article>"
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_jats(own, self.CACHE_ID)
        self._supersede(cache.save_html("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(  # type: ignore[method-assign]
            served={"PMC1": "abstract_only_article.xml"},
            search_pmcid="PMC1",
            search_pdf="https://europepmc.org/x.pdf",
            pdf_bytes=self.PDF,
        )

        result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("cached", "fulltext")
        assert result.jats_xml == own
        assert cache.get_jats(self.CACHE_ID) == own

    def test_a_chain_that_raises_serves_the_stale_html(self, tmp_path):
        cache = FullTextCache(cache_dir=tmp_path)
        self._supersede(cache.save_html("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote()  # type: ignore[method-assign]

        result = service.fetch_fulltext(pmc_id="PMC1", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("cached", "fulltext")
        assert result.html == "<h1>Rendered before the stamp</h1>"
        assert cache.stale_entries(self.CACHE_ID) == [
            str(tmp_path / "html" / f"{self.CACHE_ID}.html")
        ]

    def test_nothing_to_serve_still_raises(self, tmp_path):
        """A stale abstract with no PDF beside it is never a hit, stale or not."""
        cache = FullTextCache(cache_dir=tmp_path)
        self._supersede(cache.save_abstract("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote()  # type: ignore[method-assign]

        with pytest.raises(FullTextError):
            service.fetch_fulltext(pmc_id="PMC1", identifier="10.1/x")

    def test_a_re_fetch_returning_less_serves_the_stale_html(self, tmp_path, caplog):
        """Europe PMC down, the PDF host up: the fresh result is the lesser one."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        self._supersede(cache.save_html("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(  # type: ignore[method-assign]
            search_pdf="https://europepmc.org/x.pdf", pdf_bytes=self.PDF
        )

        with caplog.at_level(logging.INFO, logger="bmlib.fulltext.service"):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("cached", "fulltext")
        assert cache.stale_entries(self.CACHE_ID) == [
            str(tmp_path / "html" / f"{self.CACHE_ID}.html")
        ]
        assert (
            f"Re-fetching {self.CACHE_ID} returned none, less than its cached rendering "
            "(fulltext) from an older bmlib; serving that, and trying again on the next lookup."
        ) in [r.getMessage() for r in caplog.records]

    def test_a_chain_that_raises_is_logged_as_returning_nothing(self, tmp_path, caplog):
        cache = FullTextCache(cache_dir=tmp_path)
        self._supersede(cache.save_html("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote()  # type: ignore[method-assign]

        with caplog.at_level(logging.INFO, logger="bmlib.fulltext.service"):
            service.fetch_fulltext(pmc_id="PMC1", identifier="10.1/x")

        assert (
            f"Re-fetching {self.CACHE_ID} returned nothing, less than its cached rendering "
            "(fulltext) from an older bmlib; serving that, and trying again on the next lookup."
        ) in [r.getMessage() for r in caplog.records]

    def test_a_fresh_abstract_does_not_replace_stale_full_text(self, tmp_path):
        """The medRxiv shape: body-less JATS now, full text cached before the stamp.

        Ranks full text above an abstract; were the two equal, the abstract
        would win the tie and the full text would be deleted.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        html = cache.save_html("<p>x</p>", self.CACHE_ID)
        self._supersede(html)
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote(  # type: ignore[method-assign]
            served={"PMC1": "abstract_only_article.xml"}, search_pmcid="PMC1"
        )

        result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind, result.html) == (
            "cached",
            "fulltext",
            "<h1>Rendered before the stamp</h1>",
        )
        assert cache.stale_entries(self.CACHE_ID) == [html]

    def test_fresh_extracted_text_does_not_replace_stale_full_text(self, tmp_path):
        """Ranks full text above extracted text, from both sides of the comparison."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        html = cache.save_html("<p>x</p>", self.CACHE_ID)
        self._supersede(html)
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote(  # type: ignore[method-assign]
            search_pdf="https://europepmc.org/x.pdf", pdf_bytes=self.PDF
        )

        with patch("bmlib.fulltext.service.get_converter", _extracting()):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind, result.html) == (
            "cached",
            "fulltext",
            "<h1>Rendered before the stamp</h1>",
        )
        assert cache.stale_entries(self.CACHE_ID) == [html]

    def test_fresh_extracted_text_beats_a_stale_abstract_still_served(self, tmp_path):
        """Ranks extracted text above an abstract; and the abstract, still served, stays.

        The chain extracts text from the PDF it downloaded, but the cached PDF
        yields none when read back, so the cache would still serve the stale
        abstract: the fresh result is returned, the abstract kept.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        abstract = cache.save_abstract("<p>x</p>", self.CACHE_ID)
        self._supersede(abstract)
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote(  # type: ignore[method-assign]
            search_pdf="https://europepmc.org/x.pdf", pdf_bytes=self.PDF
        )
        converter = _extracting()
        text = converter.return_value.convert.return_value
        converter.return_value.convert.side_effect = [text, _NO_TEXT]

        with patch("bmlib.fulltext.service.get_converter", converter):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("europepmc_pdf", "extracted")
        assert cache.stale_entries(self.CACHE_ID) == [abstract]

    def test_a_stale_abstract_the_cache_no_longer_serves_is_discarded(self, tmp_path):
        """The PDF now yields text, so the abstract behind it is never read: it goes."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        abstract = cache.save_abstract("<p>x</p>", self.CACHE_ID)
        self._supersede(abstract)
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote(  # type: ignore[method-assign]
            search_pdf="https://europepmc.org/x.pdf", pdf_bytes=self.PDF
        )

        with patch("bmlib.fulltext.service.get_converter", _extracting()):
            first = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            with patch.object(service, "_http_get") as mock_get:
                second = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
                mock_get.assert_not_called()

        assert (first.source, first.content_kind) == ("europepmc_pdf", "extracted")
        assert not Path(abstract).exists()
        assert (second.source, second.content_kind, second.html) == (
            "cached",
            "extracted",
            first.html,
        )

    def test_a_stale_abstract_nobody_reads_goes_even_when_the_cache_is_served(
        self, tmp_path, caplog
    ):
        """The discard is not tied to the chain winning.

        The chain finds nothing, so the cache's answer is served — but that
        answer is the PDF's text, the stale abstract behind it unread. Kept,
        it would send the article to the chain at every lookup, for as long as
        the sources answer less than the PDF does: offline, for good.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        abstract = cache.save_abstract("<p>x</p>", self.CACHE_ID)
        self._supersede(abstract)
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote()  # type: ignore[method-assign]

        with (
            patch("bmlib.fulltext.service.get_converter", _extracting()),
            caplog.at_level(logging.INFO, logger="bmlib.fulltext.service"),
        ):
            first = service.fetch_fulltext(pmc_id="PMC1", identifier="10.1/x")
            with patch.object(service, "_http_get") as mock_get:
                second = service.fetch_fulltext(pmc_id="PMC1", identifier="10.1/x")
                mock_get.assert_not_called()

        assert (first.source, first.content_kind) == ("cached", "extracted")
        assert not Path(abstract).exists()
        assert (second.source, second.content_kind, second.html) == (
            "cached",
            "extracted",
            first.html,
        )
        assert (
            f"Re-fetching {self.CACHE_ID} returned nothing, less than its current cached "
            "copy (extracted); serving that."
        ) in [r.getMessage() for r in caplog.records]

    def test_a_current_html_entry_written_ahead_discards_the_stale_abstract(self, tmp_path):
        """The service's own discard, not an overwrite: the abstract is a different file."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        abstract = cache.save_abstract("<p>x</p>", self.CACHE_ID)
        self._supersede(abstract)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")  # type: ignore[method-assign]

        first = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
        with patch.object(service, "_http_get") as mock_get:
            second = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            mock_get.assert_not_called()

        assert (first.source, first.content_kind) == ("europepmc", "fulltext")
        assert not Path(abstract).exists()
        assert (second.source, second.html) == ("cached", first.html)

    def test_a_tie_the_chain_did_not_cache_keeps_the_stale_abstract(self, tmp_path, caplog):
        """The second review's case: a tie decided on what was returned lost the abstract.

        The PDF tier fails, so the body-less JATS abstract the chain returns is
        not cached (only one beside a PDF downloaded this run is). It ties the
        stale abstract and is returned, being current — but the cache would
        still serve the stale one, so it stays: discarded, the next lookup was
        a PDF hit with no text, which ends the chain for good.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        abstract = cache.save_abstract("<p>x</p>", self.CACHE_ID)
        self._supersede(abstract)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(  # type: ignore[method-assign]
            served={"PMC1": "abstract_only_article.xml"}, search_pmcid="PMC1"
        )

        with caplog.at_level(logging.INFO):
            first = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
        service._http_get = _Remote()  # type: ignore[method-assign]
        later = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        messages = [r.getMessage() for r in caplog.records]
        assert (first.source, first.content_kind) == ("europepmc", "abstract")
        assert "Rendered before the stamp" not in (first.html or "")
        assert cache.stale_entries(self.CACHE_ID) == [abstract]
        assert (later.source, later.content_kind, later.html) == (
            "cached",
            "abstract",
            "<h1>Rendered before the stamp</h1>",
        )
        assert (
            f"Keeping the cached rendering of {self.CACHE_ID} from an older bmlib: the "
            "re-fetch returned abstract and did not replace it, so the cache would still "
            "serve it (abstract). Trying again on the next lookup."
        ) in messages
        assert not any(m.startswith("Discarded") for m in messages)
        # The probe's read is not a hit anyone was served.
        assert not any(
            r.levelno == logging.INFO and r.getMessage().startswith("Cache hit")
            for r in caplog.records
        )

    def test_a_failed_html_write_keeps_the_stale_html(self, tmp_path):
        """Full text returned is not full text written: the stale entry is the only copy."""
        cache = FullTextCache(cache_dir=tmp_path)
        html = cache.save_html("<p>x</p>", self.CACHE_ID)
        self._supersede(html)
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")  # type: ignore[method-assign]

        with patch.object(cache, "save_html", side_effect=OSError(errno.ENOSPC, "full")):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind) == ("europepmc", "fulltext")
        assert Path(html).read_text(encoding="utf-8") == "<h1>Rendered before the stamp</h1>"

    def test_a_probe_that_cannot_read_keeps_everything_and_says_so(self, tmp_path, caplog):
        """ "Could not tell" is not "nothing older": nothing is discarded on it.

        The PDF is first opened after the chain, so a read failing there is
        not a file changing underneath the lookup but a fault of its own — here
        one the cached PDF raises — and it is reported as the read guard
        reports one, naming the exception.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        abstract = cache.save_abstract("<p>x</p>", self.CACHE_ID)
        self._supersede(abstract)
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote()  # type: ignore[method-assign]

        with (
            caplog.at_level(logging.WARNING),
            patch.object(cache, "get_pdf", side_effect=PermissionError(errno.EACCES, "denied")),
            patch.object(cache, "quarantine", wraps=cache.quarantine) as quarantine,
        ):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        # Moved aside as the read guard moves one; here the files themselves
        # read fine, so nothing is moved and the stale abstract stays.
        quarantine.assert_called_once_with(self.CACHE_ID)
        assert (result.source, result.content_kind) == ("doi", "none")
        assert Path(abstract).read_text(encoding="utf-8") == "<h1>Rendered before the stamp</h1>"
        assert [
            r.getMessage()
            for r in caplog.records
            if r.levelno == logging.WARNING and r.getMessage().startswith("Could not")
        ] == [
            f"Could not read the cached rendering of {self.CACHE_ID} after re-fetching it "
            "(PermissionError: [Errno 13] denied); the entries an older bmlib renderer wrote "
            "are kept, and the re-fetch's own result stands."
        ]

    def test_a_cache_subclass_without_stale_ok_is_reported_and_loses_nothing(
        self, tmp_path, caplog
    ):
        """A downstream subclass overriding ``get_html`` with the old signature.

        The ``TypeError`` is a defect, and it is reported as one at WARNING by
        the read guard; the stale entry is not discarded on it.
        """

        class OldCache(FullTextCache):
            def get_html(self, identifier):  # type: ignore[override]
                return super().get_html(identifier)

        cache = OldCache(cache_dir=tmp_path)
        html = cache.save_html("<p>x</p>", self.CACHE_ID)
        self._supersede(html)
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote()  # type: ignore[method-assign]

        with caplog.at_level(logging.WARNING):
            service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert Path(html).read_text(encoding="utf-8") == "<h1>Rendered before the stamp</h1>"
        assert any(
            r.getMessage().startswith(
                f"Could not read the cached full text for {self.CACHE_ID} (TypeError"
            )
            for r in caplog.records
        )

    def test_current_html_beside_a_stale_abstract_is_served_without_a_request(self, tmp_path):
        """A stale abstract behind current full text is never served, so never re-fetched."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        cache.save_html("<h1>Current</h1>", self.CACHE_ID)
        self._supersede(cache.save_abstract("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)

        with patch.object(service, "_http_get") as mock_get:
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            mock_get.assert_not_called()

        assert (result.source, result.html) == ("cached", "<h1>Current</h1>")

    def test_a_newer_html_entry_is_not_re_fetched_over(self, tmp_path):
        """Two versions sharing a directory: the older one serves the newer full text.

        Re-fetching it because of the stale abstract beside it would let the
        older process overwrite a newer rendering with its own.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        html = cache.save_html("<h1>Newer</h1>", self.CACHE_ID)
        Path(html).write_text(
            f"<!-- bmlib-fulltext-renderer: {RENDERER_VERSION + 1} -->\n<h1>Newer</h1>",
            encoding="utf-8",
        )
        self._supersede(cache.save_abstract("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)

        with patch.object(service, "_http_get") as mock_get:
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            mock_get.assert_not_called()

        assert (result.source, result.html) == ("cached", "<h1>Newer</h1>")

    def test_an_undecodable_abstract_does_not_cost_current_full_text(self, tmp_path, caplog):
        """On ``main`` this was a plain HTML hit; the abstract behind it is never read."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        cache.save_html("<h1>Current</h1>", self.CACHE_ID)
        Path(cache.save_abstract("<p>x</p>", self.CACHE_ID)).write_bytes(b"\xff\xfe\xfa")
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)

        with caplog.at_level(logging.WARNING), patch.object(service, "_http_get") as mock_get:
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            mock_get.assert_not_called()

        assert (result.source, result.html) == ("cached", "<h1>Current</h1>")
        assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []

    def test_an_undecodable_abstract_does_not_cost_stale_html_its_fallback(self, tmp_path):
        """A stale HTML entry decides the lookup on its own: the abstract is not read."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        self._supersede(cache.save_html("<p>x</p>", self.CACHE_ID))
        Path(cache.save_abstract("<p>x</p>", self.CACHE_ID)).write_bytes(b"\xff\xfe\xfa")
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote()  # type: ignore[method-assign]

        result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert (result.source, result.content_kind, result.html) == (
            "cached",
            "fulltext",
            "<h1>Rendered before the stamp</h1>",
        )

    def test_an_entry_undecodable_at_the_discard_is_moved_aside(self, tmp_path, caplog):
        """A read failure inside the discard is reported as itself, and quarantined."""
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        self._supersede(cache.save_abstract("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")  # type: ignore[method-assign]
        failure = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

        with (
            caplog.at_level(logging.WARNING),
            patch.object(cache, "discard_stale", side_effect=failure),
            patch.object(cache, "quarantine", wraps=cache.quarantine) as quarantine,
        ):
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        assert result.content_kind == "fulltext"
        quarantine.assert_called_once_with(self.CACHE_ID)
        assert [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING] == [
            "Could not discard the cache entries an older bmlib renderer wrote for "
            f"{self.CACHE_ID} (UnicodeDecodeError: {failure}). While they stay on disk, an "
            "article with no current HTML entry is re-fetched at every lookup. Further "
            "UnicodeDecodeError failures will not be repeated."
        ]

    @pytest.mark.skipif(
        hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores a read-only mode"
    )
    def test_a_read_only_cache_is_reported_once_and_as_itself(self, tmp_path, caplog):
        """The correctness review's second case: a failed delete is not a failed read.

        Two articles whose stale abstract the cache no longer serves, once full
        text has been written ahead of it, in a read-only ``abstracts/``: the
        failed removal is reported once per service, naming the first article,
        and never as a read.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        ids = [_sanitize_identifier("10.1/x"), _sanitize_identifier("10.1/y")]
        for cache_id in ids:
            cache.save_pdf(self.PDF, cache_id)
            self._supersede(cache.save_abstract("<p>x</p>", cache_id))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")  # type: ignore[method-assign]
        abstracts = tmp_path / "abstracts"
        abstracts.chmod(0o555)
        try:
            with caplog.at_level(logging.WARNING):
                results = [
                    service.fetch_fulltext(doi=doi, identifier=doi) for doi in ("10.1/x", "10.1/y")
                ]
        finally:
            abstracts.chmod(0o755)

        warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert [r.content_kind for r in results] == ["fulltext", "fulltext"]
        assert not any("Could not read the cached full text" in w for w in warnings)
        assert [w for w in warnings if w.startswith("Could not discard")] == [
            "Could not discard the cache entries an older bmlib renderer wrote for "
            f"{ids[0]} (PermissionError: [Errno 13] Permission denied: "
            f"'{abstracts / (ids[0] + '.html')}'). While they stay on disk, an article "
            "with no current HTML entry is re-fetched at every lookup. Further "
            "PermissionError failures will not be repeated."
        ]

    @pytest.mark.skipif(
        hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores a read-only mode"
    )
    def test_a_tie_goes_to_the_fresh_result(self, tmp_path):
        """Equal content: the current rendering is returned, even where it cannot be cached.

        A read-only ``abstracts/`` keeps the stale entry on disk through a
        re-fetch that rendered the same kind of content and downloaded the PDF:
        one way to reach a tie the chain did not settle by overwriting. The
        other, a PDF tier that fails, is the test above that keeps the abstract.
        """
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_pdf(self.PDF, self.CACHE_ID)
        self._supersede(cache.save_abstract("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache, convert_pdfs=False)
        service._http_get = _Remote(  # type: ignore[method-assign]
            served={"PMC1": "abstract_only_article.xml"},
            search_pmcid="PMC1",
            search_pdf="https://europepmc.org/x.pdf",
            pdf_bytes=self.PDF,
        )
        abstracts = tmp_path / "abstracts"
        abstracts.chmod(0o555)
        try:
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
        finally:
            abstracts.chmod(0o755)

        assert (result.source, result.content_kind) == ("europepmc_pdf", "abstract")
        assert "Rendered before the stamp" not in (result.html or "")

    def test_the_re_fetch_is_logged(self, tmp_path, caplog):
        cache = FullTextCache(cache_dir=tmp_path)
        self._supersede(cache.save_html("<p>x</p>", self.CACHE_ID))
        service = FullTextService(email="test@example.com", cache=cache)
        service._http_get = _Remote(served={"PMC1": "sample_article.xml"}, search_pmcid="PMC1")  # type: ignore[method-assign]

        with caplog.at_level(logging.INFO, logger="bmlib.fulltext.service"):
            service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")

        lines = [r.getMessage() for r in caplog.records if "older bmlib renderer" in r.getMessage()]
        assert lines == [
            f"The cached rendering of {self.CACHE_ID} was written by an older bmlib "
            f"renderer (now {RENDERER_VERSION}); re-fetching."
        ]

    def test_a_current_entry_is_still_served_without_a_request(self, tmp_path):
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html("<h1>Current</h1>", self.CACHE_ID)
        service = FullTextService(email="test@example.com", cache=cache)

        with patch.object(service, "_http_get") as mock_get:
            result = service.fetch_fulltext(doi="10.1/x", identifier="10.1/x")
            mock_get.assert_not_called()

        assert (result.source, result.html) == ("cached", "<h1>Current</h1>")


def test_every_content_kind_is_ranked():
    """A ``ContentKind`` added later must take a rank, or the stale path raises ``KeyError``."""
    assert set(_CONTENT_RANK) == set(get_args(ContentKind))
    assert sorted(_CONTENT_RANK, key=_CONTENT_RANK.__getitem__) == [
        "none",
        "abstract",
        "extracted",
        "fulltext",
    ]


class _Index:
    """An integer that is not an ``int`` — a NumPy or pandas one, as read from a table."""

    def __init__(self, value: int) -> None:
        self.value = value

    def __index__(self) -> int:
        return self.value


class _PmidWithItsOwnStr(str):
    """A ``str`` subclass whose ``__str__`` names another PMID: the value is read, not this."""

    def __str__(self) -> str:
        return "1"


class TestTheCallersPmidIsCanonicalOrRefused:
    """Issue #478: a PMID is sent canonical, and an unusable one is set aside.

    It reached a Lucene query, the ID Converter and the PubMed-URL fallback as
    given, so a padded PMID found nothing (*"Europe PMC holds no record"*) and
    ``"1 OR 2"`` widened the query past its ``SRC:MED`` guard. **Refused, not
    raised** — the maintainer's choice for this module: the chain has other
    identifiers, and the downstream measured catches every exception as
    *"unavailable"*.
    """

    _CANONICAL_PAIRS = [
        ("0033301246", "33301246"),
        (" 07\n", "7"),
        ("1", "1"),
        ("10", "10"),
        ("\t7", "7"),
        (7, "7"),
        (_Index(33301246), "33301246"),
        (_Index(0), ""),
        # Both modules strip with the unbound `str.strip`, so the agreement
        # test fails on a `str(pmid).strip()` in either (PR #536's review).
        (_PmidWithItsOwnStr(" 33301246 "), "33301246"),
        ("", ""),
        ("   ", ""),
        (None, ""),
        (0, ""),
    ]
    _CANONICAL = [given for given, _ in _CANONICAL_PAIRS]

    @pytest.mark.parametrize(("given", "canonical"), _CANONICAL_PAIRS)
    def test_a_pmid_is_canonical_or_none(self, given, canonical):
        assert _normalise_pmid(given) == canonical

    # `"1١٢"` is an ASCII digit then two Arabic-Indic ones: it pins the
    # `[0-9]` spelling, which a `\d` without `re.ASCII` would widen to admit
    # them after a first `[1-9]`. The flag itself is inert on `[0-9]`.
    _REFUSED = [
        "PMC7745181",
        "1 OR 2",
        "1 2",
        "0",
        "000",
        "-5",
        -5,
        _Index(-5),
        "33301246.5",
        "١٢٣",
        "1١٢",
        "１２３",
        True,
        1.5,
        b"1",
        # Faking `str` as its class (issue #500).
        pytest.param(Mock(spec=str), id="mock-spec-str"),
    ]

    @pytest.mark.parametrize("given", _REFUSED)
    def test_anything_else_is_refused(self, given):
        with pytest.raises(FullTextError, match="Not a usable PMID"):
            _normalise_pmid(given)

    def test_a_value_neither_text_nor_an_integer_says_so(self):
        with pytest.raises(FullTextError) as raised:
            _normalise_pmid(1.5)
        assert str(raised.value) == "Not a usable PMID: 1.5 is neither text nor an integer"

    class _RaisingIndex:
        def __index__(self) -> int:
            raise RuntimeError("broken")

    class _FloatIndex:
        def __index__(self):
            return 1.5

    @pytest.mark.parametrize(
        ("given", "cause"),
        [
            (_RaisingIndex(), "RuntimeError"),
            (_FloatIndex(), "TypeError"),
            # `str()` of an int past `sys.get_int_max_str_digits()`.
            pytest.param(10**5000, "ValueError", id="int-past-str-limit"),
        ],
    )
    def test_whatever_the_callers_integer_raises_is_a_refusal(self, given, cause):
        # Anything but a FullTextError escapes ahead of Tier 0 and costs the
        # article its DOI and PMC ID too, which is what refusing exists to stop.
        with pytest.raises(FullTextError, match="could not be read as an integer") as raised:
            _normalise_pmid(given)
        assert str(raised.value).endswith(f"({cause})")

    def test_an_unprintable_value_is_named_by_its_type(self, monkeypatch):
        # `reprlib.repr` of an int past the str-digit limit raises before
        # Python 3.13 and abbreviates it after, so the failure is staged.
        def unprintable(value):
            raise ValueError("Exceeds the limit (4300 digits) for integer string conversion")

        monkeypatch.setattr("bmlib.fulltext.service.reprlib.repr", unprintable)
        with pytest.raises(FullTextError) as raised:
            _normalise_pmid(-5)
        assert str(raised.value) == (
            "Not a usable PMID: <unprintable int> is not ASCII digits, or is all zeros"
        )

    def test_a_pathological_pmid_still_lets_the_doi_answer(self):
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with http:
            result = service.fetch_fulltext(doi="10.1/x", pmid=10**5000)
        assert result.web_url == "https://doi.org/10.1/x"

    @staticmethod
    def _service_answering(urls: list[str]) -> tuple[FullTextService, MagicMock]:
        """A service whose every request is recorded and finds nothing."""
        service = FullTextService(email="test@example.com")
        empty = MagicMock(status_code=200)
        empty.content = json.dumps({"resultList": {"result": []}, "records": []}).encode()

        def get(url, **kwargs):
            params = kwargs.get("params") or {}
            urls.append(url + "".join(f" {k}={v}" for k, v in sorted(params.items())))
            return empty

        return service, patch.object(service, "_http_get", side_effect=get)

    def test_a_padded_pmid_is_sent_canonical_everywhere(self):
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with http:
            result = service.fetch_fulltext(pmid="0033301246")
        assert any("query=EXT_ID:33301246%20AND%20SRC:MED" in u for u in urls), urls
        assert any(" ids=33301246" in u for u in urls), urls
        assert not any("0033301246" in u for u in urls)
        assert result.web_url == "https://pubmed.ncbi.nlm.nih.gov/33301246/"

    def test_a_refused_pmid_is_set_aside_and_the_doi_still_searched(self, caplog):
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with http, caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"):
            result = service.fetch_fulltext(doi="10.1/x", pmid="1 OR 2")
        assert any("query=DOI:10.1%2Fx" in u for u in urls), urls
        assert not any("OR" in u for u in urls)
        assert result.web_url == "https://doi.org/10.1/x"
        # The caller's own input, which no retry changes, is not a fault (#603).
        assert result.tier_faults == []
        refusals = [r for r in caplog.records if "continuing without it" in r.getMessage()]
        assert [(r.levelno, r.getMessage()) for r in refusals] == [
            (
                logging.WARNING,
                "Not a usable PMID: '1 OR 2' is not ASCII digits, or is all zeros; "
                "continuing without it (also given: doi='10.1/x')",
            )
        ]

    def test_a_refused_pmid_is_reported_even_when_a_known_source_serves(self, caplog):
        # Ahead of Tier 0: a successful fetch must not hide bad caller data.
        service = FullTextService(email="test@example.com")
        # A pdf entry, since an html one is held rather than an answer (#579).
        source = FullTextSourceEntry(url="https://example.org/a.pdf", format="pdf", source="x")
        served = MagicMock(status_code=200, content=b"%PDF-1.4")
        served.headers = {"content-type": "application/pdf"}
        with (
            patch.object(service, "_http_get", return_value=served),
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(fulltext_sources=[source], pmid="1 OR 2")
        assert result.source == "x"  # Tier 0 answered; nothing later ran
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                logging.WARNING,
                "Not a usable PMID: '1 OR 2' is not ASCII digits, or is all zeros; "
                "continuing without it (also given: fulltext_sources=1)",
            )
        ]

    def test_a_refused_pmid_is_reported_on_a_cache_hit(self, tmp_path, caplog):
        # Ahead of the cache check: a caller passing `identifier` gets every
        # later lookup from the cache, which would hide the bad value for good.
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html("<h1>Cached</h1>", _sanitize_identifier("10.1/x"))
        service = FullTextService(email="test@example.com", cache=cache)
        with (
            patch.object(service, "_http_get") as http,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(doi="10.1/x", pmid="1 OR 2", identifier="10.1/x")
        assert result.source == "cached"
        http.assert_not_called()
        assert [r.getMessage() for r in caplog.records] == [
            "Not a usable PMID: '1 OR 2' is not ASCII digits, or is all zeros; "
            "continuing without it (also given: identifier='10.1/x', doi='10.1/x')"
        ]

    def test_a_refused_pmid_alone_is_an_exhausted_chain_not_an_empty_call(self, caplog):
        # It was given, as a malformed PMC ID is (#304), so the chain ends
        # with the exhaustion report — and with no link built from it, and no
        # request made.
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with (
            http,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
            pytest.raises(FullTextExhaustedError) as raised,
        ):
            service.fetch_fulltext(pmid="1 OR 2")
        assert str(raised.value) == (
            "Nothing retrieved and no DOI or PMID to fall back on — "
            "1 attempt failed (FullTextError)"
        )
        # The refusal is counted by the message, and is not a fault (#603, #565).
        assert (raised.value.faults, raised.value.absences) == ([], 0)
        assert urls == []

    def test_an_exhausted_chain_carries_its_faults_in_the_order_they_happened(self):
        # Two fault types, so a sorted, reversed or renamed list cannot pass:
        # Europe PMC's 503, then NCBI's transport failure, named by httpx, then
        # PMC Open Data's listing 503 (#751).
        service = FullTextService(email="test@example.com")
        answers = [
            MagicMock(status_code=503),
            httpx.ConnectError("down"),
            MagicMock(status_code=503),
        ]
        with (
            patch.object(service, "_http_get", side_effect=answers),
            pytest.raises(FullTextExhaustedError) as raised,
        ):
            service.fetch_fulltext(pmc_id="PMC9")
        assert (raised.value.faults, raised.value.absences) == (
            ["FullTextError", "ConnectError", "FullTextError"],
            0,
        )

    def test_an_exhausted_chain_error_pickles_with_its_fields(self):
        error = FullTextExhaustedError("Nothing retrieved", ["FullTextError", "ConnectError"], 3)
        error.add_note("row 12")
        copy_ = pickle.loads(pickle.dumps(error))
        assert type(copy_) is FullTextExhaustedError
        assert (str(copy_), copy_.faults, copy_.absences, copy_.__notes__) == (
            "Nothing retrieved",
            ["FullTextError", "ConnectError"],
            3,
            ["row 12"],
        )

    @staticmethod
    def _service_routing(urls: list[str], search_pmcid: str | None = None):
        """A service whose search finds *search_pmcid*, and every other request 404s."""
        service = FullTextService(email="test@example.com")
        missing = MagicMock(status_code=404)
        found = MagicMock(status_code=200)
        hits = [{"pmcid": search_pmcid, "inEPMC": "Y"}] if search_pmcid else []
        found.content = json.dumps({"resultList": {"result": hits}, "records": []}).encode()

        def get(url, **kwargs):
            params = kwargs.get("params") or {}
            urls.append(url + "".join(f" {k}={v}" for k, v in sorted(params.items())))
            return found if "/search?" in url or "idconv" in url else missing

        return service, patch.object(service, "_http_get", side_effect=get)

    def test_a_pmc_id_passed_as_a_pmid_is_used_as_one(self, caplog):
        # On `main` it reached the ID Converter as given, which resolves a
        # PMCID, so the article was retrieved; refusing it as a PMID and
        # stopping there lost it. Now Tier 1a asks for it directly, and it is
        # sent nowhere as a PMID.
        urls: list[str] = []
        service, http = self._service_routing(urls)
        with (
            http,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
            pytest.raises(FullTextError, match="Nothing retrieved"),
        ):
            service.fetch_fulltext(pmid=" PMC7745181\n")
        assert any(u.endswith("/PMC7745181/fullTextXML") for u in urls), urls
        assert not any("EXT_ID" in u or "idconv" in u for u in urls), urls
        refusals = [r.getMessage() for r in caplog.records if "Not a usable PMID" in r.getMessage()]
        assert refusals == [
            "Not a usable PMID: ' PMC7745181\\n' is not ASCII digits, or is all zeros; "
            "it is a PMC ID, so it is used as one"
        ]

    def test_a_pmc_id_passed_as_a_pmid_gives_way_to_the_callers_pmc_id(self, caplog):
        urls: list[str] = []
        service, http = self._service_routing(urls)
        with (
            http,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
            pytest.raises(FullTextError, match="Nothing retrieved"),
        ):
            service.fetch_fulltext(pmc_id="PMC1", pmid="PMC2")
        assert any(u.endswith("/PMC1/fullTextXML") for u in urls), urls
        assert not any("PMC2" in u for u in urls), urls
        assert [r.getMessage() for r in caplog.records if "PMC2" in r.getMessage()] == [
            "Not a usable PMID: 'PMC2' is not ASCII digits, or is all zeros; "
            "continuing without it (also given: pmc_id='PMC1')"
        ]

    def test_every_log_line_names_the_canonical_pmid(self, caplog):
        # The supersede line, the PubMed-URL fallback and the exhaustion
        # report all name the PMID the requests carried, not the padded one.
        urls: list[str] = []
        service, http = self._service_routing(urls, search_pmcid="PMC2")
        with http, caplog.at_level(logging.INFO, logger="bmlib.fulltext.service"):
            result = service.fetch_fulltext(pmc_id="PMC1", pmid="0033301246")
        assert result.web_url == "https://pubmed.ncbi.nlm.nih.gov/33301246/"
        messages = [r.getMessage() for r in caplog.records]
        assert (
            "PMC ID PMC1 gave no full text and is superseded by PMC2, which "
            "doi=None pmid=33301246 resolves to"
        ) in messages
        assert "Falling back to PubMed URL for PMID 33301246" in messages
        exhausted = [m for m in messages if m.startswith("No full text found for")]
        assert len(exhausted) == 1
        assert exhausted[0].startswith(
            "No full text found for doi=None pmid=33301246 — nothing was retrieved; "
        )
        assert not any("0033301246" in m for m in messages)

    def test_a_blank_pmid_is_no_pmid(self):
        service = FullTextService(email="test@example.com")
        with pytest.raises(FullTextError, match="No identifiers provided"):
            service.fetch_fulltext(pmid="   ")

    # Built from the two unit lists, so an input added to either is held to
    # agreeing too.
    @pytest.mark.parametrize(
        "given", _CANONICAL + _REFUSED + [pytest.param(10**5000, id="int-past-str-limit")]
    )
    def test_the_restated_rule_agrees_with_the_analyzers(self, given):
        # Restated, not imported, `transparency` being a module this one does
        # not depend on — so held to agreeing here. Same canonical form for
        # every PMID both accept, and refused here exactly where the analyzer
        # raises: the two modules differ in what they do with a bad PMID, not
        # in which PMIDs are bad.
        from bmlib.transparency.analyzer import _caller_pmid

        try:
            expected = _caller_pmid(given) or ""
        except (TypeError, ValueError):
            with pytest.raises(FullTextError):
                _normalise_pmid(given)
        else:
            assert _normalise_pmid(given) == expected


class _DoiWithItsOwnStrip(str):
    """A ``str`` subclass whose ``strip`` hands back something that is not text."""

    def strip(self, chars=None):  # type: ignore[override]
        return 42


class TestTheCallersDoiIsStrippedAndABlankOneIsNone:
    """Issue #475's rule, which ``transparency`` takes for the same DOI.

    A blank DOI was truthy, so ``fetch_fulltext(doi="  ")`` searched Europe
    PMC for ``DOI:  ``, asked Unpaywall, and returned ``https://doi.org/  ``
    as the article's link; a padded one was sent padded at all three. The
    maintainer's choice for both modules (2026-10-17): strip, count a blank
    as none, and **no shape check**. A DOI that is not text is set aside with
    a WARNING and the chain goes on, as a refused PMID is here (#478) and
    where the analyzer raises — the two modules differ in what they do with a
    bad DOI, not in which DOIs are bad.
    """

    _CASES = [
        None,
        "",
        "   ",
        "\n\t",
        " 10.1/x ",
        "10.1/x\n",
        "\u00a010.1/x",
        # Whitespace `str.strip` removes beyond the ASCII set and the no-break
        # space, so a rule narrowed to an explicit list in either module
        # disagrees with the other here (PR #484's review).
        "10.1/x\u2028",
        "\u300010.1/x",
        "\x8510.1/x",
        "\x1c10.1/x",
        _DoiWithItsOwnStrip(" 10.1/x "),
        "10.1/x",
        "not a doi",
        b"10.1/x",
        10,
        True,
        ["10.1/x"],
        # Faking `str` as its class (issue #500).
        pytest.param(Mock(spec=str), id="mock-spec-str"),
    ]

    @staticmethod
    def _service_answering(urls: list[str]) -> tuple[FullTextService, MagicMock]:
        return TestTheCallersPmidIsCanonicalOrRefused._service_answering(urls)

    @pytest.mark.parametrize("given", _CASES)
    def test_the_restated_rule_agrees_with_the_analyzers(self, given):
        # Restated, not imported, `transparency` being a module this one does
        # not depend on — so held to agreeing here, as the PMID rule is.
        from bmlib.transparency.analyzer import _caller_doi

        try:
            expected = _caller_doi(given)
        except TypeError:
            with pytest.raises(FullTextError):
                _normalise_doi(given)
        else:
            assert _normalise_doi(given) == expected

    def test_a_str_subclass_is_stripped_as_text(self):
        assert _normalise_doi(_DoiWithItsOwnStrip(" 10.1/x ")) == "10.1/x"

    @pytest.mark.parametrize("doi", ["", "   ", "\n"])
    def test_a_blank_doi_alone_is_no_identifier(self, doi):
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with http, pytest.raises(FullTextError, match="No identifiers provided"):
            service.fetch_fulltext(doi=doi)
        assert urls == []

    def test_a_blank_doi_beside_a_pmid_leaves_the_pmid_to_search_and_link(self):
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with http:
            result = service.fetch_fulltext(doi="  ", pmid="33301246")
        assert any("query=EXT_ID:33301246%20AND%20SRC:MED" in u for u in urls), urls
        assert not any("unpaywall" in u for u in urls), urls
        assert result.source == "pubmed"
        assert result.web_url == "https://pubmed.ncbi.nlm.nih.gov/33301246/"

    @pytest.mark.parametrize("doi", [" 10.1/x", "10.1/x\n", "\t10.1/x "])
    def test_a_padded_doi_is_sent_stripped_everywhere(self, doi):
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with http:
            result = service.fetch_fulltext(doi=doi)
        assert any("query=DOI:10.1%2Fx&" in u for u in urls), urls
        assert any(" ids=10.1/x " in u for u in urls), urls
        assert any(u.startswith("https://api.unpaywall.org/v2/10.1%2Fx?") for u in urls), urls
        assert not any("%20" in u or "%0A" in u or "%09" in u for u in urls), urls
        assert result.web_url == "https://doi.org/10.1/x"

    def test_a_doi_that_is_not_text_is_set_aside_and_the_pmid_still_searched(self, caplog):
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with http, caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"):
            result = service.fetch_fulltext(doi=b"10.1/x", pmid="33301246")  # type: ignore[arg-type]
        assert not any("unpaywall" in u or "DOI:" in u for u in urls), urls
        assert result.web_url == "https://pubmed.ncbi.nlm.nih.gov/33301246/"
        refusals = [r for r in caplog.records if "continuing without it" in r.getMessage()]
        assert [(r.levelno, r.getMessage()) for r in refusals] == [
            (
                logging.WARNING,
                "Not a usable DOI: b'10.1/x' is not text; "
                "continuing without it (also given: pmid='33301246')",
            )
        ]

    def test_a_doi_that_is_not_text_alone_is_an_exhausted_chain_not_an_empty_call(self, caplog):
        # It was given, as a refused PMID was, so it is no empty call.
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with (
            http,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
            pytest.raises(FullTextError) as raised,
        ):
            service.fetch_fulltext(doi=10)  # type: ignore[arg-type]
        assert str(raised.value) == (
            "Nothing retrieved and no DOI or PMID to fall back on — "
            "1 attempt failed (FullTextError)"
        )
        assert urls == []
        refusals = [r.getMessage() for r in caplog.records if "continuing" in r.getMessage()]
        assert refusals == [
            "Not a usable DOI: 10 is not text; continuing without it (no other identifier given)"
        ]

    def test_a_refused_doi_and_a_refused_pmid_are_both_counted(self, caplog):
        urls: list[str] = []
        service, http = self._service_answering(urls)
        with (
            http,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
            pytest.raises(FullTextError) as raised,
        ):
            service.fetch_fulltext(doi=10, pmid="1 OR 2", pmc_id="x")  # type: ignore[arg-type]
        assert str(raised.value) == (
            "Nothing retrieved and no DOI or PMID to fall back on — "
            "3 attempts failed (FullTextError)"
        )
        assert urls == []
        # Each line names what is left, which is neither refused value.
        assert [r.getMessage() for r in caplog.records if "continuing" in r.getMessage()] == [
            "Not a usable PMID: '1 OR 2' is not ASCII digits, or is all zeros; "
            "continuing without it (also given: pmc_id='x')",
            "Not a usable DOI: 10 is not text; continuing without it (also given: pmc_id='x')",
        ]

    def test_a_refused_doi_is_reported_on_a_cache_hit(self, tmp_path, caplog):
        cache = FullTextCache(cache_dir=tmp_path)
        cache.save_html("<h1>Cached</h1>", _sanitize_identifier("10.1/x"))
        service = FullTextService(email="test@example.com", cache=cache)
        with (
            patch.object(service, "_http_get") as http,
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
        ):
            result = service.fetch_fulltext(doi=10, identifier="10.1/x")  # type: ignore[arg-type]
        assert result.source == "cached"
        http.assert_not_called()
        assert [r.getMessage() for r in caplog.records] == [
            "Not a usable DOI: 10 is not text; "
            "continuing without it (also given: identifier='10.1/x')"
        ]


class TestAValueFakingItsClassIsNotText:
    """Issue #500: :func:`isinstance` trusts ``__class__``, so it is not asked.

    A ``Mock(spec=str)`` or a transparent proxy round a string passed the
    type test of every caller identifier and escaped ``fetch_fulltext`` as a
    ``TypeError`` — from the unbound ``str.strip`` for a DOI, a PMID and a
    cache key, and from the regex for a PMC ID — where only a
    :class:`FullTextError` may. Each is now refused as any non-text value is,
    and the chain goes on with the other identifiers.
    """

    @pytest.mark.parametrize("name", ["doi", "pmid", "pmc_id", "identifier"])
    def test_the_chain_goes_on_without_it(self, name):
        urls: list[str] = []
        service, http = TestTheCallersPmidIsCanonicalOrRefused._service_answering(urls)
        other = {"pmid": "33301246"} if name != "pmid" else {"doi": "10.1/x"}
        with http:
            result = service.fetch_fulltext(**other, **{name: Mock(spec=str)})
        assert result.web_url in (
            "https://pubmed.ncbi.nlm.nih.gov/33301246/",
            "https://doi.org/10.1/x",
        )
        assert not any("Mock" in u for u in urls), urls

    def test_a_str_subclass_is_still_text(self):
        assert _is_text(_DoiWithItsOwnStrip("x"))
        assert not _is_text(Mock(spec=str))


class TestABlankCacheKeyIsNoCacheKey:
    """Issue #485, option 1 (the maintainer's choice, 2026-10-17).

    A whitespace-only ``identifier`` was truthy, so it became a real cache key
    shared by every call spelling it the same way: a batch passing
    ``identifier=row.doi`` handed each blank-DOI row whatever article the
    first one cached, as ``source="cached"``, with no lookup and nothing
    above INFO. A blank key is now no key, silently, by the DOI's and the
    PMID's rule; a padded key stays the caller's own; a key that is not usable
    text is set aside with a WARNING and the article is still retrieved,
    uncached.
    """

    XML = (FIXTURES / "sample_article.xml").read_bytes()

    def _service(self, tmp_path) -> tuple[FullTextService, FullTextCache, MagicMock]:
        cache = FullTextCache(cache_dir=tmp_path)
        service = FullTextService(email="test@example.com", cache=cache)
        response = MagicMock(status_code=200, content=self.XML)
        return service, cache, patch.object(service, "_http_get", return_value=response)

    @pytest.mark.parametrize("identifier", ["", "  ", "\n\t", "\u00a0"])
    def test_a_blank_key_reads_no_entry(self, tmp_path, caplog, identifier):
        service, cache, http = self._service(tmp_path)
        cache.save_html("<h1>Another article</h1>", _sanitize_identifier(identifier))
        with http as get, caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"):
            result = service.fetch_fulltext(pmc_id="PMC222", identifier=identifier)
        assert result.source == "europepmc"
        assert "Another article" not in (result.html or "")
        get.assert_called()
        # Silently, as a blank DOI is: a batch passing `identifier=row.doi`
        # meets a blank one on every row whose record carries no DOI.
        assert caplog.records == []

    @pytest.mark.parametrize("identifier", ["  ", "\n"])
    def test_a_blank_key_writes_no_entry(self, tmp_path, identifier):
        service, _, http = self._service(tmp_path)
        with http:
            result = service.fetch_fulltext(pmc_id="PMC111", identifier=identifier)
        assert result.source == "europepmc"
        assert [p for p in tmp_path.rglob("*") if p.is_file()] == []

    def test_two_blank_keys_do_not_share_an_article(self, tmp_path):
        # The issue's own reproduction: the second call used to come back
        # `cached` with the first article's text and no lookup.
        service, _, http = self._service(tmp_path)
        with http as get:
            service.fetch_fulltext(pmc_id="PMC111", identifier="  ")
            calls = get.call_count
            second = service.fetch_fulltext(pmc_id="PMC222", identifier="  ")
        assert second.source == "europepmc"
        assert get.call_count > calls

    def test_a_padded_key_stays_the_callers_own(self, tmp_path):
        service, cache, http = self._service(tmp_path)
        cache.save_html("<h1>Padded</h1>", _sanitize_identifier(" 10.1/x "))
        with http as get:
            result = service.fetch_fulltext(pmc_id="PMC1", identifier=" 10.1/x ")
        assert result.source == "cached"
        assert result.html == "<h1>Padded</h1>"
        get.assert_not_called()

    @pytest.mark.parametrize(
        ("identifier", "why"),
        [
            (b"10.1/x", "b'10.1/x' is not text"),
            (10, "10 is not text"),
            (["10.1/x"], "['10.1/x'] is not text"),
            # Empty but not text: refused as a DOI is, where the truthiness
            # test this replaced made it silently no key.
            (0, "0 is not text"),
            (b"", "b'' is not text"),
            ("10.1/\ud800", "'10.1/\\ud800' is not encodable as UTF-8"),
        ],
    )
    def test_an_unusable_key_is_set_aside_with_a_warning(self, tmp_path, caplog, identifier, why):
        service, _, http = self._service(tmp_path)
        with http, caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"):
            result = service.fetch_fulltext(pmc_id="PMC1", identifier=identifier)
        assert result.source == "europepmc"
        assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                logging.WARNING,
                f"Not a usable cache identifier: {why}; "
                "continuing without the cache (also given: pmc_id='PMC1')",
            )
        ]

    def test_the_warning_names_what_else_the_call_goes_on_with(self, tmp_path, caplog):
        # The normalised DOI and PMID, as the refusals' line names them: the
        # line is how a batch learns which row to correct.
        service, _, http = self._service(tmp_path)
        with http, caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"):
            service.fetch_fulltext(
                pmc_id="PMC1",
                doi=" 10.1/x ",
                pmid="0123",
                identifier=10,  # type: ignore[arg-type]
            )
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                logging.WARNING,
                "Not a usable cache identifier: 10 is not text; continuing without the "
                "cache (also given: pmc_id='PMC1', doi='10.1/x', pmid='123')",
            )
        ]

    @pytest.mark.parametrize(
        ("identifier", "also_given", "key_warning"),
        [
            ("  ", "pmc_id='PMC1'", []),
            (
                10,
                "pmc_id='PMC1'",
                [
                    "Not a usable cache identifier: 10 is not text; "
                    "continuing without the cache (also given: pmc_id='PMC1')"
                ],
            ),
            (" 10.1/x ", "identifier=' 10.1/x ', pmc_id='PMC1'", []),
        ],
    )
    def test_a_refusal_names_the_key_only_where_it_is_used(
        self, tmp_path, caplog, identifier, also_given, key_warning
    ):
        # PR #499's review: the refusal's line used to name a blank or an
        # unusable key as given, beside a line setting the same key aside.
        service, _, http = self._service(tmp_path)
        with http, caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"):
            service.fetch_fulltext(pmc_id="PMC1", pmid="abc", identifier=identifier)
        assert [r.getMessage() for r in caplog.records] == [
            "Not a usable PMID: 'abc' is not ASCII digits, or is all zeros; "
            f"continuing without it (also given: {also_given})",
            *key_warning,
        ]

    def test_an_unusable_key_alone_is_no_identifier(self, caplog):
        # An unusable key cannot be looked up, so it does not make a call
        # retrievable: the call raises as if no identifier were given, where
        # on `main` it raised `TypeError`.
        service = FullTextService(email="test@example.com")
        with (
            caplog.at_level(logging.WARNING, logger="bmlib.fulltext.service"),
            pytest.raises(FullTextError, match="No identifiers provided"),
        ):
            service.fetch_fulltext(identifier=10)  # type: ignore[arg-type]
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                logging.WARNING,
                "Not a usable cache identifier: 10 is not text; "
                "continuing without the cache (no other identifier given)",
            )
        ]

    def test_a_str_subclass_is_hashed_as_its_text(self):
        # PR #499's review: the digest called the bound `encode`, so a
        # subclass's own could raise out of the call or give every identifier
        # one digest, two keys then sharing an entry.
        class Raising(str):
            def encode(self, *args, **kwargs):  # type: ignore[override]
                raise TypeError("boom")

        class Constant(str):
            def encode(self, *args, **kwargs):  # type: ignore[override]
                return b"same"

        assert _sanitize_identifier(Raising("10.1/a")) == _sanitize_identifier("10.1/a")
        assert _sanitize_identifier(Constant("10.1/a")) == _sanitize_identifier("10.1/a")
        assert _sanitize_identifier(Constant("10.1/a")) != _sanitize_identifier(Constant("10.1:a"))


class TestAPmidSearchIsWithinMedline:
    """A PMID-only Europe PMC search is ``EXT_ID:{pmid} AND SRC:MED`` (issue #474).

    Four sources other than MEDLINE number records with bare digits, and in
    nine probed collisions the other source's record came first, which with
    ``pageSize=1`` is the only hit read: a record with no ``pmcid``.
    """

    @staticmethod
    def _searched_query(**ids: str) -> str:
        service = FullTextService(email="test@example.com")
        resp = MagicMock(status_code=200)
        resp.content = json.dumps({"resultList": {"result": []}}).encode()
        with patch.object(service, "_http_get", return_value=resp) as mock_get:
            service._resolve_pmc_id_and_pdf_url(failures=_TierFailures.unreported(), **ids)
        url = mock_get.call_args.args[0]
        return url.split("query=", 1)[1].split("&", 1)[0]

    def test_a_pmid_is_searched_within_medline(self):
        assert self._searched_query(pmid="879929") == "EXT_ID:879929%20AND%20SRC:MED"

    def test_a_doi_is_searched_as_it_was(self):
        assert self._searched_query(doi="10.1/x", pmid="879929") == "DOI:10.1%2Fx"

    def test_the_restated_rule_agrees_with_the_analyzers(self):
        # Restated rather than imported, `transparency` being a module this
        # one does not depend on — so the two are held to agreeing here, as
        # `TestTheRestatedBugTypesMatchTheOtherModules` holds `_BUG_TYPES`
        # (PR #477's review). The PMID half only: the DOI halves deliberately
        # differ, the analyzer quoting the DOI and this module not.
        from urllib.parse import unquote

        from bmlib.transparency.analyzer import _europepmc_lookup_query

        assert unquote(self._searched_query(pmid="879929")) == _europepmc_lookup_query(
            "879929", None
        )


class TestJsonBodiesAreReadAsSerdeJsonReadsThem:
    """The search, the ID Converter and Unpaywall refuse what Rust refuses (#753).

    Each body is the shape the decode expects, made unreadable to
    ``serde_json`` only by what httpx's ``json()`` accepted: read the old way,
    each was an answer in Python and a fault in Rust.
    """

    BODIES = [
        pytest.param(b'\xef\xbb\xbf{"resultList": {"result": []}, "records": []}', id="bom"),
        pytest.param(
            b'{"x": "\\ud800", "resultList": {"result": []}, "records": []}', id="surrogate"
        ),
        pytest.param(b'{"x": NaN, "resultList": {"result": []}, "records": []}', id="nan"),
        pytest.param(b'{"x": 1e999, "resultList": {"result": []}, "records": []}', id="overflow"),
        pytest.param(
            b'{"x": ' + b"[" * 200 + b"]" * 200 + b', "resultList": {"result": []}, "records": []}',
            id="deep",
        ),
        pytest.param(  # past the interpreter's stack, not only serde_json's limit (#758)
            b'{"x": '
            + b"[" * 100_000
            + b"]" * 100_000
            + b', "resultList": {"result": []}, "records": []}',
            id="past-the-stack",
        ),
    ]

    @staticmethod
    def _service(body: bytes) -> tuple[FullTextService, MagicMock]:
        service = FullTextService(email="test@example.com")
        return service, MagicMock(status_code=200, content=body)

    @pytest.mark.parametrize("body", BODIES)
    def test_the_search(self, body):
        service, resp = self._service(body)
        with patch.object(service, "_http_get", return_value=resp):
            with pytest.raises(json.JSONDecodeError):
                service._resolve_pmc_id_and_pdf_url(
                    doi="10.1/x", failures=_TierFailures.unreported()
                )

    @pytest.mark.parametrize("body", BODIES)
    def test_the_id_converter(self, body):
        service, resp = self._service(body)
        failures = _TierFailures.unreported()
        with patch.object(service, "_http_get", return_value=resp):
            assert service._resolve_pmc_id_via_idconv(pmid="99", failures=failures) is None
        assert failures.faults == ["JSONDecodeError"]  # Rust's fault name for the same body

    @pytest.mark.parametrize("body", BODIES)
    def test_unpaywall(self, body):
        service, resp = self._service(body)
        with patch.object(service, "_http_get", return_value=resp):
            with pytest.raises(json.JSONDecodeError):
                service._fetch_unpaywall("10.1/x")

    @pytest.mark.parametrize("body", BODIES)
    def test_a_chain_faults_at_all_three(self, body):
        # As Rust's `the_three_json_bodies_are_refused_as_python_refuses_them`.
        service, resp = self._service(body)
        with patch.object(service, "_http_get", return_value=resp) as get:
            result = service.fetch_fulltext(doi="10.1/x")
        assert result.source == "doi"
        assert get.call_count == 3
        assert result.tier_faults == ["JSONDecodeError"] * 3

    def test_a_body_that_is_not_utf8_has_one_name_in_both(self):
        # As the same Rust test's `not_utf8`: one fault name in both languages.
        body = b'{"x": "\xff", "resultList": {"result": []}, "records": []}'
        service, resp = self._service(body)
        with patch.object(service, "_http_get", return_value=resp):
            result = service.fetch_fulltext(doi="10.1/x")
        assert result.source == "doi"
        assert result.tier_faults == ["UnicodeDecodeError"] * 3

    def test_a_readable_body_is_still_read(self):
        # The control: the same shape, readable, is an absence at each decode.
        body = '{"x": "é", "resultList": {"result": []}, "records": []}'.encode()
        service, resp = self._service(body)
        failures = _TierFailures.unreported()
        with patch.object(service, "_http_get", return_value=resp):
            assert service._resolve_pmc_id_and_pdf_url(doi="10.1/x", failures=failures) == (
                None,
                None,
                None,
            )
            assert service._resolve_pmc_id_via_idconv(pmid="99", failures=failures) is None
            with pytest.raises(FullTextUnavailableError):
                service._fetch_unpaywall("10.1/x")
        assert failures.faults == []


class TestAJatsBodyExpatRefusesIsAParseFault:
    """The twin of Rust's ``a_jats_body_expat_refuses_is_a_parse_fault`` (#762).

    A JATS body is read in expat's six encodings alone: one refused by its bytes or by its
    declared name is a ``SAXParseException`` at its tier, and the chain goes on.
    """

    ARTICLE = (
        "<article><front><article-meta><title-group><article-title>An article with a body"
        "</article-title></title-group></article-meta></front><body><sec><title>Introduction"
        "</title><p>Café prose here.</p></sec></body></article>"
    )
    EMPTY = b'{"resultList": {"result": []}, "records": []}'

    def _chain(self, jats: bytes):
        service = FullTextService(email="test@example.com")
        sources = [FullTextSourceEntry(url="https://pub/x.xml", format="xml", source="publisher")]

        def answer(url, *args, **kwargs):
            body = jats if url == "https://pub/x.xml" else self.EMPTY
            return MagicMock(status_code=200, content=body)

        with patch.object(service, "_http_get", side_effect=answer):
            return service.fetch_fulltext(fulltext_sources=sources, doi="10.1/x")

    @pytest.mark.parametrize(
        "declaration",
        ["", '<?xml version="1.0" encoding="windows-1252"?>'],
        ids=["undeclared", "a-python-codec"],
    )
    def test_a_refused_body_is_a_parse_fault(self, declaration):
        result = self._chain((declaration + self.ARTICLE).encode("latin-1"))
        assert result.source == "doi"
        assert result.tier_faults == ["SAXParseException"]

    def test_the_same_bytes_declared_iso_8859_1_are_the_article(self):
        declaration = '<?xml version="1.0" encoding="ISO-8859-1"?>'
        result = self._chain((declaration + self.ARTICLE).encode("latin-1"))
        assert result.source == "publisher"
        assert result.tier_faults == []
        assert "Café prose here." in result.html
