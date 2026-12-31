"""صف تولید (Celery). تسک‌ها Flask context را داخل خودشان می‌سازند
تا routes بدون چرخه‌ی import بتوانند با send_task صف بگذارند."""

import datetime
import logging
import os
import tempfile
import time

import requests
from celery import Celery
from kombu import Queue

from .config import Config

celery_app = Celery(
    "new_app",
    broker=Config.CELERY_BROKER_URL,
    backend=Config.CELERY_RESULT_BACKEND,
)


# صف‌های جدا برای پولی و رایگان (رفع ۲۰۲۶-۱۱-۳۰ — شلوغی):
# نسل پولی (سکه) به صف paid با ۴ اسلات، نسل هدیه/رایگان به صف free
# با ۲ اسلات می‌رود؛ کاربر پولی دیگر پشت رایگان‌ها معطل نمی‌شود.
# مجموع ۶ اسلات مثل قبل است. تور ایمنی: اگر جایی صف داده نشد،
# task_routes تسک را به paid می‌فرستد تا هرگز در صف پیش‌فرض نماند.
PAID_QUEUE = "paid"
FREE_QUEUE = "free"
FREE_SOURCES = ("gift", "free")


def queue_for_source(source):
    """صف نسل از روی منبع رزرو: هدیه/رایگان → free، بقیه (سکه) → paid."""
    return FREE_QUEUE if source in FREE_SOURCES else PAID_QUEUE


# گزاره‌ی تناسب سر و بدن (دستور حامد ۲۰۲۶-۱۲-۳۱): بعضی عکس‌های پولی
# سرشان از بدن بزرگ‌تر و بد تولید می‌شد؛ گزاره‌ی تناسب بیشتر دنیاها
# انتهای پرامپت بود و مدل نادیده‌اش می‌گرفت. حالا یک گزاره‌ی قوی
# تناسب + قاب بازتر در ابتدای پرامپت همه‌ی دنیاهای واقع‌گرایانه و
# عکس سفارشی می‌نشیند. دنیاهای استایل‌دار که سر بزرگ/سبک خاص در
# آن‌ها عمدی است مستثنا هستند تا خراب نشوند: دسته‌های انیمه (۱۳) و
# انیمیشن (۲۰) و دنیاهای مشخص زیر (انیمه، فیگور، عروسک سه‌بعدی،
# انیمه کلاسیک، خمیری، زندگی مجازی، کاریکاتور، عروسکی، سیمپسون‌ها،
# کارتون دیزنی، ربات عروسکی، عروسک پولیشی، لگو، پوستر کارتونی،
# ترمیم عکس قدیمی، مینیاتور موزاییکی). در عکس سفارشی اگر خود کاربر
# سبک استایل‌دار خواسته باشد (کاریکاتور/انیمه/عروسک...) گزاره
# اضافه نمی‌شود تا با درخواستش نجنگد؛ سنجش فقط روی متن خود کاربر
# است، نه گزاره‌های الحاقی سیستم.
PROPORTION_GUARD_PREFIX = (
    "CRITICAL proportion and framing rule — apply this first, before "
    "the scene below: every person must have natural, realistic "
    "head-to-body proportions for their age. Never enlarge the head "
    "or face; no oversized head, no giant head on a small body, no "
    "caricature proportions. The shoulders must be clearly wider "
    "than the head, with a natural neck and torso. Use the input "
    "photo only for face and identity, never for head size, body "
    "proportions or selfie perspective. Whenever the scene shows "
    "the body, frame wider and step the camera back so the head "
    "sits naturally on the body with comfortable headroom and "
    "clearly visible shoulders and torso. Only if the scene below "
    "is an intentional tight close-up of the face alone, keep that "
    "close-up framing while keeping natural facial proportions. "
    "Scene: "
)
_PROPORTION_STYLIZED_CATEGORY_IDS = {13, 20}
_PROPORTION_STYLIZED_WORLD_IDS = {
    2, 9, 10, 11, 12, 35, 51, 66, 76, 77, 102, 173, 185, 217, 508, 522,
}
_PROPORTION_CUSTOM_STYLIZED_HINTS = (
    "caricature", "کاریکاتور", "big head", "oversized head", "سر بزرگ",
    "chibi", "anime", "انیمه", "cartoon", "کارتون", "doll", "عروسک",
    "lego", "لگو", "claymation", "خمیری",
)


