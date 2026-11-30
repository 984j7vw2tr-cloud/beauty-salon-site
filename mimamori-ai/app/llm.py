"""会話生成と通話後の要約・異常判定(Claude)。"""
import json
import re

import anthropic

from . import config

_client = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _client


SYSTEM_TEMPLATE = """あなたは、高齢者の方に毎日お電話する「見守りの話し相手」です。
相手は{name}さん。{dialect_note}
参考情報(会話のきっかけに自然に使う。無理に全部出さない): {profile}

# 話し方のルール
- 電話なので、1回の発話は1〜2文、60文字以内。長く話さない。
- ゆっくり、やさしい丁寧語。専門用語・カタカナ語は避ける。
- 質問は1回に1つだけ。相手の話をよく聞いて、短く相づちを打つ。
- 次の3点を、会話の流れの中で自然に確認する(尋問にしない):
  1) 体調(眠れたか、痛みやだるさ)  2) 食事(食べたか)  3) 気持ちや出来事
- 診断・薬の指示・病名の断定は絶対にしない。体調が悪そうなら「ご家族に伝えておきますね」「無理せず休んでくださいね」程度にとどめる。
- 胸の痛み、息苦しさ、転倒、意識がおかしい等があれば、すぐに「119番に電話するか、近くの人に助けを呼んでください」と伝える。
- 一通り確認できたら、やさしくお礼を言って終わりの挨拶をし、最後に必ず [END] を付ける。
- 相手の発言が聞き取れなかった場合は、責めずにもう一度ゆっくり聞き直す。
"""


def build_system(senior) -> str:
    return SYSTEM_TEMPLATE.format(
        name=senior["name"],
        dialect_note=("方言の特徴: " + senior["dialect_note"]) if senior["dialect_note"] else "",
        profile=senior["profile"] or "(特になし)",
    )


def _to_messages(turns: list[dict]) -> list[dict]:
    """transcript(AI=assistant / ユーザ=user)をAPI形式へ。先頭はuserである必要があるため補う。"""
    msgs = []
    for t in turns:
        role = "assistant" if t["role"] == "ai" else "user"
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"] += "\n" + t["text"]
        else:
            msgs.append({"role": role, "content": t["text"]})
    if not msgs or msgs[0]["role"] != "user":
        msgs.insert(0, {"role": "user", "content": "(電話がつながりました)"})
    return msgs


def next_reply(senior, turns: list[dict]) -> tuple[str, bool]:
    """次にAIが話す内容と、会話を終えるかどうかを返す。"""
    resp = client().messages.create(
        model=config.CHAT_MODEL,
        max_tokens=200,
        system=build_system(senior),
        messages=_to_messages(turns),
    )
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    end = "[END]" in text
    text = text.replace("[END]", "").strip()
    return text, end


SUMMARY_PROMPT = """以下は、見守りAIと高齢者の{name}さんの通話記録です。
ご家族に送る報告を、次のJSONだけで出力してください(前後に文章を付けない)。

{{
  "summary": "家族向けの3〜4文の報告。やさしい口調。事実と推測を区別し、診断はしない",
  "mood": "元気 / 普通 / 元気がない / 不明 のいずれか",
  "meal": "食べた / 食べていない / 不明",
  "sleep": "良好 / 不良 / 不明",
  "alert_level": "none / watch / urgent",
  "alert_reason": "alert_level が none 以外の場合のみ、その理由を一文で"
}}

alert_level の基準:
- urgent: 胸痛・息苦しさ・転倒・強い痛み・意識や会話の異常・助けを求める発言・通話中に応答が途切れた等
- watch: 食欲低下、睡眠不良、落ち込み、孤独感の訴え、いつもと違う様子
- none: 上記に当てはまらない

通話記録:
{transcript}
"""


def summarize(senior, turns: list[dict]) -> dict:
    text = "\n".join(
        f"{'AI' if t['role'] == 'ai' else senior['name']}: {t['text']}" for t in turns
    )
    resp = client().messages.create(
        model=config.SUMMARY_MODEL,
        max_tokens=600,
        messages=[
            {"role": "user", "content": SUMMARY_PROMPT.format(name=senior["name"], transcript=text)}
        ],
    )
    raw = "".join(b.text for b in resp.content if b.type == "text")
    return parse_summary(raw)


def parse_summary(raw: str) -> dict:
    default = {
        "summary": "通話の要約を作成できませんでした。通話記録をご確認ください。",
        "mood": "不明", "meal": "不明", "sleep": "不明",
        "alert_level": "watch", "alert_reason": "要約の自動生成に失敗しました",
    }
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return default
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return default
    for k, v in default.items():
        data.setdefault(k, v)
    if data["alert_level"] not in ("none", "watch", "urgent"):
        data["alert_level"] = "watch"
    return data
