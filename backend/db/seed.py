"""清空資料並寫入虛構種子資料。資料表由 Flyway 建立（db/migrations/），這裡不建表。

用法：python db/seed.py        （會清空 OWNER_DATABASE_URL 指向的資料庫的所有資料）

使用 bank_owner 帳號：清空資料（TRUNCATE）與重設流水號需要資料表擁有者權限，bank_app 做不到。

所有人名、卡號末四碼、金額皆為虛構，僅供練習。
前 4 位持卡人是測試依賴的固定資料；其餘由 generate_extra_data() 以固定亂數種子產生。
"""
import functools
import os
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional, Tuple

import psycopg
from psycopg import sql

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.passwords import hash_password  # noqa: E402

FLYWAY_HISTORY_TABLE = "flyway_schema_history"   # Flyway 的版本紀錄，清空資料時要保留

CUSTOMERS = [
    # (name, birthday, phone)
    ("王小明", "1990-05-12", "0912345678"),  # 1: 主測試帳號，額度 10 萬
    ("林美華", "1992-03-08", "0955888812"),  # 2: 「老婆」，末四碼 8812（測試案例 #3）
    ("陳大文", "1988-07-20", "0922111333"),  # 3: 與 4 末四碼 + 生日相同（撞號情境）
    ("張志強", "1988-07-20", "0933222444"),  # 4: 以手機末三碼區分
    ("周雅婷", "1995-11-03", "0966777788"),  # 5: 兩張卡，測試網銀登入後選卡
]

CARDS = [
    # (customer_id, last4, product, credit_limit, statement_day, due_day, annual_fee)
    (1, "1234", "御璽卡", 100000, 1, 18, 0),
    (2, "8812", "白金卡", 200000, 5, 22, 3000),
    (3, "5566", "經典卡", 80000, 10, 27, 1500),
    (4, "5566", "經典卡", 60000, 10, 27, 1500),
    (5, "7788", "白金卡", 150000, 15, 3, 3000),
    (5, "9900", "經典卡", 50000, 20, 8, 1500),
]

STATEMENTS = [
    # (card_id, period_start, period_end, amount_due, min_payment, due_date, paid_status)
    (1, "2026-11-01", "2026-11-30", 23580, 2358, "2026-12-18", "unpaid"),
    (2, "2026-11-05", "2026-12-04", 58200, 5820, "2026-12-22", "unpaid"),
    (3, "2026-11-10", "2026-12-09", 12000, 1200, "2026-12-27", "unpaid"),
    (4, "2026-11-10", "2026-12-09", 8800, 880, "2026-12-27", "unpaid"),
    (5, "2026-10-16", "2026-11-15", 31200, 3120, "2026-12-03", "paid"),
    (6, "2026-10-21", "2026-11-20", 4650, 465, "2026-12-08", "unpaid"),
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
    (5, "長榮航空", "交通", 28600, "2026-11-12 10:20:00"),
    (5, "星巴克", "餐飲", 2600, "2026-11-18 09:05:00"),
    (6, "全聯福利中心", "購物", 1850, "2026-11-19 18:40:00"),
    (6, "Spotify", "訂閱", 149, "2026-12-01 00:05:00"),
]

# 網銀帳號（固定持卡人）：(customer_id, national_id, username)，密碼皆為 SEED_PASSWORD
NETBANK_ACCOUNTS = [
    (1, "A123456789", "wang1234"),
    (2, "B223456782", "lin8812"),
    (3, "C123456781", "chen5566"),
    (4, "D123456782", "chang5566"),
    (5, "E223456785", "chou7788"),
]
SEED_PASSWORD = "Test@1234"   # 虛構測試用密碼，所有種子帳號共用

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


# ===== 額外的虛構持卡人 =====
EXTRA_CUSTOMER_COUNT = 30
RANDOM_SEED = 20261208
TODAY = date(2026, 12, 8)     # 固定基準日，讓每次重建結果相同

