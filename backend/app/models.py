"""مدل‌های SQLAlchemy — آینه‌ی db/schema.sql. فقط جدول‌های app_*."""

from .extensions import db


class AppUser(db.Model):
    __tablename__ = "app_users"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    # نسخه‌ی ۱۳ (ورود با بازار): کاربر بازار موبایل ندارد؛ موبایل از
    # اینجا nullable شد. bazaar_account_id شناسه‌ی پایدار کاربر در بازار است.
    mobile = db.Column(db.String(20), unique=True, nullable=True)
    bazaar_account_id = db.Column(db.String(128), unique=True, nullable=True)
    # برنامک ایتا: شناسه‌ی پایدار کاربر ایتا (افزایشی، nullable، یکتا).
    eitaa_user_id = db.Column(db.String(64), unique=True, nullable=True)
    name = db.Column(db.String(100))
    free_image_credits = db.Column(db.Integer, default=1, nullable=False)
    free_voice_credits = db.Column(db.Integer, default=1, nullable=False)
    status = db.Column(
        db.Enum("active", "blocked", name="user_status"),
        default="active",
        nullable=False,
    )
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    last_login_at = db.Column(db.DateTime)
    # نسخه‌ی ۱۶: استوری که اپ از آن نصب شده (bazaar/myket)؛ اپ‌های قدیمی
    # نمی‌فرستند و NULL می‌ماند (نامشخص).
    store = db.Column(db.String(16))
    # نسخه‌ی ۲۴ (افزایشی، nullable): پاکت هدیه‌ی خوش‌آمد فقط برای
    # کاربر جدید نسخه‌ی ۲۴/وب که هنگام ثبت‌نام پاکت فعال بوده
    # eligible می‌شود؛ claimed_at لحظه‌ی گرفتن سکه‌هاست (NULL یعنی
    # هنوز نگرفته). کاربران قدیمی eligible نمی‌شوند.
    welcome_packet_eligible = db.Column(db.Boolean, default=False, nullable=True)
    welcome_packet_claimed_at = db.Column(db.DateTime, nullable=True)
    # نسخه‌ی ۲۴: توکن تازه‌سازی (refresh) — فقط هش SHA256 و انقضایش
    # ذخیره می‌شود، خود توکن هرگز در DB نیست. هر ورود/تازه‌سازی
    # هش را چرخشی عوض می‌کند و توکن قبلی بی‌اعتبار می‌شود.
    refresh_token_hash = db.Column(db.String(128), nullable=True)
    refresh_token_expires_at = db.Column(db.DateTime, nullable=True)
    # نسخه و منبع آخرین ورود (افزایشی، nullable): موقع ورود از
    # app_version_code و store/platform پر می‌شود؛ اپ قدیمی که
    # نمی‌فرستد NULL می‌ماند (نامشخص) و خراب نمی‌شود.
    last_app_version_code = db.Column(db.Integer, nullable=True)
    last_platform = db.Column(db.String(16), nullable=True)


class AppVerifyAttempt(db.Model):
    """هر تلاش وریفای خرید (موفق یا ناموفق) — نسخه‌ی ۱۶.

    تا پیش از این، وریفای ردشده هیچ ردی نمی‌گذاشت؛ حالا هر تلاش
    در verify_purchase_route یک ردیف می‌گیرد تا خرید پرداخت‌شده‌ی
    وریفای‌نشده قابل پیگیری باشد.
    """

    __tablename__ = "app_verify_attempts"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, nullable=False)
    pack_id = db.Column(db.BigInteger)
    purchase_token = db.Column(db.String(500))
    # کدام سرویس رسیدگی کرد: "bazaar" یا "myket"؛ پیش از تعیین استور None.
    store = db.Column(db.String(16))
    success = db.Column(db.Boolean, nullable=False)
    error = db.Column(db.String(500))
    pending_id = db.Column(db.BigInteger)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppImageReport(db.Model):
    """گزارش کاربر روی یک تصویر تولیدشده (UGC، قانون مایکت) — نسخه‌ی ۱۶."""

    __tablename__ = "app_image_reports"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    generation_id = db.Column(db.BigInteger, nullable=False)
    user_id = db.Column(db.BigInteger, nullable=False)
    reason = db.Column(db.String(500))
    status = db.Column(db.String(16), default="pending", nullable=False)
    admin_reply = db.Column(db.Text, nullable=True)
    replied_at = db.Column(db.DateTime, nullable=True)
    reply_read_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "generation_id", name="uq_report_user_generation"
        ),
    )


