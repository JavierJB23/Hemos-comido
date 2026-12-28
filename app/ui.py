from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal

from .dialogs import QMessageBox
from .rich_text_editor import RichTextEditor
from .weekly_layout import card_width, card_geometry
from .notes_controller import RecipeNotesController
from .recipe_notes import RecipeNotesService

from PySide6.QtCore import (
    QEasingCurve,
    QDate,
    QEvent,
    QLocale,
    QPoint,
    QPropertyAnimation,
    QRegularExpression,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
    QSignalBlocker,
    QTimer,
)
from PySide6.QtGui import QPalette, QColor, QPainter, QPixmap, QRegularExpressionValidator, QTextCharFormat, QIcon, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QAbstractSpinBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QCalendarWidget,
    QBoxLayout,
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QInputDialog,
    QCheckBox,
    QPlainTextEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QDateEdit,
    QToolButton,
)

from .branding import application_icon
from .recipe_library_service import RecipeLibraryService
from .modern_controls import ModernComboBox
from dataclasses import replace
from .config import db_path, log_path
from .import_service import ImportService
from .models import ImportAnalysis, MealType, LIBRARY_TYPES, library_type
from .planning_models import WeeklyPlan, PERIOD_LABELS, period_days
from .planning_service import WeeklyPlanningService
from .generation_progress import GenerationProgress
from .shopping_models import PantryEntry, RequirementKind, ShoppingRequirement
from .shopping_service import ShoppingApplicationService, decimal_from_user, decimal_text_es, display_quantity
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
        cell_width = max(fm.horizontalAdvance("88"), fm.horizontalAdvance("Mié.")) + 20
        cell_height = fm.height() + 13
        nav_width = fm.horizontalAdvance("septiembre 2026") + 120
        width = max(base.width(), cell_width * 7 + 34, nav_width)
        height = max(base.height(), cell_height * 7 + 72)
        return QSize(width, height)



def _display_number(value) -> str:
    if value is None:
        return "-"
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
    def __init__(self, analysis: ImportAnalysis, parent=None, *, discarded=0, read_errors=()):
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
            f"{discarded} recetas descartadas\n"
            f"{len(read_errors)} errores de lectura\n"
            f"{sum(i.level == 'ERROR' for i in analysis.issues)} errores o conflictos de validación"
        ))

        if read_errors:
            errors_view = QPlainTextEdit("\n".join(read_errors))
            errors_view.setReadOnly(True)
            errors_view.setMaximumHeight(110)
            layout.addWidget(errors_view)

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
            buttons.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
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
            name_item.setToolTip(recipe["name"])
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


class DetailIngredientTable(QTableWidget):
    """Content-sized preference, not a hard minimum: resizing down stays possible."""
    def __init__(self, rows, columns, parent=None):
        super().__init__(rows, columns, parent)
        self._preferred_height = 100

    def sizeHint(self):
        hint = super().sizeHint()
        return QSize(hint.width(), getattr(self,"_preferred_height",100))

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        return QSize(hint.width(), 0)

    def set_content_height(self, height):
        if self._preferred_height != height or self.maximumHeight() != height:
            self._preferred_height = height
            self.setMaximumHeight(height)
            self.updateGeometry()


