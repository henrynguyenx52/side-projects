# Integration map

Read this before modifying the repositories or assigning a failure to the wrong layer.

## Current repository responsibilities

### ViMax

- `interfaces/shot_description.py`: existing shot and motion data model.
- `agents/storyboard_artist.py`: storyboard creation and first/motion/last-frame decomposition.
- `pipelines/script2video_pipeline.py`: frame generation, per-shot video calls and final concatenation.
- `agents/camera_image_generator.py`: camera-tree continuity and transition-derived reference frames.
- `tools/`: image/video provider adapters, including provider-specific duration behavior.

The existing ViMax render call primarily forwards `motion_desc` plus `audio_desc`. When integrating this skill, the bridge-manifest prompt should become the renderer input, and planned duration must remain separate from provider generation duration.

### video-shotcraft

- `references/shots/camera/`: motivated camera and spatial-motion recipes.
- `references/shots/transition/`: transition recipes.
- `references/sequences/`: full-film structures and pacing patterns.
- `references/music-beat-sync.md`: music analysis and cut alignment.
- `references/sound-design.md`: sound grammar and mix guidance.
- `references/aesthetic-rules.md`: visual QA.
- `assets/lib/ClipCard.tsx`: optional treatment for footage used as a card or spatial object.
- `workbench/`: editable shot, transition, caption and audio timeline.

## Ownership by symptom

- **Shot feels long:** planner duration or editor trim; do not first blame the video model.
- **Random camera movement:** prompt construction and camera motivation.
- **Character or wardrobe drift:** ViMax references, first/last frames or renderer retry.
- **Bad cut despite two good clips:** edit point, handles or transition selection.
- **Transition hides a jump but still feels wrong:** continuity planning; simplify to a truthful cut and repair the adjacent shot if needed.
- **Film lacks energy:** beat structure, shot-scale progression, performance or sound design before adding more effects.
- **Film is busy but not cinematic:** reduce camera/transition variety and restore holds, hierarchy and motivated movement.

## Recommended implementation direction

Keep the bridge manifest outside provider-specific code. Add a narrow adapter that converts one manifest shot into:

1. ViMax reference-frame requirements;
2. a video-model prompt;
3. provider generation parameters;
4. a rendered source-clip record;
5. Remotion timeline props.

Avoid embedding video-shotcraft's whole product-promo workflow inside ViMax. Reuse its shot knowledge and editor while keeping AI rendering as an independent stage.
