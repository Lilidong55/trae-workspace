---
name: 可灵三镜头商品广告
description: 根据商品实拍图和一个真实卖点制作三镜头商品广告。适用于商品图转视频、15 秒竖版广告、卖点演示和剧情反转短片。先交付可审阅的三镜头分镜，按需使用可灵生成关键帧和视频。
version: "2.0.0"
---

> **语言**：用用户的语言解释、确认和汇报；CLI 输出为中英双语，按用户语言呈现。

# 可灵三镜头商品广告

1. 通过宿主视觉能力检查商品实拍，确认可见的颜色、结构、Logo、用途和一个真实卖点。区分商品、演员和风格参考；图片不能证明的性能只采信用户提供或已核验的依据。参见 [商品事实与三镜分镜](references/ad-direction.md)。
2. 交付独立的 `storyboard.md`：按三镜写清镜号、时间段、机位与人物动作、商品如何体现卖点、对白与声音、参考和跨镜承接。默认 15 秒竖版，用户规格优先。反转用「观众预期 → 商品动作 → 画面揭晓」；商品展示可用「全貌亮相 → 卖点演示 → 商品收束」。用户只要方案时，到此交付，不调用可灵。
3. 要视频时优先复用符合目标画幅、能准确体现商品身份的实拍首帧。需要换场景或重做画幅时，先用实拍作参考生成首帧，核对商品外观后再生成视频。若素材用途（首帧还是参考图）不明确，提交前先确认。
4. 默认在一次视频任务的提示词中按时间写三个镜头。严格卡切点时，按镜准备首帧、逐镜提交、记录各自任务 ID，再用宿主剪辑工具按分镜裁切拼接。用 4.0 生成不足 3 秒的目标镜头时，生成至少 3 秒再裁切；独立配音、字幕烧录和混音交给宿主对应工具。

## 可灵调用

仅用 `node {baseDir}/scripts/kling.mjs`；`{baseDir}` 是本 Skill 目录，输入和输出路径相对于当前项目目录。不要通过扩展、旧 Python 脚本或手写 HTTP 提交。参数只用本文或相应子命令的 `--help` 中列出的值。

- **补首帧 → `image`**：默认 `kling-4.0`，省略 `--model`。通过 `--image` 传实拍，本例用 `@image_1` 在提示词中引用。`--aspect_ratio` 明确指定目标画幅。
- **首帧转视频 → `video`**：默认 `kling-4.0`，一张首帧用 `--image`，不要传 `--aspect_ratio`（画幅随首帧；加此参数会走 Omni）。4.0 视频 `--duration` 为 3–30 秒，三个镜头写在 `--prompt` 中；不传 `--multi_shot`，图生视频也不传 `--audio`。
- **同时带首帧和额外参考 → `video` Omni**：只有确需额外的商品、演员或风格图片时，按 `--image` 顺序传 `--image_types first_frame,refer_image`（多张参考则逐项对齐），提示词用 `@image_1`、`@image_2` 等。需要 Omni 原生对白或声音时可用 `--audio native`；不为声音静默更换路由或模型。
- **显式指定 3.0 多镜头时**：单首帧用 `--model kling-3.0 --multi_shot true`，时长为 3–15 秒；提示词使用 `镜头 n, m, words;`（半角逗号和分号，`m` 为整数秒，各镜总和等于 `--duration`）。不要把 `--multi_shot` 搭配 4.0 或 4.0 Flash。

```bash
# 仅在需要补首帧时：验证生成图的商品和画幅，再把结果路径传入 video
node {baseDir}/scripts/kling.mjs image --image ./product.png --aspect_ratio 9:16 --prompt "用 @image_1 作为商品参考，生成竖版广告首帧；保持已核实的颜色、轮廓和 Logo 位置" --output_dir ./output/frames

# 将示例动作和商品细节换成分镜内容；已有合格实拍可直接作为 --image
node {baseDir}/scripts/kling.mjs video --image ./output/frames/first-frame.png --duration 15 --prompt "按分镜切换三个镜头：0–4 秒中景亮相；4–11 秒近景展示已确认的卖点；11–15 秒特写收束，保持商品外观一致" --output_dir ./output/ad
```

