import os
from dotenv import load_dotenv

load_dotenv()

CG_KEY = os.getenv("CG_KEY", "")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
DB_PATH = os.getenv("DB_PATH", "payout_guard.db")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic").lower()   # anthropic or gemini
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite" if LLM_PROVIDER == "gemini" else "claude-sonnet-5-5")

CG_BASE = "https://pro-api.coingecko.com/api/v3"
NETWORK = "solana"
TIMEZONE = "Africa/Lagos"

# A token counts as a stablecoin only if CoinGecko says so (by coin id), never by symbol alone.
STABLE_COIN_IDS = {"usd-coin", "tether", "paypal-usd", "global-dollar"}
# Symbols scammers copy. If a token uses one of these but CoinGecko does not list it, it is a lookalike.
WELL_KNOWN_SYMBOLS = {"SOL", "USDC", "USDT", "PYUSD", "USDG", "BTC", "ETH"}
NATIVE_ADDRESS = "11111111111111111111111111111111"

# Thresholds (fractions). Change here, nowhere else.
DEFAULT_PEG_WATCH = 0.005                                  # 0.5% away from $1
PEG_WATCH = float(os.getenv("PEG_WATCH", DEFAULT_PEG_WATCH))   # lower it in .env only for a demo
PEG_WARN = float(os.getenv("PEG_WARN", 0.02))              # 2% away from $1
SELL_WATCH = 0.005     # sale is 0.5% of pool liquidity
SELL_WARN = 0.02       # sale is 2% of pool liquidity
THIN_LIQUIDITY_USD = 10_000
LOW_GT_SCORE = 50
BIG_SWING_24H = 30.0   # percent
MAX_HOLDINGS_CHECKED = 8

JUNK_USD = 0.05          # flagged tokens worth less than this are grouped as junk
TELEGRAM_CHUNK = 3800    # Telegram rejects messages over 4096 characters
MIN_POOL_AGE_DAYS = 3    # pools younger than this are ignored when older ones exist
