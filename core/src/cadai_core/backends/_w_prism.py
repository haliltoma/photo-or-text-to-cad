"""Worker side: prismatic cuts bounded by plane faces (rectangular slots, windows, pockets).

Runs inside the sandbox next to ``_w_analyze``. A rectangular slot is a *ring* of faces that are
all parallel to one direction ``d``: four planes that face each other in two pairs, optionally
joined by four equal quarter-round corners. The ring is read from the B-rep topology (faces that
share an edge), never from a bounding box. A ring that is not closed (a notch at the edge of
the part, a window another cut broke into) is not reported: the checks then say "not found".

What closes the ring at each end is the plane face that shares an edge with it and is square to
``d``: it either opens on a surface (its outward normal points away from the ring: the slot
leaves the material there) or it is a floor (its normal points into the ring). An end that has
no such plane (an inclined wall, a curved surface) is *unknown*; the feature then carries no
entry and no depth, and the numeric checks that need them say "not checked".
"""

from __future__ import annotations

import math

import numpy as np

AXIAL_TOUCH = 2e-3
PARALLEL = 1e-4
QUARTER_TOL = 0.06  # radians around a quarter turn
MAX_FACES = 4000


def _unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(a))
    return a / n if n > 0 else a


def _canon(d: np.ndarray) -> np.ndarray:
    for c in d:
        if abs(c) > 1e-9:
            return d if c > 0 else -d
    return d


def _vec(v) -> np.ndarray:
    return np.array([float(v.X), float(v.Y), float(v.Z)])


