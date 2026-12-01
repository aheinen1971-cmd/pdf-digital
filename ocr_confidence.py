# SPDX-License-Identifier: AGPL-3.0-only
"""Offline word review. Scores describe fresh raster OCR, never edited PDF text."""
import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from ocr_languages import LANGUAGES, require_data


def validate(words, width, height):
    if not isinstance(words, list) or len(words) > 50000:
        raise ValueError('Invalid OCR result')
    for word in words:
        text, score, box = word['text'], word['score'], word['box']
        if not isinstance(text, str) or not text.strip() or len(text) > 10000:
            raise ValueError('Invalid word')
        if not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 100:
            raise ValueError('Invalid score')
        if len(box) != 4 or not all(isinstance(n, int) for n in box):
            raise ValueError('Invalid box')
        if not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
            raise ValueError('Invalid bounds')
        if 'line' in word and (not isinstance(word['line'],list) or len(word['line'])!=3 or any(type(n) is not int or n<0 for n in word['line'])):
            raise ValueError('Invalid line')
    return words


def worker(image, target, data, language):
    import tesserocr
    require_data(language, Path(data))
    words = []
    with tesserocr.PyTessBaseAPI(path=data, lang=language) as api:
        api.SetImageFile(image)
        api.Recognize()
        # Sparse text fallback for scans whose layout yields no words (e.g. Korean).
        if not api.AllWordConfidences():
            api.SetPageSegMode(tesserocr.PSM.SPARSE_TEXT)
            api.Recognize()
        # Native TSV preserves logical RTL word order; the wrapper's LTR
        # iterator reverses Arabic/Hebrew words on this Windows build.
        for line in api.GetTSVText(0).splitlines():
            fields = line.split('\t', 11)
            if len(fields) != 12 or fields[0] != '5' or not fields[11].strip():
                continue
            left, top, width, height = map(int, fields[6:10])
            words.append(dict(text=fields[11].strip(), score=float(fields[10]),
                              box=[left, top, left + width, top + height], line=list(map(int,fields[2:5]))))
    Path(target).write_text(json.dumps(words, ensure_ascii=False), encoding='utf-8')


def recognize(page, language, data, cancelled=lambda: False, timeout=180):
    """Return pixel boxes and scores; None on cancellation. Never modify page."""
    require_data(language, Path(data))
    if page.rect.width * page.rect.height * (200 / 72) ** 2 > 30000000:
        raise ValueError('Image too large')
    pix = page.get_pixmap(dpi=200, alpha=False, annots=False)
    with tempfile.TemporaryDirectory(prefix='pdf-ocr-review-') as folder:
        image, output = Path(folder) / 'page.png', Path(folder) / 'words.json'
        pix.save(image)
        command = [sys.executable, str(Path(__file__).resolve()), str(image), str(output), str(data), language]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        start = time.monotonic()
        try:
            while process.poll() is None:
                if cancelled():
                    return None
                if time.monotonic() - start > timeout:
                    raise TimeoutError('OCR timeout')
                time.sleep(.03)
            if cancelled():
                return None
            if process.returncode or not output.exists() or output.stat().st_size > 16000000:
                raise RuntimeError('OCR component failed')
            return validate(json.loads(output.read_text(encoding='utf-8')), pix.width, pix.height), pix
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)


def recognized_line(words, index):
    """Use native block/paragraph/line identity, never proximity across columns."""
    if not 0 <= index < len(words) or 'line' not in words[index]:return ''
    line=words[index]['line']
    text=' '.join(word['text'] for word in words if word.get('line')==line)
    return text if len(text)<=100000 else ''


def correction_line(page, box, lines):
    import pymupdf as pdf
    rect = pdf.Rect(box) * pdf.Matrix(72 / 200, 72 / 200) * page.derotation_matrix
    if rect.is_empty:
        return None
    matches = [(i, (rect & line[0]).get_area() / rect.get_area()) for i, line in enumerate(lines)]
    matches = [i for i, overlap in matches if overlap >= .5]
    return matches[0] if len(matches) == 1 else None


