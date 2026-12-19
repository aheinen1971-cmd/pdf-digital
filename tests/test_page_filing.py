from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QListWidget, QLineEdit, QMessageBox
import pymupdf as pdf
import pdf_werkbank as m
from filing import duplicate_pages, filing_folder

app = QApplication.instance() or QApplication([])
with TemporaryDirectory() as temp:
    root = Path(temp)
    source = root / 'sample.pdf'
    with pdf.open() as doc:
        for content in ('Rechnung', 'Different', 'Rechnung'):
            doc.new_page().insert_text((45, 50), content)
        assert duplicate_pages(doc) == [(0, 2)]
        assert duplicate_pages(doc, lambda i: i < 1) is None
        doc.save(source)
        doc[2].add_text_annot((100, 100), 'Comment')
        assert duplicate_pages(doc) == []
    original = source.read_bytes()
    assert filing_folder('Brief', root, [], lambda k: '../outside') is None
    assert filing_folder('', root, [], str) is None
    import json
    from local_ai import document_type
    catalog = json.loads(Path(m.__file__).with_name('ui_languages.json').read_bytes())
    for code in m.UI_LANGUAGES:
        words = catalog.get(code, {})
        names = [words.get("KI · " + k, k) for k in ("Rechnung", "Vertrag", "Brief")]
        assert document_type(chr(10).join(names[:2]), catalog) is None, code
        for word, kind in zip(names, ("Rechnung", "Vertrag", "Brief")):
            assert document_type(word, catalog) == kind, (code, word)
        base = root / code
        base.mkdir()
        settings = QSettings(str(base/'settings.ini'), QSettings.IniFormat)
        settings.setValue('view/language', code)
        with patch.object(m, 'QSettings', return_value=settings):
            w = m.Window()
        w.open_path(str(source))
        app.processEvents()
        for kind, plural in [('Rechnung','Rechnungen'), ('Vertrag','Verträge'), ('Brief','Briefe')]:
            target = base / w.ui(plural)
            assert filing_folder(kind, base, [], w.ui) == target
            target.mkdir()
            assert filing_folder(kind, root, [target], w.ui) == target
            target.rmdir()
        def choose(dialog):
            button = dialog.findChild(QPushButton, 'suggestFolder')
            assert button.text() == w.ui('Ordner vorschlagen')
            dest = dialog.findChild(QLineEdit, 'destination')
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
                button.click()
            assert Path(dest.text()) == base and not (base/w.ui('Rechnungen')).exists()
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                button.click()
            assert Path(dest.text()) == base/w.ui('Rechnungen') and Path(dest.text()).is_dir()
            return 0
        with patch.object(QDialog, 'exec', choose):
            w.choose_pdf_target(base/'test.pdf')
        def check(dialog):
            assert dialog.findChild(QListWidget).count() == 1
            return 2
        with patch.object(QDialog, 'exec', check), patch.object(w, 'go_page') as jump:
            w.check_duplicate_pages()
            jump.assert_called_once_with(2)
        assert not w.current.changed and source.read_bytes() == original
        w.current.doc.close()
        w.sessions.clear()
        w.close()
        app.processEvents()
        print(code, 'OK')
