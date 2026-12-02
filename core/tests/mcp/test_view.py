"""`project guide`, `line view` and `line artifacts`: handlers against a fake daemon."""

from __future__ import annotations

import io
from typing import Any

import pytest
from PIL import Image

from cadai_core.mcp import guides, tools
from cadai_core.mcp.errors import ToolError
from cadai_core.mcp.images import MAX_SIDE_PX, fit_png

from . import samples as s

pytestmark = pytest.mark.anyio
RID = s.RID
AID = "a_0123456789abcdef01234567"


def png(width: int, height: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (30, 90, 160)).save(buf, "PNG")
    return buf.getvalue()


def art(kind: str, aid: str = AID, **over: Any) -> dict[str, Any]:
    base = {
        "id": aid,
        "kind": kind,
        "path": f"stations/03-build/attempt-1/x.{kind}",
        "sha256": "ab" * 32,
        "size_bytes": 1234,
        "station": "build",
        "attempt": 1,
        "meta": {},
    }
    return base | over


class FakeDaemon(tools.Backend):
    def __init__(self, artifacts: list[dict[str, Any]], files: dict[str, bytes] | None = None):
        self.artifacts = artifacts
        self.files = files or {}
        self.calls: list[str] = []

    async def request(self, method: str, path: str, body: Any | None = None) -> Any:
        self.calls.append(f"{method} {path}")
        assert path.startswith(f"/v1/runs/{RID}/artifacts")
        wanted = dict(p.split("=") for p in path.partition("?")[2].split("&") if p)
        items = [
            a
            for a in self.artifacts
            if wanted.get("kind") in (None, a["kind"])
            and wanted.get("station") in (None, a["station"])
        ]
        return {"artifacts": items}

    async def request_bytes(self, path: str) -> bytes:
        self.calls.append(f"GET {path}")
        return self.files[path.split("/")[-2]]


async def call(daemon: FakeDaemon, tool: str, **args: Any):
    return await tools.call(daemon, tool, args)


# --------------------------------------------------------------------------- guide


@pytest.mark.parametrize("topic", ["model_source", "visual_verdict", "workflow", "brief"])
async def test_guide_returns_the_text_of_each_topic(topic: str) -> None:
    text, data = await call(FakeDaemon([]), "project", action="guide", topic=topic)
    assert data["topic"] == topic
    if guides.read_guide(topic) is None:  # brief.md belongs to another part of the build
        assert "not available yet" in text and data["available"] is False
    else:
        assert text == guides.read_guide(topic) and len(text) <= 3000
        assert data["chars"] == len(text)


async def test_a_guide_that_does_not_exist_yet_says_so_and_lists_the_others(monkeypatch) -> None:
    monkeypatch.setattr(tools, "read_guide", lambda t: None if t == "brief" else f"guide {t}")
    text, data = await call(FakeDaemon([]), "project", action="guide", topic="brief")
    assert text.startswith("The 'brief' guide is not available yet")
    assert "model_source, printing, visual_verdict, workflow" in text and data["available"] is False


def test_guide_arguments_are_validated_with_a_working_example() -> None:
    with pytest.raises(ToolError, match="project.guide needs 'topic'"):
        tools.validate("project", {"action": "guide"})
    with pytest.raises(
        ToolError, match=r"'topic' must be one of: brief, brief_features, model_source.*Example"
    ):
        tools.validate("project", {"action": "guide", "topic": "poems"})
    assert tools.validate("project", {"action": "guide", "topic": "workflow"}) == {
        "action": "guide",
        "topic": "workflow",
    }


# --------------------------------------------------------------------------- view


async def test_a_render_comes_back_as_a_png_with_one_line_of_text() -> None:
    daemon = FakeDaemon([art("render", meta={"sheet": "overview"})], {AID: png(900, 600)})
    result = await call(daemon, "line", action="view", run_id=RID, artifact_id=AID)
    text, data = result
    assert "\n" not in text and "900x600 px PNG" in text and "overview sheet" in text
    assert len(result.images) == 1 and result.images[0].png.startswith(b"\x89PNG")
    assert (data["width"], data["height"]) == (900, 600) and "path" in data


async def test_a_big_render_is_shrunk_to_the_vision_limit() -> None:
    daemon = FakeDaemon([art("render")], {AID: png(2400, 1200)})
    result = await call(daemon, "line", action="view", run_id=RID, artifact_id=AID)
    image = result.images[0]
    shown = Image.open(io.BytesIO(image.png))
    assert shown.size == (MAX_SIDE_PX, 546) == (image.width, image.height)
    assert "1092x546 px" in result[0]