class RecipeLibraryPage(BackgroundImagePage):
    back_requested = Signal()

    def __init__(self, repository: RecipeRepository, service: ImportService, logger: logging.Logger, parent=None):
        super().__init__("assets/FondoInterior.png", parent)
        self.repository = repository
        self.service = service
        self.library_service = RecipeLibraryService(repository)
        self.mobile_service = None
        self.mobile_controller = None
        self.mobile_indicator = None
        self._detail_pending = False
        self._detail_selected = False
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
        self.mobile_header = header
        self.presence_header = header
        self.import_button = QPushButton("HEMOS PENSADO")
        self.import_button.setAccessibleName("HEMOS PENSADO")
        self.import_button.setMinimumHeight(46)
        self.import_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.import_button.clicked.connect(self.choose_excel)
        header.addWidget(self.import_button)
        self.manual_button = QPushButton("HEMOS REDACTADO")
        self.manual_button.setAccessibleName("HEMOS REDACTADO")
        self.manual_button.setStyleSheet(SOFT_BUTTON_STYLE)
        self.manual_button.setMinimumHeight(46)
        self.manual_button.clicked.connect(self.create_manual)
        header.addWidget(self.manual_button)
        main.addLayout(header)
        self.presence_overflow_host=QWidget()
        self.presence_overflow=QHBoxLayout(self.presence_overflow_host)
        self.presence_overflow.setContentsMargins(0,0,0,0)
        self.presence_overflow.addStretch()
        self.presence_overflow_host.hide()
        main.addWidget(self.presence_overflow_host)
        self.mobile_session_host=QWidget()
        self.mobile_session_row=QHBoxLayout(self.mobile_session_host)
        self.mobile_session_row.setContentsMargins(0,0,0,0)
        self.mobile_session_row.addStretch()
        self.mobile_session_host.hide()
        main.addWidget(self.mobile_session_host)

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
            MealType.DULCES: RecipeTable(MealType.DULCES),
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
        self.detail_layout = detail_layout
        detail_layout.setContentsMargins(18, 16, 18, 16)
        detail_layout.setSpacing(10)
        detail_heading = QLabel("Detalle de la receta")
        detail_heading.setStyleSheet(f"font-size: 17px; font-weight: 780; color: {OLIVE}; background: transparent;")
        detail_header = QHBoxLayout()
        detail_header.addWidget(detail_heading,1)
        self.edit_button = QPushButton("HEMOS EDITADO")
        self.delete_button = QPushButton("HEMOS ELIMINADO")
        for control in (self.edit_button,self.delete_button):
            control.setStyleSheet(SOFT_BUTTON_STYLE + "QPushButton {padding:8px 10px;font-size:12px;} QPushButton:disabled {color:#a7a399;}" ); control.setEnabled(False); detail_header.addWidget(control)
        self.delete_button.setStyleSheet(self.delete_button.styleSheet()+"QPushButton:enabled {color:#a55b39;}")
        self.edit_button.clicked.connect(self.edit_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        detail_layout.addLayout(detail_header)
        self.detail_title = QLabel("Selecciona una receta para ver sus ingredientes")
        self.detail_title.setWordWrap(True)
        self.detail_title.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_title.setStyleSheet(f"font-size: 16px; font-weight: 680; color: {TEXT}; background: transparent;")
        title_policy = self.detail_title.sizePolicy()
        title_policy.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        title_policy.setHeightForWidth(True)
        self.detail_title.setSizePolicy(title_policy)
        detail_layout.addWidget(self.detail_title)
        self.detail_meta = QLabel("")
        self.detail_meta.setStyleSheet(f"font-size: 12px; color: {MUTED}; background: transparent;")
        self.detail_meta.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        detail_layout.addWidget(self.detail_meta)
        self.ingredient_table = DetailIngredientTable(0, 3)
        self.ingredient_table.setHorizontalHeaderLabels(["Ingrediente", "Cantidad", "Unidad"])
        self.ingredient_table.setAlternatingRowColors(True)
        self.ingredient_table.setShowGrid(False)
        self.ingredient_table.setStyleSheet(TABLE_STYLE)
        self.ingredient_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ingredient_table.verticalHeader().setVisible(False)
        self.ingredient_table.horizontalHeader().setStretchLastSection(False)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.ingredient_table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.ingredient_table.setMinimumHeight(0)
        detail_layout.addWidget(self.ingredient_table, 0)
        self.notes_heading=QLabel("PREPARACIÓN Y ANOTACIONES")
        self.notes_heading.setStyleSheet(f"font-weight:700;color:{OLIVE};background:transparent;")
        self.notes_heading.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        detail_layout.addWidget(self.notes_heading)
        self.notes_preview=RichTextEditor(expand=True,status=True)
        self.notes_preview.setMinimumHeight(0)
        self.notes_preview.toolbar.height_changed.connect(self._schedule_detail_layout)
        self.notes_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.notes_preview.expand_requested.connect(self.show_steps)
        detail_layout.addWidget(self.notes_preview,1)
        self.notes_controller=RecipeNotesController(RecipeNotesService(repository), self.notes_preview, logger, self)
        self.steps_button=QPushButton("HEMOS VISTO EL PASO A PASO")
        self.steps_button.setStyleSheet(SOFT_BUTTON_STYLE)
        self.steps_button.clicked.connect(self.show_steps)
        self.steps_button.hide()
        detail_layout.addWidget(self.steps_button,0,Qt.AlignmentFlag.AlignHCenter)
        detail_layout.addStretch(0)
        self.detail_tail_index = detail_layout.count()-1
        # Observe the actual available panel size, including splitter and DPI changes.
        self._detail_timer = QTimer(self)
        self._detail_timer.setSingleShot(True)
        self._detail_timer.timeout.connect(self._update_detail_layout)
        self.right_panel.installEventFilter(self)
        self.ingredient_table.horizontalScrollBar().rangeChanged.connect(lambda *_: self._schedule_detail_layout())
        self.tabs.currentChanged.connect(self.show_selected_recipe)
        splitter.addWidget(self.right_panel)
        splitter.setSizes([520, 620])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        main.addWidget(splitter, 1)

        # Información técnica conservada para diagnóstico, pero oculta en la UI normal.
        self.status = QLabel(f"Base de datos: {db_path()}\nLog: {log_path()}")
        self.status.setWordWrap(True)
        self.status.setVisible(False)
        self.status.setStyleSheet(
            f"background: rgba(255,250,242,205); color: #686557; border: 1px solid rgba(222,210,194,130); "
            "border-radius: 11px; padding: 7px 10px; font-size: 10px;"
        )
        self.refresh_library()

    def refresh_library(self):
        if not self.flush_notes(): return
        self.notes_controller.select(None)
        for idx, meal_type in enumerate(LIBRARY_TYPES):
            rows = self.repository.list_recipes(meal_type)
            self.tables[meal_type].populate(rows)
            self.tabs.setTabText(idx, f"{meal_type.value} ({len(rows)})")
        self.detail_title.setText("Selecciona una receta para ver sus ingredientes")
        self.detail_meta.setText("")
        self.ingredient_table.setRowCount(0)
        self.notes_controller.select(None)
        self.edit_button.setEnabled(False); self.delete_button.setEnabled(False)
        self._detail_selected = False
        self._schedule_detail_layout()

    def eventFilter(self, obj, event):
        if obj is getattr(self, 'right_panel', None) and event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.FontChange):
            self._schedule_detail_layout()
        return super().eventFilter(obj, event)

    def _schedule_detail_layout(self):
        if hasattr(self, "_detail_timer") and not self._detail_pending:
            self._detail_pending = True
            self._detail_timer.start(0)

    def _update_detail_layout(self):
        self._detail_pending = False
        if not hasattr(self, 'steps_button') or not self.right_panel.isVisible():
            return
        layout = self.detail_layout
        table = self.ingredient_table
        margins = layout.contentsMargins()
        # First three items: actions, recipe title and metadata. No stretch-factor estimate.
        title_height = self.detail_title.heightForWidth(max(1, self.right_panel.contentsRect().width()-margins.left()-margins.right()))
        overhead = max(0, layout.itemAt(0).sizeHint().height()) + max(self.detail_title.sizeHint().height() if title_height < 0 else title_height, 0) + max(0,self.detail_meta.sizeHint().height())
        spacing = max(0, layout.spacing())
        # Header and actual row geometry (Qt logical pixels, already DPI aware).
        wanted = max(table.horizontalHeader().height(), table.horizontalHeader().sizeHint().height())
        wanted += sum(table.rowHeight(r) for r in range(table.rowCount()))
        wanted += 2 * table.frameWidth() + 10
        if table.horizontalScrollBar().isVisible():
            wanted += table.horizontalScrollBar().sizeHint().height()
        available = max(0, self.right_panel.contentsRect().height() - margins.top() - margins.bottom() - overhead)
        notes_min = self.notes_preview.min_notes_height()
        integrated = not self._detail_selected or wanted + self.notes_heading.sizeHint().height() + notes_min + 5 * spacing <= available
        if integrated:
            limit = available - self.notes_heading.sizeHint().height() - notes_min - 5 * spacing
        else:
            limit = available - self.steps_button.sizeHint().height() - 4 * spacing
        minimum = max(1, table.horizontalHeader().sizeHint().height() + 2 * table.frameWidth())
        height = max(minimum, min(wanted, max(minimum, limit)))
        table.set_content_height(height)
        layout.setStretch(self.detail_tail_index, 0 if integrated else 1)
        self.notes_heading.setVisible(integrated)
        self.notes_preview.setVisible(integrated)
        self.steps_button.setVisible(self._detail_selected and not integrated)

    def flush_notes(self, warn=True):
        if not hasattr(self, 'notes_controller') or self.notes_controller.flush():
            return True
        if warn:
            QMessageBox.warning(self, "Preparación y anotaciones", "No se pudieron guardar los cambios. El texto sigue disponible. Reintenta el guardado antes de continuar.")
        return False

    def build_steps_dialog(self):
        rid = self.selected_recipe_id()
        data = self.repository.get_recipe(rid) if rid is not None else None
        if data is None:
            return None
        recipe, _ = data
        # All close paths (button, Escape, title bar) must flush the current note.
        class StepsDialog(QDialog):
            before_done = None
            def done(self, result):
                if self.before_done is None or self.before_done():
                    super().done(result)
        dialog = StepsDialog(self)
        dialog.setWindowTitle("HEMOS VISTO EL PASO A PASO")
        dialog.setWindowIcon(application_icon())
        dialog.setStyleSheet(f"QDialog {{background:{CREAM};color:{TEXT};}}")
        dialog.resize(850, 680)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 22)
        title = QLabel(recipe['name']); title.setTextFormat(Qt.TextFormat.PlainText); title.setWordWrap(True)
        title.setStyleSheet(f"font-size:22px;font-weight:780;color:{OLIVE};")
        layout.addWidget(title)
        meta = QLabel(self.detail_meta.text()); meta.setStyleSheet(f"color:{MUTED};font-size:12px;"); layout.addWidget(meta)
        heading = QLabel("PREPARACIÓN Y ANOTACIONES")
        heading.setStyleSheet(f"font-weight:700;color:{OLIVE};")
        layout.addWidget(heading)
        content = RichTextEditor(dialog,status=True); content.edit.setObjectName("StepsContent")
        content.load_note(self.notes_controller.store.load(rid))
        dialog.notes_editor = content; dialog.recipe_id = rid
        layout.addWidget(content, 1)
        close = QPushButton("CERRAR"); close.setStyleSheet(SOFT_BUTTON_STYLE); close.clicked.connect(dialog.accept)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignHCenter)
        screen = self.screen()
        if screen:
            available = screen.availableGeometry()
            dialog.resize(min(850, max(320, available.width()-40)), min(680, max(300, available.height()-60)))
        return dialog

    def show_steps(self):
        # Even if the disk is unavailable, the pending text can be opened and rescued.
        self.flush_notes(warn=False)
        dialog = self.build_steps_dialog()
        if dialog is not None:
            controller=self.notes_controller; rid=dialog.recipe_id
            controller.bind(dialog.notes_editor,rid)
            dialog.before_done=self.flush_notes
            try:
                dialog.exec()
            finally:
                # A single controller/timer owns the document at any point in time.
                controller.flush(); controller.bind(self.notes_preview,rid)
                dialog.deleteLater()

    def close_mobile(self):
        if self.mobile_service is not None:
            self.mobile_controller.stop()
            self.mobile_service.close()
            self.mobile_service = None
            self.mobile_controller = None

    def _ensure_mobile_controller(self):
        from .mobile_transfer import MobileTransferService
        from .mobile_transfer_ui import DesktopSessionController, SessionIndicator
        if self.mobile_service is None:
            self.mobile_service = MobileTransferService(self.logger)
            self.mobile_controller = DesktopSessionController(self.mobile_service, self._review_mobile_files, self)
            self.mobile_indicator = SessionIndicator(self.mobile_controller, self)
            self.mobile_session_row.addWidget(self.mobile_indicator)
            self.mobile_controller.changed.connect(self._show_mobile_session_row)
            self._show_mobile_session_row(self.mobile_service.manager.status())
        return self.mobile_controller

    def _show_mobile_session_row(self,status):
        active=bool(status.get('active'))
        if self.mobile_session_host.isHidden()==active:
            self.mobile_session_host.setVisible(active)

    def _review_mobile_files(self, paths, interrupted):
        # Called on the Qt thread only, with an exclusive lease until the import returns.
        if not self.isVisible():
            window = self.window()
            if hasattr(window, 'show_library'):
                window.show_library()
        if interrupted:
            QMessageBox.information(self, 'HEMOS PENSADO', 'El envío quedó incompleto. Revisaremos los archivos válidos recibidos.')
        self.process_import_files(paths)

    def _import_exec(self, dialog):
        # The main header is inaccessible during modal review. Add the same live controls.
        if self.mobile_controller is not None:
            from .mobile_transfer_ui import SessionIndicator
            layout = dialog.layout()
            if isinstance(layout, QVBoxLayout):
                layout.insertWidget(0, SessionIndicator(self.mobile_controller, dialog), 0, Qt.AlignmentFlag.AlignHCenter)
        try:
            return dialog.exec()
        finally:
            # On an application-level quit a nested event loop may return early.
            # Never release the mobile lease while the extraction worker reads it.
            worker = getattr(dialog, "worker", None)
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
                worker.wait()
            # Dialogs are used only synchronously; Qt owns their children.
            if self.mobile_controller is not None:
                from .mobile_transfer_ui import SessionIndicator
                for indicator in dialog.findChildren(SessionIndicator):
                    indicator.hide()
                    indicator.deleteLater()

    def choose_excel(self):
        if not self.flush_notes(): return
        from .import_review_ui import SourceChoiceDialog
        choice = SourceChoiceDialog(self)
        accepted = self._import_exec(choice) == QDialog.DialogCode.Accepted
        source = choice.source
        choice.deleteLater()
        if not accepted:
            return
        if source == 'mobile':
            from .mobile_transfer_ui import MobileTransferDialog
            controller = self._ensure_mobile_controller()
            dialog = MobileTransferDialog(self.mobile_service, self)
            controller.dialog = dialog
            try:
                controller.changed.emit(self.mobile_service.manager.status())
                dialog.exec()
            finally:
                controller.dialog = None
                dialog.deleteLater()
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Seleccionar recetas", "",
            "Archivos admitidos (*.xlsx *.jpg *.jpeg *.png *.webp *.pdf *.docx *.txt)")
        if not paths:
            return
        manager = self.mobile_service.manager if self.mobile_service is not None else None
        if manager is not None and not manager.pause_for_pc():
            QMessageBox.information(self, "HEMOS PENSADO", "Hay una transferencia móvil en curso. Termina el envío o finaliza la sesión antes de cargar desde PC.")
            return
        try:
            self.process_import_files(paths)
        finally:
            if manager is not None:
                manager.resume_pc()

    def process_import_files(self, paths):
        if not self.flush_notes(): return
        # Shared PC/mobile import, no persistence before existing final confirmation.
        from .import_review_ui import MealChoiceDialog, ExtractionDialog, RecipeReviewDialog
        from .recipe_extraction import analyze_recipes
        from pathlib import Path
        if not paths:
            return
        if len(paths) > 40:
            QMessageBox.warning(self, "HEMOS PENSADO", "Selecciona como máximo 40 archivos por operación.")
            return
        default_type = None
        if any(Path(p).suffix.lower() != '.xlsx' for p in paths):
            meal = MealChoiceDialog(self)
            if self._import_exec(meal) != QDialog.DialogCode.Accepted:
                return
            default_type = meal.meal_type
        try:
            extraction = ExtractionDialog(paths, self.service, default_type, self)
            if self._import_exec(extraction) != QDialog.DialogCode.Accepted:
                if extraction.error:
                    QMessageBox.warning(self, "HEMOS PENSADO", extraction.error)
                return
            drafts, excel_recipes, errors = extraction.outcome
            self.logger.info("Carga múltiple: %d archivos, %d borradores, %d recetas Excel, %d errores", len(paths), len(drafts), len(excel_recipes), len(errors))
            if errors:
                self.logger.warning("Errores de lectura: %s", " | ".join(errors))
                QMessageBox.warning(self, "Archivos con incidencias", "\n".join(errors) + "\n\nLos resultados correctos se conservan para revisar.")
            approved = []
            if drafts:
                review = RecipeReviewDialog(drafts, self)
                if self._import_exec(review) != QDialog.DialogCode.Accepted:
                    return
                approved = review.approved_recipes
            if not excel_recipes and not approved:
                QMessageBox.information(self, "HEMOS PENSADO", f"No se ha importado ninguna receta.\nDescartadas: {len(drafts)}\nErrores de lectura: {len(errors)}")
                return
            # A different imported note never replaces a saved note without explicit consent.
            for i, recipe in enumerate(approved):
                prior = self.library_service.existing_preparation(recipe)
                if prior is not None and recipe.preparation == "":
                    # No extracted instructions are not an instruction to erase existing notes.
                    approved[i] = replace(recipe, preparation=None)
                elif prior is not None and recipe.preparation is not None and (prior.content, prior.format) != (recipe.preparation, recipe.preparation_format):
                    answer = QMessageBox.question(self, "Preparación y anotaciones", f"«{recipe.name}» ya tiene anotaciones. ¿Sustituirlas por el nuevo texto?\nElige No para conservar el texto existente.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
                    approved[i] = replace(recipe, replace_preparation=(answer == QMessageBox.StandardButton.Yes))
            analysis = analyze_recipes(self.service, excel_recipes + approved)
            preview = ImportPreviewDialog(analysis, self, discarded=len(drafts)-len(approved), read_errors=errors)
            if self._import_exec(preview) != QDialog.DialogCode.Accepted or analysis.has_errors:
                self.logger.info("Importación no aplicada: cancelada o con conflictos")
                return
            self.service.apply(analysis)
            self.refresh_library()
            QMessageBox.information(self, "HEMOS PENSADO", f"Importación completada.\n\nNuevas: {len(analysis.new_recipes)}\nSin cambios: {len(analysis.unchanged_recipes)}\nActualizadas: {len(analysis.updated_recipes)}\nDescartadas o sin aprobar: {len(drafts)-len(approved)}\nErrores de lectura: {len(errors)}")
        except Exception as exc:
            self.logger.exception("Error durante HEMOS PENSADO: %s", exc)
            QMessageBox.critical(self, "HEMOS PENSADO", f"No se pudo completar la importación.\n\n{exc}")

    def selected_recipe_id(self):
        table = self.tabs.currentWidget()
        return table.selected_recipe_id() if isinstance(table, RecipeTable) else None

    def show_selected_recipe(self, *_):
        if not hasattr(self, 'notes_preview'):
            return
        rid = self.selected_recipe_id()
        data = self.repository.get_recipe(rid) if rid is not None else None
        self.edit_button.setEnabled(data is not None); self.delete_button.setEnabled(data is not None)
        self._detail_selected = data is not None
        self.notes_controller.select(rid if data is not None else None)
        if data is None:
            self.detail_title.setText("Selecciona una receta para ver sus ingredientes")
            self.detail_meta.clear(); self.ingredient_table.setRowCount(0)
            self._schedule_detail_layout()
            return
        recipe, ingredients = data
        self.detail_title.setText(recipe["name"])
        kcal = "Kcal no disponibles" if recipe['kcal'] is None else f"{_display_number(recipe['kcal'])} kcal"
        self.detail_meta.setText(recipe['meal_type'] if recipe['meal_type']==MealType.SHARED.value and recipe['kcal'] is None else f"{recipe['meal_type']} · {kcal}")
        self.ingredient_table.setRowCount(len(ingredients))
        for r, ing in enumerate(ingredients):
            name_item = QTableWidgetItem(ing["name"])
            name_item.setToolTip(ing["name"])
            self.ingredient_table.setItem(r, 0, name_item)
            from .culinary import original_amount
            self.ingredient_table.setItem(r, 1, QTableWidgetItem(original_amount(ing["raw_text"],ing["quantity_value"]) or ing["quantity_value"] or "—"))
            self.ingredient_table.setItem(r, 2, QTableWidgetItem(ing["unit_normalized"] or "—"))
        self._schedule_detail_layout()

    def create_manual(self):
        if not self.flush_notes():return False
        from .manual_recipe_ui import ManualRecipeDialog
        dialog=ManualRecipeDialog(self.library_service,self if self.isVisible() else self.window())
        try:
            if self._import_exec(dialog)!=QDialog.DialogCode.Accepted:return False
            rid=dialog.recipe_id
            if rid is None:return False
            data=self.repository.get_recipe(rid)
            if data is None:return False
            kind=library_type(MealType(data[0]['meal_type']))
            self.refresh_library();self.tabs.setCurrentIndex(LIBRARY_TYPES.index(kind))
            table=self.tables[kind]
            for row in range(table.rowCount()):
                if table.item(row,0).data(Qt.ItemDataRole.UserRole)==rid:
                    table.selectRow(row);break
            return True
        finally:
            dialog.deleteLater()

    def edit_selected(self):
        if not self.flush_notes(): return
        from .import_review_ui import RecipeReviewDialog
        rid = self.selected_recipe_id()
        if rid is None: return
        try:
            draft = self.library_service.draft_for(rid)
            dialog = RecipeReviewDialog([draft], self, edit_mode=True)
            if self._import_exec(dialog) != QDialog.DialogCode.Accepted: return
            if self.library_service.active(rid):
                QMessageBox.information(self,"HEMOS EDITADO","Esta receta pertenece al menú activo. Se conservará su posición. Revisa HEMOS ALMACENADO si cambias ingredientes o unidades.")
            edited=dialog.approved_recipes[0]
            self.library_service.edit(rid, edited)
            self.refresh_library()
            kind=library_type(edited.meal_type,LIBRARY_TYPES[self.tabs.currentIndex()])
            self.tabs.setCurrentIndex(LIBRARY_TYPES.index(kind))
            table=self.tables[kind]
            for row in range(table.rowCount()):
                if table.item(row,0).data(Qt.ItemDataRole.UserRole)==rid:
                    table.selectRow(row); break
        except Exception as exc:
            self.logger.exception("Edición de receta fallida")
            QMessageBox.warning(self,"HEMOS EDITADO",str(exc))

    def delete_selected(self):
        if not self.flush_notes(): return
        rid=self.selected_recipe_id()
        if rid is None: return
        try:
            if self.library_service.active(rid):
                QMessageBox.warning(self,"HEMOS ELIMINADO","Esta receta forma parte del menú activo. Para eliminarla, primero debe dejar de formar parte del menú."); return
            recipe,_=self.repository.get_recipe(rid)
            dialog=QMessageBox(QMessageBox.Icon.Question,"HEMOS ELIMINADO",f"¿Eliminamos «{recipe['name']}» de nuestra biblioteca?",QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,self)
            dialog.setStyleSheet(f"QMessageBox {{background:{CREAM};color:{TEXT};}}"+SOFT_BUTTON_STYLE)
            dialog.button(QMessageBox.StandardButton.Yes).setText("Sí"); dialog.button(QMessageBox.StandardButton.No).setText("No")
            dialog.setDefaultButton(QMessageBox.StandardButton.No)
            dialog.setEscapeButton(QMessageBox.StandardButton.No)
            if dialog.exec()!=QMessageBox.StandardButton.Yes: return
            self.library_service.delete(rid); self.notes_controller.store.discard(rid); self.notes_controller.select(None); self.refresh_library()
        except Exception as exc:
            self.logger.exception("Eliminación de receta fallida")
            QMessageBox.warning(self,"HEMOS ELIMINADO",str(exc))


class HomePage(QWidget):
    weekly_requested = Signal()
    biweekly_requested = Signal()
    monthly_requested = Signal()
    library_requested = Signal()
    exit_requested = Signal()
    connect_requested = Signal()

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
        self.sync_button = QPushButton("HEMOS CONECTADO", self)
        self.sync_button.setAccessibleName("HEMOS CONECTADO")
        self.sync_button.setStyleSheet(SOFT_BUTTON_STYLE+"QPushButton {font-size:11px;padding:5px 10px;border-radius:12px;}")
        self.sync_button.clicked.connect(lambda: self.connect_requested.emit())
        self.biweekly_button.clicked.connect(lambda: self.biweekly_requested.emit())
        self.monthly_button.clicked.connect(lambda: self.monthly_requested.emit())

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
        # Portada.png still contains the old decorative icons. FIX02 keeps the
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
            container = QRect(
                int(round(x0 + src.x() * scale)),
                int(round(y0 + src.y() * scale)),
                max(90, int(round(src.width() * scale))),
                max(60, int(round(src.height() * scale))),
            )
            if key in ("weekly", "biweekly", "monthly"):
                target_w = min(container.width() - 28, max(180, int(container.width() * 0.82)))
                target_h = min(container.height() - 28, max(96, int(container.height() * 0.64)))
            else:
                target_w = min(container.width() - 24, max(210, int(container.width() * 0.80)))
                target_h = min(container.height() - 22, max(70, int(container.height() * 0.56)))
            rect = QRect(0, 0, target_w, target_h)
            rect.moveCenter(container.center())
            button.setGeometry(rect)
        self.sync_button.setGeometry(max(12,self.width()-190),12,min(174,self.width()-24),32)


class FreezerPage(BackgroundImagePage):
    back_requested=Signal()
    def __init__(self,repo,parent=None):
        super().__init__("assets/FondoInterior.png",parent);self.repo=repo;self._data=[];self._editing=False
        palette=self.palette();palette.setColor(QPalette.ColorRole.Highlight,QColor("#e4d7c5"));palette.setColor(QPalette.ColorRole.HighlightedText,QColor(TEXT));self.setPalette(palette)
        root=QVBoxLayout(self);root.setContentsMargins(30,22,30,24);root.setSpacing(14)
        top=QHBoxLayout();self.back_button=QPushButton("← SEMANAL");self.back_button.setStyleSheet(SOFT_BUTTON_STYLE);self.back_button.clicked.connect(self.back_requested.emit);top.addWidget(self.back_button);top.addStretch()
        self.presence_header=top;root.addLayout(top)
        panel=QFrame();panel.setObjectName("FreezerPanel");panel.setStyleSheet("QFrame#FreezerPanel {background:rgba(255,250,241,239);border:1px solid #ded2bd;border-radius:20px;}");panel.setMaximumWidth(1120);panel.setMinimumWidth(820);root.addWidget(panel,1,Qt.AlignmentFlag.AlignHCenter);root=QVBoxLayout(panel);root.setContentsMargins(24,22,24,22);root.setSpacing(12)
        title=QLabel("❄  HEMOS CONGELADO");title.setStyleSheet(f"font-size: 26px;font-weight:800;color:{OLIVE};background:transparent;");title.setAlignment(Qt.AlignmentFlag.AlignCenter);root.addWidget(title)
        filters=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText("Buscar receta…");self.search.setMinimumHeight(36);self.search.setStyleSheet("QLineEdit {background:#fffaf1;border:1px solid #ded2bd;border-radius:10px;padding:6px 12px;selection-background-color:#e4d7c5;selection-color:#3f4635;} QLineEdit:focus {border:1px solid #4d563c;}");self.search.textChanged.connect(self.render);filters.addWidget(self.search,1)
        self.positive=QCheckBox("Solo con existencias");self.positive.toggled.connect(self.render);filters.addWidget(self.positive);root.addLayout(filters)
        self.table=QTableWidget(0,3);self.table.setHorizontalHeaderLabels(["PLATO","DISPONIBLES","ÚLTIMO GASTO"]);self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems);self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents);self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
        self.table.setStyleSheet("QTableWidget {background:#fffaf1;alternate-background-color:#f6eddf;border:1px solid #ded2bd;border-radius:10px;selection-background-color:#e4d7c5;selection-color:#3f4635;outline:0;} QTableWidget::item:selected {background:#e4d7c5;color:#3f4635;} QTableWidget::item:focus {border:1px solid #a79e84;} QHeaderView::section {background:#eee3cf;padding:8px;font-weight:700;}")
        self.table.setAlternatingRowColors(True);self.table.verticalHeader().setDefaultSectionSize(38);self.table.verticalHeader().hide();self.table.cellClicked.connect(self._cell_clicked);self.table.installEventFilter(self);root.addWidget(self.table,1)
    def enter(self):
        self._data=self.repo.inventory();self.render()
    def sync_refresh(self):
        data=self.repo.inventory()
        if data==self._data:return False
        self._data=data;self.render();return True
    def render(self,*_):
        from .freezer import last_expense
        from .pantry_catalog import accentless_key
        current=self.table.item(self.table.currentRow(),0)
        selected=current.data(Qt.ItemDataRole.UserRole) if current else None
        query=accentless_key(self.search.text())
        rows=[(rid,name,d) for rid,name,d in self._data if query in accentless_key(name) and (not self.positive.isChecked() or d['available']>0)]
        self.table.setRowCount(len(rows))
        for i,(rid,name,d) in enumerate(rows):
            last=last_expense(d)
            note="Sin gastos registrados" if last is None else f"{last[0]} raciones · {date.fromisoformat(last[1]):%d/%m/%Y} – {date.fromisoformat(last[2]):%d/%m/%Y}"
            for j,text in enumerate((name,str(d['available']),note)):
                item=QTableWidgetItem(text);item.setData(Qt.ItemDataRole.UserRole,rid);self.table.setItem(i,j,item)
                if j==1:item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if rid==selected:self.table.setCurrentCell(i,1)
    def eventFilter(self,obj,event):
        if obj is self.table and event.type()==QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space) and self.table.currentColumn()==1 and self.table.currentRow()>=0 and not self._editing:
            self.edit(self.table.currentRow());return True
        return super().eventFilter(obj,event)

    def _cell_clicked(self,row,column):
        if column==1 and not self._editing:self.edit(row)
    def edit(self,row):
        from .freezer import MAX_BALANCE
        item=self.table.item(row,1)
        if item is None:return
        rid=item.data(Qt.ItemDataRole.UserRole)
        record=next((x for x in self._data if x[0]==rid),None)
        if not record:return
        old=record[2]['available'];self._editing=True
        try:
            dialog=QInputDialog(self);dialog.setWindowTitle("HEMOS CONGELADO");dialog.setLabelText(record[1]+" · Raciones disponibles");dialog.setStyleSheet(SOFT_BUTTON_STYLE+" QSpinBox, QLineEdit {selection-background-color:#e4d7c5;selection-color:#3f4635;}");dialog.setInputMode(QInputDialog.InputMode.IntInput);dialog.setIntRange(0,MAX_BALANCE);dialog.setIntValue(old);dialog.setOkButtonText("Guardar");dialog.setCancelButtonText("Cancelar")
            ok=dialog.exec()==QDialog.DialogCode.Accepted;value=dialog.intValue();dialog.deleteLater()
            if ok:self.repo.set_balance(rid,value,expected=old);self.enter()
        except Exception as exc:QMessageBox.warning(self,"HEMOS CONGELADO",str(exc));self.enter()
        finally:self._editing=False


