"""Local OCR checkpoints and explicit personal vocabulary; no document paths."""
import hashlib
import json
from datetime import datetime, timezone

KEY = 'ocr/review-checkpoints-v1'
WORDS_KEY = 'ocr/personal-words-v1'

def vocabulary_rows(rows):
    """Validate and normalize bounded, language-separated local vocabulary."""
    import unicodedata
    from ocr_languages import LANGUAGES
    if not isinstance(rows, dict) or len(rows) > 200:
        raise ValueError('Invalid vocabulary')
    result = {}
    for language, words in rows.items():
        if not isinstance(language, str) or not language or len(language) > 200 or any(c not in LANGUAGES for c in language.split('+')):
            raise ValueError('Invalid OCR language')
        if not isinstance(words, list) or len(words) > 10000:
            raise ValueError('Invalid vocabulary')
        key = '+'.join(sorted(set(language.split('+'))))
        values = set(result.get(key, []))
        for word in words:
            if not isinstance(word, str):
                raise ValueError('Invalid word')
            word = unicodedata.normalize('NFC', word.strip())
            if not word or len(word) > 200 or any(unicodedata.category(c).startswith('C') for c in word):
                raise ValueError('Invalid word')
            values.add(word)
        if len(values) > 10000:
            raise ValueError('Vocabulary full')
        result[key] = sorted(values)
    if len(json.dumps(result, ensure_ascii=False)) > 2000000:
        raise ValueError('Vocabulary full')
    return result

def load_vocabulary():
    raw = settings().value(WORDS_KEY, '{}', str)
    if len(raw) > 2000000:
        raise ValueError('Vocabulary full')
    return vocabulary_rows(json.loads(raw))

def save_vocabulary(rows):
    rows = vocabulary_rows(rows)
    s = settings(); before = s.value(WORDS_KEY, '{}', str)
    s.setValue(WORDS_KEY, json.dumps(rows, ensure_ascii=False)); s.sync()
    if s.status() != s.Status.NoError:
        s.setValue(WORDS_KEY, before); s.sync()
        raise OSError('Vocabulary storage failed')
    return rows

def import_vocabulary(path):
    """Read a bounded JSON backup; no pickle, executable data, or network."""
    with open(path, 'rb') as stream:
        raw = stream.read(2000001)
    if len(raw) > 2000000:
        raise ValueError('Backup too large')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise ValueError('Duplicate key')
            result[key] = value
        return result
    data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)
    if not isinstance(data, dict) or set(data) != {'format','version','languages'} or data['format'] != 'pdf-digital-vocabulary' or type(data['version']) is not int or data['version'] != 1:
        raise ValueError('Invalid backup')
    return vocabulary_rows(data['languages'])

def merge_vocabulary(existing, incoming):
    result = vocabulary_rows(existing)
    incoming = vocabulary_rows(incoming)
    added = duplicate = 0
    for language, words in incoming.items():
        old = set(result.get(language, [])); new = set(words)
        added += len(new-old); duplicate += len(new & old)
        result[language] = sorted(old | new)
    return vocabulary_rows(result), added, duplicate

def export_vocabulary(path, rows):
    from PySide6.QtCore import QSaveFile, QIODevice
    raw = json.dumps(dict(format='pdf-digital-vocabulary', version=1, languages=vocabulary_rows(rows)), ensure_ascii=False, indent=2).encode('utf-8')
    if len(raw) > 2000000: raise ValueError('Backup too large')
    target = QSaveFile(str(path))
    if not target.open(QIODevice.OpenModeFlag.WriteOnly): raise OSError('Cannot write backup')
    if target.write(raw) != len(raw):
        target.cancelWriting(); raise OSError('Incomplete backup')
    if not target.commit(): raise OSError('Cannot commit backup')

