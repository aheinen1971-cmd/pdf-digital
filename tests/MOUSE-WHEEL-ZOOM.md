# Mausrad-Zoom – 30.11.2026

Auf Nutzerauftrag: vertikales Mausrad über der Haupt-Dokumentseite zoomt ohne Zusatztaste in 10-Prozentpunkt-Schritten, innerhalb der bestehenden Grenzen 20–400 %. Feinere Raddeltas werden gesammelt. Der Dokumentpunkt unter der Maus bleibt soweit die Bildlaufgrenzen erlauben erhalten, auch in RTL-Oberflächen. Seitenleiste, Bildlaufleisten und Seitenknöpfe bleiben verfügbar. Während eines Auswahlzugs wird nicht gezoomt. Keine neuen Texte oder Übersetzungen erforderlich.

Lokale Quellprüfung mit der vorhandenen Windows-1.86.0-Python/Qt-Laufzeit, isoliertem APPDATA und Qt-Offscreen-Plattform:

- test_mouse_wheel_zoom.py: alle20Sprachen, Zoom hinein/heraus, feine Raddeltas, Grenzen, Mausanker einschließlich RTL, horizontales Rad, leeres Dokumentfenster, Navigation in300seitigerPDF, unveränderteQuelldatei.
- test_tool_explanations.py: alle20Sprachen bestanden.
- test_ui_languages.py: alle20Sprachen, Menütexte, Fallback und RTL bestanden.

Erster Test fand falsche Richtung der horizontalen Ankerkorrektur unter RTL; korrigiert und vollständiger Sprachlauf bestanden. Ein Regressionstest benötigte zunächst das isolierte APPDATA-Verzeichnis; nach Anlegen bestanden.

Keine Veröffentlichung, Versionserhöhung, persönliche Installation oder Websiteänderung. Kein neuer Paket-/Installationsnachweis; noch nicht im installierten Programm verfügbar.
