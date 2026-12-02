"""All user-visible text of the numeric verification station, in one place.

The code and the tests are English; every label, message and fix hint shown to the user is
Turkish and lives here, so a later translation touches this file only. Numbers use the
Turkish decimal comma ("2,60 mm"); lengths have two decimals.
"""

from __future__ import annotations

from collections.abc import Sequence

AXES = ("X", "Y", "Z")
INSIDE = "katı"
OUTSIDE = "boş"
MINUS = "−"


# ------------------------------------------------------------------ number formatting


def num(x: float, digits: int = 2) -> str:
    """Turkish decimal comma, fixed digits; negative numbers use the real minus sign."""
    if abs(x) < 0.5 * 10**-digits:
        x = 0.0
    return f"{x:.{digits}f}".replace(".", ",").replace("-", MINUS)


# Third-person possessive suffix by the LAST WORD of the reading (bir -> i, iki -> si, üç -> ü).
_POSS_ONES = {1: "i", 2: "si", 3: "ü", 4: "ü", 5: "i", 6: "sı", 7: "si", 8: "i", 9: "u"}
_POSS_TENS = {1: "u", 2: "si", 3: "u", 4: "ı", 5: "si", 6: "ı", 7: "i", 8: "i", 9: "ı"}


def poss(n: int) -> str:
    """A count with its Turkish possessive suffix: 1'i, 2'si, 3'ü, 6'sı, 40'ı, 100'ü, 1000'i.

    The suffix follows the last word read aloud, not the last digit alone: 10 is "on" (u),
    100 "yüz" (ü), 1000 "bin" (i). Exact for 0-9999.
    """
    n = abs(int(n))
    ones, tens, hundreds = n % 10, n // 10 % 10, n // 100 % 10
    if n == 0:
        suffix = "ı"  # sıfır
    elif ones:
        suffix = _POSS_ONES[ones]
    elif tens:
        suffix = _POSS_TENS[tens]
    elif hundreds:
        suffix = "ü"  # yüz
    else:
        suffix = "i"  # bin
    return f"{n}'{suffix}"


def signed(x: float, digits: int = 2) -> str:
    return ("+" if x >= 0 and abs(x) >= 0.5 * 10**-digits else "") + num(x, digits)


def mm(x: float) -> str:
    return f"{num(x)} mm"


def vec(v: Sequence[float], digits: int = 2) -> str:
    return "(" + "; ".join(num(c, digits) for c in v) + ")"


def percent(x: float) -> str:
    """'%2,28' (a leading real minus sign for negative values)."""
    return ("" if x >= 0 else MINUS) + f"%{num(abs(x) * 100, 2)}"


def direction(dev: Sequence[float]) -> str:
    """'2,60 mm -X yonunde' for a deviation dominated by one axis, else per-axis components."""
    mag = sum(c * c for c in dev) ** 0.5
    if mag < 0.005:
        return "sapma yok"
    k = max(range(3), key=lambda i: abs(dev[i]))
    if abs(dev[k]) >= 0.9 * mag:
        sign = "+" if dev[k] > 0 else MINUS
        return f"{mm(mag)} {sign}{AXES[k]} yönünde"
    parts = ", ".join(f"{signed(c)} {AXES[i]}" for i, c in enumerate(dev) if abs(c) >= 0.005)
    return f"{mm(mag)} ({parts})"


def shift_hint(dev: Sequence[float]) -> str:
    """Move instruction that undoes ``dev`` (the measured minus expected deviation)."""
    parts = [f"{AXES[i]} yönünde {signed(-c)} mm" for i, c in enumerate(dev) if abs(c) >= 0.005]
    return ", ".join(parts)


# ------------------------------------------------------------------ labels

