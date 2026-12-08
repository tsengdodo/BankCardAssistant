import { useCallback, useEffect, useState } from 'react'
import { LoginDialog } from '@/components/auth/LoginDialog'
import { ChatWidget } from '@/components/chat/ChatWidget'
import { CardsSection } from '@/components/site/CardsSection'
import { Hero } from '@/components/site/Hero'
import { QuickServices } from '@/components/site/QuickServices'
import { SecurityNotice } from '@/components/site/SecurityNotice'
import { SiteFooter } from '@/components/site/SiteFooter'
import { SiteHeader } from '@/components/site/SiteHeader'
import { fetchAuthStatus, LOGGED_OUT, logout, type AuthState } from '@/lib/auth-api'

// 登入中時定期向後端確認狀態，讓 15 分鐘閒置登出能反映在畫面上
const AUTH_POLL_MS = 60 * 1000

/** 頁面根元件：管理網銀登入狀態、登入視窗與小助理的開關，並組合首頁各區塊。 */
export default function App() {
  const [chatOpen, setChatOpen] = useState(false)
  const [loginOpen, setLoginOpen] = useState(false)
  const [auth, setAuth] = useState<AuthState>(LOGGED_OUT)

  /** 向後端查詢最新的登入狀態並更新畫面；後端沒開時維持原狀。 */
  const refreshAuth = useCallback(() => {
    fetchAuthStatus()
      .then(setAuth)
      .catch(() => {
        /* 後端沒開時維持原狀 */
      })
  }, [])

  useEffect(() => {
    refreshAuth()
    window.addEventListener('focus', refreshAuth)
    return () => window.removeEventListener('focus', refreshAuth)
  }, [refreshAuth])

  useEffect(() => {
    if (!auth.loggedIn) return
    const timer = window.setInterval(refreshAuth, AUTH_POLL_MS)
    return () => window.clearInterval(timer)
  }, [auth.loggedIn, refreshAuth])

  /** 登出網銀並把畫面切回未登入狀態。 */
  async function handleLogout() {
    await logout()
    setAuth(LOGGED_OUT)
  }

  return (
    <>
      <SiteHeader auth={auth} onLoginClick={() => setLoginOpen(true)} onLogoutClick={() => void handleLogout()} />
      <main id="main">
        <Hero onOpenChat={() => setChatOpen(true)} />
        <QuickServices />
        <CardsSection />
        <SecurityNotice />
      </main>
      <SiteFooter />
      <ChatWidget open={chatOpen} onOpenChange={setChatOpen} auth={auth} />
      <LoginDialog
        open={loginOpen}
        onClose={() => setLoginOpen(false)}
        onLoggedIn={(state) => {
          setAuth(state)
          setLoginOpen(false)
        }}
      />
    </>
  )
}
