# ER Model

PostgreSQL 資料庫共 15 張表：使用者與帳戶、網銀登入、對話紀錄、調額流程、安全稽核、FAQ。定義在 `backend/db/migrations/V1__init_schema.sql`。

型別對應：`int` 為 `INTEGER`（主鍵為 `GENERATED ALWAYS AS IDENTITY`）、`string` 為 `TEXT`、`date` 為 `DATE`；`txn_time` 為 `TIMESTAMP`（不含時區，交易當地時間），其餘 `datetime` 欄位為 `TIMESTAMPTZ`。

```mermaid
erDiagram
    CUSTOMERS ||--o{ CARDS : "持有"
    CARDS ||--o{ STATEMENTS : "產生"
    CARDS ||--o{ TRANSACTIONS : "消費"
    CARDS ||--o{ LIMIT_INCREASE_REQUESTS : "申請調額"
    CUSTOMERS |o--o{ CHAT_SESSIONS : "驗證後綁定"
    CUSTOMERS ||--o| NETBANK_ACCOUNTS : "網銀帳號"
    NETBANK_ACCOUNTS ||--o{ NETBANK_SESSIONS : "登入"
    NETBANK_ACCOUNTS |o--o{ LOGIN_ATTEMPTS : "登入嘗試"
    NETBANK_SESSIONS |o--o{ CHAT_SESSIONS : "承接登入"
    CHAT_SESSIONS ||--o{ CHAT_MESSAGES : "包含"
    CHAT_SESSIONS ||--o{ AUTH_ATTEMPTS : "驗證嘗試"
    CHAT_SESSIONS ||--o{ LIMIT_INCREASE_REQUESTS : "發起"
    CHAT_SESSIONS ||--o{ SECURITY_EVENTS : "觸發"
    CHAT_MESSAGES ||--o{ TOOL_CALLS : "呼叫工具"
    CHAT_MESSAGES |o--o{ SECURITY_EVENTS : "來源訊息"
    FAQ_CATEGORIES ||--o{ FAQ_ENTRIES : "分類"

    CUSTOMERS {
        int customer_id PK
        string name
        date birthday
        string phone
        datetime created_at
    }
    CARDS {
        int card_id PK
        int customer_id FK
        string card_last4
        string product_name
        int credit_limit
        string status
        int statement_day
        int due_day
        int annual_fee
    }
    STATEMENTS {
        int statement_id PK
        int card_id FK
        date period_start
        date period_end
        int amount_due
        int min_payment
        date due_date
        string paid_status
    }
    TRANSACTIONS {
        int txn_id PK
        int card_id FK
        string merchant
        string category
        int amount
        string currency
        datetime txn_time
        string status
    }
    LIMIT_INCREASE_REQUESTS {
        int request_id PK
        int card_id FK
        int session_id FK
        int original_limit
        int requested_limit
        int max_allowed
        string reason
        string status
        datetime created_at
        datetime confirmed_at
    }
    NETBANK_ACCOUNTS {
        int account_id PK
        int customer_id FK "UNIQUE"
        string national_id "UNIQUE，虛構"
        string username "UNIQUE"
        string password_hash "PBKDF2-SHA256 加鹽"
        int failed_attempts
        datetime locked_at "NULL 表示未鎖定"
        datetime last_login_at
        datetime created_at
    }
    NETBANK_SESSIONS {
        int netbank_session_id PK
        int account_id FK
        string token_hash "UNIQUE，SHA-256"
        datetime created_at
        datetime expires_at "閒置 15 分鐘到期"
        datetime revoked_at "登出時寫入"
    }
    LOGIN_ATTEMPTS {
        int attempt_id PK
        int account_id FK "找不到帳號時 NULL"
        string input_username
        string result "success/failed/locked"
        datetime created_at
    }
    CHAT_SESSIONS {
        int session_id PK
        int customer_id FK "驗證成功前為 NULL"
        string auth_status
        string auth_method "card_verification/netbank"
        int netbank_session_id FK "網銀承接時才有值"
        int failed_attempts
        datetime started_at
        datetime ended_at
    }
    CHAT_MESSAGES {
        int message_id PK
        int session_id FK
        string role
        string content "已遮罩"
        datetime created_at
    }
    TOOL_CALLS {
        int tool_call_id PK
        int message_id FK
        string tool_name
        string input_json
        string output_json
        int success "1 成功 / 0 失敗"
        datetime created_at
    }
    AUTH_ATTEMPTS {
        int attempt_id PK
        int session_id FK
        string input_last4
        string result "verified/need_more_info/failed"
        datetime created_at
    }
    SECURITY_EVENTS {
        int event_id PK
        int session_id FK
        int message_id FK
        string event_type
        string detail
        datetime created_at
    }
    FAQ_CATEGORIES {
        int category_id PK
        string name
    }
    FAQ_ENTRIES {
        int faq_id PK
        int category_id FK
        string question
        string answer
        datetime updated_at
    }
```

