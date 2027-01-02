import base64
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import importlib.util

_spec = importlib.util.spec_from_file_location(
    "chehre_image_service_binavira",
    os.path.join(os.path.dirname(__file__), "..", "app", "services", "image.py"),
)
img = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(img)


def _model(ptype="binavira", base="https://binavira.ir"):
    return SimpleNamespace(
        provider_type=ptype,
        base_url=base,
        provider_model_name="binavira",
        name="binavira-test",
        config_json={"__provider__": {"api_key": "test-key", "base_url": base}},
    )


def _resp(status=200, payload=None, content=b""):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload or {}
    r.content = content
    r.text = ""
    return r


def test_direct_multi_image_all_sent():
    posts = [_resp(payload={"response": "https://binavira.ir/files/x.png",
                            "image_id": "abc"})]
    with patch.object(img, "_resized_jpeg_bytes", return_value=b"jpg"), \
         patch.object(img.requests, "post", side_effect=posts) as post, \
         patch.object(img.requests, "get",
                      return_value=_resp(content=b"PNGDATA")):
        out = img.edit_image(_model(), ["a.jpg", "b.jpg", "c.jpg"], "hello", timeout=60)
    assert base64.b64decode(out["b64_json"]) == b"PNGDATA"
    url = post.call_args[0][0]
    assert url == "https://binavira.ir/api/image", url
    files = post.call_args.kwargs["files"]
    images = [v for k, v in files if k == "images"]
    assert len(images) == 3
    assert all(name.endswith(".jpg") and mime == "image/jpeg"
               and body.read() == b"jpg"
               for name, body, mime in images)
    data = dict(post.call_args.kwargs["data"])
    assert "images" not in data
    assert data["user_message"].endswith("hello") and "attached reference" in data["user_message"]
    assert data["aspect_ratio"] == "1:1" and data["source"] == "web"


def test_processing_poll():
    posts = [
        _resp(payload={"response": "https://binavira.ir/files/x.png",
                       "image_id": "42", "status": "processing"}),
        _resp(payload={"ready": False, "status": "processing"}),
        _resp(payload={"ready": True, "status": "completed",
                       "image_link": "https://binavira.ir/files/y.png"}),
    ]
    with patch.object(img, "_resized_jpeg_bytes", return_value=b"jpg"), \
         patch.object(img.requests, "post", side_effect=posts) as post, \
         patch.object(img.requests, "get",
                      return_value=_resp(content=b"OUT")) as get, \
         patch("time.sleep", return_value=None):
        out = img.edit_image(_model(), "a.jpg", "hi", timeout=60)
    assert base64.b64decode(out["b64_json"]) == b"OUT"
    assert post.call_args_list[1][0][0].endswith("/api/check-image-ready")
    assert get.call_args[0][0].endswith("/files/y.png")


def test_error_status_falls_back():
    posts = [
        _resp(payload={"image_id": "42", "status": "processing"}),
        _resp(payload={"ready": False, "status": "error",
                       "message": "boom"}),
    ]
    with patch.object(img, "_resized_jpeg_bytes", return_value=b"jpg"), \
         patch.object(img.requests, "post", side_effect=posts), \
         patch("time.sleep", return_value=None):
        try:
            img.edit_image(_model(), "a.jpg", "hi", timeout=60)
            raise AssertionError("should raise")
        except RuntimeError as exc:
            assert "binavira failed" in str(exc)


def test_no_input_raises_for_fallback():
    try:
        img.generate_image(_model(), "hi", timeout=60)
        raise AssertionError("should raise")
    except RuntimeError as exc:
        assert "requires an input image" in str(exc)


def test_prompt_cap_and_hostname_detection():
    long_prompt = ("CRITICAL PEOPLE AND IDENTITY PARAMETERS blah. "
                   "CRITICAL proportion and framing rule blah Scene: "
                   + "A" * 3000 + " FINAL CHECK before generating: blah")
    posts = [_resp(payload={"response": "https://binavira.ir/files/x.png",
                            "image_id": "abc"})]
    model = _model(ptype="openai_compat", base="https://binavira.ir/api")
    with patch.object(img, "_resized_jpeg_bytes", return_value=b"jpg"), \
         patch.object(img.requests, "post", side_effect=posts) as post, \
         patch.object(img.requests, "get",
                      return_value=_resp(content=b"OUT")):
        img.edit_image(model, "a.jpg", long_prompt, timeout=60)
    assert post.call_args[0][0] == "https://binavira.ir/api/image"
    sent = dict(post.call_args.kwargs["data"])["user_message"]
    assert "CRITICAL" not in sent and "FINAL CHECK" not in sent
    assert "exact same" in sent
    assert len(sent) <= 1500


if __name__ == "__main__":
    test_direct_multi_image_all_sent()
    test_processing_poll()
    test_error_status_falls_back()
    test_no_input_raises_for_fallback()
    test_prompt_cap_and_hostname_detection()
    print("binavira tests 5/5 passed")
