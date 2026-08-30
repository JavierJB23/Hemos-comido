from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal

from PySide6.QtCore import QEasingCurve, QDate, QPropertyAnimation, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QDateEdit,
)

from .config import db_path, log_path
from .import_service import ImportService
from .models import ImportAnalysis, MealType
from .planning_models import WeeklyPlan
from .planning_service import WeeklyPlanningService
from .repository import RecipeRepository
from .resources import resource_path
from .weekly_generator import GenerationError


OLIVE = "#4d563c"
TERRACOTTA = "#c96f3a"
CREAM = "#f7f1e7"
CARD = "#fffaf2"
TEXT = "#3f4635"

DAY_NAMES_ES = (
    "LUNES",
    "MARTES",
    "MIÉRCOLES",
    "JUEVES",
    "VIERNES",
    "SÁBADO",
    "DOMINGO",
)


def _display_number(value) -> str:
    d = Decimal(str(value))
    return format(d.normalize(), "f") if d else "0"


def _qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


class ImportPreviewDialog(QDialog):
    def __init__(self, analysis: ImportAnalysis, parent=None):
        super().__init__(parent)
        self.setWindowTitle("HEMOS PENSADO — Vista previa")
        self.resize(620, 430)
        layout = QVBoxLayout(self)
        title = QLabel("Resultado previsto de la importación")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)
        layout.addWidget(QLabel(
            f"{len(analysis.new_recipes)} recetas nuevas\n"
            f"{len(analysis.unchanged_recipes)} recetas sin cambios\n"
            f"{len(analysis.updated_recipes)} recetas actualizadas\n"
            f"{sum(i.level == 'ERROR' for i in analysis.issues)} errores"
        ))

        if analysis.issues:
            issue_table = QTableWidget(len(analysis.issues), 4)
            issue_table.setHorizontalHeaderLabels(["Tipo", "Fila", "Receta", "Problema"])
            issue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            for r, issue in enumerate(analysis.issues):
                issue_table.setItem(r, 0, QTableWidgetItem(issue.meal_type.value if issue.meal_type else "-"))
                issue_table.setItem(r, 1, QTableWidgetItem(str(issue.row or "-")))
                issue_table.setItem(r, 2, QTableWidgetItem(issue.recipe_name or "-"))
                issue_table.setItem(r, 3, QTableWidgetItem(issue.message))
            issue_table.horizontalHeader().setStretchLastSection(True)
            layout.addWidget(issue_table)

        if analysis.has_errors:
            warning = QLabel("La importación contiene errores y no se modificará la base de datos.")
            warning.setWordWrap(True)
            warning.setStyleSheet("font-weight: 600;")
            layout.addWidget(warning)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)
        else:
            info = QLabel("Nada se escribirá en SQLite hasta que pulses Confirmar.")
            info.setWordWrap(True)
            layout.addWidget(info)
            buttons = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
            )
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Confirmar")
            buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)


class RecipeTable(QTableWidget):
    def __init__(self, meal_type: MealType, parent=None):
        super().__init__(0, 3, parent)
        self.meal_type = meal_type
        self.setHorizontalHeaderLabels(["Receta", "Kcal", "Ingredientes"])
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(False)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

    def populate(self, rows: list[dict]):
        self.setRowCount(len(rows))
        for r, recipe in enumerate(rows):
            name_item = QTableWidgetItem(recipe["name"])
            name_item.setData(Qt.ItemDataRole.UserRole, recipe["id"])
            self.setItem(r, 0, name_item)
            self.setItem(r, 1, QTableWidgetItem(_display_number(recipe["kcal"])))
            self.setItem(r, 2, QTableWidgetItem(str(recipe["ingredient_count"])))
        self.clearSelection()

    def selected_recipe_id(self) -> int | None:
        rows = self.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.item(rows[0].row(), 0)
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else None


