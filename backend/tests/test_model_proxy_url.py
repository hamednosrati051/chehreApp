"""Per-model proxy_url for Cheapest Imagen output download.

Empty proxy_url = direct download (previous behaviour); set proxy_url =
download via <proxy_url>?path=/g/<id>/0.jpg. Other hosts never proxied.
No network, no DB, no user files.
"""

import base64
import os
import sys
import types
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "chehre_image_service",
    os.path.join(os.path.dirname(__file__), "..", "app", "services", "image.py"),
)
image_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(image_mod)
_download_provider_output = image_mod._download_provider_output
_model_proxy_url = image_mod._model_proxy_url
_proxied_output_url = image_mod._proxied_output_url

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


class _Resp:
    status_code = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, chunk_size=65536):
        yield b"jpeg-bytes"


def main():
    out = "https://img.cheapestimagen.com/g/req_abc123/0.jpg"
    proxy = "https://proxy.inourai.ir/proxy.php"

    check("no proxy = direct", _proxied_output_url(out, "") == out)
    check(
        "proxy path built",
        _proxied_output_url(out, proxy)
        == "https://proxy.inourai.ir/proxy.php?path=/g/req_abc123/0.jpg",
    )
    check(
        "other host not proxied",
        _proxied_output_url("https://example.com/x.jpg", proxy)
        == "https://example.com/x.jpg",
    )
    try:
        _proxied_output_url(out, "http://proxy.inourai.ir/proxy.php")
        check("http proxy rejected", False)
    except RuntimeError:
        check("http proxy rejected", True)

    row = types.SimpleNamespace(
        config_json={"__provider__": {"proxy_url": proxy}}
    )
    check("proxy read from model", _model_proxy_url(row) == proxy)
    row2 = types.SimpleNamespace(config_json={"__provider__": {}})
    check("empty proxy default", _model_proxy_url(row2) == "")

    calls = []

    def _get(url, stream=True, timeout=None):
        calls.append(url)
        return _Resp()

    with patch.object(image_mod.requests, "get", side_effect=_get):
        result = _download_provider_output(out, proxy)
    check("download went via proxy", calls == [proxy + "?path=/g/req_abc123/0.jpg"], str(calls))
    check(
        "bytes returned",
        base64.b64decode(result["b64_json"]) == b"jpeg-bytes",
    )

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
