"""User-visible text of the print stations (BASILABİLİRLİK, DİLİMLEME, GERİ BESLEME).

Code and tests are English. Everything a person reads is Turkish and lives here; the
instructions handed to the AI (work requests) are English. Numbers use the Turkish decimal
comma through ``verify.messages.num``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cadai_core.printing import FindingKind
from cadai_core.verify.messages import num, poss

# --------------------------------------------------------------------------- formats


def duration(seconds: float) -> str:
    """ "1 sa 12 dk", "45 dk", "40 sn"; rounded to the minute from one minute on."""
    total = round(seconds)
    if total < 60:
        return f"{total} sn"
    minutes = (total + 30) // 60
    hours, minutes = divmod(minutes, 60)
    if hours == 0:
        return f"{minutes} dk"
    return f"{hours} sa {minutes} dk" if minutes else f"{hours} sa"


def filament_amount(mm: float, grams: float | None) -> str:
    text = f"{num(mm / 1000.0, 2)} m"
    return text + (f" ({num(grams, 1)} g)" if grams is not None else "")


def percent(fraction: float) -> str:
    return f"%{num(fraction * 100.0, 0)}"


SETTING_LABELS: Mapping[str, str] = {
    "layer_height": "katman yüksekliği",
    "initial_layer_print_height": "ilk katman yüksekliği",
    "wall_loops": "duvar sayısı",
    "top_shell_layers": "üst kabuk katmanı",
    "bottom_shell_layers": "alt kabuk katmanı",
    "sparse_infill_density": "dolgu oranı",
    "sparse_infill_pattern": "dolgu deseni",
    "enable_support": "destek",
    "support_type": "destek türü",
    "brim_type": "kenar (brim)",
    "brim_width": "kenar (brim) genişliği",
    "speed_scale": "hız çarpanı",
}


def setting_value(key: str, value: Any) -> str:
    if isinstance(value, bool) or (key == "enable_support" and value in (0, 1, "0", "1")):
        return "açık" if value in (True, 1, "1", "true", "True") else "kapalı"
    if isinstance(value, float):
        return num(value, 2 if key.endswith("height") else 1).rstrip("0").rstrip(",") or "0"
    return str(value)


def setting_line(key: str, value: Any) -> str:
    return f"{SETTING_LABELS.get(key, key)}: {setting_value(key, value)}"


# --------------------------------------------------------------------------- printability

LABEL_BED = "Tabla tipi"
LABEL_TEMPERATURE = "Sıcaklık uyarısı"


def bed_reason_given(plate: str) -> str:
    return f"tabla tipi: {plate} — kurulumda belirtilmiş"


def bed_reason_picked(plate: str, why: str) -> str:
    return f"tabla tipi: {plate} — kullanıcı seçti ({why})"


def plate_option_text(plate: str, temp: float | None, initial: float | None) -> str:
    if temp is None or temp <= 0:
        return f"{plate} — sıcaklık tanımsız (dilimleyicinin genel varsayılanı kullanılır)"
    first = f", ilk katman {initial:g} °C" if initial is not None and initial != temp else ""
    return f"{plate} — {temp:g} °C{first}"


def bed_question(why: str, options: list[str]) -> str:
    return "\n".join(
        [
            "Hangi tabla tipiyle basılacak? Hat bunu kendi seçmedi: " + why + ".",
            *(f"- {o}" for o in options),
            "",
            "Tablanın o tipini seçin; sıcaklık filament profilinden gelir.",
        ]
    )


def temperature_lines(t: Any) -> list[str]:
    """The nozzle and bed temperatures a card or report shows (``slicer.bedtype.Temperatures``)."""

    def pair(a: float | None, b: float | None) -> str:
        if a is None:
            return "tanımsız"
        return f"{a:g} °C" + (f" (ilk katman {b:g} °C)" if b is not None and b != a else "")

    out = [f"Nozül sıcaklığı: {pair(t.nozzle_c, t.nozzle_initial_c)}"]
    if t.plate:
        out.append(
            f"Tabla sıcaklığı ({t.plate}): "
            + (
                pair(t.bed_c, t.bed_initial_c)
                if t.bed_c is not None
                else "tanımsız (filament profili tanımlamıyor)"
            )
        )
    return out


LABEL_SLICER = "Dilimleyici hazır"
LABEL_ANALYZER = "Basılabilirlik çözümleyicisi"
LABEL_SETUP = "Baskı kurulumu"
LABEL_COMPAT = "Yazıcı, filament ve süreç uyumu"
LABEL_FITS = "Parça tablaya sığıyor"
LABEL_OVERRIDES = "Uygulanacak ayarlar geçerli"
LABEL_NEEDED_SETTING = "Gereken ayar uygulanıyor"

SLICER_MISSING_MSG = "Dilimleyici (OrcaSlicer) hazır değil: {why}"
SLICER_MISSING_HINT = (
    "Dilimleyiciyi kurun ya da güncelleyin: uygulamada Ayarlar, ya da daemon üzerinden "
    "POST /v1/print/slicer/update. Kurulum yüzlerce MB indirir, bu yüzden hat bunu "
    "kendiliğinden yapmaz. Sonra line retry."
)
ANALYZER_MISSING_MSG = "Basılabilirlik çözümleyicisi yüklenemedi: {why}"
ANALYZER_MISSING_HINT = "Uygulamayı güncelleyin; bu bir kurulum sorunudur, modelle ilgisi yok."
ANALYZER_FAILED_MSG = "Basılabilirlik çözümlemesi çalışamadı: {why}"
ANALYZER_FAILED_HINT = "line retry ile yeniden deneyin; sürerse modeli (STL) gözden geçirin."

SETUP_STORE_BROKEN = "Kayıtlı baskı kurulumu dosyası okunamıyor ({why})."

COMPAT_NO_MSG = "{machine}, {filament} ve {process} birbiriyle uyumlu değil."
COMPAT_NO_HINT = (
    "Uyumlu bir filament ve süreç seçin: project printers ile arayın, project print_setup "
    "propose ile yeni kurulum önerin, kullanıcı onaylasın; sonra line rerun station=printability."
)
COMPAT_UNKNOWN_MSG = "Uyumluluk doğrulanamadı; dilimleyici ve G-code doğrulaması karar verecek."
COMPAT_UNKNOWN_HINT = "Gerek yok: dilimleme ve G-code doğrulaması uyumsuzluğu yine yakalar."
SETUP_PROFILE_MISSING = "Kurulumdaki profil çözülemedi: {why}"

NOT_FITTING_MSG = "Parça hiçbir yönde tabla hacmine sığmıyor."
NOT_FITTING_HINT = (
    "Ölçüleri küçültmek için analiz istasyonuna dönün (line rerun station=analysis), ya da "
    "daha büyük bir yazıcı için yeni kurulum önerin (project print_setup propose)."
)

OVERRIDE_INVALID_MSG = "Çözümleyicinin istediği ayar geçersiz: {why}"
OVERRIDE_INVALID_HINT = "Bu hat tarafında bir hatadır; line rerun station=printability."
NEEDED_SETTING_MISSING_MSG = "Bir bulgu ayar gerektiriyor ama rapor hiçbir ayar vermedi: {finding}"
NEEDED_SETTING_MISSING_HINT = "line rerun station=printability; sürerse bunu bildirin."

UNCALIBRATED_NOTE = " (kalibrasyon ölçülmedi: genel varsayılan değerlerle)"
CALIBRATION_DEPENDENT = frozenset(
    {
        FindingKind.OVERHANG,
        FindingKind.BRIDGE,
        FindingKind.CLEARANCE,
        FindingKind.SMALL_HOLE,
        FindingKind.WARPING,
    }
)

KIND_HINT: Mapping[FindingKind, str] = {
    FindingKind.BUILD_VOLUME: (
        "Ölçüleri kullanıcıyla gözden geçirin (line rerun station=analysis) ya da daha büyük "
        "tablalı bir yazıcı önerin (project print_setup propose, sonra line rerun "
        "station=printability)."
    ),
    FindingKind.THIN_WALL: "Duvarı kalınlaştırın: modeli düzeltin (line rerun station=build).",
    FindingKind.SMALL_FEATURE: "Özelliği büyütün ya da kaldırın (line rerun station=build).",
    FindingKind.OVERHANG: "Çıkıntıyı pahlayın ya da yönü değiştirin (line rerun station=build).",
    FindingKind.BRIDGE: "Köprü açıklığını kısaltın ya da destekleyin (line rerun station=build).",
    FindingKind.FLOATING: "Havada başlayan adayı gövdeye bağlayın (line rerun station=build).",
    FindingKind.BED_CONTACT: "Tabla temasını artırın (line rerun station=build).",
    FindingKind.STABILITY: "Tabanı genişletin (line rerun station=build).",
    FindingKind.SMALL_HOLE: "Deliği büyütün ya da delik payı ekleyin (line rerun station=build).",
    FindingKind.CLEARANCE: "Boşluğu artırın (line rerun station=build).",
    FindingKind.LAYER_HEIGHT: (
        "Süreç profilini değiştirin: project print_setup propose, kullanıcı onaylasın, sonra "
        "line rerun station=printability."
    ),
    FindingKind.WARPING: "Parçayı bölün ya da tabanı küçültün (line rerun station=build).",
    FindingKind.MESH: "Modeli yeniden üretin (line rerun station=build).",
}


def setup_card(
    *,
    title: str,
    machine: str,
    nozzle_mm: float,
    volume_mm: tuple[float, float, float],
    filament: str,
    process: str,
    layer_mm: float,
    bed_type: str,
    temperatures: list[str] | None = None,
) -> str:
    return "\n".join(
        [
            title,
            f"- Yazıcı: {machine}",
            f"- Nozül: {num(nozzle_mm)} mm",
            "- Tabla hacmi: " + " x ".join(num(v, 0) for v in volume_mm) + " mm",
            f"- Filament: {filament}",
            f"- Süreç: {process} (katman {num(layer_mm)} mm)",
            f"- Tabla tipi: {bed_type}",
            *(f"- {t}" if not t.startswith("Uyarı") else t for t in (temperatures or [])),
            "",
            "Bu kurulumla devam edilsin mi?",
        ]
    )


SETUP_TITLE_CONFIRMED = "Geçen seferki baskı kurulumu (onaylanmış):"
SETUP_TITLE_PROPOSED = "Önerilen baskı kurulumu (henüz onaylanmadı):"
SETUP_APPROVE = "Onayla"
SETUP_APPROVE_WORDS = frozenset({"onayla", "onay", "evet", "tamam"})

SETUP_WORK_INSTRUCTIONS_NONE = (
    "There is no print setup yet. ASK THE USER which printer and which material they will print "
    "with (printer model and nozzle, filament type/brand, quality: layer height, bed plate type). "
    "Do not guess. Then find real profiles with `project printers` (kind=machine, then "
    "kind=filament and kind=process with machine=<the printer's name> so only compatible ones "
    "are listed). Propose with `project print_setup action=propose` (machine, filament, process "
    "and bed_type as returned). You cannot confirm it: the user does that in the app or by "
    "answering the confirmation card. Then call `line advance`. Read `project guide "
    "topic=printing` first."
)
SETUP_WORK_INSTRUCTIONS_REPLY = (
    "The user answered the print-setup card with their own words: {reply!r}. Treat it as a "
    "change request: find the matching profiles with `project printers` and send a new "
    "`project print_setup action=propose`, then `line advance`. The user will be asked to "
    "confirm the new setup. If the words are only a question, answer it to the user and "
    "propose the same setup again."
)
SETUP_WORK_INSTRUCTIONS_BROKEN = (
    "The stored print setup cannot be used ({why}). ASK THE USER which printer and material "
    "to use, find profiles with `project printers`, send `project print_setup action=propose`, "
    "then `line advance`."
)


def orientation_question(
    candidates: list[tuple[str, float, float, float]], note: str | None
) -> str:
    lines = ["Parça için yakın puanlı baskı yönleri bulundu. Hangisi kullanılsın?"]
    if note:
        lines.append(f"Yönlendirme notunuz: {note}")
    for i, (label, support_mm3, overhang, height) in enumerate(candidates, 1):
        lines.append(
            f"{i}. {label}: destek {num(support_mm3 / 1000.0, 1)} cm³, "
            f"çıkıntı {num(overhang, 0)} mm², yükseklik {num(height, 1)} mm"
        )
    return "\n".join(lines)


def orientation_chosen_note(label: str, source: str) -> str:
    return f"Baskı yönü: {label} ({source})."


def printability_summary(n_checks: int, bad_labels: list[str], orientation: str) -> str:
    if not bad_labels:
        return f"Basılabilirlik: {n_checks} kontrolün tümü geçti; yön: {orientation}."
    return (
        f"Basılabilirlik: {n_checks} kontrolden {poss(len(bad_labels))} kaldı: "
        + ", ".join(bad_labels)
        + "."
    )


# --------------------------------------------------------------------------- slice

LABEL_SLICE_OK = "Dilimleme"
LABEL_VERIFY = "G-code, profillerle uyumlu"
LABEL_GCODE_VOLUME = "G-code baskı hacmi içinde"
LABEL_LAYERS = "Katman sayısı yükseklikle tutarlı"
LABEL_FILAMENT = "Filament kullanımı"
LABEL_SUPPORT = "Destek beklentiyle tutarlı"
LABEL_WARN = "Dilimleyici uyarısı"

SLICE_FAILED_MSG = "Dilimleme başarısız: {why}"
SLICE_FAILED_HINT_PROFILE = (
    "Kurulumu değiştirin (project print_setup propose, kullanıcı onaylasın) ve line rerun "
    "station=printability."
)
SLICE_FAILED_HINT_SETTING = (
    "Ayar geçersiz: line rerun station=printability ya da geri beslemede kabul edilen öneriyi "
    "gözden geçirin."
)
SLICE_FAILED_HINT_MODEL = "Modeli gözden geçirin (line rerun station=build)."
SLICE_FAILED_HINT_RETRY = "line retry ile yeniden deneyin."


def verify_mismatch(key: str, expected: Any, actual: Any) -> str:
    return (
        f"G-code'da {key} beklenenle uyuşmuyor: beklenen {expected}, ölçülen {actual}. "
        "Bu G-code yanlış ayarla basılırdı, teslim edilmez."
    )


VERIFY_HINT = "line rerun station=slice; sürerse profili ve dilimleyici sürümünü kontrol edin."


def gcode_volume_failed(axes: list[str]) -> str:
    return "G-code baskı hacminin dışına taşıyor: " + "; ".join(axes) + "."


GCODE_VOLUME_HINT = "Yönü ya da yazıcıyı değiştirin (line rerun station=printability)."


def layers_mismatch(layers: int, expected: float, height: float, layer: float) -> str:
    return (
        f"Katman sayısı {layers}; {num(height, 1)} mm yükseklik ve {num(layer)} mm katmanla "
        f"yaklaşık {num(expected, 0)} katman beklenirdi."
    )


LAYERS_HINT = "line rerun station=slice; sürerse yönü ve katman ayarını kontrol edin."
FILAMENT_ZERO_MSG = "G-code hiç filament kullanmıyor."
FILAMENT_ZERO_HINT = "Model boş olabilir: line rerun station=build."


def support_inconsistent(expected: bool, found: bool) -> str:
    if expected and not found:
        return "Analiz destek açtı ama G-code'da destek yok."
    return "Analiz destek istemedi ama G-code'da destek var."


SUPPORT_HINT = "line rerun station=slice; sürerse profildeki destek ayarını kontrol edin."


def slice_summary(n_checks: int, bad: list[str]) -> str:
    if not bad:
        return f"Dilimleme: {n_checks} kontrolün tümü geçti."
    return f"Dilimleme: {n_checks} kontrolden {poss(len(bad))} kaldı: " + ", ".join(bad) + "."


SUPPORT_OFF_REASON = "Basılabilirlik analizi destek gerektirmedi; profildeki destek kapatıldı."
FEEDBACK_REASON = "Kullanıcı geri besleme önerisini kabul etti: {title}"

# --------------------------------------------------------------------------- feedback

LABEL_RERUN = "Kabul edilen öneriler uygulanmadı"
LABEL_DECISION = "Geri besleme kararı"
LABEL_STOPPED = "Kullanıcı durdurdu"
LABEL_NOTE = "Kullanıcının geri beslemesi"

FB_ACCEPT = "Böyle bas"
FB_APPLY = "Önerileri uygula"
FB_STOP = "Durdur"


def feedback_summary_text(
    time_s: float, mm: float, grams: float | None, support_fraction: float, support_used: bool
) -> str:
    support = f"destek filamentin {percent(support_fraction)}'si" if support_used else "destek yok"
    return (
        f"Dilimleme sonucu: süre {duration(time_s)}, filament {filament_amount(mm, grams)}, "
        f"{support}."
    )


def feedback_question(summary: str, items: list[str], capped: bool) -> str:
    lines = [summary, "", "Öneriler:"]
    lines += [f"{i}. {t}" for i, t in enumerate(items, 1)]
    lines.append("")
    if capped:
        lines.append(
            f"Üç geri besleme turu tamamlandı; yeni öneri uygulanmaz. {FB_ACCEPT} ya da {FB_STOP}?"
        )
    else:
        lines.append(f'Ne yapalım? ("{FB_APPLY}: 1, 2" gibi seçin ya da kendi sözlerinizle yazın.)')
    return "\n".join(lines)


def no_suggestion_summary(summary: str) -> str:
    return f"Geri besleme: öneri yok. {summary}"


def rerun_message(titles: list[str], station_label: str) -> str:
    return (
        "Kullanıcı önerileri kabul etti: "
        + "; ".join(titles)
        + f". Uygulanması için {station_label} istasyonundan `rerun` gerekiyor."
    )


def rerun_hint(station: str, design: bool, hints: list[str]) -> str:
    base = f"line rerun station={station}."
    if design:
        base = (
            "Modelleyene yönelik: kabul edilen tasarım değişikliğini kaynakta uygulayın "
            "(" + " ".join(hints) + ") ve yeni model kaynağını gönderin; sonra "
            f"line rerun station={station}."
        )
    return base


def stopped_message() -> str:
    return "Kullanıcı hattı geri besleme aşamasında durdurdu."


STOPPED_HINT = "Yapılacak bir şey yok: kullanıcı yeni bir koşu isterse yeni run açın."


def note_message(text: str) -> str:
    return (
        f"Kullanıcı sorusunu kendi sözleriyle yanıtladı: {text!r}. Hat bunu seçeneklerden "
        "birine çeviremedi."
    )


NOTE_HINT = (
    "İsteği yorumlayıp uygulayın (örneğin line rerun station=<istasyon>) ya da kullanıcıya "
    "seçenekleri yeniden sunmak için line retry deyin."
)


def pending_titles_message(titles: list[str]) -> str:
    return "; ".join(titles)


# --------------------------------------------------------------------------- suggestions


def orient_title(label: str) -> str:
    return f'Parçayı "{label}" yönünde basın'


def orient_why(fraction: float, used: bool) -> str:
    if used:
        return f"Destek filamentin {percent(fraction)}'sini oluşturuyor."
    return "Destek kullanılıyor."


def orient_effect(now_mm3: float, then_mm3: float, label: str) -> str:
    return (
        f"Destek hacmi (yön analizi, ölçülen): {num(now_mm3 / 1000.0, 1)} cm³ -> "
        f"{num(then_mm3 / 1000.0, 1)} cm³"
        + (" (desteksiz)" if then_mm3 <= 0 else "")
        + f"; yön: {label}."
    )


ORIENT_NOTE_WARNING = " Yönlendirme notunuz var ({note}); değişikliğin buna uyduğunu kontrol edin."


def design_title(station: str) -> str:
    return "Çıkıntıyı destek gerektirmeyecek şekilde değiştirin"


def design_why(fraction: float, overhang_mm2: float) -> str:
    return (
        f"Hiçbir yönde destek sıfırlanmıyor; destek filamentin {percent(fraction)}'si, "
        f"çıkıntı alanı {num(overhang_mm2, 0)} mm²."
    )


def design_hint(overhang_mm2: float, where: str | None) -> str:
    place = f" Yer: {where}." if where else ""
    return (
        f"Reduce support: the chosen orientation has {overhang_mm2:.0f} mm2 of overhang that needs "
        "support. Replace it with a 45 degree chamfer, split the part, or turn the overhang "
        f"into a self-supporting shape.{place}"
    )


def layer_title(new: float, old: float) -> str:
    return f"Katman yüksekliğini {num(old)} mm yerine {num(new)} mm yapın"


def layer_why(time_s: float, threshold_s: float) -> str:
    return f"Baskı {duration(time_s)} sürüyor ({duration(threshold_s)} eşiğinin üstünde)."


def layer_effect(new_time_s: float) -> str:
    return (
        f"Tahmini süre ~{duration(new_time_s)} (katman sayısı oranından hesaplandı: tahmin, "
        "gerçek süre dilimlemeyle ölçülür); yüzey daha pürüzlü olur."
    )


# --------------------------------------------------------------------------- deliver

LABEL_DELIVER_GCODE = "Teslim edilen G-code, doğrulanan dosya"
GCODE_TRACE_HINT = "Dilimlemeyi yeniden çalıştırın (line rerun station=slice)."


def gcode_not_traceable(why: str) -> str:
    return f"Teslim edilen G-code, doğrulanan G-code ile aynı değil: {why}"


LABEL_PLAUSIBLE = "Sıcaklık malzemeye uygun"
PLAUSIBLE_HINT = (
    "Tabla tipini ya da filament profilini değiştirin: project print_setup (tabla tipini "
    "kullanıcı seçer), sonra line rerun station=printability."
)


def plausible_message(what: str, odd: list[float], material: str, rng: tuple[float, float]) -> str:
    values = ", ".join(f"{t:g}" for t in odd)
    return (
        f"{what} {values} °C; {material} için alışılmış aralık {rng[0]:g}–{rng[1]:g} °C. "
        + (
            "Tabla tipi yanlış seçilmiş olabilir."
            if what == "Tabla"
            else "Filament profili yanlış seçilmiş olabilir."
        )
        + " G-code'un kendi sıcaklık komutlarından okundu."
    )


def effective_temperature_lines(eff: Mapping[str, Any]) -> list[str]:
    """Nozzle and bed temperatures read back from the G-code's own settings dump."""

    def pair(a: Any, b: Any) -> str:
        if a is None:
            return "?"
        return f"{a:g} °C" + (f" (ilk katman {b:g} °C)" if b is not None and b != a else "")

    return [
        "Nozül sıcaklığı: "
        + pair(eff.get("nozzle_temperature"), eff.get("nozzle_temperature_initial_layer")),
        "Tabla sıcaklığı: "
        + pair(eff.get("bed_temperature"), eff.get("bed_temperature_initial_layer")),
    ]