class AppOtpCode(db.Model):
    __tablename__ = "app_otp_codes"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    mobile = db.Column(db.String(20), nullable=False, index=True)
    code_hash = db.Column(db.String(255), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppModel(db.Model):
    __tablename__ = "app_models"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    kind = db.Column(db.Enum("image", "voice", name="model_kind"), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    # مثل نورا: slug یکتاست (خودکار از نام ساخته می‌شود اگر خالی باشد).
    # ستون name نقش display_name نورا را دارد؛ provider نقش provider_key.
    slug = db.Column(db.String(100), unique=True)
    provider = db.Column(db.String(50), nullable=False)
    provider_type = db.Column(db.String(32), default="openai_compat", nullable=False)
    provider_model_name = db.Column(db.String(128))
    base_url = db.Column(db.String(255))
    config_json = db.Column(db.JSON)
    capability = db.Column(db.String(50), nullable=False)
    pricing_type = db.Column(db.String(32), default="image_count", nullable=False)
    tokenizer_encoding = db.Column(db.String(64))
    description = db.Column(db.Text)
    default_max_output_tokens = db.Column(db.Integer)
    max_prompt_chars = db.Column(db.Integer)
    max_history_messages = db.Column(db.Integer)
    max_history_tokens = db.Column(db.Integer)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppPricing(db.Model):
    __tablename__ = "app_pricing"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    model_id = db.Column(
        db.BigInteger, db.ForeignKey("app_models.id"), nullable=False
    )
    billing_unit = db.Column(db.String(50), nullable=False)
    unit_size = db.Column(db.Integer, default=1, nullable=False)
    unit_price_usd = db.Column(db.Numeric(10, 6), nullable=False)
    version = db.Column(db.Integer, default=1, nullable=False)
    # مثل نورا: تعرفه‌ی وابسته به بعد/کیفیت + سقف شارژ + حالت گردکردن.
    dimension_key = db.Column(db.String(64))
    quality_key = db.Column(db.String(64))
    minimum_charge_irr = db.Column(db.BigInteger)
    maximum_charge_irr = db.Column(db.BigInteger)
    rounding_mode = db.Column(db.String(16), default="up", nullable=False)
    valid_from = db.Column(db.DateTime)
    valid_until = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_by_admin_id = db.Column(db.BigInteger)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppCategory(db.Model):
    __tablename__ = "app_categories"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    # v23: آیکون دسته (افزایشی، nullable)؛ خالی یعنی اپ آیکون داخلی
    # خودش را بر اساس slug نشان می‌دهد.
    icon_url = db.Column(db.String(500))


class AppWorld(db.Model):
    __tablename__ = "app_worlds"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    category_id = db.Column(db.BigInteger, db.ForeignKey("app_categories.id"))
    sample_image_url = db.Column(db.String(500))
    hidden_prompt = db.Column(db.Text, nullable=False)
    model_id = db.Column(db.BigInteger, db.ForeignKey("app_models.id"), nullable=False)
    # تعرفه استاندارد: ۵ سکه به‌ازای هر تصویر (تصمیم ۲۰۲۶-۱۰-۲۶).
    coin_price = db.Column(db.Integer, default=5, nullable=False)
    is_featured = db.Column(db.Boolean, default=False, nullable=False)
    is_instagram_trend = db.Column(db.Boolean, default=False, nullable=False)
    is_iranian_trend = db.Column(db.Boolean, default=False, nullable=False)
    is_sport_trend = db.Column(db.Boolean, default=False, nullable=False)
    is_seasonal_trend = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppSinger(db.Model):
    __tablename__ = "app_singers"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), nullable=False)
    photo_url = db.Column(db.String(500))
    sample_audio_url = db.Column(db.String(500))
    voice_model_id = db.Column(db.BigInteger, db.ForeignKey("app_models.id"))
    coin_price = db.Column(db.Integer, default=0, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppCoinBalance(db.Model):
    __tablename__ = "app_coin_balances"
    user_id = db.Column(
        db.BigInteger, db.ForeignKey("app_users.id"), primary_key=True
    )
    balance = db.Column(db.Integer, default=0, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        onupdate=db.func.now(),
        nullable=False,
    )


class AppCoinLedger(db.Model):
    __tablename__ = "app_coin_ledger"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey("app_users.id"), nullable=False)
    delta = db.Column(db.Integer, nullable=False)
    reason = db.Column(
        db.Enum(
            "purchase", "spend", "gift", "refund", "admin", "test",
            name="ledger_reason",
        ),
        nullable=False,
    )
    ref_type = db.Column(db.String(50))
    ref_id = db.Column(db.BigInteger)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppSetting(db.Model):
    __tablename__ = "app_settings"
    key = db.Column(db.String(100), primary_key=True)
    value = db.Column(db.String(500), nullable=False)


