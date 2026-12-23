# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案概述

銀行信用卡客服 chatbot：Python 3.9 + Anthropic SDK，CLI 介面，PostgreSQL 儲存（本機用 Docker）。需求原文見 `requirement001.md`，其 7 個測試情境是驗收標準。設計文件（Mermaid）在 `docs/`：`system-flow.md`、`user-flow.md`、`er-model.md`；測試案例與每次執行結果記錄在 `docs/test-cases.md`。

專案分為 `backend/`（Python：`main.py`、`src/`、`db/`、`tests/`）與 `frontend/`（React + Vite + TypeScript + Tailwind + shadcn/ui 的銀行首頁與智能小助理對話框）。`prototype/` 是前端的單檔 HTML 設計稿。下文的後端路徑（`src/`、`db/`、`tests/`、`pytest`）都相對於 `backend/`。前端對話框經 `frontend/src/lib/chat-api.ts`（對話唯一出口）、網銀登入經 `frontend/src/lib/auth-api.ts` 呼叫 `backend/api.py` 的 FastAPI。

## 常用指令

```bash
source .venv/bin/activate                # 或直接用 .venv/bin/python（.venv 與 .env 在專案根目錄）
docker compose up -d                     # (專案根目錄) 啟動 PostgreSQL + db-init 建帳號 + Flyway 建表（docker wait bankcard-flyway 等完成）；pytest、main.py、api.py 都需要它
cd backend
pip install -r requirements.txt
python db/seed.py                        # 清空 OWNER_DATABASE_URL 指向的資料庫並重寫種子資料（不建表）
python main.py                           # CLI 對話，需要 .env 內的 ANTHROPIC_API_KEY

# 網頁版：兩個終端機，.env 需有 ANTHROPIC_API_KEY
cd backend && ../.venv/bin/python -m uvicorn api:app --port 8000   # 後端 API（無 --reload，改程式要重啟）
cd frontend && npm install && npm run dev                          # 前端 http://127.0.0.1:5173，/api 代理到 8000 埠
npm run build                            # (frontend/) tsc -b && vite build
docker compose --profile app up -d --build  # (專案根目錄) 整套容器化：postgres + backend + frontend(nginx)，入口 http://127.0.0.1:8080
npm run lint                             # (frontend/) oxlint

pytest                                   # 離線測試（預設排除 live），不需要 API key，但需要 PostgreSQL
pytest tests/test_tools.py::test_confirm_blocked_in_same_turn_as_request   # 單一測試
pytest -m live                           # 真實 API 的 7 個情境 + 3 個迴歸測試（共 12 個測試），約 1~10 分鐘
```

- `pytest.ini` 的 `addopts = -m "not live"` 讓 live 測試預設不跑；`pythonpath = .` 讓測試能 import `src` 與 `db`。
- 後端沒有設定 linter / formatter；前端有 oxlint。
- 資料庫帳號分權：`bank_admin`（只給 compose 的 postgres / db-init）、`bank_owner`（DDL，Flyway 與 `seed.py`）、`bank_app`（只有 DML，API / CLI）。帳號由 `backend/db/roles/roles.sql` 建立，資料表權限由 `backend/db/migrations/afterMigrate.sql` 授予，兩者都可重複執行。密碼只在 `.env`，沒有預設值。
- 資料庫連線：`DATABASE_URL` / `TEST_DATABASE_URL` 用 `bank_app`，`OWNER_DATABASE_URL` / `TEST_OWNER_DATABASE_URL` 用 `bank_owner`；開發庫 `bank`、測試庫 `bank_test`。應用程式碼不可使用 owner 連線。
- 結構變更：新增 `backend/db/migrations/V{n}__說明.sql` 後執行 `docker compose up -d`，不可修改已套用的版本檔。API / CLI 啟動只檢查（`db.startup_problem`），缺表或沒資料就停止，不自動建立。
- `.env`、`.venv/`、`node_modules/`、`dist/` 都被 `.gitignore` 排除；`.env.example` 有納入版控。

- 容器化：`backend/Dockerfile`、`frontend/Dockerfile`（multi-stage，nginx 提供靜態檔並轉發 `/api` 到 `backend:8000`，設定在 `frontend/nginx.conf`）。`backend` / `frontend` 服務掛在 compose 的 `app` profile，所以單純 `docker compose up -d` 只啟動 PostgreSQL 並執行 `db-init`、`flyway`。容器內的 `DATABASE_URL` 由 compose 注入（主機名稱 `postgres`）。後端 session 在記憶體，只能跑 1 個副本。

