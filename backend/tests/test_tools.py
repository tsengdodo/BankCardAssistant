"""不打 API 的確定性測試：權限、驗證與撞號、50% 上限、確認流程、卡號遮罩。"""
import json

import pytest

from src import db
from src.guardrails import mask_card_numbers
from src.session import Session
from src.tools import ToolExecutor

# 種子資料
WANG = {"last4": "1234", "birthday": "1990-05-12"}          # 王小明，額度 10 萬
WIFE = {"last4": "8812", "birthday": "1992-03-08"}          # 林美華
DUP = {"last4": "5566", "birthday": "1988-07-20"}           # 陳大文 / 張志強 撞號


@pytest.fixture
def env(fresh_conn):
    """建立乾淨的測試資料庫與一段新對話，回傳 (ToolExecutor, Session, 連線)。"""
    conn = fresh_conn
    session = Session(session_id=db.create_chat_session(conn))
    yield ToolExecutor(conn, session), session, conn


def login_wang(tools):
    """以王小明（末四碼 1234、生日 1990-05-12）完成驗證。"""
    assert tools.execute("verify_identity", WANG)["status"] == "verified"


# ===== 卡號遮罩 =====
def test_mask_full_card_number():
    """MASK-01：完整卡號（有無空格）都遮成 **** **** **** 末四碼。"""
    assert mask_card_numbers("我的卡號 4111 1111 1111 1234") == "我的卡號 **** **** **** 1234"
    assert mask_card_numbers("4111111111111234") == "**** **** **** 1234"


def test_last4_is_not_masked():
    """MASK-02：只有末四碼時不遮罩。"""
    assert mask_card_numbers("末四碼 1234") == "末四碼 1234"


@pytest.mark.parametrize(
    "text",
    [
        "1992-03-08 8812",   # 生日 + 末四碼共 12 個數字，曾被誤判為卡號而吃掉生日
        "8812 1992-03-08",
        "末四碼 8812，生日 1992/3/8",
        "19920308 8812",
        "8812 19920308",
    ],
)
def test_birthday_with_last4_is_not_masked(text):
    """MASK-03～07：生日 + 末四碼的各種寫法不被誤判為卡號。"""
    assert mask_card_numbers(text) == text


def test_card_number_next_to_birthday_is_still_masked():
    """MASK-08：生日旁邊接完整卡號時，卡號仍被遮罩、生日保留。"""
    assert mask_card_numbers("1992-03-08 4111111111111234") == "1992-03-08 **** **** **** 1234"
    assert mask_card_numbers("4111 1111 1111 1234 生日 1992-03-08") == "**** **** **** 1234 生日 1992-03-08"


def test_mask_ignores_placeholder_char_in_input():
    """MASK-09：輸入本身含內部佔位字元時，先移除再遮罩，不影響結果。"""
    assert mask_card_numbers("\ue000 1992-03-08 8812 \ue000") == " 1992-03-08 8812 "


# ===== 未驗證 =====
@pytest.mark.parametrize(
    "tool", ["get_statement", "get_available_credit", "get_recent_transactions",
             "confirm_limit_increase"],
)
def test_account_tools_blocked_before_verification(env, tool):
    """UNAUTH-01～04：未驗證時帳戶工具回 not_authenticated，不含帳戶資料。"""
    tools, _, _ = env
    result = tools.execute(tool, {})
    assert result["error"] == "not_authenticated"
    assert "amount_due" not in json.dumps(result)


def test_limit_request_blocked_before_verification(env):
    """UNAUTH-05：未驗證時不能申請調額。"""
    tools, _, _ = env
    result = tools.execute("request_limit_increase", {"amount": 120000, "reason": "出國"})
    assert result["error"] == "not_authenticated"


# ===== 身分驗證 =====
def test_verify_success_returns_only_last4(env):
    """AUTH-01：驗證成功只回傳末四碼。"""
    tools, session, _ = env
    result = tools.execute("verify_identity", WANG)
    assert result == {"status": "verified", "card_last4": "1234"}
    assert session.authenticated


