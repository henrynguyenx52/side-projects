---
name: video-scripting
description: Writes, reviews, and revises storyboard scripts and shot lists from a story, scene, or screenplay; once the storyboard is approved, guides visual style approval, reference sheet image generation, and MiniMax H3 handoff packaging for gpu-cloud-runner. Use for creative shot design, Japanese anime or photorealistic visual storytelling, cinematic composition, emotional pacing, visual transitions, and preparing film projects for MiniMax H3.
---

# Video Scripting & Film Asset Prep

Write and refine the storyboard script first. End Stage 1 at the written storyboard until the user approves it; do not generate images, videos, or video generation prompts prematurely. Once the storyboard is approved, run Stage 2 (unified visual style + reference sheet image generation) and Stage 3 (save the project and MiniMax H3 handoff for `gpu-cloud-runner`).

## Load the upstream director

1. From this skill's directory, open [the upstream director](../../../ai-film-skills/skills/ai-storyboard-director/SKILL.md) in the existing checkout. The equivalent path from the workspace root is `ai-film-skills/skills/ai-storyboard-director/SKILL.md`. Read it on invocation and follow its instructions for the current stage. If a required file is missing, report the missing path.
2. Resolve the director's `references/` and `scripts/` paths from **its** directory. Use its work-to-reference table:
   - **Stage 1 (Storyboard):** Start with `references/shot-design-engine.md`. Read `references/creative-shot-ideas.md` when exploring a meaningful alternative or transition, and consult cinematography, color, framing, or optical modules only when the scene calls for them. For a local revision, read the current script and affected context first and preserve approved decisions.
   - **Stage 2 (Reference Sheets):** Read `references/project-visual-style.md` before designing or generating any character, vehicle/prop, or scene sheet. Consult `ai-film-skills/skills/character-asset/SKILL.md`, `prop-asset/SKILL.md`, `scene-asset/SKILL.md`, or `female-image-aesthetics/SKILL.md` only when their domain rules apply.
   - **Stage 3 (MiniMax H3 Handoff):** Read `references/production-contract.md` when compiling the approved storyboard and sheets into MiniMax H3 prompts.
3. Read the source scene, the latest brief, and any adjacent beats needed for continuity. Preserve the user's story facts, dialogue, style, duration, and approved direction. Use the user's language and format when specified.

## Stage 1 · Design and deliver the storyboard

- Identify the emotional turn and the visible action that makes it legible. Decide whose experience leads, what the audience knows at each beat, and when its attention shifts. Let that progression determine the shots and their lengths.
- Use Japanese anime visual storytelling as the default where the brief leaves the medium open. Consider held poses against moving background layers, strong silhouettes, expressive negative space, selective motion, and shifts between graphic and spatial depth. Write what changes in the frame and what the viewer should notice. Select techniques that fit the beat.
- For the most important open beat, compare genuinely different ways to stage or reveal it. Vary viewpoint, distance, occlusion, or when information becomes visible. Choose the version that gives the performance and story the most force. An establishing shot, a static frame, or a conventional cut can earn its place when it performs a specific job.
- Look for transitions motivated by the scene's shapes, movement, sound, or emotional change. Where a surprising cut earns its place, specify the outgoing image or sound, the cue for the cut, and what the incoming frame reveals. Let a new frame reframe what the audience just saw. Preserve enough geography and cause and effect for the reveal to read.
- Compose the start, decisive change, and end of each significant shot. Use blocking, frame edges, depth, light, and silence to guide attention. Give gestures, dialogue, discoveries, and reactions time to land.

Read the draft from a first-time viewer's perspective before delivering it. Trace the emotional turn and each reveal using only what is on the page. Flag placeholder coverage, repeated viewpoints, decorative moves, predictable cuts, and any transition that could belong to another scene. Rework each weak beat that is open for revision and reread its neighboring shots. Check continuity of action, geography, eyelines, props, light, and sound where relevant. Verify that the actual action, dialogue, and holds fit the requested running time.

