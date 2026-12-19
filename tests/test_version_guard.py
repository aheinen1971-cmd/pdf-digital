from pathlib import Path
from unittest.mock import patch
import os
import pdf_werkbank as m
from update_worker import version_tuple

label = ".".join(map(str, m.VERSION))
assert version_tuple(label) == m.VERSION
with patch.dict(os.environ, {"PDF_WERKBANK_EXPECTED_VERSION": "0.0.0"}), patch.object(m,"QApplication") as app:
    assert m.main() == 24
    app.assert_not_called()
current = Path("PDF-Werkbank-" + label + ".exe")
future = Path("PDF-Werkbank-999.0.0.exe")
assert not m.newer_launcher(current, "old.exe")
assert not m.newer_launcher(future, future.absolute())
assert not m.newer_launcher(Path("PDF-Werkbank-1.99.0.exe"), current)
assert not m.newer_launcher(None, current)
assert m.newer_launcher(future, current)
print(label, "startup mismatch stopped, self-launch and downgrade rejected, newer version accepted")
