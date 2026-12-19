from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton
import pdf_werkbank as m

app = QApplication.instance() or QApplication([])
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    files = [root / "A.pdf", root / "B.pdf"]
    for file in files:
        with m.pdf.open() as doc:
            doc.new_page().insert_text((50, 50), "Invoice 2026")
            for _ in range(299):
                doc.new_page()
            for title in ["CON", "NUL.pdf", "123", ""]:
                doc.set_metadata({"title":title})
                assert m.suggested_pdf_name(doc, "fallback.pdf") == "Invoice 2026.pdf"
            doc.set_metadata({"title":"Report / 2026.pdf"})
            doc.save(file)
    originals = [f.read_bytes() for f in files]
    for lang in m.UI_LANGUAGES:
        q = QSettings(str(root/(lang+".ini")), QSettings.IniFormat)
        q.setValue("view/language",lang)
        with patch.object(m,"QSettings",return_value=q):
            w = m.Window()
        w.start_recovery(root/lang)
        for file in files:
            w.open_path(str(file))
        assert w.ui_language == lang
        for key in ["PDF-Seite","Nebeneinander lesen","Namen vorschlagen","Sicherung wiederholen"]:
            assert lang=="de" or w.ui(key)!=key
        manifest = w.recovery.folder/"tabs.json"
        manifest.unlink()
        with patch.object(w.recovery,"save",side_effect=OSError("test")):
            assert not w.write_recovery() and not w.recovery_warning.isHidden()
        w.recovery_warning.click()
        assert manifest.exists() and w.recovery_warning.isHidden()
        results = []
        def check():
            d=app.activeModalWidget()
            try:
                panes=d.findChildren(m.ReadingPane)
                left,right=sorted(panes,key=lambda pane:pane.files.currentIndex(),reverse=True)
                left.page.setValue(300)
                results.append(left.session is w.current and right.page.value()==1 and left.page.value()==300 and not left.image.pixmap().isNull() and right.session is w.sessions[0])
                right.files.setCurrentIndex(1)
                results.append(right.session is w.current and w.current.page==0)
            finally:
                d.reject()
        QTimer.singleShot(0,check)
        w.read_together()
        assert results==[True,True],results
        def propose():
            d=app.activeModalWidget()
            try:
                d.findChild(QPushButton,"suggestName").click()
                field=d.findChild(QLineEdit,"filename")
                results.append(field.text())
                field.setText("edit.pdf")
                results.append(d.findChild(QPushButton,"savePdf").isEnabled())
            finally:
                d.reject()
        QTimer.singleShot(0,propose)
        assert not w.choose_pdf_target(root/"safe.pdf")
        assert results[2:]==["Report 2026.pdf",True],results
        docs = [s.doc for s in w.sessions]
        w.thumbnails.stop()
        w.close()
        for doc in docs:
            if not doc.is_closed:
                doc.close()
        w.deleteLater()
        app.processEvents()
        assert originals==[f.read_bytes() for f in files]
        print("PASS",lang,flush=True)
