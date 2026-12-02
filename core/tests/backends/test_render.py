"""Render: one contact-sheet PNG, headless, bounded size, distinct views."""

from __future__ import annotations

import itertools
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from cadai_core.backends.api import RenderRequest, View

from . import sources as S

BACKGROUND = np.array([246, 247, 249])


@pytest.fixture(scope="module")
def plate(
    tmp_path_factory,
) -> Path:
    from cadai_core.backends.build123d_backend import Build123dBackend

    r = Build123dBackend().build(S.PLATE, tmp_path_factory.mktemp("plate"))
    assert r.ok, r.error
    return Path(r.files["step"])


@pytest.fixture(scope="module")
def sheet(plate, backend, tmp_path_factory) -> Path:
    return backend.render(plate, tmp_path_factory.mktemp("r") / "sheet.png", RenderRequest())


def _load(p: Path) -> np.ndarray:
    return np.asarray(Image.open(p).convert("RGB")).astype(int)


def _tiles(img: np.ndarray, cols: int, rows: int):
    h, w = img.shape[0] // rows, img.shape[1] // cols
    return [img[r * h : (r + 1) * h, c * w : (c + 1) * w] for r in range(rows) for c in range(cols)]


def _foreground(tile: np.ndarray) -> float:
    return float((np.abs(tile - BACKGROUND).sum(axis=2) > 12).mean())


def test_png_is_valid_and_within_size_limit(sheet):
    with Image.open(sheet) as im:
        im.verify()
    with Image.open(sheet) as im:
        assert im.format == "PNG"
        assert max(im.size) <= 1568
        assert max(im.size) >= 1500  # uses the budget, not a thumbnail
    assert sheet.stat().st_size < 1_000_000  # API limit is 5 MB; keep tool results light


def test_default_sheet_is_a_single_2x2_image(sheet):
    img = _load(sheet)
    assert abs(img.shape[0] - img.shape[1]) <= 2


def test_image_is_not_empty(sheet):
    img = _load(sheet)
    assert _foreground(img) > 0.10
    for tile in _tiles(img, 2, 2):
        assert _foreground(tile) > 0.05


def test_the_four_views_differ_pairwise(sheet):
    tiles = _tiles(_load(sheet), 2, 2)
    for (i, a), (j, b) in itertools.combinations(enumerate(tiles), 2):
        changed = float((np.abs(a - b).sum(axis=2) > 30).mean())
        assert changed > 0.01, f"views {i} and {j} look the same ({changed:.3%} pixels differ)"


def test_views_are_labelled(sheet):
    for tile in _tiles(_load(sheet), 2, 2):
        corner = tile[4:26, 4:70]  # the model keeps a 10 % margin, so only the label is here
        assert _foreground(corner) > 0.02


def test_top_view_shows_the_holes(plate, backend, tmp_path):
    solid_src = S.PLATE.replace("p -= Pos(", "pass  # p -= Pos(")
    solid = backend.build(solid_src, tmp_path / "solid")
    assert solid.ok, solid.error
    req = RenderRequest(views=(View.TOP,))
    holed = _load(backend.render(plate, tmp_path / "holed.png", req))
    full = _load(backend.render(Path(solid.files["step"]), tmp_path / "full.png", req))
    ratio = _foreground(holed) / _foreground(full)
    expected = 1 - 4 * np.pi * 3**2 / (60 * 40)
    assert ratio == pytest.approx(expected, abs=0.02)


@pytest.mark.parametrize("n_views, cols, rows", [(1, 1, 1), (2, 2, 1), (3, 2, 2), (6, 3, 2)])
def test_any_number_of_views_in_one_sheet(plate, backend, tmp_path, n_views, cols, rows):
    views = tuple(list(View)[:n_views])
    p = backend.render(plate, tmp_path / "s.png", RenderRequest(views=views, max_side_px=800))
    img = _load(p)
    assert max(img.shape[:2]) <= 800
    assert img.shape[1] // cols >= 100
    for tile in _tiles(img, cols, rows)[:n_views]:
        assert _foreground(tile) > 0.03


