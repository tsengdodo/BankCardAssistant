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

## 啟動方式

### 重要資訊
| 項目 | 內容 |
|---|---|
| 需要先安裝 | Docker Desktop（或 Podman）、Python 3.9、Node.js 20.19 以上的 20.x 或 22.12 以上（只有本機開發前端才需要） |
| 必填設定 | `.env` 的 `ANTHROPIC_API_KEY` 與三組資料庫密碼 |
| 第一次使用 | 一定要執行 `python db/seed.py`，沒有資料時後端會拒絕啟動 |
| 使用的埠 | 8080（容器化網頁版）、5432（PostgreSQL）、5173 / 8000（本機開發的前端 / 後端） |
| 埠衝突 | 其他專案若也用 8080 或 5432，不能同時啟動，要先停掉其中一邊 |

### 第一次設定
```bash
# 1. 設定檔：填入 ANTHROPIC_API_KEY 與三組密碼（每組各執行一次 openssl rand -hex 24）
cp .env.example .env

# 2. 啟動 PostgreSQL、建立帳號、由 Flyway 建表
docker compose up -d
docker wait bankcard-flyway      # 等建表完成，顯示 0 代表成功

# 3. 安裝後端套件並寫入種子資料（5 位固定測試持卡人 + 30 位產生的持卡人）
python3 -m venv .venv && source .venv/bin/activate
cd backend
pip install -r requirements.txt
python db/seed.py                # 注意：會清空開發資料庫的既有資料
```

### 日常啟動（三選一）
**A. 整套容器**：瀏覽器開 http://127.0.0.1:8080
```bash
docker compose --profile app up -d --build
```

**B. 本機開發網頁版**：需要兩個終端機，瀏覽器開 http://127.0.0.1:5173
```bash
docker compose up -d
cd backend && ../.venv/bin/python -m uvicorn api:app --port 8000   # 終端機 1
cd frontend && npm install && npm run dev                          # 終端機 2（/api 代理到 8000 埠）
```

**C. CLI 對話**
```bash
docker compose up -d
cd backend && ../.venv/bin/python main.py
```

### 停止
```bash
docker compose --profile app stop frontend backend   # 只停網頁版，讓出 8080
docker compose --profile app down                    # 全部停止，資料保留
docker compose --profile app down -v                 # 全部停止並刪除資料庫資料
```

### 常見問題
| 狀況 | 處理方式 |
|---|---|
| 「資料庫尚未建立資料表」 | 執行 `docker compose up -d`，用 `docker compose logs db-init flyway` 看錯誤 |
| 「資料庫沒有資料」 | 在 `backend/` 執行 `python db/seed.py` |
| `db-init` 出現 `password authentication failed` | volume 是用舊帳號或舊的管理員密碼建立的。確認資料可刪除後，執行 `docker compose down -v`，再從「第一次設定」的步驟 2 重來 |
| `port is already allocated` / `address already in use` | 8080 或 5432 被占用，用 `lsof -nP -iTCP:8080 -sTCP:LISTEN` 查是誰 |
| 看不到容器或資料 | 可能連到另一個容器引擎，見下方說明 |

## 指定容器引擎（Docker Desktop / Podman）
只裝一種引擎的話可以略過。兩種都有時，`docker` 連到哪一個由環境變數 `DOCKER_HOST` 決定；兩邊的容器與 volume 互不相通。確認目前連到哪一個：
```bash
docker info --format '{{.OperatingSystem}}'   # Docker Desktop 會顯示 Docker Desktop
```

若全域預設是 Podman、只想讓這個專案用 Docker Desktop，用 [direnv](https://direnv.net/) 在專案層級覆蓋：
```bash
brew install direnv
echo 'eval "$(direnv hook zsh)"' >> ~/.zshrc      # 只需加一次，加完重開終端機

# 在專案根目錄
echo 'export DOCKER_HOST="unix://$HOME/.docker/run/docker.sock"' > .envrc
direnv allow
```
- 進入專案資料夾會自動套用，離開會還原成全域設定。
- `.envrc` 是個人電腦的設定，已被 `.gitignore` 排除。
- `DOCKER_HOST` 不能寫在 `.env`：終端機已有的環境變數優先，會蓋過 `.env` 的值。
- 使用 Claude Code 時，另外在 `.claude/settings.local.json` 的 `env` 設定 `DOCKER_HOST`，值要寫完整路徑（例如 `unix:///Users/你的帳號/.docker/run/docker.sock`），設定後重開 session。

## 網頁版說明
對話框透過 `frontend/src/lib/chat-api.ts` 呼叫 `POST /api/chat`。

**網銀登入**：Header 的「登入網路銀行」登入後，打開對話框就不需要再驗證身分。登入狀態存在 HttpOnly cookie，閒置 15 分鐘自動登出，登出後對話立即失去查詢權限。測試帳號（虛構，密碼皆為 `Test@1234`）：

| 持卡人 | 身分證字號 | 使用者代號 | 備註 |
|---|---|---|---|
| 王小明 | A123456789 | wang1234 | 一張卡（末四碼 1234） |
| 林美華 | B223456782 | lin8812 | 一張卡（末四碼 8812） |
| 周雅婷 | E223456785 | chou7788 | 兩張卡（7788、9900），會先請你選卡 |

正式環境走 https 時，請在 `.env` 設 `COOKIE_SECURE=true`。

對話框閒置 2 分鐘會提醒，再 2 分鐘無操作就結束對話並清除驗證狀態。

## 容器化說明
- 只有前端的 nginx 對外（127.0.0.1:8080），它提供靜態檔並把 `/api` 轉給後端容器；後端不對外開埠。瀏覽器只看到單一來源，網銀登入 cookie（`SameSite=Strict`）才能正常使用。
- 容器內的後端連線字串由 `docker-compose.yml` 注入（主機名稱為服務名稱 `postgres`），不讀 `.env` 的 `DATABASE_URL`。
- 單純 `docker compose up -d`（不帶 `--profile app`）只啟動 PostgreSQL 並執行 `db-init`、`flyway`，供 pytest 與本機開發使用。
- 後端的對話 session 存在記憶體內，所以後端只能跑 1 個副本。

## 資料庫帳號分權
| 帳號 | 權限 | 使用者 |
|---|---|---|
| `bank_admin` | 管理員 | 只有 `postgres`、`db-init` 容器 |
| `bank_owner` | 可改結構（DDL） | Flyway、`db/seed.py` |
| `bank_app` | 只有查詢、新增、修改、刪除 | API、CLI |

- 改資料表結構：在 `backend/db/migrations/` 新增 `V2__說明.sql`，再執行 `docker compose up -d`。已套用的檔案不要修改。
- 從舊版（只有 `bank` 帳號）升級：把 `.env.example` 的資料庫設定補進 `.env`，執行 `docker compose down -v`（**會刪除本機資料庫資料**），再照「第一次設定」重建。

## 測試
```bash
cd backend
pytest              # 確定性測試，不需要 API key（需先 docker compose up -d）
pytest -m live      # 7 個情境，會呼叫真實 API
```
