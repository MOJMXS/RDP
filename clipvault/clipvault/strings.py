"""Bilingual UI strings - Arabic by default, English available via settings."""

from __future__ import annotations

STRINGS = {
    "ar": {
        "app_title": "ClipVault - الحافظة الدائمة",
        "search": "ابحث في كل ما نسخته...",
        "filter_all": "الكل",
        "filter_text": "نصوص",
        "filter_image": "صور",
        "filter_pinned": "المثبّتة",
        "col_kind": "النوع",
        "col_preview": "المحتوى",
        "col_source": "المصدر",
        "col_when": "الوقت",
        "kind_text": "نص",
        "kind_image": "صورة",
        "btn_copy": "نسخ",
        "btn_pin": "تثبيت",
        "btn_unpin": "إلغاء التثبيت",
        "btn_delete": "حذف",
        "btn_clear": "تفريغ السجل",
        "btn_hide": "إخفاء",
        "preview_title": "المعاينة",
        "preview_empty": "اختر عنصراً لعرضه",
        "no_results": "لا توجد نتائج",
        "confirm_clear_title": "تفريغ السجل",
        "confirm_clear": "سيتم حذف كل العناصر غير المثبّتة نهائياً. هل تريد المتابعة؟",
        "copied": "تم النسخ إلى الحافظة",
        "deleted": "تم الحذف",
        "cleared": "تم حذف {n} عنصراً",
        "status": "{total} عنصر · {texts} نص · {images} صورة · {size}",
        "paused": "الالتقاط متوقف مؤقتاً",
        "running": "الالتقاط يعمل",
        "tray_show": "إظهار النافذة",
        "tray_pause": "إيقاف الالتقاط مؤقتاً",
        "tray_resume": "استئناف الالتقاط",
        "tray_folder": "فتح مجلد البيانات",
        "tray_quit": "إنهاء",
        "hotkey_hint": "اختصار الفتح: {key}",
        "image_info": "صورة {w}×{h} · {size}",
        "copies": "نُسخ {n} مرة",
        "now": "الآن",
        "minutes": "منذ {n} دقيقة",
        "hours": "منذ {n} ساعة",
        "days": "منذ {n} يوم",
    },
    "en": {
        "app_title": "ClipVault - permanent clipboard",
        "search": "Search everything you copied...",
        "filter_all": "All",
        "filter_text": "Text",
        "filter_image": "Images",
        "filter_pinned": "Pinned",
        "col_kind": "Type",
        "col_preview": "Content",
        "col_source": "Source",
        "col_when": "When",
        "kind_text": "text",
        "kind_image": "image",
        "btn_copy": "Copy",
        "btn_pin": "Pin",
        "btn_unpin": "Unpin",
        "btn_delete": "Delete",
        "btn_clear": "Clear history",
        "btn_hide": "Hide",
        "preview_title": "Preview",
        "preview_empty": "Select an entry to preview it",
        "no_results": "No matches",
        "confirm_clear_title": "Clear history",
        "confirm_clear": "Every unpinned entry will be deleted permanently. Continue?",
        "copied": "Copied to clipboard",
        "deleted": "Deleted",
        "cleared": "Deleted {n} entries",
        "status": "{total} entries · {texts} text · {images} images · {size}",
        "paused": "Capture paused",
        "running": "Capture running",
        "tray_show": "Show window",
        "tray_pause": "Pause capture",
        "tray_resume": "Resume capture",
        "tray_folder": "Open data folder",
        "tray_quit": "Quit",
        "hotkey_hint": "Open with {key}",
        "image_info": "Image {w}x{h} · {size}",
        "copies": "copied {n} times",
        "now": "just now",
        "minutes": "{n} min ago",
        "hours": "{n} h ago",
        "days": "{n} d ago",
    },
}


def translator(language: str):
    table = STRINGS.get(language, STRINGS["en"])
    fallback = STRINGS["en"]

    def translate(key: str, **kwargs) -> str:
        text = table.get(key, fallback.get(key, key))
        return text.format(**kwargs) if kwargs else text

    return translate


def relative_time(timestamp: float, now: float, translate) -> str:
    seconds = max(0, int(now - timestamp))
    if seconds < 60:
        return translate("now")
    if seconds < 3600:
        return translate("minutes", n=seconds // 60)
    if seconds < 86400:
        return translate("hours", n=seconds // 3600)
    return translate("days", n=seconds // 86400)