SURNAMES = "李黃吳劉蔡楊許鄭謝郭洪曾邱廖賴周徐蘇葉莊呂江何蕭羅高潘簡朱鍾彭游詹胡施沈余趙盧梁顏柯翁魏孫戴"
GIVEN_NAMES = [
    "怡君", "雅婷", "家豪", "志明", "俊傑", "淑芬", "建宏", "宜蓁", "冠宇", "佩珊",
    "柏翰", "欣怡", "承恩", "詩涵", "宗翰", "雅雯", "國華", "美玲", "子軒", "思妤",
    "冠廷", "惠如", "家瑋", "婉婷", "彥廷", "郁婷", "明哲", "靜宜", "品妍", "文傑",
]
PRODUCTS = [
    # (product, annual_fee, (min_limit, max_limit))
    ("經典卡", 1500, (30000, 80000)),
    ("白金卡", 3000, (80000, 200000)),
    ("御璽卡", 0, (100000, 300000)),
    ("鈦金卡", 2400, (60000, 150000)),
]
MERCHANTS = [
    # (merchant, category, (min_amount, max_amount))
    ("7-ELEVEN", "餐飲", (40, 250)),
    ("全家便利商店", "餐飲", (40, 250)),
    ("星巴克", "餐飲", (120, 600)),
    ("Uber Eats", "餐飲", (200, 900)),
    ("foodpanda", "餐飲", (180, 800)),
    ("鼎泰豐", "餐飲", (800, 3500)),
    ("momo 購物網", "網購", (300, 8000)),
    ("PChome 24h", "網購", (300, 12000)),
    ("蝦皮購物", "網購", (100, 3000)),
    ("台灣高鐵", "交通", (300, 1500)),
    ("中油加油站", "交通", (600, 2000)),
    ("台灣大車隊", "交通", (150, 900)),
    ("Netflix", "訂閱", (270, 490)),
    ("Spotify", "訂閱", (149, 268)),
    ("家樂福", "購物", (500, 4000)),
    ("全聯福利中心", "購物", (200, 2500)),
    ("誠品書店", "購物", (300, 2000)),
    ("新光三越", "購物", (1500, 20000)),
    ("屈臣氏", "購物", (150, 1500)),
    ("台灣電力公司", "繳費", (500, 4000)),
]
# 固定測試資料使用中的末四碼，額外資料一律避開，以免影響撞號與「老婆」測試
RESERVED_LAST4 = {card[1] for card in CARDS}


def _month_start(d: date, months_back: int) -> date:
    """d 所在月份往前 months_back 個月的 1 號（負數表示往後）。"""
    y, m = divmod(d.year * 12 + d.month - 1 - months_back, 12)
    return date(y, m + 1, 1)


def _statement_periods(statement_day: int, count: int) -> List[Tuple[date, date]]:
    """回傳最近 count 期 (period_start, period_end)，由舊到新；period_end 為結帳日，且早於 TODAY。"""
    ends = []
    back = 0
    while len(ends) < count:
        end = _month_start(TODAY, back).replace(day=statement_day)
        if end < TODAY:
            ends.append(end)
        back += 1
    ends.reverse()
    periods = []
    for end in ends:
        prev_end = _month_start(end, 1).replace(day=statement_day)
        periods.append((prev_end + timedelta(days=1), end))
    return periods


def _random_time(rng: random.Random, start: date, end: date) -> datetime:
    """在 start～end 之間隨機挑一天，回傳 7:00～23:59 之間的時間（交易時間用）。"""
    days = (end - start).days
    d = start + timedelta(days=rng.randint(0, days))
    return datetime(d.year, d.month, d.day, rng.randint(7, 23), rng.randint(0, 59), 0)


