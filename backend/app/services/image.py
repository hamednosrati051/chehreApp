"""تصویر: OpenAI-compatible (مثل Sunburst از AvalAI) + ویرایش Gemini
از راه چت (provider_type=chat_image_edit_gemini).

مشخصات مدل (base_url، کلید، نام مدل) از ردیف app_models می‌آید —
یعنی از بخش «مدل‌ها»ی زیرشاخه‌ی ادمین خود اپ، نه از نورا.
"""

import requests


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
        files=files,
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
    raw = _resized_jpeg_bytes(image_path)
    mime = "image/jpeg"
    image_b64 = base64.b64encode(raw).decode("ascii")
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
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime};base64,{image_b64}"
                            },
                        },
                    ],
                }
            ],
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


def _edit_via_cloudflare(model_row, image_path, prompt, timeout=None):
    """ویرایش با Cloudflare Workers AI (FLUX.2 Klein 4B).

    ورودی باید کوچک‌تر از 512×512 باشد، پس سلفی اول کوچک می‌شود؛
    پاسخ JSON با تصویر base64 است (نه بایت خام)؛ خروجی مثل _call به
    شکل b64_json برمی‌گردد تا worker بدون تغییر کار کند.
    """
    import base64
    import io

    from PIL import Image

    api_key, base_url, model_name = _model_creds(model_row)
    with Image.open(image_path) as im:
        im = im.convert("RGB")
        w, h = im.size
        scale = min(1.0, 512 / max(w, h))
        if scale < 1.0:
            im = im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        data = buf.getvalue()
    resp = requests.post(
        f"{base_url}/{model_name}",
        headers={"Authorization": f"Bearer {api_key}"},
        files={"input_image_0": ("input.jpg", data, "image/jpeg")},
        data={"prompt": "Use image 0 as the person. " + prompt},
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
    if image_path:
        # ورودی را کوچک کن: سلفی بزرگ به‌صورت data URL رد می‌شود.
        raw = _resized_jpeg_bytes(image_path)
        body["image_urls"] = [
            "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")]
        path = "/images/edits"
    else:
        path = "/images/generations"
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

def edit_image(model_row, image_path, prompt, timeout=None):
    """سلفی + پرامپت مخفی دنیا → تصویر سبک‌دار.

    مدل‌های Gemini (provider_type=chat_image_edit_gemini) از مسیر چت
    می‌روند؛ Cloudflare (provider_type=cloudflare_workers_ai) از
    Workers AI؛ بقیه (openai_compat) از /images/edits مثل قبل.
    """
    if (model_row.provider_type or "") == "bananaai":
        return _banana(model_row, prompt, image_path=image_path, timeout=timeout)
    if (model_row.provider_type or "") == "cloudflare_workers_ai":
        return _edit_via_cloudflare(model_row, image_path, prompt, timeout=timeout)
    if (model_row.provider_type or "") == "chat_image_edit_gemini":
        return _edit_via_chat(model_row, image_path, prompt, timeout=timeout)
    _, _, model_name = _model_creds(model_row)
    import io

    return _call(
        model_row,
        timeout=timeout,
        files={"image": ("input.jpg", io.BytesIO(_resized_jpeg_bytes(image_path)), "image/jpeg")},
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
    if ptype == "bananaai":
        return _banana(model_row, prompt, timeout=timeout)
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
