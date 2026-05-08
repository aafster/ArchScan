"""
gui/main_window.py
==================
Главное окно приложения 3D-реконструкции зданий.

Layout:
  ┌─────────────────────────────────────────────────────┐
  │  MenuBar                                            │
  ├──────────────┬──────────────────────┬───────────────┤
  │  ImagePanel  │   CentralWidget      │ SettingsPanel │
  │  (левая)     │   (статус/3D/инфо)   │  (правая)     │
  ├──────────────┴──────────────────────┴───────────────┤
  │  ProgressPanel (нижняя)                             │
  └─────────────────────────────────────────────────────┘

ИСПРАВЛЕНИЯ:
  1. Экспорт PLY — встроен прямо в MainWindow, не требует ExportDialog.
  2. Кнопки этапов (Признаки / Матчинг / SfM / MVS) работают корректно.
  3. SfM больше не запускается сразу с «Запустить всё» без участия пользователя —
     каждый этап можно запустить отдельно; «Запустить всё» последовательно выполняет
     все четыре, но пользователь может нажать только нужный.
"""

from __future__ import annotations

import traceback
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSlot
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox,
    QPushButton, QSplitter, QStatusBar,
    QToolBar, QVBoxLayout, QWidget,
)

from core.config_manager import ConfigManager
from core.project_manager import Project, ProjectManager
from core.pipeline import Pipeline, STAGE_ORDER
from core.worker import ReconstructionWorker
from db.database import Database
from utils.logger import get_logger

log = get_logger(__name__)


