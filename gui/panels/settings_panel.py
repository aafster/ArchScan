"""
gui/panels/settings_panel.py
=============================
Панель настроек — только параметры COLMAP.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox,
    QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea,
    QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from core.config_manager import ConfigManager


class SettingsPanel(QWidget):
    settings_changed = pyqtSignal()

    def __init__(self, config: ConfigManager, parent: QWidget = None):
        super().__init__(parent)
        self._cfg = config
        self._widgets: dict[str, QWidget] = {}
        self._updating = False
        self._setup_ui()
        self._load_values()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        lbl = QLabel("Настройки реконструкции")
        lbl.setStyleSheet("font-weight: bold; color: #ccc; font-size: 12px;")
        layout.addWidget(lbl)

        form_w = QWidget()
        form = QFormLayout(form_w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setSpacing(8)
        form.setContentsMargins(4, 4, 4, 4)

        # COLMAP exe path
        exe_row = QHBoxLayout()
        self._exe_edit = QLineEdit()
        self._exe_edit.setPlaceholderText("colmap/ или полный путь")
        btn_browse = QPushButton("…")
        btn_browse.setFixedWidth(28)
        btn_browse.clicked.connect(self._browse_colmap)
        exe_row.addWidget(self._exe_edit)
        exe_row.addWidget(btn_browse)
        self._widgets["colmap.exe_dir"] = self._exe_edit
        self._exe_edit.textChanged.connect(
            lambda t: self._on_changed("colmap.exe_dir", t)
        )
        form.addRow("COLMAP папка:", exe_row)

        # Качество
        quality_combo = QComboBox()
        quality_combo.addItems(["low", "medium", "high", "extreme"])
        self._register("reconstruction.quality", quality_combo)
        form.addRow("Качество:", quality_combo)

        # Модель камеры
        cam_combo = QComboBox()
        cam_combo.addItems(["SIMPLE_RADIAL", "RADIAL", "OPENCV", "PINHOLE"])
        self._register("colmap.camera_model", cam_combo)
        form.addRow("Модель камеры:", cam_combo)

        # GPU
        gpu_cb = QCheckBox("Использовать GPU (CUDA)")
        self._register("colmap.use_gpu", gpu_cb)
        form.addRow("", gpu_cb)

        # Min matches
        spin = QSpinBox()
        spin.setRange(4, 100)
        spin.setSingleStep(1)
        self._register("reconstruction.min_num_matches", spin)
        form.addRow("Мин. совпадений:", spin)

        # Vocab tree path
        vocab_row = QHBoxLayout()
        self._vocab_edit = QLineEdit()
        self._vocab_edit.setPlaceholderText("Опционально: vocab_tree.bin")
        btn_vocab = QPushButton("…")
        btn_vocab.setFixedWidth(28)
        btn_vocab.clicked.connect(self._browse_vocab)
        vocab_row.addWidget(self._vocab_edit)
        vocab_row.addWidget(btn_vocab)
        self._widgets["colmap.vocab_tree_path"] = self._vocab_edit
        self._vocab_edit.textChanged.connect(
            lambda t: self._on_changed("colmap.vocab_tree_path", t)
        )
        form.addRow("Vocab Tree:", vocab_row)

        layout.addWidget(form_w)

        # Разделитель: Экспорт
        lbl2 = QLabel("Постобработка облака")
        lbl2.setStyleSheet("font-weight: bold; color: #ccc; margin-top: 8px;")
        layout.addWidget(lbl2)

        form2_w = QWidget()
        form2 = QFormLayout(form2_w)
        form2.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form2.setSpacing(8)

        voxel_spin = QDoubleSpinBox()
        voxel_spin.setRange(0.0, 1.0)
        voxel_spin.setSingleStep(0.005)
        voxel_spin.setDecimals(3)
        voxel_spin.setSpecialValueText("Нет (0)")
        self._register("export.voxel_size", voxel_spin)
        form2.addRow("Voxel size (м):", voxel_spin)

        outlier_cb = QCheckBox("Удалять выбросы (SOR)")
        self._register("export.remove_outliers", outlier_cb)
        form2.addRow("", outlier_cb)

        normals_cb = QCheckBox("Оценивать нормали")
        self._register("export.estimate_normals", normals_cb)
        form2.addRow("", normals_cb)

        layout.addWidget(form2_w)
        layout.addStretch()

        # Кнопки
        btn_row = QHBoxLayout()
        btn_reset = QPushButton("По умолчанию")
        btn_reset.clicked.connect(self._reset_defaults)
        btn_save = QPushButton("Сохранить")
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_reset)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        self.setMinimumWidth(240)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

    def _register(self, key: str, widget: QWidget) -> None:
        self._widgets[key] = widget
        if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            widget.valueChanged.connect(lambda v, k=key: self._on_changed(k, v))
        elif isinstance(widget, QCheckBox):
            widget.checkStateChanged.connect(
                lambda s, k=key: self._on_changed(k, s == 2)
            )
        elif isinstance(widget, QComboBox):
            widget.currentTextChanged.connect(lambda t, k=key: self._on_changed(k, t))

    def _load_values(self) -> None:
        self._updating = True
        for key, widget in self._widgets.items():
            value = self._cfg.get(key)
            if value is None:
                continue
            if isinstance(widget, QSpinBox):
                widget.setValue(int(value))
            elif isinstance(widget, QDoubleSpinBox):
                widget.setValue(float(value))
            elif isinstance(widget, QCheckBox):
                widget.setChecked(bool(value))
            elif isinstance(widget, QComboBox):
                idx = widget.findText(str(value))
                if idx >= 0:
                    widget.setCurrentIndex(idx)
            elif isinstance(widget, QLineEdit):
                widget.setText(str(value))
        self._updating = False

    def _on_changed(self, key: str, value) -> None:
        if self._updating:
            return
        self._cfg.set(key, value)
        self.settings_changed.emit()

    def _save(self) -> None:
        self._cfg.save()
        self.settings_changed.emit()

    def _reset_defaults(self) -> None:
        self._cfg.reload()
        self._load_values()

    def _browse_colmap(self) -> None:
        from PyQt6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(self, "Папка с COLMAP", "")
        if d:
            self._exe_edit.setText(d)

    def _browse_vocab(self) -> None:
        from PyQt6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(self, "Vocab Tree файл", "", "*.bin")
        if f:
            self._vocab_edit.setText(f)