class DayCard(QFrame):
    lock_requested = Signal(object, object, bool)
    refresh_requested = Signal(object, object)
    manual_requested = Signal(object, object)
    DEFAULT_WIDTH = 260
    DEFAULT_HEIGHT = 252

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DayCard")
        self.resize(self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(
            f"""
            QFrame#DayCard {{
                background: qlineargradient(x1:0, y1:0, x2:0.92, y2:1,
                            stop:0 #f9e89b, stop:0.55 #f5e083, stop:1 #f0d66f);
                border: 1px solid rgba(183, 155, 74, 145);
                border-radius: 14px;
            }}
            QLabel {{ color: {TEXT}; background: transparent; border: none; }}
            """
        )
        _apply_soft_shadow(self, blur=15, y_offset=3, alpha=32)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 5, 12, 10)
        layout.setSpacing(3)

        tape_row = QHBoxLayout()
        tape_row.setContentsMargins(0, 0, 0, 0)
        tape_row.addStretch()
        self.tape = QFrame()
        self.tape.setObjectName("Tape")
        self.tape.setFixedSize(62, 10)
        self.tape.setStyleSheet(
            "QFrame#Tape { background: rgba(237, 226, 190, 228); "
            "border: 1px solid rgba(186, 165, 112, 85); border-radius: 3px; }"
        )
        tape_row.addWidget(self.tape)
        tape_row.addStretch()
        layout.addLayout(tape_row)

        self.day_label = QLabel("DÍA")
        self.day_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.day_label.setStyleSheet(f"font-size: 17px; font-weight: 860; color: {OLIVE};")
        layout.addWidget(self.day_label)

        self.date_label = QLabel("DD/MM/AAAA")
        self.date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.date_label.setStyleSheet("font-size: 12px; color: #686556;")
        layout.addWidget(self.date_label)
        layout.addSpacing(2)

        self.slot_date = None
        self.lock_buttons = {}
        self.refresh_buttons = {}
        self.manual_buttons = {}
        comida_title = QLabel("COMIDA")
        comida_title.setStyleSheet(f"font-size: 11px; font-weight: 850; color: {TERRACOTTA};")
        layout.addLayout(self._meal_header(comida_title, MealType.COMIDA))

        self.comida_label = QLabel("—")
        self.comida_label.setWordWrap(True)
        self.comida_label.setTextFormat(Qt.TextFormat.PlainText)
        self.comida_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.comida_label.setStyleSheet("font-size: 13px; font-weight: 640; line-height: 1.2;")
        layout.addWidget(self.comida_label)

        cena_title = QLabel("CENA")
        cena_title.setStyleSheet(f"font-size: 11px; font-weight: 850; color: {TERRACOTTA};")
        layout.addLayout(self._meal_header(cena_title, MealType.CENA))

        self.cena_label = QLabel("—")
        self.cena_label.setWordWrap(True)
        self.cena_label.setTextFormat(Qt.TextFormat.PlainText)
        self.cena_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.cena_label.setStyleSheet("font-size: 13px; font-weight: 640; line-height: 1.2;")
        layout.addWidget(self.cena_label)
        layout.addStretch(1)

    def _meal_header(self, title, kind):
        row = QHBoxLayout(); row.setContentsMargins(0,0,0,0); row.setSpacing(3)
        row.addWidget(title); row.addStretch()
        for action in ("lock", "refresh", "manual"):
            button = QToolButton(self)
            button.setObjectName(f"{kind.value.lower()}_{action}")
            button.setFixedSize(26,26); button.setIconSize(QSize(17,17))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet("QToolButton {background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 1px;} QToolButton:hover {background: #fdf2be; border-color: #b69a54;} QToolButton:checked {background: #4d563c; border-color: #4d563c;} QToolButton:focus {border:1px solid #78643d;} QToolButton:disabled {background: transparent; border-color: transparent;}")
            if action == "lock":
                button.setCheckable(True)
                self.lock_buttons[kind] = button
                button.clicked.connect(lambda checked,k=kind: self.lock_requested.emit(self.slot_date,k,checked))
            elif action == "refresh":
                self.refresh_buttons[kind] = button
                button.setIcon(QIcon(str(resource_path("assets/icons/refresh_recipe.svg"))))
                button.clicked.connect(lambda _checked=False,k=kind: self.refresh_requested.emit(self.slot_date,k))
            else:
                self.manual_buttons[kind] = button
                button.setIcon(QIcon(str(resource_path("assets/icons/edit_recipe.svg"))))
                button.clicked.connect(lambda _checked=False,k=kind: self.manual_requested.emit(self.slot_date,k))
            row.addWidget(button)
        self.set_locked(kind,False)
        return row

    def set_locked(self, kind, locked):
        button = self.lock_buttons[kind]; button.setChecked(locked)
        action = "Desbloquear receta" if locked else "Bloquear receta"
        if button.toolTip() != action or button.icon().isNull():
            button.setIcon(QIcon(str(resource_path("assets/icons/lock_closed.svg" if locked else "assets/icons/lock_open.svg"))))
            button.setToolTip(action); button.setAccessibleName(f"{kind.value}: {action}")
        refresh = self.refresh_buttons[kind]; refresh.setEnabled(not locked)
        refresh.setToolTip("Receta bloqueada" if locked else "Cambiar receta")
        refresh.setAccessibleName(f"{kind.value}: Cambiar receta")
        manual=self.manual_buttons[kind];manual.setEnabled(not locked)
        manual.setToolTip("Desbloquea la receta para editarla" if locked else "Elegir receta manualmente")
        manual.setAccessibleName(f"{kind.value}: Editar receta manualmente")

    def set_card_width(self, width: int):
        self.setFixedWidth(max(1, int(width)))

    def content_height(self, width):
        self.ensurePolished()
        layout=self.layout(); margins=layout.contentsMargins()
        # Qt computes wrapped text height with the actual styled label metrics.
        inner=max(1,width-margins.left()-margins.right()-4)
        for label in (self.comida_label,self.cena_label):
            label.ensurePolished()
            label.setMinimumHeight(max(label.fontMetrics().height(),label.heightForWidth(inner)))
        return max(156,layout.minimumSize().height()+4,
                   layout.heightForWidth(width)+4)

    def set_card_size(self,width,height):
        self.set_card_width(width)
        self.setFixedHeight(height)

    def set_day_plan(self, slot_date: date, comida: str, cena: str, comida_locked=False, cena_locked=False):
        self.slot_date = slot_date
        self.set_locked(MealType.COMIDA, comida_locked)
        self.set_locked(MealType.CENA, cena_locked)
        self.day_label.setText(DAY_NAMES_ES[slot_date.weekday()])
        self.date_label.setText(slot_date.strftime("%d/%m/%Y"))
        self.comida_label.setText(comida)
        self.cena_label.setText(cena)
        self.show()


class ManualPlanDialog(QDialog):
    def __init__(self, slot, candidates, parent=None):
        super().__init__(parent)
        self.setWindowTitle("EDITAR MENÚ")
        self.setObjectName("ManualPlanDialog")
        self.resize(650,520)
        self.setStyleSheet(f"QDialog {{background:{CREAM};color:{TEXT};}}"+SOFT_BUTTON_STYLE)
        self.recipe_id=None
        self.candidates=candidates
        layout=QVBoxLayout(self)
        heading=QLabel(f"{DAY_NAMES_ES[slot.slot_date.weekday()]} · {slot.slot_date:%d/%m/%Y} · {slot.meal_type.value}")
        heading.setStyleSheet(f"font-size:20px;font-weight:800;color:{OLIVE};")
        layout.addWidget(heading)
        current=QLabel("Plato actual: "+slot.recipe_name);current.setTextFormat(Qt.TextFormat.PlainText);current.setWordWrap(True);layout.addWidget(current)
        filters=QHBoxLayout()
        self.search=QLineEdit();self.search.setPlaceholderText("Buscar receta…");self.search.setAccessibleName("Buscar receta")
        self.category=ModernComboBox();self.category.addItems(["Todas",slot.meal_type.value,"COMIDA Y CENA"]);self.category.setAccessibleName("Categoría")
        filters.addWidget(self.search,1);filters.addWidget(self.category);layout.addLayout(filters)
        self.table=QTableWidget(0,2);self.table.setHorizontalHeaderLabels(["Receta","Categoría"])
        self.table.verticalHeader().hide()
        self.table.setStyleSheet(f"QTableWidget {{background:#fffaf1;color:{TEXT};border:1px solid {BORDER};border-radius:8px;gridline-color:{BORDER};selection-background-color:{OLIVE};selection-color:white;}} QHeaderView::section {{background:#eee5d6;color:{OLIVE};padding:6px;border:0;}}")
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True);layout.addWidget(self.table,1)
        actions=QHBoxLayout();cancel=QPushButton("CANCELAR");cancel.clicked.connect(self.reject);actions.addWidget(cancel)
        self.confirm=QPushButton("HEMOS ELEGIDO");self.confirm.setStyleSheet(PRIMARY_BUTTON_STYLE);self.confirm.clicked.connect(self._accept);actions.addWidget(self.confirm);layout.addLayout(actions)
        self.search.textChanged.connect(self._render);self.category.currentIndexChanged.connect(self._render)
        self.table.itemSelectionChanged.connect(lambda: self.confirm.setEnabled(bool(self.table.selectedItems())))
        self.table.cellDoubleClicked.connect(lambda *_: self._accept())
        self._render()

    def _render(self,*_):
        from .pantry_catalog import accentless_key
        query=accentless_key(self.search.text())
        category=self.category.currentText()
        rows=sorted((r for r in self.candidates if query in accentless_key(r.name) and (category=="Todas" or r.meal_type.value==category)),key=lambda r:accentless_key(r.name))
        self.table.clearSelection();self.table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            item=QTableWidgetItem(r.name);item.setData(Qt.ItemDataRole.UserRole,r.recipe_id)
            self.table.setItem(i,0,item);self.table.setItem(i,1,QTableWidgetItem(r.meal_type.value))
        self.table.resizeRowsToContents();self.confirm.setEnabled(False)

    def _accept(self):
        row=self.table.currentRow()
        if row>=0 and self.table.selectedItems():
            self.recipe_id=self.table.item(row,0).data(Qt.ItemDataRole.UserRole)
            self.accept()


