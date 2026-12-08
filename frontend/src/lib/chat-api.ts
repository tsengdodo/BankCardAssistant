// 對話 API 的唯一出口：POST /api/chat（開發時由 Vite 代理到 FastAPI，見 vite.config.ts）。
// session_id 由後端發放，只存在記憶體中：重新整理頁面就是一段新的對話（驗證狀態也會重來）。
let sessionId: string | null = null

type ChatResponse = { session_id: string; reply: string; session_reset: boolean }

/** 結束目前的對話並通知後端清除驗證狀態；失敗也沒關係（後端閒置逾時會自行清除）。 */
export async function endChatSession(): Promise<void> {
  const id = sessionId
  sessionId = null
  if (!id) return
  try {
    await fetch(`/api/chat/${encodeURIComponent(id)}`, { method: 'DELETE' })
  } catch {
    /* 忽略 */
  }
}

/** 送出一則訊息並回傳小助理的回覆；後端開了新對話時，在回覆前加上提示。 */
export async function sendChatMessage(text: string): Promise<string> {
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, message: text }),
  })
  if (!res.ok) {
    throw new Error(`chat request failed: ${res.status}`)
  }
  const data = (await res.json()) as ChatResponse
  sessionId = data.session_id
  return data.session_reset
    ? `（先前的對話已結束，已為您開始新的對話。）\n${data.reply}`
    : data.reply
}
