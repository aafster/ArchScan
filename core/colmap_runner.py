"""
core/colmap_runner.py
=====================
Запуск COLMAP через subprocess.
Совместим с COLMAP 3.6+ и новее.
"""

from __future__ import annotations

import platform
import subprocess
import threading
from pathlib import Path
from typing import Callable

ProgressCb = Callable[[int, str], None]
CancelCheck = Callable[[], bool]


class ColmapRunner:
    _QUALITY_PRESETS = {
        "low":     {"max_num_features": 4096,  "ba_global_max_num_iterations": 20},
        "medium":  {"max_num_features": 8192,  "ba_global_max_num_iterations": 30},
        "high":    {"max_num_features": 16384, "ba_global_max_num_iterations": 50},
        "extreme": {"max_num_features": 32768, "ba_global_max_num_iterations": 100},
    }

    def __init__(
        self,
        exe_dir: Path,
        use_gpu: bool = True,
        camera_model: str = "SIMPLE_RADIAL",
        vocab_tree: str = "",
        quality: str = "high",
        min_num_matches: int = 15,
    ):
        self.exe_dir = Path(exe_dir)
        self.use_gpu = use_gpu
        self.camera_model = camera_model
        self.vocab_tree = vocab_tree
        self.quality = quality
        self.min_num_matches = min_num_matches
        self._cancel_event = threading.Event()
        self._colmap_version = None  # кешируем версию

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    def _cancelled(self) -> bool:
        return self._cancel_event.is_set()

    # ------------------------------------------------------------------
    # Бинарник
    # ------------------------------------------------------------------

    def _colmap_bin(self) -> str:
        is_win = platform.system() == "Windows"
        name = "colmap.bat" if is_win else "colmap"

        candidate = self.exe_dir / name
        if candidate.exists():
            return str(candidate)

        import shutil as _shutil
        found = _shutil.which("colmap")
        if found:
            return found

        raise FileNotFoundError(
            f"COLMAP не найден.\n"
            f"  Ожидаемый путь: {candidate}\n"
            f"  Убедитесь, что colmap/ папка рядом с main.py содержит бинарник."
        )

    def _get_version(self) -> tuple[int, int]:
        """Возвращает (major, minor) версию COLMAP."""
        if self._colmap_version is not None:
            return self._colmap_version
        try:
            result = subprocess.run(
                [self._colmap_bin(), "--version"],
                capture_output=True, text=True, timeout=10
            )
            output = result.stdout + result.stderr
            import re
            m = re.search(r"(\d+)\.(\d+)", output)
            if m:
                self._colmap_version = (int(m.group(1)), int(m.group(2)))
                return self._colmap_version
        except Exception:
            pass
        self._colmap_version = (3, 6)
        return self._colmap_version

    def _gpu_flag(self) -> str:
        """Возвращает '1' или '0' для GPU флагов."""
        return "1" if self.use_gpu else "0"

    # ------------------------------------------------------------------
    # Запуск команды
    # ------------------------------------------------------------------

    def _run(
        self,
        args: list[str],
        progress_cb: ProgressCb,
        pct_start: int,
        pct_end: int,
    ) -> None:
        cmd = [self._colmap_bin()] + args
        progress_cb(pct_start, f"$ {' '.join(cmd[:3])} ...")

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            encoding="utf-8",
            errors="replace",
        )

        lines: list[str] = []
        for line in proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            lines.append(line)
            pct = min(pct_end - 1, pct_start + len(lines) // 5)
            progress_cb(pct, line)

            if self._cancelled():
                proc.terminate()
                raise InterruptedError("Отменено пользователем.")

        proc.wait()
        if proc.returncode != 0:
            last = "\n".join(lines[-20:])
            raise RuntimeError(
                f"COLMAP завершился с кодом {proc.returncode}.\n"
                f"Последние строки:\n{last}"
            )
        progress_cb(pct_end, "✓ Шаг завершён.")

    # ------------------------------------------------------------------
    # Шаги pipeline
    # ------------------------------------------------------------------

    def feature_extraction(
        self,
        image_path: Path,
        database_path: Path,
        progress_cb: ProgressCb,
    ) -> None:
        preset = self._QUALITY_PRESETS.get(self.quality, self._QUALITY_PRESETS["high"])

        args = [
            "feature_extractor",
            "--database_path", str(database_path),
            "--image_path",    str(image_path),
            "--ImageReader.camera_model", self.camera_model,
            "--SiftExtraction.max_num_features",
            str(preset["max_num_features"]),
        ]

        # GPU флаг — только если use_gpu=True, иначе COLMAP сам решит
        if not self.use_gpu:
            args += ["--SiftExtraction.use_gpu", "0"]

        self._run(args, progress_cb, 0, 20)

    def matching(
        self,
        database_path: Path,
        progress_cb: ProgressCb,
    ) -> None:
        gpu_args = []
        if not self.use_gpu:
            gpu_args = ["--SiftMatching.use_gpu", "0"]

        if self.vocab_tree and Path(self.vocab_tree).exists():
            args = [
                "vocab_tree_matcher",
                "--database_path", str(database_path),
                "--VocabTreeMatching.vocab_tree_path", self.vocab_tree,
            ] + gpu_args
        else:
            args = [
                "exhaustive_matcher",
                "--database_path", str(database_path),
            ] + gpu_args

        self._run(args, progress_cb, 20, 40)

    def sparse_reconstruction(
        self,
        database_path: Path,
        image_path: Path,
        output_path: Path,
        progress_cb: ProgressCb,
    ) -> None:
        preset = self._QUALITY_PRESETS.get(self.quality, self._QUALITY_PRESETS["high"])
        output_path.mkdir(parents=True, exist_ok=True)

        args = [
            "mapper",
            "--database_path", str(database_path),
            "--image_path",    str(image_path),
            "--output_path",   str(output_path),
            "--Mapper.ba_global_max_num_iterations",
            str(preset["ba_global_max_num_iterations"]),
        ]
        self._run(args, progress_cb, 40, 60)

    def image_undistortion(
        self,
        image_path: Path,
        input_path: Path,
        output_path: Path,
        progress_cb: ProgressCb,
    ) -> None:
        output_path.mkdir(parents=True, exist_ok=True)
        model_input = input_path / "0"
        if not model_input.exists():
            subdirs = [d for d in input_path.iterdir() if d.is_dir()]
            if not subdirs:
                raise RuntimeError(
                    "SfM не дал результатов. Нет папок в sparse/.\n"
                    "Убедитесь, что фотографии перекрываются и COLMAP их видит."
                )
            model_input = subdirs[0]

        args = [
            "image_undistorter",
            "--image_path",  str(image_path),
            "--input_path",  str(model_input),
            "--output_path", str(output_path),
            "--output_type", "COLMAP",
            "--max_image_size", "1000",
        ]
        self._run(args, progress_cb, 60, 70)

    def dense_reconstruction(
        self,
        dense_path: Path,
        progress_cb: ProgressCb,
    ) -> None:
        # Удаляем старые depth maps чтобы избежать конфликта размеров
        import shutil
        for subdir in ["stereo/depth_maps", "stereo/normal_maps", "stereo/consistency_graphs"]:
            p = dense_path / subdir
            if p.exists():
                shutil.rmtree(p)
                p.mkdir(parents=True, exist_ok=True)
                progress_cb(70, f"Очищено: {subdir}")

        args = [
            "patch_match_stereo",
            "--workspace_path",   str(dense_path),
            "--workspace_format", "COLMAP",
            "--PatchMatchStereo.geom_consistency", "true",
        ]

        if self.use_gpu:
            args += ["--PatchMatchStereo.gpu_index", "0"]
        else:
            args += ["--PatchMatchStereo.gpu_index", "-1"]

        try:
            self._run(args, progress_cb, 70, 85)
        except RuntimeError as e:
            err = str(e).lower()
            if "cuda" in err or "gpu" in err or "opengl" in err:
                progress_cb(70, "⚠ GPU недоступен, переключаемся на CPU-режим...")
                args_cpu = [
                    "patch_match_stereo",
                    "--workspace_path",   str(dense_path),
                    "--workspace_format", "COLMAP",
                    "--PatchMatchStereo.gpu_index", "-1",
                    "--PatchMatchStereo.num_samples", "5",
                    "--PatchMatchStereo.num_iterations", "3",
                ]
                self._run(args_cpu, progress_cb, 70, 85)
            else:
                raise

    def stereo_fusion(
        self,
        dense_path: Path,
        output_ply: Path,
        progress_cb: ProgressCb,
    ) -> None:
        args = [
            "stereo_fusion",
            "--workspace_path",   str(dense_path),
            "--workspace_format", "COLMAP",
            "--input_type",       "geometric",
            "--output_path",      str(output_ply),
        ]
        self._run(args, progress_cb, 85, 98)

    # ------------------------------------------------------------------
    # Полный pipeline
    # ------------------------------------------------------------------

    def run_full_pipeline(
        self,
        image_path: Path,
        workspace: Path,
        progress_cb: ProgressCb = lambda p, m: None,
        cancel_check: CancelCheck = lambda: False,
    ) -> Path:
        self.reset_cancel()
        database_path = workspace / "database.db"
        sparse_path   = workspace / "sparse"
        dense_path    = workspace / "dense"

        sparse_path.mkdir(parents=True, exist_ok=True)
        dense_path.mkdir(parents=True, exist_ok=True)

        progress_cb(0, "Шаг 1/5: Извлечение признаков SIFT...")
        self.feature_extraction(image_path, database_path, progress_cb)
        if cancel_check(): raise InterruptedError("Отменено.")

        progress_cb(20, "Шаг 2/5: Сопоставление признаков...")
        self.matching(database_path, progress_cb)
        if cancel_check(): raise InterruptedError("Отменено.")

        progress_cb(40, "Шаг 3/5: Разреженная реконструкция (SfM)...")
        self.sparse_reconstruction(database_path, image_path, sparse_path, progress_cb)
        if cancel_check(): raise InterruptedError("Отменено.")

        progress_cb(60, "Шаг 4/5: Ундисторция и подготовка к MVS...")
        self.image_undistortion(image_path, sparse_path, dense_path, progress_cb)
        if cancel_check(): raise InterruptedError("Отменено.")

        progress_cb(70, "Шаг 5a/5: Плотная стерео-реконструкция (PatchMatch)...")
        self.dense_reconstruction(dense_path, progress_cb)
        if cancel_check(): raise InterruptedError("Отменено.")

        progress_cb(85, "Шаг 5b/5: Слияние карт глубины → облако точек...")
        output_ply = dense_path / "fused.ply"
        self.stereo_fusion(dense_path, output_ply, progress_cb)

        progress_cb(100, f"✓ Готово! Облако точек: {output_ply}")
        return output_ply