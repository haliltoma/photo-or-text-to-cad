"""Round 3 checklist changes: the general ``other_features`` item, radial versus oblique hole
groups, blind holes pointing at their section, rectangular slots. On the genuine briefs and
models of the line evaluation (``tests/fixtures/real_parts``) built by the real backend."""

from __future__ import annotations

from functools import cache
from pathlib import Path

import pytest

from cadai_core.backends.api import Feature
from cadai_core.backends.build123d_backend import Build123dBackend
from cadai_core.brief import DesignBrief
from cadai_core.stations._views import Plan, Sheet, plan_views, standard_view
from cadai_core.stations._visual_extra import ITEM_ID
from cadai_core.stations.visual import build_checklist, group_holes

REAL = Path(__file__).resolve().parents[1] / "fixtures" / "real_parts"


def brief_of(part: str, name: str = "brief.json") -> DesignBrief:
    return DesignBrief.model_validate_json((REAL / part / name).read_text("utf-8"))


@cache
def features_of(part: str) -> tuple[Feature, ...]:
    import tempfile

    out = Path(tempfile.mkdtemp(prefix="f4-")) / "build"
    result = Build123dBackend().build((REAL / part / "model.py").read_text("utf-8"), out)
    assert result.ok, result.error
    return result.features


def items_of(part: str, name: str = "brief.json", **kw):
    return {
        c.id: c for c in build_checklist(brief_of(part, name), features=features_of(part), **kw)
    }


def test_28_the_dimples_get_an_item_and_say_how_many_there_are() -> None:
    items = items_of("28")
    other = items[ITEM_ID]
    assert "36 küresel çukur yüzeyi" in other.tr and "tarifle uyuşuyor mu" in other.tr
    assert "özet cümlesi" in other.tr and "küresel çukur" in other.tr  # the brief sentence
    assert "36 concave spherical" in other.en
    assert other.required is True and other.targets == ()


def test_28_radial_holes_are_radial_and_only_real_tilts_are_oblique() -> None:
    items = items_of("28")
    assert not [i for i in items if i.startswith("holes_oblique")]
    assert items["holes_neg_x"].en.startswith("1 hole(s) drilled along -X")
    radial = items["holes_radial_z"]
    assert radial.targets == ("r2", "r3", "r5", "r6")
    assert "radially" in radial.en and "not oblique" in radial.en
    assert "radyal" in radial.tr and "eksene dik" in radial.tr


def test_23_really_oblique_holes_keep_their_angle() -> None:
    items = items_of("23")
    oblique = [i for i in items if i.startswith("holes_oblique")]
    assert oblique and not [i for i in items if i.startswith("holes_radial")]
    assert "deg from" in items[oblique[0]].en and "eğik eksende" in items[oblique[0]].tr


def test_two_holes_whose_lines_happen_to_cross_are_not_a_radial_pattern() -> None:
    brief = brief_of("28")
    two = [h for h in brief.expectations.holes if h.id in ("r2", "r3")]
    assert next(g.id for g in group_holes(tuple(two))).startswith("holes_oblique")


def test_29_posts_ribs_and_vents_are_named_and_the_blind_depth_points_to_the_section() -> None:
    items = items_of("29")
    other = items[ITEM_ID]
    assert "nervür" in other.tr and "direği" in other.tr
    assert "Families named: rib, post" in other.en
    assert items["slot_count"].tr == "Yuva sayısı: 12"
    posts = items["holes_neg_z"]
    assert "4 blind" in posts.en and "section view" in posts.en
    assert "kesit görünümünde okunur" in posts.tr


def test_a_plain_plate_with_its_holes_listed_gets_no_general_item() -> None:
    brief = brief_of("24")  # M3 countersunk plate: every feature of the summary is a listed hole
    assert ITEM_ID not in {c.id for c in build_checklist(brief, features=features_of("24"))}


def test_the_users_own_words_can_add_the_item_and_a_listed_feature_does_not() -> None:
    brief = brief_of("24")
    plain = {c.id for c in build_checklist(brief, features=features_of("24"))}
    assert ITEM_ID not in plain
    texts = ("Plakanın üstüne kabartma yazı olsun: CADAI.",)
    asked = {c.id: c for c in build_checklist(brief, features=features_of("24"), texts=texts)}
    assert "kabartma yazı olsun" in asked[ITEM_ID].tr and "yazı/kabartma" in asked[ITEM_ID].tr


def test_a_family_in_the_brep_needs_three_surfaces_to_count() -> None:
    brief = brief_of("24")
    two = tuple(Feature(kind="sphere_pit", origin=(i, 0, 0), radius_mm=1.0) for i in range(2))
    assert ITEM_ID not in {c.id for c in build_checklist(brief, features=two)}
    five = tuple(Feature(kind="sphere_pit", origin=(i, 0, 0), radius_mm=1.0) for i in range(5))
    other = {c.id: c for c in build_checklist(brief, features=five)}[ITEM_ID]
    assert "5 küresel çukur yüzeyi" in other.tr


def test_a_blind_target_forces_its_section_view_to_be_the_first_place_to_look() -> None:
    """The plan adds the section view of a blind hole even when an opening view sees it, and the
    item points to the section first (round 3, part 11)."""
    from cadai_core.stations._views import Target

    t = Target("h", ("holes_pos_z",), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0, 8.0, blind=True)
    bottom = standard_view("bottom")
    iso = standard_view("iso")
    cut = t.cut_views()[0]
    results = {
        "bottom": {"m:h": [9, 9], "c:h": [0, 4]},
        "iso": {"m:h": [0, 9], "c:h": [0, 4]},
        cut.name: {"m:h": [0, 9], "c:h": [4, 4]},
    }
    ppm = {"bottom": 8.0, "iso": 8.0, cut.name: 8.0}
    cands = [(iso, False), (bottom, False), (cut, True)]
    plain = plan_views([t], cands, results, ppm)
    assert plain.refs["h"][0][1] == "bottom"  # what the old plan said
    plan = plan_views([t], cands, results, ppm, {"h": "h"})
    assert plan.refs["h"][0][1] == cut.name
    assert isinstance(plan, Plan) and isinstance(plan.sheets[0], Sheet)
    assert any(v.name == cut.name for s in plan.sheets for v in s.views)


@pytest.mark.parametrize("part", ["08", "13"])
def test_vented_enclosures_with_listed_vents_ask_a_window_count(part: str) -> None:
    items = items_of(part, "brief_slots.json")
    assert items["slot_count"].tr.startswith("Yuva sayısı")
