"""``GET /v1/runs/{rid}/artifacts/{aid}/preview``: what the AI may see of the user's own files.
Everything untrusted is opened in the sandbox of the geometry backend (real, no mocks)."""

from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest
import trimesh
from PIL import Image

from cadai_core.contracts import Artifact, ArtifactKind, StationId
from cadai_core.daemon.preview import Previewer, PreviewError

from .conftest import Rig

SECRET = b"SECRET-GPS-MARKER"


@pytest.fixture
def files(tmp_path: Path) -> Path:
    d = tmp_path / "src"
    d.mkdir()
    return d


def add(rig: Rig, rid: str, body: dict) -> str:
    resp = rig.client.post(f"/v1/runs/{rid}/inputs", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()["input_id"]


def preview(rig: Rig, rid: str, aid: str):
    return rig.client.get(f"/v1/runs/{rid}/artifacts/{aid}/preview")


def png_size(data: str) -> tuple[int, int]:
    return Image.open(io.BytesIO(base64.b64decode(data))).size


def test_text_input_and_text_files_come_back_as_text_and_are_cut(rig: Rig, files: Path) -> None:
    rid = rig.new_run()
    a = add(rig, rid, {"kind": "text", "text": "40 mm genişliğinde L braket"})
    body = preview(rig, rid, a).json()
    assert body["kind"] == "text" and body["text"] == "40 mm genişliğinde L braket"
    assert body["truncated"] is False
    big = files / "notes.md"
    big.write_text("satır\n" * 5000, encoding="utf-8")
    b = preview(rig, rid, add(rig, rid, {"kind": "file", "path": str(big)})).json()
    assert b["kind"] == "text" and len(b["text"]) == 6000 and b["truncated"] is True
    assert b["name"] == "notes.md"
    binary = files / "data.csv"
    binary.write_bytes(b"a,b\n\x00\x01\x02")
    assert (
        preview(rig, rid, add(rig, rid, {"kind": "file", "path": str(binary)})).status_code == 422
    )


def test_a_photo_is_shown_small_clean_and_upright(rig: Rig, files: Path) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010E] = SECRET.decode()
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "N", (41.0, 1.0, 2.0)
    path = files / "photo.jpg"
    Image.new("RGB", (3200, 2400), (180, 60, 20)).save(path, "JPEG", exif=exif.tobytes())
    rid = rig.new_run()
    body = preview(rig, rid, add(rig, rid, {"kind": "image", "path": str(path)})).json()
    assert body["kind"] == "image" and body["mime"] == "image/jpeg"
    assert (body["width"], body["height"]) == (819, 1092)  # turned upright, then shrunk
    assert (body["orig_width"], body["orig_height"]) == (2400, 3200)
    raw = base64.b64decode(body["data"])
    assert SECRET not in raw and b"Exif" not in raw and b"GPS" not in raw
    assert max(body["width"], body["height"]) <= 1092


def test_an_stl_gives_measurements_and_one_contact_sheet(rig: Rig, files: Path) -> None:
    box = trimesh.creation.box((40, 30, 20))
    path = files / "part.stl"
    box.export(path)
    rid = rig.new_run()
    body = preview(rig, rid, add(rig, rid, {"kind": "file", "path": str(path)})).json()
    assert body["kind"] == "mesh" and body["mime"] == "image/png"
    m = body["measurements"]
    assert sorted(m["size"]) == pytest.approx([20, 30, 40], abs=0.01)
    assert m["volume_mm3"] == pytest.approx(24000, rel=0.01)
    assert m["solids"] == 1 and m["watertight"] is True and "millimetres" in m["units"]
    assert max(png_size(body["data"])) <= 1092


@pytest.mark.parametrize("name", ["drawing.svg", "plan.dxf", "sheet.pdf"])
def test_drawings_and_documents_are_not_processed_here(rig: Rig, files: Path, name: str) -> None:
    path = files / name
    path.write_bytes(
        b"<svg/>"
        if name.endswith("svg")
        else b"%PDF-1.4 stuff"
        if name.endswith("pdf")
        else b"0\nSECTION\n"
    )
    rid = rig.new_run()
    body = preview(rig, rid, add(rig, rid, {"kind": "file", "path": str(path)})).json()
    assert body["kind"] == "unsupported" and "cannot be viewed yet" in body["note"]
    assert "data" not in body and "text" not in body


