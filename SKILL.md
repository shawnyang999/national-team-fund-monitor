---
name: national-team-fund-monitor
description: 国家队资金监控——多因子A股大资金入场监控系统，通过 akshare 公开数据源计算全市场放量、涨跌家数比、上涨广度、宽基ETF成交额突增、龙虎榜机构净买入、融资余额抬升共6个因子并打分，结果推送到钉钉群。当用户要求"监控国家队资金/大资金入场""跑一下资金监控""查ETF申赎放量""设置每日资金预警""配置钉钉资金播报"时使用本技能。不依赖 miniQMT/xtquant，跨平台（Windows/macOS/Linux），换电脑只需装 Python 和 akshare。
agent_created: true
---

# 国家队资金监控（National Team Fund Monitor）

## 概述

一套自包含的 A 股多因子资金监控系统。用公开数据源（akshare / 新浪 + 交易所）计算 6 个因子打分，识别"大资金入场"信号，并推送到钉钉群。完全不依赖 miniQMT、xtquant 或任何券商客户端，换电脑只要能跑 Python 就能用。

## 何时使用

- 用户要求监控/查询"国家队资金""大资金入场""主力资金动向"
- 用户要求跑资金监控、ETF 申赎/放量监控、龙虎榜机构动向
- 用户要求配置每日定时的资金预警播报到钉钉/群里
- 用户要求在多台电脑间迁移这套监控系统

## 核心脚本

`scripts/fund_monitor.py` —— 唯一必需脚本，包含全部逻辑：
- 依赖自举：自动检测 akshare，缺失时用清华源 pip 安装
- 凭证加载：从环境变量或脚本同目录 `.env` 读取，不硬编码
- 6 因子打分 + ETF 板块汇总与全部场内基金明细
- 钉钉加签推送（markdown/text）

## 使用流程

### 第一步：确认 Python

需要 Python 3.9+。脚本会用当前 Python 自动安装 akshare（首次运行约 3 分钟）。跨电脑无需复制 venv。

### 第二步：配置钉钉凭证

两种方式任选其一：

方式 A —— 环境变量（推荐，不落地文件）：

```bash
# Windows PowerShell
$env:DINGTALK_WEBHOOK = "https://oapi.dingtalk.com/robot/send?access_token=xxx"
$env:DINGTALK_SECRET  = "SECxxx"   # 没开加签就不设

# macOS / Linux
export DINGTALK_WEBHOOK="https://oapi.dingtalk.com/robot/send?access_token=xxx"
export DINGTALK_SECRET="SECxxx"
```

方式 B —— 交互式写入 `.env`（脚本同目录）：

```bash
python scripts/fund_monitor.py --setup
```

钉钉群需在「设置 → 智能群助手 → 添加自定义机器人」创建。安全设置若选"关键词"填「资金监控」；若选"加签"填入 SEC 开头密钥。

### 第三步：运行

```bash
python scripts/fund_monitor.py                  # 完整监控并推送钉钉
python scripts/fund_monitor.py --test-dingtalk  # 只发测试消息，验证链路
python scripts/fund_monitor.py --no-push        # 只打印不推送（调试）
```

### 第四步（可选）：设置定时任务

脚本跨平台，定时任务用各系统原生方式：

- Windows：任务计划程序，每天 15:30 执行 `python <脚本路径>`
- macOS/Linux：crontab，例如 `30 15 * * 1-5 python /path/to/fund_monitor.py`

注意：休市日由脚本内部自动跳过（成交额为0 / 周末），无需在定时规则里排除节假日。

## 6 个因子与权重（总分 100）

| 因子 | 权重 | 数据源 | 触发条件 |
|---|---|---|---|
| 全市场放量 | 25 | 新浪 spot 全市场 | 当日成交额 > 20日均×1.1 |
| 涨跌家数比 | 5 | 新浪 spot | 涨家/跌家 > 1.3 |
| 上涨广度 | 10 | 新浪 spot | 上涨占比 > 60% |
| ETF 放量 | 25 | 新浪 ETF 历史 | 板块/个基成交额 > 20日均×2 |
| 机构净买入 | 20 | 新浪龙虎榜 | 机构净买入 > 5亿 |
| 融资余额 | 15 | 上交所官方 | 融资余额近5日 +1% |

分级：≥75 多因子共振；≥60 部分因子触发；<60 仅局部异动。

北向资金因子已移除——2024年8月起日频净买额停止实时披露，公开接口无当日数据。

## ETF 监控结构

先按 4 大指数板块汇总（沪深300 / 中证500 / 科创50 / 红利），再列出每个板块的全部场内基金，每只显示：代码、全称、当日成交额、较前日、20日均额及倍数。

**数据口径（重要）**：ETF 当日成交额取新浪实时列表（当天准确值）；前日与20日均取历史接口（截至上一交易日，滞后1天属正常）。消息末尾标注数据截止日。历史接口普遍滞后一个交易日，实时值必须用 spot 类接口——这是关键经验，改动数据层时务必遵守。

## 生成的数据文件（脚本同目录，可安全删除重建）

- `.env` —— 钉钉凭证（含密钥，勿提交公开仓库）
- `amount_history.json` —— 每日全市场成交额累积（攒够20交易日后均线转真实值）
- `etf_universe.json` —— ETF 清单缓存（7天有效）
- `monitor.log` —— 运行日志（定时任务无控制台时排查用）

## 注意事项

- 首次运行 20 日均额用"上证×2"估算基准，连续跑满 20 个交易日后自动切换为真实历史均值，期间放量幅度可能偏高。
- 融资余额、龙虎榜数据滞后 1 个交易日是官方发布节奏，非 bug。
- 公开免费数据源各有滞后，消息内已标注数据截止日便于核对。
- 凭证已在对话中出现过的，建议去钉钉后台重置密钥并更新 `.env`。
