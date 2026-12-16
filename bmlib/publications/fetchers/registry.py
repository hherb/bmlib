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

"""Source fetcher registry.

Fetchers are registered by source name and lazily discovered on first access.
New fetchers can be registered at runtime via :func:`register_source`.

All registered fetchers share a uniform calling convention::

    fetcher(client, target_date, *, on_record, on_progress=None, **config)

Where ``on_record`` receives :class:`~bmlib.publications.models.FetchedRecord`
instances and ``**config`` carries source-specific parameters (api_key, email, etc.).
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

from bmlib.publications.models import SourceDescriptor, SourceParam

# Registry: source name -> (descriptor, fetcher_func)
_REGISTRY: dict[str, tuple[SourceDescriptor, Callable[..., Any]]] = {}

# Tracks whether the built-in fetchers have been registered. A dedicated flag
# (rather than testing ``_REGISTRY`` truthiness) is required so that a custom
# fetcher registered via :func:`register_source` before any lookup does not
# make ``_ensure_builtins`` believe the built-ins are already present.
_builtins_registered: bool = False


def _put(descriptor: SourceDescriptor, fetcher: Callable[..., Any]) -> None:
    """Write an entry to the registry without triggering lazy registration.

    Used by :func:`_register_builtins`, which runs *inside* the lazy-load
    path and would recurse if it went through :func:`register_source`.
    """
    _REGISTRY[descriptor.name] = (descriptor, fetcher)


_RESUME_KEYWORDS = ("completed_parts", "on_part_finished", "on_part_skipped")


def _check_accepts_resume_keywords(name: str, fetcher: Callable[..., Any]) -> None:
    """Refuse a ``resumable=True`` registration its fetcher cannot honour.

    ``sync()`` reads the *descriptor* to decide whether to pass the per-part
    resume keywords, so a descriptor that declares more than its fetcher
    accepts raises ``TypeError`` inside the per-day handler — which records
    that day ``failed``, on every day of the range, on every later run. Loud,
    but once per day rather than once per mistake, and at a place that names
    the day instead of the registration.

    A ``**kwargs`` parameter satisfies the check, since that is how the
    built-in fetchers absorb per-source configuration.

    Args:
        name: The source name, for the message.
        fetcher: The callable being registered.

    Raises:
        ValueError: The fetcher accepts none of the resume keywords by name
            and has no ``**kwargs`` to absorb them.
    """
    try:
        parameters = inspect.signature(fetcher).parameters
    except (TypeError, ValueError):
        # A builtin or a C callable has no introspectable signature. Nothing
        # can be checked, and refusing on that alone would reject a valid
        # fetcher, so this falls through to the per-day TypeError as before.
        return
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        return
    missing = [kw for kw in _RESUME_KEYWORDS if kw not in parameters]
    if missing:
        raise ValueError(
            f"source {name!r} declares resumable=True but its fetcher accepts neither"
            f" **kwargs nor {', '.join(missing)}; sync() passes"
            f" {', '.join(_RESUME_KEYWORDS)} to a resumable source, so every day of"
            " this source would fail"
        )


def register_source(
    descriptor: SourceDescriptor,
    fetcher: Callable[..., Any],
) -> None:
    """Register a fetcher function under a source name.

    Built-ins are registered first, so registering under a built-in name
    overrides it. Without this the override would be silently reverted the
    first time a lookup triggered lazy built-in registration.
    """
    _ensure_builtins()
    if descriptor.resumable:
        _check_accepts_resume_keywords(descriptor.name, fetcher)
    # Checked again although construction checked it: the dataclass is
    # mutable, and a value changed since then reaches day selection (#325).
    descriptor.check_settle_days()
    _put(descriptor, fetcher)


def list_sources() -> list[SourceDescriptor]:
    """Return descriptors for all registered sources."""
    _ensure_builtins()
    return [desc for desc, _ in _REGISTRY.values()]


def get_source(name: str) -> tuple[SourceDescriptor, Callable[..., Any]]:
    """Return the (descriptor, fetcher) tuple for a source.

    Raises :class:`ValueError` if the source is not registered.
    """
    _ensure_builtins()
    entry = _REGISTRY.get(name)
    if entry is None:
        raise ValueError(f"Unknown source {name!r}. Available: {sorted(_REGISTRY.keys())}")
    return entry


def get_fetcher(name: str) -> Callable[..., Any]:
    """Return the fetcher callable for a source."""
    _, fetcher = get_source(name)
    return fetcher


def source_names() -> list[str]:
    """Return names of all registered sources."""
    _ensure_builtins()
    return list(_REGISTRY.keys())


# ---------------------------------------------------------------------------
# Lazy built-in registration
# ---------------------------------------------------------------------------


def _ensure_builtins() -> None:
    """Lazily register built-in fetchers on first access.

    The flag is set only after registration succeeds: a failure part-way
    through must not be latched, or every later lookup would silently resolve
    without the built-ins. Registration is idempotent, so a retry after a
    transient failure simply re-registers.
    """
    global _builtins_registered
    if _builtins_registered:
        return
    _register_builtins()
    _builtins_registered = True


def _biorxiv_fetcher(server: str, endpoint: str) -> Callable[..., Any]:
    """One bioRxiv/medRxiv server through one endpoint, in the registry's calling convention."""
    from bmlib.publications.fetchers.biorxiv import fetch_biorxiv

    def fetcher(
        client: Any,
        target_date: Any,
        *,
        on_record: Callable[..., Any],
        on_progress: Callable[..., Any] | None = None,
        **config: Any,
    ) -> Any:
        return fetch_biorxiv(
            client,
            target_date,
            on_record=on_record,
            on_progress=on_progress,
            server=server,
            api_key=config.get("api_key"),
            endpoint=endpoint,
        )

    return fetcher


