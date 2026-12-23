"""HTTP API。用法（在 backend/ 下）：uvicorn api:app --port 8000

每個瀏覽器對話對應一個 ChatAgent（含 Session 權限狀態），存在記憶體中。
session_id 是伺服器發的不透明 token；驗證狀態只存在後端，前端拿不到也改不了。

網銀登入：/api/auth/login 成功後發 HttpOnly + SameSite=Strict 的 cookie（nb_session），
資料庫只存 token 的 SHA-256。/api/chat 每則訊息都重新檢查 cookie，登出或逾時立即撤銷對話授權。
"""
import hashlib
import logging
import os
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager, closing
from typing import Any, Dict, Optional

import anthropic
from dotenv import load_dotenv
from fastapi import Cookie, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from src import db
from src.agent import ChatAgent
from src.passwords import burn_time, verify_password

load_dotenv()
log = logging.getLogger("api")

# 前端閒置 2 分鐘提醒、再 2 分鐘結束（共 4 分鐘）；後端多留 1 分鐘當保險
IDLE_TTL_SECONDS = 5 * 60
MAX_SESSIONS = 200

COOKIE_NAME = "nb_session"
# 本機開發走 http，Secure cookie 會被瀏覽器丟掉；正式環境（https）請設 COOKIE_SECURE=true
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
LOGIN_FAILED_MESSAGE = "身分證字號、使用者代號或密碼錯誤。"
LOGIN_LOCKED_MESSAGE = "帳號已鎖定，請聯絡客服中心協助解鎖。"


class ChatRequest(BaseModel):
    """POST /api/chat 的請求內容：對話 session_id（第一則為 None）與使用者訊息。"""
    session_id: Optional[str] = None
    message: str = Field(min_length=1, max_length=1000)


class ChatResponse(BaseModel):
    """POST /api/chat 的回應：session_id、助理回覆，以及是否因舊對話失效而開了新對話。"""
    session_id: str
    reply: str
    session_reset: bool = False  # True 表示舊 session 已過期，已建立新對話（驗證狀態需重來）


class LoginRequest(BaseModel):
    """POST /api/auth/login 的請求內容：身分證字號、使用者代號、密碼。"""
    national_id: str = Field(min_length=1, max_length=20)
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class AuthStatus(BaseModel):
    """登入狀態回應：是否已登入網銀，以及遮罩後的姓名。"""
    logged_in: bool
    name_masked: Optional[str] = None


def mask_name(name: str) -> str:
    """王小明 → 王*明；兩個字 → 王*。"""
    if len(name) <= 1:
        return name
    if len(name) == 2:
        return name[0] + "*"
    return name[0] + "*" * (len(name) - 2) + name[-1]


