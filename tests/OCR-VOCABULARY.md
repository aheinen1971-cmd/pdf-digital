# Offline vocabulary and word reading

Existing: scan/text comparison with zoom, explicit correction approval, undo,
local confidence scores, review checkpoints, and local Windows text-to-speech.

Added: an explicit personal-word checkbox and optional known-word filter in the
confidence dialog, plus access to the existing reader for the selected word.
Words persist locally by OCR language combination. Case and punctuation remain
significant; Unicode NFC only unifies equivalent representations. Remembering
does not edit the document, change confidence, or mark occurrences reviewed.
Unchecking removes a word. The filter starts disabled so all candidates remain
inspectable. Its review count excludes hidden words without approving them.

No network service, automatic playback, or voice download was added. Reading
uses installed Windows voices; 20 translated interfaces do not imply 20 locally
installed voices. The original scan remains necessary to verify OCR accuracy.

Tests: test_personal_vocabulary exercises all 20 real Qt interfaces, persistence,
removal, language isolation, duplicate/case differences, Unicode normalization,
failed/corrupt storage, selection passed to the reader, and unchanged PDFs.
Related regression groups cover scan comparison/zoom, undo/confirmation,
checkpoints, confidence OCR, and actual Windows synthesis to silent memory.
Test settings and documents are isolated; personal profiles are not used.

This is a local candidate, not a released version or personal installation.
