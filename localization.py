"""Localization infrastructure.

All user-facing text is centralised here and addressed through stable
identifiers. Only Turkish is provided for now, but adding another language is a
matter of appending a new dictionary keyed by the same identifiers.
"""

from __future__ import annotations

DEFAULT_LANGUAGE = "tr"

STRINGS: dict[str, dict[str, str]] = {
    "tr": {
        "LANGUAGE_NAME": "Türkçe",
        "PERIOD_TODAY": "Bugün",
        "PERIOD_WEEK": "Bu hafta",
        "PERIOD_MONTH": "Bu ay",
        "PERIOD_QUARTER": "Son 3 ay",
        "PERIOD_ALL": "Tüm zamanlar",
        "DASH_DAILY": "Bugünkü tekrarlar",
        "DASH_DAILY_PROGRESS": "{done} / {total} tamamlandı · {remaining} kalan",
        "DASH_DAILY_DONE": "Bugünkü tekrarlar tamamlandı.",
        "DASH_START": "Tekrara başla",
        "DASH_WAIT": "Kalan tekrarlar planlanan saatlerinde açılacak.",
        "DASH_TOTAL": "Toplam kelime",
        "DASH_ADDED": "Eklenen kelime",
        "DASH_STREAK": "Aktif gün serisi",
        "DASH_ACTIVITY": "Seçilen dönemde tekrarlar",
        "DASH_ACCURACY": "Hatırlama oranı",
        "DASH_DAYS": "{days} gün",
        "DASH_NO_REVIEWS": "Henüz tekrar yok",
        # -- Main window ---------------------------------------------------- #
        "WORD_PLACEHOLDER": "Kelime yazın...",
        "TRANSLATION_PLACEHOLDER": "Çeviri",
        "SAVE_TOOLTIP": "Sözlüğe kaydet (Ctrl+S)",
        "DICTIONARY_TOOLTIP": "Sözlüğü aç",
        "LEARNING_TOOLTIP": "Kelime çalış",
        "SETTINGS_TOOLTIP": "Ayarlar",
        "PIN_TOOLTIP": "Sabitle",
        "UNPIN_TOOLTIP": "Sabitlemeyi kaldır",
        "TRANSLATING": "Çevriliyor...",
        "TRANSLATION_NOT_FOUND": "Çeviri bulunamadı",
        "TRANSLATION_ERROR": "Çeviri başarısız",
        # -- System tray ---------------------------------------------------- #
        "SHOW_WORDPOCKET": "Wordpocket'i Göster",
        "EXIT": "Çıkış",
        # -- Common --------------------------------------------------------- #
        "OK": "Tamam",
        "CANCEL": "İptal",
        "SAVE": "Kaydet",
        "CLOSE": "Kapat",
        "DELETE": "Sil",
        "EDIT": "Düzenle",
        "ADD": "Ekle",
        "SEARCH": "Ara",
        "WARNING": "Uyarı",
        "ERROR": "Hata",
        "INFO": "Bilgi",
        "SUCCESS": "Başarılı",
        "ARE_YOU_SURE": "Emin misiniz?",
        "LOADING": "Yükleniyor...",
        "NO_DATA": "Gösterilecek kayıt yok",
        # -- Dictionary window ---------------------------------------------- #
        "DICTIONARY_TITLE": "Sözlük",
        "ADD_WORD": "Kelime Ekle",
        "EDIT_WORD": "Kelimeyi Düzenle",
        "DELETE_WORD": "Kelimeyi Sil",
        "DELETE_WORD_CONFIRM": "“{word}” kaydı silinsin mi?",
        "COL_WORD": "Kelime",
        "COL_MEANING": "Anlam",
        "COL_STATUS": "Durum",
        "COL_DUE": "Tekrar",
        "COL_ADDED": "Eklenme",
        "SEARCH_PLACEHOLDER": "Kelime veya anlam ara...",
        "FILTER_ALL": "Tümü",
        "FILTER_STATUS": "Durum:",
        "SORT_BY": "Sırala:",
        "SORT_ADDED_NEW": "En yeni",
        "SORT_ADDED_OLD": "En eski",
        "SORT_ALPHA_AZ": "A → Z",
        "SORT_ALPHA_ZA": "Z → A",
        "SORT_DUE": "Tekrar tarihi",
        "LANGUAGE_PAIR": "Dil çifti:",
        "WORD_EDIT_TITLE": "Kelimeyi Düzenle",
        "WORD_ADD_TITLE": "Yeni Kelime",
        "WORD_LABEL": "Kelime",
        "MEANINGS_LABEL": "Anlamlar",
        "MEANING_ADD": "Anlam ekle",
        "MEANING_REMOVE": "Seçili anlamı kaldır",
        "WORD_REQUIRED": "Kelime alanı boş olamaz.",
        "MEANING_REQUIRED": "En az bir anlam girmelisiniz.",
        "WORD_SAVED": "Kelime kaydedildi.",
        "WORD_ALREADY_EXISTS": "Bu kelime bu dil çiftinde zaten kayıtlı. Mevcut anlamlar gösteriliyor.",
        "EMPTY_DICTIONARY_TITLE": "Sözlük boş",
        "EMPTY_DICTIONARY_TEXT": "Çevirdiğiniz kelimeleri kaydetmek için ana penceredeki kaydet düğmesini kullanın.",
        "EMPTY_SEARCH_TITLE": "Sonuç bulunamadı",
        "EMPTY_SEARCH_TEXT": "Farklı bir arama terimi deneyin.",
        "EXPORT_PDF": "PDF Olarak Dışa Aktar",
        "PDF_EXPORT_ERROR": "PDF dışa aktarma hatası",
        "PDF_EXPORT_SUCCESS": "PDF başarıyla oluşturuldu.",
        "PDF_EXPORT_EMPTY": "Dışa aktarılacak kayıt yok.",
        "PDF_EXPORT_REQUIRES_LIBS": "PDF oluşturmak için 'reportlab' kütüphanesi gerekli.",
        "PDF_DIALOG_TITLE": "PDF olarak kaydet",
        "REFRESH": "Yenile",
        # -- Learning ------------------------------------------------------- #
        "LEARNING_TITLE": "Kelime Çalış",
        "LEARNING_SUBTITLE_READY": "Hazır olduğunuzda başlayın. Tekrar zamanı gelen kelimeler sorulur.",
        "LEARNING_SUBTITLE_DONE": "Bugünlük tekrar edilecek kelime kalmadı. Harika!",
        "LEARNING_START": "Çalışmayı Başlat",
        "LEARNING_PROGRESS": "Kalan: {remaining} · Doğru: {correct} · Yanlış: {wrong}",
        "LEARNING_SHOW_ANSWER": "Cevabı Göster",
        "LEARNING_QUESTION_HINT": "Anlamını hatırlıyor musunuz?",
        "LEARNING_ANSWER_LABEL": "Anlamı",
        "LEARNING_EMPTY_TITLE": "Çalışacak kelime yok",
        "LEARNING_EMPTY_TEXT": "Önce sözlüğe kelime ekleyin, ardından tekrar çalışın.",
        "LEARNING_SESSION_DONE": "Oturum tamamlandı",
        "LEARNING_SESSION_SUMMARY": "{total} kelime çalıştınız.",
        "LEARNING_STATS_TITLE": "İstatistikler",
        "RATING_FORGOT": "Hatırlayamadım",
        "RATING_HARD": "Zor",
        "RATING_REMEMBERED": "Orta",
        "RATING_EASY": "Kolay",
        "RATING_HINT": "Hatırlama durumunuzu değerlendirin",
        # -- Statuses (stable identifiers are kept in database.py) ---------- #
        "STATUS_NEW": "Yeni",
        "STATUS_LEARNING": "Öğreniliyor",
        "STATUS_REVIEW": "Tekrar",
        "STATUS_MASTERED": "Uzun aralık",
        # -- Statistics ----------------------------------------------------- #
        "STAT_TOTAL": "Toplam kelime",
        "STAT_DUE": "Bugün tekrar edilecek",
        "STAT_MASTERED": "Öğrenilen",
        "STAT_LEARNING": "Öğreniliyor",
        "STAT_REVIEWS": "Toplam tekrar",
        "STAT_ACCURACY": "Başarı oranı",
        "DUE_NEVER": "—",
        "DUE_TODAY": "Bugün",
        "DUE_TOMORROW": "Yarın",
        "DUE_IN_DAYS": "{days} gün sonra",
        "DUE_OVERDUE": "{days} gün gecikti",
        # -- Settings ------------------------------------------------------- #
        "SETTINGS_TITLE": "Ayarlar",
        "SETTINGS_SUBTITLE": "Uygulama tercihlerini ve kısayolları buradan yönetin.",
        "SETTINGS_FOOTER_HINT": "Yaptığınız değişiklikler kaydedildiğinde uygulanır.",
        "DISPLAY_THEME_TAB": "Görünüm",
        "SOURCE_LANGUAGES_TAB": "Kaynak Diller",
        "TARGET_LANGUAGES_TAB": "Hedef Diller",
        "SHORTCUTS_TAB": "Kısayollar",
        "HELP_TAB": "Yardım",
        "DISPLAY_LANGUAGE_GROUP": "Arayüz Dili",
        "DISPLAY_LANGUAGE_INFO": "Uygulama arayüzünün dili. Şu an için yalnızca Türkçe desteklenmektedir.",
        "LANGUAGE_LABEL": "Dil:",
        "THEME_GROUP": "Tema",
        "THEME_INFO": "Uygulamanın görünüm temasını seçin.",
        "THEME_SYSTEM": "Sistem teması",
        "THEME_LIGHT": "Açık tema",
        "THEME_DARK": "Koyu tema",
        "SOURCE_LANGUAGES_DESC": "Kaynak dil listesinden kullanmak istediğiniz dilleri işaretleyin. Sıralama kısayol numaralarını belirler.",
        "TARGET_LANGUAGES_DESC": "Hedef dil listesinden kullanmak istediğiniz dilleri işaretleyin. Sıralama kısayol numaralarını belirler.",
        "LANGUAGE_SHORTCUTS_TITLE": "Kısayol Sırası",
        "AUTO_DETECT_SHORTCUT_TITLE": "Otomatik Algılama",
        "AUTO_DETECT_INFO": "Kaynak dil butonuna uzun basıldığında dili otomatik algılar.",
        "AUTO_DETECT_SHORTCUT_LABEL": "Kısayol:",
        "AUTO_DETECT_PLACEHOLDER": "Örn: Ctrl+D",
        "AUTO_DETECT_HELP": "Kombinasyonu Ctrl, Alt, Shift ve bir harf ile yazın.",
        "LONG_PRESS_TITLE": "Uzun Basma",
        "LONG_PRESS_INFO": "Kaynak dil butonuna uzun bastığınızda dil otomatik algılanır ve çevrilir.",
        "SAVE_SHORTCUT_TITLE": "Kaydetme Kısayolu",
        "SAVE_SHORTCUT_INFO": "Çeviriyi sözlüğe kaydetmek için kullanılacak kısayol.",
        "SAVE_SHORTCUT_PLACEHOLDER": "Örn: Ctrl+S",
        "GLOBAL_SHORTCUT_TITLE": "Global Çeviri",
        "GLOBAL_SHORTCUT_INFO": "Başka bir uygulamada metni seçip bu kısayola bastığınızda seçili metin çevrilir.",
        "GLOBAL_SHORTCUT_LABEL": "Kısayol:",
        "GLOBAL_SHORTCUT_PLACEHOLDER": "Örn: Ctrl+Alt+T",
        "GLOBAL_SHORTCUT_HELP": "Örnek biçim: Ctrl+Alt+T. Kısayol arka planda global olarak kayıtlıdır.",
        "START_WITH_WINDOWS": "Windows ile birlikte başlat",
        "RESTORE_CLIPBOARD": "Seçili metni alırken panoyu koru",
        "HELP_GROUP": "Yardım ve Kılavuz",
        "HELP_WIZARD_BUTTON": "Kılavuzu Aç",
        "SELECT_LANGUAGES_WARNING": "En az bir kaynak ve bir hedef dil seçmelisiniz.",
        "SETTINGS_SAVED": "Ayarlar kaydedildi.",
        # -- First run wizard ----------------------------------------------- #
        "FIRST_SETUP_TITLE": "İlk Kurulum",
        "WIZARD_DISPLAY_TITLE": "Arayüz Dili",
        "WIZARD_DISPLAY_SUBTITLE": "Uygulama arayüzü için dili seçin.",
        "WIZARD_DISPLAY_INFO": "Kullanmak istediğiniz arayüz dilini seçin:",
        "WIZARD_TARGET_TITLE": "Hedef Diller",
        "WIZARD_TARGET_SUBTITLE": "Çevirilerin hangi dile yapılacağını seçin.",
        "WIZARD_SOURCE_TITLE": "Kaynak Diller",
        "WIZARD_SOURCE_SUBTITLE": "Çevirmek istediğiniz dilleri seçin.",
        "WIZARD_HELP_TITLE": "Kullanıma Hazır",
        "WIZARD_HELP_SUBTITLE": "Wordpocket kullanıma hazır.",
        "WIZARD_HELP_INFO": "Seçtiğiniz dillerin kısayolları otomatik oluşturulacaktır. Ayarlardan dilediğiniz zaman değiştirebilirsiniz.",
        "WIZARD_FINISH": "Bitir",
        "WIZARD_NEXT": "İleri",
        "WIZARD_BACK": "Geri",
        # -- Global shortcut / clipboard ------------------------------------ #
        "CLIPBOARD_EMPTY": "Panoda metin bulunamadı.",
        "GLOBAL_TRANSLATE_FAILED": "Seçili metin alınamadı. Metni elle girebilirsiniz.",
        # -- Single instance ------------------------------------------------ #
        "ALREADY_RUNNING": "Wordpocket zaten çalışıyor.",
        # -- Dashboard ------------------------------------------------------ #
        "DASHBOARD_TOOLTIP": "Panel",
        "DASHBOARD_TITLE": "Wordpocket Paneli",
        "DASHBOARD_TAGLINE": "Öğrenme ve çeviri merkezi",
        "NAV_MENU": "MENÜ",
        "NAV_SYSTEM": "SİSTEM",
        "NAV_OVERVIEW": "Genel Bakış",
        "NAV_DICTIONARY": "Sözlük",
        "NAV_LEARNING": "Kelime Çalışmaları",
        "NAV_SETTINGS": "Ayarlar",
        "DICTIONARY_PAGE_SUBTITLE": "Kaydettiğiniz kelimeleri görüntüleyin, düzenleyin ve yönetin.",
        # -- Overview page -------------------------------------------------- #
        "OVERVIEW_TITLE": "Genel Bakış",
        "OVERVIEW_SUBTITLE": "Günlük tekrarlarınızı ve çalışma geçmişinizi izleyin.",
        "OVERVIEW_PROGRESS_TITLE": "Öğrenme İlerlemesi",
        "OVERVIEW_STATS_TITLE": "Kelime İstatistikleri",
        "OVERVIEW_USAGE_TITLE": "Çeviri Kullanımı",
        "OVERVIEW_EMPTY": "Henüz veri yok. Çeviri yapın ve kelime kaydedin; istatistikleriniz burada görünecek.",
        "OVERVIEW_PROGRESS_CAPTION": "{mastered} / {total} kelime öğrenildi",
        "OVERVIEW_PROGRESS_EMPTY": "İlerlemeyi görmek için önce kelime kaydedin.",
        "OVERVIEW_PAIR_LABEL": "Aktif dil çifti",
        "OVERVIEW_PAIRS_USED": "Kullanılan dil çifti",
        "OVERVIEW_CACHE_LABEL": "Çeviri önbelleği",
        "OVERVIEW_NEVER": "—",
        "PERCENT": "%{value}",
        # -- Learning page -------------------------------------------------- #
        "LEARNING_PANEL_TITLE": "Kelime Çalışmaları",
        "LEARNING_PANEL_SUBTITLE": "Tekrar zamanı gelen kelimeleri çalışarak kalıcı öğrenin.",
        "LEARNING_PAIR_LABEL": "Dil çifti",
        "LEARNING_DUE_CARD": "Tekrar edilecek",
        "LEARNING_START_SESSION": "Oturumu Başlat",
        "LEARNING_NO_DUE": "Şu an tekrar edilecek kelime yok. Yeni kelimeler ekleyerek liste oluşturabilirsiniz.",
        "LEARNING_SESSION_HINT": "Tekrar zamanı gelen kelimelerle kısa bir çalışma oturumu başlatır.",
        "LEARNING_TOTAL_CARD": "Bu çiftte toplam",
    }
}


class LocalizationManager:
    """Resolves UI strings for the active language."""

    def __init__(self, language: str = DEFAULT_LANGUAGE) -> None:
        self.current_language = language if language in STRINGS else DEFAULT_LANGUAGE

    def set_language(self, language: str) -> None:
        if language in STRINGS:
            self.current_language = language

    def available_languages(self) -> list[str]:
        return list(STRINGS.keys())

    def language_name(self, language: str) -> str:
        return STRINGS.get(language, {}).get("LANGUAGE_NAME", language)

    def get(self, key: str, default: str | None = None, **kwargs) -> str:
        text = STRINGS.get(self.current_language, {}).get(key)
        if text is None:
            text = STRINGS.get(DEFAULT_LANGUAGE, {}).get(key, default if default is not None else key)
        if kwargs:
            try:
                return text.format(**kwargs)
            except Exception:
                return text
        return text
