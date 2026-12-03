"""Worker tasks that read a model file: analyze (build), measure, features, to_glb.

Runs inside the sandbox. B-rep inputs are STEP; mesh inputs are STL/3MF/GLB/OBJ/PLY.
"""

from __future__ import annotations

import math
import os

import numpy as np

MESH_SUFFIXES = {".stl", ".3mf", ".glb", ".obj", ".ply"}
MAX_PLANE_FEATURES = 64


def _is_mesh(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in MESH_SUFFIXES


def _vec(v) -> list[float]:
    return [float(v.X), float(v.Y), float(v.Z)]


def load_mesh(path: str):
    import trimesh

    m = trimesh.load(path, force="mesh", process=True)
    if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
        raise ValueError("file contains no mesh triangles")
    return m


def mesh_is_watertight(mesh) -> bool:
    return bool(mesh.is_watertight and mesh.is_winding_consistent)


def ocp_call(path: str, fn):
    """``fn(narrow_path)``: the path as the OpenCASCADE readers/writers can open it.

    They take narrow (ANSI) strings, so on Windows a path with letters outside the active code
    page (a user name such as "Günay", a folder "çıktı ğ") fails: "STL export failed". The
    file NAME is always ASCII here (model.step, ...), so the call runs with the folder as the
    working directory and gets the bare name, which the wide-character working directory
    handles; the previous directory is restored afterwards.
    """
    path = str(path)
    directory, name = os.path.split(path)
    if os.name != "nt" or path.isascii() or not directory or not name.isascii():
        return fn(path)
    before = os.getcwd()
    os.chdir(directory)
    try:
        return fn(name)
    finally:
        os.chdir(before)


def stl_from_shape(shape, path: str, tolerance: float, angular: float):
    from build123d import export_stl

    ok = ocp_call(
        path, lambda p: export_stl(shape, p, tolerance=tolerance, angular_tolerance=angular)
    )
    if not ok:
        raise RuntimeError("STL export failed")
    return load_mesh(path)


def measure_mesh(mesh) -> dict:
    watertight = mesh_is_watertight(mesh)
    # signed-volume formula; only meaningful when mesh_watertight (flagged separately)
    vol = float(abs(mesh.volume))
    bodies = len(mesh.split(only_watertight=False))
    lo, hi = mesh.bounds
    com = mesh.center_mass if watertight else mesh.centroid
    return {
        "volume_mm3": vol,
        "area_mm2": float(mesh.area),
        "bbox_min": [float(x) for x in lo],
        "bbox_max": [float(x) for x in hi],
        "solids": bodies,
        "mesh_watertight": watertight,
        "center_of_mass": [float(x) for x in com],
    }


def measure_shape(shape, mesh_watertight: bool | None) -> dict:
    bb = shape.bounding_box()
    return {
        "volume_mm3": float(shape.volume),
        "area_mm2": float(shape.area),
        "bbox_min": [float(bb.min.X), float(bb.min.Y), float(bb.min.Z)],
        "bbox_max": [float(bb.max.X), float(bb.max.Y), float(bb.max.Z)],
        "solids": len(shape.solids()),
        "mesh_watertight": mesh_watertight,
        "center_of_mass": _vec(shape.center()),
    }


def _canon_dir(d: np.ndarray) -> np.ndarray:
    """Axis direction with a fixed sign so the same line always compares equal."""
    for c in d:
        if abs(c) > 1e-9:
            return d if c > 0 else -d
    return d


# ----------------------------------------------------------------------------- features
#
# Holes are read as *compounds*: every concave face that shares one axis line and touches its
# neighbour axially (cylinder, cone, torus) belongs to one hole. A compound is a hole only if
# a cylinder in it is a full 360 degrees; half cylinders (slot ends, grooves) and fillets are
# not holes. The entry is the point where the axis meets the OUTER surface the hole opens on:
# a countersink, chamfer or rim fillet is a mouth, not part of the bore.

FULL_TURN = 2 * math.pi - 0.05
HALF_TURN_TOL = 0.12
AXIAL_TOUCH = 1e-3
ON_PLANE = 2e-3
COUNTERSINK_MIN_WIDENING = 0.5  # widening / bore radius; below it the cone is a chamfer


def _unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(a))
    return a / n if n > 0 else a


