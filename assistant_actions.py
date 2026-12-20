# SPDX-License-Identifier: AGPL-3.0-only
"""Local assistant actions. Source documents are read only."""
import datetime as dt
import html
import io
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
import tempfile
import uuid

import pymupdf as pdf
from PySide6.QtCore import QBuffer, QDate, QIODevice, QProcess, QTimer, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit,
    QProgressDialog, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)
from assistants import invoice_matcher, scan_quality
from document_assistant import _PRIVATE, safe_name
from local_ai import LocalTextEngine, model_path, model_ready


def button(layout, text, callback):
    btn = QPushButton(text)
    btn.setAutoDefault(False)
    btn.clicked.connect(callback)
    layout.addWidget(btn)
    return btn


def popup(parent, title):
    d = QDialog(parent)
    d.setWindowTitle(title)
    d.resize(660, 420)
    return d, QVBoxLayout(d)


def label(layout, text):
    item = QLabel(text)
    item.setTextFormat(Qt.PlainText)
    item.setWordWrap(True)
    layout.addWidget(item)
    return item


def calendar(day=None):
    item = QDateEdit(day or QDate.currentDate())
    item.setCalendarPopup(True)
    item.setDisplayFormat("yyyy-MM-dd")
    return item


def output(w, parent, doc, name):
    """Use a new PDF only. Never replace an existing file or the original."""
    from pdf_werkbank import save_copy
    if w.current.doc.needs_pass:
        w.error(w.ui("Der Versandcheck benötigt eine PDF ohne Passwortschutz."))
        return
    file, _ = QFileDialog.getSaveFileName(parent, w.ui("Als neue PDF speichern"),
        str(w.current.path.parent / (safe_name(name) or "PDF.pdf")), "PDF (*.pdf)")
    if not file:
        return
    target = Path(file if file.lower().endswith(".pdf") else file+".pdf")
    if target.exists() or target.is_symlink() or any(target.resolve()==s.path.resolve() for s in w.sessions):
        w.error(w.ui("Bitte einen neuen Dateinamen wählen."))
        return
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        candidate = Path(tmp)/"copy.pdf"
        save_copy(doc, candidate)
        # Windows rename is atomic within this folder and refuses existing targets.
        import os
        if os.name == "nt":
            candidate.rename(target)
        else:
            os.link(candidate, target)
    w.statusBar().showMessage(w.ui_format("Kopie gespeichert: {0}", target.name), 8000)
    return True


def text_pdf(text, rtl=False):
    """Paginate plain text with local embedded fonts and complex-script shaping."""
    direction = "rtl" if rtl else "ltr"
    body = html.escape(text).replace("\n","<br>")
    story = pdf.Story(html=f'<div dir="{direction}">{body}</div>',
                      user_css="body {font:12pt sans-serif; line-height:1.45; margin:0}")
    buf = io.BytesIO()
    writer = pdf.DocumentWriter(buf)
    sheet = pdf.paper_rect("a4")
    try:
        for _ in range(500):
            device = writer.begin_page(sheet)
            more, _ = story.place(sheet + (55,50,-55,-50))
            story.draw(device)
            writer.end_page()
            if not more:
                break
        else:
            raise ValueError("PDF > 500")
    finally:
        writer.close()
    return pdf.open(stream=buf.getvalue(), filetype="pdf")


def letter(w, parent, draft):
    ui = w.ui
    d, layout = popup(parent, ui("PDF-Brief"))
    form = QFormLayout()
    sender, recipient = QPlainTextEdit(), QPlainTextEdit()
    for field in (sender, recipient):
        field.setMaximumHeight(85)
        field.setTabChangesFocus(True)
    date, subject = calendar(), QLineEdit()
    body = QPlainTextEdit()
    body.setPlainText(draft.toPlainText())
    for key, edit in (("Absender", sender), ("Empfänger", recipient), ("Datum", date),
                      ("Betreff", subject)):
        form.addRow(ui(key), edit)
    layout.addLayout(form)
    layout.addWidget(body)
    def save():
        text = "\n\n".join(s.strip() for s in (sender.toPlainText(), recipient.toPlainText(),
            date.text(), subject.text(), body.toPlainText()) if s.strip())
        try:
            with text_pdf(text, w.ui_language in ("ar","he")) as doc:
                if preview(w,d,doc) and output(w,d,doc,subject.text() or ui("PDF-Brief")):
                    d.accept()
        except Exception as exc:
            w.error(str(exc))
    go = button(layout, ui("Vorschau"), save)
    def valid():
        go.setEnabled(bool(body.toPlainText().strip()))
    body.textChanged.connect(valid)
    valid()
    d.exec()