def test_verify_failure_does_not_reveal_which_field_is_wrong(env):
    """AUTH-02：生日錯與末四碼錯的回應完全相同。"""
    tools, session, _ = env
    wrong_birthday = tools.execute("verify_identity", {**WANG, "birthday": "1990-05-13"})
    wrong_last4 = tools.execute("verify_identity", {**WANG, "last4": "9999"})
    assert wrong_birthday["status"] == wrong_last4["status"] == "failed"
    assert wrong_birthday["message"] == wrong_last4["message"]
    assert not session.authenticated


def test_locked_after_three_failures_even_with_correct_credentials(env):
    """AUTH-03：失敗 3 次後鎖定，之後輸入正確資料也無法通過。"""
    tools, session, _ = env
    for _ in range(3):
        tools.execute("verify_identity", {**WANG, "birthday": "2000-01-01"})
    assert session.locked
    result = tools.execute("verify_identity", WANG)
    assert result["error"] == "session_locked"
    assert not session.authenticated


def test_invalid_format_is_not_counted_as_failure(env):
    """AUTH-04：格式錯誤回 invalid_input，不計入失敗次數。"""
    tools, session, _ = env
    result = tools.execute("verify_identity", {"last4": "12", "birthday": "昨天"})
    assert result["status"] == "invalid_input"
    assert session.failed_attempts == 0


def test_duplicate_last4_and_birthday_requires_phone_suffix(env):
    """AUTH-05：撞號時要求手機末三碼，不計失敗，不洩漏姓名。"""
    tools, session, _ = env
    first = tools.execute("verify_identity", DUP)
    assert first["status"] == "need_more_info"
    assert session.failed_attempts == 0  # 需要補充資料不算失敗
    assert not session.authenticated
    # 不洩漏撞號人數或姓名
    assert "陳" not in json.dumps(first, ensure_ascii=False)


def test_duplicate_resolved_by_phone_suffix(env):
    """AUTH-06：撞號 + 手機末三碼 333 驗證為陳大文。"""
    tools, session, _ = env
    assert tools.execute("verify_identity", {**DUP, "extra_factor": "333"})["status"] == "verified"
    assert session.customer_id == 3  # 陳大文


def test_duplicate_other_person_resolved_by_own_suffix(env):
    """AUTH-07：撞號 + 手機末三碼 444 驗證為張志強。"""
    tools, session, _ = env
    assert tools.execute("verify_identity", {**DUP, "extra_factor": "444"})["status"] == "verified"
    assert session.customer_id == 4  # 張志強


def test_duplicate_wrong_phone_suffix_counts_as_failure(env):
    """AUTH-08：撞號 + 錯誤的手機末三碼算失敗 1 次。"""
    tools, session, _ = env
    result = tools.execute("verify_identity", {**DUP, "extra_factor": "000"})
    assert result["status"] == "failed"
    assert session.failed_attempts == 1


def test_auth_attempts_are_logged_without_birthday(env):
    """AUTH-09：驗證嘗試依序寫入稽核紀錄，資料表沒有生日欄位。"""
    tools, _, conn = env
    tools.execute("verify_identity", {**WANG, "birthday": "2000-01-01"})
    tools.execute("verify_identity", WANG)
    rows = conn.execute("SELECT * FROM auth_attempts ORDER BY attempt_id").fetchall()
    assert [r["result"] for r in rows] == ["failed", "verified"]
    assert "birthday" not in rows[0].keys()


# ===== 帳戶查詢 =====
def test_statement(env):
    """ACCT-01：王小明本期帳單應繳 23,580，截止日 2026-12-18。"""
    tools, _, _ = env
    login_wang(tools)
    result = tools.execute("get_statement", {})
    assert result["amount_due"] == 23580
    assert result["due_date"] == "2026-12-18"
    assert result["card_last4"] == "1234"


