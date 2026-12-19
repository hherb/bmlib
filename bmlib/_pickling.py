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

``BaseException.__reduce__`` rebuilds an error by calling its class with
``args``, which holds only the message, so a class whose ``__init__`` takes its
fields cannot be rebuilt, and a process pool that pickles what a worker raised
dies with a ``TypeError`` in place of the error. A class sets
``__reduce__ = reduce_by_state``: the copy is made without ``__init__``, from the
original's ``args`` and attributes (its fields, and any notes).
"""

from __future__ import annotations

from typing import Any


def rebuild(cls: type[BaseException], args: tuple[Any, ...], state: dict[str, Any]) -> Any:
    """Make an instance of *cls* holding *args* and *state*, without calling ``__init__``."""
    exc = cls.__new__(cls)
    exc.args = args
    exc.__dict__.update(state)
    return exc


def reduce_by_state(self: BaseException) -> tuple[Any, ...]:
    """``__reduce__`` for an exception: rebuilt by :func:`rebuild` from ``args`` and attributes."""
    return rebuild, (type(self), self.args, dict(vars(self)))
