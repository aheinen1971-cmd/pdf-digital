"""Offline image import and export. Never pass original metadata to an encoder."""
import base64
import io
import os
import re
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pymupdf as pdf
from PySide6.QtCore import Qt, QByteArray
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication,QCheckBox,QComboBox,QDialog,QFileDialog,
    QFormLayout,QHBoxLayout,QLabel,QListWidget,QPushButton,QSpinBox,QVBoxLayout,
    QScrollArea,QWidget)
from PIL import Image, ImageOps, ImageEnhance
import pillow_jxl
from importlib.util import find_spec

if os.name == 'nt':
    _plat = Path(find_spec('pillow_heif').origin).resolve().parents[1] / 'pillow_heif-1.9.0.data/platlib'
    if _plat.is_dir():
        _dll = os.add_dll_directory(str(_plat))
import pillow_heif
pillow_heif.register_heif_opener()

FORMATS = dict(jpg='JPEG', jpeg='JPEG', png='PNG', bmp='BMP', tif='TIFF', tiff='TIFF',
               webp='WEBP', heic='HEIF', heif='HEIF', avif='AVIF', gif='GIF', svg='SVG', jxl='JXL')
LOSSY = {'JPEG','WEBP','HEIF','AVIF','JXL'}
LIMIT = 40_000_000


def bounds(w,h):
    if min(w,h)<1 or max(w,h)>24000 or w*h>LIMIT:
        raise ValueError(f'{w} × {h} px · max. 40 MP / 24000 px')


def clean(im):
    im = ImageOps.exif_transpose(im)
    mode = 'RGBA' if 'A' in im.getbands() or 'transparency' in im.info else 'RGB'
    out = im.convert(mode)
    out.info.clear()
    return out


def opaque(im):
    if im.mode == 'RGB':
        return im
    result = Image.new('RGB',im.size,'white')
    result.paste(im,mask=im.getchannel('A'))
    return result


def svg(data):
    # Static subset only. No scripts, external resources, CSS imports or entities.
    if len(data)>16_000_000 or b'\x00' in data or b'<!' in data:
        raise ValueError('SVG')
    root = ET.fromstring(data.decode('utf-8-sig'))
    if root.tag.split('}')[-1] != 'svg':
        raise ValueError('SVG')
    for el in root.iter():
        tag = el.tag.split('}')[-1].lower()
        if tag in ('script','foreignobject','use','animate','set','style','filter','feimage'):
            raise ValueError('SVG · '+tag)
        for key,value in el.attrib.items():
            name=key.split('}')[-1].lower()
            if name.startswith('on') or '@import' in value.lower() or re.search(r'url\((?!#)',value,re.I):
                raise ValueError('SVG')
            if name in ('href','src'):
                if tag!='image' or not value.startswith('data:image/png;base64,'):
                    raise ValueError('SVG')
                with Image.open(io.BytesIO(base64.b64decode(value.split(',',1)[1],validate=True)),formats=['PNG']) as img:
                    bounds(*img.size)
    renderer=QSvgRenderer(QByteArray(data))
    if not renderer.isValid() or renderer.animated():
        raise ValueError('SVG')
    size=renderer.defaultSize()
    bounds(size.width(),size.height())
    q=QImage(size,QImage.Format.Format_RGBA8888)
    q.fill(Qt.GlobalColor.transparent)
    painter=QPainter(q)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    return Image.frombytes('RGBA',(q.width(),q.height()),bytes(q.constBits()))


def load_file(path,index=0):
    path=Path(path)
    ext=path.suffix.lower()[1:]
    if ext not in FORMATS or path.stat().st_size>128*1024*1024:
        raise ValueError(path.name+' · max. 128 MiB')
    if ext=='svg':
        return svg(path.read_bytes()),1
    with Image.open(path,formats=[FORMATS[ext]]) as im:
        bounds(*im.size)
        count=im.n_frames if im.format in ('TIFF','HEIF') else 1
        im.seek(index)
        bounds(*im.size)
        return clean(im),count


