"""ارسال پوش‌نوتیفیکیشن با Firebase Cloud Messaging (FCM v1).

بدون google-auth: امضای RS256 JWT دستی با cryptography و تبادل آن
با access token از راه requests. کلید service account هرگز در کد
نیست و هرگز لاگ/برگردانده نمی‌شود؛ فقط مسیر فایل آن از
APP_FCM_SERVICE_ACCOUNT_FILE (نام env) خوانده می‌شود، آن هم در
لحظه‌ی ارسال، نه در import.

وقتی کلید پیکربندی نشده/خوانا/معتبر نیست، FcmNotConfigured بالا
می‌آید تا روت آن را به HTTP 503 با {"error": "fcm_not_configured"}
تبدیل کند. پیام‌های بدون عکس data-only هستند (بدون notification)
تا اپ خودش نمایششان را کنترل کند؛ پوش عکس‌دار (نسخه‌ی ۲۴) علاوه بر
data.image_url، ‏notification با title/body/image هم دارد. توکن‌های منقضی‌شده (UNREGISTERED یا
INVALID_ARGUMENT) حذف نمی‌شوند — فقط در stale_tokens برگردانده
می‌شوند تا فراخواننده آن‌ها را پاک کند.

ارسال همگانی (رفع ۲۰۲۶-۱۲-۰۲): حلقه‌ی تک‌تک در send_push_to_tokens
برای ۵٬۴۹۰ توکن ~۳۲ دقیقه طول می‌کشید و هر بار پشت تایم‌اوت nginx و
gunicorn می‌مرد. FCM v1 اندپوینت multicast ندارد و ‎/batch آن هم
مرده است (گوگل ۴۰۴ می‌دهد — آزمایش زنده‌ی ۲۰۲۶-۱۲-۰۲): پس
send_push_multicast توکن‌ها را با ارسال‌های تکی موازی می‌فرستد
(ThreadPoolExecutor روی یک requests.Session مشترک؛ ۵٬۴۹۰ توکن با
۲۰ رشته‌ی هم‌زمان ~۹۰ ثانیه). این تابع در تسک Celery صدا زده
می‌شود، نه در ریکوئست. در صورت ۴۰۱، access token یک بار تازه و همان
توکن دوباره فرستاده می‌شود. در صورت ۴۲۹ (محدودیت نرخ)، همان توکن با
تأخیر نمایی دوباره فرستاده می‌شود و هرگز بی‌صدا کنار گذاشته
نمی‌شود — در شمارش failed می‌آید. لاگ فقط شمارش است؛ مقدار هیچ
توکن یا کلیدی لاگ/برگردانده نمی‌شود.
"""

import base64
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import current_app

logger = logging.getLogger(__name__)

_FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
_TOKEN_URL = "https://oauth2.googleapis.com/token"

# رشته‌های موازی ارسال تکی FCM v1 (رفع ۲۰۲۶-۱۲-۰۲ — ‎/batch مرده است).
FCM_PARALLEL_WORKERS = 20
# تلاش دوباره‌ی همان توکن در ۴۲۹، با تأخیرهای زیر (ثانیه)؛ بعد از آن
# ناموفق شمرده می‌شود، نه حذف بی‌صدا.
FCM_429_MAX_ATTEMPTS = 3
FCM_429_BACKOFFS = (1, 2)

# حافظه‌ی موقت access token: (token, expires_at_epoch). انقضا ۵۵
# دقیقه‌ای است تا کمی پیش از انقضای واقعی (۶۰ دقیقه) تازه شود.
_cached_token = None
_cached_token_expires_at = 0


class FcmNotConfigured(Exception):
    """کلید service account فایربیس پیکربندی نشده یا خوانا/معتبر نیست."""


