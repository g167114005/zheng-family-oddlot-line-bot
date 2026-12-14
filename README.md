# 鄭家零股助理（LINE × 地端 AI）

政大「生成式AI：文字與圖像生成的原理與實務」期末專題｜北醫 G167114005 鄭為遠

在 LINE 傳一張券商成交截圖 → 家中電腦（RTX 5090）上的地端模型辨識成交 → 使用者確認後寫入持股 → 推播零股建議。
**機器人只給建議，不會自動下單。**

## 架構
- `bot_app.py`：LINE webhook 伺服器（指令：確認／取消／修改／持股／建議／完整／狀態／說明）
- `ocr.py`：Ollama 看圖模型＋JSON Schema 結構化輸出，辨識成交截圖並逐筆檢核
- `advisor.py`：讀取模型判讀結果，產生快速建議；文字模型只寫觀點，含數字的句子一律刪除
- `funding.py`、`portfolio.py`：資金來源與持股紀錄
- `full_run.py`：觸發完整模型重跑並推播結果
- `tunnel.py`：開公開通道並自動設定 LINE webhook
- `line_api.py`：LINE Messaging API（簽章驗證、回覆、推播、下載圖片）
- `CLAUDE.md`／`AGENTS.md`：給 AI 程式助理的規則手冊

## 使用
1. 複製 `.env.example` 成 `.env`，填入自己的 LINE Channel secret／access token 與邀請碼（`.env` 不會上傳）。
2. 安裝 Ollama 與看圖／文字模型（見 `setup_once.bat`、`setup_vision.py`）。
3. 執行 `start_line_bot.bat`。

`data/`、`logs/`、`knowledge/`（含家庭資料與書籍摘要）不在此 repo 中。

## 相關專案
第 9 週作業 [AI 零股實驗日誌（odd-lot-ai-journal）](https://github.com/g167114005/odd-lot-ai-journal)（網站 https://g167114005.github.io/odd-lot-ai-journal/ ）是同一套零股模型 v6.8 的每日輸出日誌與觀念庫；本專案把同一個模型接上 LINE，讓家人用截圖互動。零股模型本身（notebook、交易紀錄）不公開，本 repo 只含 LINE 機器人與呼叫模型的介面。
