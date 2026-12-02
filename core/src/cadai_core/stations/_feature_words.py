"""Feature words: the summary talks about a feature, the structured brief must check it.

The approval card is a sentence the user reads and the numeric gate is a list the machine
checks. When the two disagree ("boydan boya delikli" with ``holes=[]`` and no probe point) the
user approves a promise nothing measures. ``missing_features`` finds those disagreements.

The word list is DATA (``FEATURE_KINDS``), kept small on purpose: every entry costs false
alarms. A word counts only where a feature is claimed to exist: a negation next to it ("delik
yok", "deliksiz", "no holes") cancels it. A kind is satisfied by any of the structured
expectations in ``satisfied_by``; they are generous, because a hole may be checked by a hole
entry, a slot entry or an empty probe point in it, and the aim is a missing check, not a
perfect one. Tests run the list over the real briefs and recipes of the bench parts.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from cadai_core.brief import DesignBrief


@dataclass(frozen=True)
class FeatureKind:
    key: str
    #: Turkish phrase for the message: "{plural} ... {what}".
    tr_plural: str
    tr_missing: str
    #: Regex over the lower-cased text (Turkish letters kept: "dış" is not "diş").
    pattern: re.Pattern[str]
    #: Fields of ``Expectations`` any of which, when not empty, checks the feature.
    satisfied_by: tuple[str, ...]


def _k(key: str, plural: str, missing: str, pattern: str, by: tuple[str, ...]) -> FeatureKind:
    return FeatureKind(key, plural, missing, re.compile(pattern), by)


# "cep" is a pocket, but "cep telefonu" is a phone; "deler" (a verb) is not listed.
FEATURE_KINDS: tuple[FeatureKind, ...] = (
    _k(
        "hole",
        "deliklerden",
        "denetlenecek delik (holes[]), uzun delik ya da deliğin içinde boş nokta",
        r"\bdelik|\bdeliğ|\bholes?\b|\bbores?\b|\bhavşa|\bcountersunk|\bcountersink|\bcounterbore",
        ("holes", "slots", "void_points", "sections"),
    ),
    _k(
        "slot",
        "yuva, cep ya da kanallardan",
        "denetlenecek yuva (slots[]), boş nokta ya da kesit",
        r"\byuva|\bslots?\b|\bcep(?:ler\w*|i|e|te)?\b(?!\s+telefon)|\bpockets?\b|\bkanal"
        r"|\bchannels?\b|\bgrooves?\b|\boluk|\boluğ|\bpencere|\bwindows?\b|\bhavalandırma"
        r"|\bvents?\b",
        ("slots", "holes", "void_points", "sections", "walls"),
    ),
    _k(
        "thread",
        "dişlerden",
        "denetlenecek delik (holes[]), boş nokta ya da kesit",
        r"\bdiş(?:li|ler\w*|i)?\b|\bthreads?\b|\bthreaded\b",
        ("holes", "void_points", "sections"),
    ),
    _k(
        "hollow",
        "içi boş bölümlerden ya da kabuktan",
        "denetlenecek boş nokta, kesit, duvar kalınlığı (walls[]) ya da min_wall_mm",
        r"\biçi boş|\biç boşluk|\bboşluklu|\bkabuk|\bshell\b|\bhollow|\bcavit",
        ("void_points", "sections", "walls", "min_wall_mm"),
    ),
)

#: A word is cancelled by a negation right after it or just before it (same clause).
_AFTER = re.compile(
    r"^[\s,]*(?:\w+\s+){0,3}?(?:yok|yoktur|içermez|bulunmaz|bulunmuyor|olmayacak|olmasın"
    r"|istenmiyor|açılmayacak|değil)\b"
)
_BEFORE = re.compile(r"\b(?:no|without|hiç|hiçbir|not)\s+(?:\w+\s+){0,2}$")
_SIZ = re.compile(r"(?:siz|sız|suz|süz)$")
_CLAUSE = re.compile(r"[.;:!?\n]")


def _lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _negated(low: str, start: int) -> bool:
    word = re.match(r"\w+", low[start:])
    assert word is not None
    if _SIZ.search(word.group(0)):  # "deliksiz"
        return True
    after = _CLAUSE.split(low[start + word.end() :][:60], 1)[0]
    before = _CLAUSE.split(low[max(0, start - 30) : start])[-1]
    return _AFTER.match(after) is not None or _BEFORE.search(before) is not None


def _mentions(kind: FeatureKind, text: str) -> str | None:
    """The sentence of ``text`` that claims the feature, or None."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        low = _lower(sentence)
        for m in kind.pattern.finditer(low):
            if not _negated(low, m.start()):
                return sentence.strip()
    return None


def _has(brief: DesignBrief, field: str) -> bool:
    return bool(getattr(brief.expectations, field))


@dataclass(frozen=True)
class MissingFeature:
    kind: FeatureKind
    quote: str


def missing_features(brief: DesignBrief, texts: Sequence[str] = ()) -> list[MissingFeature]:
    """Features the summary, the title or the user's texts name that no structured
    expectation of the brief would measure."""
    out: list[MissingFeature] = []
    sources = (brief.summary, brief.title, *texts)
    for kind in FEATURE_KINDS:
        if any(_has(brief, f) for f in kind.satisfied_by):
            continue
        for src in sources:
            quote = _mentions(kind, src)
            if quote is not None:
                out.append(MissingFeature(kind, quote))
                break
    return out