class AppTicket(db.Model):
    """تیکت پشتیبانی کاربر ↔ ادمین (نسخه‌ی ۱۸؛ مینیمال، الگوی تیکت نورا).

    status فقط "open" یا "closed" است؛ پیام‌ها در AppTicketMessage
    با sender ‏"user" یا "admin" جدا می‌شوند (برخلاف نورا که is_admin
    دارد — قرارداد WORKLIST نسخه‌ی ۱۸ همین است).
    """

    __tablename__ = "app_tickets"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey("app_users.id"), nullable=False)
    subject = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(16), default="open", nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        onupdate=db.func.now(),
        nullable=False,
    )


class AppTicketMessage(db.Model):
    __tablename__ = "app_ticket_messages"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    ticket_id = db.Column(
        db.BigInteger, db.ForeignKey("app_tickets.id"), nullable=False
    )
    sender = db.Column(db.String(16), nullable=False)  # "user" | "admin"
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppCoinPack(db.Model):
    __tablename__ = "app_coin_packs"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    # قیمت per-pack است (هر پک قیمت خودش را دارد؛ پک بزرگ‌تر ممکن است
    # به‌ازای هر سکه ارزان‌تر باشد — تخفیف حجمی، مثل پک‌های مرجع).
    name = db.Column(db.String(100), nullable=False, default="")
    coins = db.Column(db.Integer, nullable=False)
    price_toman = db.Column(db.Integer, nullable=False)
    bazaar_sku = db.Column(db.String(100), unique=True, nullable=False)
    badge = db.Column(db.String(50))
    pack_type = db.Column(db.String(50))
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    # v11 هدیه‌ی خرید: سکه‌ی هدیه‌ی این پک (۰ = بدون هدیه) + دامنه‌ی آن
    # ('every' = هر خرید، 'first' = فقط اولین خرید این پک برای کاربر).
    gift_coins = db.Column(db.Integer, default=0, nullable=False)
    gift_scope = db.Column(db.String(10), default="every", nullable=False)
    # v17 پرداخت زیبال: هر پک دو دکمه دارد (بازار + زیبال) که هر کدام
    # جداگانه از ادمین روشن/خاموش می‌شوند؛ پیش‌فرض زیبال خاموش است.
    bazaar_enabled = db.Column(db.Boolean, default=True, nullable=False)
    zibal_enabled = db.Column(db.Boolean, default=False, nullable=False)
    # v17 فالبک یک‌باره: اگر روشن باشد، بعد از خطای واقعی یک درگاه،
    # دکمه‌ی درگاه دیگر یک بار (در همان باز شدن شیت خرید) نشان داده
    # می‌شود — حتی اگر پرچم آن درگاه خاموش باشد؛ پیش‌فرض خاموش است.
    show_fallback_button = db.Column(db.Boolean, default=False, nullable=False)
    # v19 مایکت (فلِیور جدا): پرچم‌های پرداخت مایکت، جدا از پرچم‌های
    # بازار؛ نسخه‌ی بازار این ستون‌ها را نمی‌خواند و رفتارش عوض نمی‌شود.
    myket_enabled = db.Column(db.Boolean, default=True, nullable=False)
    myket_zibal_enabled = db.Column(db.Boolean, default=False, nullable=False)
    show_fallback_button_myket = db.Column(db.Boolean, default=False, nullable=False)
    # v18 قیمت اصلی (نمایشی، فقط برای خط‌خوردن در اپ): مبلغی که
    # پرداخت می‌شود همان price_toman است؛ این ستون هرگز در هیچ مسیر
    # شارژ/وریفای خوانده نمی‌شود. NULL یعنی بدون تخفیف نمایشی.
    original_price_toman = db.Column(db.Integer, nullable=True)


