"""User-visible text of the BUILD, NUMERIC_VERIFY, VISUAL_VERIFY and DELIVER stations.

Code, comments and test names are English. Labels, messages and fix hints shown to the user
are Turkish and live here. The only English prose is the instructions that go to the AI
(``WorkRequest.instructions``), which must fit 1200 characters.
"""

from __future__ import annotations

from cadai_core.verify.messages import num, poss

# --------------------------------------------------------------------------- build

LABEL_SANDBOX = "Güvenli çalıştırma ortamı"
LABEL_SANDBOX_LIMITED = "Çalıştırma ortamı (sınırlı kip)"
LABEL_PARAMS = "Özet parametreleri betikte"
LABEL_BUILD_OK = "Model kaynağı çalıştı"
LABEL_SOLIDS = "Gövde sayısı"
LABEL_MESH = "STL ve GLB üretildi"

SUBMIT_HINT = (
    "düzeltilmiş kaynağı line submit (station=build, work_id=model_source) ile gönderin, "
    "sonra line rerun station=build çalıştırın"
)
GUIDE_HINT = "Kılavuz: project {action:'guide', topic:'model_source'}."


def sandbox_weak(mode: str) -> str:
    return (
        f"Model kodu güçlü bir izolasyon olmadan ({mode}) çalıştırılırdı; kod çalıştırılmadı "
        "ya da sonucu güvenilir değil."
    )


SANDBOX_HINT = (
    "Bu istasyon yalnızca çekirdek sandbox'ı etkinken çalışır. Kullanıcıya bildirin: bu "
    "makinede güçlü sandbox yok; uygulamayı desteklenen bir platformda çalıştırın."
)
SANDBOX_UNKNOWN = "Arka uç, kodun hangi izolasyonla çalıştığını bildirmedi."


def params_missing(names: list[str]) -> str:
    return "Betikteki PARAMS sözlüğünde özetin şu parametreleri yok: " + ", ".join(names) + "."


PARAMS_NOT_LITERAL = (
    "Betikte en üst düzeyde, yalnızca ad ve sayı içeren bir `PARAMS = {...}` sözlüğü bulunamadı."
)


def params_hint(values: dict[str, float]) -> str:
    listing = ", ".join(f"{k}={v:g}" for k, v in values.items())
    return (
        f"PARAMS sözlüğüne bu adları ekleyin ve geometriyi bu değerlerden kurun ({listing}); "
        f"{SUBMIT_HINT}. {GUIDE_HINT}"
    )


def build_failed(error: str, line: int | None) -> str:
    where = f" (satır {line})" if line else ""
    return f"Model kaynağı çalıştırılamadı{where}: {error}"


def build_failed_hint(error: str, line: int | None) -> str:
    low = error.lower()
    if "timed out" in low:
        what = "Betik zaman sınırını aştı: pahalı boolean işlemlerini ve döngüleri azaltın"
    elif "memory" in low:
        what = "Betik bellek sınırını aştı: geometriyi sadeleştirin"
    elif "valid b-rep" in low:
        what = (
            "Katı kendi içinde geçersiz: hata metnindeki konuma bakın. Fillet/pah yarıçapı komşu "
            "kenardan ya da duvardan büyük olabilir, desen kopyaları üst üste biniyor olabilir, "
            "süpürme/loft profili kendini kesiyor olabilir. Her fillet ve booleandan sonra "
            "`.is_valid` denetleyerek bozan adımı bulun"
        )
    elif line:
        what = f"Kaynağın {line}. satırındaki hatayı düzeltin"
    else:
        what = "Hata metnini okuyup kaynağı düzeltin"
    return f"{what}; {SUBMIT_HINT}. {GUIDE_HINT}"


def solids_wrong(expected: int, actual: int) -> str:
    if actual < 1:
        return "Model hiç katı gövde üretmedi."
    return f"Özet {expected} gövde bekliyor, model {actual} gövde üretti."


def solids_hint(expected: int, actual: int) -> str:
    if actual > expected:
        return "Birbirine değmeyen parçalar ayrı gövde olur: parçaları çakıştırıp birleştirin (+)."
    return "Gövdeleri sayısı özetle uyuşacak biçimde kurun (gereksiz birleşimi/çıkarmayı gözden geçirin)."


def mesh_missing(missing: list[str]) -> str:
    return "Arka uç şu dosyaları üretmedi: " + ", ".join(missing) + "."


LABEL_MESH_CLEAN = "STL temizlendi ve kapalı"


