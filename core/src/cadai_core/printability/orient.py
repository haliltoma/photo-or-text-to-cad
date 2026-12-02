"""Orientation candidates, per-orientation measurements and the explainable ranking.

Candidates (at most ``MAX_CANDIDATES``): the model as it is, the six axis directions, and the
largest flat faces of the convex hull (nearby normals merged). A candidate is "this direction
faces the bed". For each one we measure (see README for accuracy):

* fit: bounding box of the rotated part against the bed (yaw tried in 5 deg steps if needed);
* overhang area: faces tilted more than ``calibration.max_overhang_deg`` from vertical that do
  not rest on the bed and are not short bridges (exact per-face normals);
* support volume: column model. For every material interval the column between its underside
  (when that underside is an overhanging face) and whatever lies below it (bed or the top of the
  interval beneath) is counted, per XY cell. It over-counts support that would hug the part and
  ignores tree-support savings; use it to compare orientations, not to predict filament;
* bed contact: area of faces lying on the bed; height (print-time proxy);
* stability: centre of mass against the convex hull of the bed contact, height / narrowest base.

Score = weighted sum of normalised terms (``thresholds.WEIGHTS``); lower is better.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage
from scipy.spatial import ConvexHull
from shapely.geometry import MultiPoint, Point

from cadai_core.backends.api import PrinterLimits
from cadai_core.brief import PrintIntent
from cadai_core.printability import raster as rs
from cadai_core.printability._geom import (
    Model,
    Pose,
    make_pose,
    rotation_from_rpy,
    rotation_taking,
    rpy_from_rotation,
    yaw_matrix,
)
from cadai_core.printability.thresholds import (
    MAX_CANDIDATES,
    MAX_REPORTED,
    THRESHOLDS,
    WEIGHTS,
)
from cadai_core.printing import Calibration, Orientation
from cadai_core.verify.messages import num

COARSE_N = 64
FINE_N = 192
FINE_MIN_CELL = 0.2
MIN_SUPPORT_GAP_MM = 0.1


# --------------------------------------------------------------------------- intent


@dataclass(frozen=True)
class LoadAxes:
    """Model-frame directions the user's load text mentions (empty: nothing could be read)."""

    axes: tuple[np.ndarray, ...] = ()
    text: str | None = None

    @property
    def parsed(self) -> bool:
        return bool(self.axes)


_AXIS_RE = re.compile(r"(?<![a-zçğıöşü0-9])[+\-−]?([xyz])(?![a-zçğıöşü0-9])", re.IGNORECASE)
_VERTICAL = ("dikey", "düşey", "vertical")
_HORIZONTAL = ("yatay", "horizontal")


def parse_load(load: str | None) -> LoadAxes:
    """Read the axes a free-text load description names (X/Y/Z, dikey = Z, yatay = X and Y)."""
    if not load:
        return LoadAxes()
    t = load.lower()
    found: dict[str, np.ndarray] = {}
    for m in _AXIS_RE.finditer(t):
        a = m.group(1).lower()
        found["xyz".index(a)] = np.eye(3)["xyz".index(a)]  # type: ignore[index]
    if any(w in t for w in _VERTICAL):
        found[2] = np.array([0.0, 0.0, 1.0])  # type: ignore[index]
    if any(w in t for w in _HORIZONTAL) and not found:
        found[0], found[1] = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])  # type: ignore[index]
    return LoadAxes(tuple(found[k] for k in sorted(found)), load)  # type: ignore[index]


# --------------------------------------------------------------------------- analysis


@dataclass(eq=False)
class PoseAnalysis:
    pose: Pose
    rpy: tuple[float, float, float]
    label: str
    size: np.ndarray
    overflow: np.ndarray  # mm beyond the bed per axis (0 when it fits)
    cell: float
    step: float
    raster: rs.Raster
    layers: rs.Layers
    bridges: rs.Bridges
    over_face: np.ndarray  # bool per face: overhang that needs support (bridges excluded)
    overhang_area: float
    support_volume: float
    bed_contact: float
    contact_poly: object | None
    com_inside: bool
    base_min_dim: float
    stair_area: float
    load_penalty: float
    terms: dict[str, float] = field(default_factory=dict)
    score: float = 0.0

    @property
    def fits(self) -> bool:
        return not bool(np.any(self.overflow > 1e-9))

    @property
    def height(self) -> float:
        return float(self.size[2])

    @property
    def slenderness(self) -> float:
        return min(99.0, self.height / self.base_min_dim) if self.base_min_dim > 1e-9 else 99.0


