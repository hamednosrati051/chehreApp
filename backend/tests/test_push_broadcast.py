"""رفع ارسال پوش همگانی (۲۰۲۶-۱۲-۰۲):

مشکل: POST /api/v1/admin/notifications/send همه‌ی توکن‌ها را در
ریکوئست، تک‌تک می‌فرستاد (۵٬۴۹۰ توکن ≈ ۳۲ دقیقه) و هر بار پشت
تایم‌اوت nginx (۶۰s) و gunicorn (۱۲۰s) می‌مرد؛ فقط ۳ تلاش، هر ۳
504/499.

رفع: روت فقط یک ردیف تاریخچه می‌سازد و تسک Celery را در صف free
می‌گذارد (۲۰۲ + job_id)؛ تسک با ارسال‌های تکی موازی FCM v1
می‌فرستد (‎/batch مرده است — گوگل ۴۰۴ می‌دهد)، به‌ازای هر کاربر
فقط تازه‌ترین توکن را می‌گیرد، و توکن‌های کهنه را حتی با شکست
جزئی هم پاک می‌کند. ادمین وضعیت را از
GET /admin/notifications/<job_id> می‌بیند.

تست روی SQLite است و FCM با یک FakeRequests جایگزین شده؛ هیچ تماس
واقعی، هیچ ارسالی و هیچ فایلی ساخته یا پاک نمی‌شود.

اجرا:
    /tmp/chehre-test-venv/bin/python backend/tests/test_push_broadcast.py
"""

import datetime
import json
import os
import re
import sys
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppDeviceToken, AppNotificationSend  # noqa: E402
from app.services import fcm as fcm_svc  # noqa: E402
from app.worker import FREE_QUEUE, celery_app, deduped_push_tokens  # noqa: E402
from app.worker import send_push_broadcast  # noqa: E402

PASSED = 0
FAILED = 0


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
    ADMIN_TOKEN = "test-admin-token"


# ---------------- FCM جعلی: ارسال تکی ----------------

import threading
import time


def _single_outcome(token):
    """نتیجه‌ی یک توکن از پسوندش معلوم است: ‎:unreg → ۴۰۴
    UNREGISTERED، ‎:invalid → ۴۰۰ INVALID_ARGUMENT، ‎:fail → ۵۰۰
    INTERNAL، بقیه ۲۰۰."""
    if token.endswith(":unreg"):
        return 404, {"error": {"code": 404, "status": "UNREGISTERED",
                                "message": "token not registered"}}
    if token.endswith(":invalid"):
        return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                "message": "bad token"}}
    if token.endswith(":fail"):
        return 500, {"error": {"code": 500, "status": "INTERNAL",
                                "message": "boom"}}
    return 200, {"name": "projects/test-project/messages/msg"}


class _FakeResp:
    def __init__(self, status_code, text="", content_type="application/json"):
        self.status_code = status_code
        self.text = text
        self.headers = {"Content-Type": content_type}

    def json(self):
        return json.loads(self.text)


class _FakeSession:
    """جای requests.Session؛ post را به FakeRequests می‌دهد."""

    def __init__(self, fake):
        self._fake = fake

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, headers=None, data=None, timeout=None, json=None):
        return self._fake.post(
            url, headers=headers, data=data, timeout=timeout, json_body=json
        )


class FakeRequests:
    """جای requests در fcm؛ فقط requests.post / Session صدا زده می‌شود.

    post نخ‌ایمن است (قفل دور ثبت تماس) تا تست ۴۰۱ قطعی باشد: دقیقاً
    اولین تماس ۴۰۱ می‌گیرد، نه دو تا."""

    RequestException = __import__("requests").RequestException

    def __init__(self, mode="ok"):
        self.mode = mode
        self.calls = []
        self._lock = threading.Lock()
        self._per_token = {}

    def Session(self):
        return _FakeSession(self)

    def post(self, url, headers=None, data=None, timeout=None, json_body=None):
        payload = json_body or {}
        token = ((payload.get("message") or {}).get("token") or "")
        with self._lock:
            self.calls.append(
                {"url": url, "headers": headers or {}, "json": payload}
            )
            first = len(self.calls) == 1
            self._per_token[token] = self._per_token.get(token, 0) + 1
            nth = self._per_token[token]
        if self.mode == "http500":
            return _FakeResp(500, '{"error": {"status": "INTERNAL"}}')
        if self.mode == "garbage500":
            return _FakeResp(500, "garbage, not json")
        if self.mode == "401_once" and first:
            return _FakeResp(401, '{"error": {"status": "UNAUTHENTICATED"}}')
        if self.mode == "429_mixed":
            if token.endswith(":ratelimit-dead"):
                return _FakeResp(
                    429, '{"error": {"status": "RESOURCE_EXHAUSTED"}}')
            if token.endswith(":ratelimit") and nth <= 2:
                return _FakeResp(
                    429, '{"error": {"status": "RESOURCE_EXHAUSTED"}}')
        code, body = _single_outcome(token)
        return _FakeResp(code, json.dumps(body))


