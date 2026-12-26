# ComfyUI-API-Canvas

[中文说明](./README_CN.md) | **English**

Run **text-to-video & image-to-video**, **2K/4K video upscaling**, **commercial & stylized image generation**, and **AI music & SFX** directly inside your local **ComfyUI** workflows via **[API Canvas](https://apihuabu.cc/?lang=en)** — **500+ multimodal cloud endpoints** with **instant 0-second auto-refund** on failed or rejected jobs.

## Why Use This Node Pack?
- **One API Key, 500+ Endpoints**: No juggling 5 different dashboards or custom wrappers.
- **Instant Auto-Refund**: Failed or moderation-rejected jobs refund credits automatically.
- **Live Green Model Discovery**: Built-in `API Canvas · List Green Models` node queries live `/v1/models?status=green` right inside ComfyUI.
- **Seamless Reference Frames**: Plug any ComfyUI `IMAGE` tensor directly into Image or Video nodes — uploaded automatically via 1-step `/v1/assets/upload`.
- **Transparent Pay-As-You-Go**: No monthly subscriptions; credits never expire.

## Installation

1. Clone this repository into your `ComfyUI/custom_nodes/` folder:
   ```bash
   cd ComfyUI/custom_nodes
   git clone https://github.com/apicanvas-dev/comfyui-api-canvas.git
   cd comfyui-api-canvas
   pip install -r requirements.txt
   ```
2. Restart ComfyUI.
3. Get your API Key (`sk-hb-...`) at **[https://apihuabu.cc/?lang=en](https://apihuabu.cc/?lang=en)** (either paste it into a node or set the `API_CANVAS_KEY` environment variable).

## Included Nodes

| Node Name | What It Does |
|---|---|
| **API Canvas · List Green Models** | Queries live healthy (`green`) multimodal endpoints by `video` / `image` / `audio` and keyword (e.g. `video`, `upscale`, `image`, `music`), outputting the top `model_id` and price summary. |
| **API Canvas · Generate Image** | Generates commercial & stylized images across multimodal generation endpoints. Supports local ComfyUI `IMAGE` reference tensors or HTTPS `reference_urls`. Returns standard ComfyUI `IMAGE` tensor. |
| **API Canvas · Generate Video** | Generates text-to-video & image-to-video clips and 2K/4K video upscaling via multimodal endpoints. Supports optional `IMAGE` keyframes, `image_urls`, and synchronized audio (`generate_audio`). Saves `.mp4` locally and returns `video_path` + `download_url`. |
| **API Canvas · Generate Audio / Music** | Generates full tracks, instrumental BGM, or AI music & SFX via multimodal audio endpoints (`inspiration` / `custom` / `sound`). Saves audio locally and returns `audio_path` + `download_url`. |

## Quick Workflow Tip
Connect **`API Canvas · List Green Models` → `top_model_id`** directly into **`API Canvas · Generate Video` → `model_id`** to always route to a live green text-to-video & image-to-video endpoint without hardcoding IDs.

## License
MIT