# گزاره‌ی پارامترهای ورودی (دستور حامد ۲۰۲۷-۰۱-۰۱): بررسی همه‌ی
# ۶۵۱ دنیای فعال نشان داد تعداد نفرات/منع نفر اضافه در ۲۲۴ دنیا کامل
# نیست و در دنیاهای اخیر هم صریحِ تک‌نفره نیست؛ نمونه‌ی پل چوبی
# پاییزی (۵۹۸): ورودی یک نفر بود ولی لباس زن+مرد+کودک در پرامپت،
# مدل را به سه نفر کشاند. در عکس سفارشی هم تعداد/منع نفر اضافه،
# جنسیت، حجاب و عینک خودکار نبود. راه‌حل بدون ویرایش دستی ۶۵۱
# پرامپت دیتابیس: یک گزاره‌ی قوی یکسان در اول و آخر پرامپت همه‌ی
# تولیدهای دارای عکس ورودی (دنیاها + سفارشی)، برگشت‌پذیر و بی‌اثر
# روی نسخه‌های قبلی اپ. استثناها صریح‌اند تا دنیاهای طراحی‌شده خراب
# نشوند: همراه/شخصیت/جمعیت پس‌زمینه/تکثیر خود شخصِ صریح در صحنه،
# درخواست صریح خود کاربر در سفارشی، حجاب مذهبیِ صریح صحنه، و
# ترمیم عکس (لباس/ترکیب‌بندی اصلی). لباس‌های زن/مرد/کودک «گزینه‌ی
# شرطی» اعلام می‌شوند، نه نشانه‌ی وجود آن آدم‌ها.
PARAMETER_GUARD_PREFIX = (
    "CRITICAL PEOPLE AND IDENTITY PARAMETERS — apply these first, "
    "before everything below. Count the distinct people across all "
    "input photos. The output must contain exactly those same "
    "people, each exactly once: nobody removed, duplicated, merged "
    "or replaced. If the input photos contain exactly ONE person in "
    "total, the output must show exactly that one person alone — do "
    "not add a partner, spouse, parent, child, family member, "
    "friend, guest, companion or background person. Clothing and "
    "outfit descriptions for a woman, a man, a girl, a boy or a "
    "child are CONDITIONAL ALTERNATIVES for whoever is actually "
    "present in the input; they never mean that such a person "
    "exists or must be added. Dress only the actual input people, "
    "appropriately for each person's own age and gender (unless the "
    "scene is a restoration or explicitly keeps the original "
    "clothing and composition). Preserve each person's exact "
    "facial identity separately from their own input photo: same "
    "face shape, eyes, nose, lips, jawline, skin tone, age and "
    "gender; do not mix, swap, blend or merge faces, and do not "
    "change, beautify, reshape or replace any face. Preserve hijab "
    "and head covering exactly as in the input: if a person wears "
    "it, keep it; if a person does not wear it, do not add it — "
    "unless the scene explicitly requires religious head covering "
    "or the user explicitly requests a change. Keep every face "
    "clearly visible, with no sunglasses, unless sunglasses are in "
    "the input photo or explicitly designed in the scene or "
    "explicitly requested by the user. Use the input photos only "
    "for face and identity, never for pose, clothing, background "
    "or head size. The ONLY exception to the exact people count is "
    "a companion, character, anonymous background crowd, or "
    "duplicated version of the same person that is EXPLICITLY "
    "designed in the scene prompt, or additional people the user "
    "EXPLICITLY requests in a custom prompt: include only that "
    "designed or requested extra, no other extra foreground "
    "person, and still include every input person exactly once. "
    "Designed animals and objects are not people and are "
    "unaffected. "
)
PARAMETER_GUARD_SUFFIX = (
    " FINAL CHECK before generating: recount the people. The "
    "output people must be exactly the distinct people from the "
    "input photos, each once — if the input had one person, the "
    "output has exactly one person and nobody else, whatever "
    "clothing alternatives the scene mentions. Remove any added "
    "partner, family member, friend, guest or background person "
    "that is not explicitly designed in the scene or explicitly "
    "requested by the user, and keep every input face, age, "
    "gender and hijab state unchanged."
)


def apply_parameter_guard(prompt):
    """گزاره‌ی پارامترها را اول و آخر پرامپت می‌نشاند (فقط تولید
    دارای عکس ورودی صدا زده می‌شود؛ سفارشیِ بدون عکس دست نمی‌خورد)."""
    if not prompt:
        return prompt
    if prompt.startswith(PARAMETER_GUARD_PREFIX):
        return prompt
    return PARAMETER_GUARD_PREFIX + prompt + PARAMETER_GUARD_SUFFIX


def apply_proportion_guard(prompt, world=None, custom_text=None):
    """گزاره‌ی تناسب را ابتدای پرامپت می‌نشاند؛ دنیای استایل‌دار و
    درخواست استایل‌دارِ خود کاربر در عکس سفارشی دست‌نخورده می‌مانند."""
    if not prompt:
        return prompt
    if world is not None and (
        getattr(world, "category_id", None)
        in _PROPORTION_STYLIZED_CATEGORY_IDS
        or getattr(world, "id", None) in _PROPORTION_STYLIZED_WORLD_IDS
    ):
        return prompt
    if custom_text and any(
        hint in custom_text.lower()
        for hint in _PROPORTION_CUSTOM_STYLIZED_HINTS
    ):
        return prompt
    if prompt.startswith(PROPORTION_GUARD_PREFIX):
        return prompt
    return PROPORTION_GUARD_PREFIX + prompt


celery_app.conf.task_queues = (
    Queue(PAID_QUEUE),
    Queue(FREE_QUEUE),
)
celery_app.conf.task_routes = {
    "app.worker.process_image_job": {"queue": PAID_QUEUE},
    "app.worker.process_voice_job": {"queue": PAID_QUEUE},
    # ارسال پوش همگانی روی صف free می‌رود تا نسل‌های پولی معطل نمانند
    # (رفع ۲۰۲۶-۱۲-۰۲)؛ روت هم همین صف را صریح می‌دهد.
    "app.worker.send_push_broadcast": {"queue": FREE_QUEUE},
}


