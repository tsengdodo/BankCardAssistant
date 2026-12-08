/** 頁尾。 */
export function SiteFooter() {
  return (
    <footer className="bg-primary text-sm text-slate-400">
      {/* 底部多留空間，避免被固定的小助理按鈕蓋住 */}
      <div className="mx-auto flex max-w-[1120px] flex-wrap justify-between gap-4 px-6 pb-[104px] pt-8">
        <span>© 努比銀行 Nooby Bank（Prototype，非真實金融機構）</span>
        <span>客服專線 0800-000-000</span>
      </div>
    </footer>
  )
}
