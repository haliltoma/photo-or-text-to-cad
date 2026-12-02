"""Design brief invariants: provenance and readiness."""

import pytest
from pydantic import ValidationError

from cadai_core.brief import (
    DesignBrief,
    Dim,
    Expectations,
    Hole,
    Parameter,
    Placement,
    PrintIntent,
    Section,
    Source,
)
from cadai_core.contracts import Question, Route


def dim(v: float, source: Source = Source.USER, **kw) -> Dim:
    return Dim(value=v, source=source, **kw)


def brief(**kw) -> DesignBrief:
    base = {
        "title": "L bracket",
        "summary": "60x40 L bracket with four M4 clearance holes.",
        "route": Route.PARAMETRIC,
        "placement": Placement(description="base on Z=0, centred on origin"),
        "expectations": Expectations(size=(dim(60), dim(40), dim(34))),
        "intent": PrintIntent(purpose="holds a shelf"),
    }
    base.update(kw)
    return DesignBrief(**base)


def test_user_values_are_confirmed_by_definition():
    assert dim(10).confirmed
    assert not dim(10).needs_confirmation


@pytest.mark.parametrize("source", [Source.STANDARD, Source.DERIVED])
def test_standard_and_derived_values_do_not_need_confirmation(source):
    assert not dim(4.5, source).needs_confirmation


def test_inferred_critical_value_needs_confirmation_until_confirmed():
    assert dim(4.5, Source.INFERRED).needs_confirmation
    assert not dim(4.5, Source.INFERRED, confirmed=True).needs_confirmation
    assert not dim(4.5, Source.INFERRED, critical=False).needs_confirmation


def test_brief_is_ready_only_without_open_questions_and_unconfirmed_values():
    assert brief().ready
    assert not brief(open_questions=(Question(id="q", text="?"),)).ready

    guessed_hole = Hole(id="h1", diameter=dim(4.5, Source.INFERRED), position=(10, 0, 4))
    b = brief(expectations=Expectations(size=(dim(60), dim(40), dim(34)), holes=(guessed_hole,)))
    assert not b.ready
    assert b.unconfirmed() == ("holes.h1.diameter",)


def test_unconfirmed_lists_every_kind_of_value():
    b = brief(
        parameters=(Parameter(name="width", label="Width", dim=dim(60, Source.INFERRED)),),
        expectations=Expectations(
            size=(dim(60, Source.INFERRED), dim(40), dim(34)),
            holes=(
                Hole(
                    id="h1", diameter=dim(4.5), position=(0, 0, 4), through=False,
                    depth=dim(3, Source.INFERRED),
                ),
            ),
        ),
    )  # fmt: skip
    assert b.unconfirmed() == ("parameters.width", "size.x", "holes.h1.depth")


def test_blind_hole_needs_depth():
    with pytest.raises(ValidationError):
        Hole(id="h", diameter=dim(3), position=(0, 0, 0), through=False)


def test_duplicate_ids_and_names_rejected():
    h = Hole(id="a", diameter=dim(3), position=(0, 0, 0))
    s = Section(id="a", point=(0, 0, 1), normal=(0, 0, 1), area_mm2=10)
    with pytest.raises(ValidationError):
        Expectations(size=(dim(1), dim(1), dim(1)), holes=(h,), sections=(s,))
    p = Parameter(name="w", label="W", dim=dim(1))
    with pytest.raises(ValidationError):
        brief(parameters=(p, p))


def test_parameter_names_are_valid_identifiers():
    with pytest.raises(ValidationError):
        Parameter(name="Hole Pitch", label="x", dim=dim(1))


def test_brief_round_trips_through_json():
    b = brief(assumptions=("PLA",))
    assert DesignBrief.model_validate_json(b.model_dump_json()) == b


# ------------------------------------------------------------------ mouth, slots, counts


def test_mouth_needs_enough_to_be_checked():
    from cadai_core.brief import Mouth

    with pytest.raises(ValidationError):
        Mouth(kind="countersink")
    with pytest.raises(ValidationError):
        Mouth(kind="counterbore", diameter=dim(8))  # depth missing
    assert Mouth(kind="chamfer", depth=dim(0.4)).kind == "chamfer"