def _r_at(s_v: np.ndarray, rad: np.ndarray, s: float) -> float:
    """Largest radial distance of the vertices at axial coordinate ``s``."""
    sel = np.abs(s_v - s) < 1e-3
    return float(rad[sel].max()) if sel.any() else float(rad.max())


def _collect(shape):
    """Concave/convex round surfaces on their axis lines, and all plane faces."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Torus

    elems: list[dict] = []
    planes: list[dict] = []
    for face in shape.faces():
        ad = BRepAdaptor_Surface(face.wrapped, True)
        gt = ad.GetType()
        if gt == GeomAbs_Plane:
            pl = ad.Plane()
            n = _unit(
                [pl.Axis().Direction().X(), pl.Axis().Direction().Y(), pl.Axis().Direction().Z()]
            )
            loc = pl.Location()
            planes.append(
                {
                    "n": n,
                    "coord": float(n @ np.array([loc.X(), loc.Y(), loc.Z()])),
                    "face": face,
                    "area": float(face.area),
                }
            )
            continue
        if gt == GeomAbs_Cylinder:
            kind, surf, radius, semi = "cyl", ad.Cylinder(), ad.Cylinder().Radius(), None
        elif gt == GeomAbs_Cone:
            kind, surf, radius, semi = "cone", ad.Cone(), None, float(ad.Cone().SemiAngle())
        elif gt == GeomAbs_Torus:
            kind, surf, radius, semi = "tor", ad.Torus(), None, None
        else:
            continue
        ax = surf.Axis()
        d = _unit([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
        o = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
        d_c = _canon_dir(d)
        base = o - float(o @ d_c) * d_c
        verts = np.array([[v.X, v.Y, v.Z] for v in face.vertices()])
        if len(verts) == 0:
            continue
        s_v = verts @ d_c
        lo, hi = float(s_v.min()), float(s_v.max())
        rad = np.linalg.norm((verts - base) - np.outer(s_v, d_c), axis=1)
        mid = np.array(_vec(face.position_at(0.5, 0.5)))
        normal = np.array(_vec(face.normal_at(face.position_at(0.5, 0.5))))
        radial = (mid - base) - d_c * float((mid - base) @ d_c)
        concave = float(radial @ normal) < 0
        elems.append(
            {
                "kind": kind,
                "concave": concave,
                "d": d_c,
                "base": base,
                "key": (*np.round(d_c, 4).tolist(), *np.round(base, 3).tolist()),
                "lo": lo,
                "hi": hi,
                "r_lo": radius if radius is not None else _r_at(s_v, rad, lo),
                "r_hi": radius if radius is not None else _r_at(s_v, rad, hi),
                "radius": radius,
                "semi": semi,
                "span": float(ad.LastUParameter() - ad.FirstUParameter()),
                "mid": mid,
            }
        )
    return elems, planes


def _chains(items: list[dict]) -> list[list[dict]]:
    items = sorted(items, key=lambda e: (e["lo"], e["hi"]))
    out: list[list[dict]] = []
    cur: list[dict] = []
    top = -math.inf
    for it in items:
        if cur and it["lo"] > top + AXIAL_TOUCH:
            out.append(cur)
            cur = []
            top = -math.inf
        cur.append(it)
        top = max(top, it["hi"])
    if cur:
        out.append(cur)
    return out


def _segments(chain: list[dict]) -> list[dict]:
    """Cylinder segments of a chain: touching equal-radius faces merged, angular coverage
    averaged over the axial length (stacked full faces stay 360, split halves add up)."""
    cyls = sorted((e for e in chain if e["kind"] == "cyl"), key=lambda e: e["lo"])
    segs: list[dict] = []
    for e in cyls:
        last = segs[-1] if segs else None
        if (
            last is not None
            and abs(last["r"] - e["radius"]) < 1e-3
            and e["lo"] <= last["hi"] + AXIAL_TOUCH
        ):
            last["hi"] = max(last["hi"], e["hi"])
            last["weight"] += e["span"] * (e["hi"] - e["lo"])
            last["mids"].append(e["mid"])
        else:
            segs.append(
                {
                    "r": e["radius"],
                    "lo": e["lo"],
                    "hi": e["hi"],
                    "weight": e["span"] * (e["hi"] - e["lo"]),
                    "mids": [e["mid"]],
                }
            )
    for sg in segs:
        sg["cover"] = sg["weight"] / max(sg["hi"] - sg["lo"], 1e-9)
    return segs


def _face_contains(face, p: np.ndarray) -> bool:
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN

    clf = BRepClass_FaceClassifier(face.wrapped, gp_Pnt(*[float(c) for c in p]), 1e-6)
    return clf.State() == TopAbs_IN


def _face_distance(face, p: np.ndarray) -> float:
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.gp import gp_Pnt

    v = BRepBuilderAPI_MakeVertex(gp_Pnt(*[float(c) for c in p])).Vertex()
    dss = BRepExtrema_DistShapeShape(face.wrapped, v)
    return float(dss.Value()) if dss.IsDone() else math.inf


def _end_kind(planes: list[dict], d: np.ndarray, p: np.ndarray, reach: float, chain: list[dict]):
    """What closes the bore at axis point ``p``: "floor" (a plane that contains the point, or a
    cone that runs to its apex), "open" (an outer surface plane whose opening surrounds it) or
    None (not visible in the B-rep: curved or inclined surface)."""
    flat = [
        pl
        for pl in planes
        if abs(abs(float(pl["n"] @ d)) - 1.0) < 1e-4
        and abs(float(pl["n"] @ p) - pl["coord"]) < ON_PLANE
    ]
    if any(_face_contains(pl["face"], p) for pl in flat):
        return "floor"
    s = float(p @ d)
    for e in chain:
        if e["kind"] == "cone":
            for end, r in ((e["lo"], e["r_lo"]), (e["hi"], e["r_hi"])):
                if abs(end - s) < AXIAL_TOUCH and r < 1e-3:
                    return "floor"
    if any(_face_distance(pl["face"], p) <= reach for pl in flat):
        return "open"
    return None


OBLIQUE_RIM_SAMPLES = 36
OBLIQUE_MIN_SHARE = 0.25  # of the rim samples that must lie on a face for it to be "the" face
OBLIQUE_RIM_TOL = 5e-3
MAX_OBLIQUE_FACES = 6


def _rim_sample(d: np.ndarray, base: np.ndarray, s: float, r: float, k: int) -> np.ndarray:
    a = np.cross(d, [1.0, 0.0, 0.0] if abs(d[0]) < 0.9 else [0.0, 1.0, 0.0])
    u = a / np.linalg.norm(a)
    v = np.cross(d, u)
    phi = 2 * math.pi * k / OBLIQUE_RIM_SAMPLES
    return base + d * s + r * (math.cos(phi) * u + math.sin(phi) * v)


def _oblique_entry(
    planes: list[dict], d: np.ndarray, base: np.ndarray, s_end: float, r: float
) -> tuple[float, str | None] | None:
    """Where the axis of a bore that is not square to its end face meets that face.

    The cylinder ends on an ellipse, the edge loop it shares with the plane face it leaves
    through. Every plane face that is neither square nor parallel to the axis and that the
    axis meets near ``s_end`` is a candidate; the rim samples that lie on its boundary say how
    much of the loop it owns. The face with the largest share wins (a hole near an edge may
    leave through two faces: the answer then carries a note). ``None``: no face owns the rim.
    Returns ``(s along the axis of the entry point, note)``.
    """
    cands = []
    for pl in planes:
        c = float(pl["n"] @ d)
        if abs(c) < 0.17 or abs(abs(c) - 1.0) < 1e-4:  # parallel to the axis / handled elsewhere
            continue
        s_hit = (pl["coord"] - float(pl["n"] @ base)) / c
        tan_t = math.sqrt(max(0.0, 1 - c * c)) / abs(c)
        if abs(s_hit - s_end) > r * tan_t + 0.5:
            continue
        cands.append((abs(s_hit - s_end), s_hit, c, pl))
    cands.sort(key=lambda x: x[0])
    shares: list[tuple[int, float, dict]] = []
    for _, s_hit, c, pl in cands[:MAX_OBLIQUE_FACES]:
        n_on = 0
        for k in range(OBLIQUE_RIM_SAMPLES):
            q = _rim_sample(d, base, s_hit, r, k)
            q = q + d * (
                (pl["coord"] - float(pl["n"] @ q)) / c
            )  # slide along the axis to the plane
            if _face_distance(pl["face"], q) <= OBLIQUE_RIM_TOL:
                n_on += 1
        shares.append((n_on, s_hit, pl))
    if not shares:
        return None
    shares.sort(key=lambda x: -x[0])
    best_n, s_hit, _ = shares[0]
    if best_n < OBLIQUE_MIN_SHARE * OBLIQUE_RIM_SAMPLES:
        return None
    note = None
    others = [x for x in shares[1:] if x[0] >= 0.1 * OBLIQUE_RIM_SAMPLES]
    if others:
        note = (
            "the hole leaves through more than one face (a corner hole); the entry is on the "
            f"face that owns most of the rim ({best_n} of {OBLIQUE_RIM_SAMPLES} rim points)"
        )
    return s_hit, note


def _r_end(chain: list[dict], s: float) -> float:
    rs = [e["r_lo"] for e in chain if abs(e["lo"] - s) < AXIAL_TOUCH]
    rs += [e["r_hi"] for e in chain if abs(e["hi"] - s) < AXIAL_TOUCH]
    return max(rs) if rs else 0.0


def _mouth(chain: list[dict], sign: int, s_entry: float, seg: dict | None, bore_r: float) -> dict:
    """Mouth of the bore ``seg`` as seen from the entry end: what lies between the entry plane
    and the cylinder. ``sign`` +1: entry at the low end of the axis range, -1: at the high end."""

    def t(e):  # interval of a face measured inward from the entry
        a, b = (
            (e["lo"] - s_entry, e["hi"] - s_entry)
            if sign > 0
            else (s_entry - e["hi"], s_entry - e["lo"])
        )
        ra, rb = (e["r_lo"], e["r_hi"]) if sign > 0 else (e["r_hi"], e["r_lo"])
        return a, b, ra, rb

    stop = (seg["lo"] - s_entry if sign > 0 else s_entry - seg["hi"]) if seg else math.inf
    before = [
        (t(e), e) for e in chain if e["kind"] in ("cone", "tor") and t(e)[1] <= stop + AXIAL_TOUCH
    ]
    at_entry = sorted((x for x in before if abs(x[0][0]) < AXIAL_TOUCH), key=lambda x: x[0][1])
    cone = next((x for x in at_entry if x[1]["kind"] == "cone"), None)
    tor = next((x for x in at_entry if x[1]["kind"] == "tor"), None)
    if cone is not None:
        (a, b, ra, _), e = cone
        widening = ra - bore_r
        kind = (
            "countersink"
            if widening >= COUNTERSINK_MIN_WIDENING * bore_r and widening >= 0.8
            else "chamfer"
        )
        return {
            "mouth": kind,
            "mouth_diameter": 2 * ra,
            "mouth_depth": b - a,
            "mouth_angle_deg": math.degrees(2 * abs(e["semi"])),
        }
    if tor is not None:
        (a, b, ra, _), _ = tor
        return {"mouth": "fillet", "mouth_diameter": 2 * ra, "mouth_depth": b - a}
    return {"mouth": "none"}


def _axis_point(base: np.ndarray, d: np.ndarray, s: float) -> np.ndarray:
    return base + d * s


def _bore_features(bore: dict, planes: list[dict]) -> list[dict]:
    """Features of one compound: all entry orientations of a through bore, or the single open
    end of a blind one; the legacy view (no entry) when neither end is a visible plane."""
    d, base, chain, segs = bore["d"], bore["base"], bore["chain"], bore["segs"]
    lo = min(e["lo"] for e in chain)
    hi = max(e["hi"] for e in chain)
    extra = bore.get("reach_extra", 0.0)
    kinds: dict[str, str | None] = {}
    #: where the axis meets the end face (s along the axis) and how that was decided
    hits: dict[str, tuple[float, str | None]] = {}
    for name, s in (("lo", lo), ("hi", hi)):
        reach = _r_end(chain, s) + extra + 0.05
        kinds[name] = _end_kind(planes, d, _axis_point(base, d, s), reach, chain)
        if kinds[name] is None and bore["kind"] == "cylinder_hole" and segs:
            hit = _oblique_entry(planes, d, base, s, max(sg["r"] for sg in segs))
            if hit is not None:
                kinds[name], hits[name] = "open", hit

    def legacy(sg: dict, **kw) -> dict:
        s_mid = (sg["lo"] + sg["hi"]) / 2
        return {
            "kind": bore["kind"],
            "origin": [float(x) for x in _axis_point(base, d, s_mid)],
            "axis": [float(x) for x in d],
            "radius_mm": float(sg["r"]),
            "depth_mm": float(sg["hi"] - sg["lo"]),
            **bore.get("extra", {}),
            **kw,
        }

    entries = [(n, sg) for n, sg in (("lo", +1), ("hi", -1)) if kinds[n] == "open"]
    if not entries:
        return [legacy(sg) for sg in segs]
    views = []
    for name, sign in entries:
        other = "hi" if name == "lo" else "lo"
        s_in = hits[name][0] if name in hits else (lo if name == "lo" else hi)
        s_far = hits[other][0] if other in hits else None
        views.append(
            _oriented(
                bore,
                legacy,
                s_in,
                sign,
                kinds[other],
                s_far,
                hits[name][1] if name in hits else None,
            )
        )

    def rank(view: list[dict]) -> tuple:
        top = view[0]
        # the end with a mouth first; else the one a downward axis enters from the top
        return (
            top["mouth"] == "none",
            top["inward"][2] > 0 if abs(top["inward"][2]) > 0.5 else False,
        )

    views.sort(key=rank)
    out = list(views[0])
    for view in views[1:]:  # the other end of a through bore: matchable, but not another hole
        out += [
            {**f, "kind": bore["kind"] + "_alt"}
            for f in view
            if f["kind"] in (bore["kind"], bore["kind"] + "_alt")  # incl. its counterbore bore
        ]
    return out


def _oriented(
    bore: dict,
    legacy,
    s_entry: float,
    sign: int,
    far: str | None,
    far_s: float | None = None,
    note: str | None = None,
) -> list[dict]:
    """The features of a bore seen from one open end (``sign`` +1: entry at the low end).
    ``far_s``: where the axis meets a far end face that is not square to it (else the end of
    the cylinder is taken); ``note``: how an oblique entry was chosen."""
    d, base, chain = bore["d"], bore["base"], bore["chain"]
    inward = d * sign
    ordered = sorted(bore["segs"], key=lambda sg: sg["lo"] if sign > 0 else -sg["hi"])

    def start(sg: dict) -> float:  # inward distance of the segment's start from the entry
        return (sg["lo"] - s_entry) if sign > 0 else (s_entry - sg["hi"])

    def finish(sg: dict) -> float:
        if far_s is not None and sg is ordered[-1]:
            return abs(far_s - s_entry)
        return (sg["hi"] - s_entry) if sign > 0 else (s_entry - sg["lo"])

    def through(i: int) -> bool | None:
        # THROUGH: the far end of this bore leaves the material, into free space or into the
        # void of a wider coaxial bore (a pocket, a socket). A blind bore ends in material.
        if i < len(ordered) - 1:
            return ordered[i + 1]["r"] > ordered[i]["r"] + 1e-3
        return {"open": True, "floor": False}.get(far)

    def feature(i: int, kind: str, *, step: bool, cb: dict | None = None) -> dict:
        sg = ordered[i]
        if step:
            e_pt = _axis_point(base, d, s_entry + sign * start(sg))
            mouth = {"mouth": "none"}
            depth = finish(sg) - start(sg)
        else:
            e_pt = _axis_point(base, d, s_entry)
            mouth = cb or _mouth(chain, sign, s_entry, sg, sg["r"])
            depth = finish(sg)
        f = legacy(sg)
        f.update(
            kind=kind,
            entry=[float(x) for x in e_pt],
            inward=[float(x) for x in inward],
            through=through(i),
            hole_depth_mm=float(depth),
            **mouth,
        )
        if note and not step:
            f["entry_note"] = note
        return f

    out = [feature(0, bore["kind"], step=False)]
    if len(ordered) > 1 and ordered[1]["r"] < ordered[0]["r"] - 1e-3:
        cb = {
            "mouth": "counterbore",
            "mouth_diameter": 2 * ordered[0]["r"],
            "mouth_depth": float(start(ordered[1])),
        }
        out.append(feature(1, bore["kind"] + "_alt", step=False, cb=cb))
    if bore["kind"] == "cylinder_hole":
        out += [feature(i, "cylinder_step", step=True) for i in range(1, len(ordered))]
    return out


def _slot_arcs(arcs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Pair half-cylinder arcs that face away from each other into slots (oblong holes)."""
    slots: list[dict] = []
    used: set[int] = set()
    for i, a in enumerate(arcs):
        for j in range(i + 1, len(arcs)):
            b = arcs[j]
            if i in used or j in used:
                continue
            if np.linalg.norm(a["d"] - b["d"]) > 1e-3 or abs(a["seg"]["r"] - b["seg"]["r"]) > 1e-3:
                continue
            if (
                abs(a["seg"]["lo"] - b["seg"]["lo"]) > 0.01
                or abs(a["seg"]["hi"] - b["seg"]["hi"]) > 0.01
            ):
                continue
            c = b["base"] - a["base"]
            dist = float(np.linalg.norm(c))
            if dist < 1e-3:
                continue
            u = c / dist
            ma = np.mean(a["seg"]["mids"], axis=0)
            mb = np.mean(b["seg"]["mids"], axis=0)
            # each arc bulges away from the other end of the slot
            if float((ma - a["base"]) @ u) >= 0 or float((mb - b["base"]) @ u) <= 0:
                continue
            used |= {i, j}
            d = a["d"]
            r = a["seg"]["r"]
            seg = {"r": r, "lo": a["seg"]["lo"], "hi": a["seg"]["hi"]}
            mid_base = (a["base"] + b["base"]) / 2
            direction = _canon_dir(u)
            slots.append(
                {
                    "kind": "slot",
                    "d": d,
                    "base": mid_base,
                    "chain": a["chain"] + b["chain"],
                    "segs": [seg],
                    "reach_extra": dist / 2 + r,
                    "extra": {
                        "length_mm": float(dist + 2 * r),
                        "direction": [float(x) for x in direction],
                    },
                }
            )
    return slots, [a for k, a in enumerate(arcs) if k not in used]


