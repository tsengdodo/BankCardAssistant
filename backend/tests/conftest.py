"""測試共用：每個測試都把 TEST_DATABASE_URL 指向的資料庫清空重建，彼此獨立。"""
import os
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv

from db import seed
from src import db

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

DEFAULT_TEST_DATABASE_URL = "postgresql://bank:bank_local_dev@localhost:5432/bank_test"


def test_database_url() -> str:
    """回傳測試資料庫連線字串：環境變數 TEST_DATABASE_URL，未設定時用本機 bank_test。"""
    return os.getenv("TEST_DATABASE_URL") or DEFAULT_TEST_DATABASE_URL


test_database_url.__test__ = False  # 名稱以 test_ 開頭，避免被 pytest 當成測試


@pytest.fixture
def fresh_conn():
    """每個測試前清空並重建測試資料庫，提供一條連線；TEST_DATABASE_URL 與 DATABASE_URL 相同時拒絕執行。"""
    url = test_database_url()
    if url == db.database_url():
        pytest.fail("TEST_DATABASE_URL 與 DATABASE_URL 相同，測試會清空開發資料庫，已中止。")
    try:
        seed.build(url)
    except psycopg.OperationalError as exc:
        pytest.fail(
            "無法連線到測試資料庫，請先在專案根目錄執行 docker compose up -d。\n"
            f"TEST_DATABASE_URL={url}\n{exc}"
        )
    conn = db.get_connection(url)
    yield conn
    conn.close()
