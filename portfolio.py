"""持股重建與成交寫入（與 v6.8 的 trades/trades_YYYYMMDD.csv 格式相同）。"""
import csv, math
from pathlib import Path
import pandas as pd
import config

COLS = ['trade_date', 'code', 'name', 'action', 'price', 'shares', 'amount', 'fee', 'tax', 'net_paid']


def universe() -> dict:
    """代號 → 名稱：標的池＋所有歷史成交（池外例外持股也認得）。"""
    names = {}
    f = config.ETF_BASE / 'config' / 'universe.csv'
    if f.exists():
        u = pd.read_csv(f, dtype=str, encoding='utf-8-sig')
        c = 'code' if 'code' in u.columns else u.columns[0]
        n = 'name' if 'name' in u.columns else u.columns[1]
        names.update(dict(zip(u[c].str.strip(), u[n].str.strip())))
    t = all_trades()
    if len(t):
        names.update(dict(zip(t.code, t.name)))
    return names


def all_trades() -> pd.DataFrame:
    files = sorted((config.ETF_BASE / 'trades').glob('trades_*.csv'))
    dfs = [pd.read_csv(f, dtype={'code': str}, encoding='utf-8-sig') for f in files]
    dfs = [d for d in dfs if len(d)]
    if not dfs:
        return pd.DataFrame(columns=COLS)
    df = pd.concat(dfs, ignore_index=True)
    df['code'] = df['code'].str.strip()
    # 舊檔有「2026/10/13」格式，統一成 YYYY-MM-DD 再排序，否則會排到最後、成本算錯
    df['trade_date'] = pd.to_datetime(df['trade_date'].astype(str).str.replace('/', '-')).dt.strftime('%Y-%m-%d')
    return df.sort_values('trade_date', kind='stable')


def holdings(extra: list[dict] | None = None) -> pd.DataFrame:
    """平均成本法重建持股；extra = 尚未寫檔的成交（預覽用）。"""
    df = all_trades()
    if extra:
        df = pd.concat([df, pd.DataFrame(extra)], ignore_index=True)
    pos = {}
    for r in df.itertuples():
        p = pos.setdefault(r.code, {'code': r.code, 'name': r.name, 'shares': 0, 'cost': 0.0, 'entry_date': r.trade_date})
        if str(r.action).upper() == 'BUY':
            if p['shares'] == 0:
                p['entry_date'] = r.trade_date
            p['shares'] += int(r.shares)
            p['cost'] += float(r.net_paid)
        else:
            if p['shares'] > 0:
                p['cost'] *= max(p['shares'] - int(r.shares), 0) / p['shares']
            p['shares'] -= int(r.shares)
    rows = [{**p, 'avg_cost': p['cost'] / p['shares']} for p in pos.values() if p['shares'] > 0]
    return pd.DataFrame(rows, columns=['code', 'name', 'shares', 'avg_cost', 'entry_date'])


def fill_costs(t: dict) -> dict:
    """依股價×股數補 amount／fee／tax／net_paid（截圖上有就以截圖為準）。"""
    amt = t.get('amount') or round(float(t['price']) * int(t['shares']))
    fee = t.get('fee')
    if fee in (None, ''):
        fee = max(config.FEE_MIN, math.floor(amt * config.FEE_RATE))
    tax = t.get('tax')
    if tax in (None, ''):
        tax = math.floor(amt * config.TAX_RATE) if t['action'] == 'SELL' else 0
    net = amt + fee if t['action'] == 'BUY' else amt - fee - tax
    return {**t, 'amount': int(amt), 'fee': int(fee), 'tax': int(tax), 'net_paid': int(net)}


def write_trades(rows: list[dict]) -> tuple[list[Path], int, int]:
    """寫入（或附加到）trades_YYYYMMDD.csv；完全相同的列視為重複、不再寫。回傳 (檔案, 寫入筆數, 重複筆數)。"""
    written, dup, files = 0, 0, []
    by_date = {}
    for r in rows:
        by_date.setdefault(r['trade_date'], []).append(r)
    for d, rs in by_date.items():
        f = config.ETF_BASE / 'trades' / f"trades_{d.replace('-', '')}.csv"
        old = []
        if f.exists():
            with open(f, encoding='utf-8-sig', newline='') as fh:
                old = list(csv.DictReader(fh))
        key = lambda x: (str(x['code']).strip(), str(x['action']).upper(), f"{float(x['price']):.2f}", int(float(x['shares'])))
        seen = {key(o) for o in old}
        new = []
        for r in rs:
            if key(r) in seen:
                dup += 1
            else:
                new.append(r); seen.add(key(r))
        with open(f, 'w', encoding='utf-8-sig', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=COLS)
            w.writeheader()
            for o in old + new:
                o = {k: o.get(k, '') for k in COLS}
                o['price'] = f"{float(o['price']):.2f}"
                w.writerow(o)
        written += len(new)
        files.append(f)
    return files, written, dup


def label(code: str, name: str = '') -> str:
    return f'{name or universe().get(code, "")}（{code}）'