def _in_chain(sg: dict, chain: list[dict]) -> bool:
    return any(
        e["kind"] == "cyl"
        and abs(e["radius"] - sg["r"]) < 1e-3
        and e["lo"] >= sg["lo"] - AXIAL_TOUCH
        and e["hi"] <= sg["hi"] + AXIAL_TOUCH
        for e in chain
    )


def _bore_chains(chain: list[dict], full: list[dict]) -> list[list[dict]]:
    """The parts of an axial chain that belong to a bore: full-turn cylinders and the cones and
    tori that touch them. Partial cylinders on the same axis line (a quarter-round corner, a
    groove) are dropped, and with them anything that is only reachable through them, so the
    bore's ends are the ends of its own faces."""
    keep = [e for e in chain if e["kind"] != "cyl" or any(_in_chain(sg, [e]) for sg in full)]
    return [sub for sub in _chains(keep) if any(_in_chain(sg, sub) for sg in full)]


def _partial(d: np.ndarray, base: np.ndarray, sg: dict) -> dict:
    """A cylinder cut away on one side (groove, slot end, hole broken by another cut)."""
    return {
        "kind": "cylinder_partial",
        "origin": [float(x) for x in _axis_point(base, d, (sg["lo"] + sg["hi"]) / 2)],
        "axis": [float(x) for x in d],
        "radius_mm": float(sg["r"]),
        "depth_mm": float(sg["hi"] - sg["lo"]),
        "span_deg": math.degrees(sg["cover"]),
    }


