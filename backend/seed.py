"""Seed دیتابیس جدای اپ: مدل تصویر خود اپ + تنظیمات پیش‌فرض.

فقط ردیف‌های خود اپ را می‌سازد؛ هیچ تماسی با نورا ندارد.
کلید AvalAI اینجا نیست — حامد آن را در فرم مدل ادمین خود اپ وارد
می‌کند (PATCH /api/v1/admin/models/<id> با هدر X-Admin-Token).

اجرا (با env خود اپ):
    cd backend && APP_DATABASE_URL=... python seed.py
"""

from app import create_app
from app.extensions import db
from app.models import AppCoinPack, AppModel, AppPromptBlocklist, AppSetting

import os


def load_blocklist_phrases():
    """عبارت‌های سید فیلتر پرامپت از فایل کنار seed.py؛ خط‌های # و
    خالی نادیده گرفته می‌شوند."""
    path = os.path.join(os.path.dirname(__file__), "seed_prompt_blocklist.txt")
    phrases = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            phrases.append(line)
    return phrases


def seed_prompt_blocklist(session):
    """درج idempotent عبارت‌های غیرمجاز؛ عبارتِ موجود رد می‌شود.
    تعداد ردیف‌های تازه‌ساخته‌شده را برمی‌گرداند."""
    added = 0
    for phrase in load_blocklist_phrases():
        if session.query(AppPromptBlocklist).filter_by(phrase=phrase).first():
            continue
        session.add(AppPromptBlocklist(phrase=phrase, is_active=True))
        added += 1
    return added

SUNBURST = {
    "kind": "image",
    "name": "gpt-image-2.5-sunburst",
    "provider": "avalai",
    "base_url": "https://api.avalai.ir/v1",
    "capability": "edit_image",
    "config_json": {
        # placeholder؛ مقدار واقعی فقط از فرم ادمین خود اپ می‌آید.
        "api_key": "",
        "quality": "medium",
    },
}


def main():
    app = create_app()
    with app.app_context():
        db.create_all()
        model = AppModel.query.filter_by(name=SUNBURST["name"]).first()
        if model is None:
            model = AppModel(is_active=True, **SUNBURST)
            db.session.add(model)
            print(f"created model row: {model.name} (id pending)")
        else:
            print(f"model row already exists: {model.name} (id={model.id})")
        setting = AppSetting.query.get("image_coin_price")
        if setting is None:
            db.session.add(AppSetting(key="image_coin_price", value="5"))
            print("created setting: image_coin_price=5")
        else:
            print(f"setting already exists: image_coin_price={setting.value}")
        # فیلتر پرامپت سفارشی (بخش «عکس سفارشی»): کلید خاموش‌کن سراسری،
        # پیش‌فرض روشن؛ نبودن ردیف هم یعنی روشن.
        setting = AppSetting.query.get("prompt_filter_enabled")
        if setting is None:
            db.session.add(AppSetting(key="prompt_filter_enabled", value="1"))
            print("created setting: prompt_filter_enabled=1")
        else:
            print(
                f"setting already exists: prompt_filter_enabled={setting.value}"
            )
        # کلمات غیرمجاز پرامپت (idempotent؛ اجرای دوباره چیزی اضافه نمی‌کند).
        added = seed_prompt_blocklist(db.session)
        db.session.commit()
        total = AppPromptBlocklist.query.count()
        print(f"blocklist seed: added {added} phrases, total {total}")
        # پک تست تحویل (دستور حامد 2026-10-26): فقط برای تست پرداخت با
        # همان درگاه اپ نورا — بازار (Bazaar IAB)، نه زیبال. ۵ سکه = دقیقاً
        # یک تصویر با تعرفه‌ی ۵ سکه؛ قیمت کوچک برای تست. bazaar_sku فقط
        # جای‌نگهدارنده است؛ حامد SKU واقعی را در پنل بازار خودش می‌سازد و
        # همین مقدار را اینجا (ادمین خود اپ) جایگزین می‌کند. قیمت پنل بازار
        # باید با price_toman اینجا یکی باشد (تومان × ۱۰ = ریال در پنل).
        pack = AppCoinPack.query.filter_by(bazaar_sku="test_pack").first()
        if pack is None:
            pack = AppCoinPack(
                name="تست",
                coins=5,
                price_toman=1000,
                bazaar_sku="test_pack",
                badge=None,
                sort_order=0,
                is_active=True,
            )
            db.session.add(pack)
            print("created test pack: تست / 5 coins / 1000 Toman / sku=test_pack")
        else:
            print(f"test pack already exists: {pack.name} (sku={pack.bazaar_sku})")
        db.session.commit()
        print("seed done.")


if __name__ == "__main__":
    main()
