"""Independent optical shopping dialog. One static code; no server or sequence."""
from PySide6.QtCore import Qt, QEvent, Signal
from PySide6.QtGui import QImage, QPixmap, QColor, QIcon, QPainter
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFileDialog, QSizePolicy
from qrcode.exceptions import DataOverflowError
from .dialogs import QMessageBox
from .shopping_qr import encode_single, qr_matrix, SingleQRCapacityError
from .shopping_export import _json, filename
from .resources import resource_path


class QRImageLabel(QLabel):
    geometry_changed = Signal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.geometry_changed.emit()

    def event(self, event):
        result = super().event(event)
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            self.geometry_changed.emit()
        return result


class ShoppingQRDialog(QDialog):
    def __init__(self, payload, parent=None, *, item_keys):
        super().__init__(parent)
        self.payload = payload
        self.frame = None
        self.matrix = None
        try:
            frame = encode_single(payload, item_keys)
            self.matrix = qr_matrix(frame)
            self.frame = frame
        except (SingleQRCapacityError, DataOverflowError):
            # Keep the complete JSON available; never truncate or generate a sequence.
            pass
        self.setWindowTitle('HEMOS ENVIADO AL MÓVIL')
        icon_path = str(resource_path('assets/AppIcon.png'))
        self.setWindowIcon(QIcon(icon_path))
        self.setStyleSheet('QDialog {background:#f7f1e7;color:#4d563c;} QLabel {color:#4d563c;} QPushButton {background:#fffaf2;color:#4d563c;border:1px solid #ded2c2;border-radius:12px;padding:8px 14px;} QPushButton:hover {background:#eee7da;} QPushButton#shoppingClose {background:#4d563c;color:white;} QPushButton#shoppingClose:hover {background:#626e4e;}')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18,12,18,12)
        layout.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(QPixmap(icon_path).scaled(44,44,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)
        title = QLabel('HEMOS ENVIADO AL MÓVIL')
        title.setStyleSheet('font-size:21px;font-weight:800;')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        layout.addWidget(title)
        date = lambda s: '/'.join(s.split('-')[::-1])
        info = QLabel(f"{date(payload['start_date'])} — {date(payload['end_date'])} · {len(payload['items'])} productos")
        info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info.setWordWrap(True)
        layout.addWidget(info)
        self.qr = QRImageLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.qr.setMinimumSize(1,1)
        if self.matrix is not None:
            self.qr.setMinimumSize(len(self.matrix),len(self.matrix))
        layout.addWidget(self.qr,1)
        self.qr.geometry_changed.connect(self.render_frame)
        hint = QLabel('Abre HEMOS COMPRADO en tu móvil y pulsa IMPORTAR LISTA.' if self.matrix is not None else 'Esta lista es demasiado grande para enviarla mediante un único QR. Puedes guardarla como archivo e importarla desde HEMOS COMPRADO.')
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.save_button = QPushButton('Guardar archivo')
        self.save_button.clicked.connect(self.save_file)
        row.addWidget(self.save_button)
        self.close_button = QPushButton('CERRAR')
        self.close_button.setObjectName('shoppingClose')
        self.close_button.clicked.connect(self.accept)
        row.addWidget(self.close_button)
        screen = self.screen().availableGeometry()
        width = max(1, min(876, screen.width()-40))
        height = max(1, min(1060, screen.height()-60))
        self.setMaximumSize(width,height)
        if self.matrix is None:
            self.qr.hide()
            self.resize(min(460,width),min(260,height))
        else:
            size = max(1,min(840,height-220,width-36))
            self.resize(min(width,size+36),min(height,size+220))
            layout.activate()
            self.render_frame()

    def showEvent(self, event):
        super().showEvent(event)
        if self.matrix is not None:
            self.layout().activate()
            self.render_frame()

    def render_frame(self):
        if self.matrix is None:
            return
        matrix = self.matrix
        n = len(matrix)
        dpr = self.qr.devicePixelRatioF()
        # Integer physical pixels per module; no smoothing or stretch.
        side = min(self.qr.width(),self.qr.height())
        scale = int(side*dpr)//n
        if scale < 1:
            self.qr.clear()
            return
        im = QImage(n*scale,n*scale,QImage.Format.Format_RGB32)
        im.fill(QColor('white'))
        painter = QPainter(im)
        for y,row in enumerate(matrix):
            for x,black in enumerate(row):
                if black:
                    painter.fillRect(x*scale,y*scale,scale,scale,QColor('black'))
        painter.end()
        pix = QPixmap.fromImage(im)
        pix.setDevicePixelRatio(dpr)
        self.qr.setPixmap(pix)

    def save_file(self):
        path,_ = QFileDialog.getSaveFileName(self,'Guardar lista',filename(self.payload),'JSON (*.json)')
        if path:
            try:
                from pathlib import Path
                Path(path).write_bytes(_json(self.payload))
            except OSError:
                QMessageBox.warning(self,'HEMOS COMPRADO','No se pudo guardar el archivo.')
