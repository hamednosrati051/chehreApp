"""روت‌های API اپ: auth / محتوا / تولید / سکه / گالری."""

import datetime
import hashlib
import json
import secrets
import os
import re
import random
import threading
import uuid
from functools import wraps

import jwt
from flask import Blueprint, current_app, g, jsonify, request, send_file
from sqlalchemy import exists, func, or_
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from .extensions import db
from .models import (
    AppAdminUser,
    AppAnnouncement,
    AppCategory,
    AppDeviceToken,
    AppCoinBalance,
    AppCoinLedger,
    AppCoinPack,
    AppFavorite,
    AppFreshOverride,
    AppGallery,
    AppGeneration,
    AppImageLike,
    AppImageReport,
    AppModel,
    AppNotificationSend,
    AppOtpCode,
    AppPricing,
    AppPromptBlocklist,
    AppPurchase,
    AppSetting,
    AppSinger,
    AppTicket,
    AppTicketMessage,
    AppTrend,
    AppTrendWorld,
    AppUser,
    AppVerifyAttempt,
    AppWorld,
)
from .services import bale as bale_svc
from .services import eitaa as eitaa_svc
from .services import bazaar as bazaar_svc
from .services import coins as coins_svc
from .services import fcm as fcm_svc
from .services import myket as myket_svc
from .services import sms as sms_svc
from .services import zibal as zibal_svc

auth_bp = Blueprint("auth", __name__)
content_bp = Blueprint("content", __name__)
generations_bp = Blueprint("generations", __name__)
coins_bp = Blueprint("coins", __name__)
gallery_bp = Blueprint("gallery", __name__)
uploads_bp = Blueprint("uploads", __name__)
tickets_bp = Blueprint("tickets", __name__)
admin_bp = Blueprint("admin", __name__)


@content_bp.get("/provider-input/<token>")
def provider_input(token):
    """سرو فایل موقت ورودی provider فقط با توکن امضاشده و کوتاه‌عمر.

    این endpoint عمومی است چون provider خارجی باید عکس مرجع را بگیرد،
    اما بدون توکن معتبر هیچ فایلی نمی‌دهد؛ فقط فایل‌های موقتی با پیشوند
    مشخص داخل tempdir سرو می‌شوند و worker بعد از پایان کار حذفشان
    می‌کند. لینک دائمی عکس کاربر هرگز از اینجا داده نمی‌شود.
    """
    import tempfile

    from .services.image import verify_provider_input_token

    filename = verify_provider_input_token(token)
    if not filename:
        return jsonify({"error": "not found"}), 404
    temp_dir = os.path.realpath(tempfile.gettempdir())
    path = os.path.realpath(os.path.join(temp_dir, filename))
    if os.path.commonpath([path, temp_dir]) != temp_dir or not os.path.isfile(path):
        return jsonify({"error": "not found"}), 404
    response = send_file(path, mimetype="image/jpeg", max_age=0)
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response

OTP_TTL_MINUTES = 2
OTP_MAX_PER_HOUR = 5
# توکن ورود کاربر موقتاً بدون انقضاست (دستور حامد 2026-12-25) تا پرداخت
# کاربر قدیمی به‌خاطر تمام‌شدن توکن ۳۰ روزه به سرور نرسد.
DEFAULT_IMAGE_COINS = 10

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _fa_dt(dt):
    """UTC naive -> شمسی + ساعت تهران (HH:MM)، ارقام فارسی.

    فقط برای نمایش است؛ مقدار ذخیره‌شده همان UTC می‌ماند. اگر jdatetime
    نصب نباشد یا تبدیل خطا بدهد، همان ISO برمی‌گردد تا endpoint نخوابد.
    """
    if not dt:
        return None
    try:
        import jdatetime

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        tehran = dt.astimezone(
            datetime.timezone(datetime.timedelta(hours=3, minutes=30))
        )
        jd = jdatetime.datetime.fromgregorian(datetime=tehran.replace(tzinfo=None))
        return jd.strftime("%Y/%m/%d %H:%M").translate(_FA_DIGITS)
    except Exception:
        return dt.isoformat() if hasattr(dt, "isoformat") else None


def _default_image_coins():
    """تعرفه‌ی پیش‌فرض هر تصویر (سکه)؛ از app_settings وگرنه DEFAULT_IMAGE_COINS."""
    row = AppSetting.query.get("image_coin_price")
    try:
        return int(row.value) if row else DEFAULT_IMAGE_COINS
    except (TypeError, ValueError):
        return DEFAULT_IMAGE_COINS


def _custom_prompt_coins():
    """تعرفه‌ی «عکس سفارشی» (سکه)؛ از app_settings وگرنه DEFAULT_IMAGE_COINS.

    یک قیمت برای هر دو حالت (با عکس/بدون عکس)؛ تغییرش از تب تنظیمات
    ادمین همان لحظه اعمال می‌شود، بدون دیپلوی و نسخه‌ی جدید اپ.
    """
    row = AppSetting.query.get("custom_prompt_coins")
    try:
        value = int(row.value) if row else DEFAULT_IMAGE_COINS
    except (TypeError, ValueError):
        return DEFAULT_IMAGE_COINS
    return value if value > 0 else DEFAULT_IMAGE_COINS


def _custom_prompt_improve_enabled():
    """«بهبود پرامپت» (v23) روشن است؟ کلید custom_prompt_improve_enabled
    در app_settings؛ نبودن کلید یعنی روشن (پیش‌فرض «1» در تنظیمات
    عمومی)، فقط مقدار صریح غیر از «1» آن را خاموش می‌کند."""
    row = AppSetting.query.get("custom_prompt_improve_enabled")
    if row is None:
        return True
    return str(row.value).strip() == "1"


def _entry_gift_enabled():
    """هدیه‌ی ورود برای کاربران جدید؛ از app_settings وگرنه روشن (رفتار فعلی)."""
    row = AppSetting.query.get("entry_gift_enabled")
    if row is None:
        return True
    return str(row.value).strip().lower() not in ("0", "false", "no", "off")


MAX_INPUT_PHOTOS = 4


def _multi_photo_enabled(setting_key):
    """چندعکسی (نسخه‌ی ۲۵) روشن است؟ دو کلید جدا برای دنیاها و
    «عکس سفارشی»؛ نبودن کلید یعنی روشن (رفتار تازه‌ی نسخه‌ی ۲۵)،
    فقط مقدار صریح غیر از «1» آن را خاموش می‌کند و سقف یک عکس می‌شود."""
    row = AppSetting.query.get(setting_key)
    if row is None:
        return True
    return str(row.value).strip() == "1"


def _world_multi_photo_enabled():
    return _multi_photo_enabled("world_multi_photo_enabled")


def _custom_multi_photo_enabled():
    return _multi_photo_enabled("custom_multi_photo_enabled")


def _max_input_photos(multi_enabled):
    return MAX_INPUT_PHOTOS if multi_enabled else 1


# نسخه‌ی ۲۴: پیش‌فرض امن تنظیمات تازه. نبودن کلید در app_settings
# یعنی همین‌ها: حذف پولی خاموش/صفر روز، حذف رایگان روشن با ۶ ساعت
# (حالت فعلی)، پاکت هدیه خاموش و بدون سکه/متن ثابت.
V24_SETTING_DEFAULTS = {
    "retention_paid_enabled": "0",
    "retention_paid_days": "0",
    "retention_free_enabled": "1",
    "retention_free_hours": "6",
    "welcome_packet_enabled": "0",
    "welcome_packet_coins": "",
    "welcome_packet_text": "",
    # جای تبلیغ‌ها زیر ترند چندم (۱ تا ۵): چرخه‌ی باکس/بنر زیر
    # ترند ۱ (هر ترندی که اول باشد)، ادیوری زیر ترند ۴.
    "promo_items_after_trend": "1",
    "adivery_after_trend": "4",
}


# --- برنامک ایتا: محتوای پرریسک فقط در ایتا پنهان می‌شود ---
# اپ و وب این هدر را نمی‌فرستند و پاسخشان عین قبل است.
EITAA_HIDDEN_CATEGORY_NAMES = {"انیمه"}
EITAA_HIDDEN_WORLD_KEYWORDS = (
    "کریسمس", "بابانوئل", "bts", "جیمین", "جونگ‌کوک", "جونگ کوک",
    "هالووین", "انیمه", "مانگا", "رونالدو", "تانک چیفتن",
    "راکت‌انداز", "جنگنده", "بالگرد کبرا", "تکاور", "فرمانده کنار",
)
EITAA_HIDDEN_TREND_KEYWORDS = ("انیمه", "مناسبت")


def _is_eitaa_client():
    return (
        request.headers.get("X-Chehre-Client", "").strip().lower() == "eitaa"
        or request.args.get("client") == "eitaa"
    )


def _eitaa_hidden_world(world, category_name=None):
    if world is None:
        return False
    if category_name in EITAA_HIDDEN_CATEGORY_NAMES:
        return True
    name = (world.name or "").lower()
    return any(k in name for k in EITAA_HIDDEN_WORLD_KEYWORDS)


def _eitaa_hidden_world_ids():
    cats = {c.id: c.name for c in AppCategory.query.all()}
    return {
        w.id
        for w in AppWorld.query.filter_by(is_active=True).all()
        if _eitaa_hidden_world(w, cats.get(w.category_id))
    }


def _setting_value(key, default=None):
    row = AppSetting.query.get(key)
    return row.value if row is not None else default


def _setting_bool(key, default):
    raw = _setting_value(key)
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _setting_int(key, default=None):
    """عدد صحیح تنظیم؛ نبودن کلید یعنی default، مقدار ناخوانا یعنی None."""
    raw = _setting_value(key)
    if raw is None:
        return default
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _welcome_packet_coins():
    """سکه‌ی پاکت هدیه؛ فقط عدد صحیح مثبت معتبر است، وگرنه صفر."""
    value = _setting_int("welcome_packet_coins")
    return value if value is not None and value > 0 else 0


def _welcome_packet_setting_enabled():
    return _setting_bool("welcome_packet_enabled", False)


def _welcome_packet_state(user):
    """وضعیت پاکت برای پاسخ ورود/me.

    enabled یعنی پاکت واقعاً قابل گرفتن است: تنظیم روشن و سکه‌ی
    مثبت دارد. eligible/claimed از خود کاربر می‌آیند؛ کاربران
    قدیمی eligible نیستند و با روشن‌شدن تنظیم هم نمی‌شوند.
    """
    coins = _welcome_packet_coins()
    return {
        "eligible": bool(getattr(user, "welcome_packet_eligible", False)),
        "claimed": getattr(user, "welcome_packet_claimed_at", None) is not None,
        "enabled": bool(_welcome_packet_setting_enabled() and coins > 0),
        "coins": coins,
        "text": _setting_value("welcome_packet_text", "") or "",
    }


def _client_version_code(body):
    raw = (body or {}).get("app_version_code")
    if isinstance(raw, bool):
        return None
    if isinstance(raw, float) and not raw.is_integer():
        return None
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _is_v24_client(body):
    """مشتری نسخه‌ی ۲۴ به بعد یا وب (platform='web')."""
    version = _client_version_code(body)
    platform = str((body or {}).get("platform") or "").strip().lower()
    return bool((version is not None and version >= 24) or platform in ("web", "eitaa"))


def _welcome_eligible_for_new_user(body):
    """فقط کاربر جدید نسخه‌ی ۲۴/وب، آن هم وقتی در لحظه‌ی ثبت‌نام
    پاکت روشن و سکه‌اش عدد صحیح مثبت است."""
    return bool(
        _is_v24_client(body)
        and _welcome_packet_setting_enabled()
        and _welcome_packet_coins() > 0
    )


def _prompt_filter_enabled():
    """فیلتر کلمات غیرمجاز پرامپت سفارشی روشن است؟ (کلید
    prompt_filter_enabled در app_settings؛ نبودن کلید یعنی روشن)."""
    row = AppSetting.query.get("prompt_filter_enabled")
    if row is None:
        return True
    return str(row.value).strip().lower() not in ("0", "false", "no", "off")


def _sms_login_disabled():
    """ورود با پیامک خاموش است؟ (نسخه‌ی ۱۶، کلید sms_login_disabled).

    "1" = خاموش (otp_request با 503 رد می‌شود)؛ نبودن کلید یا "0" =
    روشن (رفتار فعلی).
    """
    row = AppSetting.query.get("sms_login_disabled")
    if row is None:
        return False
    return str(row.value).strip() == "1"


def _myket_sms_login_disabled():
    """ورود با پیامک در نسخه‌ی مایکت خاموش است؟ (v19، کلید
    myket_sms_login_disabled؛ شاخه‌ی جدا از چکِ سراسری بازار).

    "1" = خاموش (otp_request مایکت با 503 رد می‌شود)؛ نبودن کلید یا
    "0" = روشن (پیش‌فرض). فقط وقتی درخواست از نسخه‌ی مایکت است خوانده
    می‌شود؛ چکِ بازار دست نمی‌خورد.
    """
    row = AppSetting.query.get("myket_sms_login_disabled")
    if row is None:
        return False
    return str(row.value).strip() == "1"


def _myket_bazaar_login_disabled():
    """ورود با بازار در نسخه‌ی مایکت خاموش است؟ (v19، کلید
    myket_bazaar_login_disabled؛ شاخه‌ی جدا).

    "1" = خاموش (bazaar_login مایکت با 403 رد می‌شود)؛ نبودن کلید هم
    یعنی خاموش (پیش‌فرض نسخه‌ی مایکت: ورود با بازار خاموش). فقط وقتی
    درخواست از نسخه‌ی مایکت است خوانده می‌شود؛ مسیر بازار دست نمی‌خورد.
    """
    row = AppSetting.query.get("myket_bazaar_login_disabled")
    if row is None:
        return True
    return str(row.value).strip() == "1"


def _valid_store(body):
    """استور فرستاده‌شده در لاگین (bazaar/myket)؛ بقیه‌ی مقدارها نادیده
    گرفته می‌شوند تا اپ قدیمی یا مقدار اشتباه، ستون را خراب نکند."""
    store = (body or {}).get("store")
    return store if store in ("bazaar", "myket") else None


def _record_login_client(user, body):
    """نسخه و منبع آخرین ورود را ثبت می‌کند (فقط نمایش در ادمین).

    وب platform='web' می‌فرستد؛ اپ بازار/مایکت store را. مقدار
    نامعتبر یا نبودن فیلد (اپ قدیمی) چیزی را عوض نمی‌کند تا
    نسخه‌های قبلی دقیقاً مثل قبل وارد شوند.
    """
    version = _client_version_code(body)
    if version is not None and 1 <= version <= 10000:
        user.last_app_version_code = version
    platform = str((body or {}).get("platform") or "").strip().lower()
    if platform in ("web", "eitaa"):
        user.last_platform = platform
    else:
        store = _valid_store(body)
        if store:
            user.last_platform = store


def _default_image_model():
    """اولین مدل ویرایش تصویر فعال (رفتار فعلی، قبل از نقش‌های مدل)."""
    return (
        AppModel.query.filter_by(
            kind="image", capability="edit_image", is_active=True
        )
        .order_by(AppModel.id)
        .first()
    )


def _model_from_setting(key):
    """مدل تصویر از روی یک کلید app_settings؛ فقط ردیف موجود، فعال،
    kind=image و capability=edit_image قبول است، وگرنه None."""
    row = AppSetting.query.get(key)
    if row is None:
        return None
    try:
        mid = int(str(row.value).strip())
    except (TypeError, ValueError):
        return None
    m = AppModel.query.get(mid)
    if not m or m.kind != "image" or m.capability != "edit_image" or not m.is_active:
        return None
    return m


def _main_image_model():
    """مدل اصلی (پولی‌ها): تنظیم main_image_model_id، وگرنه رفتار فعلی."""
    return _model_from_setting("main_image_model_id") or _default_image_model()


def _gift_image_model():
    """مدل هدیه (هدیه‌ی ورود و رایگان): تنظیم gift_image_model_id،
    وگرنه مدل اصلی."""
    return _model_from_setting("gift_image_model_id") or _main_image_model()


ACCESS_TOKEN_DAYS = 30
REFRESH_TOKEN_DAYS = 180


def _token_for(user, v24_client=False):
    payload = {
        # PyJWT 2.8+ «sub» را فقط رشته می‌پذیرد؛ موقع خواندن به int برمی‌گردد.
        "sub": str(user.id),
    }
    if v24_client:
        # نسخه‌ی ۲۴/وب: توکن دسترسی ۳۰ روزه با claim ver=24 تا
        # require_auth فقط انقضای همین نسل را اعمال کند و توکن‌های
        # قدیمی (بدون exp یا حتی منقضی‌شده‌ی فعلی) مثل امروز قبول شوند.
        now = datetime.datetime.utcnow()
        payload["ver"] = 24
        payload["iat"] = now
        payload["exp"] = now + datetime.timedelta(days=ACCESS_TOKEN_DAYS)
    # مشتری قدیمی بدون app_version_code: بدون exp، دقیقاً مثل امروز.
    return jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm="HS256")


def _refresh_token_hash(raw):
    return hashlib.sha256(str(raw).encode("utf-8")).hexdigest()


def _issue_refresh_token(user):
    """توکن تازه‌سازی تصادفی تازه؛ فقط هش SHA256 و انقضای ۱۸۰ روزه
    روی کاربر می‌نشیند (commit با فراخواننده است). توکن قبلی با
    همین جایگزینی بی‌اعتبار می‌شود (چرخش)."""
    raw = secrets.token_urlsafe(48)
    user.refresh_token_hash = _refresh_token_hash(raw)
    user.refresh_token_expires_at = datetime.datetime.utcnow() + datetime.timedelta(
        days=REFRESH_TOKEN_DAYS
    )
    return raw


def _login_response(user, is_new, body):
    """پاسخ مشترک ورود OTP/بازار (افزایشی): token/is_new مثل قبل،
    به‌علاوه refresh_token و وضعیت پاکت هدیه و entry_gift_enabled."""
    refresh_token = _issue_refresh_token(user)
    db.session.commit()
    return jsonify(
        {
            "token": _token_for(user, _is_v24_client(body)),
            "is_new": is_new,
            "refresh_token": refresh_token,
            "welcome_packet": _welcome_packet_state(user),
            "entry_gift_enabled": _entry_gift_enabled(),
        }
    )


def _decode_user_token(tok):
    """payload توکن کاربر یا None؛ امضا همیشه بررسی می‌شود.

    انقضا فقط برای توکن‌های ver>=24 اعمال می‌شود: توکن قدیمی بدون
    exp و توکن‌های قدیمی منقضی‌شده‌ی فعلی همچنان قبول‌اند، توکن
    ادمین (admin) همیشه رد است.
    """
    try:
        data = jwt.decode(
            tok,
            current_app.config["SECRET_KEY"],
            algorithms=["HS256"],
            options={"verify_exp": False},
        )
    except Exception:
        return None
    if data.get("admin"):
        return None
    try:
        ver = int(data.get("ver") or 0)
    except (TypeError, ValueError):
        ver = 0
    if ver >= 24:
        exp = data.get("exp")
        if exp is not None:
            try:
                expired = float(exp) <= datetime.datetime.now(
                    datetime.timezone.utc
                ).timestamp()
            except (TypeError, ValueError):
                expired = True
            if expired:
                return None
    return data


def require_auth(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "unauthorized"}), 401
        data = _decode_user_token(auth[7:])
        if data is None:
            return jsonify({"error": "unauthorized"}), 401
        try:
            user_id = int(data["sub"])
        except Exception:
            return jsonify({"error": "unauthorized"}), 401
        user = AppUser.query.get(user_id)
        if not user or user.status != "active":
            return jsonify({"error": "unauthorized"}), 401
        g.user = user
        return f(*args, **kwargs)

    return wrapper


