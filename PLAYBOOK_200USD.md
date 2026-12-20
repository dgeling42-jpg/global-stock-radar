# GlobalStock Radar — 每月稳定赚回 $200 订阅费 (MRR ≥ $200/月) 执行手册

> **核心决策原则**：因为订阅费是**按月支付**的（$200/月），靠一次性卖货会每个月从零焦虑，靠小本金短线博弈容易亏光本金。  
> 最稳健、可长期自运转的方案是 **「Open-Core 开源引流 + 按月订阅制交付 + 家庭低回撤资产引擎」一鱼两吃**：
> 1. 同一套代码，**自己用**就是每月只调仓一次的家庭资产风控系统；
> 2. **对外卖**就是 $9/月（Starter）与 $29/月（Pro）的自动化全球 ETF 信号与看板订阅服务；
> 3. **运行成本 = $0/月**（GitHub Actions 免费定时运行 + Cloudflare Pages / GitHub Pages 免费托管落地页）。

---

## 一、算清楚 $200/月 MRR 的账

| 套餐 | 月费 | 达到 $200/月 所需活跃订阅者 |
| :--- | :---: | :---: |
| **Starter 订阅**（每周/每月雷达报告 + 源码更新） | $9 / 月 (¥68) | **23 人** ($207/月) |
| **Pro 订阅**（定制美/港/A股池 + 飞书/TG 私有推送） | $29 / 月 (¥199) | **7 人** ($203/月) |
| **混合目标（推荐）** | 12 Starter + 4 Pro | **16 人 = $224/月**（扣除平台手续费净剩 >$200/月） |

> 一旦积累到 16–25 个长期付费订阅者，因为策略每月都会产生新信号，留存率远高于普通软件工具，**每个月都会自动续费，不需要每月重新推销**。

---

## 二、为什么这个产品能卖出去？（真实痛点）

1. **普通家庭/程序员/上班族的真实痛点**：知道该做全球分散配置（美股 + 黄金 + 美债 + 现金），但根本没时间盯盘，一到大跌就情绪化割肉。
2. **卖的不是“预测明天涨跌”的神棍，而是“公开透明、可本地复现、每月5分钟纪律执行”的省心工具**。
3. **极低信任门槛**：核心 Python 引擎全部开源放 GitHub，任何人都能免费跑回测验真假；嫌折腾定时部署、想要每周/每月准时送到邮箱/飞书/微信的人，自然会付 $9/月 买省心。

---

## 三、你醒来后唯一需要做的「5 分钟人类交接清单」

代码、测试、交互式 HTML 看板、GitHub Actions 自动化脚本、产品落地页都已经在这个仓库里写好了。因为我无法代替你完成收款实名 (KYC) 与社媒点击发布，你只需要完成下面 4 步：

### 第 1 步：开通月度自动扣费渠道（选 1 个海外 + 1 个国内，2 分钟）
- **海外收款（美元）**：注册 **Lemon Squeezy** 或 **Gumroad**（支持 Subscription 月付），或者直接用 **Substack Paid Newsletter**（最省事：内置免费+付费订阅、自动发邮件、Stripe 自动月扣费，连支付页都不用自己做）。
  - 创建两个月付档位：`$9/month` (Starter) 与 `$29/month` (Pro)。
- **国内收款（人民币，可选）**：开通 **爱发电 (afdian.com)** 或 **小报童 / 知识星球**，设 ¥68/月 档位。

### 第 2 步：一键上线代码与自动定时任务（1 分钟）
1. 在 GitHub 新建公开仓库 `global-stock-radar`，把本目录推送上去：
   ```bash
   git init
   git add .
   git commit -m "feat: launch GlobalStock Radar v1.0"
   git branch -M main
   git remote add origin https://github.com/YOUR_USERNAME/global-stock-radar.git
   git push -u origin main
   ```
2. （可选）在 GitHub 仓库 `Settings -> Secrets -> Actions` 添加 `RADAR_WEBHOOK_URL`（你的飞书群机器人或 Telegram Webhook），每周一和每月 1 号自动推送最新全球资产雷达报告。
3. 把 `web/index.html` 中的 `YOUR_CHECKOUT_LINK_STARTER`、`YOUR_CHECKOUT_LINK_PRO` 和 `YOUR_USERNAME` 换成你的真实链接，在 GitHub Pages 开启托管，落地页立刻全球可访问。