def _token_hash(token: str) -> str:
    """回傳 cookie token 的 SHA-256；資料庫只存這個雜湊，不存 token 原值。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _current_login(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """cookie 有效就延長閒置期限並回傳登入者，否則 None。"""
    if not token:
        return None
    with closing(db.get_connection()) as conn:
        row = db.touch_netbank_session(conn, _token_hash(token))
    if row is None:
        return None
    return {"customer_id": row["customer_id"], "netbank_session_id": row["netbank_session_id"],
            "name": row["name"]}


class _Entry:
    """記憶體中的一段網頁對話：ChatAgent、它專用的資料庫連線、處理鎖與最後使用時間。"""
    def __init__(self, agent: ChatAgent, conn) -> None:
        """建立對話項目，last_used 從現在開始計算閒置時間。"""
        self.agent = agent
        self.conn = conn
        self.lock = threading.Lock()  # 同一個對話一次只處理一則訊息
        self.last_used = time.monotonic()

    def close(self) -> None:
        """結束對話：寫入結束時間並關閉資料庫連線；等目前正在處理的訊息完成才關。"""
        with self.lock:
            try:
                self.agent.close()
            finally:
                self.conn.close()


_sessions: Dict[str, _Entry] = {}
_sessions_lock = threading.Lock()


def _evict_locked() -> None:
    """清掉閒置超過 IDLE_TTL_SECONDS 的對話，數量超過上限時從最久沒用的開始清（呼叫前需持有 _sessions_lock）。"""
    now = time.monotonic()
    expired = [sid for sid, e in _sessions.items() if now - e.last_used > IDLE_TTL_SECONDS]
    while len(_sessions) - len(expired) >= MAX_SESSIONS:
        oldest = min((s for s in _sessions if s not in expired), key=lambda s: _sessions[s].last_used)
        expired.append(oldest)
    for sid in expired:
        _sessions.pop(sid).close()


def _get_or_create(session_id: Optional[str], login_customer_id: Optional[int] = None):
    """依 session_id 取回既有對話，沒有（或已過期、或登入者換人）就建立新的；回傳 (session_id, 對話項目, 是否重新開始)。"""
    with _sessions_lock:
        _evict_locked()
        entry = _sessions.get(session_id) if session_id else None
        if entry:
            s = entry.agent.session
            # 已登入的是另一位持卡人：開新對話，不沿用上一位的授權與對話內容
            if login_customer_id is not None and s.customer_id is not None \
                    and s.customer_id != login_customer_id:
                _sessions.pop(session_id).close()
                entry = None
        if entry:
            entry.last_used = time.monotonic()
            return session_id, entry, False
        conn = db.get_connection()
        try:
            agent = ChatAgent(conn)
        except Exception:
            conn.close()
            raise
        new_id = secrets.token_urlsafe(24)
        entry = _Entry(agent, conn)
        _sessions[new_id] = entry
        return new_id, entry, bool(session_id)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """API 啟動時檢查資料庫，缺資料表或資料就中止並提示處理方式；關閉時結束所有進行中的對話。"""
    problem = db.startup_problem()
    if problem:
        raise RuntimeError(problem)
    yield
    with _sessions_lock:
        for entry in _sessions.values():
            entry.close()
        _sessions.clear()


app = FastAPI(title="努比銀行 信用卡客服 API", lifespan=lifespan)


@app.get("/api/health")
def health() -> dict:
    """健康檢查，供確認後端是否啟動。"""
    return {"status": "ok"}


@app.post("/api/auth/login", response_model=AuthStatus)
def login(req: LoginRequest, response: Response,
          nb_session: Optional[str] = Cookie(default=None)) -> AuthStatus:
    """網銀登入：核對帳密、處理失敗計次與鎖定，成功時發 HttpOnly cookie 並回傳遮罩姓名。"""
    national_id = req.national_id.strip().upper()
    username = req.username.strip()
    if not re.fullmatch(r"[A-Z][12]\d{8}", national_id):
        raise HTTPException(status_code=401, detail=LOGIN_FAILED_MESSAGE)

    with closing(db.get_connection()) as conn:
        account = db.find_netbank_account(conn, national_id, username)
        if account is None:
            burn_time(req.password)   # 讓「帳號不存在」與「密碼錯誤」的回應時間相近
            db.log_login_attempt(conn, None, username, "failed")
            raise HTTPException(status_code=401, detail=LOGIN_FAILED_MESSAGE)
        if account["locked_at"] is not None:
            db.log_login_attempt(conn, account["account_id"], username, "locked")
            raise HTTPException(status_code=423, detail=LOGIN_LOCKED_MESSAGE)
        if not verify_password(req.password, account["password_hash"]):
            locked = db.record_login_failure(conn, account["account_id"])
            db.log_login_attempt(conn, account["account_id"], username,
                                 "locked" if locked else "failed")
            if locked:
                raise HTTPException(status_code=423, detail=LOGIN_LOCKED_MESSAGE)
            raise HTTPException(status_code=401, detail=LOGIN_FAILED_MESSAGE)

        if nb_session:   # 同一個瀏覽器重新登入：舊的登入先失效
            db.revoke_netbank_session(conn, _token_hash(nb_session))
        token = secrets.token_urlsafe(32)
        db.create_netbank_session(conn, account["account_id"], _token_hash(token))
        db.record_login_success(conn, account["account_id"])
        db.log_login_attempt(conn, account["account_id"], username, "success")

    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="strict",
                        secure=COOKIE_SECURE, path="/api")
    return AuthStatus(logged_in=True, name_masked=mask_name(account["name"]))


@app.post("/api/auth/logout", status_code=204)
def logout(nb_session: Optional[str] = Cookie(default=None)) -> Response:
    """網銀登出：讓目前的 token 失效並清除 cookie；沒有登入也回 204。"""
    if nb_session:
        with closing(db.get_connection()) as conn:
            db.revoke_netbank_session(conn, _token_hash(nb_session))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE_NAME, path="/api", httponly=True, samesite="strict",
                           secure=COOKIE_SECURE)
    return response


@app.get("/api/auth/me", response_model=AuthStatus)
def me(nb_session: Optional[str] = Cookie(default=None)) -> AuthStatus:
    """查詢目前登入狀態；有效時同時延長網銀的閒置期限。"""
    login_info = _current_login(nb_session)
    if login_info is None:
        return AuthStatus(logged_in=False)
    return AuthStatus(logged_in=True, name_masked=mask_name(login_info["name"]))


@app.delete("/api/chat/{session_id}", status_code=204)
def end_chat(session_id: str) -> Response:
    """前端逾時斷線時呼叫，立即結束對話並清除後端的驗證狀態。"""
    with _sessions_lock:
        entry = _sessions.pop(session_id, None)
    if entry:
        entry.close()
    return Response(status_code=204)


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest, nb_session: Optional[str] = Cookie(default=None)) -> ChatResponse:
    """處理一則對話訊息：先依 cookie 同步網銀登入狀態，再交給 ChatAgent 產生回覆。"""
    login_info = _current_login(nb_session)
    try:
        session_id, entry, reset = _get_or_create(
            req.session_id, login_info["customer_id"] if login_info else None)
    except anthropic.AnthropicError:
        log.exception("無法建立 Claude client（API key 未設定？）")
        raise HTTPException(status_code=503, detail="客服系統尚未就緒，請稍後再試。")

    with entry.lock:
        entry.last_used = time.monotonic()
        entry.agent.sync_netbank_login(login_info)
        try:
            reply = entry.agent.run_turn(req.message)
        except anthropic.APIError:
            log.exception("Claude API 呼叫失敗")
            raise HTTPException(status_code=503, detail="客服系統暫時無法回應，請稍後再試。")
    return ChatResponse(session_id=session_id, reply=reply, session_reset=reset)
