import { useState } from 'react'
import { CopyIcon, LoaderCircleIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { t } from '@/i18n'
import { copyImageToClipboard } from '@/lib/imageClipboard'
import { toast } from '@/lib/notifications'

export function CopyImageButton({ imageUrl, size, className, label = t('复制图片') }: {
  imageUrl: string
  size?: 'default' | 'sm'
  className?: string
  label?: string
}) {
  const [copying, setCopying] = useState(false)

  const handleCopy = async () => {
    setCopying(true)
    try {
      await copyImageToClipboard(imageUrl)
      toast.success(t('图片已复制'))
    } catch (error) {
      toast.error(error instanceof Error ? error.message : t('图片读取失败'))
    } finally {
      setCopying(false)
    }
  }

  return (
    <Button type="button" variant="outline" size={size} className={className} disabled={copying} aria-busy={copying} onClick={handleCopy}>
      {copying ? <LoaderCircleIcon className="size-4 animate-spin motion-reduce:animate-none" /> : <CopyIcon className="size-4" />}
      <span>{label}</span>
    </Button>
  )
}