Return the storyboard in the user's format. The upstream default is time, framing and viewpoint, camera, image and action, and dialogue or sound. Put intended edits at the relevant shot boundary. Include alternate treatments only when requested, as alternatives within the storyboard. Wait for user approval before moving to Stage 2.

## Stage 2 · Unified visual style and reference sheet generation (after script approval)

Once the storyboard is approved (and the user asks to generate reference images or proceed with production):

1. **Approve the Unified Visual Style first.** Following `references/project-visual-style.md`, present a cohesive **Unified Visual Style Template & Master Style Prompt** (medium, realism level, color domain & placement, lighting/contrast, material response, and lens/imaging reference) and get user confirmation before writing or running asset-specific prompts. If the user shifts medium or realism after the script (e.g., from 2D anime to high-realism live-action), capture that change in the approved style template without altering locked story beats.
2. **Generate isolated asset sheets.** Create only the sheets required by the script (typically Character turnaround sheet, key Prop/Vehicle multi-view sheet, and Scene/Environment multi-panel sheet) with zero text, zero labels, and zero watermarks:
   - Embed the approved Master Style Prompt consistently across every sheet.
   - When using **ChatGPT** via browser, open a **fresh new chat for each sheet** so earlier sheets never bleed into later assets, wait for full completion, and download the generated PNGs.
   - If the user requests a costume, appearance, or design change, revise the specific asset prompt and regenerate cleanly from text/approved baseline—never feed failed images into subsequent generations.
3. **Inspect and verify before approval.** View every generated image file directly to check identity consistency across views, lighting direction, material fidelity, and absence of text/artifacts. Keep sheets in `pending_review` until the user approves them.

## Stage 3 · Save project and MiniMax H3 handoff for `gpu-cloud-runner`

Store every approved film project in its own folder under [the storyboard workspace](../../../ai-video-screenwriter/README.md) at `ai-video-screenwriter/projects/<slug>/` (keeping `gpu-cloud-runner/outputs/` solely for rendered GPU videos):

```text
ai-video-screenwriter/projects/<slug>/
  ├── storyboard.md           # Approved storyboard script
  ├── visual-style.md         # Approved Unified Visual Style & Master Style Prompt
  ├── sheets/                 # Approved reference sheet images (01-character-sheet.png, ...)
  └── minimax-h3/             # Ready-to-run handoff for gpu-cloud-runner
      ├── prompts.md          # Prompts with <Picture 1..N> tags, duration, ratio, and audio cues
      └── jobs.json           # Job specs (model, ratio, duration, guideFirst: false for sheets, images[], prompt)
```

When compiling `minimax-h3/` for `gpu-cloud-runner` (`remote/minimax_h3_pipeline.py` & `/api/v1/video/generations`):
- Prefer **`minimax-h3-ref2va`** (or `minimax-h3-ref2va-turbo`) when driving generation from the saved sheets, referencing them in order as `<Picture 1>`, `<Picture 2>`, `<Picture 3>`, etc. (up to 9 images).
- Set `guideFirst: false` when passing multi-panel turnaround/reference sheets so MiniMax H3 does not lock frame 0 to a grid layout; use `guideFirst: true` or `minimax-h3-fl2va` only when `<Picture 1>` is an actual first-frame scene image.
- Keep `ratio` (e.g., `"9:16"`) and `duration` (`1–20` seconds per clip) explicit, providing both a full-sequence prompt (when ≤ 20s) and per-shot clip specs when shot-by-shot assembly is cleaner.
- Do not launch cloud GPU renders (`gpu-cloud-runner` / Modal) automatically unless the user explicitly asks to execute the GPU job.

For work with an identified project directory, also maintain `.director_design` via the upstream `references/design-memory-protocol.md` and `scripts/design_memory.py` when tracking multi-scene state. For a quick one-off storyboard before approval or saving, deliver in chat. See [the storyboard workspace](../../../ai-video-screenwriter/README.md) for layout conventions and [the example script](../../../ai-video-screenwriter/examples/the-other-window.md) when a format illustration helps.
