"""測試共用：每個測試都清空測試資料庫並重寫種子資料，彼此獨立。

資料重置用 bank_owner（TEST_OWNER_DATABASE_URL）；測試本身用 bank_app（TEST_DATABASE_URL），
權限與正式執行時相同，程式若需要 DML 以外的權限會直接在測試失敗。
"""
import os
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv
from psycopg.conninfo import conninfo_to_dict

from db import seed
from src import db

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def _required_env(name: str) -> str:
    """讀取必要的環境變數；未設定時讓測試失敗並說明。"""
    value = os.getenv(name)
    if not value:
        pytest.fail(f"未設定 {name}，請參考 .env.example 設定 .env。")
    return value


def test_database_url() -> str:
    """回傳測試資料庫的應用程式連線字串（bank_app）。"""
    return _required_env("TEST_DATABASE_URL")


def test_owner_database_url() -> str:
    """回傳測試資料庫的擁有者連線字串（bank_owner），只用來重置資料。"""
    return _required_env("TEST_OWNER_DATABASE_URL")


# 名稱以 test_ 開頭，避免被 pytest 當成測試
test_database_url.__test__ = False
test_owner_database_url.__test__ = False


def _db_name(url: str) -> str:
    """取出連線字串的資料庫名稱（不看帳號與主機寫法，localhost 與 127.0.0.1 視為相同）。"""
    return conninfo_to_dict(url).get("dbname", "")


@pytest.fixture
def fresh_conn():
    """每個測試前重置測試資料，提供一條 bank_app 連線；測試庫與開發庫同名時拒絕執行。"""
    app_url, owner_url = test_database_url(), test_owner_database_url()
    if _db_name(app_url) != _db_name(owner_url):
        pytest.fail("TEST_DATABASE_URL 與 TEST_OWNER_DATABASE_URL 指向不同資料庫，已中止。")
    dev_urls = [os.getenv("DATABASE_URL"), os.getenv("OWNER_DATABASE_URL")]
    if _db_name(owner_url) in [_db_name(u) for u in dev_urls if u]:
        pytest.fail("測試資料庫與開發資料庫相同，測試會清空開發資料，已中止。")
    try:
        seed.build(owner_url)
        conn = db.get_connection(app_url)
    except (psycopg.OperationalError, RuntimeError) as exc:
        pytest.fail(f"測試資料庫尚未就緒，請先在專案根目錄執行 docker compose up -d。\n{exc}")
    yield conn
    conn.close()
