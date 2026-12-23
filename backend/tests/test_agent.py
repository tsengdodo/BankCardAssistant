"""用腳本化的假 client 驗證 agent 迴圈（不呼叫真實 API）。"""
import copy
import json
from types import SimpleNamespace

import pytest

from src import db
from src.agent import FALLBACK_REPLY, MAX_TOOL_ROUNDS, ChatAgent
from src.prompts import STATUS_CLEARED, SYSTEM_PROMPT

WANG = {"last4": "1234", "birthday": "1990-05-12"}


def text(t):
    """建立假的文字回應區塊。"""
    return SimpleNamespace(type="text", text=t)


def tool_use(id_, name, **inp):
    """建立假的工具呼叫區塊。"""
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=inp)


def reply(*blocks, stop="end_turn"):
    """建立假的模型回應（內容區塊 + stop_reason）。"""
    return SimpleNamespace(content=list(blocks), stop_reason=stop)


class FakeClient:
    """依序回傳預先寫好的回應，並記錄每次呼叫時的 messages 快照。"""

    def __init__(self, responses):
        """記住要依序回傳的回應，並準備記錄每次呼叫。"""
        self._responses = list(responses)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        """模擬 messages.create：記錄呼叫參數的快照，回傳下一個預先寫好的回應。"""
        self.calls.append(copy.deepcopy(kwargs))
        return self._responses.pop(0)


@pytest.fixture
def conn(fresh_conn):
    """提供乾淨的測試資料庫連線。"""
    return fresh_conn


def tool_results(call):
    """從一次模型呼叫的最後一則訊息取出工具結果（已解析成 dict）。"""
    last = call["messages"][-1]
    assert last["role"] == "user"
    return [json.loads(r["content"]) for r in last["content"]]


def test_plain_reply_without_tools(conn):
    """AGENT-01：模型直接回覆文字時一次就結束，且有帶 tools 與 system prompt。"""
    client = FakeClient([reply(text("您好，請問需要什麼服務？"))])
    agent = ChatAgent(conn, client=client)
    assert agent.run_turn("你好") == "您好，請問需要什麼服務？"
    assert len(client.calls) == 1
    assert client.calls[0]["tools"] and client.calls[0]["system"]


def test_thinking_blocks_are_preserved_across_tool_rounds(conn):
    """AGENT-02：thinking / redacted_thinking 區塊原樣送回 API（含 signature）。"""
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
    """AGENT-03：未驗證時模型查帳單，工具結果為 not_authenticated。"""
    client = FakeClient([
        reply(tool_use("t1", "get_statement"), stop="tool_use"),
        reply(text("請先提供卡號末四碼與生日。")),
    ])
    agent = ChatAgent(conn, client=client)
    answer = agent.run_turn("我這期要繳多少？")
    assert answer == "請先提供卡號末四碼與生日。"
    assert tool_results(client.calls[1])[0]["error"] == "not_authenticated"


def test_verify_then_query_in_one_turn(conn):
    """AGENT-04：同一則訊息先驗證再查額度，回覆 75,915。"""
    client = FakeClient([
        reply(tool_use("t1", "verify_identity", **WANG), stop="tool_use"),
        reply(tool_use("t2", "get_available_credit"), stop="tool_use"),
        reply(text("您目前可用額度為 NT$75,915。")),
    ])
    agent = ChatAgent(conn, client=client)
    assert "75,915" in agent.run_turn("末四碼 1234，生日 1990/5/12，我還能刷多少？")
    assert tool_results(client.calls[2])[0]["available_credit"] == 75915


def test_confirm_in_same_turn_as_request_is_blocked(conn):
    """AGENT-05：模型即使在同一輪連續呼叫 request 與 confirm，也不會真的送出。"""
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
    """AGENT-06：下一輪使用者確認後申請送出。"""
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
    """AGENT-07：使用者輸入的完整卡號在送給模型與寫入紀錄前已遮罩。"""
    client = FakeClient([reply(text("好的。"))])
    agent = ChatAgent(conn, client=client)
    agent.run_turn("我的卡號是 4111 1111 1111 1234")
    sent = client.calls[0]["messages"][0]["content"]
    assert "4111" not in sent and sent.endswith("1234")
    logged = conn.execute("SELECT content FROM chat_messages WHERE role='user'").fetchone()[0]
    assert "4111" not in logged


