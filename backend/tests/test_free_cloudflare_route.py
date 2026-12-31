"""مسیر تولید رایگان Cloudflare: مستقیم / اروپا / مستقیم سپس اروپا.

اجرا: python3 backend/tests/test_free_cloudflare_route.py
بدون شبکه: _edit_via_cloudflare و خواندن تنظیم mock هستند.
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import requests  # noqa: E402

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "chehre_image_svc",
    os.path.join(os.path.dirname(__file__), "..", "app", "services",
                 "image.py"),
)
image_svc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(image_svc)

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


MODEL = SimpleNamespace(provider_type="cloudflare_workers_ai",
                        config_json={}, base_url="",
                        provider_model_name="flux", name="flux")
CALLS = []
BEHAVIOR = {}


def fake_edit(model_row, image_path, prompt, timeout=None,
              via_europe_proxy=False):
    CALLS.append((via_europe_proxy, timeout))
    action = BEHAVIOR.get(via_europe_proxy, "ok")
    if action == "conn":
        raise requests.ConnectionError("direct route down")
    if action == "quota":
        raise RuntimeError("provider http 429: quota")
    return {"b64_json": "x"}


image_svc._edit_via_cloudflare = fake_edit


def run(route, free=True, timeout=60):
    CALLS.clear()
    image_svc._free_cloudflare_route = lambda: route
    return image_svc.edit_image(
        MODEL, "in.jpg", "p", timeout=timeout, free_generation=free
    )


BEHAVIOR = {}
run("direct")
check("direct: only own server", CALLS == [(False, 60)], str(CALLS))
run("europe")
check("europe: only europe host", CALLS == [(True, 60)], str(CALLS))
run("direct_then_europe")
check("direct ok: europe not tried, capped 30s",
      CALLS == [(False, 30)], str(CALLS))

BEHAVIOR = {False: "conn"}
run("direct_then_europe")
check("direct conn error -> europe fallback",
      [c[0] for c in CALLS] == [False, True], str(CALLS))
check("europe gets remaining budget",
      CALLS[1][1] is not None and 0 < CALLS[1][1] <= 60, str(CALLS))

BEHAVIOR = {False: "quota"}
try:
    run("direct_then_europe")
    check("quota does not retry europe", False, "no exception")
except RuntimeError:
    check("quota does not retry europe",
          [c[0] for c in CALLS] == [False], str(CALLS))

BEHAVIOR = {}
run("europe", free=False)
check("paid cloudflare untouched (direct as before)",
      CALLS == [(False, 60)], str(CALLS))

# اعتبارسنجی تنظیم و UI ادمین در سورس
root = os.path.join(os.path.dirname(__file__), "..", "app")
routes_src = open(os.path.join(root, "routes.py"), encoding="utf-8").read()
admin_src = open(
    os.path.join(root, "static", "admin.html"), encoding="utf-8"
).read()
check("routes validates free_cloudflare_route",
      '"free_cloudflare_route"' in routes_src
      and "direct_then_europe" in routes_src)
check("admin select with clear labels",
      'id="free-route"' in admin_src
      and "سرور خودمان (مستقیم)" in admin_src
      and "هاست اروپا" in admin_src
      and "سرور خودمان، اگر خطا داد هاست اروپا" in admin_src)
check("admin loads and saves setting",
      "gm.free_cloudflare_route" in admin_src
      and "key: 'free_cloudflare_route'" in admin_src)

print(f"\n{PASSED} passed, {FAILED} failed")
sys.exit(1 if FAILED else 0)
