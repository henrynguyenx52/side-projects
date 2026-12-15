# Agent instruction — Cinematic Psychology YouTube Prototype

## Mission
Act as a senior Remotion engineer, documentary editor, researcher and sound designer. Implement and render a complete, polished faceless YouTube prototype, not merely a plan. Inspect the existing repository, dependencies, credentials and tools first. Preserve existing work. Target US English-speaking viewers. Use real licensed stock footage, original narration and programmed motion graphics; no MiniMax or other generated video in this prototype. Optimize for low cost and future reuse, not mass-produced repetitive content.

## Output specification
- Title: The Psychology of People Who Never Post Online.
- 60–90 seconds (adjust timeline to actual narration; target 130–155 words/minute).
- 1920×1080, 16:9, 30 fps; MP4 H.264, AAC audio, yuv420p.
- Calm American English narrator, cinematic documentary, no presenter.
- Deliver a runnable project, final MP4, preview contact sheet, thumbnail PNG (1280×720), SRT, script, scene JSON, asset/license manifest, research notes, README with exact commands and QA report.
- No paid API calls without approval. Never expose secrets or commit .env. If credentials or network access are missing, report the exact blocker and provide a local asset import workflow. Never invent downloads or claim a render succeeded when it did not.

## Editorial and research rules
Explore privacy, audience boundaries, differing social preferences and enjoyment of offline experiences as possible motivations, not diagnoses. Do not infer intelligence, maturity, loneliness or mental health from posting frequency. Verify factual claims against credible research; use Google Scholar, peer-reviewed publications or reputable institutions. Record title, author, year, URL/DOI and claim supported in research.json. Do not fabricate citations or statistics. If evidence is unavailable, use clearly framed possibilities and everyday observations. Do not portray identifiable stock subjects as having a psychological condition or imply endorsement.

## Narration (English; original draft)
Have you ever noticed someone who is always online, yet never posts anything?

No selfies. No stories. No updates about their life.

In a world where almost everything becomes content, choosing to remain private can seem unusual.

But silence on social media doesn't necessarily mean someone has nothing to say.

For some people, it's simply about privacy. They enjoy sharing meaningful moments with close friends, without broadcasting them to a wider audience.

For others, posting online just isn't particularly rewarding. They may prefer a real conversation over a collection of likes, or a quiet evening over another carefully edited photograph.

And sometimes, it's about boundaries. Not every experience needs an audience. Not every achievement needs an announcement.

Of course, people have many different reasons for staying quiet online. Some are shy. Some are busy. Some simply don't enjoy social media. Their silence doesn't tell us everything about who they are.

Perhaps the more interesting question isn't why some people never post. It's why the rest of us sometimes feel that we have to.

Would you still enjoy the moment if nobody else knew about it?

Revise only if needed for accuracy or duration. Generate the narration first, then align scenes and captions to actual audio. Use an available commercially licensed TTS voice; alternatively accept user-provided narration.wav. Never clone a real person's voice without authorization. If no TTS is available, render a clearly labeled silent preview and report that the final audio is blocked.

## Art direction
Premium, understated, introspective documentary. Deep black #0B0D10, charcoal #1C232B, slate #394B5A, ivory #E8E4DC, gold #C9A66B. Inter for captions, Playfair Display or Cormorant Garamond for editorial statements; use locally available licensed fonts with fallback. Natural lighting, muted colors, subtle vignette and grain, restrained contrast. Use warmer imagery for genuine human connection. Avoid generic corporate imagery, excessive effects, artificial letterboxing, constant zooms and oversized captions. Use full-frame footage and preserve subject framing.

