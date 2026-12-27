#!/usr/bin/env python3
"""漫剧项目命名检查：文件名主干必须含中文，否则视为不合规。

用法：
    python check_names.py --path "F:\\工作空间\\漫剧试跑"
    python check_names.py --path "F:\\工作空间\\漫剧试跑" --files-only

不合规时退出码为 1，可直接用于交付前拦截。
"""
import argparse
import re
import sys
from pathlib import Path

CJK = re.compile(r"[\u4e00-\u9fff]")
SKIP_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}


def names_to_check(root: Path, files_only: bool):
    """返回待检查的路径列表；目录与文件都查，除非只查文件。"""
    for item in sorted(root.rglob("*")):
        if item.name in SKIP_NAMES or item.name.startswith("."):
            continue
        if item.is_dir():
            if not files_only:
                yield item
        else:
            yield item


def main() -> int:
    parser = argparse.ArgumentParser(description="检查漫剧项目文件是否为中文命名")
    parser.add_argument("--path", required=True, help="要检查的项目目录")
    parser.add_argument("--files-only", action="store_true", help="只查文件，不查目录")
    args = parser.parse_args()

    root = Path(args.path).expanduser()
    if not root.is_dir():
        print(f"目录不存在：{root}")
        return 2

    total = 0
    bad = []
    for item in names_to_check(root, args.files_only):
        total += 1
        # 文件去掉最后一个扩展名，目录直接用全名
        stem = item.name.rsplit(".", 1)[0] if item.is_file() and "." in item.name else item.name
        if not CJK.search(stem):
            bad.append(item)

    print(f"检查目录：{root}")
    print(f"命中对象：{total} 个，不合规：{len(bad)} 个")

    if not bad:
        print("通过：全部使用中文命名。")
        return 0

    print("\n不合规对象（文件名主干不含中文）：")
    for item in bad:
        kind = "目录" if item.is_dir() else "文件"
        print(f"  [{kind}] {item.relative_to(root)}")

    print("\n命名规则：<类型>-<名称>-<用途>，例如")
    print("  角色-林昭-定妆照.png / 场景-便利店夜-定场图.png / 第一集-第一镜-首帧.png")
    print("  第一集-第一镜.mp4 / 第一集-分镜表.md / 第一集-成片-竖版1080x1920.mp4")
    print("禁止：C01_、S01_、EP01-、shot1、final.mp4 这类英文编号或通用名。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
