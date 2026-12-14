import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buildChatGptRecipe } from '../src/lib/chatgptClipboard'
import { uploadedReferences } from '../src/lib/recipeImages'

test('ChatGPT prompt numbers match every reference panel, including a depth pose and extras', () => {
  const portrait = uploadedReferences('Face', '/face.png', 128, 128, 1).portrait
  const costume = uploadedReferences('Outfit', '/outfit.png', 128, 128, 1).costume
  const pose = { ...uploadedReferences('Pose', 'img/full/P001.png', 128, 128, 1).pose, source: undefined, useDepth: true }
  const { references, prompt } = buildChatGptRecipe({
    portrait,
    costume,
    pose,
    extraImages: [{ id: 'extra', name: 'Backdrop', url: '/backdrop.png' }],
  }, 'film', [
    { id: 'workflow', name: '', url: '/workflow.png' },
    { id: 'sheet', name: '', url: '/sheet.png', role: 'character_sheet' },
  ])

  assert.deepEqual(references.map((image) => image.src), [
    '/sheet.png', '/face.png', '/outfit.png', 'img/depth/full/P001.webp', '/workflow.png', '/backdrop.png',
  ])
  assert.match(prompt, /Image 1 shows multiple views/)
  assert.match(prompt, /Use Image 2 for the character's identity/)
  assert.match(prompt, /outfit and accessories from Image 3/)
  assert.match(prompt, /Use Image 4 for the pose/)
  assert.match(prompt, /details from Image 5/)
  assert.match(prompt, /Image 6 \(Backdrop\)/)
  assert.match(prompt, /35 mm Fujifilm/)
})
