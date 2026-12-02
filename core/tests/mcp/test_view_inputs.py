"""``line view`` on what the USER supplied: text, a picture, a model, a drawing. The daemon does the
sandboxed work (tests/daemon/test_preview.py); here: how the answer reaches the model."""

from __future__ import annotations

import base64
import io
from typing import Any

import pytest
from PIL import Image

from cadai_core.mcp import tools
from cadai_core.mcp.errors import DaemonError, ToolError

from . import samples as s

pytestmark = pytest.mark.anyio
RID, AID = s.RID, "a_0123456789abcdef01234567"


def png(w: int, h: int) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (30, 90, 160)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


class FakeDaemon(tools.Backend):
    def __init__(self, kind: str, preview: dict[str, Any] | Exception) -> None:
        self.kind, self.preview, self.calls = kind, preview, []

    async def request(self, method: str, path: str, body: Any | None = None) -> Any:
        self.calls.append(path)
        if path.endswith("/preview"):
            if isinstance(self.preview, Exception):
                raise self.preview
            return self.preview
        return {
            "artifacts": [
                {
                    "id": AID,
                    "kind": self.kind,
                    "path": "inputs/x/a",
                    "sha256": "ab" * 32,
                    "size_bytes": 99,
                    "station": "intake",
                    "attempt": 1,
                    "meta": {"input": True},
                }
            ]
        }


async def view(daemon: FakeDaemon):
    return await tools.call(daemon, "line", {"action": "view", "run_id": RID, "artifact_id": AID})


async def test_an_input_text_comes_back_as_text_with_a_cut_note() -> None:
    p = {
        "kind": "text",
        "name": "input.txt",
        "size_bytes": 99,
        "text": "L braket",
        "truncated": True,
    }
    text, data = await view(FakeDaemon("input_text", p))
    assert "L braket" in text and "[truncated: first 6000 characters]" in text
    assert data["view"] == "text" and data["truncated"] is True


async def test_a_photo_is_shown_with_its_sizes_and_the_no_dimensions_rule() -> None:
    p = {
        "kind": "image",
        "name": "p.jpg",
        "size_bytes": 99,
        "mime": "image/jpeg",
        "data": png(800, 600),
        "width": 800,
        "height": 600,
        "orig_width": 4000,
        "orig_height": 3000,
        "format": "JPEG",
        "frames": 1,
    }
    result = await view(FakeDaemon("input_image", p))
    assert "4000x3000 px JPEG, shown as 800x600 px" in result[0]
    assert "never dimensions" in result[0] and "`inferred`" in result[0]
    assert len(result.images) == 1 and result.images[0].mime == "image/jpeg"
    assert (result.images[0].width, result.images[0].height) == (800, 600)


async def test_an_animation_says_which_frame() -> None:
    p = {
        "kind": "image",
        "name": "a.gif",
        "size_bytes": 9,
        "mime": "image/png",
        "data": png(8, 8),
        "width": 8,
        "height": 8,
        "orig_width": 8,
        "orig_height": 8,
        "format": "GIF",
        "frames": 5,
    }
    assert "first of 5 frames" in (await view(FakeDaemon("input_image", p)))[0]


async def test_a_model_gives_numbers_and_a_contact_sheet() -> None:
    p = {
        "kind": "mesh",
        "name": "part.stl",
        "size_bytes": 9,
        "mime": "image/png",
        "data": png(1092, 700),
        "width": 1092,
        "height": 700,
        "measurements": {
            "size": [40.0, 30.0, 20.0],
            "volume_mm3": 24000.0,
            "watertight": True,
            "solids": 1,
        },
    }
    result = await view(FakeDaemon("input_file", p))
    assert "bounding box 40 x 30 x 20 mm, volume 24000 mm3, watertight, 1 solid(s)" in result[0]
    assert "confirm the scale" in result[0] and len(result.images) == 1


async def test_a_drawing_is_metadata_and_a_plain_note() -> None:
    p = {
        "kind": "unsupported",
        "name": "plan.pdf",
        "size_bytes": 9,
        "note": ".pdf files cannot be viewed yet; only the name and size are known.",
    }
    result = await view(FakeDaemon("input_file", p))
    assert "cannot be viewed yet" in result[0] and not result.images


async def test_an_unreadable_file_is_a_corrective_error_with_the_hint() -> None:
    err = DaemonError(
        422,
        "unreadable",
        "HEIC pictures cannot be opened here",
        "ask the user to add the picture as JPEG or PNG",
    )
    with pytest.raises(ToolError, match=r"HEIC pictures cannot be opened here.*JPEG or PNG"):
        await view(FakeDaemon("input_image", err))


async def test_other_artifacts_never_ask_for_a_preview() -> None:
    d = FakeDaemon("stl", {})
    await view(d)
    assert not any(c.endswith("/preview") for c in d.calls)
