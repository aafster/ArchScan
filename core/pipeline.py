"""
core/pipeline.py
================
Оркестратор pipeline. Теперь просто делегирует всё ColmapRunner.

Этапы:
  1. extract   — feature_extractor
  2. match     — exhaustive_matcher / vocab_tree_matcher
  3. sparse    — mapper (SfM)
  4. dense     — image_undistorter + patch_match_stereo + stereo_fusion

Или run_all() — сразу всё.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from core.config_manager import ConfigManager
from core.project_manager import Project

STAGE_ORDER = ["extract", "match", "sparse", "dense"]

ProgressCb = Callable[[int, str], None]


def _noop(pct: int, msg: str) -> None:
    pass


class Pipeline:
    def __init__(self, project: Project, config: ConfigManager):
        self._project = project
        self._cfg = config
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    def _check_cancel(self) -> bool:
        return self._cancel_event.is_set()

    def _make_runner(self):
        from core.colmap_runner import ColmapRunner
        return ColmapRunner(
            exe_dir=self._cfg.colmap_exe_dir,
            use_gpu=self._cfg.get("colmap.use_gpu", True),
            camera_model=self._cfg.get("colmap.camera_model", "SIMPLE_RADIAL"),
            vocab_tree=self._cfg.get("colmap.vocab_tree_path", ""),
            quality=self._cfg.get("reconstruction.quality", "high"),
            min_num_matches=self._cfg.get("reconstruction.min_num_matches", 15),
        )

    # ------------------------------------------------------------------
    # Этап 1: Извлечение признаков
    # ------------------------------------------------------------------

    def run_extract(self, progress_cb: ProgressCb = _noop) -> None:
        runner = self._make_runner()
        runner._cancel_event = self._cancel_event
        progress_cb(0, "Извлечение признаков SIFT...")

        db = self._project.colmap_dir / "database.db"
        runner.feature_extraction(self._project.images_dir, db, progress_cb)

        self._project.mark_stage("feature_extraction")
        progress_cb(100, "Признаки извлечены.")

    # ------------------------------------------------------------------
    # Этап 2: Сопоставление
    # ------------------------------------------------------------------

    def run_match(self, progress_cb: ProgressCb = _noop) -> None:
        runner = self._make_runner()
        runner._cancel_event = self._cancel_event
        progress_cb(0, "Сопоставление признаков...")

        db = self._project.colmap_dir / "database.db"
        runner.matching(db, progress_cb)

        self._project.mark_stage("matching")
        progress_cb(100, "Сопоставление завершено.")

    # ------------------------------------------------------------------
    # Этап 3: Разреженная реконструкция (SfM)
    # ------------------------------------------------------------------

    def run_sparse(self, progress_cb: ProgressCb = _noop) -> None:
        runner = self._make_runner()
        runner._cancel_event = self._cancel_event
        progress_cb(0, "Разреженная реконструкция (SfM)...")

        db = self._project.colmap_dir / "database.db"
        runner.sparse_reconstruction(
            db,
            self._project.images_dir,
            self._project.sparse_dir,
            progress_cb,
        )

        self._project.mark_stage("sparse")
        progress_cb(100, "SfM завершён.")

    # ------------------------------------------------------------------
    # Этап 4: Плотная реконструкция (MVS)
    # ------------------------------------------------------------------

    def run_dense(self, progress_cb: ProgressCb = _noop) -> None:
        runner = self._make_runner()
        runner._cancel_event = self._cancel_event

        progress_cb(0, "Ундисторция изображений...")
        runner.image_undistortion(
            self._project.images_dir,
            self._project.sparse_dir,
            self._project.dense_dir,
            progress_cb,
        )

        if self._check_cancel():
            return

        progress_cb(35, "PatchMatch Stereo (это займёт время)...")
        runner.dense_reconstruction(self._project.dense_dir, progress_cb)

        if self._check_cancel():
            return

        progress_cb(70, "Слияние карт глубины...")
        output_ply = self._project.dense_dir / "fused.ply"
        runner.stereo_fusion(self._project.dense_dir, output_ply, progress_cb)

        self._project.mark_stage("dense")
        progress_cb(100, f"Плотное облако точек: {output_ply.name}")

    # ------------------------------------------------------------------
    # Полный pipeline
    # ------------------------------------------------------------------

    def run_all(self, progress_cb: ProgressCb = _noop) -> None:
        self.reset_cancel()
        runner = self._make_runner()
        runner._cancel_event = self._cancel_event

        try:
            runner.run_full_pipeline(
                image_path=self._project.images_dir,
                workspace=self._project.colmap_dir,
                progress_cb=progress_cb,
                cancel_check=self._check_cancel,
            )
            self._project.mark_stage("feature_extraction")
            self._project.mark_stage("matching")
            self._project.mark_stage("sparse")
            self._project.mark_stage("dense")
        except InterruptedError:
            progress_cb(0, "⛔ Отменено пользователем.")