LABEL = {
    "solids": "Gövde sayısı",
    "mesh.watertight": "Mesh su geçirmezliği",
    "mesh.degenerate_faces": "Dejenere üçgen temizliği",
    "size": "Boyut {axis}",
    "bbox.min": "Konum (alt sınır)",
    "volume": "Hacim",
    "hole.diameter": "Delik {id} çapı",
    "hole.position": "Delik {id} konumu",
    "hole.axis": "Delik {id} ekseni",
    "hole.depth": "Delik {id} derinliği",
    "holes.extra": "Fazladan delik",
    "hole.mouth": "Delik {id} ağzı",
    "hole.through": "Delik {id} boydan boya",
    "slot.width": "Uzun delik {id} genişliği",
    "slot.length": "Uzun delik {id} uzunluğu",
    "slot.position": "Uzun delik {id} konumu",
    "slot.direction": "Uzun delik {id} yönü",
    "slot.depth": "Uzun delik {id} derinliği",
    "slot.through": "Uzun delik {id} boydan boya",
    "slot.mouth": "Uzun delik {id} ağzı",
    "rslot.width": "Dikdörtgen yuva {id} genişliği",
    "rslot.length": "Dikdörtgen yuva {id} uzunluğu",
    "rslot.position": "Dikdörtgen yuva {id} konumu",
    "rslot.direction": "Dikdörtgen yuva {id} yönü",
    "rslot.depth": "Dikdörtgen yuva {id} derinliği",
    "rslot.through": "Dikdörtgen yuva {id} boydan boya",
    "rslot.corner_radius": "Dikdörtgen yuva {id} köşe yarıçapı",
    "rslot.mouth": "Dikdörtgen yuva {id} ağzı",
    "solid": "Katı nokta {n}",
    "void": "Boş nokta {n}",
    "points.solid": "Katı noktalar",
    "points.void": "Boş noktalar",
    "section": "Kesit {id} alanı",
    "wall": "Duvar {id} kalınlığı",
    "min_wall": "En ince duvar (yaklaşık)",
}

# ------------------------------------------------------------------ messages (str.format)

MOUTH_TR = {
    "none": "ağızsız (düz)",
    "chamfer": "pah",
    "countersink": "havşa",
    "counterbore": "kademeli (counterbore) havşa",
    "fillet": "yuvarlatma",
}

