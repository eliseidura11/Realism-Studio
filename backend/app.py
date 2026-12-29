"""
Realism Studio 4K - Local Hybrid FastAPI Server.
Orchestrates Google Colab Cloud GPUs (L4 / T4) + Optional Cloud APIs (Gemini Imagen/Veo, OpenAI GPT-Image)
with live job logs, gallery receipts, ffprobe media verification, and Zero-Idle-Burn GPU protection.
"""
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.colab_manager import (
    WORKERS_DIR,
    check_colab_status,
    complete_web_oauth,
    execute_colab_job,
    logout_colab,
    run_gpu_benchmark,
    start_web_oauth,
    stop_all_active_gpus,
)
from backend.prompt_engine import (
    ASPECT_DIMENSIONS,
    CAMERA_PRESETS,
    LIGHTING_PRESETS,
    MOTION_PRESETS,
    VIDEO_ASPECT_DIMENSIONS,
    build_realistic_image_prompt,
    build_realistic_video_prompt,
)
from backend.providers import (
    generate_gemini_image,
    generate_gemini_veo_video,
    generate_openai_image,
)

STUDIO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = STUDIO_ROOT / "static"
STORAGE_DIR = STUDIO_ROOT / "storage"
OUTPUTS_DIR = STORAGE_DIR / "outputs"
UPLOADS_DIR = STORAGE_DIR / "uploads"
SETTINGS_FILE = STORAGE_DIR / "settings.json"
GALLERY_FILE = STORAGE_DIR / "gallery.json"

for d in (OUTPUTS_DIR, UPLOADS_DIR):
    d.mkdir(parents=True, exist_ok=True)

FFPROBE_BIN = "/Users/elidura/.local/bin/ffprobe"
if not os.path.exists(FFPROBE_BIN):
    FFPROBE_BIN = shutil.which("ffprobe") or "ffprobe"

app = FastAPI(title="Realism Studio 4K", version="1.0.0")

# In-memory live jobs store (thread-safe via lock)
JOBS_LOCK = threading.Lock()
JOBS: Dict[str, dict] = {}


def load_settings() -> dict:
    defaults = {
        "gemini_api_key": os.environ.get("GEMINI_API_KEY", ""),
        "openai_api_key": os.environ.get("OPENAI_API_KEY", ""),
        "hf_token": os.environ.get("HF_TOKEN", ""),
        "openai_image_model": "gpt-image-1",
        "gemini_image_model": "imagen-3.0-generate-002",
        "gemini_video_model": "veo-2.0-generate-001",
        "prefer_colab_gpu": "L4",
    }
    if SETTINGS_FILE.exists():
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            defaults.update({k: v for k, v in saved.items() if v is not None})
        except Exception:
            pass
    return defaults


def save_settings_data(data: dict) -> dict:
    cur = load_settings()
    for k in (
        "gemini_api_key",
        "openai_api_key",
        "hf_token",
        "openai_image_model",
        "gemini_image_model",
        "gemini_video_model",
        "prefer_colab_gpu",
    ):
        if k in data and data[k] is not None:
            # Don't overwrite existing secret with masked placeholder
            val = str(data[k]).strip()
            if val.startswith("••••") and cur.get(k):
                continue
            cur[k] = val
    SETTINGS_FILE.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return cur


