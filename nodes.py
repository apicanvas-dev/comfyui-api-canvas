"""ComfyUI Custom Nodes for API Canvas (https://apihuabu.cc/?lang=en).

Supports Seedance 2.6/2.5, Kling 4.5, Wan 3.0, Midjourney v8.2, Seedream 5.5,
GPT-Image 2.6, Suno V6.1 and 500+ cloud endpoints with instant auto-refund on failure.
"""

from __future__ import annotations

import io
import os
from typing import Any, List, Optional, Tuple

import numpy as np
from PIL import Image

from .client import ApiCanvasClient, ApiCanvasError, DEFAULT_BASE_URL

try:
    import torch
except ImportError:  # Allows running pure unit tests outside ComfyUI
    torch = None  # type: ignore

try:
    import folder_paths  # type: ignore
except ImportError:
    folder_paths = None  # type: ignore


def _resolve_output_dir(subdir: str = "api_canvas") -> str:
    if folder_paths is not None and hasattr(folder_paths, "get_output_directory"):
        base = folder_paths.get_output_directory()
    else:
        base = os.path.join(os.getcwd(), "output")
    out_dir = os.path.join(base, subdir)
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def _tensor_to_png_bytes_list(image_tensor: Any, max_images: int = 4) -> List[bytes]:
    if image_tensor is None:
        return []
    arr = image_tensor.detach().cpu().numpy() if hasattr(image_tensor, "detach") else np.asarray(image_tensor)
    if arr.ndim == 3:
        arr = np.expand_dims(arr, axis=0)
    results: List[bytes] = []
    for idx in range(min(arr.shape[0], max_images)):
        frame = np.clip(arr[idx] * 255.0, 0, 255).astype(np.uint8)
        pil_img = Image.fromarray(frame)
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        results.append(buf.getvalue())
    return results


def _png_bytes_to_tensor(raw_list: List[bytes]) -> Any:
    if torch is None:
        raise ApiCanvasError("PyTorch is required to convert output images into ComfyUI IMAGE tensors.")
    tensors = []
    for raw in raw_list:
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        np_img = np.asarray(img, dtype=np.float32) / 255.0
        tensors.append(torch.from_numpy(np_img))
    return torch.stack(tensors, dim=0)


def _split_urls(multiline: str) -> List[str]:
    return [line.strip() for line in (multiline or "").splitlines() if line.strip().startswith("http")]


