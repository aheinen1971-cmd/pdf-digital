# Gemeinsame Offline-KI unter Windows

PDF Digital verwaltet das lokale Modell. Die Rosavio Beta benötigt die passende PDF-Digital-Version auf demselben PC im selben Windows-Benutzerkonto. Das Modell muss bereits eingerichtet sein. PDF Digital zuerst öffnen. Die Beta erhält keinen Zugriff auf geöffnete PDFs oder die Auswahl im PDF-Programm.

Der Dienst startet mit PDF Digital, wenn Modell und Laufzeit vorhanden sind. Erst eine Anfrage lädt das Modell. Die lokale Sitzung endet mit PDF Digital. Nach drei Minuten Leerlauf gibt der Dienst den Modellspeicher frei. Das nächste Laden kann entsprechend länger dauern.

## Verarbeitung

- Ein Modellprozess pro PDF-Digital-Instanz mit einer aktiven Anfrage und maximal acht wartenden Aufträgen. Der erste Dienst mit exklusiver Sitzung bedient die Beta.
- Der Dialog verarbeitet nur Text, den der Nutzer selbst eingibt. Bis zu 4000 Zeichen Text und 400 Zeichen Frage. Antworten sind Vorschläge ohne ausführbare Aktionen.
- Abbruch entfernt wartende Aufträge. Bei bereits laufender Berechnung wird das Ergebnis verworfen. Die Berechnung kann bis zum Ende weiterlaufen, damit andere Aufträge unberührt bleiben.
- Die Sitzung nutzt die IPv4-Loopbackadresse und ein zufälliges Sitzungstoken im lokalen Benutzerdatenordner von PDF Digital. Kein Token im Browserprofil. Keine Garantie gegen andere Programme mit Zugriff auf dasselbe Windows-Konto.
- Der Dienst leitet keine beliebigen Modellparameter weiter. Er erlaubt nur Zusammenfassen, einfaches Erklären und Fragen zum Text. Keine externen Modellabfragen und kein automatischer Modelldownload.
- Bei fehlender Verbindung PDF Digital öffnen und das lokale Modell prüfen. Bei einem abgebrochenen Programmstart PDF Digital neu öffnen.

## Regressionstests

Die Skripte tests/test_shared_ai.py und tests/test_beta_bridge.py mit der PDF-Digital-Testlaufzeit und dem Anwendungsverzeichnis im Python-Suchpfad ausführen. Beide arbeiten mit Testdaten und benötigen weder Modell noch Internet. Für tests/test_model_choice.py wird zusätzlich die vorhandene lokale Modelldatei über PDF_AI_TEST_MODEL benötigt.
