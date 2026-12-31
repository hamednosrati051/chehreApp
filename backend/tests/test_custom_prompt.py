"""«عکس سفارشی» step 2 — اندپوینت تولید سفارشی + ذخیره‌ی پرامپت + تاریخچه.

- اعتبارسنجی به ترتیب: خالی → 400، بلندتر از ۵۰۰ → 400، کلمه‌ی ممنوعه
  → 422 (پیش از هر رزرو سکه — مسدودشده هیچ‌چیز کم نمی‌کند).
- رزرو فقط سکه (coins_only) — اعتبار هدیه‌ی تصویری مصرف نمی‌شود.
- قیمت از کلید custom_prompt_coins؛ نبودن ردیف = ۱۰.
- ورکر: با عکس = edit_image با user_prompt، بدون عکس = generate_image
  با user_prompt؛ تولید دنیا همچنان hidden_prompt را می‌گیرد.
- ادمین: user_prompt در لیست «همه‌ی تولیدها» و جزئیات کاربر.

اجرا:
    /tmp/chehre-test-venv/bin/python backend/tests/test_custom_prompt.py

فقط دیتابیسِ موقتِ SQLite؛ هیچ فایلی ساخته یا پاک نمی‌شود و پوشه‌ی
واقعی static/uploads دست نمی‌خورد.
"""

import datetime
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCoinBalance,
    AppGeneration,
    AppModel,
    AppOtpCode,
    AppPromptBlocklist,
    AppSetting,
    AppUser,
    AppWorld,
)
from app.services import coins as coins_svc  # noqa: E402

import app.worker as worker_mod  # noqa: E402
from app.services import image as image_mod  # noqa: E402
from app.services import storage as storage_mod  # noqa: E402

PASSED = 0
FAILED = 0

PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

BLOCKED_ERR = "پرامپتت یه کلمه غیرمجاز داره؛ عوضش کن و دوباره بزن."


def check(name, cond, extra=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  ok: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name} {extra}")


_NEXT_ID = [1000]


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


def _auth(client, token, path, method="GET", body=None):
    return client.open(
        "/api/v1" + path,
        method=method,
        json=body,
        headers={"Authorization": f"Bearer {token}"},
    )


def _otp_login(client, mobile, code="123456"):
    db.session.add(
        AppOtpCode(
            id=next_id(),
            mobile=mobile,
            code_hash=generate_password_hash(code),
            expires_at=datetime.datetime.utcnow() + datetime.timedelta(minutes=10),
        )
    )
    db.session.commit()
    r = client.post(
        "/api/v1/auth/otp/verify", json={"mobile": mobile, "code": code}
    )
    assert r.status_code == 200, f"otp verify failed: {r.status_code} {r.data!r}"
    return r.get_json()["token"]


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


