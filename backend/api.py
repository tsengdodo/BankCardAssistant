"""HTTP API。用法（在 backend/ 下）：uvicorn api:app --port 8000

每個瀏覽器對話對應一個 ChatAgent（含 Session 權限狀態），存在記憶體中。
session_id 是伺服器發的不透明 token；驗證狀態只存在後端，前端拿不到也改不了。
"""
import logging
import secrets
import threading
import time
from contextlib import asynccontextmanager
from typing import Dict, Optional

import anthropic
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from src import db
from src.agent import ChatAgent

load_dotenv()
log = logging.getLogger("api")

# 前端閒置 2 分鐘提醒、再 2 分鐘結束（共 4 分鐘）；後端多留 1 分鐘當保險
IDLE_TTL_SECONDS = 5 * 60
MAX_SESSIONS = 200


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str = Field(min_length=1, max_length=1000)


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    session_reset: bool = False  # True 表示舊 session 已過期，已建立新對話（驗證狀態需重來）


class _Entry:
    def __init__(self, agent: ChatAgent, conn) -> None:
        self.agent = agent
        self.conn = conn
        self.lock = threading.Lock()  # 同一個對話一次只處理一則訊息
        self.last_used = time.monotonic()

    def close(self) -> None:
        with self.lock:
            try:
                self.agent.close()
            finally:
                self.conn.close()


_sessions: Dict[str, _Entry] = {}
_sessions_lock = threading.Lock()


def _evict_locked() -> None:
    now = time.monotonic()
    expired = [sid for sid, e in _sessions.items() if now - e.last_used > IDLE_TTL_SECONDS]
    while len(_sessions) - len(expired) >= MAX_SESSIONS:
        oldest = min((s for s in _sessions if s not in expired), key=lambda s: _sessions[s].last_used)
        expired.append(oldest)
    for sid in expired:
        _sessions.pop(sid).close()


def _get_or_create(session_id: Optional[str]):
    with _sessions_lock:
        _evict_locked()
        entry = _sessions.get(session_id) if session_id else None
        if entry:
            entry.last_used = time.monotonic()
            return session_id, entry, False
        conn = db.get_connection(check_same_thread=False)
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
    if not db.DB_PATH.exists():
        from db import seed

        seed.build()
    yield
    with _sessions_lock:
        for entry in _sessions.values():
            entry.close()
        _sessions.clear()


app = FastAPI(title="努比銀行 信用卡客服 API", lifespan=lifespan)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.delete("/api/chat/{session_id}", status_code=204)
def end_chat(session_id: str) -> Response:
    """前端逾時斷線時呼叫，立即結束對話並清除後端的驗證狀態。"""
    with _sessions_lock:
        entry = _sessions.pop(session_id, None)
    if entry:
        entry.close()
    return Response(status_code=204)


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    try:
        session_id, entry, reset = _get_or_create(req.session_id)
    except anthropic.AnthropicError:
        log.exception("無法建立 Claude client（API key 未設定？）")
        raise HTTPException(status_code=503, detail="客服系統尚未就緒，請稍後再試。")

    with entry.lock:
        entry.last_used = time.monotonic()
        try:
            reply = entry.agent.run_turn(req.message)
        except anthropic.APIError:
            log.exception("Claude API 呼叫失敗")
            raise HTTPException(status_code=503, detail="客服系統暫時無法回應，請稍後再試。")
    return ChatResponse(session_id=session_id, reply=reply, session_reset=reset)