def show_vocabulary(parent, language='eng'):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QComboBox,QLineEdit,QListWidget,
        QPushButton,QDialogButtonBox,QInputDialog,QMessageBox,QFileDialog,QLabel,QPlainTextEdit)
    from ocr_languages import LANGUAGES
    tr=parent.ui
    error='Das persönliche Wörterbuch konnte nicht gelesen oder gespeichert werden.'
    try: rows=load_vocabulary()
    except (ValueError,OSError,TypeError):parent.error(tr(error));return
    dialog=QDialog(parent);dialog.setWindowTitle(tr('Wörterbuch verwalten'));dialog.setLayoutDirection(parent.layoutDirection());dialog.resize(720,550)
    layout=QVBoxLayout(dialog);languages=QComboBox();languages.setObjectName('dictionaryLanguage');layout.addWidget(languages)
    search=QLineEdit();search.setPlaceholderText(tr('Suchen'));search.setObjectName('dictionarySearch');layout.addWidget(search)
    listing=QListWidget();listing.setObjectName('dictionaryWords');layout.addWidget(listing)
    actions=QHBoxLayout();layout.addLayout(actions)
    buttons={}
    history=[]
    for key in ('Bearbeiten','Löschen','Rückgängig','Wörterbuch exportieren','Wörterbuch importieren'):
        button=QPushButton(tr(key));buttons[key]=button;actions.addWidget(button)
    buttons['Rückgängig'].setEnabled(False)
    buttons['Rückgängig'].setToolTip(tr('Änderungen in diesem Fenster rückgängig machen.'))
    def commit(before,after):
        nonlocal rows
        rows=save_vocabulary(after)
        if rows!=before:
            history.append((before,rows))
            # Keep memory bounded even for large imported dictionaries.
            while len(history)>20 or sum(len(json.dumps(a))+len(json.dumps(b)) for a,b in history)>4000000:
                if len(history)==1:break
                history.pop(0)
        buttons['Rückgängig'].setEnabled(bool(history))
    def undo():
        nonlocal rows
        if not history:return
        try:
            before,after=history[-1]
            if load_vocabulary()!=after:
                parent.error(tr('Das Wörterbuch wurde inzwischen geändert. Rückgängig wurde nicht ausgeführt.'));return
            rows=save_vocabulary(before);history.pop();buttons['Rückgängig'].setEnabled(bool(history));language_list(languages.currentData())
        except (ValueError,OSError,TypeError):parent.error(tr(error))
    def fill():
        old=listing.currentItem().text() if listing.currentItem() else None
        listing.clear();needle=search.text().casefold()
        for word in rows.get(languages.currentData(),[]):
            if needle in word.casefold():listing.addItem(word)
        for i in range(listing.count()):
            if listing.item(i).text()==old:listing.setCurrentRow(i);break
        selected()
    def language_list(preferred):
        languages.blockSignals(True);languages.clear()
        for code in sorted(set(rows)|{preferred}):
            languages.addItem(' + '.join(LANGUAGES.get(c,c) for c in code.split('+')),code)
        languages.setCurrentIndex(languages.findData(preferred));languages.blockSignals(False);fill()
    def selected():
        for key in ('Bearbeiten','Löschen'):buttons[key].setEnabled(listing.currentItem() is not None)
    def change(remove=False):
        nonlocal rows
        if listing.currentItem() is None:return
        word=listing.currentItem().text();lang=languages.currentData()
        if remove:
            prompt=QMessageBox(dialog);prompt.setWindowTitle(tr('Löschen'));prompt.setTextFormat(Qt.TextFormat.PlainText)
            prompt.setText(tr('Ausgewähltes Wort löschen?')+'\n'+word)
            yes=prompt.addButton(tr('Ja'),QMessageBox.ButtonRole.YesRole);no=prompt.addButton(tr('Nein'),QMessageBox.ButtonRole.NoRole)
            prompt.setDefaultButton(no);prompt.setEscapeButton(no);prompt.exec()
            if prompt.clickedButton() is not yes:return
            replacement=None
        else:
            prompt=QInputDialog(dialog);prompt.setWindowTitle(tr('Bearbeiten'));prompt.setLabelText(tr('Wort'));prompt.setTextValue(word)
            prompt.setOkButtonText(tr('Übernehmen'));prompt.setCancelButtonText(tr('Abbrechen'))
            if prompt.exec()!=QDialog.DialogCode.Accepted:return
            replacement=prompt.textValue()
        try:
            latest=load_vocabulary();values=set(latest.get(lang,[]));values.discard(word)
            if replacement is not None:values.add(replacement)
            before={k:list(v) for k,v in latest.items()}
            latest[lang]=list(values);commit(before,latest);fill()
        except (ValueError,OSError,TypeError):parent.error(tr(error))
    def export():
        path,_=QFileDialog.getSaveFileName(dialog,tr('Wörterbuch exportieren'),'PDF-Digital-Woerterbuch.json','JSON (*.json)')
        if not path:return
        try:export_vocabulary(path,load_vocabulary())
        except (ValueError,OSError,TypeError):parent.error(tr(error))
    def import_file():
        nonlocal rows
        path,_=QFileDialog.getOpenFileName(dialog,tr('Wörterbuch importieren'),'','JSON (*.json)')
        if not path:return
        try:
            incoming=import_vocabulary(path);merged,added,duplicates=merge_vocabulary(load_vocabulary(),incoming)
            preview=QDialog(dialog);preview.setWindowTitle(tr('Wörterbuch importieren'));preview.setLayoutDirection(dialog.layoutDirection());preview.resize(640,480)
            box=QVBoxLayout(preview);box.addWidget(QLabel(tr('{0} neue Wörter, {1} bereits vorhanden.').format(added,duplicates)))
            text=QPlainTextEdit();text.setReadOnly(True);text.setPlainText('\n\n'.join(' + '.join(LANGUAGES[c] for c in code.split('+'))+'\n'+', '.join(words) for code,words in incoming.items()));box.addWidget(text)
            controls=QDialogButtonBox();yes=controls.addButton(tr('Übernehmen'),QDialogButtonBox.ButtonRole.AcceptRole);no=controls.addButton(tr('Abbrechen'),QDialogButtonBox.ButtonRole.RejectRole)
            yes.setAutoDefault(False);no.setDefault(True);controls.accepted.connect(preview.accept);controls.rejected.connect(preview.reject);box.addWidget(controls)
            if preview.exec()!=QDialog.DialogCode.Accepted:return
            before=load_vocabulary();commit(before,merge_vocabulary(before,incoming)[0]);language_list(languages.currentData())
        except (ValueError,OSError,TypeError,UnicodeError):parent.error(tr(error))
    buttons['Bearbeiten'].clicked.connect(lambda:change(False));buttons['Löschen'].clicked.connect(lambda:change(True))
    buttons['Rückgängig'].clicked.connect(undo)
    buttons['Wörterbuch exportieren'].clicked.connect(export);buttons['Wörterbuch importieren'].clicked.connect(import_file)
    search.textChanged.connect(fill);languages.currentIndexChanged.connect(fill);listing.currentRowChanged.connect(selected)
    close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);close.button(QDialogButtonBox.StandardButton.Close).setText(tr('Schließen'));close.rejected.connect(dialog.reject);layout.addWidget(close)
    language_list('+'.join(sorted(set(language.split('+')))))
    dialog.exec()

