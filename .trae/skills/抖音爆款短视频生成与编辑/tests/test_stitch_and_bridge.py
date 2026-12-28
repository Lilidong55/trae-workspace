# -*- coding: utf-8 -*-
"""stitch_clips.py 与 videogen_local.py 的回归单测（标准库 unittest，不依赖 pytest）。

运行：
  python -m unittest discover -s tests -v
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import stitch_clips  # noqa: E402


def _load_bridge():
    spec = importlib.util.spec_from_file_location("videogen_local", SCRIPTS / "videogen_local.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_clip(path, lead_silence=0.0, duration=1.0, freq=440):
    """生成 160x284 / 24fps 的测试分块；lead_silence 指定段首静音秒数。"""
    sound = duration - lead_silence
    delay = int(lead_silence * 1000)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", f"color=c=gray:s=160x284:r=24:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={sound}",
        "-af", f"adelay={delay}|{delay}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,nb_frames,duration",
         "-show_entries", "format=duration", "-of", "default=nw=1", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    info = {}
    cur = None
    for line in out.splitlines():
        if line.startswith("codec_type="):
            cur = line.split("=", 1)[1]
            info.setdefault(cur, {})
        elif cur and "=" in line:
            k, v = line.split("=", 1)
            info[cur][k] = v
    info["format_duration"] = float(info.get("format", {}).get("duration", 0) or 0)
    return info


def silence_spans(path, noise="-40dB", min_dur=0.25):
    r = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(path), "-af",
         f"silencedetect=noise={noise}:d={min_dur}", "-f", "null", "NUL"],
        capture_output=True, text=True,
    )
    starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r.stderr)]
    return list(zip(starts, ends))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 ffmpeg/ffprobe")
class StitchClipsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="stitch_test_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_leading_silence_detected(self):
        clip = self.tmp / "a.mp4"
        make_clip(clip, lead_silence=0.4)
        self.assertAlmostEqual(stitch_clips.leading_silence(clip), 0.4, delta=0.08)

    def test_leading_silence_none(self):
        clip = self.tmp / "b.mp4"
        make_clip(clip)
        self.assertEqual(stitch_clips.leading_silence(clip), 0.0)

    def test_build_command_with_audio_fix(self):
        clips = [self.tmp / f"c{i}.mp4" for i in range(3)]
        for c in clips:
            make_clip(c)
        cmd, total, leads = stitch_clips.build_command(clips, self.tmp / "out.mp4")
        joined = " ".join(cmd)
        self.assertIn("asetpts=N/SR/TB", joined)
        self.assertIn("concat=n=3:v=1:a=0[vout]", joined)
        self.assertIn("concat=n=2", joined)          # 末块尾音回卷
        self.assertEqual(len(leads), 3)
        self.assertAlmostEqual(total, 3.0, delta=0.12)
        self.assertIn("volume=-2.0dB", joined)

    def test_build_command_without_audio_fix(self):
        clips = [self.tmp / f"d{i}.mp4" for i in range(2)]
        for c in clips:
            make_clip(c)
        cmd, total, leads = stitch_clips.build_command(clips, self.tmp / "out.mp4", fix_audio=False)
        joined = " ".join(cmd)
        self.assertNotIn("[tail]", joined)
        self.assertNotIn("volume=", joined)
        self.assertIn("concat=n=2:v=1:a=0[vout]", joined)
        self.assertEqual(leads, [0.0])

    def test_end_to_end_no_gap(self):
        clips = []
        for i, lead in enumerate([0.0, 0.3, 0.3]):
            c = self.tmp / f"e{i}.mp4"
            make_clip(c, lead_silence=lead)
            clips.append(c)
        out = self.tmp / "final.mp4"
        stitch_clips.repair_seams(clips, out, gain_db=0.0)

        info = probe(out)
        self.assertAlmostEqual(float(info["video"]["duration"]), 3.0, delta=0.12)
        self.assertAlmostEqual(float(info["audio"]["duration"]), 3.0, delta=0.12)
        self.assertEqual(int(info["video"]["nb_frames"]), 72)
        gaps = silence_spans(out, min_dur=0.25)
        self.assertEqual(gaps, [], f"接缝处仍有静音：{gaps}")

    def test_video_stream_kept_full_length(self):
        """回归：曾经只 map 第一块视频，导致画面只有 1s。"""
        clips = []
        for i in range(3):
            c = self.tmp / f"f{i}.mp4"
            make_clip(c)
            clips.append(c)
        out = self.tmp / "full.mp4"
        stitch_clips.repair_seams(clips, out, gain_db=0.0)
        self.assertEqual(int(probe(out)["video"]["nb_frames"]), 72)

    def test_dry_run_writes_nothing(self):
        clips = [self.tmp / f"g{i}.mp4" for i in range(2)]
        for c in clips:
            make_clip(c)
        out = self.tmp / "none.mp4"
        stitch_clips.repair_seams(clips, out, dry_run=True)
        self.assertFalse(out.exists())


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 ffmpeg/ffprobe")
class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.bridge = _load_bridge()
        self.tmp = Path(tempfile.mkdtemp(prefix="bridge_test_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_repair_seams_shells_out_to_script(self):
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd

            class R:
                returncode = 0
                stdout = ""
                stderr = ""

            return R()

        origin = self.bridge.subprocess.run
        self.bridge.subprocess.run = fake_run
        try:
            self.bridge.repair_seams(["a.mp4", "b.mp4"], self.tmp / "o.mp4", gain_db=-3.0)
        finally:
            self.bridge.subprocess.run = origin

        cmd = captured["cmd"]
        self.assertEqual(Path(cmd[1]).name, "stitch_clips.py")
        self.assertEqual(cmd[0], sys.executable)
        joined = " ".join(cmd)
        self.assertIn("--gain -3.0", joined)
        self.assertIn("--output", joined)
        self.assertEqual(cmd[-2:], ["a.mp4", "b.mp4"])

    def test_missing_script_raises(self):
        origin = self.bridge.STITCH_SCRIPT
        self.bridge.STITCH_SCRIPT = self.tmp / "nope.py"
        try:
            with self.assertRaises(SystemExit):
                self.bridge.repair_seams(["a.mp4"], self.tmp / "o.mp4")
        finally:
            self.bridge.STITCH_SCRIPT = origin

    def test_long_mode_grid_alignment_dry_run(self):
        dummy = self.tmp / "first.png"
        dummy.write_bytes(b"\x89PNG\r\n\x1a\n")
        r = subprocess.run(
            [sys.executable, str(SCRIPTS / "videogen_local.py"), "--mode", "long",
             "--prompt", "x", "--first-frame", str(dummy), "--clip-prompts", "a|b|c",
             "--chunk-seconds", "5", "--seed", "1", "--out-prefix", "t",
             "--output-dir", str(self.tmp), "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("每块 119 帧", r.stdout)
        self.assertIn("362 帧", r.stdout)
        self.assertIn("-EndClip 3", r.stdout)
        self.assertIn("-TimerSeconds 15.083333", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