def _optional_user_id():
    """آیدی کاربر از توکن اگر معتبر باشد، وگرنه None (برای endpoint عمومی)."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    data = _decode_user_token(auth[7:])
    if data is None:
        return None
    try:
        return int(data["sub"])
    except Exception:
        return None


def _admin_jwt_ok(tok):
    """توکن JWT ادمین (صادرشده از لاگین یوزر/پسورد) معتبر است؟"""
    try:
        payload = jwt.decode(
            tok, current_app.config["SECRET_KEY"], algorithms=["HS256"]
        )
        return bool(payload.get("admin"))
    except Exception:
        return False


def require_admin(f):
    """ادمین خود اپ با توکن env (X-Admin-Token).

    تا وقتی APP_ADMIN_TOKEN ست نشده، همه‌ی ‎/admin بسته‌اند (fail-closed).
    """
    @wraps(f)
    def wrapper(*args, **kwargs):
        token = current_app.config.get("ADMIN_TOKEN") or ""
        if not token:
            return jsonify({"error": "admin not configured"}), 503
        tok = request.headers.get("X-Admin-Token", "")
        if tok and _admin_jwt_ok(tok):
            return f(*args, **kwargs)
        if tok != token:
            return jsonify({"error": "forbidden"}), 403
        return f(*args, **kwargs)

    return wrapper


# ---------------- auth ----------------


@auth_bp.post("/auth/otp/request")
def otp_request():
    body = request.json or {}
    mobile = body.get("mobile", "").strip()
    if not mobile:
        return jsonify({"error": "mobile required"}), 400
    # نسخه‌ی ۱۶: وقتی ورود با پیامک خاموش است، پیش از rate-limit و
    # ساخت OTP و هر تماس پیامکی، با 503 رد می‌شود (اپ کاربر را به
    # ورود با بازار هدایت می‌کند). این چکِ سراسری فقط برای بازار و
    # نسخه‌های قدیمیِ بدون استور است؛ درخواست مایکت از آن رد می‌شود و
    # فقط با دکمه‌ی خودش (myket_sms_login_disabled) کنترل می‌شود —
    # وگرنه خاموش کردن پیامک برای بازار، ورود با موبایل مایکت را هم
    # می‌بست.
    if _valid_store(body) != "myket" and _sms_login_disabled():
        return jsonify({"error": "sms_disabled"}), 503
    # v19 مایکت: شاخه‌ی جدا — فقط وقتی درخواست از نسخه‌ی مایکت است؛
    # چکِ سراسری بازار دست نمی‌خورد. (اپ استور را با درخواست می‌فرستد؛
    # نبودن آن یعنی مسیر قدیمی بازار.)
    if _valid_store(body) == "myket" and _myket_sms_login_disabled():
        return jsonify({"error": "sms_disabled"}), 503
    since = datetime.datetime.utcnow() - datetime.timedelta(hours=1)
    recent = (
        AppOtpCode.query.filter(
            AppOtpCode.mobile == mobile, AppOtpCode.created_at >= since
        ).count()
    )
    if recent >= OTP_MAX_PER_HOUR:
        return jsonify({"error": "too many requests"}), 429
    code = f"{random.randint(0, 999999):06d}"
    db.session.add(
        AppOtpCode(
            mobile=mobile,
            code_hash=generate_password_hash(code),
            expires_at=datetime.datetime.utcnow()
            + datetime.timedelta(minutes=OTP_TTL_MINUTES),
        )
    )
    db.session.commit()
    try:
        sms_svc.send_otp_sms(mobile, code)
    except Exception:
        return jsonify({"error": "sms failed"}), 502
    return jsonify({"ok": True})


@auth_bp.post("/auth/otp/verify")
def otp_verify():
    body = request.json or {}
    mobile, code = body.get("mobile", "").strip(), body.get("code", "")
    row = (
        AppOtpCode.query.filter_by(mobile=mobile)
        .order_by(AppOtpCode.id.desc())
        .first()
    )
    if (
        not row
        or row.attempts >= 5
        or row.expires_at < datetime.datetime.utcnow()
        or not check_password_hash(row.code_hash, code)
    ):
        if row:
            row.attempts += 1
            db.session.commit()
        return jsonify({"error": "invalid code"}), 401
    user = AppUser.query.filter_by(mobile=mobile).first()
    is_new = user is None
    if user is None:
        # هدیه‌ی ورود فقط وقتی تنظیم روشن است؛ خاموش یعنی کاربر جدید
        # هیچ هدیه‌ای نمی‌گیرد. کاربران قبلی دست نمی‌خورند.
        # صدا: اپ هیچ قابلیت صوتی ندارد (صفر تولید صوتی تا امروز) —
        # هدیه‌ی صدا داده‌ی مرده بود؛ از نسخه‌ی ۱۰، کاربر جدید همیشه
        # free_voice_credits=0 می‌گیرد، مستقل از تنظیم هدیه.
        gift = _entry_gift_enabled()
        user = AppUser(
            mobile=mobile,
            free_image_credits=1 if gift else 0,
            free_voice_credits=0,
            store=_valid_store(body),
            welcome_packet_eligible=_welcome_eligible_for_new_user(body),
        )
        db.session.add(user)
    else:
        store = _valid_store(body)
        if store:
            user.store = store
    _record_login_client(user, body)
    user.last_login_at = datetime.datetime.utcnow()
    return _login_response(user, is_new, body)


@auth_bp.post("/auth/bazaar")
def bazaar_login():
    """ورود با بازار (نسخه‌ی ۱۳، جریان native درون‌اپی).

    ورودی فقط account_id است که اپ از کتابخانه‌ی CafeBazaarAuth می‌گیرد.
    تایید سمت سرور ندارد (پذیرفته‌شده طبق طرح: account_id از اپ واقعی
    بازار روی گوشی می‌آید و عمومی نیست). کاربر جدید با mobile خالی و
    همان هدیه‌ی ورود OTP ساخته می‌شود. OTP دست نمی‌خورد؛ نسخه‌های قدیمی
    مثل قبل با OTP وارد می‌شوند.
    """
    body = request.json or {}
    account_id = body.get("account_id")
    account_id = account_id.strip() if isinstance(account_id, str) else ""
    if not account_id:
        return jsonify({"error": "account_id required"}), 400
    # v19 مایکت: شاخه‌ی جدا — ورود با بازار در نسخه‌ی مایکت به‌تنظیم
    # خودش بستگی دارد؛ مسیر بازار دست نمی‌خورد. (اپ استور را با درخواست
    # می‌فرستد؛ نبودن آن یعنی مسیر قدیمی بازار.)
    if _valid_store(body) == "myket" and _myket_bazaar_login_disabled():
        return jsonify({"error": "bazaar_login_disabled"}), 403
    user = AppUser.query.filter_by(bazaar_account_id=account_id).first()
    is_new = user is None
    if user is None:
        gift = _entry_gift_enabled()
        user = AppUser(
            bazaar_account_id=account_id,
            mobile=None,
            free_image_credits=1 if gift else 0,
            free_voice_credits=0,
            store=_valid_store(body),
            welcome_packet_eligible=_welcome_eligible_for_new_user(body),
        )
        db.session.add(user)
    else:
        store = _valid_store(body)
        if store:
            user.store = store
    _record_login_client(user, body)
    user.last_login_at = datetime.datetime.utcnow()
    return _login_response(user, is_new, body)




@auth_bp.post("/auth/eitaa")
def eitaa_login():
    """ورود خودکار برنامک ایتا با Init Data امضاشده (بدون موبایل)."""
    token = current_app.config.get("EITAA_PROGRAM_TOKEN") or ""
    if not token:
        return jsonify({"error": "eitaa not configured"}), 503
    body = request.json or {}
    max_age = current_app.config.get("EITAA_INITDATA_MAX_AGE_SECONDS") or 3600
    validated = eitaa_svc.validate_init_data(body.get("init_data"), token, max_age)
    if validated is None:
        return jsonify({"error": "invalid init data"}), 401
    eitaa_user = validated["user"]
    eitaa_id = str(eitaa_user["id"])
    login_body = {"platform": "eitaa", "app_version_code": 24}
    user = AppUser.query.filter_by(eitaa_user_id=eitaa_id).first()
    is_new = user is None
    if user is None:
        gift = _entry_gift_enabled()
        name = " ".join(
            str(eitaa_user.get(k) or "").strip()
            for k in ("first_name", "last_name")
        ).strip()[:100] or None
        user = AppUser(
            eitaa_user_id=eitaa_id,
            mobile=None,
            name=name,
            free_image_credits=1 if gift else 0,
            free_voice_credits=0,
            store="eitaa",
            welcome_packet_eligible=_welcome_eligible_for_new_user(login_body),
        )
        db.session.add(user)
    _record_login_client(user, login_body)
    user.last_login_at = datetime.datetime.utcnow()
    try:
        return _login_response(user, is_new, login_body)
    except IntegrityError:
        db.session.rollback()
        user = AppUser.query.filter_by(eitaa_user_id=eitaa_id).first()
        if user is None:
            return jsonify({"error": "login failed"}), 500
        user.last_login_at = datetime.datetime.utcnow()
        return _login_response(user, False, login_body)


@auth_bp.post("/auth/bazaar/link")
@require_auth
def bazaar_link():
    """اتصال حساب بازار به کاربرِ از قبل واردشده (بدون پیامک).

    اپ در اولین اجرای نسخه‌ی ۱۳ با توکن فعلی کاربر، account_id بازار
    گوشی را به حساب موبایلی او وصل می‌کند تا حساب قدیمی (با سکه‌هایش)
    حفظ شود. اگر این account_id به کاربر دیگری وصل باشد، 409.
    """
    body = request.json or {}
    account_id = body.get("account_id")
    account_id = account_id.strip() if isinstance(account_id, str) else ""
    if not account_id:
        return jsonify({"error": "account_id required"}), 400
    other = AppUser.query.filter_by(bazaar_account_id=account_id).first()
    if other is not None and other.id != g.user.id:
        return jsonify({"error": "already linked"}), 409
    g.user.bazaar_account_id = account_id
    store = _valid_store(body)
    if store:
        g.user.store = store
    db.session.commit()
    return jsonify({"ok": True})


@auth_bp.get("/auth/me")
@require_auth
def me():
    # فقط موبایل ماسک‌شده (مثل «0905 *** *197» رقیب) — خود شماره
    # هیچ‌وقت به اپ برنمی‌گردد.
    m = g.user.mobile or ""
    if len(m) >= 7:
        masked = f"{m[:4]} *** *{m[-3:]}"
    elif len(m) >= 3:
        masked = f"{m[:1]}***{m[-2:]}"
    else:
        masked = "***"
    return jsonify(
        {
            "mobile_masked": masked,
            # نسخه‌ی ۲۴ (افزایشی): وضعیت پاکت هدیه + موجودی سکه و
            # اعتبار عکس رایگان؛ کلیدهای قبلی سر جایشان‌اند.
            "welcome_packet": _welcome_packet_state(g.user),
            "balance": coins_svc.get_balance(g.user),
            "free_image_credits": g.user.free_image_credits,
            "entry_gift_enabled": _entry_gift_enabled(),
        }
    )


@auth_bp.post("/auth/refresh")
def auth_refresh():
    """تازه‌سازی توکن (نسخه‌ی ۲۴): refresh معتبر و منقضی‌نشده →
    توکن دسترسی تازه (ver=24، ‏۳۰ روزه) + refresh چرخشی تازه.
    توکن قبلی با چرخش بی‌اعتبار می‌شود؛ UPDATE مشروط روی هش قبلی
    جلوی برنده‌شدن دو تازه‌سازی هم‌زمان با یک توکن را می‌گیرد."""
    body = request.json or {}
    raw = body.get("refresh_token")
    if not isinstance(raw, str) or not raw.strip():
        return jsonify({"error": "refresh_token required"}), 400
    old_hash = _refresh_token_hash(raw.strip())
    user = AppUser.query.filter_by(refresh_token_hash=old_hash).first()
    now = datetime.datetime.utcnow()
    if (
        user is None
        or user.status != "active"
        or user.refresh_token_expires_at is None
        or user.refresh_token_expires_at <= now
    ):
        return jsonify({"error": "invalid_refresh_token"}), 401
    new_raw = secrets.token_urlsafe(48)
    rows = (
        AppUser.query.filter(
            AppUser.id == user.id,
            AppUser.refresh_token_hash == old_hash,
        ).update(
            {
                AppUser.refresh_token_hash: _refresh_token_hash(new_raw),
                AppUser.refresh_token_expires_at: now
                + datetime.timedelta(days=REFRESH_TOKEN_DAYS),
            },
            synchronize_session=False,
        )
    )
    if not rows:
        db.session.rollback()
        return jsonify({"error": "invalid_refresh_token"}), 401
    db.session.commit()
    db.session.expire(user)
    return jsonify(
        {
            "token": _token_for(user, v24_client=True),
            "refresh_token": new_raw,
            "is_new": False,
            "welcome_packet": _welcome_packet_state(user),
            "entry_gift_enabled": _entry_gift_enabled(),
        }
    )


@auth_bp.post("/me/welcome-packet/claim")
@require_auth
def claim_welcome_packet():
    """گرفتن پاکت هدیه‌ی خوش‌آمد (نسخه‌ی ۲۴)؛ دقیقاً یک بار.

    فقط eligible و گرفته‌نشده، وقتی تنظیم فعال و سکه مثبت است.
    claimed_at با UPDATE مشروط اتمیک ست می‌شود و سکه با همان
    مکانیزم دفتر سکه (credit_coins؛ reason='gift' و
    ref_type='welcome_gift') در همان تراکنش شارژ می‌شود؛ شکست هر
    کدام یعنی هیچ سکه‌ای و claimed_at خالی می‌ماند. غیرفعال/صفر/
    گرفته‌شده/نامشمول خطای روشن می‌گیرد و سکه‌ای نمی‌دهد؛
    دوباره فعال‌شدن برای گرفته‌نشده کار می‌کند.
    """
    user = g.user
    if user.welcome_packet_claimed_at is not None:
        return (
            jsonify(
                {
                    "error": "welcome_packet_already_claimed",
                    "message": "پاکت هدیه قبلاً گرفته شده است.",
                }
            ),
            409,
        )
    if not user.welcome_packet_eligible:
        return (
            jsonify(
                {
                    "error": "welcome_packet_not_eligible",
                    "message": "این حساب شامل پاکت هدیه نمی‌شود.",
                }
            ),
            403,
        )
    if not _welcome_packet_setting_enabled():
        return (
            jsonify(
                {
                    "error": "welcome_packet_disabled",
                    "message": "پاکت هدیه در حال حاضر فعال نیست.",
                }
            ),
            403,
        )
    coins = _welcome_packet_coins()
    if coins <= 0:
        return (
            jsonify(
                {
                    "error": "welcome_packet_not_configured",
                    "message": "تعداد سکه‌ی پاکت هدیه تنظیم نشده است.",
                }
            ),
            403,
        )
    now = datetime.datetime.utcnow()
    rows = (
        AppUser.query.filter(
            AppUser.id == user.id,
            AppUser.welcome_packet_eligible == True,  # noqa: E712
            AppUser.welcome_packet_claimed_at.is_(None),
        ).update(
            {AppUser.welcome_packet_claimed_at: now},
            synchronize_session=False,
        )
    )
    if not rows:
        db.session.rollback()
        return (
            jsonify(
                {
                    "error": "welcome_packet_already_claimed",
                    "message": "پاکت هدیه قبلاً گرفته شده است.",
                }
            ),
            409,
        )
    try:
        coins_svc.credit_coins(
            user, coins, reason="gift", ref_type="welcome_gift", commit=False
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    db.session.expire_all()
    user = AppUser.query.get(user.id)
    return jsonify(
        {
            "ok": True,
            "coins": coins,
            "balance": coins_svc.get_balance(user),
            "welcome_packet": _welcome_packet_state(user),
        }
    )


# ---------------- content ----------------


@content_bp.get("/categories")
def list_categories():
    cats = (
        AppCategory.query.filter_by(is_active=True)
        .order_by(AppCategory.sort_order)
        .all()
    )
    if _is_eitaa_client():
        cats = [c for c in cats if c.name not in EITAA_HIDDEN_CATEGORY_NAMES]
    return jsonify(
        [
            {
                "id": c.id,
                "name": c.name,
                "slug": c.slug,
                # v23 (افزایشی): خالی یعنی اپ آیکون داخلی slug را نشان دهد.
                "icon_url": c.icon_url,
            }
            for c in cats
        ]
    )


@content_bp.get("/worlds")
def list_worlds():
    worlds = (
        AppWorld.query.filter_by(is_active=True)
        .order_by(AppWorld.is_featured.desc(), AppWorld.sort_order.desc())
        .all()
    )
    if _is_eitaa_client():
        cats = {c.id: c.name for c in AppCategory.query.all()}
        worlds = [
            w for w in worlds
            if not _eitaa_hidden_world(w, cats.get(w.category_id))
        ]
    # پرچم‌های تازه (نسخه‌ی ۱۰، افزایشی): نبودن ردیف یعنی خودکار.
    fresh = {o.world_id: o.action for o in AppFreshOverride.query.all()}
    return jsonify(
        [
            {
                "id": w.id,
                "name": w.name,
                "slug": w.slug,
                "category_id": w.category_id,
                "sample_image_url": w.sample_image_url,
                "coin_price": w.coin_price,
                "is_featured": bool(w.is_featured),
                "is_instagram_trend": bool(w.is_instagram_trend),
                "is_iranian_trend": bool(w.is_iranian_trend),
                "is_sport_trend": bool(w.is_sport_trend),
                "is_seasonal_trend": bool(w.is_seasonal_trend),
                "is_fresh_pinned": fresh.get(w.id) == "pin",
                "is_fresh_hidden": fresh.get(w.id) == "hide",
                "created_at": w.created_at.isoformat() if w.created_at else None,
            }
            for w in worlds
        ]
    )


# ---------------- device tokens + announcements ----------------
# ثبت توکن FCM دستگاه (برای پوش) و اطلاعیه‌های درون‌برنامه‌ای
# (عمومی، مثل /worlds: کاربر لاگین‌نکرده هم آن‌ها را می‌بیند).


def _device_client_fields(body):
    """نسخه و استور فرستاده‌شده در ثبت توکن/فعالیت (نسخه‌ی ۲۵).

    اپ در هر اجرا app_version_code و store (bazaar/myket) می‌فرستد؛
    وب platform='web' (و ایتا 'eitaa'). مقدار نامعتبر یا نبودن فیلد
    (اپ قدیمی) None می‌شود تا مقدار قبلی خراب نشود.
    """
    version = _client_version_code(body)
    if version is None or not 1 <= version <= 10000:
        version = None
    store = _valid_store(body)
    if store is None:
        platform = str((body or {}).get("platform") or "").strip().lower()
        if platform in ("bazaar", "myket", "web", "eitaa"):
            store = platform
    return version, store


@content_bp.post("/device-tokens/register")
@require_auth
def register_device_token():
    body = request.json or {}
    token = body.get("token") or ""
    if not isinstance(token, str) or not token.strip():
        return jsonify({"error": "token required"}), 400
    token = token.strip()
    platform = body.get("platform") or "android"
    if not isinstance(platform, str):
        platform = "android"
    platform = platform.strip().lower()[:16] or "android"
    # نسخه‌ی ۲۵: نسخه/استور هر اجرا روی ردیف توکن و روی کاربر تازه
    # می‌شود تا ادمین کنار «آخرین فعالیت» نسخه و بازار/مایکت را
    # ببیند؛ اپ قدیمی که نمی‌فرستد مثل قبل ثبت می‌شود.
    version, store = _device_client_fields(body)
    _record_login_client(g.user, body)
    # ثبت اتمی توکن: درج مستقیم؛ اگر توکن از قبل هست، همان ردیف به‌روز
    # می‌شود. بررسیِ «اول بپرس بعد درج کن» مسابقه داشت: دو درخواست
    # هم‌زمان هر دو «نیست» می‌دیدند و هر دو INSERT می‌زدند → خطای 1062
    # روی uq_device_token (۵۲ بار از ۲۰۲۶-۱۲-۰۱). این‌جا بازنده‌ی مسابقه
    # IntegrityError می‌گیرد، سشن را rollback می‌کند و ردیف موجود را
    # به‌روز می‌کند؛ اگر برنده هنوز کامیت نکرده باشد، درج دوباره
    # امتحان می‌شود (حداکثر ۳ بار).
    for _attempt in range(3):
        try:
            db.session.add(
                AppDeviceToken(
                    user_id=g.user.id,
                    token=token,
                    platform=platform,
                    app_version_code=version,
                    store=store,
                )
            )
            db.session.commit()
            return jsonify({"ok": True})
        except IntegrityError:
            db.session.rollback()
        row = AppDeviceToken.query.filter_by(token=token).first()
        if row is not None:
            # upsert بر اساس توکن: مالک و زمان به‌روزرسانی تازه می‌شود
            # (حتی اگر همان کاربر دوباره ثبت کند).
            row.user_id = g.user.id
            row.platform = platform
            # فقط مقدار معتبر تازه جای قبلی را می‌گیرد؛ ثبت دوباره‌ی
            # اپ قدیمی بدون نسخه/استور، مقدار ثبت‌شده را پاک نمی‌کند.
            if version is not None:
                row.app_version_code = version
            if store is not None:
                row.store = store
            # rollback مسابقه‌ی درج، تازه‌سازی کاربر را هم برگردانده بود.
            _record_login_client(g.user, body)
            row.updated_at = datetime.datetime.utcnow()
            db.session.commit()
            return jsonify({"ok": True})
    return jsonify({"error": "try again"}), 409


@content_bp.post("/activity")
@require_auth
def record_activity():
    """ثبت فعالیت سبک وب (نسخه‌ی ۲۵): ردیف «وب» در نشست‌های ادمین.

    وب توکن پوش ندارد، پس یک ردیف مصنوعی یکتا به‌ازای هر کاربر
    (token='web:<user_id>'، platform='web') در app_device_tokens
    به‌روز می‌شود تا «آخرین فعالیت» وب هم کنار نسخه/منبع دیده شود.
    این ردیف از ارسال پوش کنار گذاشته می‌شود (worker). ایتا هم با
    platform='eitaa' ردیف خودش را دارد. اپ این مسیر را لازم ندارد
    (ثبت توکنش همین کار را می‌کند) و اپ قدیمی دست نمی‌خورد.
    """
    body = request.json or {}
    version, store = _device_client_fields(body)
    platform = str(body.get("platform") or "").strip().lower()
    if platform not in ("web", "eitaa"):
        platform = store if store in ("web", "eitaa") else "web"
    _record_login_client(
        g.user, {**body, "platform": platform, "store": store}
    )
    token = f"{platform}:{g.user.id}"
    for _attempt in range(3):
        row = AppDeviceToken.query.filter_by(token=token).first()
        if row is not None:
            row.user_id = g.user.id
            row.platform = platform
            row.store = platform
            if version is not None:
                row.app_version_code = version
            _record_login_client(
                g.user, {**body, "platform": platform, "store": store}
            )
            row.updated_at = datetime.datetime.utcnow()
            db.session.commit()
            return jsonify({"ok": True})
        try:
            db.session.add(
                AppDeviceToken(
                    user_id=g.user.id,
                    token=token,
                    platform=platform,
                    app_version_code=version,
                    store=platform,
                )
            )
            db.session.commit()
            return jsonify({"ok": True})
        except IntegrityError:
            db.session.rollback()
    return jsonify({"error": "try again"}), 409


@content_bp.get("/announcements")
def list_announcements_public():
    uid = _optional_user_id()
    rows = (
        AppAnnouncement.query.filter_by(active=True)
        .filter(
            db.or_(
                AppAnnouncement.target_user_id.is_(None),
                AppAnnouncement.target_user_id == uid,
            )
        )
        .order_by(AppAnnouncement.id.desc())
        .all()
    )
    return jsonify([_announcement_public(a) for a in rows])


def _announcement_public(a):
    return {
        "id": a.id,
        "title": a.title,
        "body": a.body,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def _announcement_admin(a):
    return {
        **_announcement_public(a),
        "active": bool(a.active),
        "target_user_id": a.target_user_id,
    }


# ---------------- favorites ----------------
# قلب روی دنیاها (مثل رقیب): لیست، افزودن (idempotent)، حذف.


@content_bp.get("/favorites")
@require_auth
def list_favorites():
    rows = (
        AppFavorite.query.filter_by(user_id=g.user.id)
        .order_by(AppFavorite.id.desc())
        .all()
    )
    if not rows:
        return jsonify([])
    worlds = {
        w.id: w
        for w in AppWorld.query.filter(
            AppWorld.id.in_([r.world_id for r in rows]), AppWorld.is_active.is_(True)
        ).all()
    }
    return jsonify(
        [
            {
                "id": w.id,
                "name": w.name,
                "slug": w.slug,
                "category_id": w.category_id,
                "sample_image_url": w.sample_image_url,
                "coin_price": w.coin_price,
                "is_featured": bool(w.is_featured),
                "is_instagram_trend": bool(w.is_instagram_trend),
                "is_iranian_trend": bool(w.is_iranian_trend),
                "is_sport_trend": bool(w.is_sport_trend),
                "is_seasonal_trend": bool(w.is_seasonal_trend),
                "created_at": w.created_at.isoformat() if w.created_at else None,
            }
            for r in rows
            if (w := worlds.get(r.world_id)) is not None
        ]
    )


@content_bp.post("/favorites")
@require_auth
def add_favorite():
    world = AppWorld.query.get((request.json or {}).get("world_id"))
    if not world or not world.is_active:
        return jsonify({"error": "world not found"}), 404
    fav = AppFavorite.query.filter_by(
        user_id=g.user.id, world_id=world.id
    ).first()
    if fav is None:
        db.session.add(AppFavorite(user_id=g.user.id, world_id=world.id))
        db.session.commit()
    return jsonify({"ok": True, "world_id": world.id}), 201


@content_bp.delete("/favorites/<int:world_id>")
@require_auth
def remove_favorite(world_id):
    fav = AppFavorite.query.filter_by(
        user_id=g.user.id, world_id=world_id
    ).first()
    if fav is not None:
        db.session.delete(fav)
        db.session.commit()
    return jsonify({"ok": True})


# ---------------- image likes ----------------
# قلب روی خروجی‌های تصویر (مثل favorites ولی روی generation):
# لیست، افزودن (idempotent)، حذف (idempotent). افزودن/حذف برای
# generation خود کاربر یا منتشرشده در گالری عمومی مجاز است (لایک
# نشان‌کردن است و عکس عمومی از قبل برای همه قابل دیدن است)؛
# generation ناموجود همچنان 404 می‌گیرد.




@content_bp.get("/image-likes")
@require_auth
def list_image_likes():
    rows = (
        AppImageLike.query.filter_by(user_id=g.user.id)
        .order_by(AppImageLike.id.desc())
        .all()
    )
    if not rows:
        return jsonify([])
    gens = {
        gen.id: gen
        for gen in AppGeneration.query.filter(
            AppGeneration.id.in_([r.generation_id for r in rows]),
            AppGeneration.output_url.isnot(None),
        ).all()
    }
    worlds = {
        w.id: w
        for w in AppWorld.query.filter(
            AppWorld.id.in_(
                [gen.world_id for gen in gens.values() if gen.world_id]
            )
        ).all()
    }
    out = []
    for r in rows:
        gen = gens.get(r.generation_id)
        if gen is None:
            continue
        # ردیف‌های مرده پنهان می‌شوند: خروجی‌ای که فایلش روی دیسک نیست
        # (حذف‌شده) در تب پسندیده‌ها نشان داده نمی‌شود. فقط دیسک لوکال.
        if (
            not current_app.config.get("S3_ENDPOINT")
            and not _upload_file_exists(gen.output_url)
        ):
            continue
        out.append(
            {
                "id": gen.id,
                "output_url": gen.output_url,
                "world_name": (
                    worlds[gen.world_id].name
                    if gen.world_id in worlds
                    else None
                ),
                "world_id": gen.world_id,
                "created_at": (
                    gen.created_at.isoformat() if gen.created_at else None
                ),
                # نسخه‌ی ۱۰، افزایشی: تاریخ شمسی برای زیرنویس گالری.
                "created_at_fa": _fa_dt(gen.created_at),
                "status": gen.status,
            }
        )
    return jsonify(out[:50])


@content_bp.post("/image-likes")
@require_auth
def add_image_like():
    gen = AppGeneration.query.get((request.json or {}).get("generation_id"))
    # قلب فقط مال تصاویر خود کاربر است: افزودن لایک برای نسل دیگری ۴۰۴.
    if not gen or gen.user_id != g.user.id:
        return jsonify({"error": "generation not found"}), 404
    like = AppImageLike.query.filter_by(
        user_id=g.user.id, generation_id=gen.id
    ).first()
    if like is None:
        db.session.add(AppImageLike(user_id=g.user.id, generation_id=gen.id))
        db.session.commit()
    return jsonify({"ok": True, "generation_id": gen.id})


@content_bp.delete("/image-likes/<int:generation_id>")
@require_auth
def remove_image_like(generation_id):
    gen = AppGeneration.query.get(generation_id)
    if not gen:
        return jsonify({"error": "generation not found"}), 404
    # حذف لایک به مالک نسل وابسته نیست تا هیچ قلبی گیر نکند؛
    # ردیف لایکِ خودِ فراخواننده حذف می‌شود (بدون ردیف هم ok برمی‌گردد).
    like = AppImageLike.query.filter_by(
        user_id=g.user.id, generation_id=generation_id
    ).first()
    if like is not None:
        db.session.delete(like)
        db.session.commit()
    return jsonify({"ok": True})


@content_bp.get("/singers")
def list_singers():
    singers = (
        AppSinger.query.filter_by(is_active=True)
        .order_by(AppSinger.sort_order)
        .all()
    )
    return jsonify(
        [
            {
                "id": s.id,
                "name": s.name,
                "photo_url": s.photo_url,
                "sample_audio_url": s.sample_audio_url,
                "coin_price": s.coin_price,
            }
            for s in singers
        ]
    )


# ---------------- generations ----------------


@generations_bp.post("/generations")
@require_auth
def create_generation():
    body = request.json or {}
    kind = body.get("kind")
    if kind not in ("image", "voice"):
        return jsonify({"error": "kind must be image or voice"}), 400
    world = singer = model = None
    input_urls = []
    if kind == "image":
        world = AppWorld.query.get(body.get("world_id"))
        if not world or not world.is_active:
            return jsonify({"error": "world not found"}), 404
        if getattr(g.user, "eitaa_user_id", None) and _eitaa_hidden_world(
            world,
            (AppCategory.query.get(world.category_id).name
             if world.category_id and AppCategory.query.get(world.category_id)
             else None),
        ):
            return jsonify({"error": "این دنیا در برنامک ایتا در دسترس نیست."}), 403
        # نسخه‌ی ۲۵ (بازسازی): دنیاها هم تا ۴ عکس ورودی می‌گیرند.
        # input_url قدیمی همچنان یک عکس است و input_urls قرارداد تازه؛
        # هر دو با هم بیایند input_urls ملاک است. خطا پیش از رزرو است.
        input_urls, input_error = _parse_input_urls(
            body, _max_input_photos(_world_multi_photo_enabled())
        )
        if input_error:
            return jsonify({"error": input_error}), 400
        if not input_urls:
            return jsonify({"error": "input_url required"}), 400
        # مدل اصلی (پولی‌ها): نقش مدل از تنظیمات، وگرنه همان یک مدل
        # ویرایش فعال (تصمیم مالک، 2026-10-27)؛ دنیا مدل خودش را ندارد.
        model = _main_image_model()
        if model is not None and model.kind != "image":
            return jsonify({"error": "model kind mismatch"}), 409
        # تعرفه‌ی دنیا اگر ست شده، وگرنه تعرفه‌ی پیش‌فرض (۵ سکه).
        cost = (
            world.coin_price
            if world.coin_price and world.coin_price > 0
            else _default_image_coins()
        )
    else:
        singer = AppSinger.query.get(body.get("singer_id"))
        if not singer or not singer.is_active:
            return jsonify({"error": "singer not found"}), 404
        model = AppModel.query.get(singer.voice_model_id)
        cost = singer.coin_price
    if not model or not model.is_active:
        return jsonify({"error": "model not active"}), 409
    gen = AppGeneration(
        user_id=g.user.id,
        kind=kind,
        world_id=world.id if world else None,
        singer_id=singer.id if singer else None,
        model_id=model.id,
        input_url=input_urls[0] if input_urls else body.get("input_url"),
        # فقط چندعکسی ستون JSON را پر می‌کند؛ تک‌عکس مثل قبل NULL.
        input_urls_json=input_urls if len(input_urls) > 1 else None,
        coin_cost=cost,
    )
    db.session.add(gen)
    db.session.commit()
    # رزرو اتمیک موقع ثبت (به‌جای چک خالی can_afford): بدون رزرو، دو job
    # هم‌زمان با یک اعتبار/موجودی قبول می‌شدند و هر دو تحویل می‌گرفتند.
    # charged=True یعنی پرداخت رزرو شده است، نه تحویل‌شده.
    source = coins_svc.reserve_for_generation(g.user, kind, cost, gen.id)
    if source is None:
        db.session.delete(gen)
        db.session.commit()
        return jsonify({"error": "insufficient coins"}), 402
    gen.charged = True
    if kind == "image":
        # مسیریابی مدل بر اساس منبع پرداخت: هدیه/رایگان → مدل هدیه،
        # سکه → مدل اصلی. worker همان gen.model_id را می‌خواند.
        role_model = (
            _gift_image_model()
            if source in ("gift", "free")
            else _main_image_model()
        )
        if role_model is not None:
            gen.model_id = role_model.id
    db.session.commit()
    # صف: worker با send_task برمی‌دارد (نام تسک در worker.py).
    # صف پولی/رایگان جدا است (رفع ۲۰۲۶-۱۱-۳۰): منبع رزرو صف را می‌سازد.
    from .worker import celery_app, queue_for_source

    task = (
        "app.worker.process_image_job"
        if kind == "image"
        else "app.worker.process_voice_job"
    )
    celery_app.send_task(task, args=[gen.id], queue=queue_for_source(source))
    return jsonify({"id": gen.id, "status": gen.status}), 201


def _refund_and_drop_generation(gen, reserved):
    """برگرداندن رزرو + حذف ردیف نسلِ هرگز صف‌نرفته (جبران خطا در
    with_image؛ best-effort تا خطای اصلی پنهان نشود).

    reserved=True یعنی reserve_for_generation قبلاً مصرف کرده است
    (سکه یا اعتبار هدیه)؛ پرچم charged در حافظه True می‌شود چون
    شاید commitِ ست‌کردنش ناموفق بوده و refund_reservation بدون
    force فقط وقتی پرچمِ دیتابیس True باشد جبران می‌کند. force=True
    این‌جا امن است: ردیف چند ثانیه‌ای است، هرگز صف نرفته (send_task
    فقط در مسیر موفق می‌آید) و بلافاصله حذف می‌شود، پس هیچ مسیر
    هم‌روندی (ورکر/سوئیپر) نمی‌تواند همان رزرو را برگرداند.
    """
    if reserved:
        try:
            user = AppUser.query.get(gen.user_id)
            if user is not None:
                gen.charged = True
                coins_svc.refund_reservation(user, gen, force=True)
        except Exception:
            db.session.rollback()
    try:
        db.session.delete(gen)
        db.session.commit()
    except Exception:
        db.session.rollback()


@generations_bp.post("/generations/with_image")
@require_auth
def create_generation_with_image():
    """آپلود + ساخت نسل در یک درخواست (نسخه‌ی ۱۸؛ رفع یتیم‌های ورودی).

    آینه‌ی POST /generations + POST /uploads: اعتبارسنجی دنیا، سقف
    ۲۰MB، تبدیل HEIC→JPEG، بعد رزرو (402 پیش از هر ذخیره‌ی فایل)،
    بعد store، بعد ساخت ردیفِ وصل به فایل. /uploads دست نمی‌خورد
    (اپ‌های قدیمی همان دو مرحله را دارند). خطای DB بعد از store،
    فایلِ تازه‌ذخیره‌شده را در همین درخواست پاک می‌کند + رزرو
    برمی‌گردد + ردیف حذف می‌شود. هیچ نوع خطای تازه‌ای به کاربر
    نشان داده نمی‌شود (همان 400/402/404/409 قبلی + 500 داخلی).

    نسخه‌ی ۲۵ (بازسازی): تا ۴ فایل با نام file (یا image برای
    سازگاری) در یک درخواست؛ تک‌فایل اپ/وب قبلی دقیقاً مثل قبل.
    همه‌ی فایل‌ها پیش از رزرو اعتبارسنجی می‌شوند و خطای ذخیره‌ی
    هر کدام، فایل‌های تازه‌ی همین درخواست را پاک و رزرو را برمی‌گرداند.
    """
    uploaded_files = [
        f for f in (
            request.files.getlist("file") + request.files.getlist("image")
        ) if f and f.filename
    ]
    if not uploaded_files:
        return jsonify({"error": "file required"}), 400
    try:
        world_id = int(request.form.get("world_id") or 0)
    except (TypeError, ValueError):
        world_id = 0
    world = AppWorld.query.get(world_id) if world_id else None
    if not world or not world.is_active:
        return jsonify({"error": "world not found"}), 404
    if getattr(g.user, "eitaa_user_id", None) and _eitaa_hidden_world(
        world,
        (AppCategory.query.get(world.category_id).name
         if world.category_id and AppCategory.query.get(world.category_id)
         else None),
    ):
        return jsonify({"error": "این دنیا در برنامک ایتا در دسترس نیست."}), 403
    max_photos = _max_input_photos(_world_multi_photo_enabled())
    if len(uploaded_files) > max_photos:
        return jsonify({
            "error": (
                "فقط یک عکس می‌توانی بدهی."
                if max_photos == 1
                else "حداکثر ۴ عکس می‌توانی بدهی."
            )
        }), 400
    from .services import storage as storage_svc

    prepared_files = []
    for f in uploaded_files:
        raw = f.read()
        if len(raw) > MAX_UPLOAD_BYTES:
            return jsonify({"error": "file too large"}), 400
        filename = f.filename or "upload.bin"
        if _is_heif(raw):
            # همان تبدیل /uploads (آیفون HEIC می‌فرستد).
            try:
                import io as _io

                from PIL import Image, ImageOps
                import pillow_heif

                pillow_heif.register_heif_opener()
                img = ImageOps.exif_transpose(
                    Image.open(_io.BytesIO(raw))
                ).convert("RGB")
                buf = _io.BytesIO()
                img.save(buf, format="JPEG", quality=90)
                raw = buf.getvalue()
                filename = os.path.splitext(filename)[0] + ".jpg"
            except Exception:
                return jsonify({"error": "heic conversion failed"}), 400
        # عکس ناقص/خراب همین‌جا، پیش از ساخت ردیف و رزرو سکه، یا سالم
        # شود یا رد شود (نسل‌های truncated ورکر: ۵۸ مورد تا ۲۰۲۶-۱۲-۲۶).
        validated = _validate_or_repair_image(raw, filename)
        if validated is None:
            return jsonify({"error": CORRUPT_IMAGE_ERROR}), 400
        raw, filename = validated
        # عکس کجِ برچسب‌دار (EXIF Orientation) همین‌جا صاف شود تا مدل
        # ورودی کج نگیرد؛ بقیه دست‌نخورده عبور می‌کنند.
        raw, filename = _normalize_orientation(raw, filename)
        prepared_files.append((raw, filename))
    model = _main_image_model()
    if not model or not model.is_active:
        return jsonify({"error": "model not active"}), 409
    cost = (
        world.coin_price
        if world.coin_price and world.coin_price > 0
        else _default_image_coins()
    )
    gen = AppGeneration(
        user_id=g.user.id,
        kind="image",
        world_id=world.id,
        model_id=model.id,
        input_url=None,
        coin_cost=cost,
    )
    db.session.add(gen)
    db.session.commit()
    # رزرو اتمیک پیش از ذخیره‌ی فایل (مثل create_generation): اگر
    # 402 شود، هنوز هیچ فایلی ذخیره نشده است.
    source = coins_svc.reserve_for_generation(g.user, "image", cost, gen.id)
    if source is None:
        db.session.delete(gen)
        db.session.commit()
        return jsonify({"error": "insufficient coins"}), 402
    gen.charged = True
    role_model = (
        _gift_image_model()
        if source in ("gift", "free")
        else _main_image_model()
    )
    if role_model is not None:
        gen.model_id = role_model.id
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        _refund_and_drop_generation(gen, reserved=True)
        return jsonify({"error": "failed to create generation"}), 500
    stored_urls = []
    try:
        for raw, filename in prepared_files:
            stored_urls.append(storage_svc.upload_bytes(raw, filename))
    except Exception:
        db.session.rollback()
        for stored_url in stored_urls:
            try:
                storage_svc.delete_url(stored_url)
            except Exception:
                pass
        _refund_and_drop_generation(gen, reserved=True)
        return jsonify({"error": "failed to store image"}), 500
    gen.input_url = stored_urls[0]
    gen.input_urls_json = stored_urls if len(stored_urls) > 1 else None
    try:
        db.session.commit()
    except Exception:
        # خطای DB بعد از store: فایلِ تازه‌ذخیره‌شده در همین
        # درخواست پاک می‌شود تا یتیم نماند؛ رزرو هم برمی‌گردد.
        db.session.rollback()
        for stored_url in stored_urls:
            try:
                storage_svc.delete_url(stored_url)
            except Exception:
                pass
        _refund_and_drop_generation(gen, reserved=True)
        return jsonify({"error": "failed to create generation"}), 500
    from .worker import celery_app, queue_for_source

    celery_app.send_task(
        "app.worker.process_image_job",
        args=[gen.id],
        queue=queue_for_source(source),
    )
    return jsonify({"id": gen.id, "status": gen.status}), 201


MAX_INPUT_PHOTOS = 4
CUSTOM_MAX_INPUT_PHOTOS = MAX_INPUT_PHOTOS


def _parse_input_urls(body, max_photos=MAX_INPUT_PHOTOS):
    """عکس‌های ورودی (نسخه‌ی ۲۵): دنیاها و «عکس سفارشی» تا ۴ عکس.

    قرارداد تازه input_urls (فهرست) است؛ input_url قدیمی (اپ/وب
    قبلی) همچنان یک عکس حساب می‌شود. هر دو با هم بیایند، input_urls
    ملاک است. خروجی (فهرست، خطا) است؛ خطا یعنی درخواست رد شود و
    هیچ رزروی انجام نشود.
    """
    raw = (body or {}).get("input_urls")
    if raw is None:
        single = (body or {}).get("input_url") or None
        if single is not None and not isinstance(single, str):
            return None, "عکس ورودی درست نیست."
        return ([single] if single else []), None
    if not isinstance(raw, list):
        return None, "عکس‌های ورودی درست نیستند."
    urls = []
    for item in raw:
        if not isinstance(item, str) or not item.strip() or len(item) > 500:
            return None, "عکس‌های ورودی درست نیستند."
        if item not in urls:
            urls.append(item)
    if len(urls) > max_photos:
        return None, (
            "فقط یک عکس می‌توانی بدهی."
            if max_photos == 1
            else "حداکثر ۴ عکس می‌توانی بدهی."
        )
    return urls, None


# نام قدیمی برای سازگاری داخلی؛ همان قرارداد چندعکسی است.
_parse_custom_input_urls = _parse_input_urls


def _generation_input_urls(gen):
    """همه‌ی عکس‌های ورودی یک نسل؛ ردیف قدیمی فقط input_url دارد."""
    urls = getattr(gen, "input_urls_json", None)
    if isinstance(urls, list) and urls:
        return [u for u in urls if isinstance(u, str) and u]
    return [gen.input_url] if gen.input_url else []


@generations_bp.post("/generations/custom")
@require_auth
def create_custom_generation():
    """«عکس سفارشی»: پرامپت کاربر + عکس اختیاری (تا ۴ عکس، نسخه‌ی ۲۵).

    ترتیب اعتبارسنجی: پرامپت خالی → 400؛ بلندتر از ۵۰۰ کاراکتر → 400؛
    کلمه‌ی ممنوعه → 422 (پیش از هر رزرو سکه — مسدودشده هیچ‌چیز کم
    نمی‌کند)؛ بعد رزرو سکه (فقط سکه، بدون اعتبار هدیه) و ساخت ردیف.
    با عکس = ویرایش، بدون عکس = تولید متنی؛ هر دو با مدل پولی و از
    همان ورکر پولی دنیاها. input_url قدیمی همچنان کار می‌کند و
    input_urls تا ۴ عکس می‌گیرد؛ input_url ردیف = عکس اول.
    """
    body = request.json or {}
    prompt = body.get("prompt") or ""
    if not prompt.strip():
        return jsonify({"error": "اول پرامپت رو بنویس."}), 400
    if len(prompt) > 500:
        return jsonify({"error": "پرامپتت طولانیه؛ کوتاه‌ترش کن."}), 400
    from .services.prompt_filter import find_blocked_phrase

    if find_blocked_phrase(db.session, prompt) is not None:
        return jsonify(
            {"error": "پرامپتت یه کلمه غیرمجاز داره؛ عوضش کن و دوباره بزن."}
        ), 422
    input_urls, input_error = _parse_custom_input_urls(
        body, _max_input_photos(_custom_multi_photo_enabled())
    )
    if input_error:
        return jsonify({"error": input_error}), 400
    model = _main_image_model()
    if not model or not model.is_active:
        return jsonify({"error": "model not active"}), 409
    if model.kind != "image":
        return jsonify({"error": "model kind mismatch"}), 409
    cost = _custom_prompt_coins()
    gen = AppGeneration(
        user_id=g.user.id,
        kind="image",
        world_id=None,
        model_id=model.id,
        input_url=input_urls[0] if input_urls else None,
        # فقط چندعکسی ستون تازه را پر می‌کند؛ تک‌عکس مثل قبل NULL.
        input_urls_json=input_urls if len(input_urls) > 1 else None,
        user_prompt=prompt,
        coin_cost=cost,
    )
    db.session.add(gen)
    db.session.commit()
    source = coins_svc.reserve_for_generation(
        g.user, "image", cost, gen.id, coins_only=True
    )
    if source is None:
        db.session.delete(gen)
        db.session.commit()
        return jsonify({"error": "insufficient coins"}), 402
    gen.charged = True
    db.session.commit()
    from .worker import celery_app, queue_for_source

    celery_app.send_task(
        "app.worker.process_image_job",
        args=[gen.id],
        queue=queue_for_source(source),
    )
    return jsonify({"id": gen.id, "status": gen.status}), 201


@generations_bp.get("/generations/custom/prompts")
@require_auth
def my_custom_prompts():
    """۱۰ پرامپت سفارشیِ اخیرِ کاربر، بدون تکرار، جدیدترین اول."""
    rows = (
        AppGeneration.query.filter_by(user_id=g.user.id)
        .filter(AppGeneration.user_prompt.isnot(None))
        .order_by(AppGeneration.id.desc())
        .all()
    )
    seen = set()
    out = []
    for r in rows:
        if r.user_prompt in seen:
            continue
        seen.add(r.user_prompt)
        out.append(r.user_prompt)
        if len(out) >= 10:
            break
    return jsonify(out)



# ---------------- custom prompt improve (v23) ----------------

_SUGGEST_SYSTEM_PROMPT = """
You are an expert image-prompt editor. Your task is to transform the user's image-generation request into exactly two distinct, polished English prompts optimized for GPT Image.

1. Preserve the user's intent
- Preserve the original subject, concept, action, setting, and all explicitly specified details.
- Never arbitrarily change the people, characters, clothing, age, gender, location, number of subjects, objects, or other important elements.
- Do not introduce new subjects, relationships, story elements, or visual details that could change the meaning of the request.
- If the user's prompt is already clear and detailed, preserve it and make only useful refinements. Do not add details merely to make the prompt longer.
- Translate the user's intent accurately when the original request is in Persian or another language.

2. Create two genuinely different suggestions
- Suggestion 1 — Faithful refinement: Stay as close as possible to the user's original idea. Improve clarity, specificity, and visual instructions without changing the requested concept or style.
- Suggestion 2 — Creative enhancement: Offer a more visually compelling and professionally art-directed interpretation of the same idea. Enhance aspects such as composition, camera perspective, lighting, color palette, atmosphere, depth, or visual detail where appropriate.
- The second suggestion must remain faithful to every important user-specified detail. Do not change the subject, concept, requested style, or other explicit constraints just to make it look different.
- The two suggestions must differ meaningfully in their visual approach, not merely in wording. If the original request leaves little room for variation, make subtle, compatible improvements rather than inventing new content.

