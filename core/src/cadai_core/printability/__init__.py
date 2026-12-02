"""Printability analysis (phase 3): measure a model against the chosen printer/material/process.

Public surface: ``analyze`` (the measurement), ``summarize`` (the one text the AI and the user
both read), ``overhang_faces`` / ``thin_wall_regions`` (heat-map data) and the threshold table.
See README.md for every method, its accuracy and its blind spots.
"""

from cadai_core.printability.heat import overhang_faces, thin_wall_regions
from cadai_core.printability.report import analyze, summarize, verdict
from cadai_core.printability.thresholds import THRESHOLDS, WEIGHTS

__all__ = [
    "THRESHOLDS",
    "WEIGHTS",
    "analyze",
    "overhang_faces",
    "summarize",
    "thin_wall_regions",
    "verdict",
]