def mesh_not_closed(report: dict | None, watertight: bool | None) -> str:
    if report is None:
        return "Üretilen STL kapalı (su geçirmez) değil; temizlik raporu da yok."
    bits = []
    if not report.get("watertight"):
        bits.append("kapalı değil")
    if not report.get("winding_consistent"):
        bits.append("yüzey yönleri tutarsız")
    if not report.get("volume_mm3", 0) > 0:
        bits.append("hacmi pozitif değil")
    if report.get("bodies") != report.get("expected_bodies"):
        bits.append(
            f"ağda {report.get('bodies')} gövde var, model {report.get('expected_bodies')} katıdan oluşuyor"
        )
    dropped = report.get("degenerate_dropped", 0)
    return (
        "Temizlenmiş STL katı sınamayı geçemedi: "
        + ", ".join(bits or ["bilinmeyen neden"])
        + f" ({dropped} sıfır alanlı üçgen atıldı)."
    )


MESH_CLEAN_HINT = (
    "Kendisiyle kesişen, sıfır kalınlıklı ya da yüzeyleri birbirine yalnızca bir kenarda/noktada "
    "değen geometri ağı açık bırakır. Böyle yerleri (ince duvar, teğet yüzey, üst üste binen "
    "kopya) kaldırın ya da hafifçe örtüştürün; " + "kaynağı yeniden gönderin."
)
MESH_CLEAN_NOTE = "{n} sıfır alanlı üçgen atıldı."

MESH_HINT = "Geometri geçerli bir katı mı? Betiği sadeleştirip yeniden gönderin."
BUILD_SKIPPED_NOTE = "Üretim başarısız olduğu için ölçülemedi."

# --------------------------------------------------------------------------- numeric

LABEL_NUMERIC_SUMMARY = "Sayısal doğrulama"

# --------------------------------------------------------------------------- visual

LABEL_VERDICT_VALID = "Görsel hüküm geçerli"
LABEL_ITEMS = "Görsel denetim"
LABEL_ISSUES = "Görselde engelleyici sorun"
LABEL_MINOR = "Görselde küçük sorunlar"
LABEL_MATCHES = "Model isteğe benziyor"
LABEL_STOPPED = "Kullanıcı görsel doğrulamayı durdurdu"

VISUAL_ASK_TEXT = (
    "Görsel doğrulama iki kez kaldı. Görsellere bakıp karar verin: Devam et (geçerli say) / Durdur"
)
VISUAL_CONTINUE = "Devam et (geçerli say)"
VISUAL_STOP = "Durdur"
VISUAL_QUESTION_ID = "visual_review"


def verdict_invalid(why: str) -> str:
    return f"Gönderilen görsel hüküm kullanılamaz: {why}"


VERDICT_HINT = (
    "Hükmü kılavuzdaki şemaya uygun yeniden gönderin (line submit, station=visual_verify, "
    "work_id=visual_verdict), sonra line rerun station=visual_verify. "
    "Kılavuz: project {action:'guide', topic:'visual_verdict'}."
)


def item_not_checked(label: str) -> str:
    return f"Yapay zekâ bu maddeyi kontrol etmedi: {label}."


ITEM_NOT_CHECKED_HINT = (
    "Denetim listesindeki her maddeyi hükümde yanıtlayın; hükmü yeniden gönderin "
    "(line submit, station=visual_verify, work_id=visual_verdict), sonra "
    "line rerun station=visual_verify."
)


def item_failed(label: str, note: str) -> str:
    note = note.strip()
    return f"Görsel denetimde kaldı: {label}" + (f". Not: {note}" if note else ".")


_UNSEEN_WORDS = (
    "cannot see",
    "can't see",
    "can not see",
    "not see",
    "not visible",
    "invisible",
    "hidden",
    "not shown",
    "no view",
    "unseen",
    "görünm",
    "göremi",
    "gizli",
)
_REVERSE_SUBMIT = (
    "Model gerçekten yanlışsa kaynağı düzeltip gönderin (line submit, station=build, "
    "work_id=model_source), sonra line rerun station=build."
)
_UNSEEN_ADVICE = (
    "Özellik görüntülerde görünmüyorsa modeli değiştirmeyin: hükümde o maddeyi "
    '"ok":"unseen" olarak bildirin (hat özelliğe bakan ek görünümler üretir, bu bir kalma '
    "sayılmaz)"
)


def item_failed_hint(label: str, note: str = "") -> str:
    """The note decides: a note about something not seen is no reason to change the model."""
    low = note.lower()
    unseen_first = any(w in low for w in _UNSEEN_WORDS)
    lead = f"'{label}' maddesi kaldı. "
    if unseen_first:
        return (
            f"{lead}Notunuz bir şeyin görünmediğini söylüyor. {_UNSEEN_ADVICE}. {_REVERSE_SUBMIT}"
        )
    return f"{lead}{_REVERSE_SUBMIT} {_UNSEEN_ADVICE}."


def item_unseen(label: str) -> str:
    return (
        f"Bu madde görüntülerde ve ek görünümlerde görülemedi, görsel olarak denetlenmedi: "
        f"{label}. Sayısal doğrulama bu özelliği zaten geçirdi."
    )


