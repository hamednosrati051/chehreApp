"""ChehreSaz v19 item 7: مدل پولی دوم (fallback) برای نسل‌های پولی.

اجرا (از ریشه‌ی ریپو):
    /tmp/chehre-test-venv/bin/python backend/tests/test_v19_paid_fallback.py

سبک مثل tests/test_v19_myket_step1.py: اسکریپت مستقل، بدون pytest،
با SQLite در حافظه (TestConfig) و assertهای شمارش‌شده.
هیچ سرویس خارجی صدا زده نمی‌شود و هیچ فایلی روی دیسک واقعی نوشته
نمی‌شود: دانلود ورودی، فراخوانی مدل و آپلود خروجی همه mock هستند —
به‌خصوص هرگز به پوشه‌ی static/uploads واقعی دست نمی‌زنیم.

پوشش:
- (a) انتخاب مدل پولی دوم: فقط نسل پولی + تنظیم درست → مدل؛
  نسل هدیه، تنظیم خالی، مدلِ برابرِ مدل فعلی، مدل غیرفعال،
  قابلیتِ غیر edit_image، نسل غیر image → None.
- (b) تلاش مجدد پولی موفق: مدل اصلی خطا → مدل دوم موفق؛ نسل done،
  model_id عوض می‌شود، کاربر دقیقاً یک‌بار شارژ می‌شود.
- (c) تنظیم خالی → یک خطا و تمام: نسل failed + رزرو برمی‌گردد.
- (d) هر دو مدل خطا → failed + رزرو برمی‌گردد.
- (e) نسل هدیه هنوز از fallback هدیه استفاده می‌کند، نه پولی؛
  نسل پولی هم از fallback هدیه استفاده نمی‌کند.
- (f) اعتبارسنجی تنظیم در PATCH ادمین: مقدار درست → ۲۰۰؛
  برابر مدل اصلی → ۴۰۰؛ مدل غیرفعال → ۴۰۰؛ مقدار خالی → حذف
  تنظیم؛ غیرعدد → ۴۰۰.
"""

import base64
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCoinBalance,
    AppCoinLedger,
    AppGeneration,
    AppModel,
    AppSetting,
    AppUser,
    AppWorld,
)
from app.services import coins as coins_svc  # noqa: E402

import app.worker as worker_mod  # noqa: E402
from app.worker import _secondary_paid_model  # noqa: E402

PASSED = 0
FAILED = 0

PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


def check(name, cond, extra=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  ok: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name} {extra}")


_NEXT_ID = [0]


def next_id():
    _NEXT_ID[0] += 1
    return _NEXT_ID[0]


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    TESTING = True
    ADMIN_TOKEN = "test-admin-token"


def _admin(client, path, method="GET", body=None):
    return client.open(
        "/api/v1" + path,
        method=method,
        json=body,
        headers={"X-Admin-Token": "test-admin-token"},
    )


def _set_setting(key, value):
    row = AppSetting.query.get(key)
    if row:
        row.value = value
    else:
        db.session.add(AppSetting(key=key, value=value))
    db.session.commit()


def _del_setting(key):
    row = AppSetting.query.get(key)
    if row:
        db.session.delete(row)
        db.session.commit()


def _make_model(name, capability="edit_image", is_active=True):
    m = AppModel(
        id=next_id(),
        kind="image",
        name=name,
        slug=f"m-{next_id()}",
        provider="test",
        provider_model_name=name,
        capability=capability,
        is_active=is_active,
    )
    db.session.add(m)
    db.session.commit()
    return m


def _make_user(mobile, free_image_credits=0, free_voice_credits=0,
               balance=0):
    u = AppUser(
        id=next_id(),
        mobile=mobile,
        free_image_credits=free_image_credits,
        free_voice_credits=free_voice_credits,
    )
    db.session.add(u)
    db.session.commit()
    db.session.add(AppCoinBalance(user_id=u.id, balance=balance))
    db.session.commit()
    return u


