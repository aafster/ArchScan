"""
core/worker.py
==============
QThread-воркер для запуска pipeline.
"""

from __future__ import annotations

import traceback
from typing import Callable

from PyQt6.QtCore import QThread, pyqtSignal


class ReconstructionWorker(QThread):
    progress    = pyqtSignal(int, str)
    stage_done  = pyqtSignal(str)
    finished    = pyqtSignal()
    error       = pyqtSignal(str)
    log_message = pyqtSignal(str)

    def __init__(self, pipeline, stages: list[str] | None = None, parent=None):
        super().__init__(parent)
        self._pipeline = pipeline
        self._stages = stages
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        self._pipeline.request_cancel()

    def run(self) -> None:
        try:
            self._execute()
        except Exception:
            self.error.emit(traceback.format_exc())

    def _execute(self) -> None:
        from core.pipeline import STAGE_ORDER

        stages = self._stages or STAGE_ORDER
        total = len(stages)

        for idx, stage in enumerate(stages):
            if self._cancelled:
                self.log_message.emit("⛔ Обработка отменена.")
                return

            base_pct = int(idx / total * 100)
            stage_span = 100 // total

            def _cb(pct: int, msg: str, _base=base_pct, _span=stage_span):
                overall = _base + int(pct / 100 * _span)
                self.progress.emit(overall, msg)
                self.log_message.emit(msg)

            self.progress.emit(base_pct, f"Этап: {stage}…")

            fn = getattr(self._pipeline, f"run_{stage}", None)
            if fn is None:
                raise RuntimeError(f"Pipeline не имеет метода run_{stage}()")
            fn(progress_cb=_cb)

            if self._cancelled:
                return

            self.stage_done.emit(stage)

        self.progress.emit(100, "✓ Готово!")
        self.finished.emit()


class TaskWorker(QThread):
    """Воркер для произвольной функции."""
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(object)
    error    = pyqtSignal(str)

    def __init__(self, fn: Callable, *args, parent=None, **kwargs):
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            def cb(pct, msg):
                self.progress.emit(pct, msg)
            result = self._fn(cb, *self._args, **self._kwargs)
            self.finished.emit(result)
        except Exception:
            self.error.emit(traceback.format_exc())