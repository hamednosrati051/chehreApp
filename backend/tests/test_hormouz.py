import base64
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import importlib.util

_spec = importlib.util.spec_from_file_location(
    "chehre_image_service_hormouz",
    os.path.join(os.path.dirname(__file__), "..", "app", "services", "image.py"),
)
img = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(img)


def _model(base="https://api.hormouz.net/v1"):
    return SimpleNamespace(
        provider_type="async_generation",
        base_url=base,
        provider_model_name="openai/gpt-image-2.6-sunburst",
        name="hormouz-test",
        config_json={"__provider__": {"api_key": "test-key", "base_url": base}},
    )


def _resp(status=200, payload=None, content=b""):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload or {}
    r.content = content
    r.text = ""
    return r


def test_edit_sends_input_images_and_polls_assets():
    posts = [_resp(201, {"id": "p1", "status": "starting"})]
    gets = [
        _resp(payload={"status": "processing", "assets": []}),
        _resp(payload={"status": "succeeded", "assets": []}),
        _resp(payload={"status": "succeeded",
                       "assets": ["https://api.hormouz.net/v1/assets/a1"]}),
        _resp(content=b"PNGDATA"),
    ]
    with patch.object(img, "_resized_jpeg_bytes", return_value=b"jpg"), \
         patch.object(img.requests, "post", side_effect=posts) as post, \
         patch.object(img.requests, "get", side_effect=gets) as get, \
         patch("time.sleep", return_value=None):
        out = img.edit_image(_model(), ["a.jpg", "b.jpg"], "hello", timeout=60)
    assert base64.b64decode(out["b64_json"]) == b"PNGDATA"
    assert post.call_args[0][0] == "https://api.hormouz.net/v1/predictions"
    body = post.call_args.kwargs["json"]
    assert body["version"] == "openai/gpt-image-2.6-sunburst"
    assert body["input"]["prompt"] == "hello"
    assert len(body["input"]["input_images"]) == 2
    assert all(u.startswith("data:image/jpeg;base64,")
               for u in body["input"]["input_images"])
    assert get.call_args_list[0][0][0] == \
        "https://api.hormouz.net/v1/predictions/p1"
    # دانلود از هاست هرمز با توکن می‌رود
    assert get.call_args.kwargs["headers"]["Authorization"] == "Bearer test-key"


def test_assets_dict_id():
    posts = [_resp(201, {"id": "p2", "status": "succeeded",
                         "assets": [{"id": "a9"}]})]
    with patch.object(img.requests, "post", side_effect=posts), \
         patch.object(img.requests, "get",
                      return_value=_resp(content=b"OUT")) as get:
        out = img.generate_image(_model(), "cat", timeout=60)
    assert base64.b64decode(out["b64_json"]) == b"OUT"
    assert get.call_args[0][0] == "https://api.hormouz.net/v1/assets/a9"


def test_text_only_no_input_images():
    posts = [_resp(201, {"id": "p3", "status": "succeeded",
                         "assets": [{"url": "https://cdn.example/x.png"}]})]
    with patch.object(img.requests, "post", side_effect=posts) as post, \
         patch.object(img.requests, "get",
                      return_value=_resp(content=b"OUT")) as get:
        img.generate_image(_model("https://hormouz.net"), "cat", timeout=60)
    assert post.call_args[0][0] == "https://api.hormouz.net/v1/predictions"
    assert "input_images" not in post.call_args.kwargs["json"]["input"]
    # توکن به لینک خارجی نمی‌رود
    assert get.call_args.kwargs["headers"] is None


def test_failed_falls_back():
    posts = [_resp(201, {"id": "p4", "status": "starting"})]
    gets = [_resp(payload={"status": "failed", "error": "boom"})]
    with patch.object(img, "_resized_jpeg_bytes", return_value=b"jpg"), \
         patch.object(img.requests, "post", side_effect=posts), \
         patch.object(img.requests, "get", side_effect=gets), \
         patch("time.sleep", return_value=None):
        try:
            img.edit_image(_model(), "a.jpg", "hi", timeout=60)
        except RuntimeError as exc:
            assert "hormouz failed" in str(exc)
        else:
            raise AssertionError("expected RuntimeError")


def test_create_error_falls_back():
    posts = [_resp(404, content=b"")]
    posts[0].text = "404 page not found"
    with patch.object(img, "_resized_jpeg_bytes", return_value=b"jpg"), \
         patch.object(img.requests, "post", side_effect=posts):
        try:
            img.edit_image(_model(), "a.jpg", "hi", timeout=60)
        except RuntimeError as exc:
            assert "provider http 404" in str(exc)
        else:
            raise AssertionError("expected RuntimeError")
