"""Khung trang và biểu tượng của portal. Kiểu dáng và script nằm trong static/ (không dùng tài nguyên ngoài)."""
import hashlib
from pathlib import Path

STATIC = Path(__file__).parent / "static"
VERSION = hashlib.sha256(b"".join((STATIC / n).read_bytes() for n in ("fonts.css", "portal.css", "portal.js"))).hexdigest()[:10]

ICONS = {
    "home": "M3 10.5l9-7.5 9 7.5V20a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM9 21v-7h6v7",
    "camera": "M3 7h11v10H3zM14 11l7-4v10l-7-4z",
    "bulb": "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z",
    "film": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM8 3v18M16 3v18M3 8h5M3 16h5M16 8h5M16 16h5M8 12h8",
    "stack": "M12 3l9 5-9 5-9-5zM3 12.5l9 5 9-5M3 17l9 5 9-5",
    "calendar": "M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM3 10h18M8 2v5M16 2v5",
    "image": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM5 20l10-9 6 6M8.5 7a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z",
    "gear": "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM10.3 3h3.4l.6 2.6 2 1.15 2.5-.8 1.7 2.95-1.9 1.8v2.6l1.9 1.8-1.7 2.95-2.5-.8-2 1.15-.6 2.6h-3.4l-.6-2.6-2-1.15-2.5.8-1.7-2.95 1.9-1.8v-2.6L3.5 8.9l1.7-2.95 2.5.8 2-1.15z",
    "list": "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
    "check": "M4 12l5 5L20 6",
    "spark": "M10 5l1.7 4.8L16.5 11.5l-4.8 1.7L10 18l-1.7-4.8-4.8-1.7 4.8-1.7zM18 3v4M20 5h-4M19 16v4M21 18h-4",
    "mic": "M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3",
    "users": "M9 8a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM2.5 21c.5-3.5 3-5 6.5-5s6 1.5 6.5 5M14.5 4.5a3 3 0 1 1 3 4.5M17.5 12c2.5 0 4 1.5 4.3 4",
    "shield": "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
    "inbox": "M4 13l3-8h10l3 8v6H4zM4 13h5l1 2h4l1-2h5",
    "upload": "M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4M12 16V4M7 9l5-5 5 5",
    "cloud": "M7 18a4.5 4.5 0 0 1-.5-9 6 6 0 0 1 11.5 1.5A3.8 3.8 0 0 1 17.5 18M12 20v-8M9 14.5l3-3 3 3",
    "download": "M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4M12 4v12M7 11l5 5 5-5",
    "plus": "M12 5v14M5 12h14",
    "retry": "M20 11a8 8 0 0 0-14.5-4L3 9.5M3 4v5.5h5.5M4 13a8 8 0 0 0 14.5 4l2.5-2.5M21 20v-5.5h-5.5",
    "search": "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5",
    "copy": "M9 9h10a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-8a2 2 0 0 1-2-2zM5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1",
    "trash": "M4 6h16M9 6V4h6v2M6 6l1 15h10l1-15M10 10v7M14 10v7",
    "clock": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3.5 2",
    "play": "M7 4.5v15l12-7.5z",
    "pause": "M7 4h3v16H7zM14 4h3v16h-3z",
    "dots": "M5 12h.01M12 12h.01M19 12h.01",
    "left": "M15 5l-7 7 7 7",
    "right": "M9 5l7 7-7 7",
    "down": "M6 9l6 6 6-6",
    "alert": "M12 3.5L22 20.5H2zM12 10v5M12 17.8h.01",
    "key": "M15.5 3a5.5 5.5 0 1 0 1.2 10.9L18 12.5M15.5 3A5.5 5.5 0 0 1 21 8.5M10.5 11.5L3 19v2h4v-2h2v-2l2.5-2.5M16 8h.01",
    "pen": "M4 20l1-4.5L16.5 4l3.5 3.5L8.5 19z",
    "sound": "M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11",
    "mute": "M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM16 9.5l5 5M21 9.5l-5 5",
    "menu": "M4 6h16M4 12h16M4 18h16",
    "user": "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c0-4 3.5-6 8-6s8 2 8 6",
    "exit": "M14 4h5a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-5M10 8l-4 4 4 4M6 12h9",
}


def icon(name):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[name]}"/></svg>'


SHELL = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>__TITLE__ · Oneplatform - All in one solution !</title>
<link rel="stylesheet" href="/portal/static/fonts.css?v={VERSION}"><link rel="stylesheet" href="/portal/static/portal.css?v={VERSION}">
<script src="/portal/static/portal.js?v={VERSION}" defer></script>
</head><body__REFRESH____CLASS__>__TOAST__
<div class="layout"><aside id="menu"><a class="brand" href="/portal"><i>{icon("play")}</i><b>Oneplatform</b></a><nav aria-label="Menu chính">__NAV__</nav></aside>
<main>__HEAD__
__BODY__</main></div>
__TABBAR__
<dialog id="ask"><h2>Xác nhận</h2><p></p><div class="row end"><button type="button" class="btn" value="no">Quay lại</button><button type="button" class="btn primary" value="yes">Đồng ý</button></div></dialog>
</body></html>"""
