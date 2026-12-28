"""Lightweight HTTP client for API Canvas (https://apihuabu.cc/?lang=en)."""

from __future__ import annotations

import os
import re
import time
import uuid
from typing import Any, Dict, FrozenSet, List, Optional, Tuple
from urllib.parse import urlparse

import requests

DEFAULT_BASE_URL = "https://api.apihuabu.cc"
OFFICIAL_API_HOSTS: FrozenSet[str] = frozenset({"api.apihuabu.cc", "apihuabu.cc"})
TERMINAL_STATUSES = {"completed", "failed", "interrupted", "review"}

SAFE_VIDEO_EXTS: FrozenSet[str] = frozenset({".mp4", ".webm", ".mov"})
SAFE_AUDIO_EXTS: FrozenSet[str] = frozenset({".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac"})

_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")
_TRUSTED_STORAGE_HOST_PATTERNS = (
    re.compile(r"^[a-z0-9][a-z0-9-]*\.apihuabu\.cc$"),
    re.compile(r"^[a-z0-9][a-z0-9-]*\.aigchb\.com$"),
    re.compile(r"^[a-z0-9][a-z0-9-]*\.oss-[a-z0-9-]+\.aliyuncs\.com$"),
)


class ApiCanvasError(RuntimeError):
    """Raised when an API Canvas request or generation task fails."""


def _parse_https_origin(raw_url: str, *, label: str) -> Tuple[str, str, Optional[int]]:
    text = (raw_url or "").strip().rstrip("/")
    parsed = urlparse(text)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ApiCanvasError(f"Invalid {label}: only HTTPS URLs are allowed.")
    if parsed.username or parsed.password:
        raise ApiCanvasError(f"Invalid {label}: embedded credentials are not allowed.")
    if parsed.query or parsed.fragment:
        raise ApiCanvasError(f"Invalid {label}: query strings and fragments are not allowed.")
    host = parsed.hostname.lower()
    port = parsed.port
    return text, host, port


def resolve_base_url(base_url: Optional[str] = None) -> str:
    """Resolve and validate the API base URL.

    Only official API Canvas HTTPS hosts are permitted by default. A custom
    HTTPS base URL is allowed only when explicitly configured by the server
    operator via the ``API_CANVAS_BASE_URL`` environment variable.
    """
    env_raw = os.getenv("API_CANVAS_BASE_URL", "").strip()
    env_origin: Optional[Tuple[str, Optional[int]]] = None
    env_normalized = ""
    if env_raw:
        env_normalized, env_host, env_port = _parse_https_origin(
            env_raw, label="API_CANVAS_BASE_URL"
        )
        env_origin = (env_host, env_port)

    candidate = (base_url or "").strip() or env_normalized or DEFAULT_BASE_URL
    normalized, host, port = _parse_https_origin(candidate, label="base_url")

    is_official = host in OFFICIAL_API_HOSTS and port in (None, 443)
    is_operator_override = env_origin is not None and (host, port) == env_origin
    if not (is_official or is_operator_override):
        raise ApiCanvasError(
            f"Untrusted API base_url host '{host}'. Only official API Canvas hosts "
            f"({', '.join(sorted(OFFICIAL_API_HOSTS))}) or the operator-configured "
            "API_CANVAS_BASE_URL are allowed."
        )
    return normalized


def validate_storage_download_url(signed_url: str) -> str:
    """Allow downloads only from official HTTPS API Canvas storage hosts."""
    text = (signed_url or "").strip()
    parsed = urlparse(text)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ApiCanvasError("Untrusted download URL: only HTTPS storage URLs are allowed.")
    if parsed.username or parsed.password or parsed.fragment:
        raise ApiCanvasError("Untrusted download URL: credentials or fragments are not allowed.")
    if parsed.port not in (None, 443):
        raise ApiCanvasError("Untrusted download URL: only standard HTTPS port 443 is allowed.")
    host = parsed.hostname.lower()
    if "-internal." in host:
        raise ApiCanvasError(f"Untrusted download URL host '{host}'.")

    if any(pattern.fullmatch(host) for pattern in _TRUSTED_STORAGE_HOST_PATTERNS):
        return text

    extra_hosts = {
        h.strip().lower()
        for h in os.getenv("API_CANVAS_STORAGE_HOSTS", "").split(",")
        if h.strip()
    }
    if host in extra_hosts:
        return text

    raise ApiCanvasError(
        f"Untrusted download URL host '{host}'. Refusing to fetch non-storage URL."
    )


