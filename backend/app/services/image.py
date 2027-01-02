"""تصویر: OpenAI-compatible (مثل Sunburst از AvalAI) + ویرایش Gemini
از راه چت (provider_type=chat_image_edit_gemini).

مشخصات مدل (base_url، کلید، نام مدل) از ردیف app_models می‌آید —
یعنی از بخش «مدل‌ها»ی زیرشاخه‌ی ادمین خود اپ، نه از نورا.
"""

import requests


def _image_paths(image_path):
    """مسیر(های) عکس ورودی: تک‌عکس رشته است، چندعکسی فهرست (v25)."""
    if not image_path:
        return []
    if isinstance(image_path, (list, tuple)):
        return [p for p in image_path if p]
    return [image_path]


def _model_creds(model_row):
    """مشخصات اتصال مدل، مثل نورا: اول ‎__provider__‎، بعد fallback قدیمی.

    (ردیف‌های قدیمی کلید را تخت در config_json و base_url را در ستون
    دارند؛ هر دو هنوز خوانده می‌شوند تا مهاجرت بی‌خطر باشد.)
    """
    cfg = model_row.config_json or {}
    prov = cfg.get("__provider__") or {}
    api_key = prov.get("api_key") or cfg.get("api_key") or ""
    base_url = (prov.get("base_url") or model_row.base_url or "https://api.avalai.ir/v1").rstrip("/")
    model_name = model_row.provider_model_name or model_row.name
    return api_key, base_url, model_name


def _parse_image_result(resp, what="image-edit"):
    """پاسخ /images/edits یا /images/generations — شکل هر دو یکی است."""
    if resp.status_code >= 400:
        # قبلاً raise_for_status بدنه‌ی پاسخ را دور می‌انداخت و اپ فقط
        # «Client Error» نشان می‌داد؛ حالا پیام واقعی provider در
        # error_message نسل ذخیره می‌شود تا دلیل ۴۰۰ معلوم باشد.
        raise RuntimeError(f"provider http {resp.status_code}: {resp.text[:500]}")
    payload = resp.json()
    item = (payload.get("data") or [{}])[0]
    result = {}
    if item.get("url"):
        result["url"] = item["url"]
    if item.get("b64_json"):
        # worker آن را در فضای ذخیره‌سازی خود اپ آپلود و URL می‌کند.
        result["b64_json"] = item["b64_json"]
    if not result:
        raise RuntimeError(f"unexpected {what} response")
    # usage (اگر provider برگرداند) برای لاگ هزینه‌ی واقعی در worker.
    if payload.get("usage"):
        result["usage"] = payload["usage"]
    return result


def _call(model_row, files, data, timeout=None):
    api_key, base_url, _ = _model_creds(model_row)
    resp = requests.post(
        f"{base_url}/images/edits",
        headers={"Authorization": f"Bearer {api_key}"},
        data=data,
        timeout=timeout or 300,
    )
    return _parse_image_result(resp, "image-edit")


def _parse_chat_image_result(payload, what="chat image-edit"):
    """خروجی تصویر از پاسخ chat/completions (مدل‌های Gemini) — شکل
    خروجی مثل _call است تا worker بدون تغییر کار کند."""
    message = (payload.get("choices") or [{}])[0].get("message") or {}
    images = message.get("images") or []
    url = ""
    if images:
        url = (images[0].get("image_url") or {}).get("url") or ""
    if not url:
        raise RuntimeError(f"unexpected {what} response")
    result = {}
    if url.startswith("data:"):
        b64 = url.split(",", 1)[1] if "," in url else ""
        if not b64:
            raise RuntimeError(f"unexpected {what} response")
        result["b64_json"] = b64
    else:
        result["url"] = url
    if payload.get("usage"):
        result["usage"] = payload["usage"]
    return result


def _edit_via_chat(model_row, image_path, prompt, timeout=None):
    """ویرایش با مدل‌های Gemini از راه v1/chat/completions (مثل نورا).

    پیام چندرسانه‌ای: متن پرامپت + عکس ورودی (base64)؛ خروجی در
    choices[0].message.images[0].image_url.url برمی‌گردد (data URL).
    شکل خروجی مثل _call است تا worker بدون تغییر کار کند.
    """
    import base64

    api_key, base_url, model_name = _model_creds(model_row)
    content = [{"type": "text", "text": prompt}]
    for path in _image_paths(image_path):
        image_b64 = base64.b64encode(_resized_jpeg_bytes(path)).decode("ascii")
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
            }
        )
    resp = requests.post(
        f"{base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model_name,
            "messages": [{"role": "user", "content": content}],
            "modalities": ["image", "text"],
        },
        timeout=timeout or 300,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"provider http {resp.status_code}: {resp.text[:500]}")
    payload = resp.json()
    return _parse_chat_image_result(payload, "chat image-edit")


