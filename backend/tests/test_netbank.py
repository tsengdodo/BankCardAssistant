"""網銀登入：密碼雜湊、工具層承接登入與選卡、API 的 cookie 流程（不呼叫真實 Claude API）。"""
import copy
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import api
from db import seed
from src import db
from src.agent import ChatAgent
from src.passwords import hash_password, verify_password
from src.prompts import status_note
from src.session import Session
from src.tools import ToolExecutor

from conftest import test_database_url

WANG_LOGIN = {"national_id": "A123456789", "username": "wang1234", "password": "Test@1234"}
LIN_LOGIN = {"national_id": "B223456782", "username": "lin8812", "password": "Test@1234"}
WANG_ID, CHOU_ID = 1, 5          # 周雅婷有兩張卡：7788、9900


# ===== 密碼與種子資料 =====
def test_password_hash_roundtrip():
    stored = hash_password("Test@1234", iterations=1000)
    assert stored.startswith("pbkdf2_sha256$1000$")
    assert "Test@1234" not in stored
    assert verify_password("Test@1234", stored)
    assert not verify_password("test@1234", stored)
    assert not verify_password("Test@1234", "garbage")


def test_same_password_gets_different_salt():
    assert hash_password("x", iterations=1000) != hash_password("x", iterations=1000)


def test_seed_national_ids_are_valid():
    accounts = seed.NETBANK_ACCOUNTS + seed.generate_netbank_accounts(6, seed.EXTRA_CUSTOMER_COUNT)
    assert all(seed.is_valid_national_id(a[1]) for a in accounts)
    assert not seed.is_valid_national_id("A123456788")


# ===== 工具層：承接登入、選卡、撤銷 =====
@pytest.fixture
def env(fresh_conn):
    session = Session(session_id=db.create_chat_session(fresh_conn))
    return ToolExecutor(fresh_conn, session), session, fresh_conn


def login(tools, customer_id):
    """建立真實的網銀 session（chat_sessions 有外鍵指向它）再承接到對話。"""
    account_id = tools.conn.execute(
        "SELECT account_id FROM netbank_accounts WHERE customer_id = %s", (customer_id,)
    ).fetchone()[0]
    nb_id = db.create_netbank_session(tools.conn, account_id, f"hash-{customer_id}")
    tools.apply_netbank_login(customer_id, nb_id)


def test_netbank_login_with_single_card_skips_verification(env):
    tools, session, _ = env
    login(tools, WANG_ID)
    assert session.authenticated and session.auth_method == "netbank"
    assert tools.execute("verify_identity", {"last4": "1234", "birthday": "1990-05-12"})["status"] \
        == "already_verified"
    assert tools.execute("get_statement", {})["amount_due"] == 23580


def test_multi_card_login_requires_card_selection(env):
    tools, session, _ = env
    login(tools, CHOU_ID)
    assert session.card_id is None
    for tool in ["get_statement", "get_available_credit", "get_recent_transactions"]:
        assert tools.execute(tool, {})["error"] == "card_not_selected"
    assert tools.execute("request_limit_increase", {"amount": 160000})["error"] == "card_not_selected"

    cards = tools.execute("list_my_cards", {})["cards"]
    assert [c["card_last4"] for c in cards] == ["7788", "9900"]
    assert tools.execute("select_card", {"last4": "9900"})["status"] == "selected"
    assert tools.execute("get_statement", {})["amount_due"] == 4650


def test_cannot_select_someone_elses_card(env):
    tools, _, _ = env
    login(tools, CHOU_ID)
    assert tools.execute("select_card", {"last4": "1234"})["error"] == "card_not_found"
    # 模型塞進 card_id 也會被丟棄
    assert tools.execute("select_card", {"last4": "1234", "card_id": 1})["error"] == "card_not_found"


def test_card_verified_session_only_sees_verified_card(env):
    tools, _, _ = env
    tools.execute("verify_identity", {"last4": "7788", "birthday": "1995-11-03"})
    cards = tools.execute("list_my_cards", {})["cards"]
    assert [c["card_last4"] for c in cards] == ["7788"]
    assert tools.execute("select_card", {"last4": "9900"})["error"] == "card_not_found"


def test_switching_card_cancels_pending_request(env):
    tools, session, conn = env
    login(tools, CHOU_ID)
    tools.execute("select_card", {"last4": "7788"})
    tools.execute("request_limit_increase", {"amount": 200000, "reason": "出國"})
    tools.execute("select_card", {"last4": "9900"})
    assert session.pending_request_id is None
    assert conn.execute("SELECT status FROM limit_increase_requests").fetchone()[0] == "cancelled"


def test_revoke_removes_access_and_cancels_pending(env):
    tools, session, conn = env
    login(tools, WANG_ID)
    tools.execute("request_limit_increase", {"amount": 120000, "reason": "出國"})
    assert tools.revoke_netbank_login() is True
    assert not session.authenticated and session.customer_id is None
    assert tools.execute("get_statement", {})["error"] == "not_authenticated"
    assert conn.execute("SELECT status FROM limit_increase_requests").fetchone()[0] == "cancelled"
    row = conn.execute("SELECT auth_status, auth_method FROM chat_sessions").fetchone()
    assert tuple(row) == ("unauthenticated", None)


def test_revoke_does_not_touch_card_verified_session(env):
    tools, session, _ = env
    tools.execute("verify_identity", {"last4": "1234", "birthday": "1990-05-12"})
    assert tools.revoke_netbank_login() is False
    assert session.authenticated