def _balance(user):
    db.session.expire_all()
    row = AppCoinBalance.query.get(user.id)
    return row.balance if row else 0


def _make_gen(user, world, model, coin_cost, kind="image"):
    gen = AppGeneration(
        id=next_id(),
        user_id=user.id,
        kind=kind,
        world_id=world.id if world else None,
        model_id=model.id,
        input_url="https://fake.local/input.jpg",
        coin_cost=coin_cost,
        charged=False,
    )
    db.session.add(gen)
    db.session.commit()
    res = coins_svc.reserve_for_generation(user, kind, coin_cost, gen.id)
    assert res in ("gift", "coins"), f"reserve failed: {res}"
    gen.charged = True
    db.session.add(gen)
    db.session.commit()
    return gen


def _fresh_gen(gen_id):
    db.session.expire_all()
    return AppGeneration.query.get(gen_id)


def _spend_rows(gen):
    return (
        AppCoinLedger.query.filter_by(
            user_id=gen.user_id,
            ref_type="generation",
            ref_id=gen.id,
            reason="spend",
        ).all()
    )


def _refund_rows(gen):
    return (
        AppCoinLedger.query.filter_by(
            user_id=gen.user_id,
            ref_type="generation",
            ref_id=gen.id,
            reason="refund",
        ).all()
    )


def _run_worker(test_app, gen_id, script):
    """اجرای هم‌زمان process_image_job با mockها (بدون Celery/Redis و
    بدون تماس بیرونی): create_appِ ورکر → اپ تست؛ دانلود ورودی →
    فایل موقت؛ edit_image → سناریوی script؛ آپلود خروجی → URL ساختگی.
    script لیستی از RuntimeError (خطا) یا True (موفق با PNG) است."""
    import app as app_pkg
    from app.services import image as image_mod
    from app.services import storage as storage_mod

    calls = []
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
    tmp.write(b"fake-input")
    tmp.close()

    def _fake_edit(model, path, prompt, timeout=None):
        calls.append(model.id)
        action = script.pop(0)
        if isinstance(action, Exception):
            raise action
        return {"b64_json": PNG_B64}

    orig_create = app_pkg.create_app
    orig_dl = worker_mod._download_to_temp
    orig_edit = image_mod.edit_image
    orig_up = storage_mod.upload_bytes
    app_pkg.create_app = lambda: test_app
    worker_mod._download_to_temp = lambda url: tmp.name
    image_mod.edit_image = _fake_edit
    storage_mod.upload_bytes = lambda data, name: "https://fake.local/result.png"
    try:
        worker_mod.process_image_job(gen_id)
    finally:
        app_pkg.create_app = orig_create
        worker_mod._download_to_temp = orig_dl
        image_mod.edit_image = orig_edit
        storage_mod.upload_bytes = orig_up
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
    return calls


