import { useState } from 'react'
import { ChatWidget } from '@/components/chat/ChatWidget'
import { CardsSection } from '@/components/site/CardsSection'
import { Hero } from '@/components/site/Hero'
import { QuickServices } from '@/components/site/QuickServices'
import { SecurityNotice } from '@/components/site/SecurityNotice'
import { SiteFooter } from '@/components/site/SiteFooter'
import { SiteHeader } from '@/components/site/SiteHeader'

export default function App() {
  const [chatOpen, setChatOpen] = useState(false)
  return (
    <>
      <SiteHeader />
      <main id="main">
        <Hero onOpenChat={() => setChatOpen(true)} />
        <QuickServices />
        <CardsSection />
        <SecurityNotice />
      </main>
      <SiteFooter />
      <ChatWidget open={chatOpen} onOpenChange={setChatOpen} />
    </>
  )
}
