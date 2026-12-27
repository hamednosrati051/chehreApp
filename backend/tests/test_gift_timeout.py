"""ChehreSaz: مهلت‌های تولید رایگان (اول ۶۰، سقف کل ۱۲۰) و پولی (۱۵۰/۲۵۰).

اجرا (از ریشه‌ی ریپو):
    /tmp/chehre-test-venv/bin/python backend/tests/test_gift_timeout.py

سبک مثل tests/test_gift_fallback_chain.py: اسکریپت مستقل، بدون
pytest، با SQLite در حافظه (TestConfig) و assertهای شمارش‌شده.
هیچ سرویس خارجی صدا زده نمی‌شود: دانلود ورودی، فراخوانی مدل،
آپلود خروجی و requests.post همه mock هستند — هرگز به پوشه‌ی
static/uploads واقعی دست نمی‌زنیم.

پوشش:
- (a) نسل رایگان: تلاش اول timeout=60 می‌گیرد؛ fallback داخل
  بودجه‌ی کل ۱۲۰ مهلت می‌گیرد.
- (b) نسل پولی: تلاش اول timeout=150 و fallback پولی بدون timeout.
- (c) image svc: timeout به requests.post می‌رسد (edit و
  generate) و بدون timeout همان پیش‌فرض ۳۰۰ می‌ماند.
- (d) سویپر: رایگانِ processing بعد از ۱۳۵ ثانیه failed می‌شود،
  پولیِ هم‌سن دست نمی‌خورد و پولی بعد از ۲۵۰ failed می‌شود.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCoinBalance,
    AppGeneration,
    AppModel,
    AppSetting,
    AppUser,
    AppWorld,
)
from app.services import coins as coins_svc  # noqa: E402
from app.services import image as image_mod  # noqa: E402

import app.worker as worker_mod  # noqa: E402
from app.worker import (  # noqa: E402
    GIFT_CHAIN_BUDGET,
    GIFT_FIRST_MODEL_TIMEOUT,
    PAID_FIRST_MODEL_TIMEOUT,
)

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


def _set_setting(key, value):
    row = AppSetting.query.get(key)
    if row:
        row.value = value
    else:
        db.session.add(AppSetting(key=key, value=value))
    db.session.commit()


def _make_model(name):
    m = AppModel(
        id=next_id(),
        kind="image",
        name=name,
        slug=f"m-{next_id()}",
        provider="test",
        provider_model_name=name,
        capability="edit_image",
        is_active=True,
    )
    db.session.add(m)
    db.session.commit()
    return m


def _make_user(mobile, free_image_credits=0, balance=0):
    u = AppUser(
        id=next_id(),
        mobile=mobile,
        free_image_credits=free_image_credits,
        free_voice_credits=0,
    )
    db.session.add(u)
    db.session.commit()
    db.session.add(AppCoinBalance(user_id=u.id, balance=balance))
    db.session.commit()
    return u


def _make_gen(user, world, model, coin_cost=10):
    gen = AppGeneration(
        id=next_id(),
        user_id=user.id,
        kind="image",
        world_id=world.id if world else None,
        model_id=model.id,
        input_url="https://fake.local/input.jpg",
        coin_cost=coin_cost,
        charged=False,
    )
    db.session.add(gen)
    db.session.commit()
    res = coins_svc.reserve_for_generation(user, "image", coin_cost, gen.id)
    assert res in ("gift", "coins"), f"reserve failed: {res}"
    gen.charged = True
    db.session.add(gen)
    db.session.commit()
    return gen


def _run_worker(test_app, gen_id, script):
    """اجرای هم‌زمان process_image_job با mockها؛ برمی‌گرداند لیست
    (model_id, timeout) هر فراخوانی edit_image. script لیستی از
    RuntimeError (خطا) یا True (موفق با PNG) است."""
    import app as app_pkg
    from app.services import storage as storage_mod

    calls = []
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
    tmp.write(b"fake-input")
    tmp.close()

    def _fake_edit(model, path, prompt, timeout=None, free_generation=False):
        calls.append((model.id, timeout))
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


class _FakeResp:
    status_code = 200
    text = ""
    headers = {}
    content = b""

    def json(self):
        return {"data": [{"b64_json": PNG_B64}]}


def _svc_timeout_checks(model, tmp_path):
    """(c) timeout از edit_image/generate_image به requests.post."""
    seen = []
    orig_post = image_mod.requests.post

    def _fake_post(url, **kwargs):
        seen.append(kwargs.get("timeout"))
        return _FakeResp()

    image_mod.requests.post = _fake_post
    try:
        image_mod.edit_image(model, tmp_path, "p", timeout=60)
        image_mod.edit_image(model, tmp_path, "p")
        image_mod.generate_image(model, "p", timeout=60)
        image_mod.generate_image(model, "p")
    finally:
        image_mod.requests.post = orig_post
    check("svc: edit timeout=60 reaches requests", seen[0] == 60,
          f"got {seen}")
    check("svc: edit default timeout stays 300", seen[1] == 300,
          f"got {seen}")
    check("svc: generate timeout=60 reaches requests", seen[2] == 60,
          f"got {seen}")
    check("svc: generate default timeout stays 300", seen[3] == 300,
          f"got {seen}")


def main():
    check("constant: GIFT_FIRST_MODEL_TIMEOUT == 60",
          GIFT_FIRST_MODEL_TIMEOUT == 60, f"got {GIFT_FIRST_MODEL_TIMEOUT}")
    check("constant: GIFT_CHAIN_BUDGET == 120",
          GIFT_CHAIN_BUDGET == 120, f"got {GIFT_CHAIN_BUDGET}")
    check("constant: PAID_FIRST_MODEL_TIMEOUT == 150",
          PAID_FIRST_MODEL_TIMEOUT == 150,
          f"got {PAID_FIRST_MODEL_TIMEOUT}")
    app = create_app(TestConfig)
    with app.app_context():
        from sqlalchemy import BigInteger, Integer

        for _table in db.metadata.tables.values():
            for _col in _table.columns:
                if _col.primary_key and isinstance(_col.type, BigInteger):
                    _col.type = Integer()
        db.create_all()

        g1 = _make_model("gift-1")
        g2 = _make_model("gift-2")
        paid1 = _make_model("paid-1")
        paid2 = _make_model("paid-2")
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
        _set_setting("gift_image_model_id", str(g1.id))
        _set_setting("gift_image_model_id_2", str(g2.id))
        _set_setting("main_image_model_id", str(paid1.id))
        _set_setting("main_image_model_id_2", str(paid2.id))

        # --- (a) نسل رایگان: اول ۶۰، fallback داخل بودجه‌ی ۱۲۰ ---
        gift_user = _make_user("09120000001", free_image_credits=1)
        gen_a = _make_gen(gift_user, world, g1)
        calls = _run_worker(
            app, gen_a.id, [RuntimeError("g1 hung/timeout"), True]
        )
        check("gift: first attempt timeout=60",
              calls[0] == (g1.id, 60), f"got {calls}")
        check("gift: fallback timeout within 120 budget",
              calls[1][0] == g2.id and 0 < calls[1][1] <= 60,
              f"got {calls}")
        db.session.expire_all()
        check("gift: status done via fallback",
              AppGeneration.query.get(gen_a.id).status == "done")

        # --- (b) نسل پولی: اول ۱۵۰، fallback بدون مهلت ---
        paid_user = _make_user("09120000002", balance=100)
        gen_b = _make_gen(paid_user, world, paid1)
        calls = _run_worker(
            app, gen_b.id, [RuntimeError("paid1 down"), True]
        )
        check("paid: first attempt timeout=150",
              calls[0] == (paid1.id, 150), f"got {calls}")
        check("paid: fallback attempt timeout=None",
              calls[1] == (paid2.id, None), f"got {calls}")
        db.session.expire_all()
        check("paid: status done via fallback",
              AppGeneration.query.get(gen_b.id).status == "done")

        # --- (d) سویپر: رایگان ۱۳۵، پولی ۲۵۰ ---
        import datetime as _dt

        from app.services.cleanup import fail_stale_generations

        def _stale_gen(user, model, age_s):
            g = _make_gen(user, world, model)
            g.status = "processing"
            g.started_at = _dt.datetime.utcnow() - _dt.timedelta(
                seconds=age_s
            )
            db.session.commit()
            return g

        free_old = _stale_gen(
            _make_user("09120000003", free_image_credits=1), g1, 140
        )
        paid_mid = _stale_gen(
            _make_user("09120000004", balance=100), paid1, 140
        )
        paid_old = _stale_gen(
            _make_user("09120000005", balance=100), paid1, 260
        )
        fail_stale_generations()
        db.session.expire_all()
        _fo = AppGeneration.query.get(free_old.id)
        check("sweeper: free 140s failed",
              _fo.status == "failed",
              f"got {_fo.status} err={_fo.error_message}")
        check("sweeper: paid 140s untouched",
              AppGeneration.query.get(paid_mid.id).status == "processing")
        check("sweeper: paid 260s failed",
              AppGeneration.query.get(paid_old.id).status == "failed")

        # --- (c) image svc ---
        from PIL import Image as _Image

        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
        _Image.new("RGB", (64, 64), (200, 180, 160)).save(tmp.name)
        tmp.close()
        try:
            _svc_timeout_checks(g1, tmp.name)
        finally:
            os.unlink(tmp.name)

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
