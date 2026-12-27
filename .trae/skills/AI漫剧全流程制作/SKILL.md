---
name: AI漫剧全流程制作
version: 1.3.0
description: AI漫剧与漫改短剧全流程，交付剧本拆分、角色资产库、场景板、分镜表、逐镜视频与成片清单。默认走本机 ComfyUI（Qwen-Image 出图 + MiniMax H3 出视频），可选 AI-HIVE 云端路由。当用户要做漫剧、漫改视频、漫画短剧、分镜生成或 AI 动画时使用。不用于未授权复刻与虚假宣传
---

# AI漫剧全流程制作

把一部漫剧从「一个故事」推到「可交付成片」。本技能负责创意、结构、分镜、提示词与验收标准；出图出片交给执行层，本机 ComfyUI 为默认链路。

**能力边界**：本技能出角色卡、场景卡、分镜表、首帧、逐镜 mp4、拼接成片与验收清单；**不出配音 TTS、不生成配乐**——需要时交付配音稿与字幕稿，交给对应技能或人工录制，配乐在剪辑阶段叠加。

默认节奏：**先出可审阅的中间产物，确认后才花显卡或花钱**。任何生成动作前，先把提示词、分辨率、时长、seed 摆到用户面前。

## 何时使用

- 触发词：`AI漫剧`、`漫改视频`、`漫画短剧`、`分镜生成`、`AI动画`、`故事板`、`角色一致性`
- 用户要把小说 / 剧本 / 大纲变成带画面的短剧，或要把参考案例改写成原创内容
- 用户要在电商、广告、营销、带货、种草、短剧、社媒场景中稳定批量交付

不适用：搬运受版权保护内容、伪造商品功效或用户证言、规避平台审核、无数据时承诺流量或排名。

## 最小输入

| 项 | 内容 |
|---|---|
| 故事与事实 | 剧情梗概、人物关系、不能编造的设定 |
| 画风 | 写实 / 国漫 / 日漫 / 厚涂 / 3D，含质感与色彩倾向 |
| 人物 | 姓名、身份、外形、服装、性格与语气 |
| 规模 | 集数 × 单集时长、平台与画幅、语言 |
| 约束 | 预算、交付时间、禁用表达、审核人、是否必须本机生成 |

缺信息时最多追问 3 个会改变结果的问题，不要抛长问卷。素材未授权时只给抽象结构建议与全新创意。

## 六步工作流

| 步 | 动作 | 产出物 | 通过标准 | 规范文件 |
|---|---|---|---|---|
| 1 | 确认版权、受众、集数、单集钩子 | 一句话钩子 + 结构表 | 每集有钩子、冲突、反转、悬念 | `storyboard-spec.md` |
| 2 | 建立角色与场景资产库 | 角色卡、场景卡、道具卡 | 每张卡有不可变锚定词与参考图 | `asset-library.md` |
| 3 | 拆分叙事节拍与镜头功能 | 分镜表 | 每镜有功能、时长、景别、运镜 | `storyboard-spec.md` |
| 4 | 生成关键帧 / 首帧 | 每镜首帧（按需尾帧） | 比例与目标分辨率一致，人物与卡一致 | `consistency-check.md` |
| 5 | 逐镜生成视频并记账 | 每镜 mp4 + 生成台账 | 单镜达标后才下一镜 | 本文「执行纪律」 |
| 6 | 精剪、配音字幕、一致性验收 | 成片 + 验收表 | 平台规格与一致性全项通过 | `platform-specs.md` |

规范文件都在 `references/`，不要凭感觉写。

## 第一步：环境前置检查（30 秒，必做）

```powershell
# 1) ComfyUI 是否在线、队列是否空闲（running + pending 应为 0 才轮到自己）
Invoke-RestMethod http://127.0.0.1:8188/queue

# 2) 本机解释器与 ffmpeg（Windows 没有 python3，也没有 PATH 上的 ffmpeg/ffprobe）
$py = "D:\ComfyUI_windows_portable\python_embeded\python.exe"
$ff = "D:\ComfyUI_windows_portable\python_embeded\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"
& $py -V; & $ff -version
```

已知环境事实（不要再试错）：

