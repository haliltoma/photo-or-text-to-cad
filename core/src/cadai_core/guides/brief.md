# DesignBrief guide

Submit ONE JSON object, no prose: line {action:'submit', station:'analysis', work_id:'design_brief', content}. Unknown fields are rejected. mm, deg, Z up. More (walls, slots, countersinks, counts): topic `brief_features`.

## Fields
- schema_version 1; title; summary (2-3 sentences, user's language, every feature); route "parametric"
- placement.description: where the part sits.
- parameters[]: {name snake_case, label, dim}; read as PARAMS[name].
- expectations: size [Dim x3 = X,Y,Z]; bbox_min [x,y,z]; volume_mm3; solids; holes[]; slots[]; solid_points[]; void_points[]; sections[]; walls[]; min_wall_mm; features_exhaustive.
- hole: {id, diameter Dim, position [x,y,z] = where the axis meets the face the hole OPENS on (outer or inner, e.g. a post top), position_from [parameter names], axis (default [0,0,-1], into the material), through, depth Dim (blind only), mouth}
- Dim: {value, tol (0.2), unit mm|deg|count, source, confirmed, critical (true), note}
- intent: {purpose, load, fit none|clearance|snap|press, mates_with, material_hint, appearance_matters, orientation_notes}
- assumptions[]; open_questions[] {id, text, options[], unit}: they block the line.

## source
- user: stated by the user. standard: a named standard (say which in note). derived: computed.
- inferred: your estimate (image, sketch, context); the user confirms critical ones. Never label a guess "user".
- A position or size the user did NOT give is an `inferred` parameter; name it in position_from of dependent positions and update points and volume with it.

## Inputs (photos, drawings, files)
- Look first: line {action:'view', artifact_id}: a photo comes back as a picture, an STL/STEP as measurements and a contact sheet; SVG/DXF/PDF cannot be viewed.
- A photo gives shape and proportions, NEVER dimensions: every size read off it is `inferred`; ask for one reference length. A mesh has no unit: read as mm, say so.

## Placement and expectations
- bbox_min makes positions absolute; without it nothing is checked.
- Every hole: a void_point on its axis inside it, plus a solid_point in material; points >= 0.5 mm from surfaces, inside bbox_min .. bbox_min+size.
- tol 0.2 (default), 0.1 only for named fits. volume_mm3 if computable.

## Example (plate, two holes)
```json
{"schema_version":1,"title":"Plaka 40x20x5, iki delikli","summary":"40x20x5 mm plaka, X ekseninde 8 ve 32 mm konumlarında iki adet 4,5 mm delik.","route":"parametric","placement":{"description":"Plate on Z=0, min corner at the origin, long side along X"},"expectations":{"size":[{"value":40,"source":"user"},{"value":20,"source":"user"},{"value":5,"source":"user"}],"bbox_min":[0,0,0],"volume_mm3":3840.96,"holes":[{"id":"h1","diameter":{"value":4.5,"source":"user"},"position":[8,10,5]},{"id":"h2","diameter":{"value":4.5,"source":"user"},"position":[32,10,5]}],"solid_points":[[20,10,2.5]],"void_points":[[8,10,2.5],[32,10,2.5]]},"intent":{"purpose":"M4 vidalarla duvara tutturulan düz plaka"}}
```
