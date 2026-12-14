"""FIX01: direct session QR, bounded optical transport, and file fallback."""
from datetime import datetime
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QFileDialog
from .dialogs import QMessageBox
from .mobile_snapshot import filename,save_file,parse_snapshot
from .resources import resource_path
from .mobile_snapshot_transfer import SnapshotSession
from .mobile_snapshot_qr import encode_frames
import qrcode

MODES={'weekly':'SEMANAL','biweekly':'BISEMANAL','monthly':'MENSUAL'}
FRAME_MS=1000


def qr_pixmap(text):
    code=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,border=4);code.add_data(text);code.make(fit=True)
    matrix=code.get_matrix(); n=len(matrix); scale=max(3,420//n)
    image=QImage(n,n,QImage.Format.Format_RGB32);image.fill(Qt.GlobalColor.white)
    for y,row in enumerate(matrix):
        for x,dark in enumerate(row):
            if dark:image.setPixel(x,y,0xff000000)
    return QPixmap.fromImage(image.scaled(n*scale,n*scale,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation))


class SnapshotDialog(QDialog):
    def __init__(self, packet, parent=None, *, sync_status=None, demo=False):
        super().__init__(parent);self.packet=packet;self.session=None;self.demo=demo;self.sync_status=sync_status
        self.original=(packet,demo);self.frames=[];self.index=0
        self.setWindowTitle('HEMOS ACTUALIZADO');self.setMinimumWidth(440)
        l=QVBoxLayout(self)
        self.info=QLabel();self.info.setTextFormat(Qt.TextFormat.PlainText);self.info.setWordWrap(True);l.addWidget(self.info);self.refresh_info()
        self.status=QLabel();self.status.setWordWrap(True);l.addWidget(self.status)
        self.qr=QLabel();self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter);l.addWidget(self.qr)
        self.start_button=QPushButton('MOSTRAR QR · WI-FI');self.start_button.clicked.connect(self.start);l.addWidget(self.start_button)
        self.data_button=QPushButton('QR DE DATOS');self.data_button.clicked.connect(self.start_data);l.addWidget(self.data_button)
        controls=QHBoxLayout();self.pause=QPushButton('PAUSAR');self.pause.clicked.connect(self.toggle_pause);controls.addWidget(self.pause)
        self.restart=QPushButton('REINICIAR');self.restart.clicked.connect(self.restart_data);controls.addWidget(self.restart);l.addLayout(controls)
        self.pause.hide();self.restart.hide()
        save=QPushButton('GUARDAR ARCHIVO');save.clicked.connect(self.save);l.addWidget(save)
        self.download_button=QPushButton('QR DE ARCHIVO');self.download_button.clicked.connect(self.start_download);l.addWidget(self.download_button)
        self.sample=QPushButton('ENSAYO · DATOS FICTICIOS');self.sample.clicked.connect(self.use_demo);l.addWidget(self.sample)
        if self.demo:self.sample.hide()
        close=QPushButton('HEMOS DESCONECTADO');close.clicked.connect(self.reject);l.addWidget(close)
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.start(1000)
        self.optical_timer=QTimer(self);self.optical_timer.timeout.connect(self.advance)

    def refresh_info(self):
        p=self.packet;plan=p['plan'];prefix='ENSAYO · DATOS FICTICIOS\n' if self.demo else ''
        sync='' if self.demo or not self.sync_status else '\n'+self.sync_status
        date=lambda value:datetime.fromisoformat(value).strftime('%d/%m/%Y')
        stamp=datetime.fromisoformat(p['captured_at'].replace('Z','+00:00')).astimezone().strftime('%d/%m/%Y %H:%M')
        self.info.setText(prefix+f"{MODES[plan['period_type']]} · {date(plan['start_date'])} — {date(plan['end_date'])}\n{len(p['recipes'])} recetas · {len(p['shopping']['items'])} productos\n{p['source']['label']} · {stamp}"+sync)

    def stop_transfer(self):
        self.optical_timer.stop();self.frames=[];self.index=0
        if self.session:self.session.close();self.session=None
        self.qr.clear();self.pause.hide();self.restart.hide();self.start_button.setEnabled(True);self.data_button.setEnabled(True);self.download_button.setEnabled(True);self.status.clear()

    def use_demo(self):
        if self.demo and not self.original[1]:
            self.stop_transfer();self.packet,self.demo=self.original;self.sample.setText('ENSAYO · DATOS FICTICIOS');self.refresh_info();return
        if self.demo:return
        if QMessageBox.question(self,'Ensayo','¿Probar con datos ficticios? No cambia el menú guardado.')!=QMessageBox.StandardButton.Yes:return
        self.stop_transfer();self.packet=parse_snapshot(resource_path('assets/mobile_snapshot_demo.json').read_bytes());self.demo=True
        self.sample.setText('VOLVER AL MENÚ REAL');self.refresh_info()

    def start(self):self.start_network(False)

    def start_download(self):self.start_network(True)

    def start_network(self, legacy):
        self.stop_transfer()
        try:
            self.session=SnapshotSession(self.packet,demo=self.demo);url=self.session.start()
            self.qr.setPixmap(qr_pixmap(url if legacy else self.session.qr_code(self.demo)));(self.download_button if legacy else self.start_button).setEnabled(False);self.tick()
        except (ValueError,OSError) as exc:
            self.stop_transfer();self.status.setText('No se pudo abrir la sesión Wi-Fi. Usa QR DE DATOS o GUARDAR ARCHIVO.')

    def start_data(self):
        self.stop_transfer()
        try:self.frames=encode_frames(self.packet,self.demo)
        except ValueError as exc:self.status.setText(str(exc));return
        self.show_frame();self.data_button.setEnabled(False)
        if len(self.frames)>1:
            self.pause.show();self.restart.show();self.pause.setText('PAUSAR');self.optical_timer.start(FRAME_MS)

    def show_frame(self):
        if not self.frames:return
        self.qr.setPixmap(qr_pixmap(self.frames[self.index]));self.status.setText(f'QR {self.index+1}/{len(self.frames)}'+(' · También puedes guardar un archivo.' if len(self.frames)>60 else ''))

    def advance(self):
        if self.frames:self.index=(self.index+1)%len(self.frames);self.show_frame()

    def toggle_pause(self):
        if not self.frames:return
        if self.optical_timer.isActive():self.optical_timer.stop();self.pause.setText('REANUDAR')
        else:self.optical_timer.start(FRAME_MS);self.pause.setText('PAUSAR')

    def restart_data(self):self.index=0;self.show_frame()

    def tick(self):
        if self.session is None:return
        n=self.session.remaining
        if not n:self.stop_transfer();self.status.setText('Sesión caducada.');return
        self.status.setText(f'{n//60:02d}:{n%60:02d} · Recepciones: {self.session.downloads}\nWi-Fi doméstica · HTTP sin cifrar.')

    def save(self):
        path,_=QFileDialog.getSaveFileName(self,'Guardar instantánea',('ENSAYO_' if self.demo else '')+filename(self.packet),'JSON (*.json)')
        if path:
            try:save_file(path,self.packet);self.status.setText('Archivo guardado.')
            except OSError:QMessageBox.warning(self,'HEMOS ACTUALIZADO','No se pudo guardar el archivo.')

    def done(self,result):
        self.timer.stop();self.stop_transfer();super().done(result)
