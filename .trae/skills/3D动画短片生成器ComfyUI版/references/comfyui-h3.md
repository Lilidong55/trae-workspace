# 本地 ComfyUI H3 工作流与模型

本技能在本机执行视频生成时，统一使用本地 ComfyUI 的 MiniMax H3 工作流。本文档是 Step 7 单镜渲染与长视频续接的执行依据。

本文件是共享层技能 `H3本地执行层` 的参数手册副本：脚本与工作流模板都在共享层的 `assets` 目录，不在本技能目录，下文命令里的 `assets\` 均指共享层的 assets 目录。

## 环境总览

- ComfyUI 根目录：`D:\ComfyUI_windows_portable\ComfyUI`
- API 地址：`http://127.0.0.1:8188`（`POST /prompt` 提交，`GET /history/{prompt_id}` 查询，`GET /queue` 查队列）
- GPU：RTX 4070（12GB 显存）— 长任务显存受限，见「已知坑与纪律」
- 输入目录：`{ComfyRoot}\input`（首帧图、计时 wav 必须先拷入）
- 输出目录：`{ComfyRoot}\output`（视频输出在 `output\video`，命名取自 `filename_prefix` / `chain_id`）
- ComfyUI 开机自启配置为可见窗口启动，便于查看采样进度与运行报错

## 模型清单（已确认存在于本机）

| 角色 | 文件名 | 目录 | 大小 |
|---|---|---|---|
| 扩散模型（首尾帧 i2v，默认） | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `models\diffusion_models` | 20 GB |
| 扩散模型（参考图变体，备用） | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | `models\diffusion_models` | 20 GB |
| 文本编码器 | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `models\text_encoders` | 15 GB |
| 视频 VAE | `minimax_h3_video_vae_fp16.safetensors` | `models\vae` | 4.8 GB |
| 音频 VAE | `minimax_h3_audio_vae_fp32.safetensors` | `models\vae` | 0.6 GB |

编码器加载必须用 `CLIPLoader` 且 `type: minimax`；文生图（Qwen-Image）用 `qwen3vl_8b_int8_convrot.safetensors` + `type: qwen_image`，两套编码器不可混用。

## 工作流 A：单镜首尾帧（assets/h3_first_last.json）

节点链：

```
UNETLoader(H3) ─→ MiniMaxH3SigmaShift(shift_video 12, shift_audio 3) ─→ CFGGuider(cfg 1.0)
CLIPLoader(minimax) ─┐
VAELoader(视频VAE) ──┤
LoadImage(首帧) ──────┼─→ MiniMaxH3ImageToVideo(prompt, w, h, length, first_frame, last_frame?)
LoadImage(尾帧) ──────┘        ├─→ positive/negative 条件
                               └─→ latent
RandomNoise → KSamplerSelect(euler) → BasicScheduler(simple, 20 steps, denoise 1.0) → SamplerCustomAdvanced
→ LTXVSeparateAVLatent ─→ VAEDecode(视频帧)
                        └→ VAEDecodeAudio(音频) ─→ CreateVideo(fps 24, audio) ─→ SaveVideo(h264 mp4)
```

要点：

- 提示词写在 `MiniMaxH3ImageToVideo.prompt`（中文可直接使用），包含画面描述 + 镜头运动 + 光影质感 + 声音描述。
- `cfg: 1.0` 时负向提示不生效（negative 与 positive 同源）；负向效果通过提示词内"无屏幕文字、无水印"式否定表述控制。
- 尾帧可选：删掉 `img2` 节点和 `enc.last_frame` 输入即为仅首帧模式（脚本 `-NoLastFrame`）。
- H3 原生双声道：音频随视频一同生成，无需另行配音。

## 工作流 B：H3 自动续接长视频（assets/h3_autochain.json）

单次提交过长 H3 任务会显存不足崩溃；长视频一律走 `MiniMaxH3AutoChain*` 节点族的自动续接方案 — 按 `chunk_seconds` 分块，逐块生成、latent 状态自动接力、自动拼接成完整成片。

额外节点链（在 A 的采样主干外）：

```
LoadAudio(计时静音wav) ─→ MiniMaxH3AutoChainAudio(
    chain_id, chunk_seconds 10.0, fps 24, trim_frames 22,
    final_tail_mode "exact audio duration", final_tail_frames 24,
    reset true, style_prompt <全局风格锁>, clip_prompts "[1]…\n[2]…",
    start_clip 1, end_clip N, endless_continuation false) ─→ chain_config
chain_config ─→ MiniMaxH3AutoChainFrameReference(reference_mode last_frame, initial_image 首帧)  → enc.first_frame
chain_config ─→ MiniMaxH3AutoChainLoadLatent ─→ MiniMaxH3AutoChainMotionContext(context_latent…) → guider 条件
SamplerCustomAdvanced ─→ MiniMaxH3AutoChainSaveLatent(接力保存 latent)
VAEDecode/VAEDecodeAudio ─→ MiniMaxH3AutoChainMotionContextTrim(trim_frames, match_tail)
→ MiniMaxH3AutoChainCreateVideo ─→ MiniMaxH3AutoChain(拼接：
    audio_source "generated video audio",
    save_mode "save each clip separately + composite final video")
```

要点：

