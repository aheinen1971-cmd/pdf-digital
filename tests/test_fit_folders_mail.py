# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ctypes
import pymupdf as pdf
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QDialog
from PySide6.QtTest import QTest
import pdf_werkbank as m

app = QApplication.instance() or QApplication([])
if hasattr(ctypes, "WinDLL"):
    assert ctypes.WinDLL("mapi32.dll", winmode=0x800).MAPISendMailW

def draft(handle, owner, pointer, flags, reserved):
    assert not handle and owner and not reserved and flags == 9
    msg = pointer.contents
    assert not msg.recipients and msg.recipient_count == 0
    assert msg.file_count == 1 and msg.subject == source.stem
    attachment = msg.files[0]
    assert attachment.path == str(source) and attachment.name == source.name
    assert attachment.position == 0xffffffff
    return 1

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = root / "Grüße 日本.pdf"
    with pdf.open() as doc:
        for i in range(300):
            doc.new_page(width=595 if i%2==0 else 842, height=842 if i%2==0 else 595)
        doc[0].insert_text((50,50), "Original")
        doc.save(source)
    original = source.read_bytes()
    folders = [root / ("Ziel ü "+str(i)) for i in range(7)]
    for folder in folders:
        folder.mkdir()
    assert m.compose_pdf_mail(source, 42, provider=draft) == 1
    for code in m.UI_LANGUAGES:
        settings = QSettings(str(root/(code+".ini")), QSettings.IniFormat)
        settings.setValue("view/language", code)
        settings.setValue("save/lastPdfFolder", str(folders[0]))
        settings.setValue("other", "keep")
        with patch.object(m,"QSettings",return_value=settings):
            w = m.Window()
        try:
            w.resize(900,600)
            w.show()
            app.processEvents()
            assert w.ui_language == code
            assert w.recent_pdf_folders() == folders[:1]
            with patch.object(m.QFileDialog,"getOpenFileName",return_value=("","")), patch.object(m,"compose_pdf_mail") as mail:
                w.email_current_pdf()
                mail.assert_not_called()
            session = w.open_path(str(source))
            QTest.qWait(150)
            def fits():
                assert w.canvas.width() <= w.scroll.viewport().width()
                assert w.canvas.height() <= w.scroll.viewport().height()
                assert w.canvas.width()>20 and w.canvas.height()>20
            fits()
            small = w.scale
            w.resize(1300,900)
            QTest.qWait(160)
            fits()
            assert w.scale > small
            w.go_page(299)
            fits()
            w.change_zoom(0.2)
            manual = w.scale
            w.resize(850,550)
            QTest.qWait(150)
            assert w.scale == manual
            w.fit_page()
            fits()
            assert not session.changed
            for path in folders:
                w.remember_pdf_folder(path)
            w.remember_pdf_folder(folders[4])
            expected = [folders[i] for i in (4,6,5,3,2)]
            assert w.recent_pdf_folders() == expected
            def pick(dialog):
                combo = dialog.findChild(QComboBox,"recentPdfFolders")
                assert combo.count() == 6 and combo.itemText(0) == w.ui("Zuletzt verwendete Ordner")
                combo.activated.emit(2)
                assert dialog.findChild(QLineEdit,"destination").text() == str(folders[6])
                folders[2].rmdir()
                try:
                    with patch.object(w,"error") as warning:
                        combo.activated.emit(5)
                        warning.assert_called_once()
                        assert dialog.findChild(QLineEdit,"destination").text() == str(folders[6])
                finally:
                    folders[2].mkdir()
                return QDialog.Rejected
            with patch.object(QDialog,"exec",pick):
                assert not w.save()
            assert w.recent_pdf_folders() == expected
            with patch.object(m,"compose_pdf_mail",return_value=1) as mail, patch.object(w,"error") as error:
                w.email_current_pdf()
                assert mail.call_args.args[0] == source and not error.called
                mail.reset_mock()
                session.doc[0].insert_text((50,90),"Updated")
                w.changed()
                with patch.object(w,"choose_pdf_target",return_value=""):
                    w.email_current_pdf()
                assert not mail.called and session.changed
                copy = folders[1]/(code+".pdf")
                with patch.object(w,"choose_pdf_target",return_value=str(copy)):
                    w.email_current_pdf()
                assert mail.call_args.args[0] == copy
                assert w.recent_pdf_folders() == [folders[1]]+expected[:4]
                with pdf.open(copy) as read:
                    assert "Updated" in read[0].get_text()
                assert w.result_mail.isVisible() and w.result_mail.text() == w.ui("PDF per E-Mail")
                mail.return_value = 0
                w.result_mail.click()
                assert mail.call_count == 2 and not error.called
                mail.side_effect = OSError("no client")
                w.result_mail.click()
                assert error.called and w.result_folder.isVisible()
                if code != "de":
                    assert error.call_args.args[0] in w.ui_words.values()
                error.reset_mock()
                mail.reset_mock()
                copy.write_bytes(b"replaced")
                w.result_mail.click()
                assert not mail.called and error.called
                copy.unlink()
                w.email_current_pdf()
                assert not mail.called
            assert source.read_bytes() == original and settings.value("other") == "keep"
            assert settings.value("view/language") == code
            print(code,"PASS")
        finally:
            w.thumbnails.stop()
            for item in w.sessions:
                item.doc.close()
            w.sessions.clear()
            w.close()
            w.deleteLater()
            app.processEvents()
