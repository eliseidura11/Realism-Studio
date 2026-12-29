"""
Google Colab Cloud GPU Manager (Offload Kit v2 Guardrails + Direct Web OAuth2 Flow):
1. Non-blocking Web OAuth2: Generates official Google OAuth URL (`sdk.cloud.google.com/applicationdefaultauthcode.html`),
   persists PKCE `code_verifier`, exchanges pasted authorization code, and stores credentials cleanly in
   `storage/google_oauth_token.json` (used via `--auth adc` + `GOOGLE_APPLICATION_CREDENTIALS`, zero macOS Keychain hangs!).
2. Concurrency Slot-Lock: max 2 concurrent Colab GPUs (`colab_slot_lock.py`).
3. Isolated per-job state file (`--config /tmp/colab_<job_id>.json`).
4. L4 -> T4 Resilience + strict `try/finally` calling `colab stop -s <session>` (Zero Idle Burn).
"""
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.parse
import uuid
from importlib import resources
from pathlib import Path
from typing import Callable, List, Optional

import httpx

STUDIO_ROOT = Path(__file__).resolve().parent.parent
COLAB_BIN = STUDIO_ROOT / ".venv" / "bin" / "colab"
WORKERS_DIR = STUDIO_ROOT / "colab_workers"
STORAGE_DIR = STUDIO_ROOT / "storage"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

OAUTH_TOKEN_FILE = STORAGE_DIR / "google_oauth_token.json"
PENDING_OAUTH_FILE = STORAGE_DIR / "pending_oauth.json"

CU_RATES_PER_HR = {
    "L4": 2.33,
    "T4": 1.24,
    "A100": 6.80,
    "H100": 11.50,
}
USD_PER_CU = 9.99 / 100.0  # $9.99 per 100 Compute Units


def _load_colab_client_config() -> dict:
    user_cfg = Path.home() / ".colab-cli-oauth-config.json"
    if user_cfg.exists():
        return json.loads(user_cfg.read_text(encoding="utf-8"))
    cfg_res = resources.files("colab_cli").joinpath("oauth_config.json")
    return json.loads(cfg_res.read_text(encoding="utf-8"))


