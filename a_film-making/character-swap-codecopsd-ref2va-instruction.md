# MiniMax H3 — CodecOPSD Extra Accelerated (Full Subject + Outfit + Background Swap)

## 1. Objective

Replace the **face/hair**, **outfit**, and **background** of a reference performance/dance video (`<Video 1>`) in a single pass using `gpu-cloud-runner`'s MiniMax H3 `ref2va` + `codecopsd_extra` pipeline, while preserving the performer's choreography, body proportions, hand gestures, facial expressions, and timing.

Verified working baseline: [run-report.json](/Users/hungnguyen/Documents/side-projects/gpu-cloud-runner/outputs/10-12-2026/10-12-2026-00-39/run-report.json) (`124` frames / `5.17s`, `768×1344`, 6 steps, face + outfit + night background locked from first frame to last frame).

---

## 2. Verified Pipeline & Runtime Settings

Run via `gpu-cloud-runner` ([minimax_h3_pipeline.py](/Users/hungnguyen/Documents/side-projects/gpu-cloud-runner/remote/minimax_h3_pipeline.py)):

- **Task / Preset:** `task = "ref2va"`, `codecopsd_extra = true` (`MINIMAX_H3_REF2VA_CODECOPSD_EXTRA`)
- **Models & LoRAs:**
  - Base UNet: `minimax_h3_ref2va_pruned_int8_convrot.safetensors` (`precision = "int8"`)
  - Text Encoder: `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` (`vlm_precision = "bf16"`)
  - Acceleration LoRA: `pika_h3_flex_ref2va_comfy_bf16.safetensors` (`strength = 1.0`)
  - CodecOPSD LoRA: `codecopsd_minimax_h3_ref2va.safetensors` (`strength = 1.0`, `sage_attention = true`)
  - Attention: `BlockSparseAttention` (`sol-attn`, `dense_blocks = "0, 1"`, `min_tokens = 12288`)
  - Reference VAE / Decode VAE: `taeh3.safetensors` / `minimax_h3_sol_vae_fp16.safetensors`
- **Sampler & Schedule (fixed for Pika H3 Flex):**
  - `steps = 6`, `sampler = "lcm"`
  - `ManualSigmas = "1.0, 0.972973, 0.923077, 0.8, 0.571429, 0.333333, 0.0"`
- **CodecOPSD Pruning Defaults:**
  - `codec_pruning = "default"` (`drop = 0.70` priority drop on `<Video 1>`)
  - `vlm_drop = true`
  - `picture_size = "Adjusted (CodecOPSD)"` (`short_edge` in `[1024, 2048]`)
  - `video_size = "Adjusted (CodecOPSD)"`
- **Resolution & Duration:**
  - Match `<Video 1>` aspect ratio strictly (e.g., `768 × 1344` for `9:16` portrait; do **not** render a `9:16` video at `768 × 1024` `3:4`, which causes framing drift).
  - Frame rate: `24` FPS.
  - Frame count must follow `17k + 5` (validate at **`124` frames / ~5.17s** first before scaling to `175` frames / ~7.29s).

---

## 3. Reference Input Rules (`<Picture 1..3>`, `<Video 1>`)

Because `CodecOPSDRef2VAEncode` encodes the full raw RGB frames of `<Video 1>` (without foreground matting) and prunes ~70% of condition tokens, weak or ambiguous image references will lose to `<Video 1>` after ~1 second (especially when `<Video 1>` steps back from close-up to wide framing).

### `<Video 1>` (Motion & Performance Source)
- Pre-normalize to `24 fps` CFR matching the target clip length (e.g., `*_ref_7s_24fps.mp4`).
- Keep `ref_videos` strictly to 1 video.

### `<Picture 1>` (Face & Hair Reference)
- Use a **single, clean portrait/headshot** (`1:1` or `3:4`).
- **Avoid multi-view 4-panel face collages** (e.g., `1024×3072` `3:1` strips): extreme aspect ratios weaken VLM/VAE identity locking and can induce unwanted head/body turnarounds.
- If the reference face looks too similar to the source performer (same hair/lighting/style), `<Picture 1>` may be ignored; choose a sharp, unmistakable portrait.

### `<Picture 2>` (Outfit Reference)
- Use a **visually distinct outfit** from the original clothing in `<Video 1>`. Passing a catalog sheet of the same outfit worn in `<Video 1>` reinforces the original performer and blocks face/body replacement.
- If the user requests an outfit description, verify it against `<Picture 2>`.

