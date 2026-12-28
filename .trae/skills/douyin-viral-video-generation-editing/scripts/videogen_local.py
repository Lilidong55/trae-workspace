#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地后端：把本 Skill 的生成请求落到本机 ComfyUI（Qwen-Image + MiniMax H3）。

不访问 AI Hive，不发任何外网请求。云端脚本 videogen.py 保持原样不动。

用法：
  python videogen_local.py --mode t2v --prompt "商品展示画面描述" --seed 1201 ^
      --out-prefix "抖音测试片/商品展示" --output-dir "F:\\工作空间\\抖音本地测试"

模式：
  t2v        先由 Qwen-Image 出竖屏首帧，再由 H3 生成视频
  i2v        已有首帧，直接用 H3 生成视频（--first-frame 或 --image）
  first_last 首尾帧都由你提供，H3 双帧驱动
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_LOCAL_ASSETS = r"F:\工作空间\.trae\skills\H3本地执行层\assets"
DEFAULT_COMFY_ROOT = r"D:\ComfyUI_windows_portable\ComfyUI"
DEFAULT_SERVER = "http://127.0.0.1:8188"
FPS = 24
MAX_SECONDS = 6.0


def log(msg):
    print(f"[local] {msg}", flush=True)


STITCH_SCRIPT = Path(__file__).resolve().parent / "stitch_clips.py"


def repair_seams(clips, dest, tail_pad=0.8, gain_db=-2.0, crf=18, fix_audio=True, dry_run=False):
    """调用独立脚本 stitch_clips.py 完成拼接与接缝修音，本文件不再实现该逻辑。"""
    if not STITCH_SCRIPT.is_file():
        raise SystemExit(f"拼接脚本缺失：{STITCH_SCRIPT}")
    cmd = [sys.executable, str(STITCH_SCRIPT), "--output", str(dest),
           "--tail-pad", str(tail_pad), "--gain", str(gain_db), "--crf", str(crf)]
    if not fix_audio:
        cmd.append("--no-audio-fix")
    if dry_run:
        cmd.append("--dry-run")
    cmd += [str(c) for c in clips]
    log("拼接修音：" + " ".join(cmd))
    if dry_run:
        return
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"拼接修音失败：{(r.stderr or r.stdout)[-600:]}")
    log(f"修音成片：{dest}")


def queue_state(server):
    import json
    import urllib.request
    with urllib.request.urlopen(f"{server}/queue", timeout=10) as r:
        data = json.loads(r.read().decode("utf-8"))
    return len(data.get("queue_running", [])), len(data.get("queue_pending", []))


def wait_idle(server, max_minutes=180, dry_run=False):
    """本地下单脚本用固定输入文件名，队列里已有别家任务时插队会互相覆盖素材。"""
    if dry_run:
        return
    t0 = time.time()
    while time.time() - t0 < max_minutes * 60:
        try:
            running, pending = queue_state(server)
        except Exception as exc:  # ComfyUI 没起来
            raise SystemExit(f"连不上 ComfyUI（{server}）：{exc}")
        if running == 0 and pending == 0:
            return
        if int(time.time() - t0) % 60 < 6:
            log(f"队列未空闲（运行 {running} / 等待 {pending}），等待中 …")
        time.sleep(5)
    raise SystemExit(f"等待 {max_minutes} 分钟队列仍被占用，先确认 ComfyUI 里的其他任务。")


def run_ps(script, argv, dry_run=False):
    """调用本地 PowerShell 下单脚本，实时打印输出。"""
    cmd = [
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", script,
    ] + argv
    printable = " ".join(f'"{a}"' if " " in str(a) else str(a) for a in cmd)
    if dry_run:
        log("DRY-RUN 命令：" + printable)
        return 0
    log("执行：" + printable)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    for line in proc.stdout:
        print("    " + line.rstrip(), flush=True)
    proc.wait()
    return proc.returncode


def newest_file(folder, pattern):
    folder = Path(folder)
    if not folder.is_dir():
        return None
    hits = [p for p in folder.glob(pattern) if p.is_file()]
    if not hits:
        return None
    return max(hits, key=lambda p: p.stat().st_mtime)


