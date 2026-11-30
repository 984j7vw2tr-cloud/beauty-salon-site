import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["PUBLIC_BASE_URL"] = "http://testserver"
os.environ["ADMIN_TOKEN"] = "tok"
os.environ["ALLOW_SHORT_TOKEN"] = "1"

from fastapi.testclient import TestClient
from app import db, llm, main, notify

client = TestClient(main.app)
sent = []


def setup_module(_):
    db.init()
    notify.send_to_family = lambda s, m: sent.append(m) or True
    main.notify.send_to_family = notify.send_to_family


def mk_senior():
    r = client.post("/admin/seniors", headers={"x-admin-token": "tok"},
                    json={"name": "花子", "phone": "+819000000001", "profile": "畑仕事が好き"})
    assert r.status_code == 200
    return r.json()["id"]


def test_admin_requires_token():
    assert client.post("/admin/seniors", json={"name": "a", "phone": "+81"}).status_code == 401


def test_normal_call_ends_and_notifies(monkeypatch):
    sid = mk_senior()
    replies = iter([("今日は何を食べましたか？", False), ("よかったです。またお電話しますね。", True)])
    monkeypatch.setattr(llm, "next_reply", lambda s, t: next(replies))
    monkeypatch.setattr(llm, "summarize", lambda s, t: {
        "summary": "元気に過ごされています。", "mood": "元気", "meal": "食べた",
        "sleep": "良好", "alert_level": "none", "alert_reason": ""})

    r = client.post(f"/twilio/voice?senior_id={sid}", data={"CallSid": "CA1"})
    assert "花子さん" in r.text and "<Gather" in r.text
    call = db.get_call_by_sid("CA1")
    r = client.post(f"/twilio/gather?call_id={call['id']}", data={"SpeechResult": "元気だよ"})
    assert "<Gather" in r.text
    r = client.post(f"/twilio/gather?call_id={call['id']}", data={"SpeechResult": "ご飯食べたよ"})
    assert "<Hangup" in r.text
    done = db.get_call(call["id"])
    assert done["ended_at"] and done["alert_level"] == "none"
    assert any("元気に過ごされています" in m for m in sent)


def test_silence_twice_is_urgent(monkeypatch):
    sid = mk_senior_2()
    client.post(f"/twilio/voice?senior_id={sid}", data={"CallSid": "CA2"})
    cid = db.get_call_by_sid("CA2")["id"]
    client.post(f"/twilio/gather?call_id={cid}&miss=0", data={"SpeechResult": ""})
    r = client.post(f"/twilio/gather?call_id={cid}&miss=2", data={"SpeechResult": ""})
    assert "<Hangup" in r.text
    assert db.get_call(cid)["alert_level"] == "urgent"


def mk_senior_2():
    r = client.post("/admin/seniors", headers={"x-admin-token": "tok"},
                    json={"name": "太郎", "phone": "+819000000002"})
    return r.json()["id"]


def test_voicemail_not_spoken_to():
    sid = mk_senior_3()
    r = client.post(f"/twilio/voice?senior_id={sid}", data={"CallSid": "CA3", "AnsweredBy": "machine_start"})
    assert "<Say" not in r.text and "<Hangup" in r.text


def mk_senior_3():
    return client.post("/admin/seniors", headers={"x-admin-token": "tok"},
                       json={"name": "次郎", "phone": "+819000000003"}).json()["id"]


def test_parse_summary_fallback():
    assert llm.parse_summary("not json")["alert_level"] == "watch"
    assert llm.parse_summary('{"summary":"x","alert_level":"bogus"}')["alert_level"] == "watch"
