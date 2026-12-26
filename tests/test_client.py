import unittest
from unittest.mock import MagicMock, patch
import sys
import os
import types

if "requests" not in sys.modules:
    try:
        import requests  # noqa: F401
    except ImportError:
        fake_req = types.ModuleType("requests")
        fake_req.request = MagicMock()
        fake_req.get = MagicMock()
        sys.modules["requests"] = fake_req

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from client import ApiCanvasClient, ApiCanvasError


class TestApiCanvasClient(unittest.TestCase):
    def test_requires_api_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ApiCanvasError):
                ApiCanvasClient(api_key="")

    @patch("client.requests.request")
    def test_list_models_sends_bearer_and_filters(self, mock_req):
        mock_resp = MagicMock(ok=True, status_code=200)
        mock_resp.json.return_value = {"data": [{"id": "prod_sd25", "name": "SD 2.5"}]}
        mock_req.return_value = mock_resp

        c = ApiCanvasClient(api_key="sk-hb-test123")
        items = c.list_models(kind="video", status="green")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "prod_sd25")
        _, kwargs = mock_req.call_args
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sk-hb-test123")
        self.assertEqual(kwargs["params"], {"kind": "video", "status": "green"})

    @patch("client.requests.get")
    def test_signed_download_omits_auth_header(self, mock_get):
        mock_resp = MagicMock(status_code=200, content=b"PNGDATA")
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        c = ApiCanvasClient(api_key="sk-hb-test123")
        raw = c.download_signed_bytes("https://cdn.example.com/signed.png")
        self.assertEqual(raw, b"PNGDATA")
        args, kwargs = mock_get.call_args
        self.assertEqual(args[0], "https://cdn.example.com/signed.png")
        self.assertNotIn("headers", kwargs)


if __name__ == "__main__":
    unittest.main()
