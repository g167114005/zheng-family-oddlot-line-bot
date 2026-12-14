"""LINE Messaging API 最小用戶端（只用 requests，避免 SDK 版本差異）。"""
import base64, hashlib, hmac, json
import requests
import config

API = 'https://api.line.me/v2/bot'
DATA_API = 'https://api-data.line.me/v2/bot'


def _h() -> dict:
    return {'Authorization': f'Bearer {config.LINE_TOKEN}', 'Content-Type': 'application/json'}


def verify(body: bytes, signature: str) -> bool:
    mac = hmac.new(config.LINE_SECRET.encode(), body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(mac).decode(), signature or '')


def _split(text: str, n: int = 4800) -> list[str]:
    """LINE 單則上限 5,000 字；依行切開。"""
    out, cur = [], ''
    for line in text.split('\n'):
        if len(cur) + len(line) + 1 > n:
            out.append(cur); cur = ''
        cur += line + '\n'
    if cur.strip():
        out.append(cur)
    return [t.rstrip() for t in out][:5]          # 一次最多 5 則


def _msgs(texts) -> list[dict]:
    if isinstance(texts, str):
        texts = [texts]
    parts = [p for t in texts for p in _split(t)]
    return [{'type': 'text', 'text': p} for p in parts[:5]]


def reply(token: str, texts) -> None:
    r = requests.post(f'{API}/message/reply', headers=_h(), timeout=20,
                      data=json.dumps({'replyToken': token, 'messages': _msgs(texts)}))
    if r.status_code >= 300:
        raise RuntimeError(f'reply {r.status_code}: {r.text[:200]}')


def push(user_id: str, texts) -> None:
    r = requests.post(f'{API}/message/push', headers=_h(), timeout=20,
                      data=json.dumps({'to': user_id, 'messages': _msgs(texts)}))
    if r.status_code >= 300:
        raise RuntimeError(f'push {r.status_code}: {r.text[:200]}')


def loading(user_id: str, seconds: int = 60) -> None:
    """聊天室顯示「輸入中」動畫（最長 60 秒），讓使用者知道機器人在處理。"""
    try:
        requests.post(f'{API}/chat/loading/start', headers=_h(), timeout=10,
                      data=json.dumps({'chatId': user_id, 'loadingSeconds': max(5, min(60, seconds // 5 * 5))}))
    except Exception:
        pass


def content(message_id: str) -> bytes:
    r = requests.get(f'{DATA_API}/message/{message_id}/content', timeout=60,
                     headers={'Authorization': f'Bearer {config.LINE_TOKEN}'})
    r.raise_for_status()
    return r.content


def profile(user_id: str) -> dict:
    r = requests.get(f'{API}/profile/{user_id}', headers=_h(), timeout=10)
    return r.json() if r.ok else {}


def set_webhook(url: str) -> str:
    r = requests.put(f'{API}/channel/webhook/endpoint', headers=_h(), timeout=20,
                     data=json.dumps({'endpoint': url}))
    if r.status_code >= 300:
        return f'設定 webhook 失敗 {r.status_code}: {r.text[:200]}'
    t = requests.post(f'{API}/channel/webhook/test', headers=_h(), timeout=30, data=json.dumps({'endpoint': url}))
    return f'webhook 已設為 {url}；LINE 測試結果：{t.json() if t.ok else t.text[:200]}'


def quota() -> str:
    try:
        q = requests.get(f'{API}/message/quota', headers=_h(), timeout=10).json()
        u = requests.get(f'{API}/message/quota/consumption', headers=_h(), timeout=10).json()
        return f"本月推播 {u.get('totalUsage', '?')}／{q.get('value', '不限')} 則"
    except Exception as e:
        return f'讀不到推播額度：{e}'
