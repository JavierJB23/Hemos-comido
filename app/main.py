from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from .dialogs import QMessageBox
from .branding import apply_application_branding, configure_windows_app_id
from .classification import RecipeClassifier
from .config import db_path, log_path
from .import_service import ImportService
from .logging_setup import configure_logging
from .planning_repository import SQLiteActiveWeeklyPlanRepository, SQLiteRecipeCatalogRepository
from .planning_service import WeeklyPlanningService
from .repository import RecipeRepository
from .scoring import WeekScorer
from .pantry_catalog import PantryCatalog
from .shopping_repository import SQLiteActivePlanPantryRepository, SQLiteShoppingIngredientRepository
from .shopping_service import PantryService, ShoppingApplicationService, ShoppingListService, ShoppingRequirementService
from .ui import MainWindow
from .weekly_generator import WeeklyPlanGenerator


def run() -> int:
    logger = configure_logging(log_path())
    logger.info("Arranque del programa | HEMOS COMIDO v0.1 BLOCK 10 BUILD01")

    def excepthook(exc_type, exc_value, exc_tb):
        logger.critical("Error no controlado", exc_info=(exc_type, exc_value, exc_tb))
        try:
            QMessageBox.critical(None, "Hemos Comido", f"Se produjo un error inesperado.\n\nConsulta: {log_path()}")
        except Exception:
            pass

    sys.excepthook = excepthook
    configure_windows_app_id(logger)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Hemos Comido")
    app.setApplicationDisplayName("Hemos Comido")
    apply_application_branding(app, logger)
    try:
        path = db_path()
        from .culinary import catalog
        from .shopping_repository import backup_before_block10
        catalog()
        backup_before_block10(path)
        repository = RecipeRepository(path, logger)
        import_service = ImportService(repository, logger)

        recipe_catalog = SQLiteRecipeCatalogRepository(path)
        active_plan_repository = SQLiteActiveWeeklyPlanRepository(path, logger)
        classifier = RecipeClassifier()
        generator = WeeklyPlanGenerator(WeekScorer())
        planning_service = WeeklyPlanningService(
            recipe_catalog,
            active_plan_repository,
            classifier,
            generator,
            logger,
        )

        shopping_requirement_service = ShoppingRequirementService(
            SQLiteShoppingIngredientRepository(path),
            PantryCatalog(),
            logger,
        )
        pantry_service = PantryService(SQLiteActivePlanPantryRepository(path, logger), logger)
        shopping_service = ShoppingApplicationService(
            active_plan_repository,
            shopping_requirement_service,
            pantry_service,
            ShoppingListService(),
            logger,
        )

        window = MainWindow(repository, import_service, planning_service, shopping_service, logger)
        from .peer_sync import SyncStore
        from .peer_sync_ui import SyncController
        window.sync_controller = SyncController(window, SyncStore(path, logger), logger)
        window.show()
        window.start_fade_in()
        try:
            return app.exec()
        finally:
            window.sync_controller.close()
            window.library_page.close_mobile()
    except Exception as exc:
        logger.exception("No se pudo iniciar la aplicación: %s", exc)
        QMessageBox.critical(None, "Hemos Comido", f"No se pudo iniciar la aplicación.\n\n{exc}\n\nConsulta: {log_path()}")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
