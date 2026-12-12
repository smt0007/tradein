# =============================================================================
# config/secrets.py
# Credentials are read from environment variables / the project-root .env file.
#
# NEVER commit real credentials.  Copy .env.example to .env and fill it in.
#
# The previous Deriv PAT has been removed from the source tree because it was
# expired and should never be stored in code.  Rotate any token that was ever
# hard-coded here.
# =============================================================================

from config.env import get_env

# --- OANDA v20 (practice by default) ---------------------------------------
OANDA_ACCOUNT_ID = get_env("OANDA_ACCOUNT_ID")
OANDA_API_TOKEN = get_env("OANDA_API_TOKEN")
OANDA_ENV = get_env("OANDA_ENV", "practice").lower()  # practice | live

# --- Deriv (legacy client only) --------------------------------------------
DERIV_TOKEN = get_env("DERIV_TOKEN")
DERIV_APP_ID = get_env("DERIV_APP_ID")

# --- Notifications (optional) ----------------------------------------------
TELEGRAM_BOT_TOKEN = get_env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = get_env("TELEGRAM_CHAT_ID")
