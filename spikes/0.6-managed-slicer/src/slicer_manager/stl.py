"""Generate the fixed smoke-test model: an axis-aligned cube as ASCII STL."""

from __future__ import annotations

from pathlib import Path


def write_cube_stl(path: Path, size: float = 20.0) -> Path:
    s = size
    v = [(0, 0, 0), (s, 0, 0), (s, s, 0), (0, s, 0), (0, 0, s), (s, 0, s), (s, s, s), (0, s, s)]
    # outward-facing triangles (counter-clockwise seen from outside)
    quads = [((0, 3, 2, 1), (0, 0, -1)), ((4, 5, 6, 7), (0, 0, 1)), ((0, 1, 5, 4), (0, -1, 0)),
             ((2, 3, 7, 6), (0, 1, 0)), ((1, 2, 6, 5), (1, 0, 0)), ((3, 0, 4, 7), (-1, 0, 0))]
    lines = ["solid cube"]
    for (a, b, c, d), n in quads:
        for tri in ((a, b, c), (a, c, d)):
            lines.append(f"  facet normal {n[0]} {n[1]} {n[2]}\n    outer loop")
            lines += [f"      vertex {v[i][0]} {v[i][1]} {v[i][2]}" for i in tri]
            lines.append("    endloop\n  endfacet")
    lines.append("endsolid cube")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path
