# 系統流程圖

銀行信用卡客服 chatbot 的後端處理流程。安全限制（驗證、範圍、50% 上限）由程式碼守門，不只靠 system prompt。

```mermaid
flowchart TD
    U["使用者"] -- "CLI" --> M["main.py 對話迴圈"]
    U -- "網頁對話框" --> W["frontend 對話框<br/>chat-api.ts"]
    W -- "POST /api/chat" --> API["api.py<br/>依 session_id 取得或建立 ChatAgent"]
    M --> A["agent.py 組裝 messages"]
    API --> A
    A --> C["Claude API<br/>system prompt + tools"]
    C --> D{"stop_reason"}
    D -- "tool_use" --> T["tools.py 執行工具"]
    T --> G{"程式碼守門<br/>已驗證? 範圍限制? 50% 上限?"}
    G -- "不通過" --> E["回傳錯誤或拒絕結果"]
    G -- "通過" --> DB[("PostgreSQL<br/>customers / cards / statements<br/>transactions / FAQ")]
    DB --> R["工具結果"]
    E --> A
    R --> A
    D -- "end_turn" --> X["guardrails.py 卡號遮罩"]
    X --> L[("寫入對話紀錄<br/>chat_messages / tool_calls<br/>security_events")]
    L --> O["顯示回覆給使用者"]
    O --> U
    W -. "閒置逾時" .-> DEL["DELETE /api/chat/id<br/>清除後端 session"]
    DEL -.-> API
    T -. "驗證嘗試" .-> AU[("auth_attempts")]
    T -. "調額申請" .-> LR[("limit_increase_requests")]
```

## 說明
- **tool-use 迴圈**：Claude 回傳 `tool_use` 時，由 `tools.py` 執行並把結果回填，直到 `end_turn` 才輸出給使用者。
- **程式碼守門**：帳戶工具不接受卡號參數，只讀 session 內已驗證的卡；未驗證一律回錯誤。
- **輸出前遮罩**：回覆與寫入對話紀錄前，都先經 `guardrails.py` 遮罩卡號。
- **兩個入口**：CLI（`main.py`）與網頁（前端對話框 → `api.py`）共用同一個 `ChatAgent`，安全限制不因入口而異。
- **網頁 session**：`session_id` 由伺服器發放，驗證狀態只存在後端記憶體；同一段對話一次只處理一則訊息。前端重新整理即為新對話。
- **資料庫**：PostgreSQL（本機以 `docker compose up -d` 啟動），連線字串來自 `DATABASE_URL`。CLI 與 API 啟動時若資料表不存在，會自動執行 `seed.py` 建立種子資料；連不上資料庫時 CLI 會提示啟動 Docker。每段對話使用一條 autocommit 連線，對話結束時關閉。
- **閒置清除**：前端 2 分鐘提醒、再 2 分鐘結束並呼叫 `DELETE /api/chat/{session_id}`；後端另有 5 分鐘閒置上限與 200 段對話上限當保險。
