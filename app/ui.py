from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal

from PySide6.QtCore import (
    QEasingCurve,
    QDate,
    QLocale,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPixmap, QTextCharFormat
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QCalendarWidget,
    QFrame,
    QGraphicsDropShadowEffect,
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
OLIVE_HOVER = "#657054"
TERRACOTTA = "#c96f3a"
TERRACOTTA_SOFT = "#d98b5f"
CREAM = "#f7f1e7"
CARD = "#fffaf2"
TEXT = "#3f4635"
BORDER = "#ded2c2"
MUTED = "#8d8779"

DAY_NAMES_ES = (
    "LUNES",
    "MARTES",
    "MIÉRCOLES",
    "JUEVES",
    "VIERNES",
    "SÁBADO",
    "DOMINGO",
)

SOFT_BUTTON_STYLE = f"""
QPushButton {{
    background-color: rgba(255, 250, 241, 245);
    color: {TEXT};
    border: 1px solid rgba(222, 210, 194, 220);
    border-radius: 17px;
    padding: 10px 17px;
    font-weight: 700;
}}
QPushButton:hover {{
    background-color: rgba(246, 237, 222, 252);
    border-color: rgba(201, 111, 58, 145);
    color: {OLIVE};
}}
QPushButton:pressed {{
    background-color: rgba(235, 222, 204, 255);
}}
QPushButton:disabled {{
    background-color: rgba(244, 240, 232, 235);
    color: rgba(77, 86, 60, 115);
    border-color: rgba(222, 210, 194, 160);
}}
"""

PRIMARY_BUTTON_STYLE = f"""
QPushButton {{
    background-color: {OLIVE};
    color: #fffdf8;
    border: 1px solid rgba(62, 72, 48, 180);
    border-radius: 18px;
    padding: 11px 24px;
    font-weight: 800;
}}
QPushButton:hover {{
    background-color: {OLIVE_HOVER};
    border-color: rgba(201, 111, 58, 155);
}}
QPushButton:pressed {{ background-color: #3f4832; }}
QPushButton:disabled {{
    background-color: #a8ad9f;
    color: rgba(255,255,255,175);
    border-color: transparent;
}}
"""

TABLE_STYLE = f"""
QTableWidget {{
    background-color: rgba(255, 253, 248, 235);
    alternate-background-color: rgba(249, 243, 233, 220);
    color: {TEXT};
    border: 1px solid rgba(222, 210, 194, 185);
    border-radius: 12px;
    gridline-color: rgba(235, 226, 213, 155);
    selection-background-color: #e8dccb;
    selection-color: {TEXT};
    outline: 0;
}}
QTableWidget::item {{
    padding: 7px;
    border-bottom: 1px solid rgba(238, 230, 218, 155);
}}
QTableWidget::item:selected {{
    background: #e4d7c5;
    color: {TEXT};
}}
QHeaderView::section {{
    background-color: rgba(235, 228, 216, 235);
    color: {OLIVE};
    border: none;
    border-right: 1px solid rgba(214, 203, 187, 125);
    border-bottom: 1px solid rgba(214, 203, 187, 170);
    padding: 9px 8px;
    font-weight: 750;
}}
QTableCornerButton::section {{
    background-color: rgba(235, 228, 216, 235);
    border: none;
}}
QScrollBar:vertical {{
    background: transparent; width: 11px; margin: 3px 2px;
}}
QScrollBar::handle:vertical {{
    background: rgba(129, 133, 111, 120); min-height: 28px; border-radius: 5px;
}}
QScrollBar::handle:vertical:hover {{ background: rgba(129, 133, 111, 175); }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{
    background: transparent; height: 11px; margin: 2px 3px;
}}
QScrollBar::handle:horizontal {{
    background: rgba(129, 133, 111, 120); min-width: 28px; border-radius: 5px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
"""

TABS_STYLE = f"""
QTabWidget::pane {{
    border: 1px solid rgba(222, 210, 194, 175);
    border-radius: 12px;
    background: rgba(255, 250, 242, 220);
    top: -1px;
}}
QTabBar::tab {{
    background: rgba(236, 229, 216, 235);
    color: {TEXT};
    border: 1px solid rgba(222, 210, 194, 180);
    border-bottom: none;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    padding: 9px 17px;
    margin-right: 4px;
}}
QTabBar::tab:selected {{
    background: rgba(255, 250, 242, 245);
    color: {OLIVE};
    font-weight: 800;
}}
QTabBar::tab:hover:!selected {{ background: rgba(247, 239, 226, 245); }}
"""


class ReadableCalendarWidget(QCalendarWidget):
    """Calendar popup sized from its font metrics, resilient to Windows DPI scaling."""

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        fm = self.fontMetrics()
        # Seven weekday columns plus navigation. Values are logical Qt pixels and
        # therefore scale with Windows DPI; the font metrics drive the real size.
        cell_width = max(fm.horizontalAdvance("88"), fm.horizontalAdvance("X")) + 20
        cell_height = fm.height() + 13
        nav_width = fm.horizontalAdvance("septiembre 2026") + 120
        width = max(base.width(), cell_width * 7 + 34, nav_width)
        height = max(base.height(), cell_height * 7 + 72)
        return QSize(width, height)



def _display_number(value) -> str:
    d = Decimal(str(value))
    return format(d.normalize(), "f") if d else "0"


def _qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


class BackgroundImagePage(QWidget):
    """Widget base that paints an approved image as a smooth, aspect-safe background."""

    def __init__(self, asset_relative_path: str, parent=None):
        super().__init__(parent)
        self.background_asset_path = asset_relative_path
        self._background = QPixmap(str(resource_path(asset_relative_path)))
        self._scaled_background = QPixmap()
        self._background_rect = QRect()
        self._update_scaled_background()

    def _update_scaled_background(self):
        if self._background.isNull() or self.width() <= 0 or self.height() <= 0:
            self._scaled_background = QPixmap()
            self._background_rect = QRect()
            return
        dpr = max(1.0, float(self.devicePixelRatioF()))
        target = QSize(
            max(1, round(self.width() * dpr)),
            max(1, round(self.height() * dpr)),
        )
        self._scaled_background = self._background.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._scaled_background.setDevicePixelRatio(dpr)
        logical_w = round(self._scaled_background.width() / dpr)
        logical_h = round(self._scaled_background.height() / dpr)
        self._background_rect = QRect(
            (self.width() - logical_w) // 2,
            (self.height() - logical_h) // 2,
            logical_w,
            logical_h,
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if self._scaled_background.isNull():
            painter.fillRect(self.rect(), QColor(CREAM))
            return
        painter.drawPixmap(self._background_rect.topLeft(), self._scaled_background)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_scaled_background()


def _apply_soft_shadow(widget: QWidget, blur: int = 18, y_offset: int = 4, alpha: int = 34):
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, y_offset)
    shadow.setColor(QColor(61, 54, 42, alpha))
    widget.setGraphicsEffect(shadow)


class ImportPreviewDialog(QDialog):
    def __init__(self, analysis: ImportAnalysis, parent=None):
        super().__init__(parent)
        self.setWindowTitle("HEMOS PENSADO — Vista previa")
        self.resize(620, 430)
        self.setStyleSheet(
            f"QDialog {{ background: {CREAM}; color: {TEXT}; }}"
            + SOFT_BUTTON_STYLE
            + TABLE_STYLE
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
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
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setStyleSheet(TABLE_STYLE)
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


class RecipeLibraryPage(BackgroundImagePage):
    back_requested = Signal()

    def __init__(self, repository: RecipeRepository, service: ImportService, logger: logging.Logger, parent=None):
        super().__init__("assets/FondoInterior.png", parent)
        self.repository = repository
        self.service = service
        self.logger = logger
        self.setObjectName("RecipeLibraryPage")
        self.setMinimumSize(900, 560)

        main = QVBoxLayout(self)
        main.setContentsMargins(30, 24, 30, 20)
        main.setSpacing(15)

        header = QHBoxLayout()
        header.setSpacing(14)
        back = QPushButton("← INICIO")
        back.setAccessibleName("INICIO")
        back.setStyleSheet(SOFT_BUTTON_STYLE)
        back.clicked.connect(lambda: self.back_requested.emit())
        back.setMinimumHeight(44)
        header.addWidget(back)
        brand = QLabel("HEMOS PENSADO")
        brand.setStyleSheet(
            f"background: rgba(255,250,242,218); border: 1px solid rgba(222,210,194,145); "
            f"border-radius: 15px; padding: 7px 15px; font-size: 27px; font-weight: 800; color: {OLIVE};"
        )
        header.addWidget(brand)
        header.addStretch()
        self.import_button = QPushButton("HEMOS PENSADO")
        self.import_button.setAccessibleName("HEMOS PENSADO")
        self.import_button.setMinimumHeight(46)
        self.import_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.import_button.clicked.connect(self.choose_excel)
        header.addWidget(self.import_button)
        main.addLayout(header)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(16)
        splitter.setStyleSheet("QSplitter { background: transparent; } QSplitter::handle { background: transparent; }")

        self.left_panel = QFrame()
        self.left_panel.setObjectName("InteriorPanel")
        self.left_panel.setStyleSheet(
            "QFrame#InteriorPanel { background: rgba(255,250,242,232); "
            "border: 1px solid rgba(222,210,194,185); border-radius: 20px; }"
        )
        _apply_soft_shadow(self.left_panel, blur=16, y_offset=3, alpha=28)
        left_layout = QVBoxLayout(self.left_panel)
        left_layout.setContentsMargins(16, 16, 16, 16)
        left_layout.setSpacing(10)
        left_title = QLabel("Biblioteca de recetas")
        left_title.setStyleSheet(f"font-size: 17px; font-weight: 780; color: {OLIVE}; background: transparent;")
        left_layout.addWidget(left_title)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(TABS_STYLE)
        self.tables = {
            MealType.COMIDA: RecipeTable(MealType.COMIDA),
            MealType.CENA: RecipeTable(MealType.CENA),
        }
        for meal_type, table in self.tables.items():
            table.itemSelectionChanged.connect(self.show_selected_recipe)
            self.tabs.addTab(table, meal_type.value)
        left_layout.addWidget(self.tabs, 1)
        splitter.addWidget(self.left_panel)

        self.right_panel = QFrame()
        self.right_panel.setObjectName("InteriorPanel")
        self.right_panel.setStyleSheet(
            "QFrame#InteriorPanel { background: rgba(255,250,242,232); "
            "border: 1px solid rgba(222,210,194,185); border-radius: 20px; }"
        )
        _apply_soft_shadow(self.right_panel, blur=16, y_offset=3, alpha=28)
        detail_layout = QVBoxLayout(self.right_panel)
        detail_layout.setContentsMargins(18, 16, 18, 16)
        detail_layout.setSpacing(10)
        detail_heading = QLabel("Detalle de la receta")
        detail_heading.setStyleSheet(f"font-size: 17px; font-weight: 780; color: {OLIVE}; background: transparent;")
        detail_layout.addWidget(detail_heading)
        self.detail_title = QLabel("Selecciona una receta para ver sus ingredientes")
        self.detail_title.setWordWrap(True)
        self.detail_title.setStyleSheet(f"font-size: 16px; font-weight: 680; color: {TEXT}; background: transparent;")
        detail_layout.addWidget(self.detail_title)
        self.detail_meta = QLabel("")
        self.detail_meta.setStyleSheet(f"font-size: 12px; color: {MUTED}; background: transparent;")
        detail_layout.addWidget(self.detail_meta)
        self.ingredient_table = QTableWidget(0, 4)
        self.ingredient_table.setHorizontalHeaderLabels(["Ingrediente", "Cantidad", "Unidad", "Raw text"])
        self.ingredient_table.setAlternatingRowColors(True)
        self.ingredient_table.setShowGrid(False)
        self.ingredient_table.setStyleSheet(TABLE_STYLE)
        self.ingredient_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ingredient_table.verticalHeader().setVisible(False)
        self.ingredient_table.horizontalHeader().setStretchLastSection(True)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        detail_layout.addWidget(self.ingredient_table, 1)
        splitter.addWidget(self.right_panel)
        splitter.setSizes([520, 620])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        main.addWidget(splitter, 1)

        self.status = QLabel(f"Base de datos: {db_path()}\nLog: {log_path()}")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(
            f"background: rgba(255,250,242,205); color: #686557; border: 1px solid rgba(222,210,194,130); "
            "border-radius: 11px; padding: 7px 10px; font-size: 10px;"
        )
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

    # Coordinates refer to the approved 1672x941 Portada.png composition.
    SOURCE_WIDTH = 1672.0
    SOURCE_HEIGHT = 941.0
    RECTS = {
        "weekly": QRectF(261, 353, 357, 241),
        "biweekly": QRectF(645, 353, 359, 241),
        "monthly": QRectF(1034, 353, 359, 241),
        "library": QRectF(358, 641, 395, 138),
        "exit": QRectF(891, 641, 393, 138),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._background = QPixmap(str(resource_path("assets/Portada.png")))
        self._scaled_background = QPixmap()
        self._background_rect = QRect()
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
        self._update_scaled_background()
        self._position_controls()

    def _button(self, text: str, compact: bool = False) -> QPushButton:
        button = QPushButton(text, self)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(text)
        size = 17 if compact else 20
        # Portada.png still contains the old decorative icons. FIX01 keeps the
        # approved asset untouched and covers those areas with opaque real Qt
        # buttons so there is no visual competition under the labels.
        button.setStyleSheet(
            f"""
            QPushButton {{
                background-color: #fffaf1;
                border: 1px solid rgba(220, 207, 188, 225);
                border-radius: 28px;
                color: {OLIVE};
                font-size: {size}px;
                font-weight: 800;
                letter-spacing: 1px;
                padding: 12px 18px;
            }}
            QPushButton:hover {{
                background-color: #f6eddf;
                border-color: rgba(201, 111, 58, 160);
                color: {TERRACOTTA};
            }}
            QPushButton:pressed {{
                background-color: #ebddc9;
            }}
            QPushButton:disabled {{
                background-color: #f4efe6;
                color: rgba(77, 86, 60, 105);
                border-color: rgba(220, 207, 188, 170);
            }}
            """
        )
        _apply_soft_shadow(button, blur=16, y_offset=3, alpha=30)
        return button

    def _update_scaled_background(self):
        if self._background.isNull() or self.width() <= 0 or self.height() <= 0:
            self._scaled_background = QPixmap()
            self._background_rect = QRect()
            return
        dpr = max(1.0, float(self.devicePixelRatioF()))
        target = QSize(
            max(1, round(self.width() * dpr)),
            max(1, round(self.height() * dpr)),
        )
        self._scaled_background = self._background.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        # Render enough physical pixels for 125%/150% Windows DPI while keeping
        # geometry in logical Qt pixels.
        self._scaled_background.setDevicePixelRatio(dpr)
        logical_w = round(self._scaled_background.width() / dpr)
        logical_h = round(self._scaled_background.height() / dpr)
        x = (self.width() - logical_w) // 2
        y = (self.height() - logical_h) // 2
        self._background_rect = QRect(x, y, logical_w, logical_h)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if self._scaled_background.isNull():
            painter.fillRect(self.rect(), QColor(CREAM))
            return
        painter.drawPixmap(self._background_rect.topLeft(), self._scaled_background)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_scaled_background()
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
            margin = max(10, int(19 * scale))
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
        self.setMinimumSize(205, 205)
        self.setMaximumHeight(275)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setStyleSheet(
            f"""
            QFrame#DayCard {{
                background: qlineargradient(x1:0, y1:0, x2:0.92, y2:1,
                            stop:0 #faeaa6, stop:0.52 #f7e38f, stop:1 #f1d87a);
                border: 1px solid rgba(190, 158, 71, 150);
                border-radius: 16px;
            }}
            QLabel {{ color: {TEXT}; background: transparent; border: none; }}
            """
        )
        _apply_soft_shadow(self, blur=17, y_offset=4, alpha=42)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 6, 18, 16)
        layout.setSpacing(5)

        tape_row = QHBoxLayout()
        tape_row.setContentsMargins(0, 0, 0, 0)
        tape_row.addStretch()
        self.tape = QFrame()
        self.tape.setObjectName("Tape")
        self.tape.setFixedSize(78, 17)
        self.tape.setStyleSheet(
            "QFrame#Tape { background: rgba(232, 218, 174, 220); "
            "border: 1px solid rgba(176, 154, 101, 92); border-radius: 3px; }"
        )
        tape_row.addWidget(self.tape)
        tape_row.addStretch()
        layout.addLayout(tape_row)

        self.day_label = QLabel("DÍA")
        self.day_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.day_label.setStyleSheet(f"font-size: 18px; font-weight: 850; color: {OLIVE};")
        layout.addWidget(self.day_label)
        self.date_label = QLabel("DD/MM/AAAA")
        self.date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.date_label.setStyleSheet("font-size: 13px; color: #676655;")
        layout.addWidget(self.date_label)
        layout.addSpacing(5)

        comida_title = QLabel("COMIDA")
        comida_title.setStyleSheet(f"font-size: 11px; font-weight: 850; color: {TERRACOTTA};")
        layout.addWidget(comida_title)
        self.comida_label = QLabel("—")
        self.comida_label.setWordWrap(True)
        self.comida_label.setStyleSheet("font-size: 13px; font-weight: 650;")
        layout.addWidget(self.comida_label, 1)

        cena_title = QLabel("CENA")
        cena_title.setStyleSheet(f"font-size: 11px; font-weight: 850; color: {TERRACOTTA};")
        layout.addWidget(cena_title)
        self.cena_label = QLabel("—")
        self.cena_label.setWordWrap(True)
        self.cena_label.setStyleSheet("font-size: 13px; font-weight: 650;")
        layout.addWidget(self.cena_label, 1)

    def set_day_plan(self, slot_date: date, comida: str, cena: str):
        self.day_label.setText(DAY_NAMES_ES[slot_date.weekday()])
        self.date_label.setText(slot_date.strftime("%d/%m/%Y"))
        self.comida_label.setText(comida)
        self.cena_label.setText(cena)
        self.show()


class WeeklyPage(BackgroundImagePage):
    back_requested = Signal()

    def __init__(self, planning_service: WeeklyPlanningService, logger: logging.Logger, parent=None):
        super().__init__("assets/FondoInterior.png", parent)
        self.planning_service = planning_service
        self.logger = logger
        self.current_plan: WeeklyPlan | None = None
        self.setObjectName("WeeklyPage")
        self.setMinimumSize(900, 560)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 20, 28, 24)
        root.setSpacing(12)

        top = QHBoxLayout()
        back = QPushButton("← INICIO")
        back.setAccessibleName("INICIO")
        back.setMinimumHeight(44)
        back.setStyleSheet(SOFT_BUTTON_STYLE)
        back.clicked.connect(lambda: self.back_requested.emit())
        top.addWidget(back)
        top.addStretch()
        root.addLayout(top)

        self.header_panel = QFrame()
        self.header_panel.setObjectName("WeeklyHeaderPanel")
        self.header_panel.setMinimumWidth(590)
        self.header_panel.setMaximumWidth(900)
        self.header_panel.setStyleSheet(
            "QFrame#WeeklyHeaderPanel { background: rgba(255,250,242,229); "
            "border: 1px solid rgba(222,210,194,175); border-radius: 22px; }"
        )
        _apply_soft_shadow(self.header_panel, blur=17, y_offset=3, alpha=30)
        panel = QVBoxLayout(self.header_panel)
        panel.setContentsMargins(26, 18, 26, 12)
        panel.setSpacing(9)

        title = QLabel("HEMOS ELEGIDO SEMANA")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            f"font-size: 27px; font-weight: 850; color: {OLIVE}; letter-spacing: 1px; background: transparent;"
        )
        panel.addWidget(title)

        selector_row = QHBoxLayout()
        selector_row.addStretch()
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd/MM/yyyy")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setMinimumWidth(205)
        self.date_edit.setMinimumHeight(44)
        self.date_edit.setStyleSheet(
            f"""
            QDateEdit {{
                background: rgba(255,250,241,248); color: {TEXT};
                border: 1px solid rgba(217,205,187,220); border-radius: 14px;
                padding: 6px 12px; font-size: 16px;
            }}
            QDateEdit:hover {{ border-color: rgba(201,111,58,150); background: #fffdf8; }}
            QDateEdit:focus {{ border-color: rgba(77,86,60,175); }}
            QDateEdit::drop-down {{ border: none; width: 31px; subcontrol-origin: padding; }}
            """
        )
        self.calendar_widget = ReadableCalendarWidget(self.date_edit)
        self.calendar_widget.setLocale(QLocale("es_ES"))
        self.calendar_widget.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
        self.calendar_widget.setHorizontalHeaderFormat(
            QCalendarWidget.HorizontalHeaderFormat.SingleLetterDayNames
        )
        self.calendar_widget.setVerticalHeaderFormat(
            QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader
        )
        self.calendar_widget.setNavigationBarVisible(True)
        self.calendar_widget.setGridVisible(False)
        self.calendar_widget.setStyleSheet(
            f"""
            QCalendarWidget {{
                background: #fffaf1; color: {TEXT};
                border: 1px solid rgba(214,202,184,210); border-radius: 13px;
            }}
            QCalendarWidget QWidget#qt_calendar_navigationbar {{
                background: #ebe3d5;
                border-top-left-radius: 12px; border-top-right-radius: 12px;
                border-bottom: 1px solid rgba(210,198,179,180);
                min-height: 38px;
            }}
            QCalendarWidget QToolButton {{
                color: {TEXT}; background: transparent; border: none; border-radius: 9px;
                padding: 6px 9px; font-size: 14px; font-weight: 760;
            }}
            QCalendarWidget QToolButton:hover {{ background: rgba(210,198,179,145); }}
            QCalendarWidget QToolButton:pressed {{ background: rgba(198,184,163,185); }}
            QCalendarWidget QSpinBox {{
                background: #fffaf1; color: {TEXT}; border: 1px solid #d9cdbb;
                border-radius: 7px; padding: 4px;
            }}
            QCalendarWidget QAbstractItemView:enabled {{
                background: #fffdf8; color: {TEXT};
                selection-background-color: {OLIVE}; selection-color: #fffdf8;
                outline: 0; font-size: 14px; border: none;
            }}
            QCalendarWidget QAbstractItemView::item:hover {{
                background: rgba(224,215,198,135); color: {TEXT}; border-radius: 5px;
            }}
            """
        )
        header_format = QTextCharFormat()
        header_format.setForeground(QColor(OLIVE))
        header_format.setFontWeight(750)
        self.calendar_widget.setHeaderTextFormat(header_format)
        weekend_format = QTextCharFormat()
        weekend_format.setForeground(QColor("#8b715d"))
        self.calendar_widget.setWeekdayTextFormat(Qt.DayOfWeek.Saturday, weekend_format)
        self.calendar_widget.setWeekdayTextFormat(Qt.DayOfWeek.Sunday, weekend_format)
        self.calendar_widget.currentPageChanged.connect(self._refresh_calendar_formats)
        self.date_edit.setCalendarWidget(self.calendar_widget)
        self._refresh_calendar_formats(
            self.calendar_widget.yearShown(), self.calendar_widget.monthShown()
        )
        self.calendar_widget.ensurePolished()
        self.calendar_widget.setMinimumSize(self.calendar_widget.sizeHint())
        selector_row.addWidget(self.date_edit)
        selector_row.addStretch()
        panel.addLayout(selector_row)

        decision_row = QHBoxLayout()
        decision_row.addStretch()
        self.decide_button = QPushButton("HEMOS DECIDIDO")
        self.decide_button.setAccessibleName("HEMOS DECIDIDO")
        self.decide_button.setMinimumSize(240, 50)
        self.decide_button.setStyleSheet(PRIMARY_BUTTON_STYLE + "QPushButton { font-size: 16px; }")
        self.decide_button.clicked.connect(self.generate_week)
        decision_row.addWidget(self.decide_button)
        decision_row.addStretch()
        panel.addLayout(decision_row)

        self.plan_status = QLabel("")
        self.plan_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.plan_status.setStyleSheet(
            "font-size: 12px; color: #777061; background: rgba(255,255,255,70); "
            "border-radius: 8px; padding: 4px 8px;"
        )
        panel.addWidget(self.plan_status)

        # Reserved natural band for the future HEMOS COMPRADO action. It is
        # intentionally empty in BLOCK 02 FIX01.
        self.future_actions_slot = QWidget()
        self.future_actions_slot.setObjectName("FutureWeeklyActionsSlot")
        self.future_actions_slot.setMinimumHeight(40)
        self.future_actions_slot.setMaximumHeight(48)
        self.future_actions_slot.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        panel.addWidget(self.future_actions_slot)

        root.addWidget(self.header_panel, 0, Qt.AlignmentFlag.AlignHCenter)

        self.cards_container = QWidget()
        self.cards_container.setObjectName("WeeklyCardsContainer")
        self.cards_container.setStyleSheet("QWidget#WeeklyCardsContainer { background: transparent; }")
        self.cards_grid = QGridLayout(self.cards_container)
        self.cards_grid.setHorizontalSpacing(18)
        self.cards_grid.setVerticalSpacing(18)
        self.cards_grid.setContentsMargins(10, 6, 10, 6)
        self.day_cards = [DayCard() for _ in range(7)]
        # Eight equal logical columns: top cards span two columns; bottom cards
        # start at odd columns, producing an exact half-card margin on each side.
        top_positions = ((0, 0), (0, 2), (0, 4), (0, 6))
        bottom_positions = ((1, 1), (1, 3), (1, 5))
        for index, card in enumerate(self.day_cards):
            row, col = (top_positions + bottom_positions)[index]
            self.cards_grid.addWidget(card, row, col, 1, 2)
            card.hide()
        for col in range(8):
            self.cards_grid.setColumnStretch(col, 1)
            self.cards_grid.setColumnMinimumWidth(col, 0)
        self.cards_grid.setRowStretch(0, 1)
        self.cards_grid.setRowStretch(1, 1)
        root.addWidget(self.cards_container, 1)

    def _refresh_calendar_formats(self, year: int, month: int):
        # Clear only per-date overrides; header/weekend formats remain configured.
        self.calendar_widget.setDateTextFormat(QDate(), QTextCharFormat())
        first = QDate(year, month, 1)
        if not first.isValid():
            return
        start = first.addDays(-(first.dayOfWeek() - 1))
        muted = QTextCharFormat()
        muted.setForeground(QColor("#aaa393"))
        for offset in range(42):
            visible_date = start.addDays(offset)
            if visible_date.month() != month or visible_date.year() != year:
                self.calendar_widget.setDateTextFormat(visible_date, muted)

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
        self.setWindowTitle("Hemos Comido — v0.1 BLOCK 02 FIX01")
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
