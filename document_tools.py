# SPDX-License-Identifier: AGPL-3.0-only
"""Offline document actions. The original stays open and exports use separate files."""
from collections import Counter
from datetime import datetime
from html import escape
import re
import hashlib

import pymupdf as pdf
from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QProgressDialog, QScrollArea, QSpinBox, QSplitter, QVBoxLayout, QWidget)
from document_review import comments, label_conflicts

TOOLS = ("Automatische Lesezeichen", "Anklickbares Inhaltsverzeichnis", "Dynamischer Stempel",
         "Geteilte Ansicht", "Aktennummerierung", "Kommentarbericht als PDF",
         "Lupenfenster", "Farbfilter", "Dokumentenprüfer")


def headings(doc, progress=lambda i: None):
    sizes, repeated, lines = Counter(), Counter(), []
    for i, page in enumerate(doc):
        progress(i)
        seen = set()
        for block in page.get_text("dict", flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)["blocks"]:
            for line in block.get("lines", []):
                spans = line["spans"]
                title = " ".join("".join(s["text"] for s in spans).split())
                if not title:
                    continue
                size = round(max(s["size"] for s in spans), 1)
                sizes[size] += len(title)
                if len(title) > 160 or not any(c.isalpha() for c in title):
                    continue
                edge = line["bbox"][1] < page.cropbox.height*.09 or line["bbox"][3] > page.cropbox.height*.91
                if edge:
                    seen.add(title)
                lines.append((i+1, title, size, any(s["flags"] & 16 for s in spans), edge))
        repeated.update(seen)
    if not sizes:
        return []
    body = sizes.most_common(1)[0][0]
    candidates = []
    for page, title, size, bold, edge in lines:
        if edge and repeated[title] >= max(2, len(doc)*.5):
            continue
        # Treat quantities and dates as body text even when numbered like a section.
        words = title.split()
        if (re.match(r"^\d{1,2}\.?\s+[^\W\d_]+\.?\s+\d{4}\b", title)
                or re.match(r"^\d+(?:[.,]\d+)?\s*(?:%|€|\$|£|[¥￥])", title)
                or re.match(r"^\d+(?:[.,]\d+)?\s+(?:kg|g|l|liter|litre|liters|litres|ml|mm|cm|m|km|eur|usd|gbp|kg|λίτρα|литр|لتر|リットル|리터)\b",title,re.I)):
            continue
        numbered = re.match(r"^\d+(?:\.\d+)*\.?\s+[^\W\d_]", title)
        if size >= body*1.14 or (bold and size >= body and len(title)<90) or (numbered and len(words)<=10 and not title.endswith((".", "!", "?"))):
            candidates.append((page, title, size))
    levels = sorted({size for _, _, size in candidates}, reverse=True)
    return [[min(3, levels.index(size)+1), title, page] for page, title, size in candidates]


def merge_outline(doc, chosen):
    # Keep original hierarchy, destinations and external actions. Never flatten a subtree.
    original = doc.get_toc(simple=False)
    known = {(r[1], r[2]) for r in original}
    added = []
    for level, title, number in chosen:
        if (title, number) in known:
            continue
        level = min(level, added[-1][0]+1 if added else 1)
        added.append([level, title, number])
        known.add((title, number))
    return original + added if added else None


def rich(page, rect, value, size=11, rotation=0, rtl=False, color="#242129"):
    # Never interpret document text as markup or a resource URL.
    safe = escape(str(value)).replace("\n", "<br>")
    direction = "rtl" if rtl else "ltr"
    spare, _ = page.insert_htmlbox(rect, f'<div dir="{direction}">{safe}</div>',
        css=f"* {{ margin:0; font-family:sans-serif; font-size:{size}pt; color:{color}; }}",
        rotate=rotation, scale_low=.62)
    if spare < 0:
        raise ValueError("Text passt nicht in den verfügbaren Bereich.")


