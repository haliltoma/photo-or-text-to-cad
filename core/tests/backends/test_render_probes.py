"""Custom views, visibility probes and the orientation aids of the render (2.8-F2)."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from cadai_core.backends.api import RenderRequest, View

from . import sources as S


@pytest.fixture(scope="module")
def plate_stl(tmp_path_factory, backend):
    r = backend.build(S.PLATE, tmp_path_factory.mktemp("plate-probe"))
    assert r.ok, r.error
    from pathlib import Path

    return Path(r.files["stl"])


def mouth(pid: str, x: float, y: float, z: float) -> dict:
    return {"id": pid, "kind": "mouth", "points": [[x, y, z]]}


def test_a_probe_in_a_hole_opening_is_seen_from_the_open_side_only(plate_stl, backend) -> None:
    # the plate's holes (r 3) run along Z through z 0..5 at x +-20, y +-10
    probes = [mouth("m", 20, 10, 5.0)]
    data = backend.render_sheet(
        plate_stl, None, ["top", "bottom", "front"], probes=probes, report_cell=546
    )
    assert data["visible"]["top"]["m"] == [1, 1]
    assert data["visible"]["bottom"]["m"] == [1, 1]  # a through hole opens on both faces
    assert data["visible"]["front"]["m"][0] == 0  # the side wall of the plate is in front of it
    assert data["ppm"]["top"] > 0


def test_a_covered_opening_is_not_seen(plate_stl, backend) -> None:
    # a point inside the plate's body is never in the air: nothing but the surface is seen
    covered = {"id": "c", "kind": "mouth", "points": [[0.0, 0.0, 0.0]]}
    data = backend.render_sheet(plate_stl, None, ["top"], probes=[covered])
    assert data["visible"]["top"]["c"] == [0, 1]


def test_surface_probes_need_a_surface_at_their_depth(plate_stl, backend) -> None:
    on_top = {"id": "s", "kind": "surface", "points": [[0.0, 0.0, 5.0]]}
    inside = {"id": "i", "kind": "surface", "points": [[0.0, 0.0, 1.0]]}
    data = backend.render_sheet(plate_stl, None, ["top", "bottom"], probes=[on_top, inside])
    assert data["visible"]["top"]["s"] == [1, 1]
    assert data["visible"]["top"]["i"] == [0, 1]
    assert data["visible"]["bottom"]["s"] == [0, 1]


def test_a_custom_view_looks_along_any_direction_and_a_cut_can_be_per_view(
    plate_stl, backend, tmp_path
) -> None:
    views = [
        {"label": "axis", "toward": [0.3, 0.2, 1.0]},
        {"label": "cut", "toward": [0, 1, 0], "section": [[0, 10, 0], [0, 1, 0]]},
    ]
    out = tmp_path / "s.png"
    data = backend.render_sheet(plate_stl, out, views, max_side_px=800)
    img = np.asarray(Image.open(out).convert("RGB")).astype(int)
    assert max(img.shape[:2]) <= 800 and "failed" not in data
    cap = (np.abs(img - np.array([232, 140, 46])).sum(axis=2) < 90).mean()
    assert cap > 0.01  # the second tile shows a cut face


def test_a_cut_that_removes_everything_is_reported_not_fatal(plate_stl, backend) -> None:
    views = [
        "top",
        {"label": "nothing", "toward": [0, 0, 1], "section": [[0, 0, -500], [0, 0, 1]]},
    ]
    data = backend.render_sheet(plate_stl, None, views, probes=[mouth("m", 0, 0, 9)])
    assert "nothing" in data["failed"] and "top" in data["visible"]


def test_annotated_renders_carry_an_axis_triad_and_the_floor_outline(plate_stl, backend, tmp_path):
    out = backend.render(
        plate_stl, tmp_path / "a.png", RenderRequest(views=(View.ISO,), show_dimensions=True)
    )
    img = np.asarray(Image.open(out).convert("RGB")).astype(int)
    h, w = img.shape[:2]
    corner = img[int(h * 0.80) :, : int(w * 0.20)]  # bottom left: the triad
    for rgb in ((214, 52, 52), (40, 150, 70), (45, 90, 215)):  # X red, Y green, Z blue
        assert (np.abs(corner - np.array(rgb)).sum(axis=2) < 60).sum() > 20, rgb
    assert (np.abs(img - np.array((120, 170, 120))).sum(axis=2) < 30).sum() > 200  # Z=0 outline
    plain = backend.render(plate_stl, tmp_path / "p.png", RenderRequest(views=(View.ISO,)))
    pimg = np.asarray(Image.open(plain).convert("RGB")).astype(int)
    pcorner = pimg[int(h * 0.80) :, : int(w * 0.20)]
    assert (np.abs(pcorner - np.array((214, 52, 52))).sum(axis=2) < 60).sum() == 0


def test_the_size_labels_read_and_stay_off_the_model(plate_stl, backend, tmp_path):
    out = backend.render(
        plate_stl,
        tmp_path / "t.png",
        RenderRequest(views=(View.TOP, View.FRONT), max_side_px=1092, show_dimensions=True),
    )
    img = np.asarray(Image.open(out).convert("RGB")).astype(int)
    bg = np.array([246, 247, 249])
    fg = np.abs(img - bg).sum(axis=2) > 12
    h = img.shape[0]
    cell = h  # two views side by side: each tile is as high as the sheet
    # the labels sit in the lowest 9 percent of the tile and hold ink ...
    band = fg[int(h * 0.905) : h, int(cell * 0.35) : cell - 3]
    assert band.sum() > 300
    # ... the model stops at 85 percent, and the strip between them is empty
    gap = fg[int(h * 0.865) : int(h * 0.905), int(cell * 0.35) : cell - 3]
    assert gap.sum() == 0
