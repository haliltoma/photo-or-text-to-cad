# /// script
# requires-python = ">=3.12"
# dependencies = ["trimesh==5.2.2", "numpy==2.5.5", "scipy==1.18.1", "rtree==1.4.1"]
# ///
"""Kernel-independent CAD benchmark referee.

Usage:  uv run bench/validate.py <part-id> <model.stl> [--verbose]

Prints ONE line of JSON. Default output only names the check categories; it never
says which point or which number failed (so the modeller cannot read the answer
key out of the referee). --verbose adds the details for the human referee.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
EXPECTED_DIR = HERE / "expected"
CHECKS = ("watertight", "volume", "bbox", "solid_points", "void_points")

# Three fixed, unrelated ray directions (as rotations) for point-in-mesh voting.
_ROTATIONS = [
    trimesh.transformations.rotation_matrix(a, ax)[:3, :3]
    for a, ax in ((0.0, [0, 0, 1]), (0.9, [1, 2, 3]), (2.2, [3, -1, 2]))
]


def load_expected(part_id: str, expected_dir: Path = EXPECTED_DIR) -> dict:
    exact = expected_dir / f"{part_id}.json"
    if exact.exists():
        return json.loads(exact.read_text())
    matches = sorted(expected_dir.glob(f"{part_id}-*.json"))
    if len(matches) != 1:
        raise FileNotFoundError(f"unknown part id: {part_id}")
    return json.loads(matches[0].read_text())


def points_inside(mesh: trimesh.Trimesh, pts: np.ndarray) -> np.ndarray:
    """Robust point-in-solid: majority vote over three ray directions."""
    pts = np.asarray(pts, dtype=float).reshape(-1, 3)
    votes = np.zeros(len(pts), dtype=int)
    for rot in _ROTATIONS:
        m = mesh.copy()
        t = np.eye(4)
        t[:3, :3] = rot
        m.apply_transform(t)
        votes += m.contains(pts @ rot.T).astype(int)
    return votes >= 2


# ------------------------------------------------------------------ sharp checks (optional)
# Each is active only if the expected file carries the matching key, so the original
# 18 parts keep exactly the five-category output they always had.
EXTRA_CHECKS = ("sections", "ray_thickness", "surface_points", "center_of_mass", "topology")
RAY_JITTER = 0.02  # mm; perpendicular offsets so one ray never rides exactly on a mesh edge


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


def plane_basis(normal, u=None):
    """Right-handed in-plane basis (u, v) with v = n x u."""
    n = _unit(normal)
    if u is None:
        ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        u = np.cross(ref, n)
    u = np.asarray(u, dtype=float)
    u = _unit(u - n * float(np.dot(u, n)))
    return n, u, np.cross(n, u)


def _winding(a: np.ndarray, b: np.ndarray, p: np.ndarray) -> int:
    up = (a[:, 1] <= p[1]) & (b[:, 1] > p[1])
    down = (a[:, 1] > p[1]) & (b[:, 1] <= p[1])
    left = (b[:, 0] - a[:, 0]) * (p[1] - a[:, 1]) - (p[0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    return int(np.sum(up & (left > 0)) - np.sum(down & (left < 0)))


def _clip_segments(a: np.ndarray, b: np.ndarray, win) -> tuple[np.ndarray, np.ndarray]:
    """Liang-Barsky clip of many 2-D segments to the box win = [umin, vmin, umax, vmax]."""
    d = b - a
    t0 = np.zeros(len(a))
    t1 = np.ones(len(a))
    ok = np.ones(len(a), bool)
    for p, q in ((-d[:, 0], a[:, 0] - win[0]), (d[:, 0], win[2] - a[:, 0]),
                 (-d[:, 1], a[:, 1] - win[1]), (d[:, 1], win[3] - a[:, 1])):
        par = np.abs(p) < 1e-15
        ok &= ~(par & (q < 0))
        with np.errstate(divide="ignore", invalid="ignore"):
            r = np.where(par, 0.0, q / np.where(par, 1.0, p))
        t0 = np.where(~par & (p < 0), np.maximum(t0, r), t0)
        t1 = np.where(~par & (p > 0), np.minimum(t1, r), t1)
    ok &= t1 > t0 + 1e-12
    return a[ok] + d[ok] * t0[ok, None], a[ok] + d[ok] * t1[ok, None]


def section_measure(mesh: trimesh.Trimesh, entry: dict) -> tuple[float, float]:
    """Area and perimeter of the planar cut, optionally restricted to a window.

    The cut segments are oriented as the boundary of the solid (from the outward face normals),
    so Green's theorem gives the area of the region *with holes* directly, and no loop chaining
    (fragile on meshes) is needed. A window clips segments and adds the window edge pieces that lie
    inside the solid (found by winding number).
    """
    n, u, v = plane_basis(entry["normal"], entry.get("u"))
    o = np.asarray(entry["origin"], dtype=float)
    segs, faces = trimesh.intersections.mesh_plane(mesh, n, o, return_faces=True)
    if len(segs) == 0:
        return 0.0, 0.0
    fn = mesh.face_normals[faces]
    out = fn - np.outer(fn @ n, n)
    keep = np.linalg.norm(out, axis=1) > 1e-9  # drop facets lying in the plane itself
    segs, out = segs[keep], out[keep]
    a3, b3 = segs[:, 0].copy(), segs[:, 1].copy()
    flip = np.einsum("ij,ij->i", b3 - a3, np.cross(n, out)) < 0
    a3[flip], b3[flip] = segs[flip, 1], segs[flip, 0]
    a = np.c_[(a3 - o) @ u, (a3 - o) @ v]
    b = np.c_[(b3 - o) @ u, (b3 - o) @ v]
    win = entry.get("window")
    if win is None:
        return 0.5 * float(np.sum(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])), float(np.linalg.norm(b - a, axis=1).sum())
    ca, cb = _clip_segments(a, b, win)
    area = 0.5 * float(np.sum(ca[:, 0] * cb[:, 1] - ca[:, 1] * cb[:, 0]))
    perim = float(np.linalg.norm(cb - ca, axis=1).sum())
    corners = [(win[0], win[1]), (win[2], win[1]), (win[2], win[3]), (win[0], win[3])]
    e = b - a
    for k in range(4):
        p0, p1 = np.array(corners[k], float), np.array(corners[(k + 1) % 4], float)
        dd = p1 - p0
        den = dd[0] * e[:, 1] - dd[1] * e[:, 0]
        good = np.abs(den) > 1e-15
        w = a - p0
        with np.errstate(divide="ignore", invalid="ignore"):
            s = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / den
            t = (w[:, 0] * dd[1] - w[:, 1] * dd[0]) / den
        hit = good & (t >= 0) & (t < 1) & (s > 0) & (s < 1)
        cuts = np.concatenate([[0.0, 1.0], np.sort(s[hit])])
        cuts = np.sort(cuts)
        for s0, s1 in zip(cuts[:-1], cuts[1:]):
            if s1 - s0 < 1e-12:
                continue
            q0, q1 = p0 + dd * s0, p0 + dd * s1
            if _winding(a, b, (q0 + q1) / 2) != 0:
                area += 0.5 * float(q0[0] * q1[1] - q0[1] * q1[0])
    return area, perim


def ray_profiles(mesh: trimesh.Trimesh, entries: list[dict]) -> list[dict | None]:
    """Alternating solid/gap lengths along each ray (origin must be outside the solid).

    Each result is {"profile": [solid, gap, solid, ...], "first": distance_to_first_hit} (None if the
    ray's crossings are inconsistent). An empty profile means the ray passes without touching the solid.

    Five parallel rays (centre + four RAY_JITTER offsets) are cast per entry; the majority hit
    count wins and the per-interval median is returned, so an edge hit cannot flip the result.
    """
    if not entries:
        return []
    origins, dirs, owner = [], [], []
    for i, e in enumerate(entries):
        d = _unit(e["dir"])
        ref = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        e1 = _unit(np.cross(d, ref))
        e2 = np.cross(d, e1)
        for off in (0 * e1, e1, -e1, e2, -e2):
            origins.append(np.asarray(e["origin"], float) + RAY_JITTER * off)
            dirs.append(d)
            owner.append(i)
    origins, dirs, owner = np.array(origins), np.array(dirs), np.array(owner)
    locs, ray_idx, _ = mesh.ray.intersects_location(origins, dirs, multiple_hits=True)
    out: list[dict | None] = []
    for i in range(len(entries)):
        cands = []
        for r in np.flatnonzero(owner == i):
            sel = ray_idx == r
            dist = np.sort((locs[sel] - origins[r]) @ dirs[r]) if sel.any() else np.array([])
            if len(dist):
                dist = dist[np.r_[True, np.diff(dist) > 1e-4]]  # shared-edge double hits
            cands.append(dist)
        counts = [len(c) for c in cands]
        best = max(set(counts), key=lambda c: (counts.count(c), -c))
        if best % 2 == 1:
            out.append(None)  # open / inconsistent: never an even number of crossings
            continue
        same = np.array([c for c in cands if len(c) == best])
        med = np.median(same, axis=0) if best else np.array([])
        out.append({"profile": [float(x) for x in np.diff(med)] if best else [],
                    "first": float(med[0]) if best else None})
    return out


def genus_total(mesh: trimesh.Trimesh) -> int | None:
    """Sum of genus over the connected components (a through-hole adds 1, a blind hole 0)."""
    total = 0.0
    for comp in mesh.split(only_watertight=False):
        total += (2 - comp.euler_number) / 2
    return int(round(total)) if abs(total - round(total)) < 1e-9 else None


def run_extra_checks(mesh: trimesh.Trimesh, expected: dict, result: dict, details: dict) -> None:
    def mark(key: str, ok: bool) -> None:
        result["checks"][key] = "pass" if ok else "fail"

    if "sections" in expected:
        rows, ok = [], True
        for e in expected["sections"]:
            area, perim = section_measure(mesh, e)
            good = abs(area - e["area"]) <= e["tol_area"]
            if "perimeter" in e:
                good &= abs(perim - e["perimeter"]) <= e["tol_perimeter"]
            ok &= bool(good)
            rows.append({"label": e.get("label", ""), "area": round(area, 3), "expected_area": e["area"],
                         "tol_area": e["tol_area"], "perimeter": round(perim, 3),
                         "expected_perimeter": e.get("perimeter"), "ok": bool(good)})
        mark("sections", ok)
        details["sections"] = rows
    if "ray_thickness" in expected:
        rays = expected["ray_thickness"]
        got = ray_profiles(mesh, rays)
        rows, ok = [], True
        for e, res in zip(rays, got):
            prof = None if res is None else res["profile"]
            good = prof is not None and len(prof) == len(e["profile"]) and \
                all(abs(g - w) <= e["tol"] for g, w in zip(prof, e["profile"]))
            if good and "first_hit" in e:  # absolute position of the first surface along the ray
                good = res["first"] is not None and abs(res["first"] - e["first_hit"]) <= e["tol"]
            ok &= bool(good)
            rows.append({"label": e.get("label", ""), "profile": None if prof is None else [round(x, 3) for x in prof],
                         "first_hit": None if res is None or res["first"] is None else round(res["first"], 3),
                         "expected": e["profile"], "expected_first_hit": e.get("first_hit"),
                         "tol": e["tol"], "ok": bool(good)})
        mark("ray_thickness", ok)
        details["ray_thickness"] = rows
    if "surface_points" in expected:
        pts = np.array([e["p"] for e in expected["surface_points"]], dtype=float)
        _, dist, _ = trimesh.proximity.closest_point(mesh, pts)
        rows = [{"label": e.get("label", ""), "p": e["p"], "dist": round(float(d), 3), "tol": e["tol"],
                 "ok": bool(d <= e["tol"])} for e, d in zip(expected["surface_points"], dist)]
        mark("surface_points", all(r["ok"] for r in rows))
        details["surface_points"] = rows
    if "center_of_mass" in expected:
        e = expected["center_of_mass"]
        com = np.asarray(mesh.center_mass, dtype=float)
        dev = float(np.abs(com - np.array(e["value"])).max())
        mark("center_of_mass", dev <= e["tol"])
        details["center_of_mass"] = {"got": com.round(3).tolist(), "expected": e["value"], "tol": e["tol"]}
    if "topology" in expected:
        genus = genus_total(mesh)
        mark("topology", genus == expected["topology"]["genus"])
        details["topology"] = {"genus": genus, "expected_genus": expected["topology"]["genus"]}


def evaluate(expected: dict, stl_path: str | Path, verbose: bool = False) -> dict:
    result: dict = {
        "part": expected["part"],
        "pass": False,
        "checks": {k: "not_checked" for k in CHECKS + tuple(k for k in EXTRA_CHECKS if k in expected)},
    }
    details: dict = {}
    try:
        mesh = trimesh.load(str(stl_path), file_type="stl", force="mesh")
        if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
            raise ValueError("empty mesh")
    except Exception as exc:  # unreadable / empty file
        result["error"] = "unreadable_mesh"
        if verbose:
            details["error"] = str(exc)
            result["details"] = details
        return result

    # bbox (valid even for open meshes)
    exp_bb = expected["bbox"]
    got_min, got_max = mesh.bounds[0], mesh.bounds[1]
    dmin = np.abs(got_min - np.array(exp_bb["min"]))
    dmax = np.abs(got_max - np.array(exp_bb["max"]))
    bbox_ok = bool(max(dmin.max(), dmax.max()) <= exp_bb["tol"])
    result["checks"]["bbox"] = "pass" if bbox_ok else "fail"
    details["bbox"] = {"min": got_min.round(3).tolist(), "max": got_max.round(3).tolist(),
                       "expected_min": exp_bb["min"], "expected_max": exp_bb["max"],
                       "tol": exp_bb["tol"]}

    # watertight / integrity
    watertight = bool(mesh.is_watertight and mesh.is_winding_consistent)
    components = None
    if watertight:
        if mesh.volume < 0:  # globally inverted normals: orientation is not a design error
            mesh.invert()
        components = len(mesh.split(only_watertight=False))
        want = expected.get("components")
        if want is not None and components != want:
            watertight = False
        if mesh.volume <= 0:
            watertight = False
    result["checks"]["watertight"] = "pass" if watertight else "fail"
    details["watertight"] = {"is_watertight": bool(mesh.is_watertight),
                             "winding_consistent": bool(mesh.is_winding_consistent),
                             "components": components, "expected_components": expected.get("components")}

    if watertight:
        # volume
        ev = expected["volume"]
        vol = float(mesh.volume)
        rel = abs(vol - ev["value"]) / ev["value"]
        result["checks"]["volume"] = "pass" if rel <= ev["tol_rel"] else "fail"
        details["volume"] = {"got": round(vol, 3), "expected": ev["value"],
                             "rel_err": round(rel, 5), "tol_rel": ev["tol_rel"]}
        # points
        keys = (("solid_points", True), ("void_points", False))
        all_pts = np.array([e["p"] for k, _ in keys for e in expected[k]], dtype=float)
        inside = points_inside(mesh, all_pts)  # one pass: the ray tree is built once per direction
        offset = 0
        for key, want_inside in keys:
            entries = expected[key]
            got = inside[offset:offset + len(entries)]
            offset += len(entries)
            bad = [i for i, ins in enumerate(got) if bool(ins) != want_inside]
            result["checks"][key] = "fail" if bad else "pass"
            details[key] = {"n": len(entries), "n_fail": len(bad),
                            "failed": [{"p": entries[i]["p"], "label": entries[i].get("label", "")} for i in bad]}
        run_extra_checks(mesh, expected, result, details)

    result["pass"] = all(v == "pass" for v in result["checks"].values())
    if verbose:
        result["details"] = details
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("part_id", help="e.g. 01 or 01-mounting-plate")
    ap.add_argument("stl", help="model STL (mm, Z up)")
    ap.add_argument("--verbose", action="store_true", help="referee details (reveals expected values)")
    args = ap.parse_args(argv)
    try:
        expected = load_expected(args.part_id)
    except FileNotFoundError as exc:
        print(json.dumps({"part": args.part_id, "pass": False, "error": str(exc)}))
        return 2
    res = evaluate(expected, args.stl, args.verbose)
    print(json.dumps(res, separators=(",", ":")))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