def show_review(parent, page, language, data, correction_lines=None, resume_record=None, first_open=False, next_open=False):
    from PySide6.QtCore import Qt, QRect
    from PySide6.QtGui import QImage, QPixmap, QPainter, QColor
    from PySide6.QtWidgets import (QApplication, QDialog, QVBoxLayout, QLabel, QSpinBox,
                                 QTableWidget, QTableWidgetItem, QProgressDialog,
                                 QDialogButtonBox, QScrollArea, QSplitter, QHeaderView,
                                 QCheckBox, QPushButton, QHBoxLayout)
    tr = parent.ui
    progress = QProgressDialog(tr('Unsichere Wörter prüfen'), tr('Abbrechen'), 0, 0, parent)
    progress.setWindowModality(Qt.WindowModality.ApplicationModal)
    progress.setMinimumDuration(0)
    progress.show()
    def cancelled():
        QApplication.processEvents()
        return progress.wasCanceled()
    try:
        result = recognize(page, language, data, cancelled)
    except Exception:
        progress.close()
        parent.error(tr('Die Offline-Prüfung ist fehlgeschlagen. Bitte Installation und OCR-Sprachen prüfen.'))
        return
    finally:
        progress.close()
    if result is None:
        return
    words, pix = result
    from ocr_review_state import document_key, word_key, read, write
    doc_key = document_key(page.parent)
    recognition_key = word_key(words, language)
    class ReviewDialog(QDialog):
        def done(self, result):
            if confirm_close():super().done(result)
    dialog = ReviewDialog(parent)
    dialog.ui = tr
    dialog.error = parent.error
    dialog._ocr_language = language
    dialog.setLayoutDirection(parent.layoutDirection())
    dialog.setWindowTitle(tr('Unsichere Wörter prüfen'))
    dialog.resize(1000, 700)
    layout = QVBoxLayout(dialog)
    notice = QLabel(tr('Neue Scan-Erkennung, nicht der korrigierte Text. Niedrige Werte sind Prüfhinweise, keine sicheren Fehler.') + '\n' + tr('OCR-Sprache') + ': ' + ' + '.join(LANGUAGES[code] for code in language.split('+')))
    notice.setWordWrap(True)
    layout.addWidget(notice)
    threshold = QSpinBox()
    threshold.setRange(0, 100)
    threshold.setValue(80)
    threshold.setPrefix(tr('Prüfwert unter') + ' ')
    layout.addWidget(threshold)
    state = QLabel()
    layout.addWidget(state)
    review_count = QLabel()
    review_count.setObjectName('reviewCount')
    layout.addWidget(review_count)
    review_notice = QLabel(tr('Der Zähler gilt für die gefilterten Wörter in diesem Fenster. Als geprüft markieren bestätigt nur deine Durchsicht, keine automatische Korrektur.'))
    review_notice.setWordWrap(True)
    layout.addWidget(review_notice)
    navigation = QHBoxLayout()
    reviewed_box = QCheckBox(tr('Als geprüft markieren'))
    reviewed_box.setObjectName('reviewedWord')
    next_word = QPushButton(tr('Nächstes Wort'))
    next_word.setObjectName('nextWord')
    navigation.addWidget(reviewed_box)
    navigation.addWidget(next_word)
    layout.addLayout(navigation)
    from ocr_review_state import personal_words
    import unicodedata
    vocabulary_ok = True
    try:
        vocabulary = personal_words(language)
    except (ValueError, OSError, TypeError):
        vocabulary = set()
        vocabulary_ok = False
    vocabulary_row = QHBoxLayout()
    known_word = QCheckBox(tr('Wort lokal merken'))
    known_word.setObjectName('personalWord')
    hide_known = QCheckBox(tr('Gemerkte Wörter ausblenden'))
    hide_known.setObjectName('hidePersonalWords')
    vocabulary_row.addWidget(known_word)
    vocabulary_row.addWidget(hide_known)
    speak_word = QPushButton(tr('Vorlesen'))
    speak_word.setObjectName('readReviewWord')
    vocabulary_row.addWidget(speak_word)
    layout.addLayout(vocabulary_row)
    tools_row=QHBoxLayout()
    manage=QPushButton(tr('Wörterbuch verwalten'));manage.setObjectName('manageVocabulary')
    speak_line=QPushButton(tr('Zeile vorlesen'));speak_line.setObjectName('readReviewLine')
    tools_row.addWidget(manage);tools_row.addWidget(speak_line);layout.addLayout(tools_row)
    vocabulary_note = QLabel(tr('Nur für diese OCR-Sprache. Kein Text wird geändert. Zum Entfernen das Häkchen lösen.'))
    vocabulary_note.setWordWrap(True)
    layout.addWidget(vocabulary_note)
    if not vocabulary_ok:
        vocabulary_note.setText(tr('Das persönliche Wörterbuch konnte nicht gelesen oder gespeichert werden.'))
    def normalized_word(word):
        return unicodedata.normalize('NFC', word['text'].strip())
    only_open = QCheckBox(tr('Nur offene Wörter anzeigen'))
    only_open.setObjectName('onlyOpenWords');layout.addWidget(only_open)
    checkpoint_row = QHBoxLayout()
    checkpoint_buttons = {}
    for label in ('Prüfstand speichern', 'Prüfung fortsetzen', 'Prüfstand löschen'):
        button = QPushButton(tr(label)); checkpoint_row.addWidget(button); checkpoint_buttons[label] = button
    layout.addLayout(checkpoint_row)
    checkpoint_status = QLabel(); checkpoint_status.setWordWrap(True); layout.addWidget(checkpoint_status)
    split = QSplitter()
    layout.addWidget(split, 1)
    area = QScrollArea()
    image = QLabel()
    area.setWidget(image)
    split.addWidget(area)
    table = QTableWidget(0, 2)
    table.setHorizontalHeaderLabels([tr('Wort'), tr('Prüfwert (0–100)')])
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    split.addWidget(table)
    split.setSizes([490, 490])
    base = QPixmap.fromImage(QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy())
    base = base.scaledToWidth(470, Qt.TransformationMode.SmoothTransformation)
    factor = base.width() / pix.width
    visible = []
    visible_ids = []
    reviewed_ids = set()
    selected_line = None
    correct = None
    def record():
        index = table.currentRow()
        return dict(doc=doc_key,page=page.number,words=recognition_key,language=language,
                    scores=[w['score'] for w in words],reviewed=sorted(reviewed_ids),
                    threshold=threshold.value(),position=visible_ids[index] if 0<=index<len(visible_ids) else -1)
    def remember():
        if not hasattr(parent,'_ocr_review_memory'):parent._ocr_review_memory={}
        parent._ocr_review_memory[(doc_key,page.number,language)] = record()
    baseline = None
    def checkpoint(action):
        nonlocal baseline
        try:
            if action=='save':write(record());checkpoint_status.setText(tr('Prüfstand lokal gespeichert.'))
            elif action=='delete':
                write(record(),remove=True);checkpoint_status.setText(tr('Prüfstand gelöscht.'))
            else:
                saved=next((r for r in reversed(read()) if r['doc']==doc_key and r['page']==page.number and r['language']==language and r['words']==recognition_key),None)
                if saved is None:checkpoint_status.setText(tr('Kein passender Prüfstand. Dokument oder Erkennung können verändert sein.'));return
                reviewed_ids.clear();reviewed_ids.update(saved['reviewed'])
                threshold.setValue(saved['threshold']);refresh()
                if saved['position'] in visible_ids:table.setCurrentCell(visible_ids.index(saved['position']),0)
                remember();checkpoint_status.setText(tr('Prüfstand geladen.'))
            baseline=record()
            return True
        except (ValueError,OSError,TypeError,KeyError):
            parent.error(tr('Prüfstand konnte nicht gelesen oder gespeichert werden.'))
            return False
    def confirm_close():
        from PySide6.QtWidgets import QMessageBox
        current=record()
        if baseline is None or all(current[k]==baseline[k] for k in ('reviewed','threshold')):return True
        prompt=QMessageBox(dialog);prompt.setWindowTitle(tr('Prüfstand speichern'))
        prompt.setText(tr('Dein Prüffortschritt wurde geändert. Vor dem Schließen speichern?'))
        prompt.setLayoutDirection(dialog.layoutDirection())
        save=prompt.addButton(tr('Prüfstand speichern'),QMessageBox.ButtonRole.AcceptRole)
        discard=prompt.addButton(tr('Änderungen verwerfen'),QMessageBox.ButtonRole.DestructiveRole)
        keep=prompt.addButton(tr('Weiterprüfen'),QMessageBox.ButtonRole.RejectRole)
        prompt.setDefaultButton(keep);prompt.setEscapeButton(keep);prompt.exec()
        if prompt.clickedButton() is save:return checkpoint('save')
        if prompt.clickedButton() is discard:
            parent._ocr_review_memory[(doc_key,page.number,language)]=dict(baseline)
            return True
        return False
    for label,action in [('Prüfstand speichern','save'),('Prüfung fortsetzen','load'),('Prüfstand löschen','delete')]:
        checkpoint_buttons[label].clicked.connect(lambda _=False,action=action:checkpoint(action))
    def update_review():
        index = table.currentRow()
        valid = 0 <= index < len(visible_ids)
        reviewed_box.blockSignals(True)
        reviewed_box.setEnabled(valid)
        reviewed_box.setChecked(valid and visible_ids[index] in reviewed_ids)
        reviewed_box.blockSignals(False)
        eligible=[i for i,w in enumerate(words) if w['score']<threshold.value() and (not hide_known.isChecked() or normalized_word(w) not in vocabulary)]
        count = sum(word_id in reviewed_ids for word_id in eligible)
        review_count.setText(tr('{0} von {1} geprüft').format(count, len(eligible)))
        next_word.setEnabled(any(word_id not in reviewed_ids for word_id in visible_ids))
    def mark_reviewed(checked):
        index = table.currentRow()
        if 0 <= index < len(visible_ids):
            if checked:
                reviewed_ids.add(visible_ids[index])
            else:
                reviewed_ids.discard(visible_ids[index])
        refresh()
        remember()
    def go_next():
        size = len(visible_ids)
        current = table.currentRow()
        for offset in range(1, size + 1):
            index = (current + offset) % size
            if visible_ids[index] not in reviewed_ids:
                table.setCurrentCell(index, 0)
                table.scrollToItem(table.item(index, 0))
                return
    reviewed_box.toggled.connect(mark_reviewed)
    next_word.clicked.connect(go_next)
    from PySide6.QtGui import QShortcut,QKeySequence
    for sequence,action in (('Ctrl+J',go_next),('Ctrl+M',reviewed_box.click)):
        shortcut=QShortcut(QKeySequence(sequence),dialog)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.setAutoRepeat(False);shortcut.activated.connect(action)
    hint=QLabel(tr('Nächstes Wort')+' (Ctrl+J) · '+tr('Als geprüft markieren')+' (Ctrl+M)')
    hint.setObjectName('reviewShortcuts');hint.setWordWrap(True);layout.insertWidget(5,hint)
    next_word.setToolTip(tr('Nächstes Wort')+' (Ctrl+J)')
    reviewed_box.setToolTip(tr('Als geprüft markieren')+' (Ctrl+M)')
    def highlight(index, *_):
        update_review()
        known_word.blockSignals(True)
        valid = 0 <= index < len(visible)
        speak_word.setEnabled(valid)
        speak_line.setEnabled(valid and bool(recognized_line(words,visible_ids[index])))
        known_word.setEnabled(valid and vocabulary_ok)
        known_word.setChecked(valid and normalized_word(visible[index]) in vocabulary)
        known_word.blockSignals(False)
        if correct is not None:
            match = correction_line(page, visible[index]['box'], correction_lines) if 0 <= index < len(visible) else None
            correct.setEnabled(match is not None)
        shown = QPixmap(base)
        painter = QPainter(shown)
        for n, word in enumerate(visible):
            x0, y0, x1, y1 = word['box']
            painter.fillRect(QRect(round(x0*factor), round(y0*factor), max(1, round((x1-x0)*factor)), max(1, round((y1-y0)*factor))), QColor(255, 150, 20, 160 if n == index else 65))
        painter.end()
        image.setPixmap(shown)
        image.resize(shown.size())
        if 0 <= index < len(visible):
            x0, y0, x1, y1 = visible[index]['box']
            center_x = round((x0+x1)*factor/2)
            area.ensureVisible(center_x, round((y0+y1)*factor/2), 30, 30)
            # Scrollbar values run in the opposite direction in RTL interfaces.
            bar = area.horizontalScrollBar()
            offset = max(0, min(bar.maximum(), center_x - area.viewport().width() // 2))
            bar.setValue(bar.maximum() - offset if area.layoutDirection() == Qt.LayoutDirection.RightToLeft else offset)
    def refresh():
        old_index = table.currentRow()
        old_id = visible_ids[old_index] if 0 <= old_index < len(visible_ids) else None
        visible_ids[:] = [i for i, word in enumerate(words) if word['score'] < threshold.value() and (not only_open.isChecked() or i not in reviewed_ids) and (not hide_known.isChecked() or normalized_word(word) not in vocabulary)]
        visible[:] = [words[i] for i in visible_ids]
        table.blockSignals(True)
        table.setRowCount(len(visible))
        for i, word in enumerate(visible):
            table.setItem(i, 0, QTableWidgetItem(word['text']))
            table.setItem(i, 1, QTableWidgetItem(f"{word['score']:.1f}"))
        index = visible_ids.index(old_id) if old_id in visible_ids else (0 if visible else -1)
        table.setCurrentCell(index, 0)
        table.blockSignals(False)
        state.setText(tr('Markierte Wörter') + ': ' + str(len(visible)) if visible or hide_known.isChecked() else tr('Keine offenen Wörter unter diesem Prüfwert.' if only_open.isChecked() and words else ('Keine Wörter unter diesem Prüfwert.' if words else 'Kein Text erkannt.')))
        highlight(index)
        remember()
    def remember_word(checked):
        nonlocal vocabulary
        index = table.currentRow()
        if not 0 <= index < len(visible):
            return
        try:
            vocabulary = personal_words(language, normalized_word(visible[index]), checked)
        except (ValueError, OSError, TypeError):
            parent.error(tr('Das persönliche Wörterbuch konnte nicht gelesen oder gespeichert werden.'))
        refresh()
    known_word.toggled.connect(remember_word)
    hide_known.toggled.connect(refresh)
    def read_word():
        index = table.currentRow()
        if 0 <= index < len(visible):
            from read_aloud import show_reader
            show_reader(dialog, visible[index]['text'])
    speak_word.clicked.connect(read_word)
    def read_line():
        index=table.currentRow()
        if 0<=index<len(visible_ids):
            text=recognized_line(words,visible_ids[index])
            if text:
                from read_aloud import show_reader
                show_reader(dialog,text)
    def manage_words():
        nonlocal vocabulary,vocabulary_ok
        from ocr_review_state import show_vocabulary
        show_vocabulary(dialog,language)
        try:vocabulary=personal_words(language);vocabulary_ok=True
        except (ValueError,OSError,TypeError):vocabulary_ok=False
        refresh()
    speak_line.clicked.connect(read_line)
    manage.clicked.connect(manage_words)
    only_open.toggled.connect(refresh)
    threshold.valueChanged.connect(refresh)
    table.currentCellChanged.connect(highlight)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr('Schließen'))
    if correction_lines is not None:
        correct = buttons.addButton(tr('Zur Korrekturzeile'), QDialogButtonBox.ButtonRole.ActionRole)
        correct.setToolTip(tr('Nur eindeutig zugeordnete Textzeilen lassen sich direkt öffnen.'))
        correct.setEnabled(False)
        def choose():
            nonlocal selected_line
            index = table.currentRow()
            if 0 <= index < len(visible):
                selected_line = correction_line(page, visible[index]['box'], correction_lines)
                if selected_line is not None:
                    dialog.accept()
        correct.clicked.connect(choose)
        table.cellDoubleClicked.connect(lambda *_: choose())
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    refresh()
    if resume_record is not None:
        saved = resume_record
        if (saved['doc'], saved['page'], saved['language'], saved['words']) == (doc_key, page.number, language, recognition_key):
            reviewed_ids.update(saved['reviewed'])
            threshold.setValue(saved['threshold']); refresh()
            target = next((i for i in visible_ids if i not in reviewed_ids), -1) if first_open else saved['position']
            if next_open:
                ordered=[i for i in visible_ids if i>saved['position']]+[i for i in visible_ids if i<=saved['position']]
                target=next((i for i in ordered if i not in reviewed_ids),-1)
            if target in visible_ids:
                table.setCurrentCell(visible_ids.index(target), 0)
                table.scrollToItem(table.item(table.currentRow(), 0))
            remember()
            checkpoint_status.setText(tr('Prüfstand geladen.'))
            if next_open and target<0:
                table.setCurrentCell(-1,-1)
                highlight(-1)
                checkpoint_status.setText(tr('Keine weiteren erfassten offenen Prüfungen.'))
        else:
            checkpoint_status.setText(tr('Kein passender Prüfstand. Dokument oder Erkennung können verändert sein.'))
    baseline=record()
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return selected_line


if __name__ == '__main__':
    worker(*sys.argv[1:])
