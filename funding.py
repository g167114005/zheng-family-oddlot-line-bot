"""加碼（另外入金）vs 帳上現金：建議外的買進，寫入前先問使用者資金來源（v1.2）。
紀錄另存 trades/funding_log.csv（不改 v6.8 的 trades_YYYYMMDD.csv 格式；檔名不符 trades_*.csv，v6.8 不會誤讀）。"""
import csv, datetime as dt, re
import config

LOG = lambda: config.ETF_BASE / 'trades' / 'funding_log.csv'
COLS = ['trade_date', 'code', 'name', 'shares', 'net_paid', 'funding', 'in_addon_book', 'by', 'logged_at']
ADDON, CASH = '加碼入金', '帳上現金'


def planned_buys(d: str) -> set[str]:
    """當天 v6.8 寶典最終建議裡的「買」代號（照建議買的不用問）。"""
    import advisor
    plan, pdate = advisor._latest('orders_book_final', d)
    if plan is None or pdate != d:
        return set()
    return {c.strip() for c, a in zip(plan['code'], plan['action']) if a == 'BUY'}


def addon_codes() -> set[str]:
    """最近一次 addon_book 的加碼標的（5,000／10,000 版）。"""
    import advisor
    a, _ = advisor._latest('addon_book')
    if a is None:
        return set()
    return {str(r[1]).strip() for r in a.itertuples(index=False) if str(r[0]) in ('5000', '10000')}


def need_ask(trades: list[dict]) -> list[dict]:
    """要問資金來源的成交：建議外的買進。"""
    if not trades:
        return []
    plan = planned_buys(trades[0]['trade_date'])
    return [t for t in trades if t['action'] == 'BUY' and t['code'] not in plan]


def question(ask: list[dict]) -> str:
    ad = addon_codes()
    lines = [f'💰 這 {len(ask)} 筆買進不在今天的 v6.8 建議裡，資金來源是？']
    for t in ask:
        tag = '（在模型加碼清單內）' if t['code'] in ad else ''
        lines.append(f"・{t['name']}（{t['code']}）{t['shares']} 股，應付 {t['net_paid']:,} 元{tag}")
    lines += ['', '回「加碼」＝全部是另外入金',
              '回「現金」＝全部用帳上現金',
              f"回「加碼 {ask[0]['code']}」＝只有這幾檔是入金，其餘算現金",
              '（回「取消」則不寫入）']
    return '\n'.join(lines)


def parse(text: str, ask: list[dict]) -> dict[str, str] | None:
    """把回覆轉成 {代號: 加碼入金/帳上現金}；看不懂回 None。"""
    t = text.strip()
    codes = [x['code'] for x in ask]
    if t in ('加碼', '是', '入金', '加碼入金'):
        return {c: ADDON for c in codes}
    if t in ('現金', '否', '不是', '帳上現金'):
        return {c: CASH for c in codes}
    m = re.match(r'(加碼|入金)\s+(.+)', t)
    if m:
        pick = set(re.findall(r'\d{4,6}[A-Z]?', m.group(2).upper()))
        if pick and pick <= set(codes):
            return {c: (ADDON if c in pick else CASH) for c in codes}
    return None


def apply(trades: list[dict], choice: dict[str, str]) -> None:
    for t in trades:
        if t['code'] in choice and t['action'] == 'BUY':
            t['funding'] = choice[t['code']]


def record(trades: list[dict], by: str) -> int:
    """把有標資金來源的買進記到 funding_log.csv（同日同檔同股數同金額不重複記）。"""
    rows = [t for t in trades if t.get('funding')]
    if not rows:
        return 0
    f = LOG()
    old = []
    if f.exists():
        with open(f, encoding='utf-8-sig', newline='') as fh:
            old = list(csv.DictReader(fh))
    key = lambda x: (x['trade_date'], str(x['code']), int(float(x['shares'])), int(float(x['net_paid'])))
    seen = {key(o) for o in old}
    ad = addon_codes()
    now = f'{dt.datetime.now():%Y-%m-%d %H:%M}'
    new = [{'trade_date': t['trade_date'], 'code': t['code'], 'name': t['name'], 'shares': t['shares'],
            'net_paid': t['net_paid'], 'funding': t['funding'], 'in_addon_book': 'Y' if t['code'] in ad else 'N',
            'by': by, 'logged_at': now} for t in rows if key(t) not in seen]
    with open(f, 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        for o in old + new:
            w.writerow({k: o.get(k, '') for k in COLS})
    return len(new)


def total_addon() -> int:
    f = LOG()
    if not f.exists():
        return 0
    with open(f, encoding='utf-8-sig', newline='') as fh:
        return sum(int(float(r['net_paid'])) for r in csv.DictReader(fh) if r['funding'] == ADDON)


def summary(trades: list[dict]) -> list[str]:
    now = sum(int(t['net_paid']) for t in trades if t.get('funding') == ADDON)
    cash = sum(int(t['net_paid']) for t in trades if t.get('funding') == CASH)
    if not now and not cash:
        return []
    out = []
    if now:
        out.append(f'💰 本次加碼入金 {now:,} 元；累計加碼入金 {total_addon():,} 元')
    if cash:
        out.append(f'💵 本次動用帳上現金 {cash:,} 元')
    return out
