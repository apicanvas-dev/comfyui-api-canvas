# ComfyUI-API-Canvas（API画布 ComfyUI 自定义节点）

**中文说明** | [English](./README.md)

在本地 **ComfyUI** 工作流中直接调用 **[API画布（apihuabu.cc）](https://apihuabu.cc/)** 云端 500+ 多模态模型线路：一站覆盖 **Seedance 2.6 / 2.5**、**Kling 4.5**、**Wan 3.0**、**Midjourney v8.2 / Niji**、**Seedream 5.5**、**GPT-Image 2.6**、**Suno V6.1**，免高配本地显卡，**失败/拒单 0 秒自动全额退币**。

## 核心特点
- **一把 Key 调全模态**：无需在多个平台来回切号充值。
- **失败 0 秒自动退币**：审核未通过或上游失败自动全额退回余额，不花冤枉钱。
- **内置绿灯模型发现节点**：在 ComfyUI 内直接拉取实时绿灯模型 ID 与透明单价。
- **无缝对接 ComfyUI 图像张量**：直接把上游节点的 `IMAGE` 连入生图/生视频节点，自动完成一步上传并参与参考生成。

## 安装方式

1. 将仓库克隆到 `ComfyUI/custom_nodes/` 目录：
   ```bash
   cd ComfyUI/custom_nodes
   git clone https://github.com/apicanvas-dev/comfyui-api-canvas.git
   cd comfyui-api-canvas
   pip install -r requirements.txt
   ```
2. 重启 ComfyUI。
3. 前往 **[https://apihuabu.cc/](https://apihuabu.cc/)** 邮箱注册并创建 `sk-hb-...` API Key（可直接填在节点内，或设置环境变量 `API_CANVAS_KEY`）。

> 个人创作者若希望免搭 ComfyUI、直接用 Windows 本地无限画布创作 AI 漫剧，也可访问桌面端官网 **[https://aigchb.com/](https://aigchb.com/)**。

## 内置节点说明

- **API Canvas · List Green Models**：按视频/图片/音频与关键词（如 `seedance` / `kling` / `midjourney` / `suno`）实时拉取绿灯模型列表并输出首选 `model_id`。
- **API Canvas · Generate Image**：云端生图，支持直连本地 `IMAGE` 参考图或 HTTPS 链接，返回标准 ComfyUI `IMAGE` 张量。
- **API Canvas · Generate Video**：云端生视频（Seedance 2.6/2.5 / Kling / Wan），支持首帧/多参考图与原生配音，自动下载保存 `.mp4` 至输出目录。
- **API Canvas · Generate Audio / Music**：云端音乐与音效（Suno V6.1），支持灵感模式、自定义歌词与纯音乐 BGM。
