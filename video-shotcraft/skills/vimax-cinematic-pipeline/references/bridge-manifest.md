# Bridge manifest

Use a JSON file as the shared contract between the cinematic planner, ViMax renderer and Remotion editor. Keep source media paths relative to the project when practical.

## Minimum shape

```json
{
  "version": 1,
  "title": "Film title",
  "aspect_ratio": "16:9",
  "fps": 24,
  "target_duration_seconds": 10,
  "visual_continuity": {
    "characters": [],
    "environment": "",
    "palette_and_lighting": "",
    "screen_direction": ""
  },
  "shots": [
    {
      "id": "shot-001",
      "beat": "establish",
      "narrative_purpose": "Establish the isolated subject and the surrounding scale.",
      "timeline": {
        "duration_seconds": 2.2,
        "head_handle_seconds": 0.4,
        "tail_handle_seconds": 0.5
      },
      "framing": {
        "shot_size": "wide",
        "lens_character": "24mm wide-angle with natural depth",
        "angle": "eye level",
        "composition": "subject on left third; open negative space to the right"
      },
      "performance": {
        "primary_action": "The subject stops and looks toward the distant light.",
        "emotional_change": "uncertain to alert"
      },
      "camera": {
        "movement": "slow_dolly_in",
        "motivation": "Narrow attention as the subject notices the light.",
        "start_state": "wide and stable",
        "end_state": "medium-wide, settled for the cut"
      },
      "frames": {
        "first_frame": "artifacts/shot-001/first-frame.png",
        "last_frame": null
      },
      "renderer": {
        "provider": "muse",
        "prompt_file": "prompts/shot-001.txt",
        "source_clip": "renders/shot-001.mp4",
        "negative_constraints": [
          "no internal cuts",
          "no additional zoom",
          "no identity or wardrobe change",
          "no scene morphing"
        ]
      },
      "edit": {
        "transition_in": {"type": "hard_cut", "duration_frames": 0},
        "transition_out": {"type": "match_cut", "duration_frames": 4},
        "audio_cue": "low impact as the gaze locks",
        "video_shotcraft_recipe": null
      }
    }
  ]
}
```

## Invariants

- Shot IDs are stable across retries.
- Planned timeline duration excludes head/tail handles.
- The sum of shot durations minus transition overlaps matches the target duration.
- `primary_action` contains one dominant action arc.
- `camera.movement` contains one dominant camera behavior; a settle is part of that behavior, not a second move.
- A non-hard transition includes a motivation or selected video-shotcraft recipe.
- Renderer outputs never overwrite approved reference images or previous takes. Record take selection separately when producing alternatives.

## Transition ownership

- `hard_cut`, `dissolve`, `fade` and ordinary `match_cut`: editor-owned.
- `whip_pan`: normally editor-owned using compatible outgoing/incoming motion; generate directional motion in both adjacent shots only when required.
- Morphing environments, portals or object-carried transitions: may require renderer material, but the editor still owns the cut point and duration.

