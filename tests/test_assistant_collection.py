# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
from PySide6.QtWidgets import QDialog,QLineEdit,QPlainTextEdit,QPushButton,QLabel
from PySide6.QtCore import QSettings,Qt
import pdf_werkbank as m
import assistant_collection as a
pdf=m.pdf
app=m.QApplication.instance() or m.QApplication([])

def click(d,key):
    next(b for b in d.findChildren(QPushButton) if b.text()==w.ui(key)).click()

with TemporaryDirectory() as tmp:
    root=Path(tmp)
    src=root/"src"
    src.mkdir()
    paths=[]
    for i in range(2):
        path=src/f"{i}.pdf"
        with pdf.open() as doc:
            p=doc.new_page()
            p.insert_text((50,50),f"Rechnung\n2026-12-01\nStromrechnung\nGesamtbetrag: {12+i},34 EUR")
            doc.save(path)
        paths.append(str(path))
    duplicate=root/"duplicate.pdf"
    duplicate.write_bytes(path.read_bytes())
    bad=root/"bad.pdf"
    bad.write_bytes(b"bad")
    hits,skip=a.search(paths+[duplicate,bad],"Strom")
    assert len(hits)==2 and len(skip)==2 and all(h[3] for h in hits),hits
    assert a.supported("12,34 EUR [1]",hits)
    for answer in ("22 EUR [1]","[3]","no","https://bad [1]"):
        assert not a.supported(answer,hits)
    for parts,digest in [(("..",),a.digest_file(path)),(("safe",),"bad")]:
        try:
            a.copy_sorted(path,root,parts,digest)
            assert False
        except ValueError:
            pass
    form=root/"form.pdf"
    with pdf.open() as doc:
        page=doc.new_page()
        for i,name in enumerate(("firstname","city","password","street","other")):
            field=pdf.Widget()
            field.rect=pdf.Rect(50,80+i*40,300,110+i*40)
            field.field_type=pdf.PDF_WIDGET_TYPE_TEXT
            field.field_name=name
            field.field_flags=[0,0,pdf.PDF_TX_FIELD_IS_PASSWORD,pdf.PDF_FIELD_IS_READ_ONLY,0][i]
            field.field_value="Existing" if i==1 else ""
            page.add_widget(field)
        doc.save(form)
    original=a.digest_file(form)
    for lang in m.UI_LANGUAGES:
        q=QSettings(str(root/(lang+".ini")),QSettings.IniFormat)
        q.setValue("view/language",lang)
        dest=root/lang
        dest.mkdir()
        with patch.object(m,"QSettings",return_value=q):
            w=m.Window()
            w.open_path(str(form))
            assert w.ui_language==lang
            def search(d):
                line=d.findChild(QLineEdit)
                line.setText("Strom")
                click(d,"Suchen")
                grid=d.findChild(a.QTableWidget)
                assert grid.rowCount()==2
                assert d.findChild(QPlainTextEdit).toPlainText()==w.ui("Bitte Fundstellen prüfen.")
                for i in range(2):
                    grid.item(i,0).setCheckState(Qt.Checked)
                assert any("25.68 EUR" in l.text() for l in d.findChildren(QLabel))
                grid.setCurrentCell(0,1)
                with patch.object(QDialog,"exec",return_value=0) as preview:
                    click(d,"Vorschau")
                    preview.assert_called_once()
                line.textEdited.emit("other")
                assert not grid.rowCount()
            with patch.object(a.QFileDialog,"getOpenFileNames",return_value=(paths,"")),patch.object(
                    a,"model_ready",return_value=False),patch.object(QDialog,"exec",search):
                a.ask(w,w)
            def sort(d):
                grid=d.findChild(a.QTableWidget)
                assert grid.rowCount()==2
                assert grid.cellWidget(0,2).currentData()[0]==w.ui("Rechnungen")
                grid.item(0,0).setCheckState(Qt.Checked)
                click(d,"Auswahl archivieren")
                assert grid.item(0,0).text()=="✓"
            with patch.object(a.QFileDialog,"getExistingDirectory",side_effect=[str(src),str(dest)]),patch.object(
                    a.QMessageBox,"question",return_value=a.QMessageBox.Yes),patch.object(QDialog,"exec",sort):
                a.organize(w,w)
            assert len(list(dest.rglob("*.pdf")))==1
            def fill(d):
                grid=d.findChild(a.QTableWidget)
                assert grid.rowCount()==2,a.blank_fields(w.current.doc)
                assert grid.cellWidget(0,3).currentData()=="Vorname"
                assert not q.contains(a.PROFILE)
                d.findChildren(QLineEdit)[0].setText("TestAlice")
                click(d,"Vorlage speichern")
                assert a.profile(q)=={"Vorname":"TestAlice"} and "TestAlice" not in q.value(a.PROFILE)
                grid.item(0,0).setCheckState(Qt.Checked)
                click(d,"Vorschau")
                click(d,"Vorlage löschen")
                assert not q.contains(a.PROFILE)
            with patch.object(QDialog,"exec",fill),patch.object(a.QMessageBox,"question",return_value=a.QMessageBox.Yes),patch(
                    "assistant_actions.preview",return_value=True),patch("assistant_actions.output",side_effect=lambda w,d,c,t:c.save(dest/"done.pdf")):
                a.forms(w,w)
            with pdf.open(dest/"done.pdf") as check:
                assert [f.field_value for f in check[0].widgets()][:2]==["TestAlice","Existing"]
            assert original==a.digest_file(form)
            w.close_tab(0)
            w.close()
            w.deleteLater()
            app.processEvents()
            print(lang,"OK")
    from assistant_actions import text_pdf
    for term,question in [("電気料金","今年の電気料金はいくらですか"),("전기요금","전기요금은 얼마인가요")]:
        with text_pdf(term) as doc:
            doc.save(root/"asian.pdf")
        assert a.search([root/"asian.pdf"],question)[0],term
    import os,time
    if os.getenv("PDF_AI_TEST_MODEL"):
        for i,sentence in enumerate(["The school sends documents by mail.","The library opens on Monday."]):
            with text_pdf(sentence) as doc:
                doc.save(paths[i])
        q=QSettings(str(root/"ai.ini"),QSettings.IniFormat)
        q.setValue("view/language","de")
        with patch.object(m,"QSettings",return_value=q):
            w=m.Window()
            def real(d):
                line=d.findChild(QLineEdit)
                line.setText("How does the school send documents and when does the library open?")
                click(d,"Suchen")
                end=time.monotonic()+180
                while not line.isEnabled() and time.monotonic()<end:
                    app.processEvents()
                    time.sleep(.02)
                result=d.findChild(QPlainTextEdit).toPlainText()
                print(result)
                assert "[1]" in result and "[2]" in result and "Montag" in result and "Post" in result
            with patch.object(a.QFileDialog,"getOpenFileNames",return_value=(paths,"")),patch.object(
                    a,"model_path",return_value=Path(os.environ["PDF_AI_TEST_MODEL"])),patch.object(QDialog,"exec",real):
                a.ask(w,w)
            w.close()
