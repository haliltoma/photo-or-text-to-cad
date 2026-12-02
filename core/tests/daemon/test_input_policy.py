"""Finding F: what ``add_input`` accepts from the AI (API.md, "Input files from the AI")."""

from __future__ import annotations

import os
import struct
from collections.abc import Callable
from pathlib import Path

import pytest

from .conftest import Rig

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 32
GIF = b"GIF89a" + b"\0" * 32
BMP = b"BM" + b"\0" * 32
TIFF_LE = b"II*\x00" + b"\0" * 32
TIFF_BE = b"MM\x00*" + b"\0" * 32
WEBP = b"RIFF" + struct.pack("<I", 36) + b"WEBP" + b"\0" * 32
HEIC = struct.pack(">I", 24) + b"ftypheic" + b"\0" * 32


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


def add(rig: Rig, rid: str, kind: str, path: Path | str):
    return rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": kind, "path": str(path)})


def refused(resp, *needles: str) -> None:
    assert resp.status_code == 400, resp.text
    error = resp.json()["error"]
    assert error["code"] == "invalid_request" and error["hint"], error
    text = (error["message"] + " " + error["hint"]).lower()
    for needle in needles:
        assert needle.lower() in text, (needle, error)


@pytest.mark.parametrize("name", [
    "part.stl", "part.STEP", "part.stp", "part.3mf", "part.obj", "part.ply", "part.glb",
    "part.dxf", "part.svg", "part.pdf", "notes.txt", "notes.md", "data.json", "data.csv",
])
def test_every_allowed_file_extension_is_accepted(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path, name: str
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    f = tmp_path / "in" / name
    f.parent.mkdir()
    f.write_bytes(b"content")
    assert add(rig, rid, "file", f).status_code == 201


@pytest.mark.parametrize("name", [
    "tool.exe", "run.sh", "x.py", "lib.so", "a.zip", "key.pem", "noext", "x.stl.exe", "x.bin",
    "id_rsa", "part.stl.",
])
def test_other_file_extensions_are_refused_with_the_allowed_list(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path, name: str
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    f = tmp_path / "in" / name
    f.parent.mkdir()
    f.write_bytes(b"content")
    refused(add(rig, rid, "file", f), "extension", "stl")


@pytest.mark.parametrize(("name", "content"), [
    ("a.png", PNG), ("a.jpg", JPEG), ("a.jpeg", JPEG), ("a.gif", GIF), ("a.bmp", BMP),
    ("a.tif", TIFF_LE), ("a.tiff", TIFF_BE), ("a.webp", WEBP), ("a.heic", HEIC),
])
def test_images_with_matching_content_are_accepted(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path, name: str, content: bytes
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    f = tmp_path / "in" / name
    f.parent.mkdir()
    f.write_bytes(content)
    assert add(rig, rid, "image", f).status_code == 201


@pytest.mark.parametrize(("name", "content"), [
    ("a.png", b"#!/bin/sh\necho hi\n"), ("a.png", JPEG), ("a.jpg", PNG), ("a.webp", PNG),
    ("a.gif", b"GIF"), ("a.heic", PNG), ("a.png", b""), ("a.bmp", b"B"),
    ("a.png", b"\x89PNG"),
])
def test_an_image_whose_content_does_not_match_its_type_is_refused(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path, name: str, content: bytes
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    f = tmp_path / "in" / name
    f.parent.mkdir()
    f.write_bytes(content)
    refused(add(rig, rid, "image", f), "content", "image")


def test_a_non_image_extension_is_refused_for_kind_image_and_an_image_for_kind_file(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    (tmp_path / "in").mkdir()
    step = tmp_path / "in" / "a.step"
    step.write_bytes(b"x")
    png = tmp_path / "in" / "a.png"
    png.write_bytes(PNG)
    refused(add(rig, rid, "image", step), "image", "kind")
    refused(add(rig, rid, "file", png), "kind", "image")


def test_the_size_limit_is_200_mib_by_default(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    ok_file, big = tmp_path / "ok.stl", tmp_path / "big.stl"
    with ok_file.open("wb") as f:
        f.truncate(200 << 20)  # sparse: costs no disk
    with big.open("wb") as f:
        f.truncate((200 << 20) + 1)
    refused(add(rig, rid, "file", big), "too large", "200")
    assert add(rig, rid, "file", ok_file).status_code == 201


@pytest.mark.parametrize("rel", [
    ".ssh/id_rsa.txt", ".aws/credentials.txt", ".gnupg/key.txt", ".config/x/settings.json",
    ".claude/settings.json", "Library/Keychains/login.txt", ".SSH/id.txt",
])
def test_files_under_credential_and_configuration_directories_are_refused(
    make_rig: Callable[..., Rig], home: Path, rel: str
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    f = home / rel
    f.parent.mkdir(parents=True)
    f.write_text("secret")
    refused(add(rig, rid, "file", f), "directory", "not")
    assert rig.client.get(f"/v1/runs/{rid}/artifacts").json() == {"artifacts": []}


@pytest.mark.parametrize("rel", [
    ".env.txt", "proj/.env/notes.txt", "proj/.envrc/a.txt", ".environment/a.txt",
    "a/.env.production/b.json", "x/.ENV/y.md",
])
def test_any_path_component_starting_with_env_is_refused(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path, rel: str
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    f = tmp_path / "work" / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("SECRET=1")
    refused(add(rig, rid, "file", f), ".env")


def test_a_symlink_cannot_smuggle_a_forbidden_directory_in(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    secret = home / ".ssh" / "notes.txt"
    secret.parent.mkdir()
    secret.write_text("-----BEGIN PRIVATE KEY-----")
    harmless = tmp_path / "work"
    harmless.mkdir()
    link = harmless / "innocent.txt"
    link.symlink_to(secret)
    refused(add(rig, rid, "file", link), "directory")
    # a symlinked directory in the middle of the path, too
    dir_link = harmless / "docs"
    dir_link.symlink_to(home / ".ssh", target_is_directory=True)
    refused(add(rig, rid, "file", dir_link / "notes.txt"), "directory")
    assert rig.client.get(f"/v1/runs/{rid}/artifacts").json() == {"artifacts": []}


def test_a_symlink_to_a_dot_env_file_is_refused_by_its_real_path(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    real = tmp_path / "secrets" / ".env.txt"
    real.parent.mkdir()
    real.write_text("TOKEN=1")
    link = tmp_path / "plain.txt"
    link.symlink_to(real)
    refused(add(rig, rid, "file", link), ".env")


def test_a_symlink_to_the_data_directory_is_refused(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    inside = rig.data_dir / "note.txt"
    inside.write_text("x")
    link = tmp_path / "link.txt"
    link.symlink_to(inside)
    refused(add(rig, rid, "file", link), "data directory")


def test_a_harmless_symlink_is_followed_and_the_real_file_is_copied(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    real = tmp_path / "real.txt"
    real.write_text("hello")
    link = tmp_path / "link.txt"
    link.symlink_to(real)
    assert add(rig, rid, "file", link).status_code == 201


def test_directories_and_special_files_are_not_regular_files(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    d = tmp_path / "folder.stl"
    d.mkdir()
    refused(add(rig, rid, "file", d), "regular file")
    fifo = tmp_path / "pipe.txt"
    os.mkfifo(fifo)
    refused(add(rig, rid, "file", fifo), "regular file")  # must not block on open
    refused(add(rig, rid, "file", "/dev/null"), "extension")
    refused(add(rig, rid, "file", tmp_path / "missing.stl"), "no such file")


@pytest.mark.parametrize("raw", ["relative/a.stl", "~/a.stl", "a\0b.stl", "/tmp/../etc/x.txt"])
def test_relative_tilde_nul_and_dotdot_paths_are_refused_with_a_hint(
    make_rig: Callable[..., Rig], home: Path, raw: str
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    refused(add(rig, rid, "file", raw), "path")


def test_the_limit_is_exact_and_configurable(
    make_rig: Callable[..., Rig], tmp_path: Path, home: Path
) -> None:
    rig = make_rig(input_max_bytes=100)
    rid = rig.new_run()
    f = tmp_path / "a.txt"
    f.write_bytes(b"x" * 100)
    assert add(rig, rid, "file", f).status_code == 201
    f.write_bytes(b"x" * 101)
    refused(add(rig, rid, "file", f), "too large")


def test_a_file_that_grows_after_the_check_is_still_capped_while_copying(tmp_path: Path) -> None:
    from cadai_core.daemon.input_policy import InputRejected, copy_input_file

    source, target = tmp_path / "a.txt", tmp_path / "copy.txt"
    source.write_bytes(b"x" * 300)
    with pytest.raises(InputRejected, match="too large"):
        copy_input_file(source, target, 100)
    link = tmp_path / "link.txt"
    link.symlink_to(source)
    with pytest.raises(InputRejected):  # a link swapped in after the check is not followed
        copy_input_file(link, target, 1000)
    assert copy_input_file(source, target, 300) == 300
