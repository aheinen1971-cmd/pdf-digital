import os, errno, json, ctypes
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pymupdf as pdf
from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog, QInputDialog
import pdf_werkbank as m

app=QApplication.instance() or QApplication([])
catalog=json.loads(Path(m.__file__).with_name('ui_languages.json').read_text(encoding='utf8'))
out=Path(os.environ['APPDATA']);out.mkdir(parents=True,exist_ok=True)
results=[]
def dismiss_box(button_text=None, screenshot=None):
 def click():
  box=app.activeModalWidget()
  assert isinstance(box,QMessageBox)
  assert box.textFormat()==Qt.TextFormat.PlainText
  if screenshot:box.grab().save(str(screenshot))
  if button_text:
   next(b for b in box.buttons() if b.text()==button_text).click()
  else:box.defaultButton().click()
 QTimer.singleShot(20,click)

with TemporaryDirectory() as tmp:
 root=Path(tmp);source=root/'original.pdf'
 with pdf.open() as doc:doc.new_page().insert_text((50,50),'Original');doc.save(source)
 original=source.read_bytes()
 empty=root/'empty.pdf';empty.write_bytes(b'')
 broken=root/'broken.pdf';broken.write_bytes(b'This is not a PDF')
 protected=root/'encrypted.pdf'
 with pdf.open(source) as doc:doc.save(protected,encryption=pdf.PDF_ENCRYPT_AES_256,user_pw='secret',owner_pw='owner')
 for code in m.UI_LANGUAGES:
  settings=QSettings(str(root/(code+'.ini')),QSettings.Format.IniFormat);settings.setValue('view/language',code)
  with patch.object(m,'QSettings',return_value=settings):w=m.Window()
  w.show();app.processEvents();w.open_path(str(source));s=w.current
  s.doc[0].insert_text((50,80),'EDIT '+code);w.changed()
  before=s.doc.tobytes(no_new_id=True);history=list(s.history);last=w.result_path
  # Failed opening leaves the current document intact.
  for bad in (empty,broken,root/'missing.pdf'):
   with patch.object(w,'file_error') as err:assert w.open_path(str(bad)) is None
   assert err.call_count==1 and w.current is s and len(w.sessions)==1
   key=m.file_error_message(err.call_args.args[0]);assert key in catalog[code] if code!='de' else True
  with patch.object(QInputDialog,'getText',return_value=('wrong',True)),patch.object(w,'file_error') as err:
   w.open_path(str(protected));assert 'Passwort' in m.file_error_message(err.call_args.args[0])
  # Exercise real localized modal windows, closing safely without implicit retry.
  errors=[OSError(errno.ENOSPC,'fixture'),PermissionError(errno.EACCES,'fixture'),FileNotFoundError(errno.ENOENT,'fixture'),pdf.FileDataError('fixture'),RuntimeError('unexpected <html>')]
  locked=OSError('locked');locked.winerror=32;errors.append(locked)
  for error in errors:
   for saving in (False,True):
    key=m.file_error_message(error,saving)
    if code!='de':assert key in catalog[code] and w.ui(key)!=key
    dismiss_box();assert w.file_error(error,saving) is False
  dismiss_box(w.ui('Anderen Speicherort wählen'),out/(code+'-error.png'))
  assert w.file_error(OSError(errno.ENOSPC,'fixture'),True) is True
  # Disk-full failure + cancellation retains dirty document, history and old output.
  failed=root/(code+'-failed.pdf')
  with patch.object(QFileDialog,'getSaveFileName',return_value=(str(failed),'')),patch.object(m,'save_copy',side_effect=OSError(errno.ENOSPC,'fixture')),patch.object(w,'file_error',return_value=False):
   assert not w.save()
  assert s.changed and s.doc.tobytes(no_new_id=True)==before and s.history==history and w.result_path==last and not failed.exists()
  # Retry selects another location; only the second successful save clears dirty state.
  saved=root/(code+'-saved.pdf');real=m.save_copy;calls=[]
  def flaky(doc,target,**kwargs):
   calls.append(target)
   if len(calls)==1:raise PermissionError(errno.EACCES,'fixture')
   return real(doc,target,**kwargs)
  with patch.object(QFileDialog,'getSaveFileName',side_effect=[(str(failed),''),(str(saved),'')]),patch.object(m,'save_copy',side_effect=flaky),patch.object(w,'file_error',return_value=True):assert w.save()
  assert len(calls)==2 and not s.changed and w.result_path==saved
  with pdf.open(saved) as doc:assert 'EDIT' in doc[0].get_text()
  assert str(root) in w.result_label.text() and saved.name in w.result_label.text()
  # Existing destination: default No keeps the file unchanged; explicit Yes writes.
  previous=saved.read_bytes();s.doc[0].insert_text((50,110),'SECOND');w.changed()
  with patch.object(QFileDialog,'getSaveFileName',return_value=(str(saved),'')):
   dismiss_box();assert not w.save()
  assert saved.read_bytes()==previous and s.changed
  with patch.object(QFileDialog,'getSaveFileName',return_value=(str(saved),'')):
   dismiss_box(w.ui('Ja'));assert w.save()
  # Source protected, including hard-link aliases.
  alias=root/(code+'-alias.pdf');os.link(source,alias)
  with patch.object(QFileDialog,'getSaveFileName',return_value=(str(alias),'')),patch.object(w,'error') as err:assert not w.save()
  assert err.called and source.read_bytes()==original
  if code in ('de','ar','ja'):w.grab().save(str(out/(code+'-saved.png')))
  for ss in w.sessions:ss.changed=False;ss.doc.close()
  w.sessions.clear();w.close();w.deleteLater();app.processEvents()
  results.append(code)
 # Actual Windows sharing lock: atomic replacement fails; old file and source survive.
 dest=root/'locked.pdf';dest.write_bytes(original)
 k=ctypes.WinDLL('kernel32',use_last_error=True)
 k.CreateFileW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p]
 k.CreateFileW.restype=ctypes.c_void_p;k.CloseHandle.argtypes=[ctypes.c_void_p]
 handle=k.CreateFileW(str(dest),0x80000000,1,None,3,0,None)
 assert handle!=ctypes.c_void_p(-1).value
 try:
  with pdf.open(source) as doc:
   try:m.save_copy(doc,dest);raise AssertionError('Locked destination accepted')
   except PermissionError as exc:assert m.file_error_message(exc,True) in (
    'Die Datei wird verwendet. Bitte in anderen Programmen schließen und erneut versuchen.',
    'Zugriff verweigert. Bitte Dateirechte prüfen oder einen anderen Speicherort wählen.')
 finally:k.CloseHandle(handle)
 assert dest.read_bytes()==original
 # Large neutral document and encrypted copy remain readable after real writes.
 with pdf.open() as doc:
  for i in range(500):doc.new_page().insert_text((50,50),f'Page {i+1}')
  m.save_copy(doc,root/'large.pdf')
 with pdf.open(root/'large.pdf') as doc:assert len(doc)==500 and '500' in doc[-1].get_text()
 with pdf.open(protected) as doc:
  assert doc.authenticate('owner');m.save_copy(doc,root/'protected-copy.pdf',password='owner',encryption=pdf.PDF_ENCRYPT_KEEP)
 with pdf.open(root/'protected-copy.pdf') as doc:assert doc.needs_pass and doc.authenticate('owner')
(out/'file-errors-report.json').write_text(json.dumps({'languages':results,'passed':True,'realWindowsLock':True,'largePDFPages':500,'encryptedCopy':True}),encoding='utf8')
print('PASS: 20 languages, real modal dialogs, failed open/save retention, retry, overwrite default/confirm, hard-link original protection, Windows file lock, 500 pages, encrypted copy')
