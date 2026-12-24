# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QPushButton, QDialog, QTabWidget
import pymupdf as pdf
import pdf_werkbank as m

app = QApplication.instance() or QApplication([])
app.setWindowIcon(QIcon(str(Path("pdf-werkbank.ico").resolve())))
def check_view(name):
    app.processEvents()
    if code == "de" and os.getenv("ROSE_PREVIEW"):
        w.grab().save(str(Path(os.environ["ROSE_PREVIEW"]) / (name+".png")))

with TemporaryDirectory() as tmp:
    source = Path(tmp)/"Reiseplan.pdf"
    with pdf.open() as doc:
        for i in range(2):
            p = doc.new_page()
            p.insert_text((55,90),"Reiseplan   /   Wien",fontsize=30,color=(.55,.08,.23))
            p.insert_text((56,135),("Samstag    09:00   Anreise" if not i else "Sonntag    10:00   Stadtspaziergang"),fontsize=16)
        doc.set_toc([[1,"Samstag",1],[1,"Sonntag",2]])
        doc.save(source)
    raw = source.read_bytes()
    for code in m.UI_LANGUAGES:
        cfg = QSettings(str(Path(tmp)/(code+".ini")),QSettings.IniFormat)
        cfg.setValue("view/language",code)
        with patch.object(m,"QSettings",return_value=cfg):
            w=m.Window()
            try:
                w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
                w.resize(820,540)
                w.show()
                w.system_appearance(Qt.ColorScheme.Light)
                check_view("Start")
                assert w.follow_system and not w.dark_mode
                assert len(w.welcome.findChildren(QPushButton))>=3
                assert w.width()<=820,(code,w.width())
                for key in ("Neues PDF","Systemstandard","Bitte einen anderen Dateinamen wählen."):
                    assert code=="de" or w.ui_words.get(key),(code,key)
                with patch.object(QDialog,"exec",return_value=0) as dialog:
                    w.rose_settings()
                    dialog.assert_called_once()
                w.open_path(str(source))
                w.toggle_outline()
                check_view("Outline")
                assert w.rose_outline.count()==2 and w.rose_outline.width()>60
                w.rose_outline.itemClicked.emit(w.rose_outline.item(1))
                assert w.current.page==1
                w.toggle_assistant()
                check_view("Compact")
                assert w.ai_panel.isVisible() and w.scroll.width()>150
                assert w.ai_page.text()==source.name
                w.resize(1200,760)
                check_view("Dokument")
                opened = []
                def inspect_dialog(dialog):
                    opened.append(dialog.findChild(QTabWidget, "assistantTabs").currentIndex())
                    return 0
                with patch.object(QDialog, "exec", inspect_dialog):
                    for i,b in enumerate(w.ai_panel.findChildren(QPushButton)[:5]):
                        b.click()
                        assert opened == list(range(i+1)), (code,opened)
                    assert len(opened)==5
                w.system_appearance(Qt.ColorScheme.Dark)
                assert w.dark_mode
                check_view("Dunkel")
                w.toggle_outline()
                assert w.thumbs.isVisible()
                target=Path(tmp)/(code+".pdf")
                with patch.object(m.QFileDialog,"getSaveFileName",return_value=(str(target),"")),patch.object(m.QMessageBox,"warning") as warn:
                    w.new_blank_pdf()
                    assert w.current.path==target and len(w.current.doc)==1
                    data=target.read_bytes()
                    w.new_blank_pdf()
                    warn.assert_called_once()
                    assert target.read_bytes()==data
                assert source.read_bytes()==raw
                print("PASS",code,flush=True)
            finally:
                while w.tabs.count():
                    w.close_tab(0)
                w.close()
                w.deleteLater()
                app.processEvents()
