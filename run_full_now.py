"""手動立刻跑完整 v6.8（收盤後用；不需要通道，推播是主動送出）。
跑完把「夜間更正版」推給所有白名單使用者。用法：雙擊 run_full_now.bat"""
import datetime as dt, sys
import full_run, bot_app, advisor

if full_run.is_intraday():
    sys.exit('現在是盤中（09:00–13:30），請收盤後再跑。')
print(f'{dt.datetime.now():%H:%M} 開始：直接執行 v6.8（手動不等 GPU 閒置）（約 1–2 小時）。這個視窗不要關。')
full_run._lock.acquire()
full_run._run(bot_app.notify_all, evening=True, wait_gpu=False)
print(f'{dt.datetime.now():%H:%M} 結束：{full_run.STATE["last_msg"]}；資料日 {advisor.data_date()}')
