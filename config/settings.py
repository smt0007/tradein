# =============================================================================
# config/settings.py
# Single source of configuration for the PTM forex platform.
#
# All values can be overridden through the project-root .env file or the
# process environment.  No secrets belong in this file.
# =============================================================================

from __future__ import annotations

import sys
from pathlib import Path

# Make the project importable no matter where the process was launched from.
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.env import get_env, get_env_bool, get_env_float, get_env_int  # noqa: E402


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

DATABASE_DIR = BASE_DIR / "database"
DATABASE_PATH = str(DATABASE_DIR / "forex.db")
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"
# PTM_RUNTIME_PATH lets the cloud dashboard point at a downloaded state file.
RUNTIME_PATH = get_env("PTM_RUNTIME_PATH", str(DATABASE_DIR / "runtime.db"))
LOG_DIR = BASE_DIR / "logs"
STATE_PATH = BASE_DIR / "state.json"


# ---------------------------------------------------------------------------
# Instruments
# ---------------------------------------------------------------------------

# clean name -> Yahoo Finance ticker
SYMBOLS: dict[str, str] = {
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "USDJPY": "USDJPY=X",
    "USDCHF": "USDCHF=X",
    "AUDUSD": "AUDUSD=X",
    "NZDUSD": "NZDUSD=X",
}

# Yahoo ticker -> clean name (used by data/fetcher.py)
SYMBOL_NAMES: dict[str, str] = {v: k for k, v in SYMBOLS.items()}

# clean name -> OANDA v20 instrument
OANDA_INSTRUMENTS: dict[str, str] = {
    "EURUSD": "EUR_USD",
    "GBPUSD": "GBP_USD",
    "USDJPY": "USD_JPY",
    "USDCHF": "USD_CHF",
    "AUDUSD": "AUD_USD",
    "NZDUSD": "NZD_USD",
}


# ---------------------------------------------------------------------------
# Timeframes
# ---------------------------------------------------------------------------

# internal label -> Yahoo interval
TIMEFRAMES: dict[str, str] = {
    "M15": "15m",
    "H1": "1h",
    "H4": "4h",
    "D1": "1d",
}

# internal label -> Yahoo maximum history period
TIMEFRAME_PERIODS: dict[str, str] = {
    "M15": "60d",
    "H1": "730d",
    "H4": "730d",
    "D1": "5y",
}

# internal label -> OANDA granularity
OANDA_GRANULARITY: dict[str, str] = {
    "M15": "M15",
    "H1": "H1",
    "H4": "H4",
    "D1": "D",
}


# ---------------------------------------------------------------------------
# Trading target
# ---------------------------------------------------------------------------

SYMBOL_NAME = get_env("PTM_SYMBOL", "GBPUSD")
SYMBOL = SYMBOLS.get(SYMBOL_NAME, f"{SYMBOL_NAME}=X")
OANDA_INSTRUMENT = get_env(
    "OANDA_INSTRUMENT", OANDA_INSTRUMENTS.get(SYMBOL_NAME, "GBP_USD")
)
TIMEFRAME = get_env("PTM_TIMEFRAME", "H1")
HTF_TIMEFRAME = get_env("PTM_HTF_TIMEFRAME", "D1")

# Pip size is derived from the instrument, not from price magnitude.
PIP_SIZE = get_env_float("PTM_PIP_SIZE", 0.0001)


# ---------------------------------------------------------------------------
# Account / risk
# ---------------------------------------------------------------------------

# Fallback balance used only when no broker account is connected.
ACCOUNT_BALANCE = get_env_float("PTM_ACCOUNT_BALANCE", 10_000.0)

# Conservative profile chosen for demo validation.
RISK_PCT = get_env_float("PTM_RISK_PCT", 0.5)
MAX_DAILY_LOSS_PCT = get_env_float("PTM_MAX_DAILY_LOSS_PCT", 2.0)
MAX_OPEN_TRADES = get_env_int("PTM_MAX_OPEN_TRADES", 1)
MAX_TRADES_PER_DAY = get_env_int("PTM_MAX_TRADES_PER_DAY", 2)

