#!/usr/bin/env python3
"""
Colab Cloud GPU Cinematic Photorealistic Video Generator (Image-to-Video & Text-to-Video)
+ Optional Direct 4K 60fps PyTorch RAFT Optical-Flow Mastering on the same GPU session!

Engines supported on Colab L4 (24 GB) & T4 (15 GB):
  - Image-to-Video (I2V): Lightricks/LTX-Video (Apache 2.0, ungated, physically grounded motion from a photoreal still)
  - Text-to-Video (T2V): Wan-AI/Wan2.1-T2V-1.3B-Diffusers (or Lightricks/LTX-Video fallback)
"""
import json
import os
import subprocess
import sys
import time


def install_video_deps():
    print("[VIDEO-GPU] Installing diffusers video pipelines (Wan 2.1 / LTX-Video) on Colab VM...", flush=True)
    subprocess.check_call([
        sys.executable, "-m", "pip", "install", "-q",
        "diffusers>=0.32.2", "transformers>=4.47.0", "accelerate>=1.2.0",
        "imageio[ffmpeg]", "safetensors", "sentencepiece", "ftfy", "pillow"
    ])


def generate_ltx_video(cfg: dict, has_image: bool):
    import torch
    from PIL import Image
    from diffusers.utils import export_to_video

    repo_id = "Lightricks/LTX-Video"
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    w = int(cfg.get("width", 768)) // 32 * 32
    h = int(cfg.get("height", 448)) // 32 * 32
    # LTX expects frames = 8 * k + 1 (e.g. 97 frames ~= 4s @ 24fps, 121 frames ~= 5s @ 24fps)
    raw_frames = int(cfg.get("num_frames", 97))
    num_frames = ((raw_frames - 1) // 8) * 8 + 1
    seed = int(cfg.get("seed", int(time.time()) % 1000000))
    gen = torch.Generator("cpu").manual_seed(seed)

    neg = cfg.get(
        "negative_prompt",
        "worst quality, morphing, distorted face, extra limbs, cgi, cartoon, plastic skin, jitter, watermark, blurry"
    )

    if has_image:
        from diffusers import LTXImageToVideoPipeline
        print(f"[VIDEO-GPU] Loading {repo_id} (Image-to-Video, {w}x{h}, {num_frames} frames)...", flush=True)
        pipe = LTXImageToVideoPipeline.from_pretrained(repo_id, torch_dtype=dtype)
        pipe.enable_model_cpu_offload()
        pipe.vae.enable_tiling()
        start_img = Image.open(cfg["start_image_path"]).convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
        frames = pipe(
            image=start_img,
            prompt=cfg["prompt"],
            negative_prompt=neg,
            width=w,
            height=h,
            num_frames=num_frames,
            num_inference_steps=int(cfg.get("steps", 35)),
            guidance_scale=3.2,
            generator=gen,
        ).frames[0]
    else:
        from diffusers import LTXPipeline
        print(f"[VIDEO-GPU] Loading {repo_id} (Text-to-Video, {w}x{h}, {num_frames} frames)...", flush=True)
        pipe = LTXPipeline.from_pretrained(repo_id, torch_dtype=dtype)
        pipe.enable_model_cpu_offload()
        pipe.vae.enable_tiling()
        frames = pipe(
            prompt=cfg["prompt"],
            negative_prompt=neg,
            width=w,
            height=h,
            num_frames=num_frames,
            num_inference_steps=int(cfg.get("steps", 35)),
            guidance_scale=3.2,
            generator=gen,
        ).frames[0]

    raw_mp4 = "/content/raw_video_24fps.mp4"
    export_to_video(frames, raw_mp4, fps=24)
    del pipe
    torch.cuda.empty_cache()
    return raw_mp4, repo_id


def generate_wan_t2v(cfg: dict):
    import torch
    from diffusers import AutoencoderKLWan, WanPipeline
    from diffusers.utils import export_to_video

    repo_id = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    print(f"[VIDEO-GPU] Loading {repo_id} ({dtype})...", flush=True)

    vae = AutoencoderKLWan.from_pretrained(repo_id, subfolder="vae", torch_dtype=torch.float32)
    pipe = WanPipeline.from_pretrained(repo_id, vae=vae, torch_dtype=dtype)
    pipe.enable_model_cpu_offload()

    w = int(cfg.get("width", 832)) // 16 * 16
    h = int(cfg.get("height", 480)) // 16 * 16
    # Wan expects 4 * k + 1 frames (81 frames ~= 5s @ 16fps)
    num_frames = 81
    seed = int(cfg.get("seed", int(time.time()) % 1000000))
    gen = torch.Generator("cpu").manual_seed(seed)

    neg = cfg.get(
        "negative_prompt",
        "Bright tones, overexposed, static, blurred details, subtitles, CGI, 3D render, plastic skin, deformed hands, morphing"
    )
    print(f"[VIDEO-GPU] Generating Wan 2.1 video ({w}x{h}, {num_frames} frames)...", flush=True)
    frames = pipe(
        prompt=cfg["prompt"],
        negative_prompt=neg,
        width=w,
        height=h,
        num_frames=num_frames,
        num_inference_steps=int(cfg.get("steps", 30)),
        guidance_scale=5.0,
        generator=gen,
    ).frames[0]

    raw_mp4 = "/content/raw_video_16fps.mp4"
    export_to_video(frames, raw_mp4, fps=16)
    del pipe, vae
    torch.cuda.empty_cache()
    return raw_mp4, repo_id


def main():
    import shutil
    import torch

    t0 = time.time()
    cfg_path = os.environ.get("JOB_CONFIG", "/content/job_config.json")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    if not torch.cuda.is_available():
        raise RuntimeError("No CUDA GPU detected on Colab VM!")

    gpu_name = torch.cuda.get_device_name(0)
    vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
    print(f"[VIDEO-GPU] Active GPU: {gpu_name} ({vram_gb:.1f} GB VRAM)", flush=True)

    install_video_deps()

    has_image = bool(cfg.get("start_image_path") and os.path.exists(cfg.get("start_image_path", "")))
    prefer_engine = cfg.get("colab_video_model", "wan" if not has_image else "ltx")

    if has_image or prefer_engine == "ltx":
        raw_mp4, used_repo = generate_ltx_video(cfg, has_image=has_image)
    else:
        try:
            raw_mp4, used_repo = generate_wan_t2v(cfg)
        except Exception as e:
            print(f"[VIDEO-GPU] Wan2.1 notice ({e}), falling back to LTX-Video...", flush=True)
            raw_mp4, used_repo = generate_ltx_video(cfg, has_image=False)

    final_out = cfg.get("output_path", "/content/out/video_master.mp4")
    os.makedirs(os.path.dirname(final_out) or ".", exist_ok=True)

    if cfg.get("master_4k60", True):
        print("[VIDEO-GPU] Stage 2: Mastering to 4K 60fps via PyTorch RAFT Optical Flow + h264_nvenc...", flush=True)
        import remote_upscale_4k60 as up
        up.upscale_video_4k60(
            {
                "input_path": raw_mp4,
                "output_path": final_out,
                "neural_restore": bool(cfg.get("neural_restore", False)),
                "face_restore": bool(cfg.get("face_restore", False)),
                "target_fps": 60,
                "build_comparison": False,
            },
            torch.device("cuda"),
            vram_gb,
        )
    else:
        shutil.copy2(raw_mp4, final_out)

    print(f"VIDEO_DONE {final_out} model={used_repo} gpu={gpu_name} elapsed={time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
