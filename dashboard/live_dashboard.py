# =============================================================================
# dashboard/live.py
# Read-only live dashboard for the OANDA demo runner.
#
# Run from the project root:
#   C:\PTM\venv\Scripts\python.exe -m streamlit run dashboard/live.py
#
# It reads the same runtime.db as the runner and, when credentials are
# available, pulls live account/pricing/candles from OANDA practice.
# =============================================================================

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import requests
import streamlit as st

# Streamlit requires set_page_config to be the first Streamlit command.
st.set_page_config(
    page_title="PTM Live Demo",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------------------------
# Cloud bootstrap (Streamlit Community Cloud / any hosted deployment)
#
# * Secrets entered in the Streamlit Cloud UI are copied into the environment
#   so the existing config modules pick them up.
# * PTM_STATE_DB_URL points at the runtime.db published by the GitHub Actions
#   workflow.  Download it before importing config/live.state so that
#   RUNTIME_PATH resolves to the fresh copy.
# ---------------------------------------------------------------------------

def _bootstrap_cloud() -> None:
    try:
        for key in st.secrets:
            value = st.secrets[key]
            if isinstance(value, (str, int, float, bool)):
                os.environ.setdefault(key, str(value))
    except Exception:  # no secrets file locally — that's fine
        pass

    url = os.getenv("PTM_STATE_DB_URL")
    if not url:
        return

    target = Path(os.getenv("PTM_RUNTIME_PATH", "/tmp/ptm_runtime.db"))
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(response.content)
        os.replace(tmp, target)  # atomic, so a failed download can't corrupt it
        os.environ["PTM_RUNTIME_PATH"] = str(target)
    except Exception as exc:  # keep the local DB if the download fails
        print(f"State download failed: {exc}")


_bootstrap_cloud()

import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
from plotly.subplots import make_subplots  # noqa: E402

from brokers.oanda import OandaClient, OandaError  # noqa: E402
from config.settings import (  # noqa: E402
    KILL_SWITCH_FILE,
    LOG_DIR,
    MAX_DAILY_LOSS_PCT,
    MAX_HOLD_BARS,
    MAX_TRADES_PER_DAY,
    OANDA_GRANULARITY,
    OANDA_INSTRUMENT,
    RISK_PCT,
    SYMBOL_NAME,
    TARGET_RR,
    TIMEFRAME,
)
from core.backtest import run_backtest  # noqa: E402
from core.data import load_candles  # noqa: E402
from core.indicators import add_indicators  # noqa: E402
from core.risk import utc_today  # noqa: E402
from live import state  # noqa: E402

state.init_state()


# ---------------------------------------------------------------------------
# Optional password gate (set DASH_PASSWORD in Streamlit secrets / env)
# ---------------------------------------------------------------------------

_DASH_PASSWORD = os.getenv("DASH_PASSWORD", "")
if _DASH_PASSWORD and not st.session_state.get("_ptm_authenticated"):
    import hmac

    st.title("PTM Live Demo")
    st.caption("Password required")
    _entered = st.text_input("Password", type="password")
    if st.button("Enter"):
        if hmac.compare_digest(_entered, _DASH_PASSWORD):
            st.session_state["_ptm_authenticated"] = True
            st.rerun()
        else:
            st.error("Incorrect password")
    st.stop()


# ---------------------------------------------------------------------------
# Data loaders (cached so auto-refresh does not hammer OANDA)
# ---------------------------------------------------------------------------

@st.cache_data(ttl=20, show_spinner=False)
def fetch_live_data() -> dict:
    out = {
        "source": "local DB",
        "account": None,
        "pricing": None,
        "open_trades": [],
        "h1": None,
        "d1": None,
        "rate": 1.0,
        "error": None,
    }

    client = None
    try:
        client = OandaClient()
    except OandaError as exc:
        out["error"] = str(exc)

    if client is not None:
        try:
            summary = client.get_account_summary()
            out["account"] = {
                "account_id": summary.account_id,
                "currency": summary.currency,
                "balance": summary.balance,
                "nav": summary.nav,
                "unrealized_pl": summary.unrealized_pl,
                "margin_available": summary.margin_available,
                "margin_used": summary.margin_used,
                "open_trade_count": summary.open_trade_count,
            }
            out["pricing"] = client.get_pricing(OANDA_INSTRUMENT)
            out["open_trades"] = client.get_open_trades()
            out["h1"] = client.get_candles(
                OANDA_INSTRUMENT,
                granularity=OANDA_GRANULARITY.get(TIMEFRAME, "H1"),
                count=500,
                include_incomplete=False,
            )
            out["d1"] = client.get_candles(
                OANDA_INSTRUMENT,
                granularity=OANDA_GRANULARITY.get("D1", "D"),
                count=300,
                include_incomplete=False,
            )
            quote = OANDA_INSTRUMENT.split("_")[1]
            out["rate"] = client.get_conversion_rate(summary.currency, quote)
            out["source"] = "OANDA practice"
        except (OandaError, Exception) as exc:  # noqa: BLE001 - dashboard must render
            out["error"] = str(exc)

    if out["h1"] is None or out["h1"].empty:
        out["h1"] = load_candles(SYMBOL_NAME, TIMEFRAME, limit=500)
        out["d1"] = load_candles(SYMBOL_NAME, "D1", limit=300)
        if out["source"] == "OANDA practice":
            out["source"] = "local DB (OANDA fallback)"

    out["h1"] = add_indicators(out["h1"])
    return out


def load_equity() -> pd.DataFrame:
    with state.session() as conn:
        frame = pd.read_sql_query(
            "SELECT ts, balance, nav, open_trades FROM equity ORDER BY id", conn
        )
    if not frame.empty:
        frame["ts"] = pd.to_datetime(frame["ts"], utc=True, errors="coerce")
    return frame


def load_trades(limit: int = 200) -> pd.DataFrame:
    with state.session() as conn:
        frame = pd.read_sql_query(
            "SELECT * FROM trades ORDER BY id DESC LIMIT ?", conn, params=(limit,)
        )
    return frame


def load_signals(limit: int = 50) -> pd.DataFrame:
    with state.session() as conn:
        frame = pd.read_sql_query(
            "SELECT * FROM signals ORDER BY id DESC LIMIT ?", conn, params=(limit,)
        )
    return frame


@st.cache_data(ttl=3600, show_spinner="Running backtest…")
def load_backtest() -> dict:
    """Run the validated backtest on the local DB (cached for an hour)."""
    try:
        result = run_backtest(SYMBOL_NAME, TIMEFRAME)
    except Exception as exc:  # noqa: BLE001 - dashboard must render
        return {"error": str(exc)}
    return result


def log_tail(lines: int = 40) -> str:
    path = LOG_DIR / "demo.log"
    if not path.exists():
        return "No log file yet."
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(content[-lines:])
    except OSError as exc:
        return f"Could not read log: {exc}"


# ---------------------------------------------------------------------------
# Chart
# ---------------------------------------------------------------------------

def build_chart(h1: pd.DataFrame, open_trade: dict | None) -> go.Figure:
    df = h1.tail(220)
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.03,
        row_heights=[0.62, 0.19, 0.19],
    )

    fig.add_trace(
        go.Candlestick(
            x=df.index,
            open=df["open"],
            high=df["high"],
            low=df["low"],
            close=df["close"],
            name="Price",
            increasing_line_color="#26a69a",
            decreasing_line_color="#ef5350",
        ),
        row=1,
        col=1,
    )

    for ema_col, color, label in [
        ("ema20", "#1f77b4", "EMA 20"),
        ("ema50", "#ff7f0e", "EMA 50"),
        ("ema200", "#d62728", "EMA 200"),
    ]:
        if ema_col in df.columns:
            fig.add_trace(
                go.Scatter(
                    x=df.index,
                    y=df[ema_col],
                    mode="lines",
                    line=dict(color=color, width=1.1),
                    name=label,
                ),
                row=1,
                col=1,
            )

    if open_trade:
        for key, color, dash, label in [
            ("entry", "#ffffff", "solid", "Entry"),
            ("stop_loss", "#ef5350", "dash", "SL"),
            ("take_profit", "#26a69a", "dash", "TP"),
        ]:
            value = open_trade.get(key)
            if value is None:
                continue
            fig.add_hline(
                y=float(value),
                line=dict(color=color, width=1, dash=dash),
                row=1,
                col=1,
                annotation_text=f"{label} {float(value):.5f}",
                annotation_position="right",
            )

    if "rsi" in df.columns:
        fig.add_trace(
            go.Scatter(
                x=df.index, y=df["rsi"], mode="lines",
                line=dict(color="#9467bd", width=1.2), name="RSI",
            ),
            row=2, col=1,
        )
        fig.add_hline(y=70, line=dict(color="#ef5350", width=1, dash="dot"), row=2, col=1)
        fig.add_hline(y=30, line=dict(color="#26a69a", width=1, dash="dot"), row=2, col=1)
        fig.update_yaxes(range=[0, 100], title_text="RSI", row=2, col=1)

    if "macd" in df.columns:
        fig.add_trace(
            go.Scatter(
                x=df.index, y=df["macd"], mode="lines",
                line=dict(color="#1f77b4", width=1.1), name="MACD",
            ),
            row=3, col=1,
        )
    if "macd_signal" in df.columns:
        fig.add_trace(
            go.Scatter(
                x=df.index, y=df["macd_signal"], mode="lines",
                line=dict(color="#ff7f0e", width=1.1), name="Signal",
            ),
            row=3, col=1,
        )
    if "macd_hist" in df.columns:
        colors = ["#26a69a" if v >= 0 else "#ef5350" for v in df["macd_hist"].fillna(0.0)]
        fig.add_trace(
            go.Bar(x=df.index, y=df["macd_hist"], marker_color=colors, name="Hist"),
            row=3, col=1,
        )

    fig.update_layout(
        height=640,
        template="plotly_dark",
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", y=1.02, x=0),
        margin=dict(l=10, r=90, t=24, b=10),
    )
    fig.update_yaxes(title_text="Price", row=1, col=1)
    fig.update_yaxes(title_text="MACD", row=3, col=1)
    return fig


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