def _generate_via_chat(model_row, prompt, timeout=None):
    """تولید متنی با مدل‌های Gemini از راه v1/chat/completions (متن تنها)."""
    api_key, base_url, model_name = _model_creds(model_row)
    resp = requests.post(
        f"{base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model_name,
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "text", "text": prompt}],
                }
            ],
            "modalities": ["image", "text"],
        },
        timeout=timeout or 300,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"provider http {resp.status_code}: {resp.text[:500]}")
    payload = resp.json()
    return _parse_chat_image_result(payload, "chat image-generate")


_EUROPE_PROXY_URL = "https://proxy.inourai.ir/proxy.php"

# مسیر تولید رایگان Cloudflare (تنظیم ادمین، ۲۰۲۷-۰۱-۰۱):
# direct = سرور خودمان، europe = هاست اروپا،
# direct_then_europe = سرور خودمان و اگر خطای مسیر داد هاست اروپا.
# نبودن تنظیم = رفتار قبلی (اروپا) تا نصب/برگشت بی‌خطر باشد.
FREE_CLOUDFLARE_ROUTE_KEY = "free_cloudflare_route"
FREE_CLOUDFLARE_ROUTES = ("direct", "europe", "direct_then_europe")


def _free_cloudflare_route():
    try:
        from ..models import AppSetting

        row = AppSetting.query.get(FREE_CLOUDFLARE_ROUTE_KEY)
        value = str(row.value).strip().lower() if row else ""
    except Exception:
        return "europe"
    return value if value in FREE_CLOUDFLARE_ROUTES else "europe"


def _edit_via_cloudflare(
    model_row, image_path, prompt, timeout=None, via_europe_proxy=False
):
    """ویرایش با Cloudflare Workers AI (FLUX.2 Klein 4B).

    ورودی باید کوچک‌تر از 512×512 باشد، پس سلفی اول کوچک می‌شود؛
    پاسخ JSON با تصویر base64 است (نه بایت خام)؛ خروجی مثل _call به
    شکل b64_json برمی‌گردد تا worker بدون تغییر کار کند.
    """
    import base64
    import io

    from PIL import Image

    api_key, base_url, model_name = _model_creds(model_row)
    paths = _image_paths(image_path)[:4]

    def _small(path):
        with Image.open(path) as im:
            im = im.convert("RGB")
            w, h = im.size
            scale = min(1.0, 512 / max(w, h))
            if scale < 1.0:
                im = im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90)
            return buf.getvalue()

    files = {
        f"input_image_{i}": (f"input{i}.jpg", _small(path), "image/jpeg")
        for i, path in enumerate(paths)
    }
    url = f"{base_url}/{model_name}"
    headers = {"Authorization": f"Bearer {api_key}"}
    if via_europe_proxy:
        # فقط تولید رایگان Cloudflare از هاست اروپا می‌رود (مسیر مستقیم
        # ایران به مدل تصویری Cloudflare از ۲۰۲۶-۱۲-۲۷ قطع می‌شود).
        # پروکسی فقط همین endpoint را عبور می‌دهد؛ توکن در هدر می‌ماند.
        import re

        match = re.search(r"/accounts/([a-f0-9]{32})/", base_url, re.I)
        if not match:
            raise RuntimeError("cloudflare account id not found in base_url")
        url = f"{_EUROPE_PROXY_URL}?cf=1&account={match.group(1).lower()}"
        headers["X-Proxy-Authorization"] = f"Bearer {api_key}"
    if len(paths) > 1:
        cf_prompt = (
            f"Use images 0 to {len(paths) - 1} as the people, each"
            " person from their own image. " + prompt
        )
    else:
        cf_prompt = "Use image 0 as the person. " + prompt
    resp = requests.post(
        url,
        headers=headers,
        files=files,
        data={"prompt": cf_prompt},
        timeout=timeout or 300,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"provider http {resp.status_code}: {resp.text[:500]}")
    ctype = resp.headers.get("content-type") or ""
    if ctype.startswith("image/"):
        return {"b64_json": base64.b64encode(resp.content).decode("ascii")}
    payload = resp.json()
    b64 = (payload.get("result") or {}).get("image")
    if not b64:
        raise RuntimeError("unexpected cloudflare image response")
    return {"b64_json": b64}


