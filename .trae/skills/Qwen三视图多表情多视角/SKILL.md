---
name: Qwen三视图多表情多视角
description: 本机 ComfyUI 的 Qwen-Image 2.1 角色资产工作流，一张参考图一次出齐四视图、四表情、三姿势并自动拼接成一张角色设定图。当需要给角色做定妆三视图、表情页、多视角动作参考或跨镜角色一致性锚定时调用。不用于场景卡文生图与视频生成。
---

# Qwen Image 2.1 三视图 + 多表情 + 多视角

一条参考图驱动的角色资产流水线：同一个角色，同时产出**四视图 turnaround、四表情特写、三姿势动作参考**，三行纵向拼成一张角色设定图，直接当定妆页、表情页与后续图生视频的角色锚定参考。

## 何时调用

- 新角色定妆：需要正面/侧面/背面 + 表情 + 动作的一站式角色卡
- 已有角色漂移，需要重新生成统一的参考资产
- 图生视频前要先锁角色长相与服饰
- 需要给分镜师/剪辑师一份可对照的角色设定页

## 能力边界

| 做 | 不做 |
|---|---|
| 同角色四视图、四表情、三姿势，自动拼接 | 场景卡、空镜、产品图（走 `H3本地执行层` 的 `run_qwen_image.ps1`） |
| 白底棚拍风格角色资产 | 视频生成、配乐、字幕 |
| 单张参考图 + 文本改图 | 多角色同框、换装换脸专项编辑 |

## 运行前检查

1. ComfyUI 已启动：`Invoke-RestMethod http://127.0.0.1:8188/queue`（根目录 `D:\ComfyUI_windows_portable\ComfyUI`）。
2. 参考图放进 `{ComfyRoot}\input`，文件名与 LoadImage 节点一致（默认 `3.png`）。
3. 三段模型齐全（见下表），缺任一节点会直接报红。

| 角色 | 文件 | 目录 |
|---|---|---|
| 扩散模型 | `qwen_image_2.1_bf16.safetensors` | `models\diffusion_models` |
| 文本/视觉编码器 | `qwen3vl_8b_int8_convrot.safetensors`（`type: qwen_image`） | `models\text_encoders` |
| VAE | `qwen_image_2.1_vae_bf16.safetensors` | `models\vae` |

**编码器不可混用**：图像统一 `qwen3vl_8b_int8_convrot` + `type: qwen_image`；串成 H3 的 `qwen3vl_32b_*` 会出纯噪点。

## 打开工作流

