"""Qt view of the reusable transfer capability; polling stays on the UI thread."""
from PySide6.QtCore import Qt, QTimer, QObject, Signal, QSize
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QWidget, QApplication, QPushButton
from .dialogs import QMessageBox
from .branding import application_icon
from .import_review_ui import STYLE, button, vector_icon
from .mobile_transfer import qr_png


class MobileTransferDialog(QDialog):
    def __init__(self, service, parent=None, *, shopping=None, app_url=None):
        super().__init__(parent)
        self.service = service
        self.shopping = shopping
        self.app_url = app_url
        self.receipts_at_open = 0
        self.setWindowTitle('HEMOS ENVIADO AL MÓVIL' if shopping is not None else 'HEMOS PENSADO · Carga móvil')
        self.setWindowIcon(application_icon())
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 20, 25, 20)
        layout.setSpacing(10)
        title = QLabel('HEMOS ENVIADO AL MÓVIL' if shopping is not None else 'Escanea el código QR')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet('font-size:23px;font-weight:750;color:#4d563c;')
        layout.addWidget(title)
        instructions = QLabel('Abre la cámara del iPhone y escanea el QR. Ambos dispositivos deben estar en la misma red privada. Si Windows pregunta, permite el acceso solo en redes privadas.')
        if shopping is not None:
            instructions.setText("Escanea el código QR para llevarte nuestra compra. Descarga el archivo e impórtalo en Hemos Comprado. Ambos dispositivos deben estar en la misma red privada.")
        instructions.setWordWrap(True)
        instructions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(instructions)
        if shopping is not None:
            dates = [shopping[key].split("-")[::-1] for key in ("start_date", "end_date")]
            summary = QLabel(f"{'/'.join(dates[0])} — {'/'.join(dates[1])} · {len(shopping['items'])} productos")
            summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(summary)
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setAccessibleName('Código QR de la sesión móvil')
        layout.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignHCenter)
        self.status_label = QLabel('Esperando conexión…')
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status_label)
        self.countdown = QLabel()
        self.countdown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.countdown)
        help_button = button('¿Problemas de conexión?')
        help_button.clicked.connect(self.show_help)
        layout.addWidget(help_button)
        self.new_button = button('NUEVA SESIÓN')
        self.new_button.clicked.connect(self.open_session)
        layout.addWidget(self.new_button)
        row = QHBoxLayout()
        end = button('HEMOS DESCONECTADO')
        close = button('CERRAR')
        end.clicked.connect(self.end_session)
        close.clicked.connect(self.reject)
        row.addWidget(end); row.addWidget(close); layout.addLayout(row)
        note = QLabel('Cerrar conserva la sesión y los archivos recibidos. Desconectar invalida el QR, pero conserva los archivos completos recibidos.')
        if shopping is not None:
            note.setText("Cerrar conserva la sesión para otro móvil. La recepción no confirma el guardado offline: compruébalo en el teléfono antes de salir.")
        note.setWordWrap(True)
        note.setStyleSheet('color:#726d61;font-size:12px;')
        layout.addWidget(note)
        self.timer = QTimer(self)
        self.timer.setInterval(350)
        self.timer.timeout.connect(self.refresh)
        self.open_session()
        self.timer.start()
        self.finished.connect(lambda _: self.timer.stop())

    def open_session(self):
        self.error = None
        try:
            if self.shopping is None:
                self.url = self.service.open()
            else:
                self.url = self.service.open_shopping(self.shopping, self.app_url)
                self.receipts_at_open = self.service.manager.status()["shopping_receipts"]
            pix = QPixmap()
            if not pix.loadFromData(qr_png(self.url)):
                raise RuntimeError('No se pudo dibujar el QR.')
            # Integer module scaling, never blur the QR. Fit the available display.
            screen = self.screen()
            limit = min(320, max(180, screen.availableGeometry().height() - 440)) if screen else 300
            modules = pix.width() // 8
            dpr = max(1.0, self.devicePixelRatioF())
            side = modules * max(1, int(limit * dpr) // modules)
            scaled = pix.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
            scaled.setDevicePixelRatio(dpr)
            self.qr.setPixmap(scaled)
        except Exception as exc:
            self.error = 'Error de conexión. Comprueba que el PC esté en una red privada y vuelve a intentarlo.'
            self.service.manager.log.warning('No se pudo abrir la sesión móvil: %s', type(exc).__name__)
            self.qr.clear()
        self.refresh()

    def refresh(self):
        st = self.service.manager.status()
        remaining = st['remaining']
        if self.error:
            message = self.error
        elif not remaining:
            message = 'Sesión caducada.'
            self.qr.clear()
        elif self.shopping is not None:
            if st['shopping_receipts'] > self.receipts_at_open:
                message = 'Lista recibida por el navegador. Comprueba el guardado offline en el móvil.'
                # Close after a confirmed browser receipt, not a claim of offline readiness.
                self.accept()
            elif st['shopping_receipts']:
                message = 'Lista ya recibida. Puedes descargarla en otro móvil.'
            elif st['connected']:
                message = 'Móvil conectado. Descarga la lista en el teléfono.'
            else:
                message = 'Esperando conexión…'
        elif st['receiving'] or st['batch']:
            message = 'Recibiendo archivos…'
        elif st['count']:
            message = 'Archivos recibidos. Abriendo la revisión…'
            if st['interrupted']:
                message = 'Transferencia interrumpida. Se revisarán los archivos válidos recibidos.'
        elif st['connected']:
            message = 'Móvil conectado. Selecciona y envía archivos.'
        else:
            message = 'Esperando conexión…'
        if st['count']:
            message += f' ({st["count"]} pendientes)'
        self.status_label.setText(message)
        self.countdown.setText(f'Tiempo restante: {remaining//60:02d}:{remaining%60:02d}')
        self.new_button.setVisible(bool(self.error or not remaining))

    def end_session(self):
        if disconnect(self.service.manager, self):
            self.reject()

    def show_help(self):
        QMessageBox.information(self, '¿Problemas de conexión?', 'Comprueba que el PC y el iPhone estén en la misma red privada (no Wi-Fi de invitados). Permite Hemos Comido en el firewall de Windows solo para redes privadas. Desconecta temporalmente una VPN si bloquea la red local. Si la red aísla los dispositivos, prueba otra red de confianza. Cierra y vuelve a abrir Hemos Comido si has cambiado de red. No necesitas configurar puertos ni instalar nada.')


def disconnect(manager, parent):
    st = manager.status()
    if st['batch'] or st['receiving']:
        if QMessageBox.question(parent, 'HEMOS DESCONECTADO',
                'Hay un envío en curso. ¿Desconectar? Los archivos completos se conservan.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
    manager.cancel()
    return True


class DesktopSessionController(QObject):
    """Long-lived Qt controller; HTTP workers never create or invoke widgets."""
    changed = Signal(dict)

    def __init__(self, service, on_files, parent=None):
        super().__init__(parent)
        self.service = service
        self.on_files = on_files
        self.dialog = None
        self.processing = False
        self.delivering = False
        self.stopped = False
        self._delivery = None
        self.dispatch_timer = QTimer(self)
        self.dispatch_timer.setSingleShot(True)
        self.dispatch_timer.timeout.connect(self._deliver)
        self.timer = QTimer(self)
        self.timer.setInterval(350)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def tick(self):
        if self.stopped:
            return
        st = self.service.manager.status()
        self.changed.emit(st)
        if self.processing or not st['can_review']:
            return
        modal = QApplication.activeModalWidget()
        if self.dialog is not None:
            if self.dialog.isVisible() and modal is self.dialog:
                self.dialog.accept()
            # Wait for the QR exec() to unwind before opening any other modal.
            return
        if modal is not None or QApplication.activePopupWidget() is not None:
            return
        paths = self.service.manager.take()
        if not paths:
            return
        self.processing = True
        self._delivery = (paths, st['interrupted'])
        # Return from the repeating timer before entering a nested modal event loop.
        # Its next timeouts then remain available to update both indicators.
        self.dispatch_timer.start(0)

    def _deliver(self):
        if self.stopped or self._delivery is None:
            return
        # A modal may have appeared after the lease was taken. Do not nest import UIs.
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            self.dispatch_timer.start(150)
            return
        paths, interrupted = self._delivery
        self._delivery = None
        self.delivering = True
        try:
            self.on_files(paths, interrupted)
        finally:
            self.service.manager.release()
            self.processing = False
            self.delivering = False
            self.changed.emit(self.service.manager.status())

    def stop(self):
        self.stopped = True
        self.timer.stop()
        self.dispatch_timer.stop()
        self._delivery = None


class SessionIndicator(QPushButton):
    """One real keyboard-accessible control shared by all session views."""
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setObjectName('MobileSessionIndicator')
        self.setIcon(vector_icon('assets/icons/mobile.svg'))
        self.setIconSize(QSize(26, 26))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setDefault(False)
        self.setAccessibleName('HEMOS DESCONECTADO')
        self.setStyleSheet('''QPushButton#MobileSessionIndicator {
            background:#fffaf2; color:#4d563c; border:1px solid #ded2c2;
            border-radius:14px; padding:6px 12px; font-size:12px; font-weight:650;
        }
        QPushButton#MobileSessionIndicator:hover {background:#eee3d2; border-color:#a29d82;}
        QPushButton#MobileSessionIndicator:pressed {background:#e5d7c3;}
        QPushButton#MobileSessionIndicator:focus {border:1px solid #68764e;}
        QPushButton#MobileSessionIndicator[lowTime="true"] {color:#925333;}
        ''')
        # Reserve the longest state in advance; countdown never relayouts the header.
        self.setText('Esperando conexión · 88:88\nHEMOS DESCONECTADO')
        self.ensurePolished()
        metrics = self.fontMetrics()
        text_width = max(metrics.horizontalAdvance(line) for line in self.text().splitlines())
        self.setFixedSize(max(self.sizeHint().width(), text_width + 26 + 42),
                          max(self.sizeHint().height(), 2 * metrics.lineSpacing() + 18, 48))
        self.clicked.connect(self.end_session)
        controller.changed.connect(self.refresh)
        self.refresh(controller.service.manager.status())

    def refresh(self, st):
        if self.isHidden() == st['active']:
            self.setVisible(st['active'])
        n = st['remaining']
        status = 'Móvil conectado' if st['connected'] else 'Esperando conexión'
        text = f'{status} · {n//60:02d}:{n%60:02d}'
        label = text + '\nHEMOS DESCONECTADO'
        if self.text() != label:
            self.setText(label)
            self.setAccessibleDescription(text + '. Pulsa para finalizar la sesión móvil.')
        low = n < 60
        if self.property('lowTime') != low:
            self.setProperty('lowTime', low)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()

    def end_session(self):
        if disconnect(self.controller.service.manager, self):
            self.controller.changed.emit(self.controller.service.manager.status())
