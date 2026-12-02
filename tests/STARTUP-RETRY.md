# Kontrollierter Wiederholungsversuch und lokales Startprotokoll

Implementiert im Entwicklungszweig, noch nicht veröffentlicht oder persönlich installiert.

- Ein als fehlgeschlagen markiertes Online-Update bietet im vorhandenen Updatefenster „Erneut vorbereiten“ an. Ein Klick bestätigt genau einen Versuch; keine automatische Wiederholungsschleife.
- Die bestehende Einstellungssicherung muss erneut gelingen. Signaturprüfung und Update-Sperre gegen parallele Prozesse bleiben erhalten.
- Eine gültige lokale Datei wird wiederverwendet. Eine beschädigte Datei wird über den bestehenden verifizierten Downloadpfad ersetzt. Erst nach erfolgreicher Vorbereitung wird die Fehlermarkierung unter einem eindeutigen Sicherungsnamen archiviert.
- Offene Dokumente werden nicht geschlossen. Der Versionswechsel erfolgt beim nächsten Öffnen. Ein erneuter Startfehler setzt die Sperre erneut.
- Der Windows-Starter schreibt lokal unter `%LOCALAPPDATA%/PDF Werkbank/Online-Updates/startup.log`: UTC-Zeitpunkt, Version, feste Kategorie und gegebenenfalls numerischen Fehler-/Rückgabecode. Keine Inhalte, persönlichen Pfade oder Fehlermeldungstexte. Rotation bei über 64 KiB, eine Vorgängerdatei. Protokollierungsfehler verhindern keinen Start. Keine Übertragung.
- Bestehendes Startzeitlimit und Rückfall auf vorherige Version bleiben erhalten. Die ursprüngliche Ursache des persönlichen Fehlers vom 02.12.2026 ist nicht rückwirkend bewiesen.

Prüfungen am 03.12.2026 in getrennten Testverzeichnissen:

- `test_startup_retry.py`: echte Testsignaturen, ungültige Signatur, gültiger Cache, beschädigter Cache mit fehlgeschlagener und erfolgreicher Ersetzung, archivierte Fehlermarkierungen, erneute Sperre, paralleler Aufruf, Sicherungsfehler, einmalige Bestätigung, alle 20 Sprachen und RTL.
- Bestehende Tests `test_online_updates.py`, `test_update_window.py`, `test_update_preservation.py`, `test_update_center.py`, `test_ui_languages.py`, `test_release_notes.py` bestanden.
- Windows-Starter kompiliert. Getrennte Prozessversuche: Bereitschaftssignal akzeptiert; Ende ohne Signal erkannt; Sicherungsblockade gesondert behandelt; fehlendes Signal nach 30 Sekunden als Timeout erkannt.
- Protokollrotation, Schreibsperre und Ausschluss persönlicher Pfade geprüft.
- Persönliche PDF-Digital-Installation blieb geöffnet und reagierte; keine Dokumente oder Einstellungen für diese Prüfung verändert.