class ApiCanvasListModels:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": ("STRING", {"default": "", "multiline": False, "placeholder": "sk-hb-... (or env API_CANVAS_KEY)"}),
                "kind": (["video", "image", "audio", "all"], {"default": "video"}),
                "status_filter": (["green", "all"], {"default": "green"}),
                "keyword": ("STRING", {"default": "seedance", "multiline": False}),
            },
            "optional": {
                "base_url": ("STRING", {"default": DEFAULT_BASE_URL, "multiline": False}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("top_model_id", "models_summary")
    FUNCTION = "run"
    CATEGORY = "API Canvas"

    def run(
        self,
        api_key: str,
        kind: str,
        status_filter: str,
        keyword: str,
        base_url: str = DEFAULT_BASE_URL,
    ) -> Tuple[str, str]:
        client = ApiCanvasClient(api_key=api_key, base_url=base_url)
        items = client.list_models(kind=kind, status=status_filter)
        q = (keyword or "").strip().lower()
        if q:
            filtered = [
                m for m in items
                if q in f"{m.get('id', '')} {m.get('name', '')} {m.get('group', '')} {m.get('groupKey', '')}".lower()
            ]
            if filtered:
                items = filtered
        if not items:
            return ("", "No matching models found.")
        lines = []
        for m in items[:30]:
            st = (m.get("modelStatus") or {}).get("level", "unknown")
            lines.append(f"{m.get('id')} | {m.get('name')} | {m.get('priceNote', '')} | status={st}")
        return (str(items[0]["id"]), "\n".join(lines))


class ApiCanvasGenerateImage:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": ("STRING", {"default": "", "multiline": False, "placeholder": "sk-hb-... (or env API_CANVAS_KEY)"}),
                "model_id": ("STRING", {"default": "", "multiline": False, "placeholder": "prod_xxxxxxxx (from Model Plaza)"}),
                "prompt": ("STRING", {"default": "Cinematic portrait in morning sunlight, crisp details", "multiline": True}),
                "ratio": (["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"], {"default": "16:9"}),
                "size": (["1K", "2K", "4K"], {"default": "2K"}),
            },
            "optional": {
                "reference_images": ("IMAGE",),
                "reference_urls": ("STRING", {"default": "", "multiline": True, "placeholder": "Optional HTTPS image URLs, one per line"}),
                "count": ("INT", {"default": 1, "min": 1, "max": 4}),
                "base_url": ("STRING", {"default": DEFAULT_BASE_URL, "multiline": False}),
            },
        }

    RETURN_TYPES = ("IMAGE", "STRING", "FLOAT")
    RETURN_NAMES = ("images", "task_id", "cost_cny")
    FUNCTION = "run"
    CATEGORY = "API Canvas"

    def run(
        self,
        api_key: str,
        model_id: str,
        prompt: str,
        ratio: str,
        size: str,
        reference_images: Any = None,
        reference_urls: str = "",
        count: int = 1,
        base_url: str = DEFAULT_BASE_URL,
    ) -> Tuple[Any, str, float]:
        if not model_id.strip():
            raise ApiCanvasError("model_id is required. Use ApiCanvasListModels or https://apihuabu.cc/?lang=en to copy a modelId.")
        client = ApiCanvasClient(api_key=api_key, base_url=base_url)

        payload: dict[str, Any] = {
            "modelId": model_id.strip(),
            "prompt": prompt,
            "ratio": ratio,
            "size": size,
            "count": int(count),
        }

        asset_ids: List[str] = []
        for idx, raw_png in enumerate(_tensor_to_png_bytes_list(reference_images, max_images=4)):
            asset_ids.append(client.upload_bytes(raw_png, filename=f"ref_{idx + 1}.png", mime_type="image/png"))
        if asset_ids:
            payload["referenceAssetIds"] = asset_ids

        urls = _split_urls(reference_urls)
        if urls:
            payload["image_urls"] = urls

        task = client.submit_generation("/v1/images/generations", payload)
        done = client.wait_for_task(task["id"], poll_interval=3.0)
        outputs = done.get("outputs") or []
        if not outputs:
            raise ApiCanvasError(f"Task {task['id']} completed with no output images.")

        raw_images: List[bytes] = []
        for out in outputs:
            dl_url, _ = client.get_download_url(out["assetId"])
            raw_images.append(client.download_signed_bytes(dl_url))

        return (_png_bytes_to_tensor(raw_images), str(done["id"]), float(done.get("amountYuan") or 0.0))


