import { useEffect, useRef, useState, type FormEvent } from 'react'
import { LockKeyhole, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { login, type AuthState } from '@/lib/auth-api'

type LoginDialogProps = {
  open: boolean
  onClose: () => void
  onLoggedIn: (state: AuthState) => void
}

const FIELD_CLASS = 'h-11 rounded-md border-slate-400 bg-card px-3 text-base md:text-base'

/**
 * 網銀登入視窗：身分證字號、使用者代號、密碼三欄，登入成功後通知上層更新狀態。
 * 使用原生 <dialog>：showModal() 內建焦點鎖定、Esc 關閉與背景遮罩。
 */
export function LoginDialog({ open, onClose, onLoggedIn }: LoginDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [nationalId, setNationalId] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    const el = dialog.current
    if (!el) return
    if (open && !el.open) el.showModal()
    if (!open && el.open) el.close()
  }, [open])

  /** 清空密碼與錯誤訊息（關閉視窗或登入成功時呼叫）。 */
  function reset() {
    setPassword('')
    setError(null)
  }

  /** 送出登入表單：成功時清空欄位並通知上層，失敗時顯示錯誤並清空密碼。 */
  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (submitting) return
    setSubmitting(true)
    setError(null)
    try {
      const state = await login({ nationalId: nationalId.trim().toUpperCase(), username: username.trim(), password })
      setNationalId('')
      setUsername('')
      reset()
      onLoggedIn(state)
    } catch (err) {
      setPassword('')
      setError(err instanceof Error ? err.message : '系統暫時無法登入，請稍後再試。')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <dialog
      ref={dialog}
      aria-labelledby="login-title"
      onClose={() => {
        reset()
        onClose()
      }}
      className="m-auto w-[400px] max-w-[calc(100vw-32px)] rounded-[14px] bg-card p-0 text-foreground shadow-[0_24px_56px_-12px_rgba(15,23,42,.45)] backdrop:bg-slate-900/50"
    >
      <div className="flex items-center gap-3 bg-primary px-5 py-4 text-white">
        <LockKeyhole className="size-5" aria-hidden="true" />
        <h2 id="login-title" className="text-lg font-semibold">登入網路銀行</h2>
        <Button
          variant="ghost"
          size="icon"
          className="ml-auto size-10 rounded-full text-white hover:bg-white/10 hover:text-white"
          aria-label="關閉登入視窗"
          onClick={() => dialog.current?.close()}
        >
          <X className="size-5" />
        </Button>
      </div>

      <form onSubmit={onSubmit} className="flex flex-col gap-4 p-5" noValidate>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="login-national-id" className="text-sm font-medium">身分證字號</label>
          <Input
            id="login-national-id"
            value={nationalId}
            onChange={(e) => setNationalId(e.target.value)}
            autoComplete="off"
            maxLength={10}
            required
            className={FIELD_CLASS + ' uppercase'}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="login-username" className="text-sm font-medium">使用者代號</label>
          <Input
            id="login-username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            maxLength={50}
            required
            className={FIELD_CLASS}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="login-password" className="text-sm font-medium">密碼</label>
          <Input
            id="login-password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            maxLength={128}
            required
            className={FIELD_CLASS}
          />
        </div>

        {error && (
          <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-destructive">
            {error}
          </p>
        )}

        <Button
          type="submit"
          disabled={submitting || !nationalId.trim() || !username.trim() || !password}
          className="h-11 rounded-md text-[15px] font-semibold"
        >
          {submitting ? '登入中…' : '登入'}
        </Button>
        <p className="text-[12.5px] text-muted-foreground">
          連續輸入錯誤 5 次，帳號將被鎖定。閒置 15 分鐘會自動登出。
        </p>
      </form>
    </dialog>
  )
}
