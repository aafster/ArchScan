"""
export/ply_exporter.py
=======================
Экспорт / постобработка облака точек через Open3D.

После COLMAP fused.ply уже является хорошим облаком,
но мы предлагаем опциональный:
  • Voxel downsampling (уменьшение числа точек)
  • Statistical Outlier Removal (удаление шума)
  • Оценка нормалей
  • Сохранение в PLY / PCD / XYZ
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import numpy as np

ProgressCb = Callable[[int, str], None]


class PointCloudExporter:
    """
    Постобработка и экспорт облака точек.

    Args:
        voxel_size:          0 → не делать downsampling.
        remove_outliers:     Удалять статистические выбросы.
        nb_neighbors:        Соседей для Statistical OR.
        std_ratio:           Порог std для Statistical OR.
        estimate_normals:    Оценивать нормали.
        normal_radius:       Радиус для нормалей.
        normal_max_nn:       Макс. соседей для нормалей.
    """

    def __init__(
        self,
        voxel_size: float = 0.0,
        remove_outliers: bool = True,
        nb_neighbors: int = 20,
        std_ratio: float = 2.0,
        estimate_normals: bool = True,
        normal_radius: float = 0.1,
        normal_max_nn: int = 30,
    ):
        self.voxel_size = voxel_size
        self.remove_outliers = remove_outliers
        self.nb_neighbors = nb_neighbors
        self.std_ratio = std_ratio
        self.estimate_normals = estimate_normals
        self.normal_radius = normal_radius
        self.normal_max_nn = normal_max_nn

    def process_and_export(
        self,
        input_ply: Path,
        output_path: Path,
        fmt: str = "ply",
        write_ascii: bool = False,
        progress_cb: ProgressCb = lambda p, m: None,
    ) -> Path:
        """
        Загружает fused.ply, обрабатывает, сохраняет.

        Args:
            input_ply:   Входной PLY (обычно fused.ply от COLMAP).
            output_path: Путь для сохранения.
            fmt:         'ply' | 'pcd' | 'xyz'
            write_ascii: Только для PLY.

        Returns:
            output_path
        """
        import open3d as o3d

        progress_cb(5, f"Загрузка {input_ply.name}…")
        pcd = o3d.io.read_point_cloud(str(input_ply))
        n_before = len(pcd.points)
        progress_cb(10, f"Загружено {n_before:,} точек.")

        if n_before == 0:
            raise ValueError("Облако точек пустое.")

        # Voxel downsampling
        if self.voxel_size > 0:
            progress_cb(20, f"Voxel downsampling (size={self.voxel_size})…")
            pcd = pcd.voxel_down_sample(self.voxel_size)
            progress_cb(35, f"После downsampling: {len(pcd.points):,} точек.")

        # Statistical outlier removal
        if self.remove_outliers:
            progress_cb(40, "Удаление выбросов…")
            pcd, _ = pcd.remove_statistical_outlier(
                nb_neighbors=self.nb_neighbors,
                std_ratio=self.std_ratio,
            )
            progress_cb(55, f"После фильтрации: {len(pcd.points):,} точек.")

        # Нормали
        if self.estimate_normals:
            progress_cb(60, "Оценка нормалей…")
            pcd.estimate_normals(
                search_param=o3d.geometry.KDTreeSearchParamHybrid(
                    radius=self.normal_radius,
                    max_nn=self.normal_max_nn,
                )
            )
            pcd.orient_normals_towards_camera_location(pcd.get_center())
            progress_cb(75, "Нормали оценены.")

        # Сохранение
        output_path.parent.mkdir(parents=True, exist_ok=True)
        progress_cb(80, f"Сохранение → {output_path.name}…")

        if fmt == "ply":
            o3d.io.write_point_cloud(str(output_path), pcd, write_ascii=write_ascii)
        elif fmt == "pcd":
            o3d.io.write_point_cloud(str(output_path), pcd)
        elif fmt == "xyz":
            pts = np.asarray(pcd.points)
            header = "x y z"
            if pcd.has_colors():
                cols = (np.asarray(pcd.colors) * 255).astype(int)
                data = np.hstack([pts, cols])
                header += " r g b"
            else:
                data = pts
            np.savetxt(str(output_path), data, header=header, comments="")
        else:
            raise ValueError(f"Неизвестный формат: {fmt}")

        n_after = len(pcd.points)
        size_mb = output_path.stat().st_size / 1024 / 1024
        reduction = (1 - n_after / n_before) * 100 if n_before else 0
        progress_cb(
            100,
            f"Сохранено: {output_path.name} "
            f"({n_after:,} точек, −{reduction:.1f}%, {size_mb:.1f} МБ)"
        )
        return output_path

    def get_stats(self, ply_path: Path) -> dict:
        """Статистика облака без обработки."""
        import open3d as o3d
        pcd = o3d.io.read_point_cloud(str(ply_path))
        bb = pcd.get_axis_aligned_bounding_box()
        return {
            "n_points": len(pcd.points),
            "has_colors": pcd.has_colors(),
            "has_normals": pcd.has_normals(),
            "bbox_min": np.asarray(bb.min_bound).tolist(),
            "bbox_max": np.asarray(bb.max_bound).tolist(),
            "center": np.asarray(pcd.get_center()).tolist(),
            "size_mb": ply_path.stat().st_size / 1024 / 1024,
        }