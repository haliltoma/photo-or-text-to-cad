"""Counts in station summaries carry the right Turkish suffix ("24 kontrolden 4'ü kaldı")."""

from __future__ import annotations

import pytest

from cadai_core.contracts import Check, CheckStatus
from cadai_core.stations import _text_y as T
from cadai_core.stations.build import BuildStation
from cadai_core.verify.numeric import _summary


def _checks(total: int, bad: int) -> list[Check]:
    return [
        Check(id=f"c{i}", label=f"Kontrol {i}", status=CheckStatus.FAILED, message="kötü")
        if i < bad
        else Check(id=f"c{i}", label=f"Kontrol {i}", status=CheckStatus.PASSED)
        for i in range(total)
    ]


@pytest.mark.parametrize(
    ("total", "bad", "word"),
    [(24, 4, "4'ü"), (17, 2, "2'si"), (9, 1, "1'i"), (30, 6, "6'sı"), (60, 10, "10'u")],
)
def test_summaries_use_the_suffix_of_the_spoken_count(total: int, bad: int, word: str) -> None:
    assert f"{total} kontrolden {word} kaldı" in T.visual_summary(bad, total)
    assert f"{total} kontrolden {word} kaldı" in BuildStation._gate(_checks(total, bad)).summary
    assert f"{total} kontrolden {word} kaldı" in _summary(_checks(total, bad))


def test_not_checked_count_gets_its_own_suffix() -> None:
    checks = [
        Check(id="a", label="A", status=CheckStatus.FAILED, message="x"),
        Check(id="b", label="B", status=CheckStatus.NOT_CHECKED, message="x"),
        Check(id="c", label="C", status=CheckStatus.NOT_CHECKED, message="x"),
        *[Check(id=f"p{i}", label="P", status=CheckStatus.PASSED) for i in range(3)],
    ]
    text = _summary(checks)
    assert "6 kontrolden 1'i kaldı, 2'si ölçülemedi" in text