- `python` / `python3` **不在 PATH**，一律用 `$py` 绝对路径。
- `ffmpeg` 不在 PATH，`ffprobe` **本机不存在** → `edit_video.py probe` 会失败，看视频信息用 `& $ff -i <mp4>`。
- `edit_video.py` 用 `which("ffmpeg")` 找程序，而 imageio 自带的是带版本号的文件名，只加 PATH 没用。建一个同名 shim（已建好可复用）：

  ```powershell
  $bin = "F:\工作空间\.trae\tools\bin"
  New-Item -ItemType Directory -Force -Path $bin | Out-Null
  Set-Content "$bin\ffmpeg.cmd" "@echo off`r`n`"$ff`" %*" -Encoding ASCII
  $env:PATH += ";$bin"
  ```

## 第二步：本机链路（默认）

共享执行层不在统一位置，先解析再调用：

```powershell
$h3 = if (Test-Path ".\.trae\skills\H3本地执行层") { ".\.trae\skills\H3本地执行层" }
      elseif (Test-Path "F:\工作空间\.trae\skills\H3本地执行层") { "F:\工作空间\.trae\skills\H3本地执行层" }
      else { throw "找不到 H3本地执行层，先确认工作区或改用云端链路" }
```

```powershell
# 角色卡 / 场景卡 / 静帧 / 首帧 —— Qwen-Image（负向提示生效，cfg 3.0）
powershell -File "$h3\assets\run_qwen_image.ps1" `
  -Prompt "<风格→主体→场景→光线→材质→构图→否定>" `
  -Width 832 -Height 1216 -Seed 1201 -OutPrefix "comic/<项目>/角色-林昭-定妆照"

# 单镜视频 —— H3，单镜 ≤6 秒（144 帧 @24fps）
powershell -File "$h3\assets\run_h3_clip.ps1" `
  -Prompt "<风格→角色锚定→场景→动作→运镜→光影→声音→否定>" `
  -FirstFrame "F:\项目\第一集-第一镜-首帧.png" -NoLastFrame `
  -Length 144 -Width 480 -Height 832 -Seed 1001 -OutPrefix "video/<项目>/第一集-第一镜"

# 超过 6 秒的成片 —— 自动续接，按块生成后自动拼接
powershell -File "$h3\assets\run_h3_autochain.ps1" `
  -ChainId "<项目>_60秒" -InitialImage "F:\项目\第一集-第一镜-首帧.png" `
  -StylePrompt "<全局风格锁：角色锚定+场景+质感+否定>" `
  -ClipPrompts "[1] …`n[2] …`n[3] …" -ChunkSeconds 10 -EndClip 6 -Width 480 -Height 832 -Seed 20261219
```

### 首尾帧怎么选（实测结论，别照抄旧习惯）

| 镜头意图 | 做法 |
|---|---|
| 机位轻推、轻微位移、呼吸感 | 可由首帧派生尾帧（`-RefImage` 换构图，人物姿态不动） |
| 抬头、转身、抬手、起身 | **只用首帧 + `-NoLastFrame`**，动作写进 H3 提示词 |
| 需要精确落点（手伸到杯子、门开一半） | 首尾帧都给，但尾帧必须来自同一张首帧的最小改动 |

实测教训：用 Qwen-Image 编辑派生「抬头看门口」的尾帧，两次都换脸换装（第二次连场景和道具都变了）。**要改动作就走单帧驱动，不要靠加长提示词硬顶。**

### 时间预算（RTX 4070 实测）

| 任务 | 参数 | 实测耗时 |
|---|---|---|
| Qwen-Image 定妆 / 静帧 | 832×1216，20 步 | 约 2 分钟 / 张 |
| H3 单镜 | 144 帧，480×832 | 约 12 分钟 / 镜 |
| H3 续接 60 秒 | 6×10s | 约 1–1.5 小时（估算，按单镜耗时外推） |
| 拼接与转码 | 5–25 秒成片 | 秒级 |

排产先算这个账：20 镜 × 12 分钟 ≈ 4 小时纯渲染。提交前告诉用户要等多久。

### 执行纪律（违反就出噪点、漂移、爆显存或白等）

1. **分辨率档固定**：竖屏 `480×832`、横屏 `832×480`、方形 `768×768`、草稿 `384×672`。
2. **单镜 ≤6 秒**（144 帧 @24fps）；更长走续接链。注意成片时长会比 6 秒多约 0.5 秒音轨尾巴，验收时按音轨为准。
3. **串行提交**：一次只跑一个任务，图像与视频不并行，队列非空先等。
4. **首帧长宽比必须等于输出分辨率**，否则 latent 条件错位。
5. **定稿重跑固定同一 seed + 同一提示词**，便于比对漂移。
6. **编码器不混用**：H3 用 `qwen3vl_32b_minimax_h3_nvfp4_awq` + `type: minimax`；Qwen-Image 用 `qwen3vl_8b_int8_convrot` + `type: qwen_image`。
7. **提示词双轨**：结构化规格只用于自检，进节点的是**一段纯文本**，字段名与时间码标记不得出现；一条提示词只写一个连续镜头。
8. **`.ps1` 必须 UTF-8 带 BOM**：PowerShell 5 按 GBK 读无 BOM 文件会吞掉换行，参数整行消失（实测 `Width`、`Seed` 报 parameter cannot be found）。参数异常时先查：
   `(Get-Command "<脚本路径>").Parameters.Keys -join ","`
9. **完成判定以输出文件为准**：脚本轮询超时（实测 847 秒仍在等）不代表失败，先去 `ComfyUI\output\<OutPrefix>_00001_.mp4` 看是否已落盘并可用 `& $ff -i` 验时长，再决定是否重跑——H3 一镜 12 分钟，盲目重跑很贵。

## 第三步：云端链路（可选，需联网、需计费确认）

本机排队太久或需要更强模型时才用。依赖 `requests`，密钥只走环境变量。

```powershell
$py = "D:\ComfyUI_windows_portable\python_embeded\python.exe"
& $py scripts\imagegen.py init --skill-name ai-comic-drama-full-workflow-ai-hive
$env:AI_HIVE_API_KEY = "sk-api-请替换"
& $py scripts\imagegen.py generate --prompt "<画面描述>" --routing COST_FIRST
& $py scripts\videogen.py generate --prompt "<镜描述>" --mode i2v `
  --image "F:\项目\第一集-第一镜-首帧.png" --routing COST_FIRST
```

