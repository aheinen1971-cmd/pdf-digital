# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import time
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog, QPushButton, QListWidget, QSpinBox, QComboBox
import pdf_werkbank as m
import document_tools as t
from document_assistant import LANGUAGES, InvoiceReview

app = m.QApplication.instance() or m.QApplication([])
assert len(LANGUAGES)==20
with t.pdf.open() as big:
    for n in range(100):
        big.new_page().insert_text((45,100),str(n))
    big.set_toc([[1,"Chapter "+str(n),n] for n in range(1,101)])
    t.add_contents(big,"Index")
    with t.pdf.open(stream=big.tobytes(),filetype="pdf") as out:
        assert len(out)==105
        assert [x["page"] for p in range(100,105) for x in out[p].get_links()]==list(range(100))
with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    path=Path(tmp)/"source.pdf"
    with t.pdf.open() as doc:
        for i in range(2):
            p=doc.new_page()
            p.insert_text((60,100),"Chapter",fontsize=18)
            p.insert_text((60,138),"Section",fontsize=14)
            p.insert_text((60,170),"This is the body of our neutral test. mail@example.org")
            p.add_text_annot((84,210),"Sample <note>")
        doc.new_page()
        doc.save(path)
    original=path.read_bytes()
    for lang in LANGUAGES:
        q=QSettings(str(Path(tmp)/(lang+".ini")),QSettings.IniFormat)
        q.setValue("view/language",lang)
        with patch.object(m,"QSettings",return_value=q):
            w=m.Window()
            w.open_path(str(path))
            assert w.ui_language==lang
            ui=w.ui
            rtl=lang in ("ar","he")
            if lang!="de":
                assert all(ui(k) and k in w.ui_words for k in t.TOOLS+("Dokumentwerkzeuge","Geprüft","Bezahlt","Eingegangen"))
            def drive(d):
                start=d.findChild(QPushButton,"assistantReview")
                end=time.monotonic()+10
                while "3/3" not in start.text():
                    assert time.monotonic()<end,lang
                    app.processEvents()
                items=d.findChild(QListWidget,"reviewFindings")
                text=" ".join(items.item(i).text() for i in range(items.count()))
                for key in ("Mögliche doppelte Seite","Möglicherweise leer","Mögliche persönliche Daten"):
                    assert ui(key) in text,text
                return 0
            with patch.object(QDialog,"exec",drive):
                t.perform(w,8,m.save_copy,m.page_selection)
            for tool in (3,6,7):
                d=t.view_dialog(w,tool)
                fields=d.findChildren(QSpinBox)
                if tool==3:
                    panes=d.findChild(t.QSplitter)
                    panes.widget(0).findChild(QSpinBox).setValue(3)
                    assert panes.widget(1).findChild(QSpinBox).value()==2
                if tool==6:
                    assert d.lens
                for mode in range(4):
                    d.findChild(QComboBox).setCurrentIndex(mode)
                d.reject()
                d.deleteLater()
            doc=w.current.doc
            with t.pdf.open() as out:
                t.report(doc,out,ui(t.TOOLS[5]),ui("Seite"),rtl)
                assert len(out)==2 and out[0].get_images() and "Sample" in out[0].get_text()
            choices=t.stamp_choices(ui,lang)
            assert len(set(choices))==3
            with patch.object(m.QInputDialog,"getItem",return_value=(choices[0],True)):
                assert w.put_stamp(doc[0],t.pdf.Point(50,350))
            assert w.current.undo() is not False
            doc=w.current.doc
            with t.pdf.open(stream=doc.tobytes(),filetype="pdf") as copy:
                rows=t.headings(copy)
                assert [r[0] for r in rows]==[1,2,1,2],rows
                copy.set_toc(t.merge_outline(copy,rows))
                assert not t.merge_outline(copy,rows)
                t.add_contents(copy,ui(t.TOOLS[1]),rtl)
                plan=t.number_plan(copy,[0,1],"RE-2027-",1,4)
                t.apply_numbers(copy,plan,rtl)
                try:
                    t.number_plan(copy,[0],"TEST",1,3)
                    raise AssertionError("overlap")
                except ValueError:
                    pass
                for i,value in enumerate(choices):
                    t.draw_stamp(copy[0],t.pdf.Point(40,350+i*60),value,rtl)
                with t.pdf.open(stream=copy.tobytes(),filetype="pdf") as result:
                    assert [l["page"] for l in result[3].get_links()]==[0,0,1,1]
                    assert "0002" in result[1].get_text()
            def open_tools(d):
                if d.objectName()=="documentTools":
                    for i,key in enumerate(t.TOOLS):
                        assert d.findChild(QPushButton,"documentTool"+str(i)).text()==ui(key)
                    d.findChild(QPushButton,"documentTool"+str(action)).click()
                    return d.result()
                return 1
            with patch.object(QDialog,"exec",open_tools), patch.object(m.QMessageBox,"question",return_value=m.QMessageBox.Yes), patch.object(w,"error",side_effect=AssertionError):
                for action in (0,1,4):
                    w.document_tools()
                assert len(w.current.doc)==4
                assert len(w.current.doc[3].get_links())==4
                assert "0001" in w.current.doc[0].get_text()
                for _ in range(3):
                    w.current.undo()
                assert len(w.current.doc)==3 and not w.current.doc.get_toc()
                export=Path(tmp)/(lang+".pdf")
                action=5
                with patch.object(w,"output_path",return_value=export),patch.object(w,"offer_saved_result"):
                    w.document_tools()
                with t.pdf.open(export) as saved:
                    assert len(saved)==2
            check=InvoiceReview()
            check.add("Rechnung\nRechnungsdatum: 2027-01-02",1)
            check.add("Rechnungsdatum: 2027-01-03",2)
            assert (2,ui("Abweichende Rechnungsdaten")) in check.findings(ui),check.dates
            assert path.read_bytes()==original
            w.close_tab(0)
            w.close()
            w.deleteLater()
            app.processEvents()
            print("PASS",lang,flush=True)
