# Dateisperre beim Start — 05.12.2026

Lokal korrigiert und getestet, noch nicht veröffentlicht oder persönlich installiert.

Das persönliche Startprotokoll meldete am 05.12.2026 um 21:31:50 UTC für 1.93.0 `start_failed`, HRESULT -2147024864 (Windows sharing violation). Das Protokoll enthält keinen Dateipfad/Stack; der genaue damalige Auslöser ist deshalb nicht rückwirkend beweisbar.

Eine konkrete Race Condition wurde nachgestellt: Der Starter sieht die Bereitschaftsdatei, während die Kindanwendung diese noch geöffnet hält. `File.Delete` im `finally` warf denselben Fehler und überschrieb den bereits erfolgreichen Start. Dadurch konnte eine unnötige Fehlermarkierung und ein Rückfall ausgelöst werden.

Die Bereinigung der eindeutigen temporären Bereitschaftsdatei ist nun best effort. IO-, Berechtigungs- und Sicherheitsfehler werden datensparsam als `ready_cleanup_deferred` aufgezeichnet und verändern nicht das Startergebnis. Es gibt keine automatische Wiederholung des Programmstarts. Eine gesperrte kleine temporäre Datei darf zurückbleiben. Starttimeout, Rückfall, Signaturprüfung und Einstellungssicherung bleiben unverändert.

## Nachweise

- `test_startup_file_lock.py` kompiliert alten und neuen echten Launcher mit einem Test-Einstiegspunkt. Fünf echte Dateisperren verursachen vorher fünfmal HRESULT -2147024864 und nachher fünf erfolgreiche Startbestätigungen. Normalstart, Ende vor Bereitschaft, Sicherungsblockade und echter 30-Sekunden-Timeout werden für beide Fassungen geprüft. Temporäre Testprofile, keine persönliche Anwendung.
- Acht Quelltestgruppen bestanden: startup_retry, online_updates, update_window, update_preservation, update_center, ui_languages, file_errors, vocabulary_manager.
- Native Qt-Prüfung von startup_retry für alle 20 Sprachen und RTL bestanden; Einstellungen bleiben in separaten Testdateien erhalten. Keine neuen UI-Texte notwendig.
- Reguläres Windows-Testpaket erfolgreich kompiliert. Zusätzlicher review_quality_speech-Test bestand aus den extrahierten Paketressourcen mit dem enthaltenen Sprachhelfer. Der vorherige Quelltest ohne read_aloud.exe scheiterte erwartbar beim Stimmenabruf; kein Produktfehler daraus abgeleitet.
- Belege: `work/pdf-lock-regression-20261205/`, Testskript `work/test-pdf-lock-regression.py` im übergeordneten Arbeitsbereich.

Persönliche Fehlermarkierung, Dokumente, Einstellungen und Installation wurden nicht verändert. Diese Korrektur benötigt eine separate Veröffentlichung, bevor sie beim Nutzer wirksam wird.
