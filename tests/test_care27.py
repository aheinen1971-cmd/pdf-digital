"""Offline regression checks for the pre-send assistant and session recovery."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
from PySide6.QtWidgets import QPushButton, QDialog, QMessageBox, QCheckBox, QLabel
from PySide6.QtCore import QSettings
from document_assistant import InvoiceReview, hidden_data, explicit_date
import pdf_werkbank as m
app=m.QApplication.instance() or m.QApplication([])
translations=json.loads(Path("ui_languages.json").read_bytes())
assert explicit_date("01/02/2026") is None
assert explicit_date("2026-02-29") is None
assert explicit_date("2026-12-29 and 2027-01-03") is None
assert explicit_date("2026-12-29")==explicit_date("29.12.2026")
with TemporaryDirectory() as tmp:
    base=Path(tmp)
    src=base/'private.pdf'
    with m.pdf.open() as doc:
        doc.new_page().insert_text((36,60),"Neutral example")
        doc.set_metadata({"author":"Private label"})
        doc.embfile_add("example.txt",b"Example")
        doc.save(src)
    original=src.read_bytes()
    for lang in m.UI_LANGUAGES:
        q=QSettings(str(base/(lang+'.ini')),QSettings.IniFormat)
        q.setValue("view/language",lang)
        with patch.object(m,'QSettings',return_value=q):
            w=m.Window()
        ui=w.ui
        assert w.ui_language==lang
        for key in ["Fälligkeit vor Rechnungsdatum","Rettungskopie gesichert","Rettungskopie jetzt sichern","Versteckte Daten prüfen"]:
            assert lang=="de" or ui(key)==translations[lang][key]!=key
        label="Rechnung" if lang=="de" else ui("KI · Rechnung")
        for date,expected in [("2026-10-28",True),("2026-11-29",False),("2026-10-29",False),("10/11/2026",False)]:
            check=InvoiceReview()
            check.add(label+"\n"+ui("Rechnungsnummer")+": RX-42\n"+ui("Rechnungsdatum")+": 2026-10-29\n"+ui("Gesamtbetrag")+": 12,00 EUR",1)
            check.add(ui("Fällig am")+": "+date,2)
            assert check.findings(ui)==([(n,ui("Fälligkeit vor Rechnungsdatum")) for n in (1,2)] if expected else []),(lang,check.findings(ui),check.dates)
        w.start_recovery(base/lang)
        session=w.open_path(str(src))
        target=base/(lang+'.pdf')
        def choose(dialog):
            assert any(ui("Versteckte Daten prüfen") in x.text() for x in dialog.findChildren(QLabel))
            options=dialog.findChildren(QCheckBox)
            assert len(options)==2 and not any(x.isChecked() for x in options)
            for x in options:x.setChecked(True)
            return QDialog.DialogCode.Accepted
        with patch.object(QDialog,"exec",choose),patch.object(QMessageBox,"exec",return_value=0),patch.object(w,"output_path",return_value=target),patch.object(w,"error",side_effect=AssertionError):
            w.dispatch_check(automatic=True)
        with m.pdf.open(target) as copy:
            assert hidden_data(copy)==(0,0) and "Neutral" in copy[0].get_text()
        assert hidden_data(session.doc)==(1,1)
        session.doc[0].insert_text((36,100),"Recovery marker")
        w.changed()
        session.doc[0].insert_text((36,130),"Latest edit")
        session.recovery_dirty=True
        def rescue(dialog):
            b=dialog.findChild(QPushButton,"assistantRecovery")
            assert b.isEnabled() and b.text()==ui("Rettungskopie jetzt sichern")
            b.click()
            assert b.text()==ui("Rettungskopie gesichert")
            return QDialog.DialogCode.Rejected
        with patch.object(QDialog,"exec",rescue):
            w.document_assistant()
        snapshot=w.recovery.records(w.recovery.folder)[0]["snapshot"]
        with m.pdf.open(w.recovery.folder/snapshot) as saved:assert "Latest edit" in saved[0].get_text()
        session.changed=False
        w.close()
        if not session.doc.is_closed:session.doc.close()
        assert src.read_bytes()==original
        print("PASS",lang,flush=True)
