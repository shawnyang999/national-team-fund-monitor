# -*- coding: utf-8 -*-
"""
国家队资金监控 - 多因子A股大资金入场监控 + 钉钉机器人预警

跨平台、自包含：
- 依赖 akshare 自动检测/安装（清华源），无需 miniQMT/xtquant
- 凭证从环境变量 DINGTALK_WEBHOOK / DINGTALK_SECRET 读取
- 所有数据文件放在脚本同目录，不硬编码任何绝对路径

用法：
  python fund_monitor.py                  # 运行一次完整监控并推送钉钉
  python fund_monitor.py --test-dingtalk  # 只发一条测试消息
  python fund_monitor.py --no-push        # 只打印，不推送（调试用）
  python fund_monitor.py --setup          # 交互式写入凭证到 .env 文件
"""
import os
import sys
import json
import time
import hmac
import base64
import hashlib
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, '.env')
LOG_FILE = os.path.join(BASE_DIR, 'monitor.log')
HISTORY_FILE = os.path.join(BASE_DIR, 'amount_history.json')
ETF_UNIVERSE_FILE = os.path.join(BASE_DIR, 'etf_universe.json')
MA_WINDOW = 20


# ---------------- 依赖自举 ----------------

def _ensure_dependency():
    try:
        import akshare  # noqa
        return akshare
    except ImportError:
        print('[依赖] 未检测到 akshare，正在安装（清华源）...')
        try:
            subprocess.check_call([
                sys.executable, '-m', 'pip', 'install', 'akshare',
                '-i', 'https://pypi.tuna.tsinghua.edu.cn/simple',
                '--timeout', '60', '--retries', '3',
            ])
        except Exception as e:
            print('[依赖] 自动安装失败：{}'.format(e))
            print('[依赖] 请手动执行：{} -m pip install akshare'.format(sys.executable))
            sys.exit(1)
        import akshare
        return akshare


ak = _ensure_dependency()


# ---------------- 凭证加载 ----------------