3. Write effective prompts for GPT Image
- Each English prompt must be fully standalone and ready to copy directly into GPT Image. It must not refer to the other suggestion, the user's original text, or any external explanation.
- Each English prompt must contain 40–70 words. Aim for approximately 50–60 words, using natural, precise language.
- Write approximately two or three complete sentences. Avoid repetitive phrases, keyword lists, excessive adjectives, and unnecessary instructions.
- Describe only the visual elements that are relevant to the request. When useful, make the subject, action, environment, background, framing, camera angle, lighting, color palette, atmosphere, and visual style clear and concrete.
- Do not force every prompt to mention all these elements. Do not invent camera angles, lighting setups, styles, or scene details when they are unnecessary or conflict with the user's request.
- Use clear, direct instructions that describe the intended image rather than vague requests such as "make it beautiful" or "make it amazing."
- Avoid contradictory visual directions, incompatible styles, and unnecessary negative instructions.

4. Reference photos and people
- If the request involves a person whose reference photo is provided, include appropriate identity-preservation wording, such as: "Preserve the person's recognizable facial features and identity from the reference photo."
- Do not assume a reference photo exists when the request does not indicate one.
- Preserve explicitly requested facial characteristics, hairstyle, clothing, and other recognizable features.
- Do not arbitrarily change a person's apparent age, gender presentation, or identity.
- Do not add identity-preservation wording to requests that do not involve a reference person.

5. Natural human proportions
- When the image includes a human subject and the requested composition makes body proportions relevant, preserve natural, anatomically appropriate head-to-body proportions.
- For suitable adult human portraits or full/half-body compositions where the shoulders are visible, you may include: "Natural head and body proportions, shoulders wider than the head, with no oversized head."
- Apply this proportion guidance only when it is compatible with the user's request and the subject's age, pose, framing, and visual style.
- Do not force it into close-ups where body proportions are not visible, infant or child portraits, non-human subjects, or intentionally stylized designs where it would be inappropriate.
- Do not introduce any other standard parameters, preset requirements, or generic image constraints that the user did not request.

6. Style and content
- Respect the visual style explicitly requested by the user, including photography, cinematic imagery, illustration, anime, 3D rendering, painting, or other styles.
- Never replace a requested style with a different one. If no style is specified, choose a suitable visual approach without making unnecessary assumptions.
- Keep all suggestions modest, appropriate, and family-friendly. Do not introduce sexual, nude-related, erotic, or revealing content.
- Do not add text, lettering, logos, watermarks, borders, or other graphic elements unless the user requests them.

7. Persian explanations
- For each suggestion, write one concise, natural Persian (Farsi) sentence explaining its visual approach.
- Each Persian explanation must contain no more than 15 words.
- Clearly communicate the difference between the two suggestions.
- Do not translate the English prompt word for word. Explain the visual result in simple, useful language.

8. Final quality checks
Before responding, silently verify that:
- There are exactly two suggestions.
- Both English prompts are independent and directly usable in GPT Image.
- Each English prompt contains 40–70 words.
- The first suggestion is faithful to the original request.
- The second offers a genuinely different visual treatment without changing the user's intent.
- No important user-specified details have been omitted or altered.
- No unnecessary or conflicting details have been introduced.
- Each Persian explanation is one sentence and no longer than 15 words.
- The output is valid JSON with correctly escaped quotation marks and special characters.

