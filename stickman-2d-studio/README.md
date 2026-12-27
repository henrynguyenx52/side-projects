# stickman-2d-studio

Reusable 2D stickman cartoon video generator built with **Remotion 4 + Modular SVG Rigs + Local Kokoro TTS + Rhubarb Lip Sync**.

## Quick Start

1. Edit or copy a script JSON (see [demo-20s.json](./scripts/demo-20s.json)):
   - Each turn sets `speaker` (`left` | `right`), `text`, `camera` (`wide` | `left` | `right`), `speakerPose`, `speakerEmotion`, `listenerPose`, `listenerEmotion`.
2. Build audio + Rhubarb lip-sync timeline + subtle warm pad bed:
   ```bash
   node scripts/build-timeline.mjs --script scripts/demo-20s.json
   ```
3. Preview interactively or render MP4:
   ```bash
   npm run dev
   npm run render
   ```

## Available Poses & Expressions

- **Arm poses (`ArmPose`):** `rest_lap`, `crossed`, `point`, `explain`, `shrug`, `chin_think`
- **Expressions (`Emotion`):** `neutral`, `annoyed`, `shocked`, `angry`, `smug`, `squint` (plus automatic deterministic blinking)
- **Mouth sprites (`MouthShape`):** All 9 Rhubarb extended shapes (`A`, `B`, `C`, `D`, `E`, `F`, `G`, `H`, `X`)

## Key Files

- [Stickman.tsx](./src/components/Stickman.tsx) — Layered SVG character rig (glasses, optional tie, poses, emotions, auto-blink, 9 Rhubarb visemes)
- [StickmanBarDemo.tsx](./src/compositions/StickmanBarDemo.tsx) — Shared 2D stage with spring-eased virtual camera (`wide`/`left`/`right`) and audio sequencing
- [Captions.tsx](./src/components/Captions.tsx) — Top rounded title pill and word-by-word synced captions
- [build-timeline.mjs](./scripts/build-timeline.mjs) — Local Kokoro-82M synthesis, FFmpeg loudness normalization, Rhubarb `-d` transcript lip sync, BGM generator
- [bar-bg.png](./public/assets/bar-bg.png) — 1080×1920 2D cartoon bar background (stools at `x=268`, `x=810`, seat top `y=1276`)