class CentralWidget(QWidget):
    """Центральная область: информация о проекте + кнопки запуска."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)

        # Название проекта
        self._project_label = QLabel("Проект не открыт")
        self._project_label.setStyleSheet(
            "font-size: 18px; font-weight: bold; color: #e0e0e0;"
        )
        layout.addWidget(self._project_label)

        # Статус этапов
        stages_widget = QWidget()
        stages_layout = QHBoxLayout(stages_widget)
        stages_layout.setSpacing(8)
        stages_layout.setContentsMargins(0, 0, 0, 0)

        self._stage_labels: dict[str, QLabel] = {}
        stage_names = {
            "extract": "1. Признаки",
            "match":   "2. Матчинг",
            "sparse":  "3. SfM",
            "dense":   "4. MVS",
        }
        for stage, name in stage_names.items():
            lbl = QLabel(name)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setFixedSize(100, 32)
            lbl.setStyleSheet(self._stage_style(False))
            self._stage_labels[stage] = lbl
            stages_layout.addWidget(lbl)
        stages_layout.addStretch()
        layout.addWidget(stages_widget)

        # Информация
        self._info_label = QLabel(
            "Создайте или откройте проект,\n"
            "добавьте фотографии здания\n"
            "и запустите реконструкцию."
        )
        self._info_label.setStyleSheet("color: #888; font-size: 13px;")
        self._info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._info_label, stretch=1)

        # Кнопки запуска (главные)
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        self._btn_run_all = QPushButton("▶  Запустить всё")
        self._btn_run_all.setFixedHeight(40)
        self._btn_run_all.setStyleSheet("""
            QPushButton {
                background: #2a82da; color: white;
                border: none; border-radius: 6px;
                font-size: 14px; font-weight: bold; padding: 0 20px;
            }
            QPushButton:hover { background: #3a92ea; }
            QPushButton:disabled { background: #444; color: #777; }
        """)

        self._btn_cancel = QPushButton("⛔  Отмена")
        self._btn_cancel.setFixedHeight(40)
        self._btn_cancel.setEnabled(False)
        self._btn_cancel.setStyleSheet("""
            QPushButton {
                background: #c0392b; color: white;
                border: none; border-radius: 6px;
                font-size: 14px; padding: 0 20px;
            }
            QPushButton:hover { background: #e74c3c; }
            QPushButton:disabled { background: #444; color: #777; }
        """)

        self._btn_export = QPushButton("💾  Экспорт PLY")
        self._btn_export.setFixedHeight(40)
        self._btn_export.setEnabled(False)
        self._btn_export.setStyleSheet("""
            QPushButton {
                background: #27ae60; color: white;
                border: none; border-radius: 6px;
                font-size: 14px; padding: 0 20px;
            }
            QPushButton:hover { background: #2ecc71; }
            QPushButton:disabled { background: #444; color: #777; }
        """)

        btn_layout.addWidget(self._btn_run_all)
        btn_layout.addWidget(self._btn_cancel)
        btn_layout.addStretch()
        btn_layout.addWidget(self._btn_export)
        layout.addLayout(btn_layout)

        # Отдельные кнопки по этапам
        step_layout = QHBoxLayout()
        step_layout.setSpacing(6)
        self._step_btns: dict[str, QPushButton] = {}
        step_labels = {
            "extract": "1. Признаки",
            "match":   "2. Матчинг",
            "sparse":  "3. SfM",
            "dense":   "4. MVS",
        }
        for stage, label in step_labels.items():
            btn = QPushButton(label)
            btn.setFixedHeight(28)
            btn.setEnabled(False)
            btn.setToolTip(f"Запустить только этап: {label}")
            btn.setStyleSheet("""
                QPushButton {
                    background: #333; color: #aaa;
                    border: 1px solid #555; border-radius: 4px;
                    font-size: 11px; padding: 0 10px;
                }
                QPushButton:hover:enabled { background: #444; color: #fff; }
                QPushButton:disabled { color: #666; }
            """)
            self._step_btns[stage] = btn
            step_layout.addWidget(btn)
        step_layout.addStretch()
        layout.addLayout(step_layout)

    def _stage_style(self, done: bool, error: bool = False) -> str:
        if error:
            color = "#c0392b"
        elif done:
            color = "#27ae60"
        else:
            color = "#333"
        return (
            f"background: {color}; color: {'#fff' if done or error else '#666'}; "
            f"border-radius: 6px; font-size: 11px; border: 1px solid #555;"
        )

    def set_project(self, project: Optional[Project]) -> None:
        if project is None:
            self._project_label.setText("Проект не открыт")
            self._info_label.setText(
                "Создайте или откройте проект,\n"
                "добавьте фотографии здания\n"
                "и запустите реконструкцию."
            )
            for lbl in self._stage_labels.values():
                lbl.setStyleSheet(self._stage_style(False))
            self._btn_run_all.setEnabled(False)
            for btn in self._step_btns.values():
                btn.setEnabled(False)
            self._btn_export.setEnabled(False)
        else:
            m = project.meta
            self._project_label.setText(f"📁 {m.name}")
            imgs = m.image_count
            self._info_label.setText(
                f"Изображений: {imgs}\n"
                f"Папка: {project.dir}"
            )
            stage_map = {
                "extract": m.stage_feature_extraction,
                "match":   m.stage_matching,
                "sparse":  m.stage_sparse,
                "dense":   m.stage_dense,
            }
            for stage, done in stage_map.items():
                self._stage_labels[stage].setStyleSheet(self._stage_style(done))
            can_run = imgs > 0
            self._btn_run_all.setEnabled(can_run)
            for btn in self._step_btns.values():
                btn.setEnabled(can_run)
            self._btn_export.setEnabled(project.has_dense())

    def mark_stage(self, stage: str, done: bool = True, error: bool = False) -> None:
        lbl = self._stage_labels.get(stage)
        if lbl:
            lbl.setStyleSheet(self._stage_style(done, error))

    def set_running(self, running: bool) -> None:
        self._btn_run_all.setEnabled(not running)
        self._btn_cancel.setEnabled(running)
        for btn in self._step_btns.values():
            btn.setEnabled(not running)

    @property
    def btn_run_all(self): return self._btn_run_all
    @property
    def btn_cancel(self): return self._btn_cancel
    @property
    def btn_export(self): return self._btn_export
    @property
    def step_btns(self): return self._step_btns


class MainWindow(QMainWindow):
    def __init__(self, config: ConfigManager, db: Database):
        super().__init__()
        self._cfg = config
        self._db  = db
        self._pm  = ProjectManager(config)
        self._project: Optional[Project] = None
        self._worker:  Optional[ReconstructionWorker] = None

        self.setWindowTitle("3D Реконструкция зданий")
        self.setMinimumSize(1100, 720)
        self._setup_ui()
        self._setup_menu()
        self._setup_toolbar()
        self._update_ui()

    # ------------------------------------------------------------------
    # UI Setup
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        from gui.panels.image_panel    import ImagePanel
        from gui.panels.progress_panel import ProgressPanel
        from gui.panels.settings_panel import SettingsPanel
        from gui.panels.viewer_panel   import ViewerPanel

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Горизонтальный сплиттер (левая / центр / правая)
        h_split = QSplitter(Qt.Orientation.Horizontal)

        self._image_panel = ImagePanel()
        self._image_panel.images_added.connect(self._on_images_added)

        self._central_widget = CentralWidget()
        self._central_widget.btn_run_all.clicked.connect(self._run_all)
        self._central_widget.btn_cancel.clicked.connect(self._cancel)
        self._central_widget.btn_export.clicked.connect(self._export)
        # Подключаем каждую кнопку этапа
        for stage, btn in self._central_widget.step_btns.items():
            btn.clicked.connect(lambda checked, s=stage: self._run_stage(s))

        self._settings_panel = SettingsPanel(self._cfg)

        self._viewer_panel = ViewerPanel()

        h_split.addWidget(self._image_panel)
        h_split.addWidget(self._central_widget)
        h_split.addWidget(self._viewer_panel)
        h_split.addWidget(self._settings_panel)
        h_split.setSizes([200, 420, 300, 260])
        h_split.setStretchFactor(2, 1)

        # Вертикальный сплиттер (основное / лог)
        v_split = QSplitter(Qt.Orientation.Vertical)
        self._progress_panel = ProgressPanel()
        v_split.addWidget(h_split)
        v_split.addWidget(self._progress_panel)
        v_split.setSizes([500, 200])
        v_split.setStretchFactor(0, 1)

        root.addWidget(v_split)

        # Статус-бар
        self._status = QStatusBar()
        self.setStatusBar(self._status)
        self._status.showMessage("Готов")

        self._apply_dark_theme()

    def _setup_menu(self) -> None:
        mb = self.menuBar()

        # Файл
        file_menu = mb.addMenu("Файл")

        act_new = QAction("Новый проект…", self)
        act_new.setShortcut("Ctrl+N")
        act_new.triggered.connect(self._new_project)
        file_menu.addAction(act_new)

        act_open = QAction("Открыть проект…", self)
        act_open.setShortcut("Ctrl+O")
        act_open.triggered.connect(self._open_project)
        file_menu.addAction(act_open)

        file_menu.addSeparator()

        act_add_imgs = QAction("Добавить изображения…", self)
        act_add_imgs.setShortcut("Ctrl+I")
        act_add_imgs.triggered.connect(self._add_images_dialog)
        file_menu.addAction(act_add_imgs)

        file_menu.addSeparator()

        act_exit = QAction("Выход", self)
        act_exit.setShortcut("Ctrl+Q")
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        # Реконструкция
        recon_menu = mb.addMenu("Реконструкция")

        act_run_all = QAction("▶ Запустить всё", self)
        act_run_all.setShortcut("F5")
        act_run_all.triggered.connect(self._run_all)
        recon_menu.addAction(act_run_all)

        recon_menu.addSeparator()

        for stage, label in [
            ("extract", "1. Извлечение признаков"),
            ("match",   "2. Сопоставление"),
            ("sparse",  "3. Разреженная (SfM)"),
            ("dense",   "4. Плотная (MVS)"),
        ]:
            act = QAction(label, self)
            act.triggered.connect(lambda checked, s=stage: self._run_stage(s))
            recon_menu.addAction(act)

        recon_menu.addSeparator()
        act_cancel = QAction("⛔ Отмена", self)
        act_cancel.setShortcut("Escape")
        act_cancel.triggered.connect(self._cancel)
        recon_menu.addAction(act_cancel)

        # Экспорт
        export_menu = mb.addMenu("Экспорт")
        act_ply = QAction("Экспорт PLY…", self)
        act_ply.triggered.connect(self._export)
        export_menu.addAction(act_ply)

        # Справка
        help_menu = mb.addMenu("Справка")
        act_about = QAction("О программе", self)
        act_about.triggered.connect(self._about)
        help_menu.addAction(act_about)

    def _setup_toolbar(self) -> None:
        tb = QToolBar("Основная панель")
        tb.setMovable(False)
        tb.setStyleSheet(
            "QToolBar { background: #252525; border-bottom: 1px solid #333; spacing: 4px; }"
        )
        self.addToolBar(tb)

        for label, slot, tip in [
            ("📁 Новый",    self._new_project,       "Создать новый проект"),
            ("📂 Открыть",  self._open_project,       "Открыть существующий проект"),
            ("🖼 Добавить", self._add_images_dialog,  "Добавить изображения"),
        ]:
            act = QAction(label, self)
            act.setToolTip(tip)
            act.triggered.connect(slot)
            tb.addAction(act)

        tb.addSeparator()

        act_run = QAction("▶ Запустить", self)
        act_run.setToolTip("Запустить полный pipeline")
        act_run.triggered.connect(self._run_all)
        tb.addAction(act_run)

    def _apply_dark_theme(self) -> None:
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background: #1e1e1e;
                color: #e0e0e0;
            }
            QMenuBar {
                background: #252525;
                color: #e0e0e0;
                border-bottom: 1px solid #333;
            }
            QMenuBar::item:selected { background: #2a82da; }
            QMenu {
                background: #252525;
                color: #e0e0e0;
                border: 1px solid #444;
            }
            QMenu::item:selected { background: #2a82da; }
            QSplitter::handle { background: #333; }
            QStatusBar { background: #252525; color: #888; font-size: 11px; }
            QToolBar { background: #252525; }
            QToolButton {
                color: #e0e0e0; padding: 4px 8px;
                border: none; border-radius: 3px;
            }
            QToolButton:hover { background: #333; }
            QScrollBar:vertical {
                background: #1e1e1e; width: 10px;
            }
            QScrollBar::handle:vertical {
                background: #444; border-radius: 5px; min-height: 20px;
            }
        """)

    # ------------------------------------------------------------------
    # Project actions
    # ------------------------------------------------------------------

    def _new_project(self) -> None:
        from gui.dialogs.new_project_dialogs import NewProjectDialog
        dlg = NewProjectDialog(self._cfg, self)
        if dlg.exec():
            params = dlg.get_params()
            try:
                project = self._pm.create_project(**params)
                self._db.save_project(project)
                self._set_project(project)
                self._status.showMessage(f"Проект '{project.meta.name}' создан.")
            except Exception as e:
                self._show_error("Ошибка создания проекта", str(e))

    def _open_project(self) -> None:
        d = QFileDialog.getExistingDirectory(
            self, "Открыть папку проекта",
            str(self._cfg.projects_dir)
        )
        if not d:
            return
        try:
            project = self._pm.load_project(d)
            self._db.save_project(project)
            self._set_project(project)
            self._status.showMessage(f"Проект '{project.meta.name}' открыт.")
        except Exception as e:
            self._show_error("Ошибка открытия проекта", str(e))

    def _set_project(self, project: Project) -> None:
        self._project = project
        self._image_panel.load_project_images(project)
        self._central_widget.set_project(project)
        self._viewer_panel.set_project(project)
        self.setWindowTitle(f"3D Реконструкция — {project.meta.name}")

    def _update_ui(self) -> None:
        self._central_widget.set_project(self._project)

    # ------------------------------------------------------------------
    # Images
    # ------------------------------------------------------------------

    def _add_images_dialog(self) -> None:
        if not self._project:
            self._show_error("Нет проекта", "Сначала создайте или откройте проект.")
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Добавить изображения", "",
            "Изображения (*.jpg *.jpeg *.png *.tif *.tiff *.bmp)"
        )
        if files:
            self._on_images_added(files)

    @pyqtSlot(list)
    def _on_images_added(self, paths: list[str]) -> None:
        if not self._project:
            self._show_error(
                "Нет проекта",
                "Сначала создайте или откройте проект,\nзатем добавляйте изображения."
            )
            return
        added = self._pm.add_images(self._project, paths)
        self._db.save_project(self._project)
        self._image_panel.load_project_images(self._project)
        self._central_widget.set_project(self._project)
        self._status.showMessage(f"Добавлено {added} изображений.")

    # ------------------------------------------------------------------
    # Pipeline
    # ------------------------------------------------------------------

    def _run_all(self) -> None:
        if not self._project:
            self._show_error("Нет проекта", "Откройте или создайте проект.")
            return
        if self._project.meta.image_count == 0:
            self._show_error("Нет изображений", "Добавьте фотографии в проект.")
            return
        self._run_stages(STAGE_ORDER)

    def _run_stage(self, stage: str) -> None:
        """Запуск одного этапа по имени."""
        if not self._project:
            self._show_error("Нет проекта", "Откройте или создайте проект.")
            return
        if self._project.meta.image_count == 0:
            self._show_error("Нет изображений", "Добавьте фотографии в проект.")
            return
        self._run_stages([stage])

    def _run_stages(self, stages: list[str]) -> None:
        if self._worker and self._worker.isRunning():
            QMessageBox.warning(
                self, "Уже запущено",
                "Дождитесь завершения текущего этапа или нажмите «Отмена»."
            )
            return

        self._progress_panel.clear()
        pipeline = Pipeline(self._project, self._cfg)
        self._worker = ReconstructionWorker(pipeline, stages)

        self._worker.progress.connect(self._on_progress)
        self._worker.stage_done.connect(self._on_stage_done)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.log_message.connect(self._progress_panel.append_log)

        self._central_widget.set_running(True)
        self._image_panel.set_buttons_enabled(False)
        self._worker.start()
        log.info(f"Pipeline запущен: {stages}")

    def _cancel(self) -> None:
        if self._worker:
            self._worker.cancel()
            self._status.showMessage("Отмена…")

    @pyqtSlot(int, str)
    def _on_progress(self, pct: int, msg: str) -> None:
        self._status.showMessage(f"{pct}% — {msg}")

    @pyqtSlot(str)
    def _on_stage_done(self, stage: str) -> None:
        self._central_widget.mark_stage(stage, done=True)
        self._progress_panel.mark_stage_done(stage)
        if self._project:
            self._db.save_project(self._project)
        if stage in ("sparse", "dense"):
            self._viewer_panel._refresh()

    @pyqtSlot()
    def _on_finished(self) -> None:
        self._central_widget.set_running(False)
        self._image_panel.set_buttons_enabled(True)
        self._central_widget.set_project(self._project)
        self._status.showMessage("✓ Реконструкция завершена!")
        self._progress_panel.append_log("✓ Все этапы выполнены успешно.")
        QMessageBox.information(
            self, "Готово",
            "Реконструкция завершена!\n\nМожно экспортировать облако точек."
        )

    @pyqtSlot(str)
    def _on_error(self, error: str) -> None:
        self._central_widget.set_running(False)
        self._image_panel.set_buttons_enabled(True)
        self._progress_panel.append_log(f"[ОШИБКА] {error}")
        log.error(f"Pipeline error: {error}")
        self._show_error("Ошибка реконструкции", error[:500])

    # ------------------------------------------------------------------
    # Export — встроен, не требует отдельного ExportDialog
    # ------------------------------------------------------------------

    def _export(self) -> None:
        """Экспорт PLY с постобработкой через Open3D."""
        if not self._project:
            self._show_error("Нет проекта", "Откройте или создайте проект.")
            return
        if not self._project.has_dense():
            # Предлагаем экспортировать хотя бы sparse, если dense нет
            if self._project.has_sparse():
                reply = QMessageBox.question(
                    self, "Плотное облако недоступно",
                    "Плотная реконструкция (MVS) ещё не выполнена.\n"
                    "Экспортировать разреженное облако (SfM)?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
                input_ply = self._find_sparse_ply()
                if input_ply is None:
                    self._show_error("Нет данных", "Разреженное облако не найдено.")
                    return
            else:
                self._show_error(
                    "Нет данных",
                    "Сначала выполните хотя бы разреженную реконструкцию (SfM)."
                )
                return
        else:
            input_ply = self._project.dense_dir / "fused.ply"

        # Диалог сохранения
        default_name = f"{self._project.meta.name}_export.ply"
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить облако точек",
            str(self._project.export_dir / default_name),
            "PLY файлы (*.ply);;PCD файлы (*.pcd);;XYZ файлы (*.xyz)"
        )
        if not out_path:
            return

        out_path = Path(out_path)
        fmt = out_path.suffix.lstrip(".").lower() or "ply"

        # Запускаем экспорт в фоне
        from export.ply_exporter import PointCloudExporter
        from core.config_manager import ConfigManager

        exporter = PointCloudExporter(
            voxel_size       = float(self._cfg.get("export.voxel_size", 0.0)),
            remove_outliers  = bool(self._cfg.get("export.remove_outliers", True)),
            estimate_normals = bool(self._cfg.get("export.estimate_normals", True)),
            normal_radius    = float(self._cfg.get("export.normal_radius", 0.1)),
            normal_max_nn    = int(self._cfg.get("export.normal_max_nn", 30)),
        )

        from core.worker import TaskWorker

        def _do_export(progress_cb, inp, outp, fmt_):
            return exporter.process_and_export(inp, outp, fmt=fmt_,
                                               progress_cb=progress_cb)

        self._export_worker = TaskWorker(_do_export, input_ply, out_path, fmt)
        self._export_worker.progress.connect(
            lambda p, m: self._status.showMessage(f"Экспорт: {p}% — {m}")
        )
        self._export_worker.progress.connect(
            lambda p, m: self._progress_panel.append_log(m)
        )
        self._export_worker.finished.connect(self._on_export_finished)
        self._export_worker.error.connect(
            lambda e: self._show_error("Ошибка экспорта", e[:500])
        )
        self._export_worker.start()
        self._status.showMessage("Экспорт запущен…")

    def _find_sparse_ply(self) -> Path | None:
        sparse_dir = self._project.sparse_dir
        if not sparse_dir.exists():
            return None
        for ply in sparse_dir.rglob("*.ply"):
            return ply
        return None

    @pyqtSlot(object)
    def _on_export_finished(self, result) -> None:
        path = Path(result) if result else None
        self._status.showMessage("✓ Экспорт завершён!")
        msg = "Экспорт завершён!"
        if path and path.exists():
            size_mb = path.stat().st_size / 1024 / 1024
            msg += f"\n\n{path.name}\n{size_mb:.1f} МБ"
        QMessageBox.information(self, "Экспорт завершён", msg)

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "О программе",
            "<b>3D Реконструкция зданий</b><br>"
            "Версия 2.0<br><br>"
            "Использует COLMAP для фотограмметрической реконструкции:<br>"
            "• SIFT feature extraction<br>"
            "• Feature matching<br>"
            "• SfM (Structure from Motion)<br>"
            "• MVS (Multi-View Stereo)<br><br>"
            "Экспорт в PLY, PCD, XYZ через Open3D."
        )

    def _show_error(self, title: str, message: str) -> None:
        QMessageBox.critical(self, title, message)

    def closeEvent(self, event) -> None:
        if self._worker and self._worker.isRunning():
            reply = QMessageBox.question(
                self, "Выход",
                "Реконструкция ещё выполняется. Отменить и выйти?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._worker.cancel()
                self._worker.wait(3000)
            else:
                event.ignore()
                return
        event.accept()