def _banana(model_row, prompt, image_path=None, timeout=None):
    """BananaAI (api.bananaai.ir): async JSON API, poll task.

    Edit takes image_urls (data URL works); generation prompt only.
    1K square = 2.9 credits. Only successful output is charged.
    """
    import base64
    import time

    api_key, base_url, model_name = _model_creds(model_row)
    headers = {"Authorization": f"Bearer {api_key}",
               "Content-Type": "application/json"}
    body = {"model": model_name, "prompt": prompt,
            "image_size": "1:1", "resolution": "1K"}
    paths = _image_paths(image_path)
    if paths:
        # ورودی‌ها را کوچک کن: سلفی بزرگ به‌صورت data URL رد می‌شود.
        # چندعکسی (v25) همه‌ی عکس‌ها در image_urls می‌روند.
        body["image_urls"] = [
            "data:image/jpeg;base64,"
            + base64.b64encode(_resized_jpeg_bytes(p)).decode("ascii")
            for p in paths
        ]
        path = "/images/edits"
    else:
        path = "/images/generations"
    resp = requests.post(f"{base_url}{path}", headers=headers, json=body,
                         timeout=60)
    if len(paths) > 1 and resp.status_code in (400, 422):
        # اگر Banana چندعکس را نپذیرفت، فالبک خراب نشود: یک بار با
        # عکس اول دوباره امتحان می‌شود (به‌جای شکست کل نسل).
        body["image_urls"] = body["image_urls"][:1]
        resp = requests.post(f"{base_url}{path}", headers=headers, json=body,
                             timeout=60)
    if resp.status_code >= 400:
        raise RuntimeError(f"provider http {resp.status_code}: {resp.text[:500]}")
    task_id = resp.json().get("id")
    if not task_id:
        raise RuntimeError("unexpected banana response")
    deadline = time.time() + (timeout or 300)
    while time.time() < deadline:
        time.sleep(5)
        r = requests.get(f"{base_url}/tasks/{task_id}", headers=headers,
                         timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"provider http {r.status_code}: {r.text[:500]}")
        payload = r.json()
        if payload.get("status") == "completed":
            images = payload.get("images") or []
            if images:
                return {"url": images[0]}
            raise RuntimeError("unexpected banana response")
        if payload.get("status") == "failed":
            raise RuntimeError(f"banana failed: {payload.get('error')}")
    raise RuntimeError("banana timeout")

