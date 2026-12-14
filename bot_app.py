"""零股 LINE 助理：Flask webhook 主程式。規則見 CLAUDE.md。
啟動：python bot_app.py（通常由 start_line_bot.bat 呼叫）。"""
import datetime as dt, json, logging, re, threading, traceback
from flask import Flask, request, abort
import config, line_api, ocr, portfolio, advisor, full_run, funding

app = Flask(__name__)
logging.basicConfig(filename=config.LOGS / f'bot_{dt.date.today():%Y%m%d}.log', level=logging.INFO,
                    format='%(asctime)s %(levelname)s %(message)s', encoding='utf-8')
log = logging.getLogger('bot')
PENDING_FILE = config.DATA / 'pending.json'
SEEN: set[str] = set()
HELP = ('🤖 零股 LINE 助理 指令\n'
        '・傳成交截圖 → 辨識後給你核對\n'
        '・確認／取消 → 寫入或丟棄待確認成交\n'
        '・修改 2330 股數 3（或 價格 / 買賣）\n'
        '・建議外的買進會問：加碼（另外入金）／現金\n'
        '・持股　・建議　・完整　・狀態　・說明')


# ----------------------------------------------------------------------------- 待確認佇列（存檔，重開機器人不會遺失）
def _load() -> dict:
    if not PENDING_FILE.exists():
        return {}
    d = json.loads(PENDING_FILE.read_text(encoding='utf-8'))
    for v in d.values():
        v['created'] = dt.datetime.fromisoformat(v['created'])
    return d


def _save() -> None:
    PENDING_FILE.write_text(json.dumps({k: {**v, 'created': v['created'].isoformat()} for k, v in PENDING.items()},
                                       ensure_ascii=False, indent=1), encoding='utf-8')


def pend_pop(uid: str):
    v = PENDING.pop(uid, None); _save(); return v


PENDING: dict[str, dict] = _load()


# ----------------------------------------------------------------------------- 使用者白名單
def users() -> dict:
    return json.loads(config.USERS_FILE.read_text(encoding='utf-8')) if config.USERS_FILE.exists() else {}


def add_user(uid: str) -> str:
    u = users()
    name = line_api.profile(uid).get('displayName', '')
    u[uid] = {'name': name, 'joined': f'{dt.datetime.now():%Y-%m-%d %H:%M}'}
    config.USERS_FILE.write_text(json.dumps(u, ensure_ascii=False, indent=1), encoding='utf-8')
    return name


def notify_all(text: str) -> None:
    for uid in users():
        try:
            line_api.push(uid, text)
        except Exception as e:
            log.warning('push %s 失敗：%s', uid[-6:], e)


def who(uid: str) -> str:
    return users().get(uid, {}).get('name') or uid[-6:]


