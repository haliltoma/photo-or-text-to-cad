"""Message quality: numbers, direction, fix hints, Turkish decimal format."""

from __future__ import annotations

import re

import pytest

from cadai_core.contracts import CheckStatus, StationId
from cadai_core.verify import messages as M
from cadai_core.verify import verify_numeric

from .conftest import make_brief
from .families import FAMILIES

DOT_DECIMAL = re.compile(r"\d\.\d")
COMMA_DECIMAL = re.compile(r"\d,\d{2}")


def _gate(models, family, mutation):
    fam = FAMILIES[family]
    ref, bad = models.family(fam), models.family(fam, mutation)
    return verify_numeric(
        make_brief(fam, ref), bad.result.measurements, bad.result.features, bad.stl
    )


def _check(gate, id_):
    return next(c for c in gate.checks if c.id == id_)


def test_hole_position_message_has_deviation_amount_and_direction(models):
    c = _check(_gate(models, "plate", "hole_shifted_0.5"), "hole.1.position")
    assert c.status is CheckStatus.FAILED
    assert "0,50 mm +X yönünde" in c.message
    assert "tolerans ±0,20 mm" in c.message
    assert "(10,00; 10,00; 5,00)" in c.message  # expected
    assert "(10,50; 10,00; 5,00)" in c.message  # measured
    assert "X yönünde" in c.fix_hint and "−0,50 mm kaydırın" in c.fix_hint
    assert "mm mm" not in c.fix_hint and "((" not in c.fix_hint


def test_direction_text_names_sign_and_axis():
    assert M.direction((-2.6, 0.0, 0.0)) == "2,60 mm −X yönünde"
    assert M.direction((0.0, 0.0, 1.0)) == "1,00 mm +Z yönünde"
    assert "(" in M.direction((1.0, 1.0, 0.0))  # diagonal: per-axis components
    assert M.num(-0.001) == "0,00" and M.num(-3.456) == "−3,46"


def test_size_hint_names_the_brief_parameter(models):
    c = _check(_gate(models, "plate", "size_2pct"), "size.x")
    assert "length" in c.fix_hint and "60,00 mm" in c.fix_hint
    assert "Beklenen 60,00 mm, ölçülen 61,20 mm" in c.message


def test_wall_hint_names_the_parameter(models):
    gate = _gate(models, "shell_box", "wall_1.6_not_1.2")
    c = _check(gate, "wall.floor")
    assert "wall parametresini 1,20 mm yapın" in c.fix_hint
    assert "1,60" in c.message


def test_missing_hole_message_names_the_nearest_hole(models):
    c = _check(_gate(models, "plate", "hole_missing"), "hole.3.position")
    assert "bulunamadı" in c.message and "en yakın delik şurada" in c.message


def test_summary_counts_and_names_failures(models):
    gate = _gate(models, "plate", "hole_shifted_0.5")
    assert re.fullmatch(r"\d+ kontrolden 1'i kaldı: Delik 1 konumu\.", gate.summary), gate.summary


@pytest.mark.parametrize(
    "family,mutation",
    [(f, m) for f, fam in FAMILIES.items() for m in list(fam.mutations)[:3]],
)
def test_every_failed_check_is_complete_and_turkish_formatted(family, mutation, all_models):
    gate = _gate(all_models, family, mutation)
    assert not gate.passed
    for c in gate.checks:
        texts = [c.label, c.message or "", c.fix_hint or "", gate.summary]
        for t in texts:
            assert not DOT_DECIMAL.search(t), f"{c.id}: dot decimal in {t!r}"
        if c.status is CheckStatus.PASSED:
            continue
        assert c.fix_hint and c.fix_hint.strip()
        assert c.message
        if c.id != "solids":
            assert COMMA_DECIMAL.search(c.message + c.fix_hint), c.id
        assert c.fix_station is StationId.BUILD and c.waivable is False
        if c.status is CheckStatus.FAILED:
            assert c.expected is not None and c.tolerance is not None
            assert c.unit


# ---- Turkish suffix after a number: the vowel follows how the number is READ

_POSS_TABLE = {
    0: "0'ı",
    1: "1'i",
    2: "2'si",
    3: "3'ü",
    4: "4'ü",
    5: "5'i",
    6: "6'sı",
    7: "7'si",
    8: "8'i",
    9: "9'u",
    10: "10'u",
    11: "11'i",
    12: "12'si",
    13: "13'ü",
    14: "14'ü",
    15: "15'i",
    16: "16'sı",
    17: "17'si",
    18: "18'i",
    19: "19'u",
    20: "20'si",
    21: "21'i",
    22: "22'si",
    23: "23'ü",
    24: "24'ü",
    25: "25'i",
    26: "26'sı",
    27: "27'si",
    28: "28'i",
    29: "29'u",
    30: "30'u",
    31: "31'i",
    39: "39'u",
    40: "40'ı",
    41: "41'i",
    49: "49'u",
    50: "50'si",
    56: "56'sı",
    59: "59'u",
    60: "60'ı",
    66: "66'sı",
    69: "69'u",
    70: "70'i",
    77: "77'si",
    79: "79'u",
    80: "80'i",
    88: "88'i",
    89: "89'u",
    90: "90'ı",
    99: "99'u",
    100: "100'ü",
    101: "101'i",
    102: "102'si",
    103: "103'ü",
    106: "106'sı",
    110: "110'u",
    120: "120'si",
    140: "140'ı",
    150: "150'si",
    160: "160'ı",
    170: "170'i",
    190: "190'ı",
    200: "200'ü",
    300: "300'ü",
    999: "999'u",
    1000: "1000'i",
    1001: "1001'i",
    1002: "1002'si",
    1003: "1003'ü",
    1006: "1006'sı",
    1010: "1010'u",
    1040: "1040'ı",
    1050: "1050'si",
    1100: "1100'ü",
    1500: "1500'ü",
    2000: "2000'i",
    2024: "2024'ü",
    3000: "3000'i",
    5500: "5500'ü",
    9000: "9000'i",
    9999: "9999'u",
}


@pytest.mark.parametrize(("n", "expected"), sorted(_POSS_TABLE.items()))
def test_possessive_suffix_follows_the_reading_of_the_number(n, expected):
    assert M.poss(n) == expected


def test_possessive_suffix_is_defined_for_every_number_up_to_9999():
    for n in range(10000):
        word = M.poss(n)
        assert word.startswith(f"{n}'") and word[len(str(n)) + 1 :] in {
            "i",
            "ı",
            "u",
            "ü",
            "si",
            "sı",
            "su",
            "sü",
        }