def main():
    app = create_app(TestConfig)
    with app.app_context():
        from sqlalchemy import BigInteger, Integer

        for _table in db.metadata.tables.values():
            for _col in _table.columns:
                if _col.primary_key and isinstance(_col.type, BigInteger):
                    _col.type = Integer()
        db.create_all()
        client = app.test_client()

        m_main = _make_model("main-paid")
        m_second = _make_model("second-paid")
        m_gift2 = _make_model("second-gift")
        m_inactive = _make_model("inactive", is_active=False)
        m_generate = _make_model("generate-only", capability="generate_image")
        world = AppWorld(
            id=next_id(),
            name="w",
            slug="w",
            hidden_prompt="test prompt",
            model_id=m_main.id,
            coin_price=10,
        )
        db.session.add(world)
        db.session.commit()

        # --- (a) انتخاب مدل پولی دوم ---
        paid_user = _make_user("09120000001", balance=100)
        gen_paid = _make_gen(paid_user, world, m_main, 10)
        _set_setting("main_image_model_id_2", str(m_second.id))
        check("select: paid gen + valid setting -> second model",
              _secondary_paid_model(_fresh_gen(gen_paid.id)) is not None
              and _secondary_paid_model(_fresh_gen(gen_paid.id)).id
              == m_second.id)
        _del_setting("main_image_model_id_2")
        check("select: empty setting -> None",
              _secondary_paid_model(_fresh_gen(gen_paid.id)) is None)
        _set_setting("main_image_model_id_2", str(m_main.id))
        check("select: setting == current model -> None",
              _secondary_paid_model(_fresh_gen(gen_paid.id)) is None)
        _set_setting("main_image_model_id_2", str(m_inactive.id))
        check("select: inactive model -> None",
              _secondary_paid_model(_fresh_gen(gen_paid.id)) is None)
        _set_setting("main_image_model_id_2", str(m_generate.id))
        check("select: non edit_image capability -> None",
              _secondary_paid_model(_fresh_gen(gen_paid.id)) is None)
        _set_setting("main_image_model_id_2", "not-a-number")
        check("select: non-numeric setting -> None",
              _secondary_paid_model(_fresh_gen(gen_paid.id)) is None)
        _set_setting("main_image_model_id_2", str(m_second.id))
        gift_user = _make_user("09120000002", free_image_credits=1)
        gen_gift = _make_gen(gift_user, world, m_main, 10)
        check("select: gift gen (no spend row) -> None",
              _secondary_paid_model(_fresh_gen(gen_gift.id)) is None)
        voice_user = _make_user("09120000003", balance=100)
        gen_voice = _make_gen(voice_user, None, m_main, 10, kind="voice")
        check("select: non-image gen -> None",
              _secondary_paid_model(_fresh_gen(gen_voice.id)) is None)

        # --- (b) تلاش مجدد پولی موفق: یک بار شارژ ---
        user_b = _make_user("09120000011", balance=100)
        gen_b = _make_gen(user_b, world, m_main, 10)
        calls = _run_worker(
            app, gen_b.id, [RuntimeError("provider down"), True]
        )
        fresh_b = _fresh_gen(gen_b.id)
        check("retry success: status done",
              fresh_b.status == "done", f"got {fresh_b.status}")
        check("retry success: model switched to second",
              fresh_b.model_id == m_second.id, f"got {fresh_b.model_id}")
        check("retry success: provider called twice, main then second",
              calls == [m_main.id, m_second.id], f"got {calls}")
        check("retry success: charged exactly once (balance 90)",
              _balance(user_b) == 90, f"balance={_balance(user_b)}")
        check("retry success: exactly one spend row",
              len(_spend_rows(fresh_b)) == 1)
        check("retry success: no refund row",
              len(_refund_rows(fresh_b)) == 0)
        check("retry success: output stored",
              bool(fresh_b.output_url))

        # --- (c) تنظیم خالی → یک خطا و تمام + refund ---
        _del_setting("main_image_model_id_2")
        user_c = _make_user("09120000012", balance=100)
        gen_c = _make_gen(user_c, world, m_main, 10)
        calls = _run_worker(app, gen_c.id, [RuntimeError("provider down")])
        fresh_c = _fresh_gen(gen_c.id)
        check("empty setting: status failed",
              fresh_c.status == "failed", f"got {fresh_c.status}")
        check("empty setting: provider called once",
              calls == [m_main.id], f"got {calls}")
        check("empty setting: reservation refunded (balance 100)",
              _balance(user_c) == 100, f"balance={_balance(user_c)}")
        check("empty setting: one refund row",
              len(_refund_rows(fresh_c)) == 1)
        check("empty setting: error kept",
              "provider down" in (fresh_c.error_message or ""))

        # --- (d) هر دو مدل خطا → failed + refund ---
        _set_setting("main_image_model_id_2", str(m_second.id))
        user_d = _make_user("09120000013", balance=100)
        gen_d = _make_gen(user_d, world, m_main, 10)
        calls = _run_worker(
            app, gen_d.id,
            [RuntimeError("first down"), RuntimeError("second down")],
        )
        fresh_d = _fresh_gen(gen_d.id)
        check("both fail: status failed",
              fresh_d.status == "failed", f"got {fresh_d.status}")
        check("both fail: provider called twice",
              calls == [m_main.id, m_second.id], f"got {calls}")
        check("both fail: model switched before second attempt",
              fresh_d.model_id == m_second.id)
        check("both fail: reservation refunded (balance 100)",
              _balance(user_d) == 100, f"balance={_balance(user_d)}")
        check("both fail: one refund row",
              len(_refund_rows(fresh_d)) == 1)

        # --- (e) هدیه از fallback هدیه استفاده می‌کند، نه پولی ---
        _set_setting("gift_image_model_id_2", str(m_gift2.id))
        _set_setting("main_image_model_id_2", str(m_second.id))
        gift_user_e = _make_user("09120000014", free_image_credits=1)
        gen_e = _make_gen(gift_user_e, world, m_main, 10)
        calls = _run_worker(
            app, gen_e.id, [RuntimeError("gift first down"), True]
        )
        fresh_e = _fresh_gen(gen_e.id)
        check("gift: done via gift fallback, not paid fallback",
              fresh_e.status == "done"
              and fresh_e.model_id == m_gift2.id
              and calls == [m_main.id, m_gift2.id],
              f"got status={fresh_e.status} model={fresh_e.model_id} calls={calls}")
        check("gift: free credit consumed, no coins spent",
              _balance(gift_user_e) == 0
              and len(_spend_rows(fresh_e)) == 0)
        # نسل پولی با فقط fallback هدیه → بدون تلاش مجدد
        _del_setting("main_image_model_id_2")
        user_e2 = _make_user("09120000015", balance=100)
        gen_e2 = _make_gen(user_e2, world, m_main, 10)
        calls = _run_worker(app, gen_e2.id, [RuntimeError("paid down")])
        fresh_e2 = _fresh_gen(gen_e2.id)
        check("paid with only gift fallback: single failure + refund",
              fresh_e2.status == "failed"
              and calls == [m_main.id]
              and _balance(user_e2) == 100,
              f"got status={fresh_e2.status} calls={calls} balance={_balance(user_e2)}")
        _del_setting("gift_image_model_id_2")

        # --- (f) اعتبارسنجی تنظیم در PATCH ادمین ---
        _admin(client, "/admin/settings", "PATCH",
               {"key": "main_image_model_id", "value": str(m_main.id)})
        r = _admin(client, "/admin/settings", "PATCH",
                   {"key": "main_image_model_id_2",
                    "value": str(m_second.id)})
        check("PATCH: valid second model -> 200",
              r.status_code == 200, f"got {r.status_code} {r.data!r}")
        r = _admin(client, "/admin/settings", "PATCH",
                   {"key": "main_image_model_id_2",
                    "value": str(m_main.id)})
        check("PATCH: same as main model -> 400",
              r.status_code == 400, f"got {r.status_code} {r.data!r}")
        r = _admin(client, "/admin/settings", "PATCH",
                   {"key": "main_image_model_id_2",
                    "value": str(m_inactive.id)})
        check("PATCH: inactive model -> 400",
              r.status_code == 400, f"got {r.status_code} {r.data!r}")
        r = _admin(client, "/admin/settings", "PATCH",
                   {"key": "main_image_model_id_2", "value": "abc"})
        check("PATCH: non-numeric -> 400",
              r.status_code == 400, f"got {r.status_code} {r.data!r}")
        r = _admin(client, "/admin/settings", "PATCH",
                   {"key": "main_image_model_id_2", "value": ""})
        check("PATCH: empty deletes the setting",
              r.status_code == 200
              and (r.get_json() or {}).get("value") == "",
              f"got {r.status_code} {r.data!r}")
        check("PATCH: setting row gone after empty",
              AppSetting.query.get("main_image_model_id_2") is None)
        r = _admin(client, "/admin/settings", "PATCH",
                   {"key": "main_image_model_id_2",
                    "value": str(m_generate.id)})
        check("PATCH: non edit_image capability -> 400",
              r.status_code == 400, f"got {r.status_code} {r.data!r}")

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
