/** 首頁信用卡介紹區塊。 */
export function CardsSection() {
  return (
    <section id="cards" className="py-[72px]">
      <div className="mx-auto max-w-[1120px] px-6">
        <h2 className="text-[28px] font-semibold leading-snug text-primary">選一張適合日常的卡</h2>
        <p className="mt-2 max-w-[40em] text-muted-foreground">依消費習慣挑選，年費與回饋條件寫在最前面。</p>

        <div className="mt-9 grid gap-6 min-[861px]:grid-cols-[1.4fr_1fr]">
          <article className="rounded-[10px] border border-gold-line bg-gold-soft p-8">
            <h3 className="text-[22px] font-semibold text-primary">日常現金回饋卡</h3>
            <p className="mt-2.5 text-muted-foreground">超市、餐飲與交通固定回饋，不用記活動日期。</p>
            <ul className="mb-6 mt-4 list-disc space-y-1 pl-5">
              <li>國內一般消費 1% 回饋</li>
              <li>指定通路最高 3%</li>
              <li>首年免年費</li>
            </ul>
            <a href="#" className="border-b-2 border-current pb-px font-semibold text-brand">
              查看卡片詳情
            </a>
          </article>

          <article className="rounded-[10px] border bg-card p-8">
            <h3 className="text-[22px] font-semibold text-primary">旅遊白金卡</h3>
            <p className="mt-2.5 text-muted-foreground">海外刷卡回饋與機場接送。</p>
            <p className="mt-4">
              <a href="#" className="border-b-2 border-current pb-px font-semibold text-brand">
                比較卡片
              </a>
            </p>
          </article>
        </div>
      </div>
    </section>
  )
}
