# Opening and saving: 1 December 2026

Existing safeguards retained: validated temporary PDF followed by atomic replacement,
original-file protection, dirty-document retention on failure, result/folder actions.

Added: contextual, plain-text localized messages for open/save failures (OS error
numbers, missing paths, damaged/empty PDFs and existing password policies). A failed
save offers another destination in the same workflow without discarding changes.
The saved result displays both filename and directory. Existing destinations require
explicit confirmation with No as default; original hard-link aliases are protected.
Eleven new strings in all 20 interface languages (German source + 19 catalogs).

Validation uses synthetic documents and isolated settings, no personal documents.
12 selected test groups from resources extracted from the compiled Windows candidate:
file errors, result access, UI languages, review safety/resume, personal tools,
usability memory, application, workflows, page tools, whole-page fit, online updates.
The workflows test initially lacked OCR language data in its isolated fixture;
it passed after supplying the existing real traineddata files. No assertion removed.

New tests cover all 20 languages, actual modal choices, missing/corrupt/password PDFs,
disk-full injection, retry/cancel, dirty document and undo preservation, replacement
confirmation, hard-link protection, actual Windows sharing lock, encrypted save and
500-page PDF. Windows may report a sharing lock as access denied (WinError 5); the
message does not falsely assert a specific locking process. Native Windows Qt runs
also passed all 20 languages; German/Arabic error and result screenshots inspected.

Evidence outside repository: ../pdf-file-errors-qa/package-tests/results.json,
../pdf-file-errors-qa/workflows-real-ocr/result.log,
../pdf-file-errors-qa/native-final/file-errors-report.json,
../pdf-file-errors-qa/final-report.json. Embedded source/catalog hashes match source.

Candidate only. No version bump, signing, public release, website changes, or personal
installation. PDF Digital remains Windows-only. Rosavio jobs were not changed.