def _resized_jpeg_bytes(image_path, max_side=1024):
    """عکس ورودی را به حداکثر ۱۰۲۴ پیکسل می‌رساند (همه مدل‌های پولی،
    ۲۰۲۶-۱۲-۱۷): ارسال سریع‌تر، خطای کمتر، هزینه ورودی کمتر."""
    import io

    from PIL import Image, ImageOps

    with Image.open(image_path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()

def _app_config_value(key, env_key, default=""):
    """مقدار کانفیگ Flask اگر داخل app context هستیم، وگرنه env."""
    import os

    try:
        from flask import current_app, has_app_context

        if has_app_context():
            value = current_app.config.get(key)
            if value:
                return value
    except Exception:
        pass
    return os.environ.get(env_key) or default


def _provider_input_secret():
    secret = _app_config_value("SECRET_KEY", "APP_SECRET_KEY")
    if not secret or secret == "dev-only-change-me":
        # لینک عکس کاربر بدون امضای واقعی هرگز ساخته نمی‌شود؛ خطا یعنی
        # worker سراغ مدل جایگزین (Banana) می‌رود.
        raise RuntimeError("provider input signing secret is not configured")
    return str(secret).encode("utf-8")


def make_provider_input_token(filename, ttl_seconds=600):
    """توکن کوتاه‌عمر و امضاشده برای فایل موقت ورودی provider.

    فقط نام فایل موقت داخل توکن است، نه مسیر کامل و نه شناسه کاربر.
    routes همین توکن را بررسی و فایل را فقط از tempdir سرو می‌کند.
    """
    import base64
    import hashlib
    import hmac
    import json
    import time

    payload = {"f": filename, "exp": int(time.time()) + int(ttl_seconds)}
    body = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    sig = hmac.new(
        _provider_input_secret(), body.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return f"{body}.{sig}"


def verify_provider_input_token(token):
    """نام فایل موقت معتبر را برمی‌گرداند؛ توکن خراب/منقضی None."""
    import base64
    import hashlib
    import hmac
    import json
    import re
    import time

    try:
        body, sig = str(token or "").split(".", 1)
        expected = hmac.new(
            _provider_input_secret(), body.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        padded = body + "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        filename = payload.get("f") or ""
        if int(payload.get("exp") or 0) < int(time.time()):
            return None
        if not re.fullmatch(
            r"chehre-provider-input-[A-Za-z0-9_-]+\.jpg", filename
        ):
            return None
        return filename
    except Exception:
        return None


def _is_cheapestimagen(model_row):
    if (model_row.provider_type or "") == "cheapestimagen":
        return True
    _, base_url, _ = _model_creds(model_row)
    from urllib.parse import urlparse

    return (urlparse(base_url).hostname or "") == "api.cheapestimagen.com"


def _model_proxy_url(model_row):
    """آدرس پروکسی دانلود خروجیِ همین مدل (تنظیم ادمین، روی خود مدل).

    خالی یعنی دانلود مستقیم مثل قبل؛ هیچ آدرسی در کد هاردکد نیست.
    """
    cfg = model_row.config_json or {}
    prov = cfg.get("__provider__") or {}
    return str(prov.get("proxy_url") or "").strip()


def _proxied_output_url(url, proxy_url):
    """اگر برای مدل پروکسی تنظیم شده، آدرس دانلود را از آن مسیر بساز.

    فقط خروجی‌های img.cheapestimagen.com پروکسی می‌شوند و فقط مسیر
    عکس به پروکسی داده می‌شود (proxy.php?path=/g/<id>/0.jpg)؛ هر
    آدرس دیگری مستقیم دانلود می‌شود.
    """
    if not proxy_url:
        return url
    from urllib.parse import quote, urlparse

    parsed = urlparse(url)
    if (parsed.hostname or "") != "img.cheapestimagen.com":
        return url
    proxy = urlparse(proxy_url)
    if proxy.scheme != "https" or not proxy.hostname:
        raise RuntimeError("cheapestimagen proxy_url is not a valid https url")
    sep = "&" if "?" in proxy_url else "?"
    return f"{proxy_url}{sep}path={quote(parsed.path, safe='/')}"


def _download_provider_output(url, proxy_url=""):
    """خروجی provider را همین‌جا دانلود و b64 برمی‌گرداند.

    دانلود عمومی worker فقط ۳۰ ثانیه مهلت دارد و CDN این provider از
    سرور ایران کند است؛ دانلود این‌جا مهلت خواندن ۶۰ ثانیه‌ای دارد و
    شکستش خطا می‌دهد تا worker سراغ fallback Banana برود، به‌جای
    اینکه نسل بعد از موفقیت provider در دانلود خروجی بمیرد.
    """
    import base64

    download_url = _proxied_output_url(url, proxy_url)
    try:
        with requests.get(download_url, stream=True, timeout=(10, 60)) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"cheapestimagen output http {resp.status_code}"
                )
            chunks = []
            total = 0
            for chunk in resp.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                total += len(chunk)
                if total > 20 * 1024 * 1024:
                    raise RuntimeError("cheapestimagen output too large")
                chunks.append(chunk)
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(
            f"cheapestimagen output download failed: {exc}"
        ) from exc
    if not chunks:
        raise RuntimeError("cheapestimagen output download failed: empty")
    return {"b64_json": base64.b64encode(b"".join(chunks)).decode("ascii")}


def _cheapestimagen(model_row, prompt, image_path=None, timeout=None):
    """Cheapest Imagen: async JSON + polling.

    آپلود multipart از سرور ایران قطع می‌شود، پس برای ویرایش یک کپی
    کوچک‌شده (حداکثر ۱۰۲۴) در tempdir ساخته و فقط با لینک امضاشده و
    کوتاه‌عمر به provider داده می‌شود؛ فایل بلافاصله بعد از پایان کار
    حذف می‌شود و لینک اصلی/دائمی عکس کاربر هرگز ارسال نمی‌شود.
    مهلت تسک همان timeout ورکر است (پیش‌فرض ۱۵۰؛ چندعکسی v25 تا
    ۱۹۵) تا اگر این مدل هنگ کرد، fallback Banana قبل از سقف ۲۵۰
    ثانیه‌ای سویپر فرصت داشته باشد.
    """
    import os
    import tempfile
    import time
    import uuid

    api_key, base_url, model_name = _model_creds(model_row)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Idempotency-Key": uuid.uuid4().hex,
    }
    body = {
        "model": model_name,
        "prompt": prompt,
        "size": "1024x1024",
        # PNG خروجی چند مگابایت است و CDN provider از سرور ایران کند
        # دانلود می‌شود (تست ۲۰۲۶-۱۲-۲۱: timeout و شکست نسل)؛ JPEG
        # فشرده همان کیفیت بصری را با حجم بسیار کمتر می‌دهد.
        "output_format": "jpeg",
        "output_compression": 85,
        "async": True,
        "response_format": "url",
    }
    tmp_paths = []
    try:
        paths = _image_paths(image_path)
        if paths:
            public_base = _app_config_value(
                "PUBLIC_BASE",
                "APP_PUBLIC_BASE",
                "https://chehre.inourai.ir",
            ).rstrip("/")
            if not public_base.startswith("https://"):
                public_base = "https://chehre.inourai.ir"
            body["images"] = []
            for one_path in paths:
                raw = _resized_jpeg_bytes(one_path)
                tmp = tempfile.NamedTemporaryFile(
                    delete=False,
                    prefix="chehre-provider-input-",
                    suffix=".jpg",
                )
                try:
                    tmp.write(raw)
                finally:
                    tmp.close()
                tmp_paths.append(tmp.name)
                os.chmod(tmp.name, 0o600)
                token = make_provider_input_token(os.path.basename(tmp.name))
                body["images"].append(
                    {
                        "image_url": (
                            f"{public_base}/api/v1/provider-input/{token}"
                        )
                    }
                )
            path = "/images/edits"
        else:
            path = "/images/generations"

        deadline = time.time() + int(timeout or 150)
        resp = requests.post(
            f"{base_url}{path}", headers=headers, json=body, timeout=60
        )
        if resp.status_code >= 400:
            raise RuntimeError(
                f"provider http {resp.status_code}: {resp.text[:500]}"
            )
        payload = resp.json()
        # اگر provider برخلاف async نتیجه را همان‌جا داد، همان را بگیر.
        if payload.get("data"):
            item = (payload.get("data") or [{}])[0]
            if item.get("url"):
                return _download_provider_output(
                    item["url"], _model_proxy_url(model_row)
                )
        task_id = payload.get("id")
        if not task_id:
            raise RuntimeError("unexpected cheapestimagen response")

        while time.time() < deadline:
            time.sleep(3)
            r = requests.get(
                f"{base_url}/images/tasks/{task_id}",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=30,
            )
            if r.status_code >= 400:
                raise RuntimeError(
                    f"provider http {r.status_code}: {r.text[:500]}"
                )
            task = r.json()
            status = task.get("status")
            if status == "succeeded":
                result = task.get("result") or {}
                item = (result.get("data") or [{}])[0]
                if item.get("url"):
                    return _download_provider_output(
                        item["url"], _model_proxy_url(model_row)
                    )
                raise RuntimeError("unexpected cheapestimagen result")
            if status == "failed":
                error = task.get("error") or {}
                if isinstance(error, dict):
                    message = error.get("message") or error.get("code") or error
                else:
                    message = error
                raise RuntimeError(f"cheapestimagen failed: {message}"[:500])
        raise RuntimeError("cheapestimagen timeout")
    finally:
        for tmp_path in tmp_paths:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

def _async_generation(model_row, prompt, image_path=None, timeout=None):
    """Async generation (مثل متیس در نورا): ساخت تسک، پول، دانلود خروجی.

    POST {base_url}/api/v2/generate با
    {"model": {"name": vendor, "model": name}, "operation": "Imagine",
     "args": {"prompt": ..., "image_input": url}}
    و GET {base_url}/api/v2/generate/{id} تا COMPLETED.
    نام مدل provider به شکل vendor/model است (google/nano-banana-2).
    برای ویرایش، عکس ورودی اول در {base_url}/api/v1/storage آپلود
    می‌شود و آدرسش image_input می‌شود — دقیقاً مثل نورا.
    خروجی همین‌جا دانلود و b64_json برمی‌گردد تا worker بدون تغییر
    کار کند و لینک موقت provider به کاربر نرسد.
    """
    import base64
    import time

    api_key, base_url, model_name = _model_creds(model_row)
    if "/" not in (model_name or ""):
        raise RuntimeError(
            "async_generation provider_model_name must be vendor/model"
        )
    vendor, name = model_name.split("/", 1)
    headers = {"Authorization": f"Bearer {api_key}"}
    deadline = time.time() + int(timeout or 150)

    def _remaining(cap=60):
        left = int(deadline - time.time())
        if left <= 0:
            raise RuntimeError("async_generation timeout")
        return min(cap, left)

    args = {"prompt": prompt}
    paths = []
    if image_path:
        paths = (
            [p for p in image_path if p]
            if isinstance(image_path, (list, tuple))
            else [image_path]
        )
    if paths:
        urls = []
        for i, path in enumerate(paths):
            resp = requests.post(
                f"{base_url}/api/v1/storage",
                headers=headers,
                files={
                    "files": (
                        f"input{i}.jpg",
                        _resized_jpeg_bytes(path),
                        "image/jpeg",
                    )
                },
                timeout=_remaining(),
            )
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"provider http {resp.status_code}: {resp.text[:500]}"
                )
            files = (resp.json() or {}).get("files") or []
            url = files[0].get("url") if files else None
            if not url:
                raise RuntimeError("unexpected async_generation upload response")
            urls.append(url)
        # تک‌عکس دقیقاً مثل نورا رشته است؛ چندعکس فهرست می‌رود و اگر
        # provider نپذیرفت خطا می‌دهد تا worker سراغ fallback برود —
        # عکس اضافه هرگز بی‌صدا حذف نمی‌شود.
        args["image_input"] = urls[0] if len(urls) == 1 else urls

    resp = requests.post(
        f"{base_url}/api/v2/generate",
        headers={**headers, "Content-Type": "application/json"},
        json={
            "model": {"name": vendor, "model": name},
            "operation": "Imagine",
            "args": args,
        },
        timeout=_remaining(),
    )
    if resp.status_code >= 400:
        raise RuntimeError(
            f"provider http {resp.status_code}: {resp.text[:500]}"
        )
    task_id = (resp.json() or {}).get("id")
    if not task_id:
        raise RuntimeError("unexpected async_generation response")

    while time.time() < deadline:
        time.sleep(5)
        r = requests.get(
            f"{base_url}/api/v2/generate/{task_id}",
            headers=headers,
            timeout=_remaining(30),
        )
        if r.status_code >= 400:
            raise RuntimeError(
                f"provider http {r.status_code}: {r.text[:500]}"
            )
        payload = r.json() or {}
        status = str(payload.get("status") or "").upper()
        if status == "COMPLETED":
            generations = payload.get("generations") or []
            url = generations[0].get("url") if generations else None
            if not url:
                raise RuntimeError("unexpected async_generation result")
            out = requests.get(url, timeout=_remaining())
            if out.status_code >= 400 or not out.content:
                raise RuntimeError(
                    f"async_generation output http {out.status_code}"
                )
            result = {
                "b64_json": base64.b64encode(out.content).decode("ascii")
            }
            if payload.get("usage"):
                result["usage"] = payload["usage"]
            return result
        if status in ("ERROR", "CANCELLED", "FAILED"):
            raise RuntimeError(
                f"async_generation failed: {payload.get('error')}"[:500]
            )
    raise RuntimeError("async_generation timeout")