def generate_extra_data(first_customer_id: int, first_card_id: int):
    """產生額外的虛構持卡人、卡片、3 期帳單與交易；同一個亂數種子每次結果相同。

    帳單金額 = 該期交易加總，最近一期未繳、較早兩期已繳；結帳日之後也有幾筆新消費。
    """
    rng = random.Random(RANDOM_SEED)
    customers, cards, statements, transactions = [], [], [], []
    used_names = {c[0] for c in CUSTOMERS}
    used_last4 = set(RESERVED_LAST4)
    card_id = first_card_id

    for i in range(EXTRA_CUSTOMER_COUNT):
        customer_id = first_customer_id + i
        while True:
            name = rng.choice(SURNAMES) + rng.choice(GIVEN_NAMES)
            if name not in used_names:
                used_names.add(name)
                break
        birthday = date(1960, 1, 1) + timedelta(days=rng.randint(0, 365 * 42))
        phone = "09" + "".join(str(rng.randint(0, 9)) for _ in range(8))
        customers.append((name, birthday.isoformat(), phone))

        for _ in range(rng.choice([1, 1, 2])):
            while True:
                last4 = f"{rng.randint(0, 9999):04d}"
                if last4 not in used_last4:
                    used_last4.add(last4)
                    break
            product, fee, (lo, hi) = rng.choice(PRODUCTS)
            limit = rng.randrange(lo, hi + 1, 10000)
            statement_day = rng.choice([1, 5, 10, 15, 20, 25])
            due_day = (statement_day + 17 - 1) % 28 + 1
            cards.append((customer_id, last4, product, limit, statement_day, due_day, fee))

            periods = _statement_periods(statement_day, 3)
            for idx, (start, end) in enumerate(periods):
                period_txns = []
                for _ in range(rng.randint(4, 10)):
                    merchant, category, (a_lo, a_hi) = rng.choice(MERCHANTS)
                    amount = rng.randint(a_lo, a_hi)
                    period_txns.append((card_id, merchant, category, amount,
                                        _random_time(rng, start, end).isoformat(sep=" ")))
                transactions.extend(period_txns)
                amount_due = sum(t[3] for t in period_txns)
                due_date = end.replace(day=due_day)          # 結帳日之後第一個 due_day
                if due_date <= end:
                    due_date = _month_start(end, -1).replace(day=due_day)
                is_latest = idx == len(periods) - 1
                statements.append((card_id, start.isoformat(), end.isoformat(), amount_due,
                                   max(amount_due // 10, 0), due_date.isoformat(),
                                   "unpaid" if is_latest else "paid"))
            # 最近一期結帳日之後到今天的新消費
            last_end = periods[-1][1]
            if last_end + timedelta(days=1) < TODAY:
                for _ in range(rng.randint(0, 4)):
                    merchant, category, (a_lo, a_hi) = rng.choice(MERCHANTS)
                    transactions.append((card_id, merchant, category, rng.randint(a_lo, a_hi),
                                         _random_time(rng, last_end + timedelta(days=1),
                                                      TODAY - timedelta(days=1)).isoformat(sep=" ")))
            card_id += 1

    return customers, cards, statements, transactions


# ===== 身分證字號（虛構，但符合檢查碼規則）=====
_ID_LETTER_CODES = {
    "A": 10, "B": 11, "C": 12, "D": 13, "E": 14, "F": 15, "G": 16, "H": 17, "I": 34,
    "J": 18, "K": 19, "L": 20, "M": 21, "N": 22, "O": 35, "P": 23, "Q": 24, "R": 25,
    "S": 26, "T": 27, "U": 28, "V": 29, "W": 32, "X": 30, "Y": 31, "Z": 33,
}


def _id_checksum_total(letter: str, digits: str) -> int:
    """計算身分證字號的檢查碼加權總和；總和能被 10 整除才是有效字號。"""
    code = _ID_LETTER_CODES[letter]
    weights = [8, 7, 6, 5, 4, 3, 2, 1, 1]
    return code // 10 + (code % 10) * 9 + sum(int(d) * w for d, w in zip(digits, weights))


def is_valid_national_id(national_id: str) -> bool:
    """檢查身分證字號格式（英文字母 + 性別碼 1/2 + 8 碼數字）與檢查碼是否正確。"""
    if len(national_id) != 10 or national_id[0] not in _ID_LETTER_CODES:
        return False
    if national_id[1] not in "12" or not national_id[1:].isdigit():
        return False
    return _id_checksum_total(national_id[0], national_id[1:]) % 10 == 0


def make_national_id(letter: str, first_eight: str) -> str:
    """first_eight 為性別碼加 7 碼流水號，自動補上檢查碼。"""
    for check in "0123456789":
        candidate = letter + first_eight + check
        if is_valid_national_id(candidate):
            return candidate
    raise ValueError("無法產生檢查碼")


def generate_netbank_accounts(first_customer_id: int, count: int):
    """額外持卡人的網銀帳號：username 為 user + 三位數客戶編號。"""
    rng = random.Random(RANDOM_SEED + 1)
    used = {a[1] for a in NETBANK_ACCOUNTS}
    accounts = []
    for i in range(count):
        customer_id = first_customer_id + i
        while True:
            letter = rng.choice("ABCDEFGHJKLMNPQRSTUVXYWZIO")
            national_id = make_national_id(
                letter, rng.choice("12") + "".join(str(rng.randint(0, 9)) for _ in range(7)))
            if national_id not in used:
                used.add(national_id)
                break
        accounts.append((customer_id, national_id, f"user{customer_id:03d}"))
    return accounts


@functools.lru_cache(maxsize=1)
def _seed_password_hash() -> str:
    """同一個程序只算一次（PBKDF2 刻意很慢，測試每次重建資料庫都算會拖慢很多）。"""
    return hash_password(SEED_PASSWORD)


def _insert(cur, customers, cards, statements, transactions) -> None:
    """把持卡人、卡片、帳單、交易四種資料批次寫入資料庫。"""
    cur.executemany("INSERT INTO customers (name, birthday, phone) VALUES (%s, %s, %s)", customers)
    cur.executemany(
        "INSERT INTO cards (customer_id, card_last4, product_name, credit_limit, "
        "statement_day, due_day, annual_fee) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        cards,
    )
    cur.executemany(
        "INSERT INTO statements (card_id, period_start, period_end, amount_due, "
        "min_payment, due_date, paid_status) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        statements,
    )
    cur.executemany(
        "INSERT INTO transactions (card_id, merchant, category, amount, txn_time) "
        "VALUES (%s, %s, %s, %s, %s)",
        transactions,
    )


def owner_database_url() -> str:
    """回傳 bank_owner 的連線字串（環境變數 OWNER_DATABASE_URL）；未設定時報錯。"""
    url = os.getenv("OWNER_DATABASE_URL")
    if not url:
        raise RuntimeError("未設定 OWNER_DATABASE_URL，請參考 .env.example 設定 .env。")
    return url


def _truncate_all(cur) -> None:
    """清空 public schema 的所有資料表並重設流水號（保留 Flyway 版本紀錄）；沒有資料表時報錯。"""
    cur.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> %s",
        (FLYWAY_HISTORY_TABLE,),
    )
    tables = [sql.Identifier("public", row[0]) for row in cur.fetchall()]
    if not tables:
        raise RuntimeError("資料庫尚未建立資料表，請先在專案根目錄執行 docker compose up -d（由 Flyway 建表）。")
    cur.execute(sql.SQL("TRUNCATE {} RESTART IDENTITY").format(sql.SQL(", ").join(tables)))


