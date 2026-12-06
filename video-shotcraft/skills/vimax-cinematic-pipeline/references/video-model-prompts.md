# Video-model prompt construction

Write one prompt per shot. The prompt should constrain temporal behavior, not rewrite the entire screenplay.

## Prompt order

1. Shot and lens character.
2. Narrative purpose.
3. Duration and action timing.
4. Subject performance.
5. One camera behavior and its motivation.
6. Physical/environmental motion.
7. End composition and settle.
8. Negative constraints.

## Template

```text
[SHOT] Medium close-up, natural 50mm lens perspective, shallow but stable depth of field.

[PURPOSE] Emphasize the moment the subject realizes the threat is behind them.

[TIMING]
0.0–0.5s: hold the opening composition; only natural breathing and environmental movement.
0.5–2.2s: the subject's eyes shift, then the head turns slightly toward frame right.
2.2–2.8s: expression changes from guarded to alarmed; settle for the cut.

[CAMERA]
One slow, controlled dolly-in with natural foreground-background parallax, motivated by the realization. Begin moving at 0.5s and stop by 2.3s. No other camera move.

[PHYSICS]
Hair and clothing respond subtly to the existing wind. Lighting direction and background geometry remain unchanged.

[END FRAME]
Finish in a stable close-up with both eyes sharp and looking frame right. Hold the final composition.

[CONSTRAINTS]
One continuous shot. No internal cuts, no optical zoom, no orbit, no reframing after the settle, no speed ramp, no scene change, no morphing, no new objects, no identity or wardrobe change.
```

## Camera motivation patterns

- **Dolly in / push in:** realization, intimacy, threat or emphasis.
- **Dolly out / pull back:** reveal context, consequence, isolation or loss of control.
- **Track:** preserve spatial relationship while subject moves.
- **Pan or tilt:** reveal information that already exists outside the frame.
- **Orbit:** show dimensionality or a changing power relationship; use sparingly.
- **Handheld drift:** subjective instability or urgency, not generic energy.
- **Locked camera:** observation, tension, comedy timing, geometry or contrast with moving subjects.

Use “zoom” only when an optical focal-length change is intentionally part of the visual language. Do not use it as a synonym for moving closer.

## Prompt failure patterns

- “Dynamic cinematic camera movement”: unspecified and likely to produce arbitrary motion.
- Several actions joined by “then”: too much performance for one shot.
- Multiple camera verbs: competing motion paths.
- Asking the model to “cut to” another composition: gives up edit control.
- Describing unobservable emotion without visible behavior: weak performance guidance.
- Combining detailed appearance instructions with motion instructions when reference frames already establish appearance: increases drift risk.