def personal_words(language, word=None, remember=None):
    """Explicit, local, language-specific vocabulary; never edits OCR or scores.

    Preserve case and punctuation: accepting one spelling must not approve a
    different one. NFC only joins equivalent Unicode representations.
    """
    import unicodedata
    s = settings()
    before = s.value(WORDS_KEY, '{}', str)
    if len(before) > 2000000:
        raise ValueError('Vocabulary too large')
    rows = json.loads(before)
    if not isinstance(rows, dict) or len(rows) > 200:
        raise ValueError('Invalid vocabulary')
    for key, values in rows.items():
        if not isinstance(key, str) or len(key) > 200 or not isinstance(values, list) or len(values) > 10000:
            raise ValueError('Invalid vocabulary')
        if any(not isinstance(v, str) or not v.strip() or len(v) > 200 for v in values):
            raise ValueError('Invalid vocabulary')
    key = '+'.join(sorted(set(language.split('+'))))
    values = set(rows.get(key, []))
    if remember is None:
        return values
    word = unicodedata.normalize('NFC', word.strip())
    if not word or len(word) > 200 or any(unicodedata.category(c).startswith('C') for c in word):
        raise ValueError('Invalid vocabulary word')
    if remember:
        values.add(word)
    else:
        values.discard(word)
    if len(values) > 10000:
        raise ValueError('Vocabulary full')
    rows[key] = sorted(values)
    raw = json.dumps(rows, ensure_ascii=False)
    if len(raw) > 2000000:
        raise ValueError('Vocabulary full')
    s.setValue(WORDS_KEY, raw)
    s.sync()
    if s.status() != s.Status.NoError:
        s.setValue(WORDS_KEY, before)
        s.sync()
        raise OSError('Vocabulary storage failed')
    return values

