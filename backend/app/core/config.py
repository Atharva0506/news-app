import logging
from decimal import Decimal
from typing import Optional, List
from urllib.parse import urlparse

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("app.core.config")

LAMPORTS_PER_SOL = 1_000_000_000

SOLANA_NETWORKS = ("devnet", "testnet", "mainnet-beta")
# Older deploys used SOLANA_MODE=DEVNET; it always meant "verify on-chain".
_LEGACY_REAL_MODES = {"DEVNET", "MAINNET", "MAINNET-BETA", "LIVE"}

class Settings(BaseSettings):
    """
    Application Settings
    
    Loads configuration from environment variables.
    Sensitive keys (API keys, Secrets) are read from .env file.
    """

    # --- Project Metadata ---
    PROJECT_NAME: str = "News AI"
    API_V1_STR: str = "/api/v1"
    APP_ENV: str = "development"  # Options: development, production
    DEBUG: bool = True
    NEWS_MODE: str = "LIVE"

    # --- Authentication ---
    SECRET_KEY: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 1 week
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # --- Database Configuration ---
    # Supports both local component-based config and production connection strings
    DATABASE_URL: Optional[str] = None
    POSTGRES_SERVER: Optional[str] = None
    POSTGRES_USER: Optional[str] = None
    POSTGRES_PASSWORD: Optional[str] = None
    POSTGRES_DB: Optional[str] = None
    POSTGRES_PORT: int = 5432

    # --- AI Services ---
    GOOGLE_API_KEY: str
    GEMINI_MODEL: str = "gemini-2.5-flash-lite"
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "llama-3.1-8b-instant"
    # One policy for every LLM call: each attempt gets at most LLM_TIMEOUT_SECONDS,
    # a call makes at most LLM_MAX_ATTEMPTS (Gemini, then Groq), and everything an
    # HTTP request does with LLMs shares LLM_REQUEST_BUDGET_SECONDS.
    LLM_TIMEOUT_SECONDS: float = 20.0
    LLM_MAX_ATTEMPTS: int = 2
    LLM_REQUEST_BUDGET_SECONDS: float = 60.0
    # A provider that answers 429 is skipped for this long, then tried again.
    LLM_RATE_LIMIT_COOLDOWN_SECONDS: float = 60.0
    # Optional USD prices per million tokens, used only by the admin cost
    # report. Unset = the report shows token counts and cost null.
    GEMINI_USD_PER_MTOK_INPUT: Optional[float] = None
    GEMINI_USD_PER_MTOK_OUTPUT: Optional[float] = None
    GROQ_USD_PER_MTOK_INPUT: Optional[float] = None
    GROQ_USD_PER_MTOK_OUTPUT: Optional[float] = None

    # --- Blockchain / Payments (Solana) ---
    SOLANA_MODE: str = "TEST"  # TEST (simulated, never in production) or REAL
    SOLANA_NETWORK: str = "devnet"  # devnet, testnet or mainnet-beta
    SOLANA_RPC_URL: str = "https://api.devnet.solana.com"
    SOLANA_MERCHANT_WALLET: Optional[str] = None  # public address only
    PRO_PLAN_PRICE_SOL: float = 0.05
    PRO_PLAN_DURATION_DAYS: int = 30
    # Max time /payments/verify waits for the RPC before answering "pending".
    PAYMENT_VERIFY_WAIT_SECONDS: float = 5.0
    # Validator clocks drift; allow this much before the intent's creation time.
    PAYMENT_BLOCK_TIME_TOLERANCE_SECONDS: int = 60

    # --- CORS / Security ---
    FRONTEND_ORIGIN: str = "http://localhost:5173,http://localhost:8080,http://127.0.0.1:5173,https://newsai.atharvanaik.me,https://news-app-delta-mocha-27.vercel.app"

    # --- Redis (Optional — falls back to InMemoryCache if not set) ---
    REDIS_URL: Optional[str] = None

    # --- Feature Flags ---
    ENABLE_EMAIL_VERIFICATION: bool = False
    ENABLE_FORGOT_PASSWORD: bool = False

    # --- Email (Resend) ---
    RESEND_API_KEY: str = "re_123456789"  # Placeholder, will come from .env
    MAIL_FROM_NAME: str = "News App Support"
    MAIL_FROM_EMAIL: str = "onboarding@contact.atharvanaik.me"  # Use verified domain to send to anyone
    TEST_EMAIL_RECIPIENT: str = "atharvancoder@gmail.com" # For dev mode redirection

    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        """
        Constructs the Database URI.
        In production, prefers DATABASE_URL.
        In development, constructs from individual POSTGRES_* components.
        """
        if self.APP_ENV == "production" and self.DATABASE_URL:
            url = self.DATABASE_URL
            # Fix Render's default postgres:// scheme
            if url.startswith("postgres://"):
                url = url.replace("postgres://", "postgresql://", 1)
            # Force asyncpg driver if not specified
            if url.startswith("postgresql://") and not url.startswith("postgresql+asyncpg://"):
                url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

            # Fix sslmode argument for asyncpg
            if "sslmode=" in url:
                 url = url.replace("sslmode=", "ssl=")

            # Remove channel_binding if present (not supported by asyncpg connect)
            if "channel_binding=" in url:
                url = url.replace("&channel_binding=prefer", "").replace("?channel_binding=prefer", "")
                url = url.replace("&channel_binding=require", "").replace("?channel_binding=require", "")

            return url

        if self.POSTGRES_SERVER and self.POSTGRES_USER and self.POSTGRES_PASSWORD:
            return (
                f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
                f"@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            )

        return ""

    @model_validator(mode="after")
    def _validate_payments(self) -> "Settings":
        mode = self.SOLANA_MODE.strip().upper()
        if mode in _LEGACY_REAL_MODES:
            logger.warning("SOLANA_MODE=%s is deprecated; treating it as REAL", mode)
            mode = "REAL"
        if mode not in ("TEST", "REAL"):
            raise ValueError("SOLANA_MODE must be TEST or REAL")
        self.SOLANA_MODE = mode

        network = self.SOLANA_NETWORK.strip().lower()
        if network == "mainnet":
            network = "mainnet-beta"
        if network not in SOLANA_NETWORKS:
            raise ValueError(f"SOLANA_NETWORK must be one of {', '.join(SOLANA_NETWORKS)}")
        self.SOLANA_NETWORK = network

        if self.APP_ENV == "production" and mode == "TEST":
            raise ValueError(
                "SOLANA_MODE=TEST accepts simulated payments and is refused when APP_ENV=production"
            )

        # Provider URLs name their cluster (api.devnet.solana.com,
        # devnet.helius-rpc.com, solana-mainnet.quiknode.pro, ...). Reject a URL
        # that names a different cluster; the genesis hash is checked at runtime too.
        host = (urlparse(self.SOLANA_RPC_URL).hostname or "").lower()
        named = {n for n in ("devnet", "testnet", "mainnet") if n in host}
        expected = "mainnet" if network == "mainnet-beta" else network
        if named and expected not in named:
            raise ValueError(f"SOLANA_RPC_URL points at {'/'.join(sorted(named))} but SOLANA_NETWORK is {network}")

        if mode == "REAL":
            if not self.SOLANA_MERCHANT_WALLET:
                raise ValueError("SOLANA_MERCHANT_WALLET is required when SOLANA_MODE=REAL")
            from solders.pubkey import Pubkey

            try:
                Pubkey.from_string(self.SOLANA_MERCHANT_WALLET)
            except ValueError:
                raise ValueError("SOLANA_MERCHANT_WALLET is not a valid Solana address")

        if self.PRO_PLAN_PRICE_SOL <= 0:
            raise ValueError("PRO_PLAN_PRICE_SOL must be positive")
        return self

    @property
    def PLAN_PRICES_LAMPORTS(self) -> dict[str, int]:
        """Server-side price per plan. The client never chooses the amount."""
        return {"pro": int(Decimal(str(self.PRO_PLAN_PRICE_SOL)) * LAMPORTS_PER_SOL)}

    @property
    def GOOGLE_API_KEYS(self) -> List[str]:
        """Returns a list of Google API keys from a comma-separated string."""
        return [key.strip() for key in self.GOOGLE_API_KEY.split(",") if key.strip()]



    @property
    def CORS_ORIGINS(self) -> List[str]:
        """Returns a list of allowed CORS origins."""
        return [origin.strip() for origin in self.FRONTEND_ORIGIN.split(",") if origin.strip()]

    # Pydantic Config
    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore"
    )

settings = Settings()