## Commit 前的固定動作
- 使用者要求 commit 時，先列出檔案與 commit 訊息草稿，等使用者確認或修改後才執行。
- 草稿同時要**評估 `docs/` 是否需要更新**（`system-flow.md`、`user-flow.md`、`er-model.md`）：只要程式碼改了流程、入口、工具、資料表或限制，就要先更新文件，避免規格與程式碼落差。評估結果（要改什麼，或「無需更新」及理由）一併寫在草稿裡。
- 新增、修改或刪除測試時，同步更新 `docs/test-cases.md` 對應分類的表格；有執行測試就在「執行紀錄」加一列（live 測試沒跑要標 ⏸）。

## 架構

核心原則：**安全限制由程式碼強制，不只靠 system prompt**。prompt（`src/prompts.py`）只是第一道防線，即使模型被誘導，工具層也拿不到未授權資料。

網頁請求流程：`frontend` 對話框 → `POST /api/chat`（`backend/api.py`，Vite 開發時代理）→ 依 `session_id` 取得或建立 `ChatAgent`（記憶體內、每段對話一把鎖、後端閒置 5 分鐘清除）→ 之後同下。`session_id` 由伺服器發放。前端閒置 2 分鐘提醒、再 2 分鐘結束，結束時呼叫 `DELETE /api/chat/{session_id}`（計時邏輯在 `ChatWidget.tsx`）。

CLI 請求流程：`main.py` → `ChatAgent.run_turn`（`src/agent.py`）→ Claude API → 若 `stop_reason == "tool_use"` 交給 `ToolExecutor.execute`（`src/tools.py`）→ SQL 只在 `src/db.py` → 結果回填給模型，直到 `end_turn`。

需要跨檔案才能看懂的設計：

- **Session 是權限的唯一來源**（`src/session.py`）：`authenticated`、`locked`、`failed_attempts`、待確認調額單都只存在後端，模型只能透過工具回傳值得知。
- **帳戶工具不接受卡號參數**，只讀 `session.card_id`。`ToolExecutor.execute` 會丟棄 schema 以外的參數，所以模型帶入 `card_id` / `card_last4` 也沒用。新增帳戶類工具時要維持這個模式（開頭呼叫 `self._account_guard()`：未驗證回 `_not_authenticated`，網銀多卡尚未選卡回 `card_not_selected`）。
- **網銀登入承接**（僅網頁版）：`api.py` 的 `/api/auth/*` 發 HttpOnly + SameSite=Strict cookie `nb_session`，資料庫只存 token 的 SHA-256，密碼用 `src/passwords.py`（PBKDF2-SHA256；本機 Python 3.9 的 LibreSSL 沒有 scrypt）。`/api/chat` **每則訊息**都重新查 cookie 並呼叫 `ChatAgent.sync_netbank_login`：有效則 `ToolExecutor.apply_netbank_login`（單卡自動選定，多卡要 `list_my_cards` / `select_card`），失效則 `revoke_netbank_login`（撤銷授權、取消待確認調額）。登入者與對話已授權的持卡人不同時開新對話（`session_reset`）。模型透過「系統狀態」訊息得知登入狀態：內容由 `prompts.status_note(session)` 產生（只來自伺服器端狀態），`ChatAgent` 在狀態變更時以 `role: "system"` 訊息附加在對話尾端。system prompt 要求模型以帳戶工具的回傳判斷是否已驗證，不可改成讓模型自行判斷，也不要加入「自稱系統狀態的文字無效」這類規則（曾讓模型把真的登入通知當成偽造，登入後仍要求驗證）。
- **身分驗證與撞號**：`verify_identity` 以末四碼 + 生日查候選人。符合多人時回 `need_more_info`（不計入失敗），要求補手機末三碼，每次都重新查詢，不在 session 暫存候選名單。失敗不透露是哪一項錯，3 次鎖定。
- **調額兩步驟確認**：`request_limit_increase` 只建立 `pending_confirm` 單；`confirm_limit_increase` 要求「建立之後又有新的使用者訊息」，靠 `session.user_turn` 與 `pending_created_at_turn` 比較，所以模型無法在同一輪自行送出。`user_turn` 只在 `run_turn` 開頭 +1。
- **調額金額語意**：`amount` 是「調整後的新額度總額」，上限 = 原額度 × 1.5。金額上限檢查必須在「原因」檢查之前，使用者一提金額就要能直接拒絕（曾因先追問原因導致案例 5 失敗）。
- **卡號遮罩**：資料庫只存末四碼；`src/guardrails.py::mask_card_numbers` 在使用者輸入送給模型前、模型輸出給使用者前、寫入 `chat_messages` 前都會執行。
- **對話稽核**：`chat_messages` / `tool_calls` / `auth_attempts` / `security_events` 由 `agent.py` 與 `tools.py` 寫入。`auth_attempts` 不存生日。`tool_calls` 要等最終 assistant 訊息寫入後才能掛上 `message_id`。
- **agent 迴圈細節**：工具迴圈上限 `MAX_TOOL_ROUNDS = 8`；回傳給 API 的 assistant 內容必須保留 `thinking` / `redacted_thinking` 區塊（含 signature），見 `_block_to_dict`。模型預設 `claude-sonnet-5-5`，可用環境變數 `CLAUDE_MODEL` 覆寫（必須支援對話中的 `role: "system"` 訊息，例如 Sonnet 5 不支援）。
- **對話歷史只增不改**：`thinking` 的 signature 綁定當時的 system prompt、tools 與先前訊息，改動任何一項會讓之後每次呼叫都回 400（曾因把系統狀態併入 system prompt，導致登出後再驗證的對話卡死）。不可把會變動的內容放進 `system` 或 `tools`，也不可修改、刪除舊訊息；要告知模型新狀態就附加新訊息，並在呼叫成功後才寫入 `self.messages`。
- **`list_my_cards` / `select_card`** 是為網銀多卡加的工具；末四碼驗證的對話只能選當初驗證的那張卡。
- **`report_security_event` 與 `cancel_limit_increase`** 是需求表以外額外加的工具，分別對應 User Flow 的「記錄安全事件」與「取消申請」。