class AppPurchase(db.Model):
    __tablename__ = "app_purchases"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey("app_users.id"), nullable=False)
    pack_id = db.Column(db.BigInteger, db.ForeignKey("app_coin_packs.id"), nullable=False)
    bazaar_purchase_token = db.Column(db.String(500), unique=True)
    # v17 درگاه این خرید: بازار/مایکت/زیبال (پیش‌فرض بازار) + شناسه‌ی
    # پیگیری زیبال (trackId؛ یکتا، مثل توکن بازار برای idempotency).
    gateway = db.Column(db.String(20), default="bazaar", nullable=False)
    zibal_track_id = db.Column(db.String(50), unique=True)
    # منبع خرید: 'web' یعنی نسخه‌ی وب (صفحه‌ی نتیجه دکمه‌ی برگشت به
    # سایت می‌گیرد)؛ NULL یعنی اپ و جریان‌های موجود دست‌نخورده‌اند.
    source = db.Column(db.String(16), nullable=True)
    amount_irr = db.Column(db.BigInteger, nullable=False)
    status = db.Column(
        db.Enum("pending", "verified", "consumed", "failed", name="purchase_status"),
        default="pending",
        nullable=False,
    )
    verified_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    deleted_at = db.Column(db.DateTime)
    # v19: پی‌لود توسعه‌دهنده‌ی خرید بازار/مایکت (developerPayload از
    # داده‌ی امضاشده‌ی خرید) — شناسه‌ی کاربر ما که اپ موقع خرید فرستاده
    # ("user:1968" یا "1968")؛ وقتی ردیف pending گم شده، خریدار از
    # همین‌جا پیداشدنی است. نسخه‌های قدیمی اپ چیزی نمی‌فرستند → NULL.
    developer_payload = db.Column(db.String(255))
    # حذف منطقی (۲۰۲۶-۱۱-۲۲): به‌جای DELETE واقعی، انقضا و حذف گروهی
    # ادمین این ستون را پر می‌کنند تا ردیف بعداً از ادمین پیداشدنی
    # بماند. NULL یعنی حذف نشده؛ همه‌ی لیست‌ها فقط NULL را می‌بینند و
    # فقط مسیر وریفای (توکن/pending_id) ردیف حذف‌شده را هم پیدا و
    # برمی‌گرداند تا سکه دوبار شارژ نشود.


class AppGeneration(db.Model):
    __tablename__ = "app_generations"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey("app_users.id"), nullable=False)
    kind = db.Column(db.Enum("image", "voice", name="generation_kind"), nullable=False)
    world_id = db.Column(db.BigInteger, db.ForeignKey("app_worlds.id"))
    singer_id = db.Column(db.BigInteger, db.ForeignKey("app_singers.id"))
    model_id = db.Column(db.BigInteger, db.ForeignKey("app_models.id"), nullable=False)
    input_url = db.Column(db.String(500))
    # نسخه‌ی ۲۵ (افزایشی، nullable): همه‌ی عکس‌های ورودی «عکس سفارشی»
    # (تا ۴ عکس) به‌صورت فهرست JSON؛ input_url همچنان عکس اول است تا
    # ادمین/حذف ورودی/اپ قدیمی دست نخورد. تک‌عکس و دنیاها NULL می‌مانند.
    input_urls_json = db.Column(db.JSON, nullable=True)
    # پرامپت خام کاربر برای «عکس سفارشی» (world_id خالی)؛ تولیدهای دنیا None.
    user_prompt = db.Column(db.Text, nullable=True)
    output_url = db.Column(db.String(500))
    status = db.Column(
        db.Enum("queued", "processing", "done", "failed", name="generation_status"),
        default="queued",
        nullable=False,
    )
    coin_cost = db.Column(db.Integer, default=0, nullable=False)
    charged = db.Column(db.Boolean, default=False, nullable=False)
    # هزینه‌ی واقعی AvalAI برای دید حاشیه‌ی سود در ادمین؛
    # فقط وقتی provider مقدار usage برگرداند پر می‌شود، هرگز ساخته نمی‌شود.
    cost_usd = db.Column(db.Numeric(10, 6), nullable=True)
    usage_json = db.Column(db.JSON, nullable=True)
    error_message = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    # لحظه‌ی برداشتن نسل توسط ورکر (شروع واقعی اجرا)؛ سقف ۲۵۰ ثانیه‌ای
    # سویپر از اینجا سنجیده می‌شود، نه از created_at — وگرنه انتظار در
    # صف بودجه را می‌خورد و نسل سالم مرده می‌شود (۲۰۲۶-۱۱-۳۰).
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime)