def append_index_bookmark(doc, title, first):
    # Link a single top-level item without rebuilding user bookmarks or their destinations.
    def ref(parent, key):
        kind, value = doc.xref_get_key(parent, key)
        if kind != "xref":
            raise ValueError("Keine Hinweise gefunden.")
        return int(value.split()[0]), value
    root, parent_ref = ref(doc.pdf_catalog(), "Outlines")
    last, last_ref = ref(root, "Last")
    count_type, count_value = doc.xref_get_key(root, "Count")
    xref = doc.get_new_xref()
    doc.update_object(xref, "<< /Title " + pdf.get_pdf_str(title) +
                      f" /Parent {parent_ref} /Prev {last_ref} /Dest [{doc.page_xref(first)} 0 R /Fit] >>")
    doc.xref_set_key(last, "Next", f"{xref} 0 R")
    doc.xref_set_key(root, "Last", f"{xref} 0 R")
    if count_type=="int":
        count=int(count_value)
        doc.xref_set_key(root,"Count",str(count+1 if count>=0 else count-1))


def index_digest(page):
    # The visual checksum also covers changes to fonts, images and page rotation.
    pix = page.get_pixmap(matrix=pdf.Matrix(1,1), alpha=False)
    digest = hashlib.sha256(pix.samples_mv)
    for link in page.get_links():
        digest.update(str((link.get("kind"),link.get("page"),link.get("from"),link.get("to"),link.get("uri"))).encode())
    digest.update(page.get_text().encode())
    return digest.hexdigest()


def index_tail(doc):
    end = len(doc)
    expected=None
    for i in range(end-1,-1,-1):
        p = doc[i]
        kind, tag = doc.xref_get_key(p.xref,"PDFDigitalIndex")
        if kind != "string":
            return None
        pos, sep, checksum = tag.partition(":")
        if not sep or not pos.isdecimal() or list(p.annots()) or list(p.widgets()) or index_digest(p)!=checksum:
            return None
        if len(pos)>9 or (expected is not None and int(pos)!=expected):
            return None
        expected=int(pos)-1
        if int(pos)==1:
            return i if i else None
    return None


def add_contents(doc, title, rtl=False, refresh=False):
    first = index_tail(doc) if refresh else None
    if refresh and first is None:
        raise ValueError("Keine Hinweise gefunden.")
    start = first or len(doc)
    items = [(level,name,n) for level,name,n in doc.get_toc() if 1<=n<=start]
    if not items:
        raise ValueError("Keine Hinweise gefunden.")
    if first and (len(items)+20)//21 < len(doc)-first:
        raise ValueError("Verzeichnis am Dokumentende hinzufügen?")
    for i, (level, name, n) in enumerate(items):
        if i % 21 == 0:
            index = start + i//21
            if index < len(doc):
                page = doc[index]
                for link in page.get_links():
                    page.delete_link(link)
                empty = doc.get_new_xref()
                doc.update_object(empty, "<<>>")
                doc.update_stream(empty,b"")
                page.set_contents(empty)
                del page
                page = doc[index]
            else:
                page = doc.new_page(width=595, height=842)
            rich(page, pdf.Rect(34, 24, 560, 70), title, 18, rtl=rtl, color="#951435")
        top = 78 + 35*(i % 21)
        inset = min(6, max(0,level-1))*12
        box = pdf.Rect(35, top, 560, top+33)
        name = " ".join(name.split())
        rich(page, pdf.Rect(85 if rtl else 36+inset, top, 560-inset if rtl else 507, top+32),
             name if len(name)<=80 else name[:79]+"…", rtl=rtl)
        page.insert_text((38 if rtl else 518,top+12),str(n),fontsize=10)
        page.insert_link({"kind":pdf.LINK_GOTO,"from":box,"page":n-1,"to":pdf.Point(0,0)})
    del page
    if first is None:
        append_index_bookmark(doc,title,start)
    for index in range(start,len(doc)):
        page=doc[index]
        tag=f"{index-start+1}:{index_digest(page)}"
        doc.xref_set_key(page.xref,"PDFDigitalIndex",pdf.get_pdf_str(tag))


