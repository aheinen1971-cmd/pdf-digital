from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pymupdf as pdf
from PySide6.QtCore import QPoint,QPointF,QSettings,Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication
import pdf_werkbank as m

app=QApplication.instance() or QApplication([])
def wheel(w,delta=120,xdelta=0):
    point=w.canvas.mapFrom(w.scroll.viewport(),QPoint(250,200))
    e=QWheelEvent(QPointF(point),QPointF(w.canvas.mapToGlobal(point)),QPoint(),QPoint(xdelta,delta),Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
    app.sendEvent(w.canvas,e)
    app.processEvents()
    return e

with TemporaryDirectory() as temp:
    root=Path(temp);path=root/'fixture.pdf'
    with pdf.open() as d:
        for i in range(300):d.new_page().insert_text((72,72),f'Page {i+1} - wheel test')
        d.save(path)
    before=path.read_bytes()
    for language in m.UI_LANGUAGES:
        settings=QSettings(str(root/(language+'.ini')),QSettings.Format.IniFormat)
        settings.setValue('view/language',language)
        with patch.object(m,'QSettings',return_value=settings):w=m.Window()
        w.show();app.processEvents()
        initial=w.zoom;wheel(w);assert w.zoom==initial
        w.open_path(path);app.processEvents()
        w.zoom=2;w.render();app.processEvents()
        w.scroll.horizontalScrollBar().setValue(100);w.scroll.verticalScrollBar().setValue(180)
        anchor=QPoint(250,200);p=w.canvas.mapFrom(w.scroll.viewport(),anchor);oldscale=w.scale
        wheel(w);assert abs(w.zoom-2.1)<1e-8
        projected=w.canvas.mapTo(w.scroll.viewport(),QPoint(round(p.x()*w.scale/oldscale),round(p.y()*w.scale/oldscale)))
        assert (projected-anchor).manhattanLength()<=3,(language,projected,anchor)
        wheel(w,-120);assert abs(w.zoom-2)<1e-8
        wheel(w,60);assert abs(w.zoom-2)<1e-8
        wheel(w,60);assert abs(w.zoom-2.1)<1e-8
        wheel(w,0,120);assert abs(w.zoom-2.1)<1e-8
        w.zoom=4;w.render();wheel(w);assert w.zoom==4
        w.zoom=.2;w.render();wheel(w,-120);assert w.zoom==.2
        w.turn(1);assert w.current.page==1
        w.thumbs.setCurrentRow(299);assert w.current.page==299
        wheel(w);assert w.current.page==299 and not w.current.changed
        assert path.read_bytes()==before
        w.thumbnails.stop();w.current.doc.close();w.hide();w.deleteLater();app.processEvents()
print('PASS: 20 languages, wheel in/out, fine deltas, limits, mouse anchor, 300-page navigation, horizontal wheel, no document, unchanged PDF')