@pytest.mark.parametrize("side", [256, 1024, 2576])
def test_max_side_is_respected(plate, backend, tmp_path, side):
    p = backend.render(plate, tmp_path / "s.png", RenderRequest(max_side_px=side))
    with Image.open(p) as im:
        assert max(im.size) <= side


def test_dimension_caption_stays_within_budget_and_changes_the_image(plate, backend, tmp_path):
    a = backend.render(plate, tmp_path / "a.png", RenderRequest(max_side_px=1000))
    b = backend.render(
        plate, tmp_path / "b.png", RenderRequest(max_side_px=1000, show_dimensions=True)
    )
    ia, ib = Image.open(a), Image.open(b)
    assert max(ib.size) <= 1000
    assert ib.size != ia.size or np.abs(_load(a) - _load(b)).sum() > 0


def test_section_view_differs_and_shows_a_cap(plate, backend, tmp_path):
    views = (View.ISO_BACK, View.BACK)
    plain = _load(backend.render(plate, tmp_path / "p.png", RenderRequest(views=views)))
    cut = _load(
        backend.render(
            plate,
            tmp_path / "c.png",
            # cut plane through the hole row (y = 10); the half the normal points to is removed
            RenderRequest(views=views, section_plane=((0, 10, 0), (0, 1, 0))),
        )
    )
    assert float(np.abs(plain - cut).mean()) > 3.0
    cap_pixels = (np.abs(cut - np.array([232, 140, 46])).sum(axis=2) < 90).mean()
    assert cap_pixels > 0.01
    plain_cap = (np.abs(plain - np.array([232, 140, 46])).sum(axis=2) < 90).mean()
    assert plain_cap == 0.0


def test_section_plane_that_removes_everything_is_an_error(plate, backend, tmp_path):
    from cadai_core.backends.build123d_backend import BackendError

    with pytest.raises(BackendError, match="removes the whole model"):
        backend.render(
            plate, tmp_path / "x.png", RenderRequest(section_plane=((0, 0, -500), (0, 0, 1)))
        )


def test_render_accepts_meshes_and_to_glb(plate, backend, tmp_path):
    stl = tmp_path / "m.stl"
    from cadai_core.backends.build123d_backend import Build123dBackend

    r = Build123dBackend().build(S.BOSS_PLATE, tmp_path / "b")
    stl = Path(r.files["stl"])
    p = backend.render(stl, tmp_path / "m.png", RenderRequest(views=(View.ISO,)))
    assert _foreground(_load(p)) > 0.05
    glb = backend.to_glb(stl, tmp_path / "m.glb")
    assert glb.read_bytes()[:4] == b"glTF"
    glb2 = backend.to_glb(plate, tmp_path / "s.glb")
    assert glb2.read_bytes()[:4] == b"glTF"


def test_render_missing_file_is_a_clear_error(backend, tmp_path):
    from cadai_core.backends.build123d_backend import BackendError

    with pytest.raises(BackendError, match="not found"):
        backend.render(tmp_path / "nope.step", tmp_path / "x.png", RenderRequest())


# ----------------------------------------------------------------- flatness regressions
# The earlier tests (non-empty, views differ) did not notice faces seen head-on being filled
# with dark noise: the depth-edge threshold was relative to the *visible* depth range (~0).

from scipy import ndimage


def _tile_geometry(img: np.ndarray):
    """(rgb, non_background mask) of a single-tile image without frame and label."""
    rgb = img[3:-3, 3:-3]
    fg = np.abs(rgb - BACKGROUND).sum(axis=2) > 12
    fg[:40, :] = False  # label band (the model keeps a 10 % margin, so nothing else is there)
    return rgb, fg


def _interior(fg: np.ndarray, margin: int = 6) -> np.ndarray:
    return ndimage.binary_erosion(fg, iterations=margin)


def _single_colour_fraction(rgb: np.ndarray, mask: np.ndarray) -> float:
    pix = rgb[mask]
    assert len(pix) > 500, "no interior to judge"
    colours, counts = np.unique(pix, axis=0, return_counts=True)
    mode = colours[counts.argmax()]
    return float((np.abs(pix - mode).max(axis=1) <= 2).mean())


