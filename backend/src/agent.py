"""Claude tool-use 迴圈。

流程：送出 messages → 若 stop_reason == "tool_use" 就執行工具並回填 tool_result →
重複，直到模型給出最終文字回覆。使用者輸入與模型輸出在送出、寫入紀錄前都會遮罩卡號。

對話歷史只增不改：thinking 區塊的 signature 綁定產生當時的 system prompt、tools 與先前訊息，
任何一項改變，之後每次呼叫都可能回 400。因此 system prompt 固定，狀態變更以附加訊息告知。
"""
import json
import os
from typing import Any, Dict, List, Optional

from src import db
from src.guardrails import mask_card_numbers
from src.prompts import STATUS_CLEARED, SYSTEM_PROMPT, status_note
from src.session import Session
from src.tools import TOOL_SCHEMAS, ToolExecutor

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_TOOL_ROUNDS = 8
MAX_TOKENS = 1024
FALLBACK_REPLY = "抱歉，系統暫時無法完成您的請求，請稍後再試或聯絡真人客服。"


def _block_to_dict(block: Any) -> Dict[str, Any]:
    """只保留送回 API 所需的欄位。"""
    if block.type == "text":
        return {"type": "text", "text": block.text}
    if block.type == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    # 使用工具的多輪對話中，thinking 區塊必須連同 signature 原樣送回
    if block.type == "thinking":
        return {"type": "thinking", "thinking": block.thinking, "signature": block.signature}
    if block.type == "redacted_thinking":
        return {"type": "redacted_thinking", "data": block.data}
    raise ValueError(f"不支援的 content block：{block.type}")


class ChatAgent:
    """一段對話的代理人：保存對話歷史與 Session，負責和 Claude API 往返並執行工具。"""
    def __init__(self, conn, session: Optional[Session] = None, client: Any = None,
                 model: Optional[str] = None):
        """建立對話：寫入 chat_sessions、準備工具執行器與 Claude client（測試可注入假 client）。"""
        self.conn = conn
        self.session = session or Session(session_id=db.create_chat_session(conn))
        self.tools = ToolExecutor(conn, self.session)
        self.model = model or os.getenv("CLAUDE_MODEL") or DEFAULT_MODEL
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client
        self.messages: List[Dict[str, Any]] = []
        self._announced_status = ""   # 最近一次成功告知模型的系統狀態

    def _status_update(self, note: str) -> List[Dict[str, Any]]:
        """系統狀態與上次告知的不同時，回傳要附加在對話尾端的 system 訊息；沒有變更則為空清單。"""
        if note == self._announced_status:
            return []
        return [{"role": "system", "content": note or STATUS_CLEARED}]

    def run_turn(self, user_text: str) -> str:
        """處理一則使用者訊息：遮罩、記錄、呼叫模型並執行工具，直到模型給出最終回覆後回傳。"""
        self.session.user_turn += 1
        safe_text = mask_card_numbers(user_text)
        db.log_message(self.conn, self.session.session_id, "user", safe_text)
        self.messages.append({"role": "user", "content": safe_text})

        tool_records: List[Dict[str, Any]] = []
        reply = FALLBACK_REPLY
        for _ in range(MAX_TOOL_ROUNDS):
            note = status_note(self.session)
            update = self._status_update(note)
            response = self.client.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=SYSTEM_PROMPT,
                tools=TOOL_SCHEMAS,
                messages=self.messages + update,
            )
            # 呼叫成功才寫入歷史：system 訊息後面必須接 assistant，失敗時留下會讓之後的呼叫都回 400
            self.messages.extend(update)
            self._announced_status = note
            self.messages.append(
                {"role": "assistant", "content": [_block_to_dict(b) for b in response.content]}
            )

            if response.stop_reason != "tool_use":
                text = "".join(b.text for b in response.content if b.type == "text").strip()
                reply = text or FALLBACK_REPLY
                break

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                output = self.tools.execute(block.name, block.input)
                tool_records.append({"name": block.name, "input": block.input, "output": output})
                results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(output, ensure_ascii=False),
                    "is_error": "error" in output,
                })
            self.messages.append({"role": "user", "content": results})

        reply = mask_card_numbers(reply)
        message_id = db.log_message(self.conn, self.session.session_id, "assistant", reply)
        for rec in tool_records:
            db.log_tool_call(self.conn, message_id, rec["name"], rec["input"], rec["output"],
                             success="error" not in rec["output"])
        return reply

    def sync_netbank_login(self, login: Optional[Dict[str, Any]]) -> None:
        """依網銀登入狀態同步權限（api.py 每則訊息前呼叫）。

        login 為 None 表示目前未登入（含已登出、逾時）；否則需有 customer_id、netbank_session_id。
        """
        if login is None:
            self.tools.revoke_netbank_login()
        else:
            self.tools.apply_netbank_login(login["customer_id"], login["netbank_session_id"])

    def close(self) -> None:
        """結束對話，在 chat_sessions 寫入結束時間。"""
        db.end_chat_session(self.conn, self.session.session_id)
