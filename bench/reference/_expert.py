"""Helpers for the expert tier (parts 19-30).

Every expert reference script NN-slug.py defines

    PART_ID, LEVEL = "...", "expert"
    build(shift=0.0, drop=False, **over) -> build123d shape   (shift/drop: generic test mutations;
                                                               **over: parameter overrides for variants)
    SOLID, VOID   : lists of (xyz, label) or (xyz, label, min_surface_distance)
    SECTIONS      : [{label, origin, normal, u?, window?, perimeter: bool, tol_area, tol_perimeter?}]
    RAYS          : [{label, origin, dir, tol, first_hit: bool?}]    expected profile comes from the B-rep
    SURF          : [(xyz, label, tol)]                              points that lie exactly on the surface
    COM_TOL       : tolerance (mm) for the centre of mass, or None
    GENUS         : declared total genus (cross-checked against the mesh)
    COMPONENTS    : number of separate solids (default 1)
    VARIANTS      : {name: build-kwargs}  deliberately broken models (>= 3)
    SUBTLE        : names in VARIANTS that the frozen v1 referee must NOT catch (>= 1)
    ANALYTIC      : closed-form volume or None

Expected sections / ray profiles / centre of mass are taken from the exact B-rep (boolean with a
planar face or a line) and cross-checked against a very fine and a normal mesh, so they do not
inherit tessellation error and they are not produced by the code that later judges them.
"""
from __future__ import annotations

import json
import math
import re
import sys

import numpy as np
import trimesh
from build123d import *  # noqa: F401,F403
from build123d import export_stl

from _common import (BBOX_TOL_MM, BENCH, BUILD_DIR, EXPECTED_DIR, MIN_SURFACE_DIST, VOLUME_TOL_REL,  # noqa: F401
                     CCM, MMM, box, cyl, hole_pts, merge, prism, validate)

FINE = {"tolerance": 0.002, "angular_tolerance": 0.05}
ULTRA = {"tolerance": 0.002, "angular_tolerance": 0.02}


# ------------------------------------------------------------------ geometry helpers
def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def cyl_dir(p0, direction, r, length, back=0.0):
    """Cylinder along `direction` starting `back` mm behind p0 (so it can start outside the part)."""
    d = unit(direction)
    start = np.asarray(p0, float) - d * back
    return Plane(origin=tuple(start), z_dir=tuple(d)) * Cylinder(r, length, align=(Align.CENTER, Align.CENTER, Align.MIN))


def tilt_dir(theta_deg, phi_deg):
    """Unit vector tilted theta from -Z towards azimuth phi (from +X, counter-clockwise)."""
    t, p = math.radians(theta_deg), math.radians(phi_deg)
    return np.array([math.sin(t) * math.cos(p), math.sin(t) * math.sin(p), -math.cos(t)])


def cyl_x(r, x0, x1, y=0.0, z=0.0):
    return Pos(x0, y, z) * Rot(0, 90, 0) * Cylinder(r, x1 - x0, align=(Align.CENTER, Align.CENTER, Align.MIN))


def cyl_y(r, y0, y1, x=0.0, z=0.0):
    return Pos(x, y0, z) * Rot(-90, 0, 0) * Cylinder(r, y1 - y0, align=(Align.CENTER, Align.CENTER, Align.MIN))


def ring_rays(center, axis_dir, r, tol, label, back=12.0, first=False):
    """Eight 'caliper' rays parallel to a hole axis, in the four directions +-e1, +-e2 around it:
    four just inside the nominal radius (must pass through without touching anything) and four just
    outside (must hit material). Together they measure diameter, position and axis angle to about
    +-0.15 mm in every direction."""
    d = unit(axis_dir)
    ref = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = unit(np.cross(d, ref))
    e2 = np.cross(d, e1)
    out = []
    for kind, off in (("clear", r - 0.15), ("solid", r + 0.15)):
        for k, e in enumerate((e1, -e1, e2, -e2)):
            row = {"label": f"{label} {kind} {k}", "origin": list(np.asarray(center, float) + e * off - d * back),
                   "dir": list(d), "tol": tol}
            if first and kind == "solid":
                row["first_hit"] = True  # also pins where the entry face is along the axis
            out.append(row)
    return out


