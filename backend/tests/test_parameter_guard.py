"""گزاره‌ی پارامترهای ورودی در اول و آخر پرامپت — دستور حامد ۲۰۲۷-۰۱-۰۱.

بررسی ۶۵۱ دنیای فعال: تعداد نفرات/منع نفر اضافه در ۲۲۴ دنیا کامل
نبود و تک‌نفره‌ی صریح فقط در ۳۲ دنیا بود؛ نمونه‌ی پل چوبی پاییزی
(۵۹۸) با ورودی یک نفر، به خاطر لباس زن+مرد+کودک سه نفر تولید کرد.
عکس سفارشی هم تعداد/جنسیت/حجاب/عینک خودکار نداشت. راه‌حل: گزاره‌ی
قوی یکسان در ورکر برای همه‌ی تولیدهای دارای عکس ورودی، با استثنای
همراه/جمعیت/تکثیر طراحی‌شده و درخواست صریح کاربر.

اجرا:
    python3 backend/tests/test_parameter_guard.py

بدون دیتابیس و بدون Redis؛ هیچ فایل واقعی کاربر دست نمی‌خورد.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.worker import (  # noqa: E402
    PARAMETER_GUARD_PREFIX,
    PARAMETER_GUARD_SUFFIX,
    apply_parameter_guard,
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


def main():
    # نمونه‌ی واقعی دنیای ۵۹۸ پل چوبی پاییزی (خلاصه‌ی پرامپت زنده)
    p598 = (
        "Create a natural photorealistic autumn portrait of exactly "
        "the same number of people as in the input photo standing on "
        "a wooden bridge. Do not add or remove any person. A woman "
        "wears a brown autumn coat; a man wears a brown coat and "
        "scarf; a child wears an age-appropriate autumn outfit."
    )
    out = apply_parameter_guard(apply_proportion_guard(p598))
    check("guard wraps prompt front and back",
          out.startswith(PARAMETER_GUARD_PREFIX)
          and out.endswith(PARAMETER_GUARD_SUFFIX)
          and p598 in out)
    check("exact count of distinct input people",
          "exactly those same people, each exactly once" in out)
    check("single input person stays alone",
          "exactly ONE person" in out
          and "exactly that one person alone" in out)
    check("no partner/family/friend/guest/background added",
          "do not add a partner, spouse, parent, child, family "
          "member, friend, guest, companion or background person"
          in out)
    check("clothing alternatives are conditional, not people",
          "CONDITIONAL ALTERNATIVES" in out
          and "never mean that such a person exists" in out)
    check("dress only actual people by own age/gender",
          "Dress only the actual input people" in out)
    check("exact face identity, no mix/beautify",
          "exact facial identity" in out
          and "do not mix, swap, blend or merge faces" in out)
    check("age and gender preserved",
          "skin tone, age and gender" in out)
    check("hijab both ways, religious exception",
          "if a person wears it, keep it; if a person does not "
          "wear it, do not add it" in out
          and "explicitly requires religious head covering" in out)
    check("no sunglasses unless input/designed/requested",
          "no sunglasses, unless sunglasses are in the input photo"
          in out)
    check("input only for face and identity",
          "only for face and identity" in out)
    check("designed companion/crowd/duplication exception kept",
          "EXPLICITLY designed in the scene prompt" in out
          and "anonymous background crowd" in out
          and "duplicated version of the same person" in out)
    check("custom explicit extra-people request kept",
          "EXPLICITLY requests in a custom prompt" in out)
    check("restoration keeps original clothing/composition",
          "scene is a restoration" in out)
    check("designed animals unaffected",
          "Designed animals and objects are not people" in out)
    check("final recount check at end",
          "FINAL CHECK before generating: recount the people" in out)
    check("proportion guard still present inside",
          "CRITICAL proportion and framing rule" in out)

    # عکس سفارشی با عکس: همان گزاره روی متن کاربر می‌نشیند
    custom = "من کنار خانواده‌ام در جشن تولد"
    out = apply_parameter_guard(custom)
    check("custom prompt gets guard",
          out.startswith(PARAMETER_GUARD_PREFIX) and custom in out)

    check("empty prompt untouched", apply_parameter_guard("") == "")
    check("None prompt untouched", apply_parameter_guard(None) is None)
    once = apply_parameter_guard(p598)
    check("idempotent (no double guard)",
          apply_parameter_guard(once) == once)

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
