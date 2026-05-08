"""
gui/panels/progress_panel.py
=============================
Нижняя панель: лог обработки + прогресс-бары по этапам COLMAP.
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSlot
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QPlainTextEdit,
    QProgressBar, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget,
)

from core.pipeline import STAGE_ORDER

_LOG_COLORS = {
    "[ОШИБКА]": "#ff5555",
    "ERROR":    "#ff5555",
    "error":    "#ff5555",
    "⛔":        "#ff5555",
    "WARNING":  "#ffaa00",
    "✓":        "#55ff55",
    "Готово":   "#55ff55",
}

_STAGE_LABELS = {
    "extract": "Признаки",
    "match":   "Матчинг",
    "sparse":  "SfM",
    "dense":   "MVS",
}

_STAGE_COLORS_DONE  = "#27ae60"
_STAGE_COLORS_ERR   = "#c0392b"
_STAGE_COLORS_NORM  = "#2a82da"
_BAR_BASE_STYLE = """
    QProgressBar {{
        background: #1e1e1e;
        border: 1px solid #333;
        border-radius: 4px;
    }}
    QProgressBar::chunk {{
        background: {color};
        border-radius: 3px;
    }}
"""


class ProgressPanel(QWidget):
    def __init__(self, parent: QWidget = None):
        super().__init__(parent)
        self._stage_bars: dict[str, QProgressBar] = {}
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Прогресс-бары по этапам
        bars_layout = QHBoxLayout()
        bars_layout.setSpacing(6)
        for stage in STAGE_ORDER:
            label_text = _STAGE_LABELS.get(stage, stage)
            col = QVBoxLayout()
            col.setSpacing(2)

            lbl = QLabel(label_text)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color: #888; font-size: 10px;")

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setFixedHeight(8)
            bar.setTextVisible(False)
            bar.setStyleSheet(_BAR_BASE_STYLE.format(color=_STAGE_COLORS_NORM))

            col.addWidget(lbl)
            col.addWidget(bar)
            bars_layout.addLayout(col)
            self._stage_bars[stage] = bar
        layout.addLayout(bars_layout)

        # Лог
        log_header = QHBoxLayout()
        lbl = QLabel("Лог COLMAP")
        lbl.setStyleSheet("color: #888; font-size: 11px; font-weight: bold;")
        btn_clear = QPushButton("Очистить")
        btn_clear.setFixedWidth(80)
        btn_clear.setFixedHeight(20)
        btn_clear.setStyleSheet("font-size: 10px;")
        btn_clear.clicked.connect(self.clear)
        log_header.addWidget(lbl)
        log_header.addStretch()
        log_header.addWidget(btn_clear)
        layout.addLayout(log_header)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(5000)
        self._log.setStyleSheet("""
            QPlainTextEdit {
                background: #111;
                color: #ccc;
                border: 1px solid #333;
                border-radius: 4px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px;
                padding: 4px;
            }
        """)
        layout.addWidget(self._log, stretch=1)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    @pyqtSlot(str)
    def append_log(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        cursor = self._log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        color = next((c for k, c in _LOG_COLORS.items() if k in message), "#cccccc")
        fmt.setForeground(QColor(color))
        cursor.insertText(f"[{ts}] {message}\n", fmt)
        self._log.setTextCursor(cursor)
        self._log.ensureCursorVisible()

    def update_stage_progress(self, stage: str, pct: int) -> None:
        bar = self._stage_bars.get(stage)
        if bar:
            bar.setValue(pct)

    def mark_stage_done(self, stage: str) -> None:
        bar = self._stage_bars.get(stage)
        if bar:
            bar.setValue(100)
            bar.setStyleSheet(_BAR_BASE_STYLE.format(color=_STAGE_COLORS_DONE))

    def mark_stage_error(self, stage: str) -> None:
        bar = self._stage_bars.get(stage)
        if bar:
            bar.setStyleSheet(_BAR_BASE_STYLE.format(color=_STAGE_COLORS_ERR))

    def clear(self) -> None:
        self._log.clear()
        for bar in self._stage_bars.values():
            bar.setValue(0)
            bar.setStyleSheet(_BAR_BASE_STYLE.format(color=_STAGE_COLORS_NORM))