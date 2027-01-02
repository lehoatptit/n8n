"""Giọng đọc, dựng video bằng FFmpeg và kiểm tra chuẩn video."""
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import textwrap
import threading
from fractions import Fraction
from pathlib import Path

from .core import request

WIDTH, HEIGHT, FPS = 1080, 1920, 30
IMAGES = {".jpg", ".jpeg", ".png", ".webp"}
CLIPS = {".mp4", ".mov", ".webm"}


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


def run(args, cwd=None):
    proc = subprocess.run(args, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace", timeout=900)
    if proc.returncode:
        raise RuntimeError(f"{Path(args[0]).stem} lỗi: {proc.stderr[-800:]}")
    return proc.stdout


def probe(cfg, path):
    return json.loads(run([cfg.ffprobe, "-v", "error", "-print_format", "json",
                           "-show_format", "-show_streams", str(path)]))


def tts(cfg, text, out_path, voice=""):
    audio = request("POST", f"{cfg.tts_base}/v1/text-to-speech/{voice or cfg.tts_voice}",
                    headers={"xi-api-key": cfg.tts_key},
                    json_body={"text": text, "model_id": cfg.tts_model}, raw=True, timeout=180)
    if not audio:
        raise RuntimeError("TTS trả về file rỗng")
    out_path.write_bytes(audio)


def assets(cfg):
    folder = cfg.data / "assets"
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGES | CLIPS)


THUMB_LOCK = threading.Lock()  # mở trang có nhiều video cũng chỉ chạy một FFmpeg


def thumb_path(cfg, name):
    return cfg.data / "thumbs" / (name + ".jpg")


def thumb(cfg, source, name):
    """Ảnh thu nhỏ, tạo ở lần xem đầu rồi giữ lại. None nếu không đọc được file."""
    target = thumb_path(cfg, name)
    if target.is_file():
        return target
    with THUMB_LOCK:
        if target.is_file():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(".tmp.jpg")
        try:
            for seek in ([] if source.suffix.lower() in IMAGES else ["-ss", "0.5"], []):
                run([cfg.ffmpeg, "-y", "-v", "error", *seek, "-i", str(source), "-frames:v", "1",
                     "-vf", "scale=w=480:h=-2", "-q:v", "4", str(temp)])
                if temp.is_file():  # clip ngắn hơn 0,5 giây không ra hình: lấy khung đầu
                    os.replace(temp, target)
                    return target
        except (RuntimeError, OSError, subprocess.SubprocessError):
            temp.unlink(missing_ok=True)
    return None


def subtitle_filters(work, scene_index, text):
    """Mỗi dòng một drawtext: FFmpeg mới vẽ ký tự xuống dòng thành ô vuông.

    Chữ đọc từ file để không phải thoát ký tự trong filter.
    """
    lines = textwrap.wrap(" ".join(text.split()), 28)
    size = 58 if len(lines) <= 8 else 44
    step = int(size * 1.7)
    top = min(int(HEIGHT * 0.68) - step * len(lines) // 2, HEIGHT - step * len(lines) - 120)
    filters = []
    for n, line in enumerate(lines):
        name = f"s{scene_index}-{n}.txt"
        (work / name).write_text(line, encoding="utf-8")
        filters.append(f"drawtext=textfile={name}:expansion=none:fontsize={size}:fontcolor=white:"
                       f"box=1:boxcolor=black@0.55:boxborderw=14:x=(w-text_w)/2:y={max(top, 80) + n * step}")
    return filters


def render(cfg, content_id, scenes):
    """Mỗi cảnh: giọng đọc + nền + phụ đề. Trả về tên file trong thư mục media."""
    media = cfg.data / "media"
    media.mkdir(parents=True, exist_ok=True)
    backgrounds = assets(cfg)
    work = Path(tempfile.mkdtemp(prefix="render-", dir=cfg.data))
    try:
        parts = []
        for i, scene in enumerate(scenes):
            voice = work / f"v{i}.mp3"
            tts(cfg, scene["voiceover"], voice)
            # Video phải dài tối thiểu 3 giây: kéo dài cảnh nếu lời đọc quá ngắn.
            seconds = max(float(probe(cfg, voice)["format"]["duration"]) + 0.25, 3.2 / len(scenes))
            if backgrounds:
                bg = backgrounds[(content_id + i) % len(backgrounds)]
                loop = ["-loop", "1"] if bg.suffix.lower() in IMAGES else ["-stream_loop", "-1"]
                source = [*loop, "-i", str(bg.resolve())]
            else:
                source = ["-f", "lavfi", "-i", f"color=c=0x1f2a44:s={WIDTH}x{HEIGHT}:r={FPS}"]
            vf = ",".join([
                f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},fps={FPS}",
                *subtitle_filters(work, i, scene["voiceover"]), "format=yuv420p"])
            run([cfg.ffmpeg, "-y", *source, "-i", voice.name, "-map", "0:v:0", "-map", "1:a:0",
                 "-vf", vf, "-af", "apad", "-t", f"{seconds:.3f}",
                 "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-ar", "48000", "-ac", "2",
                 f"p{i}.mp4"], cwd=work)
            parts.append(f"file 'p{i}.mp4'")
        (work / "list.txt").write_text("\n".join(parts), encoding="utf-8")
        run([cfg.ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", "list.txt",
             "-c", "copy", "-movflags", "+faststart", "out.mp4"], cwd=work)
        return publish_file(cfg, work / "out.mp4", content_id)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def publish_file(cfg, source, content_id, repair=False):
    """Kiểm tra chuẩn rồi chuyển vào thư mục media với tên khó đoán.

    repair: video đã trả tiền, sai định dạng thì chuyển mã một lần thay vì bỏ.
    """
    errors = check(probe(cfg, source))
    if errors and repair:
        fixed = source.with_name("fixed-" + source.name)
        try:
            run([cfg.ffmpeg, "-y", "-v", "error", "-i", str(source), "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", str(fixed)])
            return publish_file(cfg, fixed, content_id)
        finally:
            fixed.unlink(missing_ok=True)
    if errors:
        raise RuntimeError("video không đạt chuẩn: " + "; ".join(errors))
    media = cfg.data / "media"
    media.mkdir(parents=True, exist_ok=True)
    name = f"{content_id}-{secrets.token_urlsafe(16)}.mp4"
    shutil.copyfile(source, media / name)
    return name
