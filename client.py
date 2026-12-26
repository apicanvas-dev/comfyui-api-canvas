"""Lightweight HTTP client for API Canvas (https://apihuabu.cc/?lang=en)."""

from __future__ import annotations

import os
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import requests

DEFAULT_BASE_URL = "https://api.apihuabu.cc"
TERMINAL_STATUSES = {"completed", "failed", "interrupted", "review"}


class ApiCanvasError(RuntimeError):
    """Raised when an API Canvas request or generation task fails."""


class ApiCanvasClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        timeout: int = 30,
    ) -> None:
        key = (api_key or os.getenv("API_CANVAS_KEY", "")).strip()
        if not key:
            raise ApiCanvasError(
                "Missing API key. Set API_CANVAS_KEY env var or pass api_key "
                "(get a key at https://apihuabu.cc/?lang=en)."
            )
        self.api_key = key
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout

    @property
    def _auth_headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        files: Optional[Dict[str, Any]] = None,
        timeout: Optional[int] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = dict(self._auth_headers)
        if json_body is not None:
            headers["Content-Type"] = "application/json"

        resp = requests.request(
            method=method,
            url=url,
            headers=headers,
            params=params,
            json=json_body,
            files=files,
            timeout=timeout or self.timeout,
        )
        try:
            data = resp.json()
        except Exception:
            data = {"error": resp.text[:300]}

        if not resp.ok:
            msg = data.get("error") if isinstance(data, dict) else None
            raise ApiCanvasError(msg or f"HTTP {resp.status_code} on {method} {path}")
        return data

    def list_models(
        self,
        kind: Optional[str] = None,
        status: Optional[str] = "green",
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {}
        if kind and kind != "all":
            params["kind"] = kind
        if status and status != "all":
            params["status"] = status
        res = self._request("GET", "/v1/models", params=params)
        return list(res.get("data") or [])

    def upload_bytes(
        self,
        raw_bytes: bytes,
        filename: str = "reference.png",
        mime_type: str = "image/png",
    ) -> str:
        """1-step reference upload (<=20 MB) returning an active assetId."""
        res = self._request(
            "POST",
            "/v1/assets/upload",
            files={"file": (filename, raw_bytes, mime_type)},
            timeout=120,
        )
        asset_id = res.get("assetId") or res.get("id")
        if not asset_id:
            raise ApiCanvasError("Upload succeeded but response lacked assetId")
        return str(asset_id)

    def quote(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/quote", json_body=payload)

    def submit_generation(
        self,
        endpoint: str,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        body = dict(payload)
        if not body.get("requestKey"):
            body["requestKey"] = f"comfy-{uuid.uuid4().hex[:16]}"
        return self._request("POST", endpoint, json_body=body, timeout=45)

    def wait_for_task(
        self,
        task_id: str,
        *,
        poll_interval: float = 4.0,
        max_wait_sec: float = 900.0,
    ) -> Dict[str, Any]:
        deadline = time.monotonic() + max_wait_sec
        while True:
            resp = requests.get(
                f"{self.base_url}/v1/tasks/{task_id}",
                headers=self._auth_headers,
                timeout=20,
            )
            if resp.status_code == 429:
                retry_after = max(2, int(resp.headers.get("Retry-After", "4")))
                time.sleep(retry_after)
                continue
            try:
                data = resp.json()
            except Exception:
                data = {"error": resp.text[:300]}
            if not resp.ok:
                raise ApiCanvasError(data.get("error") or f"HTTP {resp.status_code} polling {task_id}")

            status = str(data.get("status") or "")
            if status in TERMINAL_STATUSES:
                if status != "completed":
                    raise ApiCanvasError(
                        f"Task {task_id} ended with status={status}: {data.get('error') or 'no details'}"
                    )
                return data

            if time.monotonic() >= deadline:
                raise ApiCanvasError(f"Timed out waiting for task {task_id} after {int(max_wait_sec)}s")
            time.sleep(max(2.0, poll_interval))

    def get_download_url(self, asset_id: str) -> Tuple[str, str]:
        res = self._request("POST", f"/v1/assets/{asset_id}/download", json_body={})
        url = str(res.get("url") or "")
        filename = str(res.get("filename") or f"{asset_id}.bin")
        if not url:
            raise ApiCanvasError(f"Empty download url for asset {asset_id}")
        return url, filename

    def download_signed_bytes(self, signed_url: str, timeout: int = 180) -> bytes:
        # IMPORTANT: Do NOT pass Authorization header to signed storage URLs.
        resp = requests.get(signed_url, timeout=timeout)
        resp.raise_for_status()
        return resp.content

    def download_signed_to_file(self, signed_url: str, output_path: str, timeout: int = 180) -> str:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with requests.get(signed_url, stream=True, timeout=timeout) as resp:
            resp.raise_for_status()
            with open(output_path, "wb") as fp:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        fp.write(chunk)
        return output_path
