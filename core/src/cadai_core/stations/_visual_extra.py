"""The checklist item for everything the structured brief does not list.

The visual checklist is derived from ``holes[]`` and ``slots[]``, so a feature that only the
summary sentence or the user's text mentions (36 dimples, ribs, posts, a groove) never reached
the AI's eyes. This adds ONE general item, ``other_features``, when

* the summary / title / user text names a feature family (dimple, rib, post, groove, fillet,
  chamfer, thread, emboss, fin, lip, and holes or slots when the brief lists none) that no
  structured expectation of the brief covers, and/or
* the B-rep shows a clearly repeated family (3 or more spherical dimples or domes, or partly
  cut cylinders) that no brief expectation accounts for.

Thresholds are deliberately high: a plain plate with its holes listed gets no such item.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from cadai_core.backends.api import Feature
from cadai_core.brief import DesignBrief
from cadai_core.contracts import CheckStatus, Run, StationId

ITEM_ID = "other_features"
#: B-rep families are reported from this many surfaces up (a single dimple is a detail, not a
#: pattern the brief forgot).
MIN_FAMILY = 3
QUOTE_LIMIT = 220


@dataclass(frozen=True)
class _Family:
    key: str
    pattern: re.Pattern[str]
    tr: str
    en: str


def _f(key: str, pattern: str, tr: str, en: str) -> _Family:
    return _Family(key, re.compile(pattern), tr, en)


# Matched on the lower-cased text (Turkish stems and English words).
FAMILIES: tuple[_Family, ...] = (
    _f("dimple", r"çukur|gömük|dimple|küresel|spheric|\bdent\b|kubbe|dome", "çukur", "dimple"),
    _f("rib", r"nervür|kaburga|\bribs?\b|gusset", "nervür", "rib"),
    _f("post", r"direk|direğ|\bposts?\b|\bboss(es)?\b|standoff|burç|burcu", "direk", "post"),
    _f("groove", r"\boluk|\boluğ|\bkanal|groove|channel|o-ring", "oluk", "groove"),
    _f("fillet", r"yuvarlat|fillet|yarıçap|radius", "yuvarlatma", "fillet"),
    _f("chamfer", r"\bpah|chamfer", "pah", "chamfer"),
    _f("thread", r"\bdiş|vida dişi|thread", "diş", "thread"),
    _f("emboss", r"kabartma|\byazı|emboss|engrav|\blogo", "yazı/kabartma", "text or emboss"),
    _f("fin", r"kanatçık|kanatçığ|soğutucu kanat|\bfins?\b", "kanatçık", "fin"),
    _f("lip", r"dudak|dudağ|\blips?\b|flanş|flange", "dudak/flanş", "lip or flange"),
    _f("slot", r"\byuva|slot|pencere|window|havalandırma|\bvents?\b", "yuva", "slot or window"),
    _f("hole", r"\bdelik|deliği|delikli|\bholes?\b|\bbore", "delik", "hole"),
)


def _lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _covered(fam: _Family, brief: DesignBrief) -> bool:
    ex = brief.expectations
    if fam.key == "hole":
        return bool(ex.holes)
    if fam.key == "slot":
        return bool(ex.slots)
    kinds = {m.kind for x in (*ex.holes, *ex.slots) if (m := x.mouth) is not None}
    if fam.key in ("chamfer", "fillet"):
        return fam.key in kinds
    return False


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def text_families(brief: DesignBrief, texts: Sequence[str]) -> tuple[list[_Family], str]:
    """The uncovered feature families the descriptions name, and the sentence(s) naming them."""
    found: list[_Family] = []
    quote: list[str] = []
    # the summary says it best; the title and the user's own words only add what it leaves out
    for src in (brief.summary, *texts, brief.title):
        if src == brief.title and quote:
            break
        for sentence in _sentences(src):
            low = _lower(sentence)
            hit = [f for f in FAMILIES if f.pattern.search(low) and not _covered(f, brief)]
            if not hit:
                continue
            for f in hit:
                if f not in found:
                    found.append(f)
            if sentence not in quote and len(quote) < 2:
                quote.append(sentence)
    joined = " ".join(quote)
    if len(joined) > QUOTE_LIMIT:
        joined = joined[: QUOTE_LIMIT - 1].rsplit(" ", 1)[0] + " …"
    return found, joined


def brep_families(
    brief: DesignBrief, features: Sequence[Feature]
) -> list[tuple[str, int, str, str]]:
    """``(key, count, tr, en)`` of repeated B-rep surfaces that no brief expectation covers."""
    out: list[tuple[str, int, str, str]] = []
    pits = sum(1 for f in features if f.kind == "sphere_pit")
    bumps = sum(1 for f in features if f.kind == "sphere_bump")
    if pits >= MIN_FAMILY:
        out.append(
            ("sphere_pit", pits, f"{pits} küresel çukur yüzeyi", f"{pits} concave spherical")
        )
    if bumps >= MIN_FAMILY:
        out.append(
            ("sphere_bump", bumps, f"{bumps} küresel çıkıntı yüzeyi", f"{bumps} convex spherical")
        )
    partial = sum(1 for f in features if f.kind == "cylinder_partial")
    if partial >= MIN_FAMILY:
        out.append(
            ("partial", partial, f"{partial} kısmi silindir yüzeyi", f"{partial} partial-cylinder")
        )
    return out


def unlisted_features(run: Run) -> int:
    """How many holes the model has that the brief never listed, as the numeric gate counted
    them. With ``features_exhaustive`` false this is only a warning there; it is reported by
    its number (the delivery report) and asked about in the visual checklist."""
    latest = run.station(StationId.NUMERIC_VERIFY).latest
    for c in latest.gate.checks if latest is not None and latest.gate else ():
        if c.id == "holes.extra" and c.status is CheckStatus.FAILED and isinstance(c.actual, int):
            return c.actual
    return 0


def other_features_texts(
    brief: DesignBrief,
    features: Sequence[Feature],
    texts: Sequence[str],
    unlisted: int = 0,
) -> tuple[str, str] | None:
    """``(english for the AI, Turkish for the user)`` of the general item, or None."""
    fams, quote = text_families(brief, texts)
    shapes = brep_families(brief, features)
    if not fams and not shapes and not unlisted:
        return None
    en = "other features of the description that the structured list does not cover: do they show in the model as described?"
    tr = "Tarifteki diğer özellikler görünüyor mu?"
    if fams:
        names_en = ", ".join(f.en for f in fams)
        names_tr = ", ".join(f.tr for f in fams)
        en += f" Families named: {names_en}. Brief sentence: «{quote}». Note what you see; ok:false if it differs."
        tr += f" (özet cümlesi: {quote}; ilgili özellikler: {names_tr})"
    if unlisted:
        en += (
            f" The numeric gate counted {unlisted} hole(s) in the model that the brief does not "
            "list (features_exhaustive is false): are they where the description wants them? "
            "ok:false if they should not be there."
        )
        tr += f" Modelde özetin saymadığı {unlisted} özellik var; tarifte olmalı mı?"
    for _key, _n, t, e in shapes:
        en += f" The model has {e} surfaces no brief item accounts for: does that match the description?"
        tr += f" Modelde {t} var; tarifle uyuşuyor mu?"
    return en, tr
