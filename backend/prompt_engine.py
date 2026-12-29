"""
Anti-CGI Realism Contract Prompt Engine.
Transforms concise ideas (in Romanian or English) into optically grounded, physically authentic
camera + lighting + surface micro-texture prompts inspired by Google Colab Offload Kit v2 (Demo 6B).
"""
from typing import Dict

CAMERA_PRESETS: Dict[str, dict] = {
    "canon_portrait_85mm": {
        "label": "Portret Editorial (Canon EOS R5 + 85mm f/1.4L)",
        "optics": (
            "Shot on full-frame Canon EOS R5 with RF 85mm f/1.4L USM prime lens at f/2.0, "
            "ISO 160, 1/320s shutter, natural shallow depth of field with authentic optical bokeh, "
            "tack-sharp focus on eyes and eyelashes"
        ),
        "textures": (
            "visible natural skin pores, subtle vellus peach-fuzz hair, authentic skin micro-imperfections, "
            "real moisture catchlights in the iris, natural hair strand separation, real fabric weave"
        ),
    },
    "arri_cinema_35mm": {
        "label": "Film Cinematic (ARRI Alexa 35 + Cooke Anamorphic 40mm)",
        "optics": (
            "Captured on ARRI Alexa 35 cinema camera with Cooke Anamorphic/i 40mm T2.3 prime lens, "
            "180-degree shutter angle, 17-stop ARRI LogC4 dynamic range graded to Kodak 2383 theatrical print, "
            "organic optical roll-off"
        ),
        "textures": (
            "fine organic 35mm sensor grain, tactile real-world materials, authentic atmospheric depth, "
            "physically accurate reflections and micro-scratches on metal/glass/skin"
        ),
    },
    "canon_arch_24mm_tse": {
        "label": "Arhitectură & Interior (Canon EOS R5 + 24mm TS-E Tilt-Shift)",
        "optics": (
            "Shot on Canon EOS R5 with Canon TS-E 24mm f/3.5L II tilt-shift architectural lens at f/8, "
            "perfectly plumb vertical lines, zero barrel distortion, crisp edge-to-edge clarity"
        ),
        "textures": (
            "tactile natural white oak wood pores, honed travertine stone pits, brushed stainless steel grain, "
            "authentic linen upholstery weave, physically true glass reflections"
        ),
    },
    "macro_product_100mm": {
        "label": "Produs & Macro Comercial (Hasselblad X2D + 90mm Macro)",
        "optics": (
            "Medium-format commercial photograph on Hasselblad X2D 100C with XCD 90mm f/2.5V lens at f/5.6, "
            "16-bit color depth, razor-sharp focal plane, studio editorial framing"
        ),
        "textures": (
            "microscopic surface detail, machined knurled metal grain, tactile condensation droplets, "
            "natural paper/leather fiber texture, accurate caustic light refraction"
        ),
    },
    "sony_documentary_35mm": {
        "label": "Realism Stradal / Candid (Leica SL3 + Summilux 35mm f/1.4)",
        "optics": (
            "Unstaged candid documentary photograph on Leica SL3 with APO-Summilux-SL 35mm f/1.4 ASPH, "
            "natural handheld photojournalism framing, true-to-life perspective"
        ),
        "textures": (
            "raw unretouched human skin texture, real street dust, weathered concrete and asphalt micro-detail, "
            "natural clothing creases, subtle sensor grain"
        ),
    },
}

LIGHTING_PRESETS: Dict[str, dict] = {
    "natural_daylight_5400k": {
        "label": "Lumină Naturală Neutră (5400K Daylight)",
        "spec": (
            "neutral 5200K to 5600K natural daylight through large window / open sky, "
            "soft realistic shadow falloff, zero artificial color cast"
        ),
    },
    "studio_softbox": {
        "label": "Studio Comercial Softbox (3-Point Profoto)",
        "spec": (
            "authentic Profoto octagonal softbox key light at 45 degrees with subtle negative fill "
            "and gentle hair/rim separation light, balanced neutral 5500K studio exposure"
        ),
    },
    "overcast_editorial": {
        "label": "Cer Înnorat Difuz (Overcast Editorial)",
        "spec": (
            "crisp overcast sky acting as a giant natural diffuser, wrapped soft shadows, "
            "rich midtone contrast, zero harsh specular blowouts"
        ),
    },
    "cinema_practical_night": {
        "label": "Cinema Nocturn / Lumini Practice Reale",
        "spec": (
            "motivated practical tungsten 3200K lamps mixed with subtle cool moonlight ambient fill, "
            "authentic inverse-square light falloff, deep clean shadows without crushed blacks"
        ),
    },
}