def edit(im,steps):
    angle,light,contrast,left,top,right,bottom=steps
    w,h=im.size
    if left+right>=100 or top+bottom>=100:
        raise ValueError('✂ < 100 %')
    im=im.crop((w*left//100,h*top//100,w-w*right//100,h-h*bottom//100))
    if angle:
        from math import radians,cos,sin,ceil
        a=radians(angle)
        bounds(ceil(abs(im.width*cos(a))+abs(im.height*sin(a))),ceil(abs(im.height*cos(a))+abs(im.width*sin(a))))
        im=im.rotate(-angle,expand=True,resample=Image.Resampling.BICUBIC,
                     fillcolor='white' if im.mode=='RGB' else (0,0,0,0))
    bounds(*im.size)
    if light!=100:
        im=ImageEnhance.Brightness(im).enhance(light/100)
    if contrast!=100:
        im=ImageEnhance.Contrast(im).enhance(contrast/100)
    return im


def encode(im,ext,quality=90):
    fmt=FORMATS[ext]
    if fmt=='SVG':
        payload=base64.b64encode(encode(im,'png')).decode()
        w,h=im.size
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" height="{h}">'
                f'<image width="{w}" height="{h}" xlink:href="data:image/png;base64,{payload}"/></svg>').encode()
    if fmt in ('JPEG','BMP','GIF'):
        im=opaque(im)
    buf=io.BytesIO()
    im.save(buf,fmt,**({'quality':quality} if fmt in LOSSY else {}))
    return buf.getvalue()


def make_pdf(images,quality,ocr=None):
    with pdf.open() as doc:
        for im in images:
            w,h=im.size
            scale=min(72/150,842/max(w,h))
            page=doc.new_page(width=max(1,w*scale),height=max(1,h*scale))
            page.insert_image(page.rect,stream=encode(opaque(im),'jpg',quality))
            if ocr:
                ocr(page)
        return doc.tobytes(garbage=4,deflate=True)


def write_new(path,data):
    # Publish a complete file exclusively. Never replace an existing document.
    path=Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
    try:
        temp.write_bytes(data)
        if os.name=='nt':
            os.rename(temp,path)
        else:
            os.link(temp,path)
    finally:
        temp.unlink(missing_ok=True)

DEFAULT=(0,100,100,0,0,0,0)


class Photos(QDialog):
    def __init__(self,owner,recognize):
        super().__init__(owner)
        self.setLayoutDirection(owner.layoutDirection())
        self.owner=owner
        self.recognize=recognize
        self.items=[]
        self.loaded=None
        self.ui=t=owner.ui
        self.setWindowTitle(t('Bilder & Fotos'))
        self.setAcceptDrops(True)
        self.resize(960,680)
        layout=QVBoxLayout(self)
        def row(parent):
            box=QHBoxLayout()
            parent.addLayout(box)
            return box
        def button(box,label,fn):
            b=QPushButton(t(label).replace('&','&&'))
            b.setAutoDefault(False)
            b.clicked.connect(lambda: self.guard(fn))
            box.addWidget(b)
            return b
        top=row(layout)
        button(top,'Fotos hinzufügen',self.browse)
        button(top,'Zwischenablage',self.paste)
        for label,all_pages in [('Aktuelle Seite',False),('Alle Seiten',True)]:
            button(top,label,lambda a=all_pages:self.pages(a)).setEnabled(bool(owner.current))
        hint=QLabel(t('Fotos hier ablegen. Kopien ohne GPS-Daten. GIF: erstes Bild. SVG: Rasterbild.'))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        center=row(layout)
        left=QVBoxLayout()
        center.addLayout(left,2)
        self.list=QListWidget()
        self.list.setAccessibleName(t('Bilder & Fotos'))
        self.list.setMinimumWidth(120)
        left.addWidget(self.list)
        arrows=row(left)
        button(arrows,'Nach oben',lambda:self.move(-1))
        button(arrows,'Nach unten',lambda:self.move(1))
        button(left,'Entfernen',self.remove)
        self.view=QLabel(t('Vorschau'))
        from PySide6.QtWidgets import QSizePolicy
        self.view.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        self.view.setMinimumSize(140,160)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setStyleSheet('background:#251c2b;color:white;border-radius:12px')
        center.addWidget(self.view,4)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        settings=QWidget()
        form=QFormLayout(settings)
        scroll.setWidget(settings)
        scroll.setMinimumWidth(235)
        center.addWidget(scroll,2)
        self.controls=[]
        for i,(label,default) in enumerate(zip(['Drehwinkel','Helligkeit','Kontrast','✂ ←','✂ ↑','✂ →','✂ ↓'],DEFAULT)):
            spin=QSpinBox()
            spin.setRange(-180 if not i else 0,180 if not i else 200 if i<3 else 99)
            spin.setSuffix('°' if not i else ' %')
            spin.setValue(default)
            spin.valueChanged.connect(self.update_edit)
            self.controls.append(spin)
            if i==3:
                form.addRow(QLabel(t('Zuschneiden')))
            form.addRow(t(label),spin)
        reset=QPushButton(t('Zurücksetzen'))
        reset.clicked.connect(self.reset)
        form.addRow(reset)
        self.format=QComboBox()
        self.format.addItems(['PDF']+[e.upper() for e in FORMATS])
        form.addRow(t('Dateiformat'),self.format)
        self.quality=QSpinBox()
        self.quality.setRange(1,100)
        self.quality.setValue(90)
        form.addRow(t('Qualität'),self.quality)
        self.ocr=QCheckBox(t('Texterkennung'))
        form.addRow(self.ocr)
        self.all=QCheckBox(t('Alle Seiten'))
        self.all.setChecked(True)
        form.addRow(self.all)
        self.status=QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        bottom=row(layout)
        button(bottom,'Dateigröße prüfen',lambda:self.export(False))
        button(bottom,'Kopie speichern',lambda:self.export(True))
        button(bottom,'Schließen',self.reject)
        self.list.currentRowChanged.connect(self.select)
        self.format.currentTextChanged.connect(self.mode)
        for sig in (self.quality.valueChanged,self.ocr.toggled,self.all.toggled):
            sig.connect(self.invalidate)
        self.mode()

    def guard(self,fn):
        try:
            fn()
        except Exception as e:
            self.owner.error(e)

    def mode(self):
        ext=self.format.currentText().lower()
        self.quality.setEnabled(ext=='pdf' or FORMATS.get(ext) in LOSSY)
        self.ocr.setEnabled(ext=='pdf')
        self.invalidate()

    def invalidate(self):
        self.prepared=None
        self.status.clear()

    def browse(self):
        paths,_=QFileDialog.getOpenFileNames(self,self.windowTitle(),'',self.windowTitle()+' ('+' '.join('*.'+e for e in FORMATS)+')')
        self.add_files(paths)

    def dragEnterEvent(self,event):
        urls=event.mimeData().urls()
        if urls and all(u.isLocalFile() and Path(u.toLocalFile()).suffix.lower()[1:] in FORMATS for u in urls):
            event.acceptProposedAction()

    def dropEvent(self,event):
        self.dragEnterEvent(event)
        if event.isAccepted():
            self.guard(lambda:self.add_files([u.toLocalFile() for u in event.mimeData().urls()]))

    def append(self,label,source):
        self.items.append([source,DEFAULT])
        self.list.addItem(label)
        if self.list.currentRow()<0:
            self.list.setCurrentRow(0)
        self.invalidate()

    def add_files(self,paths):
        for path in paths:
            p=Path(path)
            image,count=load_file(p)
            del image
            stamp=(p.stat().st_size,p.stat().st_mtime_ns)
            for i in range(count):
                def source(p=p,i=i,stamp=stamp):
                    if stamp!=(p.stat().st_size,p.stat().st_mtime_ns):
                        raise ValueError(p.name)
                    return load_file(p,i)[0]
                self.append(p.name+(f' · {i+1}' if count>1 else ''),source)

    def paste(self):
        q=QApplication.clipboard().image()
        if q.isNull():
            raise ValueError(self.ui('Kein Bild in der Zwischenablage.'))
        bounds(q.width(),q.height())
        q=q.convertToFormat(QImage.Format.Format_RGBA8888)
        im=Image.frombytes('RGBA',(q.width(),q.height()),bytes(q.constBits()))
        self.append(self.ui('Zwischenablage'),im.copy)

    def pages(self,all_pages):
        session=self.owner.current
        for n in (range(len(session.doc)) if all_pages else [session.page]):
            def render(n=n):
                page=session.doc[n]
                bounds(int(page.rect.width*200/72)+2,int(page.rect.height*200/72)+2)
                pix=page.get_pixmap(dpi=200,alpha=False,colorspace=pdf.csRGB)
                return Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
            self.append(self.ui('Seite')+' '+str(n+1),render)

    def move(self,delta):
        n=self.list.currentRow()
        if n<0 or not 0<=n+delta<len(self.items):
            return
        self.list.blockSignals(True)
        self.items.insert(n+delta,self.items.pop(n))
        self.list.insertItem(n+delta,self.list.takeItem(n))
        self.list.setCurrentRow(n+delta)
        self.list.blockSignals(False)
        self.select(n+delta)

    def remove(self):
        n=self.list.currentRow()
        if n>=0:
            self.items.pop(n)
            self.list.blockSignals(True)
            self.list.takeItem(n)
            self.list.setCurrentRow(min(n,len(self.items)-1))
            self.list.blockSignals(False)
            self.select(self.list.currentRow())

    def reset(self):
        n=self.list.currentRow()
        if n>=0:
            self.items[n][1]=DEFAULT
            self.select(n)

    def select(self,n):
        self.loaded=None
        self.view.clear()
        self.invalidate()
        if n>=0:
            for spin,value in zip(self.controls,self.items[n][1]):
                spin.blockSignals(True)
                spin.setValue(value)
                spin.blockSignals(False)
            self.guard(lambda:self.preview(n))

    def preview(self,n):
        self.loaded=self.items[n][0]()
        self.loaded.thumbnail((1100,1100))
        self.update_edit()

    def update_edit(self):
        self.invalidate()
        n=self.list.currentRow()
        if n<0 or self.loaded is None:
            return
        steps=tuple(s.value() for s in self.controls)
        self.items[n][1]=steps
        try:
            im=edit(self.loaded,steps).convert('RGBA')
        except ValueError as e:
            self.view.setText(str(e))
            return
        q=QImage(im.tobytes(),im.width,im.height,im.width*4,QImage.Format.Format_RGBA8888).copy()
        self.view.setPixmap(QPixmap.fromImage(q).scaled(self.view.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))

    def export(self,save):
        n=self.list.currentRow()
        if n<0:
            raise ValueError(self.ui('Fotos hinzufügen'))
        ext=self.format.currentText().lower()
        selected=self.items if self.all.isChecked() else [self.items[n]]
        batch=ext!='pdf' and len(selected)>1
        lang=None
        if ext=='pdf' and self.ocr.isChecked():
            lang,ok=self.owner.ask_ocr_language()
            if not ok:
                return
        target=None
        if save:
            if batch:
                folder=QFileDialog.getExistingDirectory(self,self.windowTitle())
                if not folder:
                    return
                target=Path(folder)
            else:
                path,_=QFileDialog.getSaveFileName(self,self.windowTitle(),self.ui('Bild')+'.'+ext,ext.upper()+' (*.'+ext+')')
                if not path:
                    return
                target=Path(path if path.lower().endswith('.'+ext) else path+'.'+ext)
                if target.exists():
                    raise FileExistsError(self.ui('Bitte einen neuen Dateinamen wählen.'))
        quality=self.quality.value()
        def render():
            for source,steps in selected:
                yield edit(source(),steps)
        def recognize(page):
            self.recognize(page,lang,Path(__file__).parent/'tessdata')
        if ext=='pdf':
            if self.prepared is None or self.prepared[0]!=lang:
                self.prepared=(lang,make_pdf(render(),quality,recognize if lang else None))
            outputs=[self.prepared[1]]
        else:
            outputs=(encode(im,ext,quality) for im in render())
        total=0
        created=[]
        if batch and save:
            target=Path(tempfile.mkdtemp(prefix='PDF-Digital-',dir=target))
        try:
            for i,data in enumerate(outputs,1):
                total+=len(data)
                if save:
                    dest=target/f'{i:04d}.{ext}' if batch else target
                    write_new(dest,data)
                    created.append(dest)
        except Exception:
            if batch and save:
                for file in created:
                    file.unlink(missing_ok=True)
                target.rmdir()
            raise
        self.status.setText(f'{total} B'+(' · '+str(target) if save else ''))
        return total
