-- 建立資料庫與分權帳號。由 docker-compose 的 db-init 以管理員帳號執行，可重複執行；
-- 改了 .env 的密碼後重跑一次，就會更新 bank_owner / bank_app 的密碼。
--   bank_owner：擁有資料庫，可執行 DDL（Flyway、種子腳本使用）
--   bank_app  ：只有 DML（API、CLI 使用），資料表權限由 migrations/afterMigrate.sql 授予
\set ON_ERROR_STOP on
\getenv owner_password BANK_OWNER_PASSWORD
\getenv app_password BANK_APP_PASSWORD

-- ===== 帳號 =====
SELECT format('CREATE ROLE %I', r) FROM unnest(ARRAY['bank_owner', 'bank_app']) AS r
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) \gexec

ALTER ROLE bank_owner WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    PASSWORD :'owner_password';
ALTER ROLE bank_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    PASSWORD :'app_password';

-- ===== 資料庫：bank（開發）、bank_test（離線測試） =====
SELECT format('CREATE DATABASE %I OWNER bank_owner', d) FROM unnest(ARRAY['bank', 'bank_test']) AS d
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = d) \gexec

-- 收回 PUBLIC 預設的連線與暫存表權限，只讓 bank_app 連線
REVOKE ALL ON DATABASE bank, bank_test FROM PUBLIC;
GRANT CONNECT ON DATABASE bank, bank_test TO bank_app;
