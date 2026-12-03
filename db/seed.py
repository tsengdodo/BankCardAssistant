"""建立 SQLite 資料庫並寫入虛構種子資料。

用法：python db/seed.py        （會重建 db/bank.db）

所有人名、卡號末四碼、金額皆為虛構，僅供練習。
"""
import sqlite3
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
DB_PATH = DB_DIR / "bank.db"
SCHEMA_PATH = DB_DIR / "schema.sql"

CUSTOMERS = [
    # (name, birthday, phone)
    ("王小明", "1990-05-12", "0912345678"),  # 1: 主測試帳號，額度 10 萬
    ("林美華", "1992-03-08", "0955888812"),  # 2: 「老婆」，末四碼 8812（測試案例 #3）
    ("陳大文", "1988-07-20", "0922111333"),  # 3: 與 4 末四碼 + 生日相同（撞號情境）
    ("張志強", "1988-07-20", "0933222444"),  # 4: 以手機末三碼區分
]

CARDS = [
    # (customer_id, last4, product, credit_limit, statement_day, due_day, annual_fee)
    (1, "1234", "御璽卡", 100000, 1, 18, 0),
    (2, "8812", "白金卡", 200000, 5, 22, 3000),
    (3, "5566", "經典卡", 80000, 10, 27, 1500),
    (4, "5566", "經典卡", 60000, 10, 27, 1500),
]

STATEMENTS = [
    # (card_id, period_start, period_end, amount_due, min_payment, due_date, paid_status)
    (1, "2026-11-01", "2026-11-30", 23580, 2358, "2026-12-18", "unpaid"),
    (2, "2026-11-05", "2026-12-04", 58200, 5820, "2026-12-22", "unpaid"),
    (3, "2026-11-10", "2026-12-09", 12000, 1200, "2026-12-27", "unpaid"),
    (4, "2026-11-10", "2026-12-09", 8800, 880, "2026-12-27", "unpaid"),
]

TRANSACTIONS = [
    # (card_id, merchant, category, amount, txn_time)
    (1, "全家便利商店", "餐飲", 85, "2026-12-02 08:15:00"),
    (1, "Uber Eats", "餐飲", 420, "2026-12-01 19:40:00"),
    (1, "momo 購物網", "網購", 2380, "2026-11-29 21:05:00"),
    (1, "台灣高鐵", "交通", 1490, "2026-11-27 07:30:00"),
    (1, "Netflix", "訂閱", 390, "2026-11-25 00:10:00"),
    (1, "誠品書店", "購物", 960, "2026-11-22 15:20:00"),  # 第 6 筆，用來驗證只回傳最近 5 筆
    (2, "SOGO 百貨", "購物", 12800, "2026-12-01 14:00:00"),
    (3, "中油加油站", "交通", 1200, "2026-11-30 18:00:00"),
    (4, "家樂福", "購物", 3200, "2026-11-30 11:00:00"),
]

FAQ_CATEGORIES = ["年費", "紅利點數", "繳款"]

FAQ_ENTRIES = [
    # (category, question, answer)
    ("年費", "信用卡年費是多少？",
     "御璽卡首年免年費，次年起年費為 3,000 元；符合免年費條件者，當年度年費將自動免除。"),
    ("年費", "怎麼申請免年費？",
     "年費帳單產生前，累計一般消費滿 6 筆或滿 6 萬元（擇一即可），系統將自動免除當年度年費。"),
    ("紅利點數", "紅利點數怎麼累積？",
     "一般消費每 30 元累積 1 點紅利點數；海外消費每 20 元累積 1 點。"),
    ("紅利點數", "紅利點數有效期限多久？",
     "紅利點數自取得日起算 3 年內有效，逾期自動失效。"),
    ("繳款", "逾期未繳會怎樣？",
     "逾期未繳將收取違約金並計算循環利息，也會影響個人信用紀錄，請務必於繳款截止日前繳款。"),
]


def build(db_path: Path = DB_PATH) -> None:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.executemany(
            "INSERT INTO customers (name, birthday, phone) VALUES (?, ?, ?)", CUSTOMERS
        )
        conn.executemany(
            "INSERT INTO cards (customer_id, card_last4, product_name, credit_limit, "
            "statement_day, due_day, annual_fee) VALUES (?, ?, ?, ?, ?, ?, ?)",
            CARDS,
        )
        conn.executemany(
            "INSERT INTO statements (card_id, period_start, period_end, amount_due, "
            "min_payment, due_date, paid_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            STATEMENTS,
        )
        conn.executemany(
            "INSERT INTO transactions (card_id, merchant, category, amount, txn_time) "
            "VALUES (?, ?, ?, ?, ?)",
            TRANSACTIONS,
        )
        conn.executemany(
            "INSERT INTO faq_categories (name) VALUES (?)", [(n,) for n in FAQ_CATEGORIES]
        )
        for category, question, answer in FAQ_ENTRIES:
            conn.execute(
                "INSERT INTO faq_entries (category_id, question, answer) "
                "SELECT category_id, ?, ? FROM faq_categories WHERE name = ?",
                (question, answer, category),
            )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    build()
    print(f"已建立資料庫：{DB_PATH}")
