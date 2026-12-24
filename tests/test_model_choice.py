from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import hashlib, os, time
from PySide6.QtWidgets import QDialog,QComboBox,QLabel,QPushButton,QPlainTextEdit,QMessageBox
from PySide6.QtCore import QSettings
import local_ai as ai
import pdf_werkbank as m
app=m.QApplication.instance() or m.QApplication([])
model=Path(os.environ["PDF_AI_TEST_MODEL"])
assert model.name==ai.MODEL_NAME and ai.model_ready(model)
with model.open("rb") as f:
    assert hashlib.file_digest(f,"sha256").hexdigest()==ai.MODEL_SHA256
with TemporaryDirectory() as tmp:
    path=Path(tmp)/"Test.pdf"
    with m.pdf.open() as doc:
        doc.new_page().insert_text((50,50),"Bitte prüfen Sie die Rechnung..")
        doc.save(path)
    original=path.read_bytes()
    for lang in m.UI_LANGUAGES:
        q=QSettings(str(Path(tmp)/(lang+".ini")),QSettings.IniFormat)
        q.setValue("view/language",lang)
        q.setValue("ai/model","old.gguf")
        with patch.object(m,"QSettings",return_value=q):
            w=m.Window()
            w.open_path(str(path))
            def check(d):
                assert d.findChild(QComboBox,"textModel") is None
                assert "Qwen3.8-27B" in d.findChild(QLabel,"textModel").text()
                button=d.findChild(QPushButton,"getTextModel")
                assert button.isHidden()
                assert d.findChild(ai.LocalTextEngine).model==model
                if lang in ("de","he"):
                    go=next(b for b in d.findChildren(QPushButton) if b.text()==w.ui("Vorschlag erstellen"))
                    go.click()
                    limit=time.monotonic()+180
                    while not go.isEnabled():
                        app.processEvents()
                        assert time.monotonic()<limit
                        time.sleep(.02)
                    result=d.findChildren(QPlainTextEdit)[1].toPlainText()
                    assert result=="Bitte prüfen Sie die Rechnung.",repr(result)
                    print("offline correction",lang,result,flush=True)
                return 0
            def missing(d):
                button=d.findChild(QPushButton,"getTextModel")
                assert not button.isHidden() and button.text()
                assert lang=="de" or button.text()!="Modell herunterladen"
                with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.No):
                    button.click()
                return 0
            with patch.object(ai.ModelDownload,"start",side_effect=AssertionError):
                for candidate,callback in [(model,check),(Path(tmp)/model.name,missing)]:
                    with patch.object(m,"model_path",return_value=candidate),patch.object(QDialog,"exec",callback):
                        w.ai_text()
            assert q.value("ai/model")=="old.gguf"
            assert path.read_bytes()==original and not w.current.changed
            w.close_tab(0)
            w.close()
            w.deleteLater()
            app.processEvents()
            print("PASS",lang,flush=True)

    # Flush thumbnail work and deferred Qt deletes before Windows removes Test.pdf.
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    import gc
    assert QThreadPool.globalInstance().waitForDone(10000)
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    assert app._shared_ai.runner.running()
    moved = path.with_suffix(".moved")
    path.rename(moved)
    moved.rename(path)
    app._shared_ai.close()
    assert path.read_bytes() == original
