#!/usr/bin/env python3
"""
Colab Cloud GPU Neural 4K 60fps Video & Image Restoration Pipeline (Demo 1 + Demo 6B).
- Images: Real-ESRGAN x4plus + optional GFPGAN v1.4 (80% restored / 20% natural skin texture blend) -> 4K PNG.
- Videos: Optional Real-ESRGAN + GFPGAN 80/20 per-frame neural restore -> PyTorch RAFT optical-flow 60fps
  interpolation (skipping scene cuts >= 28px mean flow) -> 3840x2160 h264_nvenc (-preset p5 -cq 18) + audio mux
  + optional 1080p side-by-side comparison clip.
"""
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import time

socket.setdefaulttimeout(60)


def ensure_restoration_packages(need_neural: bool, need_face: bool):
    if not need_neural and not need_face:
        return
    print("[SETUP] Installing Real-ESRGAN / GFPGAN weights & dependencies on Colab GPU...", flush=True)
    subprocess.check_call([
        sys.executable, "-m", "pip", "install", "-q",
        "opencv-python-headless", "pillow", "scipy", "tqdm", "facexlib", "realesrgan", "gfpgan"
    ])
    # Patch torchvision.transforms.functional_tensor deprecation in basicsr if needed
    try:
        import basicsr
        bsr_dir = os.path.dirname(basicsr.__file__)
        deg_file = os.path.join(bsr_dir, "data", "degradations.py")
        if os.path.exists(deg_file):
            with open(deg_file, "r", encoding="utf-8") as f:
                txt = f.read()
            if "torchvision.transforms.functional_tensor" in txt:
                txt = txt.replace(
                    "from torchvision.transforms.functional_tensor import rgb_to_grayscale",
                    "from torchvision.transforms.functional import rgb_to_grayscale",
                )
                with open(deg_file, "w", encoding="utf-8") as f:
                    f.write(txt)
                print("[SETUP] Patched basicsr torchvision import cleanly.", flush=True)
    except Exception as e:
        print("[SETUP] basicsr check note:", repr(e), flush=True)


def build_enhancers(device, vram_gb: float, need_face: bool):
    import urllib.request
    from basicsr.archs.rrdbnet_arch import RRDBNet
    from realesrgan import RealESRGANer

    weights_dir = "/content/weights"
    os.makedirs(weights_dir, exist_ok=True)
    esr_path = os.path.join(weights_dir, "RealESRGAN_x4plus.pth")
    if not os.path.exists(esr_path):
        urllib.request.urlretrieve(
            "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth",
            esr_path,
        )

    tile_size = 0 if vram_gb >= 20.0 else 512
    model = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64, num_block=23, num_grow_ch=32, scale=4)
    upsampler = RealESRGANer(
        scale=4,
        model_path=esr_path,
        model=model,
        tile=tile_size,
        tile_pad=16,
        pre_pad=0,
        half=True,
        device=device,
    )

    face_enhancer = None
    if need_face:
        from gfpgan import GFPGANer
        gfp_path = os.path.join(weights_dir, "GFPGANv1.4.pth")
        if not os.path.exists(gfp_path):
            urllib.request.urlretrieve(
                "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth",
                gfp_path,
            )
        face_enhancer = GFPGANer(
            model_path=gfp_path,
            upscale=4,
            arch="clean",
            channel_multiplier=2,
            bg_upsampler=upsampler,
            device=device,
        )
    return upsampler, face_enhancer


def restore_bgr_frame(img_bgr, upsampler, face_enhancer, face_blend: float = 0.80, outscale: float = 2.0):
    import cv2
    import numpy as np

    base_up, _ = upsampler.enhance(img_bgr, outscale=outscale)
    if face_enhancer is None:
        return base_up

    _, _, face_up = face_enhancer.enhance(
        img_bgr, has_aligned=False, only_center_face=False, paste_back=True
    )
    if face_up.shape[:2] != base_up.shape[:2]:
        face_up = cv2.resize(face_up, (base_up.shape[1], base_up.shape[0]), interpolation=cv2.INTER_CUBIC)
    # 80% restored face / 20% original upscaled texture so skin pores stay natural without plastic AI smoothing
    blended = cv2.addWeighted(face_up, face_blend, base_up, 1.0 - face_blend, 0.0)
    return np.clip(blended, 0, 255).astype(np.uint8)


