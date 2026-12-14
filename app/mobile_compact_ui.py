"""FIX02 candidate: one static HCM1 QR. Overflow never emits partial data."""
from datetime import datetime
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QPushButton,QFileDialog,QWidget
from PySide6.QtGui import QPixmap,QImage
from .dialogs import QMessageBox
from .mobile_snapshot import filename,save_file,parse_snapshot
from .mobile_snapshot_ui import qr_pixmap,MODES
from .mobile_compact import project,encode
from .shopping_qr import qr_matrix
from .mobile_snapshot_transfer import SnapshotSession
from .resources import resource_path

def static_pixmap(code):
    matrix=qr_matrix(code);n=len(matrix);scale=max(3,420//n)
    image=QImage(n,n,QImage.Format.Format_RGB32);image.fill(Qt.GlobalColor.white)
    for y,row in enumerate(matrix):
        for x,dark in enumerate(row):
            if dark:image.setPixel(x,y,0xff000000)
    return QPixmap.fromImage(image.scaled(n*scale,n*scale,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation))

class CompactSnapshotDialog(QDialog):
    def __init__(self,packet,parent=None,*,preimages=None):
        super().__init__(parent);self.packet=packet;self.preimages=preimages or {};self.demo=False;self.code=None;self.session=None
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick_diagnostic)
        self.setWindowTitle('HEMOS ACTUALIZADO');self.setMinimumWidth(440);l=QVBoxLayout(self)
        self.info=QLabel();self.info.setWordWrap(True);self.info.setTextFormat(Qt.TextFormat.PlainText);l.addWidget(self.info)
        self.qr=QLabel();self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter);l.addWidget(self.qr)
        self.status=QLabel();self.status.setWordWrap(True);self.status.setTextFormat(Qt.TextFormat.PlainText);l.addWidget(self.status)
        self.options_button=QPushButton('Opciones');self.options_button.setCheckable(True);l.addWidget(self.options_button)
        self.options=QWidget();ol=QVBoxLayout(self.options);l.addWidget(self.options);self.options.hide();self.options_button.toggled.connect(self.options.setVisible)
        save=QPushButton('GUARDAR ARCHIVO');save.clicked.connect(self.save);ol.addWidget(save)
        self.sample=QPushButton('ENSAYO · DATOS FICTICIOS');self.sample.clicked.connect(self.use_demo);ol.addWidget(self.sample)
        diag=QPushButton('DIAGNÓSTICO WI-FI · ENSAYO');diag.clicked.connect(self.diagnostic);ol.addWidget(diag)
        close=QPushButton('HEMOS DESCONECTADO');close.clicked.connect(self.reject);l.addWidget(close)
        self.show_code()
    def stop_diagnostic(self):
        self.timer.stop()
        if self.session:self.session.close();self.session=None
    def show_code(self):
        self.stop_diagnostic()
        p=parse_snapshot(resource_path('assets/mobile_snapshot_demo.json').read_bytes()) if self.demo else self.packet
        plan=p['plan'];date=lambda x:datetime.fromisoformat(x).strftime('%d/%m/%Y')
        self.info.setText(('ENSAYO · DATOS FICTICIOS\n' if self.demo else '')+f"{MODES[plan['period_type']]} · {date(plan['start_date'])} — {date(plan['end_date'])}")
        self.qr.clear();self.code=None
        try:
            self.code=encode(project(p,None if self.demo else self.preimages,self.demo));self.qr.setPixmap(static_pixmap(self.code));self.status.setText('Escanea el QR desde Hemos Comido.')
        except (ValueError,TypeError,OverflowError) as e:
            self.code=None;self.status.setText(str(e));self.options_button.setChecked(True)
    def diagnostic(self):
        # The previous HCS1 route failed in real iOS. Only run a deliberate, isolated probe.
        self.stop_diagnostic();self.qr.clear();self.code=None;self.demo=True;self.sample.setText('VOLVER AL MENÚ REAL')
        self.info.setText('DIAGNÓSTICO WI-FI · DATOS FICTICIOS')
        try:
            self.session=SnapshotSession(parse_snapshot(resource_path('assets/mobile_snapshot_demo.json').read_bytes()),demo=True);self.session.start()
            self.code=self.session.qr_code(True);self.qr.setPixmap(qr_pixmap(self.code));self.timer.start(500);self.tick_diagnostic()
        except (ValueError,OSError) as exc:self.stop_diagnostic();self.status.setText('No se pudo abrir la sesión privada.')
    def tick_diagnostic(self):
        if not self.session:return
        if not self.session.remaining:self.stop_diagnostic();self.qr.clear();self.code=None;self.status.setText('Sesión de ensayo caducada.');return
        counts=self.session.diagnostic_counts();details=' · '.join(f'{method} {code}: {n}' for (method,code),n in sorted(counts.items())) or 'Sin peticiones recibidas'
        self.status.setText(f'{details} · Recepciones: {self.session.downloads}\nWi-Fi doméstica · HTTP sin cifrar.')
    def done(self,result):
        self.stop_diagnostic();super().done(result)
    def use_demo(self):
        self.demo=not self.demo;self.sample.setText('VOLVER AL MENÚ REAL' if self.demo else 'ENSAYO · DATOS FICTICIOS');self.show_code()
    def save(self):
        p=parse_snapshot(resource_path('assets/mobile_snapshot_demo.json').read_bytes()) if self.demo else self.packet
        path,_=QFileDialog.getSaveFileName(self,'Guardar instantánea',('ENSAYO_' if self.demo else '')+filename(p),'JSON (*.json)')
        if path:
            try:save_file(path,p);self.status.setText('Archivo guardado.')
            except OSError:QMessageBox.warning(self,'HEMOS ACTUALIZADO','No se pudo guardar el archivo.')
