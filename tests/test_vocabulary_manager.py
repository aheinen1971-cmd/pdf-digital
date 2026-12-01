"""Real Qt controls, isolated local files/settings, no personal documents."""
import json
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pymupdf as pdf
from PySide6.QtCore import QSettings,QTimer
from PySide6.QtWidgets import (QApplication,QDialog,QInputDialog,QMessageBox,QLineEdit,QComboBox,
    QListWidget,QPushButton,QFileDialog,QTableWidget,QPlainTextEdit)
import pdf_werkbank as m
import ocr_review_state as v
import ocr_confidence as c
import read_aloud

app=QApplication.instance() or QApplication([])
native_dialog_exec=QDialog.exec
out=Path(__file__).parent/'vocabulary-manager-results';out.mkdir(exist_ok=True)
def button(dialog,window,key):
    return next(b for b in dialog.findChildren(QPushButton) if b.text()==window.ui(key))

with TemporaryDirectory() as folder:
    folder=Path(folder)
    for code in m.UI_LANGUAGES:
        settings=QSettings(str(folder/(code+'.ini')),QSettings.Format.IniFormat)
        settings.setValue('view/language',code)
        with patch.object(m,'QSettings',return_value=settings):window=m.Window()
        with patch.object(v,'settings',return_value=settings):
            v.save_vocabulary({'eng':['Allessa','Alpha'],'deu':['Begriff']})
            backup=folder/(code+'.json')
            v.export_vocabulary(backup,{'eng':['Allessa','New name'],'jpn':['日本語']})
            assert v.import_vocabulary(backup)['jpn']==['日本語']
            exported=folder/(code+'-export.json')
            mode={'accept':False}
            def preview(d):
                assert d.layoutDirection()==window.layoutDirection()
                text=d.findChild(QPlainTextEdit);assert text and 'New name' in text.toPlainText()
                assert 'New name' not in v.load_vocabulary()['eng']
                return QDialog.DialogCode.Accepted if mode['accept'] else QDialog.DialogCode.Rejected
            def inspect(d):
                if d.findChild(QPlainTextEdit):return preview(d)
                assert d.windowTitle()==window.ui('Wörterbuch verwalten')
                assert d.layoutDirection()==window.layoutDirection()
                words=d.findChild(QListWidget,'dictionaryWords');search=d.findChild(QLineEdit,'dictionarySearch')
                languages=d.findChild(QComboBox,'dictionaryLanguage')
                assert words.count()==2 and not button(d,window,'Bearbeiten').isEnabled()
                search.setText('all');assert words.count()==1;words.setCurrentRow(0)
                def edit(prompt):
                    assert prompt.textValue()=='Allessa';prompt.setTextValue('Allessa corrected');return QDialog.DialogCode.Accepted
                with patch.object(QInputDialog,'exec',edit):button(d,window,'Bearbeiten').click()
                assert v.load_vocabulary()['eng']==['Allessa corrected','Alpha']
                button(d,window,'Rückgängig').click();assert v.load_vocabulary()['eng']==['Allessa','Alpha']
                words.setCurrentRow(0)
                with patch.object(QInputDialog,'exec',edit):button(d,window,'Bearbeiten').click()
                words.setCurrentRow(0)
                original_message_exec=native_dialog_exec
                def cancel_delete(prompt):
                    assert prompt.defaultButton().text()==window.ui('Nein')
                    QTimer.singleShot(0,lambda:prompt.defaultButton().click())
                    return original_message_exec(prompt)
                with patch.object(QMessageBox,'exec',cancel_delete):button(d,window,'Löschen').click()
                assert 'Allessa corrected' in v.load_vocabulary()['eng']
                def delete(prompt):
                    QTimer.singleShot(0,lambda:next(b for b in prompt.buttons() if b.text()==window.ui('Ja')).click())
                    return original_message_exec(prompt)
                with patch.object(QMessageBox,'exec',delete):button(d,window,'Löschen').click()
                assert v.load_vocabulary()['eng']==['Alpha']
                button(d,window,'Rückgängig').click();assert 'Allessa corrected' in v.load_vocabulary()['eng']
                words.setCurrentRow(0)
                with patch.object(QMessageBox,'exec',delete):button(d,window,'Löschen').click()
                search.clear();languages.setCurrentIndex(languages.findData('deu'));assert words.item(0).text()=='Begriff'
                with patch.object(QFileDialog,'getSaveFileName',return_value=(str(exported),'JSON')):button(d,window,'Wörterbuch exportieren').click()
                assert v.import_vocabulary(exported)==v.load_vocabulary()
                with patch.object(QFileDialog,'getOpenFileName',return_value=(str(backup),'JSON')):
                    button(d,window,'Wörterbuch importieren').click()
                    assert 'New name' not in v.load_vocabulary()['eng']
                    mode['accept']=True;button(d,window,'Wörterbuch importieren').click()
                assert v.load_vocabulary()['eng']==['Allessa','Alpha','New name']
                assert v.load_vocabulary()['deu']==['Begriff']
                assert languages.findData('jpn')>=0
                button(d,window,'Rückgängig').click();assert v.load_vocabulary()=={'eng':['Alpha'],'deu':['Begriff']}
                with patch.object(QFileDialog,'getOpenFileName',return_value=(str(backup),'JSON')):button(d,window,'Wörterbuch importieren').click()
                # Cancelled file chooser and failed import preserve all entries.
                before=v.load_vocabulary()
                with patch.object(QFileDialog,'getOpenFileName',return_value=('','')):button(d,window,'Wörterbuch importieren').click()
                assert v.load_vocabulary()==before
                changed=dict(before);changed['fra']=['external change'];v.save_vocabulary(changed)
                errors=[]
                with patch.object(window,'error',side_effect=errors.append):button(d,window,'Rückgängig').click()
                assert errors and v.load_vocabulary()==changed
                v.save_vocabulary(before)
                d.show();app.processEvents()
                if code in ('de','ar','ja'):assert d.grab().save(str(out/(code+'.png')))
                return QDialog.DialogCode.Rejected
            with patch.object(QDialog,'exec',inspect):v.show_vocabulary(window,'eng')
            assert v.merge_vocabulary(v.load_vocabulary(),v.import_vocabulary(backup))[1:]==(0,3)
            assert QSettings(str(folder/(code+'.ini')),QSettings.Format.IniFormat).value(v.WORDS_KEY)==settings.value(v.WORDS_KEY)
            snapshot=settings.value(v.WORDS_KEY)
            for raw in ('{}','{"format":"pdf-digital-vocabulary","version":true,"languages":{}}',
                        '{"format":"pdf-digital-vocabulary","version":1,"languages":{"eng":["x"],"eng":["y"]}}',
                        json.dumps(dict(format='pdf-digital-vocabulary',version=1,languages={'unknown':['x']})),
                        json.dumps(dict(format='pdf-digital-vocabulary',version=1,languages={'eng':['x\x00y']})),
                        'x'*2000001):
                bad=folder/'bad.json';bad.write_text(raw,encoding='utf8')
                try:v.import_vocabulary(bad)
                except (ValueError,UnicodeError):pass
                else:raise AssertionError('Invalid import accepted')
                assert settings.value(v.WORDS_KEY)==snapshot
            assert v.vocabulary_rows({'eng+deu':['Cafe\u0301','Café']})=={'deu+eng':['Café']}
            try:v.merge_vocabulary({'eng':[str(i) for i in range(10000)]},{'eng':['extra']})
            except ValueError:pass
            else:raise AssertionError('Limit ignored')
            with pdf.open() as doc:
                page=doc.new_page();page.insert_text((30,50),'one two');original=doc.tobytes(no_new_id=True)
                words=[dict(text=t,score=s,box=[20+i*50,30,60+i*50,60],line=line) for i,(t,s,line) in enumerate([
                    ('one',20,[1,1,1]),('two',99,[1,1,1]),('other column',20,[2,1,1]),('next row',20,[1,1,2])])]
                assert c.recognized_line(words,0)=='one two'
                legacy=[{k:w[k] for k in ('text','score','box')} for w in words]
                assert v.word_key(words,'eng')==hashlib.sha256(json.dumps(['eng',legacy],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                assert c.recognized_line(words,2)=='other column'
                assert c.recognized_line([dict(text='legacy')],0)==''
                def review(d):
                    b=d.findChild(QPushButton,'readReviewLine');assert b.text()==window.ui('Zeile vorlesen') and b.isEnabled()
                    with patch.object(read_aloud,'show_reader') as reader:
                        b.click();reader.assert_called_once_with(d,'one two') # includes high-confidence context
                    return QDialog.DialogCode.Rejected
                with patch.object(c,'recognize',return_value=(words,page.get_pixmap())),patch.object(QDialog,'exec',review):c.show_review(window,page,'eng',Path('tessdata'))
                assert doc.tobytes(no_new_id=True)==original
            class FailedStorage:
                Status=QSettings.Status
                def value(self,*args):return settings.value(*args)
                def setValue(self,*args):settings.setValue(*args)
                def sync(self):settings.sync()
                def status(self):return self.Status.AccessError
            before=settings.value(v.WORDS_KEY)
            with patch.object(v,'settings',return_value=FailedStorage()):
                try:v.save_vocabulary({'eng':['not committed']})
                except OSError:pass
                else:raise AssertionError('Write failure ignored')
            assert settings.value(v.WORDS_KEY)==before
        window.close();window.deleteLater();app.processEvents()
print('PASS: all20 UI/RTL; search/edit/delete/cancel; atomic backup and preview import; duplicates/language isolation/Unicode/invalid and large input; persistent settings; native line identity and selected-line reader; PDF unchanged')