在 ComfyUI 工作流列表打开 **Qwen Image 2.1_三视图+多表情+多视角**。若本地库里没有，导入本技能资产 [qwen21_三视图多表情多视角.json](file:///f:/工作空间/.trae/skills/Qwen三视图多表情多视角/assets/qwen21_%E4%B8%89%E8%A7%86%E5%9B%BE%E5%A4%9A%E8%A1%A8%E6%83%85%E5%A4%9A%E8%A7%86%E8%A7%92.json)。

改三个地方就能跑：**LoadImage 换参考图 → PrimitiveFloat「分辨率大小（2~4）」→ 三段 JjkText 提示词**。

## 节点链

```text
UNETLoader ─┐
CLIPLoader ─┼→ QwenImage21Cache ─┬→ TextEncodeA(四视图) ─┐
VAELoader ──┘                    ├→ TextEncodeB(四表情) ─┼→ 三个 KSampler ─→ 三个 VAEDecode
                                 └→ TextEncodeC(三姿势) ─┘        │
LoadImage(参考图) ──→ 三个 TextEncode 的 images 输入              │
ResolutionSelector(16:9, 3MP, 32) → EmptyLatent ──→ Switch ───────┘
三个解码结果 → ImageStitch(down) ×2 → SaveImage(qwen21-r-3)
```

- 三条分支共用同一个参考图、同一套模型、同一组采样参数，只有提示词不同。
- `ComfySwitchNode` 是**latent 来源开关**（`switch=true`）：`True` 取 `on_true`，走 `EmptyLatentImage`，画幅由 `ResolutionSelector` 决定；`False` 取 `on_false`，改用 `TextEncodeQwenImage21` 第三个输出 `latent`，画幅按参考图尺寸。它**不会**把这一行从拼图里去掉，所以想少出一行必须同时断开 `ImageStitch` 的 image2 输入。
- `ImageStitch` 两次纵向拼接，顺序固定：**第一行四视图 → 第二行四表情 → 第三行三姿势**，间距 8、白底、自动对齐尺寸。
- 成品是单张长图：默认 3MP、16:9、32 对齐时每行 **2368 × 1344**，整张约 **2368 × 4048**。

## 参数速查

| 节点 | 参数 | 值 | 说明 |
|---|---|---|---|
| UNETLoader | unet_name | `qwen_image_2.1_bf16.safetensors` | — |
| CLIPLoader | type | `qwen_image` | 不可改成 minimax |
| TextEncodeQwenImage21 | resolution | 1280 | 编码器基准分辨率，不是输出尺寸 |
| ResolutionSelector | aspect_ratio | `16:9 (Widescreen)` | 每行画幅 |
| ResolutionSelector | megapixels | 由 PrimitiveFloat「分辨率大小（2~4）」控制，默认 3 | 2~4：2 快、4 细节多但易糊；3 → 2368×1344 |
| ResolutionSelector | multiple | 32 | 宽高对齐到 32 的倍数 |
| KSampler ×3 | steps / cfg | 25 / 1.0 | cfg=1.0 时**负向提示不生效** |
| KSampler ×3 | sampler / scheduler | `euler` / `beta` | 不要换 dpmpp，人物结构容易散 |
| KSampler ×3 | denoise | 1.0 | 全重绘 |
| KSampler ×3 | seed | randomize | 定稿后记下 seed，重跑沿用 |
| QwenImage21Cache | mode / dtype | `auto` / `default` | 三条分支共享缓存，改 prompt 后需重新执行 |
| SaveImage | filename_prefix | `qwen21-r-3` | 建议改成 `角色资产/<角色名>_定妆v1` |

## 三段提示词模板

三段都必须是「图片1角色：…」开头，编码器靠这个绑定参考图。默认模板已内置一致性兜底句，按角色替换表情/姿势描述即可。

**A 四视图（第 1 行）**

```text
图片1角色视角安排：同一个角色，四个视角横向并排——最左侧是大尺寸脸部特写，中间正面全身，右侧侧面全身，最右背面全身，统一人物长相。
背景与画质：干净白色纯色影棚背景，柔和均匀的棚拍柔光，8K 高清，皮肤质感细腻，全身完整入镜，四肢结构正常，人物长相统一、画风一致，画面干净无水印无文字。
```

**B 四表情（第 2 行）**

```text
图片1角色：同一个角色，四个表情横向并排，特写角度看向镜头。
最左边是特写脸部表情闭眼害羞。
左2是特写脸部表情高兴开心。
右2是特写脸部表情悲伤哭泣。
最右边是特写脸部表情生气愤怒。
背景与画质：干净白色纯色影棚背景，柔和均匀的棚拍柔光，8K 高清，皮肤质感细腻，全身完整入镜，四肢结构正常，人物长相统一、画风一致，画面干净无水印无文字。
```

**C 三姿势（第 3 行）**

```text
图片1角色：同一个角色，三个视角动作姿势横向并排。
最左侧是侧颜回头微笑，中间是跪坐在地上，最右侧是特写俯视角度。
背景与画质：干净白色纯色影棚背景，柔和均匀的棚拍柔光，8K 高清，皮肤质感细腻，全身完整入镜，四肢结构正常，人物长相统一、画风一致，画面干净无水印无文字。
```

写法要点：

- 数量词写死（四个/三个），并给每个位置编号（最左/左2/右2/最右），模型才不会多画或少画。
- cfg=1.0，**否定词要写进正向**（如「无水印无文字」「四肢结构正常」），别指望负向节点。
- 表情与姿势只描述可被单帧捕捉的状态，不写动作过程与运镜。
- 服饰、发型、年龄段等身份锚定词加进三段开头，三行才不会换人。

## 出图后验收

1. 三行是否同一张脸、同一套服装、同一画风。
2. 每行人数是否正确（4 / 4 / 3），有没有多出人物或半个人。
3. 手指、四肢、脖子结构是否正常，脸部是否崩坏。
4. 是否为纯白背景、无文字水印、无边框阴影。
5. 不满意时：固定 seed 换一句描述重抽；仍漂移就降 megapixels 到 2~2.5。

## 已知坑

1. **参考图质量决定一切**：正脸清晰、光线均匀、单人、无遮挡、无强逆光；半身或全身图最稳，糊图和证件照拼图会直接带偏长相。
2. **换参考图就是换人**：同一角色跨批次必须沿用同一张参考图，不要中途换图。
3. **Switch 关了不等于删行**：False 只是把画幅换成参考图尺寸的 latent，该行仍会被渲染并拼进去；要删行得同时断开 ImageStitch 的 image2。
4. **three 分支共用 seed 随机**：一次出图三行各自随机，重跑会全变；定稿时把三个 KSampler 的 seed 一起固定。
5. **3MP 以上易糊**：RTX 4070 上 3~4MP 会慢且细节反而糊，2~2.5MP 出得又快又稳。
6. **改 prompt 不重跑缓存**：QwenImage21Cache 会复用编码结果，改完提示词要整图重跑一次。
7. **输出名递增**：SaveImage 同名自动加序号，定稿后按 `filename_prefix` 归档，别靠序号区分版本。
8. **对外发布**：按规范标注「AI 生成」，画面角落保留可识别标识。
9. **依赖两个非核心件**：`JjkText` 来自 `ComfyUI-Jjk-Nodes`，没装就换成任意字符串节点（原生多行文本）后连线到 `prompt`；`QwenImage21Cache`、`TextEncodeQwenImage21` 需 ComfyUI 0.36+ 的 Qwen-Image 2.1 支持，版本过低会整条链报红。

## 与后续链路对接

- 定妆图确认后，用 `H3本地执行层` 的 `run_qwen_image.ps1 -RefImage <三视图>` 生成角色卡、静帧与首帧，保持同一角色。
- 给 H3 当首帧时必须裁切/缩放到 480×832、832×480 或 768×768，比例不符会 latent 错位。
- 图像与视频任务排队执行，不要同一张显卡并行。

## 参考文件

- [qwen21_三视图多表情多视角.json](file:///f:/工作空间/.trae/skills/Qwen三视图多表情多视角/assets/qwen21_%E4%B8%89%E8%A7%86%E5%9B%BE%E5%A4%9A%E8%A1%A8%E6%83%85%E5%A4%9A%E8%A7%86%E8%A7%92.json)：工作流本体（UI 格式），可直接导入 ComfyUI。
- `H3本地执行层` 的 `references/local-image.md`：Qwen-Image 图像链路模型、尺寸与提示词骨架。

## 产物命名（硬性）

本技能所有输出文件（图片、视频、字幕、音频、成片与中间产物）一律中文三段式 `<类型>-<名称>-<用途>`，**禁止** `C01_`、`S01_`、`EP01-`、`shot1`、`final` 这类英文编号或通用名；生成命令的输出前缀同样写中文。若前文示例与本条冲突，以本节为准。

示例：`角色-林昭-定妆照.png`、`场景-便利店夜-定场图.png`、`第一集-第一镜-首帧.png`、`第一集-第一镜.mp4`、`第一集-成片-竖版1080x1920.mp4`、`第一集-字幕.srt`。

交付前自检，退出码非 0 不许交付：

```powershell
& "D:\ComfyUI_windows_portable\python_embeded\python.exe" "F:\工作空间\.trae\skills\H3本地执行层\assets\check_names.py" --path "<项目目录>"
```
