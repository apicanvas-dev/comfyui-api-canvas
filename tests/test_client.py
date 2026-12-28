import importlib.util
import os
import py_compile
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

if "requests" not in sys.modules:
    try:
        import requests  # noqa: F401
    except ImportError:
        fake_req = types.ModuleType("requests")
        fake_req.request = MagicMock()
        fake_req.get = MagicMock()
        sys.modules["requests"] = fake_req

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
from client import (
    ApiCanvasClient,
    ApiCanvasError,
    SAFE_AUDIO_EXTS,
    SAFE_VIDEO_EXTS,
    build_safe_output_path,
    resolve_base_url,
    validate_storage_download_url,
)


class TestApiCanvasClient(unittest.TestCase):
    def test_all_python_files_compile(self):
        for fname in ("__init__.py", "client.py", "nodes.py"):
            py_compile.compile(os.path.join(REPO_ROOT, fname), doraise=True)

    def test_requires_api_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ApiCanvasError):
                ApiCanvasClient(api_key="")

    def test_rejects_untrusted_base_url(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ApiCanvasError):
                ApiCanvasClient(api_key="sk-hb-test123", base_url="https://evil.example.com")
            with self.assertRaises(ApiCanvasError):
                ApiCanvasClient(api_key="sk-hb-test123", base_url="http://api.apihuabu.cc")

    def test_allows_operator_configured_base_url(self):
        with patch.dict(os.environ, {"API_CANVAS_BASE_URL": "https://gateway.internal.example"}, clear=True):
            self.assertEqual(resolve_base_url(), "https://gateway.internal.example")
            with self.assertRaises(ApiCanvasError):
                resolve_base_url("https://other.example")

    @patch("client.requests.request")
    def test_list_models_sends_bearer_and_filters(self, mock_req):
        mock_resp = MagicMock(ok=True, status_code=200)
        mock_resp.json.return_value = {"data": [{"id": "prod_demo", "name": "Demo Video"}]}
        mock_req.return_value = mock_resp

        c = ApiCanvasClient(api_key="sk-hb-test123")
        items = c.list_models(kind="video", status="green")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "prod_demo")
        _, kwargs = mock_req.call_args
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sk-hb-test123")
        self.assertEqual(kwargs["params"], {"kind": "video", "status": "green"})
        self.assertIs(kwargs["allow_redirects"], False)

    @patch("client.requests.get")
    def test_signed_download_allows_official_storage_and_omits_auth(self, mock_get):
        mock_resp = MagicMock(status_code=200, content=b"PNGDATA")
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        c = ApiCanvasClient(api_key="sk-hb-test123")
        url = "https://media.apihuabu.cc/out/signed.png?sig=abc"
        raw = c.download_signed_bytes(url)
        self.assertEqual(raw, b"PNGDATA")
        args, kwargs = mock_get.call_args
        self.assertEqual(args[0], url)
        self.assertNotIn("headers", kwargs)
        self.assertIs(kwargs["allow_redirects"], False)

    def test_validate_storage_download_url_blocks_untrusted_hosts(self):
        self.assertTrue(validate_storage_download_url("https://media.apihuabu.cc/a.mp4").startswith("https://"))
        self.assertTrue(validate_storage_download_url("https://res.aigchb.com/a.mp4").startswith("https://"))
        self.assertTrue(
            validate_storage_download_url("https://demo.oss-cn-hangzhou.aliyuncs.com/a.mp4").startswith("https://")
        )
        for bad in (
            "https://evil.example.com/a.png",
            "http://media.apihuabu.cc/a.png",
            "https://169.254.169.254/latest/meta-data/",
            "https://demo.oss-cn-hangzhou-internal.aliyuncs.com/a.png",
            "https://user:pass@media.apihuabu.cc/a.png",
        ):
            with self.assertRaises(ApiCanvasError):
                validate_storage_download_url(bad)

    def test_build_safe_output_path_prevents_traversal_and_unsafe_ext(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = build_safe_output_path(
                tmp,
                "../../evil/../task_123",
                "../../payload.exe",
                allowed_exts=SAFE_VIDEO_EXTS,
                default_ext=".mp4",
            )
            self.assertEqual(os.path.dirname(p), os.path.realpath(tmp))
            self.assertTrue(p.endswith("eviltask_123.mp4"))

            p_audio = build_safe_output_path(
                tmp,
                "../..",
                "track.WAV",
                allowed_exts=SAFE_AUDIO_EXTS,
                default_ext=".m4a",
            )
            self.assertEqual(os.path.dirname(p_audio), os.path.realpath(tmp))
            self.assertTrue(p_audio.endswith(".wav"))

    def test_download_signed_to_file_enforces_allowed_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = ApiCanvasClient(api_key="sk-hb-test123")
            escaped = os.path.join(tmp, "..", "escape.mp4")
            with self.assertRaises(ApiCanvasError):
                c.download_signed_to_file(
                    "https://media.apihuabu.cc/video.mp4",
                    escaped,
                    allowed_dir=tmp,
                )

    def test_nodes_have_no_base_url_widget(self):
        # Verify nodes.py loads as a package module and omits arbitrary base_url inputs.
        stubs = {}
        if "numpy" not in sys.modules:
            try:
                import numpy  # noqa: F401
            except ImportError:
                stubs["numpy"] = types.ModuleType("numpy")
        if "PIL" not in sys.modules:
            try:
                import PIL.Image  # noqa: F401
            except ImportError:
                pil_mod = types.ModuleType("PIL")
                pil_img = types.ModuleType("PIL.Image")
                pil_mod.Image = pil_img
                stubs["PIL"] = pil_mod
                stubs["PIL.Image"] = pil_img

        pkg_name = "comfyui_api_canvas_pkg_test"
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [REPO_ROOT]
        with patch.dict(sys.modules, {**stubs, pkg_name: pkg}):
            for mod_name in ("client", "nodes"):
                spec = importlib.util.spec_from_file_location(
                    f"{pkg_name}.{mod_name}", os.path.join(REPO_ROOT, f"{mod_name}.py")
                )
                mod = importlib.util.module_from_spec(spec)
                sys.modules[f"{pkg_name}.{mod_name}"] = mod
                spec.loader.exec_module(mod)
            nodes_mod = sys.modules[f"{pkg_name}.nodes"]
            self.assertEqual(len(nodes_mod.NODE_CLASS_MAPPINGS), 4)
            for cls in nodes_mod.NODE_CLASS_MAPPINGS.values():
                inputs = cls.INPUT_TYPES()
                self.assertNotIn("base_url", inputs.get("required", {}))
                self.assertNotIn("base_url", inputs.get("optional", {}))


if __name__ == "__main__":
    unittest.main()