def main():
    ap = argparse.ArgumentParser(description="抖音短视频 Skill 本地 ComfyUI 后端")
    ap.add_argument("--mode", choices=["t2v", "i2v", "first_last", "long", "fix"], required=True)
    ap.add_argument("--prompt", default="", help="画面与表演描述，单段；long 模式下作为全局风格锁")
    ap.add_argument("--clips", nargs="*", default=None, help="fix 模式输入：按顺序给出分块 mp4")
    ap.add_argument("--fix-audio", dest="fix_audio", action="store_true", default=True, help="long 模式生成后自动修接缝静音（默认开）")
    ap.add_argument("--no-fix-audio", dest="fix_audio", action="store_false", help="关闭接缝修音，直接拷原成片")
    ap.add_argument("--audio-gain", type=float, default=-2.0, help="修音时的增益，dB；默认 -2 防削波")
    ap.add_argument("--image", nargs="*", default=None, help="参考图/首帧图")
    ap.add_argument("--first-frame", default=None)
    ap.add_argument("--last-frame", default=None)
    ap.add_argument("--clip-prompts", default=None, help="long 模式必填，分块提示词用 | 或换行分隔")
    ap.add_argument("--chunk-seconds", type=float, default=5.0, help="long 模式每块秒数")
    ap.add_argument("--chain-id", default=None, help="long 模式的续接任务 ID，必须 ASCII；留空自动从 out-prefix 生成")
    ap.add_argument("--width", type=int, default=480)
    ap.add_argument("--height", type=int, default=832)
    ap.add_argument("--seconds", type=float, default=5.0, help="成片秒数，上限 6")
    ap.add_argument("--seed", type=int, default=0, help="0 = 随机；定稿重跑必须固定")
    ap.add_argument("--image-seed", type=int, default=0)
    ap.add_argument("--image-steps", type=int, default=20)
    ap.add_argument("--video-steps", type=int, default=20)
    ap.add_argument("--out-prefix", default="douyin_test/clip01", help="ComfyUI 输出前缀")
    ap.add_argument("--output-dir", default=None, help="成片额外拷贝的目标目录")
    ap.add_argument("--local-assets", default=DEFAULT_LOCAL_ASSETS)
    ap.add_argument("--comfy-root", default=DEFAULT_COMFY_ROOT)
    ap.add_argument("--server", default=DEFAULT_SERVER)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.width % 2 or args.height % 2:
        raise SystemExit("宽高必须是偶数")
    if args.mode != "long" and args.seconds > MAX_SECONDS:
        raise SystemExit(
            f"本地单镜上限 {MAX_SECONDS}s（144 帧 @24fps）。"
            "更长成片请用 --mode long 走分块续接。"
        )
    if args.mode == "long" and not args.clip_prompts:
        raise SystemExit("long 模式需要 --clip-prompts，分块用 | 或换行分隔")
    if args.mode != "fix" and not args.prompt:
        raise SystemExit("需要 --prompt")
    if args.mode == "fix" and not args.clips:
        raise SystemExit("fix 模式需要 --clips，按顺序给出分块 mp4")
    if args.mode == "fix" and not args.output_dir:
        raise SystemExit("fix 模式需要 --output-dir")

    prefix_path = Path(args.out_prefix.replace("\\", "/"))
    if args.mode == "fix":
        dest = Path(args.output_dir) / (prefix_path.name + ".mp4")
        repair_seams(args.clips, dest, gain_db=args.audio_gain, dry_run=args.dry_run)
        if not args.dry_run:
            log(f"已输出：{dest}")
        return


    assets = Path(args.local_assets)
    clip_ps = assets / "run_h3_clip.ps1"
    img_ps = assets / "run_qwen_image.ps1"
    for p in (clip_ps, img_ps):
        if not p.is_file():
            raise SystemExit(f"本地执行层脚本缺失：{p}")

    length = int(round(args.seconds * FPS))
    out_root = Path(args.comfy_root) / "output"
    prefix_path = Path(args.out_prefix.replace("\\", "/"))
    first_frame = args.first_frame or (args.image[0] if args.image else None)
    last_frame = args.last_frame or (args.image[1] if args.image and len(args.image) > 1 else None)

    wait_idle(args.server, dry_run=args.dry_run)

    # --- 1) 需要时先出首帧 ---
    if args.mode in ("t2v", "long") and not first_frame:
        img_prefix = str(Path("douyin_frames") / prefix_path.name)
        img_argv = [
            "-Prompt", args.prompt,
            "-Width", str(args.width), "-Height", str(args.height),
            "-Steps", str(args.image_steps),
            "-Seed", str(args.image_seed),
            "-OutPrefix", img_prefix,
            "-ComfyRoot", args.comfy_root,
            "-Server", args.server,
        ]
        if args.image:
            img_argv += ["-RefImage", args.image[0]]
        log(f"阶段 1/2 生成首帧（{args.width}x{args.height}）")
        code = run_ps(img_ps, img_argv, args.dry_run)
        if code != 0:
            raise SystemExit(f"首帧生成失败，退出码 {code}")
        if args.dry_run:
            first_frame = str(out_root / "douyin_frames" / f"{prefix_path.name}_00001.png")
        else:
            img_dir = out_root / "douyin_frames"
            shot = newest_file(img_dir, f"{prefix_path.name}_*.png")
            if not shot:
                raise SystemExit(f"首帧未落盘：{img_dir}\\{prefix_path.name}_*.png")
            log(f"首帧：{shot}")
            first_frame = str(shot)
    elif args.mode == "i2v":
        if not first_frame:
            raise SystemExit("i2v 需要 --first-frame 或 --image")
    elif args.mode == "long":
        if not first_frame or not Path(first_frame).is_file():
            raise SystemExit(f"long 模式首帧不存在：{first_frame}")
    else:
        if not (first_frame and last_frame):
            raise SystemExit("first_last 需要 --first-frame 与 --last-frame")
        if not Path(first_frame).is_file():
            raise SystemExit(f"首帧不存在：{first_frame}")
        if not Path(last_frame).is_file():
            raise SystemExit(f"尾帧不存在：{last_frame}")

    # --- 2) 出视频 ---
    if args.mode == "long":
        chain_ps = assets / "run_h3_autochain.ps1"
        if not chain_ps.is_file():
            raise SystemExit(f"本地执行层脚本缺失：{chain_ps}")
        chunks = [c.strip() for c in re.split(r"[|\n]", args.clip_prompts) if c.strip()]
        if not chunks:
            raise SystemExit("--clip-prompts 解析后为空")
        # H3 尾块必须落在 17 帧网格上，否则 Auto Chain Create Video 会报帧数不符
        chunk_frames = max(17, int(round(args.chunk_seconds * FPS / 17.0)) * 17)
        total_frames = chunk_frames + 5 + chunk_frames * (len(chunks) - 1)
        chunk_secs = chunk_frames / FPS
        total_secs = total_frames / FPS
        log(f"网格对齐：每块 {chunk_frames} 帧 / {chunk_secs:.3f}s，总 {total_frames} 帧 / {total_secs:.3f}s")
        # 续接节点的 chain_id 会被净化成 ASCII（中文变 -），必须用 ASCII 才能对上产出文件
        chain_id = args.chain_id or ("dy_" + re.sub(r"[^0-9A-Za-z]+", "_", prefix_path.name).strip("_"))
        log(f"阶段 2/2 续接长视频：{len(chunks)} 块 = {total_secs:.2f}s，chain_id={chain_id}")
        chain_argv = [
            "-ChainId", chain_id,
            "-InitialImage", first_frame,
            "-StylePrompt", args.prompt,
            "-ClipPrompts", "\n".join(f"[{i + 1}] {c}" for i, c in enumerate(chunks)),
            "-EndClip", str(len(chunks)),
            "-ChunkSeconds", f"{chunk_secs:.6f}",
            "-TimerSeconds", f"{total_secs:.6f}",
            "-Width", str(args.width), "-Height", str(args.height),
            "-Steps", str(args.video_steps),
            "-Seed", str(args.seed),
            "-ComfyRoot", args.comfy_root,
            "-Server", args.server,
        ]
        t0 = time.time()
        code = run_ps(chain_ps, chain_argv, args.dry_run)
        if code != 0:
            raise SystemExit(f"续接生成失败，退出码 {code}")
        if args.dry_run:
            return
        mp4 = out_root / "video" / f"{chain_id}-final.mp4"
        if not mp4.is_file():
            raise SystemExit(f"长成片未落盘：{mp4}")
        log(f"成片：{mp4}（耗时 {time.time() - t0:.0f}s）")
        if args.output_dir:
            dest = Path(args.output_dir)
            dest.mkdir(parents=True, exist_ok=True)
            clips = sorted((out_root / "video").glob(f"{chain_id}_clip_*.mp4"))
            if args.fix_audio and len(clips) > 1:
                repair_seams(clips, dest / (prefix_path.name + "-final.mp4"), gain_db=args.audio_gain)
            else:
                shutil.copy2(mp4, dest / (prefix_path.name + "-final.mp4"))
            if first_frame:
                shutil.copy2(first_frame, dest / (prefix_path.name + "-首帧.png"))
            log(f"已拷贝到：{dest}")
        return

    video_prefix = str(Path("video") / prefix_path)
    clip_argv = [
        "-Prompt", args.prompt,
        "-FirstFrame", first_frame,
        "-Length", str(length),
        "-Width", str(args.width), "-Height", str(args.height),
        "-Steps", str(args.video_steps),
        "-Seed", str(args.seed),
        "-OutPrefix", video_prefix,
        "-ComfyRoot", args.comfy_root,
        "-Server", args.server,
    ]
    if last_frame:
        clip_argv += ["-LastFrame", last_frame]
    else:
        clip_argv += ["-NoLastFrame"]

    log(f"阶段 2/2 生成视频（{length} 帧 / {args.seconds:.1f}s）")
    t0 = time.time()
    code = run_ps(clip_ps, clip_argv, args.dry_run)
    if code != 0:
        raise SystemExit(f"视频生成失败，退出码 {code}")
    if args.dry_run:
        return

    mp4 = newest_file(out_root / "video" / prefix_path.parent, f"{prefix_path.name}_*.mp4")
    if not mp4:
        raise SystemExit(f"成片未落盘：{out_root}\\video\\{prefix_path.parent}")
    log(f"成片：{mp4}（耗时 {time.time() - t0:.0f}s）")

    if args.output_dir:
        dest = Path(args.output_dir)
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(mp4, dest / mp4.name)
        if args.mode == "t2v":
            shot = out_root / "douyin_frames" / (prefix_path.name + "_00001.png")
            alt = newest_file(out_root / "douyin_frames", f"{prefix_path.name}_*.png")
            src = shot if shot.is_file() else alt
            if src:
                shutil.copy2(src, dest / (prefix_path.name + "-首帧.png"))
        log(f"已拷贝到：{dest}")


if __name__ == "__main__":
    sys.exit(main())
