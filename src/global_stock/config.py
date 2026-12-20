"""Configuration, asset universe definitions, and strategy defaults."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List


@dataclass(frozen=True)
class AssetInfo:
    symbol: str
    name_zh: str
    name_en: str
    asset_class: str
    region: str
    is_safe_harbor: bool = False


DEFAULT_UNIVERSE: Dict[str, AssetInfo] = {
    "SPY": AssetInfo("SPY", "美国标普500", "US S&P 500", "Equity", "US"),
    "QQQ": AssetInfo("QQQ", "美国纳斯达克100", "US Nasdaq 100", "Equity", "US"),
    "VEA": AssetInfo("VEA", "欧日等发达市场", "Developed Markets ex-US", "Equity", "Intl"),
    "EEM": AssetInfo("EEM", "新兴市场(含中港)", "Emerging Markets", "Equity", "EM"),
    "GLD": AssetInfo("GLD", "实物黄金", "Gold", "Commodity", "Global"),
    "TLT": AssetInfo("TLT", "美国20年+长债", "US 20Y+ Treasury", "Bond", "US"),
    "SHY": AssetInfo("SHY", "美国1-3年短债/类现金", "US 1-3Y Treasury (Cash)", "Cash", "US", is_safe_harbor=True),
}

RISK_ASSETS: List[str] = ["SPY", "QQQ", "VEA", "EEM", "GLD", "TLT"]
SAFE_HARBOR: str = "SHY"


@dataclass
class StrategyConfig:
    """Parameters controlling signal generation and backtest realism."""

    top_k: int = 3
    max_weight_per_asset: float = 0.45
    vol_lookback_days: int = 60
    ma_filter_days: int = 200
    momentum_windows: Dict[int, float] = field(
        default_factory=lambda: {63: 0.30, 126: 0.40, 252: 0.30}
    )
    transaction_cost_bps: float = 10.0  # 0.10% per unit of one-way turnover
    target_annual_vol: float = 0.10  # Used by Risk Parity strategy
    risk_free_rate_fallback: float = 0.03
    data_cache_dir: Path = field(default_factory=lambda: Path("data_cache"))
    cache_ttl_hours: float = 12.0
