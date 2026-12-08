"""Session 狀態：驗證旗標、失敗次數、待確認的調額單。

這些狀態只存在後端，模型只能透過工具的回傳值間接得知。
"""
from dataclasses import dataclass
from typing import Optional

MAX_FAILED_ATTEMPTS = 3


@dataclass
class Session:
    session_id: Optional[int] = None
    customer_id: Optional[int] = None
    card_id: Optional[int] = None
    authenticated: bool = False
    locked: bool = False
    failed_attempts: int = 0
    pending_request_id: Optional[int] = None
    user_turn: int = 0                      # 每收到一則使用者訊息 +1
    pending_created_at_turn: Optional[int] = None
    auth_method: Optional[str] = None       # card_verification / netbank
    netbank_session_id: Optional[int] = None
    netbank_revoked: bool = False           # 網銀登出或逾時造成授權失效（給 prompt 提示用）

    @property
    def auth_status(self) -> str:
        if self.locked:
            return "locked"
        return "authenticated" if self.authenticated else "unauthenticated"
