# 見守りAI (MVP)

毎日、高齢者に自動で電話 → 会話(体調・食事・気持ち) → 要約 → 家族にLINE通知。

## 仕組み
Twilio(発信・日本語音声認識・読み上げ) → FastAPI → Claude(会話/要約) → LINE(家族通知)

- 会話: `app/llm.py`(1発話60文字以内、診断はしない、緊急時は119案内)
- 異常判定: 要約時に `none / watch / urgent` を判定。通話中の無応答は `urgent`
- 留守電にはAIは話さず、未応答として家族に通知

## セットアップ
1. `pip install -r requirements.txt`
2. `.env.example` を参考に環境変数を設定(Anthropic / Twilio / LINE)
3. `ngrok http 8000` で公開し、`PUBLIC_BASE_URL` に設定
4. `uvicorn app.main:app --port 8000`
5. 高齢者を登録: `POST /admin/seniors`(ヘッダ `X-Admin-Token`)
6. 発信テスト: `POST /admin/call/{senior_id}` (まず自分の携帯で)
7. 毎日の発信は cron 等で `/admin/call/{id}` を叩く

## テスト
`python -m pytest`(LLMはモック。実機の通話品質は別途検証が必要)

## 未実装・要検討
- 発信時間帯の管理、再発信(不在時)
- 家族のLINE user_id取得フロー(LINE公式アカウントの友だち追加 → Webhook)
- 方言認識の精度検証(Twilio標準の音声認識で岩手の方言がどこまで通るか)
- 通話録音・個人情報の同意取得、利用規約
- 管理画面、課金
