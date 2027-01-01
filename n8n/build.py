"""Sinh workflow hẹn giờ: python n8n/build.py. n8n chỉ gọi ứng dụng theo lịch."""
import json
from pathlib import Path

APP = "http://app:8000"
CREDENTIAL = {"httpHeaderAuth": {"id": "autopostApiCred", "name": "Autopost API"}}


def node(name, kind, version, x, y, parameters, **extra):
    return {"id": name, "name": name, "type": f"n8n-nodes-base.{kind}", "typeVersion": version,
            "position": [x, y], "parameters": parameters, **extra}


def every(name, y, minutes):
    return node(name, "scheduleTrigger", 1.2, 0, y,
                {"rule": {"interval": [{"field": "minutes", "minutesInterval": minutes}]}})


def post(name, y, path, body="={}", timeout=900000):
    return node(name, "httpRequest", 4.2, 260, y, {
        "method": "POST", "url": APP + path, "authentication": "genericCredentialType",
        "genericAuthType": "httpHeaderAuth", "sendBody": True, "specifyBody": "json", "jsonBody": body,
        "options": {"timeout": timeout}}, credentials=CREDENTIAL)


chains = [
    (every("Mỗi 30 phút", 0, 30), post("AI viết kịch bản", 0, "/api/generate", timeout=60000)),
    (every("Mỗi 2 phút", 240, 2), post("Đăng bài đến hạn", 240, "/api/tick")),
    (every("Mỗi 1 phút", 720, 1), post("Lấy video MUSE", 720, "/api/muse/tick")),
    (node("Khi lỗi", "errorTrigger", 1, 0, 480, {}),
     post("Báo lỗi về app", 480, "/api/alert",
          "={{ JSON.stringify({ message: $json.workflow.name + ': ' + ($json.execution?.error?.message || $json.trigger?.error?.message || '') }) }}",
          60000)),
]
flow = {"id": "autopostAll", "name": "Autopost - Hẹn giờ", "active": False, "settings": {"executionOrder": "v1"},
        "nodes": [n for chain in chains for n in chain],
        "connections": {a["name"]: {"main": [[{"node": b["name"], "type": "main", "index": 0}]]} for a, b in chains}}
(Path(__file__).parent / "autopost.json").write_text(
    json.dumps(flow, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
