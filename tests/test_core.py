# =============================================================================
# tests/test_core.py
# Standard-library unittest suite (no pytest dependency).
#
# Run:
#   C:\PTM\venv\Scripts\python.exe -m unittest discover -s tests -v
# =============================================================================

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from core import data as data_mod
from core.backtest import BacktestConfig, simulate
from core.indicators import add_indicators
from core.risk import calculate_units, daily_loss_limit_hit
from core.strategy import StrategyConfig, evaluate_arrays, make_arrays


def _sample_frame(rows: int = 60) -> pd.DataFrame:
    idx = pd.date_range("2026-01-05 00:00", periods=rows, freq="h")
    base = 1.25 + np.cumsum(np.random.default_rng(7).normal(0, 0.0004, rows))
    frame = pd.DataFrame(
        {
            "open": base,
            "high": base + 0.0006,
            "low": base - 0.0006,
            "close": base + 0.0001,
            "volume": 0.0,
        },
        index=idx,
    )
    return frame


class DataRepositoryTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.remove(self.path)

    def tearDown(self):
        if os.path.exists(self.path):
            os.remove(self.path)

    def test_save_load_and_deduplicate(self):
        frame = _sample_frame(10)
        inserted = data_mod.save_candles(frame, "TEST", "H1", db_path=self.path)
        self.assertEqual(inserted, 10)

        # Saving the same bars again must insert nothing.
        again = data_mod.save_candles(frame, "TEST", "H1", db_path=self.path)
        self.assertEqual(again, 0)

        loaded = data_mod.load_candles("TEST", "H1", db_path=self.path)
        self.assertEqual(len(loaded), 10)
        self.assertTrue(loaded.index.is_monotonic_increasing)

        report = data_mod.data_quality_report(db_path=self.path)
        self.assertEqual(int(report.loc[0, "duplicates"]), 0)

    def test_microsecond_strings_collapse_to_one_bar(self):
        init = pd.DataFrame(
            {
                "open": [1.0],
                "high": [1.1],
                "low": [0.9],
                "close": [1.05],
                "volume": [0.0],
            },
            index=pd.to_datetime(["2026-01-05 10:00:00"]),
        )
        data_mod.save_candles(init, "TEST", "H1", db_path=self.path)

        # Same instant expressed with microseconds.
        weird = pd.DataFrame(
            {
                "open": [1.0],
                "high": [1.1],
                "low": [0.9],
                "close": [1.05],
                "volume": [0.0],
            },
            index=pd.to_datetime(["2026-01-05 10:00:00.000000"]),
        )
        data_mod.save_candles(weird, "TEST", "H1", db_path=self.path)
        self.assertEqual(len(data_mod.load_candles("TEST", "H1", db_path=self.path)), 1)


class RiskTests(unittest.TestCase):
    def test_sizing_hits_requested_risk(self):
        sizing = calculate_units(
            equity=10_000, risk_pct=0.5, entry=1.3000, stop_loss=1.2950
        )
        self.assertTrue(sizing.valid)
        # 0.5% of 10k = $50; 50 pips * units = 50 -> 10,000 units
        self.assertEqual(sizing.units, 10_000)
        self.assertAlmostEqual(sizing.risk_usd, 50.0, places=2)

    def test_sizing_converts_account_currency(self):
        # AUD account, GBP_USD trade, AUDUSD = 0.65, 0.5% of 100k AUD = 500 AUD.
        sizing = calculate_units(
            equity=100_000, risk_pct=0.5, entry=1.3000, stop_loss=1.2950,
            account_to_quote=0.65,
        )
        self.assertTrue(sizing.valid)
        # 500 AUD * 0.65 = 325 USD risk; 50 pips -> 65,000 units.
        self.assertEqual(sizing.units, 65_000)
        self.assertAlmostEqual(sizing.risk_usd, 325.0, places=2)

    def test_invalid_inputs(self):
        self.assertFalse(calculate_units(0, 0.5, 1.3, 1.29).valid)
        self.assertFalse(calculate_units(10_000, 0.5, 1.3, 1.3).valid)
        self.assertFalse(calculate_units(10_000, 0.5, 1.3, 1.29, account_to_quote=0).valid)

    def test_daily_loss_limit(self):
        hit, pct = daily_loss_limit_hit(10_000, 9_780, 2.0)
        self.assertTrue(hit)
        self.assertAlmostEqual(pct, 2.2, places=2)
        hit, _ = daily_loss_limit_hit(10_000, 9_900, 2.0)
        self.assertFalse(hit)


class CausalIndicatorTests(unittest.TestCase):
    def test_prefix_consistency(self):
        """Indicators at time t must not change when later bars are appended."""
        full = _sample_frame(400)
        full = add_indicators(full)
        prefix = add_indicators(_sample_frame(400).iloc[:300])

        columns = [
            "ema20", "ema50", "ema200", "rsi", "macd_hist", "atr", "adx",
            "atr_pct", "atr_percentile", "swing_bias", "sr_support",
            "sr_resistance", "body_pct",
        ]
        for col in columns:
            a = float(full[col].iloc[299])
            b = float(prefix[col].iloc[299])
            if np.isnan(a) and np.isnan(b):
                continue
            self.assertAlmostEqual(a, b, places=10, msg=f"{col} leaked future data")

    def test_strategy_signal_prefix_consistency(self):
        cfg = StrategyConfig()
        full = add_indicators(_sample_frame(400))
        prefix = add_indicators(_sample_frame(400).iloc[:300])

        arrays_full = make_arrays(full)
        arrays_prefix = make_arrays(prefix)

        sig_a, score_a, _ = evaluate_arrays(
            arrays_full, 299, full.index[299], "BULL", cfg, 0.0001
        )
        sig_b, score_b, _ = evaluate_arrays(
            arrays_prefix, 299, prefix.index[299], "BULL", cfg, 0.0001
        )
        self.assertEqual(sig_a, sig_b)
        self.assertAlmostEqual(score_a, score_b, places=6)


class BacktestTests(unittest.TestCase):
    def test_deterministic(self):
        frame = add_indicators(_sample_frame(500))
        d1 = add_indicators(_sample_frame(60).set_axis(
            pd.date_range("2026-01-01", periods=60, freq="D")
        ))
        cfg = StrategyConfig()
        bt = BacktestConfig()
        a = simulate(frame, d1, cfg, bt, start_index=220, end_index=len(frame) - 2)
        b = simulate(frame, d1, cfg, bt, start_index=220, end_index=len(frame) - 2)
        self.assertEqual(a["metrics"], b["metrics"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