def _register_builtins() -> None:
    """Register all built-in source fetchers."""
    from bmlib.publications.fetchers.biorxiv import BIORXIV_SETTLE_DAYS, DETAILS_SETTLE_DAYS
    from bmlib.publications.fetchers.europepmc import (
        EUROPEPMC_RECHECK_AGE_PERCENT,
        EUROPEPMC_SETTLE_DAYS,
        fetch_europepmc,
    )
    from bmlib.publications.fetchers.openalex import fetch_openalex
    from bmlib.publications.fetchers.pubmed import fetch_pubmed

    _put(
        SourceDescriptor(
            name="pubmed",
            display_name="PubMed",
            description="NCBI PubMed biomedical literature database",
            params=[
                SourceParam("api_key", "NCBI API key for higher rate limits", secret=True),
            ],
            resumable=True,
        ),
        fetch_pubmed,
    )

    # Four sources over one fetcher: each server through each endpoint. The
    # `*-details` sources are separate names, not a setting, because the day
    # ledger is keyed by name (see the biorxiv module docstring, #341).
    for server, display, description in (
        ("biorxiv", "bioRxiv", "Preprint server for biology"),
        ("medrxiv", "medRxiv", "Preprint server for health sciences"),
    ):
        _put(
            SourceDescriptor(
                name=server,
                display_name=display,
                description=description,
                params=[
                    SourceParam("api_key", "API key (reserved)", secret=True),
                ],
                settle_days=BIORXIV_SETTLE_DAYS,
            ),
            _biorxiv_fetcher(server, "pubs"),
        )
        _put(
            SourceDescriptor(
                name=f"{server}-details",
                display_name=f"{display} (all postings)",
                description=f"{description} (every version, by the day it was posted)",
                params=[
                    SourceParam("api_key", "API key (reserved)", secret=True),
                ],
                settle_days=DETAILS_SETTLE_DAYS,
            ),
            _biorxiv_fetcher(server, "details"),
        )

    _put(
        SourceDescriptor(
            name="openalex",
            display_name="OpenAlex",
            description="Open catalog of scholarly works, authors, and institutions",
            params=[
                SourceParam("email", "Contact email for polite API access", required=True),
                SourceParam("api_key", "OpenAlex API key for premium access", secret=True),
            ],
        ),
        fetch_openalex,
    )

    _put(
        SourceDescriptor(
            name="europepmc",
            display_name="Europe PMC",
            description="Europe PMC search (peer-reviewed and preprint records)",
            params=[
                SourceParam("query", "Europe PMC search, without a date clause", required=True),
                SourceParam("email", "Contact email sent to Europe PMC"),
            ],
            settle_days=EUROPEPMC_SETTLE_DAYS,
            opt_in=True,
            ledger_param="query",
            recheck_age_percent=EUROPEPMC_RECHECK_AGE_PERCENT,
        ),
        fetch_europepmc,
    )