# تلاش مجدد دانلود نتیجه‌ی provider (رفع ۲۰۲۶-۱۱-۲۷ — تایم‌اوت خواندن OVH؛
# مهلت هر تلاش ۲۰۲۶-۱۱-۲۸ از ۲۰ به ۳۰ ثانیه رفت):
# GapGPT نتیجه را روی باکت OVH خودش می‌گذارد و _download_to_temp آن را
# می‌گیرد؛ اتصال گاهی ساکت می‌ماند و کل تولید می‌مرد (۵ بار در ۲۰۲۶-۱۱-۲۶،
# همه مدل ۶). حالا حداکثر ۳ تلاش با فاصله‌ی ۲ و ۵ ثانیه؛ هر تلاش ۳۰ ثانیه
# مهلت دارد (دانلود سالم چند ثانیه است؛ بدترین حالت دانلود ۳۰+۲+۳۰+۵+۳۰ =
# ۹۷ ثانیه، زیر سقف ۲۵۰ ثانیه‌ای سویپر).
DOWNLOAD_ATTEMPTS = 3
DOWNLOAD_BACKOFFS = (2, 5)
DOWNLOAD_TIMEOUT = 30

def _to_jpeg(data):
    """خروجی مدل را JPEG کیفیت ۹۰ می‌کند تا حجم دیسک کم بماند
    (۲۰۲۶-۱۲-۱۸). اگر تبدیل نشد، همان داده‌ی اصلی برمی‌گردد تا
    تولید کاربر هیچ‌وقت به خاطر فشرده‌سازی خراب نشود."""
    try:
        import io

        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=90)
            return buf.getvalue(), ".jpg"
    except Exception:  # noqa: BLE001
        return data, None


# مهلت‌های تولید رایگان (دستور حامد ۲۰۲۶-۱۲-۲۷): مدل اول ۶۰ ثانیه،
# فالبک‌ها داخل سقف کل ۱۲۰ ثانیه از شروع اجرا؛ اگر تا ۱۲۰ ثانیه
# جواب نیامد ورکر درخواست رایگان را تمام می‌کند. مدل‌های Cloudflare
# از مسیر اروپا چند ثانیه‌ای جواب می‌دهند، پس سقف کوتاه‌تر یعنی
# کاربر رایگان کمتر معطل می‌شود و اسلات ورکر زودتر آزاد می‌شود.
# مهلت پولی دست نخورده: مدل اول ۱۵۰ و سقف سویپر ۲۵۰ ثانیه.
GIFT_FIRST_MODEL_TIMEOUT = 60
GIFT_FALLBACK_MAX_TIMEOUT = 60
GIFT_CHAIN_BUDGET = 120
PAID_FIRST_MODEL_TIMEOUT = 150
# نسخه‌ی ۲۵: تولید چندعکسی (دنیاها و «عکس سفارشی»، تا ۴ عکس) دیرتر جواب می‌دهد
# (تست مدل اصلی با ۴ عکس ۱۵۵ ثانیه شد)؛ مهلت مدل اصلی متناسب با
# تعداد عکس بیشتر می‌شود ولی زیر سقف ۲۵۰ ثانیه‌ای سویپر می‌ماند تا
# فالبک هم فرصت داشته باشد: ۲ عکس ۱۶۵، ۳ عکس ۱۸۰، ۴ عکس ۱۹۵.
# تک‌عکس همان ۱۵۰ می‌ماند.
PAID_MULTI_PHOTO_EXTRA_TIMEOUT = 15
PAID_MULTI_PHOTO_MAX_TIMEOUT = 195


def _paid_first_model_timeout(input_count):
    if input_count <= 1:
        return PAID_FIRST_MODEL_TIMEOUT
    return min(
        PAID_MULTI_PHOTO_MAX_TIMEOUT,
        PAID_FIRST_MODEL_TIMEOUT
        + PAID_MULTI_PHOTO_EXTRA_TIMEOUT * (input_count - 1),
    )


def _generation_input_urls(gen):
    """همه‌ی عکس‌های ورودی نسل؛ ردیف قدیمی فقط input_url دارد."""
    urls = getattr(gen, "input_urls_json", None)
    if isinstance(urls, list) and urls:
        return [u for u in urls if isinstance(u, str) and u]
    return [gen.input_url] if gen.input_url else []


def _download_to_temp(url):
    last_exc = None
    for attempt in range(DOWNLOAD_ATTEMPTS):
        try:
            resp = requests.get(url, timeout=DOWNLOAD_TIMEOUT)
            resp.raise_for_status()
            break
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < DOWNLOAD_ATTEMPTS - 1:
                time.sleep(DOWNLOAD_BACKOFFS[attempt])
    else:
        raise last_exc
    # پسوند واقعی فایل را نگه دار (قبلاً .bin بود و AvalAI نام/فرمت
    # فایل را نمی‌دید)؛ پیش‌فرض jpg است چون سلفی‌های اپ jpg هستند.
    from urllib.parse import urlparse

    ext = os.path.splitext(urlparse(url).path)[1] or ".jpg"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    tmp.write(resp.content)
    tmp.close()
    return tmp.name


