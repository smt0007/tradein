# PTM — Automated Forex Research & Demo Trading

A single-strategy, cost-aware forex system for **GBPUSD H1** with a **D1 bias**,
built to be validated on historical data and then run fully automatically on a
free **OANDA v20 practice** account.

> **Reality check:** no system can guarantee accuracy. This project targets a
> *positive expectancy after spread and slippage*, validated out-of-sample. A
> demo account is for validating execution and behaviour, not for proving
> future profit.

---

## What it does

- Downloads candles (Yahoo Finance) into one SQLite repository.
- Computes causal indicators (`ema20/50/200`, RSI, MACD, ATR, ADX, swing bias,
  support/resistance, candle patterns) on **closed bars only**.
- Applies one strategy used by both the backtester and the live runner.
- Sizes positions at **0.5% of account equity**, stops at `1.5 × ATR`, targets
  at `1.5R`, with a **2% daily-loss** guard and **1 open trade max**. Sizing
  converts account currency to the instrument's quote currency (e.g. an AUD
  account trading GBP_USD uses the live AUD/USD rate).
- Backtests event-by-event with spread, slippage and intrabar stop/target order.
- Closes positions after `96` H1 bars, matching the backtest's time exit.
- Runs a demo loop against OANDA (`--dry-run` by default, `--execute` to trade).

The strategy is trend-continuation: EMA stack + HTF bias + MACD + RSI band +
ADX strength. Swing alignment and the S/R proximity filter are **off by
default** because both reduced out-of-sample performance on GBPUSD.

### Validated configuration (GBPUSD H1)

The current defaults were chosen from an in-sample / out-of-sample study using
**side-aware** support/resistance levels:

| Metric (full history, 1 pip spread + 0.3 pip slippage) | Value |
| --- | --- |
| Trades | 88 |
| Profit factor | 1.39 |
| Win rate | 48.9% |
| Expectancy | +0.197 R / trade |
| Max drawdown | 3.1% |
| Return at 0.5% risk | +8.8% over ~3 years |

Out-of-sample (Jul 2025 → Dec 2026): PF 1.45–1.57 across the 48/96-bar variants.
Positive in 2025 and 2026, flat in 2024, and it survives a 2.5-pip spread. It
does **not** generalise to EURUSD, USDCHF or USDJPY, so treat it as a
GBPUSD-specific candidate, not a universal edge. Small samples mean the demo is
the next real test.

---

## Project layout

```
config/       settings (env-driven), .env loader, secrets
core/         data repository, indicators, strategy, backtest, risk
brokers/      OANDA v20 REST adapter
live/         demo runner + runtime state
data/         Yahoo ingestion into core.data
scripts/      refresh_data.py, run_backtest.py, check_oanda.py, research_grid.py,
              service wrappers + deploy/start/stop/status helpers
database/     forex.db (market data), runtime.db (live state)
dashboard/    Streamlit viewer (dashboard/live_dashboard.py)
deploy/       cloud deployment: Caddyfile, setup_vm.sh, packaging, guide
Dockerfile, docker-compose.yml   container stack (runner + dashboard + Caddy)
```

Legacy files (`sprint*_run.py`, `trading/deriv_client.py`, old engines) are kept
for reference and are **not** part of the current pipeline.

---

## Setup

Use the project virtual environment (Python 3.12):

```powershell
C:\PTM\venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 1. Refresh market data

```powershell
C:\PTM\venv\Scripts\python.exe scripts\refresh_data.py --symbol GBPUSD --timeframe H1
C:\PTM\venv\Scripts\python.exe scripts\refresh_data.py --symbol GBPUSD --timeframe D1
```

The script also prints a data-quality report (row counts, duplicates, range).

### 2. Backtest

```powershell
C:\PTM\venv\Scripts\python.exe scripts\run_backtest.py
C:\PTM\venv\Scripts\python.exe scripts\run_backtest.py --rr 2.0 --breakeven 1.0
C:\PTM\venv\Scripts\python.exe scripts\run_backtest.py --symbol EURUSD --json out.json
```

Outputs trades, win rate, profit factor, return, drawdown, expectancy (R),
Sharpe-per-trade and a verdict. Treat `PF < 1.1` or fewer than ~60 trades as a
reject.

### 3. Connect OANDA practice

1. Create a free practice account at <https://www.oanda.com/>.
2. Open **My Account → Manage API Access → Generate** a personal token.
3. Copy `.env.example` to `.env` and fill in:

   ```
   OANDA_ACCOUNT_ID=101-004-0000000-001
   OANDA_API_TOKEN=your-practice-token
   OANDA_ENV=practice
   ```

4. Verify credentials, pricing and sizing:

   ```powershell
   C:\PTM\venv\Scripts\python.exe scripts\check_oanda.py
   ```

### 4. Run the demo

```powershell
# one evaluation cycle, no orders
C:\PTM\venv\Scripts\python.exe -m live.runner --once

# continuous dry-run loop (logs signals only)
C:\PTM\venv\Scripts\python.exe -m live.runner

