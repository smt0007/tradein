# =============================================================================
# dashboard/app.py
# Forex Intelligence Platform — Sprint 8 Streamlit dashboard.
#
# Run from the project root:
#   streamlit run dashboard/app.py
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import pandas as pd

from indicators.engine import get_analysis
from market_structure.structure import analyse_structure
from support_resistance.sr_engine import get_sr_levels
from momentum.momentum_engine import get_momentum_analysis
from confluence.confluence_engine import get_confluence
from risk.risk_engine import validate_and_build_trade


# ---------------------------------------------------------------------------
# Page config (must be the first Streamlit call)
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="Forex Intelligence Platform",
    page_icon="\U0001f4c8",
    layout="wide",
)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PAIRS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD"]


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

st.sidebar.title("\u2699\ufe0f Settings")
symbol = st.sidebar.selectbox("Currency Pair", PAIRS)
timeframe = st.sidebar.selectbox("Timeframe", ["M15", "H1", "D1"])
candles = st.sidebar.slider("Candles to analyse", 100, 1000, 300, 50)
account = st.sidebar.number_input("Account Balance ($)", 1000, 100000, 10000, 1000)
risk_pct = st.sidebar.slider("Risk per trade (%)", 0.5, 3.0, 1.0, 0.5)
analyse_btn = st.sidebar.button(
    "\U0001f50d Analyse", use_container_width=True
)
st.sidebar.divider()
st.sidebar.caption("Forex Intelligence Platform v1.0")


# ---------------------------------------------------------------------------
# Main area header
# ---------------------------------------------------------------------------

st.title("\U0001f4c8 Forex Intelligence Platform")
st.caption("Professional market analysis engine")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def _scanner_row(pair: str, tf: str) -> dict:
    """Run confluence for one pair; cached so the scanner stays fast."""
    try:
        c = get_confluence(pair, tf, 200)
        if not c:
            return {
                "Pair": pair,
                "Signal": "—",
                "Confidence": 0,
                "Trend": "—",
                "Momentum": "—",
            }
        return {
            "Pair": pair,
            "Signal": c.get("signal", "—"),
            "Confidence": c.get("confidence", 0),
            "Trend": "—",  # confluence dict doesn't expose trend; use analyse_structure if needed
            "Momentum": "—",
        }
    except Exception:
        return {
            "Pair": pair,
            "Signal": "Error",
            "Confidence": 0,
            "Trend": "—",
            "Momentum": "—",
        }


def _build_chart(df: pd.DataFrame, sr: dict) -> go.Figure:
    """Build the 3-row candlestick + RSI + MACD chart with S/R overlays."""

    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.60, 0.20, 0.20],
    )

    # Row 1 — candlesticks + EMAs + S/R levels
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

    for ema_col, color, width, label in [
        ("ema20", "#1f77b4", 1.0, "EMA 20"),
        ("ema50", "#ff7f0e", 1.0, "EMA 50"),
        ("ema200", "#d62728", 1.5, "EMA 200"),
    ]:
        if ema_col in df.columns:
            fig.add_trace(
                go.Scatter(
                    x=df.index,
                    y=df[ema_col],
                    mode="lines",
                    line=dict(color=color, width=width),
                    name=label,
                ),
                row=1,
                col=1,
            )

    # Support levels (green dashed).
    for lvl in sr.get("support", []) or []:
        if lvl is None:
            continue
        fig.add_hline(
            y=lvl,
            line=dict(color="#26a69a", width=1, dash="dash"),
            row=1,
            col=1,
            annotation_text=f"S {lvl}",
            annotation_position="right",
        )

    # Resistance levels (red dashed).
    for lvl in sr.get("resistance", []) or []:
        if lvl is None:
            continue
        fig.add_hline(
            y=lvl,
            line=dict(color="#ef5350", width=1, dash="dash"),
            row=1,
            col=1,
            annotation_text=f"R {lvl}",
            annotation_position="right",
        )

    # Row 2 — RSI.
    if "rsi" in df.columns:
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=df["rsi"],
                mode="lines",
                line=dict(color="#9467bd", width=1.2),
                name="RSI",
            ),
            row=2,
            col=1,
        )

        # Overbought / oversold reference lines + shaded neutral band.
        fig.add_hline(y=70, line=dict(color="#ef5350", width=1, dash="dash"),
                      row=2, col=1, annotation_text="70")
        fig.add_hline(y=30, line=dict(color="#26a69a", width=1, dash="dash"),
                      row=2, col=1, annotation_text="30")
        fig.add_hrect(y0=30, y1=70, fillcolor="rgba(255,255,255,0.05)",
                      line_width=0, row=2, col=1)

    # Row 3 — MACD.
    macd_colors = [
        "#26a69a" if (v is not None and v >= 0) else "#ef5350"
        for v in df["macd_hist"]
    ] if "macd_hist" in df.columns else []

    if "macd" in df.columns:
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=df["macd"],
                mode="lines",
                line=dict(color="#1f77b4", width=1.2),
                name="MACD",
            ),
            row=3,
            col=1,
        )
    if "macd_signal" in df.columns:
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=df["macd_signal"],
                mode="lines",
                line=dict(color="#ff7f0e", width=1.2),
                name="Signal",
            ),
            row=3,
            col=1,
        )
    if "macd_hist" in df.columns:
        fig.add_trace(
            go.Bar(
                x=df.index,
                y=df["macd_hist"],
                marker_color=macd_colors,
                name="Histogram",
            ),
            row=3,
            col=1,
        )

    fig.update_layout(
        height=700,
        template="plotly_dark",
        showlegend=True,
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", y=1.02, x=0),
        margin=dict(l=10, r=10, t=30, b=10),
    )
    fig.update_yaxes(title_text="Price", row=1, col=1)
    fig.update_yaxes(title_text="RSI", range=[0, 100], row=2, col=1)
    fig.update_yaxes(title_text="MACD", row=3, col=1)

    return fig