## Storyboard (provisional; retime to narration)
| Time | Narrative beat | Visual / search queries | Editing |
|---|---|---|---|
| 0–5s | Hook | smartphone scrolling dark room; phone reflection eyes | Close-up, subtle push-in, quiet notification |
| 5–10s | No posts | Original fictional social profile UI | 0 posts; sequential text reveals |
| 10–17s | Everything becomes content | crowded city people smartphone; people taking photos | 2–3 rhythmic cuts |
| 17–24s | Silence | silhouette person rainy window | Hold shot, music softens |
| 24–34s | Privacy | friends talking coffee shop candid | Warm light, PRIVACY editorial text |
| 34–44s | Different rewards | putting phone face down table; friends conversation | Match cut, subtle ambience |
| 44–55s | Boundaries | person enjoying sunset landscape | Wide shot; Not every experience needs an audience |
| 55–70s | Different motivations | reading book; busy commuter; quiet coffee shop | Montage or split screen, no diagnostic labels |
| 70–90s | Final question | person walking away city dusk | Slow hold, question reveal, fade out |

Use 2–4 alternate search queries per beat. Change visual composition roughly every 3–6 seconds when appropriate; let emotional moments breathe. Use hard cuts primarily, occasional motivated dissolves and match cuts. Do not use the same clip repeatedly or choose visuals unrelated to narration. Avoid recognizable logos and misleading depictions of real people.

## Asset acquisition
Primary: https://www.pexels.com/api/ and https://pixabay.com/api/docs/ (video); https://unsplash.com/developers (stills); https://commons.wikimedia.org/ (per-file license). Audio: https://mixkit.co/ or YouTube Audio Library, subject to individual license terms. Research: https://scholar.google.com/ .

Use official APIs where available, respecting rate limits, API terms, caching and attribution requirements. Prefer landscape 1080p+, natural camera motion, adequate duration and coherent visual tone. Download authorized assets locally before rendering. Do not scrape or republish arbitrary YouTube videos. Verify each asset's commercial use and modification permissions, attribution, third-party rights and any restrictions on identifiable people. Do not assume all archive assets are public domain. Reject unknown or incompatible licenses. Keep source evidence and credit text. Use original SVG graphics or licensed stills if suitable footage is unavailable; clearly flag placeholder assets and do not publish a placeholder render.

For each asset record: id, provider, originalPageUrl, creator, licenseName, licenseUrl, attributionText, dateChecked, localPath, mediaType, durationSeconds, width, height, searchQuery, rightsNotes. Store in assets/manifest.json. Rank candidates by semantic relevance, visual quality, resolution, duration, color coherence and non-repetition. Inspect thumbnails or sampled frames rather than relying on keywords alone.

## Implementation
Use TypeScript + React + Remotion, with the repository's existing package manager. If empty, initialize a standard Remotion project using supported tooling. Pin compatible dependencies and document versions. Use FFmpeg/ffprobe if available to inspect and normalize assets. Keep all rendering deterministic and offline once assets are acquired.

Suggested layout:
```
src/Root.tsx
src/compositions/PsychologyDocumentary.tsx
src/components/{StockFootageScene,EditorialTitle,KineticTypography,SplitScreen,ImageParallax,ConceptDiagram,SubtitleTrack,FilmGrain,Vignette,ColorGrade,AudioMixer}.tsx
src/schema.ts
scripts/{acquire-assets,prepare-audio,build-timeline,validate,qa}.ts
projects/psychology-001.json
assets/manifest.json
public/assets/
research.json
.env.example
README.md
out/
```

Use useCurrentFrame, interpolate (clamped), spring, Sequence and appropriate supported Remotion media components. Use staticFile for local public assets. Calculate composition duration from actual narration and scene boundaries, using calculateMetadata or equivalent supported mechanism. Account for transition overlap; ensure no accidental gaps or clips shorter than their assigned time. Avoid Math.random, wall-clock timing and network calls inside rendering components. Validate input JSON with a schema. Use a deterministic seeded grain texture if needed.

