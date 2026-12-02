import pytest

from cadai_core.slicer.overrides import ALLOWED, OverrideError, validate_overrides

MACHINE = {"min_layer_height": [0.08], "max_layer_height": [0.32], "nozzle_diameter": [0.4]}
PROCESS = {
    "outer_wall_speed": 200,
    "inner_wall_speed": 300,
    "sparse_infill_speed": "50%",
    "support_speed": 150.5,
}


def ok(**kw):
    return validate_overrides(kw, MACHINE, PROCESS)


def test_allowed_values_become_profile_strings():
    assert ok(layer_height=0.16, wall_loops=3, enable_support=True, brim_width=5) == {
        "layer_height": "0.16",
        "wall_loops": "3",
        "enable_support": "1",
        "brim_width": "5",
    }
    assert ok(sparse_infill_density=20) == {"sparse_infill_density": "20%"}
    assert ok(sparse_infill_density="35%") == {"sparse_infill_density": "35%"}
    assert ok(sparse_infill_pattern="gyroid", support_type="tree(auto)", brim_type="no_brim") == {
        "sparse_infill_pattern": "gyroid",
        "support_type": "tree(auto)",
        "brim_type": "no_brim",
    }
    assert ok(enable_support=False) == {"enable_support": "0"}


def test_speed_scale_expands_to_absolute_speeds_only():
    patch = ok(speed_scale=0.5)
    assert patch == {"outer_wall_speed": "100", "inner_wall_speed": "150", "support_speed": "75.25"}
    assert "sparse_infill_speed" not in patch  # a percentage is left alone


@pytest.mark.parametrize(
    ("kw", "word"),
    [
        ({"machine_start_gcode": "M104 S999"}, "izin verilmeyen"),
        ({"nozzle_temperature": 300}, "izin verilmeyen"),
        ({"layer_height": 0.05}, "aralık"),  # below the machine's min_layer_height 0.08
        ({"layer_height": 0.5}, "aralık"),  # above max_layer_height 0.32
        ({"layer_height": "abc"}, "sayı"),
        ({"layer_height": float("nan")}, "sonlu"),
        ({"layer_height": True}, "sayı"),
        ({"wall_loops": 2.5}, "tam sayı"),
        ({"wall_loops": 0}, "aralık"),
        ({"sparse_infill_density": 120}, "aralık"),
        ({"sparse_infill_pattern": "swirl"}, "geçersiz"),
        ({"enable_support": "maybe"}, "açık/kapalı"),
        ({"brim_width": -1}, "aralık"),
        ({"speed_scale": 5}, "aralık"),
    ],
)
def test_everything_else_is_rejected_with_a_clear_message(kw, word):
    with pytest.raises(OverrideError, match=word):
        ok(**kw)


def test_the_allow_list_is_data_and_covers_the_required_actions():
    for key in (
        "layer_height",
        "wall_loops",
        "sparse_infill_density",
        "sparse_infill_pattern",
        "enable_support",
        "support_type",
        "brim_width",
        "speed_scale",
    ):
        assert key in ALLOWED