def test_a_picture_that_is_not_one_is_refused_when_added_and_when_viewed(
    rig: Rig, files: Path
) -> None:
    fake = files / "fake.png"
    fake.write_bytes(b"%PDF-1.4\nnot a picture")
    rid = rig.new_run()
    refused = rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "image", "path": str(fake)})
    assert refused.status_code == 400  # the input policy looks at the content
    # even if such a file got in (a copied-over artifact), the view refuses it by itself
    art = Artifact(
        id="a_" + "0" * 24,
        kind=ArtifactKind.INPUT_IMAGE,
        path="inputs/x/fake.png",
        sha256="0" * 64,
        size_bytes=fake.stat().st_size,
        station=StationId.INTAKE,
        attempt=1,
        meta={"input": True, "original_name": "fake.png"},
    )
    with pytest.raises(PreviewError, match="content says otherwise"):
        Previewer().preview(art, fake)


def test_heic_and_a_200_megapixel_bomb_get_a_clear_refusal(rig: Rig, files: Path) -> None:
    heic = files / "p.heic"
    heic.write_bytes(b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1" + b"\x00" * 64)
    bomb = files / "bomb.png"
    Image.new("1", (15000, 14000), 0).save(bomb)
    rid = rig.new_run()
    r1 = preview(rig, rid, add(rig, rid, {"kind": "image", "path": str(heic)}))
    assert r1.status_code == 422 and "HEIC" in r1.json()["error"]["message"]
    assert "JPEG or PNG" in r1.json()["error"]["hint"]
    r2 = preview(rig, rid, add(rig, rid, {"kind": "image", "path": str(bomb)}))
    assert r2.status_code == 422 and "pixels" in r2.json()["error"]["message"]


def test_a_damaged_picture_is_422_and_the_daemon_lives(rig: Rig, files: Path) -> None:
    good = files / "g.jpg"
    Image.new("RGB", (900, 700), "gray").save(good)
    cut = files / "cut.jpg"
    cut.write_bytes(good.read_bytes()[:600])
    rid = rig.new_run()
    resp = preview(rig, rid, add(rig, rid, {"kind": "image", "path": str(cut)}))
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "unreadable"
    assert rig.client.get("/v1/health").status_code == 200


def test_only_inputs_have_a_preview_and_unknown_ids_are_404(rig: Rig, files: Path) -> None:
    rid = rig.new_run()
    add(rig, rid, {"kind": "text", "text": "x"})
    assert preview(rig, rid, "a_" + "1" * 24).status_code == 404
    other = rig.new_run()
    rig.client.post(f"/v1/runs/{other}/advance")
    rig.wait(other)
    arts = rig.client.get(f"/v1/runs/{other}/artifacts").json()["artifacts"]
    for a in arts:
        if not a["meta"].get("input"):
            assert preview(rig, other, a["id"]).status_code == 400
            break


def test_a_stored_file_replaced_by_a_link_out_of_the_data_dir_is_never_read(
    rig: Rig, files: Path
) -> None:
    secret = files / "outside.txt"
    secret.write_text("TOP-SECRET-OUTSIDE")
    rid = rig.new_run()
    a = add(rig, rid, {"kind": "text", "text": "innocent"})
    meta = next(
        x for x in rig.client.get(f"/v1/runs/{rid}/artifacts").json()["artifacts"] if x["id"] == a
    )
    stored = rig.store.run_dir(rid) / meta["path"]
    stored.unlink()
    stored.symlink_to(secret)
    resp = preview(rig, rid, a)
    assert resp.status_code == 404 and "TOP-SECRET" not in resp.text


def test_the_preview_endpoint_keeps_the_security_checks(rig: Rig) -> None:
    path = "/v1/runs/r_x/artifacts/a_x/preview"
    assert rig.anon().get(path).status_code == 401
    assert rig.client.get(path, headers={"Host": "evil.example"}).status_code == 403
    assert rig.client.get(path, headers={"Origin": "https://evil.example"}).status_code == 403


def test_the_same_file_is_not_processed_twice(
    rig: Rig, files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = files / "p.png"
    Image.new("RGB", (64, 64), "red").save(path)
    rid = rig.new_run()
    aid = add(rig, rid, {"kind": "image", "path": str(path)})
    calls: list[int] = []
    real = Previewer._sandboxed_image

    def counted(self, p):  # type: ignore[no-untyped-def]
        calls.append(1)
        return real(self, p)

    monkeypatch.setattr(Previewer, "_sandboxed_image", counted)
    assert preview(rig, rid, aid).status_code == 200 and preview(rig, rid, aid).status_code == 200
    assert len(calls) == 1