# ----------------------------------------------------------------------------- 事件處理
def on_image(uid: str, token: str, mid: str) -> None:
    line_api.reply(token, '📷 收到截圖，地端模型辨識中（約 20–60 秒）…')
    line_api.loading(uid, 60)
    img = line_api.content(mid)
    f = config.DATA / 'images' / f'{dt.datetime.now():%Y%m%d_%H%M%S}_{uid[-6:]}.jpg'
    f.write_bytes(img)
    res = ocr.read_image(img)
    log.info('OCR %s %s 筆 警告 %s 筆 %ss %s', who(uid), len(res['trades']), len(res['warnings']), res['seconds'], res['model'])
    (config.LOGS / f'{f.stem}_ocr.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    if res['trades']:
        PENDING[uid] = {'trades': res['trades'], 'created': dt.datetime.now(), 'image': f.name}
        _save()
    line_api.push(uid, ocr.preview_text(res))


def on_confirm(uid: str, token: str) -> None:
    p = PENDING.get(uid)
    if not p or dt.datetime.now() - p['created'] > dt.timedelta(minutes=config.PENDING_TTL_MIN):
        pend_pop(uid)
        line_api.reply(token, '沒有待確認的成交（或已超過 30 分鐘），請重新傳截圖。')
        return
    ask = [t for t in funding.need_ask(p['trades']) if not t.get('funding')]
    if ask:                                           # 建議外的買進：先問資金來源，答完才寫入
        p['ask_funding'] = True
        p['created'] = dt.datetime.now()
        _save()
        line_api.reply(token, funding.question(ask))
        return
    commit(uid, token, pend_pop(uid))


def on_funding(uid: str, token: str, text: str) -> bool:
    """回答「加碼／現金」；看得懂就寫入並回 True。"""
    p = PENDING.get(uid)
    if not p or not p.get('ask_funding'):
        return False
    ask = [t for t in funding.need_ask(p['trades']) if not t.get('funding')]
    choice = funding.parse(text, ask)
    if choice is None:
        return False
    funding.apply(p['trades'], choice)
    log.info('資金來源 %s %s', who(uid), choice)
    commit(uid, token, pend_pop(uid))
    return True


def commit(uid: str, token: str, p: dict) -> None:
    files, n, dup = portfolio.write_trades(p['trades'])
    nf = funding.record(p['trades'], who(uid))
    line_api.reply(token, f"💾 已寫入 {n} 筆" + (f"（{dup} 筆重複未寫）" if dup else '')
                   + f"：{'、'.join(x.name for x in files)}"
                   + (f"\n💰 資金來源已記錄 {nf} 筆（funding_log.csv）" if nf else '')
                   + "\n快速建議計算中…")
    line_api.loading(uid, 60)
    log.info('寫入 %s %s 筆 重複 %s 資金紀錄 %s', who(uid), n, dup, nf)
    text = advisor.quick_advice(p['trades'])
    head = f'（{who(uid)} 上傳的 {p["trades"][0]["trade_date"]} 成交）\n'
    msg = full_run.start(notify_all)          # 盤中排入的會延到晚上，用今天收盤產生夜間更正版
    log.info('full_run: %s', msg)
    notify_all(head + text + '\n\n⏳ ' + msg)


def on_edit(uid: str, token: str, text: str) -> None:
    p = PENDING.get(uid)
    m = re.match(r'修改\s*(\w+)\s*(股數|價格|買賣)\s*(\S+)', text)
    if not p or not m:
        line_api.reply(token, '格式：修改 2330 股數 3（欄位：股數／價格／買賣）；要先有待確認的成交。')
        return
    code, field, val = m.groups()
    hit = [t for t in p['trades'] if t['code'] == code.upper()]
    if not hit:
        line_api.reply(token, f'待確認的成交裡沒有 {code}。')
        return
    for t in hit:
        if field == '股數':
            t['shares'] = int(val)
        elif field == '價格':
            t['price'] = float(val)
        else:
            t['action'] = 'BUY' if val in ('買', '買進', 'BUY') else 'SELL'
        t.update(portfolio.fill_costs({**t, 'amount': None, 'fee': None, 'tax': None}))
    p.pop('ask_funding', None)
    _save()
    line_api.reply(token, ocr.preview_text({'trades': p['trades'], 'warnings': [], 'model': '已修改', 'seconds': '-'}))


def on_text(uid: str, token: str, text: str) -> None:
    t = text.strip()
    if t in ('確認', 'OK', 'ok'):
        return on_confirm(uid, token)
    if on_funding(uid, token, t):
        return
    if t == '取消':
        pend_pop(uid)
        return line_api.reply(token, '已取消，沒有寫入任何成交。')
    if t.startswith('修改'):
        return on_edit(uid, token, t)
    if t == '持股':
        return line_api.reply(token, advisor.holdings_text())
    if t == '建議':
        return line_api.reply(token, advisor.latest_plan_text())
    if t == '完整':
        return line_api.reply(token, full_run.start(notify_all))
    if t == '狀態':
        try:
            vm = ocr.pick_model()
        except Exception as e:
            vm = f'無（{e}）'
        return line_api.reply(token, f'🟢 機器人 v{config.VERSION} 運作中\n看圖模型：{vm}\n文字模型：{config.LLM_MODEL}\n'
                              f'{full_run.status_text()}\n使用者：{"、".join(v["name"] for v in users().values())}\n'
                              f'{line_api.quota()}')
    return line_api.reply(token, HELP)


def handle(ev: dict) -> None:
    src = ev.get('source', {})
    uid, token = src.get('userId', ''), ev.get('replyToken', '')
    if src.get('type') != 'user' or not uid:
        return
    try:
        if ev['type'] == 'follow':
            return line_api.reply(token, '你好！這是鄭家零股助理。請先傳「加入 邀請碼」完成加入。')
        if ev['type'] != 'message':
            return
        msg = ev['message']
        if uid not in users():
            if msg['type'] == 'text' and config.JOIN_CODE and msg['text'].strip() == f'加入 {config.JOIN_CODE}':
                name = add_user(uid)
                log.info('新使用者加入：%s', name)
                return line_api.reply(token, f'✅ {name} 已加入。\n\n{HELP}')
            return line_api.reply(token, '尚未加入。請傳「加入 邀請碼」。')
        if msg['type'] == 'image':
            return on_image(uid, token, msg['id'])
        if msg['type'] == 'text':
            return on_text(uid, token, msg['text'])
        line_api.reply(token, HELP)
    except Exception as e:
        log.error('處理失敗：%s\n%s', e, traceback.format_exc())
        try:
            line_api.push(uid, f'⚠️ 處理時發生錯誤：{type(e).__name__}: {str(e)[:150]}')
        except Exception:
            pass


@app.post('/callback')
def callback():
    body = request.get_data()
    if not line_api.verify(body, request.headers.get('X-Line-Signature', '')):
        abort(400)
    for ev in json.loads(body).get('events', []):
        eid = ev.get('webhookEventId', '')
        if eid and eid in SEEN:                                            # 開啟重送後可能收到重複事件
            continue
        SEEN.add(eid)
        if ev.get('deliveryContext', {}).get('isRedelivery'):
            log.info('收到 LINE 重送的事件 %s', eid)
        threading.Thread(target=handle, args=(ev,), daemon=True).start()   # 先回 200，避免 LINE 逾時
    return 'OK'


@app.get('/health')
def health():
    return {'ok': True, 'version': config.VERSION, 'users': len(users()), 'full_run': full_run.STATE['status']}


if __name__ == '__main__':
    missing = [k for k in ('LINE_CHANNEL_SECRET', 'LINE_CHANNEL_ACCESS_TOKEN', 'JOIN_CODE')
               if not getattr(config, {'LINE_CHANNEL_SECRET': 'LINE_SECRET', 'LINE_CHANNEL_ACCESS_TOKEN': 'LINE_TOKEN',
                                       'JOIN_CODE': 'JOIN_CODE'}[k])]
    if missing:
        raise SystemExit(f'.env 缺少：{", ".join(missing)}')
    r = full_run.resume(notify_all)
    if r:
        log.info(r); print(r)
    print(f'零股 LINE 助理 v{config.VERSION}｜資料 {config.ETF_BASE}｜http://127.0.0.1:{config.PORT}/health')
    app.run(host='127.0.0.1', port=config.PORT, threaded=True)
