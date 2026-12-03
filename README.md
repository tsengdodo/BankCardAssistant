# 銀行信用卡客服 Chatbot

以 Python + Anthropic SDK 實作的信用卡客服 chatbot（面試練習專案）。持卡人可用自然語言查詢帳單、額度、最近交易，並申請臨時調高額度。

## 設計文件
- [系統流程圖](docs/system-flow.md)
- [User Flow](docs/user-flow.md)
- [ER Model](docs/er-model.md)
- 需求：[requirement001.md](requirement001.md)

## 核心設計
安全限制由**程式碼強制**，不只靠 system prompt：身分驗證旗標、帳戶工具不接受卡號參數、輸出卡號遮罩、調額 50% 上限、送出前兩步驟確認。

## 快速開始
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # 填入 ANTHROPIC_API_KEY
python db/seed.py           # 建立 db/bank.db（虛構種子資料）
python main.py
```

## 測試
```bash
pytest              # 確定性測試，不需要 API key
pytest -m live      # 7 個情境，會呼叫真實 API
```

> 狀態：核心功能已完成。離線測試 46 個全數通過；7 個需求情境（共 9 個真實 API 測試）已通過。
