"""Image helpers built on Pillow: everything is normalised to PNG on the way in."""

from __future__ import annotations

import io

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:      # the app needs Pillow, the tests for text do not
    Image = None         # type: ignore[assignment]
    PIL_AVAILABLE = False


def to_png(image) -> tuple[bytes, int, int]:
    """Encode a PIL image as PNG, keeping transparency when it has any."""
    if image.mode not in ("RGB", "RGBA", "L", "P"):
        image = image.convert("RGBA")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), image.width, image.height


def make_thumbnail(png_bytes: bytes, max_side: int = 360) -> bytes | None:
    """A small PNG used by the list and the preview pane."""
    if not PIL_AVAILABLE:
        return None
    try:
        with Image.open(io.BytesIO(png_bytes)) as image:
            image.load()
            copy = image.copy()
    except Exception:
        return None
    copy.thumbnail((max_side, max_side), Image.LANCZOS)
    buffer = io.BytesIO()
    if copy.mode == "P":
        copy = copy.convert("RGBA")
    copy.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def png_to_dib(png_bytes: bytes) -> bytes | None:
    """Strip the 14-byte BMP file header so the result can go on the clipboard as CF_DIB."""
    if not PIL_AVAILABLE:
        return None
    try:
        with Image.open(io.BytesIO(png_bytes)) as image:
            flat = image.convert("RGB")
            buffer = io.BytesIO()
            flat.save(buffer, format="BMP")
    except Exception:
        return None
    return buffer.getvalue()[14:]


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def dib_to_png(data: bytes) -> tuple[bytes, int, int] | None:
    """Convert a CF_DIB clipboard blob (a BMP without its 14-byte file header) to PNG.

    The pixel-data offset has to be reconstructed: header size, the optional
    BI_BITFIELDS masks, and the colour table all sit between the two.
    """
    if not PIL_AVAILABLE or len(data) < 40:
        return None
    import struct

    header_size = struct.unpack_from("<I", data, 0)[0]
    bit_count = struct.unpack_from("<H", data, 14)[0]
    compression = struct.unpack_from("<I", data, 16)[0]
    colours_used = struct.unpack_from("<I", data, 32)[0]

    if bit_count <= 8:
        palette_entries = colours_used or (1 << bit_count)
    else:
        palette_entries = colours_used
    masks = 12 if (compression == 3 and header_size == 40) else 0
    offset = 14 + header_size + masks + palette_entries * 4

    file_header = b"BM" + struct.pack("<IHHI", 14 + len(data), 0, 0, offset)
    try:
        with Image.open(io.BytesIO(file_header + data)) as image:
            image.load()
            return to_png(image.copy())
    except Exception:
        return None
