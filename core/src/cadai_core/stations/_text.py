"""User-visible text of the INTAKE, ANALYSIS and ROUTE stations, in one place.

Code, comments and test names are English; every label, message, question and fix hint the
user sees is Turkish and lives here. The only English prose here is the *instructions for the
AI* (``initial_instructions`` and ``revision_instructions``): they must fit
``WorkRequest.instructions`` (1200 characters) in the worst case.

Numbers use the Turkish decimal comma and the helpers of ``verify.messages``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from cadai_core.brief import DesignBrief, Dim, Hole, Mouth, Slot, Source
from cadai_core.verify.messages import MINUS, num, vec

# --------------------------------------------------------------------------- numbers


def short(x: float) -> str:
    """Up to three decimals without trailing zeros: 4,5 / 40 / 0,125."""
    return num(x, 3).rstrip("0").rstrip(",") or "0"


def unit_text(unit: str) -> str:
    """Unit suffix with its leading space; a count (pieces) has none."""
    return {"deg": "°", "count": ""}.get(unit, " mm")


def dim_text(d: Dim) -> str:
    return f"{short(d.value)}{unit_text(d.unit)}"


def clip(text: str, limit: int) -> str:
    """Shorten to ``limit`` characters, marking the cut with an ellipsis."""
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


# --------------------------------------------------------------------------- INTAKE

INTAKE_LABEL = {
    "present": "Girdi var",
    "readable": "Girdiler okunabilir",
    "images": "Görsel girdiler",
    "small": "Görsel çözünürlüğü",
}

INTAKE_MSG = {
    "none": "Bu çalıştırmaya hiç girdi eklenmemiş.",
    "none_hint": (
        "Bir metin açıklaması, fotoğraf, eskiz ya da model dosyası ekleyin "
        "(line add_input), sonra kabul istasyonunu yeniden çalıştırın."
    ),
    "present_ok": "{n} girdi var.",
    "unreadable": "{name}: {why}",
    "unreadable_hint": "Dosyayı yeniden ekleyin ya da geçerli bir dosyayla değiştirin.",
    "why_missing": "dosya bulunamadı",
    "why_empty": "dosya boş",
    "why_blank": "metin boş ya da yalnızca boşluklardan oluşuyor",
    "why_not_utf8": "metin UTF-8 olarak okunamadı",
    "why_io": "dosya okunamadı ({error})",
    "image_bad": "{name}: {why}",
    "image_hint": "Görseli PNG ya da JPEG olarak yeniden kaydedip ekleyin.",
    "image_unreadable": "görsel çözülemedi ya da desteklenmeyen biçim",
    "image_format": "desteklenmeyen görsel türü ({format})",
    "image_dims": "görsel boyutu geçersiz",
    "image_huge": "görsel çok büyük (piksel sayısı sınırı aşıyor)",
    "images_ok": "{n} görsel okunabilir.",
    "images_none": "Görsel girdi yok.",
    "small": "{name}: kısa kenar {short_side} px (en az {minimum} px önerilir).",
    "small_hint": "Daha yüksek çözünürlüklü bir görsel ekleyin; ölçü ve ayrıntı okunmayabilir.",
    "small_unknown": "{name}: görselin boyutu okunamadı; çözünürlük denetlenemedi.",
    "small_ok": "Görseller yeterince büyük.",
    "summary_ok": "Girdiler kabul edildi ({n}).",
    "summary_fail": "Girdiler kabul edilemedi: {n} engelleyici sorun.",
}

# --------------------------------------------------------------------------- ANALYSIS: gate

ANALYSIS_LABEL = {
    "valid": "Özet geçerli",
    "consistent": "Özet tutarlı",
    "ready": "Özet hazır",
    "approved": "Kullanıcı onayı",
    "schema": "Şema hatası",
    "finite": "Sayılar sonlu",
    "positive": "Ölçüler pozitif",
    "tolerance": "Toleranslar ölçüden küçük",
    "hole_fit": "Delikler parçaya sığıyor",
    "holes_in_box": "Delik konumları sınır kutusunda",
    "points_in_box": "Noktalar sınır kutusunda",
    "box_position": "Mutlak konum denetimi",
    "volume": "Beklenen hacim",
    "points_overlap": "Katı ve boş noktalar çakışmıyor",
    "hole_probe": "Deliklerde boş nokta",
    "points_margin": "Noktalar yüzeylerden uzak",
    "route_inputs": "Yol ve girdiler",
    "question_ids": "Soru kimlikleri",
    "user_values": "Kullanıcının onayladığı değerler",
    "features_missing": "Özetin söz ettiği özellikler denetleniyor",
    "verifiable": "İç şekil denetlenebiliyor",
}

ANALYSIS_MSG = {
    "no_utf8": "gönderim UTF-8 metin değil",
    "not_json": "geçerli JSON değil (satır {line}, sütun {col}): {why}",
    "not_object": "en üst düzey değer bir JSON nesnesi olmalı (DesignBrief)",
    "schema_version": "schema_version {got} desteklenmiyor; {want} yazın",
    "schema_hint": (
        "Özeti şemaya uygun düzeltip yeniden gönderin; şema için "
        "project {action:'guide', topic:'brief'} çağırın."
    ),
    "schema_summary": "Tasarım özeti şemaya uymuyor: {n} hata.",
    "more_errors": " ve {n} hata daha",
    "consistent_hint": "Özeti düzeltip yeniden gönderin, sonra analiz istasyonunu yeniden çalıştırın.",
    "finite": "Sonlu olmayan sayı (NaN ya da sonsuz): {where}.",
    "positive": "Pozitif olması gereken ölçüler: {where}.",
    "tolerance": "Tolerans ölçüden küçük olmalı: {where}.",
    "hole_fit": "Delik parçaya sığmıyor ya da ekseni geçersiz: {where}.",
    "holes_in_box": "Delik konumu parçanın sınır kutusunun dışında: {where}.",
    "points_in_box": "Nokta parçanın sınır kutusunun dışında: {where}.",
    "box_unknown": (
        "bbox_min verilmediği için delik ve nokta konumları mutlak olarak denetlenemedi."
    ),
    "box_unknown_hint": "expectations.bbox_min değerini (yerleşime göre mutlak) ekleyin.",
    "volume_big": "Beklenen hacim ({vol} mm³) sınır kutusu hacminden ({box} mm³) büyük.",
    "volume_hint": "volume_mm3 değerini düzeltin; parça sınır kutusundan fazla hacimde olamaz.",
    "points_overlap": "Aynı konumda hem katı hem boş nokta var: {where}.",
    "hole_probe": (
        "Şu deliklerin içinde boş nokta yok: {where}. Deliğin boydan boya açık olduğunu "
        "B-rep'ten ayrı, mesh üzerinde bağımsız doğrulayan şey bu boş noktadır."
    ),
    "hole_probe_hint": "Her delik için delik ekseni üzerinde, yüzeylerden en az 0,5 mm uzakta bir boş nokta ekleyin.",
    "points_margin": "Yüzeye 0,5 mm'den yakın nokta: {where}.",
    "points_margin_hint": "Noktaları yüzeylerden en az 0,5 mm uzağa taşıyın.",
    "route_inputs": "{why}",
    "question_ids": "open_questions kimlikleri 'brief.' ile başlayamaz ve benzersiz olmalı: {where}.",
    "user_values": ("Kullanıcının onayladığı değer değiştirilmiş: {where}."),
    "user_values_hint": (
        "Kullanıcının onayladığı değeri geri yazın. Kullanıcı gerçekten başka bir değer "
        "istiyorsa özeti düzeltme isteğiyle ona yeniden sorulmasını sağlayın."
    ),
    "user_value_item": "{label}: kullanıcı {answered} dedi, gönderimde {submitted}",
    "features_missing": "Özet, denetime girmeyen özelliklerden söz ediyor: {where}.",
    "features_missing_item": "özet {what} söz ediyor ama {missing} tanımlanmamış («{quote}»)",
    "features_hint": (
        "Özetin söz ettiği her özellik için yapılandırılmış beklenti ekleyin (delik: holes[] ve "
        "içinde void_points; yuva: slots[]; boşluk ve duvar: void_points, sections, walls). "
        "Özellik gerçekte yoksa özet cümlesinden çıkarın. Konu 'brief_features' kılavuzunda."
    ),
    "verifiable": (
        "Özet yalnızca dış ölçüleri denetletiyor: hacim, nokta, delik, yuva, kesit ya da duvar "
        "beklentisi yok; içi yanlış bir model 'doğrulandı' sayılırdı."
    ),
    "verifiable_hint": (
        "En az volume_mm3 ekleyin (dolu bir blok için de hesaplanır); parçada iç şekil varsa "
        "ayrıca solid_points, void_points, holes, slots ya da sections yazın."
    ),
    "consistent_ok": "Özet kendi içinde tutarlı.",
    "consistent_fail": "Tasarım özeti tutarsız: {n} engelleyici sorun.",
    "ready_ok": "Kritik değerlerin hepsi kaynaklı ve açık soru yok.",
    "approved_ok": "Kullanıcı özeti onayladı.",
    "approved_skipped": "Bu hatta kullanıcı onayı istenmiyor.",
    "pass": "Tasarım özeti hazır ve onaylandı.",
}

# --------------------------------------------------------------------------- ANALYSIS: questions

SOURCE_TR = {
    Source.USER: "kullanıcı",
    Source.STANDARD: "standart",
    Source.DERIVED: "hesaplandı",
    Source.INFERRED: "tahmin",
}
AXES = ("X", "Y", "Z")
APPROVE_OPTION = "Onayla"


def size_label(i: int) -> str:
    return f"{AXES[i]} boyutu"


def hole_diameter_label(hole_id: str) -> str:
    return f"Delik {hole_id} çapı"


def hole_depth_label(hole_id: str) -> str:
    return f"Delik {hole_id} derinliği"


def wall_label(wall_id: str) -> str:
    return f"Duvar {wall_id} kalınlığı"


def slot_label(slot_id: str, what: str) -> str:
    word = {"width": "genişliği", "length": "uzunluğu", "depth": "derinliği"}[what]
    return f"Uzun delik {slot_id} {word}"


def mouth_label(owner_id: str, what: str) -> str:
    word = {"diameter": "çapı", "depth": "derinliği"}[what]
    return f"{owner_id} ağzı {word}"


def confirm_text(
    label: str, d: Dim, *, misunderstood: str | None, not_in_text: bool = False
) -> str:
    if not_in_text:  # marked "user", but the number is nowhere in what the user wrote
        text = f"Bu değer sizin yazdığınız metinde bulunamadı: {label} {dim_text(d)}. Doğru mu?"
    else:
        text = f"{label} {dim_text(d)} olarak tahmin edildi. Doğru mu?"  # a count has no unit
    hint = {"deg": "ör. 45°", "count": "ör. 4"}.get(d.unit, "ör. 4,8 mm")
    text += f" Doğruysa seçeneği seçin; değilse doğru değeri yazın ({hint})."
    if d.note:
        text += f" Not: {clip(d.note, 160)}"
    if misunderstood is not None:
        text = f"Yanıtınız anlaşılamadı («{clip(misunderstood, 40)}»). " + text
    return text


def confirm_option(d: Dim) -> str:
    return f"Evet, {dim_text(d)}"


AXIS_WORDS = {
    (0, 0, -1): "yukarıdan aşağı",
    (0, 0, 1): "aşağıdan yukarı",
    (1, 0, 0): "+X yönünde",
    (-1, 0, 0): "−X yönünde",
    (0, 1, 0): "+Y yönünde",
    (0, -1, 0): "−Y yönünde",
}
MOUTH_WORDS = {
    "chamfer": "pahlı",
    "countersink": "havşalı",
    "counterbore": "kademeli (counterbore)",
    "fillet": "yuvarlatılmış ağızlı",
}


def axis_text(axis: Sequence[float]) -> str:
    """Axis direction in words: the six straight ones by name, a slanted one by its angle."""
    n = math.sqrt(sum(c * c for c in axis)) or 1.0
    u = tuple(c / n for c in axis)
    key = tuple(round(c) for c in u)
    if all(abs(a - b) < 0.02 for a, b in zip(u, key, strict=True)) and key in AXIS_WORDS:
        return AXIS_WORDS[key]
    k = max(range(3), key=lambda i: abs(u[i]))
    angle = math.degrees(math.acos(min(1.0, abs(u[k]))))
    return f"{AXES[k]} ekseninden {num(angle, 0)}° eğik, yön {vec(u)}"


def mouth_text(m: Mouth | None) -> str:
    if m is None:
        return ""
    parts = []
    if m.diameter is not None:
        parts.append(f"Ø{dim_text(m.diameter)}")
    if m.depth is not None:
        parts.append(f"derinlik {dim_text(m.depth)}")
    if m.angle_deg is not None:
        parts.append(f"{short(m.angle_deg)}°")
    return f"{MOUTH_WORDS[m.kind]} ağız ({', '.join(parts)})"


def _hole_line(h: Hole) -> str:
    kind = (
        "boydan boya" if h.through else (f"kör, derinlik {dim_text(h.depth)}" if h.depth else "kör")
    )
    out = f"{h.id}: Ø{dim_text(h.diameter)}, konum {vec(h.position)}, {kind}, {axis_text(h.axis)}"
    if h.mouth is not None:
        out += f", {mouth_text(h.mouth)}"
    return out


def _slot_line(sl: Slot) -> str:
    kind = (
        "boydan boya"
        if sl.through
        else (f"kör, derinlik {dim_text(sl.depth)}" if sl.depth else "kör")
    )
    if sl.shape == "rect":
        corner = (
            f", köşe yarıçapı {dim_text(sl.corner_radius)}"
            if sl.corner_radius is not None
            else ", keskin köşeli"
        )
        what = f"dikdörtgen yuva, genişlik {dim_text(sl.width)}, uzunluk {short(sl.overall_length)} mm{corner}"
    else:
        what = f"uzun delik, genişlik {dim_text(sl.width)}, uzunluk {short(sl.overall_length)} mm"
    out = (
        f"{sl.id}: {what}, merkez {vec(sl.centre_point)}, uzun yön "
        f"{axis_text(sl.long_direction)}, {kind}, {axis_text(sl.axis)}"
    )
    if sl.mouth is not None:
        out += f", {mouth_text(sl.mouth)}"
    return out


# ---- grouping of look-alike features (the approval card)

_NUM_KEY = 3


def _spacing(values: list[float]) -> float | None:
    """The common step of evenly spaced values, or None."""
    if len(values) < 3:
        return None
    steps = {round(b - a, 3) for a, b in pairwise(values)}
    return steps.pop() if len(steps) == 1 else None


def positions_text(points: Sequence[Sequence[float]]) -> str:
    """Where a group of look-alike features sits, in one phrase.

    A full grid of per-axis values is described per axis ("X = −15 … 15 (6 mm aralıkla), Y = −25
    / 25"); anything else is listed point by point when short, else by its ranges.
    """
    pts = [tuple(round(float(c), _NUM_KEY) for c in p) for p in points]
    per_axis = [sorted({p[i] for p in pts}) for i in range(3)]
    grid = len(pts) == len(per_axis[0]) * len(per_axis[1]) * len(per_axis[2])
    if not grid:
        if len(pts) <= 6:
            return "konumlar " + ", ".join(vec(p) for p in sorted(pts))
        spans = ", ".join(
            f"{AXES[i]} {short(per_axis[i][0])} … {short(per_axis[i][-1])}"
            for i in range(3)
            if len(per_axis[i]) > 1
        )
        return f"{len(pts)} konum ({spans}; dizilim düzensiz, tam liste özet dosyasında)"
    parts = []
    for i, vals in enumerate(per_axis):
        if len(vals) == 1:
            parts.append(f"{AXES[i]} = {short(vals[0])}")
            continue
        step = _spacing(vals)
        if step is not None:
            parts.append(
                f"{AXES[i]} = {short(vals[0])} … {short(vals[-1])} "
                f"({short(step)} mm aralıkla, {len(vals)} konum)"
            )
        elif len(vals) <= 6:
            parts.append(f"{AXES[i]} = " + " / ".join(short(v) for v in vals))
        else:
            parts.append(f"{AXES[i]} = {short(vals[0])} … {short(vals[-1])} ({len(vals)} konum)")
    return ", ".join(parts)


def _hole_key(h: Hole) -> tuple:
    return (
        round(h.diameter.value, 4),
        h.through,
        h.depth.value if h.depth else None,
        tuple(round(c, 3) for c in h.axis),
        mouth_text(h.mouth),
    )


def _slot_key(s: Slot) -> tuple:
    return (
        s.shape,
        round(s.width.value, 4),
        round(s.overall_length, 4),
        tuple(round(c, 3) for c in s.long_direction),
        s.through,
        s.depth.value if s.depth else None,
        s.corner_radius.value if s.corner_radius else None,
        mouth_text(s.mouth),
    )


def _grouped(items: Sequence[Any], key, one, many) -> list[str]:
    """One line per run of look-alike items (first-seen order); a lone item keeps its own line."""
    groups: dict[tuple, list[Any]] = {}
    for it in items:
        groups.setdefault(key(it), []).append(it)
    return [one(g[0]) if len(g) == 1 else many(g) for g in groups.values()]


def _holes_many(g: Sequence[Hole]) -> str:
    h = g[0]
    kind = (
        "boydan boya" if h.through else (f"kör, derinlik {dim_text(h.depth)}" if h.depth else "kör")
    )
    out = (
        f"{h.id} … {g[-1].id}: {len(g)} delik, Ø{dim_text(h.diameter)}, {kind}, "
        f"{axis_text(h.axis)}; {positions_text([x.position for x in g])}"
    )
    if h.mouth is not None:
        out += f", {mouth_text(h.mouth)}"
    return out


def _slots_many(g: Sequence[Slot]) -> str:
    s = g[0]
    kind = (
        "boydan boya" if s.through else (f"kör, derinlik {dim_text(s.depth)}" if s.depth else "kör")
    )
    word = "dikdörtgen yuva" if s.shape == "rect" else "uzun delik"
    corner = ""
    if s.shape == "rect":
        corner = (
            f", köşe yarıçapı {dim_text(s.corner_radius)}"
            if s.corner_radius is not None
            else ", keskin köşeli"
        )
    axes = sorted({axis_text(x.axis) for x in g})
    out = (
        f"{s.id} … {g[-1].id}: {len(g)} {word}, {dim_text(s.width)} x {short(s.overall_length)} mm"
        f"{corner}, uzun yön {axis_text(s.long_direction)}, {kind}, {' / '.join(axes)}; "
        f"{positions_text([x.centre_point for x in g])}"
    )
    if s.mouth is not None:
        out += f", {mouth_text(s.mouth)}"
    return out


def _wall_lines(brief: DesignBrief) -> list[str]:
    ex = brief.expectations
    by: dict[str, int] = {}
    for w in ex.walls:
        key = f"{dim_text(w.thickness)}"
        by[key] = by.get(key, 0) + 1
    out = [f"Duvar kalınlığı {k}: {n} noktada denetlenecek" for k, n in by.items()]
    if ex.sections:
        out.append(f"Kesit alanı: {len(ex.sections)} kesitte denetlenecek")
    if ex.min_wall_mm is not None:
        out.append(f"En ince duvar en az {short(ex.min_wall_mm)} mm olmalı")
    return out


def coverage_lines(brief: DesignBrief) -> list[str]:
    """What the finished model will be measured against, and what it will NOT be.

    The approval card is the user's only look at the contract between the summary and the
    numeric gate: a feature the summary names but no expectation lists is not measured, and
    the card says so instead of letting the sentence imply it."""
    ex = brief.expectations
    walls = len(ex.walls) + len(ex.sections) + (1 if ex.min_wall_mm is not None else 0)
    interior = bool(ex.holes or ex.slots or ex.solid_points or ex.void_points or walls)
    volume = "var" if ex.volume_mm3 is not None else "YOK"
    parts = [
        "dış ölçüler (3)",
        f"hacim ({volume})",
        f"delikler ({len(ex.holes)})",
        f"uzun delikler/yuvalar ({len(ex.slots)})",
        f"nokta kontrolleri ({len(ex.solid_points)} dolu / {len(ex.void_points)} boş)",
        f"duvar/kesit ({walls})",
    ]
    lines = ["Bu model şunlara karşı ölçülecek: " + ", ".join(parts) + "."]
    lines.append("Listelenmeyen özellikler ÖLÇÜLMEYECEK.")
    if not interior:
        only = "dış ölçüler" if ex.volume_mm3 is None else "dış ölçüler ve hacim"
        lines.insert(0, f"UYARI: Yalnızca {only} denetlenecek; iç şekil doğrulanmayacak.")
    if ex.features_exhaustive:
        lines.append("Tam liste: evet (listede olmayan tam delik hata sayılır).")
    else:
        lines.append(
            "Tam liste: hayır (listede olmayan delikler yalnızca uyarı olur; modelde kaç "
            "tane çıktığı raporda yazılır)."
        )
    return lines


FULL_LIST_POINTER = (
    "Tam liste: uygulamada «Girdi ve özet» panelinde; MCP'de `line view` ile brief.md."
)


def brief_text(brief: DesignBrief, *, markdown: bool, limit: int | None = None) -> str:
    """The brief in words a person can check at a glance.

    Without ``limit`` (the ``brief.md`` artifact) nothing is shortened. With ``limit`` (the
    approval card) the text is made to fit in steps, never by cutting a line: look-alike holes
    and slots are grouped into one line each, then the assumptions are summarised, and only as a
    last resort whole hole and slot lines are left out. The section, wall and point lines are
    always kept; whenever something was shortened a closing line says where the full list is.
    """
    ex = brief.expectations
    h2 = "## " if markdown else ""
    bullet = "- " if markdown else ""
    head: list[str] = [("# " if markdown else "") + brief.title, "", brief.summary, ""]
    sizes = ", ".join(f"{AXES[i]} {dim_text(d)}" for i, d in enumerate(ex.size))
    main = [f"{h2}Ana ölçüler", bullet + sizes]
    for p in brief.parameters:
        mark = "" if p.dim.source is Source.USER else f" ({SOURCE_TR[p.dim.source]})"
        main.append(f"- {p.label}: {dim_text(p.dim)}{mark}")
    if ex.volume_mm3 is not None:
        main.append(f"- Beklenen hacim: {short(ex.volume_mm3)} mm³")
    main.append(f"- Yerleşim: {brief.placement.description}")
    walls = _wall_lines(brief)
    n_points = len(ex.solid_points) + len(ex.void_points)
    checks: list[str] = (["", f"{h2}Denetlenecekler"] + [f"- {w}" for w in walls]) if walls else []
    if n_points:
        checks += [] if checks else ["", f"{h2}Denetlenecekler"]
        checks += [f"- Nokta kontrolü: {n_points} nokta (dolu ve boş)"]
    coverage = ["", f"{h2}Ölçüm kapsamı"] + [bullet + x for x in coverage_lines(brief)]
    tail = ["", f"{h2}Amaç", brief.intent.purpose]
    slot_head = "Yuvalar" if any(x.shape == "rect" for x in ex.slots) else "Uzun delikler"

    def render(*, grouped: bool, assumptions: bool, keep: int | None = None, note: str = "") -> str:
        hole_lines = (
            _grouped(ex.holes, _hole_key, _hole_line, _holes_many)
            if grouped
            else [_hole_line(h) for h in ex.holes]
        )
        slot_lines = (
            _grouped(ex.slots, _slot_key, _slot_line, _slots_many)
            if grouped
            else [_slot_line(x) for x in ex.slots]
        )
        left_out = 0
        if keep is not None:
            both = [("h", x) for x in hole_lines] + [("s", x) for x in slot_lines]
            left_out = max(0, len(both) - keep)
            both = both[: len(both) - left_out]
            hole_lines = [x for k, x in both if k == "h"]
            slot_lines = [x for k, x in both if k == "s"]
        features: list[str] = []
        if hole_lines:
            features += ["", f"{h2}Delikler"] + [f"- {x}" for x in hole_lines]
        if slot_lines:
            features += ["", f"{h2}{slot_head}"] + [f"- {x}" for x in slot_lines]
        if left_out:
            features.append(f"- ve {left_out} delik/yuva satırı daha")
        assume: list[str] = []
        if brief.assumptions:
            if assumptions:
                assume = ["", f"{h2}Varsayımlar"] + [f"- {a}" for a in brief.assumptions]
            else:
                assume = ["", f"- {len(brief.assumptions)} varsayım daha özet dosyasında"]
        lines = main + features + checks + coverage + assume
        end = ["", note] if note else []
        return "\n".join(head + lines + tail + end).rstrip() + "\n"

    text = render(grouped=False, assumptions=True)
    if limit is None or len(text) <= limit:
        return text
    for kw in (
        {"grouped": True, "assumptions": True},
        {"grouped": True, "assumptions": False},
    ):
        text = render(**kw, note=FULL_LIST_POINTER)
        if len(text) <= limit:
            return text
    n = len(ex.holes) + len(ex.slots)
    for keep in range(n, -1, -1):  # last resort: whole lines only, never a cut word
        text = render(grouped=True, assumptions=False, keep=keep, note=FULL_LIST_POINTER)
        if len(text) <= limit:
            return text
    return text


APPROVAL_LIMIT = 2000


def approval_text(brief: DesignBrief) -> str:
    tail = (
        f'\nBu özet doğru mu? Doğruysa "{APPROVE_OPTION}" seçeneğini seçin; değilse neyin '
        "değişmesi gerektiğini yazın."
    )
    return brief_text(brief, markdown=False, limit=APPROVAL_LIMIT - len(tail)) + tail


# --------------------------------------------------------------------------- ROUTE

ROUTE_LABEL = {"supported": "Yol destekleniyor", "inputs_match": "Yol ve girdiler uyumlu"}
ROUTE_NAME = {
    "parametric": "parametrik",
    "image_to_3d": "görüntüden 3B",
    "photogrammetry": "fotogrametri",
    "existing_file": "mevcut dosya",
}
ROUTE_MSG = {
    "supported_ok": "Parametrik yol seçildi.",
    "unsupported": "'{route}' yolu bu sürümde yok; Faz 4'te (fotoğraf ve referanslar) gelecek.",
    "unsupported_hint": (
        "Özette route değerini 'parametric' yapın (parçayı ölçülerle tarif edin) ve analiz "
        "istasyonunu yeniden çalıştırın."
    ),
    "inputs_ok": "Girdiler seçilen yolla uyumlu.",
    "inputs_hint": (
        "Yolun gerektirdiği girdiyi ekleyin ya da özette route değerini girdilere uygun "
        "seçip analiz istasyonunu yeniden çalıştırın."
    ),
    "summary_ok": "Yol seçildi: {route}.",
    "summary_fail": "Yol seçilemedi: {n} engelleyici sorun.",
    "reason": "Tasarım özeti '{route}' yolunu seçti. Girdiler: {inputs}.",
}

INPUT_CATEGORY_TR = {
    "text": "metin",
    "image": "görsel",
    "mesh": "mesh dosyası",
    "cad": "CAD dosyası",
    "drawing": "çizim",
    "document": "belge",
}

CONFLICT_MSG = {
    "model_only": (
        "Yalnızca model dosyası girdisi var ama yol 'parametric'; dosyadan ölçü okunmayacak, "
        "parça sıfırdan ölçülerle kurulacak."
    ),
    "need_image": "'image_to_3d' yolu için en az bir görsel girdi gerekir.",
    "need_images": "'photogrammetry' yolu için en az 2 görsel girdi gerekir.",
    "need_file": "'existing_file' yolu için bir mesh ya da CAD dosyası girdisi gerekir.",
}


def inputs_phrase(counts: Mapping[str, int]) -> str:
    if not counts:
        return "yok"
    return ", ".join(f"{n} {INPUT_CATEGORY_TR[c]}" for c, n in counts.items())


# --------------------------------------------------------------------------- schema errors


def schema_fix(err: Mapping[str, Any]) -> str:
    """A short, corrective Turkish sentence for one pydantic error."""
    kind = str(err.get("type", ""))
    ctx = err.get("ctx") or {}
    if kind == "missing":
        loc = err.get("loc") or ()
        if loc and isinstance(loc[-1], int):
            return "listede bu sıradaki değer eksik; ekleyin"
        return "zorunlu alan eksik; ekleyin"
    if kind == "extra_forbidden":
        return "şemada olmayan alan; kaldırın ya da şemadaki adı kullanın"
    if kind in ("enum", "literal_error"):
        return f"geçersiz değer; izin verilenler: {ctx.get('expected', '?')}"
    if kind == "string_pattern_mismatch":
        return f"biçim uyumsuz; beklenen desen: {ctx.get('pattern', '?')}"
    bounds = {
        "greater_than": ("gt", "değerinden büyük"),
        "greater_than_equal": ("ge", "değerine eşit ya da büyük"),
        "less_than": ("lt", "değerinden küçük"),
        "less_than_equal": ("le", "değerine eşit ya da küçük"),
    }
    if kind in bounds:
        key, words = bounds[kind]
        return f"değer {ctx.get(key, '?')} {words} olmalı"
    if kind in ("too_short", "too_long"):
        want = ctx.get("min_length" if kind == "too_short" else "max_length", "?")
        return f"öğe sayısı {want} olmalı (şu an {ctx.get('actual_length', '?')})"
    if kind == "value_error":
        return str(err.get("msg", "")).removeprefix("Value error, ")
    if kind in ("model_type", "dict_type"):
        return "bir nesne ({...}) olmalı"
    if kind.startswith(("float", "int")):
        return "sayı olmalı (tırnaksız)"
    if kind.startswith("string"):
        return "metin olmalı"
    if kind.startswith("bool"):
        return "true ya da false olmalı"
    if kind.startswith(("tuple", "list")):
        return "liste ([...]) olmalı"
    return clip(str(err.get("msg", "geçersiz değer")), 160)


def loc_path(loc: Sequence[Any]) -> str:
    return ".".join(str(p) for p in loc) or "(kök)"


# --------------------------------------------------------------------------- AI instructions

INSTRUCTIONS_LIMIT = 1200
_SUBMIT = (
    "Submit: line {action:'submit', station:'analysis', work_id:'design_brief', content:<JSON>}, "
    "then line {action:'advance'}."
)


LOOK_AT_INPUTS = "Look at each input with line view (action view, artifact_id) before you write. "
PHOTO_RULE = (
    "A photo shows shape and proportions, never dimensions: every size you read off a photo "
    "is `inferred`. "
)


def initial_instructions(input_ids: Sequence[str], categories: Sequence[str] = ()) -> str:
    head = (
        LOOK_AT_INPUTS
        + (PHOTO_RULE if {"image", "drawing"} & set(categories) else "")
        + (
            "Submit the design brief as ONE JSON object (a DesignBrief), no prose, no code fence. "
            "Read the schema and a worked example first: project {action:'guide', topic:'brief'} (slots, countersinks, walls, counts: topic 'brief_features'). "
            "Top 3 rules: (1) every number has a source (user, standard, derived, inferred). "
            "(2) A critical value you guess from an image or from context must be source "
            "'inferred'; the user is asked to confirm it. Never mark a guess as 'user'. "
            "(3) Keep void_points and solid_points at least 0.5 mm away from any surface. "
        )
    )
    fixed = len(head) + len(_SUBMIT) + len(" Inputs (artifact ids): . ")
    ids = ", ".join(input_ids)
    budget = INSTRUCTIONS_LIMIT - fixed
    if len(ids) > budget:
        kept: list[str] = []
        used = 0
        for i in input_ids:
            if used + len(i) + 2 > budget - 12:
                break
            kept.append(i)
            used += len(i) + 2
        ids = ", ".join(kept) + f" (+{len(input_ids) - len(kept)} more)"
    text = f"{head}Inputs (artifact ids): {ids or 'none'}. {_SUBMIT}"
    return clip(text, INSTRUCTIONS_LIMIT)


def revision_instructions(replies: Sequence[str], kept: Sequence[str]) -> str:
    """Ask for an updated brief. ``replies`` are the user's words, given verbatim (cut only if
    the whole text would exceed the limit); ``kept`` are user-confirmed ``path=value`` pairs."""
    head = (
        "Revise the design brief and submit the COMPLETE updated JSON (a DesignBrief). "
        "Apply the user's replies below (verbatim), remove the open_questions they settle, "
        "keep every other field. "
    )
    kept_text = clip(", ".join(kept), 220)
    tail = (
        f" Keep these user-confirmed values exactly (source user): {kept_text}. {_SUBMIT}"
        if kept
        else f" {_SUBMIT}"
    )
    room = INSTRUCTIONS_LIMIT - len(head) - len(tail) - len(" User replies: ")
    per = max(40, room // max(1, len(replies)))
    body = " | ".join(clip(r, per) for r in replies)
    return clip(f"{head}User replies: {body}{tail}", INSTRUCTIONS_LIMIT)


@dataclass(frozen=True)
class Change:
    """A value the user changed by replying with another number than the submitted one."""

    path: str  # as in DesignBrief.unconfirmed(): "parameters.base_hole_y", "holes.h1.diameter"
    label: str
    old: float
    new: float
    unit: str  # "mm" or "deg"


CHANGE_HEAD = "VALUE CHANGE. The user changed values of your brief (their replies are final):\n"
MAX_CHANGES_SHOWN = 8
_CHANGE_LINE = re.compile(r"^- (\S+): .+? -> ", re.MULTILINE)


def changed_paths(instructions: str) -> frozenset[str]:
    """The paths a ``change_instructions`` text asked the AI to update (empty for any other)."""
    if not instructions.startswith(CHANGE_HEAD):
        return frozenset()
    return frozenset(_CHANGE_LINE.findall(instructions))


def _g(x: float, unit: str) -> str:
    suffix = {"deg": " deg", "count": ""}.get(unit, " mm")
    return f"{x:g}{suffix}"


def change_instructions(
    changes: Sequence[Change],
    stale: Sequence[str],
    replies: Sequence[str],
    kept: Sequence[str],
) -> str:
    """Ask the AI to carry a changed value through the whole brief.

    ``stale`` are cheap hints ("holes.h1.position (8; 25; 5) uses 25"); ``replies`` and ``kept``
    are as in ``revision_instructions``. The hints, replies and kept values are optional: each
    is added only while the whole text still fits ``INSTRUCTIONS_LIMIT``.
    """
    lines = "".join(
        f"- {c.path}: {_g(c.old, c.unit)} -> {_g(c.new, c.unit)}\n"
        for c in changes[:MAX_CHANGES_SHOWN]
    )
    more = len(changes) - MAX_CHANGES_SHOWN
    if more > 0:
        lines += f"(+{more} more)\n"
    core = (
        f"{CHANGE_HEAD}{lines}"
        "Submit the COMPLETE updated JSON (a DesignBrief) with each changed value exactly as "
        "given (source user). Update ALL absolute positions, points (solid_points, "
        "void_points), bbox_min, the volume and every derived value that depends on a changed "
        "value; do not change any other value the user confirmed."
    )
    text = f"{core} {_SUBMIT}"
    optional = [
        ("Likely still on the old value: " + "; ".join(stale[:3]) + ".") if stale else "",
        ("Also apply the user's replies (verbatim): " + " | ".join(clip(r, 80) for r in replies))
        if replies
        else "",
        (f"Keep these user-confirmed values exactly: {clip(', '.join(kept), 160)}.")
        if kept
        else "",
    ]
    for extra in optional:
        trial = f"{core} {extra} {_SUBMIT}" if extra else text
        if extra and len(trial) <= INSTRUCTIONS_LIMIT:
            core, text = f"{core} {extra}", trial
    return clip(text, INSTRUCTIONS_LIMIT)


__all__ = [
    "ANALYSIS_LABEL",
    "ANALYSIS_MSG",
    "APPROVAL_LIMIT",
    "APPROVE_OPTION",
    "AXES",
    "CHANGE_HEAD",
    "CONFLICT_MSG",
    "INPUT_CATEGORY_TR",
    "INSTRUCTIONS_LIMIT",
    "INTAKE_LABEL",
    "INTAKE_MSG",
    "MINUS",
    "ROUTE_LABEL",
    "ROUTE_MSG",
    "ROUTE_NAME",
    "SOURCE_TR",
    "Change",
    "approval_text",
    "axis_text",
    "brief_text",
    "change_instructions",
    "changed_paths",
    "clip",
    "confirm_option",
    "confirm_text",
    "coverage_lines",
    "dim_text",
    "hole_depth_label",
    "hole_diameter_label",
    "initial_instructions",
    "inputs_phrase",
    "loc_path",
    "mouth_label",
    "mouth_text",
    "revision_instructions",
    "schema_fix",
    "short",
    "size_label",
    "slot_label",
    "unit_text",
    "wall_label",
]
