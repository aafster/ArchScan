"""
core/config_manager.py
======================
Singleton-менеджер конфигурации (упрощённый).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Callable


class ConfigManager:
    _instance: "ConfigManager | None" = None
    _lock = threading.RLock()

    def __init__(self, config_path: str):
        self._path = Path(config_path).expanduser().resolve()
        self._data: dict = {}
        self._callbacks: list[Callable[[dict], None]] = []
        self._rlock = threading.RLock()
        self._load()

    @classmethod
    def instance(cls, config_path: str | None = None) -> "ConfigManager":
        with cls._lock:
            if cls._instance is None:
                if config_path is None:
                    raise RuntimeError("ConfigManager не инициализирован.")
                cls._instance = cls(config_path)
            return cls._instance

    def _load(self) -> None:
        if not self._path.exists():
            raise FileNotFoundError(f"Конфиг не найден: {self._path}")
        with open(self._path, encoding="utf-8") as f:
            with self._rlock:
                self._data = json.load(f)

    def reload(self) -> None:
        self._load()
        self._notify()

    def save(self) -> None:
        with self._rlock:
            data_copy = dict(self._data)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(data_copy, f, ensure_ascii=False, indent=2)

    def get(self, dot_path: str, default: Any = None) -> Any:
        with self._rlock:
            node = self._data
            for key in dot_path.split("."):
                if not isinstance(node, dict) or key not in node:
                    return default
                node = node[key]
            return node

    def set(self, dot_path: str, value: Any, *, auto_save: bool = False) -> None:
        keys = dot_path.split(".")
        with self._rlock:
            node = self._data
            for key in keys[:-1]:
                if key not in node or not isinstance(node[key], dict):
                    node[key] = {}
                node = node[key]
            node[keys[-1]] = value
        if auto_save:
            self.save()
        self._notify()

    @property
    def projects_dir(self) -> Path:
        return Path(self.get("app.projects_dir", "~/building_3d_projects")).expanduser().resolve()

    @property
    def colmap_exe_dir(self) -> Path:
        """Путь к папке с бинарниками COLMAP."""
        raw = self.get("colmap.exe_dir", "colmap")
        p = Path(raw)
        if not p.is_absolute():
            # Относительно директории main.py
            p = Path(__file__).parent.parent / raw
        return p.resolve()

    def subscribe(self, callback: Callable[[dict], None]) -> None:
        with self._rlock:
            self._callbacks.append(callback)

    def _notify(self) -> None:
        with self._rlock:
            callbacks = list(self._callbacks)
            data_copy = dict(self._data)
        for cb in callbacks:
            try:
                cb(data_copy)
            except Exception:
                pass