-- PostgreSQL schema。由 db/seed.py 執行（會先清空 public schema）。

-- ===== 使用者與帳戶 =====
CREATE TABLE IF NOT EXISTS customers (
    customer_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        TEXT NOT NULL,
    birthday    DATE NOT NULL,
    phone       TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 只存末四碼，不存完整卡號；末四碼不保證唯一，故不設唯一限制
CREATE TABLE IF NOT EXISTS cards (
    card_id       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id   INTEGER NOT NULL REFERENCES customers(customer_id),
    card_last4    TEXT NOT NULL CHECK (length(card_last4) = 4),
    product_name  TEXT NOT NULL,
    credit_limit  INTEGER NOT NULL CHECK (credit_limit > 0),
    status        TEXT NOT NULL DEFAULT 'active',
    statement_day INTEGER NOT NULL,
    due_day       INTEGER NOT NULL,
    annual_fee    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_cards_last4 ON cards(card_last4);

CREATE TABLE IF NOT EXISTS statements (
    statement_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    card_id      INTEGER NOT NULL REFERENCES cards(card_id),
    period_start DATE NOT NULL,
    period_end   DATE NOT NULL,
    amount_due   INTEGER NOT NULL,
    min_payment  INTEGER NOT NULL,
    due_date     DATE NOT NULL,
    paid_status  TEXT NOT NULL DEFAULT 'unpaid'
);

CREATE TABLE IF NOT EXISTS transactions (
    txn_id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    card_id  INTEGER NOT NULL REFERENCES cards(card_id),
    merchant TEXT NOT NULL,
    category TEXT NOT NULL,
    amount   INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'TWD',
    txn_time TIMESTAMP NOT NULL,
    status   TEXT NOT NULL DEFAULT 'posted'
);
CREATE INDEX IF NOT EXISTS idx_txn_card_time ON transactions(card_id, txn_time DESC);

-- ===== 網路銀行登入 =====
-- 密碼與 session token 只存雜湊；失敗 5 次鎖定（locked_at 非 NULL）
CREATE TABLE IF NOT EXISTS netbank_accounts (
    account_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id     INTEGER NOT NULL UNIQUE REFERENCES customers(customer_id),
    national_id     TEXT NOT NULL UNIQUE CHECK (national_id ~ '^[A-Z][12][0-9]{8}$'),
    username        TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,             -- pbkdf2_sha256$迭代次數$salt$hash
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_at       TIMESTAMPTZ,
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS netbank_sessions (
    netbank_session_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id         INTEGER NOT NULL REFERENCES netbank_accounts(account_id),
    token_hash         TEXT NOT NULL UNIQUE,   -- cookie token 的 SHA-256
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at         TIMESTAMPTZ NOT NULL,   -- 閒置到期時間，每次有效請求往後延
    revoked_at         TIMESTAMPTZ             -- 登出時寫入
);

-- 不存密碼；找不到帳號時 account_id 為 NULL
CREATE TABLE IF NOT EXISTS login_attempts (
    attempt_id     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id     INTEGER REFERENCES netbank_accounts(account_id),
    input_username TEXT,
    result         TEXT NOT NULL CHECK (result IN ('success', 'failed', 'locked')),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ===== 對話紀錄 =====
CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id     INTEGER REFERENCES customers(customer_id),  -- 驗證成功前為 NULL
    auth_status     TEXT NOT NULL DEFAULT 'unauthenticated',    -- unauthenticated / need_more_info / authenticated / locked
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    auth_method     TEXT CHECK (auth_method IN ('card_verification', 'netbank')),  -- 未驗證為 NULL
    netbank_session_id INTEGER REFERENCES netbank_sessions(netbank_session_id),  -- 網銀登入承接時才有值
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at        TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS chat_messages (
    message_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES chat_sessions(session_id),
    role       TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content    TEXT NOT NULL,                                   -- 寫入前已遮罩
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tool_calls (
    tool_call_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id   INTEGER NOT NULL REFERENCES chat_messages(message_id),
    tool_name    TEXT NOT NULL,
    input_json   TEXT,
    output_json  TEXT,
    success      INTEGER NOT NULL DEFAULT 1,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ===== 業務流程 =====
CREATE TABLE IF NOT EXISTS limit_increase_requests (
    request_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    card_id         INTEGER NOT NULL REFERENCES cards(card_id),
    session_id      INTEGER NOT NULL REFERENCES chat_sessions(session_id),
    original_limit  INTEGER NOT NULL,
    requested_limit INTEGER NOT NULL,
    max_allowed     INTEGER NOT NULL,
    reason          TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending_confirm'
                    CHECK (status IN ('pending_confirm', 'confirmed', 'rejected', 'cancelled')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    confirmed_at    TIMESTAMPTZ
);

-- ===== 安全稽核 =====
-- 只存輸入的末四碼與結果，不存使用者輸入的生日
CREATE TABLE IF NOT EXISTS auth_attempts (
    attempt_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES chat_sessions(session_id),
    input_last4 TEXT,
    result      TEXT NOT NULL CHECK (result IN ('verified', 'need_more_info', 'failed')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS security_events (
    event_id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES chat_sessions(session_id),
    message_id INTEGER REFERENCES chat_messages(message_id),
    event_type TEXT NOT NULL,   -- prompt_injection / other_customer_access / off_topic
    detail     TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ===== 知識庫 =====
CREATE TABLE IF NOT EXISTS faq_categories (
    category_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS faq_entries (
    faq_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES faq_categories(category_id),
    question    TEXT NOT NULL,
    answer      TEXT NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
