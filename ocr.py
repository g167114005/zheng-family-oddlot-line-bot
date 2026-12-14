"""成交截圖 → 成交明細：地端 Ollama 視覺模型讀圖，程式逐筆檢核。"""
import base64, datetime as dt, json, re
import requests
import config, portfolio

SCHEMA = {
    'type': 'object',
    'properties': {
        'trade_date': {'type': 'string', 'description': 'YYYY-MM-DD；截圖沒有日期就空字串'},
        'trades': {'type': 'array', 'items': {'type': 'object', 'properties': {
            'code': {'type': 'string'}, 'name': {'type': 'string'},
            'action': {'type': 'string', 'enum': ['BUY', 'SELL']},
            'price': {'type': 'number'}, 'shares': {'type': 'integer'},
            'amount': {'type': ['number', 'null']}, 'fee': {'type': ['number', 'null']},
            'tax': {'type': ['number', 'null']}},
            'required': ['code', 'name', 'action', 'price', 'shares']}},
        'not_trade_screen': {'type': 'boolean', 'description': '這張圖不是成交回報／成交明細就填 true'},
    },
    'required': ['trades', 'not_trade_screen'],
}

PROMPT = """你是台股證券 App 截圖的資料擷取員。請只擷取「已成交」的零股或整股交易，輸出 JSON。
規則：
- 只取已成交（成交回報、成交明細、已成交）。委託中、未成交、已刪單、取消的不要取。部分成交只取成交股數。
- action：買進／現買／買 → BUY；賣出／現賣／賣 → SELL。
- code 是 4～6 碼股票代號（例 2330、00631L）；name 是中文股名。看不清楚的欄位不要猜，留空字串。
- price 是成交價（不是委託價）；shares 是成交股數（零股常小於 1000）。
- amount／fee／tax 截圖上有才填，沒有填 null。
- trade_date：截圖有成交日期就填 YYYY-MM-DD，沒有就空字串。
- 如果這張圖根本不是成交畫面（例如報價、K 線、聊天），not_trade_screen 填 true、trades 給空陣列。
只輸出 JSON。"""


def _models() -> list[str]:
    r = requests.get(f'{config.OLLAMA}/api/tags', timeout=10)
    r.raise_for_status()
    return [m['name'] for m in r.json().get('models', [])]


def _has_vision(name: str) -> bool:
    try:
        r = requests.post(f'{config.OLLAMA}/api/show', json={'model': name}, timeout=20)
        return 'vision' in (r.json().get('capabilities') or [])
    except Exception:
        return False


def pick_model() -> str:
    if config.OCR_MODEL:
        return config.OCR_MODEL
    names = _models()
    for want in config.OCR_PREFER:
        for n in names:
            if n == want or n.split(':')[0] == want.split(':')[0]:
                if _has_vision(n):
                    return n
    for n in names:
        if _has_vision(n):
            return n
    raise RuntimeError('Ollama 裡沒有看得懂圖片的模型；請執行：ollama pull qwen2.5vl:7b')


def read_image(img: bytes) -> dict:
    model = pick_model()
    t0 = dt.datetime.now()
    r = requests.post(f'{config.OLLAMA}/api/chat', timeout=300, json={
        'model': model, 'stream': False, 'format': SCHEMA,
        'options': {'temperature': 0, 'num_ctx': 8192},
        'messages': [{'role': 'user', 'content': PROMPT, 'images': [base64.b64encode(img).decode()]}]})
    r.raise_for_status()
    raw = r.json()['message']['content']
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r'\{.*\}', raw, re.S)
        data = json.loads(m.group(0)) if m else {'trades': [], 'not_trade_screen': True}
    out = check(data)
    out.update(model=model, seconds=round((dt.datetime.now() - t0).total_seconds(), 1), raw=raw)
    return out


def _num(x):
    try:
        return float(str(x).replace(',', ''))
    except (TypeError, ValueError):
        return None


def check(data: dict, today: str | None = None) -> dict:
    """逐筆檢核：代號／名稱對照標的池、價量為正、金額≈價×量、零股股數。問題寫進 warnings，不自動丟掉。"""
    uni = portfolio.universe()
    by_name = {v: k for k, v in uni.items()}
    today = today or dt.date.today().isoformat()
    d = (data.get('trade_date') or '').strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', d):
        d = today
    rows, warns = [], []
    if data.get('not_trade_screen'):
        warns.append('這張圖看起來不是成交畫面')
    for i, t in enumerate(data.get('trades') or [], 1):
        code = re.sub(r'\s', '', str(t.get('code') or '')).upper()
        name = str(t.get('name') or '').strip()
        if not code and name in by_name:
            code = by_name[name]
        if code in uni and name and name != uni[code]:
            warns.append(f'第 {i} 筆：截圖名稱「{name}」與代號 {code} 的「{uni[code]}」不同，已用代號為準')
        if code in uni:
            name = uni[code]
        elif code:
            warns.append(f'第 {i} 筆：{code} 不在標的池或歷史成交中，請確認代號')
        else:
            warns.append(f'第 {i} 筆：讀不到代號'); continue
        act = str(t.get('action') or '').upper()
        price, shares = _num(t.get('price')), _num(t.get('shares'))
        if act not in ('BUY', 'SELL') or not price or not shares or price <= 0 or shares <= 0:
            warns.append(f'第 {i} 筆 {name}（{code}）：買賣別／價格／股數讀不完整'); continue
        shares = int(round(shares))
        amt = _num(t.get('amount'))
        if amt and abs(amt - price * shares) > max(2, 0.005 * amt):
            warns.append(f'第 {i} 筆 {name}（{code}）：成交金額 {amt:,.0f} 與 價×量 {price * shares:,.0f} 不符')
        if shares >= 1000:
            warns.append(f'第 {i} 筆 {name}（{code}）：{shares} 股（≥1,000，是整股嗎？）')
        rows.append(portfolio.fill_costs({
            'trade_date': d, 'code': code, 'name': name, 'action': act, 'price': price, 'shares': shares,
            'amount': round(amt) if amt else None, 'fee': _num(t.get('fee')), 'tax': _num(t.get('tax'))}))
    if not rows and not warns:
        warns.append('沒有讀到任何已成交的交易')
    return {'trades': rows, 'warnings': warns}


def preview_text(res: dict) -> str:
    lines = [f"📷 辨識結果（{res.get('model', '')}，{res.get('seconds', '?')} 秒）"]
    for i, t in enumerate(res['trades'], 1):
        side = '買進' if t['action'] == 'BUY' else '賣出'
        lines.append(f"{i}. {t['trade_date'][5:]} {side} {t['name']}（{t['code']}）{t['shares']} 股 @ {t['price']:g}"
                     f"｜金額 {t['amount']:,}｜費 {t['fee']}" + (f"｜稅 {t['tax']}" if t['tax'] else ''))
    if res['warnings']:
        lines.append('\n⚠️ 請特別核對：')
        lines += [f'・{w}' for w in res['warnings']]
    if res['trades']:
        lines.append('\n正確請回「確認」；要改請回例如「修改 2330 股數 3」；不要寫入請回「取消」。')
    else:
        lines.append('\n沒有可寫入的成交。可以換一張「成交明細」畫面再傳一次。')
    return '\n'.join(lines)
