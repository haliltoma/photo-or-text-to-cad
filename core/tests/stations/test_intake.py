"""INTAKE: are the inputs there and readable? Driven through the real engine."""

from __future__ import annotations

import json

import pytest

from cadai_core.contracts import ArtifactKind, CheckStatus, RunStatus, StationId, StationStatus
from cadai_core.stations.intake import MIN_IMAGE_SIDE
from tests.stations._x_fixtures import Rig, huge_png_header, png_bytes

S = StationId


@pytest.fixture
def rig(store, clock) -> Rig:
    return Rig(store, clock)


def intake_checks(rig: Rig):
    return rig.checks(S.INTAKE)


def test_no_inputs_stops_the_line_with_a_hint(rig: Rig) -> None:
    run = rig.advance()
    assert run.status is RunStatus.HALTED
    check = intake_checks(rig)["inputs.present"]
    assert check.status is CheckStatus.FAILED and check.required and not check.waivable
    assert "girdi" in check.message.lower()
    assert "ekleyin" in check.fix_hint
    assert rig.status(S.ANALYSIS) is StationStatus.PENDING


def test_valid_text_passes_and_the_report_lists_the_input(rig: Rig) -> None:
    input_id = rig.text()
    run = rig.advance()
    assert run.station(S.INTAKE).status is StationStatus.PASSED
    reports = [
        a
        for a in rig.store.get_artifacts(rig.rid).values()
        if a.kind is ArtifactKind.REPORT and a.station is S.INTAKE
    ]
    assert len(reports) == 1
    data = json.loads(rig.store.artifact_path(rig.rid, reports[0]).read_text())
    assert [i["id"] for i in data["inputs"]] == [input_id]
    assert data["inputs"][0]["category"] == "text"


@pytest.mark.parametrize("text", ["", "   \n\t  "])
def test_empty_or_blank_text_is_unreadable(rig: Rig, text: str) -> None:
    rig.text(text)
    rig.advance()
    check = intake_checks(rig)["inputs.readable"]
    assert check.status is CheckStatus.FAILED
    assert rig.status(S.INTAKE) is StationStatus.FAILED


def test_text_file_that_is_not_utf8_is_unreadable(rig: Rig) -> None:
    rig.file("notes.txt", b"\xff\xfe\x00 not utf8 \xc3\x28")
    rig.advance()
    check = intake_checks(rig)["inputs.readable"]
    assert check.status is CheckStatus.FAILED
    assert "UTF-8" in check.message and "notes.txt" in check.message


def test_empty_model_file_is_unreadable(rig: Rig) -> None:
    rig.file("part.stl", b"")
    rig.advance()
    assert intake_checks(rig)["inputs.readable"].status is CheckStatus.FAILED


def test_a_file_that_vanished_from_disk_is_unreadable(rig: Rig) -> None:
    rig.text()
    gone = rig.file("part.stl", b"solid x\nendsolid x\n")
    art = rig.store.get_artifacts(rig.rid)[gone]
    rig.store.artifact_path(rig.rid, art).unlink()
    rig.advance()
    check = intake_checks(rig)["inputs.readable"]
    assert check.status is CheckStatus.FAILED and "bulunamadı" in check.message


def test_corrupt_image_fails_the_images_check(rig: Rig) -> None:
    rig.image("broken.png", b"this is not a png at all")
    rig.advance()
    check = intake_checks(rig)["inputs.images"]
    assert check.status is CheckStatus.FAILED and check.required
    assert "broken.png" in check.message


def test_image_of_an_unsupported_type_fails(rig: Rig) -> None:
    rig.image("icon.ico", png_bytes(64, 64, "ICO"))
    rig.advance()
    check = intake_checks(rig)["inputs.images"]
    assert check.status is CheckStatus.FAILED and "ICO" in check.message


def test_only_the_header_is_read_so_a_decompression_bomb_cannot_hurt(rig: Rig) -> None:
    rig.image("bomb.png", huge_png_header(50_000, 50_000))
    rig.advance()  # must return quickly and without exhausting memory
    check = intake_checks(rig)["inputs.images"]
    assert check.status is CheckStatus.FAILED


def test_a_header_with_normal_size_is_accepted_even_if_the_body_is_missing(rig: Rig) -> None:
    rig.text()
    rig.image("cut.png", huge_png_header(800, 600))  # no pixel data: header-only reading passes
    rig.advance()
    assert rig.status(S.INTAKE) is StationStatus.PASSED


def test_small_image_warns_but_does_not_block(rig: Rig) -> None:
    rig.text()
    rig.image("tiny.png", png_bytes(120, 90))
    run = rig.advance()
    assert run.station(S.INTAKE).status is StationStatus.PASSED
    small = intake_checks(rig)["inputs.images.small"]
    assert small.status is CheckStatus.FAILED and not small.required
    assert "90" in small.message and str(MIN_IMAGE_SIDE) in small.message


def test_image_at_the_limit_is_not_small(rig: Rig) -> None:
    rig.image("ok.jpg", png_bytes(MIN_IMAGE_SIDE, 400, "JPEG"))
    rig.advance()
    assert intake_checks(rig)["inputs.images.small"].status is CheckStatus.PASSED


def test_heic_is_accepted_but_its_size_is_not_checked(rig: Rig) -> None:
    rig.image("shot.heic", b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1" + b"\0" * 64)
    rig.advance()
    assert rig.status(S.INTAKE) is StationStatus.PASSED
    small = intake_checks(rig)["inputs.images.small"]
    assert small.status is CheckStatus.NOT_CHECKED and not small.required


def test_mixed_valid_inputs_pass_and_the_line_moves_on(rig: Rig) -> None:
    rig.text()
    rig.image()
    rig.file("bracket.stl", b"solid x\nendsolid x\n")
    rig.file("notes.md", "# Not\nölçüler".encode())
    run = rig.advance()
    assert run.station(S.INTAKE).status is StationStatus.PASSED
    assert run.station(S.ANALYSIS).status is StationStatus.WAITING_AGENT
    checks = intake_checks(rig)
    assert checks["inputs.present"].status is CheckStatus.PASSED
    assert checks["inputs.readable"].status is CheckStatus.PASSED
    assert checks["inputs.images"].status is CheckStatus.PASSED


def test_one_bad_input_among_good_ones_names_only_the_bad_one(rig: Rig) -> None:
    rig.text()
    rig.file("empty.txt", b"   ")
    rig.file("good.stl", b"solid x\nendsolid x\n")
    rig.advance()
    message = intake_checks(rig)["inputs.readable"].message
    assert "empty.txt" in message and "good.stl" not in message
