"""
Hybrid Cloud API Providers (Optional Paid / Monthly Dev Credit Engines):
1. Google Gemini API (Imagen 3 / Gemini Native Image & Veo 2 Video) - works directly with the $10-$100/mo free Google AI Pro/Ultra developer credits!
2. OpenAI Image API (`gpt-image-1` / `gpt-image-2.6-sunburst`, enforcing the Kit's Sunburst rule: NEVER send `input_fidelity`, and supports Anchor Consistency Lock with multiple reference images!).
"""
import base64
import os
import time
from pathlib import Path
from typing import Callable, List, Optional

import httpx


def generate_gemini_image(
    api_key: str,
    prompt: str,
    output_path: Path,
    aspect_ratio: str = "16:9",
    model_name: str = "imagen-3.0-generate-002",
    on_line: Optional[Callable[[str], None]] = None,
) -> dict:
    if not api_key:
        raise RuntimeError("Lipsește cheia Gemini API! Adaug-o în panoul Setări API sau folosește motorul Google Colab GPU.")

    os.makedirs(output_path.parent, exist_ok=True)
    if on_line:
        on_line(f"[Gemini API] Generare imagine fotorealistă cu {model_name} ({aspect_ratio})...")

    with httpx.Client(timeout=120.0) as client:
        # Try Imagen 3 predict endpoint first
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:predict"
        resp = client.post(
            url,
            params={"key": api_key},
            json={
                "instances": [{"prompt": prompt}],
                "parameters": {
                    "sampleCount": 1,
                    "aspectRatio": aspect_ratio if aspect_ratio in ("16:9", "9:16", "1:1", "4:3", "3:4") else "16:9",
                    "personGeneration": "allow_adult",
                },
            },
        )

        if resp.status_code == 200:
            data = resp.json()
            preds = data.get("predictions", [])
            if preds and "bytesBase64Encoded" in preds[0]:
                img_bytes = base64.b64decode(preds[0]["bytesBase64Encoded"])
                output_path.write_bytes(img_bytes)
                return {"provider": f"Gemini ({model_name})", "api_billed": True}

        # Fallback to Gemini 2.0/2.5 Flash Image Generation endpoint if Imagen model slug differs on account
        fallback_model = "gemini-2.0-flash-exp-image-generation"
        if on_line:
            on_line(f"[Gemini API] Comutare pe {fallback_model}...")
        url2 = f"https://generativelanguage.googleapis.com/v1beta/models/{fallback_model}:generateContent"
        resp2 = client.post(
            url2,
            params={"key": api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
            },
        )
        if resp2.status_code != 200:
            raise RuntimeError(f"Eroare Gemini Image API ({resp.status_code} / {resp2.status_code}): {resp2.text[:400]}")

        parts = resp2.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
        for part in parts:
            inline = part.get("inlineData")
            if inline and inline.get("data"):
                output_path.write_bytes(base64.b64decode(inline["data"]))
                return {"provider": f"Gemini ({fallback_model})", "api_billed": True}

        raise RuntimeError("Gemini API nu a returnat date de imagine în răspuns.")


