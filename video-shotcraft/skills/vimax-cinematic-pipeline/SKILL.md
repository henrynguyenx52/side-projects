---
name: vimax-cinematic-pipeline
description: Direct and assemble cinematic AI-generated videos by combining video-shotcraft's shot, camera, transition, rhythm, sound and Remotion methods with ViMax's continuity, reference-frame and Muse/video-model rendering pipeline. Use when a request involves ViMax plus video-shotcraft, Muse-rendered narrative shots, cinematic AI scenes, or fixing long uncut AI clips. Do not use for ordinary code-drawn product promos that video-shotcraft can complete by itself.
---

# ViMax Cinematic Pipeline

Use video-shotcraft as the **director and editor** and ViMax as the **AI shot renderer**. Muse or another video model renders individual source shots; it does not decide the edit.

## Preserve the division of responsibilities

- **video-shotcraft:** dramatic beats, shot order and duration, motivated camera grammar, transition design, edit rhythm, sound design, Remotion assembly and final QA.
- **ViMax:** character and environment continuity, reference-image selection, first/last frames, provider adapters and per-shot video generation.
- **Muse/video model:** render one continuous shot from approved references and a bounded motion prompt.

Do not ask a video model to invent several cuts inside one long generation. Do not let ViMax's provider-default clip duration determine the final pace. Transitions such as hard cut, match cut, whip pan, dissolve and fade belong to the edit timeline unless a transition specifically requires generated visual material.

## Locate both repositories

Find the video-shotcraft root from this skill's repository. Locate ViMax from a user-supplied path, a sibling `vimax/` directory, or the current workspace. If ViMax is unavailable, the skill may still produce a cinematic shot plan and renderer-ready prompt package, but must not claim that AI shots were rendered.

Before changing either repository, inspect its current instructions and working-tree status. Preserve unrelated user changes.

## Choose the operating path

1. **Planning only:** create the beat plan, shot manifest and renderer prompts. Do not render or assemble unless requested.
2. **Render AI shots:** plan first, then use ViMax to create references and render each planned shot. Stop after verified source clips if the user did not request a finished edit.
3. **End to end:** plan, render, trim, assemble, sound-design and QA the finished video.
4. **Repair an existing ViMax result:** inspect the current shot artifacts and final video; preserve usable assets, re-plan only weak sections, then regenerate or re-edit the minimum necessary shots.

## Workflow

### 1. Convert the story into edit beats

Give every beat one narrative job: establish, orient, reveal, intensify, react, reverse or resolve. Set the intended total duration before choosing shot count.

For short cinematic pieces, prefer several purposeful shots over one provider-length clip. Duration is driven by readability, action and emotion—not by a universal fixed number.

### 2. Write the bridge manifest

Create a machine-readable shot manifest following [references/bridge-manifest.md](references/bridge-manifest.md). It is the contract between direction, generation and editing.

For every shot define:

- narrative purpose and edit beat;
- planned duration and handles;
- shot size, lens character and composition;
- exactly one primary subject action;
- one motivated camera behavior;
- start and end frame intent;
- transition in/out and its edit implementation;
- continuity requirements, audio cue and negative constraints.

Use video-shotcraft recipes selectively. Read the chosen camera or transition card and its referenced demo implementation before adapting it. A card contributes motion grammar; it does not force product-UI visuals onto a narrative film.

### 3. Prepare ViMax rendering inputs

Reuse ViMax character, environment and frame assets where valid. Generate or select first/last frames only when they materially improve continuity or define a composition change.

Build each video-model prompt with [references/video-model-prompts.md](references/video-model-prompts.md). Keep appearance and composition mainly in reference frames; keep the motion prompt temporal, physical and bounded.

### 4. Render shots independently

Render one source clip per manifest shot. Include head/tail handles so the editor can choose clean cut points. A rendered clip may be longer than its planned timeline duration, but the manifest duration remains authoritative.

Reject or regenerate a shot when it contains unintended cuts, unmotivated zooms, identity drift, scene morphing, implausible motion, or no clean edit window. Do not compensate for a structurally bad shot with decorative transitions.

### 5. Assemble with video-shotcraft

Trim source clips to the planned action and holds, then assemble them in Remotion. Implement `hard_cut`, `match_cut`, `whip_pan`, `dissolve`, `fade` or a selected video-shotcraft transition as an explicit timeline operation.

Use transitions to preserve or deliberately break visual continuity. Default to a hard cut when no transition has a narrative job. Align strong cuts and impacts to verified audio transients when music is present.

Treat generated footage as media inside the shot system rather than rebuilding it as code-drawn UI. Use `ClipCard` only when a card-like or spatial-compositing treatment is intentional; otherwise place footage directly in a deterministic Remotion sequence.

### 6. Verify the result

Check:

- the opening establishes subject and space quickly enough;
- every shot changes information, emotion, scale or point of view;
- camera movement has a stated motivation and settles before the cut;
- no shot remains only because the model returned a long clip;
- transitions are readable and do not hide continuity failures;
- identities, wardrobe, screen direction, lighting and geography remain coherent;
- dialogue, SFX, music and cuts are synchronized;
- the final duration matches the approved plan within a small frame-level tolerance.

Read [references/integration-map.md](references/integration-map.md) before implementing code changes or diagnosing which layer owns a failure.

## Non-negotiable cinematic rules

- One shot, one narrative purpose, one primary camera behavior.
- Prefer motivated dolly, tracking, pan, tilt, orbit or locked framing over generic “cinematic zoom”.
- State why the camera moves. If attention, power, information or emotion does not change, a locked frame may be stronger.
- A push-in should end on a realization or emphasis; a pull-out should reveal context, isolation or consequence.
- Preserve a short stable region near intended cut points.
- Do not add a transition merely to make the edit feel busy.
- Never describe a render, edit, upload or delivery as complete without verifying the corresponding artifact.

