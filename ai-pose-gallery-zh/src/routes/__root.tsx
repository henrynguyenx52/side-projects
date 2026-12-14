import type { QueryClient } from '@tanstack/react-query'
import { createRootRouteWithContext, Outlet } from '@tanstack/react-router'
import { useState, type MouseEvent } from 'react'
import { ImageViewer } from '@/components/common/ImageViewer'
import { AppHeader } from '@/components/layout/AppHeader'
import { AppSidebar } from '@/components/layout/AppSidebar'
import { RecipeDock } from '@/components/layout/RecipeDock'
import { SidebarInset, SidebarProvider } from '@/components/ui/sidebar'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { useLang } from '@/i18n'

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: RootLayout,
})

function RootLayout() {
  // 切换语言时以语言为 key 重新渲染界面
  const lang = useLang()
  const [preview, setPreview] = useState<{ url: string; alt: string } | null>(null)
  const openImagePreview = (event: MouseEvent<HTMLElement>) => {
    const image = event.target
    if (!(image instanceof HTMLImageElement) || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
    if (image.closest('[data-image-preview]')) return
    const url = image.dataset.previewSrc || image.currentSrc || image.src
    if (!url) return

    event.preventDefault()
    event.stopPropagation()
    setPreview({ url, alt: image.alt })
  }
  return (
    <TooltipProvider key={lang}>
      <SidebarProvider>
        <AppSidebar />
        <SidebarInset onClickCapture={openImagePreview}>
          <AppHeader />
          <main className="@container/main flex min-w-0 flex-1 flex-col px-4 pt-4 pb-10 sm:px-6 md:px-8">
            <div className="mx-auto flex min-w-0 w-full max-w-7xl flex-1 flex-col gap-4 md:gap-6">
              <Outlet />
            </div>
            <RecipeDock />
          </main>
        </SidebarInset>
      </SidebarProvider>
      <ImageViewer imageUrl={preview?.url} alt={preview?.alt} open={preview !== null} onOpenChange={(open) => { if (!open) setPreview(null) }} />
      <Toaster />
    </TooltipProvider>
  )
}