Example scene configuration (illustrative, replace with real assets and audio timing):
```json
{
  "id": "privacy",
  "narration": "For some people, it's simply about privacy.",
  "startFrame": 720,
  "durationInFrames": 300,
  "visualType": "stock",
  "assetId": "friends-cafe-01",
  "trimStartSeconds": 0,
  "searchQueries": ["friends talking coffee shop candid", "quiet conversation cafe"],
  "overlay": {"text": "PRIVACY", "style": "editorial", "animation": "mask-reveal"},
  "animation": {"scaleFrom": 1, "scaleTo": 1.05},
  "transition": {"type": "cut", "durationInFrames": 0}
}
```

Project config must include title, fps, width, height, narration asset, scenes, caption cues, music and SFX cues, theme and asset references. Store times consistently; convert seconds to frames at a single boundary. Validate scene order, media trims, file existence and duration. Make topic-specific data separate from reusable components.

## Motion and typography
- Slow push-in 1.00→1.05–1.08 only where composition permits; avoid cropping faces.
- Editorial statements: subtle mask reveal, opacity and vertical movement; highlight only meaningful words.
- Fictional social UI: original neutral design, no real account or copied platform interface required.
- Split screen: meaningful contrast, consistent margins.
- Concept diagrams: simple SVG, no invented quantitative data.
- Captions: English, max two lines, approximately 42–54px at 1080p, strong contrast and safe margins (at least 5% horizontal, 8% bottom). Avoid overlap with editorial text. Generate SRT and optionally burn in captions. Use actual word timestamps or forced alignment; manually verify uncertain segments.

## Sound design
Narration is the primary audio. Use licensed atmospheric textures, soft piano, restrained urban ambience and occasional motivated sound effects. Mute irrelevant stock audio. Duck music under narration, use fades, avoid constant whooshes. Target approximately -14 to -16 LUFS integrated for the final mix and true peak at or below -1 dBTP, if measurement tools are available. Verify intelligibility and absence of clipping. Record measured results, not guessed values.

## Thumbnail and upload package
Create a 1280×720 PNG using licensed footage still or original graphics: dark silhouette on right, large ivory/gold text on left: THEY NEVER POST. Alternative concept: fictional profile with 0 POSTS and WHY SO QUIET? Keep text legible at mobile size. Deliver English title, short accurate description, relevant tags and required asset credits. Do not upload automatically. Assess whether YouTube synthetic-content disclosure is required for the actual final assets. Original narration and editing must add substantive value; licensing alone does not guarantee monetization.

## Execution order and acceptance criteria
1. Inspect repository and tools; report plan and actual blockers. Create .env.example with only necessary variable names (e.g. PEXELS_API_KEY, PIXABAY_API_KEY, optional TTS credentials).
2. Verify script and research notes. Generate or import narration, obtain real timestamps and build scene timeline.
3. Acquire and verify assets; save manifest and local files. If blocked, provide a manual import checklist and original graphics fallback.
4. Implement reusable components and composition; preview representative scenes. Render a low-resolution draft first.
5. Inspect sampled frames/contact sheet and audio. Fix text overflow, missing assets, black frames, awkward crops, inconsistent color, abrupt audio, repeated footage and timing errors.
6. Render full 1080p MP4; verify with ffprobe if available. Export thumbnail, SRT and metadata. Provide exact working commands for install, asset acquisition, preview and render (e.g. npx remotion studio and npx remotion render src/index.ts PsychologyDocumentary out/final.mp4, adjusted to actual entrypoint).
7. Write README and QA report: actual duration, resolution, fps, audio measurements if available, asset rights, research sources, costs incurred, files created, commands tested, unresolved blockers and decisions made.

Definition of done: a playable polished MP4 with synchronized narration and captions, intentional visuals, no unintended blank frames, verified asset rights, original editorial value, reproducible render instructions and a clean reusable engine. If any requirement cannot be met, label the output partial and state precisely what remains. Do not expand into automated uploads, a full 8–10 minute documentary or MiniMax integration until this prototype is reviewed.
