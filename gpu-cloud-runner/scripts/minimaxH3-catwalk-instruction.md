MiniMax H3 — Antigravity Implementation Instructions
1. Objective
Set up a minimal, reproducible MiniMax H3 video-generation environment using ComfyUI on a rented NVIDIA GPU. The immediate goal is to generate convincing live-action videos with synchronized audio, using one inference per scene whenever possible. Upscaling is explicitly out of scope for this phase.

Act as a senior ML infrastructure engineer. Inspect the existing repository and environment before making changes. Reuse existing installations and cached model weights; do not download duplicate checkpoints. Prefer the official native ComfyUI integration over custom nodes whenever supported.
2. Requirements
- Target GPU: NVIDIA 24 GB VRAM (e.g. L4, RTX 3090/4090); target system RAM: 64 GB; target disk: at least 100 GB, preferably 150 GB if available. These are target resources, not verified minimum requirements.
- Support text/image/video/audio references as available in the selected H3 Ref2VA implementation.
- Generate realistic human characters with stable facial identity, natural skin texture, hair, body mechanics and clothing movement.
- Support multi-shot prompts: a single generated clip may contain multiple camera angles and hard cuts. Do not generate four redundant full-length videos merely to obtain four camera angles.
- Support future dialogue scenes with multiple characters, separate voice references and explicit speaker assignment. Exact audio locking is a later optional integration, not a prerequisite for the first successful render.
- Aim for native output near 768p, portrait and landscape. Initial portrait target: 768 × 1344; initial landscape target: 1344 × 768. Confirm valid dimensions and actual FPS against the installed model/template.
- Prefer a compatible Turbo 4-step configuration for cost efficiency. Test higher steps or base inference only when needed and supported by the chosen sampler/LoRA.
- Preserve generated audio in exported MP4 files.
- Avoid paid external generation APIs, upscalers, face restoration, frame interpolation, Remotion and unnecessary custom nodes in this phase.
3. Suggested approach
Use a staged setup rather than installing every possible dependency at once:
1. Detect platform, GPU, CUDA driver, disk, RAM and existing ComfyUI installation.
2. Verify current official H3 ComfyUI documentation, repository releases, model files and compatible workflow templates.
3. Install/update only the necessary runtime and one Ref2VA model stack.
4. Run the official workflow unchanged with its supported settings and a short low-resolution sample.
5. Enable/test the official compatible Turbo workflow (4 steps).
6. Increase output to native ~768p, then add Realism People LoRA as a separately tested enhancement.
7. Validate multi-shot and audio-reference capabilities independently, then together if supported.
8. Export the working workflow JSON, exact versions, setup commands and test results.
Never assume a model filename, download URL, node name, sampler, sigma schedule, or precision format is valid without checking the current upstream source. Do not replace a working dependency with an untested newer version unnecessarily. If a requested feature is not supported by the available implementation, document the limitation and propose the smallest compatible alternative.
4. Upstream sources to verify
- Official model repository: https://github.com/MiniMax-AI/MiniMax-H3
- ComfyUI integration guide: https://docs.comfy.org/tutorials/video/minimax/minimax-h3
- ComfyUI model repository: https://huggingface.co/Comfy-Org/MiniMax-H3
- Realism People LoRA: https://huggingface.co/fal/MiniMax-H3-Realism-People-LoRA
- Alternative Turbo LoRA (optional): https://huggingface.co/larryvrh/MiniMax-H3-Turbo-Lora
- Optional future audio locking: https://github.com/badgids/ComfyUI-H3-ExactAudioLock
These are candidate upstream locations from prior planning, not a freshly verified compatibility matrix. Resolve current availability and read model cards, licenses and workflow instructions before downloading or executing anything. Check commercial-use terms before deploying a monetized workflow.
5. Required components
Component	Suggested selection	ComfyUI location
Runtime	ComfyUI with native H3 support, compatible Python/PyTorch/CUDA	installation root
Media utilities	FFmpeg/ffprobe	system PATH
Diffusion model	H3 Ref2VA pruned INT8; lower-memory supported variant if needed	models/diffusion_models/
Text/multimodal encoder	H3-compatible Qwen3-VL encoder, preferably supported quantized variant	models/text_encoders/
Video VAE	H3-compatible video VAE	models/vae/
Audio VAE	H3-compatible audio VAE	models/vae/
Turbo LoRA	Official Ref2VA-compatible 4-step LoRA	models/loras/
Realism LoRA	fal Realism People LoRA, optional after baseline	models/loras/


Candidate filenames from prior planning (verify exact names and availability against the official template before use):
minimax_h3_ref2va_pruned_int8_convrot.safetensors
qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors
minimax_h3_video_vae_int8_convrot.safetensors
minimax_h3_audio_vae_fp32.safetensors
minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors
h3-realism-people-t2v-i2v-r2v.safetensors
The first four are the intended core model components; the final two are enhancements. Do not download FL2VA, alternate encoders or alternate VAEs unless a verified technical need arises. Quantization support varies by GPU and backend; verify that the L4/3090/4090 target supports the selected implementation. Model size on disk is not peak VRAM consumption.
6. Environment and automation
Use the existing project structure if present. Otherwise, propose the following:
project/
  scripts/
    setup.sh
    download-models.sh
    smoke-test.sh
  workflows/
    h3-baseline.json
    h3-turbo.json
    h3-realism.json
  config/
    models.manifest.json
  docs/
    setup.md
    test-results.md
