"""Undo / redo: a stack of snapshots of whatever a tab is editing."""
from __future__ import annotations

import copy
import pickle

LIMIT = 50


class History:
    """Snapshots are deep copies. `record()` stores one only if something changed."""

    def __init__(self, limit: int = LIMIT):
        self.limit = limit
        self._undo: list = []
        self._redo: list = []
        self._last_key: bytes | None = None

    @staticmethod
    def _key(state) -> bytes:
        try:
            return pickle.dumps(state)
        except Exception:
            return repr(state).encode()

    def reset(self, state) -> None:
        self._undo = [copy.deepcopy(state)]
        self._redo = []
        self._last_key = self._key(state)

    def record(self, state) -> bool:
        key = self._key(state)
        if key == self._last_key:
            return False
        self._undo.append(copy.deepcopy(state))
        if len(self._undo) > self.limit + 1:
            del self._undo[0]
        self._redo.clear()
        self._last_key = key
        return True

    def can_undo(self) -> bool:
        return len(self._undo) > 1

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self):
        if not self.can_undo():
            return None
        self._redo.append(self._undo.pop())
        state = self._undo[-1]
        self._last_key = self._key(state)
        return copy.deepcopy(state)

    def redo(self):
        if not self._redo:
            return None
        state = self._redo.pop()
        self._undo.append(state)
        self._last_key = self._key(state)
        return copy.deepcopy(state)