def _make_model(name, capability="edit_image", provider_type="openai_compat"):
    m = AppModel(
        id=next_id(),
        kind="image",
        name=name,
        slug=f"m-{next_id()}",
        provider="test",
        base_url="https://fake.local/v1",
        provider_type=provider_type,
        provider_model_name=name,
        capability=capability,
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


def _set_balance(user, value):
    row = AppCoinBalance.query.get(user.id)
    if row:
        row.balance = value
    else:
        db.session.add(AppCoinBalance(user_id=user.id, balance=value))
    db.session.commit()


def _gift_credits(user):
    db.session.expire_all()
    return AppUser.query.get(user.id).free_image_credits


def _make_world(model, name="دنیای تست"):
    w = AppWorld(
        id=next_id(),
        name=name,
        slug=f"w-{next_id()}",
        hidden_prompt="HIDDEN PROMPT دنیای تست",
        model_id=model.id,
        coin_price=10,
        is_active=True,
    )
    db.session.add(w)
    db.session.commit()
    return w


def _make_gen_row(user, model, prompt, input_url=None, coin_cost=10):
    """ردیف نسلِ مستقیم در DB (برای تاریخچه و ورکر) — بدون رزرو."""
    gen = AppGeneration(
        id=next_id(),
        user_id=user.id,
        kind="image",
        world_id=None,
        model_id=model.id,
        input_url=input_url,
        user_prompt=prompt,
        coin_cost=coin_cost,
        charged=True,
    )
    db.session.add(gen)
    db.session.commit()
    return gen


def _run_worker(test_app, gen_id, script, with_input=True, usage=None):
    """اجرای process_image_job با mockها (بدون Celery/Redis و بدون تماس
    بیرونی): دانلود ورودی → فایل موقت؛ edit/generate → سناریوی script؛
    آپلود خروجی → URL ساختگی. script لیستی از RuntimeError یا True است.
    usage (اگر داده شود) در پاسخِ ساختگیِ مدل می‌آید تا ثبت هزینه
    (usage_json / cost_usd) آزمایش شود.
    برمی‌گرداند (calls, download_calls) که calls لیستی از
    (kind, model_id, prompt) است."""
    import app as app_pkg

    calls = []
    downloads = []
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
    tmp.write(b"fake-input")
    tmp.close()

    def _fake_edit(model, path, prompt, **kwargs):
        calls.append(("edit", model.id, prompt))
        action = script.pop(0)
        if isinstance(action, Exception):
            raise action
        out = {"b64_json": PNG_B64}
        if usage is not None:
            out["usage"] = usage
        return out

    def _fake_generate(model, prompt, **kwargs):
        calls.append(("generate", model.id, prompt))
        action = script.pop(0)
        if isinstance(action, Exception):
            raise action
        out = {"b64_json": PNG_B64}
        if usage is not None:
            out["usage"] = usage
        return out

    def _fake_dl(url):
        downloads.append(url)
        return tmp.name

    orig_create = app_pkg.create_app
    orig_dl = worker_mod._download_to_temp
    orig_edit = image_mod.edit_image
    orig_gen = image_mod.generate_image
    orig_up = storage_mod.upload_bytes
    app_pkg.create_app = lambda: test_app
    worker_mod._download_to_temp = _fake_dl
    image_mod.edit_image = _fake_edit
    image_mod.generate_image = _fake_generate
    storage_mod.upload_bytes = lambda data, name: "https://fake.local/result.png"
    try:
        worker_mod.process_image_job(gen_id)
    finally:
        app_pkg.create_app = orig_create
        worker_mod._download_to_temp = orig_dl
        image_mod.edit_image = orig_edit
        image_mod.generate_image = orig_gen
        storage_mod.upload_bytes = orig_up
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
    return calls, downloads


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

        # --- راه‌اندازی: مدل پولی + دوم + کلمه‌ی ممنوعه + موک send_task ---
        m1 = _make_model("paid-main")
        m2 = _make_model("paid-second")
        _set_setting("main_image_model_id", str(m1.id))
        _set_setting("main_image_model_id_2", str(m2.id))
        _del_setting("custom_prompt_coins")  # پیش‌فرض = ۱۰
        db.session.add(AppPromptBlocklist(phrase="سکس", is_active=True))
        db.session.commit()

        sent = []
        orig_send = worker_mod.celery_app.send_task

        def _fake_send(task, args=None, queue=None, **kw):
            sent.append((task, list(args or []), queue))

        worker_mod.celery_app.send_task = _fake_send

        user = _make_user("09120000001", free_image_credits=1, balance=100)
        token = _otp_login(client, "09120000001")

        def _custom(body):
            return _auth(client, token, "/generations/custom", "POST", body)

        # --- ۱) مسدودشده → 422 و هیچ‌چیز کم نمی‌شود ---
        r = _custom({"prompt": "یک عکس سکس", "input_url": "https://fake.local/in.jpg"})
        check("blocked -> 422", r.status_code == 422, f"got {r.status_code}")
        check("blocked error text exact",
              r.get_json().get("error") == BLOCKED_ERR,
              f"got {r.get_json()!r}")
        check("blocked: balance unchanged", _balance(user) == 100)
        check("blocked: gift credits untouched", _gift_credits(user) == 1)
        check("blocked: no generation row",
              AppGeneration.query.filter_by(
                  user_id=user.id, user_prompt="یک عکس سکس").count() == 0)
        check("blocked: no task sent", sent == [])

        # --- ۲) دست‌کاری عربی هم می‌خورد ---
        r = _custom({"prompt": "عکس سكس"})
        check("obfuscated blocked -> 422", r.status_code == 422,
              f"got {r.status_code}")

        # --- ۳) کلید خاموش‌کن: خاموش = مسدودشده رد می‌شود ---
        _set_setting("prompt_filter_enabled", "0")
        r = _custom({"prompt": "یک عکس سکس"})
        check("filter off: blocked prompt passes", r.status_code == 201,
              f"got {r.status_code} {r.data!r}")
        check("filter off: charged 10", _balance(user) == 90)
        _set_setting("prompt_filter_enabled", "1")

        # --- ۴) خالی / فقط فاصله → 400 ---
        r = _custom({"prompt": ""})
        check("empty prompt -> 400", r.status_code == 400, f"got {r.status_code}")
        check("empty prompt error text",
              r.get_json().get("error") == "اول پرامپت رو بنویس.")
        r = _custom({"prompt": "   "})
        check("whitespace prompt -> 400", r.status_code == 400)
        check("empty: balance unchanged", _balance(user) == 90)

        # --- ۵) بلندتر از ۵۰۰ → 400؛ دقیقاً ۵۰۰ قبول می‌شود ---
        r = _custom({"prompt": "x" * 501})
        check("501 chars -> 400", r.status_code == 400, f"got {r.status_code}")
        check("501 error text",
              r.get_json().get("error") == "پرامپتت طولانیه؛ کوتاه‌ترش کن.")
        before = len(sent)
        r = _custom({"prompt": "y" * 500, "input_url": "https://fake.local/in.jpg"})
        check("500 chars -> 201", r.status_code == 201, f"got {r.status_code}")
        check("500: balance 80", _balance(user) == 80)

        # --- ۶) تمیز + عکس → 201؛ ردیف کامل و رزرو فقط سکه ---
        sent.clear()
        r = _custom({"prompt": "من تو پاریس", "input_url": "https://fake.local/in.jpg"})
        check("clean with photo -> 201", r.status_code == 201,
              f"got {r.status_code} {r.data!r}")
        gen_id = r.get_json()["id"]
        db.session.expire_all()
        gen = AppGeneration.query.get(gen_id)
        check("row: user_prompt verbatim", gen.user_prompt == "من تو پاریس")
        check("row: world_id None", gen.world_id is None)
        check("row: input_url stored", gen.input_url == "https://fake.local/in.jpg")
        check("row: coin_cost default 10", gen.coin_cost == 10)
        check("row: charged True", gen.charged is True)
        check("row: model is paid main", gen.model_id == m1.id)
        check("coins-only: gift credits untouched", _gift_credits(user) == 1)
        check("balance 70 after reserve", _balance(user) == 70)
        check("task sent to paid queue",
              sent == [("app.worker.process_image_job", [gen_id], "paid")],
              f"got {sent!r}")

        # --- ۷) تمیز بدون عکس → 201 با input_url خالی ---
        r = _custom({"prompt": "یک کوه برفی"})
        check("clean no photo -> 201", r.status_code == 201,
              f"got {r.status_code} {r.data!r}")
        gen2_id = r.get_json()["id"]
        db.session.expire_all()
        gen2 = AppGeneration.query.get(gen2_id)
        check("no-photo: input_url None", gen2.input_url is None)
        check("no-photo: coin_cost 10", gen2.coin_cost == 10)
        check("balance 60", _balance(user) == 60)

        # --- ۸) قیمت از کلید خوانده می‌شود ---
        _set_setting("custom_prompt_coins", "25")
        r = _custom({"prompt": "قیمت ۲۵"})
        check("price key 25 -> 201", r.status_code == 201,
              f"got {r.status_code}")
        db.session.expire_all()
        gen3 = AppGeneration.query.get(r.get_json()["id"])
        check("price key 25 -> coin_cost 25", gen3.coin_cost == 25)
        check("balance 35 after 25", _balance(user) == 35)
        _del_setting("custom_prompt_coins")
        r = _custom({"prompt": "برگشت به ۱۰"})
        check("price default back to 10",
              AppGeneration.query.get(r.get_json()["id"]).coin_cost == 10)
        check("balance 25", _balance(user) == 25)

        # --- ۹) سکه‌ی ناکافی → 402 و ردیفی ساخته نمی‌شود ---
        poor = _make_user("09120000002", balance=5)
        poor_token = _otp_login(client, "09120000002")
        r = _auth(client, poor_token, "/generations/custom", "POST",
                  {"prompt": "یک عکس قشنگ"})
        check("insufficient -> 402", r.status_code == 402, f"got {r.status_code}")
        check("insufficient: no row",
              AppGeneration.query.filter_by(
                  user_id=poor.id, user_prompt="یک عکس قشنگ").count() == 0)
        check("insufficient: balance still 5", _balance(poor) == 5)

        # --- ۱۰) فقط سکه: هدیه هست ولی موجودی صفر → 402 (هدیه مصرف نمی‌شود) ---
        gift_only = _make_user("09120000003", free_image_credits=1, balance=0)
        gift_token = _otp_login(client, "09120000003")
        r = _auth(client, gift_token, "/generations/custom", "POST",
                  {"prompt": "فقط هدیه"})
        check("gift-only user -> 402", r.status_code == 402,
              f"got {r.status_code}")
        check("gift-only: credits still 1", _gift_credits(gift_only) == 1)

        # --- ۱۱) تاریخچه: ۱۰ تای آخر، بدون تکرار، جدیدترین اول ---
        hist_user = _make_user("09120000004", balance=0)
        hist_token = _otp_login(client, "09120000004")
        for i in range(1, 13):
            _make_gen_row(hist_user, m1, f"پرامپت {i}")
        _make_gen_row(hist_user, m1, "پرامپت 12")  # تکراری
        _make_gen_row(user, m1, "پرامپت کاربر دیگر")  # کاربر دیگر، نباید بیاید
        r = _auth(client, hist_token, "/generations/custom/prompts")
        got = r.get_json()
        check("history status 200", r.status_code == 200, f"got {r.status_code}")
        check("history last 10 distinct newest-first",
              got == [f"پرامپت {i}" for i in range(12, 2, -1)],
              f"got {got!r}")
        r = _auth(client, token, "/generations/custom/prompts")
        got_mine = r.get_json()
        check("history is per-user",
              "پرامپت 12" not in got_mine and "من تو پاریس" in got_mine,
              f"got {got_mine!r}")

        # --- ۱۲) ادمین: user_prompt در لیست و جزئیات کاربر ---
        r = _admin(client, "/admin/generations")
        items = {g["id"]: g for g in r.get_json()["items"]}
        check("admin list has custom gen", gen_id in items)
        check("admin list user_prompt",
              items.get(gen_id, {}).get("user_prompt") == "من تو پاریس",
              f"got {items.get(gen_id)!r}")
        r = _admin(client, f"/admin/users/{user.id}")
        det = r.get_json()
        det_gens = {g["id"]: g for g in det.get("generations", [])}
        check("admin user detail has custom gen", gen_id in det_gens)
        check("admin user detail user_prompt",
              det_gens.get(gen_id, {}).get("user_prompt") == "من تو پاریس",
              f"got {det_gens.get(gen_id)!r}")

        # --- ۱۳) ورکر با عکس: edit_image با user_prompt ---
        _set_balance(user, 100)
        wgen = _make_gen_row(user, m1, "من تو جنگل",
                             input_url="https://fake.local/in.jpg")
        # رزرو دستی تا زنجیره‌ی هدیه/پولی مثل مسیر واقعی رفتار کند
        res = coins_svc.reserve_for_generation(user, "image", 10, wgen.id,
                                               coins_only=True)
        assert res == "coins", f"reserve failed: {res}"
        calls, downloads = _run_worker(app, wgen.id, [True])
        check("worker with photo calls edit",
              len(calls) == 1 and calls[0][0] == "edit"
              and calls[0][1] == m1.id
              and calls[0][2].startswith("CRITICAL PEOPLE")
              and "CRITICAL proportion" in calls[0][2]
              and "من تو جنگل" in calls[0][2], f"got {calls!r}")
        check("worker with photo downloads input",
              downloads == ["https://fake.local/in.jpg"], f"got {downloads!r}")
        db.session.expire_all()
        check("worker with photo done",
              AppGeneration.query.get(wgen.id).status == "done")
        check("worker with photo output stored",
              AppGeneration.query.get(wgen.id).output_url
              == "https://fake.local/result.png")

        # --- ۱۴) ورکر بدون عکس: generate_image با user_prompt، بدون دانلود ---
        ngen = _make_gen_row(user, m1, "یک کوه برفی", input_url=None)
        res = coins_svc.reserve_for_generation(user, "image", 10, ngen.id,
                                               coins_only=True)
        assert res == "coins", f"reserve failed: {res}"
        calls, downloads = _run_worker(app, ngen.id, [True])
        check("worker no photo calls generate",
              len(calls) == 1 and calls[0][0] == "generate"
              and calls[0][1] == m1.id
              and calls[0][2].startswith("CRITICAL proportion")
              and "یک کوه برفی" in calls[0][2], f"got {calls!r}")
        check("worker no photo downloads nothing", downloads == [])
        db.session.expire_all()
        check("worker no photo done",
              AppGeneration.query.get(ngen.id).status == "done")

        # --- ۱۵) ورکر بدون عکس: خطای مدل اول → fallback مدل دوم با generate ---
        fgen = _make_gen_row(user, m1, "غروب دریا", input_url=None)
        res = coins_svc.reserve_for_generation(user, "image", 10, fgen.id,
                                               coins_only=True)
        assert res == "coins", f"reserve failed: {res}"
        calls, _ = _run_worker(app, fgen.id, [RuntimeError("boom"), True])
        check("worker fallback uses generate on second model",
              len(calls) == 2
              and [c[1] for c in calls] == [m1.id, m2.id]
              and all(c[0] == "generate" and "غروب دریا" in c[2]
                      and c[2].startswith("CRITICAL proportion")
                      for c in calls),
              f"got {calls!r}")
        db.session.expire_all()
        fgen_fresh = AppGeneration.query.get(fgen.id)
        check("worker fallback done", fgen_fresh.status == "done")
        check("worker fallback model switched", fgen_fresh.model_id == m2.id)

        # --- ۱۶) رگرسیون: تولید دنیا همچنان hidden_prompt را می‌گیرد ---
        world = _make_world(m1)
        wgen2 = AppGeneration(
            id=next_id(), user_id=user.id, kind="image",
            world_id=world.id, model_id=m1.id,
            input_url="https://fake.local/in.jpg", coin_cost=10, charged=True,
        )
        db.session.add(wgen2)
        db.session.commit()
        res = coins_svc.reserve_for_generation(user, "image", 10, wgen2.id)
        assert res in ("gift", "coins"), f"reserve failed: {res}"
        calls, _ = _run_worker(app, wgen2.id, [True])
        check("world gen still uses hidden_prompt",
              len(calls) == 1 and calls[0][0] == "edit"
              and calls[0][1] == m1.id
              and calls[0][2].startswith("CRITICAL PEOPLE")
              and "CRITICAL proportion" in calls[0][2]
              and "HIDDEN PROMPT دنیای تست" in calls[0][2],
              f"got {calls!r}")

        # --- ۱۷) generate_image: اندپوینت درست برای هر provider ---
        class _Resp:
            def __init__(self, status_code, payload):
                self.status_code = status_code
                self._payload = payload
                self.text = "err"

            def json(self):
                return self._payload

        seen_posts = []
        orig_post = image_mod.requests.post

        def _fake_post(url, **kw):
            seen_posts.append((url, kw))
            return _Resp(200, {"data": [{"url": "https://fake.local/gen.png"}],
                               "usage": {"input_tokens": 10}})

        image_mod.requests.post = _fake_post
        try:
            out = image_mod.generate_image(m1, "یک کوه برفی")
            check("generate posts to /images/generations",
                  seen_posts and seen_posts[0][0].endswith("/images/generations"),
                  f"got {seen_posts!r}")
            check("generate sends json prompt",
                  seen_posts[0][1].get("json", {}).get("prompt") == "یک کوه برفی",
                  f"got {seen_posts[0][1]!r}")
            check("generate returns url",
                  out.get("url") == "https://fake.local/gen.png")
            check("generate returns usage when provider sends it",
                  out.get("usage") == {"input_tokens": 10},
                  f"got {out.get('usage')!r}")

            seen_posts.clear()
            m_chat = _make_model("gemini-chat",
                                 provider_type="chat_image_edit_gemini")

            def _fake_chat(url, **kw):
                seen_posts.append((url, kw))
                return _Resp(200, {"choices": [{"message": {"images": [
                    {"image_url": {"url": "data:image/png;base64," + PNG_B64}}]}}]})

            image_mod.requests.post = _fake_chat
            out = image_mod.generate_image(m_chat, "یک کوه برفی")
            check("chat generate posts to /chat/completions",
                  seen_posts and seen_posts[0][0].endswith("/chat/completions"),
                  f"got {seen_posts!r}")
            msgs = seen_posts[0][1].get("json", {}).get("messages", [])
            check("chat generate text-only (no image part)",
                  msgs and len(msgs[0].get("content", [])) == 1
                  and msgs[0]["content"][0].get("type") == "text",
                  f"got {msgs!r}")
            check("chat generate returns b64",
                  out.get("b64_json") == PNG_B64)

            m_cf = _make_model("cf-model",
                               provider_type="cloudflare_workers_ai")
            try:
                image_mod.generate_image(m_cf, "x")
                check("cloudflare generate raises", False)
            except RuntimeError:
                check("cloudflare generate raises", True)
        finally:
            image_mod.requests.post = orig_post
            worker_mod.celery_app.send_task = orig_send

        # --- ۱۸) ثبت هزینه (مورد ۷): usage اگر بود ثبت می‌شود، اگر نبود خطا نمی‌دهد ---
        _set_balance(user, 100)
        usage = {"input_tokens": 1000, "output_tokens": 500,
                 "input_tokens_details": {"text_tokens": 1000},
                 "output_tokens_details": {}}
        ugen = _make_gen_row(user, m1, "کوه برفی با usage", input_url=None)
        res = coins_svc.reserve_for_generation(user, "image", 10, ugen.id,
                                               coins_only=True)
        assert res == "coins", f"reserve failed: {res}"
        _run_worker(app, ugen.id, [True], with_input=False, usage=usage)
        db.session.expire_all()
        ugen_fresh = AppGeneration.query.get(ugen.id)
        check("worker with usage done", ugen_fresh.status == "done")
        check("worker records usage_json",
              ugen_fresh.usage_json == usage, f"got {ugen_fresh.usage_json!r}")
        # (1000×5 + 500×30) / 1_000_000 = 0.02 دلار
        check("worker records cost_usd",
              ugen_fresh.cost_usd is not None
              and abs(float(ugen_fresh.cost_usd) - 0.02) < 1e-9,
              f"got {ugen_fresh.cost_usd!r}")

        _set_balance(user, 100)
        nogen = _make_gen_row(user, m1, "کوه برفی بدون usage", input_url=None)
        res = coins_svc.reserve_for_generation(user, "image", 10, nogen.id,
                                               coins_only=True)
        assert res == "coins", f"reserve failed: {res}"
        _run_worker(app, nogen.id, [True], with_input=False)
        db.session.expire_all()
        nogen_fresh = AppGeneration.query.get(nogen.id)
        check("worker without usage done (no error)",
              nogen_fresh.status == "done")
        check("worker without usage leaves fields empty",
              nogen_fresh.usage_json is None and nogen_fresh.cost_usd is None,
              f"got usage={nogen_fresh.usage_json!r} cost={nogen_fresh.cost_usd!r}")

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
