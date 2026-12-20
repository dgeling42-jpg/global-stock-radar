"""Market data loading with Yahoo Finance / Stooq fetchers, CSV caching, and offline demo data."""

from __future__ import annotations

import io
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


@dataclass
class MarketDataset:
    """Container for aligned daily adjusted close prices and provenance metadata."""

    prices: pd.DataFrame
    source: str  # "live_yahoo", "live_stooq", "cache", or "demo_simulated"
    is_simulated: bool
    warnings: List[str]


def _fetch_yahoo_symbol(symbol: str, years: int = 10, timeout: int = 10) -> pd.Series:
    """Fetch daily adjusted close prices from Yahoo Finance chart API."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"range": f"{years}y", "interval": "1d", "events": "div,splits"}
    resp = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    payload = resp.json()

    result = payload.get("chart", {}).get("result")
    if not result:
        raise ValueError(f"Empty Yahoo response for {symbol}")

    item = result[0]
    timestamps = item.get("timestamp", [])
    indicators = item.get("indicators", {})
    adj_list = indicators.get("adjclose", [{}])
    quote_list = indicators.get("quote", [{}])
    closes = adj_list[0].get("adjclose") if adj_list and adj_list[0].get("adjclose") else quote_list[0].get("close")

    if not timestamps or not closes:
        raise ValueError(f"Missing price arrays for {symbol}")

    dates = pd.to_datetime(timestamps, unit="s", utc=True).tz_localize(None).normalize()
    series = pd.Series(closes, index=dates, name=symbol, dtype="float64")
    series = series[~series.index.duplicated(keep="last")].dropna().sort_index()
    if len(series) < 60:
        raise ValueError(f"Insufficient history ({len(series)} rows) for {symbol}")
    return series


def _fetch_stooq_symbol(symbol: str, timeout: int = 10) -> pd.Series:
    """Fallback fetcher using Stooq daily CSV endpoint."""
    stooq_sym = f"{symbol.lower()}.us"
    url = f"https://stooq.com/q/d/l/?s={stooq_sym}&i=d"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    text = resp.text.strip()
    if not text or "No data" in text or "Date,Open,High,Low,Close" not in text.splitlines()[0]:
        raise ValueError(f"Invalid Stooq CSV for {symbol}")

    df = pd.read_csv(io.StringIO(text), parse_dates=["Date"])
    df = df.dropna(subset=["Close"]).sort_values("Date")
    series = pd.Series(df["Close"].astype("float64").values, index=pd.to_datetime(df["Date"]), name=symbol)
    series = series[~series.index.duplicated(keep="last")]
    if len(series) < 60:
        raise ValueError(f"Insufficient Stooq history for {symbol}")
    return series


def _load_from_cache(cache_dir: Path, symbol: str, max_age_hours: float) -> Optional[pd.Series]:
    path = cache_dir / f"{symbol}.csv"
    if not path.exists():
        return None
    age_hours = (time.time() - path.stat().st_mtime) / 3600.0
    if age_hours > max_age_hours:
        return None
    try:
        df = pd.read_csv(path, parse_dates=["Date"])
        series = pd.Series(df["Close"].astype("float64").values, index=pd.to_datetime(df["Date"]), name=symbol)
        series = series[~series.index.duplicated(keep="last")].dropna().sort_index()
        return series if len(series) >= 60 else None
    except Exception:
        return None


def _save_to_cache(cache_dir: Path, symbol: str, series: pd.Series) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame({"Date": series.index.strftime("%Y-%m-%d"), "Close": series.values})
    df.to_csv(cache_dir / f"{symbol}.csv", index=False)


def generate_calibrated_demo_prices(
    symbols: Iterable[str],
    start: str = "2016-01-04",
    end: str = "2026-12-18",
    seed: int = 20261221,
) -> pd.DataFrame:
    """Generate a realistic multi-regime 11-year global ETF dataset for offline demos and testing.

    Models realistic cross-asset correlations and macro regimes:
    - 2016-2019: Steady global expansion
    - 2020 Q1-Q4: Pandemic liquidity shock + tech/gold V-recovery
    - 2021: Broad reflation
    - 2022: Inflation & rate-hike drawdown (equities & long bonds drop together; cash & gold defend)
    - 2023-2026: AI-led US equity recovery, gold breakout, rate normalization
    """
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start=start, end=end)
    n = len(dates)

    # Regime definitions: (end_date, annual_drift_by_symbol, vol_multiplier)
    regimes = [
        (pd.Timestamp("2019-12-31"), {"SPY": 0.12, "QQQ": 0.17, "VEA": 0.07, "EEM": 0.08, "GLD": 0.06, "TLT": 0.05, "SHY": 0.015}, 0.9),
        (pd.Timestamp("2020-03-23"), {"SPY": -0.75, "QQQ": -0.60, "VEA": -0.82, "EEM": -0.80, "GLD": 0.05, "TLT": 0.45, "SHY": 0.03}, 2.4),
        (pd.Timestamp("2021-12-31"), {"SPY": 0.28, "QQQ": 0.36, "VEA": 0.17, "EEM": 0.14, "GLD": 0.09, "TLT": -0.02, "SHY": 0.005}, 1.0),
        (pd.Timestamp("2022-10-31"), {"SPY": -0.22, "QQQ": -0.34, "VEA": -0.24, "EEM": -0.28, "GLD": 0.02, "TLT": -0.35, "SHY": 0.025}, 1.45),
        (pd.Timestamp("2024-12-31"), {"SPY": 0.21, "QQQ": 0.30, "VEA": 0.10, "EEM": 0.06, "GLD": 0.18, "TLT": -0.01, "SHY": 0.048}, 0.95),
        (pd.Timestamp("2026-12-31"), {"SPY": 0.11, "QQQ": 0.15, "VEA": 0.09, "EEM": 0.11, "GLD": 0.14, "TLT": 0.06, "SHY": 0.038}, 1.0),
    ]

    base_vols = {
        "SPY": 0.155,
        "QQQ": 0.215,
        "VEA": 0.165,
        "EEM": 0.205,
        "GLD": 0.135,
        "TLT": 0.150,
        "SHY": 0.014,
    }
    start_prices = {
        "SPY": 180.0,
        "QQQ": 105.0,
        "VEA": 34.0,
        "EEM": 31.0,
        "GLD": 103.0,
        "TLT": 108.0,
        "SHY": 80.0,
    }

    # Common macro factors: global_equity, tech, rates, gold
    f_eq = rng.normal(0.0, 1.0, n)
    f_tech = rng.normal(0.0, 1.0, n)
    f_rate = rng.normal(0.0, 1.0, n)
    f_gold = rng.normal(0.0, 1.0, n)

    loadings = {
        "SPY": (0.88, 0.20, -0.10, 0.05),
        "QQQ": (0.78, 0.55, -0.18, 0.02),
        "VEA": (0.82, 0.05, -0.05, 0.12),
        "EEM": (0.72, 0.12, -0.08, 0.15),
        "GLD": (0.08, 0.00, 0.30, 0.85),
        "TLT": (-0.22, -0.10, 0.88, 0.18),
        "SHY": (-0.05, 0.00, 0.50, 0.00),
    }

    data = {}
    for sym in symbols:
        vol_base = base_vols.get(sym, 0.18)
        w_eq, w_tech, w_rate, w_gold = loadings.get(sym, (0.6, 0.1, 0.0, 0.1))
        idio = rng.normal(0.0, 1.0, n)
        factor_norm = np.sqrt(w_eq**2 + w_tech**2 + w_rate**2 + w_gold**2 + 0.35**2)
        z = (w_eq * f_eq + w_tech * f_tech + w_rate * f_rate + w_gold * f_gold + 0.35 * idio) / factor_norm

        daily_log_ret = np.zeros(n)
        for i, dt in enumerate(dates):
            for end_dt, drifts, vol_mult in regimes:
                if dt <= end_dt:
                    mu = drifts.get(sym, 0.08)
                    sigma = vol_base * vol_mult
                    daily_log_ret[i] = (mu - 0.5 * sigma**2) / 252.0 + (sigma / np.sqrt(252.0)) * z[i]
                    break

        p0 = start_prices.get(sym, 100.0)
        prices = p0 * np.exp(np.cumsum(daily_log_ret))
        data[sym] = np.round(prices, 4)

    return pd.DataFrame(data, index=dates)


def load_market_data(
    symbols: List[str],
    cache_dir: Path,
    cache_ttl_hours: float = 12.0,
    years: int = 10,
    force_demo: bool = False,
    allow_demo_fallback: bool = True,
) -> MarketDataset:
    """Load daily adjusted close prices for all symbols with graceful fallbacks."""
    if force_demo:
        prices = generate_calibrated_demo_prices(symbols)
        return MarketDataset(
            prices=prices,
            source="demo_simulated",
            is_simulated=True,
            warnings=["Running on built-in 11-year calibrated multi-regime simulation data (--demo mode)."],
        )

    series_map = {}
    warnings: List[str] = []
    sources_used = set()

    for sym in symbols:
        cached = _load_from_cache(cache_dir, sym, cache_ttl_hours)
        if cached is not None:
            series_map[sym] = cached
            sources_used.add("cache")
            continue

        fetched: Optional[pd.Series] = None
        last_err: Optional[Exception] = None

        for source_name, fn in (("live_yahoo", lambda s=sym: _fetch_yahoo_symbol(s, years=years)),
                                ("live_stooq", lambda s=sym: _fetch_stooq_symbol(s))):
            try:
                fetched = fn()
                sources_used.add(source_name)
                _save_to_cache(cache_dir, sym, fetched)
                break
            except Exception as exc:
                last_err = exc

        if fetched is not None:
            series_map[sym] = fetched
        else:
            warnings.append(f"Failed live fetch for {sym}: {last_err}")

    if len(series_map) == len(symbols):
        df = pd.DataFrame(series_map).sort_index().ffill().dropna()
        if len(df) >= 260:
            src = "+".join(sorted(sources_used))
            return MarketDataset(prices=df, source=src, is_simulated=False, warnings=warnings)
        warnings.append(f"Aligned live history too short ({len(df)} trading days).")

    if allow_demo_fallback:
        warnings.append("Network/live data unavailable; automatically fell back to calibrated offline demo dataset.")
        prices = generate_calibrated_demo_prices(symbols)
        return MarketDataset(
            prices=prices,
            source="demo_simulated",
            is_simulated=True,
            warnings=warnings,
        )

    raise RuntimeError(f"Could not fetch live data for all symbols: {warnings}")
