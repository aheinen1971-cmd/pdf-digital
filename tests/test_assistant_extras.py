from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import json,time
from PySide6.QtWidgets import QDialog,QTabWidget,QPushButton,QPlainTextEdit,QLineEdit,QListWidget,QComboBox,QCheckBox,QMessageBox
from PySide6.QtCore import QSettings
from document_assistant import Assistant, LANGUAGES, folder_parts, review_page, reply_ok, reply_messages
import pdf_werkbank as m
app=m.QApplication.instance() or m.QApplication([])

def wait(done):
    limit=time.monotonic()+15
    while not done():
        assert time.monotonic()<limit
        app.processEvents()
        time.sleep(.002)

assert not reply_ok("See https://invalid.example", "", "")
assert not reply_ok("10000", "", "42")
assert reply_ok("42", "", "42")
assert not folder_parts(Assistant(),str)
for key, phrase in [("Versicherungen","Versicherungsschein"),("Behördenpost","Finanzamt"),("Verträge","Vertrag")]:
    scan=Assistant()
    scan.add(1,phrase+"\nDatum: 2026-02-29")
    assert folder_parts(scan,str)==(key,)
with TemporaryDirectory() as tmp:
    path=Path(tmp)/"original.pdf"
    with m.pdf.open() as doc:
        doc.new_page().insert_text((50,50),"Rechnung\nDatum: 2026-12-20\nBitte erst nach Bestätigung zahlen.")
        page=doc.new_page()
        page.insert_text((50,50),"rosa@example.org")
        for i,typ in enumerate([m.pdf.PDF_WIDGET_TYPE_TEXT]*3+[m.pdf.PDF_WIDGET_TYPE_SIGNATURE]):
            field=m.pdf.Widget()
            field.field_type=typ
            field.field_name="test"+str(i)
            field.field_flags=2 if i==0 else 0
            if i==2:field.field_value="filled"
            field.rect=m.pdf.Rect(45,100+i*45,200,130+i*45)
            page.add_widget(field)
        doc.new_page()
        doc.save(path)
    original=path.read_bytes()
    with m.pdf.open(path) as doc:
        assert set(review_page(doc[1]))=={"Pflichtfeld","Leeres Formularfeld","Unterschrift fehlt möglicherweise","Mögliche persönliche Daten"},review_page(doc[1])
        assert review_page(doc[2])==["Möglicherweise leer"]
        assert not review_page(doc[0])
    for lang in LANGUAGES:
        q=QSettings(str(Path(tmp)/(lang+".ini")),QSettings.IniFormat)
        q.setValue("view/language",lang)
        with patch.object(m,"QSettings",return_value=q):
            w=m.Window()
            w.open_path(str(path))
            root=Path(tmp)/lang
            root.mkdir()
            folder=root/w.ui("Rechnungen")/"2026"
            for key in ["Versicherungen","Behördenpost"]:
                scan=Assistant()
                scan.add(1,w.ui(key))
                assert folder_parts(scan,w.ui)==(w.ui(key),),lang
            calls=[]
            def generate(engine,context,task,*,max_tokens,assistant_language,reply):
                assert assistant_language==lang
                prompt,src=reply_messages(lang,context,*reply)
                assert LANGUAGES[lang] in prompt and json.loads(src)["writer_intent"]=="ABC"
                calls.append(reply[0])
                engine.finished.emit("OK",False)
            def drive(d):
                find=d.findChild
                tabs=find(QTabWidget,"assistantTabs")
                assert tabs.count()==5 and tabs.tabText(3)==w.ui("Antwortentwurf")
                name=find(QLineEdit,"assistantName")
                wait(lambda:not name.isReadOnly())
                if mode=="review":
                    tabs.setCurrentIndex(3)
                    intent=find(QLineEdit,"replyIntent")
                    intent.setText("ABC")
                    create=find(QPushButton,"replyCreate")
                    draft=find(QPlainTextEdit,"replyDraft")
                    for i in range(3):
                        find(QComboBox,"replyTone").setCurrentIndex(i)
                        create.click()
                        assert draft.toPlainText()=="OK"
                        draft.setPlainText("edited")
                        create.click()
                        assert draft.toPlainText()=="edited"
                        draft.clear()
                    assert calls==[0,1,2],calls
                    tabs.setCurrentIndex(4)
                    check=find(QPushButton,"assistantReview")
                    check.click()
                    wait(check.isEnabled)
                    items=find(QListWidget,"reviewFindings")
                    assert items.count()==8,items.count()
                    assert all("@" not in items.item(i).text() for i in range(8))
                    for i,key in enumerate(("Rechnungsnummer","Rechnungsdatum","Gesamtbetrag"),5):
                        assert items.item(i).text().endswith(w.ui("Angabe nicht gefunden")+" · "+w.ui(key))
                    items.itemClicked.emit(items.item(4))
                else:
                    tabs.setCurrentIndex(2)
                    box=find(QCheckBox,"assistantFolder")
                    assert not box.isHidden() and not box.isChecked() and "2026" in box.text()
                    box.setChecked(True)
                    name.setText("copy")
                    find(QPushButton,"assistantSave").click()
                return d.result()
            with patch.object(m,"model_ready",return_value=True),patch.object(QDialog,"exec",drive),patch.object(m.LocalTextEngine,"generate",generate),patch.object(m.QFileDialog,"getExistingDirectory",return_value=str(root)),patch.object(QMessageBox,"question",return_value=QMessageBox.No) as confirm,patch.object(w,"choose_pdf_target",side_effect=lambda p:str(p)):
                mode="review"
                w.document_assistant()
                assert w.current.page==2
                mode="refuse"
                w.document_assistant()
                assert not list(root.iterdir())
                mode="accept"
                confirm.return_value=QMessageBox.Yes
                w.document_assistant()
                with m.pdf.open(folder/"copy.pdf") as copy:assert len(copy)==3
                assert path.read_bytes()==original
            w.close_tab(0)
            w.close()
            w.deleteLater()
            app.processEvents()
            print("PASS",lang,flush=True)
