# 国家队资金监控（National Team Fund Monitor）

多因子 A 股大资金入场监控系统，自动推送到钉钉群。

**跨平台 · 自包含 · 不依赖券商客户端** —— 换电脑只需 Python 3.9+，脚本自动安装依赖。

## 能力

- 6 因子打分（总分100）：全市场放量25 / 涨跌家数比5 / 上涨广度10 / ETF放量25 / 机构净买入20 / 融资余额15
- ETF 监控：沪深300 / 中证500 / 科创50 / 红利 4 大板块汇总 + 全部场内基金明细（代码、全称、成交额、较前日、20日均）
- 钉钉加签推送，休市日自动跳过
- 数据源：akshare（新浪 + 上交所），免费公开，无需 miniQMT

## 快速开始

```bash
# 1. 配置钉钉凭证（二选一）
python scripts/fund_monitor.py --setup          # 交互式写入 .env
# 或设置环境变量 DINGTALK_WEBHOOK / DINGTALK_SECRET

# 2. 验证链路
python scripts/fund_monitor.py --test-dingtalk

# 3. 跑一次监控
python scripts/fund_monitor.py

# 调试（不推送）
python scripts/fund_monitor.py --no-push
```

首次运行会自动用清华源安装 akshare（约 3 分钟）。

## 安装为 WorkBuddy Skill

把整个仓库目录放到 `~/.workbuddy/skills/` 下即可（目录名保持 `national-team-fund-monitor`）。

## 定时运行

- Windows：任务计划程序，每交易日 15:30 执行 `python <路径>/scripts/fund_monitor.py`
- macOS/Linux：`30 15 * * 1-5 python /path/to/scripts/fund_monitor.py`

## 文件说明

| 文件 | 用途 |
|---|---|
| `SKILL.md` | WorkBuddy 技能定义与使用说明 |
| `scripts/fund_monitor.py` | 唯一核心脚本，全部逻辑在此 |
| `.gitignore` | 防止凭证/运行时数据被提交 |
| `.env` | 钉钉凭证（本地生成，勿提交） |
| `amount_history.json` | 成交额历史累积（攒够20日转真实均线） |
| `etf_universe.json` | ETF 清单缓存（7天） |
| `monitor.log` | 运行日志 |

## 免责声明

数据来自公开接口，存在滞后与口径差异，消息内已标注数据截止日。本工具仅作信息监控用途，不构成任何投资建议。
