#!/usr/bin/env python3
"""
Colab Cloud GPU Ultra-Realistic Photography Generator + 4K Neural Finish.
Supports:
  1) FLUX.1 (black-forest-labs/FLUX.1-schnell or shuttleai/shuttle-3.1-aesthetic in 4-bit NF4 / bf16 so it fits on both T4 15GB & L4 24GB)
  2) RealVisXL V5.0 (SG161222/RealVisXL_V5.0 - 100% ungated raw DSLR photorealism + Anchor Reference Img2Img support)
  3) Optional automatic 4K Real-ESRGAN x4plus + GFPGAN v1.4 (80/20 natural skin texture blend) right on the same GPU session!
"""
import json
import os
import subprocess
import sys
import time


def install_deps(use_flux: bool):
    pkgs = [
        "diffusers>=0.32.0",
        "transformers>=4.46.0",
        "accelerate>=1.1.0",
        "safetensors",
        "sentencepiece",
        "protobuf",
        "pillow",
    ]
    if use_flux:
        pkgs.append("bitsandbytes>=0.44.0")
    print("[PHOTO-GPU] Ensuring diffusers & quantization packages on Colab VM...", flush=True)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *pkgs])


def generate_with_flux(cfg: dict, vram_gb: float):
    import torch
    from diffusers import FluxPipeline, FluxTransformer2DModel, BitsAndBytesConfig

    hf_token = cfg.get("hf_token") or os.environ.get("HF_TOKEN") or None
    # If user provided HF_TOKEN, try official FLUX.1-schnell first; otherwise use ungated FLUX shuttle-3.1-aesthetic
    candidates = []
    if hf_token:
        candidates.append(("black-forest-labs/FLUX.1-schnell", hf_token))
    candidates.append(("shuttleai/shuttle-3.1-aesthetic", hf_token))

    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    last_err = None

    for repo_id, tok in candidates:
        try:
            print(f"[PHOTO-GPU] Loading {repo_id} (VRAM={vram_gb:.1f}GB, dtype={dtype})...", flush=True)
            if vram_gb < 22.0:
                quant_cfg = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_compute_dtype=dtype,
                )
                transformer = FluxTransformer2DModel.from_pretrained(
                    repo_id,
                    subfolder="transformer",
                    quantization_config=quant_cfg,
                    torch_dtype=dtype,
                    token=tok,
                )
                pipe = FluxPipeline.from_pretrained(
                    repo_id,
                    transformer=transformer,
                    torch_dtype=dtype,
                    token=tok,
                )
                pipe.enable_model_cpu_offload()
            else:
                pipe = FluxPipeline.from_pretrained(
                    repo_id,
                    torch_dtype=dtype,
                    token=tok,
                )
                pipe.enable_model_cpu_offload()

            pipe.vae.enable_slicing()
            pipe.vae.enable_tiling()

            w = int(cfg.get("width", 1344)) // 16 * 16
            h = int(cfg.get("height", 768)) // 16 * 16
            steps = int(cfg.get("steps", 4))
            seed = int(cfg.get("seed", int(time.time()) % 1000000))
            gen = torch.Generator("cpu").manual_seed(seed)

            print(f"[PHOTO-GPU] Rendering {w}x{h} ({steps} steps, seed={seed})...", flush=True)
            img = pipe(
                prompt=cfg["prompt"],
                width=w,
                height=h,
                num_inference_steps=steps,
                guidance_scale=float(cfg.get("guidance_scale", 0.0 if "schnell" in repo_id else 3.5)),
                max_sequence_length=256,
                generator=gen,
            ).images[0]

            del pipe
            torch.cuda.empty_cache()
            return img, repo_id
        except Exception as e:
            print(f"[PHOTO-GPU] {repo_id} fallback notice: {e}", flush=True)
            last_err = e
            torch.cuda.empty_cache()

    raise RuntimeError(f"FLUX loading failed: {last_err}")