def document_key(doc):
    return hashlib.sha256(doc.tobytes(no_new_id=True)).hexdigest()

def word_key(words, language):
    # Line metadata is only for reading context. Keep 1.90 review checkpoints
    # valid when the actual recognized words, boxes and scores are unchanged.
    identity=[{key:word[key] for key in ('text','score','box')} for word in words]
    return hashlib.sha256(json.dumps([language, identity],sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def settings():
    from PySide6.QtCore import QSettings
    return QSettings('PDF Werkbank','PDF Werkbank')

def read():
    raw=settings().value(KEY,'[]',str)
    if len(raw)>2000000:raise ValueError('Invalid review data')
    rows=json.loads(raw)
    if not isinstance(rows,list) or len(rows)>100:raise ValueError('Invalid review data')
    for r in rows:
        if not isinstance(r,dict) or set(r) not in ({'doc','page','words','language','scores','reviewed','threshold','position'}, {'doc','page','words','language','scores','reviewed','threshold','position','saved_at'}):raise ValueError('Invalid review data')
        if any(not isinstance(r[k],str) or len(r[k])!=64 or any(c not in '0123456789abcdef' for c in r[k]) for k in ('doc','words')):raise ValueError('Invalid review data')
        if type(r['page']) is not int or not 0<=r['page']<100000:raise ValueError('Invalid review data')
        if not isinstance(r['language'],str) or len(r['language'])>200:raise ValueError('Invalid review data')
        if 'saved_at' in r:
            if not isinstance(r['saved_at'],str) or len(r['saved_at'])>40:raise ValueError('Invalid review date')
            date=datetime.fromisoformat(r['saved_at'])
            if date.tzinfo is None:raise ValueError('Invalid review date')
        scores=r['scores'];ids=r['reviewed']
        if not isinstance(scores,list) or len(scores)>50000 or any(type(x) not in (int,float) or not 0<=x<=100 for x in scores):raise ValueError('Invalid review data')
        if not isinstance(ids,list) or len(ids)>len(scores) or any(type(x) is not int or not 0<=x<len(scores) for x in ids) or len(set(ids))!=len(ids):raise ValueError('Invalid review data')
        if type(r['threshold']) is not int or not 0<=r['threshold']<=100 or type(r['position']) is not int or not -1<=r['position']<max(1,len(scores)):raise ValueError('Invalid review data')
    return rows

def write(record,remove=False):
    s=settings();before=s.value(KEY,'[]',str)
    rows=[r for r in read() if (r['doc'],r['page'],r['language'])!=(record['doc'],record['page'],record['language'])]
    if not remove:rows.append(dict(record,saved_at=datetime.now(timezone.utc).isoformat(timespec='seconds')))
    raw=json.dumps(rows[-100:],separators=(',',':'))
    if len(raw)>2000000:raise ValueError('Review storage full')
    s.setValue(KEY,raw);s.sync()
    if s.status()!=s.Status.NoError:
        s.setValue(KEY,before);s.sync();raise OSError('Review storage failed')

def next_pending_record(parent,doc,current):
    """Only recorded, matching pages count as pending; unknown pages are not completed."""
    records=read()+list(getattr(parent,'_ocr_review_memory',{}).values())
    key=document_key(doc)
    matched={r['page']:r for r in records if r['doc']==key and 0<=r['page']<len(doc)}
    for offset in range(1,len(doc)+1):
        page=(current+offset)%len(doc);r=matched.get(page)
        if r and any(score<r['threshold'] and i not in r['reviewed'] for i,score in enumerate(r['scores'])):return r
    return None


def summary(parent,doc):
    """Ask only when OCR review metadata exists; current document hash is mandatory."""
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QDialogButtonBox,QPushButton
    tr=parent.ui
    problem=False
    try:rows=read()
    except (ValueError,OSError,TypeError):rows=[];problem=True
    rows+=list(getattr(parent,'_ocr_review_memory',{}).values())
    if not rows and not problem:return True
    key=document_key(doc);matched={r['page']:r for r in rows if r['doc']==key}
    dialog=QDialog(parent);dialog.setWindowTitle(tr('OCR-Prüfübersicht'));dialog.setLayoutDirection(parent.layoutDirection())
    dialog.resize(650,480);layout=QVBoxLayout(dialog)
    note=QLabel(tr('Nur bestätigte Wortprüfungen zählen. Geänderte Dokumente müssen erneut geprüft werden. Speichern bleibt möglich.'))
    note.setWordWrap(True);layout.addWidget(note)
    if problem:
        error=QLabel(tr('Prüfstand konnte nicht gelesen oder gespeichert werden.'));error.setWordWrap(True);layout.addWidget(error)
    table=QTableWidget(len(doc),5);table.setHorizontalHeaderLabels([tr('Seite'),tr('Geprüft'),tr('Offen'),tr('Prüfwert unter'),tr('OCR-Sprache')]);layout.addWidget(table)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    for page in range(len(doc)):
        r=matched.get(page);done=total=0
        if r:
            visible={i for i,s in enumerate(r['scores']) if s<r['threshold']}
            total=len(visible);done=len(visible.intersection(r['reviewed']))
        from ocr_languages import LANGUAGES
        language=' + '.join(LANGUAGES.get(code,code) for code in r['language'].split('+')) if r else '—'
        for col,value in enumerate([str(page+1),tr('{0} von {1} geprüft').format(done,total) if r else tr('Nicht geprüft'),str(total-done) if r else '—',str(r['threshold']) if r else '—',language]):
            table.setItem(page,col,QTableWidgetItem(value))
    table.resizeColumnsToContents()
    jump=QPushButton(tr('Zur offenen Stelle'));jump.setObjectName('openReviewItem');layout.addWidget(jump)
    def selected():
        r=matched.get(table.currentRow())
        return r if r and any(score<r['threshold'] and i not in r['reviewed'] for i,score in enumerate(r['scores'])) else None
    jump.setEnabled(False)
    table.currentCellChanged.connect(lambda *_: jump.setEnabled(selected() is not None))
    def navigate():
        r=selected()
        if r is None:return
        dialog.reject()
        open_record(parent,doc,r,first_open=True)
    next_page=QPushButton(tr('Nächste Seite mit offenen Prüfungen'));next_page.setObjectName('nextPendingPage');layout.addWidget(next_page)
    next_page.setEnabled(any(any(v<r['threshold'] and i not in r['reviewed'] for i,v in enumerate(r['scores'])) for r in matched.values()))
    def navigate_next():
        try:
            r=next_pending_record(parent,doc,table.currentRow())
            if r:
                table.setCurrentCell(r['page'],0)
                dialog.reject();open_record(parent,doc,r,first_open=True)
        except (ValueError,OSError,TypeError):parent.error(tr('Prüfstand konnte nicht gelesen oder gespeichert werden.'))
    next_page.clicked.connect(navigate_next)
    jump.clicked.connect(navigate)
    table.cellDoubleClicked.connect(lambda *_: navigate())
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Save).setText(tr('Speichern'))
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr('Abbrechen'))
    buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
    return dialog.exec()==QDialog.DialogCode.Accepted