def entry_ellipse_pts(entry, axis_dir, normal, r):
    """Four points of the ellipse where a cylinder (radius r, axis through `entry`) meets the plane
    through `entry` with the given normal: they lie exactly on the part's surface."""
    d, n = unit(axis_dir), unit(normal)
    m = unit(d - n * float(np.dot(d, n)))
    a = r / abs(float(np.dot(d, n)))
    e2 = unit(np.cross(n, d))
    E = np.asarray(entry, float)
    return [E + a * m, E - a * m, E + r * e2, E - r * e2]


def circle_pts(center, axis_dir, r, depths, label):
    """Void points inside a (possibly tilted) hole at several depths + solid points r+0.6 outside."""
    c = np.asarray(center, float)
    d = unit(axis_dir)
    ref = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = unit(np.cross(d, ref))
    e2 = np.cross(d, e1)
    solid, void = [], []
    for s in depths:
        a = c + d * s
        void.append((tuple(a), f"{label} axis@{s}"))
        for k, e in enumerate((e1, -e1, e2, -e2)):
            void.append((tuple(a + e * (r - 0.6)), f"{label} inner {k}@{s}"))
            solid.append((tuple(a + e * (r + 0.6)), f"{label} rim {k}@{s}"))
    return solid, void


# ------------------------------------------------------------------ B-rep measurements
def _plane(entry):
    n, u, v = validate.plane_basis(entry["normal"], entry.get("u"))
    o = np.asarray(entry["origin"], float)
    return n, u, v, o


def brep_section(part, entry):
    """Exact area (and perimeter if requested) of the planar cut, optionally clipped to a window."""
    n, u, v, o = _plane(entry)
    win = entry.get("window")
    if win:
        c = o + u * (win[0] + win[2]) / 2 + v * (win[1] + win[3]) / 2
        w, h = win[2] - win[0], win[3] - win[1]
    else:
        c, w, h = o, 2000.0, 2000.0
    pl = Plane(origin=tuple(c), x_dir=tuple(u), z_dir=tuple(n))
    cut = part & Face.make_rect(w, h, pl)
    faces = cut.faces()
    area = float(sum(f.area for f in faces))
    perim = 0.0
    for f in faces:
        for e in f.edges():
            if win and _on_window_boundary(e, o, u, v, win):
                continue
            perim += float(e.length)
    return area, perim


def _on_window_boundary(edge, o, u, v, win, eps=1e-6):
    pts = [edge.position_at(t) for t in (0.0, 0.5, 1.0)]
    uv = [((np.array(tuple(p)) - o) @ u, (np.array(tuple(p)) - o) @ v) for p in pts]
    for axis, bounds in ((0, (win[0], win[2])), (1, (win[1], win[3]))):
        for b in bounds:
            if all(abs(q[axis] - b) < eps for q in uv):
                return True
    return False


def brep_profile(part, entry, length=400.0):
    """Alternating solid/gap lengths along the ray plus the distance of the first hit."""
    d = unit(entry["dir"])
    o = np.asarray(entry["origin"], float)
    line = Edge.make_line(tuple(o), tuple(o + d * length))
    hits = part & line
    spans = []
    for e in hits.edges():
        a = float((np.array(tuple(e.start_point())) - o) @ d)
        b = float((np.array(tuple(e.end_point())) - o) @ d)
        spans.append((min(a, b), max(a, b)))
    spans.sort()
    merged = []
    for a, b in spans:  # glue touching pieces (solid split at a seam)
        if merged and a - merged[-1][1] < 1e-5:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if not merged:
        return [], None
    bounds = [x for ab in merged for x in ab]
    return [bounds[i + 1] - bounds[i] for i in range(len(bounds) - 1)], bounds[0]


# ------------------------------------------------------------------ expected-file generation
def _kw(mod, name, default):
    """Per-part tessellation override: TESS = {"fine": (linear, angular), "ultra": ...} (long thin parts)."""
    t = getattr(mod, "TESS", {}).get(name)
    return default if t is None else {"tolerance": t[0], "angular_tolerance": t[1]}