def start_web_oauth() -> dict:
    """Generates official Google OAuth2 consent URL + saves PKCE code_verifier locally."""
    from colab_cli.auth import PUBLIC_SCOPES, REMOTE_REDIRECT_URI
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_config = _load_colab_client_config()
    flow = InstalledAppFlow.from_client_config(client_config, PUBLIC_SCOPES)
    flow.redirect_uri = REMOTE_REDIRECT_URI
    auth_url, oauth_state = flow.authorization_url(
        prompt="consent",
        token_usage="remote",
        access_type="offline",
    )
    PENDING_OAUTH_FILE.write_text(
        json.dumps(
            {
                "state": oauth_state,
                "code_verifier": getattr(flow, "code_verifier", None),
                "created_at": time.time(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"auth_url": auth_url}


def _extract_auth_code(raw_input: str) -> str:
    val = raw_input.strip()
    if val.startswith("http://") or val.startswith("https://"):
        parsed = urllib.parse.urlparse(val)
        qs = urllib.parse.parse_qs(parsed.query)
        if "code" in qs and qs["code"]:
            return qs["code"][0].strip()
    return val


def complete_web_oauth(raw_code: str) -> dict:
    """Exchanges Google authorization code for refreshable OAuth token and stores ADC file."""
    from colab_cli.auth import PUBLIC_SCOPES, REMOTE_REDIRECT_URI
    from google_auth_oauthlib.flow import InstalledAppFlow

    code = _extract_auth_code(raw_code)
    if not code:
        raise ValueError("Introdu codul de autorizare afișat de Google.")

    client_config = _load_colab_client_config()
    flow = InstalledAppFlow.from_client_config(client_config, PUBLIC_SCOPES)
    flow.redirect_uri = REMOTE_REDIRECT_URI

    if PENDING_OAUTH_FILE.exists():
        try:
            pending = json.loads(PENDING_OAUTH_FILE.read_text(encoding="utf-8"))
            if pending.get("code_verifier"):
                flow.code_verifier = pending["code_verifier"]
        except Exception:
            pass

    flow.oauth2session.scope = None
    token_resp = flow.fetch_token(code=code)
    flow.oauth2session.scope = token_resp.get("scope")
    creds = flow.credentials

    # Fetch user's email address cleanly so UI displays which account is connected
    email = ""
    try:
        r = httpx.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=8.0,
        )
        if r.status_code == 200:
            email = r.json().get("email", "")
    except Exception:
        pass

    installed_info = client_config.get("installed") or client_config.get("web") or {}
    adc_payload = {
        "type": "authorized_user",
        "client_id": creds.client_id or installed_info.get("client_id", ""),
        "client_secret": creds.client_secret or installed_info.get("client_secret", ""),
        "refresh_token": creds.refresh_token,
        "token": creds.token,
        "token_uri": creds.token_uri or "https://oauth2.googleapis.com/token",
        "email": email,
    }

    fd = os.open(str(OAUTH_TOKEN_FILE), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(adc_payload, f, indent=2)

    try:
        PENDING_OAUTH_FILE.unlink(missing_ok=True)
    except Exception:
        pass

    return check_colab_status()


def logout_colab() -> dict:
    try:
        OAUTH_TOKEN_FILE.unlink(missing_ok=True)
        PENDING_OAUTH_FILE.unlink(missing_ok=True)
    except Exception:
        pass
    return {"authenticated": False, "installed": COLAB_BIN.exists()}


def _run_colab_cmd(
    args: List[str],
    config_path: Optional[str] = None,
    timeout: int = 120,
    on_line: Optional[Callable[[str], None]] = None,
) -> tuple[int, str]:
    cmd = [str(COLAB_BIN)]
    if OAUTH_TOKEN_FILE.exists():
        cmd += ["--auth", "adc"]
    if config_path:
        cmd += ["--config", config_path]
    cmd += args

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    if OAUTH_TOKEN_FILE.exists():
        env["GOOGLE_APPLICATION_CREDENTIALS"] = str(OAUTH_TOKEN_FILE)

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    lines: List[str] = []
    start = time.time()
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            clean = line.rstrip("\n")
            lines.append(clean)
            if on_line and clean.strip():
                on_line(clean)
            if timeout > 0 and (time.time() - start) > timeout:
                proc.kill()
                lines.append(f"[colab-manager] Timeout după {timeout}s")
                break
        rc = proc.wait(timeout=15)
    except Exception as e:
        proc.kill()
        lines.append(f"[colab-manager] Eroare proces: {e}")
        rc = 1

    return rc, "\n".join(lines)


def check_colab_status() -> dict:
    """Fast, zero-hang status check using stored OAuth credentials directly."""
    if not COLAB_BIN.exists():
        return {
            "installed": False,
            "authenticated": False,
            "error": "google-colab-cli nu este instalat în .venv",
        }

    if not OAUTH_TOKEN_FILE.exists():
        return {
            "installed": True,
            "authenticated": False,
            "needs_oauth": True,
        }

    saved_email = ""
    try:
        saved_data = json.loads(OAUTH_TOKEN_FILE.read_text(encoding="utf-8"))
        saved_email = saved_data.get("email", "")
        if not saved_data.get("refresh_token"):
            return {"installed": True, "authenticated": False, "needs_oauth": True}
    except Exception:
        return {"installed": True, "authenticated": False, "needs_oauth": True}

    # Query Colab consumption & active assignments directly via colab_cli Client (takes ~0.3s, no subprocess overhead!)
    try:
        from colab_cli.client import Client, Prod
        from google.auth.transport.requests import AuthorizedSession, Request
        from google.oauth2.credentials import Credentials

        creds = Credentials(
            token=saved_data.get("token"),
            refresh_token=saved_data.get("refresh_token"),
            token_uri=saved_data.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=saved_data.get("client_id"),
            client_secret=saved_data.get("client_secret"),
        )
        if not creds.valid and creds.refresh_token:
            creds.refresh(Request())
            saved_data["token"] = creds.token
            OAUTH_TOKEN_FILE.write_text(json.dumps(saved_data, indent=2), encoding="utf-8")

        session = AuthorizedSession(creds)
        client = Client(Prod(), session, use_public_api=True)
        info = client.get_consumption_user_info()
        balance_cu = float(info.paid_compute_units_balance)
        rate_cu_hr = float(info.consumption_rate_hourly)
        active_count = int(info.assignments_count)

        return {
            "installed": True,
            "authenticated": True,
            "email": saved_email,
            "balance_cu": round(balance_cu, 2),
            "balance_usd": round(balance_cu * USD_PER_CU, 2),
            "burn_rate_cu_hr": round(rate_cu_hr, 2),
            "burn_rate_cents_hr": round(rate_cu_hr * USD_PER_CU * 100, 2),
            "active_assignments": active_count,
            "est_l4_hours": round(balance_cu / CU_RATES_PER_HR["L4"], 1) if balance_cu > 0 else 0.0,
            "est_t4_hours": round(balance_cu / CU_RATES_PER_HR["T4"], 1) if balance_cu > 0 else 0.0,
        }
    except Exception as e:
        # Fallback to CLI `colab --auth adc usage` if direct client call encounters API mode difference
        rc_u, out_u = _run_colab_cmd(["usage"], timeout=10)
        if rc_u != 0:
            return {
                "installed": True,
                "authenticated": False,
                "needs_oauth": True,
                "error": f"Sesiune expirată sau neautorizată: {e}",
            }
        bal_m = re.search(r"Current balance:\s*([\d.]+)", out_u)
        rate_m = re.search(r"Usage rate:\s*([\d.]+)", out_u)
        act_m = re.search(r"Active assignments:\s*(\d+)", out_u)
        balance_cu = float(bal_m.group(1)) if bal_m else 0.0
        rate_cu_hr = float(rate_m.group(1)) if rate_m else 0.0
        active_count = int(act_m.group(1)) if act_m else 0
        return {
            "installed": True,
            "authenticated": True,
            "email": saved_email,
            "balance_cu": round(balance_cu, 2),
            "balance_usd": round(balance_cu * USD_PER_CU, 2),
            "burn_rate_cu_hr": round(rate_cu_hr, 2),
            "active_assignments": active_count,
            "est_l4_hours": round(balance_cu / CU_RATES_PER_HR["L4"], 1) if balance_cu > 0 else 0.0,
            "est_t4_hours": round(balance_cu / CU_RATES_PER_HR["T4"], 1) if balance_cu > 0 else 0.0,
        }


def stop_all_active_gpus(on_line: Optional[Callable[[str], None]] = None) -> dict:
    """Emergency & post-job Kill Switch: stops all local AND orphaned server-side Colab GPU assignments."""
    _, out_s = _run_colab_cmd(["sessions"], timeout=20, on_line=on_line)
    stopped = []

    _run_colab_cmd(["stop", "--all"], timeout=30, on_line=on_line)

    _, out_after = _run_colab_cmd(["sessions"], timeout=20)
    for ln in out_after.splitlines():
        m = re.match(r"^\[([^\]]+)\]\s+(\S+)\s+\|\s+Hardware:", ln.strip())
        if m:
            name, endpoint = m.group(1), m.group(2)
            target = endpoint if name == "?" else name
            _run_colab_cmd(["stop", "-s", target], timeout=25, on_line=on_line)
            stopped.append(target)

    status = check_colab_status()
    return {
        "stopped_endpoints": stopped,
        "active_assignments": status.get("active_assignments", 0),
        "raw_sessions": out_s,
    }


def run_gpu_benchmark(on_line: Optional[Callable[[str], None]] = None) -> dict:
    """5-second live Google Colab GPU verification + automatic shutdown (`try/finally`)."""
    if not OAUTH_TOKEN_FILE.exists():
        raise RuntimeError("Conectează mai întâi contul tău Google apăsând „Conectează Google”.")

    import sys
    sys.path.insert(0, str(WORKERS_DIR))
    from colab_slot_lock import acquire_gpu_slot

    tag = uuid.uuid4().hex[:8]
    sess_name = f"verify-{tag}"
    cfg_path = f"/tmp/colab_{sess_name}.json"
    t0 = time.time()
    chosen_gpu = "T4"

    with acquire_gpu_slot():
        try:
            if on_line:
                on_line(f"[Colab] Alocare placă video rapidă de verificare ({sess_name})...")
            rc, out_new = _run_colab_cmd(
                ["new", "-s", sess_name, "--gpu", "T4"],
                config_path=cfg_path,
                timeout=90,
                on_line=on_line,
            )
            if rc != 0:
                chosen_gpu = "L4"
                rc, out_new = _run_colab_cmd(
                    ["new", "-s", sess_name, "--gpu", "L4"],
                    config_path=cfg_path,
                    timeout=90,
                    on_line=on_line,
                )
            if rc != 0:
                raise RuntimeError(f"Nu s-a putut aloca GPU Colab: {out_new}")

            rc_e, out_exec = _run_colab_cmd(
                ["exec", "-s", sess_name, "--timeout", "0", "-f", str(WORKERS_DIR / "gpu_speed_test.py")],
                config_path=cfg_path,
                timeout=120,
                on_line=on_line,
            )
            if rc_e != 0:
                raise RuntimeError(f"Eroare execuție benchmark: {out_exec}")

            bench = {"gpu_name": chosen_gpu, "speedup_x": 0.0, "vram_gb": 0.0}
            for ln in out_exec.splitlines():
                if "BENCHMARK_JSON:" in ln:
                    bench = json.loads(ln.split("BENCHMARK_JSON:", 1)[1])
            elapsed = time.time() - t0
            rate = CU_RATES_PER_HR.get(chosen_gpu, 1.24)
            cost_cents = (elapsed / 3600.0) * rate * USD_PER_CU * 100.0
            bench["wall_seconds"] = round(elapsed, 1)
            bench["cost_cents"] = round(cost_cents, 3)
            return bench
        finally:
            if on_line:
                on_line(f"[Colab] Oprire automată sesiune '{sess_name}' (0 consum în repaus)...")
            _run_colab_cmd(["stop", "-s", sess_name], config_path=cfg_path, timeout=30, on_line=on_line)
            try:
                os.remove(cfg_path)
            except OSError:
                pass


def execute_colab_job(
    job_prefix: str,
    worker_script: Path,
    job_config: dict,
    uploads: List[tuple[str, str]],
    downloads: List[tuple[str, str]],
    prefer_gpu: str = "L4",
    extra_workers: Optional[List[Path]] = None,
    on_line: Optional[Callable[[str], None]] = None,
) -> dict:
    if not OAUTH_TOKEN_FILE.exists():
        raise RuntimeError("Contul Google nu este conectat încă! Apasă butonul „Conectează Google” din bara de sus.")

    import sys
    sys.path.insert(0, str(WORKERS_DIR))
    from colab_slot_lock import acquire_gpu_slot

    tag = uuid.uuid4().hex[:7]
    sess_name = f"{job_prefix}-{tag}"
    iso_cfg = f"/tmp/colab_{sess_name}.json"
    gpu_order = ["L4", "T4"] if prefer_gpu.upper() == "L4" else ["T4", "L4"]

    t0 = time.time()
    allocated_gpu = None

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(job_config, tf, ensure_ascii=False, indent=2)
        local_cfg_json = tf.name

    with acquire_gpu_slot():
        try:
            last_alloc_out = ""
            for attempt in range(2):
                for gpu_tier in gpu_order:
                    if on_line:
                        on_line(f"[Colab] Cerere GPU NVIDIA {gpu_tier} pentru sesiunea '{sess_name}' (încercarea {attempt+1})...")
                    rc, out_new = _run_colab_cmd(
                        ["new", "-s", sess_name, "--gpu", gpu_tier],
                        config_path=iso_cfg,
                        timeout=120,
                        on_line=on_line,
                    )
                    last_alloc_out = out_new
                    if rc == 0:
                        allocated_gpu = gpu_tier
                        break
                    if on_line:
                        on_line(f"[Colab] {gpu_tier} ocupat temporar, comutare pe fallback...")
                if allocated_gpu:
                    break
                time.sleep(6)

            if not allocated_gpu:
                raise RuntimeError(f"Nu s-a putut aloca GPU L4 sau T4 pe Google Colab:\n{last_alloc_out}")

            if on_line:
                on_line(f"[Colab] GPU {allocated_gpu} activ! Încărcare configurație și fișiere pe VM...")

            rc_u, out_u = _run_colab_cmd(
                ["upload", "-s", sess_name, local_cfg_json, "content/job_config.json"],
                config_path=iso_cfg,
                timeout=60,
                on_line=on_line,
            )
            if rc_u != 0:
                raise RuntimeError(f"Eroare upload job_config.json: {out_u}")

            for helper in (extra_workers or []):
                rc_h, out_h = _run_colab_cmd(
                    ["upload", "-s", sess_name, str(helper), f"content/{helper.name}"],
                    config_path=iso_cfg,
                    timeout=60,
                    on_line=on_line,
                )
                if rc_h != 0:
                    raise RuntimeError(f"Eroare upload modul {helper.name}: {out_h}")

            for local_p, remote_p in uploads:
                clean_remote = remote_p.lstrip("/")
                if on_line:
                    on_line(f"[Colab] Upload {Path(local_p).name} -> /{clean_remote}...")
                rc_f, out_f = _run_colab_cmd(
                    ["upload", "-s", sess_name, local_p, clean_remote],
                    config_path=iso_cfg,
                    timeout=300,
                    on_line=on_line,
                )
                if rc_f != 0:
                    raise RuntimeError(f"Eroare upload {local_p}: {out_f}")

            if on_line:
                on_line(f"[Colab] Pornire procesare CUDA pe GPU {allocated_gpu} ({worker_script.name})...")
            rc_x, out_x = _run_colab_cmd(
                [
                    "exec", "-s", sess_name,
                    "--timeout", "0",
                    "--env", "JOB_CONFIG=/content/job_config.json",
                    "-f", str(worker_script),
                ],
                config_path=iso_cfg,
                timeout=2400,
                on_line=on_line,
            )
            if rc_x != 0:
                raise RuntimeError(f"Eroare execuție script GPU pe Colab:\n{out_x}")

            for remote_p, local_p in downloads:
                os.makedirs(os.path.dirname(local_p) or ".", exist_ok=True)
                clean_remote = remote_p.lstrip("/")
                if on_line:
                    on_line(f"[Colab] Descărcare rezultat 4K: /{clean_remote} -> {Path(local_p).name}...")
                rc_d, out_d = _run_colab_cmd(
                    ["download", "-s", sess_name, clean_remote, local_p],
                    config_path=iso_cfg,
                    timeout=300,
                    on_line=on_line,
                )
                if rc_d != 0:
                    raise RuntimeError(f"Eroare descărcare /{clean_remote}: {out_d}")

            wall_s = time.time() - t0
            cu_rate = CU_RATES_PER_HR.get(allocated_gpu, 2.33)
            cu_spent = (wall_s / 3600.0) * cu_rate
            cost_cents = cu_spent * USD_PER_CU * 100.0

            return {
                "gpu_used": allocated_gpu,
                "session_name": sess_name,
                "wall_seconds": round(wall_s, 1),
                "cu_spent": round(cu_spent, 4),
                "cost_cents": round(cost_cents, 2),
                "logs": out_x,
            }
        finally:
            if on_line:
                on_line(f"[Colab] Închidere garantată GPU '{sess_name}' (try/finally Zero Idle Burn)...")
            _run_colab_cmd(["stop", "-s", sess_name], config_path=iso_cfg, timeout=35, on_line=on_line)
            for p in (local_cfg_json, iso_cfg):
                try:
                    os.remove(p)
                except OSError:
                    pass