def test_fit_png_never_enlarges_and_refuses_other_formats() -> None:
    small = png(300, 200)
    assert fit_png(small) == (small, 300, 200)
    with pytest.raises(ToolError, match="not a PNG"):
        fit_png(b"GIF89a....")
    with pytest.raises(ToolError, match="could not be read"):
        fit_png(b"\x89PNG\r\n\x1a\n" + b"garbage")


@pytest.mark.parametrize("kind", ["report", "design_brief", "cad_source", "log"])
async def test_text_artifacts_come_back_as_text(kind: str) -> None:
    daemon = FakeDaemon([art(kind)], {AID: "ölçü: 40,00 mm\n".encode()})
    result = await call(daemon, "line", action="view", run_id=RID, artifact_id=AID)
    assert "ölçü: 40,00 mm" in result[0] and not result.images
    assert result[1]["truncated"] is False and "chars" in result[1]


async def test_long_text_is_cut_at_6000_characters_with_a_note() -> None:
    daemon = FakeDaemon([art("report")], {AID: ("x" * 6000 + "TAIL" * 1000).encode()})
    text, data = await call(daemon, "line", action="view", run_id=RID, artifact_id=AID)
    assert "TAIL" not in text and "x" * 6000 in text
    assert "[truncated: first 6000 of 10000 characters" in text
    assert data["truncated"] is True and data["chars"] == 6000


@pytest.mark.parametrize("kind", ["stl", "step", "glb", "gcode", "submission"])
async def test_other_kinds_give_metadata_never_bytes(kind: str) -> None:
    daemon = FakeDaemon([art(kind)], {})
    result = await call(daemon, "line", action="view", run_id=RID, artifact_id=AID)
    assert not result.images and "sha256 abababababababab" in result[0]
    assert "1234 bytes" in result[0] and f"x.{kind}" in result[0]
    assert not any(c.startswith("GET") and "content" in c for c in daemon.calls)


async def test_an_unknown_artifact_is_a_corrective_error() -> None:
    with pytest.raises(ToolError, match=r"no artifact a_0123.*line artifacts.*Example"):
        await call(
            FakeDaemon([art("render", "a_other")]),
            "line",
            action="view",
            run_id=RID,
            artifact_id=AID,
        )


def test_view_arguments_are_validated() -> None:
    with pytest.raises(ToolError, match="line.view needs 'artifact_id'"):
        tools.validate("line", {"action": "view", "run_id": RID})
    with pytest.raises(ToolError, match="'artifact_id' must be an id"):
        tools.validate("line", {"action": "view", "run_id": RID, "artifact_id": "../x"})


# --------------------------------------------------------------------------- artifacts


async def test_artifacts_lists_one_line_each_for_current_ones() -> None:
    items = [art("stl", f"a_{i:024x}", size_bytes=100 + i) for i in range(3)]
    daemon = FakeDaemon(items)
    text, data = await call(daemon, "line", action="artifacts", run_id=RID)
    assert daemon.calls == [f"GET /v1/runs/{RID}/artifacts?current=true"]
    lines = text.splitlines()
    assert lines[0] == "3 current artifacts:" and lines[1] == f"a_{0:024x} stl build 100 B"
    assert data["total"] == 3 and data["artifacts"][2]["size_bytes"] == 102


async def test_artifacts_filters_by_station_and_kind_and_caps_the_list() -> None:
    items = [art("render", f"a_{i:024x}", station="visual_verify") for i in range(50)]
    daemon = FakeDaemon(items + [art("stl", "a_" + "f" * 24)])
    text, data = await call(
        daemon, "line", action="artifacts", run_id=RID, station="visual_verify", kind="render"
    )
    assert daemon.calls[0].endswith("?current=true&station=visual_verify&kind=render")
    assert "(+10 more: narrow with station or kind)" in text and data["total"] == 50
    assert len(data["artifacts"]) == 40
    empty, _ = await call(FakeDaemon([]), "line", action="artifacts", run_id=RID)
    assert empty.startswith("No current artifacts match")


def test_artifacts_kind_is_validated() -> None:
    with pytest.raises(ToolError, match="'kind' must be one of: input_text"):
        tools.validate("line", {"action": "artifacts", "run_id": RID, "kind": "photo"})
