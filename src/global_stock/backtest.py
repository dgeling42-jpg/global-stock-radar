"""Monthly-rebalance portfolio backtesting engine with transaction costs and risk metrics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd

from .config import SAFE_HARBOR, StrategyConfig
from .strategies import STRATEGY_REGISTRY


@dataclass
class BacktestMetrics:
    strategy_key: str
    name_zh: str
    name_en: str
    start_date: str
    end_date: str
    years: float
    total_return: float
    cagr: float
    annual_volatility: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown: float
    max_drawdown_days: int
    calmar_ratio: float
    monthly_win_rate: float
    annual_turnover: float
    avg_safe_harbor_weight: float
    ending_value_10k: float


@dataclass
class BacktestResult:
    strategy_key: str
    name_zh: str
    name_en: str
    equity_curve: pd.Series
    drawdown_curve: pd.Series
    daily_returns: pd.Series
    monthly_returns: pd.Series
    weights_history: pd.DataFrame
    metrics: BacktestMetrics


def _month_end_indices(index: pd.DatetimeIndex) -> List[int]:
    """Return integer positions corresponding to the last trading day of each calendar month."""
    periods = index.to_period("M")
    positions: List[int] = []
    for i in range(len(index) - 1):
        if periods[i] != periods[i + 1]:
            positions.append(i)
    if len(index) > 0:
        positions.append(len(index) - 1)
    return positions


def _max_drawdown_duration(equity: pd.Series) -> int:
    running_max = equity.cummax()
    underwater = equity < running_max
    max_streak = 0
    streak = 0
    for is_uw in underwater:
        if is_uw:
            streak += 1
            if streak > max_streak:
                max_streak = streak
        else:
            streak = 0
    return int(max_streak)


def run_backtest(
    prices: pd.DataFrame,
    cfg: StrategyConfig,
    strategy_key: str = "global_dual_momentum",
    initial_capital: float = 10_000.0,
) -> BacktestResult:
    """Run a realistic, zero-look-ahead monthly-rebalance backtest."""
    if strategy_key not in STRATEGY_REGISTRY:
        raise KeyError(f"Unknown strategy: {strategy_key}")

    meta = STRATEGY_REGISTRY[strategy_key]
    weight_fn = meta["fn"]

    prices = prices.sort_index().ffill().dropna()
    daily_ret_df = prices.pct_change().fillna(0.0)
    syms = list(prices.columns)

    warmup = max(max(cfg.momentum_windows.keys()), cfg.vol_lookback_days)
    if len(prices) <= warmup + 20:
        raise ValueError(f"Need at least {warmup + 21} trading days for backtest, got {len(prices)}")

    rebal_set = set(_month_end_indices(prices.index))
    # Also force an initial rebalance on the first active day
    rebal_set.add(warmup)

    cost_rate = cfg.transaction_cost_bps / 10_000.0
    n = len(prices)

    # Track daily portfolio value starting from warmup
    active_dates = prices.index[warmup:]
    equity = np.ones(len(active_dates), dtype="float64") * initial_capital
    port_rets = np.zeros(len(active_dates), dtype="float64")
    weights_records: List[Dict[str, float]] = []
    weight_dates: List[pd.Timestamp] = []

    current_w = np.zeros(len(syms), dtype="float64")
    total_turnover = 0.0

    # Initialize target weights at day `warmup` (strictly using prices[:warmup+1])
    init_w_dict = weight_fn(prices, daily_ret_df, warmup, cfg)
    current_w = np.array([init_w_dict.get(s, 0.0) for s in syms], dtype="float64")
    weights_records.append(dict(zip(syms, current_w)))
    weight_dates.append(prices.index[warmup])

    for i in range(warmup + 1, n):
        pos = i - warmup
        day_asset_rets = daily_ret_df.iloc[i].values

        # Portfolio return from yesterday's close to today's close using yesterday's weights
        gross_ret = float(np.dot(current_w, day_asset_rets))

        # Drift weights after today's market move
        drifted = current_w * (1.0 + day_asset_rets)
        denom = float(drifted.sum())
        if denom > 0:
            drifted = drifted / denom

        # If today is a month-end rebalance date, compute new weights using prices up to today's close
        tx_cost = 0.0
        if i in rebal_set:
            new_w_dict = weight_fn(prices, daily_ret_df, i, cfg)
            new_w = np.array([new_w_dict.get(s, 0.0) for s in syms], dtype="float64")
            one_way_turnover = 0.5 * float(np.abs(new_w - drifted).sum())
            tx_cost = one_way_turnover * cost_rate
            total_turnover += one_way_turnover
            current_w = new_w
            weights_records.append(dict(zip(syms, current_w)))
            weight_dates.append(prices.index[i])
        else:
            current_w = drifted

        net_ret = (1.0 + gross_ret) * (1.0 - tx_cost) - 1.0
        port_rets[pos] = net_ret
        equity[pos] = equity[pos - 1] * (1.0 + net_ret)

    equity_series = pd.Series(equity, index=active_dates, name=strategy_key)
    daily_returns = pd.Series(port_rets, index=active_dates, name=strategy_key)
    running_max = equity_series.cummax()
    drawdown_curve = (equity_series / running_max) - 1.0

    # Monthly compounded returns
    monthly_eq = equity_series.resample("ME").last()
    monthly_returns = monthly_eq.pct_change().dropna()

    weights_history = pd.DataFrame(weights_records, index=pd.DatetimeIndex(weight_dates))

    # Risk-free return series (SHY if available, else constant fallback)
    if SAFE_HARBOR in daily_ret_df.columns:
        rf_daily = daily_ret_df[SAFE_HARBOR].reindex(active_dates).fillna(0.0)
    else:
        rf_daily = pd.Series(cfg.risk_free_rate_fallback / 252.0, index=active_dates)

    excess_daily = daily_returns - rf_daily
    total_days = max((active_dates[-1] - active_dates[0]).days, 1)
    years = total_days / 365.25

    total_return = float(equity_series.iloc[-1] / equity_series.iloc[0] - 1.0)
    cagr = float((equity_series.iloc[-1] / equity_series.iloc[0]) ** (1.0 / years) - 1.0) if years > 0 else 0.0
    ann_vol = float(daily_returns.std(ddof=1) * np.sqrt(252.0))
    sharpe = float((excess_daily.mean() / daily_returns.std(ddof=1)) * np.sqrt(252.0)) if ann_vol > 1e-9 else 0.0

    downside = excess_daily[excess_daily < 0.0]
    downside_vol = float(np.sqrt((downside**2).mean()) * np.sqrt(252.0)) if len(downside) > 0 else 0.0
    sortino = float((excess_daily.mean() * 252.0) / downside_vol) if downside_vol > 1e-9 else 0.0

    max_dd = float(drawdown_curve.min())
    max_dd_days = _max_drawdown_duration(equity_series)
    calmar = float(cagr / abs(max_dd)) if abs(max_dd) > 1e-9 else 0.0
    monthly_win_rate = float((monthly_returns > 0).mean()) if len(monthly_returns) > 0 else 0.0
    annual_turnover = float(total_turnover / years) if years > 0 else 0.0
    avg_safe_w = float(weights_history[SAFE_HARBOR].mean()) if SAFE_HARBOR in weights_history.columns else 0.0

    metrics = BacktestMetrics(
        strategy_key=strategy_key,
        name_zh=meta["name_zh"],
        name_en=meta["name_en"],
        start_date=active_dates[0].strftime("%Y-%m-%d"),
        end_date=active_dates[-1].strftime("%Y-%m-%d"),
        years=round(years, 2),
        total_return=total_return,
        cagr=cagr,
        annual_volatility=ann_vol,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        max_drawdown=max_dd,
        max_drawdown_days=max_dd_days,
        calmar_ratio=calmar,
        monthly_win_rate=monthly_win_rate,
        annual_turnover=annual_turnover,
        avg_safe_harbor_weight=avg_safe_w,
        ending_value_10k=float(10_000.0 * (1.0 + total_return)),
    )

    return BacktestResult(
        strategy_key=strategy_key,
        name_zh=meta["name_zh"],
        name_en=meta["name_en"],
        equity_curve=equity_series,
        drawdown_curve=drawdown_curve,
        daily_returns=daily_returns,
        monthly_returns=monthly_returns,
        weights_history=weights_history,
        metrics=metrics,
    )
