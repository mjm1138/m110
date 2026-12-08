"""Merge or Rename Capture Target (#241) — the way out of a mis-filed capture.

One dialog for both shapes: type a new name and it is a **rename**; pick (or
type) an existing capture target and it is a **merge**. Strictly
preview-then-confirm: `targets.plan` (read-only) runs on a worker behind modal
progress with Cancel, the dialog lists every change, and only the action button
writes (`targets.apply`, on a worker too). Editing the name withdraws the
preview, so what is applied is always what was shown.
"""
from __future__ import annotations

import html
import threading

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QVBoxLayout,
)

from m110 import roundtrip, targets
from m110.ui.widgets import ProgressDialog, drain_worker


class _PlanWorker(QThread):
    done = Signal(object)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, source, typed, cancel_event, parent=None):
        super().__init__(parent)
        self._source, self._typed = source, typed
        self._cancel = cancel_event

    def run(self):
        try:
            self.done.emit(targets.plan(self._source, self._typed,
                                        should_cancel=self._cancel.is_set))
        except targets.Cancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _ApplyWorker(QThread):
    progress = Signal(int, int)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, plan, cancel_event, parent=None):
        super().__init__(parent)
        self._plan = plan
        self._cancel = cancel_event

    def run(self):
        try:
            self.done.emit(targets.apply(self._plan, progress=self.progress.emit,
                                         should_cancel=self._cancel.is_set))
        except (targets.Refused, roundtrip.StackInProgress) as exc:
            self.failed.emit(str(exc))       # already a sentence for the user
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


def describe(p) -> str:
    """The dialog's preview text for a `TargetPlan` (HTML)."""
    if p.refusals:
        return ("<b>Can't do this right now:</b><ul>"
                + "".join(f"<li>{html.escape(r)}</li>" for r in p.refusals)
                + "</ul>Nothing was changed.")
    verb = "Renaming" if p.kind == "rename" else "Merging"
    head = (f"{verb} <b>{html.escape(p.source)}</b> "
            + ("to" if p.kind == "rename" else "into")
            + f" <b>{html.escape(p.dest)}</b> will:")
    items = "".join(f"<li>{html.escape(line)}</li>" for line in targets.describe(p))
    warn = "".join(f"<p>⚠ {html.escape(w)}</p>" for w in p.warnings)
    return f"{head}<ul>{items}</ul>{warn}Then M110 syncs."


def describe_result(res: dict) -> str:
    """One paragraph after an apply (plain text)."""
    if res.get("cancelled"):
        return ("Stopped part-way: some files are in each folder, none lost. "
                "Merge again to finish.")
    if res["kind"] == "rename":
        out = f"Renamed {res['source']} to {res['dest']}."
    else:
        out = f"Merged {res['source']} into {res['dest']}: {res['moved']} file(s) moved"
        if res.get("kept_both"):
            out += f" ({res['kept_both']} kept beside a same-named file)"
        out += "."
        if res.get("leftover"):
            out += (f" Some items stayed in Images/{res['source']}/ because they "
                    "couldn't be moved: " + ", ".join(res["leftover"][:5]) + ".")
    if res.get("journals"):
        out += f" Folded {res['journals']} journal(s)."
    return out