def build(url: Optional[str] = None) -> None:
    """清空所有資料後重新寫入種子資料（整個過程在同一個交易內）；url 必須是 bank_owner 的連線。"""
    with psycopg.connect(url or owner_database_url()) as conn:
        with conn.cursor() as cur:
            _truncate_all(cur)
            _insert(cur, CUSTOMERS, CARDS, STATEMENTS, TRANSACTIONS)
            _insert(cur, *generate_extra_data(len(CUSTOMERS) + 1, len(CARDS) + 1))
            accounts = NETBANK_ACCOUNTS + generate_netbank_accounts(
                len(CUSTOMERS) + 1, EXTRA_CUSTOMER_COUNT)
            password_hash = _seed_password_hash()
            cur.executemany(
                "INSERT INTO netbank_accounts (customer_id, national_id, username, password_hash) "
                "VALUES (%s, %s, %s, %s)",
                [(cid, nid, user, password_hash) for cid, nid, user in accounts],
            )
            cur.executemany(
                "INSERT INTO faq_categories (name) VALUES (%s)", [(n,) for n in FAQ_CATEGORIES]
            )
            for category, question, answer in FAQ_ENTRIES:
                cur.execute(
                    "INSERT INTO faq_entries (category_id, question, answer) "
                    "SELECT category_id, %s, %s FROM faq_categories WHERE name = %s",
                    (question, answer, category),
                )


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR.parent / ".env")
    build()
    print("已清空資料並寫入種子資料")
