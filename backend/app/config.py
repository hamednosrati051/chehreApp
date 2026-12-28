import os


class Config:
    # همه از env خود اپ. هیچ‌چیز از .env نورا خوانده نمی‌شود.
    SECRET_KEY = os.environ.get("APP_SECRET_KEY", "dev-only-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "APP_DATABASE_URL",
        # placeholder؛ در محیط واقعی حتماً با env ست شود.
        "mysql+pymysql://user:pass@127.0.0.1:3306/new_app",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    CELERY_BROKER_URL = os.environ.get(
        "APP_CELERY_BROKER_URL", "redis://127.0.0.1:6379/1"
    )
    CELERY_RESULT_BACKEND = os.environ.get(
        "APP_CELERY_RESULT_BACKEND", "redis://127.0.0.1:6379/1"
    )

    # پیامک خود اپ (MeliPayamak) — مشخصات را حامد در تنظیمات خود اپ می‌دهد.
    SMS_API_URL = os.environ.get("APP_SMS_API_URL", "")
    SMS_USERNAME = os.environ.get("APP_SMS_USERNAME", "")
    SMS_PASSWORD = os.environ.get("APP_SMS_PASSWORD", "")
    SMS_SENDER = os.environ.get("APP_SMS_SENDER", "")
    SMS_BODY_ID = os.environ.get("APP_SMS_BODY_ID", "")

    # فضای ذخیره‌سازی خود اپ (S3-compatible، باکت جدا از نورا).
    S3_ENDPOINT = os.environ.get("APP_S3_ENDPOINT", "")
    S3_BUCKET = os.environ.get("APP_S3_BUCKET", "")
    S3_ACCESS_KEY = os.environ.get("APP_S3_ACCESS_KEY", "")
    S3_SECRET_KEY = os.environ.get("APP_S3_SECRET_KEY", "")
    S3_PUBLIC_BASE = os.environ.get("APP_S3_PUBLIC_BASE", "")
    # پایه‌ی عمومی برای حالت دیسک-لوکال (وقتی S3 ست نیست)؛
    # وقتی دامنه‌ی برند آمد، APP_PUBLIC_BASE همان دامنه می‌شود.
    PUBLIC_BASE = os.environ.get(
        "APP_PUBLIC_BASE", "http://171.22.25.152:5001"
    )

    # کلید RSA عمومی خود اپ از پنل بازار خود اپ (برای تایید خرید).
    # فقط placeholder؛ مقدار واقعی را حامد در تنظیمات خود اپ می‌دهد.
    # تا وقتی ست نشده، تایید خرید با خطای روشن fail می‌شود — هرگز
    # بدون تایید، سکه شارژ نمی‌شود.
    BAZAAR_RSA_PUBLIC_KEY = os.environ.get("APP_BAZAAR_RSA_PUBLIC_KEY", "")

    # کلید RSA عمومی خود اپ از پنل مایکت خود اپ (برای تایید خرید مایکت).
    # مثل بازار: تا وقتی ست نشده، تایید خرید مایکت fail می‌شود.
    MYKET_RSA_PUBLIC_KEY = os.environ.get("APP_MYKET_RSA_PUBLIC_KEY", "")

    # درگاه زیبال خود اپ (نسخه‌ی ۱۷؛ همان مرچنت نورا، ولی با کلیدهای
    # جدا در env خود اپ). تا وقتی APP_ZIBAL_MERCHANT ست نشده، ساخت
    # پرداخت زیبال با ۵۰۳ رد می‌شود — هرگز بدون مرچنت پرداختی ساخته
    # نمی‌شود. مقدار مرچنت فقط روی سرور در .env می‌نشیند؛ هرگز در
    # چت، گیت یا فضای کاری نمی‌آید.
    ZIBAL_MERCHANT = os.environ.get("APP_ZIBAL_MERCHANT", "")
    ZIBAL_API_BASE_URL = os.environ.get(
        "APP_ZIBAL_API_BASE_URL", "https://gateway.zibal.ir/v1"
    )
    ZIBAL_CALLBACK_URL = os.environ.get(
        "APP_ZIBAL_CALLBACK_URL",
        "https://chehre.inourai.ir/api/v1/coins/purchases/zibal/callback",
    )

    # برنامک ایتا: توکن برنامه برای اعتبارسنجی Init Data سمت سرور.
    # تا وقتی APP_EITAA_PROGRAM_TOKEN ست نشده، ورود ایتا با ۵۰۳ رد
    # می‌شود (fail-closed) — هرگز بدون توکن کاربری ساخته نمی‌شود.
    # مقدار توکن فقط روی سرور در .env می‌نشیند؛ هرگز در چت، گیت یا
    # فضای کاری نمی‌آید. سقف تازگی auth_date (ثانیه) هم از env است.
    EITAA_PROGRAM_TOKEN = os.environ.get("APP_EITAA_PROGRAM_TOKEN", "")
    try:
        EITAA_INITDATA_MAX_AGE_SECONDS = int(
            os.environ.get("APP_EITAA_INITDATA_MAX_AGE", "3600")
        )
    except ValueError:
        EITAA_INITDATA_MAX_AGE_SECONDS = 3600

    # توکن ربات بله برای انتشار گالری در کانال @iNourAi (ربات خود چهره‌ساز).
    # تا وقتی ست نشده، انتشار در کانال با خطای روشن رد می‌شود — هرگز
    # توکنی در کد ساخته/کپی نمی‌شود.
    BALE_BOT_TOKEN = os.environ.get("APP_BALE_BOT_TOKEN", "")
    BALE_CHANNEL = "@iNourAi"

    # فایل کلید service account فایربیس برای FCM (فقط نام env؛
    # مقدارش مسیر فایل روی سرور است، نه خود کلید. تا وقتی ست نشده
    # یا فایل خوانا نباشد، ارسال پوش با خطای fcm_not_configured
    # رد می‌شود — هرگز کلیدی در کد یا env ساخته/ذخیره نمی‌شود).
    FCM_SERVICE_ACCOUNT_FILE = os.environ.get("APP_FCM_SERVICE_ACCOUNT_FILE", "")

    # توکن ادمین خود اپ (هدر X-Admin-Token). تا وقتی ست نشده،
    # همه‌ی endpointهای ‎/admin بسته‌اند (fail-closed).
    ADMIN_TOKEN = os.environ.get("APP_ADMIN_TOKEN", "")

    # حالت تست (پیش از انتشار در بازار): شارژ تستی سکه بدون پرداخت،
    # فقط با توکن ادمین. با APP_TEST_GRANTS_ENABLED=false بسته می‌شود
    # (مثلاً بعد از انتشار). پرداخت واقعی همیشه فقط بازار است.
    TEST_GRANTS_ENABLED = os.environ.get("APP_TEST_GRANTS_ENABLED", "true").lower() in (
        "1", "true", "yes",
    )
