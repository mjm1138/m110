"""The app's Undo stack (Edit › Undo / Redo).

Two kinds of change join it in Phase 7 (UI_ROADMAP → open decision "Undo scope"):
**Remove from Library** and **Pin / Deprioritize** overrides — the edits a user
makes with one click from a context menu and could otherwise only reverse by
remembering what was there. Each command snapshots the state it replaces and calls
the same engine writer in both directions (`catalog.remove_library_entry` /
`add_library_entry`, `pins.set_state`); nothing new writes to the store.

Pages don't hold the stack. They call `run(command)`: with a stack installed (the
main window installs one) the command is pushed — which performs it — otherwise it
simply runs, so a page built standalone in a test behaves as before.
"""
from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QTimer
from PySide6.QtGui import QUndoCommand, QUndoStack

from m110 import catalog, tomlstr

_log = logging.getLogger("m110")
_STACK: QUndoStack | None = None

# A store file that can't be read refuses the write (R-X-5). The command then
# marks itself obsolete — `QUndoStack` drops an obsolete command after redo/undo
# instead of recording a change that never happened — and the user is told why.
_REFUSED = (catalog.LibraryParseError, tomlstr.StoreFileUnreadable)


def _refused(cmd: QUndoCommand, exc: Exception) -> None:
    cmd.setObsolete(True)
    _log.warning("%s refused: %s", cmd.text(), exc)
    from m110.ui import error_report
    path = error_report.store_file_path(exc)
    QTimer.singleShot(0, lambda: tell_refused(str(exc), path))   # never a modal mid-push


def tell_refused(message: str, path=None) -> None:
    from m110.ui import error_report
    error_report.show_store_error(message, path, title="Couldn't save the change")


def install(stack: QUndoStack | None) -> None:
    global _STACK
    _STACK = stack


def stack() -> QUndoStack | None:
    return _STACK


def run(cmd: QUndoCommand) -> None:
    """Perform `cmd`, recording it for Undo when a stack is installed."""
    if _STACK is not None:
        _STACK.push(cmd)          # push() calls redo()
    else:
        cmd.redo()


def _noop() -> None:
    pass


class SetPinCommand(QUndoCommand):
    """Pin / deprioritize / clear an object's priority override."""

    _LABELS = {"pin": "Pin as Priority", "deprioritize": "Deprioritize",
               None: "Clear Priority Override"}

    def __init__(self, slug: str, state: str | None,
                 on_change: Callable[[], None] = _noop):
        from m110 import pins
        self._slug, self._new = slug, state
        self._old = pins.get_state(slug)
        self._on_change = on_change
        label = self._LABELS.get(state, "Priority Override")
        if state is None and self._old is not None:
            label = {"pin": "Unpin", "deprioritize": "Un-deprioritize"}[self._old]
        super().__init__(label)

    def redo(self):
        from m110 import pins
        try:
            pins.set_state(self._slug, self._new)
        except _REFUSED as exc:
            _refused(self, exc)
            return
        self._on_change()

    def undo(self):
        from m110 import pins
        try:
            pins.set_state(self._slug, self._old)
        except _REFUSED as exc:
            _refused(self, exc)
            return
        self._on_change()


class RemoveFromLibraryCommand(QUndoCommand):
    """Drop an (uncaptured) object from `library.toml`; Undo puts the same entry
    back. The journal under `Objects/` is never touched either way."""

    def __init__(self, slug: str, on_change: Callable[[], None] = _noop):
        self._slug = slug
        # Display only (the label); redo re-reads strictly and refuses.
        self._entry = dict(catalog.library_or_empty().get(slug, {}))
        self._on_change = on_change
        super().__init__(f"Remove {self._entry.get('id') or slug} from Library")

    def redo(self):
        try:
            catalog.remove_library_entry(self._slug)
        except _REFUSED as exc:
            _refused(self, exc)
            return
        self._on_change()

    def undo(self):
        try:
            if self._entry and self._slug not in catalog.load_library():
                catalog.add_library_entry(self._slug, self._entry)
        except _REFUSED as exc:
            _refused(self, exc)
            return
        self._on_change()
