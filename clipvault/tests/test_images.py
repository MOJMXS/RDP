import io

import pytest
from PIL import Image

from clipvault.images import dib_to_png, human_size, make_thumbnail, png_to_dib, to_png


def sample(size=(64, 40), color=(10, 120, 200)):
    return Image.new("RGB", size, color)


def test_to_png_encodes_and_reports_size():
    png, width, height = to_png(sample())
    assert png.startswith(b"\x89PNG")
    assert (width, height) == (64, 40)


def test_to_png_keeps_transparency():
    png, _, _ = to_png(Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    with Image.open(io.BytesIO(png)) as image:
        assert image.mode == "RGBA"


def test_thumbnail_fits_inside_the_box_and_keeps_aspect():
    png, _, _ = to_png(sample((800, 400)))
    thumb = make_thumbnail(png, max_side=100)
    with Image.open(io.BytesIO(thumb)) as image:
        assert max(image.size) <= 100
        assert image.size == (100, 50)


def test_thumbnail_of_garbage_returns_none():
    assert make_thumbnail(b"not an image") is None


def test_dib_round_trip_recovers_the_image():
    """CF_DIB is a BMP without its 14-byte file header - the exact clipboard shape."""
    buffer = io.BytesIO()
    sample((32, 16), (255, 0, 0)).save(buffer, format="BMP")
    dib = buffer.getvalue()[14:]

    result = dib_to_png(dib)
    assert result is not None
    png, width, height = result
    assert (width, height) == (32, 16)
    with Image.open(io.BytesIO(png)) as image:
        assert image.convert("RGB").getpixel((0, 0)) == (255, 0, 0)


def test_dib_of_garbage_returns_none():
    assert dib_to_png(b"\x00" * 8) is None
    assert dib_to_png(b"\x28" + b"\x00" * 60) is None


def test_png_to_dib_produces_a_headerless_bitmap():
    png, _, _ = to_png(sample((16, 8)))
    dib = png_to_dib(png)
    assert dib is not None
    assert int.from_bytes(dib[:4], "little") == 40      # BITMAPINFOHEADER
    round_tripped = dib_to_png(dib)
    assert round_tripped is not None and round_tripped[1:] == (16, 8)


@pytest.mark.parametrize("value,expected", [(0, "0 B"), (900, "900 B"),
                                            (2048, "2.0 KB"), (5 * 1024 * 1024, "5.0 MB")])
def test_human_size(value, expected):
    assert human_size(value) == expected