def brep_volume(part) -> float:
    """B-rep volume by adaptive integration. build123d's plain `.volume` uses a fixed quadrature that is
    off by ~0.5 % on faces trimmed by many sphere/cylinder intersections (part 28); the adaptive
    integral agrees with a very fine mesh to 0.01 %."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(part.wrapped, props, 1e-7, False, False)
    return float(props.Mass())


def _load(path):
    return trimesh.load(str(path), file_type="stl", force="mesh")


def compute_expected(mod, crosscheck=True):
    """Build the expected dict from the reference model. With crosscheck=False only the cheap
    B-rep quantities are recomputed (used by the in-sync test)."""
    part = mod.build()
    assert part.is_valid, "reference solid invalid"
    n_comp = getattr(mod, "COMPONENTS", 1)
    assert len(part.solids()) == n_comp, f"expected {n_comp} solids, got {len(part.solids())}"
    brep_vol = brep_volume(part)
    bb = part.bounding_box()
    bmin = [bb.min.X, bb.min.Y, bb.min.Z]
    bmax = [bb.max.X, bb.max.Y, bb.max.Z]

    stl = BUILD_DIR / f"{mod.PART_ID}.stl"
    mesh = None
    if crosscheck:
        stl.parent.mkdir(parents=True, exist_ok=True)
        export_stl(part, str(stl), **_kw(mod, "fine", FINE))
        mesh = _load(stl)
        assert mesh.is_watertight, "reference STL not watertight"
        assert abs(mesh.volume - brep_vol) / brep_vol < getattr(mod, "CROSS_REL", 0.002), (mesh.volume, brep_vol)
        assert np.allclose(mesh.bounds[0], bmin, atol=0.02) and np.allclose(mesh.bounds[1], bmax, atol=0.02)
        assert len(mesh.split(only_watertight=False)) == n_comp
        bmin = [round(x, 4) for x in mesh.bounds[0]]
        bmax = [round(x, 4) for x in mesh.bounds[1]]
    else:
        bmin, bmax = [round(x, 4) for x in bmin], [round(x, 4) for x in bmax]

    exp = {
        "part": mod.PART_ID, "units": "mm",
        "volume": {"value": round(brep_vol, 3), "tol_rel": getattr(mod, "VOL_TOL", VOLUME_TOL_REL)},
        "bbox": {"min": bmin, "max": bmax, "tol": BBOX_TOL_MM},
        "components": n_comp,
    }

    # --- classic point lists (margin from the surface checked against the fine mesh)
    def pts_entry(items):
        return [{"p": [round(float(x), 4) for x in it[0]], "label": it[1]} for it in items]

    exp["solid_points"] = pts_entry(mod.SOLID)
    exp["void_points"] = pts_entry(mod.VOID)
    if crosscheck:
        for kind, items, want in (("solid", mod.SOLID, True), ("void", mod.VOID, False)):
            pts = np.array([it[0] for it in items], float)
            inside = validate.points_inside(mesh, pts)
            _, dist, _ = trimesh.proximity.closest_point(mesh, pts)
            for it, ins, dd in zip(items, inside, dist):
                margin = it[2] if len(it) > 2 else MIN_SURFACE_DIST
                assert bool(ins) == want, f"{mod.PART_ID}: {kind} point {it[0]} ({it[1]}) on wrong side"
                assert dd >= margin - 1e-6, f"{mod.PART_ID}: {kind} point {it[0]} ({it[1]}) only {dd:.3f} mm from surface"

    # --- sections
    secs = []
    for s in getattr(mod, "SECTIONS", []):
        n, u, v, o = _plane(s)
        area, perim = brep_section(part, s)
        row = {"label": s["label"], "origin": [round(float(x), 4) for x in o],
               "normal": [round(float(x), 6) for x in n], "u": [round(float(x), 6) for x in u]}
        if s.get("window"):
            row["window"] = [round(float(x), 4) for x in s["window"]]
        row["area"] = round(area, 4)
        row["tol_area"] = s["tol_area"]
        if s.get("perimeter"):
            row["perimeter"] = round(perim, 4)
            row["tol_perimeter"] = s["tol_perimeter"]
        secs.append(row)
    if secs:
        exp["sections"] = secs

    # --- ray profiles
    rays = []
    for r in getattr(mod, "RAYS", []):
        prof, first = brep_profile(part, r)
        row = {"label": r["label"], "origin": [round(float(x), 4) for x in r["origin"]],
               "dir": [round(float(x), 6) for x in unit(r["dir"])], "profile": [round(x, 4) for x in prof],
               "tol": r["tol"]}
        if r.get("first_hit"):
            assert first is not None
            row["first_hit"] = round(first, 4)
        rays.append(row)
    if rays:
        exp["ray_thickness"] = rays

    # --- surface points
    surf = [{"p": [round(float(x), 4) for x in p], "label": lab, "tol": tol} for p, lab, tol in getattr(mod, "SURF", [])]
    if surf:
        exp["surface_points"] = surf

    # --- centre of mass
    if getattr(mod, "COM_TOL", None) is not None:
        c = part.center(CenterOf.MASS)
        exp["center_of_mass"] = {"value": [round(c.X, 4), round(c.Y, 4), round(c.Z, 4)], "tol": mod.COM_TOL}

    # --- topology (declared; mesh must agree)
    if getattr(mod, "GENUS", None) is not None:
        exp["topology"] = {"genus": int(mod.GENUS)}

    meta = {"level": mod.LEVEL, "brep_volume": round(brep_vol, 3)}
    analytic = getattr(mod, "ANALYTIC", None)
    meta["analytic_volume"] = None if analytic is None else round(analytic, 3)
    if analytic is not None:
        meta["analytic_vs_brep_rel"] = round((analytic - brep_vol) / brep_vol, 6)
    exp["meta"] = meta

    if crosscheck:
        meta["stl_volume"] = round(float(mesh.volume), 3)
        meta["stl_vs_brep_rel"] = round((mesh.volume - brep_vol) / brep_vol, 6)
        if analytic is not None:
            assert abs(analytic - brep_vol) / brep_vol < 0.005, f"{mod.PART_ID}: analytic {analytic} vs brep {brep_vol}"
        _crosscheck(mod, part, exp, mesh)
    return exp


def _crosscheck(mod, part, exp, mesh):
    """The exact B-rep numbers must agree with what the referee code measures on a very fine mesh."""
    ultra = BUILD_DIR / f"{mod.PART_ID}.ultra.stl"
    export_stl(part, str(ultra), **_kw(mod, "ultra", ULTRA))
    um = _load(ultra)
    for s in exp.get("sections", []):
        area, perim = validate.section_measure(um, s)
        rel = getattr(mod, "CROSS_REL", 0.002)
        assert abs(area - s["area"]) <= rel * max(abs(s["area"]), 1.0) + 0.01, (s["label"], area, s["area"])
        if "perimeter" in s:
            assert abs(perim - s["perimeter"]) <= rel * s["perimeter"] + 0.02, (s["label"], perim, s["perimeter"])
    for e, got in zip(exp.get("ray_thickness", []), validate.ray_profiles(um, exp.get("ray_thickness", []))):
        assert got is not None and len(got["profile"]) == len(e["profile"]), (e["label"], got, e["profile"])
        assert all(abs(a - b) < 0.02 for a, b in zip(got["profile"], e["profile"])), (e["label"], got, e["profile"])
        if "first_hit" in e:
            assert abs(got["first"] - e["first_hit"]) < 0.02, (e["label"], got["first"], e["first_hit"])
    if exp.get("surface_points"):
        pts = np.array([e["p"] for e in exp["surface_points"]])
        _, dist, _ = trimesh.proximity.closest_point(um, pts)
        for e, dd in zip(exp["surface_points"], dist):
            assert dd < 0.01 + 1e-6, f"{mod.PART_ID}: surface point {e['label']} is {dd:.4f} mm off the surface"
    if "center_of_mass" in exp:
        assert np.abs(um.center_mass - np.array(exp["center_of_mass"]["value"])).max() < 0.02
    if "topology" in exp:
        assert validate.genus_total(um) == exp["topology"]["genus"], (validate.genus_total(um), exp["topology"])
    # and the freshly written expectations must pass on the normal reference mesh
    res = validate.evaluate(exp, BUILD_DIR / f"{mod.PART_ID}.stl", verbose=True)
    assert res["pass"], res


def _compact(text: str) -> str:
    """Keep every list of plain numbers on one line."""
    def one(m):
        return "[" + ", ".join(x.strip() for x in m.group(1).split(",")) + "]"
    return re.sub(r"\[\s*((?:-?[\d.]+(?:e-?\d+)?\s*,\s*)*-?[\d.]+(?:e-?\d+)?)\s*\]", one, text)


def main(mod) -> None:
    exp = compute_expected(mod, crosscheck=True)
    EXPECTED_DIR.mkdir(exist_ok=True)
    (EXPECTED_DIR / f"{mod.PART_ID}.json").write_text(_compact(json.dumps(exp, indent=1)) + "\n")
    new = [k for k in validate.EXTRA_CHECKS if k in exp]
    print(f"{mod.PART_ID}: brep={exp['volume']['value']} solid={len(exp['solid_points'])} void={len(exp['void_points'])} "
          f"extra={new} sections={len(exp.get('sections', []))} rays={len(exp.get('ray_thickness', []))} "
          f"surf={len(exp.get('surface_points', []))}")
