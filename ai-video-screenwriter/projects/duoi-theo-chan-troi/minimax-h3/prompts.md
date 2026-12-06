# MiniMax H3 Handoff — Đuổi Theo Chân Trời (15s · 9:16)

Thư mục này chuẩn bị sẵn đầu vào cho **MiniMax H3 Ref2VA** trong `gpu-cloud-runner`:
- `<Picture 1>` → [01-character-sheet.png](../sheets/01-character-sheet.png) (Cô gái phong cách thần tiên tỷ tỷ)
- `<Picture 2>` → [02-fighter-jet-sheet.png](../sheets/02-fighter-jet-sheet.png) (Tiêm kích phản lực hai động cơ)
- `<Picture 3>` → [03-mountain-sheet.png](../sheets/03-mountain-sheet.png) (Đỉnh núi đá granite giữa biển mây & lát dưa hấu)

> **Lưu ý khi chạy trên `gpu-cloud-runner`:** Chọn preset **MiniMax H3 Ref2VA · Standard (20 steps)** (hoặc **Turbo 4 steps** để test nhanh), chọn đúng thứ tự 3 ảnh `01-character-sheet.png`, `02-fighter-jet-sheet.png`, `03-mountain-sheet.png`, đặt **Ratio = `9:16`** (`768×1344`), và **KHÔNG bật `guideFirst`** (vì `<Picture 1>` là ảnh sheet 4 góc, không phải frame 0 của cảnh).

---

## Phương án A · Chạy trọn 1 clip 15 giây (`duration = 15`, `ratio = 9:16`)

### Prompt đầy đủ cho MiniMax H3 Ref2VA (`full-15s`)

```text
IMAX 65mm / ARRI Alexa 65 large-format photorealistic daylight cinema, vertical 9:16, 24fps, crisp spherical prime lenses, high-noon sunlight from upper-left with cool sky-blue shadow bounce and zero color fog. Keep exact identity, facial features, jet-black hair with silver-jade hairpin, and moon-white & pale ice-celadon layered Xianxia silk robes with translucent pibo shawl from <Picture 1>; exact delta-canard twin-engine matte titanium-gray fighter jet from <Picture 2>; and sunlit granite alpine ridge above cumulus clouds with fresh red watermelon slice from <Picture 3>.

00:00–00:04: Fixed tripod 35mm medium shot on the sunlit mountain crest (<Picture 3>). The woman (<Picture 1>) sits on the flat granite rock in the lower-left foreground with 60% open cobalt sky and cumulus clouds above her, biting happily into a crisp red watermelon slice while alpine grass and her sheer silk shawl flutter in a light summer breeze. Suddenly a high-pitched turbine scream rises from behind; she pauses mid-chew, eyes glancing upward as a sharp triangular jet shadow sweeps across her face and the watermelon. Sound: quiet mountain wind and summer cicadas cut sharply by rising jet whine.

00:04–00:07: Cut to extreme low-angle 16mm ultra-wide locked on the rock behind her looking nearly straight up into the vertical sky. The fighter jet (<Picture 2>) rips down-frame inches above her head, belly panels, rivets, twin intakes, and shimmering twin exhaust filling the sky, trailing wingtip vapor. The violent shockwave flattens the alpine grass radially, whips her long hair and translucent silk robes straight upward, and sprays watermelon droplets past the lens. As the jet shrinks into twin white contrails overhead, she steadies one hand on the boulder and breaks into a thrilled, radiant grin. Sound: deafening sonic boom and wind slap fading into distant turbine rumble and an excited breath.

00:07–00:10.5: Cut to 40mm low stone-level shot as she sets the remaining watermelon wedge neatly on the flat granite boulder (<Picture 3>), bends her knees into a crouch with swirling grass and silk around her ankles, then triggers a crisp white air-compression ring at 08.0s and blasts vertically straight upward into the sky. The camera surges upward behind her and tilts steeply down, revealing the granite ridge and tiny red watermelon speck shrinking rapidly into the sea of clouds below as her silk robes and hair stream downward. Sound: crisp stone tap, brief hush, sharp air-snap boom, and rising high-altitude wind.

00:10.5–00:15: Match-cut to a dynamic 24mm rear-3/4 aerial chase camera tracking behind-right as the woman (<Picture 1>) rockets diagonally upward through towering sunlit cumulus clouds, slicing straight through the fighter jet's (<Picture 2>) twin white contrails with her hands and flowing silk shawl. The jet banks around a sunlit cloud spire ahead with orange-blue afterburners flaring; the camera holds speed slightly as she tucks her arms and surges closer to its starboard wingtip wake into the blinding noon sun at the top of the 9:16 frame. Sound: fierce rushing stratospheric wind blending with roaring twin jet afterburners.

No text, no subtitles, no watermarks, no split-screen collage frames.
```