class AppGallery(db.Model):
    __tablename__ = "app_gallery"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey("app_users.id"), nullable=False)
    generation_id = db.Column(
        db.BigInteger, db.ForeignKey("app_generations.id"), nullable=False
    )
    image_url = db.Column(db.String(500), nullable=False)
    status = db.Column(
        db.Enum("pending", "approved", "rejected", name="gallery_status"),
        default="pending",
        nullable=False,
    )
    published_in_app = db.Column(db.Boolean, default=False, nullable=False)
    # انتشار در کانال بله @iNourAi (دکمه‌ی ادمین در «تاریخچه گالری»)؛
    # هر ردیف حداکثر یک بار منتشر می‌شود.
    bale_published_at = db.Column(db.DateTime)
    bale_message_id = db.Column(db.String(64))
    # مثل نورا: چه کسی، کی، و با چه دلیلی رد شد (دلیل فقط در ادمین است).
    reviewed_by_admin_id = db.Column(db.BigInteger)
    reviewed_at = db.Column(db.DateTime)
    rejection_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppFavorite(db.Model):
    """دنیاهای نشان‌شده با قلب (علاقه‌مندی کاربر).

    مثل رقیب: قلب بالای هر دنیا؛ تب «تصاویر من» یک سگمنت قلب دارد که
    فقط دنیاهای نشان‌شده را نشان می‌دهد.
    """

    __tablename__ = "app_favorites"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.BigInteger, db.ForeignKey("app_users.id"), nullable=False
    )
    world_id = db.Column(
        db.BigInteger, db.ForeignKey("app_worlds.id"), nullable=False
    )
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    __table_args__ = (
        db.UniqueConstraint("user_id", "world_id", name="uq_favorite_user_world"),
    )


class AppImageLike(db.Model):
    """تصاویر لایک‌شده‌ی کاربر (قلب روی خروجی‌ها).

    بدون قید خارجی (مثل تصمیم این راند): فقط شناسه‌ها نگه داشته
    می‌شوند تا حذف کاربر/تولید، ردیف لایک را قفل نکند.
    """

    __tablename__ = "app_image_likes"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, nullable=False, index=True)
    generation_id = db.Column(db.BigInteger, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "generation_id", name="uq_like_user_generation"
        ),
    )


class AppTrend(db.Model):
    """ترند مستقل (لیست دنیاها)؛ ۴ ردیف seeded با key، بقیه key=NULL."""

    __tablename__ = "app_trends"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), nullable=False)
    key = db.Column(db.String(100), unique=True)
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    display_type = db.Column(db.String(16), default="card", nullable=False)
    # حلقه‌ی دور دایره‌های ترند دایره‌ای (نسخه‌ی ۱۰؛ پیش‌فرض روشن).
    # فقط ترندهای round را تحت تأثیر قرار می‌دهد؛ cardها بی‌اثرند.
    show_ring = db.Column(db.Boolean, default=True, nullable=False)
    # غیرفعال موقت ترند (۲۰۲۶-۱۲-۱۷): از اپ پنهان می‌شود، عضویت‌ها می‌مانند.
    is_active = db.Column(db.Boolean, default=True, nullable=False, server_default=db.true())
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppTrendWorld(db.Model):
    """عضویت دنیا در ترند."""

    __tablename__ = "app_trend_worlds"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    trend_id = db.Column(db.BigInteger, nullable=False, index=True)
    world_id = db.Column(db.BigInteger, nullable=False)
    # ترتیب نمایش دنیا «داخل» ترند (نسخه‌ی ۱۰؛ ادمین با کشیدن چیپ‌ها
    # عوضش می‌کند). بک‌فیل = id ردیف، پس ترتیب امروز حفظ می‌شود.
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    __table_args__ = (
        db.UniqueConstraint("trend_id", "world_id", name="uq_trend_world"),
    )


