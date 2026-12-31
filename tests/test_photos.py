# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QSettings,Qt,QMimeData,QUrl,QPointF
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication,QFileDialog
from PIL import Image,ImageDraw,ImageFont
import photos as p
import pdf_werkbank as m
import pymupdf as pdf
import os

app=QApplication.instance() or QApplication([])
with TemporaryDirectory() as td:
    root=Path(td)
    im=Image.new('RGB',(480,300),'white')
    ImageDraw.Draw(im).rectangle((20,20,110,110),fill='red')
    for ext in p.FORMATS:
        file=root/('Test.'+ext)
        file.write_bytes(p.encode(im,ext))
        result,count=p.load_file(file)
        assert count==1 and result.size==im.size,ext
        assert result.getpixel((55,55))[0]>180,ext
    exif=Image.Exif()
    exif[274]=6
    exif[34853]={1:'N',2:(52,1,1)}
    jpeg=root/'rotated.jpg'
    im.save(jpeg,exif=exif)
    rotated,_=p.load_file(jpeg)
    assert rotated.size==(300,480) and not rotated.getexif()
    assert 34853 in Image.open(jpeg).getexif()
    for ext in p.FORMATS:
        copy=root/('clean.'+ext)
        copy.write_bytes(p.encode(rotated,ext))
        assert not p.load_file(copy)[0].getexif()
        if ext!='svg':
            with Image.open(copy) as saved:
                assert 34853 not in saved.getexif()
    im.save(root/'two.tif',save_all=True,append_images=[Image.new('RGB',im.size,'green')])
    assert p.load_file(root/'two.tif',1)[1]==2
    for bad in [b'<svg><image href="https://invalid.invalid/x"/></svg>',b'<svg><script/></svg>',b'<!DOCTYPE svg><svg/>']:
        try:p.svg(bad)
        except ValueError:pass
        else:raise AssertionError(bad)
    try:p.write_new(jpeg,b'wrong')
    except FileExistsError:pass
    else:raise AssertionError('overwrite')
    before=jpeg.read_bytes()
    letter=Image.new('RGB',(1300,600),'white')
    ImageDraw.Draw(letter).text((65,150),'DIGITAL 2027',font=ImageFont.truetype('arial.ttf',108),fill='black')
    letter.save(root/'ocr.png')
    for lang in m.UI_LANGUAGES:
        settings=QSettings(str(root/(lang+'.ini')),QSettings.Format.IniFormat)
        settings.setValue('view/language',lang)
        with patch.object(m,'QSettings',return_value=settings):
            w=m.Window()
            w.error=lambda e: (_ for _ in ()).throw(AssertionError(str(e)))
            d=p.Photos(w,m.recognize_page)
            d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            d.show()
            app.processEvents()
            assert d.windowTitle()==w.ui('Bilder & Fotos') and w.ui_language==lang
            assert d.isRightToLeft()==(lang in ('ar','he'))
            assert any(a.text().replace('&&','&')==d.windowTitle() for a in w.more_menu.actions())
            mime=QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(root/'two.tif'))])
            event=QDropEvent(QPointF(8,8),Qt.DropAction.CopyAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
            d.dropEvent(event)
            assert len(d.items)==2 and event.isAccepted()
            if os.environ.get('PHOTO_RENDER') and lang in ('de','ar'):
                d.grab().save(str(Path.cwd().parents[1]/(lang+'.png')))
            d.all.setChecked(False)
            for ext in p.FORMATS:
                d.format.setCurrentText(ext.upper())
                dest=root/(lang+'-out.'+ext)
                estimate=d.export(False)
                with patch.object(QFileDialog,'getSaveFileName',return_value=(str(dest),'')):
                    d.export(True)
                assert estimate==dest.stat().st_size and p.load_file(dest)[0].size==im.size,ext
            d.all.setChecked(True)
            d.format.setCurrentText('PDF')
            d.move(1)
            assert d.items[0][0]().getpixel((0,0))[1]==128
            for i,val in enumerate([2,110,120,5,5,5,5]):
                d.controls[i].setValue(val)
            assert d.view.pixmap() and not d.view.pixmap().isNull()
            d.reset()
            assert d.items[1][1]==p.DEFAULT
            with patch.object(QApplication,'clipboard') as cb:
                cb.return_value.image.return_value=p.QImage(str(root/'Test.png'))
                d.paste()
            assert len(d.items)==3
            d.remove()
            size=d.export(False)
            out=root/(lang+'.pdf')
            with patch.object(QFileDialog,'getSaveFileName',return_value=(str(out),'')):
                d.export(True)
            assert size==out.stat().st_size
            with pdf.open(out) as check:
                assert len(check)==2 and all(not page.get_text() for page in check)
                assert check[0].get_pixmap().pixel(1,1)[1]>100
            d.close()
            w.open_path(str(out))
            d=p.Photos(w,m.recognize_page)
            d.pages(True)
            assert len(d.items)==2
            d.format.setCurrentText('PNG')
            folder=root/lang
            folder.mkdir()
            with patch.object(QFileDialog,'getExistingDirectory',return_value=str(folder)):
                d.export(True)
            assert len(list(folder.rglob('*.png')))==2
            d.remove()
            d.remove()
            d.add_files([root/'ocr.png'])
            d.format.setCurrentText('PDF')
            d.ocr.setChecked(True)
            ocr=root/(lang+'-ocr.pdf')
            with patch.object(w,'ask_ocr_language',return_value=('eng',True)),patch.object(QFileDialog,'getSaveFileName',return_value=(str(ocr),'')):
                d.export(True)
            with pdf.open(ocr) as check:
                assert '2027' in check[0].get_text()
            d.close()
            while w.sessions:
                w.close_tab(0)
            w.deleteLater()
            app.processEvents()
            print('PASS',lang,flush=True)
    assert before==jpeg.read_bytes()
