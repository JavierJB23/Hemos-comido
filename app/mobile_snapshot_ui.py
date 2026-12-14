"""Explicit Windows export of committed data. Independent from recipe upload/HCQ2."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QPushButton,QFileDialog
from .dialogs import QMessageBox
from .mobile_snapshot import filename,save_file,parse_snapshot
from .resources import resource_path
from .mobile_snapshot_transfer import SnapshotSession
from .shopping_export import _json
import qrcode


class SnapshotDialog(QDialog):
    def __init__(self, packet, parent=None, *, sync_status=None, demo=False):
        super().__init__(parent); self.packet=packet; self.session=None; self.demo=demo; self.sync_status=sync_status
        self.setWindowTitle('HEMOS ACTUALIZADO'); self.setMinimumWidth(440)
        l=QVBoxLayout(self)
        self.info=QLabel();self.info.setTextFormat(Qt.TextFormat.PlainText);self.info.setWordWrap(True);l.addWidget(self.info);self.refresh_info()
        self.status=QLabel('Copia de los datos guardados. La transferencia HTTP no cifra los datos. Solo Wi-Fi doméstica de confianza.');self.status.setWordWrap(True);l.addWidget(self.status)
        self.qr=QLabel();self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter);l.addWidget(self.qr)
        self.start_button=QPushButton('ABRIR SESIÓN Y MOSTRAR QR');self.start_button.clicked.connect(self.start);l.addWidget(self.start_button)
        save=QPushButton('GUARDAR ARCHIVO');save.clicked.connect(self.save);l.addWidget(save)
        sample=QPushButton('ENSAYO 11A · DATOS FICTICIOS');sample.clicked.connect(self.use_demo);l.addWidget(sample)
        close=QPushButton('HEMOS DESCONECTADO');close.clicked.connect(self.reject);l.addWidget(close)
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.start(1000)

    def refresh_info(self):
        p=self.packet; plan=p['plan'];prefix='ENSAYO · DATOS FICTICIOS\n' if self.demo else ''
        sync='' if self.demo or not self.sync_status else '\nEstado al capturar: '+self.sync_status
        self.info.setText(prefix+f"{plan['period_type'].upper()} · {plan['start_date']} — {plan['end_date']}\n{len(p['recipes'])} recetas · {len(p['pantry'])} necesidades · {len(p['shopping']['items'])} productos\n{p['source']['label']} · {p['captured_at']}\n{len(_json(p)):,} bytes"+sync)

    def use_demo(self):
        if self.demo:return
        if QMessageBox.question(self,'Ensayo 11A','¿Cambiar a una instantánea ficticia para probar la transferencia? No modifica el plan ni los datos del PC.')!=QMessageBox.StandardButton.Yes:return
        if self.session:self.session.close();self.session=None
        self.packet=parse_snapshot(resource_path('assets/mobile_snapshot_demo.json').read_bytes());self.demo=True
        self.refresh_info();self.qr.clear();self.start_button.setEnabled(True);self.status.setText('Ensayo ficticio. No importes esta copia en la PWA de producción.')

    def start(self):
        if self.session:self.session.close();self.session=None
        try:
            self.session=SnapshotSession(self.packet);url=self.session.start()
            code=qrcode.QRCode(box_size=6,border=4);code.add_data(url);code.make(fit=True)
            matrix=code.get_matrix(); scale=5; image=QImage(len(matrix)*scale,len(matrix)*scale,QImage.Format.Format_RGB32);image.fill(Qt.GlobalColor.white)
            for y,row in enumerate(matrix):
                for x,dark in enumerate(row):
                    if dark:
                        for dy in range(scale):
                            for dx in range(scale):image.setPixel(x*scale+dx,y*scale+dy,0xff000000)
            self.qr.setPixmap(QPixmap.fromImage(image));self.start_button.setEnabled(False);self.tick()
        except (ValueError,OSError) as exc:
            if self.session:self.session.close();self.session=None
            QMessageBox.warning(self,'HEMOS ACTUALIZADO',str(exc))

    def tick(self):
        if self.session is None:return
        n=self.session.remaining
        self.status.setText(f'Sesión: {n//60:02d}:{n%60:02d} · Descargas completadas: {self.session.downloads}. Solo red doméstica. Guarda en Archivos.')
        if not n:self.qr.clear();self.start_button.setEnabled(True)

    def save(self):
        path,_=QFileDialog.getSaveFileName(self,'Guardar instantánea',("ENSAYO_" if self.demo else "")+filename(self.packet),'JSON (*.json)')
        if path:
            try:save_file(path,self.packet);self.status.setText('Archivo guardado.')
            except OSError:QMessageBox.warning(self,'HEMOS ACTUALIZADO','No se pudo guardar el archivo.')

    def done(self,result):
        self.timer.stop()
        if self.session:self.session.close();self.session=None
        super().done(result)
