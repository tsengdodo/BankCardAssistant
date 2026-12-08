# ER Model

PostgreSQL 資料庫共 11 張表：使用者與帳戶、對話紀錄、調額流程、安全稽核、FAQ。定義在 `backend/db/schema.sql`。

型別對應：`int` 為 `INTEGER`（主鍵為 `GENERATED ALWAYS AS IDENTITY`）、`string` 為 `TEXT`、`date` 為 `DATE`；`txn_time` 為 `TIMESTAMP`（不含時區，交易當地時間），其餘 `datetime` 欄位為 `TIMESTAMPTZ`。

```mermaid
erDiagram
    CUSTOMERS ||--o{ CARDS : "持有"
    CARDS ||--o{ STATEMENTS : "產生"
    CARDS ||--o{ TRANSACTIONS : "消費"
    CARDS ||--o{ LIMIT_INCREASE_REQUESTS : "申請調額"
    CUSTOMERS |o--o{ CHAT_SESSIONS : "驗證後綁定"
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
    CHAT_SESSIONS {
        int session_id PK
        int customer_id FK "驗證成功前為 NULL"
        string auth_status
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
        boolean success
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