def restore_image_4k(cfg: dict, device, vram_gb: float):
    import cv2

    in_path = cfg["input_path"]
    out_path = cfg["output_path"]
    face_restore = bool(cfg.get("face_restore", True))
    ensure_restoration_packages(True, face_restore)
    upsampler, face_enhancer = build_enhancers(device, vram_gb, face_restore)

    img = cv2.imread(in_path, cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Could not read input image: {in_path}")
    h, w = img.shape[:2]
    target_long = int(cfg.get("target_long_edge", 3840))
    outscale = min(4.0, max(1.5, target_long / max(w, h)))
    print(f"[IMAGE-4K] Restoring {w}x{h} with Real-ESRGAN x4plus (scale={outscale:.2f}, face_80_20={face_restore})...", flush=True)
    restored = restore_bgr_frame(img, upsampler, face_enhancer, face_blend=0.80, outscale=outscale)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    cv2.imwrite(out_path, restored)
    rh, rw = restored.shape[:2]
    print(f"[IMAGE-4K] Saved {out_path} ({rw}x{rh})", flush=True)


def upscale_video_4k60(cfg: dict, device, vram_gb: float):
    import cv2
    import numpy as np
    import torch
    import torch.nn.functional as F

    t0 = time.time()
    in_mp4 = cfg["input_path"]
    out_mp4 = cfg["output_path"]
    neural_restore = bool(cfg.get("neural_restore", False))
    face_restore = bool(cfg.get("face_restore", False))
    build_comparison = bool(cfg.get("build_comparison", False))
    comp_mp4 = cfg.get("comparison_path", "/content/out/before_after_comparison.mp4")

    os.makedirs(os.path.dirname(out_mp4) or ".", exist_ok=True)

    probe = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate",
        "-of", "csv=p=0", in_mp4
    ], text=True).strip().split(",")
    W, H = int(probe[0]), int(probe[1])
    num, den = map(int, probe[2].split("/"))
    src_fps = num / max(den, 1)

    has_audio = bool(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=codec_type", "-of", "csv=p=0", in_mp4
    ], text=True).strip())
    print(f"[VIDEO-4K60] Source: {W}x{H} @ {src_fps:.2f}fps | audio={has_audio} | neural={neural_restore}", flush=True)

    stage_in_mp4 = in_mp4
    # Stage A: Neural Super-Resolution + 80/20 GFPGAN face restoration for blurry / low-res clips
    if neural_restore:
        ensure_restoration_packages(True, face_restore)
        upsampler, face_enhancer = build_enhancers(device, vram_gb, face_restore)
        outscale = 2.0 if max(W, H) >= 960 else 4.0
        tmp_dir = "/content/tmp_neural_frames"
        shutil.rmtree(tmp_dir, ignore_errors=True)
        os.makedirs(tmp_dir, exist_ok=True)

        cap = cv2.VideoCapture(in_mp4)
        idx = 0
        out_w = out_h = 0
        stage_a_mp4 = "/content/stage_a_neural.mp4"
        writer_proc = None
        while True:
            ok, frame_bgr = cap.read()
            if not ok:
                break
            restored_bgr = restore_bgr_frame(frame_bgr, upsampler, face_enhancer, face_blend=0.80, outscale=outscale)
            if writer_proc is None:
                out_h, out_w = restored_bgr.shape[:2]
                out_w = out_w // 2 * 2
                out_h = out_h // 2 * 2
                writer_proc = subprocess.Popen([
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{out_w}x{out_h}", "-r", f"{src_fps}",
                    "-i", "pipe:0", "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "16", "-pix_fmt", "yuv420p",
                    stage_a_mp4
                ], stdin=subprocess.PIPE)
            restored_bgr = restored_bgr[:out_h, :out_w]
            writer_proc.stdin.write(restored_bgr.tobytes())
            idx += 1
            if idx % 30 == 0:
                print(f"[STAGE-A] Restored {idx} frames on CUDA...", flush=True)
        cap.release()
        if writer_proc is not None:
            writer_proc.stdin.close()
            writer_proc.wait()
            if has_audio:
                stage_a_mux = "/content/stage_a_neural_audio.mp4"
                subprocess.check_call([
                    "ffmpeg", "-y", "-v", "error", "-i", stage_a_mp4, "-i", in_mp4,
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    stage_a_mux
                ])
                stage_in_mp4 = stage_a_mux
            else:
                stage_in_mp4 = stage_a_mp4
            W, H = out_w, out_h
        del upsampler, face_enhancer
        torch.cuda.empty_cache()

    # Stage B: PyTorch RAFT 60fps Optical-Flow Interpolation + 3840x2160 h264_nvenc
    TARGET_W = int(cfg.get("target_w", 3840))
    TARGET_H = int(cfg.get("target_h", 2160))
    # Support vertical 9:16 4K automatically if input is portrait!
    if H > W and TARGET_W > TARGET_H:
        TARGET_W, TARGET_H = 2160, 3840

    scale = min(TARGET_W / W, TARGET_H / H)
    scaled_w = max(2, int(round(W * scale)) // 2 * 2)
    scaled_h = max(2, int(round(H * scale)) // 2 * 2)
    pad_l = (TARGET_W - scaled_w) // 2
    pad_r = TARGET_W - scaled_w - pad_l
    pad_t = (TARGET_H - scaled_h) // 2
    pad_b = TARGET_H - scaled_h - pad_t

    use_raft = False
    raft = None
    try:
        from torchvision.models.optical_flow import raft_small, Raft_Small_Weights
        raft = raft_small(weights=Raft_Small_Weights.DEFAULT).to(device).eval()
        use_raft = True
        print("[STAGE-B] PyTorch RAFT Optical Flow loaded on CUDA.", flush=True)
    except Exception as e:
        print("[STAGE-B] RAFT unavailable, using temporal blend:", repr(e), flush=True)

    def warp_frame(img, flow):
        _, _, h, w = img.shape
        yy, xx = torch.meshgrid(
            torch.linspace(-1, 1, h, device=img.device),
            torch.linspace(-1, 1, w, device=img.device),
            indexing="ij"
        )
        gx = xx.unsqueeze(0) + (flow[:, 0] / ((w - 1) / 2.0))
        gy = yy.unsqueeze(0) + (flow[:, 1] / ((h - 1) / 2.0))
        return F.grid_sample(img, torch.stack((gx, gy), dim=-1), mode="bilinear", padding_mode="border", align_corners=True)

    def gpu_upscale_4k(img_t):
        up = F.interpolate(img_t, size=(scaled_h, scaled_w), mode="bicubic", align_corners=False).clamp(0.0, 1.0)
        blur = F.avg_pool2d(F.pad(up, (1, 1, 1, 1), mode="reflect"), 3, stride=1)
        sharp = (up + 0.38 * (up - blur)).clamp(0.0, 1.0)
        if pad_l or pad_r or pad_t or pad_b:
            sharp = F.pad(sharp, (pad_l, pad_r, pad_t, pad_b), mode="constant", value=0.0)
        return sharp

    def compute_flows(f0, f1):
        if not use_raft:
            return None, None
        fw, fh = (360, 640) if H > W else (640, 360)
        s0 = F.interpolate(f0, size=(fh, fw), mode="bilinear", align_corners=False) * 2.0 - 1.0
        s1 = F.interpolate(f1, size=(fh, fw), mode="bilinear", align_corners=False) * 2.0 - 1.0
        with torch.no_grad():
            fl01 = raft(s0, s1)[-1]
            fl10 = raft(s1, s0)[-1]
        fl01 = F.interpolate(fl01, size=(H, W), mode="bilinear", align_corners=False)
        fl01[:, 0] *= (W / float(fw))
        fl01[:, 1] *= (H / float(fh))
        fl10 = F.interpolate(fl10, size=(H, W), mode="bilinear", align_corners=False)
        fl10[:, 0] *= (W / float(fw))
        fl10[:, 1] *= (H / float(fh))
        if fl01.abs().mean().item() >= 28.0:
            return None, None
        return fl01, fl10

    enc_check = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    if "h264_nvenc" in enc_check:
        vcodec = ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "18", "-pix_fmt", "yuv420p"]
    else:
        vcodec = ["-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p"]

    dec = subprocess.Popen([
        "ffmpeg", "-v", "error", "-i", stage_in_mp4,
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"
    ], stdout=subprocess.PIPE)

    out_fps = float(cfg.get("target_fps", 60))
    enc_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{TARGET_W}x{TARGET_H}", "-r", str(int(out_fps)), "-i", "pipe:0",
    ]
    if has_audio:
        enc_cmd += ["-i", in_mp4, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest"]
    enc_cmd += [*vcodec, "-movflags", "+faststart", out_mp4]
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)

    frame_bytes = W * H * 3

    def read_next_gpu():
        buf = dec.stdout.read(frame_bytes)
        if len(buf) < frame_bytes:
            return None
        arr = np.frombuffer(buf, dtype=np.uint8).reshape(H, W, 3).copy()
        return torch.from_numpy(arr).to(device).permute(2, 0, 1).unsqueeze(0).float() / 255.0

    f_curr = read_next_gpu()
    f_next = read_next_gpu()
    src_idx = 0
    k = 0
    fl01 = fl10 = None
    pair_idx = -1

    with torch.no_grad():
        while f_curr is not None:
            pos = (k / out_fps) * src_fps
            target_i0 = int(math.floor(pos))
            while src_idx < target_i0 and f_next is not None:
                f_curr = f_next
                f_next = read_next_gpu()
                src_idx += 1
            if src_idx < target_i0:
                break
            alpha = pos - src_idx
            if f_next is None or alpha < 1e-3:
                fr = f_curr
            else:
                if pair_idx != src_idx:
                    fl01, fl10 = compute_flows(f_curr, f_next)
                    pair_idx = src_idx
                if fl01 is not None:
                    fr = (1.0 - alpha) * warp_frame(f_curr, -alpha * fl01) + alpha * warp_frame(f_next, -(1.0 - alpha) * fl10)
                else:
                    fr = (1.0 - alpha) * f_curr + alpha * f_next
            up4k = gpu_upscale_4k(fr)
            out_np = up4k[0].permute(1, 2, 0).mul(255.0).round().clamp(0, 255).byte().cpu().numpy()
            enc.stdin.write(out_np.tobytes())
            k += 1
            if k % 120 == 0:
                print(f"[STAGE-B] Encoded {k} frames @ {TARGET_W}x{TARGET_H} {int(out_fps)}fps ({time.time()-t0:.1f}s)...", flush=True)
            if f_next is None:
                break

    dec.wait()
    enc.stdin.close()
    rc = enc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg 4K60 encoder failed with code {rc}")

    if build_comparison:
        os.makedirs(os.path.dirname(comp_mp4) or ".", exist_ok=True)
        subprocess.run([
            "ffmpeg", "-y", "-v", "error",
            "-i", in_mp4, "-i", out_mp4,
            "-filter_complex",
            "[0:v]scale=960:1080:force_original_aspect_ratio=increase,crop=960:1080[left];"
            "[1:v]scale=960:1080:force_original_aspect_ratio=increase,crop=960:1080[right];"
            "[left][right]hstack=inputs=2,drawbox=x=958:y=0:w=4:h=1080:color=white@0.9:t=fill[v]",
            "-map", "[v]", "-r", "60", *vcodec, "-shortest", comp_mp4
        ], check=False)

    print(f"UPSCALE_4K60_DONE {out_mp4} frames={k} res={TARGET_W}x{TARGET_H} elapsed={time.time()-t0:.1f}s", flush=True)


def main():
    import torch

    cfg_path = os.environ.get("JOB_CONFIG", "/content/job_config.json")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    vram_gb = (torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)) if torch.cuda.is_available() else 0.0
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    print(f"[WORKER] Device={gpu_name} ({vram_gb:.1f} GB VRAM)", flush=True)

    mode = cfg.get("mode", "video")
    if mode == "image":
        restore_image_4k(cfg, device, vram_gb)
    else:
        upscale_video_4k60(cfg, device, vram_gb)


if __name__ == "__main__":
    main()
