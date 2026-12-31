"""گزاره‌ی تناسب سر و بدن در ابتدای پرامپت — دستور حامد ۲۰۲۶-۱۲-۳۱.

بعضی عکس‌های پولی سرشان از بدن بزرگ‌تر تولید می‌شد. راه‌حل: گزاره‌ی
قوی تناسب + قاب بازتر در ابتدای پرامپت همه‌ی دنیاهای واقع‌گرایانه و
عکس سفارشی، با استثنای دنیاهای استایل‌دار (انیمه/انیمیشن/کاریکاتور/
عروسکی/ترمیم عکس قدیمی) که سر بزرگ یا سبک خاص در آن‌ها عمدی است.

اجرا:
    python3 backend/tests/test_proportion_guard.py

بدون دیتابیس و بدون Redis؛ هیچ فایل واقعی کاربر دست نمی‌خورد.
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.worker import (  # noqa: E402
    PROPORTION_GUARD_PREFIX,
    apply_proportion_guard,
)

PASSED = 0
FAILED = 0


def check(name, cond):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  ok: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name}")


def world(id, category_id):
    return SimpleNamespace(id=id, category_id=category_id)


def main():
    p = "A man standing in a garden, full body."
    out = apply_proportion_guard(p, world=world(660, 18))
    check("realistic world gets guard at front",
          out.startswith(PROPORTION_GUARD_PREFIX) and out.endswith(p))
    check("guard says shoulders wider than head",
          "shoulders must be clearly wider than the head" in out)
    check("guard says frame wider / step back",
          "frame wider" in out and "step the camera back" in out)
    check("guard keeps intentional tight close-up",
          "intentional tight close-up" in out)
    check("guard is age-appropriate (child/baby safe)",
          "proportions for their age" in out)

    # استثناها: سبک عمدی نباید خراب شود
    check("anime category skipped",
          apply_proportion_guard(p, world=world(46, 13)) == p)
    check("animation category skipped",
          apply_proportion_guard(p, world=world(116, 20)) == p)
    check("caricature world 51 skipped",
          apply_proportion_guard(p, world=world(51, 2)) == p)
    check("anime world 2 skipped",
          apply_proportion_guard(p, world=world(2, 2)) == p)
    check("old-photo restore 508 skipped",
          apply_proportion_guard(p, world=world(508, 21)) == p)
    check("doll world 66 skipped",
          apply_proportion_guard(p, world=world(66, 14)) == p)

    # عکس سفارشی
    custom = "من در پاریس کنار برج ایفل"
    out = apply_proportion_guard(custom, custom_text=custom)
    check("custom prompt gets guard at front",
          out.startswith(PROPORTION_GUARD_PREFIX) and out.endswith(custom))
    caricature = "از من یک کاریکاتور بساز با سر بزرگ"
    check("custom caricature request skipped",
          apply_proportion_guard(caricature, custom_text=caricature)
          == caricature)
    # گزاره‌ی الحاقی خود سیستم («no caricature») نباید باعث رد شدن شود:
    # سنجش سبک فقط روی متن خود کاربر است.
    appended = custom + " keep natural proportions, no caricature."
    check("system suffix does not trigger skip",
          apply_proportion_guard(appended, custom_text=custom)
          .startswith(PROPORTION_GUARD_PREFIX))

    check("empty prompt untouched", apply_proportion_guard("") == "")
    check("None prompt untouched", apply_proportion_guard(None) is None)
    once = apply_proportion_guard(p, world=world(660, 18))
    check("idempotent (no double prefix)",
          apply_proportion_guard(once, world=world(660, 18)) == once)

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
