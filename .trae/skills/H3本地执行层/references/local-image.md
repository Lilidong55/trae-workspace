# 本机 ComfyUI 图像生成（Qwen-Image）

图像链路与 H3 视频链路共用同一台 ComfyUI，但模型、编码器与采样参数完全独立。**两套编码器不能混用**：混用会输出纯噪点。

## 环境与模型

| 角色 | 文件名 | 目录 |
|---|---|---|
| 扩散模型 | `qwen_image_2.1_bf16.safetensors`（`weight_dtype: fp8_e4m3fn`） | `models\diffusion_models` |
| 文本/视觉编码器 | `qwen3vl_8b_int8_convrot.safetensors`（`type: qwen_image`） | `models\text_encoders` |
| VAE | `qwen_image_2.1_vae_bf16.safetensors` | `models\vae` |

- ComfyUI 根目录 `D:\ComfyUI_windows_portable\ComfyUI`，API `http://127.0.0.1:8188`。
- 参考图必须先放进 `{ComfyRoot}\input`，脚本会自动拷贝成固定名 `qwen_ref.png`。
- 产物落在 `{ComfyRoot}\output\<OutPrefix>_00001.png`。

## 节点链（`assets/qwen_image_t2i.json`）

```
UNETLoader(ckpt) ──┐
CLIPLoader(clip) ──┼→ TextEncodeQwenImage21(enc: prompt, negative_prompt, resolution, images?) 
VAELoader(vae) ────┘        ├→ CONDITIONING positive (0)
                            ├→ CONDITIONING negative (1)
                            └→ LATENT samples (2) ─→ LatentUpscale(up) ─→ KSampler(ks)
KSampler(ks) ─→ VAEDecode(dec) ─→ SaveImage(save)
```

- `enc.images.image_1` 是可选输入：给了参考图即「参考图 + 文本」改图，不给就是纯文生图。
- `up` 决定输出尺寸，注意它工作在 **latent 空间**，宽高取输出像素的一半。

## 参数速查

| 参数 | 默认 | 说明 |
|---|---|---|
| `-Prompt` | 必填 | 单段自然语言描述，中英文都可 |
| `-Negative` | 内置通用负向 | 采样器 cfg=3.0，**负向提示是生效的**（与 H3 不同） |
| `-RefImage` | 空 | 参考图路径；给了就走参考图改图，长宽比尽量与输出一致 |
| `-Width/-Height` | 832 / 1472 | 输出像素尺寸，必须偶数 |
| `-Resolution` | 1024 | 编码器内部基准分辨率，不是输出尺寸 |
| `-Seed` | 0 | 0 = 随机；定稿重跑必须固定 |
| `-Steps` | 20 | `euler` + `simple`，denoise 1.0 |
| `-Cfg` | 3.0 | 低于 2 会松、高于 5 会焦 |
| `-OutPrefix` | qwen/img01 | 建议 `<项目>/角色_Mia`、`<项目>/场景_厨房_日` |
| `-ComfyRoot` | `D:\ComfyUI_windows_portable\ComfyUI` | 路径不同时覆盖 |
| `-TimeoutMin` | 60 | 轮询上限 |
| `-DryRun` | 关 | 只打印提交体，不真的下单 |

## 常用尺寸

| 用途 | 输出像素 | latent |
|---|---|---|
| 竖屏参考（默认） | 832 × 1472 | 416 × 736 |
| 横屏参考 | 1472 × 832 | 736 × 416 |
| 方形参考 | 1024 × 1024 | 512 × 512 |
| 竖屏 9:16 精确 | 928 × 1664 | 464 × 832 |

**给 H3 当首帧的图，长宽比必须等于 H3 输出分辨率**：480×832 竖屏、832×480 横屏、768×768 方形。比例不一致就先裁切或缩放，否则 H3 的 latent 条件会错位。

## 用法

```powershell
# 文生图
powershell -File assets\run_qwen_image.ps1 `
  -Prompt "<单段画面描述：风格→主体→场景→光线→材质→构图→否定>" `
  -Width 832 -Height 1472 -Seed 1201 `
  -OutPrefix "3dshort/角色_Mia"

# 参考图改图（保角色 / 保产品）
powershell -File assets\run_qwen_image.ps1 `
  -Prompt "<以参考图中的同一人物，按下面描述重新构图：…>" `
  -RefImage "F:\项目\mia_ref.png" `
  -Width 832 -Height 1472 -Seed 1201 `
  -OutPrefix "3dshort/角色_Mia_卡面"
```

## 提示词写法

单段、连续、具体。骨架：**风格前缀 → 主体身份锚定 → 场景与地标 → 动作/姿态 → 镜头与构图 → 光影与质感 → 画面比例 → 否定约束**。

- 角色卡：把年龄段、身材、发型、服饰色、签名道具写成重复锚定句，跨图跨视频才稳定。
- 场景卡：只写环境，不写人；固定地标（门框、中岛、树、邮筒）要给出屏幕位置。
- 负向提示生效，但仍建议在正向里把「不要什么」说清楚（如「画面里没有人物」）。

## 已知坑

1. **编码器混用**：图像必须 `qwen3vl_8b_int8_convrot` + `type: qwen_image`；H3 必须 `qwen3vl_32b_minimax_h3_nvfp4_awq` + `type: minimax`。串了就是噪点或黑图。
2. **尺寸算错**：`up` 是 latent 空间，写像素值会得到双倍尺寸或 OOM。脚本已按输出像素自动折半。
3. **cfg 与负向**：图像 cfg=3.0 负向生效；H3 cfg=1.0 负向不生效。不要把两者的提示词纪律互相套用。
4. **串行**：参考图节点用固定文件名 `qwen_ref.png`，多任务并行会互相覆盖。一次一张，跑完再下一张。
5. **显存**：1472 长边 + 20 步在 RTX 4070 上约 1 分钟内；同时挂 H3 任务会 OOM，图像与视频任务要排队执行。
6. **输出名冲突**：`SaveImage` 同名会自动加序号；定稿后按 `-OutPrefix` 归档到项目目录，不要靠序号区分版本。