class RecipeLibraryPage(QWidget):
    back_requested = Signal()

    def __init__(self, repository: RecipeRepository, service: ImportService, logger: logging.Logger, parent=None):
        super().__init__(parent)
        self.repository = repository
        self.service = service
        self.logger = logger
        self.setStyleSheet(f"background: {CREAM}; color: {TEXT};")

        main = QVBoxLayout(self)
        main.setContentsMargins(24, 20, 24, 18)
        header = QHBoxLayout()
        back = QPushButton("← INICIO")
        back.clicked.connect(lambda: self.back_requested.emit())
        back.setMinimumHeight(38)
        header.addWidget(back)
        brand = QLabel("HEMOS PENSADO")
        brand.setStyleSheet(f"font-size: 26px; font-weight: 700; color: {OLIVE};")
        header.addWidget(brand)
        header.addStretch()
        self.import_button = QPushButton("HEMOS PENSADO")
        self.import_button.setMinimumHeight(40)
        self.import_button.clicked.connect(self.choose_excel)
        header.addWidget(self.import_button)
        main.addLayout(header)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        main.addWidget(separator)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.tabs = QTabWidget()
        self.tables = {
            MealType.COMIDA: RecipeTable(MealType.COMIDA),
            MealType.CENA: RecipeTable(MealType.CENA),
        }
        for meal_type, table in self.tables.items():
            table.itemSelectionChanged.connect(self.show_selected_recipe)
            self.tabs.addTab(table, meal_type.value)
        splitter.addWidget(self.tabs)

        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        self.detail_title = QLabel("Selecciona una receta para ver sus ingredientes")
        self.detail_title.setWordWrap(True)
        self.detail_title.setStyleSheet("font-size: 17px; font-weight: 600;")
        detail_layout.addWidget(self.detail_title)
        self.detail_meta = QLabel("")
        detail_layout.addWidget(self.detail_meta)
        self.ingredient_table = QTableWidget(0, 4)
        self.ingredient_table.setHorizontalHeaderLabels(["Ingrediente", "Cantidad", "Unidad", "Raw text"])
        self.ingredient_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ingredient_table.verticalHeader().setVisible(False)
        self.ingredient_table.horizontalHeader().setStretchLastSection(True)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        detail_layout.addWidget(self.ingredient_table)
        splitter.addWidget(detail)
        splitter.setSizes([520, 580])
        main.addWidget(splitter, 1)

        self.status = QLabel(f"Base de datos: {db_path()}\nLog: {log_path()}")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("font-size: 11px;")
        main.addWidget(self.status)
        self.refresh_library()

    def refresh_library(self):
        for idx, meal_type in enumerate((MealType.COMIDA, MealType.CENA)):
            rows = self.repository.list_recipes(meal_type)
            self.tables[meal_type].populate(rows)
            self.tabs.setTabText(idx, f"{meal_type.value} ({len(rows)})")
        self.detail_title.setText("Selecciona una receta para ver sus ingredientes")
        self.detail_meta.setText("")
        self.ingredient_table.setRowCount(0)

    def choose_excel(self):
        path, _ = QFileDialog.getOpenFileName(self, "Seleccionar Excel de recetas", "", "Excel (*.xlsx)")
        if not path:
            return
        try:
            analysis = self.service.analyze(path)
            preview = ImportPreviewDialog(analysis, self)
            accepted = preview.exec() == QDialog.DialogCode.Accepted
            if analysis.has_errors:
                self.logger.info("Importación no aplicada por errores")
                return
            if not accepted:
                self.logger.info("Importación cancelada por el usuario")
                return
            self.logger.info("Importación confirmada por el usuario")
            self.service.apply(analysis)
            self.refresh_library()
            QMessageBox.information(
                self,
                "HEMOS PENSADO",
                f"Importación completada.\n\n"
                f"Nuevas: {len(analysis.new_recipes)}\n"
                f"Sin cambios: {len(analysis.unchanged_recipes)}\n"
                f"Actualizadas: {len(analysis.updated_recipes)}",
            )
        except Exception as exc:
            self.logger.exception("Error durante HEMOS PENSADO: %s", exc)
            QMessageBox.critical(self, "HEMOS PENSADO", f"No se pudo completar la importación.\n\n{exc}")

    def show_selected_recipe(self):
        sender = self.sender()
        if not isinstance(sender, RecipeTable):
            return
        rid = sender.selected_recipe_id()
        if rid is None:
            return
        data = self.repository.get_recipe(rid)
        if data is None:
            return
        recipe, ingredients = data
        self.detail_title.setText(recipe["name"])
        self.detail_meta.setText(f"{recipe['meal_type']} · {_display_number(recipe['kcal'])} kcal")
        self.ingredient_table.setRowCount(len(ingredients))
        for r, ing in enumerate(ingredients):
            self.ingredient_table.setItem(r, 0, QTableWidgetItem(ing["name"]))
            self.ingredient_table.setItem(r, 1, QTableWidgetItem(ing["quantity_value"] or "—"))
            self.ingredient_table.setItem(r, 2, QTableWidgetItem(ing["unit_normalized"] or "—"))
            self.ingredient_table.setItem(r, 3, QTableWidgetItem(ing["raw_text"]))


