# Printing: setup, printability, slicing, feedback

Stations 8 to 10 turn the verified STL into G-code that was checked against the printer's own profiles. The printer is never assumed: it comes from slicer profiles the USER chose.

## Print setup (station printability asks for it)
1. The run waits for your work `print_setup`: it means no setup exists (or the user asked for another). ASK THE USER: printer model and nozzle, filament (type or brand), quality (layer height), bed plate. Do not guess.
2. `project printers kind=machine name="<model>"`, then `kind=filament name="PLA" machine=<vendor/name>` and `kind=process name="0.20" machine=<vendor/name>`: only profiles that fit that printer are listed. Ids are `vendor/name`. `[compatibility unknown]`: the slicer decides.
3. `project print_setup machine=... filament=... process=...` PROPOSES it (bed_type is taken from the printer unless you pass one). Then `line advance`.
4. The user sees a card (printer, nozzle, bed, filament, process, layer, plate, temperatures, warnings) and confirms it in EVERY run. It is a DECISION: the user answers it in the app, you cannot (`line answer` is refused); show it, tell them in one sentence, then STOP (never poll). Plate unclear? The card asks. If they reply in their own words, you are asked again: search, propose, advance.

## What you cannot do
- Confirm a setup, accept a failed check, record calibration as measured.
- Change a slicer setting outside the allowed set: the line applies settings itself and says which and why.

## When printability stops (blocking checks)
Read `fix_station`: build_volume does not fit: ask the user to shrink it (`rerun analysis`) or choose a bigger printer (new `print_setup`, then `rerun printability`). Thin wall, small feature, small hole, floating part, tipping: fix the model (`rerun build`). Layer height: new setup. No slicer: the user installs it in the app (Settings). Warnings (also odd temperatures for the material) do not stop the line: tell the user.
Orientation: if two orientations score alike (or the user left an orientation note) the user is asked once; answer with the option.

## Slice and verify
A verify mismatch (temperature, layer height, support) stops the line and cannot be waived: that G-code would print wrong. Read the expected and measured values; `rerun slice`, and if it persists `rerun printability` with a corrected setup.

## Feedback question
After slicing the user may get ONE question: time, filament, support share and numbered suggestions measured on this slice. Show it whole. The user decides in the app: "Böyle bas", "Önerileri uygula: 1, 3", "Durdur" (or free text: then you act on their words). After "uygula" the gate stays on purpose: `line rerun station=<fix_station>`: setting -> slice, orientation -> printability, design -> build (change the model source as the hint says, `line submit`, then rerun build). The same suggestion is never applied twice; after three rounds only "Böyle bas"/"Durdur" remain.
