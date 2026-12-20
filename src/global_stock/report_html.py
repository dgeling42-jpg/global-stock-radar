"""Self-contained interactive HTML dashboard generator with inline SVG charts."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from .backtest import BacktestResult
from .config import DEFAULT_UNIVERSE
from .data import MarketDataset
from .strategies import RebalanceSignal


PALETTE = {
    "global_dual_momentum": "#38bdf8",
    "risk_parity": "#34d399",
    "benchmark_60_40": "#94a3b8",
}


def _pct(v: float, signed: bool = True) -> str:
    sign = "+" if (signed and v > 0) else ""
    return f"{sign}{v * 100:.2f}%"


def _build_line_chart_svg(
    series_map: Dict[str, pd.Series],
    labels: Dict[str, str],
    y_format: str = "currency",
    width: int = 860,
    height: int = 290,
) -> str:
    pad_l, pad_r, pad_t, pad_b = 64, 22, 18, 36
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    # Align and downsample for crisp lightweight SVG
    df = pd.DataFrame(series_map).dropna()
    if len(df) > 260:
        step = max(1, len(df) // 240)
        df = pd.concat([df.iloc[::step], df.iloc[[-1]]]).loc[lambda x: ~x.index.duplicated(keep="last")]

    y_min = float(df.min().min())
    y_max = float(df.max().max())
    if abs(y_max - y_min) < 1e-9:
        y_max = y_min + 1.0
    margin = (y_max - y_min) * 0.08
    y_min -= margin
    y_max += margin

    n = len(df)
    xs = [pad_l + (plot_w * i / max(n - 1, 1)) for i in range(n)]

    def y_pos(val: float) -> float:
        return pad_t + plot_h * (1.0 - (val - y_min) / (y_max - y_min))

    grid_lines = []
    for k in range(5):
        val = y_min + (y_max - y_min) * (k / 4.0)
        yy = y_pos(val)
        lbl = f"${val:,.0f}" if y_format == "currency" else f"{val*100:.1f}%"
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{width-pad_r}" y2="{yy:.1f}" '
            f'stroke="#1e293b" stroke-width="1" stroke-dasharray="3,3"/>'
            f'<text x="{pad_l-8}" y="{yy+4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">{lbl}</text>'
        )

    # X axis date ticks
    x_ticks = []
    for k in range(5):
        idx = int(round((n - 1) * k / 4.0))
        dt_str = df.index[idx].strftime("%Y-%m")
        x_ticks.append(
            f'<text x="{xs[idx]:.1f}" y="{height-10}" fill="#94a3b8" font-size="11" text-anchor="middle">{dt_str}</text>'
        )

    polylines = []
    for key in df.columns:
        color = PALETTE.get(key, "#f59e0b")
        pts = " ".join(f"{xs[i]:.1f},{y_pos(float(df[key].iloc[i])):.1f}" for i in range(n))
        stroke_w = "2.5" if key == "global_dual_momentum" else "1.8"
        dash = ' stroke-dasharray="5,4"' if key == "benchmark_60_40" else ""
        polylines.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="{stroke_w}"{dash} points="{pts}"/>'
        )

    legend_items = []
    lx = pad_l
    for key in df.columns:
        color = PALETTE.get(key, "#f59e0b")
        label = html.escape(labels.get(key, key))
        legend_items.append(
            f'<rect x="{lx}" y="4" width="12" height="4" rx="2" fill="{color}"/>'
            f'<text x="{lx+17}" y="10" fill="#cbd5e1" font-size="11">{label}</text>'
        )
        lx += 200

    return (
        f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img">'
        + "".join(grid_lines)
        + "".join(x_ticks)
        + "".join(polylines)
        + "".join(legend_items)
        + "</svg>"
    )


def _build_monthly_heatmap_html(monthly_returns: pd.Series) -> str:
    if monthly_returns.empty:
        return "<p class='muted'>Not enough monthly history.</p>"

    years = sorted(monthly_returns.index.year.unique())
    rows = []
    for yr in years:
        yr_data = monthly_returns[monthly_returns.index.year == yr]
        by_month = {dt.month: float(val) for dt, val in yr_data.items()}
        ytd = float((1.0 + yr_data).prod() - 1.0)

        cells = [f"<td class='hm-year'>{yr}</td>"]
        for m in range(1, 13):
            if m in by_month:
                v = by_month[m]
                intensity = min(abs(v) / 0.08, 1.0)
                if v >= 0:
                    bg = f"rgba(16, 185, 129, {0.12 + 0.45 * intensity:.2f})"
                else:
                    bg = f"rgba(239, 68, 68, {0.12 + 0.45 * intensity:.2f})"
                cells.append(f"<td style='background:{bg}'>{v*100:+.1f}%</td>")
            else:
                cells.append("<td class='muted'>—</td>")

        ytd_cls = "pos" if ytd >= 0 else "neg"
        cells.append(f"<td class='hm-ytd {ytd_cls}'>{ytd*100:+.1f}%</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")

    headers = "".join(f"<th>{m}月</th>" for m in range(1, 13))
    return (
        "<div class='table-wrap'><table class='heatmap-table'>"
        f"<thead><tr><th>年份</th>{headers}<th>全年</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def render_html_dashboard(
    dataset: MarketDataset,
    signal: RebalanceSignal,
    results: Dict[str, BacktestResult],
    default_capital: float = 10_000.0,
    currency: str = "USD",
) -> str:
    """Render a standalone interactive HTML dashboard for GlobalStock Radar."""
    primary = results["global_dual_momentum"]
    m = primary.metrics

    equity_svg = _build_line_chart_svg(
        {k: r.equity_curve for k, r in results.items()},
        {k: f"{r.name_zh} ({r.metrics.cagr*100:.1f}% CAGR)" for k, r in results.items()},
        y_format="currency",
    )
    dd_svg = _build_line_chart_svg(
        {k: r.drawdown_curve for k, r in results.items()},
        {k: f"{r.name_zh} (MaxDD {r.metrics.max_drawdown*100:.1f}%)" for k, r in results.items()},
        y_format="pct",
        height=230,
    )
    heatmap_html = _build_monthly_heatmap_html(primary.monthly_returns)

    regime_badge_cls = {
        "RISK_ON": "badge-green",
        "BALANCED": "badge-amber",
        "DEFENSIVE": "badge-red",
    }.get(signal.regime, "badge-amber")

    data_banner = (
        "<div class='banner banner-warn'>⚠️ 当前展示为 <b>内置 11 年多周期模拟数据 (Demo Simulation)</b>，用于离线演示与策略逻辑验证。"
        "联网运行 <code>python -m global_stock run</code> 将自动拉取 Yahoo Finance / Stooq 真实行情。</div>"
        if dataset.is_simulated
        else f"<div class='banner banner-ok'>✅ 真实市场行情数据 · 来源：<b>{html.escape(dataset.source)}</b> · 截至 {signal.as_of_date.strftime('%Y-%m-%d')}</div>"
    )

    alloc_items = []
    for snap in signal.snapshots:
        info = DEFAULT_UNIVERSE.get(snap.symbol)
        zh_name = info.name_zh if info else snap.symbol
        if snap.target_weight > 0.001:
            alloc_items.append(
                {
                    "symbol": snap.symbol,
                    "name": zh_name,
                    "weight": round(snap.target_weight, 4),
                    "price": round(snap.price, 2),
                }
            )

    scorecard_rows = []
    for key, res in results.items():
        rm = res.metrics
        hl = " class='highlight-row'" if key == "global_dual_momentum" else ""
        scorecard_rows.append(
            f"<tr{hl}>"
            f"<td><b>{html.escape(rm.name_zh)}</b><div class='sub'>{html.escape(rm.name_en)}</div></td>"
            f"<td class='pos'>{_pct(rm.cagr)}</td>"
            f"<td class='neg'>{_pct(rm.max_drawdown, signed=False)}</td>"
            f"<td>{rm.sharpe_ratio:.2f}</td>"
            f"<td>{rm.sortino_ratio:.2f}</td>"
            f"<td>{rm.calmar_ratio:.2f}</td>"
            f"<td>{rm.annual_volatility*100:.1f}%</td>"
            f"<td>{rm.monthly_win_rate*100:.1f}%</td>"
            f"<td>{rm.avg_safe_harbor_weight*100:.1f}%</td>"
            f"<td>${rm.ending_value_10k:,.0f}</td>"
            f"</tr>"
        )

    radar_rows = []
    for snap in signal.snapshots:
        info = DEFAULT_UNIVERSE.get(snap.symbol)
        zh_name = info.name_zh if info else snap.symbol
        asset_cls = info.asset_class if info else "Asset"
        status_pill = (
            "<span class='pill pill-ok'>趋势通过</span>"
            if snap.passes_trend_filter
            else "<span class='pill pill-off'>空仓避险</span>"
        )
        radar_rows.append(
            "<tr>"
            f"<td><b>{snap.symbol}</b> <span class='sub'>{html.escape(zh_name)}</span></td>"
            f"<td>{html.escape(asset_cls)}</td>"
            f"<td>${snap.price:,.2f}</td>"
            f"<td class='{'pos' if snap.ret_1m >= 0 else 'neg'}'>{_pct(snap.ret_1m)}</td>"
            f"<td class='{'pos' if snap.ret_3m >= 0 else 'neg'}'>{_pct(snap.ret_3m)}</td>"
            f"<td class='{'pos' if snap.ret_6m >= 0 else 'neg'}'>{_pct(snap.ret_6m)}</td>"
            f"<td class='{'pos' if snap.ret_12m >= 0 else 'neg'}'>{_pct(snap.ret_12m)}</td>"
            f"<td><b>{_pct(snap.composite_momentum)}</b></td>"
            f"<td>{snap.annual_vol_60d*100:.1f}%</td>"
            f"<td>{'✓ 高于MA200' if snap.above_ma200 else '✗ 低于MA200'}</td>"
            f"<td>{status_pill}</td>"
            f"<td><b>{snap.target_weight*100:.1f}%</b></td>"
            "</tr>"
        )

    alloc_json = json.dumps(alloc_items, ensure_ascii=False)
    curr_symbol = "¥" if currency.upper() in ("CNY", "RMB") else "$"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>GlobalStock Radar · 全球资产动量雷达与家庭风控报告</title>
<style>
  :root {{
    --bg: #080d1a;
    --card: #11182c;
    --border: #1e293b;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --green: #34d399;
    --amber: #fbbf24;
    --red: #f87171;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    background: radial-gradient(circle at top right, #132245 0%, var(--bg) 52%);
    color: var(--text); line-height: 1.55; padding: 24px 16px 56px;
  }}
  .container {{ max-width: 1120px; margin: 0 auto; }}
  header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 16px; margin-bottom: 18px; }}
  h1 {{ margin: 0; font-size: 26px; letter-spacing: -0.02em; }}
  .brand-sub {{ color: var(--muted); font-size: 13px; margin-top: 4px; }}
  .badge {{ display: inline-block; padding: 6px 14px; border-radius: 999px; font-weight: 600; font-size: 13px; }}
  .badge-green {{ background: rgba(52, 211, 153, 0.16); color: var(--green); border: 1px solid rgba(52, 211, 153, 0.35); }}
  .badge-amber {{ background: rgba(251, 191, 36, 0.16); color: var(--amber); border: 1px solid rgba(251, 191, 36, 0.35); }}
  .badge-red {{ background: rgba(248, 113, 113, 0.16); color: var(--red); border: 1px solid rgba(248, 113, 113, 0.35); }}
  .banner {{ padding: 12px 16px; border-radius: 10px; font-size: 13px; margin-bottom: 18px; }}
  .banner-ok {{ background: rgba(16, 185, 129, 0.12); border: 1px solid rgba(16, 185, 129, 0.3); color: #a7f3d0; }}
  .banner-warn {{ background: rgba(245, 158, 11, 0.12); border: 1px solid rgba(245, 158, 11, 0.35); color: #fde68a; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 20px; }}
  .card {{ background: rgba(17, 24, 44, 0.9); border: 1px solid var(--border); border-radius: 14px; padding: 18px 20px; margin-bottom: 18px; }}
  .kpi-label {{ font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
  .kpi-val {{ font-size: 26px; font-weight: 700; margin-top: 6px; }}
  .kpi-note {{ font-size: 12px; color: var(--muted); margin-top: 4px; }}
  .section-title {{ font-size: 17px; font-weight: 600; margin: 0 0 12px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }}
  .calc-box {{ display: flex; align-items: center; gap: 10px; font-size: 13px; color: var(--muted); }}
  .calc-box input {{
    background: #0b1224; border: 1px solid #334155; color: var(--text); border-radius: 8px;
    padding: 6px 10px; width: 130px; font-size: 14px; font-weight: 600;
  }}
  .alloc-row {{ display: grid; grid-template-columns: 190px 1fr 130px 120px; gap: 12px; align-items: center; padding: 10px 0; border-bottom: 1px solid rgba(30, 41, 59, 0.7); }}
  .alloc-row:last-child {{ border-bottom: none; }}
  .bar-track {{ height: 10px; background: #0f172a; border-radius: 999px; overflow: hidden; }}
  .bar-fill {{ height: 100%; background: linear-gradient(90deg, #38bdf8, #34d399); border-radius: 999px; }}
  .chart-svg {{ width: 100%; height: auto; display: block; }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 10px 10px; text-align: right; border-bottom: 1px solid rgba(30, 41, 59, 0.7); white-space: nowrap; }}
  th {{ color: var(--muted); font-weight: 600; font-size: 12px; }}
  th:first-child, td:first-child {{ text-align: left; }}
  .highlight-row {{ background: rgba(56, 189, 248, 0.08); }}
  .pos {{ color: var(--green); font-weight: 600; }}
  .neg {{ color: var(--red); font-weight: 600; }}
  .muted {{ color: var(--muted); }}
  .sub {{ font-size: 11px; color: var(--muted); display: inline-block; margin-left: 4px; }}
  .pill {{ padding: 3px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }}
  .pill-ok {{ background: rgba(52, 211, 153, 0.14); color: var(--green); }}
  .pill-off {{ background: rgba(148, 163, 184, 0.14); color: var(--muted); }}
  .heatmap-table td, .heatmap-table th {{ text-align: center; padding: 7px 6px; font-size: 12px; }}
  .hm-year {{ font-weight: 700; color: var(--text); text-align: left !important; }}
  .hm-ytd {{ font-weight: 700; border-left: 1px solid var(--border); }}
  footer {{ text-align: center; font-size: 12px; color: var(--muted); margin-top: 28px; }}
  @media (max-width: 700px) {{
    .alloc-row {{ grid-template-columns: 1fr 1fr; }}
    .bar-track {{ grid-column: span 2; }}
  }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>GlobalStock Radar · 全球资产动量与家庭风控雷达</h1>
      <div class="brand-sub">每月仅需核对一次 · 规则透明 · 无未来函数 · 截至 {signal.as_of_date.strftime('%Y-%m-%d')}</div>
    </div>
    <span class="badge {regime_badge_cls}">{html.escape(signal.regime_zh)} · {signal.regime}</span>
  </header>

  {data_banner}

  <div class="kpi-grid">
    <div class="card">
      <div class="kpi-label">年化复合收益 (CAGR)</div>
      <div class="kpi-val pos">{_pct(m.cagr)}</div>
      <div class="kpi-note">回测区间 {m.start_date} ~ {m.end_date} ({m.years} 年)</div>
    </div>
    <div class="card">
      <div class="kpi-label">历史最大回撤 (Max DD)</div>
      <div class="kpi-val neg">{_pct(m.max_drawdown, signed=False)}</div>
      <div class="kpi-note">对比 60/40 基准：{results['benchmark_60_40'].metrics.max_drawdown*100:.1f}%</div>
    </div>
    <div class="card">
      <div class="kpi-label">夏普比率 (Sharpe)</div>
      <div class="kpi-val">{m.sharpe_ratio:.2f}</div>
      <div class="kpi-note">索提诺比率 {m.sortino_ratio:.2f} · 卡玛比率 {m.calmar_ratio:.2f}</div>
    </div>
    <div class="card">
      <div class="kpi-label">当前安全垫仓位 (SHY)</div>
      <div class="kpi-val">{signal.safe_harbor_weight*100:.1f}%</div>
      <div class="kpi-note">月度胜率 {m.monthly_win_rate*100:.1f}% · 年换手 {m.annual_turnover*100:.0f}%</div>
    </div>
  </div>

  <div class="card">
    <div class="section-title">
      <span>🎯 本月家庭资产执行清单（可直接照做）</span>
      <div class="calc-box">
        <span>投入本金 ({html.escape(currency)}):</span>
        <input id="capitalInput" type="number" min="100" step="500" value="{default_capital:.0f}" />
      </div>
    </div>
    <p style="margin-top:0;color:#cbd5e1;font-size:14px;">{html.escape(signal.summary_zh)}</p>
    <div id="allocContainer"></div>
  </div>

  <div class="card">
    <div class="section-title"><span>📈 净值曲线对比（初始 $10,000，已扣双边滑点与交易成本）</span></div>
    {equity_svg}
  </div>

  <div class="card">
    <div class="section-title"><span>🛡️ 动态回撤对比（越浅代表家庭本金越稳）</span></div>
    {dd_svg}
  </div>

  <div class="card">
    <div class="section-title"><span>📊 核心策略业绩对比</span></div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>策略名称</th><th>CAGR</th><th>最大回撤</th><th>夏普</th><th>索提诺</th>
            <th>卡玛</th><th>年化波动</th><th>月胜率</th><th>平均现金</th><th>$10k 终值</th>
          </tr>
        </thead>
        <tbody>{''.join(scorecard_rows)}</tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <div class="section-title"><span>🌐 全球资产趋势雷达（全市场扫描）</span></div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>资产标的</th><th>类别</th><th>最新价</th><th>1M</th><th>3M</th><th>6M</th>
            <th>12M</th><th>综合动量</th><th>60D波动</th><th>200日均线</th><th>信号状态</th><th>目标权重</th>
          </tr>
        </thead>
        <tbody>{''.join(radar_rows)}</tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <div class="section-title"><span>🗓️ 月度收益热力图（全球双动量策略）</span></div>
    {heatmap_html}
  </div>

  <footer>
    GlobalStock Radar v1.0 · 仅供量化研究与家庭资产纪律参考，不构成个性化投资建议。投资有风险，历史回测不代表未来收益。
  </footer>
</div>

<script>
  const ALLOCATIONS = {alloc_json};
  const CURR = {json.dumps(curr_symbol)};
  const container = document.getElementById("allocContainer");
  const input = document.getElementById("capitalInput");

  function renderAlloc() {{
    const cap = Math.max(0, parseFloat(input.value) || 0);
    container.innerHTML = ALLOCATIONS.map(item => {{
      const amt = cap * item.weight;
      const pct = (item.weight * 100).toFixed(1);
      return `
        <div class="alloc-row">
          <div><b>${{item.symbol}}</b> <span class="sub">${{item.name}}</span></div>
          <div class="bar-track"><div class="bar-fill" style="width:${{Math.min(100, item.weight*100)}}%"></div></div>
          <div style="text-align:right;font-weight:700;color:#38bdf8">${{pct}}%</div>
          <div style="text-align:right;font-weight:600">${{CURR}}${{amt.toLocaleString(undefined, {{maximumFractionDigits:0}})}}</div>
        </div>
      `;
    }}).join("");
  }}
  input.addEventListener("input", renderAlloc);
  renderAlloc();
</script>
</body>
</html>
"""


def write_html_dashboard(
    output_path: Path,
    dataset: MarketDataset,
    signal: RebalanceSignal,
    results: Dict[str, BacktestResult],
    default_capital: float = 10_000.0,
    currency: str = "USD",
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    html_text = render_html_dashboard(dataset, signal, results, default_capital, currency)
    output_path.write_text(html_text, encoding="utf-8")
    return output_path
