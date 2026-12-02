"""Parameter constraints (counts, negative positions) and the approval card of the brief."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cadai_core.brief import (
    DesignBrief,
    Dim,
    Expectations,
    Hole,
    Mouth,
    Parameter,
    Placement,
    PrintIntent,
    Section,
    Slot,
    Source,
    Wall,
)
from cadai_core.contracts import Route
from cadai_core.stations import _text as T
from cadai_core.stations.analysis import check_consistency, parse_number, parse_reply


def d(v, unit="mm", **kw) -> Dim:
    return Dim(value=v, unit=unit, source=Source.USER, **kw)


def make(**ex) -> DesignBrief:
    base = {"size": (d(60), d(40), d(6)), "bbox_min": (0, 0, 0), "volume_mm3": 14000.0}
    base.update(ex)
    return DesignBrief(
        title="Plaka",
        summary="60x40x6 plaka.",
        route=Route.PARAMETRIC,
        placement=Placement(description="Z=0 üzerinde, alt köşe orijinde"),
        parameters=base.pop("parameters", ()),
        expectations=Expectations(**base),
        intent=PrintIntent(purpose="deneme"),
    )


# ------------------------------------------------------------------ counts and negatives


def test_a_count_must_be_a_whole_number():
    assert d(4, "count").value == 4
    with pytest.raises(ValidationError):
        d(4.5, "count")
    with pytest.raises(ValidationError):
        d(-1, "count")


def test_a_negative_position_parameter_and_angle_are_consistent():
    b = make(
        parameters=(
            Parameter(name="z_off", label="Z konumu", dim=d(-7.5)),
            Parameter(name="tilt", label="Eğim", dim=d(-30, "deg")),
            Parameter(name="n_holes", label="Delik adedi", dim=d(4, "count")),
        )
    )
    assert not [c for c in check_consistency(b) if c.required]


def test_a_non_positive_size_diameter_or_thickness_is_still_rejected():
    b = make(
        holes=(Hole(id="h", diameter=d(-4.5), position=(10, 10, 6)),),
        walls=(Wall(id="w", origin=(1, 1, 1), direction=(0, 0, 1), thickness=d(0)),),
    )
    bad = next(c for c in check_consistency(b) if c.id == "brief.consistent.positive")
    assert "holes.h.diameter" in bad.message and "walls.w.thickness" in bad.message


@pytest.mark.parametrize(
    "text,unit,positive,expected",
    [
        ("-7,5", "mm", False, -7.5),
        ("-7,5", "mm", True, None),
        ("−30°", "deg", True, -30.0),
        ("4", "count", True, 4.0),
        ("4 adet", "count", True, 4.0),
        ("4,5", "count", True, None),
        ("-1", "count", True, None),
    ],
)
def test_parse_number_rules(text, unit, positive, expected):
    assert parse_number(text, unit, positive) == expected


def test_a_negative_position_reply_is_understood():
    r = parse_reply("Evet, -7,5 mm", "mm", positive=False)
    assert r is not None and r.value == -7.5


def test_a_count_has_no_unit_in_the_card_or_the_question():
    b = make(parameters=(Parameter(name="n", label="Delik adedi", dim=d(4, "count")),))
    assert "- Delik adedi: 4\n" in T.approval_text(b)
    q = T.confirm_text(
        "Delik adedi", Dim(value=4, unit="count", source=Source.INFERRED), misunderstood=None
    )
    assert "4 olarak tahmin" in q and "mm" not in q and "ör. 4)" in q
    assert T.confirm_option(Dim(value=4, unit="count", source=Source.INFERRED)) == "Evet, 4"


# ------------------------------------------------------------------ the approval card


def rich() -> DesignBrief:
    mouth = Mouth(kind="countersink", diameter=d(9), depth=d(2.25), angle_deg=90)
    return make(
        holes=(
            Hole(id="h1", diameter=d(4.5), position=(24, 14, 6), mouth=mouth),
            Hole(id="h2", diameter=d(4), position=(3, 15, 25), axis=(-1, 0, 0)),
            Hole(id="h3", diameter=d(3), position=(10, 10, 6), axis=(0, 0.5, -0.866)),
        ),
        slots=(
            Slot(id="s1", width=d(5.5), length=d(13.5), position=(25, 0, 6), direction=(0, 1, 0)),
        ),
        walls=tuple(
            Wall(id=f"w{i}", origin=(i, 1, 1), direction=(0, 0, 1), thickness=d(1.2))
            for i in range(3)
        ),
        solid_points=((1, 1, 1),) * 3,
        void_points=((2, 2, 2),) * 3,
    )


def test_card_shows_axes_mouth_slots_walls_and_placement():
    text = T.approval_text(rich())
    assert "yukarıdan aşağı" in text
    assert "−X yönünde" in text
    assert "Z ekseninden 30° eğik" in text
    assert "havşalı ağız (Ø9 mm, derinlik 2,25 mm, 90°)" in text
    assert "s1: uzun delik, genişlik 5,5 mm, uzunluk 13,5 mm" in text and "+Y yönünde" in text
    assert "Duvar kalınlığı 1,2 mm: 3 noktada denetlenecek" in text
    assert "Yerleşim: Z=0 üzerinde" in text


def test_card_stays_within_the_limit_and_names_what_it_left_out():
    b = rich()
    many = tuple(
        Wall(id=f"w{i}", origin=(i, 1, 1), direction=(0, 0, 1), thickness=d(1.2)) for i in range(3)
    )
    long_assumptions = tuple("Varsayım " + "x" * 150 + str(i) for i in range(20))
    b = b.model_copy(
        update={
            "assumptions": long_assumptions,
            "expectations": b.expectations.model_copy(update={"walls": many}),
        }
    )
    text = T.approval_text(b)
    assert len(text) <= T.APPROVAL_LIMIT
    assert "20 varsayım" in text
    # the section, wall and point lines are what the user must see: they are never the ones left out
    assert "Nokta kontrolü: 6 nokta" in text and "Duvar kalınlığı 1,2 mm: 3 noktada" in text
    assert "brief.md" in text and "Girdi ve özet" in text
    # the holes and the question to the user are never dropped
    assert "h1:" in text and "Bu özet doğru mu?" in text


# ------------------------------------------------------------------ the guides

import json
from pathlib import Path

import cadai_core

GUIDES = Path(cadai_core.__file__).parent / "guides"


def _json_blocks(name: str) -> list[dict]:
    text = (GUIDES / f"{name}.md").read_text(encoding="utf-8")
    parts = text.split("```json\n")[1:]
    return [json.loads(p.split("\n```", 1)[0]) for p in parts]


@pytest.mark.parametrize("name", ["brief", "brief_features"])
def test_guides_fit_the_limit(name):
    text = (GUIDES / f"{name}.md").read_text(encoding="utf-8")
    assert len(text) <= 3000 and len(text.encode()) <= 3000


@pytest.mark.parametrize("name", ["brief", "brief_features"])
def test_every_guide_example_is_a_valid_consistent_ready_brief(name):
    blocks = _json_blocks(name)
    assert blocks
    for data in blocks:
        brief = DesignBrief.model_validate(data)
        assert check_consistency(brief) == []
        assert brief.ready
        assert len(T.approval_text(brief)) <= T.APPROVAL_LIMIT


def test_the_core_guide_points_to_the_feature_guide_and_back():
    core = (GUIDES / "brief.md").read_text(encoding="utf-8")
    more = (GUIDES / "brief_features.md").read_text(encoding="utf-8")
    assert "brief_features" in core and "topic `brief`" in more
    for word in (
        "add_input",
        "walls",
        "sections",
        "mouth",
        "slots",
        "count",
        "features_exhaustive",
        "position_from",
        "fillet",
    ):
        assert word in more


# ------------------------------------------------------------------ long briefs (round 3)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "real_parts"


def test_the_real_29_card_groups_the_vents_and_keeps_every_check_line():
    brief = DesignBrief.model_validate_json((FIXTURES / "29" / "brief.json").read_text("utf-8"))
    text = T.approval_text(brief)
    assert len(text) <= T.APPROVAL_LIMIT
    assert "12 dikdörtgen yuva" in text and "1,6 mm x 12 mm" in text
    assert "6 mm aralıkla" in text and "Y = −25 / 25" in text
    assert "4 delik" in text and "Z = 16" in text
    assert "Kesit alanı: 4 kesitte" in text and "Duvar kalınlığı 1,2 mm" in text
    assert "Nokta kontrolü: 9 nokta" in text
    assert "vs-3: uz…" not in text and not text.rstrip().endswith("…")
    assert text.index("Tam liste:") > text.index("Nokta kontrolü")
    assert "«Girdi ve özet»" in text and "`line view`" in text and "brief.md" in text
    # the full human-readable summary cuts nothing
    full = T.brief_text(brief, markdown=True)
    for sid in ("vn-15", "vn-9", "vn-3", "vn3", "vn9", "vn15", "vs-15", "vs15", "post4"):
        assert f"- {sid}:" in full


def _forty_holes(distinct: bool) -> DesignBrief:
    base = rich()
    holes = tuple(
        Hole(
            id=f"h{i:02d}",
            diameter=d(3.4 if not distinct or i % 2 else 2.2),
            position=(5.0 + 5 * (i % 10), 5.0 + 7 * (i // 10), 6),
            through=True,
            axis=(0, 0, -1),
        )
        for i in range(40)
    )
    sections = tuple(
        Section(id=f"s{i}", point=(1, 1, i + 1), normal=(0, 0, 1), area_mm2=100 + i)
        for i in range(4)
    )
    ex = base.expectations.model_copy(
        update={"holes": holes, "slots": (), "sections": sections, "walls": ()}
    )
    long_assumptions = tuple("Varsayım " + "y" * 120 + str(i) for i in range(12))
    return base.model_copy(update={"expectations": ex, "assumptions": long_assumptions})


@pytest.mark.parametrize("distinct", [False, True])
def test_a_forty_hole_brief_fits_groups_and_never_cuts_a_line(distinct):
    brief = _forty_holes(distinct)
    full = T.brief_text(brief, markdown=False)
    assert len(full) > T.APPROVAL_LIMIT  # it does not fit as it is
    text = T.approval_text(brief)
    assert len(text) <= T.APPROVAL_LIMIT
    assert "40 delik" in text or ("20 delik" in text and distinct)
    assert "Kesit alanı: 4 kesitte" in text and "Nokta kontrolü" in text
    assert "brief.md" in text and "Girdi ve özet" in text
    full_lines = set(full.splitlines())
    for line in text.splitlines():
        # every line is either whole in the full text or one the card composed (a group, a note)
        assert (
            line in full_lines
            or " … " in line
            or line.startswith(("Tam liste", "Bu özet doğru mu", "- "))
        ), line
        assert not line.endswith("…")
    # the brief.md of the same brief keeps all 40
    md = T.brief_text(brief, markdown=True)
    assert all(f"- h{i:02d}:" in md for i in range(40))


def test_a_count_parameter_reads_as_a_number_of_pieces_in_every_card_and_question():
    """Round 3 (8a): ``Dim(unit="count")`` of a 17-like heat sink (fin count) and a 29-like vent
    count, in the full text, in the shortened card and in the confirmation question."""
    fins = Parameter(
        name="fin_count",
        label="Kanat sayısı",
        dim=Dim(value=12, unit="count", source=Source.INFERRED, confirmed=False),
    )
    vents = Parameter(name="vent_count", label="Yuva sayısı", dim=d(12, "count"))
    b = make(parameters=(fins, vents))
    long_assumptions = tuple("Varsayım " + "z" * 150 + str(i) for i in range(20))
    b = b.model_copy(update={"assumptions": long_assumptions})
    full = T.brief_text(b, markdown=True)
    card = T.approval_text(b)
    assert len(full) > T.APPROVAL_LIMIT and len(card) <= T.APPROVAL_LIMIT
    for text in (full, card):
        assert "- Kanat sayısı: 12 (tahmin)" in text and "- Yuva sayısı: 12\n" in text
        assert "12 mm" not in text and "12 adet" not in text
    question = T.confirm_text("Kanat sayısı", fins.dim, misunderstood=None)
    assert question.startswith("Kanat sayısı 12 olarak tahmin edildi.")
    assert "mm" not in question and "ör. 4" in question


def test_a_point_outside_the_bounding_box_says_which_point_which_face_and_how_far():
    """Round 3 (8b): the consistency message used to name the point only."""
    b = make(void_points=((10, 10, 8.5),), solid_points=((70, 5, 3),))
    found = {c.id: c for c in check_consistency(b)}
    msg = found["brief.consistent.points_in_box"].message or ""
    assert "boş nokta (10,00; 10,00; 8,50)" in msg
    assert "+Z (üst) yüzünün 2,50 mm dışında (sınır 6,00)" in msg
    assert "katı nokta (70,00; 5,00; 3,00)" in msg and "+X (sağ) yüzünün 10,00 mm dışında" in msg
    below = make(void_points=((10, 10, -1.0),))
    msg = next(c for c in check_consistency(below) if c.id.endswith("points_in_box")).message or ""
    assert "−Z (alt) yüzünün 1,00 mm dışında (sınır 0,00)" in msg
