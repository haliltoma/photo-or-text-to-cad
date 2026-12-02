"""Small readers shared by the BUILD..DELIVER stations: the design brief from its artifact.

ANALYSIS stores the brief as a DESIGN_BRIEF artifact (``brief.json``, the JSON of
``cadai_core.brief.DesignBrief``). The reading logic is kept here, in one place, so that it
can be replaced by ``stations.analysis.load_brief`` without touching the stations.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from pydantic import ValidationError

from cadai_core.brief import DesignBrief
from cadai_core.contracts import Artifact, ArtifactKind, StationId
from cadai_core.line.api import StationContext


class UpstreamError(RuntimeError):
    """An upstream artifact the station needs is missing or unreadable.

    The line never reaches a station in this state (R1), so this is a bug or a damaged run;
    the engine records it as a crashed attempt (R7) with this message.
    """


def brief_artifact(ctx: StationContext) -> Artifact:
    found = ctx.artifacts(ArtifactKind.DESIGN_BRIEF, station=StationId.ANALYSIS)
    if not found:
        raise UpstreamError("no design brief artifact from the analysis station")
    return found[-1]


def load_brief(ctx: StationContext) -> DesignBrief:
    art = brief_artifact(ctx)
    try:
        return DesignBrief.model_validate_json(ctx.artifact_path(art).read_text("utf-8"))
    except (OSError, ValueError, ValidationError) as exc:
        raise UpstreamError(f"design brief artifact {art.id} is unreadable: {exc}") from exc


def brief_params(brief: DesignBrief) -> dict[str, float]:
    """The values the model source is built with: ``PARAMS[name]`` for every brief parameter."""
    return {p.name: p.dim.value for p in brief.parameters}


def read_json(ctx: StationContext, art: Artifact) -> Mapping:
    try:
        data = json.loads(ctx.artifact_path(art).read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise UpstreamError(f"artifact {art.id} is unreadable: {exc}") from exc
    if not isinstance(data, dict):
        raise UpstreamError(f"artifact {art.id} is not a JSON object")
    return data
