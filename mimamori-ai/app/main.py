"""見守りAI MVP: 毎日自動で電話 → 会話 → 要約 → 家族へLINE通知。"""
import hmac
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from twilio.request_validator import RequestValidator
from twilio.rest import Client as TwilioClient
from twilio.twiml.voice_response import Gather, VoiceResponse

from . import config, db, llm, notify

app = FastAPI(title="mimamori-ai")
db.init()


# ---------- 認証 ----------
def require_admin(x_admin_token: str = Header(default="")):
    # 初期値のままだと第三者が発信APIを叩けて課金されるため、設定するまで全拒否
    if config.ADMIN_TOKEN in ("", "change-me") or len(config.ADMIN_TOKEN) < 16 and not config.ALLOW_SHORT_TOKEN:
        raise HTTPException(503, "ADMIN_TOKEN を16文字以上の強い値に設定してください")
    if not hmac.compare_digest(x_admin_token, config.ADMIN_TOKEN):
        raise HTTPException(401, "invalid admin token")


async def verify_twilio(request: Request):
    """Twilio署名の検証。AUTH_TOKEN未設定(ローカル開発)のときはスキップ。"""
    if not config.TWILIO_AUTH_TOKEN:
        return
    sig = request.headers.get("X-Twilio-Signature", "")
    url = config.PUBLIC_BASE_URL.rstrip("/") + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    form = await request.form()
    if not RequestValidator(config.TWILIO_AUTH_TOKEN).validate(url, dict(form), sig):
        raise HTTPException(403, "invalid twilio signature")


def twiml(vr: VoiceResponse) -> Response:
    return Response(content=str(vr), media_type="application/xml")


def say(parent, text: str):
    parent.say(text, voice=config.TTS_VOICE, language=config.TTS_LANGUAGE)


# ---------- 管理API ----------
class SeniorIn(BaseModel):
    name: str
    phone: str  # E.164 例: +819012345678
    profile: str = ""
    dialect_note: str = ""
    family_line_user_id: str = ""


@app.post("/admin/seniors", dependencies=[Depends(require_admin)])
def create_senior(s: SeniorIn):
    return {"id": db.add_senior(**s.model_dump())}


@app.post("/admin/call/{senior_id}", dependencies=[Depends(require_admin)])
def start_call(senior_id: int):
    """cron等から1日1回呼ぶ。Twilioに発信を依頼する。"""
    senior = db.get_senior(senior_id)
    if not senior:
        raise HTTPException(404, "senior not found")
    tw = TwilioClient(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)
    call = tw.calls.create(
        to=senior["phone"],
        from_=config.TWILIO_FROM_NUMBER,
        url=f"{config.PUBLIC_BASE_URL}/twilio/voice?senior_id={senior_id}",
        status_callback=f"{config.PUBLIC_BASE_URL}/twilio/status",
        status_callback_event=["completed", "no-answer", "busy", "failed"],
        machine_detection="Enable",
        timeout=40,
    )
    return {"call_sid": call.sid}


@app.get("/admin/calls/{call_id}", dependencies=[Depends(require_admin)])
def show_call(call_id: int):
    c = db.get_call(call_id)
    if not c:
        raise HTTPException(404)
    return dict(c)


# ---------- 通話の流れ ----------
def gather_for(call_id: int, miss: int = 0) -> Gather:
    qs = urlencode({"call_id": call_id, "miss": miss})
    return Gather(
        input="speech",
        language=config.TTS_LANGUAGE,
        speech_timeout="auto",
        timeout=6,
        action=f"{config.PUBLIC_BASE_URL}/twilio/gather?{qs}",
        method="POST",
    )


