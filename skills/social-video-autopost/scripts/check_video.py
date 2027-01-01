#!/usr/bin/env python3
"""Kiểm tra video trước khi đăng, theo chuẩn Facebook Page Reels.

Dùng chuẩn này làm mẫu chung cho cả ba nền tảng. Thời lượng tối đa TikTok
thay đổi theo tài khoản: truyền giá trị từ creator_info qua --max-seconds.
Mã thoát: 0 đạt, 1 không đạt, 2 không đọc được file.
"""
import argparse
import json
import subprocess
import sys
from fractions import Fraction


def check(info, max_seconds=90.0):
    errors = []
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        return ["không có luồng video"]

    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    rotation = next((int(d["rotation"]) for d in video.get("side_data_list", []) if "rotation" in d), 0)
    if abs(rotation) % 180 == 90:
        width, height = height, width
    if width < 540 or height < 960:
        errors.append(f"độ phân giải {width}x{height} nhỏ hơn 540x960")
    if not height or abs(width / height - 9 / 16) > 0.01:
        errors.append(f"tỷ lệ {width}x{height} không phải 9:16")

    try:
        fps = float(Fraction(video.get("avg_frame_rate", "0/1")))
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    if not 23.9 <= fps <= 60.1:
        errors.append(f"tốc độ khung hình {fps:.2f} ngoài 24-60 fps")

    duration = float(info.get("format", {}).get("duration", 0))
    if not 3 <= duration <= max_seconds:
        errors.append(f"thời lượng {duration:.1f}s ngoài 3-{max_seconds:g}s")

    if video.get("codec_name") not in {"h264", "hevc", "vp9", "av1"}:
        errors.append(f"codec video không hỗ trợ: {video.get('codec_name')}")
    if audio is None:
        errors.append("không có âm thanh")
    elif audio.get("codec_name") != "aac":
        errors.append(f"codec âm thanh {audio.get('codec_name')}, cần aac")

    if "mp4" not in info.get("format", {}).get("format_name", ""):
        errors.append("container không phải mp4")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--max-seconds", type=float, default=90.0)
    args = parser.parse_args()
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", args.video],
            capture_output=True, check=True, encoding="utf-8",
        ).stdout
        info = json.loads(out)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        print(json.dumps({"ok": False, "errors": [f"không đọc được: {exc}"]}, ensure_ascii=False))
        return 2
    errors = check(info, args.max_seconds)
    print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
