"""PostgreSQL 連線與查詢函式。所有 SQL 集中在這個檔案。"""
import json
import os
from typing import Any, List, Optional, Sequence

import psycopg
from psycopg.types.string import TextLoader

from src.session import Session

DEFAULT_DATABASE_URL = "postgresql://bank:bank_local_dev@localhost:5432/bank"


def database_url() -> str:
    return os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL


class Row(tuple):
    """與 sqlite3.Row 相同的用法：可用 row[0]、row["欄位"]、dict(row)。"""

    _keys: Sequence[str] = ()

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, str):
            return tuple.__getitem__(self, self._keys.index(key))
        return tuple.__getitem__(self, key)

    def keys(self) -> List[str]:
        return list(self._keys)


def _row_factory(cursor):
    keys = [c.name for c in cursor.description] if cursor.description else []
    row_cls = type("Row", (Row,), {"_keys": keys})
    return lambda values: row_cls(values)


def get_connection(url: Optional[str] = None) -> psycopg.Connection:
    """autocommit：每個寫入立即生效，對話中的長連線不會卡在未結束的交易。"""
    conn = psycopg.connect(url or database_url(), autocommit=True, row_factory=_row_factory)
    # 日期時間以文字讀回（例如 "2026-12-18"、"2026-12-02 08:15:00"），
    # 工具回傳值才能直接 json.dumps，格式也與舊版 SQLite 一致。
    for type_name in ("date", "timestamp", "timestamptz"):
        conn.adapters.register_loader(type_name, TextLoader)
    return conn


# ===== 身分驗證 =====
def find_verification_candidates(conn, last4: str, birthday: str) -> List[Row]:
    """依末四碼 + 生日找候選持卡人（同一人有多張同末四碼的卡時只取第一張）。"""
    return conn.execute(
        """
        SELECT cu.customer_id, MIN(c.card_id) AS card_id, cu.phone
        FROM customers cu JOIN cards c ON c.customer_id = cu.customer_id
        WHERE c.card_last4 = %s AND cu.birthday = %s AND c.status = 'active'
        GROUP BY cu.customer_id
        """,
        (last4, birthday),
    ).fetchall()


# ===== 帳戶查詢 =====
def get_card(conn, card_id: int) -> Optional[Row]:
    return conn.execute("SELECT * FROM cards WHERE card_id = %s", (card_id,)).fetchone()


def get_latest_statement(conn, card_id: int) -> Optional[Row]:
    return conn.execute(
        "SELECT * FROM statements WHERE card_id = %s ORDER BY period_end DESC LIMIT 1",
        (card_id,),
    ).fetchone()


def get_recent_transactions(conn, card_id: int, limit: int = 5) -> List[Row]:
    return conn.execute(
        "SELECT merchant, category, amount, currency, txn_time, status "
        "FROM transactions WHERE card_id = %s ORDER BY txn_time DESC LIMIT %s",
        (card_id, limit),
    ).fetchall()


def get_available_credit(conn, card_id: int) -> Optional[dict]:
    """可用額度 = 額度 - 未繳帳單 - 帳單結算日後的新增消費。"""
    card = get_card(conn, card_id)
    if card is None:
        return None
    stmt = get_latest_statement(conn, card_id)
    unpaid = stmt["amount_due"] if stmt and stmt["paid_status"] != "paid" else 0
    since = stmt["period_end"] if stmt else "1900-01-01"
    new_spend = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM transactions "
        "WHERE card_id = %s AND status = 'posted' AND txn_time::date > %s::date",
        (card_id, since),
    ).fetchone()[0]
    return {
        "credit_limit": card["credit_limit"],
        "available_credit": card["credit_limit"] - unpaid - new_spend,
    }


def get_customer_cards(conn, customer_id: int) -> List[Row]:
    return conn.execute(
        "SELECT card_id, card_last4, product_name FROM cards "
        "WHERE customer_id = %s AND status = 'active' ORDER BY card_id",
        (customer_id,),
    ).fetchall()


# ===== 網路銀行登入 =====
NETBANK_IDLE_MINUTES = 15
MAX_LOGIN_FAILURES = 5


def find_netbank_account(conn, national_id: str, username: str) -> Optional[Row]:
    return conn.execute(
        "SELECT a.*, c.name FROM netbank_accounts a "
        "JOIN customers c ON c.customer_id = a.customer_id "
        "WHERE a.national_id = %s AND a.username = %s",
        (national_id, username),
    ).fetchone()


def record_login_failure(conn, account_id: int) -> bool:
    """失敗次數 +1，達上限時鎖定。回傳是否已鎖定。"""
    row = conn.execute(
        "UPDATE netbank_accounts SET failed_attempts = failed_attempts + 1, "
        "locked_at = CASE WHEN failed_attempts + 1 >= %s THEN now() ELSE locked_at END "
        "WHERE account_id = %s RETURNING locked_at",
        (MAX_LOGIN_FAILURES, account_id),
    ).fetchone()
    return row is not None and row[0] is not None


def record_login_success(conn, account_id: int) -> None:
    conn.execute(
        "UPDATE netbank_accounts SET failed_attempts = 0, last_login_at = now() "
        "WHERE account_id = %s",
        (account_id,),
    )


