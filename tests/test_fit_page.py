from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pymupdf as pdf
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
import pdf_werkbank as m
app=QApplication.instance() or QApplication([])
with TemporaryDirectory() as folder:
 root=Path(folder);p=root/'pages.pdf'
 with pdf.open() as d:
  for size in [(595,842),(842,595),(2000,2000),(100,100),(842,595)]:d.new_page(width=size[0],height=size[1])
  d[4].set_rotation(90);d.save(p)
 original=p.read_bytes()
 for lang in m.UI_LANGUAGES:
  settings=QSettings(str(root/(lang+'.ini')),QSettings.Format.IniFormat);settings.setValue('view/language',lang)
  with patch.object(m,'QSettings',return_value=settings):w=m.Window()
  w.show();app.processEvents();w.fit_page();w.open_path(p);app.processEvents()
  assert w.ui('Ganze Seite') and (lang=='de' or w.ui('Ganze Seite')!='Ganze Seite')
  for index in range(5):
   w.go_page(index);w.zoom=4;w.render();w.fit_page();app.processEvents()
   viewport=w.scroll.viewport()
   assert w.canvas.width()<=viewport.width() and w.canvas.height()<=viewport.height(),(lang,index)
   width=viewport.width();w.fit_width();app.processEvents();assert abs(w.canvas.width()-(width-26))<=2
  assert not w.current.changed and p.read_bytes()==original
  w.thumbnails.stop();w.current.doc.close();w.hide();w.deleteLater();app.processEvents()
print('PASS: fit whole page/width in20languages, portrait/landscape/rotated/large/small pages, unchanged document')
