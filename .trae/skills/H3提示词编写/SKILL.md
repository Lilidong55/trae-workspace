---
name: "H3提示词编写"
description: "编写 MiniMax H3 视频生成提示词，覆盖 T2VA、I2VA、FL2VA、L2VA、Ref2VA 五种输入模式：把多模态请求改写成 H3 标准提示结构，组织 integrated_multimodal_description、overall_soundscape、non_diegetic_music，对齐首/尾帧，或为图像、视频、音频定义参考标签。当用户需要写或改写 H3 视频提示词、做关键帧对齐、写全参考（Ref2VA）六段式改写时调用。"
---

# H3 提示词编写

本技能把用户的文字、图片、视频、音频素材，改写成 MiniMax H3 可直接消费的结构化视频提示词。核心原则：**提示词正文用英文写，对白/歌词/画面可见文字保留原语言；字段名、字段顺序、标签、时间码记法严格按参考文档执行。**

## 工作流程

1. 先判定输入模式：T2VA、I2VA、FL2VA、L2VA，或全参考模式 Ref2VA。
2. 文本/关键帧类模式（T2VA、I2VA、FL2VA、L2VA）：读 `references/base-en.txt`，按其中「最终提示词结构」组装。
3. 全参考模式（Ref2VA）：读 `references/ref-en.txt`，按六段式改写格式输出。
4. 严格复用所选指南里的字段名、段落顺序、参考标签与时间码记法，不要自创字段或调换顺序。

## 各输入模式

- **T2VA**（纯文本）：完全依据文本搭建整条音画时间线，无图像对齐指令。
- **I2VA**（首帧）：以首帧为 0.00 秒真实画面，向前发展剧情；先立住风格、主体、构图与场景锚点，再写后续动作。
- **FL2VA**（首尾帧）：描述从首帧到尾帧之间的连续路径，主体运动、姿态变化、物体操作、构图演进、光线过渡都要连贯；通常单镜头便于模型插值。
- **L2VA**（尾帧）：从尾帧反推一个合理的前置状态，再描述人物、物体、镜头如何逐步收敛到尾帧。

三种共享核心字段按 `references/base-en.txt` 给出的顺序出现：`integrated_multimodal_description` → `overall_soundscape` → `non_diegetic_music`。

## 全参考模式（Ref2VA）

Ref2VA 改写固定使用六段，顺序为：`subject_definitions` → `summary` → `retention_analysis` → `detailed_description` → `overall_soundscape` → `non_diegetic_music`。参考标签在所有段落中保持一致，不能中途换名或出现未定义标签。标签规则、保留度分析与完整示例见 `references/ref-en.txt`。

## 输出规则

- 改写正文用英文书写；对白、歌词、画面中可见的文字保留其原语言。
- 每个镜头都要交代：构图、主体、环境、动作、镜头运动、声音，以及被引用素材出现的准确时间点。
- 不写剧情梗概，不使用未定义的参考标签，不写与目标时长不匹配的时间轴。
- 描述总时长必须与请求的视频长度一致（4–15 秒）。

## 本地 ComfyUI 落地

本技能输出的结构化提示词是**创意规格与自检依据**，不等于可直接提交的节点输入。要在本机 ComfyUI 跑出视频时：

- 按 `../H3本地执行层/references/prompt-mapping.md` 转成**单段本地提示词**，写入 `MiniMaxH3ImageToVideo.prompt`。
- **字段名不可原样入节点**：把 `integrated_multimodal_description:`、`overall_soundscape:` 这类字段名贴进节点，画面里会真的出现这串字；`[Shot N]`、`00:03.500` 这类标记改写成「随后 / 接着 / 与此同时」。
- `non_diegetic_music` 不进节点：本地 H3 只产同期声，配乐在剪辑阶段叠加。`retention_analysis` 只作自检表，同样不入节点。
- 对白保留原语言，写成「角色用低沉语气说：『……』」；本地不烧字幕，字幕后期加。
- 时长与拆块：本地单镜上限 6 秒（144 帧，fps 24）；超长的规格拆成多条单镜或续接链的多个 `[N]` 块，一块只写一个连续镜头。
- 执行入口：`../H3本地执行层`（`../H3本地执行层/assets/run_h3_clip.ps1` 跑单镜、`../H3本地执行层/assets/run_h3_autochain.ps1` 跑长视频续接），横屏 832×480 / 竖屏 480×832 / 方形 768×768、首帧比例一致、固定 seed、串行提交等纪律见该技能的 SKILL.md；参数速查见 `../H3本地执行层/references/comfyui-h3.md`（本机副本见 [references/comfyui-h3.md](references/comfyui-h3.md)）。

## 提高成片质量的要点

- 参考标签全程统一（如 `<Picture 1>`、`<Video 1>`、`<Audio 1>`），每个标签都能在素材列表里找到定义。
- 用具体可拍、可听的细节替代 `cinematic`、`beautiful` 这类空泛形容词。
- 镜头运动写成镜头内的自然英文动作句（运动类型 + 幅度 + 速度），不要堆成一串标签。
- 使用关键帧（I2VA / FL2VA / L2VA）时，明确说明首帧和/或尾帧如何接入时间线。
- 转场必须有新信息（主体、空间、状态、视角或时间变化）；只是拉近或轻微换角度，优先用运镜而不是切镜。

## 参考文件

- `references/base-en.txt`：T2VA / I2VA / FL2VA / L2VA 的完整写法指南（中文译本，提示词模板与术语保留英文原值）。
- `references/ref-en.txt`：Ref2VA 六段式改写规范、标签规则、保留度分析与完整示例（中文译本，提示词正文保留英文）。

## 产物命名（硬性）

本技能所有输出文件（图片、视频、字幕、音频、成片与中间产物）一律中文三段式 `<类型>-<名称>-<用途>`，**禁止** `C01_`、`S01_`、`EP01-`、`shot1`、`final` 这类英文编号或通用名；生成命令的输出前缀同样写中文。若前文示例与本条冲突，以本节为准。

示例：`角色-林昭-定妆照.png`、`场景-便利店夜-定场图.png`、`第一集-第一镜-首帧.png`、`第一集-第一镜.mp4`、`第一集-成片-竖版1080x1920.mp4`、`第一集-字幕.srt`。

交付前自检，退出码非 0 不许交付：

```powershell
& "D:\ComfyUI_windows_portable\python_embeded\python.exe" "F:\工作空间\.trae\skills\H3本地执行层\assets\check_names.py" --path "<项目目录>"
```
