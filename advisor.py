"""快速建議：把截圖成交與 v6.8 最近一次輸出對照，產生 LINE 訊息。
數字全部由程式算；LLM（地端 Ollama）只寫「書籍觀點」段，不得新增數字。"""
import json, re
from pathlib import Path
import pandas as pd
import requests
import config, portfolio

OUT = lambda: config.ETF_BASE / 'output'
BOOK_FILES = sorted((config.HERE / 'knowledge').glob('*.md'))


def _latest(prefix: str, upto: str | None = None) -> tuple[pd.DataFrame | None, str]:
    """最新的 output/{prefix}_YYYYMMDD.csv（可限制 ≤ upto）。"""
    best = None
    for f in OUT().glob(f'{prefix}_*.csv'):
        m = re.search(r'(\d{8})', f.name)
        if m and (upto is None or m.group(1) <= upto.replace('-', '')):
            if best is None or m.group(1) > best[0]:
                best = (m.group(1), f)
    if best is None:
        return None, ''
    df = pd.read_csv(best[1], dtype=str, encoding='utf-8-sig')
    return df, f'{best[0][:4]}-{best[0][4:6]}-{best[0][6:]}'


def _f(x, d=None):
    try:
        v = float(str(x).replace('%', '').replace('+', '').replace(',', ''))
        return d if v != v else v                     # nan → 預設值
    except (TypeError, ValueError):
        return d


def _ok(x) -> bool:
    return x is not None and pd.notna(x)


def _pct(x) -> str:
    return f'{x:+.1%}' if _ok(x) else '—'


SELL_WORDS = ('停損', '停利', '出場', '賣')


def compare_plan(trades: list[dict]) -> tuple[list[str], str]:
    """今日成交 vs 昨晚 v6.8 的寶典最終建議（orders_book_final_{交易日}）。"""
    if not trades:
        return [], ''
    d = trades[0]['trade_date']
    plan, pdate = _latest('orders_book_final', d)
    lines = []
    if plan is None or pdate != d:
        return [f'（找不到 {d} 的 v6.8 建議檔，無法比對）'], pdate
    plan['code'] = plan['code'].str.strip()
    done = {(t['code'], t['action']) for t in trades}
    for r in plan.itertuples():
        side = '買' if r.action == 'BUY' else '賣'
        ok = (r.code, r.action) in done
        lines.append(f"{'✅' if ok else '⬜'} {side} {r.name}（{r.code}）{r.shares} 股" + ('' if ok else '　← 未執行'))
    planned = {(c, a) for c, a in zip(plan.code, plan.action)}
    for t in trades:
        if (t['code'], t['action']) not in planned:
            side = '買' if t['action'] == 'BUY' else '賣'
            tag = f"（{t['funding']}）" if t.get('funding') else ''
            lines.append(f"➕ {side} {t['name']}（{t['code']}）{t['shares']} 股　← 建議外交易{tag}")
    return lines, pdate


def holding_view() -> tuple[pd.DataFrame, str]:
    """目前持股（含剛寫入的成交）＋最近一次寶典判讀與模型預估。"""
    h = portfolio.holdings()
    book, bdate = _latest('book_read')
    pred = None
    f = OUT() / 'pred_log.csv'
    if f.exists():
        p = pd.read_csv(f, dtype=str, encoding='utf-8-sig')
        last = p['下單日'].max()
        pred = p[p['下單日'] == last].set_index('代號')
    if book is not None:
        book = book.set_index(book['代號'].str.strip())
    rows = []
    for r in h.itertuples():
        b = book.loc[r.code] if book is not None and r.code in book.index else None
        q = pred.loc[r.code] if pred is not None and r.code in pred.index else None
        close = _f(b['收盤']) if b is not None else None
        rows.append({
            'code': r.code, 'name': r.name, 'shares': r.shares, 'avg_cost': r.avg_cost, 'close': close,
            'ret': (close / r.avg_cost - 1) if close else None,
            'book': (b['寶典結論'] if b is not None else '（池外，無判讀）'),
            'why': (b['理由'] if b is not None else ''),
            'm1': _f(q['模型預估1日']) if q is not None else None,
            'm5': _f(q['模型預估5日']) if q is not None else None,
            'model_act': (q['模型動作'] if q is not None else ''),
        })
    return pd.DataFrame(rows), bdate


