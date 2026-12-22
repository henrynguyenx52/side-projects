# Asset manifest and credits

| Asset | Creator and provenance | License and use |
| --- | --- | --- |
| Street, bakery, factory, chamber, government entrance, human figures | Original Three.js models built for this film. Geometry, colors, grain, cobbles, wood, bricks, smoke and props are constructed locally from fixed seeds. | Original project assets. The opening and closing labels identify the scenes as illustrative reconstructions. |
| Bakery sign, bread and paper notes | Original procedural textures and geometry. The word *Bäckerei* identifies the shop. The paper designs use abstract ornaments and carry no numbers or denominations. | Original project assets. |
| Score and environmental sounds | Original additive score, filtered noise and synthesized footsteps, factory rotation, paper and door sounds from [mix.py](mix.py). | Original project audio. No sampled recordings. |
| English US narration | [Kokoro-82M v1.0 ONNX](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX), CPU/q8, Kokoro JS 1.2.1, voice `am_michael`, speed 1.17. Local 24 kHz mono generation and sample-based phrase timing. | Apache-2.0 model and [Kokoro](https://github.com/hexgrad/kokoro) library. Generic synthesized narrator. |
| Stage, lighting, motion, text registry, renderer | [doorlessai/explainer-video](https://github.com/doorlessai/explainer-video/tree/94d8889b0caa869d4d901c31a4327c115c728095), [Three.js 0.170.0](https://github.com/mrdoob/three.js/tree/r170) and [Playwright Core 1.65.2](https://www.npmjs.com/package/playwright-core/v/1.65.2). | Explainer Video and Three.js MIT. Playwright Core Apache-2.0. Dependency notices remain in the installed packages and upstream checkout. |
| Typography | Georgia and local system sans-serif selected by Chromium. | Host operating system fonts. Font files are not distributed with the project. |

All rendering inputs resolve on the local machine. Historical sources appear in the [claim ledger](research.md). The film uses no archival media.
