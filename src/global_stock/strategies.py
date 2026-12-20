"""Quantitative multi-asset strategies: Global Dual Momentum, Risk Parity, and 60/40 Benchmark."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd

from .config import RISK_ASSETS, SAFE_HARBOR, StrategyConfig


@dataclass
class AssetSnapshot:
    symbol: str
    price: float
    ret_1m: float
    ret_3m: float
    ret_6m: float
    ret_12m: float
    composite_momentum: float
    annual_vol_60d: float
    above_ma200: bool
    passes_trend_filter: bool
    target_weight: float


@dataclass
class RebalanceSignal:
    as_of_date: pd.Timestamp
    strategy_name: str
    regime: str  # "RISK_ON", "BALANCED", or "DEFENSIVE"
    regime_zh: str
    weights: Dict[str, float]
    snapshots: List[AssetSnapshot]
    safe_harbor_weight: float
    summary_zh: str
    summary_en: str


def compute_composite_momentum(
    prices: pd.DataFrame,
    idx: int,
    windows: Dict[int, float],
) -> pd.Series:
    """Weighted trailing return across multiple lookback horizons (strictly up to idx)."""
    score = pd.Series(0.0, index=prices.columns, dtype="float64")
    total_w = 0.0
    for win, w in windows.items():
        if idx >= win:
            ret = (prices.iloc[idx] / prices.iloc[idx - win]) - 1.0
            score = score + w * ret
            total_w += w
    if total_w > 0:
        score = score / total_w
    return score


def compute_annualized_vol(
    daily_returns: pd.DataFrame,
    idx: int,
    lookback: int = 60,
) -> pd.Series:
    """Trailing annualized volatility strictly up to idx."""
    start = max(1, idx - lookback + 1)
    window = daily_returns.iloc[start : idx + 1]
    vol = window.std(ddof=1) * np.sqrt(252.0)
    return vol.replace(0.0, np.nan).fillna(0.15).clip(lower=0.02)


def _cap_and_redistribute(weights: Dict[str, float], max_weight: float, safe_harbor: str) -> Dict[str, float]:
    """Enforce per-asset cap on risk assets; overflow goes cleanly into remaining assets or safe harbor."""
    result = dict(weights)
    for _ in range(10):
        excess = 0.0
        uncapped = []
        for sym, w in result.items():
            if sym == safe_harbor:
                continue
            if w > max_weight + 1e-12:
                excess += w - max_weight
                result[sym] = max_weight
            elif w > 0.0:
                uncapped.append(sym)
        if excess <= 1e-12:
            break
        if uncapped:
            total_uncapped = sum(result[s] for s in uncapped)
            for s in uncapped:
                result[s] += excess * (result[s] / total_uncapped)
        else:
            result[safe_harbor] = result.get(safe_harbor, 0.0) + excess
            break

    total = sum(result.values())
    if total > 0:
        result = {k: v / total for k, v in result.items()}
    return result


def compute_dual_momentum_weights(
    prices: pd.DataFrame,
    daily_returns: pd.DataFrame,
    idx: int,
    cfg: StrategyConfig,
    risk_assets: List[str] | None = None,
    safe_harbor: str = SAFE_HARBOR,
) -> Dict[str, float]:
    """Global Dual Momentum + Inverse Volatility Risk Budgeting (no look-ahead)."""
    risk_list = [s for s in (risk_assets or RISK_ASSETS) if s in prices.columns]
    all_syms = list(prices.columns)
    weights = {s: 0.0 for s in all_syms}

    if idx < max(cfg.momentum_windows.keys()):
        weights[safe_harbor] = 1.0
        return weights

    mom = compute_composite_momentum(prices, idx, cfg.momentum_windows)
    vol = compute_annualized_vol(daily_returns, idx, cfg.vol_lookback_days)
    safe_mom = float(mom.get(safe_harbor, 0.0))

    # Relative momentum: pick top-K risk assets
    ranked = mom[risk_list].sort_values(ascending=False)
    top_candidates = list(ranked.index[: cfg.top_k])

    # Absolute momentum + 200-day trend filter
    ma_window = min(cfg.ma_filter_days, idx + 1)
    ma200 = prices.iloc[idx - ma_window + 1 : idx + 1].mean()

    passing: List[str] = []
    for sym in top_candidates:
        passes_abs = float(mom[sym]) > safe_mom
        passes_ma = float(prices.iloc[idx][sym]) >= float(ma200[sym])
        if passes_abs and passes_ma:
            passing.append(sym)

    # Each passing slot keeps its 1/K budget; failed slots go to safe harbor
    risk_budget = len(passing) / float(cfg.top_k)
    safe_budget = 1.0 - risk_budget

    if passing:
        inv_vol = {s: 1.0 / float(vol[s]) for s in passing}
        inv_sum = sum(inv_vol.values())
        for s in passing:
            weights[s] = risk_budget * (inv_vol[s] / inv_sum)

    weights[safe_harbor] = weights.get(safe_harbor, 0.0) + safe_budget
    return _cap_and_redistribute(weights, cfg.max_weight_per_asset, safe_harbor)


def compute_risk_parity_weights(
    prices: pd.DataFrame,
    daily_returns: pd.DataFrame,
    idx: int,
    cfg: StrategyConfig,
    risk_assets: List[str] | None = None,
    safe_harbor: str = SAFE_HARBOR,
) -> Dict[str, float]:
    """Inverse-volatility Risk Parity with annualized volatility targeting overlay."""
    risk_list = [s for s in (risk_assets or RISK_ASSETS) if s in prices.columns]
    all_syms = list(prices.columns)
    weights = {s: 0.0 for s in all_syms}

    if idx < cfg.vol_lookback_days:
        weights[safe_harbor] = 1.0
        return weights

    vol = compute_annualized_vol(daily_returns, idx, cfg.vol_lookback_days)
    inv_vol = {s: 1.0 / float(vol[s]) for s in risk_list}
    inv_sum = sum(inv_vol.values())
    raw_risk_w = pd.Series({s: inv_vol[s] / inv_sum for s in risk_list})

    # Estimate realized portfolio vol of the unlevered risk-parity basket
    start = max(1, idx - cfg.vol_lookback_days + 1)
    cov = daily_returns[risk_list].iloc[start : idx + 1].cov() * 252.0
    port_var = float(raw_risk_w.values @ cov.values @ raw_risk_w.values)
    port_vol = np.sqrt(max(port_var, 1e-8))

    # Scale down into safe harbor if realized vol exceeds target (no leverage > 1.0)
    risk_scale = min(1.0, cfg.target_annual_vol / port_vol)
    for s in risk_list:
        weights[s] = float(raw_risk_w[s]) * risk_scale
    weights[safe_harbor] = 1.0 - risk_scale
    return weights


def compute_60_40_weights(
    prices: pd.DataFrame,
    daily_returns: pd.DataFrame,
    idx: int,
    cfg: StrategyConfig,
) -> Dict[str, float]:
    """Classic 60% US Equity (SPY) / 40% US Long Treasury (TLT) benchmark."""
    weights = {s: 0.0 for s in prices.columns}
    if "SPY" in weights and "TLT" in weights:
        weights["SPY"] = 0.60
        weights["TLT"] = 0.40
    else:
        eq = 1.0 / len(weights)
        weights = {s: eq for s in weights}
    return weights


STRATEGY_REGISTRY = {
    "global_dual_momentum": {
        "name_zh": "全球双动量稳健轮动",
        "name_en": "Global Dual Momentum",
        "fn": compute_dual_momentum_weights,
    },
    "risk_parity": {
        "name_zh": "全天候波动率平价",
        "name_en": "All-Weather Risk Parity",
        "fn": compute_risk_parity_weights,
    },
    "benchmark_60_40": {
        "name_zh": "经典 60/40 股债基准",
        "name_en": "Classic 60/40 Benchmark",
        "fn": compute_60_40_weights,
    },
}


def generate_current_signal(
    prices: pd.DataFrame,
    cfg: StrategyConfig,
    strategy_key: str = "global_dual_momentum",
) -> RebalanceSignal:
    """Compute the latest actionable portfolio allocation and regime summary."""
    daily_returns = prices.pct_change().dropna()
    idx = len(prices) - 1
    as_of = prices.index[idx]

    strategy_meta = STRATEGY_REGISTRY[strategy_key]
    weights = strategy_meta["fn"](prices, daily_returns, idx, cfg)

    mom = compute_composite_momentum(prices, idx, cfg.momentum_windows)
    vol = compute_annualized_vol(daily_returns, idx, cfg.vol_lookback_days)
    safe_mom = float(mom.get(SAFE_HARBOR, 0.0))
    ma_win = min(cfg.ma_filter_days, len(prices))
    ma200 = prices.iloc[-ma_win:].mean()

    snapshots: List[AssetSnapshot] = []
    for sym in prices.columns:
        px = float(prices.iloc[idx][sym])

        def _ret(days: int) -> float:
            if idx >= days:
                return float(px / float(prices.iloc[idx - days][sym]) - 1.0)
            return 0.0

        above_ma = px >= float(ma200[sym])
        passes = (float(mom[sym]) > safe_mom and above_ma) if sym != SAFE_HARBOR else True
        snapshots.append(
            AssetSnapshot(
                symbol=sym,
                price=px,
                ret_1m=_ret(21),
                ret_3m=_ret(63),
                ret_6m=_ret(126),
                ret_12m=_ret(252),
                composite_momentum=float(mom[sym]),
                annual_vol_60d=float(vol[sym]),
                above_ma200=above_ma,
                passes_trend_filter=passes,
                target_weight=float(weights.get(sym, 0.0)),
            )
        )

    snapshots.sort(key=lambda x: (-x.target_weight, -x.composite_momentum))
    safe_w = float(weights.get(SAFE_HARBOR, 0.0))

    if safe_w >= 0.60:
        regime, regime_zh = "DEFENSIVE", "防守避险模式"
        summary_zh = (
            f"当前全球风险资产趋势偏弱，系统自动将 {safe_w*100:.1f}% 资金切入短债/类现金 ({SAFE_HARBOR}) 避险，"
            "优先保护本金、降低家庭资产回撤。"
        )
        summary_en = (
            f"Global risk-asset trends are weak; {safe_w*100:.1f}% is parked in short-term Treasury cash ({SAFE_HARBOR}) "
            "to protect principal."
        )
    elif safe_w >= 0.25:
        regime, regime_zh = "BALANCED", "攻守均衡模式"
        summary_zh = (
            f"市场呈分化格局，系统保留 {safe_w*100:.1f}% 现金/短债缓冲，其余配置于趋势最强、波动率受控的全球资产。"
        )
        summary_en = (
            f"Markets are mixed; keeping {safe_w*100:.1f}% in defensive cash ({SAFE_HARBOR}) while allocating the rest "
            "to the strongest trend leaders."
        )
    else:
        regime, regime_zh = "RISK_ON", "顺势进攻模式"
        top_syms = ", ".join(s.symbol for s in snapshots if s.target_weight > 0.01 and s.symbol != SAFE_HARBOR)
        summary_zh = (
            f"全球核心资产处于明确上升趋势，系统满仓分散配置于 {top_syms}（按波动率倒数控仓），每月仅需核对一次。"
        )
        summary_en = (
            f"Risk assets are in clear uptrends; fully allocated via volatility-weighted sizing into {top_syms}."
        )

    return RebalanceSignal(
        as_of_date=as_of,
        strategy_name=strategy_meta["name_en"],
        regime=regime,
        regime_zh=regime_zh,
        weights=weights,
        snapshots=snapshots,
        safe_harbor_weight=safe_w,
        summary_zh=summary_zh,
        summary_en=summary_en,
    )