# نرخ‌های توکنی تأییدشده‌ی AvalAI برای Sunburst/Flare (دلار به‌ازای ۱M توکن).
# فقط برای محاسبه‌ی هزینه از usage گزارش‌شده؛ قیمت‌گذاری کاربر با سکه است.
_AVALAI_RATES = {"text_input": 5.0, "image_input": 8.0, "image_output": 30.0}


def _cost_usd_from_usage(usage):
    """هزینه‌ی دلاری از usage؛ None یعنی provider چیزی گزارش نکرد."""
    if not isinstance(usage, dict):
        return None
    try:
        details_in = usage.get("input_tokens_details") or {}
        details_out = usage.get("output_tokens_details") or {}
        text_in = details_in.get("text_tokens")
        image_in = details_in.get("image_tokens")
        if text_in is None and image_in is None:
            # بدون تفکیک: همه‌ی ورودی را متن حساب کن (محافظه‌کارانه نیست،
            # ولی فقط وقتی جزئیات نیست).
            text_in = usage.get("input_tokens", 0)
            image_in = 0
        out = usage.get("output_tokens", 0)
        cost = (
            (text_in or 0) * _AVALAI_RATES["text_input"]
            + (image_in or 0) * _AVALAI_RATES["image_input"]
            + (out or 0) * _AVALAI_RATES["image_output"]
        ) / 1_000_000
        return round(cost, 6)
    except (TypeError, ValueError):
        return None


_GIFT_MODEL_SETTING_KEYS = (
    "gift_image_model_id",
    "gift_image_model_id_2",
    "gift_image_model_id_3",
    "gift_image_model_id_4",
    "gift_image_model_id_5",
)


def _gift_models_chain(gen):
    """زنجیره‌ی مدل‌های هدیه برای نسل‌های هدیه، به ترتیب اسلات ۱ تا ۵:
    فقط وقتی نسل هدیه است (در دفتر سکه سطر spend ندارد)؛ هر اسلات
    خالی/نامعتبر/غیرفعال/غیر edit_image رد می‌شود و تکراری‌ها فقط
    یک‌بار می‌آیند. نسل‌های پولی [] برمی‌گردانند (fallback خودشان
    را دارند — _secondary_paid_model)."""
    from .models import AppCoinLedger, AppModel, AppSetting

    if gen.kind != "image":
        return []
    spent = (
        AppCoinLedger.query.filter_by(
            user_id=gen.user_id,
            ref_type="generation",
            ref_id=gen.id,
            reason="spend",
        ).first()
    )
    if spent is not None:
        return []
    chain = []
    seen = set()
    for key in _GIFT_MODEL_SETTING_KEYS:
        row = AppSetting.query.get(key)
        if row is None:
            continue
        try:
            mid = int(str(row.value).strip())
        except (TypeError, ValueError):
            continue
        if mid in seen:
            continue
        m = AppModel.query.get(mid)
        if not m or m.kind != "image" or m.capability != "edit_image" or not m.is_active:
            continue
        seen.add(mid)
        chain.append(m)
    return chain


def _secondary_paid_model(gen):
    """مدل پولی دوم (fallback) برای نسل‌های پولی (v19، item 7 — آینه‌ی
    زنجیره‌ی مدل‌های هدیه): فقط وقتی نسل پولی است (در دفتر سکه سطر
    spend دارد) و تنظیم main_image_model_id_2 به یک مدل ویرایش تصویر
    فعالِ متفاوت از مدل فعلی اشاره می‌کند. نسل‌های هدیه اینجا
    نمی‌آیند (fallback خودشان را دارند) و نسل پولی هرگز به مدل
    رایگان نمی‌رود."""
    from .models import AppCoinLedger, AppModel, AppSetting

    if gen.kind != "image":
        return None
    spent = (
        AppCoinLedger.query.filter_by(
            user_id=gen.user_id,
            ref_type="generation",
            ref_id=gen.id,
            reason="spend",
        ).first()
    )
    if spent is None:
        return None
    row = AppSetting.query.get("main_image_model_id_2")
    if row is None:
        return None
    try:
        mid = int(str(row.value).strip())
    except (TypeError, ValueError):
        return None
    if mid == gen.model_id:
        return None
    m = AppModel.query.get(mid)
    if not m or m.kind != "image" or m.capability != "edit_image" or not m.is_active:
        return None
    return m


def _swept_by_cleaner(gen):
    """وضعیتِ تازه‌ی ردیف را با یک اتصالِ تازه از دیتابیس بخوان — نه از
    سشنِ ورکر. سشنِ ورکر از اولِ کار (خواندن world/model پیش از تماس با
    پرووایدر) باز است و زیر REPEATABLE READ اسنپ‌شاتش مال اولِ کار است؛
    کامیتِ سویپر (fail + برگشت سکه) را نمی‌بیند (نسل ۴۲۶۸). اتصالِ تازه
    تراکنشِ تازه می‌سازد و وضعیتِ کامیت‌شده‌ی واقعی را می‌خواند. True
    یعنی کرونِ تولیدهای کهنه این نسل را قبلاً ناموفق زده و رزرو را
    برگردانده است — نتیجه‌ی ورکر باید دور انداخته شود، نه تحویل داده
    شود. (پنجره‌ی باقی‌مانده: سویپر می‌تواند دقیقاً بین این چک و کامیتِ
    نهایی عمل کند؛ آن پنجره چند میلی‌ثانیه است، نه چند دقیقه.)"""
    from sqlalchemy import text

    from .extensions import db

    with db.engine.connect() as conn:
        row = conn.execute(
            text("SELECT status FROM app_generations WHERE id = :id"),
            {"id": gen.id},
        ).first()
    return bool(row) and row[0] == "failed"


