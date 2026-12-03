"""What the AI sees of a file the USER supplied (``GET .../artifacts/{aid}/preview``).

The model cannot look at a photo or a mesh by itself, and both are untrusted bytes. So:

* text (input text, ``.txt .md .json .csv``): read as bytes, decoded leniently, cut; nothing
  is parsed;
* pictures: opened ONLY inside the kernel sandbox of the geometry backend (``preview_image``):
  format allow-list by content, pixel limit from the header, EXIF orientation applied, every
  metadata block dropped, long side <= 1092 px, first frame only;
* meshes and CAD (``.stl .obj .ply .3mf .glb .step .stp``): measured and rendered by the same
  sandboxed workers the line uses for its own models; this process never opens them;
* anything else (SVG, DXF, PDF, ...): metadata and a plain note; it is not processed here.

This process never calls Pillow or trimesh on user bytes.
"""

from __future__ import annotations

import base64
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cadai_core.backends.sandbox import LIMITED_WARNING_TR
from cadai_core.contracts import Artifact, ArtifactKind
from cadai_core.daemon.input_policy import _image_matches, secret_in_text

MAX_TEXT_CHARS = 6000
TEXT_READ_BYTES = 4 * MAX_TEXT_CHARS
TEXT_SUFFIXES = frozenset({".txt", ".md", ".json", ".csv"})
MESH_SUFFIXES = frozenset({".stl", ".obj", ".ply", ".3mf", ".glb", ".step", ".stp"})
NOT_VIEWABLE = frozenset({".svg", ".dxf", ".pdf"})
HEIF_BRANDS = frozenset({b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"})
CACHE_SIZE = 16


class PreviewError(Exception):
    def __init__(self, message: str, hint: str, status: int = 422) -> None:
        super().__init__(message)
        self.message, self.hint, self.status = message, hint, status


def _b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


class Previewer:
    """``backend_factory`` builds the geometry backend on first use (tests pass their own)."""

    def __init__(self, backend_factory: Callable[[], Any] | None = None) -> None:
        self._factory = backend_factory or _default_backend
        self._backend: Any = None
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()

    def backend(self) -> Any:
        with self._lock:
            if self._backend is None:
                self._backend = self._factory()
            return self._backend

    def preview(self, art: Artifact, path: Path) -> dict[str, Any]:
        key = (art.id, art.sha256)
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None:
                self._cache.move_to_end(key)
                return hit
        out = self._make(art, path)
        with self._lock:
            self._cache[key] = out
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return out

    # ------------------------------------------------------------------ kinds

    def _make(self, art: Artifact, path: Path) -> dict[str, Any]:
        name = str(art.meta.get("original_name") or path.name)
        suffix = Path(name).suffix.lower() or path.suffix.lower()
        base = {"name": name, "size_bytes": art.size_bytes}
        if art.kind is ArtifactKind.INPUT_TEXT or (
            art.kind is ArtifactKind.INPUT_FILE and suffix in TEXT_SUFFIXES
        ):
            return {**base, **self._text(path)}
        if art.kind is ArtifactKind.INPUT_IMAGE:
            return {**base, **self._image(path, suffix)}
        if art.kind is ArtifactKind.INPUT_FILE and suffix in MESH_SUFFIXES:
            return {**base, **self._mesh(path)}
        note = (
            f"{suffix or 'this'} files cannot be viewed yet; only the name and size are known. "
            "Ask the user to describe it, or to add a PNG/JPEG picture or an STL/STEP file."
        )
        return {**base, "kind": "unsupported", "note": note}

    @staticmethod
    def _text(path: Path) -> dict[str, Any]:
        with path.open("rb") as fh:
            raw = fh.read(TEXT_READ_BYTES + 1)
        if b"\0" in raw[:4096]:
            raise PreviewError(
                "this file is not text", "ask the user for a text file, or a picture or mesh"
            )
        found = secret_in_text(raw[:TEXT_READ_BYTES])
        if found is not None:
            raise PreviewError(
                f"this file looks like it holds a secret ({found}), so it is not shown",
                "ask the user to describe the part in words, or to add a model file or picture",
            )
        text = raw[:TEXT_READ_BYTES].decode("utf-8", errors="replace")
        cut = len(raw) > TEXT_READ_BYTES or len(text) > MAX_TEXT_CHARS
        return {"kind": "text", "text": text[:MAX_TEXT_CHARS], "truncated": cut}

    def _image(self, path: Path, suffix: str) -> dict[str, Any]:
        with path.open("rb") as fh:
            head = fh.read(32)
        if head[4:8] == b"ftyp" and head[8:12] in HEIF_BRANDS:
            raise PreviewError(
                "HEIC pictures cannot be opened here",
                "ask the user to add the picture as JPEG or PNG",
            )
        if not _image_matches(suffix, head):
            raise PreviewError(
                f"the file is not a {suffix.lstrip('.')} picture (its content says otherwise)",
                "ask the user for a real PNG or JPEG file",
            )
        return {"kind": "image", **self._sandboxed_image(path), **self._sandbox_note()}

    def _sandbox_note(self) -> dict[str, Any]:
        """Pictures and meshes are opened by sandbox workers; in limited mode the answer says
        so, in the user's words (the same warning every report carries)."""
        sandbox = getattr(self.backend(), "sandbox", None)
        if getattr(getattr(sandbox, "mode", None), "value", None) == "weak":
            return {"sandbox": "weak", "sandbox_warning": LIMITED_WARNING_TR}
        return {}

    def _sandboxed_image(self, path: Path) -> dict[str, Any]:
        from cadai_core.backends.build123d_backend import BackendError

        with tempfile.TemporaryDirectory(prefix="cadai-view-") as tmp:
            out = Path(tmp) / "preview"
            try:
                info = self.backend().preview_image(path, out)
            except BackendError as exc:
                raise PreviewError(
                    f"the picture could not be shown: {exc}",
                    "ask the user for a smaller or different picture (JPEG or PNG)",
                ) from None
            return {
                "mime": info["mime"],
                "data": _b64(out),
                "width": info["size"][0],
                "height": info["size"][1],
                "orig_width": info["orig"][0],
                "orig_height": info["orig"][1],
                "format": info["format"],
                "frames": info["frames"],
            }

    def _mesh(self, path: Path) -> dict[str, Any]:
        from cadai_core.backends.api import RenderRequest, View
        from cadai_core.backends.build123d_backend import BackendError

        backend = self.backend()
        try:
            m = backend.measure(path)
            with tempfile.TemporaryDirectory(prefix="cadai-view-") as tmp:
                png = Path(tmp) / "sheet.png"
                backend.render(
                    path,
                    png,
                    RenderRequest(
                        views=(View.ISO, View.FRONT, View.TOP, View.RIGHT), max_side_px=1092
                    ),
                )
                data = _b64(png)
                import struct

                w, h = struct.unpack(">II", png.read_bytes()[16:24])
        except BackendError as exc:
            raise PreviewError(
                f"the model could not be opened: {exc}",
                "ask the user for another file (STL, STEP, OBJ, PLY, 3MF or GLB)",
            ) from None
        size = [round(hi - lo, 3) for lo, hi in zip(m.bbox_min, m.bbox_max, strict=True)]
        return {
            "kind": "mesh",
            "measurements": {
                "bbox_min": list(m.bbox_min),
                "bbox_max": list(m.bbox_max),
                "size": size,
                "volume_mm3": m.volume_mm3,
                "area_mm2": m.area_mm2,
                "solids": m.solids,
                "watertight": m.mesh_watertight,
                "units": "unknown in the file; read as millimetres",
            },
            "mime": "image/png",
            "data": data,
            "width": w,
            "height": h,
            **self._sandbox_note(),
        }


def _default_backend() -> Any:
    from cadai_core.backends.build123d_backend import Build123dBackend

    return Build123dBackend()