def item_unseen_blocking(label: str) -> str:
    return (
        f"Yapay zekâ bu maddeyi göremedi ('unseen'): {label}. Genel maddeler (biçim, oranlar, "
        "yerleşim) görünmez sayılamaz; yeniden bakıp ok:true ya da ok:false yanıtlayın."
    )


LABEL_FOLLOWUP = "Ek görünümler"


def followup_failed(labels: str, why: str) -> str:
    return (
        f"Ek görünümler çizilemedi ({why}); 'unseen' denen maddeler görsel olarak "
        f"denetlenmedi: {labels}. Sayısal doğrulama bu özellikleri zaten sınadı; hat durdurulmadı."
    )


def item_not_visible(label: str) -> str:
    return f"{label}: görsel olarak denetlenemez; sayısal doğrulamaya dayanır."


ITEM_UNSEEN_HINT = (
    "Bu madde zorunlu değildir; rapora yazılır. Gerçekten yanlış olduğunu düşünüyorsanız "
    "ok:false ile nedenini yazın."
)


def issues_blocking(listing: str) -> str:
    return f"Görselde engelleyici sorun bildirildi: {listing}"


ISSUES_HINT = (
    "Bildirilen sorunu gideren kaynağı gönderin (line submit, station=build, "
    "work_id=model_source), sonra line rerun station=build."
)


def issues_minor(listing: str) -> str:
    return f"Küçük sorunlar (uyarı, geçişi engellemez): {listing}"


MATCHES_FAILED = "Yapay zekâ, modelin isteğe benzemediğini bildirdi (matches=false)."
MATCHES_HINT = (
    "Modeli isteğe uygun yeniden kurun (line submit, station=build, work_id=model_source), "
    "sonra line rerun station=build."
)
STOPPED_MESSAGE = "Kullanıcı görsel doğrulamada 'Durdur' dedi."
STOPPED_HINT = "Kullanıcıyla konuşun; devam edilecekse yanıtını değiştirmesini isteyin."


def visual_summary(n_bad: int, n_total: int) -> str:
    if n_bad == 0:
        return f"Görsel doğrulama: {n_total} kontrolün tümü geçti."
    return f"Görsel doğrulama: {n_total} kontrolden {poss(n_bad)} kaldı."


# --------------------------------------------------------------------------- deliver

LABEL_FILES = "Teslim dosyaları"
LABEL_TRACEABLE = "Teslim edilen STL doğrulananla aynı"


def files_missing(names: list[str]) -> str:
    return "Teslim için gereken dosyalar yok ya da boş: " + ", ".join(names) + "."


def files_mismatch(names: list[str]) -> str:
    return "Kopyalanan dosyanın özeti artifact kaydıyla uyuşmuyor: " + ", ".join(names) + "."


FILES_HINT = "Üretim istasyonunu yeniden çalıştırın (line rerun station=build)."


def not_traceable(why: str) -> str:
    return f"Teslim edilen STL, sayısal doğrulamadan geçen STL ile aynı değil: {why}"


LABEL_DELIVER_MESH = "Teslim edilen STL kapalı ve sağlam"


def deliver_mesh_failed(why: str) -> str:
    return f"Teslim edilen STL dosyası yeniden yüklenip katı sınandı ve geçemedi: {why}"


DELIVER_MESH_HINT = "Üretimi yeniden çalıştırın (line rerun station=build)."
TRACEABLE_HINT = "Sayısal doğrulamayı yeniden çalıştırın (line rerun station=build)."
DELIVERED_SUMMARY = "Teslim dosyaları hazır ve doğrulanan modelle aynı."

STATUS_TR = {
    "pending": "bekliyor",
    "running": "çalışıyor",
    "passed": "geçti",
    "passed_waived": "kullanıcı kabulüyle geçti",
    "failed": "kaldı",
    "waiting_user": "kullanıcıyı bekliyor",
    "waiting_agent": "yapay zekâyı bekliyor",
    "skipped": "atlandı",
}

STATION_TR = {
    "intake": "Girdi alma",
    "analysis": "Analiz",
    "route": "Yol seçimi",
    "build": "Üretim",
    "numeric_verify": "Sayısal doğrulama",
    "visual_verify": "Görsel doğrulama",
    "mesh_prep": "Mesh hazırlığı",
    "printability": "Basılabilirlik",
    "slice": "Dilimleme",
    "feedback": "Geri besleme",
    "deliver": "Teslim",
}


def fmt_size(n: int) -> str:
    if n >= 1 << 20:
        return f"{num(n / (1 << 20), 2)} MB"
    if n >= 1 << 10:
        return f"{num(n / (1 << 10), 1)} KB"
    return f"{n} bayt"