使用 CLI 实际返回的首帧路径，不假定输出名；如需固定文件名，下载后在项目内重命名。需要异步交付时，提交加 `--no-wait`，记下每次的子命令和 `task_id`；用同一子命令查询，确认成功后加 `--download`。查询不混入提示词、模型或媒体提交参数：

```bash
node {baseDir}/scripts/kling.mjs image --task_id <id> --download --output_dir ./output/frames
node {baseDir}/scripts/kling.mjs video --task_id <id> --download --output_dir ./output/ad
```

提交前确认参数和素材属于当前广告任务。每次提交都会计费；首次提交前告知提示词和参考媒体会发往[可灵 AI](https://klingai.com)，若用户未明确要求用可灵则先确认。不要用真实任务试跑，不编造参数，不自动重提或静默替换模型。超时或中断时优先查询已有 ID；没有 ID 就提示在同一账号区域核对任务，再决定等待还是重试。

下载后实际回看，核对可播放性、时长、画幅、三个镜头及切点、商品外观和卖点是否成立。交付分镜、实际成片本地路径和任务 ID；若 CLI 返回 URL，附上链接作备用。未成功生成时如实说明，不把分镜当成成片。

## 运行环境与鉴权

- Node.js 18+，无需额外依赖。鉴权顺序：当前进程 `KLING_API_KEY` → 已保存的 `api_key`。两者都作为 Bearer 原样发送；不用 JWT，旧 AK/SK 和 `KLING_TOKEN` 不生效。`KLING_API_KEY` 不从 env 文件读取，优先使用宿主的密钥设置。
- 凭据默认保存在 `~/.config/kling/.credentials`，可用 `KLING_STORAGE_ROOT` 改存储根。没有可用凭据时 CLI 启动设备绑定。也可运行 `node {baseDir}/scripts/kling.mjs account --bind-url`，手动打开授权 URL，等待 CLI 轮询并保存 API Key；`account --import-env` 可将进程里的 Key 保存到凭据文件。手动配置可用 `account --configure`。
- 不在提示词、日志或用户输出中打印密钥。鉴权失败时报告 API 错误；仅在保存的 API Key 无效且用户确认后，使用 `account --bind-url --force`。不要静默更换 API 基址。
- 本地素材和输出默认限制在当前目录。确需读取额外目录时，用 `KLING_MEDIA_ROOTS` 指定允许根；只传当前项目所需素材。
- UA 形如 `kling-three-shot-ad/version (host=cursor; channel=skillhub)`，名称来自根目录 `data.json`。宿主只上报固定标签，不发送原始环境变量值或路径；`DO_NOT_TRACK=1`（也接受 `true`、`yes`）只保留 UA 名称和版本。

## 产物命名（硬性）

本技能所有输出文件（图片、视频、字幕、音频、成片与中间产物）一律中文三段式 `<类型>-<名称>-<用途>`，**禁止** `C01_`、`S01_`、`EP01-`、`shot1`、`final` 这类英文编号或通用名；生成命令的输出前缀同样写中文。若前文示例与本条冲突，以本节为准。

示例：`角色-林昭-定妆照.png`、`场景-便利店夜-定场图.png`、`第一集-第一镜-首帧.png`、`第一集-第一镜.mp4`、`第一集-成片-竖版1080x1920.mp4`、`第一集-字幕.srt`。

交付前自检，退出码非 0 不许交付：

```powershell
& "D:\ComfyUI_windows_portable\python_embeded\python.exe" "F:\工作空间\.trae\skills\H3本地执行层\assets\check_names.py" --path "<项目目录>"
```