def _is_binavira(model_row):
    if (model_row.provider_type or "") == "binavira":
        return True
    _, base_url, _ = _model_creds(model_row)
    from urllib.parse import urlparse

    return (urlparse(base_url).hostname or "") in ("binavira.ir", "www.binavira.ir")


def _binavira(model_row, prompt, image_path=None, timeout=None):
    """Binavira (binavira.ir) ویرایش از تصویر، حالت صف.

    POST {root}/api/image-to-image با multipart: حداکثر دو عکس
    ورودی با فیلد تکراری images، پرامپت در prompt (سقف ۵۰۰۰ کاراکتر)،
    aspect_ratio و source. اگر پاسخ processing بود، با
    POST /api/check-image-ready و image_id تا ready=true پول می‌شود
    و image_link دانلود می‌شود. خروجی b64_json است تا worker بدون
    تغییر کار کند. بدون عکس ورودی خطا می‌دهد تا worker سراغ مدل
    جایگزین برود (images در این API الزامی است).
    """
    import base64
    import io
    import time

    paths = _image_paths(image_path)[:2]
    if not paths:
        raise RuntimeError("binavira requires an input image")
    api_key, base_url, _ = _model_creds(model_row)
    root = base_url.rstrip("/")
    for suffix in (
        "/api/image-to-image",
        "/api/image",
        "/api/v1",
        "/api",
        "/v1",
    ):
        if root.endswith(suffix):
            root = root[: -len(suffix)]
            break
    headers = {"Authorization": f"Bearer {api_key}"}
    deadline = time.time() + int(timeout or 150)

    def _remaining(cap=60):
        left = int(deadline - time.time())
        if left <= 0:
            raise RuntimeError("binavira timeout")
        return min(cap, left)

    # نسخه اول آداپتر: پرامپت کامل بدون کوتاه‌سازی و بدون حذف بندها،
    # فقط با سقف ۵۰۰۰ کاراکتر مستندات Binavira.
    text = str(prompt or "")[:5000]
    # دقیقاً مثل نمونه مستندات: فایل واقعی عکس در files با فیلد images.
    files = [
        ("images", ("photo.jpg", io.BytesIO(_resized_jpeg_bytes(p)),
                    "image/jpeg"))
        for p in paths
    ]
    resp = requests.post(
        f"{root}/api/image-to-image",
        headers=headers,
        files=files,
        data={
            "prompt": text,
            "aspect_ratio": "1:1",
            "source": "web",
        },
        timeout=_remaining(120),
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"provider http {resp.status_code}: {resp.text[:500]}")
    payload = resp.json() or {}
    image_id = payload.get("image_id")
    link = payload.get("response") or payload.get("image_link")
    status = str(payload.get("status") or "").lower()
    if status == "error":
        raise RuntimeError(f"binavira failed: {payload.get('message')}"[:500])
    if status == "processing" or not link:
        if not image_id:
            raise RuntimeError("unexpected binavira response")
        link = None
        while time.time() < deadline:
            # مستندات Binavira: فاصله پرسیدن وضعیت حدود ۱۰ ثانیه.
            time.sleep(10)
            r = requests.post(
                f"{root}/api/check-image-ready",
                headers={**headers, "Content-Type": "application/json"},
                json={"image_id": image_id},
                timeout=_remaining(30),
            )
            if r.status_code >= 400:
                raise RuntimeError(
                    f"provider http {r.status_code}: {r.text[:500]}"
                )
            check = r.json() or {}
            check_status = str(check.get("status") or "").lower()
            if check.get("ready") and check.get("image_link"):
                link = check["image_link"]
                break
            if check_status == "error":
                raise RuntimeError(
                    f"binavira failed: {check.get('message')}"[:500]
                )
        if not link:
            raise RuntimeError("binavira timeout")
    last_exc = None
    for attempt in range(3):
        try:
            out = requests.get(link, timeout=_remaining())
            if out.status_code >= 400 or not out.content:
                raise RuntimeError(f"binavira output http {out.status_code}")
            return {"b64_json": base64.b64encode(out.content).decode("ascii")}
        except Exception as exc:  # دانلود خروجی؛ تلاش مجدد کوتاه
            last_exc = exc
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"binavira output download failed: {last_exc}")


