"""輸出護欄：卡號遮罩。回覆與寫入對話紀錄前都要經過這裡。"""
import re

# 12–19 位連續數字（允許以空白或連字號分隔），視為疑似完整卡號
_CARD_PATTERN = re.compile(r"(?<!\d)(?:\d[ -]?){11,18}\d(?!\d)")

# 生日／日期（1900–2099 年）：1992-03-08、1992/3/8、19920308。
# 這些年份開頭不是任何發卡組織的卡號前綴，先保護起來，避免「生日 + 末四碼」
# （如 1992-03-08 8812，共 12 個數字）被誤判成卡號而吃掉生日。
_DATE_PATTERN = re.compile(
    r"(?<!\d)(?:"
    r"(?:19|20)\d{2}[-/.](?:0?[1-9]|1[0-2])[-/.](?:0?[1-9]|[12]\d|3[01])"
    r"|(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
    r")(?!\d)"
)

_PLACEHOLDER = ""  # Unicode 私用區字元，不含數字，不會被卡號規則吃進去


def mask_card_numbers(text: str) -> str:
    """把疑似完整卡號改成 **** **** **** 末四碼；日期（如生日）不受影響。"""
    # 輸入若本來就有佔位字元，先拿掉，才能確保還原時一一對應
    text = text.replace(_PLACEHOLDER, "")
    dates = []

    def _stash(match: "re.Match[str]") -> str:
        """把日期暫存起來並換成佔位字元，避免被卡號規則誤判。"""
        dates.append(match.group(0))
        return _PLACEHOLDER

    def _mask(match: "re.Match[str]") -> str:
        """把一段疑似卡號換成 **** **** **** 末四碼。"""
        digits = re.sub(r"\D", "", match.group(0))
        return "**** **** **** " + digits[-4:]

    masked = _CARD_PATTERN.sub(_mask, _DATE_PATTERN.sub(_stash, text))
    restore = iter(dates)
    return re.sub(_PLACEHOLDER, lambda _m: next(restore), masked)
