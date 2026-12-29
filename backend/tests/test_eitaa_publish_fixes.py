"""اصلاح‌های انتشار برنامک ایتا: فیلتر محتوای ایتا + کد تخفیف ۱۰۰٪.

اجرا: /tmp/chehre-test-venv/bin/python backend/tests/test_eitaa_publish_fixes.py
SQLite در حافظه؛ هیچ سرویس خارجی و هیچ فایل کاربری دست نمی‌خورد.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCategory,
    AppCoinPack,
    AppPurchase,
    AppSetting,
    AppTrend,
    AppTrendWorld,
    AppUser,
    AppWorld,
)
from app.routes import _token_for  # noqa: E402

PASSED = FAILED = 0


def check(name, cond, extra=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  ok: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name} {extra}")


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    TESTING = True
    ADMIN_TOKEN = "test-admin"
    EITAA_PROGRAM_TOKEN = ""


app = create_app(TestConfig)
client = app.test_client()
EITAA = {"X-Chehre-Client": "eitaa"}

with app.app_context():
    from sqlalchemy import BigInteger, Integer
    for _table in db.metadata.tables.values():
        for _col in _table.columns:
            if _col.primary_key and isinstance(_col.type, BigInteger):
                _col.type = Integer()
    db.create_all()
    cat_ok = AppCategory(id=1, name="تولد", slug="birthday", is_active=True)
    cat_anime = AppCategory(id=2, name="انیمه", slug="anime", is_active=True)
    db.session.add_all([cat_ok, cat_anime])
    db.session.flush()
    w_ok = AppWorld(id=1, name="تولد در باغ", slug="w-ok", category_id=cat_ok.id,
                    coin_price=10, hidden_prompt="x", model_id=1, is_active=True, is_featured=False)
    w_xmas = AppWorld(id=2, name="کریسمس کافه‌ای", slug="w-x", category_id=cat_ok.id,
                      coin_price=10, hidden_prompt="x", model_id=1, is_active=True, is_featured=False)
    w_anime = AppWorld(id=3, name="کنار ناروتو", slug="w-a",
                       category_id=cat_anime.id, coin_price=10, hidden_prompt="x", model_id=1,
                       is_active=True, is_featured=False)
    w_bts = AppWorld(id=4, name="عکس یادگاری با BTS", slug="w-b",
                     category_id=cat_ok.id, coin_price=10, hidden_prompt="x", model_id=1, is_active=True,
                     is_featured=False)
    db.session.add_all([w_ok, w_xmas, w_anime, w_bts])
    db.session.flush()
    t_ok = AppTrend(id=1, name="پرطرفدار", sort_order=1, is_active=True)
    t_anime = AppTrend(id=2, name="ترند انیمه", sort_order=2, is_active=True)
    t_occ = AppTrend(id=3, name="مناسبت‌ها", sort_order=3, is_active=True)
    db.session.add_all([t_ok, t_anime, t_occ])
    db.session.flush()
    for t, w in [(t_ok, w_ok), (t_ok, w_xmas), (t_anime, w_anime),
                 (t_occ, w_xmas)]:
        db.session.add(AppTrendWorld(id=t.id*10+w.id, trend_id=t.id, world_id=w.id))
    pack = AppCoinPack(id=1, name="شروع", coins=20, gift_coins=15,
                       price_toman=59900, bazaar_sku="pack_start",
                       is_active=True)
    eitaa_user = AppUser(id=1, eitaa_user_id="777", store="eitaa",
                         free_image_credits=0, free_voice_credits=0)
    web_user = AppUser(id=2, mobile="09120000000", free_image_credits=0,
                       free_voice_credits=0)
    db.session.add_all([pack, eitaa_user, web_user])
    db.session.commit()
    ids = dict(ok=w_ok.id, xmas=w_xmas.id, anime=w_anime.id, bts=w_bts.id,
               pack=pack.id)
    eitaa_tok = _token_for(eitaa_user)
    web_tok = _token_for(web_user)

    # --- فیلتر محتوا: وب/اپ عین قبل، ایتا پنهان ---
    all_worlds = client.get("/api/v1/worlds").get_json()
    check("web worlds unchanged (all 4)", len(all_worlds) == 4)
    e_worlds = client.get("/api/v1/worlds", headers=EITAA).get_json()
    check("eitaa worlds only safe", [w["id"] for w in e_worlds] == [ids["ok"]],
          f"got {[w['id'] for w in e_worlds]}")
    cats = client.get("/api/v1/categories", headers=EITAA).get_json()
    check("eitaa categories hide anime",
          all(c["name"] != "انیمه" for c in cats))
    check("web categories keep anime",
          any(c["name"] == "انیمه"
              for c in client.get("/api/v1/categories").get_json()))
    trends = client.get("/api/v1/trends", headers=EITAA).get_json()
    check("eitaa trends hide anime/occasions",
          [t["name"] for t in trends] == ["پرطرفدار"])
    check("eitaa trend strips hidden worlds",
          trends and trends[0]["world_ids"] == [ids["ok"]])
    check("web trends unchanged",
          len(client.get("/api/v1/trends").get_json()) == 3)

    # --- کد تخفیف ---
    def discount(tok, code):
        return client.post(
            "/api/v1/coins/purchases/eitaa-discount",
            json={"pack_id": ids["pack"], "code": code},
            headers={"Authorization": "Bearer " + tok},
        )

    check("discount disabled by default -> 403",
          discount(eitaa_tok, "X").status_code == 403)
    for k, v in [("eitaa_discount_enabled", "1"),
                 ("eitaa_discount_code", "EITAA100"),
                 ("eitaa_discount_max_uses", "2")]:
        db.session.add(AppSetting(key=k, value=v))
    db.session.commit()
    check("web user cannot use discount -> 403",
          discount(web_tok, "EITAA100").status_code == 403)
    check("wrong code -> 422", discount(eitaa_tok, "NOPE").status_code == 422)
    r = discount(eitaa_tok, "eitaa100")
    check("correct code grants pack+gift coins",
          r.status_code == 200 and r.get_json()["balance"] == 35,
          f"got {r.status_code} {r.get_json()}")
    p = AppPurchase.query.filter_by(gateway="eitaa_discount").first()
    check("zero purchase recorded source=eitaa consumed",
          p is not None and p.amount_irr == 0 and p.source == "eitaa"
          and p.status == "consumed")
    check("second use ok", discount(eitaa_tok, "EITAA100").status_code == 200)
    check("global cap reached -> 409",
          discount(eitaa_tok, "EITAA100").status_code == 409)
    settings = client.get("/api/v1/app/settings").get_json()
    check("public settings expose enabled flag only, never code",
          settings.get("eitaa_discount_enabled") == "1"
          and "eitaa_discount_code" not in settings)

print(f"\n{PASSED} passed, {FAILED} failed")
sys.exit(1 if FAILED else 0)