st.sidebar.title("⚙️ PTM Live")
st.sidebar.caption(f"{SYMBOL_NAME} · {TIMEFRAME} · RR {TARGET_RR} · {RISK_PCT}% risk")

cloud_mode = bool(os.getenv("PTM_STATE_DB_URL"))

kill_active = bool(KILL_SWITCH_FILE.exists()) or os.getenv(
    "PTM_KILL_SWITCH", "0"
).lower() in {"1", "true", "yes", "on"}

if cloud_mode:
    st.sidebar.info(
        "Pause/resume is controlled by the GitHub repository variable "
        "`PTM_KILL_SWITCH` (Settings → Secrets and variables → Actions → "
        "Variables). Set it to `1` to pause new entries."
    )
elif kill_active:
    st.sidebar.error("⛔ Entries paused (STOP file / kill switch)")
    if st.sidebar.button("▶️ Resume entries", width="stretch"):
        try:
            KILL_SWITCH_FILE.unlink(missing_ok=True)
            st.sidebar.success("Removed STOP file.")
        except OSError as exc:
            st.sidebar.error(f"Could not remove STOP: {exc}")
        st.rerun()
else:
    st.sidebar.success("✅ Entries enabled")
    if st.sidebar.button("⏸️ Pause new entries", width="stretch"):
        try:
            KILL_SWITCH_FILE.write_text(
                f"paused from dashboard {datetime.now(timezone.utc).isoformat()}",
                encoding="utf-8",
            )
            st.sidebar.warning("STOP file created. Open trades are unaffected.")
        except OSError as exc:
            st.sidebar.error(f"Could not create STOP: {exc}")

