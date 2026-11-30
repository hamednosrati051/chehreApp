# Deploy runbook — atomic credit_coins (Git 5fc4308)

Git is DONE and verified (commit `5fc4308`, tree blobs match local files).
Server deploy is PENDING — SSH from this VM is blocked (key auth denied for
root/ubuntu; root password is Hamed's, not available to the agent).

## Files (already in Git main)
- `backend/app/services/coins.py` — credit_coins now DB-side increment
- `backend/tests/test_credit_coins_atomic.py` — 22 checks, new

## Pre-deploy snapshot (on server, BEFORE touching anything)
```bash
ssh root@171.22.25.152
mysql chehreApp -e "SELECT balance FROM app_coin_balances WHERE user_id=330;"
mysql chehreApp -e "SELECT COUNT(*), COALESCE(SUM(delta),0) FROM app_coin_ledger WHERE user_id=330;"
mysql chehreApp -e "SELECT COUNT(*) FROM app_coin_ledger;"
date -u +"window start: %Y-%m-%d %H:%M:%S UTC"
find /opt/new-app/backend/app/static/uploads -type f | wc -l
ls /opt/new-app/backend/app/static/uploads | wc -l   # same count, second form
```
Expected pre-deploy values (from the task): user 330 balance 20, ledger rows 31, sum 30.
Record the actual numbers; they must be IDENTICAL after the deploy.

## Deploy (Git first — already done; do NOT re-push)
```bash
# 1. Watchdog OFF
touch /opt/nourai/watchdog.disabled
# 2. scp — ONE file per call (multi-source scp to different destinations fails)
scp /local/path/backend/app/services/coins.py root@171.22.25.152:/opt/new-app/backend/app/services/coins.py
scp /local/path/backend/tests/test_credit_coins_atomic.py root@171.22.25.152:/opt/new-app/backend/tests/test_credit_coins_atomic.py
# 3. md5-verify (local vs server must match)
md5sum backend/app/services/coins.py backend/tests/test_credit_coins_atomic.py
ssh root@171.22.25.152 'md5sum /opt/new-app/backend/app/services/coins.py /opt/new-app/backend/tests/test_credit_coins_atomic.py'
# 4. Restart both services
systemctl restart newapp-api newapp-worker
systemctl is-active newapp-api newapp-worker
# 5. Watchdog back ON
rm /opt/nourai/watchdog.disabled
```

## Post-deploy verification (on server)
```bash
curl -s -w "health HTTP %{http_code}\n" https://chehre.inourai.ir/health
curl -s -o /dev/null -w "worlds HTTP %{http_code}\n" https://chehre.inourai.ir/api/v1/worlds
mysql chehreApp -e "SELECT balance FROM app_coin_balances WHERE user_id=330;"   # must still be 20
mysql chehreApp -e "SELECT COUNT(*), COALESCE(SUM(delta),0) FROM app_coin_ledger WHERE user_id=330;"  # must still be 31 / 30
mysql chehreApp -e "SELECT COUNT(*) FROM app_coin_ledger WHERE created_at >= '<window start UTC>';"  # must be 0
find /opt/new-app/backend/app/static/uploads -type f | wc -l   # must equal pre-deploy count
cd /opt/new-app/backend
for f in tests/test_*.py; do [ "$f" = "tests/test_v18.py" ] && continue; /opt/new-app/venv/bin/python "$f" 2>&1 | tail -1; done
```

## NEVER
- Run `tests/test_v18.py` on the server (deletes from the real uploads dir).
- Touch `static/uploads` or re-enable any orphan-cleanup cron (removed, stays removed).
- Touch user 330's balance (the +10 extra stays — no correction ordered).
- Change any pack, gateway flag, or admin setting.

## Tests already green locally (this VM, throwaway venv /tmp/chehre-test-venv)
286 passed, 0 failed across all tests except test_v18.py (excluded):
admin_three_fixes 21, cloudflare_quotas 5, credit_coins_atomic 22 (new),
dead_image_filter 21, myket_verify 17, refund_idempotency 43,
soft_delete_purchases 36, v14_in_gallery 14, v16 39, v17 68.
Old-code check: the new test fails 2 checks against the pre-fix function
(both concurrent credits land: got 30 instead of 40; 45 instead of 35) —
it genuinely catches the bug.
