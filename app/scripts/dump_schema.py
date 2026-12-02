"""Dump the JSON Schema of the daemon's wire models (core/src/cadai_core/contracts.py).

Run with the core environment's python; prints deterministic JSON on stdout.
The TypeScript types in src/shared/contracts.gen.ts are generated from this output.
"""

from __future__ import annotations

import json

from cadai_core import contracts, printing
from cadai_core.slicer.manager import SlicerStatus
from cadai_core.stations._print_io import SliceDoc

# Models that cross the wire (HTTP bodies and SSE events). Order is the output order.
WIRE_MODELS = (
    contracts.Project,
    contracts.Run,
    contracts.Event,
    contracts.Artifact,
    contracts.Check,
    contracts.GateResult,
    contracts.Question,
    contracts.AttemptRecord,
    contracts.StationState,
    # Phase 3 (printing): the documents the print stations write (printability.json, slice.json,
    # feedback.json), the print setup the app saves, and the slicer status of /v1/print/status.
    printing.PrintSetup,
    printing.Calibration,
    printing.PrintabilityReport,
    printing.FeedbackReport,
    SliceDoc,
    SlicerStatus,
)


def _normalise(schema: dict) -> None:
    """The daemon always serialises whole models: every property is present, defaults included."""
    props = schema.get("properties")
    if props:
        schema["required"] = sorted(props)
        for prop in props.values():
            prop.pop("default", None)


def build() -> dict:
    defs: dict = {}
    for model in WIRE_MODELS:
        schema = model.model_json_schema(mode="serialization", ref_template="#/$defs/{model}")
        defs.update(schema.pop("$defs", {}))
        defs[model.__name__] = schema
    for schema in defs.values():
        _normalise(schema)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "CadaiWireContracts",
        "description": "Generated from cadai_core.contracts by app/scripts/dump_schema.py",
        "$defs": dict(sorted(defs.items())),
    }


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, sort_keys=True, ensure_ascii=False))
