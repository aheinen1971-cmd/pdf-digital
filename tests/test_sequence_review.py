# SPDX-License-Identifier: AGPL-3.0-only
import os, tempfile, json
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
os.environ["QT_QPA_PLATFORM"]="offscreen"
import pdf_werkbank as m
import document_review as d
from PySide6.QtWidgets import QApplication,QListWidget,QDialog
from PySide6.QtCore import QSettings

def fake(*texts):
    return [SimpleNamespace(get_text=lambda *a, t=t, **k:t) for t in texts]

if __name__=="__main__":
    app=QApplication([])
    words=json.loads((Path(__file__).resolve().parents[1]/"ui_languages.json").read_text("utf8"))
    terms="Frist;deadline;échéance;plazo;termijn;scadenza;prazo;termin;termín;frist;tidsfrist;frist;määräaika;vade;строк;προθεσμία;期限;기한;المهلة;מועד".split(";")
    assert len(m.UI_LANGUAGES)==len(terms)==20
    with tempfile.TemporaryDirectory() as td:
        for lang,label,term in zip(["de",*words],d._PAGE_LABELS,terms):
            doc=fake(f"{label} 1 / 3",f"{term} 14.06.2027\n{label} 3 / 3")
            assert d.check_sequence(doc)==([(1,"2")],[(1,term+" 14.06.2027")]),lang
            settings=QSettings(td+"/"+lang+".ini",QSettings.Format.IniFormat)
            settings.setValue("view/language",lang)
            def examine(dialog):
                result=dialog.findChild(QListWidget)
                assert result.count()==2
                for key,val in zip(["Vollständigkeit und Fristen","Mögliche Seitenlücke","Mögliche Frist"],
                                  [dialog.windowTitle(),result.item(0).text(),result.item(1).text()]):
                    assert val.startswith(key if lang=="de" else words[lang][key]),(lang,val)
                return 1
            with patch.object(m,"QSettings",return_value=settings):
                win=m.Window()
                with patch.object(m.Window,"current",SimpleNamespace(doc=doc)),patch.object(QDialog,"exec",examine),patch.object(win,"go_page") as jump:
                    win.check_sequence()
                    jump.assert_called_once_with(1)
                win.deleteLater()
                app.processEvents()
    with d.pdf.open() as pdf:
        for n in (1,3):
            pdf.new_page().insert_text((50,80),f"Fällig 15.01.2027\nSeite {n} von 5")
        gaps,dates=d.check_sequence(pdf)
        assert gaps==[(1,"2"),(1,"4–5")] and len(dates)==2
        assert d.check_sequence(pdf,lambda n:False) is None
    for pages in [("01/2027",),("1/4","3/6"),("3/4","2/4"),("1/2","2/2"),("2027-01-01",""),("1/3","","3/3")]:
        assert d.check_sequence(fake(*pages))==([],[])
    print("PASS 20 languages, dialogs, jumps, PDF text, cancellation, negative cases")
