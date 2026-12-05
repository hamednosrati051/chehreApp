"""Prompt blocklist matching — فیلتر کلمات غیرمجاز پرامپت سفارشی.

طراحی از نورا (app.services.prompt_filter) گرفته شده، ولی جدول و
تنظیمات خودِ چهره‌ساز است؛ هیچ اشتراکی با نورا نیست.

- متن فارسی اول نرمال می‌شود (حروف عربی → فارسی، ZWNJ/تطویل/
  اعراب حذف، فاصله‌ها یکی) تا دست‌کاری‌های ساده (فاصله‌ی اضافه،
  ZWNJ، حروف عربی) فیلتر را دور نزنند.
- عبارت‌های ASCII به‌صورت زیررشته‌ای و بدون حساسیت به بزرگی/کوچکی
  می‌خورند (``sex`` روی ``sexy``/``sexual`` هم می‌خورد).
- عبارت‌های غیر ASCII (فارسی و...) فقط روی مرز کلمه می‌خورند تا
  کلمه‌های بی‌گناهِ فارسی که زیررشته‌ی ممنوع دارند پرچم نخورند
  (مثلاً «کسی» نباید به‌خاطر «کس» بخورد).
- کلید خاموش‌کنِ سراسری prompt_filter_enabled در app_settings است؛
  نبودن ردیف یعنی روشن (رفتار پیش‌فرض).
"""
from __future__ import annotations

import re
import unicodedata

# Arabic -> Persian character map.
_FA_MAP = str.maketrans({
    "ك": "ک",  # Arabic kaf
    "ي": "ی",  # Arabic yeh
    "ى": "ی",  # Alef maksura
    "ة": "ه",  # Teh marbuta
    "ؤ": "و",
    "إ": "ا",
    "أ": "ا",
    "آ": "ا",
})

# ZWNJ (U+200C), tatweel (U+0640), Arabic diacritics (U+064B-U+0652, U+0670).
_STRIP_RE = re.compile("[\u200c\u0640\u064b-\u0652\u0670]", re.UNICODE)
_WS_RE = re.compile(r"\s+", re.UNICODE)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = text.translate(_FA_MAP)
    text = _STRIP_RE.sub("", text)
    text = _WS_RE.sub(" ", text).strip()
    return text.casefold()


def _phrase_pattern(phrase: str) -> "re.Pattern[str]":
    norm = normalize_text(phrase)
    escaped = re.escape(norm)
    if norm.isascii():
        return re.compile(escaped)
    # Word-boundary match for non-ASCII (Persian etc.).
    return re.compile(r"(?<!\w)" + escaped + r"(?!\w)")


def prompt_filter_enabled(session) -> bool:
    """کلید خاموش‌کن سراسری؛ نبودن ردیف یعنی روشن."""
    from app.models import AppSetting

    row = session.query(AppSetting).get("prompt_filter_enabled")
    if row is None:
        return True
    return str(row.value).strip().lower() not in ("0", "false", "no", "off")


def find_blocked_phrase(session, prompt: str) -> str | None:
    """Return the first active blocklisted phrase found in prompt, else None.

    Returns None immediately when the global kill switch is off.
    """
    from app.models import AppPromptBlocklist

    if not prompt_filter_enabled(session):
        return None
    if not prompt or not prompt.strip():
        return None

    phrases = (
        session.query(AppPromptBlocklist)
        .filter_by(is_active=True)
        .order_by(AppPromptBlocklist.created_at)
        .all()
    )
    if not phrases:
        return None
    text = normalize_text(prompt)
    for row in phrases:
        if not row.phrase or not row.phrase.strip():
            continue
        if _phrase_pattern(row.phrase).search(text):
            return row.phrase
    return None