st.sidebar.divider()
st.sidebar.caption(
    f"Max hold {MAX_HOLD_BARS} bars · max {MAX_TRADES_PER_DAY} trades/day · "
    f"daily loss cap {MAX_DAILY_LOSS_PCT}%"
)


# ---------------------------------------------------------------------------
# Render (auto-refreshing fragment)
# ---------------------------------------------------------------------------

@st.fragment(run_every=30)
def render_live() -> None:
    data = fetch_live_data()
    account = data["account"]
    pricing = data["pricing"]
    open_trade = state.get_open_trade()
    equity = load_equity()
    trades = load_trades()
    signals = load_signals()

    # ----- header ---------------------------------------------------------
    left, right = st.columns([3, 1])
    with left:
        st.title("📈 PTM Live Demo")
        st.caption(
            f"Data: {data['source']} · refreshed "
            f"{datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}"
        )
    with right:
        mode = state.get_kv("runner_mode") or "unknown"
        heartbeat = state.get_kv("runner_heartbeat") or "—"
        st.metric("Runner", mode)
        st.caption(f"Heartbeat: {heartbeat}")

    if data["error"]:
        st.warning(f"OANDA: {data['error']}")

    # ----- headline metrics ----------------------------------------------
    nav = account["nav"] if account else (float(equity["nav"].iloc[-1]) if not equity.empty and pd.notna(equity["nav"].iloc[-1]) else 0.0)
    balance = account["balance"] if account else (float(equity["balance"].iloc[-1]) if not equity.empty else 0.0)
    currency = account["currency"] if account else "AUD"

    today = utc_today().isoformat()
    day_start = state.get_kv(f"day_start_equity:{today}")
    day_start = float(day_start) if day_start else None
    day_pnl = (nav - day_start) if day_start else 0.0
    loss_pct = ((day_start - nav) / day_start * 100.0) if day_start else 0.0

    open_pnl = 0.0
    if data["open_trades"]:
        open_pnl = sum(float(t.get("unrealized_pl", 0.0)) for t in data["open_trades"])

    cols = st.columns(6)
    cols[0].metric("Equity (NAV)", f"{nav:,.2f} {currency}", delta=f"{day_pnl:+,.2f} today")
    cols[1].metric("Balance", f"{balance:,.2f} {currency}")
    cols[2].metric("Open P&L", f"{open_pnl:+,.2f} {currency}")
    cols[3].metric("Open trades", f"{len(data['open_trades'])} / 1")
    cols[4].metric("Trades today", f"{state.trades_opened_today()} / {MAX_TRADES_PER_DAY}")
    cols[5].metric("Today realized", f"{state.daily_realized_pnl():+,.2f} {currency}")

    # ----- daily loss guard ----------------------------------------------
    used = max(0.0, min(loss_pct / MAX_DAILY_LOSS_PCT, 1.0)) if MAX_DAILY_LOSS_PCT else 0.0
    guard_col, pos_col = st.columns([1, 2])

    with guard_col:
        st.subheader("🛡️ Daily risk guard")
        if day_start:
            st.progress(used, text=f"{loss_pct:.2f}% / {MAX_DAILY_LOSS_PCT:.2f}% daily loss used")
            st.caption(f"Day start: {day_start:,.2f} {currency}")
        else:
            st.caption("No day-start equity recorded yet (runner has not cycled today).")

        if pricing:
            pip = 0.0001 if "JPY" not in OANDA_INSTRUMENT else 0.01
            spread_pips = (pricing["ask"] - pricing["bid"]) / pip
            st.metric("Spread", f"{spread_pips:.2f} pips")
            st.caption(f"Bid {pricing['bid']:.5f} · Ask {pricing['ask']:.5f}")

    with pos_col:
        st.subheader("📌 Open position")
        if open_trade:
            entry = float(open_trade["entry"])
            sl = float(open_trade["stop_loss"]) if open_trade.get("stop_loss") is not None else None
            tp = float(open_trade["take_profit"]) if open_trade.get("take_profit") is not None else None
            units = float(open_trade["units"])
            side = open_trade["signal"]
            p1, p2, p3, p4 = st.columns(4)
            p1.metric("Side", side)
            p2.metric("Units", f"{units:,.0f}")
            p3.metric("Entry", f"{entry:.5f}")
            p4.metric("Open P&L", f"{open_pnl:+,.2f} {currency}")
            p5, p6, p7, p8 = st.columns(4)
            p5.metric("Stop loss", f"{sl:.5f}" if sl is not None else "—")
            p6.metric("Take profit", f"{tp:.5f}" if tp is not None else "—")
            p7.metric("Risk pips", f"{abs(entry - sl) / 0.0001:.1f}" if sl is not None else "—")
            p8.metric("Opened", str(open_trade.get("opened_at", "—"))[:19])
        else:
            st.info("No open position.")

    # ----- chart ----------------------------------------------------------
    st.plotly_chart(build_chart(data["h1"], open_trade), width="stretch")

    # ----- tabs -----------------------------------------------------------
    tab_trades, tab_signals, tab_equity, tab_expected, tab_logs = st.tabs(
        ["🧾 Trades", "📡 Signals", "📈 Equity", "🎯 Expected vs Live", "📜 Log"]
    )

    with tab_trades:
        if trades.empty:
            st.caption("No trades recorded yet.")
        else:
            view = trades.copy()
            for col in ["opened_at", "closed_at"]:
                if col in view.columns:
                    view[col] = pd.to_datetime(view[col], utc=True, errors="coerce").dt.strftime("%Y-%m-%d %H:%M")
            if "pnl_usd" in view.columns:
                view = view.rename(columns={"pnl_usd": f"pnl_{currency}"})
            st.dataframe(
                view[[
                    "id", "symbol", "signal", "units", "entry", "stop_loss",
                    "take_profit", "opened_at", "closed_at", "exit_price",
                    f"pnl_{currency}", "outcome", "status",
                ]],
                width="stretch",
                hide_index=True,
                height=360,
            )

    with tab_signals:
        if signals.empty:
            st.caption("No signals recorded yet.")
        else:
            view = signals.copy()
            if "reasons" in view.columns:
                view["reasons"] = view["reasons"].astype(str).str.slice(0, 120)
            st.dataframe(
                view[[
                    "created_at", "bar_time", "signal", "score", "entry",
                    "stop_loss", "take_profit", "rr", "acted", "reasons",
                ]],
                width="stretch",
                hide_index=True,
                height=360,
            )

    with tab_equity:
        if equity.empty:
            st.caption("No equity snapshots yet.")
        else:
            daily = (
                equity.dropna(subset=["nav"])
                .assign(day=lambda d: d["ts"].dt.date)
                .groupby("day", as_index=False)
                .last()
            )
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(
                    x=daily["day"], y=daily["nav"], mode="lines+markers",
                    line=dict(color="#26a69a", width=2), name="NAV",
                )
            )
            fig.update_layout(
                height=360, template="plotly_dark",
                margin=dict(l=10, r=10, t=20, b=10),
                yaxis_title=f"NAV ({currency})", xaxis_title="",
            )
            st.plotly_chart(fig, width="stretch")
            st.caption(f"{len(equity):,} snapshots · showing daily close")

    with tab_expected:
        bt = load_backtest()
        if bt.get("error"):
            st.warning(f"Backtest unavailable: {bt['error']}")
        else:
            m = bt["metrics"]
            st.caption(
                f"Validated backtest · {bt['bars']:,} bars · "
                f"{bt['start']:%Y-%m-%d} → {bt['end']:%Y-%m-%d} · "
                "1.0 pip spread + 0.3 pip slippage"
            )
            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric("Backtest PF", f"{m['profit_factor']:.2f}")
            k2.metric("Trades", m["total_trades"])
            k3.metric("Win rate", f"{m['win_rate']:.1f}%")
            k4.metric("Expectancy", f"{m['expectancy_r']:+.3f} R")
            k5.metric("Max drawdown", f"{m['max_drawdown_pct']:.1f}%")

            # Rebase the backtest curve to the live starting balance so the
            # two series can be compared on one axis.
            curve = bt.get("equity_curve") or []
            if curve:
                bt_df = pd.DataFrame(curve, columns=["ts", "equity"])
                bt_df["ts"] = pd.to_datetime(bt_df["ts"], utc=True, errors="coerce")
                base = float(bt["initial_equity"]) or 1.0
                start_bal = (
                    float(equity["nav"].dropna().iloc[0])
                    if not equity.empty and equity["nav"].notna().any()
                    else float(bt["initial_equity"])
                )
                bt_df["rebased"] = bt_df["equity"] / base * start_bal

                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=bt_df["ts"], y=bt_df["rebased"], mode="lines",
                        line=dict(color="#8a8f98", width=1.4, dash="dot"),
                        name="Backtest (rebased)",
                    )
                )
                if not equity.empty and equity["nav"].notna().any():
                    live = equity.dropna(subset=["nav"])
                    fig.add_trace(
                        go.Scatter(
                            x=live["ts"], y=live["nav"], mode="lines+markers",
                            line=dict(color="#26a69a", width=2),
                            name="Live NAV",
                        )
                    )
                fig.update_layout(
                    height=380, template="plotly_dark",
                    margin=dict(l=10, r=10, t=20, b=10),
                    yaxis_title=f"Equity ({currency})",
                    legend=dict(orientation="h", y=1.02, x=0),
                )
                st.plotly_chart(fig, width="stretch")
                st.caption(
                    "Dotted line = what the validated backtest would have done "
                    "at your starting balance; solid line = your demo account. "
                    "Live has far fewer trades, so expect it to diverge."
                )

    with tab_logs:
        st.code(log_tail(60), language="log")


render_live()
