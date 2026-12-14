import { loadDataLabels, poseKey, t, type DataLabels } from '@/i18n'
import { canvasToPng, writePngToClipboard } from '@/lib/imageClipboard'
import { loadReferenceImage, poseImagePath } from '@/lib/recipeImages'
import { PHOTO_STYLES, STYLE_PRESETS } from '@/services/aiGenerator'
import type { ExtraReferenceImage, RecipeState } from '@/types/gallery'

interface Reference {
  label: string
  src: string
}

export function buildChatGptRecipe(
  recipe: RecipeState,
  stylePreset: string,
  workflowImages: ExtraReferenceImage[],
  labels?: DataLabels,
) {
  const references: Reference[] = []
  const instructions: string[] = []
  const add = (label: string, src: string, describe: (number: number) => string) => {
    references.push({ label, src })
    instructions.push(`- ${describe(references.length)}`)
    return references.length
  }
  const { portrait, costume, pose, extraImages = [] } = recipe
  const characterSheets = workflowImages.filter((image) => image.role === 'character_sheet')
  const faceless = !portrait && !characterSheets.length && Boolean(costume && pose)

  for (const image of characterSheets) {
    add('Character sheet', image.url, (number) =>
      `Image ${number} shows multiple views of one character. Preserve the face, hair, skin tone, clothing, and accessories across views. Use the sheet as a character reference for a single finished image.`)
  }
  if (portrait) {
    const hair = portrait.发型名称 && portrait.发型名称 !== '标准基础款' ? portrait.标题 : portrait.发长
    const hairDescription = labels?.terms[hair]
    const outfit = costume ? '' : ' Keep the clothes and accessories visible in the portrait.'
    add('Portrait', portrait.原图 || portrait.缩略图, (number) =>
      `Use Image ${number} for the character's identity. Preserve the facial features, face shape, hairstyle${hairDescription ? ` (${hairDescription})` : ''}, hair color, and skin tone. Match all visible skin to the face.${outfit}`)
  }
  let outfitNumber: number | undefined
  if (costume) {
    const name = labels?.costumes[costume.id]
    outfitNumber = add('Outfit', costume.原图 || costume.预览图 || costume.缩略图, (number) =>
      `Use the complete outfit and accessories from Image ${number}${name ? ` (${name})` : ''}. Match the garments' cut, colors, materials, and details to the image.`)
  }
  if (pose) {
    const description = [labels?.poses[poseKey(pose.id)], labels?.terms[pose.角度]].filter(Boolean).join(', ')
    add(pose.useDepth ? 'Pose (depth map)' : 'Pose', poseImagePath(pose), (number) =>
      `Use Image ${number} for the pose, camera angle, and composition${description ? ` (${description})` : ''}. Avoid copying the pose reference's identity, clothing, or mannequin surface.${outfitNumber ? ` Dress the character in the outfit from Image ${outfitNumber}.` : ''}`)
  }
  if (faceless) {
    instructions.push('- Show an adult clothing model with a smooth, featureless face and natural, consistent skin tone. Leave the face without eyes, a nose, or a mouth.')
  }
  for (const image of workflowImages.filter((image) => image.role !== 'character_sheet')) {
    add('Workflow reference', image.url, (number) => `Use relevant visual details from Image ${number} as a supplemental reference.`)
  }
  for (const image of extraImages) {
    const name = /^[\w .-]+$/.test(image.name) ? ` (${image.name})` : ''
    add('Additional reference', image.url, (number) => `Draw relevant elements, accessories, backgrounds, or lighting from Image ${number}${name}.`)
  }
  const style = (STYLE_PRESETS[stylePreset] ?? STYLE_PRESETS.realistic).englishPrompt
  const photo = PHOTO_STYLES.has(stylePreset) || !(stylePreset in STYLE_PRESETS)
  const output = faceless ? 'outfit showcase' : photo ? 'realistic character photograph' : 'character image'
  const prompt = [
    `Create one finished ${output} using the numbered panels on the attached reference sheet.`,
    ...instructions,
    ...(style ? [`Style: ${style} Use natural proportions and hands, with consistent lighting.`] : []),
    'Keep the finished image free of text, logos, and watermarks.',
  ].join('\n')
  return { references, prompt }
}

type ModelAvailability = 'unavailable' | 'downloadable' | 'downloading' | 'available'

