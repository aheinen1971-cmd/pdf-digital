# Verständliches Autoupdate und kontrollierter Neustart

Stand 05.12.2026: lokal umgesetzt und geprüft, nicht veröffentlicht oder persönlich installiert.

Bereits vorhanden waren Versionsangaben, tatsächlicher Downloadfortschritt, technische Fehlerkategorien, Projektsignaturprüfung, Einstellungssicherung und ausdrücklich bestätigtes erneutes Vorbereiten gesperrter Freigaben.

Ergänzt:

- Das gemeinsame Updatefenster nennt zusätzlich eindeutig die laufende Version. Ein geprüftes vorbereitetes Update zeigt seine tatsächliche Version und den Zeitpunkt des Wechsels. Ein erfolgreicher Worker-Rückgabecode allein reicht nicht für eine Bereitschaftsmeldung.
- „Jetzt neu starten“ erscheint ausschließlich für ein durch den vorhandenen Prüfer akzeptiertes Paket mit eingerichteter Laufzeit. Beim Klick erneute Prüfung, Synchronisation und Sicherung der Einstellungen, anschließend erneute Kandidatenprüfung. Offene PDFs (auch bereits gespeicherte) blockieren den Neustart mit dem Hinweis, sie zuerst zu speichern und zu schließen. Keine Änderungen werden automatisch gespeichert oder verworfen.
- Abgelehntes Schließen, Sicherungsfehler, geänderter Kandidat und fehlende Freigabe verhindern den Prozessstart. Genau ein Neustart pro Aktion. Bei unmittelbarem Prozessstartfehler wird das bisherige Fenster wieder angezeigt. Der bestehende native Starter behandelt spätere Startfehler mit seinem bisherigen Rückfallmechanismus.
- Fehlerhinweise nennen passende nächste Schritte für parallele Vorbereitung, fehlende/ungültige Signatur, Verbindungs-/Speicher-/Schreibprobleme und fehlgeschlagene Sicherung. Bestehender bestätigter Retry nach Startfehler bleibt erhalten.
- 209 zusätzliche Übersetzungen für 19 Sprachen, Deutsch aus den Quelltexten: insgesamt 20 Oberflächensprachen einschließlich RTL.

Prüfungen:

- Zehn Testgruppen aus den Ressourcen des frisch kompilierten Windows-Testpakets bestanden: update_clarity, startup_retry, online_updates, update_window, update_preservation, update_center, ui_languages, file_errors, vocabulary_manager, review_quality_speech.
- Native Qt-Ausführung von update_clarity über alle 20 Sprachen, Screenshots erstellt; Deutsch und Arabisch visuell auf Lesbarkeit/Anordnung kontrolliert.
- test_update_restart_process: echter neutraler Windows-Prozess, reguläres Schließen des alten Testfensters, Ende der Ereignisschleife und erhaltene Testeinstellungen. Kandidatenauswahl hierfür gezielt ersetzt; kryptographische Positiv-/Negativfälle werden separat in den Updateprüfungen getestet. Kein echter persönlicher Versionswechsel in diesem Test.
- Original und geänderte Test-PDFs unverändert, offene Dokumente blockieren Neustart. Keine Übertragung von Dokumenten oder Einstellungen.
- Belege im übergeordneten Arbeitsbereich `work/pdf-update-clarity-20261205/`.

Die persönliche Version 1.94.0 blieb unverändert. Keine Veröffentlichung, neue Versionsnummer oder Websiteänderung im Rahmen dieses Auftrags.