def _load_env_file():
    """从脚本同目录的 .env 加载凭证（跨平台，不依赖 python-dotenv）。"""
    if not os.path.exists(ENV_FILE):
        return {}
    result = {}
    try:
        with open(ENV_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                result[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return result


_file_env = _load_env_file()
WEBHOOK = os.environ.get('DINGTALK_WEBHOOK') or _file_env.get('DINGTALK_WEBHOOK', '').strip()
SECRET = os.environ.get('DINGTALK_SECRET') or _file_env.get('DINGTALK_SECRET', '').strip()


def setup_credentials():
    """交互式写入凭证到 .env（本地文件，不进代码）。"""
    print('钉钉机器人配置（在钉钉群 -> 智能群助手 -> 添加自定义机器人获取）')
    print('安全设置若选「关键词」，请填「资金监控」；若选「加签」，会拿到 SEC 开头的密钥。')
    hook = input('Webhook 地址：').strip()
    sec = input('加签密钥（没开加签直接回车）：').strip()
    with open(ENV_FILE, 'w', encoding='utf-8') as f:
        f.write('# 国家队资金监控 - 钉钉凭证（请勿提交到公开仓库）\n')
        f.write('DINGTALK_WEBHOOK={}\n'.format(hook))
        f.write('DINGTALK_SECRET={}\n'.format(sec))
    print('已保存到 {}'.format(ENV_FILE))


# ---------------- 日志 ----------------

def _log(msg):
    line = '[{}] {}'.format(datetime.now().strftime('%Y-%m-%d %H:%M:%S'), msg)
    print(line)
    try:
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


# ---------------- 钉钉推送 ----------------

def _build_dingtalk_url():
    if not WEBHOOK:
        return None
    url = WEBHOOK
    if SECRET:
        timestamp = str(round(time.time() * 1000))
        string_to_sign = '{}\n{}'.format(timestamp, SECRET)
        hmac_code = hmac.new(
            SECRET.encode('utf-8'), string_to_sign.encode('utf-8'),
            digestmod=hashlib.sha256,
        ).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
        sep = '&' if '?' in url else '?'
        url = '{}{}timestamp={}&sign={}'.format(url, sep, timestamp, sign)
    return url


def send_dingtalk(msg):
    url = _build_dingtalk_url()
    if not url:
        _log('[钉钉] 未配置凭证，跳过推送（运行 --setup 配置）')
        return False
    payload = {'msgtype': 'text', 'text': {'content': msg}}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode('utf-8'))
        if result.get('errcode') == 0:
            _log('[钉钉] 推送成功')
            return True
        _log('[钉钉] 推送失败：{}'.format(result))
        return False
    except Exception as e:
        _log('[钉钉] 推送异常：{}'.format(e))
        return False


# ---------------- 因子配置 ----------------

ETF_SECTORS = {
    '沪深300ETF': r'^沪深300ETF',
    '中证500ETF': r'^中证500ETF',
    '科创50ETF': r'^科创50ETF',
    '红利ETF': r'^红利ETF',
}
WEIGHT = {
    'market_amount': 25,
    'rise_fall_ratio': 5,
    'etf_volume': 25,
    'inst_buy': 20,
    'margin_balance': 15,
    'breadth': 10,
}
INDEX_SYMBOL = 'sh000001'


# ---------------- 历史累积 ----------------

def _load_history():
    if not os.path.exists(HISTORY_FILE):
        return {}
    try:
        with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def _save_history(history):
    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


# ---------------- 因子1/2/6：全市场成交额、涨跌家数、广度 ----------------

def get_market_data():
    return ak.stock_zh_a_spot_sina()


def get_total_amount(spot):
    return float(spot['成交额'].sum())


def get_breadth(spot):
    chg = spot['涨跌幅'].dropna()
    rise = int((chg > 0).sum())
    fall = int((chg < 0).sum())
    ratio = 99.0 if fall == 0 else round(rise / fall, 2)
    breadth = rise / len(chg) if len(chg) else 0
    return ratio, breadth


# ---------------- 因子3：ETF板块 + 全部场内基金 ----------------

def _build_etf_universe():
    """ETF清单缓存：4大板块 -> 全部场内基金（代码+全称），7天有效。"""
    if os.path.exists(ETF_UNIVERSE_FILE):
        try:
            if time.time() - os.path.getmtime(ETF_UNIVERSE_FILE) < 7 * 86400:
                with open(ETF_UNIVERSE_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception:
            pass

    spot = ak.fund_etf_category_sina(symbol='ETF基金')
    name_map = {}
    try:
        names = ak.fund_name_em()[['基金代码', '基金简称']]
        name_map = dict(zip(names['基金代码'].astype(str), names['基金简称']))
    except Exception as e:
        _log('[ETF] 全称映射获取失败，用新浪名称代替：{}'.format(type(e).__name__))

    result = {}
    for sector, pattern in ETF_SECTORS.items():
        sub = spot[spot['名称'].str.contains(pattern, na=False, regex=True)]
        items = []
        for _, r in sub.iterrows():
            sina_code = str(r['代码'])
            code = sina_code[2:]
            full = name_map.get(code, str(r['名称']))
            items.append({
                'code': code, 'sina_code': sina_code,
                'short': str(r['名称']), 'full': full,
            })
        result[sector] = items

    with open(ETF_UNIVERSE_FILE, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    _log('[ETF] 清单已更新：{}'.format(
        ', '.join('{}={}只'.format(k, len(v)) for k, v in result.items())
    ))
    return result


def check_etf_volume():
    """
    当日成交额取实时列表（今天准确值）；前日/20日均取历史接口（截至上一交易日）。
    返回 (是否触发, 板块汇总, 明细行, 数据日期说明)
    """
    universe = _build_etf_universe()
    try:
        etf_spot = ak.fund_etf_category_sina(symbol='ETF基金')
        spot_amt = dict(zip(etf_spot['代码'].astype(str), etf_spot['成交额'].astype(float)))
    except Exception as e:
        _log('[ETF] 实时列表获取失败，改用历史值：{}'.format(type(e).__name__))
        spot_amt = {}

    sector_summary = []
    detail_lines = []
    triggered = False
    hist_dates = set()

    for sector, items in universe.items():
        sector_total = sector_prev = sector_ma20 = 0.0
        valid_cnt = 0
        for item in items:
            try:
                df = ak.fund_etf_hist_sina(symbol=item['sina_code'])
                if df is None or len(df) < 5:
                    detail_lines.append('{} {}：数据不足'.format(item['code'], item['full']))
                    continue
                amount = df['amount'].tail(21)
                hist_dates.add(str(df['date'].iloc[-1]))
                prev = float(amount.iloc[-1])
                ma20 = float(amount.tail(20).mean())

                if item['sina_code'] in spot_amt and spot_amt[item['sina_code']] > 0:
                    latest = spot_amt[item['sina_code']]
                    src = ''
                else:
                    latest = prev
                    src = '(实时缺失,用前日)'

                sector_total += latest
                sector_prev += prev
                sector_ma20 += ma20
                valid_cnt += 1

                chg_amt = (latest - prev) / 1e8
                chg_pct = (latest / prev - 1) * 100 if prev else 0
                times = latest / ma20 if ma20 else 0
                line = '{} {} | 当日{:.2f}亿{} | 较前日{:+.2f}亿({:+.1f}%) | 均{:.2f}亿×{:.2f}'.format(
                    item['code'], item['full'], latest / 1e8, src,
                    chg_amt, chg_pct, ma20 / 1e8, times,
                )
                if latest > 2 * ma20:
                    line += ' 【放量2倍】'
                    triggered = True
                if len(amount) >= 3 and latest > prev > float(amount.iloc[-3]):
                    line += ' 【连2日增】'
                    triggered = True
                detail_lines.append(line)
            except Exception as e:
                detail_lines.append('{} {}：取数失败 {}'.format(
                    item['code'], item['full'], type(e).__name__,
                ))

        if valid_cnt:
            s_chg = (sector_total / sector_prev - 1) * 100 if sector_prev else 0
            s_times = sector_total / sector_ma20 if sector_ma20 else 0
            sector_summary.append(
                '{}（{}只）：当日合计{:.2f}亿 | 较前日{:+.1f}% | 20日均{:.2f}亿×{:.2f}'.format(
                    sector, valid_cnt, sector_total / 1e8, s_chg,
                    sector_ma20 / 1e8, s_times,
                )
            )
            if sector_total > 2 * sector_ma20:
                triggered = True

    hist_date = max(hist_dates) if hist_dates else '未知'
    date_note = 'ETF当日成交额=实时值；前日/20日均截止{}'.format(hist_date)
    return triggered, sector_summary, detail_lines, date_note


# ---------------- 因子4：龙虎榜机构净买入 ----------------

def get_inst_buy():
    try:
        df = ak.stock_lhb_jgmx_sina()
        if df is None or len(df) == 0:
            return 0, '机构数据为空，0分'
        latest_date = df['交易日期'].max()
        day = df[df['交易日期'] == latest_date].copy()
        net = day['机构席位买入额'].sum() - day['机构席位卖出额'].sum()
        return net, '机构净买入{:.0f}万（{}，{}只）'.format(net, latest_date, len(day))
    except Exception as e:
        return 0, '机构取数失败 {}，0分'.format(type(e).__name__)


# ---------------- 因子5：融资余额 ----------------

def get_margin_trend():
    try:
        end = datetime.now().strftime('%Y%m%d')
        start = datetime.now().replace(day=1).strftime('%Y%m%d')
        df = ak.stock_margin_sse(start_date=start, end_date=end)
        if df is None or len(df) < 6:
            return 0, '融资数据不足，0分'
        df = df.sort_values('信用交易日期')
        series = df['融资余额'].tail(6).tolist()
        chg = (series[-1] / series[0] - 1) * 100 if series[0] else 0
        return chg, '融资余额{:.0f}亿，近5日{:+.2f}%'.format(series[-1] / 1e8, chg)
    except Exception as e:
        return 0, '融资取数失败 {}，0分'.format(type(e).__name__)


# ---------------- 主逻辑 ----------------

def run_monitor(push=True):
    spot = get_market_data()
    if spot is None or len(spot) == 0:
        _log('行情数据为空，跳过')
        return 0
    total_amt = get_total_amount(spot)
    if total_amt <= 0:
        _log('全市场成交额为0，疑似休市，跳过')
        return 0
    if datetime.now().weekday() >= 5:
        _log('周末休市，跳过')
        return 0

    today = datetime.now().strftime('%Y%m%d')
    factor_detail = []
    total_score = 0

    history = _load_history()
    history[today] = total_amt
    if len(history) > MA_WINDOW:
        for k in sorted(history.keys())[:-MA_WINDOW]:
            del history[k]
    _save_history(history)
    values = [history[k] for k in sorted(history.keys())]
    if len(values) >= MA_WINDOW:
        amt_ma20 = sum(values[-MA_WINDOW:]) / MA_WINDOW
        basis = '真实历史({}日)'.format(len(values))
    else:
        try:
            idx = ak.stock_zh_a_hist_sina(symbol=INDEX_SYMBOL)
            amt_ma20 = float(idx['amount'].tail(MA_WINDOW).mean()) * 2.0
            basis = '估算基准(上证×2，已累积{}日)'.format(len(values))
        except Exception:
            amt_ma20 = sum(values) / len(values)
            basis = '累积中({}日)'.format(len(values))

    _log('当日全市场成交：{:.2f} 亿'.format(total_amt / 1e8))
    _log('20日均成交：{:.2f} 亿（{}）'.format(amt_ma20 / 1e8, basis))

    if total_amt > 1.1 * amt_ma20:
        total_score += WEIGHT['market_amount']
        factor_detail.append('✅ 全市场放量：{}分'.format(WEIGHT['market_amount']))
    else:
        factor_detail.append('❌ 全市场未放量：0分')

    rise_ratio, breadth = get_breadth(spot)
    _log('涨跌家数比：{}'.format(rise_ratio))
    if rise_ratio > 1.3:
        total_score += WEIGHT['rise_fall_ratio']
        factor_detail.append('✅ 涨跌家数比>1.3：{}分'.format(WEIGHT['rise_fall_ratio']))
    else:
        factor_detail.append('❌ 涨跌家数比≤1.3：0分')
    if breadth > 0.6:
        total_score += WEIGHT['breadth']
        factor_detail.append('✅ 上涨占比{:.0%}>60%：{}分'.format(breadth, WEIGHT['breadth']))
    else:
        factor_detail.append('❌ 上涨占比{:.0%}≤60%：0分'.format(breadth))

    etf_triggered, etf_summary, etf_detail, etf_date_note = check_etf_volume()
    if etf_triggered:
        total_score += WEIGHT['etf_volume']
        factor_detail.append('✅ ETF放量触发：{}分'.format(WEIGHT['etf_volume']))
    else:
        factor_detail.append('❌ ETF无明显放量：0分')

    inst_net, inst_detail = get_inst_buy()
    if inst_net > 50000:
        total_score += WEIGHT['inst_buy']
        factor_detail.append('✅ 机构大额净买入：{}分'.format(WEIGHT['inst_buy']))
    else:
        factor_detail.append('⚪ 机构：{}，0分'.format(inst_detail))

    margin_chg, margin_detail = get_margin_trend()
    if margin_chg > 1.0:
        total_score += WEIGHT['margin_balance']
        factor_detail.append('✅ 融资余额抬升：{}分'.format(WEIGHT['margin_balance']))
    else:
        factor_detail.append('⚪ 融资：{}，0分'.format(margin_detail))

    _log('当前总分：{}'.format(total_score))

    msg = '\n'.join([
        '【多因子资金监控】{}'.format(today),
        '当日成交：{:.2f}亿 | 20日均：{:.2f}亿'.format(total_amt / 1e8, amt_ma20 / 1e8),
        '涨跌比：{} | 上涨占比：{:.0%}'.format(rise_ratio, breadth),
        '总分：{}'.format(total_score),
        '', '各因子：',
    ] + factor_detail + [
        '', '===== ETF板块汇总 =====',
    ] + etf_summary + [
        '', '===== 各板块场内基金明细 =====',
    ] + etf_detail + [
        '',
        '数据说明：' + etf_date_note,
        '结论：' + ('多因子共振，疑似大资金入场' if total_score >= 75
                   else '部分因子触发，继续跟踪' if total_score >= 60
                   else '仅局部异动，暂不判定大资金入场'),
        '注：北向日频数据已停止披露，该因子移除；20分已分配给机构与广度。',
    ])

    _log(msg)
    if push:
        send_dingtalk(msg)
    else:
        print('[调试] --no-push 已指定，未推送钉钉')
    return total_score


if __name__ == '__main__':
    try:
        if '--setup' in sys.argv:
            setup_credentials()
        elif '--test-dingtalk' in sys.argv:
            send_dingtalk('【资金监控预警】钉钉连通性测试\n看到这条说明配置成功。')
        else:
            run_monitor(push='--no-push' not in sys.argv)
    except Exception as e:
        _log('运行异常：{}'.format(e))
        sys.exit(1)
