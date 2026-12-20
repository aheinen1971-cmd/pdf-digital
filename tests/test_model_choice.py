import hashlib,os,sys,time,shutil,json
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import local_ai as ai
import pdf_werkbank as m
from PySide6.QtWidgets import QDialog,QComboBox,QPlainTextEdit,QPushButton,QMessageBox
from PySide6.QtCore import QSettings
app=m.QApplication.instance() or m.QApplication([])
with TemporaryDirectory() as tmp:
    folder=Path(tmp)
    small=folder/ai.MODEL_NAME
    large=folder/ai.LARGE_NAME
    for target,key in [(small,'PDF_AI_TEST_MODEL'),(large,'PDF_AI_LARGE_TEST_MODEL')]:
        shutil.copyfile(os.environ[key],target)
        with target.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==ai.model_spec(target)[1]
    pdf=folder/'test.pdf'
    with m.pdf.open() as doc:
        doc.new_page().insert_text((50,50),'Bitte prüfen Sie die Rechnung..')
        doc.save(pdf)
    original=pdf.read_bytes()
    for lang in m.UI_LANGUAGES:
        q=QSettings(str(folder/(lang+'.ini')),QSettings.IniFormat)
        q.setValue('view/language',lang)
        with patch.object(m,'QSettings',return_value=q):
            w=m.Window()
        w.open_path(str(pdf))
        def drive(d):
            box=d.findChild(QComboBox,'textModel')
            fetch=d.findChild(QPushButton,'getTextModel')
            assert box.currentIndex()==0 and fetch.isHidden()
            assert fetch.text() and (lang=='de' or fetch.text()!='Modell herunterladen')
            box.setCurrentIndex(1)
            assert q.value('ai/model')==ai.LARGE_NAME and fetch.isHidden()
            if lang=='de':
                go=next(b for b in d.findChildren(QPushButton) if b.text()==w.ui('Vorschlag erstellen'))
                for i in [1,0]:
                    box.setCurrentIndex(i)
                    go.click()
                    limit=time.monotonic()+120
                    while not go.isEnabled():
                        app.processEvents()
                        assert time.monotonic()<limit
                        time.sleep(.01)
                    result=d.findChildren(QPlainTextEdit)[1].toPlainText()
                    assert result=='Bitte prüfen Sie die Rechnung.',repr(result)
                    print('real local model passed',i,flush=True)
                box.setCurrentIndex(1)
            return 0
        def reopen(d):
            box=d.findChild(QComboBox,'textModel')
            assert box.currentIndex()==1
            box.setCurrentIndex(0)
            assert q.value('ai/model')==small.name
            return 0
        def missing(d):
            box=d.findChild(QComboBox,'textModel')
            box.setCurrentIndex(1)
            button=d.findChild(QPushButton,'getTextModel')
            assert not button.isHidden()
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):
                button.click()
            assert q.value('ai/model')==small.name
            return 0
        with patch.object(ai.ModelDownload,'start',side_effect=AssertionError),patch.object(m,'model_path',return_value=small):
            for fn in [drive,reopen]:
                with patch.object(QDialog,'exec',fn): w.ai_text()
            with patch.object(m,'model_path',return_value=folder/'missing'/small.name),patch.object(QDialog,'exec',missing):w.ai_text()
        assert pdf.read_bytes()==original and not w.current.changed
        w.close_tab(0)
        w.close()
        w.deleteLater()
        app.processEvents()
        print('PASS',lang,flush=True)