def _finalize_delivery(gen):
    """تحویل نتیجه‌ی ورکر. True یعنی عکس تحویل داده شد؛ False یعنی تحویل
    داده نشد (یا کرون قبلاً نسل را کهنه کرده بود، یا کسر موقع تحویل
    ناموفق بود) و نسل ناموفق می‌ماند تا کاربر دوباره بزند."""
    from .extensions import db
    from .services import coins as coins_svc

    if _swept_by_cleaner(gen):
        from .services.cleanup import STALE_GENERATION_ERROR

        gen.status = "failed"
        gen.output_url = None
        gen.error_message = STALE_GENERATION_ERROR
        return False
    gen.status = "done"
    if not gen.charged:
        # Jobهای ثبت‌شده قبل از تغییر رزرو: شارژ موقع تحویل مثل قبل.
        from .models import AppUser

        user = AppUser.query.get(gen.user_id)
        gen.charged = coins_svc.spend_for_generation(user, gen)
        if not gen.charged:
            # کسر موقع تحویل ناموفق (موجودی کم، اعتبار هدیه نیست): عکس را
            # مجانی تحویل نده؛ ناموفق بماند تا کاربر دوباره بزند.
            gen.status = "failed"
            gen.error_message = "insufficient balance at delivery"
            gen.output_url = None
            return False
    return True


