"""2.5D scan conversion of an oriented mesh: material intervals per XY cell, layer occupancy.

Method: every triangle is projected on a regular XY grid (cell centres, slightly jittered so a
centre never sits on a model edge); each covered cell gets a hit (z, facing up/down). Sorted
by z, the hits of a valid cell alternate "enter material" (down-facing) / "leave material"
(up-facing), giving the material intervals along Z. Cells whose hits do not alternate (an edge
hit that survived de-duplication) are dropped and counted in ``invalid_fraction``.

Accuracy: lengths are good to one cell (``cell``); features narrower than a cell can vanish.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from cadai_core.printability._geom import Pose

JITTER = (0.1318, 0.0764)  # fraction of a cell
CHUNK = 1_200_000


@dataclass
class Raster:
    cell: float
    nx: int
    ny: int
    x0: float
    y0: float
    cells: np.ndarray  # (K,) flat cell index (iy * nx + ix), sorted by (cell, z_in)
    z_in: np.ndarray
    z_out: np.ndarray
    face_in: np.ndarray  # face that opens each interval (its underside)
    invalid_fraction: float

    @property
    def ncells(self) -> int:
        return self.nx * self.ny

    def centre_xy(self, flat: np.ndarray) -> np.ndarray:
        iy, ix = np.divmod(flat, self.nx)
        return np.c_[
            self.x0 + (ix + 0.5 + JITTER[0]) * self.cell,
            self.y0 + (iy + 0.5 + JITTER[1]) * self.cell,
        ]


def rasterize(pose: Pose, cell: float) -> Raster:
    v = pose.verts
    x0 = float(v[:, 0].min()) - 1e-9
    y0 = float(v[:, 1].min()) - 1e-9
    nx = int(np.ceil((v[:, 0].max() - x0) / cell)) + 1
    ny = int(np.ceil((v[:, 1].max() - y0) / cell)) + 1
    tri = pose.tri
    ax, ay, az = tri[:, 0, 0], tri[:, 0, 1], tri[:, 0, 2]
    bx, by, bz = tri[:, 1, 0], tri[:, 1, 1], tri[:, 1, 2]
    cx, cy, cz = tri[:, 2, 0], tri[:, 2, 1], tri[:, 2, 2]
    det = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    ok = np.abs(det) > 1e-12
    ilo = np.ceil((np.minimum(np.minimum(ax, bx), cx) - x0) / cell - 0.5 - JITTER[0]).astype(int)
    ihi = np.floor((np.maximum(np.maximum(ax, bx), cx) - x0) / cell - 0.5 - JITTER[0]).astype(int)
    jlo = np.ceil((np.minimum(np.minimum(ay, by), cy) - y0) / cell - 0.5 - JITTER[1]).astype(int)
    jhi = np.floor((np.maximum(np.maximum(ay, by), cy) - y0) / cell - 0.5 - JITTER[1]).astype(int)
    ilo, jlo = np.maximum(ilo, 0), np.maximum(jlo, 0)
    ihi, jhi = np.minimum(ihi, nx - 1), np.minimum(jhi, ny - 1)
    wi, wj = ihi - ilo + 1, jhi - jlo + 1
    ok &= (wi > 0) & (wj > 0)
    tids = np.flatnonzero(ok)
    counts = (wi * wj)[tids]
    out_c, out_z, out_s, out_f = [], [], [], []
    start = 0
    while start < len(tids):
        cs = np.cumsum(counts[start:])
        stop = start + max(1, int(np.searchsorted(cs, CHUNK, side="right")))
        t = tids[start:stop]
        c = counts[start:stop]
        start = stop
        rep = np.repeat(np.arange(len(t)), c)
        first = np.cumsum(c) - c
        local = np.arange(int(c.sum())) - np.repeat(first, c)
        tt = t[rep]
        ii = ilo[tt] + local % wi[tt]
        jj = jlo[tt] + local // wi[tt]
        px = x0 + (ii + 0.5 + JITTER[0]) * cell
        py = y0 + (jj + 0.5 + JITTER[1]) * cell
        d = det[tt]
        w0 = ((bx[tt] - px) * (cy[tt] - py) - (cx[tt] - px) * (by[tt] - py)) / d
        w1 = ((cx[tt] - px) * (ay[tt] - py) - (ax[tt] - px) * (cy[tt] - py)) / d
        w2 = 1.0 - w0 - w1
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        tt, ii, jj, w0, w1, w2, d = (a[inside] for a in (tt, ii, jj, w0, w1, w2, d))
        out_c.append(jj * nx + ii)
        out_z.append(w0 * az[tt] + w1 * bz[tt] + w2 * cz[tt])
        out_s.append(np.where(d > 0, 1, -1))
        out_f.append(tt)
    if not out_c:
        e = np.empty(0)
        return Raster(cell, nx, ny, x0, y0, e.astype(int), e, e, e.astype(int), 0.0)
    hc, hz = np.concatenate(out_c), np.concatenate(out_z)
    hs, hf = np.concatenate(out_s), np.concatenate(out_f)
    order = np.lexsort((hz, hc))
    hc, hz, hs, hf = hc[order], hz[order], hs[order], hf[order]
    # drop the second hit of a shared edge: same cell, same facing, same height
    tol = 1e-7 * max(1.0, float(v[:, 2].max()))
    dup = np.r_[False, (hc[1:] == hc[:-1]) & (hs[1:] == hs[:-1]) & (np.abs(hz[1:] - hz[:-1]) < tol)]
    hc, hz, hs, hf = hc[~dup], hz[~dup], hs[~dup], hf[~dup]
    newcell = np.r_[True, hc[1:] != hc[:-1]]
    cellstart = np.flatnonzero(newcell)
    seg = np.cumsum(newcell) - 1
    pos = np.arange(len(hc)) - cellstart[seg]
    expected = np.where(pos % 2 == 0, -1, 1)
    bad_cell = np.zeros(len(cellstart), bool)
    bad_cell[seg[hs != expected]] = True
    n_in_cell = np.diff(np.r_[cellstart, len(hc)])
    bad_cell |= n_in_cell % 2 == 1
    keep = ~bad_cell[seg]
    invalid = float(bad_cell.sum()) / max(1, len(cellstart))
    hc, hz, hf, pos = hc[keep], hz[keep], hf[keep], pos[keep]
    enter = pos % 2 == 0
    return Raster(cell, nx, ny, x0, y0, hc[enter], hz[enter], hz[~enter], hf[enter], invalid)


# --------------------------------------------------------------------------- occupancy


@dataclass
class Layers:
    step: float
    occ: np.ndarray  # (L, ny, nx) bool: layer centre inside material
    prev: np.ndarray  # occ shifted one layer up; layer 0 rests on the bed (all True)

    @property
    def n(self) -> int:
        return self.occ.shape[0]

    def z_of(self, k) -> np.ndarray:
        return (np.asarray(k) + 0.5) * self.step


def layer_step_for(
    height: float, layer_h: float, ncells: int, max_layers: int, budget: int
) -> float:
    step = max(layer_h, height / max_layers)
    layers = int(np.ceil(height / step))
    if layers * ncells > budget:
        step = height * ncells / budget
    return step


def occupancy(r: Raster, height: float, step: float) -> Layers:
    nl = max(1, int(np.ceil(height / step)))
    k_lo = np.ceil(r.z_in / step - 0.5).astype(int).clip(0, nl)
    k_hi = np.ceil(r.z_out / step - 0.5).astype(int).clip(0, nl)  # exclusive
    diff = np.zeros((nl + 1, r.ncells), np.int16)
    np.add.at(diff, (k_lo, r.cells), 1)
    np.add.at(diff, (k_hi, r.cells), -1)
    occ = (np.cumsum(diff[:nl], axis=0) > 0).reshape(nl, r.ny, r.nx)
    prev = np.concatenate([np.ones((1, r.ny, r.nx), bool), occ[:-1]])
    return Layers(step, occ, prev)


# --------------------------------------------------------------------------- bridges


@dataclass
class Bridges:
    ok: np.ndarray  # (L, ny, nx) cells of an anchored unsupported run no longer than the limit
    soft: np.ndarray  # same for runs up to ``soft_mm`` (reported as a bridge warning, not support)
    bad_runs: list[tuple[int, int, int, int, int]]  # (axis, layer, line, start, end) too long
    spans_mm: np.ndarray  # length of each bad run


def find_bridges(
    lay: Layers, cell: float, max_bridge_mm: float, soft_mm: float | None = None
) -> Bridges:
    """Unsupported runs (material over air) anchored on supported material at both ends.

    A run is a maximal row (axis 0, along X) or column (axis 1, along Y) of cells that hold
    material in a layer but not in the layer below. It is a bridge when both end neighbours hold
    material in this layer AND the layer below. Its length is ``cells * cell`` (good to one cell).
    """
    unsup = lay.occ & ~lay.prev
    sup = lay.occ & lay.prev
    ok = np.zeros(lay.occ.shape, bool)
    soft = np.zeros(lay.occ.shape, bool)
    soft_cells = (soft_mm if soft_mm is not None else max_bridge_mm) / cell
    bad: list[tuple[int, int, int, int, int]] = []
    spans: list[float] = []
    limit_cells = max_bridge_mm / cell
    for axis in (0, 1):
        u = unsup if axis == 0 else unsup.transpose(0, 2, 1)
        s = sup if axis == 0 else sup.transpose(0, 2, 1)
        nl, rows, cols = u.shape
        uf = u.reshape(nl * rows, cols)
        sf = s.reshape(nl * rows, cols)
        if not uf.any():
            continue
        d = np.diff(np.pad(uf.astype(np.int8), ((0, 0), (1, 1))), axis=1)
        r_s, c_s = np.nonzero(d == 1)
        r_e, c_e = np.nonzero(d == -1)  # same order: one start per end in each row
        length = c_e - c_s
        anchored = (c_s > 0) & (c_e < cols)
        a = np.flatnonzero(anchored)
        left = sf[r_s[a], c_s[a] - 1]
        right = sf[r_e[a], c_e[a]]
        a = a[left & right]
        if len(a) == 0:
            continue
        good = length[a] <= limit_cells
        for sel, target in ((good, ok), (length[a] <= soft_cells, soft)):
            okmask = np.zeros((nl * rows, cols + 1), np.int16)
            ga = a[sel]
            np.add.at(okmask, (r_s[ga], c_s[ga]), 1)
            np.add.at(okmask, (r_s[ga], c_e[ga]), -1)
            m = (np.cumsum(okmask, axis=1)[:, :cols] > 0).reshape(nl, rows, cols)
            target |= m if axis == 0 else m.transpose(0, 2, 1)
        for i in a[~good]:
            layer, line = divmod(int(r_s[i]), rows)
            bad.append((axis, layer, line, int(c_s[i]), int(c_e[i])))
            spans.append(float(length[i]) * cell)
    return Bridges(ok, soft, bad, np.asarray(spans))


def enclosed_voids(lay: Layers, cell: float, max_width_mm: float) -> np.ndarray:
    """Empty cells that lie in a gap no wider than ``max_width_mm`` with material at both ends.

    Checked along X and along Y in every layer: the cross-section of a small hole or slot. A
    ceiling over such a void is closed by bridging (or by the arch of a round hole), so it does
    not need support the way a one-sided ledge does.
    """
    empty = ~lay.occ
    limit = max_width_mm / cell
    out = np.zeros(lay.occ.shape, bool)
    for axis in (0, 1):
        e = empty if axis == 0 else empty.transpose(0, 2, 1)
        nl, rows, cols = e.shape
        ef = e.reshape(nl * rows, cols)
        if not ef.any():
            continue
        d = np.diff(np.pad(ef.astype(np.int8), ((0, 0), (1, 1))), axis=1)
        r_s, c_s = np.nonzero(d == 1)
        _, c_e = np.nonzero(d == -1)
        good = (c_s > 0) & (c_e < cols) & ((c_e - c_s) <= limit)
        if not good.any():
            continue
        acc = np.zeros((nl * rows, cols + 1), np.int16)
        np.add.at(acc, (r_s[good], c_s[good]), 1)
        np.add.at(acc, (r_s[good], c_e[good]), -1)
        m = (np.cumsum(acc, axis=1)[:, :cols] > 0).reshape(nl, rows, cols)
        out |= m if axis == 0 else m.transpose(0, 2, 1)
    return out


# --------------------------------------------------------------------------- islands


def find_islands(lay: Layers, cell: float, min_area_mm2: float, skip_layers: int = 3):
    """Connected cross-section pieces that overlap nothing in the layer below.

    Returns a list of (layer, y0, y1, x0, x1, area_mm2) in cell indices, largest first. The first
    ``skip_layers`` layers are ignored (a curved bed contact is resolved by the bed itself).
    """
    structure = np.zeros((3, 3, 3), bool)
    structure[1] = True  # connect within a layer only (8-neighbourhood)
    lab, n = ndimage.label(lay.occ, structure=structure)
    if n == 0:
        return []
    touches = np.zeros(n + 1, bool)
    both = lay.occ[1:] & lay.occ[:-1]
    touches[lab[1:][both]] = True
    touches[lab[0][lay.occ[0]]] = True  # on the bed
    cand = np.flatnonzero(~touches[1:]) + 1
    if len(cand) == 0:
        return []
    objs = ndimage.find_objects(lab)
    out = []
    for c in cand:
        sl = objs[c - 1]
        k = sl[0].start
        if k < skip_layers:
            continue
        area = float((lab[k][sl[1], sl[2]] == c).sum()) * cell * cell
        if area >= min_area_mm2:
            out.append((k, sl[1].start, sl[1].stop, sl[2].start, sl[2].stop, area))
    out.sort(key=lambda t: -t[5])
    return out