class AppFreshOverride(db.Model):
    """دخالت ادمین در فهرست خودکار «تازه‌های هفته» (نسخه‌ی ۱۰).

    یک ردیف برای هر دنیا: action = 'pin' (همیشه در تازه‌ها) یا
    'hide' (هرگز در تازه‌ها). نبودن ردیف یعنی خودکار. جدول جدا از
    دنیاها نگه داشته شده تا curation با داده‌ی دنیا قاطی نشود؛
    اپ‌های قدیمی پرچم‌های تازه‌ی /worlds را نمی‌شناسند و تازه‌ها را
    مثل قبل (۷ روز اخیر، حداکثر ۹) حساب می‌کنند.
    """

    __tablename__ = "app_fresh_overrides"
    world_id = db.Column(db.BigInteger, primary_key=True)
    action = db.Column(db.String(10), nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppDeviceToken(db.Model):
    """توکن FCM دستگاه کاربر (برای پوش‌نوتیفیکیشن)."""

    __tablename__ = "app_device_tokens"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, nullable=False, index=True)
    token = db.Column(db.String(255), unique=True, nullable=False)
    platform = db.Column(db.String(16), default="android", nullable=False)
    # نسخه‌ی ۲۵ (افزایشی، nullable): نسخه و استور اپ در هر ثبت توکن
    # (هر بار باز شدن اپ) تازه می‌شود تا ادمین کنار «آخرین فعالیت»
    # نسخه و بازار/مایکت را نشان دهد. اپ قدیمی نمی‌فرستد و NULL
    # می‌ماند. ردیف وب (platform='web') توکن پوش ندارد و از ارسال
    # پوش کنار گذاشته می‌شود.
    app_version_code = db.Column(db.Integer, nullable=True)
    store = db.Column(db.String(16), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        onupdate=db.func.now(),
        nullable=False,
    )


class AppNotificationSend(db.Model):
    """سابقه‌ی یک ارسال پوش همگانی (رفع ۲۰۲۶-۱۲-۰۲).

    هر POST روی /admin/notifications/send یک ردیف می‌سازد و ارسال در
    تسک Celery انجام می‌شود؛ ادمین با job_id وضعیت را می‌بیند.
    status: queued → sending → done / failed. شمارش‌ها فقط عددند.
    """

    __tablename__ = "app_notification_sends"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    job_id = db.Column(db.String(64), unique=True, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False)
    # ارسال تک‌کاربره (رفع ۲۰۲۶-۱۲-۰۲): NULL یعنی همگانی، وگرنه شناسه‌ی
    # کاربر هدف — تسک فقط تازه‌ترین توکن همان کاربر را می‌فرستد.
    target_user_id = db.Column(db.BigInteger, nullable=True)
    # نسخه‌ی ۲۴ (افزایشی، nullable): عکس اختیاری پوش؛ NULL یعنی
    # پوش بدون عکس (رفتار فعلی). سرویس FCM هنگام ارسال همین را
    # از ردیف ارسال می‌خواند.
    image_url = db.Column(db.String(500), nullable=True)
    total = db.Column(db.Integer, default=0, nullable=False)
    sent = db.Column(db.Integer, default=0, nullable=False)
    failed = db.Column(db.Integer, default=0, nullable=False)
    stale_removed = db.Column(db.Integer, default=0, nullable=False)
    status = db.Column(db.String(20), default="queued", nullable=False)
    error = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    finished_at = db.Column(db.DateTime, nullable=True)


class AppAnnouncement(db.Model):
    """اطلاعیه‌ی درون‌برنامه‌ای (نمایش در اپ، بدون نیاز به پوش)."""

    __tablename__ = "app_announcements"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False)
    active = db.Column(db.Boolean, default=True, nullable=False)
    target_user_id = db.Column(db.BigInteger, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppAdminUser(db.Model):
    """کاربر ادمین خود اپ (ورود یوزر/پسورد به ادمین وب).

    توکن env همچنان راه ورود اصلی می‌ماند (ساخت اولین ادمین با همان
    توکن انجام می‌شود)؛ این جدول برای استفاده‌ی روزمره است.
    """

    __tablename__ = "app_admin_users"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)


class AppPromptBlocklist(db.Model):
    """کلمات/عبارت‌های غیرمجاز در پرامپت سفارشی کاربر (بخش «عکس سفارشی»).

    ادمین از پنل مدیریت می‌کند؛ تطبیق در
    app.services.prompt_filter انجام می‌شود (مثل طراحی نورا، ولی
    جدول و تنظیمات خودِ این اپ — هیچ اشتراکی با نورا نیست).
    """

    __tablename__ = "app_prompt_blocklist"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    phrase = db.Column(db.String(255), unique=True, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