### `<Picture 3>` (Background Reference)
- Match orientation to the output video (portrait `9:16` background for `768×1344`).

---

## 4. Prompt Structure (Required Three-Section Ref2VA Schema)

Do **not** write free-form prose that opens with `"Preserve / Match <Video 1> frame by frame"` or ends with `"Match the camera angle and framing of <Video 1> throughout the clip"`. Always use the structured three-part schema (`subject_definitions`, `retention_analysis`, `detailed_description`):

### Prompt-writing rules

- In both `retention_analysis` and `detailed_description`, state that `<Subject 1>` replaces the original performer in `<Video 1>` and keeps the original actions and timing. Describe specific actions only if the user explicitly asks for them.
- Define the subject and scene in one short sentence each using the picture tags. Let the images supply the visual details. Include descriptions of appearance, clothing, or background only when the user explicitly requests them, and use only details visible in the referenced image.
- When the user asks for a prompt, return only the prompt. Include reference mappings, settings, or explanations only when requested.

### Template

```text
subject_definitions:
<Subject 1> uses the face and hair from <Picture 1> and the outfit from <Picture 2>.
<Scene 1> is the background from <Picture 3>.

retention_analysis:
<Video 1>: partially_preserved - retain the original actions and timing. Replace the original performer with <Subject 1> and the original background with <Scene 1>.
<Picture 1>: fully_preserved - face, skin tone, and hairstyle of <Subject 1> throughout every frame.
<Picture 2>: fully_preserved - outfit of <Subject 1> throughout every frame.
<Picture 3>: fully_preserved - fixed background <Scene 1> throughout the entire clip.

detailed_description:
[Shot 1] One continuous fixed-camera shot in <Scene 1>. <Subject 1> replaces the original performer in <Video 1> and follows the original actions and timing.
```

### Reference files from the verified run ([10-12-2026-00-39](/Users/hungnguyen/Documents/side-projects/gpu-cloud-runner/outputs/10-12-2026/10-12-2026-00-39/minimax-h3-api-prompt.json))

- Inputs: `face.png` (`<Picture 1>`), `1.png` (`<Picture 2>`), `Modern_Herringbone_Living_Room_at_Night.png` (`<Picture 3>`), `snaptik.vn_7716226688916426005_ref_7s_24fps.mp4` (`<Video 1>`).

---

## 5. Anti-Patterns to Avoid (Verified Failure Modes)

| Failure Mode | Symptom | Root Cause |
|---|---|---|
| Opening with long `<Video 1>` preservation rules | Video changes nothing (original person, outfit, and room stay) | Over-weighting `<Video 1>` before `<Picture 1..3>` are defined |
| Generic background text (`"reproduce layout, colors, and lighting"`) + trailing `"Match framing of <Video 1>"` | Background holds for ~1s then snaps back to `<Video 1>`'s room | The framing instruction reinforces the original room when `<Video 1>` zooms or steps back |
| Stale prompt text after swapping `<Picture 2>` | Outfit stays original or ignores `<Picture 2>` | Text description contradicts `<Picture 2>` image tokens in Qwen3-VL |
| Wrong output aspect ratio (e.g., `768×1024` for `9:16` video) | Subject drifts or turns unexpectedly | Canvas ratio mismatch against `<Video 1>` |
| Calling `<Picture 3>` with only 2 images uploaded | Missing/hallucinated background | Tag index mismatch (`ref_images` 1-based indexing) |

---

## 6. Pre-Flight Checklist & Fallbacks

Before submitting a job:
1. Confirm exact index mapping: `<Picture 1>` = `ref_images[0]`, `<Picture 2>` = `ref_images[1]`, `<Picture 3>` = `ref_images[2]`, `<Video 1>` = `ref_videos[0]`.
2. Verify every `<Picture N>` mentioned in the prompt exists in `ref_images` and is assigned the correct role.
3. Verify output dimensions match `<Video 1>`'s aspect ratio (`768×1344` for `9:16`) and start with `124` frames (`5.17s`) to validate identity + background lock before rendering longer clips.

If background bleed still occurs on a clip with large camera distance changes or extreme lighting contrast:
1. Test disabling VLM token dropping (`--no-vlm-drop`) or codec pruning (`--codec-pruning off`) to preserve 100% of `<Picture 3>`'s static tokens.
2. For stubborn source rooms, pre-matte/remove the background of `<Video 1>` to a neutral solid backdrop before passing it to `Ref2VA`, eliminating background token competition at the source.