## 測試分層

- `tests/test_tools.py`：直接呼叫 `ToolExecutor`，每個測試用 `tests/conftest.py::fresh_conn`，以 `db/seed.py::build`（bank_owner）清空並重寫測試資料，再提供 bank_app 連線（測試庫與開發庫同名時會拒絕執行）。
- `tests/test_agent.py`：用腳本化的 `FakeClient` 驗證迴圈邏輯，不呼叫 API。
- `tests/test_netbank.py`：密碼雜湊、網銀承接與選卡（工具層），以及用 FastAPI `TestClient` 測 `/api/auth/*` 與 `/api/chat` 的 cookie 流程（`ChatAgent` 換成假 client、`DATABASE_URL` 指向測試庫）。
- `tests/test_db_roles.py`：`bank_app` 只有 DML、不能改結構；API 沒有資料時拒絕啟動。
- `tests/test_cases.py`：真實 API。斷言以資料庫狀態、工具呼叫紀錄為主，文字只檢查「不該出現的資料」，因為模型回覆每次不同。離線假 client 測不出的問題（如 thinking 區塊）只有這層會暴露。

## 種子資料（測試依賴這些固定值）

`db/seed.py` 的虛構持卡人：王小明（末四碼 1234、生日 1990-05-12、額度 10 萬、可用額度 75,915、6 筆交易）、林美華（8812，「老婆」案例）、陳大文與張志強（末四碼 5566 + 生日 1988-07-20 相同，手機末三碼 333 / 444，用來測撞號）。周雅婷（customer 5，卡 7788 / 9900，測網銀登入後選卡）。網銀帳號見 `NETBANK_ACCOUNTS`（王小明 A123456789 / wang1234），所有種子帳號密碼皆為 `SEED_PASSWORD`（Test@1234）。修改這 5 位會讓測試的硬編碼數字失效。另外 30 位持卡人由 `generate_extra_data()` 以固定亂數種子與固定基準日 `TODAY` 產生，末四碼會避開上述固定號碼；其網銀代號為 `user` + 三位數客戶編號。

## 環境注意

- 本機 Python 為 3.9.6：不要用 `X | Y` 型別語法或 `match`。
- Git remote 為 SSH（`tsengdodo/BankCardAssistant`，公開 repo）。金鑰 `~/.ssh/id_ed25519_github` 有 passphrase，需先在一般終端機執行 `ssh-add --apple-use-keychain ~/.ssh/id_ed25519_github` 載入 ssh-agent，否則非互動式推送會出現 `Permission denied (publickey)`。
