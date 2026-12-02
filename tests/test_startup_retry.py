import json, os, runpy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication
import pdf_werkbank as m
import update_worker as u

# Existing cryptographic fixtures exercise real signatures with a test key.
f=runpy.run_path(str(Path(__file__).with_name('test_online_updates.py')))
with TemporaryDirectory() as tmp, patch.dict(os.environ,LOCALAPPDATA=tmp), patch.object(u,'PUBLIC_MODULUS',f['modulus']), patch.object(u,'build_opener',return_value=f['FakeOpener']()), patch.object(u,'runtime_ready',return_value=True):
 root=u.update_root();root.mkdir(parents=True)
 version=f['version'];digest=f['exe_hash'];exe=root/f'PDF-Werkbank-{version}.exe'
 exe.write_bytes(b'verified executable')
 (root/f'{version}.json').write_bytes(f['signed'])
 failure=root/f'{version}.failed';failure.write_text(digest)
 assert u.stage_update(version,f['checksum'],len(f['data']))==4
 assert failure.read_text()==digest
 assert u.stage_update(version,f['checksum'],len(f['data']),retry=True)==0
 backups=list(root.glob('*.failed.backup-*'));assert len(backups)==1 and backups[0].read_text()==digest
 assert not failure.exists()
 assert u.prepared_update((0,0,0))==exe
 # A subsequent failure blocks automatic retries again.
 failure.write_text(digest)
 assert u.stage_update(version,f['checksum'],len(f['data']))==4
 # Invalid signatures never clear evidence, even on an explicit retry.
 with patch.object(u,'verify_release_signature',side_effect=u.SignatureError('invalid')):
  try:u.stage_update(version,f['checksum'],len(f['data']),retry=True)
  except u.SignatureError:pass
  else:raise AssertionError('signature bypass')
 assert failure.read_text()==digest
 # A damaged local executable must be prepared again; failed preparation preserves the marker.
 exe.write_bytes(b'damaged')
 with patch.object(u,'prepare_candidate',side_effect=OSError('synthetic failure')):
  try:u.stage_update(version,f['checksum'],len(f['data']),retry=True)
  except OSError:pass
  else:raise AssertionError('damaged executable accepted')
 assert failure.read_text()==digest
 # A locked updater refuses a concurrent retry.
 import msvcrt
 with patch.object(msvcrt,'locking',side_effect=OSError('busy')):
  assert u.stage_update(version,f['checksum'],len(f['data']),retry=True)==2
 assert failure.read_text()==digest
 # A verified replacement can recover a damaged cache, preserving old failure evidence.
 def prepare_again(package,candidate,version,expected):
  assert expected==digest
  candidate.write_bytes(b'verified executable')
 with patch.object(u,'prepare_candidate',side_effect=prepare_again):
  assert u.stage_update(version,f['checksum'],len(f['data']),retry=True)==0
 assert exe.read_bytes()==b'verified executable' and not failure.exists()
 assert len(list(root.glob('*.failed.backup-*')))==2

app=QApplication.instance() or QApplication([])
catalog=json.loads(Path(m.__file__).with_name('ui_languages.json').read_text(encoding='utf-8'))
with TemporaryDirectory() as tmp:
 for lang in m.UI_LANGUAGES:
  settings=QSettings(str(Path(tmp)/(lang+'.ini')),QSettings.Format.IniFormat)
  settings.setValue('view/language',lang);settings.setValue('preserve-test','unchanged')
  with patch.object(m,'QSettings',return_value=settings):w=m.Window()
  w.pending_retry_update=('1.93.0','a'*64,123)
  w.update_process=Mock()
  with patch.object(w,'show_online_update') as retry:
   w.finish_online_update(4);panel=w.update_panel(show=False)
   assert panel.action.text()==w.ui('Erneut vorbereiten')
   assert panel.callback and not panel.check_button.isEnabled()
   assert panel.layoutDirection()==(Qt.LayoutDirection.RightToLeft if lang in ('ar','he') else Qt.LayoutDirection.LeftToRight)
   if lang!='de':
    assert catalog[lang]['Erneut vorbereiten']!='Erneut vorbereiten'
    assert panel.details.toPlainText() in catalog[lang].values()
   panel.confirm();retry.assert_called_once_with(w.pending_retry_update,True,True,retry=True)
   panel.confirm();assert retry.call_count==1
  assert settings.value('preserve-test')=='unchanged'
  # Backup failure cannot start the updater or clear a failed marker.
  with patch.object(m,'automatic_backup',side_effect=OSError('backup unavailable')),patch.object(m,'QProcess') as process:
   w.show_online_update(w.pending_retry_update,True,True,retry=True)
   process.assert_not_called()
  w.hide();w.deleteLater();app.processEvents()
print('STARTUP_RETRY_PASS: signatures, archived evidence, blocked automatic retry, damaged cache, lock, backup protection, 20 languages and RTL')
