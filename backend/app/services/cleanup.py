"""پاکسازی دوره‌ای عکس‌های منقضی‌شده (نسخه‌ی ۱۳؛ تنظیمات نسخه‌ی ۲۴).

قانون فعلی/پیش‌فرض امن: عکس‌های پولی برای همیشه می‌مانند
(retention_paid_enabled خاموش و retention_paid_days صفر) و
عکس‌های هدیه (رایگان) با retention_free_enabled روشن و
retention_free_hours=۶، شش ساعت بعد از تکمیل حذف می‌شوند (فقط
کپی سرور؛ کپی دانلودشده‌ی گوشی می‌ماند). ادمین می‌تواند هر دو
بخش را جدا روشن/خاموش و روز/ساعت را عوض کند؛ صفر یا خاموش در هر
بخش یعنی هیچ حذفی در همان بخش. عکس پولیِ گالری‌دار هرگز حذف
نمی‌شود.

تشخیص رایگان/پولی از روی دفتر سکه است (همان قانونی که
refund_reservation و لیست تولیدهای ادمین استفاده می‌کنند):
سطر spend با ref_type='generation' و ref_id=id یعنی پولی؛ نبودنش
یعنی رایگان. charged و coin_cost برای هر دو ۱۰ است و قابل اعتماد نیستند.

برش زمانی (تصمیم ۲۰۲۶-۱۱-۱۱): فقط عکس‌های تکمیل‌شده‌ی بعد از
استقرار نسخه‌ی ۱۳ حذف می‌شوند؛ عکس‌های قدیمی‌تر هرگز.
برش از تنظیم app_settings با کلید cleanup_free_images_cutoff خوانده
می‌شود (ISO datetime با UTC؛ در مرحله‌ی استقرار روی زمان استقرار ست
می‌شود). اگر تنظیم نباشد/خالی/ناخوانا باشد، هیچ‌چیز حذف نمی‌شود
(fail-safe) تا حذف انبوه اشتباهی رخ ندهد.

نگارخانه (تصمیم ۲۰۲۶-۱۱-۱۱، فقط رایگان): عکس رایگانِ pending که
بیش از ۲۴ ساعت از ثبتش (created_at) گذشته، یا rejected که بیش از
۲۴ ساعت از رد شدنش (reviewed_at) گذشته → فایل حذف + output_url
خالی + ردیف نگارخانه حذف می‌شود. paidها و approvedها هرگز.
برش استقرار روی قانون نگارخانه اعمال نمی‌شود.

تولیدهای منتشرشده در نگارخانه (ردیف app_gallery) رد می‌شوند.
سلفی‌های ورودی دست نمی‌خورند. رکورد تولید می‌ماند، فقط فایل خروجی
حذف و output_url خالی می‌شود (اپ‌های قدیمی output_url خالی را فیلتر
می‌کنند و خطا نمی‌گیرند).
"""

import datetime
import logging
import os
from urllib.parse import urlparse

from flask import current_app
from sqlalchemy import and_, exists, or_

from ..extensions import db
from ..models import (
    AppCoinLedger,
    AppCoinPack,
    AppGallery,
    AppGeneration,
    AppPurchase,
    AppSetting,
    AppUser,
)
from . import zibal as zibal_svc

log = logging.getLogger(__name__)

CUTOFF_SETTING_KEY = "cleanup_free_images_cutoff"
FREE_TTL = datetime.timedelta(hours=6)

# هاست‌هایی که URL خروجی محلی با آن‌ها ساخته می‌شود (مثل حذف خروجی در
# admin_delete_generation_output)؛ بقیه‌ی URLها محلی نیستند.
_LOCAL_HOSTS = ("", "chehre.inourai.ir", "171.22.25.152:5001")