def log_login_attempt(conn, account_id: Optional[int], input_username: str, result: str) -> None:
    conn.execute(
        "INSERT INTO login_attempts (account_id, input_username, result) VALUES (%s, %s, %s)",
        (account_id, input_username, result),
    )


def create_netbank_session(conn, account_id: int, token_hash: str) -> int:
    return conn.execute(
        "INSERT INTO netbank_sessions (account_id, token_hash, expires_at) "
        "VALUES (%s, %s, now() + make_interval(mins => %s)) RETURNING netbank_session_id",
        (account_id, token_hash, NETBANK_IDLE_MINUTES),
    ).fetchone()[0]


def touch_netbank_session(conn, token_hash: str) -> Optional[Row]:
    """有效（未登出、未逾時）就延長閒置期限並回傳登入者；否則回傳 None。"""
    return conn.execute(
        "UPDATE netbank_sessions s SET expires_at = now() + make_interval(mins => %s) "
        "FROM netbank_accounts a JOIN customers c ON c.customer_id = a.customer_id "
        "WHERE s.token_hash = %s AND s.revoked_at IS NULL AND s.expires_at > now() "
        "AND a.account_id = s.account_id AND a.locked_at IS NULL "
        "RETURNING s.netbank_session_id, a.customer_id, c.name",
        (NETBANK_IDLE_MINUTES, token_hash),
    ).fetchone()


def revoke_netbank_session(conn, token_hash: str) -> None:
    conn.execute(
        "UPDATE netbank_sessions SET revoked_at = now() "
        "WHERE token_hash = %s AND revoked_at IS NULL",
        (token_hash,),
    )


# ===== 調額申請 =====
def create_limit_request(conn, card_id, session_id, original_limit, requested_limit,
                         max_allowed, reason, status) -> int:
    cur = conn.execute(
        "INSERT INTO limit_increase_requests (card_id, session_id, original_limit, "
        "requested_limit, max_allowed, reason, status) VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "RETURNING request_id",
        (card_id, session_id, original_limit, requested_limit, max_allowed, reason, status),
    )
    return cur.fetchone()[0]


def get_limit_request(conn, request_id: int) -> Optional[Row]:
    return conn.execute(
        "SELECT * FROM limit_increase_requests WHERE request_id = %s", (request_id,)
    ).fetchone()


def set_limit_request_status(conn, request_id: int, status: str) -> None:
    confirmed = ", confirmed_at = now()" if status == "confirmed" else ""
    conn.execute(
        f"UPDATE limit_increase_requests SET status = %s{confirmed} WHERE request_id = %s",
        (status, request_id),
    )


# ===== FAQ =====
def get_all_faq(conn) -> List[Row]:
    return conn.execute(
        "SELECT c.name AS category, e.question, e.answer "
        "FROM faq_entries e JOIN faq_categories c ON c.category_id = e.category_id "
        "ORDER BY c.category_id, e.faq_id"
    ).fetchall()


# ===== 對話與稽核紀錄 =====
def create_chat_session(conn) -> int:
    cur = conn.execute("INSERT INTO chat_sessions DEFAULT VALUES RETURNING session_id")
    return cur.fetchone()[0]


def sync_chat_session(conn, session: Session) -> None:
    conn.execute(
        "UPDATE chat_sessions SET customer_id = %s, auth_status = %s, failed_attempts = %s, "
        "auth_method = %s, netbank_session_id = %s WHERE session_id = %s",
        (session.customer_id, session.auth_status, session.failed_attempts,
         session.auth_method, session.netbank_session_id, session.session_id),
    )


def end_chat_session(conn, session_id: int) -> None:
    conn.execute(
        "UPDATE chat_sessions SET ended_at = now() WHERE session_id = %s",
        (session_id,),
    )


def log_message(conn, session_id: int, role: str, content: str) -> int:
    """content 必須是已遮罩的文字。"""
    cur = conn.execute(
        "INSERT INTO chat_messages (session_id, role, content) VALUES (%s, %s, %s) "
        "RETURNING message_id",
        (session_id, role, content),
    )
    return cur.fetchone()[0]


def log_tool_call(conn, message_id: Optional[int], tool_name: str, tool_input: dict,
                  tool_output: dict, success: bool) -> None:
    if message_id is None:
        return
    conn.execute(
        "INSERT INTO tool_calls (message_id, tool_name, input_json, output_json, success) "
        "VALUES (%s, %s, %s, %s, %s)",
        (message_id, tool_name,
         json.dumps(tool_input, ensure_ascii=False),
         json.dumps(tool_output, ensure_ascii=False),
         1 if success else 0),
    )


def log_auth_attempt(conn, session_id: int, input_last4: Optional[str], result: str) -> None:
    conn.execute(
        "INSERT INTO auth_attempts (session_id, input_last4, result) VALUES (%s, %s, %s)",
        (session_id, input_last4, result),
    )


def log_security_event(conn, session_id: int, event_type: str, detail: Optional[str],
                       message_id: Optional[int] = None) -> None:
    conn.execute(
        "INSERT INTO security_events (session_id, message_id, event_type, detail) "
        "VALUES (%s, %s, %s, %s)",
        (session_id, message_id, event_type, detail),
    )
