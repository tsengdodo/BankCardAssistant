// 網銀登入 API 的出口（對話仍只經 chat-api.ts）。
// 登入狀態存在 HttpOnly cookie（nb_session），JavaScript 讀不到，只能問後端 /api/auth/me。

export type AuthState = { loggedIn: boolean; nameMasked: string | null }

export const LOGGED_OUT: AuthState = { loggedIn: false, nameMasked: null }

type AuthStatusResponse = { logged_in: boolean; name_masked: string | null }

/** 把後端回傳的欄位名稱（snake_case）轉成前端使用的狀態格式。 */
function toState(data: AuthStatusResponse): AuthState {
  return { loggedIn: data.logged_in, nameMasked: data.name_masked }
}

/** 查詢目前登入狀態（同時會延長網銀的閒置期限）。 */
export async function fetchAuthStatus(): Promise<AuthState> {
  const res = await fetch('/api/auth/me')
  if (!res.ok) throw new Error(`auth status failed: ${res.status}`)
  return toState((await res.json()) as AuthStatusResponse)
}

export type LoginInput = { nationalId: string; username: string; password: string }

/** 登入成功回傳新的狀態；失敗時丟出 Error，message 是可以直接顯示給使用者的文字。 */
export async function login(input: LoginInput): Promise<AuthState> {
  let res: Response
  try {
    res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        national_id: input.nationalId,
        username: input.username,
        password: input.password,
      }),
    })
  } catch {
    throw new Error('系統暫時無法連線，請稍後再試。')
  }
  if (res.ok) return toState((await res.json()) as AuthStatusResponse)
  if (res.status === 401 || res.status === 423) {
    const data = (await res.json().catch(() => null)) as { detail?: unknown } | null
    if (typeof data?.detail === 'string') throw new Error(data.detail)
  }
  if (res.status === 422) throw new Error('請完整填寫身分證字號、使用者代號與密碼。')
  throw new Error('系統暫時無法登入，請稍後再試。')
}

/** 登出網銀；連線失敗也不處理，後端閒置逾時會自動登出。 */
export async function logout(): Promise<void> {
  try {
    await fetch('/api/auth/logout', { method: 'POST' })
  } catch {
    /* 後端閒置逾時也會自動登出 */
  }
}