def load_gallery() -> List[dict]:
    if not GALLERY_FILE.exists():
        return []
    try:
        return json.loads(GALLERY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def prepend_gallery_item(item: dict):
    with JOBS_LOCK:
        items = load_gallery()
        items.insert(0, item)
        GALLERY_FILE.write_text(json.dumps(items[:200], ensure_ascii=False, indent=2), encoding="utf-8")


def probe_media_specs(path: Path) -> dict:
    if not path.exists():
        return {}
    size_mb = round(path.stat().st_size / (1024 * 1024), 2)
    ext = path.suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        try:
            from PIL import Image
            with Image.open(path) as im:
                w, h = im.size
            return {"width": w, "height": h, "resolution": f"{w}x{h}", "size_mb": size_mb, "kind": "image"}
        except Exception:
            return {"size_mb": size_mb, "kind": "image"}

    try:
        out = subprocess.check_output(
            [
                FFPROBE_BIN, "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height,r_frame_rate,codec_name:format=duration",
                "-of", "json", str(path),
            ],
            text=True,
        )
        info = json.loads(out)
        st = (info.get("streams") or [{}])[0]
        fmt = info.get("format") or {}
        w, h = st.get("width", 0), st.get("height", 0)
        fps_raw = st.get("r_frame_rate", "0/1")
        n, d = (fps_raw.split("/") + ["1"])[:2]
        fps = round(float(n) / max(float(d), 1.0), 1)
        dur = round(float(fmt.get("duration", 0.0)), 1)
        return {
            "width": w,
            "height": h,
            "resolution": f"{w}x{h}",
            "fps": fps,
            "duration_s": dur,
            "codec": st.get("codec_name", ""),
            "size_mb": size_mb,
            "kind": "video",
        }
    except Exception:
        return {"size_mb": size_mb, "kind": "video"}


def create_job(kind: str, title: str) -> str:
    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "id": job_id,
            "kind": kind,
            "title": title,
            "status": "running",
            "created_at": time.time(),
            "logs": [f"[{time.strftime('%H:%M:%S')}] Job inițiat: {title}"],
            "result": None,
            "error": None,
        }
    return job_id


