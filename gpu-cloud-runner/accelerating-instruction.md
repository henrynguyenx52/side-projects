# Integrate CodecOPSD Extra Accelerated into gpu-cloud-runner

## Objective

Integrate the official CodecOPSD Extra Accelerated workflow into the existing MiniMax H3 ComfyUI pipeline to significantly reduce video generation time on NVIDIA L4 (24 GB VRAM), while maintaining high visual quality, facial identity, clothing details, and temporal consistency.

Official sources:
- https://github.com/Kiteretsu77/CodecOPSD
- https://github.com/Kiteretsu77/CodecOPSD/blob/main/comfyui/README_H3_Ref2VA.md
- https://huggingface.co/HikariDawn/CodecOPSD-H3-Ref2VA

Always inspect the latest official source code, documentation, model files, and example workflows before implementation. Do not rely on cached information or assumptions.

## 1. Existing environment

- Runtime: ComfyUI via gpu-cloud-runner.
- GPU: NVIDIA L4, 24 GB VRAM.
- OS: Linux.
- SageAttention: already enabled.
- Base model: `minimax_h3_ref2va_pruned_int8_convrot.safetensors`
- Text encoder: `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`
- Audio VAE: `minimax_h3_audio_vae_fp32.safetensors`

Existing presets:

### Ref2VA Turbo 8 steps

- Preset: `minimax_h3_ref2va_turbo_8step`
- LoRA: `minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors`
- Video VAE: `minimax_h3_video_vae_int8_convrot.safetensors`
- Steps: 8
- Sampler: `res_multistep`
- Scheduler: `simple`
- Typical output: 768×1344, 24 FPS, generated audio.

### Character Swap

- Preset: `minimax_h3_character_swap`
- Turbo LoRA: `minimax_h3_dmd_ref2va_8step_turbo_pruned.safetensors`
- Character Swap LoRA: `minimax_h3_character_swap_v1.1_ref2va_fro.safetensors`
- Video VAE: `minimax_h3_video_vae_fp16.safetensors`
- Steps: 8
- Sampler: `euler`
- Scheduler: `simple`
- CFG: 1.0

Both existing presets must remain functional and unchanged.

## 2. Add a new preset

Create a new preset:

`minimax_h3_codecopsd_extra`

Use the official CodecOPSD Extra Accelerated ComfyUI workflow as the implementation baseline.

Look for the official example workflow:

`CodecOPSD_anime_karate_extra_acceleration`

Verify its current filename, location, dependencies, node connections, and model requirements directly from the official repository.

Do not create an experimental workflow from scratch when an official workflow is available.

## 3. Install required dependencies

Inspect and install the dependencies required by the official Extra Accelerated workflow, including:

- ComfyUI-CodecOPSD custom nodes.
- CodecOPSD reference token pruning.
- Pika H3 Flex acceleration LoRA.
- TAEH3 reference encoder.
- Sol-Attn sparse attention.
- Sol-H3-VAE video decoder.
- GPU-accelerated video encoding, where supported.

Verify compatibility with:

- NVIDIA L4 / Ada Lovelace / SM89.
- Linux.
- Current CUDA version.
- Current PyTorch version.
- Current ComfyUI version.
- Existing SageAttention installation.

Check whether the current ComfyUI version supports all required nodes.

Do not unnecessarily upgrade PyTorch, CUDA, or other shared dependencies. If an upgrade is required, ensure existing presets remain compatible.

Pin verified dependency versions or Git commits for reproducibility.

## 4. Model management

Reuse the existing base model, text encoder, and audio VAE wherever compatible.

Investigate and download the additional model files required by the official Extra Accelerated workflow, expected to include:

- `codecopsd_minimax_h3_ref2va.safetensors`
- `pika_h3_flex_ref2va_comfy_bf16.safetensors`
- `taeh3.safetensors`
- `minimax_h3_sol_vae_fp16.safetensors`

Verify all filenames, download URLs, model sizes, and destination directories against official sources before downloading.

Requirements:

- Integrate with the existing model download and caching mechanism.
- Do not download duplicate models.
- Do not download the original BF16 or Full INT8 base model unless strictly required and explicitly justified.
- Support persistent storage and reuse across GPU sessions.
- Validate downloaded files.
- Keep the total VRAM requirement compatible with L4.

## 5. Workflow configuration

Use the following as the target configuration, subject to verification against the official workflow:

| Component | Configuration |
|---|---|
| Base model | Existing Ref2VA Pruned INT8 ConvRot |
| Text encoder | Existing NVFP4 AWQ |
| Acceleration LoRA | Pika H3 Flex |
| CodecOPSD | Enabled |
| Sampling steps | 6 |
| Attention | SageAttention and Sol-Attn |
| Reference encoder | TAEH3 |
| Video decoder | Sol-H3-VAE |
| FPS | 24 |
| Audio generation | Supported |
| Video encoding | GPU accelerated where supported |

Use the official sampler, scheduler, sigma schedule, CFG, LoRA strengths, and node ordering.

Do not reuse the existing LightX2V 8-step sampling settings blindly.

Do not stack LightX2V Turbo and Pika H3 Flex unless official documentation explicitly confirms compatibility.

## 6. Reference input requirements

The new preset must support image-only generation.

Primary use cases:

- Photorealistic fashion catwalk.
- Cinematic short films.
- Multi-character scenes.
- Product showcase videos.

Supported reference inputs should include:

- Face reference image.
- Body or outfit reference image.
- Background reference image.
- Optional video reference.
- Optional audio reference.

Video reference must NOT be mandatory.

The workflow must support generating videos using only one or multiple reference images and a text prompt.

Ensure existing prompt-to-reference mapping remains functional.

Do not automatically downscale reference images aggressively, as this may negatively affect facial identity and clothing details.

## 7. Configurable generation parameters

Expose the following parameters through the existing job configuration mechanism:

- Prompt.
- Reference images.
- Optional reference videos.
- Optional reference audio.
- Width.
- Height.
- Duration.
- FPS.
- Seed.
- Sampling steps.
- Audio generation.
- CodecOPSD enable/disable, if supported.
- Sol-Attn enable/disable, if supported.
- Reference resolution, if supported.
- CodecOPSD pruning parameters, if supported.

Support the following target resolutions where officially compatible:

- 576×768.
- 768×1024.
- 640×1152.
- 768×1344.

Validate resolution and frame-count constraints according to the actual MiniMax H3 implementation.

Do not silently change requested output dimensions.

## 8. Performance optimization for NVIDIA L4

Investigate the following:

- GPU/CPU model offloading.
- Asynchronous weight transfer.
- Pinned memory.
- Block prefetching.
- Model loading strategy.
- Attention kernel selection.
- Quantized weight compatibility.
- Unnecessary GPU/CPU synchronization.
- Reference token count.
- Actual CodecOPSD pruning ratio.
- Sol-Attn sparse versus dense fallback.
- VAE encoding and decoding performance.
- GPU video encoding availability.

Avoid forcing aggressive low-VRAM settings unless necessary.

Verify that SageAttention, Sol-Attn, and CodecOPSD are actually being executed, rather than silently falling back to slower implementations.

Do not combine experimental caching or attention patches during the initial benchmark.

## 9. Benchmarking

Benchmark the existing Ref2VA Turbo 8-step preset against the new CodecOPSD Extra Accelerated preset.

Use identical inputs:

- Same reference images.
- Same prompt.
- Same seed.
- Same resolution.
- Same duration.
- Same FPS.
- Same audio settings.

Initial test cases:

| Test | Resolution | Duration | References |
|---|---|---|---|
| A | 576×768 | 5 seconds | 2 images |
| B | 768×1024 | 7 seconds | 3 images |
| C | 768×1344 | 7 seconds | 3 images |
| D | 768×1344 | 12 seconds | 3 images |

Run the smallest test first. Do not automatically execute all expensive GPU benchmarks before validating the implementation and obtaining approval.

Record:

- Model loading time.
- Text encoding time.
- Reference encoding time.
- Original and retained reference token counts, where available.
- Sampling time.
- Average time per sampling step.
- VAE decoding time.
- Video encoding time.
- Total execution time.
- Peak GPU VRAM.
- Peak system RAM.
- GPU utilization.
- CPU/GPU offloading behavior.
- Any attention kernel fallbacks.

Separate cold-start performance from warm-run performance.

Compare visual quality, particularly:

- Facial identity preservation.
- Skin tone.
- Hair realism.
- Outfit accuracy.
- Background consistency.
- Motion quality.
- Temporal consistency.
- Fine details.
- Audio synchronization.

Do not claim speed improvements without measured results.

## 10. Character Swap compatibility

Do not modify the existing Character Swap preset during this integration.

Investigate whether individual acceleration components from CodecOPSD Extra Accelerated can later be reused in Character Swap, particularly:

- Sol-Attn.
- Sol-H3-VAE.
- Faster VAE encoding.
- GPU video encoding.
- Improved model offloading.

Pay special attention to `MiniMaxH3AddGuide` and guide-latent conditioning.

Do not assume CodecOPSD reference token pruning supports Character Swap guide latents.

Do not replace DMD Turbo or combine CodecOPSD with the Character Swap LoRA unless compatibility is verified.

Document findings separately.

## 11. Implementation requirements

- Follow the existing gpu-cloud-runner architecture.
- Reuse existing provisioning, model management, job submission, and configuration mechanisms.
- Avoid unrelated refactoring.
- Make installation idempotent.
- Preserve backward compatibility.
- Provide meaningful error messages.
- Do not silently fall back to unsupported or slower configurations.
- Avoid unnecessary manual installation steps.
- Ensure the new preset can be selected through the existing interface.
- Add validation and tests where applicable.

## 12. Expected deliverables

After implementation, provide:

1. Summary of changes.
2. List of modified and created files.
3. Official workflow used as the implementation baseline.
4. Additional dependencies and model downloads.
5. Verified compatibility with NVIDIA L4.
6. Exact commands to provision and run the new preset.
7. Example job configuration using three reference images without video references.
8. Benchmark results, if executed.
9. Known limitations and compatibility risks.
10. Recommended next steps for accelerating Character Swap.

The primary goal is to deliver a reliable, reproducible, and significantly faster MiniMax H3 Ref2VA pipeline without sacrificing visual quality or breaking the existing workflows.

Start by inspecting the existing repository and official CodecOPSD implementation, then implement the integration. Do not stop at a theoretical explanation.