MOTION_PRESETS: Dict[str, dict] = {
    "gentle_dolly_in": {
        "label": "Dolly-In Lent Cinematic",
        "spec": (
            "Slow, physically stabilized slider dolly-in camera movement at constant speed, "
            "natural 3D foreground/background parallax, subtle breathing and micro-movement, "
            "zero morphing geometry"
        ),
    },
    "parallax_pan": {
        "label": "Panoramare Laterală cu Paralaxă",
        "spec": (
            "Smooth fluid-head tripod lateral pan/truck movement revealing spatial depth, "
            "locked exposure and consistent focal plane, realistic light shimmer, zero warped lines"
        ),
    },
    "handheld_organic": {
        "label": "Handheld Organic (Documentar / Portret Live)",
        "spec": (
            "Subtle organic cinema handheld micro-sway, natural human eye blinks, micro facial expressions, "
            "slight breeze in hair and fabric, physically coherent motion"
        ),
    },
    "orbit_hero_product": {
        "label": "Orbitare 3/4 Produs / Arhitectură",
        "spec": (
            "Precision motorized motion-control 3/4 arc orbit around the subject, "
            "authentic shifting specular reflections across real surfaces, zero shape drift"
        ),
    },
}

ANTI_CGI_CONTRACT_SUFFIX = (
    "Raw unretouched editorial photograph. Subtle real camera sensor grain. "
    "ZERO plastic AI skin smoothing, ZERO golden-hour orange wash, ZERO fake HDR halos, "
    "ZERO synthetic CGI gloss, ZERO 3D render look, ZERO watermarks."
)

ANTI_CGI_NEGATIVE_PROMPT = (
    "cgi, 3d render, unreal engine, octane render, cartoon, anime, illustration, painting, "
    "plastic skin, airbrushed skin, wax figure, doll, oversaturated, golden hour orange filter, "
    "hdr halo, bloom, blurry, lowres, deformed hands, extra fingers, bad anatomy, morphed face, "
    "watermark, text, logo, artificial gloss"
)

ASPECT_DIMENSIONS: Dict[str, tuple[int, int]] = {
    "16:9": (1344, 768),
    "9:16": (768, 1344),
    "1:1": (1024, 1024),
    "4:5": (896, 1120),
    "3:2": (1216, 832),
}

VIDEO_ASPECT_DIMENSIONS: Dict[str, tuple[int, int]] = {
    "16:9": (832, 480),
    "9:16": (480, 832),
    "1:1": (640, 640),
}


def build_realistic_image_prompt(
    user_prompt: str,
    camera_key: str = "canon_portrait_85mm",
    lighting_key: str = "natural_daylight_5400k",
    enforce_anti_cgi: bool = True,
) -> dict:
    cam = CAMERA_PRESETS.get(camera_key, CAMERA_PRESETS["canon_portrait_85mm"])
    light = LIGHTING_PRESETS.get(lighting_key, LIGHTING_PRESETS["natural_daylight_5400k"])
    clean_subject = user_prompt.strip().rstrip(".")

    if not enforce_anti_cgi:
        return {
            "final_prompt": clean_subject,
            "negative_prompt": ANTI_CGI_NEGATIVE_PROMPT,
            "camera_label": cam["label"],
            "lighting_label": light["label"],
        }

    parts = [
        f"{clean_subject}.",
        f"{cam['optics']}.",
        f"Lighting: {light['spec']}.",
        f"Surface & micro-detail: {cam['textures']}.",
        ANTI_CGI_CONTRACT_SUFFIX,
    ]
    return {
        "final_prompt": " ".join(parts),
        "negative_prompt": ANTI_CGI_NEGATIVE_PROMPT,
        "camera_label": cam["label"],
        "lighting_label": light["label"],
    }


def build_realistic_video_prompt(
    user_prompt: str,
    motion_key: str = "gentle_dolly_in",
    camera_key: str = "arri_cinema_35mm",
    lighting_key: str = "natural_daylight_5400k",
    enforce_anti_cgi: bool = True,
) -> dict:
    mot = MOTION_PRESETS.get(motion_key, MOTION_PRESETS["gentle_dolly_in"])
    cam = CAMERA_PRESETS.get(camera_key, CAMERA_PRESETS["arri_cinema_35mm"])
    light = LIGHTING_PRESETS.get(lighting_key, LIGHTING_PRESETS["natural_daylight_5400k"])
    clean_subject = user_prompt.strip().rstrip(".")

    if not enforce_anti_cgi:
        return {
            "final_prompt": f"{clean_subject}. {mot['spec']}.",
            "negative_prompt": ANTI_CGI_NEGATIVE_PROMPT,
            "motion_label": mot["label"],
        }

    parts = [
        f"{clean_subject}.",
        f"Camera motion: {mot['spec']}.",
        f"{cam['optics']}.",
        f"Lighting: {light['spec']}.",
        "Physically grounded real-world motion, consistent geometry, natural textures, subtle film grain, zero CGI morphing.",
    ]
    return {
        "final_prompt": " ".join(parts),
        "negative_prompt": ANTI_CGI_NEGATIVE_PROMPT,
        "motion_label": mot["label"],
    }