def _read_cutoff():
    """برش زمانی از app_settings؛ None یعنی تنظیم معتبر نیست -> حذف هیچ."""
    row = AppSetting.query.get(CUTOFF_SETTING_KEY)
    if row is None:
        return None
    raw = str(row.value or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return dt


def _setting_value(key):
    row = AppSetting.query.get(key)
    return None if row is None else str(row.value or "").strip()


def _setting_bool(key, default):
    raw = _setting_value(key)
    if raw is None or raw == "":
        return default
    return raw.lower() in ("1", "true", "yes", "on")


def _setting_int(key, default):
    raw = _setting_value(key)
    if raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        # مقدار ناخوانا = صفر = هیچ حذف در آن بخش (fail-safe).
        return 0


def _retention_settings():
    """(free_enabled, free_hours, paid_enabled, paid_days) نسخه‌ی ۲۴.

    نبودن کلیدها = رفتار فعلی: رایگان روشن با ۶ ساعت، پولی خاموش
    با صفر روز. مقدار صریح صفر/منفی/ناخوانا یعنی آن بخش حذف ندارد.
    """
    return (
        _setting_bool("retention_free_enabled", True),
        _setting_int("retention_free_hours", 6),
        _setting_bool("retention_paid_enabled", False),
        _setting_int("retention_paid_days", 0),
    )


def _local_upload_path(output_url):
    """مسیر امن فایل محلی زیر static/uploads، یا None اگر URL محلی نباشد.

    فقط فایل‌هایی که واقعاً زیر static/uploads هستند قبول می‌شوند؛
    URLهای S3 یا خارجی هرگز لمس نمی‌شوند.
    """
    if not output_url:
        return None
    parsed = urlparse(output_url)
    if parsed.netloc not in _LOCAL_HOSTS:
        return None
    if not parsed.path.startswith("/static/uploads/"):
        return None
    filename = os.path.basename(parsed.path)
    if not filename or filename in (".", ".."):
        return None
    uploads_dir = os.path.realpath(
        os.path.join(current_app.static_folder, "uploads")
    )
    path = os.path.realpath(os.path.join(uploads_dir, filename))
    if os.path.commonpath([path, uploads_dir]) != uploads_dir:
        return None
    return path


def cleanup_expired_free_images():
    """یک دور پاکسازی (کرون ساعتی)؛ دیکشنری شمارنده‌ها برمی‌گرداند.

    سه فاز، با تنظیمات نسخه‌ی ۲۴:
    - گالری رایگان: ردیف نگارخانه‌ی pending/rejected قدیمی‌تر از
      TTL رایگان → فایل حذف + output_url خالی + ردیف نگارخانه حذف.
      approvedها و paidها هرگز.
    - رایگان: تصویر done بدون سطر spend، تکمیل‌شده قدیمی‌تر از
      TTL رایگان و بعد از برش استقرار (cutoff؛ نبودنش fail-safe
      است و هیچ حذف رایگانی انجام نمی‌شود) → فایل حذف +
      output_url خالی؛ رکورد می‌ماند. ردیف نگارخانه‌دار رد می‌شود.
    - پولی: فقط وقتی retention_paid_enabled روشن و
      retention_paid_days>0 است؛ تصویر done دارای سطر spend و
      قدیمی‌تر از آن روز، بدون ردیف گالری → فایل محلی حذف +
      output_url خالی. گالری‌دارها هرگز؛ cutoff روی پولی اعمال
      نمی‌شود (فقط fail-safe رایگان است).
    خاموش یا صفر در هر بخش یعنی هیچ حذف در همان بخش.
    examined/deleted/skipped = فاز رایگان؛ gallery_* = فاز گالری؛
    paid_* = فاز پولی. کلیدهای قبلی همه سر جایشان‌اند.
    """
    cutoff = _read_cutoff()
    free_enabled, free_hours, paid_enabled, paid_days = _retention_settings()
    free_active = bool(free_enabled and free_hours > 0 and cutoff is not None)
    paid_active = bool(paid_enabled and paid_days > 0)
    now = datetime.datetime.utcnow()
    gallery_examined = gallery_deleted = gallery_skipped = 0
    examined = deleted = skipped = 0
    paid_examined = paid_deleted = paid_skipped = 0

    if free_active:
        threshold = now - datetime.timedelta(hours=free_hours)
        # --- فاز ۱: نگارخانه‌ی رایگان (pending از ثبت / rejected از رد) ---
        gallery_rows = (
            db.session.query(AppGallery, AppGeneration)
            .join(AppGeneration, AppGallery.generation_id == AppGeneration.id)
            .filter(
                AppGeneration.kind == "image",
                AppGeneration.status == "done",
                or_(
                    and_(
                        AppGallery.status == "pending",
                        AppGallery.created_at < threshold,
                    ),
                    and_(
                        AppGallery.status == "rejected",
                        AppGallery.reviewed_at.isnot(None),
                        AppGallery.reviewed_at < threshold,
                    ),
                ),
            )
            .order_by(AppGallery.id)
            .all()
        )
        gallery_examined = len(gallery_rows)
        if gallery_rows:
            gallery_gen_ids = [gen.id for _, gen in gallery_rows]
            gallery_spent_ids = {
                row[0]
                for row in db.session.query(AppCoinLedger.ref_id)
                .filter(
                    AppCoinLedger.ref_type == "generation",
                    AppCoinLedger.ref_id.in_(gallery_gen_ids),
                    AppCoinLedger.reason == "spend",
                )
                .all()
            }
            for grow, gen in gallery_rows:
                if gen.id in gallery_spent_ids:
                    # پولی: در فاز گالری رایگان هرگز لمس نمی‌شود.
                    gallery_skipped += 1
                    continue
                if gen.output_url is None:
                    # فایل از قبل رفته؛ فقط ردیف نگارخانه حذف می‌شود.
                    db.session.delete(grow)
                    gallery_deleted += 1
                    continue
                path = _local_upload_path(gen.output_url)
                if path is None:
                    # فایل محلی نیست (مثلاً S3)؛ URL و ردیف دست نمی‌خورند.
                    gallery_skipped += 1
                    continue
                if os.path.exists(path):
                    os.unlink(path)
                gen.output_url = None
                db.session.delete(grow)
                gallery_deleted += 1
            db.session.commit()
        # --- فاز ۲: رایگان‌های قدیمی‌تر از TTL و بعد از برش ---
        candidates = (
            AppGeneration.query.filter(
                AppGeneration.kind == "image",
                AppGeneration.status == "done",
                AppGeneration.output_url.isnot(None),
                AppGeneration.completed_at.isnot(None),
                AppGeneration.completed_at < threshold,
                AppGeneration.completed_at > cutoff,
            )
            .order_by(AppGeneration.id)
            .all()
        )
        examined = len(candidates)
        if examined:
            gen_ids = [g.id for g in candidates]
            spent_ids = {
                row[0]
                for row in db.session.query(AppCoinLedger.ref_id)
                .filter(
                    AppCoinLedger.ref_type == "generation",
                    AppCoinLedger.ref_id.in_(gen_ids),
                    AppCoinLedger.reason == "spend",
                )
                .all()
            }
            gallery_ids = {
                row[0]
                for row in db.session.query(AppGallery.generation_id)
                .filter(AppGallery.generation_id.in_(gen_ids))
                .all()
            }
            for gen in candidates:
                if gen.id in spent_ids:
                    # پولی: فاز رایگان هرگز لمسش نمی‌کند (فاز پولی جدا).
                    skipped += 1
                    continue
                if gen.id in gallery_ids:
                    skipped += 1
                    continue
                path = _local_upload_path(gen.output_url)
                if path is None:
                    skipped += 1
                    continue
                if os.path.exists(path):
                    os.unlink(path)
                gen.output_url = None
                deleted += 1
            db.session.commit()

    if paid_active:
        # --- فاز ۳: پولی‌های قدیمی‌تر از retention_paid_days ---
        paid_threshold = now - datetime.timedelta(days=paid_days)
        paid_candidates = (
            AppGeneration.query.filter(
                AppGeneration.kind == "image",
                AppGeneration.status == "done",
                AppGeneration.output_url.isnot(None),
                AppGeneration.completed_at.isnot(None),
                AppGeneration.completed_at < paid_threshold,
                exists().where(
                    and_(
                        AppCoinLedger.ref_type == "generation",
                        AppCoinLedger.ref_id == AppGeneration.id,
                        AppCoinLedger.reason == "spend",
                    )
                ),
            )
            .order_by(AppGeneration.id)
            .all()
        )
        paid_examined = len(paid_candidates)
        if paid_examined:
            paid_ids = [g.id for g in paid_candidates]
            paid_gallery_ids = {
                row[0]
                for row in db.session.query(AppGallery.generation_id)
                .filter(AppGallery.generation_id.in_(paid_ids))
                .all()
            }
            for gen in paid_candidates:
                if gen.id in paid_gallery_ids:
                    # گالری‌دار هرگز حذف نمی‌شود.
                    paid_skipped += 1
                    continue
                path = _local_upload_path(gen.output_url)
                if path is None:
                    # فایل محلی نیست؛ URL هم خالی نمی‌شود.
                    paid_skipped += 1
                    continue
                if os.path.exists(path):
                    os.unlink(path)
                gen.output_url = None
                paid_deleted += 1
            db.session.commit()

    return {
        "examined": examined,
        "deleted": deleted,
        "skipped": skipped,
        "cutoff": cutoff.isoformat() if cutoff is not None else None,
        "gallery_examined": gallery_examined,
        "gallery_deleted": gallery_deleted,
        "gallery_skipped": gallery_skipped,
        "paid_examined": paid_examined,
        "paid_deleted": paid_deleted,
        "paid_skipped": paid_skipped,
    }


STALE_PENDING_MINUTES = 30


def expire_stale_pending_purchases():
    """حذف منطقی خریدهای pendingِ قدیمیِ بدون توکن (نسخه‌ی ۱۶؛ نسخه‌ی ۱۷: gateway-aware؛ ۲۰۲۶-۱۱-۲۲: soft-delete).

    بازار/مایکت: فقط ردیف‌های pending با bazaar_purchase_token IS NULL و
    قدیمی‌تر از ۳۰ دقیقه — یعنی پرداخت‌هایی که کاربر لغو کرد و اپ
    هیچ‌وقت وریفای نکرد. ردیفی که توکن دارد هرگز لمس نمی‌شود.
    زیبال (v17 — G3؛ قانون ۱ ساعته ۲۰۲۶-۱۱-۱۹): ردیف زیبال توکن بازار
    ندارد ولی trackId دارد؛ کرونِ ۳۰ دقیقه‌ای نباید آن را بگیرد. ردیف
    زیبال (pending یا failed) فقط وقتی حذف می‌شود که قدیمی‌تر از
    ۱ ساعت باشد — جارو تا آن موقع دست‌کم دوبار وریفایش کرده؛ پرداختِ
    انجام‌شده تا آن موقع با کالبک یا recheck تسویه شده است.
    حذف منطقی: ردیف DELETE نمی‌شود، فقط deleted_at پر می‌شود تا
    بعداً از ادمین (مودال حذف‌شده‌ها) پیداشدنی بماند؛ وریفایِ دیرهنگام
    با همان توکن آن را برمی‌گرداند و تسویه می‌کند.
    برمی‌گرداند: تعداد ردیف‌های حذف‌شده (علامت‌خورده).
    """
    now = datetime.datetime.utcnow()
    cutoff = now - datetime.timedelta(minutes=STALE_PENDING_MINUTES)
    stale = (
        AppPurchase.query.filter(
            AppPurchase.status == "pending",
            AppPurchase.bazaar_purchase_token.is_(None),
            AppPurchase.created_at < cutoff,
            AppPurchase.gateway.in_(("bazaar", "myket")),
            AppPurchase.deleted_at.is_(None),
        ).all()
    )
    count = len(stale)
    for row in stale:
        row.deleted_at = now
    # زیبالِ رهاشده: فقط قدیمی‌تر از ۱ ساعت (قانون ۱ ساعته، ۲۰۲۶-۱۱-۱۹).
    # جارو تا آن موقع دست‌کم دوبار وریفایش کرده؛ اگر هنوز پرداخت نشده
    # بود (pending یا failed)، حذف می‌شود.
    zibal_cutoff = now - datetime.timedelta(hours=1)
    zibal_stale = (
        AppPurchase.query.filter(
            AppPurchase.status.in_(("pending", "failed")),
            AppPurchase.gateway == "zibal",
            AppPurchase.created_at < zibal_cutoff,
            AppPurchase.deleted_at.is_(None),
        ).all()
    )
    count += len(zibal_stale)
    for row in zibal_stale:
        row.deleted_at = now
    db.session.commit()
    return count


RECONCILE_MIN_AGE_MINUTES = 10
RECONCILE_MAX_AGE_MINUTES = 60
RECONCILE_BATCH = 50
# حذف منطقی (۲۰۲۶-۱۱-۲۲): ردیف زیبالِ حذف‌شده تا این مدت بعد از
# ساختش هنوز در جارو چک می‌شود (کاندیدای پرداختِ دیرهنگام)؛ بعد از
# آن فقط کالبک/ریچک می‌تواند آن را تسویه کند.
RECONCILE_DELETED_LOOKBACK_HOURS = 24


def reconcile_zibal_purchases():
    """وریفای مجدد خریدهای زیبالِ pending/failed با trackId (جاروی ایمنی).

    کالبک گمشده یا ریچکِ زودهنگام نباید پولِ پرداخت‌شده را بی‌سکه
    بگذارد: هر ۲۰ دقیقه (کرون) خریدهای زیبالِ قدیمی‌تر از ۱۰ دقیقه
    و تازه‌تر از ۱ ساعت دوباره وریفای می‌شوند — یعنی هر خرید درانتظار
    تو اون ۱ ساعت دست‌کم دوبار چک می‌شه؛ اگر پرداخت شده بود
    تسویه می‌شوند (settle idempotent است؛ دوبار شارژ نمی‌شود).
    حذف منطقی (۲۰۲۶-۱۱-۲۲): ردیف‌های حذف‌شده‌ی دارای trackId هم
    چک می‌شوند — این‌ها دقیقاً کاندیداهای «پرداخت‌شده ولی
    تسویه‌نشده» هستند (مثل باگ ۷۵۴: کالبک دیرهنگام بعد از انقضای
    ۱ ساعته). نگاه به عقب برای آن‌ها ۲۴ ساعت است تا جارو برای همیشه
    ردیف‌های قدیمیِ پرداخت‌نشده را دوباره وریفای نکند. تسویه با
    settle_purchase انجام می‌شود که deleted_at را پاک می‌کند
    (برگرداندن ردیف)؛ جارو هیچ‌وقت چیزی را حذف نمی‌کند و ردیف
    حذف‌شده را بی‌صدا رد نمی‌کند.
    خطای ارتباط ردیف را دست نمی‌زند. مرچنت موقع هر وریفای از
    کانفیگ خوانده می‌شود، پس عوض‌کردن مرچنت جارو را خراب نمی‌کند
    (فقط خریدهای مرچنت قبلی دیگر وریفای نمی‌شوند).
    برمی‌گرداند (checked, settled).
    """
    now = datetime.datetime.utcnow()
    live = (
        AppPurchase.query.filter(
            AppPurchase.gateway == "zibal",
            AppPurchase.status.in_(("pending", "failed")),
            AppPurchase.zibal_track_id.isnot(None),
            AppPurchase.deleted_at.is_(None),
            AppPurchase.created_at
            < now - datetime.timedelta(minutes=RECONCILE_MIN_AGE_MINUTES),
            AppPurchase.created_at
            > now - datetime.timedelta(minutes=RECONCILE_MAX_AGE_MINUTES),
        )
        .order_by(AppPurchase.id)
        .all()
    )
    deleted = (
        AppPurchase.query.filter(
            AppPurchase.gateway == "zibal",
            AppPurchase.status.in_(("pending", "failed")),
            AppPurchase.zibal_track_id.isnot(None),
            AppPurchase.deleted_at.isnot(None),
            AppPurchase.created_at
            > now
            - datetime.timedelta(hours=RECONCILE_DELETED_LOOKBACK_HOURS),
        )
        .order_by(AppPurchase.id)
        .all()
    )
    rows = sorted(live + deleted, key=lambda r: r.id)[:RECONCILE_BATCH]
    checked = 0
    settled = 0
    for row in rows:
        checked += 1
        try:
            result = zibal_svc.verify_payment(row.zibal_track_id, row.amount_irr)
        except Exception as exc:  # noqa: BLE001 - خطای ارتباط؛ ردیف می‌ماند
            log.warning("reconcile zibal %s: verify error: %s", row.id, exc)
            continue
        if not result.get("paid"):
            continue
        user = AppUser.query.get(row.user_id)
        pack = AppCoinPack.query.get(row.pack_id)
        if user is None or pack is None:
            log.warning("reconcile zibal %s: user/pack missing", row.id)
            continue
        zibal_svc.settle_purchase(user, pack, row)
        settled += 1
        log.info("reconcile zibal %s: settled", row.id)
    return checked, settled


STALE_GENERATION_SECONDS = 250

# سقف سویپر برای تولید رایگان (دستور حامد ۲۰۲۶-۱۲-۲۷): بودجه‌ی
# زنجیره‌ی رایگان در ورکر ۱۲۰ ثانیه است؛ سویپر با ۱۵ ثانیه حاشیه
# (مثل پولی: زنجیره ۲۳۵، سویپر ۲۵۰) در ۱۳۵ ثانیه تور ایمنی است تا
# تحویلِ جوابِ رسیده در لحظه‌ی آخر را نکشد. پولی همان ۲۵۰ می‌ماند.
FREE_STALE_GENERATION_SECONDS = 135

FREE_STALE_GENERATION_ERROR = (
    "free generation timed out (stale for more than 135s)"
)

# سقف انتظار در صف برای ردیف‌های queued (تسک Celeryشان مرده باشد):
# ۱۵ دقیقه — خیلی بیشتر از انتظار سالم در صفِ شلوغ، ولی جلوی گیرکردن
# ابدی ردیفی که تسکش گم شده را می‌گیرد (رفع ۲۰۲۶-۱۱-۳۰).
QUEUED_STALE_GENERATION_SECONDS = 900

STALE_GENERATION_ERROR = "generation timed out (stale for more than 250s)"

QUEUED_STALE_GENERATION_ERROR = (
    "generation timed out in queue (stale for more than 900s)"
)


def fail_stale_generations(older_than_s=STALE_GENERATION_SECONDS):
    """ناموفق‌کردن نسل‌های گیرکرده (دستور حامد ۲۰۲۶-۱۱-۱۸).

    ساعت از لحظه‌ی شروع واقعی اجرا سنجیده می‌شود، نه از ثبت (رفع
    ۲۰۲۶-۱۱-۳۰): ردیف processing که از started_at آن بیشتر از
    older_than_s گذشته باشد — یعنی ورکر آن را برداشته ولی تماس با
    پرووایدر گیر کرده (مثل نسل ۱۱۲۵ که ری‌استارت ورکر وسط دیپلوی
    کشتش). ردیف queued فقط وقتی مرده می‌شود که از created_at آن بیشتر
    از QUEUED_STALE_GENERATION_SECONDS (۱۵ دقیقه) گذشته باشد؛ انتظار
    سالم در صفِ شلوغ بودجه را نمی‌خورد. سقف processing برای پولی
    older_than_s (۲۵۰) و برای رایگانِ تصویری
    FREE_STALE_GENERATION_SECONDS (۱۳۵) است؛ رایگان از نبودن سطر
    spend در دفتر سکه فهمیده می‌شود (همان قانون refund). ردیف
    processing بدون started_at (برداشته‌شده پیش از این تغییر) با
    created_at سنجیده می‌شود تا تورِ ایمنی قدیمی در گذار حفظ شود.
    هر ردیف failed
    می‌شود + completed_at می‌خورد + اگر شارژ شده بود رزرو برمی‌گردد
    (refund_reservation؛ سکه یا اعتبار هدیه) تا کاربر بتواند دوباره
    بزند؛ اپ با دیدن failed حلقه‌ی نظرسنجی را می‌شکند و «ناموفق تولید
    عکس» نشان می‌دهد.
    برمی‌گرداند: تعداد ردیف‌های ناموفق‌شده.
    """
    from app.services import coins as coins_svc

    now = datetime.datetime.utcnow()
    cutoff = now - datetime.timedelta(seconds=older_than_s)
    free_cutoff = now - datetime.timedelta(
        seconds=FREE_STALE_GENERATION_SECONDS
    )
    # پرس‌وجو با برش زودترِ رایگان می‌آید؛ طبقه‌بندی هر ردیف پایین
    # انجام می‌شود تا پولیِ بین ۱۳۵ و ۲۵۰ ثانیه دست نخورد.
    query_cutoff = max(cutoff, free_cutoff)
    queued_cutoff = now - datetime.timedelta(
        seconds=QUEUED_STALE_GENERATION_SECONDS
    )
    stale = (
        AppGeneration.query.filter(
            or_(
                and_(
                    AppGeneration.status == "processing",
                    or_(
                        AppGeneration.started_at < query_cutoff,
                        and_(
                            AppGeneration.started_at.is_(None),
                            AppGeneration.created_at < query_cutoff,
                        ),
                    ),
                ),
                and_(
                    AppGeneration.status == "queued",
                    AppGeneration.created_at < queued_cutoff,
                ),
            )
        ).all()
    )
    failed = 0
    for gen in stale:
        try:
            user = AppUser.query.get(gen.user_id)
            was_queued = gen.status == "queued"
            is_free = False
            if not was_queued:
                started = gen.started_at or gen.created_at
                if started >= cutoff:
                    # هنوز به سقف پولی نرسیده؛ فقط رایگانِ تصویریِ
                    # بدون سطر spend با سقف ۱۳۵ تمام می‌شود.
                    spent = AppCoinLedger.query.filter_by(
                        user_id=gen.user_id,
                        ref_type="generation",
                        ref_id=gen.id,
                        reason="spend",
                    ).first()
                    is_free = gen.kind == "image" and spent is None
                    if not is_free:
                        continue
            gen.status = "failed"
            gen.error_message = (
                QUEUED_STALE_GENERATION_ERROR
                if was_queued
                else FREE_STALE_GENERATION_ERROR
                if is_free
                else STALE_GENERATION_ERROR
            )
            if gen.charged and user is not None:
                try:
                    coins_svc.refund_reservation(user, gen)
                except Exception:
                    gen.error_message = (
                        gen.error_message + " | refund failed"
                    )[:500]
            gen.completed_at = db.func.now()
            db.session.add(gen)
            db.session.commit()
            failed += 1
        except Exception:
            db.session.rollback()
            continue
    return failed
