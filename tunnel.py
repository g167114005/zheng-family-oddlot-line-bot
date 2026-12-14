"""開免帳號的公開通道，把網址自動設成 LINE webhook。
先用 Cloudflare quick tunnel（trycloudflare）；被限流（429）或失敗就重試，仍不行改用 localhost.run（Windows 內建 ssh）。
網址每次啟動都會變，所以每次都由這支程式重設；視窗關掉通道就斷。"""
import re, shutil, subprocess, sys, time
from pathlib import Path
import requests
import config, line_api

LOG = config.LOGS / 'tunnel.log'


def log(msg: str) -> None:
    print(msg, flush=True)
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {msg}\n')


def find_cloudflared() -> str | None:
    for c in (shutil.which('cloudflared'), config.HERE / 'bin' / 'cloudflared.exe',
              Path(r'C:\Program Files (x86)\cloudflared\cloudflared.exe'), Path(r'C:\Program Files\cloudflared\cloudflared.exe')):
        if c and Path(c).exists():
            return str(c)
    return None


PROVIDERS = []
cf = find_cloudflared()
if cf:
    PROVIDERS.append(('cloudflare', [cf, 'tunnel', '--no-autoupdate', '--url', f'http://127.0.0.1:{config.PORT}'],
                      r'https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com'))
ssh = shutil.which('ssh')
if ssh:
    PROVIDERS.append(('localhost.run', [ssh, '-T', '-o', 'StrictHostKeyChecking=accept-new', '-o', 'ServerAliveInterval=30',
                                        '-R', f'80:127.0.0.1:{config.PORT}', 'nokey@localhost.run'],
                      r'(?:https://)?([a-z0-9-]+\.lhr\.life)'))   # -T：不開終端畫面，網址才會以一般文字印出


def _watchdog(p, get_url) -> None:
    """每 2 分鐘從外面打一次自己的公開網址；連續 3 次失敗（例如筆電睡眠喚醒後臨時通道已失效）就結束通道，讓主迴圈換新網址。"""
    import threading

    def loop():
        bad = 0
        while p.poll() is None:
            time.sleep(120)
            url = get_url()
            if not url:
                continue
            try:
                ok = requests.get(url + '/health', timeout=15).ok
            except Exception:
                ok = False
            bad = 0 if ok else bad + 1
            if bad >= 3:
                log('公開網址連不到（可能睡眠後通道失效），重開通道')
                p.terminate()
                return
    threading.Thread(target=loop, daemon=True).start()


def run(name: str, cmd: list[str], pat: str) -> bool:
    """開通道；拿到網址就設 webhook 並持續保持。回傳 True＝曾經成功連上（之後斷線）。"""
    log(f'啟動通道：{name}')
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         text=True, encoding='utf-8', errors='replace')
    url = None
    dead = 0
    _watchdog(p, lambda: url)
    with open(config.LOGS / f'{name.replace(".", "_")}.log', 'a', encoding='utf-8') as raw:
        for line in p.stdout:
            print(line, end='')
            raw.write(line); raw.flush()
            if 'Tunnel not found' in line:                  # 臨時通道被回收：不要一直重試舊的，直接換新
                dead += 1
                if dead >= 3:
                    log('臨時通道已失效（Tunnel not found），重開通道')
                    p.terminate()
            m = re.search(pat, line)
            if m and not url:
                url = ('https://' + m.group(1)) if m.groups() else m.group(0)
                for k in range(8):                            # 新網址 DNS 生效前 LINE 會回 Invalid URL，重試最多約 2 分鐘
                    time.sleep(15)
                    msg = line_api.set_webhook(url + '/callback')
                    log(msg)
                    if '失敗' not in msg:
                        break
                (config.DATA / 'tunnel_url.txt').write_text(url, encoding='utf-8')
    p.wait()
    log(f'{name} 結束（代碼 {p.returncode}）')
    return url is not None


def main() -> None:
    for _ in range(30):                                       # 等主程式起來
        try:
            if requests.get(f'http://127.0.0.1:{config.PORT}/health', timeout=2).ok:
                break
        except Exception:
            time.sleep(1)
    else:
        sys.exit('主程式沒有啟動（/health 無回應）')
    if not PROVIDERS:
        sys.exit('找不到 cloudflared 也找不到 ssh')
    fails = 0
    while True:                                               # 斷線自動重連；連續失敗就換下一個通道
        name, cmd, pat = PROVIDERS[min(fails // 3, len(PROVIDERS) - 1)]
        ok = run(name, cmd, pat)
        fails = 0 if ok else fails + 1
        wait = 10 if ok else min(60, 15 * (fails % 3 + 1))
        log(f'{wait} 秒後重連（連續失敗 {fails} 次）')
        time.sleep(wait)


if __name__ == '__main__':
    main()
