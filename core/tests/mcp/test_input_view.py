"""The AI looks at what the user dropped in the app: a photo, a model, a text; through the real
stack (stdio MCP client -> MCP server -> daemon -> sandboxed workers)."""

from __future__ import annotations

import base64
import io
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import pytest
import trimesh
from PIL import Image

from .conftest import Mcp
from .real_parts import say

Connect = Callable[..., AbstractAsyncContextManager[Mcp]]
pytestmark = pytest.mark.anyio


def tokens(w: int, h: int) -> int:
    """The vision cost of a picture: about width x height / 750 tokens (docs/research/06 s.2)."""
    return round(w * h / 750)


def size_of(image: tuple[str, str]) -> tuple[int, int]:
    return Image.open(io.BytesIO(base64.b64decode(image[0]))).size


async def test_the_ai_sees_the_photo_the_model_and_the_text_the_user_added(
    connect: Connect, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    src.mkdir()
    photo = src / "bracket.png"
    Image.new("RGB", (3000, 2000), (180, 90, 30)).save(photo)
    stl = src / "part.stl"
    trimesh.creation.box((40, 30, 20)).export(stl)
    async with connect(f"--daemon-arg=--allowed-input-dir={tmp_path}") as mcp:
        created = await say(mcp, "project", action="create", name="inputs")
        run = await say(mcp, "project", action="new_run", project_id=created.data["id"])
        rid = run.data["run_id"]
        for inp in (
            {"kind": "text", "text": "L braket, 40 mm genişliğinde"},
            {"kind": "image", "path": str(photo)},
            {"kind": "file", "path": str(stl)},
        ):
            await say(mcp, "line", action="add_input", run_id=rid, input=inp)
        listing = await say(mcp, "line", action="artifacts", run_id=rid)
        ids = {a["kind"]: a["id"] for a in listing.data["artifacts"]}
        assert {"input_text", "input_image", "input_file"} <= set(ids)

        text = await say(mcp, "line", action="view", run_id=rid, artifact_id=ids["input_text"])
        assert "L braket, 40 mm genişliğinde" in text.text and not text.images

        img = await say(mcp, "line", action="view", run_id=rid, artifact_id=ids["input_image"])
        assert len(img.images) == 1
        w, h = size_of(img.images[0])
        assert max(w, h) <= 1092 and (w, h) == (1092, 728)
        assert "3000x2000 px PNG, shown as 1092x728 px" in img.text
        assert "never dimensions" in img.text and img.images[0][1] == "image/png"

        mesh = await say(mcp, "line", action="view", run_id=rid, artifact_id=ids["input_file"])
        mw, mh = size_of(mesh.images[0])
        assert max(mw, mh) <= 1092
        assert "bounding box" in mesh.text and "watertight" in mesh.text
        assert "40 x 30 x 20 mm" in mesh.text or "20 x 30 x 40 mm" in mesh.text

        print(
            f"\n[input view sizes] photo: {w}x{h} px (~{tokens(w, h)} tokens, text {len(img.text)} "
            f"chars); model: contact sheet {mw}x{mh} px (~{tokens(mw, mh)} tokens, text "
            f"{len(mesh.text)} chars); text input: {len(text.text)} chars"
        )

        # the analysis station tells the AI to look, and about photos
        await say(mcp, "line", action="advance", run_id=rid)
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=60, detail="full")
        work = state.data["blocking"]["work"][0]
        assert work["kind"] == "design_brief" and len(work["instructions"]) <= 1200
        assert "Look at each input with line view" in work["instructions"]
        assert (
            "a photo shows shape and proportions, never dimensions" in work["instructions"].lower()
        )
        assert "is `inferred`" in work["instructions"]
        brief = await say(mcp, "project", action="guide", topic="brief")
        assert "NEVER dimensions" in brief.text and "line {action:'view'" in brief.text


async def test_a_heic_or_a_spoofed_picture_is_refused_with_what_to_do(
    connect: Connect, tmp_path: Path
) -> None:
    heic = tmp_path / "p.heic"
    heic.write_bytes(b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1" + b"\x00" * 64)
    fake = tmp_path / "fake.png"
    fake.write_bytes(b"%PDF-1.4 not a picture")
    async with connect(f"--daemon-arg=--allowed-input-dir={tmp_path}") as mcp:
        created = await say(mcp, "project", action="create", name="bad inputs")
        rid = (await say(mcp, "project", action="new_run", project_id=created.data["id"])).data[
            "run_id"
        ]
        spoof = await mcp.call(
            "line", action="add_input", run_id=rid, input={"kind": "image", "path": str(fake)}
        )
        assert spoof.is_error
        await say(
            mcp, "line", action="add_input", run_id=rid, input={"kind": "image", "path": str(heic)}
        )
        listing = await say(mcp, "line", action="artifacts", run_id=rid)
        aid = listing.data["artifacts"][0]["id"]
        seen = await mcp.call("line", action="view", run_id=rid, artifact_id=aid)
        assert seen.is_error and "HEIC" in seen.text and "JPEG or PNG" in seen.text
        # the server is alive afterwards
        assert not (await mcp.call("project", action="list")).is_error


async def test_the_ai_may_only_name_files_in_document_folders_or_allowed_ones(
    connect: Connect, tmp_path: Path
) -> None:
    """The review's probe through the real stack: a path the user never offered is refused with
    the way forward (drag the file into the app); an allowed folder works."""
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "config.json"
    secret.write_text('{"auths": {}}')
    mine = tmp_path / "mine"
    mine.mkdir()
    ok = mine / "part.stl"
    trimesh.creation.box((10, 10, 10)).export(ok)
    async with connect(f"--daemon-arg=--allowed-input-dir={mine}") as mcp:
        created = await say(mcp, "project", action="create", name="policy")
        rid = (await say(mcp, "project", action="new_run", project_id=created.data["id"])).data[
            "run_id"
        ]
        refused = await mcp.call(
            "line", action="add_input", run_id=rid, input={"kind": "file", "path": str(secret)}
        )
        assert refused.is_error and "drag the file into the app" in refused.text
        await say(mcp, "line", action="add_input", run_id=rid, input={"kind": "file", "path": str(ok)})
        listing = await say(mcp, "line", action="artifacts", run_id=rid)
        assert [a["kind"] for a in listing.data["artifacts"]] == ["input_file"]
