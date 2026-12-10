from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from .resources import resource_path

APP_ICON_PNG = "assets/AppIcon.png"
APP_ICON_ICO = "assets/AppIcon.ico"
APP_FONT_TTF = "assets/fonts/NunitoSans-Variable.ttf"
APP_FONT_LICENSE = "assets/fonts/OFL-NunitoSans.txt"
APP_FONT_NAME_HINT = "Nunito Sans"
WINDOWS_APP_ID = "HemosComido.v0.1.Block02.Fix02"


def application_icon() -> QIcon:
    """Return the packaged HC icon, preferring the Windows ICO resource."""
    for relative in (APP_ICON_ICO, APP_ICON_PNG):
        path = resource_path(relative)
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    return QIcon()


def configure_windows_app_id(logger: logging.Logger | None = None) -> bool:
    """Set a stable Windows AppUserModelID so the taskbar uses this app identity."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
        return True
    except Exception as exc:  # pragma: no cover - only meaningful on Windows shells
        if logger is not None:
            logger.warning("No se pudo fijar AppUserModelID de Windows: %s", exc)
        return False


def load_application_font(
    app: QApplication,
    logger: logging.Logger | None = None,
    relative_path: str = APP_FONT_TTF,
) -> str:
    """
    Register the bundled Nunito Sans font and apply it globally.

    The function is deliberately fail-safe: a missing/corrupt resource never prevents
    Hemos Comido from starting. In that case Qt keeps its safe system font.
    """
    fallback_family = app.font().family()
    font_path: Path = resource_path(relative_path)
    if not font_path.exists():
        if logger is not None:
            logger.warning(
                "Tipografía empaquetada no disponible (%s). Se usa fallback: %s",
                font_path,
                fallback_family,
            )
        return fallback_family

    font_id = QFontDatabase.addApplicationFont(str(font_path))
    if font_id < 0:
        if logger is not None:
            logger.warning(
                "No se pudo registrar la tipografía empaquetada (%s). Se usa fallback: %s",
                font_path,
                fallback_family,
            )
        return fallback_family

    families = QFontDatabase.applicationFontFamilies(font_id)
    if not families:
        if logger is not None:
            logger.warning(
                "La tipografía empaquetada no informó familia. Se usa fallback: %s",
                fallback_family,
            )
        return fallback_family

    family = families[0]
    font = QFont(app.font())
    font.setFamily(family)
    font.setWeight(QFont.Weight.Normal)
    app.setFont(font)
    if sys.platform == "win32":
        emoji = "Segoe UI Emoji"
        set_emoji = getattr(QFontDatabase, "setApplicationEmojiFontFamilies", None)
        if set_emoji is not None and emoji in QFontDatabase.families():
            try:
                set_emoji([emoji])
            except (TypeError, RuntimeError) as exc:
                if logger is not None:
                    logger.warning("No se pudo configurar la fuente emoji; se mantiene el fallback de Qt: %s",exc)
    if logger is not None:
        logger.info("Tipografía de aplicación cargada: %s", family)
    return family


def apply_application_branding(app: QApplication, logger: logging.Logger | None = None) -> str:
    icon = application_icon()
    if icon.isNull():
        if logger is not None:
            logger.warning("No se pudo cargar el icono HC de aplicación")
    else:
        app.setWindowIcon(icon)
        if logger is not None:
            logger.info("Icono HC de aplicación cargado")

    return load_application_font(app, logger)