def _render_one(backend, step: Path, view: View, tmp_path: Path, side: int = 700) -> np.ndarray:
    p = backend.render(
        step, tmp_path / f"{view.value}.png", RenderRequest(views=(view,), max_side_px=side)
    )
    return _load(p)


@pytest.fixture(scope="module")
def built_step(tmp_path_factory):
    from cadai_core.backends.build123d_backend import Build123dBackend

    def make(src: str) -> Path:
        r = Build123dBackend().build(src, tmp_path_factory.mktemp("m"))
        assert r.ok, r.error
        return Path(r.files["step"])

    return make


@pytest.mark.parametrize(
    "view", [View.FRONT, View.BACK, View.LEFT, View.RIGHT, View.TOP, View.BOTTOM]
)
def test_box_face_is_one_colour_in_every_axis_view(backend, built_step, tmp_path, view):
    rgb, fg = _tile_geometry(_render_one(backend, built_step(S.BOX), view, tmp_path))
    assert _single_colour_fraction(rgb, _interior(fg)) >= 0.99


@pytest.mark.parametrize("view", [View.FRONT, View.RIGHT, View.TOP])
def test_bracket_faces_are_flat_in_axis_views(backend, built_step, tmp_path, view):
    rgb, fg = _tile_geometry(_render_one(backend, built_step(S.BRACKET_FLAT), view, tmp_path))
    assert _single_colour_fraction(rgb, _interior(fg)) >= 0.99


def test_plate_top_view_holes_are_round_background_and_plate_is_flat(backend, plate, tmp_path):
    rgb, fg = _tile_geometry(_render_one(backend, plate, View.TOP, tmp_path))
    assert _single_colour_fraction(rgb, _interior(fg)) >= 0.99
    # holes: background-coloured regions fully enclosed by the plate
    plate_mask = ndimage.binary_fill_holes(fg)
    labels, n = ndimage.label(plate_mask & ~fg)
    sizes = ndimage.sum(np.ones_like(labels), labels, range(1, n + 1))
    holes = [i + 1 for i, s in enumerate(sizes) if s > 200]
    assert len(holes) == 4
    for h in holes:
        region = labels == h
        ys, xs = np.nonzero(region)
        w, hgt = np.ptp(xs) + 1, np.ptp(ys) + 1
        assert abs(w - hgt) <= 3  # round, not squashed
        assert region.sum() / (w * hgt) == pytest.approx(np.pi / 4, abs=0.04)
        inner = ndimage.binary_erosion(region, iterations=3)
        assert (np.abs(rgb[inner] - BACKGROUND).sum(axis=1) <= 12).all()  # really background


def test_iso_faces_have_distinct_tones_and_smooth_interiors(backend, built_step, tmp_path):
    rgb, fg = _tile_geometry(_render_one(backend, built_step(S.BOX), View.ISO, tmp_path))
    interior = _interior(fg)
    lum = rgb.astype(float) @ np.array([0.299, 0.587, 0.114])
    mean = ndimage.uniform_filter(lum, 3)
    var = ndimage.uniform_filter(lum**2, 3) - mean**2
    assert (var[interior] > 4.0).mean() < 0.05  # only the thin face-to-face edge lines vary
    tones = np.round(lum[interior & (var < 1.0)] / 4).astype(int)
    values, counts = np.unique(tones, return_counts=True)
    big = values[counts > 0.05 * interior.sum()]
    assert len(big) >= 3  # top, left and right faces


@pytest.mark.parametrize("src", [S.CYL_FILLET, S.FILLET_BOX])
def test_curved_surfaces_shade_smoothly_without_noise(backend, built_step, tmp_path, src):
    rgb, fg = _tile_geometry(_render_one(backend, built_step(src), View.ISO, tmp_path))
    interior = _interior(fg)
    lum = rgb.astype(float) @ np.array([0.299, 0.587, 0.114])
    gy, gx = np.gradient(lum)
    grad = np.hypot(gx, gy)[interior]
    assert (grad > 12).mean() < 0.03  # smooth gradients and a few crisp edges, no speckle
