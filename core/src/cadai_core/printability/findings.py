"""The printability checks. Each returns ``Finding`` objects measured on one oriented model.

All user-visible text is Turkish; every number comes from a measurement or a threshold that is
named in ``Finding.method`` (profile field, calibration field or ``thresholds.py`` source).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from cadai_core.backends.api import PrinterLimits
from cadai_core.printability import raster as rs
from cadai_core.printability._geom import (
    Pose,
    box_region,
    cluster_labels,
    face_regions,
    make_regions,
)
from cadai_core.printability.orient import PoseAnalysis
from cadai_core.printability.thresholds import (
    MAX_REGIONS,
    THRESHOLDS,
    WARP_LOW_TOKENS,
    WARP_PRONE_TOKENS,
)
from cadai_core.printability.walls import WallScan, scan_walls
from cadai_core.printing import (
    Calibration,
    Finding,
    FindingKind,
    PrintSetup,
    Region,
    Severity,
)
from cadai_core.verify.messages import num

TH = THRESHOLDS
MIN_ISLAND_MM2 = 1.0


def _src(*names: str) -> str:
    return "; ".join(f"{n}: {TH[n].source}" for n in names)


def _fmt(kind: FindingKind, n: int) -> str:
    return f"{kind.value}.{n}"


def material_class(setup: PrintSetup) -> str:
    """'prone' (warps), 'low' or 'unknown', from whole tokens of the filament profile name."""
    tokens = {t.upper() for t in re.split(r"[^A-Za-z0-9]+", setup.filament.name) if t}
    if tokens & WARP_PRONE_TOKENS:
        return "prone"
    if tokens & WARP_LOW_TOKENS:
        return "low"
    return "unknown"


# --------------------------------------------------------------------------- build volume


def check_build_volume(a: PoseAnalysis, limits: PrinterLimits, none_fits: bool) -> list[Finding]:
    if a.fits:
        return []
    bed = limits.build_volume_mm
    parts = [
        f"{'XYZ'[i]} ekseninde {num(float(a.overflow[i]), 1)} mm "
        f"({num(float(a.size[i]), 1)} > {num(bed[i], 1)})"
        for i in range(3)
        if a.overflow[i] > 1e-9
    ]
    tail = " Hiçbir yön tablaya sığmıyor; en az taşan yön gösteriliyor." if none_fits else ""
    lo = a.pose.verts.min(axis=0)
    hi = a.pose.verts.max(axis=0)
    return [
        Finding(
            id="build_volume.1",
            kind=FindingKind.BUILD_VOLUME,
            severity=Severity.BLOCKING,
            value=round(float(a.overflow.max()), 3),
            threshold=0.0,
            unit="mm",
            regions=(box_region(lo[None], hi[None], float(a.overflow.max()), "mm"),),
            message=f"Parça tabla hacmine sığmıyor: {'; '.join(parts)}.{tail}",
            method="döndürülmüş sınır kutusu / tabla hacmi (profil: build_volume_mm); "
            "Z çevresinde 5° adımla en iyi dönüş aranır",
            approximate=False,
        )
    ]


# --------------------------------------------------------------------------- walls


@dataclass
class WallResult:
    findings: list[Finding]
    scan: WallScan
    wall_mask: np.ndarray
    rod_mask: np.ndarray
    #: (kind, thickness mm, region) of every wall / rod cluster, largest area first
    clusters: list[tuple[str, float, Region]]


def _clusters(scan: WallScan, mask: np.ndarray, min_samples: int):
    """Clusters of flagged samples as (indices, region); merged when closer than 2.5 spacings."""
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    stride = int(np.ceil(len(idx) / 2000))
    sub = idx[::stride]
    lab = cluster_labels(scan.pts[sub], scan.pts[sub], 2.5 * scan.spacing)
    out = []
    for k in np.unique(lab):
        members = sub[lab == k]
        count = len(members) * stride
        if count < min_samples:
            continue
        pts = scan.pts[members]
        pad = 0.5 * scan.spacing
        out.append((members, box_region(pts - pad, pts + pad, count * scan.area_per_sample, "mm2")))
    out.sort(key=lambda c: -(c[1].measure or 0.0))
    return out


def check_walls(pose: Pose, limits: PrinterLimits, scan: WallScan | None = None) -> WallResult:
    w = limits.line_width_mm
    scan = scan or scan_walls(pose, w)
    warn_t = TH["thin_wall_warning_lines"].value * w
    block_t = TH["thin_wall_blocking_lines"].value * w
    thin = scan.parallel & (scan.thick < warn_t)
    wall_mask = thin & ~scan.rod
    rod_mask = thin & scan.rod
    findings: list[Finding] = []
    all_clusters: list[tuple[str, float, Region]] = []
    method = (
        f"yüzeyden içe kısa ışın: {scan.n} örnek (≈{num(scan.spacing, 1)} mm aralık, tohum 0), "
        f"karşı yüz ≤{TH['wall_tip_angle_deg'].value:g}° paralel; en az 3 örnekli kümeler; "
        + _src("thin_wall_blocking_lines", "thin_wall_warning_lines")
    )
    cl = _clusters(scan, wall_mask, 3)
    if cl:
        vals = [float(np.percentile(scan.thick[m], 5)) for m, _ in cl]
        all_clusters += [("wall", v_, c[1]) for v_, c in zip(vals, cl, strict=True)]
        v = min(vals)
        sev = Severity.BLOCKING if v < block_t else Severity.WARNING
        th = block_t if sev is Severity.BLOCKING else warn_t
        order = np.argsort(vals)
        regions = tuple(cl[i][1] for i in order[:MAX_REGIONS])
        total = sum(c[1].measure or 0.0 for c in cl)
        msg = (
            f"Duvar kalınlığı {num(v, 2)} mm, eşik {num(th, 2)} mm"
            + (
                " (hat genişliğinden ince: dilimleyici bu duvarı hiç çizmez)"
                if sev is Severity.BLOCKING
                else " (iki hattan ince: tek hatla çizilir, zayıf kalır)"
            )
            + f"; {len(cl)} bölge, toplam yaklaşık {num(total, 0)} mm²."
        )
        findings.append(
            Finding(
                id="thin_wall.1",
                kind=FindingKind.THIN_WALL,
                severity=sev,
                value=round(v, 3),
                threshold=round(th, 3),
                unit="mm",
                regions=regions,
                message=msg,
                method=method,
                approximate=False,
            )
        )
    cl = _clusters(scan, rod_mask, 2)
    if cl:
        vals = [float(np.percentile(scan.thick[m], 5)) for m, _ in cl]
        all_clusters += [("rod", v_, c[1]) for v_, c in zip(vals, cl, strict=True)]
        v = min(vals)
        nozzle = TH["small_feature_nozzle_factor"].value * limits.nozzle_diameter_mm
        sev = Severity.BLOCKING if v < nozzle else Severity.WARNING
        th = nozzle if sev is Severity.BLOCKING else warn_t
        order = np.argsort(vals)
        findings.append(
            Finding(
                id="small_feature.1",
                kind=FindingKind.SMALL_FEATURE,
                severity=sev,
                value=round(v, 3),
                threshold=round(th, 3),
                unit="mm",
                regions=tuple(cl[i][1] for i in order[:MAX_REGIONS]),
                message=(
                    f"İnce çıkıntı/pim çapı {num(v, 2)} mm, eşik {num(th, 2)} mm"
                    + (" (nozül çapından ince: basılamaz)" if sev is Severity.BLOCKING else "")
                    + f"; {len(cl)} bölge."
                ),
                method=method.replace("en az 3 örnekli", "en az 2 örnekli, iki yönde ince")
                + "; "
                + _src("small_feature_nozzle_factor"),
                approximate=False,
            )
        )
    return WallResult(findings, scan, wall_mask, rod_mask, all_clusters)


# --------------------------------------------------------------------------- overhang, bridge


def check_overhang(a: PoseAnalysis, cal: Calibration) -> list[Finding]:
    if a.overhang_area <= 0:
        return []
    area = a.overhang_area
    min_area = TH["overhang_support_area_mm2"].value
    needs = area >= min_area and a.support_volume >= TH["overhang_support_volume_mm3"].value
    sev = Severity.NEEDS_SETTING if needs else Severity.WARNING
    regions = face_regions(a.pose, a.over_face, gap=2.0, limit=MAX_REGIONS)
    n_all = len(regions)
    flat = a.pose.model.areas[a.over_face & (a.pose.normals[:, 2] < -0.95)].sum()
    msg = (
        f"Dikeyden {num(cal.max_overhang_deg, 0)}°'den fazla sarkan {num(area, 0)} mm² yüzey var "
        f"({n_all} bölge, {num(float(flat), 0)} mm²'si yatay tavan)"
        + ("; destek gerekir." if sev is Severity.NEEDS_SETTING else "; küçük, yüzey bozulabilir.")
    )
    return [
        Finding(
            id="overhang.1",
            kind=FindingKind.OVERHANG,
            severity=sev,
            value=round(area, 2),
            threshold=round(min_area, 2),
            unit="mm2",
            regions=regions,
            message=msg,
            method=(
                "yüz normali ile dikey arasındaki açı (kesin), tablaya değen yüzler ve kısa "
                f"köprüler hariç; açı eşiği kalibrasyon max_overhang_deg="
                f"{num(cal.max_overhang_deg, 0)}° ({'ölçülmüş' if cal.measured else 'varsayılan'}); "
                + _src(
                    "overhang_support_area_mm2",
                    "overhang_support_volume_mm3",
                    "overhang_bed_band_layers",
                )
            ),
            approximate=False,
        )
    ]


def check_bridges(a: PoseAnalysis, cal: Calibration) -> list[Finding]:
    br = a.bridges
    if len(br.spans_mm) == 0:
        return []
    r, lay = a.raster, a.layers
    # a long run is no bridge if its cells are also covered by a short anchored run
    lo, hi, spans = [], [], []
    for (axis, k, line, s, e), span in zip(br.bad_runs, br.spans_mm, strict=True):
        cells = br.ok[k, line, s:e] if axis == 0 else br.ok[k, s:e, line]
        if cells.all():
            continue
        z0, z1 = k * lay.step, (k + 1) * lay.step
        if axis == 0:
            lo.append((r.x0 + s * r.cell, r.y0 + line * r.cell, z0))
            hi.append((r.x0 + e * r.cell, r.y0 + (line + 1) * r.cell, z1))
        else:
            lo.append((r.x0 + line * r.cell, r.y0 + s * r.cell, z0))
            hi.append((r.x0 + (line + 1) * r.cell, r.y0 + e * r.cell, z1))
        spans.append(span)
    if not spans:
        return []
    lo_a, hi_a, sp = np.asarray(lo), np.asarray(hi), np.asarray(spans)
    lab = cluster_labels(lo_a, hi_a, 1.5 * r.cell)
    regs = [
        box_region(lo_a[lab == k], hi_a[lab == k], float(sp[lab == k].max()), "mm")
        for k in np.unique(lab)
    ]
    regs.sort(key=lambda g: -(g.measure or 0.0))
    worst = float(sp.max())
    factor = TH["bridge_support_factor"].value
    sev = Severity.NEEDS_SETTING if worst > factor * cal.max_bridge_mm else Severity.WARNING
    return [
        Finding(
            id="bridge.1",
            kind=FindingKind.BRIDGE,
            severity=sev,
            value=round(worst, 2),
            threshold=round(cal.max_bridge_mm, 2),
            unit="mm",
            regions=tuple(regs[:MAX_REGIONS]),
            message=(
                f"İki ucu dayanaklı yatay açıklık {num(worst, 1)} mm, köprü sınırı "
                f"{num(cal.max_bridge_mm, 1)} mm ({len(regs)} bölge)"
                + (
                    "; destek gerekir."
                    if sev is Severity.NEEDS_SETTING
                    else "; sarkma görülebilir."
                )
            ),
            method=(
                f"katman taraması: katmanın altı boş, iki ucu dolu satır/sütun açıklığı "
                f"(hücre {num(a.cell, 2)} mm, ±1 hücre; eğik köprüde fazla ölçer); sınır "
                f"kalibrasyon max_bridge_mm ({'ölçülmüş' if cal.measured else 'varsayılan'}); "
                + _src("bridge_support_factor")
            ),
            approximate=True,
        )
    ]


def check_floating(a: PoseAnalysis) -> list[Finding]:
    r, lay = a.raster, a.layers
    minimum = max(MIN_ISLAND_MM2, 4 * r.cell**2)
    isl = rs.find_islands(lay, r.cell, minimum)
    if not isl:
        return []
    lo = np.array(
        [(r.x0 + x0 * r.cell, r.y0 + y0 * r.cell, k * lay.step) for k, y0, _, x0, _, _ in isl]
    )
    hi = np.array(
        [(r.x0 + x1 * r.cell, r.y0 + y1 * r.cell, (k + 1) * lay.step) for k, _, y1, _, x1, _ in isl]
    )
    area = np.array([t[5] for t in isl])
    regions = make_regions(lo, hi, area, "mm2", gap=1.0, limit=MAX_REGIONS)
    zs = ", ".join(num(float(lo[i, 2]), 1) for i in range(min(3, len(isl))))
    return [
        Finding(
            id="floating.1",
            kind=FindingKind.FLOATING,
            severity=Severity.NEEDS_SETTING,
            value=round(float(area.max()), 2),
            threshold=round(minimum, 2),
            unit="mm2",
            regions=regions,
            message=(
                f"{len(isl)} parça havada başlıyor (altında hiçbir şeye bağlı değil; "
                f"Z={zs} mm); destek zorunlu."
            ),
            method=(
                f"katman taraması: önceki katmanla hiç örtüşmeyen kesit parçası "
                f"(hücre {num(a.cell, 2)} mm; ilk 3 katman hariç; {num(minimum, 1)} mm²'den küçükler yok sayıldı)"
            ),
            approximate=True,
        )
    ]


# --------------------------------------------------------------------------- bed, stability


def check_bed_and_stability(a: PoseAnalysis, model_volume: float) -> list[Finding]:
    out: list[Finding] = []
    mean_section = model_volume / max(a.height, 1e-9)
    need = TH["contact_ratio_min"].value * mean_section
    lo = a.pose.verts.min(axis=0)
    if a.bed_contact < need:
        if a.bed_contact > 0:
            regions = face_regions(a.pose, a.pose.bed_faces, gap=2.0, limit=MAX_REGIONS)
            where = "tabla teması"
        else:
            low = a.pose.verts[a.pose.verts[:, 2] < 0.2]
            regions = (box_region(low, low, 0.0, "mm2"),) if len(low) else ()
            where = "tabla teması (yalnız nokta/çizgi)"
        out.append(
            Finding(
                id="bed_contact.1",
                kind=FindingKind.BED_CONTACT,
                severity=Severity.NEEDS_SETTING,
                value=round(a.bed_contact, 2),
                threshold=round(need, 2),
                unit="mm2",
                regions=regions,
                message=(
                    f"İlk katman {where} {num(a.bed_contact, 0)} mm²; parçanın ortalama kesitinin "
                    f"({num(mean_section, 0)} mm²) %{num(TH['contact_ratio_min'].value * 100, 0)}'inden "
                    f"({num(need, 0)} mm²) az; tutunma zayıf, brim gerekir."
                ),
                method="alt yüzü tablada duran yüzlerin alan toplamı / (hacim ÷ yükseklik); "
                + _src("contact_ratio_min"),
                approximate=False,
            )
        )
    if a.contact_poly is not None:
        sl = a.slenderness
        lim = TH["slenderness_warn"].value
        if sl >= lim:
            out.append(
                Finding(
                    id="stability.1",
                    kind=FindingKind.STABILITY,
                    severity=Severity.WARNING,
                    value=round(sl, 2),
                    threshold=lim,
                    unit="oran",
                    regions=(box_region(lo[None], a.pose.verts.max(axis=0)[None], a.height, "mm"),),
                    message=(
                        f"Parça uzun ve dar: yükseklik {num(a.height, 1)} mm, en dar taban "
                        f"{num(a.base_min_dim, 1)} mm (oran {num(sl, 1)} > {num(lim, 0)}); "
                        "baskı sırasında sallanıp devrilebilir, brim önerilir."
                    ),
                    method="yükseklik / taban temas çokgeninin en dar boyutu; "
                    + _src("slenderness_warn"),
                    approximate=False,
                )
            )
        if not a.com_inside:
            from shapely.geometry import Point

            d = float(a.contact_poly.distance(Point(a.pose.com[0], a.pose.com[1])))  # type: ignore[attr-defined]
            out.append(
                Finding(
                    id="stability.2",
                    kind=FindingKind.STABILITY,
                    severity=Severity.WARNING,
                    value=round(d, 2),
                    threshold=0.0,
                    unit="mm",
                    regions=(box_region(a.pose.com[None], a.pose.com[None], d, "mm"),),
                    message=(
                        f"Ağırlık merkezi tabla temas çokgeninin {num(d, 1)} mm dışında; parça "
                        "yatakta devrilmeye meyleder."
                    ),
                    method="eş yoğunluk ağırlık merkezi / tablaya değen yüzlerin dışbükey zarfı",
                    approximate=False,
                )
            )
    return out


# --------------------------------------------------------------------------- warping


def check_warping(a: PoseAnalysis, setup: PrintSetup) -> list[Finding]:
    bf = a.pose.bed_faces
    if not bf.any():
        return []
    tri = a.pose.tri[bf][:, :, :2]
    polys = [Polygon(t) for t in tri if Polygon(t).area > 1e-9]
    if not polys:
        return []
    foot = unary_union(polys)
    geoms = list(foot.geoms) if foot.geom_type == "MultiPolygon" else [foot]
    minx, miny, maxx, maxy = foot.bounds
    diag = float(np.hypot(maxx - minx, maxy - miny))
    cls = material_class(setup)
    limit = TH["warp_diag_prone_mm"].value if cls == "prone" else TH["warp_diag_other_mm"].value
    if diag < limit:
        return []
    corners = []
    sharp = TH["warp_sharp_corner_deg"].value
    for g in geoms:
        s = g.simplify(0.25)
        if s.geom_type != "Polygon" or s.is_empty:
            continue
        c = np.asarray(s.exterior.coords)[:-1]
        ccw = s.exterior.is_ccw
        for i in range(len(c)):
            p0, p1, p2 = c[i - 1], c[i], c[(i + 1) % len(c)]
            v1, v2 = p0 - p1, p2 - p1
            n = np.linalg.norm(v1) * np.linalg.norm(v2)
            if n < 1e-9:
                continue
            ang = float(np.degrees(np.arccos(np.clip(v1 @ v2 / n, -1, 1))))
            # only convex corners count (the footprint's own interior angle)
            cross = v1[0] * v2[1] - v1[1] * v2[0]
            convex = (cross < 0) == ccw
            if ang < sharp and convex:
                corners.append((c[i], ang))
    if not corners:
        return []
    pts = np.array([[*p, 0.0] for p, _ in corners])
    regions = make_regions(pts, pts, np.array([1.0] * len(pts)), "mm2", gap=5.0, limit=MAX_REGIONS)
    sharpest = min(ang for _, ang in corners)
    if cls == "prone":
        sev, note = Severity.WARNING, f"çarpılmaya yatkın malzeme (profil: {setup.filament.name})"
    elif cls == "low":
        sev, note = Severity.INFO, "malzeme düşük çarpılmalı"
    else:
        sev, note = Severity.INFO, "malzeme sınıfı bilinmiyor, genel eşik kullanıldı"
    return [
        Finding(
            id="warping.1",
            kind=FindingKind.WARPING,
            severity=sev,
            value=round(diag, 1),
            threshold=limit,
            unit="mm",
            regions=regions,
            message=(
                f"Büyük düz taban: köşegen {num(diag, 0)} mm (eşik {num(limit, 0)} mm), "
                f"{len(corners)} keskin köşe (en dar {num(sharpest, 0)}°); köşelerden kalkma/"
                f"çarpılma riski, {note}; brim önerilir."
            ),
            method=(
                "ilk katman izinin sınır kutusu köşegeni ve ≤"
                f"{num(sharp, 0)}° iç açılı dışbükey köşeler; malzeme sınıfı filament profil "
                f"adındaki bütün sözcüklerden okunur ({cls}); "
                + _src("warp_diag_prone_mm", "warp_diag_other_mm", "warp_sharp_corner_deg")
            ),
            approximate=cls == "unknown",
        )
    ]


# --------------------------------------------------------------------------- layer height


def check_layer_height(limits: PrinterLimits) -> list[Finding]:
    nozzle = limits.nozzle_diameter_mm
    lim = TH["layer_height_factor"].value * nozzle
    h = limits.layer_height_mm
    if h <= lim + 1e-9:
        return []
    sev = Severity.BLOCKING if h > nozzle + 1e-9 else Severity.WARNING
    return [
        Finding(
            id="layer_height.1",
            kind=FindingKind.LAYER_HEIGHT,
            severity=sev,
            value=round(h, 3),
            threshold=round(lim, 3),
            unit="mm",
            message=(
                f"Katman yüksekliği {num(h, 2)} mm, nozül çapının %80'i olan {num(lim, 2)} mm'yi "
                "aşıyor"
                + ("; nozülden kalın katman çıkarılamaz." if sev is Severity.BLOCKING else ".")
            ),
            method="süreç profili layer_height_mm / nozül profili nozzle_diameter_mm; "
            + _src("layer_height_factor"),
            approximate=False,
        )
    ]


# --------------------------------------------------------------------------- small holes


def _ring_holes(pose: Pose, per_axis: int = 14) -> list[tuple[int, np.ndarray, float, float]]:
    """Small circular rings in axis-aligned slices: (axis, centre3d, diameter, slice spacing)."""
    mesh = pose.mesh
    lo, hi = mesh.bounds
    found = []
    for axis in range(3):
        normal = np.zeros(3)
        normal[axis] = 1.0
        span = hi[axis] - lo[axis]
        if span < 0.5:
            continue
        hs = np.linspace(lo[axis] + 0.03 * span, hi[axis] - 0.03 * span, per_axis)
        spacing = float(hs[1] - hs[0])
        try:
            paths = mesh.section_multiplane(
                plane_origin=np.zeros(3), plane_normal=normal, heights=hs
            )
        except Exception:  # noqa: BLE001, S112 - a failed slice only loses that axis
            continue
        for p in paths:
            if p is None or len(p.entities) == 0:
                continue
            to3d = np.asarray(p.metadata["to_3D"])
            for poly in p.polygons_full:
                for ring in poly.interiors:
                    pg = Polygon(ring)
                    if pg.area <= 0 or pg.length <= 0:
                        continue
                    circ = 4 * np.pi * pg.area / pg.length**2
                    rect = np.asarray(pg.minimum_rotated_rectangle.exterior.coords)
                    sides = np.linalg.norm(np.diff(rect, axis=0), axis=1)[:2]
                    if circ < 0.85 or sides.max() / max(sides.min(), 1e-9) > 1.25:
                        continue
                    c = np.array(pg.centroid.coords[0])
                    c3 = (to3d @ np.array([c[0], c[1], 0.0, 1.0]))[:3]
                    found.append((axis, c3, 2 * float(np.sqrt(pg.area / np.pi)), spacing))
    return found


def check_small_holes(pose: Pose, cal: Calibration) -> list[Finding]:
    holes = _ring_holes(pose)
    if not holes:
        return []
    shrink = cal.hole_shrink_mm
    items = []
    for axis, c3, dia, spacing in holes:
        vertical = axis == 2
        lim = TH["hole_vertical_min_mm" if vertical else "hole_horizontal_min_mm"].value
        eff = dia - shrink
        if eff < lim and dia > 0.2:
            items.append((axis, c3, dia, eff, lim, spacing))
    if not items:
        return []
    lo, hi = [], []
    for axis, c3, dia, _, _, spacing in items:
        half = np.full(3, dia / 2)
        half[axis] = spacing / 2
        lo.append(c3 - half)
        hi.append(c3 + half)
    lo_a, hi_a = np.asarray(lo), np.asarray(hi)
    lab = cluster_labels(lo_a, hi_a, 0.05)
    holes_c = []
    for k in np.unique(lab):
        sel = np.flatnonzero(lab == k)
        axis = items[sel[0]][0]
        eff = float(np.mean([items[i][3] for i in sel]))
        holes_c.append((axis, eff, items[sel[0]][4], box_region(lo_a[sel], hi_a[sel], eff, "mm")))
    holes_c.sort(key=lambda h: h[1])
    out: list[Finding] = []
    for vertical in (False, True):
        group = [h for h in holes_c if (h[0] == 2) == vertical]
        if not group:
            continue
        worst = group[0]
        lim = worst[2]
        kind_txt = "dikey" if vertical else "yatay"
        why = (
            "küçük çıkar (kalibrasyon hole_shrink_mm dahil)"
            if vertical
            else "tavanı sarkıp bozulur"
        )
        out.append(
            Finding(
                id=f"small_hole.{len(out) + 1}",
                kind=FindingKind.SMALL_HOLE,
                severity=Severity.WARNING,
                value=round(worst[1], 3),
                threshold=lim,
                unit="mm",
                regions=tuple(h[3] for h in group[:MAX_REGIONS]),
                message=(
                    f"{len(group)} {kind_txt} eksenli küçük delik: en küçüğü Ø{num(worst[1], 2)} mm, "
                    f"eşik Ø{num(lim, 1)} mm; {why}."
                ),
                method=(
                    "eksene dik 14 kesitte kapalı dairesel halkalar (dairesellik ≥0,85); "
                    f"çap = alan eşdeğeri − hole_shrink_mm ({num(shrink, 2)}); eğik eksenli delikler "
                    "görülmez; "
                    + _src("hole_vertical_min_mm" if vertical else "hole_horizontal_min_mm")
                ),
                approximate=True,
            )
        )
    return out