def _is_hormouz(model_row):
    _, base_url, _ = _model_creds(model_row)
    from urllib.parse import urlparse

    return (urlparse(base_url).hostname or "") in (
        "hormouz.net", "www.hormouz.net", "api.hormouz.net",
    )


def _hormouz(model_row, prompt, image_path=None, timeout=None):
    """Hormouz (hormouz.net) مدل‌های تصویر async، طبق مستندات predictions.

    POST {api}/v1/predictions با {"version": "owner/name", "input":
    {"prompt": ..., "input_images": [data URL, ...], "aspect_ratio":
    "1:1", "quality": "medium", "number_of_images": 1}} و هدر Bearer؛
    بعد GET /v1/predictions/{id} هر ۲ ثانیه تا status=succeeded و
    assets پر شود، و خروجی از assets دانلود و b64_json برگردانده
    می‌شود تا worker بدون تغییر کار کند. failed/canceled خطا می‌دهد
    تا worker سراغ مدل جایگزین برود. بدون عکس ورودی هم کار می‌کند
    (تولید از متن).
    """
    import base64
    import time
    from urllib.parse import urlparse

    api_key, base_url, model_name = _model_creds(model_row)
    host = urlparse(base_url).hostname or ""
    if host in ("hormouz.net", "www.hormouz.net"):
        api = "https://api.hormouz.net"
    else:
        api = base_url.rstrip("/")
        for suffix in ("/v1/predictions", "/v1", "/api"):
            if api.endswith(suffix):
                api = api[: -len(suffix)]
                break
    headers = {"Authorization": f"Bearer {api_key}"}
    deadline = time.time() + int(timeout or 150)

    def _remaining(cap=60):
        left = int(deadline - time.time())
        if left <= 0:
            raise RuntimeError("hormouz timeout")
        return min(cap, left)

    inp = {
        "prompt": str(prompt or ""),
        "aspect_ratio": "1:1",
        "quality": "medium",
        "number_of_images": 1,
    }
    paths = _image_paths(image_path)
    if paths:
        inp["input_images"] = [
            "data:image/jpeg;base64,"
            + base64.b64encode(_resized_jpeg_bytes(p)).decode("ascii")
            for p in paths
        ]
    resp = requests.post(
        f"{api}/v1/predictions",
        headers={**headers, "Content-Type": "application/json"},
        json={"version": model_name, "input": inp},
        timeout=_remaining(60),
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"provider http {resp.status_code}: {resp.text[:500]}")
    payload = resp.json() or {}
    pred_id = payload.get("id")
    if not pred_id:
        raise RuntimeError("unexpected hormouz response")

    while time.time() < deadline:
        status = str(payload.get("status") or "").lower()
        assets = payload.get("assets") or []
        if status == "succeeded" and assets:
            asset = assets[0]
            if isinstance(asset, str):
                link = asset
            elif isinstance(asset, dict):
                link = (
                    asset.get("url") or asset.get("download_url")
                    or asset.get("href")
                )
                if not link and asset.get("id"):
                    link = f"{api}/v1/assets/{asset['id']}"
            else:
                link = None
            if not link:
                raise RuntimeError("unexpected hormouz assets")
            if link.startswith("/"):
                link = api + link
            # توکن فقط به هاست خود هرمز می‌رود، نه لینک خارجی.
            dl_headers = (
                headers
                if (urlparse(link).hostname or "").endswith("hormouz.net")
                else None
            )
            out = requests.get(link, headers=dl_headers, timeout=_remaining())
            if out.status_code >= 400 or not out.content:
                raise RuntimeError(f"hormouz output http {out.status_code}")
            result = {"b64_json": base64.b64encode(out.content).decode("ascii")}
            if payload.get("usage"):
                result["usage"] = payload["usage"]
            return result
        if status in ("failed", "canceled", "cancelled", "error"):
            raise RuntimeError(
                f"hormouz failed: {payload.get('error')}"[:500]
            )
        time.sleep(2)
        r = requests.get(
            f"{api}/v1/predictions/{pred_id}",
            headers=headers,
            timeout=_remaining(30),
        )
        if r.status_code >= 400:
            raise RuntimeError(f"provider http {r.status_code}: {r.text[:500]}")
        payload = r.json() or {}
    raise RuntimeError("hormouz timeout")


