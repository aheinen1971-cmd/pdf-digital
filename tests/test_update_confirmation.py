import os, json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication
import pdf_werkbank as m
import work_backup as b

app=QApplication.instance() or QApplication([])
text='Update erfolgreich. Sprache, Werkzeugleiste, Druckvorlagen und Lesestellen sind unverändert.'
with TemporaryDirectory() as tmp:
 root=Path(tmp);backup_root=root/'backups';plans=root/'plans';plans.mkdir()
 document=root/'untouched.pdf';document.write_bytes(b'neutral document sentinel')
 for lang in m.UI_LANGUAGES:
  settings=QSettings(str(root/(lang+'.ini')),QSettings.Format.IniFormat)
  settings.setValue('view/language',lang);settings.setValue('toolbar/favorites',['open','save'])
  settings.setValue('print/preset/'+'a'*64,json.dumps({'copies':2}))
  settings.setValue('personal/reading',json.dumps([{'path':str(document),'page':0,'note':'Neutral','digest':'a'*64}]))
  settings.setValue('update/last-active-version','1.94.0');settings.sync()
  with patch.object(b,'app_backup_root',return_value=backup_root):
   # No backup, fresh install, same version and downgrade cannot claim success.
   for source,target in [('', '1.95.0'),('1.95.0','1.95.0'),('1.96.0','1.95.0')]:
    assert not b.retained_update_preferences(settings,source,target)
   backup=b.automatic_backup(settings,plans,'1.94.0','1.95.0',refresh=True)
   original=backup.read_bytes()
   assert b.retained_update_preferences(settings,'1.94.0','1.95.0')
   before={k:settings.value(k) for k in settings.allKeys()}
   with patch.object(m,'QSettings',return_value=settings),patch.object(m,'prepared_update',return_value=None):w=m.Window()
   assert not w.confirm_update_preferences('1.94.0','1.95.0',False)
   assert w.confirm_update_preferences('1.94.0','1.95.0',True),lang
   assert w.statusBar().currentMessage()==w.ui(text)
   assert not w.confirm_update_preferences('1.94.0','1.95.0',True)
   panel=w.update_panel(False);panel.show();app.processEvents()
   assert panel.confirmation.text()==w.ui(text) and not panel.confirmation.isHidden()
   assert panel.layoutDirection()==(Qt.LayoutDirection.RightToLeft if lang in ('ar','he') else Qt.LayoutDirection.LeftToRight)
   if lang!='de':assert w.ui(text)!=text
   out=Path(os.environ['APPDATA'])/'confirmation-views';out.mkdir(exist_ok=True)
   assert panel.grab().save(str(out/(lang+'.png')))
   for k,v in before.items():assert settings.value(k)==v,(lang,k)
   assert backup.read_bytes()==original and document.read_bytes()==b'neutral document sentinel'
   panel.close();w.close()
   settings.remove('update/confirmed-preferences')
   # A changed preference or reading position must not be silently restored or confirmed.
   for key,value in [('view/language','en-US' if lang!='en-US' else 'de'),('toolbar/favorites',['save']),
                     ('print/preset/'+'a'*64,json.dumps({'copies':9})),('personal/reading','[]')]:
    old=settings.value(key);settings.setValue(key,value);settings.sync()
    assert not b.retained_update_preferences(settings,'1.94.0','1.95.0'),(lang,key)
    assert settings.value(key)==value
    settings.setValue(key,old)
   backup.write_bytes(b'broken')
   assert not b.retained_update_preferences(settings,'1.94.0','1.95.0')
   backup.unlink()
   assert not b.retained_update_preferences(settings,'1.94.0','1.95.0')
print('PASS: 20 languages/RTL, existing backup equality, no false success, once per version, mismatch/corruption/missing backup, documents and preferences unchanged')
