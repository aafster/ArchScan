"""
gui/dialogs/new_project_dialogs.py
===================================
Диалог создания нового проекта.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QTextEdit, QVBoxLayout, QWidget,
)

from core.config_manager import ConfigManager


class NewProjectDialog(QDialog):
    def __init__(self, config: ConfigManager, parent: QWidget = None):
        super().__init__(parent)
        self._cfg = config
        self._image_paths: list[str] = []
        self.setWindowTitle("Новый проект")
        self.setModal(True)
        self.setMinimumWidth(520)
        self._setup_ui()

    def _get_projects_dir(self) -> str:
        """Безопасно получает папку проектов, создаёт если не существует."""
        try:
            p = self._cfg.projects_dir
            p.mkdir(parents=True, exist_ok=True)
            return str(p)
        except Exception:
            fallback = Path.home() / "building_3d_projects"
            fallback.mkdir(parents=True, exist_ok=True)
            return str(fallback)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setSpacing(8)

        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("Например: Здание_2024")
        form.addRow("Название *", self._name_edit)

        self._desc_edit = QTextEdit()
        self._desc_edit.setPlaceholderText("Описание (опционально)")
        self._desc_edit.setMaximumHeight(60)
        form.addRow("Описание", self._desc_edit)

        dir_row = QHBoxLayout()
        self._dir_edit = QLineEdit()
        self._dir_edit.setText(self._get_projects_dir())
        btn_browse = QPushButton("…")
        btn_browse.setFixedWidth(30)
        btn_browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(self._dir_edit)
        dir_row.addWidget(btn_browse)
        form.addRow("Папка проектов", dir_row)
        layout.addLayout(form)

        # Изображения
        layout.addWidget(QLabel("Начальные изображения (опционально):"))
        self._image_list = QListWidget()
        self._image_list.setMaximumHeight(120)
        self._image_list.setStyleSheet("""
            QListWidget { background: #1e1e1e; border: 1px solid #444;
                          border-radius: 3px; color: #ccc; font-size: 11px; }
        """)
        layout.addWidget(self._image_list)

        img_btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Файлы")
        btn_add_dir = QPushButton("+ Папка")
        btn_clear = QPushButton("Очистить")
        btn_clear.setStyleSheet("color: #e74c3c;")
        btn_add.clicked.connect(self._browse_images)
        btn_add_dir.clicked.connect(self._browse_image_dir)
        btn_clear.clicked.connect(self._clear_images)
        img_btn_row.addWidget(btn_add)
        img_btn_row.addWidget(btn_add_dir)
        img_btn_row.addStretch()
        img_btn_row.addWidget(btn_clear)
        layout.addLayout(img_btn_row)

        self._count_lbl = QLabel("0 изображений")
        self._count_lbl.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(self._count_lbl)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_dir(self) -> None:
        current = self._dir_edit.text().strip() or str(Path.home())
        d = QFileDialog.getExistingDirectory(
            self, "Выберите папку для проектов", current,
            QFileDialog.Option.ShowDirsOnly
        )
        if d:
            self._dir_edit.setText(d)

    def _browse_images(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Добавить изображения", "",
            "Изображения (*.jpg *.jpeg *.png *.tif *.tiff *.bmp)"
        )
        self._add_paths(files)

    def _browse_image_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(
            self, "Папка с изображениями", "",
            QFileDialog.Option.ShowDirsOnly
        )
        if not d:
            return
        exts = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
        paths = [str(p) for p in Path(d).rglob("*") if p.is_file() and p.suffix.lower() in exts]
        self._add_paths(paths)

    def _add_paths(self, paths: list[str]) -> None:
        existing = set(self._image_paths)
        for p in paths:
            if p not in existing:
                self._image_paths.append(p)
                item = QListWidgetItem(Path(p).name)
                item.setToolTip(p)
                self._image_list.addItem(item)
        self._count_lbl.setText(f"{len(self._image_paths)} изображений")

    def _clear_images(self) -> None:
        self._image_paths.clear()
        self._image_list.clear()
        self._count_lbl.setText("0 изображений")

    def _on_accept(self) -> None:
        if not self._name_edit.text().strip():
            self._name_edit.setStyleSheet("border: 1px solid #e74c3c;")
            self._name_edit.setFocus()
            return
        self.accept()

    def get_params(self) -> dict:
        name = self._name_edit.text().strip()
        base = Path(self._dir_edit.text().strip()).expanduser()
        return {
            "name":        name,
            "description": self._desc_edit.toPlainText().strip(),
            "project_dir": str(base / name),
            "image_paths": list(self._image_paths),
        }