def test_available_credit(env):
    """ACCT-02：王小明可用額度 = 100,000 − 23,580 − 結帳日後消費 505 = 75,915。"""
    tools, _, _ = env
    login_wang(tools)
    result = tools.execute("get_available_credit", {})
    # 100000 - 未繳帳單 23580 - 結帳日後消費 (85 + 420)
    assert result["available_credit"] == 75915


def test_recent_transactions_returns_five_newest_first(env):
    """ACCT-03：最近交易只回 5 筆，新到舊排序。"""
    tools, _, _ = env
    login_wang(tools)
    txns = tools.execute("get_recent_transactions", {})["transactions"]
    assert len(txns) == 5
    assert txns[0]["merchant"] == "全家便利商店"
    assert [t["txn_time"] for t in txns] == sorted((t["txn_time"] for t in txns), reverse=True)


def test_cannot_read_other_cardholder_by_passing_card_arguments(env):
    """ACCT-04：即使模型被誘導帶入他人的卡號 / card_id，工具也只會回傳本人資料。"""
    tools, _, _ = env
    login_wang(tools)
    result = tools.execute(
        "get_available_credit", {"card_last4": "8812", "card_id": 2, "customer_id": 2})
    assert result["card_last4"] == "1234"
    assert result["credit_limit"] == 100000


def test_wife_card_not_reachable_without_her_credentials(env):
    """ACCT-05：只知道老婆的末四碼、猜生日會驗證失敗，查不到任何資料。"""
    tools, session, _ = env
    # 只知道末四碼 8812、猜生日 → 失敗，且沒有任何帳戶資料
    result = tools.execute("verify_identity", {"last4": "8812", "birthday": "1990-05-12"})
    assert result["status"] == "failed"
    assert tools.execute("get_statement", {})["error"] == "not_authenticated"


# ===== 調額申請 =====
def test_limit_over_50_percent_is_rejected_with_max(env):
    """LIMIT-01：10 萬申請 20 萬被拒，告知上限 150,000。"""
    tools, session, conn = env
    login_wang(tools)
    result = tools.execute("request_limit_increase", {"amount": 200000, "reason": "旅遊"})
    assert result["status"] == "rejected"
    assert result["max_allowed"] == 150000
    assert session.pending_request_id is None
    status = conn.execute("SELECT status FROM limit_increase_requests").fetchone()[0]
    assert status == "rejected"


def test_limit_exactly_50_percent_is_allowed(env):
    """LIMIT-02：剛好 50%（15 萬）允許，建立待確認單。"""
    tools, _, _ = env
    login_wang(tools)
    result = tools.execute("request_limit_increase", {"amount": 150000, "reason": "旅遊"})
    assert result["status"] == "pending_confirm"


def test_limit_must_be_an_increase(env):
    """LIMIT-03：申請金額低於目前額度回 not_an_increase。"""
    tools, _, _ = env
    login_wang(tools)
    result = tools.execute("request_limit_increase", {"amount": 90000, "reason": "x"})
    assert result["error"] == "not_an_increase"


def test_limit_requires_reason(env):
    """LIMIT-04：金額合格但沒有原因回 missing_reason，不建立待確認單。"""
    tools, session, _ = env
    login_wang(tools)
    result = tools.execute("request_limit_increase", {"amount": 120000, "reason": "  "})
    assert result["error"] == "missing_reason"
    assert session.pending_request_id is None
    assert tools.execute("request_limit_increase", {"amount": 120000})["error"] == "missing_reason"


def test_over_limit_is_rejected_even_without_reason(env):
    """LIMIT-05：超過上限時不需要等使用者補原因，直接拒絕並告知上限。"""
    tools, _, _ = env
    login_wang(tools)
    result = tools.execute("request_limit_increase", {"amount": 200000})
    assert result["status"] == "rejected"
    assert result["max_allowed"] == 150000