def _nodes(shape):
    """Plane faces (with the outward normal) and quarter-round concave cylinders."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane

    faces = list(shape.faces())
    planes: dict[int, dict] = {}
    arcs: dict[int, dict] = {}
    for i, face in enumerate(faces):
        ad = BRepAdaptor_Surface(face.wrapped, True)
        gt = ad.GetType()
        if gt == GeomAbs_Plane:
            n = _vec(face.normal_at())
            planes[i] = {"n": _unit(n), "p": _vec(face.center())}
        elif gt == GeomAbs_Cylinder:
            cyl = ad.Cylinder()
            ax = cyl.Axis()
            d = _unit([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
            o = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
            mid = _vec(face.position_at(0.5, 0.5))
            normal = _vec(face.normal_at(face.position_at(0.5, 0.5)))
            radial = (mid - o) - d * float((mid - o) @ d)
            arcs[i] = {
                "d": d,
                "r": float(cyl.Radius()),
                "span": float(ad.LastUParameter() - ad.FirstUParameter()),
                "concave": float(radial @ normal) < 0,
            }
    return faces, planes, arcs


def _adjacency(faces) -> list[set[int]]:
    by_edge: dict[int, list[int]] = {}
    for i, f in enumerate(faces):
        for e in f.edges():
            by_edge.setdefault(hash(e), []).append(i)
    adj: list[set[int]] = [set() for _ in faces]
    for owners in by_edge.values():
        for a in owners:
            for b in owners:
                if a != b:
                    adj[a].add(b)
    return adj


def _axial_range(faces, idx: list[int], d: np.ndarray) -> tuple[float, float]:
    s = [float(_vec(v) @ d) for i in idx for v in faces[i].vertices()]
    return min(s), max(s)


def _end(planes, adj, ring: list[int], d: np.ndarray, s_end: float, sign: int):
    """What the faces that touch the ring at one end say: ``("open"|"floor", plane index)`` or
    ``(None, None)``. ``sign`` +1 for the high end, -1 for the low end."""
    found: list[tuple[str, int]] = []
    for i in ring:
        for j in adj[i]:
            pl = planes.get(j)
            if pl is None or abs(abs(float(pl["n"] @ d)) - 1.0) > PARALLEL:
                continue
            if abs(float(pl["p"] @ d) - s_end) > AXIAL_TOUCH:
                continue
            away = float(pl["n"] @ d) * sign > 0  # normal points out of the ring's end
            found.append(("open" if away else "floor", j))
    kinds = {k for k, _ in found}
    if len(kinds) != 1:
        return None, None
    return kinds.pop(), found[0][1]


def _ring_geometry(planes, arcs, comp: list[int], d: np.ndarray):
    """``(u, v, cu, cv, wu, wv, corner)`` of a closed rectangular ring, or None.

    ``u`` and ``v`` are the unit normals of the two plane pairs, ``cu``/``cv`` the centre
    coordinates along them and ``wu``/``wv`` the clear widths between the facing planes.
    """
    pl = [i for i in comp if i in planes]
    ar = [i for i in comp if i in arcs]
    if len(pl) != 4 or len(ar) not in (0, 4) or len(pl) + len(ar) != len(comp):
        return None
    if ar:
        rs = {round(arcs[i]["r"], 3) for i in ar}
        if len(rs) != 1 or any(abs(arcs[i]["span"] - math.pi / 2) > QUARTER_TOL for i in ar):
            return None
        if not all(arcs[i]["concave"] for i in ar):
            return None
        corner = arcs[ar[0]]["r"]
    else:
        corner = 0.0
    first = pl[0]
    u = planes[first]["n"]
    mate = [i for i in pl[1:] if float(planes[i]["n"] @ u) < -1 + PARALLEL]
    rest = [i for i in pl[1:] if i not in mate]
    if len(mate) != 1 or len(rest) != 2:
        return None
    v = planes[rest[0]]["n"]
    if abs(float(v @ u)) > PARALLEL or float(planes[rest[1]]["n"] @ v) > -1 + PARALLEL:
        return None
    a, b = float(planes[first]["p"] @ u), float(planes[mate[0]]["p"] @ u)
    c, e = float(planes[rest[0]]["p"] @ v), float(planes[rest[1]]["p"] @ v)
    wu, wv = b - a, e - c
    if wu <= 1e-6 or wv <= 1e-6:  # the planes face away from each other: a rib, not a cut
        return None
    return u, v, (a + b) / 2, (c + e) / 2, wu, wv, corner


def find_rect_slots(shape) -> list[dict]:
    """Closed rectangular channels in ``shape`` as worker feature dicts (kind ``rect_slot``,
    plus ``rect_slot_alt`` for the other open end of a through cut)."""
    faces, planes, arcs = _nodes(shape)
    if len(faces) > MAX_FACES or len(planes) < 4:
        return []
    adj = _adjacency(faces)
    dirs: dict[tuple, np.ndarray] = {}
    for i, pi in planes.items():
        for j in adj[i]:
            pj = planes.get(j)
            if pj is None or j < i or abs(float(pi["n"] @ pj["n"])) > PARALLEL:
                continue
            d = _canon(_unit(np.cross(pi["n"], pj["n"])))
            dirs[tuple(np.round(d, 4).tolist())] = d
    out: list[dict] = []
    for d in dirs.values():
        nodes = {i for i, p in planes.items() if abs(float(p["n"] @ d)) < PARALLEL}
        nodes |= {
            i
            for i, a in arcs.items()
            if a["concave"] and np.linalg.norm(np.cross(a["d"], d)) < PARALLEL
        }
        seen: set[int] = set()
        for start in sorted(nodes):
            if start in seen:
                continue
            comp, stack = [], [start]
            seen.add(start)
            while stack:
                k = stack.pop()
                comp.append(k)
                for m in adj[k] & nodes:
                    if m not in seen:
                        seen.add(m)
                        stack.append(m)
            if not 4 <= len(comp) <= 8 or any(len(adj[k] & set(comp)) != 2 for k in comp):
                continue
            geo = _ring_geometry(planes, arcs, comp, d)
            if geo is None:
                continue
            out += _feature(faces, planes, adj, comp, d, geo)
    return out


def _feature(faces, planes, adj, comp: list[int], d: np.ndarray, geo) -> list[dict]:
    u, v, cu, cv, wu, wv, corner = geo
    lo, hi = _axial_range(faces, comp, d)
    k_hi, _ = _end(planes, adj, comp, d, hi, +1)
    k_lo, _ = _end(planes, adj, comp, d, lo, -1)
    if k_hi == "floor" and k_lo == "floor":
        return []  # a closed void, not a slot
    width, length = sorted((wu, wv))
    long_dir = _canon(u if wu >= wv else v)
    centre_xy = u * cu + v * cv
    depth = hi - lo
    base = {
        "origin": [float(x) for x in centre_xy + d * (lo + hi) / 2],
        "axis": [float(x) for x in d],
        "radius_mm": float(width / 2),
        "depth_mm": float(depth),
        "length_mm": float(length),
        "direction": [float(x) for x in long_dir],
        "shape": "rect",
        "corner_radius_mm": float(corner),
        "mouth": "none",
    }
    opens = [
        (n, s, sg) for n, s, sg, k in (("hi", hi, -1, k_hi), ("lo", lo, +1, k_lo)) if k == "open"
    ]
    far_kind = {"hi": k_lo, "lo": k_hi}
    views: list[dict] = []
    for rank, (name, s_entry, sign) in enumerate(opens):
        far = far_kind[name]
        views.append(
            {
                **base,
                "kind": "rect_slot" if rank == 0 else "rect_slot_alt",
                "entry": [float(x) for x in centre_xy + d * s_entry],
                "inward": [float(x) for x in d * sign],
                "through": {"open": True, "floor": False}.get(far),
                "hole_depth_mm": float(depth) if far is not None else None,
            }
        )
    if not views:  # no end could be read: width, length, direction and the axis line only
        views.append({**base, "kind": "rect_slot", "through": None})
    return views


def find_spheres(shape) -> list[dict]:
    """Spherical faces as features: ``sphere_pit`` (concave: a dimple) or ``sphere_bump``
    (convex: a dome, a ball end). One feature per distinct sphere (centre, radius, sense), so a
    face split by a seam counts once."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Sphere

    found: dict[tuple, dict] = {}
    for face in shape.faces():
        ad = BRepAdaptor_Surface(face.wrapped, True)
        if ad.GetType() != GeomAbs_Sphere:
            continue
        sph = ad.Sphere()
        loc = sph.Location()
        c = np.array([loc.X(), loc.Y(), loc.Z()])
        mid = face.position_at(0.5, 0.5)
        normal = _vec(face.normal_at(mid))
        concave = float((_vec(mid) - c) @ normal) < 0
        key = (*np.round(c, 2).tolist(), round(float(sph.Radius()), 3), concave)
        if key in found:
            continue
        found[key] = {
            "kind": "sphere_pit" if concave else "sphere_bump",
            "origin": [float(x) for x in c],
            "axis": None,
            "radius_mm": float(sph.Radius()),
            "depth_mm": None,
        }
    return list(found.values())
