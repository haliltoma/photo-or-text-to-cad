"""``Build123dBackend.preview_image``: an untrusted picture is opened only in the kernel sandbox and
leaves as a small, clean PNG/JPEG (no EXIF, no GPS, long side <= 1092 px)."""

from __future__ import annotations

import io
import time
from pathlib import Path

import pytest
from PIL import Image

from cadai_core.backends.build123d_backend import BackendError, Build123dBackend

SECRET = "SECRET-LOCATION-MARKER"


@pytest.fixture(scope="module")
def backend() -> Build123dBackend:
    return Build123dBackend()


def shown(backend: Build123dBackend, src: Path, tmp: Path) -> tuple[dict, bytes]:
    out = tmp / "out.bin"
    info = backend.preview_image(src, out)
    return info, out.read_bytes()


def photo_with_exif(path: Path, size=(400, 200), orientation: int = 1) -> None:
    img = Image.new("RGB", size, (200, 80, 20))
    exif = Image.Exif()
    exif[0x0112] = orientation  # orientation
    exif[0x010E] = SECRET  # image description
    exif[0x0131] = "PhoneCam 9000"  # software
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (41.0, 1.0, 2.0), "E", (29.0, 3.0, 4.0)
    img.save(path, "JPEG", exif=exif.tobytes())


def test_a_big_photo_is_shrunk_to_a_jpeg_and_loses_its_metadata(backend, tmp_path) -> None:
    src = tmp_path / "p.jpg"
    photo_with_exif(src, size=(4000, 3000))
    assert SECRET.encode() in src.read_bytes()  # the test file really carries it
    info, data = shown(backend, src, tmp_path)
    assert (
        info["mime"] == "image/jpeg"
        and info["size"] == [1092, 819]
        and info["orig"] == [4000, 3000]
    )
    assert data.startswith(b"\xff\xd8\xff")
    for needle in (SECRET.encode(), b"Exif", b"GPS", b"PhoneCam", b"ICC_PROFILE"):
        assert needle not in data, needle
    out = Image.open(io.BytesIO(data))
    assert out.size == (1092, 819) and not out.getexif()


def test_the_exif_orientation_is_applied_not_just_dropped(backend, tmp_path) -> None:
    src = tmp_path / "rot.jpg"
    photo_with_exif(src, size=(400, 200), orientation=6)  # "rotate 90 clockwise to view"
    info, data = shown(backend, src, tmp_path)
    assert info["size"] == [200, 400] and info["orig"] == [200, 400]
    assert Image.open(io.BytesIO(data)).size == (200, 400)


def test_a_small_picture_is_never_enlarged(backend, tmp_path) -> None:
    src = tmp_path / "s.png"
    Image.new("RGB", (120, 80), "red").save(src)
    info, data = shown(backend, src, tmp_path)
    assert info["size"] == [120, 80] and info["mime"] == "image/png" and data.startswith(b"\x89PNG")


def test_transparency_stays_png(backend, tmp_path) -> None:
    src = tmp_path / "t.png"
    Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(src)
    info, _ = shown(backend, src, tmp_path)
    assert info["mime"] == "image/png"


@pytest.mark.parametrize("fmt", ["WEBP", "BMP", "TIFF", "GIF"])
def test_the_other_allowed_formats_are_converted(backend, tmp_path, fmt: str) -> None:
    src = tmp_path / f"x.{fmt.lower()}"
    Image.new("RGB", (60, 40), "blue").save(src, fmt)
    info, data = shown(backend, src, tmp_path)
    assert info["format"] == fmt and info["size"] == [60, 40]
    assert data[:3] in (b"\xff\xd8\xff", b"\x89PN")


def test_an_animation_gives_its_first_frame(backend, tmp_path) -> None:
    src = tmp_path / "a.gif"
    frames = [Image.new("RGB", (30, 30), c) for c in ("red", "green", "blue")]
    frames[0].save(src, save_all=True, append_images=frames[1:])
    info, data = shown(backend, src, tmp_path)
    assert info["frames"] == 3
    assert Image.open(io.BytesIO(data)).convert("RGB").getpixel((5, 5))[0] > 200  # red


def test_a_200_megapixel_picture_is_refused_without_decoding_it(backend, tmp_path) -> None:
    src = tmp_path / "bomb.png"
    Image.new("1", (15000, 14000), 0).save(src)  # 210 MP, a few hundred KB on disk
    assert src.stat().st_size < 3 << 20
    t0 = time.monotonic()
    with pytest.raises(BackendError, match=r"more than 80000000 pixels"):
        backend.preview_image(src, tmp_path / "o")
    assert time.monotonic() - t0 < 20


def test_a_100_megapixel_picture_is_over_the_limit_too(backend, tmp_path) -> None:
    src = tmp_path / "big.png"
    Image.new("1", (10000, 10000), 0).save(src)
    with pytest.raises(BackendError, match=r"100 MP; the limit is 80 MP"):
        backend.preview_image(src, tmp_path / "o")


def test_a_damaged_picture_is_an_error_not_a_crash(backend, tmp_path) -> None:
    good = tmp_path / "g.jpg"
    Image.new("RGB", (800, 600), "gray").save(good)
    for name, data in (
        ("cut.jpg", good.read_bytes()[: good.stat().st_size // 3]),
        ("junk.jpg", b"\xff\xd8\xff" + b"\x00" * 200),
        ("empty.png", b""),
        ("text.png", b"hello world, not a picture"),
    ):
        p = tmp_path / name
        p.write_bytes(data)
        with pytest.raises(BackendError):
            backend.preview_image(p, tmp_path / "o")


def test_the_content_decides_not_the_name(backend, tmp_path) -> None:
    pdf = tmp_path / "fake.png"
    pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n")
    with pytest.raises(BackendError, match="not an image"):
        backend.preview_image(pdf, tmp_path / "o")
    svg = tmp_path / "x.jpg"
    svg.write_text("<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")
    with pytest.raises(BackendError):
        backend.preview_image(svg, tmp_path / "o")


def test_a_missing_file_and_a_link_are_refused(backend, tmp_path) -> None:
    with pytest.raises(BackendError, match="not found"):
        backend.preview_image(tmp_path / "nope.png", tmp_path / "o")
    real = tmp_path / "r.png"
    Image.new("RGB", (9, 9)).save(real)
    link = tmp_path / "l.png"
    link.symlink_to(real)
    with pytest.raises(BackendError, match="rejected"):
        backend.preview_image(link, tmp_path / "o")
