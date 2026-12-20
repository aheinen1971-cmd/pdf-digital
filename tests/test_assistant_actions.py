# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import datetime as dt
import json
import time
from decimal import Decimal
from PySide6.QtWidgets import (QDialog,QComboBox,QLineEdit,QPlainTextEdit,QPushButton,QListWidget,
                              QTableWidget,QMessageBox,QCheckBox,QLabel)
from PySide6.QtCore import QSettings,Qt
import pdf_werkbank as m
import assistant_actions as a
pdf=m.pdf
app=m.QApplication.instance() or m.QApplication([])
catalog=json.loads(Path(a.__file__).with_name("ui_languages.json").read_bytes())
matcher=a.invoice_matcher(catalog)
assert list(a.dates("2027-02-29 31.12.2027 2028年2月29日"))==[dt.date(2027,12,31),dt.date(2028,2,29)]
assert a.amount("€ 1.234,56")==("EUR",Decimal("1234.56"))
assert a.amount("-120.30 CHF")==("CHF",Decimal("-120.30"))
for invalid in ("1,234","42","12,300 EUR","10 USD EUR","$20","42 EUR + 11 EUR"):
    assert a.amount(invalid) is None
assert not a.invoice_amount("Gesamtbetrag: 111 EUR\nGesamtbetrag: 112 EUR",matcher)
with a.text_pdf("Test <b>safe</b>\n"*135) as doc:
    assert len(doc)>1 and "<b>safe</b>" in doc[0].get_text()
with pdf.open() as original:
    page=original.new_page(width=350,height=200)
    page.insert_text((30,45),"rosa@example.org")
    page.insert_text((30,75),"DE89 3704 0044 0532 0130 00")
    page.insert_text((30,105),"+49 123 4567890")
    original.set_metadata({"title":"rosa@example.org"})
    original.embfile_add("example.txt",b"rosa@example.org")
    for rotation in (0,90,180,270):
        page.set_rotation(rotation)
        boxes=[r for _,r,_ in a.private_areas(page,"x")]
        assert len(boxes)==3
        image=a.masked_page(page,boxes)
        with pdf.open() as copy:
            a.add_image(copy,page.rect,image)
            raw=copy.tobytes(garbage=4,deflate=True)
            assert b"rosa@example.org" not in raw
            with pdf.open(stream=raw,filetype="pdf") as out:
                assert not out[0].get_text() and not out.embfile_count() and not out[0].get_links()
                draw=out[0].get_pixmap()
                for box in boxes:
                    rect=box*page.rotation_matrix
                    assert draw.pixel(int((rect.x0+rect.x1)/2),int((rect.y0+rect.y1)/2))==(0,0,0)
    assert "rosa@" in page.get_text()
with pdf.open() as scan:
    p=scan.new_page(width=260,height=330)
    p.draw_rect(p.rect,color=None,fill=(.73,.73,.73))
    for j in range(10):
        p.insert_text((25,45+j*22),"The quick brown fox jumps",morph=(pdf.Point(25,45+j*22),pdf.Matrix(4)))
    pix=p.get_pixmap()
    with pdf.open() as doc:
        a.add_image(doc,p.rect,pix)
        angle=a.scan_quality(doc[0])[1]
        corrected=a.improve(doc[0])
        assert angle and max(corrected.samples)>245
        with pdf.open() as after:
            a.add_image(after,p.rect,corrected)
            assert abs(a.scan_quality(after[0])[1])<abs(angle),(angle,a.scan_quality(after[0])[1])

def click(d,text):
    next(b for b in d.findChildren(QPushButton) if b.text()==text).click()

with TemporaryDirectory() as tmp:
    root=Path(tmp)
    paths=[]
    for i,tot in enumerate(("15,30 EUR","5.20 EUR","8.00 USD","9,00")):
        path=root/f"{i}.pdf"
        with pdf.open() as doc:
            p=doc.new_page()
            p.insert_text((55,55),"Gesamtbetrag: "+tot+"\nTermin: 2027-04-04")
            doc.save(path)
        paths.append(str(path))
    original=Path(paths[0]).read_bytes()
    for lang in m.UI_LANGUAGES:
        q=QSettings(str(root/(lang+".ini")),QSettings.IniFormat)
        q.setValue("view/language",lang)
        with patch.object(m,"QSettings",return_value=q):
            w=m.Window()
            w.open_path(paths[0])
            ui=w.ui
            with a.text_pdf(ui("Rechnungsübersicht"),lang in ("ar","he")) as letter:
                assert letter[0].get_text().strip() and min(letter[0].get_pixmap().samples)<100
            with pdf.open() as translated:
                a.translated_page(translated,w.current.doc[0],[(pdf.Rect(15,35,520,120),ui("Rechnungsübersicht"))],lang in ("ar","he"))
                assert translated[0].get_text().strip()
            def reminders(d):
                source=d.findChild(QComboBox)
                assert source.count()==2
                source.setCurrentIndex(1)
                d.findChild(QLineEdit).setText("test")
                click(d,ui("Speichern"))
                click(d,ui("Speichern"))
                assert len(list(a.reminders(q)))==1
                assert not w.findChild(QPushButton,"dueReminders").isHidden()
                rows=d.findChild(QListWidget)
                rows.setCurrentRow(0)
                with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
                    click(d,ui("Entfernen"))
                assert not list(a.reminders(q))
                return 0
            with patch.object(QDialog,"exec",reminders):
                a.reminder_dialog(w,w,[(1,dt.date.today(),"test")])
            def invoices(d):
                table=d.findChild(QTableWidget)
                assert table.rowCount()==4
                for i in range(3):table.item(i,0).setCheckState(Qt.Checked)
                text=d.findChildren(QLabel)[-1].text()
                assert "20.50 EUR" in text and "8.00 USD" in text,text
                table.item(3,0).setCheckState(Qt.Checked)
                assert ui("Prüfung unvollständig") in d.findChildren(QLabel)[-1].text()
                return 0
            with patch.object(QDialog,"exec",invoices),patch.object(m.QFileDialog,"getOpenFileNames",return_value=(paths+[paths[0]],"")):
                a.invoices(w,w)
            def main(d):
                menu=d.findChild(QPushButton,"assistantActions")
                limit=time.monotonic()+5
                while not menu.isEnabled():
                    app.processEvents()
                    assert time.monotonic()<limit
                assert len(menu.menu().actions())==9
                assert any(b.text()==ui("PDF-Brief") for b in d.findChildren(QPushButton))
                return 0
            with patch.object(QDialog,"exec",main):w.document_assistant()
            assert Path(paths[0]).read_bytes()==original and not w.current.changed
            w.close_tab(0)
            w.close()
            w.deleteLater()
            app.processEvents()
            print("PASS", lang,flush=True)