def preview(w, parent, doc):
    from pdf_werkbank import pixmap
    d, layout = popup(parent, w.ui("Vorschau"))
    pages = QSpinBox()
    pages.setRange(1,len(doc))
    pages.setSuffix(f" / {len(doc)}")
    layout.addWidget(pages)
    image = QLabel()
    image.setAlignment(Qt.AlignCenter)
    layout.addWidget(image)
    def render(number):
        page = doc[number-1]
        image.setPixmap(pixmap(page,min(590/page.rect.width,540/page.rect.height)))
    pages.valueChanged.connect(render)
    render(1)
    button(layout,w.ui("Als neue PDF speichern"),d.accept)
    button(layout,w.ui("Abbrechen"),d.reject)
    return d.exec()==QDialog.Accepted


def private_areas(page, caption):
    for block in page.get_text("rawdict", flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES)["blocks"]:
        for line in block.get("lines", []):
            chars = [c for span in line["spans"] for c in span["chars"]]
            text = "".join(c["c"] for c in chars)
            for match in _PRIVATE.finditer(text):
                area = pdf.Rect()
                for c in chars[match.start():match.end()]:
                    area |= pdf.Rect(c["bbox"])
                if not area.is_empty:
                    yield page.number, area, caption


def masked_page(page, boxes):
    scale = min(3, 3400/max(page.rect.width,page.rect.height))
    mat = pdf.Matrix(scale,scale)
    image = page.get_pixmap(matrix=mat, alpha=False)
    for box in boxes:
        rect = (box * page.rotation_matrix * mat + (-2,-2,2,2)).irect & image.irect
        if rect.is_empty:
            raise ValueError("PDF")
        image.set_rect(rect,(0,0,0))
    return image


def add_image(doc, size, image):
    dest = doc.new_page(width=size.width,height=size.height)
    dest.insert_image(dest.rect, pixmap=image, keep_proportion=False)


def page_range(w, parent, doc, title):
    progress = QProgressDialog(title, w.ui("Abbrechen"), 0,len(doc),parent)
    progress.setWindowModality(Qt.WindowModal)
    progress.setMinimumDuration(350)
    try:
        for i in range(len(doc)):
            progress.setValue(i)
            if progress.wasCanceled():
                raise InterruptedError()
            yield doc[i]
    finally:
        progress.close()


def redact(w, parent):
    ui, doc = w.ui, w.current.doc
    title = ui("Schwärzen")
    if doc.needs_pass:
        w.error(ui("Der Versandcheck benötigt eine PDF ohne Passwortschutz."))
        return
    hits = []
    for page in page_range(w,parent,doc,title):
        hits.extend(private_areas(page,ui("Mögliche persönliche Daten")))
    if not hits:
        QMessageBox.information(parent,title,ui("Keine Hinweise gefunden.")+" "+ui("Hinweise können fehlen. Bitte jede Seite prüfen."))
        return
    review = w.review_candidates(title,doc,hits,ui("Auswahl dauerhaft schwärzen. Die Kopie enthält nur Bilder. Jede Seite prüfen."))
    if not review or not review[0]:
        return
    boxes = defaultdict(list)
    for index, rect, _ in review[0]:
        boxes[index].append(rect)
    with pdf.open() as copy:
        for page in page_range(w,parent,doc,title):
            add_image(copy,page.rect,masked_page(page,boxes[page.number]))
        if preview(w,parent,copy):
            output(w,parent,copy,title)


