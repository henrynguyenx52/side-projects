# Production QA

Completed 15 December 2026. Local production used Chrome 159.0.8154.59, Node.js 26.13.1, FFmpeg 9.0.2 and Explainer Video commit `94d8889b0caa869d4d901c31a4327c115c728095`. The upstream working tree stayed clean. Direct project and dependency costs were US$0.

## Engine and render audit

All five requested style IDs exist in the checkout. The [Fern demo](https://github.com/doorlessai/explainer-video/tree/94d8889b0caa869d4d901c31a4327c115c728095/styles/fern-3d-crime-room) validated the native WebGL world, shadows and renderer and informed the use of instanced geometry and individual hinge pivots. The `finance-diorama-3d` demo informed counterside composition, `epichistory-3d-campaign` informed atmospheric depth, `token-senate-diagram` informed seating geometry, and `lemmino-noir-dossier` informed the restrained reconstruction labels. The film shares the upstream `ExplainerStage`, physical-world lighting and perspective camera, seeded motion functions, scene resolver and playback renderer. All sets and media were authored for this project.

The dependency lockfile installation required registry access after the isolated install returned `ENOTFOUND`. Headless Chrome and the renderer needed permission to bind a loopback server after the sandboxed run returned `EPERM`. The approved local runs completed.

```sh
node explainer-video/core/render/render-video.mjs fern-3d-crime-room \
  --aspect 16:9 --duration 2 --fps 15 --scale 0.5 --out /private/tmp/explainer-upstream-demo.mp4
```

The unchanged upstream test rendered 30 frames at 960×540 in 9.23 s. The exact project render, playback and contact sheet commands are in the [README](README.md).

## Verified files

| File | Video | Audio | Wall-clock render time |
| --- | --- | --- | --- |
| [Bakery proof](output/proof-of-concept.mp4) | 1920×1080, H.264, 30 fps, 180 frames, 6.000 s | Silent visual proof | 9.70 s |
| [Preview](output/preview.mp4) | 960×540, H.264, 30 fps, 900 frames, 30.000 s | AAC-LC stereo, 48 kHz | 35.06 s |
| [Final](output/final.mp4) | 1920×1080, H.264 High, full-range 8-bit 4:2:0, 30 fps, 900 frames, 30.000 s | AAC-LC stereo, 48 kHz, 30.000 s | 37.12 s |
| [Narration](output/narration.wav) | — | 24 kHz mono float PCM, 30.000 s including padding | — |

Final SHA-256 is `b7744640aaef22ad4ee300da3e0850e0aba1159b5b0979fdf69796b2efaac1c7`.

## Visual and audio checks

- Full-resolution bakery samples showed the far-right paper stack touching the frame edge. The revised camera gives the loaf and all eight stacks room throughout the action. The factory backdrop gained buildings and the closing shot now cuts directly to the doorway before retreating.
- The upstream visual check passed at 16:9 and 9:16 with no page errors, text collisions or out-of-frame text. The contact sheets cover the first, middle and last decoded frames of each of six shots. Reviewing the adjacent cut frames confirmed all five transitions, including the close-in cut at 22.367 s.
- FFmpeg decoded the final MP4 and found zero black intervals. Its freeze detector reported the intentional closing hold from approximately 28.933 s. In a separate muted real-time browser test, Chrome played to 30.000 s and reported 900 decoded and 900 sampled frames, zero dropped frames and no stalls after playback began. Motion samples included all five cuts.
- Final AAC measures **−16.1 LUFS integrated** and **−1.5 dBTP**. The phrase onsets in the [subtitles](output/subtitles.srt) correspond to the measured voice samples. The first cue starts at 0.416 s and the last ends at 29.243 s.
- The listening connector’s review blocked exporting the locally generated audio. Audio QA used FFmpeg analysis and offline speech recognition. Faster Whisper matched all seven lines on the voice-active region decoded from the final AAC after normalization of typography and spelling. An unfiltered pass emitted stray words over the music tail. After 29.320 s the isolated narration measured below the 16-bit analysis floor and the final mix averaged −42.0 dBFS. The visual review used stills and native Chrome playback metrics.

## Scope and credits

The film contains five hand-built sets and six camera shots. The civic exterior appears in both the appointment and the closure. The figures have deliberately simplified, limited articulation. The factory and parliamentary emblems of unemployment and political division are qualitative. The civic closure is a visual metaphor and both the opening and the closing identify the reconstructions. The [research ledger](research.md) documents claims and wording choices. The [asset manifest](asset-manifest.md) records original visuals and audio, MIT engine and Three.js dependencies, and Apache-2.0 Kokoro and Playwright licensing.
