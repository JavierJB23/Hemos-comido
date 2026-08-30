from __future__ import annotations

import logging
from decimal import Decimal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .config import db_path, log_path
from .import_service import ImportService
from .models import ImportAnalysis, MealType
from .repository import RecipeRepository


def _display_number(value) -> str:
    d = Decimal(str(value))
    return format(d.normalize(), "f") if d else "0"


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
            issue_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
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
            buttons = QDialogButtonBox(QDialogButtonBox.Close)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)
        else:
            info = QLabel("Nada se escribirá en SQLite hasta que pulses Confirmar.")
            info.setWordWrap(True)
            layout.addWidget(info)
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            buttons.button(QDialogButtonBox.Ok).setText("Confirmar")
            buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)


class RecipeTable(QTableWidget):
    def __init__(self, meal_type: MealType, parent=None):
        super().__init__(0, 3, parent)
        self.meal_type = meal_type
        self.setHorizontalHeaderLabels(["Receta", "Kcal", "Ingredientes"])
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(False)
        self.horizontalHeader().setSectionResizeMode(0, self.horizontalHeader().Stretch)
        self.horizontalHeader().setSectionResizeMode(1, self.horizontalHeader().ResizeToContents)
        self.horizontalHeader().setSectionResizeMode(2, self.horizontalHeader().ResizeToContents)

    def populate(self, rows: list[dict]):
        self.setRowCount(len(rows))
        for r, recipe in enumerate(rows):
            name_item = QTableWidgetItem(recipe["name"])
            name_item.setData(Qt.UserRole, recipe["id"])
            self.setItem(r, 0, name_item)
            self.setItem(r, 1, QTableWidgetItem(_display_number(recipe["kcal"])))
            self.setItem(r, 2, QTableWidgetItem(str(recipe["ingredient_count"])))
        self.clearSelection()

    def selected_recipe_id(self) -> int | None:
        rows = self.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.item(rows[0].row(), 0)
        return int(item.data(Qt.UserRole)) if item else None


class MainWindow(QMainWindow):
    def __init__(self, repository: RecipeRepository, service: ImportService, logger: logging.Logger):
        super().__init__()
        self.repository = repository
        self.service = service
        self.logger = logger
        self.setWindowTitle("Hemos Comido — v0.1 BLOCK 01 BUILD 01")
        self.resize(1100, 700)

        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)

        header = QHBoxLayout()
        brand = QLabel("HEMOS COMIDO")
        brand.setStyleSheet("font-size: 26px; font-weight: 700;")
        header.addWidget(brand)
        header.addStretch()
        self.import_button = QPushButton("HEMOS PENSADO")
        self.import_button.setMinimumHeight(40)
        self.import_button.clicked.connect(self.choose_excel)
        header.addWidget(self.import_button)
        main.addLayout(header)

        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        main.addWidget(separator)

        splitter = QSplitter(Qt.Horizontal)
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
        self.ingredient_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ingredient_table.verticalHeader().setVisible(False)
        self.ingredient_table.horizontalHeader().setStretchLastSection(True)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(0, self.ingredient_table.horizontalHeader().Stretch)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(1, self.ingredient_table.horizontalHeader().ResizeToContents)
        self.ingredient_table.horizontalHeader().setSectionResizeMode(2, self.ingredient_table.horizontalHeader().ResizeToContents)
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
            accepted = preview.exec() == QDialog.Accepted
            if analysis.has_errors:
                self.logger.info("Importación no aplicada por errores de validación/parseo")
                return
            if not accepted:
                self.logger.info("Importación cancelada por el usuario")
                return
            self.logger.info("Importación confirmada por el usuario")
            self.service.apply(analysis)
            self.logger.info("Resultado final: importación aplicada correctamente")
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
            self.logger.exception("Error no controlado durante la importación: %s", exc)
            QMessageBox.critical(self, "HEMOS PENSADO", f"La importación no pudo completarse.\n\n{exc}\n\nConsulta block01_latest.log.")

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
