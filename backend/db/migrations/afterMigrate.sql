-- Flyway callback：每次 migrate 成功後執行（沒有新版本時也會執行），可重複執行。
-- 應用程式帳號 bank_app 只有 DML 權限；新增資料表後會自動涵蓋。
GRANT USAGE ON SCHEMA public TO bank_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO bank_app;

-- 版本紀錄只給 Flyway 使用，應用程式不能讀寫
REVOKE ALL ON flyway_schema_history FROM bank_app;
