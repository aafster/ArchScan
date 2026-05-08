"""
main.py
=======
Точка входа приложения 3D-реконструкции зданий.

Запуск:
    python main.py

Требования:
    pip install PyQt6 open3d
    + COLMAP в папке colmap/ рядом с main.py (или в системном PATH)
"""

from __future__ import annotations

import sys
import os
from pathlib import Path

# Добавляем корень проекта в sys.path
ROOT = Path(__file__).parent.resolve()
sys.path.insert(0, str(ROOT))


def _check_deps() -> None:
    """Проверка критичных зависимостей перед запуском."""
    missing = []
    try:
        import PyQt6
    except ImportError:
        missing.append("PyQt6  (pip install PyQt6)")
    if missing:
        print("❌ Отсутствуют зависимости:\n" + "\n".join(f"  • {m}" for m in missing))
        sys.exit(1)


def main() -> None:
    _check_deps()

    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt

    # HiDPI
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("3D Building Reconstruction")
    app.setApplicationVersion("2.0")
    app.setOrganizationName("Building3D")

    # Инициализация конфига
    config_path = ROOT / "config.json"
    if not config_path.exists():
        _create_default_config(config_path)

    from core.config_manager import ConfigManager
    cfg = ConfigManager.instance(str(config_path))

    # Инициализация логгера
    from utils.logger import AppLogger, install_qt_message_handler
    log_dir = Path(cfg.get("app.log_dir", str(ROOT / "logs")))
    AppLogger.initialize(log_dir=str(log_dir), level=cfg.get("app.log_level", "INFO"))
    install_qt_message_handler()

    from utils.logger import get_logger
    log = get_logger("main")
    log.info("Запуск приложения v2.0")

    # База данных
    db_path = Path(cfg.get("app.db_path", str(ROOT / "app.db")))
    from db.database import Database
    db = Database(str(db_path))

    # Главное окно
    from gui.main_window import MainWindow
    window = MainWindow(cfg, db)
    window.show()

    log.info("Главное окно отображено.")
    sys.exit(app.exec())


def _create_default_config(path: Path) -> None:
    """Создаёт config.json с настройками по умолчанию."""
    import json
    default = {
        "app": {
            "projects_dir": "~/building_3d_projects",
            "log_dir":      "logs",
            "db_path":      "app.db",
            "log_level":    "INFO"
        },
        "colmap": {
            "exe_dir":         "colmap",
            "use_gpu":         True,
            "camera_model":    "SIMPLE_RADIAL",
            "vocab_tree_path": ""
        },
        "reconstruction": {
            "quality":          "high",
            "min_num_matches":  15
        },
        "export": {
            "voxel_size":        0.0,
            "remove_outliers":   True,
            "estimate_normals":  True,
            "normal_radius":     0.1,
            "normal_max_nn":     30
        }
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(default, f, ensure_ascii=False, indent=2)
    print(f"✅ Создан config.json: {path}")


if __name__ == "__main__":
    main()