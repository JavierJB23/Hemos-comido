"""Qt view of the reusable transfer capability; polling stays on the UI thread."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QMessageBox
from .branding import application_icon
from .import_review_ui import STYLE, button
from .mobile_transfer import qr_png


class MobileTransferDialog(QDialog):
    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.paths = ()
        self.setWindowTitle('HEMOS PENSADO · Carga móvil')
        self.setWindowIcon(application_icon())
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 20, 25, 20)
        layout.setSpacing(10)
        title = QLabel('Escanea el código QR')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet('font-size:23px;font-weight:750;color:#4d563c;')
        layout.addWidget(title)
        instructions = QLabel('Abre la cámara del iPhone y escanea el QR. Ambos dispositivos deben estar en la misma red privada. Si Windows pregunta, permite el acceso solo en redes privadas.')
        instructions.setWordWrap(True)
        instructions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(instructions)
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
        self.review_button = button('REVISAR ARCHIVOS RECIBIDOS', True)
        self.review_button.clicked.connect(self.review)
        layout.addWidget(self.review_button)
        self.new_button = button('NUEVA SESIÓN')
        self.new_button.clicked.connect(self.open_session)
        layout.addWidget(self.new_button)
        row = QHBoxLayout()
        end = button('FINALIZAR SESIÓN')
        close = button('CERRAR')
        end.clicked.connect(self.end_session)
        close.clicked.connect(self.reject)
        row.addWidget(end); row.addWidget(close); layout.addLayout(row)
        note = QLabel('Cerrar conserva la sesión y los archivos recibidos. Finalizar invalida el QR y descarta los archivos pendientes.')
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
            self.url = self.service.open()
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
        elif st['receiving'] or st['batch']:
            message = 'Recibiendo archivos…'
        elif st['count']:
            message = 'Archivos recibidos. Continúa hacia la revisión.'
            if st['interrupted']:
                message = 'Transferencia interrumpida. Puedes revisar los archivos válidos recibidos.'
        elif st['connected']:
            message = 'Móvil conectado. Selecciona y envía archivos.'
        else:
            message = 'Esperando conexión…'
        if st['count']:
            message += f' ({st["count"]} pendientes)'
        self.status_label.setText(message)
        self.countdown.setText(f'Tiempo restante: {remaining//60:02d}:{remaining%60:02d}')
        self.review_button.setEnabled(st['can_review'])
        self.new_button.setVisible(bool(self.error or not remaining))

    def review(self):
        self.paths = self.service.manager.take()
        if self.paths:
            self.accept()

    def end_session(self):
        if QMessageBox.question(self, 'Finalizar sesión', '¿Finalizar la conexión y descartar los archivos pendientes de revisión?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.service.manager.cancel()
            self.reject()

    def show_help(self):
        QMessageBox.information(self, '¿Problemas de conexión?', 'Comprueba que el PC y el iPhone estén en la misma red privada (no Wi-Fi de invitados). Permite Hemos Comido en el firewall de Windows solo para redes privadas. Desconecta temporalmente una VPN si bloquea la red local. Si la red aísla los dispositivos, prueba otra red de confianza. Cierra y vuelve a abrir Hemos Comido si has cambiado de red. No necesitas configurar puertos ni instalar nada.')
