import json, os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
import pymupdf as pdf
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication
import pdf_werkbank as m

app=QApplication.instance() or QApplication([])
catalog=json.loads(Path(m.__file__).with_name('ui_languages.json').read_text(encoding='utf-8'))
with TemporaryDirectory() as tmp:
 root=Path(tmp); candidate=root/'PDF-Werkbank-9.0.0.exe'
 document=root/'neutral.pdf'
 with pdf.open() as doc:
  doc.new_page().insert_text((50,50),'Neutral update protection test')
  doc.save(document)
 original=document.read_bytes()
 for lang in m.UI_LANGUAGES:
  settings=QSettings(str(root/(lang+'.ini')),QSettings.Format.IniFormat)
  settings.setValue('view/language',lang);settings.setValue('personal-test','preserved')
  with patch.object(m,'QSettings',return_value=settings),patch.object(m,'prepared_update',return_value=None):
   w=m.Window();p=w.update_panel(False)
  assert '.'.join(map(str,m.VERSION)) in p.running.text()
  assert p.layoutDirection()==(Qt.LayoutDirection.RightToLeft if lang in ('ar','he') else Qt.LayoutDirection.LeftToRight)
  with patch.object(m,'prepared_update',return_value=candidate):
   assert w.display_ready_update(p)
   assert not p.restart.isHidden() and '9.0.0' in p.message.text()
   p.show();app.processEvents()
   shots=Path(os.environ['APPDATA'])/'clarity-screenshots';shots.mkdir(exist_ok=True)
   assert p.grab().save(str(shots/(lang+'.png')))
   if lang!='de':assert p.message.text()==catalog[lang]['Update {0} ist geprüft und bereit. Es startet beim nächsten Öffnen.'].format('9.0.0')
   session=w.open_path(document);session.changed=True
   before=session.doc.tobytes(no_new_id=True)
   with patch.object(m.subprocess,'Popen') as launch,patch.object(w,'close') as close,patch.object(m,'automatic_backup') as backup:
    w.restart_for_update();assert not launch.called and not close.called and not backup.called
   assert session.changed and session.doc.tobytes(no_new_id=True)==before and document.read_bytes()==original
   session.changed=False
   with patch.object(m.subprocess,'Popen') as launch:w.restart_for_update();launch.assert_not_called()
   w.close_tab(0)
   with patch.object(m,'automatic_backup',side_effect=OSError('blocked')),patch.object(m.subprocess,'Popen') as launch:
    w.restart_for_update();launch.assert_not_called();assert not getattr(w,'_update_restarting',False)
   with patch.object(m,'automatic_backup'),patch.object(w,'close',return_value=False),patch.object(m.subprocess,'Popen') as launch:
    w.restart_for_update();launch.assert_not_called();assert not w._update_restarting
   with patch.object(m,'automatic_backup'),patch.object(w,'close',return_value=True),patch.object(m.subprocess,'Popen',side_effect=OSError('blocked')),patch.object(app,'quit') as quit:
    w.restart_for_update();assert not w._update_restarting;quit.assert_not_called()
    assert p.message.text()==w.ui('Neustart fehlgeschlagen. Die bisherige Version bleibt geöffnet. Bitte später erneut versuchen.')
   with patch.object(m,'automatic_backup') as backup,patch.object(w,'close',return_value=True),patch.object(m.subprocess,'Popen') as launch,patch.object(app,'quit') as quit:
    w.restart_for_update();w.restart_for_update()
    launch.assert_called_once_with([str(candidate)],cwd=str(candidate.parent));quit.assert_called_once();backup.assert_called_once()
   w._update_restarting=False
  with patch.object(m,'prepared_update',return_value=None),patch.object(m.subprocess,'Popen') as launch:
   w.restart_for_update();launch.assert_not_called();assert p.restart.isHidden()
   for code in (1,2,3):
    w.update_process=Mock();w.finish_online_update(code)
    assert not p.restart.isVisible() and p.details.toPlainText()
    if lang!='de':assert p.details.toPlainText() in catalog[lang].values()
   w.update_process=Mock();w.finish_online_update(0)
   assert p.message.text()==w.ui('Kein geprüftes Update bereit. Bitte erneut nach Updates suchen.')
  with patch.object(m,'prepared_update',side_effect=[candidate,candidate,None]),patch.object(m,'automatic_backup'),patch.object(m.subprocess,'Popen') as launch:
   w.restart_for_update();launch.assert_not_called()
  w.update_process=Mock()
  with patch.object(m.subprocess,'Popen') as launch:w.restart_for_update();launch.assert_not_called()
  w.update_process=None
  assert settings.value('personal-test')=='preserved'
  w.hide();p.hide();w.deleteLater();app.processEvents()
print('PASS: all20 UI/RTL; verified readiness; modified and saved PDFs retained; backup/changed candidate/close cancellation/process failure; one restart; error guidance; settings unchanged')
