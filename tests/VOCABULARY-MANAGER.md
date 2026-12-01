# Offline dictionary management, backup, and reading context

Existing: explicit local word memory, optional known-word filter, OCR review
checkpoints and single-word Windows reading. These remain unchanged.

Added: a dictionary manager reachable from Start without an open PDF and from
OCR review. Search, edit and confirmed delete operate on one language group.
The list refreshes OCR filtering after closing. Word edits do not edit PDFs.

Export uses an atomic QSaveFile write. Import accepts only a bounded, versioned
UTF-8 JSON schema with recognized OCR language identifiers and valid words.
It previews all imported words and the new/existing counts before explicit
confirmation. Merge preserves existing groups, deduplicates NFC-equivalent
spellings, and keeps case/punctuation distinctions. Invalid or cancelled imports
do not change settings. No network service or executable import formats.

Read line uses native OCR block/paragraph/line identity, in native TSV order.
It includes high-confidence context, not only displayed uncertain words; it
does not guess across columns. Legacy/synthetic data without line identity
disables line reading. Existing 1.90 checkpoint hashes deliberately ignore this
new display-only metadata, preserving progress when recognition is unchanged.
Installed Windows voices are required; 20 translated UIs do not imply 20 voices.

test_vocabulary_manager covers all 20 real Qt interfaces, RTL, filtering,
editing, delete confirmation/default No, import preview/cancel/merge, JSON
validation/limits/Unicode, settings rollback and persistence, old checkpoint
compatibility, line selection and unchanged PDF bytes. Related regression tests
exercise real OCR in 20 languages and actual Windows synthesis to silent memory.
All tests use isolated settings and neutral generated documents.

Local candidate only; not published or installed in the user's personal setup.
