---
name: "H3本地执行层"
description: "本机 ComfyUI 生成执行层：MiniMax H3 视频（单镜首尾帧与长视频自动续接）＋ Qwen-Image 图像（文生图 / 参考图改图）的统一下单入口、参数、脚本与双轨提示词转换规则。当任何技能要真正跑出 H3 视频、生成角色卡/场景卡/锚定图/静帧、把官方结构化提示词落到本地节点、或排查本地生成失败时调用。"
---

# 本地 ComfyUI H3 执行层

所有需要「真的生成视频」的技能，最终都通过本技能下单。技能负责创意、分镜、提示词与验收标准；本技能只负责把提示词变成 mp4。

**能力边界**：做 H3 首尾帧单镜（≤6 秒）、H3 自动续接长视频（可到数分钟，原生双声道），以及 Qwen-Image 文生图 / 参考图改图（角色卡、场景卡、产品锚定图、静帧、首图）。不做配乐、旁白 TTS、后期剪辑 —— 这些仍由各技能原流程处理。

## 何时调用

- 任何技能走到「生成单镜片段 / B-roll / 开场视频 / 成片」环节
- 任何技能走到「生成角色卡 / 场景卡 / 产品锚定图 / 静帧 / 首图」环节
- 手里已有官方 H3 结构化提示词，需要转成本地节点可用的单段提示词
- 生成失败、显存不足、角色漂移、长视频需要续接

## 前置检查（下单前 30 秒）

```powershell
# 1) ComfyUI 是否在线
Invoke-RestMethod http://127.0.0.1:8188/queue

# 2) ffmpeg 是否可用（自动续接生成计时 wav 依赖）
ffmpeg -version

# 3) 首帧图是否存在、长宽比是否与目标一致
```

ComfyUI 根目录 `D:\ComfyUI_windows_portable\ComfyUI`，输入目录 `{ComfyRoot}\input`，脚本会自动把首帧拷进去。模型、编码器、显存纪律详见 `references/comfyui-h3.md`。

## 单镜首尾帧（≤6 秒）

```powershell
powershell -File assets\run_h3_clip.ps1 `
  -Prompt "<本地单段提示词：风格→角色→场景→动作→运镜→光影→声音→否定约束>" `
  -FirstFrame "F:\项目\shot01_first.png" `
  -LastFrame "F:\项目\shot01_last.png" `
  -Length 124 -Width 480 -Height 832 -Seed 1001 `
  -OutPrefix "video/myproj/shot01"
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `-Prompt` | 必填 | 单段自然语言提示词，中英文都可，见 `references/prompt-mapping.md` |
| `-FirstFrame` | 必填 | 首帧图，需与输出长宽比一致 |
| `-LastFrame` | 空 | 尾帧图；不给或加 `-NoLastFrame` 则仅首帧驱动 |
| `-Length` | 124 | 帧数，24fps 下 124 帧≈5.2s；本机安全上限 144 帧（6s） |
| `-Width/-Height` | 480/832 | 竖屏 9:16；横屏用 832/480；正方形用 768/768 |
| `-Steps` | 20 | `simple` 调度、`euler` 采样、denoise 1.0 |
| `-Cfg` | 1.0 | cfg=1.0 时负向提示不生效，负面效果靠提示词内否定表述 |
| `-Seed` | 0 | 0=随机；重渲染必须固定同一 seed |
| `-Fps` | 24 | 与 CreateVideo 保持一致 |
| `-OutPrefix` | h3_clip/clip01 | 建议 `video/<项目>/<镜号>`，输出 `out\video\<项目>\<镜号>_*.mp4` |

输出：`{ComfyRoot}\output\{OutPrefix}_00001.mp4`（h264 mp4，8bit sRGB）。脚本会轮询 history 直到完成，最长等 100 分钟。

## 长视频自动续接

单次提交超长任务会让 RTX 4070 显存不足、ComfyUI 崩溃。超过 6 秒的成片一律走自动续接：按块生成、latent 接力、自动拼接。

```powershell
powershell -File assets\run_h3_autochain.ps1 `
  -ChainId "myproj_60s" `
  -InitialImage "F:\项目\shot01_first.png" `
  -StylePrompt "<全局风格锁：固定角色特征+场景+质感+否定约束>" `
  -ClipPrompts "[1] 第一块画面与声音…`n[2] 第二块…`n[3] …" `
  -ChunkSeconds 10 -EndClip 6 -Width 480 -Height 832 -Seed 20261219
