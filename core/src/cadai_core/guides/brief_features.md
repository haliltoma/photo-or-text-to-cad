# Brief features (extends topic `brief`)

Input: line add_input input:{kind:'text', text} or {kind:'image'|'file', path:'/abs/path'}.

## Where a hole is
- hole.position = where the hole AXIS meets the face the hole opens on (mouth face; may be inside the part: a post top at Z=16 under a rim at Z=22). Oblique too: axis meets face, not where the cylinder starts. A chamfer, countersink or rim fillet never moves it.
- hole.mouth {kind chamfer|countersink|counterbore|fillet, diameter Dim (at the surface; counterbore: its bore), depth Dim, angle_deg}. counterbore needs diameter and depth.
- through = the far end leaves the material (free space or a bigger void). Blind = ends in material; give depth (entry to floor).
- Stepped coaxial holes (Ø12 bore into a Ø18 socket): a hole per bore (Ø12 from the top through:true; Ø18 from the socket face blind with depth), or ONE compound hole (position on the socket face, through:true, mouth counterbore).

## Slots and windows
slots[]: {id, shape "oblong" (default, round ends) | "rect" (flat ends), width Dim, length Dim (long side, end to end), position [x,y,z] centre at the entry face, direction [dx,dy,dz] long side, axis, through, depth, mouth}; oblong may give centers [[x,y,z],[x,y,z]]. rect (vent window, pocket): sharp corners unless corner_radius Dim; length >= width. In an inclined or curved wall only width, length, direction are checked; position, depth are "not checked". Also protect a window with a section or void_point. features_exhaustive true: every full round hole is in holes[]; an unlisted one blocks (default: warning). A bore through the whole part counts: {"id":"bore","diameter":{"value":28,"source":"user"},"position":[0,0,40]}.

## Walls and sections
- walls[]: {id, origin [x,y,z] on a surface, direction [dx,dy,dz] into the material, thickness Dim}.
- sections[]: {id, point, normal, area_mm2, tol_rel 0.03}: area of the cut. Protect small fillets, chamfers, pockets with a section or wall across them (radii are not measured).

## Counts, negatives
Dim unit "count" = whole pieces. Positions may be negative; sizes, diameters, thicknesses, depths > 0.

## Example
```json
{"schema_version":1,"title":"Plaka","summary":"60x40x6 mm plaka; bir delik ve bir dikdörtgen yuva.","route":"parametric","placement":{"description":"Plate on Z=0, centred in X and Y"},"parameters":[{"name":"hole_x","label":"Delik X konumu","dim":{"value":-24,"source":"user"}}],"expectations":{"size":[{"value":60,"source":"user"},{"value":40,"source":"user"},{"value":6,"source":"user"}],"bbox_min":[-30,-20,0],"features_exhaustive":true,"holes":[{"id":"h1","diameter":{"value":4.5,"source":"user"},"position":[-24,14,6],"position_from":["hole_x"]}],"slots":[{"id":"s1","shape":"rect","width":{"value":5.5,"source":"user"},"length":{"value":13.5,"source":"user"},"position":[25,0,6],"direction":[0,1,0]}],"solid_points":[[0,0,3]],"void_points":[[-24,14,3]]},"intent":{"purpose":"Bağlantı plakası"}}
```