class WeeklyPage(BackgroundImagePage):
    back_requested = Signal()
    pantry_requested = Signal()
    freezer_requested = Signal()
    shopping_requested = Signal()
    active_requested = Signal(str)

    def __init__(self, planning_service: WeeklyPlanningService, logger: logging.Logger, parent=None):
        super().__init__("assets/FondoInterior.png", parent)
        self.planning_service = planning_service
        self.logger = logger
        self.current_plan: WeeklyPlan | None = None
        self.active_plan: WeeklyPlan | None = None
        self.period_type = "weekly"
        self.page_index = 0
        self._editing_plan = False
        self._generation_future = None
        self._generation_executor = None
        self._generation_progress = None
        self._generation_timer = QTimer(self)
        self._generation_timer.setInterval(50)
        self._generation_timer.timeout.connect(self._finish_long_generation)
        self.setObjectName("WeeklyPage")
        self.setMinimumSize(640, 380)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 10, 22, 12)
        root.setSpacing(7)

        top = QHBoxLayout()
        back = QPushButton("← INICIO")
        back.setAccessibleName("INICIO")
        back.setMinimumHeight(36)
        back.setStyleSheet(SOFT_BUTTON_STYLE + "QPushButton {padding:6px 14px;}")
        back.clicked.connect(lambda: self.back_requested.emit())
        top.addWidget(back)
        top.addStretch()
        self.lock_actions = QWidget()
        lock_row = QHBoxLayout(self.lock_actions); lock_row.setContentsMargins(0,0,0,0); lock_row.setSpacing(5)
        self.lock_count = QLabel("0 de 14 recetas bloqueadas")
        self.lock_count.setStyleSheet(f"color: {OLIVE}; background: transparent; font-size: 12px; font-weight: 650;")
        lock_row.addWidget(self.lock_count)
        self.lock_all_button = QPushButton("BLOQUEAR TODAS")
        self.unlock_all_button = QPushButton("DESBLOQUEAR TODAS")
        for button,locked in ((self.lock_all_button,True),(self.unlock_all_button,False)):
            button.setStyleSheet(SOFT_BUTTON_STYLE + "QPushButton {font-size:11px; padding:5px 8px; min-height:24px;}")
            button.setIcon(QIcon(str(resource_path("assets/icons/lock_open.svg" if not locked else "assets/icons/lock_group.svg"))))
            button.clicked.connect(lambda _=False, value=locked: self._edit_plan(lambda: self.planning_service.set_all_locked(value,expected=self.current_plan)))
            lock_row.addWidget(button)
        top.addWidget(self.lock_actions); self.lock_actions.hide()
        self.presence_header=top
        root.addLayout(top)
        # Only used at compact widths; remains inside the page background.
        self.presence_overflow_host=QWidget()
        self.presence_overflow=QHBoxLayout(self.presence_overflow_host);self.presence_overflow.setContentsMargins(0,0,0,0);self.presence_overflow.addStretch()
        self.presence_overflow_host.hide();root.addWidget(self.presence_overflow_host)

        self.header_panel = QFrame()
        self.header_panel.setObjectName("WeeklyHeaderPanel")
        self.header_panel.setMinimumWidth(520)
        self.header_panel.setMaximumWidth(900)
        self.header_panel.setStyleSheet(
            "QFrame#WeeklyHeaderPanel { background: rgba(255,250,242,232); "
            "border: 1px solid rgba(222,210,194,175); border-radius: 22px; }"
        )
        _apply_soft_shadow(self.header_panel, blur=17, y_offset=3, alpha=30)
        panel = QVBoxLayout(self.header_panel)
        panel.setContentsMargins(20, 9, 20, 9)
        panel.setSpacing(6)

        title = QLabel("HEMOS ELEGIDO SEMANA")
        self.period_title = title
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            f"font-size: 25px; font-weight: 850; color: {OLIVE}; letter-spacing: 1px; background: transparent;"
        )
        panel.addWidget(title)

        selector_row = QHBoxLayout()
        selector_row.addStretch()
        selector_row.setSpacing(12)

        self.date_shell = QFrame()
        self.date_shell.setObjectName("DateShell")
        self.date_shell.setStyleSheet(
            f"""
            QFrame#DateShell {{
                background: rgba(255,250,241,246);
                border: 1px solid rgba(217,205,187,215);
                border-radius: 14px;
            }}
            QFrame#DateShell:hover {{ border-color: #b48e69; }}
            """
        )
        date_shell_layout = QHBoxLayout(self.date_shell)
        date_shell_layout.setContentsMargins(10, 1, 5, 1)
        date_shell_layout.setSpacing(0)

        self.date_edit = QDateEdit()
        self.date_edit.setDisplayFormat("dd/MM/yyyy")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setReadOnly(True)
        self.date_edit.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.date_edit.setMinimumWidth(136)
        self.date_edit.setMinimumHeight(38)
        self.date_edit.setFrame(False)
        self.date_edit.setCalendarPopup(False)
        self.date_edit.setStyleSheet(
            f"""
            QDateEdit {{
                background: transparent; color: {TEXT}; border: none; padding: 4px 6px;
                font-size: 16px; font-weight: 500;
            }}
            QDateEdit:focus {{ background: rgba(232,222,205,125); border-radius: 9px; }}
            """
        )
        self.date_edit.setAccessibleName("Fecha inicial de la semana")
        self.date_edit.installEventFilter(self)
        self.date_line_edit = self.date_edit.lineEdit()
        self.date_line_edit.installEventFilter(self)
        self.date_shell.installEventFilter(self)
        date_shell_layout.addWidget(self.date_edit)

        self.calendar_button = QPushButton()
        arrow_icon = QIcon(str(resource_path("assets/icons/chevron.svg")))
        self.calendar_button.setIcon(arrow_icon)
        self.calendar_button.setIconSize(QSize(18,18))
        self.calendar_button.setAccessibleName("ABRIR CALENDARIO")
        self.calendar_button.setToolTip("Abrir calendario")
        self.calendar_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calendar_button.setFixedSize(32, 32)
        self.calendar_button.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent; color: {OLIVE}; border: none; border-radius: 11px;
                font-size: 18px; font-weight: 800; padding-bottom: 2px;
            }}
            QPushButton:hover {{ background: rgba(236,226,208,235); color: {TERRACOTTA}; }}
            QPushButton:focus {{ border: 1px solid #788264; }}
            QPushButton:pressed {{ background: rgba(225,214,194,235); }}
            """
        )
        self.calendar_button.clicked.connect(self._toggle_calendar_popup)
        date_shell_layout.addWidget(self.calendar_button)

        selector_row.addWidget(self.date_shell)
        self.decide_button = QPushButton("HEMOS DECIDIDO")
        self.decide_button.setAccessibleName("HEMOS DECIDIDO")
        self.decide_button.setMinimumSize(210, 42)
        self.decide_button.setStyleSheet(PRIMARY_BUTTON_STYLE + "QPushButton { font-size: 16px; padding: 7px 16px; }")
        self.decide_button.clicked.connect(self.generate_week)
        selector_row.addWidget(self.decide_button)
        selector_row.addStretch()
        panel.addLayout(selector_row)

        self.period_preview = QLabel("")
        self.period_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.period_preview.setStyleSheet(f"font-size:12px;color:{OLIVE};background:transparent;")
        panel.addWidget(self.period_preview)
        self.period_preview.hide()
        self.active_button = QPushButton("VOLVER AL PLAN ACTIVO")
        self.active_button.setStyleSheet(SOFT_BUTTON_STYLE)
        self.active_button.clicked.connect(lambda: self.active_requested.emit(self.active_plan.period_type) if self.active_plan else None)
        panel.addWidget(self.active_button,0,Qt.AlignmentFlag.AlignHCenter)
        self.active_button.hide()
        self.helper_message = QLabel("")
        self.helper_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.helper_message.setStyleSheet(
            "font-size: 12px; color: #7b7568; background: transparent; padding: 0 4px;"
        )
        panel.addWidget(self.helper_message)
        self.helper_message.setWordWrap(True)
        self.helper_message.hide()
        self.date_edit.dateChanged.connect(self._update_date_hint)

        # Conservado por compatibilidad de tests/regresión, pero oculto al usuario final.
        self.plan_status = QLabel("")
        self.plan_status.setVisible(False)
        panel.addWidget(self.plan_status)

        root.addWidget(self.header_panel, 0, Qt.AlignmentFlag.AlignHCenter)

        # Acciones de BLOCK 03: solo visibles cuando existe PLAN SEMANAL ACTIVO.
        self.future_actions_slot = QFrame()
        self.future_actions_slot.setObjectName("FutureWeeklyActionsSlot")
        self.future_actions_slot.setMinimumHeight(42)
        self.future_actions_slot.setStyleSheet(
            "QFrame#FutureWeeklyActionsSlot { background: transparent; border: none; }"
        )
        actions_layout = QHBoxLayout(self.future_actions_slot)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(8)
        actions_layout.addStretch()
        self.pantry_button = QPushButton("HEMOS ALMACENADO")
        self.pantry_button.setAccessibleName("HEMOS ALMACENADO")
        self.pantry_button.setMinimumSize(150, 42);self.pantry_button.setMaximumWidth(220);self.pantry_button.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.pantry_button.setStyleSheet(SOFT_BUTTON_STYLE + "QPushButton { font-size: 15px; padding: 7px 15px; }")
        self.pantry_button.clicked.connect(lambda: self.pantry_requested.emit())
        actions_layout.addWidget(self.pantry_button,1)
        self.freezer_button=QPushButton("HEMOS CONGELADO")
        self.freezer_button.setAccessibleName("HEMOS CONGELADO")
        self.freezer_button.setMinimumSize(150,42);self.freezer_button.setMaximumWidth(220)
        self.freezer_button.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.freezer_button.setStyleSheet(SOFT_BUTTON_STYLE + "QPushButton { font-size: 15px; padding: 7px 10px; }")
        self.freezer_button.clicked.connect(self.freezer_requested.emit)
        actions_layout.addWidget(self.freezer_button,1)
        self.shopping_button = QPushButton("HEMOS COMPRADO")
        self.shopping_button.setAccessibleName("HEMOS COMPRADO")
        self.shopping_button.setMinimumSize(150,42);self.shopping_button.setMaximumWidth(220);self.shopping_button.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.shopping_button.setStyleSheet(PRIMARY_BUTTON_STYLE + "QPushButton { font-size: 15px; padding: 7px 15px; }")
        self.shopping_button.clicked.connect(lambda: self.shopping_requested.emit())
        actions_layout.addWidget(self.shopping_button,1)
        actions_layout.addStretch()
        self.pantry_button.hide();self.shopping_button.hide();self.future_actions_slot.show()
        root.addWidget(self.future_actions_slot)

        self.page_navigation = QWidget()
        nav = QHBoxLayout(self.page_navigation); nav.setContentsMargins(0,0,0,0); nav.setSpacing(5)
        nav.addStretch(1)
        self.prev_page = QPushButton("←"); self.next_page = QPushButton("→")
        self.prev_page.setToolTip("Semana anterior"); self.next_page.setToolTip("Semana siguiente")
        self.page_label = QLabel(""); self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label_font=self.page_label.font(); label_font.setBold(True); self.page_label.setFont(label_font)
        self.page_label.setStyleSheet(f"color:{OLIVE};background:transparent;font-weight:bold;")
        self.page_buttons = [QPushButton(str(i+1)) for i in range(5)]
        for b in [self.prev_page,self.next_page,*self.page_buttons]:
            b.setFixedSize(34,32)
            b.setStyleSheet(SOFT_BUTTON_STYLE+f"""
                QPushButton {{padding:0px;min-height:0px;border-radius:8px;color:{OLIVE};font-weight:bold;}}
                QPushButton:hover {{background:#eee3d2;border:1px solid {TERRACOTTA};color:{OLIVE};}}
                QPushButton:checked {{background:{OLIVE};color:#ffffff;border:1px solid {OLIVE};font-weight:bold;}}
                QPushButton:checked:hover {{background:{OLIVE_HOVER};color:#ffffff;}}
                QPushButton:focus {{border:2px solid {TERRACOTTA};}}
                QPushButton:disabled {{background:#eee9df;color:#a6a194;border:1px solid #ded2c2;}}
            """)
        self.prev_page.clicked.connect(lambda: self.set_page(self.page_index-1))
        self.next_page.clicked.connect(lambda: self.set_page(self.page_index+1))
        nav.addWidget(self.prev_page); nav.addWidget(self.page_label); nav.addWidget(self.next_page)
        for i,b in enumerate(self.page_buttons):
            b.setCheckable(True); b.clicked.connect(lambda _=False,index=i:self.set_page(index)); nav.addWidget(b)
        nav.addStretch(1); root.addWidget(self.page_navigation); self.page_navigation.hide()
        self.cards_scroll = QScrollArea()
        self.cards_scroll.setObjectName("WeeklyCardsScroll")
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards_scroll.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }"
            "QScrollBar:vertical { background: transparent; width: 11px; margin: 3px 2px; }"
            "QScrollBar::handle:vertical { background: rgba(129, 133, 111, 120); min-height: 28px; border-radius: 5px; }"
            "QScrollBar::handle:vertical:hover { background: rgba(129, 133, 111, 175); }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )
        self.cards_canvas = QWidget()
        self.cards_canvas.setObjectName("WeeklyCardsCanvas")
        self.cards_canvas.setStyleSheet("QWidget#WeeklyCardsCanvas { background: transparent; }")
        self.cards_layout = QVBoxLayout(self.cards_canvas)
        self.cards_layout.setContentsMargins(12, 4, 12, 12)
        self.cards_layout.setSpacing(12)

        self.top_row = QHBoxLayout()
        self.top_row.setContentsMargins(0, 0, 0, 0)
        self.top_row.setSpacing(12)
        self.bottom_row = QHBoxLayout()
        self.bottom_row.setContentsMargins(0, 0, 0, 0)
        self.bottom_row.setSpacing(12)

        self.day_cards = [DayCard() for _ in range(7)]
        self._card_rows = [self.top_row,self.bottom_row]
        self._card_columns = None
        self.cards_layout.addLayout(self.top_row)
        self.cards_layout.addLayout(self.bottom_row)
        self.cards_layout.addStretch(1)
        for card in self.day_cards:
            card.setParent(self.cards_canvas); card.hide()
            card.lock_requested.connect(self._lock_slot)
            card.refresh_requested.connect(self._refresh_slot)
            card.manual_requested.connect(self._manual_slot)
        self._arrange_card_rows(4)
        self.cards_scroll.setWidget(self.cards_canvas)
        root.addWidget(self.cards_scroll, 1)
        self._cards_timer=QTimer(self); self._cards_timer.setSingleShot(True)
        self._cards_timer.timeout.connect(self._update_day_card_sizes)
        self._cards_viewport = self.cards_scroll.viewport()
        self._cards_viewport.installEventFilter(self)

        self.calendar_popup = QFrame(self, Qt.WindowType.Popup)
        self.calendar_popup.setObjectName("CalendarPopup")
        self.calendar_popup.setStyleSheet(
            f"""
            QFrame#CalendarPopup {{
                background: rgba(255, 250, 241, 248);
                border: 1px solid rgba(214,202,184,210);
                border-radius: 14px;
            }}
            """
        )
        _apply_soft_shadow(self.calendar_popup, blur=16, y_offset=4, alpha=36)
        popup_layout = QVBoxLayout(self.calendar_popup)
        popup_layout.setContentsMargins(8, 8, 8, 8)
        popup_layout.setSpacing(0)

        self.calendar_widget = ReadableCalendarWidget(self.calendar_popup)
        self.calendar_widget.setLocale(QLocale("es_ES"))
        self.calendar_widget.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
        self.calendar_widget.setHorizontalHeaderFormat(
            QCalendarWidget.HorizontalHeaderFormat.ShortDayNames
        )
        self.calendar_widget.setVerticalHeaderFormat(
            QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader
        )
        self.calendar_widget.setNavigationBarVisible(True)
        self.calendar_widget.setGridVisible(False)
        self.calendar_widget.activated.connect(self._calendar_date_chosen)
        self.calendar_widget.setStyleSheet(
            f"""
            QCalendarWidget {{
                background: transparent; color: {TEXT}; border: none;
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
        for object_name,angle in (("qt_calendar_prevmonth",90),("qt_calendar_nextmonth",-90)):
            nav=self.calendar_widget.findChild(QToolButton,object_name)
            if nav is not None:
                nav.setArrowType(Qt.ArrowType.NoArrow)
                nav.setIcon(QIcon(arrow_icon.pixmap(24,24).transformed(QTransform().rotate(angle),Qt.TransformationMode.SmoothTransformation)))
                nav.setIconSize(QSize(20,20))
        header_format = QTextCharFormat()
        header_format.setForeground(QColor(OLIVE))
        header_format.setFontWeight(750)
        self.calendar_widget.setHeaderTextFormat(header_format)
        weekend_format = QTextCharFormat()
        weekend_format.setForeground(QColor("#8b715d"))
        self.calendar_widget.setWeekdayTextFormat(Qt.DayOfWeek.Saturday, weekend_format)
        self.calendar_widget.setWeekdayTextFormat(Qt.DayOfWeek.Sunday, weekend_format)
        self.calendar_widget.currentPageChanged.connect(self._refresh_calendar_formats)
        self.calendar_widget.clicked.connect(self._calendar_date_chosen)
        self.calendar_widget.selectionChanged.connect(self._calendar_selection_changed)
        popup_layout.addWidget(self.calendar_widget)
        self._refresh_calendar_formats(
            self.calendar_widget.yearShown(), self.calendar_widget.monthShown()
        )
        self.calendar_popup.adjustSize()

        self._sync_calendar_from_editor(self.date_edit.date())

    def eventFilter(self, obj, event):
        if any(obj is getattr(self,name,None) for name in ("date_edit","date_line_edit","date_shell")):
            if event.type() == QEvent.Type.MouseButtonPress or (event.type()==QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Space,Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_F4)):
                self._toggle_calendar_popup()
                return True
        if obj is getattr(self,"_cards_viewport",None) and event.type() in (QEvent.Type.Resize,QEvent.Type.Show):
            self._schedule_cards()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_cards()
        if hasattr(self,"calendar_popup") and self.calendar_popup.isVisible():
            self._position_calendar_popup()

    def _refresh_calendar_formats(self, year: int, month: int):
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

    def _toggle_calendar_popup(self):
        if self.calendar_popup.isVisible():
            self.calendar_popup.hide()
        else:
            self._show_calendar_popup()

    def _show_calendar_popup(self):
        self._sync_calendar_from_editor(self.date_edit.date())
        self.calendar_popup.adjustSize()
        self._position_calendar_popup()
        self.calendar_popup.show()
        self.calendar_popup.raise_()
        self.calendar_widget.setFocus(Qt.FocusReason.PopupFocusReason)

    def _position_calendar_popup(self):
        popup_size = self.calendar_popup.sizeHint()
        global_pos = self.date_shell.mapToGlobal(QPoint(0, self.date_shell.height() + 8))
        x = global_pos.x()
        y = global_pos.y()
        screen = self.window().screen() if self.window() and self.window().screen() else None
        if screen is not None:
            available = screen.availableGeometry()
            if y + popup_size.height() > available.bottom()+1:
                y = global_pos.y() - self.date_shell.height() - popup_size.height() - 12
            x=max(available.left(),min(x,available.right()+1-popup_size.width()))
            y=max(available.top(),min(y,available.bottom()+1-popup_size.height()))
        self.calendar_popup.move(QPoint(x, y))
        self.calendar_popup.resize(popup_size)

    def _sync_calendar_from_editor(self, qdate: QDate):
        self.calendar_widget.blockSignals(True)
        self.calendar_widget.setSelectedDate(qdate)
        self.calendar_widget.setCurrentPage(qdate.year(), qdate.month())
        self.calendar_widget.blockSignals(False)
        self._refresh_calendar_formats(qdate.year(), qdate.month())

    def _calendar_date_chosen(self, qdate: QDate):
        self.date_edit.setDate(qdate)
        self.calendar_popup.hide()

    def _calendar_selection_changed(self):
        selected = self.calendar_widget.selectedDate()
        if selected.isValid():
            self.date_edit.setDate(selected)

    def _schedule_cards(self):
        if hasattr(self,'_cards_timer') and not self._cards_timer.isActive():
            self._cards_timer.start(0)

    def _arrange_card_rows(self,columns):
        visible = self._visible_days()
        key = (columns,visible)
        if getattr(self,"_card_layout_key",None)==key: return
        self._card_layout_key=key
        self._card_columns=columns
        for row in self._card_rows:
            while row.count(): row.takeAt(0)
        count=max(1,(visible+columns-1)//columns)
        while len(self._card_rows)>count:
            row=self._card_rows.pop(); self.cards_layout.removeItem(row); row.deleteLater()
        while len(self._card_rows)<count:
            row=QHBoxLayout(); row.setContentsMargins(0,0,0,0); row.setSpacing(12)
            self.cards_layout.insertLayout(self.cards_layout.count()-1,row); self._card_rows.append(row)
        for i,row in enumerate(self._card_rows[:count]):
            row.addStretch(1)
            for card in self.day_cards[i*columns:min(visible,(i+1)*columns)]:
                row.addWidget(card,0,Qt.AlignmentFlag.AlignTop)
            row.addStretch(1)
        self.top_row = self._card_rows[0]
        self.bottom_row = self._card_rows[1] if len(self._card_rows)>1 else None

    def _update_day_card_sizes(self):
        if self.current_plan is None or not self.cards_scroll.isVisible(): return
        viewport=self.cards_scroll.viewport()
        # Maximum viewport minus scrollbar reserve is stable as its visibility changes.
        width=self.cards_scroll.maximumViewportSize().width()-self.cards_scroll.verticalScrollBar().sizeHint().width()
        columns,w=card_width(width)
        self._arrange_card_rows(columns)
        cards=self.day_cards[:self._visible_days()]
        if not cards: return
        for card in cards: card.set_card_width(w)
        height=max(card.content_height(w) for card in cards)
        geometry=card_geometry(width,viewport.height(),height,day_count=len(cards))
        for card in cards:
            card.set_card_size(geometry.width,geometry.height)
        margins=self.cards_layout.contentsMargins()
        required=geometry.rows*geometry.height+(geometry.rows-1)*self.cards_layout.spacing()+margins.top()+margins.bottom()
        self.cards_canvas.setMinimumHeight(required)
        self.cards_layout.activate()

    def _visible_days(self):
        return min(7, self.current_plan.days-self.page_index*7) if self.current_plan else 7

    def set_page(self, index):
        if not self.current_plan or self._editing_plan:
            return
        total=(self.current_plan.days+6)//7
        if 0 <= index < total:
            self.page_index=index
            self.display_plan(self.current_plan)
            self.cards_scroll.verticalScrollBar().setValue(0)

    def _update_navigation(self):
        plan=self.current_plan
        total=(plan.days+6)//7 if plan else 0
        self.page_navigation.setVisible(total>1)
        if not total: return
        start=plan.start_date+timedelta(days=self.page_index*7)
        end=min(plan.end_date,start+timedelta(days=6))
        self.page_label.setText(f"SEMANA {self.page_index+1} DE {total} · {start:%d/%m/%Y} — {end:%d/%m/%Y}")
        self.prev_page.setEnabled(self.page_index>0); self.next_page.setEnabled(self.page_index+1<total)
        for i,b in enumerate(self.page_buttons):
            b.setVisible(i<total); b.setChecked(i==self.page_index)

    def _update_date_hint(self,*_):
        qdate=self.date_edit.date(); selected=date(qdate.year(),qdate.month(),qdate.day())
        days=period_days(self.period_type)
        try:
            end_selected=selected+timedelta(days=days-1)
            self.period_preview.setText(f"{selected:%d/%m/%Y} — {end_selected:%d/%m/%Y} · {days} días · {days*2} recetas")
        except OverflowError:
            self.period_preview.setText("Fecha fuera de rango")
        self.period_preview.show()
        if self.current_plan is None:
            if self.active_plan is not None:
                p=self.active_plan
                message=f"Tienes un plan {PERIOD_LABELS[p.period_type].lower()} activo ({p.start_date:%d/%m/%Y} — {p.end_date:%d/%m/%Y}). Se conserva hasta generar otro."
            else:
                message='Todavía no hay un plan semanal activo.' if self.period_type=='weekly' else 'Todavía no hay un plan activo.'
        elif self.date_edit.date()!=_qdate(self.current_plan.start_date):
            start=self.current_plan.start_date; end=self.current_plan.end_date
            message=f'El menú del {start:%d/%m/%Y} al {end:%d/%m/%Y} se mantiene hasta que pulses HEMOS DECIDIDO.'
        else:
            message=''
        self.active_button.setVisible(self.current_plan is None and self.active_plan is not None)
        self.helper_message.setText(message); self.helper_message.setVisible(bool(message))
        self._update_lock_controls()
        self._schedule_cards()

    def enter(self, period_type=None):
        if period_type is not None and period_type != self.period_type:
            self.period_type=period_type; self.page_index=0
        self.period_title.setText({"weekly":"HEMOS ELEGIDO SEMANA","biweekly":"HEMOS ELEGIDO QUINCENA","monthly":"HEMOS ELEGIDO MES"}[self.period_type])
        try:
            plan = self.planning_service.load_active()
        except Exception as exc:
            self.logger.exception("No se pudo cargar el PLAN ACTIVO")
            QMessageBox.critical(self, "PLAN ACTIVO", str(exc)); return
        self.active_plan=plan
        self.current_plan = plan if plan and plan.period_type==self.period_type else None
        if self.current_plan is None:
            self.page_index=0
            self._update_date_hint()
            self.cards_scroll.show()
            self.pantry_button.hide();self.shopping_button.hide();self.future_actions_slot.show(); self.page_navigation.hide()
            for card in self.day_cards: card.hide()
            self.cards_canvas.setMinimumHeight(0)
            return
        self.date_edit.setDate(_qdate(plan.start_date))
        self.display_plan(plan)

    def _update_lock_controls(self):
        plan = self.current_plan
        count = sum(s.is_locked for s in plan.slots) if plan else 0
        total = len(plan.slots) if plan else 0
        self.lock_actions.setVisible(plan is not None)
        self.lock_count.setText(f"{count} de {total} recetas bloqueadas")
        self.lock_all_button.setEnabled(bool(total and count < total and not self._editing_plan))
        self.unlock_all_button.setEnabled(bool(count and not self._editing_plan))
        full = bool(total and count == total and self.date_edit.date() == _qdate(plan.start_date))
        self.decide_button.setEnabled(not full and not self._editing_plan)
        self.decide_button.setToolTip("Desbloquea alguna receta para modificar el menú." if full else "")

    def _lock_slot(self, slot_date, kind, locked):
        self._edit_plan(lambda: self.planning_service.set_locked(slot_date,kind,locked,expected=self.current_plan))

    def _refresh_slot(self, slot_date, kind):
        self._edit_plan(lambda: self.planning_service.substitute(slot_date,kind,expected=self.current_plan))

    def _manual_slot(self, slot_date, kind):
        if self._editing_plan or self.current_plan is None:
            return
        expected=self.current_plan
        try:
            candidates=self.planning_service.manual_candidates(slot_date,kind,expected=expected)
        except Exception as exc:
            QMessageBox.warning(self, "EDITAR MENÚ", str(exc));return
        target=next(s for s in expected.slots if (s.slot_date,s.meal_type)==(slot_date,kind))
        dialog=ManualPlanDialog(target,candidates,self)
        if dialog.exec()==QDialog.DialogCode.Accepted and dialog.recipe_id is not None:
            self._edit_plan(lambda: self.planning_service.substitute_manual(slot_date,kind,dialog.recipe_id,expected=expected))
        dialog.deleteLater()

    def _edit_plan(self, operation):
        if self._editing_plan or self.current_plan is None:
            return
        self._editing_plan = True; self._update_lock_controls()
        try:
            plan = operation()
            self.display_plan(plan)
        except Exception as exc:
            self.logger.exception("No se pudo modificar el menú")
            try:
                active = self.planning_service.load_active()
                if active is not None:
                    self.display_plan(active)
            except Exception:
                self.logger.exception("No se pudo recuperar el menú activo")
                self.display_plan(self.current_plan)
            QMessageBox.warning(self,PERIOD_LABELS[self.period_type],str(exc))
        finally:
            self._editing_plan = False; self._update_lock_controls()

    def generate_week(self):
        if self._editing_plan or not self.decide_button.isEnabled():
            return
        selected = self.date_edit.date()
        start = date(selected.year(), selected.month(), selected.day())
        if self.active_plan and self.active_plan.period_type!=self.period_type:
            old=PERIOD_LABELS[self.active_plan.period_type].lower(); new=PERIOD_LABELS[self.period_type].lower()
            if QMessageBox.question(self,"HEMOS DECIDIDO",f"Se sustituirá tu menú {old} actual por un nuevo menú {new}. ¿Continuamos?")!=QMessageBox.StandardButton.Yes:
                return
        from .freezer import FreezerRepository
        path=getattr(getattr(self.planning_service,'active_plan_repository',None),'path',None)
        self._allow_history=False
        if path is not None and FreezerRepository(path).overlaps(start,start+timedelta(days=period_days(self.period_type)-1)):
            if QMessageBox.question(self,"HEMOS CONGELADO","Este periodo coincide con gastos históricos. ¿Conservar los gastos ya contabilizados sin devoluciones automáticas? Se recuperarán los compromisos de las recetas coincidentes; los platos diferentes partirán de cero.")!=QMessageBox.StandardButton.Yes:return
            self._allow_history=True
        self.logger.info("HEMOS DECIDIDO | %s | %s", self.period_type,start)
        # Long plans run on a worker; repositories create their own connections.
        if self.period_type != "weekly":
            self._start_long_generation(start)
            return
        self._editing_plan = True
        self._update_lock_controls()
        self.calendar_popup.hide()
        try:
            plan = self.planning_service.generate_and_persist(start,expected=self.active_plan,**({"allow_history":True} if self._allow_history else {}))
            self.current_plan = plan
            self.display_plan(plan)
        except GenerationError as exc:
            self.logger.error("Error del generador semanal: %s", exc)
            try:
                active = self.planning_service.load_active()
                if active is not None:
                    self.display_plan(active)
            except Exception:
                self.logger.exception("No se pudo recuperar el menú activo")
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
            self._editing_plan = False
            self._update_lock_controls()

    def _start_long_generation(self, start):
        from concurrent.futures import ThreadPoolExecutor
        if self._editing_plan or self._generation_future is not None:
            return
        self._editing_plan = True
        self.calendar_popup.hide()
        self.setEnabled(False)
        self.helper_message.setText("HEMOS ESTADO PENSANDO...")
        self.helper_message.show()
        self._generation_progress = GenerationProgress(self.period_type)
        try:
            self._generation_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hc-period")
            self._generation_timer.start()
            self._generation_future = self._generation_executor.submit(
                self.planning_service.generate_and_persist, start,
                expected=self.active_plan, period_type=self.period_type,
                progress=self._generation_progress,**({"allow_history":True} if getattr(self,"_allow_history",False) else {}))
        except Exception as exc:
            self.logger.exception("No se pudo iniciar la generación")
            self._generation_timer.stop()
            if self._generation_progress is not None:
                self._generation_progress.report("submission_error", error_type=type(exc).__name__)
            if self._generation_executor is not None:
                self._generation_executor.shutdown(wait=True)
                self._generation_executor = None
            self._editing_plan = False
            self.setEnabled(True)
            self._update_date_hint()
            QMessageBox.warning(self, "HEMOS DECIDIDO", str(exc))

    def _finish_long_generation(self):
        future = self._generation_future
        if future is None or not future.done():
            return
        self._generation_timer.stop()
        error = None
        try:
            # The worker is already done: no running calculation is joined on Qt.
            plan = future.result()
            if self.current_plan is None or self.current_plan.period_key != plan.period_key:
                self.page_index = 0
            self.display_plan(plan)
            if self._generation_progress is not None:
                self._generation_progress.report("ui_result_applied")
        except Exception as exc:
            error = exc
            if self._generation_progress is not None:
                self._generation_progress.report("ui_error", error_type=type(exc).__name__)
            self.logger.exception("No se pudo generar o mostrar el plan")
            try:
                self.enter()
            except Exception:
                self.logger.exception("No se pudo recuperar el plan activo")
        finally:
            try:
                if self._generation_executor is not None:
                    self._generation_executor.shutdown(wait=True)
            finally:
                self._generation_executor = None
                self._editing_plan = False
                self.setEnabled(True)
                self._generation_future = None
                self._update_lock_controls()
            if self._generation_progress is not None:
                self.logger.info("Generación asíncrona finalizada | %s", self._generation_progress.snapshot())
        if error is not None:
            QMessageBox.warning(self, "HEMOS DECIDIDO", str(error))

    def closeEvent(self, event):
        if self._generation_future is not None:
            event.ignore()
            return
        super().closeEvent(event)

    def sync_plan(self,plan):
        """Apply a remote plan without rebuilding unchanged cards or moving the view."""
        old=self.current_plan;previous=self.active_plan
        if plan is None or old is None or old.period_key!=plan.period_key:
            if old is None and (plan is None or plan.period_type!=self.period_type):
                self.active_plan=plan
                before=previous.period_key if previous else None
                after=plan.period_key if plan else None
                if before==after:return False
                self._update_date_hint();return True
            selected=self.date_edit.date();custom=old is not None and selected!=_qdate(old.start_date)
            if plan is None or plan.period_type!=self.period_type:self.enter(self.period_type)
            else:
                self.page_index=0
                if not custom:self.date_edit.setDate(_qdate(plan.start_date))
                self.display_plan(plan)
            return True
        self.active_plan=self.current_plan=plan
        before=old.by_day();after=plan.by_day();updated=False;names_changed=False
        for i,card in enumerate(self.day_cards[:self._visible_days()]):
            index=self.page_index*7+i
            for kind,label in ((MealType.COMIDA,card.comida_label),(MealType.CENA,card.cena_label)):
                a,b=before[index][kind],after[index][kind]
                if a.is_locked!=b.is_locked:card.set_locked(kind,b.is_locked);updated=True
                if a.recipe_name!=b.recipe_name:
                    label.setText(b.recipe_name);names_changed=True;updated=True
        if sum(x.is_locked for x in old.slots)!=sum(x.is_locked for x in plan.slots):
            self._update_lock_controls();updated=True
        if names_changed:self._schedule_cards()
        if old.generation_seed!=plan.generation_seed:
            self.plan_status.setText(f"Plan {PERIOD_LABELS[plan.period_type].lower()} activo · seed {plan.generation_seed}")
            updated=True
        return updated

    def display_plan(self, plan: WeeklyPlan):
        self.active_plan=plan
        if plan.period_type!=self.period_type:
            self.current_plan=None
            self._update_date_hint(); self.page_navigation.hide(); self.pantry_button.hide();self.shopping_button.hide();self.future_actions_slot.show()
            for card in self.day_cards: card.hide()
            self.cards_canvas.setMinimumHeight(0); return
        self.current_plan = plan
        self.page_index=min(self.page_index,(plan.days-1)//7)
        by_day = plan.by_day()
        for day_index, card in enumerate(self.day_cards):
            if day_index>=self._visible_days():
                card.hide(); continue
            entries = by_day.get(self.page_index*7+day_index, {})
            comida = entries.get(MealType.COMIDA)
            cena = entries.get(MealType.CENA)
            if comida is None or cena is None:
                raise RuntimeError(f"Plan incompleto en day_index={day_index}")
            card.set_day_plan(comida.slot_date, comida.recipe_name, cena.recipe_name, comida.is_locked, cena.is_locked)
        self._update_date_hint()
        self.pantry_button.show();self.shopping_button.show();self.future_actions_slot.show()
        self._update_navigation()
        self.cards_scroll.show()
        self._schedule_cards()
        score_text = "" if plan.score is None else f" · score {plan.score:.2f}"
        self.plan_status.setText(
            f"Plan {PERIOD_LABELS[plan.period_type].lower()} activo · seed {plan.generation_seed}{score_text}"
        )


class PantryPage(BackgroundImagePage):
    back_requested = Signal()

    def __init__(self, shopping_service: ShoppingApplicationService, logger: logging.Logger, parent=None):
        super().__init__("assets/FondoInterior.png", parent)
        self.shopping_service = shopping_service
        self.logger = logger
        self.setObjectName("PantryPage")
        self.requirements: tuple[ShoppingRequirement, ...] = ()
        self.quantity_inputs: dict[str, QLineEdit] = {}
        self.pantry_inputs: dict[str, QComboBox] = {}
        self.sync_dirty = False
        self._sync_context = None

        root = QVBoxLayout(self)
        root.setContentsMargins(30, 22, 30, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        back = QPushButton("← SEMANAL")
        self.back_button = back
        back.setAccessibleName("VOLVER A SEMANAL")
        back.setMinimumHeight(44)
        back.setStyleSheet(SOFT_BUTTON_STYLE)
        back.clicked.connect(self._leave)
        top.addWidget(back)
        top.addStretch()
        self.presence_header=top
        root.addLayout(top)

        panel = QFrame()
        panel.setObjectName("ShoppingInteriorPanel")
        panel.setMinimumWidth(820)
        panel.setMaximumWidth(1120)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        panel.setStyleSheet(
            "QFrame#ShoppingInteriorPanel { background: rgba(255,250,242,235); "
            "border: 1px solid rgba(222,210,194,185); border-radius: 22px; }"
        )
        _apply_soft_shadow(panel, blur=17, y_offset=3, alpha=28)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(26, 20, 26, 20)
        panel_layout.setSpacing(12)

        title = self.section_title = QLabel("HEMOS ALMACENADO RACIONES")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"font-size: 28px; font-weight: 850; color: {OLIVE}; background: transparent;")
        panel_layout.addWidget(title)
        self.subtitle = QLabel("")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle.setStyleSheet(f"font-size: 13px; color: {MUTED}; background: transparent;")
        panel_layout.addWidget(self.subtitle)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }"
            "QScrollBar:vertical { background: transparent; width: 11px; margin: 3px 2px; }"
            "QScrollBar::handle:vertical { background: rgba(129,133,111,125); min-height: 28px; border-radius: 5px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )
        self.rows_widget = QWidget()
        self.rows_widget.setStyleSheet("background: transparent;")
        self.rows_layout = QVBoxLayout(self.rows_widget)
        self.rows_layout.setContentsMargins(4, 4, 4, 4)
        self.rows_layout.setSpacing(7)
        self.scroll.setWidget(self.rows_widget)
        panel_layout.addWidget(self.scroll, 1)

        actions = QHBoxLayout()
        actions.setSpacing(14)
        actions.addStretch()
        self.rations_button=QPushButton("← RACIONES")
        self.rations_button.setStyleSheet(SOFT_BUTTON_STYLE);self.rations_button.clicked.connect(self._return_rations)
        actions.addWidget(self.rations_button)
        self.ingredients_button=QPushButton("HEMOS CONTINUADO A INGREDIENTES")
        self.ingredients_button.setMinimumHeight(48);self.ingredients_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.ingredients_button.clicked.connect(self._enter_ingredients);actions.addWidget(self.ingredients_button)
        self.step="rations";self._ration_plan=None;self.ration_inputs={}
        self.reset_button = QPushButton("HEMOS RECULADO")
        self.reset_button.setAccessibleName("HEMOS RECULADO")
        self.reset_button.setMinimumSize(210, 48)
        self.reset_button.setStyleSheet(SOFT_BUTTON_STYLE + f"QPushButton {{ font-size: 15px; color: {TERRACOTTA}; }}")
        self.reset_button.clicked.connect(self.reset_all)
        actions.addWidget(self.reset_button)
        self.save_button = QPushButton("HEMOS GUARDADO")
        self.save_button.setAccessibleName("HEMOS GUARDADO")
        self.save_button.setMinimumSize(220, 48)
        self.save_button.setStyleSheet(PRIMARY_BUTTON_STYLE + "QPushButton { font-size: 15px; }")
        self.save_button.clicked.connect(self.save)
        actions.addWidget(self.save_button)
        actions.addStretch()
        panel_layout.addLayout(actions)
        root.addWidget(panel, 1, Qt.AlignmentFlag.AlignHCenter)

    def _clear_rows(self):
        self.quantity_inputs.clear()
        self.pantry_inputs.clear()
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _set_step(self,step):
        self.step=step
        rations=step=="rations"
        self.section_title.setText("HEMOS ALMACENADO "+("RACIONES" if rations else "INGREDIENTES"))
        self.ingredients_button.setVisible(rations);self.rations_button.setVisible(not rations)
        self.reset_button.setVisible(not rations);self.save_button.setVisible(not rations)

    def _leave(self):
        if self.sync_dirty and QMessageBox.question(self,"HEMOS ALMACENADO","Hay cambios sin guardar. ¿Salir y descartarlos?")!=QMessageBox.StandardButton.Yes:return
        self.sync_dirty=False
        self.back_requested.emit()

    def _return_rations(self):
        if self.sync_dirty and QMessageBox.question(self,"HEMOS ALMACENADO","¿Volver a raciones? Se descartarán los cambios de ingredientes sin guardar, conservando las selecciones de raciones.")!=QMessageBox.StandardButton.Yes:return
        self._render_rations()

    def enter(self):
        self._set_step("rations");self._clear_rows();self.ration_inputs.clear();self.sync_dirty=False
        try:
            plan,requirements,stored=self.shopping_service.load_active_context()
            self._balances=self.shopping_service.freezer().balances()
        except Exception as exc:
            self._ration_plan=None;self.ingredients_button.setEnabled(False)
            QMessageBox.warning(self,"HEMOS ALMACENADO",str(exc));return
        from .freezer import propose
        self._ration_plan=plan;self._draft_plan=propose(plan,self._balances);self.requirements=requirements
        self._sync_context=(plan.period_key,requirements,stored)
        self._render_rations()

    def _render_rations(self):
        plan=self._draft_plan
        self._set_step("rations");self._clear_rows();self.ration_inputs.clear();self._frozen_labels={};self._ration_names={}
        from .freezer import manual_changes
        self.sync_dirty=manual_changes(self._ration_plan,plan)
        self.ingredients_button.setEnabled(True);self.back_button.setText("← "+PERIOD_LABELS[plan.period_type])
        self.back_button.setAccessibleName("VOLVER A "+PERIOD_LABELS[plan.period_type])
        self.subtitle.setText(f"{plan.start_date:%d/%m/%Y} — {plan.end_date:%d/%m/%Y}")
        labels=QWidget();head=QHBoxLayout(labels);head.setContentsMargins(14,0,14,0);head.addWidget(QLabel("FECHA · SERVICIO"));head.addStretch(1)
        for label,width in (("CONGELADAS",105),("HEMOS USADO",135)):
            l=QLabel(label);l.setMinimumWidth(width);l.setAlignment(Qt.AlignmentFlag.AlignCenter);head.addWidget(l)
        self.rows_layout.addWidget(labels)
        for slot in sorted(plan.slots,key=lambda x:(x.slot_date,0 if x.meal_type==MealType.COMIDA else 1)):
            row=QFrame();row.setStyleSheet("QFrame {background:rgba(255,253,248,224);border:1px solid rgba(224,214,199,155);border-radius:13px;} QLabel {border:none;background:transparent;}")
            line=QHBoxLayout(row);line.setContentsMargins(14,8,14,8)
            date_label=QLabel(f"{DAY_NAMES_ES[slot.slot_date.weekday()]} {slot.slot_date:%d/%m} · {slot.meal_type.value}")
            date_label.setMinimumWidth(210);line.addWidget(date_label)
            name=QLabel(slot.recipe_name);name.setTextFormat(Qt.TextFormat.PlainText);name.setWordWrap(True);line.addWidget(name,1)
            k=(slot.slot_date,slot.meal_type);self._ration_names[k]=name
            frozen=QLabel(str(self._balances.get(slot.recipe_id,0)));frozen.setMinimumWidth(105);frozen.setAlignment(Qt.AlignmentFlag.AlignCenter);line.addWidget(frozen);self._frozen_labels[k]=frozen
            combo=ModernComboBox();combo.setStyleSheet(combo.styleSheet()+"QComboBox QAbstractItemView::item:disabled {color:#a7a092;}");combo.setMinimumWidth(135);combo.setAccessibleName(f"{slot.slot_date:%d/%m/%Y} {slot.meal_type.value}: HEMOS USADO")
            self.ration_inputs[k]=combo;line.addWidget(combo)
            combo.activated.connect(lambda index,k=k:self._set_ration(k,index))
            self.rows_layout.addWidget(row)
        self.rows_layout.addStretch(1);self._refresh_ration_options()

    def _refresh_ration_options(self):
        from .freezer import manual_capacity
        for slot in self._draft_plan.slots:
            k=(slot.slot_date,slot.meal_type);combo=self.ration_inputs[k]
            max_n=manual_capacity(self._ration_plan,self._draft_plan,self._balances,slot)
            blocker=QSignalBlocker(combo)
            if combo.count()!=11:
                combo.clear()
                for n in range(11):combo.addItem(str(n),n)
            for n in range(11):
                combo.model().item(n).setEnabled(n<=max_n)
            combo.setCurrentIndex(combo.findData(slot.frozen_used))
            self._ration_names[k].setText(slot.recipe_name)
            combo.setToolTip("Ya preparado" if slot.ration_stored else "")
            del blocker

    def _set_ration(self,key,index):
        if index<0:return
        combo=self.ration_inputs[key]
        item=combo.model().item(index)
        if item is None or not item.isEnabled():
            self._refresh_ration_options();return
        value=combo.itemData(index)
        from .freezer import propose, manual_changes
        old=self._draft_plan
        manual=replace(old,slots=tuple(replace(s,frozen_used=value,ration_stored=False,ration_manual=True) if (s.slot_date,s.meal_type)==key else s for s in old.slots))
        self._draft_plan=propose(self._ration_plan,self._balances,manual)
        self.sync_dirty=manual_changes(self._ration_plan,self._draft_plan)
        self._refresh_ration_options()

    def _enter_ingredients(self):
        self._set_step("ingredients");self.ration_inputs.clear()
        self._clear_rows()
        try:
            plan,requirements,stored=self.shopping_service.draft_context(self._draft_plan)
        except Exception as exc:
            self.logger.exception("No se pudo abrir HEMOS ALMACENADO: %s",exc)
            QMessageBox.critical(self,"HEMOS ALMACENADO",str(exc))
            self._render_rations()
            return
        self.requirements = requirements
        self._sync_context=(plan.period_key,requirements,stored)
        self.sync_dirty = self._draft_plan!=self._ration_plan
        self.back_button.setText("← "+PERIOD_LABELS[plan.period_type]); self.back_button.setAccessibleName("VOLVER A "+PERIOD_LABELS[plan.period_type])
        end = plan.end_date
        self.subtitle.setText(
            f"Lo que ya tenemos para el menú del {plan.start_date.strftime('%d/%m/%Y')} al {end.strftime('%d/%m/%Y')}"
        )
        number_validator = QRegularExpressionValidator(QRegularExpression(r"^\d*(?:[\.,]\d{0,4})?$"), self)

        if not requirements:
            notice=QLabel("No hay ingredientes necesarios para este menú.");notice.setWordWrap(True)
            notice.setAlignment(Qt.AlignmentFlag.AlignCenter);self.rows_layout.addWidget(notice)
        for requirement, destination, grouped in _ingredient_visual_groups(self.rows_layout,requirements,1010):
            row = QFrame()
            row.setObjectName("PantryRequirementRow")
            row.setMinimumWidth(720)
            row.setMaximumWidth(1010)
            row.setStyleSheet(
                "QFrame#PantryRequirementRow { background: rgba(255,253,248,224); "
                "border: 1px solid rgba(224,214,199,155); border-radius: 13px; }"
            )
            layout = QGridLayout(row)
            layout.setContentsMargins(16, 9, 16, 9)
            layout.setHorizontalSpacing(12)
            layout.setVerticalSpacing(4)
            layout.setColumnStretch(0, 4)
            layout.setColumnStretch(1, 3)
            layout.setColumnStretch(2, 0)
            layout.setColumnStretch(3, 0)
            layout.setColumnStretch(4, 0)

            name = QLabel("" if grouped else requirement.display_name)
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setWordWrap(True)
            name.setMinimumWidth(190)
            name.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {TEXT}; background: transparent;")
            layout.addWidget(name, 0, 0)

            if requirement.kind == RequirementKind.PANTRY:
                prompt = QLabel("¿HEMOS TENIDO?")
                prompt.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                prompt.setStyleSheet(f"font-size: 12px; font-weight: 750; color: {TERRACOTTA}; background: transparent;")
                layout.addWidget(prompt, 0, 2)
                combo = ModernComboBox()
                combo.addItems(["No", "Sí"])
                combo.setMinimumWidth(105)
                combo.setMaximumWidth(125)
                combo.setMinimumHeight(36)
                old_entry=stored.get(requirement.key,PantryEntry(requirement.key,RequirementKind.PANTRY))
                if old_entry.review_required:
                    combo.addItem('Revisar');combo.setCurrentIndex(2)
                    combo.setToolTip('Respuesta antigua ambigua. Elige Sí o No para este producto concreto.')
                else:combo.setCurrentIndex(1 if old_entry.have else 0)
                self.pantry_inputs[requirement.key] = combo
                combo.currentIndexChanged.connect(lambda *_: setattr(self,"sync_dirty",True))
                layout.addWidget(combo, 0, 3, 1, 2)
            elif requirement.kind == RequirementKind.QUANTIFIED:
                required_value = requirement.required_quantity or Decimal("0")
                if requirement.approximate and required_value >= Decimal("0.001"):
                    required_value=required_value.quantize(Decimal("0.001"))
                required_text = decimal_text_es(required_value)
                need = QLabel(f"Necesitamos: {'≈ ' if requirement.approximate else ''}{required_text} {requirement.unit or ''}".strip())
                if requirement.conversion_details:need.setToolTip('\n'.join(requirement.conversion_details))
                need.setStyleSheet(f"font-size: 12px; color: {MUTED}; background: transparent;")
                layout.addWidget(need, 0, 1)
                have_label = QLabel("Tenemos:")
                have_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                have_label.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {TEXT}; background: transparent;")
                layout.addWidget(have_label, 0, 2)
                edit = QLineEdit()
                edit.setValidator(number_validator)
                edit.setPlaceholderText("0")
                edit.setMinimumWidth(90)
                edit.setMaximumWidth(125)
                edit.setMinimumHeight(36)
                edit.setStyleSheet(
                    f"QLineEdit {{ background: #fffaf1; color: {TEXT}; border: 1px solid {BORDER}; "
                    "border-radius: 11px; padding: 5px 9px; placeholder-text-color: #595e4d; }"
                    f"QLineEdit:focus {{ border-color: {OLIVE}; }}"
                )
                palette = edit.palette()
                palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#595e4d"))
                edit.setPalette(palette)
                existing = stored.get(requirement.key)
                if existing is not None and existing.available_quantity not in (None, Decimal("0")):
                    edit.setText(decimal_text_es(existing.available_quantity))
                if existing and existing.review_required:
                    prior='; '.join(f'{e.key}: {"Sí" if e.have else "No"}' if e.kind==RequirementKind.PANTRY else f'{e.key}: {decimal_text_es(e.available_quantity or Decimal(0))} {e.unit or ""}' for e in existing.original_stock)
                    edit.setPlaceholderText('Revisar')
                    edit.setToolTip('Indica la cantidad física total real. Registros anteriores: '+prior)
                    review=QLabel('Revisar existencias anteriores: '+prior);review.setWordWrap(True);layout.addWidget(review,1,0,1,5)
                elif existing and existing.original_stock:
                    edit.setToolTip('Existencia anterior convertida. Comprueba antes de guardar.')
                self.quantity_inputs[requirement.key] = edit
                edit.textChanged.connect(lambda *_: setattr(self,"sync_dirty",True))
                layout.addWidget(edit, 0, 3)
                unit = QLabel(requirement.unit or "")
                unit.setMinimumWidth(62)
                unit.setStyleSheet(f"font-size: 12px; color: {MUTED}; background: transparent;")
                layout.addWidget(unit, 0, 4)
            else:
                raw = requirement.raw_texts[0] if requirement.raw_texts else requirement.display_name
                fallback = QLabel(f"No cuantificable · {raw}")
                fallback.setWordWrap(True)
                fallback.setStyleSheet(f"font-size: 12px; color: {MUTED}; background: transparent;")
                layout.addWidget(fallback, 0, 1, 1, 4)

            destination.addWidget(row, 0, Qt.AlignmentFlag.AlignHCenter)
        self.rows_layout.addStretch(1)

    def sync_refresh(self):
        plan,requirements,stored=self.shopping_service.load_active_context()
        balances=self.shopping_service.freezer().balances()
        if self.sync_dirty:return False
        if self.step=="rations":
            if plan==self._ration_plan and balances==self._balances:return False
            scroll=self.scroll.verticalScrollBar().value();self.enter();self.scroll.verticalScrollBar().setValue(scroll);return True
        if plan==self._ration_plan and (plan.period_key,requirements,stored)==self._sync_context and balances==self._balances:return False
        from .freezer import propose
        old=self._sync_context
        draft=propose(plan,balances)
        _,requirements,stored=self.shopping_service.draft_context(draft)
        context=(plan.period_key,requirements,stored)
        self._ration_plan=plan;self._draft_plan=draft;self._balances=balances
        if draft!=plan:
            scroll=self.scroll.verticalScrollBar().value();self._enter_ingredients();self.scroll.verticalScrollBar().setValue(scroll);return True
        if old and old[:2]==context[:2] and all((v.review_required,v.original_stock)==(stored[k].review_required,stored[k].original_stock) for k,v in old[2].items() if k in stored):
            # Preserve the widgets and scroll for quantity-only remote edits.
            from PySide6.QtCore import QSignalBlocker
            for key,edit in self.quantity_inputs.items():
                if old[2].get(key)==stored.get(key):continue
                entry=stored.get(key);quantity=entry.available_quantity if entry else None
                value=decimal_text_es(quantity) if quantity not in (None,Decimal('0')) else ''
                if edit.text()!=value:
                    blocker=QSignalBlocker(edit);edit.setText(value);del blocker
            for key,combo in self.pantry_inputs.items():
                index=2 if stored.get(key) and stored[key].review_required else int(bool(stored.get(key) and stored[key].have))
                if combo.currentIndex()!=index:
                    blocker=QSignalBlocker(combo);combo.setCurrentIndex(index);del blocker
            self._sync_context=context;return True
        scroll=self.scroll.verticalScrollBar().value();self._enter_ingredients();self.scroll.verticalScrollBar().setValue(scroll)
        return True

    def save(self):
        entries: list[PantryEntry] = []
        try:
            for requirement in self.requirements:
                if requirement.kind == RequirementKind.PANTRY:
                    combo = self.pantry_inputs.get(requirement.key)
                    if combo and combo.currentText()=="Revisar":raise ValueError("Elige Sí o No para "+requirement.display_name)
                    entries.append(
                        PantryEntry(requirement.key, requirement.kind, have=bool(combo and combo.currentText() == "Sí"))
                    )
                elif requirement.kind == RequirementKind.QUANTIFIED:
                    edit = self.quantity_inputs.get(requirement.key)
                    old=self._sync_context[2].get(requirement.key)
                    if old and old.review_required and (edit is None or not edit.text().strip()):
                        raise ValueError('Introduce la cantidad real de '+requirement.display_name+' (0 si no tienes).')
                    quantity = decimal_from_user(edit.text() if edit is not None else "")
                    entries.append(
                        PantryEntry(
                            requirement.key,
                            requirement.kind,
                            available_quantity=quantity,
                            unit=requirement.unit,
                        )
                    )
            had_review=any(v.review_required for v in self._sync_context[2].values())
            self.shopping_service.save_draft(self._ration_plan,self._draft_plan,entries,self._sync_context,expected_balances=self._balances)
            plan,requirements,stored=self.shopping_service.load_active_context()
            self._ration_plan=plan;self._draft_plan=plan;self._balances=self.shopping_service.freezer().balances()
            if had_review:self._enter_ingredients()
            self._sync_context=(plan.period_key,requirements,stored)
            self.sync_dirty = False
            QMessageBox.information(self, "HEMOS ALMACENADO", "Lo que tenemos en casa se ha guardado para este plan.")
        except ValueError as exc:
            QMessageBox.warning(self, "HEMOS ALMACENADO", str(exc))
        except Exception as exc:
            self.logger.exception("Error al guardar HEMOS ALMACENADO: %s", exc)
            QMessageBox.critical(self, "HEMOS ALMACENADO", f"No se pudo guardar.\n\n{exc}")

    def reset_all(self):
        confirm = QMessageBox(self)
        confirm.setWindowTitle("HEMOS RECULADO")
        confirm.setText("¿Restablecemos las raciones utilizadas y todos los ingredientes almacenados para este menú? Las raciones comprometidas volverán al saldo disponible.")
        confirm.setIcon(QMessageBox.Icon.NoIcon)
        confirm.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        yes_button = confirm.button(QMessageBox.StandardButton.Yes)
        no_button = confirm.button(QMessageBox.StandardButton.No)
        yes_button.setText("Sí")
        no_button.setText("No")
        confirm.setDefaultButton(QMessageBox.StandardButton.No)
        confirm.setEscapeButton(QMessageBox.StandardButton.No)
        confirm.setStyleSheet(
            f"QMessageBox {{ background: {CREAM}; color: {TEXT}; }} "
            f"QMessageBox QLabel {{ color: {TEXT}; font-size: 14px; min-width: 330px; }} "
            + SOFT_BUTTON_STYLE
        )
        confirm.exec()
        if confirm.clickedButton() is not yes_button:
            return
        self.reset_button.setEnabled(False)
        self.save_button.setEnabled(False)
        try:
            self.shopping_service.reset_active_pantry()
            self._ration_plan=self.shopping_service.active_plan_repository.load_active();self._draft_plan=self._ration_plan;self._balances=self.shopping_service.freezer().balances()
            self._enter_ingredients()
            QMessageBox.information(self, "HEMOS RECULADO", "Hemos dejado limpios los ingredientes almacenados para este menú.")
        except Exception as exc:
            self.logger.exception("Error al ejecutar HEMOS RECULADO: %s", exc)
            QMessageBox.critical(self, "HEMOS RECULADO", f"No se pudo borrar lo almacenado.\n\n{exc}")
        finally:
            self.reset_button.setEnabled(True)
            self.save_button.setEnabled(True)


def _ingredient_visual_groups(rows_layout, entries, maximum_width):
    """One visual block per repeated display name, independent mathematical rows."""
    from collections import Counter
    counts=Counter(x.display_name for x in entries)
    layouts={}
    for item in entries:
        name=item.display_name
        if counts[name]==1:
            yield item,rows_layout,False
            continue
        if name not in layouts:
            group=QFrame();group.setObjectName("CulinaryIngredientGroup")
            group.setMaximumWidth(maximum_width)
            group.setStyleSheet("QFrame#CulinaryIngredientGroup {background:rgba(255,253,248,224); border:1px solid rgba(224,214,199,155); border-radius:13px;}")
            layout=QVBoxLayout(group);layout.setContentsMargins(8,8,8,8);layout.setSpacing(3)
            title=QLabel(name);title.setTextFormat(Qt.TextFormat.PlainText);title.setWordWrap(True)
            title.setStyleSheet(f"font-size:14px;font-weight:700;color:{TEXT};background:transparent;padding:4px 8px;")
            layout.addWidget(title);rows_layout.addWidget(group,0,Qt.AlignmentFlag.AlignHCenter);layouts[name]=layout
        yield item,layouts[name],True


class ShoppingListPage(BackgroundImagePage):
    back_requested = Signal()
    mobile_requested = Signal(object)

    def __init__(self, shopping_service: ShoppingApplicationService, logger: logging.Logger, parent=None):
        super().__init__("assets/FondoInterior.png", parent)
        self.shopping_service = shopping_service
        self.logger = logger
        self.setObjectName("ShoppingListPage")
        self.export_snapshot = None
        self.export_item_keys = ()
        self.sync_store = None
        self.mobile_indicator = None

        root = QVBoxLayout(self)
        root.setContentsMargins(30, 22, 30, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        back = QPushButton("← SEMANAL")
        self.back_button = back
        back.setAccessibleName("VOLVER A SEMANAL")
        back.setMinimumHeight(44)
        back.setStyleSheet(SOFT_BUTTON_STYLE)
        back.clicked.connect(lambda: self.back_requested.emit())
        top.addWidget(back)
        top.addStretch()
        self.mobile_header = top
        self.presence_header = top
        root.addLayout(top)

        panel = QFrame()
        panel.setObjectName("ShoppingInteriorPanel")
        panel.setMinimumWidth(720)
        panel.setMaximumWidth(980)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        panel.setStyleSheet(
            "QFrame#ShoppingInteriorPanel { background: rgba(255,250,242,235); "
            "border: 1px solid rgba(222,210,194,185); border-radius: 22px; }"
        )
        _apply_soft_shadow(panel, blur=17, y_offset=3, alpha=28)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(26, 20, 26, 20)
        panel_layout.setSpacing(12)

        title = QLabel("HEMOS COMPRADO")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"font-size: 28px; font-weight: 850; color: {OLIVE}; background: transparent;")
        panel_layout.addWidget(title)
        self.subtitle = QLabel("")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle.setStyleSheet(f"font-size: 13px; color: {MUTED}; background: transparent;")
        panel_layout.addWidget(self.subtitle)
        self.transfer_status = QLabel("")
        self.transfer_status.setWordWrap(True)
        self.transfer_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.transfer_status.setStyleSheet(f"font-size: 13px; color: {OLIVE}; background: transparent;")
        self.transfer_status.hide()
        panel_layout.addWidget(self.transfer_status)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }"
            "QScrollBar:vertical { background: transparent; width: 11px; margin: 3px 2px; }"
            "QScrollBar::handle:vertical { background: rgba(129,133,111,125); min-height: 28px; border-radius: 5px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )
        self.rows_widget = QWidget()
        self.rows_widget.setStyleSheet("background: transparent;")
        self.rows_layout = QVBoxLayout(self.rows_widget)
        self.rows_layout.setContentsMargins(6, 6, 6, 6)
        self.rows_layout.setSpacing(7)
        self.scroll.setWidget(self.rows_widget)
        panel_layout.addWidget(self.scroll, 1)
        root.addWidget(panel, 1, Qt.AlignmentFlag.AlignHCenter)

    def _clear_rows(self):
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            layout = item.layout()
            if layout is not None:
                while layout.count():
                    child = layout.takeAt(0)
                    if child.widget() is not None:
                        child.widget().deleteLater()

    def _send_mobile(self):
        # Refresh the visible rows and export together from the real service.
        self.enter()
        if self.export_snapshot is not None and self.export_snapshot.get('items'):
            self.mobile_requested.emit(self.export_snapshot)

    def _prepare_export(self,plan,shopping_list):
        self.export_snapshot=None;self.export_item_keys=();self.transfer_status.hide()
        from .shopping_export import export_list
        try:
            recipe_keys=None
            if self.sync_store is not None:
                try:
                    if self.sync_store.enabled(): recipe_keys=self.sync_store.export_recipe_ids()
                except Exception as exc:
                    self.logger.warning("Identidad de compra compartida no disponible (%s); QR local",type(exc).__name__)
            self.export_snapshot=export_list(plan,shopping_list,recipe_keys=recipe_keys)
            self.export_item_keys=tuple(item.key for item in shopping_list.items)
        except (ValueError,TypeError,OverflowError):
            self.logger.warning("No se pudo preparar la lista móvil; la lista de compra sigue disponible")
            self.transfer_status.setText("No se ha podido preparar esta lista para el móvil.")
            self.transfer_status.show()

    def sync_refresh(self):
        try:plan,shopping_list=self.shopping_service.build_active_shopping_list()
        except ValueError as exc:
            self.export_snapshot=None;self.export_item_keys=();self._clear_rows();self.transfer_status.setText(str(exc));self.transfer_status.show();self._sync_context=None;return True
        context=(plan.period_key,shopping_list)
        if getattr(self,'_sync_context',None)==context:
            # The export is always generated again on send; retain visible rows.
            # Update snapshot if plan identity changes, not for mere lock changes.
            identity=(plan.period_key,plan.generation_seed,tuple(s.recipe_id for s in plan.slots))
            if getattr(self,'_sync_export_identity',None)!=identity:
                self._prepare_export(plan,shopping_list);self._sync_export_identity=identity
            return False
        scroll=self.scroll.verticalScrollBar().value();self.enter();self.scroll.verticalScrollBar().setValue(scroll)
        return True

    def enter(self):
        self.export_snapshot=None;self.export_item_keys=();self.transfer_status.hide()
        self._clear_rows()
        try:
            plan, shopping_list = self.shopping_service.build_active_shopping_list()
        except Exception as exc:
            self.logger.exception("No se pudo abrir HEMOS COMPRADO: %s", exc)
            self.transfer_status.setText(f"No se pudo calcular la lista de la compra. {exc}");self.transfer_status.show()
            return
        self._sync_context=(plan.period_key,shopping_list)
        self._sync_export_identity=(plan.period_key,plan.generation_seed,tuple(s.recipe_id for s in plan.slots))
        self._prepare_export(plan,shopping_list)
        self.back_button.setText("← "+PERIOD_LABELS[plan.period_type]); self.back_button.setAccessibleName("VOLVER A "+PERIOD_LABELS[plan.period_type])
        end = plan.end_date
        self.subtitle.setText(
            f"Lista de la compra · {plan.start_date.strftime('%d/%m/%Y')} — {end.strftime('%d/%m/%Y')}"
        )
        if not shopping_list.items:
            empty = QLabel("No necesitamos comprar nada.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"font-size: 14px; color: {MUTED}; padding: 24px; background: transparent;")
            self.rows_layout.addWidget(empty)
        for item, destination, grouped in _ingredient_visual_groups(self.rows_layout,shopping_list.items,850):
            row = QFrame()
            row.setObjectName("ShoppingListRow")
            row.setMinimumWidth(600)
            row.setMaximumWidth(850)
            row.setStyleSheet(
                "QFrame#ShoppingListRow { background: rgba(255,253,248,224); "
                "border: 1px solid rgba(224,214,199,145); border-radius: 12px; }"
            )
            layout = QHBoxLayout(row)
            layout.setContentsMargins(16, 9, 16, 9)
            layout.setSpacing(18)
            label = QLabel("" if grouped and item.kind!=RequirementKind.PANTRY else "Al gusto / despensa" if grouped else item.display_name)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setStyleSheet(f"font-size: 14px; font-weight: 680; color: {TEXT}; background: transparent;")
            layout.addWidget(label, 4)
            if item.kind == RequirementKind.QUANTIFIED and item.quantity is not None:
                qty, unit = display_quantity(item.quantity, item.unit, item.approximate)
                value = QLabel(f"{'≈ ' if item.approximate else ''}{qty} {unit}".strip())
                if item.conversion_details:value.setToolTip('\n'.join(item.conversion_details))
                value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                value.setMinimumWidth(130)
                value.setStyleSheet(f"font-size: 14px; font-weight: 720; color: {OLIVE}; background: transparent;")
                layout.addWidget(value, 1)
            elif item.kind == RequirementKind.UNQUANTIFIED and item.raw_texts:
                raw = QLabel(item.raw_texts[0])
                raw.setWordWrap(True)
                raw.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                raw.setStyleSheet(f"font-size: 12px; color: {MUTED}; background: transparent;")
                layout.addWidget(raw, 2)
            destination.addWidget(row, 0, Qt.AlignmentFlag.AlignHCenter)
        self.rows_layout.addStretch(1)


class MainWindow(QMainWindow):
    def __init__(
        self,
        repository: RecipeRepository,
        service: ImportService,
        planning_service: WeeklyPlanningService,
        shopping_service: ShoppingApplicationService,
        logger: logging.Logger,
    ):
        super().__init__()
        self.repository = repository
        self.service = service
        self.planning_service = planning_service
        self.shopping_service = shopping_service
        self.logger = logger
        self.setWindowTitle("Hemos Comido — v0.1 BLOCK 13 FIX02")
        self.sync_controller = None
        icon = application_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1440, 850)
        self.setMinimumSize(1050, 680)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.home_page = HomePage()
        self.weekly_page = WeeklyPage(planning_service, logger)
        self.library_page = RecipeLibraryPage(repository, service, logger)
        self.pantry_page = PantryPage(shopping_service, logger)
        self.shopping_page = ShoppingListPage(shopping_service, logger)
        self.freezer_page=FreezerPage(shopping_service.freezer())

        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.weekly_page)
        self.stack.addWidget(self.library_page)
        self.stack.addWidget(self.pantry_page)
        self.stack.addWidget(self.shopping_page)
        self.stack.addWidget(self.freezer_page)

        # One global control, owned by MainWindow, even without SyncController.
        # Reserve the presence area so linking/pausing cannot move a pressed button.
        self.global_actions = QWidget(self)
        self.global_actions.setObjectName("GlobalMobileActions")
        self.global_actions.setFixedSize(174, 80)
        actions = QVBoxLayout(self.global_actions)
        actions.setContentsMargins(0,0,0,0)
        actions.setSpacing(4)
        self.global_presence_slot = QWidget(self.global_actions)
        self.global_presence_slot.setFixedSize(174,44)
        self.global_presence_layout = QHBoxLayout(self.global_presence_slot)
        self.global_presence_layout.setContentsMargins(0,0,0,0)
        self.global_presence_layout.setSpacing(0)
        actions.addWidget(self.global_presence_slot)
        self.snapshot_button = QPushButton("HEMOS ACTUALIZADO", self.global_actions)
        self.snapshot_button.setObjectName("GlobalSnapshotButton")
        self.snapshot_button.setAccessibleName("HEMOS ACTUALIZADO")
        self.snapshot_button.setFixedSize(174,32)
        self.snapshot_button.setStyleSheet(SOFT_BUTTON_STYLE+"QPushButton {font-size:11px;padding:4px 8px;min-height:0px;}")
        actions.addWidget(self.snapshot_button,0,Qt.AlignmentFlag.AlignVCenter)
        self._global_compact = False
        self._snapshot_open = False
        self._global_page = None
        self._global_layout = None
        self._mounting_global = False
        self.snapshot_button.clicked.connect(self.send_snapshot_mobile)
        self.stack.currentChanged.connect(self._mount_global_actions)
        for page in (self.home_page,self.weekly_page,self.library_page):
            page.installEventFilter(self)
        self._mount_global_actions()

        self.home_page.weekly_requested.connect(self.show_weekly)
        self.home_page.biweekly_requested.connect(lambda:self.show_period("biweekly"))
        self.home_page.monthly_requested.connect(lambda:self.show_period("monthly"))
        self.weekly_page.active_requested.connect(self.show_period)
        self.home_page.library_requested.connect(self.show_library)
        self.weekly_page.freezer_requested.connect(self.show_freezer)
        self.freezer_page.back_requested.connect(lambda:self.show_period(self.weekly_page.period_type))
        self.home_page.exit_requested.connect(self.close)
        self.weekly_page.back_requested.connect(self.show_home)
        self.weekly_page.pantry_requested.connect(self.show_pantry)
        self.weekly_page.shopping_requested.connect(self.show_shopping)
        self.library_page.back_requested.connect(self.show_home)
        self.pantry_page.back_requested.connect(self.show_current_period)
        self.shopping_page.back_requested.connect(self.show_current_period)
        self.shopping_page.mobile_requested.connect(self.send_shopping_mobile)

        # Compatibilidad de diagnóstico/regresión con BLOCK 01.
        self.tables = self.library_page.tables
        self.tabs = self.library_page.tabs
        self.import_button = self.library_page.import_button
        self.ingredient_table = self.library_page.ingredient_table

        self.show_home()
        self._fade_animation: QPropertyAnimation | None = None

    def show_home(self):
        if not self.library_page.flush_notes(): return
        self._normal_window_limits()
        self.stack.setCurrentWidget(self.home_page)

    def _normal_window_limits(self):
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setMinimumSize(1050,680)

    def show_weekly(self):
        self.show_period("weekly")

    def show_current_period(self):
        plan = self.planning_service.load_active()
        self.show_period(plan.period_type if plan else self.weekly_page.period_type)

    def show_period(self, period_type):
        self.weekly_page.enter(period_type)
        self.stack.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        self.setMinimumSize(660,420)
        self.stack.setCurrentWidget(self.weekly_page)

    def show_library(self):
        if not self.library_page.flush_notes(): return
        self.library_page.refresh_library()
        self._normal_window_limits()
        self.stack.setCurrentWidget(self.library_page)

    def show_freezer(self):
        self.freezer_page.back_button.setText("← "+PERIOD_LABELS[self.weekly_page.period_type])
        self.freezer_page.enter()
        self._normal_window_limits()
        self.stack.setCurrentWidget(self.freezer_page)

    def show_pantry(self):
        self.pantry_page.enter()
        self._normal_window_limits()
        self.stack.setCurrentWidget(self.pantry_page)

    def show_shopping(self):
        self.shopping_page.enter()
        self._normal_window_limits()
        self.stack.setCurrentWidget(self.shopping_page)

    def _mount_global_actions(self,*_):
        if self._mounting_global:return
        page=self.stack.currentWidget()
        if page is None:return
        self._mounting_global=True
        try:
            layout=None if page is self.home_page else page.presence_header
            if page is self.weekly_page and page.width()<900:
                layout=page.presence_overflow
            elif page is self.library_page and page.width()<1150:
                layout=page.presence_overflow
            group=self.global_actions
            focus=QApplication.focusWidget()
            restore_focus=page is self._global_page and focus is not None and group.isAncestorOf(focus)
            for candidate in (self.weekly_page,self.library_page):
                visible=page is candidate and layout is candidate.presence_overflow
                if candidate.presence_overflow_host.isHidden()==visible:
                    candidate.presence_overflow_host.setVisible(visible)
            compact=page is not self.home_page and layout is getattr(page,'presence_overflow',None)
            if self._global_compact!=compact:
                group.layout().setDirection(QBoxLayout.Direction.LeftToRight if compact else QBoxLayout.Direction.TopToBottom)
                if compact:group.setFixedSize(352,44)
                else:group.setFixedSize(174,80)
                self._global_compact=compact
            if page is not self._global_page or layout is not self._global_layout:
                if self._global_layout is not None:self._global_layout.removeWidget(group)
                group.hide();group.setParent(page)
                if layout is not None:layout.addWidget(group,0,Qt.AlignmentFlag.AlignVCenter)
                self._global_page=page;self._global_layout=layout
                group.show()
            if page is self.home_page:
                group.move(max(12,page.width()-group.width()-16),12)
                group.raise_()
                # In local mode the existing connection action occupies the reserved upper space.
                if not page.sync_button.isHidden():page.sync_button.raise_()
            if restore_focus and focus.isVisible() and not focus.hasFocus():
                focus.setFocus(Qt.FocusReason.OtherFocusReason)
        finally:self._mounting_global=False

    def eventFilter(self,obj,event):
        if event.type()==QEvent.Type.Resize and obj is getattr(self,"_global_page",None):
            self._mount_global_actions()
        return super().eventFilter(obj,event)

    def send_snapshot_mobile(self):
        from .mobile_snapshot import capture
        from .mobile_compact_ui import CompactSnapshotDialog
        if self._snapshot_open:return
        self._snapshot_open=True
        try:
            if getattr(self.pantry_page, "sync_dirty", False):
                if QMessageBox.question(self, "HEMOS ACTUALIZADO", "Hay cambios de almacenado sin guardar. ¿Exportamos solo el último estado guardado?") != QMessageBox.StandardButton.Yes:
                    return
            preimages = {}
            try:
                names = getattr(self.sync_controller, "_names", ())
                packet = capture(self.repository.path, source_label=(names[0] if names and names[0] else "Este PC"), logger=self.logger, item_preimages=preimages)
            except (ValueError, RuntimeError, OSError) as exc:
                QMessageBox.warning(self, "HEMOS ACTUALIZADO", str(exc));return
            dialog = CompactSnapshotDialog(packet, self, preimages=preimages)
            try: dialog.exec()
            finally: dialog.deleteLater()
        finally:self._snapshot_open=False

    def send_shopping_mobile(self, payload):
        from .shopping_qr_ui import ShoppingQRDialog
        if not payload.get('items'):
            return
        try:
            dialog = ShoppingQRDialog(payload, self.shopping_page, item_keys=self.shopping_page.export_item_keys)
        except (ValueError, OverflowError) as exc:
            if QMessageBox.question(self, 'HEMOS ENVIADO AL MÓVIL', f'{exc}\n\n¿Guardamos la lista como archivo?') == QMessageBox.StandardButton.Yes:
                from .shopping_export import _json, filename
                from pathlib import Path
                path, _ = QFileDialog.getSaveFileName(self, 'Guardar lista', filename(payload), 'JSON (*.json)')
                if path:
                    try:
                        Path(path).write_bytes(_json(payload))
                    except OSError:
                        QMessageBox.warning(self, 'HEMOS COMPRADO', 'No se pudo guardar el archivo.')
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def refresh_library(self):
        self.library_page.refresh_library()

    def choose_excel(self):
        self.library_page.choose_excel()

    def closeEvent(self, event):
        if self.sync_controller is not None and self.sync_controller.applying:
            event.ignore(); return
        if self.weekly_page._generation_future is not None:
            event.ignore(); return
        controller = self.library_page.mobile_controller
        if controller is not None and controller.delivering:
            # The modal import owns a lease. Its cancel/close path stops OCR first.
            event.ignore()
            return
        if self.stack.currentWidget() is self.pantry_page and self.pantry_page.sync_dirty and QMessageBox.question(self,"HEMOS ALMACENADO","¿Cerrar y descartar cambios sin guardar?")!=QMessageBox.StandardButton.Yes:
            event.ignore();return
        if not self.library_page.flush_notes():
            event.ignore(); return
        self.library_page.close_mobile()
        super().closeEvent(event)

    def start_fade_in(self, duration_ms: int = 360):
        self.setWindowOpacity(0.0)
        animation = QPropertyAnimation(self, b"windowOpacity", self)
        animation.setDuration(duration_ms)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.start()
        self._fade_animation = animation