@app.post("/twilio/voice", dependencies=[Depends(verify_twilio)])
def voice(senior_id: int, CallSid: str = Form(...), AnsweredBy: str = Form("")):
    """相手が電話に出たときの最初のWebhook。"""
    vr = VoiceResponse()
    senior = db.get_senior(senior_id)
    if not senior:
        vr.hangup()
        return twiml(vr)
    if AnsweredBy.startswith("machine"):  # 留守電には話さない(通話は未応答扱いで締める)
        vr.hangup()
        call_id = db.create_call(senior_id, CallSid)
        finalize(call_id, reason="留守番電話につながりました")
        return twiml(vr)

    call_id = db.create_call(senior_id, CallSid)
    greeting = f"{senior['name']}さん、こんにちは。毎日のお電話です。今日の調子は、いかがですか？"
    db.append_turn(call_id, "ai", greeting)
    g = gather_for(call_id)
    say(g, greeting)
    vr.append(g)
    # Gatherが無音で終わったとき
    vr.redirect(f"{config.PUBLIC_BASE_URL}/twilio/gather?call_id={call_id}&miss=1", method="POST")
    return twiml(vr)


@app.post("/twilio/gather", dependencies=[Depends(verify_twilio)])
def gather(call_id: int, miss: int = 0, SpeechResult: str = Form("")):
    call = db.get_call(call_id)
    if not call:
        raise HTTPException(404)
    senior = db.get_senior(call["senior_id"])
    vr = VoiceResponse()
    heard = SpeechResult.strip()

    if not heard:
        if miss >= 2:  # 2回連続で応答なし → 異常の可能性があるので記録して終了
            db.append_turn(call_id, "user", "(応答なし)")
            say(vr, "お声が聞こえませんでした。また、お電話しますね。失礼します。")
            vr.hangup()
            finalize(call_id, reason="通話中に応答がありませんでした")
            return twiml(vr)
        g = gather_for(call_id, miss + 1)
        say(g, "すみません、聞き取れませんでした。もう一度、お願いできますか？")
        vr.append(g)
        vr.redirect(f"{config.PUBLIC_BASE_URL}/twilio/gather?call_id={call_id}&miss={miss + 1}", method="POST")
        return twiml(vr)

    db.append_turn(call_id, "user", heard)
    turns = db.get_transcript(call_id)
    user_turns = sum(1 for t in turns if t["role"] == "user")

    try:
        reply, end = llm.next_reply(senior, turns)
    except Exception as e:  # LLM障害時も通話を丁寧に終わらせ、要約へ回す
        print(f"[llm error] {e!r}")
        reply, end = "ありがとうございます。今日はこのへんで失礼しますね。お大事にしてくださいね。", True

    if user_turns >= config.MAX_TURNS:
        end = True
    db.append_turn(call_id, "ai", reply)

    if end:
        say(vr, reply)
        vr.hangup()
        finalize(call_id)
        return twiml(vr)

    g = gather_for(call_id)
    say(g, reply)
    vr.append(g)
    vr.redirect(f"{config.PUBLIC_BASE_URL}/twilio/gather?call_id={call_id}&miss=1", method="POST")
    return twiml(vr)


@app.post("/twilio/status", dependencies=[Depends(verify_twilio)])
def status(CallSid: str = Form(...), CallStatus: str = Form(...)):
    """途中切断・不在などの締め処理。finalizeは冪等。"""
    call = db.get_call_by_sid(CallSid)
    if call:
        finalize(call["id"], reason=f"通話終了({CallStatus})")
    return {"ok": True}


# ---------- 要約・通知 ----------
def finalize(call_id: int, reason: str = "") -> None:
    call = db.get_call(call_id)
    if not call or call["ended_at"]:
        return
    senior = db.get_senior(call["senior_id"])
    turns = db.get_transcript(call_id)
    user_said = [t for t in turns if t["role"] == "user" and t["text"] != "(応答なし)"]

    if not user_said:
        result = {
            "summary": f"今日はお話しできませんでした。{reason}".strip(),
            "mood": "不明", "meal": "不明", "sleep": "不明",
            "alert_level": "watch",
            "alert_reason": reason or "会話が成立しませんでした",
        }
    else:
        try:
            result = llm.summarize(senior, turns)
        except Exception as e:
            print(f"[summary error] {e!r}")
            result = llm.parse_summary("")

    # 通話中に応答が途切れた場合は、会話の有無にかかわらず至急確認にする
    if reason and "応答がありません" in reason:
        result["alert_level"] = "urgent"
        result["alert_reason"] = reason

    db.finish_call(call_id, result["summary"], result["alert_level"])
    sent = notify.send_to_family(senior, notify.format_report(senior, result))
    if sent:
        db.mark_notified(call_id)