def extract_features(shape) -> list[dict]:
    elems, planes = _collect(shape)
    out: list[dict] = []

    # --- bosses: convex cylinders, one feature per contiguous run (unchanged behaviour)
    boss: dict[tuple, list[dict]] = {}
    for e in elems:
        if e["kind"] == "cyl" and not e["concave"]:
            boss.setdefault((round(e["radius"], 3), e["key"]), []).append(e)
    for (radius, _), items in boss.items():
        for cl in _chains(items):
            if sum(c["span"] for c in cl) < math.pi - 1e-3:  # fillets and partial arcs
                continue
            lo, hi = min(c["lo"] for c in cl), max(c["hi"] for c in cl)
            d, base = cl[0]["d"], cl[0]["base"]
            out.append(
                {
                    "kind": "cylinder_boss",
                    "origin": [float(x) for x in _axis_point(base, d, (lo + hi) / 2)],
                    "axis": [float(x) for x in d],
                    "radius_mm": float(radius),
                    "depth_mm": float(hi - lo),
                }
            )

    # --- holes and slot ends: compounds of coaxial concave faces
    lines: dict[tuple, list[dict]] = {}
    for e in elems:
        if e["concave"]:
            lines.setdefault(e["key"], []).append(e)
    arcs: list[dict] = []
    for items in lines.values():
        for chain in _chains(items):
            segs = _segments(chain)
            full = [sg for sg in segs if sg["cover"] >= FULL_TURN]
            d, base = chain[0]["d"], chain[0]["base"]
            if full:
                # a concave cylinder that is not part of the bore but happens to share its axis
                # (the corner arc of a shell cavity above a screw post) must not move the ends
                for sub in _bore_chains(chain, full):
                    bore = {
                        "kind": "cylinder_hole",
                        "d": d,
                        "base": base,
                        "chain": sub,
                        "segs": [sg for sg in full if _in_chain(sg, sub)],
                    }
                    out += _bore_features(bore, planes)
                continue
            for sg in segs:
                if abs(sg["cover"] - math.pi) <= HALF_TURN_TOL:
                    arcs.append({"d": d, "base": base, "chain": chain, "seg": sg})
                elif sg["cover"] >= math.pi - HALF_TURN_TOL:
                    out.append(
                        {
                            "kind": "cylinder_partial",
                            "origin": [
                                float(x) for x in _axis_point(base, d, (sg["lo"] + sg["hi"]) / 2)
                            ],
                            "axis": [float(x) for x in d],
                            "radius_mm": float(sg["r"]),
                            "depth_mm": float(sg["hi"] - sg["lo"]),
                            "span_deg": math.degrees(sg["cover"]),
                        }
                    )
    slots, lone = _slot_arcs(arcs)
    for sl in slots:
        out += _bore_features(sl, planes)
    out += [_partial(a["d"], a["base"], a["seg"]) for a in lone]
    try:
        if __package__:  # imported as part of cadai_core (tests)
            from ._w_prism import find_rect_slots, find_spheres
        else:  # the sandboxed worker puts this directory on sys.path
            from _w_prism import find_rect_slots, find_spheres

        out += find_rect_slots(shape)
        out += find_spheres(shape)
    except Exception:  # noqa: BLE001, S110 - a feature that cannot be read must never fail the build
        pass

    out.sort(key=lambda f: (f["kind"], f["origin"], f["radius_mm"], f.get("entry") or []))
    plane_feats = sorted(planes, key=lambda p: -p["area"])[:MAX_PLANE_FEATURES]
    for pl in plane_feats:
        out.append(
            {
                "kind": "plane",
                "origin": _vec(pl["face"].center()),
                "axis": _vec(pl["face"].normal_at()),
                "radius_mm": None,
                "depth_mm": None,
            }
        )
    return out