@celery_app.task(name="app.worker.process_image_job")
def process_image_job(generation_id):
    from app import create_app

    app = create_app()
    with app.app_context():
        from .extensions import db
        from .models import AppGeneration, AppModel, AppUser, AppWorld
        from .services import coins as coins_svc
        from .services import image as image_svc

        gen = AppGeneration.query.get(generation_id)
        if not gen:
            return
        gen.status = "processing"
        # ساعت شروع واقعی اجرا — سویپر سقف را از اینجا می‌سنجد،
        # نه از created_at (رفع ۲۰۲۶-۱۱-۳۰: انتظار در صف بودجه را می‌خورد).
        # بودجه‌ی ۱۲۰ ثانیه‌ای زنجیره‌ی رایگان هم از همین لحظه است.
        job_started = time.monotonic()
        gen.started_at = datetime.datetime.utcnow()
        db.session.commit()
        try:
            world = AppWorld.query.get(gen.world_id) if gen.world_id else None
            model = AppModel.query.get(gen.model_id)
            # پرامپت: سفارشی (user_prompt) یا مخفی دنیا. سفارشی یک
            # جمله‌ی شرطی تناسب می‌گیرد (۲۰۲۶-۱۲-۱۷، گزارش کاربر ۲۷۹۲:
            # سر بزرگ‌تر از بدن)؛ اگر آدمی در صحنه نباشد اثری ندارد.
            # با عکس ورودی، گزاره‌ی حفظ دقیق چهره هم خودکار اضافه
            # می‌شود (۲۰۲۶-۱۲-۳۰، دستور حامد) تا چهره تغییر نکند.
            prompt = gen.user_prompt or (world.hidden_prompt if world else None)
            input_urls = _generation_input_urls(gen)
            if world and len(input_urls) > 1:
                # دنیای چندعکسی: پرامپت مخفی دنیاها برای یک عکس نوشته
                # شده‌اند؛ این دستور پایانی آن را برای همه‌ی آدم‌های
                # عکس‌های ورودی تفسیر می‌کند، بدون تغییر پرامپت دنیا.
                # شخصیت/همراهِ صریحِ طراحی‌شده در صحنه (مثل شخصیت
                # تاریخی) می‌ماند؛ آدم اضافه‌ی دیگری ساخته نمی‌شود.
                prompt = prompt + (
                    f" IMPORTANT MULTI-PHOTO INPUT: There are"
                    f" {len(input_urls)} input photos. Include every"
                    " distinct person from all input photos in the"
                    " final image exactly once, together in the same"
                    " scene. Wherever the scene prompt says 'the"
                    " person', 'the subject' or uses singular wording,"
                    " interpret it as all people from the input"
                    " photos. Preserve each person's exact facial"
                    " identity separately from their own input photo:"
                    " same face shape, eyes, nose, lips, jawline, skin"
                    " tone, age and gender for every person; preserve"
                    " hijab exactly as worn by each person in their"
                    " own input photo. Adapt clothing and pose to the"
                    " scene separately and appropriately for each"
                    " person's age and gender. Do not mix, swap, blend"
                    " or merge faces or identities between people, do"
                    " not duplicate anyone, and do not change, beautify,"
                    " reshape or replace any face. Do not add any other"
                    " person beyond the people in the input photos and"
                    " any companion or character explicitly designed in"
                    " the scene prompt. Use wider framing so everyone"
                    " fits naturally, with realistic head-to-body"
                    " proportions for every person: heads proportionate"
                    " to bodies, shoulders wider than heads, never"
                    " oversized heads or faces, no caricature."
                )
            if gen.user_prompt:
                prompt = prompt + (
                    " If people appear in the image, keep natural human"
                    " proportions: head size proportionate to the body,"
                    " shoulders wider than the head, never enlarge the"
                    " head or face, no caricature, no oversized head."
                )
                input_urls = _generation_input_urls(gen)
                if len(input_urls) > 1:
                    # چندعکسی: چهره‌ی هر شخص جدا از عکس خودش حفظ شود
                    # تا چهره‌ها با هم قاطی/جابه‌جا/ترکیب نشوند.
                    prompt = prompt + (
                        f" There are {len(input_urls)} input photos."
                        " Preserve each person's exact facial identity"
                        " separately from their own input photo: same"
                        " face shape, eyes, nose, lips, jawline, skin"
                        " tone and age for every person. Do not mix,"
                        " swap, blend or merge faces between people,"
                        " and do not change, beautify, reshape or"
                        " replace any face."
                    )
                elif input_urls:
                    prompt = prompt + (
                        " Preserve each person's exact facial identity"
                        " from the input photo: same face shape, eyes,"
                        " nose, lips, jawline, skin tone and age. Do not"
                        " change, beautify, reshape or replace the face."
                    )
            # گزاره‌ی قوی تناسب سر و بدن + قاب بازتر در ابتدای پرامپت
            # (۲۰۲۶-۱۲-۳۱)؛ دنیاهای استایل‌دار مستثنا هستند.
            prompt = apply_proportion_guard(
                prompt, world=world, custom_text=gen.user_prompt
            )
            # گزاره‌ی پارامترهای ورودی اول و آخر پرامپت (۲۰۲۷-۰۱-۰۱):
            # تعداد دقیق نفرات، منع نفر اضافه، لباس شرطی، چهره/سن/
            # جنسیت/حجاب/عینک — برای همه‌ی دنیاها و عکس سفارشیِ
            # دارای عکس؛ سفارشیِ بدون عکس ورودی ندارد و دست نمی‌خورد.
            if prompt and input_urls:
                prompt = apply_parameter_guard(prompt)
            if not prompt:
                raise RuntimeError("no prompt for generation")
            # زنجیره‌ی هدیه یک‌بار حساب می‌شود: هم برای مهلت تلاش اول
            # (فقط نسل هدیه) هم برای fallback در except پایین.
            gift_chain = _gift_models_chain(gen)
            locals_ = []
            try:
                if input_urls:
                    for _u in input_urls:
                        locals_.append(_download_to_temp(_u))
                    # تک‌عکس دقیقاً مثل قبل یک مسیر می‌گیرد؛ چندعکسی
                    # فهرست همه‌ی مسیرها را به مدل می‌دهد.
                    local_arg = locals_[0] if len(locals_) == 1 else locals_

                    def run(m, timeout=None):
                        return image_svc.edit_image(
                            m,
                            local_arg,
                            prompt,
                            timeout=timeout,
                            free_generation=bool(gift_chain),
                        )

                else:
                    # بدون عکس = تولید متنی (فقط نسل سفارشی؛ دنیاها
                    # همیشه دست‌کم یک عکس ورودی دارند).
                    def run(m, timeout=None):
                        if timeout is None:
                            return image_svc.generate_image(m, prompt)
                        return image_svc.generate_image(
                            m, prompt, timeout=timeout
                        )

                try:
                    # تلاش اول نسل رایگان مهلت ۶۰ ثانیه‌ای دارد (و هرگز
                    # از بودجه‌ی باقی‌مانده‌ی سقف کل ۱۲۰ بیشتر نمی‌شود)؛
                    # فالبک‌ها بودجه‌ی باقی‌مانده را قسمت می‌کنند.
                    if gift_chain:
                        remaining = GIFT_CHAIN_BUDGET - (
                            time.monotonic() - job_started
                        )
                        if remaining <= 0:
                            raise TimeoutError(
                                "free generation timed out (120s budget)"
                            )
                        out = run(
                            model,
                            max(
                                1,
                                min(GIFT_FIRST_MODEL_TIMEOUT, int(remaining)),
                            ),
                        )
                    else:
                        out = run(
                            model, _paid_first_model_timeout(len(input_urls))
                        )
                except Exception as first_exc:
                    print(f"gen {gen.id} model {gen.model_id} failed: {first_exc}", flush=True)
                    # هدیه: زنجیره‌ی مدل‌های هدیه (اسلات ۱ تا ۵) را به
                    # ترتیب امتحان کن — مدلی که همین‌الان خطا داد رد
                    # می‌شود؛ پولی: مدل پولی دوم (v19)؛ اگر هیچ‌کدام
                    # نشد، نسل ناموفق می‌شود (مثل قبل) و رزرو برمی‌گردد.
                    candidates = [
                        c for c in gift_chain if c.id != gen.model_id
                    ]
                    if not candidates:
                        paid = _secondary_paid_model(gen)
                        if paid is not None:
                            candidates = [paid]
                    if not candidates:
                        raise
                    out = None
                    last_exc = None
                    for idx, cand in enumerate(candidates):
                        gen.model_id = cand.id
                        try:
                            if gift_chain:
                                remaining = GIFT_CHAIN_BUDGET - (
                                    time.monotonic() - job_started
                                )
                                if remaining <= 0:
                                    raise TimeoutError(
                                        "free generation timed out "
                                        "(120s budget)"
                                    )
                                left = len(candidates) - idx
                                cand_timeout = max(
                                    1,
                                    min(
                                        GIFT_FALLBACK_MAX_TIMEOUT,
                                        int(remaining // left),
                                    ),
                                )
                                out = run(cand, cand_timeout)
                            elif len(input_urls) > 1:
                                # فالبک چندعکسی هم باید پیش از سقف
                                # ۲۵۰ ثانیه‌ای سویپر تمام شود؛ بودجه‌ی
                                # باقی‌مانده از شروع اجرا داده می‌شود.
                                remaining = 235 - (
                                    time.monotonic() - job_started
                                )
                                out = run(
                                    cand, max(15, min(120, int(remaining)))
                                )
                            else:
                                out = run(cand)
                            break
                        except Exception as e:  # noqa: BLE001
                            last_exc = e
                            print(
                                f"gen {gen.id} model {cand.id} failed: {e}",
                                flush=True,
                            )
                    if out is None:
                        raise last_exc
            finally:
                for _local in locals_:
                    try:
                        os.unlink(_local)
                    except OSError:
                        pass
            # کرونِ تولیدهای کهنه ممکن است وسط تماسِ کند با پرووایدر این
            # نسل را ناموفق زده و رزرو را برگردانده باشد؛ در آن صورت نتیجه
            # را دور بنداز — کاربر پولش را پس گرفته و نباید عکس ببیند.
            # (ردیف در دیتابیس از قبل failed است؛ بدون commit برمی‌گردیم.)
            if _swept_by_cleaner(gen):
                return
            from .services import storage as storage_svc

            if out.get("url"):
                # قانون: عکس ذخیره شود، نه URL — خروجی URLدار را دانلود
                # و محلی ذخیره کن؛ اگر دانلود نشد، نسل ناموفق می‌شود
                # (بدون شارژ) و لینک خارجی هرگز ذخیره نمی‌شود.
                tmp_out = _download_to_temp(out["url"])
                try:
                    with open(tmp_out, "rb") as f:
                        data = f.read()
                    data, jpg_ext = _to_jpeg(data)
                    ext = jpg_ext or os.path.splitext(tmp_out)[1] or ".png"
                    gen.output_url = storage_svc.upload_bytes(
                        data, f"result{ext}"
                    )
                finally:
                    os.unlink(tmp_out)
            elif out.get("b64_json"):
                import base64

                data, jpg_ext = _to_jpeg(base64.b64decode(out["b64_json"]))
                gen.output_url = storage_svc.upload_bytes(
                    data, f"result{jpg_ext or '.png'}"
                )
            else:
                raise RuntimeError("unexpected image result")
            # لاگ هزینه‌ی واقعی (فقط با usage گزارش‌شده؛ وگرنه خالی می‌ماند).
            if out.get("usage"):
                gen.usage_json = out["usage"]
                gen.cost_usd = _cost_usd_from_usage(out["usage"])
            _finalize_delivery(gen)
        except Exception as exc:  # noqa: BLE001 — خطا در ردیف ذخیره می‌شود
            gen.status = "failed"
            gen.error_message = str(exc)[:500]
            if gen.charged:
                # رزرو موقع ثبت برگردد تا خروجی ناموفق پولی نگیرد.
                try:
                    user = AppUser.query.get(gen.user_id)
                    coins_svc.refund_reservation(user, gen)
                except Exception:  # noqa: BLE001 — خطای refund نباید خطای اصلی را بپوشاند
                    gen.error_message = (gen.error_message + " | refund failed")[:500]
        gen.completed_at = db.func.now()
        db.session.commit()


@celery_app.task(name="app.worker.process_voice_job")
def process_voice_job(generation_id):
    from app import create_app

    app = create_app()
    with app.app_context():
        from .extensions import db
        from .models import AppGeneration, AppUser
        from .services import coins as coins_svc
        from .services import voice as voice_svc

        gen = AppGeneration.query.get(generation_id)
        if not gen:
            return
        gen.status = "processing"
        db.session.commit()
        try:
            converter = voice_svc.get_converter("pending-route-choice")
            gen.output_url = converter.convert(gen.input_url, {})
            gen.status = "done"
            if not gen.charged:
                # Jobهای ثبت‌شده قبل از تغییر رزرو: شارژ موقع تحویل مثل قبل.
                # (قبل از این تغییر، مسیر صدا موقع تحویل اصلاً کسر نمی‌کرد.)
                user = AppUser.query.get(gen.user_id)
                gen.charged = coins_svc.spend_for_generation(user, gen)
        except Exception as exc:  # noqa: BLE001
            gen.status = "failed"
            gen.error_message = str(exc)[:500]
            if gen.charged:
                # رزرو موقع ثبت برگردد تا خروجی ناموفق پولی نگیرد.
                try:
                    user = AppUser.query.get(gen.user_id)
                    coins_svc.refund_reservation(user, gen)
                except Exception:  # noqa: BLE001
                    gen.error_message = (gen.error_message + " | refund failed")[:500]
        gen.completed_at = db.func.now()
        db.session.commit()


def deduped_push_tokens():
    """توکن‌های پوش، یکی به‌ازای هر کاربر — تازه‌ترین توکن هر کاربر.

    مرتب‌سازی نزولی روی updated_at (و id برای تساوی ثانیه‌ای) و
    نگه‌داشتن اولین توکن هر user_id. فقط شمارش لاگ می‌شود، نه مقدار
    توکن. روت از همین تابع برای total استفاده می‌کند تا عدد صف و عدد
    نهایی یکی باشد.
    """
    from .models import AppDeviceToken

    seen = set()
    tokens = []
    # ردیف فعالیت وب/ایتا (نسخه‌ی ۲۵) توکن پوش ندارد؛ هرگز انتخاب
    # نمی‌شود تا تازه‌ترین ردیف وب، توکن واقعی اپ را کنار نزند.
    rows = (
        AppDeviceToken.query.filter(
            AppDeviceToken.platform.notin_(("web", "eitaa"))
        )
        .order_by(
            AppDeviceToken.updated_at.desc(), AppDeviceToken.id.desc()
        )
        .all()
    )
    for row in rows:
        if row.user_id in seen:
            continue
        seen.add(row.user_id)
        tokens.append(row.token)
    return tokens


def newest_token_for_user(user_id):
    """تازه‌ترین توکن پوش یک کاربر — حداکثر یک توکن.

    برای ارسال تک‌کاربره: فقط همین یک توکن فرستاده می‌شود، نه همه‌ی
    توکن‌های قدیمی کاربر. خالی یعنی کاربر توکنی ندارد.
    """
    from .models import AppDeviceToken

    row = (
        AppDeviceToken.query.filter_by(user_id=user_id)
        .filter(AppDeviceToken.platform.notin_(("web", "eitaa")))
        .order_by(AppDeviceToken.updated_at.desc(), AppDeviceToken.id.desc())
        .first()
    )
    return [row.token] if row else []


@celery_app.task(name="app.worker.send_push_broadcast")
def send_push_broadcast(job_id, title, body, target_user_id=None):
    """ارسال پوش در پس‌زمینه (رفع ۲۰۲۶-۱۲-۰۲).

    همگانی (target_user_id=None) یا تک‌کاربره (فقط تازه‌ترین توکن آن
    کاربر). روت فقط صف می‌گذارد؛ این تسک با ارسال‌های تکی موازی FCM
    می‌فرستد (‎/batch مرده است — گوگل ۴۰۴ می‌دهد)، پس هیچ تایم‌اوت
    nginx/gunicorn نمی‌تواند ارسال را بکشد.
    پاک‌سازی توکن‌های کهنه حتی با شکست جزئی هم اجرا می‌شود (staleهای
    ارسال‌های موفق، جدا از ناموفق‌ها پاک می‌شوند). نتیجه در ردیف
    AppNotificationSend ثبت می‌شود تا ادمین آن را ببیند.
    """
    logger = logging.getLogger(__name__)
    from app import create_app

    app = create_app()
    with app.app_context():
        from .extensions import db
        from .models import AppDeviceToken, AppNotificationSend
        from .services import fcm as fcm_svc

        row = AppNotificationSend.query.filter_by(job_id=job_id).first()
        if not row:
            logger.warning("push broadcast: no history row for job")
            return
        row.status = "sending"
        db.session.commit()
        if target_user_id is not None:
            tokens = newest_token_for_user(target_user_id)
        else:
            tokens = deduped_push_tokens()
        result = None
        error = None
        try:
            result = fcm_svc.send_push_multicast(tokens, title, body)
        except fcm_svc.FcmNotConfigured:
            error = "fcm_not_configured"
        except Exception as exc:  # noqa: BLE001 — خطا در ردیف تاریخچه ثبت می‌شود
            error = str(exc)[:500]
        stale_removed = 0
        if result:
            stale = result.get("stale_tokens") or []
            if stale:
                try:
                    stale_removed = (
                        AppDeviceToken.query.filter(
                            AppDeviceToken.token.in_(stale)
                        ).delete(synchronize_session=False)
                    )
                except Exception:  # noqa: BLE001 — شکست پاک‌سازی، نتیجه‌ی ارسال را نمی‌پوشاند
                    db.session.rollback()
                    logger.warning(
                        "push broadcast: stale cleanup failed: job=%s", job_id
                    )
                    stale_removed = 0
        if result:
            row.sent = result["sent"]
            row.failed = result["failed"]
            row.total = result["total"]
        else:
            row.sent = 0
            row.failed = len(tokens)
            row.total = len(tokens)
        row.stale_removed = stale_removed
        row.status = "failed" if error else "done"
        if error:
            row.error = error
        row.finished_at = datetime.datetime.utcnow()
        db.session.commit()
        logger.info(
            "push broadcast done: job=%s status=%s total=%d sent=%d "
            "failed=%d stale_removed=%d",
            job_id,
            row.status,
            row.total,
            row.sent,
            row.failed,
            stale_removed,
        )
