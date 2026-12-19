"""Render the ela SVG logo to a multi-size Windows .ico and PNG."""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / "ela" / "assets" / "ela.svg"
ICO = ROOT / "ela" / "assets" / "ela.ico"
PNG = ROOT / "ela" / "assets" / "ela.png"


def render_png(renderer, size: int) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF
    from PySide6.QtGui import QImage, QPainter

    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def build_ico(images: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    payload = bytearray()
    for size, png in images:
        dim = 0 if size >= 256 else size
        entries += struct.pack(
            "<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(payload)
        )
        payload += png
    return header + bytes(entries) + bytes(payload)


def main() -> int:
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication(sys.argv[:1])
    renderer = QSvgRenderer(str(SVG))
    if not renderer.isValid():
        print(f"invalid svg: {SVG}", file=sys.stderr)
        return 2
    sizes = (16, 24, 32, 48, 64, 128, 256)
    images = [(size, render_png(renderer, size)) for size in sizes]
    ICO.write_bytes(build_ico(images))
    PNG.write_bytes(dict(images)[256])
    print(f"wrote {ICO} ({ICO.stat().st_size} bytes) and {PNG}")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