---

## Phương án B · Tách 4 shot riêng để ghép dựng chính xác (`9:16`)

1. **Shot 1 (`00:00–00:04`, `duration: 4`, refs: `<Picture 1>` Character, `<Picture 2>` Mountain)**
   ```text
   Photorealistic IMAX 65mm daylight cinema, vertical 9:16, fixed 35mm medium shot on the sunlit granite mountain crest (<Picture 2>). The celestial woman (<Picture 1>) in moon-white and pale ice-celadon layered Xianxia silk robes with silver-jade hairpin sits on the cliff boulder in the lower-left foreground with vast cobalt sky and cumulus clouds filling the upper 60% of the frame. She takes a relaxed bite of a fresh red watermelon slice as mountain grass and her translucent silk shawl sway gently in the breeze. At 2.8s a high-pitched metallic jet whine rises from behind; she freezes mid-chew and glances upward as a sharp triangular shadow sweeps across her face and watermelon. Sound: mountain breeze and summer cicadas interrupted by rising jet whine. No text, no watermarks.
   ```

2. **Shot 2 (`00:04–00:07`, `duration: 3`, refs: `<Picture 1>` Character, `<Picture 2>` Jet, `<Picture 3>` Mountain)**
   ```text
   Photorealistic IMAX 65mm daylight cinema, vertical 9:16, extreme low-angle 16mm ultra-wide locked on the mountain rock (<Picture 3>) looking steeply upward into the cobalt sky, slight camera vibration from pressure shockwave. The woman (<Picture 1>) sits in the bottom fifth holding her watermelon slice as the twin-engine delta-canard fighter jet (<Picture 2>) roars directly overhead inches above her head, belly panels, intakes, and twin shimmering exhausts filling the vertical frame with wingtip vapor trails. The shockwave flattens the alpine grass and blows her long black hair and flowing silk robes upward as watermelon droplets scatter across the frame. As the jet shrinks into twin white contrails high above, she braces one hand on the stone and smiles with fierce excitement. Sound: explosive sonic flyby boom and roaring wind settling into distant jet rumble. No text, no watermarks.
   ```

3. **Shot 3 (`00:07–00:10.5`, `duration: 3.5`, refs: `<Picture 1>` Character, `<Picture 2>` Mountain)**
   ```text
   Photorealistic IMAX 65mm daylight cinema, vertical 9:16, starting at low stone-level 40mm close-medium shot on the cliff boulder (<Picture 2>). The woman (<Picture 1>) places the remaining red watermelon slice neatly onto the sunlit granite stone and crouches on the edge as grass blades swirl around her silk hem. After a brief stillness, a sharp ring of compressed white air bursts outward from the stone and she rockets vertically straight up into the sky. The camera surges upward behind her and tilts steeply down, showing the mountain peak and tiny red watermelon speck shrinking rapidly beneath the vast sea of white cumulus clouds as her black hair and translucent ice-celadon silk robes stream downward. Sound: crisp tap of rind on stone, brief silence, air-snap boom, and accelerating wind rush. No text, no watermarks.
   ```

4. **Shot 4 (`00:10.5–00:15`, `duration: 4.5`, refs: `<Picture 1>` Character, `<Picture 2>` Jet)**
   ```text
   Photorealistic IMAX 65mm daylight cinema, vertical 9:16, dynamic 24mm rear-3/4 aerial pursuit tracking shot high among towering sunlit cumulus clouds. The woman (<Picture 1>) flies diagonally upward through the sky with her flowing moon-white and ice-celadon silk robes and gossamer shawl whipping behind her, slicing directly through the twin white contrails of the delta-canard fighter jet (<Picture 2>) banking ahead with glowing orange-blue afterburners. Subtle aerodynamic camera shake stabilizes as she locks into the slipstream, tucks her arms, and accelerates visibly closer to the jet's starboard wingtip against the blazing noon sun near the top edge of the frame. Sound: fierce high-altitude wind roar blending with surging twin afterburner thunder. No text, no watermarks.
   ```