def dates(text):
    for match in re.finditer(r"(?<!\d)(?:(20\d\d)[-./年](\d{1,2})[-./月](\d{1,2})日?|(\d{1,2})[./-](\d{1,2})[./-](20\d\d))(?!\d)",text):
        values = match.groups()
        try:
            yield dt.date(*map(int,values[:3] if values[0] else values[3:][::-1]))
        except ValueError:
            continue


def reminders(settings):
    settings.sync()
    for key in settings.allKeys():
        if not key.startswith("assistant-reminders/"):
            continue
        try:
            day, days, note = json.loads(settings.value(key))
            day = dt.date.fromisoformat(day)
            if isinstance(days,int) and 0 <= days <= 365 and isinstance(note,str):
                yield day, days, note, key
        except (ValueError,TypeError):
            continue


def install_badge(w):
    badge = QPushButton()
    badge.setObjectName("dueReminders")
    w.statusBar().addPermanentWidget(badge)
    badge.clicked.connect(lambda: reminder_dialog(w,w,[]))
    def refresh():
        today = dt.date.today()
        entries = list(reminders(w.favorite_settings))
        count = sum((day-today).days <= days for day,days,_,_ in entries)
        badge.setVisible(bool(entries))
        badge.setText(w.ui("Wiedervorlage") + (f" · {count}" if count else ""))
        marker = (today, count)
        if count and getattr(w,"_last_due",None)!=marker:
            w.statusBar().showMessage(w.ui("Wiedervorlage")+" · "+str(count),15000)
        badge.setStyleSheet("font-weight:bold;border:2px solid #bc6537;padding:3px" if count else "")
        w._last_due = marker
    w.refresh_assistant_badge = refresh
    clock = QTimer(w)
    clock.timeout.connect(refresh)
    clock.start(60000)
    refresh()


