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

"""A shared folder of research papers that several apps read and write.

Identifiers, source kinds, installations and folder names; records; opening a library
(:func:`open_library`, or :func:`open_library_in` and :func:`find_library_in` for a folder
picked on a phone); reading it (``Library.scan``, :func:`find`, :func:`find_digest`,
:func:`group`, ``Library.read``); and writing it (``Library.save``, ``Library.record_use``,
``Library.release`` and the manual clear, ``Library.remove_file`` and
``Library.remove_folder``). Rust's ``bmlib::library`` is its twin, held to it by
``tests/fixtures/library_cases.json`` and the sample library under
``tests/fixtures/library/sample/``.
"""

from __future__ import annotations

from bmlib.library.constants import (
    CORRUPT_SUFFIX,
    DIGEST_PREFIX_HEX,
    EXPORT_RECORD_FORMAT,
    EXPORT_RECORD_VERSION,
    ICLOUD_PLACEHOLDER,
    IGNORED_NAMES,
    LIBRARY_FOLDER,
    LIBRARY_FORMAT,
    LIBRARY_VERSION,
    MARKER_FILE,
    MAX_AUTHOR_CHARS_IN_NAME,
    MAX_FOLDER_NAME_BYTES,
    MAX_LABEL_CHARS,
    MAX_NAME_SUFFIX,
    MAX_RECORD_PROBE_BYTES,
    MAX_TITLE_CHARS_IN_NAME,
    PAPERS_DIR,
    RECORD_FORMAT,
    RECORD_VERSION,
    RECORDS_DIR,
    RETRACTION_WATCH_DIR,
)
from bmlib.library.errors import (
    BadIdentifier,
    BadInstallation,
    BadName,
    DigestMismatch,
    FileClash,
    ForeignJats,
    Io,
    LibraryError,
    Missing,
    NewerLibrary,
    NewerRecord,
    NotALibrary,
    NotDownloaded,
    ReadOnly,
    Unreachable,
)
from bmlib.library.files import sha256_hex
from bmlib.library.ids import (
    Installation,
    PaperIds,
    PaperInfo,
    SourceKind,
    canonical_ids,
)
from bmlib.library.library import (
    Chosen,
    Library,
    find_library_in,
    open_library,
    open_library_in,
)
from bmlib.library.names import folder_name, folder_name_numbered
from bmlib.library.records import (
    FileEntry,
    Record,
    RecordProblem,
    parse_record,
    render_record,
)
from bmlib.library.retraction_watch import (
    ExportCopy,
    ExportListing,
    ExportProblem,
    ExportRead,
    ExportRecord,
    ExportRemoval,
    ExportStore,
    export_name,
    parse_export_name,
    parse_export_record,
    render_export_record,
)
from bmlib.library.scan import (
    FileRef,
    PaperFolder,
    Problem,
    Scan,
    find,
    find_digest,
    group,
)

__all__ = [
    "sha256_hex",
    "group",
    "find_digest",
    "find",
    "Scan",
    "Problem",
    "PaperFolder",
    "FileRef",
    "BadIdentifier",
    "BadInstallation",
    "BadName",
    "CORRUPT_SUFFIX",
    "Chosen",
    "DIGEST_PREFIX_HEX",
    "DigestMismatch",
    "FileClash",
    "ForeignJats",
    "ICLOUD_PLACEHOLDER",
    "IGNORED_NAMES",
    "FileEntry",
    "Installation",
    "Io",
    "LIBRARY_FOLDER",
    "LIBRARY_FORMAT",
    "LIBRARY_VERSION",
    "Library",
    "LibraryError",
    "MARKER_FILE",
    "MAX_AUTHOR_CHARS_IN_NAME",
    "MAX_FOLDER_NAME_BYTES",
    "MAX_LABEL_CHARS",
    "MAX_RECORD_PROBE_BYTES",
    "MAX_NAME_SUFFIX",
    "MAX_TITLE_CHARS_IN_NAME",
    "Missing",
    "NewerLibrary",
    "NewerRecord",
    "NotALibrary",
    "NotDownloaded",
    "PAPERS_DIR",
    "PaperIds",
    "PaperInfo",
    "RECORDS_DIR",
    "Record",
    "RecordProblem",
    "RECORD_FORMAT",
    "RECORD_VERSION",
    "ReadOnly",
    "SourceKind",
    "Unreachable",
    "canonical_ids",
    "folder_name",
    "folder_name_numbered",
    "find_library_in",
    "open_library",
    "open_library_in",
    "parse_record",
    "render_record",
    "EXPORT_RECORD_FORMAT",
    "EXPORT_RECORD_VERSION",
    "ExportCopy",
    "ExportListing",
    "ExportProblem",
    "ExportRead",
    "ExportRecord",
    "ExportRemoval",
    "ExportStore",
    "RETRACTION_WATCH_DIR",
    "export_name",
    "parse_export_name",
    "parse_export_record",
    "render_export_record",
]
