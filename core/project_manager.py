"""
core/project_manager.py
=======================
Управление проектами реконструкции.

ИСПРАВЛЕНИЕ: add_images() теперь конвертирует все изображения в 8-bit RGB JPEG
перед копированием, чтобы избежать COLMAP BITMAP_ERROR на PNG с альфа-каналом,
16-bit, CMYK и других форматах, которые COLMAP не поддерживает.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.config_manager import ConfigManager


@dataclass
class ProjectMeta:
    name: str
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    description: str = ""
    image_count: int = 0

    stage_feature_extraction: bool = False
    stage_matching:           bool = False
    stage_sparse:             bool = False
    stage_dense:              bool = False

    stats: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ProjectMeta":
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in known})


class Project:
    SUBDIRS = ["images", "colmap", "colmap/sparse", "colmap/dense", "export"]

    def __init__(self, project_dir: Path, meta: ProjectMeta):
        self._dir = project_dir.resolve()
        self.meta = meta

    @property
    def dir(self) -> Path:
        return self._dir

    @property
    def meta_file(self) -> Path:
        return self._dir / "project.json"

    @property
    def images_dir(self) -> Path:
        return self._dir / "images"

    @property
    def colmap_dir(self) -> Path:
        return self._dir / "colmap"

    @property
    def sparse_dir(self) -> Path:
        return self._dir / "colmap" / "sparse"

    @property
    def dense_dir(self) -> Path:
        return self._dir / "colmap" / "dense"

    @property
    def export_dir(self) -> Path:
        return self._dir / "export"

    def image_paths(self) -> list[Path]:
        exts = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
        return sorted(p for p in self.images_dir.iterdir() if p.suffix.lower() in exts)

    def save_meta(self) -> None:
        self.meta.updated_at = datetime.now().isoformat()
        with open(self.meta_file, "w", encoding="utf-8") as f:
            json.dump(self.meta.to_dict(), f, ensure_ascii=False, indent=2)

    def mark_stage(self, stage: str, value: bool = True) -> None:
        attr = f"stage_{stage}"
        if hasattr(self.meta, attr):
            setattr(self.meta, attr, value)
            self.save_meta()

    def has_sparse(self) -> bool:
        p = self.sparse_dir / "0"
        return p.is_dir() and any(p.iterdir())

    def has_dense(self) -> bool:
        return (self.dense_dir / "fused.ply").exists()

    def __repr__(self) -> str:
        return f"<Project '{self.meta.name}' dir={self._dir}>"


def _convert_to_colmap_jpeg(src: Path, dest_dir: Path) -> Path | None:
    """
    Конвертирует изображение в 8-bit RGB JPEG, понятный COLMAP.
    Возвращает путь к сохранённому файлу или None при ошибке.

    Почему JPEG, а не PNG:
      - COLMAP на Windows имеет проблемы с 16-bit PNG, RGBA PNG, PNG с метаданными.
      - JPEG 8-bit RGB гарантированно читается COLMAP на всех платформах.
      - Качество 95 — потери минимальны для фотограмметрии.
    """
    try:
        from PIL import Image
    except ImportError:
        # Pillow не установлен — копируем как есть (старое поведение)
        dest = dest_dir / src.name
        if not dest.exists():
            shutil.copy2(src, dest)
        return dest

    try:
        with Image.open(src) as img:
            # Конвертируем в RGB (убираем альфа-канал, CMYK, 16-bit и т.д.)
            if img.mode != "RGB":
                img = img.convert("RGB")

            # Всегда сохраняем как JPEG с именем stem + .jpg
            dest_name = src.stem + ".jpg"
            dest = dest_dir / dest_name

            # Избегаем перезаписи если уже есть файл с таким именем
            counter = 1
            while dest.exists():
                dest = dest_dir / f"{src.stem}_{counter}.jpg"
                counter += 1

            img.save(str(dest), "JPEG", quality=95, optimize=True)
            return dest
    except Exception as e:
        print(f"[ProjectManager] Не удалось конвертировать {src.name}: {e}")
        # Fallback: копируем оригинал
        try:
            dest = dest_dir / src.name
            if not dest.exists():
                shutil.copy2(src, dest)
            return dest
        except Exception:
            return None


class ProjectManager:
    def __init__(self, config: ConfigManager):
        self._cfg = config
        self._current: Optional[Project] = None

    def create_project(
        self,
        name: str,
        project_dir: str | Path | None = None,
        description: str = "",
        image_paths: list[str | Path] | None = None,
    ) -> Project:
        if project_dir is None:
            base = self._cfg.projects_dir
            safe = _safe_dirname(name)
            project_dir = base / safe
            idx = 1
            while project_dir.exists():
                project_dir = base / f"{safe}_{idx}"
                idx += 1

        project_dir = Path(project_dir).expanduser().resolve()
        project_dir.mkdir(parents=True, exist_ok=True)
        for sub in Project.SUBDIRS:
            (project_dir / sub).mkdir(parents=True, exist_ok=True)

        meta = ProjectMeta(name=name, description=description)

        if image_paths:
            copied = 0
            for src in image_paths:
                src = Path(src)
                if src.is_file():
                    result = _convert_to_colmap_jpeg(src, project_dir / "images")
                    if result:
                        copied += 1
            meta.image_count = copied

        project = Project(project_dir, meta)
        project.save_meta()
        self._current = project
        return project

    def load_project(self, project_dir: str | Path) -> Project:
        project_dir = Path(project_dir).expanduser().resolve()
        meta_file = project_dir / "project.json"
        if not meta_file.exists():
            raise FileNotFoundError(f"project.json не найден: {project_dir}")
        with open(meta_file, encoding="utf-8") as f:
            raw = json.load(f)
        meta = ProjectMeta.from_dict(raw)
        for sub in Project.SUBDIRS:
            (project_dir / sub).mkdir(parents=True, exist_ok=True)
        project = Project(project_dir, meta)
        self._current = project
        return project

    def add_images(
        self, project: Project, image_paths: list[str | Path]
    ) -> int:
        """
        Добавляет изображения в проект, конвертируя их в 8-bit RGB JPEG
        для совместимости с COLMAP.
        """
        added = 0
        for src in image_paths:
            src = Path(src)
            if not src.is_file():
                continue
            result = _convert_to_colmap_jpeg(src, project.images_dir)
            if result:
                added += 1
        project.meta.image_count = len(project.image_paths())
        project.save_meta()
        return added

    @property
    def current(self) -> Optional[Project]:
        return self._current

    def close(self) -> None:
        self._current = None

    def delete_project(self, project: Project, *, confirm: bool = True) -> None:
        if not confirm:
            raise RuntimeError("Передайте confirm=True для удаления.")
        if project.dir.exists():
            shutil.rmtree(project.dir)
        if self._current is project:
            self._current = None

    def list_projects(self) -> list[dict]:
        projects_dir = self._cfg.projects_dir
        results = []
        if not projects_dir.exists():
            return results
        for entry in sorted(projects_dir.iterdir()):
            meta_file = entry / "project.json"
            if entry.is_dir() and meta_file.exists():
                try:
                    with open(meta_file, encoding="utf-8") as f:
                        raw = json.load(f)
                    raw["_path"] = str(entry)
                    results.append(raw)
                except Exception:
                    pass
        return results


def _safe_dirname(name: str) -> str:
    safe = re.sub(r'[\\/:*?"<>|]', "_", name).strip(" .")
    return safe or "project"


def _ts() -> str:
    return datetime.now().strftime("%H%M%S%f")[:9]