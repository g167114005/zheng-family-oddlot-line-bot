"""背景完整 v6.8：等 GPU 閒置 → 執行 notebook（與 15_run_logged_v6.8.bat 相同設定）→ 推播摘要。
盤中（週一～五 09:00–13:30）排入的，延到當晚 EVENING_HOUR 點以後才跑，用「今天收盤」產生夜間更正版（v1.1）。"""
import datetime as dt, json, os, subprocess, threading, time
import config

EVENING_HOUR = 17                      # 收盤資料（Yahoo／證交所）17:00 後已齊（使用者指定）
STATE = {'status': '閒置', 'since': None, 'last_ok': None, 'last_msg': '', 'not_before': None}
_lock = threading.Lock()
SCHED = config.DATA / 'full_run_schedule.json'      # 夜間重跑排程存檔：機器人重開後自動接回（v1.2）


def is_intraday(now: dt.datetime | None = None) -> bool:
    now = now or dt.datetime.now()
    return now.weekday() < 5 and dt.time(9, 0) <= now.time() <= dt.time(13, 30)


def _env() -> dict:
    e = dict(os.environ)
    e.update({'MPLBACKEND': 'Agg', 'ETF_BASE_TEST': '', 'ETF_V67_PRODUCTION': '1', 'PYTHONIOENCODING': 'utf-8'})
    return e


def _run(notify, evening: bool, wait_gpu: bool = True) -> None:
    tools = config.ETF_LOCAL / 'v67_tools'
    log = open(config.LOGS / f'full_run_{dt.datetime.now():%Y%m%d_%H%M}.log', 'a', encoding='utf-8')  # 附加模式：子程序與本程式交錯寫不會互蓋
    try:
        nb = STATE.get('not_before')
        while nb and dt.datetime.now() < nb:                 # 盤中排入：等到晚上
            STATE.update(status=f'等待 {nb:%H:%M}（用今天收盤重跑）')
            time.sleep(60)
        if wait_gpu:                                         # 自動排程才等；手動 run_full_now 不等（使用者指定，v1.2）
            STATE.update(status='等待 GPU 閒置', since=dt.datetime.now())
            subprocess.run([config.PYTHON, str(tools / 'wait_gpu_idle.py')], cwd=config.ETF_LOCAL,
                           stdout=log, stderr=subprocess.STDOUT, env=_env())
        for k in range(1, 4):                                # 智慧型應用程式控制偶爾會擋 torch 的 DLL（WinError 4551，
            STATE.update(status=f'執行 v6.8 中（第 {k} 次）', since=dt.datetime.now())   # 雲端信譽查詢逾時），重試即可
            log.flush(); pos = os.path.getsize(log.name)
            p = subprocess.run([config.PYTHON, str(tools / 'run_logged_v67.py'), str(config.NOTEBOOK)],
                               cwd=config.ETF_LOCAL, stdout=log, stderr=subprocess.STDOUT, env=_env())
            log.flush()
            with open(log.name, 'rb') as fh:
                fh.seek(pos); out = fh.read().decode('utf-8', 'replace')
            if p.returncode == 0 or 'WinError 4551' not in out:
                break
            log.write(f'\n⚠️ 第 {k} 次被 Windows 應用程式控制擋下（WinError 4551），2 分鐘後重試\n'); log.flush()
            time.sleep(120)
        if p.returncode == 0:
            import advisor
            STATE.update(last_ok=dt.datetime.now(), last_msg='完成')
            head = (f'🌙 夜間更正版（依 {advisor.data_date()} 收盤重新判讀，取代今天盤中的快速建議）'
                    if evening else '✅ 完整 v6.8 已跑完。')
            notify(head + '\n\n' + advisor.latest_plan_text())
        else:
            STATE['last_msg'] = f'失敗（代碼 {p.returncode}）'
            notify(f'⚠️ 完整 v6.8 執行失敗（代碼 {p.returncode}），詳見 {log.name}；快速建議仍可參考。')
    except Exception as e:
        STATE['last_msg'] = f'錯誤：{e}'
        notify(f'⚠️ 完整 v6.8 無法啟動：{e}')
    finally:
        log.close()
        STATE.update(status='閒置', since=None, not_before=None)
        SCHED.unlink(missing_ok=True)                        # 跑完（或手動 run_full_now 跑完）就清掉排程
        _lock.release()


def start(notify) -> str:
    """notify(text) 會推播給所有白名單使用者。已在排程中就不重複排。"""
    if not _lock.acquire(blocking=False):
        return f"完整 v6.8 已在排程中（{STATE['status']}）。"
    evening = is_intraday()
    if evening:
        STATE['not_before'] = dt.datetime.now().replace(hour=EVENING_HOUR, minute=0, second=0, microsecond=0)
        SCHED.write_text(json.dumps({'not_before': STATE['not_before'].isoformat()}), encoding='utf-8')
    threading.Thread(target=_run, args=(notify, evening), daemon=True).start()
    if evening:
        return (f'🌙 現在是盤中，今晚 {EVENING_HOUR}:00 後會用「今天收盤」重跑完整 v6.8（約 1–2 小時），'
                '夜間更正版會再傳給你們兩位。')
    return '已排入完整 v6.8：先等 GPU 閒置，再執行約 1–2 小時，跑完推播。'


def resume(notify) -> str:
    """機器人啟動時呼叫：有未完成的夜間排程（24 小時內）就接回。"""
    if not SCHED.exists():
        return ''
    nb = dt.datetime.fromisoformat(json.loads(SCHED.read_text(encoding='utf-8'))['not_before'])
    if dt.datetime.now() - nb > dt.timedelta(hours=24) or not _lock.acquire(blocking=False):
        SCHED.unlink(missing_ok=True)
        return ''
    STATE['not_before'] = nb
    threading.Thread(target=_run, args=(notify, True), daemon=True).start()
    return f'接回夜間排程（{nb:%m/%d %H:%M} 後執行）'


def status_text() -> str:
    s = STATE
    t = f"背景 v6.8：{s['status']}" + (f"（自 {s['since']:%m/%d %H:%M}）" if s['since'] else '')
    if s['last_ok']:
        t += f"\n上次完成：{s['last_ok']:%m/%d %H:%M}"
    if s['last_msg'] and s['last_msg'] != '完成':
        t += f"\n上次結果：{s['last_msg']}"
    return t
