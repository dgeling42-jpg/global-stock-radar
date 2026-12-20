# GlobalStock Radar

**Self-hosted Global Multi-Asset ETF Dual-Momentum, Risk-Parity Backtester & Monthly Family Signal Radar.**

Designed to run in **5 minutes a month** with zero black boxes, zero look-ahead bias, and automated GitHub Actions delivery.

## Features

- **Global Multi-Asset Universe**: `SPY` (US S&P 500), `QQQ` (Nasdaq 100), `VEA` (Developed Intl), `EEM` (Emerging Markets), `GLD` (Gold), `TLT` (US 20Y+ Treasury), and `SHY` (Short-Term Treasury Cash Safe Harbor).
- **Three Built-In Strategies**:
  1. `global_dual_momentum`: Composite 3/6/12-month relative momentum + absolute trend filter (`> SHY` & `>= MA200`) + inverse-volatility sizing with per-asset weight caps.
  2. `risk_parity`: Inverse-volatility risk parity with a 10% annualized target volatility overlay.
  3. `benchmark_60_40`: Classic 60% SPY / 40% TLT monthly-rebalanced benchmark.
- **Zero-Dependency Market Data Loader**: Pulls adjusted close history directly via Yahoo Finance / Stooq with local CSV caching and an automatic offline calibrated simulation mode (`demo`).
- **Interactive HTML Dashboard**: Pure self-contained HTML with inline SVG equity/drawdown charts, monthly return heatmap, asset radar table, and an interactive portfolio capital calculator.
- **Automated Briefing Delivery**: Generates plain-language Markdown briefings ready for Email, Substack, Feishu, Slack, or Telegram webhooks via GitHub Actions.

## Quick Start

```bash
# Install in editable mode
pip install -e .

# Run immediately on offline calibrated demo data (zero network needed)
python -m global_stock demo --capital 20000 --currency USD

# Run on live market data (Yahoo Finance / Stooq with local cache)
python -m global_stock run --capital 20000 --currency USD

# Print latest monthly rebalance signal as JSON
python -m global_stock signal --demo --json
```

Outputs are generated in `output/`:
- `output/dashboard.html` — Interactive visual dashboard
- `output/briefing.md` — Plain-language family & subscriber briefing
- `output/latest_signal.json` — Machine-readable signal & metrics

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Disclaimer

For quantitative research and educational purposes only. Nothing in this repository constitutes personalized financial advice. Historical backtests and simulated demonstrations do not guarantee future performance.