async function translateCustomPrompt(prompt: string): Promise<string> {
  const { LanguageDetector, Translator } = globalThis as typeof globalThis & {
    LanguageDetector?: {
      availability(): Promise<ModelAvailability>
      create(options: { signal: AbortSignal }): Promise<{
        detect(text: string): Promise<Array<{ detectedLanguage: string }>>
        destroy(): void
      }>
    }
    Translator?: {
      availability(options: { sourceLanguage: string; targetLanguage: string }): Promise<ModelAvailability>
      create(options: { sourceLanguage: string; targetLanguage: string; signal: AbortSignal }): Promise<{
        translate(text: string): Promise<string>
        destroy(): void
      }>
    }
  }
  const fallback = `Translate these instructions into English, then generate the image they describe:\n\n${prompt}`

  try {
    if (!LanguageDetector || !Translator || await LanguageDetector.availability() === 'unavailable') return fallback
    const signal = AbortSignal.timeout(8000)
    const detector = await LanguageDetector.create({ signal })
    const [language] = await detector.detect(prompt).finally(() => detector.destroy())
    const sourceLanguage = language?.detectedLanguage
    if (!sourceLanguage || sourceLanguage === 'und') return fallback
    if (sourceLanguage.split('-')[0] === 'en') return prompt

    const options = { sourceLanguage, targetLanguage: 'en' }
    if (await Translator.availability(options) === 'unavailable') return fallback
    const translator = await Translator.create({ ...options, signal })
    return await translator.translate(prompt).finally(() => translator.destroy()) || fallback
  } catch {
    return fallback
  }
}

function wrapPrompt(ctx: CanvasRenderingContext2D, prompt: string, width: number): string[] {
  const lines: string[] = []
  for (const paragraph of prompt.split(/\r?\n/)) {
    let line = ''
    for (const word of paragraph.split(/\s+/).filter(Boolean)) {
      const next = line ? `${line} ${word}` : word
      if (ctx.measureText(next).width <= width) {
        line = next
      } else {
        if (line) lines.push(line)
        line = ''
        for (const char of word) {
          if (ctx.measureText(line + char).width > width) {
            lines.push(line)
            line = ''
          }
          line += char
        }
      }
    }
    lines.push(line)
  }
  return lines
}

async function drawReferenceSheet(references: Reference[], prompt: string): Promise<Blob> {
  if (!references.length) throw new Error(t('请至少选择或上传 1 张参考图'))
  const images = await Promise.all(references.map(({ src }, index) => loadReferenceImage(src).catch(() => {
    throw new Error(t('无法复制第 {n} 张参考图，请将其作为图片文件上传后重试。', { n: index + 1 }))
  })))
  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')!
  const width = 1440
  const padding = 32
  const gap = 24
  const lineHeight = 36
  const promptFont = '27px system-ui, sans-serif'
  ctx.font = promptFont
  const lines = wrapPrompt(ctx, prompt, width - 2 * padding)
  const gridTop = 100 + lines.length * lineHeight
  const cols = Math.min(images.length, 3)
  const cardWidth = (width - 2 * padding - (cols - 1) * gap) / cols
  const cardHeight = 480
  const height = gridTop + Math.ceil(images.length / cols) * (cardHeight + gap) + padding - gap
  const scale = Math.min(1, 8192 / height, Math.sqrt(12_000_000 / (width * height)))
  canvas.width = Math.floor(width * scale)
  canvas.height = Math.floor(height * scale)
  ctx.scale(scale, scale)

  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, width, height)
  ctx.fillStyle = '#161b24'
  ctx.textBaseline = 'top'
  ctx.font = 'bold 32px system-ui, sans-serif'
  ctx.fillText('Image generation prompt', padding, padding)
  ctx.font = promptFont
  lines.forEach((line, index) => ctx.fillText(line, padding, 76 + index * lineHeight))

  images.forEach((image, index) => {
    const x = padding + (index % cols) * (cardWidth + gap)
    const y = gridTop + Math.floor(index / cols) * (cardHeight + gap)
    const header = 46
    const imageHeight = cardHeight - header
    const fit = Math.min(cardWidth / image.naturalWidth, imageHeight / image.naturalHeight)
    const w = image.naturalWidth * fit
    const h = image.naturalHeight * fit
    ctx.fillStyle = '#eef0f3'
    ctx.fillRect(x, y, cardWidth, cardHeight)
    ctx.fillStyle = '#161b24'
    ctx.font = 'bold 24px system-ui, sans-serif'
    ctx.fillText(`${index + 1}. ${references[index].label}`, x + 12, y + 10)
    ctx.drawImage(image, x + (cardWidth - w) / 2, y + header + (imageHeight - h) / 2, w, h)
  })

  return canvasToPng(canvas, t('拼图失败'))
}

export function copyRecipeForChatGpt(recipe: RecipeState, stylePreset: string, customPrompt: string | null, workflowImages: ExtraReferenceImage[]) {
  return writePngToClipboard(async () => {
    const exportRecipe = loadDataLabels('en').then((labels) => buildChatGptRecipe(recipe, stylePreset, workflowImages, labels))
    const text = customPrompt?.trim()
      ? translateCustomPrompt(customPrompt.trim())
      : exportRecipe.then(({ prompt }) => prompt)
    const [{ references }, prompt] = await Promise.all([exportRecipe, text])
    // Paste targets can choose text/plain over the image. The PNG carries both the references and prompt.
    return drawReferenceSheet(references, prompt)
  })
}