def report(source, out, title, page_title, rtl=False, progress=lambda i:None):
    for index, box, kind, author, text in comments(source):
        progress(index)
        original = source[index]
        region = (box + (-75,-48,75,48)) & original.rect
        # Bound both line count and length, including pasted multiline notes.
        lines = text.splitlines() or [""]
        parts = []
        chunk = ""
        for line in lines:
            for j in range(0, max(1,len(line)), 54):
                chunk += line[j:j+54]+"\n"
                if chunk.count("\n") == 16:
                    parts.append(chunk.rstrip("\n"))
                    chunk = ""
        if chunk:
            parts.append(chunk.rstrip("\n"))
        for part in parts:
            page = out.new_page(width=595,height=842)
            rich(page,pdf.Rect(32,28,563,65),title,17,rtl=rtl,color="#951435")
            rich(page,pdf.Rect(32,72,563,126),f"{page_title} {index+1} · {kind} · {author[:100]}",rtl=rtl)
            if not region.is_empty:
                scale = min(2,1200/max(region.width,region.height))
                pix = original.get_pixmap(matrix=pdf.Matrix(scale,scale), clip=region, annots=True)
                page.insert_image(pdf.Rect(32,130,563,386),pixmap=pix)
            rich(page,pdf.Rect(32,405,563,810),part,rtl=rtl)
    if not len(out):
        raise ValueError("Keine Hinweise gefunden.")


def stamp_choices(ui, lang, now=None):
    instant = now or datetime.now()
    when = QLocale(lang.replace("-","_")).toString(instant.date(), QLocale.FormatType.ShortFormat)
    return [ui(k)+" · "+when+" "+instant.strftime("%H:%M") for k in ("Bezahlt","Geprüft","Eingegangen")]


def draw_stamp(page, point, value, rtl=False):
    width = min(310, max(180, 8*len(value)+18))
    r = pdf.Rect(point.x,point.y,point.x+width,point.y+32)
    if not (page.rect * page.derotation_matrix).contains(r):
        raise ValueError("Der Stempel passt an dieser Stelle nicht vollständig auf die Seite.")
    rich(page, r+(6,5,-6,-3),value,12,rtl=rtl,color="#a31436")
    page.draw_rect(r,color=(.65,.06,.19),width=1.5)


def number_plan(doc, pages, prefix, start, digits):
    plan = []
    for offset, index in enumerate(pages):
        page = doc[index]
        value = prefix+str(start+offset).zfill(digits)
        box = pdf.Rect(20,page.rect.height-34,page.rect.width-20,page.rect.height-12)*page.derotation_matrix
        if box.is_empty or page.rect.height<50 or label_conflicts(page,[(value,None,box)]):
            raise ValueError("Kein freier Platz in der Fußzeile.")
        plan.append((index,box,value))
    return plan


def apply_numbers(doc, plan, rtl=False):
    for index,box,value in plan:
        page=doc[index]
        rich(page,box,value,10,page.rotation,rtl)


def preview(page, scale, mode=0, clip=None):
    rect = clip if clip is not None else page.rect
    scale = min(scale,4096/max(rect.width,rect.height,1))
    pic = page.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=rect,colorspace=pdf.csGRAY if mode==1 else pdf.csRGB)
    if mode==2:
        pic.invert_irect()
    if mode==3:
        pic.gamma_with(1.6)
    fmt=QImage.Format.Format_Grayscale8 if mode==1 else QImage.Format.Format_RGB888
    return QPixmap.fromImage(QImage(pic.samples,pic.width,pic.height,pic.stride,fmt).copy())


def spin(low, high, value):
    field=QSpinBox()
    field.setRange(low,high)
    field.setValue(value)
    return field


def buttons(dialog, layout, ui):
    box=QDialogButtonBox()
    box.addButton(ui("Übernehmen"), QDialogButtonBox.ButtonRole.AcceptRole)
    box.addButton(ui("Abbrechen"), QDialogButtonBox.ButtonRole.RejectRole)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    layout.addWidget(box)