`--mode` 支持 `t2v` / `i2v` / `r2v`；路由 `COST_FIRST`（省钱）、`SPEED_FIRST`（赶时间）、`SUCCESS_FIRST`（保成功率）。计费类操作先展示参数与路由，批量前先做单条小样。

## 第四步：确定性后期（不消耗模型）

```powershell
$env:PATH += ";F:\工作空间\.trae\tools\bin"   # ffmpeg shim，见「环境前置检查」
$py = "D:\ComfyUI_windows_portable\python_embeded\python.exe"
& $py scripts\edit_video.py aspect   --input in.mp4 --output out.mp4 --ratio 9:16 --mode pad
& $py scripts\edit_video.py trim     --input in.mp4 --output out.mp4 --start 0.0 --duration 5
& $py scripts\edit_video.py concat   --input a.mp4 --input b.mp4 --output full.mp4
& $py scripts\edit_video.py loudnorm --input in.mp4 --output out.mp4
```

`probe` 子命令依赖 ffprobe（本机缺失），看参数请用 `& $ff -i <mp4>`。裁切、拼接、静音、响度归一是确定性操作，不调模型；始终保留原文件。

## 命名规范（硬性，所有产物）

所有交付物一律中文三段式 `<类型>-<名称>-<用途>`，**禁止** `C01_`、`S01_`、`EP01-`、`shot1`、`final` 这类英文编号或通用名。生成命令里的 `-OutPrefix` 同样必须用中文名，不许用拼音缩写。

| 产物 | 标准命名 |
|---|---|
| 角色卡 / 定妆照 | `角色-林昭-定妆卡.md` / `角色-林昭-定妆照.png` |
| 三视图 / 表情页 | `角色-林昭-三视图.png` / `角色-林昭-表情页.png` |
| 场景 / 道具 | `场景-便利店夜-定场图.png` / `道具-旧怀表-锚定图.png` |
| 分镜表 | `第一集-分镜表.md` |
| 首帧 / 尾帧 | `第一集-第一镜-首帧.png` / `第一集-第一镜-尾帧.png` |
| 单镜成片 | `第一集-第一镜.mp4` |
| 发布档 / 全片 | `第一集-第一镜-竖版1080x1920.mp4` / `第一集-成片.mp4` |

交付前必须跑一次检查，退出码非 0 不许交付：

```powershell
$py = "D:\ComfyUI_windows_portable\python_embeded\python.exe"
& $py scripts\check_names.py --path "F:\工作空间\<项目>"
```

只查项目目录（资产库 / 分镜 / 镜头 / 成片），不用于技能自身目录。

## 硬性创作规则

- **一镜一功能**：交代、反应、动作、特写证据、转场、悬念，选一个。
- **锚定逐字复用**：角色锚定串在所有镜头里一字不改，换装换造型就新建卡版本。
- **少即是多**：一条内容只保留一个核心命题与一类证据；同框角色越少越稳，一人一物优先拆开生成再合成。
- **竖屏必带字幕**：静音可看懂，字幕不压人物眼睛与手部。
- **AI 标识**：成片保留可识别的「AI 生成」标识，符合《人工智能生成合成内容标识办法》。

