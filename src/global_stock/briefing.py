"""Plain-language Markdown briefing generator for family members, newsletters, and Feishu/Webhook delivery."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

import requests

from .backtest import BacktestResult
from .config import DEFAULT_UNIVERSE
from .data import MarketDataset
from .strategies import RebalanceSignal


def build_markdown_briefing(
    dataset: MarketDataset,
    signal: RebalanceSignal,
    results: Dict[str, BacktestResult],
    capital: float = 10_000.0,
    currency: str = "USD",
) -> str:
    """Create a clean, plain-language briefing ready for subscribers, Feishu, or email."""
    m = results["global_dual_momentum"].metrics
    b = results["benchmark_60_40"].metrics
    curr_sym = "¥" if currency.upper() in ("CNY", "RMB") else "$"
    date_str = signal.as_of_date.strftime("%Y-%m-%d")

    lines = [
        f"# 📡 GlobalStock Radar 月度/周度全球资产雷达（{date_str}）",
        "",
        f"> **市场体制**：`{signal.regime_zh}` ({signal.regime})  ",
        f"> **数据来源**：`{dataset.source}`" + ("（⚠️ 模拟演示数据）" if dataset.is_simulated else "（✅ 真实市场行情）"),
        "",
        "## 1. 一句话行动指南（给家人/订阅者）",
        "",
        signal.summary_zh,
        "",
        f"### 本月目标持仓（以 {curr_sym}{capital:,.0f} {currency} 为例）",
        "",
        "| ETF 代码 | 资产名称 | 目标仓位 | 对应金额 | 综合动量 | 趋势过滤 |",
        "| --- | --- | ---: | ---: | ---: | :---: |",
    ]

    for snap in signal.snapshots:
        if snap.target_weight <= 0.001:
            continue
        info = DEFAULT_UNIVERSE.get(snap.symbol)
        zh_name = info.name_zh if info else snap.symbol
        amt = capital * snap.target_weight
        status = "✅ 通过" if snap.passes_trend_filter else "🛡️ 避险"
        lines.append(
            f"| **{snap.symbol}** | {zh_name} | **{snap.target_weight*100:.1f}%** | "
            f"{curr_sym}{amt:,.0f} | {snap.composite_momentum*100:+.1f}% | {status} |"
        )

    lines.extend(
        [
            "",
            "## 2. 长期纪律回测表现（含交易成本）",
            "",
            f"- **全球双动量轮动**：年化 **{m.cagr*100:.2f}%** ｜ 最大回撤 **{m.max_drawdown*100:.2f}%** ｜ 夏普 **{m.sharpe_ratio:.2f}** ｜ 月胜率 **{m.monthly_win_rate*100:.1f}%**",
            f"- **经典 60/40 基准**：年化 **{b.cagr*100:.2f}%** ｜ 最大回撤 **{b.max_drawdown*100:.2f}%** ｜ 夏普 **{b.sharpe_ratio:.2f}**",
            "",
            "## 3. 执行纪律提醒",
            "",
            "1. **每月最后一个交易日或月初第一个交易日**核对一次即可，平时无需盯盘。",
            "2. 单个标的仓位偏差小于 3% 时可不调仓，节省摩擦成本。",
            "3. 若系统进入 `防守避险模式`，务必尊重趋势过滤规则，切勿逆势加杠杆。",
            "",
            "---",
            "*由 GlobalStock Radar 自动生成 · 仅供纪律研究参考，不构成个性化投资建议。*",
        ]
    )
    return "\n".join(lines) + "\n"


def send_webhook_notification(
    webhook_url: str,
    title: str,
    markdown_body: str,
    dashboard_url: str = "",
    regime: str = "BALANCED",
    timeout: int = 10,
) -> None:
    """Send briefing to Feishu (interactive card) or generic Slack/Discord/JSON webhook."""
    is_feishu = "feishu.cn" in webhook_url or "larksuite.com" in webhook_url
    if is_feishu:
        template_color = {
            "RISK_ON": "green",
            "BALANCED": "blue",
            "DEFENSIVE": "red",
        }.get(regime, "blue")
        elements = [{"tag": "markdown", "content": markdown_body}]
        if dashboard_url:
            elements.append(
                {
                    "tag": "action",
                    "actions": [
                        {
                            "tag": "button",
                            "text": {"tag": "plain_text", "content": "打开交互式实盘看板"},
                            "type": "primary",
                            "url": dashboard_url,
                        }
                    ],
                }
            )
        payload = {
            "msg_type": "interactive",
            "card": {
                "config": {"wide_screen_mode": True},
                "header": {
                    "title": {"tag": "plain_text", "content": title},
                    "template": template_color,
                },
                "elements": elements,
            },
        }
    else:
        body = f"{title}\n\n{markdown_body}"
        if dashboard_url:
            body += f"\n\nDashboard: {dashboard_url}"
        payload = {
            "msg_type": "text",
            "content": {"text": body},
            "text": body,
        }
    resp = requests.post(webhook_url, json=payload, timeout=timeout)
    resp.raise_for_status()
    if is_feishu:
        data = resp.json()
        if data.get("code", 0) != 0 and data.get("StatusCode", 0) != 0:
            raise RuntimeError(f"Feishu webhook returned error: {data}")


def write_briefing_file(output_path: Path, content: str) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
    return output_path
