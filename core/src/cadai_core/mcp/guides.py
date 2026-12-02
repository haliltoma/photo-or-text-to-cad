"""The authoring guides served by ``project guide`` (text files in ``cadai_core/guides``)."""

from __future__ import annotations

from importlib import resources

GUIDE_TOPICS = ("brief", "brief_features", "model_source", "printing", "visual_verdict", "workflow")


def read_guide(topic: str) -> str | None:
    """The guide text, or None while that guide does not exist yet."""
    if topic not in GUIDE_TOPICS:
        raise ValueError(f"unknown guide topic {topic!r}")
    path = resources.files("cadai_core").joinpath("guides", f"{topic}.md")
    try:
        return path.read_text(encoding="utf-8")
    except (FileNotFoundError, OSError):
        return None