def generate_with_realvis(cfg: dict):
    import torch
    from PIL import Image
    from diffusers import AutoPipelineForText2Image, AutoPipelineForImage2Image, DPMSolverMultistepScheduler

    repo_id = "SG161222/RealVisXL_V5.0"
    print(f"[PHOTO-GPU] Loading DSLR Photorealism Engine: {repo_id}...", flush=True)
    ref_path = cfg.get("reference_image_path")
    use_ref = bool(ref_path and os.path.exists(ref_path))

    w = int(cfg.get("width", 1344)) // 8 * 8
    h = int(cfg.get("height", 768)) // 8 * 8
    steps = max(25, int(cfg.get("steps", 30)))
    seed = int(cfg.get("seed", int(time.time()) % 1000000))
    gen = torch.Generator("cuda").manual_seed(seed)

    if use_ref:
        pipe = AutoPipelineForImage2Image.from_pretrained(
            repo_id, torch_dtype=torch.float16, variant="fp16"
        ).to("cuda")
        pipe.scheduler = DPMSolverMultistepScheduler.from_config(
            pipe.scheduler.config, use_karras_sigmas=True, algorithm_type="sde-dpmsolver++"
        )
        init_img = Image.open(ref_path).convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
        strength = float(cfg.get("reference_strength", 0.62))
        print(f"[PHOTO-GPU] Anchor Consistency Img2Img ({w}x{h}, strength={strength})...", flush=True)
        img = pipe(
            prompt=cfg["prompt"],
            negative_prompt=cfg.get("negative_prompt", ""),
            image=init_img,
            strength=strength,
            num_inference_steps=steps,
            guidance_scale=5.5,
            generator=gen,
        ).images[0]
    else:
        pipe = AutoPipelineForText2Image.from_pretrained(
            repo_id, torch_dtype=torch.float16, variant="fp16"
        ).to("cuda")
        pipe.scheduler = DPMSolverMultistepScheduler.from_config(
            pipe.scheduler.config, use_karras_sigmas=True, algorithm_type="sde-dpmsolver++"
        )
        print(f"[PHOTO-GPU] Rendering DSLR Photoreal Still ({w}x{h}, {steps} steps, seed={seed})...", flush=True)
        img = pipe(
            prompt=cfg["prompt"],
            negative_prompt=cfg.get("negative_prompt", ""),
            width=w,
            height=h,
            num_inference_steps=steps,
            guidance_scale=5.5,
            generator=gen,
        ).images[0]

    del pipe
    torch.cuda.empty_cache()
    return img, repo_id


def main():
    import torch

    t0 = time.time()
    cfg_path = os.environ.get("JOB_CONFIG", "/content/job_config.json")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    if not torch.cuda.is_available():
        raise RuntimeError("No CUDA GPU detected on Colab VM!")

    gpu_name = torch.cuda.get_device_name(0)
    vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
    print(f"[PHOTO-GPU] Active GPU: {gpu_name} ({vram_gb:.1f} GB VRAM)", flush=True)

    model_choice = cfg.get("colab_model", "flux")
    has_ref = bool(cfg.get("reference_image_path") and os.path.exists(cfg.get("reference_image_path", "")))
    use_flux = (model_choice == "flux") and not has_ref
    install_deps(use_flux)

    if use_flux:
        try:
            img, used_repo = generate_with_flux(cfg, vram_gb)
        except Exception as e:
            print(f"[PHOTO-GPU] Switching automatically to RealVisXL V5.0 DSLR engine: {e}", flush=True)
            img, used_repo = generate_with_realvis(cfg)
    else:
        img, used_repo = generate_with_realvis(cfg)

    raw_out = "/content/raw_generated.png"
    final_out = cfg.get("output_path", "/content/out/photo_4k.png")
    os.makedirs(os.path.dirname(final_out) or ".", exist_ok=True)
    img.save(raw_out)

    if cfg.get("upscale_4k", True):
        print("[PHOTO-GPU] Running Stage 2: Neural 4K Real-ESRGAN + GFPGAN (80/20 natural pores)...", flush=True)
        import remote_upscale_4k60 as up
        up.restore_image_4k(
            {
                "input_path": raw_out,
                "output_path": final_out,
                "face_restore": bool(cfg.get("face_restore", True)),
                "target_long_edge": 3840,
            },
            torch.device("cuda"),
            vram_gb,
        )
    else:
        img.save(final_out)

    print(f"PHOTO_DONE {final_out} model={used_repo} gpu={gpu_name} elapsed={time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
