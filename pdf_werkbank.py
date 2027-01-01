# SPDX-License-Identifier: AGPL-3.0-only
from ocr_languages import LANGUAGES as OCR_LANGUAGES, choices as ocr_choices, valid_language, require_data
import hashlib
import errno
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime
from difflib import SequenceMatcher
from itertools import zip_longest
from pathlib import Path
from threading import Event
from xml.etree import ElementTree

# The packaged Qt wheel includes the C++ runtime needed by PyMuPDF on clean Windows.
if os.name == "nt":
    qt_runtime = Path(sys.executable).parent / "Lib" / "site-packages" / "PySide6"
    if qt_runtime.is_dir():
        os.add_dll_directory(str(qt_runtime))

import pymupdf as pdf
from PySide6.QtCore import QDate, QEvent, QEventLoop, QItemSelectionModel, QLibraryInfo, QLocale, QLockFile, QMimeData, QPoint, QPointF, QRect, QRectF, QSettings, QSize, Qt, QTimer, QTranslator, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QDrag, QIcon, QImage, QPageLayout, QPageSize, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QPlainTextEdit, QListWidget, QListWidgetItem, QMainWindow,
    QHeaderView, QMenu, QMessageBox, QProgressDialog, QPushButton, QRubberBand, QScrollArea, QSplitter,
    QSlider, QSpinBox, QStyleFactory, QTabBar, QTableWidget, QTableWidgetItem, QToolBar, QToolButton,
    QVBoxLayout, QWidget,
)

from local_ai import LocalTextEngine, model_path, model_ready
from offline_tools import (PACKAGE_NAME, TOOLS, export_tools, install_tools, package_size, read_selection,
                           tool_status)
from offline_readiness import PROBES, USB, check_invoice, check_ocr, check_pdfa, run_probe

from online_updates import ReleaseCheck, UpdateWindow
from PySide6.QtCore import QProcess
from update_worker import (SIGNER, digest_file, export_usb_update, prepared_update, runtime_ready, stage_usb_update,
                           usb_update_info, verified_launcher, version_tuple)

from office_export import (export_word, export_word_layout, export_excel, export_form_entry, export_invoices, export_linked_sheet,
                           corrected_form_rows, correction_changes, export_corrections,
                           fill_form, form_entry_columns, form_fields, form_row_plan, map_form_values, read_form_sheet,
                           read_form_values, scan_keys, scan_row_index, workbook_sheets)
from intake import (EXPLORER_COMMANDS, audit_pdf, duplicate_groups, explorer_paths, inspect_duplicate,
                    install_explorer_commands, invoice_match_key, invoice_xml, merge_pdfs, read_invoice)
from invoice_validation import KOSIT_FOLDER, RULES_VERSION, ensure_validator, validate_invoice_xml, xml_root
from invoice_watch import (IntakeSettler, archive_setting_key, archive_watched_invoice,
                           invoice_archive_state, read_watched_invoice)
from pdf_standards import accessibility_blocks, export_accessible, export_archive, export_vector_archive, validate_standard
from pdf_signatures import sign_pdf, verify_pdf
from page_tools import (booklet_sheets, crop_page, edit_image, feeder_pages, fixed_form, image_at, impose_booklet,
                        missing_required_fields, ocr_lines, replace_ocr_layer, scan_command, scanned_document, twain_command)
from assistants import (add_suggested_field, append_scan, clean_hidden, form_candidates, redaction_candidates,
                        scan_quality, similar_scan, text_changes)
from recovery import Recovery, atomic_write
from document_review import attachments, comments, insert_labels, label_conflicts, page_labels
from filing import (archive_target, clear_index, filename_hint, file_signature, folder_matches, indexed_matches,
                    pdf_files, scan_breaks, scan_ranges, search_rectangles)
from preferences import (DEFAULT_FAVORITES, FORM_RULES, FORM_TEMPLATES, GROUPS, export_package, form_templates, import_groups,
                         read_package, validate_form_templates)
from archive_run import ArchiveRun
from form_run import FormRun
from scan_form import (SCAN_FORM_TEMPLATES, aligned_boxes, anchor_image, apply_scan_fields, capture_anchor,
                       capture_scan_fields, check_scan_target, detect_scan_page, match_scan_templates, read_scan_text, scan_form_templates,
                       validate_scan_templates)
from project_move import (MAX_PROJECT, import_project, project_sources, read_project, scan_destinations,
                          write_project)
from work_backup import (BACKUP_GROUPS, MAX_PASSWORD, MIN_PASSWORD, BackupPasswordRequired,
                         app_backup_root, archive_remap, automatic_backup, backup_check_rows, backup_preview,
                         default_scan_inbox, location_plan, location_roots, read_backup, reminder_date,
                         restore_backup, restore_locations, write_backup, validate_tabs, retained_update_preferences)
from plan_measure import (EPSILON, MAX_VERTICES, MEASURE_MODES, METRES_PER_POINT, Measurement,
                          PlanMeasurements, calibrated_scale, decode_plans, distance, draw_plan_copy, encode_plans,
                          format_measure, plan_entries, plan_page_key, plan_token, polygon_area, store_path, stored_bytes,
                          alignment, decode_project, encode_project, measurement_group_totals, measurement_rows, snap_point, vector_geometry,
                          CountedSymbol, add_cutout, move_vertex, numbered_symbols, polygon_perimeter)

VERSION = (1, 118, 1)
APP_TITLE = "PDF Digital"
APP_SLOGAN = "Alles finden und bearbeiten"
UI_LANGUAGES = {
    "de": "Deutsch", "en-US": "English", "fr": "Français", "es-ES": "Español",
    "nl": "Nederlands", "it": "Italiano", "pt-PT": "Português", "pl": "Polski",
    "cs": "Čeština", "da": "Dansk", "sv-SE": "Svenska", "nb-NO": "Norsk bokmål",
    "fi": "Suomi", "tr": "Türkçe", "uk": "Українська", "el": "Ελληνικά",
    "ja": "日本語", "ko": "한국어", "ar": "العربية", "he": "עברית",
}
POINTS_PER_MM = 72 / 25.4
THUMB_HEIGHT = 122
RENDER_BUDGET = 64 * 1024 * 1024

STYLE = """
QMainWindow, QWidget#shell { background: #f4f7fb; color: #182b40; }
QWidget#savedResult QLabel, QToolBar#favorites QToolButton { color: #182b40; }
QToolBar#favorites { background: #f4f7fb; }
QTabBar::tab { padding: 8px 15px; color: #36516d; background: #e9eff6; }
QTabBar::tab:selected { background: white; color: #135da0; }
QWidget#ribbon { background: white; border-bottom: 1px solid #cfdbe9; }
QPushButton { padding: 7px 12px; border: 1px solid #cddaea; border-radius: 5px;
              background: white; color: #193651; }
QPushButton:hover { background: #e6f2ff; }
QPushButton:pressed { background: #d2e9ff; }
QListWidget { border: 0; background: #f2f6fb; color: #193651; padding: 4px; }
QListWidget::item { padding: 5px; }
QListWidget::item:selected { background: #d3e8ff; color: #12304e; }
QScrollArea { background: #dce5ef; border: 0; }
QSplitter::handle { background: #cfdbe9; width: 3px; }
QStatusBar { background: #f4f7fb; color: #36516d; }
"""

DARK_STYLE = """
QMainWindow, QWidget#shell, QDialog { background: #181d25; color: #edf3fa; }
QWidget#savedResult QLabel, QToolBar#favorites QToolButton { color: #edf3fa; }
QToolBar#favorites { background: #181d25; }
QTabBar::tab { padding: 8px 15px; color: #c2d0de; background: #222b36; }
QTabBar::tab:selected { background: #303f51; color: #cbe6ff; }
QWidget#ribbon { background: #222b36; border-bottom: 1px solid #45546a; }
QPushButton { padding: 7px 12px; border: 1px solid #52637a; border-radius: 5px;
              background: #293444; color: #edf3fa; }
QPushButton:hover { background: #354964; }
QPushButton:pressed { background: #405979; }
QPushButton:focus { border-color: #8ec8ff; }
QPushButton:disabled { background: #222932; color: #909eae; border-color: #394557; }
QListWidget { border: 0; background: #202832; color: #edf3fa; padding: 4px; }
QListWidget::item { padding: 5px; }
QListWidget::item:selected { background: #36587e; color: #ffffff; }
QScrollArea { background: #121820; border: 0; }
QSplitter::handle { background: #45546a; width: 3px; }
QStatusBar { background: #181d25; color: #c2d0de; }
"""


def dark_palette():
    palette = QPalette()
    roles = QPalette.ColorRole
    colors = {
        roles.Window: "#181d25", roles.WindowText: "#edf3fa", roles.Base: "#202832",
        roles.AlternateBase: "#293444", roles.Text: "#edf3fa", roles.Button: "#293444",
        roles.ButtonText: "#edf3fa", roles.ToolTipBase: "#293444", roles.ToolTipText: "#edf3fa",
        roles.Highlight: "#36587e", roles.HighlightedText: "#ffffff", roles.Link: "#9bceff",
        roles.LinkVisited: "#d4b9ff", roles.PlaceholderText: "#aab8c7", roles.BrightText: "#ffffff",
        roles.Light: "#62758c", roles.Midlight: "#52637a", roles.Mid: "#45546a",
        roles.Dark: "#161c24", roles.Shadow: "#0d1117",
    }
    for role, value in colors.items():
        palette.setColor(role, QColor(value))
    for role in (roles.Text, roles.WindowText, roles.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#909eae"))
    return palette


def plan_difference(first, second):
    first = first.convertToFormat(QImage.Format.Format_Grayscale8)
    second = second.convertToFormat(QImage.Format.Format_Grayscale8)
    width, height = first.width(), first.height()
    left, right = first.constBits(), second.constBits()
    result = bytearray(width * height * 3)

    def nearby(data, stride, x, y):
        offset = y * stride + x
        return min(data[offset], data[offset - (x > 0)], data[offset + (x + 1 < width)],
                   data[offset - (stride if y > 0 else 0)], data[offset + (stride if y + 1 < height else 0)])

    a, b = first.bytesPerLine(), second.bytesPerLine()
    for y in range(height):
        for x in range(width):
            old, new = left[y * a + x], right[y * b + x]
            shade = 155 + min(old, new) * 100 // 255
            color = (shade, shade, shade)
            if new - old > 55 and nearby(right, b, x, y) - old > 55:
                color = (194, 32, 47)
            elif old - new > 55 and nearby(left, a, x, y) - new > 55:
                color = (0, 112, 67)
            index = (y * width + x) * 3
            result[index], result[index + 1], result[index + 2] = color
    return QImage(bytes(result), width, height, width * 3, QImage.Format.Format_RGB888).copy()


def pixmap(page, scale, annotations=True):
    data = page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False, annots=annotations)
    image = QImage(data.samples, data.width, data.height, data.stride, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(image)


def file_error_message(exc, saving=False):
    # Password/permission policy messages are already translated; do not confuse
    # a PDF password with operating-system write permissions.
    if str(exc) in ("Für diese PDF ist das richtige Passwort erforderlich.",
                    "Diese PDF beschränkt das Bearbeiten. Bitte das Eigentümerpasswort verwenden."):
        return str(exc)
    code = getattr(exc, 'errno', None)
    win = getattr(exc, 'winerror', None)
    if code == errno.ENOSPC or win == 112:
        return "Speicherplatz fehlt. Bitte Platz freigeben oder einen anderen Speicherort wählen."
    if win in (32, 33):
        return "Die Datei wird verwendet. Bitte in anderen Programmen schließen und erneut versuchen."
    if code in (errno.EACCES, errno.EPERM, errno.EROFS) or win == 5:
        return "Zugriff verweigert. Bitte Dateirechte prüfen oder einen anderen Speicherort wählen."
    if isinstance(exc, (FileNotFoundError, pdf.FileNotFoundError)) or code == errno.ENOENT or win in (2, 3):
        return "Datei oder Ordner fehlt. Bitte den Speicherort prüfen."
    if not saving and isinstance(exc, (pdf.FileDataError, pdf.EmptyFileError)):
        return "Diese PDF ist leer oder beschädigt. Bitte eine andere Kopie öffnen."
    return "Speichern fehlgeschlagen. Bitte einen anderen Speicherort versuchen." if saving else "Öffnen fehlgeschlagen. Bitte prüfen, ob die Datei eine lesbare PDF ist."


def save_copy(doc, target, password=None, **options):
    target = Path(target)
    fd, temp = tempfile.mkstemp(suffix=".pdf", dir=target.parent)
    os.close(fd)
    try:
        doc.save(temp, garbage=4, deflate=True, **options)
        with pdf.open(temp) as check:
            if check.needs_pass and (password is None or not check.authenticate(password)):
                raise ValueError("Die gespeicherte Kopie konnte mit dem Passwort nicht geöffnet werden.")
            if password is not None and not check.needs_pass:
                raise ValueError("Die gespeicherte Kopie ist nicht passwortgeschützt.")
            if len(check) != len(doc):
                raise ValueError("Die gespeicherte Kopie ist unvollständig.")
        os.replace(temp, target)
    finally:
        Path(temp).unlink(missing_ok=True)


def page_selection(value, count):
    pages = {}
    for token in value.split(","):
        match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", token)
        if not match:
            raise ValueError("Bitte Seiten wie 1, 3-5, 8 eingeben.")
        first = int(match[1])
        last = int(match[2] or first)
        if not 1 <= first <= last <= count:
            raise ValueError(f"Die Seiten müssen zwischen 1 und {count} liegen.")
        for page in range(first - 1, last):
            pages[page] = None
    return list(pages)


def extract_pages(doc, indices):
    result = pdf.open(stream=doc.tobytes(), filetype="pdf")
    try:
        result.select(indices)
    except Exception:
        result.close()
        raise
    return result


COMPRESSION = {"Gute Lesbarkeit": (180, 82), "Kleine Datei": (125, 67), "Sehr kleine Datei": (90, 52)}


def compressed_copy(doc, target, profile):
    dpi, quality = COMPRESSION[profile]
    with tempfile.TemporaryDirectory() as folder:
        baseline = Path(folder) / "original.pdf"
        candidate = Path(folder) / "komprimiert.pdf"
        save_copy(doc, baseline)
        with pdf.open(baseline) as copy:
            copy.rewrite_images(dpi_threshold=int(dpi * 1.2), dpi_target=dpi,
                                quality=quality, bitonal=False)
            save_copy(copy, candidate)
        smaller = candidate.stat().st_size < baseline.stat().st_size
        with pdf.open(candidate if smaller else baseline) as copy:
            save_copy(copy, target)
        return baseline.stat().st_size, Path(target).stat().st_size


def sized_copy(doc, target, limit):
    """Try independent encodings, starting with the lossless copy. Never publish a miss."""
    if limit <= 0 or doc.needs_pass:
        raise ValueError("Invalid size or protected document")
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder) / "base.pdf"
        save_copy(doc, base)
        best = base.stat().st_size
        for profile in (None, *COMPRESSION.values(), (76, 43)):
            candidate = base
            if profile:
                dpi, quality = profile
                candidate = Path(folder) / f"{dpi}.pdf"
                with pdf.open(base) as copy:
                    copy.rewrite_images(dpi_threshold=dpi + 1, dpi_target=dpi,
                                        quality=quality, bitonal=False)
                    save_copy(copy, candidate)
            size = candidate.stat().st_size
            best = min(best, size)
            if size <= limit:
                fd, temp = tempfile.mkstemp(dir=Path(target).parent, suffix=".pdf")
                try:
                    with os.fdopen(fd, "wb") as dst, candidate.open("rb") as src:
                        shutil.copyfileobj(src, dst)
                    os.replace(temp, target)
                finally:
                    Path(temp).unlink(missing_ok=True)
                return True, size
        return False, best


def image_regions(page):
    # Export visible regions only. Extracting raw streams could reveal cropped content.
    seen = set()
    for info in page.get_image_info():
        rect = (pdf.Rect(info["bbox"]) * page.rotation_matrix) & page.rect
        if rect.is_empty or tuple(rect) in seen:
            continue
        seen.add(tuple(rect))
        scale = min(4, max(info["width"]/rect.width, info["height"]/rect.height),
                    6000/max(rect.width, rect.height))
        yield page.number, rect, scale


def export_regions(doc, regions, folder):
    # A new directory protects existing files, including those from previous exports.
    out = Path(tempfile.mkdtemp(prefix="PDF-PNG-", dir=folder))
    try:
        for i, (number, rect, scale) in enumerate(regions, 1):
            page = doc[number]
            check_pending_redactions(page)
            image = page.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=rect, alpha=False)
            image.save(str(out / f"{number+1:04d}-{i:04d}.png"))
        return out
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise


def cleanup_hint(page):
    # Skip interactive content. Only suggest deletion for entirely white, text-free pages.
    if page.first_widget or page.first_annot or page.first_link:
        return None
    scale = min(1.5, 1200/max(page.rect.width, page.rect.height))
    img = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csGRAY)
    bits = img.samples
    if not bits.strip(b"\xff"):
        if not page.get_text("words") and not page.get_drawings():
            return page.number, None
        return None
    rows = (bits[i:i+img.width] for i in range(0, len(bits), img.width))
    used = [(y, len(row)-len(row.lstrip(b"\xff")), len(row.rstrip(b"\xff")))
            for y, row in enumerate(rows) if row.strip(b"\xff")]
    visible = pdf.Rect(min(r[1] for r in used), used[0][0],
                       max(r[2] for r in used), used[-1][0]+1) * (1/scale)
    visible = (visible + (-12, -12, 12, 12)) & page.rect
    if min(visible.width, visible.height) < 48 or visible.get_area() > .94*page.rect.get_area():
        return None
    return page.number, visible


def cleaned_copy(doc, hints, target):
    remove = [number for number, rect in hints if rect is None]
    if len(remove) >= len(doc):
        raise ValueError("Mindestens eine Seite behalten.")
    with pdf.open(stream=doc.tobytes(), filetype="pdf") as copy:
        for number, rect in hints:
            if rect is not None:
                page = copy[number]
                box = rect * page.derotation_matrix
                origin = page.cropbox.tl
                page.set_cropbox((box + (origin.x, origin.y, origin.x, origin.y)) & page.cropbox)
        if remove:
            copy.delete_pages(remove)
        save_copy(copy, target)


def align_pages(left, right):
    def describe(doc):
        fingerprints, texts = [], []
        for page in doc:
            scale = 96 / max(page.rect.width, page.rect.height)
            image = page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False)
            text = " ".join(page.get_text().split())
            fingerprints.append((page.rect.width, page.rect.height, image.digest,
                                 hashlib.sha256(text.encode("utf-8")).digest()))
            texts.append(text[:2400])
        return fingerprints, texts

    left_keys, left_text = describe(left)
    right_keys, right_text = describe(right)
    result = []
    matcher = SequenceMatcher(None, left_keys, right_keys, autojunk=False)
    for tag, a, b, c, d in matcher.get_opcodes():
        if tag != "replace" or b - a == d - c or (b - a) * (d - c) > 300:
            result.extend((i, j, tag) for i, j in zip_longest(range(a, b), range(c, d)))
            continue
        # Exact pages are anchors. Between anchors, pair textually similar revisions
        # before assigning unmatched pages as additions or removals.
        shorter, longer = (list(range(a, b)), list(range(c, d))) if b - a < d - c else (
            list(range(c, d)), list(range(a, b)))
        swapped = b - a > d - c
        short_text, long_text = (right_text, left_text) if swapped else (left_text, right_text)
        scores = [[0.0] * (len(longer) + 1) for _ in range(len(shorter) + 1)]
        matched = set()
        for i in range(len(shorter) - 1, -1, -1):
            for j in range(len(longer) - 1, i - 1, -1):
                if len(shorter) - i > len(longer) - j:
                    continue
                pair_score = SequenceMatcher(None, short_text[shorter[i]], long_text[longer[j]]).ratio()
                pair_score += scores[i + 1][j + 1]
                if len(shorter) - i == len(longer) - j or pair_score >= scores[i][j + 1]:
                    scores[i][j] = pair_score
                    matched.add((i, j))
                else:
                    scores[i][j] = scores[i][j + 1]
        i = 0
        for j, index in enumerate(longer):
            if (i, j) in matched:
                pair = (index, shorter[i]) if swapped else (shorter[i], index)
                result.append((*pair, "replace"))
                i += 1
            else:
                result.append((index, None, "delete") if swapped else (None, index, "insert"))
    return result



def compare_images(left, right, zoom=1.0):
    pages = [page for page in (left, right) if page is not None]
    scale = 660 * zoom / max(max(page.rect.width, page.rect.height) for page in pages)
    raster = [page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False) if page is not None else None
              for page in (left, right)]
    if any(image is None for image in raster):
        return [pixmap(page, scale) if page is not None else None for page in (left, right)], True

    width = max(image.width for image in raster)
    height = max(image.height for image in raster)
    samples = []
    previews = []
    for image in raster:
        preview = QImage(width, height, QImage.Format.Format_RGB32)
        preview.fill(Qt.GlobalColor.white)
        painter = QPainter(preview)
        painter.drawImage(0, 0, QImage(image.samples, image.width, image.height, image.stride,
                                      QImage.Format.Format_RGB888))
        painter.end()
        samples.append(bytes(preview.constBits()))
        previews.append(preview)
    stride = previews[0].bytesPerLine()
    changes = []
    step = 12
    for y in range(0, height, step):
        for x in range(0, width, step):
            right_edge = min(x + step, width)
            bottom = min(y + step, height)
            if any(samples[0][row * stride + x * 4:row * stride + right_edge * 4] !=
                   samples[1][row * stride + x * 4:row * stride + right_edge * 4]
                   for row in range(y, bottom)):
                changes.append(QRect(x, y, right_edge - x, bottom - y))

    for preview, color in zip(previews, (QColor(230, 75, 55, 78), QColor(34, 158, 109, 83))):
        painter = QPainter(preview)
        for rect in changes:
            painter.fillRect(rect, color)
        painter.end()
    return [QPixmap.fromImage(image) for image in previews], bool(changes)


def document_hint(doc):
    from local_ai import document_type
    sample = "\n".join(doc[i].get_text(sort=True)[:6000] for i in range(min(2, len(doc))))
    catalog = json.loads(Path(__file__).with_name("ui_languages.json").read_bytes())
    return sample, document_type(sample, catalog)


def suggested_pdf_name(doc, fallback):
    """Offer a local, editable basename. Never use document text as a path."""
    import unicodedata
    def candidates():
        yield (doc.metadata or {}).get("title") or ""
        if len(doc):
            yield from doc[0].get_text("text").splitlines()[:12]
    try:
        for value in candidates():
            value = "".join(c if not unicodedata.category(c).startswith("C") else " " for c in value)
            value = " ".join(re.sub(r'[<>:"/\\|?*]', " ", value).split()).strip(". ")
            value = re.sub(r"(?i)\.pdf$", "", value)[:80].rstrip(". ")
            if len(value) < 3 or not any(c.isalpha() for c in value):
                continue
            if re.match(r"(?i)^(untitled|unbenannt|con|aux|nul|prn|com\d|lpt\d) *(\.|$)", value):
                continue
            return value + ".pdf"
    except Exception:
        pass
    return fallback


class ReadingPane(QWidget):
    def __init__(self, owner, initial):
        super().__init__()
        self.owner = owner
        layout = QVBoxLayout(self)
        self.files = QComboBox()
        self.files.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for i, session in enumerate(owner.sessions):
            self.files.addItem(f"{i+1} · {session.path.name}")
            self.files.setItemData(i, str(session.path), Qt.ItemDataRole.ToolTipRole)
        self.files.setCurrentIndex(initial)
        layout.addWidget(self.files)
        self.page = QSpinBox()
        self.page.setMinimum(1)
        self.page.setPrefix(owner.ui("PDF-Seite") + " ")
        layout.addWidget(self.page)
        self.area = QScrollArea()
        self.area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image = QLabel()
        self.image.setTextFormat(Qt.TextFormat.PlainText)
        self.area.setWidget(self.image)
        layout.addWidget(self.area, 1)
        self.files.currentIndexChanged.connect(self.select_document)
        self.page.valueChanged.connect(self.draw)
        self.select_document(initial)

    def select_document(self, index):
        self.session = self.owner.sessions[index]
        self.page.blockSignals(True)
        self.page.setMaximum(len(self.session.doc))
        self.page.setSuffix(f" / {len(self.session.doc)}")
        self.page.setValue(self.session.page + 1)
        self.page.blockSignals(False)
        self.draw()

    def draw(self):
        try:
            page = self.session.doc[self.page.value()-1]
            rect = page.rect
            scale = min(3, max(100, self.area.viewport().width()-24)/rect.width, 2400/max(rect.width, rect.height))
            self.image.setPixmap(pixmap(page, scale))
        except Exception as exc:
            self.image.setText(str(exc))
        self.image.adjustSize()
        self.area.verticalScrollBar().setValue(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "session"):
            self.draw()


class CompareDialog(QDialog):
    def __init__(self, parent, left, right, names, pairs, save_review=False):
        super().__init__(parent)
        self.save_review = save_review
        self.language = getattr(parent, "ui_language", "de")
        if parent is not None:
            self.setLayoutDirection(parent.layoutDirection())
        self.ui = parent.ui if parent is not None else lambda text: text
        self.compare_zoom = 1.0
        self.syncing = False
        self.setWindowTitle(self.ui("PDF-Versionen vergleichen"))
        self.resize(1090, 790)
        self.docs = (left, right)
        self.pairs = pairs
        layout = QVBoxLayout(self)
        legend = QLabel(self.ui("Farbige Flächen zeigen Unterschiede.") if save_review else "   ·   ".join((self.ui("Vorher"), self.ui("Nachher"), self.ui("Farbige Flächen zeigen Unterschiede."))))
        legend.setWordWrap(True)
        layout.addWidget(legend)
        self.pages = QComboBox()
        for a, b, tag in pairs:
            state = "+" if a is None else "−" if b is None else "=" if tag == "equal" else "≠"
            self.pages.addItem(f"{a + 1 if a is not None else '–'}  /  {b + 1 if b is not None else '–'}" + ("" if save_review else f"  ·  {state}"))
        layout.addWidget(self.pages)
        self.result = QLabel()
        layout.addWidget(self.result)
        panels = QSplitter()
        self.images = []
        self.areas = []
        for name in names:
            panel = QWidget()
            column = QVBoxLayout(panel)
            heading = QLabel(name)
            heading.setWordWrap(True)
            column.addWidget(heading)
            area = QScrollArea()
            area.setAlignment(Qt.AlignmentFlag.AlignCenter)
            image = QLabel()
            area.setWidget(image)
            column.addWidget(area)
            self.images.append(image)
            self.areas.append(area)
            panels.addWidget(panel)
        layout.addWidget(panels, 1)
        self.diff_text = QPlainTextEdit()
        self.diff_text.setReadOnly(True)
        self.diff_text.setAccessibleName(self.ui("Textänderungen"))
        self.diff_text.setMaximumHeight(145)
        self.diff_text.hide()
        layout.addWidget(self.diff_text)
        controls = QHBoxLayout()
        if not save_review:
            toggle = QCheckBox(self.ui("Textänderungen"))
            toggle.setObjectName("showTextChanges")
            toggle.toggled.connect(self.diff_text.setVisible)
            controls.addWidget(toggle)
        self.sync_scroll = QCheckBox(self.ui("Gemeinsam scrollen"))
        self.sync_scroll.setChecked(True)
        controls.addWidget(self.sync_scroll)
        controls.addWidget(QLabel(self.ui("Gemeinsamer Zoom")))
        self.zoom_control = QSpinBox()
        self.zoom_control.setRange(50, 200)
        self.zoom_control.setSingleStep(25)
        self.zoom_control.setSuffix(" %")
        self.zoom_control.setValue(100)
        self.zoom_control.valueChanged.connect(self.set_compare_zoom)
        controls.addWidget(self.zoom_control)
        layout.addLayout(controls)
        for side, area in enumerate(self.areas):
            for horizontal in (False, True):
                bar = area.horizontalScrollBar() if horizontal else area.verticalScrollBar()
                bar.valueChanged.connect(lambda value, side=side, horizontal=horizontal: self.sync_position(side, horizontal))
        self.sync_scroll.toggled.connect(lambda enabled: (self.sync_position(0, False), self.sync_position(0, True)) if enabled else None)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        if save_review:
            save_button = buttons.addButton(parent.ui("Kopie speichern"), QDialogButtonBox.ButtonRole.AcceptRole)
            save_button.clicked.connect(self.accept)
        next_change = buttons.addButton(self.ui("Weiter") if save_review else self.ui("Nächste Änderung"), QDialogButtonBox.ButtonRole.ActionRole)
        report = buttons.addButton(self.ui("Änderungsbericht speichern"), QDialogButtonBox.ButtonRole.ActionRole)
        report.setVisible(not save_review)
        next_change.clicked.connect(self.next_change)
        report.clicked.connect(self.save_report)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.pages.currentIndexChanged.connect(self.render_pair)
        first_change = next((index for index, pair in enumerate(pairs) if pair[2] != "equal"), 0)
        if first_change:
            self.pages.setCurrentIndex(first_change)
        else:
            self.render_pair(0)

    def sync_position(self, side, horizontal):
        if self.syncing or not self.sync_scroll.isChecked():
            return
        source, target = self.areas[side], self.areas[1 - side]
        source = source.horizontalScrollBar() if horizontal else source.verticalScrollBar()
        target = target.horizontalScrollBar() if horizontal else target.verticalScrollBar()
        self.syncing = True
        try:
            target.setValue(round(source.value() / max(1, source.maximum()) * target.maximum()))
        finally:
            self.syncing = False

    def set_compare_zoom(self, value):
        positions = [(area.horizontalScrollBar().value() / max(1, area.horizontalScrollBar().maximum()),
                      area.verticalScrollBar().value() / max(1, area.verticalScrollBar().maximum())) for area in self.areas]
        self.compare_zoom = value / 100
        self.render_pair(self.pages.currentIndex())
        def restore():
            self.syncing = True
            try:
                for area, (x, y) in zip(self.areas, positions):
                    area.horizontalScrollBar().setValue(round(x * area.horizontalScrollBar().maximum()))
                    area.verticalScrollBar().setValue(round(y * area.verticalScrollBar().maximum()))
            finally:
                self.syncing = False
        QTimer.singleShot(0, restore)

    def next_change(self):
        current = self.pages.currentIndex()
        for offset in range(1, len(self.pairs) + 1):
            index = (current + offset) % len(self.pairs)
            if self.pairs[index][2] != "equal":
                self.pages.setCurrentIndex(index)
                return

    def save_report(self):
        target, _ = QFileDialog.getSaveFileName(self, self.ui("Änderungsbericht speichern"), self.ui("Textänderungen") + ".txt",
                                                "TXT (*.txt)")
        if not target:
            return
        lines = [self.ui("PDF-Versionen vergleichen"), "− " + self.ui("Vorher") + "   + " + self.ui("Nachher"), ""]
        for index, (a, b, tag) in enumerate(self.pairs):
            if tag == "equal":
                continue
            lines.append(self.pages.itemText(index))
            changes = list(text_changes(self.docs[0][a] if a is not None else None,
                                        self.docs[1][b] if b is not None else None))
            if not changes:
                lines.append(self.ui("Bitte mit dem Original abgleichen."))
            for _, old, new in changes:
                for prefix, words in (("−", old), ("+", new)):
                    if words:
                        lines.append(f"  {prefix} " + " ".join(word[4] for word in words))
        try:
            path = Path(target)
            if path.suffix.lower() != ".txt":
                raise ValueError("Bitte einen Dateinamen mit der Endung .txt wählen.")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Bericht konnte nicht gespeichert werden", str(exc))

    def render_pair(self, index):
        a, b, _ = self.pairs[index]
        left = self.docs[0][a] if a is not None else None
        right = self.docs[1][b] if b is not None else None
        images, changed = compare_images(left, right, self.compare_zoom)
        changes = list(text_changes(left, right))
        if not self.save_review:
            from assistants import change_summary
            self.diff_text.setPlainText(change_summary(changes, self.ui) or
                self.ui("Keine passenden Angaben gefunden. Bei Scans kann OCR helfen."))
        scale = 660 * self.compare_zoom / max(max(page.rect.width, page.rect.height) for page in (left, right) if page is not None)
        for side, (page, image) in enumerate(zip((left, right), images)):
            if page is None or not changes:
                continue
            painter = QPainter(image)
            color = QColor(200, 35, 25, 135) if side == 0 else QColor(10, 135, 65, 135)
            for change in changes:
                for word in change[side + 1]:
                    box = pdf.Rect(word[:4]) * page.rotation_matrix
                    painter.fillRect(QRect(round(box.x0 * scale), round(box.y0 * scale),
                                           round(box.width * scale), round(box.height * scale)), color)
            painter.end()
        if left is None or right is None:
            status = "Seite hinzugefügt" if left is None else "Seite entfernt"
        elif changed:
            status = "Sichtbare Unterschiede markiert"
        elif left.rect != right.rect:
            status = "Unterschiedliches Seitenformat"
        elif left.get_text() != right.get_text():
            status = "Unterschied in der Textebene"
        else:
            status = "Keine sichtbaren Unterschiede in der Vorschau"
        different = changed or changes or left is None or right is None or left.rect != right.rect
        summary = self.ui("Unterschiede gefunden" if different else "Keine sichtbaren Unterschiede")
        if not self.save_review:
            if self.language == "de":
                summary = f"{status} · {len(changes)} geänderte Textstellen"
            else:
                summary = f"{self.ui('Textänderungen')} · {len(changes)} · {summary}"
        self.result.setText(summary)
        for label, area, image in zip(self.images, self.areas, images):
            if image is None:
                label.setText("—")
                label.adjustSize()
            else:
                label.setPixmap(image)
                label.resize(image.size())
            area.verticalScrollBar().setValue(0)
            area.horizontalScrollBar().setValue(0)



SCAN_PROFILES = ("Kontrast in Farbe", "Heller Hintergrund in Graustufen")


def enhance_scan(page, profile, dpi=220):
    scale = min(dpi / 72, 2800 / max(page.rect.width, page.rect.height))
    raster = page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False, annots=False)
    samples = raster.samples
    luminance = bytes((77 * r + 150 * g + 29 * b) >> 8 for r, g, b in zip(samples[::3], samples[1::3], samples[2::3]))
    histogram = Counter(luminance)

    def percentile(fraction):
        limit = len(luminance) * fraction
        count = 0
        for value in range(256):
            count += histogram[value]
            if count >= limit:
                return value
        return 255

    black = min(145, percentile(0.006))
    white = max(black + 28, percentile(0.96))
    if profile == SCAN_PROFILES[1]:
        white = max(black + 28, white - 13)
    mapping = bytes(max(0, min(255, round((value - black) * 255 / (white - black)))) for value in range(256))
    colorspace = pdf.csRGB if profile == SCAN_PROFILES[0] else pdf.csGRAY
    result = (samples if colorspace.n == 3 else luminance).translate(mapping)
    return pdf.Pixmap(colorspace, raster.width, raster.height, result, False)


def normalize_text(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def redaction_findings(doc, terms):
    keys = [(term, normalize_text(term)) for term in terms if normalize_text(term)]
    findings = {term: [] for term, _ in keys}

    def inspect(location, values):
        content = normalize_text(" ".join(str(value) for value in values if value is not None))
        for term, key in keys:
            if key in content:
                findings[term].append(location)

    for page in doc:
        number = page.number + 1
        inspect(f"Seite {number} · Text / OCR", [page.get_text(sort=True)])
        for annotation in page.annots():
            inspect(f"Seite {number} · Kommentar", annotation.info.values())
        for field in page.widgets():
            inspect(f"Seite {number} · Formularfeld", [field.field_name, field.field_label, field.field_value])
    inspect("Dokumenteigenschaften", (doc.metadata or {}).values())
    if doc.get_xml_metadata():
        xml = doc.get_xml_metadata()
        try:
            values = list(ElementTree.fromstring(xml).itertext())
        except ElementTree.ParseError:
            values = [xml]
        inspect("XML-Metadaten", [xml, *values])
    for _, title, _ in doc.get_toc():
        inspect("Lesezeichen", [title])
    for name in doc.embfile_names():
        inspect("Dateiname einer Anlage", [name])
    return {term: list(dict.fromkeys(locations)) for term, locations in findings.items() if locations}


def print_sheets(indices, duplex):
    if not duplex:
        return [(index,) for index in indices]
    return [(indices[i], indices[i + 1] if i + 1 < len(indices) else None)
            for i in range(0, len(indices), 2)]


def print_totals(page_count, pages_per_side, duplex, copies):
    sides = (page_count + pages_per_side - 1) // pages_per_side
    sheets = (sides + 1) // 2 if duplex else sides
    return sides * copies, sheets * copies


def print_layout_options(printer):
    mode = getattr(printer, "pdf_scale_mode", "fit")
    count = getattr(printer, "pdf_pages_per_side", 1)
    return (mode if mode in ("fit", "actual") else "fit", count if count in (1, 2, 4) else 1)


def print_sides(indices, printer):
    count = print_layout_options(printer)[1]
    if count == 1:
        return list(indices)
    return [tuple(indices[i:i + count]) for i in range(0, len(indices), count)]


def print_placements(doc, indices, printer):
    """Point-based geometry shared by preview and output; cells never overlap."""
    if indices is None:
        return []
    indices = (indices,) if isinstance(indices, int) else indices
    mode, count = print_layout_options(printer)
    area = printer.pageLayout().paintRectPoints()
    cols, rows = ((1, 1) if count == 1 else ((2, 1) if area.width() > area.height() else (1, 2))) if count != 4 else (2, 2)
    gap = 8 if count > 1 else 0
    width, height = (area.width() - gap * (cols - 1)) / cols, (area.height() - gap * (rows - 1)) / rows
    if width <= 0 or height <= 0:
        raise ValueError("Invalid printable area")
    result = []
    for slot, index in enumerate(indices):
        page = doc[index]
        cell = QRectF(area.x() + (slot % cols) * (width + gap), area.y() + (slot // cols) * (height + gap), width, height)
        ratio = min(width / page.rect.width, height / page.rect.height) if mode == "fit" else 1.0
        target = QRectF(cell.center().x() - page.rect.width * ratio / 2, cell.center().y() - page.rect.height * ratio / 2, page.rect.width * ratio, page.rect.height * ratio)
        clipped = target.width() > cell.width() + .1 or target.height() > cell.height() + .1
        result.append((index, cell, target, clipped))
    return result


def draw_print_side(painter, doc, indices, printer, scale, offset_x=0, offset_y=0, guides=False):
    for index, cell, target, clipped in print_placements(doc, indices, printer):
        def mapped(rect):
            return QRectF((rect.x() - offset_x) * scale, (rect.y() - offset_y) * scale, rect.width() * scale, rect.height() * scale)
        painter.save()
        painter.setClipRect(mapped(cell))
        page = doc[index]
        ratio = target.width() / page.rect.width
        visible = target.intersected(cell)
        source = pdf.Rect((visible.x() - target.x()) / ratio,
                          (visible.y() - target.y()) / ratio,
                          (visible.right() - target.x()) / ratio,
                          (visible.bottom() - target.y()) / ratio)
        # Render only the visible part, including for very large pages at 100%.
        data = page.get_pixmap(matrix=pdf.Matrix(min(ratio * scale, 300 / 72), min(ratio * scale, 300 / 72)), clip=source, alpha=False)
        image = QPixmap.fromImage(QImage(data.samples, data.width, data.height, data.stride, QImage.Format.Format_RGB888))
        painter.drawPixmap(mapped(visible), image, QRectF(image.rect()))
        painter.restore()
        if guides:
            painter.setPen(QPen(QColor("#b91c1c" if clipped else "#94a3b8"), 1, Qt.PenStyle.DashLine))
            painter.drawRect(mapped(cell))


def print_preview_image(doc, index, printer, width):
    sheet = printer.pageLayout().fullRectPoints()
    scale = min(width / sheet.width(), 495 / sheet.height())
    preview = QPixmap(max(1, round(sheet.width() * scale)), max(1, round(sheet.height() * scale)))
    preview.fill(Qt.GlobalColor.white)
    painter = QPainter(preview)
    try:
        draw_print_side(painter, doc, index, printer, scale, guides=True)
    finally:
        painter.end()
    return preview


def print_pages(doc, printer, indices):
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError("Der Druckauftrag konnte nicht gestartet werden.")
    try:
        for i, side in enumerate(print_sides(indices, printer)):
            if i and not printer.newPage():
                raise RuntimeError("Der Drucker hat keine weitere Seite angenommen.")
            area = printer.pageLayout().paintRectPoints()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            draw_print_side(painter, doc, side, printer, printer.resolution() / 72, area.x(), area.y())
    except Exception:
        printer.abort()
        raise
    finally:
        painter.end()
    if printer.printerState() == QPrinter.PrinterState.Error:
        raise RuntimeError("Der Drucker meldet einen Fehler.")



def text_spans(page, textpage=None):
    flags = pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("dict", flags=flags, textpage=textpage)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                yield line["dir"], span


def recognize_page(page, language, tessdata):
    if page.get_text().strip():
        raise ValueError("Diese Seite enthält bereits auswählbaren Text.")
    if page.rotation:
        raise ValueError("Bitte die Seite für OCR zuerst in ihre ursprüngliche Ausrichtung drehen.")
    require_data(language, Path(tessdata))
    pixmap = page.get_pixmap(dpi=200, colorspace=pdf.csRGB, alpha=False, annots=False)
    with pdf.open(stream=pixmap.pdfocr_tobytes(language=language, tessdata=str(tessdata)), filetype="pdf") as recognized:
        layer = recognized[0]
        if not layer.get_text().strip():
            raise ValueError("Auf dieser Seite wurde kein Text erkannt.")
        # Keep Tesseract's Unicode character map and invisible text. The original
        # scan stays untouched; discard the temporary raster from the OCR layer.
        for xref in {image[0] for image in layer.get_images()}:
            layer.delete_image(xref)
        page.show_pdf_page(page.rect, recognized, 0, overlay=True)



def check_pending_redactions(page):
    if any(annot.type[0] == pdf.PDF_ANNOT_REDACT for annot in page.annots()):
        raise ValueError("Diese Seite enthält bereits vorgemerkte Schwärzungen. Bitte diese zuerst separat bearbeiten.")


def replace_span(page, target, value, style=None):
    check_pending_redactions(page)
    if "\n" in value or any(ord(char) < 32 for char in value):
        raise ValueError("Bitte eine einzelne Zeile eingeben.")
    value.encode("cp1252")
    box = pdf.Rect(target["bbox"])
    # A narrow band through the glyphs avoids touching ascenders or descenders on adjacent lines.
    y = min(box.y1 - 0.2, max(box.y0 + 0.2, target["origin"][1] - target["size"] * 0.24))
    band = pdf.Rect(box.x0 + 0.1, y - 0.12, box.x1 - 0.1, y + 0.12)
    for _, other in text_spans(page):
        if other != target and band.intersects(pdf.Rect(other["bbox"])):
            raise ValueError("Die Textbereiche überlappen sich. Dieser Bereich kann nicht einzeln korrigiert werden.")
    name, size, color = style or ("helv", target["size"], pdf.sRGB_to_pdf(target["color"]))
    new_width = pdf.get_text_length(value, fontname=name, fontsize=size)
    if style and (new_width > box.width or size > target["size"] * 1.5):
        raise ValueError("Die gewählte Schrift passt nicht in diesen Textbereich.")
    if new_width > box.width:
        size *= box.width / new_width
        if size < target["size"] * 0.8:
            raise ValueError("Der neue Text ist zu lang für den vorhandenen Platz.")
    page.add_redact_annot(band, fill=False, cross_out=False)
    page.apply_redactions(images=pdf.PDF_REDACT_IMAGE_NONE, graphics=pdf.PDF_REDACT_LINE_ART_NONE)
    if value:
        page.insert_text(target["origin"], value, fontsize=size, fontname=name, color=color)


def paragraph_at(page, point):
    flags = pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("dict", flags=flags)["blocks"]:
        if not pdf.Rect(block["bbox"]).contains(point):
            continue
        lines = block.get("lines", [])
        if not lines or any(line["dir"] != (1.0, 0.0) for line in lines):
            continue
        visible = [[span for span in line["spans"] if span.get("alpha", 255)] for line in lines]
        spans = [span for line in visible for span in line]
        if spans:
            return {"text": "\n".join("".join(span["text"] for span in line) for line in visible),
                    "size": spans[0]["size"], "paragraph": spans, "bbox": block["bbox"]}
    raise ValueError("Hier wurde kein horizontaler Textabsatz gefunden.")


def replace_paragraph(page, target, value, style, bounds=None):
    check_pending_redactions(page)
    font, size, color = style
    bounds = pdf.Rect(target["bbox"] if bounds is None else bounds)
    if bounds.is_empty or not (page.rect * page.derotation_matrix).contains(bounds):
        raise ValueError("Der Textrahmen muss vollständig auf der Seite liegen.")
    trial = page.new_shape()
    if trial.insert_textbox(bounds, value, fontname=font, fontsize=size, color=color) < 0:
        raise ValueError("Der neue Absatz passt nicht in den gewählten Textrahmen.")
    removed = target["paragraph"]
    if bounds != pdf.Rect(target["bbox"]):
        if any(bounds.intersects(pdf.Rect(span["bbox"])) for _, span in text_spans(page)
               if span not in removed and span.get("alpha", 255)):
            raise ValueError("Der neue Textrahmen überlagert anderen Text.")
    bands = []
    for span in removed:
        box = pdf.Rect(span["bbox"])
        y = min(box.y1 - 0.2, max(box.y0 + 0.2, span["origin"][1] - span["size"] * 0.24))
        bands.append(pdf.Rect(box.x0 + 0.1, y - 0.12, box.x1 - 0.1, y + 0.12))
    if any(band.intersects(pdf.Rect(span["bbox"])) for _, span in text_spans(page)
           if span not in removed for band in bands):
        raise ValueError("Der Absatz überlagert anderen Text und kann nicht sicher ersetzt werden.")
    for band in bands:
        page.add_redact_annot(band, fill=False, cross_out=False)
    page.apply_redactions(images=pdf.PDF_REDACT_IMAGE_NONE, graphics=pdf.PDF_REDACT_LINE_ART_NONE)
    if page.insert_textbox(bounds, value, fontname=font, fontsize=size, color=color) < 0:
        raise ValueError("Der Absatz konnte nicht gesetzt werden.")



def redact_area(page, box):
    check_pending_redactions(page)
    for annot in list(page.annots()):
        if annot.rect.intersects(box):
            page.delete_annot(annot)
    for widget in list(page.widgets()):
        if widget.rect.intersects(box):
            page.delete_widget(widget)
    page.add_redact_annot(box, fill=(0, 0, 0), cross_out=False)
    page.apply_redactions(images=pdf.PDF_REDACT_IMAGE_PIXELS, graphics=pdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)



class TransferList(QListWidget):
    MIME = "application/x-pdf-werkbank-page"

    def __init__(self, transfer):
        super().__init__()
        self.transfer = transfer
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)

    def startDrag(self, _):
        if self.currentRow() < 0:
            return
        mime = QMimeData()
        mime.setData(self.MIME, str(self.currentRow()).encode("ascii"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)

    def dragEnterEvent(self, event):
        if isinstance(event.source(), TransferList) and event.source() is not self and event.mimeData().hasFormat(self.MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if not isinstance(event.source(), TransferList) or event.source() is self or not event.mimeData().hasFormat(self.MIME):
            return
        point = event.position().toPoint()
        item = self.itemAt(point)
        index = self.row(item) + int(point.y() >= self.visualItemRect(item).center().y()) if item else self.count()
        row = int(bytes(event.mimeData().data(self.MIME)))
        if self.transfer(event.source(), row, self, index):
            event.acceptProposedAction()


def compose_pdf_mail(path, owner, *, provider=None):
    """Ask the Windows mail client for an interactive draft with one attachment."""
    import ctypes as c

    class Attachment(c.Structure):
        _fields_ = [("reserved", c.c_uint32), ("flags", c.c_uint32), ("position", c.c_uint32),
                    ("path", c.c_wchar_p), ("name", c.c_wchar_p), ("type", c.c_void_p)]

    class Message(c.Structure):
        _fields_ = [("reserved", c.c_uint32), ("subject", c.c_wchar_p), ("body", c.c_wchar_p),
                    ("kind", c.c_wchar_p), ("date", c.c_wchar_p), ("conversation", c.c_wchar_p),
                    ("flags", c.c_uint32), ("origin", c.c_void_p), ("recipient_count", c.c_uint32),
                    ("recipients", c.c_void_p), ("file_count", c.c_uint32), ("files", c.POINTER(Attachment))]

    if provider is None:
        provider = c.WinDLL("mapi32.dll", winmode=0x800).MAPISendMailW  # system32 only
        provider.argtypes = [c.c_size_t, c.c_size_t, c.POINTER(Message), c.c_uint32, c.c_uint32]
        provider.restype = c.c_uint32
    attachment = Attachment(position=0xffffffff, path=str(path), name=path.name)
    message = Message(subject=path.stem, file_count=1, files=c.pointer(attachment))
    # MAPI_DIALOG | MAPI_LOGON_UI. No recipients, no background delivery.
    return provider(0, owner, c.pointer(message), 0x8 | 0x1, 0)


class Session:
    def __init__(self, path, password=None, snapshot=None):
        self.manual_zoom = None
        self.path = Path(path)
        self.doc = pdf.open(stream=snapshot, filetype="pdf") if snapshot is not None else pdf.open(path)
        self.password = password
        if not self.doc.is_pdf or not len(self.doc):
            self.doc.close()
            raise ValueError("Bitte eine lesbare PDF auswählen.")
        if self.doc.needs_pass:
            result = self.doc.authenticate(password or "")
            if not result:
                self.doc.close()
                raise PermissionError("Für diese PDF ist das richtige Passwort erforderlich.")
            if not (result & 4) and not (self.doc.permissions & pdf.PDF_PERM_MODIFY):
                self.doc.close()
                raise PermissionError("Diese PDF beschränkt das Bearbeiten. Bitte das Eigentümerpasswort verwenden.")
        else:
            self.password = None
        self.page = 0
        self.changed = False
        self.history = []
        self.redo_stack = []
        self.recovery_id = uuid.uuid4().hex
        self.recovery_path = self.path.resolve()
        self.recovery_dirty = True
        self.plan_measurements = {}
        self.measure_undo = {}
        self.measure_geometry = {}
        self.plan_saved_token = None
        self.plan_source_stamp = file_signature(self.path) if snapshot is None else None
        self.original_stamp = file_signature(self.path) if self.path.is_file() else None

    def snapshot(self, label):
        content = self.doc.tobytes(encryption=pdf.PDF_ENCRYPT_KEEP)
        if len(content) > 4 * 1024 * 1024:
            # TemporaryFile is removed on close; retained undo states need not
            # keep entire image-heavy documents in memory.
            stored = tempfile.TemporaryFile(mode="w+b")
            try:
                stored.write(content)
                stored.seek(0)
            except Exception:
                stored.close()
                raise
            content = stored
        return [content, self.page, self.changed, label]

    def checkpoint(self, label="PDF bearbeiten"):
        self.history.append(self.snapshot(label))
        del self.history[:-8]

    def restore_edit(self, forward=False, record=True):
        stack, other = (self.redo_stack, self.history) if forward else (self.history, self.redo_stack)
        if stack:
            content, page, changed, label = stack[-1]
            with_current = self.snapshot(label) if record else None
            if hasattr(content, "read"):
                content.seek(0)
                restored = content.read()
            else:
                restored = content
            replacement = pdf.open(stream=restored, filetype="pdf")
            if replacement.needs_pass and not replacement.authenticate(self.password):
                replacement.close()
                raise ValueError("Die gesicherte Änderung konnte nicht geöffnet werden.")
            self.doc.close()
            self.doc = replacement
            self.page, self.changed = page, changed
            self.recovery_dirty = True
            stack.pop()
            if with_current is not None:
                other.append(with_current)
                del other[:-8]
            return label

    def undo(self):
        self.restore_edit(record=False)


class Canvas(QLabel):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.origin = None
        self.band = QRubberBand(QRubberBand.Shape.Rectangle, self)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)
        self.lens_point = None
        self.wheel_remainder = 0

    def wheelEvent(self, event):
        # Only the document consumes vertical wheel movement; sidebars still scroll.
        if not self.window.current or self.origin is not None:
            event.ignore()
            return
        delta = event.angleDelta().y()
        if not delta:
            event.ignore()
            return
        if self.wheel_remainder * delta < 0:
            self.wheel_remainder = 0
        self.wheel_remainder += delta
        steps = int(self.wheel_remainder / 120)
        self.wheel_remainder -= steps * 120
        if steps:
            viewport = self.window.scroll.viewport()
            point = event.position().toPoint()
            anchor = self.mapTo(viewport, point)
            old_scale = self.window.scale
            self.window.change_zoom(0.1 * steps)
            ratio = self.window.scale / old_scale
            mapped = self.mapTo(viewport, QPoint(round(point.x() * ratio), round(point.y() * ratio)))
            horizontal_direction = -1 if self.window.scroll.isRightToLeft() else 1
            for bar, offset in ((self.window.scroll.horizontalScrollBar(), (mapped.x() - anchor.x()) * horizontal_direction),
                                (self.window.scroll.verticalScrollBar(), mapped.y() - anchor.y())):
                bar.setValue(bar.value() + offset)
        event.accept()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        try:
            self.window.paint_measurements(painter)
            if self.lens_point is not None and self.window.current:
                image = self.pixmap()
                visible = self.visibleRegion().boundingRect()
                size = min(180, visible.width(), visible.height())
                point = self.lens_point
                if size > 0 and image and visible.contains(point):
                    x = max(visible.left(), min(point.x()-size//2, visible.right()+1-size))
                    y = max(visible.top(), min(point.y()-size//2, visible.bottom()+1-size))
                    target = QRectF(x, y, size, size)
                    source = QRectF(point.x()+(x-point.x())/3, point.y()+(y-point.y())/3, size/3, size/3)
                    painter.drawPixmap(target, image, source)
                    painter.setPen(QPen(QColor("#007ac2"), 3))
                    painter.drawRect(target.adjusted(1.5, 1.5, -1.5, -1.5))
        finally:
            painter.end()

    def mousePressEvent(self, event):
        if self.window.lens_button.isChecked():
            self.setFocus()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.window.current:
            if self.window.mode in MEASURE_MODES:
                self.setFocus()
                self.window.measure_click(event.position())
                return
            self.origin = event.position().toPoint()
            self.band.setGeometry(QRect(self.origin, QSize()))
            if self.window.mode in ("Markieren", "Schwärzen", "Zuschneiden", "Link", "Feld"):
                self.band.show()

    def mouseMoveEvent(self, event):
        if self.window.lens_button.isChecked() and self.window.current:
            self.lens_point = event.position().toPoint()
            self.update()
            return
        if self.window.mode in MEASURE_MODES and self.window.current:
            self.window.measure_pointer(event.position())
        elif self.origin is not None:
            self.band.setGeometry(QRect(self.origin, event.position().toPoint()).normalized())

    def mouseReleaseEvent(self, event):
        if self.origin is not None:
            origin, endpoint = self.origin, event.position().toPoint()
            rect = QRect(origin, endpoint).normalized()
            self.origin = None
            self.band.hide()
            self.window.annotate(rect, origin, endpoint)

    def leaveEvent(self, event):
        if self.lens_point is not None:
            self.lens_point = None
            self.update()
        if self.window.measure_hover is not None:
            self.window.measure_hover = None
            self.window.measure_cursor = None
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.window.lens_button.isChecked():
            self.window.lens_button.setChecked(False)
            return
        if self.window.mode in MEASURE_MODES:
            if event.key() == Qt.Key.Key_Escape:
                self.window.clear_measure_draft()
                self.update()
                return
            if self.window.mode in ("Fläche messen", "Aussparung messen") and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.window.finish_area()
                return
        super().keyPressEvent(event)


class ScanFieldPreview(QLabel):
    def __init__(self, fields, select):
        super().__init__()
        self.fields, self.select = fields, select
        self.page, self.selected, self.drag = -1, None, None
        self.anchors, self.pick, self.allow_drag = [], None, True
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def bounds(self, field):
        x0, y0, x1, y1 = field["box"]
        return QRectF(x0 * self.width(), y0 * self.height(),
                      (x1 - x0) * self.width(), (y1 - y0) * self.height())

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        for index, field in enumerate(self.fields):
            if field["page"] != self.page:
                continue
            box = self.bounds(field)
            active = index == self.selected
            painter.fillRect(box, QColor(255, 157, 42, 115) if active else QColor(52, 131, 213, 75))
            painter.setPen(QPen(QColor("#9a4900" if active else "#20558c"), 2))
            painter.drawRect(box)
            painter.drawText(box.adjusted(3, 0, -3, 0), Qt.AlignmentFlag.AlignVCenter, field["name"])
        for number, (x, y) in enumerate(self.anchors, 1):
            point = QPointF(x * self.width(), y * self.height())
            painter.setPen(QPen(QColor("#147344"), 2))
            painter.setBrush(QColor("#d7ffe8"))
            painter.drawEllipse(point, 9, 9)
            painter.drawText(QRectF(point.x() - 9, point.y() - 9, 18, 18), Qt.AlignmentFlag.AlignCenter, str(number))
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.pick:
                self.pick([event.position().x() / self.width(), event.position().y() / self.height()])
                return
            if not self.allow_drag:
                return
            order = [i for i, field in enumerate(self.fields) if field["page"] == self.page]
            if self.selected in order:
                order.remove(self.selected)
                order.append(self.selected)
            for index in reversed(order):
                if self.bounds(self.fields[index]).contains(event.position()):
                    self.select(index)
                    self.drag = index, event.position(), self.fields[index]["box"][:]
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    break

    def mouseMoveEvent(self, event):
        if self.drag:
            index, origin, (x0, y0, x1, y1) = self.drag
            delta = event.position() - origin
            dx = min(1 - x1, max(-x0, delta.x() / self.width()))
            dy = min(1 - y1, max(-y0, delta.y() / self.height()))
            self.fields[index]["box"] = [x0 + dx, y0 + dy, x1 + dx, y1 + dy]
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.drag:
            self.mouseMoveEvent(event)
            self.drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)


def component_check(root):
    """Read only bundled files. Never read a document or start the AI."""
    from ocr_languages import LANGUAGES
    problems=[]
    notes={}
    for filename in ["document_tools.py", "local_ai.py", "shared_ai.py", "read_aloud.exe",
                     "pdf-werkbank.ico", "LICENSE", "ki/runtime/llama-server.exe",
                     *("tessdata/"+code+".traineddata" for code in LANGUAGES)]:
        try:
            if not (root/filename).is_file() or (root/filename).stat().st_size==0:
                problems.append(filename)
        except OSError:
            problems.append(filename)
    for filename in ("ui_languages.json","release_notes.json"):
        try:
            data=json.loads((root/filename).read_bytes())
            if not isinstance(data,dict):
                raise ValueError
            news = filename=="release_notes.json"
            if news:
                if data.get("version")!=".".join(map(str,VERSION)) or not isinstance(data.get("notes"),dict):
                    raise ValueError
                data=data["notes"]
            for lang in UI_LANGUAGES:
                if lang=="de" and not news:
                    continue
                entry=data.get(lang)
                if news and isinstance(entry,str) and entry.strip():
                    notes[lang]=entry
                elif news or not isinstance(entry,dict) or not entry.get("Automatischer Selbsttest"):
                    problems.append(filename+" ("+lang+")")
        except (OSError,ValueError,TypeError):
            problems.append(filename)
    return notes, problems


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.sessions = []
        self.measure_points = []
        self.measure_edit = None
        self.measure_assist = "Automatisch"
        self.symbol_category = ""
        self.measure_cursor = None
        self.measure_snap_hit = False
        self.measure_hover = None
        self.recovery = None
        self.grid_mm = 0
        self.transfer_history = []
        self.transfer_redo = []
        self._zoom = 1.0
        self.scale = 1.0
        self.mode = "Lesen"
        self.search_text = ""
        self.form_preview = None
        self.form_jump = None
        self.open_work_dialog = None
        self.thumb_icons = OrderedDict()
        self.page_cache = OrderedDict()
        self.setWindowTitle(APP_TITLE + " " + ".".join(map(str, VERSION)))
        self.release_check = ReleaseCheck(VERSION, self)
        self.release_check.finished.connect(self.show_online_update)
        self.update_process = None
        self.resize(1200, 820)
        self.setMinimumSize(820, 500)
        self.setup_favorites()
        self.restore_appearance(self.favorite_settings)
        QApplication.styleHints().colorSchemeChanged.connect(self.system_appearance)
        shell = QWidget(objectName="shell")
        self.setCentralWidget(shell)
        layout = QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.result_path = None
        self.result_bar = QWidget(objectName="savedResult")
        result_layout = QHBoxLayout(self.result_bar)
        self.result_label = QLabel(); self.result_label.setTextFormat(Qt.TextFormat.PlainText)
        self.result_label.setWordWrap(True)
        result_layout.addWidget(self.result_label, 1)
        self.result_open = QPushButton(self.ui("Ergebnis öffnen")); self.result_open.setObjectName("openSavedResult")
        self.result_folder = QPushButton(self.ui("Ordner anzeigen")); self.result_folder.setObjectName("showResultFolder")
        self.result_mail = QPushButton(self.ui("PDF per E-Mail"))
        self.result_mail.clicked.connect(lambda: self.email_pdf(self.result_path, self.result_stamp))
        result_close = QPushButton(self.ui("Schließen"))
        self.result_open.clicked.connect(self.open_saved_result)
        self.result_folder.clicked.connect(lambda: self.open_saved_result(folder=True))
        result_close.clicked.connect(self.result_bar.hide)
        for button in (self.result_open, self.result_folder, self.result_mail, result_close): result_layout.addWidget(button)
        layout.addWidget(self.result_bar); self.result_bar.hide()

        self.tools = QTabBar()
        self.tools.setDrawBase(False)
        self.tools.setExpanding(False)
        self.groups = [
            ("Datei", [("Häufige Aufgaben", self.common_tasks), ("Bilder & Fotos", self.photos), ("Öffnen", self.open_files), ("Kopie speichern", self.save), ("Drucken", self.print_dialog),
                       ("Vergleichen und speichern", self.compare_and_save),
                       ("Einstellungen übertragen", self.transfer_preferences), ("Arbeitsstand sichern", self.work_backup), ("Explorer-Befehle einrichten", self.configure_explorer),
                       ("Umzugsassistent", self.project_move_dialog),
                       ("USB-Stick vorbereiten", self.offline_tools_dialog),
                       ("Broschürendruck", self.booklet_dialog),
                       ("Arbeitsmappe speichern", self.save_workspace), ("Arbeitsmappe öffnen", self.open_workspace),
                       ("Samsung-Profil", lambda: self.print_dialog(samsung=True)), ("PDF-Standard", self.register_pdf_app)]),
            ("Start", [("Offene Arbeiten", self.show_open_work), ("Öffnen", self.open_files), ("Kopie speichern", self.save), ("Rückgängig", self.undo),
                       ("Wiederholen", self.redo), ("Änderungsverlauf", self.edit_history),
                       ("Suchen", self.search), ("Ordner durchsuchen", self.search_folder), ("Drucken", self.print_dialog)]),
            ("Ansicht", [("Verkleinern", lambda: self.change_zoom(-0.2)), ("Vergrößern", lambda: self.change_zoom(0.2)),
                         ("Sitzung fortsetzen", self.session_options),
                         ("Lesestellen", self.reading_places), ("Vorlesen", self.read_aloud),
                         ("Wörterbuch verwalten", self.manage_ocr_dictionary),
                         ("Zu Seite springen", self.jump_to_page),
                         ("Seitenbreite", self.fit_width), ("Ganze Seite", self.fit_page), ("Miniaturen", self.toggle_thumbs), ("Hilfsraster", self.configure_grid),
                         ("Dunkelmodus", self.choose_appearance), ("Sprache", self.choose_language)]),
            ("Kommentar", [("Lesen", lambda: self.set_mode("Lesen")), ("Text markieren", lambda: self.set_mode("Markieren")),
                            ("Notiz setzen", lambda: self.set_mode("Notiz")), ("Kommentarübersicht", self.review_comments)]),
            ("Seiten", [("Nach links drehen", lambda: self.edit_page("rotate", -90)),
                        ("Nach rechts drehen", lambda: self.edit_page("rotate", 90)),
                        ("Nach vorn", lambda: self.edit_page("move", -1)), ("Nach hinten", lambda: self.edit_page("move", 1)),
                        ("Löschen", lambda: self.edit_page("delete")), ("PDF anhängen", self.append),
                        ("Seiten zwischen PDFs", self.page_transfer_dialog)]),
            ("Bearbeiten", [("Text korrigieren", lambda: self.set_mode("Text")), ("Text einfügen", lambda: self.set_mode("Text einfügen")), ("Text formatieren", lambda: self.set_mode("Textformat")), ("Absatz bearbeiten", lambda: self.set_mode("Absatz")), ("Schwärzen", lambda: self.set_mode("Schwärzen")), ("OCR für diese Seite", self.ocr), ("OCR für das Dokument", lambda: self.ocr(True)), ("OCR-Korrektur", self.correct_ocr), ("OCR-Sprache", self.choose_ocr_language)]),
            ("Werkzeuge", [("Seiten extrahieren", self.extract), ("Scan-PDF verkleinern", self.compress),
                           ("PDF auf Wunschgröße", self.compress_to_size),
                           ("Sichtbare Bilder exportieren", self.export_visible_images),
                           ("Dokument bereinigen", self.clean_document), ("Scanqualität prüfen", self.review_scan_quality),
                           ("PDF-Versionen vergleichen", self.compare), ("Nebeneinander lesen", self.read_together), ("Versandkopie", self.prepare_send), ("PDF per E-Mail", self.email_current_pdf),
                           ("Versandcheck", self.dispatch_check), ("Schwärzung prüfen", self.verify_redaction)]),
            ("Messen", [("Maßstab eingeben", self.set_plan_scale),
                        ("Kalibrieren", lambda: self.start_measure("Kalibrieren")),
                        ("Strecke messen", lambda: self.start_measure("Strecke messen")),
                        ("Fläche messen", lambda: self.start_measure("Fläche messen")),
                        ("Fläche abschließen", self.finish_area), ("Letzte Messung entfernen", self.remove_measurement),
                        ("Messliste", self.measurement_list), ("PDF mit Maßen", self.export_measurements),
                        ("Messoptionen", self.measurement_options), ("Pläne überlagern", self.plan_overlay),
                        ("Aufmaß", self.takeoff_tools), ("Messpunkt verschieben", lambda: self.start_measure("Messpunkt verschieben")),
                        ("Messpunkt zurücksetzen", self.undo_measure_point)]),
            ("Verbessern", [("Scan lesbarer machen", self.scan_cleanup), ("KI-Assistent", self.document_assistant),
                              ("Rechnungsassistent", self.invoice_assistant), ("Formularhilfe", self.form_help)]),
            ("Bilder & Scan", [("Vom Scanner einlesen", self.scan_from_device), ("Mehrseitig scannen", self.scan_stack),
                              ("Samsung → Posteingang", self.quick_samsung_scan),
                              ("Scan-Posteingang", self.scan_inbox), ("Rechnungseingang", self.invoice_review), ("Rechnungsordner", self.invoice_folder), ("Seite zuschneiden", lambda: self.set_mode("Zuschneiden")),
                              ("Bild verschieben", lambda: self.set_mode("Bild verschieben")), ("Bild ersetzen", lambda: self.set_mode("Bild ersetzen")),
                              ("Bild positionieren", lambda: self.set_mode("Bild positionieren"))]),
            ("Dokument", [("Dokumentwerkzeuge", self.document_tools), ("Lesezeichen", self.bookmarks), ("Link einfügen", lambda: self.set_mode("Link")),
                           ("Textbausteine", self.text_snippets),
                           ("Seitenzahlen", self.add_page_numbers), ("Kopf- und Fußzeilen", self.headers_and_footers),
                           ("Anlagen", self.manage_attachments), ("Stempel", lambda: self.set_mode("Stempel"))]),
            ("Export & Schutz", [("Word", self.export_office), ("Excel", lambda: self.export_office(True)),
                                 ("Word mit Layout", lambda: self.export_office(layout=True)),
                                 ("Passwortschutz", self.protect_copy), ("Stapelverarbeitung", self.batch_process),
                                 ("Gespeicherte Abläufe", self.batch_profiles)]),
            ("Archiv & Zugang", [("PDF/A-Archivkopie", self.archive_copy),
                                ("PDF/A mit Originaltext", self.archive_vector_copy),
                                ("PDF/A oder PDF/UA prüfen", self.standard_check), ("Archiv-Check für Ordner", self.archive_check), ("Dubletten prüfen", self.duplicate_check),
                                ("Mögliche doppelte Seiten", self.check_duplicate_pages),
                                ("Vollständigkeit und Fristen", self.check_sequence),
                                ("Lesereihenfolge & Bildbeschreibungen", self.accessible_copy)]),
            ("Signaturen", [("Digital signieren", self.sign_document), ("Signaturen prüfen", self.check_signatures)]),
            ("Formular", [("Feld erstellen", lambda: self.set_mode("Feld")), ("Felder vorschlagen", self.suggest_fields),
                          ("Feldvorlage speichern", self.save_scan_field_template), ("Feldvorlage anwenden", self.use_scan_field_template),
                          ("Ausrichtpunkte speichern", self.set_scan_template_anchors),
                          ("Scan-Stapel mit Feldvorlagen", self.scan_field_batch),
                          ("Scans mit Excel-Zeilen füllen", self.scan_excel_batch),
                          ("Quellen der fertigen PDF", self.show_scan_sources),
                          ("Pflichtfelder prüfen", self.check_required_fields), ("Feste Formularkopie", self.flatten_form_copy),
                          ("Formulare nach Excel", self.export_form_batch),
                          ("Excel-Formularvorlagen", lambda: self.export_form_batch(use_template=True)),
                          ("Formulare aus Excel füllen", self.fill_form_batch),
                          ("Formularlauf fortsetzen", self.resume_form_fill),
                          ("Excel-Eingabevorlage erstellen", self.create_form_entry),
                          ("Feld ausfüllen", lambda: self.set_mode("Formular")), ("Lesen", lambda: self.set_mode("Lesen"))]),
            ("Info", [(f"Info zu {APP_TITLE}", self.show_program_info),
                      ("Offline-Bereitschaft prüfen", self.offline_readiness_dialog)]),
        ]
        self.extend_favorite_commands()
        for name, _ in self.groups:
            self.tools.addTab(self.ui(name))
        self.page_controls = []
        self.setup_simple_toolbar(layout)
        for key, fn in (("Einstellungen", self.rose_settings), ("KI-Assistent", self.toggle_assistant),
                        ("Lesezeichen", self.toggle_outline)):
            self.tools.addAction(self.ui(key),fn)
        self.tools.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.advanced_row = QWidget()
        advanced = QHBoxLayout(self.advanced_row)
        advanced.setContentsMargins(0,0,0,0)
        advanced.addWidget(self.tools,1)
        self.rose_controls(self.advanced_row, advanced)
        layout.addWidget(self.advanced_row)
        ribbon_panel = QWidget(objectName="ribbon")
        self.ribbon = QHBoxLayout(ribbon_panel)
        self.ribbon.setContentsMargins(10, 8, 10, 8)
        self.ribbon_scroll = QScrollArea()
        self.ribbon_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.ribbon_scroll.setWidgetResizable(True)
        self.ribbon_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.ribbon_scroll.setWidget(ribbon_panel)
        layout.addWidget(self.ribbon_scroll)
        self.tools.currentChanged.connect(self.update_ribbon)
        self.tools.setCurrentIndex(1)

        self.tabs = QTabBar()
        self.tabs.setDocumentMode(True)
        self.tabs.setFixedHeight(max(36,self.fontMetrics().height()+20))
        self.tabs.setExpanding(False)
        self.tabs.setTabsClosable(True)
        self.tabs.currentChanged.connect(self.switch_doc)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        layout.addWidget(self.tabs)

        self.splitter = QSplitter()
        self.thumbs = QListWidget()
        self.thumbs.setIconSize(QSize(85, 110))
        self.thumbs.setUniformItemSizes(True)
        self.thumbs.setGridSize(QSize(130, THUMB_HEIGHT))
        self.thumbs.currentRowChanged.connect(self.go_page)
        self.splitter.addWidget(self.thumbs)
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas = Canvas(self)
        self.scroll.setWidget(self.canvas)
        self.fit_timer = QTimer(self, singleShot=True, interval=80)
        self.fit_timer.timeout.connect(self.refit_visible_page)
        self.scroll.viewport().installEventFilter(self)
        self.splitter.addWidget(self.scroll)
        self.splitter.setSizes([170, 1030])
        self.splitter.setStretchFactor(1, 1)
        self.welcome = QWidget()
        welcome = QVBoxLayout(self.welcome)
        welcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.welcome.setObjectName("startSurface")
        self.start_card(welcome)
        self.rose_panels()
        layout.addWidget(self.welcome, 1)
        layout.addWidget(self.splitter, 1)
        self.splitter.hide()

        self.thumbnails = QTimer(self)
        self.thumbnails.timeout.connect(self.next_thumbnail)
        self.thumbs.verticalScrollBar().valueChanged.connect(self.schedule_thumbnails)
        self.thumbs.verticalScrollBar().rangeChanged.connect(self.schedule_thumbnails)
        self.splitter.splitterMoved.connect(self.schedule_thumbnails)
        self.status = QLabel(self.ui("Bereit"))
        self.statusBar().addWidget(self.status, 1)
        self.recovery_warning = QPushButton(self.ui("Sicherung wiederholen"))
        self.recovery_warning.clicked.connect(self.write_recovery)
        self.statusBar().addPermanentWidget(self.recovery_warning)
        self.recovery_warning.hide()
        self.invoice_badge = QPushButton(self.ui("Rechnungen"))
        self.invoice_badge.setToolTip(self.ui("Überwachten Rechnungseingang öffnen"))
        self.invoice_badge.clicked.connect(lambda: self.invoice_folder())
        self.statusBar().addPermanentWidget(self.invoice_badge)
        self.invoice_badge.hide()
        from assistant_actions import install_badge
        install_badge(self)
        work_badge = QPushButton(self.ui("Offene Arbeiten"))
        work_badge.clicked.connect(lambda: self.show_open_work())
        self.statusBar().addPermanentWidget(work_badge)
        navigation = QWidget()
        controls = QHBoxLayout(navigation)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(3)
        for label, delta in (("‹", -1), ("›", 1)):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, step=delta: self.turn(step))
            controls.addWidget(button)
        controls.addSpacing(9)
        self.lens_button = QPushButton("🔍 " + self.ui("Lupe"))
        self.lens_button.setCheckable(True)
        self.lens_button.toggled.connect(self.toggle_lens)
        controls.addWidget(self.lens_button)
        self.zoom_out = QPushButton("−")
        self.zoom_in = QPushButton("+")
        self.zoom_value = QLabel("—")
        self.zoom_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_value.setMinimumWidth(self.zoom_value.fontMetrics().horizontalAdvance("1000 %"))
        for button, label, step in ((self.zoom_out, "Verkleinern", -0.2), (self.zoom_in, "Vergrößern", 0.2)):
            button.setAccessibleName(self.ui(label))
            button.setToolTip(self.ui(label))
            button.clicked.connect(lambda checked=False, delta=step: self.change_zoom(delta))
        controls.addWidget(self.zoom_out)
        controls.addWidget(self.zoom_value)
        controls.addWidget(self.zoom_in)
        self.statusBar().addPermanentWidget(navigation)
        self.set_simple_view(self.favorite_settings.value("view/simple", True, bool), remember=False)
        for key, callback in [("Ctrl+O", self.open_files), ("Ctrl+S", self.save), ("Ctrl+P", self.print_dialog),
                              ("Ctrl+K", self.command_palette),
                              ("Ctrl+G", self.jump_to_page),
                              ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo), ("Ctrl+F", self.search), ("PgUp", lambda: self.turn(-1)),
                              ("PgDown", lambda: self.turn(1)), ("Escape", lambda: self.lens_button.setChecked(False) if self.lens_button.isChecked() else self.set_mode("Lesen"))]:
            action = QAction(self)
            action.setShortcut(key)
            action.triggered.connect(callback)
            self.addAction(action)
        self.release_texts, self.component_issues = component_check(Path(__file__).parent)
        if self.component_issues:
            self.statusBar().showMessage(self.ui("Komponenten prüfen")+" · "+", ".join(self.component_issues),15000)

    @property
    def current(self):
        index = self.tabs.currentIndex()
        return self.sessions[index] if 0 <= index < len(self.sessions) else None

    def rose_controls(self, host, row):
        for key, glyph, callback in (
                ("Miniaturen", "▤", self.toggle_thumbs),
                ("Lesezeichen", "☆", self.toggle_outline),
                ("KI-Assistent", "✦", self.toggle_assistant),
                ("Einstellungen", "⚙", self.rose_settings)):
            b = QToolButton(host)
            b.setObjectName("roseTool")
            if key in ("Miniaturen","Lesezeichen"):
                self.page_controls.append(b)
            b.setToolTip(self.ui(key))
            b.setAccessibleName(self.ui(key))
            b.setText(glyph)
            b.setFixedSize(34, 34)
            b.clicked.connect(lambda checked=False, run=callback: run())
            row.addWidget(b)

    def start_card(self, welcome):
        from PySide6.QtWidgets import QStyle
        card = QWidget(objectName="startCard")
        box = QVBoxLayout(card)
        box.setContentsMargins(32, 24, 32, 26)
        box.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(self.windowIcon().pixmap(52, 52))
        box.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        title = QLabel(APP_TITLE, objectName="roseTitle")
        box.addWidget(title, 0, Qt.AlignmentFlag.AlignHCenter)
        lead = QLabel(self.ui("PDFs öffnen, bearbeiten und drucken"))
        lead.setWordWrap(True)
        lead.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(lead)
        from PySide6.QtCore import QDate, QTimer
        from html import escape
        wishes = self.ui("Danke, dass du PDF Digital nutzt. Ich wünsche dir für 2027 Gesundheit, Glück und viel Zeit für die Menschen, die dir am Herzen liegen.")
        heading = self.ui("Frohes neues Jahr 2027!")
        greeting = QLabel(objectName="newYearGreeting")
        greeting.setTextFormat(Qt.TextFormat.RichText)
        greeting.setText(f'<b style="font-size:115%">✦ {escape(heading)} ✦</b><br>{escape(wishes)}')
        greeting.setWordWrap(True)
        greeting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        greeting.setStyleSheet("QLabel#newYearGreeting { color:#65132e; border:1px solid #dcb28d;"
                              " border-radius:14px; padding:10px 14px;"
                              " background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #fff4dc,stop:1 #ffe3ed); }")
        box.addWidget(greeting)
        clock = QTimer(greeting)
        clock.setSingleShot(True)
        def refresh_greeting():
            today = QDate.currentDate()
            greeting.setVisible(QDate(2027, 1, 1) <= today < QDate(2027, 1, 8))
            if today < QDate(2027, 1, 8):
                from PySide6.QtCore import QDateTime
                delay = QDateTime.currentDateTime().msecsTo(today.addDays(1).startOfDay())
                clock.start(max(1000, min(delay, 86400000)))
        clock.timeout.connect(refresh_greeting)
        refresh_greeting()
        box.addSpacing(8)
        row = QHBoxLayout()
        for key, icon, fn in (
                ("PDF öffnen", "SP_DialogOpenButton", self.open_files),
                ("Neues PDF", "SP_FileIcon", self.new_blank_pdf),
                ("Scannen", "SP_ComputerIcon", self.scan_stack)):
            b = QPushButton(self.ui(key))
            b.setIcon(self.style().standardIcon(getattr(QStyle.StandardPixmap, icon)))
            b.setMinimumHeight(46)
            b.setObjectName("rosePrimary" if key == "PDF öffnen" else "roseStart")
            b.clicked.connect(lambda checked=False, run=fn: run())
            row.addWidget(b)
        box.addLayout(row)
        welcome.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)

    def new_blank_pdf(self):
        name, _ = QFileDialog.getSaveFileName(self, self.ui("Neues PDF"), self.ui("Neues PDF")+".pdf",
                                              "PDF (*.pdf)", options=QFileDialog.Option.DontConfirmOverwrite)
        if not name:
            return
        path = Path(name if name.lower().endswith(".pdf") else name+".pdf")
        try:
            with pdf.open() as blank:
                blank.new_page(width=595, height=842)
                data = blank.tobytes()
            with path.open("xb") as stream:
                stream.write(data)
        except FileExistsError:
            QMessageBox.warning(self, self.ui("Neues PDF"), self.ui("Bitte einen anderen Dateinamen wählen."))
            return
        except OSError as exc:
            self.file_error(exc, saving=True)
            return
        self.open_path(str(path))

    def rose_settings(self):
        d = QDialog(self)
        d.setWindowTitle(self.ui("Einstellungen"))
        d.setObjectName("roseSettings")
        box = QVBoxLayout(d)
        box.setContentsMargins(20, 20, 20, 20)
        box.addWidget(QLabel(self.ui("Einstellungen"), objectName="roseHeading"))
        simple = QCheckBox(self.ui("Einfache Ansicht"))
        simple.setChecked(not self.simple_panel.isHidden())
        simple.toggled.connect(self.set_simple_view)
        box.addWidget(simple)
        for key, fn in (("Darstellung", self.choose_appearance), ("Sprache", self.choose_language),
                        ("Werkzeugleiste anpassen", self.customize_toolbar), ("Sitzung fortsetzen", self.session_options)):
            b = QPushButton(self.ui(key))
            b.clicked.connect(lambda checked=False, run=fn: (d.accept(),run()))
            box.addWidget(b)
        close = QPushButton(self.ui("Schließen"), objectName="rosePrimary")
        close.clicked.connect(d.accept)
        box.addWidget(close)
        d.exec()
        d.deleteLater()

    def toggle_outline(self):
        if not self.current:
            return
        if not self.outline_panel.isHidden():
            self.outline_panel.hide()
            self.thumbs.show()
            self.schedule_thumbnails()
            return
        self.thumbs.hide()
        self.thumbnails.stop()
        self.populate_outline()
        self.outline_panel.show()

    def populate_outline(self):
        self.rose_outline.clear()
        if not self.current:
            return
        try:
            outline = self.current.doc.get_toc()
        except (RuntimeError, ValueError):
            return
        for level, title, page in outline:
            if 1 <= page <= len(self.current.doc):
                item = QListWidgetItem("  " * min(6,max(0,level-1)) + title)
                item.setToolTip(title)
                item.setData(Qt.ItemDataRole.UserRole, page-1)
                self.rose_outline.addItem(item)

    def rose_panels(self):
        from PySide6.QtWidgets import QGraphicsDropShadowEffect
        shadow = QGraphicsDropShadowEffect(self.canvas)
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(48, 16, 29, 55))
        self.canvas.setGraphicsEffect(shadow)
        self.scroll.setObjectName("paperDesk")
        self.outline_panel = QWidget()
        left = QVBoxLayout(self.outline_panel)
        left.setContentsMargins(4, 6, 4, 6)
        self.rose_outline = QListWidget()
        self.rose_outline.setAccessibleName(self.ui("Lesezeichen"))
        self.rose_outline.itemClicked.connect(lambda item: self.thumbs.setCurrentRow(item.data(Qt.ItemDataRole.UserRole)))
        self.rose_outline.itemActivated.connect(lambda item: self.thumbs.setCurrentRow(item.data(Qt.ItemDataRole.UserRole)))
        left.addWidget(self.rose_outline, 1)
        edit = QPushButton(self.ui("Lesezeichen")+" …")
        edit.clicked.connect(lambda: (self.bookmarks(),self.populate_outline()))
        left.addWidget(edit)
        self.splitter.insertWidget(0,self.outline_panel)
        self.outline_panel.hide()
        self.ai_panel = QScrollArea()
        self.ai_panel.setObjectName("roseSide")
        self.ai_panel.setWidgetResizable(True)
        self.ai_panel.setMinimumWidth(210)
        self.ai_panel.setMaximumWidth(360)
        inner = QWidget(objectName="roseInner")
        box = QVBoxLayout(inner)
        box.setContentsMargins(12, 14, 12, 14)
        title = QLabel("✦  "+self.ui("KI-Assistent"), objectName="roseHeading")
        title.setWordWrap(True)
        box.addWidget(title)
        self.ai_page = QLabel()
        self.ai_page.setTextFormat(Qt.TextFormat.PlainText)
        self.ai_page.setWordWrap(True)
        box.addWidget(self.ai_page)
        for i,key in enumerate(("Was bedeutet das?", "Aufgaben und Fristen", "Dateiname", "Antwortentwurf", "Versandcheck")):
            b = QPushButton(self.ui(key))
            b.setObjectName("rosePrimary" if i==0 else "roseOption")
            b.clicked.connect(lambda checked=False, n=i: self.document_assistant(initial_tab=n))
            box.addWidget(b)
        b = QPushButton(self.ui("KI-Textvorschläge"))
        b.clicked.connect(lambda: self.ai_text())
        box.addWidget(b)
        box.addStretch(1)
        b = QPushButton(self.ui("Schließen"))
        b.clicked.connect(self.ai_panel.hide)
        box.addWidget(b)
        self.ai_panel.setWidget(inner)
        self.splitter.addWidget(self.ai_panel)
        self.ai_panel.hide()
        self.splitter.setSizes([180,160,900,272])
        self.splitter.setStretchFactor(2,1)
        self.splitter.setCollapsible(2,False)

    def toggle_assistant(self):
        if not self.current:
            return self.document_assistant()
        self.ai_panel.setVisible(self.ai_panel.isHidden())
        if self.ai_panel.isVisible():
            sizes = self.splitter.sizes()
            desired = min(360, max(240, self.ai_panel.widget().minimumSizeHint().width()+8))
            sizes[2] = max(120, sizes[2]+sizes[3]-desired)
            sizes[3] = desired
            self.splitter.setSizes(sizes)

    def system_appearance(self, scheme):
        if self.follow_system:
            self.apply_appearance(scheme == Qt.ColorScheme.Dark)

    def restore_appearance(self, settings):
        self.follow_system = not settings.contains("view/dark-mode")
        if self.follow_system:
            self.system_appearance(QApplication.styleHints().colorScheme())
        else:
            self.apply_appearance(settings.value("view/dark-mode", False, bool))



    def apply_appearance(self, dark):
        app = QApplication.instance()
        if not hasattr(app, "_werkbank_default_style"):
            app._werkbank_default_style = app.style().name()
            app._werkbank_default_palette = QPalette(app.palette())
            if app.palette().color(QPalette.ColorRole.Window).lightness() < 128:
                app._werkbank_default_style = "Fusion"
                app._werkbank_default_palette = QStyleFactory.create("Fusion").standardPalette()
        if getattr(app, "_werkbank_dark", None) != dark:
            style = QStyleFactory.create("Fusion" if dark else app._werkbank_default_style)
            if style is not None:
                app.setStyle(style)
            app.setPalette(dark_palette() if dark else app._werkbank_default_palette)
            app._werkbank_dark = dark
        self.dark_mode = dark
        ink, accent, tint, panel, line, desk = (
            ("#edf3fa","#ffafc4","#492737","#23212a","#664151","#151419") if dark else
            ("#391e29","#8f1438","#fbe7ed","#ffffff","#e5cbd4","#ede7ea"))
        self.setStyleSheet((DARK_STYLE if dark else STYLE) + """
        QWidget#shell, QStatusBar, QToolBar#favorites {background:%P; color:%I;}
        QTabBar, QWidget#shell QLabel, QStatusBar QLabel, QWidget#roseInner QLabel, QDialog#roseSettings QCheckBox {color:%I;}
        QTabBar {background:%P;}
        QToolBar {border:none; spacing:2px; padding:3px;}
        QToolButton {border:none; border-radius:6px; color:%I; padding:5px 7px;}
        QToolButton#roseTool {font-size:19px; color:%A; padding:0;}
        QToolButton:hover, QPushButton:hover, QTabBar::tab:hover {background:%T; color:%A;}
        QToolButton:disabled, QPushButton:disabled {color:#93878c;}
        QTabBar::tab {background:%P; color:%I; padding:6px 12px;}
        QTabBar::tab:selected {background:%T; color:%A; border-bottom:2px solid %A;}
        QWidget#ribbon, QWidget#roseInner, QDialog#roseSettings {background:%P; color:%I;}
        QListWidget {background:%P; color:%I;}
        QListWidget::item:selected {background:%T; color:%A;}
        QSplitter::handle {background:%L;}
        QScrollArea#paperDesk, QScrollArea#paperDesk > QWidget#qt_scrollarea_viewport {background:%D;}
        QWidget#startSurface {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 %T,stop:1 %P);}
        QWidget#startCard {border-radius:18px; border:1px solid %L; background:%P;}
        QWidget#shell QLabel#roseTitle {font-size:32px; font-weight:700; color:%A;}
        QWidget#roseInner QLabel#roseHeading, QLabel#roseHeading {font-size:18px; font-weight:600; color:%A;}
        QPushButton {border:1px solid %L; border-radius:7px; color:%I; background:%P;}
        QPushButton#rosePrimary {background:#94163c; color:white; border:1px solid #94163c;}
        QPushButton#rosePrimary:hover {background:#b22350;}
        QPushButton:focus, QToolButton:focus {border:1px solid %A;}
        """.replace("%I",ink).replace("%A",accent).replace("%T",tint).replace("%P",panel)
           .replace("%L",line).replace("%D",desk))

    def choose_appearance(self):
        choices = (self.ui("Hell"), self.ui("Dunkel"), self.ui("Systemstandard"))
        choice, ok = QInputDialog.getItem(self, self.ui("Dunkelmodus"), self.ui("Darstellung"),
                                          choices, 2 if self.follow_system else int(self.dark_mode), editable=False)
        if ok:
            if choice == choices[2]:
                self.favorite_settings.remove("view/dark-mode")
            else:
                self.favorite_settings.setValue("view/dark-mode", choice == choices[1])
            self.favorite_settings.sync()
            self.restore_appearance(self.favorite_settings)
            if self.favorite_settings.status() != QSettings.Status.NoError:
                self.error(self.ui("Die Darstellung konnte für den nächsten Start nicht gespeichert werden."))

    def ui(self, text):
        return self.ui_words.get(text, text)

    def ui_format(self, template, *values):
        try:
            return self.ui(template).format(*values)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            return template.format(*values)

    def ui_columns(self, labels):
        return tuple(map(self.ui, labels))

    def choose_language(self):
        labels = {f"{name} ({code})": code for code, name in UI_LANGUAGES.items()}
        current = self.favorite_settings.value("view/language", self.ui_language, str)
        selected = list(UI_LANGUAGES).index(current) if current in UI_LANGUAGES else 0
        choice, ok = QInputDialog.getItem(self, self.ui("Sprache"), self.ui("Sprache auswählen"),
                                          list(labels), selected, editable=False)
        if ok:
            self.favorite_settings.setValue("view/language", labels[choice])
            self.favorite_settings.sync()
            if self.favorite_settings.status() == QSettings.Status.NoError:
                QMessageBox.information(self, self.ui("Sprache"), self.ui("Die Sprache wird beim nächsten Start verwendet."))
            else:
                self.error(self.ui("Die Sprache konnte nicht gespeichert werden."))

    def setup_favorites(self):
        self.favorite_commands = {
            "scan": ("Scannen", self.scan_stack),
            "quick-scan": ("Samsung → Posteingang", self.quick_samsung_scan),
            "inbox": ("Scan-Posteingang", self.scan_inbox),
            "folder": ("Ordnersuche", self.search_folder),
            "duplex": ("Samsung-Duplex", lambda: self.print_dialog(samsung=True)),
            "booklet": ("Broschürendruck", self.booklet_dialog),
            "open": ("PDF öffnen", self.open_files),
            "save": ("Kopie speichern", self.save),
            "archive": ("PDF/A-Archiv", self.archive_copy),
            "compare": ("PDFs vergleichen", self.compare),
        }
        self.favorite_settings = QSettings("PDF Werkbank", "PDF Werkbank")
        self.ui_language = self.favorite_settings.value("view/language", "de", str)
        self.ui_words = {}
        if self.ui_language not in UI_LANGUAGES:
            self.ui_language = "de"
        if self.ui_language != "de":
            try:
                catalog = Path(__file__).with_name("ui_languages.json")
                words = json.loads(catalog.read_text(encoding="utf-8"))[self.ui_language]
                if not isinstance(words, dict):
                    raise ValueError("Invalid translation catalog")
                self.ui_words = words
            except (OSError, ValueError, KeyError, TypeError):
                self.ui_language = "de"
        if self.ui_language in ("ar", "he"):
            self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.profile_commands()
        defaults = DEFAULT_FAVORITES
        saved = self.favorite_settings.value("toolbar/favorites", defaults)
        if not isinstance(saved, list):
            saved = defaults
        self.favorite_keys = list(dict.fromkeys(key for key in saved if isinstance(key, str) and key in self.favorite_commands))
        self.favorite_actions = []
        self.favorite_toolbar = QToolBar(self.ui("Angeheftete Funktionen"), self)
        self.favorite_toolbar.setObjectName("favorites")
        self.favorite_toolbar.setMovable(False)
        self.favorite_toolbar.setFloatable(False)
        self.favorite_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.favorite_toolbar)
        button = QToolButton()
        button.setText(self.ui("Favoriten"))
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.favorite_menu = QMenu(button)
        button.setMenu(self.favorite_menu)
        self.favorite_toolbar.addWidget(button)
        self.common_tasks_action = self.favorite_toolbar.addAction(self.ui("Häufige Aufgaben"))
        self.common_tasks_action.setObjectName("commonTasksShortcut")
        self.common_tasks_action.triggered.connect(self.common_tasks)
        self.tool_search_action = self.favorite_toolbar.addAction(self.ui("Werkzeuge suchen"))
        self.tool_search_action.triggered.connect(self.search_tools)
        self.populate_favorite_menu()
        self.refresh_favorites()

    def profile_commands(self):
        for key in [key for key in self.favorite_commands if key.startswith("profile:")]:
            self.favorite_commands.pop(key)
        for name in sorted(self.read_batch_profiles(self.favorite_settings)):
            self.favorite_commands[f"profile:{name}"] = (f"Ablauf: {name}", lambda name=name: self.start_profile(name))

    def populate_favorite_menu(self):
        self.favorite_menu.clear()
        customize = self.favorite_menu.addAction(self.ui("Werkzeugleiste anpassen"))
        customize.triggered.connect(self.customize_toolbar)
        self.favorite_menu.addSeparator()
        profiles = self.favorite_menu.addMenu(self.ui("Gespeicherte Abläufe"))
        profiles.setEnabled(any(key.startswith("profile:") for key in self.favorite_commands))
        for key, (label, _) in self.favorite_commands.items():
            if key.startswith("tool:"):
                continue  # The searchable editor lists the complete tool catalogue.
            action = (profiles if key.startswith("profile:") else self.favorite_menu).addAction(self.ui(label))
            action.setCheckable(True)
            action.setChecked(key in self.favorite_keys)
            action.toggled.connect(lambda checked, key=key: self.pin_favorite(key, checked))

    def pin_favorite(self, key, enabled):
        keys = list(self.favorite_keys)
        if enabled and key not in keys:
            keys.append(key)
        elif not enabled and key in keys:
            keys.remove(key)
        try:
            self.save_favorites(keys)
        except (ValueError, OSError) as exc:
            self.error(exc)

    def extend_favorite_commands(self):
        for _, commands in self.groups:
            for label, callback in commands:
                if not any(callback == run for _, run in self.favorite_commands.values()):
                    key = "KI-Textvorschläge" if label == "KI-Assistent" else label
                    self.favorite_commands.setdefault("tool:" + key, (label, callback))
        saved = self.favorite_settings.value("toolbar/favorites", DEFAULT_FAVORITES)
        if not isinstance(saved, list): saved = DEFAULT_FAVORITES
        self.favorite_keys = list(dict.fromkeys(key for key in saved if isinstance(key, str) and key in self.favorite_commands))[:100]
        self.populate_favorite_menu()
        self.refresh_favorites()

    def save_favorites(self, keys):
        if len(keys) > 100 or len(set(keys)) != len(keys) or any(key not in self.favorite_commands for key in keys):
            raise ValueError(self.ui("Höchstens 100 Werkzeuge auswählen."))
        previous = self.favorite_settings.value("toolbar/favorites", DEFAULT_FAVORITES)
        self.favorite_settings.setValue("toolbar/favorites", list(keys))
        self.favorite_settings.sync()
        if self.favorite_settings.status() != QSettings.Status.NoError:
            self.favorite_settings.setValue("toolbar/favorites", previous)
            self.favorite_settings.sync()
            raise OSError(self.ui("Die Einträge konnten nicht gespeichert werden."))
        self.favorite_keys = list(keys)
        self.refresh_favorites()

    def search_tools(self):
        self.profile_commands()
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Werkzeuge suchen"))
        dialog.setLayoutDirection(self.layoutDirection())
        layout = QVBoxLayout(dialog)
        search = QLineEdit()
        search.setObjectName("toolSearchQuery")
        search.setPlaceholderText(self.ui("Suchen"))
        search.setAccessibleName(self.ui("Werkzeuge suchen"))
        search.setClearButtonEnabled(True)
        layout.addWidget(search)
        rows = QListWidget()
        rows.setObjectName("toolSearchResults")
        layout.addWidget(rows)
        explanation = QLabel(self.ui("Wähle ein Werkzeug, um die Erklärung zu sehen."))
        explanation.setObjectName("toolSearchExplanation")
        explanation.setTextFormat(Qt.TextFormat.PlainText)
        explanation.setWordWrap(True)
        explanation.setAccessibleName(self.ui("Werkzeugerklärung"))
        layout.addWidget(explanation)
        empty = QLabel(self.ui("Keine passenden Werkzeuge."))
        layout.addWidget(empty)
        buttons = QDialogButtonBox()
        run = buttons.addButton(self.ui("Öffnen"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.ui("Abbrechen"), QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(buttons)
        commands = dict(self.favorite_commands)
        commands['update-center'] = ("Update", self.open_update_center)
        descriptions = {
            "Seiten extrahieren": "Ausgewählte Seiten als eigene PDF speichern.",
            "PDF anhängen": "Eine weitere PDF an das aktuelle Dokument anhängen.",
            "Scan-PDF verkleinern": "Die Dateigröße einer gescannten PDF verringern. Die Bildqualität kann sich ändern.",
            "OCR für das Dokument": "Text in gescannten Seiten erkennen und durchsuchbar machen. Ergebnisse anschließend prüfen.",
            "Drucken": "Seitenvorschau und Druckeinstellungen öffnen, bevor du den Druckauftrag sendest.",
            "Kopie speichern": "Das bearbeitete Dokument als PDF-Datei speichern. Den Zielnamen im Speicherdialog prüfen.",
            "Update": "Nach einer neuen Programmversion suchen und die Aktualisierung vorbereiten.",
        }
        groups = {label: group for group, entries in self.groups for label, _ in entries}
        def explain(current, previous=None):
            run.setEnabled(current is not None)
            if current is None:
                explanation.setText(self.ui("Wähle ein Werkzeug, um die Erklärung zu sehen."))
                return
            key = current.data(Qt.ItemDataRole.UserRole)
            label = commands[key][0]
            if key.startswith('profile:'):
                text = self.ui("Den ausgewählten gespeicherten Ablauf öffnen.")
            elif label in descriptions:
                text = self.ui(descriptions[label])
            else:
                group = groups.get(label)
                text = self.ui_format("Bereich: {0}", self.ui(group)) if group else self.ui(label)
            explanation.setText(text)
        # Localized everyday terms supplement labels; they never run a command.
        aliases = {
            "Seiten extrahieren": "Seiten rausnehmen herausnehmen herausholen abtrennen einzeln speichern",
            "PDF anhängen": "PDF zusammenfügen verbinden kombinieren zusammenführen",
            "Scan-PDF verkleinern": "Dateigröße reduzieren komprimieren kleinere Datei",
            "OCR für das Dokument": "Text erkennen Texterkennung Scan durchsuchbar machen",
            "Drucken": "Papier ausdrucken Druckvorschau",
            "Kopie speichern": "Speichern unter Datei kopieren neue Kopie",
        }
        def normalize(value):
            folded = unicodedata.normalize('NFKD', value.casefold()).replace('ı', 'i')
            return ''.join(ch for ch in folded if not unicodedata.combining(ch))
        def fill(query):
            rows.clear()
            tokens = normalize(query).split()
            for key, (label, callback) in commands.items():
                text = (self.ui("Gespeicherte Abläufe") + " · " + key[8:]) if key.startswith('profile:') else self.ui(label)
                terms = text + ' ' + self.ui(aliases[label]) if label in aliases and not key.startswith('profile:') else text
                if all(token in normalize(terms) for token in tokens):
                    item = QListWidgetItem(text)
                    item.setData(Qt.ItemDataRole.UserRole, key)
                    rows.addItem(item)
            rows.setCurrentRow(-1)
            run.setEnabled(False)
            empty.setVisible(rows.count() == 0)
        rows.currentItemChanged.connect(explain)
        rows.itemDoubleClicked.connect(lambda item: dialog.accept())
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        search.textChanged.connect(fill)
        fill("")
        dialog.resize(580, 520)
        search.setFocus()
        if dialog.exec() == QDialog.DialogCode.Accepted and rows.currentItem():
            callback = commands[rows.currentItem().data(Qt.ItemDataRole.UserRole)][1]
            dialog.hide()
            callback()

    def customize_toolbar(self):
        self.profile_commands()
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Werkzeugleiste anpassen"))
        dialog.setLayoutDirection(self.layoutDirection())
        layout = QVBoxLayout(dialog)
        hint = QLabel(self.ui("Werkzeuge anhaken und durch Ziehen sortieren. Nur Speichern übernimmt die Auswahl."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        search = QLineEdit()
        search.setPlaceholderText(self.ui("Suchen"))
        search.setAccessibleName(self.ui("Suchen"))
        layout.addWidget(search)
        rows = QListWidget()
        rows.setObjectName("toolbar-tools")
        rows.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        rows.setDefaultDropAction(Qt.DropAction.MoveAction)
        rows.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(rows)

        def filter_rows(query):
            for i in range(rows.count()):
                item = rows.item(i)
                item.setHidden(query.casefold() not in item.text().casefold())

        def fill(keys):
            rows.clear()
            keys = [key for key in keys if key in self.favorite_commands]
            for key in keys + [key for key in self.favorite_commands if key not in keys]:
                label = self.favorite_commands[key][0]
                text = (self.ui("Gespeicherte Abläufe") + " · " + key[len("profile:"):]) if key.startswith("profile:") else self.ui(label)
                item = QListWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, key)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
                item.setCheckState(Qt.CheckState.Checked if key in keys else Qt.CheckState.Unchecked)
                rows.addItem(item)
            filter_rows(search.text())

        def move(delta):
            source = rows.currentRow()
            target = source + delta
            while 0 <= target < rows.count() and rows.item(target).isHidden(): target += delta
            if source >= 0 and 0 <= target < rows.count():
                item = rows.takeItem(source)
                rows.insertItem(target, item)
                rows.setCurrentItem(item)

        controls = QHBoxLayout()
        for label, callback in (("Nach oben", lambda: move(-1)), ("Nach unten", lambda: move(1)),
                                ("Standardauswahl", lambda: fill(DEFAULT_FAVORITES))):
            button = QPushButton(self.ui(label))
            button.clicked.connect(callback)
            controls.addWidget(button)
        layout.addLayout(controls)
        buttons = QDialogButtonBox()
        buttons.addButton(self.ui("Speichern"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.ui("Abbrechen"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        search.textChanged.connect(filter_rows)
        fill(self.favorite_keys)
        dialog.resize(580, 600)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            keys = [rows.item(i).data(Qt.ItemDataRole.UserRole) for i in range(rows.count())
                    if rows.item(i).checkState() == Qt.CheckState.Checked]
            try:
                self.save_favorites(keys)
                self.populate_favorite_menu()
                return
            except (ValueError, OSError) as exc:
                self.error(exc)

    def refresh_favorites(self):
        for action in self.favorite_actions:
            self.favorite_toolbar.removeAction(action)
            action.deleteLater()
        self.favorite_actions.clear()
        for key in self.favorite_keys:
            if key not in self.favorite_commands:
                continue
            label, callback = self.favorite_commands[key]
            action = self.favorite_toolbar.addAction(self.ui(label))
            action.triggered.connect(lambda _=False, run=callback: run())
            self.favorite_actions.append(action)

    def transfer_preferences(self):
        action, ok = QInputDialog.getItem(self, self.ui("Einstellungen übertragen"), self.ui("Aktion"),
                                          ["Einstellungen exportieren", "Einstellungen importieren"], editable=False)
        if not ok:
            return
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        try:
            if action == "Einstellungen exportieren":
                path, _ = QFileDialog.getSaveFileName(self, action, "PDF-Werkbank-Einstellungen.json",
                                                      "Einstellungspaket (*.json)")
                if path:
                    target = Path(path if path.lower().endswith(".json") else path + ".json")
                    atomic_write(target, export_package(settings))
                    self.statusBar().showMessage(self.ui("Einstellungspaket gespeichert."), 6500)
                return
            path, _ = QFileDialog.getOpenFileName(self, action, "", "Einstellungspaket (*.json)")
            if not path:
                return
            groups = read_package(Path(path))
            dialog = QDialog(self)
            dialog.setWindowTitle(self.ui("Einstellungsgruppen übernehmen"))
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel(self.ui("Ausgewählte Gruppen ersetzen deine derzeitigen Einstellungen dieser Gruppe.")))
            choices = {}
            for key, label in GROUPS.items():
                if key in groups:
                    choices[key] = QCheckBox(label)
                    choices[key].setChecked(True)
                    layout.addWidget(choices[key])
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            selected = {key: groups[key] for key, check in choices.items() if check.isChecked()}
            if not selected:
                return
            import_groups(settings, selected)
            if settings.status() != QSettings.Status.NoError:
                raise OSError("Die Einstellungen konnten nicht gespeichert werden.")
            self.favorite_settings.sync()
            self.profile_commands()
            keys = self.favorite_settings.value("toolbar/favorites", DEFAULT_FAVORITES)
            self.favorite_keys = [key for key in keys if key in self.favorite_commands]
            self.populate_favorite_menu()
            self.refresh_favorites()
            self.statusBar().showMessage(self.ui("Ausgewählte Einstellungsgruppen übernommen."), 6500)
        except (OSError, ValueError, TypeError) as exc:
            self.error(exc)

    @staticmethod
    def read_batch_profiles(settings):
        try:
            profiles = json.loads(settings.value("batch/profiles", "{}", str))
            if isinstance(profiles, dict):
                return {name: steps for name, steps in profiles.items() if isinstance(steps, list)
                        and steps and all(step in ("ocr", "rotate", "compress") for step in steps)}
        except ValueError:
            pass
        return {}

    def start_profile(self, name):
        steps = self.read_batch_profiles(self.favorite_settings).get(name)
        if not steps:
            self.error(self.ui("Dieser gespeicherte Ablauf ist nicht mehr vorhanden."))
            return
        paths, _ = QFileDialog.getOpenFileNames(self, self.ui_format('Dateien für „{0}“ auswählen', name), "", "PDF-Dateien (*.pdf)")
        if paths:
            self.run_batch(paths, steps)

    def command_palette(self):
        aliases = {"Samsung → Posteingang": "schnellscan wia scanner",
                   "Ordner durchsuchen": "ordnersuche index finden",
                   "Broschürendruck": "heft falten duplex",
                   "Arbeitsmappe öffnen": "projekt vorgang tabs",
                   "Arbeitsmappe speichern": "projekt vorgang tabs",
                   "PDF anhängen": "zusammenfügen zusammenfuegen zusammenführen verbinden merge combine pdf",
                   "Scan-PDF verkleinern": "komprimieren dateigröße dateigroesse reduzieren compress shrink pdf",
                   "Seiten extrahieren": "aufteilen trennen split extract pdf",
                   "Schwärzen": "unkenntlich entfernen redigieren redact",
                   "OCR für das Dokument": "texterkennung durchsuchbar text recognition searchable pdf"}

        def key(text):
            return "".join(char for char in unicodedata.normalize("NFKD", text.casefold())
                           if not unicodedata.combining(char))

        commands = [(self.ui(label), self.ui(group), callback,
                     key(f"{self.ui(label)} {self.ui(group)} {label} {group} "
                         f"{aliases.get(label, '')} {self.ui(aliases.get(label, ''))}"))
                    for group, actions in self.groups for label, callback in actions]
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Befehl suchen"))
        dialog.resize(630, 450)
        layout = QVBoxLayout(dialog)
        query = QLineEdit()
        query.setPlaceholderText(self.ui("Befehl eingeben, z. B. Scan, Broschüre oder Schwärzen"))
        layout.addWidget(query)
        results = QListWidget()
        layout.addWidget(results, 1)
        selected = []

        def filter_commands():
            phrase = key(query.text().strip())
            terms = phrase.split()
            selected[:] = sorted((entry for entry in commands if all(term in entry[3] for term in terms)),
                                 key=lambda entry: (not key(entry[0]).startswith(phrase), entry[0].casefold()))
            results.clear()
            results.addItems([f"{label} · {group}" for label, group, _, _ in selected])
            results.setCurrentRow(0)

        def accept():
            if results.currentRow() >= 0:
                dialog.accept()

        for shortcut, step in (("Down", 1), ("Up", -1)):
            action = QAction(dialog)
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            action.triggered.connect(lambda _=False, step=step: results.setCurrentRow(
                max(0, min(results.count() - 1, results.currentRow() + step))) if results.count() else None)
            dialog.addAction(action)
        query.textChanged.connect(lambda _: filter_commands())
        query.returnPressed.connect(accept)
        results.itemActivated.connect(lambda _: accept())
        filter_commands()
        query.setFocus()
        if dialog.exec() == QDialog.DialogCode.Accepted and results.currentRow() >= 0:
            selected[results.currentRow()][2]()

    @staticmethod
    def workspaces(settings):
        value = json.loads(settings.value("workspace/maps", "{}", str))
        if not isinstance(value, dict):
            raise ValueError("Die gespeicherten Arbeitsmappen konnten nicht gelesen werden.")
        return value

    def save_workspace(self):
        if not self.sessions:
            self.error(self.ui("Öffne zuerst die PDFs für deine Arbeitsmappe."))
            return
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        try:
            maps = self.workspaces(settings)
            name, ok = QInputDialog.getText(self, self.ui("Arbeitsmappe speichern"), self.ui("Name der Arbeitsmappe"))
            name = name.strip()
            if not ok or not name:
                return
            if name in maps and QMessageBox.question(self, self.ui("Arbeitsmappe aktualisieren"),
                                                       self.ui_format('„{0}“ mit den jetzt geöffneten PDFs aktualisieren?', name)
                                                       ) != QMessageBox.StandardButton.Yes:
                return
            active = self.tabs.currentIndex()
            if any(session.changed for session in self.sessions):
                choice = QMessageBox.question(self, self.ui("Bearbeitete PDFs speichern"),
                                              self.ui("Für die Arbeitsmappe werden geänderte PDFs zuerst als Kopien gespeichert. Fortfahren?"))
                if choice != QMessageBox.StandardButton.Yes:
                    return
                try:
                    for index, session in enumerate(self.sessions):
                        if session.changed:
                            self.tabs.setCurrentIndex(index)
                            if not self.save():
                                return
                finally:
                    self.tabs.setCurrentIndex(active)
            maps[name] = [{"path": str(session.recovery_path), "page": session.page, "active": index == active}
                          for index, session in enumerate(self.sessions)]
            settings.setValue("workspace/maps", json.dumps(maps, ensure_ascii=False))
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                raise OSError("Die Arbeitsmappe konnte nicht lokal gespeichert werden.")
            self.statusBar().showMessage(self.ui_format('Arbeitsmappe „{0}“ gespeichert.', name), 6500)
        except (OSError, ValueError) as exc:
            self.error(exc)

    def open_workspace(self):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        try:
            maps = self.workspaces(settings)
            if not maps:
                QMessageBox.information(self, self.ui("Arbeitsmappen"), self.ui("Es sind noch keine Arbeitsmappen gespeichert."))
                return
            name, ok = QInputDialog.getItem(self, self.ui("Arbeitsmappe öffnen"), self.ui("Arbeitsmappe"), sorted(maps), editable=False)
            if not ok:
                return
            records = maps[name]
            if not isinstance(records, list) or any(not isinstance(entry, dict)
                    or not isinstance(entry.get("path"), str) or not isinstance(entry.get("page"), int)
                    for entry in records):
                raise ValueError("Diese Arbeitsmappe enthält ungültige Einträge.")
            opened = {path.resolve(): session for session in self.sessions
                      for path in (session.path, session.recovery_path)}
            active, missing = None, []
            for entry in records:
                path = Path(entry["path"])
                if not path.is_absolute() or not path.is_file():
                    missing.append(path.name)
                    continue
                session = opened.get(path.resolve())
                if session:
                    session.page = max(0, min(entry["page"], len(session.doc) - 1))
                else:
                    session = self.open_path(str(path), page=entry["page"])
                    if session:
                        opened[path.resolve()] = session
                if session and entry.get("active"):
                    active = session
            if active:
                self.tabs.setCurrentIndex(self.sessions.index(active))
            self.switch_doc(self.tabs.currentIndex())
            self.write_recovery()
            if missing:
                QMessageBox.information(self, self.ui("Dateien fehlen"), "Diese PDFs wurden verschoben oder gelöscht:\n"
                                        + "\n".join(missing))
        except (OSError, ValueError) as exc:
            self.error(exc)

    def error(self, exc):
        QMessageBox.warning(self, APP_TITLE, self.ui(str(exc)))

    def file_error(self, exc, saving=False):
        box = QMessageBox(self)
        box.setWindowTitle(APP_TITLE)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.ui(file_error_message(exc, saving)))
        box.setLayoutDirection(self.layoutDirection())
        retry = None
        if saving:
            box.setInformativeText(self.ui("Deine Bearbeitung bleibt geöffnet. Du kannst einen anderen Speicherort wählen."))
            retry = box.addButton(self.ui("Anderen Speicherort wählen"), QMessageBox.ButtonRole.AcceptRole)
        close = box.addButton(self.ui("Schließen"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(close)
        box.exec()
        return retry is not None and box.clickedButton() is retry

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "simple_save_button"):
            # Keep all five actions reachable even with long translated labels.
            compact = self.width() < self.simple_full_width
            style = Qt.ToolButtonStyle
            for act in self.simple_toolbar.actions():
                widget = self.simple_toolbar.widgetForAction(act)
                widget.setToolButtonStyle(style.ToolButtonIconOnly if compact else
                    style.ToolButtonTextOnly if widget is self.simple_save_button else style.ToolButtonTextBesideIcon)

    def setup_simple_toolbar(self, layout):
        from PySide6.QtWidgets import QStyle
        self.simple_toolbar = QToolBar(self.ui("Einfache Ansicht"))
        self.simple_toolbar.setMovable(False)
        self.simple_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.simple_panel = QWidget()
        self.simple_panel.setMinimumHeight(max(42,self.fontMetrics().height()+22))
        row = QHBoxLayout(self.simple_panel)
        row.setContentsMargins(0, 0, 4, 0)
        row.addWidget(self.simple_toolbar, 1)
        layout.addWidget(self.simple_panel)
        for label, callback in (("Öffnen", self.open_files), ("Kopie speichern", self.save),
                                ("Drucken", self.print_dialog), ("Rückgängig", self.undo),
                                ("Suchen", self.search)):
            action = self.simple_toolbar.addAction(self.ui(label))
            action.triggered.connect(lambda checked=False, run=callback: run())
        self.more_menu = QMenu(self.ui("Weitere"), self.simple_toolbar)
        self.more_button = QToolButton()
        self.more_button.setText(self.ui("Weitere"))
        self.more_button.setMenu(self.more_menu)
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        for action, icon in zip(self.simple_toolbar.actions(), (
                "SP_DialogOpenButton","SP_DialogSaveButton","SP_FileDialogDetailedView",
                "SP_ArrowBack","SP_FileDialogContentsView")):
            action.setIcon(self.style().standardIcon(getattr(QStyle.StandardPixmap, icon)))
            widget = self.simple_toolbar.widgetForAction(action)
            widget.setAccessibleName(action.text())
            widget.setToolTip(action.text())
        self.simple_toolbar.setIconSize(QSize(18,18))
        self.rose_controls(self.simple_panel, row)
        row.addWidget(self.more_button)
        self.more_menu.addAction(self.ui("Einstellungen")).triggered.connect(self.rose_settings)
        save_action = self.simple_toolbar.actions()[1]
        save_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton))
        self.simple_save_button = self.simple_toolbar.widgetForAction(save_action)
        self.simple_save_button.setAccessibleName(save_action.text())
        self.simple_full_width = self.simple_toolbar.sizeHint().width() + self.more_button.sizeHint().width() + 320
        self.advanced_action = self.more_menu.addAction(self.ui("Erweiterte Ansicht"))
        self.advanced_action.triggered.connect(lambda: self.set_simple_view(False))
        self.more_menu.addAction(self.tool_search_action)
        self.more_menu.addAction(self.common_tasks_action)
        self.more_menu.addAction(self.ui("Bilder & Fotos").replace("&", "&&")).triggered.connect(self.photos)
        self.more_menu.addSeparator()
        for title, commands in self.groups:
            menu = self.more_menu.addMenu(self.ui(title))
            for label, callback in commands:
                menu.addAction(self.ui(label)).triggered.connect(lambda checked=False, run=callback: run())
            if title == "Info":
                menu.addAction(self.ui("Update")).triggered.connect(self.open_update_center)
        self.simple_action = QAction(self.ui("Einfache Ansicht"), self)
        self.simple_action.triggered.connect(lambda: self.set_simple_view(True))
        self.favorite_toolbar.insertAction(self.favorite_toolbar.actions()[0], self.simple_action)

    def set_simple_view(self, simple, remember=True):
        self.simple_panel.setVisible(simple)
        self.favorite_toolbar.setVisible(not simple)
        self.favorite_toolbar.toggleViewAction().setEnabled(not simple)
        self.advanced_row.setVisible(not simple)
        self.tools.setVisible(not simple)
        self.ribbon_scroll.setVisible(not simple)
        if remember:
            self.favorite_settings.setValue("view/simple", simple)

    def update_ribbon(self, index):
        while self.ribbon.count():
            item = self.ribbon.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        group, commands = self.groups[index]
        if group == "Info":
            self.ribbon.addWidget(QLabel(f"{APP_TITLE} · {self.ui(APP_SLOGAN)}"))
            button = QPushButton(self.ui("Info"))
            button.setObjectName("infoMenuButton")
            menu = QMenu(button)
            for name, callback in commands:
                action = menu.addAction(self.ui(name))
                action.triggered.connect(lambda checked=False, run=callback: run())
            button.setMenu(menu)
            self.ribbon.addWidget(button)
            update = QPushButton(self.ui("Update"))
            update.setObjectName("singleUpdateButton")
            update.clicked.connect(self.open_update_center)
            self.ribbon.addWidget(update)
        for name, callback in ([] if group == "Info" else commands):
            button = QPushButton(self.ui(name).replace("&", "&&"))
            button.clicked.connect(lambda checked=False, run=callback: run())
            self.ribbon.addWidget(button)
        if group == "Ansicht":
            simple = QPushButton(self.ui("Einfache Ansicht"))
            simple.clicked.connect(self.simple_action.trigger)
            self.ribbon.addWidget(simple)
        self.ribbon.addStretch()
        self.ribbon_scroll.setFixedHeight(self.ribbon.sizeHint().height()
                                          + self.ribbon_scroll.horizontalScrollBar().sizeHint().height())

    def offer_saved_result(self, path, description="", *, saved=True):
        self.result_path = Path(path).resolve()
        text = self.ui_format('Kopie gespeichert: {0}', self.result_path.name) if saved else self.result_path.name
        self.result_label.setText(text + "\n" + self.ui_format("Speicherort: {0}", str(self.result_path.parent))
                                  + ("\n" + description if description else ""))
        self.result_label.setToolTip(str(self.result_path))
        self.result_stamp = None
        if self.result_path.suffix.lower() == ".pdf":
            try:
                self.result_stamp = file_signature(self.result_path)
            except OSError:
                pass
        self.result_mail.setVisible(self.result_stamp is not None)
        self.result_bar.show()

    def open_saved_result(self, checked=False, folder=False):
        path = self.result_path
        if path is None:
            return
        if not path.is_file():
            self.error(self.ui("Datei fehlt"))
            return
        if folder:
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))):
                self.error(self.ui("Ordner konnte nicht geöffnet werden."))
        else:
            self.open_path(str(path))

    def common_tasks(self):
        dialog = QDialog(self)
        dialog.setObjectName("commonTasks")
        dialog.setWindowTitle(self.ui("Häufige Aufgaben"))
        dialog.setLayoutDirection(self.layoutDirection())
        layout = QVBoxLayout(dialog)
        hint = QLabel(self.ui("Wähle eine Aufgabe. Ohne geöffnetes Dokument wählst du zuerst eine PDF."))
        hint.setWordWrap(True); layout.addWidget(hint)
        tasks = [("PDF anhängen", "Eine weitere PDF an das geöffnete Dokument anhängen.", self.append),
                 ("Seiten extrahieren", "Ausgewählte Seiten als eigene PDF speichern.", self.extract),
                 ("OCR für das Dokument", "Scans durch Texterkennung durchsuchbar machen.", lambda: self.ocr(True)),
                 ("Drucken", "Seitenvorschau und Druckeinstellungen öffnen.", self.print_dialog)]
        chosen = []
        for index, (title, description, action) in enumerate(tasks):
            button = QPushButton(self.ui(title)); button.setObjectName("commonTask" + str(index))
            layout.addWidget(button)
            label = QLabel(self.ui(description)); label.setWordWrap(True); layout.addWidget(label)
            button.clicked.connect(lambda checked=False, run=action: (chosen.append(run), dialog.accept()))
        close = QPushButton(self.ui("Abbrechen")); close.clicked.connect(dialog.reject); layout.addWidget(close)
        dialog.resize(520, 470)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if accepted and chosen:
            if not self.current:
                self.open_files()
            if self.current:
                chosen[0]()

    def photos(self):
        try:
            from photos import Photos
            dialog = Photos(self, recognize_page)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        except Exception as exc:
            self.error(exc)

    def open_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, self.ui("PDF öffnen"), "", self.ui("PDF-Dateien (*.pdf)"))
        for path in paths:
            self.open_path(path)

    def open_path(self, path, snapshot=None, page=0):
        try:
            if snapshot is None:
                # Preserve native OS error numbers before the PDF library wraps them.
                with open(path, 'rb'):
                    pass
            with (pdf.open(stream=snapshot, filetype="pdf") if snapshot is not None else pdf.open(path)) as probe:
                password = None
                if probe.needs_pass:
                    password, ok = QInputDialog.getText(self, self.ui("PDF öffnen"), self.ui("Passwort"), QLineEdit.EchoMode.Password)
                    if not ok:
                        return
            session = Session(path, password, snapshot)
        except Exception as exc:
            self.file_error(exc)
            return
        session.page = max(0, min(page, len(session.doc) - 1))
        session.changed = snapshot is not None
        self.sessions.append(session)
        tab = self.tabs.addTab(session.path.name + (" *" if session.changed else ""))
        self.tabs.setCurrentIndex(tab)
        if snapshot is None:
            try:
                self.restore_measurements(session)
                if session.plan_measurements:
                    self.render()
            except (ValueError, OSError) as exc:
                self.statusBar().showMessage(self.ui_format('Messliste konnte nicht geladen werden: {0}', exc), 9000)

        self.write_recovery()
        return session

    def start_recovery(self, root):
        try:
            self.recovery = Recovery(root)
            timer = QTimer(self, interval=5000)
            timer.timeout.connect(self.write_recovery)
            timer.start()
            for folder, lock in self.recovery.pending():
                try:
                    records = self.recovery.records(folder)
                    if not records:
                        self.recovery.clear(folder, lock)
                        continue
                    unsaved = sum(bool(entry.get("snapshot")) for entry in records)
                    question = (self.ui_format("Offene PDFs: {0}. Mit ungespeicherten Änderungen: {1}. Sitzung wiederherstellen?", len(records), unsaved)
                                if unsaved else self.ui_format('{0} offene PDF-Tabs aus einer früheren Sitzung wiederherstellen?', len(records)))
                    previews = []
                    for entry in records:
                        if entry.get("snapshot"):
                            name = Path(str(entry.get("path") or "")).name
                            page = entry.get("page", 0)
                            if isinstance(page, int) and page >= 0:
                                previews.append(f"{name} · {self.ui('PDF-Seite')} {page+1}")
                    if previews:
                        question += "\n\n" + "\n".join(previews[:6])
                        if len(previews)>6:
                            question += f"\n+ {len(previews)-6}"
                    choice = QMessageBox.question(self, self.ui("Sitzung wiederherstellen"),
                                                  question,
                                                  QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No |
                                                  QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes)
                    if choice == QMessageBox.StandardButton.Cancel:
                        continue
                    if choice == QMessageBox.StandardButton.No:
                        if unsaved and QMessageBox.warning(
                                self, self.ui("Sitzung wiederherstellen"),
                                self.ui("Ungespeicherte Änderungen endgültig verwerfen? Abbrechen behält die Sicherung."),
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                            continue
                        self.recovery.clear(folder, lock)
                        continue
                    active, failures = None, []
                    for entry in records:
                        try:
                            filename = entry["snapshot"]
                            if filename and not re.fullmatch(r"[a-f0-9]{32}\.pdf", filename):
                                raise ValueError("Ungültiger Wiederherstellungspfad.")
                            snapshot = (folder / filename).read_bytes() if filename else None
                            restored = self.open_path(entry["path"], snapshot, int(entry["page"]))
                            if restored is None:
                                failures.append(entry)
                            elif entry.get("active"):
                                active = restored
                        except (OSError, ValueError, KeyError, TypeError) as exc:
                            self.error(exc)
                            failures.append(entry)
                    if active is not None:
                        self.tabs.setCurrentIndex(self.sessions.index(active))
                    if self.write_recovery():
                        if failures:
                            atomic_write(folder / "tabs.json", json.dumps(failures, ensure_ascii=False).encode("utf-8"))
                        else:
                            self.recovery.clear(folder, lock)
                except (OSError, ValueError) as exc:
                    self.error(exc)
                finally:
                    lock.unlock()
        except (OSError, ValueError) as exc:
            self.error(exc)

    def write_recovery(self):
        if not self.recovery:
            return False
        try:
            self.recovery.save(self.sessions, self.current)
            if not self.recovery_warning.isHidden():
                self.recovery_warning.hide()
                self.statusBar().clearMessage()
            return True
        except Exception as exc:
            self.recovery_warning.show()
            self.statusBar().showMessage(self.ui_format('Wiederherstellung konnte nicht gesichert werden: {0}', exc), 8000)
            return False

    def switch_doc(self, index):
        self.clear_measure_draft()
        self.search_text = ""
        self.mode = "Lesen"
        self.canvas.setCursor(Qt.CursorShape.ArrowCursor)
        self.render()
        self.refresh_thumbs()

    def refresh_thumbs(self):
        self.thumbnails.stop()
        self.thumb_icons.clear()
        self.thumbs.blockSignals(True)
        if not self.outline_panel.isHidden():
            self.populate_outline()
        self.thumbs.clear()
        session = self.current
        if session:
            self.thumbs.addItems([f"Seite {index + 1}" for index in range(len(session.doc))])
            self.thumbs.setCurrentRow(session.page)
        self.thumbs.blockSignals(False)
        self.schedule_thumbnails()

    def schedule_thumbnails(self, *_):
        if self.current and not self.thumbs.isHidden() and not self.thumbnails.isActive():
            self.thumbnails.start(12)

    def next_thumbnail(self):
        session = self.current
        if not session or not self.thumbs.count() or self.thumbs.isHidden():
            self.thumbnails.stop()
            return
        viewport = self.thumbs.viewport()
        top = self.thumbs.indexAt(QPoint(viewport.width() // 2, 6)).row()
        if top < 0:
            top = max(0, self.thumbs.indexAt(QPoint(8, 6)).row())
        bottom = min(len(session.doc), top + viewport.height() // THUMB_HEIGHT + 4)
        wanted = list(dict.fromkeys([session.page, *range(max(0, top - 1), bottom)]))
        for index in wanted:
            if index in self.thumb_icons:
                self.thumb_icons.move_to_end(index)
        index = next((value for value in wanted if value not in self.thumb_icons), None)
        if index is None:
            self.thumbnails.stop()
            return
        page = session.doc[index]
        try:
            small = pixmap(page, min(85 / page.rect.width, 106 / page.rect.height))
            self.thumbs.item(index).setIcon(QIcon(small))
        except (ValueError, RuntimeError):
            pass
        self.thumb_icons[index] = None
        if len(self.thumb_icons) > 96:
            old, _ = self.thumb_icons.popitem(last=False)
            self.thumbs.item(old).setIcon(QIcon())

    def clear_page_cache(self, session):
        session.measure_geometry.clear()
        for key in [key for key in self.page_cache if key[0] == session.recovery_id]:
            self.page_cache.pop(key)

    def displayed_page(self, session, page):
        key = (session.recovery_id, page.number, self.scale)
        image = self.page_cache.get(key)
        if image is None:
            image = pixmap(page, self.scale)
            self.page_cache[key] = image
            while len(self.page_cache) > 1 and sum(p.width() * p.height() * 4 for p in self.page_cache.values()) > RENDER_BUDGET:
                self.page_cache.popitem(last=False)
        else:
            self.page_cache.move_to_end(key)
        return image

    def toggle_lens(self, enabled):
        if enabled:
            self.canvas.setFocus()
        self.canvas.lens_point = None
        self.canvas.update()

    def render(self):
        self.canvas.lens_point = None
        self.measure_cursor = self.measure_hover = None
        session = self.current
        for button in self.page_controls:
            button.setEnabled(session is not None)
        self.welcome.setVisible(session is None)
        self.splitter.setVisible(session is not None)
        self.ai_page.setText(session.path.name if session else "")
        if not session:
            self.ai_panel.hide()
            self.rose_outline.clear()
            self.zoom_value.setText("—")
            self.status.setText(self.ui("Bereit"))
            return
        page = session.doc[session.page]
        try:
            if session.manual_zoom is None:
                self.centralWidget().layout().activate()
                viewport = self.scroll.maximumViewportSize()
                self.fit_size = viewport
                self._zoom = max(0.001, min((viewport.width() - 26) / page.rect.width,
                                             (viewport.height() - 26) / page.rect.height, 4.0))
            else:
                self._zoom = session.manual_zoom
            self.scale = min(self.zoom, 4096 / max(page.rect.width, page.rect.height))
            image = self.displayed_page(session, page)
            fields = self.form_highlights(session, page)
            if self.search_text or self.grid_mm or fields:
                image = QPixmap(image)
                painter = QPainter(image)
                for result in search_rectangles(page, self.search_text) if self.search_text else ():
                    rect = result * page.rotation_matrix * pdf.Matrix(self.scale, self.scale)
                    painter.fillRect(QRect(int(rect.x0), int(rect.y0), int(rect.width), int(rect.height)),
                                     QColor(255, 206, 32, 110))
                for box in fields:
                    rect = box * page.rotation_matrix * pdf.Matrix(self.scale, self.scale)
                    area = QRectF(rect.x0, rect.y0, rect.width, rect.height)
                    painter.fillRect(area, QColor(255, 153, 32, 80))
                    painter.setPen(QColor("#a44800"))
                    painter.drawRect(area)
                if self.grid_mm:
                    spacing = self.grid_mm * POINTS_PER_MM * self.scale
                    if spacing >= 3:
                        painter.setPen(QColor(39, 118, 187, 100))
                        for step in range(1, int(image.width() / spacing) + 1):
                            x = round(step * spacing)
                            painter.drawLine(x, 0, x, image.height())
                        for step in range(1, int(image.height() / spacing) + 1):
                            y = round(step * spacing)
                            painter.drawLine(0, y, image.width(), y)
                painter.end()
            self.canvas.setPixmap(image)
            self.canvas.graphicsEffect().setEnabled(image.width()*image.height() <= 4000000)
            self.canvas.resize(image.size())
        except Exception as exc:
            self.canvas.clear()
            self.error(exc)
        self.update_page_status()

    def update_page_status(self):
        session = self.current
        plan = self.current_plan() if session.plan_measurements else None
        self.zoom_value.setText(f"{self.scale:.0%}")
        label = self.ui_format("Seite {0} von {1}", session.page + 1, len(session.doc))
        label += "   •   " + self.ui(self.mode)
        if plan and plan.scale:
            label += "   •   Maßstab 1 : " + format_measure(plan.scale / METRES_PER_POINT, "").strip()
        self.status.setText(label)

    def go_page(self, index):
        if self.current and 0 <= index < len(self.current.doc):
            if self.current.page != index:
                self.clear_measure_draft()
            self.current.page = index
            self.render()
            self.scroll.verticalScrollBar().setValue(0)
            self.schedule_thumbnails()

    def turn(self, delta):
        if self.current:
            self.thumbs.setCurrentRow(max(0, min(len(self.current.doc) - 1, self.current.page + delta)))

    def jump_to_page(self):
        if self.current:
            page, ok = QInputDialog.getInt(self, self.ui("Zu Seite springen"), self.ui("Seite"), self.current.page + 1,
                                            1, len(self.current.doc))
            if ok:
                self.thumbs.setCurrentRow(page - 1)

    @property
    def zoom(self):
        return self._zoom

    @zoom.setter
    def zoom(self, value):
        self._zoom = value
        if self.current:
            self.current.manual_zoom = value

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.scroll.viewport():
            self.fit_timer.start()
        return super().eventFilter(watched, event)

    def refit_visible_page(self):
        if (self.current and self.current.manual_zoom is None and self.isVisible()
                and self.scroll.maximumViewportSize() != getattr(self, "fit_size", None)):
            self.render()

    def change_zoom(self, delta):
        self.zoom = max(0.2, min(4, self.zoom + delta))
        self.render()

    def fit_width(self):
        if self.current:
            page = self.current.doc[self.current.page]
            self.zoom = max(0.1, (self.scroll.viewport().width() - 26) / page.rect.width)
            self.render()

    def fit_page(self):
        if self.current:
            self.current.manual_zoom = None
            self.render()
            self.scroll.horizontalScrollBar().setValue(0)
            self.scroll.verticalScrollBar().setValue(0)

    def toggle_thumbs(self):
        self.outline_panel.hide()
        hidden = not self.thumbs.isHidden()
        self.thumbs.setHidden(hidden)
        if hidden:
            self.thumbnails.stop()
        else:
            self.schedule_thumbnails()

    def set_mode(self, mode):
        self.lens_button.setChecked(False)
        self.clear_measure_draft()
        self.mode = mode
        self.canvas.setCursor(Qt.CursorShape.ArrowCursor if mode == "Lesen" else Qt.CursorShape.CrossCursor)
        self.render()
        hints = {"Markieren": "Mit gedrückter Maustaste einen Bereich um den Text ziehen.",
                 "Notiz": "Auf die gewünschte Position klicken.",
                 "Formular": "Auf ein vorhandenes Formularfeld klicken.",
                 "Text": "Auf einen horizontalen Textabschnitt klicken.",
                 "Schwärzen": "Einen Bereich aufziehen und die Entfernung bestätigen.",
                 "Zuschneiden": "Den Bereich aufziehen, der sichtbar bleiben soll.",
                 "Bild verschieben": "Ein Bild mit gedrückter Maustaste an die neue Position ziehen.",
                 "Bild ersetzen": "Ein Bild anklicken und die Ersatzdatei wählen.",
                 "Bild positionieren": "Ein Bild anklicken und den Abstand von oben und links in Millimetern einstellen.",
                 "Absatz": "Auf den gewünschten Absatz klicken.", "Textformat": "Auf einen bestehenden Textabschnitt klicken.", "Text einfügen": "Auf die Stelle für den neuen Text klicken.",
                 "Feld": "Einen Bereich für das neue Formularfeld aufziehen.", "Link": "Einen Bereich für den Link aufziehen.", "Stempel": "Auf die Stelle für den Stempel klicken."}
        if mode in hints:
            self.statusBar().showMessage(hints[mode], 6500)

    def offline_readiness_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Offline-Bereitschaft prüfen"))
        dialog.resize(920, 350)
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Die Werkbank testet mit eigenen Beispielen. Dafür werden keine Dateien heruntergeladen "
                      "und keine offenen Dokumente verwendet."))
        info.setWordWrap(True)
        layout.addWidget(info)
        table = QTableWidget(len(PROBES), 4)
        table.setHorizontalHeaderLabels([self.ui("Funktion"), self.ui("Status"), self.ui("Ergebnis"), self.ui("USB-Paket bei Bedarf")])
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 105)
        table.setColumnWidth(1, 105)
        table.setColumnWidth(3, 275)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def record(row, status, detail="", package=None):
            for column, value in enumerate((PROBES[row], status, detail, package or
                                           (USB[PROBES[row]] if status in ("Fehlt", "Startfehler") else ""))):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                table.setItem(row, column, item)

        for row in range(len(PROBES)):
            record(row, "Wartet")
        root = Path(__file__).parent
        tools = app_backup_root().with_name("Prüfwerkzeuge")
        settings = self.favorite_settings
        bundled_java = tools / "Java/bin/java.exe"
        pdf_java = Path(settings.value("standards/java", "", str) or bundled_java)
        invoice_java = Path(settings.value("einvoice/java", "", str) or pdf_java)
        jars = sorted((tools / "veraPDF/bin").glob("cli-*.jar"))
        pdf_jar = Path(settings.value("standards/jar", "", str) or (jars[0] if jars else tools / "veraPDF/bin/cli.jar"))
        kosit = tools / KOSIT_FOLDER
        tests = ((check_pdfa, pdf_java, pdf_jar), (check_invoice, invoice_java, kosit / "validator.jar", kosit / "rules"),
                 (check_ocr, root / "tessdata"))
        worker = ThreadPoolExecutor(max_workers=1)
        timer = QTimer(dialog, interval=100)
        timeout = QTimer(dialog, singleShot=True)
        model = model_path()
        runtime = root / "ki/runtime/llama-server.exe"
        engine = LocalTextEngine(runtime, model, dialog)
        pending = None
        index = 0

        def ai_finished(status, detail, package=None):
            timeout.stop()
            engine.stop()
            record(3, status, detail, package)

        def start_ai():
            if not runtime.is_file():
                record(3, "Fehlt", "Der lokale KI-Motor fehlt.", "USB-Offline-Installation (KI-Motor)")
                return
            if not model_ready(model):
                record(3, "Fehlt", "Das lokale Sprachmodell fehlt oder ist unvollständig.")
                return
            record(3, "Läuft", "Kleine Testanfrage an die lokale KI …")
            timeout.start(120_000)
            engine.generate("WERKBANK", "Kopiere das einzelne Testwort genau. Antworte nur mit diesem Wort.", max_tokens=24)

        def advance():
            nonlocal pending, index
            if pending is not None:
                if not pending.done():
                    return
                record(index, *pending.result())
                pending = None
                index += 1
            if index == len(tests):
                timer.stop()
                start_ai()
            else:
                record(index, "Läuft")
                pending = worker.submit(run_probe, *tests[index])

        def ai_response(text, _):
            if re.search(r"\bWERKBANK\b", text, re.IGNORECASE):
                ai_finished("Bereit", "Das lokale Modell hat auf die Testanfrage geantwortet.")
            else:
                ai_finished("Startfehler", "Die Testantwort entsprach nicht der erwarteten Antwort.")

        timeout.timeout.connect(lambda: ai_finished("Startfehler", "Die lokale KI hat das Zeitlimit überschritten."))
        engine.finished.connect(ai_response)
        engine.failed.connect(lambda detail: ai_finished("Startfehler", detail))
        timer.timeout.connect(advance)
        timer.start()
        try:
            dialog.exec()
        finally:
            timer.stop()
            timeout.stop()
            engine.stop()
            worker.shutdown(wait=False, cancel_futures=True)

    def offline_tools_dialog(self):
        base = app_backup_root().with_name("Prüfwerkzeuge")
        model = model_path()
        available = tool_status(base, model)
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("USB-Stick vorbereiten"))
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Wähle bereits eingerichtete Funktionen für den USB-Stick. Auf dem Ziel-PC "
                      "öffnest du dieses Fenster erneut und klickst auf „Zusatzpaket übernehmen“."))
        info.setWordWrap(True)
        layout.addWidget(info)
        choices = {}
        for key, title in TOOLS.items():
            box = QCheckBox(f"{title} · " + ("Lokal vorhanden" if available[key] else "Lokal fehlt"))
            box.setEnabled(available[key])
            box.setChecked(available[key] and key != "KI")
            choices[key] = box
            layout.addWidget(box)
        size = QLabel()
        layout.addWidget(size)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        export = buttons.addButton(self.ui("Auf USB-Stick kopieren"), QDialogButtonBox.ButtonRole.AcceptRole)
        restore = buttons.addButton(self.ui("Zusatzpaket übernehmen"), QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        restore.clicked.connect(lambda: dialog.done(2))
        layout.addWidget(buttons)

        def selected():
            return [key for key, box in choices.items() if box.isChecked()]

        def refresh():
            modules = selected()
            export.setEnabled(bool(modules))
            size.setText(f"Benötigter Platz: {package_size(modules) / 1048576:.0f} MiB" if modules else "Keine Auswahl")

        for box in choices.values():
            box.toggled.connect(refresh)
        refresh()
        result = dialog.exec()
        if result == QDialog.DialogCode.Accepted:
            folder = QFileDialog.getExistingDirectory(self, self.ui("USB-Stick oder Zielordner auswählen"))
            if not folder:
                return
            target = Path(folder) / PACKAGE_NAME
            action = lambda progress: export_tools(target, selected(), base, model, progress)
            message = f"Zusatzpaket gespeichert: {target}"
        elif result == 2:
            name, _ = QFileDialog.getOpenFileName(self, self.ui("Paket.json im USB-Zusatzpaket öffnen"), "", "Paketliste (Paket.json)")
            if not name:
                return
            source = Path(name).parent
            try:
                modules = read_selection(source)
            except (OSError, ValueError) as exc:
                self.error(exc)
                return
            labels = ", ".join(TOOLS[key] for key in modules)
            if QMessageBox.question(self, self.ui("Zusatzpaket übernehmen"), self.ui_format('Diese Funktionen einrichten?\n{0}', labels),
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            action = lambda progress: install_tools(source, base, model, progress)
            message = f"Offline verfügbar: {labels}"
        else:
            return
        progress = QProgressDialog(self.ui("Dateien werden geprüft …"), self.ui("Abbrechen"), 0, 0, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)

        def tick(key, name):
            progress.setLabelText(f"{key} · {Path(name).name}" if name else key)
            QApplication.processEvents()
            if progress.wasCanceled():
                raise InterruptedError

        try:
            action(tick)
        except InterruptedError:
            return
        except Exception as exc:
            self.error(exc)
            return
        finally:
            progress.close()
        self.statusBar().showMessage(message, 15000)
        QMessageBox.information(self, self.ui("USB-Zusatzpakete"), message)

    def project_move_dialog(self):
        actions = ("Projektpaket erstellen", "Projektpaket öffnen")
        action, ok = QInputDialog.getItem(self, self.ui("Umzugsassistent"), self.ui("Aktion"), actions, editable=False)
        if not ok:
            return
        try:
            if action == actions[0]:
                self.export_project_move()
            else:
                self.import_project_move()
        except Exception as exc:
            self.error(exc)

    def project_file_preview(self, title, explanation, rows, allowed=True):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(800, 440)
        layout = QVBoxLayout(dialog)
        info = QLabel(explanation)
        info.setTextFormat(Qt.TextFormat.PlainText)
        info.setWordWrap(True)
        layout.addWidget(info)
        table = QTableWidget(len(rows), 2)
        table.setHorizontalHeaderLabels([self.ui("Datei im Paket"), self.ui("Größe oder Ziel")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 290)
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                table.setItem(row, column, item)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(allowed)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return dialog.exec() == QDialog.DialogCode.Accepted and allowed

    def export_project_move(self):
        selector = QDialog(self)
        selector.setWindowTitle(self.ui("Dateien für den Umzug wählen"))
        selector.resize(650, 410)
        layout = QVBoxLayout(selector)
        journal = QLineEdit()
        journal.setReadOnly(True)
        journal.setPlaceholderText(self.ui("Kein Formularlauf ausgewählt"))
        layout.addWidget(journal)
        choose = QPushButton(self.ui("Formularlauf auswählen"))
        clear = QPushButton(self.ui("Auswahl des Formularlaufs entfernen"))
        layout.addWidget(choose)
        layout.addWidget(clear)
        layout.addWidget(QLabel(self.ui("Scan-Entwürfe für das Paket ankreuzen")))
        scans = QListWidget()
        layout.addWidget(scans)
        for path in self.scan_drafts():
            item = QListWidgetItem(path.name)
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setCheckState(Qt.CheckState.Unchecked)
            scans.addItem(item)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(selector.accept)
        buttons.rejected.connect(selector.reject)
        layout.addWidget(buttons)

        def choose_run():
            name, _ = QFileDialog.getOpenFileName(self, self.ui("Formularlauf auswählen"),
                                                 self.favorite_settings.value("form-export/run-folder", "", str),
                                                 "Werkbank-Formularlauf (*.werkbanklauf)")
            if name:
                journal.setText(name)

        choose.clicked.connect(choose_run)
        clear.clicked.connect(journal.clear)
        if selector.exec() != QDialog.DialogCode.Accepted:
            return
        selected = [scans.item(index).data(Qt.ItemDataRole.UserRole) for index in range(scans.count())
                    if scans.item(index).checkState() == Qt.CheckState.Checked]
        state, files = project_sources(Path(journal.text()).resolve() if journal.text() else None, selected)
        if not files:
            raise ValueError("Wähle einen Formularlauf oder mindestens einen Scan-Entwurf.")
        rows, total, missing = [], 0, False
        for name, (path, _) in files.items():
            try:
                size = path.stat().st_size
                if not path.is_file():
                    raise OSError(path)
                total += size
                rows.append((name, f"{size / 1024:.1f} KiB"))
            except OSError:
                missing = True
                rows.append((name, "Datei fehlt oder ist nicht erreichbar"))
        description = f"{len(files)} Dateien mit insgesamt {total / 1048576:.2f} MiB vor dem Komprimieren."
        if total > MAX_PROJECT:
            description += " Das Paket darf bis zu 64 MiB enthalten."
        if not self.project_file_preview("Projektpaket prüfen", description, rows, not missing and total <= MAX_PROJECT):
            return
        name, _ = QFileDialog.getSaveFileName(self, self.ui("Projektpaket speichern"), "Umzug.werkbankprojekt",
                                             "Werkbank-Projekt (*.werkbankprojekt)")
        if not name:
            return
        target = Path(name)
        if target.suffix.lower() != ".werkbankprojekt":
            target = target.with_name(target.name + ".werkbankprojekt")
        confirmed, password = self.backup_password_dialog(project=True)
        if confirmed:
            with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                candidate = Path(folder) / target.name
                write_project(candidate, state, files, password)
                read_project(candidate, password)
                os.replace(candidate, target)
            self.statusBar().showMessage(self.ui_format('Projektpaket gespeichert: {0}', target.name), 8500)

    def import_project_move(self):
        name, _ = QFileDialog.getOpenFileName(self, self.ui("Projektpaket öffnen"), "",
                                             "Werkbank-Projekt (*.werkbankprojekt)")
        if not name:
            return
        package = Path(name)
        try:
            state, files = read_project(package)
        except BackupPasswordRequired:
            password, ok = QInputDialog.getText(self, self.ui("Geschütztes Projektpaket öffnen"), self.ui("Passwort"),
                                                QLineEdit.EchoMode.Password)
            if not ok:
                return
            state, files = read_project(package, password)
        folder = QFileDialog.getExistingDirectory(self, self.ui("Zielordner für das Projekt wählen"))
        if not folder:
            return
        target = Path(folder).resolve() / (package.stem + " – Projekt")
        destinations = scan_destinations(files, self.inbox_folder())
        rows = [(key, str(destinations.get(key, target / key))) for key in files]
        conflict = target.exists() or target.is_symlink()
        description = ("Der Projektordner ist bereits vorhanden. Wähle beim nächsten Versuch einen anderen Zielordner."
                       if conflict else f"Projektordner: {target}\nScans erscheinen zusätzlich im Scan-Posteingang. "
                                        "Bei gleichen Scannamen erhält die neue Kopie einen eindeutigen Namen.")
        if not self.project_file_preview("Projektimport prüfen", description, rows, not conflict):
            return
        journal = import_project(target, state, files, destinations)
        if journal is not None:
            self.remember_form_run(journal)
            self.favorite_settings.setValue("form-export/run-folder", str(journal.parent))
            self.favorite_settings.sync()
        self.show_open_work()

    def work_backup(self):
        action, ok = QInputDialog.getItem(self, self.ui("Arbeitsstand sichern"), self.ui("Aktion"),
                                          ("Backup speichern", "Backup wiederherstellen", "Rücksicherung testen"),
                                          editable=False)
        if not ok:
            return
        settings = self.favorite_settings
        kind = "Werkbank-Backup (*.werkbankbackup)"
        try:
            if action == "Backup speichern":
                name, _ = QFileDialog.getSaveFileName(self, action, "PDF-Werkbank.werkbankbackup", kind)
                if name:
                    confirmed, password = self.backup_password_dialog()
                    if not confirmed:
                        return
                    target = Path(name if name.lower().endswith(".werkbankbackup") else name + ".werkbankbackup")
                    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                        temporary = Path(folder) / target.name
                        write_backup(temporary, settings, self.measurement_store(), password)
                        read_backup(temporary, password)
                        os.replace(temporary, target)
                    self.statusBar().showMessage(self.ui_format('Arbeitsstand gesichert: {0}', target.name), 8000)
                return
            name, _ = QFileDialog.getOpenFileName(self, action, str(app_backup_root()), kind)
            if not name:
                return
            try:
                data = read_backup(name)
            except BackupPasswordRequired:
                password, confirmed = QInputDialog.getText(
                    self, self.ui("Geschütztes Backup öffnen"), self.ui("Passwort für dieses Backup"), QLineEdit.EchoMode.Password)
                if not confirmed:
                    return
                data = read_backup(name, password)
            if action == "Rücksicherung testen":
                self.backup_check_dialog(data)
            else:
                self.restore_backup_dialog(data, settings)
        except Exception as exc:
            self.error(exc)

    def backup_check_dialog(self, data):
        dialog = QDialog(self)
        dialog.setLayoutDirection(self.layoutDirection())
        dialog.setWindowTitle(self.ui("Rücksicherung testen"))
        dialog.resize(840, 420)
        layout = QVBoxLayout(dialog)
        rows = backup_check_rows(data)
        notice = QLabel(self.ui("Backup erfolgreich gelesen. Es wurden keine Daten übernommen. "
                        "Geprüft werden gespeicherte Archivpfade auf lokalen Laufwerken."))
        notice.setWordWrap(True)
        layout.addWidget(notice)
        table = QTableWidget(len(rows), 3)
        table.setHorizontalHeaderLabels([self.ui("Gruppe"), self.ui("Eintrag"), self.ui("Prüfergebnis")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 145)
        table.setColumnWidth(2, 245)
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                item = QTableWidgetItem(self.ui(value) if column != 1 else value)
                item.setToolTip(value)
                table.setItem(row, column, item)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def backup_password_dialog(self, project=False):
        dialog = QDialog(self)
        label = "Projektpaket" if project else "Backup"
        dialog.setWindowTitle(self.ui_format('{0} speichern', label))
        layout = QVBoxLayout(dialog)
        protect = QCheckBox(self.ui_format('{0} mit Passwort schützen', label))
        layout.addWidget(protect)
        fields = QWidget(dialog)
        form = QFormLayout(fields)
        password, repeat = QLineEdit(), QLineEdit()
        for field in (password, repeat):
            field.setEchoMode(QLineEdit.EchoMode.Password)
            field.setMaxLength(MAX_PASSWORD)
        form.addRow(self.ui("Passwort"), password)
        form.addRow(self.ui("Passwort wiederholen"), repeat)
        note = QLabel(self.ui_format('Mindestens {0} Zeichen. Bewahre das Passwort sicher auf. Es kann später nicht zurückgesetzt werden.', MIN_PASSWORD))
        note.setWordWrap(True)
        form.addRow(note)
        error = QLabel()
        error.setWordWrap(True)
        form.addRow(error)
        layout.addWidget(fields)
        fields.setVisible(False)
        protect.toggled.connect(fields.setVisible)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(self.ui("Speichern"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        layout.addWidget(buttons)

        def accept():
            if protect.isChecked():
                if len(password.text()) < MIN_PASSWORD:
                    error.setText(self.ui_format('Das Passwort muss mindestens {0} Zeichen lang sein.', MIN_PASSWORD))
                    password.setFocus()
                    return
                if password.text() != repeat.text():
                    error.setText(self.ui("Die beiden Passwörter stimmen nicht überein."))
                    repeat.setFocus()
                    return
            dialog.accept()

        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        confirmed = dialog.exec() == QDialog.DialogCode.Accepted
        return confirmed, password.text() if confirmed and protect.isChecked() else None

    def restore_backup_dialog(self, data, settings):
        dialog = QDialog(self)
        dialog.setLayoutDirection(self.layoutDirection())
        dialog.setWindowTitle(self.ui("Backup prüfen und wiederherstellen"))
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Wähle die Gruppen für die Wiederherstellung. Abweichende lokale Messlisten bleiben erhalten."))
        info.setWordWrap(True)
        layout.addWidget(info)
        checks = {key: QCheckBox(self.ui(label)) for key, label in BACKUP_GROUPS.items()}
        choices = QVBoxLayout()
        for box in checks.values():
            box.setChecked(True)
            choices.addWidget(box)
        layout.addLayout(choices)
        table = QTableWidget(0, 3)
        table.setHorizontalHeaderLabels([self.ui("Gruppe"), self.ui("Eintrag"), self.ui("Geplante Aktion")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 150)
        table.setColumnWidth(2, 290)
        layout.addWidget(table)
        base_rows = backup_preview(data, settings, self.measurement_store())
        locations = data.get("locations", {"folders": {}, "runs": {}})
        replacements = {}
        roots = location_roots(locations)
        choose_locations = QPushButton(self.ui("Ordner und Formularläufe neu zuordnen"))
        choose_locations.setEnabled(bool(roots))
        layout.addWidget(choose_locations)
        mapped = {}
        remap_rows = []
        new_archive = None
        remap = QPushButton(self.ui("Archivordner neu zuordnen"))
        remap.setEnabled(any("/archived" in key for key in data["archive"]))
        layout.addWidget(remap)

        def show_rows():
            rows = []
            _, _, path_rows = location_plan(locations, replacements)
            for entry in base_rows + remap_rows + path_rows:
                group = {"Einstellungen": "settings", "Messlisten": "plans",
                         "Ordner und Läufe": "locations", "Textbausteine": "personal", "Lesestellen": "personal", "Arbeitsmappen": "personal"}.get(entry[0], "archive")
                if checks[group].isChecked():
                    rows.append(entry)
            table.setRowCount(len(rows))
            for row, values in enumerate(rows):
                for column, value in enumerate(values):
                    shown = value if column == 1 and values[0] != "Einstellungen" else self.ui(value)
                    item = QTableWidgetItem(shown)
                    item.setToolTip(shown)
                    table.setItem(row, column, item)

        def choose_archive():
            nonlocal new_archive
            old, ok = QInputDialog.getText(dialog, self.ui("Archivordner neu zuordnen"), self.ui("Bisheriger Archivordner"),
                                            text=data.get("archive_root", ""))
            if not ok or not old.strip():
                return
            new = QFileDialog.getExistingDirectory(dialog, self.ui("Neuen Archivordner auswählen"))
            if not new:
                return
            try:
                updated, report = archive_remap(data["archive"], old.strip(), new)
            except (OSError, ValueError) as exc:
                self.error(exc)
                return
            mapped.clear()
            mapped.update(updated)
            remap_rows[:] = report or [("Archivzuordnung", new, "Keine passenden Einträge für den bisherigen Pfad")]
            new_archive = new if updated else None
            show_rows()

        remap.clicked.connect(choose_archive)

        def choose_location():
            old, ok = QInputDialog.getItem(dialog, self.ui("Ordner neu zuordnen"), self.ui("Bisheriger Ordner"), roots, editable=False)
            if not ok:
                return
            new = QFileDialog.getExistingDirectory(dialog, self.ui("Ordner am neuen Ort auswählen"), replacements.get(old, ""))
            if not new:
                return
            proposed = {**replacements, old: new}
            try:
                location_plan(locations, proposed)
                if old == locations["folders"].get("invoice-watch/archive"):
                    updated, report = archive_remap(data["archive"], old, new)
                    mapped.clear()
                    mapped.update(updated)
                    remap_rows[:] = report
            except (OSError, ValueError) as exc:
                self.error(exc)
                return
            replacements.update(proposed)
            show_rows()

        choose_locations.clicked.connect(choose_location)
        for box in checks.values():
            box.toggled.connect(show_rows)
        show_rows()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("Ausgewählte Gruppen übernehmen"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(1000, 560)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selection = {key for key, box in checks.items() if box.isChecked()}
        conflicts = restore_backup(data, selection, settings, self.measurement_store(), mapped)
        if "settings" in selection and data.get("dark_mode") is not None:
            self.restore_appearance(settings)
        warnings = []
        if "locations" in selection:
            previous = settings.value("invoice-watch/folder", "", str)
            warnings = restore_locations(locations, replacements, settings)
            current = settings.value("invoice-watch/folder", "", str)
            if previous != current:
                watcher = getattr(self, "_invoice_folder_window", None)
                if watcher is not None:
                    watcher.done(QDialog.DialogCode.Rejected)
                if current:
                    self.invoice_folder(show=False)
        if "archive" in selection and new_archive:
            settings.setValue("invoice-watch/archive", new_archive)
            settings.sync()
        self.favorite_settings.sync()
        self.profile_commands()
        self.extend_favorite_commands()
        if self.open_work_dialog is not None:
            self.open_work_dialog.refresh_entries()
        if warnings:
            QMessageBox.warning(self, self.ui("Formularläufe teilweise übernommen"), "\n".join(warnings))
        self.statusBar().showMessage(self.ui_format('Backup übernommen. Beibehaltene lokale Messlisten: {0}.', conflicts), 10000)

    def undo_measure_point(self):
        session = self.current
        plan = self.current_plan()
        if not session or not plan:
            return
        history = session.measure_undo.get(plan_page_key(session.doc[session.page]), [])
        while history:
            index, before, after = history.pop()
            if index >= len(plan.marks):
                continue
            current = plan.marks[index]
            if replace(current, name=after.name, room=after.room, trade=after.trade) != after:
                continue
            plan.marks[index] = replace(before, name=current.name, room=current.room, trade=current.trade)
            self.clear_measure_draft()
            self.canvas.update()
            self.statusBar().showMessage("Messpunkt zurückgesetzt · " + plan.marks[index].caption(plan.scale), 8000)
            return
        self.statusBar().showMessage(self.ui("Keine passende Messpunktkorrektur zum Rückgängigmachen."), 6500)


    def edit_measure_point(self, point):
        plan = self.current_plan()
        if not plan or not plan.marks:
            self.statusBar().showMessage(self.ui("Auf dieser Seite gibt es keine Messpunkte."), 6500)
            return
        if self.measure_edit is None:
            candidates = [(distance(point, vertex), index, ring_index, vertex_index, vertex)
                          for index, mark in enumerate(plan.marks)
                          for ring_index, ring in enumerate((mark.points, *mark.cutouts))
                          for vertex_index, vertex in enumerate(ring)]
            gap, index, ring_index, vertex_index, vertex = min(candidates, key=lambda entry: entry[0])
            if gap * self.scale > 12:
                self.statusBar().showMessage(self.ui("Bitte nahe an einen markierten End- oder Eckpunkt klicken."), 6500)
                return
            self.measure_edit = index, ring_index, vertex_index
            self.measure_points[:] = [vertex]
            self.canvas.update()
            self.statusBar().showMessage(self.ui("Neue Position anklicken. Esc bricht ab."), 8000)
            return
        index, ring_index, vertex_index = self.measure_edit
        try:
            changed = move_vertex(plan.marks[index], ring_index, vertex_index, point)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 10000)
            return
        session = self.current
        key = plan_page_key(session.doc[session.page])
        history = session.measure_undo.setdefault(key, [])
        history.append((index, plan.marks[index], changed))
        del history[:-30]
        plan.marks[index] = changed
        self.clear_measure_draft()
        self.canvas.update()
        self.statusBar().showMessage(changed.caption(plan.scale), 8000)


    def takeoff_tools(self):
        if not self.current:
            return
        choice, ok = QInputDialog.getItem(self, self.ui("Aufmaß"), self.ui("Werkzeug"), ("Aussparung messen", "Symbole zählen"), editable=False)
        if not ok:
            return
        if choice == "Symbole zählen":
            name, ok = QInputDialog.getText(self, self.ui("Symbole zählen"), self.ui("Kategorie, z. B. Steckdose"), text=self.symbol_category)
            category = " ".join(name.split())[:40]
            if not ok or not category:
                return
            known = (symbol.category for _, plan in plan_entries(self.current.doc, self.current.plan_measurements)
                     for symbol in plan.symbols if symbol.category.casefold() == category.casefold())
            self.symbol_category = next(known, category)
        self.start_measure(choice)

    @staticmethod
    def last_area(plan):
        return next((index for index in range(len(plan.marks) - 1, -1, -1) if plan.marks[index].area), None) if plan else None

    def area_edges(self, mark, scale):
        outer = format_measure(polygon_perimeter(mark.points) * scale, "m")
        inner = (format_measure(sum(polygon_perimeter(ring) for ring in mark.cutouts) * scale, "m")
                 if mark.cutouts else "")
        return outer, inner


    def measurement_options(self):
        options = ("Automatisch", "Fangpunkte", "Lupe", "Aus")
        selected, ok = QInputDialog.getItem(self, self.ui("Messoptionen"), self.ui("Beim Messen verwenden"),
                                            options, options.index(self.measure_assist), editable=False)
        if ok:
            self.measure_assist = selected
            self.clear_measure_draft()
            self.canvas.update()

    def measurement_geometry(self):
        session = self.current
        if not session or self.measure_assist in ("Aus", "Lupe"):
            return (), ()
        page = session.doc[session.page]
        key = plan_page_key(page)
        if key not in session.measure_geometry:
            try:
                session.measure_geometry[key] = vector_geometry(page)
            except (RuntimeError, ValueError):
                session.measure_geometry[key] = (), ()
        return session.measure_geometry[key]

    def measure_pointer(self, screen):
        if self.mode not in MEASURE_MODES:
            return
        point = self.measure_position(screen, hover=True)
        self.measure_hover = point
        self.measure_cursor = screen if point is not None and self.measure_assist != "Aus" else None
        self.canvas.update()

    def paint_measure_assist(self, painter, transform):
        if self.measure_cursor is None or self.measure_hover is None or self.mode not in MEASURE_MODES:
            return
        point = self.measure_hover * transform
        marker = QPointF(point.x, point.y)
        vertices, _ = self.measurement_geometry()
        if self.measure_assist == "Lupe" or (self.measure_assist == "Automatisch" and not vertices):
            image = self.canvas.pixmap()
            if image.isNull():
                return
            radius = 18
            source = QRectF(point.x - radius, point.y - radius, radius * 2, radius * 2)
            size = 108
            left = max(0, min(self.measure_cursor.x() + 16, self.canvas.width() - size))
            top = max(0, min(self.measure_cursor.y() + 16, self.canvas.height() - size))
            if left <= self.measure_cursor.x() <= left + size and top <= self.measure_cursor.y() <= top + size:
                top = max(0, self.measure_cursor.y() - size - 16)
            target = QRectF(left, top, size, size)
            painter.fillRect(target, QColor("white"))
            painter.drawPixmap(target, image, source)
            painter.setPen(QPen(QColor("#005b91"), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(target)
            center = target.center()
            painter.drawLine(QPointF(center.x() - 7, center.y()), QPointF(center.x() + 7, center.y()))
            painter.drawLine(QPointF(center.x(), center.y() - 7), QPointF(center.x(), center.y() + 7))
        elif self.measure_snap_hit:
            painter.setPen(QPen(QColor("#007047"), 2))
            painter.setBrush(QColor(245, 255, 250, 205))
            painter.drawRect(QRectF(marker.x() - 5, marker.y() - 5, 10, 10))

    def export_measurement_excel(self):
        session = self.current
        rows = measurement_rows(session.doc, session.plan_measurements, grouped=True)
        if not rows:
            QMessageBox.information(self, self.ui("Messliste"), self.ui("Bitte zuerst eine Strecke, Fläche oder Stückzahl erfassen."))
            return
        name, _ = QFileDialog.getSaveFileName(self, self.ui("Messliste als Excel speichern"),
                                               str(session.path.with_suffix(".xlsx")), "Excel (*.xlsx)")
        if name:
            totals = measurement_group_totals(session.doc, session.plan_measurements)
            self.save_workbook(name, lambda target: export_linked_sheet(
                rows, target, "Messliste", self.ui_columns(("Seite", "Name", "Messwert", "Einheit", "Raum", "Gewerk")),
                (10, 45, 18, 12, 24, 24), extra_sheets=(
                    ("Gruppensummen", self.ui_columns(("Raum", "Gewerk", "Flächen (m²)", "Strecken (m)", "Stückzahlen",
                                                       "Außenumfang (m)", "Innenkanten (m)")),
                     (28, 28, 19, 19, 17, 22, 22), totals, None),
                )))

    def transfer_measurement_project(self, importing):
        session = self.current
        try:
            if session.changed:
                raise ValueError("Bitte zuerst eine PDF-Kopie der bearbeiteten Fassung speichern.")
            stamp = session.plan_source_stamp
            if stamp is None or file_signature(session.recovery_path) != stamp:
                raise ValueError("Die PDF auf dem Datenträger wurde geändert. Bitte erneut öffnen.")
            digest = digest_file(session.recovery_path)
            if file_signature(session.recovery_path) != stamp:
                raise ValueError("Die PDF auf dem Datenträger wurde geändert. Bitte erneut öffnen.")
            kind = "Messprojekt (*.messprojekt)"
            if importing:
                name, _ = QFileDialog.getOpenFileName(self, self.ui("Messprojekt öffnen"), "", kind)
                if not name:
                    return False
                data = stored_bytes(Path(name))
                if data is None:
                    raise ValueError("Das Messprojekt wurde nicht gefunden.")
                plans = decode_project(session.doc, data, digest)
                if session.plan_measurements and QMessageBox.question(
                        self, self.ui("Messprojekt öffnen"), self.ui("Die Messliste im geöffneten Tab durch das Projekt ersetzen?"),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    return False
                session.plan_measurements = plans
                session.measure_undo.clear()
                self.clear_measure_draft()
                self.render()
                self.statusBar().showMessage(self.ui("Messprojekt geladen. Mit „Messliste speichern“ lokal übernehmen."), 7500)
                return True
            name, _ = QFileDialog.getSaveFileName(self, self.ui("Messprojekt speichern"),
                                                   str(session.path.with_suffix(".messprojekt")), kind)
            if name:
                path = Path(name)
                if path.suffix.lower() != ".messprojekt":
                    path = Path(name + ".messprojekt")
                atomic_write(path, encode_project(session.doc, session.plan_measurements, digest))
                self.statusBar().showMessage(self.ui_format('Messprojekt gespeichert: {0}', path.name), 7500)
        except Exception as exc:
            self.error(exc)
        return False

    def plan_overlay(self):
        session = self.current
        if not session:
            return
        path, _ = QFileDialog.getOpenFileName(self, self.ui("Zweite Planfassung wählen"), "", "PDF-Dateien (*.pdf)")
        if not path:
            return
        try:
            with pdf.open(path) as other:
                if not other.is_pdf or other.needs_pass or not len(other):
                    raise ValueError("Bitte eine lesbare zweite PDF ohne Passwort auswählen.")
                self.overlay_dialog(session.doc, session.page, other)
        except Exception as exc:
            self.error(exc)

    def overlay_dialog(self, fixed, index, moving):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Planfassungen überlagern"))
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Wähle je Plan dieselben zwei Referenzpunkte in derselben Reihenfolge. "
                      "Danach kannst du zwischen beiden Fassungen umblenden."))
        info.setWordWrap(True)
        layout.addWidget(info)
        controls = QHBoxLayout()
        first, second = QSpinBox(), QSpinBox()
        for field, name, count, value in ((first, "Referenzseite ", len(fixed), index + 1),
                                          (second, "Vergleichsseite ", len(moving), min(index + 1, len(moving)))):
            field.setRange(1, count)
            field.setPrefix(name)
            field.setValue(value)
            controls.addWidget(field)
        mode = QComboBox()
        mode.addItems(["Referenzpunkte im ersten Plan", "Referenzpunkte im zweiten Plan", "Überlagerung"])
        controls.addWidget(mode)
        layout.addLayout(controls)
        blend = QSlider(Qt.Orientation.Horizontal)
        blend.setRange(0, 100)
        blend.setValue(50)
        blend.setToolTip(self.ui("Links erster Plan, rechts zweiter Plan"))
        layout.addWidget(blend)
        changes = QCheckBox(self.ui("Änderungen markieren (Rot: entfernt · Grün: neu)"))
        layout.addWidget(changes)
        area = QScrollArea()
        area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(area, 1)
        anchors = [[], []]
        images = []
        differences = {}

        class OverlayCanvas(QLabel):
            def mousePressEvent(self, event):
                side = mode.currentIndex()
                if side < 2 and event.button() == Qt.MouseButton.LeftButton:
                    point = (event.position().x(), event.position().y())
                    if len(anchors[side]) == 2:
                        anchors[side].clear()
                    anchors[side].append(point)
                    differences.clear()
                    refresh()

        image = OverlayCanvas()
        area.setWidget(image)

        def refresh():
            side = mode.currentIndex()
            result = QPixmap(images[0 if side == 2 else side])
            painter = QPainter(result)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                if side == 2:
                    if all(len(points) == 2 for points in anchors):
                        try:
                            a, b, x, y = alignment(*anchors)
                            transform = QTransform(a, b, -b, a, x, y)
                        except ValueError as exc:
                            info.setText(str(exc))
                            return
                        aligned = QPixmap(result.size())
                        aligned.fill(QColor("white"))
                        overlay = QPainter(aligned)
                        try:
                            overlay.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                            overlay.setTransform(transform)
                            overlay.drawPixmap(0, 0, images[1])
                        finally:
                            overlay.end()
                        if changes.isChecked():
                            if "result" not in differences:
                                differences["result"] = QPixmap.fromImage(plan_difference(images[0].toImage(), aligned.toImage()))
                            painter.drawPixmap(0, 0, differences["result"])
                            info.setText(self.ui("Farbige Unterschiede der ausgerichteten Seiten. Kleine Abweichungen der Ausrichtung können mit erscheinen."))
                        else:
                            painter.setOpacity(blend.value() / 100)
                            painter.drawPixmap(0, 0, aligned)
                            info.setText(self.ui("Ausgerichtete Überlagerung. Der Regler blendet zwischen den Fassungen um."))
                    else:
                        info.setText(self.ui("Bitte zuerst je zwei Referenzpunkte setzen."))
                else:
                    for number, (x, y) in enumerate(anchors[side], 1):
                        painter.setPen(QPen(QColor("#005b91"), 2))
                        painter.setBrush(QColor("white"))
                        painter.drawEllipse(QPointF(x, y), 6, 6)
                        painter.drawText(QPointF(x + 9, y - 4), str(number))
                    info.setText(self.ui_format('Plan {0} · {1} von 2 Referenzpunkten gesetzt. Ein weiterer Klick beginnt die Auswahl neu.', side + 1, len(anchors[side])))
            finally:
                painter.end()
            image.setPixmap(result)
            image.resize(result.size())
            aligned_ready = side == 2 and all(len(points) == 2 for points in anchors)
            changes.setEnabled(aligned_ready)
            blend.setEnabled(aligned_ready and not changes.isChecked())

        def pages_changed():
            differences.clear()
            anchors[0].clear()
            anchors[1].clear()
            pages = (fixed[first.value() - 1], moving[second.value() - 1])
            images[:] = [pixmap(page, 740 / max(page.rect.width, page.rect.height)) for page in pages]
            mode.setCurrentIndex(0)
            refresh()

        first.valueChanged.connect(pages_changed)
        second.valueChanged.connect(pages_changed)
        mode.currentIndexChanged.connect(refresh)
        blend.valueChanged.connect(refresh)
        changes.toggled.connect(refresh)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(950, 850)
        pages_changed()
        dialog.exec()


    def measurement_store(self):
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PDF Werkbank" / "Messungen"

    def restore_measurements(self, session):
        path = store_path(self.measurement_store(), session.recovery_path, session.plan_source_stamp)
        if path is None:
            return
        data = stored_bytes(path)
        session.plan_saved_token = plan_token(data)
        if data is None:
            data = stored_bytes(self.measurement_store() / "Importiert" / path.name)
        if data is not None:
            session.plan_measurements = decode_plans(session.doc, data)

    def save_measurements(self, session):
        try:
            if session.changed:
                raise ValueError("Bitte zuerst eine PDF-Kopie der bearbeiteten Seiten speichern.")
            path = store_path(self.measurement_store(), session.recovery_path, session.plan_source_stamp, create=True)
            data = encode_plans(session.doc, session.plan_measurements)
            path.parent.mkdir(parents=True, exist_ok=True)
            lock = QLockFile(str(path.with_suffix(".lock")))
            if not lock.tryLock(0):
                raise ValueError("Diese Messliste wird gerade gespeichert. Bitte erneut versuchen.")
            try:
                if plan_token(stored_bytes(path)) != session.plan_saved_token:
                    raise ValueError("Die Messliste wurde in einem anderen Tab geändert. Bitte die PDF erneut öffnen.")
                atomic_write(path, data)
                session.plan_saved_token = plan_token(data)
            finally:
                lock.unlock()
            self.statusBar().showMessage(self.ui("Maßstäbe und Messliste lokal gespeichert."), 8000)
            return True
        except Exception as exc:
            self.error(exc)
            return False

    def measurement_list(self):
        session = self.current
        if not session:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Messliste"))
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Namen, Räume und Gewerke per Doppelklick bearbeiten. „Messliste speichern“ speichert die Zuordnungen und Maße "
                      "lokal für diese PDF-Fassung."))
        info.setWordWrap(True)
        layout.addWidget(info)
        rows = QTableWidget(0, 7)
        rows.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        rows.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        rows.setHorizontalHeaderLabels([self.ui("Seite"), self.ui("Name / Symbol"), self.ui("Messwert"), self.ui("Umfang"), self.ui("Innenkanten"), self.ui("Raum"), self.ui("Gewerk")])
        rows.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        entries = []
        for index, plan in plan_entries(session.doc, session.plan_measurements):
            entries.extend((index, plan, number, False) for number in range(len(plan.marks)))
            entries.extend((index, plan, number, True) for number in range(len(plan.symbols)))
        rows.setRowCount(len(entries))
        for row, (index, plan, number, is_symbol) in enumerate(entries):
            mark = (plan.symbols if is_symbol else plan.marks)[number]
            if is_symbol:
                values = (str(index + 1), mark.category, "1 Stk.", "", "", mark.room, mark.trade)
            else:
                outer, inner = self.area_edges(mark, plan.scale) if mark.area else ("", "")
                values = (str(index + 1), mark.name, mark.label(plan.scale), outer, inner, mark.room, mark.trade)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column not in (5, 6) and (column != 1 or is_symbol):
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                rows.setItem(row, column, item)
        layout.addWidget(rows)
        counts = Counter(symbol.category for _, plan in plan_entries(session.doc, session.plan_measurements)
                         for symbol in plan.symbols)
        if counts:
            summary = QLabel("Stückzahlen · " + " · ".join(f"{name}: {count}" for name, count in counts.items()))
            summary.setTextFormat(Qt.TextFormat.PlainText)
            summary.setWordWrap(True)
            layout.addWidget(summary)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        save = buttons.addButton(self.ui("Messliste speichern"), QDialogButtonBox.ButtonRole.ActionRole)
        extra = buttons.addButton(self.ui("Export und Projekte"), QDialogButtonBox.ButtonRole.ActionRole)
        menu = QMenu(extra)
        menu.addAction("Messliste als Excel", self.export_measurement_excel)
        menu.addAction("Messprojekt speichern", lambda: self.transfer_measurement_project(False))
        menu.addAction("Messprojekt öffnen", lambda: dialog.accept() if self.transfer_measurement_project(True) else None)
        extra.setMenu(menu)
        jump = buttons.addButton(self.ui("Zur Seite"), QDialogButtonBox.ButtonRole.ActionRole)
        jump.setEnabled(bool(entries))
        assign = buttons.addButton(self.ui("Raum / Gewerk zuweisen"), QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def edit_item(item):
            field = {1: "name", 5: "room", 6: "trade"}.get(item.column())
            if not field:
                return
            _, plan, number, is_symbol = entries[item.row()]
            marks = plan.symbols if is_symbol else plan.marks
            if field == "name" and is_symbol:
                return
            value = "".join(char for char in item.text().strip() if ord(char) >= 32)[:80]
            if field != "name":
                value = " ".join(value.split())
            marks[number] = replace(marks[number], **{field: value})
            if item.text() != value:
                item.setText(value)
            self.canvas.update()

        def assign_group():
            selected = rows.selectionModel().selectedRows()
            if not selected:
                return
            group = QDialog(dialog)
            group.setWindowTitle(self.ui("Raum und Gewerk zuweisen"))
            form = QFormLayout(group)
            form.addRow(QLabel(self.ui("Leere Felder lassen die bisherige Zuordnung unverändert.")))
            fields = []
            for column, label in ((5, "Raum"), (6, "Gewerk")):
                entry = QComboBox()
                entry.setEditable(True)
                known = {rows.item(row, column).text() for row in range(rows.rowCount())}
                entry.addItems(["", *sorted(known - {""}, key=str.casefold)])
                entry.lineEdit().setMaxLength(80)
                form.addRow(label, entry)
                fields.append((column, entry))
            actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            actions.accepted.connect(group.accept)
            actions.rejected.connect(group.reject)
            form.addRow(actions)
            if group.exec() == QDialog.DialogCode.Accepted:
                for column, entry in fields:
                    value = entry.currentText().strip()
                    if value:
                        for index in selected:
                            rows.item(index.row(), column).setText(value)
        def go():
            if rows.currentRow() >= 0:
                self.go_page(entries[rows.currentRow()][0])
                dialog.accept()

        rows.itemChanged.connect(edit_item)
        rows.itemSelectionChanged.connect(lambda: assign.setEnabled(bool(rows.selectionModel().selectedRows())))
        assign.clicked.connect(assign_group)
        assign.setEnabled(False)
        save.clicked.connect(lambda: self.save_measurements(session))
        jump.clicked.connect(go)
        if entries:
            rows.setCurrentCell(0, 1)
        dialog.resize(1080, 490)
        dialog.exec()

    def export_measurements(self):
        session = self.current
        if not session:
            return
        if not any(plan.marks or plan.symbols for _, plan in plan_entries(session.doc, session.plan_measurements)):
            QMessageBox.information(self, self.ui("PDF mit Maßen"), self.ui("Bitte zuerst eine Strecke, Fläche oder Stückzahl erfassen."))
            return
        try:
            if session.password:
                raise ValueError("Bitte eine PDF ohne Passwortschutz auswählen.")
            font_path = Path(os.environ["WINDIR"]) / "Fonts/arial.ttf"
            with draw_plan_copy(session.doc, session.plan_measurements, font_path) as output:
                if not self.preview_send(output, "Die Maßlinien, Flächen und Beschriftungen erscheinen in einer separaten PDF-Kopie.",
                                         "PDF-Kopie mit Maßen prüfen"):
                    return
                target = self.output_path(" - mit Maßen", "PDF-Kopie mit Maßen speichern")
                if not target:
                    return
                if target.resolve() == session.recovery_path:
                    raise ValueError("Bitte einen anderen Namen als den der bearbeiteten PDF wählen.")
                save_copy(output, target)
            self.statusBar().showMessage(self.ui_format('PDF-Kopie mit Maßen gespeichert: {0}', target.name), 7500)
        except Exception as exc:
            self.error(exc)


    def current_plan(self, create=False):
        session = self.current
        if not session:
            return None
        page = session.doc[session.page]
        key = plan_page_key(page)
        if create and key not in session.plan_measurements:
            session.plan_measurements[key] = PlanMeasurements()
        return session.plan_measurements.get(key)

    def clear_measure_draft(self):
        self.measure_edit = None
        self.measure_points.clear()
        self.measure_hover = None
        self.measure_cursor = None

    def set_plan_scale(self):
        if not self.current:
            return
        plan = self.current_plan()
        ratio, ok = QInputDialog.getDouble(self, self.ui("Maßstab eingeben"), self.ui("Maßstab 1 : n dieser Seite"),
                                            plan.scale / METRES_PER_POINT if plan and plan.scale else 100,
                                            0.001, 1000000, 3)
        if ok:
            self.current_plan(create=True).scale = ratio * METRES_PER_POINT
            self.clear_measure_draft()
            self.canvas.update()
            self.show_plan_scale()

    def show_plan_scale(self):
        self.update_page_status()
        plan = self.current_plan()
        ratio = format_measure(plan.scale / METRES_PER_POINT, "").strip()
        self.statusBar().showMessage(self.ui_format('Maßstab dieser Seite 1 : {0} · Messwerte in m und m².', ratio), 9500)

    def start_measure(self, mode):
        if not self.current:
            return
        plan = self.current_plan()
        if mode == "Aussparung messen" and self.last_area(plan) is None:
            QMessageBox.information(self, self.ui("Aussparung"), self.ui("Bitte zuerst die Außenfläche messen."))
            return
        if mode not in ("Kalibrieren", "Symbole zählen") and (not plan or not plan.scale):
            QMessageBox.information(self, self.ui("Maßstab fehlt"),
                                    self.ui("Bitte zuerst den Maßstab dieser Seite eingeben oder eine bekannte Strecke kalibrieren."))
            return
        self.set_mode(mode)
        self.canvas.setFocus()
        hints = {"Kalibrieren": "Zwei Endpunkte einer bekannten Strecke anklicken.",
                 "Strecke messen": "Anfang und Ende der Strecke anklicken.",
                 "Fläche messen": "Eckpunkte der Reihe nach anklicken und mit Eingabe oder „Fläche abschließen“ bestätigen.",
                 "Aussparung messen": "Umriss innerhalb der zuletzt gemessenen Fläche anklicken und mit Eingabe abschließen.",
                 "Symbole zählen": f"Kategorie {self.symbol_category}. Jedes Symbol einmal anklicken.",
                 "Messpunkt verschieben": "End- oder Eckpunkt und danach seine neue Position anklicken."}
        self.statusBar().showMessage(hints[mode] + " Esc verwirft die angefangene Messung.", 15000)

    def measure_position(self, screen, hover=False):
        if hover:
            self.measure_snap_hit = False
        session = self.current
        page = session.doc[session.page]
        display = pdf.Point(screen.x() / self.scale, screen.y() / self.scale)
        if not page.rect.contains(display):
            return None
        point = display * page.derotation_matrix
        if self.measure_assist == "Aus":
            return point
        # Avoid pulling remote vertices onto the pointer at small zoom levels.
        snapped = snap_point(point, self.measurement_geometry(), min(18,9 / self.scale))
        if snapped is not None and page.rect.contains(snapped * page.rotation_matrix):
            if hover:
                self.measure_snap_hit = True
            return snapped
        return point

    def measure_click(self, screen):
        point = self.measure_position(screen)
        if point is None:
            return
        if self.mode == "Messpunkt verschieben":
            self.edit_measure_point(point)
            return
        if self.mode == "Symbole zählen":
            plan = self.current_plan(create=True)
            if any(symbol.category == self.symbol_category and distance(symbol.point, point) * self.scale < 4
                   for symbol in plan.symbols):
                self.statusBar().showMessage(self.ui("Dieses Symbol wurde bereits markiert."), 4500)
                return
            plan.symbols.append(CountedSymbol(point, self.symbol_category))
            count = sum(symbol.category == self.symbol_category for symbol in plan.symbols)
            self.statusBar().showMessage(self.ui_format('{0}: {1} Stk. auf dieser Seite.', self.symbol_category, count), 7000)
            self.canvas.update()
            return
        if self.mode != "Kalibrieren" and not getattr(self.current_plan(), "scale", 0):
            self.start_measure(self.mode)
            return
        if self.measure_points and distance(self.measure_points[-1], point) <= EPSILON:
            self.statusBar().showMessage(self.ui("Bitte einen anderen Punkt anklicken."), 6000)
            return
        if len(self.measure_points) >= MAX_VERTICES:
            self.statusBar().showMessage(self.ui("Bitte die Fläche abschließen. Die maximale Punktzahl ist erreicht."), 6500)
            return
        self.measure_points.append(point)
        self.measure_hover = None
        self.canvas.update()
        if self.mode in ("Fläche messen", "Aussparung messen") or len(self.measure_points) < 2:
            return
        points = tuple(self.measure_points)
        self.clear_measure_draft()
        if self.mode == "Kalibrieren":
            plan = self.current_plan()
            estimate = distance(*points) * plan.scale if plan and plan.scale else 1.0
            metres, ok = QInputDialog.getDouble(self, self.ui("Bekannte Strecke"), self.ui("Tatsächliche Länge in Metern"),
                                                estimate, 0.000001, 10000000, 6)
            if ok:
                self.current_plan(create=True).scale = calibrated_scale(*points, metres)
                self.show_plan_scale()
        else:
            self.add_measurement(Measurement(points, distance(*points)))
        self.canvas.update()

    def add_measurement(self, mark):
        plan = self.current_plan()
        plan.marks.append(mark)
        value = mark.label(plan.scale)
        if mark.area:
            value += " · Umfang: " + self.area_edges(mark, plan.scale)[0]
        self.statusBar().showMessage(value, 12000)

    def finish_area(self):
        if not self.current or self.mode not in ("Fläche messen", "Aussparung messen"):
            return
        try:
            points = tuple(self.measure_points)
            if self.mode == "Aussparung messen":
                plan = self.current_plan()
                index = self.last_area(plan)
                if index is None:
                    raise ValueError("Bitte zuerst eine Außenfläche auf dieser Seite messen.")
                mark = add_cutout(plan.marks[index], points)
                plan.marks[index] = mark
                outer, inner = self.area_edges(mark, plan.scale)
                self.statusBar().showMessage(self.ui_format('Netto: {0} · Umfang: {1} · Innenkanten: {2}', mark.label(plan.scale), outer, inner), 12000)
            else:
                self.add_measurement(Measurement(points, polygon_area(points), area=True))
        except ValueError as exc:
            self.statusBar().showMessage(str(exc) + " Esc verwirft den Umriss.", 12000)
            return
        self.clear_measure_draft()
        self.canvas.update()

    def remove_measurement(self):
        if self.measure_points:
            self.clear_measure_draft()
        elif (plan := self.current_plan()):
            if self.mode == "Symbole zählen" and plan.symbols:
                plan.symbols.pop()
            elif self.mode == "Aussparung messen" and (index := self.last_area(plan)) is not None:
                mark = plan.marks[index]
                plan.marks[index] = replace(mark, cutouts=mark.cutouts[:-1])
            elif plan.marks:
                plan.marks.pop()
        self.canvas.update()

    def paint_measurements(self, painter):
        session = self.current
        if not session:
            return
        plan = self.current_plan() if session.plan_measurements else None
        marks = plan.marks if plan else ()
        symbols = plan.symbols if plan else ()
        if not marks and not symbols and not self.measure_points and self.measure_cursor is None:
            return
        page = session.doc[session.page]
        transform = page.rotation_matrix * pdf.Matrix(self.scale, self.scale)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        def draw(points, area=False, label="", pending=False, cutouts=()):
            rotated = [point * transform for point in points]
            screen = QPolygonF([QPointF(point.x, point.y) for point in rotated])
            if not screen:
                return
            accent = QColor("#ad5300") if pending else QColor("#005b91")
            painter.setPen(QPen(accent, 2, Qt.PenStyle.DashLine if pending else Qt.PenStyle.SolidLine))
            painter.setBrush(QColor(15, 126, 183, 45) if area else Qt.BrushStyle.NoBrush)
            if area:
                area_path = QPainterPath()
                area_path.setFillRule(Qt.FillRule.OddEvenFill)
                area_path.addPolygon(screen)
                area_path.closeSubpath()
                for ring in cutouts:
                    vertices = [point * transform for point in ring]
                    area_path.addPolygon(QPolygonF([QPointF(point.x, point.y) for point in vertices]))
                    area_path.closeSubpath()
                painter.drawPath(area_path)
            elif len(screen) > 1:
                painter.drawPolyline(screen)
            painter.setBrush(QColor("white"))
            for point in screen:
                painter.drawEllipse(point, 3.5, 3.5)
            if label:
                center = screen.boundingRect().center()
                metrics = painter.fontMetrics()
                label = metrics.elidedText(label, Qt.TextElideMode.ElideRight, max(1, self.canvas.width() - 16))
                width = metrics.horizontalAdvance(label) + 14
                x = min(max(1, center.x() - width / 2), max(1, self.canvas.width() - width - 1))
                y = min(max(1, center.y() - 24), max(1, self.canvas.height() - 24))
                box = QRectF(x, y, width, 23)
                painter.setBrush(QColor(255, 255, 255, 242))
                painter.drawRoundedRect(box, 4, 4)
                painter.setPen(accent)
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)

        for mark in marks:
            draw(mark.points, mark.area, mark.caption(plan.scale), cutouts=mark.cutouts)
        for symbol, number in numbered_symbols(symbols):
            draw((symbol.point,), label=f"{symbol.category} {number}")
        if self.measure_points:
            points = [*self.measure_points]
            if self.measure_hover is not None:
                points.append(self.measure_hover)
            draw(points, pending=True)
        self.paint_measure_assist(painter, transform)


    def configure_grid(self):
        value, ok = QInputDialog.getInt(self, self.ui("Hilfsraster"), self.ui("Abstand in Millimetern (0 schaltet das Raster aus)"),
                                        self.grid_mm or 5, 0, 100)
        if ok:
            self.grid_mm = value
            self.render()

    def snapped(self, page, point):
        if not self.grid_mm:
            return point
        step = self.grid_mm * POINTS_PER_MM
        display = point * page.rotation_matrix
        return pdf.Point(round(display.x / step) * step, round(display.y / step) * step) * page.derotation_matrix

    def image_position(self, page, selected):
        old = pdf.Rect(selected["bbox"]) * page.rotation_matrix
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Bild positionieren"))
        form = QFormLayout(dialog)
        values = []
        for label, initial in (("Von links", old.x0), ("Von oben", old.y0)):
            field = QDoubleSpinBox()
            field.setDecimals(2)
            field.setRange(0, 2000)
            field.setSuffix(" mm")
            field.setValue(initial / POINTS_PER_MM)
            form.addRow(label, field)
            values.append(field)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        point = pdf.Point(*(field.value() * POINTS_PER_MM for field in values))
        return point * page.derotation_matrix - old.tl * page.derotation_matrix

    def annotate(self, selection, origin=None, endpoint=None):
        session = self.current
        if not session:
            return
        page = session.doc[session.page]
        screen = pdf.Rect(selection.left(), selection.top(), selection.right(), selection.bottom())
        rect = screen * pdf.Matrix(1 / self.scale, 1 / self.scale) * page.derotation_matrix
        point = rect.tl
        try:
            if self.mode == "Lesen":
                for note in page.annots():
                    if note.type[0] == pdf.PDF_ANNOT_TEXT and note.rect.contains(point):
                        QMessageBox.information(self, self.ui("PDF-Notiz"), note.info.get("content") or "Leere Notiz")
                        return
                for link in page.get_links():
                    if not link["from"].contains(point):
                        continue
                    if link["kind"] == pdf.LINK_GOTO and 0 <= link.get("page", -1) < len(session.doc):
                        self.thumbs.setCurrentRow(link["page"])
                    elif link["kind"] == pdf.LINK_URI and QUrl(link.get("uri", "")).scheme() == "https":
                        QDesktopServices.openUrl(QUrl(link["uri"]))
                    break
                return
            if self.mode in ("Zuschneiden", "Bild verschieben", "Bild ersetzen", "Bild positionieren"):
                if self.mode == "Bild verschieben":
                    if origin is None or endpoint is None or (endpoint - origin).manhattanLength() < 3:
                        return
                    transform = pdf.Matrix(1 / self.scale, 1 / self.scale) * page.derotation_matrix
                    start = pdf.Point(origin.x(), origin.y()) * transform
                    end = pdf.Point(endpoint.x(), endpoint.y()) * transform
                    selected = image_at(page, start)
                    anchor = pdf.Rect(selected["bbox"]).tl
                    if self.grid_mm:
                        display = pdf.Rect(selected["bbox"]) * page.rotation_matrix
                        anchor = display.tl * page.derotation_matrix
                    offset = self.snapped(page, anchor + end - start) - anchor
                elif self.mode == "Bild positionieren":
                    selected = image_at(page, point)
                    offset = self.image_position(page, selected)
                    if offset is None:
                        return
                elif self.mode == "Bild ersetzen":
                    selected = image_at(page, point)
                    path, _ = QFileDialog.getOpenFileName(self, self.ui("Ersatzbild auswählen"), "",
                                                         "Bilder (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)")
                    if not path:
                        return
                session.checkpoint(self.mode)
                try:
                    if self.mode == "Zuschneiden":
                        crop_page(page, rect)
                    elif self.mode in ("Bild verschieben", "Bild positionieren"):
                        edit_image(page, selected, offset=offset)
                    else:
                        edit_image(page, selected, replacement=path)
                except Exception:
                    session.undo()
                    raise
            elif self.mode == "Link":
                if not self.put_link(page, rect):
                    return
            elif self.mode == "Stempel":
                if not self.put_stamp(page, point):
                    return
            elif self.mode == "Textbausteine":
                if not self.put_snippet(page, rect):
                    return
            elif self.mode == "Feld":
                if not self.create_field(page, rect):
                    return
            elif self.mode in ("Text einfügen", "Textformat", "Absatz"):
                target = self.text_at(page, point) if self.mode == "Textformat" else None
                if self.mode == "Absatz":
                    target = paragraph_at(page, point)
                if not self.styled_text(page, self.snapped(page, point) if target is None else point, target):
                    return
            elif self.mode == "Text":

                if not self.correct_text(page, point):
                    return
            elif self.mode == "Schwärzen":
                if rect.width < 2 or rect.height < 2:
                    return
                if QMessageBox.question(self, self.ui("Bereich schwärzen"),
                                        self.ui("Text und Bildinhalt in diesem Bereich aus der Kopie entfernen?")
                                        ) != QMessageBox.StandardButton.Yes:
                    return
                session.checkpoint("Bereich schwärzen")
                try:
                    redact_area(page, rect)
                except Exception:
                    session.undo()
                    raise
            elif self.mode == "Markieren":
                words = [pdf.Rect(word[:4]) for word in page.get_text("words")
                         if rect.contains(pdf.Rect(word[:4]).tl + (pdf.Rect(word[:4]).br - pdf.Rect(word[:4]).tl) * 0.5)]
                if not words:
                    self.statusBar().showMessage(self.ui("Kein auswählbarer Text in diesem Bereich."), 4500)
                    return
                session.checkpoint("Text markieren")
                page.add_highlight_annot(words)
            elif self.mode == "Notiz":
                text, ok = QInputDialog.getMultiLineText(self, "Notiz", "Kommentar")
                if not ok or not text.strip():
                    return
                session.checkpoint("Notiz hinzufügen")
                page.add_text_annot(point, text)
            elif self.mode == "Formular":
                widget = next((field for field in page.widgets() if field.rect.contains(point)), None)
                if not widget:
                    self.statusBar().showMessage(self.ui("An dieser Stelle befindet sich kein Formularfeld."), 4500)
                    return
                if widget.field_flags & pdf.PDF_FIELD_IS_READ_ONLY:
                    raise ValueError("Dieses Feld ist schreibgeschützt.")
                if widget.field_type == pdf.PDF_WIDGET_TYPE_TEXT:
                    value, ok = QInputDialog.getText(self, self.ui("Formularfeld"), widget.field_label or widget.field_name,
                                                     text=str(widget.field_value or ""))
                elif widget.field_type == pdf.PDF_WIDGET_TYPE_CHECKBOX:
                    value, ok = QInputDialog.getItem(self, self.ui("Kontrollkästchen"), widget.field_name,
                                                     ["Aktiviert", "Leer"], editable=False)
                    value = widget.on_state() if value == "Aktiviert" else "Off"
                elif widget.field_type in (pdf.PDF_WIDGET_TYPE_COMBOBOX, pdf.PDF_WIDGET_TYPE_LISTBOX):
                    choices = widget.choice_values or []
                    value, ok = QInputDialog.getItem(self, self.ui("Formularfeld"), widget.field_name, choices, editable=False)
                else:
                    raise ValueError("Dieser Formularfeldtyp wird noch nicht unterstützt.")
                if not ok:
                    return
                session.checkpoint("Formular ausfüllen")
                widget.field_value = value
                widget.update()
            else:
                return
        except Exception as exc:
            self.error(exc)
            return
        self.changed()

    def acquire_scan(self, scan, device_id="", feeder=0, samsung=False):
        command, env = scan_command(scan, device_id, feeder, samsung)
        return self.acquire_command(command, env, "Scanner liest Seiten ein …" if feeder else "Scanner liest die Seite ein …")

    def acquire_command(self, command, env, label):
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            result = self.wait_for_scanner(command, env, label, output, errors)
            if result is None:
                return None
            output.seek(0)
            data = output.read(12000)
            if result not in (0, 4):
                errors.seek(0)
                data += b"\n" + errors.read(12000)
            return result, data

    def wait_for_scanner(self, command, env, label, output, errors):
        try:
            process = subprocess.Popen(command, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
                                       stdout=output, stderr=errors)
        except OSError as exc:
            self.error(exc)
            return None
        progress = QProgressDialog(label, self.ui("Abbrechen"), 0, 0, QApplication.activeModalWidget() or self)
        progress.setWindowTitle(self.ui("Vom Scanner einlesen"))
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        timer = QTimer(progress, interval=250)
        timer.timeout.connect(lambda: progress.accept() if process.poll() is not None else None)
        timer.start()
        outcome = progress.exec()
        timer.stop()
        if outcome != QDialog.DialogCode.Accepted:
            if process.poll() is None:
                try:
                    process.terminate()
                except OSError:
                    pass
            process.wait()
            return None
        return process.wait()

    def scan_device(self, scan, feeder=0, samsung=False):
        acquired = self.acquire_scan(scan, feeder=feeder, samsung=samsung)
        if acquired is None:
            return None
        status, stdout = acquired
        if status == 4:
            try:
                devices = json.loads(stdout.decode("utf-8"))
                names = [f"{index + 1}. {device['name']}" for index, device in enumerate(devices)]
            except (ValueError, KeyError, TypeError):
                self.error(self.ui("Die verfügbaren Scanner konnten nicht ermittelt werden."))
                return None
            choice, ok = QInputDialog.getItem(self, self.ui("Scanner auswählen"), self.ui("Gerät"), names, editable=False)
            if not ok:
                return None
            acquired = self.acquire_scan(scan, devices[names.index(choice)]["id"], feeder=feeder, samsung=samsung)
            if acquired is None:
                return None
            status, stdout = acquired
        if status == 3:
            self.error("Windows meldet keinen Samsung-Scanner über WIA." if samsung
                       else "Windows meldet keinen WIA-Scanner. Prüfe den Anschluss und den Scannertreiber.")
            return None
        return status, stdout

    def scan_page(self, scan, samsung=False):
        acquired = self.scan_device(scan, samsung=samsung)
        if acquired is None or acquired[0] == 2:
            return None
        status, stdout = acquired
        if status != 0 or not scan.is_file():
            self.error(self.ui("Windows konnte kein Bild vom Scanner einlesen. Prüfe das Gerät und versuche es erneut."))
            return None
        match = re.search(rb"(\d+),(\d+)", stdout)
        dpi = tuple(map(int, match.groups())) if match else None
        return scanned_document(scan, dpi)

    def scan_feeder(self, folder):
        count, ok = QInputDialog.getInt(self, self.ui("Automatischer Blatteinzug"),
                                        self.ui("Maximale Seitenzahl (der Einzug stoppt früher, wenn er leer ist)"), 30, 1, 200)
        if not ok:
            return
        result = self.scan_device(folder, feeder=count)
        records = list(feeder_pages(folder))
        if result and result[0] != 0:
            status = result[0]
            message = {2: "Der Scan wurde abgebrochen.", 5: "Der WIA-Treiber meldet keinen unterstützten Blatteinzug.",
                       6: "Der Blatteinzug ist leer."}.get(status, "Der Scanner hat den Einzug mit einem Fehler beendet.")
            if records:
                message += f" {len(records)} bereits gescannte Seiten bleiben in der Vorschau."
            QMessageBox.information(self, self.ui("Blatteinzug"), message)
        if not records:
            return
        document = pdf.open()
        try:
            for path, dpi in records:
                with scanned_document(path, dpi) as page:
                    document.insert_pdf(page)
            return document
        except Exception:
            document.close()
            raise

    def scan_twain(self, folder):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        default = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "NAPS2" / "NAPS2.Console.exe"
        executable = Path(settings.value("scan/twain-console", str(default), str))
        if not executable.is_file():
            path, _ = QFileDialog.getOpenFileName(self, self.ui("Installierte NAPS2.Console.exe auswählen"),
                                                   str(executable.parent), "NAPS2-Konsole (NAPS2.Console.exe)")
            if not path:
                return
            executable = Path(path)
        if executable.name.casefold() != "naps2.console.exe":
            raise ValueError("Bitte NAPS2.Console.exe aus der separat installierten NAPS2-Anwendung auswählen.")
        result = self.acquire_command(twain_command(executable), None, "TWAIN-Geräte werden gesucht …")
        if result is None:
            return
        status, output = result
        names = [line.strip() for line in output.decode("utf-8-sig", errors="replace").splitlines() if line.strip()]
        if status != 0 or not names:
            raise ValueError("NAPS2 meldet keinen erreichbaren TWAIN-Scanner. Prüfe den TWAIN-Treiber des Herstellers.")
        name, ok = QInputDialog.getItem(self, self.ui("TWAIN-Scanner"), self.ui("Gerät"), names, editable=False)
        if not ok:
            return
        source, ok = QInputDialog.getItem(self, self.ui("Papierquelle"), self.ui("Einzug oder Glas"), ["Blatteinzug", "Scannerglas"], editable=False)
        if not ok:
            return
        settings.setValue("scan/twain-console", str(executable))
        target = folder / "TWAIN.pdf"
        result = self.acquire_command(twain_command(executable, target, name, source == "Blatteinzug"), None,
                                      "TWAIN-Scanner liest Seiten ein …")
        if result is None:
            return
        if not target.is_file():
            details = result[1].decode("utf-8-sig", errors="replace").strip()
            message = "TWAIN hat keine Seite geliefert. Möchtest du dieselbe Papierquelle über Windows WIA versuchen?"
            if details:
                message += "\n\n" + details[-600:]
            if QMessageBox.question(self, self.ui("Scanner-Anbindung wechseln"), message,
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            return self.scan_feeder(folder) if source == "Blatteinzug" else self.scan_page(folder / "WIA.png")
        document = pdf.open(target)
        if not document.is_pdf or document.needs_pass or not len(document):
            document.close()
            raise ValueError("Der TWAIN-Scan hat keine lesbare PDF geliefert.")
        if result[0]:
            QMessageBox.information(self, self.ui("TWAIN"), self.ui("Der Scan wurde vorzeitig beendet. Prüfe die übernommenen Seiten."))
        return document

    def save_scanned_document(self, document):
        target, _ = QFileDialog.getSaveFileName(self, self.ui("Scan als PDF speichern"),
                                              str(Path.home() / "Documents" / "Scan.pdf"), "PDF-Dateien (*.pdf)")
        if not target:
            return
        path = Path(target if target.lower().endswith(".pdf") else target + ".pdf")
        if any(path.resolve() == session.path.resolve() for session in self.sessions):
            self.error(self.ui("Bitte einen anderen Namen als den einer geöffneten PDF wählen."))
            return
        save_copy(document, path)
        self.open_path(str(path))

    def scan_from_device(self):
        try:
            with tempfile.TemporaryDirectory() as folder:
                document = self.scan_page(Path(folder) / "Scan.png")
                if document is not None:
                    with document:
                        self.save_scanned_document(document)
        except Exception as exc:
            self.error(exc)

    def quick_samsung_scan(self):
        self.scan_stack(quick=True)

    def scan_stack(self, quick=False):
        with tempfile.TemporaryDirectory() as folder, pdf.open() as document:
            dialog = QDialog(self)
            dialog.setWindowTitle("Samsung → Posteingang" if quick else "Scanassistent")
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel("Die erste Seite wird über Windows WIA gescannt. Lege danach bei Bedarf die nächste Seite auf."
                                    if quick else "Lege eine Seite auf und klicke auf „Seite scannen“. Ziehe die Miniaturen zum Sortieren."))
            settings = QSettings("PDF Werkbank", "PDF Werkbank")
            a4 = QCheckBox(self.ui("Samsung-Profil · Seiten auf A4 einpassen"))
            a4.setChecked(settings.value("scan/a4", False, type=bool))
            layout.addWidget(a4)
            hint = QLabel(self.ui("Bei „Schief“ kannst du das Kästchen für die Korrektur aktivieren. Prüfe leere und ähnliche Seiten in der Vorschau."))
            hint.setWordWrap(True)
            layout.addWidget(hint)
            pages = QListWidget()
            pages.setIconSize(QSize(95, 125))
            pages.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
            layout.addWidget(pages, 1)
            row = QHBoxLayout()
            add = QPushButton(self.ui("Seite scannen"))
            feeder = QPushButton(self.ui("Blatteinzug"))
            twain = QPushButton(self.ui("TWAIN"))
            remove = QPushButton(self.ui("Aus Auswahl entfernen"))
            remove.setEnabled(False)
            row.addWidget(add)
            row.addWidget(feeder)
            row.addWidget(twain)
            feeder.setVisible(not quick)
            twain.setVisible(not quick)
            row.addWidget(remove)
            layout.addLayout(row)
            ocr = QCheckBox(self.ui("Scan-PDF durchsuchbar machen (Deutsch und Englisch)"))
            ocr.setChecked(settings.value("scan/ocr", True, type=bool))
            layout.addWidget(ocr)
            archive = QCheckBox(self.ui("Als geprüftes PDF/A-Archiv speichern"))
            layout.addWidget(archive)
            inbox = QCheckBox(self.ui("Im Scan-Posteingang ablegen"))
            layout.addWidget(inbox)
            if quick:
                inbox.setChecked(True)
                inbox.hide()
                archive.hide()
            inbox.toggled.connect(lambda checked: archive.setChecked(False) if checked else None)
            archive.toggled.connect(lambda checked: inbox.setChecked(False) if checked else None)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
            save_button.setText("In den Posteingang" if quick else "Als eine PDF speichern")
            save_button.setEnabled(False)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            fingerprints = []

            def add_previews(start):
                for index in range(start, len(document)):
                    page = document[index]
                    blank, angle, fingerprint = scan_quality(page)
                    notes = [note for note in ("Möglicherweise leer" if blank else "",
                                               "Mögliches Duplikat" if any(similar_scan(fingerprint, old)
                                                                            for old in fingerprints) else "",
                                               f"Schief ({angle:+d}°)" if angle else "") if note]
                    from scan_review import quality_hints
                    notes.extend(self.ui(hint) for hint in quality_hints(page))
                    fingerprints.append(fingerprint)
                    item = QListWidgetItem(QIcon(pixmap(page, min(95 / page.rect.width, 125 / page.rect.height))),
                                           " · ".join([f"Scan {index + 1}", *notes]))
                    item.setData(Qt.ItemDataRole.UserRole, index)
                    item.setData(Qt.ItemDataRole.UserRole + 1, angle)
                    if angle:
                        item.setCheckState(Qt.CheckState.Unchecked)
                    pages.addItem(item)
                    pages.setCurrentItem(item)
                    save_button.setEnabled(True)

            def capture(method):
                try:
                    with tempfile.TemporaryDirectory(dir=folder) as capture_folder:
                        location = Path(capture_folder)
                        source = method(location)
                        if source is None:
                            return
                        first = len(document)
                        with source:
                            document.insert_pdf(source)
                        add_previews(first)
                except Exception as exc:
                    self.error(exc)

            def discard():
                if pages.currentRow() >= 0:
                    pages.takeItem(pages.currentRow())
                save_button.setEnabled(pages.count() > 0)

            def capture_glass():
                capture(lambda location: self.scan_page(location / "scan.png", samsung=True)
                        if quick else self.scan_page(location / "scan.png"))

            add.clicked.connect(capture_glass)
            feeder.clicked.connect(lambda: capture(self.scan_feeder))
            twain.clicked.connect(lambda: capture(self.scan_twain))
            remove.clicked.connect(discard)
            pages.currentRowChanged.connect(lambda index: remove.setEnabled(index >= 0))
            dialog.resize(620, 575)
            if quick:
                QTimer.singleShot(0, dialog, capture_glass)
            if dialog.exec() != QDialog.DialogCode.Accepted or not pages.count():
                return
            settings.setValue("scan/a4", a4.isChecked())
            settings.setValue("scan/ocr", ocr.isChecked())
            try:
                with pdf.open() as result:
                    for index in range(pages.count()):
                        item = pages.item(index)
                        angle = item.data(Qt.ItemDataRole.UserRole + 1) if item.checkState() == Qt.CheckState.Checked else 0
                        append_scan(result, document[item.data(Qt.ItemDataRole.UserRole)], a4.isChecked(), angle)
                    if ocr.isChecked():
                        count, failures = self.send_ocr(result, range(len(result)), self.ocr_language())
                        if count is None:
                            if not quick:
                                return
                            QMessageBox.information(self, self.ui("Texterkennung abgebrochen"),
                                                    self.ui("Die gescannten Seiten werden im Posteingang behalten."))
                        if failures:
                            QMessageBox.information(self, self.ui("Texterkennung"), "Ohne neue Textebene: Seite " +
                                                    ", ".join(map(str, failures)))
                    if inbox.isChecked():
                        self.queue_scan(result)
                        self.scan_inbox()
                    elif archive.isChecked():
                        self.archive_document(result, Path.home() / "Documents" / "Scan - Archiv.pdf",
                                              run_ocr=False)
                    else:
                        self.save_scanned_document(result)
            except Exception as exc:
                self.error(exc)

    def inbox_folder(self):
        return Path(self.favorite_settings.value("scan/inbox-folder", str(default_scan_inbox()), str))

    def queue_scan(self, doc):
        folder = self.inbox_folder()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{date.today().isoformat()}-{uuid.uuid4().hex}.pdf"
        save_copy(doc, target)
        return target

    def scan_drafts(self):
        drafts = []
        for path in pdf_files(self.inbox_folder(), False):
            try:
                drafts.append((path.stat().st_mtime_ns, path))
            except OSError:
                continue
        return [path for _, path in sorted(drafts, reverse=True)]

    def scan_inbox(self, selected_path=None):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        folder = self.inbox_folder()
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Scan-Posteingang"))
        dialog.resize(650, 480)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(self.ui("Die Vorschläge entstehen aus dem lokal erkannten Text. Prüfe Namen und Ablage vor dem Speichern.")))
        rows = QListWidget()
        layout.addWidget(rows, 1)
        form = QFormLayout()
        base = QLineEdit(settings.value("scan/archive-folder", "", str))
        name = QLineEdit()
        category = QLineEdit()
        form.addRow(self.ui("Archivordner"), base)
        form.addRow(self.ui("Unterordner"), category)
        form.addRow(self.ui("Dateiname"), name)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        choose = buttons.addButton(self.ui("Archivordner wählen"), QDialogButtonBox.ButtonRole.ActionRole)
        archive = buttons.addButton(self.ui("Prüfen und archivieren"), QDialogButtonBox.ButtonRole.ActionRole)
        batch = buttons.addButton(self.ui("Mehrere archivieren"), QDialogButtonBox.ButtonRole.ActionRole)
        correct = buttons.addButton(self.ui("OCR korrigieren"), QDialogButtonBox.ButtonRole.ActionRole)
        split = buttons.addButton(self.ui("Stapel aufteilen"), QDialogButtonBox.ButtonRole.ActionRole)
        discard = buttons.addButton(self.ui("Entwurf löschen"), QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)
        run_buttons = QHBoxLayout()
        resume = QPushButton(self.ui("Archivlauf fortsetzen"))
        forget = QPushButton(self.ui("Gespeicherten Lauf verwerfen"))
        run_buttons.addWidget(resume)
        run_buttons.addWidget(forget)
        scan_job = QPushButton(self.ui("Excel-Scan-Auftrag prüfen"))
        configure_job = QPushButton(self.ui("Excel-Scan-Auftrag einrichten"))
        run_buttons.addWidget(scan_job)
        run_buttons.addWidget(configure_job)
        run_buttons.addStretch()
        layout.addLayout(run_buttons)
        drafts = []

        def refresh():
            drafts[:] = self.scan_drafts()
            rows.clear()
            for index, path in enumerate(drafts):
                rows.addItem(f"{path.name[:10]} · Scan {len(drafts) - index}")
            rows.setCurrentRow(0)
            archive.setEnabled(bool(drafts))
            pending = ArchiveRun(folder).path.is_file()
            batch.setEnabled(bool(drafts) and not pending)
            resume.setEnabled(pending)
            forget.setEnabled(pending)
            correct.setEnabled(bool(drafts))
            split.setEnabled(bool(drafts))
            discard.setEnabled(bool(drafts))
            scan_job.setEnabled(bool(self.pending_scan_job(drafts)))

        def suggest(index):
            if index < 0:
                name.clear()
                category.clear()
                return
            try:
                path = drafts[index]
                with pdf.open(path) as doc:
                    filename, group = filename_hint(doc, date.fromisoformat(path.name[:10]))
                name.setText(filename)
                category.setText(group)
            except Exception as exc:
                self.error(exc)

        def select_base():
            value = QFileDialog.getExistingDirectory(dialog, self.ui("Archivordner auswählen"), base.text())
            if value:
                base.setText(value)

        def archive_draft():
            index = rows.currentRow()
            if index < 0:
                return
            try:
                root = Path(base.text().strip())
                target = archive_target(root, folder, name.text(), category.text())
                target.parent.mkdir(exist_ok=True)
                settings.setValue("scan/archive-folder", str(root))
                path = drafts[index]
                with pdf.open(path) as doc:
                    saved = self.archive_document(doc, target, confirmed_target=True)
                if saved:
                    path.unlink(missing_ok=True)
                    refresh()
            except Exception as exc:
                self.error(exc)

        def discard_draft():
            index = rows.currentRow()
            if index >= 0 and QMessageBox.question(dialog, self.ui("Entwurf löschen"), self.ui("Diesen lokalen Scan-Entwurf löschen?")
                                                   ) == QMessageBox.StandardButton.Yes:
                try:
                    drafts[index].unlink(missing_ok=True)
                    refresh()
                except OSError as exc:
                    self.error(exc)

        def split_selected():
            index = rows.currentRow()
            if index >= 0:
                try:
                    if self.split_scan_draft(drafts[index]):
                        refresh()
                except Exception as exc:
                    self.error(exc)

        def correct_selected():
            index = rows.currentRow()
            if index < 0:
                return
            try:
                path = drafts[index]
                if any(path.resolve() == session.path.resolve() for session in self.sessions):
                    raise ValueError("Diese Datei ist als Tab geöffnet. Verwende dort die OCR-Korrektur.")
                with pdf.open(stream=path.read_bytes(), filetype="pdf") as doc:
                    edits = self.review_ocr(doc, 0)
                    if edits:
                        for page, values in edits.items():
                            replace_ocr_layer(doc[page], values)
                        save_copy(doc, path)
                        suggest(index)
            except Exception as exc:
                self.error(exc)

        rows.currentRowChanged.connect(suggest)
        choose.clicked.connect(select_base)
        archive.clicked.connect(archive_draft)
        batch.clicked.connect(lambda: (self.review_archive_batch(drafts, base.text()), refresh()))
        resume.clicked.connect(lambda: (self.manage_archive_run(folder), refresh()))
        forget.clicked.connect(lambda: (self.manage_archive_run(folder, discard=True), refresh()))
        correct.clicked.connect(correct_selected)
        split.clicked.connect(split_selected)
        discard.clicked.connect(discard_draft)
        scan_job.clicked.connect(lambda: (self.run_inbox_scan_job(), refresh()))
        configure_job.clicked.connect(lambda: (self.configure_inbox_scan_job(), refresh()))
        refresh()
        if selected_path is not None:
            if selected_path not in drafts:
                self.statusBar().showMessage(self.ui("Dieser Scan liegt nicht mehr im Posteingang."), 8000)
                return
            rows.setCurrentRow(drafts.index(selected_path))
        dialog.exec()

    def review_archive_batch(self, drafts, initial_folder):
        if not drafts:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Scan-Entwürfe gemeinsam freigeben"))
        dialog.resize(920, 560)
        layout = QVBoxLayout(dialog)
        explanation = QLabel(self.ui("Prüfe Dateiname und Unterordner in jeder Zeile. Nur angekreuzte Entwürfe "
                             "werden archiviert. Bei Fehlern bleibt der jeweilige Entwurf im Posteingang."))
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        controls.addWidget(QLabel(self.ui("Archivordner")))
        base = QLineEdit(initial_folder)
        controls.addWidget(base, 1)
        browse = QPushButton(self.ui("Ordner wählen"))
        controls.addWidget(browse)
        table = QTableWidget(len(drafts), 5)
        table.setHorizontalHeaderLabels([self.ui("Auswahl"), self.ui("Miniatur"), self.ui("Seiten"), self.ui("Dateiname"), self.ui("Unterordner")])
        table.setIconSize(QSize(56, 72))
        table.verticalHeader().setVisible(False)
        for index in range(5):
            mode = QHeaderView.ResizeMode.Stretch if index in (3, 4) else QHeaderView.ResizeMode.ResizeToContents
            table.horizontalHeader().setSectionResizeMode(index, mode)
        layout.addWidget(table, 1)
        proposed = set()
        for row, path in enumerate(drafts):
            table.setRowHeight(row, 76)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            table.setItem(row, 0, check)
            try:
                with pdf.open(path) as doc:
                    filename, group = filename_hint(doc, date.fromisoformat(path.name[:10]))
                    page = doc[0]
                    icon = QIcon(pixmap(page, min(56 / page.rect.width, 70 / page.rect.height)))
                    thumb = QTableWidgetItem(icon, "")
                    count = QTableWidgetItem(str(len(doc)))
                stem = Path(filename).stem
                number = 2
                while (group.casefold(), filename.casefold()) in proposed:
                    filename = f"{stem} ({number}).pdf"
                    number += 1
                proposed.add((group.casefold(), filename.casefold()))
                check.setCheckState(Qt.CheckState.Checked)
            except Exception as exc:
                filename, group = "Entwurf konnte nicht gelesen werden", ""
                thumb, count = QTableWidgetItem(), QTableWidgetItem("–")
                check.setCheckState(Qt.CheckState.Unchecked)
                check.setFlags(Qt.ItemFlag.NoItemFlags)
                check.setToolTip(str(exc))
            for column, item in ((1, thumb), (2, count), (3, QTableWidgetItem(filename)), (4, QTableWidgetItem(group))):
                if column < 3:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(row, column, item)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton(self.ui("Auswahl archivieren"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def select_folder():
            directory = QFileDialog.getExistingDirectory(dialog, self.ui("Archivordner auswählen"), base.text())
            if directory:
                base.setText(directory)

        browse.clicked.connect(select_folder)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            root = Path(base.text().strip())
            jobs, names = [], set()
            try:
                for row, path in enumerate(drafts):
                    if table.item(row, 0).checkState() != Qt.CheckState.Checked:
                        continue
                    try:
                        target = archive_target(root, path.parent, table.item(row, 3).text(), table.item(row, 4).text())
                        key = os.path.normcase(str(target.resolve()))
                        if key in names:
                            raise ValueError("Der Zielname kommt in der Auswahl mehrfach vor.")
                        names.add(key)
                        jobs.append((path, target))
                    except ValueError as exc:
                        table.setCurrentCell(row, 3)
                        raise ValueError(f"Zeile {row + 1}. {exc}") from exc
                if not jobs:
                    raise ValueError("Bitte mindestens einen Entwurf auswählen.")
            except ValueError as exc:
                self.error(exc)
                continue
            QSettings("PDF Werkbank", "PDF Werkbank").setValue("scan/archive-folder", str(root))
            self.start_archive_run(jobs)
            return

    def start_archive_run(self, jobs):
        if jobs:
            self.manage_archive_run(jobs[0][0].parent, jobs=jobs)

    def manage_archive_run(self, folder, jobs=None, discard=False):
        run = ArchiveRun(folder)
        lock = QLockFile(str(run.inbox / ".archivlauf.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            self.error(self.ui("Der Archivlauf ist in einem anderen Fenster geöffnet."))
            return
        try:
            if discard:
                if QMessageBox.question(self, self.ui("Archivlauf verwerfen"),
                                        self.ui("Den gespeicherten Ablauf verwerfen? Die verbliebenen Entwürfe bleiben erhalten.")
                                        ) == QMessageBox.StandardButton.Yes:
                    run.path.unlink(missing_ok=True)
                return
            if jobs is not None:
                run.begin(jobs)
            else:
                run.load()
            self.archive_batch([run.paths(job) for job in run.jobs], run)
        except Exception as exc:
            self.error(exc)
        finally:
            lock.unlock()

    def archive_batch(self, jobs, journal=None):
        tools = self.standard_tools()
        if tools is None:
            return
        progress = QProgressDialog(self.ui("Archivkopien werden erstellt …"), "Pausieren" if journal else "Abbrechen", 0, len(jobs),
                                   QApplication.activeModalWidget() or self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        saved, skipped, failures, notes = 0, 0, [], []
        cancelled = False
        try:
            for index, (draft, target) in enumerate(jobs):
                progress.setValue(index)
                progress.setLabelText(self.ui_format('Prüfe {0} …', target.name))
                QApplication.processEvents()
                if progress.wasCanceled():
                    cancelled = True
                    break
                try:
                    record = journal.jobs[index] if journal else None
                    if record and record["done"]:
                        skipped += 1
                        continue
                    if record and target.resolve() != target:
                        raise ValueError("Der freigegebene Zielpfad hat sich geändert.")
                    if record and record["sha256"] and target.is_file() and digest_file(target) == record["sha256"]:
                        if draft.exists():
                            if not journal.matches_source(record):
                                raise ValueError("Der Entwurf wurde nach der Freigabe geändert.")
                            draft.unlink()
                        record["done"] = True
                        journal.write()
                        skipped += 1
                        continue
                    if record and not journal.matches_source(record):
                        raise ValueError("Der Entwurf wurde nach der Freigabe geändert.")
                    if target.exists() or any(target.resolve() == session.path.resolve() for session in self.sessions):
                        raise ValueError("Die Zieldatei ist bereits vorhanden oder geöffnet.")
                    target.parent.mkdir(exist_ok=True)
                    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                        candidate = Path(folder) / "Archiv.pdf"
                        with pdf.open(draft) as source:
                            if not source.is_pdf or source.needs_pass or not len(source):
                                raise ValueError("Der Entwurf ist keine lesbare ungeschützte PDF.")
                            summary = self.build_archive(source, candidate, True, tools)
                        if summary is None or progress.wasCanceled():
                            cancelled = True
                            break
                        if record:
                            if not journal.matches_source(record):
                                raise ValueError("Der Entwurf wurde während der Prüfung geändert.")
                            record["sha256"] = digest_file(candidate)
                            journal.write()
                        candidate.rename(target)
                    saved += 1
                    if "Ohne Suchtext" in summary:
                        notes.append(f"{target.name}. {summary}")
                    if record and draft.exists() and not journal.matches_source(record):
                        raise ValueError("Die Kopie wurde gespeichert, der inzwischen geänderte Entwurf bleibt erhalten.")
                    draft.unlink(missing_ok=True)
                    if record:
                        record["done"] = True
                        journal.write()
                except Exception as exc:
                    failures.append(f"{target.name}. {exc}")
        finally:
            progress.close()
        if journal and all(job["done"] for job in journal.jobs):
            journal.path.unlink(missing_ok=True)
        report = QMessageBox(self)
        report.setWindowTitle(self.ui("Archivierung abgeschlossen"))
        report.setText(f"{saved} geprüfte Archivkopien gespeichert. {len(failures)} Fehler."
                       + (f" {skipped} bereits fertig." if skipped else "")
                       + (" Der Lauf wurde unterbrochen." if cancelled and journal else
                          " Der Lauf wurde abgebrochen." if cancelled else ""))
        if failures or notes:
            report.setInformativeText(self.ui("Die Details zeigen Fehler und Seiten ohne Suchtext."))
            report.setDetailedText("\n\n".join(failures + notes))
        report.exec()

    def split_scan_draft(self, original):
        with tempfile.TemporaryDirectory(dir=original.parent) as folder:
            with pdf.open(original) as doc:
                if len(doc) < 2:
                    QMessageBox.information(self, self.ui("Stapel aufteilen"), self.ui("Der Entwurf enthält nur eine Seite."))
                    return []
                ranges = self.review_scan_breaks(doc)
                if len(ranges) < 2:
                    return []
                parts = []
                for first, end in ranges:
                    name = f"{original.name[:10]}-{uuid.uuid4().hex}.pdf"
                    path = Path(folder) / name
                    with pdf.open() as part:
                        part.insert_pdf(doc, from_page=first, to_page=end - 1)
                        save_copy(part, path)
                    parts.append(path)
            promoted = []
            try:
                for part in parts:
                    target = original.parent / part.name
                    part.rename(target)
                    promoted.append(target)
                original.unlink()
            except Exception:
                for target in promoted:
                    target.unlink(missing_ok=True)
                raise
        self.statusBar().showMessage(self.ui_format('{0} einzelne Entwürfe liegen zum Archivieren bereit.', len(promoted)), 8000)
        return promoted

    def review_scan_breaks(self, doc):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Scan-Stapel aufteilen"))
        dialog.resize(940, 640)
        layout = QVBoxLayout(dialog)
        notice = QLabel(self.ui("Markiere jede Seite, auf der ein neues Dokument beginnt. Alle Seiten bleiben erhalten. "
                        "Die einzelnen Entwürfe kannst du anschließend im Posteingang prüfen und archivieren."))
        notice.setWordWrap(True)
        layout.addWidget(notice)
        pane = QSplitter()
        layout.addWidget(pane, 1)
        rows = QListWidget()
        pane.addWidget(rows)
        previews = QWidget()
        sides = QHBoxLayout(previews)
        images = []
        for _ in range(2):
            image = QLabel()
            image.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sides.addWidget(image, 1)
            images.append(image)
        pane.addWidget(previews)
        pane.setStretchFactor(1, 3)
        suggested = set(scan_breaks(doc))
        for index in range(len(doc)):
            item = QListWidgetItem()
            if index:
                item.setCheckState(Qt.CheckState.Checked if index in suggested else Qt.CheckState.Unchecked)
            rows.addItem(item)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        apply.setText(self.ui("Einzelne Entwürfe erstellen"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def ranges():
            return scan_ranges(len(doc), [index for index in range(1, len(doc))
                                          if rows.item(index).checkState() == Qt.CheckState.Checked])

        def label_groups():
            rows.blockSignals(True)
            try:
                groups = ranges()
                for number, (start, end) in enumerate(groups, 1):
                    for index in range(start, end):
                        label = f"Seite {index + 1} · Dokument {number}"
                        if index == start:
                            label += " · Anfang"
                        if index in suggested:
                            label += " · Vorschlag"
                        rows.item(index).setText(label)
                apply.setEnabled(len(groups) > 1)
            finally:
                rows.blockSignals(False)

        def preview(index):
            for image, page_index in zip(images, (index - 1, index)):
                if page_index < 0:
                    image.setText(self.ui("Keine vorherige Seite"))
                else:
                    page = doc[page_index]
                    image.setPixmap(pixmap(page, min(300 / page.rect.width, 490 / page.rect.height)))

        rows.itemChanged.connect(lambda _: label_groups())
        rows.currentRowChanged.connect(preview)
        rows.setCurrentRow(min(suggested) if suggested else 0)
        label_groups()
        return ranges() if dialog.exec() == QDialog.DialogCode.Accepted else []

    def document_tools(self, checked=False):
        from document_tools import choose
        choose(self, save_copy, page_selection)

    def bookmarks(self):
        session = self.current
        if not session:
            return
        entries = session.doc.get_toc(simple=False)
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Lesezeichen"))
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        layout.addWidget(listing, 1)
        row = QHBoxLayout()
        for title in ("Zu Seite", "Hinzufügen", "Umbenennen", "Entfernen"):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, action=title: perform(action))
            row.addWidget(button)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def redraw(index=0):
            listing.clear()
            for depth, title, page, _ in entries:
                listing.addItem("    " * (depth - 1) + f"{title}  ·  {page if page > 0 else '–'}")
            listing.setCurrentRow(min(index, len(entries) - 1))

        def perform(action):
            nonlocal entries
            index = listing.currentRow()
            updated = [entry.copy() for entry in entries]
            if action == "Hinzufügen":
                name, ok = QInputDialog.getText(dialog, self.ui("Lesezeichen hinzufügen"), self.ui("Titel"))
                if not ok or not name.strip():
                    return
                updated.append([1, name.strip(), session.page + 1, {"kind": pdf.LINK_GOTO, "page": session.page}])
                index = len(updated) - 1
            elif index < 0:
                return
            elif action == "Zu Seite":
                if entries[index][2] > 0:
                    self.thumbs.setCurrentRow(entries[index][2] - 1)
                    dialog.accept()
                return
            elif action == "Umbenennen":
                name, ok = QInputDialog.getText(dialog, self.ui("Lesezeichen umbenennen"), self.ui("Titel"), text=entries[index][1])
                if not ok or not name.strip():
                    return
                updated[index][1] = name.strip()
            else:
                depth = updated[index][0]
                stop = index + 1
                while stop < len(updated) and updated[stop][0] > depth:
                    updated[stop][0] -= 1
                    stop += 1
                del updated[index]
            session.checkpoint("Lesezeichen bearbeiten")
            try:
                session.doc.set_toc(updated)
            except Exception as exc:
                session.undo()
                self.error(exc)
                return
            entries = updated
            self.changed()
            redraw(index)

        listing.itemDoubleClicked.connect(lambda _: perform("Zu Seite"))
        redraw()
        dialog.resize(560, 450)
        dialog.exec()

    def add_page_numbers(self):
        session = self.current
        if not session:
            return
        value, ok = QInputDialog.getText(self, self.ui("Seitenzahlen einfügen"), self.ui("Seiten (z. B. 1, 3-5)"),
                                         text=f"1-{len(session.doc)}")
        if not ok:
            return
        try:
            indices = page_selection(value, len(session.doc))
        except ValueError as exc:
            self.error(exc)
            return
        session.checkpoint("Seitenzahlen einfügen")
        try:
            for index in indices:
                page = session.doc[index]
                number = str(index + 1)
                width = pdf.get_text_length(number, fontsize=10)
                point = pdf.Point((page.rect.width - width) / 2, page.rect.height - 17) * page.derotation_matrix
                page.insert_text(point, number, fontsize=10, rotate=page.rotation)
        except Exception as exc:
            session.undo()
            self.error(exc)
            return
        self.changed()

    def headers_and_footers(self):
        session = self.current
        if not session:
            return
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        try:
            templates = json.loads(settings.value("document/page-labels", "{}", str))
            if not isinstance(templates, dict):
                raise ValueError()
        except ValueError:
            templates = {}
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Kopf- und Fußzeilen"))
        dialog.resize(680, 730)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        layout.addLayout(form)
        template = QComboBox()
        template.addItem("Neue Vorlage")
        template.addItems(sorted(templates))
        form.addRow(self.ui("Vorlage"), template)
        header = QLineEdit()
        footer = QLineEdit("Seite {Seite} von {Seiten}")
        indices = QLineEdit(f"1-{len(session.doc)}")
        alignment = QComboBox()
        alignment.addItems(["links", "mittig", "rechts"])
        alignment.setCurrentText("mittig")
        size = QSpinBox()
        size.setRange(6, 24)
        size.setValue(10)
        sample = QSpinBox()
        sample.setRange(1, len(session.doc))
        sample.setValue(session.page + 1)
        for label, field in (("Kopfzeile", header), ("Fußzeile", footer), ("Seiten", indices),
                             ("Ausrichtung", alignment), ("Schriftgröße", size), ("Vorschauseite", sample)):
            form.addRow(label, field)
        layout.addWidget(QLabel(self.ui("Platzhalter  {Seite}   {Seiten}   {Datum}   {Datei}")))
        status = QLabel()
        status.setWordWrap(True)
        layout.addWidget(status)
        area = QScrollArea()
        area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QLabel()
        area.setWidget(image)
        layout.addWidget(area, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        save = buttons.addButton(self.ui("Vorlage speichern"), QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(buttons)
        today = date.today()

        def values():
            return header.text(), footer.text(), alignment.currentText(), size.value()

        def placements(page):
            return list(page_labels(page, session.path.name, *values(), today))

        def render_preview():
            try:
                selected = page_selection(indices.text(), len(session.doc))
                page = session.doc[sample.value() - 1]
                labels = placements(page) if page.number in selected else []
                notice = ("Mögliche Überdeckung auf der Vorschauseite. Bitte prüfen." if label_conflicts(page, labels)
                          else "Vorschauseite" if labels else "Diese Seite ist von der Auswahl ausgenommen.")
                with pdf.open() as copy:
                    copy.insert_pdf(session.doc, from_page=page.number, to_page=page.number)
                    insert_labels(copy[0], labels, size.value())
                    rendered = pixmap(copy[0], min(440 / page.rect.width, 480 / page.rect.height))
                image.setPixmap(rendered)
                image.resize(rendered.size())
                status.setText(notice)
            except Exception as exc:
                image.clear()
                status.setText(str(exc))

        def save_template():
            name, ok = QInputDialog.getText(dialog, self.ui("Vorlage speichern"), self.ui("Name"),
                                            text=template.currentText() if template.currentIndex() else "")
            name = name.strip()
            if not ok or not name or name == template.itemText(0):
                return
            if name not in templates:
                template.addItem(name)
            templates[name] = values()
            settings.setValue("document/page-labels", json.dumps(templates, ensure_ascii=False))
            template.setCurrentText(name)

        def load_template(index):
            stored = templates.get(template.itemText(index)) if index > 0 else None
            if isinstance(stored, (list, tuple)) and len(stored) == 4:
                header.setText(str(stored[0]))
                footer.setText(str(stored[1]))
                alignment.setCurrentText(str(stored[2]))
                if isinstance(stored[3], int):
                    size.setValue(stored[3])

        timer = QTimer(dialog, interval=120, singleShot=True)
        timer.timeout.connect(render_preview)
        for field in (header, footer, indices):
            field.textChanged.connect(lambda _: timer.start())
        alignment.currentIndexChanged.connect(lambda _: timer.start())
        size.valueChanged.connect(lambda _: timer.start())
        sample.valueChanged.connect(lambda _: timer.start())
        template.currentIndexChanged.connect(load_template)
        save.clicked.connect(save_template)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        render_preview()
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                selected = page_selection(indices.text(), len(session.doc))
                staged = [(index, placements(session.doc[index])) for index in selected]
                if not any(labels for _, labels in staged):
                    raise ValueError("Bitte eine Kopf- oder Fußzeile eingeben.")
                overlaps = [str(index + 1) for index, labels in staged if label_conflicts(session.doc[index], labels)]
                if overlaps and QMessageBox.question(dialog, self.ui("Mögliche Überdeckung"),
                        "Vorhandener Inhalt liegt im Bereich der Kopf- oder Fußzeile auf Seite "
                        + ", ".join(overlaps) + ". Trotzdem einfügen?") != QMessageBox.StandardButton.Yes:
                    continue
            except (ValueError, RuntimeError) as exc:
                self.error(exc)
                continue
            session.checkpoint("Kopf- und Fußzeilen einfügen")
            try:
                for index, labels in staged:
                    insert_labels(session.doc[index], labels, size.value())
            except Exception as exc:
                session.undo()
                self.error(exc)
                return
            self.changed()
            return

    def review_comments(self):
        session = self.current
        if not session:
            return
        entries = list(comments(session.doc))
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Kommentarübersicht"))
        dialog.resize(650, 540)
        layout = QVBoxLayout(dialog)
        search = QLineEdit()
        search.setPlaceholderText(self.ui("Nach Text, Typ, Autor oder Seite filtern"))
        layout.addWidget(search)
        rows = QListWidget()
        layout.addWidget(rows, 1)
        body = QPlainTextEdit()
        body.setReadOnly(True)
        body.setMaximumHeight(120)
        layout.addWidget(body)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        jump = buttons.addButton(self.ui("Zur Stelle"), QDialogButtonBox.ButtonRole.ActionRole)
        export = buttons.addButton(self.ui("Gefilterte Übersicht speichern"), QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def label(entry):
            index, _, kind, author, text = entry
            return f"Seite {index + 1} · {kind}" + (f" · {author}" if author else "") + (f" · {text}" if text else "")

        def refresh():
            rows.clear()
            for index, entry in enumerate(entries):
                value = label(entry)
                if search.text().casefold() in value.casefold():
                    item = QListWidgetItem(" ".join(value.split())[:160])
                    item.setData(Qt.ItemDataRole.UserRole, index)
                    rows.addItem(item)
            rows.setCurrentRow(0)
            export.setEnabled(rows.count() > 0)

        def display(item):
            jump.setEnabled(item is not None)
            body.setPlainText(label(entries[item.data(Qt.ItemDataRole.UserRole)]) if item is not None else "Keine Kommentare gefunden.")

        def go():
            item = rows.currentItem()
            if item is None:
                return
            page, box, *_ = entries[item.data(Qt.ItemDataRole.UserRole)]
            self.thumbs.setCurrentRow(page)
            self.go_page(page)
            self.scroll.ensureVisible(round(box.x0 * self.scale), round(box.y0 * self.scale), 20, 60)
            dialog.accept()

        def save_summary():
            target, _ = QFileDialog.getSaveFileName(dialog, self.ui("Kommentarübersicht speichern"),
                                                    str(session.path.with_suffix(".txt")), "Textdateien (*.txt)")
            if target:
                path = Path(target if target.lower().endswith(".txt") else target + ".txt")
                lines = [label(entries[rows.item(i).data(Qt.ItemDataRole.UserRole)]) for i in range(rows.count())]
                try:
                    atomic_write(path, ("\n\n".join(lines) + "\n").encode("utf-8"))
                except OSError as exc:
                    self.error(exc)

        search.textChanged.connect(lambda _: refresh())
        rows.currentItemChanged.connect(lambda item, _: display(item))
        rows.itemDoubleClicked.connect(lambda _: go())
        jump.clicked.connect(go)
        export.clicked.connect(save_summary)
        refresh()
        display(rows.currentItem())
        dialog.exec()

    def manage_attachments(self):
        session = self.standards_source()
        if not session:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Anlagen"))
        dialog.resize(600, 440)
        layout = QVBoxLayout(dialog)
        rows = QListWidget()
        layout.addWidget(rows)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        add = buttons.addButton(self.ui("Datei hinzufügen"), QDialogButtonBox.ButtonRole.ActionRole)
        save = buttons.addButton(self.ui("Anlage speichern unter"), QDialogButtonBox.ButtonRole.ActionRole)
        remove = buttons.addButton(self.ui("Anlage entfernen"), QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        entries = []

        def refresh():
            entries[:] = attachments(session.doc)
            rows.clear()
            for _, name, index, _ in entries:
                rows.addItem(f"{name} · " + (f"Seite {index + 1}" if index is not None else "Dokument"))
            rows.setCurrentRow(0)
            save.setEnabled(bool(entries))
            remove.setEnabled(bool(entries))

        def mutate(callback):
            session.checkpoint("Anlage bearbeiten")
            try:
                callback()
            except Exception:
                session.undo()
                raise
            self.changed()
            refresh()

        def add_file():
            path, _ = QFileDialog.getOpenFileName(dialog, self.ui("Datei als Anlage hinzufügen"))
            if path:
                source = Path(path)
                if source.name in session.doc.embfile_names():
                    raise ValueError("Eine Dokumentanlage mit diesem Namen ist bereits vorhanden.")
                if source.stat().st_size > 100 * 1024 * 1024:
                    raise ValueError("Die Anlage darf höchstens 100 MB groß sein.")
                payload = source.read_bytes()
                mutate(lambda: session.doc.embfile_add(source.name, payload, filename=source.name, ufilename=source.name))

        def selected(remove_selected=False):
            row = rows.currentRow()
            if row < 0:
                return
            key, name, index, xref = entries[row]
            page = session.doc[index] if index is not None else None
            annot = page.load_annot(xref) if page is not None else None
            if remove_selected:
                if QMessageBox.question(dialog, self.ui("Anlage entfernen"), self.ui_format('„{0}“ aus der PDF entfernen?', name)
                                        ) == QMessageBox.StandardButton.Yes:
                    mutate(lambda: page.delete_annot(annot) if page is not None else session.doc.embfile_del(key))
                return
            filename = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "Anlage"
            target, _ = QFileDialog.getSaveFileName(dialog, self.ui("Anlage speichern unter"), str(session.path.parent / filename))
            if target:
                path = Path(target)
                if any(path.resolve() == opened.path.resolve() for opened in self.sessions):
                    raise ValueError("Eine geöffnete PDF kann nicht durch die Anlage ersetzt werden.")
                atomic_write(path, annot.get_file() if annot is not None else session.doc.embfile_get(key))

        def safely(callback):
            try:
                callback()
            except Exception as exc:
                self.error(exc)

        add.clicked.connect(lambda: safely(add_file))
        save.clicked.connect(lambda: safely(selected))
        remove.clicked.connect(lambda: safely(lambda: selected(True)))
        refresh()
        dialog.exec()

    def put_link(self, page, rect):
        if rect.width < 3 or rect.height < 3:
            return False
        session = self.current
        value, ok = QInputDialog.getText(self, self.ui("Link einfügen"), self.ui("Ziel: Seitennummer oder https://-Adresse"))
        if not ok:
            return False
        value = value.strip()
        if value.isdecimal() and 1 <= int(value) <= len(session.doc):
            link = {"kind": pdf.LINK_GOTO, "page": int(value) - 1, "to": pdf.Point(0, 0)}
        else:
            url = QUrl(value)
            if not url.isValid() or url.scheme() != "https" or not url.host():
                raise ValueError("Bitte eine gültige Seitennummer oder eine HTTPS-Adresse eingeben.")
            link = {"kind": pdf.LINK_URI, "uri": url.toString()}
        session.checkpoint("Link einfügen")
        try:
            page.insert_link(dict(link, **{"from": rect}))
        except Exception:
            session.undo()
            raise
        return True

    def put_stamp(self, page, point):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        from document_tools import stamp_choices, draw_stamp
        dynamic = stamp_choices(self.ui, self.ui_language)
        entries = settings.value("stamp_presets", ["GEPRÜFT", "EINGEGANGEN"], list)
        value, ok = QInputDialog.getItem(self, self.ui("Stempel"), self.ui("Stempel wählen oder eigenen Text eingeben"),
                                         dynamic + [str(entry) for entry in entries], editable=True)
        value = value.strip()
        if not ok or not value:
            return False
        if value in dynamic or value.encode("cp1252", "ignore").decode("cp1252") != value:
            self.current.checkpoint("Stempel einfügen")
            try:
                draw_stamp(page, point, value, self.ui_language in ("he", "ar"))
            except Exception:
                self.current.undo()
                raise
            return True
        value.encode("cp1252")
        width = pdf.get_text_length(value, fontname="hebo", fontsize=12) + 16
        rectangle = pdf.Rect(point.x, point.y, point.x + width, point.y + 25)
        if not (page.rect * page.derotation_matrix).contains(rectangle):
            raise ValueError("Der Stempel passt an dieser Stelle nicht vollständig auf die Seite.")
        session = self.current
        session.checkpoint("Stempel einfügen")
        try:
            shape = page.new_shape()
            shape.draw_rect(rectangle)
            shape.finish(color=(0.68, 0.08, 0.13), width=1.5)
            shape.insert_text(point + (8, 17), value, fontsize=12, fontname="hebo", color=(0.68, 0.08, 0.13))
            shape.commit()
        except Exception:
            session.undo()
            raise
        if value not in entries:
            settings.setValue("stamp_presets", [value, *entries][:20])
        return True


    def review_candidates(self, title, doc, candidates, description, options=()):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(860, 700)
        layout = QVBoxLayout(dialog)
        explanation = QLabel(description)
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        split = QSplitter()
        rows = QListWidget()
        split.addWidget(rows)
        area = QScrollArea()
        area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QLabel()
        area.setWidget(image)
        split.addWidget(area)
        split.setStretchFactor(1, 2)
        layout.addWidget(split, 1)
        for index, rect, label in candidates:
            item = QListWidgetItem(f"{self.ui('PDF-Seite')} {index + 1} · {label}")
            item.setCheckState(Qt.CheckState.Unchecked)
            rows.addItem(item)
        checkboxes = []
        for label in options:
            checkbox = QCheckBox(label)
            layout.addWidget(checkbox)
            checkboxes.append(checkbox)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("Auswahl übernehmen"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        select_all = buttons.addButton(self.ui("Alle markieren"), QDialogButtonBox.ButtonRole.ActionRole)
        def mark_all():
            for row in range(rows.count()):
                rows.item(row).setCheckState(Qt.CheckState.Checked)
        select_all.clicked.connect(mark_all)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def preview(row):
            if row < 0:
                return
            index, rect, _ = candidates[row]
            page = doc[index]
            scale = 460 / max(page.rect.width, page.rect.height)
            drawing = pixmap(page, scale)
            box = rect * page.rotation_matrix
            painter = QPainter(drawing)
            painter.fillRect(QRect(round(box.x0 * scale), round(box.y0 * scale), max(2, round(box.width * scale)),
                                   max(2, round(box.height * scale))), QColor(255, 135, 20, 150))
            painter.end()
            image.setPixmap(drawing)
            image.resize(drawing.size())

        rows.currentRowChanged.connect(preview)
        rows.setCurrentRow(0)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return ([candidate for i, candidate in enumerate(candidates)
                 if rows.item(i).checkState() == Qt.CheckState.Checked],
                [option.isChecked() for option in checkboxes])

    def archive_check(self):
        folder = QFileDialog.getExistingDirectory(self, self.ui("PDF-Archiv auswählen"))
        if not folder:
            return
        choice = QMessageBox.question(self, self.ui("Archiv-Check"), self.ui("Unterordner mitprüfen?"),
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No |
                                      QMessageBox.StandardButton.Cancel)
        if choice == QMessageBox.StandardButton.Cancel:
            return
        paths = list(pdf_files(Path(folder), choice == QMessageBox.StandardButton.Yes))
        if not paths:
            QMessageBox.information(self, self.ui("Archiv-Check"), self.ui("Keine PDFs gefunden."))
            return
        tools = self.standard_tools()
        results = self.inspect_pdfs(paths, "Archiv wird geprüft …", lambda path: audit_pdf(path, tools))
        if not results:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Archiv-Check"))
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(self.ui_format('{0} von {1} PDFs geprüft. Doppelklick öffnet die Datei, bei fehlendem Suchtext an der ersten betroffenen Seite.', len(results), len(paths))))
        table = QTableWidget(len(results), 5)
        table.setHorizontalHeaderLabels([self.ui("Datei"), self.ui("Öffnen"), self.ui("PDF/A-Profil"), self.ui("Normprüfung"), self.ui("Seiten ohne Suchtext")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setStretchLastSection(True)
        for row, (path, result) in enumerate(results):
            values = (str(path.relative_to(folder)), result.opening, result.profile.upper(),
                      result.archive, ", ".join(map(str, result.missing_text)))
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(result.details if column in (1, 3) and result.details else value)
                table.setItem(row, column, item)

        def open_result(row, _column):
            path, result = results[row]
            if result.readable:
                dialog.accept()
                index = result.missing_text[0] - 1 if result.missing_text else 0
                for tab, session in enumerate(self.sessions):
                    if session.path.resolve() == path.resolve():
                        self.tabs.setCurrentIndex(tab)
                        self.go_page(index)
                        return
                self.open_path(path, page=index)

        filters = QComboBox()
        filters.addItems(["Alle Dateien", "Nur Auffälligkeiten", "Seiten ohne Suchtext"])
        layout.addWidget(filters)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

        def filter_results(index):
            for row, (_, result) in enumerate(results):
                issue = result.opening != "Lesbar" or result.archive != "Bestanden" or result.missing_text
                table.setRowHidden(row, bool((index == 1 and not issue) or (index == 2 and not result.missing_text)))
            table.clearSelection()

        def report():
            name, _ = QFileDialog.getSaveFileName(dialog, self.ui("Archivbericht speichern"), "Archivbericht.xlsx", "Excel (*.xlsx)")
            if not name:
                return
            rows = [(str(path.resolve()), self.ui(result.opening), result.profile.upper(), self.ui(result.archive),
                     ", ".join(map(str, result.missing_text)), self.ui(result.details))
                    for row, (path, result) in enumerate(results) if not table.isRowHidden(row)]
            self.save_workbook(name, lambda target: export_linked_sheet(
                rows, target, "Archiv-Check", self.ui_columns(("Datei", "Öffnen", "PDF/A-Profil", "Normprüfung",
                                                               "Seiten ohne Suchtext", "Details")),
                (65, 24, 18, 25, 28, 85), 1))

        def repair():
            selected = {results[index.row()][0]: results[index.row()][1] for index in table.selectionModel().selectedRows()
                        if not table.isRowHidden(index.row()) and results[index.row()][1].missing_text}
            if not selected:
                QMessageBox.information(dialog, self.ui("Suchtext ergänzen"), self.ui("Bitte Dateien mit Seiten ohne Suchtext auswählen."))
                return
            if not tools:
                QMessageBox.information(dialog, self.ui("Suchtext ergänzen"), self.ui("Für geprüfte Kopien wird veraPDF benötigt."))
                return
            destination = QFileDialog.getExistingDirectory(dialog, self.ui("Zielordner für geprüfte Archivkopien"))
            if not destination:
                return
            plan = self.batch_preview(list(selected), Path(destination), (), selected)
            if not plan:
                return
            targets = dict(plan)
            done = self.inspect_pdfs(targets, "Archivkopien werden erstellt …",
                                     lambda source: self.repair_archive_copy(source, targets[source], tools))
            result = QMessageBox(dialog)
            result.setWindowTitle(self.ui("Archivkopien"))
            result.setText(self.ui_format('{0} von {1} geprüften Kopien gespeichert.', sum((saved for _, (saved, _) in done)), len(plan)))
            result.setDetailedText("\n".join(f"{path.name}: {message}" for path, (_, message) in done))
            result.exec()

        filters.currentIndexChanged.connect(filter_results)

        table.cellDoubleClicked.connect(open_result)
        layout.addWidget(table)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        actions.addButton(self.ui("Sichtbare Ergebnisse als Excel"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(report)
        actions.addButton(self.ui("Auswahl: Suchtext ergänzen"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(repair)
        actions.rejected.connect(dialog.reject)
        layout.addWidget(actions)
        dialog.resize(1000, 520)
        dialog.exec()

    def save_workbook(self, name, export):
        try:
            target = Path(name)
            if target.suffix.lower() != ".xlsx":
                raise ValueError("Bitte eine Datei mit der Endung .xlsx wählen.")
            with tempfile.TemporaryDirectory(dir=target.parent) as temp:
                candidate = Path(temp) / target.name
                export(candidate)
                os.replace(candidate, target)
            self.statusBar().showMessage(self.ui_format('Excel-Liste gespeichert: {0}', target.name), 7500)
            return True
        except Exception as exc:
            self.error(exc)
            return False

    def repair_archive_copy(self, path, target, tools):
        try:
            with pdf.open(path) as source, tempfile.TemporaryDirectory(dir=target.parent) as temp:
                if source.needs_pass or source.get_sigflags() > 0:
                    raise ValueError("Passwortgeschützte oder digital signierte PDF.")
                candidate = Path(temp) / "Archiv.pdf"
                summary = self.build_archive(source, candidate, True, tools)
                if not summary:
                    return False, "Abgebrochen."
                candidate.rename(target)
            return True, summary
        except Exception as exc:
            return False, str(exc)


    def inspect_pdfs(self, paths, title, inspect, parent=None):
        progress = QProgressDialog(title, self.ui("Abbrechen"), 0, len(paths), parent or self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        results = []
        try:
            for index, path in enumerate(paths):
                progress.setLabelText(f"{title}\n{path.name}")
                progress.setValue(index)
                QApplication.processEvents()
                if progress.wasCanceled():
                    break
                results.append((path, inspect(path)))
        finally:
            progress.close()
        return results

    def check_sequence(self):
        from document_review import check_sequence
        if not self.current:
            return
        session = self.current
        title = self.ui("Vollständigkeit und Fristen")
        progress = QProgressDialog(title, self.ui("Abbrechen"), 0, len(session.doc), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(350)
        def advance(index):
            progress.setValue(index)
            return not progress.wasCanceled() and self.current is session
        try:
            report = check_sequence(session.doc, advance)
        except Exception as exc:
            self.error(str(exc))
            return
        finally:
            progress.close()
            progress.deleteLater()
        if report is None:
            return
        if self.current is not session:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        results = QListWidget()
        results.setAccessibleName(title)
        results.setWordWrap(True)
        pages = []
        for items, label, empty in (
            (report[0], "Mögliche Seitenlücke", "Keine eindeutige Seitenlücke erkannt"),
            (report[1], "Mögliche Frist", "Keine Frist im Text erkannt"),
        ):
            if not items:
                layout.addWidget(QLabel(self.ui(empty)))
            for index, excerpt in items:
                results.addItem(f"{self.ui(label)} · {excerpt}  →  {self.ui('Seite')} {index+1}")
                pages.append(index)
        if pages:
            layout.addWidget(results)
            results.setCurrentRow(0)
            results.itemActivated.connect(lambda *_: dialog.accept())
            jump = QPushButton(self.ui("Seite") + " →")
            jump.clicked.connect(dialog.accept)
            layout.addWidget(jump)
            dialog.resize(600, 360)
        close = QPushButton(self.ui("Schließen"))
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        try:
            if dialog.exec() and self.current is session and results.currentRow() >= 0:
                self.go_page(pages[results.currentRow()])
        finally:
            dialog.deleteLater()

    def check_duplicate_pages(self):
        from filing import duplicate_pages
        if not self.current:
            return
        session = self.current
        title = self.ui("Mögliche doppelte Seiten")
        progress = QProgressDialog(title, self.ui("Abbrechen"), 0, len(session.doc), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(350)
        def advance(index):
            progress.setValue(index)
            return not progress.wasCanceled() and self.current is session
        try:
            pairs = duplicate_pages(session.doc, advance)
        except Exception as exc:
            self.error(str(exc))
            return
        finally:
            progress.close()
            progress.deleteLater()
        if pairs is None:
            return
        if not pairs:
            QMessageBox.information(self, title, self.ui("Keine doppelten Seiten gefunden."))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        results = QListWidget()
        results.setAccessibleName(title)
        for first, second in pairs:
            results.addItem(f"{self.ui('Seite')} {first + 1}  ↔  {self.ui('Seite')} {second + 1}")
        results.setCurrentRow(0)
        layout.addWidget(results)
        row = QHBoxLayout()
        layout.addLayout(row)
        def update_labels(index):
            for button, page in zip(buttons, pairs[index]):
                button.setText(f"{self.ui('Seite')} {page + 1}")
        buttons = [QPushButton(), QPushButton()]
        for side, button in enumerate(buttons):
            row.addWidget(button)
            button.clicked.connect(lambda checked=False, i=side: dialog.done(i + 1))
        results.currentRowChanged.connect(update_labels)
        update_labels(0)
        close = QPushButton(self.ui("Schließen"))
        row.addWidget(close)
        close.clicked.connect(dialog.reject)
        try:
            choice = dialog.exec()
            if choice in (1, 2) and self.current is session:
                self.go_page(pairs[results.currentRow()][choice - 1])
        finally:
            dialog.deleteLater()

    def duplicate_check(self, paths=None):
        if paths is None:
            folder = QFileDialog.getExistingDirectory(self, self.ui("Ordner für Dublettenprüfung auswählen"))
            if not folder:
                return
            choice = QMessageBox.question(self, self.ui("Dubletten prüfen"), self.ui("Unterordner einbeziehen?"),
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No |
                                          QMessageBox.StandardButton.Cancel)
            if choice == QMessageBox.StandardButton.Cancel:
                return
            paths = list(pdf_files(Path(folder), choice == QMessageBox.StandardButton.Yes, (".pdf", ".xml")))
        if not paths:
            QMessageBox.information(self, self.ui("Dubletten prüfen"), self.ui("Keine PDF- oder XML-Dateien gefunden."))
            return
        cache = {}
        checked = self.inspect_pdfs(paths, "Dateien werden verglichen …", lambda path: inspect_duplicate(
            path, Path(__file__).with_name("tessdata"), cache))
        if not checked:
            return
        sources = [source for _, source in checked]
        exact, possible = duplicate_groups(sources)
        status = (f"{len(sources)} von {len(paths)} Dateien geprüft · Dateiidentische Gruppen: {len(exact)} · "
                  f"Mögliche Doppelbelege: {len(possible)}")
        unavailable = sum(invoice_match_key(source.fields) is None for source in sources)
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Dubletten prüfen"))
        layout = QVBoxLayout(dialog)
        status_label = QLabel(status)
        status_label.setWordWrap(True)
        layout.addWidget(status_label)
        info = QLabel(self.ui_format('Dateien ohne vergleichbare Rechnungsdaten: {0}. Mögliche Doppelbelege stimmen bei Nummer, Datum, Betrag und Währung überein.', unavailable))
        info.setWordWrap(True)
        layout.addWidget(info)
        groups = [*exact, *possible]
        choice = QComboBox()
        choice.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for index, group in enumerate(groups):
            if index < len(exact):
                label = f"Dateiidentisch · {group[0].path.name}"
            else:
                fields = group[0].fields
                label = "Möglicher Doppelbeleg · " + " · ".join(field.value for field in fields)
            choice.addItem(f"{label} ({len(group)} Dateien)")
        if groups:
            layout.addWidget(choice)
            split = QSplitter()
            sides = [self.duplicate_pane(split) for _ in range(2)]
            split.setSizes([500, 500])
            layout.addWidget(split, 1)

            def select_group(index):
                for side, populate in enumerate(sides):
                    populate(groups[index], side)

            choice.currentIndexChanged.connect(select_group)
            select_group(0)
        else:
            layout.addWidget(QLabel(self.ui("In den geprüften Dateien wurden keine Dubletten gefunden.")))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(1040, 660 if groups else 190)
        dialog.exec()

    def duplicate_pane(self, split):
        pane = QWidget()
        split.addWidget(pane)
        layout = QVBoxLayout(pane)
        files = QComboBox()
        files.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(files)
        summary = QLabel()
        summary.setTextFormat(Qt.TextFormat.PlainText)
        summary.setWordWrap(True)
        layout.addWidget(summary)
        pages = QSpinBox()
        pages.setPrefix("Seite ")
        layout.addWidget(pages)
        area = QScrollArea()
        area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QLabel()
        image.setTextFormat(Qt.TextFormat.PlainText)
        area.setWidget(image)
        layout.addWidget(area, 1)
        sources = []

        def render(value):
            index = files.currentIndex()
            if index < 0:
                return
            source = sources[index]
            if source.path.suffix.lower() == ".xml":
                labels = ("Rechnungsnummer", "Rechnungsdatum", "Betrag")
                values = [f"{label}  {field.value}" for label, field in zip(labels, source.fields) if field]
                image.setText("\n".join([source.origin, *values]) if values else source.problem or "XML-Datei")
                image.adjustSize()
                return
            try:
                with pdf.open(source.path) as doc:
                    page = doc[value - 1]
                    drawing = pixmap(page, 480 / max(page.rect.width, page.rect.height))
                image.setPixmap(drawing)
                image.resize(drawing.size())
            except Exception:
                image.setText(self.ui("Keine Seitenvorschau verfügbar."))
                image.adjustSize()

        def select(index):
            if index < 0:
                return
            source = sources[index]
            fields = [field.value for field in source.fields if field]
            summary.setText(" · ".join(fields) or "Rechnungsdaten nicht verfügbar.")
            summary.setToolTip(str(source.path) + ("\n" + source.problem if source.problem else ""))
            count = 0
            if source.path.suffix.lower() == ".pdf":
                try:
                    with pdf.open(source.path) as doc:
                        if doc.is_pdf and not doc.needs_pass:
                            count = len(doc)
                except Exception:
                    pass
            first = next((field.page + 1 for field in source.fields if field and field.page is not None), 1)
            pages.blockSignals(True)
            pages.setRange(1, max(1, count))
            pages.setValue(first)
            pages.blockSignals(False)
            pages.setVisible(count > 0)
            render(pages.value())

        def populate(group, index):
            sources[:] = group
            files.blockSignals(True)
            files.clear()
            for source in group:
                files.addItem(f"{source.path.name} · {source.path.parent.name}")
            files.setCurrentIndex(index)
            files.blockSignals(False)
            select(index)

        files.currentIndexChanged.connect(select)
        pages.valueChanged.connect(render)
        return populate


    def invoice_java(self, parent):
        settings = self.favorite_settings
        tools = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PDF Werkbank" / "Prüfwerkzeuge"
        java = Path(settings.value("einvoice/java", "", str) or settings.value("standards/java", "", str)
                    or tools / "Java/bin/java.exe")
        if not java.is_file():
            selected, _ = QFileDialog.getOpenFileName(parent, self.ui("Java 11 oder neuer auswählen"), "", "Java (java.exe)")
            if not selected:
                return None
            java = Path(selected)
            settings.setValue("einvoice/java", selected)
        return java, tools / KOSIT_FOLDER

    def check_invoice_batch(self, records, parent):
        electronic = any(record.source.path.suffix.lower() == ".xml" or record.embedded or record.source.origin
                         for record in records)
        setup = self.invoice_java(parent) if electronic else None
        if electronic and setup is None:
            return []
        stop = Event()
        results = []
        progress = QProgressDialog(self.ui("Ausgewählte Belege werden lokal geprüft …"), self.ui("Nach aktueller Datei abbrechen"),
                                   0, len(records), parent)
        progress.setWindowTitle(self.ui("Sammelprüfung"))
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoReset(False)
        progress.setAutoClose(False)
        progress.canceled.connect(stop.set)
        loop = QEventLoop(progress)
        timer = QTimer(progress)

        def check():
            installed = None
            if setup:
                java, directory = setup
                jar, rules = ensure_validator(directory)
                installed = java, jar, rules
            tessdata = Path(__file__).with_name("tessdata")
            for record in records:
                if stop.is_set():
                    break
                path = record.source.path
                try:
                    checked = read_watched_invoice(path, record.signature, tessdata, installed)
                    if not checked or checked.source.digest != record.source.digest or file_signature(path) != record.signature:
                        raise ValueError("Beleg hat sich geändert und muss erneut eingelesen werden.")
                    results.append((record, checked, ""))
                except Exception as exc:
                    results.append((record, None, str(exc)))

        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(check)

                def refresh():
                    if not stop.is_set():
                        progress.setValue(len(results))
                    if future.done():
                        loop.quit()

                timer.timeout.connect(refresh)
                progress.show()
                timer.start(75)
                loop.exec()
                future.result()
        except Exception as exc:
            self.error(exc)
        finally:
            timer.stop()
            progress.close()
        return results

    def invoice_batch_dialog(self, records, duplicates, parent, destination=None, blocked=None, errors=None):
        dialog = QDialog(parent)
        dialog.setWindowTitle("Archivfreigabe für Auswahl" if destination else "Ergebnis der Sammelprüfung")
        layout = QVBoxLayout(dialog)
        heading = QLabel()
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        heading.setText(f"Zielordner: {destination}\nBelege mit Auffälligkeiten sind zunächst abgewählt. "
                        "Setze bei Bedarf ein Häkchen für die bewusste Freigabe."
                        if destination else "Doppelklick auf einen Beleg öffnet den KoSIT-Prüfbericht, sofern vorhanden.")
        layout.addWidget(heading)
        columns = ["Datei", "Prüfergebnis", "Hinweise"]
        if destination:
            columns.insert(0, "Freigeben")
        table = QTableWidget(len(records), len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setStretchLastSection(True)
        table.setColumnWidth(1 if destination else 0, 240)
        table.setColumnWidth(2 if destination else 1, 195)
        for row, record in enumerate(records):
            path = record.source.path
            duplicate = path in duplicates
            status, notices = invoice_archive_state(record, duplicate)
            issue = (errors or {}).get(path)
            if issue:
                status = "Prüfung fehlgeschlagen"
                notices.insert(0, issue)
            block = (blocked or {}).get(path)
            if block:
                notices.insert(0, block)
            offset = int(bool(destination))
            for column, value in enumerate((path.name, status, " · ".join(notices)), offset):
                item = QTableWidgetItem(value)
                item.setToolTip(str(path) if column == offset else value)
                table.setItem(row, column, item)
            if destination:
                box = QTableWidgetItem()
                box.setCheckState(Qt.CheckState.Unchecked if notices else Qt.CheckState.Checked)
                if block:
                    box.setFlags(box.flags() & ~(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled))
                table.setItem(row, 0, box)
        table.cellDoubleClicked.connect(lambda row, _: self.show_invoice_validation(
            records[row].source.path, records[row].embedded, records[row].validation, dialog)
            if records[row].validation else None)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel if destination else QDialogButtonBox.StandardButton.Close)
        if destination:
            approve = buttons.addButton(self.ui("Markierte Belege freigeben"), QDialogButtonBox.ButtonRole.AcceptRole)

            def update_button():
                approve.setEnabled(any(table.item(row, 0).checkState() == Qt.CheckState.Checked
                                       for row in range(table.rowCount())))

            table.itemChanged.connect(update_button)
            update_button()
            buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(920, 485)
        if dialog.exec() != QDialog.DialogCode.Accepted or not destination:
            return []
        return [record for row, record in enumerate(records)
                if not (blocked or {}).get(record.source.path) and table.item(row, 0).checkState() == Qt.CheckState.Checked]


    def check_einvoice(self, path, parent):
        try:
            data, embedded = invoice_xml(path)
            if data is None:
                QMessageBox.information(parent, self.ui("E-Rechnung prüfen"),
                                        self.ui("Diese PDF enthält keine erkannte Rechnungs-XML. Für Bildscans stehen die OCR-Vorschläge bereit."))
                return
        except Exception as exc:
            self.error(exc)
            return
        setup = self.invoice_java(parent)
        if setup is None:
            return
        java, tools = setup

        def check():
            try:
                xml_root(data)
            except ElementTree.ParseError:
                return validate_invoice_xml(data, java, None, None)
            jar, rules = ensure_validator(tools)
            return validate_invoice_xml(data, java, jar, rules)

        progress = QProgressDialog(self.ui("Rechnungs-XML wird lokal geprüft. Beim ersten Start werden die KoSIT-Prüfregeln geladen."),
                                   "", 0, 0, parent)
        progress.setWindowTitle(self.ui("E-Rechnung prüfen"))
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setCancelButton(None)
        progress.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        progress.setMinimumDuration(0)
        loop = QEventLoop(progress)
        timer = QTimer(progress)
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(check)
                timer.timeout.connect(lambda: loop.quit() if future.done() else None)
                progress.show()
                timer.start(75)
                loop.exec()
                validation = future.result()
        except Exception as exc:
            self.error(exc)
            return
        finally:
            timer.stop()
            progress.close()
        self.show_invoice_validation(path, embedded, validation, parent)
        return validation, embedded

    def show_invoice_validation(self, path, embedded, validation, parent):
        dialog = QDialog(parent)
        dialog.setWindowTitle(self.ui("E-Rechnung prüfen"))
        layout = QVBoxLayout(dialog)
        statuses = {"passed": "Prüfung bestanden", "rejected": "Fehler gefunden",
                    "unsupported": "Rechnungsprofil wird vom Regelpaket nicht unterstützt"}
        summary = QLabel()
        summary.setTextFormat(Qt.TextFormat.PlainText)
        summary.setWordWrap(True)
        summary.setText(f"{path.name}\n{statuses[validation.status]}\n"
                        f"{validation.scenario or 'Ohne bestätigtes Prüfszenario'} · {RULES_VERSION}")
        layout.addWidget(summary)
        if embedded:
            note = QLabel(self.ui("Geprüft wurde die eingebettete XML. Der PDF-Aufbau und die Übereinstimmung mit der Sichtfassung "
                          "sind gesondert zu prüfen."))
            note.setWordWrap(True)
            layout.addWidget(note)
        table = QTableWidget(len(validation.issues), 5)
        table.setHorizontalHeaderLabels([self.ui("Stufe"), self.ui("Feld"), self.ui("Regel"), self.ui("Fundstelle"), self.ui("Meldung")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setStretchLastSection(True)
        table.setColumnWidth(1, 250)
        table.setColumnWidth(3, 225)
        levels = {"error": "Fehler", "fatal": "Fehler", "warning": "Warnung", "information": "Hinweis"}
        for row, issue in enumerate(validation.issues):
            for column, value in enumerate((levels.get(issue.level, issue.level), issue.field, issue.rule,
                                            issue.location, issue.message)):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                table.setItem(row, column, item)
        if validation.issues:
            layout.addWidget(table, 2)
            details = QPlainTextEdit()
            details.setReadOnly(True)
            layout.addWidget(details, 1)

            def selected(row, *_):
                if row >= 0:
                    issue = validation.issues[row]
                    details.setPlainText("\n".join(value for value in (issue.field, issue.rule, issue.location,
                                                                       issue.message) if value))

            table.currentCellChanged.connect(selected)
            table.setCurrentCell(0, 0)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(1100, 610 if validation.issues else 220)
        dialog.exec()


    def invoice_folder(self, show=True, selected_path=None):
        previous = getattr(self, "_invoice_folder_window", None)
        if previous is not None:
            if show:
                previous.show()
                previous.raise_()
                previous.activateWindow()
                if selected_path is not None:
                    previous.focus_invoice(selected_path)
            return
        settings = self.favorite_settings
        class InvoiceFolderDialog(QDialog):
            def reject(self):
                self.hide()

            def closeEvent(self, event):
                self.hide()
                event.ignore()

        dialog = InvoiceFolderDialog(self)
        self._invoice_folder_window = dialog
        dialog.setWindowTitle(self.ui("Überwachter Rechnungsordner"))
        layout = QVBoxLayout(dialog)
        location = QLabel()
        location.setTextFormat(Qt.TextFormat.PlainText)
        location.setWordWrap(True)
        layout.addWidget(location)
        status = QLabel(self.ui("Die Werkbank überwacht den gewählten Ordner auch bei geschlossenem Rechnungsfenster."))
        layout.addWidget(status)
        layout.addWidget(QLabel(self.ui("Mit Strg oder Umschalt mehrere Belege auswählen.")))
        filter = QComboBox()
        filter.addItems(["Alle", "Neu", "Fehler", "Dubletten", "Archiviert", "Wiedervorlage fällig", "Alle Wiedervorlagen"])
        layout.addWidget(filter)
        table = QTableWidget(0, 7)
        table.setHorizontalHeaderLabels([self.ui("Datei"), self.ui("Rechnungsnummer"), self.ui("E-Rechnungsprüfung"), self.ui("Dubletten"),
                                         self.ui("Archiv"), self.ui("Notiz"), self.ui("Wiedervorlage")])
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setStretchLastSection(True)
        table.setColumnWidth(1, 145)
        table.setColumnWidth(2, 195)
        table.setColumnWidth(3, 165)
        layout.addWidget(table)
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        controls.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        choose = controls.addButton(self.ui("Ordner wählen"), QDialogButtonBox.ButtonRole.ActionRole)
        review = controls.addButton(self.ui("Beleg ansehen"), QDialogButtonBox.ButtonRole.ActionRole)
        validate = controls.addButton(self.ui("Prüfdetails"), QDialogButtonBox.ButtonRole.ActionRole)
        batch = controls.addButton(self.ui("Auswahl prüfen"), QDialogButtonBox.ButtonRole.ActionRole)
        note = controls.addButton(self.ui("Notiz"), QDialogButtonBox.ButtonRole.ActionRole)
        reminder = controls.addButton(self.ui("Wiedervorlage"), QDialogButtonBox.ButtonRole.ActionRole)
        reviewed = controls.addButton(self.ui("Prüfstatus ändern"), QDialogButtonBox.ButtonRole.ActionRole)
        archive = controls.addButton(self.ui("Für Archiv freigeben"), QDialogButtonBox.ButtonRole.ActionRole)
        controls.rejected.connect(dialog.reject)
        layout.addWidget(controls)

        saved_folder = settings.value("invoice-watch/folder", "", str)
        settler = IntakeSettler(saved_folder) if saved_folder else None
        records, retry, seen = {}, {}, {}
        future = None
        last_day = date.today()
        timer = QTimer(dialog)
        executor = ThreadPoolExecutor(max_workers=1)
        tools = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PDF Werkbank" / "Prüfwerkzeuge"
        statuses = {"passed": "Bestanden", "rejected": "Fehler gefunden", "unsupported": "Profil nicht unterstützt"}

        def selected():
            item = table.item(table.currentRow(), 0)
            return records.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

        def selected_records():
            paths = (table.item(index.row(), 0).data(Qt.ItemDataRole.UserRole)
                     for index in sorted(table.selectionModel().selectedRows(), key=lambda index: index.row())
                     if table.item(index.row(), 0) is not None)
            return [records[path] for path in paths if path in records]

        def duplicate_paths():
            exact, possible = duplicate_groups([record.source for record in records.values()])
            return ({source.path for group in exact for source in group},
                    {source.path for group in possible for source in group})

        def archived_path(record):
            source = record.source
            for key in (archive_setting_key(source.path), "invoice-watch/archived-digest/" + source.digest):
                digest, _, target = settings.value(key, "", str).partition("|")
                if digest == source.digest and target and Path(target).is_file():
                    return target
            return ""

        def update_actions():
            count = len(selected_records())
            for button in (review, validate, note, reviewed, reminder):
                button.setEnabled(count == 1)
            batch.setEnabled(count > 0)
            archive.setEnabled(count > 0)

        def update_badge():
            unread = 0
            for record in records.values():
                source = record.source
                key = archive_setting_key(source.path).replace("/archived/", "/seen/")
                if key not in seen:
                    seen[key] = settings.value(key, "", str)
                if dialog.isVisible():
                    if seen[key] != source.digest:
                        settings.setValue(key, source.digest)
                        seen[key] = source.digest
                elif seen[key] != source.digest:
                    unread += 1
            today = date.today()
            due = sum(day is not None and day <= today for day, _ in
                      (get_reminder(digest) for digest in {record.source.digest for record in records.values()}))
            counts = [label for count, label in ((unread, f"{unread} neu"), (due, f"{due} fällig")) if count]
            badge.setText("Rechnungen: " + " · ".join(counts) if counts else "Rechnungen")
            badge.setVisible(settler is not None)

        badge = self.invoice_badge

        def get_reminder(digest):
            stored = settings.value("invoice-watch/reminder/" + digest, "", str)
            try:
                if stored:
                    return reminder_date(stored)
            except ValueError:
                pass
            return None, ""

        def due_entries():
            today = date.today()
            due = []
            for path, record in records.items():
                day, memo = get_reminder(record.source.digest)
                if day is not None and day <= today:
                    due.append((day, path, memo))
            return sorted(due)

        def focus_invoice(path):
            filter.setCurrentText("Wiedervorlage fällig")
            for row in range(table.rowCount()):
                if table.item(row, 0).data(Qt.ItemDataRole.UserRole) == path:
                    table.setCurrentCell(row, 0)
                    table.selectRow(row)
                    return
            status.setText(self.ui("Der Beleg ist nicht mehr in den fälligen Wiedervorlagen."))

        dialog.due_entries = due_entries
        dialog.focus_invoice = focus_invoice

        def refresh():
            update_badge()
            current = selected()
            selection = {record.source.path for record in selected_records()}
            exact, possible = duplicate_paths()
            ordered = []
            visible = []
            today = date.today()
            for path in sorted(records, key=lambda path: path.name.casefold()):
                record = records[path]
                source = record.source
                destination = archived_path(record)
                archived = bool(destination)
                checked = settings.value("invoice-watch/reviewed/" + source.digest, False, bool)
                problem = (record.validation and record.validation.status != "passed") or source.problem or (
                    record.check_problem and record.check_problem != "E-Rechnung noch nicht geprüft")
                day, reminder_note = get_reminder(source.digest)
                flags = (True, not archived and not checked, problem, path in exact or path in possible, archived,
                         day is not None and day <= today, day is not None)
                if flags[filter.currentIndex()]:
                    ordered.append(path)
                    visible.append((archived, checked, destination, day, reminder_note))
            table.blockSignals(True)
            table.setRowCount(len(ordered))
            for row, path in enumerate(ordered):
                record = records[path]
                source = record.source
                check = (statuses[record.validation.status] if record.validation else
                         record.check_problem or source.problem or "–")
                marks = [label for group, label in ((exact, "Dateiidentisch"), (possible, "Möglicher Doppelbeleg"))
                         if path in group]
                archived, checked, destination, day, reminder_note = visible[row]
                note_text = settings.value("invoice-watch/note/" + source.digest, "", str)
                schedule = day.strftime("%d.%m.%Y") if day else ""
                if day and day <= today:
                    schedule += " · Überfällig" if day < today else " · Heute fällig"
                if reminder_note:
                    schedule += " · " + reminder_note
                values = (path.name, source.fields[0].value if source.fields[0] else "", check,
                          " · ".join(marks), "Freigegeben und kopiert" if archived else "Gesehen" if checked else "Offen",
                          note_text, schedule)
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setToolTip(str(path) if column == 0 else destination if column == 4 and archived else value)
                    if column == 0:
                        item.setData(Qt.ItemDataRole.UserRole, path)
                    table.setItem(row, column, item)
            table.clearSelection()
            if ordered:
                old = current.source.path if current else None
                chosen = [row for row, path in enumerate(ordered) if path in selection] or [0]
                active = ordered.index(old) if old in ordered and ordered.index(old) in chosen else chosen[0]
                flags = QItemSelectionModel.SelectionFlag
                table.selectionModel().setCurrentIndex(table.model().index(active, 0), flags.NoUpdate)
                for row in chosen:
                    table.selectionModel().select(table.model().index(row, 0), flags.Select | flags.Rows)
            table.blockSignals(False)
            update_actions()
        def change_folder():
            nonlocal settler
            folder = QFileDialog.getExistingDirectory(dialog, self.ui("Rechnungsordner auswählen"),
                                                       str(settler.folder) if settler else "")
            if folder:
                folder = Path(folder).resolve()
                settings.setValue("invoice-watch/folder", str(folder))
                settler = IntakeSettler(folder)
                records.clear()
                retry.clear()
                refresh()
                tick()

        def tick():
            nonlocal future, last_day
            if settler is None:
                location.setText(self.ui("Bitte einen Rechnungsordner wählen."))
                return
            location.setText(str(settler.folder))
            if not settler.folder.is_dir():
                if records:
                    records.clear()
                    refresh()
                settler.observed.clear()
                status.setText(self.ui("Der Rechnungsordner ist derzeit nicht erreichbar."))
                return
            now = time.monotonic()
            stable = settler.poll(now)
            today = date.today()
            changed = today != last_day
            last_day = today
            for path in list(records):
                if stable.get(path) != records[path].signature:
                    del records[path]
                    changed = True
            for path in list(retry):
                if path not in stable:
                    del retry[path]
            if future and future[2].done():
                path, signature, job = future
                future = None
                if stable.get(path) == signature:
                    try:
                        record = job.result()
                    except OSError:
                        retry[path] = now + 2
                    else:
                        if record is not None:
                            records[path] = record
                            changed = True
            if future is None:
                path = next((path for path in stable if path not in records and retry.get(path, 0) <= now), None)
                if path is not None:
                    java = Path(settings.value("einvoice/java", "", str) or settings.value("standards/java", "", str)
                                or tools / "Java/bin/java.exe")
                    directory = tools / KOSIT_FOLDER
                    jar, rules = directory / "validator.jar", directory / "rules"
                    installed = (java, jar, rules) if java.is_file() and jar.is_file() and (rules / "scenarios.xml").is_file() else None
                    job = executor.submit(read_watched_invoice, path, stable[path], Path(__file__).with_name("tessdata"), installed)
                    future = path, stable[path], job
            if changed:
                refresh()
            update_badge()
            status.setText(self.ui_format('{0} Beleg(e) im Eingang · {1} warten auf Kopierende oder Prüfung', len(records), max(0, len(settler.observed) - len(records))))

        def show_check():
            record = selected()
            if not record:
                return
            path = record.source.path
            if record.validation:
                self.show_invoice_validation(path, record.embedded, record.validation, dialog)
                return
            result = self.check_einvoice(path, dialog)
            if result is not None and records.get(path) is record:
                validation, embedded = result
                try:
                    if file_signature(path) != record.signature:
                        return
                except OSError:
                    return
                records[path] = replace(record, validation=validation, embedded=embedded, check_problem="")
                refresh()

        def edit_note():
            record = selected()
            if not record:
                return
            key = "invoice-watch/note/" + record.source.digest
            text, ok = QInputDialog.getMultiLineText(dialog, "Belegnotiz", "Notiz zu dieser Datei",
                                                    settings.value(key, "", str))
            if ok:
                if text.strip():
                    settings.setValue(key, text.strip()[:1000])
                else:
                    settings.remove(key)
                refresh()

        def toggle_review():
            record = selected()
            if not record:
                return
            key = "invoice-watch/reviewed/" + record.source.digest
            settings.setValue(key, not settings.value(key, False, bool))
            refresh()

        def edit_reminder():
            record = selected()
            if not record:
                return
            key = "invoice-watch/reminder/" + record.source.digest
            day, memo = get_reminder(record.source.digest)
            editor = QDialog(dialog)
            editor.setWindowTitle("Wiedervorlage für " + record.source.path.name)
            form = QFormLayout(editor)
            enabled = QCheckBox(self.ui("Wiedervorlage aktiv"))
            enabled.setChecked(True)
            form.addRow(enabled)
            calendar = QDateEdit(QDate(day.year, day.month, day.day) if day else QDate.currentDate())
            calendar.setDisplayFormat("dd.MM.yyyy")
            calendar.setMinimumDate(QDate(1, 1, 1))
            calendar.setCalendarPopup(True)
            message = QLineEdit(memo)
            message.setMaxLength(1000)
            form.addRow(self.ui("Termin"), calendar)
            form.addRow(self.ui("Notiz"), message)
            enabled.toggled.connect(calendar.setEnabled)
            enabled.toggled.connect(message.setEnabled)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            buttons.button(QDialogButtonBox.StandardButton.Save).setText(self.ui("Speichern"))
            buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
            buttons.accepted.connect(editor.accept)
            buttons.rejected.connect(editor.reject)
            form.addRow(buttons)
            if editor.exec() != QDialog.DialogCode.Accepted:
                return
            if enabled.isChecked():
                settings.setValue(key, calendar.date().toPython().isoformat() + "|" + message.text().strip())
            else:
                settings.remove(key)
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                self.error(self.ui("Die Wiedervorlage konnte nicht dauerhaft gespeichert werden."))
            refresh()

        def check_selection():
            selected_items = selected_records()
            if not selected_items:
                return
            errors = {}
            completed = []
            for previous, checked, issue in self.check_invoice_batch(selected_items, dialog):
                path = previous.source.path
                current = records.get(path)
                if not checked or not current or current.signature != checked.signature or current.source.digest != checked.source.digest:
                    errors[path] = issue or "Beleg hat sich während der Prüfung geändert."
                    completed.append(previous)
                    continue
                records[path] = checked
                completed.append(checked)
            refresh()
            if completed:
                exact, possible = duplicate_paths()
                self.invoice_batch_dialog(completed, exact | possible, dialog, errors=errors)

        def approve_many(items, name):
            incoming, destination = settler.folder, Path(name).resolve()
            if not destination.is_dir() or destination.is_relative_to(incoming.resolve()):
                self.error(self.ui("Bitte einen Archivordner außerhalb des Rechnungsordners auswählen."))
                return
            blocked = {}
            for record in items:
                path = record.source.path
                if archived_path(record):
                    blocked[path] = "Bereits archiviert."
                elif (destination / path.name).exists():
                    blocked[path] = "Zieldatei existiert bereits."
            exact, possible = duplicate_paths()
            approved = self.invoice_batch_dialog(items, exact | possible, dialog, destination, blocked)
            if not approved:
                return
            by_path = {record.source.path: record for record in approved}

            def save(path):
                record = by_path[path]
                try:
                    saved = archive_watched_invoice(record, incoming, destination)
                    settings.setValue("invoice-watch/archive", str(destination))
                    settings.setValue(archive_setting_key(path), f"{record.source.digest}|{saved}")
                    settings.sync()
                except Exception as exc:
                    return False, str(exc)
                if settings.status() != QSettings.Status.NoError:
                    return True, "Datei kopiert. Archivstatus konnte nicht gespeichert werden."
                return True, ""

            outcomes = self.inspect_pdfs(list(by_path), "Belege werden archiviert …", save, dialog)
            refresh()
            message = QMessageBox(dialog)
            message.setWindowTitle(self.ui("Sammelarchivierung"))
            message.setText(self.ui_format('{0} von {1} freigegebenen Belegen kopiert.', sum((success for _, (success, _) in outcomes)), len(approved)))
            details = [f"{path.name}: {issue}" for path, (_, issue) in outcomes if issue]
            if details:
                message.setDetailedText("\n".join(details))
            message.exec()

        def approve():
            items = selected_records()
            if not items:
                return
            record = items[0]
            name = QFileDialog.getExistingDirectory(dialog, self.ui("Archivordner für die Originalkopien auswählen"),
                                                     settings.value("invoice-watch/archive", "", str))
            if not name:
                return
            if len(items) > 1:
                approve_many(items, name)
                return
            target = Path(name) / record.source.path.name
            if QMessageBox.question(dialog, self.ui("Archivfreigabe"), self.ui_format('Diesen Beleg als unveränderte Kopie ablegen?\n{0}', target),
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            try:
                saved = archive_watched_invoice(record, settler.folder, Path(name))
                settings.setValue("invoice-watch/archive", name)
                settings.setValue(archive_setting_key(record.source.path), f"{record.source.digest}|{saved}")
                settings.sync()
            except Exception as exc:
                self.error(exc)
            refresh()

        def finish(_):
            timer.stop()
            executor.shutdown(wait=False, cancel_futures=True)
            self._invoice_folder_window = None
            dialog.deleteLater()

        choose.clicked.connect(change_folder)
        review.clicked.connect(lambda: self.invoice_review([str(record.source.path)]) if (record := selected()) else None)
        validate.clicked.connect(show_check)
        batch.clicked.connect(check_selection)
        table.itemSelectionChanged.connect(update_actions)
        archive.clicked.connect(approve)
        note.clicked.connect(edit_note)
        reminder.clicked.connect(edit_reminder)
        reviewed.clicked.connect(toggle_review)
        filter.currentIndexChanged.connect(refresh)
        dialog.finished.connect(finish)
        timer.timeout.connect(tick)
        timer.start(750)
        refresh()
        tick()
        dialog.resize(1110, 550)
        if show:
            dialog.show()
            update_badge()
            if selected_path is not None:
                focus_invoice(selected_path)


    def invoice_assistant(self):
        self.document_help(False)

    def form_help(self):
        self.document_help(True)

    def document_help(self, forms):
        from assistants import form_guidance, invoice_matcher
        session = self.current
        if not session:
            return
        title = self.ui("Formularhilfe" if forms else "Rechnungsassistent")
        progress = QProgressDialog(title, self.ui("Abbrechen"), 0, len(session.doc), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(350)
        hits = []
        try:
            catalog = json.loads(Path(__file__).with_name("ui_languages.json").read_bytes())
            scan = invoice_matcher(catalog)
            dates = {"datum", "date", *(words["Datum"].casefold() for words in catalog.values())}
            postal = {"postleitzahl", "plz", "zip code", "zipcode", *(words["Postleitzahl"].casefold() for words in catalog.values())}
            for index in range(len(session.doc)):
                progress.setValue(index)
                if progress.wasCanceled() or self.current is not session:
                    return
                page = session.doc[index]
                if forms:
                    for label, hint, required, box, options in form_guidance(page, dates, postal):
                        heading = label + (" · " + self.ui("Pflichtfeld") if required else "")
                        detail = self.ui(hint)
                        if options:
                            detail += "\n" + " · ".join(map(str, options))
                        hits.append((index, heading, detail, box))
                else:
                    for key, line in scan(page.get_text(sort=True)):
                        hits.append((index, self.ui(key), line, None))
        except Exception as exc:
            self.error(exc)
            return
        finally:
            progress.close()
            progress.deleteLater()
        if not hits:
            QMessageBox.information(self, title, self.ui("Keine passenden Angaben gefunden. Bei Scans kann OCR helfen."))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(720, 480)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(self.ui("Bitte mit dem Original abgleichen.")))
        rows = QListWidget()
        rows.setAccessibleName(title)
        rows.setWordWrap(True)
        for index, heading, detail, _ in hits:
            rows.addItem(f"{self.ui('Seite')} {index + 1} · {heading}\n{detail}")
        rows.setCurrentRow(0)
        rows.itemDoubleClicked.connect(dialog.accept)
        layout.addWidget(rows)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        buttons.addButton(self.ui("Zur Seite"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted and rows.currentRow() >= 0 and self.current is session:
            index, _, _, box = hits[rows.currentRow()]
            self.go_page(index)
            if box is not None:
                area = box * session.doc[index].rotation_matrix
                self.scroll.ensureVisible(round(area.x0 * self.scale), round(area.y0 * self.scale), 40, 60)

    def invoice_review(self, names=None):
        if names is None:
            names, _ = QFileDialog.getOpenFileNames(self, self.ui("Rechnungen auswählen"), "", "PDF und XML (*.pdf *.xml)")
        if not names:
            return

        def read(path):
            try:
                fields, origin = read_invoice(path, Path(__file__).with_name("tessdata"))
                return fields, origin, ""
            except Exception as exc:
                return (None, None, None), "", str(exc)

        results = self.inspect_pdfs([Path(name) for name in names], "Rechnungen werden gelesen …", read)
        if not results:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Rechnungseingang"))
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Vorschläge prüfen und in der Tabelle korrigieren. Die Vorschau markiert die Fundstelle. "
                      "Bei OCR werden die ersten drei Seiten und die letzte Seite ausgewertet. XML-Werte stammen aus der Quelldatei."))
        info.setWordWrap(True)
        layout.addWidget(info)
        split = QSplitter(Qt.Orientation.Vertical)
        table = QTableWidget(len(results), 5)
        table.setHorizontalHeaderLabels([self.ui("Rechnungsnummer"), self.ui("Rechnungsdatum"), self.ui("Betrag"), self.ui("Quelldatei"), self.ui("Hinweis")])
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for row, (path, (fields, origin, failure)) in enumerate(results):
            for column, value in enumerate([*(field.value if field else "" for field in fields),
                                            path.name, failure or origin or ("Vorschläge prüfen" if any(fields) else "Keine eindeutige Fundstelle")]):
                item = QTableWidgetItem(value)
                if column >= 3:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    item.setToolTip(str(path) if column == 3 else value)
                table.setItem(row, column, item)
        split.addWidget(table)
        area = QScrollArea()
        area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QLabel()
        image.setTextFormat(Qt.TextFormat.PlainText)
        area.setWidget(image)
        split.addWidget(area)
        split.setStretchFactor(1, 2)
        layout.addWidget(split)

        def preview(row, column, *_):
            if row < 0:
                return
            path, (fields, origin, failure) = results[row]
            field = fields[column] if 0 <= column < 3 else None
            if path.suffix.lower() == ".xml":
                image.setText(failure or "\n".join([origin, path.name, *(field.value for field in fields if field)]))
                image.adjustSize()
                return
            try:
                with pdf.open(path) as doc:
                    page = doc[field.page if field and field.page is not None else 0]
                    scale = 520 / max(page.rect.width, page.rect.height)
                    drawing = pixmap(page, scale)
                    if field and field.rect is not None:
                        box = field.rect * page.rotation_matrix
                        painter = QPainter(drawing)
                        painter.fillRect(QRect(round(box.x0 * scale), round(box.y0 * scale),
                                               max(2, round(box.width * scale)), max(2, round(box.height * scale))),
                                         QColor(255, 135, 20, 150))
                        painter.end()
                image.setPixmap(drawing)
                image.resize(drawing.size())
            except Exception as exc:
                image.setText(failure or str(exc))
                image.adjustSize()

        def save():
            target, _ = QFileDialog.getSaveFileName(dialog, self.ui("Rechnungsliste speichern"),
                                                    "Rechnungen.xlsx", "Excel (*.xlsx)")
            if not target:
                return
            rows = []
            for row, (path, (fields, origin, _)) in enumerate(results):
                values = [table.item(row, column).text().strip() for column in range(3)]
                pages = [str(field.page + 1) if field and field.page is not None and value else "–" for field, value in zip(fields, values)]
                rows.append((*values, str(path), origin or " / ".join(pages)))
            columns = self.ui_columns(("Rechnungsnummer", "Rechnungsdatum", "Betrag", "Quelldatei",
                                       "Fundseiten (Nr. / Datum / Betrag)"))
            if self.save_workbook(target, lambda path: export_invoices(rows, path, columns=columns)):
                dialog.accept()

        table.currentCellChanged.connect(preview)
        table.setCurrentCell(0, 0)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.addButton(self.ui("E-Rechnung der Auswahl prüfen"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(
            lambda: self.check_einvoice(results[table.currentRow()][0], dialog) if table.currentRow() >= 0 else None)
        buttons.addButton(self.ui("Diese Dateien auf Dubletten prüfen"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(
            lambda: self.duplicate_check(list(dict.fromkeys(path for path, _ in results))))
        buttons.addButton(self.ui("Geprüfte Liste als Excel speichern"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(save)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(1050, 760)
        dialog.exec()

    def check_required_fields(self, missing=None):
        session = self.current
        if not session:
            return
        if missing is None:
            missing = missing_required_fields(session.doc)
        if not missing:
            QMessageBox.information(self, self.ui("Pflichtfelder prüfen"), self.ui("Keine leeren Pflichtfelder gefunden."))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Leere Pflichtfelder"))
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(self.ui_format('{0} Pflichtfeld(er) ausfüllen.', len(missing))))
        rows = QListWidget()
        rows.addItems([f"Seite {index + 1} · {name}" for index, _, name in missing])
        rows.setCurrentRow(0)
        rows.itemDoubleClicked.connect(dialog.accept)
        layout.addWidget(rows)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.addButton(self.ui("Zum Feld"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted and rows.currentRow() >= 0:
            index, rect, _ = missing[rows.currentRow()]
            self.set_mode("Formular")
            self.go_page(index)
            box = rect * session.doc[index].rotation_matrix
            self.scroll.ensureVisible(round(box.x0 * self.scale), round(box.y0 * self.scale), 20, 60)
            self.statusBar().showMessage(self.ui_format('Pflichtfeld: {0}', missing[rows.currentRow()][2]), 7500)

    def configure_explorer(self):
        launcher = os.environ.get("PDF_WERKBANK_ENTRYPOINT") or os.environ.get("PDF_WERKBANK_LAUNCHER")
        if not launcher:
            QMessageBox.information(self, self.ui("Explorer-Befehle"), self.ui("Bitte die installierte PDF Werkbank starten."))
            return
        try:
            import ctypes
            # Resolve the current user's actual SendTo folder, including redirected profiles.
            buffer = ctypes.create_unicode_buffer(32768)
            result = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0009, None, 0, buffer)
            if result != 0:
                raise OSError("Windows konnte den Ordner Senden an nicht finden.")
            install_explorer_commands(launcher, buffer.value)
            QMessageBox.information(self, self.ui("Explorer-Befehle"), self.ui("Die Befehle stehen unter Rechtsklick → Senden an. "
                                    "Unter Windows 11 zuerst Weitere Optionen anzeigen wählen."))
        except Exception as exc:
            self.error(exc)

    def batch_preview(self, paths, target, steps=None, audit_results=None):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Stapelvorschau"))
        layout = QVBoxLayout(dialog)
        labels = {"ocr": "OCR", "rotate": "90° nach rechts drehen", "compress": "Komprimieren"}
        operation = (" → ".join(labels[step] for step in ("ocr", "rotate", "compress") if step in steps)
                     if steps is not None else "PDFs zusammenführen")
        if audit_results is not None:
            operation = "Fehlenden Suchtext ergänzen → PDF/A-Kopie erzeugen → mit veraPDF prüfen"
        layout.addWidget(QLabel(operation))
        destination = QLabel()
        destination.setTextFormat(Qt.TextFormat.PlainText)
        destination.setText(str(target))
        destination.setWordWrap(True)
        layout.addWidget(destination)
        rows = QListWidget()
        rows.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        rows.setDefaultDropAction(Qt.DropAction.MoveAction)
        layout.addWidget(rows)
        targets = ([target] * len(paths) if steps is None else
                   [target / f"{path.stem} - Stapel.pdf" for path in paths])
        if audit_results is not None:
            targets = [target / f"{path.stem} - OCR Archiv.pdf" for path in paths]
        keys = Counter(os.path.normcase(str(path.resolve())) for path in targets)
        sources = {path.resolve() for path in paths}
        for path, output in zip(paths, targets):
            issue = ""
            try:
                with pdf.open(path) as doc:
                    if not doc.is_pdf or doc.needs_pass or not len(doc):
                        raise ValueError("Keine lesbare PDF ohne Passwort.")
                    if (steps is None or audit_results is not None) and doc.get_sigflags() > 0:
                        raise ValueError("Digital signierte PDF.")
                    count = len(doc)
            except Exception as exc:
                count, issue = 0, str(exc)
            if output.exists() or output.resolve() in sources:
                issue = "Zieldatei existiert bereits."
            if steps is not None and keys[os.path.normcase(str(output.resolve()))] > 1:
                issue = "Mehrere Quellen ergeben denselben Zielnamen."
            detail = f" · Ohne Suchtext: {', '.join(map(str, audit_results[path].missing_text))}" if audit_results else ""
            item = QListWidgetItem(f"{path.name} · {count} Seite(n){detail}\n→ {output.name}" +
                                   (f" · Übersprungen: {issue}" if issue and steps is not None else f" · {issue}" if issue else ""))
            item.setToolTip(f"{path}\n{output}" + (f"\n{issue}" if issue else ""))
            item.setData(Qt.ItemDataRole.UserRole, (str(path), str(output), issue))
            if issue:
                item.setForeground(QColor("#ffba89" if self.dark_mode else "#a53c12"))
            rows.addItem(item)
        movement = QHBoxLayout()

        def move(delta):
            current = rows.currentRow()
            if current >= 0 and 0 <= current + delta < rows.count():
                rows.insertItem(current + delta, rows.takeItem(current))
                rows.setCurrentRow(current + delta)

        for label, delta in (("Nach oben", -1), ("Nach unten", 1)):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, offset=delta: move(offset))
            movement.addWidget(button)
        movement.addStretch()
        layout.addLayout(movement)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        start = buttons.addButton(self.ui("Verarbeitung starten"), QDialogButtonBox.ButtonRole.AcceptRole)
        valid = sum(not rows.item(index).data(Qt.ItemDataRole.UserRole)[2] for index in range(rows.count()))
        start.setEnabled(valid >= 2 and valid == len(paths) if steps is None else valid > 0)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        rows.setCurrentRow(0)
        dialog.resize(770, 480)
        if dialog.exec() != QDialog.DialogCode.Accepted or not start.isEnabled():
            return []
        return [(Path(path), Path(output)) for index in range(rows.count())
                for path, output, issue in (rows.item(index).data(Qt.ItemDataRole.UserRole),) if not issue]


    def explorer_action(self, command, arguments):
        try:
            paths = explorer_paths(arguments)
            if not paths:
                raise ValueError("Bitte im Explorer mindestens eine PDF auswählen.")
            if command == "--explorer-workflow":
                profiles = self.read_batch_profiles(self.favorite_settings)
                if not profiles:
                    QMessageBox.information(self, self.ui("Gespeicherter Ablauf"),
                                            self.ui("Zuerst unter Export & Schutz einen Ablauf speichern."))
                    return
                name, ok = QInputDialog.getItem(self, self.ui("Gespeicherter Ablauf"), self.ui_format('Ablauf für {0} PDF(s)', len(paths)),
                                                sorted(profiles), editable=False)
                if ok:
                    self.run_batch(paths, profiles[name])
                return
            if len(paths) < 2:
                raise ValueError("Bitte mindestens zwei PDFs auswählen.")
            name, _ = QFileDialog.getSaveFileName(self, self.ui("Zusammengeführte PDF speichern"),
                                                 str(paths[0].parent / "Zusammengeführt.pdf"), "PDF (*.pdf)")
            if not name:
                return
            target = Path(name).resolve()
            if target.suffix.lower() != ".pdf" or target in paths or any(
                    target == session.path.resolve() for session in self.sessions):
                raise ValueError("Bitte eine andere PDF-Datei als Ziel wählen.")
            plan = self.batch_preview(paths, target)
            if not plan:
                return
            with pdf.open() as output, tempfile.TemporaryDirectory(dir=target.parent) as temp:
                merge_pdfs([source for source, _ in plan], output)
                candidate = Path(temp) / "Kopie.pdf"
                save_copy(output, candidate)
                candidate.rename(target)
            self.open_path(str(target))
        except Exception as exc:
            self.error(exc)


    def form_template_dialog(self, available):
        settings = self.favorite_settings
        templates = form_templates(settings)
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Excel-Formularvorlagen"))
        dialog.resize(850, 485)
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Lege die Excel-Spalten von oben nach unten fest. Trage pro Zeile im mittleren Feld "
                      "einen PDF-Feldnamen ein. Doppelklick auf einen gefundenen Feldnamen fügt ihn der gewählten Spalte hinzu."))
        info.setWordWrap(True)
        layout.addWidget(info)
        form = QFormLayout()
        choice = QComboBox()
        name = QLineEdit()
        name.setMaxLength(100)
        form.addRow(self.ui("Vorlage"), choice)
        form.addRow(self.ui("Name beim Speichern"), name)
        layout.addLayout(form)
        content = QHBoxLayout()
        table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels([self.ui("Excel-Spalte"), self.ui("PDF-Feldnamen"), self.ui("Pflicht"), self.ui("Eindeutig"), self.ui("Datum")])
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 190)
        table.setColumnWidth(2, 65)
        table.setColumnWidth(3, 85)
        table.setColumnWidth(4, 65)
        table.horizontalHeaderItem(3).setToolTip(self.ui("Der Wert darf im Formularlauf nur einmal vorkommen."))
        table.horizontalHeaderItem(4).setToolTip(self.ui("Erwartet ein Excel-Datum, TT.MM.JJJJ oder JJJJ-MM-TT."))
        content.addWidget(table, 3)
        fields = QListWidget()
        fields.addItems(available)
        found = QVBoxLayout()
        found.addWidget(QLabel(self.ui("Gefundene PDF-Feldnamen")))
        found.addWidget(fields)
        content.addLayout(found, 1)
        layout.addLayout(content)
        actions = QHBoxLayout()
        add = QPushButton(self.ui("Spalte hinzufügen"))
        remove = QPushButton(self.ui("Spalte entfernen"))
        delete = QPushButton(self.ui("Vorlage löschen"))
        for button in (add, remove, delete):
            actions.addWidget(button)
        layout.addLayout(actions)
        notice = QLabel()
        notice.setWordWrap(True)
        layout.addWidget(notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        use = buttons.addButton(self.ui("Gespeicherte Vorlage verwenden"), QDialogButtonBox.ButtonRole.ActionRole)
        save = buttons.addButton(self.ui("Vorlage speichern und Vorschau"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        layout.addWidget(buttons)
        result = None

        def append_column(heading="", aliases=(), required=False, rules=()):
            row = table.rowCount()
            if row >= 100:
                return
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(heading))
            editor = QPlainTextEdit("\n".join(aliases))
            table.setCellWidget(row, 1, editor)
            table.setRowHeight(row, 75)
            for column, enabled in enumerate((required, *(rule in rules for rule in FORM_RULES)), 2):
                flag = QTableWidgetItem()
                flag.setFlags(flag.flags() & ~Qt.ItemFlag.ItemIsEditable)
                flag.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
                table.setItem(row, column, flag)
            table.setCurrentCell(row, 0)

        def load():
            selected = choice.currentData()
            name.setText(selected or "")
            table.setRowCount(0)
            for column in templates.get(selected, []):
                append_column(*column)
            if not selected:
                append_column()
            else:
                table.setCurrentCell(0, 0)
            delete.setEnabled(selected is not None)
            use.setEnabled(selected is not None)
            notice.clear()

        def refresh_choices():
            choice.blockSignals(True)
            choice.clear()
            choice.addItem("Neue Vorlage")
            for label in sorted(templates, key=str.casefold):
                choice.addItem(label, label)
            if templates:
                choice.setCurrentIndex(1)
            choice.blockSignals(False)
            load()

        def add_field(item):
            if table.currentRow() < 0:
                append_column()
            row = table.currentRow()
            editor = table.cellWidget(row, 1)
            if item.text() not in editor.toPlainText().splitlines():
                editor.appendPlainText(item.text())
            if not table.item(row, 0).text().strip():
                table.item(row, 0).setText(item.text())

        def store(changed):
            validate_form_templates(changed)
            settings.setValue(FORM_TEMPLATES, json.dumps(changed, ensure_ascii=False))
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                raise OSError("Die Excel-Vorlagen konnten nicht dauerhaft gespeichert werden.")

        def accept():
            nonlocal result
            label = name.text().strip()
            columns = []
            for row in range(table.rowCount()):
                heading = table.item(row, 0).text().strip()
                aliases = list(dict.fromkeys(line for line in table.cellWidget(row, 1).toPlainText().splitlines()
                                              if line.strip()))
                required = table.item(row, 2).checkState() == Qt.CheckState.Checked
                rules = [rule for index, rule in enumerate(FORM_RULES, 3)
                         if table.item(row, index).checkState() == Qt.CheckState.Checked]
                columns.append([heading, aliases, required, rules] if rules else [heading, aliases, required])
            try:
                current = form_templates(settings)
                if label in current and (label != choice.currentData() or current[label] != templates.get(label)):
                    raise ValueError("Die Vorlage ist bereits vorhanden oder wurde geändert. "
                                     "Wähle einen neuen Namen oder öffne den Dialog erneut.")
                store({**current, label: columns})
            except (OSError, ValueError) as exc:
                notice.setText(str(exc))
                return
            result = label, columns
            dialog.accept()

        def use_saved():
            nonlocal result
            selected = choice.currentData()
            if selected in templates:
                result = selected, templates[selected]
                dialog.accept()

        def delete_template():
            selected = choice.currentData()
            if selected is None or QMessageBox.question(
                    dialog, self.ui("Vorlage löschen"), self.ui_format('„{0}“ löschen?', selected),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            try:
                changed = form_templates(settings)
                if changed.get(selected) != templates[selected]:
                    raise ValueError("Die Vorlage wurde geändert. Öffne den Dialog erneut.")
                del changed[selected]
                store(changed)
            except (OSError, ValueError) as exc:
                notice.setText(str(exc))
                return
            templates.clear()
            templates.update(changed)
            refresh_choices()

        choice.currentIndexChanged.connect(load)
        fields.itemDoubleClicked.connect(add_field)
        add.clicked.connect(lambda: append_column())
        remove.clicked.connect(lambda: table.removeRow(table.currentRow()))
        delete.clicked.connect(delete_template)
        use.clicked.connect(use_saved)
        save.clicked.connect(accept)
        buttons.rejected.connect(dialog.reject)
        refresh_choices()
        dialog.exec()
        return result

    def form_highlights(self, session, page):
        if self.form_jump is None or self.form_jump[0] is not session:
            return []
        _, aliases, filled = self.form_jump
        return [box for name, value, box in form_fields(page) if name in aliases and (not filled or value.strip())]

    def jump_to_form_field(self, path, aliases, filled, preview):
        session = next((item for item in self.sessions if item.path.resolve() == path), None)
        if session is None:
            session = self.open_path(str(path))
        if session is None:
            return
        self.form_jump = session, frozenset(aliases), filled
        if not any(self.form_highlights(session, page) for page in session.doc):
            self.form_jump = None
            self.render()
            QMessageBox.information(preview, self.ui("Kein passendes Formularfeld"),
                                    "Gesuchte PDF-Feldnamen:\n" + "\n".join(aliases))
            return
        preview.hide()
        self.tabs.setCurrentIndex(self.sessions.index(session))
        self.raise_()
        self.activateWindow()
        self.set_mode("Formular")
        self.next_form_field(start=0)

    def next_form_field(self, start=None):
        if self.form_jump is None or self.form_jump[0] is not self.current:
            return
        session = self.current
        if start is None:
            start = session.page + 1
        for offset in range(len(session.doc)):
            index = (start + offset) % len(session.doc)
            page = session.doc[index]
            boxes = self.form_highlights(session, page)
            if boxes:
                self.thumbs.setCurrentRow(index)
                self.go_page(index)
                box = boxes[0] * page.rotation_matrix
                self.scroll.ensureVisible(round(box.x0 * self.scale), round(box.y0 * self.scale), 25, 65)
                return

    def export_form_batch(self, use_template=False, paths=None, template=None):
        if use_template and self.form_preview is not None:
            self.form_preview.show()
            self.form_preview.raise_()
            self.form_preview.activateWindow()
            return
        if paths is None:
            names, _ = QFileDialog.getOpenFileNames(self, self.ui("Ausgefüllte PDF-Formulare auswählen"), "", "PDF (*.pdf)")
            if not names:
                return
            paths = list(dict.fromkeys(Path(name).resolve() for name in names))
        if len(paths) > 1000:
            self.error(self.ui("Bitte höchstens 1.000 PDFs auf einmal auswählen."))
            return
        signatures = {}

        def inspect(path):
            stamp = None
            try:
                if use_template:
                    stamp = file_signature(path)
                fields = read_form_values(path, separate=use_template)
                if use_template and file_signature(path) != stamp:
                    return {}, "Die Datei wurde beim Einlesen geändert."
                return fields, "" if fields else "Keine exportierbaren Formularfelder"
            except (OSError, RuntimeError, ValueError) as exc:
                return {}, str(exc)
            finally:
                if use_template:
                    signatures[path] = stamp

        outcomes = self.inspect_pdfs(paths, "Formularfelder werden gelesen …", inspect)
        if len(outcomes) != len(paths):
            return
        columns = sorted({name for _, (fields, _) in outcomes for name in fields}, key=lambda name: (name.casefold(), name))
        cell_issues = {}
        if use_template:
            try:
                if template is None:
                    template = self.form_template_dialog(columns)
            except (OSError, ValueError) as exc:
                self.error(exc)
                return
            if template is None:
                return
            title, mappings = template
            columns = [column[0] for column in mappings]
        if len(columns) > 1000 or len(outcomes) * (len(columns) + 2) > 100000:
            self.error(self.ui("Zu viele Formularfelder für die Vorschau. Bitte weniger PDFs auswählen."))
            return
        header = ["PDF-Datei", "Hinweis", *columns]
        rows = []
        for row, (path, (fields, issue)) in enumerate(outcomes):
            if template:
                values, issues = map_form_values(fields, mappings)
                cell_issues.update({(row, column + 2): item for column, item in issues.items()})
                status = " · ".join(filter(None, [issue, *(label for label, _ in issues.values())]))
            else:
                status = issue or (f"{len(columns) - len(fields)} Feld(er) fehlen" if len(fields) != len(columns) else "")
                values = [fields.get(name) for name in columns]
            rows.append((str(path), status, *values))
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Formular-Export prüfen – {title}" if template else "Formular-Export prüfen")
        dialog.resize(920, 500)
        layout = QVBoxLayout(dialog)
        guidance = ("Pflichtwerte und Widersprüche sind markiert. Fahre mit der Maus über eine markierte Zelle, "
                    "um die Feldnamen und gegebenenfalls die unterschiedlichen Werte zu sehen. "
                    "Ein Doppelklick springt zum Formularfeld. Nach dem Speichern der PDF kannst du die Vorschau neu einlesen. "
                    "Betroffene Zellen bleiben beim Export leer. Die Spalte „Hinweis“ hält den Grund fest."
                    if template else "„Fehlt“ bedeutet, dass das Feld in dieser Datei anders heißt oder nicht existiert.")
        notice = QLabel(self.ui_format('{0} von {1} PDF-Dateien eingelesen. {2} Die Werkbank liest den gespeicherten Stand. Passwort- und Signaturfelder werden ausgelassen.', len(rows), len(paths), guidance))
        notice.setWordWrap(True)
        layout.addWidget(notice)
        table = QTableWidget(len(rows), len(header))
        table.setHorizontalHeaderLabels(header)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setColumnWidth(0, 290)
        table.setColumnWidth(1, 200)
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                problem = cell_issues.get((row, column))
                if problem:
                    display, details = problem
                    tooltip = f"{display}\n{details}"
                elif value is None:
                    display = "" if template else "Fehlt"
                    tooltip = "Kein Wert zugeordnet." if template else "Dieses Feld ist in der PDF nicht vorhanden."
                else:
                    display = Path(value).name if column == 0 else value
                    tooltip = value
                item = QTableWidgetItem(display)
                item.setToolTip(tooltip)
                if problem or (value is None and not template):
                    item.setForeground(QColor("#ffc99d" if self.dark_mode else "#854720"))
                table.setItem(row, column, item)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        save = buttons.addButton("Mit Hinweisen speichern" if template and any(row[1] for row in rows)
                                 else "Als Excel speichern", QDialogButtonBox.ButtonRole.AcceptRole)
        save.setEnabled(bool(columns))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def save_export():
            name, _ = QFileDialog.getSaveFileName(self, self.ui("Formulardaten speichern"), "Formulardaten.xlsx", "Excel (*.xlsx)")
            if name:
                self.save_workbook(name, lambda path: export_linked_sheet(
                    rows, path, "Formulardaten", header, [45, 35, *([24] * len(columns))]))

        if not template:
            buttons.accepted.connect(dialog.accept)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                save_export()
            return

        def open_cell(row, column):
            if column < 2 or column >= len(header):
                return
            aliases = mappings[column - 2][1]
            problem = cell_issues.get((row, column))
            filled = problem is not None and problem[0].startswith("Widerspruch:")
            self.jump_to_form_field(paths[row], aliases, filled, dialog)

        def finish(result):
            self.form_preview = self.form_jump = None
            for button in (back, next_page):
                self.statusBar().removeWidget(button)
                button.deleteLater()
            self.render()
            dialog.deleteLater()
            if result == QDialog.DialogCode.Accepted:
                save_export()

        def reload_preview():
            dialog.reject()
            self.export_form_batch(use_template=True, paths=paths, template=template)

        def accept_current():
            for path, previous in signatures.items():
                try:
                    current = file_signature(path)
                except OSError:
                    current = None
                if current != previous:
                    QMessageBox.information(dialog, self.ui("Vorschau aktualisieren"),
                                            self.ui_format('„{0}“ hat sich geändert. Bitte zuerst die PDFs neu einlesen.', path.name))
                    return
            dialog.accept()

        table.cellDoubleClicked.connect(open_cell)
        buttons.accepted.connect(accept_current)
        reload_button = buttons.addButton(self.ui("PDFs neu einlesen"), QDialogButtonBox.ButtonRole.ActionRole)
        reload_button.clicked.connect(reload_preview)
        back = QPushButton(self.ui("Zur Formularvorschau"))
        back.clicked.connect(lambda: self.export_form_batch(use_template=True))
        next_page = QPushButton(self.ui("Nächste Feldseite"))
        next_page.clicked.connect(lambda: self.next_form_field())
        self.statusBar().addPermanentWidget(back)
        self.statusBar().addPermanentWidget(next_page)
        next_page.hide()
        table.cellDoubleClicked.connect(lambda *_: next_page.setVisible(self.form_jump is not None))
        dialog.finished.connect(finish)
        self.form_preview = dialog
        dialog.show()

    def create_form_entry(self):
        try:
            templates = form_templates(self.favorite_settings)
            if not templates:
                raise ValueError("Lege zuerst unter „Excel-Formularvorlagen“ eine Feldzuordnung an.")
            mapping, ok = QInputDialog.getItem(self, self.ui("Excel-Eingabevorlage"), self.ui("Gespeicherte Feldzuordnung"),
                                               sorted(templates, key=str.casefold), editable=False)
            if not ok:
                return
            source, _ = QFileDialog.getOpenFileName(self, self.ui("PDF-Formular für die Auswahllisten wählen"), "", "PDF (*.pdf)")
            if not source:
                return
            with pdf.open(source) as document:
                if document.needs_pass or not document.is_pdf:
                    raise ValueError("Bitte eine lesbare PDF-Formularvorlage ohne Passwort wählen.")
                columns = form_entry_columns(document, templates[mapping])
            name, _ = QFileDialog.getSaveFileName(self, self.ui("Excel-Eingabevorlage speichern"),
                                                 "Formulareingabe.xlsx", "Excel (*.xlsx)")
            if name and self.save_workbook(name, lambda path: export_form_entry(path, columns)):
                self.statusBar().showMessage(self.ui("Excel-Vorlage gespeichert. Orange Spaltenüberschriften markieren Pflichtangaben."), 8500)
        except Exception as exc:
            self.error(exc)

    def fill_form_batch(self):
        try:
            templates = form_templates(self.favorite_settings)
            if not templates:
                raise ValueError("Lege zuerst unter „Excel-Formularvorlagen“ eine Feldzuordnung an.")
            source, _ = QFileDialog.getOpenFileName(self, self.ui("PDF-Formularvorlage auswählen"), "", "PDF (*.pdf)")
            if not source:
                return
            source = Path(source).resolve()
            workbook, _ = QFileDialog.getOpenFileName(self, self.ui("Excel-Daten auswählen"), "", "Excel (*.xlsx)")
            if not workbook:
                return
            workbook = Path(workbook).resolve()
            sheets = workbook_sheets(workbook)
            sheet = sheets[0]
            if len(sheets) > 1:
                sheet, ok = QInputDialog.getItem(self, self.ui("Excel-Daten"), self.ui("Tabellenblatt"), sheets, editable=False)
                if not ok:
                    return
            mapping, ok = QInputDialog.getItem(self, self.ui("Formulare aus Excel füllen"), self.ui("Gespeicherte Feldzuordnung"),
                                               sorted(templates, key=str.casefold), editable=False)
            if not ok:
                return
            stamp = file_signature(workbook)
            rows = read_form_sheet(workbook, sheet)
            if file_signature(workbook) != stamp:
                raise ValueError("Die Excel-Datei wurde beim Einlesen geändert. Bitte erneut versuchen.")
            folder = QFileDialog.getExistingDirectory(self, self.ui("Zielordner für die PDF-Kopien"), str(source.parent))
            if not folder:
                return
            original = self.form_source_bytes(source)
            with pdf.open(stream=original, filetype="pdf") as document:
                if document.needs_pass or document.is_encrypted or not document.permissions & pdf.PDF_PERM_FORM:
                    raise ValueError("Die PDF-Vorlage ist geschützt oder lässt sich nicht ausfüllen.")
                if document.get_sigflags() > 0:
                    raise ValueError("Bitte eine PDF-Vorlage ohne digitale Signatur verwenden.")
                target = Path(folder).resolve()
                plan = form_row_plan(document, templates[mapping], rows, target, source)
            run = FormRun.begin(target, source, hashlib.sha256(original).hexdigest(), workbook, sheet, templates[mapping])
            self.favorite_settings.setValue("form-export/run-folder", str(target))
            self.run_form_fill(run.path, original, plan, stamp, rows)
        except Exception as exc:
            self.error(exc)

    def form_source_bytes(self, source):
        with source.open("rb") as stream:
            original = stream.read(32 * 1024 * 1024 + 1)
        if len(original) > 32 * 1024 * 1024:
            raise ValueError("Die PDF-Vorlage darf bis zu 32 MiB groß sein.")
        return original

    def open_form_runs(self):
        settings = self.favorite_settings
        paths = [Path(name) for name in settings.value("form-export/runs", [], list)]
        latest = settings.value("form-export/run-folder", "", str)
        if latest:
            paths.extend(Path(latest).glob("*.werkbanklauf"))
        entries = []
        for journal in list(dict.fromkeys(paths))[:200]:
            if not journal.is_absolute() or journal.suffix.lower() != ".werkbanklauf" or not journal.is_file():
                continue
            title = journal.name
            try:
                run = FormRun.load(journal)
                workbook = Path(run.data["workbook"])
                title = workbook.name
                stamp = file_signature(workbook)
                overview = run.data.get("overview")
                total = overview[0] if overview else len(read_form_sheet(workbook, run.data["sheet"]))
                remaining = max(0, total - sum(record["done"] for record in run.records.values()))
                if overview and tuple(overview[1:]) != stamp:
                    status = "Excel geändert · erneut prüfen"
                elif remaining:
                    status = f"{remaining} Zeile(n) offen oder zu prüfen"
                else:
                    continue
            except Exception as exc:
                status = f"Prüfung erforderlich: {exc}"
            entries.append(("Formularlauf", title, status, journal))
        return entries

    def show_open_work(self):
        if self.open_work_dialog is not None:
            self.open_work_dialog.refresh_entries()
            self.open_work_dialog.show()
            self.open_work_dialog.raise_()
            self.open_work_dialog.activateWindow()
            return
        if self.favorite_settings.value("invoice-watch/folder", "", str):
            self.invoice_folder(show=False)
        dialog = QDialog(self)
        self.open_work_dialog = dialog
        dialog.setWindowTitle(self.ui("Offene Arbeiten"))
        dialog.resize(870, 460)
        layout = QVBoxLayout(dialog)
        start = QCheckBox(self.ui("Beim Start der Werkbank anzeigen"))
        start.setChecked(self.favorite_settings.value("work-overview/start", True, bool))
        start.toggled.connect(lambda enabled: self.favorite_settings.setValue("work-overview/start", enabled))
        layout.addWidget(start)
        summary = QLabel()
        layout.addWidget(summary)
        table = QTableWidget(0, 3)
        table.setHorizontalHeaderLabels([self.ui("Bereich"), self.ui("Eintrag"), self.ui("Stand")])
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 135)
        table.setColumnWidth(2, 285)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        refresh = buttons.addButton(self.ui("Aktualisieren"), QDialogButtonBox.ButtonRole.ActionRole)
        jump = buttons.addButton(self.ui("Zum Eintrag"), QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        entries, base = [], []
        timer = QTimer(dialog, interval=1500)

        def update(full=False):
            if full:
                scans = self.scan_drafts()
                base[:] = self.open_form_runs()
                pending = self.pending_scan_job(scans)
                if pending:
                    base.append(("Scan-Auftrag", "Excel-Zuordnung", f"{len(pending)} Scans warten auf Zuordnung oder Freigabe",
                                 self.inbox_folder() / ".excel-scan-job"))
                base.extend(("Scan", f"{path.name[:10]} · Scan {len(scans) - index}", "Wartet auf Prüfung oder Ablage", path)
                            for index, path in enumerate(scans))
            watcher = getattr(self, "_invoice_folder_window", None)
            today = date.today()
            due = [("Rechnung", path.name, f"{day:%d.%m.%Y} · "
                    + ("Überfällig" if day < today else "Heute fällig") + (f" · {memo}" if memo else ""), path)
                   for day, path, memo in watcher.due_entries()] if watcher is not None else []
            current = table.currentRow()
            selected = entries[current][3] if 0 <= current < len(entries) else None
            updated = [*base, *due]
            if updated != entries:
                entries[:] = updated
                table.setRowCount(len(entries))
                for row, (kind, name, status, path) in enumerate(entries):
                    for col, value in enumerate((kind, name, status)):
                        item = QTableWidgetItem(value)
                        item.setToolTip(str(path) if col == 1 else value)
                        table.setItem(row, col, item)
                if entries:
                    table.selectRow(next((i for i, entry in enumerate(entries) if entry[3] == selected), 0))
            jump.setEnabled(bool(entries))
            summary.setText(f"{len(entries)} offene Einträge" if entries else "Zurzeit keine offenen Einträge gefunden.")

        def open_item(row, *_):
            if not 0 <= row < len(entries):
                return
            kind, _, _, path = entries[row]
            dialog.hide()
            if kind == "Rechnung":
                self.invoice_folder(selected_path=path)
                return
            try:
                if kind == "Scan":
                    self.scan_inbox(selected_path=path)
                elif kind == "Scan-Auftrag":
                    self.run_inbox_scan_job()
                else:
                    self.run_form_fill(path)
            except Exception as exc:
                self.error(exc)
            if self.open_work_dialog is dialog:
                update(True)
                dialog.show()

        def finish(_):
            timer.stop()
            self.open_work_dialog = None
            dialog.deleteLater()

        dialog.refresh_entries = lambda: update(True)
        dialog.finished.connect(finish)
        timer.timeout.connect(lambda: update() if dialog.isVisible() else None)
        refresh.clicked.connect(dialog.refresh_entries)
        jump.clicked.connect(lambda: open_item(table.currentRow()))
        table.cellDoubleClicked.connect(open_item)
        update(True)
        timer.start()
        dialog.show()

    def resume_form_fill(self):
        start = self.favorite_settings.value("form-export/run-folder", "", str)
        name, _ = QFileDialog.getOpenFileName(self, self.ui("Gespeicherten Formularlauf öffnen"), start,
                                             "Werkbank-Formularlauf (*.werkbanklauf)")
        if name:
            try:
                self.run_form_fill(Path(name).resolve())
            except Exception as exc:
                self.error(exc)

    def run_form_fill(self, journal, original=None, plan=None, stamp=None, rows=None):
        lock = QLockFile(str(journal) + ".lock")
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise ValueError("Dieser Formularlauf ist bereits in einem anderen Fenster geöffnet.")
        try:
            run = FormRun.load(journal)
            self.remember_form_run(journal)
            source = Path(run.data["source"])
            workbook = Path(run.data["workbook"])
            if original is None:
                original = self.form_source_bytes(source)
                if hashlib.sha256(original).hexdigest() != run.data["source_hash"]:
                    raise ValueError("Die PDF-Vorlage wurde geändert. Für eine neue Vorlage starte einen neuen Formularlauf.")
            while True:
                if rows is None:
                    stamp = file_signature(workbook)
                    rows = read_form_sheet(workbook, run.data["sheet"])
                    if file_signature(workbook) != stamp:
                        raise ValueError("Die Excel-Datei wurde beim Einlesen geändert. Bitte erneut versuchen.")
                effective = corrected_form_rows(rows, run.data.get("corrections", {}))
                if plan is None:
                    with pdf.open(stream=original, filetype="pdf") as document:
                        plan = form_row_plan(document, run.data["columns"], effective, journal.parent, source)
                completed = run.reconcile(plan)
                run.remember_overview(len(plan), stamp)
                if self.review_form_fill(original, plan, run, completed, (rows, effective, stamp)) is not True:
                    break
                rows = plan = None
        finally:
            lock.unlock()

    def remember_form_run(self, journal):
        recent = self.favorite_settings.value("form-export/runs", [], list)
        self.favorite_settings.setValue("form-export/runs", list(dict.fromkeys([str(journal), *recent]))[:200])
        self.favorite_settings.sync()

    def review_form_fill(self, original, plan, run, completed, correction_source=None):
        def filled(path):
            document = pdf.open(stream=original, filetype="pdf")
            try:
                fill_form(document, eligible[path])
                missing = missing_required_fields(document)
                if missing:
                    names = ", ".join(name for _, _, name in missing)
                    raise ValueError(f"Pflichtfelder in der PDF bleiben leer: {names}")
                return document
            except Exception:
                document.close()
                raise

        def check(path):
            try:
                with filled(path):
                    return ""
            except (RuntimeError, ValueError) as exc:
                return str(exc)

        eligible = {path: values for line, _, path, values, issues in plan if not issues and line not in completed}
        results = dict(self.inspect_pdfs(list(eligible), "Formularzeilen werden geprüft …", check)) if eligible else {}
        if len(results) != len(eligible):
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("PDF-Kopien aus Excel prüfen"))
        dialog.resize(850, 480)
        layout = QVBoxLayout(dialog)
        notice = QLabel(self.ui_format('Wähle die geprüften Zeilen aus. Mit Doppelklick siehst du die ausgefüllte PDF. Die Spalte „Dateiname“ ist optional. Zahlen und Daten werden als gespeicherte Zellwerte gelesen. Für eine bestimmte Schreibweise speichere die Zelle als Text. Laufdatei: {0}', run.path.name))
        notice.setWordWrap(True)
        layout.addWidget(notice)
        table = QTableWidget(len(plan), 4)
        table.setHorizontalHeaderLabels([self.ui("Übernehmen"), self.ui("Excel-Zeile"), self.ui("PDF-Dateiname"), self.ui("Prüfergebnis")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setColumnWidth(2, 230)
        table.horizontalHeader().setStretchLastSection(True)
        states = {}
        failures = {}
        for index, (line, name, path, _, issues) in enumerate(plan):
            issue = completed.get(line) or " · ".join(issues) or results.get(path, "")
            states[line] = issue or "Offen"
            if issue and line not in completed:
                failures[line] = issue
            mark = QTableWidgetItem()
            mark.setCheckState(Qt.CheckState.Unchecked if issue else Qt.CheckState.Checked)
            if issue:
                mark.setFlags(mark.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                eligible.pop(path, None)
            table.setItem(index, 0, mark)
            for column, value in enumerate((str(line), name, issue or "Bereit"), 1):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                table.setItem(index, column, item)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        preview = buttons.addButton(self.ui("Ausgefüllte PDF ansehen"), QDialogButtonBox.ButtonRole.ActionRole)
        excel = buttons.addButton(self.ui("Excel-Bericht speichern"), QDialogButtonBox.ButtonRole.ActionRole)
        export_fix = buttons.addButton(self.ui("Fehlerhafte Zeilen exportieren"), QDialogButtonBox.ButtonRole.ActionRole)
        import_fix = buttons.addButton(self.ui("Korrekturliste übernehmen"), QDialogButtonBox.ButtonRole.ActionRole)
        export_fix.setEnabled(bool(failures and correction_source))
        import_fix.setEnabled(bool(correction_source and run.data.get("correction_id")))
        save = buttons.addButton(self.ui("Auswahl als PDFs speichern"), QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(buttons)

        def selected_paths():
            return [path for index, (_, _, path, _, _) in enumerate(plan)
                    if path in eligible and table.item(index, 0).checkState() == Qt.CheckState.Checked]

        def export_report():
            name, _ = QFileDialog.getSaveFileName(self, self.ui("Excel-Bericht speichern"), str(run.path.with_suffix(".xlsx")),
                                                 "Excel (*.xlsx)")
            if name:
                rows = [(line, filename, self.ui(states[line])) for line, filename, _, _, _ in plan]
                self.save_workbook(name, lambda path: export_linked_sheet(
                    rows, path, "Formularlauf", self.ui_columns(("Excel-Zeile", "PDF-Dateiname", "Ergebnis")), (16, 38, 65)))

        def export_fix_rows():
            name, _ = QFileDialog.getSaveFileName(dialog, self.ui("Fehlerhafte Zeilen exportieren"),
                                                 str(run.path.with_name(run.path.stem + "-Korrekturen.xlsx")), "Excel (*.xlsx)")
            if not name:
                return
            try:
                if Path(name).resolve() == Path(run.data["workbook"]).resolve():
                    raise ValueError("Bitte speichere die Korrekturliste als separate Excel-Datei.")
                if not run.data.get("correction_id"):
                    run.data["correction_id"] = uuid.uuid4().hex
                    try:
                        run.write()
                    except Exception:
                        del run.data["correction_id"]
                        raise
                _, effective, _ = correction_source
                if self.save_workbook(name, lambda path: export_corrections(
                        path, run.data["correction_id"], effective, run.data["columns"], failures)):
                    import_fix.setEnabled(True)
            except Exception as exc:
                self.error(exc)

        def import_fix_rows():
            name, _ = QFileDialog.getOpenFileName(dialog, self.ui("Bearbeitete Korrekturliste auswählen"), "", "Excel (*.xlsx)")
            if not name:
                return
            try:
                baseline, effective, stamp = correction_source
                workbook = Path(run.data["workbook"])
                if file_signature(workbook) != stamp:
                    raise ValueError("Die ursprüngliche Excel-Datei wurde geändert. Öffne den Formularlauf erneut.")
                existing = run.data.get("corrections", {})
                updated, changes = correction_changes(Path(name), run.data["correction_id"], baseline, effective,
                                                      run.data["columns"], completed, existing)
                if not changes:
                    QMessageBox.information(dialog, self.ui("Korrekturliste"), self.ui("Es wurden keine geänderten Werte gefunden."))
                    return
                if not self.review_form_corrections(dialog, changes):
                    return
                if file_signature(workbook) != stamp:
                    raise ValueError("Die ursprüngliche Excel-Datei wurde geändert. Öffne den Formularlauf erneut.")
                FormRun.from_data(run.path, {**run.data, "corrections": updated}).write()
                run.data["corrections"] = updated
                dialog.done(2)
            except Exception as exc:
                self.error(exc)

        def refresh(*_):
            row = table.currentRow()
            preview.setEnabled(row >= 0 and plan[row][2] in eligible)
            save.setEnabled(bool(selected_paths()))

        def show_preview(row, *_):
            if row >= 0:
                _, _, path, _, _ = plan[row]
                if path in eligible:
                    try:
                        with filled(path) as document:
                            self.preview_send(document, "Ausgefüllte Kopie zur Kontrolle.", "PDF-Kopie ansehen",
                                              review_only=True)
                    except Exception as exc:
                        self.error(exc)

        table.cellDoubleClicked.connect(show_preview)
        table.currentCellChanged.connect(refresh)
        table.itemChanged.connect(refresh)
        preview.clicked.connect(lambda: show_preview(table.currentRow()))
        excel.clicked.connect(export_report)
        export_fix.clicked.connect(export_fix_rows)
        import_fix.clicked.connect(import_fix_rows)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        table.setCurrentCell(0, 1)
        refresh()
        result = dialog.exec()
        if result == 2:
            return True
        if result != QDialog.DialogCode.Accepted:
            return

        lines = {path: line for line, _, path, _, _ in plan if path in eligible}

        def save_new(path):
            try:
                with filled(path) as document, tempfile.TemporaryDirectory(dir=path.parent) as folder:
                    candidate = Path(folder) / path.name
                    save_copy(document, candidate)
                    run.publish(lines[path], path, eligible[path], candidate)
                return ""
            except FileExistsError:
                return "Zieldatei existiert bereits."
            except Exception as exc:
                return str(exc)

        paths = selected_paths()
        saved = self.inspect_pdfs(paths, "Ausgefüllte PDFs werden gespeichert …", save_new)
        for path, error in saved:
            states[lines[path]] = error or "Gespeichert"
        report = QMessageBox(self)
        report.setWindowTitle(self.ui("Formulare aus Excel"))
        report.setText(self.ui_format('{0} von {1} ausgewählten PDF-Kopien gespeichert. Der Lauf kann mit {2} fortgesetzt werden.', sum((not error for _, error in saved)), len(paths), run.path.name))
        errors = [f"{path.name}: {error}" for path, error in saved if error]
        if errors:
            report.setDetailedText("\n".join(errors))
        report.addButton(QMessageBox.StandardButton.Close)
        export_button = report.addButton(self.ui("Excel-Bericht speichern"), QMessageBox.ButtonRole.ActionRole)
        report.exec()
        if report.clickedButton() is export_button:
            export_report()

    def review_form_corrections(self, parent, changes):
        dialog = QDialog(parent)
        dialog.setWindowTitle(self.ui("Korrekturen prüfen"))
        dialog.resize(850, 420)
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Diese Werte werden im Formularlauf gespeichert. Die ursprüngliche Excel-Datei bleibt erhalten. "
                      "Danach prüft die Werkbank den gesamten Stapel erneut."))
        info.setWordWrap(True)
        layout.addWidget(info)
        table = QTableWidget(len(changes), 4)
        table.setHorizontalHeaderLabels([self.ui("Excel-Zelle"), self.ui("Spalte"), self.ui("Bisher"), self.ui("Neu")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for row, values in enumerate(changes):
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                table.setItem(row, column, item)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("Korrekturen übernehmen"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return dialog.exec() == QDialog.DialogCode.Accepted

    def flatten_form_copy(self):
        session = self.standards_source()
        if not session:
            return
        try:
            missing = missing_required_fields(session.doc)
            if missing:
                self.check_required_fields(missing)
                return
            copy, filled, empty = fixed_form(session.doc)
            with copy:
                summary = (f"{filled} ausgefüllte und {empty} leere Felder. "
                           "Prüfe die sichtbaren Werte vor dem Speichern. Die Kopie enthält feste Seiteninhalte.")
                if not self.preview_send(copy, summary, "Feste Formularkopie prüfen"):
                    return
                target = self.output_path(" - ausgefüllt", "Feste Formularkopie speichern")
                if target:
                    save_copy(copy, target)
                    self.statusBar().showMessage(self.ui_format('Feste Formularkopie gespeichert: {0}', target.name), 7500)
        except Exception as exc:
            self.error(exc)

    def save_scan_field_template(self):
        session = self.current
        if not session:
            return
        try:
            fields = capture_scan_fields(session.doc)
            settings = self.favorite_settings
            templates = scan_form_templates(settings)
            name, ok = QInputDialog.getText(self, self.ui("Feldvorlage speichern"), self.ui("Name"), text=session.path.stem)
            name = name.strip()
            if not ok or not name:
                return
            if name in templates and QMessageBox.question(
                    self, self.ui("Feldvorlage ersetzen"), self.ui_format('„{0}“ ersetzen?', name),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            templates[name] = fields
            validate_scan_templates(templates)
            settings.setValue(SCAN_FORM_TEMPLATES, json.dumps(templates, ensure_ascii=False))
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                raise OSError("Die Feldvorlage konnte nicht dauerhaft gespeichert werden.")
            self.statusBar().showMessage(self.ui_format('Feldvorlage mit {0} Feld(ern) gespeichert.', len(fields)), 8500)
        except Exception as exc:
            self.error(exc)

    def use_scan_field_template(self):
        session = self.current
        if not session:
            return
        try:
            templates = scan_form_templates(self.favorite_settings)
            if not templates:
                raise ValueError("Speichere zuerst eine PDF mit ausfüllbaren Feldern als Feldvorlage.")
            name, ok = QInputDialog.getItem(self, self.ui("Feldvorlage anwenden"), self.ui("Vorlage"),
                                           sorted(templates, key=str.casefold), editable=False)
            if not ok:
                return
            fields = templates[name]
            check_scan_target(session.doc, fields)
            adjusted = self.preview_scan_field_template(session.doc, fields)
            if adjusted is None:
                return
            validate_scan_templates({name: adjusted})
            session.checkpoint("Scan-Feldvorlage anwenden")
            try:
                apply_scan_fields(session.doc, adjusted)
            except Exception:
                session.undo()
                raise
            self.changed()
            self.statusBar().showMessage(self.ui("Felder übernommen. Speichere eine PDF-Kopie für den Excel-Serienlauf."), 10000)
        except Exception as exc:
            self.error(exc)

    def scan_job_settings(self):
        return self.favorite_settings.value("scan/excel-job", {})

    def scan_sources(self):
        return self.favorite_settings.value("scan/excel-sources", {})

    def show_scan_sources(self):
        try:
            session = self.current
            if session is None:
                raise ValueError("Öffne zuerst eine fertige PDF aus der Excel-Scan-Zuordnung.")
            path = session.path.resolve()
            record = self.scan_sources().get(os.path.normcase(str(path)))
            if not record or digest_file(path) != record["output_digest"]:
                raise ValueError("Für diese Fassung der PDF ist hier keine Scan- und Excel-Zuordnung gespeichert.")
            self.show_scan_source_record(record)
        except (OSError, ValueError) as exc:
            self.error(exc)

    def show_scan_source_record(self, record):
        source, workbook = Path(record["scan"]), Path(record["workbook"])
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Quellen der fertigen PDF"))
        layout = QVBoxLayout(dialog)
        location = QLabel(self.ui_format('Originalscan: {0}\nExcel: {1}\nTabellenblatt: {2} · Zelle {3}', source, workbook, record['sheet'], record['cell']))
        location.setTextFormat(Qt.TextFormat.PlainText)
        location.setWordWrap(True)
        location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(location)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        scan_button = actions.addButton(self.ui("Originalscan öffnen"), QDialogButtonBox.ButtonRole.ActionRole)
        cell_button = actions.addButton(self.ui("Zur Excel-Zelle"), QDialogButtonBox.ButtonRole.ActionRole)
        actions.rejected.connect(dialog.reject)
        layout.addWidget(actions)

        def original():
            try:
                if digest_file(source) != record["scan_digest"]:
                    raise ValueError("Die Datei am ursprünglichen Ort wurde geändert.")
                dialog.accept()
                self.open_path(source)
            except (OSError, ValueError) as exc:
                self.error(self.ui_format('Originalscan kann nicht geöffnet werden. {0}', exc))

        scan_button.clicked.connect(original)
        cell_button.clicked.connect(lambda: self.show_scan_excel_cell(dialog, record, workbook))
        dialog.resize(580, 170)
        dialog.exec()

    def show_scan_excel_cell(self, parent, record, workbook):
        try:
            rows = read_form_sheet(workbook, record["sheet"])
            values = next((row for number, row, _ in rows if number == record["line"]), {})
            heading = record["key"]
            if rows.columns.get(heading, "") + str(record["line"]) != record["cell"] or values.get(heading) != record["value"]:
                raise ValueError(f"Die gespeicherte Zuordnung zu {record['sheet']} · {record['cell']} passt nicht mehr zur aktuellen Excel-Datei.")
            dialog = QDialog(parent)
            dialog.setWindowTitle(self.ui_format('Excel · {0} · {1}', record['sheet'], record['cell']))
            layout = QVBoxLayout(dialog)
            table = QTableWidget(1, len(rows.columns))
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setHorizontalHeaderLabels([f"{letter} · {name}" for name, letter in rows.columns.items()])
            table.setVerticalHeaderLabels([str(record["line"])])
            for column, name in enumerate(rows.columns):
                table.setItem(0, column, QTableWidgetItem(values.get(name, "")))
            table.setCurrentCell(0, list(rows.columns).index(heading))
            layout.addWidget(table)
            actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            open_book = actions.addButton(self.ui("Excel-Datei öffnen"), QDialogButtonBox.ButtonRole.ActionRole)
            actions.rejected.connect(dialog.reject)
            open_book.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(workbook))))
            layout.addWidget(actions)
            dialog.resize(700, 190)
            dialog.exec()
        except Exception as exc:
            self.error(self.ui_format('Excel-Zelle kann nicht angezeigt werden. {0}', exc))

    def pending_scan_job(self, drafts):
        job = self.scan_job_settings()
        if not job:
            return []
        done = self.favorite_settings.value("scan/excel-job-completed", {})
        pending = []
        for path in drafts:
            try:
                if done.get(str(path)) != list(file_signature(path)):
                    pending.append(path)
            except OSError:
                continue
        return pending

    def configure_inbox_scan_job(self):
        dialog = QMessageBox(self)
        dialog.setWindowTitle(self.ui("Excel-Scan-Auftrag"))
        dialog.setText(self.ui("Wähle eine Excel-Liste, die Kennung, eine Excel-Formularvorlage und einen Zielordner. "
                       "Der Auftrag verwendet offene Entwürfe aus dem Scan-Posteingang. "
                       "PDF-Kopien entstehen nach deiner Freigabe."))
        configure = dialog.addButton(self.ui("Auftrag einrichten"), QMessageBox.ButtonRole.AcceptRole)
        disable = None
        if self.scan_job_settings():
            disable = dialog.addButton(self.ui("Auftrag deaktivieren"), QMessageBox.ButtonRole.ActionRole)
        dialog.addButton(QMessageBox.StandardButton.Cancel)
        dialog.exec()
        if dialog.clickedButton() is configure:
            self.scan_excel_batch(configure_job=True)
        elif disable is not None and dialog.clickedButton() is disable:
            self.favorite_settings.remove("scan/excel-job")
            self.favorite_settings.sync()

    def run_inbox_scan_job(self):
        try:
            job = self.scan_job_settings()
            drafts = self.scan_drafts()
            paths = self.pending_scan_job(drafts)[-60:]
            if not paths:
                return
            workbook, folder = Path(job["workbook"]), Path(job["folder"])
            if not folder.is_dir():
                raise ValueError("Der Zielordner fehlt. Richte den Excel-Scan-Auftrag im Scan-Posteingang neu ein.")
            if folder.resolve() == self.inbox_folder().resolve():
                raise ValueError("Wähle einen Zielordner außerhalb des Scan-Posteingangs.")
            stamp = file_signature(workbook)
            rows = read_form_sheet(workbook, job["sheet"])
            if file_signature(workbook) != stamp:
                raise ValueError("Die Excel-Datei wurde beim Einlesen geändert.")
            if job["key"] not in rows.columns:
                raise ValueError("Die gespeicherte Kennungsspalte fehlt in Excel.")
            mapping = form_templates(self.favorite_settings).get(job["mapping"])
            if mapping is None:
                raise ValueError("Die gespeicherte Excel-Formularvorlage fehlt.")

            def remember(path, signature):
                done = self.favorite_settings.value("scan/excel-job-completed", {})
                done[str(path)] = list(signature)
                self.favorite_settings.setValue("scan/excel-job-completed", done)
                self.favorite_settings.sync()
                if self.favorite_settings.status() != QSettings.Status.NoError:
                    raise OSError("Der Fortschritt des Scan-Auftrags konnte nicht gespeichert werden.")

            self.review_scan_excel_batch(paths, workbook, stamp, rows, job["key"], job["label"], mapping, folder,
                                         job["sheet"], on_saved=remember)
        except Exception as exc:
            self.error(exc)

    def scan_excel_batch(self, *, configure_job=False):
        try:
            mappings = form_templates(self.favorite_settings)
            if not mappings:
                raise ValueError("Speichere zuerst eine Feldzuordnung unter „Excel-Formularvorlagen“.")
            if not configure_job:
                names, _ = QFileDialog.getOpenFileNames(self, self.ui("Scans für die Excel-Zuordnung auswählen"), "", "PDF (*.pdf)")
                if not names:
                    return
                paths = list(dict.fromkeys(Path(name).resolve() for name in names))
                if len(paths) > 60:
                    raise ValueError("Bitte höchstens 60 Scans auf einmal auswählen.")
            name, _ = QFileDialog.getOpenFileName(self, self.ui("Excel-Liste auswählen"), "", "Excel (*.xlsx)")
            if not name:
                return
            workbook = Path(name).resolve()
            stamp = file_signature(workbook)
            sheets = workbook_sheets(workbook)
            sheet = sheets[0]
            if len(sheets) > 1:
                sheet, ok = QInputDialog.getItem(self, self.ui("Excel-Liste"), self.ui("Tabellenblatt"), sheets, editable=False)
                if not ok:
                    return
            rows = read_form_sheet(workbook, sheet)
            if file_signature(workbook) != stamp:
                raise ValueError("Die Excel-Datei wurde beim Einlesen geändert.")
            headings = sorted(rows.columns, key=lambda heading: ("kundennummer" not in heading.casefold(), heading.casefold()))
            key, ok = QInputDialog.getItem(self, self.ui("Excel-Zeilen zuordnen"), self.ui("Excel-Spalte mit der Kennung"), headings, editable=False)
            if not ok:
                return
            label, ok = QInputDialog.getText(self, self.ui("Kennung im Scan"),
                                             self.ui("Gedruckte Bezeichnung vor der Kennung, z. B. Kundennummer. Leer sucht im ganzen Scan."),
                                             text=key)
            if not ok:
                return
            mapping, ok = QInputDialog.getItem(self, self.ui("Feldzuordnung"), self.ui("Excel-Formularvorlage"),
                                               sorted(mappings, key=str.casefold), editable=False)
            if not ok:
                return
            folder = QFileDialog.getExistingDirectory(self, self.ui("Zielordner für ausgefüllte PDF-Kopien wählen"), str(workbook.parent))
            if folder:
                if configure_job:
                    if Path(folder).resolve() == self.inbox_folder().resolve():
                        raise ValueError("Wähle einen Zielordner außerhalb des Scan-Posteingangs.")
                    job = dict(workbook=str(workbook), sheet=sheet, key=key, label=label.strip(), mapping=mapping,
                               folder=str(Path(folder).resolve()))
                    self.favorite_settings.setValue("scan/excel-job", job)
                    self.favorite_settings.sync()
                    if self.favorite_settings.status() != QSettings.Status.NoError:
                        raise OSError("Der Excel-Scan-Auftrag konnte nicht gespeichert werden.")
                else:
                    self.review_scan_excel_batch(paths, workbook, stamp, rows, key, label.strip(), mappings[mapping], Path(folder), sheet)
        except Exception as exc:
            self.error(exc)

    def review_scan_excel_batch(self, paths, workbook, workbook_stamp, rows, key, label, mapping, folder, sheet,
                                *, on_saved=None):
        index = scan_row_index(rows, key)
        if not index:
            raise ValueError("Die ausgewählte Excel-Spalte enthält keine Kennungen.")
        templates = scan_form_templates(self.favorite_settings)
        tessdata = Path(__file__).with_name("tessdata")
        details, chosen = {}, {}
        manual_paths = set()
        excerpts = {}
        fingerprints = {}
        row_values = {line: row for line, row, _ in rows}
        sources = self.scan_sources()

        def fill(document, plan):
            _, _, _, values, issues = plan
            if issues:
                raise ValueError(" · ".join(issues))
            fill_form(document, values)
            missing = missing_required_fields(document)
            if missing:
                raise ValueError("PDF-Pflichtfelder fehlen: " + ", ".join(name for _, _, name in missing))

        def inspect(path):
            try:
                stamp = file_signature(path)
                fingerprints[path] = digest_file(path)
                with pdf.open(path) as document:
                    if (not document.is_pdf or document.needs_pass or document.is_encrypted
                            or not document.permissions & pdf.PDF_PERM_FORM or document.get_sigflags() > 0):
                        raise ValueError("Bitte eine ungeschützte, unsignierte PDF verwenden.")
                    issue = ""
                    try:
                        text = read_scan_text(document, tessdata)
                        keys = scan_keys(text, index, label)
                        lines = text.splitlines()
                        hits = [number for number, line in enumerate(lines)
                                if (label and label.casefold() in line.casefold())
                                or any(key in line.casefold() for key in keys)]
                        excerpts[path] = ("\n\n".join("\n".join(lines[max(0, hit - 1):hit + 3]) for hit in hits[:5])
                                          if hits else text[:1600])
                    except (RuntimeError, ValueError) as exc:
                        keys, issue = [], str(exc)
                    added = []
                    if not any(list(page.widgets()) for page in document):
                        matches = match_scan_templates(document, templates)
                        if len(matches) != 1:
                            return (stamp, keys, {}, [], "Feldvorlage zuerst anwenden")
                        added = next(iter(matches.values()))
                        apply_scan_fields(document, added)
                    plans = {entry[0]: entry for entry in form_row_plan(document, mapping, rows, folder, path)}
                    candidates = [line for identifier in keys for line in index.get(identifier, [])]
                    if len(keys) == len(candidates) == 1:
                        plan = plans[candidates[0]]
                        try:
                            fill(document, plan)
                            chosen[path] = plan
                        except (RuntimeError, ValueError) as exc:
                            issue = str(exc)
                if file_signature(path) != stamp:
                    raise ValueError("Der Scan wurde beim Einlesen geändert.")
                return stamp, keys, plans, added, issue
            except (OSError, RuntimeError, ValueError) as exc:
                chosen.pop(path, None)
                fingerprints.pop(path, None)
                return None, [], {}, [], str(exc)

        outcomes = self.inspect_pdfs(paths, "Scans werden gelesen und mit Excel verglichen …", inspect)
        if len(outcomes) != len(paths):
            return
        details.update(outcomes)
        by_digest = Counter(fingerprints.values())
        by_key = Counter(identifier for path in paths for identifier in details[path][1])
        prior_bytes, prior_keys = {}, {}
        workbook_id = os.path.normcase(str(workbook.resolve()))
        for output, record in sources.items():
            prior_bytes[record["scan_digest"]] = output
            if (record["workbook_id"], record["sheet"], record["key"]) == (workbook_id, sheet, key):
                for identifier in record["identifiers"]:
                    prior_keys[identifier] = output

        duplicate_notes, previous = {}, {}
        for path in paths:
            fingerprint, identifiers = fingerprints.get(path), details[path][1]
            if fingerprint in prior_bytes:
                previous[path] = prior_bytes[fingerprint]
                duplicate_notes[path] = "Datei bereits verarbeitet"
            elif by_digest[fingerprint] > 1:
                duplicate_notes[path] = "Dateiidentischer Scan im Stapel"
            elif output := next((prior_keys[item] for item in identifiers if item in prior_keys), None):
                previous[path] = output
                duplicate_notes[path] = "Mögliche Dublette · Kennung bereits verarbeitet"
            elif any(by_key[item] > 1 for item in identifiers):
                duplicate_notes[path] = "Mögliche Dublette · Kennung mehrfach im Stapel"
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Zuordnung von Scans und Excel-Zeilen prüfen"))
        dialog.resize(960, 520)
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui_format('Schlüsselspalte: {0}. Eindeutige Zuordnungen sind vorausgewählt. Prüfe unklare Treffer und Dubletten vor der Freigabe. Dubletten sind zunächst abgewählt.', key))
        info.setWordWrap(True)
        layout.addWidget(info)
        table = QTableWidget(len(paths), 6)
        table.setHorizontalHeaderLabels([self.ui("Speichern"), self.ui("Scan"), self.ui("Gelesene Kennung"), self.ui("Excel-Zeile"), self.ui("Ergebnis"), self.ui("Zieldatei")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table)
        notice = QLabel()
        notice.setWordWrap(True)
        layout.addWidget(notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        manual = buttons.addButton(self.ui("Excel-Zeile zuordnen"), QDialogButtonBox.ButtonRole.ActionRole)
        preview = buttons.addButton(self.ui("Ausgefüllte PDF ansehen"), QDialogButtonBox.ButtonRole.ActionRole)
        earlier = buttons.addButton(self.ui("Bisherige PDF öffnen"), QDialogButtonBox.ButtonRole.ActionRole)
        export = buttons.addButton(self.ui("Zuordnungsprotokoll speichern"), QDialogButtonBox.ButtonRole.ActionRole)
        save = buttons.addButton(self.ui("Auswahl als PDF-Kopien speichern"), QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(buttons)

        def set_row(row, message, checked=False):
            path = paths[row]
            plan = chosen.get(path)
            mark = QTableWidgetItem()
            if plan is None:
                mark.setFlags(mark.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            mark.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            table.setItem(row, 0, mark)
            message = self.ui(message)
            if path in duplicate_notes:
                message = f"{self.ui(duplicate_notes[path])} · {message}"
            for column, value in enumerate((path.name, ", ".join(details[path][1]), str(plan[0]) if plan else "",
                                             message, plan[1] if plan else ""), 1):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                table.setItem(row, column, item)

        def conflicts(selected_paths):
            lines = Counter(chosen[path][0] for path in selected_paths)
            names = Counter(chosen[path][1].casefold() for path in selected_paths)
            scans = Counter(fingerprints[path] for path in selected_paths)
            return {path for path in selected_paths if lines[chosen[path][0]] > 1
                    or names[chosen[path][1].casefold()] > 1 or scans[fingerprints[path]] > 1}

        initial_conflicts = conflicts(chosen)
        for row, path in enumerate(paths):
            _, keys, _, _, issue = details[path]
            count = sum(len(index.get(identifier, [])) for identifier in keys)
            if path in initial_conflicts:
                message = "Excel-Zeile oder Zielname mehrfach zugeordnet"
            elif path in chosen:
                message = "Eindeutig zugeordnet"
            else:
                message = issue or ("Mehrere Kennungen oder Excel-Zeilen" if len(keys) > 1 or count > 1
                                    else "Keine passende Excel-Zeile erkannt")
            set_row(row, message, path in chosen and path not in initial_conflicts and path not in duplicate_notes)

        def selection():
            return [path for row, path in enumerate(paths) if path in chosen
                    and table.item(row, 0).checkState() == Qt.CheckState.Checked]

        def export_assignments(parent, saved=None):
            selected_paths = set(selection())
            clashes = conflicts(selected_paths)
            outcomes = dict(saved or ())
            entries = []
            for row, path in enumerate(paths):
                plan = chosen.get(path)
                reason = ""
                if path in outcomes:
                    reason = outcomes[path]
                    status = "Speichern fehlgeschlagen" if reason else "Gespeichert"
                elif path in clashes:
                    status, reason = "Übersprungen", "Excel-Zeile, Zieldatei oder Scan mehrfach ausgewählt"
                elif path in selected_paths:
                    status = "Ausgewählt" if saved is None else "Übersprungen"
                    reason = "" if saved is None else "Verarbeitung abgebrochen"
                else:
                    status = "Übersprungen"
                    reason = table.item(row, 4).text()
                    if plan and path not in duplicate_notes and (path in manual_paths or path not in initial_conflicts):
                        reason = "Nicht ausgewählt"
                line = plan[0] if plan else None
                method = ""
                if plan:
                    method = "Von Hand bestätigt" if path in manual_paths else "Automatisch erkannt"
                entries.append((str(path), ", ".join(details[path][1]), str(workbook), sheet,
                                f"{rows.columns[key]}{line}" if plan else "",
                                row_values[line].get(key, "") if plan else "", self.ui(method),
                                str(plan[2]) if plan else "", self.ui(status), self.ui(reason)))
            name, _ = QFileDialog.getSaveFileName(parent, self.ui("Zuordnungsprotokoll speichern"),
                                                 str(folder / "Zuordnungsprotokoll.xlsx"), "Excel (*.xlsx)")
            if not name:
                return
            try:
                if Path(name).resolve() == workbook.resolve():
                    raise ValueError("Wähle einen anderen Namen, damit die Excel-Quelldatei erhalten bleibt.")
                self.save_workbook(name, lambda target: export_linked_sheet(
                    entries, target, "Zuordnung",
                    self.ui_columns(("Originalscan", "Gelesene Kennung", "Excel-Datei", "Tabellenblatt", "Excel-Zelle",
                                     "Excel-Kennung", "Zuordnung", "Ziel-PDF", "Status", "Grund")),
                    (42, 20, 42, 20, 15, 20, 24, 42, 26, 58), source_column=1))
            except Exception as exc:
                self.error(exc)

        def refresh(*_):
            row = table.currentRow()
            current = paths[row] if row >= 0 else None
            manual.setEnabled(current is not None and bool(details[current][2]))
            preview.setEnabled(current in chosen)
            earlier.setEnabled(current in previous)
            selected = selection()
            clash = conflicts(selected)
            notice.setText("Excel-Zeile, Zieldatei und dateiidentischer Scan dürfen nur einmal ausgewählt sein." if clash else "")
            save.setEnabled(bool(selected) and not clash)

        def filled(path, plan):
            stamp, _, _, added, _ = details[path]
            if file_signature(path) != stamp:
                raise ValueError("Der Scan wurde geändert. Starte die Prüfung erneut.")
            document = pdf.open(path)
            try:
                if added:
                    apply_scan_fields(document, added)
                fill(document, plan)
                return document
            except Exception:
                document.close()
                raise

        def assign(row, *_):
            if row < 0:
                return
            path = paths[row]
            plans = details[path][2]
            if not plans:
                return
            choice = QDialog(dialog)
            choice.setWindowTitle(self.ui_format('Excel-Zeile zuordnen · {0}', path.name))
            choice.resize(820, 420)
            choice_layout = QVBoxLayout(choice)
            panels = QHBoxLayout()
            choice_layout.addLayout(panels)
            scan_panel, excel_panel = QVBoxLayout(), QVBoxLayout()
            panels.addLayout(scan_panel, 1)
            panels.addLayout(excel_panel, 1)
            scan_panel.addWidget(QLabel(self.ui("Textausschnitt aus dem Scan")))
            excerpt = QPlainTextEdit(excerpts.get(path) or "Kein lesbarer Ausschnitt verfügbar.")
            excerpt.setReadOnly(True)
            scan_panel.addWidget(excerpt)
            excel_panel.addWidget(QLabel(self.ui_format('Excel · {0}', sheet)))
            candidates = QComboBox()
            excel_panel.addWidget(candidates)
            values = QPlainTextEdit()
            values.setReadOnly(True)
            excel_panel.addWidget(values)
            recognized = set(details[path][1])
            preferred = {line for identifier in recognized for line in index.get(identifier, [])}
            for line in sorted(plans, key=lambda line: (line not in preferred, line)):
                candidates.addItem(f"Zeile {line} · {row_values[line].get(key, '')}", line)
            if path in chosen:
                candidates.setCurrentIndex(candidates.findData(chosen[path][0]))

            def show_values():
                line = candidates.currentData()
                address = f"{rows.columns[key]}{line}"
                values.setPlainText("\n".join([f"Kennung in {address}", "",
                                                *(f"{name} · {value}" for name, value in row_values[line].items()),
                                                *plans[line][4]]))

            candidates.currentIndexChanged.connect(show_values)
            show_values()
            actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
            actions.addButton(self.ui("Zuordnung übernehmen"), QDialogButtonBox.ButtonRole.AcceptRole)
            actions.accepted.connect(choice.accept)
            actions.rejected.connect(choice.reject)
            choice_layout.addWidget(actions)
            if choice.exec() != QDialog.DialogCode.Accepted:
                return
            plan = plans[candidates.currentData()]
            try:
                with filled(path, plan):
                    pass
                chosen[path] = plan
                manual_paths.add(path)
                set_row(row, "Von Hand bestätigt", path not in duplicate_notes)
                refresh()
            except Exception as exc:
                self.error(exc)

        def show_preview():
            path = paths[table.currentRow()]
            try:
                with filled(path, chosen[path]) as document:
                    self.preview_send(document, f"Ausgefüllt aus Excel-Zeile {chosen[path][0]}.", "PDF-Kopie ansehen", review_only=True)
            except Exception as exc:
                self.error(exc)

        table.cellDoubleClicked.connect(assign)
        table.currentCellChanged.connect(refresh)
        table.itemChanged.connect(refresh)
        manual.clicked.connect(lambda: assign(table.currentRow()))
        preview.clicked.connect(show_preview)
        def open_previous():
            path = previous[paths[table.currentRow()]]
            try:
                if digest_file(Path(path)) != sources[path]["output_digest"]:
                    raise ValueError("Die bisherige PDF wurde am gespeicherten Ort geändert.")
                dialog.reject()
                self.open_path(path)
            except (OSError, ValueError) as exc:
                self.error(exc)

        earlier.clicked.connect(open_previous)
        export.clicked.connect(lambda: export_assignments(dialog))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        table.setCurrentCell(0, 1)
        refresh()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = selection()
        if conflicts(selected):
            raise ValueError("Die Auswahl enthält doppelte Excel-Zeilen, Zielnamen oder dateiidentische Scans.")
        if file_signature(workbook) != workbook_stamp:
            raise ValueError("Die Excel-Datei wurde geändert. Starte die Prüfung erneut.")

        progress_errors = []

        def store(path):
            plan = chosen[path]
            target = plan[2]
            try:
                with filled(path, plan) as document, tempfile.TemporaryDirectory(dir=folder) as work:
                    candidate = Path(work) / target.name
                    save_copy(document, candidate)
                    output_digest = digest_file(candidate)
                    if file_signature(path) != details[path][0] or file_signature(workbook) != workbook_stamp:
                        raise ValueError("Scan oder Excel-Datei wurde beim Speichern geändert.")
                    if os.name == "nt":
                        candidate.rename(target)
                    else:
                        os.link(candidate, target)
            except FileExistsError:
                return "Zieldatei existiert bereits."
            except Exception as exc:
                return str(exc)
            line = plan[0]
            target_id = os.path.normcase(str(target.resolve()))
            sources[target_id] = dict(scan=str(path.resolve()), scan_digest=fingerprints[path], workbook=str(workbook),
                                      workbook_id=workbook_id, sheet=sheet, key=key, line=line, cell=f"{rows.columns[key]}{line}",
                                      value=row_values[line].get(key, ""), identifiers=details[path][1],
                                      output_digest=output_digest)
            self.favorite_settings.setValue("scan/excel-sources", sources)
            self.favorite_settings.sync()
            if self.favorite_settings.status() != QSettings.Status.NoError:
                progress_errors.append(f"{path.name}: Die Quellenverknüpfung konnte nicht gespeichert werden.")
            if on_saved is not None:
                try:
                    on_saved(path, details[path][0])
                except OSError as exc:
                    progress_errors.append(f"{path.name}: {exc}")
            return ""

        saved = self.inspect_pdfs(selected, "Ausgefüllte Scan-Kopien werden gespeichert …", store)
        report = QMessageBox(self)
        report.setWindowTitle(self.ui("Scans mit Excel-Zeilen füllen"))
        report.setText(self.ui_format('{0} von {1} gewählten PDF-Kopien gespeichert.', sum((not issue for _, issue in saved)), len(selected)))
        failures = [f"{path.name}: {issue}" for path, issue in saved if issue] + progress_errors
        if failures:
            report.setDetailedText("\n".join(failures))
        report.addButton(QMessageBox.StandardButton.Close)
        export_result = report.addButton(self.ui("Zuordnungsprotokoll speichern"), QMessageBox.ButtonRole.ActionRole)
        report.exec()
        if report.clickedButton() is export_result:
            export_assignments(self, saved)

    def scan_field_batch(self):
        try:
            templates = scan_form_templates(self.favorite_settings)
            if not templates:
                raise ValueError("Speichere zuerst mindestens eine Scan-Feldvorlage.")
            names, _ = QFileDialog.getOpenFileNames(self, self.ui("Scans für Feldvorlagen auswählen"), "", "PDF (*.pdf)")
            if not names:
                return
            paths = list(dict.fromkeys(Path(name).resolve() for name in names))
            if len(paths) > 60:
                raise ValueError("Bitte höchstens 60 Scans pro Stapel auswählen.")
            folder = QFileDialog.getExistingDirectory(self, self.ui("Zielordner für ausfüllbare Scan-Kopien wählen"),
                                                       str(paths[0].parent))
            if folder:
                self.review_scan_field_batch(paths, Path(folder), templates)
        except Exception as exc:
            self.error(exc)

    def review_scan_field_batch(self, paths, folder, templates):
        targets = {path: folder / f"{path.stem} - ausfüllbar.pdf" for path in paths}
        counts = Counter(target.name.casefold() for target in targets.values())

        def inspect(path):
            target = targets[path]
            if counts[target.name.casefold()] > 1 or target.exists() or target.is_symlink():
                return None, {}, "Namenskonflikt im Zielordner"
            try:
                stamp = file_signature(path)
                with pdf.open(path) as document:
                    if document.needs_pass or not document.is_pdf or document.get_sigflags() > 0:
                        return None, {}, "Bitte eine ungeschützte, unsignierte PDF verwenden"
                    matches = match_scan_templates(document, templates)
                if file_signature(path) != stamp:
                    return None, {}, "Der Scan wurde beim Einlesen geändert"
                return stamp, matches, ""
            except (OSError, RuntimeError, ValueError) as exc:
                return None, {}, str(exc)

        results = self.inspect_pdfs(paths, "Scan-Stapel wird mit Feldvorlagen verglichen …", inspect)
        if len(results) != len(paths):
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Feldvorlagen im Scan-Stapel prüfen"))
        dialog.resize(900, 500)
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Nur eindeutige Treffer sind vorausgewählt. Mit Doppelklick prüfst du die Positionen auf der PDF "
                      "oder wählst bei einem unklaren Treffer eine Vorlage."))
        info.setWordWrap(True)
        layout.addWidget(info)
        table = QTableWidget(len(paths), 5)
        table.setHorizontalHeaderLabels([self.ui("Speichern"), self.ui("Scan"), self.ui("Vorlage"), self.ui("Ergebnis"), self.ui("Zieldatei")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate((80, 170, 145, 240)):
            table.setColumnWidth(column, width)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        preview = buttons.addButton(self.ui("Vorlage wählen oder prüfen"), QDialogButtonBox.ButtonRole.ActionRole)
        save = buttons.addButton(self.ui("Auswahl als PDF-Kopien speichern"), QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(buttons)
        chosen = {}

        def set_row(row, name, detail, enabled):
            path, _ = results[row]
            mark = QTableWidgetItem()
            mark.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
            if not enabled:
                mark.setFlags(mark.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            table.setItem(row, 0, mark)
            for col, value in enumerate((path.name, name, detail, targets[path].name), 1):
                item = QTableWidgetItem(value)
                item.setToolTip(str(path) if col == 1 else value)
                table.setItem(row, col, item)

        for row, (path, (stamp, matches, issue)) in enumerate(results):
            if len(matches) == 1:
                name, fields = next(iter(matches.items()))
                chosen[path] = name, fields, False
                set_row(row, name, "Eindeutiger Treffer", True)
            else:
                state = "Mehrere Vorlagen passen" if matches else "Keine eindeutige Vorlage gefunden"
                set_row(row, "", issue or state, False)

        def selected():
            return [path for row, (path, _) in enumerate(results) if path in chosen
                    and table.item(row, 0).checkState() == Qt.CheckState.Checked]

        def refresh(*_):
            row = table.currentRow()
            preview.setEnabled(row >= 0 and results[row][1][0] is not None)
            save.setEnabled(bool(selected()))

        def choose(row, *_):
            if row < 0:
                return
            path, (stamp, matches, _) = results[row]
            if stamp is None:
                return
            options = list(dict.fromkeys([*matches, *sorted(templates, key=str.casefold)]))
            name, initial, manual = chosen.get(path, (options[0], None, False))
            name, ok = QInputDialog.getItem(dialog, self.ui("Feldvorlage für Scan"), path.name, options,
                                           current=options.index(name), editable=False)
            if not ok:
                return
            try:
                if file_signature(path) != stamp:
                    raise ValueError("Der Scan wurde geändert. Starte die Stapelprüfung erneut.")
                with pdf.open(path) as document:
                    fields = templates[name]
                    check_scan_target(document, fields)
                    previous = chosen.get(path)
                    adjusted = self.preview_scan_field_template(
                        document, fields, initial=initial if manual and previous[0] == name else None)
                if adjusted is not None:
                    validate_scan_templates({name: adjusted})
                    chosen[path] = name, adjusted, True
                    set_row(row, name, "In Vorschau bestätigt", True)
                    refresh()
            except Exception as exc:
                self.error(exc)

        table.cellDoubleClicked.connect(choose)
        table.currentCellChanged.connect(refresh)
        table.itemChanged.connect(refresh)
        preview.clicked.connect(lambda: choose(table.currentRow()))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        table.setCurrentCell(0, 1)
        refresh()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        stamps = {path: values[0] for path, values in results}

        def store(path):
            target = targets[path]
            try:
                if file_signature(path) != stamps[path]:
                    raise ValueError("Der Scan wurde geändert.")
                with pdf.open(path) as document, tempfile.TemporaryDirectory(dir=folder) as work:
                    candidate = Path(work) / target.name
                    apply_scan_fields(document, chosen[path][1])
                    save_copy(document, candidate)
                    if file_signature(path) != stamps[path]:
                        raise ValueError("Der Scan wurde beim Speichern geändert.")
                    if os.name == "nt":
                        candidate.rename(target)
                    else:
                        os.link(candidate, target)
                return ""
            except FileExistsError:
                return "Zieldatei existiert bereits."
            except Exception as exc:
                return str(exc)

        selected_paths = selected()
        saved = self.inspect_pdfs(selected_paths, "Ausfüllbare Scan-Kopien werden gespeichert …", store)
        report = QMessageBox(self)
        report.setWindowTitle(self.ui("Scan-Stapel mit Feldvorlagen"))
        report.setText(self.ui_format('{0} von {1} gewählten Kopien gespeichert.', sum((not issue for _, issue in saved)), len(selected_paths)))
        failures = [f"{path.name}: {issue}" for path, issue in saved if issue]
        if failures:
            report.setDetailedText("\n".join(failures))
        report.exec()

    def set_scan_template_anchors(self):
        session = self.current
        if not session:
            return
        try:
            templates = scan_form_templates(self.favorite_settings)
            if not templates:
                raise ValueError("Speichere zuerst eine Feldvorlage und öffne den passenden Referenzscan.")
            name, ok = QInputDialog.getItem(self, self.ui("Ausrichtpunkte speichern"), self.ui("Feldvorlage zum Referenzscan"),
                                           sorted(templates, key=str.casefold), editable=False)
            if not ok:
                return
            if any(field["page"] >= len(session.doc) for field in templates[name]):
                raise ValueError("Der Referenzscan hat zu wenige Seiten für diese Feldvorlage.")
            adjusted = self.preview_scan_field_template(session.doc, templates[name], capture=True)
            if adjusted is None:
                return
            templates[name] = adjusted
            validate_scan_templates(templates)
            self.favorite_settings.setValue(SCAN_FORM_TEMPLATES, json.dumps(templates, ensure_ascii=False))
            self.favorite_settings.sync()
            if self.favorite_settings.status() != QSettings.Status.NoError:
                raise OSError("Die Ausrichtpunkte konnten nicht dauerhaft gespeichert werden.")
            self.statusBar().showMessage(self.ui("Ausrichtpunkte der Feldvorlage gespeichert."), 8500)
        except Exception as exc:
            self.error(exc)

    def preview_scan_field_template(self, doc, template, capture=False, initial=None):
        fields = [{**field, "box": field["box"][:]} for field in (initial or template)]
        dialog = QDialog(self)
        dialog.setWindowTitle("Ausrichtpunkte im Referenzscan setzen" if capture else "Feldvorlage auf dem Scan ausrichten")
        dialog.resize(960, 740)
        layout = QVBoxLayout(dialog)
        hint = QLabel("Wähle zwei markante, weit auseinanderliegende Druckpunkte. "
                      "Am besten eignen sich unterschiedliche Ecken oder Buchstaben."
                      if capture else "Prüfe den Ausrichtungsvorschlag. Felder lassen sich weiterhin einzeln ziehen.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        pages = QComboBox()
        page_numbers = sorted({field["page"] for field in fields})
        for index in page_numbers:
            pages.addItem(f"Seite {index + 1}", index)
        layout.addWidget(pages)
        split = QSplitter()
        sidebar = QWidget()
        side_layout = QVBoxLayout(sidebar)
        listing = QListWidget()
        side_layout.addWidget(listing)
        samples = [QLabel(), QLabel()]
        for sample in samples:
            side_layout.addWidget(sample)
        split.addWidget(sidebar)
        scroll = QScrollArea()
        scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)

        def select(index):
            for row in range(listing.count()):
                if listing.item(row).data(Qt.ItemDataRole.UserRole) == index:
                    listing.setCurrentRow(row)
                    break

        image = ScanFieldPreview(fields, select)
        image.allow_drag = not capture
        scroll.setWidget(image)
        split.addWidget(scroll)
        split.setStretchFactor(1, 4)
        layout.addWidget(split, 1)
        required = QCheckBox(self.ui("Ausgewähltes Feld ist ein Pflichtfeld"))
        layout.addWidget(required)
        required.setVisible(not capture)
        status = QLabel()
        status.setWordWrap(True)
        layout.addWidget(status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Ausrichtpunkte speichern" if capture else "Felder übernehmen")
        reset = buttons.addButton("Ausrichtpunkte dieser Seite entfernen" if capture else "Positionen zurücksetzen",
                                  QDialogButtonBox.ButtonRole.ActionRole)
        manual = buttons.addButton("Zwei Punkte setzen" if capture else "Zwei Punkte von Hand setzen",
                                   QDialogButtonBox.ButtonRole.ActionRole)
        auto = buttons.addButton(self.ui("Automatisch ausrichten"), QDialogButtonBox.ButtonRole.ActionRole)
        auto.setVisible(not capture)
        layout.addWidget(buttons)
        reference = {field["page"]: field["anchors"] for field in template if "anchors" in field}
        markers, messages = {}, {}
        first_visit = {field["page"] for field in initial} if initial else set()

        def finish_pick():
            image.pick = None
            image.setCursor(Qt.CursorShape.OpenHandCursor if image.allow_drag else Qt.CursorShape.ArrowCursor)

        def show_samples():
            current = reference.get(image.page, [])
            for index, sample in enumerate(samples):
                sample.setVisible(index < len(current))
                if index < len(current):
                    raw = bytes.fromhex(current[index]["patch"])
                    patch = QImage(raw, 11, 11, 11, QImage.Format.Format_Grayscale8).copy()
                    sample.setPixmap(QPixmap.fromImage(patch).scaled(88, 88))
                    sample.setToolTip(self.ui_format('Referenz für Punkt {0}', index + 1))

        def align(points, boxes=None):
            index = image.page
            before = [field for field in template if field["page"] == index]
            after = [field for field in fields if field["page"] == index]
            page = doc[index].rect
            if boxes is None:
                boxes = aligned_boxes(before, reference[index], points, page.width / page.height)
            for field, box in zip(after, boxes):
                field["box"] = box
            markers[index] = points
            image.anchors = points
            image.update()

        def auto_align():
            finish_pick()
            index = image.page
            try:
                before = [field for field in template if field["page"] == index]
                boxes, points = detect_scan_page(doc[index], before, reference[index])
                align(points, boxes)
                messages[index] = "Automatisch ausgerichtet. Prüfe den Vorschlag vor dem Übernehmen."
            except (RuntimeError, ValueError) as exc:
                messages[index] = f"{exc} Du kannst die Punkte von Hand setzen."
            status.setText(messages[index])

        def start_pick():
            finish_pick()
            index = image.page
            points, patches = [], []
            try:
                raster = anchor_image(doc[index]) if capture else None
            except (RuntimeError, ValueError) as exc:
                status.setText(str(exc))
                return
            image.anchors = []
            image.update()
            status.setText("Klicke auf Punkt 1." if capture else "Klicke auf die Stelle, die Punkt 1 im Referenzscan entspricht.")

            def picked(point):
                try:
                    if capture:
                        anchor = capture_anchor(raster, point)
                        patches.append(anchor)
                        point = anchor["point"]
                    points.append(point)
                    if len(points) == 2:
                        if capture:
                            rect = doc[index].rect
                            aligned_boxes([], patches, points, rect.width / rect.height)
                            reference[index] = patches[:]
                            messages[index] = "Zwei Ausrichtpunkte gespeichert. Du kannst zur nächsten Seite wechseln."
                            show_samples()
                        else:
                            align(points)
                            messages[index] = "Nach den manuell gesetzten Punkten ausgerichtet."
                        markers[index] = points[:]
                        finish_pick()
                        status.setText(messages[index])
                    else:
                        status.setText(self.ui("Klicke jetzt auf Punkt 2."))
                    image.anchors = points[:]
                    image.update()
                except ValueError as exc:
                    if len(points) == 2:
                        points.pop()
                        if capture:
                            patches.pop()
                    status.setText(self.ui_format('{0} Setze den Punkt erneut.', exc))

            image.pick = picked
            image.setCursor(Qt.CursorShape.CrossCursor)

        def show_field():
            item = listing.currentItem()
            image.selected = item.data(Qt.ItemDataRole.UserRole) if item else None
            required.blockSignals(True)
            required.setEnabled(image.selected is not None)
            required.setChecked(image.selected is not None and fields[image.selected]["required"])
            required.blockSignals(False)
            image.update()

        def show_page():
            image.page = pages.currentData()
            image.drag = None
            finish_pick()
            page = doc[image.page]
            rendered = pixmap(page, min(640 / page.rect.width, 710 / page.rect.height))
            image.setPixmap(rendered)
            image.resize(rendered.size())
            listing.clear()
            for index, field in enumerate(fields):
                if field["page"] == image.page:
                    item = QListWidgetItem(field["name"])
                    item.setToolTip(field["kind"])
                    item.setData(Qt.ItemDataRole.UserRole, index)
                    listing.addItem(item)
            listing.setCurrentRow(0)
            has_reference = image.page in reference
            show_samples()
            auto.setEnabled(has_reference)
            manual.setEnabled(capture or has_reference)
            image.anchors = markers.get(image.page, [anchor["point"] for anchor in reference.get(image.page, [])] if capture else [])
            status.setText(messages.get(image.page, "Zwei Punkte für diese Seite setzen." if capture else
                                        "Für diese Seite sind keine Ausrichtpunkte gespeichert. Du kannst die Felder einzeln ziehen."))
            if not capture and has_reference and image.page not in first_visit:
                first_visit.add(image.page)
                auto_align()

        def reset_page():
            finish_pick()
            if capture:
                reference.pop(image.page, None)
                show_samples()
            for field, initial in zip(fields, template):
                if field["page"] == image.page:
                    field["box"] = initial["box"][:]
            markers.pop(image.page, None)
            image.anchors = []
            messages[image.page] = "Ausrichtpunkte entfernt." if capture else "Ursprüngliche Feldpositionen wiederhergestellt."
            status.setText(messages[image.page])
            image.update()

        def set_required(enabled):
            if image.selected is not None:
                fields[image.selected]["required"] = enabled

        listing.currentRowChanged.connect(show_field)
        pages.currentIndexChanged.connect(show_page)
        required.toggled.connect(set_required)
        reset.clicked.connect(reset_page)
        auto.clicked.connect(auto_align)
        manual.clicked.connect(start_pick)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        show_page()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        if capture:
            for field in fields:
                field.pop("anchors", None)
            for index, anchors in reference.items():
                next(field for field in fields if field["page"] == index)["anchors"] = anchors
        return fields

    def suggest_fields(self):
        session = self.current
        if not session:
            return
        try:
            candidates = [(page.number, rect, kind) for page in session.doc
                          for kind, rect in form_candidates(page)]
            if not candidates:
                QMessageBox.information(self, self.ui("Formular-Assistent"), self.ui("Keine passenden Feldumrisse gefunden."))
                return
            review = self.review_candidates("Formular-Assistent", session.doc, candidates,
                                            "Prüfe Kästchen und Linien in der Vorschau und markiere die gewünschten Felder.")
            if not review or not review[0]:
                return
            session.checkpoint("Formularfelder übernehmen")
            try:
                for index, rect, kind in review[0]:
                    add_suggested_field(session.doc[index], kind, rect)
            except Exception:
                session.undo()
                raise
            self.changed()
        except Exception as exc:
            self.error(exc)

    def create_field(self, page, rect):
        if rect.width < 15 or rect.height < 9:
            raise ValueError("Bitte einen größeren Bereich für das Formularfeld aufziehen.")
        types = {"Textfeld": pdf.PDF_WIDGET_TYPE_TEXT, "Kontrollkästchen": pdf.PDF_WIDGET_TYPE_CHECKBOX,
                 "Dropdown": pdf.PDF_WIDGET_TYPE_COMBOBOX}
        kind, ok = QInputDialog.getItem(self, self.ui("Formularfeld erstellen"), self.ui("Feldtyp"), list(types), editable=False)
        if not ok:
            return False
        name, ok = QInputDialog.getText(self, self.ui("Formularfeld erstellen"), self.ui("Eindeutiger Feldname"))
        if not ok or not name.strip():
            return False
        session = self.current
        if any(field.field_name == name.strip() for item in session.doc for field in item.widgets()):
            raise ValueError("Dieser Feldname ist bereits vergeben.")
        widget = pdf.Widget()
        widget.rect, widget.field_name, widget.field_type = rect, name.strip(), types[kind]
        widget.field_border_color = (0.20, 0.42, 0.64)
        widget.field_border_width = 1
        if kind == "Dropdown":
            values, ok = QInputDialog.getMultiLineText(self, "Dropdown", "Eine Auswahlmöglichkeit pro Zeile")
            if not ok:
                return False
            options = list(dict.fromkeys(value.strip() for value in values.splitlines() if value.strip()))
            if not options:
                raise ValueError("Bitte mindestens eine Auswahlmöglichkeit eingeben.")
            widget.choice_values = options
            widget.field_value = options[0]
        session.checkpoint("Formularfeld erstellen")
        try:
            page.add_widget(widget)
        except Exception:
            session.undo()
            raise
        return True

    def styled_text(self, page, point, target=None):
        dialog = QDialog(self)
        dialog.setWindowTitle("Text formatieren" if target else "Text einfügen")
        form = QFormLayout(dialog)
        value = QPlainTextEdit(target["text"] if target else "")
        value.setMaximumHeight(140)
        form.addRow(self.ui("Text"), value)
        families = {"Helvetica": "helv", "Helvetica fett": "hebo", "Times": "tiro", "Courier": "cour"}
        family = QComboBox()
        family.addItems(families)
        form.addRow(self.ui("Schrift"), family)
        size = QSpinBox()
        size.setRange(5, 96)
        size.setValue(round(target["size"]) if target else 12)
        form.addRow(self.ui("Größe"), size)
        colors = {"Schwarz": (0, 0, 0), "Blau": (0.06, 0.34, 0.66), "Rot": (0.7, 0.08, 0.13)}
        color = QComboBox()
        color.addItems(colors)
        form.addRow(self.ui("Farbe"), color)
        dimensions = []
        custom = None
        if target is None or "paragraph" in target:
            custom = QCheckBox(self.ui("Position und Textrahmen in Millimetern einstellen"))
            form.addRow(custom)
            visible = page.rect * page.derotation_matrix
            box = pdf.Rect(target["bbox"]) if target else pdf.Rect(point, visible.br - pdf.Point(10, 10))
            box = box * page.rotation_matrix
            for label, initial in (("Von links", box.x0), ("Von oben", box.y0),
                                   ("Rahmenbreite", box.width), ("Rahmenhöhe", box.height)):
                field = QDoubleSpinBox()
                field.setRange(0, 2000)
                field.setDecimals(2)
                field.setSuffix(" mm")
                field.setValue(initial / POINTS_PER_MM)
                field.setEnabled(False)
                custom.toggled.connect(field.setEnabled)
                form.addRow(label, field)
                dimensions.append(field)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        text = value.toPlainText().strip()
        if not text:
            return False
        try:
            text.encode("cp1252")
        except UnicodeEncodeError as exc:
            raise ValueError("Die gewählte Standardschrift unterstützt einige Zeichen nicht.") from exc
        name, points, ink = families[family.currentText()], size.value(), colors[color.currentText()]
        bounds = None
        if custom is not None and custom.isChecked():
            x, y, width, height = [field.value() * POINTS_PER_MM for field in dimensions]
            box = pdf.Rect(x, y, x + width, y + height)
            if box.is_empty or not page.rect.contains(box):
                raise ValueError("Der Textrahmen muss vollständig auf der Seite liegen.")
            bounds = box * page.derotation_matrix
        session = self.current
        session.checkpoint("Text formatieren")
        try:
            if target and "paragraph" in target:
                replace_paragraph(page, target, text, (name, points, ink), bounds)
            elif target:
                if "\n" in text:
                    raise ValueError("Bei bestehendem Text kann jeweils ein Abschnitt in einer Zeile formatiert werden.")
                replace_span(page, target, text, style=(name, points, ink))
            else:
                area = page.rect * page.derotation_matrix
                box = bounds if bounds is not None else pdf.Rect(point.x, point.y, area.x1 - 10, area.y1 - 10)
                if box.is_empty or page.insert_textbox(box, text, fontsize=points, fontname=name, color=ink) < 0:
                    raise ValueError("Der Text passt an dieser Stelle nicht auf die Seite.")
        except Exception:
            session.undo()
            raise
        return True

    def export_office(self, excel=False, layout=False):
        session = self.current
        if not session:
            return
        if session.doc.needs_pass:
            self.error(self.ui("Office-Export ist für passwortgeschützte PDFs deaktiviert."))
            return
        extension = ".xlsx" if excel else ".docx"
        label = "Excel" if excel else "Word"
        target, _ = QFileDialog.getSaveFileName(self, self.ui_format('Nach {0} exportieren', label),
                                                str(session.path.with_suffix(extension)), f"{label} (*{extension})")
        if not target:
            return
        path = Path(target if target.lower().endswith(extension) else target + extension)
        fd, temp = tempfile.mkstemp(suffix=extension, dir=path.parent)
        os.close(fd)
        try:
            writer = export_excel if excel else export_word_layout if layout else export_word
            writer(session.doc, temp)
            os.replace(temp, path)
            self.statusBar().showMessage(self.ui_format('Export gespeichert: {0}', path.name), 6500)
        except Exception as exc:
            self.error(exc)
        finally:
            Path(temp).unlink(missing_ok=True)

    def standards_source(self):
        session = self.current
        if session and session.doc.needs_pass:
            self.error(self.ui("Für diese Kopie wird eine PDF ohne Passwortschutz benötigt."))
            return None
        return session

    def archive_copy(self):
        session = self.standards_source()
        if not session:
            return
        self.archive_document(session.doc, session.path.with_stem(session.path.stem + " - Archiv"))

    def archive_vector_copy(self):
        session = self.standards_source()
        if not session:
            return
        target = self.output_path(" - Archiv Originaltext", "PDF/A mit Originaltext speichern")
        if not target:
            return
        tools = self.standard_tools()
        if tools is None:
            return
        try:
            with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                candidate = Path(folder) / "Originaltext.pdf"
                profile = Path(os.environ["WINDIR"]) / "System32/spool/drivers/color/sRGB Color Space Profile.icm"
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    export_vector_archive(session.doc, candidate, profile)
                    passed, details = validate_standard(*tools, candidate, "2b")
                finally:
                    QApplication.restoreOverrideCursor()
                if not passed:
                    raise ValueError("veraPDF hat diese PDF/A-2b-Kopie abgelehnt. "
                                     "Für eine Archivkopie als Seitenbild gibt es „PDF/A-Archivkopie“.\n"
                                     + "\n".join(details[:8]))
                with pdf.open(candidate) as check:
                    missing = [str(page.number + 1) for page in check if not page.get_text().strip()]
                    summary = "PDF/A-2b von veraPDF bestätigt. Vorhandener Text und Vektorgrafiken wurden übernommen."
                    if missing:
                        summary += " Ohne Suchtext: Seite " + ", ".join(missing) + "."
                    if not self.preview_send(check, summary, "PDF/A mit Originaltext prüfen"):
                        return
                os.replace(candidate, target)
            self.statusBar().showMessage(self.ui_format('Geprüfte PDF/A-Kopie gespeichert: {0}', target.name), 9000)
        except Exception as exc:
            self.error(exc)

    def choose_archive_options(self, suggested, run_ocr):
        options = QDialog(self)
        options.setWindowTitle(self.ui("Durchsuchbare PDF/A-Archivkopie"))
        form = QFormLayout(options)
        description = QLabel(self.ui("Das Seitenbild und vorhandener Suchtext werden übernommen. Ausfüllbare Felder, Anhänge "
                             "und Signaturen bleiben in der ursprünglichen Datei. veraPDF prüft die Kopie vor dem Speichern."))
        description.setWordWrap(True)
        form.addRow(description)
        recognize = QCheckBox(self.ui("Seiten ohne Text per OCR erkennen (Deutsch und Englisch)"))
        recognize.setChecked(run_ocr)
        form.addRow(recognize)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(options.accept)
        buttons.rejected.connect(options.reject)
        form.addRow(buttons)
        if options.exec() != QDialog.DialogCode.Accepted:
            return
        selected, _ = QFileDialog.getSaveFileName(self, self.ui("PDF/A-Archivkopie speichern"), str(suggested), "PDF-Dateien (*.pdf)")
        if not selected:
            return
        return Path(selected if selected.lower().endswith(".pdf") else selected + ".pdf"), recognize.isChecked()

    def archive_document(self, source, suggested, run_ocr=True, confirmed_target=False):
        choices = (suggested, run_ocr) if confirmed_target else self.choose_archive_options(suggested, run_ocr)
        if not choices:
            return
        target, recognize = choices
        if any(target.resolve() == session.path.resolve() for session in self.sessions):
            self.error(self.ui("Bitte einen anderen Namen als den einer geöffneten PDF wählen."))
            return
        tools = self.standard_tools()
        if tools is None:
            return
        try:
            with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                candidate = Path(folder) / "Archiv.pdf"
                summary = self.build_archive(source, candidate, recognize, tools)
                if summary is None or not self.preview_send_from_path(candidate, summary):
                    return
                if confirmed_target:
                    candidate.rename(target)
                else:
                    os.replace(candidate, target)
            self.statusBar().showMessage(self.ui_format('Geprüfte Archivkopie gespeichert: {0}', target.name), 9000)
            return target
        except Exception as exc:
            self.error(exc)

    def build_archive(self, source, candidate, recognize, tools):
        windows = Path(os.environ["WINDIR"])
        profile = windows / "System32/spool/drivers/color/sRGB Color Space Profile.icm"
        font = windows / "Fonts/arial.ttf"
        with pdf.open(stream=source.tobytes(), filetype="pdf") as copy:
            if recognize:
                for page in copy:
                    if page.rotation and not page.get_text().strip():
                        page.remove_rotation()
                count, _ = self.send_ocr(copy, range(len(copy)), self.ocr_language())
                if count is None:
                    return
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                export_archive(copy, candidate, profile, font)
                passed, details = validate_standard(*tools, candidate, "2b")
            finally:
                QApplication.restoreOverrideCursor()
        if not passed:
            raise ValueError("veraPDF hat die Archivkopie abgelehnt.\n" + "\n".join(details[:10]))
        with pdf.open(candidate) as check:
            missing = [str(page.number + 1) for page in check if not page.get_text().strip()]
        return "PDF/A-2b von veraPDF bestätigt." + (" Ohne Suchtext: Seite " + ", ".join(missing) + "." if missing else "")

    def preview_send_from_path(self, path, summary):
        with pdf.open(path) as document:
            return self.preview_send(document, summary, "Geprüfte Archivkopie ansehen")

    def standard_tools(self):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PDF Werkbank" / "Prüfwerkzeuge"
        jars = sorted((base / "veraPDF" / "bin").glob("cli-*.jar"))
        java = settings.value("standards/java", "", str) or str(base / "Java" / "bin" / "java.exe")
        jar = settings.value("standards/jar", "", str) or (str(jars[0]) if jars else "")
        if not Path(java).is_file():
            java, _ = QFileDialog.getOpenFileName(self, self.ui("Java für veraPDF auswählen"), "", "Java (java.exe)")
        if not java:
            return
        if not jar or not Path(jar).is_file():
            jar, _ = QFileDialog.getOpenFileName(self, self.ui("veraPDF-CLI aus dem Ordner bin auswählen"), "",
                                                 "veraPDF CLI (*.jar)")
        if not jar:
            return
        settings.setValue("standards/java", java)
        settings.setValue("standards/jar", jar)
        return java, jar

    def standard_check(self):
        label, ok = QInputDialog.getItem(self, self.ui("PDF-Norm prüfen"), self.ui("Prüfprofil"),
                                          ["PDF/A-2b (Archiv)", "PDF/UA-1 (Barrierefreiheit)"], editable=False)
        if not ok:
            return
        path, _ = QFileDialog.getOpenFileName(self, self.ui("Gespeicherte PDF prüfen"), "", "PDF-Dateien (*.pdf)")
        if not path:
            return
        tools = self.standard_tools()
        if tools is None:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            passed, details = validate_standard(*tools, path, "2b" if label.startswith("PDF/A") else "ua1")
        except Exception as exc:
            self.error(exc)
            return
        finally:
            QApplication.restoreOverrideCursor()
        result = QMessageBox(self)
        result.setWindowTitle(label)
        result.setText("veraPDF-Prüfung bestanden." if passed else "veraPDF hat Abweichungen gefunden.")
        if label.startswith("PDF/UA"):
            result.setInformativeText(self.ui("Lesereihenfolge und Qualität von Bildbeschreibungen zusätzlich von Hand prüfen."))
        if details:
            result.setDetailedText("\n".join(details))
        result.exec()

    def accessible_copy(self):
        session = self.standards_source()
        if not session:
            return
        try:
            pages = [accessibility_blocks(page) for page in session.doc]
            dialog = QDialog(self)
            dialog.setWindowTitle(self.ui("Lesereihenfolge und Bildbeschreibungen"))
            dialog.resize(820, 600)
            layout = QVBoxLayout(dialog)
            info = QLabel(self.ui("Die Kopie behält das Seitenbild und erhält eine separate Lesestruktur. "
                          "Formulare und Links werden als Seitenbild übernommen. Für Scans zuerst Texterkennung ausführen."))
            info.setWordWrap(True)
            layout.addWidget(info)
            form = QFormLayout()
            title = QLineEdit(session.doc.metadata.get("title") or session.path.stem)
            language = QLineEdit("de-DE")
            form.addRow(self.ui("Dokumenttitel"), title)
            form.addRow(self.ui("Sprache"), language)
            layout.addLayout(form)
            selector = QComboBox()
            selector.addItems([f"Seite {index + 1}" for index in range(len(pages))])
            layout.addWidget(selector)
            listing = QListWidget()
            layout.addWidget(listing, 1)
            controls = QHBoxLayout()
            layout.addLayout(controls)
            roles = {"Absatz": "P", **{f"Überschrift {level}": f"H{level}" for level in range(1, 7)}}

            def redraw(row=0):
                listing.clear()
                for role, _, text in pages[selector.currentIndex()]:
                    label = {"Figure": "Bild", "Artifact": "Dekoratives Bild", "P": "Absatz"}.get(role, role)
                    listing.addItem(label + " · " + (" ".join(text.split())[:140] or "Beschreibung fehlt"))
                listing.setCurrentRow(row)

            def move(offset):
                row = listing.currentRow()
                blocks = pages[selector.currentIndex()]
                if 0 <= row < len(blocks) and 0 <= row + offset < len(blocks):
                    blocks[row], blocks[row + offset] = blocks[row + offset], blocks[row]
                    redraw(row + offset)

            def edit():
                row = listing.currentRow()
                if row < 0:
                    return
                blocks = pages[selector.currentIndex()]
                role, rect, text = blocks[row]
                if role in ("Figure", "Artifact"):
                    choice, accepted = QInputDialog.getItem(dialog, self.ui("Bild"), self.ui("Funktion"), ["Bild beschreiben", "Dekorativ"],
                                                              int(role == "Artifact"), editable=False)
                    if not accepted:
                        return
                    if choice == "Dekorativ":
                        blocks[row] = ("Artifact", rect, "")
                    else:
                        value, accepted = QInputDialog.getMultiLineText(dialog, "Bildbeschreibung", "Beschreibung", text)
                        if accepted:
                            blocks[row] = ("Figure", rect, value.strip())
                else:
                    choice, accepted = QInputDialog.getItem(dialog, self.ui("Textstruktur"), self.ui("Rolle"), list(roles),
                                                              list(roles.values()).index(role), editable=False)
                    if accepted:
                        blocks[row] = (roles[choice], rect, text)
                redraw(row)

            for label, callback in (("Nach oben", lambda: move(-1)), ("Nach unten", lambda: move(1)), ("Rolle oder Beschreibung", edit)):
                button = QPushButton(label)
                button.clicked.connect(callback)
                controls.addWidget(button)
            listing.itemDoubleClicked.connect(lambda _: edit())
            selector.currentIndexChanged.connect(lambda _: redraw())
            redraw()
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            while dialog.exec() == QDialog.DialogCode.Accepted:
                if not title.text().strip() or not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", language.text().strip()):
                    self.error(self.ui("Bitte Titel und gültige Sprachkennung wie de-DE angeben."))
                    continue
                if any(role == "Figure" and not text for blocks in pages for role, _, text in blocks):
                    self.error(self.ui("Bitte jedem relevanten Bild eine Beschreibung geben oder das Bild als dekorativ markieren."))
                    continue
                target = self.output_path(" - Lesefassung", "PDF mit Lesestruktur speichern")
                if target:
                    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                        candidate = Path(folder) / "Lesefassung.pdf"
                        included = [[block for block in blocks if block[0] != "Artifact"] for blocks in pages]
                        font = Path(os.environ["WINDIR"]) / "Fonts/arial.ttf"
                        export_accessible(session.doc, candidate, included, title.text().strip(), language.text().strip(), font)
                        os.replace(candidate, target)
                    self.statusBar().showMessage(self.ui_format('Lesefassung gespeichert: {0}. PDF/UA separat prüfen.', target.name), 9000)
                return
        except Exception as exc:
            self.error(exc)

    def sign_document(self):
        folder = str(self.current.path.parent) if self.current else ""
        source, _ = QFileDialog.getOpenFileName(self, self.ui("Gespeicherte PDF zum Signieren auswählen"), folder,
                                                "PDF-Dateien (*.pdf)")
        if not source:
            return
        certificate, _ = QFileDialog.getOpenFileName(self, self.ui("Zertifikat mit privatem Schlüssel auswählen"), "",
                                                     "PKCS#12 (*.pfx *.p12)")
        if not certificate:
            return
        password, ok = QInputDialog.getText(self, self.ui("Zertifikat entsperren"), self.ui("Passwort"), QLineEdit.EchoMode.Password)
        if not ok:
            return
        target, _ = QFileDialog.getSaveFileName(self, self.ui("Signierte PDF speichern"),
                                                str(Path(source).with_stem(Path(source).stem + " - signiert")),
                                                "PDF-Dateien (*.pdf)")
        if not target:
            return
        target = Path(target if target.lower().endswith(".pdf") else target + ".pdf")
        if target.resolve() == Path(source).resolve() or any(target.resolve() == session.path.resolve()
                                                            for session in self.sessions):
            self.error(self.ui("Bitte die signierte Kopie unter einem anderen Namen speichern."))
            return
        try:
            sign_pdf(source, target, certificate, password)
            self.statusBar().showMessage(self.ui_format('Signierte Kopie gespeichert: {0}', target.name), 8000)
            self.open_path(str(target))
        except Exception as exc:
            self.error(exc)

    def check_signatures(self):
        folder = str(self.current.path.parent) if self.current else ""
        source, _ = QFileDialog.getOpenFileName(self, self.ui("Gespeicherte PDF zur Signaturprüfung auswählen"), folder,
                                                "PDF-Dateien (*.pdf)")
        if not source:
            return
        trust, _ = QFileDialog.getOpenFileName(self, self.ui("Optional: Vertrauenszertifikat wählen oder Abbrechen"), "",
                                               "Zertifikate (*.crt *.cer *.pem *.der)")
        try:
            results = verify_pdf(source, trust or None)
        except Exception as exc:
            self.error(exc)
            return
        report = QMessageBox(self)
        report.setWindowTitle(self.ui("Digitale Signaturen prüfen"))
        if not results:
            report.setText(self.ui("Keine Dokumentensignatur gefunden."))
        else:
            lines = []
            for name, intact, trusted, valid, _ in results:
                lines.append(f"{name}: " + ("Prüfung bestanden" if valid else
                                          "Signatur ist intakt, Vertrauenskette nicht bestätigt" if intact and not trusted else
                                          "Änderungen oder Prüffehler erkannt"))
            report.setText("\n".join(lines))
            report.setDetailedText("\n\n".join(details for *_, details in results))
        report.setInformativeText(self.ui("Die Prüfung läuft lokal. Sperrlisten werden nicht aus dem Internet geladen."))
        report.exec()


    def protect_copy(self):
        if not self.current:
            return
        password, ok = QInputDialog.getText(self, self.ui("PDF mit Passwort speichern"), self.ui("Passwort"), QLineEdit.EchoMode.Password)
        if not ok or not password:
            return
        confirm, ok = QInputDialog.getText(self, self.ui("Passwort wiederholen"), self.ui("Passwort"), QLineEdit.EchoMode.Password)
        if not ok:
            return
        if confirm != password or len(password.encode("utf-8")) > 40:
            self.error(self.ui("Die Passwörter müssen übereinstimmen und dürfen höchstens 40 UTF-8-Bytes lang sein."))
            return
        target = self.output_path(" - geschützt", "Passwortgeschützte Kopie speichern")
        if target:
            try:
                save_copy(self.current.doc, target, encryption=pdf.PDF_ENCRYPT_AES_256,
                          owner_pw=password, user_pw=password, password=password)
                self.statusBar().showMessage(self.ui_format('Passwortgeschützte Kopie gespeichert: {0}', target.name), 6500)
            except Exception as exc:
                self.error(exc)

    def batch_process(self):
        paths, _ = QFileDialog.getOpenFileNames(self, self.ui("PDFs für Stapelverarbeitung auswählen"), "", "PDF-Dateien (*.pdf)")
        if not paths:
            return
        actions = ["Scans verkleinern", "Alle Seiten nach rechts drehen", "OCR für alle Scan-Seiten"]
        action, ok = QInputDialog.getItem(self, self.ui("Stapelverarbeitung"), self.ui("Aufgabe"), actions, editable=False)
        if not ok:
            return
        self.run_batch(paths, (("compress",), ("rotate",), ("ocr",))[actions.index(action)])

    def batch_profiles(self):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        profiles = self.read_batch_profiles(settings)
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Gespeicherte Abläufe"))
        form = QFormLayout(dialog)
        existing = QComboBox()
        existing.addItem("Neuer Ablauf")
        existing.addItems(sorted(profiles))
        form.addRow(self.ui("Vorlage"), existing)
        name = QLineEdit()
        form.addRow(self.ui("Name"), name)
        steps = {key: QCheckBox(label) for key, label in
                 (("ocr", "Texterkennung (Deutsch und Englisch)"),
                  ("rotate", "Alle Seiten nach rechts drehen"), ("compress", "Scans verkleinern"))}
        for check in steps.values():
            form.addRow(check)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        save = buttons.addButton(self.ui("Vorlage speichern"), QDialogButtonBox.ButtonRole.ActionRole)
        run = buttons.addButton(self.ui("Dateien auswählen und starten"), QDialogButtonBox.ButtonRole.AcceptRole)
        remove = buttons.addButton(self.ui("Vorlage entfernen"), QDialogButtonBox.ButtonRole.ActionRole)
        form.addRow(buttons)

        def select(index):
            profile = existing.itemText(index) if index > 0 else ""
            name.setText(profile)
            for key, check in steps.items():
                check.setChecked(key in profiles.get(profile, []))
            remove.setEnabled(index > 0)

        def persist():
            settings.setValue("batch/profiles", json.dumps(profiles, ensure_ascii=False))
            settings.sync()
            self.favorite_settings.sync()
            self.profile_commands()
            self.favorite_keys[:] = [key for key in self.favorite_keys if key in self.favorite_commands]
            self.favorite_settings.setValue("toolbar/favorites", self.favorite_keys)
            self.populate_favorite_menu()
            self.refresh_favorites()

        def save_profile():
            title = name.text().strip()
            selected = [key for key, check in steps.items() if check.isChecked()]
            if not title or not selected or title == existing.itemText(0):
                self.error(self.ui("Bitte einen eigenen Namen und mindestens einen Schritt wählen."))
                return
            if title in profiles and title != existing.currentText() and QMessageBox.question(
                    dialog, self.ui("Vorlage ersetzen?"), self.ui_format('Die Vorlage „{0}“ ersetzen?', title)) != QMessageBox.StandardButton.Yes:
                return
            if title not in profiles:
                existing.addItem(title)
            profiles[title] = selected
            persist()
            existing.setCurrentText(title)

        def remove_profile():
            index = existing.currentIndex()
            if index > 0:
                del profiles[existing.currentText()]
                existing.removeItem(index)
                persist()

        existing.currentIndexChanged.connect(select)
        save.clicked.connect(save_profile)
        remove.clicked.connect(remove_profile)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        existing.setCurrentIndex(1 if profiles else 0)
        select(existing.currentIndex())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = [key for key, check in steps.items() if check.isChecked()]
        if not selected:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, self.ui("PDFs für den Ablauf auswählen"), "", "PDF-Dateien (*.pdf)")
        if paths:
            self.run_batch(paths, selected)

    def run_batch(self, paths, steps):
        folder = QFileDialog.getExistingDirectory(self, self.ui("Zielordner für die Kopien auswählen"))
        if not folder:
            return
        plan = self.batch_preview(list(dict.fromkeys(Path(path).resolve() for path in paths)), Path(folder), steps)
        if not plan:
            return
        progress = QProgressDialog(self.ui("PDFs werden bearbeitet …"), self.ui("Abbrechen"), 0, len(plan), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        count, failures = 0, []
        try:
            for index, (path, target) in enumerate(plan):
                progress.setValue(index)
                QApplication.processEvents()
                if progress.wasCanceled():
                    break
                if target.exists():
                    failures.append(f"{path.name}: Zieldatei existiert bereits.")
                    continue
                try:
                    with pdf.open(path) as doc:
                        if not doc.is_pdf or doc.needs_pass or not len(doc):
                            raise ValueError("Keine lesbare ungeschützte PDF.")
                        for page in doc:
                            QApplication.processEvents()
                            if progress.wasCanceled():
                                break
                            if "ocr" in steps and not page.get_text().strip():
                                try:
                                    if page.rotation:
                                        page.remove_rotation()
                                    recognize_page(page, self.ocr_language(), Path(__file__).with_name("tessdata"))
                                except (ValueError, RuntimeError) as exc:
                                    failures.append(f"{path.name}, Seite {page.number + 1}: {exc}")
                            if "rotate" in steps:
                                page.set_rotation((page.rotation + 90) % 360)
                        if progress.wasCanceled():
                            break
                        with tempfile.TemporaryDirectory(dir=folder) as temp:
                            candidate = Path(temp) / "Kopie.pdf"
                            if "compress" in steps:
                                compressed_copy(doc, candidate, "Kleine Datei")
                            else:
                                save_copy(doc, candidate)
                            candidate.rename(target)
                    count += 1
                except Exception as exc:
                    failures.append(f"{path.name}: {exc}")
        finally:
            progress.close()
        report = QMessageBox(self)
        report.setWindowTitle(self.ui("Stapelverarbeitung"))
        report.setText(self.ui_format('Gespeicherte Kopien: {0}', count))
        if failures:
            report.setDetailedText("\n".join(failures))
        report.exec()


    def scan_cleanup(self):
        session = self.current
        if not session:
            return
        page = session.doc[session.page]
        if not page.get_image_info() or any(span["type"] != 3 for span in page.get_texttrace()):
            self.error(self.ui("Bitte eine Bild-Scan-Seite wählen. Für Seiten mit normalem PDF-Text ist dieses Werkzeug ungeeignet."))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Scan-Seite lesbarer machen"))
        layout = QVBoxLayout(dialog)
        explanation = QLabel(self.ui("Die Vorschau zeigt die aktuelle Seite. Die neue PDF enthält nur diese Seite als Bild."))
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        profiles = QComboBox()
        profiles.addItems(SCAN_PROFILES)
        layout.addWidget(profiles)
        panels = QHBoxLayout()
        labels = []
        for title in ("Original", "Verbessert"):
            column = QVBoxLayout()
            column.addWidget(QLabel(title))
            label = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
            column.addWidget(label, 1)
            labels.append(label)
            panels.addLayout(column, 1)
        layout.addLayout(panels, 1)

        def render_preview():
            scale = min(365 / page.rect.width, 470 / page.rect.height)
            labels[0].setPixmap(pixmap(page, scale, annotations=False))
            raster = enhance_scan(page, profiles.currentText(), dpi=scale * 72)
            mode = QImage.Format.Format_Grayscale8 if raster.n == 1 else QImage.Format.Format_RGB888
            labels[1].setPixmap(QPixmap.fromImage(QImage(raster.samples, raster.width, raster.height, raster.stride, mode)))

        profiles.currentIndexChanged.connect(render_preview)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(self.ui("Als neue PDF speichern"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        try:
            render_preview()
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            target = self.output_path(f" - Scan Seite {session.page + 1}", "Verbesserte Scan-Seite speichern")
            if target:
                raster = enhance_scan(page, profiles.currentText())
                with pdf.open() as result:
                    output_page = result.new_page(width=page.rect.width, height=page.rect.height)
                    output_page.insert_image(output_page.rect, pixmap=raster)
                    save_copy(result, target)
                self.statusBar().showMessage(self.ui_format('Verbesserte Scan-Seite gespeichert: {0}', target.name), 6500)
        except Exception as exc:
            self.error(exc)

    def document_assistant(self, checked=False, *, initial_tab=0, full_review=False):
        from document_assistant import Assistant, explanation_ok
        from PySide6.QtWidgets import QTabWidget, QMenu
        import assistant_actions as actions
        import assistant_collection as collection
        session = self.current
        if not session:
            return collection.start(self)
        ui = self.ui
        def label(key):
            return key if self.ui_language == "de" else ui("KI · " + key)

        dialog = QDialog(self)
        dialog.setObjectName("documentAssistant")
        dialog.setWindowTitle(ui("KI-Assistent"))
        dialog.resize(780, 530)
        layout = QVBoxLayout(dialog)
        status = QLabel(label("Offline-Analyse"))
        status.setObjectName("assistantStatus")
        status.setWordWrap(True)
        status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(status)
        tabs = QTabWidget()
        tabs.setObjectName("assistantTabs")
        layout.addWidget(tabs)
        overview = QWidget()
        column = QVBoxLayout(overview)
        explain = QPushButton(ui("Dokument erklären"))
        explain.setObjectName("assistantExplain")
        explain.setEnabled(False)
        column.addWidget(explain)
        result = QPlainTextEdit()
        result.setReadOnly(True)
        result.setObjectName("assistantResult")
        result.setAccessibleName(ui("Dokument erklären"))
        result.setMaximumHeight(120)
        column.addWidget(result)
        column.addWidget(QLabel(label("Original") + " · " + ui("Zur Seite springen")))
        sources = QListWidget()
        sources.setObjectName("assistantSources")
        column.addWidget(sources)
        tabs.addTab(overview, ui("Was bedeutet das?"))
        todo = QWidget()
        todo_layout = QVBoxLayout(todo)
        hint = QLabel(ui("Mögliche Aufgaben im Originalwortlaut. Bitte Fristen und Bedingungen prüfen."))
        hint.setWordWrap(True)
        todo_layout.addWidget(hint)
        tasks = QListWidget()
        tasks.setObjectName("assistantTasks")
        todo_layout.addWidget(tasks)
        tabs.addTab(todo, ui("Aufgaben und Fristen"))
        naming = QWidget()
        naming_layout = QVBoxLayout(naming)
        naming_layout.addWidget(QLabel(ui("Dateiname")))
        name = QLineEdit()
        name.setAccessibleName(ui("Dateiname"))
        name.setObjectName("assistantName")
        name.setReadOnly(True)
        naming_layout.addWidget(name)
        save = QPushButton(ui("Kopie speichern"))
        save.setEnabled(False)
        save.setObjectName("assistantSave")
        naming_layout.addWidget(save)
        naming_layout.addStretch()
        tabs.addTab(naming, ui("Dateiname"))
        # Drafts remain in this dialog only. Never send or write them automatically.
        reply_tab = QWidget()
        form = QVBoxLayout(reply_tab)
        tone = QComboBox()
        tone.setObjectName("replyTone")
        tone.addItems([ui(k) for k in ("Freundlich", "Sachlich", "Förmlich")])
        intent = QLineEdit()
        intent.setMaxLength(500)
        intent.setObjectName("replyIntent")
        intent.setPlaceholderText(ui("Was möchtest du antworten?"))
        intent.setAccessibleName(intent.placeholderText())
        draft = QPlainTextEdit()
        draft.setObjectName("replyDraft")
        draft.setAccessibleName(ui("Antwortentwurf"))
        create = QPushButton(ui("Entwurf erstellen"))
        create.setObjectName("replyCreate")
        create.setEnabled(False)
        copy_reply = QPushButton(ui("Vorschlag kopieren"))
        copy_reply.setEnabled(False)
        copy_reply.clicked.connect(lambda: QApplication.clipboard().setText(draft.toPlainText()))
        draft.textChanged.connect(lambda: copy_reply.setEnabled(bool(draft.toPlainText().strip())))
        notice = QLabel(ui("Entwurf prüfen. Es wird nichts gesendet."))
        notice.setWordWrap(True)
        reply_state = QLabel()
        reply_state.setWordWrap(True)
        for control in (intent, tone, create, reply_state, draft, notice, copy_reply):
            form.addWidget(control)
        actions.button(form, ui("PDF-Brief"), lambda: actions.letter(self,dialog,draft))
        tabs.addTab(reply_tab, ui("Antwortentwurf"))
        tabs.setUsesScrollButtons(True)
        tabs.setElideMode(Qt.TextElideMode.ElideNone)
        tabs.tabBar().setExpanding(False)
        review_tab = QWidget()
        review_layout = QVBoxLayout(review_tab)
        review_hint = QLabel(ui("Hinweise können fehlen. Bitte jede Seite prüfen."))
        review_hint.setWordWrap(True)
        review_start = QPushButton(ui("Versandcheck"))
        review_start.setObjectName("assistantReview")
        review_start.setEnabled(False)
        findings = QListWidget()
        findings.setObjectName("reviewFindings")
        review_layout.addWidget(review_hint)
        duplicates = QCheckBox(ui("Doppelte Seiten"))
        duplicates.setChecked(full_review)
        review_layout.addWidget(duplicates)
        review_layout.addWidget(review_start)
        privacy = QPushButton(ui("Persönliche Daten im Text suchen"))
        privacy.setObjectName("assistantPrivateText")
        def private_copy():
            if self.current is session:
                dialog.done(6)
        privacy.clicked.connect(private_copy)
        review_ai = QPushButton(ui("KI-Assistent") + " · " + ui("Versandcheck"))
        review_ai.setObjectName("assistantReviewExplain")
        review_ai.hide()
        review_text = QLabel()
        review_text.setWordWrap(True)
        review_text.setTextFormat(Qt.TextFormat.PlainText)
        review_text.hide()
        review_layout.addWidget(review_ai)
        review_layout.addWidget(review_text)
        review_layout.addWidget(privacy)
        rescue = QPushButton(ui("Rettungskopie jetzt sichern"))
        rescue.setObjectName("assistantRecovery")
        rescue.setEnabled(bool(self.recovery and session.changed))
        def rescue_now():
            if self.current is session and session.changed and self.write_recovery():
                rescue.setText(ui("Rettungskopie gesichert"))
            else:
                rescue.setText(ui("Sicherung wiederholen"))
        rescue.clicked.connect(rescue_now)
        review_layout.addWidget(rescue)
        review_layout.addWidget(findings)
        tabs.addTab(review_tab, ui("Versandcheck"))
        filing = QCheckBox()
        filing.setObjectName("assistantFolder")
        filing.hide()
        naming_layout.insertWidget(2, filing)
        parts = ()
        review_timer = QTimer(dialog)
        reviewed = 0

        seen_pages = {}
        invoice_check = None
        def start_review():
            nonlocal reviewed, invoice_check
            from document_assistant import InvoiceReview
            review_ai.hide()
            review_text.hide()
            seen_pages.clear()
            duplicates.setEnabled(False)
            invoice_check = InvoiceReview()
            findings.clear()
            reviewed = 0
            review_start.setEnabled(False)
            review_timer.start(1)

        def review_next():
            nonlocal reviewed
            from document_assistant import review_page
            if self.current is not session:
                review_timer.stop()
                dialog.reject()
                return
            try:
                page = session.doc[reviewed]
                issues = review_page(page)
                if duplicates.isChecked():
                    from filing import visual_key
                    first = seen_pages.setdefault(visual_key(page), reviewed+1)
                    if first != reviewed+1:
                        fill(findings, [(reviewed+1, ui("Mögliche doppelte Seite")+" · "+ui("Seite")+f" {first}")])
                invoice_check.add(page.get_text(), reviewed+1)
            except Exception:
                issues = ["Prüfung unvollständig"]
            reviewed += 1
            fill(findings, [(reviewed, ui(k)) for k in issues])
            review_start.setText(f"{ui('Versandcheck')} · {reviewed}/{len(session.doc)}")
            if reviewed == len(session.doc):
                review_timer.stop()
                review_start.setEnabled(not engine.active)
                duplicates.setEnabled(True)
                fill(findings, invoice_check.findings(ui))
                if not findings.count():
                    findings.addItem(ui("Keine Hinweise gefunden."))
                elif model_ready(model) and context:
                    review_ai.show()

        review_start.clicked.connect(start_review)
        review_timer.timeout.connect(review_next)
        choices = []
        reminder = actions.button(todo_layout, ui("Wiedervorlage"),
                                  lambda: actions.reminder_dialog(self,dialog,choices))
        extra = QPushButton(ui("Weitere Möglichkeiten"))
        extra.setObjectName("assistantActions")
        menu = QMenu(extra)
        extra.setMenu(menu)
        def launch(fn):
            if self.current is not session:
                return
            try:
                if fn in (actions.translate,collection.ask):
                    engine.stop()
                fn(self,dialog)
            except InterruptedError:
                return
            except Exception as exc:
                self.error(str(exc))
        for key,fn in (("Mehrere PDFs durchsuchen",collection.ask),
                       ("PDFs sortieren",collection.organize),
                       ("Persönliche Formularvorlage",collection.forms),
                       ("Dokument übersetzen",actions.translate),
                       ("Schwärzen",actions.redact),("Scan automatisch verbessern",actions.scan_document),
                       ("Rechnungsübersicht",actions.invoices)):
            menu.addAction(ui(key)).triggered.connect(lambda checked=False,f=fn:launch(f))
        menu.addAction(ui("Frage sprechen")).triggered.connect(lambda:dialog.done(5))
        menu.addAction(ui("Wiedervorlage")).triggered.connect(reminder.click)
        extra.setEnabled(False)
        layout.addWidget(extra)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(ui("Schließen"))
        buttons.rejected.connect(dialog.reject)
        tools = buttons.addButton(ui("KI-Textvorschläge"), QDialogButtonBox.ButtonRole.ActionRole)
        tools.clicked.connect(lambda: dialog.done(2))
        layout.addWidget(buttons)
        for button in dialog.findChildren(QPushButton):
            button.setAutoDefault(False)
        scan = Assistant()
        cursor = 0
        target_page = None
        timer = QTimer(dialog)
        model = model_path()
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
        engine = LocalTextEngine(root / "ki/runtime/llama-server.exe", model, dialog)
        context = ""

        def jump(item):
            nonlocal target_page
            target_page = item.data(Qt.ItemDataRole.UserRole)
            if target_page is not None:
                dialog.done(3)

        for widget in (sources, tasks, findings):
            widget.setWordWrap(True)
            widget.setTextElideMode(Qt.TextElideMode.ElideNone)
            widget.setSpacing(5)
            widget.itemActivated.connect(jump)
            widget.itemClicked.connect(jump)
            widget.setAccessibleName(ui("Zur Seite springen"))

        def fill(widget, entries):
            for number, passage in entries:
                item = QListWidgetItem(f"{ui('PDF-Seite')} {number}  ·  {passage}")
                item.setData(Qt.ItemDataRole.UserRole, number-1)
                item.setToolTip(ui("Zur Seite springen"))
                widget.addItem(item)

        def advance():
            nonlocal cursor, context, parts
            if self.current is not session:
                dialog.reject()
                return
            try:
                page_text = session.doc[cursor].get_text(sort=True)
                scan.add(cursor+1, page_text)
                if len(choices)<250:
                    for line in page_text[:60000].splitlines():
                        for day in actions.dates(line):
                            if len(choices)<250:
                                choices.append((cursor+1,day,line.strip()))
                cursor += 1
                status.setText(f"{label('Offline-Analyse')} · {cursor}/{len(session.doc)}")
                if cursor < len(session.doc):
                    return
                timer.stop()
                excerpts = scan.excerpts()
                fill(sources, excerpts)
                fill(tasks, scan.tasks)
                if not scan.tasks:
                    tasks.addItem(ui("Keine eindeutigen Aufgaben erkannt. Bitte Original prüfen."))
                context = "\n".join(passage for _, passage in excerpts)
                status.setText(label("Offline-Analyse") + " · " + label("Nur Text prüfen – Treffer können fehlen.")
                               + (f" · OCR: {scan.empty}/{cursor}" if scan.empty else "")
                               + (" · " + ui("Auswahl") if scan.partial else ""))
                if not context:
                    result.setPlainText(ui("OCR für das Dokument") if scan.empty == cursor else
                                        label("Keine sichere Korrektur"))
                elif not model_ready(model):
                    result.setPlainText(label("Lokales Modell fehlt") + " · " + ui("KI-Textvorschläge"))
                else:
                    explain.setEnabled(True)
                    create.setEnabled(True)
                    result.setPlaceholderText(ui("Erklärung aus den angezeigten Textstellen. Bitte am Original prüfen."))
                if not create.isEnabled():
                    reply_state.setText(result.toPlainText())
                fallback = suggested_pdf_name(session.doc, session.path.name)
                from document_assistant import smarter_name
                name.setText(smarter_name("\n".join(scan.header), label("Rechnung"), scan.filename(label, fallback)))
                name.setReadOnly(False)
                from document_assistant import folder_parts
                parts = folder_parts(scan, ui)
                if parts:
                    filing.setText(ui("Unterordner") + " · " + " / ".join(parts))
                    filing.show()
                review_start.setEnabled(True)
                if full_review:
                    start_review()
                extra.setEnabled(True)
            except Exception as exc:
                timer.stop()
                status.setText(label("Keine sichere Korrektur"))
                self.error(exc)

        replying = False

        explaining_review = False

        def busy(active):
            review_ai.setEnabled(not active)
            privacy.setEnabled(not active)
            review_start.setEnabled(not active and not review_timer.isActive())
            explain.setEnabled(not active)
            create.setEnabled(not active)
            extra.setEnabled(not active)
            intent.setEnabled(not active)
            tone.setEnabled(not active)
            draft.setReadOnly(active)

        def compose():
            nonlocal replying
            if not context or engine.active:
                return
            if draft.toPlainText().strip() and QMessageBox.question(
                    dialog, ui("Antwortentwurf"), ui("Entwurf ersetzen?"),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            replying = True
            busy(True)
            reply_state.setText(label("Offline-Analyse") + " …")
            engine.generate(context, "", max_tokens=320, assistant_language=self.ui_language,
                            reply=(tone.currentIndex(), intent.text()))

        create.clicked.connect(compose)

        def run():
            if not context or engine.active:
                return
            busy(True)
            result.setPlainText(label("Offline-Analyse") + " …")
            engine.generate(context, "", max_tokens=180, assistant_language=self.ui_language)

        def explain_review():
            nonlocal explaining_review
            if engine.active or self.current is not session or not findings.count():
                return
            # Only localized findings, never detected addresses or field values.
            lines = dict.fromkeys(findings.item(i).text().partition("  ·  ")[2]
                                  for i in range(findings.count()))
            explaining_review = True
            busy(True)
            review_text.setText(label("Offline-Analyse") + " …")
            review_text.show()
            engine.generate("\n".join(lines)[:1800], "", max_tokens=180,
                            assistant_language=self.ui_language)

        review_ai.clicked.connect(explain_review)

        def finished(text, truncated):
            nonlocal replying, explaining_review
            busy(False)
            if explaining_review:
                explaining_review = False
                review_text.setText(ui("Keine verlässliche Erklärung. Bitte Original prüfen.")
                                    if truncated or not explanation_ok(text, self.ui_language)
                                    else text + " " + ui("Hinweise können fehlen. Bitte jede Seite prüfen."))
                return
            if replying:
                from document_assistant import reply_ok
                replying = False
                if truncated or not reply_ok(text, intent.text(), context):
                    reply_state.setText(ui("Kein verlässlicher Entwurf."))
                else:
                    draft.setPlainText(text.strip())
                    reply_state.clear()
                return
            if truncated or not explanation_ok(text, self.ui_language, context):
                result.setPlainText(ui("Keine verlässliche Erklärung. Bitte Original prüfen."))
            else:
                result.setPlainText(text + "\n\n" + ui("Erklärung aus den angezeigten Textstellen. Bitte am Original prüfen."))

        def valid_name(value):
            from document_assistant import safe_name
            return bool(value and safe_name(value) and safe_name(value) ==
                        (value if value.endswith(".pdf") else value + ".pdf"))

        name.textChanged.connect(lambda value: save.setEnabled(valid_name(value)))
        save.clicked.connect(lambda: dialog.done(4))
        explain.clicked.connect(run)
        engine.finished.connect(finished)
        engine.failed.connect(lambda _: finished("", True))
        tabs.setCurrentIndex(initial_tab)
        timer.timeout.connect(advance)
        timer.start(1)
        try:
            choice = dialog.exec()
            proposed = name.text()
            use_folder = filing.isChecked() and bool(parts)
        finally:
            timer.stop()
            review_timer.stop()
            engine.stop()
            dialog.deleteLater()
        if self.current is not session:
            return
        if choice == 6:
            self.dispatch_check(automatic=True)
        elif choice == 5:
            self.ai_text(initial=4)
        elif choice == 2:
            self.ai_text()
        elif choice == 3 and target_page is not None:
            self.go_page(target_page)
        elif choice == 4 and valid_name(proposed):
            from document_assistant import safe_name
            folder = None
            if use_folder:
                parent = QFileDialog.getExistingDirectory(self, ui("Archivordner wählen"), str(session.path.parent))
                if not parent or self.current is not session:
                    return
                try:
                    root = Path(parent).resolve()
                    folder = root.joinpath(*parts).resolve()
                    if not folder.is_relative_to(root) or folder == root:
                        raise ValueError(ui("Ordner konnte nicht geöffnet werden."))
                    if not folder.exists():
                        if QMessageBox.question(self, ui("Ordner erstellen?"), str(folder),
                                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                            return
                        folder.mkdir(parents=True, exist_ok=True)
                    if not folder.is_dir():
                        raise NotADirectoryError(str(folder))
                except (OSError, ValueError, RuntimeError) as exc:
                    self.error(str(exc))
                    return
            self.save(suggested_name=safe_name(proposed), suggested_folder=folder)


    def ai_text(self, checked=False, *, initial=0):
        from local_ai import Summary, Evidence, correction_changes, ModelDownload
        session = self.current
        if not session:
            return
        text = session.doc[session.page].get_text(sort=True).strip()
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Textvorschläge mit lokaler KI"))
        dialog.resize(950, 620)
        layout = QVBoxLayout(dialog)
        def label(key):
            return key if self.ui_language == "de" else self.ui("KI · " + key)

        controls = QHBoxLayout()
        mode = QComboBox()
        mode.setObjectName("offlineMode")
        mode.addItems([label(k) for k in ("Textkorrektur", "Klarer formulieren",
                                          "Dokumentart und Dateiname", "Kurzfassung mit Seitenzahlen",
                                          "Frag dein PDF", "Intelligente Suche", "Datenschutzprüfung",
                                          "Fristen", "Einfache Sprache")])
        controls.addWidget(mode)
        generate = QPushButton(self.ui("Vorschlag erstellen"))
        controls.addWidget(generate)
        model_label = QLabel("Qwen3.8-27B · 16.56 GB")
        model_label.setObjectName("textModel")
        controls.addWidget(model_label)
        fetch = QPushButton(label("Modell herunterladen"))
        fetch.setObjectName("getTextModel")
        controls.addWidget(fetch)
        controls.addStretch()
        layout.addLayout(controls)
        query = QLineEdit()
        query.setObjectName("offlineQuery")
        query.setMaxLength(250)
        query.setPlaceholderText(label("Frage oder Suchbegriff"))
        query_row = QHBoxLayout()
        query_row.addWidget(query)
        from assistant_actions import button, dictate
        mic = button(query_row,self.ui("Frage sprechen"),lambda:dictate(self,dialog,query))
        layout.addLayout(query_row)
        columns = QHBoxLayout()
        original = QPlainTextEdit(text)
        proposed = QPlainTextEdit()
        proposed.setReadOnly(True)
        for key, editor in (("Original", original), ("Vorschlag", proposed)):
            column = QVBoxLayout()
            column.addWidget(QLabel(label(key)))
            column.addWidget(editor)
            columns.addLayout(column, 1)
        layout.addLayout(columns, 1)
        changes = QListWidget()
        changes.setObjectName("suggestionDetails")
        changes.setMaximumHeight(135)
        changes.setAccessibleName(label("Änderungen"))
        changes.hide()
        layout.addWidget(changes)
        status = QLabel()
        status.setTextFormat(Qt.TextFormat.PlainText)
        status.setWordWrap(True)
        layout.addWidget(status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        copy = buttons.addButton(self.ui("Vorschlag kopieren"), QDialogButtonBox.ButtonRole.ActionRole)
        copy.clicked.connect(lambda: QApplication.clipboard().setText(proposed.toPlainText()))
        proposed.textChanged.connect(lambda: copy.setEnabled(bool(proposed.toPlainText().strip())))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        path = model_path()
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
        engine = LocalTextEngine(root / "ki" / "runtime" / "llama-server.exe", path, dialog)
        timer = QTimer(dialog)
        summary = None
        page = 0
        source = ""
        draft = text

        transfer = None

        def model_controls():
            relevant = mode.currentIndex() in (0, 1, 8)
            model_label.setVisible(relevant)
            fetch.setVisible(relevant and not model_ready(path))

        def complete_model(ok):
            nonlocal transfer
            if transfer is None:
                return
            transfer.deleteLater()
            transfer = None
            busy(False)
            if ok:
                clear()
                model_controls()
            else:
                status.setText(label("Lokales Modell fehlt"))

        def download_model():
            nonlocal transfer
            if transfer is not None or model_ready(path):
                return
            if QMessageBox.question(dialog, label("Modell herunterladen"),
                    model_label.text() + " · huggingface.co\n" + label("Modell herunterladen") + "?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            busy(True)
            transfer = ModelDownload(path, dialog)
            transfer.progress.connect(lambda percent: status.setText(f"{model_label.text()} · {percent} %"))
            transfer.finished.connect(lambda: complete_model(True))
            transfer.failed.connect(lambda _: complete_model(False))
            status.setText(model_label.text() + " · 0 %")
            transfer.start()

        def busy(active):
            fetch.setEnabled(not active)
            mode.setEnabled(not active)
            query.setEnabled(not active)
            mic.setEnabled(not active)
            generate.setEnabled(not active)
            original.setReadOnly(active or 2 <= mode.currentIndex() <= 7)

        def clear():
            proposed.clear()
            copy.setEnabled(False)
            changes.clear()
            changes.hide()
            status.setText(label("Offline-Analyse") + " · " + label("Bitte prüfen"))
            if mode.currentIndex() in (4, 5, 6, 7):
                status.setText(label("Nur Text prüfen – Treffer können fehlen."))

        def switch():
            nonlocal summary
            summary = None
            model_controls()
            query.setVisible(mode.currentIndex() in (4, 5))
            mic.setVisible(mode.currentIndex()==4)
            clear()
            busy(False)
            original.blockSignals(True)
            original.setPlainText(draft if mode.currentIndex() in (0, 1, 8) else text)
            original.blockSignals(False)
            if mode.currentIndex() in (0, 1, 8) and not model_ready(path):
                status.setText(label("Lokales Modell fehlt"))

        def edited():
            nonlocal draft
            if 2 <= mode.currentIndex() <= 7:
                return
            draft = original.toPlainText()
            clear()

        def failed(*args):
            busy(False)
            status.setText(label("Keine sichere Korrektur"))

        def show_suggestion(result, truncated):
            busy(False)
            if mode.currentIndex() == 0 and not truncated:
                from local_ai import agreement_proposal
                result = agreement_proposal(source, result)
            diff = correction_changes(source, result, proofreading=mode.currentIndex() == 0)
            if truncated or diff is None:
                failed()
                return
            proposed.setPlainText(result)
            changes.addItems([a + " → " + b for a,b in diff])
            changes.setVisible(bool(diff))
            status.setText(f"{label('Änderungen')}: {len(diff)} · " + label("Bitte prüfen"))

        def show_page(index):
            if summary is not None and index >= 0:
                number = changes.item(index).data(Qt.ItemDataRole.UserRole)
                original.setPlainText(session.doc[number-1].get_text(sort=True))
                for p, excerpt in summary.select():
                    if p == number and original.find(excerpt.removesuffix("…")):
                        break

        def scan():
            nonlocal page
            try:
                summary.add(page+1, session.doc[page].get_text(sort=True))
                page += 1
                status.setText(f"{label('Offline-Analyse')} · {page}/{len(session.doc)}")
                if page < len(session.doc):
                    return
                timer.stop()
                excerpts = summary.select()
                lines = []
                for number, sentence in excerpts:
                    ref = f"{self.ui('PDF-Seite')} {number}"
                    lines.append(ref + " · " + sentence)
                    if changes.count() == 0 or changes.item(changes.count()-1).data(Qt.ItemDataRole.UserRole) != number:
                        changes.addItem(ref)
                        changes.item(changes.count()-1).setData(Qt.ItemDataRole.UserRole, number)
                proposed.setPlainText("\n\n".join(lines))
                changes.setVisible(bool(lines))
                if lines:
                    changes.setCurrentRow(0)
                status.setText(label("Bitte prüfen") if lines else label("Keine eindeutige Zuordnung"))
                if mode.currentIndex() in (6, 7):
                    status.setText(status.text() + " · " + label("Nur Text prüfen – Treffer können fehlen."))
                if isinstance(summary, Evidence) and len(excerpts) == 100:
                    status.setText(status.text() + " · 100+")
                if summary.empty:
                    status.setText(status.text() + f" · OCR: {summary.empty} / {page}")
                busy(False)
            except Exception as exc:
                timer.stop()
                busy(False)
                self.error(exc)

        def generate_text():
            nonlocal source, summary, page
            clear()
            index = mode.currentIndex()
            if index in (4, 5) and not query.text().strip():
                status.setText(label("Frage oder Suchbegriff"))
                query.setFocus()
                return
            if 3 <= index <= 7:
                busy(True)
                summary, page = (Summary() if index == 3 else Evidence(index, query.text())), 0
                timer.start(1)
                return
            if index == 2:
                try:
                    sample, kind = document_hint(session.doc)
                except Exception as exc:
                    self.error(exc)
                    return
                original.setPlainText(sample)
                if kind:
                    from local_ai import dated_name
                    proposed.setPlainText(dated_name(sample, label(kind)))
                    status.setText(label(kind) + " · " + label("Bitte prüfen"))
                else:
                    status.setText(label("Keine eindeutige Zuordnung"))
                return
            source = original.toPlainText().strip()
            if not source or len(source) > 3800:
                status.setText(self.ui("Bitte einen Textausschnitt zwischen 1 und 3.800 Zeichen wählen."))
                return
            if not model_ready(path):
                status.setText(label("Lokales Modell fehlt"))
                return
            task = ("Korrigiere nur Rechtschreibung, Zeichensetzung, Grammatik und eindeutige OCR-Lesefehler im Satzkontext. "
                    "Bewahre unklare Wörter unverändert." if index == 0 else
                    "Formuliere den Text klarer, ohne seine Bedeutung zu ändern.")
            if index == 8:
                task = ("Erkläre den Inhalt in einfacher Sprache für Erwachsene. Schreibe kurze Sätze. "
                        "Erkläre schwierige Wörter, erhalte Verneinungen und Bedingungen. Erfinde nichts.")
            busy(True)
            engine.generate(source, task)

        changes.currentRowChanged.connect(lambda row: show_page(row) if 3 <= mode.currentIndex() <= 7 else None)
        timer.timeout.connect(scan)
        engine.status.connect(lambda _: status.setText(label("Offline-Analyse") + " …"))
        engine.finished.connect(show_suggestion)
        engine.failed.connect(failed)
        fetch.clicked.connect(download_model)
        mode.currentIndexChanged.connect(switch)
        original.textChanged.connect(edited)
        generate.clicked.connect(generate_text)
        query.textChanged.connect(clear)
        query.returnPressed.connect(generate.click)
        mode.setCurrentIndex(initial)
        switch()
        if initial == 6:
            generate_text()
        try:
            dialog.exec()
        finally:
            timer.stop()
            if transfer is not None:
                transfer.stop()
            engine.stop()
            dialog.deleteLater()

    def email_current_pdf(self):
        session = self.current
        if not session:
            selected, _ = QFileDialog.getOpenFileName(self, self.ui("PDF öffnen"), "", "PDF (*.pdf)")
            if not selected:
                return
            session = self.open_path(selected)
            if not session:
                return
        if session.changed and not self.save():
            return
        self.email_pdf(session.recovery_path, session.plan_source_stamp)

    def email_pdf(self, path, stamp):
        try:
            if (not path or path.suffix.lower() != ".pdf" or not path.is_file()
                    or stamp is None or file_signature(path) != stamp):
                self.error(self.ui("Datei geändert oder nicht verfügbar. Bitte erneut als Kopie speichern."))
                return
            result = compose_pdf_mail(path, int(self.winId()))
        except (AttributeError, OSError):
            result = -1
        if result not in (0, 1):  # user cancellation is normal
            self.offer_saved_result(path, saved=False)
            self.error(self.ui("Kein passendes E-Mail-Programm verfügbar. Öffne den Ordner und füge die PDF selbst an."))

    def prepare_send(self):
        session = self.current
        if not session:
            return
        if session.doc.needs_pass:
            self.error(self.ui("Diese Funktion ist für passwortgeschützte PDFs deaktiviert. Normale Kopien behalten ihren Schutz."))
            return
        options = QDialog(self)
        options.setWindowTitle(self.ui("Für den Versand fertig machen"))
        form = QFormLayout(options)
        privacy = QPushButton("Datenschutzprüfung" if self.ui_language=="de" else self.ui("KI · Datenschutzprüfung"))
        privacy.setAutoDefault(False)
        privacy.clicked.connect(lambda: self.ai_text(initial=6))
        form.addRow(privacy)
        pages = QLineEdit(f"1-{len(session.doc)}")
        pages.setToolTip(self.ui("Seiten und Reihenfolge, zum Beispiel 1, 3-5, 8"))
        form.addRow(self.ui("Seiten"), pages)
        ocr = QComboBox()
        languages = ocr_choices(self.ui, self.ocr_language())
        ocr.addItems([*languages, self.ui("Ohne Texterkennung")])
        ocr.setCurrentIndex(list(languages.values()).index(self.ocr_language()))
        form.addRow(self.ui("Texterkennung"), ocr)
        compression = QComboBox()
        compression.addItems([*COMPRESSION, "Ohne Bildkomprimierung"])
        form.addRow(self.ui("Bildqualität"), compression)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("Versandkopie vorbereiten"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        buttons.accepted.connect(options.accept)
        buttons.rejected.connect(options.reject)
        form.addRow(buttons)
        if options.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            indices = page_selection(pages.text(), len(session.doc))
            with tempfile.TemporaryDirectory() as folder, extract_pages(session.doc, indices) as copy:
                stage = Path(folder) / "Versandkopie.pdf"
                language = languages.get(ocr.currentText())
                added, failures = self.send_ocr(copy, indices, language)
                if added is None:
                    return
                profile = compression.currentText()
                if profile in COMPRESSION:
                    compressed_copy(copy, stage, profile)
                else:
                    save_copy(copy, stage)
                summary = f"{len(copy)} Seiten · {stage.stat().st_size / 1024:.1f} KB"
                if language:
                    summary += " · 1 Seite mit neuer Textebene" if added == 1 else f" · {added} Seiten mit neuer Textebene"
                if failures:
                    summary += "\nOhne neue Textebene: " + ", ".join(map(str, failures)) + " (Originalseiten)"
                with pdf.open(stage) as preview:
                    if not self.preview_send(preview, summary):
                        return
                target = self.output_path(" - Versand", "Versandkopie speichern")
                if target:
                    fd, temp = tempfile.mkstemp(suffix=".pdf", dir=target.parent)
                    os.close(fd)
                    try:
                        shutil.copyfile(stage, temp)
                        os.replace(temp, target)
                    finally:
                        Path(temp).unlink(missing_ok=True)
                    self.remember_pdf_folder(target.absolute().parent)
                    self.offer_saved_result(target)
                    self.statusBar().showMessage(self.ui_format('Versandkopie gespeichert: {0}', target.name), 6500)
        except Exception as exc:
            self.error(exc)

    def send_ocr(self, doc, indices, language):
        if not language:
            return 0, []
        progress = QProgressDialog(self.ui("Texterkennung für die Versandkopie …"), self.ui("Abbrechen"), 0, len(doc), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
        added, failures = 0, []
        try:
            for index, page in enumerate(doc):
                progress.setValue(index)
                QApplication.processEvents()
                if progress.wasCanceled():
                    return None, []
                if page.get_text().strip():
                    continue
                try:
                    recognize_page(page, language, root / "tessdata")
                    added += 1
                except (ValueError, RuntimeError):
                    failures.append(indices[index] + 1)
            return (None, []) if progress.wasCanceled() else (added, failures)
        finally:
            progress.close()

    def preview_send(self, doc, summary, title="Versandkopie prüfen", review_only=False):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        info = QLabel(summary)
        info.setWordWrap(True)
        layout.addWidget(info)
        pages = QComboBox()
        pages.addItems([f"Seite {index + 1}" for index in range(len(doc))])
        layout.addWidget(pages)
        area = QScrollArea()
        area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QLabel()
        area.setWidget(image)
        layout.addWidget(area, 1)

        def show_page(index):
            page = doc[index]
            rendered = pixmap(page, min(490 / page.rect.width, 550 / page.rect.height))
            image.setPixmap(rendered)
            image.resize(rendered.size())

        pages.currentIndexChanged.connect(show_page)
        if review_only:
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        else:
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            buttons.button(QDialogButtonBox.StandardButton.Save).setText(self.ui("Kopie speichern"))
            buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(660, 720)
        show_page(0)
        return dialog.exec() == QDialog.DialogCode.Accepted

    def dispatch_check(self, *, automatic=False):
        session = self.current
        if not session:
            return
        if session.doc.needs_pass:
            self.error(self.ui("Der Versandcheck benötigt eine PDF ohne Passwortschutz."))
            return
        text, ok = ("", True) if automatic else QInputDialog.getMultiLineText(self, "Versandcheck", "Ein Suchbegriff pro Zeile. Leer lassen, um nur versteckte Inhalte zu entfernen.")
        if not ok:
            return
        terms = list(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))
        try:
            with pdf.open(stream=session.doc.tobytes(), filetype="pdf") as copy:
                from document_assistant import private_candidates
                candidates = list(private_candidates(copy, self.ui("Mögliche persönliche Daten"))
                                  if automatic else redaction_candidates(copy, terms))
                if automatic:
                    from document_assistant import hidden_data
                    hidden = hidden_data(copy)
                if automatic and not candidates and not any(hidden):
                    QMessageBox.information(self, self.ui("Versandcheck"), self.ui("Keine Hinweise gefunden.") + " " + self.ui("Hinweise können fehlen. Bitte jede Seite prüfen."))
                    return
                options = ("Dokumenteigenschaften und XML-Metadaten entfernen",
                           "Eingebettete Dateien und Dateianhänge entfernen")
                description = f"{len(candidates)} Textbereiche gefunden. Markiere die Bereiche, die dauerhaft geschwärzt werden sollen."
                if automatic:
                    options = tuple(self.ui("Entfernen") + " · " + self.ui(k) for k in ("Metadaten", "Anlagen"))
                    description = (self.ui("Schwärzen") + " · " + self.ui("Versandkopie") +
                                   f" ({len(candidates)})\n" + self.ui("Hinweise können fehlen. Bitte jede Seite prüfen."))
                    description += "\n" + self.ui("Versteckte Daten prüfen") + " · " + " · ".join(
                        f"{self.ui(label)} ({count})" for label,count in zip(("Metadaten","Anlagen"),hidden))
                review = self.review_candidates(self.ui("Versandcheck"), copy, candidates, description, options)
                if not review or not (review[0] or any(review[1])):
                    return
                target = (self.output_path(" - " + self.ui("Versandkopie"), self.ui("Kopie speichern"))
                          if automatic else self.output_path(" - geprüft", "Geprüfte Versandkopie speichern"))
                if target is None:
                    return
                if target.resolve() == session.path.resolve() or (target.exists() and session.path.exists() and target.samefile(session.path)):
                    raise ValueError(self.ui("Bitte einen anderen Namen als den einer geöffneten PDF wählen."))
                if automatic:
                    terms = list(dict.fromkeys(value for i, rect, _ in review[0]
                                               if (value := copy[i].get_textbox(rect).strip())))
                by_page = {}
                for index, rect, _ in review[0]:
                    by_page.setdefault(index, []).append(rect)
                for index, rectangles in by_page.items():
                    page = copy[index]
                    check_pending_redactions(page)
                    for rect in rectangles:
                        page.add_redact_annot(rect, fill=(0, 0, 0), cross_out=False)
                    page.apply_redactions(images=pdf.PDF_REDACT_IMAGE_PIXELS,
                                          graphics=pdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
                clean_hidden(copy, *review[1])
                with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                    candidate = Path(folder) / "geprüft.pdf"
                    save_copy(copy, candidate)
                    with pdf.open(candidate) as saved:
                        if automatic and any(selected and count for selected,count in
                                             zip(review[1], hidden_data(saved))):
                            raise ValueError(self.ui("Versteckte Daten prüfen"))
                        findings = redaction_findings(saved, terms)
                        image_pages = [str(page.number + 1) for page in saved if page.get_image_info()]
                    os.replace(candidate, target)
            report = QMessageBox(self)
            report.setWindowTitle(self.ui("Versandcheck abgeschlossen"))
            report.setText(self.ui_format('{0}\n{1} Bereiche geschwärzt. {2} von {3} Suchbegriffen noch in prüfbaren Inhalten gefunden.', target.name, len(review[0]), len(findings), len(terms)))
            report.setInformativeText(self.ui("Bildpixel, Vektorschrift ohne Textebene, Skripte und Inhalte verbleibender Anlagen wurden "
                                      "nicht durchsucht. Die Prüfung ersetzt die Sichtprüfung der Versandkopie nicht."))
            details = [f"{term}\n" + "\n".join(locations) for term, locations in findings.items()]
            if image_pages:
                details.append(self.ui("KI · Bitte prüfen") + " · " + self.ui("Seiten") + " · " + ", ".join(image_pages))
            if details:
                report.setDetailedText("\n\n".join(details))
            report.exec()
        except Exception as exc:
            self.error(exc)

    def verify_redaction(self):
        folder = str(self.current.path.parent) if self.current else ""
        path, _ = QFileDialog.getOpenFileName(self, self.ui("Gespeicherte geschwärzte Kopie auswählen"), folder, "PDF-Dateien (*.pdf)")
        if not path:
            return
        text, ok = QInputDialog.getMultiLineText(self, "Schwärzung prüfen",
                                                "Welche Begriffe sollen aus der Kopie entfernt sein? Ein Begriff je Zeile.")
        terms = list(dict.fromkeys(term.strip() for term in text.splitlines() if term.strip()))
        if not ok or not terms:
            return
        try:
            with pdf.open(path) as copy:
                if not copy.is_pdf or copy.needs_pass:
                    raise ValueError("Bitte eine lesbare PDF ohne Passwortschutz auswählen.")
                findings = redaction_findings(copy, terms)
        except Exception as exc:
            self.error(exc)
            return
        report = QMessageBox(self)
        report.setWindowTitle(self.ui("Abschlussprüfung der Schwärzung"))
        report.setText(f"{Path(path).name}\n" + (f"{len(findings)} von {len(terms)} Suchbegriffen gefunden."
                                                  if findings else "Keiner der Suchbegriffe wurde gefunden."))
        report.setInformativeText(self.ui("Geprüft wurden auslesbarer Text, OCR-Text, Kommentare, Formularfelder, "
                                  "Lesezeichen, Metadaten und Anlagennamen. Bilder ohne Textebene und "
                                  "der Inhalt von Anlagen wurden nicht geprüft."))
        if findings:
            report.setDetailedText("\n\n".join(f"{term}\n" + "\n".join(locations)
                                                for term, locations in findings.items()))
        report.exec()


    def output_path(self, suffix, title):
        original = self.current.path
        suggested = original.with_stem(original.stem + suffix)
        target, _ = QFileDialog.getSaveFileName(self, title, str(suggested), "PDF-Dateien (*.pdf)")
        if not target:
            return None
        path = Path(target if target.lower().endswith(".pdf") else target + ".pdf")
        if any(path.resolve() == session.path.resolve() for session in self.sessions):
            self.error(self.ui("Bitte einen anderen Namen als den einer geöffneten PDF wählen."))
            return None
        return path

    def extract(self):
        session = self.current
        if not session:
            return
        if session.doc.needs_pass:
            self.error(self.ui("Diese Funktion ist für passwortgeschützte PDFs deaktiviert. Normale Kopien behalten ihren Schutz."))
            return
        selection, ok = QInputDialog.getText(self, self.ui("Seiten extrahieren"), self.ui("Seiten und Reihenfolge, z. B. 1, 3-5, 8"),
                                             text=str(session.page + 1))
        if not ok:
            return
        try:
            indices = page_selection(selection, len(session.doc))
            target = self.output_path(" - Auszug", "Ausgewählte Seiten speichern")
            if target:
                with extract_pages(session.doc, indices) as result:
                    save_copy(result, target)
                self.statusBar().showMessage(self.ui_format('{0} Seiten gespeichert: {1}', len(indices), target.name), 6500)
                self.offer_saved_result(target, self.ui_format("Seiten entnommen: {0}", len(indices)))
        except Exception as exc:
            self.error(exc)

    def export_visible_images(self):
        self.review_regions(False)

    def clean_document(self):
        self.review_regions(True)

    def review_regions(self, cleaning):
        if not self.current:
            return
        doc = self.current.doc
        title = self.ui("Dokument bereinigen" if cleaning else "Sichtbare Bilder exportieren")
        if doc.needs_pass or doc.is_encrypted or (cleaning and doc.get_sigflags() > 0):
            self.error(self.ui("Passwortgeschützte oder digital signierte PDF."))
            return
        if not doc.permissions & (pdf.PDF_PERM_MODIFY if cleaning else pdf.PDF_PERM_COPY):
            self.error(self.ui("Diese PDF beschränkt das Bearbeiten. Bitte das Eigentümerpasswort verwenden."))
            return
        items = []
        progress = QProgressDialog(title, self.ui("Abbrechen"), 0, len(doc), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(350)
        try:
            for page in doc:
                progress.setValue(page.number)
                if progress.wasCanceled() or not self.current or self.current.doc is not doc:
                    return
                check_pending_redactions(page)
                if cleaning:
                    hint = cleanup_hint(page)
                    if hint:
                        items.append(hint)
                else:
                    items.extend(image_regions(page))
        except Exception as exc:
            self.error(self.ui(str(exc)))
            return
        finally:
            progress.close()
            progress.deleteLater()
        if not items:
            QMessageBox.information(self, title, self.ui("Keine Vorschläge." if cleaning else "Keine Bilder gefunden."))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        all_items = QCheckBox(self.ui("Alle auswählen"))
        layout.addWidget(all_items)
        choices = QListWidget()
        layout.addWidget(choices)
        row = QHBoxLayout()
        layout.addLayout(row)
        previews = []
        for caption in (("Vorher", "Nachher") if cleaning else ("Vorschau",)):
            panel = QVBoxLayout()
            panel.addWidget(QLabel(self.ui(caption)))
            label = QLabel()
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            panel.addWidget(label)
            row.addLayout(panel)
            previews.append(label)
        for i, entry in enumerate(items, 1):
            desc = (self.ui("Leere Seite entfernen" if entry[1] is None else "Weiße Ränder kürzen")
                    if cleaning else f"{self.ui('Bild')} {i} · PNG")
            item = QListWidgetItem(f"{self.ui('Seite')} {entry[0]+1} · {desc}", choices)
            item.setCheckState(Qt.CheckState.Unchecked)
        buttons = QDialogButtonBox()
        save = buttons.addButton(self.ui("Kopie speichern" if cleaning else "Speichern"),
                                 QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.ui("Abbrechen"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        selected = set()

        def changed(item):
            i = choices.row(item)
            if item.checkState() == Qt.CheckState.Checked:
                selected.add(i)
            else:
                selected.discard(i)
            all_items.blockSignals(True)
            all_items.setChecked(len(selected) == len(items))
            all_items.blockSignals(False)
            save.setEnabled(bool(selected))

        def select_all(value):
            for i in range(len(items)):
                choices.item(i).setCheckState(Qt.CheckState.Checked if value else Qt.CheckState.Unchecked)

        def render_region(index):
            if index < 0:
                return
            number, clip = items[index][:2]
            page = doc[number]
            for label, rect in zip(previews, [page.rect, clip] if cleaning else [clip]):
                if rect is None:
                    label.setText(self.ui("Leere Seite entfernen"))
                    continue
                zoom = min(255/rect.width, 240/rect.height)
                pix = page.get_pixmap(matrix=pdf.Matrix(zoom, zoom), clip=rect)
                label.setPixmap(QPixmap.fromImage(QImage(pix.samples, pix.width, pix.height,
                                                         pix.stride, QImage.Format.Format_RGB888)))

        def preview(index):
            try:
                render_region(index)
            except Exception as exc:
                for label in previews:
                    label.clear()
                self.error(exc)

        choices.currentRowChanged.connect(preview)
        choices.itemChanged.connect(changed)
        all_items.toggled.connect(select_all)
        save.setEnabled(False)
        all_items.setChecked(not cleaning)
        choices.setCurrentRow(0)
        if not dialog.exec():
            return
        chosen = [items[i] for i in sorted(selected)]
        try:
            if cleaning:
                if sum(rect is None for _, rect in chosen) >= len(doc):
                    self.error(self.ui("Mindestens eine Seite behalten."))
                    return
                target = self.output_path(" - clean", self.ui("Kopie speichern"))
                if not target:
                    return
                cleaned_copy(doc, chosen, target)
            else:
                folder = QFileDialog.getExistingDirectory(self, title, str(self.current.path.parent))
                if not folder:
                    return
                target = export_regions(doc, chosen, folder)
            QMessageBox.information(self, title, str(target))
        except Exception as exc:
            self.error(exc)

    def compress_to_size(self):
        if not self.current:
            return
        doc = self.current.doc
        if doc.needs_pass or doc.is_encrypted or doc.get_sigflags() > 0:
            self.error(self.ui("Passwortgeschützte oder digital signierte PDF."))
            return
        if not doc.permissions & pdf.PDF_PERM_MODIFY:
            self.error(self.ui("Diese PDF beschränkt das Bearbeiten. Bitte das Eigentümerpasswort verwenden."))
            return
        mb, ok = QInputDialog.getDouble(self, self.ui("PDF auf Wunschgröße"),
                                        self.ui("Maximale Größe (MB)"), 5, 0.01, 10000, 2)
        if not ok:
            return
        target = self.output_path(" - kompakt", self.ui("Komprimierte Kopie speichern"))
        if not target:
            return
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                fits, size = sized_copy(doc, target, round(mb * 1_000_000))
            finally:
                QApplication.restoreOverrideCursor()
        except Exception as exc:
            self.error(exc)
            return
        if not fits:
            self.error(self.ui_format("Ziel nicht erreicht. Kleinste Kopie: {0} KB. Nichts gespeichert.", (size+999)//1000))
            return
        QMessageBox.information(self, self.ui("Komprimierung abgeschlossen"),
                                f"{target.name}\n{(size+999)//1000} KB")

    def compress(self):
        session = self.current
        if not session:
            return
        if session.doc.needs_pass:
            self.error(self.ui("Diese Funktion ist für passwortgeschützte PDFs deaktiviert. Normale Kopien behalten ihren Schutz."))
            return
        profile, ok = QInputDialog.getItem(self, self.ui("Scan-PDF verkleinern"),
                                          self.ui("Bildqualität der Kopie (Text und Formularfelder bleiben erhalten)"),
                                          list(COMPRESSION), editable=False)
        if not ok:
            return
        target = self.output_path(" - kompakt", "Komprimierte Kopie speichern")
        if not target:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            before, after = compressed_copy(session.doc, target, profile)
        except Exception as exc:
            self.error(exc)
            return
        finally:
            QApplication.restoreOverrideCursor()
        saved = max(0, round(100 * (before - after) / before))
        message = (f"{target.name}\n{before / 1024:.0f} KB → {after / 1024:.0f} KB · {saved} % kleiner"
                   if saved else f"{target.name}\nMit diesem Profil wurde die Kopie nicht merklich kleiner.")
        QMessageBox.information(self, self.ui("Komprimierung abgeschlossen"), message)

    def read_together(self):
        if not self.current:
            return
        if len(self.sessions) < 2:
            path, _ = QFileDialog.getOpenFileName(self, self.ui("Nebeneinander lesen"), "", "PDF (*.pdf)")
            if not path:
                return
            self.open_path(path)
            if len(self.sessions) < 2:
                return
            self.tabs.setCurrentIndex(0)
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Nebeneinander lesen"))
        layout = QHBoxLayout(dialog)
        split = QSplitter()
        layout.addWidget(split)
        current = self.tabs.currentIndex()
        for index in (current, (current+1) % len(self.sessions)):
            split.addWidget(ReadingPane(self, index))
        dialog.resize(1150, 780)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def compare(self):
        session = self.current
        if not session:
            return
        path, _ = QFileDialog.getOpenFileName(self, self.ui("Neuere PDF für den Vergleich auswählen"), "", "PDF-Dateien (*.pdf)")
        if not path:
            return
        try:
            with pdf.open(path) as other:
                if not other.is_pdf or other.needs_pass or not len(other):
                    raise ValueError("Bitte eine lesbare PDF ohne Passwortschutz auswählen.")
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    pairs = align_pages(session.doc, other)
                    dialog = CompareDialog(self, session.doc, other, (session.path.name, Path(path).name), pairs)
                finally:
                    QApplication.restoreOverrideCursor()
                dialog.exec()
        except Exception as exc:
            self.error(exc)

    def manage_ocr_dictionary(self):
        from ocr_review_state import show_vocabulary
        show_vocabulary(self)

    def read_aloud(self):
        if self.current:
            try:
                from read_aloud import show_reader
                show_reader(self, self.current.doc[self.current.page].get_text(sort=True))
            except Exception as exc:
                self.error(exc)

    def review_scan_quality(self):
        if self.current:
            try:
                from scan_review import show_quality
                show_quality(self, self.current.doc[self.current.page])
            except Exception as exc:
                self.error(exc)

    def review_ocr(self, doc, initial):
        dialog = QDialog(self)
        dialog.setLayoutDirection(self.layoutDirection())
        dialog.setWindowTitle(self.ui("OCR-Korrektur"))
        dialog.resize(1000, 900)
        layout = QVBoxLayout(dialog)
        notice = QLabel(self.ui("Wähle eine Textzeile, um ihre Position im Scan zu sehen. "
                        "Die Korrektur ändert nur die unsichtbare Textebene."))
        notice.setWordWrap(True)
        layout.addWidget(notice)
        selector = QSpinBox()
        selector.setRange(1, len(doc))
        selector.setValue(initial + 1)
        selector.setPrefix(self.ui("Seite") + " ")
        layout.addWidget(selector)
        confidence_button = QPushButton(self.ui("Unsichere Wörter prüfen"))
        review_language=None
        def check_confidence(next_open=False):
            nonlocal review_language
            from ocr_confidence import show_review
            from ocr_review_state import document_key
            remember()
            language, accepted = (review_language,True) if next_open and review_language else self.ask_ocr_language()
            if accepted:
                review_language=language
                saved=getattr(self,'_ocr_review_memory',{}).get((document_key(doc),selector.value()-1,language)) if next_open else None
                index = show_review(self, doc[selector.value() - 1], language, Path(__file__).with_name("tessdata"), lines,resume_record=saved,next_open=bool(next_open))
                if isinstance(index, int) and 0 <= index < len(lines):
                    rows.setCurrentCell(index, 0)
                    rows.scrollToItem(rows.item(index, 0))
                    rows.setFocus()
                    rows.editItem(rows.item(index, 0))
        confidence_button.clicked.connect(check_confidence)
        layout.addWidget(confidence_button)
        next_place=QPushButton(self.ui('Nächste offene Stelle'));next_place.setObjectName('ocrNextOpenWord')
        next_place.clicked.connect(lambda:check_confidence(True));layout.addWidget(next_place)
        saved_button=QPushButton(self.ui("Gespeicherte Prüfstände"))
        def saved_reviews():
            from ocr_review_state import checkpoints
            try:checkpoints(self,doc)
            except Exception as exc:self.error(exc)
        saved_button.clicked.connect(saved_reviews)
        layout.addWidget(saved_button)
        split = QSplitter()
        layout.addWidget(split, 1)
        area = QScrollArea()
        area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QLabel()
        area.setWidget(image)
        split.addWidget(area)
        rows = QTableWidget(0, 1)
        rows.setHorizontalHeaderLabels([self.ui("Erkannter Text · per Doppelklick bearbeiten")])
        rows.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        split.addWidget(rows)
        split.setSizes([490, 500])
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("Korrekturen übernehmen"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        def confirm_corrections():
            remember()
            from ocr_review_state import compare_corrections
            if compare_corrections(self,doc,edits):dialog.accept()
        buttons.accepted.connect(confirm_corrections)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        edits, lines = {}, []
        current = initial
        base = None
        scale = 1.0
        location_history=[]
        restoring_location=False
        location_loaded=False

        def remember_location():
            target=(current,rows.currentRow())
            if location_loaded and not restoring_location and target[1]>=0:
                if not location_history or location_history[-1]!=target:
                    location_history.append(target)
                    del location_history[:-100]
                back_location.setEnabled(bool(location_history))

        def remember():
            if not lines:
                return
            values = [rows.item(index, 0).text() for index in range(len(lines))]
            if values != [line[3] for line in lines]:
                edits[current] = values
            else:
                edits.pop(current, None)

        def highlight(index, *_):
            if base is None:
                return
            shown = QPixmap(base)
            if 0 <= index < len(lines):
                rect = lines[index][0] * doc[current].rotation_matrix
                painter = QPainter(shown)
                painter.fillRect(QRect(round(rect.x0 * scale), round(rect.y0 * scale), max(2, round(rect.width * scale)),
                                       max(2, round(rect.height * scale))), QColor(255, 190, 32, 125))
                painter.end()
            image.setPixmap(shown)
            image.resize(shown.size())

        def load(number):
            nonlocal lines, current, base, scale,location_loaded
            if number-1!=current:remember_location()
            remember()
            current = number - 1
            page = doc[current]
            lines = ocr_lines(page)
            scale = min(470 / page.rect.width, 570 / page.rect.height)
            base = pixmap(page, scale)
            values = edits.get(current, [line[3] for line in lines])
            rows.blockSignals(True)
            rows.setRowCount(len(values))
            for index, value in enumerate(values):
                rows.setItem(index, 0, QTableWidgetItem(value))
            rows.setCurrentCell(0, 0)
            rows.blockSignals(False)
            notice.setText(self.ui("Wähle eine Zeile zum Markieren. Ein Doppelklick ändert nur die unsichtbare Textebene."
                           if lines else "Diese Seite hat keine bearbeitbare Scan-Textebene. Führe bei Bedarf zuerst OCR aus."))
            highlight(0)
            location_loaded=True

            position_status()

        search_row=QHBoxLayout()
        class OCRSearchEdit(QLineEdit):
            def keyPressEvent(self,event):
                if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
                    self.returnPressed.emit();event.accept()
                else:super().keyPressEvent(event)
        search=OCRSearchEdit();search.setPlaceholderText(self.ui("OCR-Korrekturzeilen durchsuchen"));search.setObjectName("ocrLineSearch");search_row.addWidget(search)
        previous=QPushButton(self.ui("Vorherige Fundstelle"));previous.setObjectName("ocrSearchPrevious");search_row.addWidget(previous)
        following=QPushButton(self.ui("Nächste Fundstelle"));following.setObjectName("ocrSearchNext");search_row.addWidget(following)
        layout.insertLayout(2,search_row)
        search_status=QLabel();search_status.setObjectName("ocrSearchStatus");layout.insertWidget(3,search_status)
        import unicodedata,time,re
        from collections import OrderedDict
        normalize=lambda value:unicodedata.normalize('NFC',value)
        options=QHBoxLayout()
        scope=QComboBox();scope.setObjectName('ocrSearchScope')
        scope.addItems([self.ui('Alle Seiten'),self.ui('Aktuelle Seite'),self.ui('Seitenbereich')]);options.addWidget(scope)
        first_page=QSpinBox();first_page.setObjectName('ocrSearchFrom');first_page.setRange(1,len(doc));first_page.setValue(1)
        last_page=QSpinBox();last_page.setObjectName('ocrSearchTo');last_page.setRange(1,len(doc));last_page.setValue(len(doc))
        first_page.setAccessibleName(self.ui('Von Seite'));last_page.setAccessibleName(self.ui('Bis Seite'))
        options.addWidget(QLabel(self.ui('Von Seite')));options.addWidget(first_page)
        options.addWidget(QLabel(self.ui('Bis Seite')));options.addWidget(last_page)
        filters=QHBoxLayout()
        whole=QCheckBox(self.ui('Ganze Wörter'));whole.setObjectName('ocrSearchWhole');filters.addWidget(whole)
        sensitive=QCheckBox(self.ui('Groß-/Kleinschreibung beachten'));sensitive.setObjectName('ocrSearchCase');filters.addWidget(sensitive)
        for control,key in ((whole,'ocr/search-whole'),(sensitive,'ocr/search-case')):
            value=self.favorite_settings.value(key,False)
            control.setChecked(value is True or str(value).lower() in ('true','1'))
            control.toggled.connect(lambda checked,key=key:self.favorite_settings.setValue(key,checked))
        filters.addStretch()
        layout.insertLayout(3,options)
        layout.insertLayout(4,filters)
        activity=QHBoxLayout();progress_note=QLabel();progress_note.setObjectName('ocrSearchProgress');activity.addWidget(progress_note)
        stop=QPushButton(self.ui('Suche abbrechen'));stop.setObjectName('ocrSearchStop');stop.setEnabled(False);activity.addWidget(stop)
        layout.insertLayout(5,activity)
        preview_note=QLabel();preview_note.setObjectName('ocrSearchPreviewNote');layout.insertWidget(6,preview_note)
        preview=QListWidget();preview.setObjectName('ocrSearchResults');preview.setMaximumHeight(125);layout.insertWidget(7,preview)
        from PySide6.QtWidgets import QPlainTextEdit
        expand=QPushButton(self.ui('Ganze Trefferzeile anzeigen'));expand.setObjectName('ocrPreviewExpand')
        expand.setCheckable(True);expand.setAutoDefault(False);expand.setEnabled(False)
        full_text=QPlainTextEdit();full_text.setObjectName('ocrPreviewFullText');full_text.setReadOnly(True)
        full_text.setMaximumHeight(100);full_text.setAccessibleName(self.ui('Ganze Trefferzeile anzeigen'));full_text.hide()
        layout.insertWidget(8,full_text)
        def full_preview(*_):
            item=preview.currentItem()
            full_text.setExtraSelections([])
            full_text.setPlainText(item.data(Qt.ItemDataRole.UserRole+1) if item else '')
            expand.setEnabled(item is not None)
            full_text.setVisible(expand.isChecked() and item is not None)
        expand.toggled.connect(full_preview);preview.currentItemChanged.connect(full_preview)
        context=QCheckBox(self.ui('Zeile davor und danach anzeigen'));context.setObjectName('ocrPreviewContext')
        context.setEnabled(False)
        back_location=QPushButton(self.ui('Zur letzten Fundstelle zurück'));back_location.setObjectName('ocrLocationBack')
        back_location.setAutoDefault(False);back_location.setEnabled(False)
        copy_results=QPushButton(self.ui('Ausgewählte Treffer kopieren'));copy_results.setObjectName('ocrResultsCopy')
        copy_results.setAutoDefault(False);copy_results.setEnabled(False)
        preview.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        result_tools=QHBoxLayout();result_tools.addWidget(context);result_tools.addWidget(back_location);result_tools.addWidget(copy_results)
        layout.insertLayout(9,result_tools)
        copy_note=QLabel();copy_note.setObjectName('ocrCopyStatus');copy_note.setWordWrap(True);layout.insertWidget(10,copy_note)
        def context_preview(*_):
            item=preview.currentItem();context.setEnabled(item is not None)
            line_start=0
            if item is not None and context.isChecked():
                page,index=item.data(Qt.ItemDataRole.UserRole)
                remember();values=normalized_lines(page)
                full_text.setPlainText('\n'.join(values[max(0,index-1):index+2]))
                if index:line_start=len(values[index-1])+1
                full_text.setVisible(True)
            else:full_preview()
            full_text.setExtraSelections([])
            if item is not None:
                from PySide6.QtWidgets import QTextEdit
                from PySide6.QtGui import QTextCursor,QTextFormat
                value=item.data(Qt.ItemDataRole.UserRole+1)
                text=full_text.toPlainText()
                utf16=lambda index:len(text[:index].encode('utf-16-le'))//2
                selected=[]
                line=QTextEdit.ExtraSelection();line.cursor=QTextCursor(full_text.document())
                line.cursor.setPosition(utf16(line_start));line.cursor.setPosition(utf16(line_start+len(value)),QTextCursor.MoveMode.KeepAnchor)
                color=full_text.palette().highlight().color();color.setAlpha(55)
                line.format.setBackground(color);line.format.setProperty(QTextFormat.Property.FullWidthSelection,True);selected.append(line)
                for left,right in match_spans(value):
                    word=QTextEdit.ExtraSelection();word.cursor=QTextCursor(full_text.document())
                    word.cursor.setPosition(utf16(line_start+left));word.cursor.setPosition(utf16(line_start+right),QTextCursor.MoveMode.KeepAnchor)
                    word.format.setBackground(QColor('#ffd166'));word.format.setForeground(QColor('#111111'));word.format.setFontWeight(700);selected.append(word)
                full_text.setExtraSelections(selected)
        context.toggled.connect(context_preview);preview.currentItemChanged.connect(context_preview)
        expand.toggled.connect(context_preview)
        def copy_selected():
            selected=sorted(preview.selectedItems(),key=preview.row)
            if not selected:return
            text='\n'.join(self.ui('Seite {0}').format(item.data(Qt.ItemDataRole.UserRole)[0]+1)+' · '+item.data(Qt.ItemDataRole.UserRole+1) for item in selected)
            QApplication.clipboard().setText(text)
            copy_note.setText(self.ui('{0} Treffer kopiert').format(len(selected)))
        copy_results.clicked.connect(copy_selected)
        preview.itemSelectionChanged.connect(lambda:copy_results.setEnabled(bool(preview.selectedItems())))
        # Keep at most 200 rendered rows, including when browsing very large results.
        import html
        preview_offset=0
        preview_navigation=QHBoxLayout()
        earlier=QPushButton(self.ui('Vorherige 200 Treffer'));earlier.setObjectName('ocrPreviewEarlier');preview_navigation.addWidget(earlier)
        more=QPushButton(self.ui('Weitere 200 Treffer'));more.setObjectName('ocrPreviewMore');preview_navigation.addWidget(more)
        preview_navigation.addWidget(expand)
        layout.insertLayout(9,preview_navigation)
        group_row=QHBoxLayout();group_row.addWidget(QLabel(self.ui('Treffergruppe')))
        class ResultGroupSpin(QSpinBox):
            def keyPressEvent(self,event):
                if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter):go_group();event.accept()
                else:super().keyPressEvent(event)
        group=ResultGroupSpin();group.setObjectName('ocrPreviewGroup');group.setRange(1,1);group.setKeyboardTracking(False);group.setAccessibleName(self.ui('Treffergruppe'));group_row.addWidget(group)
        jump_group=QPushButton(self.ui('Zur Treffergruppe'));jump_group.setObjectName('ocrPreviewGroupGo');jump_group.setAutoDefault(False);group_row.addWidget(jump_group)
        reset_search=QPushButton(self.ui('Suchoptionen zurücksetzen'));reset_search.setObjectName('ocrSearchReset');reset_search.setAutoDefault(False);group_row.addWidget(reset_search)
        group.setEnabled(False);jump_group.setEnabled(False)
        layout.insertLayout(10,group_row)
        previews=[];pages=[];matcher=None
        def match_spans(value):
            if matcher is None:return []
            folded='';mapping=[]
            for index,char in enumerate(value):
                part=char if sensitive.isChecked() else char.casefold()
                folded+=part;mapping.extend([index]*len(part))
            return [(mapping[m.start()],mapping[m.end()-1]+1) for m in matcher.finditer(folded) if m.end()>m.start()]
        def excerpt(value):
            spans=match_spans(value)
            start=max(0,spans[0][0]-45) if spans else 0;end=min(len(value),start+180)
            chunks=[];cursor=start
            for left,right in spans:
                if left>=end:break
                if right<=start:continue
                left=max(start,left);right=min(end,right)
                if left<cursor:continue
                chunks.append(html.escape(value[cursor:left]));chunks.append('<b style="background-color:#ffd166;color:#111">'+html.escape(value[left:right])+'</b>');cursor=right
            chunks.append(html.escape(value[cursor:end]))
            return ('…' if start else '')+''.join(chunks)+('…' if end<len(value) else '')
        def show_previews():
            copy_note.clear()
            preview.clear()
            selected=matches[preview_offset:preview_offset+200] if matcher is not None else []
            for target in selected:
                value=normalized_lines(target[0])[target[1]]
                prefix=self.ui('Seite {0}').format(target[0]+1)+' · '
                item=QListWidgetItem();item.setData(Qt.ItemDataRole.UserRole,target)
                item.setData(Qt.ItemDataRole.UserRole+1,value)
                item.setData(Qt.ItemDataRole.AccessibleTextRole,prefix+value);preview.addItem(item)
                label=QLabel(html.escape(prefix)+excerpt(value));label.setTextFormat(Qt.TextFormat.RichText)
                label.setStyleSheet('color:#143652;background-color:#f2f6fc;padding:2px;')
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                label.setAccessibleName(prefix+value);label.ensurePolished()
                size=label.sizeHint();size.setHeight(max(size.height(),label.fontMetrics().height())+6)
                item.setSizeHint(size);preview.setItemWidget(item,label)
            if preview_offset:
                preview_note.setText(self.ui('Vorschau: {0}–{1} von {2} passenden Zeilen').format(preview_offset+1,preview_offset+len(selected),len(matches)))
            else:preview_note.setText(self.ui('Vorschau: {0} von {1} passenden Zeilen').format(len(selected),len(matches)))
            earlier.setEnabled(preview_offset>0);more.setEnabled(preview_offset+200<len(matches))
            group.setMaximum(max(1,(len(matches)+199)//200));group.setValue(preview_offset//200+1)
            group.setEnabled(bool(matches));jump_group.setEnabled(bool(matches))
            if selected:preview.setCurrentRow(0)
            context_preview()
        def preview_page(direction):
            nonlocal preview_offset
            if worker.isActive() or search_timer.isActive():return
            preview_offset=max(0,min(max(0,((len(matches)-1)//200)*200),preview_offset+direction*200))
            show_previews()
        earlier.clicked.connect(lambda:preview_page(-1));more.clicked.connect(lambda:preview_page(1))
        def go_group():
            nonlocal preview_offset
            if worker.isActive() or search_timer.isActive():return
            group.interpretText();preview_offset=(group.value()-1)*200;show_previews()
        jump_group.clicked.connect(go_group)
        def go_location(target):
            if target!=(current,rows.currentRow()) and target[0]==current:remember_location()
            selector.setValue(target[0]+1);rows.setCurrentCell(target[1],0);rows.scrollToItem(rows.item(target[1],0));position_status()
        def return_location():
            nonlocal restoring_location
            if not location_history:return
            target=location_history.pop();restoring_location=True
            try:
                cancel_search();go_location(target)
            finally:restoring_location=False
            back_location.setEnabled(bool(location_history))
        back_location.clicked.connect(return_location)
        def jump_preview(item):
            target=item.data(Qt.ItemDataRole.UserRole)
            if target is not None:
                go_location(target)
        preview.itemClicked.connect(jump_preview)
        preview.itemActivated.connect(jump_preview)
        def cancel_search():
            nonlocal preview_offset
            preview_offset=0
            search_timer.stop();worker.stop();stop.setEnabled(False)
            matches.clear();previews.clear();show_previews()
            previous.setEnabled(False);following.setEnabled(False)
            search_status.setText(self.ui('Suche abgebrochen'))
        stop.clicked.connect(cancel_search)
        cache=OrderedDict();cache_chars=0
        matches=[];scan_page=0;query='';destination=(1,True);origin=(0,0)
        search_timer=QTimer(dialog);search_timer.setSingleShot(True);search_timer.setInterval(220)
        worker=QTimer(dialog);worker.setInterval(0)
        def position_status(*_):
            if worker.isActive() or search_timer.isActive():return
            here=(current,rows.currentRow())
            if here in matches:
                search_status.setText(self.ui('Fundstelle {0} von {1} · Seite {2}').format(matches.index(here)+1,len(matches),current+1))
            else:search_status.setText(self.ui('{0} passende Zeilen').format(len(matches)))
        def normalized_lines(number):
            nonlocal cache_chars
            # Drafts are always read afresh; the document itself stays unchanged in this dialog.
            if number in edits:return [normalize(value) for value in edits[number]]
            if number in cache:
                cache.move_to_end(number);return cache[number]
            values=[normalize(line[3]) for line in ocr_lines(doc[number])]
            size=sum(len(value) for value in values)
            if size<=8000000:
                while cache and (cache_chars+size>8000000 or len(cache)>=2000):
                    _,removed=cache.popitem(last=False);cache_chars-=sum(len(value) for value in removed)
                cache[number]=values;cache_chars+=size
            return values
        def scan_step():
            nonlocal scan_page
            deadline=time.monotonic()+0.012;processed=0
            try:
                while scan_page<len(pages) and processed<8:
                    number=pages[scan_page]
                    for index,value in enumerate(normalized_lines(number)):
                        found=matcher.search(value if sensitive.isChecked() else value.casefold())
                        if found:
                            target=(number,index);matches.append(target)

                    scan_page+=1;processed+=1
                    if time.monotonic()>=deadline:break
            except Exception as exc:
                cancel_search();self.error(exc);return
            progress_note.setText(self.ui('Seite {0} von {1}').format(scan_page,len(pages)))
            if scan_page<len(pages):
                if not worker.isActive():worker.start()
                return
            worker.stop();stop.setEnabled(False);show_previews();previous.setEnabled(bool(matches));following.setEnabled(bool(matches))
            if matches:
                direction,first=destination
                if first:target=matches[0]
                elif direction>0:target=next((item for item in matches if item>origin),matches[0])
                else:target=next((item for item in reversed(matches) if item<origin),matches[-1])
                go_location(target)
            position_status()
        def find_line(direction=1,first=False):
            nonlocal scan_page,query,destination,origin,pages,matcher,preview_offset
            search_timer.stop();worker.stop();remember()
            preview_offset=0
            query=normalize(search.text().strip());matches.clear();previews.clear();show_previews();scan_page=0
            if not sensitive.isChecked():query=query.casefold()
            pattern=re.escape(query)
            if whole.isChecked():pattern=r'(?<!\w)'+pattern+r'(?!\w)'
            matcher=re.compile(pattern)
            pages=list(range(len(doc))) if scope.currentIndex()==0 else ([current] if scope.currentIndex()==1 else list(range(first_page.value()-1,last_page.value())))
            destination=(direction,first);origin=(current,rows.currentRow())
            previous.setEnabled(False);following.setEnabled(False)
            if not query:stop.setEnabled(False);position_status();return
            stop.setEnabled(True);search_status.setText(self.ui('Suche läuft …'));scan_step()
        def schedule_search(*_):
            nonlocal preview_offset
            preview_offset=0
            worker.stop();matches.clear();previews.clear();show_previews();previous.setEnabled(False);following.setEnabled(False);stop.setEnabled(False);progress_note.clear()
            if not search.text().strip():search_timer.stop();position_status();return
            stop.setEnabled(True);search_status.setText(self.ui('Suche läuft …'));search_timer.start()
        def update_options(*_):
            first_page.setEnabled(scope.currentIndex()==2);last_page.setEnabled(scope.currentIndex()==2)
            schedule_search()
        def range_start(value):
            last_page.setMinimum(value);update_options()
        def range_end(value):
            first_page.setMaximum(value);update_options()
        scope.currentIndexChanged.connect(update_options)
        first_page.valueChanged.connect(range_start);last_page.valueChanged.connect(range_end)
        whole.toggled.connect(schedule_search);sensitive.toggled.connect(schedule_search)
        def reset_options():
            for control in (whole,sensitive,scope,first_page,last_page):control.blockSignals(True)
            try:
                whole.setChecked(False);sensitive.setChecked(False);scope.setCurrentIndex(0)
                first_page.setMaximum(len(doc));last_page.setMinimum(1)
                first_page.setValue(1);last_page.setValue(len(doc))
                for key in ('ocr/search-whole','ocr/search-case'):self.favorite_settings.setValue(key,False)
            finally:
                for control in (whole,sensitive,scope,first_page,last_page):control.blockSignals(False)
            update_options()
        reset_search.clicked.connect(reset_options)
        first_page.setEnabled(False);last_page.setEnabled(False)
        worker.timeout.connect(scan_step);search_timer.timeout.connect(lambda:find_line(first=True))
        search.returnPressed.connect(lambda:find_line())
        search.textChanged.connect(schedule_search)
        rows.itemChanged.connect(schedule_search)
        rows.currentCellChanged.connect(position_status)
        previous.clicked.connect(lambda:find_line(-1));following.clicked.connect(lambda:find_line())
        selector.valueChanged.connect(lambda *_:schedule_search() if scope.currentIndex()==1 and not restoring_location else None)
        dialog.finished.connect(lambda *_:(search_timer.stop(),worker.stop()))
        previous.setEnabled(False);following.setEnabled(False)
        next_pending=QPushButton(self.ui('Nächste Seite mit offenen Prüfungen'));next_pending.setObjectName('ocrNextPendingPage');layout.insertWidget(4,next_pending)
        pending_note=QLabel(self.ui('Seiten ohne passenden Prüfstand gelten weiterhin als nicht geprüft.'));pending_note.setWordWrap(True);layout.insertWidget(5,pending_note)
        def open_next_pending():
            from ocr_review_state import next_pending_record,open_record
            try:
                r=next_pending_record(self,doc,current)
                if r is None:pending_note.setText(self.ui('Keine weiteren erfassten offenen Prüfungen.'));return
                selector.setValue(r['page']+1);open_record(self,doc,r,first_open=True)
            except Exception as exc:self.error(exc)
        next_pending.clicked.connect(open_next_pending)
        # One local disclosure frees document space without resetting search state.
        tool_panel=QWidget();tool_panel.setObjectName('ocrSearchTools')
        tool_layout=QVBoxLayout(tool_panel);tool_layout.setContentsMargins(0,0,0,0)
        for element in (options,filters,preview_note,preview,full_text,preview_navigation,group_row,result_tools,copy_note,confidence_button,saved_button,next_pending,pending_note):
            if isinstance(element,QWidget):layout.removeWidget(element);tool_layout.addWidget(element)
            else:layout.removeItem(element);tool_layout.addLayout(element)
        disclosure=QPushButton(self.ui('Suchwerkzeuge einklappen'));disclosure.setObjectName('ocrToolsToggle')
        disclosure.setCheckable(True);disclosure.setChecked(True);disclosure.setAutoDefault(False)
        help_button=QPushButton(self.ui('Kurzhilfe'));help_button.setObjectName('ocrToolsHelp');help_button.setCheckable(True);help_button.setAutoDefault(False)
        tool_header=QHBoxLayout();tool_header.addWidget(disclosure);tool_header.addWidget(help_button)
        tool_scroll=QScrollArea();tool_scroll.setObjectName('ocrSearchToolsScroll');tool_scroll.setWidgetResizable(True)
        tool_scroll.setWidget(tool_panel);tool_scroll.setMaximumHeight(420)
        tool_index=layout.indexOf(search_status)+1;layout.insertLayout(tool_index,tool_header);layout.insertWidget(tool_index+1,tool_scroll)
        help_selection=self.ui('Mit Strg einzelne Treffer auswählen, mit Umschalt einen Bereich markieren. Kopiert werden nur ausgewählte Zeilen der aktuellen Treffergruppe mit Seitenzahlen.')
        help_return=self.ui('Zur vorherigen Position zurückkehren. Suchtext und Korrekturentwürfe bleiben erhalten; eine laufende Suche wird beendet.')
        help_context=self.ui('Die markierte Zeile ist die Fundstelle; hervorgehobene Wörter passen zur Suche. Nachbarzeilen dienen nur der Orientierung.')
        help_note=QLabel('\n\n'.join((help_selection,help_return,help_context)));help_note.setObjectName('ocrToolsHelpText');help_note.setWordWrap(True);help_note.hide();tool_layout.insertWidget(0,help_note)
        preview.setToolTip(help_selection);copy_results.setToolTip(help_selection);back_location.setToolTip(help_return);context.setToolTip(help_context);full_text.setToolTip(help_context)
        disclosure.toggled.connect(tool_scroll.setVisible)
        disclosure.toggled.connect(lambda checked:disclosure.setText(self.ui('Suchwerkzeuge einklappen' if checked else 'Suchwerkzeuge anzeigen')))
        def show_tool_help(checked):
            if checked:disclosure.setChecked(True)
            help_note.setVisible(checked)
            if checked:QTimer.singleShot(0,lambda:tool_scroll.ensureWidgetVisible(help_note))
        help_button.toggled.connect(show_tool_help)
        selector.valueChanged.connect(load)
        rows.currentCellChanged.connect(highlight)
        load(initial + 1)
        accepted=dialog.exec()
        search_timer.stop();worker.stop()
        if accepted == QDialog.DialogCode.Accepted:
            remember()
            return edits
        return {}

    def correct_ocr(self):
        session = self.current
        if not session:
            return
        try:
            edits = self.review_ocr(session.doc, session.page)
            if not edits:
                return
            session.checkpoint("OCR-Text korrigieren")
            try:
                for page, values in edits.items():
                    replace_ocr_layer(session.doc[page], values)
            except Exception:
                session.undo()
                raise
            self.changed()
        except Exception as exc:
            self.error(exc)

    def ocr_language(self):
        return valid_language(self.favorite_settings.value("ocr/language", "deu+eng"))

    def ask_ocr_language(self):
        dialog = QDialog(self)
        dialog.setLayoutDirection(self.layoutDirection())
        dialog.setWindowTitle(self.ui("OCR-Sprache"))
        dialog.resize(430, 540)
        layout = QVBoxLayout(dialog)
        notice = QLabel(self.ui("Eine oder mehrere Dokumentsprachen auswählen. Nur benötigte Sprachen wählen."))
        notice.setWordWrap(True)
        layout.addWidget(notice)
        listing = QListWidget()
        selected = self.ocr_language().split('+')
        # Preserve priority: previously selected languages are listed first.
        for code in selected + [code for code in OCR_LANGUAGES if code not in selected]:
            item = QListWidgetItem(f"{OCR_LANGUAGES[code]} ({code})")
            item.setData(Qt.ItemDataRole.UserRole, code)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if code in selected else Qt.CheckState.Unchecked)
            listing.addItem(item)
        layout.addWidget(listing)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("OK"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        def selection():
            return '+'.join(listing.item(i).data(Qt.ItemDataRole.UserRole) for i in range(listing.count())
                            if listing.item(i).checkState() == Qt.CheckState.Checked)
        listing.itemChanged.connect(lambda _: buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(selection())))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        value = selection()
        dialog.deleteLater()
        return value, accepted

    def choose_ocr_language(self):
        languages = ocr_choices(self.ui)
        label, ok = self.ask_ocr_language()
        code = languages.get(label, label)
        if ok and code == valid_language(code):
            self.favorite_settings.setValue("ocr/language", code)

    def show_ocr_report(self, session, results):
        dialog = QDialog(self)
        dialog.setLayoutDirection(self.layoutDirection())
        dialog.setWindowTitle(self.ui("Texterkennung abgeschlossen"))
        dialog.resize(800, 480)
        layout = QVBoxLayout(dialog)
        table = QTableWidget(len(results), 3)
        table.setHorizontalHeaderLabels([self.ui("Seite"), self.ui("Status"), self.ui("Details")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        labels = {'added': 'Text ergänzt', 'existing': 'Bereits durchsuchbar',
                  'failed': 'Fehlgeschlagen', 'cancelled': 'Nicht bearbeitet (Abbruch)'}
        for row, (index, state, reason) in enumerate(results):
            for col, value in enumerate((str(index + 1), self.ui(labels[state]), self.ui(reason))):
                table.setItem(row, col, QTableWidgetItem(value))
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        jump = buttons.addButton(self.ui("Zur Seite"), QDialogButtonBox.ButtonRole.ActionRole)
        def go():
            row = table.currentRow()
            if session in self.sessions and 0 <= row < len(results) and results[row][0] < len(session.doc):
                self.tabs.setCurrentIndex(self.sessions.index(session))
                session.page = results[row][0]
                self.refresh_thumbs()
                self.render()
                dialog.accept()
        jump.clicked.connect(go)
        table.cellDoubleClicked.connect(lambda *_: go())
        jump.setEnabled(bool(results))
        if results:
            table.setCurrentCell(0, 0)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def ocr(self, whole_document=False):
        session = self.current
        if not session:
            return
        choices = ocr_choices(self.ui)
        choice, ok = self.ask_ocr_language()
        if not ok:
            return
        language = choices.get(choice, choice)
        if language != valid_language(language):
            return
        self.favorite_settings.setValue("ocr/language", language)
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
        indices = range(len(session.doc)) if whole_document else [session.page]
        try:
            session.checkpoint("Texterkennung ausführen")
        except Exception as exc:
            self.error(exc)
            return
        progress = QProgressDialog(self.ui("Scan-Seiten werden erkannt …"), self.ui("Nach aktueller Seite abbrechen"), 0, len(indices), self)
        progress.setWindowTitle(self.ui("Texterkennung"))
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0 if whole_document else 600)
        added, skipped, failed, cancelled = 0, 0, [], False
        results = []
        try:
            for offset, index in enumerate(indices):
                progress.setLabelText(self.ui_format('Seite {0} von {1}', index + 1, len(session.doc)))
                progress.setValue(offset)
                QApplication.processEvents()
                if progress.wasCanceled():
                    cancelled = True
                    results.extend((remaining, 'cancelled', '') for remaining in list(indices)[offset:])
                    break
                try:
                    page = session.doc[index]
                    if page.get_text().strip():
                        skipped += 1
                        results.append((index, 'existing', ''))
                        continue
                    recognize_page(page, language, root / "tessdata")
                    added += 1
                    results.append((index, 'added', ''))
                except Exception as exc:
                    failed.append((index + 1, str(exc)))
                    results.append((index, 'failed', str(exc)))
        finally:
            progress.close()
        if added:
            self.changed()
        else:
            session.history.pop()
        self.show_ocr_report(session, results)


    def text_at(self, page, point):
        target = next((span for direction, span in text_spans(page)
                       if direction == (1.0, 0.0) and span.get("alpha", 255)
                       and pdf.Rect(span["bbox"]).contains(point)), None)
        if not target:
            raise ValueError("Hier wurde kein horizontaler Text gefunden.")
        return target

    def correct_text(self, page, point):
        target = self.text_at(page, point)
        value, ok = QInputDialog.getText(self, self.ui("Text korrigieren"),
                                        self.ui("Neuer Text (wird in einer Standardschrift gesetzt)"),
                                        text=target["text"])
        if not ok or value == target["text"]:
            return False
        session = self.current
        session.checkpoint("Text korrigieren")
        try:
            replace_span(page, target, value)
        except UnicodeEncodeError as exc:
            session.undo()
            raise ValueError("Die Korrektur unterstützt deutsche und westeuropäische Zeichen.") from exc
        except Exception:
            session.undo()
            raise
        return True


    def changed(self, refresh=True):
        self.mark_changed(self.current)
        self.write_recovery()
        if refresh:
            self.refresh_thumbs()
        self.render()

    def mark_changed(self, session):
        if session is self.current:
            self.clear_measure_draft()
        self.clear_page_cache(session)
        session.redo_stack.clear()
        session.changed = True
        session.recovery_dirty = True
        self.tabs.setTabText(self.sessions.index(session), session.path.name + " *")

    def transfer_page(self, source, page, destination, index, move=False):
        if (source is destination or source.doc.needs_pass or destination.doc.needs_pass
                or not 0 <= page < len(source.doc) or not 0 <= index <= len(destination.doc)):
            raise ValueError("Bitte zwei verschiedene ungeschützte PDFs und eine gültige Seite auswählen.")
        if move and len(source.doc) == 1:
            raise ValueError("Die letzte Seite eines Dokuments kann nur kopiert werden.")
        destination.checkpoint("Seite verschieben" if move else "Seite kopieren")
        source_checkpoint = None
        try:
            if move:
                source.checkpoint("Seite verschieben")
                source_checkpoint = source.history[-1]
            destination.doc.insert_pdf(source.doc, from_page=page, to_page=page, start_at=index)
            if move:
                source.doc.delete_page(page)
                source.page = min(source.page - int(source.page > page), len(source.doc) - 1)
        except Exception:
            if source_checkpoint is not None:
                source.undo()
            destination.undo()
            raise
        destination.page = index
        self.mark_changed(destination)
        if move:
            self.mark_changed(source)
            self.transfer_history.append((source, source_checkpoint, destination, destination.history[-1]))
        self.transfer_history[:] = [record for record in self.transfer_history if any(
            session in self.sessions and any(entry is marker for entry in session.history)
            for session, marker in ((record[0], record[1]), (record[2], record[3])))]
        self.write_recovery()
        self.refresh_thumbs()
        self.render()

    def page_transfer_dialog(self):
        while len(self.sessions) < 2:
            before = len(self.sessions)
            self.open_files()
            if len(self.sessions) == before:
                return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Seiten zwischen PDFs"))
        dialog.resize(750, 550)
        layout = QVBoxLayout(dialog)
        info = QLabel(self.ui("Ziehe eine Seite zwischen die Miniaturen des anderen Dokuments. "
                      "Links zu Seiten, die nicht mit übertragen werden, können entfallen."))
        info.setWordWrap(True)
        layout.addWidget(info)
        move = QCheckBox(self.ui("Seite verschieben"))
        layout.addWidget(move)
        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        selectors, lists = [], []

        def transfer(from_list, row, to_list, index):
            a, b = (selectors[lists.index(item)].currentIndex() for item in (from_list, to_list))
            if move.isChecked() and len(self.sessions[a].doc) == 1:
                self.error(self.ui("Die letzte Seite eines Dokuments kann nur kopiert werden."))
                return False
            try:
                self.transfer_page(self.sessions[a], row, self.sessions[b], index, move.isChecked())
                refresh(lists.index(from_list))
                refresh(lists.index(to_list))
                to_list.setCurrentRow(index)
                return True
            except Exception as exc:
                self.error(exc)
                return False

        def refresh(side):
            listing = lists[side]
            doc = self.sessions[selectors[side].currentIndex()].doc
            listing.clear()
            for page in doc:
                item = QListWidgetItem(f"Seite {page.number + 1}")
                if page.number < 80:
                    scale = 78 / max(page.rect.width, page.rect.height)
                    item.setIcon(QIcon(pixmap(page, scale)))
                listing.addItem(item)
            listing.setCurrentRow(0)

        for side in range(2):
            column = QVBoxLayout()
            columns.addLayout(column, 1)
            selector = QComboBox()
            selector.addItems([session.path.name for session in self.sessions])
            selector.setCurrentIndex(side)
            selector.currentIndexChanged.connect(lambda _, index=side: refresh(index))
            selectors.append(selector)
            column.addWidget(selector)
            listing = TransferList(transfer)
            listing.setIconSize(QSize(78, 78))
            lists.append(listing)
            column.addWidget(listing, 1)
            refresh(side)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        for label, a, b in (("Auswahl nach rechts", 0, 1), ("Auswahl nach links", 1, 0)):
            button = buttons.addButton(label, QDialogButtonBox.ButtonRole.ActionRole)
            button.clicked.connect(lambda _, a=a, b=b: transfer(lists[a], lists[a].currentRow(), lists[b],
                                                                  max(0, lists[b].currentRow())))
        layout.addWidget(buttons)
        dialog.exec()

    def edit_page(self, operation, amount=0):
        session = self.current
        if not session:
            return
        index = session.page
        count = len(session.doc)
        if operation == "move" and not 0 <= index + amount < count:
            return
        if operation == "delete":
            if count == 1:
                self.error(self.ui("Die letzte Seite kann nicht gelöscht werden."))
                return
            if QMessageBox.question(self, self.ui("Seite löschen"), self.ui_format('Seite {0} löschen?', index + 1)) != QMessageBox.StandardButton.Yes:
                return
        try:
            session.checkpoint({"rotate": "Seite drehen", "move": "Seite umsortieren", "delete": "Seite löschen"}[operation])
            if operation == "rotate":
                page = session.doc[index]
                page.set_rotation((page.rotation + amount) % 360)
            elif operation == "delete":
                session.doc.delete_page(index)
                session.page = min(index, count - 2)
            elif operation == "move":
                order = list(range(count))
                order[index], order[index + amount] = order[index + amount], order[index]
                session.doc.select(order)
                session.page += amount
            self.changed()
        except Exception as exc:
            self.error(exc)

    def append(self):
        if not self.current:
            return
        path, _ = QFileDialog.getOpenFileName(self, self.ui("PDF anhängen"), "", "PDF-Dateien (*.pdf)")
        if not path:
            return
        try:
            with pdf.open(path) as other:
                if not other.is_pdf or other.needs_pass:
                    raise ValueError("Bitte eine PDF ohne Passwortschutz auswählen.")
                self.current.checkpoint("PDF anhängen")
                self.current.doc.insert_pdf(other)
            self.changed()
        except Exception as exc:
            self.error(exc)

    def search(self):
        session = self.current
        if not session:
            return
        query, ok = QInputDialog.getText(self, self.ui("Text suchen"), self.ui("Suchbegriff"), text=self.search_text)
        if not ok:
            return
        previous = self.search_text
        self.search_text = query.strip()
        if self.search_text:
            start = session.page + int(previous == self.search_text)
            for offset in range(len(session.doc)):
                index = (start + offset) % len(session.doc)
                if session.doc[index].search_for(self.search_text):
                    self.thumbs.setCurrentRow(index)
                    self.render()
                    return
            self.statusBar().showMessage(self.ui("Kein Treffer."), 4500)
        self.render()

    def search_folder(self):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        folder = QFileDialog.getExistingDirectory(self, self.ui("PDF-Ordner durchsuchen"),
                                                   settings.value("search/folder", "", str))
        if not folder:
            return
        options = self.folder_search_options(Path(folder))
        if options is None:
            return
        query, recursive, database, filters, fuzzy = options
        settings.setValue("search/folder", folder)
        progress = QProgressDialog(self.ui("PDF-Dateien werden durchsucht …"), self.ui("Abbrechen"), 0, 0, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.show()

        def tick(path):
            progress.setLabelText(path.name)
            QApplication.processEvents()
            return not progress.wasCanceled()

        try:
            if database:
                hits, skipped, scanned, state = indexed_matches(database, Path(folder), query, recursive, tick,
                                                                  filters=filters, fuzzy=fuzzy)
            else:
                hits, skipped, scanned, state = folder_matches(Path(folder), query, recursive, tick,
                                                                 filters=filters, fuzzy=fuzzy)
        except Exception as exc:
            self.error(exc)
            return
        finally:
            progress.close()
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Suchtreffer im Ordner"))
        dialog.resize(820, 460)
        layout = QVBoxLayout(dialog)
        action = "PDFs im Index neu eingelesen" if database else "PDFs eingelesen"
        stats = f"{len(hits)} Trefferseiten · {scanned} {action} · {skipped} übersprungen"
        if state:
            stats += " · " + state
        layout.addWidget(QLabel(stats))
        layout.addWidget(QLabel(self.ui("Durchsucht wurde vorhandener Text. Bildseiten ohne OCR liefern keine Treffer.")))
        rows = QListWidget()
        rows.setWordWrap(True)
        layout.addWidget(rows)
        for path, page, excerpt, *approximation in hits:
            possible = f"Möglicher Treffer ({approximation[0]}) · " if approximation and approximation[0] else ""
            item = QListWidgetItem(f"{possible}{path.relative_to(folder)} · Seite {page + 1}\n{excerpt}")
            item.setToolTip(excerpt)
            rows.addItem(item)
        rows.setCurrentRow(0)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        jump = buttons.addButton(self.ui("Fundstelle öffnen"), QDialogButtonBox.ButtonRole.AcceptRole)
        jump.setEnabled(bool(hits))
        rows.itemDoubleClicked.connect(lambda _: dialog.accept())
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted or rows.currentRow() < 0:
            return
        path, page, _, *approximation = hits[rows.currentRow()]
        existing = next((index for index, session in enumerate(self.sessions)
                         if session.path.resolve() == path.resolve()), None)
        if existing is not None:
            self.tabs.setCurrentIndex(existing)
        elif not self.open_path(str(path)):
            return
        if not 0 <= page < len(self.current.doc):
            self.statusBar().showMessage(self.ui("Die PDF wurde seit der Suche geändert. Bitte erneut suchen."), 8000)
            return
        self.search_text = approximation[0] if approximation and approximation[0] else query.strip()
        self.thumbs.setCurrentRow(page)
        self.go_page(page)
        target = self.current.doc[page]
        boxes = search_rectangles(target, self.search_text)
        if boxes:
            box = boxes[0] * target.rotation_matrix
            self.scroll.ensureVisible(round(box.x0 * self.scale), round(box.y0 * self.scale), 25, 65)
        else:
            self.statusBar().showMessage(self.ui("Die Fundstelle ist im aktuellen Dokumentstand nicht mehr auffindbar."), 8000)

    def folder_search_options(self, folder):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Ordnersuche"))
        form = QFormLayout(dialog)
        query = QLineEdit()
        name = QLineEdit()
        directory = QLineEdit()
        since = QLineEdit()
        since.setPlaceholderText(self.ui("TT.MM.JJJJ"))
        recursive = QCheckBox(self.ui("Unterordner einbeziehen"))
        recursive.setChecked(True)
        indexed = QCheckBox(self.ui("Lokalen Suchindex verwenden"))
        indexed.setChecked(True)
        fuzzy = QCheckBox(self.ui("Typische OCR-Verwechslungen in Nummern berücksichtigen"))
        fuzzy.setChecked(True)
        notice = QLabel(self.ui("Der Index speichert auslesbaren PDF-Text lokal auf diesem PC. "
                        "Für vertrauliche Ordner kannst du ohne Index suchen."))
        notice.setWordWrap(True)
        form.addRow(self.ui("Ordner"), QLabel(str(folder)))
        for label, field in (("Suchtext", query), ("Dateiname enthält", name),
                             ("Unterordner enthält", directory), ("Geändert seit", since)):
            form.addRow(label, field)
        for widget in (recursive, indexed, fuzzy, notice):
            form.addRow(widget)
        database = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PDF Werkbank" / "Suchindex" / "ordner-v1.sqlite"
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        reset = buttons.addButton(self.ui("Index für diesen Ordner löschen"), QDialogButtonBox.ButtonRole.ActionRole)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("Suchen"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        def clear():
            try:
                clear_index(database, folder)
                indexed.setChecked(False)
                notice.setText(self.ui("Der gespeicherte Index dieses Ordners wurde gelöscht. Die PDF-Dateien bleiben erhalten."))
            except Exception as exc:
                self.error(exc)

        reset.clicked.connect(clear)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                if not query.text().strip():
                    raise ValueError("Bitte einen Suchtext eingeben.")
                cutoff = datetime.strptime(since.text().strip(), "%d.%m.%Y").timestamp() if since.text().strip() else 0
                return (query.text().strip(), recursive.isChecked(), database if indexed.isChecked() else None,
                        (name.text().strip(), directory.text().strip(), round(cutoff * 1_000_000_000)), fuzzy.isChecked())
            except ValueError:
                notice.setText(self.ui("Bitte einen Suchtext und ein Datum im Format TT.MM.JJJJ eingeben oder das Datum leer lassen."))

    def undo(self):
        self.change_history(False)

    def redo(self):
        self.change_history(True)

    def change_history(self, forward):
        if self.current:
            current = self.current
            sessions = [current]
            records, opposite = (self.transfer_redo, self.transfer_history) if forward else (
                self.transfer_history, self.transfer_redo)
            stack_name = "redo_stack" if forward else "history"
            other_name = "history" if forward else "redo_stack"
            stack = getattr(current, stack_name)
            if not stack:
                return
            label = stack[-1][3]
            matched = None
            for record in reversed(records):
                source, first, destination, second = record
                if (source is current and stack[-1] is first or destination is current and stack[-1] is second):
                    if any(session not in self.sessions or not getattr(session, stack_name)
                           or getattr(session, stack_name)[-1] is not entry
                           for session, entry in ((source, first), (destination, second))):
                        self.error(self.ui("Für diese Änderung müssen beide PDFs geöffnet sein und dieselbe Verschiebung "
                                   "als nächsten Schritt im Verlauf haben."))
                        return
                    sessions = [source, destination]
                    matched = record
                    break
            for session in sessions:
                session.restore_edit(forward)
                self.clear_measure_draft()
                self.clear_page_cache(session)
                marker = " *" if session.changed else ""
                self.tabs.setTabText(self.sessions.index(session), session.path.name + marker)
            if matched is not None:
                records.remove(matched)
                a, b = sessions
                opposite.append((a, getattr(a, other_name)[-1], b, getattr(b, other_name)[-1]))
            self.write_recovery()
            self.refresh_thumbs()
            self.render()
            self.statusBar().showMessage(("Wiederholt: " if forward else "Rückgängig: ") + label, 4500)

    def edit_history(self):
        if not self.current:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Änderungsverlauf"))
        layout = QVBoxLayout(dialog)
        rows = QListWidget()
        layout.addWidget(rows)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        back = buttons.addButton(self.ui("Rückgängig"), QDialogButtonBox.ButtonRole.ActionRole)
        forward = buttons.addButton(self.ui("Wiederholen"), QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(buttons)

        def refresh():
            rows.clear()
            rows.addItems(["Rückgängig · " + entry[3] for entry in reversed(self.current.history)]
                          + ["Wiederholen · " + entry[3] for entry in reversed(self.current.redo_stack)])
            back.setEnabled(bool(self.current.history))
            forward.setEnabled(bool(self.current.redo_stack))

        back.clicked.connect(lambda: (self.undo(), refresh()))
        forward.clicked.connect(lambda: (self.redo(), refresh()))
        buttons.rejected.connect(dialog.reject)
        refresh()
        dialog.resize(440, 330)
        dialog.exec()

    def compare_and_save(self):
        session = self.current
        if session is None:
            return False
        try:
            if not session.path.is_file():
                raise ValueError(self.ui("Die Originaldatei fehlt. Die Bearbeitung bleibt geöffnet."))
            if session.original_stamp != file_signature(session.path):
                if QMessageBox.question(self, self.ui("Originalvergleich"), self.ui(
                        "Die Datei wurde außerhalb des Programms geändert. Mit der jetzigen Datei vergleichen?")) != QMessageBox.StandardButton.Yes:
                    return False
            with pdf.open(session.path) as original:
                if original.needs_pass and not original.authenticate(session.password or ""):
                    raise ValueError(self.ui("Für diese PDF ist das richtige Passwort erforderlich."))
                if not original.is_pdf or not len(original):
                    raise ValueError(self.ui("Bitte eine lesbare PDF auswählen."))
                pairs = align_pages(original, session.doc)
                dialog = CompareDialog(self, original, session.doc,
                                       (self.ui("Originaldatei"), self.ui("Aktuelle Bearbeitung")), pairs, save_review=True)
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return False
            return self.save()
        except Exception as exc:
            self.error(exc)
            return False

    def personal_items(self, key):
        value = json.loads(self.favorite_settings.value(key, "[]", str))
        if not isinstance(value, list) or len(value) > 100 or not all(isinstance(x, dict) for x in value):
            raise ValueError(self.ui("Ungültige gespeicherte Einträge."))
        return value

    def store_personal_items(self, key, items):
        if len(items) > 100:
            raise ValueError(self.ui("Höchstens 100 Einträge speichern."))
        self.favorite_settings.setValue(key, json.dumps(items, ensure_ascii=False))
        self.favorite_settings.sync()
        if self.favorite_settings.status() != QSettings.Status.NoError:
            raise OSError(self.ui("Die Einträge konnten nicht gespeichert werden."))

    def text_snippets(self):
        try:
            items = self.personal_items("personal/snippets")
            dialog = QDialog(self)
            dialog.setWindowTitle(self.ui("Textbausteine"))
            dialog.setLayoutDirection(self.layoutDirection())
            form = QFormLayout(dialog)
            choices = QComboBox()
            choices.addItem(self.ui("Neuer Eintrag"))
            choices.addItems([str(x["name"]) for x in items])
            name, value = QLineEdit(), QPlainTextEdit()
            value.setMaximumHeight(180)
            size = QSpinBox(); size.setRange(5, 96); size.setValue(12)
            font = QComboBox(); font.addItems(["Arial", "Times New Roman", "Courier New"])
            color = QComboBox(); color.addItems([self.ui(x) for x in ("Schwarz", "Blau", "Rot")])
            for label, widget in (("Textbausteine", choices), ("Name", name), ("Text", value), ("Schrift", font), ("Größe", size), ("Farbe", color)):
                form.addRow(self.ui(label), widget)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
            save = buttons.addButton(self.ui("Vorlage speichern"), QDialogButtonBox.ButtonRole.ActionRole)
            remove = buttons.addButton(self.ui("Vorlage entfernen"), QDialogButtonBox.ButtonRole.ActionRole)
            use = buttons.addButton(self.ui("Einfügen"), QDialogButtonBox.ButtonRole.ActionRole)
            use.setEnabled(self.current is not None)
            buttons.rejected.connect(dialog.reject)
            form.addRow(buttons)

            def select(index):
                item = items[index - 1] if index else {}
                name.setText(str(item.get("name", ""))); value.setPlainText(str(item.get("text", "")))
                size.setValue(int(item.get("size", 12))); font.setCurrentIndex(int(item.get("font", 0)))
                color.setCurrentIndex(int(item.get("color", 0))); remove.setEnabled(index > 0)

            def collect():
                item = dict(name=name.text().strip(), text=value.toPlainText().strip(), size=size.value(), font=font.currentIndex(), color=color.currentIndex())
                if not item["name"] or not item["text"] or len(item["name"]) > 100 or len(item["text"]) > 10000:
                    raise ValueError(self.ui("Name und Text eingeben (höchstens 100 und 10000 Zeichen)."))
                return item

            def persist():
                try:
                    item = collect(); index = choices.currentIndex() - 1
                    if any(x["name"] == item["name"] for i, x in enumerate(items) if i != index):
                        raise ValueError(self.ui("Dieser Name ist bereits vergeben."))
                    updated = list(items)
                    if index < 0: updated.append(item); index = len(updated) - 1
                    else: updated[index] = item
                    self.store_personal_items("personal/snippets", updated)
                    items[:] = updated
                    choices.blockSignals(True)
                    choices.clear(); choices.addItem(self.ui("Neuer Eintrag")); choices.addItems([x["name"] for x in items])
                    choices.setCurrentIndex(index + 1); choices.blockSignals(False); select(index + 1)
                except Exception as exc: self.error(exc)

            def delete():
                index = choices.currentIndex() - 1
                if index < 0: return
                if QMessageBox.question(self, self.ui("Vorlage entfernen"), self.ui("Eintrag wirklich entfernen?")) != QMessageBox.StandardButton.Yes: return
                try:
                    updated = items[:index] + items[index + 1:]
                    self.store_personal_items("personal/snippets", updated); items[:] = updated
                    choices.blockSignals(True); choices.removeItem(index + 1); choices.setCurrentIndex(0); choices.blockSignals(False); select(0)
                except Exception as exc: self.error(exc)

            def insert():
                try:
                    self.active_snippet = collect()
                    self.set_mode("Textbausteine")
                    self.statusBar().showMessage(self.ui("Zum Einfügen einen Rahmen aufziehen."), 12000)
                    dialog.accept()
                except Exception as exc: self.error(exc)
            choices.currentIndexChanged.connect(select)
            save.clicked.connect(persist); remove.clicked.connect(delete); use.clicked.connect(insert)
            select(0); dialog.resize(520, 450); dialog.exec()
        except Exception as exc: self.error(exc)

    def put_snippet(self, page, rect):
        item = getattr(self, "active_snippet", None)
        if not item:
            return False
        area = page.rect * page.derotation_matrix
        if rect.width < 10 or rect.height < 10 or not area.contains(rect):
            raise ValueError(self.ui("Der Textrahmen muss vollständig auf der Seite liegen."))
        font_file = ("arial.ttf", "times.ttf", "cour.ttf")[item["font"]]
        font_folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        if not (font_folder / font_file).is_file():
            raise FileNotFoundError(str(font_folder / font_file))
        archive = pdf.Archive(str(font_folder))
        color = ("#000000", "#0f57a8", "#b21421")[item["color"]]
        # Escape all user text: snippets cannot load files, links or HTML resources.
        content = '<div dir="auto">' + html.escape(item["text"]).replace('\n', '<br>') + '</div>'
        css = (f"@font-face {{font-family:snippet;src:url({font_file});}} "
               f"* {{font-family:snippet,sans-serif;font-size:{item['size']}pt;color:{color};margin:0;padding:0;}}")
        with pdf.open() as trial:
            probe = trial.new_page(width=area.width, height=area.height)
            if probe.insert_htmlbox(rect, content, css=css, archive=archive, scale_low=1)[0] < 0:
                raise ValueError(self.ui("Der Text passt an dieser Stelle nicht auf die Seite."))
        self.current.checkpoint("Textbausteine")
        try:
            if page.insert_htmlbox(rect, content, css=css, archive=archive, scale_low=1)[0] < 0:
                raise ValueError(self.ui("Der Text passt an dieser Stelle nicht auf die Seite."))
        except Exception:
            self.current.undo()
            raise
        return True

    def save_reading_place(self, note):
        session = self.current
        if session is None:
            return False
        if len(note) > 4000:
            raise ValueError(self.ui("Die Notiz darf höchstens 4000 Zeichen enthalten."))
        if session.changed:
            if QMessageBox.question(self, self.ui("Lesestellen"), self.ui(
                    "Die bearbeitete PDF zuerst als Kopie speichern?")) != QMessageBox.StandardButton.Yes or not self.save():
                return False
        path = session.recovery_path.resolve()
        if not path.is_file():
            raise ValueError(self.ui("Die gespeicherte PDF fehlt. Die Lesestelle bleibt erhalten."))
        items = self.personal_items("personal/reading")
        item = dict(path=str(path), page=session.page, note=note, digest=digest_file(path))
        items = [x for x in items if not (x.get("path") == str(path) and x.get("page") == session.page)]
        items.append(item)
        self.store_personal_items("personal/reading", items)
        return True

    def open_reading_place(self, item):
        path = Path(item["path"])
        if not path.is_file():
            raise ValueError(self.ui("Die gespeicherte PDF fehlt. Die Lesestelle bleibt erhalten."))
        if digest_file(path) != item["digest"]:
            if QMessageBox.question(self, self.ui("Lesestellen"), self.ui(
                    "Diese PDF wurde geändert. Die gespeicherte Seite kann verschoben sein. Trotzdem öffnen?")) != QMessageBox.StandardButton.Yes:
                return None
        # Open a separate tab: never overwrite an existing unsaved session.
        return self.open_path(str(path), page=max(0, int(item["page"])))

    def reading_places(self):
        try:
            items = self.personal_items("personal/reading")
            dialog = QDialog(self); dialog.setWindowTitle(self.ui("Lesestellen"))
            dialog.setLayoutDirection(self.layoutDirection())
            layout = QVBoxLayout(dialog); listing = QListWidget(); layout.addWidget(listing)
            note = QPlainTextEdit(); note.setMaximumHeight(120)
            layout.addWidget(QLabel(self.ui("Notiz"))); layout.addWidget(note)
            layout.addWidget(QLabel(self.ui("Notizen werden lokal gespeichert, nicht in der PDF.")))
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
            save = buttons.addButton(self.ui("Lesestelle speichern"), QDialogButtonBox.ButtonRole.ActionRole)
            edit = buttons.addButton(self.ui("Notiz speichern"), QDialogButtonBox.ButtonRole.ActionRole)
            use = buttons.addButton(self.ui("Öffnen"), QDialogButtonBox.ButtonRole.ActionRole)
            remove = buttons.addButton(self.ui("Entfernen"), QDialogButtonBox.ButtonRole.ActionRole)
            save.setEnabled(self.current is not None); buttons.rejected.connect(dialog.reject); layout.addWidget(buttons)
            def refresh():
                listing.clear()
                for item in items:
                    listing.addItem(self.ui_format("{0} · Seite {1}", Path(item["path"]).name, int(item["page"]) + 1))
                    listing.item(listing.count() - 1).setToolTip(str(item["path"]))
                select(-1)
            def select(index):
                note.setPlainText(str(items[index].get("note", "")) if index >= 0 else "")
                for b in (edit, use, remove): b.setEnabled(index >= 0)
            def action(kind):
                try:
                    index = listing.currentRow()
                    if kind == "save":
                        if self.save_reading_place(note.toPlainText()):
                            items[:] = self.personal_items("personal/reading"); refresh()
                    elif index >= 0:
                        if kind == "open":
                            if self.open_reading_place(items[index]): dialog.accept()
                            return
                        if kind == "remove":
                            if QMessageBox.question(self, self.ui("Entfernen"), self.ui("Eintrag wirklich entfernen?")) != QMessageBox.StandardButton.Yes: return
                            updated = items[:index] + items[index + 1:]
                        else:
                            if len(note.toPlainText()) > 4000: raise ValueError(self.ui("Die Notiz darf höchstens 4000 Zeichen enthalten."))
                            updated = [dict(x) for x in items]; updated[index]["note"] = note.toPlainText()
                        self.store_personal_items("personal/reading", updated); items[:] = updated; refresh()
                except Exception as exc: self.error(exc)
            listing.currentRowChanged.connect(select)
            for button, kind in ((save, "save"), (edit, "edit"), (use, "open"), (remove, "remove")):
                button.clicked.connect(lambda checked=False, kind=kind: action(kind))
            refresh(); dialog.resize(580, 430); dialog.exec()
        except Exception as exc: self.error(exc)

    def recent_pdf_folders(self):
        saved = self.favorite_settings.value("save/recentPdfFolders", [])
        last = self.favorite_settings.value("save/lastPdfFolder", "", str)
        folders = []
        for raw in [last] + (saved if isinstance(saved, list) else []):
            if not isinstance(raw, str) or not raw or "\x00" in raw:
                continue
            path = Path(raw)
            if path.is_absolute() and path not in folders:
                folders.append(path)
            if len(folders) == 5:
                break
        return folders

    def remember_pdf_folder(self, path):
        history = [str(path)] + [str(p) for p in self.recent_pdf_folders() if p != path]
        self.favorite_settings.setValue("save/recentPdfFolders", history[:5])
        self.favorite_settings.setValue("save/lastPdfFolder", str(path))

    def choose_pdf_target(self, suggested):
        from PySide6.QtCore import QStandardPaths
        import re
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("PDF-Kopie speichern"))
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(self.ui("Speicherort")))
        folder = QLineEdit(str(suggested.parent))
        folder.setReadOnly(True)
        folder.setObjectName("destination")
        folder.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        places = QGridLayout()
        layout.addLayout(places)

        def browse():
            selected = QFileDialog.getExistingDirectory(dialog, self.ui("Speicherort"), folder.text())
            if selected:
                folder.setText(selected)

        for i, (label, location) in enumerate((
                ("Desktop", QStandardPaths.DesktopLocation),
                ("Dokumente", QStandardPaths.DocumentsLocation),
                ("Downloads", QStandardPaths.DownloadLocation),
                ("Anderer Ordner…", None))):
            button = QPushButton(self.ui(label))
            button.setAutoDefault(False)
            button.setObjectName("place" + str(i))
            places.addWidget(button, i // 2, i % 2)
            if location is None:
                button.clicked.connect(browse)
            else:
                path = QStandardPaths.writableLocation(location)
                button.setEnabled(bool(path) and Path(path).is_dir())
                button.setToolTip(path)
                button.clicked.connect(lambda checked=False, value=path: folder.setText(value))
        folders = self.recent_pdf_folders()
        if folders:
            recent = QComboBox()
            recent.setObjectName("recentPdfFolders")
            recent.setAccessibleName(self.ui("Zuletzt verwendete Ordner"))
            recent.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            recent.addItem(self.ui("Zuletzt verwendete Ordner"))
            for path in folders:
                recent.addItem(str(path))
                recent.setItemData(recent.count()-1, str(path), Qt.ItemDataRole.ToolTipRole)

            def select_folder(index):
                recent.setCurrentIndex(0)
                if index > 0:
                    path = folders[index-1]
                    if path.is_dir():
                        folder.setText(str(path))
                    else:
                        self.error(self.ui("Ordner nicht verfügbar. Bitte einen anderen Ordner wählen."))

            recent.activated.connect(select_folder)
            layout.addWidget(recent)
        layout.addWidget(folder)
        layout.addWidget(QLabel(self.ui("Dateiname")))
        name = QLineEdit(suggested.name)
        name.setObjectName("filename")
        layout.addWidget(name)
        if self.current:
            suggest = QPushButton(self.ui("Namen vorschlagen"))
            suggest.setObjectName("suggestName")
            suggest.setAutoDefault(False)
            def propose():
                value = suggested_pdf_name(self.current.doc, suggested.name)
                from local_ai import dated_name
                try:
                    sample, kind = document_hint(self.current.doc)
                    if kind and not (self.current.doc.metadata or {}).get("title", "").strip():
                        label = kind if self.ui_language == "de" else self.ui("KI · " + kind)
                        from document_assistant import smarter_name
                        value = smarter_name(sample, label, dated_name(sample, label))
                except (OSError, ValueError, RuntimeError, KeyError):
                    pass
                if value.casefold() == self.current.path.name.casefold():
                    value = suggested.name
                name.setText(value)
                name.setFocus()
                name.setSelection(0, len(Path(value).stem.encode("utf-16-le")) // 2)
            suggest.clicked.connect(propose)
            layout.addWidget(suggest)
            folder_hint = QPushButton(self.ui("Ordner vorschlagen"))
            folder_hint.setObjectName("suggestFolder")
            folder_hint.setAutoDefault(False)
            def propose_folder():
                from filing import filing_folder
                try:
                    _, kind = document_hint(self.current.doc)
                    target = filing_folder(kind, Path(folder.text()), folders, self.ui)
                    if target is None:
                        browse()
                        return
                    if not target.exists():
                        if QMessageBox.question(dialog, self.ui("Ordner erstellen?"), str(target),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                            return
                        target.mkdir()
                    if not target.is_dir():
                        raise NotADirectoryError(str(target))
                    folder.setText(str(target))
                except (OSError, ValueError, RuntimeError, KeyError) as exc:
                    self.error(str(exc))
            folder_hint.clicked.connect(propose_folder)
            layout.addWidget(folder_hint)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        accept = QPushButton(self.ui("PDF speichern"))
        accept.setObjectName("savePdf")
        accept.setDefault(True)
        accept.clicked.connect(dialog.accept)
        cancel = QPushButton(self.ui("Abbrechen"))
        cancel.clicked.connect(dialog.reject)
        actions.addStretch()
        actions.addWidget(cancel)
        actions.addWidget(accept)

        def validate(text):
            valid = (text.strip() == text and bool(text.rstrip(". ")) and
                     text.lower() != ".pdf" and not text.endswith(".") and
                     not re.search(r'[<>:"/\\|?*\x00-\x1f]', text) and
                     not re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]', text.split('.')[0].rstrip(), re.I))
            accept.setEnabled(valid)

        name.textChanged.connect(validate)
        validate(name.text())
        name.setFocus()
        name.setSelection(0, len(suggested.stem.encode("utf-16-le")) // 2)
        dialog.resize(510, dialog.sizeHint().height())
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted and accept.isEnabled():
                return str(Path(folder.text()) / name.text())
            return ""
        finally:
            dialog.deleteLater()

    def save(self, *, suggested_name=None, suggested_folder=None):
        session = self.current
        if not session:
            return False
        try:
            from ocr_review_state import summary
            if not summary(self, session.doc):
                return False
        except Exception:
            self.error(self.ui('Prüfstand konnte nicht gelesen oder gespeichert werden.'))
            return False
        suggested = session.path.absolute().with_suffix(".pdf")
        suggested = (suggested.with_name(suggested_name) if suggested_name else
                     suggested.with_stem(suggested.stem + " - " + self.ui("bearbeitet")))
        previous = next((p for p in self.recent_pdf_folders() if p.is_dir()), None)
        if suggested_folder is not None:
            suggested = suggested_folder / suggested.name
        elif previous:
            suggested = previous / suggested.name
        while True:
            target = self.choose_pdf_target(suggested)
            if not target:
                return False
            if not target.lower().endswith(".pdf"):
                target += ".pdf"
            try:
                same = Path(target).resolve() == session.path.resolve()
                if Path(target).exists() and session.path.exists():
                    same = same or os.path.samefile(target, session.path)
                if same:
                    self.error(self.ui("Bitte für die Kopie einen anderen Dateinamen wählen."))
                    return False
                if Path(target).exists():
                    box = QMessageBox(self)
                    box.setWindowTitle(self.ui("PDF-Kopie speichern"))
                    box.setTextFormat(Qt.TextFormat.PlainText)
                    box.setText(self.ui_format("Vorhandene Datei ersetzen? {0}", str(Path(target).resolve())))
                    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                    box.setDefaultButton(QMessageBox.StandardButton.No)
                    box.button(QMessageBox.StandardButton.Yes).setText(self.ui("Ja"))
                    box.button(QMessageBox.StandardButton.No).setText(self.ui("Nein"))
                    if box.exec() != QMessageBox.StandardButton.Yes:
                        return False
                save_copy(session.doc, target, password=session.password, encryption=pdf.PDF_ENCRYPT_KEEP)
                break
            except Exception as exc:
                if not self.file_error(exc, saving=True):
                    return False
                suggested = Path(target)
        self.remember_pdf_folder(Path(target).absolute().parent)
        self.statusBar().showMessage(self.ui_format('Kopie gespeichert: {0}', Path(target).name), 6500)
        session.changed = False
        session.recovery_path = Path(target).resolve()
        session.plan_source_stamp = file_signature(session.recovery_path)
        session.plan_saved_token = None
        self.write_recovery()
        for entry in session.history + session.redo_stack:
            entry[2] = True
        self.tabs.setTabText(self.tabs.currentIndex(), session.path.name)
        self.offer_saved_result(target, self.ui_format("PDF-Kopie gespeichert · Seiten: {0}", len(session.doc)))
        return True

    def confirm_close(self, index):
        session = self.sessions[index]
        if not session.changed:
            return True
        self.tabs.setCurrentIndex(index)
        result = QMessageBox.question(self, self.ui("Änderungen speichern?"), self.ui_format('Bearbeitete Kopie von {0} speichern?', session.path.name),
                                      QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
                                      QMessageBox.StandardButton.Cancel)
        if result == QMessageBox.StandardButton.Save:
            return self.save()
        return result == QMessageBox.StandardButton.Discard

    def close_tab(self, index):
        if self.confirm_close(index):
            session = self.sessions.pop(index)
            self.clear_page_cache(session)
            session.doc.close()
            self.transfer_history[:] = [entry for entry in self.transfer_history
                                        if entry[0] is not session and entry[2] is not session]
            session.history.clear()
            session.redo_stack.clear()
            self.tabs.removeTab(index)
            self.switch_doc(self.tabs.currentIndex())
            self.write_recovery()

    def session_options(self):
        dialog = QDialog(self)
        dialog.setLayoutDirection(self.layoutDirection())
        dialog.setWindowTitle(self.ui("Sitzung fortsetzen"))
        layout = QVBoxLayout(dialog)
        box = QCheckBox(self.ui("Geöffnete PDFs beim nächsten Start wieder öffnen"))
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        box.setChecked(settings.value("session/resume", False, bool))
        layout.addWidget(box)
        info = QLabel(self.ui("Nur gespeicherte Dateien und Seitenpositionen werden gemerkt, keine Passwörter. Ungespeicherte Änderungen müssen vor dem Schließen gespeichert werden."))
        info.setWordWrap(True)
        layout.addWidget(info)
        buttons = QDialogButtonBox()
        buttons.addButton(self.ui("Speichern"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.ui("Schließen"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings.setValue("session/resume", box.isChecked())
            if not box.isChecked(): settings.remove("session/tabs")
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                self.error(self.ui("Die Einträge konnten nicht gespeichert werden."))

    def remember_session(self, active):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        if not settings.value("session/resume", False, bool):
            return
        records = validate_tabs([dict(path=str(session.recovery_path.resolve()), page=session.page,
                                      active=session is active) for session in self.sessions])
        settings.setValue("session/tabs", json.dumps(records, ensure_ascii=False))
        settings.sync()
        if settings.status() != QSettings.Status.NoError:
            raise OSError(self.ui("Die Einträge konnten nicht gespeichert werden."))

    def resume_session(self):
        if self.sessions:
            return  # Crash recovery and explicitly opened files take priority.
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        if not settings.value("session/resume", False, bool):
            return
        try:
            records = validate_tabs(json.loads(settings.value("session/tabs", "[]", str)))
            active, missing = None, []
            for entry in records:
                if not Path(entry["path"]).is_file():
                    missing.append(entry["path"])
                    continue
                session = self.open_path(entry["path"], page=entry["page"])
                if session and entry.get("active"): active = session
            if active: self.tabs.setCurrentIndex(self.sessions.index(active))
            if missing:
                QMessageBox.information(self, self.ui("Dateien fehlen"), "\n".join(missing))
        except (OSError, ValueError, TypeError) as exc:
            self.error(self.ui(str(exc)))

    def closeEvent(self, event):
        if self.update_busy():
            self.update_panel()
            event.ignore()
            return
        active = self.current
        for index in range(len(self.sessions)):
            if not self.confirm_close(index):
                event.ignore()
                return
        try:
            self.remember_session(active)
        except (OSError, ValueError) as exc:
            self.error(self.ui(str(exc)))
            event.ignore()
            return
        if self.recovery:
            try:
                self.recovery.clear(self.recovery.folder, self.recovery.lock)
            except OSError as exc:
                self.error(exc)
            self.recovery = None
        watch = getattr(self, "_invoice_folder_window", None)
        if watch is not None:
            watch.done(QDialog.DialogCode.Rejected)
        if self.form_preview is not None:
            self.form_preview.reject()
        if self.open_work_dialog is not None:
            self.open_work_dialog.reject()
        self.transfer_history.clear()
        for session in self.sessions:
            session.history.clear()
            session.redo_stack.clear()
        event.accept()

    def booklet_dialog(self):
        session = self.current
        if not session:
            return
        duplex = QPrinter.DuplexMode.DuplexShortSide
        printers = [device for device in QPrinterInfo.availablePrinters()
                    if duplex in device.supportedDuplexModes()]
        printers.sort(key=lambda device: ("samsung" not in device.printerName().casefold(),
                                          device.printerName().casefold()))
        options = QDialog(self)
        options.setWindowTitle(self.ui("Broschürendruck"))
        form = QFormLayout(options)
        selection = QLineEdit(f"1-{len(session.doc)}")
        form.addRow(self.ui("PDF-Seiten"), selection)
        devices = QComboBox()
        devices.addItems([device.printerName() for device in printers] + ["Nur Druck-PDF speichern"])
        form.addRow(self.ui("Ausgabe"), devices)
        guide = QLabel(self.ui("A4 quer, mittig falten. Beim beidseitigen Druck an der kurzen Kante wenden."))
        guide.setWordWrap(True)
        form.addRow(guide)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("Faltvorschau"))
        buttons.accepted.connect(options.accept)
        buttons.rejected.connect(options.reject)
        form.addRow(buttons)
        while options.exec() == QDialog.DialogCode.Accepted:
            try:
                indices = page_selection(selection.text(), len(session.doc))
                sheets = booklet_sheets(indices)
                printer = None
                margin = 28
                if devices.currentIndex() < len(printers):
                    device = printers[devices.currentIndex()]
                    printer = QPrinter(device, QPrinter.PrinterMode.HighResolution)
                    printer.setDocName(session.path.stem + " – Broschüre")
                    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
                    printer.setPageOrientation(QPageLayout.Orientation.Landscape)
                    printer.setPageOrder(QPrinter.PageOrder.FirstPageFirst)
                    printer.setDuplex(duplex)
                    printer.setCopyCount(1)
                    layout = printer.pageLayout()
                    if (layout.orientation() != QPageLayout.Orientation.Landscape
                            or layout.pageSize().id() != QPageSize.PageSizeId.A4 or printer.duplex() != duplex):
                        raise ValueError("Der Drucker hat A4 quer oder Duplex an der kurzen Kante nicht übernommen.")
                    layout.setUnits(QPageLayout.Unit.Point)
                    minimum = layout.minimumMargins()
                    margin = max(margin, minimum.left(), minimum.right(), minimum.top(), minimum.bottom())
                    printer.setFullPage(True)
                with impose_booklet(session.doc, sheets, margin) as booklet:
                    self.booklet_preview(booklet, sheets, printer)
                return
            except Exception as exc:
                self.error(exc)

    def booklet_preview(self, booklet, sheets, printer):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Faltvorschau"))
        dialog.resize(930, 460)
        layout = QVBoxLayout(dialog)
        blanks = sum(index is None for sheet in sheets for side in sheet for index in side)
        layout.addWidget(QLabel(self.ui_format('A4 quer · {0} Blatt · {1} leere Heftseiten · Duplex an der kurzen Kante', len(sheets), blanks)))
        preview = QHBoxLayout()
        layout.addLayout(preview, 1)
        panels = []
        for title in ("Vorderseite", "Rückseite"):
            column = QVBoxLayout()
            preview.addLayout(column, 1)
            heading = QLabel(title)
            column.addWidget(heading, alignment=Qt.AlignmentFlag.AlignHCenter)
            picture = QLabel()
            column.addWidget(picture, alignment=Qt.AlignmentFlag.AlignHCenter)
            panels.append((heading, picture))
        row = QHBoxLayout()
        layout.addLayout(row)
        row.addWidget(QLabel(self.ui("Blatt")))
        sheet_number = QSpinBox()
        sheet_number.setRange(1, len(sheets))
        row.addWidget(sheet_number)
        row.addWidget(QLabel(self.ui_format('von {0}', len(sheets))))
        row.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        save = buttons.addButton(self.ui("Druck-PDF speichern"), QDialogButtonBox.ButtonRole.ActionRole)
        print_button = buttons.addButton(self.ui("Jetzt drucken"), QDialogButtonBox.ButtonRole.AcceptRole)
        print_button.setEnabled(printer is not None)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def show(value):
            for side, ((heading, picture), pair) in enumerate(zip(panels, sheets[value - 1])):
                pages = ["Leer" if index is None else f"Seite {index + 1}" for index in pair]
                label = "Vorderseite" if side == 0 else "Rückseite"
                heading.setText(f"{label} · {pages[0]} | {pages[1]}")
                page = booklet[(value - 1) * 2 + side]
                image = pixmap(page, 410 / page.rect.width)
                painter = QPainter(image)
                painter.setPen(QPen(QColor("#3677a9"), 1, Qt.PenStyle.DashLine))
                middle = image.width() // 2
                painter.drawLine(middle, 0, middle, image.height())
                painter.end()
                picture.setPixmap(image)

        def save_pdf():
            target = self.output_path(" - Broschüre", "Druck-PDF speichern")
            if target:
                try:
                    save_copy(booklet, target)
                    self.statusBar().showMessage(self.ui_format('Druck-PDF gespeichert: {0}', target.name), 6500)
                except Exception as exc:
                    self.error(exc)

        sheet_number.valueChanged.connect(show)
        save.clicked.connect(save_pdf)
        show(1)
        if dialog.exec() == QDialog.DialogCode.Accepted and printer is not None:
            print_pages(booklet, printer, range(len(booklet)))
            self.statusBar().showMessage(self.ui("Broschüren-Druckauftrag übergeben."), 6500)

    def print_dialog(self, samsung=False):
        if getattr(self, "print_dialog_active", False):
            return
        session = self.current
        if not session:
            return
        devices = QPrinterInfo.availablePrinters()
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        last_printer = self.favorite_settings.value("print/last-printer", "", str)
        remembered = next((device for device in devices if device.printerName() == last_printer), None)
        if remembered is not None and not samsung:
            printer = QPrinter(remembered, QPrinter.PrinterMode.HighResolution)
        if devices and printer.printerName() not in [d.printerName() for d in devices]:
            printer = QPrinter(devices[0], QPrinter.PrinterMode.HighResolution)
        if samsung:
            known = self.favorite_settings.value("samsung_printer", "", str)
            candidates = [d for d in devices if "samsung" in d.printerName().casefold()]
            device = next((d for d in candidates if d.printerName() == known), None)
            device = device or next((d for d in candidates if "clx-3300" in d.printerName().casefold()), None)
            device = device or (candidates[0] if candidates else None)
            if device is None:
                self.error(self.ui("Windows meldet keinen Samsung-Drucker. Verwende Datei → Drucken für einen anderen Drucker."))
                return
            if QPrinter.DuplexMode.DuplexLongSide not in device.supportedDuplexModes():
                self.error(self.ui("Der ausgewählte Samsung-Treiber meldet keinen Duplexdruck an der langen Kante."))
                return
            printer = QPrinter(device, QPrinter.PrinterMode.HighResolution)
            printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
            printer.setDuplex(QPrinter.DuplexMode.DuplexLongSide)
        printer.setDocName(session.path.name)
        try:
            def submit(selected_printer, indices):
                selected_printer.setDocName(session.path.name)
                selected_printer.setPrintRange(QPrinter.PrintRange.AllPages)
                print_pages(session.doc, selected_printer, indices)
            self.print_dialog_active = True
            try:
                result = self.print_preview_setup(session.doc, printer, devices, submit=submit)
            finally:
                self.print_dialog_active = False
            if result is None:
                return
            printer, indices = result
        except Exception as exc:
            self.error(exc)
            return
        if samsung:
            self.favorite_settings.setValue("samsung_printer", printer.printerName())
        self.statusBar().showMessage(self.ui("Druckauftrag übergeben."), 6500)

    def print_preview_setup(self, doc, printer, devices, submit=None):
        """Preview first; no printer output until the explicit final confirmation."""
        dialog = QDialog(self)
        dialog.setObjectName("printSetup")
        dialog.setLayoutDirection(self.layoutDirection())
        dialog.setWindowTitle(self.ui("Druckvorschau"))
        outer = QVBoxLayout(dialog)
        split = QSplitter(Qt.Orientation.Horizontal)
        outer.addWidget(split, 1)
        preview = QWidget()
        view = QVBoxLayout(preview)
        panels = QHBoxLayout()
        view.addLayout(panels, 1)
        images = []
        for side in range(2):
            panel = QWidget()
            layout = QVBoxLayout(panel)
            heading = QLabel()
            heading.setObjectName("printHeading" + str(side))
            heading.setWordWrap(True)
            area = QScrollArea()
            area.setAlignment(Qt.AlignmentFlag.AlignCenter)
            image = QLabel()
            image.setObjectName("printImage" + str(side))
            area.setWidget(image)
            layout.addWidget(heading)
            layout.addWidget(area, 1)
            panels.addWidget(panel)
            images.append((panel, heading, image))
        nav = QHBoxLayout()
        previous, following = QPushButton("‹"), QPushButton("›")
        previous.setObjectName("printPrevious")
        following.setObjectName("printNext")
        previous.setAccessibleName(self.ui("Vorherige Seite"))
        following.setAccessibleName(self.ui("Nächste Seite"))
        count = QLabel()
        count.setObjectName("printCount")
        nav.addWidget(previous); nav.addWidget(count); nav.addWidget(following)
        view.addLayout(nav)
        summary = QLabel(); summary.setObjectName("printSummary"); summary.setWordWrap(True)
        view.addWidget(summary)
        preset_summary = QLabel(); preset_summary.setObjectName("printPresetSummary"); preset_summary.setWordWrap(True)
        preset_summary.setTextFormat(Qt.TextFormat.PlainText)
        view.addWidget(preset_summary)
        summary_note = QLabel(self.ui("Papierbedarf ohne Drucker-Trennblätter.")); summary_note.setWordWrap(True)
        view.addWidget(summary_note)
        choose_pages = QPushButton(self.ui("Einzelne Seiten auswählen")); choose_pages.setCheckable(True); choose_pages.setObjectName("printChoosePages")
        view.addWidget(choose_pages)
        selection_panel = QWidget(); selection_layout = QVBoxLayout(selection_panel); selection_layout.setContentsMargins(0, 0, 0, 0)
        selection_help = QLabel(self.ui("Häkchen entfernen, um Seiten auszuschließen. Seitenbereich und Gerade/Ungerade gelten zusätzlich.")); selection_help.setWordWrap(True)
        selection_layout.addWidget(selection_help)
        page_choices = QListWidget(); page_choices.setObjectName("printPageChoices"); page_choices.setMaximumHeight(145)
        for number in range(len(doc)):
            item = QListWidgetItem(self.ui_format("PDF-Seite {0}", number + 1)); item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked); page_choices.addItem(item)
        selection_layout.addWidget(page_choices)
        reset_pages = QPushButton(self.ui("Alle Seiten wieder einschließen")); reset_pages.setObjectName("printResetPages"); selection_layout.addWidget(reset_pages)
        view.addWidget(selection_panel); selection_panel.hide()
        choose_pages.toggled.connect(selection_panel.setVisible)
        split.addWidget(preview)
        settings_area = QScrollArea()
        settings_area.setWidgetResizable(True)
        settings_widget = QWidget()
        form = QFormLayout(settings_widget)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        settings_area.setWidget(settings_widget)
        split.addWidget(settings_area)
        split.setStretchFactor(0, 3); split.setStretchFactor(1, 2)

        def combo(name, choices):
            widget = QComboBox(); widget.setObjectName(name)
            widget.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            widget.setMinimumContentsLength(12)
            for label, value in choices: widget.addItem(self.ui(label), value)
            return widget

        device_choice = QComboBox(); device_choice.setObjectName("printPrinter")
        device_choice.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        device_choice.setMinimumContentsLength(12)
        for device in devices: device_choice.addItem(device.printerName())
        device_choice.setCurrentIndex(max(0, device_choice.findText(printer.printerName())))
        form.addRow(self.ui("Drucker"), device_choice)
        advanced = QPushButton(self.ui("Druckereinstellungen …"))
        advanced.setObjectName("printAdvanced")
        form.addRow(advanced)
        first, last = QSpinBox(), QSpinBox()
        for widget, name in ((first, "printFrom"), (last, "printTo")):
            widget.setObjectName(name); widget.setRange(1, len(doc))
        last.setValue(len(doc))
        form.addRow(self.ui("Von Seite"), first)
        form.addRow(self.ui("Bis Seite"), last)
        subset = combo("printSubset", [("Alle ausgewählten Seiten", 0), ("Nur ungerade Seiten", 1), ("Nur gerade Seiten", 2)])
        form.addRow(self.ui("Seiten"), subset)
        order = combo("printOrder", [("Vorwärts", False), ("Rückwärts", True)])
        form.addRow(self.ui("Reihenfolge"), order)
        copies = QSpinBox(); copies.setObjectName("printCopies"); copies.setRange(1, 999); copies.setValue(printer.copyCount())
        form.addRow(self.ui("Exemplare"), copies)
        collate = QCheckBox(self.ui("Sortieren")); collate.setObjectName("printCollate"); collate.setChecked(printer.collateCopies())
        form.addRow(collate)
        orientation = combo("printOrientation", [("Hochformat", QPageLayout.Orientation.Portrait), ("Querformat", QPageLayout.Orientation.Landscape)])
        form.addRow(self.ui("Ausrichtung"), orientation)
        duplex = QComboBox(); duplex.setObjectName("printDuplex")
        duplex.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        duplex.setMinimumContentsLength(12)
        form.addRow(self.ui("Duplex"), duplex)
        paper = QComboBox(); paper.setObjectName("printPaper")
        form.addRow(self.ui("Papierformat"), paper)
        scaling = combo("printScaling", [("Anpassen", "fit"), ("Originalgröße (100 %)", "actual")])
        form.addRow(self.ui("Skalierung"), scaling)
        per_side = combo("printPerSide", [("1", 1), ("2", 2), ("4", 4)])
        form.addRow(self.ui("Seiten pro Blattseite"), per_side)
        boundary = QLabel(self.ui("Gestrichelte Linien: druckbarer Bereich. Randwarnung gilt für die angezeigten Seiten."))
        boundary.setWordWrap(True); form.addRow(boundary)
        margin_notice = QLabel(); margin_notice.setObjectName("printMargins"); margin_notice.setWordWrap(True)
        form.addRow(margin_notice)
        save_settings = QPushButton(self.ui("Druckeinstellungen speichern")); save_settings.setObjectName("printSaveSettings")
        form.addRow(save_settings)
        reset_remembered = QPushButton(self.ui("Gemerkte Druckeinstellungen zurücksetzen"))
        reset_remembered.setObjectName("printResetRemembered")
        form.addRow(reset_remembered)
        saved_notice = QLabel(); saved_notice.setObjectName("printSavedNotice"); saved_notice.setWordWrap(True); form.addRow(saved_notice)
        named = QComboBox(); named.setObjectName("printNamedPresets")
        named.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon); named.setMinimumContentsLength(12)
        form.addRow(self.ui("Benannte Druckvorlagen"), named)
        preset_name = QLineEdit(); preset_name.setObjectName("printPresetName"); preset_name.setMaxLength(80)
        form.addRow(self.ui("Vorlagenname"), preset_name)
        named_buttons = QWidget(); named_row = QHBoxLayout(named_buttons); named_row.setContentsMargins(0, 0, 0, 0)
        named_save = QPushButton(self.ui("Speichern")); named_save.setObjectName("printNamedSave")
        named_load = QPushButton(self.ui("Öffnen")); named_load.setObjectName("printNamedLoad")
        named_delete = QPushButton(self.ui("Löschen")); named_delete.setObjectName("printNamedDelete")
        for button in (named_save, named_load, named_delete): named_row.addWidget(button)
        form.addRow(named_buttons)
        notice = QLabel(); notice.setObjectName("printNotice"); notice.setWordWrap(True)
        outer.addWidget(notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        go = buttons.button(QDialogButtonBox.StandardButton.Ok)
        go.setObjectName("printSubmit"); go.setText(self.ui("Jetzt drucken"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        outer.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)
        failure_detail = QLabel(); failure_detail.setObjectName("printFailure")
        failure_detail.setTextFormat(Qt.TextFormat.PlainText); failure_detail.setWordWrap(True)
        outer.insertWidget(outer.indexOf(buttons), failure_detail)
        position, selected = 0, []
        excluded = set()
        applied_preset_name, applied_preset_values = "", None
        timer = QTimer(dialog); timer.setSingleShot(True); timer.setInterval(80)
        sending, submitted = False, False
        retry_after = 0.0
        retry_timer = QTimer(dialog); retry_timer.setSingleShot(True)
        retry_timer.setTimerType(Qt.TimerType.PreciseTimer)
        driver_defaults = None

        def sync_printer():
            current = printer.pageLayout().pageSize()
            info = QPrinterInfo.printerInfo(printer.printerName())
            sizes = info.supportedPageSizes() if hasattr(info, "supportedPageSizes") else []
            paper.blockSignals(True); paper.clear()
            for size in [current, *sizes]:
                if not any(paper.itemData(i).isEquivalentTo(size) for i in range(paper.count())):
                    paper.addItem(size.name(), size)
            paper.blockSignals(False)
            orientation.blockSignals(True)
            orientation.setCurrentIndex(max(0, orientation.findData(printer.pageLayout().orientation())))
            orientation.blockSignals(False)
            duplex.blockSignals(True); duplex.clear()
            duplex.addItem(self.ui("Einseitig"), QPrinter.DuplexMode.DuplexNone)
            supported = QPrinterInfo.printerInfo(printer.printerName()).supportedDuplexModes()
            for label, mode in [("Lange Kante (wie ein Buch)", QPrinter.DuplexMode.DuplexLongSide), ("Kurze Kante (wie ein Kalender)", QPrinter.DuplexMode.DuplexShortSide)]:
                if mode in supported: duplex.addItem(self.ui(label), mode)
            duplex.setCurrentIndex(max(0, duplex.findData(printer.duplex())))
            duplex.blockSignals(False)

        def render(reset=False):
            nonlocal position, selected
            timer.stop()
            selected = list(range(first.value() - 1, last.value())) if first.value() <= last.value() else []
            if subset.currentData(): selected = [i for i in selected if (i + 1) % 2 == subset.currentData() % 2]
            selected = [i for i in selected if i not in excluded]
            if order.currentData(): selected.reverse()
            if paper.currentData() is not None:
                printer.setPageSize(paper.currentData())
            printer.setPageOrientation(orientation.currentData())
            printer.pdf_scale_mode = scaling.currentData()
            printer.pdf_pages_per_side = per_side.currentData()
            printer.setDuplex(duplex.currentData())
            printer.setCopyCount(copies.value()); printer.setCollateCopies(collate.isChecked())
            printer.setPageOrder(QPrinter.PageOrder.FirstPageFirst)
            sheets = print_sheets(print_sides(selected, printer), printer.duplex() != QPrinter.DuplexMode.DuplexNone)
            _, total_sheets = print_totals(len(selected), per_side.currentData(), printer.duplex() != QPrinter.DuplexMode.DuplexNone, copies.value())
            summary.setText(self.ui_format("PDF-Seiten: {0} · Exemplare: {1} · Blatt gesamt: {2}", len(selected), copies.value(), total_sheets))
            used = applied_preset_name if applied_preset_values == settings_values() else self.ui("Eigene Einstellungen")
            preset_summary.setText(self.ui_format("Drucker: {0}\nDruckvorlage: {1}", printer.printerName(), used))
            position = 0 if reset else min(position, max(0, len(sheets) - 1))
            previous.setEnabled(position > 0); following.setEnabled(position + 1 < len(sheets))
            count.setText(self.ui_format("Blatt {0} von {1}", position + 1 if sheets else 0, len(sheets)))
            notice.setText(self.ui("Die Auswahl enthält keine Seiten.") if not sheets else (self.ui("Kein Drucker verfügbar. Installiere oder verbinde einen Drucker in Windows und öffne Drucken erneut.") if not devices else ""))
            go.setEnabled(bool(sheets) and bool(devices) and not sending and not submitted and time.monotonic() >= retry_after)
            try:
                clipped = False
                for side, (panel, heading, image) in enumerate(images):
                    panel.setVisible(side == 0 or printer.duplex() != QPrinter.DuplexMode.DuplexNone)
                    index = sheets[position][side] if sheets and side < len(sheets[position]) else None
                    numbers = (index,) if isinstance(index, int) else (index or ())
                    heading.setText(self.ui_format("PDF-Seite {0}", ", ".join(str(i + 1) for i in numbers)) if numbers else "—")
                    clipped = clipped or any(item[3] for item in print_placements(doc, index, printer))
                    width = 240 if printer.duplex() != QPrinter.DuplexMode.DuplexNone else 440
                    viewport = image.parentWidget()
                    if dialog.isVisible() and viewport.height() > 50:
                        sheet = printer.pageLayout().fullRectPoints()
                        width = min(width, viewport.width() - 8, (viewport.height() - 8) * sheet.width() / sheet.height())
                    shot = print_preview_image(doc, index, printer, max(40, width))
                    image.setPixmap(shot); image.resize(shot.size())
                margin_notice.setText(self.ui("Achtung: Seiteninhalt kann am Rand abgeschnitten werden.") if clipped else self.ui("Die angezeigten Seiten passen in den druckbaren Bereich."))
            except Exception:
                for _, _, image in images: image.clear()
                margin_notice.clear()
                notice.setText(self.ui("Druckvorschau konnte nicht erstellt werden.")); go.setEnabled(False)

        def change_printer():
            nonlocal printer, applied_preset_name, applied_preset_values, driver_defaults
            applied_preset_name, applied_preset_values = "", None
            printer = QPrinter(QPrinterInfo.printerInfo(device_choice.currentText()), QPrinter.PrinterMode.HighResolution)
            scaling.setCurrentIndex(0); per_side.setCurrentIndex(0)
            copies.setValue(printer.copyCount()); collate.setChecked(printer.collateCopies())
            sync_printer(); driver_defaults = settings_values()
            load_settings(); refresh_named(); saved_notice.clear(); render(True)

        def native_settings():
            nonlocal printer
            # A cancelled native settings dialog must not mutate the preview settings.
            candidate = QPrinter(QPrinterInfo.printerInfo(printer.printerName()), QPrinter.PrinterMode.HighResolution)
            candidate.setPageLayout(printer.pageLayout()); candidate.setDuplex(printer.duplex())
            candidate.setCopyCount(copies.value()); candidate.setCollateCopies(collate.isChecked())
            native = QPrintDialog(candidate, dialog)
            native.setMinMax(1, len(doc)); native.setFromTo(first.value(), last.value())
            if native.exec() != QDialog.DialogCode.Accepted: return
            printer = candidate
            device_choice.blockSignals(True); device_choice.setCurrentIndex(device_choice.findText(printer.printerName())); device_choice.blockSignals(False)
            copies.setValue(printer.copyCount()); collate.setChecked(printer.collateCopies())
            if printer.printRange() == QPrinter.PrintRange.PageRange:
                first.setValue(printer.fromPage()); last.setValue(printer.toPage())
            else: first.setValue(1); last.setValue(len(doc))
            sync_printer(); refresh_named(); render(True)

        def settings_key():
            return "print/preset/" + hashlib.sha256(printer.printerName().encode("utf-8")).hexdigest()

        def apply_settings(values):
            if not isinstance(values, dict) or values.get("version") != 1: return
            for widget, key in ((scaling, "scale"), (per_side, "pages")):
                found = widget.findData(values.get(key))
                if found >= 0: widget.setCurrentIndex(found)
            for widget, key in ((orientation, "orientation"), (duplex, "duplex")):
                found = next((i for i in range(widget.count()) if widget.itemData(i).value == values.get(key)), -1)
                if found >= 0: widget.setCurrentIndex(found)
            for i in range(paper.count()):
                size = paper.itemData(i)
                if size.id().value == values.get("paper") and size.name() == values.get("paperName"):
                    paper.setCurrentIndex(i); break
            if type(values.get("copies")) is int and 1 <= values["copies"] <= 999: copies.setValue(values["copies"])
            if type(values.get("collate")) is bool: collate.setChecked(values["collate"])

        def load_settings():
            nonlocal applied_preset_name, applied_preset_values
            for recent in (True, False):
                key = settings_key().replace("print/preset/", "print/recent/") if recent else settings_key()
                try:
                    raw = self.favorite_settings.value(key, "", str)
                    if len(raw) > 4096: continue
                    values = json.loads(raw)
                    if not isinstance(values, dict) or values.get('version') != 1: continue
                    apply_settings(values)
                    applied_preset_name = self.ui("Zuletzt verwendete Druckeinstellungen" if recent else "Gespeicherte Druckvorgabe")
                    applied_preset_values = settings_values()
                    break
                except (ValueError, TypeError, AttributeError):
                    continue

        def current_settings():
            render()
            return settings_values()

        def settings_values():
            size = paper.currentData() or printer.pageLayout().pageSize()
            return dict(version=1, scale=scaling.currentData(), pages=per_side.currentData(),
                        paper=size.id().value, paperName=size.name(), orientation=orientation.currentData().value,
                        duplex=duplex.currentData().value, copies=copies.value(), collate=collate.isChecked())

        def write_settings(key, value):
            self.favorite_settings.setValue(key, json.dumps(value))
            self.favorite_settings.sync()
            saved_notice.setText(self.ui("Druckeinstellungen gespeichert.") if self.favorite_settings.status() == QSettings.Status.NoError else self.ui("Druckeinstellungen konnten nicht gespeichert werden."))

        def reset_recent():
            nonlocal applied_preset_name, applied_preset_values
            key = settings_key().replace("print/preset/", "print/recent/")
            previous = self.favorite_settings.value(key)
            self.favorite_settings.remove(key)
            self.favorite_settings.sync()
            if self.favorite_settings.status() != QSettings.Status.NoError:
                if previous is not None: self.favorite_settings.setValue(key, previous)
                self.favorite_settings.sync()
                saved_notice.setText(self.ui("Druckeinstellungen konnten nicht gespeichert werden."))
                return
            applied_preset_name, applied_preset_values = "", None
            apply_settings(driver_defaults)
            load_settings(); render()
            saved_notice.setText(self.ui("Gemerkte Werte zurückgesetzt. Standardvorgaben geladen; Seitenauswahl und benannte Vorlagen bleiben erhalten."))

        def save_preset():
            nonlocal applied_preset_name, applied_preset_values
            write_settings(settings_key(), current_settings())
            if self.favorite_settings.status() == QSettings.Status.NoError:
                self.favorite_settings.remove(settings_key().replace("print/preset/", "print/recent/"))
                applied_preset_name = self.ui("Gespeicherte Druckvorgabe")
                applied_preset_values = settings_values(); render()

        def named_key():
            return settings_key().replace("print/preset/", "print/named/")

        def read_named():
            try:
                raw = self.favorite_settings.value(named_key(), "{}", str)
                if len(raw) > 65536: return {}
                data = json.loads(raw)
                if not isinstance(data, dict) or len(data) > 20: return {}
                return {name: value for name, value in data.items() if isinstance(name, str) and name.strip() == name and 0 < len(name) <= 80
                        and not any(ord(c) < 32 for c in name) and isinstance(value, dict) and value.get("version") == 1}
            except (ValueError, TypeError):
                return {}

        def refresh_named(preferred=""):
            names = sorted(read_named(), key=str.casefold)
            named.blockSignals(True); named.clear(); named.addItems(names)
            if preferred in names: named.setCurrentText(preferred)
            named.blockSignals(False)
            preset_name.setText(named.currentText())
            named_load.setEnabled(bool(names)); named_delete.setEnabled(bool(names))

        def confirm_named(text, name):
            box = QMessageBox(dialog); box.setWindowTitle(self.ui("Benannte Druckvorlagen")); box.setText(self.ui_format(text, name))
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
            box.button(QMessageBox.StandardButton.Yes).setText(self.ui("Speichern") if text == "Vorlage „{0}“ ersetzen?" else self.ui("Löschen"))
            box.button(QMessageBox.StandardButton.Cancel).setText(self.ui("Abbrechen")); box.setDefaultButton(QMessageBox.StandardButton.Cancel)
            return box.exec() == QMessageBox.StandardButton.Yes

        def save_named():
            nonlocal applied_preset_name, applied_preset_values
            name = preset_name.text().strip(); data = read_named()
            if not name or any(ord(c) < 32 for c in name) or len(name) > 80 or (name not in data and len(data) >= 20):
                saved_notice.setText(self.ui("Name: 1–80 Zeichen. Höchstens 20 Vorlagen je Drucker.")); return
            if name in data and not confirm_named("Vorlage „{0}“ ersetzen?", name): return
            data[name] = current_settings(); write_settings(named_key(), data); refresh_named(name)
            if self.favorite_settings.status() == QSettings.Status.NoError:
                applied_preset_name, applied_preset_values = name, settings_values(); render()

        def load_named():
            nonlocal applied_preset_name, applied_preset_values
            values = read_named().get(named.currentText())
            if values is None: return
            apply_settings(values)
            applied_preset_name, applied_preset_values = named.currentText(), settings_values(); render(True)

        def delete_named():
            name = named.currentText(); data = read_named()
            if name not in data or not confirm_named("Vorlage „{0}“ löschen?", name): return
            del data[name]; write_settings(named_key(), data); refresh_named()

        def page_changed(item):
            number = page_choices.row(item)
            if item.checkState() == Qt.CheckState.Checked: excluded.discard(number)
            else: excluded.add(number)
            timer.start()

        def include_all():
            excluded.clear(); page_choices.blockSignals(True)
            for i in range(page_choices.count()): page_choices.item(i).setCheckState(Qt.CheckState.Checked)
            page_choices.blockSignals(False); render(True)

        def move(delta):
            nonlocal position
            position += delta; render()

        def submit_print():
            nonlocal sending, submitted, retry_after
            if sending or submitted or time.monotonic() < retry_after:
                return
            render()
            if not go.isEnabled():
                return
            sending = True
            go.setEnabled(False)
            split.setEnabled(False)
            go.setText(self.ui("Druckauftrag wird übergeben …"))
            try:
                if submit is not None:
                    submit(printer, selected)
            except Exception as exc:
                sending = False
                # A queued second click after an error is not an intentional retry.
                delay = max(400, QApplication.doubleClickInterval()) + 50
                retry_after = time.monotonic() + delay / 1000
                retry_timer.start(delay)
                split.setEnabled(True)
                go.setText(self.ui("Jetzt drucken"))
                failure_detail.setText(self.ui("Drucken fehlgeschlagen. Prüfe Drucker und Warteschlange vor einem erneuten Versuch; möglicherweise wurden bereits Seiten gedruckt. Deine Auswahl bleibt erhalten.") + "\n" + str(exc)[:2000])
                render()
                return
            sending, submitted = False, True
            go.setText(self.ui("Druckauftrag übergeben."))
            if submit is not None:
                # Remember only an accepted print job, never a failed attempt or page selection.
                self.favorite_settings.setValue("print/last-printer", printer.printerName())
                self.favorite_settings.setValue(settings_key().replace("print/preset/", "print/recent/"), json.dumps(settings_values()))
                self.favorite_settings.sync()
            dialog.accept()

        buttons.accepted.connect(submit_print)
        def refresh_retry():
            # Qt and the monotonic clock can disagree near the deadline.
            remaining = retry_after - time.monotonic()
            if remaining > 0:
                retry_timer.start(int(remaining * 1000) + 1)
            else:
                render()

        retry_timer.timeout.connect(refresh_retry)
        sync_printer(); driver_defaults = settings_values()
        load_settings(); refresh_named()
        reset_remembered.clicked.connect(reset_recent); reset_remembered.setEnabled(bool(devices))
        named_save.clicked.connect(save_named); named_save.setEnabled(bool(devices))
        named_load.clicked.connect(load_named); named_delete.clicked.connect(delete_named)
        named.currentTextChanged.connect(preset_name.setText)
        page_choices.itemChanged.connect(page_changed); reset_pages.clicked.connect(include_all)
        choose_pages.toggled.connect(lambda: timer.start())
        save_settings.clicked.connect(save_preset); save_settings.setEnabled(bool(devices))
        for widget in (first, last, copies): widget.valueChanged.connect(lambda: timer.start())
        for widget in (subset, order, orientation, duplex, paper, scaling, per_side): widget.currentIndexChanged.connect(lambda: timer.start())
        collate.toggled.connect(lambda: timer.start())
        timer.timeout.connect(lambda: render(True))
        device_choice.currentIndexChanged.connect(change_printer)
        advanced.clicked.connect(native_settings); advanced.setEnabled(bool(devices))
        previous.clicked.connect(lambda: move(-1)); following.clicked.connect(lambda: move(1))
        dialog.resize(1000, 720); split.setSizes([570, 380])
        render(True)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        # Flush pending edits even when Print is clicked before the debounce expires.
        render(); timer.stop(); retry_timer.stop()
        result = (printer, selected) if accepted and (submitted or go.isEnabled()) else None
        dialog.deleteLater()
        return result


    def confirm_print(self, doc, indices, printer):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Druckvorschau"))
        layout = QVBoxLayout(dialog)
        duplex = printer.duplex() != QPrinter.DuplexMode.DuplexNone
        sheets = print_sheets(indices, duplex)
        edge = {QPrinter.DuplexMode.DuplexLongSide: "lange Kante",
                QPrinter.DuplexMode.DuplexShortSide: "kurze Kante"}.get(printer.duplex(), "automatisch")
        description = f"{printer.printerName()} · {len(sheets)} Blatt pro Exemplar"
        if duplex:
            description += f" · Duplex, {edge}"
        layout.addWidget(QLabel(description))
        panels = QHBoxLayout()
        layout.addLayout(panels, 1)
        labels = []
        for _ in range(2 if duplex else 1):
            panel = QVBoxLayout()
            heading = QLabel()
            panel.addWidget(heading, alignment=Qt.AlignmentFlag.AlignHCenter)
            area = QScrollArea()
            area.setAlignment(Qt.AlignmentFlag.AlignCenter)
            image = QLabel()
            area.setWidget(image)
            panel.addWidget(area, 1)
            panels.addLayout(panel, 1)
            labels.append((heading, image))
        nav = QHBoxLayout()
        prev = QPushButton("‹")
        next_button = QPushButton("›")
        count = QLabel()
        nav.addWidget(prev)
        nav.addWidget(count)
        nav.addWidget(next_button)
        nav.addStretch()
        layout.addLayout(nav)
        position = 0

        def show_sheet(delta=0):
            nonlocal position
            position = min(len(sheets) - 1, max(0, position + delta))
            for side, ((heading, image), index) in enumerate(zip(labels, sheets[position])):
                label = "Vorderseite" if side == 0 else "Rückseite"
                heading.setText(f"{label} · PDF-Seite {index + 1}" if index is not None else f"{label} · bleibt leer")
                preview = print_preview_image(doc, index, printer, 340 if duplex else 390)
                image.setPixmap(preview)
                image.resize(preview.size())
            count.setText(self.ui_format('Blatt {0} von {1}', position + 1, len(sheets)))
            prev.setEnabled(position > 0)
            next_button.setEnabled(position < len(sheets) - 1)

        prev.clicked.connect(lambda: show_sheet(-1))
        next_button.clicked.connect(lambda: show_sheet(1))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ui("Jetzt drucken"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ui("Abbrechen"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(850 if duplex else 550, 660)
        show_sheet()
        return dialog.exec() == QDialog.DialogCode.Accepted


    def show_program_info(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ui("Info zu PDF Digital"))
        layout = QVBoxLayout(dialog)
        title = QLabel(APP_TITLE + " " + ".".join(map(str, VERSION)))
        title.setStyleSheet("font-size: 20px; font-weight: bold;")
        layout.addWidget(title)
        layout.addWidget(QLabel(self.ui(APP_SLOGAN)))
        self.release_texts, self.component_issues = component_check(Path(__file__).parent)
        heading = QLabel(self.ui("Was ist neu?"))
        heading.setStyleSheet("font-weight:600; margin-top:10px")
        layout.addWidget(heading)
        details = QLabel(self.release_texts.get(self.ui_language, self.ui("Komponenten prüfen")))
        details.setObjectName("releaseNotes")
        details.setTextFormat(Qt.TextFormat.PlainText)
        details.setWordWrap(True)
        layout.addWidget(details)
        health = QLabel(self.ui("Automatischer Selbsttest")+" · "+(
            self.ui("Komponenten prüfen")+" · "+", ".join(self.component_issues)
            if self.component_issues else self.ui("Keine Hinweise gefunden.")))
        health.setObjectName("componentHealth")
        health.setWordWrap(True)
        health.setStyleSheet("padding:10px; border-left:4px solid "+
                            ("#ce8435" if self.component_issues else "#259466"))
        layout.addWidget(health)
        update = QPushButton(self.ui("Update"))
        update.setObjectName("infoUpdate")
        update.clicked.connect(dialog.accept)
        layout.addWidget(update)
        license_note=QLabel("AGPL-3.0-only")
        layout.addWidget(license_note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        buttons.addButton(self.ui("Lizenz anzeigen"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(
            lambda: self.show_program_license(dialog))
        buttons.addButton(self.ui("Projekt auf GitHub"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://github.com/aheinen1971-cmd/pdf-digital")))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(560, 370)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.open_update_center()

    def show_program_license(self, parent):
        try:
            content = Path(__file__).with_name("LICENSE").read_text(encoding="utf-8")
        except OSError as exc:
            self.error(exc)
            return
        dialog = QDialog(parent)
        dialog.setWindowTitle(self.ui_format('Lizenz · {0}', APP_TITLE))
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(content)
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.ui("Schließen"))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(720, 580)
        dialog.exec()


    def usb_update_dialog(self):
        panel = self.update_panel()
        if self.update_busy():
            return
        name, _ = QFileDialog.getOpenFileName(self, self.ui("Signiertes USB-Update wählen"), "", "Windows-Update (*-Windows.zip)")
        if not name:
            return
        package = Path(name)
        try:
            version, _, _ = usb_update_info(package)
            if version_tuple(version) <= VERSION:
                raise ValueError("Das USB-Update ist nicht neuer als die laufende Version.")
            current = ".".join(map(str, VERSION))
            panel.set_versions(current, version)
            def prepare():
                automatic_backup(self.favorite_settings, self.measurement_store(), current, version, refresh=True)
                return stage_usb_update(package, VERSION)
            def confirmed():
                try:
                    installed = self.run_usb_update_job("USB-Update wird vorbereitet …", prepare)
                    panel.display(self.ui_format('Version {0} ist bereit. Schließe die Werkbank und öffne sie erneut über deinen bisherigen Starter.', installed))
                except Exception as exc:
                    panel.display(self.ui("Das Update konnte nicht vorbereitet werden."), detail=str(exc))
            panel.display(self.ui_format('Die Projektsignatur ist gültig. Version {0} vorbereiten?\nDie Werkbank sichert vorher den Arbeitsstand von Version {1}.', version, current), confirm=confirmed)
        except Exception as exc:
            panel.display(self.ui("Das Update konnte nicht vorbereitet werden."), detail=str(exc))

    def usb_update_export(self):
        panel = self.update_panel()
        if self.update_busy():
            return
        folder = QFileDialog.getExistingDirectory(self, self.ui("USB-Stick oder Zielordner auswählen"))
        if not folder:
            return
        try:
            target = self.run_usb_update_job("Signierte Freigabe wird geladen …", lambda: export_usb_update(Path(folder)))
            panel.display(self.ui_format('Signiertes Update gespeichert in:\n{0}', target))
        except Exception as exc:
            panel.display(self.ui("Das Update konnte nicht vorbereitet werden."), detail=str(exc))

    def run_usb_update_job(self, title, job):
        progress = self.update_panel()
        self.usb_update_busy = True
        progress.display(self.ui(title), busy=True)
        timer = QTimer(progress, interval=100)
        loop = QEventLoop(progress)
        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(job)
            timer.timeout.connect(lambda: loop.quit() if future.done() else None)
            timer.start()
            try:
                loop.exec()
                return future.result()
            finally:
                timer.stop()
                self.usb_update_busy = False

    def update_busy(self):
        return self.update_process is not None or getattr(self, 'usb_update_busy', False)

    def open_update_center(self):
        self.update_panel()

    def running_version(self):
        return VERSION

    def confirm_update_preferences(self, source, target, previously_verified):
        # A non-modal, once-per-version notice, only after the new window is ready.
        if (not previously_verified or self.favorite_settings.value("update/confirmed-preferences", "", str) == target
                or not retained_update_preferences(self.favorite_settings, source, target)):
            return False
        self.favorite_settings.setValue("update/confirmed-preferences", target)
        self.favorite_settings.sync()
        if self.favorite_settings.status() != QSettings.Status.NoError:
            return False
        self.update_confirmation = self.ui("Update erfolgreich. Sprache, Werkzeugleiste, Druckvorlagen und Lesestellen sind unverändert.")
        self.statusBar().showMessage(self.update_confirmation, 15000)
        return True

    def display_ready_update(self, panel):
        candidate = prepared_update(VERSION)
        if not candidate:
            return False
        version = candidate.stem.removeprefix("PDF-Werkbank-")
        panel.set_versions('.'.join(map(str, VERSION)), version, getattr(self.release_check, 'release_notes', ''))
        panel.display(self.ui_format("Update {0} ist geprüft und bereit. Es startet beim nächsten Öffnen.", version))
        panel.restart.show()
        return True

    def restart_for_update(self):
        panel = self.update_panel()
        if self.update_busy() or getattr(self, '_update_restarting', False):
            return
        # Never discard, save over, or silently close a document for an update.
        if self.sessions:
            panel.display(self.ui("Bitte offene PDFs zuerst speichern und schließen. Danach kannst du neu starten."))
            panel.restart.show()
            return
        candidate = prepared_update(VERSION)
        if not candidate:
            panel.display(self.ui("Kein geprüftes Update bereit. Bitte erneut nach Updates suchen."))
            return
        try:
            self.favorite_settings.sync()
            if self.favorite_settings.status() != QSettings.Status.NoError:
                raise OSError('settings sync failed')
            automatic_backup(self.favorite_settings, self.measurement_store(), '.'.join(map(str, VERSION)),
                             candidate.stem.removeprefix('PDF-Werkbank-'), refresh=True)
            # Recheck signature, runtime and failure marker immediately before switching.
            if prepared_update(VERSION) != candidate:
                raise OSError('candidate changed')
        except Exception:
            panel.display(self.ui("Neustart zurückgestellt. Prüfung oder Sicherung fehlgeschlagen. Die bisherige Version bleibt geöffnet."))
            return
        app = QApplication.instance()
        previous = app.quitOnLastWindowClosed()
        self._update_restarting = True
        app.setQuitOnLastWindowClosed(False)
        try:
            if not self.close():
                self._update_restarting = False
                return
            subprocess.Popen([str(candidate)], cwd=str(candidate.parent))
        except OSError:
            self._update_restarting = False
            self.show()
            self.update_panel().display(self.ui("Neustart fehlgeschlagen. Die bisherige Version bleibt geöffnet. Bitte später erneut versuchen."))
            return
        finally:
            app.setQuitOnLastWindowClosed(previous)
        app.quit()

    def update_panel(self, show=True):
        if not hasattr(self, 'single_update_window'):
            self.single_update_window = UpdateWindow(self)
            self.single_update_window.set_versions('.'.join(map(str, VERSION)))
            self.single_update_window.display(self.ui("Noch nicht geprüft"))
            self.display_ready_update(self.single_update_window)
        elif not self.update_busy() and self.single_update_window.callback is None and not getattr(self.release_check, 'pending', None):
            self.display_ready_update(self.single_update_window)
        if show:
            self.single_update_window.show()
            self.single_update_window.raise_()
            self.single_update_window.activateWindow()
        return self.single_update_window

    def update_info(self):
        panel = self.update_panel()
        if self.update_busy():
            return
        label = ".".join(map(str, VERSION))
        launcher = os.environ.get("PDF_WERKBANK_LAUNCHER")
        status = "Für diese gestartete EXE ist keine Projektsignatur nachgewiesen."
        if launcher:
            executable = Path(launcher)
            try:
                marker = executable.with_name(f"PDF-Werkbank-{label}-Signatur.json")
                verified_launcher(executable, label, marker if marker.is_file() else None)
                status = "Projektsignatur und EXE-Prüfsumme gültig. Freigabe: " + SIGNER
            except (OSError, ValueError) as exc:
                status += "\n" + str(exc)
        pending = prepared_update(VERSION)
        check = getattr(self, "update_result", "Noch keine Update-Suche in dieser Sitzung.")
        panel.display(self.ui("Update-Info"), detail=
                                f"Version {label}\n\n{status}\n\n{check}\n"
                                + (f"Signiertes Update bereit: {pending.name}\n" if pending else "")
                                + "\nWindows-Herausgebersignatur und Virenscan sind separate Prüfungen.")


    def check_online(self):
        panel = self.update_panel()
        if self.update_busy():
            return
        panel.set_versions('.'.join(map(str, VERSION)))
        panel.display(self.ui("Suche nach Updates …"), busy=True)
        self.release_check.check(manual=True)

    def show_online_update(self, update, success, manual, retry=False):
        panel = self.update_panel(show=manual)
        if self.update_busy() or panel.callback is not None:
            return
        panel.set_versions('.'.join(map(str, VERSION)), self.release_check.latest_version if success else None,
                           self.release_check.release_notes if success else '')
        failure = (self.release_check.error_detail or "Die Update-Suche ist fehlgeschlagen.") + "\n" + self.ui(
            "Versuche es später erneut oder nutze „Weitere Möglichkeiten → Update vom USB-Stick“.")
        self.update_result = "Update-Suche abgeschlossen." if success else failure
        if self.display_ready_update(panel):
            self.statusBar().showMessage(self.ui("Ein Update ist bereit und startet beim nächsten Öffnen."), 8000)
            return
        if not update:
            panel.display(self.ui("Du hast die aktuelle Version." if success else "Die Update-Suche ist fehlgeschlagen."), detail="" if success else failure)
            if manual:
                message = "Du hast die aktuelle Version." if success else failure
                self.statusBar().showMessage(message, 8000)
            return
        if self.update_process is not None:
            self.statusBar().showMessage(self.ui("Ein Update wird bereits vorbereitet."), 8000)
            return
        version, digest, size = update
        self.pending_retry_update = update
        try:
            automatic_backup(self.favorite_settings, self.measurement_store(), '.'.join(map(str, VERSION)), version, refresh=True)
        except Exception as exc:
            panel.display(self.ui("Das Update konnte nicht vorbereitet werden."), detail=self.ui("Die Sicherung ist fehlgeschlagen. Bitte freien Speicher und Schreibrechte prüfen und erneut versuchen."))
            return
        worker = Path(__file__).with_name("update_worker.py")
        process = QProcess(self)
        self.update_process = process
        self.update_output = b""
        process.readyReadStandardOutput.connect(self.read_update_progress)
        process.finished.connect(lambda code, status: self.finish_online_update(code if status == QProcess.ExitStatus.NormalExit else 1))
        process.errorOccurred.connect(lambda error: self.finish_online_update(1) if error == QProcess.ProcessError.FailedToStart else None)
        panel.display(self.ui_format('Update {0} wird im Hintergrund vorbereitet.', version), busy=True)
        process.start(sys.executable, [str(worker), version, digest, str(size)] + (["--retry-failed"] if retry else []))
        self.statusBar().showMessage(self.ui_format('Update {0} wird im Hintergrund vorbereitet.', version), 8000)

    def read_update_progress(self):
        if self.update_process is None:
            return
        self.update_output += bytes(self.update_process.readAllStandardOutput())
        labels = {'signature': 'Signatur wird geprüft …', 'download': 'Update wird heruntergeladen …',
                  'verify': 'Dateien werden geprüft …', 'prepare': 'Update wird eingerichtet …'}
        while b'\n' in self.update_output:
            line, self.update_output = self.update_output.split(b'\n', 1)
            try:
                value = json.loads(line)
                phase = value['phase']
                percent = value.get('percent') if phase == 'download' else None
                if percent is not None and (type(percent) is not int or not 0 <= percent <= 100):
                    continue
                self.update_panel(show=False).display(self.ui(labels[phase]), busy=True, percent=percent)
            except (ValueError, KeyError, TypeError):
                continue
        if len(self.update_output) > 8192:
            self.update_output = b''

    def finish_online_update(self, result=1):
        if self.update_process is None:
            return
        self.update_process.deleteLater()
        self.update_process = None
        if result == 0:
            message = "Update bereit. Beim nächsten Öffnen startet die neue Version."
        elif result == 2:
            message = "Ein anderes Fenster bereitet das Update bereits vor."
        elif result == 3:
            message = "Update abgelehnt. Die Projektsignatur fehlt oder ist ungültig."
        elif result == 4:
            message = "Update übersprungen. Diese Freigabe ist beim Start bereits fehlgeschlagen."
        else:
            message = "Update konnte nicht vorbereitet werden. Beim nächsten Start wird erneut geprüft."
        self.update_result = message
        panel = self.update_panel(show=False)
        panel.action.setText(self.ui("Vorbereiten"))
        panel.display(self.ui(message))
        if result == 0:
            if not self.display_ready_update(panel):
                panel.display(self.ui("Kein geprüftes Update bereit. Bitte erneut nach Updates suchen."))
        elif result == 2:
            panel.details.setPlainText(self.ui("Bitte warten, bis das andere Fenster fertig ist. Danach erneut nach Updates suchen."))
            panel.details.show()
        elif result == 3:
            panel.details.setPlainText(self.ui("Die Datei wird nicht gestartet. Bitte erneut nach Updates suchen oder ein offiziell signiertes USB-Update verwenden."))
            panel.details.show()
        elif result not in (0, 4):
            panel.details.setPlainText(self.ui("Bitte Verbindung, freien Speicher und Schreibrechte prüfen und erneut nach Updates suchen."))
            panel.details.show()
        if result == 4 and getattr(self, "pending_retry_update", None):
            update = self.pending_retry_update
            panel.action.setText(self.ui("Erneut vorbereiten"))
            panel.display(self.ui(message), detail=self.ui("Die Fehlermarkierung wird gesichert. Signatur und Sicherung werden erneut geprüft. Offene Dokumente bleiben geöffnet. Der neue Start erfolgt erst beim nächsten Öffnen."),
                          confirm=lambda: self.show_online_update(update, True, True, retry=True))
        self.statusBar().showMessage(self.ui(message), 10000)


    def register_pdf_app(self):
        import winreg

        launcher = os.environ.get("PDF_WERKBANK_ENTRYPOINT") or os.environ.get("PDF_WERKBANK_LAUNCHER")
        icon = Path(__file__).with_name("pdf-werkbank.ico")
        if not launcher or not Path(launcher).is_file() or not icon.is_file():
            self.error(self.ui("Bitte PDF Werkbank über die Windows-EXE starten."))
            return

        def write(key, name, value):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
                winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, value)

        try:
            prog = r"Software\Classes\PDFWerkbank.PDF"
            capabilities = r"Software\PDF Werkbank\Capabilities"
            write(prog, "", "PDF-Dokument")
            write(prog + r"\DefaultIcon", "", f'"{icon}",0')
            write(prog + r"\shell\open\command", "", f'"{launcher}" "%1"')
            write(capabilities, "ApplicationName", APP_TITLE)
            write(capabilities, "ApplicationDescription", "PDF-Dateien öffnen und bearbeiten")
            write(capabilities + r"\FileAssociations", ".pdf", "PDFWerkbank.PDF")
            write(r"Software\RegisteredApplications", "PDF Werkbank", capabilities)
            os.startfile("ms-settings:defaultapps?registeredAppUser=PDF%20Werkbank")
        except OSError as exc:
            self.error(exc)


    def choose_update_folder(self):
        settings = QSettings("PDF Werkbank", "PDF Werkbank")
        folder = QFileDialog.getExistingDirectory(self, self.ui("Vertrauenswürdigen Update-Ordner auswählen"),
                                                   settings.value("updates", "", str))
        if folder:
            result = QMessageBox.question(
                self, self.ui("Automatische Updates"),
                self.ui("Beim Start führt PDF Werkbank neuere Programmdateien aus diesem Ordner aus. "
                "Die EXE und ihre signierte Freigabe müssen zusammen im Ordner liegen. Aktivieren?"))
            if result == QMessageBox.StandardButton.Yes:
                settings.setValue("updates", folder)
                self.statusBar().showMessage(self.ui("Automatische Updates aus dem gewählten Ordner aktiviert."), 6500)
        elif settings.value("updates", "", str):
            if QMessageBox.question(self, self.ui("Updates"), self.ui("Automatische Updates deaktivieren?")) == QMessageBox.StandardButton.Yes:
                settings.remove("updates")


def find_update(folder, version=VERSION):
    matches = []
    for candidate in Path(folder).glob("PDF-Werkbank-*.exe"):
        match = re.fullmatch(r"PDF-Werkbank-(\d+)\.(\d+)\.(\d+)\.exe", candidate.name)
        if match and candidate.is_file() and not candidate.is_symlink():
            newer = tuple(map(int, match.groups()))
            if newer > version:
                label = ".".join(map(str, newer))
                try:
                    verified_launcher(candidate, label, candidate.with_name(f"PDF-Werkbank-{label}-Signatur.json"))
                except (OSError, ValueError):
                    continue
                matches.append((newer, candidate))
    return max(matches, default=(version, None))[1]


def signal_startup_ready():
    marker = os.environ.pop("PDF_WERKBANK_STARTUP_READY", "")
    if marker:
        Path(marker).write_text("bereit", encoding="utf-8")


def newer_launcher(update, launcher):
    if not update or not launcher:
        return False
    target = version_tuple(update.stem.removeprefix("PDF-Werkbank-"))
    return bool(target and target > VERSION and update.resolve() != Path(launcher).resolve())


def main():
    expected = os.environ.pop("PDF_WERKBANK_EXPECTED_VERSION", None)
    if expected is not None and expected != ".".join(map(str, VERSION)):
        return 24
    app = QApplication(sys.argv)
    app.setApplicationName("PDF Werkbank")
    app.setApplicationDisplayName(APP_TITLE)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("pdf-werkbank.ico"))))
    settings = QSettings("PDF Werkbank", "PDF Werkbank")
    language = settings.value("view/language", "de", str)
    if language in UI_LANGUAGES:
        translator = QTranslator(app)
        translations = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        if translator.load(QLocale(language), "qtbase", "_", translations):
            app.installTranslator(translator)
    folder = settings.value("updates", "", str)
    label = ".".join(map(str, VERSION))
    active = settings.value("update/last-active-version", "", str)
    active_version = version_tuple(active)
    preferences_retained = retained_update_preferences(settings, active, label)
    if active_version is None and VERSION == (1, 27, 0) and runtime_ready("1.26.0"):
        active, active_version = "1.26.0", (1, 26, 0)
    measurements = app_backup_root().with_name("Messungen")
    backup_problem = ""

    def secure_switch(target):
        nonlocal backup_problem
        if active_version is not None and version_tuple(target) <= active_version:
            return True
        try:
            automatic_backup(settings, measurements, label, target, refresh=True)
            return True
        except Exception as exc:
            backup_problem = f"Update zurückgestellt. Automatische Sicherung fehlgeschlagen: {exc}"
            return False
    forwarded = os.environ.pop("PDF_WERKBANK_UPDATE_FORWARDED", "")
    launcher = os.environ.get("PDF_WERKBANK_LAUNCHER")
    if launcher and not forwarded:
        update = prepared_update(VERSION)
        if newer_launcher(update, launcher) and secure_switch(update.stem.removeprefix("PDF-Werkbank-")):
            try:
                child = subprocess.Popen([str(update), *sys.argv[1:]])
                try:
                    if child.wait(timeout=3) == 0:
                        signal_startup_ready()
                        return 0
                except subprocess.TimeoutExpired:
                    signal_startup_ready()
                    return 0
            except OSError:
                pass
    if folder and not forwarded and (launcher or getattr(sys, "frozen", False)):
        try:
            update = find_update(folder)
            if (update and update.resolve() != Path(launcher or sys.executable).resolve()
                    and secure_switch(update.stem.removeprefix("PDF-Werkbank-"))):
                env = os.environ.copy()
                env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
                env["PDF_WERKBANK_UPDATE_FORWARDED"] = "1"
                import ctypes
                ctypes.windll.kernel32.SetDllDirectoryW(None)
                subprocess.Popen([str(update), *sys.argv[1:]], env=env, cwd=update.parent)
                signal_startup_ready()
                return 0
        except OSError:
            pass
    if active_version is not None and active_version < VERSION:
        try:
            automatic_backup(settings, measurements, active, label)
        except Exception:
            # The native starter keeps the last working version available.
            if launcher:
                return 23
            QMessageBox.warning(None, "Update zurückgestellt", "Die automatische Sicherung konnte nicht erstellt werden.")
            return 23
    window = Window()
    window.show()
    def load_initial_documents():
        if active_version is None or active_version <= VERSION:
            settings.setValue("update/last-active-version", label)
            settings.sync()
        signal_startup_ready()
        window.confirm_update_preferences(active, label, preferences_retained)
        if backup_problem:
            window.update_result = backup_problem
            window.statusBar().showMessage(backup_problem, 15000)
        window.start_recovery(Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PDF Werkbank" / "Wiederherstellung")
        arguments = sys.argv[1:]
        if arguments and arguments[0] in EXPLORER_COMMANDS:
            window.explorer_action(arguments[0], arguments[1:])
            return
        for path in arguments:
            if Path(path).is_file():
                window.open_path(path)
        if not arguments:
            window.resume_session()
        if not arguments and settings.value("work-overview/start", True, bool):
            window.show_open_work()

    QTimer.singleShot(0, load_initial_documents)
    if settings.value("invoice-watch/folder", "", str):
        QTimer.singleShot(0, lambda: window.invoice_folder(show=False))
    if os.environ.get("PDF_WERKBANK_OFFLINE") != "1":
        QTimer.singleShot(1200, window.release_check.check)
    def start_local_assistant():
        from shared_ai import service
        runtime = Path(__file__).parent / "ki/runtime/llama-server.exe"
        model = model_path()
        if runtime.is_file() and model_ready(model):
            try:
                service(runtime, model).listen(model.parent)
            except OSError:
                pass  # PDF tools remain available if the Beta endpoint is unavailable.
    QTimer.singleShot(0, start_local_assistant)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
