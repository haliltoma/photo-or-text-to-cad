# DesignBrief guide

Submit ONE JSON object, no prose: line {action:'submit', station:'analysis', work_id:'design_brief', content}. mm, deg, Z up. Walls, slots, countersinks, counts: topic `brief_features`.

## Fields
- schema_version 1; title; summary (2-3 sentences, every feature); route "parametric"; placement.description.
- parameters[]: {name, label, dim}: PARAMS[name].
- expectations: size [Dim x3 = X,Y,Z]; bbox_min [x,y,z]; volume_mm3; solids; holes[]; slots[]; solid_points[]; void_points[]; sections[]; walls[]; min_wall_mm; features_exhaustive.
- hole: {id, diameter Dim, position [x,y,z] = where the axis meets the face the hole OPENS on (e.g. a post top), position_from [parameter names], axis (default [0,0,-1], into the material), through, depth Dim (blind), mouth}
- Dim: {value, tol (0.2), unit mm|deg|count, source, critical, note}
- intent: {purpose, load, fit none|clearance|snap|press, mates_with, material_hint, ...}; assumptions[]; open_questions[] {id, text, options[], unit} block the line.

## source
- user: ONLY a number the user wrote (4,5 / 4.5 mm / Ø4,5). One not in their text, or computed by you (27.8 x 2), is asked again: mark it `derived`. standard: a named standard.
- inferred: your estimate (image, sketch, context); the user confirms critical ones; never label a guess "user". A position or size the user did NOT give is an `inferred` parameter: name it in position_from; update points and volume.

## Inputs (photos, drawings, files)
- Look first: line {action:'view', artifact_id}. A photo gives shape and proportions, NEVER dimensions: every size read off it is `inferred`; ask for one reference length. Mesh unit: mm.

## Placement and expectations
- bbox_min makes positions absolute; without it they go unchecked.
- Every hole: a void_point on its axis inside it, plus a solid_point in material; points >= 0.5 mm from surfaces, inside bbox_min .. bbox_min+size. tol 0.2.
- The summary must not outrun the numbers: every feature it names (hole, slot, pocket, thread, hollow/shell) needs its expectation (holes[], slots[], void_points, sections, walls), else the gate stops. Never only outer sizes: add volume_mm3 (a solid block too) or a point, hole or section.
- The user's card says what is measured and what is NOT. features_exhaustive true: holes[]+slots[] list every full hole.

## Example
```json
{"schema_version":1,"title":"Plaka 40x20x5","summary":"40x20x5 mm plaka, iki adet 4,5 mm delik.","route":"parametric","placement":{"description":"Z=0 plate, min corner at the origin"},"expectations":{"size":[{"value":40,"source":"user"},{"value":20,"source":"user"},{"value":5,"source":"user"}],"bbox_min":[0,0,0],"volume_mm3":3840.96,"holes":[{"id":"h1","diameter":{"value":4.5,"source":"user"},"position":[8,10,5]},{"id":"h2","diameter":{"value":4.5,"source":"user"},"position":[32,10,5]}],"solid_points":[[20,10,2.5]],"void_points":[[8,10,2.5],[32,10,2.5]],"features_exhaustive":true},"intent":{"purpose":"Duvara vidalanan plaka"}}
```