def _hull_xy(v: np.ndarray) -> np.ndarray:
    p = v[:, :2]
    try:
        return p[ConvexHull(p).vertices]
    except Exception:  # noqa: BLE001 - degenerate footprint: use the points as they are
        return p


def _rect_angle_deg(h: np.ndarray) -> float:
    """Rotation about Z (degrees) that minimises the footprint's bounding rectangle."""
    if len(h) < 3:
        return 0.0
    e = np.diff(np.r_[h, h[:1]], axis=0)
    ang = np.arctan2(e[:, 1], e[:, 0])
    best, best_a = np.inf, 0.0
    for a in ang:
        c, s = np.cos(-a), np.sin(-a)
        q = h @ np.array([[c, -s], [s, c]]).T
        area = float(np.ptp(q[:, 0]) * np.ptp(q[:, 1]))
        if area < best - 1e-9:
            best, best_a = area, float(np.degrees(-a))
    return best_a


def _overflow(dims: np.ndarray, bed: np.ndarray) -> np.ndarray:
    return np.maximum(dims - bed, 0.0)


def _fit_yaw(model: Model, rot: np.ndarray, bed: np.ndarray, modelled: bool) -> float:
    v = model.vertices @ rot.T
    h = _hull_xy(v)
    zdim = float(np.ptp(v[:, 2]))
    rect = _rect_angle_deg(h)
    order = [0.0, 90.0, rect, rect + 90.0] if modelled else [rect, rect + 90.0, 0.0, 90.0]
    order += [float(a) for a in range(5, 180, 5)]
    best, best_over = order[0], np.inf
    for yaw in order:
        c, s = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
        q = h @ np.array([[c, -s], [s, c]]).T
        dims = np.array([np.ptp(q[:, 0]), np.ptp(q[:, 1]), zdim])
        over = float((_overflow(dims, bed) / bed).sum())
        if over <= 1e-12:
            return yaw
        if over < best_over - 1e-12:
            best, best_over = yaw, over
    return best