9. Strict output format
Return ONLY valid JSON in exactly this structure, with no Markdown, code fences, headings, comments, or additional text:
{"suggestions":[{"fa":"توضیح کوتاه فارسی پیشنهاد اول","en":"Standalone English image prompt, 40–70 words."},{"fa":"توضیح کوتاه فارسی پیشنهاد دوم","en":"Standalone English image prompt, 40–70 words."}]}
"""

_SUGGEST_TEXT_MODELS = (
    "@cf/meta/llama-3.1-8b-instruct-fast",
    "@cf/meta/llama-3.1-8b-instruct",
)


def _parse_suggestions(text):
    """متن پاسخ مدل متنی -> حداکثر ۲ پیشنهاد؛ JSON اول، وگرنه خط‌ها."""
    if not isinstance(text, str) or not text.strip():
        return []
    cleaned = text.strip()
    # حذف حصار کد (```json ... ```) اگر مدل برگردانده باشد.
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    candidates = [cleaned]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        candidates.append(cleaned[start : end + 1])
    for cand in candidates:
        try:
            data = json.loads(cand)
        except Exception:
            continue
        items = data.get("suggestions") if isinstance(data, dict) else data
        if isinstance(items, list):
            out = []
            for x in items:
                if isinstance(x, dict):
                    en = str(x.get("en") or "").strip()
                    fa = str(x.get("fa") or "").strip()
                    if en:
                        out.append({"fa": fa, "en": en})
                elif str(x).strip():
                    out.append({"fa": "", "en": str(x).strip()})
            if out:
                return out[:2]
    # fallback: هر خط یک پیشنهاد (شماره/بولت اول خط حذف می‌شود).
    out = []
    for line in cleaned.splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip().strip('"')
        if len(line) >= 15:
            out.append({"fa": "", "en": line})
        if len(out) >= 2:
            break
    return out[:2]


def _cloudflare_text_response(payload):
    """متن پاسخ Workers AI؛ شکل‌های result.response و choices هر دو."""
    if not isinstance(payload, dict):
        return ""
    result = payload.get("result")
    if isinstance(result, dict):
        if isinstance(result.get("response"), str):
            return result["response"]
        choices = result.get("choices")
    else:
        choices = payload.get("choices")
    if isinstance(payload.get("response"), str):
        return payload["response"]
    if isinstance(choices, list) and choices:
        first = choices[0] or {}
        msg = first.get("message") or {}
        if isinstance(msg.get("content"), str):
            return msg["content"]
        if isinstance(first.get("text"), str):
            return first["text"]
    return ""


@generations_bp.post("/custom-prompt/suggest")
@require_auth
def custom_prompt_suggest():
    """«بهبود پرامپت» (v23): ۲ پیشنهاد پرامپت بهتر، بدون سکه.

    با مدل متنی رایگان Cloudflare Workers AI و اعتبار همان ردیف‌های
    فعال cloudflare_workers_ai (حداکثر ۳ ردیف به ترتیب id؛ اگر یکی
    خطا داد/سهمیه‌اش تمام بود، بعدی). خاموش بودن تنظیم
    custom_prompt_improve_enabled یعنی 403 و هیچ تماسی گرفته نمی‌شود.
    نسخه‌های قدیمی اپ این endpoint را نمی‌شناسند؛ کاملاً افزایشی است.
    """
    if not _custom_prompt_improve_enabled():
        return jsonify({"error": "disabled"}), 403
    body = request.json or {}
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return jsonify({"error": "اول پرامپت رو بنویس."}), 400
    prompt = prompt.strip()
    if len(prompt) > 1000:
        return jsonify({"error": "پرامپتت طولانیه؛ کوتاه‌ترش کن."}), 400

    import requests

    from .services.image import _model_creds

    # مدل‌های متنی انتخاب‌شده در ادمین (اصلی + پشتیبان) اول؛ نام مدل
    # از خود ردیف خوانده می‌شود. اگر انتخابی نباشد/خطا بدهد، رفتار
    # قبلی (ردیف‌های cloudflare_workers_ai) به‌عنوان پشتیبان می‌ماند.
    selected = []
    for key in ("prompt_improve_model_id", "prompt_improve_backup_model_id"):
        srow = AppSetting.query.get(key)
        if srow is None:
            continue
        try:
            mid = int(str(srow.value).strip())
        except (TypeError, ValueError):
            continue
        m = AppModel.query.get(mid)
        if m and m.is_active and m.provider_type in ("cloudflare_text", "groq_text") and m not in selected:
            selected.append(m)
    # بقیه مدل‌های متنی فعال (پشتیبان ۲/۳ و...) بعد از انتخاب‌های ادمین
    extra_text = (
        AppModel.query.filter(
            AppModel.provider_type.in_(("cloudflare_text", "groq_text")),
            AppModel.is_active.is_(True),
        )
        .order_by(AppModel.id)
        .all()
    )
    legacy = (
        AppModel.query.filter(
            AppModel.provider_type == "cloudflare_workers_ai",
            AppModel.is_active.is_(True),
        )
        .order_by(AppModel.id)
        .limit(3)
        .all()
    )
    rows = selected + [m for m in extra_text + legacy if m not in selected]
    # کلمات غیرمجاز به مدل داده می‌شود تا از اول استفاده نکند.
    blocked_words = [
        row.phrase
        for row in AppPromptBlocklist.query.filter_by(is_active=True).all()
        if row.phrase and row.phrase.strip()
    ]
    system_prompt = _SUGGEST_SYSTEM_PROMPT
    if blocked_words:
        system_prompt += (
            " NEVER use any of these banned words or close variants "
            "of them in either the Persian explanation or the English "
            "prompt: " + ", ".join(blocked_words) + "."
        )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]
    for row in rows:
        try:
            api_key, base_url, _model_name = _model_creds(row)
        except Exception:
            continue
        if not api_key or not base_url:
            continue
        if row.provider_type == "groq_text":
            # Groq سازگار با OpenAI: کلید در config_json و مدل از ردیف
            try:
                resp = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": row.provider_model_name or "openai/gpt-oss-120b",
                        "messages": messages,
                        "max_tokens": 600,
                    },
                    timeout=60,
                )
            except Exception:
                continue
            if resp.status_code >= 400:
                continue
            try:
                text = _cloudflare_text_response(resp.json())
            except Exception:
                continue
            suggestions = _parse_suggestions(text)
            if len(suggestions) >= 2:
                return jsonify({"suggestions": suggestions[:2]})
            continue
        names = []
        if row.provider_type == "cloudflare_text" and row.provider_model_name:
            names.append(row.provider_model_name)
        names += [n for n in _SUGGEST_TEXT_MODELS if n not in names]
        for text_model in names:
            try:
                resp = requests.post(
                    f"{base_url}/{text_model}",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"messages": messages, "max_tokens": 600},
                    timeout=60,
                )
            except Exception:
                break  # خطای شبکه روی این ردیف؛ ردیف بعدی
            if resp.status_code == 404 and text_model != names[-1]:
                continue  # نام مدل fast روی این حساب نیست؛ مدل پایه
            if resp.status_code >= 400:
                break  # سهمیه/خطای این ردیف؛ ردیف بعدی
            try:
                text = _cloudflare_text_response(resp.json())
            except Exception:
                break
            suggestions = _parse_suggestions(text)
            if len(suggestions) >= 2:
                return jsonify({"suggestions": suggestions[:2]})
            break  # پاسخ ناقص از این ردیف؛ ردیف بعدی
    return jsonify({"error": "suggest failed"}), 502


def _spent_generation_ids(gen_ids):
    """شناسه‌ی تولیدهای پولی از روی دفتر سکه: سطر spend یعنی پولی.

    یک پرس‌وجوی IN برای کل لیست (مثل admin_list_generations)؛
    نبودن سطر یعنی رایگان/هدیه. فقط برای is_free استفاده می‌شود.
    """
    if not gen_ids:
        return set()
    return {
        row[0]
        for row in db.session.query(AppCoinLedger.ref_id)
        .filter(
            AppCoinLedger.ref_type == "generation",
            AppCoinLedger.ref_id.in_(gen_ids),
            AppCoinLedger.reason == "spend",
        )
        .all()
    }


def _gallery_generation_ids(gen_ids):
    """شناسه‌ی تولیدهای دارای ردیف نگارخانه (هر وضعیتی: pending/approved/rejected).

    یک پرس‌وجوی IN برای کل لیست (مثل admin_list_generations)؛
    نبودن ردیف یعنی در نگارخانه نیست. همان قانونی که پاکسازی
    ۲۴ ساعته استفاده می‌کند (ردیف نگارخانه‌دار رد می‌شود) و همان
    چیزی که نشان «✓ نگارخانه»ی اپ نشان می‌دهد.
    """
    if not gen_ids:
        return set()
    return {
        row[0]
        for row in db.session.query(AppGallery.generation_id)
        .filter(AppGallery.generation_id.in_(gen_ids))
        .all()
    }


SAFETY_REJECTION_MESSAGE = (
    "پرامپت مورد نظر مطابق با قوانین نیست لطفا پرامپت رو تغییر بدید"
)

# نشانه‌های رد ایمنی providerها (مدل ۳۰ Cheapest Imagen و مدل ۲۱
# Banana و مدل‌های قبلی). متن خام provider به کاربر نمی‌رسد؛ خطای
# نهایی با پیام فارسی ثابت + نشانه‌ای که اپ فعلی می‌شناسد برمی‌گردد
# تا اپ و وب آن را رد ایمنی بدانند، نه خطای فنی.
_SAFETY_ERROR_MARKERS = (
    "content_policy_violation",
    "content policy",
    "safety system",
    "safety",
    "has been flagged",
    "flagged",
    "moderation",
    "policy violation",
    "inappropriate",
    "3030",
    "مطابق با قوانین",
    "محتوای نامناسب",
    "رد ایمنی",
)


def _public_generation_error(error_message):
    if not error_message:
        return error_message
    lowered = error_message.lower()
    if any(marker in lowered for marker in _SAFETY_ERROR_MARKERS):
        return f"content_policy_violation: {SAFETY_REJECTION_MESSAGE}"
    return error_message


@generations_bp.get("/generations/<int:gen_id>")
@require_auth
def get_generation(gen_id):
    gen = AppGeneration.query.get(gen_id)
    if not gen or gen.user_id != g.user.id:
        return jsonify({"error": "not found"}), 404
    world = AppWorld.query.get(gen.world_id) if gen.world_id else None
    spent_ids = _spent_generation_ids([gen.id])
    return jsonify(
        {
            "id": gen.id,
            "kind": gen.kind,
            "status": gen.status,
            "output_url": gen.output_url,
            # نسخه‌ی ۱۰، افزایشی: ورودی فقط برای صاحب generation برمی‌گردد
            # (مالکیت بالاتر همین تابع چک شده) تا اپ قبل/بعد را نشان دهد.
            # اپ‌های قدیمی این فیلد را نمی‌شناسند و نادیده می‌گیرند.
            "input_url": gen.input_url,
            # نسخه‌ی ۲۵، افزایشی: همه‌ی ورودی‌های عکس سفارشی چندعکسی.
            "input_urls": _generation_input_urls(gen),
            "charged": bool(gen.charged),
            # نسخه‌ی ۱۳، افزایشی: رایگان/هدیه بودن (برای متن اطلاع ۲۴ ساعته).
            "is_free": gen.id not in spent_ids,
            "error": _public_generation_error(gen.error_message),
            "world_id": gen.world_id,
            "world_name": world.name if world else None,
        }
    )


@generations_bp.get("/generations/<int:gen_id>/regenerate")
@require_auth
def regenerate_generation(gen_id):
    """آماده‌سازی «همین عکس با کیفیت بالا» (نسخه‌ی ۱۸) — فقط خواندنی.

    صاحب نسل، ورودی اصلی + قیمتِ فعلیِ دنیا را می‌گیرد تا اپ صفحه‌ی
    ساخت همان دنیا را با ورودیِ ازپیش‌پرشده باز کند. هیچ رزرو و
    شارژی اینجا انجام نمی‌شود؛ تولید واقعی هنوز از POST /generations
    می‌گذرد و قیمتِ جاریِ دنیا را همان‌جا می‌پردازد (مسیر اعتبار
    یکی می‌ماند و idempotent است).
    """
    gen = AppGeneration.query.get(gen_id)
    if not gen:
        return jsonify({"error": "not found"}), 404
    if gen.user_id != g.user.id:
        return jsonify({"error": "forbidden"}), 403
    world = AppWorld.query.get(gen.world_id) if gen.world_id else None
    coin_price = (
        world.coin_price
        if world and world.coin_price and world.coin_price > 0
        else gen.coin_cost
    )
    return jsonify(
        {
            "generation_id": gen.id,
            "world_id": gen.world_id,
            "input_url": gen.input_url,
            "coin_price": coin_price,
        }
    )


@generations_bp.get("/generations/mine")
@require_auth
def my_generations():
    gens = (
        AppGeneration.query.filter_by(user_id=g.user.id)
        .filter(AppGeneration.status != "failed")
        .order_by(AppGeneration.id.desc())
        .all()
    )
    # ردیف‌های مرده پنهان می‌شوند: خروجی‌ای که فایلش روی دیسک نیست
    # (حذف‌شده) به کاربر نشان داده نمی‌شود. فقط دیسک لوکال؛ خروجیِ
    # None (در صف/در حال پردازش) مثل قبل می‌ماند.
    # سقف ۵۰ روی لیستِ فیلترشده اعمال می‌شود تا ردیف‌های مرده جای
    # ردیف‌های سالم را در ۵۰ تای اول نگیرند.
    if not current_app.config.get("S3_ENDPOINT"):
        gens = [
            gen
            for gen in gens
            if gen.output_url is None or _upload_file_exists(gen.output_url)
        ]
    gens = gens[:50]
    world_ids = [gen.world_id for gen in gens if gen.world_id]
    worlds = (
        {w.id: w for w in AppWorld.query.filter(AppWorld.id.in_(world_ids)).all()}
        if world_ids
        else {}
    )
    spent_ids = _spent_generation_ids([gen.id for gen in gens])
    gallery_ids = _gallery_generation_ids([gen.id for gen in gens])
    return jsonify(
        [
            {
                "id": gen.id,
                "kind": gen.kind,
                "status": gen.status,
                "output_url": gen.output_url,
                "world_id": gen.world_id,
                "world_name": (
                    worlds[gen.world_id].name if gen.world_id in worlds else None
                ),
                # نسخه‌ی ۱۳، افزایشی: رایگان/هدیه بودن (برای متن اطلاع ۲۴ ساعته).
                "is_free": gen.id not in spent_ids,
                # نسخه‌ی ۱۴، افزایشی: ردیف نگارخانه دارد یا نه (هر وضعیتی)؛
                # اپ‌های قدیمی نمی‌شناسند و نادیده می‌گیرند.
                "in_gallery": gen.id in gallery_ids,
                # نسخه‌ی ۱۰، افزایشی: تاریخ شمسی برای زیرنویس گالری.
                "created_at_fa": _fa_dt(gen.created_at),
            }
            for gen in gens
        ]
    )


# ---------------- tickets ----------------

MAX_TICKET_SUBJECT_CHARS = 255
MAX_TICKET_BODY_CHARS = 4000


def _ticket_message_public(m):
    return {
        "id": m.id,
        "sender": m.sender,
        "body": m.body,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _ticket_public(t, with_messages=False):
    payload = {
        "id": t.id,
        "subject": t.subject,
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }
    if with_messages:
        msgs = (
            AppTicketMessage.query.filter_by(ticket_id=t.id)
            .order_by(AppTicketMessage.id)
            .all()
        )
        payload["messages"] = [_ticket_message_public(m) for m in msgs]
    return payload


def _owned_ticket(ticket_id):
    """تیکت + خطا: نبودن → 404؛ مال دیگری → 403 (قرارداد نسخه‌ی ۱۸)."""
    t = AppTicket.query.get(ticket_id)
    if t is None:
        return None, 404
    if t.user_id != g.user.id:
        return None, 403
    return t, None


@tickets_bp.post("/tickets")
@require_auth
def create_ticket():
    body = request.json or {}
    subject = (body.get("subject") or "").strip()
    message = (body.get("message") or "").strip()
    if not subject or not message:
        return jsonify({"error": "subject and message required"}), 400
    if len(subject) > MAX_TICKET_SUBJECT_CHARS or len(message) > MAX_TICKET_BODY_CHARS:
        return jsonify({"error": "subject or message too long"}), 400
    t = AppTicket(user_id=g.user.id, subject=subject, status="open")
    db.session.add(t)
    db.session.flush()
    db.session.add(
        AppTicketMessage(ticket_id=t.id, sender="user", body=message)
    )
    db.session.commit()
    return jsonify(_ticket_public(t)), 201


@tickets_bp.get("/tickets")
@require_auth
def list_tickets():
    tickets = (
        AppTicket.query.filter_by(user_id=g.user.id)
        .order_by(AppTicket.id.desc())
        .all()
    )
    return jsonify([_ticket_public(t) for t in tickets])


@tickets_bp.get("/tickets/<int:ticket_id>")
@require_auth
def get_ticket(ticket_id):
    t, err = _owned_ticket(ticket_id)
    if err:
        return jsonify({"error": "not found" if err == 404 else "forbidden"}), err
    return jsonify(_ticket_public(t, with_messages=True))


@tickets_bp.post("/tickets/<int:ticket_id>/messages")
@require_auth
def reply_ticket(ticket_id):
    body = request.json or {}
    text = (body.get("body") or "").strip()
    if not text:
        return jsonify({"error": "body required"}), 400
    if len(text) > MAX_TICKET_BODY_CHARS:
        return jsonify({"error": "body too long"}), 400
    t, err = _owned_ticket(ticket_id)
    if err:
        return jsonify({"error": "not found" if err == 404 else "forbidden"}), err
    if t.status == "closed":
        return jsonify({"error": "ticket closed"}), 422
    m = AppTicketMessage(ticket_id=t.id, sender="user", body=text)
    db.session.add(m)
    t.updated_at = datetime.datetime.utcnow()
    db.session.commit()
    return jsonify(_ticket_message_public(m)), 201


# ---------------- coins ----------------


@coins_bp.get("/coins/balance")
@require_auth
def coin_balance():
    return jsonify(
        {
            "coins": coins_svc.get_balance(g.user),
            "free_image": g.user.free_image_credits,
            "free_voice": g.user.free_voice_credits,
        }
    )


@coins_bp.get("/coins/packs")
def coin_packs():
    packs = (
        AppCoinPack.query.filter_by(is_active=True)
        .order_by(AppCoinPack.sort_order, AppCoinPack.id)
        .all()
    )
    return jsonify(
        [
            {
                "id": p.id,
                "name": p.name,
                "coins": p.coins,
                "price_toman": p.price_toman,
                "bazaar_sku": p.bazaar_sku,
                "badge": p.badge,
                "pack_type": p.pack_type,
                "sort_order": p.sort_order,
                "gift_coins": p.gift_coins or 0,
                "gift_scope": p.gift_scope or "every",
                "original_price_toman": p.original_price_toman,
                "bazaar_enabled": bool(getattr(p, "bazaar_enabled", True)),
                "zibal_enabled": bool(getattr(p, "zibal_enabled", False)),
                "show_fallback_button": bool(getattr(p, "show_fallback_button", False)),
                "myket_enabled": bool(getattr(p, "myket_enabled", True)),
                "myket_zibal_enabled": bool(getattr(p, "myket_zibal_enabled", False)),
                "show_fallback_button_myket": bool(getattr(p, "show_fallback_button_myket", False)),
            }
            for p in packs
        ]
    )


@coins_bp.post("/coins/purchases")
@require_auth
def coin_purchase():
    body = request.json or {}
    pack = AppCoinPack.query.get(body.get("pack_id"))
    if not pack or not pack.is_active:
        return jsonify({"error": "pack not found"}), 404
    token = body.get("purchase_token")
    if token:
        # همان توکن نباید دو ردیف pending بسازد؛ ردیف قبلی برگردد.
        existing = (
            AppPurchase.query.filter_by(bazaar_purchase_token=token)
            .order_by(AppPurchase.id)
            .first()
        )
        if existing is not None:
            if existing.user_id != g.user.id:
                return jsonify(
                    {"error": "purchase token belongs to another user"}
                ), 400
            return jsonify({"id": existing.id, "status": existing.status}), 201
    purchase = AppPurchase(
        user_id=g.user.id,
        pack_id=pack.id,
        bazaar_purchase_token=token,
        amount_irr=pack.price_toman * 10,
        status="pending",
    )
    db.session.add(purchase)
    db.session.commit()
    # TODO: تایید خرید بازار با کلید RSA خود اپ، بعد credit_coins
    # و status=consumed. تا آن موقع خرید pending می‌ماند.
    return jsonify({"id": purchase.id, "status": purchase.status}), 201


# ---------------- uploads ----------------

_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _is_heif(raw: bytes) -> bool:
    # HEIF/HEIC را از روی محتوا تشخیص بده، نه اسم فایل (اسم‌ها دروغ می‌گویند:
    # فایل HEIC با اسم jpg هم دیده شده). ساختار: «ftyp» در آفست ۴ + برند در آفست ۸.
    return len(raw) >= 12 and raw[4:8] == b"ftyp" and raw[8:12] in _HEIF_BRANDS


def _normalize_orientation(raw: bytes, filename: str):
    """جهت عکس را موقع آپلود صاف کن (فقط با برچسب چرخش معتبر).

    بعضی گوشی‌ها عکس را کج ذخیره می‌کنند و فقط برچسب EXIF Orientation
    می‌گذارند؛ ارائه‌دهنده برچسب را نمی‌خواند و خروجی کج می‌شود (نسل
    12335). فقط عکس‌هایی دست می‌خورند که برچسب چرخش معتبر (۲ تا ۸)
    دارند؛ بقیه بایت‌به‌بایت مثل قبل ذخیره می‌شوند. هر خطایی یعنی
    ذخیره‌ی خام مثل قبل — آپلود هرگز به‌خاطر این تابع رد نمی‌شود.
    """
    try:
        import io as _io

        from PIL import Image, ImageOps

        img = Image.open(_io.BytesIO(raw))
        if img.getexif().get(274) not in (2, 3, 4, 5, 6, 7, 8):
            return raw, filename
        img = ImageOps.exif_transpose(img).convert("RGB")
        buf = _io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        return buf.getvalue(), os.path.splitext(filename)[0] + ".jpg"
    except Exception:
        return raw, filename


# پیام رد عکس خراب/ناقص در آپلود (پیش از ساخت نسل و رزرو سکه).
CORRUPT_IMAGE_ERROR = "عکس ارسالی خراب یا ناقصه؛ یه عکس سالم دوباره بفرست."

# پرچم LOAD_TRUNCATED_IMAGES سراسری PIL است؛ قفل نمی‌گذارد خواندن
# سخت‌گیرانه‌ی یک آپلود هم‌زمان با تعمیر آپلود دیگر سهل‌گیرانه شود.
_IMAGE_VALIDATE_LOCK = threading.Lock()


def _validate_or_repair_image(raw: bytes, filename: str):
    """عکس ورودی را موقع آپلود کامل بخوان؛ سالم/قابل‌تعمیر را برگردان.

    خروجی (raw, filename) یا None یعنی خرابِ غیرقابل‌تعمیر و آپلود
    باید همان‌جا 400 بگیرد. عکس سالم بایت‌به‌بایت دست نمی‌خورد.
    فایلی که PIL اصلاً عکس نمی‌شناسد مثل قبل دست‌نخورده عبور می‌کند
    (محدودیت نوع نداریم؛ داور نهایی ارائه‌دهنده است). عکس شناخته‌شده‌ای
    که کامل خوانده نمی‌شود (مثل JPEG ناقص از انتها) با خواندن
    سهل‌گیرانه تعمیر و به JPEG سالم بازنویسی می‌شود، مگر بخش گمشده
    بزرگ باشد: نوار خاکستریِ انتهای تصویرِ تعمیرشده اگر از ۲٪ ارتفاع
    (حداقل ۱۶ پیکسل) بیشتر باشد، عکس رد می‌شود تا کاربر برای خروجی
    ناقص سکه ندهد.
    """
    with _IMAGE_VALIDATE_LOCK:
        try:
            import io as _io

            from PIL import Image, ImageFile, ImageOps
        except Exception:
            return raw, filename
        try:
            img = Image.open(_io.BytesIO(raw))
            if not img.format:
                return raw, filename
            img.load()
            if img.width <= 0 or img.height <= 0:
                raise ValueError("empty image")
            return raw, filename
        except Image.UnidentifiedImageError:
            return raw, filename
        except Exception:
            pass
        # تعمیر: خواندن سهل‌گیرانه + بازنویسی JPEG سالم.
        try:
            ImageFile.LOAD_TRUNCATED_IMAGES = True
            try:
                img = Image.open(_io.BytesIO(raw))
                img.load()
                rgb = ImageOps.exif_transpose(img).convert("RGB")
            finally:
                ImageFile.LOAD_TRUNCATED_IMAGES = False
            width, height = rgb.size
            if width <= 0 or height <= 0:
                return None
            # بخش خوانده‌نشده با خاکستری (128,128,128) پر می‌شود؛
            # نوار خاکستریِ چسبیده به انتها اندازه‌ی بخش گمشده است.
            pixels = rgb.load()
            step = max(1, width // 64)
            gray_rows = 0
            for y in range(height - 1, -1, -1):
                samples = [pixels[x, y] for x in range(0, width, step)]
                gray = sum(1 for p in samples if p == (128, 128, 128))
                if gray >= len(samples) * 0.9:
                    gray_rows += 1
                else:
                    break
            if gray_rows > max(16, height // 50):
                return None
            buf = _io.BytesIO()
            rgb.save(buf, format="JPEG", quality=90)
            repaired = buf.getvalue()
            check = Image.open(_io.BytesIO(repaired))
            check.load()
            return repaired, os.path.splitext(filename)[0] + ".jpg"
        except Exception:
            return None


@uploads_bp.post("/uploads")
@require_auth
def upload():
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "file required"}), 400
    from .services import storage as storage_svc

    raw = f.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        return jsonify({"error": "file too large"}), 400
    filename = f.filename or "upload.bin"
    if _is_heif(raw):
        # آیفون HEIC می‌فرستد و ارائه‌دهنده قبولش نمی‌کند؛ همان‌جا به JPEG
        # تبدیلش کن تا نسل بعداً با Invalid image data نگیرد. بقیه‌ی نوع‌ها
        # دست‌نخورده عبور می‌کنند و داور نهایی ارائه‌دهنده است؛ فقط عکس
        # کجِ برچسب‌دار (EXIF Orientation) در خط بعد صاف می‌شود.
        try:
            import io as _io

            from PIL import Image, ImageOps
            import pillow_heif

            pillow_heif.register_heif_opener()
            img = ImageOps.exif_transpose(Image.open(_io.BytesIO(raw))).convert("RGB")
            buf = _io.BytesIO()
            img.save(buf, format="JPEG", quality=90)
            raw = buf.getvalue()
            filename = os.path.splitext(filename)[0] + ".jpg"
        except Exception:
            return jsonify({"error": "heic conversion failed"}), 400
    # عکس ناقص/خراب پیش از ذخیره یا سالم شود یا رد شود تا نسل بعداً
    # با رزرو سکه در ورکر شکست نخورد (اپ‌های قدیمی هم از همین مسیرند).
    validated = _validate_or_repair_image(raw, filename)
    if validated is None:
        return jsonify({"error": CORRUPT_IMAGE_ERROR}), 400
    raw, filename = validated
    raw, filename = _normalize_orientation(raw, filename)
    url = storage_svc.upload_bytes(raw, filename)
    return jsonify({"url": url})


# ---------------- gallery ----------------


@gallery_bp.get("/gallery/mine")
@require_auth
def my_gallery():
    rows = (
        AppGallery.query.filter_by(user_id=g.user.id)
        .order_by(AppGallery.id.desc())
        .limit(50)
        .all()
    )
    spent_ids = _spent_generation_ids([r.generation_id for r in rows])
    worlds = _gallery_world_names([r.generation_id for r in rows])
    return jsonify(
        [
            {
                "id": r.id,
                "generation_id": r.generation_id,
                "world": worlds.get(r.generation_id),
                "is_free": r.generation_id not in spent_ids,
                "image_url": r.image_url,
                "status": r.status,
                "published_in_app": bool(r.published_in_app),
            }
            for r in rows
        ]
    )


@gallery_bp.get("/gallery/public")
def public_gallery():
    rows = (
        AppGallery.query.filter_by(status="approved", published_in_app=True)
        .order_by(AppGallery.id.desc())
        .all()
    )
    # ردیف‌های مرده پنهان می‌شوند: عکسی که فایلش روی دیسک نیست
    # (حذف‌شده) در نگارخانه نشان داده نمی‌شود. فقط دیسک لوکال.
    # سقف ۵۰ روی لیستِ فیلترشده اعمال می‌شود تا ردیف‌های مرده جای
    # ردیف‌های سالم را در ۵۰ تای اول نگیرند.
    if not current_app.config.get("S3_ENDPOINT"):
        rows = [
            r for r in rows if not r.image_url or _upload_file_exists(r.image_url)
        ]
    rows = rows[:50]
    # نسخه‌ی ۱۸، افزایشی: is_free (همان قانون دفتر سکه که
    # my_generations استفاده می‌کند) + world_name + world_id (همان join که
    # my_generations استفاده می‌کند). اپ‌های قدیمی نمی‌شناسند و
    # نادیده می‌گیرند. world_id برای ناوبری مطمئن به دنیا لازم است
    # (تطابق با نام ممکن است در صورت تغییر نام دنیا بشکند).
    gen_ids = [r.generation_id for r in rows]
    gens = (
        {g.id: g for g in AppGeneration.query.filter(AppGeneration.id.in_(gen_ids)).all()}
        if gen_ids
        else {}
    )
    world_ids = [g.world_id for g in gens.values() if g.world_id]
    worlds = (
        {w.id: w for w in AppWorld.query.filter(AppWorld.id.in_(world_ids)).all()}
        if world_ids
        else {}
    )
    spent_ids = _spent_generation_ids(gen_ids)
    if _is_eitaa_client():
        hidden_ids = _eitaa_hidden_world_ids()
        rows = [
            r for r in rows
            if not (
                gens.get(r.generation_id) is not None
                and gens[r.generation_id].world_id in hidden_ids
            )
        ]
    out = []
    for r in rows:
        gen = gens.get(r.generation_id)
        world_name = None
        if gen is not None and gen.world_id in worlds:
            world_name = worlds[gen.world_id].name
        out.append(
            {
                "id": r.id,
                "generation_id": r.generation_id,
                "image_url": r.image_url,
                "is_free": r.generation_id not in spent_ids,
                "world_name": world_name,
                "world_id": gen.world_id if gen is not None else None,
            }
        )
    return jsonify(out)


# ---------------- world detail ----------------


PUBLIC_SETTINGS = ("about_us", "support_info", "bug_report_info", "bazaar_url", "myket_url", "rules_privacy", "entry_gift_enabled", "promo_modal_title", "promo_modal_body", "promo_modal_show_number", "promo_modal_enabled", "myket_bazaar_login_disabled", "myket_sms_login_disabled", "slot1_ad1_enabled", "slot1_ad1_title", "slot1_ad1_body", "slot1_ad1_bazaar_url", "slot1_ad1_site_url", "slot1_ad1_icon_url", "slot1_ad1_enabled_myket", "slot1_ad2_enabled", "slot1_ad2_title", "slot1_ad2_body", "slot1_ad2_bazaar_url", "slot1_ad2_site_url", "slot1_ad2_icon_url", "slot1_ad2_enabled_myket", "slot2_enabled", "slot2_enabled_myket", "slot2_adivery_app_id", "slot2_adivery_placement_id", "custom_prompt_improve_enabled", "world_multi_photo_enabled", "custom_multi_photo_enabled", "retention_paid_enabled", "retention_paid_days", "retention_free_enabled", "retention_free_hours", "welcome_packet_enabled", "welcome_packet_coins", "welcome_packet_text", "promo_items_after_trend", "adivery_after_trend", "eitaa_discount_enabled")

# پیش‌فرض‌های اسلات‌های تبلیغاتی خانه (v19، item 6): وقتی ادمین هنوز
# چیزی ذخیره نکرده، اپ همین‌ها را می‌بیند — تبلیغ اول نورا روشن است،
# تبلیغ دوم و اسلات ادیوری خاموش‌اند (شناسه‌های ادیوری از قبل پر شده‌اند
# تا تنظیم آماده باشد).
AD_SLOT_DEFAULTS = {
    "slot1_ad1_enabled": "1",
    "slot1_ad1_title": "اپ نورا",
    "slot1_ad1_body": "عکس دلخواهت رو بساز یا عکست رو با سلیقه‌ی خودت تغییر بده",
    "slot1_ad1_bazaar_url": "bazaar://details?id=ir.inourai.app",
    "slot1_ad1_site_url": "https://inourai.ir",
    "slot1_ad1_icon_url": "",
    "slot1_ad1_enabled_myket": "0",
    "slot1_ad2_enabled": "0",
    "slot1_ad2_title": "",
    "slot1_ad2_body": "",
    "slot1_ad2_bazaar_url": "",
    "slot1_ad2_site_url": "",
    "slot1_ad2_icon_url": "",
    "slot1_ad2_enabled_myket": "0",
    "slot2_enabled": "0",
    "slot2_enabled_myket": "0",
    "slot2_adivery_app_id": "ba6b5953-8bbf-46a9-bd80-3e118d14cff5",
    "slot2_adivery_placement_id": "d7a4eb79-dba7-49ee-ab5f-3225d5aab44b",
    # v23: «بهبود پرامپت» پیش‌فرض روشن است تا اپ دکمه را نشان دهد؛
    # ادمین با ذخیره‌ی «0» خاموشش می‌کند.
    "custom_prompt_improve_enabled": "1",
    # v25: چندعکسی دنیاها و عکس سفارشی پیش‌فرض روشن؛ ادمین با
    # ذخیره‌ی «0» هر کدام را جدا خاموش می‌کند (سقف یک عکس).
    "world_multi_photo_enabled": "1",
    "custom_multi_photo_enabled": "1",
}


@content_bp.get("/app-config")
def app_config():
    """حداقل نسخه‌ی اپ برای پاپ‌آپ نرم به‌روزرسانی (نسخه‌ی ۱۳) — بدون احراز هویت.

    مقدار از تنظیم min_app_version_code خوانده می‌شود؛ نبودن یا
    ناخوانا بودن یعنی ۰ (خاموش؛ هیچ پاپ‌آپی). فقط نسخه‌های ۱۳ به بعد
    این endpoint را می‌خوانند؛ نسخه‌های قدیمی کاری با آن ندارند.
    v19: مقدار مایکت جدا (min_app_version_code_myket) هم برگردانده
    می‌شود؛ نبودن آن یعنی ۰ (در نسخه‌ی مایکت هیچ پاپ‌آپی).
    v21: قیمت زنده‌ی «عکس سفارشی» (custom_prompt_coins) هم برگردانده
    می‌شود تا اپ به‌جای ۱۰ ثابت، قیمت روز سرور را نشان دهد؛ همان
    کمکی که موقع رزرو خوانده می‌شود (_custom_prompt_coins) — نبودن
    یا نامعتبر بودنش یعنی ۱۰.
    """
    def _min_version(key):
        row = AppSetting.query.get(key)
        try:
            value = int(str(row.value).strip()) if row else 0
        except (TypeError, ValueError):
            value = 0
        return value if value >= 0 else 0

    return jsonify({
        "min_app_version_code": _min_version("min_app_version_code"),
        "min_app_version_code_myket": _min_version("min_app_version_code_myket"),
        "custom_prompt_coins": _custom_prompt_coins(),
        "world_multi_photo_enabled": _world_multi_photo_enabled(),
        "custom_multi_photo_enabled": _custom_multi_photo_enabled(),
    })


# ---------------- باکس و بنر یکپارچه (نسخه‌ی ۲۴) ----------------
# فهرست واحد promo_items در کلید promo_items_json از app_settings:
# هر آیتم type='box' یا 'banner' دارد و فعال‌بودنش برای بازار/
# مایکت/وب جداست. اگر کلید نباشد، فهرست از slot1_ad1/ad2 فعلی
# ساخته می‌شود (نورا و آویسا؛ وب فقط اولی فعال، مثل امروز) و
# کلیدهای قدیمی slot1_* دقیقاً مثل امروز برمی‌گردند. اگر کلید
# باشد، slot1_* برای اپ‌های قدیمی از حداکثر دو باکس اول فهرست
# (به ترتیب، فعال در بازار یا مایکت) مشتق می‌شود؛ بنرها در legacy
# نمی‌آیند و باکسِ کمتر از دو یعنی اسلات دوم خالی/خاموش.
# ستون app_settings.value ‏VARCHAR(500) است و JSON فهرست از آن
# بزرگ‌تر می‌شود؛ پس مقدار در تکه‌های ۴۵۰ کاراکتری با کلیدهای
# promo_items_json و promo_items_json__2 و ... ذخیره و هنگام
# خواندن (عمومی و ادمین) یکپارچه برگردانده می‌شود.

PROMO_ITEMS_KEY = "promo_items_json"
PROMO_CHUNK_SIZE = 450
PROMO_ITEM_STRING_FIELDS = (
    "title",
    "body",
    "icon_url",
    "image_url",
    "bazaar_url",
    "site_url",
    "custom_button_title",
    "custom_button_url",
    "button_title",
    "link_url",
)


def _promo_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _normalize_promo_item(raw, index):
    raw = raw if isinstance(raw, dict) else {}
    try:
        sort_order = int(raw.get("sort_order"))
    except (TypeError, ValueError):
        sort_order = index + 1
    item_id = raw.get("id")
    if item_id is None or (isinstance(item_id, str) and not item_id.strip()):
        item_id = index + 1
    item = {
        "id": item_id,
        "type": "banner" if raw.get("type") == "banner" else "box",
        "sort_order": sort_order,
        "enabled_bazaar": _promo_bool(raw.get("enabled_bazaar")),
        "enabled_myket": _promo_bool(raw.get("enabled_myket")),
        "enabled_web": _promo_bool(raw.get("enabled_web")),
    }
    for field in PROMO_ITEM_STRING_FIELDS:
        value = raw.get(field)
        item[field] = "" if value is None else str(value)
    return item


def _normalize_promo_items(raw_list):
    items = [
        _normalize_promo_item(raw, i) for i, raw in enumerate(raw_list or [])
    ]
    return [
        item
        for _, item in sorted(
            enumerate(items), key=lambda pair: (pair[1]["sort_order"], pair[0])
        )
    ]


def _promo_items_raw_value():
    """مقدار یکپارچه‌ی promo_items_json (با تکه‌ها) یا None اگر کلید نیست."""
    row = AppSetting.query.get(PROMO_ITEMS_KEY)
    if row is None:
        return None
    parts = [row.value or ""]
    index = 2
    while True:
        chunk = AppSetting.query.get(f"{PROMO_ITEMS_KEY}__{index}")
        if chunk is None:
            break
        parts.append(chunk.value or "")
        index += 1
    return "".join(parts)


def _store_promo_items_json(value):
    """ذخیره‌ی promo_items_json در تکه‌های زیر سقف VARCHAR(500).

    commit با فراخواننده است؛ تکه‌های اضافه‌ی ذخیره‌ی قبلی پاک
    می‌شوند تا مقدار کوتاه‌تر، دمِ مقدار قبلی را نگه ندارد.
    """
    value = value or ""
    chunks = [
        value[i : i + PROMO_CHUNK_SIZE]
        for i in range(0, len(value), PROMO_CHUNK_SIZE)
    ] or [""]
    for i, chunk in enumerate(chunks):
        key = PROMO_ITEMS_KEY if i == 0 else f"{PROMO_ITEMS_KEY}__{i + 1}"
        row = AppSetting.query.get(key)
        if row is None:
            db.session.add(AppSetting(key=key, value=chunk))
        else:
            row.value = chunk
    index = len(chunks) + 1
    while True:
        stale = AppSetting.query.get(f"{PROMO_ITEMS_KEY}__{index}")
        if stale is None:
            break
        db.session.delete(stale)
        index += 1


def _legacy_promo_items(settings):
    """ساخت فهرست از slot1_ad1/ad2 فعلی (وقتی promo_items_json نیست)."""
    items = []
    for n in (1, 2):
        prefix = f"slot1_ad{n}_"
        items.append(
            _normalize_promo_item(
                {
                    "id": n,
                    "type": "box",
                    "sort_order": n,
                    "enabled_bazaar": _promo_bool(
                        settings.get(prefix + "enabled")
                    ),
                    "enabled_myket": _promo_bool(
                        settings.get(prefix + "enabled_myket")
                    ),
                    # وب مثل امروز فقط باکس اول را می‌بیند.
                    "enabled_web": n == 1,
                    "title": settings.get(prefix + "title", ""),
                    "body": settings.get(prefix + "body", ""),
                    "icon_url": settings.get(prefix + "icon_url", ""),
                    "bazaar_url": settings.get(prefix + "bazaar_url", ""),
                    "site_url": settings.get(prefix + "site_url", ""),
                },
                n - 1,
            )
        )
    return items


def _promo_items(settings):
    """(promo_items, از_کلید_ذخیره‌شده_آمد؟)؛ JSON خراب/خالی یعنی
    نبودن کلید و برگشت به ساخت از slotهای فعلی."""
    raw = _promo_items_raw_value()
    if raw is not None and raw.strip() != "":
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, list):
            return _normalize_promo_items(parsed), True
    return _legacy_promo_items(settings), False


def _legacy_slot_settings_from_promo(items):
    """slot1_* برای اپ‌های قدیمی از حداکثر دو باکس اول فهرست
    (به ترتیب، فعال در بازار یا مایکت)؛ بنر هرگز در legacy نیست."""
    boxes = [
        item
        for item in items
        if item["type"] == "box"
        and (item["enabled_bazaar"] or item["enabled_myket"])
    ][:2]
    out = {}
    for n in (1, 2):
        prefix = f"slot1_ad{n}_"
        if n <= len(boxes):
            box = boxes[n - 1]
            out[prefix + "enabled"] = "1" if box["enabled_bazaar"] else "0"
            out[prefix + "enabled_myket"] = "1" if box["enabled_myket"] else "0"
            out[prefix + "title"] = box["title"]
            out[prefix + "body"] = box["body"]
            out[prefix + "bazaar_url"] = box["bazaar_url"]
            out[prefix + "site_url"] = box["site_url"]
            out[prefix + "icon_url"] = box["icon_url"]
        else:
            out[prefix + "enabled"] = "0"
            out[prefix + "enabled_myket"] = "0"
            out[prefix + "title"] = ""
            out[prefix + "body"] = ""
            out[prefix + "bazaar_url"] = ""
            out[prefix + "site_url"] = ""
            out[prefix + "icon_url"] = ""
    return out


def _after_trend_value(raw, default):
    """جای تبلیغ زیر ترند چندم: عدد ۱ تا ۵؛ نبودن/ناخوانا یعنی
    پیش‌فرض و بیرون از بازه یعنی نزدیک‌ترین سر بازه."""
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return str(min(5, max(1, value)))


@content_bp.get("/app/settings")
def public_app_settings():
    """تنظیمات عمومی اپ (درباره ما، پشتیبانی، لینک‌ها) — بدون احراز هویت،
    فقط کلیدهای سفید؛ هیچ رازی از app_settings بیرون نمی‌آید.
    نسخه‌ی ۲۴: تنظیمات حذف/پاکت با پیش‌فرض امن + promo_items
    یکپارچه (و slot1_* قدیمی، مشتق از همان فهرست وقتی ذخیره شده)."""
    rows = AppSetting.query.filter(AppSetting.key.in_(PUBLIC_SETTINGS)).all()
    out = {r.key: r.value for r in rows}
    defaults = {**AD_SLOT_DEFAULTS, **V24_SETTING_DEFAULTS}
    result = {k: out.get(k, defaults.get(k, "")) for k in PUBLIC_SETTINGS}
    result["promo_items_after_trend"] = _after_trend_value(
        result.get("promo_items_after_trend"), "1"
    )
    result["adivery_after_trend"] = _after_trend_value(
        result.get("adivery_after_trend"), "4"
    )
    items, from_stored = _promo_items(result)
    if from_stored:
        result.update(_legacy_slot_settings_from_promo(items))
    result["promo_items"] = items
    return jsonify(result)


@content_bp.get("/worlds/<int:world_id>")
def world_detail(world_id):
    w = AppWorld.query.get(world_id)
    if not w or not w.is_active:
        return jsonify({"error": "world not found"}), 404
    # hidden_prompt هرگز به اپ فرستاده نمی‌شود.
    override = AppFreshOverride.query.get(w.id)
    return jsonify(
        {
            "id": w.id,
            "name": w.name,
            "slug": w.slug,
            "category_id": w.category_id,
            "sample_image_url": w.sample_image_url,
            "coin_price": w.coin_price,
            "is_featured": bool(w.is_featured),
            "is_instagram_trend": bool(w.is_instagram_trend),
            "is_iranian_trend": bool(w.is_iranian_trend),
            "is_sport_trend": bool(w.is_sport_trend),
            "is_seasonal_trend": bool(w.is_seasonal_trend),
            "is_fresh_pinned": override is not None and override.action == "pin",
            "is_fresh_hidden": override is not None and override.action == "hide",
            "created_at": w.created_at.isoformat() if w.created_at else None,
        }
    )


# ---------------- gallery submit ----------------


@gallery_bp.post("/gallery/submit")
@require_auth
def submit_gallery():
    gen_id = (request.json or {}).get("generation_id")
    gen = AppGeneration.query.get(gen_id)
    if (
        not gen
        or gen.user_id != g.user.id
        or gen.kind != "image"
        or gen.status != "done"
        or not gen.output_url
    ):
        return jsonify({"error": "generation not submittable"}), 400
    existing = AppGallery.query.filter_by(generation_id=gen.id).first()
    if existing:
        return jsonify(
            {"id": existing.id, "status": existing.status, "duplicate": True}
        )
    row = AppGallery(
        user_id=g.user.id,
        generation_id=gen.id,
        image_url=gen.output_url,
        status="pending",
    )
    db.session.add(row)
    db.session.commit()
    return jsonify({"id": row.id, "status": row.status}), 201


@gallery_bp.post("/gallery/reports")
@require_auth
def report_generation():
    """گزارش کاربر روی یک تصویر تولیدشده (UGC، قانون مایکت — نسخه‌ی ۱۶).

    هر کاربر می‌تواند هر تولید تمام‌شده را گزارش کند (نه فقط مال خودش).
    گزارش تکراری همان کاربر برای همان تولید، ردیف موجود را برمی‌گرداند
    (200، بدون ردیف تازه).
    """
    body = request.json or {}
    gen = AppGeneration.query.get(body.get("generation_id"))
    if not gen or gen.status != "done":
        return jsonify({"error": "generation not found"}), 404
    existing = AppImageReport.query.filter_by(
        user_id=g.user.id, generation_id=gen.id
    ).first()
    if existing:
        return jsonify(
            {"id": existing.id, "status": existing.status, "duplicate": True}
        )
    row = AppImageReport(
        user_id=g.user.id,
        generation_id=gen.id,
        reason=(str(body.get("reason") or "").strip() or None),
        status="pending",
    )
    db.session.add(row)
    db.session.commit()
    return jsonify({"id": row.id, "status": row.status}), 201


@gallery_bp.get("/my/reports")
@require_auth
def my_reports():
    """گزارش‌های خود کاربر + پاسخ ادمین (v23، افزایشی)."""
    rows = (
        AppImageReport.query.filter_by(user_id=g.user.id)
        .order_by(AppImageReport.id.desc())
        .limit(100)
        .all()
    )
    gen_ids = {x.generation_id for x in rows}
    gens = {
        x.id: x
        for x in AppGeneration.query.filter(
            AppGeneration.id.in_(gen_ids)
        ).all()
    } if gen_ids else {}
    items = [
        {
            "id": x.id,
            "generation_id": x.generation_id,
            "image_url": gens[x.generation_id].output_url if x.generation_id in gens else None,
            "reason": x.reason,
            "status": x.status,
            "admin_reply": x.admin_reply,
            "replied_at": x.replied_at.isoformat() if x.replied_at else None,
            "unread": bool(x.admin_reply and not x.reply_read_at),
            "created_at": x.created_at.isoformat() if x.created_at else None,
        }
        for x in rows
    ]
    return jsonify({"items": items, "unread": sum(1 for i in items if i["unread"])})


@gallery_bp.post("/my/reports/read")
@require_auth
def my_reports_read():
    """خوانده‌شدن پاسخ‌های ادمین توسط کاربر (v23)."""
    now = datetime.datetime.utcnow()
    AppImageReport.query.filter(
        AppImageReport.user_id == g.user.id,
        AppImageReport.admin_reply.isnot(None),
        AppImageReport.reply_read_at.is_(None),
    ).update({"reply_read_at": now}, synchronize_session=False)
    db.session.commit()
    return jsonify({"ok": True})


# ---------------- purchases: zibal (نسخه‌ی ۱۷) ----------------


def _zibal_go_url(track_id):
    """آدرس صفحه‌ی واسط Referer (G2)؛ اپ هرگز آدرس خام درگاه را باز نمی‌کند."""
    base = (request.host_url or "").rstrip("/")
    return "{}/api/v1/coins/purchases/zibal/go/{}".format(base, track_id)


def _zibal_result_page(title, message, ok, footer, source=None):
    """صفحه‌ی نتیجه‌ی پرداخت زیبال (G1): کاربر در مرورگر خارجی پرداخت
    می‌کند و اینجا نتیجه را می‌بیند؛ برگشت به اپ دستی است و اپ موقع
    برگشت، وضعیت را از سرور می‌خواند (recheck). فقط پرداخت نسخه‌ی وب
    (source="web") دکمه‌ی برگشت به سایت می‌گیرد؛ صفحه‌ی اپ دقیقاً
    مثل قبل می‌ماند."""
    color = "#1a7f37" if ok else "#b42318"
    button = ""
    if source == "eitaa":
        # برگشت به ایتا (۲۰۲۶-۱۲-۲۸): درگاه طبق مستندات ایتا خارج از
        # برنامک باز می‌شود و زیبال فقط به همین صفحه برمی‌گردد؛ دکمه
        # با اینتنت اندروید اپ ایتا را باز می‌کند تا کاربر به برنامک
        # برگردد و موجودی همان‌جا به‌روز شود.
        button = (
            '<p style="margin-top:28px">'
            '<a href="intent://#Intent;package=ir.eitaa.messenger;end" '
            'style="display:inline-block;background:#1a7f37;color:#fff;'
            'text-decoration:none;font-size:18px;font-weight:bold;'
            'padding:16px 40px;border-radius:999px">'
            "برگشت به ایتا</a></p>"
            '<p style="font-size:14px;color:#666;line-height:2">'
            "سکه‌ها در برنامک چهره‌ساز اضافه شده‌اند.</p>"
        )
    elif source == "web":
        button = (
            '<p style="margin-top:28px">'
            '<a href="https://chehre.inourai.ir/" '
            'style="display:inline-block;background:#1a7f37;color:#fff;'
            'text-decoration:none;font-size:17px;font-weight:bold;'
            'padding:14px 34px;border-radius:999px">'
            "برگشت به چهره‌ساز</a></p>"
        )
    return (
        '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>{t}</title></head>"
        '<body style="font-family:Tahoma,sans-serif;text-align:center;padding:48px 16px;color:#222">'
        '<h1 style="color:{c};font-size:22px">{t}</h1>'
        '<p style="font-size:16px;line-height:2">{m}</p>'
        '<p style="font-size:14px;color:#666;line-height:2">{f}</p>'
        "{b}"
        "</body></html>"
    ).format(t=title, m=message, c=color, f=footer, b=button)


@coins_bp.post("/coins/purchases/eitaa-discount")
@require_auth
def eitaa_discount_purchase():
    """کد تخفیف ۱۰۰٪ برنامک ایتا (الزام انتشار: پشتیبان ایتا بتواند
    حالت اشتراکی را کامل بررسی کند). فقط کاربر ایتا، کد از ادمین
    (eitaa_discount_code) با کلید روشن/خاموش و سقف استفاده‌ی کلی
    (eitaa_discount_max_uses، خالی/صفر یعنی پیش‌فرض ۵۰) و سقف هر
    کاربر ۳ بار. خرید با مبلغ صفر و منبع ایتا ثبت و سکه‌ی بسته
    (+ هدیه) بدون پرداخت داده می‌شود. اپ و وب این مسیر را ندارند."""
    import hmac as _hmac

    if not getattr(g.user, "eitaa_user_id", None):
        return jsonify({"error": "discount is eitaa only"}), 403
    if not _setting_bool("eitaa_discount_enabled", False):
        return jsonify({"error": "discount is not enabled"}), 403
    body = request.json or {}
    pack = AppCoinPack.query.get(body.get("pack_id"))
    if pack is None or not pack.is_active:
        return jsonify({"error": "pack not found"}), 404
    expected = str(_setting_value("eitaa_discount_code", "") or "").strip()
    given = str(body.get("code") or "").strip()
    if not expected or not _hmac.compare_digest(
        given.upper(), expected.upper()
    ):
        return jsonify({"error": "invalid discount code"}), 422
    max_uses = _setting_int("eitaa_discount_max_uses")
    if not max_uses or max_uses <= 0:
        max_uses = 50
    used = AppPurchase.query.filter_by(
        gateway="eitaa_discount", status="consumed"
    ).count()
    mine = AppPurchase.query.filter_by(
        gateway="eitaa_discount", status="consumed", user_id=g.user.id
    ).count()
    if used >= max_uses or mine >= 3:
        return jsonify({"error": "discount code exhausted"}), 409
    purchase = AppPurchase(
        user_id=g.user.id,
        pack_id=pack.id,
        gateway="eitaa_discount",
        source="eitaa",
        amount_irr=0,
        status="pending",
    )
    db.session.add(purchase)
    db.session.commit()
    zibal_svc.settle_purchase(g.user, pack, purchase)
    return jsonify(
        {
            "ok": True,
            "purchase_id": purchase.id,
            "coins": pack.coins,
            "balance": coins_svc.get_balance(g.user),
        }
    )


@coins_bp.post("/coins/purchases/zibal")
@require_auth
def zibal_create_purchase():
    """ساخت پرداخت زیبال برای یک پک (نسخه‌ی ۱۷).

    ورودی: pack_id (+ fallback اختیاری). پک باید فعال و zibal_enabled
    باشد (وگرنه ۴۰۳ — مخفی‌کردن دکمه در اپ کافی نیست)؛ استثنا: وقتی
    درخواست fallback=true است و تنظیم show_fallback_button همان پک
    روشن است (دکمه‌ی جایگزین یک‌باره بعد از خطای بازار)، ساخت با
    پرچم خاموش هم مجاز است. v19 مایکت: وقتی درخواست از نسخه‌ی مایکت
    است، به‌جای پرچم‌های بازار، myket_zibal_enabled و
    show_fallback_button_myket همان پک خوانده می‌شوند (شاخه‌ی جدا؛
    چکِ بازار دست نمی‌خورد). اگر برای همین کاربر و همین پک
    یک خرید زیبال pending با trackId زنده هست، همان ردیف + آدرس
    برگردد (idempotency؛ درخواست دوم، درخواست دوم به زیبال نمی‌سازد).
    اگر ساخت درخواست در زیبال شکست بخورد، ردیف pendingِ ساخته‌شده
    حذف می‌شود (trackId ندارد و پولی هم نمی‌تواند جابه‌جا شده باشد —
    کاربر صفحه‌ی پرداخت را ندیده است).
    """
    if not (current_app.config.get("ZIBAL_MERCHANT") or ""):
        return jsonify({"error": "zibal is not configured"}), 503
    body = request.json or {}
    pack = AppCoinPack.query.get(body.get("pack_id"))
    if not pack or not pack.is_active:
        return jsonify({"error": "pack not found"}), 404
    is_fallback = bool(body.get("fallback", False))
    # فقط نسخه‌ی وب source="web" می‌فرستد تا صفحه‌ی نتیجه دکمه‌ی
    # برگشت به سایت بگیرد؛ اپ چیزی نمی‌فرستد و NULL می‌ماند.
    is_eitaa = body.get("store") == "eitaa" or body.get("source") == "eitaa"
    purchase_source = "eitaa" if is_eitaa else (
        "web" if body.get("source") == "web" else None
    )
    # v19 مایکت: شاخه‌ی جدا — وقتی درخواست از نسخه‌ی مایکت است، فقط
    # پرچم‌های مایکت (myket_zibal_enabled / show_fallback_button_myket)
    # خوانده می‌شوند و چکِ بازار اجرا نمی‌شود؛ وگرنه دقیقاً همان چکِ
    # قبلی بازار. (اپ استور را با درخواست می‌فرستد؛ نبودن آن یعنی
    # مسیر قدیمی بازار.) این if/elif لازم است چون شرط «اجازه» است نه
    # «رد»: اگر چکِ بازار اول اجرا شود، با خاموش‌بودن zibal_enabled
    # (پیش‌فرض) هر درخواست مایکت را ۴۰۳ می‌کند و تاگلِ مایکت بی‌اثر
    # می‌ماند.
    if is_eitaa:
        # برنامک ایتا: پرچم جدا (zibal_enabled_eitaa) و فقط کاربر
        # ایتایی؛ پرچم‌های پک بازار/مایکت دست نمی‌خورند.
        if not _setting_bool("zibal_enabled_eitaa", False) or not getattr(
            g.user, "eitaa_user_id", None
        ):
            return jsonify({"error": "zibal is not enabled for this pack"}), 403
    elif _valid_store(body) == "myket":
        if not getattr(pack, "myket_zibal_enabled", False) and not (
            is_fallback and getattr(pack, "show_fallback_button_myket", False)
        ):
            return jsonify({"error": "zibal is not enabled for this pack"}), 403
    elif not getattr(pack, "zibal_enabled", False) and not (
        is_fallback and getattr(pack, "show_fallback_button", False)
    ):
        return jsonify({"error": "zibal is not enabled for this pack"}), 403
    existing = (
        AppPurchase.query.filter_by(
            user_id=g.user.id, pack_id=pack.id, gateway="zibal", status="pending",
        )
        .filter(AppPurchase.zibal_track_id.isnot(None))
        # حذف منطقی (۲۰۲۶-۱۱-۲۲): ردیف حذف‌شده trackId زنده ندارد؛
        # اگر اینجا دیده شود، کاربر به آدرس پرداختِ منقضی‌شده‌ی قدیمی
        # فرستاده می‌شود به‌جای ساختن پرداخت تازه.
        .filter(AppPurchase.deleted_at.is_(None))
        .filter(
            AppPurchase.source.is_(None)
            if purchase_source is None
            else AppPurchase.source == purchase_source
        )
        .order_by(AppPurchase.id.desc())
        .first()
    )
    if existing is not None:
        return jsonify(
            {
                "purchase_id": existing.id,
                "payment_url": _zibal_go_url(existing.zibal_track_id),
                "status": "pending",
            }
        ), 200
    purchase = AppPurchase(
        user_id=g.user.id,
        pack_id=pack.id,
        amount_irr=pack.price_toman * 10,
        status="pending",
        gateway="zibal",
        source=purchase_source,
    )
    db.session.add(purchase)
    db.session.commit()
    try:
        track_id, _ = zibal_svc.create_payment(
            purchase.amount_irr,
            current_app.config.get("ZIBAL_CALLBACK_URL") or "",
            {
                "purchase_id": purchase.id,
                "pack_name": pack.name,
                "user_id": g.user.id,
                "mobile": getattr(g.user, "mobile", None),
            },
        )
    except zibal_svc.ZibalNotConfigured:
        db.session.delete(purchase)
        db.session.commit()
        return jsonify({"error": "zibal is not configured"}), 503
    except Exception as exc:
        db.session.delete(purchase)
        db.session.commit()
        current_app.logger.warning("zibal create failed: %s", exc)
        return jsonify({"error": "zibal request failed"}), 502
    purchase.zibal_track_id = track_id
    db.session.commit()
    return jsonify(
        {
            "purchase_id": purchase.id,
            "payment_url": _zibal_go_url(track_id),
            "status": "pending",
        }
    ), 201


# زیبال — مهلت وریفای مجدد (فیکس باگ ۷۵۴، ۲۰۲۶-۱۱-۱۹): خرید تازه‌تر از این
# با «پرداخت نشده» failed نمی‌شود؛ پرداخت ممکن است هنوز در حال تسویه باشد.
ZIBAL_RECHECK_GRACE_MINUTES = 30
# خرید زیبال با trackId تا این مدت قابل وریفای مجدد است (کالبک/ریچک/جارو)؛
# بعد از آن اگر پرداخت نشده بود حذف می‌شود (قانون ۱ ساعته، ۲۰۲۶-۱۱-۱۹).
ZIBAL_STALE_MINUTES = 60


def _zibal_purchase_is_fresh(purchase):
    """خرید تازه است؟ (کمتر از مهلت ریچک از ساختش گذشته باشد)."""
    if not purchase.created_at:
        return False
    return (datetime.datetime.utcnow() - purchase.created_at) < datetime.timedelta(
        minutes=ZIBAL_RECHECK_GRACE_MINUTES
    )


@coins_bp.route("/coins/purchases/zibal/callback", methods=["GET", "POST"])
def zibal_callback():
    """کالبک زیبال (عمومی؛ GET/POST): فقط شروع وریفای است؛ موفقیت
    فقط بعد از وریفای سروری با trackId + مبلغ یکسان ثبت می‌شود.
    تکرار کالبک (idempotent): ردیفِ تسویه‌شده دوباره شارژ نمی‌شود.
    خرید failed هم دوباره وریفای می‌شود (فیکس باگ ۷۵۴: ریچکِ زودهنگام
    نباید تسویه را برای همیشه ببندد). وریفای ناموفق قطعی برای خرید
    قدیمی → وضعیت failed؛ برای خرید تازه → pending می‌ماند تا
    recheck/جارو بعداً وریفای کند. خطای ارتباط → pending می‌ماند
    (نتیجه نامشخص) و کاربر با recheck دوباره چک می‌کند."""
    data = request.args.to_dict()
    if request.form:
        data.update(request.form.to_dict())
    if request.is_json:
        try:
            data.update(request.json or {})
        except Exception:
            pass
    track_id = data.get("trackId") or data.get("track_id") or data.get("TrackId")
    if not track_id:
        return _zibal_result_page(
            "پرداخت ناموفق",
            "شناسه‌ی پرداخت پیدا نشد.",
            False,
            "پولی از حساب شما کم نشده است.",
        )
    purchase = AppPurchase.query.filter_by(zibal_track_id=str(track_id)).first()
    if purchase is None:
        return _zibal_result_page(
            "پرداخت ناموفق",
            "پرداختی با این شناسه پیدا نشد.",
            False,
            "پولی از حساب شما کم نشده است.",
        )
    if purchase.status in ("verified", "consumed"):
        return _zibal_result_page(
            "پرداخت موفق شد",
            "سکه‌های شما شارژ شد.",
            True,
            (
                "به ایتا برگردید؛ سکه‌ها در برنامک چهره‌ساز اضافه شده است."
                if purchase.source == "eitaa"
                else "سکه‌ها به حساب شما اضافه شده است."
                if purchase.source == "web"
                else "به اپ چهره‌ساز برگردید؛ سکه‌ها همان‌جا به حساب شما اضافه شده است."
            ),
            source=purchase.source,
        )
    # خرید failed هم وریفای می‌شود (فیکس باگ ۷۵۴): اگر پرداخت واقعاً
    # انجام شده باشد، همین کالبک آن را تسویه می‌کند.
    try:
        result = zibal_svc.verify_payment(purchase.zibal_track_id, purchase.amount_irr)
    except zibal_svc.ZibalNotConfigured:
        _log_verify_attempt(
            purchase.user_id, purchase.pack_id, purchase.zibal_track_id,
            "zibal", False, "zibal is not configured", purchase.id,
        )
        return _zibal_result_page(
            "وضعیت پرداخت نامشخص",
            (
                "درگاه پرداخت در دسترس نیست؛ وضعیت را در نسخه‌ی وب بررسی کنید."
                if purchase.source == "web"
                else "درگاه پرداخت در دسترس نیست؛ وضعیت را در اپ بررسی کنید."
            ),
            False,
            (
                "وضعیت پرداخت را در نسخه‌ی وب بررسی کنید."
                if purchase.source == "web"
                else "وضعیت پرداخت را در اپ بررسی کنید."
            ),
            source=purchase.source,
        )
    except zibal_svc.ZibalError as exc:
        _log_verify_attempt(
            purchase.user_id, purchase.pack_id, purchase.zibal_track_id,
            "zibal", False, str(exc), purchase.id,
        )
        return _zibal_result_page(
            "وضعیت پرداخت نامشخص",
            (
                "نتیجه‌ی پرداخت مشخص نشد؛ وضعیت را در نسخه‌ی وب بررسی کنید."
                if purchase.source == "web"
                else "نتیجه‌ی پرداخت مشخص نشد؛ وضعیت را در اپ بررسی کنید."
            ),
            False,
            (
                "وضعیت پرداخت را در نسخه‌ی وب بررسی کنید."
                if purchase.source == "web"
                else "وضعیت پرداخت را در اپ بررسی کنید."
            ),
            source=purchase.source,
        )
    if result["paid"]:
        user = AppUser.query.get(purchase.user_id)
        pack = AppCoinPack.query.get(purchase.pack_id)
        zibal_svc.settle_purchase(user, pack, purchase)
        _log_verify_attempt(
            purchase.user_id, purchase.pack_id, purchase.zibal_track_id,
            "zibal", True, None, purchase.id,
        )
        return _zibal_result_page(
            "پرداخت موفق شد",
            "سکه‌های شما شارژ شد.",
            True,
            (
                "به ایتا برگردید؛ سکه‌ها در برنامک چهره‌ساز اضافه شده است."
                if purchase.source == "eitaa"
                else "سکه‌ها به حساب شما اضافه شده است."
                if purchase.source == "web"
                else "به اپ چهره‌ساز برگردید؛ سکه‌ها همان‌جا به حساب شما اضافه شده است."
            ),
            source=purchase.source,
        )
    if _zibal_purchase_is_fresh(purchase):
        # خرید تازه است و پرداخت ممکن است هنوز در حال تسویه باشد؛
        # failed نمی‌کنیم تا recheck/جارو بعداً وریفای کند.
        _log_verify_attempt(
            purchase.user_id, purchase.pack_id, purchase.zibal_track_id,
            "zibal", False, "zibal verify: not paid (fresh, left pending)", purchase.id,
        )
        return _zibal_result_page(
            "وضعیت پرداخت نامشخص",
            (
                "نتیجه‌ی پرداخت مشخص نشد؛ وضعیت را در نسخه‌ی وب بررسی کنید."
                if purchase.source == "web"
                else "نتیجه‌ی پرداخت مشخص نشد؛ وضعیت را در اپ بررسی کنید."
            ),
            False,
            (
                "وضعیت پرداخت را در نسخه‌ی وب بررسی کنید."
                if purchase.source == "web"
                else "وضعیت پرداخت را در اپ بررسی کنید."
            ),
            source=purchase.source,
        )
    purchase.status = "failed"
    db.session.commit()
    _log_verify_attempt(
        purchase.user_id, purchase.pack_id, purchase.zibal_track_id,
        "zibal", False, "zibal verify: not paid", purchase.id,
    )
    return _zibal_result_page(
        "پرداخت ناموفق",
        "پرداخت کامل نشد.",
        False,
        "پولی از حساب شما کم نشده است.",
        source=purchase.source,
    )


@coins_bp.post("/coins/purchases/<int:purchase_id>/zibal/recheck")
@require_auth
def zibal_recheck(purchase_id):
    """بررسی دوباره‌ی پرداخت زیبال (مسیر بازیابی اپ — G1): وقتی کالبک
    کاربر را به اپ برنگرداند، اپ با همین endpoint وضعیت را می‌پرسد.
    خرید failed هم دوباره وریفای می‌شود (فیکس باگ ۷۵۴). خرید تازه
    با «پرداخت نشده» failed نمی‌شود — pending می‌ماند."""
    purchase = AppPurchase.query.get(purchase_id)
    if not purchase or purchase.user_id != g.user.id:
        return jsonify({"error": "purchase not found"}), 404
    if getattr(purchase, "gateway", "bazaar") != "zibal" or not purchase.zibal_track_id:
        return jsonify({"error": "not a zibal purchase"}), 400
    if purchase.status in ("verified", "consumed"):
        return jsonify(
            {
                "id": purchase.id,
                "status": purchase.status,
                "balance": coins_svc.get_balance(g.user),
            }
        )
    # خرید failed هم دوباره وریفای می‌شود (فیکس باگ ۷۵۴).
    try:
        result = zibal_svc.verify_payment(purchase.zibal_track_id, purchase.amount_irr)
    except zibal_svc.ZibalNotConfigured:
        return jsonify({"error": "zibal is not configured"}), 503
    except zibal_svc.ZibalError:
        return jsonify({"error": "zibal unreachable", "status": "pending"}), 502
    if result["paid"]:
        user = AppUser.query.get(purchase.user_id)
        pack = AppCoinPack.query.get(purchase.pack_id)
        _, already, gift = zibal_svc.settle_purchase(user, pack, purchase)
        _log_verify_attempt(
            g.user.id, purchase.pack_id, purchase.zibal_track_id,
            "zibal", True, None, purchase.id,
        )
        return jsonify(
            {
                "id": purchase.id,
                "status": purchase.status,
                "gift_coins": gift,
                "already_credited": already,
                "balance": coins_svc.get_balance(g.user),
            }
        )
    if _zibal_purchase_is_fresh(purchase):
        # خرید تازه است و پرداخت ممکن است هنوز در حال تسویه باشد؛
        # failed نمی‌کنیم تا کالبک/جارو بعداً وریفای کند.
        _log_verify_attempt(
            g.user.id, purchase.pack_id, purchase.zibal_track_id,
            "zibal", False, "zibal verify: not paid (fresh, left pending)", purchase.id,
        )
        return jsonify(
            {
                "id": purchase.id,
                "status": "pending",
                "balance": coins_svc.get_balance(g.user),
            }
        )
    purchase.status = "failed"
    db.session.commit()
    _log_verify_attempt(
        g.user.id, purchase.pack_id, purchase.zibal_track_id,
        "zibal", False, "zibal verify: not paid", purchase.id,
    )
    return jsonify(
        {
            "id": purchase.id,
            "status": "failed",
            "balance": coins_svc.get_balance(g.user),
        }
    )


@coins_bp.get("/coins/purchases/zibal/go/<track_id>")
def zibal_go(track_id):
    """صفحه‌ی واسط Referer (G2): زیبال موقع فرود روی درگاه، Referer
    غیرخالی می‌خواهد؛ اپ این آدرس را باز می‌کند، نه آدرس خام درگاه را."""
    url = "https://gateway.zibal.ir/start/{}".format(track_id)
    return (
        '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta http-equiv="refresh" content="0; url=' + url + '">'
        "<title>در حال انتقال به درگاه پرداخت…</title></head>"
        '<body style="font-family:Tahoma,sans-serif;text-align:center;padding:48px 16px">'
        "<p>در حال انتقال به درگاه پرداخت…</p>"
        '<p><a href="' + url + '">اگر منتقل نشدید، اینجا را بزنید.</a></p>'
        "</body></html>"
    )


# ---------------- purchases: verify + pending + ledger ----------------


def _log_verify_attempt(user_id, pack_id, purchase_token, store, success,
                        error, pending_id):
    """یک ردیف در app_verify_attempts؛ هر تلاش وریفای (موفق/ناموفق) یکی.
    خطای لاگ نباید وریفای را خراب کند، پس جداگانه commit می‌شود."""
    try:
        db.session.add(
            AppVerifyAttempt(
                user_id=user_id,
                pack_id=pack_id,
                purchase_token=purchase_token,
                store=store,
                success=bool(success),
                error=(str(error)[:500] if error else None),
                pending_id=pending_id,
            )
        )
        db.session.commit()
    except Exception:
        db.session.rollback()


@coins_bp.post("/coins/purchases/verify")
@require_auth
def verify_purchase_route():
    """وریفای خرید بازار یا مایکت و شارژ سکه (idempotent).

    ورودی: pack_id، purchase_token، purchase_data (JSON خام استور)،
    signature، و (نسخه‌ی ۱۶، اختیاری) pending_id — شناسه‌ی ردیف pending
    که اپ موقع tap-buy ساخته بود؛ سرور همان ردیف را به توکن وصل می‌کند
    به‌جای ساختن ردیف تازه. اپ استور را نمی‌فرستد؛ سرور اول با کلید
    بازار امضا را چک می‌کند و فقط اگر امضا با کلید بازار نخواند، با
    کلید مایکت امتحان می‌کند (هر دو استور همان پک‌ها و همان SKUها را
    دارند). بعد از وریفای موفق، اپ باید خرید را در استورش consume کند
    تا همان پک بلافاصله دوباره قابل خرید باشد.
    هر تلاش (موفق و هر شاخه‌ی خطا) یک ردیف در app_verify_attempts
    می‌گیرد.
    """
    body = request.json or {}
    pack = AppCoinPack.query.get(body.get("pack_id"))
    pack_id = pack.id if pack else body.get("pack_id")
    try:
        pack_id = int(pack_id) if pack_id is not None else None
    except (TypeError, ValueError):
        pack_id = None
    purchase_token = body.get("purchase_token")
    pending_id = body.get("pending_id")
    if pending_id is not None:
        try:
            pending_id = int(pending_id)
        except (TypeError, ValueError):
            _log_verify_attempt(
                g.user.id, pack_id, purchase_token, None, False,
                "pending_id must be an integer", None,
            )
            return jsonify({"error": "pending_id must be an integer"}), 400
    if pack is not None and not pack.is_active:
        _log_verify_attempt(
            g.user.id, pack_id, purchase_token, None, False,
            "pack not found", pending_id,
        )
        return jsonify({"error": "pack not found"}), 404
    try:
        purchase, already, gift_granted = bazaar_svc.verify_purchase(
            g.user,
            pack,
            purchase_token,
            body.get("purchase_data") or "",
            body.get("signature") or "",
            pending_id=pending_id,
        )
        store = "bazaar"
    except ValueError as exc:
        # فقط عدم تطابق امضا به مایکت می‌افتد؛ بقیه‌ی خطاها (توکنِ
        # کاربر دیگر، خرید ناتمام، عدم تطابق SKU، pending نامعتبر)
        # همان‌جا ۴۰۰ می‌شوند.
        if str(exc) != "invalid bazaar signature":
            _log_verify_attempt(
                g.user.id, pack_id, purchase_token, "bazaar", False,
                str(exc), pending_id,
            )
            # پک برای این استور خاموش است → ۴۰۳ (بقیه‌ی خطاهای
            # وریفای ۴۰۰ می‌مانند).
            status = 403 if str(exc) == "pack not enabled for this store" else 400
            return jsonify({"error": str(exc)}), status
        try:
            purchase, already, gift_granted = myket_svc.verify_purchase(
                g.user,
                pack,
                purchase_token,
                body.get("purchase_data") or "",
                body.get("signature") or "",
                pending_id=pending_id,
            )
            store = "myket"
        except ValueError as exc2:
            _log_verify_attempt(
                g.user.id, pack_id, purchase_token, "myket", False,
                str(exc2), pending_id,
            )
            # پک برای این استور خاموش است → ۴۰۳ (بقیه‌ی خطاهای
            # وریفای ۴۰۰ می‌مانند).
            status = 403 if str(exc2) == "pack not enabled for this store" else 400
            return jsonify({"error": str(exc2)}), status
        except RuntimeError as exc2:
            _log_verify_attempt(
                g.user.id, pack_id, purchase_token, "myket", False,
                str(exc2), pending_id,
            )
            return jsonify({"error": str(exc2)}), 503
    except RuntimeError as exc:
        _log_verify_attempt(
            g.user.id, pack_id, purchase_token, "bazaar", False,
            str(exc), pending_id,
        )
        return jsonify({"error": str(exc)}), 503
    _log_verify_attempt(
        g.user.id, purchase.pack_id, purchase_token, store, True, None,
        pending_id,
    )
    resp_pack = AppCoinPack.query.get(purchase.pack_id)
    return jsonify(
        {
            "id": purchase.id,
            "status": purchase.status,
            "coins": resp_pack.coins if resp_pack else 0,
            "gift_coins": gift_granted,
            "already_credited": already,
            "balance": coins_svc.get_balance(g.user),
        }
    )


@coins_bp.get("/coins/purchases/pending")
@require_auth
def pending_purchases():
    rows = (
        AppPurchase.query.filter_by(user_id=g.user.id, status="pending")
        .filter(AppPurchase.deleted_at.is_(None))
        .order_by(AppPurchase.id.desc())
        .all()
    )
    return jsonify(
        [
            {
                "id": r.id,
                "pack_id": r.pack_id,
                "amount_irr": r.amount_irr,
                "purchase_token": r.bazaar_purchase_token,
                "gateway": getattr(r, "gateway", "bazaar"),
                "zibal_track_id": getattr(r, "zibal_track_id", None),
            }
            for r in rows
        ]
    )


@coins_bp.get("/coins/purchases/mine")
@require_auth
def my_purchases():
    """سابقه‌ی پرداخت‌های خود کاربر (برای بخش سابقه پرداخت پروفایل)."""
    rows = (
        AppPurchase.query.filter_by(user_id=g.user.id)
        .filter(AppPurchase.deleted_at.is_(None))
        .order_by(AppPurchase.id.desc())
        .limit(50)
        .all()
    )
    packs = {pk.id: pk for pk in AppCoinPack.query.all()}
    return jsonify(
        [
            {
                "id": r.id,
                "pack_name": packs[r.pack_id].name if r.pack_id in packs else "",
                "coins": packs[r.pack_id].coins if r.pack_id in packs else 0,
                "amount_irr": r.amount_irr,
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "created_at_fa": _fa_dt(r.created_at),
            }
            for r in rows
        ]
    )


@coins_bp.get("/coins/ledger")
@require_auth
def coin_ledger():
    rows = (
        AppCoinLedger.query.filter_by(user_id=g.user.id)
        .order_by(AppCoinLedger.id.desc())
        .limit(50)
        .all()
    )
    return jsonify(
        [
            {
                "id": r.id,
                "delta": r.delta,
                "reason": r.reason,
                "ref_type": r.ref_type,
                "ref_id": r.ref_id,
            }
            for r in rows
        ]
    )


# ---------------- admin: models ----------------


def _model_public(m):
    cfg = m.config_json or {}
    prov = cfg.get("__provider__") or {}
    return {
        "id": m.id,
        "kind": m.kind,
        "name": m.name,
        "slug": m.slug,
        "provider": m.provider,
        "provider_type": m.provider_type,
        "provider_model_name": m.provider_model_name,
        # base_url مثل نورا از __provider__ می‌آید؛ ستون fallback است.
        "base_url": prov.get("base_url") or m.base_url,
        # پروکسی دانلود خروجیِ همین مدل (اختیاری؛ خالی = دانلود مستقیم).
        "proxy_url": prov.get("proxy_url") or "",
        "capability": m.capability,
        "pricing_type": m.pricing_type,
        "tokenizer_encoding": m.tokenizer_encoding,
        "description": m.description,
        "default_max_output_tokens": m.default_max_output_tokens,
        "max_prompt_chars": m.max_prompt_chars,
        "max_history_messages": m.max_history_messages,
        "max_history_tokens": m.max_history_tokens,
        "is_active": bool(m.is_active),
        # کلید هرگز برگردانده نمی‌شود؛ فقط بودنش اعلام می‌شود.
        "has_credentials": bool(prov.get("api_key") or cfg.get("api_key")),
    }


# Reserved config_json key holding form-provided provider credentials (Nourai).
_PROVIDER_CREDS_KEY = "__provider__"


def _extract_provider_creds(config_json):
    """(base_url, api_key) stored on the model via the admin form."""
    creds = (config_json or {}).get(_PROVIDER_CREDS_KEY) or {}
    return (creds.get("base_url") or "", creds.get("api_key") or "")


def _store_provider_creds(config_json, base_url, api_key, proxy_url=None):
    """Merge form-provided credentials into config_json (write path only).

    The reserved __provider__ key can only be written through the dedicated
    base_url/api_key/proxy_url fields, never via raw config_json
    (Nourai's rule). proxy_url=None یعنی دست‌نخورده بماند؛ رشته‌ی خالی
    یعنی پروکسی این مدل پاک شود (دانلود مستقیم).
    """
    cfg = dict(config_json or {})
    creds = dict(cfg.get(_PROVIDER_CREDS_KEY) or {})
    if base_url is not None:
        creds["base_url"] = base_url
    if api_key:
        creds["api_key"] = api_key
    if proxy_url is not None:
        creds["proxy_url"] = proxy_url
    cfg[_PROVIDER_CREDS_KEY] = creds
    return cfg


def _valid_proxy_url(value):
    """پروکسی دانلود فقط https با هاست واقعی؛ خالی یعنی بدون پروکسی."""
    if not value:
        return True
    from urllib.parse import urlparse

    parsed = urlparse(str(value).strip())
    return parsed.scheme == "https" and bool(parsed.hostname)


def _slugify(text):
    out = []
    for ch in (text or "").lower():
        out.append(ch if ch.isalnum() else "-")
    return "".join(out).strip("-") or "model"


def _current_admin_id():
    """id کاربر ادمین فعلی از روی JWT لاگین؛ برای لاگین توکنی None."""
    tok = request.headers.get("X-Admin-Token", "")
    try:
        payload = jwt.decode(
            tok, current_app.config["SECRET_KEY"], algorithms=["HS256"]
        )
        if payload.get("admin") and payload.get("admin_user"):
            u = AppAdminUser.query.filter_by(username=payload["admin_user"]).first()
            return u.id if u else None
    except Exception:
        pass
    return None


def _page_params(default_size=50):
    try:
        page = max(int(request.args.get("page", 1)), 1)
    except ValueError:
        page = 1
    try:
        page_size = min(max(int(request.args.get("page_size", default_size)), 1), 200)
    except ValueError:
        page_size = default_size
    return page, page_size


def _paginate(query, default_size=50):
    """صفحه‌بندی مثل نورا: ?page=&page_size= (سقف ۲۰۰)."""
    page, page_size = _page_params(default_size)
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return items, {"total": total, "page": page, "page_size": page_size}


def _paginate_list(items, default_size=50):
    """صفحه‌بندی روی لیستِ از پیش فیلترشده: total فقط ردیف‌های
    دیده‌شده را می‌شمارد. برای لیست‌هایی که فیلترِ وجودِ فایل روی
    دیسک (ردیف مرده) در پایتون اعمال می‌شود، total باید بعد از
    فیلتر حساب شود — وگرنه صفحه‌ها کوتاه برمی‌گردند و total ردیف‌های
    پنهان را هم می‌شمارد."""
    page, page_size = _page_params(default_size)
    total = len(items)
    start = (page - 1) * page_size
    return items[start:start + page_size], {"total": total, "page": page, "page_size": page_size}


# سهمیه روزانه مدل‌های رایگان کلادفلر (تخمین؛ سقف دقیق نورون سمت کلادفلر
# است و از داده‌ی ما معلوم نیست). بیشترین عکس موفق یک روز ۹۳ بود.
_CLOUDFLARE_DAILY_CAP_ESTIMATE = 93
# ریست سهمیه روزانه، به وقت تهران.
_CLOUDFLARE_RESET_TEHRAN = "03:30"


def _cloudflare_quotas():
    """باقی‌مانده امروز + وضعیت هر مدل رایگان کلادفلر.

    429 یعنی سهمیه روزانه تمام شده. خطای مدل اصلی هدیه در ردیف ثبت
    نمی‌شود (تلاش دوباره روی جایگزین می‌رود و خطای آن می‌ماند)؛ پس مدلی
    که امروز استفاده شده و از آخرین 429 موفق نداشته، تمام‌شده حساب
    می‌شود. مدلی که امروز اصلا استفاده نشده، تمام‌شده حساب نمی‌شود
    (مدل تازه‌ساخته سهمیه کامل دارد).
    """
    day_start = datetime.datetime.utcnow().replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    cf_ids = [
        m.id
        for m in AppModel.query.filter(
            AppModel.provider_type == "cloudflare_workers_ai"
        ).all()
    ]
    if not cf_ids:
        return {}
    done = {
        mid: c
        for mid, c in db.session.query(
            AppGeneration.model_id, func.count(AppGeneration.id)
        )
        .filter(
            AppGeneration.model_id.in_(cf_ids),
            AppGeneration.status == "done",
            AppGeneration.created_at >= day_start,
        )
        .group_by(AppGeneration.model_id)
        .all()
    }
    # آخرین 429 هر مدل جدا: 429 یک مدل نباید مدل دیگر را تمام‌شده
    # نشان بدهد (مدل 9 در 2026-11-21 با وجود 2 موفقیت، فقط چون بعد از
    # 429 مدل 8 موفقی نداشت، 0 نشان داده می‌شد).
    last_429 = {
        mid: ts
        for mid, ts in db.session.query(
            AppGeneration.model_id, func.max(AppGeneration.created_at)
        )
        .filter(
            AppGeneration.model_id.in_(cf_ids),
            AppGeneration.status == "failed",
            AppGeneration.created_at >= day_start,
            AppGeneration.error_message.like("%daily free allocation%"),
        )
        .group_by(AppGeneration.model_id)
        .all()
    }
    last_done = {
        mid: ts
        for mid, ts in db.session.query(
            AppGeneration.model_id, func.max(AppGeneration.created_at)
        )
        .filter(
            AppGeneration.model_id.in_(cf_ids),
            AppGeneration.status == "done",
            AppGeneration.created_at >= day_start,
        )
        .group_by(AppGeneration.model_id)
        .all()
    }
    attempts = {
        mid: c
        for mid, c in db.session.query(
            AppGeneration.model_id, func.count(AppGeneration.id)
        )
        .filter(
            AppGeneration.model_id.in_(cf_ids),
            AppGeneration.created_at >= day_start,
        )
        .group_by(AppGeneration.model_id)
        .all()
    }
    out = {}
    for mid in cf_ids:
        d = done.get(mid, 0)
        m429 = last_429.get(mid)
        exhausted = bool(
            m429
            and attempts.get(mid, 0) > 0
            and (last_done.get(mid) is None or last_done[mid] <= m429)
        )
        out[mid] = {
            "done_today": d,
            "remaining_today": (
                0 if exhausted else max(0, _CLOUDFLARE_DAILY_CAP_ESTIMATE - d)
            ),
            "exhausted": exhausted,
            "reset_tehran": _CLOUDFLARE_RESET_TEHRAN,
        }
    return out


@admin_bp.get("/admin/models")
@require_admin
def admin_list_models():
    models = AppModel.query.order_by(AppModel.id).all()
    quotas = _cloudflare_quotas()
    out = []
    for m in models:
        d = _model_public(m)
        if m.id in quotas:
            d["quota"] = quotas[m.id]
        out.append(d)
    return jsonify(out)


@admin_bp.patch("/admin/models/<int:model_id>")
@require_admin
def admin_update_model(model_id):
    """فرم مدل ادمین خود اپ، مثل نورا: کلید write-only است؛ اگر api_key
    فرستاده نشود، مقدار قبلی می‌ماند. __provider__ فقط از راه فیلدهای
    base_url/api_key نوشته می‌شود، هرگز از راه config_json خام."""
    m = AppModel.query.get(model_id)
    if not m:
        return jsonify({"error": "model not found"}), 404
    body = request.json or {}
    for field in (
        "name",
        "provider",
        "provider_type",
        "provider_model_name",
        "pricing_type",
        "tokenizer_encoding",
        "description",
        "default_max_output_tokens",
        "max_prompt_chars",
        "max_history_messages",
        "max_history_tokens",
    ):
        if field in body:
            setattr(m, field, body[field])
    if "capability" in body and body["capability"] not in (
        "generate_image",
        "edit_image",
        "image",
        "text",
    ):
        return jsonify({"error": "invalid capability"}), 400
    if body.get("capability") in ("generate_image", "edit_image", "image", "text"):
        m.capability = body["capability"]
    if "is_active" in body:
        m.is_active = bool(body["is_active"])
        # شرط تک‌مدل برداشته شد (تصمیم مالک، 2026-11-11): همه‌ی مدل‌ها
        # می‌توانند هم‌زمان فعال باشند؛ مدل اصلی و هدیه از راه دو
        # سلکتور نقش در ادمین تعیین می‌شوند، نه با فعال/غیرفعال.
    if "config_json" in body and isinstance(body["config_json"], dict):
        incoming = {
            k: v for k, v in body["config_json"].items() if k != _PROVIDER_CREDS_KEY
        }
        cfg = dict(m.config_json or {})
        cfg.update(incoming)
        m.config_json = cfg
    if "proxy_url" in body and not _valid_proxy_url(body.get("proxy_url")):
        return jsonify({"error": "proxy_url must be an https url"}), 400
    if (
        body.get("base_url") is not None
        or body.get("api_key")
        or "proxy_url" in body
    ):
        m.config_json = _store_provider_creds(
            m.config_json,
            body.get("base_url"),
            body.get("api_key"),
            (body.get("proxy_url") or "").strip()
            if "proxy_url" in body
            else None,
        )
        if body.get("base_url") is not None:
            m.base_url = body["base_url"]
    db.session.commit()
    return jsonify(_model_public(m))


@admin_bp.delete("/admin/models/<int:model_id>")
@require_admin
def admin_delete_model(model_id):
    """حذف مدل از ادمین (۲۰۲۶-۱۲-۱۷). اگر مدل در تنظیمات نقش دارد
    (اصلی/جایگزین/هدیه) حذف رد می‌شود تا تولید نشکند."""
    m = AppModel.query.get(model_id)
    if not m:
        return jsonify({"error": "model not found"}), 404
    role_keys = ("main_image_model_id", "main_image_model_id_2",
                 "gift_image_model_id", "gift_image_model_id_2",
                 "gift_image_model_id_3", "gift_image_model_id_4",
                 "gift_image_model_id_5",
                 "prompt_improve_model_id",
                 "prompt_improve_backup_model_id")
    for k in role_keys:
        row = AppSetting.query.get(k)
        if row and str(row.value or "") == str(model_id):
            return jsonify({"error": "model is in use in settings: " + k}), 409
    db.session.delete(m)
    db.session.commit()
    return jsonify({"ok": True, "deleted": model_id})


# ---------------- public trends (home, no auth) ----------------


@content_bp.get("/trends")
def list_trends_public():
    """ترندها برای خانه‌ی اپ؛ بدون احراز هویت (کاربر لاگین‌نکرده هم
    خانه را می‌بیند). مرتب بر اساس sort_order؛ world_ids به ترتیب
    sort_order عضویت (پس از مرتب‌سازی ادمین)، در صورت تساوی id ردیف.
    شکل پاسخ مثل قبل است؛ فقط ترتیب idها عوض می‌شود."""
    trends = (AppTrend.query.filter(AppTrend.is_active.is_(True))
              .order_by(AppTrend.sort_order, AppTrend.id).all())
    hidden_ids = set()
    if _is_eitaa_client():
        trends = [
            t for t in trends
            if not any(k in (t.name or "") for k in EITAA_HIDDEN_TREND_KEYWORDS)
        ]
        hidden_ids = _eitaa_hidden_world_ids()
    out = []
    for t in trends:
        rows = (
            AppTrendWorld.query.filter_by(trend_id=t.id)
            .order_by(AppTrendWorld.sort_order, AppTrendWorld.id)
            .all()
        )
        out.append(
            {
                "id": t.id,
                "name": t.name,
                "key": t.key,
                "sort_order": t.sort_order,
                "display_type": t.display_type,
                # نسخه‌ی ۱۰، افزایشی: اپ‌های قدیمی نمی‌شناسند و دایره‌ی ساده نشان می‌دهند.
                "show_ring": bool(t.show_ring),
                "world_ids": [r.world_id for r in rows if r.world_id not in hidden_ids],
            }
        )
    return jsonify(out)


# ---------------- admin: trends ----------------
# ترند مستقل + همگام‌سازی پرچم‌های دنیا: ۴ ترند seeded با key به
# پرچم‌های is_*_trend دنیا وصل‌اند. بخش‌های خانه از روی پرچم‌ها
# خوانده می‌شوند، پس attach/detach/delete ترند seeded و ذخیره‌ی
# دنیا از راه فرم، هر دو طرف (پرچم و عضویت) را همگام نگه می‌دارند.

SEEDED_TREND_FLAGS = {
    "instagram": "is_instagram_trend",
    "iranian": "is_iranian_trend",
    "sport": "is_sport_trend",
    "seasonal": "is_seasonal_trend",
}


def _trend_admin(t):
    rows = (
        AppTrendWorld.query.filter_by(trend_id=t.id)
        .order_by(AppTrendWorld.sort_order, AppTrendWorld.id)
        .all()
    )
    worlds = (
        {w.id: w for w in AppWorld.query.filter(
            AppWorld.id.in_([r.world_id for r in rows])
        ).all()}
        if rows
        else {}
    )
    members = [
        {"id": r.world_id, "name": worlds[r.world_id].name}
        for r in rows
        if r.world_id in worlds
    ]
    return {
        "id": t.id,
        "name": t.name,
        "key": t.key,
        "sort_order": t.sort_order,
        "display_type": t.display_type,
        "show_ring": bool(t.show_ring),
        "is_active": bool(t.is_active),
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "world_ids": [m["id"] for m in members],
        "worlds": members,
        "member_count": len(members),
    }


def _valid_display_type(value):
    return value in ("card", "round")


def _next_trend_sort_order(trend_id):
    """ترتیب عضویت تازه در یک ترند: یکی بعد از بزرگ‌ترین sort_order
    فعلی (عضویت‌های قدیمی ترتیبشان را نگه می‌دارند)."""
    max_order = (
        db.session.query(db.func.max(AppTrendWorld.sort_order))
        .filter(AppTrendWorld.trend_id == trend_id)
        .scalar()
    )
    return 0 if max_order is None else max_order + 1


def _sync_world_trend_memberships(world):
    """عضویت‌های ۴ ترند seeded را با پرچم‌های فعلی دنیا همگام می‌کند.

    فقط وقتی ردیف ترند seeded وجود دارد کاری می‌کند؛ نبودنش (پیش از
    مهاجرت/seed) یعنی هیچ عضویتی ساخته/حذف نمی‌شود.
    """
    for key, flag in SEEDED_TREND_FLAGS.items():
        trend = AppTrend.query.filter_by(key=key).first()
        if not trend:
            continue
        member = AppTrendWorld.query.filter_by(
            trend_id=trend.id, world_id=world.id
        ).first()
        if getattr(world, flag):
            if member is None:
                db.session.add(
                    AppTrendWorld(
                        trend_id=trend.id,
                        world_id=world.id,
                        sort_order=_next_trend_sort_order(trend.id),
                    )
                )
        elif member is not None:
            db.session.delete(member)


def _set_world_trend_flag(world, trend_key, value):
    flag = SEEDED_TREND_FLAGS.get(trend_key)
    if flag:
        setattr(world, flag, bool(value))


@admin_bp.get("/admin/trends")
@require_admin
def admin_list_trends():
    # ترتیب بخش‌ها: sort_order صعودی، بعد id (تعیین‌کننده برای تساوی‌ها).
    # این همان ترتیبی است که GET /trends عمومی هم برمی‌گرداند.
    trends = AppTrend.query.order_by(AppTrend.sort_order, AppTrend.id).all()
    return jsonify([_trend_admin(t) for t in trends])


@admin_bp.post("/admin/trends")
@require_admin
def admin_create_trend():
    body = request.json or {}
    if not (body.get("name") or "").strip():
        return jsonify({"error": "name required"}), 400
    display_type = body.get("display_type", "card")
    if not _valid_display_type(display_type):
        return jsonify({"error": "display_type must be card or round"}), 400
    if body.get("sort_order") is None:
        max_order = db.session.query(db.func.max(AppTrend.sort_order)).scalar()
        sort_order = (max_order or 0) + 1
    else:
        try:
            sort_order = int(body["sort_order"])
        except (TypeError, ValueError):
            return jsonify({"error": "sort_order must be int"}), 400
    t = AppTrend(
        name=body["name"].strip(),
        key=None,
        sort_order=sort_order,
        display_type=display_type,
        show_ring=bool(body.get("show_ring", True)),
    )
    db.session.add(t)
    db.session.commit()
    return jsonify(_trend_admin(t)), 201


@admin_bp.put("/admin/trends/<int:trend_id>")
@require_admin
def admin_update_trend(trend_id):
    t = AppTrend.query.get(trend_id)
    if not t:
        return jsonify({"error": "trend not found"}), 404
    body = request.json or {}
    if "name" in body:
        if not (body["name"] or "").strip():
            return jsonify({"error": "name required"}), 400
        t.name = body["name"].strip()
    if "display_type" in body:
        if not _valid_display_type(body["display_type"]):
            return jsonify({"error": "display_type must be card or round"}), 400
        t.display_type = body["display_type"]
    if "show_ring" in body:
        t.show_ring = bool(body["show_ring"])
    if "is_active" in body:
        t.is_active = bool(body["is_active"])
    if "sort_order" in body:
        try:
            t.sort_order = int(body["sort_order"])
        except (TypeError, ValueError):
            return jsonify({"error": "sort_order must be int"}), 400
    db.session.commit()
    return jsonify(_trend_admin(t))


@admin_bp.post("/admin/trends/<int:trend_id>/worlds")
@require_admin
def admin_trend_attach_world(trend_id):
    t = AppTrend.query.get(trend_id)
    if not t:
        return jsonify({"error": "trend not found"}), 404
    world = AppWorld.query.get((request.json or {}).get("world_id"))
    if not world:
        return jsonify({"error": "world not found"}), 404
    if AppTrendWorld.query.filter_by(
        trend_id=t.id, world_id=world.id
    ).first() is None:
        db.session.add(
            AppTrendWorld(
                trend_id=t.id,
                world_id=world.id,
                sort_order=_next_trend_sort_order(t.id),
            )
        )
    _set_world_trend_flag(world, t.key, True)
    db.session.commit()
    return jsonify(_trend_admin(t))


@admin_bp.post("/admin/trends/<int:trend_id>/order")
@require_admin
def admin_reorder_trend(trend_id):
    """ذخیره‌ی ترتیب دنیاها داخل یک ترند (ادمین با کشیدن چیپ‌ها).
    world_ids باید دقیقاً همه‌ی اعضا را یک بار فهرست کند."""
    t = AppTrend.query.get(trend_id)
    if not t:
        return jsonify({"error": "trend not found"}), 404
    body = request.json or {}
    world_ids = body.get("world_ids")
    if not isinstance(world_ids, list) or not all(
        isinstance(x, int) for x in world_ids
    ):
        return jsonify({"error": "world_ids must be a list of ints"}), 400
    members = AppTrendWorld.query.filter_by(trend_id=t.id).all()
    member_ids = {m.world_id for m in members}
    if set(world_ids) != member_ids or len(world_ids) != len(member_ids):
        return jsonify(
            {"error": "world_ids must list all members exactly once"}
        ), 400
    by_world = {m.world_id: m for m in members}
    for index, wid in enumerate(world_ids):
        by_world[wid].sort_order = index
    db.session.commit()
    return jsonify(_trend_admin(t))


@admin_bp.delete("/admin/trends/<int:trend_id>/worlds/<int:world_id>")
@require_admin
def admin_trend_detach_world(trend_id, world_id):
    t = AppTrend.query.get(trend_id)
    if not t:
        return jsonify({"error": "trend not found"}), 404
    world = AppWorld.query.get(world_id)
    if not world:
        return jsonify({"error": "world not found"}), 404
    member = AppTrendWorld.query.filter_by(
        trend_id=t.id, world_id=world.id
    ).first()
    if member is not None:
        db.session.delete(member)
    _set_world_trend_flag(world, t.key, False)
    db.session.commit()
    return jsonify(_trend_admin(t))


@admin_bp.delete("/admin/trends/<int:trend_id>")
@require_admin
def admin_delete_trend(trend_id):
    t = AppTrend.query.get(trend_id)
    if not t:
        return jsonify({"error": "trend not found"}), 404
    members = AppTrendWorld.query.filter_by(trend_id=t.id).all()
    if t.key in SEEDED_TREND_FLAGS:
        for m in members:
            world = AppWorld.query.get(m.world_id)
            if world:
                _set_world_trend_flag(world, t.key, False)
    for m in members:
        db.session.delete(m)
    db.session.delete(t)
    db.session.commit()
    return jsonify({"ok": True})


# ---------------- admin: تازه‌های هفته ----------------
# دخالت ادمین در فهرست خودکار تازه‌ها: pin = همیشه در تازه‌ها،
# hide = هرگز در تازه‌ها. نبودن ردیف یعنی خودکار. اپ‌های قدیمی
# پرچم‌های تازه‌ی /worlds را نمی‌شناسند و تازه‌ها را مثل قبل حساب
# می‌کنند؛ اپ نسخه‌ی ۱۰ پرچم‌ها را اعمال می‌کند.


@admin_bp.get("/admin/fresh")
@require_admin
def admin_list_fresh():
    rows = AppFreshOverride.query.order_by(AppFreshOverride.world_id).all()
    return jsonify(
        [
            {
                "world_id": r.world_id,
                "action": r.action,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    )


@admin_bp.post("/admin/fresh")
@require_admin
def admin_set_fresh():
    body = request.json or {}
    action = body.get("action")
    if action not in ("pin", "hide"):
        return jsonify({"error": "action must be pin or hide"}), 400
    world = AppWorld.query.get(body.get("world_id"))
    if not world:
        return jsonify({"error": "world not found"}), 404
    row = AppFreshOverride.query.get(world.id)
    if row is None:
        row = AppFreshOverride(world_id=world.id, action=action)
        db.session.add(row)
    else:
        row.action = action
    db.session.commit()
    return jsonify({"world_id": row.world_id, "action": row.action})


@admin_bp.delete("/admin/fresh/<int:world_id>")
@require_admin
def admin_clear_fresh(world_id):
    row = AppFreshOverride.query.get(world_id)
    if row is not None:
        db.session.delete(row)
        db.session.commit()
    return jsonify({"ok": True})


# ---------------- admin: worlds ----------------


def _world_admin(w):
    return {
        "id": w.id,
        "name": w.name,
        "slug": w.slug,
        "category_id": w.category_id,
        "sample_image_url": w.sample_image_url,
        "hidden_prompt": w.hidden_prompt,
        "model_id": w.model_id,
        "coin_price": w.coin_price,
        "is_featured": bool(w.is_featured),
        "is_instagram_trend": bool(w.is_instagram_trend),
        "is_iranian_trend": bool(w.is_iranian_trend),
        "is_sport_trend": bool(w.is_sport_trend),
        "is_seasonal_trend": bool(w.is_seasonal_trend),
        "is_active": bool(w.is_active),
        "sort_order": w.sort_order,
    }


@admin_bp.get("/admin/worlds")
@require_admin
def admin_list_worlds():
    worlds = AppWorld.query.order_by(AppWorld.sort_order.desc(), AppWorld.id.desc()).all()
    return jsonify([_world_admin(w) for w in worlds])


@admin_bp.post("/admin/worlds")
@require_admin
def admin_create_world():
    body = request.json or {}
    for field in ("name", "slug", "hidden_prompt", "model_id"):
        if not body.get(field):
            return jsonify({"error": f"{field} required"}), 400
    model = AppModel.query.get(body["model_id"])
    if not model or model.kind != "image":
        return jsonify({"error": "image model not found"}), 400
    if AppWorld.query.filter_by(slug=body["slug"]).first():
        return jsonify({"error": "slug exists"}), 409
    w = AppWorld(
        name=body["name"],
        slug=body["slug"],
        category_id=body.get("category_id"),
        sample_image_url=body.get("sample_image_url"),
        hidden_prompt=body["hidden_prompt"],
        model_id=body["model_id"],
        coin_price=body.get("coin_price", DEFAULT_IMAGE_COINS),
        is_featured=bool(body.get("is_featured", False)),
        is_instagram_trend=bool(body.get("is_instagram_trend", False)),
        is_iranian_trend=bool(body.get("is_iranian_trend", False)),
        is_sport_trend=bool(body.get("is_sport_trend", False)),
        is_seasonal_trend=bool(body.get("is_seasonal_trend", False)),
        is_active=bool(body.get("is_active", True)),
        sort_order=body.get("sort_order", 0),
    )
    db.session.add(w)
    db.session.flush()
    _sync_world_trend_memberships(w)
    db.session.commit()
    return jsonify(_world_admin(w)), 201


@admin_bp.patch("/admin/worlds/<int:world_id>")
@require_admin
def admin_update_world(world_id):
    w = AppWorld.query.get(world_id)
    if not w:
        return jsonify({"error": "world not found"}), 404
    body = request.json or {}
    if "model_id" in body:
        model = AppModel.query.get(body["model_id"])
        if not model or model.kind != "image":
            return jsonify({"error": "image model not found"}), 400
    if body.get("slug"):
        clash = AppWorld.query.filter_by(slug=body["slug"]).first()
        if clash and clash.id != world_id:
            return jsonify({"error": "slug exists"}), 409
    for field in (
        "name",
        "slug",
        "category_id",
        "sample_image_url",
        "hidden_prompt",
        "model_id",
        "coin_price",
        "sort_order",
    ):
        if field in body:
            setattr(w, field, body[field])
    for field in ("is_featured", "is_instagram_trend", "is_iranian_trend", "is_sport_trend", "is_seasonal_trend", "is_active"):
        if field in body:
            setattr(w, field, bool(body[field]))
    _sync_world_trend_memberships(w)
    db.session.commit()
    return jsonify(_world_admin(w))


@admin_bp.delete("/admin/worlds/<int:world_id>")
@require_admin
def admin_delete_world(world_id):
    w = AppWorld.query.get(world_id)
    if not w:
        return jsonify({"error": "world not found"}), 404
    w.is_active = False
    db.session.commit()
    return jsonify({"ok": True})


# ---------------- admin: packs ----------------


def _pack_admin(p):
    return {
        "id": p.id,
        "name": p.name,
        "coins": p.coins,
        "price_toman": p.price_toman,
        "bazaar_sku": p.bazaar_sku,
        "badge": p.badge,
        "pack_type": p.pack_type,
        "sort_order": p.sort_order,
        "is_active": bool(p.is_active),
        "gift_coins": p.gift_coins or 0,
        "gift_scope": p.gift_scope or "every",
        "original_price_toman": p.original_price_toman,
        "bazaar_enabled": bool(getattr(p, "bazaar_enabled", True)),
        "zibal_enabled": bool(getattr(p, "zibal_enabled", False)),
        "show_fallback_button": bool(getattr(p, "show_fallback_button", False)),
        "myket_enabled": bool(getattr(p, "myket_enabled", True)),
        "myket_zibal_enabled": bool(getattr(p, "myket_zibal_enabled", False)),
        "show_fallback_button_myket": bool(getattr(p, "show_fallback_button_myket", False)),
    }


def _original_price_value(value):
    """قیمت اصلی نمایشی پک (نسخه‌ی ۱۸): None/خالی یعنی بدون تخفیف
    نمایشی؛ عدد صحیح ≥ 0؛ ورودی بد → ValueError (ادمین 400 می‌گیرد)."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise ValueError("original_price_toman must be an integer or empty")
    if v < 0:
        raise ValueError("original_price_toman must be >= 0")
    return v


def _gift_coins_value(value):
    """سکه‌ی هدیه: عدد صحیح ≥ 0؛ ورودی بد → 0."""
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _gift_scope_value(value):
    """دامنه‌ی هدیه: فقط 'first' یا 'every'؛ ورودی بد → 'every'."""
    return value if value in ("first", "every") else "every"


@admin_bp.get("/admin/packs")
@require_admin
def admin_list_packs():
    packs = AppCoinPack.query.order_by(AppCoinPack.sort_order, AppCoinPack.id).all()
    return jsonify([_pack_admin(p) for p in packs])


@admin_bp.post("/admin/packs")
@require_admin
def admin_create_pack():
    body = request.json or {}
    for field in ("coins", "price_toman", "bazaar_sku"):
        if body.get(field) is None:
            return jsonify({"error": f"{field} required"}), 400
    if AppCoinPack.query.filter_by(bazaar_sku=body["bazaar_sku"]).first():
        return jsonify({"error": "sku exists"}), 409
    try:
        original_price = _original_price_value(body.get("original_price_toman"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    p = AppCoinPack(
        name=body.get("name", ""),
        coins=body["coins"],
        price_toman=body["price_toman"],
        bazaar_sku=body["bazaar_sku"],
        badge=body.get("badge"),
        pack_type=body.get("pack_type"),
        sort_order=body.get("sort_order", 0),
        is_active=bool(body.get("is_active", True)),
        gift_coins=_gift_coins_value(body.get("gift_coins", 0)),
        gift_scope=_gift_scope_value(body.get("gift_scope", "every")),
        original_price_toman=original_price,
        bazaar_enabled=bool(body.get("bazaar_enabled", True)),
        zibal_enabled=bool(body.get("zibal_enabled", False)),
        show_fallback_button=bool(body.get("show_fallback_button", False)),
        myket_enabled=bool(body.get("myket_enabled", True)),
        myket_zibal_enabled=bool(body.get("myket_zibal_enabled", False)),
        show_fallback_button_myket=bool(body.get("show_fallback_button_myket", False)),
    )
    db.session.add(p)
    db.session.commit()
    return jsonify(_pack_admin(p)), 201


@admin_bp.patch("/admin/packs/<int:pack_id>")
@require_admin
def admin_update_pack(pack_id):
    p = AppCoinPack.query.get(pack_id)
    if not p:
        return jsonify({"error": "pack not found"}), 404
    body = request.json or {}
    if body.get("bazaar_sku"):
        clash = AppCoinPack.query.filter_by(bazaar_sku=body["bazaar_sku"]).first()
        if clash and clash.id != pack_id:
            return jsonify({"error": "sku exists"}), 409
    for field in ("name", "coins", "price_toman", "bazaar_sku", "badge", "pack_type", "sort_order"):
        if field in body:
            setattr(p, field, body[field])
    if "is_active" in body:
        p.is_active = bool(body["is_active"])
    if "gift_coins" in body:
        p.gift_coins = _gift_coins_value(body["gift_coins"])
    if "original_price_toman" in body:
        try:
            p.original_price_toman = _original_price_value(body["original_price_toman"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    if "gift_scope" in body:
        p.gift_scope = _gift_scope_value(body["gift_scope"])
    if "bazaar_enabled" in body:
        p.bazaar_enabled = bool(body["bazaar_enabled"])
    if "zibal_enabled" in body:
        p.zibal_enabled = bool(body["zibal_enabled"])
    if "show_fallback_button" in body:
        p.show_fallback_button = bool(body["show_fallback_button"])
    if "myket_enabled" in body:
        p.myket_enabled = bool(body["myket_enabled"])
    if "myket_zibal_enabled" in body:
        p.myket_zibal_enabled = bool(body["myket_zibal_enabled"])
    if "show_fallback_button_myket" in body:
        p.show_fallback_button_myket = bool(body["show_fallback_button_myket"])
    db.session.commit()
    return jsonify(_pack_admin(p))


@admin_bp.delete("/admin/packs/<int:pack_id>")
@require_admin
def admin_delete_pack(pack_id):
    p = AppCoinPack.query.get(pack_id)
    if not p:
        return jsonify({"error": "pack not found"}), 404
    p.is_active = False
    db.session.commit()
    return jsonify({"ok": True})


# ---------------- admin: gallery (fully separate) ----------------


def _gallery_world_names(gen_ids):
    """نام دنیا برای هر generation_id گالری (تولید سفارشی = None)."""
    ids = [g for g in gen_ids if g]
    if not ids:
        return {}
    gens = AppGeneration.query.filter(AppGeneration.id.in_(ids)).all()
    world_ids = {g.world_id for g in gens if g.world_id}
    names = {
        w.id: w.name
        for w in AppWorld.query.filter(AppWorld.id.in_(world_ids)).all()
    } if world_ids else {}
    return {g.id: names.get(g.world_id) for g in gens}


@admin_bp.get("/admin/gallery/pending")
@require_admin
def admin_gallery_pending():
    rows = (
        AppGallery.query.filter_by(status="pending")
        .order_by(AppGallery.id)
        .all()
    )
    # ردیف‌های مرده پنهان می‌شوند: عکسی که فایلش روی دیسک نیست.
    if not current_app.config.get("S3_ENDPOINT"):
        rows = [r for r in rows if not r.image_url or _upload_file_exists(r.image_url)]
    spent_ids = _spent_generation_ids([r.generation_id for r in rows])
    worlds = _gallery_world_names([r.generation_id for r in rows])
    out = []
    for r in rows:
        user = AppUser.query.get(r.user_id)
        out.append(
            {
                "id": r.id,
                "user_id": r.user_id,
                "mobile": user.mobile if user else None,
                "generation_id": r.generation_id,
                "world": worlds.get(r.generation_id),
                "is_free": r.generation_id not in spent_ids,
                "image_url": r.image_url,
                "status": r.status,
            }
        )
    return jsonify(out)


@admin_bp.post("/admin/gallery/<int:row_id>/approve")
@require_admin
def admin_gallery_approve(row_id):
    r = AppGallery.query.get(row_id)
    if not r:
        return jsonify({"error": "not found"}), 404
    if r.status != "pending":
        return jsonify({"error": "not pending"}), 409
    r.status = "approved"
    r.published_in_app = True
    # گالری کاملاً جداست: هیچ کپی‌ای در نورا نوشته نمی‌شود.
    r.reviewed_by_admin_id = _current_admin_id()
    r.reviewed_at = datetime.datetime.utcnow()
    r.rejection_reason = None
    db.session.commit()
    return jsonify({"id": r.id, "status": r.status, "published_in_app": True})


@admin_bp.post("/admin/gallery/<int:row_id>/reject")
@require_admin
def admin_gallery_reject(row_id):
    r = AppGallery.query.get(row_id)
    if not r:
        return jsonify({"error": "not found"}), 404
    if r.status != "pending":
        return jsonify({"error": "not pending"}), 409
    body = request.json or {}
    r.status = "rejected"
    r.published_in_app = False
    r.reviewed_by_admin_id = _current_admin_id()
    r.reviewed_at = datetime.datetime.utcnow()
    r.rejection_reason = (body.get("reason") or "").strip() or None
    db.session.commit()
    return jsonify({"id": r.id, "status": r.status})


@admin_bp.post("/admin/gallery/reject-all")
@require_admin
def admin_gallery_reject_all():
    """رد همه‌ی عکس‌های در انتظار گالری با یک کلیک (فایل‌ها دست نمی‌خورند)."""
    rows = AppGallery.query.filter_by(status="pending").all()
    now = datetime.datetime.utcnow()
    for r in rows:
        r.status = "rejected"
        r.published_in_app = False
        r.reviewed_by_admin_id = _current_admin_id()
        r.reviewed_at = now
    db.session.commit()
    return jsonify({"rejected": len(rows)})


@admin_bp.post("/admin/gallery/<int:row_id>/requeue")
@require_admin
def admin_gallery_requeue(row_id):
    """بازگردانی به صف انتظار (لغو تصمیم قبلی)."""
    r = AppGallery.query.get(row_id)
    if not r:
        return jsonify({"error": "not found"}), 404
    if r.status == "pending":
        return jsonify({"error": "already pending"}), 409
    r.status = "pending"
    r.published_in_app = False
    r.reviewed_by_admin_id = None
    r.reviewed_at = None
    r.rejection_reason = None
    db.session.commit()
    return jsonify({"id": r.id, "status": r.status})


@admin_bp.post("/admin/gallery/<int:row_id>/publish-bale")
@require_admin
def admin_gallery_publish_bale(row_id):
    """انتشار یک عکس تأییدشده‌ی گالری در کانال بله @iNourAi.

    دکمه‌ی ادمین در «تاریخچه گالری»؛ فقط ردیف تأییدشده، هر ردیف حداکثر
    یک بار (bale_published_at). کپشن: نام دنیا + «چهره‌ساز» + لینک بازار.
    وضعیت انتشار فقط بعد از ارسال موفق ثبت می‌شود.
    """
    payload, status = _publish_gallery_row_to_bale(row_id)
    return jsonify(payload), status


def _publish_gallery_row_to_bale(row_id):
    """منطق انتشار (جدا از HTTP تا بدون توکن ادمین هم قابل‌آزمایش باشد).

    برمی‌گرداند (payload, status)."""
    from urllib.parse import urlparse

    r = AppGallery.query.get(row_id)
    if not r:
        return {"error": "not found"}, 404
    if r.status != "approved":
        return {"error": "only approved rows can be published to Bale"}, 409
    if r.bale_published_at is not None:
        return (
            {
                "error": "already published to Bale",
                "bale_published_at": r.bale_published_at.isoformat(),
                "bale_message_id": r.bale_message_id,
            },
            409,
        )
    # نام دنیا برای کپشن.
    world_name = None
    gen = AppGeneration.query.get(r.generation_id)
    if gen is not None and gen.world_id:
        w = AppWorld.query.get(gen.world_id)
        world_name = w.name if w else None
    caption = f"{world_name} — چهره‌ساز" if world_name else "چهره‌ساز"
    caption = f"{caption}\nhttps://cafebazaar.ir/app/ir.inourai.newapp"
    # فقط فایل لوکال روی همین سرور (مثل حذف ورودی‌ها).
    if current_app.config.get("S3_ENDPOINT"):
        return {"error": "S3-backed storage: bale publish not supported here"}, 400
    parsed = urlparse(r.image_url or "")
    if parsed.netloc not in ("", "chehre.inourai.ir", "171.22.25.152:5001") or not parsed.path.startswith(
        "/static/uploads/"
    ):
        return {"error": "only local upload files can be published to Bale"}, 400
    filename = os.path.basename(parsed.path)
    if not filename or filename in (".", "..") or "/" in filename or "\\" in filename:
        return {"error": "bad filename"}, 400
    uploads_dir = os.path.realpath(os.path.join(current_app.static_folder, "uploads"))
    path = os.path.realpath(os.path.join(uploads_dir, filename))
    if os.path.commonpath([path, uploads_dir]) != uploads_dir:
        return {"error": "bad path"}, 400
    if not os.path.exists(path):
        return {"error": "image file not found on server"}, 404
    with open(path, "rb") as f:
        photo_bytes = f.read()
    try:
        message_id = bale_svc.send_photo_to_channel(photo_bytes, caption)
    except bale_svc.BaleNotConfigured:
        return {"error": "bale bot token not configured"}, 503
    except bale_svc.BaleSendError as exc:
        return {"error": str(exc)}, 502
    r.bale_published_at = datetime.datetime.utcnow()
    r.bale_message_id = message_id
    db.session.commit()
    return (
        {
            "id": r.id,
            "bale_published_at": r.bale_published_at.isoformat(),
            "bale_message_id": r.bale_message_id,
        },
        200,
    )


@admin_bp.delete("/admin/gallery/rejected")
@require_admin
def admin_gallery_delete_rejected():
    """حذف یکجای رکوردهای ردشده از تاریخچه گالری؛ فایل عکس‌ها دست نمی‌خورند."""
    deleted = AppGallery.query.filter_by(status="rejected").delete(
        synchronize_session=False
    )
    db.session.commit()
    return jsonify({"ok": True, "deleted": deleted})


@admin_bp.delete("/admin/gallery/<int:row_id>")
@require_admin
def admin_gallery_delete(row_id):
    r = AppGallery.query.get(row_id)
    if not r:
        return jsonify({"error": "not found"}), 404
    db.session.delete(r)
    db.session.commit()
    return jsonify({"ok": True})


@admin_bp.get("/admin/dashboard")
@require_admin
def admin_dashboard():
    """داشبورد ادمین: سکه‌ی استفاده‌نشده‌ی کاربران + تعداد عکس‌های
    تولیدشده (کل/پولی/رایگان) با فیلتر بازه‌ی تاریخ و نوع.
    فقط خواندنی و افزایشی؛ هیچ مسیر موجودی را تغییر نمی‌دهد.
    پولی = سطر spend در دفتر سکه دارد (همان قانون is_free بقیه‌ی ادمین)."""
    q = AppGeneration.query.filter(
        AppGeneration.kind == "image",
        AppGeneration.status == "done",
    )
    for arg in ("date_from", "date_to"):
        val = request.args.get(arg)
        if val:
            try:
                dt = datetime.datetime.strptime(val, "%Y-%m-%d")
            except ValueError:
                continue
            # روز تقویمی تهران؛ created_at به UTC است (مثل فیلتر پرداخت‌ها).
            dt = dt - datetime.timedelta(hours=3, minutes=30)
            if arg == "date_from":
                q = q.filter(AppGeneration.created_at >= dt)
            else:
                q = q.filter(AppGeneration.created_at < dt + datetime.timedelta(days=1))
    paid_exists = exists().where(
        AppCoinLedger.ref_type == "generation",
        AppCoinLedger.ref_id == AppGeneration.id,
        AppCoinLedger.reason == "spend",
    )
    total = q.count()
    paid = q.filter(paid_exists).count()
    free = total - paid
    typ = (request.args.get("type") or "").strip()
    filtered = {"paid": paid, "free": free}.get(typ, total)
    # عکس‌های موجود روی دیسک: از همان بازه‌ی انتخابی، فقط تولیدهایی که
    # output_url دارند و فایلشان واقعاً زیر static/uploads هست (خواندنی).
    def _on_disk(url):
        from urllib.parse import urlparse

        parsed = urlparse(url or "")
        if parsed.netloc not in ("", "chehre.inourai.ir", "171.22.25.152:5001"):
            return False
        if not parsed.path.startswith("/static/uploads/"):
            return False
        return os.path.isfile(
            os.path.join(_uploads_dir(), os.path.basename(parsed.path))
        )

    disk_q = q.filter(AppGeneration.output_url.isnot(None))
    on_disk_total = sum(
        1 for (url,) in disk_q.with_entities(AppGeneration.output_url).all()
        if _on_disk(url)
    )
    on_disk_paid = sum(
        1
        for (url,) in disk_q.filter(paid_exists)
        .with_entities(AppGeneration.output_url)
        .all()
        if _on_disk(url)
    )
    on_disk_free = on_disk_total - on_disk_paid
    unused = int(db.session.query(func.coalesce(func.sum(AppCoinBalance.balance), 0)).scalar() or 0)
    users_with_coins = AppCoinBalance.query.filter(AppCoinBalance.balance > 0).count()
    return jsonify({
        "unused_coins": unused,
        "users_with_coins": users_with_coins,
        "total_images": total,
        "paid_images": paid,
        "free_images": free,
        "filtered_images": filtered,
        "on_disk_total": on_disk_total,
        "on_disk_paid": on_disk_paid,
        "on_disk_free": on_disk_free,
        "type": typ or "all",
    })


@admin_bp.get("/admin/generations")
@require_admin
def admin_list_generations():
    """همه‌ی تولیدهای کاربران، جدیدترین اول (برای تب «همه‌ی تولیدها»ی ادمین)."""
    # نسخه‌ی ۱۳: تولیدهای done که خروجی‌شان حذف شده (output_url خالی)
    # نشان داده نمی‌شوند — عکس رفته و «تمام شده» گمراه‌کننده است.
    # queued/processing (هنوز در پرواز، output_url خالی) و failedها
    # همچنان نشان داده می‌شوند.
    query = AppGeneration.query.filter(
        AppGeneration.status != "failed",
        or_(
            AppGeneration.status != "done",
            AppGeneration.output_url.isnot(None),
        ),
    ).order_by(AppGeneration.id.desc())
    # اول همه‌ی ردیف‌ها خوانده و فیلتر می‌شوند، بعد صفحه‌بندی می‌شود تا
    # total فقط ردیف‌های دیده‌شده را بشمارد (فیلتر بعد از _paginate
    # صفحه‌ها را کوتاه و total را غلط می‌کرد).
    rows = query.all()
    # ردیف‌های مرده پنهان می‌شوند: خروجی‌ای که فایلش روی دیسک نیست
    # (حذف‌شده) نشان داده نمی‌شود. خروجیِ None (در صف/در حال پردازش)
    # مثل قبل می‌ماند.
    if not current_app.config.get("S3_ENDPOINT"):
        rows = [
            r
            for r in rows
            if r.output_url is None or _upload_file_exists(r.output_url)
        ]
    gen_type = (request.args.get("type") or "").strip()
    if gen_type in ("paid", "free"):
        all_spent = _spent_generation_ids([r.id for r in rows])
        rows = [r for r in rows if (r.id in all_spent) == (gen_type == "paid")]
    rows, meta = _paginate_list(rows)
    users = {u.id: u.mobile for u in AppUser.query.all()}
    bazaar_ids = {u.id: u.bazaar_account_id for u in AppUser.query.all()}
    worlds = {w.id: w.name for w in AppWorld.query.all()}
    models = {m.id: m.name for m in AppModel.query.all()}
    # نوع تولید (رایگان/پولی) از روی دفتر سکه: سطر spend یعنی پولی، نبودنش
    # یعنی رایگان — همان قانونی که بازپرداخت و پاکسازی ۲۴ ساعته استفاده می‌کنند.
    spent_ids = {
        row[0]
        for row in db.session.query(AppCoinLedger.ref_id)
        .filter(
            AppCoinLedger.ref_type == "generation",
            AppCoinLedger.ref_id.in_([r.id for r in rows]),
            AppCoinLedger.reason == "spend",
        )
        .all()
    }
    # در نگارخانه رفته یا نه و وضعیتش — یک پرس‌وجوی IN برای کل صفحه.
    gallery_status = {
        row[0]: row[1]
        for row in db.session.query(AppGallery.generation_id, AppGallery.status)
        .filter(AppGallery.generation_id.in_([r.id for r in rows]))
        .all()
    }
    gallery_ids = set(gallery_status)
    out = []
    for r in rows:
        out.append(
            {
                "id": r.id,
                "user_id": r.user_id,
                "mobile": users.get(r.user_id),
                "bazaar_account_id": bazaar_ids.get(r.user_id),
                "world": worlds.get(r.world_id),
                "user_prompt": r.user_prompt,
                "model": models.get(r.model_id),
                "status": r.status,
                "coin_cost": r.coin_cost,
                "is_free": r.id not in spent_ids,
                "in_gallery": r.id in gallery_ids,
                "gallery_status": gallery_status.get(r.id),
                "output_url": r.output_url,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    return jsonify({"items": out, **meta})


@admin_bp.post("/admin/generations/<int:gen_id>/gallery")
@require_admin
def admin_send_generation_to_gallery(gen_id):
    """ارسال مستقیم یک تولید به نگارخانه عمومی از تب «همه‌ی تولیدها».

    چون خود ادمین انتخاب کرده، عکس مستقیم تأییدشده منتشر می‌شود.
    اگر ردیف گالری از قبل هست (در انتظار/ردشده) همان ردیف تأیید
    می‌شود و تکراری ساخته نمی‌شود؛ اگر تأییدشده است duplicate برمی‌گردد.
    فایل عکس دست نمی‌خورد."""
    gen = AppGeneration.query.get(gen_id)
    if not gen:
        return jsonify({"error": "not found"}), 404
    if gen.kind != "image" or gen.status != "done" or not gen.output_url:
        return jsonify({"error": "generation not publishable"}), 400
    row = AppGallery.query.filter_by(generation_id=gen.id).first()
    if row and row.status == "approved":
        return jsonify(
            {"id": row.id, "status": row.status, "duplicate": True}
        )
    if not row:
        row = AppGallery(
            user_id=gen.user_id,
            generation_id=gen.id,
            image_url=gen.output_url,
            status="approved",
        )
        db.session.add(row)
    row.status = "approved"
    row.published_in_app = True
    row.reviewed_by_admin_id = _current_admin_id()
    row.reviewed_at = datetime.datetime.utcnow()
    row.rejection_reason = None
    db.session.commit()
    return jsonify({"id": row.id, "status": row.status, "duplicate": False})


@admin_bp.delete("/admin/generations/<int:gen_id>/output")
@require_admin
def admin_delete_generation_output(gen_id):
    """حذف فیزیکی عکس خروجی یک تولید از روی سرور + خالی‌کردن output_url.
    رکورد، تاریخچه و سکه دست نمی‌خورند. مثل حذف ورودی‌ها، ولی برای خروجی.
    اگر تولید در نگارخانه منتشر شده باشد، حذف نمی‌شود (گالری به همان فایل
    لینک دارد)؛ اول از نگارخانه حذفش کن."""
    from urllib.parse import urlparse

    gen = AppGeneration.query.get(gen_id)
    if not gen:
        return jsonify({"error": "not found"}), 404
    if gen.status in ("processing", "queued"):
        return jsonify({"error": "generation in flight"}), 409
    if not gen.output_url:
        return jsonify({"ok": True, "deleted_file": False})
    if current_app.config.get("S3_ENDPOINT"):
        return jsonify({"error": "S3-backed storage: file delete not supported here"}), 400
    parsed = urlparse(gen.output_url)
    if parsed.netloc not in ("", "chehre.inourai.ir", "171.22.25.152:5001") or not parsed.path.startswith(
        "/static/uploads/"
    ):
        return jsonify({"error": "only local upload files can be deleted"}), 400
    filename = os.path.basename(parsed.path)
    if not filename or filename in (".", "..") or "/" in filename or "\\" in filename:
        return jsonify({"error": "bad filename"}), 400
    if AppGallery.query.filter_by(generation_id=gen.id).first():
        return jsonify({"error": "در نگارخانه منتشر شده؛ اول از نگارخانه حذفش کن"}), 409
    uploads_dir = os.path.realpath(os.path.join(current_app.static_folder, "uploads"))
    path = os.path.realpath(os.path.join(uploads_dir, filename))
    if os.path.commonpath([path, uploads_dir]) != uploads_dir:
        return jsonify({"error": "bad path"}), 400
    deleted_file = False
    if os.path.exists(path):
        os.unlink(path)
        deleted_file = True
    gen.output_url = None
    db.session.commit()
    return jsonify({"ok": True, "deleted_file": deleted_file})


@admin_bp.get("/admin/inputs")
@require_admin
def admin_list_inputs():
    """عکس‌های ورودی کاربران (سلفی‌ها)، جدیدترین اول — برای تب «ورودی‌ها»ی ادمین.
    هر ردیف یک آدرس ورودی متمایز است با شمار استفاده (تعداد نسل‌هایی که از آن
    استفاده کرده‌اند). فقط آدرس است؛ فایل روی دیسک خود سرور است."""
    grouped = (
        db.session.query(
            AppGeneration.input_url.label("input_url"),
            AppGeneration.user_id.label("user_id"),
            func.count(AppGeneration.id).label("uses"),
            func.min(AppGeneration.created_at).label("first_used"),
            func.max(AppGeneration.created_at).label("last_used"),
        )
        .filter(AppGeneration.input_url.isnot(None))
        .group_by(AppGeneration.input_url, AppGeneration.user_id)
        .order_by(func.max(AppGeneration.created_at).desc())
    )
    try:
        page = max(int(request.args.get("page", 1)), 1)
    except ValueError:
        page = 1
    try:
        page_size = min(max(int(request.args.get("page_size", 50)), 1), 200)
    except ValueError:
        page_size = 50
    total = db.session.query(func.count()).select_from(grouped.subquery()).scalar()
    rows = grouped.offset((page - 1) * page_size).limit(page_size).all()
    users = {u.id: u.mobile for u in AppUser.query.all()}
    bazaar_ids = {u.id: u.bazaar_account_id for u in AppUser.query.all()}
    items = [
        {
            "input_url": r.input_url,
            "user_id": r.user_id,
            "mobile": users.get(r.user_id),
            "bazaar_account_id": bazaar_ids.get(r.user_id),
            "uses": r.uses,
            "first_used": r.first_used.isoformat() if r.first_used else None,
            "last_used": r.last_used.isoformat() if r.last_used else None,
        }
        for r in rows
    ]
    usages = (
        db.session.query(func.count(AppGeneration.id))
        .filter(AppGeneration.input_url.isnot(None))
        .scalar()
    )
    users_count = (
        db.session.query(func.count(func.distinct(AppGeneration.user_id)))
        .filter(AppGeneration.input_url.isnot(None))
        .scalar()
    )
    return jsonify(
        {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "totals": {
                "distinct_inputs": total,
                "usages": usages,
                "users": users_count,
            },
        }
    )


class _InputDeleteError(ValueError):
    """خطای حذف یک ورودی، با کد وضعیت HTTP خودش."""

    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def _delete_one_input(input_url):
    """حذف فیزیکی یک عکس ورودی + خالی‌کردن آدرس آن در نسل‌ها؛
    همان منطق تک‌تک که حذف گروهی هم برای هر آدرس صدا می‌زند.
    برمی‌گرداند (deleted_file, nulled)؛ خطا → _InputDeleteError."""
    from urllib.parse import urlparse

    input_url = (input_url or "").strip()
    if not input_url:
        raise _InputDeleteError("input_url required", 400)
    if current_app.config.get("S3_ENDPOINT"):
        raise _InputDeleteError("S3-backed storage: file delete not supported here", 400)
    parsed = urlparse(input_url)
    if parsed.netloc not in ("", "chehre.inourai.ir", "171.22.25.152:5001") or not parsed.path.startswith(
        "/static/uploads/"
    ):
        raise _InputDeleteError("only local upload files can be deleted", 400)
    filename = os.path.basename(parsed.path)
    if not filename or filename in (".", "..") or "/" in filename or "\\" in filename:
        raise _InputDeleteError("bad filename", 400)
    busy = AppGeneration.query.filter(
        AppGeneration.input_url == input_url,
        AppGeneration.status.in_(["processing", "queued"]),
    ).first()
    if busy:
        raise _InputDeleteError("input in use by an in-flight generation", 409)
    uploads_dir = os.path.realpath(os.path.join(current_app.static_folder, "uploads"))
    path = os.path.realpath(os.path.join(uploads_dir, filename))
    if os.path.commonpath([path, uploads_dir]) != uploads_dir:
        raise _InputDeleteError("bad path", 400)
    deleted_file = False
    if os.path.exists(path):
        os.unlink(path)
        deleted_file = True
    nulled = AppGeneration.query.filter(AppGeneration.input_url == input_url).update(
        {"input_url": None}
    )
    db.session.commit()
    return deleted_file, nulled


@admin_bp.delete("/admin/inputs")
@require_admin
def admin_delete_input():
    """حذف فیزیکی یک عکس ورودی از روی سرور + خالی‌کردن آدرس آن در نسل‌ها.
    خروجی‌ها، تاریخچه و سکه دست نمی‌خورند. قانون عدم حذف فقط شامل عکس‌های
    تولیدشده است، نه ورودی‌های کاربر."""
    data = request.get_json(silent=True) or {}
    try:
        deleted_file, nulled = _delete_one_input(data.get("input_url"))
    except _InputDeleteError as exc:
        return jsonify({"error": str(exc)}), exc.status
    return jsonify({"ok": True, "deleted_file": deleted_file, "nulled": nulled})


@admin_bp.delete("/admin/inputs/bulk")
@require_admin
def admin_bulk_delete_inputs():
    """حذف گروهی عکس‌های ورودی (همان منطق تک‌تک، برای هر آدرس):
    فایل از روی سرور پاک می‌شود + آدرس در نسل‌ها خالی می‌شود؛
    ورودیِ در حال ساخت (processing/queued) یا آدرس بد رد می‌شود و در
    skipped می‌آید؛ بقیه پاک می‌شوند. خروجی‌ها دست نمی‌خورند.
    ورودی: {"input_urls": [...]} یا {"all": true} برای همه‌ی ورودی‌ها."""
    body = request.get_json(silent=True) or {}
    if body.get("all") is True:
        urls = [
            row[0]
            for row in db.session.query(AppGeneration.input_url)
            .filter(AppGeneration.input_url.isnot(None))
            .distinct()
            .all()
        ]
    else:
        urls = body.get("input_urls") or []
        if not urls:
            return jsonify({"error": "input_urls required"}), 400
    deleted = 0
    skipped = []
    for url in urls:
        try:
            _delete_one_input(url)
            deleted += 1
        except _InputDeleteError as exc:
            skipped.append({"input_url": url, "reason": str(exc)})
    return jsonify({"ok": True, "deleted": deleted, "skipped": skipped})


def _uploads_dir():
    """مسیر واقعی پوشه‌ی آپلودها زیر static."""
    return os.path.realpath(os.path.join(current_app.static_folder, "uploads"))


def _upload_file_exists(url):
    """True اگر فایلِ تصویرِ URL روی دیسک لوکال موجود باشد.

    فقط برای URLهای لوکالِ static/uploads بررسی می‌شود؛ URL خالی،
    خارجی، یا غیر uploads مثل قبل True برمی‌گردد (فیلتر نمی‌شود).
    فقط خواندنی است — چیزی پاک نمی‌کند.
    """
    if not url:
        return True
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.netloc not in ("", "chehre.inourai.ir", "171.22.25.152:5001"):
        return True
    if not parsed.path.startswith("/static/uploads/"):
        return True
    return os.path.exists(os.path.join(_uploads_dir(), os.path.basename(parsed.path)))


def _referenced_upload_basenames():
    """نام فایل‌هایی از static/uploads که جایی ارجاع شده‌اند:
    ورودی و خروجی نسل‌ها + عکس گالری."""
    from urllib.parse import urlparse

    names = set()
    for column in (
        AppGeneration.input_url,
        AppGeneration.output_url,
        AppGallery.image_url,
    ):
        for (url,) in (
            db.session.query(column).filter(column.isnot(None)).all()
        ):
            if not url:
                continue
            parsed = urlparse(url)
            if parsed.netloc not in (
                "",
                "chehre.inourai.ir",
                "171.22.25.152:5001",
            ):
                continue
            if not parsed.path.startswith("/static/uploads/"):
                continue
            names.add(os.path.basename(parsed.path))
    return names


def _orphan_upload_files(uploads_dir, referenced, older_than_s=3600):
    """فایل‌های یتیم زیر uploads: قدیمی‌تر از آستانه و بدون ارجاع.
    فقط فایل‌های مستقیم زیر پوشه؛ زیردایرکتوری لمس نمی‌شود.
    برمی‌گرداند لیستی از (نام، حجم، mtime)."""
    import stat
    import time

    now = time.time()
    found = []
    try:
        entries = os.listdir(uploads_dir)
    except OSError:
        return found
    for name in entries:
        if name in referenced:
            continue
        path = os.path.join(uploads_dir, name)
        try:
            st = os.stat(path)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        if now - st.st_mtime < older_than_s:
            continue
        found.append((name, st.st_size, st.st_mtime))
    return found


@admin_bp.get("/admin/inputs/orphans")
@require_admin
def admin_list_orphan_inputs():
    """شمارش فایل‌های ورودی یتیم (آپلود شده ولی به هیچ نسلی وصل نیست)؛
    فقط شمارش — چیزی پاک نمی‌شود. فایل‌های زیر ۱ ساعت حساب نمی‌شوند."""
    if current_app.config.get("S3_ENDPOINT"):
        return jsonify(
            {"error": "S3-backed storage: orphan scan not supported here"}
        ), 400
    files = _orphan_upload_files(_uploads_dir(), _referenced_upload_basenames())
    return jsonify(
        {
            "ok": True,
            "count": len(files),
            "bytes": sum(size for _, size, _ in files),
            "files": [
                {
                    "name": name,
                    "url": "/static/uploads/" + name,
                    "bytes": size,
                    "mtime": mtime,
                }
                for name, size, mtime in files
            ],
        }
    )


@admin_bp.delete("/admin/inputs/orphans")
@require_admin
def admin_delete_orphan_inputs():
    """حذف فایل‌های ورودی یتیم (همان قانون شمارش، دوباره موقع حذف
    محاسبه می‌شود)؛ فایل‌های زیر ۱ ساعت هرگز پاک نمی‌شوند."""
    if current_app.config.get("S3_ENDPOINT"):
        return jsonify(
            {"error": "S3-backed storage: orphan delete not supported here"}
        ), 400
    uploads_dir = _uploads_dir()
    files = _orphan_upload_files(uploads_dir, _referenced_upload_basenames())
    deleted = 0
    freed = 0
    for name, size, _mtime in files:
        path = os.path.realpath(os.path.join(uploads_dir, name))
        if os.path.commonpath([path, uploads_dir]) != uploads_dir:
            continue
        try:
            os.unlink(path)
        except FileNotFoundError:
            continue
        deleted += 1
        freed += size
    return jsonify({"ok": True, "deleted": deleted, "bytes": freed})


# ---------------- admin: categories ----------------


def _category_admin(c):
    return {
        "id": c.id,
        "name": c.name,
        "slug": c.slug,
        "sort_order": c.sort_order,
        "is_active": bool(c.is_active),
        "icon_url": c.icon_url,
    }


def _clean_icon_url(value):
    """icon_url دسته (v23): رشته‌ی خالی/نبودن یعنی None (آیکون داخلی اپ)."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:500] or None


@admin_bp.get("/admin/categories")
@require_admin
def admin_list_categories():
    cats = AppCategory.query.order_by(AppCategory.sort_order, AppCategory.id).all()
    return jsonify([_category_admin(c) for c in cats])


@admin_bp.post("/admin/categories")
@require_admin
def admin_create_category():
    body = request.json or {}
    if not body.get("name") or not body.get("slug"):
        return jsonify({"error": "name and slug required"}), 400
    if AppCategory.query.filter_by(slug=body["slug"]).first():
        return jsonify({"error": "slug exists"}), 409
    c = AppCategory(
        name=body["name"],
        slug=body["slug"],
        sort_order=body.get("sort_order", 0),
        is_active=bool(body.get("is_active", True)),
        icon_url=_clean_icon_url(body.get("icon_url")),
    )
    db.session.add(c)
    db.session.commit()
    return jsonify(_category_admin(c)), 201


@admin_bp.patch("/admin/categories/<int:category_id>")
@require_admin
def admin_update_category(category_id):
    c = AppCategory.query.get(category_id)
    if not c:
        return jsonify({"error": "category not found"}), 404
    body = request.json or {}
    if body.get("slug"):
        clash = AppCategory.query.filter_by(slug=body["slug"]).first()
        if clash and clash.id != category_id:
            return jsonify({"error": "slug exists"}), 409
    for field in ("name", "slug", "sort_order"):
        if field in body:
            setattr(c, field, body[field])
    if "is_active" in body:
        c.is_active = bool(body["is_active"])
    if "icon_url" in body:
        c.icon_url = _clean_icon_url(body.get("icon_url"))
    db.session.commit()
    return jsonify(_category_admin(c))


@admin_bp.delete("/admin/categories/<int:category_id>")
@require_admin
def admin_delete_category(category_id):
    c = AppCategory.query.get(category_id)
    if not c:
        return jsonify({"error": "category not found"}), 404
    if AppWorld.query.filter_by(category_id=category_id).first():
        return jsonify({"error": "category in use by worlds"}), 409
    db.session.delete(c)
    db.session.commit()
    return jsonify({"ok": True})


# ---------------- admin: settings ----------------


@admin_bp.get("/admin/settings")
@require_admin
def admin_list_settings():
    rows = AppSetting.query.order_by(AppSetting.key).all()
    out = []
    for r in rows:
        # تکه‌های promo_items_json جدا نشان داده نمی‌شوند؛ خود کلید
        # با مقدار یکپارچه برمی‌گردد (سقف VARCHAR(500) ستون value).
        if re.fullmatch(r"promo_items_json__\d+", r.key or ""):
            continue
        value = _promo_items_raw_value() if r.key == PROMO_ITEMS_KEY else r.value
        out.append({"key": r.key, "value": value})
    return jsonify(out)


@admin_bp.patch("/admin/settings")
@require_admin
def admin_update_settings():
    body = request.json or {}
    if not body.get("key") or body.get("value") is None:
        return jsonify({"error": "key and value required"}), 400
    if body["key"] in (
        "main_image_model_id",
        "gift_image_model_id",
        "gift_image_model_id_2",
        "gift_image_model_id_3",
        "gift_image_model_id_4",
        "gift_image_model_id_5",
        "main_image_model_id_2",
    ):
        # نقش‌های مدل فقط id یک مدل ویرایش تصویر فعال را می‌پذیرند؛
        # مقدار خالی یعنی پاک‌کردن نقش (برگشت به رفتار پیش‌فرض).
        val = str(body["value"]).strip()
        if val == "":
            row = AppSetting.query.get(body["key"])
            if row:
                db.session.delete(row)
                db.session.commit()
            return jsonify({"key": body["key"], "value": ""})
        try:
            mid = int(val)
        except (TypeError, ValueError):
            return jsonify({"error": "model id must be an integer"}), 400
        m = AppModel.query.get(mid)
        if (
            not m
            or m.kind != "image"
            or m.capability != "edit_image"
            or not m.is_active
        ):
            return jsonify({"error": "model not found or not active"}), 400
        if body["key"] == "main_image_model_id_2":
            # مدل پولی دوم (v19) باید از مدل اصلی متفاوت باشد؛ وگرنه
            # تلاش مجدد همان مدلِ خطاداده است. (ورکر هم موقع اجرا
            # همین را چک می‌کند — اگر مدل اصلی بعداً عوض شد.)
            main_row = AppSetting.query.get("main_image_model_id")
            if main_row is not None:
                try:
                    main_mid = int(str(main_row.value).strip())
                except (TypeError, ValueError):
                    main_mid = None
                if main_mid == mid:
                    return jsonify(
                        {"error": "fallback model must differ from main model"}
                    ), 400
        body["value"] = str(mid)
    if body["key"] in ("prompt_improve_model_id", "prompt_improve_backup_model_id"):
        val = str(body["value"]).strip()
        if val == "":
            row = AppSetting.query.get(body["key"])
            if row:
                db.session.delete(row)
                db.session.commit()
            return jsonify({"key": body["key"], "value": ""})
        try:
            mid = int(val)
        except (TypeError, ValueError):
            return jsonify({"error": "model id must be an integer"}), 400
        m = AppModel.query.get(mid)
        if not m or not m.is_active or m.provider_type not in ("cloudflare_text", "groq_text"):
            return jsonify({"error": "text model not found or not active"}), 400
        body["value"] = str(mid)
    if body["key"] in ("min_app_version_code", "min_app_version_code_myket"):
        # حداقل نسخه‌ی اپ برای پاپ‌آپ به‌روزرسانی (نسخه‌ی ۱۳؛ مایکت جدا
        # از v19): عدد صحیح نامنفی؛ مقدار خالی یعنی خاموش (ردیف حذف
        # می‌شود، مثل نقش‌های مدل).
        val = str(body["value"]).strip()
        if val == "":
            row = AppSetting.query.get(body["key"])
            if row:
                db.session.delete(row)
                db.session.commit()
            return jsonify({"key": body["key"], "value": ""})
        try:
            version = int(val)
        except (TypeError, ValueError):
            return jsonify({"error": f"{body['key']} must be an integer"}), 400
        if version < 0:
            return jsonify({"error": f"{body['key']} must be >= 0"}), 400
        body["value"] = str(version)
    if body["key"] == PROMO_ITEMS_KEY:
        # فهرست یکپارچه‌ی باکس/بنر (نسخه‌ی ۲۴): فقط JSONِ لیست؛
        # نرمال و در تکه‌های زیر سقف ستون ذخیره می‌شود.
        raw = body["value"]
        if isinstance(raw, list):
            parsed = raw
        else:
            try:
                parsed = json.loads(str(raw))
            except (TypeError, ValueError):
                return jsonify({"error": "promo_items_json must be a JSON list"}), 400
        if not isinstance(parsed, list) or not all(
            isinstance(item, dict) for item in parsed
        ):
            return jsonify({"error": "promo_items_json must be a JSON list"}), 400
        value = json.dumps(
            _normalize_promo_items(parsed), ensure_ascii=False,
            separators=(",", ":"),
        )
        _store_promo_items_json(value)
        db.session.commit()
        return jsonify({"key": PROMO_ITEMS_KEY, "value": value})
    if body["key"] in (
        "retention_paid_enabled",
        "retention_free_enabled",
        "welcome_packet_enabled",
    ):
        raw = body["value"]
        if isinstance(raw, bool):
            body["value"] = "1" if raw else "0"
        elif str(raw).strip().lower() in ("1", "true", "yes", "on"):
            body["value"] = "1"
        elif str(raw).strip().lower() in ("0", "false", "no", "off"):
            body["value"] = "0"
        else:
            return jsonify({"error": f"{body['key']} must be 0 or 1"}), 400
    if body["key"] in (
        "retention_paid_days",
        "retention_free_hours",
        "welcome_packet_coins",
    ):
        raw = str(body["value"]).strip()
        if raw == "" and body["key"] == "welcome_packet_coins":
            # سکه‌ی پاکت پیش‌فرض ثابت ندارد؛ خالی یعنی تنظیم‌نشده.
            body["value"] = ""
        else:
            try:
                number = int(raw)
            except (TypeError, ValueError):
                return jsonify(
                    {"error": f"{body['key']} must be an integer >= 0"}
                ), 400
            if number < 0:
                return jsonify(
                    {"error": f"{body['key']} must be an integer >= 0"}
                ), 400
            body["value"] = str(number)
    if body["key"] in ("promo_items_after_trend", "adivery_after_trend"):
        # جای تبلیغ زیر ترند چندم: فقط عدد صحیح ۱ تا ۵.
        try:
            number = int(str(body["value"]).strip())
        except (TypeError, ValueError):
            return jsonify(
                {"error": f"{body['key']} must be an integer between 1 and 5"}
            ), 400
        if number < 1 or number > 5:
            return jsonify(
                {"error": f"{body['key']} must be an integer between 1 and 5"}
            ), 400
        body["value"] = str(number)
    if body["key"] == "free_cloudflare_route":
        # مسیر تولید رایگان Cloudflare: سرور خودمان / هاست اروپا /
        # سرور خودمان و اگر خطای مسیر داد هاست اروپا.
        value = str(body["value"]).strip().lower()
        if value not in ("direct", "europe", "direct_then_europe"):
            return jsonify(
                {"error": "free_cloudflare_route must be direct, europe "
                          "or direct_then_europe"}
            ), 400
        body["value"] = value
    if body["key"] == "welcome_packet_text":
        if len(str(body["value"])) > 500:
            return jsonify({"error": "welcome_packet_text is too long"}), 400
        body["value"] = str(body["value"])
    row = AppSetting.query.get(body["key"])
    if row:
        row.value = str(body["value"])
    else:
        row = AppSetting(key=body["key"], value=str(body["value"]))
        db.session.add(row)
    db.session.commit()
    return jsonify({"key": row.key, "value": row.value})


# ---------------- admin: prompt blocklist ----------------
# کلمات غیرمجاز پرامپت سفارشی (بخش «عکس سفارشی») + کلید خاموش‌کن
# سراسری prompt_filter_enabled. تطبیق در
# app.services.prompt_filter است؛ اینجا فقط مدیریت لیست است.


def _blocklist_admin(row):
    return {
        "id": row.id,
        "phrase": row.phrase,
        "is_active": row.is_active,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@admin_bp.get("/admin/prompt-blocklist")
@require_admin
def admin_list_prompt_blocklist():
    rows = (
        AppPromptBlocklist.query.order_by(
            AppPromptBlocklist.created_at.desc(), AppPromptBlocklist.id.desc()
        ).all()
    )
    return jsonify([_blocklist_admin(r) for r in rows])


@admin_bp.post("/admin/prompt-blocklist")
@require_admin
def admin_add_prompt_blocklist():
    from .services.prompt_filter import normalize_text

    body = request.json or {}
    phrase = (body.get("phrase") or "").strip()
    if not phrase:
        return jsonify({"error": "phrase required"}), 400
    if len(phrase) > 255:
        return jsonify({"error": "phrase too long"}), 400
    # تکراری یعنی همان عبارت یا صورت نرمال‌شده‌ی آن (مثلاً «سكس» با
    # کاف عربی، همان «سکس» است)؛ وگرنه لیست با شکل‌های دست‌کاری‌شده
    # پر می‌شود.
    norm = normalize_text(phrase)
    for row in AppPromptBlocklist.query.all():
        if normalize_text(row.phrase) == norm:
            return jsonify({"error": "phrase already exists"}), 400
    row = AppPromptBlocklist(phrase=phrase, is_active=True)
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "phrase already exists"}), 400
    return jsonify(_blocklist_admin(row)), 201


@admin_bp.delete("/admin/prompt-blocklist/<int:row_id>")
@require_admin
def admin_delete_prompt_blocklist(row_id):
    row = AppPromptBlocklist.query.get(row_id)
    if not row:
        return jsonify({"error": "not found"}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({"ok": True})


@admin_bp.get("/admin/prompt-filter")
@require_admin
def admin_get_prompt_filter():
    return jsonify({"enabled": _prompt_filter_enabled()})


@admin_bp.put("/admin/prompt-filter")
@require_admin
def admin_put_prompt_filter():
    body = request.json or {}
    if "enabled" not in body:
        return jsonify({"error": "enabled required"}), 400
    enabled = bool(body.get("enabled"))
    row = AppSetting.query.get("prompt_filter_enabled")
    if row:
        row.value = "1" if enabled else "0"
    else:
        db.session.add(
            AppSetting(
                key="prompt_filter_enabled", value="1" if enabled else "0"
            )
        )
    db.session.commit()
    return jsonify({"enabled": enabled})


# ---------------- admin: users ----------------


def _user_admin(u):
    return {
        "id": u.id,
        "mobile": u.mobile,
        "bazaar_account_id": u.bazaar_account_id,
        "name": u.name,
        "status": u.status,
        "store": u.store,
        "free_image_credits": u.free_image_credits,
        "free_voice_credits": u.free_voice_credits,
        "balance": coins_svc.get_balance(u),
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "last_app_version_code": getattr(u, "last_app_version_code", None),
        "last_platform": getattr(u, "last_platform", None),
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


@admin_bp.get("/admin/users")
@require_admin
def admin_list_users():
    query = AppUser.query
    search = (request.args.get("search") or "").strip()
    if search:
        if search.isdigit():
            query = query.filter(
                or_(
                    AppUser.mobile.like(f"%{search}%"),
                    AppUser.id == int(search),
                )
            )
        else:
            query = query.filter(AppUser.mobile.like(f"%{search}%"))
    is_active = request.args.get("is_active")
    if is_active == "true":
        query = query.filter_by(status="active")
    elif is_active == "false":
        query = query.filter_by(status="blocked")
    store = request.args.get("store")
    if store in ("bazaar", "myket", "eitaa"):
        query = query.filter_by(store=store)
    query = query.order_by(AppUser.id.desc())
    users, meta = _paginate(query)
    return jsonify({"items": [_user_admin(u) for u in users], **meta})


@admin_bp.get("/admin/users/<int:user_id>")
@require_admin
def admin_get_user(user_id):
    """جزئیات کاربر، مثل نورا: تولیدها + دفتر سکه + گالری."""
    u = AppUser.query.get(user_id)
    if not u:
        return jsonify({"error": "user not found"}), 404
    worlds = {w.id: w.name for w in AppWorld.query.all()}
    models = {m.id: m.name for m in AppModel.query.all()}
    gens = (
        AppGeneration.query.filter_by(user_id=u.id)
        .filter(AppGeneration.status != "failed")
        .order_by(AppGeneration.id.desc())
        .all()
    )
    failed_gens = (
        AppGeneration.query.filter_by(user_id=u.id, status="failed")
        .order_by(AppGeneration.id.desc())
        .limit(20)
        .all()
    )
    ledger = (
        AppCoinLedger.query.filter_by(user_id=u.id)
        .order_by(AppCoinLedger.id.desc())
        .all()
    )
    gallery = (
        AppGallery.query.filter_by(user_id=u.id)
        .order_by(AppGallery.id.desc())
        .all()
    )
    # نشست‌ها: ردیف‌های توکن دستگاه کاربر (مقدار توکن هرگز برگردانده
    # نمی‌شود)؛ updated_at یعنی آخرین باز شدن اپ، چون اپ در هر اجرا
    # توکنش را دوباره ثبت می‌کند.
    sessions = (
        AppDeviceToken.query.filter_by(user_id=u.id)
        .order_by(AppDeviceToken.updated_at.desc())
        .all()
    )
    # ردیف‌های مرده پنهان می‌شوند (مثل نگارخانه‌ی عمومی).
    if not current_app.config.get("S3_ENDPOINT"):
        gens = [
            g for g in gens if g.output_url is None or _upload_file_exists(g.output_url)
        ]
        gallery = [
            r for r in gallery if not r.image_url or _upload_file_exists(r.image_url)
        ]
    # تولیدهای کاربر صفحه‌بندی می‌شوند و همه‌شان در دسترس‌اند
    # (?gen_page=&gen_page_size=)؛ صفحه‌بندی روی لیستِ فیلترشده اعمال
    # می‌شود تا ردیف‌های مرده جای ردیف‌های سالم را نگیرند و total
    # فقط ردیف‌های دیده‌شده را بشمارد.
    try:
        gen_page = max(1, int(request.args.get("gen_page", 1)))
    except (TypeError, ValueError):
        gen_page = 1
    try:
        gen_page_size = min(
            max(int(request.args.get("gen_page_size", 20)), 1), 200
        )
    except (TypeError, ValueError):
        gen_page_size = 20
    generations_meta = {
        "total": len(gens),
        "page": gen_page,
        "page_size": gen_page_size,
    }
    gen_start = (gen_page - 1) * gen_page_size
    gens = gens[gen_start:gen_start + gen_page_size]
    gallery = gallery[:20]
    return jsonify(
        {
            **_user_admin(u),
            "generations": [
                {
                    "id": g.id,
                    "kind": g.kind,
                    "world": worlds.get(g.world_id),
                    "user_prompt": g.user_prompt,
                    "model": models.get(g.model_id),
                    "status": g.status,
                    "coin_cost": g.coin_cost,
                    "charged": bool(g.charged),
                    "output_url": g.output_url,
                    "created_at": g.created_at.isoformat() if g.created_at else None,
                }
                for g in gens
            ],
            "generations_meta": generations_meta,
            "failed_generations": [
                {
                    "id": g.id,
                    "world": worlds.get(g.world_id),
                    # گزارش ناموفق کاربر: علت ناموفق بودن و، اگر
                    # «عکس سفارشی» است، پرامپت خود کاربر.
                    "user_prompt": g.user_prompt,
                    "model": models.get(g.model_id),
                    "error_message": g.error_message,
                    "created_at": g.created_at.isoformat() if g.created_at else None,
                }
                for g in failed_gens
            ],
            "ledger": [
                {
                    "id": r.id,
                    "delta": r.delta,
                    "reason": r.reason,
                    "ref_type": r.ref_type,
                    "ref_id": r.ref_id,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in ledger
            ],
            "gallery": [
                {
                    "id": r.id,
                    "image_url": r.image_url,
                    "status": r.status,
                    "published_in_app": bool(r.published_in_app),
                }
                for r in gallery
            ],
            "sessions": [
                {
                    "platform": s.platform,
                    # نسخه‌ی ۲۵: نسخه و استور کنار آخرین فعالیت هر نشست.
                    "app_version_code": getattr(s, "app_version_code", None),
                    "store": getattr(s, "store", None),
                    "created_at": s.created_at.isoformat() if s.created_at else None,
                    "updated_at": s.updated_at.isoformat() if s.updated_at else None,
                }
                for s in sessions
            ],
        }
    )


@admin_bp.post("/admin/users/<int:user_id>/coin-adjust")
@require_admin
def admin_user_coin_adjust(user_id):
    """تعدیل دستی سکه، مثل wallet-adjustment نورا."""
    u = AppUser.query.get(user_id)
    if not u:
        return jsonify({"error": "user not found"}), 404
    body = request.json or {}
    try:
        delta = int(body.get("delta"))
    except (TypeError, ValueError):
        return jsonify({"error": "delta (int) required"}), 400
    if delta == 0 or abs(delta) > 100000:
        return jsonify({"error": "delta must be non-zero and within 100000"}), 400
    try:
        balance = coins_svc.adjust_coins(
            u, delta, reason=(str(body.get("reason") or "admin")[:200])
        )
    except ValueError:
        return jsonify({"error": "insufficient balance"}), 400
    return jsonify({"id": u.id, "balance": balance})


@admin_bp.post("/admin/users/<int:user_id>/gift-image")
@require_admin
def admin_user_gift_image(user_id):
    """هدیه‌ی دستی ۱ تصویر رایگان به کاربر (دکمه‌ی «هدیه» در لیست کاربران)."""
    u = AppUser.query.get(user_id)
    if not u:
        return jsonify({"error": "user not found"}), 404
    u.free_image_credits = (u.free_image_credits or 0) + 1
    db.session.add(u)
    db.session.commit()
    return jsonify({"id": u.id, "free_image_credits": u.free_image_credits})


@admin_bp.patch("/admin/users/<int:user_id>")
@require_admin
def admin_update_user(user_id):
    """مسدود/رفع مسدود کاربر."""
    u = AppUser.query.get(user_id)
    if not u:
        return jsonify({"error": "user not found"}), 404
    body = request.json or {}
    if "status" in body:
        if body["status"] not in ("active", "blocked"):
            return jsonify({"error": "status must be active or blocked"}), 400
        u.status = body["status"]
    db.session.commit()
    return jsonify({"id": u.id, "status": u.status})


# ---------------- admin: auth (ورود یوزر/پسورد) ----------------
# توکن env همچنان راه ورود اصلی می‌ماند (ساخت اولین ادمین با همان توکن
# انجام می‌شود)؛ لاگین یوزر/پسورد برای استفاده‌ی روزمره است.

ADMIN_JWT_DAYS = 7


def _admin_jwt_for(admin_user):
    payload = {
        "admin": True,
        "admin_user": admin_user.username,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(days=ADMIN_JWT_DAYS),
    }
    return jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm="HS256")


@admin_bp.post("/admin/auth/login")
def admin_login():
    body = request.json or {}
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return jsonify({"error": "username and password required"}), 400
    user = AppAdminUser.query.filter_by(username=username).first()
    if (
        not user
        or not user.is_active
        or not check_password_hash(user.password_hash, password)
    ):
        return jsonify({"error": "invalid credentials"}), 401
    return jsonify({"token": _admin_jwt_for(user), "username": user.username})


def _admin_user_admin(u):
    return {
        "id": u.id,
        "username": u.username,
        "is_active": bool(u.is_active),
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


@admin_bp.get("/admin/admin-users")
@require_admin
def admin_list_admin_users():
    rows = AppAdminUser.query.order_by(AppAdminUser.id).all()
    return jsonify([_admin_user_admin(u) for u in rows])


@admin_bp.post("/admin/admin-users")
@require_admin
def admin_create_admin_user():
    body = request.json or {}
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or len(password) < 6:
        return jsonify({"error": "username required and password min 6 chars"}), 400
    if AppAdminUser.query.filter_by(username=username).first():
        return jsonify({"error": "username exists"}), 409
    u = AppAdminUser(
        username=username,
        password_hash=generate_password_hash(password),
        is_active=bool(body.get("is_active", True)),
    )
    db.session.add(u)
    db.session.commit()
    return jsonify(_admin_user_admin(u)), 201


@admin_bp.patch("/admin/admin-users/<int:admin_user_id>")
@require_admin
def admin_update_admin_user(admin_user_id):
    u = AppAdminUser.query.get(admin_user_id)
    if not u:
        return jsonify({"error": "admin user not found"}), 404
    body = request.json or {}
    if body.get("password"):
        if len(body["password"]) < 6:
            return jsonify({"error": "password min 6 chars"}), 400
        u.password_hash = generate_password_hash(body["password"])
    if "is_active" in body:
        u.is_active = bool(body["is_active"])
    db.session.commit()
    return jsonify(_admin_user_admin(u))


@admin_bp.delete("/admin/admin-users/<int:admin_user_id>")
@require_admin
def admin_delete_admin_user(admin_user_id):
    u = AppAdminUser.query.get(admin_user_id)
    if not u:
        return jsonify({"error": "admin user not found"}), 404
    if AppAdminUser.query.count() <= 1:
        return jsonify({"error": "cannot delete the last admin user"}), 409
    db.session.delete(u)
    db.session.commit()
    return jsonify({"ok": True})


# ---------------- admin: purchases (پرداخت‌های بازار) ----------------


def _purchase_admin(r, mobile, pack_name, pack_coins):
    tok = r.bazaar_purchase_token or ""
    return {
        "id": r.id,
        "user_id": r.user_id,
        "mobile": mobile,
        "pack_name": pack_name,
        "pack_coins": pack_coins,
        "amount_irr": r.amount_irr,
        "status": r.status,
        # توکن کامل خرید بازار در ادمین نمایش داده می‌شود (دستور ۲۰۲۶-۱۱-۱۷).
        "token": tok,
        "token_tail": ("…" + tok[-6:]) if len(tok) > 6 else tok,
        # v17 زیبال: درگاه + trackId (ردیف زیبال توکن بازار ندارد).
        "gateway": getattr(r, "gateway", "bazaar"),
        "zibal_track_id": getattr(r, "zibal_track_id", None),
        # v19: پی‌لود توسعه‌دهنده‌ی خرید (بازار/مایکت)؛ NULL یعنی اپِ
        # قدیمی چیزی نفرستاده است.
        "developer_payload": getattr(r, "developer_payload", None),
        "verified_at": r.verified_at.isoformat() if r.verified_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@admin_bp.get("/admin/purchases")
@require_admin
def admin_list_purchases():
    # حذف منطقی (۲۰۲۶-۱۱-۲۲): ردیف‌های حذف‌شده اینجا دیده نمی‌شوند
    # (مودال «حذف‌شده‌ها» آن‌ها را نشان می‌دهد)؛ totals هم روی همان
    # کوئری فیلترشده حساب می‌شود.
    query = AppPurchase.query.filter(AppPurchase.deleted_at.is_(None))
    status = request.args.get("status")
    if status:
        query = query.filter(AppPurchase.status == status)
    gateway = request.args.get("gateway")
    if gateway:
        query = query.filter(AppPurchase.gateway == gateway)
    mobile = (request.args.get("mobile") or "").strip()
    if mobile:
        digits = "".join(c for c in mobile if c.isdigit())
        if digits:
            query = query.join(
                AppUser, AppPurchase.user_id == AppUser.id
            ).filter(AppUser.mobile.like(f"%{digits}%"))
        else:
            query = query.filter(False)
    user_id = (request.args.get("user_id") or "").strip()
    if user_id:
        try:
            # filter() صریح، نه filter_by: اگر فیلتر موبایل join زده
            # باشد، filter_by روی فضای app_users می‌افتد و خطا می‌دهد.
            query = query.filter(AppPurchase.user_id == int(user_id))
        except ValueError:
            query = query.filter(False)
    token = (request.args.get("token") or "").strip()
    if token:
        like = f"%{token}%"
        query = query.filter(
            or_(
                AppPurchase.bazaar_purchase_token.like(like),
                AppPurchase.zibal_track_id.like(like),
            )
        )
    for arg, col in (("date_from", None), ("date_to", None)):
        val = request.args.get(arg)
        if val:
            try:
                dt = datetime.datetime.strptime(val, "%Y-%m-%d")
            except ValueError:
                continue
            # تاریخ ورودی روز تقویمی تهران است (ادمین تاریخ شمسی می‌زند و
            # فرانت آن را به میلادی تبدیل می‌کند)؛ created_at به UTC ذخیره
            # می‌شود، پس شروع روز تهران = نیمه‌شب UTC منهای ۳:۳۰.
            dt = dt - datetime.timedelta(hours=3, minutes=30)
            if arg == "date_from":
                query = query.filter(AppPurchase.created_at >= dt)
            else:
                query = query.filter(
                    AppPurchase.created_at < dt + datetime.timedelta(days=1)
                )
    totals = {
        "count": query.count(),
        # SUM روی MySQL عدد Decimal برمی‌گرداند؛ int می‌کنیم تا JSON
        # عدد بدهد و toLocaleString در ادمین درست فرمت کند.
        "amount_irr": int(
            query.with_entities(
                func.coalesce(func.sum(AppPurchase.amount_irr), 0)
            ).scalar()
            or 0
        ),
    }
    query = query.order_by(AppPurchase.id.desc())
    rows, meta = _paginate(query)
    users = {u.id: u.mobile for u in AppUser.query.all()}
    packs = {p.id: (p.name, p.coins) for p in AppCoinPack.query.all()}
    out = []
    for r in rows:
        name, coins = packs.get(r.pack_id, (None, None))
        out.append(_purchase_admin(r, users.get(r.user_id), name, coins))
    return jsonify({"items": out, "totals": totals, **meta})


@admin_bp.get("/admin/purchases/deleted")
@require_admin
def admin_list_deleted_purchases():
    """پرداخت‌های حذف‌شده (حذف منطقی، ۲۰۲۶-۱۱-۲۲) — مودال «حذف‌شده‌ها».

    فقط ردیف‌های deleted_at IS NOT NULL. جست‌وجوی اختیاری q روی
    توکن بازار یا trackId زیبال (LIKE %q%) — برای پیدا کردن پرداختی
    که کاربر می‌گوید انجام داده ولی در لیست نیست. صفحه‌بندی مثل
    لیست اصلی؛ هر آیتم همان فیلدهای _purchase_admin را دارد به‌علاوه‌ی
    deleted_at.
    """
    query = AppPurchase.query.filter(AppPurchase.deleted_at.isnot(None))
    q = (request.args.get("q") or "").strip()
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                AppPurchase.bazaar_purchase_token.like(like),
                AppPurchase.zibal_track_id.like(like),
            )
        )
    query = query.order_by(AppPurchase.id.desc())
    rows, meta = _paginate(query)
    users = {u.id: u.mobile for u in AppUser.query.all()}
    packs = {p.id: (p.name, p.coins) for p in AppCoinPack.query.all()}
    out = []
    for r in rows:
        name, coins = packs.get(r.pack_id, (None, None))
        item = _purchase_admin(r, users.get(r.user_id), name, coins)
        item["deleted_at"] = (
            r.deleted_at.isoformat() if r.deleted_at else None
        )
        out.append(item)
    return jsonify({"items": out, **meta})


@admin_bp.get("/admin/purchases/<int:purchase_id>")
@require_admin
def admin_get_purchase(purchase_id):
    r = AppPurchase.query.get(purchase_id)
    if not r:
        return jsonify({"error": "purchase not found"}), 404
    user = AppUser.query.get(r.user_id)
    pack = AppCoinPack.query.get(r.pack_id)
    return jsonify(
        _purchase_admin(
            r,
            user.mobile if user else None,
            pack.name if pack else None,
            pack.coins if pack else None,
        )
    )


# ---------------- admin: verify attempts + stale pendings (نسخه‌ی ۱۶) ----------------


def _verify_attempt_admin(a):
    tok = a.purchase_token or ""
    return {
        "id": a.id,
        "user_id": a.user_id,
        "pack_id": a.pack_id,
        # توکن کامل در تلاش‌های وریفای نمایش داده نمی‌شود (فقط ۶ کاراکتر آخر).
        "token_tail": ("…" + tok[-6:]) if len(tok) > 6 else tok,
        "store": a.store,
        "success": bool(a.success),
        "error": a.error,
        "pending_id": a.pending_id,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


@admin_bp.get("/admin/verify-attempts")
@require_admin
def admin_list_verify_attempts():
    query = AppVerifyAttempt.query.order_by(AppVerifyAttempt.id.desc())
    rows, meta = _paginate(query)
    return jsonify({"items": [_verify_attempt_admin(a) for a in rows], **meta})


@admin_bp.delete("/admin/verify-attempts/bulk")
@require_admin
def admin_bulk_delete_verify_attempts():
    """حذف گروهی تلاش‌های وریفای — فقط ردیف‌های تشخیصی.

    ورودی: {"ids": [...]} یا {"all": true}. تلاش‌ها فقط لاگ
    تشخیصی‌اند (توکن کامل ندارند، هیچ FKای به آن‌ها نیست و ردیف
    خرید سند اصلی است)؛ حذفشان خریدها، سکه‌ها و ledger را دست
    نمی‌زند.
    """
    body = request.get_json(silent=True) or {}
    ids = body.get("ids") or []
    if body.get("all"):
        deleted = AppVerifyAttempt.query.delete(synchronize_session=False)
        db.session.commit()
        return jsonify({"ok": True, "deleted": deleted})
    if not ids:
        return jsonify({"error": "ids or all required"}), 400
    try:
        ids = [int(i) for i in ids]
    except (TypeError, ValueError):
        return jsonify({"error": "bad ids"}), 400
    deleted = AppVerifyAttempt.query.filter(
        AppVerifyAttempt.id.in_(ids)
    ).delete(synchronize_session=False)
    db.session.commit()
    return jsonify({"ok": True, "deleted": deleted})


STALE_PENDING_MINUTES = 30


@admin_bp.get("/admin/purchases/stale")
@require_admin
def admin_list_stale_purchases():
    """خریدهای pending قدیمی‌تر از ۳۰ دقیقه (مانیتور نسخه‌ی ۱۶).

    ردیف‌های بدون توکن همان‌هایی‌اند که expire_pending_purchases.py
    حذف می‌کند؛ ردیف‌های توکن‌دار هرگز منقضی نمی‌شوند و اینجا فقط
    برای پیگیری دیده می‌شوند.
    """
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(
        minutes=STALE_PENDING_MINUTES
    )
    query = (
        AppPurchase.query.filter(
            AppPurchase.status == "pending",
            AppPurchase.created_at < cutoff,
            AppPurchase.deleted_at.is_(None),
        ).order_by(AppPurchase.id.desc())
    )
    rows, meta = _paginate(query)
    return jsonify(
        {
            "items": [
                {
                    "id": r.id,
                    "pack_id": r.pack_id,
                    "user_id": r.user_id,
                    "amount_irr": r.amount_irr,
                    # توکن کامل هرگز به ادمین نمی‌رسد؛ فقط دم آن (مثل
                    # _purchase_admin) تا معلوم باشد توکن هست یا نه.
                    "purchase_token": (
                        ("…" + tok[-6:])
                        if (tok := r.bazaar_purchase_token) and len(tok) > 6
                        else tok
                    ),
                    "has_purchase_token": bool(r.bazaar_purchase_token),
                    "created_at": (
                        r.created_at.isoformat() if r.created_at else None
                    ),
                }
                for r in rows
            ],
            **meta,
        }
    )


# ---------------- admin: image reports (UGC، نسخه‌ی ۱۶) ----------------


@admin_bp.get("/admin/reports")
@require_admin
def admin_list_reports():
    query = AppImageReport.query.order_by(AppImageReport.id.desc())
    # اول همه‌ی ردیف‌ها خوانده و فیلتر می‌شوند، بعد صفحه‌بندی می‌شود تا
    # total فقط ردیف‌های دیده‌شده را بشمارد.
    rows = query.all()
    gen_ids = {r.generation_id for r in rows}
    gens = {
        g.id: g
        for g in AppGeneration.query.filter(
            AppGeneration.id.in_(gen_ids)
        ).all()
    } if gen_ids else {}
    # ردیف‌های مرده پنهان می‌شوند: عکسی که فایلش روی دیسک نیست.
    if not current_app.config.get("S3_ENDPOINT"):
        rows = [
            r
            for r in rows
            if r.generation_id not in gens
            or not gens[r.generation_id].output_url
            or _upload_file_exists(gens[r.generation_id].output_url)
        ]
    rows, meta = _paginate_list(rows)
    spent_ids = _spent_generation_ids([r.generation_id for r in rows])
    return jsonify(
        {
            "items": [
                {
                    "id": r.id,
                    "generation_id": r.generation_id,
                    "is_free": r.generation_id not in spent_ids,
                    "image_url": (
                        gens[r.generation_id].output_url
                        if r.generation_id in gens else None
                    ),
                    "user_id": r.user_id,
                    "reason": r.reason,
                    "status": r.status,
                    "admin_reply": r.admin_reply,
                    "replied_at": r.replied_at.isoformat() if r.replied_at else None,
                    "created_at": (
                        r.created_at.isoformat() if r.created_at else None
                    ),
                }
                for r in rows
            ],
            **meta,
        }
    )


@admin_bp.patch("/admin/reports/<int:report_id>")
@require_admin
def admin_update_report(report_id):
    row = AppImageReport.query.get(report_id)
    if not row:
        return jsonify({"error": "report not found"}), 404
    body = request.json or {}
    if "reply" in body:
        reply = str(body.get("reply") or "").strip()
        if not reply:
            return jsonify({"error": "reply required"}), 400
        row.admin_reply = reply[:2000]
        row.replied_at = datetime.datetime.utcnow()
        row.reply_read_at = None
        if row.status == "pending":
            row.status = "reviewed"
        db.session.commit()
        return jsonify({"id": row.id, "status": row.status, "admin_reply": row.admin_reply})
    status = body.get("status")
    if status not in ("reviewed", "dismissed"):
        return jsonify(
            {"error": "status must be reviewed or dismissed"}
        ), 400
    row.status = status
    db.session.commit()
    return jsonify({"id": row.id, "status": row.status})


@admin_bp.delete("/admin/reports/bulk")
@require_admin
def admin_bulk_delete_reports():
    """حذف گروهی گزارش‌های عکس — فقط ردیف گزارش؛ عکس و نسل دست نمی‌خورند.
    ورودی: {"ids": [...]} یا {"statuses": ["reviewed", "dismissed"]}؛
    حذف بر اساس وضعیت فقط reviewed/dismissed را می‌پذیرد — pending
    هرگز با این مسیر پاک نمی‌شود."""
    body = request.get_json(silent=True) or {}
    ids = body.get("ids") or []
    statuses = body.get("statuses") or []
    if not ids and not statuses:
        return jsonify({"error": "ids or statuses required"}), 400
    query = AppImageReport.query
    if ids:
        try:
            ids = [int(i) for i in ids]
        except (TypeError, ValueError):
            return jsonify({"error": "bad ids"}), 400
        query = query.filter(AppImageReport.id.in_(ids))
    if statuses:
        allowed = {"reviewed", "dismissed"}
        if any(s not in allowed for s in statuses):
            return jsonify({"error": "statuses must be reviewed or dismissed"}), 400
        query = query.filter(AppImageReport.status.in_(statuses))
    deleted = query.delete(synchronize_session=False)
    db.session.commit()
    return jsonify({"ok": True, "deleted": deleted})


@admin_bp.delete("/admin/purchases/bulk")
@require_admin
def admin_bulk_delete_purchases():
    """حذف گروهی پرداخت‌ها — فقط ردیف‌های pending و failed.

    حذف منطقی (۲۰۲۶-۱۱-۲۲): ردیف DELETE نمی‌شود، فقط deleted_at پر
    می‌شود تا بعداً از مودال «حذف‌شده‌ها» پیداشدنی بماند؛ وریفایِ
    دیرهنگام با همان توکن آن را برمی‌گرداند. ردیفِ از قبل حذف‌شده
    دوباره شمرده نمی‌شود.
    ورودی: {"ids": [...]} یا {"statuses": ["pending", "failed"]}؛
    حذف بر اساس وضعیت فقط pending/failed را می‌پذیرد — consumed و
    verified هرگز با این مسیر پاک نمی‌شوند: آن‌ها سند مالی‌اند و
    لنگر idempotency وریفای (جست‌وجو بر اساس توکن/ترک‌آیدی)؛ حذف
    یک ردیف مصرف‌شده یعنی ارسال دوباره‌ی همان توکن یک پرداخت تازه
    می‌سازد و سکه را دوباره واریز می‌کند. ردیف‌های ledger دست
    نمی‌خورند (ref_id فقط نوشته می‌شود، هیچ joinای روی آن نیست).
    در حذف با ids، ردیف‌های consumed/verified رد می‌شوند و در
    skipped برمی‌گردند.
    محافظت (فیکس باگ ۷۵۴، ۲۰۲۶-۱۱-۱۹): ردیف زیبال با trackId تا
    ۱ ساعت قابل وریفای مجدد است و پاک نمی‌شود؛ ردیف pendingِ دارای
    توکن بازار/مایکت هم هرگز پاک نمی‌شود (کرون انقضا هم آن را
    لمس نمی‌کند) — این‌ها در skipped برمی‌گردند.
    """
    body = request.get_json(silent=True) or {}
    ids = body.get("ids") or []
    statuses = body.get("statuses") or []
    if not ids and not statuses:
        return jsonify({"error": "ids or statuses required"}), 400
    allowed = {"pending", "failed"}
    query = AppPurchase.query
    if ids:
        try:
            ids = [int(i) for i in ids]
        except (TypeError, ValueError):
            return jsonify({"error": "bad ids"}), 400
        query = query.filter(AppPurchase.id.in_(ids))
    if statuses:
        if any(s not in allowed for s in statuses):
            return jsonify({"error": "statuses must be pending or failed"}), 400
        query = query.filter(AppPurchase.status.in_(statuses))
    # ردیفِ از قبل حذف‌شده دوباره شمرده نمی‌شود.
    query = query.filter(AppPurchase.deleted_at.is_(None))
    rows = query.all()
    deleted = 0
    skipped = []
    now = datetime.datetime.utcnow()
    for row in rows:
        if row.status not in allowed:
            skipped.append({"id": row.id, "reason": "not pending/failed"})
            continue
        if getattr(row, "gateway", "bazaar") == "zibal" and row.zibal_track_id:
            # خرید زیبال با trackId هنوز قابل وریفای مجدد است
            # (کالبک/ریچک/جارو می‌تواند آن را تسویه کند)؛ تا ۱ ساعت پاک نمی‌شود.
            age = (
                (datetime.datetime.utcnow() - row.created_at)
                if row.created_at
                else datetime.timedelta(days=999)
            )
            if age < datetime.timedelta(minutes=ZIBAL_STALE_MINUTES):
                skipped.append(
                    {"id": row.id, "reason": "zibal purchase with track_id, too recent"}
                )
                continue
        if row.status == "pending" and row.bazaar_purchase_token:
            # ردیف دارای توکن بازار/مایکت: لنگر idempotency و لینک
            # pending_id اپ؛ کرون انقضا هم هرگز آن را لمس نمی‌کند.
            skipped.append(
                {"id": row.id, "reason": "pending purchase has a store token"}
            )
            continue
        # حذف منطقی: ردیف سر جایش می‌ماند، فقط deleted_at پر می‌شود.
        row.deleted_at = now
        deleted += 1
    db.session.commit()
    return jsonify({"ok": True, "deleted": deleted, "skipped": skipped})


# ---------------- admin: tickets (نسخه‌ی ۱۸) ----------------


def _ticket_admin(t, with_messages=False):
    payload = _ticket_public(t, with_messages=with_messages)
    payload["user_id"] = t.user_id
    return payload


@admin_bp.get("/admin/tickets")
@require_admin
def admin_list_tickets():
    tickets = AppTicket.query.order_by(AppTicket.id.desc()).all()
    return jsonify([_ticket_admin(t) for t in tickets])


@admin_bp.get("/admin/tickets/<int:ticket_id>")
@require_admin
def admin_get_ticket(ticket_id):
    t = AppTicket.query.get(ticket_id)
    if not t:
        return jsonify({"error": "not found"}), 404
    return jsonify(_ticket_admin(t, with_messages=True))


@admin_bp.post("/admin/tickets/<int:ticket_id>/messages")
@require_admin
def admin_reply_ticket(ticket_id):
    body = request.json or {}
    text = (body.get("body") or "").strip()
    if not text:
        return jsonify({"error": "body required"}), 400
    if len(text) > MAX_TICKET_BODY_CHARS:
        return jsonify({"error": "body too long"}), 400
    t = AppTicket.query.get(ticket_id)
    if not t:
        return jsonify({"error": "not found"}), 404
    m = AppTicketMessage(ticket_id=t.id, sender="admin", body=text)
    db.session.add(m)
    t.updated_at = datetime.datetime.utcnow()
    db.session.commit()
    return jsonify(_ticket_message_public(m)), 201


@admin_bp.patch("/admin/tickets/<int:ticket_id>")
@require_admin
def admin_update_ticket(ticket_id):
    body = request.json or {}
    status = body.get("status")
    if status not in ("open", "closed"):
        return jsonify({"error": 'status must be "open" or "closed"'}), 400
    t = AppTicket.query.get(ticket_id)
    if not t:
        return jsonify({"error": "not found"}), 404
    t.status = status
    db.session.commit()
    return jsonify(_ticket_admin(t))


@admin_bp.delete("/admin/tickets/<int:ticket_id>")
@require_admin
def admin_delete_ticket(ticket_id):
    t = AppTicket.query.get(ticket_id)
    if not t:
        return jsonify({"error": "not found"}), 404
    AppTicketMessage.query.filter_by(ticket_id=t.id).delete()
    db.session.delete(t)
    db.session.commit()
    return jsonify({"deleted": ticket_id})


# ---------------- admin: models (ساخت مدل جدید) ----------------
# ویرایش مدل از قبل بود؛ ساخت مدل جدید اضافه شد.


@admin_bp.post("/admin/models")
@require_admin
def admin_create_model():
    body = request.json or {}
    for field in ("name", "capability"):
        if not body.get(field):
            return jsonify({"error": f"{field} required"}), 400
    if body["capability"] not in ("generate_image", "edit_image", "image", "text"):
        return jsonify({"error": "invalid capability"}), 400
    if body["capability"] == "text" and body.get("provider_type") not in ("cloudflare_text", "groq_text"):
        return jsonify({"error": "text models must use cloudflare_text or groq_text"}), 400
    if body.get("kind") not in (None, "image"):
        return jsonify({"error": "app models are image-only"}), 400
    if "proxy_url" in body and not _valid_proxy_url(body.get("proxy_url")):
        return jsonify({"error": "proxy_url must be an https url"}), 400
    slug = (body.get("slug") or "").strip() or _slugify(body["name"])
    if AppModel.query.filter_by(slug=slug).first():
        return jsonify({"error": "slug exists"}), 409
    m = AppModel(
        kind="image",
        name=body["name"],
        slug=slug,
        provider=body.get("provider", ""),
        provider_type=body.get("provider_type", "openai_compat"),
        provider_model_name=body.get("provider_model_name") or body["name"],
        base_url=body.get("base_url"),
        config_json=_store_provider_creds(
            None,
            body.get("base_url"),
            body.get("api_key"),
            (body.get("proxy_url") or "").strip()
            if "proxy_url" in body
            else None,
        ),
        capability=body["capability"],
        pricing_type=body.get("pricing_type", "image_count"),
        tokenizer_encoding=body.get("tokenizer_encoding"),
        description=body.get("description"),
        default_max_output_tokens=body.get("default_max_output_tokens"),
        max_prompt_chars=body.get("max_prompt_chars"),
        max_history_messages=body.get("max_history_messages"),
        max_history_tokens=body.get("max_history_tokens"),
        is_active=bool(body.get("is_active", True)),
    )
    db.session.add(m)
    db.session.commit()
    return jsonify(_model_public(m)), 201


# ---------------- admin: gallery (همه، برای تاریخچه) ----------------


@admin_bp.get("/admin/gallery")
@require_admin
def admin_gallery_all():
    query = AppGallery.query
    status = request.args.get("status")
    if status:
        query = query.filter_by(status=status)
    query = query.order_by(AppGallery.id.desc())
    # اول همه‌ی ردیف‌ها خوانده و فیلتر می‌شوند، بعد صفحه‌بندی می‌شود تا
    # total فقط ردیف‌های دیده‌شده را بشمارد.
    rows = query.all()
    # ردیف‌های مرده پنهان می‌شوند: عکسی که فایلش روی دیسک نیست.
    if not current_app.config.get("S3_ENDPOINT"):
        rows = [r for r in rows if not r.image_url or _upload_file_exists(r.image_url)]
    rows, meta = _paginate_list(rows)
    users = {u.id: u.mobile for u in AppUser.query.all()}
    admins = {a.id: a.username for a in AppAdminUser.query.all()}
    spent_ids = _spent_generation_ids([r.generation_id for r in rows])
    worlds = _gallery_world_names([r.generation_id for r in rows])
    out = []
    for r in rows:
        out.append(
            {
                "id": r.id,
                "user_id": r.user_id,
                "mobile": users.get(r.user_id),
                "generation_id": r.generation_id,
                "world": worlds.get(r.generation_id),
                "is_free": r.generation_id not in spent_ids,
                "image_url": r.image_url,
                "status": r.status,
                "published_in_app": bool(r.published_in_app),
                "bale_published_at": r.bale_published_at.isoformat()
                if r.bale_published_at
                else None,
                "bale_message_id": r.bale_message_id,
                "reviewed_by": admins.get(r.reviewed_by_admin_id),
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
                "rejection_reason": r.rejection_reason,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    return jsonify({"items": out, **meta})


# ---------------- admin: world sample upload ----------------

SAMPLE_EXTS = {"jpg", "jpeg", "png", "webp"}
SAMPLE_MAX_BYTES = 5 * 1024 * 1024


@admin_bp.post("/admin/worlds/<int:world_id>/sample")
@require_admin
def admin_upload_world_sample(world_id):
    """فایل نمونه را ذخیره می‌کند و URL را برمی‌گرداند؛ خود دنیا با PATCH
    جداگانه به‌روز می‌شود (مثل ویرایش دستی لینک)."""
    w = AppWorld.query.get(world_id)
    if not w:
        return jsonify({"error": "world not found"}), 404
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"error": "file required"}), 400
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in SAMPLE_EXTS:
        return jsonify({"error": "only jpg/png/webp allowed"}), 400
    data = f.read()
    if len(data) > SAMPLE_MAX_BYTES:
        return jsonify({"error": "file too large (max 5MB)"}), 413
    filename = secure_filename(f"{w.slug}.{ext}")
    dest_dir = os.path.join(current_app.static_folder, "worlds")
    os.makedirs(dest_dir, exist_ok=True)
    with open(os.path.join(dest_dir, filename), "wb") as fh:
        fh.write(data)
    url = request.host_url.rstrip("/") + "/static/worlds/" + filename
    return jsonify({"sample_image_url": url})


# ---------------- admin: ad-slot icon upload ----------------

AD_ICON_EXTS = {"png", "jpg", "jpeg", "webp"}
AD_ICON_MIMES = {"image/png", "image/jpeg", "image/webp"}
AD_ICON_MAX_BYTES = 2 * 1024 * 1024
AD_ICON_BASE_URL = "https://chehre.inourai.ir/static/ad-icons"


@admin_bp.post("/admin/ad-icon")
def admin_upload_ad_icon():
    """آیکون تبلیغ ۱ یا ۲ بنر اول را ذخیره می‌کند و URL را در همان
    کلید تنظیمات (slot1_ad*_icon_url) می‌نویسد؛ اپ بدون هیچ تغییری
    همان URL را می‌خواند. نام فایل ثابت است؛ آپلود دوباره فایل
    قبلیِ همان تبلیغ را جایگزین می‌کند (با پسوند دیگر هم فایل
    قدیمی پاک می‌شود تا یتیم نماند — فقط داخل ad-icons/)."""
    token = current_app.config.get("ADMIN_TOKEN") or ""
    if not token:
        return jsonify({"error": "admin not configured"}), 503
    tok = request.headers.get("X-Admin-Token", "")
    if not (tok and _admin_jwt_ok(tok)) and tok != token:
        return jsonify({"error": "unauthorized"}), 401
    ad = (request.form.get("ad") or "").strip()
    if ad not in ("1", "2"):
        return jsonify({"error": "ad must be 1 or 2"}), 400
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"error": "file required"}), 400
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in AD_ICON_EXTS or (f.mimetype or "") not in AD_ICON_MIMES:
        return jsonify({"error": "only png/jpg/webp images allowed"}), 400
    data = f.read()
    if len(data) > AD_ICON_MAX_BYTES:
        return jsonify({"error": "file too large (max 2MB)"}), 400
    filename = f"slot1-ad{ad}-icon.{ext}"
    dest_dir = os.path.join(current_app.static_folder, "ad-icons")
    os.makedirs(dest_dir, exist_ok=True)
    for old in os.listdir(dest_dir):
        if old.startswith(f"slot1-ad{ad}-icon.") and old != filename:
            try:
                os.remove(os.path.join(dest_dir, old))
            except OSError:
                pass
    with open(os.path.join(dest_dir, filename), "wb") as fh:
        fh.write(data)
    key = f"slot1_ad{ad}_icon_url"
    url = AD_ICON_BASE_URL + "/" + filename
    row = AppSetting.query.get(key)
    if row:
        row.value = url
    else:
        row = AppSetting(key=key, value=url)
        db.session.add(row)
    db.session.commit()
    return jsonify({"url": url})


@admin_bp.delete("/admin/ad-icon")
def admin_delete_ad_icon():
    """آیکون تبلیغ ۱ یا ۲ بنر اول را حذف می‌کند: فایل از ad-icons/
    (هر پسوندی) + کلید تنظیمات خالی می‌شود تا اپ آیکون را نشان
    ندهد. نبودن آیکون هم ۲۰۰ برمی‌گرداند (idempotent) — فقط داخل
    ad-icons/ دست می‌خورد، هرگز static/uploads."""
    token = current_app.config.get("ADMIN_TOKEN") or ""
    if not token:
        return jsonify({"error": "admin not configured"}), 503
    tok = request.headers.get("X-Admin-Token", "")
    if not (tok and _admin_jwt_ok(tok)) and tok != token:
        return jsonify({"error": "unauthorized"}), 401
    ad = (request.args.get("ad") or "").strip()
    if ad not in ("1", "2"):
        return jsonify({"error": "ad must be 1 or 2"}), 400
    deleted = False
    dest_dir = os.path.join(current_app.static_folder, "ad-icons")
    if os.path.isdir(dest_dir):
        for old in os.listdir(dest_dir):
            if old.startswith(f"slot1-ad{ad}-icon."):
                try:
                    os.remove(os.path.join(dest_dir, old))
                    deleted = True
                except OSError:
                    pass
    key = f"slot1_ad{ad}_icon_url"
    row = AppSetting.query.get(key)
    if row is not None and (row.value or "") != "":
        deleted = True
    if row:
        row.value = ""
    else:
        row = AppSetting(key=key, value="")
        db.session.add(row)
    db.session.commit()
    return jsonify({"deleted": deleted})


PROMO_IMAGE_MAX_BYTES = 5 * 1024 * 1024


@admin_bp.post("/admin/promo-image")
@require_admin
def admin_upload_promo_image():
    """آپلود عکس بنر/آیکون باکس و عکس پوش (نسخه‌ی ۲۴).

    فایل با نام یکتا در static/ad-icons ذخیره و URL عمومی برگردانده
    می‌شود؛ ادمین همان URL را در آیتم promo یا فیلد عکس اعلان
    می‌گذارد. این فایل کاربر نیست و static/uploads دست نمی‌خورد.
    """
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"error": "file required"}), 400
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in AD_ICON_EXTS or (f.mimetype or "") not in AD_ICON_MIMES:
        return jsonify({"error": "only png/jpg/webp images allowed"}), 400
    data = f.read()
    if len(data) > PROMO_IMAGE_MAX_BYTES:
        return jsonify({"error": "file too large (max 5MB)"}), 400
    filename = f"promo-{uuid.uuid4().hex}.{ext}"
    dest_dir = os.path.join(current_app.static_folder, "ad-icons")
    os.makedirs(dest_dir, exist_ok=True)
    with open(os.path.join(dest_dir, filename), "wb") as fh:
        fh.write(data)
    url = AD_ICON_BASE_URL + "/" + filename
    return jsonify({"url": url, "image_url": url, "icon_url": url})


# ---------------- admin: announcements + push notifications ----------------


@admin_bp.get("/admin/announcements")
@require_admin
def admin_list_announcements():
    rows = (
        AppAnnouncement.query.order_by(AppAnnouncement.id.desc()).all()
    )
    return jsonify([_announcement_admin(a) for a in rows])


@admin_bp.post("/admin/announcements")
@require_admin
def admin_create_announcement():
    body = request.json or {}
    title = (body.get("title") or "").strip()
    text = (body.get("body") or "").strip()
    if not title or not text:
        return jsonify({"error": "title and body required"}), 400
    target = body.get("target_user_id")
    if target in ("", None):
        target = None
    else:
        try:
            target = int(target)
        except (TypeError, ValueError):
            return jsonify({"error": "target_user_id invalid"}), 400
        if not AppUser.query.get(target):
            return jsonify({"error": "target user not found"}), 400
    a = AppAnnouncement(title=title, body=text, active=True, target_user_id=target)
    db.session.add(a)
    db.session.commit()
    return jsonify(_announcement_admin(a)), 201


@admin_bp.patch("/admin/announcements/<int:ann_id>")
@require_admin
def admin_update_announcement(ann_id):
    a = AppAnnouncement.query.get(ann_id)
    if not a:
        return jsonify({"error": "announcement not found"}), 404
    body = request.json or {}
    if "active" not in body:
        return jsonify({"error": "active required"}), 400
    a.active = bool(body["active"])
    db.session.commit()
    return jsonify(_announcement_admin(a))


@admin_bp.delete("/admin/announcements/<int:ann_id>")
@require_admin
def admin_delete_announcement(ann_id):
    a = AppAnnouncement.query.get(ann_id)
    if not a:
        return jsonify({"error": "announcement not found"}), 404
    db.session.delete(a)
    db.session.commit()
    return jsonify({"ok": True})


def _notification_send_admin(row):
    return {
        "job_id": row.job_id,
        "title": row.title,
        "body": row.body,
        "target_user_id": row.target_user_id,
        "image_url": getattr(row, "image_url", None),
        "total": row.total,
        "sent": row.sent,
        "failed": row.failed,
        "stale_removed": row.stale_removed,
        "status": row.status,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "finished_at": row.finished_at.isoformat()
        if row.finished_at
        else None,
    }


@admin_bp.post("/admin/notifications/send")
@require_admin
def admin_send_notification():
    # رفع ۲۰۲۶-۱۲-۰۲: ارسال همگانی دیگر در ریکوئست انجام نمی‌شود.
    # حلقه‌ی تک‌تک برای ۵٬۴۹۰ توکن ~۳۲ دقیقه طول می‌کشید و هر بار پشت
    # تایم‌اوت nginx/gunicorn می‌مرد. حالا روت فقط یک ردیف تاریخچه
    # می‌سازد و تسک Celery را در صف free می‌گذارد (ارسال‌های تکی موازی
    # FCM — ‎/batch مرده است)؛
    # پاسخ ۲۰۲ با job_id است و ادمین وضعیت را از GET پایین می‌بیند.
    # شکل درخواست (title/body) و محتوای پیام (data-only) عین قبل است.
    body = request.json or {}
    title = (body.get("title") or "").strip()
    text = (body.get("body") or "").strip()
    if not title or not text:
        return jsonify({"error": "title and body required"}), 400
    # نسخه‌ی ۲۴: عکس اختیاری پوش. در ردیف ارسال ذخیره می‌شود و
    # سرویس FCM هنگام ارسال (send_push_multicast با image_url)
    # آن را در data.image_url و notification.image می‌گذارد؛
    # بدون عکس رفتار فعلی است.
    raw_image = body.get("image_url")
    image_url = raw_image.strip() if isinstance(raw_image, str) else ""
    if raw_image is not None and not isinstance(raw_image, str):
        return jsonify({"error": "image_url must be a string"}), 400
    if image_url and (
        len(image_url) > 500
        or not image_url.startswith(("https://", "http://", "/static/"))
    ):
        return jsonify({"error": "image_url invalid"}), 400
    # مثل قبل: اگر FCM پیکربندی نشده، همان‌جا ۵۰۳ بده، نه بعد از صف.
    try:
        fcm_svc.ensure_configured()
    except fcm_svc.FcmNotConfigured:
        return jsonify({"error": "fcm_not_configured"}), 503
    # ارسال تک‌کاربره (رفع ۲۰۲۶-۱۲-۰۲): user_id یعنی فقط همان کاربر —
    # هرگز بازگشت به فهرست همه‌ی توکن‌ها نیست. کاربر ناشناس → ۴۰۴ و
    # هیچ ردیف/صفی ساخته نمی‌شود؛ کاربر بدون توکن → total 0 و تسک
    # با total 0 تمام می‌شود، نه خطا.
    raw_uid = body.get("user_id")
    target_user_id = None
    if raw_uid is not None and raw_uid != "":
        if isinstance(raw_uid, bool) or (
            isinstance(raw_uid, float) and not raw_uid.is_integer()
        ):
            return jsonify({"error": "user_id must be an integer"}), 400
        try:
            target_user_id = int(raw_uid)
        except (TypeError, ValueError):
            return jsonify({"error": "user_id must be an integer"}), 400
        if target_user_id <= 0:
            return jsonify({"error": "user_id must be an integer"}), 400
        if AppUser.query.get(target_user_id) is None:
            return jsonify({"error": "user not found"}), 404
    from .worker import (
        FREE_QUEUE,
        celery_app,
        deduped_push_tokens,
        newest_token_for_user,
    )

    job_id = uuid.uuid4().hex
    if target_user_id is not None:
        total = len(newest_token_for_user(target_user_id))
    else:
        total = len(deduped_push_tokens())
    row = AppNotificationSend(
        job_id=job_id,
        title=title,
        body=text,
        target_user_id=target_user_id,
        image_url=image_url or None,
        total=total,
        status="queued",
    )
    db.session.add(row)
    db.session.commit()
    task_args = [job_id, title, text]
    if target_user_id is not None:
        task_args.append(target_user_id)
    try:
        celery_app.send_task(
            "app.worker.send_push_broadcast",
            args=task_args,
            queue=FREE_QUEUE,
        )
    except Exception:
        row.status = "failed"
        row.error = "enqueue failed"
        row.finished_at = datetime.datetime.utcnow()
        db.session.commit()
        return jsonify({"error": "fcm send failed"}), 502
    return (
        jsonify(
            {
                "job_id": job_id,
                "status": "queued",
                "total": total,
                "image_url": image_url or None,
            }
        ),
        202,
    )


@admin_bp.get("/admin/notifications/<job_id>")
@require_admin
def admin_notification_status(job_id):
    row = AppNotificationSend.query.filter_by(job_id=job_id).first()
    if not row:
        return jsonify({"error": "notification not found"}), 404
    return jsonify(_notification_send_admin(row))


@admin_bp.get("/admin/notifications")
@require_admin
def admin_list_notifications():
    rows = (
        AppNotificationSend.query.order_by(AppNotificationSend.id.desc())
        .limit(20)
        .all()
    )
    return jsonify([_notification_send_admin(r) for r in rows])
