"""ارسال پوش تک‌کاربره (۲۰۲۶-۱۲-۰۲):

حامد: «فقط به هر کاربری خواستم اعلان بفرستم». روت
POST /api/v1/admin/notifications/send حالا user_id اختیاری می‌گیرد:
با user_id فقط تازه‌ترین توکن همان کاربر فرستاده می‌شود، بدون
user_id همگانی است. شرط سخت: وقتی user_id هست، هیچ بازگشتی به
فهرست همه‌ی توکن‌ها نیست — اگر کاربر توکنی نداشته باشد، به هیچ‌کس
چیزی نمی‌رسد (total 0).

تست روی SQLite است و FCM با mock جایگزین شده؛ هیچ تماس واقعی، هیچ
ارسالی و هیچ فایلی ساخته یا پاک نمی‌شود.

اجرا:
    /tmp/chehre-test-venv/bin/python backend/tests/test_push_per_user.py
"""

import datetime
import os
import sys
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppDeviceToken, AppNotificationSend, AppUser  # noqa: E402
from app.services import fcm as fcm_svc  # noqa: E402
from app.worker import FREE_QUEUE, celery_app  # noqa: E402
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

        # کاربران تست: ۱۰۱ (دو توکن)، ۱۰۲ (یک توکن)، ۱۰۳ (بدون توکن).
        db.session.add(AppUser(id=101, mobile="09120000101"))
        db.session.add(AppUser(id=102, mobile="09120000102"))
        db.session.add(AppUser(id=103, mobile="09120000103"))
        _add_token(101, "tok-old-u101", now - datetime.timedelta(hours=2))
        _add_token(101, "tok-new-u101", now)
        _add_token(102, "tok-u102", now - datetime.timedelta(hours=1))
        db.session.commit()

        send_calls = []

        def _fake_send_task(name, args=None, queue=None):
            send_calls.append(
                {"name": name, "args": list(args or []), "queue": queue}
            )
            return mock.Mock(id="celery-task-id")

        # --- ۱) روت تک‌کاربره: ۲۰۲، total 1، ردیف target_user_id، صف ---
        with mock.patch.object(
            fcm_svc, "ensure_configured", return_value=None
        ), mock.patch.object(celery_app, "send_task", _fake_send_task):
            r = client.post(
                "/api/v1/admin/notifications/send",
                json={"title": "سلام", "body": "متن", "user_id": 101},
                headers=admin_h,
            )
        check("per-user returns 202", r.status_code == 202,
              f"got {r.status_code} {r.data!r}")
        payload = r.get_json()
        check("per-user total is 1 (newest token only)",
              payload.get("total") == 1, f"got {payload}")
        check("per-user status queued", payload.get("status") == "queued")
        job_id = payload.get("job_id")
        check("per-user returns job_id", bool(job_id))
        check(
            "per-user enqueues with user_id arg",
            send_calls
            and send_calls[-1]["args"][0] == job_id
            and send_calls[-1]["args"][1:] == ["سلام", "متن", 101],
            f"got {send_calls}",
        )
        check(
            "per-user enqueues on free queue",
            send_calls and send_calls[-1]["queue"] == FREE_QUEUE,
            f"got {send_calls}",
        )
        row = AppNotificationSend.query.filter_by(job_id=job_id).first()
        check(
            "history row stores target_user_id",
            row is not None and row.target_user_id == 101,
            f"got {row.target_user_id if row else None}",
        )
        r = client.get("/api/v1/admin/notifications/" + job_id,
                       headers=admin_h)
        check(
            "status shows target_user_id",
            r.status_code == 200
            and r.get_json().get("target_user_id") == 101,
            f"got {r.status_code} {r.data!r}",
        )

        # --- ۲) روت: کاربر ناشناس → ۴۰۴، بدون ردیف و بدون صف ---
        before_rows = AppNotificationSend.query.count()
        n_calls = len(send_calls)
        with mock.patch.object(
            fcm_svc, "ensure_configured", return_value=None
        ), mock.patch.object(celery_app, "send_task", _fake_send_task):
            r = client.post(
                "/api/v1/admin/notifications/send",
                json={"title": "t", "body": "b", "user_id": 999},
                headers=admin_h,
            )
        check("unknown user 404", r.status_code == 404,
              f"got {r.status_code} {r.data!r}")
        check("unknown user creates no row",
              AppNotificationSend.query.count() == before_rows)
        check("unknown user enqueues nothing", len(send_calls) == n_calls)

        # --- ۳) روت: کاربر بدون توکن → ۲۰۲، total 0، ردیف ساخته می‌شود ---
        with mock.patch.object(
            fcm_svc, "ensure_configured", return_value=None
        ), mock.patch.object(celery_app, "send_task", _fake_send_task):
            r = client.post(
                "/api/v1/admin/notifications/send",
                json={"title": "t", "body": "b", "user_id": 103},
                headers=admin_h,
            )
        check("no-token user returns 202", r.status_code == 202,
              f"got {r.status_code} {r.data!r}")
        payload3 = r.get_json()
        check("no-token user total 0", payload3.get("total") == 0,
              f"got {payload3}")
        row3 = AppNotificationSend.query.filter_by(
            job_id=payload3.get("job_id")).first()
        check(
            "no-token user row queued with target",
            row3 is not None
            and row3.status == "queued"
            and row3.target_user_id == 103,
            f"got {row3}",
        )

        # --- ۴) روت: user_id نامعتبر → ۴۰۰ ---
        for bad_uid in ["abc", 0, -5, True]:
            with mock.patch.object(
                fcm_svc, "ensure_configured", return_value=None
            ), mock.patch.object(celery_app, "send_task", _fake_send_task):
                r = client.post(
                    "/api/v1/admin/notifications/send",
                    json={"title": "t", "body": "b", "user_id": bad_uid},
                    headers=admin_h,
                )
            check(f"invalid user_id {bad_uid!r} 400",
                  r.status_code == 400, f"got {r.status_code} {r.data!r}")
        # رشته‌ی عددی هم قبول است (ادمین آن را عدد می‌فرستد، ولی امن باشد)
        with mock.patch.object(
            fcm_svc, "ensure_configured", return_value=None
        ), mock.patch.object(celery_app, "send_task", _fake_send_task):
            r = client.post(
                "/api/v1/admin/notifications/send",
                json={"title": "t", "body": "b", "user_id": "101"},
                headers=admin_h,
            )
        check("string user_id accepted", r.status_code == 202,
              f"got {r.status_code} {r.data!r}")

        # --- ۵) روت: همگانی (بدون user_id) هنوز target ندارد ---
        with mock.patch.object(
            fcm_svc, "ensure_configured", return_value=None
        ), mock.patch.object(celery_app, "send_task", _fake_send_task):
            r = client.post(
                "/api/v1/admin/notifications/send",
                json={"title": "همگانی", "body": "b"},
                headers=admin_h,
            )
        payload5 = r.get_json()
        row5 = AppNotificationSend.query.filter_by(
            job_id=payload5.get("job_id")).first()
        check(
            "broadcast row target is None",
            row5 is not None and row5.target_user_id is None,
            f"got {row5.target_user_id if row5 else None}",
        )
        check(
            "broadcast enqueues 3 args (no user_id)",
            send_calls and send_calls[-1]["args"][1:] == ["همگانی", "b"],
            f"got {send_calls}",
        )

        # --- ۶) تسک تک‌کاربره، اثبات محدوده‌ی سخت: فقط توکن تازه‌ی
        # همان کاربر به FCM می‌رسد، با اینکه توکن‌های کاربران دیگر هست ---
        job6 = "job-test-6"
        db.session.add(AppNotificationSend(
            job_id=job6, title="T", body="B", total=0, status="queued"))
        db.session.commit()
        seen = {}

        def _fake_multicast(tokens, title, body):
            seen["tokens"] = list(tokens)
            return {"sent": 1, "failed": 0, "total": 1, "stale_tokens": []}

        with mock.patch("app.create_app", lambda *a, **k: app), mock.patch.object(
            fcm_svc, "send_push_multicast", _fake_multicast
        ):
            send_push_broadcast.run(job6, "T", "B", 101)
        db.session.expire_all()
        check(
            "task sends ONLY selected user's newest token",
            seen.get("tokens") == ["tok-new-u101"],
            f"got {seen.get('tokens')}",
        )
        check(
            "task sends nothing of other users",
            all(t not in (seen.get("tokens") or [])
                for t in ("tok-u102", "tok-old-u101")),
        )
        row6 = AppNotificationSend.query.filter_by(job_id=job6).first()
        check("per-user task done", row6.status == "done",
              f"got {row6.status}")
        check("per-user task counts",
              (row6.sent, row6.failed, row6.total) == (1, 0, 1),
              f"got {(row6.sent, row6.failed, row6.total)}")

        # --- ۷) تسک تک‌کاربره: توکن stale همان کاربر پاک می‌شود،
        # توکن‌های کاربران دیگر دست نمی‌خورند ---
        _add_token(101, "tok-stale-u101", now + datetime.timedelta(hours=1))
        db.session.commit()
        job7 = "job-test-7"
        db.session.add(AppNotificationSend(
            job_id=job7, title="T", body="B", total=0, status="queued"))
        db.session.commit()

        def _fake_stale(tokens, title, body):
            return {"sent": 0, "failed": 1, "total": 1,
                    "stale_tokens": ["tok-stale-u101"]}

        with mock.patch("app.create_app", lambda *a, **k: app), mock.patch.object(
            fcm_svc, "send_push_multicast", _fake_stale
        ):
            send_push_broadcast.run(job7, "T", "B", 101)
        db.session.expire_all()
        check(
            "per-user task deletes own stale token",
            AppDeviceToken.query.filter_by(token="tok-stale-u101").first()
            is None,
        )
        check(
            "per-user task keeps other users tokens",
            AppDeviceToken.query.filter_by(token="tok-u102").first()
            is not None
            and AppDeviceToken.query.filter_by(token="tok-new-u101").first()
            is not None,
        )

        # --- ۸) تسک تک‌کاربره بدون توکن: done با total 0، به هیچ‌کس نمی‌رسد ---
        job8 = "job-test-8"
        db.session.add(AppNotificationSend(
            job_id=job8, title="T", body="B", total=0, status="queued"))
        db.session.commit()
        seen8 = {}

        def _fake_empty(tokens, title, body):
            seen8["tokens"] = list(tokens)
            return {"sent": 0, "failed": 0, "total": 0, "stale_tokens": []}

        with mock.patch("app.create_app", lambda *a, **k: app), mock.patch.object(
            fcm_svc, "send_push_multicast", _fake_empty
        ):
            send_push_broadcast.run(job8, "T", "B", 103)
        db.session.expire_all()
        check("no-token task sends to nobody",
              seen8.get("tokens") == [], f"got {seen8.get('tokens')}")
        row8 = AppNotificationSend.query.filter_by(job_id=job8).first()
        check("no-token task done with total 0",
              row8.status == "done" and row8.total == 0
              and row8.sent == 0 and row8.failed == 0,
              f"got {(row8.status, row8.total, row8.sent, row8.failed)}")

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