# fully automatic demo trading
C:\PTM\venv\Scripts\python.exe -m live.runner --execute
```

`--execute` (or `PTM_EXECUTE_TRADES=1`) is required to send orders. The default
is always dry-run.

---

## Safety controls

| Control | Default | Where |
| --- | --- | --- |
| Execute orders | **off** | `PTM_EXECUTE_TRADES` / `--execute` |
| Risk per trade | 0.5% | `PTM_RISK_PCT` |
| Max daily loss | 2% | `PTM_MAX_DAILY_LOSS_PCT` |
| Max open trades | 1 | `PTM_MAX_OPEN_TRADES` |
| Max trades / day | 2 | `PTM_MAX_TRADES_PER_DAY` |
| Max spread | 3 pips | `PTM_MAX_SPREAD_PIPS` |
| Kill switch | file / env | `STOP` file or `PTM_KILL_SWITCH=1` |

To stop trading immediately, create a file named `STOP` in the project root (or
set `PTM_KILL_SWITCH=1`). The runner skips all new entries while it exists.

Runtime state (open trade mirror, signals, equity, day-start equity) lives in
`database/runtime.db`. Logs go to `logs/demo.log`.

---

## Deployment (always-on)

### Free cloud (recommended — no card, keeps running when your PC is off)

Deploy on **GitHub Actions** (hourly bot) + **Streamlit Community Cloud**
(dashboard). Both are free with a GitHub account and need no payment method.
Full step-by-step guide: [`deploy/GITHUB_FREE.md`](deploy/GITHUB_FREE.md).

```powershell
# push the project to your public GitHub repo, then add the OANDA secrets
powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\push_to_github.ps1 `
    -RepoUrl https://github.com/<you>/<repo>.git
```

### Card-required alternative (VPS + Docker)

If you ever want a traditional always-on server, [`deploy/README.md`](deploy/README.md)
has a Docker Compose stack (runner + dashboard + Caddy HTTPS/password). Note
that Oracle Cloud "Always Free" still asks for a card for identity
verification, so it is not a no-card option.

The rest of this section covers running on the local machine (starts at logon).

The runner and dashboard run as **self-restarting services** so they start
automatically at logon and recover from crashes.

### One-time install

```powershell
# installs hidden launchers in the current user's Startup folder
powershell -ExecutionPolicy Bypass -File scripts\deploy_autostart.ps1 -Start
```

This creates two files in
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`:

- `PTM Runner.vbs` → `scripts\service_runner.ps1`
- `PTM Dashboard.vbs` → `scripts\service_dashboard.ps1`

Both wrappers keep the underlying Python process alive, restarting it after a
crash (runner: 30 s, dashboard: 15 s), and use a lock file to prevent duplicate
instances. No administrator rights are required.

An alternative Task Scheduler mode is available with `-ScheduledTasks`
(restart-on-failure, single instance), but the Startup-folder mode is the
default because it is the most reliable without elevation.

### Daily controls

```powershell
# start now, fully detached from the terminal/app
powershell -ExecutionPolicy Bypass -File scripts\start_services.ps1

# restart both
powershell -ExecutionPolicy Bypass -File scripts\start_services.ps1 -Restart

# check tasks / processes / dashboard / runner heartbeat
powershell -ExecutionPolicy Bypass -File scripts\status_services.ps1

# stop both (does not remove autostart)
powershell -ExecutionPolicy Bypass -File scripts\stop_services.ps1

# remove autostart entirely
powershell -ExecutionPolicy Bypass -File scripts\deploy_autostart.ps1 -Uninstall
```

### Dashboard

Run the live dashboard on <http://localhost:8501> (it is started automatically
by the deployment above):

```powershell
C:\PTM\venv\Scripts\python.exe -m streamlit run dashboard\live_dashboard.py
```

It shows equity/NAV, the open position, the H1 chart with EMAs/RSI/MACD, the
daily-loss guard, trade and signal history, the live log, and an
**Expected vs Live** overlay of the validated backtest against the demo account.
Pause/resume buttons create or remove the `STOP` file.

Service logs:

| File | Contents |
| --- | --- |
| `logs/demo.log` | runner decisions and trades |
| `logs/service_runner.log` | runner wrapper start/stop/restart events |
| `logs/service_dashboard.log` | dashboard wrapper events |
| `logs/service_*_console.log` | raw Python stdout/stderr |

---

## Configuration

All settings are environment variables loaded from `.env` (see `.env.example`)
or the process environment. Notable knobs:

- `PTM_SYMBOL`, `PTM_TIMEFRAME`, `PTM_HTF_TIMEFRAME`
- `PTM_MIN_ADX`, `PTM_RSI_LONG_MIN/MAX`, `PTM_RSI_SHORT_MIN/MAX`
- `PTM_MIN_SR_DISTANCE_PIPS`, `PTM_REQUIRE_HTF_BIAS`
- `PTM_ATR_SL_MULTIPLIER`, `PTM_TARGET_RR`, `PTM_MIN_RR`
- `PTM_BREAKEVEN_AT_R` (0 disables breakeven stops)
- `PTM_SPREAD_PIPS`, `PTM_SLIPPAGE_PIPS`

---

## Research workflow

Do **not** tune on the full history and then report the same numbers. Use the
in-sample / out-of-sample splitter:

```powershell
C:\PTM\venv\Scripts\python.exe scripts\research_grid.py
```

It writes `research_grid_results.csv` with IS and OOS metrics for each
combination. Only configurations that hold up on both halves, and across more
than one pair, are worth adopting.

---

## Known limitations

- Yahoo candles are indicative; OANDA pricing is the execution truth.
- Sizing assumes account currency equals the quote currency (true for GBP_USD).
- Intrabar backtest assumes the stop is hit before the target when both are
  touched in the same bar (conservative).
- The daily-loss guard is reset by UTC day and persisted in `runtime.db`.
- Legacy Deriv integration is dead (`wss://ws.derivws.com` returns HTTP 520);
  it is not used.
