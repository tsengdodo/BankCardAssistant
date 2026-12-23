# 系統流程圖

銀行信用卡客服 chatbot 的後端處理流程。安全限制（驗證、範圍、50% 上限、只能用本人的卡）由程式碼守門，不只靠 system prompt。

```mermaid
flowchart TD
    U["使用者"] -- "CLI" --> M["main.py 對話迴圈"]
    U -- "網頁對話框" --> W["frontend 對話框<br/>chat-api.ts"]
    U -- "Header 登入 / 登出" --> FA["frontend<br/>auth-api.ts"]
    FA -- "POST /api/auth/login<br/>POST /api/auth/logout<br/>GET /api/auth/me" --> AUTH["api.py 登入 API<br/>核對密碼雜湊、失敗 5 次鎖定"]
    AUTH --> NA[("netbank_accounts<br/>login_attempts")]
    AUTH --> NS[("netbank_sessions<br/>只存 token 的 SHA-256")]
    AUTH -. "Set-Cookie nb_session<br/>HttpOnly、SameSite=Strict" .-> FA
    W -- "POST /api/chat<br/>（瀏覽器自動帶 cookie）" --> API["api.py<br/>依 session_id 取得或建立 ChatAgent"]
    API --> CKS{"每則訊息檢查 cookie<br/>網銀 session 有效?"}
    CKS -. "查詢並延長 expires_at" .-> NS
    CKS -- "有效，同一人或尚未驗證" --> SY1["同步 session：<br/>已驗證、auth_method = netbank"]
    CKS -- "有效，但與目前授權的持卡人不同" --> RST["開新對話<br/>回 session_reset"]
    CKS -- "登出或逾時" --> SY2["撤銷網銀帶來的授權<br/>取消待確認調額單"]
    CKS -- "沒有 cookie 且未曾承接網銀" --> A
    SY1 --> A
    SY2 --> A
    RST --> A
    M --> A["agent.py 組裝 messages"]
    A --> C["Claude API<br/>固定的 system prompt + tools<br/>messages（含系統狀態訊息）"]
    C --> D{"stop_reason"}
    D -- "tool_use" --> T["tools.py 執行工具"]
    T --> G{"程式碼守門<br/>已驗證? 已選卡且為本人的卡?<br/>範圍限制? 50% 上限?"}
    G -- "不通過" --> E["回傳錯誤或拒絕結果"]
    G -- "通過" --> DB[("PostgreSQL<br/>customers / cards / statements<br/>transactions / FAQ")]
    DB --> R["工具結果"]
    E --> A
    R --> A
    D -- "end_turn" --> X["guardrails.py 卡號遮罩"]
    X --> L[("寫入對話紀錄<br/>chat_messages / tool_calls<br/>security_events")]
    L --> O["顯示回覆給使用者"]
    O --> U
    W -. "閒置逾時" .-> DEL["DELETE /api/chat/id<br/>清除後端 session"]
    DEL -.-> API
    T -. "驗證嘗試" .-> AU[("auth_attempts")]
    T -. "調額申請" .-> LR[("limit_increase_requests")]
```

## 說明
- **tool-use 迴圈**：Claude 回傳 `tool_use` 時，由 `tools.py` 執行並把結果回填，直到 `end_turn` 才輸出給使用者。
- **程式碼守門**：帳戶工具不接受卡號參數，只讀 session 內已驗證（或已選定）的卡；未驗證一律回錯誤。
- **輸出前遮罩**：回覆與寫入對話紀錄前，都先經 `guardrails.py` 遮罩卡號。
- **兩個入口**：CLI（`main.py`）與網頁（前端對話框 → `api.py`）共用同一個 `ChatAgent`，安全限制不因入口而異。網銀登入只有網頁版有；CLI 仍以末四碼 + 生日驗證。
- **網頁 session**：`session_id` 由伺服器發放，驗證狀態只存在後端記憶體；同一段對話一次只處理一則訊息。前端重新整理即為新對話。
- **資料庫**：PostgreSQL（本機以 `docker compose up -d` 啟動），以只有 DML 權限的 `bank_app` 連線（`DATABASE_URL`，未設定直接報錯）。CLI 與 API **不建表也不寫種子資料**，啟動時只檢查：缺資料表或沒有資料就停止並提示處理方式。每段對話使用一條 autocommit 連線，對話結束時關閉。帳號分權見下方「啟動與資料庫帳號分權」。
- **閒置清除**：前端 2 分鐘提醒、再 2 分鐘結束並呼叫 `DELETE /api/chat/{session_id}`；後端另有 5 分鐘閒置上限與 200 段對話上限當保險。對話結束不會登出網銀。
- **網銀登入 API**：前端 `auth-api.ts` 呼叫 `api.py` 的三個端點（對話仍只經 `chat-api.ts`）：
  - `POST /api/auth/login`：欄位為身分證字號、使用者代號、密碼。成功時發 `nb_session` cookie（HttpOnly、SameSite=Strict），回傳遮罩姓名（如「王*明」），失敗次數歸零。失敗一律回「身分證字號、使用者代號或密碼錯誤」，不透露哪一欄錯。身分證字號 + 使用者代號都對上同一帳號、但密碼錯誤時才計入失敗次數，連續 5 次鎖定，之後即使密碼正確也回「帳號已鎖定」；查無帳號時仍做一次同成本的密碼雜湊，避免從回應時間判斷帳號是否存在。每次嘗試寫入 `login_attempts`（不存密碼）。
  - `POST /api/auth/logout`：在 `netbank_sessions` 寫入 `revoked_at` 並清除 cookie。
  - `GET /api/auth/me`：回傳是否登入與遮罩姓名，並延長閒置期限。