- Keep scripts idempotent and fail fast; log actionable errors.
- Pin the tested ComfyUI revision, Python/PyTorch versions, model revisions and custom node versions, if any.
- Use resumable model downloads, shared/persistent model storage and file size/hash validation where available. Avoid downloading to a temporary cache and then duplicating the entire model directory.
- Check available disk before downloading. Previous planning estimated ~40–45 GB for weights, but calculate the actual total from selected upstream files and include runtime, cache and outputs.
- Use supported CPU offloading and tiled VAE decoding if necessary. Do not blindly add CUDA launch flags or incompatible attention packages.
- Do not expose unauthenticated ComfyUI to the public internet. Use SSH tunneling, authenticated proxy or provider-supported private access.
- Keep tokens, credentials and API keys out of the repository. Do not create paid resources or change billing without user approval.
- If running on rented GPU, minimize idle GPU time; preserve models on persistent storage and document how to stop the instance without losing required files.
- If Antigravity is running locally on a Mac, distinguish local orchestration from remote NVIDIA inference. Do not install a CUDA stack on macOS. Do not assume SSH is available for every cloud provider (e.g. serverless GPU platforms).
7. Initial generation settings
Setting	Smoke test	Initial production candidate
Mode	Ref2VA official template	Ref2VA
Resolution	480 × 864 (portrait), if supported	768 × 1344 (portrait), if supported
Duration	3–5 seconds	5–12 seconds, subject to model limits
FPS	Official template default	Same supported FPS
Steps	Template default, then compatible Turbo 4	Compatible Turbo 4
Turbo strength/scheduler	Official template values	Official template values
Realism LoRA	Off	Start at 0.8 only if compatible; compare against baseline
Batch	1	1
Seed	Fixed for comparisons	Configurable
Output	MP4 with audio	MP4 with audio
Upscale / interpolation	Off	Off


The portrait target is close to, but not exactly, 9:16. Do not silently stretch output; exact 9:16 export can be handled later. Do not arbitrarily increase a fixed-schedule 4-step LoRA to 8 steps. For dialogue or complex prompts, compare a supported higher-step or base workflow if Turbo quality is inadequate.
8. Realism and multi-shot test
Use an original or authorized character reference. Keep the same face, outfit, lighting, background and action across camera changes. Test one continuous catwalk sequence before moving to multi-character scenes.

Example prompt (adapt syntax to the verified official prompt guide):
Authentic live-action fashion runway television broadcast.
Use the supplied character reference to preserve facial identity,
hairstyle, skin tone, body proportions and outfit across the clip.

[Shot 1] 00:00–00:03
Frontal full-body tracking shot. The model walks confidently.

[Shot 2] 00:03–00:06
Clean hard cut to a 45-degree front-side tracking shot.

[Shot 3] 00:06–00:09
Clean hard cut to a side-profile shot with natural foot placement.

[Shot 4] 00:09–00:12
Clean hard cut to a medium close-up while the model continues walking.

Maintain match-on-action continuity and stable identity.
Natural skin texture, subtle blinking, realistic hair and fabric motion,
physically plausible body mechanics, authentic lighting and motion blur.
No morphing or crossfades between cameras.
If the selected realism LoRA requires a trigger word, use the verified trigger. Shot timestamps are conditioning instructions, not guaranteed frame-accurate edits. Do not claim exact synchronization unless measured.
9. Future audio and dialogue approach
Once video generation works, test an audio reference with an image reference. Distinguish reference-based audio generation from exact audio conditioning/locking: a reference may influence the sound without preserving the source waveform.

For multi-character films, maintain a reusable character and voice bank with image references, authorized voice samples, fixed TTS profiles and explicit dialogue timing. Prefer a future TTS-first workflow with exact audio preservation if supported. Test speaker attribution and lip sync separately; preserving audio does not guarantee that the correct character moves their lips. Do not install TTS or audio-lock nodes until the baseline is stable.
10. Acceptance criteria and test report
- ComfyUI starts successfully and recognizes the chosen NVIDIA device.
- All required models load; no missing nodes or unresolved files.
- A short baseline clip renders successfully and opens as a valid MP4.
- Turbo 4-step workflow renders using the compatible schedule.
- Native-resolution sample runs or the resource limitation is explicitly documented.
- Video includes an audio stream when audio is requested.
- A single multi-shot test clip is generated, with actual shot count, cut timing and identity consistency assessed against the prompt.
- Report peak VRAM/RAM, runtime (including loading vs generation where possible), disk usage, dimensions, FPS, duration, seed, checkpoint and LoRA settings. Do not invent measurements.
- Compare realism LoRA on/off using the same seed and input where supported; retain it only if the result improves without unacceptable identity drift or artifacts.
- Deliver working workflow JSON and reproducible setup/download scripts, plus brief run instructions and known limitations.
11. Explicitly out of scope
No SeedVR2, FlashVSR, Real-ESRGAN, H3 Regenerate 2K, RIFE, face restoration, Remotion, video upscaling, or additional model stacks at this stage. Export the original H3 video and retain metadata so a separate upscale workflow can be added later. Do not build a large orchestration application before a working minimal pipeline is demonstrated.
12. Implementation behavior
Start with a read-only inspection of the current environment. Summarize existing components, missing components, compatibility checks, expected downloads and the proposed implementation path. Then execute the approved/local changes that are within the available environment. Ask only for genuinely missing access details or approval for costly/destructive actions. Prefer partial verified results over speculative claims. Finish with a concise checklist of what works, what failed, what remains untested and the exact commands to reproduce the successful setup.