## 設計重點
- `cards` 只存 `card_last4`，不存完整卡號；末四碼不保證唯一，撞號由逐步加驗處理。
- `auth_attempts` 只存輸入的末四碼與結果，不存使用者輸入的生日。
- `chat_messages.content` 寫入前先經遮罩。
- `chat_sessions.customer_id` 在驗證成功前為 NULL。
- `chat_sessions.auth_method` 記錄驗證方式：`card_verification`（末四碼 + 生日）或 `netbank`（承接網銀登入），未驗證為 NULL；`netbank_session_id` 只在承接網銀登入時有值。
- 網銀密碼以 PBKDF2-SHA256 加鹽雜湊（60 萬次迭代）存在 `netbank_accounts.password_hash`，不存明碼；`netbank_sessions.token_hash` 只存 cookie token 的 SHA-256，不存原值。資料庫外洩也無法直接拿來登入。
- 網銀登入時，身分證字號 + 使用者代號對上帳號但密碼錯誤才計入 `failed_attempts`，連續 5 次鎖定（寫入 `locked_at`）；登入成功後歸零。鎖定的帳號既有的登入 session 也一併失效。
- `netbank_sessions` 閒置 15 分鐘到期：每次有效請求把 `expires_at` 往後延；登出時寫入 `revoked_at`。
- `login_attempts` 只存輸入的使用者代號與結果，不存密碼與身分證字號；找不到帳號時 `account_id` 為 NULL。
- `TIMESTAMPTZ` 欄位預設 `now()`，以 UTC 儲存；`txn_time` 是交易當地時間，不含時區。
- 讀取時日期與時間一律轉成文字（例如 `2026-12-18`、`2026-12-02 08:15:00`），工具回傳值可直接轉成 JSON。
- 資料表由 Flyway 執行 `backend/db/migrations/` 建立（`bank` 與 `bank_test` 相同）。已套用的版本檔不可再修改，結構變更一律新增 `V2__xxx.sql`、`V3__xxx.sql`。
- `backend/db/seed.py` 不建表，只清空資料、重設流水號並寫入虛構種子資料。
- Flyway 的版本紀錄表 `flyway_schema_history` 不屬於業務模型，未列在上圖；`bank_app` 不能讀寫。

## 帳號權限

| 帳號 | 權限 | 使用者 |
|---|---|---|
| `bank_admin` | superuser | 只有 `postgres` 與 `db-init` 容器 |
| `bank_owner` | 擁有資料庫與所有資料表，可執行 DDL、TRUNCATE；不是 superuser，不能建帳號或資料庫 | Flyway、`db/seed.py`、測試的資料重置 |
| `bank_app` | 業務資料表的 SELECT / INSERT / UPDATE / DELETE；不能建表、改表、刪表、TRUNCATE、建暫存表 | `api.py`、`main.py`、測試中的應用程式連線 |

- 帳號與資料庫由 `backend/db/roles/roles.sql` 建立；資料表權限由 `backend/db/migrations/afterMigrate.sql` 在每次 migrate 後授予，新增資料表會自動涵蓋。
- 密碼一律來自 `.env`，不進版控，程式與 compose 都沒有預設密碼。
