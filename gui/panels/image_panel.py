"""
gui/panels/image_panel.py
==========================
Левая панель: список изображений проекта с превью.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)


class ImagePanel(QWidget):
    """
    Показывает список изображений текущего проекта.

    Signals:
        images_added(list[str]): Пользователь добавил новые фото.
        image_selected(str):     Пользователь выбрал фото для превью.
    """

    images_added   = pyqtSignal(list)
    image_selected = pyqtSignal(str)

    def __init__(self, parent: QWidget = None):
        super().__init__(parent)
        self._image_paths: list[str] = []
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Заголовок
        header = QHBoxLayout()
        lbl = QLabel("Изображения")
        lbl.setStyleSheet("font-weight: bold; color: #ccc;")
        self._count_lbl = QLabel("0")
        self._count_lbl.setStyleSheet("color: #888; font-size: 11px;")
        header.addWidget(lbl)
        header.addStretch()
        header.addWidget(self._count_lbl)
        layout.addLayout(header)

        # Кнопки добавления
        btn_row = QHBoxLayout()
        self._btn_add = QPushButton("+ Файлы")
        self._btn_add_dir = QPushButton("+ Папка")
        self._btn_add.setFixedHeight(26)
        self._btn_add_dir.setFixedHeight(26)
        self._btn_add.clicked.connect(self._browse_files)
        self._btn_add_dir.clicked.connect(self._browse_dir)
        btn_row.addWidget(self._btn_add)
        btn_row.addWidget(self._btn_add_dir)
        layout.addLayout(btn_row)

        # Список
        self._list = QListWidget()
        self._list.setIconSize(__import__('PyQt6.QtCore', fromlist=['QSize']).QSize(48, 48))
        self._list.setSpacing(2)
        self._list.setStyleSheet("""
            QListWidget {
                background: #1a1a1a;
                border: 1px solid #333;
                border-radius: 4px;
                color: #ccc;
                font-size: 11px;
            }
            QListWidget::item:selected { background: #2a82da; }
            QListWidget::item:hover    { background: #2a2a2a; }
        """)
        self._list.currentRowChanged.connect(self._on_selection)
        layout.addWidget(self._list, stretch=1)

        # Превью
        self._preview = QLabel()
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview.setFixedHeight(160)
        self._preview.setStyleSheet("background: #111; border: 1px solid #333; border-radius: 4px;")
        self._preview.setText("Выберите изображение")
        layout.addWidget(self._preview)

        self.setMinimumWidth(180)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

    # ------------------------------------------------------------------

    def load_project_images(self, project) -> None:
        """Загружает изображения из папки images/ проекта."""
        self._list.clear()
        self._image_paths.clear()
        for p in project.image_paths():
            self._add_item(p)
        self._update_count()

    def _add_item(self, path: Path) -> None:
        item = QListWidgetItem(path.name)
        item.setData(Qt.ItemDataRole.UserRole, str(path))
        # Миниатюра
        px = QPixmap(str(path))
        if not px.isNull():
            item.setIcon(QIcon(px.scaled(48, 48, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)))
        self._list.addItem(item)
        self._image_paths.append(str(path))

    def _update_count(self) -> None:
        self._count_lbl.setText(str(len(self._image_paths)))

    def _on_selection(self, row: int) -> None:
        if row < 0 or row >= len(self._image_paths):
            return
        path = self._image_paths[row]
        self.image_selected.emit(path)
        px = QPixmap(path)
        if not px.isNull():
            self._preview.setPixmap(
                px.scaled(self._preview.width() - 4, self._preview.height() - 4,
                          Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
            )

    def _browse_files(self) -> None:
        from PyQt6.QtWidgets import QFileDialog
        files, _ = QFileDialog.getOpenFileNames(
            self, "Добавить изображения", "",
            "Изображения (*.jpg *.jpeg *.png *.tif *.tiff *.bmp)"
        )
        if files:
            self.images_added.emit(files)

    def _browse_dir(self) -> None:
        from PyQt6.QtWidgets import QFileDialog
        directory = QFileDialog.getExistingDirectory(
            self, "Выбрать папку с изображениями", ""
        )
        if not directory:
            return
        exts = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
        paths = [
            str(p) for p in Path(directory).rglob("*")
            if p.is_file() and p.suffix.lower() in exts
        ]
        if paths:
            self.images_added.emit(paths)

    def set_buttons_enabled(self, enabled: bool) -> None:
        self._btn_add.setEnabled(enabled)
        self._btn_add_dir.setEnabled(enabled)