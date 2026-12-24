"""A running local model must not hold a closed document open on Windows."""
import sys
import tempfile
from pathlib import Path

import pymupdf
from local_ai import start_private_engine

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "sample.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.save(path)
    original = path.read_bytes()
    with pymupdf.open(path) as pdf:
        child = start_private_engine(Path(sys.executable), ["-c", "import time;time.sleep(30)"])
    try:
        assert child.poll() is None
        moved = path.with_suffix(".moved")
        path.rename(moved)
        assert moved.read_bytes() == original
        moved.unlink()
        assert child.poll() is None
    finally:
        child.kill()
        child.wait(timeout=5)
print("PASS: file released while child is running")