MSG = {
    "either_way": (
        "Neden modelde de özette de olabilir: model yanlışsa BUILD'de düzeltin; özet yanlışsa "
        "(ör. konum giriş yüzü yerine silindirin başladığı yerden yazılmış, ağız ya da oluk "
        "eksik) doğru özeti analize gönderin (line submit, station analysis) ve analizi "
        "yeniden çalıştırın (rerun analysis)."
    ),
    # mesh
    "mesh_unreadable": "Mesh dosyası okunamadı ({error}); sayısal doğrulama yapılamadı.",
    "mesh_open": (
        "Mesh temizlendikten sonra da su geçirmez değil: {open_edges} açık kenar, "
        "{faces} üçgen. Parça kapalı bir katı olmalı."
    ),
    "mesh_inconsistent": "Mesh üçgen yönleri tutarsız (kapalı ama yönlendirilemiyor).",
    "mesh_empty": "Mesh temizlendikten sonra hacmi sıfır ya da negatif.",
    "mesh_hint": (
        "Modeli kapalı bir katı olarak üretin: boolean işlemlerinden sonra sonucu kontrol edin, "
        "birbirine yalnızca kenarla değen gövdeler yerine yüzeyle örtüşen gövdeler kullanın."
    ),
    "degenerate_info": (
        "{n} sıfır alanlı üçgen atıldı ve köşeler birleştirildi (örneğin küre kutbu); "
        "temizlik sonrası mesh kapalı. Dilimleyiciler bunu kendiliğinden onarır."
    ),
    "not_checked_open_mesh": "Mesh kapalı olmadığı için ölçülemedi.",
    # solids
    "solids_bad": "Beklenen {exp} gövde, ölçülen {act} gövde.",
    "solids_hint": (
        "Parça {exp} gövdeden oluşmalı: ayrık parçaları birleştirin (union) ya da fazla gövdeyi "
        "silin; havada kalan veya yalnızca kenarla değen gövdeleri kontrol edin."
    ),
    # size / bbox / volume
    "size_bad": "Beklenen {exp}, ölçülen {act}: sapma {dev} mm (tolerans ±{tol}).",
    "size_hint": "{axis} boyutunu {delta} mm değiştirin ({target} yapın).",
    "size_hint_param": (
        "{param} parametresini {target} yapın ({axis} boyutu {delta} mm değişecek)."
    ),
    "bbox_bad": ("Alt sınır beklenen {exp}, ölçülen {act}: sapma {dir} (tolerans ±{tol} mm)."),
    "bbox_hint": "Parçayı {shift} kaydırın; yerleşim tarifi: {placement}.",
    "volume_bad": (
        "Beklenen hacim {exp} mm³, ölçülen {act} mm³: sapma {dev} mm³ ({rel}), tolerans ±{tol}."
    ),
    "volume_more": "Malzeme fazla: cep, delik ya da kabuk eksik olabilir.",
    "volume_less": "Malzeme eksik: fazla delik, cep ya da ince duvar olabilir.",
    "volume_hint": "{why} Kesit ve nokta kontrollerine bakarak hangi özelliğin farklı olduğunu bulun.",
    # holes
    "hole_diameter_bad": "Beklenen Ø{exp}, ölçülen Ø{act}: sapma {dev} mm (tolerans ±{tol}).",
    "hole_diameter_hint": "Delik {id} çapını {delta} mm değiştirin ({target} yapın).",
    "hole_diameter_hint_param": "{param} parametresini {target} yapın (delik {id} çapı).",
    "hole_position_bad": (
        "Delik {id} beklenen konum {exp}, ölçülen {act}: sapma {dir}, tolerans ±{tol} mm."
    ),
    "hole_position_hint": "Delik {id} merkezini {shift} kaydırın; hedef konum {exp}.",
    "hole_axis_bad": (
        "Delik {id} beklenen eksen {exp}, ölçülen {act}: {dev}° sapma, tolerans {tol}°."
    ),
    "hole_axis_hint": "Delik {id} eksenini {exp} yönüne çevirin (şu an {dev}° eğik).",
    "hole_depth_bad": "Delik {id} beklenen derinlik {exp} mm, ölçülen {act} mm (tolerans ±{tol}).",
    "hole_depth_hint": "Delik {id} derinliğini {delta} mm değiştirin ({target} yapın).",
    "hole_depth_through": (
        "Delik {id} {exp} mm derin olmalıydı ama boydan boya delik (kör değil)."
    ),
    "hole_depth_through_hint": "Delik {id} için {exp} mm derinlikte bir taban bırakın.",
    "hole_missing": ("Delik {id} bulunamadı (beklenen Ø{dia} {pos}, eksen {axis}); {nearest}."),
    "hole_missing_nearest": (
        "en yakın delik şurada: {pos}, Ø{dia}, eksen {axis}, {dist} mm uzakta"
    ),
    "hole_missing_none": "modelde hiç delik yok",
    "hole_missing_hint": (
        "Delik {id} eksik ya da çok yanlış yerde: Ø{dia} deliği {pos} noktasında, "
        "{axis} ekseninde açın."
    ),
    "hole_unmeasured": "Delik {id} ölçülemedi: {why}.",
    "hole_unmeasured_hint": (
        "Modeli STEP olarak (B-rep özellikleriyle) ya da deliği kesitte okunabilir biçimde verin."
    ),
    "why_no_ring": "özellik listesi boş (mesh yolu) ve bu konumda daire kesiti bulunamadı",
    "why_open_mesh": "mesh kapalı olmadığı için ölçülemedi",
    "why_no_axis_ring": "ikinci kesit düzleminde daire bulunamadı, eksen ölçülemedi",
    "extra_bad": (
        "Modelde özetin saymadığı {n_extra} özellik var: özette {n_exp} delik listeli ama "
        "modelde {n_extra} fazladan delik bulundu: {list}."
    ),
    "extra_item": "Ø{dia} konum {pos}, eksen {axis}",
    "extra_main_cavity": (
        "Bulunan delik parçanın ana iç boşluğu (boru deliği, halka içi) olabilir: "
        "özetin holes[] listesine ekleyin."
    ),
    "extra_main_cavity_hint": (
        "Parçayı boydan boya kat eden iç boşluk da bir deliktir: holes[] içine "
        "(çap, giriş noktası, eksen) yazın."
    ),
    "extra_hint": ("Özette olmayan delikleri kaldırın; ya da gerçekten isteniyorsa özete ekleyin."),
    "extra_two_causes": (
        "Model mi yanlış (istenmeyen delik açılmış), özet mi eksik (delik tarifte yok)? "
        "Yalnızca tam (360°) yuvarlak delikler sayılır; oluk, uzun delik ucu ve yuvarlatma "
        "sayılmaz. Özet tüm delikleri listeliyorsa expectations.features_exhaustive=true yazın "
        "(o zaman bu kontrol engelleyici olur)."
    ),
    "mouth_unmeasured": "{id} ağzı ölçülemedi: özellik listesi ağız bilgisi vermiyor.",
    "mouth_kind_bad": "{id} ağzı beklenen: {exp}; modelde: {act} ({geom}).",
    "mouth_bad": "{id} ağzı ({kind}) beklenenden farklı: {list}.",
    "mouth_dia_bad": "çap beklenen {exp} mm, ölçülen {act} mm (tolerans ±{tol})",
    "mouth_depth_bad": "derinlik beklenen {exp} mm, ölçülen {act} mm (tolerans ±{tol})",
    "mouth_angle_bad": "açı beklenen {exp}°, ölçülen {act}°",
    "mouth_hint": "{id} ağzının (havşa, pah, yuvarlatma, kademe) çapını ve derinliğini ölçüye getirin.",
    "through_bad": "{id} boydan boya olmalıydı ama karşı yüze çıkmıyor (tabanı ya da basamağı var).",
    "through_hint": "{id} için karşı yüze kadar delin; kör olması isteniyorsa özette through=false ve depth yazın.",
    "through_unmeasured": "{id} için karşı yüze çıkış B-rep'ten okunamadı (eğik ya da eğri yüzey).",
    "position_entry_unmeasured": (
        "Delik {id} ekseni özetteki noktadan geçiyor (yanal sapma {lat} mm) ama deliğin giriş "
        "yüzü B-rep'te bulunamadı (eğri yüzey ya da silindirik dış yüz); eksen boyunca konum "
        "ölçülemedi. Eksen, çap ve boş nokta kontrolleri deliği korumaya devam ediyor."
    ),
    "position_corner_note": (
        "(Köşe deliği: delik birden fazla yüzü kesiyor; giriş noktası halkanın en büyük payını "
        "taşıyan yüzde ölçüldü.)"
    ),
    "position_legacy_note": (
        "(Bu delik giriş yüzüne bağlanamadı; konum silindirik bölümün başladığı yerden ölçüldü.)"
    ),
    "slot_unmeasured": "Uzun delik {id} ölçülemedi: özellik listesi boş (mesh yolu).",
    "slot_nearest": "en yakın uzun delik: {pos}, genişlik {w} mm, uzunluk {length} mm",
    "slot_missing": (
        "Uzun delik {id} bulunamadı (beklenen genişlik {w} mm, uzunluk {length} mm, merkez {pos}); "
        "{near}."
    ),
    "slot_missing_hint": "Uzun delik {id} merkezde {pos} açın; iki yarım daire uçlu olmalı.",
    "slot_width_bad": "Uzun delik {id} beklenen genişlik {exp} mm, ölçülen {act} mm (tolerans ±{tol}).",
    "slot_width_hint": "Uzun delik {id} genişliğini {target} yapın.",
    "slot_length_bad": "Uzun delik {id} beklenen uzunluk {exp} mm, ölçülen {act} mm (tolerans ±{tol}).",
    "slot_length_hint": "Uzun delik {id} toplam uzunluğunu (uçlar dahil) {target} yapın.",
    "slot_position_bad": (
        "Uzun delik {id} beklenen merkez {exp}, ölçülen {act}: sapma {dir}, tolerans ±{tol} mm."
    ),
    "slot_position_hint": "Uzun delik {id} merkezini {shift} kaydırın; hedef {exp}.",
    "slot_direction_bad": (
        "Uzun delik {id} beklenen yön {exp}, ölçülen {act}: {dev}° sapma, tolerans {tol}°."
    ),
    "slot_direction_hint": "Uzun delik {id} uzun eksenini {exp} yönüne çevirin.",
    "rslot_missing": (
        "Dikdörtgen yuva {id} bulunamadı (beklenen genişlik {w} mm, uzunluk {length} mm, "
        "merkez {pos}); {near}."
    ),
    "rslot_nearest": (
        "en yakın dikdörtgen kesik: {pos}, genişlik {w} mm, uzunluk {length} mm, {dist} mm uzakta"
    ),
    "rslot_nearest_oblong": (
        "en yakın uzun delik (yuvarlak uçlu): {pos}, genişlik {w} mm, uzunluk {length} mm; "
        "yuva yuvarlak uçluysa shape'i 'oblong' yazın"
    ),
    "rslot_nearest_none": "modelde dikdörtgen kesik (pencere, cep) bulunamadı",
    "rslot_missing_hint": (
        "Yuva {id} için {pos} merkezinde {w} x {length} mm dikdörtgen bir kesik açın. Model "
        "doğruysa ama yuva yalnızca başka bir kesikle birleştiği ya da eğri/eğik yüzde olduğu "
        "için tanınamıyorsa, yuvayı slots[] yerine kesit (sections[]) ya da nokta "
        "(void_points[] / solid_points[]) beklentisiyle de koruyabilirsiniz."
    ),
    "rslot_unmeasured": "Dikdörtgen yuva {id} ölçülemedi: özellik listesi boş (mesh yolu).",
    "rslot_width_bad": (
        "Dikdörtgen yuva {id} beklenen genişlik {exp} mm, ölçülen {act} mm (tolerans ±{tol})."
    ),
    "rslot_width_hint": "Yuva {id} kısa kenarını {target} yapın.",
    "rslot_length_bad": (
        "Dikdörtgen yuva {id} beklenen uzunluk {exp} mm, ölçülen {act} mm (tolerans ±{tol})."
    ),
    "rslot_length_hint": "Yuva {id} uzun kenarını {target} yapın.",
    "rslot_position_bad": (
        "Dikdörtgen yuva {id} beklenen merkez {exp}, ölçülen {act}: sapma {dir}, "
        "tolerans ±{tol} mm."
    ),
    "rslot_position_hint": "Yuva {id} merkezini {shift} kaydırın; hedef {exp}.",
    "rslot_position_entry_unmeasured": (
        "Dikdörtgen yuva {id} yüzeye paralel düzlemde özetteki yerde (sapma {lat} mm) ama "
        "uçları dik bir yüze çıkmıyor (eğik ya da eğri duvar); giriş noktası ve derinlik "
        "ölçülemedi, bu kontrol yapılmadı."
    ),
    "rslot_direction_bad": (
        "Dikdörtgen yuva {id} beklenen uzun yön {exp}, ölçülen {act}: {dev}° sapma, "
        "tolerans {tol}°."
    ),
    "rslot_direction_hint": "Yuva {id} uzun kenarını {exp} yönüne çevirin.",
    "rslot_corner_bad": (
        "Dikdörtgen yuva {id} beklenen köşe yarıçapı {exp} mm, ölçülen {act} mm (tolerans ±{tol})."
    ),
    "rslot_corner_hint": "Yuva {id} köşelerini {target} yarıçaplı yapın.",
    "rslot_depth_unmeasured": (
        "Dikdörtgen yuva {id} derinliği ölçülemedi: uçları B-rep'te düz bir yüze bağlanmıyor."
    ),
    "extra_unmeasured": (
        "Özellik listesi boş (mesh yolu): fazladan delik sayısı güvenilir ölçülemedi."
    ),
    # points
    "points_all_ok": "{n} noktanın tamamı beklenen yerde.",
    "points_some_ok": "{ok}/{n} nokta tamam; kalanlar ayrı kontrollerde.",
    "points_unmeasured": "{n} nokta sınanamadı: mesh kapalı olmadığı için içeride/dışarıda ayrımı yapılamaz.",
    "solid_point_bad": (
        "Nokta {pos} malzemenin içinde olmalıydı ama boşlukta; en yakın yüzey {dist} mm uzakta."
    ),
    "void_point_bad": (
        "Nokta {pos} boşlukta olmalıydı ama malzemenin içinde; en yakın yüzey {dist} mm uzakta."
    ),
    "point_ambiguous": (
        "Nokta {pos} yüzeye yalnızca {dist} mm uzakta; mesh inceliğiyle ayırt edilemez "
        "(noktalar yüzeyden en az 0,5 mm uzak olmalı)."
    ),
    "solid_point_hint": (
        "Bu noktada malzeme olmalı: delik, cep ya da kabuk boşluğu fazla büyük/yanlış yerde olabilir."
    ),
    "void_point_hint": (
        "Bu noktada boşluk olmalı: delik, cep ya da kabuk boşluğu eksik/küçük ya da yanlış "
        "yerde olabilir."
    ),
    "point_ambiguous_hint": "Özetteki noktayı yüzeyden en az 0,5 mm içeri/dışarı alın.",
    # sections
    "section_bad": (
        "Beklenen kesit alanı {exp} mm², ölçülen {act} mm²: sapma {dev} mm² ({rel}), "
        "tolerans ±{tol}."
    ),
    "section_uncertainty": "(mesh inceliğinden kaynaklanan ölçüm belirsizliği ±{bound} mm² toleransa eklendi.)",
    "section_empty": "Kesit düzlemi parçayı kesmiyor (alan 0); beklenen {exp} mm².",
    "section_more": "Kesit fazla büyük: duvar kalın, fillet küçük ya da boşluk eksik olabilir.",
    "section_less": "Kesit küçük: duvar ince, fillet büyük ya da fazla boşluk olabilir.",
    "section_hint": "{why} Düzlem: nokta {point}, normal {normal}.",
    "section_unmeasured": "Kesit ölçülemedi: mesh kapalı değil.",
    # walls
    "wall_bad": ("Beklenen kalınlık {exp} mm, ölçülen {act} mm: sapma {dev} mm (tolerans ±{tol})."),
    "wall_miss": "Işın {origin} noktasından {dir} yönünde malzemeye çarpmadı; beklenen {exp} mm.",
    "wall_hint": "Duvar {id} kalınlığını {delta} mm değiştirin ({target} yapın).",
    "wall_hint_param": "{param} parametresini {target} yapın (duvar {id} {delta} mm değişecek).",
    "wall_hint_miss": "Işının çıkış noktası ve yönü modelle uyuşmuyor; duvarın yerini kontrol edin.",
    "wall_unmeasured": "Duvar kalınlığı ölçülemedi: mesh kapalı değil.",
    "min_wall_bad": (
        "En ince duvar yaklaşık {act} mm, özetteki alt sınır {exp} mm (yüzey örneklerinden, "
        "tolerans {tol} mm)."
    ),
    "min_wall_hint": "İnce bölgeyi en az {exp} mm yapın (şu an yaklaşık {act} mm).",
    "min_wall_unmeasured": "En ince duvar güvenilir ölçülemedi: {why}.",
    "why_no_samples": "yüzey örneklerinden kalınlık okunamadı",
    # summary
    "summary_ok": "{n} kontrolün tümü geçti.",
    "summary_bad": "{n} kontrolden {bad} kaldı: {labels}.",
    "summary_bad_nc": "{n} kontrolden {bad} kaldı, {nc} ölçülemedi: {labels}.",
    "summary_nc": "{n} kontrolden {nc} ölçülemedi: {labels}.",
    "summary_more": " ve {k} kontrol daha",
}


def text(key: str, **kw: object) -> str:
    return MSG[key].format(**kw)


def label(key: str, **kw: object) -> str:
    return LABEL[key].format(**kw)
