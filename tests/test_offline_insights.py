"""Run with the verified local model and an isolated Qt settings directory."""
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QPushButton, QListWidget, QPlainTextEdit
import pdf_werkbank as m
import local_ai as ai

app = QApplication.instance() or QApplication([])
model = Path(os.environ["PDF_AI_TEST_MODEL"])
with model.open("rb") as f:
    assert hashlib.file_digest(f, "sha256").hexdigest() == ai.MODEL_SHA256
m.model_path = lambda: model
sys._MEIPASS = os.environ["PDF_AI_RUNTIME"]
words = json.loads(Path(m.__file__).with_name("ui_languages.json").read_bytes())
assert ai.correction_changes("1.234,56 EUR", "1.234,65 EUR") is None
assert ai.correction_changes("a@example.org", "b@example.org") is None
assert ai.correction_changes("https://example.org", "https://example.com") is None
assert ai.document_type("Invoice\nContract", words) is None
assert ai.document_type("A story about a contract", words) is None
assert ai.dated_name("31.02.2026\n01.03.2026", "Test") == "2026-03-01 – Test.pdf"

def wait(check, timeout=90):
    end = time.monotonic() + timeout
    while not check():
        app.processEvents()
        assert time.monotonic() < end, "Timeout"
        time.sleep(.01)

with TemporaryDirectory() as tmp:
    path=Path(tmp)/"test.pdf"
    with m.pdf.open() as doc:
        doc.new_page().insert_text((50,50),"Wir hat einen Termin am 12. Mai.")
        doc.new_page().insert_text((50,50),"Rechnung 2026-12-19\nDie Zahlung ist bis zum 29. Dezember faellig.")
        doc.new_page()
        doc.new_page().insert_text((50,50),"Kontakt: test@example.org")
        doc.save(path)
    with m.pdf.open() as big:
        scan = ai.Summary()
        for i in range(500):
            page = big.new_page()
            if i in (0, 249, 499):
                page.insert_text((50,50), ["Monatliche Kosten betragen 100 Euro.", "Auslieferung erfolgt im Januar.", "Zahlungsziel bis Dezember."][i//200])
            scan.add(i+1, page.get_text())
        assert scan.empty == 497 and [n for n,_ in scan.select()] == [1,250,500]
    original=path.read_bytes()
    for lang in m.UI_LANGUAGES:
        q=QSettings(str(Path(tmp)/(lang+".ini")),QSettings.IniFormat)
        q.setValue("view/language",lang)
        with patch.object(m,"QSettings",return_value=q):
            w=m.Window()
        assert w.ui_language==lang
        def label(k):
            return k if lang=="de" else words[lang]["KI · "+k]
        for kind in ("Rechnung","Vertrag","Brief"):
            assert ai.document_type(label(kind)+" 2026", words)==kind,(lang,kind)
        translated = ai.Summary()
        translated.add(1, label("Dokumentart und Dateiname") + " " + label("Textkorrektur"))
        assert translated.select()[0][0] == 1
        w.open_path(str(path))
        def drive(d):
            mode=d.findChild(QComboBox,"offlineMode")
            button=next(b for b in d.findChildren(QPushButton) if b.text()==w.ui("Vorschlag erstellen"))
            source,result=d.findChildren(QPlainTextEdit)
            details=d.findChild(QListWidget)
            assert mode.count()==9 and mode.itemText(0)==label("Textkorrektur")
            button.click()
            wait(button.isEnabled)
            assert "Wir haben" in result.toPlainText() and "12. Mai" in result.toPlainText(), (lang,result.toPlainText())
            assert details.count()>0
            mode.setCurrentIndex(2)
            button.click()
            assert result.toPlainText()=="2026-12-19 – "+label("Rechnung")+".pdf",result.toPlainText()
            mode.setCurrentIndex(3)
            button.click()
            wait(button.isEnabled)
            assert details.count()==3 and "Zahlung" in result.toPlainText(), (details.count(),result.toPlainText())
            details.setCurrentRow(1)
            assert "Zahlung" in source.toPlainText()
            query=d.findChild(m.QLineEdit,"offlineQuery")
            for index, phrase, needle in [(4,"Wann muss ich bezahlen?", "29. Dezember"),
                                          (5,"überweisen", "Zahlung"),
                                          (6,"","test@example.org"),(7,"","29. Dezember")]:
                mode.setCurrentIndex(index)
                if phrase:
                    query.setText(phrase)
                button.click()
                wait(button.isEnabled)
                assert needle in result.toPlainText(), (lang,index,result.toPlainText())
                assert needle in source.toPlainText(), (lang,index,source.toPlainText())
            mode.setCurrentIndex(8)
            button.click()
            wait(button.isEnabled)
            assert "12" in result.toPlainText(), (lang,result.toPlainText())
            mode.setCurrentIndex(0)
            assert "Wir hat" in source.toPlainText()
            assert not result.toPlainText()
            return 0
        with patch.object(QDialog,"exec",drive),patch.object(ai.ModelDownload,"start",side_effect=AssertionError):
            w.ai_text()
        def missing(d):
            mode=d.findChild(QComboBox,"offlineMode")
            button=next(b for b in d.findChildren(QPushButton) if b.text()==w.ui("Vorschlag erstellen"))
            button.click()
            assert any(x.text()==label("Lokales Modell fehlt") for x in d.findChildren(m.QLabel))
            mode.setCurrentIndex(3)
            button.click()
            wait(button.isEnabled)
            assert "Zahlung" in d.findChildren(QPlainTextEdit)[1].toPlainText()
            return 0
        with patch.object(QDialog,"exec",missing),patch.object(m,"model_path",return_value=Path(tmp)/"absent.gguf"),patch.object(ai.ModelDownload,"start") as network:
            w.ai_text()
            network.assert_not_called()
        assert not w.current.changed and path.read_bytes()==original
        w.close_tab(0)
        w.close()
        w.deleteLater()
        app.processEvents()
        print("PASS",lang,flush=True)
