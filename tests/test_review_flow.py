import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pymupdf as pdf
from PySide6 import QtCore
from PySide6.QtCore import QSettings,QObject,Signal,QByteArray
from PySide6.QtWidgets import QApplication,QDialog,QPushButton,QComboBox,QLabel,QTableWidget
import pdf_werkbank as m
import ocr_confidence as c
import ocr_review_state as store
import read_aloud as speech
app=QApplication.instance() or QApplication([])
Real=QtCore.QProcess
class Fake(QObject):
 readyReadStandardOutput=Signal();errorOccurred=Signal(int);finished=Signal(int,int)
 ProcessState=Real.ProcessState;ProcessChannelMode=Real.ProcessChannelMode
 available=[dict(name='English',culture='en-US'),dict(name='Deutsch',culture='de-DE')]
 def __init__(self,*args):super().__init__(*args);self.pending=[];self.running=False
 def setProcessChannelMode(self,*args):pass
 def state(self):return self.ProcessState.Running if self.running else self.ProcessState.NotRunning
 def reply(self,**v):self.pending.append(json.dumps(v).encode());self.readyReadStandardOutput.emit()
 def start(self,*args):self.running=True;self.reply(voices=self.available,state='Ready')
 def write(self,raw):
  d=json.loads(bytes(raw))
  if d['action']=='quit':self.running=False
  self.reply(state='Speaking' if d['action']=='start' else 'Ready');return len(raw)
 def canReadLine(self):return bool(self.pending)
 def readLine(self):return QByteArray(self.pending.pop(0))
 def closeWriteChannel(self):pass
 def waitForFinished(self,*args):return not self.running
 def kill(self):self.running=False
def button(d,w,key):return next(b for b in d.findChildren(QPushButton) if b.text()==w.ui(key))
out=Path(__file__).parent/'review-flow-results';out.mkdir(exist_ok=True)
with TemporaryDirectory() as folder,pdf.open() as doc:
 page=doc.new_page();page.insert_text((30,50),'one two three',render_mode=3)
 before=doc.tobytes(no_new_id=True)
 words=[dict(text=t,score=20,box=[20+50*i,30,60+50*i,60]) for i,t in enumerate(('one','two','three'))]
 for code in m.UI_LANGUAGES:
  settings=QSettings(str(Path(folder)/(code+'.ini')),QSettings.Format.IniFormat);settings.setValue('view/language',code)
  with patch.object(m,'QSettings',return_value=settings):window=m.Window()
  for language,wanted in [('deu','Deutsch'),('fra',None)]:
   window._ocr_language=language
   def inspect(d):
    voices=d.findChild(QComboBox);start=button(d,window,'Vorlesen')
    assert voices.currentData()==wanted
    assert start.isEnabled()==(wanted is not None)
    if wanted is None:
     assert d.findChild(QLabel,'voiceLanguageNotice').text()==window.ui('Keine passende installierte Stimme. Bitte eine Stimme auswählen.')
     voices.setCurrentIndex(0);assert start.isEnabled()
     assert not d.findChild(QLabel,'voiceLanguageNotice').text()
    d.show();app.processEvents()
    if code in ('de','ar','ja') and wanted is None:d.grab().save(str(out/(code+'.png')))
    return QDialog.DialogCode.Rejected
   with patch.object(QtCore,'QProcess',Fake),patch.object(QDialog,'exec',inspect):speech.show_reader(window,'neutral')
  saved=dict(doc=store.document_key(doc),page=0,words=store.word_key(words,'eng'),language='eng',scores=[20]*3,reviewed=[1],threshold=80,position=0)
  def review(d):
   assert d.findChild(QTableWidget).currentRow()==2
   return QDialog.DialogCode.Rejected
  with patch.object(c,'recognize',return_value=(words,page.get_pixmap())),patch.object(QDialog,'exec',review):c.show_review(window,page,'eng',Path('tessdata'),resume_record=saved,next_open=True)
  saved['reviewed']=[0,1,2]
  def complete(d):
   assert d.findChild(QTableWidget).currentRow()==-1
   assert not d.findChild(QPushButton,'readReviewWord').isEnabled()
   return QDialog.DialogCode.Rejected
  with patch.object(c,'recognize',return_value=(words,page.get_pixmap())),patch.object(QDialog,'exec',complete):c.show_review(window,page,'eng',Path('tessdata'),resume_record=saved,next_open=True)
  calls=[]
  def fake_review(parent,page,language,data,lines,**kwargs):
   calls.append(kwargs)
   parent._ocr_review_memory[(store.document_key(doc),0,language)]=dict(saved,reviewed=[],position=0)
   return 0
  def editor(d):
   button(d,window,'Unsichere Wörter prüfen').click()
   d.findChild(QPushButton,'ocrNextOpenWord').click()
   assert not calls[0]['next_open'] and calls[1]['next_open']
   assert calls[1]['resume_record']['position']==0
   return QDialog.DialogCode.Rejected
  with patch.object(window,'ask_ocr_language',return_value=('eng',True)) as ask,patch.object(c,'show_review',fake_review),patch.object(QDialog,'exec',editor):
   window.review_ocr(doc,0);assert ask.call_count==1
  assert doc.tobytes(no_new_id=True)==before
  window.close();window.deleteLater();app.processEvents()
for code,iso in zip('deu eng fra spa nld ita por pol ces dan swe nor fin tur ukr ell jpn kor ara heb'.split(),'de en fr es nl it pt pl cs da sv nb fi tr uk el ja ko ar he'.split()):
 assert speech.matching_voice([dict(culture=iso+'-XX')],code)==0
assert speech.matching_voice(Fake.available,'fra+deu')==1
print('PASS: all20 UI/RTL, matching/missing/manual voices, all20 language mappings, next open skips reviewed/completed, correction-editor entry and memory reuse, PDF unchanged')
