# -*- coding: utf-8 -*-
"""分块视频拼接 + 接缝修音（独立脚本，可单独复用）。

解决的问题：H3 续接生成的分块视频，音频常带段首静音（实测 0.3–0.6s），
按画面帧数直接拼接后，接缝处会出现明显死寂；末块音频又常比画面短，
片尾也会留一段静音。本脚本按块修音后重拼，画面与音频时长严格对齐。

用法：
  python stitch_clips.py --output "F:\\交付\\成片.mp4" a.mp4 b.mp4 c.mp4
  python stitch_clips.py --output out.mp4 a.mp4 b.mp4 --tail-pad 1.2 --gain -3
  python stitch_clips.py --output out.mp4 a.mp4 b.mp4 --no-audio-fix   # 仅拼接，不动音频
"""

import argparse
import re
import subprocess
from pathlib import Path


def log(msg):
    print(f"[stitch] {msg}", flush=True)


def ffprobe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(out.stdout.strip())
    except ValueError:
        raise SystemExit(f"读不出时长：{path}")


def leading_silence(path, noise="-40dB", min_dur=0.2):
    """返回段首静音时长；只有静音确实从 0 开始才认。"""
    r = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(path), "-af",
         f"silencedetect=noise={noise}:d={min_dur}", "-f", "null", "NUL"],
        capture_output=True, text=True,
    )
    m = re.search(r"silence_start: ([0-9.]+)", r.stderr)
    e = re.search(r"silence_end: ([0-9.]+)", r.stderr)
    if m and float(m.group(1)) < 0.05 and e:
        return float(e.group(1))
    return 0.0


def build_command(clips, dest, tail_pad=0.8, gain_db=-2.0, crf=18, fix_audio=True):
    """返回 (ffmpeg 命令, 预期总时长, 各块段首静音)。"""
    parts, astreams, vstreams = [], [], []
    last = len(clips) - 1
    leads = [0.0]

    if fix_audio:
        leads += [leading_silence(c) for c in clips[1:]]

    for i in range(len(clips)):
        if fix_audio and leads[i] > 0:
            parts.append(f"[{i}:a]atrim=start={leads[i]:.4f},asetpts=N/SR/TB[c{i}]")
        else:
            parts.append(f"[{i}:a]asetpts=N/SR/TB[c{i}]")
        parts.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")
        astreams.append(f"[c{i}]")
        vstreams.append(f"[v{i}]")

    if fix_audio:
        total = sum(ffprobe_duration(c) for c in clips)
        last_dur = ffprobe_duration(clips[last]) - leads[last]
        tail_len = min(tail_pad, last_dur)
        # 末块尾音回卷铺满片尾，避免 apad 造成死寂
        parts.append(f"[c{last}]asplit=2[main{last}][tt]")
        astreams[-1] = f"[main{last}]"
        parts.append(f"[tt]atrim=start={last_dur - tail_len:.4f},asetpts=N/SR/TB[tail]")
        parts.append(f"{''.join(astreams)}concat=n={len(astreams)}:v=0:a=1[cat]")
        parts.append(
            f"[cat][tail]concat=n=2:v=0:a=1,apad=whole_dur={total:.4f},"
            f"atrim=0:{total:.4f},volume={gain_db}dB[aout]"
        )
    else:
        total = sum(ffprobe_duration(c) for c in clips)
        parts.append(f"{''.join(astreams)}concat=n={len(astreams)}:v=0:a=1[aout]")

    parts.append(f"{''.join(vstreams)}concat=n={len(vstreams)}:v=1:a=0[vout]")

    cmd = ["ffmpeg", "-y", "-v", "error"]
    for c in clips:
        cmd += ["-i", str(c)]
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", str(dest)]
    return cmd, total, leads


def repair_seams(clips, dest, tail_pad=0.8, gain_db=-2.0, crf=18, fix_audio=True, dry_run=False):
    """拼接分块并修接缝静音；dry_run 只打印命令。"""
    clips = [Path(c) for c in clips]
    if not clips:
        raise SystemExit("没有输入分块")
    for c in clips:
        if not c.is_file():
            raise SystemExit(f"分块缺失：{c}")

    cmd, total, leads = build_command(clips, dest, tail_pad, gain_db, crf, fix_audio)
    if fix_audio:
        log("段首静音：" + " / ".join(f"{v:.3f}s" for v in leads))
    log(f"输入 {len(clips)} 块，总时长 {total:.3f}s")
    log("命令：" + " ".join(cmd))
    if dry_run:
        return total
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"拼接失败：{r.stderr[-800:]}")
    log(f"输出：{dest}（{total:.3f}s）")
    return total


def main():
    ap = argparse.ArgumentParser(description="分块视频拼接 + 接缝修音")
    ap.add_argument("clips", nargs="+", help="按顺序给出分块 mp4")
    ap.add_argument("--output", required=True, help="输出成片路径")
    ap.add_argument("--tail-pad", type=float, default=0.8, help="末块尾音回卷长度，秒")
    ap.add_argument("--gain", type=float, default=-2.0, help="整体增益，dB；0 表示不动")
    ap.add_argument("--crf", type=int, default=18, help="x264 质量")
    ap.add_argument("--no-audio-fix", dest="fix_audio", action="store_false", help="只拼接，不修接缝静音")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    repair_seams(args.clips, args.output, tail_pad=args.tail_pad, gain_db=args.gain,
                 crf=args.crf, fix_audio=args.fix_audio, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
