# Germany’s Economic Crisis and Hitler’s Rise to Power

A 30-second historical documentary built from original Three.js miniature sets. The delivery format is 1920×1080, 30 fps, H.264 with stereo AAC. Captions are supplied separately.

## Deliverables

- [Final MP4](output/final.mp4), [960×540 preview](output/preview.mp4) and [six-second bakery proof](output/proof-of-concept.mp4)
- [Narration WAV](output/narration.wav), [script](narration.json), [measured cues](assets/timing.json) and [SRT subtitles](output/subtitles.srt)
- [Contact sheet](output/contact-sheet.png), [scene plan](scene-plan.md), [claim ledger](research.md), [asset credits](asset-manifest.md) and [QA report](qa-report.md)
- [Scene entry point](index.html), [film edit](film.js) and [3D scenes](scenes/)

## Reuse in the next film

| Need | Existing Three.js builder | How to adapt it |
| --- | --- | --- |
| Pedestrian, worker or delegate | [`figure()`](scenes/figure.js#L8) | Set coat color, height and hat. Place and turn `root`, then animate `step(phase, stride, gesture)` from frame time. |
| Individual building details | [`windowFrame()`, `arch()`, `lamp()` and `paving()`](scenes/architecture.js) | Adjust dimensions, materials, panes and placement. Pass a seeded random generator to `paving()`. |
| Street, bakery or factory yard | [`buildStreet()`](scenes/street.js#L59), [`buildBakery()`](scenes/bakery.js#L87), [`buildFactory()`](scenes/factory.js#L50) | Reuse the full sets with their current actions and camera moves, or use the details above to dress a new set. |
| Parliament or government exterior | [`buildChamber()`](scenes/civic.js#L27), [`buildCivic()`](scenes/civic.js#L120) | The exterior includes separate appointment and door-closure moves on the same set. The chamber includes animated delegates. |

For another project using Explainer Video, place the selected modules and their local dependencies under its served directory. Use the [film edit](film.js) as the integration example. Call builders once at startup and drive the returned `move(progress, camera, portrait, time)` functions from the new cut timing.

A short brief can name the builders and the changes needed for the new shot. For example, “Reuse `figure()` and `buildFactory()`. Change the workers’ coats and the camera angle for the new scene.” This saves model context and geometry authoring. Rendering still runs at the new film’s frame count.

## Reproduce the renders

The separate sibling `explainer-video` checkout is at `94d8889b0caa869d4d901c31a4327c115c728095`. Install its locked packages with `npm ci --prefix explainer-video`. Use Node.js 22 or newer, Chrome or Chromium with WebGL, FFmpeg, and Python with NumPy and Pillow for visual QA and sound mixing. The renderer starts a loopback HTTP server. Set `CHROME_PATH` if Chrome is installed outside the upstream defaults.

From the workspace root, run the upstream renderer directly. The finished stereo master and timing JSON are included, so the renders do not need any TTS setup or remote media.

```sh
node explainer-video/core/render/render-video.mjs 'explainer-history-30s/index.html?proof=1' \
  --aspect 16:9 --fps 30 --out explainer-history-30s/output/proof-of-concept.mp4

node explainer-video/core/render/readcheck.mjs explainer-history-30s/index.html --aspect both

node explainer-video/core/render/render-video.mjs explainer-history-30s/index.html \
  --aspect 16:9 --fps 30 --scale 0.5 --audio explainer-history-30s/assets/master.wav \
  --out explainer-history-30s/output/preview.mp4

node explainer-video/core/render/render-video.mjs explainer-history-30s/index.html \
  --aspect 16:9 --fps 30 --audio explainer-history-30s/assets/master.wav \
  --out explainer-history-30s/output/final.mp4

python3 explainer-history-30s/contact_sheet.py explainer-history-30s/output/final.mp4 \
  explainer-history-30s/output/contact-sheet.png

node explainer-history-30s/verify-playback.mjs explainer-history-30s/output/final.mp4
```

To regenerate the voice, use the sibling `kokoro/kokoro.js` source checkout with its installed dependencies, local `am_michael` voice pack and a cached q8 ONNX model. Set `KOKORO_JS_ROOT` to point to another equivalent checkout. Speech is generated one phrase at a time, and the scene boundaries are computed from its measured onset samples.

```sh
node explainer-history-30s/narrate.mjs
python3 explainer-history-30s/mix.py
```
