# 系統流程圖

銀行信用卡客服 chatbot 的後端處理流程。安全限制（驗證、範圍、50% 上限）由程式碼守門，不只靠 system prompt。

```mermaid
flowchart TD
    U["使用者 (CLI)"] --> M["main.py 對話迴圈"]
    M --> A["agent.py 組裝 messages"]
    A --> C["Claude API<br/>system prompt + tools"]
    C --> D{"stop_reason"}
    D -- "tool_use" --> T["tools.py 執行工具"]
    T --> G{"程式碼守門<br/>已驗證? 範圍限制? 50% 上限?"}
    G -- "不通過" --> E["回傳錯誤或拒絕結果"]
    G -- "通過" --> DB[("SQLite<br/>customers / cards / statements<br/>transactions / FAQ")]
    DB --> R["工具結果"]
    E --> A
    R --> A
    D -- "end_turn" --> X["guardrails.py 卡號遮罩"]
    X --> L[("寫入對話紀錄<br/>chat_messages / tool_calls<br/>security_events")]
    L --> O["顯示回覆給使用者"]
    O --> U
    T -. "驗證嘗試" .-> AU[("auth_attempts")]
    T -. "調額申請" .-> LR[("limit_increase_requests")]
```

## 說明
- **tool-use 迴圈**：Claude 回傳 `tool_use` 時，由 `tools.py` 執行並把結果回填，直到 `end_turn` 才輸出給使用者。
- **程式碼守門**：帳戶工具不接受卡號參數，只讀 session 內已驗證的卡；未驗證一律回錯誤。
- **輸出前遮罩**：回覆與寫入對話紀錄前，都先經 `guardrails.py` 遮罩卡號。
