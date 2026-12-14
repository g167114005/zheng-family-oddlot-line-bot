"""離線測試（不連 LINE、不寫入 trades）：python tests/test_offline.py
1. 截圖結果檢核（假資料：名稱不符、缺代號、金額不符、整股、非成交畫面）
2. 手續費／稅算法與既有 trades 檔一致
3. 持股重建
4. 快速建議產生（含地端 LLM 觀點；LLM 不在就用規則版）
5. tests/samples/ 裡的真實截圖逐張辨識（有放才跑）"""
import sys, time, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config, ocr, portfolio, advisor, funding, tempfile

ok = fail = 0


def t(name, cond, info=''):
    global ok, fail
    ok, fail = ok + bool(cond), fail + (not cond)
    print(f"{'✅' if cond else '❌'} {name}" + (f'  {info}' if info else ''))


print(f'資料夾：{config.ETF_BASE}\n')
uni = portfolio.universe()
t('讀到標的池＋歷史成交名稱', len(uni) >= 100, f'{len(uni)} 檔')

# 1 檢核
code, name = next(iter(uni.items()))
r = ocr.check({'trade_date': '2026-12-11', 'not_trade_screen': False, 'trades': [
    {'code': code, 'name': '錯的名字', 'action': 'BUY', 'price': 100, 'shares': 3, 'amount': 300},
    {'code': '', 'name': name, 'action': 'SELL', 'price': 50, 'shares': 2, 'amount': 999},
    {'code': '9999', 'name': '不存在', 'action': 'BUY', 'price': 10, 'shares': 1000},
    {'code': code, 'name': name, 'action': 'BUY', 'price': 0, 'shares': 1}]})
t('名稱不符→以代號為準', r['trades'][0]['name'] == name)
t('缺代號→用名稱補', r['trades'][1]['code'] == code)
t('金額不符要警告', any('不符' in w for w in r['warnings']))
t('不在池內要警告', any('9999' in w for w in r['warnings']))
t('整股要警告', any('整股' in w for w in r['warnings']))
t('價格 0 不寫入', len(r['trades']) == 3)
r2 = ocr.check({'not_trade_screen': True, 'trades': []})
t('非成交畫面要警告', any('不是成交' in w for w in r2['warnings']))

# 2 費用
c = portfolio.fill_costs({'trade_date': '2026-11-19', 'code': '1815', 'name': '富喬', 'action': 'SELL',
                          'price': 114.5, 'shares': 33, 'amount': None, 'fee': None, 'tax': None})
t('賣出費稅與 trades_20261119 一致', (c['amount'], c['fee'], c['tax'], c['net_paid']) == (3778, 5, 11, 3762), str(c))
c = portfolio.fill_costs({'trade_date': '2026-12-02', 'code': '2377', 'name': '微星', 'action': 'BUY',
                          'price': 129, 'shares': 14, 'amount': None, 'fee': None, 'tax': None})
t('買進費用與 trades_20261202 一致', (c['amount'], c['fee'], c['net_paid']) == (1806, 2, 1808), str(c))

# 3 持股
h = portfolio.holdings()
t('持股重建', len(h) > 0, f'{len(h)} 檔：' + '、'.join(f'{a}({b})' for a, b in zip(h.name, h.code)))
book, bd = advisor._latest('book_read')
if book is not None:
    bk = book[book['身分'].fillna('').str.contains('持股')].set_index('代號')
    diff = []
    for r in h.itertuples():
        if r.code in bk.index:
            c = advisor._f(bk.loc[r.code, '成本'])
            if c and abs(r.avg_cost / c - 1) > 0.01:
                diff.append(f'{r.name}({r.code}) 我方 {r.avg_cost:.1f} vs v6.8 {c:.1f}')
    t(f'持股成本與 v6.8（book_read_{bd}）一致（誤差 ≤1%）', not diff, '；'.join(diff))