def test_model_output_with_full_card_number_is_masked(conn):
    """AGENT-08：模型輸出的完整卡號在回給使用者前遮罩。"""
    client = FakeClient([reply(text("您的卡號 4111111111119999 已確認"))])
    agent = ChatAgent(conn, client=client)
    out = agent.run_turn("hi")
    assert "4111" not in out and "9999" in out


def test_messages_and_tool_calls_are_logged(conn):
    """AGENT-09：寫入使用者與助理訊息；被擋下的工具呼叫記為失敗。"""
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
    """AGENT-10：user_turn 每則使用者訊息只加 1，工具回合不計。"""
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
    """AGENT-11：模型一直呼叫工具時，達 8 輪上限回固定的備用訊息。"""
    looping = [reply(tool_use(f"t{i}", "get_statement"), stop="tool_use")
               for i in range(MAX_TOOL_ROUNDS + 2)]
    client = FakeClient(looping)
    agent = ChatAgent(conn, client=client)
    assert agent.run_turn("x") == FALLBACK_REPLY
    assert len(client.calls) == MAX_TOOL_ROUNDS


def assert_append_only(calls):
    """檢查每次呼叫的 system / tools 都相同，且 messages 只在前一次的尾端增加。"""
    for prev, cur in zip(calls, calls[1:]):
        assert cur["system"] == prev["system"] == SYSTEM_PROMPT
        assert cur["tools"] == prev["tools"]
        assert cur["messages"][:len(prev["messages"])] == prev["messages"]


def system_messages(call):
    """取出一次模型呼叫中所有 system 訊息的內容。"""
    return [m["content"] for m in call["messages"] if m["role"] == "system"]


def test_history_is_append_only_when_auth_status_changes(conn):
    """AGENT-12：網銀登出後改用末四碼驗證，system prompt 不變、歷史只增不改，狀態只在變更時告知。"""
    client = FakeClient([
        reply(text("請先驗證。")),
        reply(text("請提供末四碼與生日。")),
        reply(tool_use("t1", "verify_identity", **WANG), stop="tool_use"),
        reply(text("驗證完成。")),
        reply(text("還需要什麼服務？")),
    ])
    agent = ChatAgent(conn, client=client)
    agent.session.netbank_revoked = True      # 對話中途登出網銀後的狀態
    agent.run_turn("我想查帳單")
    agent.run_turn("怎麼驗證？")
    agent.run_turn("1234，1990-05-12")         # 同一輪內驗證成功，狀態改變
    agent.run_turn("哈囉")

    assert_append_only(client.calls)
    assert len(system_messages(client.calls[2])) == 1          # 狀態沒變就不重複告知
    notes = system_messages(client.calls[-1])
    assert len(notes) == 2 and "已登出或逾時" in notes[0] and notes[1] == STATUS_CLEARED


def test_failed_call_does_not_leave_status_message_in_history(conn):
    """AGENT-13：呼叫失敗時不留下 system 訊息，下一則訊息會重新告知且位置合法。"""
    client = FakeClient([reply(text("請先驗證。"))])
    create = client.messages.create

    def fail(**kwargs):
        """模擬 Claude API 暫時失敗。"""
        raise RuntimeError("API 暫時失敗")

    agent = ChatAgent(conn, client=client)
    agent.session.netbank_revoked = True
    client.messages.create = fail
    with pytest.raises(RuntimeError):
        agent.run_turn("查帳單")
    assert [m["role"] for m in agent.messages] == ["user"]

    client.messages.create = create
    assert agent.run_turn("再試一次") == "請先驗證。"
    assert [m["role"] for m in client.calls[0]["messages"]] == ["user", "user", "system"]
