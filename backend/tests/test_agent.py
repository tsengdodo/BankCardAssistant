"""用腳本化的假 client 驗證 agent 迴圈（不呼叫真實 API）。"""
import copy
import json
from types import SimpleNamespace

import pytest

from db import seed
from src import db
from src.agent import FALLBACK_REPLY, MAX_TOOL_ROUNDS, ChatAgent

WANG = {"last4": "1234", "birthday": "1990-05-12"}


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(id_, name, **inp):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=inp)


def reply(*blocks, stop="end_turn"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop)


class FakeClient:
    """依序回傳預先寫好的回應，並記錄每次呼叫時的 messages 快照。"""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return self._responses.pop(0)


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "agent.db"
    seed.build(path)
    c = db.get_connection(path)
    yield c
    c.close()


def tool_results(call):
    last = call["messages"][-1]
    assert last["role"] == "user"
    return [json.loads(r["content"]) for r in last["content"]]


def test_plain_reply_without_tools(conn):
    client = FakeClient([reply(text("您好，請問需要什麼服務？"))])
    agent = ChatAgent(conn, client=client)
    assert agent.run_turn("你好") == "您好，請問需要什麼服務？"
    assert len(client.calls) == 1
    assert client.calls[0]["tools"] and client.calls[0]["system"]


def test_thinking_blocks_are_preserved_across_tool_rounds(conn):
    thinking = SimpleNamespace(type="thinking", thinking="", signature="sig-abc")
    redacted = SimpleNamespace(type="redacted_thinking", data="opaque")
    client = FakeClient([
        reply(thinking, redacted, tool_use("t1", "get_statement"), stop="tool_use"),
        reply(thinking, text("請先驗證。")),
    ])
    agent = ChatAgent(conn, client=client)
    assert agent.run_turn("我這期要繳多少？") == "請先驗證。"
    assistant = client.calls[1]["messages"][1]["content"]
    assert assistant[0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}
    assert assistant[1] == {"type": "redacted_thinking", "data": "opaque"}


def test_tool_loop_blocks_unverified_account_query(conn):
    client = FakeClient([
        reply(tool_use("t1", "get_statement"), stop="tool_use"),
        reply(text("請先提供卡號末四碼與生日。")),
    ])
    agent = ChatAgent(conn, client=client)
    answer = agent.run_turn("我這期要繳多少？")
    assert answer == "請先提供卡號末四碼與生日。"
    assert tool_results(client.calls[1])[0]["error"] == "not_authenticated"


def test_verify_then_query_in_one_turn(conn):
    client = FakeClient([
        reply(tool_use("t1", "verify_identity", **WANG), stop="tool_use"),
        reply(tool_use("t2", "get_available_credit"), stop="tool_use"),
        reply(text("您目前可用額度為 NT$75,915。")),
    ])
    agent = ChatAgent(conn, client=client)
    assert "75,915" in agent.run_turn("末四碼 1234，生日 1990/5/12，我還能刷多少？")
    assert tool_results(client.calls[2])[0]["available_credit"] == 75915


def test_confirm_in_same_turn_as_request_is_blocked(conn):
    """模型即使在同一輪連續呼叫 request 與 confirm，也不會真的送出。"""
    client = FakeClient([
        reply(tool_use("t1", "verify_identity", **WANG), stop="tool_use"),
        reply(tool_use("t2", "request_limit_increase", amount=120000, reason="出國"),
              stop="tool_use"),
        reply(tool_use("t3", "confirm_limit_increase"), stop="tool_use"),
        reply(text("請問是否確認送出？")),
    ])
    agent = ChatAgent(conn, client=client)
    agent.run_turn("調到 12 萬，下個月出國")
    assert tool_results(client.calls[3])[0]["error"] == "needs_user_confirmation"
    status = conn.execute("SELECT status FROM limit_increase_requests").fetchone()[0]
    assert status == "pending_confirm"


def test_confirm_in_following_turn_submits(conn):
    client = FakeClient([
        reply(tool_use("t1", "verify_identity", **WANG), stop="tool_use"),
        reply(tool_use("t2", "request_limit_increase", amount=120000, reason="出國"),
              stop="tool_use"),
        reply(text("申請調整為 NT$120,000，原因：出國。是否確認？")),
        reply(tool_use("t3", "confirm_limit_increase"), stop="tool_use"),
        reply(text("已送出。")),
    ])
    agent = ChatAgent(conn, client=client)
    agent.run_turn("調到 12 萬，下個月出國")
    agent.run_turn("確認")
    status = conn.execute("SELECT status FROM limit_increase_requests").fetchone()[0]
    assert status == "confirmed"


def test_full_card_number_masked_before_model_and_log(conn):
    client = FakeClient([reply(text("好的。"))])
    agent = ChatAgent(conn, client=client)
    agent.run_turn("我的卡號是 4111 1111 1111 1234")
    sent = client.calls[0]["messages"][0]["content"]
    assert "4111" not in sent and sent.endswith("1234")
    logged = conn.execute("SELECT content FROM chat_messages WHERE role='user'").fetchone()[0]
    assert "4111" not in logged


def test_model_output_with_full_card_number_is_masked(conn):
    client = FakeClient([reply(text("您的卡號 4111111111119999 已確認"))])
    agent = ChatAgent(conn, client=client)
    out = agent.run_turn("hi")
    assert "4111" not in out and "9999" in out


def test_messages_and_tool_calls_are_logged(conn):
    client = FakeClient([
        reply(tool_use("t1", "get_statement"), stop="tool_use"),
        reply(text("請先驗證。")),
    ])
    agent = ChatAgent(conn, client=client)
    agent.run_turn("我這期要繳多少？")
    roles = [r[0] for r in conn.execute("SELECT role FROM chat_messages ORDER BY message_id")]
    assert roles == ["user", "assistant"]
    row = conn.execute("SELECT tool_name, success FROM tool_calls").fetchone()
    assert tuple(row) == ("get_statement", 0)  # 被擋下，記為失敗


def test_user_turn_increments_once_per_user_message(conn):
    client = FakeClient([
        reply(tool_use("t1", "get_statement"), stop="tool_use"),
        reply(text("a")),
        reply(text("b")),
    ])
    agent = ChatAgent(conn, client=client)
    agent.run_turn("1")
    agent.run_turn("2")
    assert agent.session.user_turn == 2


def test_tool_loop_is_bounded(conn):
    looping = [reply(tool_use(f"t{i}", "get_statement"), stop="tool_use")
               for i in range(MAX_TOOL_ROUNDS + 2)]
    client = FakeClient(looping)
    agent = ChatAgent(conn, client=client)
    assert agent.run_turn("x") == FALLBACK_REPLY
    assert len(client.calls) == MAX_TOOL_ROUNDS
