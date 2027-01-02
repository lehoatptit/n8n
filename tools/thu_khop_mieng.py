"""Thử chất lượng khớp miệng tiếng Việt. MẤT TIỀN THẬT: hỏi lại trước khi gửi, mỗi lần chạy chỉ gửi một lệnh.

Cách 1, LatentSync (0,20 USD): sửa miệng của một clip có sẵn.
  python3 tools/thu_khop_mieng.py latentsync --clip https://.../clip.mp4 --tieng https://.../giong.mp3

Cách 2, MUSE tự khớp (0,08 USD mỗi giây): quay clip mới theo file giọng.
  python3 tools/thu_khop_mieng.py muse --tieng giong.mp3 --giay 10 --mota "Một phụ nữ trẻ nhìn thẳng ống kính, nói chuyện"

--tieng nhận link công khai hoặc file trên máy. --clip phải là link công khai, ví dụ link /media của một video MUSE.
Khóa lấy từ biến môi trường FAL_KEY, MUSE_API_KEY; chưa có thì script hỏi và không hiện ra màn hình.
Đang chờ mà bị ngắt: chạy "python3 tools/thu_khop_mieng.py tiep <file .json>", không mất thêm tiền.
"""
import argparse
import base64
import getpass
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from autopost import lipsync, muse  # noqa: E402
from autopost.core import ApiError, Config  # noqa: E402

TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav"}
COPY_AUDIO = "No music.\nCopy the audio from @Audio1 exactly without any changes."


def audio_source(value):
    """Link giữ nguyên; file trên máy được nhúng vào lệnh."""
    if re.match(r"https?://", value):
        return value
    path = Path(value)
    if path.suffix.lower() not in TYPES or not path.is_file():
        raise SystemExit(f"Không thấy file mp3 hoặc wav: {value}")
    if path.stat().st_size > 10_000_000:
        raise SystemExit("File giọng lớn hơn 10 MB, hãy dùng đoạn ngắn hơn")
    return f"data:{TYPES[path.suffix.lower()]};base64," + base64.b64encode(path.read_bytes()).decode()


def need_key(cfg, service):
    name, attr = ("FAL_KEY", "fal_key") if service == "latentsync" else ("MUSE_API_KEY", "muse_key")
    if not getattr(cfg, attr):
        setattr(cfg, attr, getpass.getpass(f"{name}: ").strip())
    if not getattr(cfg, attr):
        raise SystemExit(f"Chưa có {name}")


def save(path, record):
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")


def poll(cfg, record):
    """Trả (trạng thái, chi tiết) giống lipsync.check cho cả hai dịch vụ."""
    if record["service"] == "latentsync":
        return lipsync.check(cfg, record["job"])
    res = muse.status(cfg, record["job"]["video_id"])
    if res.get("status") == "failed":
        return "failed", json.dumps(res.get("error"), ensure_ascii=False)
    return ("done" if res.get("status") == "completed" else "running"), ""


def wait(cfg, path, record, every, limit):
    """Hỏi đến khi xong rồi tải về. Lỗi tạm thời thì hỏi tiếp, không tạo lệnh mới."""
    target, deadline = path.with_suffix(".mp4"), time.time() + limit
    resume = f"Chạy tiếp không mất thêm tiền: python3 tools/thu_khop_mieng.py tiep {path}"
    while time.time() < deadline:
        try:
            state, detail = poll(cfg, record)
            if state == "failed":
                raise SystemExit(f"{record['service']} làm không xong: {detail}")
            if state == "done":
                if record["service"] == "latentsync":
                    lipsync.download(detail, target)
                else:
                    muse.download(cfg, record["job"]["video_id"], target)
                print(f"Xong: {target}")
                return target
            print("Đang xử lý...", flush=True)
        except ApiError as exc:
            if not exc.transient:
                raise SystemExit(f"{exc}\n{resume}") from None
            print(f"Lỗi tạm thời, sẽ hỏi lại: {exc}", flush=True)
        time.sleep(every)
    raise SystemExit(f"Chờ quá lâu. {resume}")


def main(argv=None, cfg=None, ask=input, every=10, limit=1800):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--thumuc", default=str(ROOT / "data" / "thu-khop-mieng"), help="nơi lưu kết quả")
    sub = parser.add_subparsers(dest="service", required=True)
    one = sub.add_parser("latentsync")
    one.add_argument("--clip", required=True)
    one.add_argument("--tieng", required=True)
    two = sub.add_parser("muse")
    two.add_argument("--mota", required=True)
    two.add_argument("--tieng", required=True)
    two.add_argument("--giay", type=int, required=True, help="số giây của file giọng cộng 0,5 rồi làm tròn lên")
    sub.add_parser("tiep").add_argument("file", type=Path)
    args, cfg = parser.parse_args(argv), cfg or Config()

    if args.service == "tiep":
        record = json.loads(args.file.read_text(encoding="utf-8"))
        if not record.get("job"):
            raise SystemExit("Không rõ lệnh này đã được nhận chưa. Kiểm tra trang quản lý của dịch vụ, script không gửi lại.")
        need_key(cfg, record["service"])
        return wait(cfg, args.file, record, every, limit)

    if args.service == "latentsync":
        if not re.match(r"https?://", args.clip):
            raise SystemExit("--clip phải là link công khai")
        cost = lipsync.PRICE_PER_CLIP
    else:
        if not muse.MIN_SECONDS <= args.giay <= muse.MAX_SECONDS:
            raise SystemExit(f"--giay từ {muse.MIN_SECONDS} đến {muse.MAX_SECONDS}")
        cost = args.giay * muse.PRICE_PER_SECOND
    audio = audio_source(args.tieng)
    need_key(cfg, args.service)
    if ask(f"Gửi lệnh {args.service}, phí khoảng {cost:.2f} USD. Gõ CO để đồng ý: ").strip().upper() not in ("CO", "CÓ"):
        raise SystemExit("Đã hủy, chưa gửi gì")
    folder = Path(args.thumuc)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{args.service}-{time.time_ns() // 1_000_000}.json"
    record = {"service": args.service, "job": None}
    save(path, record)  # dấu "đang gửi", ghi trước khi gọi
    try:
        if args.service == "latentsync":
            record["job"] = lipsync.submit(cfg, args.clip, audio)
        else:
            record["job"] = {"video_id": muse.create(cfg, f"{args.mota.strip()}\n{COPY_AUDIO}", args.giay, audio)}
    except ApiError as exc:
        if re.search(r"-> 4\d\d", str(exc)):
            path.unlink()
            raise SystemExit(f"Bị từ chối, chưa tạo lệnh: {exc}") from None
        raise SystemExit(f"KHÔNG RÕ lệnh đã được nhận chưa: {exc}\nKiểm tra trang quản lý của {args.service} "
                         "trước khi chạy lại, kẻo mất tiền hai lần.") from None
    save(path, record)
    print(f"Đã gửi. Mã lệnh lưu ở {path}", flush=True)
    return wait(cfg, path, record, every, limit)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("\nĐã dừng chờ. Dùng lệnh 'tiep' với file .json ở trên để lấy kết quả.") from None