def edit_image(model_row, image_path, prompt, timeout=None, free_generation=False):
    """سلفی + پرامپت مخفی دنیا → تصویر سبک‌دار.

    مدل‌های Gemini (provider_type=chat_image_edit_gemini) از مسیر چت
    می‌روند؛ Cloudflare (provider_type=cloudflare_workers_ai) از
    Workers AI؛ بقیه (openai_compat) از /images/edits مثل قبل.
    """
    if _is_cheapestimagen(model_row):
        return _cheapestimagen(
            model_row, prompt, image_path=image_path, timeout=timeout
        )
    if (model_row.provider_type or "") == "bananaai":
        return _banana(model_row, prompt, image_path=image_path, timeout=timeout)
    if _is_binavira(model_row):
        return _binavira(model_row, prompt, image_path=image_path, timeout=timeout)
    if _is_hormouz(model_row):
        return _hormouz(model_row, prompt, image_path=image_path, timeout=timeout)
    if (model_row.provider_type or "") == "async_generation":
        return _async_generation(
            model_row, prompt, image_path=image_path, timeout=timeout
        )
    if (model_row.provider_type or "") == "cloudflare_workers_ai":
        # فقط تولید رایگان Cloudflare از تنظیم مسیر پیروی می‌کند؛
        # پولی و مدل‌های دیگر (۳۰ و ۲۱) دست نمی‌خورند.
        if not free_generation:
            return _edit_via_cloudflare(
                model_row, image_path, prompt, timeout=timeout,
                via_europe_proxy=False,
            )
        route = _free_cloudflare_route()
        if route == "direct":
            return _edit_via_cloudflare(
                model_row, image_path, prompt, timeout=timeout,
                via_europe_proxy=False,
            )
        if route == "europe":
            return _edit_via_cloudflare(
                model_row, image_path, prompt, timeout=timeout,
                via_europe_proxy=True,
            )
        # direct_then_europe: اول سرور خودمان؛ فقط خطای مسیر/اتصال
        # به اروپا می‌رود (کوتا و flagged همان حساب‌اند و مدل بعدی
        # زنجیره سریع‌تر نجات می‌دهد). مهلت کل حفظ می‌شود: مستقیم
        # حداکثر ۳۰ ثانیه می‌گیرد تا برای اروپا وقت بماند.
        import time as _time

        started = _time.monotonic()
        direct_timeout = timeout
        if timeout and timeout > 30:
            direct_timeout = 30
        try:
            return _edit_via_cloudflare(
                model_row, image_path, prompt, timeout=direct_timeout,
                via_europe_proxy=False,
            )
        except requests.RequestException:
            if timeout:
                remaining = int(timeout - (_time.monotonic() - started))
                if remaining < 5:
                    raise
            else:
                remaining = None
            return _edit_via_cloudflare(
                model_row, image_path, prompt, timeout=remaining,
                via_europe_proxy=True,
            )
    if (model_row.provider_type or "") == "chat_image_edit_gemini":
        return _edit_via_chat(model_row, image_path, prompt, timeout=timeout)
    _, _, model_name = _model_creds(model_row)
    import io

    paths = _image_paths(image_path)
    if len(paths) > 1:
        files = [
            (
                "image[]",
                (
                    f"input{i}.jpg",
                    io.BytesIO(_resized_jpeg_bytes(p)),
                    "image/jpeg",
                ),
            )
            for i, p in enumerate(paths)
        ]
    else:
        files = {
            "image": (
                "input.jpg",
                io.BytesIO(_resized_jpeg_bytes(paths[0])),
                "image/jpeg",
            )
        }
    return _call(
        model_row,
        timeout=timeout,
        files=files,
        data={
            "model": model_name,
            "prompt": prompt,
            "quality": "medium",
            # moderation ثابت low — تصمیم مالک (۱۴۰۴-۰۸-۰۵) برای ردهای ایمنی.
            "moderation": "low",
        },
    )