def addon_lines() -> list[str]:
    a, d = _latest('addon_book')
    if a is None:
        return []
    out = []
    for r in a.itertuples(index=False):
        amt, code, name, sh, px, ok = r[0], r[1], r[2], r[3], r[4], r[7]
        if amt in ('5000', '10000'):
            out.append(f'・{int(amt):,} 元：{name}（{code}）{sh} 股 @ {px}　{ok}')
    return out


# ----------------------------------------------------------------------------- LLM：書籍觀點
def book_opinion(facts: dict) -> str:
    kb = '\n\n'.join(f.read_text(encoding='utf-8') for f in BOOK_FILES)
    prompt = (
        '你是鄭醫師家庭零股帳戶的投資紀律教練。下面是「書籍規則」與「今天的事實」（JSON）。\n'
        '請用繁體中文寫 3～5 點「書籍觀點」，每點一行、以「・」開頭、30 字內，並在句尾括號註明依據哪本書。\n'
        '嚴格規定：不可寫出任何數字（股數、價格、報酬、日期都不要寫）、不可新增事實中沒有的股票、'
        '不可保證獲利；股票一律寫「名稱（代號）」。\n\n'
        f'【書籍規則】\n{kb}\n\n【今天的事實】\n{json.dumps(facts, ensure_ascii=False)}')
    try:
        r = requests.post(f'{config.OLLAMA}/api/chat', timeout=180, json={
            'model': config.LLM_MODEL, 'stream': False, 'options': {'temperature': 0.2},
            'messages': [{'role': 'user', 'content': prompt}]})
        r.raise_for_status()
        txt = r.json()['message']['content']
        txt = re.sub(r'<think>.*?</think>', '', txt, flags=re.S).strip()
        keep = [l.strip() for l in txt.splitlines() if l.strip().startswith('・')]
        # 防呆：觀點裡出現代號以外的數字就整行拿掉（數字只能來自表格）
        keep = [l for l in keep if not re.search(r'\d', re.sub(r'（\d{4,6}[A-Z]?）', '', l))]
        if keep:
            return '\n'.join(keep[:5])
    except Exception:
        pass
    return rule_opinion(facts)


def rule_opinion(facts: dict) -> str:
    """LLM 失敗時的規則版觀點。"""
    out = []
    if facts.get('寶典建議賣'):
        out.append('・寶典判停損／停利的持股，照規則出場，不攤平（飆股上校寶典）')
    if facts.get('未執行'):
        out.append('・有建議未執行，明天先確認原因再決定是否補做（納瓦爾：說得出理由才做）')
    if facts.get('建議外交易'):
        out.append('・建議外的交易要記下理由，事後用預估紀錄檢驗（納瓦爾：可否證）')
    out.append('・沒有符合條件的標的時，不交易也是選項（納瓦爾寶典）')
    out.append('・加碼用另外入金，並和 0050 定期定額比較（財富階梯）')
    return '\n'.join(out[:5])


# ----------------------------------------------------------------------------- 盤中提醒
def data_date() -> str:
    """最近一次 v6.8 判讀所用的收盤資料日（pred_log 的「資料日」）。"""
    f = OUT() / 'pred_log.csv'
    if f.exists():
        p = pd.read_csv(f, dtype=str, encoding='utf-8-sig')
        return p.loc[p['下單日'] == p['下單日'].max(), '資料日'].iloc[0]
    return ''


def intraday_note() -> str:
    """台股盤中（週一～五 09:00–13:30）回覆時加註：判讀依據是前一交易日收盤，不建議盤中照做。"""
    import datetime as dt
    now = dt.datetime.now()
    if now.weekday() < 5 and dt.time(9, 0) <= now.time() <= dt.time(13, 30):
        d = data_date()
        return (f'⚠️ 現在是盤中（{now:%H:%M}）：以下判讀依據的是 {d or "前一交易日"} 收盤資料，'
                f'不反映今天盤中的價格與量，不建議依此盤中下單；收盤後背景完整 v6.8 跑完再參考。')
    return ''


