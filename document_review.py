# SPDX-License-Identifier: AGPL-3.0-only
from datetime import date
from pathlib import Path

import pymupdf as pdf


def page_labels(page, name, header, footer, align, size, today):
    values = {"{Seite}": str(page.number + 1), "{Seiten}": str(len(page.parent)),
              "{Datum}": today.strftime("%d.%m.%Y"), "{Datei}": Path(name).stem}
    font = pdf.Font("helv")
    for is_header, template in ((True, header), (False, footer)):
        text = template.strip()
        for key, value in values.items():
            text = text.replace(key, value)
        if not text:
            continue
        try:
            text.encode("cp1252")
        except UnicodeEncodeError as exc:
            raise ValueError("Die Kopf- oder Fußzeile enthält Zeichen außerhalb der Standardschrift.") from exc
        width = font.text_length(text, fontsize=size)
        margin = 20
        if width > page.rect.width - 2 * margin or page.rect.height < 2 * (margin + size):
            raise ValueError(f"Die Kopf- oder Fußzeile passt nicht auf Seite {page.number + 1}.")
        x = {"links": margin, "mittig": (page.rect.width - width) / 2,
             "rechts": page.rect.width - margin - width}[align]
        y = margin + size if is_header else page.rect.height - margin
        box = pdf.Rect(x, y - size * font.ascender, x + width, y - size * font.descender)
        yield text, pdf.Point(x, y) * page.derotation_matrix, box * page.derotation_matrix


def label_conflicts(page, labels):
    boxes = [pdf.Rect(word[:4]) for word in page.get_text("words")]
    boxes.extend(pdf.Rect(image["bbox"]) for image in page.get_image_info())
    boxes.extend(path["rect"] + (-1, -1, 1, 1) for path in page.get_drawings())
    boxes.extend(annot.rect for annot in page.annots())
    boxes.extend(widget.rect for widget in page.widgets())
    return any(box.intersects(content) for _, _, box in labels for content in boxes)


def insert_labels(page, labels, size):
    for text, point, _ in labels:
        page.insert_text(point, text, fontsize=size, rotate=page.rotation)


def comments(doc):
    excluded = {"Link", "Widget", "Popup"}
    for page in doc:
        for annot in page.annots():
            kind = annot.type[1]
            if kind not in excluded:
                info = annot.info
                yield page.number, annot.rect * page.rotation_matrix, kind, info.get("title", ""), info.get("content", "")


def attachments(doc):
    for name in doc.embfile_names():
        info = doc.embfile_info(name)
        yield name, info.get("ufilename") or info.get("filename") or name, None, None
    for page in doc:
        for annot in page.annots(types=[pdf.PDF_ANNOT_FILE_ATTACHMENT]):
            info = annot.file_info
            yield "", info.get("ufilename") or info.get("filename") or "Anlage", page.number, annot.xref


# Inspect the existing text layer only. Do not infer a due date from a relative term.
_PAGE_LABELS = ('Seite', 'Page', 'Page', 'Página', 'Pagina', 'Pagina', 'Página', 'Strona', 'Strana', 'Side', 'Sida', 'Side', 'Sivu', 'Sayfa', 'Сторінка', 'Σελίδα', 'ページ', '페이지', 'صفحة', 'עמוד')
_TERMS = ('Frist', 'fällig', 'spätestens', 'zahlbar bis', 'bis zum', 'innerhalb', 'deadline', 'due', 'pay by', 'within', 'no later than', 'échéance', 'avant le', 'au plus tard', 'délai', 'plazo', 'vence', 'vencimiento', 'antes del', 'termijn', 'uiterlijk', 'vervaldatum', 'binnen', 'scadenza', 'entro', 'termine', 'prazo', 'até', 'vencimento', 'termin', 'do dnia', 'w ciągu', 'termín', 'splatnost', 'nejpozději', 'frist', 'senest', 'forfald', 'tidsfrist', 'senast', 'förfallodag', 'frist', 'senest', 'forfall', 'määräaika', 'viimeistään', 'eräpäivä', 'son tarih', 'en geç', 'vade', 'строк', 'термін', 'не пізніше', 'προθεσμία', 'έως', 'εντός', '期限', 'までに', '締切', '기한', '마감', '까지', 'المهلة', 'آخر موعد', 'في موعد أقصاه', 'خلال', 'מועד', 'עד לתאריך', 'תוך')


def check_sequence(doc, advance=lambda n: True):
    import re
    labels = "|".join(map(re.escape, _PAGE_LABELS))
    footer = re.compile(
        rf"(?:(?:{labels})\s*)?(\d{{1,5}})\s*(?:/|von|of|sur|de|van|di|z|af|av|из|з|από|من|מתוך)\s*(\d{{1,5}})(?:\s*(?:ページ|페이지))?", re.I)
    terms = re.compile("|".join(re.escape(t) if t in ("期限","までに","締切","기한","마감","까지")
                                else r"(?<!\w)" + re.escape(t) + r"(?![^\W\d_])" for t in _TERMS), re.I)
    numbers, deadlines = [], []
    for index in range(len(doc)):
        if not advance(index):
            return None
        lines = [s.strip() for s in doc[index].get_text("text", sort=True).splitlines() if s.strip()]
        matches = {tuple(map(int, m.groups())) for line in lines[:2]+lines[-2:]
                   if (m := footer.fullmatch(line)) and 0 < int(m[1]) <= int(m[2])
                   and not (int(m[1]) <= 12 and 1900 <= int(m[2]) <= 2100
                            and re.fullmatch(r"\d+\s*/\s*\d+", line))}
        if len(matches)==1:
            number, total = matches.pop()
            numbers.append((number, total, index))
        for pos, line in enumerate(lines):
            match = terms.search(line)
            if not match:
                continue
            excerpt = line[max(0,match.start()-70):match.end()+120]
            evidence = line[match.start():match.end()+120]
            if not re.search(r"\d", evidence) and pos+1<len(lines) and re.match(r"\d", lines[pos+1]):
                evidence += " " + lines[pos+1][:80]
                excerpt += " " + lines[pos+1][:80]
            if re.search(r"\d", excerpt if match.group() in ("までに","까지") else evidence):
                deadlines.append((index, excerpt))
    gaps = []
    # Ignore mixed numbering systems, inserts without labels and out-of-order scans.
    if (len(numbers)==len(doc) and len({n[1] for n in numbers})==1 and
            all(a[0]<b[0] for a,b in zip(numbers,numbers[1:]))):
        previous = 0
        for n, total, index in numbers+[(numbers[-1][1]+1,None,len(doc)-1)]:
            if n>previous+1:
                gaps.append((index, str(previous+1) if n==previous+2 else f"{previous+1}–{n-1}"))
            previous=n
    return gaps, deadlines
