#!/usr/bin/env bash
# =============================================================================
# deploy/bootstrap.sh
# Turnkey server-side setup for the PTM cloud stack.
#
# Run on the server (after uploading/extracting the tarball):
#   sudo bash /opt/ptm/deploy/bootstrap.sh
#
# It installs Docker, asks for the few secrets, generates the dashboard
# password hash, writes deploy/.env, and starts the stack.
# =============================================================================
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo bash $0"
  exit 1
fi

ROOT=/opt/ptm
cd "$ROOT"

echo "============================================================"
echo " PTM cloud bootstrap"
echo "============================================================"

# --- 1. Docker + firewall ---------------------------------------------------
bash deploy/setup_vm.sh

# --- 2. Configuration -------------------------------------------------------
read -rp "OANDA account ID [101-011-41201743-001]: " OANDA_ACCOUNT_ID
OANDA_ACCOUNT_ID=${OANDA_ACCOUNT_ID:-101-011-41201743-001}

read -rsp "OANDA practice API token (hidden): " OANDA_API_TOKEN; echo
if [ -z "$OANDA_API_TOKEN" ]; then
  echo "ERROR: token is required."
  exit 1
fi

read -rp "Public IPv4 of this server: " PUBLIC_IP
if [ -z "$PUBLIC_IP" ]; then
  echo "ERROR: public IP is required."
  exit 1
fi

# Accept a bare IP (auto sslip.io hostname) or a full hostname.
if [[ "$PUBLIC_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  DASH_HOST="${PUBLIC_IP}.sslip.io"
else
  DASH_HOST="$PUBLIC_IP"
fi

read -rp "Dashboard username [ptm]: " DASH_USER
DASH_USER=${DASH_USER:-ptm}

read -rsp "Dashboard password (hidden): " DASH_PASS; echo
if [ -z "$DASH_PASS" ]; then
  echo "ERROR: password is required."
  exit 1
fi

read -rp "ACME email (for the HTTPS certificate): " ACME_EMAIL
if [ -z "$ACME_EMAIL" ]; then
  echo "ERROR: email is required."
  exit 1
fi

# --- 3. Generate the bcrypt hash -------------------------------------------
echo "Generating dashboard password hash..."
DASH_PASS_HASH=$(docker run --rm caddy:2.8.4 caddy hash-password --plaintext "$DASH_PASS")

# --- 4. Write deploy/.env ---------------------------------------------------
{
  echo "OANDA_ACCOUNT_ID=${OANDA_ACCOUNT_ID}"
  echo "OANDA_API_TOKEN=${OANDA_API_TOKEN}"
  echo "OANDA_ENV=practice"
  echo "OANDA_INSTRUMENT=GBP_USD"
  echo "PTM_SYMBOL=GBPUSD"
  echo "PTM_TIMEFRAME=H1"
  echo "PTM_HTF_TIMEFRAME=D1"
  echo "PTM_RISK_PCT=0.5"
  echo "PTM_MAX_DAILY_LOSS_PCT=2.0"
  echo "PTM_MAX_OPEN_TRADES=1"
  echo "PTM_MAX_TRADES_PER_DAY=2"
  echo "PTM_MIN_RR=1.5"
  echo "PTM_TARGET_RR=1.5"
  echo "PTM_SPREAD_PIPS=1.0"
  echo "PTM_SLIPPAGE_PIPS=0.3"
  echo "PTM_CHECK_INTERVAL_SEC=60"
  echo "DASH_HOST=${DASH_HOST}"
  echo "DASH_USER=${DASH_USER}"
  echo "DASH_PASS_HASH=${DASH_PASS_HASH}"
  echo "ACME_EMAIL=${ACME_EMAIL}"
} > deploy/.env
chmod 600 deploy/.env

mkdir -p state logs database

# --- 5. Start ---------------------------------------------------------------
echo "Building and starting containers (this can take a few minutes)..."
docker compose up -d --build

echo
echo "============================================================"
echo " PTM is starting."
echo " Dashboard: https://${DASH_HOST}"
echo " Username : ${DASH_USER}"
echo
echo " The HTTPS certificate can take 1-2 minutes."
echo " Follow logs: docker compose logs -f runner"
echo "============================================================"