def _patch_fcm(fake_requests, token_calls):
    """پیکربندی و access token جعلی؛ requests واقعی هرگز صدا نمی‌شود."""
    p1 = mock.patch.object(
        fcm_svc, "_load_service_account",
        return_value=("test-project", "svc@test.iam", "fake-key"),
    )
    p2 = mock.patch.object(
        fcm_svc, "_get_access_token",
        side_effect=lambda *a: token_calls.append(1) or "tok-%d" % len(token_calls),
    )
    p3 = mock.patch.object(fcm_svc, "requests", fake_requests)
    return p1, p2, p3


def _add_token(user_id, token, updated_at=None):
    row = AppDeviceToken(user_id=user_id, token=token, platform="android")
    if updated_at is not None:
        row.updated_at = updated_at
    db.session.add(row)
    return row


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
        admin_h = {"X-Admin-Token": "test-admin-token"}
        now = datetime.datetime.utcnow()

        # --- ۱) بچ‌بندی + شمارش + stale (۱۲۰۰ توکن) ---
        tokens = []
        for i in range(1200):
            tok = "tok-%04d" % i
            if i % 100 == 0:
                tok += ":unreg"
            elif i % 150 == 0:
                tok += ":invalid"
            elif i % 200 == 0:
                tok += ":fail"
            tokens.append(tok)
        exp_stale = sum(
            1 for t in tokens if t.endswith(":unreg") or t.endswith(":invalid")
        )
        exp_failed = exp_stale + sum(1 for t in tokens if t.endswith(":fail"))
        fake = FakeRequests("ok")
        token_calls = []
        patches = _patch_fcm(fake, token_calls)
        for p in patches:
            p.start()
        try:
            result = fcm_svc.send_push_multicast(tokens, "T", "B")
        finally:
            for p in patches:
                p.stop()
        check("multicast total 1200", result["total"] == 1200,
              f"got {result['total']}")
        check("multicast sent", result["sent"] == 1200 - exp_failed,
              f"got {result['sent']} exp {1200 - exp_failed}")
        check("multicast failed", result["failed"] == exp_failed,
              f"got {result['failed']} exp {exp_failed}")
        check("multicast stale count", len(result["stale_tokens"]) == exp_stale,
              f"got {len(result['stale_tokens'])} exp {exp_stale}")
        check("multicast stale are only unreg/invalid",
              all(t.endswith(":unreg") or t.endswith(":invalid")
                  for t in result["stale_tokens"]))
        check("multicast one call per token", len(fake.calls) == 1200,
              f"got {len(fake.calls)}")
        check("multicast single-send url", all(
            c["url"] == "https://fcm.googleapis.com/v1/projects/"
                        "test-project/messages:send"
            for c in fake.calls))
        check("multicast data-only payload",
              all("notification" not in (c["json"].get("message") or {})
                  for c in fake.calls))
        check("multicast sends every token once",
              sorted(c["json"]["message"]["token"] for c in fake.calls)
              == sorted(tokens))

        # --- ۲) توکن خالی: بدون هیچ تماس ---
        fake2 = FakeRequests("ok")
        token_calls2 = []
        patches = _patch_fcm(fake2, token_calls2)
        for p in patches:
            p.start()
        try:
            result = fcm_svc.send_push_multicast([], "T", "B")
        finally:
            for p in patches:
                p.stop()
        check("empty tokens zero counts",
              result == {"sent": 0, "failed": 0, "total": 0, "stale_tokens": []},
              f"got {result}")
        check("empty tokens no http calls", len(fake2.calls) == 0)

        # --- ۳) ۴۰۱: یک بار تازه‌کردن توکن و ارسال دوباره‌ی همان بچ ---
        fake3 = FakeRequests("401_once")
        token_calls3 = []
        patches = _patch_fcm(fake3, token_calls3)
        for p in patches:
            p.start()
        try:
            result = fcm_svc.send_push_multicast(["tok-a", "tok-b"], "T", "B")
        finally:
            for p in patches:
                p.stop()
        check("401 retry sends both", result["sent"] == 2 and result["failed"] == 0,
              f"got {result}")
        check("401 retry refreshes token once", len(token_calls3) == 2,
              f"got {len(token_calls3)}")
        check("401 retry 3 http calls (401 + ok + retry)",
              len(fake3.calls) == 3, f"got {len(fake3.calls)}")

        # --- ۴) خطای HTTP کل بچ: بچ ناموفق کامل، بقیه ادامه می‌دهند ---
        fake4 = FakeRequests("http500")
        token_calls4 = []
        patches = _patch_fcm(fake4, token_calls4)
        for p in patches:
            p.start()
        try:
            result = fcm_svc.send_push_multicast(
                ["tok-%03d" % i for i in range(600)], "T", "B")
        finally:
            for p in patches:
                p.stop()
        check("http500 all failed", result["sent"] == 0 and result["failed"] == 600,
              f"got {result}")
        check("http500 still tries all tokens", len(fake4.calls) == 600,
              f"got {len(fake4.calls)}")

        # --- ۵) پاسخ ناقص: ۵۰۰ با بدنه‌ی غیر JSON → ناموفق، نه stale ---
        fake5 = FakeRequests("garbage500")
        token_calls5 = []
        patches = _patch_fcm(fake5, token_calls5)
        for p in patches:
            p.start()
        try:
            result = fcm_svc.send_push_multicast(
                ["tok-g1", "tok-g2:unreg"], "T", "B")
        finally:
            for p in patches:
                p.stop()
        check("garbage 500 all failed",
              result["sent"] == 0 and result["failed"] == 2,
              f"got {result}")
        check("garbage 500 nothing stale",
              result["stale_tokens"] == [], f"got {result}")

        # --- ۵ب) ۴۲۹: همان توکن با تأخیر دوباره فرستاده می‌شود؛
        # توکن همیشه-۴۲۹ ناموفق می‌ماند، نه حذف بی‌صدا ---
        fake6 = FakeRequests("429_mixed")
        token_calls6 = []
        patches = _patch_fcm(fake6, token_calls6)
        for p in patches:
            p.start()
        sleeps = []
        try:
            with mock.patch.object(
                time, "sleep", side_effect=lambda s: sleeps.append(s)
            ):
                result = fcm_svc.send_push_multicast(
                    ["tok-r:ratelimit", "tok-d:ratelimit-dead", "tok-ok"],
                    "T", "B",
                )
        finally:
            for p in patches:
                p.stop()
        check("429 recovered token sent",
              result["sent"] == 2 and result["failed"] == 1,
              f"got {result}")
        check("429 dead token reported failed, not dropped",
              result["total"] == 3 and result["failed"] == 1,
              f"got {result}")
        check("429 backoff sleeps 1 and 2 per token (order varies)",
              sorted(sleeps) == [1, 1, 2, 2], f"got {sleeps}")
        check("429 retried token 3 times",
              sum(1 for c in fake6.calls
                  if c["json"]["message"]["token"] == "tok-r:ratelimit") == 3,
              f"got {len(fake6.calls)}")

        # --- ۶) dedupe: تازه‌ترین توکن هر کاربر ---
        _add_token(1, "tok-old-u1", now - datetime.timedelta(hours=2))
        _add_token(1, "tok-new-u1", now)
        _add_token(2, "tok-u2", now - datetime.timedelta(hours=1))
        db.session.commit()
        deduped = deduped_push_tokens()
        check("dedupe one per user", len(deduped) == 2, f"got {deduped}")
        check("dedupe keeps newest per user",
              deduped == ["tok-new-u1", "tok-u2"], f"got {deduped}")
        check("dedupe drops old token", "tok-old-u1" not in deduped)

        # --- ۷) روت: ۲۰۲ + job_id، ردیف queued، وضعیت و فهرست ---
        send_calls = []

        def _fake_send_task(name, args=None, queue=None):
            send_calls.append({"name": name, "args": list(args or []), "queue": queue})
            return mock.Mock(id="celery-task-id")

        with mock.patch.object(
            fcm_svc, "ensure_configured", return_value=None
        ), mock.patch.object(celery_app, "send_task", _fake_send_task):
            r = client.post("/api/v1/admin/notifications/send",
                            json={"title": "سلام", "body": "متن تست"},
                            headers=admin_h)
        check("send returns 202", r.status_code == 202,
              f"got {r.status_code} {r.data!r}")
        payload = r.get_json()
        check("send returns job_id", bool(payload.get("job_id")))
        check("send total is deduped count", payload.get("total") == 2,
              f"got {payload}")
        check("send status queued", payload.get("status") == "queued")
        check("send enqueues broadcast task",
              send_calls and send_calls[0]["name"] == "app.worker.send_push_broadcast",
              f"got {send_calls}")
        check("send enqueues on free queue",
              send_calls and send_calls[0]["queue"] == FREE_QUEUE,
              f"got {send_calls}")
        check("send task gets job_id + title + body",
              send_calls and send_calls[0]["args"][0] == payload["job_id"]
              and send_calls[0]["args"][1:] == ["سلام", "متن تست"],
              f"got {send_calls}")
        job_id = payload["job_id"]
        row = AppNotificationSend.query.filter_by(job_id=job_id).first()
        check("history row queued", row is not None and row.status == "queued")
        check("history row keeps title/body",
              row is not None and row.title == "سلام" and row.body == "متن تست")
        r = client.get("/api/v1/admin/notifications/" + job_id, headers=admin_h)
        check("status endpoint 200", r.status_code == 200,
              f"got {r.status_code}")
        check("status endpoint shows queued",
              r.get_json().get("status") == "queued")
        r = client.get("/api/v1/admin/notifications", headers=admin_h)
        check("list endpoint contains job",
              r.status_code == 200
              and any(x["job_id"] == job_id for x in r.get_json()),
              f"got {r.status_code} {r.data!r}")
        r = client.get("/api/v1/admin/notifications/nope", headers=admin_h)
        check("status unknown job 404", r.status_code == 404,
              f"got {r.status_code}")
        r = client.post("/api/v1/admin/notifications/send",
                        json={"title": "x"}, headers=admin_h)
        check("send missing body 400", r.status_code == 400,
              f"got {r.status_code}")

        # --- ۸) روت: FCM پیکربندی‌نشده → ۵۰۳، بدون ردیف و بدون صف ---
        before = AppNotificationSend.query.count()
        with mock.patch.object(
            fcm_svc, "ensure_configured",
            side_effect=fcm_svc.FcmNotConfigured("no key"),
        ), mock.patch.object(celery_app, "send_task", _fake_send_task):
            n_calls = len(send_calls)
            r = client.post("/api/v1/admin/notifications/send",
                            json={"title": "t", "body": "b"}, headers=admin_h)
        check("unconfigured 503", r.status_code == 503,
              f"got {r.status_code} {r.data!r}")
        check("unconfigured creates no row",
              AppNotificationSend.query.count() == before)
        check("unconfigured enqueues nothing", len(send_calls) == n_calls)

        # --- ۹) روت: خطای صف → ۵۰۲ و ردیف failed ---
        def _boom_send_task(*a, **k):
            raise RuntimeError("broker down")

        with mock.patch.object(
            fcm_svc, "ensure_configured", return_value=None
        ), mock.patch.object(celery_app, "send_task", _boom_send_task):
            r = client.post("/api/v1/admin/notifications/send",
                            json={"title": "t", "body": "b"}, headers=admin_h)
        check("enqueue failure 502", r.status_code == 502,
              f"got {r.status_code} {r.data!r}")
        bad = AppNotificationSend.query.filter_by(
            title="t", status="failed").first()
        check("enqueue failure marks row failed",
              bad is not None and bad.error == "enqueue failed")

        # --- ۱۰) تسک: ارسال موفق + پاک‌سازی stale ---
        _add_token(3, "tok-stale", now)
        _add_token(4, "tok-keep", now)
        db.session.commit()
        job2 = "job-test-10"
        db.session.add(AppNotificationSend(
            job_id=job2, title="T", body="B", total=0, status="queued"))
        db.session.commit()
        seen_args = {}

        def _fake_multicast(tokens, title, body):
            seen_args["tokens"] = list(tokens)
            seen_args["title"] = title
            seen_args["body"] = body
            return {"sent": 3, "failed": 1, "total": 4,
                    "stale_tokens": ["tok-stale"]}

        with mock.patch("app.create_app", lambda *a, **k: app), mock.patch.object(
            fcm_svc, "send_push_multicast", _fake_multicast
        ):
            send_push_broadcast.run(job2, "T", "B")
        db.session.expire_all()
        row2 = AppNotificationSend.query.filter_by(job_id=job2).first()
        check("task done", row2.status == "done", f"got {row2.status}")
        check("task counts", (row2.sent, row2.failed, row2.total) == (3, 1, 4),
              f"got {(row2.sent, row2.failed, row2.total)}")
        check("task stale_removed 1", row2.stale_removed == 1,
              f"got {row2.stale_removed}")
        check("task deletes stale token",
              AppDeviceToken.query.filter_by(token="tok-stale").first() is None)
        check("task keeps other tokens",
              AppDeviceToken.query.filter_by(token="tok-keep").first() is not None)
        check("task sends deduped tokens",
              seen_args.get("tokens") == ["tok-keep", "tok-stale",
                                          "tok-new-u1", "tok-u2"],
              f"got {seen_args.get('tokens')}")
        check("task passes title/body",
              seen_args.get("title") == "T" and seen_args.get("body") == "B")
        check("task sets finished_at", row2.finished_at is not None)

        # --- ۱۱) تسک: شکست جزئی هم stale را پاک می‌کند ---
        _add_token(5, "tok-stale-2", now)
        db.session.commit()
        job3 = "job-test-11"
        db.session.add(AppNotificationSend(
            job_id=job3, title="T", body="B", total=0, status="queued"))
        db.session.commit()

        def _fake_partial(tokens, title, body):
            return {"sent": 1, "failed": 3, "total": 4,
                    "stale_tokens": ["tok-stale-2"]}

        with mock.patch("app.create_app", lambda *a, **k: app), mock.patch.object(
            fcm_svc, "send_push_multicast", _fake_partial
        ):
            send_push_broadcast.run(job3, "T", "B")
        db.session.expire_all()
        row3 = AppNotificationSend.query.filter_by(job_id=job3).first()
        check("partial task still done", row3.status == "done",
              f"got {row3.status}")
        check("partial task counts", (row3.sent, row3.failed) == (1, 3),
              f"got {(row3.sent, row3.failed)}")
        check("partial task still cleans stale",
              row3.stale_removed == 1
              and AppDeviceToken.query.filter_by(token="tok-stale-2").first() is None)

        # --- ۱۲) تسک: FCM پیکربندی‌نشده → failed، بدون حذف ---
        job4 = "job-test-12"
        db.session.add(AppNotificationSend(
            job_id=job4, title="T", body="B", total=0, status="queued"))
        db.session.commit()
        n_tokens_before = AppDeviceToken.query.count()

        def _raise_not_configured(tokens, title, body):
            raise fcm_svc.FcmNotConfigured("no key")

        with mock.patch("app.create_app", lambda *a, **k: app), mock.patch.object(
            fcm_svc, "send_push_multicast", _raise_not_configured
        ):
            send_push_broadcast.run(job4, "T", "B")
        db.session.expire_all()
        row4 = AppNotificationSend.query.filter_by(job_id=job4).first()
        check("not-configured task failed", row4.status == "failed",
              f"got {row4.status}")
        check("not-configured task error recorded",
              row4.error == "fcm_not_configured")
        check("not-configured task failed=total",
              row4.failed == row4.total and row4.total > 0,
              f"got {(row4.sent, row4.failed, row4.total)}")
        check("not-configured task deletes nothing",
              AppDeviceToken.query.count() == n_tokens_before)

        # --- ۱۳) تسک: ردیف نیست → بی‌صدا برمی‌گردد ---
        with mock.patch("app.create_app", lambda *a, **k: app):
            send_push_broadcast.run("job-missing", "T", "B")
        check("missing row no crash", True)

        # --- ۱۴) مسیریابی تسک: پیش‌فرض هم free است ---
        route = celery_app.conf.task_routes.get("app.worker.send_push_broadcast")
        check("broadcast task routed to free",
              route is not None and route.get("queue") == FREE_QUEUE,
              f"got {route}")

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
