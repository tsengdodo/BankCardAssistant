import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { MessageCircleMore, Sparkles, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import type { AuthState } from '@/lib/auth-api'
import { endChatSession, sendChatMessage } from '@/lib/chat-api'

// greeting：開場招呼語，對話開始前依登入狀態即時顯示，送出第一則訊息時固定下來
type Message = { id: number; role: 'bot' | 'me'; text: string; greeting?: boolean }

const GREETING_GUEST =
  '您好，我是智能小助理。可以協助查詢額度、帳單、申請調額或掛失。查詢帳戶資料前需要確認身分：您可以先登入網路銀行，或在對話中提供卡號末四碼與生日。請問需要什麼？'
/** 依登入狀態產生開場招呼語。 */
const greetingFor = (auth: AuthState) =>
  auth.loggedIn
    ? `${auth.nameMasked ?? ''} 您好，您已登入網路銀行，可以直接查詢額度、帳單或申請調額。請問需要什麼？`
    : GREETING_GUEST
const LOGIN_NOTICE = '您已登入網路銀行，接下來可以直接查詢帳戶資料。'
const LOGOUT_NOTICE = '您已登出網路銀行。如需查詢帳戶資料，請重新登入，或提供卡號末四碼與生日驗證身分。'
const QUICK_REPLIES = ['查詢可用額度', '申請提高額度', '信用卡掛失']

// 閒置處理：2 分鐘沒有操作先提醒，再過 2 分鐘仍沒有操作就結束對話
const IDLE_WARN_MS = 2 * 60 * 1000
const IDLE_END_MS = 2 * 60 * 1000
const IDLE_WARN_TEXT = '還在嗎？若 2 分鐘內沒有任何操作，為了保護您的帳戶資料，這次對話將自動結束。想繼續的話，輸入任何訊息即可。'
const IDLE_END_TEXT = '因為已有一段時間沒有操作，為了保護您的帳戶資料，這次對話已結束。需要協助時，歡迎隨時重新開始。'

type Status = 'active' | 'warned' | 'ended'

// 登入／登出提醒的 id 用負數遞減，不會和 nextId 產生的正數 id 撞號
let nextNoticeId = -1

type ChatWidgetProps = { open: boolean; onOpenChange: (open: boolean) => void; auth: AuthState }

/** 智能小助理：右下角開啟按鈕與對話視窗，負責收發訊息、閒置提醒與結束、手機全螢幕版面。 */
export function ChatWidget({ open, onOpenChange, auth }: ChatWidgetProps) {
  const [messages, setMessages] = useState<Message[]>([{ id: 0, role: 'bot', text: '', greeting: true }])
  const [showChips, setShowChips] = useState(true)
  const [draft, setDraft] = useState('')
  const [waiting, setWaiting] = useState(false)
  const [status, setStatus] = useState<Status>('active')
  const [started, setStarted] = useState(false) // 是否已送出過訊息（後端已有對話）
  const [activityTick, setActivityTick] = useState(0) // 每次有操作就 +1，重新計時

  const nextId = useRef(1)
  const panel = useRef<HTMLDivElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const launcher = useRef<HTMLButtonElement>(null)
  const wasOpen = useRef(false)

  const isPhone = useMediaQuery('(max-width: 480px)')

  /** 記錄使用者有操作：解除閒置提醒狀態並重新開始計時。 */
  const markActive = useCallback(() => {
    setStatus((s) => (s === 'warned' ? 'active' : s))
    setActivityTick((t) => t + 1)
  }, [])

  /** 開關對話視窗，同時視為一次操作。 */
  const setOpen = useCallback(
    (value: boolean) => {
      markActive()
      onOpenChange(value)
    },
    [markActive, onOpenChange],
  )

  /** 在對話中加入一則小助理訊息。 */
  const addBotMessage = useCallback((text: string) => {
    setMessages((m) => [...m, { id: nextId.current++, role: 'bot', text }])
  }, [])

  // 對話進行中登入或登出：補一則提醒（在渲染期間比對前一次的狀態，避免 effect 內 setState）
  const [prevLoggedIn, setPrevLoggedIn] = useState(auth.loggedIn)
  if (prevLoggedIn !== auth.loggedIn) {
    setPrevLoggedIn(auth.loggedIn)
    if (started && status !== 'ended') {
      setMessages((m) => [...m, { id: nextNoticeId--, role: 'bot', text: auth.loggedIn ? LOGIN_NOTICE : LOGOUT_NOTICE }])
    }
  }

  // 閒置計時：對話框開著、或已經開始對話時才計時；等待回覆期間暫停
  const armed = (open || started) && status !== 'ended' && !waiting
  useEffect(() => {
    if (!armed) return
    const timer = window.setTimeout(
      () => {
        if (status === 'active') {
          setStatus('warned')
          addBotMessage(IDLE_WARN_TEXT)
        } else {
          setStatus('ended')
          addBotMessage(IDLE_END_TEXT)
          void endChatSession()
        }
      },
      status === 'active' ? IDLE_WARN_MS : IDLE_END_MS,
    )
    return () => window.clearTimeout(timer)
  }, [armed, status, activityTick, addBotMessage])

  /** 對話結束後重新開始：清空訊息、回到開場招呼語並重新計時。 */
  function restart() {
    setMessages([{ id: nextId.current++, role: 'bot', text: '', greeting: true }])
    setShowChips(true)
    setStarted(false)
    setStatus('active')
    setActivityTick((t) => t + 1)
    window.setTimeout(() => input.current?.focus(), 0)
  }

  // 開啟時聚焦輸入框；關閉時把焦點還給按鈕
  useEffect(() => {
    if (open) input.current?.focus()
    else if (wasOpen.current) launcher.current?.focus()
    wasOpen.current = open
  }, [open])

  // Esc 關閉
  useEffect(() => {
    if (!open) return
    /** 按 Esc 關閉對話視窗。 */
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, setOpen])

  // 手機全螢幕：鎖住背景捲動
  useEffect(() => {
    if (!(open && isPhone)) return
    document.body.classList.add('chat-lock')
    return () => document.body.classList.remove('chat-lock')
  }, [open, isPhone])

  // 手機全螢幕：跟著「可視區域」縮放，避免被虛擬鍵盤蓋住
  useEffect(() => {
    const el = panel.current
    const vv = window.visualViewport
    if (!el || !vv || !open || !isPhone) return
    /** 依可視區域調整對話視窗的高度與位置，並捲到最新訊息。 */
    const fit = () => {
      el.style.height = `${vv.height}px`
      el.style.top = `${vv.offsetTop}px`
      el.style.bottom = 'auto'
      if (log.current) log.current.scrollTop = log.current.scrollHeight
    }
    fit()
    vv.addEventListener('resize', fit)
    vv.addEventListener('scroll', fit)
    return () => {
      vv.removeEventListener('resize', fit)
      vv.removeEventListener('scroll', fit)
      el.style.height = el.style.top = el.style.bottom = ''
    }
  }, [open, isPhone])

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [messages])

  /** 送出一則訊息給後端並顯示回覆；等待期間停止閒置計時，失敗時顯示錯誤訊息。 */
  async function send(text: string) {
    const content = text.trim()
    if (!content || waiting || status === 'ended') return
    markActive()
    setStarted(true)
    setShowChips(false)
    const greeting = greetingFor(auth)
    setMessages((m) => [
      ...m.map((x) => (x.greeting ? { ...x, text: greeting, greeting: false } : x)),
      { id: nextId.current++, role: 'me', text: content },
    ])
    setWaiting(true)
    try {
      const reply = await sendChatMessage(content)
      setMessages((m) => [...m, { id: nextId.current++, role: 'bot', text: reply }])
    } catch {
      setMessages((m) => [
        ...m,
        { id: nextId.current++, role: 'bot', text: '系統暫時無法回應，請稍後再試或聯絡真人客服。' },
      ])
    } finally {
      setWaiting(false)
    }
  }

  /** 表單送出：清空輸入框並送出內容。 */
  function onSubmit(e: FormEvent) {
    e.preventDefault()
    const text = draft
    setDraft('')
    void send(text)
  }

  return (
    <>
      <Button
        ref={launcher}
        aria-expanded={open}
        aria-controls="chat-panel"
        onClick={() => setOpen(true)}
        className={
          'fixed z-50 h-14 gap-2.5 rounded-full bg-gold pl-4 pr-[22px] text-base font-semibold text-white shadow-[0_10px_24px_-6px_rgba(15,23,42,.45)] hover:bg-gold-dark ' +
          'bottom-[max(24px,env(safe-area-inset-bottom))] right-[max(24px,env(safe-area-inset-right))] ' +
          'max-[480px]:bottom-[max(16px,env(safe-area-inset-bottom))] max-[480px]:right-[max(16px,env(safe-area-inset-right))] ' +
          (open ? 'hidden' : '')
        }
      >
        <MessageCircleMore className="size-[26px]" strokeWidth={1.8} aria-hidden="true" />
        智能小助理
      </Button>

      {open && (
        <div
          ref={panel}
          id="chat-panel"
          role="dialog"
          aria-modal="false"
          aria-labelledby="chat-title"
          onPointerDown={markActive}
          onKeyDown={markActive}
          className={
            'animate-in fade-in zoom-in-95 slide-in-from-bottom-2 fixed z-[60] flex origin-bottom-right flex-col overflow-hidden bg-card duration-200 ' +
            'bottom-6 right-6 h-[560px] max-h-[calc(100dvh-48px)] w-[380px] max-w-[calc(100vw-32px)] rounded-[14px] shadow-[0_24px_56px_-12px_rgba(15,23,42,.45)] ' +
            'max-[480px]:bottom-0 max-[480px]:right-0 max-[480px]:h-dvh max-[480px]:max-h-dvh max-[480px]:w-screen max-[480px]:max-w-none max-[480px]:rounded-none'
          }
        >
          <div className="flex items-center gap-3 bg-primary px-4 py-3.5 text-white max-[480px]:pt-[calc(14px+env(safe-area-inset-top))]">
            <span className="grid size-10 shrink-0 place-items-center rounded-full bg-gold" aria-hidden="true">
              <Sparkles className="size-[22px]" strokeWidth={1.8} />
            </span>
            <div>
              <h2 id="chat-title" className="text-base font-semibold leading-snug">智能小助理</h2>
              <small className="text-[13px] text-slate-300">信用卡客服・全天候服務</small>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="ml-auto size-11 rounded-full text-white hover:bg-white/10 hover:text-white"
              aria-label="關閉對話視窗"
              onClick={() => setOpen(false)}
            >
              <X className="size-5" strokeWidth={2} />
            </Button>
          </div>

          <div
            ref={log}
            role="log"
            aria-live="polite"
            onWheel={markActive}
            onTouchMove={markActive}
            className="flex flex-1 flex-col gap-3 overflow-y-auto overscroll-contain bg-background p-4"
          >
            {messages.map((m) => (
              <div
                key={m.id}
                className={
                  'max-w-[82%] whitespace-pre-wrap rounded-xl px-3.5 py-2.5 text-[15px] leading-relaxed ' +
                  (m.role === 'bot'
                    ? 'self-start rounded-bl-sm border bg-card'
                    : 'self-end rounded-br-sm bg-brand text-white')
                }
              >
                {m.greeting ? greetingFor(auth) : m.text}
              </div>
            ))}
            {showChips && status !== 'ended' && (
              <div className="flex flex-wrap gap-2">
                {QUICK_REPLIES.map((q) => (
                  <Button
                    key={q}
                    variant="outline"
                    className="h-11 rounded-full border-brand bg-card px-3.5 text-sm font-medium text-brand hover:bg-brand-soft hover:text-brand"
                    onClick={() => void send(q)}
                  >
                    {q}
                  </Button>
                ))}
              </div>
            )}
          </div>

          <div className="bg-muted px-4 py-2 text-[12.5px] text-muted-foreground">請勿在對話中輸入完整卡號或密碼。</div>
          {status === 'ended' ? (
            <div className="border-t bg-card p-3 pb-[calc(12px+env(safe-area-inset-bottom))]">
              <Button className="h-11 w-full rounded-md text-[15px] font-semibold" onClick={restart}>
                重新開始對話
              </Button>
            </div>
          ) : (
          <form
            onSubmit={onSubmit}
            className="flex gap-2 border-t bg-card p-3 pb-[calc(12px+env(safe-area-inset-bottom))]"
          >
            <label htmlFor="chat-input" className="sr-only">輸入訊息</label>
            <Input
              ref={input}
              id="chat-input"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="輸入您的問題"
              autoComplete="off"
              className="h-11 flex-1 rounded-md border-slate-400 bg-card px-3 text-base md:text-base"
            />
            <Button type="submit" disabled={waiting} className="h-11 min-w-16 rounded-md px-4 text-[15px] font-semibold">
              送出
            </Button>
          </form>
          )}
        </div>
      )}
    </>
  )
}
