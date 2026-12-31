"""Async generation (Metis) image adapter — mocked network only.

Payload must match Nourai's proven Metis shape:
POST {base}/api/v2/generate {"model": {"name": vendor, "model": name},
"operation": "Imagine", "args": {"prompt": ..., "image_input": url}}
after uploading the input to {base}/api/v1/storage; poll
GET {base}/api/v2/generate/{id} until COMPLETED; download output.
No network, no DB, no user files, no paid call.
"""

import base64
import importlib.util
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

_spec = importlib.util.spec_from_file_location(
    "chehre_image_service_metis",
    os.path.join(os.path.dirname(__file__), "..", "app", "services", "image.py"),
)
image_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(image_mod)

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


class FakeResp:
    def __init__(self, status=200, payload=None, content=b""):
        self.status_code = status
        self._payload = payload or {}
        self.content = content
        self.text = "err"

    def json(self):
        return self._payload


def make_model():
    return types.SimpleNamespace(
        name="نانو بنانا ۲ (متیس)",
        provider="metis",
        provider_type="async_generation",
        provider_model_name="google/nano-banana-2",
        base_url="https://platform-api.metisai.ir",
        config_json={
            "__provider__": {
                "base_url": "https://platform-api.metisai.ir",
                "api_key": "test-key",
            }
        },
    )


def main():
    model = make_model()
    posts = []
    gets = []

    def fake_post(url, headers=None, json=None, files=None, timeout=None):
        posts.append((url, json, files, headers))
        if url.endswith("/api/v1/storage"):
            return FakeResp(200, {"files": [{"url": "https://fake.local/in.jpg"}]})
        return FakeResp(200, {"id": "gen-123"})

    def fake_get(url, headers=None, timeout=None):
        gets.append(url)
        if "/api/v2/generate/" in url:
            return FakeResp(
                200,
                {
                    "status": "COMPLETED",
                    "generations": [{"url": "https://fake.local/out.jpg"}],
                    "usage": {"cost": 0.14},
                },
            )
        return FakeResp(200, content=b"out-jpeg")

    orig_post, orig_get = image_mod.requests.post, image_mod.requests.get
    orig_resize = image_mod._resized_jpeg_bytes
    image_mod.requests.post = fake_post
    image_mod.requests.get = fake_get
    image_mod._resized_jpeg_bytes = lambda path, max_side=1024: b"jpg"
    try:
        out = image_mod.edit_image(model, "input.jpg", "a prompt", timeout=60)
        check("edit uploads input first",
              posts[0][0].endswith("/api/v1/storage"))
        check("edit create payload matches Metis/Nourai",
              posts[1][0].endswith("/api/v2/generate")
              and posts[1][1] == {
                  "model": {"name": "google", "model": "nano-banana-2"},
                  "operation": "Imagine",
                  "args": {
                      "prompt": "a prompt",
                      "image_input": "https://fake.local/in.jpg",
                  },
              })
        check("edit polls task",
              any(u.endswith("/api/v2/generate/gen-123") for u in gets))
        check("edit returns downloaded b64",
              base64.b64decode(out["b64_json"]) == b"out-jpeg")
        check("edit keeps usage", out.get("usage") == {"cost": 0.14})

        posts.clear(); gets.clear()
        out = image_mod.generate_image(model, "text only", timeout=60)
        check("generate has no image_input",
              posts[0][1]["args"] == {"prompt": "text only"})
        check("generate returns b64", bool(out.get("b64_json")))

        # Provider error surfaces, never silently succeeds.
        image_mod.requests.post = lambda *a, **k: FakeResp(402, {})
        try:
            image_mod.generate_image(model, "x", timeout=60)
            check("402 raises", False)
        except RuntimeError as exc:
            check("402 raises", "402" in str(exc))
    finally:
        image_mod.requests.post, image_mod.requests.get = orig_post, orig_get
        image_mod._resized_jpeg_bytes = orig_resize

    print(f"{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