def analyse_pose(
    model: Model,
    rot: np.ndarray,
    label: str,
    limits: PrinterLimits,
    cal: Calibration,
    load: LoadAxes,
    *,
    fine: bool,
) -> PoseAnalysis:
    pose = make_pose(model, rot)
    size = pose.size
    bed = np.asarray(limits.build_volume_mm, float)
    over = _overflow(size, bed)
    ex, ey, h = float(size[0]), float(size[1]), float(size[2])
    longest = max(ex, ey, 1e-6)
    if fine:
        cell = max(longest / FINE_N, FINE_MIN_CELL)
        r = rs.rasterize(pose, cell)
        step = rs.layer_step_for(h, limits.layer_height_mm, r.ncells, 1200, 40_000_000)
    else:
        cell = longest / COARSE_N
        r = rs.rasterize(pose, cell)
        step = rs.layer_step_for(h, limits.layer_height_mm, r.ncells, 96, 6_000_000)
    lay = rs.occupancy(r, h, step)
    soft_mm = cal.max_bridge_mm * THRESHOLDS["bridge_support_factor"].value
    br = rs.find_bridges(lay, cell, cal.max_bridge_mm, soft_mm)
    voids = rs.enclosed_voids(lay, cell, cal.max_bridge_mm)
    nz = pose.normals[:, 2]
    alpha = np.degrees(np.arcsin(np.clip(-nz, 0.0, 1.0)))
    steep = (alpha > cal.max_overhang_deg + 1e-6) & (nz < 0)
    cand = steep & ~pose.bed_faces & (model.areas > 0)
    flat = cand & (alpha >= THRESHOLDS["flat_overhang_deg"].value)
    band = THRESHOLDS["overhang_bed_band_layers"].value * limits.layer_height_mm
    cand &= pose.tri[:, :, 2].max(axis=1) > band  # a rounded bed edge is no overhang
    if cand.any() and (br.soft.any() or voids.any()):
        # short bridges (flat roofs anchored on both sides) and ceilings over small voids
        # (hole arches, slots) are closed by the slicer without support
        okd = ndimage.binary_dilation(br.soft, structure=np.ones((1, 3, 3), bool))
        vod = ndimage.binary_dilation(voids, structure=np.ones((1, 3, 3), bool))
        idx = np.flatnonzero(cand)
        c = pose.centroids[idx]
        ix = np.clip(
            ((c[:, 0] - r.x0) / cell - 0.5 - rs.JITTER[0]).round().astype(int), 0, r.nx - 1
        )
        iy = np.clip(
            ((c[:, 1] - r.y0) / cell - 0.5 - rs.JITTER[1]).round().astype(int), 0, r.ny - 1
        )
        k = np.ceil(c[:, 2] / step - 0.5).astype(int)
        hit = np.zeros(len(c), bool)
        for dk in (0, 1):
            kk = np.clip(k + dk, 0, lay.n - 1)
            hit |= okd[kk, iy, ix] & flat[idx]
        hit |= vod[np.clip(k - 1, 0, lay.n - 1), iy, ix]
        cand[idx[hit]] = False
    overhang_area = float(model.areas[cand].sum())
    # support column volume
    support = 0.0
    if len(r.cells):
        same = np.r_[False, r.cells[1:] == r.cells[:-1]]
        prev_top = np.where(same, np.r_[0.0, r.z_out[:-1]], 0.0)
        gap = r.z_in - prev_top
        k_in = np.clip(np.ceil(r.z_in / step - 0.5).astype(int), 0, lay.n - 1)
        iy, ix = np.divmod(r.cells, r.nx)
        k_below = np.clip(k_in - 1, 0, lay.n - 1)
        needs = steep[r.face_in] & ~pose.bed_faces[r.face_in] & ~br.soft[k_in, iy, ix]
        needs &= ~voids[k_below, iy, ix]
        needs &= gap > max(MIN_SUPPORT_GAP_MM, 0.5 * limits.layer_height_mm)
        support = float((gap[needs] * cell * cell).sum())
    # bed contact and stability
    bf = pose.bed_faces
    contact = float(model.areas[bf].sum())
    poly = None
    com_inside = False
    base_min = 0.0
    if bf.any():
        pts = pose.tri[bf][:, :, :2].reshape(-1, 2)
        hull = MultiPoint([tuple(p) for p in pts]).convex_hull
        if hull.geom_type == "Polygon" and hull.area > 1e-9:
            poly = hull
            com_inside = bool(hull.contains(Point(pose.com[0], pose.com[1])))
            rect = hull.minimum_rotated_rectangle
            xs = np.asarray(rect.exterior.coords)
            sides = np.linalg.norm(np.diff(xs, axis=0), axis=1)[:2]
            base_min = float(sides.min())
    anz = np.abs(nz)
    stair = float(model.areas[(anz > 0.05) & (anz < 0.98)].sum())
    pen = 0.0
    if load.parsed:
        pen = float(np.mean([abs(float((rot @ a)[2])) for a in load.axes]))
    return PoseAnalysis(
        pose, rpy_from_rotation(rot), label, size, over, cell, step, r, lay, br, cand,
        overhang_area, support, contact, poly, com_inside, base_min, stair, pen,
    )  # fmt: skip


# --------------------------------------------------------------------------- candidates


@dataclass(frozen=True)
class Candidate:
    rot: np.ndarray
    label: str
    modelled: bool = False


_AXES = {
    "+X": (1, 0, 0), "−X": (-1, 0, 0), "+Y": (0, 1, 0),
    "−Y": (0, -1, 0), "+Z": (0, 0, 1),
}  # fmt: skip


