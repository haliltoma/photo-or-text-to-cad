"""Every threshold, weight and its source, as data (nothing printer-specific lives here).

A threshold is either read from the printer profile (``PrinterLimits``), from the user's
calibration (``Calibration``), or comes from this table. Entries in this table carry the
source they rest on: ``arastirma 05`` is ``docs/research/05-basilabilirlik.md``; ``[cikarim]``
marks values the research derived itself (no published threshold exists; they need calibration).
Findings quote their source in ``Finding.method`` so the report is self-explanatory.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Threshold:
    value: float
    unit: str
    source: str


R05 = "araştırma 05"

THRESHOLDS: dict[str, Threshold] = {
    # ---- walls and small features (multiples of the profile's line width unless noted)
    "thin_wall_blocking_lines": Threshold(
        1.0,
        "× hat genişliği",
        f"{R05} §2.1 (tek hattan ince duvar basılamaz); profil line_width_mm",
    ),
    "thin_wall_warning_lines": Threshold(
        2.0,
        "× hat genişliği",
        f"{R05} §2.1/§9-6 [çıkarım: < 2w tek hat, zayıf]; profil line_width_mm",
    ),
    "wall_target_mm": Threshold(1.2, "mm", f"{R05} §2.1 (servis büro standart duvarı 1,2 mm)"),
    "wall_tip_angle_deg": Threshold(
        25.0, "°", "yöntem: karşı yüz normali bundan fazla sapıyorsa uç sayılır, duvar sayılmaz"
    ),
    "min_feature_mm": Threshold(2.0, "mm", f"{R05} §2.6 (en küçük detay 2,0 mm)"),
    "small_feature_nozzle_factor": Threshold(
        1.0, "× nozül çapı", f"{R05} §9-17; profil nozzle_diameter_mm"
    ),
    # ---- overhang, bridge
    "overhang_support_area_mm2": Threshold(
        20.0, "mm²", f"{R05} §9-8 [çıkarım: bundan küçük sarkma yalnız uyarı]"
    ),
    "overhang_support_volume_mm3": Threshold(
        100.0, "mm³", "yöntem [çıkarım]: sütun modeli destek hacmi bundan küçükse destek gerekmez"
    ),
    "overhang_bed_band_layers": Threshold(
        2.0, "katman", "yöntem: tabladan 2 katman içindeki sarkma (yuvarlak taban kenarı) sayılmaz"
    ),
    "flat_overhang_deg": Threshold(
        75.0, "°", "yöntem: bu açıdan yatık sarkan yüz köprü adayıdır (dikeyden)"
    ),
    "bridge_support_factor": Threshold(
        2.0, "× max_bridge_mm", f"{R05} §2.3 [çıkarım: 1-2 katı uyarı, üstü destek ister]"
    ),
    # ---- holes
    "hole_vertical_min_mm": Threshold(2.0, "mm", f"{R05} §2.4 (en küçük delik çapı 2,0 mm)"),
    "hole_horizontal_min_mm": Threshold(
        3.0, "mm", f"{R05} §2.4/§2.11 [çıkarım: yatay küçük delik tavanı sarkar]"
    ),
    # ---- bed contact, stability, warping
    "contact_ratio_min": Threshold(
        0.2, "oran", f"{R05} §9-7 [çıkarım: temas alanı / (hacim ÷ yükseklik)]"
    ),
    "slenderness_warn": Threshold(
        8.0, "oran", f"{R05} §2.8 [çıkarım: yükseklik / en dar taban boyutu]"
    ),
    "layer_height_factor": Threshold(0.8, "× nozül çapı", f"{R05} §2.6 (Prusa-Katman)"),
    "warp_diag_prone_mm": Threshold(
        80.0, "mm", f"{R05} §2.8/§7.2 [çıkarım: ABS/ASA/PA/PC için taban köşegeni]"
    ),
    "warp_diag_other_mm": Threshold(
        160.0, "mm", f"{R05} §2.8 [çıkarım: malzeme bilinmiyor/düşük çarpılma]"
    ),
    "warp_sharp_corner_deg": Threshold(
        100.0, "°", f"{R05} §2.8 [çıkarım: taban köşesinin iç açısı bundan dar ise keskin]"
    ),
    "brim_width_mm": Threshold(
        5.0, "mm", f"{R05} §7.2 [çıkarım; Orca otomatik brim alt sınırı 5 mm]"
    ),
    "brim_width_severe_mm": Threshold(8.0, "mm", f"{R05} §7.2 [çıkarım]"),
}

#: Filament-name tokens (case-insensitive, whole token) by warping class. A name that matches
#: neither list leaves the class unknown; the warping finding then says so and is approximate.
WARP_PRONE_TOKENS = frozenset({"ABS", "ASA", "PA", "PA6", "PA12", "NYLON", "PC", "PA-CF"})
WARP_LOW_TOKENS = frozenset({"PLA", "PETG", "PCTG", "TPU", "PET"})

#: Orientation score weights (lower score is better). Each term is normalised to 0..1.
WEIGHTS: dict[str, float] = {
    "support": 0.40,  # estimated support volume / part volume
    "overhang": 0.15,  # overhanging area / total surface area
    "base": 0.15,  # 1 - bed contact relative to the mean cross-section
    "height": 0.12,  # height / tallest candidate (time proxy)
    "stability": 0.12,  # slenderness / 10, saturating (research 05 §5.3)
    "tip_over": 0.60,  # centre of mass outside the contact polygon
    "no_fit": 10.0,  # does not fit the bed: always behind fitting candidates
    "appearance_marks": 0.25,  # appearance_matters: overhang area = support scars
    "appearance_stairs": 0.10,  # appearance_matters: shallow-slope area = stair stepping
    "load": 0.30,  # load along the build Z (layers perpendicular to the load)
}

#: A candidate is only suggested over the chosen one when it is better by at least this.
ORIENTATION_MARGIN = 0.05
MAX_CANDIDATES = 24
MAX_REPORTED = 6
MAX_REGIONS = 8
