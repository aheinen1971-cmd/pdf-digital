# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import os,subprocess,json,time
from PySide6.QtWidgets import QDialog,QLineEdit,QPlainTextEdit,QPushButton,QComboBox
import pdf_werkbank as m
import assistant_actions as a
app=m.QApplication.instance() or m.QApplication([])
def click(d,title):
    next(b for b in d.findChildren(QPushButton) if b.text()==title).click()
with TemporaryDirectory() as tmp:
    root=Path(tmp)
    path=root/"original.pdf"
    with m.pdf.open() as doc:
        page=doc.new_page()
        page.insert_text((50,55),"Die Schule schickt die Unterlagen per Post.")
        doc.new_page().insert_text((50,55),"The school sends the documents by mail.")
        doc.save(path)
    original=path.read_bytes()
    w=m.Window()
    w.open_path(str(path))
    def drive(d):
        if d.windowTitle()==w.ui("Vorschau"):
            click(d,w.ui("Als neue PDF speichern"))
        elif d.windowTitle()==w.ui("PDF-Brief"):
            sender,recipient,body=d.findChildren(QPlainTextEdit)
            sender.setPlainText("Alpha")
            recipient.setPlainText("Beta")
            d.findChild(QLineEdit).setText("Gamma")
            click(d,w.ui("Vorschau"))
        elif d.windowTitle()==w.ui("Dokument übersetzen"):
            combo=d.findChild(QComboBox)
            assert combo.count()==20
            combo.setCurrentIndex(combo.findData("fr"))
            click(d,w.ui("Dokument übersetzen"))
            end=time.monotonic()+180
            while not d.result():
                app.processEvents()
                time.sleep(.02)
                assert time.monotonic()<end
        else:
            raise AssertionError(d.windowTitle())
        return d.result()
    draft=QPlainTextEdit()
    draft.setPlainText("Vielen Dank.")
    with patch.object(QDialog,"exec",drive),patch.object(m.QFileDialog,"getSaveFileName",return_value=(str(root/"brief.pdf"),"")):
        a.letter(w,w,draft)
    with m.pdf.open(root/"brief.pdf") as doc:
        text=doc[0].get_text()
        assert all(x in text for x in ["Alpha","Beta","Gamma","Vielen Dank."]),text
    if os.environ.get("PDF_AI_TEST_MODEL"):
        with patch.object(QDialog,"exec",drive),patch.object(m.QFileDialog,"getSaveFileName",return_value=(str(root/"fr.pdf"),"")),patch.object(a,"model_path",return_value=Path(os.environ["PDF_AI_TEST_MODEL"])):
            a.translate(w,w)
        with m.pdf.open(root/"fr.pdf") as doc:
            assert len(doc)==2
            for page in doc:
                text=page.get_text().lower()
                print(text,flush=True)
                assert "école" in text and "document" in text
    assert path.read_bytes()==original
    w.close_tab(0)
    w.close()
    print("PASS")
