# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
import pymupdf as pdf
import pdf_werkbank as m

app = QApplication.instance() or QApplication([])
with TemporaryDirectory() as tmp:
    source = Path(tmp) / 'fixture.pdf'
    with pdf.open() as doc:
        doc.new_page().insert_text((60, 60), "Test")
        doc.save(source)
    original = source.read_bytes()
    for code in m.UI_LANGUAGES:
        settings = QSettings(str(Path(tmp) / (code+'.ini')), QSettings.IniFormat)
        settings.setValue('view/language', code)
        settings.setValue('toolbar/favorites', ['save', 'open'])
        settings.setValue('view/dark-mode', code in ('ar', 'ja', 'fr'))
        settings.setValue('save/lastPdfFolder', tmp)
        callbacks = ['open_files','save','print_dialog','undo','search']
        calls = []
        def record(name):
            return lambda self: calls.append(name)
        with patch.object(m,'QSettings',return_value=settings), patch.multiple(
                m.Window, **{key:record(key) for key in callbacks}):
            w = m.Window()
            w.resize(820, 540)
            w.show()
            app.processEvents()
            assert w.ui_language == code and w.simple_toolbar.isVisible()
            assert not settings.contains('view/simple')
            assert w.isRightToLeft() == (code in ('ar','he'))
            assert all(x.isHidden() for x in (w.favorite_toolbar,w.tools,w.ribbon_scroll))
            assert w.zoom_value.text() == '—'
            labels = ('Öffnen','Kopie speichern','Drucken','Rückgängig','Suchen')
            assert [a.text() for a in w.simple_toolbar.actions()] == [w.ui(k) for k in labels]
            if code != 'de':
                for key in ('Weitere','Einfache Ansicht','Erweiterte Ansicht'):
                    assert w.ui(key) != key
            buttons = [w.simple_toolbar.widgetForAction(a) for a in w.simple_toolbar.actions()]
            assert w.more_button.isVisible() and w.more_button.text() == w.ui("Weitere")
            assert all(b.isVisible() for b in buttons), code
            assert w.simple_save_button.accessibleName() == w.ui('Kopie speichern')
            w.resize(1400, 800)
            app.processEvents()
            assert w.simple_save_button.toolButtonStyle() == Qt.ToolButtonTextOnly
            w.resize(820, 540)
            app.processEvents()
            for b in buttons:
                b.click()
            assert calls == callbacks
            assert w.tool_search_action in w.more_menu.actions()
            groups = [a.menu() for a in w.more_menu.actions() if a.menu()]
            assert len(groups) == len(w.groups)
            for menu,(title, commands) in zip(groups,w.groups):
                assert menu.title() == w.ui(title)
                assert [a.text() for a in menu.actions()] == [w.ui(t) for t,_ in commands] + ([w.ui("Update")] if title=="Info" else [])
            opened = []
            def close_menu():
                opened.append(w.more_menu.isVisible())
                w.more_menu.close()
            QTimer.singleShot(40, close_menu)
            w.more_button.showMenu()
            app.processEvents()
            assert opened == [True], (code, opened)
            w.open_path(str(source))
            app.processEvents()
            for item in (w.zoom_in, w.zoom_out, w.lens_button, w.zoom_value):
                assert item.isVisible() and not item.visibleRegion().isEmpty(), code
            height = w.scroll.height()
            initial = w.scale
            assert w.zoom_value.text() == f"{initial:.0%}"
            w.zoom_in.click()
            assert w.zoom_value.text() == f"{initial + 0.2:.0%}"
            w.zoom_out.click()
            assert w.zoom_value.text() == f"{initial:.0%}" and '%' not in w.status.text()
            w.fit_page()
            assert w.zoom_value.text() == f"{w.scale:.0%}"
            w.lens_button.click()
            QTest.keyClick(w.canvas, Qt.Key_Escape)
            assert not w.lens_button.isChecked()
            w.advanced_action.trigger()
            app.processEvents()
            assert w.simple_panel.isHidden() and w.favorite_toolbar.isVisible()
            assert w.tools.isVisible() and w.ribbon_scroll.isVisible()
            assert height > w.scroll.height() and w.favorite_keys == ['save','open']
            assert not w.current.changed and source.read_bytes() == original
            w.current.doc.close()
            w.sessions.clear()
            w.close()
            reopened = m.Window()
            reopened.show()
            app.processEvents()
            assert reopened.simple_panel.isHidden()
            reopened.simple_action.trigger()
            assert reopened.simple_toolbar.isVisible()
            reopened.close()
            assert settings.value('toolbar/favorites') == ['save','open']
            assert settings.value('save/lastPdfFolder') == tmp
            assert settings.value('view/simple',False,bool)
            assert settings.value('view/language') == code
            print(code, 'OK')
