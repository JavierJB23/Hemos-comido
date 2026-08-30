from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from .config import db_path, log_path
from .import_service import ImportService
from .logging_setup import configure_logging
from .repository import RecipeRepository
from .ui import MainWindow


def run() -> int:
    logger = configure_logging(log_path())
    logger.info("Arranque del programa | HEMOS COMIDO v0.1 BLOCK 01 BUILD 01")

    def excepthook(exc_type, exc_value, exc_tb):
        logger.critical("Error no controlado", exc_info=(exc_type, exc_value, exc_tb))
        try:
            QMessageBox.critical(None, "Hemos Comido", f"Se produjo un error inesperado.\n\nConsulta: {log_path()}")
        except Exception:
            pass

    sys.excepthook = excepthook
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Hemos Comido")
    try:
        repository = RecipeRepository(db_path(), logger)
        service = ImportService(repository, logger)
        window = MainWindow(repository, service, logger)
        window.show()
        return app.exec()
    except Exception as exc:
        logger.exception("No se pudo iniciar la aplicación: %s", exc)
        QMessageBox.critical(None, "Hemos Comido", f"No se pudo iniciar la aplicación.\n\n{exc}\n\nConsulta: {log_path()}")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
