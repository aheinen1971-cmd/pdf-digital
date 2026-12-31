# Abhängigkeiten und Lizenzen

PDF Werkbank und der Windows-Starter stehen unter AGPL-3.0-only.
Der Starter enthält unseren Python-Quellcode, die Lizenz, diese Hinweise
und die Liste der Downloads. Er enthält keine Drittanbieter-Binärdateien.

Die Einrichtung lädt die unveränderten Originalpakete direkt bei den
jeweiligen Anbietern. Die genauen Versionen, URLs und SHA-256-Prüfsummen
stehen in DEPENDENCIES.tsv. Die Programme der Anbieter bleiben unter
ihren jeweiligen Lizenzen.

| Baustein | Lizenz und Quelle |
|---|---|
| CPython 3.14.10 | PSF-Lizenz und Drittanbieterhinweise im offiziellen Paket. [Release](https://www.python.org/downloads/release/python-31410/) · [Quellcode](https://github.com/python/cpython/tree/v3.14.10) |
| PySide6 Essentials und Shiboken 6.12.0 | Open-Source-Option LGPL v3. [Lizenzen](https://doc.qt.io/qtforpython-6/licenses.html) · [Qt-for-Python-Quellcode](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.12.0) · [Qt-Quellpakete](https://download.qt.io/official_releases/qt/6.12/6.12.0/submodules/) |
| PyMuPDF 1.26.7 / MuPDF | AGPL v3 für diese Nutzung. [PyMuPDF-Quellpaket](https://pypi.org/project/PyMuPDF/1.26.7/#files) · [MuPDF-Quellcode](https://mupdf.com/releases/) · [Lizenz](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) |
| Tesseract-Sprachdaten | Apache-2.0. [Quellrepository und Lizenz am festgelegten Stand](https://github.com/tesseract-ocr/tessdata_fast/tree/87416418657359cb625c412a48b6e1d6d41c29bd) |
| llama.cpp b12189 und dessen Laufzeit | MIT und Drittanbieterhinweise. [Release](https://github.com/ggml-org/llama.cpp/releases/tag/b12189) · [Quellcode und Hinweise](https://github.com/ggml-org/llama.cpp/tree/b12189) |
| Qwen3.8-27B UD-Q4_K_M | Apache-2.0. Optionaler separater Download. [Modell und Lizenz](https://huggingface.co/unsloth/Qwen3.8-27B-GGUF/tree/4af51b3542f775b0a8e4b310bfb3f17e01c306c9) |

Die Originalpakete können weitere Komponenten wie Microsoft Visual C++,
OpenSSL oder LLVM OpenMP enthalten. Deren Weitergabe als Bestandteil
eines eigenen Offline-Bundles wurde für dieses Release nicht freigegeben.


Für Zertifikatssignaturen bezieht der Starter zusätzlich
[pyHanko](https://pypi.org/project/pyHanko/) (MIT) und dessen Laufzeitpakete.
Alle zugehörigen Windows-Wheels sind in DEPENDENCIES.tsv festgeschrieben.
Die Lizenzen der jeweiligen Pakete liegen in ihren Original-Wheels.

Die optionale E-Rechnungsprüfung lädt beim ersten Aufruf den
[KoSIT Validator 1.6.3](https://github.com/itplr-kosit/validator/releases/tag/v1.6.3)
und die [KoSIT-Prüfkonfiguration XRechnung 3.0.2 vom 31.08.2026](https://github.com/itplr-kosit/validator-configuration-xrechnung/releases/tag/v2026-08-31).
Die Prüfsummen der Originalpakete stehen in `invoice_validation.py`.
Die Pakete werden separat bezogen und folgen ihren jeweiligen Lizenzhinweisen.

`ocr_glyphless.b64` enthält die unveränderte 572-Byte-GlyphLessFont aus
Tesseracts PDF-Ausgabe, für unsichtbare korrigierte Unicode-Textebenen.
Quelle: https://github.com/tesseract-ocr/tesseract/blob/main/src/api/pdfrenderer.cpp
Tesseract steht unter Apache-2.0; der Lizenztext liegt in `LICENSES/Tessdata.txt`.

Die Offline-Wortprüfung verwendet tesserocr 2.12.0 (MIT) mit dem originalen
Windows-Wheel von PyPI. Dieses enthält Tesseract (Apache-2.0), Leptonica
und weitere Laufzeitbibliotheken. Die vollständigen jeweiligen Lizenzhinweise
bleiben unter tesserocr-2.12.0.dist-info/licenses in der Installation erhalten.
Quelle: https://pypi.org/project/tesserocr/2.12.0/
Die feste SHA-256-Prüfsumme und Downloadadresse stehen in DEPENDENCIES.tsv.
Die bereits vorhandenen 20 tessdata_fast-Sprachmodelle werden wiederverwendet.

## Bilder & Fotos

Die zusätzlichen Originalpakete werden bei der Einrichtung wie die übrigen
Laufzeitpakete anhand von DEPENDENCIES.tsv geprüft. Die Bildbearbeitung
arbeitet danach lokal. Ein vollständiger Offline-Datenträger braucht auch
diese vier Pakete einschließlich ihrer Lizenzdateien.

- Pillow 13.0.0, HPND, https://pypi.org/project/pillow/13.0.0/
- pillow-heif 1.9.0, Quellcode BSD-3-Clause, Windows-Wheel laut LICENSES_bundled.txt GPLv2 inklusive x265, https://pypi.org/project/pillow-heif/1.9.0/
- pillow-jxl-plugin 1.3.8, GPL-3.0-or-later, https://pypi.org/project/pillow-jxl-plugin/1.3.8/
- packaging 26.4, Apache-2.0 oder BSD-2-Clause, https://pypi.org/project/packaging/26.4/
