# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import json
from PySide6.QtCore import QSettings, QPointF
from PySide6.QtWidgets import QDialog,QLabel,QPushButton
import pdf_werkbank as m
import document_tools as t
from local_ai import _Runner

app=m.QApplication.instance() or m.QApplication([])
root=Path(m.__file__).parent
notes,issues=m.component_check(root)
assert not issues,issues
assert set(notes)==set(m.UI_LANGUAGES)
with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    folder=Path(tmp)
    assert 'tessdata/deu.traineddata' in m.component_check(folder)[1]
    (folder/'release_notes.json').write_text('{"version":"0","notes":{}}')
    assert not m.component_check(folder)[0]
    with m.pdf.open() as doc:
        for i in range(2):
            p=doc.new_page()
            p.insert_text((40,90),"Section "+str(i),fontsize=18)
            p.insert_text((40,140),"Some ordinary document text for the test of heading detection.")
            p.insert_text((40,200),"1.5 Liter Wasser")
            p.insert_text((40,240),"12. Mai 2026")
            p.set_rotation(i*90)
        assert len(t.headings(doc))==2
        source=folder/'sample.pdf'
        doc.save(source)
    with m.pdf.open() as long_doc:
        for i in range(52):
            long_doc.new_page()
        long_doc.set_toc([[1,str(i),i] for i in range(1,53)])
        t.add_contents(long_doc,"Index")
        long_doc.set_toc_item(1,title="Revised")
        t.add_contents(long_doc,"Index",refresh=True)
        assert len(long_doc)==55
        assert [l["page"] for n in range(52,55) for l in long_doc[n].get_links()]==list(range(52))
    raw=source.read_bytes()
    for lang in m.UI_LANGUAGES:
        q=QSettings(str(folder/(lang+'.ini')),QSettings.IniFormat)
        q.setValue('view/language',lang)
        with patch.object(m,'QSettings',return_value=q):
            w=m.Window()
            assert w.ui_language==lang
            def inspect(d):
                assert d.findChild(QLabel,'releaseNotes').text()==notes[lang]
                assert w.ui('Keine Hinweise gefunden.') in d.findChild(QLabel,'componentHealth').text()
                d.findChild(QPushButton,'infoUpdate').click()
                return d.result()
            with patch.object(QDialog,'exec',inspect),patch.object(w,'open_update_center') as opened:
                w.tools.setCurrentIndex(w.tools.count()-1)
                menu=w.findChild(QPushButton,"infoMenuButton").menu()
                next(a for a in menu.actions() if a.text()==w.ui("Info zu PDF Digital")).trigger()
                opened.assert_called_once()
            w.open_path(str(source))
            w.measure_assist='Aus'
            for i in (0,1):
                w.go_page(i)
                for zoom in (.5,1,1.75,3):
                    w.zoom=zoom
                    w.render()
                    point=m.pdf.Point(35,80)
                    screen=point*w.current.doc[i].rotation_matrix*w.scale
                    pos=w.measure_position(QPointF(screen.x,screen.y))
                    assert abs(pos-point)<.01,(lang,zoom,pos)
            with m.pdf.open(source) as doc:
                doc.set_toc(t.headings(doc))
                title=w.ui(t.TOOLS[1])
                rtl=lang in ('ar','he')
                t.add_contents(doc,title,rtl)
                assert t.index_tail(doc)==2,lang
                target=folder/(lang+'.pdf')
                m.save_copy(doc,target)
            with m.pdf.open(target) as doc:
                assert t.index_tail(doc)==2,lang
                assert doc.get_toc()[-1]==[1,title,3]
                doc.set_toc_item(0,title="Changed")
                bookmarks=doc.get_toc()
                t.add_contents(doc,title,rtl,refresh=True)
                assert len(doc)==3 and t.index_tail(doc)==2
                assert [l['page'] for l in doc[2].get_links()]==[0,1]
                assert 'Changed' in doc[2].get_text() and doc.get_toc()==bookmarks
                with m.pdf.open(stream=doc.tobytes(garbage=4),filetype="pdf") as reopened:
                    assert t.index_tail(reopened)==2
                    assert reopened.get_toc()==bookmarks
                doc[2].insert_text((20,780),"Personal note")
                assert t.index_tail(doc) is None
            assert source.read_bytes()==raw
            w.close_tab(0)
            w.close()
            w.deleteLater()
            app.processEvents()
            print('PASS',lang,flush=True)
    with patch.dict('os.environ',LOCALAPPDATA=tmp):
        one=_Runner(folder,folder,app)
        two=_Runner(folder,folder,app)
        assert one.model_lock.tryLock(0)
        with patch('local_ai.start_private_engine',side_effect=OSError) as launch:
            two.start_payload({})
            assert two.retry_slot.isActive() and not launch.called
            one.stop()
            two.acquire_slot()
            assert launch.call_count==1 and not two.model_lock.isLocked()
            two.stop()
print('PASS lock')
