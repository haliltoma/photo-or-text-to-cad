import pytest

from slicer_manager.inherit import (InheritError, as_number, expected_values, first, resolve)


def loader(profiles):
    def load(name):
        return profiles[name]
    return load


def test_child_overrides_parent_and_chain_order():
    p = {
        "leaf": {"name": "leaf", "inherits": "mid", "nozzle_temperature": ["220"]},
        "mid": {"name": "mid", "inherits": "root", "layer_height": "0.2", "nozzle_temperature": ["200"]},
        "root": {"name": "root", "layer_height": "0.3", "bed": "1"},
    }
    r = resolve("leaf", loader(p))
    assert r.chain == ["leaf", "mid", "root"]
    assert r.values["nozzle_temperature"] == ["220"]      # leaf wins
    assert r.values["layer_height"] == "0.2"              # mid beats root
    assert r.values["bed"] == "1"                         # only root has it
    assert r.values["name"] == "leaf"
    assert "inherits" not in r.values


def test_lists_are_replaced_not_merged():
    p = {"a": {"inherits": "b", "x": ["1"]}, "b": {"x": ["1", "2", "3"]}}
    assert resolve("a", loader(p)).values["x"] == ["1"]


def test_include_layers_between_parent_and_own_keys():
    p = {
        "f": {"inherits": "base", "include": ["tmpl"], "own": "f"},
        "base": {"own": "base", "t": "base", "only_base": "b"},
        "tmpl": {"t": "tmpl", "own": "tmpl", "inherits": "tbase"},
        "tbase": {"from_tbase": "yes"},
    }
    r = resolve("f", loader(p))
    assert r.values["t"] == "tmpl"            # include beats parent
    assert r.values["own"] == "f"             # own keys beat include
    assert r.values["only_base"] == "b"
    assert r.values["from_tbase"] == "yes"    # include's own ancestry is resolved too
    assert set(r.chain) == {"f", "base", "tmpl", "tbase"}


def test_include_accepts_a_bare_string():
    p = {"f": {"include": "t"}, "t": {"k": "v"}}
    assert resolve("f", loader(p)).values["k"] == "v"


def test_missing_parent_is_an_error_not_a_silent_default():
    with pytest.raises(InheritError, match="gone"):
        resolve("a", loader({"a": {"inherits": "gone"}}))


def test_cycle_detected():
    with pytest.raises(InheritError, match="cycle"):
        resolve("a", loader({"a": {"inherits": "b"}, "b": {"inherits": "a"}}))


def test_depth_limit():
    p = {f"n{i}": {"inherits": f"n{i+1}"} for i in range(40)}
    p["n40"] = {}
    with pytest.raises(InheritError, match="deeper"):
        resolve("n0", loader(p))


def test_first_and_as_number():
    assert first(["220", "230"]) == "220"
    assert first("5") == "5"
    assert as_number(["220"]) == 220.0
    assert as_number("15%") == 15.0


def _profiles(bed_key="textured_plate_temp"):
    machine = {"nozzle_diameter": ["0.4"]}
    process = {"layer_height": "0.2", "initial_layer_print_height": "0.25"}
    filament = {"nozzle_temperature": ["220"], "nozzle_temperature_initial_layer": "230",
                "filament_max_volumetric_speed": ["12"], "filament_diameter": ["1.75"],
                bed_key: ["55"], bed_key + "_initial_layer": ["60"]}
    return machine, process, filament


def test_expected_values_picks_bed_key_for_plate_type():
    m, p, f = _profiles("textured_plate_temp")
    e = expected_values(m, p, f, "Textured PEI Plate")
    assert e["bed_temperature"] == 55 and e["bed_temperature_initial_layer"] == 60
    assert e["nozzle_temperature_initial_layer"] == 230 and e["layer_height"] == 0.2
    m, p, f = _profiles("hot_plate_temp")
    assert expected_values(m, p, f, "High Temp Plate")["bed_temperature"] == 55


def test_expected_values_missing_bed_key_fails_loudly():
    m, p, f = _profiles("hot_plate_temp")
    with pytest.raises(KeyError):
        expected_values(m, p, f, "Textured PEI Plate")