def test_slot_takes_centers_or_position_direction_length():
    from cadai_core.brief import Slot

    by_centers = Slot(id="s", width=dim(5), centers=((0, -4, 6), (0, 4, 6)))
    assert by_centers.centre_point == (0, 0, 6)
    assert by_centers.long_direction == (0, 1, 0)
    assert by_centers.overall_length == pytest.approx(13)  # centre distance + width
    by_pos = Slot(id="s", width=dim(5), length=dim(13), position=(0, 0, 6), direction=(0, 2, 0))
    assert by_pos.long_direction == (0, 1, 0)
    with pytest.raises(ValidationError):
        Slot(id="s", width=dim(5), position=(0, 0, 6))  # no direction, no length
    with pytest.raises(ValidationError):
        Slot(id="s", width=dim(5), centers=((0, 0, 0), (0, 0, 0)))
    with pytest.raises(ValidationError):
        Slot(id="s", width=dim(5), centers=((0, 0, 0), (1, 0, 0)), through=False)  # blind, no depth


def test_slot_and_hole_ids_share_one_namespace():
    from cadai_core.brief import Slot

    with pytest.raises(ValidationError):
        Expectations(
            size=(dim(60), dim(40), dim(6)),
            holes=(Hole(id="a", diameter=dim(4), position=(1, 1, 6)),),
            slots=(Slot(id="a", width=dim(5), centers=((0, 0, 6), (5, 0, 6))),),
        )


def test_inferred_mouth_and_slot_values_need_confirmation():
    from cadai_core.brief import Mouth, Slot

    guessed = Dim(value=9, source=Source.INFERRED)
    b = brief(
        expectations=Expectations(
            size=(dim(60), dim(40), dim(6)),
            holes=(
                Hole(
                    id="h1",
                    diameter=dim(4.5),
                    position=(1, 1, 6),
                    mouth=Mouth(kind="countersink", diameter=guessed),
                ),
            ),
            slots=(Slot(id="s1", width=guessed, centers=((0, 0, 6), (5, 0, 6))),),
        )
    )
    assert b.unconfirmed() == ("holes.h1.mouth.diameter", "slots.s1.width")


def test_features_exhaustive_defaults_to_false():
    assert brief().expectations.features_exhaustive is False


# ------------------------------------------------------------------ rect slots (round 3)


def _slot(**kw):
    from cadai_core.brief import Slot

    base = {
        "id": "s",
        "width": Dim(value=2, source=Source.USER),
        "length": Dim(value=12, source=Source.USER),
        "position": (0, 0, 0),
        "direction": (0, 0, 1),
    }
    return Slot(**{**base, **kw})


def test_a_slot_is_oblong_unless_it_says_rect() -> None:
    assert _slot().shape == "oblong"
    s = _slot(shape="rect", corner_radius=Dim(value=0.5, source=Source.USER))
    assert s.shape == "rect" and s.corner_radius is not None


def test_a_rect_slot_needs_position_direction_length_and_a_sane_corner() -> None:
    from cadai_core.brief import Slot

    with pytest.raises(ValueError, match="not centers"):
        _slot(
            shape="rect",
            centers=((0, 0, 0), (0, 0, 10)),
            position=None,
            direction=None,
            length=None,
        )
    with pytest.raises(ValueError, match="long side"):
        _slot(
            shape="rect",
            width=Dim(value=6, source=Source.USER),
            length=Dim(value=2, source=Source.USER),
        )
    with pytest.raises(ValueError, match="half the width"):
        _slot(shape="rect", corner_radius=Dim(value=1.0, source=Source.USER))
    with pytest.raises(ValueError, match="belongs to shape 'rect'"):
        _slot(corner_radius=Dim(value=0.2, source=Source.USER))
    assert Slot.model_validate({**_slot().model_dump(), "shape": "oblong"}).shape == "oblong"
    # an old brief without "shape" still loads, as an oblong slot
    old = _slot().model_dump()
    old.pop("shape")
    assert Slot.model_validate(old).shape == "oblong"