# ----------------------------------------------------------------------------- invalid B-rep

MIN_FACE_AREA_MM2 = 1e-6


def _centre(sub) -> list[float]:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    box = Bnd_Box()
    BRepBndLib.Add_s(sub, box)
    lo, hi = box.CornerMin(), box.CornerMax()
    return [
        round((lo.X() + hi.X()) / 2, 2),
        round((lo.Y() + hi.Y()) / 2, 2),
        round((lo.Z() + hi.Z()) / 2, 2),
    ]


def _count_free_edges(shape) -> int:
    from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer

    fb = ShapeAnalysis_FreeBounds(shape.wrapped, 1e-6, False, False)
    n = 0
    for comp in (fb.GetClosedWires(), fb.GetOpenWires()):
        exp = TopExp_Explorer(comp, TopAbs_EDGE)
        while exp.More():
            n += 1
            exp.Next()
    return n


def diagnose_invalid(shape) -> dict:
    """Best explanation of why ``shape`` is not a valid solid.

    Returns ``{"kind", "count", "location", "text"}``. ``kind`` is one of ``self_intersection``,
    ``zero_thickness``, ``open_shell``, ``bad_orientation``, ``other``; ``location`` is the
    centre of the first offending piece in mm (None if unknown); ``text`` is one short English
    sentence for the model author. Never raises.
    """
    try:
        from OCP.BRepCheck import BRepCheck_Analyzer
        from OCP.ShapeAnalysis import ShapeAnalysis_Wire

        ana = BRepCheck_Analyzer(shape.wrapped)
        bad_faces = [f for f in shape.faces() if not ana.IsValid(f.wrapped)]
        crossing = [
            f
            for f in bad_faces
            if ShapeAnalysis_Wire(f.outer_wire().wrapped, f.wrapped, 1e-6).CheckSelfIntersection()
        ]
        thin = [f for f in shape.faces() if f.area < MIN_FACE_AREA_MM2]
        free = _count_free_edges(shape)
        bad_shells = sum(1 for sh in shape.shells() if not ana.IsValid(sh.wrapped))
        if crossing:
            kind, n = "self_intersection", len(crossing)
            loc = _centre(crossing[0].wrapped)
            what = (
                "a face outline crosses itself (a profile that crosses its own edge, or "
                "overlapping sketch loops)"
            )
        elif thin:
            kind, n, loc = (
                "zero_thickness",
                len(thin),
                [round(float(c), 2) for c in _vec(thin[0].center())],
            )
            what = "a face has zero area (a zero-thickness wall or a sliver left by a boolean on coincident faces)"
        elif free:
            kind, n = "open_shell", free
            loc = _centre(bad_faces[0].wrapped) if bad_faces else None
            what = "the surface is not closed: free edges (a gap or a missing face)"
        elif bad_faces or bad_shells:
            kind, n = "bad_orientation", len(bad_faces) or bad_shells
            loc = _centre(bad_faces[0].wrapped) if bad_faces else None
            what = "faces or shells are inconsistent (inside-out shell or overlapping solids)"
        else:
            return {
                "kind": "other",
                "count": 0,
                "location": None,
                "text": "the kernel reports the solid as invalid but no single face is at fault "
                "(often a boolean on touching or nearly coincident faces)",
            }
        near = f", first near ({loc[0]}, {loc[1]}, {loc[2]}) mm" if loc else ""
        return {"kind": kind, "count": n, "location": loc, "text": f"{what}; {n} place(s){near}"}
    except Exception as exc:  # noqa: BLE001 - a diagnosis must never hide the original error
        return {
            "kind": "other",
            "count": 0,
            "location": None,
            "text": f"diagnosis failed: {exc}"[:200],
        }


