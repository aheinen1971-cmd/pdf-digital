# SPDX-License-Identifier: AGPL-3.0-only
"""Package the approved transparent rose as a multi-resolution Windows icon."""
from pathlib import Path
from PIL import Image

SIZES = (16, 20, 24, 28, 32, 36, 40, 48, 52, 60, 64, 72, 80, 96, 128, 160, 192, 256)


def main():
    directory = Path(__file__).resolve().parent
    with Image.open(directory / "pdf-rose.png") as source:
        if "A" not in source.getbands() or min(source.size) < 256:
            raise ValueError("Expected a transparent high-resolution source")
        source.save(directory / "pdf-werkbank.ico", format="ICO",
                    sizes=[(n, n) for n in SIZES])


if __name__ == "__main__":
    main()