def test_status_note_reflects_session():
    s = Session()
    assert status_note(s) == ""
    s.authenticated, s.auth_method, s.card_id = True, "netbank", None
    assert "已登入網路銀行" in status_note(s) and "list_my_cards" in status_note(s)
    s.card_id = 1
    assert "list_my_cards" not in status_note(s)
    s.authenticated, s.auth_method, s.netbank_revoked = False, None, True
    assert "已登出或逾時" in status_note(s)


# ===== API：登入、登出、對話承接 =====
def _reply(*blocks, stop="end_turn"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop)


def _text(t):
    return SimpleNamespace(type="text", text=t)


def _tool_use(id_, name, **inp):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=inp)


class FakeClient:
    """每次呼叫都先查帳單再回覆文字，記錄送出的 system prompt 與工具結果。"""

    def __init__(self):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        if kwargs["messages"][-1]["role"] == "user" and isinstance(kwargs["messages"][-1]["content"], str):
            return _reply(_tool_use(f"t{len(self.calls)}", "get_statement"), stop="tool_use")
        return _reply(_text("好的"))

    def last_tool_result(self):
        return json.loads(self.calls[-1]["messages"][-1]["content"][0]["content"])


@pytest.fixture
def client(fresh_conn, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_database_url())
    fake = FakeClient()
    monkeypatch.setattr(api, "ChatAgent", lambda conn: ChatAgent(conn, client=fake))
    api._sessions.clear()
    with TestClient(api.app) as c:
        c.fake = fake
        c.conn = fresh_conn
        yield c
    api._sessions.clear()


def test_login_sets_httponly_cookie_and_me(client):
    res = client.post("/api/auth/login", json=WANG_LOGIN)
    assert res.status_code == 200 and res.json() == {"logged_in": True, "name_masked": "王*明"}
    cookie = res.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api" in cookie
    assert client.get("/api/auth/me").json()["logged_in"] is True
    token_hash = client.conn.execute("SELECT token_hash FROM netbank_sessions").fetchone()[0]
    assert client.cookies.get("nb_session") not in token_hash


@pytest.mark.parametrize("override", [
    {"password": "wrong"},
    {"national_id": "A123456780"},
    {"username": "nobody"},
    {"national_id": "不合格式"},
])
def test_login_failures_share_one_message(client, override):
    res = client.post("/api/auth/login", json={**WANG_LOGIN, **override})
    assert res.status_code == 401
    assert res.json()["detail"] == api.LOGIN_FAILED_MESSAGE
    assert client.get("/api/auth/me").json() == {"logged_in": False, "name_masked": None}


def test_five_failures_lock_account_and_no_password_logged(client):
    for _ in range(4):
        assert client.post("/api/auth/login", json={**WANG_LOGIN, "password": "bad"}).status_code == 401
    assert client.post("/api/auth/login", json={**WANG_LOGIN, "password": "bad"}).status_code == 423
    assert client.post("/api/auth/login", json=WANG_LOGIN).status_code == 423   # 密碼正確也不行
    results = [r[0] for r in client.conn.execute(
        "SELECT result FROM login_attempts ORDER BY attempt_id")]
    assert results == ["failed"] * 4 + ["locked", "locked"]
    columns = [r[0] for r in client.conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'login_attempts'")]
    assert not any("password" in c for c in columns)


def test_success_resets_failure_count(client):
    client.post("/api/auth/login", json={**WANG_LOGIN, "password": "bad"})
    client.post("/api/auth/login", json=WANG_LOGIN)
    assert client.conn.execute(
        "SELECT failed_attempts FROM netbank_accounts WHERE customer_id = 1").fetchone()[0] == 0


def test_logout_revokes_token(client):
    client.post("/api/auth/login", json=WANG_LOGIN)
    token = client.cookies.get("nb_session")
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("nb_session", token, path="/api")   # 就算偷留舊 token 也無效
    assert client.get("/api/auth/me").json()["logged_in"] is False


def test_expired_login_is_rejected(client):
    client.post("/api/auth/login", json=WANG_LOGIN)
    client.conn.execute("UPDATE netbank_sessions SET expires_at = now() - interval '1 second'")
    assert client.get("/api/auth/me").json()["logged_in"] is False


def test_chat_uses_login_without_verification(client):
    client.post("/api/auth/login", json=WANG_LOGIN)
    client.post("/api/chat", json={"message": "我這期帳單多少"})
    assert client.fake.last_tool_result()["amount_due"] == 23580
    assert "已登入網路銀行" in client.fake.calls[0]["system"]


def test_chat_loses_access_after_logout(client):
    client.post("/api/auth/login", json=WANG_LOGIN)
    sid = client.post("/api/chat", json={"message": "帳單"}).json()["session_id"]
    client.post("/api/auth/logout")
    client.post("/api/chat", json={"session_id": sid, "message": "再查一次"})
    assert client.fake.last_tool_result()["error"] == "not_authenticated"
    assert "已登出或逾時" in client.fake.calls[-1]["system"]


def test_chat_without_login_still_requires_verification(client):
    client.post("/api/chat", json={"message": "帳單"})
    assert client.fake.last_tool_result()["error"] == "not_authenticated"


def test_different_cardholder_login_starts_new_chat(client):
    client.post("/api/auth/login", json=WANG_LOGIN)
    sid = client.post("/api/chat", json={"message": "帳單"}).json()["session_id"]
    client.post("/api/auth/login", json=LIN_LOGIN)
    res = client.post("/api/chat", json={"session_id": sid, "message": "帳單"}).json()
    assert res["session_reset"] is True and res["session_id"] != sid
    assert client.fake.last_tool_result()["amount_due"] == 58200   # 林美華的帳單
