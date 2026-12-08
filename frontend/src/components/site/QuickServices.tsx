import { CreditCard, Clock, ShieldCheck, TrendingUp, type LucideIcon } from 'lucide-react'

const SERVICES: { icon: LucideIcon; title: string; desc: string }[] = [
  { icon: CreditCard, title: '帳單與額度', desc: '本期應繳、可用額度' },
  { icon: TrendingUp, title: '申請調額', desc: '提高信用額度' },
  { icon: ShieldCheck, title: '掛失補發', desc: '卡片遺失或被盜' },
  { icon: Clock, title: '繳費期限', desc: '查詢繳款日與方式' },
]

/** 首頁快速服務區塊。 */
export function QuickServices() {
  return (
    <section aria-label="快速服務" className="border-b bg-card">
      <ul className="mx-auto grid max-w-[1120px] grid-cols-2 min-[861px]:grid-cols-4">
        {SERVICES.map(({ icon: Icon, title, desc }, i) => (
          <li
            key={title}
            className={
              'border-border ' +
              (i % 2 === 1 ? 'border-l ' : '') +
              (i >= 2 ? 'border-t ' : '') +
              'min-[861px]:border-t-0 ' +
              (i > 0 ? 'min-[861px]:border-l' : 'min-[861px]:border-l-0')
            }
          >
            <a href="#" className="flex min-h-[88px] items-center gap-3.5 px-5 py-6 transition-colors hover:bg-background">
              <Icon className="size-7 shrink-0 text-brand" strokeWidth={1.8} aria-hidden="true" />
              <div>
                <strong className="block text-base font-semibold">{title}</strong>
                <span className="text-sm text-muted-foreground">{desc}</span>
              </div>
            </a>
          </li>
        ))}
      </ul>
    </section>
  )
}
