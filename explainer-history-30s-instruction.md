# MASTER INSTRUCTION — 30-second visual-first historical documentary

## Mission
Act as a senior Three.js developer, cinematic director, historical researcher and video editor. Produce an actual 30-second MP4, not a proposal. Topic: How Germany's Economic Crisis Helped Hitler Rise to Power. Explain historical context and democratic collapse without glorification or suggesting that economic hardship alone caused Nazism.

## Repository and scope
Use https://github.com/doorlessai/explainer-video as the primary engine. Inspect the local checkout first; if absent, clone it into an isolated workspace. Read its README, SKILL.md, style index, director guidance, runtime documentation and relevant demo source. Record the commit and actual render commands. Verify style identifiers before use: fern-3d-crime-room, finance-diorama-3d, epichistory-3d-campaign, token-senate-diagram, lemmino-noir-dossier. If absent, choose equivalent existing demos. Reuse working native runtime and camera helpers; do not build a new engine. Do not integrate OpenMontage, MoneyPrinter or Remotion unless a concrete blocker requires it. No MiniMax, paid APIs, or paid assets without approval. Preserve upstream code and licenses; create an isolated project.

## Output contract
1920x1080, 16:9, 30 fps, exactly 900 frames / 30 seconds, H.264 MP4 with AAC audio. English US narration, restrained documentary tone. Original visual identity: cinematic miniature historical dioramas, not photorealistic fake archive. All reconstructed scenes must be identified as illustrative reconstructions (small opening label and credits). No Nazi iconography as decoration, heroic framing, graphic violence or invented quotations. Verify historical claims with USHMM and reputable historical sources before locking narration; save actual source URLs and claim notes.

## Narration (draft, verify before recording)
"After World War One, Germany faced political and economic turmoil. In 1923, hyperinflation devastated savings. Years later, the Great Depression brought mass unemployment. Amid growing political extremism and antisemitism, the Nazi Party gained support. In January 1933, President Hindenburg appointed Hitler chancellor. The Nazis dismantled democratic freedoms and established a dictatorship. Economic crisis was only part of the story."

Generate actual narration first; aim for 27–29 seconds with a natural delivery, adjust wording if needed rather than rushing. Align scene beats to measured phrase timestamps; preserve 30-second total. No synthetic imitation of historical figures.

## Shot plan (nominal timing; adjust cuts to actual narration)
| Time / frames | Scene and physical action | Camera / design |
|---|---|---|
| 0–6s / 0–179 | Build a miniature German street: period-inspired facades, cobblestones, tram tracks, anonymous pedestrians, subdued storefronts. Establish postwar uncertainty without invented specific damage. | Start at street level, slow lateral dolly revealing depth; foreground lamppost creates parallax. Small date label: After 1918. |
| 6–12s / 180–359 | Build a bakery counter, loaf of bread, stacks of stylized paper money. Stacks multiply while the loaf stays constant, a qualitative metaphor for declining purchasing power, not a numerical price claim. | Match cut from street shop to close-up counter; low-angle push-in, rack-focus approximation. Label: 1923. |
| 12–18s / 360–539 | Industrial yard with factory buildings, chimney, gate, anonymous workers. Factory machinery slows and the yard becomes still; workers wait outside. | Wide overhead reveal then gentle descent toward the gate. Label: Great Depression, 1929 onward. |
| 18–24s / 540–719 | Build an illustrative parliamentary chamber with curved seating, desks and aisle. Show political fragmentation using neutral seat colors, not invented election results. Transition to an authentic licensed portrait or a simple government-building exterior as narration reaches appointment. | Orbit from chamber overview toward central aisle; restrained cut to appointment context. Label: January 1933. |
| 24–30s / 720–899 | Return to a civic building or parliamentary chamber. Doors close, public space darkens, and camera pulls away. This is a visual metaphor for lost democratic freedoms, not a reconstruction of a specific event. | Slow pullback, subdued light, hold final frame briefly. Optional short end label: Democracy dismantled. |

