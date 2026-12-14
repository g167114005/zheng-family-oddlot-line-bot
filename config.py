"""設定：全部可用環境變數或同資料夾 .env 覆寫。"""
import os
from pathlib import Path

VERSION = '1.2'
HERE = Path(__file__).resolve().parent


def _load_env(path: Path) -> None:
    """讀 KEY=VALUE；容忍記事本常見狀況：值被貼到下一行（KEY= 後面空白，下一行才是值）。"""
    if not path.exists():
        return
    lines = [l.strip() for l in path.read_text(encoding='utf-8-sig').splitlines()]
    lines = [l for l in lines if l and not l.startswith('#')]
    for i, line in enumerate(lines):
        if '=' not in line:
            continue
        k, v = line.split('=', 1)
        v = v.strip().strip('"').strip("'")
        if not v and i + 1 < len(lines) and '=' not in lines[i + 1].rstrip('='):
            v = lines[i + 1]
        if v:
            os.environ.setdefault(k.strip(), v)


for _name in ('.env', '.env.txt'):          # 記事本另存時常自動加 .txt
    _load_env(HERE / _name)

LINE_SECRET = os.environ.get('LINE_CHANNEL_SECRET', '')
LINE_TOKEN = os.environ.get('LINE_CHANNEL_ACCESS_TOKEN', '')
JOIN_CODE = os.environ.get('JOIN_CODE', '')
PORT = int(os.environ.get('BOT_PORT', '8765'))

# 資料：與 v6.8 同一個資料夾（兩人共用同一個零股帳戶）
ETF_BASE = Path(os.environ.get('ETF_BASE', r'G:\我的雲端硬碟\ETF_Agent'))
ETF_LOCAL = Path(os.environ.get('ETF_LOCAL', str(HERE.parent)))          # Downloads\ETF_local
NOTEBOOK = ETF_LOCAL / os.environ.get('ETF_NOTEBOOK', 'etf_agent_local_v6.8.ipynb')
PYTHON = os.environ.get('ETF_PYTHON', str(Path.home() / 'etf_venv' / 'Scripts' / 'python.exe'))

# 地端模型（Ollama）
OLLAMA = os.environ.get('OLLAMA_URL', 'http://localhost:11434').rstrip('/')
OCR_MODEL = os.environ.get('OCR_MODEL', '')            # 空白 = 自動挑有 vision 能力的模型
OCR_PREFER = ['qwen2.5vl:7b', 'gemma4', 'qwen3-vl', 'llama3.2-vision']
LLM_MODEL = os.environ.get('LLM_MODEL', 'gpt-oss:20b')

# 費用（玉山證券；與 trades 檔既有算法一致：無條件捨去，最低 1 元）
FEE_RATE, TAX_RATE, FEE_MIN = 0.001425, 0.003, 1

DATA = HERE / 'data'
LOGS = HERE / 'logs'
for p in (DATA, LOGS, DATA / 'images'):
    p.mkdir(parents=True, exist_ok=True)
USERS_FILE = DATA / 'users.json'
PENDING_TTL_MIN = 30          # 待確認成交保留 30 分鐘
DISCLAIMER = '※ 本建議由個人研究模型產生，非投資建議。是否下單一律由人決定（保留人工介入，可不照建議、也可做建議外交易），盈虧由使用者自負。'
