"""家族への通知(LINE Messaging API)。トークン未設定ならコンソール出力のみ。"""
import httpx

from . import config

ALERT_LABEL = {"none": "", "watch": "【様子見】", "urgent": "【至急確認】"}


def format_report(senior, result: dict) -> str:
    head = f"{ALERT_LABEL.get(result['alert_level'], '')}{senior['name']}さんの今日の様子"
    lines = [
        head,
        "",
        result["summary"],
        "",
        f"気分: {result['mood']} / 食事: {result['meal']} / 睡眠: {result['sleep']}",
    ]
    if result["alert_level"] != "none" and result.get("alert_reason"):
        lines += ["", f"気になる点: {result['alert_reason']}"]
    return "\n".join(lines)


def send_to_family(senior, message: str) -> bool:
    user_id = senior["family_line_user_id"]
    if not (config.LINE_CHANNEL_ACCESS_TOKEN and user_id):
        print(f"[notify:console] to={senior['name']}の家族\n{message}\n")
        return False
    r = httpx.post(
        "https://api.line.me/v2/bot/message/push",
        headers={"Authorization": f"Bearer {config.LINE_CHANNEL_ACCESS_TOKEN}"},
        json={"to": user_id, "messages": [{"type": "text", "text": message[:4900]}]},
        timeout=10,
    )
    return r.status_code == 200
