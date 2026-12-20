from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, PropertyMock
from random import Random
import pdf_werkbank as m

app = m.QApplication.instance() or m.QApplication([])
pdf = m.pdf
keys = ("PDF auf Wunschgröße", "Maximale Größe (MB)",
        "Ziel nicht erreicht. Kleinste Kopie: {0} KB. Nichts gespeichert.",
        "Sichtbare Bilder exportieren", "Dokument bereinigen", "Keine Vorschläge.",
        "Keine Bilder gefunden.", "Alle auswählen", "Leere Seite entfernen",
        "Weiße Ränder kürzen", "Mindestens eine Seite behalten.")
with TemporaryDirectory() as temp:
    root = Path(temp)
    original = root / "Original.pdf"
    with pdf.open() as doc:
        page = doc.new_page()
        pix = pdf.Pixmap(pdf.csRGB, 900, 900, Random(42).randbytes(900*900*3), False)
        page.insert_image((80, 120, 280, 320), pixmap=pix)
        page.insert_text((100, 100), "Sample")
        page.set_rotation(90)
        doc.new_page()
        page = doc.new_page()
        page.insert_image((10, 10, 210, 210), pixmap=pix)
        field = pdf.Widget()
        field.field_name = "value"
        field.field_type = pdf.PDF_WIDGET_TYPE_TEXT
        field.field_value = "Preserved"
        field.rect = pdf.Rect(20, 230, 160, 260)
        page.add_widget(field)
        doc.save(original)
    before = original.read_bytes()
    with pdf.open(original) as doc:
        assert m.cleanup_hint(doc[2]) is None
        dest = root / "untouched.pdf"
        dest.write_bytes(b"untouched")
        assert not m.sized_copy(doc, dest, 1)[0] and dest.read_bytes() == b"untouched"
        assert m.sized_copy(doc, dest, 5000000)[0]
        limit = dest.stat().st_size - 1
        ok, size = m.sized_copy(doc, dest, limit)
        assert ok and size == dest.stat().st_size <= limit
        images = [item for p in doc for item in m.image_regions(p)]
        assert len(images) == 2
        dirs = [m.export_regions(doc, images, root) for _ in range(2)]
        assert dirs[0] != dirs[1] and all(len(list(a.glob("*.png"))) == 2 for a in dirs)
        doc[0].add_redact_annot((100, 140, 180, 240))
        existing = set(root.iterdir())
        try:
            m.export_regions(doc, images[::-1], root)
            raise AssertionError("pending redaction")
        except ValueError:
            assert set(root.iterdir()) == existing
    for rotation in (0, 90, 180, 270):
        with pdf.open() as d:
            page = d.new_page()
            page.insert_text((180, 170), "Original")
            page.draw_rect((160, 200, 320, 390))
            page.set_cropbox(pdf.Rect(55, 60, 480, 550))
            page.set_rotation(rotation)
            hint = m.cleanup_hint(page)
            m.cleaned_copy(d, [hint], dest)
            with pdf.open(dest) as result:
                page = result[0]
                assert page.rotation == rotation and "Original" in page.get_text()
                assert page.cropbox.contains(pdf.Rect(160, 160, 320, 390))
    with pdf.open() as d:
        page = d.new_page()
        page.insert_text((100, 100), "hidden", render_mode=3)
        assert m.cleanup_hint(page) is None
    with pdf.open() as d:
        d.new_page()
        try:
            m.cleaned_copy(d, [(0, None)], dest)
            raise AssertionError("last page")
        except ValueError:
            pass
        for i in range(299):
            d.new_page()
        assert sum(m.cleanup_hint(p) == (p.number,None) for p in d) == 300
    for lang in m.UI_LANGUAGES:
        settings = m.QSettings(str(root/(lang+".ini")), m.QSettings.Format.IniFormat)
        settings.setValue("view/language", lang)
        with patch.object(m, "QSettings", return_value=settings):
            w = m.Window()
            w.open_path(original)
            w.error = lambda msg: (_ for _ in ()).throw(AssertionError(msg))
            for key in keys:
                assert w.ui(key) and (lang=="de" or key in w.ui_words), (lang,key)
            assert "123" in w.ui_format(keys[2], 123)
            commands = dict(next(group for name,group in w.groups if name=="Werkzeuge"))
            with patch.object(m.QDialog,"exec",return_value=0), patch.object(
                    m.QInputDialog,"getDouble",return_value=(5,False)), patch.object(
                    w,"output_path") as out, patch.object(m.QFileDialog,"getExistingDirectory") as path:
                for k in (0,3,4):
                    commands[keys[k]]()
                assert not out.called and not path.called
            with patch.object(w.current.doc.__class__, "needs_pass", new_callable=PropertyMock,return_value=True), patch.object(w,"error") as warning:
                for k in (0,3,4):
                    commands[keys[k]]()
                assert warning.call_count == 3
            small,clean = root/"small.pdf",root/"clean.pdf"
            def choose(dlg):
                cleaning = dlg.windowTitle() == w.ui(keys[4])
                assert cleaning or dlg.windowTitle() == w.ui(keys[3])
                box = dlg.findChild(m.QCheckBox)
                lst = dlg.findChild(m.QListWidget)
                assert lst.count() == 2 and box.isChecked() != cleaning
                assert any(not label.pixmap().isNull() for label in dlg.findChildren(m.QLabel))
                box.click()
                lst.setCurrentRow(1)
                if not cleaning:
                    lst.item(1).setCheckState(m.Qt.CheckState.Checked)
                return 1
            with patch.object(m.QMessageBox,"information") as info, patch.object(
                    m.QInputDialog,"getDouble",return_value=(0.5, True)), patch.object(
                    m.QFileDialog,"getExistingDirectory",return_value=temp), patch.object(
                    m.QDialog,"exec",choose), patch.object(w,"output_path",side_effect=[small,clean]):
                commands[keys[0]]()
                commands[keys[3]]()
                folder = Path(info.call_args.args[2])
                commands[keys[4]]()
                assert info.call_count == 3
            with pdf.open(small) as d:
                assert small.stat().st_size <= 500000 and len(d)==3
                assert "Sample" in d[0].get_text()
                page = d[2]
                assert page.first_widget.field_value == "Preserved"
            assert len(list(folder.iterdir())) == 1
            image = pdf.Pixmap(str(next(folder.iterdir())))
            assert image.width >= 790 and image.height >= 790
            with pdf.open(clean) as d:
                assert len(d)==2 and "Sample" in d[0].get_text()
                assert d[0].rect.width < 400 and d[0].rotation==90
                page = d[1]
                assert page.first_widget.field_value=="Preserved"
            assert original.read_bytes()==before and not w.current.changed
            w.thumbnails.stop()
            w.current.doc.close()
            w.hide()
            w.deleteLater()
            app.processEvents()
            print("PASS", lang, flush=True)
