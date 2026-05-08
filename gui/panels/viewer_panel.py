"""
gui/panels/viewer_panel.py
==========================
Интерактивный предпросмотр облака точек (sparse и dense).

Вращение:  зажать ЛКМ + перемещать мышь
Масштаб:   колёсико мыши
Сброс:     двойной клик

Отрисовка через numpy → QImage (без Open3D GUI, только o3d.io для чтения).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PyQt6.QtCore import Qt, QPoint, QThread, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QPixmap, QImage, QWheelEvent, QMouseEvent
from PyQt6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)


class RenderWorker(QThread):
    """Рендерит облако точек в numpy-изображение в фоне."""
    done  = pyqtSignal(object, object, object)  # img, pts_rotated, colors
    error = pyqtSignal(str)

    def __init__(self, ply_path: Path, width: int, height: int,
                 rot_x: float, rot_y: float, zoom: float):
        super().__init__()
        self._path  = ply_path
        self._w     = width
        self._h     = height
        self._rot_x = rot_x
        self._rot_y = rot_y
        self._zoom  = zoom

    def run(self):
        try:
            import open3d as o3d

            pcd = o3d.io.read_point_cloud(str(self._path))
            if len(pcd.points) == 0:
                self.error.emit("Облако точек пустое.")
                return

            pts = np.asarray(pcd.points, dtype=np.float64)
            # Центрируем
            pts -= pts.mean(axis=0)

            colors = (
                np.asarray(pcd.colors) if pcd.has_colors()
                else np.full((len(pts), 3), 0.7)
            )

            img = _render(pts, colors, self._w, self._h,
                          self._rot_x, self._rot_y, self._zoom)
            self.done.emit(img, pts, colors)

        except ImportError:
            self.error.emit("Open3D не установлен.\npip install open3d")
        except Exception as e:
            self.error.emit(str(e))


def _rot_matrix(rx: float, ry: float) -> np.ndarray:
    """Матрица поворота по осям X и Y (углы в радианах)."""
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    Rx = np.array([[1, 0,   0],
                   [0, cx, -sx],
                   [0, sx,  cx]])
    Ry = np.array([[ cy, 0, sy],
                   [  0, 1,  0],
                   [-sy, 0, cy]])
    return Rx @ Ry


def _render(pts: np.ndarray, colors: np.ndarray,
            w: int, h: int,
            rot_x: float, rot_y: float, zoom: float) -> np.ndarray:
    """Проецирует облако точек в RGB-изображение."""
    R    = _rot_matrix(rot_x, rot_y)
    rotd = (R @ pts.T).T

    x, z = rotd[:, 0], rotd[:, 1]
    depth = rotd[:, 2]

    margin = 0.05
    xr = x.max() - x.min() or 1.0
    zr = z.max() - z.min() or 1.0
    scale = zoom / max(xr, zr)

    cx_w, cy_h = w / 2, h / 2
    px = (x - x.mean()) * scale + cx_w
    py = (-(z - z.mean())) * scale + cy_h

    img = np.full((h, w, 3), 30, dtype=np.uint8)

    order = np.argsort(depth)
    ix = np.clip(px[order].astype(np.int32), 0, w - 1)
    iy = np.clip(py[order].astype(np.int32), 0, h - 1)
    col = np.clip((colors[order] * 255), 0, 255).astype(np.uint8)

    # Рисуем 2×2 точки для видимости
    for dx in range(2):
        for dy in range(2):
            nx = np.clip(ix + dx, 0, w - 1)
            ny = np.clip(iy + dy, 0, h - 1)
            img[ny, nx] = col

    return img


class PointCloudView(QLabel):
    """
    QLabel с интерактивным вращением облака точек.

    Вращение:  ЛКМ + drag
    Масштаб:   колёсико
    Сброс:     двойной клик
    """

    rotation_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            "background: #1a1a1a; border: 1px solid #333; border-radius: 4px;"
        )
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self.rot_x: float = math.radians(-20)
        self.rot_y: float = math.radians(30)
        self.zoom:  float = 0.0   # 0 → автоподбор в _render
        self._zoom_factor: float = 1.0  # пользовательский множитель

        self._drag_start: QPoint | None = None
        self._drag_rx0: float = 0.0
        self._drag_ry0: float = 0.0

        # Данные облака (после первого рендера)
        self._pts:    np.ndarray | None = None
        self._colors: np.ndarray | None = None

    # --- mouse events ---

    def mousePressEvent(self, e: QMouseEvent):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_start = e.pos()
            self._drag_rx0   = self.rot_x
            self._drag_ry0   = self.rot_y
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e: QMouseEvent):
        if self._drag_start is None or not (e.buttons() & Qt.MouseButton.LeftButton):
            return
        dx = e.pos().x() - self._drag_start.x()
        dy = e.pos().y() - self._drag_start.y()
        self.rot_y = self._drag_ry0 + math.radians(dx * 0.4)
        self.rot_x = self._drag_rx0 + math.radians(dy * 0.4)
        self.rotation_changed.emit()

    def mouseReleaseEvent(self, e: QMouseEvent):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_start = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, e: QMouseEvent):
        """Сброс вращения и масштаба."""
        self.rot_x = math.radians(-20)
        self.rot_y = math.radians(30)
        self._zoom_factor = 1.0
        self.rotation_changed.emit()

    def wheelEvent(self, e: QWheelEvent):
        delta = e.angleDelta().y()
        if delta > 0:
            self._zoom_factor *= 1.15
        else:
            self._zoom_factor = max(0.1, self._zoom_factor / 1.15)
        self.rotation_changed.emit()

    # --- rendering ---

    def effective_zoom(self) -> float:
        """Возвращает zoom с учётом размера виджета и пользовательского масштаба."""
        w = max(self.width(), 200)
        h = max(self.height(), 200)
        base = min(w, h) * 0.85
        return base * self._zoom_factor

    def show_numpy(self, img: np.ndarray) -> None:
        h, w, ch = img.shape
        qi = QImage(img.data, w, h, w * ch, QImage.Format.Format_RGB888)
        px = QPixmap.fromImage(qi)
        self.setPixmap(
            px.scaled(self.width(), self.height(),
                      Qt.AspectRatioMode.KeepAspectRatio,
                      Qt.TransformationMode.FastTransformation)
        )

    def render_from_cache(self) -> np.ndarray | None:
        """Быстрый рендер из кешированных точек (без I/O)."""
        if self._pts is None:
            return None
        w = max(self.width(), 200)
        h = max(self.height(), 200)
        return _render(self._pts, self._colors, w, h,
                       self.rot_x, self._adjust_ry(), self.effective_zoom())

    def _adjust_ry(self) -> float:
        return self.rot_y


class ViewerPanel(QWidget):
    """Панель предпросмотра облака точек с интерактивным вращением."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._project = None
        self._worker: RenderWorker | None = None
        self._ply_path: Path | None = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Заголовок
        header = QHBoxLayout()
        lbl = QLabel("Предпросмотр 3D")
        lbl.setStyleSheet("font-weight: bold; color: #ccc; font-size: 11px;")
        header.addWidget(lbl)
        header.addStretch()

        self._combo = QComboBox()
        self._combo.addItems(["Разреженное (SfM)", "Плотное (MVS)"])
        self._combo.setFixedWidth(160)
        self._combo.setStyleSheet("font-size: 10px;")
        self._combo.currentIndexChanged.connect(self._refresh)
        header.addWidget(self._combo)

        btn_refresh = QPushButton("↻")
        btn_refresh.setFixedSize(24, 24)
        btn_refresh.setToolTip("Обновить")
        btn_refresh.clicked.connect(self._refresh)
        header.addWidget(btn_refresh)
        layout.addLayout(header)

        # Интерактивный вид
        self._view = PointCloudView()
        self._view.setText(
            "Нет данных для отображения.\n"
            "Запустите реконструкцию.\n\n"
            "🖱 Drag — вращение\n"
            "🖱 Колёсико — масштаб\n"
            "🖱 2×клик — сброс"
        )
        self._view.rotation_changed.connect(self._on_rotation_changed)
        layout.addWidget(self._view, stretch=1)

        # Подсказка
        hint = QLabel("Drag: вращение  |  Колёсико: масштаб  |  2×клик: сброс")
        hint.setStyleSheet("color: #555; font-size: 9px;")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)

        # Статус
        self._status = QLabel("")
        self._status.setStyleSheet("color: #666; font-size: 10px;")
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._status)

        self.setMinimumHeight(200)

    # ------------------------------------------------------------------

    def set_project(self, project) -> None:
        self._project = project
        self._view._pts = None
        self._refresh()

    def _refresh(self) -> None:
        if not self._project:
            self._view.setText("Нет активного проекта.")
            return

        use_dense = self._combo.currentIndex() == 1

        if use_dense:
            ply = self._project.dense_dir / "fused.ply"
            if not ply.exists():
                self._view.setText("Плотное облако не готово.\nЗапустите этап MVS.")
                return
        else:
            ply = self._find_sparse_ply()
            if ply is None:
                self._view.setText("Разреженное облако не готово.\nЗапустите этап SfM.")
                return

        self._ply_path = ply
        self._view._pts = None  # сбрасываем кеш при смене файла
        self._start_render()

    def _start_render(self) -> None:
        if self._ply_path is None:
            return
        if self._worker and self._worker.isRunning():
            self._worker.terminate()
            self._worker.wait(500)

        self._view.setText("⏳ Загрузка облака точек…")
        self._status.setText(str(self._ply_path))

        w = max(self._view.width(), 400)
        h = max(self._view.height(), 300)

        self._worker = RenderWorker(
            self._ply_path, w, h,
            self._view.rot_x, self._view.rot_y,
            self._view.effective_zoom()
        )
        self._worker.done.connect(self._on_rendered)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    @pyqtSlot()
    def _on_rotation_changed(self) -> None:
        """Быстрый рендер из кеша при вращении/масштабировании."""
        img = self._view.render_from_cache()
        if img is not None:
            self._view.show_numpy(img)
        else:
            # Нет кеша — надо перезагрузить с диска
            self._start_render()

    @pyqtSlot(object, object, object)
    def _on_rendered(self, img, pts, colors) -> None:
        # Сохраняем точки в кеш вида
        self._view._pts    = pts
        self._view._colors = colors
        self._view.show_numpy(img)

    @pyqtSlot(str)
    def _on_error(self, msg: str) -> None:
        self._view.setText(f"⚠ {msg}")

    # ------------------------------------------------------------------

    def _find_sparse_ply(self) -> Path | None:
        sparse_dir = self._project.sparse_dir
        if not sparse_dir.exists():
            return None
        for ply in sparse_dir.rglob("*.ply"):
            return ply
        model_dirs = sorted([d for d in sparse_dir.iterdir() if d.is_dir()])
        if not model_dirs:
            return None
        out_ply = sparse_dir / "sparse_preview.ply"
        try:
            self._export_sparse_ply(model_dirs[0], out_ply)
            return out_ply if out_ply.exists() else None
        except Exception:
            return None

    def _export_sparse_ply(self, model_dir: Path, out_ply: Path) -> None:
        import struct
        import open3d as o3d

        points3d_bin = model_dir / "points3D.bin"
        if not points3d_bin.exists():
            return
        points, colors = [], []
        with open(points3d_bin, "rb") as f:
            num_points = struct.unpack("<Q", f.read(8))[0]
            for _ in range(num_points):
                struct.unpack("<Q", f.read(8))
                xyz = struct.unpack("<ddd", f.read(24))
                rgb = struct.unpack("<BBB", f.read(3))
                struct.unpack("<d", f.read(8))
                track_length = struct.unpack("<Q", f.read(8))[0]
                f.read(8 * track_length)
                points.append(xyz)
                colors.append([c / 255.0 for c in rgb])

        if not points:
            return
        pcd = o3d.geometry.PointCloud()
        pcd.points = o3d.utility.Vector3dVector(np.array(points))
        pcd.colors = o3d.utility.Vector3dVector(np.array(colors))
        o3d.io.write_point_cloud(str(out_ply), pcd)