def view_dialog(owner, tool):
    session=owner.current
    ui=owner.ui
    dialog=QDialog(owner)
    dialog.setWindowTitle(ui(TOOLS[tool]))
    dialog.setObjectName("documentView")
    dialog.resize(1080 if tool==3 else 750,700)
    main=QVBoxLayout(dialog)
    split=QSplitter()
    main.addWidget(split)
    def pane(number):
        panel=QWidget()
        layout=QVBoxLayout(panel)
        controls=QHBoxLayout()
        page=spin(1,len(session.doc),number)
        page.setPrefix(ui("Seite")+" ")
        zoom=spin(10,500,80 if tool==3 else 100)
        zoom.setSuffix(" %")
        zoom.setSingleStep(10)
        controls.addWidget(page)
        controls.addWidget(zoom)
        colors=QComboBox()
        colors.addItems(["—",ui("Graustufen"),ui("Farben umkehren"),ui("Kontrast")])
        colors.setAccessibleName(ui("Farbfilter"))
        colors.setCurrentIndex(1 if tool==7 else 0)
        controls.addWidget(colors)
        layout.addLayout(controls)
        scroll=QScrollArea()
        scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image=QLabel()
        image.setObjectName("documentPreview")
        scroll.setWidget(image)
        layout.addWidget(scroll)
        split.addWidget(panel)
        if tool==6:
            lens=QDialog(dialog,Qt.WindowType.Tool)
            lens.setWindowTitle(ui("Lupenfenster"))
            lens_layout=QVBoxLayout(lens)
            factor=spin(2,12,4)
            factor.setSuffix(" ×")
            lens_layout.addWidget(factor)
            detail=QLabel()
            detail.setFixedSize(384,240)
            detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lens_layout.addWidget(detail)
            image.setMouseTracking(True)
            center=[.5,.5]
            def magnify():
                if owner.current is not session:
                    return
                p=session.doc[page.value()-1]
                width,height=p.rect.width,p.rect.height
                scale=max(factor.value(),384/width,240/height)
                x=min(max(0,center[0]*width-192/scale),width-384/scale)
                y=min(max(0,center[1]*height-120/scale),height-240/scale)
                clip=pdf.Rect(x,y,x+384/scale,y+240/scale)
                detail.setPixmap(preview(p,scale,colors.currentIndex(),clip))
            def move(event):
                center[:]=[event.position().x()/max(1,image.width()),event.position().y()/max(1,image.height())]
                if not lens.isVisible():
                    lens.show()
                magnify()
            image.mouseMoveEvent=move
            factor.valueChanged.connect(magnify)
            dialog.finished.connect(lens.close)
            dialog.lens=lens
        def draw():
            if owner.current is not session:
                dialog.reject()
                return
            try:
                pix=preview(session.doc[page.value()-1],zoom.value()/100,colors.currentIndex())
                image.setPixmap(pix)
                image.resize(pix.size())
                if tool==6:
                    magnify()
            except Exception as exc:
                owner.error(exc)
        for signal in (page.valueChanged,zoom.valueChanged,colors.currentIndexChanged):
            signal.connect(draw)
        draw()
    pane(session.page+1)
    if tool==3:
        pane(session.page+2 if session.page+1<len(session.doc) else 1)
    done=QPushButton(ui("Schließen"))
    done.clicked.connect(dialog.accept)
    main.addWidget(done)
    return dialog


def choose_headings(owner, candidates):
    ui=owner.ui
    dialog=QDialog(owner)
    dialog.resize(640,450)
    dialog.setWindowTitle(ui(TOOLS[0]))
    layout=QVBoxLayout(dialog)
    items=QListWidget()
    layout.addWidget(items)
    for level,title,n in candidates:
        item=QListWidgetItem(f"{n}   "+("    "*(level-1))+title,items)
        item.setCheckState(Qt.CheckState.Checked)
    buttons(dialog,layout,ui)
    if dialog.exec():
        return [r for i,r in enumerate(candidates) if items.item(i).checkState()==Qt.CheckState.Checked]
    return []


def number_dialog(owner, select):
    ui=owner.ui
    doc=owner.current.doc
    dialog=QDialog(owner)
    dialog.setWindowTitle(ui(TOOLS[4]))
    layout=QVBoxLayout(dialog)
    form=QFormLayout()
    layout.addLayout(form)
    prefix=QLineEdit("RE-"+str(datetime.now().year)+"-")
    prefix.setMaxLength(32)
    start=spin(0,99999999,1)
    digits=spin(1,10,4)
    interval=QLineEdit(f"1-{len(doc)}")
    sample=QLabel()
    sample.setTextFormat(Qt.TextFormat.PlainText)
    for key,widget in [("Präfix",prefix),("Start",start),("Ziffern",digits),("Seitenbereich",interval),("Vorschau",sample)]:
        form.addRow(ui(key),widget)
    def show():
        sample.setText(prefix.text()+str(start.value()).zfill(digits.value()))
    for signal in (prefix.textChanged,start.valueChanged,digits.valueChanged):
        signal.connect(show)
    show()
    buttons(dialog,layout,ui)
    if dialog.exec():
        try:
            pages=select(interval.text(),len(doc))
        except ValueError:
            raise ValueError(ui("Seitenbereich")+" · 1–"+str(len(doc))) from None
        return number_plan(doc,pages,prefix.text(),start.value(),digits.value())