# ----------------------------------------------------------------------------- 組訊息
def quick_advice(trades: list[dict]) -> str:
    cmp_lines, pdate = compare_plan(trades)
    hv, bdate = holding_view()
    sell = hv[hv.book.apply(lambda s: any(w in s for w in SELL_WORDS))] if len(hv) else hv
    keep = hv[~hv.index.isin(sell.index)] if len(hv) else hv
    msg = [f'📊 快速建議（v6.8 最近一次判讀：{bdate or "無"}）']
    if intraday_note():
        msg.insert(0, intraday_note() + '\n')
    if cmp_lines:
        import funding
        msg += [f'\n【① 今日成交 vs {pdate} 建議】'] + cmp_lines + funding.summary(trades)
    msg.append(f'\n【② 目前持股 {len(hv)} 檔】')

    def line(r):
        return (f"{r['name']}（{r['code']}）{r['shares']} 股｜成本 {r['avg_cost']:.1f}"
                + (f"｜收 {r['close']:g}｜{_pct(r['ret'])}" if _ok(r['close']) else '')
                + f"\n　寶典：{r['book']}" + (f"（{r['why']}）" if r['why'] else '')
                + (f"｜模型 1日 {_pct(r['m1'])}、5日 {_pct(r['m5'])}" if _ok(r['m5']) else ''))
    if len(sell):
        msg.append('🔴 寶典建議出場：')
        msg += [line(r) for _, r in sell.iterrows()]
    if len(keep):
        msg.append('🟢 續抱／觀察：')
        msg += [line(r) for _, r in keep.iterrows()]
    ad = addon_lines()
    if ad:
        msg += ['\n【③ 加碼參考（另外入金）】'] + ad
    facts = {
        '持股': [f"{r['name']}（{r['code']}）寶典{r['book']}" for _, r in hv.iterrows()],
        '寶典建議賣': [f"{r['name']}（{r['code']}）" for _, r in sell.iterrows()],
        '未執行': [l for l in cmp_lines if '未執行' in l],
        '建議外交易': [l for l in cmp_lines if '建議外' in l],
    }
    msg += ['\n【④ 書籍觀點】', book_opinion(facts)]
    msg += ['', config.DISCLAIMER]
    return '\n'.join(msg)


def holdings_text() -> str:
    hv, bdate = holding_view()
    if hv.empty:
        return '目前沒有持股。'
    lines = [f'📁 目前持股 {len(hv)} 檔（寶典判讀：{bdate}）']
    if intraday_note():
        lines.insert(0, intraday_note() + '\n')
    for _, r in hv.iterrows():
        lines.append(f"・{r['name']}（{r['code']}）{r['shares']} 股｜成本 {r['avg_cost']:.1f}"
                     + (f"｜{_pct(r['ret'])}" if _ok(r['ret']) else '') + f"｜寶典 {r['book']}")
    return '\n'.join(lines)


def latest_plan_text() -> str:
    plan, d = _latest('orders_book_final')
    s, sd = _latest('suggestions')
    if plan is None:
        return '還沒有 v6.8 建議檔。'
    lines = [f'📝 v6.8 最近一次建議（下單日 {d}，寶典最終版）']
    if intraday_note():
        lines.insert(0, intraday_note() + '\n')
    if plan.empty:
        lines.append('・不交易')
    for r in plan.itertuples():
        side = '🔴 賣' if r.action == 'SELL' else '🟢 買'
        lines.append(f'{side} {r.name}（{r.code}）{r.shares} 股 @ {r.price}｜{r.source}')
    if s is not None and len(s):
        lines.append(f'\n模型理由（suggestions_{sd.replace("-", "")}）：')
        lines += [f'・{r.name}（{r.code}）：{r.reason}' for r in s.itertuples()][:12]
    ad = addon_lines()
    if ad:
        lines += ['\n加碼參考（另外入金）：'] + ad
    lines.append(config.DISCLAIMER)
    return '\n'.join(lines)