def append_job_log(job_id: str, line: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job["logs"].append(f"[{time.strftime('%H:%M:%S')}] {line}")
            if len(job["logs"]) > 400:
                job["logs"] = job["logs"][-400:]


def finish_job(job_id: str, result: Optional[dict] = None, error: Optional[str] = None):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job["status"] = "failed" if error else "completed"
            job["result"] = result
            job["error"] = error
            if error:
                job["logs"].append(f"[{time.strftime('%H:%M:%S')}] EROARE: {error}")
            else:
                job["logs"].append(f"[{time.strftime('%H:%M:%S')}] Finalizat cu succes!")


# --- API ENDPOINTS ---

@app.get("/api/presets")
def api_presets():
    return {
        "cameras": {k: v["label"] for k, v in CAMERA_PRESETS.items()},
        "lightings": {k: v["label"] for k, v in LIGHTING_PRESETS.items()},
        "motions": {k: v["label"] for k, v in MOTION_PRESETS.items()},
        "image_aspects": list(ASPECT_DIMENSIONS.keys()),
        "video_aspects": list(VIDEO_ASPECT_DIMENSIONS.keys()),
    }


class PromptPreviewReq(BaseModel):
    mode: str = "image"
    prompt: str
    camera_key: str = "canon_portrait_85mm"
    lighting_key: str = "natural_daylight_5400k"
    motion_key: str = "gentle_dolly_in"
    enforce_anti_cgi: bool = True


@app.post("/api/prompt-preview")
def api_prompt_preview(req: PromptPreviewReq):
    if req.mode == "video":
        return build_realistic_video_prompt(
            req.prompt, req.motion_key, req.camera_key, req.lighting_key, req.enforce_anti_cgi
        )
    return build_realistic_image_prompt(
        req.prompt, req.camera_key, req.lighting_key, req.enforce_anti_cgi
    )


@app.get("/api/colab/status")
def api_colab_status():
    return check_colab_status()


class OAuthCodeReq(BaseModel):
    code: str


@app.post("/api/colab/oauth/start")
def api_colab_oauth_start():
    try:
        return start_web_oauth()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/colab/oauth/complete")
def api_colab_oauth_complete(req: OAuthCodeReq):
    try:
        return complete_web_oauth(req.code)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Cod invalid sau expirat: {e}")


@app.post("/api/colab/logout")
def api_colab_logout():
    return logout_colab()


@app.post("/api/colab/stop-all")
def api_colab_stop_all():
    return stop_all_active_gpus()


@app.post("/api/colab/benchmark")
def api_colab_benchmark():
    job_id = create_job("benchmark", "Verificare 5s Google Colab Cloud GPU")

    def worker():
        try:
            res = run_gpu_benchmark(on_line=lambda ln: append_job_log(job_id, ln))
            finish_job(job_id, result=res)
        except Exception as e:
            finish_job(job_id, error=str(e))

    threading.Thread(target=worker, daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/settings")
def api_get_settings():
    s = load_settings()
    return {
        "has_gemini_key": bool(s.get("gemini_api_key")),
        "has_openai_key": bool(s.get("openai_api_key")),
        "has_hf_token": bool(s.get("hf_token")),
        "gemini_api_key_masked": "••••••••" + s["gemini_api_key"][-4:] if len(s.get("gemini_api_key", "")) > 4 else "",
        "openai_api_key_masked": "••••••••" + s["openai_api_key"][-4:] if len(s.get("openai_api_key", "")) > 4 else "",
        "hf_token_masked": "••••••••" + s["hf_token"][-4:] if len(s.get("hf_token", "")) > 4 else "",
        "openai_image_model": s.get("openai_image_model", "gpt-image-1"),
        "gemini_image_model": s.get("gemini_image_model", "imagen-3.0-generate-002"),
        "gemini_video_model": s.get("gemini_video_model", "veo-2.0-generate-001"),
        "prefer_colab_gpu": s.get("prefer_colab_gpu", "L4"),
    }


@app.post("/api/settings")
def api_save_settings(payload: dict):
    save_settings_data(payload)
    return api_get_settings()


@app.get("/api/jobs/{job_id}")
def api_get_job(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job inexistent")
        return job


@app.get("/api/gallery")
def api_get_gallery():
    return load_gallery()


@app.delete("/api/gallery/{item_id}")
def api_delete_gallery_item(item_id: str):
    with JOBS_LOCK:
        items = load_gallery()
        keep = []
        for it in items:
            if it.get("id") == item_id:
                p = OUTPUTS_DIR / it.get("filename", "")
                if p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass
            else:
                keep.append(it)
        GALLERY_FILE.write_text(json.dumps(keep, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"deleted": item_id}


# --- GENERATION ENDPOINTS ---

@app.post("/api/generate/image")
async def api_generate_image(
    prompt: str = Form(...),
    engine: str = Form("colab_flux"),  # colab_flux | colab_realvis | gemini_imagen | openai_gpt_image
    camera_key: str = Form("canon_portrait_85mm"),
    lighting_key: str = Form("natural_daylight_5400k"),
    aspect_ratio: str = Form("16:9"),
    enforce_anti_cgi: bool = Form(True),
    upscale_4k: bool = Form(True),
    face_restore: bool = Form(True),
    anchor_gallery_filename: str = Form(""),
    reference_file: Optional[UploadFile] = File(None),
):
    if not prompt.strip():
        raise HTTPException(status_code=400, detail="Scrie o descriere pentru imagine.")

    ref_local_path: Optional[Path] = None
    if reference_file and reference_file.filename:
        ext = Path(reference_file.filename).suffix or ".png"
        ref_local_path = UPLOADS_DIR / f"ref_{uuid.uuid4().hex[:8]}{ext}"
        ref_local_path.write_bytes(await reference_file.read())
    elif anchor_gallery_filename:
        cand = OUTPUTS_DIR / Path(anchor_gallery_filename).name
        if cand.exists():
            ref_local_path = cand

    prompt_pack = build_realistic_image_prompt(prompt, camera_key, lighting_key, enforce_anti_cgi)
    job_id = create_job("image", f"Foto Ultra-Realistă ({engine})")
    settings = load_settings()

    def worker():
        t_start = time.time()
        out_name = f"photo_{int(time.time())}_{uuid.uuid4().hex[:6]}.png"
        out_path = OUTPUTS_DIR / out_name
        colab_cents = 0.0
        gpu_used = "Cloud API"
        api_note = "0 credite API externe (100% inclus în Colab)"

        try:
            append_job_log(job_id, f"Prompt Anti-CGI construit ({prompt_pack['camera_label']}).")
            if engine in ("colab_flux", "colab_realvis"):
                w, h = ASPECT_DIMENSIONS.get(aspect_ratio, (1344, 768))
                uploads = []
                remote_ref = ""
                if ref_local_path:
                    remote_ref = "/content/anchor_ref.png"
                    uploads.append((str(ref_local_path), remote_ref))

                cfg = {
                    "prompt": prompt_pack["final_prompt"],
                    "negative_prompt": prompt_pack["negative_prompt"],
                    "colab_model": "flux" if engine == "colab_flux" else "realvis",
                    "width": w,
                    "height": h,
                    "steps": 4 if engine == "colab_flux" else 30,
                    "upscale_4k": upscale_4k,
                    "face_restore": face_restore,
                    "reference_image_path": remote_ref,
                    "hf_token": settings.get("hf_token", ""),
                    "output_path": "/content/out/photo_4k.png",
                }
                res = execute_colab_job(
                    job_prefix="photo4k",
                    worker_script=WORKERS_DIR / "remote_flux_image.py",
                    job_config=cfg,
                    uploads=uploads,
                    downloads=[("/content/out/photo_4k.png", str(out_path))],
                    prefer_gpu=settings.get("prefer_colab_gpu", "L4"),
                    extra_workers=[WORKERS_DIR / "remote_upscale_4k60.py"],
                    on_line=lambda ln: append_job_log(job_id, ln),
                )
                colab_cents = res["cost_cents"]
                gpu_used = f"Colab {res['gpu_used']}"
            elif engine == "gemini_imagen":
                raw_path = out_path if not upscale_4k else (UPLOADS_DIR / f"raw_{out_name}")
                p_res = generate_gemini_image(
                    api_key=settings.get("gemini_api_key", ""),
                    prompt=prompt_pack["final_prompt"],
                    output_path=raw_path,
                    aspect_ratio=aspect_ratio,
                    model_name=settings.get("gemini_image_model", "imagen-3.0-generate-002"),
                    on_line=lambda ln: append_job_log(job_id, ln),
                )
                api_note = f"{p_res['provider']} (API / Monthly Dev Credits)"
                if upscale_4k:
                    append_job_log(job_id, "Trimitere imagine către Google Colab GPU pentru Upscale Neural 4K + GFPGAN 80/20...")
                    u_res = execute_colab_job(
                        job_prefix="imgup4k",
                        worker_script=WORKERS_DIR / "remote_upscale_4k60.py",
                        job_config={
                            "mode": "image",
                            "input_path": "/content/in_img.png",
                            "output_path": "/content/out/photo_4k.png",
                            "face_restore": face_restore,
                            "target_long_edge": 3840,
                        },
                        uploads=[(str(raw_path), "/content/in_img.png")],
                        downloads=[("/content/out/photo_4k.png", str(out_path))],
                        prefer_gpu="T4",
                        on_line=lambda ln: append_job_log(job_id, ln),
                    )
                    colab_cents = u_res["cost_cents"]
                    gpu_used = f"Gemini + Colab {u_res['gpu_used']} 4K"
            elif engine == "openai_gpt_image":
                raw_path = out_path if not upscale_4k else (UPLOADS_DIR / f"raw_{out_name}")
                refs = [ref_local_path] if ref_local_path else []
                p_res = generate_openai_image(
                    api_key=settings.get("openai_api_key", ""),
                    prompt=prompt_pack["final_prompt"],
                    output_path=raw_path,
                    aspect_ratio=aspect_ratio,
                    reference_images=refs,
                    model_name=settings.get("openai_image_model", "gpt-image-1"),
                    on_line=lambda ln: append_job_log(job_id, ln),
                )
                api_note = f"{p_res['provider']} (1 imagine API)"
                if upscale_4k:
                    append_job_log(job_id, "Masterizare la 4K pe Google Colab GPU (Real-ESRGAN + GFPGAN 80/20)...")
                    u_res = execute_colab_job(
                        job_prefix="imgup4k",
                        worker_script=WORKERS_DIR / "remote_upscale_4k60.py",
                        job_config={
                            "mode": "image",
                            "input_path": "/content/in_img.png",
                            "output_path": "/content/out/photo_4k.png",
                            "face_restore": face_restore,
                            "target_long_edge": 3840,
                        },
                        uploads=[(str(raw_path), "/content/in_img.png")],
                        downloads=[("/content/out/photo_4k.png", str(out_path))],
                        prefer_gpu="T4",
                        on_line=lambda ln: append_job_log(job_id, ln),
                    )
                    colab_cents = u_res["cost_cents"]
                    gpu_used = f"OpenAI + Colab {u_res['gpu_used']} 4K"
            else:
                raise RuntimeError(f"Motor necunoscut: {engine}")

            specs = probe_media_specs(out_path)
            item = {
                "id": uuid.uuid4().hex[:10],
                "kind": "image",
                "filename": out_name,
                "url": f"/outputs/{out_name}",
                "user_prompt": prompt,
                "final_prompt": prompt_pack["final_prompt"],
                "engine": engine,
                "gpu_used": gpu_used,
                "colab_cost_cents": round(colab_cents, 2),
                "api_note": api_note,
                "wall_seconds": round(time.time() - t_start, 1),
                "specs": specs,
                "created_at": time.strftime("%Y-%m-%d %H:%M"),
            }
            prepend_gallery_item(item)
            finish_job(job_id, result=item)
        except Exception as e:
            finish_job(job_id, error=str(e))

    threading.Thread(target=worker, daemon=True).start()
    return {"job_id": job_id}


@app.post("/api/generate/video")
async def api_generate_video(
    prompt: str = Form(...),
    engine: str = Form("colab_ltx"),  # colab_ltx | colab_wan | gemini_veo
    motion_key: str = Form("gentle_dolly_in"),
    camera_key: str = Form("arri_cinema_35mm"),
    lighting_key: str = Form("natural_daylight_5400k"),
    aspect_ratio: str = Form("16:9"),
    enforce_anti_cgi: bool = Form(True),
    master_4k60: bool = Form(True),
    start_gallery_filename: str = Form(""),
    start_image_file: Optional[UploadFile] = File(None),
):
    if not prompt.strip():
        raise HTTPException(status_code=400, detail="Scrie o descriere a scenei și mișcării video.")

    start_local: Optional[Path] = None
    if start_image_file and start_image_file.filename:
        ext = Path(start_image_file.filename).suffix or ".png"
        start_local = UPLOADS_DIR / f"vstart_{uuid.uuid4().hex[:8]}{ext}"
        start_local.write_bytes(await start_image_file.read())
    elif start_gallery_filename:
        cand = OUTPUTS_DIR / Path(start_gallery_filename).name
        if cand.exists():
            start_local = cand

    prompt_pack = build_realistic_video_prompt(prompt, motion_key, camera_key, lighting_key, enforce_anti_cgi)
    job_id = create_job("video", f"Video Cinematic ({engine})")
    settings = load_settings()

    def worker():
        t_start = time.time()
        out_name = f"video_{int(time.time())}_{uuid.uuid4().hex[:6]}.mp4"
        out_path = OUTPUTS_DIR / out_name
        colab_cents = 0.0
        gpu_used = "Cloud API"
        api_note = "0 credite API externe (100% inclus în Colab)"

        try:
            append_job_log(job_id, f"Prompt Video Cinematic pregătit ({prompt_pack['motion_label']}).")
            if engine in ("colab_ltx", "colab_wan"):
                w, h = VIDEO_ASPECT_DIMENSIONS.get(aspect_ratio, (832, 480))
                uploads = []
                remote_start = ""
                if start_local:
                    remote_start = "/content/start_frame.png"
                    uploads.append((str(start_local), remote_start))

                cfg = {
                    "prompt": prompt_pack["final_prompt"],
                    "negative_prompt": prompt_pack["negative_prompt"],
                    "colab_video_model": "ltx" if engine == "colab_ltx" else "wan",
                    "width": w,
                    "height": h,
                    "num_frames": 97,
                    "steps": 32,
                    "start_image_path": remote_start,
                    "master_4k60": master_4k60,
                    "output_path": "/content/out/video_master.mp4",
                }
                res = execute_colab_job(
                    job_prefix="vid4k60",
                    worker_script=WORKERS_DIR / "remote_wan_video.py",
                    job_config=cfg,
                    uploads=uploads,
                    downloads=[("/content/out/video_master.mp4", str(out_path))],
                    prefer_gpu=settings.get("prefer_colab_gpu", "L4"),
                    extra_workers=[WORKERS_DIR / "remote_upscale_4k60.py"],
                    on_line=lambda ln: append_job_log(job_id, ln),
                )
                colab_cents = res["cost_cents"]
                gpu_used = f"Colab {res['gpu_used']}"
            elif engine == "gemini_veo":
                raw_mp4 = out_path if not master_4k60 else (UPLOADS_DIR / f"raw_{out_name}")
                v_res = generate_gemini_veo_video(
                    api_key=settings.get("gemini_api_key", ""),
                    prompt=prompt_pack["final_prompt"],
                    output_path=raw_mp4,
                    aspect_ratio=aspect_ratio,
                    start_image_path=start_local,
                    model_name=settings.get("gemini_video_model", "veo-2.0-generate-001"),
                    on_line=lambda ln: append_job_log(job_id, ln),
                )
                api_note = f"{v_res['provider']} (API / Monthly Dev Credits)"
                if master_4k60:
                    append_job_log(job_id, "Trimitere clip Veo pe Google Colab GPU pentru interpolare PyTorch RAFT 60fps & Upscale 4K...")
                    u_res = execute_colab_job(
                        job_prefix="veo4k60",
                        worker_script=WORKERS_DIR / "remote_upscale_4k60.py",
                        job_config={
                            "mode": "video",
                            "input_path": "/content/in_video.mp4",
                            "output_path": "/content/out/master_4k60.mp4",
                            "neural_restore": False,
                            "face_restore": False,
                            "target_fps": 60,
                        },
                        uploads=[(str(raw_mp4), "/content/in_video.mp4")],
                        downloads=[("/content/out/master_4k60.mp4", str(out_path))],
                        prefer_gpu=settings.get("prefer_colab_gpu", "L4"),
                        on_line=lambda ln: append_job_log(job_id, ln),
                    )
                    colab_cents = u_res["cost_cents"]
                    gpu_used = f"Gemini Veo + Colab {u_res['gpu_used']} 4K60"
            else:
                raise RuntimeError(f"Motor video necunoscut: {engine}")

            specs = probe_media_specs(out_path)
            item = {
                "id": uuid.uuid4().hex[:10],
                "kind": "video",
                "filename": out_name,
                "url": f"/outputs/{out_name}",
                "user_prompt": prompt,
                "final_prompt": prompt_pack["final_prompt"],
                "engine": engine,
                "gpu_used": gpu_used,
                "colab_cost_cents": round(colab_cents, 2),
                "api_note": api_note,
                "wall_seconds": round(time.time() - t_start, 1),
                "specs": specs,
                "created_at": time.strftime("%Y-%m-%d %H:%M"),
            }
            prepend_gallery_item(item)
            finish_job(job_id, result=item)
        except Exception as e:
            finish_job(job_id, error=str(e))

    threading.Thread(target=worker, daemon=True).start()
    return {"job_id": job_id}


@app.post("/api/upscale")
async def api_upscale_media(
    neural_restore: bool = Form(True),
    face_restore: bool = Form(True),
    build_comparison: bool = Form(True),
    gallery_filename: str = Form(""),
    media_file: Optional[UploadFile] = File(None),
):
    in_local: Optional[Path] = None
    orig_label = ""
    if media_file and media_file.filename:
        ext = Path(media_file.filename).suffix.lower() or ".mp4"
        orig_label = media_file.filename
        in_local = UPLOADS_DIR / f"up_in_{uuid.uuid4().hex[:8]}{ext}"
        in_local.write_bytes(await media_file.read())
    elif gallery_filename:
        cand = OUTPUTS_DIR / Path(gallery_filename).name
        if cand.exists():
            in_local = cand
            orig_label = cand.name

    if not in_local or not in_local.exists():
        raise HTTPException(status_code=400, detail="Încarcă un fișier video/imagine sau alege unul din Galerie.")

    is_image = in_local.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
    job_id = create_job("upscale", f"Masterizare Neurală 4K {'Foto' if is_image else '60fps Video'} ({orig_label})")
    settings = load_settings()

    def worker():
        t_start = time.time()
        try:
            if is_image:
                out_name = f"restored4k_{int(time.time())}_{uuid.uuid4().hex[:5]}.png"
                out_path = OUTPUTS_DIR / out_name
                res = execute_colab_job(
                    job_prefix="restoreimg",
                    worker_script=WORKERS_DIR / "remote_upscale_4k60.py",
                    job_config={
                        "mode": "image",
                        "input_path": f"/content/input{in_local.suffix.lower()}",
                        "output_path": "/content/out/restored_4k.png",
                        "face_restore": face_restore,
                        "target_long_edge": 3840,
                    },
                    uploads=[(str(in_local), f"/content/input{in_local.suffix.lower()}")],
                    downloads=[("/content/out/restored_4k.png", str(out_path))],
                    prefer_gpu="T4",
                    on_line=lambda ln: append_job_log(job_id, ln),
                )
                comp_url = None
                kind = "image"
            else:
                out_name = f"restored4k60_{int(time.time())}_{uuid.uuid4().hex[:5]}.mp4"
                out_path = OUTPUTS_DIR / out_name
                comp_name = f"compare_{out_name}"
                comp_path = OUTPUTS_DIR / comp_name
                downloads = [("/content/out/restored_4k60.mp4", str(out_path))]
                if build_comparison:
                    downloads.append(("/content/out/before_after_comparison.mp4", str(comp_path)))

                res = execute_colab_job(
                    job_prefix="demo1up",
                    worker_script=WORKERS_DIR / "remote_upscale_4k60.py",
                    job_config={
                        "mode": "video",
                        "input_path": f"/content/input{in_local.suffix.lower()}",
                        "output_path": "/content/out/restored_4k60.mp4",
                        "comparison_path": "/content/out/before_after_comparison.mp4",
                        "neural_restore": neural_restore,
                        "face_restore": face_restore,
                        "build_comparison": build_comparison,
                        "target_fps": 60,
                    },
                    uploads=[(str(in_local), f"/content/input{in_local.suffix.lower()}")],
                    downloads=downloads,
                    prefer_gpu=settings.get("prefer_colab_gpu", "L4"),
                    on_line=lambda ln: append_job_log(job_id, ln),
                )
                comp_url = f"/outputs/{comp_name}" if (build_comparison and comp_path.exists()) else None
                kind = "video"

            specs = probe_media_specs(out_path)
            item = {
                "id": uuid.uuid4().hex[:10],
                "kind": kind,
                "filename": out_name,
                "url": f"/outputs/{out_name}",
                "comparison_url": comp_url,
                "user_prompt": f"Masterizare 4K {'Foto' if is_image else '60fps Video'} din {orig_label}",
                "final_prompt": f"Real-ESRGAN x4plus={neural_restore} | GFPGAN 80/20={face_restore} | PyTorch RAFT 60fps",
                "engine": "colab_4k60_restore",
                "gpu_used": f"Colab {res['gpu_used']}",
                "colab_cost_cents": res["cost_cents"],
                "api_note": "0 credite API externe (100% inclus în Colab)",
                "wall_seconds": round(time.time() - t_start, 1),
                "specs": specs,
                "created_at": time.strftime("%Y-%m-%d %H:%M"),
            }
            prepend_gallery_item(item)
            finish_job(job_id, result=item)
        except Exception as e:
            finish_job(job_id, error=str(e))

    threading.Thread(target=worker, daemon=True).start()
    return {"job_id": job_id}


app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")


@app.get("/")
def serve_index():
    return FileResponse(
        str(STATIC_DIR / "index.html"),
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
