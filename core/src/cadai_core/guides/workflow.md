# Workflow: from a request to files, end to end

Two tools: `project` (projects, runs, guides, printer profiles, print setup) and `line` (drive one run). Millimetres.

## Steps
1. `project create` (name) then `project new_run`: you get a `run_id`.
2. `line add_input` with `input`: `{kind:"text",text:"..."}` for the request, `{kind:"image"|"file",path:"/absolute/path"}` for a photo or file. Add all inputs before the first advance.
3. `line advance`, then `line wait` (it returns when the run stops; do not poll). The summary says what blocks and the exact next call.

## What each stop means
- waiting for the user (questions): give each question to the user in FULL, exactly as shown (keep its lines, do not summarize or guess). Then `line answer` with their words (info questions). The user may also answer in the app; `line wait` then shows the progress. `answer` runs the line itself: no `advance` after it, and none after a `submit` made while the run waits for the user.
  - If the reply changes a value (not a plain yes), the summary comes back to you: update every position, point and the dependent volume, resubmit; the user approves again.
  - DECISION questions (summary, print setup, feedback, visual review) are the user's: they answer in the app (`answer` is refused). Tell them in one sentence, then STOP; never poll.
- waiting for YOUR work: do it yourself, `line submit` each item, then `line advance`.
  - `design_brief` (analysis): read `project guide topic=brief` first.
  - `model_source` (build): read `project guide topic=model_source` first.
  - `visual_verdict` (visual_verify): look with `line view`, read `topic=visual_verdict`.
  - `print_setup` (printability): nothing to submit; ask the user, `project printers`, `project print_setup`, then `advance` (`topic=printing`).
- halted (a gate failed): read the blocking checks. Each has a message, a fix hint and `fix_station`. Fix the cause, `line submit` the corrected work, then `line rerun station=<fix_station>`. Use `line retry` only when nothing upstream changed.
- the numeric gate halted and the cause may be the SUMMARY, not the model (a number or hole the user never asked for)? Then send analysis a new `design_brief` (`line submit`, station=analysis) and `line rerun station=analysis`; fix the model only when the summary is right.
- completed: tell the user the result and where `deliverables/` is (`line artifacts`, `line view`).

## Rules that never bend
- Only the USER can accept a failed check (if `waivable`, say so and wait) or confirm a print setup; never work around a gate or resubmit a softer verdict.
- A skipped station is shown as skipped; never report it as done.
- A work request already shown reads `(same request as before)` in `status`/`wait`; `detail=full` prints it again. `submit` answers in one line.
- `submit` never moves the line. After submitting, call `advance` (waiting) or `rerun` (halted).
- `line artifacts` lists ids; `line view` reads a report, the brief or the source.