class TargetDialog(QDialog):
    changed = Signal(str)   # destination target

    def __init__(self, source: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Merge or Rename — {source}")
        self.resize(640, 420)
        self._source = source
        self._plan = None
        self._worker = None
        self._progress = None
        self._cancel_event = None

        lay = QVBoxLayout(self)
        intro = QLabel(
            f"Give <b>{html.escape(source)}</b> a new name, or choose another "
            "capture target to merge it into. Frames, stacks, finished work and "
            "the journal come along; M110 shows you every change before it makes it.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.RichText)
        lay.addWidget(intro)
        row = QHBoxLayout()
        row.addWidget(QLabel("New name:"))
        self._name = QComboBox()
        self._name.setEditable(True)
        self._name.setInsertPolicy(QComboBox.NoInsert)
        self._name.addItems([t for t in targets.capture_targets() if t != source])
        self._name.setEditText(targets.suggest_name(source) or "")
        self._name.editTextChanged.connect(self._on_edited)
        row.addWidget(self._name, 1)
        self._preview_btn = QPushButton("Preview")
        self._preview_btn.clicked.connect(self._plan_now)
        row.addWidget(self._preview_btn)
        lay.addLayout(row)
        self._alias = QCheckBox(f"File future imports named “{source}” here")
        self._alias.setChecked(True)
        lay.addWidget(self._alias)
        self._info = QLabel()
        self._info.setWordWrap(True)
        self._info.setTextFormat(Qt.RichText)
        self._info.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(self._info, 1)
        btns = QHBoxLayout()
        self._apply_btn = QPushButton("Rename")
        self._apply_btn.setEnabled(False)
        self._apply_btn.clicked.connect(self._do_apply)
        self._close_btn = QPushButton("Close")
        self._close_btn.clicked.connect(self.reject)
        btns.addStretch(1)
        btns.addWidget(self._close_btn)
        btns.addWidget(self._apply_btn)
        lay.addLayout(btns)
        self._on_edited(self._name.currentText())
        if self._name.currentText().strip():
            QTimer.singleShot(0, self, self._plan_now)   # never after the dialog is gone

    # ---- name → preview ----
    def _on_edited(self, text: str):
        """Any edit withdraws the preview: what is applied is what was shown."""
        self._plan = None
        self._apply_btn.setEnabled(False)
        self._preview_btn.setEnabled(bool(text.strip()))
        _dest, existing = targets.resolve_dest(self._source, text) if text.strip() \
            else (text, None)
        self._apply_btn.setText("Merge" if existing else "Rename")
        self._info.setText("Press Preview to see what would change."
                           if text.strip() else "")

    def _plan_now(self):
        typed = self._name.currentText()
        if not typed.strip() or self._worker is not None:
            return
        self._make_progress("Looking at the capture targets…", "Preview")
        self._worker = _PlanWorker(self._source, typed, self._cancel_event, self)
        self._worker.done.connect(self._on_plan_done)
        self._worker.cancelled.connect(self._on_plan_cancelled)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()
        self._progress.show()

    def _on_plan_done(self, p):
        self._finish()
        self._plan = p
        self._info.setText(describe(p))
        self._apply_btn.setText("Merge" if p.kind == "merge" else "Rename")
        self._apply_btn.setEnabled(p.ok)

    def _on_plan_cancelled(self):
        self._finish()
        self._info.setText("Cancelled — nothing was changed.")

    def _on_failed(self, msg):
        self._finish()
        self._info.setText(f"Preview failed: {html.escape(msg)}")

    # ---- apply (threaded, gated) ----
    def _do_apply(self):
        if self._plan is None or not self._plan.ok:
            return
        self._plan.add_alias = self._alias.isChecked()
        self._apply_btn.setEnabled(False)
        self._preview_btn.setEnabled(False)
        verb = "Merging" if self._plan.kind == "merge" else "Renaming"
        self._make_progress(f"{verb} {self._source}…", verb)
        self._worker = _ApplyWorker(self._plan, self._cancel_event, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.done.connect(self._on_apply_done)
        self._worker.failed.connect(self._on_apply_failed)
        self._worker.start()
        self._progress.show()

    def _on_progress(self, i, n):
        if self._progress is not None:
            self._progress.setMaximum(n)
            self._progress.setValue(i)

    def _on_apply_done(self, res: dict):
        self._finish()
        self._plan = None
        self._info.setText(html.escape(describe_result(res)))
        self.changed.emit(res["dest"])
        self._name.setEnabled(False)
        self._alias.setEnabled(False)
        self._preview_btn.setEnabled(False)

    def _on_apply_failed(self, msg):
        self._finish()
        self._preview_btn.setEnabled(True)
        self._plan = None
        QMessageBox.warning(self, "Couldn't finish", msg)
        self._info.setText("Press Preview to look again.")

    # ---- progress + worker lifecycle ----
    def _make_progress(self, label, title):
        self._cancel_event = threading.Event()
        pd = ProgressDialog(label, "Cancel", 0, 0, self)
        pd.setWindowTitle(title)
        pd.setWindowModality(Qt.WindowModal)
        pd.setMinimumDuration(0)
        pd.setAutoClose(False)
        pd.setAutoReset(False)
        pd.canceled.connect(self._cancel_event.set)
        self._progress = pd

    def _close_progress(self):
        if self._progress is not None:
            self._progress.close()
            self._progress.deleteLater()
            self._progress = None

    def _finish(self):
        drain_worker(self._worker)
        self._worker = None
        self._close_progress()

    def _stop(self):
        if self._cancel_event is not None:
            self._cancel_event.set()
        self._finish()

    def reject(self):
        self._stop()
        super().reject()

    def closeEvent(self, event):
        self._stop()
        super().closeEvent(event)


def open_target_dialog(parent, source: str, on_changed=None) -> None:
    """Preview, then confirm, merging or renaming one capture target — the one
    entry point for the Object menu and the Deep Sky right-click menu.
    `on_changed(dest)` runs after a successful apply (the caller syncs)."""
    dlg = TargetDialog(source, parent)
    if on_changed is not None:
        dlg.changed.connect(on_changed)
    dlg.exec()
    dlg.deleteLater()