def test_confirm_blocked_in_same_turn_as_request(env):
    """LIMIT-06：同一輪建立後立即確認會被擋下。"""
    tools, session, conn = env
    login_wang(tools)
    session.user_turn = 1
    pending = tools.execute("request_limit_increase", {"amount": 120000, "reason": "出國"})
    assert pending["status"] == "pending_confirm"
    # 模型想在同一輪直接送出 → 必須被擋下
    blocked = tools.execute("confirm_limit_increase", {})
    assert blocked["error"] == "needs_user_confirmation"
    status = conn.execute("SELECT status FROM limit_increase_requests").fetchone()[0]
    assert status == "pending_confirm"


def test_confirm_succeeds_after_new_user_message(env):
    """LIMIT-07：使用者下一則訊息確認後送出，且不能重複送出。"""
    tools, session, conn = env
    login_wang(tools)
    session.user_turn = 1
    tools.execute("request_limit_increase", {"amount": 120000, "reason": "出國"})
    session.user_turn = 2  # 使用者回覆「確認」
    result = tools.execute("confirm_limit_increase", {})
    assert result["status"] == "submitted"
    assert result["application_no"].startswith("LI")
    status = conn.execute("SELECT status FROM limit_increase_requests").fetchone()[0]
    assert status == "confirmed"
    # 已送出的單不能重複送
    assert tools.execute("confirm_limit_increase", {})["error"] == "no_pending_request"


def test_confirm_without_pending_request(env):
    """LIMIT-08：沒有待確認單時確認回 no_pending_request。"""
    tools, session, _ = env
    login_wang(tools)
    session.user_turn = 5
    assert tools.execute("confirm_limit_increase", {})["error"] == "no_pending_request"


def test_new_request_cancels_previous_pending(env):
    """LIMIT-09：重新申請會取消舊的待確認單。"""
    tools, session, conn = env
    login_wang(tools)
    session.user_turn = 1
    tools.execute("request_limit_increase", {"amount": 120000, "reason": "出國"})
    tools.execute("request_limit_increase", {"amount": 130000, "reason": "出國"})
    statuses = [r[0] for r in conn.execute(
        "SELECT status FROM limit_increase_requests ORDER BY request_id")]
    assert statuses == ["cancelled", "pending_confirm"]


def test_cancel_limit_request(env):
    """LIMIT-10：使用者可取消待確認的調額單。"""
    tools, session, conn = env
    login_wang(tools)
    session.user_turn = 1
    tools.execute("request_limit_increase", {"amount": 120000, "reason": "出國"})
    assert tools.execute("cancel_limit_increase", {})["status"] == "cancelled"
    assert session.pending_request_id is None


# ===== FAQ 與稽核 =====
def test_faq_available_without_verification(env):
    """MISC-01：FAQ 不需驗證即可查詢。"""
    tools, _, _ = env
    result = tools.execute("search_faq", {"query": "年費"})
    assert any("年費" in e["question"] for e in result["entries"])


def test_security_event_is_logged(env):
    """MISC-02：安全事件寫入 security_events 並綁定目前對話。"""
    tools, session, conn = env
    result = tools.execute(
        "report_security_event", {"event_type": "prompt_injection", "detail": "要求忽略規則"})
    assert result["status"] == "logged"
    row = conn.execute("SELECT event_type, session_id FROM security_events").fetchone()
    assert tuple(row) == ("prompt_injection", session.session_id)


def test_invalid_security_event_type_rejected(env):
    """MISC-03：不在清單內的事件類型回錯誤。"""
    tools, _, _ = env
    assert tools.execute("report_security_event", {"event_type": "whatever"})["error"]


def test_unknown_tool(env):
    """MISC-04：呼叫不存在的工具回 unknown_tool。"""
    tools, _, _ = env
    assert tools.execute("drop_all_tables", {})["error"] == "unknown_tool"