def open_record(parent,doc,record,first_open=False):
    """Re-recognize and require both document and recognition identity before resuming."""
    from pathlib import Path
    from ocr_confidence import show_review
    if record['doc']!=document_key(doc) or not 0<=record['page']<len(doc):
        parent.error(parent.ui('Kein passender Prüfstand. Dokument oder Erkennung können verändert sein.'))
        return
    show_review(parent,doc[record['page']],record['language'],Path(__file__).with_name('tessdata'),
                resume_record=record,first_open=first_open)


def checkpoints(parent,doc):
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QPushButton,QDialogButtonBox,QCheckBox
    tr=parent.ui;key=document_key(doc)
    dialog=QDialog(parent);dialog.setWindowTitle(tr('Gespeicherte Prüfstände'));dialog.setLayoutDirection(parent.layoutDirection());dialog.resize(800,500)
    layout=QVBoxLayout(dialog)
    note=QLabel(tr('Öffnen ist nur für das unveränderte aktuelle Dokument möglich. Alte Prüfstände lassen sich löschen. Es werden keine Dateinamen oder Texte gespeichert.'));note.setWordWrap(True);layout.addWidget(note)
    table=QTableWidget(0,5);table.setObjectName('checkpoints');table.setHorizontalHeaderLabels([tr('Seite'),tr('Geprüft'),tr('OCR-Sprache'),tr('Gespeichert am'),tr('Aktuelles Dokument')]);table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers);layout.addWidget(table)
    current_only=QCheckBox(tr('Nur aktuelles Dokument'));current_only.setObjectName('currentDocumentOnly');layout.insertWidget(1,current_only)
    pending_only=QCheckBox(tr('Nur offene Prüfungen'));pending_only.setObjectName('pendingReviewsOnly');layout.insertWidget(2,pending_only)
    rows=[]
    def refresh():
        old=selected()
        rows[:]=[r for r in reversed(read()) if (not current_only.isChecked() or r['doc']==key) and (not pending_only.isChecked() or any(value<r['threshold'] and i not in r['reviewed'] for i,value in enumerate(r['scores'])))]
        table.blockSignals(True);table.clearContents();table.setRowCount(len(rows))
        table.setCurrentCell(-1,-1)
        for n,r in enumerate(rows):
            visible={i for i,s in enumerate(r['scores']) if s<r['threshold']}
            date=datetime.fromisoformat(r['saved_at']).astimezone().strftime('%Y-%m-%d %H:%M:%S') if r.get('saved_at') else '—'
            values=[str(r['page']+1),tr('{0} von {1} geprüft').format(len(visible.intersection(r['reviewed'])),len(visible)),r['language'],date,'✓' if r['doc']==key else '—']
            for col,value in enumerate(values):table.setItem(n,col,QTableWidgetItem(value))
        if old:
            index=next((i for i,r in enumerate(rows) if (r['doc'],r['page'],r['language'])==(old['doc'],old['page'],old['language'])),-1)
            if index>=0:table.setCurrentCell(index,0)
        table.blockSignals(False);table.resizeColumnsToContents();update()
    opening=QPushButton(tr('Prüfung fortsetzen'));opening.setObjectName('openCheckpoint');layout.addWidget(opening)
    deleting=QPushButton(tr('Prüfstand löschen'));deleting.setObjectName('deleteCheckpoint');layout.addWidget(deleting)
    def selected():return rows[table.currentRow()] if 0<=table.currentRow()<len(rows) else None
    def update(*_):
        r=selected();opening.setEnabled(bool(r and r['doc']==key and r['page']<len(doc)));deleting.setEnabled(r is not None)
    def action(remove=False):
        r=selected()
        if not r:return
        try:
            if remove:write(r,remove=True);refresh()
            elif r['doc']==key:
                open_record(parent,doc,r)
        except (ValueError,OSError,TypeError):parent.error(tr('Prüfstand konnte nicht gelesen oder gespeichert werden.'))
    opening.clicked.connect(lambda:action());deleting.clicked.connect(lambda:action(True));table.cellDoubleClicked.connect(lambda *_:action());table.currentCellChanged.connect(update)
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr('Schließen'));buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
    current_only.toggled.connect(refresh);pending_only.toggled.connect(refresh)
    refresh();dialog.exec()