def _load_service_account():
    """خواندن فایل کلید در لحظه‌ی ارسال؛ مسیر از config می‌آید."""
    path = (current_app.config.get("FCM_SERVICE_ACCOUNT_FILE") or "").strip()
    if not path:
        raise FcmNotConfigured("FCM service account is not configured")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        raise FcmNotConfigured("FCM service account file is unreadable")
    if not isinstance(data, dict):
        raise FcmNotConfigured("FCM service account file is invalid")
    project_id = data.get("project_id")
    client_email = data.get("client_email")
    private_key = data.get("private_key")
    if not project_id or not client_email or not private_key:
        raise FcmNotConfigured("FCM service account file is incomplete")
    return project_id, client_email, private_key


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _signed_jwt(client_email, private_key):
    """ساخت JWT با RS256 برای تبادل با access token."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {
        "iss": client_email,
        "scope": _FCM_SCOPE,
        "aud": _TOKEN_URL,
        "exp": now + 3600,
        "iat": now,
    }
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    ).encode("ascii")
    try:
        key = serialization.load_pem_private_key(
            private_key.encode("utf-8"), password=None
        )
    except (ValueError, TypeError):
        raise FcmNotConfigured("FCM service account private key is invalid")
    signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return signing_input.decode("ascii") + "." + _b64url(signature)


def _get_access_token(client_email, private_key):
    """access token کش‌شده یا تازه (تبادل JWT با گوگل)."""
    global _cached_token, _cached_token_expires_at
    if _cached_token and time.time() < _cached_token_expires_at:
        return _cached_token
    jwt_assertion = _signed_jwt(client_email, private_key)
    resp = requests.post(
        _TOKEN_URL,
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": jwt_assertion,
        },
        timeout=15,
    )
    resp.raise_for_status()
    payload = resp.json()
    token = payload.get("access_token")
    if not token:
        raise RuntimeError("fcm token exchange returned no access token")
    expires_in = payload.get("expires_in") or 3600
    try:
        expires_in = int(expires_in)
    except (TypeError, ValueError):
        expires_in = 3600
    _cached_token = token
    # ۵ دقیقه زودتر از انقضا منقضی می‌شود (~۵۵ دقیقه برای ۳۶۰۰ ثانیه).
    _cached_token_expires_at = time.time() + max(expires_in - 300, 60)
    return token


def _invalidate_cached_token():
    global _cached_token, _cached_token_expires_at
    _cached_token = None
    _cached_token_expires_at = 0


def ensure_configured():
    """فقط بررسی پیکربندی کلید (برای ۵۰۳ هم‌زمان در روت، پیش از صف)."""
    _load_service_account()


def _message_payload(device_token, title, body, image_url=None):
    """بدنه‌ی پیام FCM v1؛ بدون عکس دقیقاً رفتار فعلی (data-only).

    با عکس (نسخه‌ی ۲۴): data.image_url برای اپ و notification.image
    برای نمایش سیستمی/پس‌زمینه هر دو فرستاده می‌شوند.
    """
    data = {"title": title, "body": body}
    message = {"token": device_token, "data": data}
    image_url = (image_url or "").strip() if isinstance(image_url, str) else ""
    if image_url:
        data["image_url"] = image_url
        message["notification"] = {
            "title": title,
            "body": body,
            "image": image_url,
        }
    return {"message": message}


def _image_url_from_send_record(title, body):
    """عکس پوش از ردیف ارسال (نسخه‌ی ۲۴).

    روت ادمین image_url را در AppNotificationSend ذخیره می‌کند و
    تسک Celery موجود فقط (job_id, title, body) را می‌شناسد؛ پس اگر
    فراخواننده image_url نداده باشد، تازه‌ترین ردیف queued/sending
    با همان عنوان/متن و عکس غیرخالی خوانده می‌شود. نبودن ردیف/جدول
    یا هر خطا یعنی بدون عکس (رفتار فعلی) — ارسال هرگز به‌خاطر عکس
    نمی‌خوابد.
    """
    try:
        from ..extensions import db
        from ..models import AppNotificationSend

        row = (
            AppNotificationSend.query.filter(
                AppNotificationSend.title == title,
                AppNotificationSend.body == body,
                AppNotificationSend.status.in_(("queued", "sending")),
                AppNotificationSend.image_url.isnot(None),
                AppNotificationSend.image_url != "",
            )
            .order_by(AppNotificationSend.id.desc())
            .first()
        )
        return row.image_url if row else None
    except Exception:  # noqa: BLE001 — عکس اختیاری است؛ ارسال ادامه دارد
        try:
            from ..extensions import db

            db.session.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


def _send_one_via(session, project_id, access_token, device_token, title, body, image_url=None):
    """ارسال یک پیام data-only از راه session مشترک؛
    (ok, error_status, http_status) برمی‌گرداند. خطای شبکه (False,
    None, 0) است، نه استثنا — تا یک توکن، بقیه را نکشد."""
    url = (
        f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    )
    try:
        resp = session.post(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            json=_message_payload(device_token, title, body, image_url),
            timeout=15,
        )
    except requests.RequestException:
        return False, None, 0
    if resp.status_code == 200:
        return True, None, resp.status_code
    status = None
    try:
        status = (resp.json().get("error") or {}).get("status")
    except ValueError:
        status = None
    return False, status, resp.status_code


def _send_token_parallel(
    session, project_id, token_holder, refresh_lock, creds,
    device_token, title, body, image_url=None,
):
    """ارسال یک توکن در رشته‌ی موازی؛ (ok, error_status) برمی‌گرداند.

    ۴۰۱: access token یک بار تازه و همان توکن دوباره فرستاده می‌شود
    (قفل جلوی تازه‌کردن هم‌زمان چند رشته را می‌گیرد؛ فقط وقتی تازه
    می‌شود که توکنِ در دست همان توکن کهنه باشد — وگرنه همان توکن
    تازه‌شده را می‌گیرد). ۴۲۹: با تأخیر نمایی تا FCM_429_MAX_ATTEMPTS
    تلاش می‌شود؛ بعد از آن ناموفق است، نه حذف بی‌صدا. هیچ استثنایی
    از اینجا بیرون نمی‌آید تا یک توکن، کل ارسال را نکشد.
    """
    client_email, private_key = creds
    try:
        used_token = token_holder["token"]
        ok, status, http_status = _send_one_via(
            session, project_id, used_token, device_token, title, body,
            image_url,
        )
        if ok:
            return True, None
        if http_status == 401:
            with refresh_lock:
                if token_holder["token"] == used_token:
                    try:
                        _invalidate_cached_token()
                        token_holder["token"] = _get_access_token(
                            client_email, private_key
                        )
                    except Exception:  # noqa: BLE001 — تازه‌کردن نشد؛ همان توکن ناموفق می‌ماند
                        logger.warning("fcm token refresh failed")
                        return False, status
            ok, status, _ = _send_one_via(
                session, project_id, token_holder["token"],
                device_token, title, body, image_url,
            )
            return ok, status
        if http_status == 429:
            for delay in FCM_429_BACKOFFS:
                time.sleep(delay)
                ok, status, http_status = _send_one_via(
                    session, project_id, token_holder["token"],
                    device_token, title, body, image_url,
                )
                if ok or http_status != 429:
                    return ok, status
            return False, status
        return False, status
    except Exception:  # noqa: BLE001 — خطای غیرمنتظره‌ی یک توکن، بقیه را نمی‌کشد
        logger.warning("fcm parallel send error for one token")
        return False, None


def send_push_multicast(tokens, title, body, image_url=None):
    """ارسال پوش به فهرست توکن‌ها با ارسال‌های تکی موازی FCM v1.

    خروجی مثل send_push_to_tokens است: {"sent", "failed", "total",
    "stale_tokens"}. خطای یک توکن، بقیه را نمی‌کشد. در صورت ۴۰۱،
    access token یک بار تازه و همان توکن دوباره فرستاده می‌شود؛ در
    صورت ۴۲۹ همان توکن با تأخیر دوباره فرستاده می‌شود. مقدار هیچ
    توکن یا کلیدی لاگ/برگردانده نمی‌شود (فقط شمارش).
    """
    tokens = list(tokens or [])
    if not tokens:
        return {"sent": 0, "failed": 0, "total": 0, "stale_tokens": []}
    if not image_url:
        image_url = _image_url_from_send_record(title, body)
    project_id, client_email, private_key = _load_service_account()
    token_holder = {"token": _get_access_token(client_email, private_key)}
    refresh_lock = threading.Lock()
    with requests.Session() as session:
        with ThreadPoolExecutor(max_workers=FCM_PARALLEL_WORKERS) as pool:
            results = list(
                pool.map(
                    lambda tok: _send_token_parallel(
                        session,
                        project_id,
                        token_holder,
                        refresh_lock,
                        (client_email, private_key),
                        tok,
                        title,
                        body,
                        image_url,
                    ),
                    tokens,
                )
            )
    sent = failed = 0
    stale_tokens = []
    for device_token, (ok, status) in zip(tokens, results):
        if ok:
            sent += 1
        else:
            failed += 1
            if status in ("UNREGISTERED", "INVALID_ARGUMENT"):
                stale_tokens.append(device_token)
    logger.info(
        "fcm multicast done: total=%d sent=%d failed=%d stale=%d",
        len(tokens),
        sent,
        failed,
        len(stale_tokens),
    )
    return {
        "sent": sent,
        "failed": failed,
        "total": len(tokens),
        "stale_tokens": stale_tokens,
    }


def _send_one(project_id, access_token, device_token, title, body, image_url=None):
    """ارسال یک پیام data-only؛ (ok, error_status, http_status) برمی‌گرداند."""
    url = (
        f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    )
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json=_message_payload(device_token, title, body, image_url),
        timeout=15,
    )
    if resp.status_code == 200:
        return True, None, resp.status_code
    status = None
    try:
        status = (resp.json().get("error") or {}).get("status")
    except ValueError:
        status = None
    return False, status, resp.status_code


def send_push_to_tokens(tokens, title, body, image_url=None):
    """ارسال پوش به فهرست توکن‌ها.

    برمی‌گرداند: {"sent": n, "failed": m, "total": t,
    "stale_tokens": [...]} که stale_tokens توکن‌هایی‌اند که FCM
    آن‌ها را UNREGISTERED یا INVALID_ARGUMENT دانسته و روت باید
    آن‌ها را از app_device_tokens پاک کند. خود این تابع چیزی حذف
    نمی‌کند. در صورت 401، access token یک بار تازه و همان پیام
    دوباره فرستاده می‌شود. مقدار هیچ توکن یا کلیدی لاگ/برگردانده
    نمی‌شود (فقط شمارش).
    """
    tokens = list(tokens or [])
    if not image_url:
        image_url = _image_url_from_send_record(title, body)
    project_id, client_email, private_key = _load_service_account()
    access_token = _get_access_token(client_email, private_key)
    sent = failed = 0
    stale_tokens = []
    for device_token in tokens:
        ok, status, http_status = _send_one(
            project_id, access_token, device_token, title, body, image_url
        )
        if not ok and http_status == 401:
            # access token منقضی/نامعتبر: یک بار تازه می‌کنیم و همان
            # پیام را دوباره می‌فرستیم؛ شکست دوم، شکست نهایی است.
            _invalidate_cached_token()
            access_token = _get_access_token(client_email, private_key)
            ok, status, _ = _send_one(
                project_id, access_token, device_token, title, body,
                image_url,
            )
        if ok:
            sent += 1
        else:
            failed += 1
            if status in ("UNREGISTERED", "INVALID_ARGUMENT"):
                stale_tokens.append(device_token)
    return {
        "sent": sent,
        "failed": failed,
        "total": len(tokens),
        "stale_tokens": stale_tokens,
    }
