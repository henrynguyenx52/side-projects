# Aerobic subject extraction with SAM2 + MatAnyone 2

This local project replaces the previous RVM workflow with a target-specific pipeline:

1. SAM2.1 Small creates a first-frame mask for the selected person.
2. MatAnyone 2 propagates and refines the alpha matte across the video.
3. The CoreML port runs the matting model on Apple Neural Engine hardware.
4. FFmpeg packages the matte as an alpha video, a blue-background preview, and ProRes 4444.

## Current video

- Source: `inputs/video/qJ9YsJnEuW8-source.mp4`
- Refined seed mask: `inputs/mask/qJ9YsJnEuW8-full-first-refined.png`
- Final outputs: `results/qJ9YsJnEuW8-full/`
- Resolution: 720×1280 at 24 fps
- Duration: 14.9167 seconds / 358 frames

## Important implementation details

- `scripts/create_first_frame_mask.py` generates a binary SAM2 mask from a person bounding box.
- `vendor/MatAnyone2Kit` contains the Apple CoreML port and the local offline CLI target.
- The CoreML model works internally at 288×512; alpha is upscaled with Lanczos for packaging.
- Use the ProRes 4444 output when compositing onto a new background.

## Licensing

MatAnyone 2 weights use the NTU S-Lab License 1.0 and are limited to non-commercial use unless
separate permission is obtained from the model authors. The MatAnyone2Kit Swift code is GPL-3.0.
