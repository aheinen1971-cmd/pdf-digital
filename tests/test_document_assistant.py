from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import os, time
from PySide6.QtWidgets import QDialog,QTabWidget,QPushButton,QPlainTextEdit,QLineEdit,QListWidget
from PySide6.QtCore import QSettings
from document_assistant import Assistant, LANGUAGES, safe_name, explanation_ok
import pdf_werkbank as m
app=m.QApplication.instance() or m.QApplication([])
phrases="Bitte|Please|Veuillez|Firme|Graag|Firmare|Assine|Proszę|Prosím|Venligst|Vänligen|Vennligst|Maksa|Lütfen|Потрібно|Πρέπει|ください|주세요|يرجى|נא".split("|")
senders="Absender Sender Expéditeur Emisor Afzender Mittente Remetente Nadawca Odesílatel Afsender Avsändare Avsender Lähettäjä Gönderen Відправник Αποστολέας 差出人 발신자 المرسل שולח".split()
assert set(LANGUAGES)==set(m.UI_LANGUAGES)
for lang, act, sender in zip(LANGUAGES,phrases,senders,strict=True):
    scan=Assistant()
    scan.add(1,sender+": Rosa\n2026-12-20")
    scan.add(4,act+" 2027-01-05")
    assert scan.tasks==[(4,act+" 2027-01-05")],lang
    assert "Rosa" in scan.filename(str,"A.pdf"),lang
    assert not explanation_ok("123",lang)
for name in ("CON","..","nul.pdf","COM1.pdf",""):
    assert not safe_name(name)
assert safe_name("../A: B.pdf.pdf")=="A B.pdf"
scan=Assistant()
for i in range(1,602): scan.add(i,"Dieses Dokument enthält eine Beschreibung des Unterrichts.")
scan.add(602,"Bitte erst nach Bestätigung zahlen.")
assert scan.partial and scan.tasks[0][0]==602 and scan.excerpts()
assert not Assistant().excerpts()
with TemporaryDirectory() as tmp:
    path=Path(tmp)/"Test.pdf"
    with m.pdf.open() as doc:
        doc.new_page().insert_text((50,50),"Rechnung\nAbsender: Rosen GmbH\nDatum: 2026-12-20")
        doc.new_page().insert_text((50,50),"Bitte erst nach Bestätigung zahlen.")
        doc.save(path)
    original=path.read_bytes()
    for lang in LANGUAGES:
        q=QSettings(str(Path(tmp)/(lang+".ini")),QSettings.IniFormat)
        q.setValue("view/language",lang)
        with patch.object(m,"QSettings",return_value=q):
            w=m.Window()
            w.open_path(str(path))
            def drive(d):
                assert d.windowTitle()==w.ui("KI-Assistent")
                tabs=d.findChild(QTabWidget,"assistantTabs")
                assert tabs.count()==5
                name=d.findChild(QLineEdit,"assistantName")
                end=time.monotonic()+5
                while name.isReadOnly() and time.monotonic()<end:
                    app.processEvents()
                    time.sleep(.002)
                assert "Rosen GmbH" in name.text() and "2026" in name.text(),name.text()
                tasks=d.findChild(QListWidget,"assistantTasks")
                assert "erst nach" in tasks.item(0).text()
                if jump:
                    tabs.setCurrentIndex(1)
                    tasks.itemClicked.emit(tasks.item(0))
                else:
                    btn=d.findChild(QPushButton,"assistantExplain")
                    assert btn.isEnabled()
                    btn.click()
                    assert w.ui("Keine verlässliche Erklärung. Bitte Original prüfen.") in d.findChild(QPlainTextEdit,"assistantResult").toPlainText()
                    tabs.setCurrentIndex(2)
                    save=d.findChild(QPushButton,"assistantSave")
                    name.setText("../x")
                    assert not save.isEnabled()
                    name.setText("Rosa")
                    save.click()
                return d.result()
            with patch.object(m,"model_ready",return_value=True),patch.object(QDialog,"exec",drive),patch.object(w,"choose_pdf_target",return_value="") as choose,patch.object(w,"go_page") as go,patch.object(m.LocalTextEngine,"generate",lambda self,*a,**kw:self.finished.emit("?",False)):
                for jump in (False,True):w.document_assistant()
                assert choose.call_args.args[0].name=="Rosa.pdf"
                go.assert_called_once_with(1)
            target=Path(tmp)/(lang+".pdf")
            def missing(d):
                name=d.findChild(QLineEdit,"assistantName")
                end=time.monotonic()+5
                while name.isReadOnly() and time.monotonic()<end:
                    app.processEvents()
                    time.sleep(.002)
                assert not d.findChild(QPushButton,"assistantExplain").isEnabled()
                assert d.findChild(QPlainTextEdit,"assistantResult").toPlainText()
                name.setText(lang)
                d.findChild(QPushButton,"assistantSave").click()
                return d.result()
            with patch.object(m,"model_path",return_value=Path(tmp)/"missing.gguf"),patch.object(QDialog,"exec",missing),patch.object(w,"choose_pdf_target",return_value=str(target)):
                w.document_assistant()
            with m.pdf.open(target) as copy:
                assert len(copy)==2 and "Rosen GmbH" in copy[0].get_text()
            if lang=="de" and os.environ.get("PDF_AI_TEST_MODEL"):
                def real(d):
                    btn=d.findChild(QPushButton,"assistantExplain")
                    end=time.monotonic()+180
                    for phase in ("start","finish"):
                        while not btn.isEnabled() and time.monotonic()<end:
                            app.processEvents()
                            time.sleep(.01)
                        assert btn.isEnabled()
                        if phase=="start": btn.click()
                    answer=d.findChild(QPlainTextEdit,"assistantResult").toPlainText()
                    print(answer,flush=True)
                    assert "Bitte am Original prüfen." in answer
                    return 0
                with patch.object(m,"model_path",return_value=Path(os.environ["PDF_AI_TEST_MODEL"])),patch.object(QDialog,"exec",real):
                    w.document_assistant()
            if lang=="de":
                w.close_tab(0)
                for pages in (1,602):
                    large=Path(tmp)/f"scan{pages}.pdf"
                    with m.pdf.open() as doc:
                        for i in range(pages):
                            page=doc.new_page()
                            if pages>1:
                                page.insert_text((50,50),"Bitte erst nach Bestätigung zahlen." if i==601 else "Bericht über das vergangene Jahr.")
                        doc.save(large)
                    w.open_path(str(large))
                    def check_scan(d):
                        name=d.findChild(QLineEdit,"assistantName")
                        end=time.monotonic()+30
                        while name.isReadOnly() and time.monotonic()<end:
                            app.processEvents()
                            time.sleep(.002)
                        assert not name.isReadOnly()
                        if pages==1:
                            assert not d.findChild(QPushButton,"assistantExplain").isEnabled()
                            assert "OCR" in d.findChild(QPlainTextEdit,"assistantResult").toPlainText()
                        else:
                            tasks=d.findChild(QListWidget,"assistantTasks")
                            assert "602" in tasks.item(0).text() and "erst nach" in tasks.item(0).text()
                        return 0
                    with patch.object(QDialog,"exec",check_scan):
                        w.document_assistant()
                    w.close_tab(0)
                w.open_path(str(path))
            assert path.read_bytes()==original and not w.current.changed
            w.close_tab(0)
            w.close()
            w.deleteLater()
            app.processEvents()
            print("PASS",lang,flush=True)
