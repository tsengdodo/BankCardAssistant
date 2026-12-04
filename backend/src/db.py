"""SQLite 連線與查詢函式。所有 SQL 集中在這個檔案。"""
import json
import sqlite3
from pathlib import Path
from typing import List, Optional

from src.session import Session

DB_PATH = Path(__file__).resolve().parent.parent / "db" / "bank.db"


def get_connection(db_path: Path = DB_PATH, check_same_thread: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ===== 身分驗證 =====
def find_verification_candidates(conn, last4: str, birthday: str) -> List[sqlite3.Row]:
    """依末四碼 + 生日找候選持卡人（同一人有多張同末四碼的卡時只取第一張）。"""
    return conn.execute(
        """
        SELECT cu.customer_id, MIN(c.card_id) AS card_id, cu.phone
        FROM customers cu JOIN cards c ON c.customer_id = cu.customer_id
        WHERE c.card_last4 = ? AND cu.birthday = ? AND c.status = 'active'
        GROUP BY cu.customer_id
        """,
        (last4, birthday),
    ).fetchall()


# ===== 帳戶查詢 =====
def get_card(conn, card_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM cards WHERE card_id = ?", (card_id,)).fetchone()


def get_latest_statement(conn, card_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM statements WHERE card_id = ? ORDER BY period_end DESC LIMIT 1",
        (card_id,),
    ).fetchone()


def get_recent_transactions(conn, card_id: int, limit: int = 5) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT merchant, category, amount, currency, txn_time, status "
        "FROM transactions WHERE card_id = ? ORDER BY txn_time DESC LIMIT ?",
        (card_id, limit),
    ).fetchall()


def get_available_credit(conn, card_id: int) -> Optional[dict]:
    """可用額度 = 額度 - 未繳帳單 - 帳單結算日後的新增消費。"""
    card = get_card(conn, card_id)
    if card is None:
        return None
    stmt = get_latest_statement(conn, card_id)
    unpaid = stmt["amount_due"] if stmt and stmt["paid_status"] != "paid" else 0
    since = stmt["period_end"] if stmt else "0000-00-00"
    new_spend = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM transactions "
        "WHERE card_id = ? AND status = 'posted' AND date(txn_time) > ?",
        (card_id, since),
    ).fetchone()[0]
    return {
        "credit_limit": card["credit_limit"],
        "available_credit": card["credit_limit"] - unpaid - new_spend,
    }


# ===== 調額申請 =====
def create_limit_request(conn, card_id, session_id, original_limit, requested_limit,
                         max_allowed, reason, status) -> int:
    cur = conn.execute(
        "INSERT INTO limit_increase_requests (card_id, session_id, original_limit, "
        "requested_limit, max_allowed, reason, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (card_id, session_id, original_limit, requested_limit, max_allowed, reason, status),
    )
    conn.commit()
    return cur.lastrowid


def get_limit_request(conn, request_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM limit_increase_requests WHERE request_id = ?", (request_id,)
    ).fetchone()


def set_limit_request_status(conn, request_id: int, status: str) -> None:
    confirmed = ", confirmed_at = datetime('now')" if status == "confirmed" else ""
    conn.execute(
        f"UPDATE limit_increase_requests SET status = ?{confirmed} WHERE request_id = ?",
        (status, request_id),
    )
    conn.commit()


# ===== FAQ =====
def get_all_faq(conn) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT c.name AS category, e.question, e.answer "
        "FROM faq_entries e JOIN faq_categories c ON c.category_id = e.category_id "
        "ORDER BY c.category_id, e.faq_id"
    ).fetchall()


# ===== 對話與稽核紀錄 =====
def create_chat_session(conn) -> int:
    cur = conn.execute("INSERT INTO chat_sessions DEFAULT VALUES")
    conn.commit()
    return cur.lastrowid


def sync_chat_session(conn, session: Session) -> None:
    conn.execute(
        "UPDATE chat_sessions SET customer_id = ?, auth_status = ?, failed_attempts = ? "
        "WHERE session_id = ?",
        (session.customer_id, session.auth_status, session.failed_attempts, session.session_id),
    )
    conn.commit()


def end_chat_session(conn, session_id: int) -> None:
    conn.execute(
        "UPDATE chat_sessions SET ended_at = datetime('now') WHERE session_id = ?",
        (session_id,),
    )
    conn.commit()


def log_message(conn, session_id: int, role: str, content: str) -> int:
    """content 必須是已遮罩的文字。"""
    cur = conn.execute(
        "INSERT INTO chat_messages (session_id, role, content) VALUES (?, ?, ?)",
        (session_id, role, content),
    )
    conn.commit()
    return cur.lastrowid


def log_tool_call(conn, message_id: Optional[int], tool_name: str, tool_input: dict,
                  tool_output: dict, success: bool) -> None:
    if message_id is None:
        return
    conn.execute(
        "INSERT INTO tool_calls (message_id, tool_name, input_json, output_json, success) "
        "VALUES (?, ?, ?, ?, ?)",
        (message_id, tool_name,
         json.dumps(tool_input, ensure_ascii=False),
         json.dumps(tool_output, ensure_ascii=False),
         1 if success else 0),
    )
    conn.commit()


def log_auth_attempt(conn, session_id: int, input_last4: Optional[str], result: str) -> None:
    conn.execute(
        "INSERT INTO auth_attempts (session_id, input_last4, result) VALUES (?, ?, ?)",
        (session_id, input_last4, result),
    )
    conn.commit()


def log_security_event(conn, session_id: int, event_type: str, detail: Optional[str],
                       message_id: Optional[int] = None) -> None:
    conn.execute(
        "INSERT INTO security_events (session_id, message_id, event_type, detail) "
        "VALUES (?, ?, ?, ?)",
        (session_id, message_id, event_type, detail),
    )
    conn.commit()