def generate_openai_image(
    api_key: str,
    prompt: str,
    output_path: Path,
    aspect_ratio: str = "16:9",
    reference_images: Optional[List[Path]] = None,
    model_name: str = "gpt-image-1",
    on_line: Optional[Callable[[str], None]] = None,
) -> dict:
    """
    OpenAI Hyper-Photoreal Image Generation & Anchor-Locked Edits.
    Follows Colab Offload Kit v2 Demo 6B rule: NEVER send `input_fidelity` on `gpt-image-2.6-sunburst`.
    """
    if not api_key:
        raise RuntimeError("Lipsește cheia OpenAI API! Adaug-o în Setări API sau folosește Google Colab GPU.")

    size_map = {
        "16:9": "1536x1024",
        "3:2": "1536x1024",
        "9:16": "1024x1536",
        "4:5": "1024x1536",
        "1:1": "1024x1024",
    }
    size = size_map.get(aspect_ratio, "1536x1024")
    os.makedirs(output_path.parent, exist_ok=True)
    headers = {"Authorization": f"Bearer {api_key}"}

    refs = [p for p in (reference_images or []) if p and p.exists()]
    with httpx.Client(timeout=180.0) as client:
        if refs:
            if on_line:
                on_line(f"[OpenAI API] Editare fotorealistă cu Anchor Reference Lock ({len(refs)} referințe, {model_name})...")
            files = [("image[]", (p.name, p.read_bytes(), "image/png")) for p in refs]
            # Notice: strictly no `input_fidelity` parameter so Sunburst never throws HTTP 400!
            form_data = {
                "model": model_name,
                "prompt": prompt,
                "size": size,
                "quality": "high",
                "n": "1",
            }
            resp = client.post(
                "https://api.openai.com/v1/images/edits",
                headers=headers,
                data=form_data,
                files=files,
            )
        else:
            if on_line:
                on_line(f"[OpenAI API] Generare fotografie {size} high-quality cu {model_name}...")
            payload = {
                "model": model_name,
                "prompt": prompt,
                "size": size,
                "quality": "high",
                "n": 1,
            }
            resp = client.post(
                "https://api.openai.com/v1/images/generations",
                headers=headers,
                json=payload,
            )

        if resp.status_code != 200:
            raise RuntimeError(f"Eroare OpenAI Image API ({resp.status_code}): {resp.text[:450]}")

        item = resp.json()["data"][0]
        if "b64_json" in item:
            output_path.write_bytes(base64.b64decode(item["b64_json"]))
        elif "url" in item:
            dl = client.get(item["url"])
            dl.raise_for_status()
            output_path.write_bytes(dl.content)
        else:
            raise RuntimeError("OpenAI API nu a returnat b64_json sau URL.")

    return {"provider": f"OpenAI ({model_name})", "api_billed": True}


def generate_gemini_veo_video(
    api_key: str,
    prompt: str,
    output_path: Path,
    aspect_ratio: str = "16:9",
    start_image_path: Optional[Path] = None,
    model_name: str = "veo-2.0-generate-001",
    on_line: Optional[Callable[[str], None]] = None,
) -> dict:
    """Google Veo 2 Cinematic Video Generation via Gemini API long-running operation."""
    if not api_key:
        raise RuntimeError("Lipsește cheia Gemini API! Adaug-o în Setări API sau selectează motorul Google Colab GPU.")

    os.makedirs(output_path.parent, exist_ok=True)
    instance: dict = {"prompt": prompt}
    if start_image_path and start_image_path.exists():
        b64 = base64.b64encode(start_image_path.read_bytes()).decode("ascii")
        mime = "image/png" if start_image_path.suffix.lower() == ".png" else "image/jpeg"
        instance["image"] = {"bytesBase64Encoded": b64, "mimeType": mime}

    ar = "9:16" if aspect_ratio == "9:16" else "16:9"
    if on_line:
        on_line(f"[Gemini Veo] Trimitere job cinematic către {model_name} ({ar})...")

    base_url = "https://generativelanguage.googleapis.com/v1beta"
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            f"{base_url}/models/{model_name}:predictLongRunning",
            params={"key": api_key},
            json={
                "instances": [instance],
                "parameters": {
                    "aspectRatio": ar,
                    "personGeneration": "allow_adult",
                },
            },
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Eroare lansare Gemini Veo ({resp.status_code}): {resp.text[:450]}")

        op_name = resp.json().get("name")
        if not op_name:
            raise RuntimeError(f"Răspuns neașteptat Veo: {resp.text[:300]}")

        for poll_idx in range(90):
            time.sleep(5)
            poll = client.get(f"{base_url}/{op_name}", params={"key": api_key})
            if poll.status_code != 200:
                continue
            pdata = poll.json()
            if on_line and poll_idx % 3 == 0:
                on_line(f"[Gemini Veo] Randare în cloud în curs ({(poll_idx + 1) * 5}s)...")
            if pdata.get("done"):
                if "error" in pdata:
                    raise RuntimeError(f"Veo eroare operare: {pdata['error']}")
                samples = (
                    pdata.get("response", {})
                    .get("generateVideoResponse", {})
                    .get("generatedSamples", [])
                )
                if not samples:
                    raise RuntimeError(f"Veo finalizat dar fără sample video: {pdata}")
                uri = samples[0].get("video", {}).get("uri")
                if not uri:
                    raise RuntimeError("Lipsește URI-ul video din răspunsul Veo.")
                sep = "&" if "?" in uri else "?"
                dl = client.get(f"{uri}{sep}key={api_key}", follow_redirects=True)
                dl.raise_for_status()
                output_path.write_bytes(dl.content)
                return {"provider": f"Gemini Veo ({model_name})", "api_billed": True}

    raise RuntimeError("Timeout la așteptarea randării Gemini Veo.")