class ApiCanvasGenerateVideo:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": ("STRING", {"default": "", "multiline": False, "placeholder": "sk-hb-... (or env API_CANVAS_KEY)"}),
                "model_id": ("STRING", {"default": "", "multiline": False, "placeholder": "prod_xxxxxxxx (Seedance / Kling / Wan)"}),
                "prompt": ("STRING", {"default": "Slow cinematic dolly-in, rain-soaked neon street, natural reflections", "multiline": True}),
                "ratio": (["16:9", "9:16", "1:1", "4:3", "3:4"], {"default": "16:9"}),
                "size": (["480P", "720P", "1080P"], {"default": "720P"}),
                "duration": ("INT", {"default": 5, "min": 3, "max": 15}),
            },
            "optional": {
                "reference_images": ("IMAGE",),
                "image_urls": ("STRING", {"default": "", "multiline": True, "placeholder": "Optional HTTPS image URLs, one per line"}),
                "generate_audio": ("BOOLEAN", {"default": False}),
                "base_url": ("STRING", {"default": DEFAULT_BASE_URL, "multiline": False}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING", "FLOAT")
    RETURN_NAMES = ("video_path", "download_url", "task_id", "cost_cny")
    FUNCTION = "run"
    CATEGORY = "API Canvas"

    def run(
        self,
        api_key: str,
        model_id: str,
        prompt: str,
        ratio: str,
        size: str,
        duration: int,
        reference_images: Any = None,
        image_urls: str = "",
        generate_audio: bool = False,
        base_url: str = DEFAULT_BASE_URL,
    ) -> Tuple[str, str, str, float]:
        if not model_id.strip():
            raise ApiCanvasError("model_id is required. Use ApiCanvasListModels or https://apihuabu.cc/?lang=en.")
        client = ApiCanvasClient(api_key=api_key, base_url=base_url)

        payload: dict[str, Any] = {
            "modelId": model_id.strip(),
            "prompt": prompt,
            "ratio": ratio,
            "size": size,
            "duration": int(duration),
            "generateAudio": bool(generate_audio),
        }

        asset_ids: List[str] = []
        for idx, raw_png in enumerate(_tensor_to_png_bytes_list(reference_images, max_images=4)):
            asset_ids.append(client.upload_bytes(raw_png, filename=f"frame_{idx + 1}.png", mime_type="image/png"))
        if asset_ids:
            payload["referenceAssetIds"] = asset_ids

        urls = _split_urls(image_urls)
        if urls:
            payload["image_urls"] = urls

        task = client.submit_generation("/v1/videos/generations", payload)
        done = client.wait_for_task(task["id"], poll_interval=4.0)
        outputs = done.get("outputs") or []
        if not outputs:
            raise ApiCanvasError(f"Task {task['id']} completed with no output videos.")

        first = outputs[0]
        dl_url, filename = client.get_download_url(first["assetId"])
        ext = os.path.splitext(filename)[1] or ".mp4"
        out_path = os.path.join(_resolve_output_dir("api_canvas_videos"), f"{done['id']}{ext}")
        client.download_signed_to_file(dl_url, out_path)
        return (out_path, dl_url, str(done["id"]), float(done.get("amountYuan") or 0.0))


class ApiCanvasGenerateAudio:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": ("STRING", {"default": "", "multiline": False, "placeholder": "sk-hb-... (or env API_CANVAS_KEY)"}),
                "model_id": ("STRING", {"default": "", "multiline": False, "placeholder": "prod_xxxxxxxx (Suno V6.1)"}),
                "audio_mode": (["inspiration", "custom", "sound"], {"default": "inspiration"}),
                "prompt": ("STRING", {"default": "Uplifting cinematic orchestral BGM with piano and strings", "multiline": True}),
                "make_instrumental": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "title": ("STRING", {"default": "", "multiline": False}),
                "tags": ("STRING", {"default": "cinematic, orchestral, emotional", "multiline": False}),
                "base_url": ("STRING", {"default": DEFAULT_BASE_URL, "multiline": False}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING", "FLOAT")
    RETURN_NAMES = ("audio_path", "download_url", "task_id", "cost_cny")
    FUNCTION = "run"
    CATEGORY = "API Canvas"

    def run(
        self,
        api_key: str,
        model_id: str,
        audio_mode: str,
        prompt: str,
        make_instrumental: bool,
        title: str = "",
        tags: str = "",
        base_url: str = DEFAULT_BASE_URL,
    ) -> Tuple[str, str, str, float]:
        if not model_id.strip():
            raise ApiCanvasError("model_id is required. Use ApiCanvasListModels or https://apihuabu.cc/?lang=en.")
        client = ApiCanvasClient(api_key=api_key, base_url=base_url)

        payload: dict[str, Any] = {
            "modelId": model_id.strip(),
            "audioMode": audio_mode,
            "make_instrumental": bool(make_instrumental),
        }
        if audio_mode == "inspiration":
            payload["gpt_description_prompt"] = prompt
        else:
            payload["prompt"] = prompt
        if title.strip():
            payload["title"] = title.strip()
        if tags.strip():
            payload["tags"] = tags.strip()

        task = client.submit_generation("/v1/audio/generations", payload)
        done = client.wait_for_task(task["id"], poll_interval=4.0)
        outputs = done.get("outputs") or []
        if not outputs:
            raise ApiCanvasError(f"Task {task['id']} completed with no output audio.")

        first = outputs[0]
        dl_url, filename = client.get_download_url(first["assetId"])
        ext = os.path.splitext(filename)[1] or ".m4a"
        out_path = os.path.join(_resolve_output_dir("api_canvas_audio"), f"{done['id']}{ext}")
        client.download_signed_to_file(dl_url, out_path)
        return (out_path, dl_url, str(done["id"]), float(done.get("amountYuan") or 0.0))


NODE_CLASS_MAPPINGS = {
    "ApiCanvasListModels": ApiCanvasListModels,
    "ApiCanvasGenerateImage": ApiCanvasGenerateImage,
    "ApiCanvasGenerateVideo": ApiCanvasGenerateVideo,
    "ApiCanvasGenerateAudio": ApiCanvasGenerateAudio,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "ApiCanvasListModels": "API Canvas · List Green Models",
    "ApiCanvasGenerateImage": "API Canvas · Generate Image (MJ / Seedream / GPT-Image)",
    "ApiCanvasGenerateVideo": "API Canvas · Generate Video (Seedance 2.6/2.5 / Kling / Wan)",
    "ApiCanvasGenerateAudio": "API Canvas · Generate Audio / Music (Suno V6.1)",
}
