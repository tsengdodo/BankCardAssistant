"""密碼雜湊：PBKDF2-SHA256 加鹽（Python 內建，本機 Python 3.9 的 LibreSSL 沒有 scrypt）。"""
import base64
import hashlib
import hmac
import secrets

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 600_000          # OWASP 2023 建議值
SALT_BYTES = 16


def _b64(data: bytes) -> str:
    """把位元組轉成 base64 字串，方便存進資料庫。"""
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    """產生加鹽的 PBKDF2-SHA256 雜湊，格式為 pbkdf2_sha256$迭代次數$salt$hash。"""
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{ALGORITHM}${iterations}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """比對密碼與儲存的雜湊是否相符；格式錯誤一律視為不符，以固定時間比較避免時間側錄。"""
    try:
        algorithm, iterations, salt_b64, digest_b64 = stored.split("$")
        if algorithm != ALGORITHM:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# 帳號不存在時也做一次同樣成本的雜湊比對，避免從回應時間猜出帳號是否存在
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def burn_time(password: str) -> None:
    """帳號不存在時呼叫，做一次同成本的雜湊比對，讓回應時間和密碼錯誤時相近。"""
    verify_password(password, _DUMMY_HASH)