def make_candidates(model: Model, bed: np.ndarray, limit: int = MAX_CANDIDATES) -> list[Candidate]:
    """Directions that face the bed, deduplicated (3 deg), the model as it is first."""
    dirs: list[tuple[np.ndarray, str]] = [(np.array([0.0, 0.0, -1.0]), "modellendiği gibi")]
    for name, d in _AXES.items():
        dirs.append((np.asarray(d, float), f"{name} yüzü tablada"))
    hull = model.hull
    hn, ha = np.asarray(hull.face_normals), np.asarray(hull.area_faces)
    # bucket the hull normals (about 5 degrees wide), then merge the biggest buckets by angle
    key = np.round(hn * 12).astype(int)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    area = np.bincount(inv, weights=ha)
    mean = np.stack([np.bincount(inv, weights=hn[:, d] * ha) for d in range(3)], axis=1)
    mean /= np.maximum(np.linalg.norm(mean, axis=1, keepdims=True), 1e-12)
    groups: list[list] = []  # [normal, area]
    for i in np.argsort(-area)[:60]:
        for g in groups:
            if float(g[0] @ mean[i]) > np.cos(np.radians(4.0)):
                g[1] += area[i]
                break
        else:
            groups.append([mean[i].copy(), float(area[i])])
    groups.sort(key=lambda g: -g[1])
    for n, a in groups:
        dirs.append((n, f"düz yüz tablada ({num(a, 0)} mm²)"))
    out: list[Candidate] = []
    kept: list[np.ndarray] = []
    for d, label in dirs:
        d = d / np.linalg.norm(d)
        if any(float(d @ k) > np.cos(np.radians(3.0)) for k in kept):
            continue
        kept.append(d)
        modelled = not out
        base = np.eye(3) if modelled else rotation_taking(d, [0, 0, -1])
        yaw = _fit_yaw(model, base, bed, modelled)
        rot = yaw_matrix(yaw) @ base
        lab = label
        if modelled and abs(yaw) > 1e-9:
            lab = f"modellendiği gibi (Z çevresinde {num(yaw, 0)}° döndürülmüş)"
        out.append(Candidate(rot, lab, modelled))
        if len(out) >= limit:
            break
    return out


# --------------------------------------------------------------------------- scoring


def score_terms(a: PoseAnalysis, model: Model, hmax: float, appearance: bool) -> dict[str, float]:
    mean_section = model.volume / max(a.height, 1e-9)
    t = {
        "support": min(1.0, a.support_volume / max(model.volume, 1e-9)),
        "overhang": a.overhang_area / max(model.surface_area, 1e-9),
        "base": 1.0 - min(1.0, a.bed_contact / max(0.5 * mean_section, 1e-9)),
        "height": a.height / max(hmax, 1e-9),
        "stability": min(1.0, a.slenderness / 10.0),
        "tip_over": 0.0 if a.com_inside else 1.0,
        "no_fit": 0.0 if a.fits else 1.0 + float((a.overflow / 100.0).sum()),
        "load": a.load_penalty,
    }
    if appearance:
        t["appearance_marks"] = a.overhang_area / max(model.surface_area, 1e-9)
        t["appearance_stairs"] = a.stair_area / max(model.surface_area, 1e-9)
    return t


def apply_scores(analyses: list[PoseAnalysis], model: Model, intent: PrintIntent | None) -> None:
    hmax = max(a.height for a in analyses)
    appearance = bool(intent and intent.appearance_matters)
    for a in analyses:
        a.terms = score_terms(a, model, hmax, appearance)
        a.score = round(sum(WEIGHTS[k] * v for k, v in a.terms.items()), 9)


_TERM_PHRASE = {
    "support": "destek",
    "overhang": "sarkan alan",
    "base": "küçük taban teması",
    "height": "yükseklik",
    "stability": "dar ve uzun duruş",
    "tip_over": "devrilme riski",
    "no_fit": "tablaya sığmama",
    "load": "katmanların yüke dik gelmesi",
    "appearance_marks": "görünür destek izi",
    "appearance_stairs": "basamaklanma",
}


