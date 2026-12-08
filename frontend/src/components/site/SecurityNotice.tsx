import { TriangleAlert } from 'lucide-react'

/** 首頁安全提醒區塊。 */
export function SecurityNotice() {
  return (
    <aside aria-label="安全提醒" className="bg-muted">
      <div className="mx-auto flex max-w-[1120px] items-start gap-4 px-6 py-7">
        <TriangleAlert className="mt-0.5 size-6 shrink-0 text-gold" strokeWidth={1.8} aria-hidden="true" />
        <p className="text-primary">
          本行不會以電話、簡訊或智能小助理索取完整卡號、密碼或驗證碼。遇到可疑來電，請直接撥打卡片背面客服專線。
        </p>
      </div>
    </aside>
  )
}