def run(job: dict) -> dict:
    task = job["task"]
    tol, ang = job.get("tolerance", 0.01), job.get("angular_tolerance", 0.1)
    path = job["model_path"]

    if _is_mesh(path):
        mesh = load_mesh(path)
        if task == "to_glb":
            _mesh_glb(mesh, job["glb_path"])
            return {"ok": True}
        if task == "measure":
            return {"ok": True, "measurements": measure_mesh(mesh)}
        return {"ok": True, "measurements": measure_mesh(mesh), "features": []}

    from build123d import export_gltf, import_step

    shape = ocp_call(path, import_step)
    if task == "to_glb":
        if not ocp_call(
            job["glb_path"],
            lambda p: export_gltf(
                shape, p, binary=True, linear_deflection=tol, angular_deflection=ang
            ),
        ):
            raise RuntimeError("GLB export failed")
        return {"ok": True}
    if task == "features":
        return {"ok": True, "features": extract_features(shape)}
    # analyze / measure: tessellate for real and test the mesh that was produced
    stl_path = job.get("stl_path") or os.path.join(os.getcwd(), "measure.stl")
    mesh = stl_from_shape(shape, stl_path, tol, ang)
    result = {"ok": True, "measurements": measure_shape(shape, mesh_is_watertight(mesh))}
    if task == "analyze":
        if not ocp_call(
            job["glb_path"],
            lambda p: export_gltf(
                shape, p, binary=True, linear_deflection=tol, angular_deflection=ang
            ),
        ):
            raise RuntimeError("GLB export failed")
        result["features"] = extract_features(shape)
    return result


def _mesh_glb(mesh, glb_path: str) -> None:
    import trimesh

    # unmerged triangles keep hard edges flat-shaded in the viewer
    tri = mesh.triangles.reshape(-1, 3)
    flat = trimesh.Trimesh(vertices=tri, faces=np.arange(len(tri)).reshape(-1, 3), process=False)
    flat.export(glb_path, file_type="glb")
