import { useEffect, useRef, useState } from 'react'
import { House, LogOut, Menu, UserRound, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import type { AuthState } from '@/lib/auth-api'

const NAV = [
  { label: '首頁', href: '#', current: true },
  { label: '信用卡', href: '#cards' },
  { label: '貸款', href: '#' },
  { label: '投資理財', href: '#' },
  { label: '優惠活動', href: '#' },
]

type SiteHeaderProps = {
  auth: AuthState
  onLoginClick: () => void
  onLogoutClick: () => void
}

/** 頁首：品牌、主選單（手機版可收合）與網銀登入 / 登出按鈕。 */
export function SiteHeader({ auth, onLoginClick, onLogoutClick }: SiteHeaderProps) {
  const [menuState, setMenuOpen] = useState(false)
  const menuBtn = useRef<HTMLButtonElement>(null)
  const isDesktop = useMediaQuery('(min-width: 861px)')
  // 視窗拉寬到桌面版時，選單視為關閉
  const menuOpen = menuState && !isDesktop

  useEffect(() => {
    if (!menuOpen) return
    /** 按 Esc 收起手機版選單，並把焦點還給選單按鈕。 */
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMenuOpen(false)
        menuBtn.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [menuOpen])

  return (
    <header className="sticky top-0 z-20 border-b bg-card">
      <a
        href="#main"
        className="absolute -left-[999px] top-2 z-[100] bg-white px-3 py-2 focus:left-2"
      >
        跳到主要內容
      </a>
      <div className="mx-auto flex h-16 max-w-[1120px] items-center justify-between gap-3 px-6 min-[861px]:gap-6">
        <a href="#" className="flex items-center gap-2.5 text-primary">
          <span className="grid size-7 place-items-center rounded-sm bg-primary text-white" aria-hidden="true">
            <House className="size-4" strokeWidth={2.4} />
          </span>
          <span className="flex flex-col leading-tight">
            <span className="text-lg font-bold">努比銀行</span>
            <span className="text-xs font-medium tracking-wide text-muted-foreground">Nooby Bank</span>
          </span>
        </a>

        <nav
          id="main-nav"
          aria-label="主選單"
          className={
            'text-[15px] text-muted-foreground ' +
            'max-[860px]:absolute max-[860px]:inset-x-0 max-[860px]:top-16 max-[860px]:flex-col max-[860px]:border-b max-[860px]:bg-card max-[860px]:px-6 max-[860px]:pb-4 max-[860px]:pt-2 max-[860px]:shadow-lg ' +
            (menuOpen ? 'max-[860px]:flex' : 'max-[860px]:hidden') +
            ' min-[861px]:flex min-[861px]:gap-7'
          }
        >
          {NAV.map((item) => (
            <a
              key={item.label}
              href={item.href}
              aria-current={item.current ? 'page' : undefined}
              onClick={() => setMenuOpen(false)}
              className={
                'border-b-2 border-transparent hover:border-gold hover:text-primary aria-[current=page]:border-gold aria-[current=page]:text-primary ' +
                'max-[860px]:min-h-12 max-[860px]:border-b max-[860px]:border-border max-[860px]:py-3.5 last:max-[860px]:border-b-0 ' +
                'min-[861px]:py-5'
              }
            >
              {item.label}
            </a>
          ))}
        </nav>

        <div className="flex items-center gap-3 max-[860px]:ml-auto">
          {auth.loggedIn ? (
            <>
              <span className="flex items-center gap-1.5 text-[15px] font-medium text-primary">
                <UserRound className="size-4" aria-hidden="true" />
                {auth.nameMasked} 您好
              </span>
              <Button variant="outline" className="h-11 gap-1.5 rounded-md px-4 text-[15px] font-semibold" onClick={onLogoutClick}>
                <LogOut className="size-4" aria-hidden="true" />
                登出
              </Button>
            </>
          ) : (
            <Button className="h-11 rounded-md px-5 text-[15px] font-semibold" onClick={onLoginClick}>
              登入網路銀行
            </Button>
          )}
          <Button
            ref={menuBtn}
            variant="outline"
            size="icon"
            className="size-11 min-[861px]:hidden"
            aria-expanded={menuOpen}
            aria-controls="main-nav"
            aria-label={menuOpen ? '關閉選單' : '開啟選單'}
            onClick={() => setMenuOpen((v) => !v)}
          >
            {menuOpen ? <X className="size-5" /> : <Menu className="size-5" />}
          </Button>
        </div>
      </div>
    </header>
  )
}