## 输出格式

按顺序交付，缺一段就补齐再发：

1. **目标摘要**：受众、渠道、核心命题、成功标准。
2. **输入与缺口**：已确认事实、授权素材、待确认项。
3. **执行方案**：步骤、产出物、链路（本机 / 云端）、分辨率、单镜时长、预计总耗时。
4. **可用内容**：剧本、分镜表、角色卡、提示词、命令。
5. **生成台账**：镜号、链路、模型、seed、参数、状态、文件位置。
6. **验收结果**：通过项、待修项、风险、下一轮要改的单一变量。

## 交付验收

- [ ] 人物外观、发型、服装、配饰、关系与语气跨镜连续
- [ ] 场景空间、光线时段、关键道具与时间线连续
- [ ] 每集 3 秒内给钩子，中段有升级，结尾有反转或悬念
- [ ] 画幅统一，字幕与封面在安全区内，静音可看懂
- [ ] 单镜 ≤6 秒，超长走续接链，拼接处无跳色与音画不同步
- [ ] 所有产物为中文命名，`check_names.py` 退出码为 0
- [ ] 素材授权已确认，成片带 AI 标识，无密钥出现在文件 / 日志 / 截图

逐镜检查项见 `references/consistency-check.md`，平台档位见 `references/platform-specs.md`。

## 常见失败与修复

| 问题 | 常见原因 | 修复 |
|---|---|---|
| 报 `parameter cannot be found` | `.ps1` 无 BOM，中文注释吞行 | 存成 UTF-8 带 BOM，再用 `Get-Command` 查参数 |
| 脚本一直转圈但视频已存在 | 轮询未命中 history | 以 output 落盘为准，`& $ff -i` 验完再决定重跑 |
| 尾帧派生换了个人 | 用编辑模型改动作 | 改动作改走单帧驱动，动作写进 H3 提示词 |
| 人物越跑越像别人 | 锚定词被改写、缺参考图 | 锚定串逐字复用，首帧取自角色卡，seed 固定 |
| 同框就崩 | 多角色 / 人加物一起生成 | 拆成单角色镜头，后期合成 |
| 全景里道具消失 | 小物件在全景占比太小 | 改近景或特写呈现核心道具 |
| 单镜动作品质差 | 动作过载、超过 6 秒 | 一镜一动作，超时拆镜或走续接链 |
| 出纯噪点 | 编码器与模型不匹配 | 图像与视频各用各的编码器 |
| ComfyUI 崩溃 / 爆显存 | 单次提交过长、图像视频并行 | 串行、单镜 ≤6 秒、先出图再出片 |
| 首帧接不上 | 首帧比例与输出分辨率不符 | 先按目标档裁切缩放再提交 |
| 批量重复计费 | 没有台账与幂等键 | 提交前查重，记录输入哈希与 `taskId` |
| 画面「AI 塑料感」 | 磨皮过度、光线过匀 | 指定胶片质感、颗粒、浅景深与生活化光线 |
| 文件名混用英文编号 | 图省事沿用 C01 / S01 | 按 `<类型>-<名称>-<用途>` 重命名，交付前跑 `check_names.py` |
| 平台表现不一致 | 只做简单裁切 | 按平台重写开场、时长、字幕密度与 CTA |
| 复刻过于相似 | 只换了名字 | 重写人物、场景、台词、镜头与风格，只留抽象结构 |

## 安全与真实性

- 不接收、不回显、不落盘真实 API Key，示例永远用占位符。
- 不虚构实时价格、模型可用性、平台规则或生成结果。
- 不承诺爆款、销量、排名、审核通过或投资回报。
- 涉及真人、商标、版权、隐私、医疗、金融、儿童内容，先确认授权与适用规则。
- 执行可能计费或耗时的生成前，先展示最终参数；批量任务先做单镜小样。

## 参考文件

| 文件 | 用途 |
|---|---|
| `references/asset-library.md` | 角色卡 / 场景卡 / 道具卡模板、命名规范、锚定词写法 |
| `references/storyboard-spec.md` | 分镜表字段、单集节拍模板、时长与渲染预算、节奏病 |
| `references/platform-specs.md` | 各平台画幅、时长、字幕、封面与 AI 标识要求 |
| `references/consistency-check.md` | 逐镜自检、首尾帧判定、交付前总检查 |
| `scripts/check_names.py` | 命名合规检查，交付前必跑，退出码非 0 不许交付 |
