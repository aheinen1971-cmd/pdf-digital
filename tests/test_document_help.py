"""Offline fixtures, no personal documents, settings or network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import socket
import pymupdf as pdf
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog, QListWidget, QCheckBox
import pdf_werkbank as m
from assistants import invoice_matcher, form_guidance, text_changes, change_summary

app = QApplication.instance() or QApplication([])
catalog = json.loads(Path(m.__file__).with_name("ui_languages.json").read_bytes())
scan = invoice_matcher(catalog)
assert not list(scan("Zwischensumme: 8\nFällig am:\nGesamtbetrag: offen\nRechnungsnummer:"))
assert len(list(scan("Zahlbar bis 01.04.2030\nFällig am 03.04.2030"))) == 2

def widget(page, name, kind, y, flags=0):
    field = pdf.Widget()
    field.field_type = kind
    field.field_name = name
    field.field_flags = flags
    field.rect = pdf.Rect(45, y, 150, y+20)
    if kind == pdf.PDF_WIDGET_TYPE_COMBOBOX:
        field.choice_values = ["West", "Ost"]
    if kind == pdf.PDF_WIDGET_TYPE_TEXT:
        field.field_value = "PRIVATE-VALUE"
    page.add_widget(field)

with TemporaryDirectory() as tmp, patch.object(socket.socket, 'connect', side_effect=AssertionError):
    path = Path(tmp)/"invoice.pdf"
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 60), "Invoice number: A123\nInvoice date: 2026-03-01\nPayee: Example GmbH\nTotal amount: 125.30 EUR")
        page = doc.new_page()
        page.insert_text((40, 50), "Due date: 2026-04-04")
        widget(page, "Birth date", pdf.PDF_WIDGET_TYPE_TEXT, 80, 2)
        widget(page, "Yes", pdf.PDF_WIDGET_TYPE_CHECKBOX, 120)
        widget(page, "Area", pdf.PDF_WIDGET_TYPE_COMBOBOX, 160)
        widget(page, "Locked", pdf.PDF_WIDGET_TYPE_TEXT, 200, 1)
        widget(page, "Sign", pdf.PDF_WIDGET_TYPE_SIGNATURE, 240)
        widget(page, "E-Mail", pdf.PDF_WIDGET_TYPE_TEXT, 340)
        widget(page, "PLZ", pdf.PDF_WIDGET_TYPE_TEXT, 380)
        page.insert_text((40, 300), "Name")
        page.draw_line((90, 300), (240, 300))
        doc.save(path)
    original = path.read_bytes()
    with pdf.open() as newer:
        newer.new_page().insert_text((40,60), "Invoice number: A123\nInvoice date: 2026-03-01\nPayee: Example GmbH\nTotal amount: 175.30 EUR")
        for code in m.UI_LANGUAGES:
            prefs = QSettings(str(Path(tmp)/(code+".ini")), QSettings.IniFormat)
            prefs.setValue("view/language", code)
            with patch.object(m, "QSettings", return_value=prefs):
                w = m.Window()
            w.open_path(str(path))
            app.processEvents()
            tr = w.ui
            for key, value in zip(("Rechnungsnummer","Rechnungsdatum","Zahlungsempfänger","Gesamtbetrag","Fällig am"),
                                  ("INV-1","2026-03-12","ABC","1.239,00 EUR","2026-04-01")):
                line = tr(key) + ": " + value
                assert list(scan(line)) == [(key, line)], (code, key, line)
            def invoice(dialog):
                items = dialog.findChild(QListWidget)
                lines = [items.item(i).text() for i in range(items.count())]
                assert len(lines)==5 and tr("Fällig am") in lines[-1], (code, lines)
                assert "125.30 EUR" in lines[3] and "Example GmbH" in lines[2]
                items.setCurrentRow(4)
                return 1
            with patch.object(QDialog, "exec", invoice):
                w.invoice_assistant()
            assert w.current.page == 1
            def form(dialog):
                items = dialog.findChild(QListWidget)
                lines = [items.item(i).text() for i in range(items.count())]
                assert len(lines)==7 and tr("Pflichtfeld") in lines[0], (code, lines)
                assert tr("Gib das Datum im angegebenen Format ein.") in lines[0]
                assert tr("Nur ankreuzen, wenn die Aussage zutrifft.") in lines[1]
                assert "West" in lines[2] and tr("Hier ist eine Unterschrift vorgesehen.") in lines[3]
                assert tr("Gib eine vollständige E-Mail-Adresse ein.") in lines[4]
                assert tr("Gib die Postleitzahl der Anschrift ein.") in lines[5]
                assert "Name" in lines[6] and "PRIVATE-VALUE" not in str(lines)
                return 1
            with patch.object(QDialog, "exec", form):
                w.form_help()
            doc = w.current.doc
            dialog = m.CompareDialog(w, doc, newer, ("a","b"), [(0,0,"replace"),(1,None,"delete")])
            toggle = dialog.findChild(QCheckBox,"showTextChanges")
            toggle.click()
            assert not dialog.diff_text.isHidden()
            result = dialog.diff_text.toPlainText()
            assert all(x in result for x in (tr("Vorher"),tr("Nachher"),tr("Zahlen geändert"),"125.30","175.30")), result
            dialog.pages.setCurrentIndex(1)
            assert "2026-04-04" in dialog.diff_text.toPlainText()
            assert not change_summary(text_changes(doc[0],doc[0]),tr)
            report = Path(tmp) / (code + ".txt")
            with patch.object(m.QFileDialog, "getSaveFileName", return_value=(str(report), "")):
                dialog.save_report()
            contents = report.read_text(encoding="utf8")
            assert tr("Vorher") in contents and "125.30" in contents and "175.30" in contents
            dialog.close()
            assert path.read_bytes()==original and not w.current.changed
            if code == "de":
                edge = Path(tmp)/"scan.pdf"
                with pdf.open() as blank:
                    blank.new_page()
                    raster = doc[0].get_pixmap()
                    blank.new_page().insert_image(blank[0].rect, pixmap=raster)
                    blank.save(edge)
                w.open_path(str(edge))
                with patch.object(m.QMessageBox, "information") as info:
                    w.invoice_assistant()
                    info.assert_called_once()
                    assert "OCR" in info.call_args.args[2]
                w.close_tab(w.sessions.index(w.current))
                long_file = Path(tmp)/"long.pdf"
                with pdf.open() as batch:
                    for n in range(300):
                        batch.new_page().insert_text((40,60), "Invoice number: A" + str(n))
                    batch.save(long_file)
                w.open_path(str(long_file))
                with patch.object(m.QProgressDialog, "wasCanceled", side_effect=[False]*10+[True]), patch.object(QDialog, "exec") as show:
                    w.invoice_assistant()
                    show.assert_not_called()
                def full(dialog):
                    assert dialog.findChild(QListWidget).count()==300
                    return 0
                with patch.object(QDialog, "exec", full):
                    w.invoice_assistant()
                w.close_tab(w.sessions.index(w.current))
            w.close_tab(0)
            w.close()
            app.processEvents()
            print("PASS",code)
