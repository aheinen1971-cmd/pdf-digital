from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtWidgets import QApplication, QMessageBox as Box
from PySide6.QtCore import QSettings
import pymupdf as pdf
import recovery
import pdf_werkbank as m
app=QApplication.instance() or QApplication([])
with TemporaryDirectory() as tmp:
    base=Path(tmp)
    src=base/'Ü 日本.pdf'
    with pdf.open() as doc:
        for i in range(300):doc.new_page()
        doc.save(src)
    original=src.read_bytes()
    for lang in m.UI_LANGUAGES:
        root=base/lang
        q=QSettings(str(base/(lang+'.ini')),QSettings.IniFormat)
        q.setValue('view/language',lang)
        def window():
            with patch.object(m,'QSettings',return_value=q):
                w=m.Window()
            assert w.ui_language==lang
            return w
        a=window()
        a.start_recovery(root)
        session=a.open_path(str(src))
        session.doc[0].insert_text((60,60),'first')
        a.changed()
        rec=a.recovery
        manifest=rec.folder/'tabs.json'
        before=manifest.read_bytes()
        first=rec.folder/rec.records(rec.folder)[0]['snapshot']
        data=first.read_bytes()
        session.doc[0].insert_text((60,90),'second')
        session.recovery_dirty=True
        def fail(path,data):
            if path==manifest:raise OSError('simulated full disk')
            atomic(path,data)
        atomic=recovery.atomic_write
        with patch.object(recovery,'atomic_write',side_effect=fail):
            for _ in range(3):
                assert not a.write_recovery()
                assert list(rec.folder.glob('*.pdf')) == [first]
        assert session.recovery_dirty and before==manifest.read_bytes() and first.read_bytes()==data
        assert a.write_recovery() and not first.exists() and len(list(rec.folder.glob('*.pdf')))==1
        rec.lock.unlock()
        a.recovery=None
        session.changed=False
        a.close()
        if not session.doc.is_closed:
            session.doc.close()
        b=window()
        with patch.object(Box,'question',return_value=Box.No) as ask,patch.object(Box,'warning',return_value=Box.Cancel) as warn:
            b.start_recovery(root)
        assert warn.call_count==ask.call_count==1 and manifest.exists()
        summary, preview = ask.call_args.args[2].split("\n\n", 1)
        assert summary.count('1')==2
        assert src.name in preview and str(base) not in preview
        assert preview.endswith(' 1')
        if lang!='de':assert 'Ungespeicherte' not in warn.call_args.args[2] and 'Offene PDFs' not in ask.call_args.args[2]
        b.close()
        c=window()
        with patch.object(Box,'question',return_value=Box.Yes):
            c.start_recovery(root)
        assert c.current.changed and len(c.current.doc)==300
        assert 'second' in c.current.doc[0].get_text() and src.read_bytes()==original
        c.current.changed=False
        restored=c.current.doc
        c.close()
        if not restored.is_closed:
            restored.close()
        assert not list(root.iterdir())
        print('PASS',lang,flush=True)
