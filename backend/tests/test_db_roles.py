"""資料庫帳號分權：bank_app 只有 DML，不能改結構、清空資料表、讀 Flyway 紀錄（不呼叫 Claude API）。"""
import psycopg
import pytest
from fastapi.testclient import TestClient

import api
from db import seed
from src import db

from conftest import test_database_url, test_owner_database_url


def test_app_role_has_no_admin_attributes(fresh_conn):
    """ROLE-01：應用程式連線是 bank_app，沒有管理權限，也不屬於其他角色、不擁有任何資料表。"""
    row = fresh_conn.execute(
        "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
        "FROM pg_roles WHERE rolname = current_user"
    ).fetchone()
    assert tuple(row) == ("bank_app", False, False, False, False, False)
    assert fresh_conn.execute(
        "SELECT count(*) FROM pg_auth_members WHERE member = current_user::regrole").fetchone()[0] == 0
    assert fresh_conn.execute(
        "SELECT count(*) FROM pg_tables WHERE tableowner = current_user").fetchone()[0] == 0


def test_app_role_has_only_dml_on_every_table(fresh_conn):
    """ROLE-02：每張業務資料表都剛好只有查詢、新增、修改、刪除四種權限。"""
    rows = fresh_conn.execute(
        "SELECT t.tablename, p.priv FROM pg_tables t "
        "CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', "
        "'TRUNCATE', 'REFERENCES', 'TRIGGER']) AS p(priv) "
        "WHERE t.schemaname = 'public' AND t.tablename <> 'flyway_schema_history' "
        "AND has_table_privilege(format('public.%I', t.tablename), p.priv)"
    ).fetchall()
    granted = {}
    for table, privilege in rows:
        granted.setdefault(table, set()).add(privilege)
    total = fresh_conn.execute(
        "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' "
        "AND tablename <> 'flyway_schema_history'").fetchone()[0]
    assert len(granted) == total > 0
    assert all(p == {"SELECT", "INSERT", "UPDATE", "DELETE"} for p in granted.values())


def test_app_role_can_insert_update_delete(fresh_conn):
    """ROLE-03：實際新增、修改、刪除一筆資料都成功。"""
    new_id = fresh_conn.execute(
        "INSERT INTO faq_categories (name) VALUES ('測試') RETURNING category_id").fetchone()[0]
    assert fresh_conn.execute(
        "UPDATE faq_categories SET name = '測試2' WHERE category_id = %s", (new_id,)).rowcount == 1
    assert fresh_conn.execute(
        "DELETE FROM faq_categories WHERE category_id = %s", (new_id,)).rowcount == 1


@pytest.mark.parametrize("statement", [
    "CREATE TABLE hacked (id INTEGER)",
    "CREATE TEMP TABLE hacked (id INTEGER)",
    "CREATE SCHEMA hacked",
    "ALTER TABLE customers ADD COLUMN hacked TEXT",
    "DROP TABLE security_events",
    "TRUNCATE security_events",
    "CREATE ROLE hacked",
    "SELECT * FROM flyway_schema_history",
])
def test_app_role_cannot_change_structure(fresh_conn, statement):
    """ROLE-04～11：建表、暫存表、建 schema、改表、刪表、清空、建帳號、讀 Flyway 紀錄都被資料庫拒絕。"""
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        fresh_conn.execute(statement)


def test_seed_requires_owner(fresh_conn):
    """ROLE-12：用 bank_app 執行種子腳本會被拒絕，既有資料不受影響。"""
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        seed.build(test_database_url())
    assert fresh_conn.execute("SELECT count(*) FROM customers").fetchone()[0] > 0


def test_api_refuses_to_start_without_data(fresh_conn, monkeypatch):
    """ROLE-13：有資料時啟動檢查通過；資料被清空後 API 拒絕啟動並提示執行 seed.py，不會自行寫入。"""
    monkeypatch.setenv("DATABASE_URL", test_database_url())
    assert db.startup_problem() is None
    with psycopg.connect(test_owner_database_url()) as owner:
        owner.execute("TRUNCATE customers CASCADE")
    with pytest.raises(RuntimeError, match="seed.py"):
        with TestClient(api.app):
            pass
    assert fresh_conn.execute("SELECT count(*) FROM customers").fetchone()[0] == 0


def test_missing_database_url_is_an_error(monkeypatch):
    """ROLE-14：未設定 DATABASE_URL 直接報錯，不會退回任何預設帳密。"""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        db.database_url()
