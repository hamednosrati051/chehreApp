"""ChehreSaz: زنجیره‌ی مدل‌های هدیه (اسلات ۱ تا ۵) برای نسل‌های هدیه.

اجرا (از ریشه‌ی ریپو):
    /tmp/chehre-test-venv/bin/python backend/tests/test_gift_fallback_chain.py

سبک مثل tests/test_v19_paid_fallback.py: اسکریپت مستقل، بدون pytest،
با SQLite در حافظه (TestConfig) و assertهای شمارش‌شده.
هیچ سرویس خارجی صدا زده نمی‌شود و هیچ فایلی روی دیسک واقعی نوشته
نمی‌شود: دانلود ورودی، فراخوانی مدل و آپلود خروجی همه mock هستند —
به‌خصوص هرگز به پوشه‌ی static/uploads واقعی دست نمی‌زنیم.

پوشش:
- (a) انتخاب زنجیره: نسل هدیه + اسلات‌های ۱ تا ۵ → به ترتیب؛
  نسل پولی → []؛ اسلات‌های ۳/۴/۵ خالی → مثل قبل (۱→۲)؛ مقدار
  تکراری → هر مدل یک‌بار؛ اسلات غیرفعال/غیر edit_image/غیرعدد
  → رد می‌شود؛ نسل غیر image → [].
- (b) زنجیره‌ی کامل موفق: ۴ تای اول خطا، پنجمی موفق → done،
  model_id برابر اسلات ۵، ترتیب فراخوانی ۱→۲→۳→۴→۵، بدون refund.
- (c) هر ۵ خطا → failed + رزرو برمی‌گردد، هر ۵ امتحان شده‌اند.
- (d) اسلات‌های ۳/۴/۵ خالی → رفتار دقیقاً مثل قبل (۱→۲).
- (e) نسل پولی هنوز فقط از fallback پولی استفاده می‌کند؛ زنجیره‌ی
  هدیه برای آن اجرا نمی‌شود.
- (f) اعتبارسنجی تنظیم در PATCH ادمین برای _3/_4/_5: مقدار درست
  → ۲۰۰؛ مدل غیرفعال → ۴۰۰؛ قابلیت غیر edit_image → ۴۰۰؛
  مقدار خالی → حذف تنظیم؛ غیرعدد → ۴۰۰.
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
from app.worker import _gift_models_chain, _secondary_paid_model  # noqa: E402

PASSED = 0
FAILED = 0

PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

GIFT_KEYS = [
    "gift_image_model_id",
    "gift_image_model_id_2",
    "gift_image_model_id_3",
    "gift_image_model_id_4",
    "gift_image_model_id_5",
]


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


def _free_credits(user):
    db.session.expire_all()
    return AppUser.query.get(user.id).free_image_credits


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

    def _fake_edit(model, path, prompt, timeout=None, **kwargs):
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


def _chain_ids(gen):
    return [m.id for m in _gift_models_chain(_fresh_gen(gen.id))]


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

        g1 = _make_model("gift-1")
        g2 = _make_model("gift-2")
        g3 = _make_model("gift-3")
        g4 = _make_model("gift-4")
        g5 = _make_model("gift-5")
        m_paid2 = _make_model("second-paid")
        m_inactive = _make_model("inactive", is_active=False)
        m_generate = _make_model("generate-only", capability="generate_image")
        world = AppWorld(
            id=next_id(),
            name="w",
            slug="w",
            hidden_prompt="test prompt",
            model_id=g1.id,
            coin_price=10,
        )
        db.session.add(world)
        db.session.commit()

        # --- (a) انتخاب زنجیره ---
        gift_user = _make_user("09120000001", free_image_credits=1)
        gen_a = _make_gen(gift_user, world, g1, 10)
        for key, model in zip(GIFT_KEYS, [g1, g2, g3, g4, g5]):
            _set_setting(key, str(model.id))
        check("chain: gift gen + 5 slots -> in order",
              _chain_ids(gen_a) == [g1.id, g2.id, g3.id, g4.id, g5.id],
              f"got {_chain_ids(gen_a)}")
        paid_user = _make_user("09120000002", balance=100)
        gen_paid = _make_gen(paid_user, world, g1, 10)
        check("chain: paid gen -> []",
              _chain_ids(gen_paid) == [])
        voice_user = _make_user("09120000003", balance=100)
        gen_voice = _make_gen(voice_user, None, g1, 10, kind="voice")
        check("chain: non-image gen -> []",
              _chain_ids(gen_voice) == [])
        _del_setting("gift_image_model_id_3")
        _del_setting("gift_image_model_id_4")
        _del_setting("gift_image_model_id_5")
        check("chain: slots 3/4/5 empty -> [1, 2] like before",
              _chain_ids(gen_a) == [g1.id, g2.id],
              f"got {_chain_ids(gen_a)}")
        _set_setting("gift_image_model_id_3", str(g2.id))
        check("chain: duplicate slot value -> each model once",
              _chain_ids(gen_a) == [g1.id, g2.id],
              f"got {_chain_ids(gen_a)}")
        _set_setting("gift_image_model_id_3", str(m_inactive.id))
        _set_setting("gift_image_model_id_4", str(m_generate.id))
        _set_setting("gift_image_model_id_5", "not-a-number")
        check("chain: inactive/non-edit/non-numeric slots skipped",
              _chain_ids(gen_a) == [g1.id, g2.id],
              f"got {_chain_ids(gen_a)}")
        for key in GIFT_KEYS[2:]:
            _del_setting(key)
        _set_setting("gift_image_model_id_3", str(g3.id))
        _set_setting("gift_image_model_id_4", str(g4.id))
        _set_setting("gift_image_model_id_5", str(g5.id))

        # --- (b) زنجیره‌ی کامل موفق: ۴ خطا، پنجمی موفق ---
        user_b = _make_user("09120000011", free_image_credits=1)
        gen_b = _make_gen(user_b, world, g1, 10)
        calls = _run_worker(
            app, gen_b.id,
            [RuntimeError("g1 down"), RuntimeError("g2 down"),
             RuntimeError("g3 down"), RuntimeError("g4 down"), True],
        )
        fresh_b = _fresh_gen(gen_b.id)
        check("chain success: status done",
              fresh_b.status == "done", f"got {fresh_b.status}")
        check("chain success: model switched to slot 5",
              fresh_b.model_id == g5.id, f"got {fresh_b.model_id}")
        check("chain success: calls in order 1->2->3->4->5",
              calls == [g1.id, g2.id, g3.id, g4.id, g5.id],
              f"got {calls}")
        check("chain success: no refund row",
              len(_refund_rows(fresh_b)) == 0)
        check("chain success: no coins spent",
              _balance(user_b) == 0
              and len(_spend_rows(fresh_b)) == 0)
        check("chain success: output stored",
              bool(fresh_b.output_url))

        # --- (c) هر ۵ خطا → failed + refund ---
        user_c = _make_user("09120000012", free_image_credits=1)
        gen_c = _make_gen(user_c, world, g1, 10)
        calls = _run_worker(
            app, gen_c.id,
            [RuntimeError("e1"), RuntimeError("e2"), RuntimeError("e3"),
             RuntimeError("e4"), RuntimeError("e5")],
        )
        fresh_c = _fresh_gen(gen_c.id)
        check("all fail: status failed",
              fresh_c.status == "failed", f"got {fresh_c.status}")
        check("all fail: all 5 tried in order",
              calls == [g1.id, g2.id, g3.id, g4.id, g5.id],
              f"got {calls}")
        check("all fail: model is last tried (slot 5)",
              fresh_c.model_id == g5.id)
        check("all fail: gift credit restored (1)",
              _free_credits(user_c) == 1,
              f"got {_free_credits(user_c)}")
        check("all fail: no coins spent",
              len(_spend_rows(fresh_c)) == 0)
        check("all fail: error kept",
              "e5" in (fresh_c.error_message or ""))

        # --- (d) اسلات‌های ۳/۴/۵ خالی → مثل قبل (۱→۲) ---
        _del_setting("gift_image_model_id_3")
        _del_setting("gift_image_model_id_4")
        _del_setting("gift_image_model_id_5")
        user_d = _make_user("09120000013", free_image_credits=1)
        gen_d = _make_gen(user_d, world, g1, 10)
        calls = _run_worker(
            app, gen_d.id, [RuntimeError("g1 down"), True]
        )
        fresh_d = _fresh_gen(gen_d.id)
        check("two slots only: done via slot 2, like before",
              fresh_d.status == "done"
              and fresh_d.model_id == g2.id
              and calls == [g1.id, g2.id],
              f"got status={fresh_d.status} model={fresh_d.model_id} calls={calls}")
        _set_setting("gift_image_model_id_3", str(g3.id))
        _set_setting("gift_image_model_id_4", str(g4.id))
        _set_setting("gift_image_model_id_5", str(g5.id))

        # --- (e) نسل پولی: فقط fallback پولی، هرگز زنجیره‌ی هدیه ---
        _set_setting("main_image_model_id_2", str(m_paid2.id))
        user_e = _make_user("09120000014", balance=100)
        gen_e = _make_gen(user_e, world, g1, 10)
        calls = _run_worker(
            app, gen_e.id, [RuntimeError("paid down"), True]
        )
        fresh_e = _fresh_gen(gen_e.id)
        check("paid: done via paid fallback, never gift chain",
              fresh_e.status == "done"
              and fresh_e.model_id == m_paid2.id
              and calls == [g1.id, m_paid2.id],
              f"got status={fresh_e.status} model={fresh_e.model_id} calls={calls}")
        check("paid: charged exactly once (balance 90)",
              _balance(user_e) == 90, f"balance={_balance(user_e)}")
        _del_setting("main_image_model_id_2")
        user_e2 = _make_user("09120000015", balance=100)
        gen_e2 = _make_gen(user_e2, world, g1, 10)
        calls = _run_worker(app, gen_e2.id, [RuntimeError("paid down")])
        fresh_e2 = _fresh_gen(gen_e2.id)
        check("paid with only gift slots: single failure + refund",
              fresh_e2.status == "failed"
              and calls == [g1.id]
              and _balance(user_e2) == 100,
              f"got status={fresh_e2.status} calls={calls} balance={_balance(user_e2)}")

        # --- (f) اعتبارسنجی تنظیم در PATCH ادمین برای _3/_4/_5 ---
        for key in ("gift_image_model_id_3", "gift_image_model_id_4",
                    "gift_image_model_id_5"):
            r = _admin(client, "/admin/settings", "PATCH",
                       {"key": key, "value": str(g3.id)})
            check(f"PATCH {key}: valid model -> 200",
                  r.status_code == 200, f"got {r.status_code} {r.data!r}")
            r = _admin(client, "/admin/settings", "PATCH",
                       {"key": key, "value": str(m_inactive.id)})
            check(f"PATCH {key}: inactive model -> 400",
                  r.status_code == 400, f"got {r.status_code} {r.data!r}")
            r = _admin(client, "/admin/settings", "PATCH",
                       {"key": key, "value": str(m_generate.id)})
            check(f"PATCH {key}: non edit_image capability -> 400",
                  r.status_code == 400, f"got {r.status_code} {r.data!r}")
            r = _admin(client, "/admin/settings", "PATCH",
                       {"key": key, "value": "abc"})
            check(f"PATCH {key}: non-numeric -> 400",
                  r.status_code == 400, f"got {r.status_code} {r.data!r}")
            r = _admin(client, "/admin/settings", "PATCH",
                       {"key": key, "value": ""})
            check(f"PATCH {key}: empty deletes the setting",
                  r.status_code == 200
                  and (r.get_json() or {}).get("value") == "",
                  f"got {r.status_code} {r.data!r}")
            check(f"PATCH {key}: setting row gone after empty",
                  AppSetting.query.get(key) is None)

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
