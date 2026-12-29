#!/usr/bin/env python3
"""5-second Colab cloud GPU verification & FP16 speedup benchmark."""
import json
import subprocess
import time
import torch

smi = subprocess.run(
    ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader"],
    capture_output=True, text=True
)
hw = smi.stdout.strip()
print("=== GOOGLE COLAB CLOUD GPU VERIFICATION ===", flush=True)
print("Hardware:", hw, flush=True)
print("PyTorch CUDA available:", torch.cuda.is_available(), flush=True)

result = {
    "cuda_available": torch.cuda.is_available(),
    "hardware": hw,
    "gpu_name": "CPU",
    "vram_gb": 0.0,
    "gpu_ms": 0.0,
    "speedup_x": 0.0,
}

if torch.cuda.is_available():
    dev = torch.device("cuda")
    props = torch.cuda.get_device_properties(0)
    result["gpu_name"] = torch.cuda.get_device_name(0)
    result["vram_gb"] = round(props.total_memory / (1024 ** 3), 1)

    N = 6144
    a = torch.randn(N, N, device=dev, dtype=torch.float16)
    b = torch.randn(N, N, device=dev, dtype=torch.float16)
    _ = a @ b
    torch.cuda.synchronize()

    t0 = time.perf_counter()
    for _ in range(10):
        _ = a @ b
    torch.cuda.synchronize()
    gpu_ms = (time.perf_counter() - t0) * 1000 / 10

    a_cpu = torch.randn(2048, 2048)
    b_cpu = torch.randn(2048, 2048)
    t1 = time.perf_counter()
    _ = a_cpu @ b_cpu
    cpu_ms = (time.perf_counter() - t1) * 1000
    est_cpu_6144_ms = cpu_ms * 27.0
    speedup = est_cpu_6144_ms / max(gpu_ms, 0.01)

    result["gpu_ms"] = round(gpu_ms, 2)
    result["speedup_x"] = round(speedup, 1)
    print(f"FP16 6144x6144 MatMul on {result['gpu_name']} ({result['vram_gb']} GB): {gpu_ms:.2f} ms (~{speedup:.0f}x vs CPU)", flush=True)

print("BENCHMARK_JSON:" + json.dumps(result), flush=True)