# Stop / target construction.
ATR_SL_MULTIPLIER = get_env_float("PTM_ATR_SL_MULTIPLIER", 1.5)
ATR_TP_MULTIPLIER = get_env_float("PTM_ATR_TP_MULTIPLIER", 3.0)
MIN_RR = get_env_float("PTM_MIN_RR", 1.5)
TARGET_RR = get_env_float("PTM_TARGET_RR", 1.5)
MIN_STOP_PIPS = get_env_float("PTM_MIN_STOP_PIPS", 5.0)
MAX_STOP_PIPS = get_env_float("PTM_MAX_STOP_PIPS", 80.0)

# Risk guard: cap notional exposure as a multiple of account equity.
MAX_NOTIONAL_MULTIPLE = get_env_float("PTM_MAX_NOTIONAL_MULTIPLE", 10.0)

# Reject entries when the live spread is abnormally wide (news / rollover).
MAX_SPREAD_PIPS = get_env_float("PTM_MAX_SPREAD_PIPS", 3.0)

# Move the stop to breakeven after this many R (0 disables).
BREAKEVEN_AT_R = get_env_float("PTM_BREAKEVEN_AT_R", 0.0)

# Close a position after this many H1 bars (matches the backtest TIME exit).
MAX_HOLD_BARS = get_env_int("PTM_MAX_HOLD_BARS", 96)


# ---------------------------------------------------------------------------
# Strategy filters
# ---------------------------------------------------------------------------

SESSION_START_UTC = get_env_int("PTM_SESSION_START_UTC", 7)
SESSION_END_UTC = get_env_int("PTM_SESSION_END_UTC", 20)
TRADE_WEEKDAYS = {0, 1, 2, 3, 4}  # Monday..Friday (UTC)

MIN_ADX = get_env_float("PTM_MIN_ADX", 22.0)
RSI_LONG_MIN = get_env_float("PTM_RSI_LONG_MIN", 55.0)
RSI_LONG_MAX = get_env_float("PTM_RSI_LONG_MAX", 72.0)
RSI_SHORT_MIN = get_env_float("PTM_RSI_SHORT_MIN", 28.0)
RSI_SHORT_MAX = get_env_float("PTM_RSI_SHORT_MAX", 45.0)

# Minimum distance (in pips) between entry and the opposing S/R level.
# 0 disables the filter: with side-aware levels it blocked too many setups
# and hurt out-of-sample results.
MIN_SR_DISTANCE_PIPS = get_env_float("PTM_MIN_SR_DISTANCE_PIPS", 0.0)

# HTF bias is required for a trade.
REQUIRE_HTF_BIAS = get_env_bool("PTM_REQUIRE_HTF_BIAS", True)
REQUIRE_SWING_ALIGNMENT = get_env_bool("PTM_REQUIRE_SWING_ALIGNMENT", False)


# ---------------------------------------------------------------------------
# Transaction costs (backtest + paper)
# ---------------------------------------------------------------------------

SPREAD_PIPS = get_env_float("PTM_SPREAD_PIPS", 1.0)
SLIPPAGE_PIPS = get_env_float("PTM_SLIPPAGE_PIPS", 0.3)
COMMISSION_PER_LOT = get_env_float("PTM_COMMISSION_PER_LOT", 0.0)


# ---------------------------------------------------------------------------
# Execution loop
# ---------------------------------------------------------------------------

CHECK_INTERVAL_SEC = get_env_int("PTM_CHECK_INTERVAL_SEC", 60)
BAR_CLOSE_BUFFER_SEC = get_env_int("PTM_BAR_CLOSE_BUFFER_SEC", 15)

# If true the runner sends real demo orders. If false it only logs signals.
EXECUTE_TRADES = get_env_bool("PTM_EXECUTE_TRADES", False)

# A file named STOP in the project root (or PTM_KILL_SWITCH=1) halts trading.
# PTM_STOP_FILE lets containers share the kill switch across services.
KILL_SWITCH_FILE = Path(get_env("PTM_STOP_FILE", str(BASE_DIR / "STOP")))


# ---------------------------------------------------------------------------
# Legacy compatibility aliases used by the original sprint scripts
# ---------------------------------------------------------------------------

STAKE_AMOUNT = get_env_float("PTM_STAKE_AMOUNT", 10.0)
STOP_LOSS_USD = get_env_float("PTM_STOP_LOSS_USD", 10.0)
TAKE_PROFIT_USD = get_env_float("PTM_TAKE_PROFIT_USD", 15.0)
MULTIPLIER = get_env_int("PTM_MULTIPLIER", 100)
