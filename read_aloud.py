# SPDX-License-Identifier: AGPL-3.0-only
"""Local Windows speech, no automatic playback or voice downloads."""
import json
from pathlib import Path

NOTICE = 'Markiere Text in dieser Vorschau oder lies die ganze Seite vor. Wähle eine passende installierte Windows-Stimme. Keine Übertragung ins Internet.'
UNAVAILABLE = 'Vorlesen nicht verfügbar. Prüfe die installierten Windows-Stimmen und die Audioausgabe.'

def matching_voice(voices, language):
    codes=dict(zip('deu eng fra spa nld ita por pol ces dan swe nor fin tur ukr ell jpn kor ara heb'.split(),
                   'de en fr es nl it pt pl cs da sv nb fi tr uk el ja ko ar he'.split()))
    for code in (language or '').split('+'):
        wanted=codes.get(code)
        if wanted:
            for index,voice in enumerate(voices):
                culture=voice.get('culture','').lower().replace('_','-').split('-')[0]
                if culture==wanted or wanted=='nb' and culture=='no':return index
    return -1


def show_reader(parent, text):
    from PySide6.QtCore import QProcess, QTimer
    from PySide6.QtGui import QTextCursor, QPalette
    from PySide6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QPlainTextEdit,
                                 QComboBox, QSpinBox, QPushButton, QHBoxLayout, QTextEdit)
    tr = parent.ui
    if not text.strip():
        parent.error(tr('Kein Text zum Vorlesen. Bei Scans zuerst OCR ausführen.'))
        return
    if len(text) > 100000:
        parent.error(tr('Zu viel Text auf dieser Seite zum Vorlesen.'))
        return
    dialog = QDialog(parent);dialog.setWindowTitle(tr('Vorlesen'))
    dialog.setLayoutDirection(parent.layoutDirection());dialog.resize(720,560)
    layout = QVBoxLayout(dialog)
    notice = QLabel(tr(NOTICE));notice.setWordWrap(True);layout.addWidget(notice)
    preview = QPlainTextEdit();preview.setPlainText(text);preview.setReadOnly(True);layout.addWidget(preview)
    voices = QComboBox();voices.setAccessibleName(tr('Stimme'));layout.addWidget(voices)
    scope = QComboBox()
    scope.setObjectName("readingScope")
    scope.setAccessibleName(tr("Vorlesen"))
    scope.addItems([tr("Gesamter Text"),tr("Auswahl")])
    layout.addWidget(scope)
    def selection_changed():
        selected=preview.textCursor().hasSelection()
        scope.model().item(1).setEnabled(selected)
        scope.setCurrentIndex(int(selected))
    preview.selectionChanged.connect(selection_changed)
    selection_changed()
    language=getattr(parent,'_ocr_language',None)
    voice_notice=QLabel();voice_notice.setObjectName('voiceLanguageNotice');voice_notice.setWordWrap(True);layout.addWidget(voice_notice)
    speed = QSpinBox();speed.setRange(-5,5);speed.setPrefix(tr('Tempo') + ' ');layout.addWidget(speed)
    status = QLabel(tr('Stimmen werden geladen …'));layout.addWidget(status)
    row = QHBoxLayout();layout.addLayout(row)
    buttons = {}
    for key in ['Vorlesen','Pause','Fortsetzen','Stoppen','Schließen']:
        button = QPushButton(tr(key));row.addWidget(button);buttons[key]=button
        button.setEnabled(key=='Schließen')
    process = QProcess(dialog)
    process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
    timer = QTimer(dialog);timer.setInterval(300)
    closing = False
    failed = False
    generation = 0
    selection_offset = 0
    spoken_length = 0
    original_cursor = None
    def clear_mark():
        nonlocal original_cursor
        preview.setExtraSelections([])
        if original_cursor is not None:
            preview.setTextCursor(original_cursor)
            original_cursor = None
    def fail():
        nonlocal failed
        if failed:return
        failed=True
        clear_mark()
        process.kill()
        status.setText(tr(UNAVAILABLE));timer.stop()
        for key,button in buttons.items():button.setEnabled(key=='Schließen')
    def send(action, **values):
        if process.state()!=QProcess.ProcessState.Running:
            fail();return
        process.write((json.dumps(dict(action=action,**values),ensure_ascii=False)+'\n').encode('utf-8'))
    def receive():
        if failed:return
        while process.canReadLine():
            try:
                data=json.loads(bytes(process.readLine()).decode('utf-8'))
                if data.get('error'):fail();continue
                if 'id' in data and data['id'] != generation:continue
                if 'voices' in data:
                    for voice in data['voices']:
                        voices.addItem(voice['name']+' · '+voice['culture'],voice['name'])
                    if not voices.count():fail();return
                    selected=matching_voice(data['voices'],language) if language else 0
                    voices.setCurrentIndex(selected)
                    if language and selected<0:
                        voice_notice.setText(tr('Keine passende installierte Stimme. Bitte eine Stimme auswählen.'))
                    timer.start()
                state=data.get('state','Ready')
                if state=='Ready':clear_mark()
                elif data.get('id')==generation:
                    position=data.get('position',-1);length=data.get('length',0)
                    if type(position) is int and type(length) is int and 0<=position<spoken_length and 0<length<=spoken_length-position:
                        cursor=QTextCursor(preview.document())
                        cursor.setPosition(selection_offset+position)
                        cursor.setPosition(selection_offset+position+length,QTextCursor.MoveMode.KeepAnchor)
                        mark=QTextEdit.ExtraSelection();mark.cursor=cursor
                        mark.format.setBackground(preview.palette().brush(QPalette.ColorRole.Highlight))
                        mark.format.setForeground(preview.palette().brush(QPalette.ColorRole.HighlightedText))
                        preview.setExtraSelections([mark])
                        scroll_cursor=QTextCursor(cursor);scroll_cursor.clearSelection()
                        preview.setTextCursor(scroll_cursor);preview.ensureCursorVisible()
                status.setText(tr({'Ready':'Bereit zum Vorlesen','Speaking':'Wird vorgelesen','Paused':'Vorlesen pausiert'}.get(state,'Bereit zum Vorlesen')))
                voices.setEnabled(state=='Ready')
                speed.setEnabled(state=='Ready')
                scope.setEnabled(state=='Ready')
                buttons['Vorlesen'].setEnabled(voices.currentIndex()>=0)
                buttons['Pause'].setEnabled(state=='Speaking')
                buttons['Fortsetzen'].setEnabled(state=='Paused')
                buttons['Stoppen'].setEnabled(state in ('Speaking','Paused'))
            except (ValueError,KeyError,TypeError):fail()
    def start():
        nonlocal generation,selection_offset,spoken_length,original_cursor
        if voices.currentIndex()<0:return
        if original_cursor is not None and not preview.textCursor().hasSelection():
            clear_mark()
        original_cursor = preview.textCursor() if preview.textCursor().hasSelection() else None
        selected=preview.textCursor().selectedText().replace('\u2029','\n')
        if scope.currentIndex()==0:
            selected=""
        elif not selected:
            return
        selection_offset=preview.textCursor().selectionStart() if selected else 0
        spoken=selected or preview.toPlainText()
        spoken_length=len(spoken.encode('utf-16-le'))//2
        generation+=1;preview.setExtraSelections([])
        send('start',text=spoken,voice=voices.currentData(),rate=speed.value(),id=generation)
    buttons['Vorlesen'].clicked.connect(start)
    def voice_selected(index):
        buttons['Vorlesen'].setEnabled(index>=0 and not failed)
        if index>=0:voice_notice.clear()
    voices.currentIndexChanged.connect(voice_selected)
    buttons['Pause'].clicked.connect(lambda:send('pause'))
    buttons['Fortsetzen'].clicked.connect(lambda:send('resume'))
    buttons['Stoppen'].clicked.connect(lambda:send('stop'))
    buttons['Schließen'].clicked.connect(dialog.reject)
    process.readyReadStandardOutput.connect(receive)
    process.errorOccurred.connect(lambda *_:fail() if not closing else None)
    process.finished.connect(lambda *_:fail() if not closing else None)
    timer.timeout.connect(lambda:send('status'))
    startup=QTimer(dialog);startup.setSingleShot(True)
    startup.timeout.connect(lambda:fail() if not voices.count() else None);startup.start(10000)
    process.start(str(Path(__file__).with_suffix('.exe')),[])
    try:dialog.exec()
    finally:
        closing=True;timer.stop();startup.stop()
        if process.state()!=QProcess.ProcessState.NotRunning:
            process.write(b'{"action":"quit"}\n');process.closeWriteChannel()
            if not process.waitForFinished(1000):process.kill();process.waitForFinished(1000)