def reminder_dialog(w,parent,choices):
    ui, settings = w.ui,w.favorite_settings
    d, layout = popup(parent, ui("Wiedervorlage"))
    label(layout,ui("Lokal bei geöffnetem Programm oder beim nächsten Start. Datum prüfen."))
    source = QComboBox()
    source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    source.addItem(ui("Termin"))
    for number, day, line in choices:
        source.addItem(f"{day} · {ui('Seite')} {number} · {line[:85]}",day.isoformat())
    layout.addWidget(source)
    form = QFormLayout()
    when = calendar()
    lead = QSpinBox()
    lead.setRange(0,365)
    lead.setValue(2)
    note = QLineEdit()
    note.setMaxLength(200)
    form.addRow(ui("Termin"),when)
    form.addRow(ui("Tage vorher"),lead)
    form.addRow(ui("Notiz"),note)
    layout.addLayout(form)
    def pick():
        if source.currentData():
            when.setDate(QDate.fromString(source.currentData(),"yyyy-MM-dd"))
    source.currentIndexChanged.connect(pick)
    rows = QListWidget()
    def refresh():
        rows.clear()
        for day,days,memo,key in sorted(reminders(settings)):
            prefix = "● " if (day-dt.date.today()).days<=days else ""
            rows.addItem(f"{prefix}{day} · {ui('Tage vorher')} {days} · {memo}")
            rows.item(rows.count()-1).setData(Qt.UserRole,key)
        w.refresh_assistant_badge()
    def add():
        record = [when.date().toString("yyyy-MM-dd"),lead.value(),note.text().strip()]
        if any(record==[str(day),days,memo] for day,days,memo,_ in reminders(settings)):
            return
        settings.setValue("assistant-reminders/"+uuid.uuid4().hex,json.dumps(record))
        refresh()
    def remove():
        if rows.currentItem() and QMessageBox.question(d,ui("Wiedervorlage"),ui("Löschen")+"?",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            settings.remove(rows.currentItem().data(Qt.UserRole))
            refresh()
    button(layout,ui("Speichern"),add)
    layout.addWidget(rows)
    button(layout,ui("Entfernen"),remove)
    button(layout,ui("Schließen"),d.accept)
    refresh()
    d.exec()


def dictate(w,parent,query):
    ui = w.ui
    d, layout = popup(parent,ui("Frage sprechen"))
    host = str(Path(__file__).with_name("read_aloud.exe"))
    proc = QProcess(d)
    proc.start(host,["--recognizers"])
    try:
        if not proc.waitForFinished(4000):
            proc.kill()
            raise ValueError()
        languages = json.loads(bytes(proc.readAllStandardOutput()))
        if not isinstance(languages,list) or not languages:
            raise ValueError()
    except ValueError:
        w.error(ui("Keine lokale Spracherkennung verfügbar."))
        return
    lang = QComboBox()
    lang.addItems(languages)
    lang.setCurrentIndex(next((i for i,c in enumerate(languages) if c.split("-")[0]==w.ui_language.split("-")[0]),0))
    layout.addWidget(lang)
    state = label(layout,ui("Frage sprechen"))
    answer = QLineEdit()
    answer.setMaxLength(query.maxLength())
    timeout = QTimer(d)
    timeout.setSingleShot(True)
    timeout.timeout.connect(proc.kill)
    def listen():
        start.setEnabled(False)
        lang.setEnabled(False)
        state.setText("● "+ui("Frage sprechen"))
        proc.start(host,["--dictate",lang.currentText()])
        timeout.start(20000)
    def done():
        timeout.stop()
        start.setEnabled(True)
        lang.setEnabled(True)
        try:
            text = json.loads(bytes(proc.readAllStandardOutput()))
        except ValueError:
            text = None
        if isinstance(text,str) and text.strip():
            answer.setText(text)
            state.setText(ui("Frage oder Suchbegriff") if w.ui_language=="de" else ui("KI · Frage oder Suchbegriff"))
        else:
            state.setText(ui("Keine lokale Spracherkennung verfügbar."))
    proc.finished.connect(done)
    start = button(layout,"🎙 "+ui("Frage sprechen"),listen)
    layout.addWidget(answer)
    accept = button(layout,ui("Auswahl übernehmen"),d.accept)
    accept.setEnabled(False)
    answer.textChanged.connect(lambda text:accept.setEnabled(bool(text.strip())))
    button(layout,ui("Abbrechen"),d.reject)
    try:
        if d.exec()==QDialog.Accepted and answer.text().strip():
            query.setText(answer.text())
    finally:
        timeout.stop()
        if proc.state()!=QProcess.NotRunning:
            proc.kill()
            proc.waitForFinished(2000)
        d.deleteLater()


def improve(page):
    from PySide6.QtGui import QTransform
    blank, angle, _ = scan_quality(page)
    scale = min(2.5,2200/max(page.rect.width,page.rect.height))
    raw = page.get_pixmap(matrix=pdf.Matrix(scale,scale),colorspace=pdf.csGRAY)
    width,height = raw.width,raw.height
    data = raw.samples
    # Normalize each tile against the local paper brightness, not the darkest ink.
    tile = 64
    pixels = bytearray(data)
    for y in range(0,height,tile):
        for x in range(0,width,tile):
            starts = range(y*width+x,min(height,y+tile)*width+x,width)
            size = min(tile,width-x)
            local = b"".join(data[i:i+size] for i in starts)
            white = max(120, sorted(local)[int(.90*len(local))])
            table = bytes(min(255,round(255*n/white)) for n in range(256))
            for i in starts:
                pixels[i:i+size] = data[i:i+size].translate(table)
    img = QImage(bytes(pixels),width,height,width,QImage.Format_Grayscale8).copy()
    if angle and not blank:
        img = img.convertToFormat(QImage.Format_ARGB32).transformed(QTransform().rotate(-angle),Qt.SmoothTransformation)
    flat = QImage(img.size(),QImage.Format_RGB888)
    flat.fill(Qt.white)
    painter = QPainter(flat)
    painter.drawImage(0,0,img)
    painter.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not flat.save(buf,"PNG"):
        raise ValueError("PNG")
    return pdf.Pixmap(bytes(buf.data()))


def scan_document(w,parent):
    doc = w.current.doc
    ui = w.ui
    title = ui("Scan automatisch verbessern")
    with pdf.open() as copy:
        count = 0
        for page in page_range(w,parent,doc,title):
            if (not page.get_image_info() or any(span["type"]!=3 for span in page.get_texttrace())
                    or page.first_widget or page.first_annot):
                copy.insert_pdf(doc,from_page=page.number,to_page=page.number)
                continue
            add_image(copy,page.rect,improve(page))
            count += 1
        if not count:
            w.error(ui("Bitte eine Bild-Scan-Seite wählen. Für Seiten mit normalem PDF-Text ist dieses Werkzeug ungeeignet."))
            return
        if QMessageBox.question(parent,title,ui("Scans werden Graustufenbilder ohne Textebene. Vorschau prüfen."),
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes and preview(w,parent,copy):
            output(w,parent,copy,title)


def amount(value):
    """Require a single explicit currency and unambiguous decimal notation."""
    value = value.strip().upper().replace("€","EUR").replace("£","GBP").replace("−","-")
    currencies = re.findall(r"(?<![A-Z])(?:EUR|GBP|USD|CHF|PLN|CZK|DKK|SEK|NOK|TRY|UAH|JPY|KRW|ILS|CAD|AUD|AED|SAR)(?![A-Z])",value)
    if len(currencies)!=1:
        return None
    currency=currencies[0]
    value=value.replace(currency,"").strip()
    if re.fullmatch(r"-?\d{1,3}(?:[ .]\d{3})+,\d{2}",value.replace("\u00a0"," ")):
        value=value.replace(".","").replace(" ","").replace("\u00a0","")
    elif re.fullmatch(r"-?\d{1,3}(?:,\d{3})+\.\d{2}",value):
        value=value.replace(",","")
    if not re.fullmatch(r"-?\d{1,15}(?:[,.]\d{2})?",value):
        return None
    return currency,Decimal(value.replace(",","."))


def invoice_amount(text,matcher):
    found=set()
    for key,line in matcher(text):
        if key=="Gesamtbetrag":
            number=re.search(r"(?:[A-Z]{3}|[€£])?\s*[-−]?\s*\d.*$",line)
            if number:
                parsed=amount(number[0])
                if not parsed:
                    return None
                found.add(parsed)
    return next(iter(found)) if len(found)==1 else None


def invoices(w,parent):
    ui=w.ui
    paths,_=QFileDialog.getOpenFileNames(parent,ui("Rechnungen auswählen"),"","PDF (*.pdf)")
    if not paths:
        return
    matcher=invoice_matcher(json.loads(Path(__file__).with_name("ui_languages.json").read_bytes()))
    d,layout=popup(parent,ui("Rechnungsübersicht"))
    label(layout,ui("Beträge mit Währung prüfen. Nur markierte Zeilen zählen."))
    table=QTableWidget(0,3)
    table.setHorizontalHeaderLabels([ui("Auswahl übernehmen"),ui("Datei"),ui("Gesamtbetrag")])
    table.horizontalHeader().setStretchLastSection(True)
    layout.addWidget(table)
    summary=label(layout,"")
    def total():
        sums=defaultdict(Decimal)
        for row in range(table.rowCount()):
            if table.item(row,0).checkState()==Qt.Checked:
                parsed=amount(table.item(row,2).text())
                if not parsed:
                    summary.setText(ui("Prüfung unvollständig")+f" · {row+1}")
                    return
                sums[parsed[0]]+=parsed[1]
        summary.setText(ui("Gesamtbetrag")+" · "+("   /   ".join(f"{n:.2f} {c}" for c,n in sorted(sums.items())) or "—"))
    from update_worker import digest_file
    seen=set()
    for path in map(Path,paths):
        result=None
        try:
            digest=digest_file(path)
            if digest in seen:
                continue
            seen.add(digest)
            with pdf.open(path) as doc:
                if not doc.needs_pass:
                    result=invoice_amount("\n".join(page.get_text(sort=True) for page in doc),matcher)
        except (ValueError,RuntimeError,OSError):
            pass
        row=table.rowCount()
        table.insertRow(row)
        check=QTableWidgetItem()
        check.setFlags(Qt.ItemIsEnabled|Qt.ItemIsUserCheckable)
        check.setCheckState(Qt.Unchecked)
        table.setItem(row,0,check)
        item=QTableWidgetItem(path.name)
        item.setFlags(Qt.ItemIsEnabled|Qt.ItemIsSelectable)
        table.setItem(row,1,item)
        table.setItem(row,2,QTableWidgetItem(f"{result[1]:.2f} {result[0]}" if result else ""))
    table.itemChanged.connect(total)
    table.resizeColumnsToContents()
    total()
    button(layout,ui("Schließen"),d.accept)
    d.exec()


def translated_page(target, page, blocks, rtl):
    """Preserve text positions where possible, otherwise flow the full translated page."""
    if not blocks:
        target.insert_pdf(page.parent,from_page=page.number,to_page=page.number)
        return
    with pdf.open() as trial:
        dest=trial.new_page(width=page.rect.width,height=page.rect.height)
        used=[]
        for box, text in blocks:
            rect=box * page.rotation_matrix
            if rect.is_empty or not dest.rect.contains(rect) or any(rect.intersects(old) for old in used):
                break
            used.append(rect)
            direction="rtl" if rtl else "ltr"
            body=f'<div dir="{direction}">'+html.escape(text).replace("\n","<br>")+"</div>"
            if dest.insert_htmlbox(rect,body,css="*{margin:0;padding:0;font:10pt sans-serif}",scale_low=.75)[0]<0:
                break
        else:
            target.insert_pdf(trial)
            return
    with text_pdf("\n\n".join(text for _,text in blocks),rtl) as flow:
        target.insert_pdf(flow)


def translate(w,parent):
    from pdf_werkbank import UI_LANGUAGES
    ui,doc=w.ui,w.current.doc
    if not model_ready(model_path()):
        w.error("Lokales Modell fehlt" if w.ui_language=="de" else ui("KI · Lokales Modell fehlt"))
        return
    d,layout=popup(parent,ui("Dokument übersetzen"))
    label(layout,ui("Textkopie ohne Grafiken. Layout kann abweichen. Seiten ohne Text bleiben unverändert."))
    languages=QComboBox()
    for code,title in UI_LANGUAGES.items():
        languages.addItem(title,code)
    languages.setCurrentIndex(languages.findData(w.ui_language))
    layout.addWidget(languages)
    status=label(layout,"")
    engine=LocalTextEngine(Path(__file__).parent/"ki/runtime/llama-server.exe",model_path(),d)
    def parts():
        for page in doc:
            for b in page.get_text("blocks",sort=True):
                if b[6]==0 and b[4].strip():
                    yield page.number,pdf.Rect(b[:4]),b[4].strip()
    stream=parts()
    answers=defaultdict(list)
    current=None
    def fail(*args):
        status.setText(ui("Prüfung unvollständig") + (f" · {ui('Seite')} {current[0]+1}" if current else ""))
    def advance():
        nonlocal current
        try:
            current=next(stream,None)
            if current is None:
                if not answers:
                    status.setText(ui("OCR für das Dokument"))
                    return
                with pdf.open() as copy:
                    for page in page_range(w,d,doc,ui("Dokument übersetzen")):
                        translated_page(copy,page,answers[page.number],languages.currentData() in ("ar","he"))
                    if preview(w,d,copy) and output(w,d,copy,ui("Dokument übersetzen")):
                        d.accept()
                return
            index,box,source=current
            status.setText(f"{ui('Seite')} {index+1}/{len(doc)}")
            if len(source)>3200:
                fail()
                return
            engine.generate(source,"",translation=languages.currentData())
        except InterruptedError:
            d.reject()
        except Exception as exc:
            w.error(str(exc))
    def ready(text,truncated):
        index,box,source=current
        digits=lambda s:Counter(re.findall(r"\d+",s))
        if truncated or not text.strip() or digits(text)!=digits(source):
            fail()
            return
        answers[index].append((box,text.strip()))
        QTimer.singleShot(0,d,advance)
    engine.finished.connect(ready)
    engine.failed.connect(fail)
    def run():
        start.setEnabled(False)
        languages.setEnabled(False)
        advance()
    start=button(layout,ui("Dokument übersetzen"),run)
    button(layout,ui("Abbrechen"),d.reject)
    try:
        d.exec()
    finally:
        engine.stop()
        d.deleteLater()
