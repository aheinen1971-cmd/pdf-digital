# Verified update confirmation

Existing: automatic pre-switch backup, running-version label and protected restart.
Added: a 15-second non-modal confirmation after readiness, retained in the update
window for that session. It appears once per target version only if an existing
pre-switch backup matches both before and after window initialization: language,
toolbar favourites, print settings and reading positions. A backup first created
by the new process does not qualify as pre-switch evidence. No restore is performed.
Missing/corrupt backups, mismatches, fresh installations, downgrades and unchanged
versions cannot claim that preferences were retained.

Local validation, 5 December 2026:
- test_update_confirmation: 20 languages, RTL, real backups and isolated settings,
  once-only notice, mismatches, missing/corrupt backups, unchanged document bytes.
- Native Windows Qt execution of the same 20-language confirmation test passed.
- test_update_clarity, test_update_preservation, test_online_updates and
  test_update_window passed with isolated APPDATA/LOCALAPPDATA and INI settings.
- Screenshots saved in work/everyday-improvements-20261205/native.

No personal installation, document access, version bump or publication.
Release/package signing remains a separate release step.