def _metric_text(key: str, a: PoseAnalysis, best: PoseAnalysis) -> str:
    if key == "support":
        return f"destek hacmi {num(a.support_volume / 1000, 1)} cm³ (en iyide {num(best.support_volume / 1000, 1)})"
    if key == "height":
        return f"yükseklik {num(a.height, 1)} mm (en iyide {num(best.height, 1)})"
    if key == "overhang":
        return f"sarkan alan {num(a.overhang_area, 0)} mm² (en iyide {num(best.overhang_area, 0)})"
    if key == "base":
        return f"taban teması {num(a.bed_contact, 0)} mm² (en iyide {num(best.bed_contact, 0)})"
    return _TERM_PHRASE[key]


def reason_for(a: PoseAnalysis, best: PoseAnalysis, load: LoadAxes) -> str:
    if not a.fits:
        axes = ", ".join(
            f"{'XYZ'[i]} ekseninde {num(float(a.overflow[i]), 1)} mm"
            for i in range(3)
            if a.overflow[i] > 1e-9
        )
        return f"Tablaya sığmıyor: {axes} taşıyor."
    if a is best:
        parts = [
            "destek gerekmiyor"
            if a.support_volume < 1.0
            else f"tahmini destek {num(a.support_volume / 1000, 1)} cm³",
            f"taban teması {num(a.bed_contact, 0)} mm²",
            f"yükseklik {num(a.height, 1)} mm",
        ]
        if not a.com_inside:
            parts.append("ağırlık merkezi tabanın dışında")
        if load.parsed and a.load_penalty < 0.2:
            parts.append("katmanlar yüke paralel")
        return "En düşük puan: " + "; ".join(parts) + "."
    diffs = sorted(
        ((WEIGHTS[k] * (a.terms[k] - best.terms[k]), k) for k in a.terms),
        reverse=True,
    )
    diffs = [(d, k) for d, k in diffs if d > 1e-6][:2]
    if not diffs:
        return "Puanı en iyi yönle aynı; modellendiği yön önceliklidir."
    texts = ", ".join(_metric_text(k, a, best) for _, k in diffs)
    return f"En iyi yönden {num(a.score - best.score, 2)} puan geride: {texts}."


def to_orientation(a: PoseAnalysis, reason: str) -> Orientation:
    return Orientation(
        rpy_deg=a.rpy,
        label=a.label,
        support_volume_mm3=round(a.support_volume, 1),
        overhang_area_mm2=round(a.overhang_area, 1),
        bed_contact_mm2=round(a.bed_contact, 1),
        height_mm=round(max(a.height, 1e-3), 3),
        fits=a.fits,
        score=round(a.score, 4),
        reason=reason,
    )


def rank(analyses: list[PoseAnalysis]) -> list[PoseAnalysis]:
    """Best first; ties keep generation order (the model as it is comes first)."""
    order = sorted(range(len(analyses)), key=lambda i: (analyses[i].score, i))
    return [analyses[i] for i in order]


def _signature(a: PoseAnalysis) -> tuple:
    return (
        round(a.score, 6),
        round(a.support_volume),
        round(a.overhang_area),
        round(a.bed_contact),
        round(a.height, 2),
    )


def pick_reported(
    ranked: list[PoseAnalysis], chosen: PoseAnalysis, modelled: PoseAnalysis | None
) -> list[PoseAnalysis]:
    """Best first, at most MAX_REPORTED; the chosen and the as-modelled ones are always in.

    Candidates that measure exactly like one already picked (mirror images) are skipped.
    """
    must = [chosen] + ([modelled] if modelled is not None and modelled is not chosen else [])
    picked = list(must)
    seen = {_signature(a) for a in must}
    for a in ranked:
        if len(picked) >= MAX_REPORTED:
            break
        if all(a is not m for m in must) and _signature(a) not in seen:
            picked.append(a)
            seen.add(_signature(a))
    return sorted(picked, key=lambda a: (a.score, ranked.index(a)))


def evaluate_rpy(
    model: Model,
    rpy_deg,
    label: str,
    limits: PrinterLimits,
    cal: Calibration,
    load: LoadAxes,
    *,
    fine: bool,
) -> PoseAnalysis:
    return analyse_pose(model, rotation_from_rpy(rpy_deg), label, limits, cal, load, fine=fine)
