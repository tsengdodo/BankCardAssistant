import { Button } from '@/components/ui/button'

type HeroProps = { onOpenChat: () => void }

/** 首頁主視覺區塊，含開啟智能小助理的按鈕。 */
export function Hero({ onOpenChat }: HeroProps) {
  return (
    <section className="bg-primary text-white">
      <div className="mx-auto grid max-w-[1120px] items-center gap-12 px-6 py-14 min-[861px]:grid-cols-[1.1fr_.9fr] min-[861px]:py-[72px]">
        <div>
          <h1 className="text-[clamp(30px,4.4vw,46px)] font-bold leading-tight">
            卡片的事，<br />問一句就有答案
          </h1>
          <p className="mt-4 max-w-[34em] text-slate-300">
            查詢額度與帳單、申請調額、掛失補發。智能小助理全天候協助，需要時再轉接專人。
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button
              className="h-11 rounded-md bg-gold px-5 text-[15px] font-semibold text-white hover:bg-gold-dark"
              onClick={onOpenChat}
            >
              詢問智能小助理
            </Button>
            <Button
              variant="outline"
              className="h-11 rounded-md border-white/40 bg-transparent px-5 text-[15px] font-semibold text-white hover:bg-white/10 hover:text-white"
              render={<a href="#cards" />}
              nativeButton={false}
            >
              瀏覽信用卡
            </Button>
          </div>
        </div>

        <div
          role="img"
          aria-label="信用卡示意圖，卡號僅顯示末四碼 1234"
          className="flex aspect-[1.586] w-full max-w-[400px] flex-col justify-between rounded-[14px] bg-gradient-to-br from-brand via-[#172554] to-[#0b1230] p-7 shadow-[0_24px_48px_-12px_rgba(0,0,0,.5)] min-[861px]:-rotate-3 min-[861px]:justify-self-end"
        >
          <div className="h-[34px] w-11 rounded-md bg-gradient-to-br from-amber-300 to-gold" />
          <div className="text-xl font-medium tracking-[.14em] tabular-nums">•••• •••• •••• 1234</div>
          <div className="flex items-end justify-between text-[13px] text-blue-200">
            <span className="text-[15px] font-medium text-white">WANG XIAO MING</span>
            <span>有效期限 08/29</span>
          </div>
        </div>
      </div>
    </section>
  )
}