class Stopped(Exception):
    pass


def perform(owner, tool, save_copy, select):
    ui=owner.ui
    session=owner.current
    if not session:
        return
    doc=session.doc
    rtl=owner.ui_language in ("he","ar")
    title=ui(TOOLS[tool])
    if tool==8:
        owner.document_assistant(initial_tab=4,full_review=True)
        return
    if tool in (3,6,7):
        dialog=view_dialog(owner,tool)
        try:
            if tool==6:
                from PySide6.QtCore import QTimer
                QTimer.singleShot(0,dialog.lens.show)
            dialog.exec()
        finally:
            dialog.deleteLater()
        return
    if tool==2:
        owner.set_mode("Stempel")
        owner.statusBar().showMessage(ui("Auf die Stelle für den Stempel klicken."),8000)
        return
    if doc.needs_pass and tool==5:
        owner.error(ui("Diese Funktion ist für passwortgeschützte PDFs deaktiviert. Normale Kopien behalten ihren Schutz."))
        return
    progress=QProgressDialog(title,ui("Abbrechen"),0,len(doc),owner)
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(350)
    def step(i):
        progress.setValue(i)
        if progress.wasCanceled() or owner.current is not session:
            raise Stopped()
    try:
        if tool==0:
            candidates=headings(doc,step)
            progress.close()
            if not candidates:
                raise ValueError("Keine Hinweise gefunden.")
            chosen=choose_headings(owner,candidates)
            if not chosen:
                return
            new=merge_outline(doc,chosen)
            if not new:
                return
            def change():
                doc.set_toc(new)
        elif tool==1:
            if not doc.get_toc():
                raise ValueError("Zuerst Lesezeichen erstellen.")
            refresh=False
            tail=index_tail(doc)
            if tail and sum(1 for _,_,n in doc.get_toc() if 1<=n<=tail) > 21*(len(doc)-tail-1):
                box=QMessageBox(owner)
                box.setWindowTitle(title)
                box.setText(ui("Anklickbares Inhaltsverzeichnis"))
                update=box.addButton(ui("Aktualisieren"),QMessageBox.ButtonRole.AcceptRole)
                append=box.addButton(ui("Neu"),QMessageBox.ButtonRole.ActionRole)
                box.addButton(ui("Abbrechen"),QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() not in (update,append):
                    return
                refresh=box.clickedButton() is update
            elif QMessageBox.question(owner,title,ui("Verzeichnis am Dokumentende hinzufügen?"))!=QMessageBox.StandardButton.Yes:
                return
            def change():
                start=tail if refresh else len(doc)
                add_contents(doc,title,rtl,refresh)
                session.page=start
        elif tool==4:
            plan=number_dialog(owner,select)
            if not plan:
                return
            def change():
                apply_numbers(doc,plan,rtl)
        elif tool==5:
            with pdf.open() as out:
                report(doc,out,title,ui("Seite"),rtl,step)
                progress.close()
                path=owner.output_path(" - "+title,title)
                if path:
                    save_copy(out,path)
                    owner.offer_saved_result(path)
            return
        else:
            raise ValueError(tool)
        if owner.current is not session:
            return
        session.checkpoint(TOOLS[tool])
        try:
            change()
        except Exception:
            session.undo()
            raise
        owner.changed()
        owner.populate_outline()
    except Stopped:
        pass
    except Exception as exc:
        owner.error(ui(str(exc)))
    finally:
        progress.close()
        progress.deleteLater()


def choose(owner, save_copy, select):
    if not owner.current:
        return
    dialog=QDialog(owner)
    dialog.setWindowTitle(owner.ui("Dokumentwerkzeuge"))
    dialog.setObjectName("documentTools")
    layout=QVBoxLayout(dialog)
    for i,name in enumerate(TOOLS):
        button=QPushButton(owner.ui(name))
        button.setObjectName("documentTool"+str(i))
        button.clicked.connect(lambda checked=False,index=i:dialog.done(index+10))
        layout.addWidget(button)
    choice=dialog.exec()-10
    dialog.deleteLater()
    if choice in range(len(TOOLS)):
        perform(owner,choice,save_copy,select)