# ---------------------------------------------------------------------------
# Multi-Pair Scanner (always visible)
# ---------------------------------------------------------------------------

with st.expander("\U0001f52d Multi-Pair Scanner", expanded=False):
    with st.spinner("Scanning pairs..."):
        rows = [_scanner_row(pair, timeframe) for pair in PAIRS]
    scanner_df = pd.DataFrame(rows, columns=["Pair", "Signal", "Confidence", "Trend", "Momentum"])
    st.dataframe(scanner_df, use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# Main Analysis
# ---------------------------------------------------------------------------

if analyse_btn:
    with st.spinner("Running full analysis..."):
        try:
            df = get_analysis(symbol, timeframe, candles)
            if df is None or df.empty:
                st.warning(f"No data for {symbol} {timeframe}. Run sprint1_run.py first.")
                st.stop()

            structure = analyse_structure(symbol, timeframe, candles)
            sr = get_sr_levels(symbol, timeframe, candles)
            momentum = get_momentum_analysis(symbol, timeframe, candles)
            confluence = get_confluence(symbol, timeframe, candles)
            trade = validate_and_build_trade(
                confluence,
                account_balance=account,
                risk_pct=risk_pct,
                min_rr=1.5,
                atr=(df["atr"].iloc[-1] if "atr" in df.columns and pd.notna(df["atr"].iloc[-1]) else None),
            )

            # ---- Row 1: Signal banner ----------------------------------
            col1, col2, col3 = st.columns(3)
            col1.metric(
                "Signal",
                trade["signal"] if trade.get("valid") else "WAIT",
            )
            col2.metric(
                "Confidence",
                f"{confluence.get('confidence', 0)}/100",
            )
            col3.metric(
                "Grade",
                trade.get("quality", "—") if trade.get("valid") else "—",
            )

            # ---- Row 2: Chart ------------------------------------------
            fig = _build_chart(df, sr)
            st.plotly_chart(fig, use_container_width=True)

            # ---- Row 3: Analysis cards ---------------------------------
            c1, c2, c3, c4 = st.columns(4)

            with c1:
                st.subheader("\U0001f4ca Market Structure")
                trend = structure.get("trend", {}) or {}
                st.metric("Trend", trend.get("trend", "—"))
                st.metric("Score", f"{trend.get('score', 0)}/100")
                st.metric("Strength", trend.get("trend_strength", "—"))
                st.caption(f"ADX: {trend.get('adx', 0)}")

            with c2:
                st.subheader("\u26a1 Momentum")
                rsi_d = momentum.get("rsi", {}) or {}
                st.metric("Overall", momentum.get("overall", "—"))
                st.metric("RSI", f"{rsi_d.get('rsi', 0)}")
                st.metric("Zone", rsi_d.get("rsi_zone", "—"))
                st.caption(f"Divergence: {rsi_d.get('divergence', 'None')}")

            with c3:
                st.subheader("\U0001f30a Volatility")
                vol = momentum.get("volatility", {}) or {}
                st.metric("State", vol.get("volatility", "—"))
                atr_val = sr.get("atr", 0) or 0
                st.metric("ATR", f"{atr_val:.5f}")
                tradeable_label = (
                    "Yes \u2705" if vol.get("tradeable") else "No \u274c"
                )
                st.metric("Tradeable", tradeable_label)
                st.caption(f"ATR ratio: {vol.get('atr_ratio', 0)}x")

            with c4:
                st.subheader("\U0001f3af Key Levels")
                nearest_res = sr.get("nearest_resistance")
                nearest_sup = sr.get("nearest_support")
                cur = sr.get("current_price", 0) or 0
                st.metric(
                    "R1",
                    f"{nearest_res:.5f}" if nearest_res is not None else "—",
                )
                st.caption(
                    f"{sr.get('resistance_distance_pips', 0):.1f} pips away"
                    if sr.get("resistance_distance_pips") is not None
                    else "—"
                )
                st.metric("Current", f"{cur:.5f}")
                st.metric(
                    "S1",
                    f"{nearest_sup:.5f}" if nearest_sup is not None else "—",
                )
                st.caption(
                    f"{sr.get('support_distance_pips', 0):.1f} pips away"
                    if sr.get("support_distance_pips") is not None
                    else "—"
                )

            # ---- Row 4: Trade setup ------------------------------------
            t1, t2 = st.columns(2)

            with t1:
                st.subheader("\U0001f4cb Trade Setup")
                if trade.get("valid"):
                    entry = trade.get("entry")
                    sl = trade.get("stop_loss")
                    tp1 = trade.get("take_profit_1")
                    tp2 = trade.get("take_profit_2")
                    risk_pips = trade.get("risk_pips", 0) or 0
                    reward_pips = trade.get("reward_pips", 0) or 0
                    rr = trade.get("rr_ratio")

                    sl_pips_str = f"({-risk_pips:+.1f} pips)"
                    tp1_pips_str = f"(+{reward_pips:.1f} pips)"
                    rr_str = f"1 : {rr:.2f}" if rr is not None else "n/a"

                    params = pd.DataFrame(
                        [
                            ("Signal", trade.get("signal", "—")),
                            ("Entry", f"{entry}"),
                            ("Stop Loss", f"{sl}  {sl_pips_str}"),
                            ("Target 1", f"{tp1}  {tp1_pips_str}"),
                            ("Target 2", f"{tp2}" if tp2 is not None else "—"),
                            ("R/R Ratio", rr_str),
                        ],
                        columns=["Parameter", "Value"],
                    )
                    st.dataframe(params, use_container_width=True, hide_index=True)
                    if trade.get("rr_adjusted"):
                        st.info("\u26a0\ufe0f TP adjusted to meet minimum R/R")
                else:
                    st.error(f"\u274c Trade rejected: {trade.get('reason', 'unknown')}")

            with t2:
                st.subheader("\U0001f4b0 Position Size")
                if trade.get("valid"):
                    pos = trade.get("position", {}) or {}
                    st.metric("Lot Size", f"{pos.get('lot_size', 0)} lots")
                    st.metric(
                        "Risk Amount",
                        f"${pos.get('risk_amount', 0):.2f}",
                    )
                    st.metric("Risk %", f"{risk_pct}%")
                    st.caption(
                        f"Based on {trade.get('risk_pips', 0)} pip stop loss"
                    )
                else:
                    st.caption("No position sizing — trade was rejected.")

            # ---- Row 5: Scoring breakdown ------------------------------
            st.subheader("\U0001f50d Signal Scoring Breakdown")
            with st.expander("View all reasons", expanded=True):
                for r in confluence.get("reasons", []) or []:
                    st.write(r)

            # ---- Row 6: Raw data ---------------------------------------
            with st.expander("\U0001f4ca Raw candle data (last 20)", expanded=False):
                st.dataframe(df.tail(20), use_container_width=True)

        except Exception as exc:
            st.error(f"Analysis error: {exc!r}")