def build_safe_output_path(
    output_dir: str,
    task_id: Any,
    filename: Any,
    *,
    allowed_exts: FrozenSet[str],
    default_ext: str,
) -> str:
    """Sanitize task id and extension and enforce containment inside output_dir."""
    real_dir = os.path.realpath(output_dir)
    os.makedirs(real_dir, exist_ok=True)

    safe_id = _SAFE_ID_RE.sub("", str(task_id or ""))[:64].strip("_-")
    if not safe_id:
        safe_id = f"task_{uuid.uuid4().hex[:12]}"

    base_name = os.path.basename(str(filename or "").replace("\\", "/"))
    raw_ext = os.path.splitext(base_name)[1].lower()
    safe_ext = raw_ext if raw_ext in allowed_exts else default_ext

    candidate = os.path.realpath(os.path.join(real_dir, f"{safe_id}{safe_ext}"))
    if os.path.commonpath([real_dir, candidate]) != real_dir or os.path.dirname(candidate) != real_dir:
        raise ApiCanvasError("Resolved output path escapes the allowed output directory.")
    return candidate


def _assert_path_in_dir(output_path: str, allowed_dir: str) -> str:
    real_allowed = os.path.realpath(allowed_dir)
    real_target = os.path.realpath(output_path)
    if (
        real_target == real_allowed
        or os.path.commonpath([real_allowed, real_target]) != real_allowed
    ):
        raise ApiCanvasError("Output path escapes the allowed output directory.")
    return real_target


class ApiCanvasClient:
    def __init__(
        self,
        api_key: str,
        base_url: Optional[str] = None,
        timeout: int = 30,
    ) -> None:
        key = (api_key or os.getenv("API_CANVAS_KEY", "")).strip()
        if not key:
            raise ApiCanvasError(
                "Missing API key. Set API_CANVAS_KEY env var or pass api_key "
                "(get a key at https://apihuabu.cc/?lang=en)."
            )
        self.api_key = key
        self.base_url = resolve_base_url(base_url)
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
            allow_redirects=False,
        )
        if 300 <= resp.status_code < 400:
            raise ApiCanvasError(
                f"Unexpected redirect (HTTP {resp.status_code}) on {method} {path}"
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
        safe_task_id = _SAFE_ID_RE.sub("", str(task_id or ""))
        if not safe_task_id:
            raise ApiCanvasError("Invalid task_id")
        while True:
            resp = requests.get(
                f"{self.base_url}/v1/tasks/{safe_task_id}",
                headers=self._auth_headers,
                timeout=20,
                allow_redirects=False,
            )
            if 300 <= resp.status_code < 400:
                raise ApiCanvasError(
                    f"Unexpected redirect (HTTP {resp.status_code}) polling {safe_task_id}"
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
                raise ApiCanvasError(data.get("error") or f"HTTP {resp.status_code} polling {safe_task_id}")

            status = str(data.get("status") or "")
            if status in TERMINAL_STATUSES:
                if status != "completed":
                    raise ApiCanvasError(
                        f"Task {safe_task_id} ended with status={status}: {data.get('error') or 'no details'}"
                    )
                return data

            if time.monotonic() >= deadline:
                raise ApiCanvasError(f"Timed out waiting for task {safe_task_id} after {int(max_wait_sec)}s")
            time.sleep(max(2.0, poll_interval))

    def get_download_url(self, asset_id: str) -> Tuple[str, str]:
        safe_asset_id = _SAFE_ID_RE.sub("", str(asset_id or ""))
        if not safe_asset_id:
            raise ApiCanvasError("Invalid asset_id")
        res = self._request("POST", f"/v1/assets/{safe_asset_id}/download", json_body={})
        url = validate_storage_download_url(str(res.get("url") or ""))
        filename = os.path.basename(str(res.get("filename") or f"{safe_asset_id}.bin").replace("\\", "/"))
        return url, filename

    def download_signed_bytes(self, signed_url: str, timeout: int = 180) -> bytes:
        # IMPORTANT: Validate storage host and never forward Authorization header.
        safe_url = validate_storage_download_url(signed_url)
        resp = requests.get(safe_url, timeout=timeout, allow_redirects=False)
        if 300 <= resp.status_code < 400:
            raise ApiCanvasError(f"Unexpected redirect (HTTP {resp.status_code}) downloading asset")
        resp.raise_for_status()
        return resp.content

    def download_signed_to_file(
        self,
        signed_url: str,
        output_path: str,
        *,
        allowed_dir: Optional[str] = None,
        timeout: int = 180,
    ) -> str:
        safe_url = validate_storage_download_url(signed_url)
        if allowed_dir is not None:
            target_path = _assert_path_in_dir(output_path, allowed_dir)
        else:
            target_path = os.path.realpath(output_path)
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with requests.get(safe_url, stream=True, timeout=timeout, allow_redirects=False) as resp:
            if 300 <= resp.status_code < 400:
                raise ApiCanvasError(f"Unexpected redirect (HTTP {resp.status_code}) downloading asset")
            resp.raise_for_status()
            with open(target_path, "wb") as fp:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        fp.write(chunk)
        return target_path
