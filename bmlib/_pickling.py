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


"""Pickle an exception whose ``__init__`` takes more than its message (#913).

``BaseException.__reduce__`` rebuilds an error as ``cls(*args)`` and then
restores its ``__dict__``. For a class that passes ``super().__init__`` only a
message built from its fields, ``args`` holds that message alone: an
``__init__`` that needs its fields raises ``TypeError`` (a process pool that
pickles what a worker raised dies with it in place of the error), and one that
takes a single field rebuilds silently with another message. Such a class sets
``__reduce__ = reduce_by_state``: the copy is made without ``__init__``, given
the original's ``args``, and its attributes (fields and notes) are restored
after it exists, so an attribute that refers back to the error is pickled too.

Every pickle names :func:`rebuild` by its path: do not rename or move it.
"""

from __future__ import annotations

from typing import Any


def rebuild(cls: type[BaseException], args: tuple[Any, ...]) -> Any:
    """Make an instance of *cls* holding *args*, without calling ``__init__``."""
    exc = cls.__new__(cls)
    exc.args = args
    return exc


def reduce_by_state(self: BaseException) -> tuple[Any, ...]:
    """``__reduce__`` for an exception: :func:`rebuild`, then its attributes restored."""
    return rebuild, (type(self), self.args), dict(vars(self))
