# /// script
# requires-python = ">=3.12"
# dependencies = ["trimesh==5.2.2", "numpy==2.5.5", "scipy==1.18.1", "rtree==1.4.1"]
# ///
"""FROZEN COPY of the original (v1) referee, kept only so the tests can prove that the sharper
validate.py gives identical results on parts 01-18 and so "would the old referee have missed it?"
can be answered by running it. Do not edit.

Kernel-independent CAD benchmark referee.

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


def evaluate(expected: dict, stl_path: str | Path, verbose: bool = False) -> dict:
    result: dict = {
        "part": expected["part"],
        "pass": False,
        "checks": {k: "not_checked" for k in CHECKS},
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