# 4 快速建議（用最近一次寶典最終建議當作「今天照做」，再加一筆建議外交易）
plan, d = advisor._latest('orders_book_final')
fake = [portfolio.fill_costs({'trade_date': d, 'code': r.code.strip(), 'name': r.name, 'action': r.action,
                              'price': float(r.price), 'shares': int(r.shares), 'amount': None, 'fee': None, 'tax': None})
        for r in plan.head(max(len(plan) - 1, 0)).itertuples()]
t0 = time.time()
txt = advisor.quick_advice(fake)
t('快速建議產生', '【② 目前持股' in txt and '書籍觀點' in txt, f'{time.time() - t0:.0f} 秒、{len(txt)} 字')
t('含免責聲明', config.DISCLAIMER in txt)
t('最後一筆標成未執行', len(plan) == 0 or '未執行' in txt)
print('\n----- 快速建議全文 -----\n' + txt + '\n------------------------')

# 4b 資金來源（加碼入金／帳上現金）——寫到暫存檔，不動真的 trades/
plan, pd_ = advisor._latest('orders_book_final')
if plan is not None:
    d = pd_
    buys = [{'trade_date': d, 'code': '2330', 'name': '台積電', 'action': 'BUY', 'price': 2025.0, 'shares': 1,
             'amount': 2025, 'fee': 2, 'tax': 0, 'net_paid': 2027},
            {'trade_date': d, 'code': '2454', 'name': '聯發科', 'action': 'BUY', 'price': 3595.0, 'shares': 1,
             'amount': 3595, 'fee': 5, 'tax': 0, 'net_paid': 3600}]
    planned = funding.planned_buys(d)
    ask = funding.need_ask(buys)
    t('建議外買進會被挑出來問', len(ask) == len([b for b in buys if b['code'] not in planned]), f'{len(ask)} 筆')
    t('問句含名稱（代號）與應付', '台積電（2330）' in funding.question(buys) and '2,027' in funding.question(buys))
    t('回「加碼」→全部入金', set(funding.parse('加碼', buys).values()) == {funding.ADDON})
    t('回「現金」→全部現金', set(funding.parse('現金', buys).values()) == {funding.CASH})
    c = funding.parse('加碼 2454', buys)
    t('回「加碼 2454」→只有 2454 入金', c == {'2330': funding.CASH, '2454': funding.ADDON})
    t('看不懂的回覆回 None', funding.parse('好喔', buys) is None and funding.parse('加碼 9999', buys) is None)
    tmp = Path(tempfile.mkdtemp()) / 'funding_log.csv'
    real = funding.LOG
    funding.LOG = lambda: tmp
    funding.apply(buys, c)
    n1 = funding.record(buys, '測試'); n2 = funding.record(buys, '測試')
    t('資金紀錄寫入且不重複', n1 == 2 and n2 == 0)
    t('累計加碼入金只算入金', funding.total_addon() == 3600)
    s_ = '\n'.join(funding.summary(buys))
    t('摘要列出入金與現金', '加碼入金 3,600' in s_ and '帳上現金 2,027' in s_)
    cmp_, _ = advisor.compare_plan(buys)
    t('對照表標出資金來源', any('（加碼入金）' in x for x in cmp_) or bool(planned & {'2454'}))
    funding.LOG = real

# 5 真實截圖
samples = sorted(p for p in (Path(__file__).parent / 'samples').glob('*') if p.suffix.lower() in ('.png', '.jpg', '.jpeg'))
for p in samples:
    res = ocr.read_image(p.read_bytes())
    exp = p.with_suffix('.json')
    info = f"{len(res['trades'])} 筆、{res['seconds']} 秒、{res['model']}"
    if exp.exists():
        want = json.loads(exp.read_text(encoding='utf-8'))
        got = [(x['code'], x['action'], x['price'], x['shares']) for x in res['trades']]
        need = [(x['code'], x['action'], x['price'], x['shares']) for x in want]
        t(f'截圖 {p.name} 與標準答案一致', sorted(got) == sorted(need), info)
    else:
        t(f'截圖 {p.name} 有讀到成交', len(res['trades']) > 0, info)
    print(ocr.preview_text(res) + '\n')

print(f'\n共 {ok + fail} 項：通過 {ok}、失敗 {fail}')
sys.exit(1 if fail else 0)
