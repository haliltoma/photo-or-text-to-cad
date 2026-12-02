"""Suggestions and slicer overrides: a closed set, each tied to the finding it answers.

SETTING suggestions use only keys of ``slicer.overrides.ALLOWED``; ORIENTATION comes from the
measured candidates; DESIGN hints name a place and a number; CALIBRATE appears when a finding
rests on an unmeasured calibration value. Nothing here is free text from a model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cadai_core.backends.api import PrinterLimits
from cadai_core.brief import PrintIntent
from cadai_core.printability.orient import LoadAxes, PoseAnalysis
from cadai_core.printability.thresholds import ORIENTATION_MARGIN, THRESHOLDS
from cadai_core.printing import (
    Calibration,
    Finding,
    FindingKind,
    Severity,
    Suggestion,
    SuggestionKind,
)
from cadai_core.slicer.overrides import ALLOWED
from cadai_core.verify.messages import num

TH = THRESHOLDS
FLAT_TREE_SWITCH_MM2 = 400.0  # a flat overhang larger than this gets 'normal' support, not tree


@dataclass
class Plan:
    suggestions: list[Suggestion] = field(default_factory=list)
    overrides: dict[str, Any] = field(default_factory=dict)
    override_reasons: dict[str, str] = field(default_factory=dict)
    answers: dict[str, list[str]] = field(default_factory=dict)  # finding id -> suggestion ids

    def add(
        self,
        kind: SuggestionKind,
        slug: str,
        title: str,
        why: str,
        change: dict[str, Any],
        answers: list[Finding],
        effect: str | None = None,
    ) -> str:
        sid = f"{kind.value}.{slug}"
        if any(s.id == sid for s in self.suggestions):
            return sid
        if kind is SuggestionKind.SETTING:
            assert change["key"] in ALLOWED, change  # the closed set, enforced at the source
        self.suggestions.append(
            Suggestion(id=sid, kind=kind, title=title, why=why, change=change, effect=effect)
        )
        for f in answers:
            self.answers.setdefault(f.id, []).append(sid)
        return sid

    def override(self, key: str, value: Any, reason: str) -> None:
        self.overrides[key] = value
        self.override_reasons[key] = reason


def _by_kind(findings: list[Finding], *kinds: FindingKind) -> list[Finding]:
    return [f for f in findings if f.kind in kinds]


def _at(region) -> str:
    c = region.center
    return f"({num(c[0], 1)}; {num(c[1], 1)}; {num(c[2], 1)})"


def _cm3(mm3: float) -> str:
    return f"{num(mm3 / 1000, 1)} cm³"


def build_plan(
    findings: list[Finding],
    chosen: PoseAnalysis,
    modelled: PoseAnalysis,
    best: PoseAnalysis,
    auto: bool,
    cal: Calibration,
    limits: PrinterLimits,
    intent: PrintIntent | None,
    load: LoadAxes,
) -> Plan:
    p = Plan()
    S, K = Severity, SuggestionKind
    # ------------------------------------------------------------ settings: support
    sup = [
        f
        for f in _by_kind(findings, FindingKind.OVERHANG, FindingKind.BRIDGE, FindingKind.FLOATING)
        if f.severity is S.NEEDS_SETTING
    ]
    if sup:
        flat = float(
            chosen.pose.model.areas[chosen.over_face & (chosen.pose.normals[:, 2] < -0.95)].sum()
        )
        kind = "normal(auto)" if flat >= FLAT_TREE_SWITCH_MM2 else "tree(auto)"
        why = "; ".join(f.message for f in sup[:2])
        eff = f"tahmini destek hacmi {_cm3(chosen.support_volume)} (sütun modeli, üst sınıra yakın)"
        p.add(K.SETTING, "enable_support", "Desteği aç", why,
              {"key": "enable_support", "value": True}, sup, eff)  # fmt: skip
        p.add(K.SETTING, "support_type", f"Destek türü: {kind}",
              f"yatay tavan alanı {num(flat, 0)} mm²"
              + (f" ≥ {num(FLAT_TREE_SWITCH_MM2, 0)} mm²: düz sarkmanın altında normal destek"
                 if kind.startswith("normal") else ": ağaç destek daha az malzeme harcar"),
              {"key": "support_type", "value": kind}, sup)  # fmt: skip
        p.override("enable_support", True, why)
        p.override("support_type", kind, f"yatay tavan alanı {num(flat, 0)} mm²")
    # ------------------------------------------------------------ settings: brim
    brim_f = [
        f
        for f in _by_kind(
            findings, FindingKind.BED_CONTACT, FindingKind.STABILITY, FindingKind.WARPING
        )
        if f.severity is not S.INFO
    ]
    if brim_f:
        severe = any(
            (f.kind is FindingKind.BED_CONTACT and (f.value or 0) < 0.5 * (f.threshold or 0))
            or f.id == "stability.2"
            or (f.id == "stability.1" and (f.value or 0) >= 2 * TH["slenderness_warn"].value)
            for f in brim_f
        )
        width = TH["brim_width_severe_mm" if severe else "brim_width_mm"].value
        why = "; ".join(f.message for f in brim_f[:2])
        p.add(K.SETTING, "brim_type", "Brim türü: yalnız dış",
              why, {"key": "brim_type", "value": "outer_only"}, brim_f,
              "ilk katman temas çevresini genişletir")  # fmt: skip
        p.add(K.SETTING, "brim_width", f"Brim genişliği {num(width, 0)} mm",
              why, {"key": "brim_width", "value": width}, brim_f,
              f"parçanın çevresine {num(width, 0)} mm geniş tek katmanlık kenar")  # fmt: skip
        if any(f.severity is S.NEEDS_SETTING for f in brim_f):
            p.override("brim_type", "outer_only", why)
            p.override("brim_width", width, why)
    # ------------------------------------------------------------ settings: layer height
    lh = _by_kind(findings, FindingKind.LAYER_HEIGHT)
    if lh:
        target = round(max(0.04, 0.5 * limits.nozzle_diameter_mm) / 0.04) * 0.04
        target = round(target, 3)
        p.add(K.SETTING, "layer_height", f"Katman yüksekliği {num(target, 2)} mm", lh[0].message,
              {"key": "layer_height", "value": target}, lh,
              f"{num(limits.layer_height_mm, 2)} → {num(target, 2)} mm")  # fmt: skip
        if lh[0].severity is S.BLOCKING:
            p.override("layer_height", target, lh[0].message)
    # ------------------------------------------------------------ settings: strength
    if load.parsed and chosen.load_penalty >= 0.5:
        why = (
            f"yük belirtilmiş ('{(intent.load if intent else '')[:60]}') ve katmanlar yüke dik "
            f"(Z bileşeni {num(chosen.load_penalty, 2)}); dayanım çevre hattı sayısından gelir"
        )
        p.add(K.SETTING, "wall_loops", "Çevre hattı sayısı 4", why,
              {"key": "wall_loops", "value": 4}, [], "katmanlar arası zayıflığı kısmen telafi eder")  # fmt: skip
    # ------------------------------------------------------------ orientation
    ref = modelled if auto else chosen
    if best is not ref and ref.score - best.score >= ORIENTATION_MARGIN and best.fits:
        parts = []
        if abs(ref.support_volume - best.support_volume) > 1.0:
            a = _cm3(ref.support_volume)
            b = "0" if best.support_volume < 1.0 else _cm3(best.support_volume)
            parts.append(f"destek hacmi {a} → {b}")
        if abs(ref.overhang_area - best.overhang_area) > 1.0:
            parts.append(
                f"sarkan alan {num(ref.overhang_area, 0)} → {num(best.overhang_area, 0)} mm²"
            )
        if abs(ref.height - best.height) > 0.5:
            parts.append(f"yükseklik {num(ref.height, 1)} → {num(best.height, 1)} mm")
        if not parts:
            parts.append(f"puan {num(ref.score, 2)} → {num(best.score, 2)}")
        affected = [f for f in findings if f.kind in (
            FindingKind.OVERHANG, FindingKind.BRIDGE, FindingKind.FLOATING,
            FindingKind.BED_CONTACT, FindingKind.STABILITY)]  # fmt: skip
        p.add(K.ORIENTATION, "best", f"Yönü değiştir: {best.label}",
              f"{ref.label} yönünün puanı {num(ref.score, 2)}, bu yönün {num(best.score, 2)}",
              {"rpy_deg": list(best.rpy)}, affected, "; ".join(parts))  # fmt: skip
    # ------------------------------------------------------------ design
    for f in findings:
        _design(p, f, limits, chosen)
    # ------------------------------------------------------------ calibration
    fields = []
    if not cal.measured:
        for f, field_ in (
            (FindingKind.OVERHANG, "max_overhang_deg"),
            (FindingKind.BRIDGE, "max_bridge_mm"),
            (FindingKind.SMALL_HOLE, "hole_shrink_mm"),
        ):
            if _by_kind(findings, f):
                fields.append(field_)
    if fields:
        p.add(K.CALIBRATE, "printer", "Kalibrasyon baskısı yap",
              "Bulgular ölçülmemiş genel varsayılan eşiklere dayanıyor: " + ", ".join(fields),
              {"fields": fields},
              [f for f in findings if f.kind in (FindingKind.OVERHANG, FindingKind.BRIDGE, FindingKind.SMALL_HOLE)],
              "eşikler bu yazıcı ve filament için ölçülür")  # fmt: skip
    return p


def _design(p: Plan, f: Finding, limits: PrinterLimits, chosen: PoseAnalysis) -> None:
    K = SuggestionKind
    r0 = f.regions[0] if f.regions else None
    where = f" konum {_at(r0)}" if r0 else ""

    def add(slug: str, title: str, hint: str, station: str = "build") -> None:
        p.add(K.DESIGN, f"{f.id}", title, f.message, {"hint": hint, "station": station}, [f])

    if f.kind is FindingKind.THIN_WALL and f.value is not None:
        target = max(
            TH["wall_target_mm"].value, TH["thin_wall_warning_lines"].value * limits.line_width_mm
        )
        add("wall", "Duvarı kalınlaştır",
            f"duvarı {num(f.value, 2)} → {num(target, 2)} mm yap;{where}")  # fmt: skip
    elif f.kind is FindingKind.SMALL_FEATURE and f.value is not None:
        add("pin", "İnce çıkıntıyı kalınlaştır",
            f"çıkıntı/pim çapını {num(f.value, 2)} → en az {num(TH['min_feature_mm'].value, 1)} "
            f"mm yap;{where}")  # fmt: skip
    elif f.kind is FindingKind.OVERHANG and r0 is not None:
        a, b = sorted(r0.size[:2])
        add("chamfer", "Sarkmanın altına pah ekle",
            f"sarkan {num(a, 1)}×{num(b, 1)} mm'lik bölgenin altına 45° pah ekle;{where}")  # fmt: skip
    elif f.kind is FindingKind.BRIDGE and f.value is not None:
        add("span", "Köprü açıklığını kısalt",
            f"{num(f.value, 1)} mm'lik açıklığı ≤ {num(f.threshold or 0, 1)} mm yap ya da ortasına "
            f"destek ayağı ekle;{where}")  # fmt: skip
    elif f.kind is FindingKind.FLOATING:
        add("connect", "Havada başlayan bölgeyi bağla",
            f"havada başlayan bölgeyi aşağıdaki gövdeye bir kolla bağla ya da yönünü değiştir;{where}",
            "analysis")  # fmt: skip
    elif f.kind is FindingKind.SMALL_HOLE and f.value is not None:
        if "dikey" in f.message:
            add("hole", "Küçük deliği büyüt",
                f"Ø{num(f.value, 2)} mm deliği en az Ø{num(f.threshold or 0, 1)} mm yap ya da +0,25 "
                f"mm boşluk ver; çok küçükse sonradan matkapla aç;{where}")  # fmt: skip
        else:
            add("hole", "Yatay deliği damla kesitli yap",
                f"yatay Ø{num(f.value, 2)} mm deliği damla ya da elmas kesitli yap veya delik "
                f"eksenini dikey çevir;{where}")  # fmt: skip
    elif f.kind is FindingKind.STABILITY and f.id == "stability.1":
        need = chosen.height / TH["slenderness_warn"].value
        add("base", "Tabanı genişlet",
            f"en dar taban boyutunu {num(chosen.base_min_dim, 1)} → en az {num(need, 1)} mm yap "
            "(kaide ya da ayak ekle)")  # fmt: skip
    elif f.kind is FindingKind.BED_CONTACT and f.threshold is not None:
        add("contact", "Taban temasını artır",
            f"tabla temas alanını {num(f.value or 0, 0)} → en az {num(f.threshold, 0)} mm² yap "
            "(geniş taban ya da düzleştirilmiş yüz ekle)")  # fmt: skip
    elif f.kind is FindingKind.WARPING:
        add("corners", "Taban köşelerini yuvarla",
            f"taban köşelerini en az 3 mm yarıçapla yuvarla ya da tabana kaburga ekle;{where}")  # fmt: skip
    elif f.kind is FindingKind.BUILD_VOLUME and f.value is not None:
        add("size", "Parçayı küçült ya da böl",
            f"parçayı en çok taşan eksende {num(f.value, 1)} mm küçült ya da iki parçaya böl",
            "analysis")  # fmt: skip


def finalize_findings(findings: list[Finding], plan: Plan) -> tuple[Finding, ...]:
    return tuple(
        f.model_copy(update={"suggestion_ids": tuple(plan.answers.get(f.id, ()))}) for f in findings
    )
