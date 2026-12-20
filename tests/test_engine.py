"""Unit and integration tests for GlobalStock Radar."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

# Allow running tests without requiring editable install
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from global_stock.backtest import run_backtest
from global_stock.briefing import build_markdown_briefing
from global_stock.cli import main as cli_main
from global_stock.config import DEFAULT_UNIVERSE, SAFE_HARBOR, StrategyConfig
from global_stock.data import generate_calibrated_demo_prices, load_market_data
from global_stock.report_html import render_html_dashboard
from global_stock.strategies import (
    STRATEGY_REGISTRY,
    compute_dual_momentum_weights,
    generate_current_signal,
)


class TestGlobalStockEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.symbols = list(DEFAULT_UNIVERSE.keys())
        cls.prices = generate_calibrated_demo_prices(cls.symbols)
        cls.cfg = StrategyConfig()

    def test_demo_prices_shape_and_integrity(self) -> None:
        self.assertEqual(list(self.prices.columns), self.symbols)
        self.assertGreater(len(self.prices), 2000)
        self.assertFalse(self.prices.isna().any().any())
        self.assertTrue((self.prices > 0).all().all())

    def test_dual_momentum_weights_sum_to_one_and_respect_cap(self) -> None:
        daily_rets = self.prices.pct_change().fillna(0.0)
        for idx in (300, 600, 1100, 1750, len(self.prices) - 1):
            w = compute_dual_momentum_weights(self.prices, daily_rets, idx, self.cfg)
            self.assertAlmostEqual(sum(w.values()), 1.0, places=6)
            for sym, val in w.items():
                self.assertGreaterEqual(val, -1e-9)
                if sym != SAFE_HARBOR:
                    self.assertLessEqual(val, self.cfg.max_weight_per_asset + 1e-6)

    def test_no_lookahead_bias(self) -> None:
        """Perturbing future prices after index T must NOT alter weights computed at T."""
        daily_rets = self.prices.pct_change().fillna(0.0)
        t = 1200
        w_before = compute_dual_momentum_weights(self.prices, daily_rets, t, self.cfg)

        perturbed = self.prices.copy()
        perturbed.iloc[t + 1 :] = perturbed.iloc[t + 1 :] * 5.0
        perturbed_rets = perturbed.pct_change().fillna(0.0)
        w_after = compute_dual_momentum_weights(perturbed, perturbed_rets, t, self.cfg)

        for sym in self.symbols:
            self.assertAlmostEqual(w_before[sym], w_after[sym], places=10)

    def test_defensive_rotation_in_bear_market(self) -> None:
        """When all risk assets crash below MA200 & cash, 100% rotates into safe harbor."""
        dates = pd.bdate_range("2020-01-01", periods=320)
        data = {}
        for sym in self.symbols:
            if sym == SAFE_HARBOR:
                data[sym] = np.linspace(100.0, 104.0, len(dates))
            else:
                data[sym] = np.linspace(100.0, 50.0, len(dates))
        bear_prices = pd.DataFrame(data, index=dates)
        bear_rets = bear_prices.pct_change().fillna(0.0)

        w = compute_dual_momentum_weights(bear_prices, bear_rets, len(dates) - 1, self.cfg)
        self.assertAlmostEqual(w[SAFE_HARBOR], 1.0, places=6)
        for sym in self.symbols:
            if sym != SAFE_HARBOR:
                self.assertAlmostEqual(w[sym], 0.0, places=6)

    def test_backtests_and_metrics_validity(self) -> None:
        results = {
            k: run_backtest(self.prices, self.cfg, strategy_key=k)
            for k in STRATEGY_REGISTRY
        }
        for key, res in results.items():
            m = res.metrics
            self.assertGreater(m.years, 8.0)
            self.assertLessEqual(m.max_drawdown, 0.0)
            self.assertGreaterEqual(m.monthly_win_rate, 0.0)
            self.assertLessEqual(m.monthly_win_rate, 1.0)
            self.assertGreater(res.equity_curve.iloc[-1], 0.0)
            self.assertEqual(len(res.equity_curve), len(res.drawdown_curve))

        # Dual momentum should meaningfully reduce drawdown vs naked 60/40 in 2022-style stress
        dm_dd = abs(results["global_dual_momentum"].metrics.max_drawdown)
        b6040_dd = abs(results["benchmark_60_40"].metrics.max_drawdown)
        self.assertLess(dm_dd, b6040_dd)

    def test_dashboard_and_briefing_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dataset = load_market_data(self.symbols, cache_dir=tmp_path / "cache", force_demo=True)
            signal = generate_current_signal(dataset.prices, self.cfg)
            results = {k: run_backtest(dataset.prices, self.cfg, strategy_key=k) for k in STRATEGY_REGISTRY}

            html_doc = render_html_dashboard(dataset, signal, results, default_capital=20_000.0)
            self.assertIn("GlobalStock Radar", html_doc)
            self.assertIn("<svg", html_doc)
            self.assertIn("ALLOCATIONS", html_doc)

            brief = build_markdown_briefing(dataset, signal, results, capital=20_000.0)
            self.assertIn("GlobalStock Radar", brief)
            self.assertIn("目标仓位", brief)

    def test_cli_end_to_end_demo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            rc = cli_main(["demo", "--capital", "15000", "--output-dir", str(out_dir)])
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "dashboard.html").exists())
            self.assertTrue((out_dir / "briefing.md").exists())
            summary = json.loads((out_dir / "latest_signal.json").read_text(encoding="utf-8"))
            self.assertTrue(summary["is_simulated"])
            self.assertAlmostEqual(sum(summary["weights"].values()), 1.0, places=3)


if __name__ == "__main__":
    unittest.main()
