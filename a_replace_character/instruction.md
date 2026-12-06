MiniMax H3 — Character Swap with Prop Preservation
Goal
Implement a single-character replacement workflow in ComfyUI on Modal. Replace the original person's face, hair, body and clothing with the reference character while preserving the source video's held objects, hand-object interaction, motion, background, lighting, camera and framing.
Inputs
- source.mp4: original video, initially one shot of approximately 5 seconds.
- reference.png: new character, preferably full-body, with no unrelated handheld objects.
- prop_description: optional description of the object to preserve (e.g. a black microphone).
Initial configuration
- Modal: NVIDIA L4 (24 GB VRAM), 4 CPU cores, 64 GiB system RAM, 100 GiB persistent model volume (increase if necessary).
- MiniMax H3 Ref2VA: minimax_h3_ref2va_pruned_int8_convrot.
- Text encoder: qwen3vl_32b_minimax_h3_nvfp4_awq.
- Use the matching H3 video/audio VAEs and DMD Ref2VA 8-step Turbo LoRA.
- BFS Character Swap LoRA v1.1, initial strength 1.0; use CPU offload as needed.
- Initial output: 544 × 960 for portrait (or 960 × 544 for landscape), 24 FPS, 124 frames (~5.17 s). Match the guide aspect ratio; valid frame counts follow 17n + 5.
- Disable optional upscaling and second-pass rendering for the first test.
Workflow
1. Reuse the existing ComfyUI installation and downloaded models. Import minimax_h3_character_swap_workflow_native_nodes_v1.1.json from the source documentation below.
2. Feed the original video into MiniMaxH3AddGuide with frame_idx = 0; connect the reference image through the native image-reference input as <Picture 1>.
3. Use the upstream v1.1 body_swap prompt template. Fill its character-description placeholder with the actual visible attributes from the reference image. Prefer a manually supplied description if it avoids loading an extra VLM.
4. For the first run, retain the upstream template unchanged. For the second run, append the experimental prop-preservation instruction below to the final prompt (ensure it is not truncated or overwritten by Generate Text). Keep the same seed and other settings for comparison.
5. Render and save the result. If original audio is required, remux the source audio onto the output, aligned to the clip duration.
6. Do not add SAM or masking initially. If the prop changes, try a shorter shot, a more specific prop description, or an independently verified mask/compositing workflow that excludes the prop from editing. Do not assume native Ref2VA supports arbitrary protection masks.
Prop-preservation prompt (experimental addition)
Replace only the selected person. Preserve every original object held by that person, especially [prop_description], throughout the entire shot. Keep each object's original shape, size, color, material, texture, orientation, trajectory and timing. Maintain the original grip, finger contact, occlusion and interaction between the hands and the objects. Do not replace, remove, duplicate or redesign any held object. Preserve the original environment, lighting, camera movement and framing.
Acceptance criteria
- New character is recognizable and consistent across frames.
- Original held objects remain visually consistent, with natural grip and movement.
- Other people, background, camera and shot timing are preserved as closely as possible.
- No severe hand deformation, object flicker or identity drift.
- Record render time, peak VRAM/RAM, and Modal cost; reuse the model volume and stop GPU compute when finished.
References and constraints
- Workflow, model links and original prompt: https://huggingface.co/Alissonerdx/Minimax-H3-ComfyUI/blob/main/docs/character-swap.md
- H3 hardware/setup guide: https://github.com/MiniMax-AI/awesome-minimax-h3-integration/blob/main/docs/run-h3-locally.md
- Check the Character Swap LoRA license before cloud deployment: it restricts hosted APIs, SaaS and remote model-service use. Confirm that the intended private Modal execution is permitted; do not expose a hosted service under this license.
- L4 compatibility for this exact prop-preserving workflow is not benchmarked here. Prop preservation is a generation goal, not a guaranteed or pixel-exact feature. If memory is insufficient, shorten the clip or reduce resolution before switching GPUs.