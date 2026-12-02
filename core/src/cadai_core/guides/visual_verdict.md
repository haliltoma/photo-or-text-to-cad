# Visual verdict: how to look and what to submit

The line renders the built model. You judge the pictures against a checklist derived from the brief.

## Look
- The request lists the sheets, the item ids and ONE checklist artifact: `line {action:'view', run_id, artifact_id}` on it first. It gives per id what to look for, where (`s1:bottom` = sheet 1, view `bottom`) and where each feature sits (opening point, axis). Nothing in it is cut.
- Sheets hold at most four views (iso, top, `axis h2` = down a hole axis, `cut h2` = a close section through it) with an XYZ triad, a green Z=0 outline, sizes in mm.
- Look at EVERY sheet; compare with the checklist, not with what you remember building.
- A blind hole's depth shows only in a `cut` view: its item names that view first. `holes_radial_z` = holes square to Z aimed at it; `holes_oblique` = truly slanted.
- `other_features` (when present) quotes the brief sentence about features no structured item covers (dimples, ribs, posts): say what you see; `ok:false` if it differs from the sentence or the count it names.

## Submit
`line submit`, station `visual_verify`, work_id `visual_verdict`, content = JSON:
```json
{"render_id": "rv_0123456789",
 "matches": true,
 "items": [{"item": "shape", "ok": true, "note": "L profile, wing on the left"},
           {"item": "hole_count", "ok": false, "note": "I see 3 holes, expected 4"}],
 "issues": [{"what": "wing hole missing", "where": "wing, upper half", "severity": "blocking"}]}
```
- `render_id` is the one in the request; an older one is asked for again.
- `items`: one entry per checklist id. A missing id is NOT CHECKED and blocks the gate; extra ids are ignored.
- `ok` is true only for what you see clearly; `note` says what you saw (always when `ok` is false).
- `issues`: `blocking` = the part is wrong or unusable (missing feature, wrong side, floating piece); `minor` = cosmetic.
- `matches`: does this look like what the user asked for?

## Unseen
If the named view does not show the feature, answer `"ok": "unseen"` (never guess). It is NOT a failure: the line draws follow-up sheets (down each axis, a close cut) and asks again (`work_id` `visual_followup`, only those items, the `render_id` it names). Unseen twice: not a failure; the item drops only if the numeric gate measured that feature, else the user decides. General items cannot be unseen; mm are checked numerically.

## Honesty rule
If unsure, answer `ok: false` and say why. A false alarm costs a retry, a false pass ships a wrong part.

## After a failure
- A verdict the line already judged (broken JSON, failed gate) is spent: `line retry` or `rerun station=visual_verify` asks again; submit a NEW verdict.
- A feature you cannot see: report `unseen`, do not change the model. If the model is really wrong, fix the source (`line submit` station `build`, work_id `model_source`), then `line rerun station=build`. After two failed visual checks the line asks the USER whether to go on; do not get around that.