- **網銀 session**：cookie 內是隨機 token，資料庫只存其 SHA-256；密碼以 PBKDF2-SHA256 加鹽雜湊（60 萬次迭代）儲存，不存明碼。閒置 15 分鐘到期，由後端以 `expires_at` 判斷，每次有效請求往後延（滑動延長）。
- **對話承接登入狀態**：`/api/chat` 每則訊息都重新檢查 cookie，不是只在對話開始時檢查一次，並把結果同步到對話 session：
  - 已登入：這段對話直接視為驗證通過（`auth_method = netbank`），`verify_identity` 回 `already_verified`，不再詢問末四碼與生日。即使這段對話先前因末四碼驗證失敗 3 次而鎖定，網銀登入也會取代該狀態。
  - 網銀登出或逾時：下一則訊息起帳戶工具立即失效，待確認的調額單一併取消；使用者需重新登入或改用末四碼 + 生日驗證。
  - 換成另一位持卡人登入，或已用末四碼驗證成某人後登入的是另一人：後端開一段新對話並回 `session_reset`，不沿用上一位的授權。
- **系統狀態**：登入狀態有變更時（登入、登出或逾時、選卡、登出後改用末四碼驗證成功），後端在對話尾端附加一則 `role: "system"` 的「系統狀態」訊息，沒有變更就不重複附加。訊息由伺服器產生，使用者無法偽造；它只讓模型知道目前狀態，真正的權限仍由工具層程式碼強制。
- **是否已驗證以工具回傳為準**：模型不依對話內容自行判斷；使用者要查帳戶資料時一律先呼叫帳戶工具，回 `not_authenticated` 才要求驗證。因此驗證失敗後再登入網銀，下一則訊息就能直接查詢。
- **對話歷史只增不改**：模型的 `thinking` 區塊帶有簽章，綁定產生當時的 system prompt、tools 與先前訊息；任何一項改變，之後每次呼叫都可能被 API 以 400 拒絕，整段對話無法繼續。因此 system prompt 與 tools 在對話中固定不變。狀態訊息在 API 呼叫成功後才寫入歷史，避免失敗時留下位置不合法的訊息。
- **多張卡選卡**：網銀登入者只有一張有效卡時自動選定；多張卡時，查帳單 / 額度 / 交易 / 調額的工具回 `card_not_selected`，模型需先呼叫 `list_my_cards`（列出登入者本人的卡：末四碼、卡別）讓使用者選，再呼叫 `select_card(last4)`。`select_card` 只能選登入者本人的卡（程式碼強制）；換卡會取消待確認的調額單。用末四碼 + 生日驗證的對話只能使用當初驗證的那張卡。

## 啟動與資料庫帳號分權

```mermaid
flowchart LR
    PG["postgres<br/>資料庫就緒"] --> INIT["db-init（一次性）<br/>帳號：bank_admin<br/>建立資料庫與帳號"]
    INIT --> FW["flyway（一次性）<br/>帳號：bank_owner<br/>套用 migrations、授權給 bank_app"]
    FW --> SEED["python db/seed.py（手動）<br/>帳號：bank_owner<br/>清空並寫入種子資料"]
    SEED --> BE["backend / main.py<br/>帳號：bank_app<br/>只有 DML"]
    BR["瀏覽器"] -- "127.0.0.1:8080" --> NG["frontend（nginx）<br/>靜態檔"]
    NG -- "/api" --> BE
```

- `docker compose up -d` 執行 `postgres` → `db-init` → `flyway`；加上 `--profile app` 才會再啟動 `backend` 與 `frontend`。
- `db-init` 與 `flyway` 都可重複執行。輪替 `bank_owner` / `bank_app` 密碼時，改 `.env` 後重跑 `docker compose up -d` 即可。
- 後端容器只拿得到 `bank_app` 的密碼，映像內也沒有建表與種子腳本；即使後端被入侵，也不能改結構、刪表或清空稽核表（TRUNCATE）。
- `bank_app` 仍可逐筆 UPDATE / DELETE，包含稽核表；目前依共通規範授予完整 DML，沒有逐表限縮。
- 容器化時只有 nginx 對外，瀏覽器看到的是單一來源，`SameSite=Strict` 的登入 cookie 才能使用。
