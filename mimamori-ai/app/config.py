import os

# Claude
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
# 会話は低遅延・低コストが重要。必要に応じて環境変数で差し替える。
CHAT_MODEL = os.getenv("CHAT_MODEL", "claude-haiku-5-5")
SUMMARY_MODEL = os.getenv("SUMMARY_MODEL", "claude-sonnet-5-5")

# Twilio
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")
# Twilioから到達できる公開URL(ngrok等)。例: https://xxxx.ngrok.app
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "")

# LINE Messaging API(家族への通知)。未設定ならコンソール出力のみ。
LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")

# 管理APIの簡易認証(通話開始エンドポイント用)
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
# テスト用。本番では絶対に設定しない。
ALLOW_SHORT_TOKEN = os.getenv("ALLOW_SHORT_TOKEN", "") == "1"

DB_PATH = os.getenv("DB_PATH", "mimamori.db")

# 読み上げ音声(Twilio Say)。日本語の男声/女声。
TTS_VOICE = os.getenv("TTS_VOICE", "Polly.Mizuki")
TTS_LANGUAGE = "ja-JP"

# 1通話の最大やり取り回数(長電話・コスト暴走の防止)
MAX_TURNS = int(os.getenv("MAX_TURNS", "8"))