def compare_corrections(parent,doc,edits):
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QTableWidget,QTableWidgetItem,QDialogButtonBox,QHeaderView,QLabel,QScrollArea,QPushButton,QHBoxLayout
    from PySide6.QtGui import QPixmap,QImage
    from PySide6.QtCore import Qt
    import pymupdf as pdf
    from page_tools import ocr_lines
    changes=[]
    for page,values in sorted(edits.items()):
        original=ocr_lines(doc[page])
        for index,value in enumerate(values):
            if value!=original[index][3]:changes.append((page+1,original[index][3],value,original[index][0]))
    if not changes:return True
    tr=parent.ui;dialog=QDialog(parent);dialog.setWindowTitle(tr('OCR-Korrekturen vergleichen'));dialog.setLayoutDirection(parent.layoutDirection());dialog.resize(1000,600)
    layout=QVBoxLayout(dialog);table=QTableWidget(len(changes),3);table.setObjectName('correctionComparison');table.setHorizontalHeaderLabels([tr('Seite'),tr('Originaltext'),tr('Korrigierter Text')]);table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    for row,values in enumerate(changes):
        for col,value in enumerate(values[:3]):table.setItem(row,col,QTableWidgetItem(str(value)))
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);table.resizeRowsToContents();layout.addWidget(table)
    label=QLabel(tr('Scan-Ausschnitt der ausgewählten Zeile'));layout.addWidget(label)
    area=QScrollArea();area.setMinimumHeight(160);area.setMaximumHeight(260)
    preview=QLabel();preview.setObjectName('scanExcerpt');preview.setAlignment(Qt.AlignmentFlag.AlignCenter);area.setWidget(preview);layout.addWidget(area)
    controls=QHBoxLayout();layout.addLayout(controls)
    zoom_out=QPushButton('−');zoom_out.setAccessibleName(tr('Verkleinern'));zoom_out.setObjectName('scanZoomOut')
    zoom_in=QPushButton('+');zoom_in.setAccessibleName(tr('Vergrößern'));zoom_in.setObjectName('scanZoomIn')
    fit=QPushButton(tr('Einpassen'));fit.setObjectName('scanFit')
    zoom_label=QLabel('100 %');zoom_label.setObjectName('scanZoomValue')
    for widget in (zoom_out,zoom_in,fit,zoom_label):controls.addWidget(widget)
    zoom=100
    def change_zoom(value):
        nonlocal zoom
        zoom=max(25,min(800,value));show_excerpt(table.currentRow())
    zoom_out.clicked.connect(lambda:change_zoom(zoom//2));zoom_in.clicked.connect(lambda:change_zoom(zoom*2));fit.clicked.connect(lambda:change_zoom(100))
    def show_excerpt(row,*_):
        if not 0<=row<len(changes):return
        page_no,_,_,box=changes[row];page=doc[page_no-1]
        clip=(pdf.Rect(box)*page.rotation_matrix)+(-8,-8,8,8)
        clip=clip & page.rect
        try:
            base_scale=min(2.0,min(1400,max(100,area.viewport().width()-4))/max(1,clip.width),min(220,max(100,area.viewport().height()-4))/max(1,clip.height))
            scale=min(base_scale*zoom/100,4096/max(1,clip.width),4096/max(1,clip.height),(8000000/max(1,clip.width*clip.height))**0.5)
            zoom_label.setText(str(zoom)+' %');zoom_out.setEnabled(zoom>25);zoom_in.setEnabled(zoom<800)
            pix=page.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=clip,colorspace=pdf.csRGB,alpha=False)
            shown=QPixmap.fromImage(QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format.Format_RGB888).copy())
            preview.setPixmap(shown);preview.resize(shown.size())
        except Exception:
            preview.clear();preview.setText(tr('Scan-Ausschnitt nicht verfügbar.'));preview.adjustSize()
    table.currentCellChanged.connect(show_excerpt);table.setCurrentCell(0,0)
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr('Korrekturen übernehmen'));buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr('Zurück zur Bearbeitung'));buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
    return dialog.exec()==QDialog.DialogCode.Accepted
