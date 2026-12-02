# Model source contract (build123d, mm, Z up)

You write ONE Python script. The backend runs it in a sandbox, then exports STEP, STL and GLB itself.

## Rules
1. `from build123d import *`. Units are millimetres, Z is up, right-handed.
2. A top-level literal `PARAMS = {"name": value, ...}` holds the brief's parameter names (extra names are fine). The line overrides the values with the brief's numbers, so build ALL geometry from `PARAMS[...]`; never copy a number.
3. Leave the finished Part, Solid or Compound in a variable named `result` (from a `BuildPart` use `.part`). Positive volume; the number of separate bodies must match the brief.
4. Place the part exactly as the brief's placement says: absolute positions are measured.
5. No file writing, no `export_*`, no `show`, no network, no subprocess. The sandbox blocks them and the build fails.

## How to work
- Compute the numbers first: hole centres, expected volume, bounding box. Keep them as comments, then build, then compare.
- Build big to small: base solids, unions, then cuts last. Fillet outer edges before shelling.
- A hole is a boolean cut: a `Cylinder` longer than the wall, centred on the hole position.
- `Box` and `Cylinder` are centred by default; use `align=(Align.MIN, Align.MIN, Align.MIN)` to sit on the origin.

## build123d traps seen in practice
- `Hole()` descends from the current `Locations` Z. On Plane.XZ / YZ local y is world Z and the normal is -Y / +X. Prefer `Pos(...) * Rot(...) * Cylinder(...)` cuts.
- `BuildLine(Plane.XZ)` does not return the 2-tuple points you expect: draw on XY, then `wire().rotate(Axis.X, 90)`.
- `path.wire` is a method: `path.wire()`.
- A rotated `Sphere` in a boolean can leave an open mesh when its pole lies in the cut. Use `Solid.make_sphere(r, Plane.YZ, -90, 90, 360)`.
- Zero-area triangles at sphere poles are removed automatically on export. A solid that cuts through itself or has zero thickness still fails the build gate; the error names the place.
- `add()` is deprecated; use `insert`.
- Select edges for `fillet` by position (`filter_by`, `sort_by`) and assert how many you got.

## Example: L bracket, base 40x30x3, wing 3x30x40, two 5 mm holes in the base
```python
from build123d import *

PARAMS = {"base": 40.0, "depth": 30.0, "height": 40.0, "t": 3.0, "hole_d": 5.0}
P = PARAMS
MIN3 = (Align.MIN, Align.MIN, Align.MIN)
part = Box(P["base"], P["depth"], P["t"], align=MIN3) + Box(P["t"], P["depth"], P["height"], align=MIN3)
for y in (8, P["depth"] - 8):  # holes through the base at x=25
    part -= Pos(25, y, -1) * Cylinder(P["hole_d"] / 2, P["t"] + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
result = part
```
If the build fails, the error text and line come back with a fix hint. Fix the source, `line submit` it again, then `line rerun station=build`.