def generate_image(model_row, prompt, timeout=None):
    """تولید بدون تصویر مرجع («عکس سفارشی» بدون عکس).

    مدل‌های OpenAI-compatible از /images/generations (مثل نورا)؛
    مدل‌های Gemini از چت (متن تنها)؛ Cloudflare تولید متنی ندارد
    (مدل‌هایش edit-only) و خطا می‌دهد.
    """
    ptype = model_row.provider_type or ""
    if _is_cheapestimagen(model_row):
        return _cheapestimagen(model_row, prompt, timeout=timeout)
    if ptype == "bananaai":
        return _banana(model_row, prompt, timeout=timeout)
    if _is_binavira(model_row):
        # images الزامی است؛ بدون عکس ورودی خطا تا جایگزین اجرا شود.
        return _binavira(model_row, prompt, timeout=timeout)
    if _is_hormouz(model_row):
        return _hormouz(model_row, prompt, timeout=timeout)
    if ptype == "async_generation":
        return _async_generation(model_row, prompt, timeout=timeout)
    if ptype == "chat_image_edit_gemini":
        return _generate_via_chat(model_row, prompt, timeout=timeout)
    if ptype == "cloudflare_workers_ai":
        raise RuntimeError("text-to-image not supported for cloudflare model")
    api_key, base_url, model_name = _model_creds(model_row)
    resp = requests.post(
        f"{base_url}/images/generations",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model_name,
            "prompt": prompt,
            "quality": "medium",
            # moderation ثابت low — مثل edit_image.
            "moderation": "low",
        },
        timeout=timeout or 300,
    )
    return _parse_image_result(resp, "image-generation")
