# Offline review usability

Existing: local dictionary manager, explicit edits/import confirmation, review
progress and next-word navigation inside the review window, local speech.

Added: undo dictionary edits, deletion and import during the current manager
session (bounded history, no redo). A snapshot mismatch prevents undo from
overwriting changes made elsewhere. Failed saves do not consume history.

OCR word and line reading now suggest an installed voice matching one of the
selected OCR languages. Missing language matches leave the voice unselected,
disable playback, and show a translated prompt. Manual choice remains possible.
No voices are downloaded and no text is uploaded. Generic page reading without
an explicit OCR language retains its existing default selection.

The OCR correction editor now offers Next unreviewed item. It preserves current
drafts, reuses the chosen language and in-memory word position, and opens review
at the next unreviewed word on that page, wrapping if needed. It never silently
marks a word reviewed or applies draft edits. Existing next-pending-page action
remains separate. Completed records do not select a word for correction/reading.

Tests cover all 20 real Qt interfaces/RTL, edit/delete/import undo, conflict
protection, preferred/missing/manual voices and all 20 language mappings,
editor entry/next-word selection/complete state, and unchanged PDFs. Related
regression tests use real OCR in 20 languages and actual installed Windows
speech voices to silent memory; no personal settings/documents are used.

Local candidate only; not published or personally installed.
