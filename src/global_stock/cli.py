"""Command-line interface for GlobalStock Radar."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .backtest import run_backtest
from .briefing import build_markdown_briefing, send_webhook_notification, write_briefing_file
from .config import DEFAULT_UNIVERSE, StrategyConfig
from .data import load_market_data
from .report_html import write_html_dashboard
from .strategies import STRATEGY_REGISTRY, generate_current_signal


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="global-stock",
        description="GlobalStock Radar — Global ETF Dual-Momentum Backtester & Monthly Signal Generator",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd_name, help_text in (
        ("run", "Fetch market data (or fallback to demo), run all strategies, export HTML dashboard & Markdown briefing."),
        ("demo", "Run immediately on built-in 11-year calibrated offline simulation data."),
        ("signal", "Print only the current month rebalance signal as JSON or table."),
    ):
        p = sub.add_parser(cmd_name, help=help_text)
        p.add_argument("--capital", type=float, default=10_000.0, help="Portfolio size for allocation sizing (default: 10000)")
        p.add_argument("--currency", type=str, default="USD", help="Currency label: USD or CNY (default: USD)")
        p.add_argument("--years", type=int, default=10, help="Years of history to fetch when online (default: 10)")
        p.add_argument("--output-dir", type=Path, default=Path("output"), help="Directory for HTML/Markdown/JSON outputs")
        p.add_argument("--cache-dir", type=Path, default=Path("data_cache"), help="Local CSV price cache directory")
        p.add_argument("--top-k", type=int, default=3, help="Number of top momentum risk assets to hold (default: 3)")
        p.add_argument("--cost-bps", type=float, default=10.0, help="One-way transaction cost in bps (default: 10)")
        p.add_argument("--no-demo-fallback", action="store_true", help="Fail if live market data cannot be fetched")
        p.add_argument("--webhook", type=str, default="", help="Optional webhook URL to push the Markdown briefing")
        p.add_argument("--dashboard-url", type=str, default="", help="Public URL to link inside webhook cards")
        if cmd_name == "signal":
            p.add_argument("--json", action="store_true", dest="as_json", help="Output signal as JSON")
            p.add_argument("--demo", action="store_true", help="Use offline calibrated simulation data")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    cfg = StrategyConfig(
        top_k=args.top_k,
        transaction_cost_bps=args.cost_bps,
        data_cache_dir=args.cache_dir,
    )
    symbols = list(DEFAULT_UNIVERSE.keys())
    force_demo = args.command == "demo" or getattr(args, "demo", False)

    dataset = load_market_data(
        symbols=symbols,
        cache_dir=cfg.data_cache_dir,
        cache_ttl_hours=cfg.cache_ttl_hours,
        years=args.years,
        force_demo=force_demo,
        allow_demo_fallback=not args.no_demo_fallback,
    )

    signal = generate_current_signal(dataset.prices, cfg, strategy_key="global_dual_momentum")
    results = {
        key: run_backtest(dataset.prices, cfg, strategy_key=key, initial_capital=10_000.0)
        for key in STRATEGY_REGISTRY
    }

    if args.command == "signal":
        payload = {
            "as_of_date": signal.as_of_date.strftime("%Y-%m-%d"),
            "data_source": dataset.source,
            "is_simulated": dataset.is_simulated,
            "regime": signal.regime,
            "regime_zh": signal.regime_zh,
            "summary_zh": signal.summary_zh,
            "weights": {k: round(v, 4) for k, v in signal.weights.items() if v > 0.0001},
        }
        if args.as_json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(build_markdown_briefing(dataset, signal, results, capital=args.capital, currency=args.currency))
        return 0

    out_dir: Path = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    html_path = write_html_dashboard(
        out_dir / "dashboard.html",
        dataset=dataset,
        signal=signal,
        results=results,
        default_capital=args.capital,
        currency=args.currency,
    )
    briefing_md = build_markdown_briefing(
        dataset=dataset,
        signal=signal,
        results=results,
        capital=args.capital,
        currency=args.currency,
    )
    md_path = write_briefing_file(out_dir / "briefing.md", briefing_md)

    summary_json = {
        "as_of_date": signal.as_of_date.strftime("%Y-%m-%d"),
        "source": dataset.source,
        "is_simulated": dataset.is_simulated,
        "regime": signal.regime,
        "regime_zh": signal.regime_zh,
        "weights": {k: round(v, 4) for k, v in signal.weights.items() if v > 0.0001},
        "metrics": {
            k: {
                "cagr": round(r.metrics.cagr, 4),
                "max_drawdown": round(r.metrics.max_drawdown, 4),
                "sharpe": round(r.metrics.sharpe_ratio, 2),
                "calmar": round(r.metrics.calmar_ratio, 2),
                "monthly_win_rate": round(r.metrics.monthly_win_rate, 4),
            }
            for k, r in results.items()
        },
    }
    json_path = out_dir / "latest_signal.json"
    json_path.write_text(json.dumps(summary_json, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.webhook:
        send_webhook_notification(
            args.webhook,
            title=f"GlobalStock Radar ({signal.as_of_date.strftime('%Y-%m-%d')}) - {signal.regime_zh}",
            markdown_body=briefing_md,
            dashboard_url=args.dashboard_url,
            regime=signal.regime,
        )

    m = results["global_dual_momentum"].metrics
    print(f"[GlobalStock Radar] Source={dataset.source} | AsOf={signal.as_of_date.strftime('%Y-%m-%d')} | Regime={signal.regime_zh}")
    print(f"  Dual Momentum: CAGR={m.cagr*100:.2f}% | MaxDD={m.max_drawdown*100:.2f}% | Sharpe={m.sharpe_ratio:.2f}")
    print(f"  Target Weights: {summary_json['weights']}")
    print(f"  Saved HTML dashboard : {html_path.resolve()}")
    print(f"  Saved Markdown brief : {md_path.resolve()}")
    print(f"  Saved JSON summary   : {json_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