class HomePage(QWidget):
    weekly_requested = Signal()
    library_requested = Signal()
    exit_requested = Signal()

    SOURCE_WIDTH = 1664.0
    SOURCE_HEIGHT = 936.0
    RECTS = {
        "weekly": QRectF(260, 351, 355, 240),
        "biweekly": QRectF(642, 351, 357, 240),
        "monthly": QRectF(1029, 351, 357, 240),
        "library": QRectF(356, 638, 393, 137),
        "exit": QRectF(887, 638, 391, 137),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._background = QPixmap(str(resource_path("assets/Portada.png")))
        self.setMinimumSize(900, 560)

        self.weekly_button = self._button("SEMANAL")
        self.biweekly_button = self._button("BISEMANAL")
        self.monthly_button = self._button("MENSUAL")
        self.library_button = self._button("HEMOS PENSADO", compact=True)
        self.exit_button = self._button("HEMOS ACABADO", compact=True)
        self.biweekly_button.setEnabled(False)
        self.monthly_button.setEnabled(False)

        self.weekly_button.clicked.connect(lambda: self.weekly_requested.emit())
        self.library_button.clicked.connect(lambda: self.library_requested.emit())
        self.exit_button.clicked.connect(lambda: self.exit_requested.emit())
        self._position_controls()

    def _button(self, text: str, compact: bool = False) -> QPushButton:
        button = QPushButton(text, self)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(text)
        size = 18 if compact else 21
        button.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(255, 252, 246, 118);
                border: 2px solid rgba(255,255,255,205);
                border-radius: 22px;
                color: {OLIVE};
                font-size: {size}px;
                font-weight: 700;
                letter-spacing: 1px;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 249, 239, 205);
                border-color: rgba(201,111,58,190);
                color: {TERRACOTTA};
            }}
            QPushButton:pressed {{
                background-color: rgba(245, 231, 211, 220);
            }}
            QPushButton:disabled {{
                background-color: rgba(246, 241, 232, 90);
                color: rgba(77,86,60,105);
                border-color: rgba(255,255,255,120);
            }}
            """
        )
        return button

    def paintEvent(self, event):
        painter = QPainter(self)
        if self._background.isNull():
            painter.fillRect(self.rect(), Qt.GlobalColor.white)
            return
        scale = max(self.width() / self.SOURCE_WIDTH, self.height() / self.SOURCE_HEIGHT)
        draw_w = self.SOURCE_WIDTH * scale
        draw_h = self.SOURCE_HEIGHT * scale
        x = (self.width() - draw_w) / 2.0
        y = (self.height() - draw_h) / 2.0
        painter.drawPixmap(QRect(int(x), int(y), int(draw_w), int(draw_h)), self._background)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_controls()

    def _position_controls(self):
        if self.width() <= 0 or self.height() <= 0:
            return
        scale = max(self.width() / self.SOURCE_WIDTH, self.height() / self.SOURCE_HEIGHT)
        x0 = (self.width() - self.SOURCE_WIDTH * scale) / 2.0
        y0 = (self.height() - self.SOURCE_HEIGHT * scale) / 2.0
        mapping = {
            "weekly": self.weekly_button,
            "biweekly": self.biweekly_button,
            "monthly": self.monthly_button,
            "library": self.library_button,
            "exit": self.exit_button,
        }
        for key, button in mapping.items():
            src = self.RECTS[key]
            margin = max(8, int(16 * scale))
            rect = QRect(
                int(x0 + src.x() * scale) + margin,
                int(y0 + src.y() * scale) + margin,
                max(80, int(src.width() * scale) - margin * 2),
                max(50, int(src.height() * scale) - margin * 2),
            )
            button.setGeometry(rect)


class DayCard(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DayCard")
        self.setMinimumSize(220, 235)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet(
            f"""
            QFrame#DayCard {{
                background: {CARD};
                border: 1px solid #ded4c6;
                border-radius: 18px;
            }}
            QLabel {{ color: {TEXT}; background: transparent; border: none; }}
            """
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(6)

        self.day_label = QLabel("DÍA")
        self.day_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.day_label.setStyleSheet(f"font-size: 19px; font-weight: 800; color: {OLIVE};")
        layout.addWidget(self.day_label)
        self.date_label = QLabel("DD/MM/AAAA")
        self.date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.date_label.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.date_label)
        layout.addSpacing(10)

        comida_title = QLabel("COMIDA")
        comida_title.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {TERRACOTTA};")
        layout.addWidget(comida_title)
        self.comida_label = QLabel("—")
        self.comida_label.setWordWrap(True)
        self.comida_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        layout.addWidget(self.comida_label, 1)

        cena_title = QLabel("CENA")
        cena_title.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {TERRACOTTA};")
        layout.addWidget(cena_title)
        self.cena_label = QLabel("—")
        self.cena_label.setWordWrap(True)
        self.cena_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        layout.addWidget(self.cena_label, 1)

    def set_day_plan(self, slot_date: date, comida: str, cena: str):
        self.day_label.setText(DAY_NAMES_ES[slot_date.weekday()])
        self.date_label.setText(slot_date.strftime("%d/%m/%Y"))
        self.comida_label.setText(comida)
        self.cena_label.setText(cena)
        self.show()


class WeeklyPage(QWidget):
    back_requested = Signal()

    def __init__(self, planning_service: WeeklyPlanningService, logger: logging.Logger, parent=None):
        super().__init__(parent)
        self.planning_service = planning_service
        self.logger = logger
        self.current_plan: WeeklyPlan | None = None
        self.setStyleSheet(f"background: {CREAM}; color: {TEXT};")

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 20, 26, 24)
        root.setSpacing(12)

        top = QHBoxLayout()
        back = QPushButton("← INICIO")
        back.setMinimumHeight(38)
        back.clicked.connect(lambda: self.back_requested.emit())
        top.addWidget(back)
        top.addStretch()
        root.addLayout(top)

        title = QLabel("HEMOS ELEGIDO SEMANA")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"font-size: 27px; font-weight: 800; color: {OLIVE}; letter-spacing: 1px;")
        root.addWidget(title)

        selector_row = QHBoxLayout()
        selector_row.addStretch()
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd/MM/yyyy")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setMinimumWidth(180)
        self.date_edit.setMinimumHeight(38)
        self.date_edit.setStyleSheet("font-size: 16px; padding: 4px 10px;")
        selector_row.addWidget(self.date_edit)
        selector_row.addStretch()
        root.addLayout(selector_row)

        decision_row = QHBoxLayout()
        decision_row.addStretch()
        self.decide_button = QPushButton("HEMOS DECIDIDO")
        self.decide_button.setMinimumSize(230, 48)
        self.decide_button.setStyleSheet(
            f"""
            QPushButton {{ background: {OLIVE}; color: white; border: none; border-radius: 14px;
                          font-size: 16px; font-weight: 800; padding: 10px 22px; }}
            QPushButton:hover {{ background: #626d4e; }}
            QPushButton:pressed {{ background: #3f4832; }}
            """
        )
        self.decide_button.clicked.connect(self.generate_week)
        decision_row.addWidget(self.decide_button)
        decision_row.addStretch()
        root.addLayout(decision_row)

        self.plan_status = QLabel("")
        self.plan_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.plan_status.setStyleSheet("font-size: 12px; color: #777061;")
        root.addWidget(self.plan_status)

        self.cards_container = QWidget()
        self.cards_grid = QGridLayout(self.cards_container)
        self.cards_grid.setSpacing(14)
        self.cards_grid.setContentsMargins(0, 4, 0, 0)
        self.day_cards = [DayCard() for _ in range(7)]
        for index, card in enumerate(self.day_cards):
            if index < 4:
                row, col = 0, index
            else:
                row, col = 1, index - 3  # columnas 1,2,3: centra aproximadamente las tres inferiores
            self.cards_grid.addWidget(card, row, col)
            card.hide()
        for col in range(4):
            self.cards_grid.setColumnStretch(col, 1)
        self.cards_grid.setRowStretch(0, 1)
        self.cards_grid.setRowStretch(1, 1)
        root.addWidget(self.cards_container, 1)

    def enter(self):
        try:
            plan = self.planning_service.load_active()
        except Exception as exc:
            self.logger.exception("No se pudo cargar el PLAN SEMANAL ACTIVO: %s", exc)
            QMessageBox.critical(self, "SEMANAL", f"No se pudo cargar el plan semanal activo.\n\n{exc}")
            return
        self.current_plan = plan
        if plan is None:
            self.plan_status.setText("Todavía no hay un plan semanal activo.")
            for card in self.day_cards:
                card.hide()
            return
        self.date_edit.setDate(_qdate(plan.start_date))
        self.display_plan(plan)

    def generate_week(self):
        selected = self.date_edit.date()
        start = date(selected.year(), selected.month(), selected.day())
        self.logger.info("HEMOS ELEGIDO SEMANA: %s", start.strftime("%d/%m/%Y"))
        self.decide_button.setEnabled(False)
        try:
            plan = self.planning_service.generate_and_persist(start)
            self.current_plan = plan
            self.display_plan(plan)
        except GenerationError as exc:
            self.logger.error("Error del generador semanal: %s", exc)
            QMessageBox.warning(self, "HEMOS DECIDIDO", str(exc))
        except Exception as exc:
            self.logger.exception("Error inesperado al generar semana: %s", exc)
            QMessageBox.critical(
                self,
                "HEMOS DECIDIDO",
                f"No se pudo generar el nuevo plan. El plan activo anterior no se ha sustituido.\n\n{exc}",
            )
            # La persistencia es atómica; recuperamos lo que siga realmente activo.
            try:
                active = self.planning_service.load_active()
                if active is not None:
                    self.current_plan = active
                    self.display_plan(active)
            except Exception:
                pass
        finally:
            self.decide_button.setEnabled(True)

    def display_plan(self, plan: WeeklyPlan):
        by_day = plan.by_day()
        for day_index, card in enumerate(self.day_cards):
            entries = by_day.get(day_index, {})
            comida = entries.get(MealType.COMIDA)
            cena = entries.get(MealType.CENA)
            if comida is None or cena is None:
                raise RuntimeError(f"Plan incompleto en day_index={day_index}")
            card.set_day_plan(comida.slot_date, comida.recipe_name, cena.recipe_name)
        score_text = "" if plan.score is None else f" · score {plan.score:.2f}"
        self.plan_status.setText(
            f"Plan semanal activo · seed {plan.generation_seed}{score_text}"
        )


class MainWindow(QMainWindow):
    def __init__(
        self,
        repository: RecipeRepository,
        service: ImportService,
        planning_service: WeeklyPlanningService,
        logger: logging.Logger,
    ):
        super().__init__()
        self.repository = repository
        self.service = service
        self.planning_service = planning_service
        self.logger = logger
        self.setWindowTitle("Hemos Comido — v0.1 BLOCK 02 BUILD 01")
        self.resize(1440, 850)
        self.setMinimumSize(1050, 680)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.home_page = HomePage()
        self.weekly_page = WeeklyPage(planning_service, logger)
        self.library_page = RecipeLibraryPage(repository, service, logger)

        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.weekly_page)
        self.stack.addWidget(self.library_page)

        self.home_page.weekly_requested.connect(self.show_weekly)
        self.home_page.library_requested.connect(self.show_library)
        self.home_page.exit_requested.connect(self.close)
        self.weekly_page.back_requested.connect(self.show_home)
        self.library_page.back_requested.connect(self.show_home)

        # Compatibilidad de diagnóstico/regresión con BLOCK 01.
        self.tables = self.library_page.tables
        self.tabs = self.library_page.tabs
        self.import_button = self.library_page.import_button
        self.ingredient_table = self.library_page.ingredient_table

        self.show_home()
        self._fade_animation: QPropertyAnimation | None = None

    def show_home(self):
        self.stack.setCurrentWidget(self.home_page)

    def show_weekly(self):
        self.weekly_page.enter()
        self.stack.setCurrentWidget(self.weekly_page)

    def show_library(self):
        self.library_page.refresh_library()
        self.stack.setCurrentWidget(self.library_page)

    def refresh_library(self):
        self.library_page.refresh_library()

    def choose_excel(self):
        self.library_page.choose_excel()

    def start_fade_in(self, duration_ms: int = 360):
        self.setWindowOpacity(0.0)
        animation = QPropertyAnimation(self, b"windowOpacity", self)
        animation.setDuration(duration_ms)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.start()
        self._fade_animation = animation
