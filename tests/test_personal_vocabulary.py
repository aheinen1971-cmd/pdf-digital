"""Isolated offline vocabulary and OCR-reader integration in all 20 interfaces."""
import json
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pymupdf as pdf
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication,QDialog,QCheckBox,QTableWidget,QPushButton,QLabel
import pdf_werkbank as m
import ocr_confidence as c
import ocr_review_state as state
import read_aloud

app=QApplication.instance() or QApplication([])
out=Path(__file__).parent/'vocabulary-results';out.mkdir(exist_ok=True)
with TemporaryDirectory() as folder, pdf.open() as doc:
    page=doc.new_page();page.insert_text((30,50),'Allessa Allessa allessa')
    before=doc.tobytes(no_new_id=True)
    pix=page.get_pixmap()
    words=[dict(text=t,score=20,box=[20,30+i*50,130,60+i*50]) for i,t in enumerate(('Allessa','Allessa','allessa'))]
    for code in m.UI_LANGUAGES:
        settings=QSettings(str(Path(folder)/(code+'.ini')),QSettings.Format.IniFormat)
        settings.setValue('view/language',code)
        with patch.object(m,'QSettings',return_value=settings):window=m.Window()
        def inspect(dialog):
            table=dialog.findChild(QTableWidget)
            known=dialog.findChild(QCheckBox,'personalWord')
            hide=dialog.findChild(QCheckBox,'hidePersonalWords')
            speak=dialog.findChild(QPushButton,'readReviewWord')
            count=dialog.findChild(QLabel,'reviewCount')
            assert known.text()==window.ui('Wort lokal merken')
            assert hide.text()==window.ui('Gemerkte Wörter ausblenden')
            assert table.rowCount()==3 and not known.isChecked() and speak.isEnabled()
            with patch.object(read_aloud,'show_reader') as reader:
                speak.click();reader.assert_called_once_with(dialog,'Allessa')
            known.click()
            assert state.personal_words('eng')=={'Allessa'}
            assert state.personal_words('deu')==set()
            assert count.text()==window.ui('{0} von {1} geprüft').format(0,3)
            table.setCurrentCell(1,0);assert known.isChecked()
            hide.click();assert table.rowCount()==1 and table.item(0,0).text()=='allessa'
            assert count.text()==window.ui('{0} von {1} geprüft').format(0,1)
            assert not known.isChecked() # preserve case, no accidental approval
            known.click();assert table.rowCount()==0 and not speak.isEnabled()
            hide.click();assert table.rowCount()==3
            known.click();assert state.personal_words('eng')=={'allessa'}
            errors=[]
            with patch.object(state,'settings',side_effect=OSError('no access')),patch.object(window,'error',side_effect=errors.append):
                known.click()
            assert errors and not known.isChecked()
            dialog.resize(1100,850);dialog.show();app.processEvents()
            if code in ('de','ar','ja'):assert dialog.grab().save(str(out/(code+'.png')))
            return QDialog.DialogCode.Rejected
        with patch.object(state,'settings',return_value=settings),patch.object(c,'recognize',return_value=(words,pix)),patch.object(socket,'create_connection',side_effect=AssertionError('Network forbidden')):
            with patch.object(QDialog,'exec',inspect):c.show_review(window,page,'eng',Path('tessdata'))
            # Reopen reads persisted choices, but never silently hides words.
            def reopened(dialog):
                table=dialog.findChild(QTableWidget);assert table.rowCount()==3
                table.setCurrentCell(2,0)
                assert dialog.findChild(QCheckBox,'personalWord').isChecked()
                assert not dialog.findChild(QCheckBox,'hidePersonalWords').isChecked()
                return QDialog.DialogCode.Rejected
            with patch.object(QDialog,'exec',reopened):c.show_review(window,page,'eng',Path('tessdata'))
            state.personal_words('eng+deu','Cafe\u0301',True)
            assert state.personal_words('deu+eng')=={'Café'}
            for bad in ('', 'x'*201, 'bad\x00word'):
                try:state.personal_words('eng',bad,True)
                except ValueError:pass
                else:raise AssertionError(bad)
            settings.setValue(state.WORDS_KEY,'{broken')
            def corrupt(dialog):
                assert not dialog.findChild(QCheckBox,'personalWord').isEnabled()
                assert dialog.findChild(QTableWidget).rowCount()==3
                return QDialog.DialogCode.Rejected
            with patch.object(QDialog,'exec',corrupt):c.show_review(window,page,'eng',Path('tessdata'))
            assert settings.value(state.WORDS_KEY)=='{broken' # don't destroy corrupt storage
        assert doc.tobytes(no_new_id=True)==before
        window.close();window.deleteLater();app.processEvents()
print('PASS: all20 UI/RTL, explicit local vocabulary, remove/reopen/language isolation/Unicode, no auto approval or PDF edits, failed/corrupt storage, selected-word reader, no network')