### 第 3 步：发出第一批冷启动内容（2 分钟，直接复制下面现成文案）

---

## 四、现成可复制的首发获客文案（中/英文各一版）

### 中文首发帖（适合：V2EX / 即刻 / 小红书 / 知乎 / 公众号）

> **标题**：花了一晚写了个开源工具：每月只需 5 分钟，用“全球双动量 + 波动率平价”管住家庭资产回撤
>
> **正文**：
> 一直担心如果哪天自己忙不过来或者不在电脑前，家里的积蓄没人打理、全押单一市场风险太大。
>
> 于是写了一个零黑盒、纯 Python 的开源小工具 **GlobalStock Radar**：
> - 覆盖 7 只核心全球 ETF：`SPY`(标普500)、`QQQ`(纳指)、`VEA`(发达市场)、`EEM`(新兴市场)、`GLD`(黄金)、`TLT`(美长债)、`SHY`(短债现金安全垫)
> - 策略规则完全透明：3/6/12 个月复合动量选出最强的 3 只资产，再叠加 200 日均线与短债收益率双重趋势过滤；一旦市场转熊，自动切入 `SHY` 避险
> - 严格无未来函数、扣除双边交易成本，本地一键生成交互式 HTML 看板（输入任意本金直接算出每只 ETF 买多少钱，连不懂金融的家人也能照做）
>
> 开源地址：`https://github.com/YOUR_USERNAME/global-stock-radar`（完全免费自托管）
>
> 如果你懒得自己配环境和定时脚本，我也做了每周一 + 每月 1 号自动推送的月度雷达订阅（¥68/月 / $9/月），附带市场体制预警和完整复盘：[落地页链接]
>
> 欢迎提 PR 或在评论区讨论你想加进资产池的 ETF（比如红利低波、恒生科技、印度等）。

### English Launch Post（适合：X / Reddit r/algotrading / r/Bogleheads / Hacker News Show HN）

> **Title**: Show HN: GlobalStock Radar – Open-source global ETF Dual Momentum & Risk-Parity backtester + monthly family briefing generator
>
> **Body**:
> I built a lightweight, zero-black-box Python tool to manage a low-maintenance global portfolio (SPY, QQQ, VEA, EEM, GLD, TLT, SHY) that only needs checking once a month.
>
> Key design choices:
> - **No look-ahead bias & realistic costs**: month-end signals computed strictly from past data with configurable transaction costs.
> - **Dual trend protection**: composite 3/6/12M momentum + 200-day moving average filter; failed slots automatically rotate into short-term Treasuries (`SHY`).
> - **Volatility-weighted sizing**: caps single-asset risk and outputs a plain-language HTML dashboard with an interactive capital calculator + Markdown briefing ready for webhooks/email.
> - **Automated via GitHub Actions** for $0/month hosting.
>
> Repo (MIT / open core): `https://github.com/YOUR_USERNAME/global-stock-radar`  
> For folks who prefer not to self-host, I also run a $9/mo automated weekly/monthly radar briefing: `[Landing Page Link]`

---

## 五、30 天冲刺 $200/月 MRR 节奏表

| 时间 | 动作 | 目标指标 |
| :--- | :--- | :--- |
| **第 1 周** | 上线 GitHub + 落地页 + 发 4 篇首发帖（V2EX / 即刻 / 小红书 / X） | 获得 100+ GitHub Star，拿到首批 3–5 个付费种子用户（$27–$85 MRR） |
| **第 2 周** | 发布《2022 股债双杀 vs 2026 当前行情：双动量如何控回撤》图文复盘 + 免费开放当周报告引流 | 累计 8–12 个订阅者（$90–$140 MRR） |
| **第 3 周** | 根据用户反馈加入 **A股/港股 ETF 版本**（如沪深300/红利低波/恒生科技/黄金ETF），切入 Pro $29/月 档位 | 转化 3–4 个 Pro 客户，突破 **$200/月 MRR** |
| **第 4 周** | 建立每月 1 号公开战绩月报（完全由本仓库自动生成），形成自然复利获客飞轮 | 稳定留存并向 $500/月 MRR 推进 |
