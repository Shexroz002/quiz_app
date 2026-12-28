from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, RedisDsn


class Settings(BaseSettings):
    # FastAPI
    app_name: str = "Rate Limiter Service"
    debug: bool = False
    environment: str = "production"
    DATABASE_URL: str
    APP_TIME_ZONE: str = "Asia/Tashkent"
    DATABASE_TIME_ZONE: str = "UTC"
    # Redis
    redis_dsn: RedisDsn = Field("redis://localhost:6379/0", env="REDIS_DSN")
    redis_pool_size: int = 20

    # Logging
    log_level: str = "INFO"
    json_logs: bool = True
    SECRET_KEY:str
    ALGORITHM:str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES:int=30
    REFRESH_TOKEN_EXPIRE_DAYS:int=30
    REDIS_URL :str
    CELERY_BROKER_URL :str
    CELERY_RESULT_BACKEND :str

    UPLOAD_DIR: str = "media/quiz/file"
    AVATAR_DIR: str = "media/avatars"
    CHAT_UPLOAD_DIR: str = "media/uploads"
    MAX_PDF_SIZE: int = 5 * 1024 * 1024
    MAX_CHAT_FILE_SIZE: int = 50 * 1024 * 1024

    GEMINI_API_KEY: str
    GEMINI_MODEL: str

    OPENAI_API_KEY: str | None = None
    OPENAI_MODEL: str = "gpt-4.1-mini"

    MISTRAL_API_KEY: str
    MISTRAL_MODEL: str
    MISTRAL_REQUEST_TIMEOUT_SEC: int = Field(default=120, gt=0)
    MISTRAL_RETRY_MAX_ELAPSED_SEC: int = Field(default=30, gt=0)

    DEEPSEEK_API_KEY: str | None = None
    DEEPSEEK_MODEL: str = "deepseek-chat"
    ANTHROPIC_API_KEY: str
    ANTHROPIC_MODEL: str
    ANTHROPIC_REQUEST_TIMEOUT_SEC: int = Field(default=120, gt=0)
    #: Javob chuqurligi: low | medium | high | xhigh | max. Bo'sh qoldirilsa,
    #: model o'z standart darajasida ishlaydi.
    ANTHROPIC_EFFORT: str | None = "medium"
    #: Model 128K gacha chiqara oladi, oqim bilan ishlaganda tavsiya etilgan
    #: standart esa 64K. 32K kam edi: 9 betlik, 3 variantli imtihon varaqasi
    #: 90 savol va ~34 ming token berdi va javob yarmida uzilib qoldi.
    ANTHROPIC_MAX_OUTPUT_TOKENS: int = Field(default=64000, gt=0)

    #: Bitta PDF so'rovining to'liq byudjeti. Provayderning o'z timeout'i
    #: (ANTHROPIC_REQUEST_TIMEOUT_SEC) oqim ikki bo'lak orasida qotib
    #: qolganini sezadi; bu esa butun so'rov qancha davom etishi mumkinligini
    #: belgilaydi. 68 betlik test ~50 soniyada tahlil bo'ladi, shuning uchun
    #: 120 soniya zich hujjatda yetmay qolardi: 90 savollik varaq 199
    #: soniyada tahlil bo'ldi.
    AI_PDF_TIMEOUT_SEC: int = Field(default=600, gt=0)
    BASE_URL: str = "https://api.myedunova.uz"
    # Mongo is gone from the stack (no container, nothing listening). These stay
    # only because the chat module -- switched off in both clients but kept
    # built -- still imports app.core.database.mongodb, which constructs a motor
    # client at import time. Defaults, not required fields, so .env does not
    # have to carry credentials for a database that is not there. The URL must
    # stay a syntactically valid one: motor raises ConfigurationError on an
    # empty host and the API would not start. It never connects, because motor
    # dials lazily and no chat code runs.
    MONGO_INITDB_ROOT_USERNAME: str = ""
    MONGO_INITDB_ROOT_PASSWORD: str = ""
    MONGODB_URL: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "chat_db"
    TELEGRAM_BOT_TOKEN: str
    TELEGRAM_WEBAPP_URL: str | None = None

    # Step-by-step solutions. Separate from GEMINI_MODEL on purpose: quiz
    # generation keeps its own model, and solving needs one that reasons.
    # An alias, not a pinned name: on 2026-10-05 gemini-2.5-flash worked in the
    # morning and answered 404 "no longer available to new users" by the
    # afternoon. Each row records the concrete model that wrote it.
    # Which model writes solutions: "anthropic" (ANTHROPIC_MODEL) or "gemini"
    # (SOLUTION_MODEL and its fallbacks).
    SOLUTION_PROVIDER: str = "anthropic"
    SOLUTION_MODEL: str = "gemini-flash-latest"
    # Reading a photo is transcription, not reasoning: a light model is enough,
    # answers faster, and draws on a separate per-model quota.
    SOLUTION_RECOGNIZE_MODEL: str = "gemini-flash-lite-latest"
    # Tried in order when the main model's daily quota is spent or the model is
    # withdrawn (404). Quotas are counted per model, so on the free tier — 20
    # requests a day each — this keeps solving alive. Comma-separated.
    SOLUTION_FALLBACK_MODELS: str = "gemini-3.7-flash,gemini-3.5-flash"
    SOLUTION_DAILY_LIMIT: int = Field(default=10, gt=0)
    SOLUTION_UPLOAD_DIR: str = "media/solve"
    SOLUTION_MAX_IMAGE_BYTES: int = 8 * 1024 * 1024
    SOLUTION_TIMEOUT_SEC: int = Field(default=60, gt=0)
    # One deadline for a whole task — every call, retry and fallback inside it.
    # Without it, a busy provider (503s that took 79 s to arrive, a 504 after
    # 89 s) once kept a student waiting 199 s for a failure.
    SOLUTION_TASK_BUDGET_SEC: int = Field(default=120, gt=0)
    # A photo is read inside an HTTP call the app waits on for 30 s.
    SOLUTION_RECOGNIZE_BUDGET_SEC: int = Field(default=25, gt=0)
    # Caps how long the model thinks. Unbounded, the same school problem took
    # 24 s once and timed out at 129 s the next time.
    SOLUTION_THINKING_BUDGET: int = Field(default=4096, ge=0)

    # Bellashuv: a 1 : 1 duel on one subject, matched from a queue.
    DUEL_QUESTIONS: int = Field(default=20, gt=0)
    DUEL_SECONDS: int = Field(default=600, gt=0)
    # Once two wait in a subject's queue, everybody in it sees the others for this
    # long before the server picks the pairs.
    DUEL_PICK_SEC: int = Field(default=5, ge=0)
    # From the pick to the first question: the app marks the picked opponent in
    # the list, then shows the VS card counting to the same instant on both phones.
    DUEL_COUNTDOWN_SEC: int = Field(default=6, ge=0)
    # How long a dropped player may stay away before the other may finish alone.
    DUEL_RECONNECT_GRACE_SEC: int = Field(default=60, ge=0)
    DUEL_REACTION_COOLDOWN_SEC: int = Field(default=10, ge=0)
    # Questions either player met in a duel this recently are used last.
    DUEL_FRESH_DAYS: int = Field(default=30, ge=0)
    # The same two players are matched at most this many times in a row while
    # somebody else is waiting.
    DUEL_SAME_PAIR_LIMIT: int = Field(default=3, gt=0)
    # Waiting alone this long, a student is matched with one of the server's
    # stand-in players instead.
    DUEL_BOT_AFTER_SEC: int = Field(default=70, ge=0)
    # How many stand-in accounts the server keeps.
    DUEL_BOTS: int = Field(default=36, gt=0)

    # Push notifications (FCM). The Firebase service-account JSON; unset turns
    # pushes off. Never commit the file.
    FIREBASE_CREDENTIALS_FILE: str | None = None
    # No pushes in these local hours: a reminder waits for the morning, an
    # invitation (stale by then) is dropped.
    PUSH_QUIET_START: str = "22:00"
    PUSH_QUIET_END: str = "07:30"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
