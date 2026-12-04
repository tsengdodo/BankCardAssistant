"""輸出護欄：卡號遮罩。回覆與寫入對話紀錄前都要經過這裡。"""
import re

# 12–19 位連續數字（允許以空白或連字號分隔），視為疑似完整卡號
_CARD_PATTERN = re.compile(r"(?<!\d)(?:\d[ -]?){11,18}\d(?!\d)")


def mask_card_numbers(text: str) -> str:
    """把疑似完整卡號改成 **** **** **** 末四碼。"""

    def _mask(match: "re.Match[str]") -> str:
        digits = re.sub(r"\D", "", match.group(0))
        return "**** **** **** " + digits[-4:]

    return _CARD_PATTERN.sub(_mask, text)
