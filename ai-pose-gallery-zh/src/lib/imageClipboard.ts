import { t } from '@/i18n'
import { loadReferenceImage } from '@/lib/recipeImages'

export function canvasToPng(canvas: HTMLCanvasElement, errorMessage = t('图片读取失败')): Promise<Blob> {
  return new Promise((resolve, reject) => canvas.toBlob((blob) => {
    if (blob) resolve(blob)
    else reject(new Error(errorMessage))
  }, 'image/png'))
}

export async function writePngToClipboard(loadPng: () => Promise<Blob>): Promise<void> {
  if (!navigator.clipboard?.write || typeof ClipboardItem === 'undefined') {
    throw new Error(t('当前浏览器不支持复制图片。'))
  }
  const png = loadPng()
  // Pass the promise directly to start the clipboard write while the click is still active.
  const write = navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]).catch((error: unknown) => {
    if (error instanceof DOMException && ['NotAllowedError', 'DataError'].includes(error.name)) {
      throw new Error(t('复制失败，请检查浏览器的剪贴板权限后重试。'))
    }
    throw error
  })
  await Promise.all([png, write])
}

export function copyImageToClipboard(imageUrl: string): Promise<void> {
  return writePngToClipboard(async () => {
    const image = await loadReferenceImage(imageUrl).catch(() => {
      throw new Error(t('图片读取失败'))
    })
    const canvas = document.createElement('canvas')
    canvas.width = image.naturalWidth
    canvas.height = image.naturalHeight
    const context = canvas.getContext('2d')
    if (!context) throw new Error(t('图片读取失败'))
    context.drawImage(image, 0, 0)
    return canvasToPng(canvas)
  })
}