## Art direction and implementation
- Build actual spatial geometry, not text panels: buildings, windows, doors, furniture, bread, paper stacks, factory structures, parliamentary seats, stylized human figures.
- Use Three.js primitives, instancing, extruded shapes, procedural textures and locally licensed models if genuinely useful. No dependence on remote assets at render time.
- Palette: charcoal #20262B, muted stone #A49B89, warm paper #D8C9AB, desaturated blue #596A73. Neutral, restrained lighting; no heroic treatment of perpetrators.
- Use perspective camera, foreground/midground/background, contact shadows, ambient fill and directional key light. Add subtle atmospheric depth where performant. Avoid excessive bloom, grain, blur or toy-like glossy materials.
- Each scene needs a distinct physical action tied to narration and at least two depth layers. Camera motion should be motivated, eased and continuous within each shot. Use clean cuts or match cuts rather than generic transitions.
- Drive every animation from the engine's deterministic frame/time input. Seed randomness. No wall-clock dependence. Preload assets, handle asynchronous loading, dispose resources when needed. Verify WebGL rendering on the actual local environment.
- No dashboard, card grid, text wall, floating labels as primary visual, stock slideshow or static photo zoom as substitute for 3D. Optional subtitles delivered separately; date labels only where useful. Keep text within safe margins.
- Authentic archival material is optional, not a substitute for building scenes. Verify rights per item; save creator, source URL, license and attribution. Never fabricate archival documents or present reconstruction as evidence.

## Audio
Use existing local/free TTS if available and licensed for intended use. Record provider and settings. Add subtle licensed ambience (street, paper, factory room tone) and restrained original or licensed music if available. Keep narration intelligible, no clipping, target approximately -16 LUFS integrated and <= -1 dBTP if feasible. Do not use copyrighted music without permission. Generate SRT from actual timing.

## Execution and quality gates
1. Audit repository, dependencies and renderer. Run one relevant upstream demo to confirm the environment works.
2. Research and verify narration; record audio and timestamps. Create storyboard and scene plan.
3. Build the bakery scene first as a 6-second proof of concept. Render actual frames and inspect at full resolution. Fix geometry, lighting, camera, framing and motion before building remaining scenes. Continue automatically if successful.
4. Build all five scenes and render a complete low-resolution preview. Inspect beginning/middle/end of each shot and every transition; review motion in playback where available. Fix black frames, missing geometry, clipping, flicker, bad composition, timing and audio problems.
5. Render final 1080p MP4. Use ffprobe to verify duration, dimensions, frame rate and audio stream. Inspect a contact sheet and final output. Do not claim playback inspection if only stills were inspected.

## Acceptance criteria
- Exactly 30 seconds (900 frames at 30 fps), playable MP4, no unintended black frames or missing assets.
- Five distinct spatial scenes; physical motion in every scene; at least 80% of runtime dominated by meaningful 3D visuals rather than text or static photos.
- Muted playback should communicate economic distress, industrial slowdown, political instability and institutional collapse at a broad conceptual level.
- Narration is historically accurate, synchronized and clearly audible. Dates and historical context are verified. No fabricated quantitative data.
- Coherent palette, camera direction and material style; no presentation-slide aesthetic.
- Deliver actual output, not merely code. If blocked, report the precise error, attempted fixes and best playable partial result; do not fabricate success.

## Deliverables
Create a project directory with source code, local assets, scene plan, narration script, research/claim ledger, asset manifest, README with reproducible render command, and output files: proof-of-concept.mp4, preview.mp4, final.mp4, narration.wav, subtitles.srt, contact-sheet.png, qa-report.md. QA report must include repository commit, reused demos, actual render duration, verified output properties, costs, licenses, visual limitations and any unresolved blockers. Do not publish or upload to YouTube.

Begin implementation now. Make reasonable reversible technical decisions independently. Ask only for genuinely necessary credentials, permissions or paid services.