```

- **时长算法**：`总时长 = ChunkSeconds × 块数`。60s = 6×10s；15s 建议 3×5s（更稳、能精确到 15s）；20s = 2×10s。
- **StylePrompt 是防漂移关键**：固定角色外形锚定词 + 场景 + 质感 + 否定约束，每块都会重复注入。
- **ClipPrompts 格式**：`[1] …` 换行 `[2] …`，每块对应 ChunkSeconds 秒的画面与声音。
- 输出：`{ComfyRoot}\output\video\{ChainId}-final.mp4`，分段为 `{ChainId}_clip_NN.mp4`。
- 等待上限 6 小时，脚本每 60 秒报告已完成分段数。
- 中断后可用 `-StartClip N` 续跑，但 latent 依赖前块输出，最稳的是整链重跑。

## 图像生成（Qwen-Image 文生图 / 参考图改图）

角色卡、场景卡、产品锚定图、静帧、首图一律走本机 Qwen-Image，不依赖外部接口。

```powershell
powershell -File assets\run_qwen_image.ps1 `
  -Prompt "<单段画面描述：风格→主体→场景→光线→材质→构图→否定>" `
  -Width 832 -Height 1472 -Seed 1201 `
  -OutPrefix "3dshort/角色_Mia"
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `-Prompt` | 必填 | 单段自然语言描述，骨架见 `references/local-image.md` |
| `-Negative` | 内置通用负向 | 采样 cfg 3.0，**负向提示生效**（与 H3 不同） |
| `-RefImage` | 空 | 参考图路径；给了就走「参考图 + 文本」改图，自动拷成 `qwen_ref.png` |
| `-Width/-Height` | 832 / 1472 | 输出像素，必须偶数；脚本自动折半写入 latent 尺寸 |
| `-Seed` | 0 | 0=随机；定稿重跑必须固定 |
| `-Steps` | 20 | `euler` + `simple`，denoise 1.0 |
| `-Cfg` | 3.0 | 低于 2 松、高于 5 焦 |
| `-OutPrefix` | qwen/img01 | 建议 `<项目>/<资产名>` |
| `-DryRun` | 关 | 只打印提交体，不真的下单 |

- 输出：`{ComfyRoot}\output\<OutPrefix>_00001.png`。
- **给 H3 当首帧的图，长宽比必须等于 H3 输出分辨率**（480×832 / 832×480 / 768×768），比例不符先裁切或缩放。
- **编码器不混用**：图像用 `qwen3vl_8b_int8_convrot` + `type: qwen_image`；视频用 `qwen3vl_32b_minimax_h3_nvfp4_awq` + `type: minimax`。串了就是噪点。
- 模型清单、尺寸表、提示词骨架与已知坑见 `references/local-image.md`。

## 提示词双轨规则

官方 H3 规格（T2VA 三字段 / Ref2VA 六段）继续作为**创意规格与审核依据**；本地节点只接收**一段纯文本**。因此每个镜头产出两份：

1. **结构化规格**（英文，按官方字段）—— 用于自检：主体、镜头切分、声音、音乐是否齐全。
2. **本地提示词**（单段，主语言与用户一致）—— 实际送进 `MiniMaxH3ImageToVideo.prompt`。

本地提示词固定骨架：**风格前缀 → 角色身份锚定 → 场景与地标 → 动作与表演 → 镜头与运镜 → 光影质感 → 声音 → 否定约束**。

三条硬规则：

- 不要把 `integrated_multimodal_description:` 这类字段名原样贴进节点，模型会把字段名当画面文字。
- `non_diegetic_music` 不进节点：本地只生成同期声，配乐在剪辑阶段叠加。
- 镜头切分：单镜工作流一条提示词只写一个连续镜头；需要多镜头就拆成多个 `run_h3_clip.ps1` 任务，或用续接链的多个 `[N]` 块。

完整映射表、长度建议与示例见 `references/prompt-mapping.md`。

## 执行纪律

1. **串行提交**：多镜逐个跑完再下一个。input 目录文件名固定（`h3_clip_first.png`），并行会互相覆盖，显存也无法并行。
2. **单镜 ≤6s**：超过就拆镜或走续接链，禁止单次提交超长任务。
3. **比例一致**：首帧图长宽比必须等于输出长宽比，否则 latent 条件错位。
4. **fps 三处一致**：编码、CreateVideo、AutoChainAudio 都保持 24。
5. **seed 固定**：同镜重渲染沿用同 seed + 同提示词，便于比对漂移。
6. **编码器不混用**：H3 用 `qwen3vl_32b_minimax_h3_nvfp4_awq` + `type: minimax`；Qwen-Image 文生图用 `qwen3vl_8b_int8_convrot` + `type: qwen_image`，混用会出纯噪点。
7. **图像与视频排队**：同一张显卡不要同时挂图像与视频任务，先出图、再出片。

## 失败处理阶梯

1. 固定 seed 原样重跑一次（排除偶发显存抖动）。
2. 缩短到 ≤6s，把砍掉的秒拆到相邻镜头重跑。
3. 首帧预缩放/裁剪到目标分辨率后重跑（修比例错位）。
4. 降低分辨率（480×832 → 384×672）或减到 20 步以下仍失败时，检查 ComfyUI 显存占用与是否残留旧任务。
5. 长视频改成更小 `-ChunkSeconds`（10 → 8 → 5）。
6. 仍失败就换参考锚点（首帧更明确、动作更简单），不要靠加长提示词硬顶。
7. 图像出图异常：先去 `-RefImage` 跑纯文生图排查参考图问题，再降长边到 1024 与步数到 15；仍花就改 `-Seed` 重出，不要盲目加步数。

## 与各技能的对接

| 技能 | 调用方式 |
|---|---|
| 3D动画短片生成器 / -comfyui | 角色卡/场景卡 `run_qwen_image.ps1`；每镜 `run_h3_clip.ps1`；整片 60s 走 `run_h3_autochain.ps1` 6×10s |
| 品牌宣传片生成器 | 图像素材 `run_qwen_image.ps1`；按节拍拆镜，逐镜 `run_h3_clip.ps1`，长成片走续接链 |
| 极简产品广告生成器 | 产品锚定图 `run_qwen_image.ps1`（`-RefImage` 保产品）；产品镜头逐条 `run_h3_clip.ps1` |
| 音乐MV字幕生成器 | 角色卡/场景卡/文字卡 `run_qwen_image.ps1`；每个分镜一条 `run_h3_clip.ps1`，歌词贴字后期叠加 |
| 手绘实拍视频生成器 | 15s 16:9：3×5s 续接链，832×480 |
| 纸拼贴讲解生成器 | 静帧 `run_qwen_image.ps1`；每段 B-roll 一条 `run_h3_clip.ps1`（≤6s） |
| 纸艺定格科普生成器 | 预览图与纸偶/布景资产 `run_qwen_image.ps1`；5s 图生视频用 `run_h3_clip.ps1`，首帧取预览图 |
| 双人游戏开场生成器 | 首图 `run_qwen_image.ps1`；确认后整段开场走 2×5s 或 1×5s 单镜 |

## 参考文件

- `references/comfyui-h3.md`：环境、模型清单、节点链、全参数速查、已知坑。
- `references/local-image.md`：Qwen-Image 图像链路的模型、节点链、尺寸表、提示词骨架与已知坑。
- `references/prompt-mapping.md`：官方结构化提示词 → 本地单段提示词的映射规则与示例。
- `assets/h3_first_last.json`、`assets/h3_autochain.json`、`assets/qwen_image_t2i.json`：工作流模板（脚本会改写参数后提交）。
- `assets/run_h3_clip.ps1`、`assets/run_h3_autochain.ps1`、`assets/run_qwen_image.ps1`：下单脚本。

## 产物命名（硬性）

本技能所有输出文件（图片、视频、字幕、音频、成片与中间产物）一律中文三段式 `<类型>-<名称>-<用途>`，**禁止** `C01_`、`S01_`、`EP01-`、`shot1`、`final` 这类英文编号或通用名；生成命令的输出前缀同样写中文。若前文示例与本条冲突，以本节为准。

示例：`角色-林昭-定妆照.png`、`场景-便利店夜-定场图.png`、`第一集-第一镜-首帧.png`、`第一集-第一镜.mp4`、`第一集-成片-竖版1080x1920.mp4`、`第一集-字幕.srt`。

交付前自检，退出码非 0 不许交付：

```powershell
& "D:\ComfyUI_windows_portable\python_embeded\python.exe" "F:\工作空间\.trae\skills\H3本地执行层\assets\check_names.py" --path "<项目目录>"
```
