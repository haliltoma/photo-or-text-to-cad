"""Finding F: what ``add_input`` accepts from the AI (API.md, "Input files from the AI")."""

from __future__ import annotations

import os
import struct
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.conftest import no_fifo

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
    "id_rsa",
    pytest.param("part.stl.", marks=pytest.mark.skipif(
        sys.platform == "win32", reason="Windows drops the trailing dot: the file IS part.stl")),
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


@no_fifo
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


# =========================================================================== allow-list (R2-C)

AI = {"X-Cadai-Client": "mcp"}


def add_as(rig: Rig, rid: str, kind: str, path: Path | str, headers: dict[str, str] | None = None):
    return rig.client.post(
        f"/v1/runs/{rid}/inputs", json={"kind": kind, "path": str(path)}, headers=headers or {}
    )


def make_file(path: Path, content: bytes = b"solid x\nendsolid x\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


#: Every path the independent review used (plus its relatives): none may be accepted, from
#: the AI or from the user's own app.
CREDENTIAL_PATHS = [
    ".docker/config.json", ".codex/auth.json", ".gemini/oauth_creds.json",
    ".azure/accessTokens.json", ".kube/config.json", ".ssh/id.json", ".config/x.json",
    ".aws/credentials.json", ".npmrc.txt", ".local/share/keyring.json",
    ".cache/x/token.json", "Library/Application Support/Claude/claude_desktop_config.json",
    "Library/Keychains/login.txt", "AppData/Roaming/Code/settings.json",
    "Documents/.hidden/part.txt", "Desktop/.secret.json", "Documents/project/.git/config.txt",
]  # fmt: skip


@pytest.mark.parametrize("rel", CREDENTIAL_PATHS)
@pytest.mark.parametrize("headers", [AI, {}], ids=["ai", "user"])
def test_credential_and_hidden_paths_are_refused_for_everyone(
    make_rig: Callable[..., Rig], home: Path, rel: str, headers: dict[str, str]
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    f = make_file(home / rel, b"{}")
    resp = add_as(rig, rid, "file", f, headers)
    assert resp.status_code == 400, (rel, resp.text)
    assert rig.client.get(f"/v1/runs/{rid}/artifacts").json() == {"artifacts": []}


@pytest.mark.parametrize(
    "rel",
    ["Desktop/a.stl", "Documents/parts/b.step", "Downloads/c.png", "Pictures/2024/d.jpg",
     "Documents/a/b/c/d/e.txt"],
)  # fmt: skip
def test_the_ai_may_name_files_in_the_users_document_folders(
    make_rig: Callable[..., Rig], home: Path, rel: str
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    kind = "image" if rel.endswith((".png", ".jpg")) else "file"
    content = PNG if rel.endswith(".png") else JPEG if rel.endswith(".jpg") else b"content"
    f = make_file(home / rel, content)
    assert add_as(rig, rid, kind, f, AI).status_code == 201


def test_the_ai_is_pointed_to_drag_and_drop_for_any_other_place(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    for f in (
        make_file(tmp_path / "elsewhere" / "a.stl"),
        make_file(home / "Projects" / "b.stl"),  # inside the home, but not a document folder
        make_file(home / "notes.txt"),
    ):
        resp = add_as(rig, rid, "file", f, AI)
        refused(resp, "document folders", "drag the file into the app")


def test_a_folder_the_user_allowed_opens_for_the_ai(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    inside = make_file(tmp_path / "cad" / "sub" / "a.stl")
    assert add_as(rig, rid, "file", inside, AI).status_code == 400
    put = rig.client.put("/v1/settings/allowed-folders", json={"folders": [str(tmp_path / "cad")]})
    assert put.status_code == 200
    assert add_as(rig, rid, "file", inside, AI).status_code == 201
    assert add_as(rig, rid, "file", make_file(tmp_path / "cadx" / "b.stl"), AI).status_code == 400


def test_a_command_line_folder_is_allowed_like_a_user_folder(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path
) -> None:
    seed = tmp_path / "seed"
    rig = make_rig(allowed_input_dirs=[seed.resolve()])
    rid = rig.new_run()
    assert add_as(rig, rid, "file", make_file(seed / "a.stl"), AI).status_code == 201


def test_a_link_from_an_allowed_folder_cannot_lead_out_of_it(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    secret = make_file(home / ".docker" / "config.json", b'{"auths": {}}')
    link = home / "Documents" / "innocent.json"
    link.parent.mkdir(parents=True)
    link.symlink_to(secret)
    for headers in (AI, {}):
        assert add_as(rig, rid, "file", link, headers).status_code == 400
    elsewhere = make_file(tmp_path / "elsewhere" / "plain.stl")
    out = home / "Documents" / "out.stl"
    out.symlink_to(elsewhere)
    refused(add_as(rig, rid, "file", out, AI), "document folders")  # leads out of the allow-list
    assert add_as(rig, rid, "file", out, {}).status_code == 201  # the user's own pick is theirs
    folder_link = home / "Desktop" / "docs"
    folder_link.parent.mkdir(parents=True, exist_ok=True)
    folder_link.symlink_to(home / ".ssh", target_is_directory=True)
    make_file(home / ".ssh" / "n.txt", b"x")
    assert add_as(rig, rid, "file", folder_link / "n.txt", AI).status_code == 400
    assert add_as(rig, rid, "file", folder_link / "n.txt", {}).status_code == 400


def test_the_users_own_pick_needs_no_folder_but_never_a_hidden_one(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    assert add_as(rig, rid, "file", make_file(tmp_path / "anywhere" / "a.stl")).status_code == 201
    assert add_as(rig, rid, "file", make_file(home / "Projects" / "b.stl")).status_code == 201


def test_with_the_key_required_only_the_app_with_the_key_is_the_user(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path
) -> None:
    key = "K" * 43
    rig = make_rig(decision_key_mode="required", decision_key=key)
    rid = rig.new_run()
    f = make_file(tmp_path / "anywhere" / "a.stl")
    assert add_as(rig, rid, "file", f).status_code == 400  # no key: treated like the AI
    assert add_as(rig, rid, "file", f, {"X-Cadai-Decision-Key": key}).status_code == 201
    wrong = add_as(rig, rid, "file", f, {"X-Cadai-Decision-Key": "no"})
    assert wrong.status_code == 400


def test_a_text_file_that_holds_a_secret_is_refused_from_the_ai_and_not_previewed(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    secret = make_file(home / "Documents" / "keys.json", b'{"access_token": "abc123"}')
    refused(add_as(rig, rid, "file", secret, AI), "secret")
    # the user's own choice is added, but what the AI may SEE of it is not the secret
    aid = add_as(rig, rid, "file", secret).json()["input_id"]
    preview = rig.client.get(f"/v1/runs/{rid}/artifacts/{aid}/preview")
    assert preview.status_code == 422 and "secret" in preview.json()["error"]["message"]
    assert "abc123" not in preview.text


@pytest.mark.parametrize(
    "text",
    [b"-----BEGIN OPENSSH PRIVATE KEY-----\nabc", b'{"auths": {"x": {}}}', b"password = hunter2",
     b'{"api_key": "x"}', b'{"refresh_token": "x"}', b"AKIAABCDEFGHIJKLMNOP"],
)  # fmt: skip
@pytest.mark.parametrize("name", ["a.json", "a.txt", "a.md", "a.csv"])
def test_every_text_type_with_an_open_secret_is_not_previewed(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path, name: str, text: bytes
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    aid = add_as(rig, rid, "file", make_file(tmp_path / name, text)).json()["input_id"]
    assert rig.client.get(f"/v1/runs/{rid}/artifacts/{aid}/preview").status_code == 422


def test_an_ordinary_text_file_is_still_previewed(
    make_rig: Callable[..., Rig], home: Path, tmp_path: Path
) -> None:
    rig = make_rig()
    rid = rig.new_run()
    body = b'{"holes": [{"id": "h1", "d": 4.5}], "material": "PLA"}'
    aid = add_as(rig, rid, "file", make_file(home / "Documents" / "part.json", body), AI).json()[
        "input_id"
    ]
    resp = rig.client.get(f"/v1/runs/{rid}/artifacts/{aid}/preview")
    assert resp.status_code == 200 and "holes" in resp.json()["text"]


def test_default_roots_follow_the_platform(tmp_path: Path) -> None:
    from cadai_core.daemon.input_policy import default_input_roots

    home = tmp_path / "h"
    (home / "OneDrive - Acme").mkdir(parents=True)
    (home / ".config").mkdir()
    (home / ".config" / "user-dirs.dirs").write_text(
        'XDG_DOCUMENTS_DIR="$HOME/Belgeler"\nXDG_DOWNLOAD_DIR="$HOME/Indirilenler"\n'
        'XDG_MUSIC_DIR="$HOME/Muzik"\n'
    )
    mac = default_input_roots(home, "darwin")
    assert mac == [home / n for n in ("Desktop", "Documents", "Downloads", "Pictures")]
    win = default_input_roots(home, "win32")
    assert home / "OneDrive - Acme" / "Documents" in win and home / "Desktop" in win
    linux = default_input_roots(home, "linux")
    assert home / "Belgeler" in linux and home / "Indirilenler" in linux
    assert home / "Muzik" not in linux
    assert not any(".config" in p.parts for p in mac + win)


def test_the_policy_function_itself_rejects_the_review_probe_paths(tmp_path: Path) -> None:
    """The review's probe_c2, as a test: every path refused, from both kinds of caller."""
    from cadai_core.daemon.input_policy import InputRejected, check_input_path

    home, data = tmp_path / "home", tmp_path / "data"
    data.mkdir()
    for rel in CREDENTIAL_PATHS:
        f = make_file(home / rel, b"{}")
        for from_ai in (True, False):
            with pytest.raises(InputRejected):
                check_input_path(str(f), "file", data_dir=data, home=home, from_ai=from_ai)
    ok = make_file(home / "Documents" / "fine.stl")
    assert check_input_path(str(ok), "file", data_dir=data, home=home) == ok.resolve()
