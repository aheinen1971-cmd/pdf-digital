from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QSettings, QStandardPaths, QTimer, QPoint, Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QPushButton
from PySide6.QtTest import QTest
import pymupdf as pdf
import pdf_werkbank as m

app = QApplication.instance() or QApplication([])
with TemporaryDirectory() as temp:
    root = Path(temp)
    source = root / 'original.pdf'
    with pdf.open() as doc:
        page = doc.new_page(width=320, height=320)
        for i in range(10, 315, 15):
            page.insert_text((10, i), 'Read 123 ' * 5)
        doc.save(source)
    original = source.read_bytes()
    places = [root / label for label in ('Desktop', 'Documents', 'Downloads', 'Neu 文字')]
    for path in places:
        path.mkdir()
    for code in m.UI_LANGUAGES:
        settings = QSettings(str(root / (code+'.ini')), QSettings.IniFormat)
        settings.setValue('view/language', code)
        settings.setValue('other', 'keep')
        with patch.object(m, 'QSettings', return_value=settings):
            w = m.Window()
        w.resize(1200, 800)
        w.show()
        w.open_path(str(source))
        app.processEvents()
        assert w.ui_language == code
        assert w.lens_button.isVisible() and w.ui('Lupe') in w.lens_button.text()
        QTest.qWait(120)  # let the initial viewport settle before using the lens
        scale = w.scale
        before = w.canvas.grab().toImage()
        w.lens_button.click()
        point = w.canvas.visibleRegion().boundingRect().center()
        QTest.mouseMove(w.canvas, point + QPoint(8, 8))
        QTest.mouseMove(w.canvas, point)
        QTest.mouseClick(w.canvas, Qt.LeftButton, pos=point)
        assert w.canvas.lens_point == point and w.canvas.grab().toImage() != before
        QTest.keyClick(w.canvas, Qt.Key_Escape)
        assert w.canvas.grab().toImage() == before and not w.current.changed and w.scale == scale, (scale,w.scale,before.size(),w.canvas.size(),w.canvas.lens_point)
        errors = []
        def select(cancel=False):
            dlg = app.activeModalWidget()
            try:
                folder = dlg.findChild(QLineEdit, 'destination')
                name = dlg.findChild(QLineEdit, 'filename')
                save = dlg.findChild(QPushButton, 'savePdf')
                assert folder.text() == str(places[3] if cancel else root)
                assert name.text() == 'original - ' + w.ui('bearbeitet') + '.pdf'
                assert save.text() == w.ui('PDF speichern')
                for i, key in enumerate(('Desktop','Dokumente','Downloads','Anderer Ordner…')):
                    btn = dlg.findChild(QPushButton, 'place'+str(i))
                    assert btn.text() == w.ui(key) and btn.isVisible()
                    btn.click()
                    assert Path(folder.text()) == places[i]
                for bad in ('', '..', '../out', 'CON.pdf', 'a:b', '.pdf'):
                    name.setText(bad)
                    assert not save.isEnabled()
                name.setText('Kopie ü '+code)
                assert save.isEnabled()
                if cancel:
                    dlg.findChild(QPushButton, 'place0').click()
                    dlg.reject()
                else:
                    save.click()
            except Exception as exc:
                errors.append(exc)
                dlg.reject()
        with patch.object(QStandardPaths, 'writableLocation', side_effect=lambda loc: str(places[[QStandardPaths.DesktopLocation,QStandardPaths.DocumentsLocation,QStandardPaths.DownloadLocation].index(loc)])), patch.object(QFileDialog,'getExistingDirectory',return_value=str(places[3])), patch.object(w,'offer_saved_result'):
            QTimer.singleShot(20, select)
            saved = w.save()
            if errors: raise errors[0]
            assert saved
            with pdf.open(places[3] / ('Kopie ü '+code+'.pdf')) as copy:
                assert 'Read 123' in copy[0].get_text()
            QTimer.singleShot(20, lambda: select(True))
            assert not w.save()
            if errors: raise errors[0]
        assert settings.value('save/lastPdfFolder') == str(places[3])
        assert settings.value('other') == 'keep' and source.read_bytes() == original
        w.current.doc.close()
        w.sessions.clear()
        w.close()
        app.processEvents()
        print(code, 'OK')