- `style_prompt` 是全局风格锁：固定角色特征（外形不可变项）+ 场景 + 质感风格 + 负向约束，随每块重复注入保证角色不漂移。
- `clip_prompts` 格式为 `[1] 第一块…\n[2] 第二块…`，每块一段，对应一个 chunk 的画面与声音。
- 计时 wav 决定总时长：`时长 = chunk_seconds × 块数`，脚本用 ffmpeg 静音源自动生成（`ffmpeg -f lavfi -i anullsrc...`）。
- 成片与分段：`output\video\{chain_id}_clip_NN.mp4` 分段 + `{chain_id}-final.mp4` 完整成片。
- 分块数不超过镜头表拆分结果；每块 10s 是本机安全值。

## 关键参数速查（本机默认）

| 参数 | 值 | 说明 |
|---|---|---|
| width × height | 480 × 832（竖屏 9:16） | 横屏 832 × 480；须与首尾帧长宽比一致 |
| length（单镜） | 124 帧 ≈ 5.2s | 本机单镜安全上限 144 帧（6s）；更长走工作流 B |
| chunk_seconds（续接） | 10.0 | RTX 4070 显存安全值 |
| fps | 24 | enc、CreateVideo、AutoChainAudio 三处保持一致 |
| steps / scheduler | 20 / simple | denoise 1.0 |
| sampler | euler | — |
| cfg | 1.0 | 负向提示不生效 |
| shift_video / shift_audio | 12.0 / 3.0 | MiniMaxH3SigmaShift |
| seed | 每镜固定 | 便于复现与重渲染一致 |
| 输出格式 | mp4 h264，8bit sRGB | — |

## 执行脚本（assets/）

### 单镜首尾帧：run_h3_clip.ps1

```powershell
powershell -File assets\run_h3_clip.ps1 `
  -Prompt "乡村土屋厨房里，橘猫爪子在撒面粉的木案板上挪动…镜头几乎静止，暖黄炉光…声音：面粉摩擦声、灶火噼啪。" `
  -FirstFrame "F:\...\shot01.png" `
  -LastFrame "F:\...\shot02.png" `
  -Length 124 -OutPrefix "myproj/shot01"
```

- 自动把首尾帧拷入 `{ComfyRoot}\input`（固定名 `h3_clip_first.png` / `h3_clip_last.png`），提交后轮询 history 直到完成（最长 100 分钟）。
- `-NoLastFrame` 仅首帧模式；`-Seed 0` 随机种子；模型名/分辨率/步数等全部可用参数覆盖。

### 长视频自动续接：run_h3_autochain.ps1

```powershell
powershell -File assets\run_h3_autochain.ps1 `
  -ChainId "myproj_60s" `
  -InitialImage "F:\...\shot01.png" `
  -StylePrompt "<全局风格锁：固定角色特征+场景+质感+负向约束>" `
  -ClipPrompts "[1] 第一块…`n[2] 第二块…`n[3] …" `
  -EndClip 6 -ChunkSeconds 10
```

- 自动生成计时 wav、拷入首帧、提交自动续接链，轮询 `{ComfyRoot}\output\video\{ChainId}-final.mp4`（最长 6 小时），期间报告已完成分段数。
- `-StartClip`/`-EndClip` 支持从中间块续跑（如中断后 `-StartClip 3` 续接，注意 latent 状态依赖前块输出，中断后建议整链重跑或从已存 latent 的块继续）。

### 实例参考（可直接对照的项目落地文件）

- 首尾帧工作流实例：`F:\工作空间\小满的院子_ComfyUI\workflow_video_h3.json`（+ `run_video.ps1`）
- 自动续接实例：`F:\工作空间\小满的院子_ComfyUI\workflow_h3_auto_60s.json`（+ `run_h3_auto_60s.ps1`，60s = 6 块 × 10s）
- 模型参数配置实例：`F:\工作空间\小满的院子_ComfyUI\sync_config.json` 的 `video` 段

## 提示词塑形（本地 H3）

与 `model-selection.md` 的 H3 前缀衔接：本地提交时把该前缀拼在每镜提示词（或 style_prompt）开头：

```
Pixar-inspired 3D cartoon rendering, C4D + Octane look, stylized Q-version proportions, warm SSS skin, designed-with-detail hair, strong character design language, clean motion, on-brand color palette
```

提示词结构建议：固定角色特征（外形锚定词，每次重复）→ 场景与地标位置 → 动作与镜头运动（推/拉/摇/锁定，单一运动为主）→ 光影色调（35mm 胶片、轻微颗粒、浅景深等按项目风格锁）→ 声音描述（H3 原生配音，明确写出环境声/动作声）。控制负面效果用提示词内否定表述（`无屏幕文字、无水印、不循环`），cfg 1.0 下没有独立负向提示通道。

## 已知坑与纪律

1. **编码器错配 → 纯噪点**：必须 `qwen3vl_32b_minimax_h3_nvfp4_awq` + `type: minimax`；与 Qwen-Image 文生图编码器不可混用。
2. **显存纪律**：单镜 ≤6s（144 帧）；长视频必须走自动续接分块（10s/块），禁止单次提交超长任务，否则 ComfyUI OOM 崩溃。
3. **串行提交**：多镜逐个提交等待完成后再下一个，不要并行排队多个不同首帧的任务（input 目录文件名固定会互相覆盖，且显存无法并行）。
4. **首尾帧比例**：与 enc 的 width/height 长宽比一致（预缩放/裁剪到输出分辨率最稳），避免 latent 条件错位。
5. **fps 三处一致**：`enc`（隐含于链）、`CreateVideo`、`AutoChainAudio` 的 fps 必须同为 24。
6. **种子固定**：同镜重渲染沿用同一 seed + 同一提示词，便于对比定位漂移。
