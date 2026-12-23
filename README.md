# 銀行信用卡客服 Chatbot

以 Python + Anthropic SDK 實作的信用卡客服 chatbot。持卡人可用自然語言查詢帳單、額度、最近交易，並申請臨時調高額度。

## 設計文件
- [系統流程圖](docs/system-flow.md)
- [User Flow](docs/user-flow.md)
- [ER Model](docs/er-model.md)
- 需求：[requirement001.md](requirement001.md)

## 核心設計
安全限制由**程式碼強制**，不只靠 system prompt：身分驗證旗標（末四碼 + 生日，或網頁版的網銀登入）、帳戶工具不接受卡號參數、只能選本人的卡、輸出卡號遮罩、調額 50% 上限、送出前兩步驟確認。

## 專案結構
| 資料夾 | 內容 |
|---|---|
| `backend/` | Python 後端：`main.py`（CLI）、`src/`、`db/`、`tests/` |
| `frontend/` | React + Vite + TypeScript + Tailwind + shadcn/ui 的銀行首頁與智能小助理對話框 |
| `prototype/` | 前端的單檔 HTML 設計稿（版型與配色確認用） |
| `docs/` | 系統流程、User Flow、ER Model |

## 快速開始（後端 CLI）
```bash
python3 -m venv .venv && source .venv/bin/activate
cp .env.example .env        # 填入 ANTHROPIC_API_KEY（資料庫連線字串已有本機預設值）
docker compose up -d        # 啟動本機 PostgreSQL（需要 Docker Desktop）
cd backend
pip install -r requirements.txt
python db/seed.py           # 清空並重建資料庫（虛構種子資料：5 位固定測試持卡人 + 30 位產生的持卡人）
python main.py
```

## 網頁版（前端 + 後端 API）
需要兩個終端機，且 `.env` 已填入 `ANTHROPIC_API_KEY`。
```bash
# 終端機 1：後端 API（http://127.0.0.1:8000）
cd backend && ../.venv/bin/python -m uvicorn api:app --port 8000

# 終端機 2：前端（http://127.0.0.1:5173，/api 會代理到 8000 埠）
cd frontend && npm install && npm run dev
```
對話框透過 `frontend/src/lib/chat-api.ts` 呼叫 `POST /api/chat`。

**網銀登入**：Header 的「登入網路銀行」登入後，打開對話框就不需要再驗證身分。登入狀態存在 HttpOnly cookie，閒置 15 分鐘自動登出，登出後對話立即失去查詢權限。測試帳號（虛構，密碼皆為 `Test@1234`）：

| 持卡人 | 身分證字號 | 使用者代號 | 備註 |
|---|---|---|---|
| 王小明 | A123456789 | wang1234 | 一張卡（末四碼 1234） |
| 林美華 | B223456782 | lin8812 | 一張卡（末四碼 8812） |
| 周雅婷 | E223456785 | chou7788 | 兩張卡（7788、9900），會先請你選卡 |

正式環境走 https 時，請在 `.env` 設 `COOKIE_SECURE=true`。

對話框閒置 2 分鐘會提醒，再 2 分鐘無操作就結束對話並清除驗證狀態。

## 容器化（整套用 docker compose 啟動）
資料庫、後端、前端三個容器一鍵啟動，`.env` 需已填入 `ANTHROPIC_API_KEY`。
```bash
docker compose --profile app up -d --build   # 瀏覽器開 http://127.0.0.1:8080
docker compose --profile app down            # 停止（資料保留在 volume；加 -v 才會清空資料庫）
```
- 只有前端的 nginx 對外（127.0.0.1:8080），它提供靜態檔並把 `/api` 轉給後端容器；後端不對外開埠。瀏覽器只看到單一來源，網銀登入 cookie（`SameSite=Strict`）才能正常使用。
- 容器內的後端連線字串由 `docker-compose.yml` 注入（主機名稱為服務名稱 `postgres`），不讀 `.env` 的 `DATABASE_URL`。
- 單純 `docker compose up -d`（不帶 `--profile app`）仍只啟動 PostgreSQL，供 pytest 與本機開發使用。
- 後端的對話 session 存在記憶體內，所以後端只能跑 1 個副本。

## 測試
```bash
cd backend
pytest              # 確定性測試，不需要 API key（需先 docker compose up -d）
pytest -m live      # 7 個情境，會呼叫真實 API
```