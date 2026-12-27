"""Hardware capability probing and adaptive execution selection (CPU / GPU / Auto / Remote)."""

from __future__ import annotations

import ctypes
import importlib.util
import os
from pathlib import Path
import platform
import shutil
from typing import Any


def _probe_system_ram_gib() -> tuple[float, float]:
    """Return (total_ram_gib, available_ram_gib) across Windows and Linux/macOS."""
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        try:
            mem = MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                return (
                    round(mem.ullTotalPhys / (1024 ** 3), 2),
                    round(mem.ullAvailPhys / (1024 ** 3), 2),
                )
        except Exception:
            pass
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        total_kb = 0
        avail_kb = 0
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                total_kb = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                avail_kb = int(line.split()[1])
        if total_kb > 0:
            return round(total_kb / (1024 ** 2), 2), round(avail_kb / (1024 ** 2), 2)
    return 0.0, 0.0


def detect_hardware_profile(worker_url: str = "", worker_token: str = "") -> dict[str, Any]:
    """Inspect local CPU, RAM, CUDA GPU, ML packages, HF cache, and remote worker readiness."""
    total_ram, avail_ram = _probe_system_ram_gib()
    cpu_cores = os.cpu_count() or 1
    has_torch = importlib.util.find_spec("torch") is not None
    has_whisper = importlib.util.find_spec("faster_whisper") is not None
    has_transformers = importlib.util.find_spec("transformers") is not None
    has_ct2 = importlib.util.find_spec("ctranslate2") is not None
    has_ffmpeg = shutil.which("ffmpeg") is not None

    cuda_available = False
    gpu_name = "None"
    vram_gib = 0.0
    free_vram_gib = 0.0
    ct2_cuda_count = 0
    if has_torch:
        try:
            import torch

            cuda_available = bool(torch.cuda.is_available())
            if cuda_available:
                gpu_name = str(torch.cuda.get_device_name(0))
                vram_gib = round(torch.cuda.get_device_properties(0).total_memory / (1024 ** 3), 2)
                if hasattr(torch.cuda, "mem_get_info"):
                    try:
                        free_bytes, _total_bytes = torch.cuda.mem_get_info(0)
                        free_vram_gib = round(free_bytes / (1024 ** 3), 2)
                    except Exception:
                        free_vram_gib = 0.0
        except Exception:
            cuda_available = False
    if has_ct2:
        try:
            import ctranslate2

            ct2_cuda_count = int(ctranslate2.get_cuda_device_count())
        except Exception:
            ct2_cuda_count = 0

    hf_cache = os.environ.get("HF_HUB_CACHE") or os.environ.get("HF_HOME") or ""
    if not hf_cache:
        default_d = Path(r"D:\LexiTrace\LexiTraceCache\hub")
        if default_d.is_dir():
            hf_cache = str(default_d)

    local_ml_ready = has_torch and has_whisper and has_transformers
    has_sufficient_vram = vram_gib >= 6.0 and (free_vram_gib == 0.0 or free_vram_gib >= 5.0)
    local_gpu_ready = local_ml_ready and cuda_available and ct2_cuda_count >= 1 and has_sufficient_vram
    local_cpu_feasible = local_ml_ready and (total_ram == 0.0 or total_ram >= 8.0)
    remote_ready = bool(worker_url.strip() and worker_token.strip())

    warnings: list[str] = []
    if not local_ml_ready:
        missing = [
            name
            for name, ok in (
                ("torch", has_torch),
                ("faster-whisper", has_whisper),
                ("transformers", has_transformers),
            )
            if not ok
        ]
        warnings.append(
            f"Local ML runtime packages unavailable ({', '.join(missing)}); configure remote worker or install ML extras."
        )
    elif total_ram > 0 and avail_ram < 6.0 and not local_gpu_ready:
        warnings.append(
            f"Available system RAM is low ({avail_ram:.2f} GiB / {total_ram:.2f} GiB total); "
            "CPU FP32/BF16 large-model execution risks memory pressure or slowdowns."
        )
    if cuda_available and not has_sufficient_vram:
        warnings.append(
            f"CUDA GPU {gpu_name} has insufficient VRAM ({free_vram_gib:.2f} GiB free / {vram_gib:.2f} GiB total; "
            ">= 6.0 GiB total and >= 5.0 GiB free recommended); falling back to CPU, remote worker, or Cloud API."
        )
    if cuda_available and ct2_cuda_count == 0:
        warnings.append(
            "PyTorch detected CUDA, but CTranslate2 cannot see CUDA devices; Faster-Whisper will fall back to CPU int8."
        )

    return {
        "platform": platform.system(),
        "machine": platform.machine(),
        "cpu_cores": cpu_cores,
        "total_ram_gib": total_ram,
        "avail_ram_gib": avail_ram,
        "has_ffmpeg": has_ffmpeg,
        "packages": {
            "torch": has_torch,
            "faster_whisper": has_whisper,
            "transformers": has_transformers,
            "ctranslate2": has_ct2,
        },
        "cuda_available": cuda_available,
        "ct2_cuda_devices": ct2_cuda_count,
        "gpu_name": gpu_name,
        "vram_gib": vram_gib,
        "free_vram_gib": free_vram_gib,
        "hf_cache_dir": hf_cache,
        "local_ml_ready": local_ml_ready,
        "local_gpu_ready": local_gpu_ready,
        "local_cpu_feasible": local_cpu_feasible,
        "remote_worker_configured": remote_ready,
        "warnings": warnings,
    }


def resolve_execution_plan(
    requested_mode: str,
    *,
    worker_url: str = "",
    worker_token: str = "",
    llm_provider: str = "none",
    llm_has_key: bool = False,
) -> dict[str, Any]:
    """Select the concrete per-stage device/precision plan from hardware + requested mode."""
    hw = detect_hardware_profile(worker_url=worker_url, worker_token=worker_token)
    mode = (requested_mode or "sample_stub").strip().lower()
    if mode == "colab_remote":
        mode = "remote_worker"
    cloud_llm_ready = bool(llm_provider and llm_provider != "none" and llm_has_key)

    if mode == "cloud_api":
        if not cloud_llm_ready:
            raise RuntimeError(
                "Cloud API mode selected, but no external LLM provider API key is configured. "
                "Set GEMINI_API_KEY / LEXITRACE_LLM_API_KEY or configure Settings first."
            )
        return {
            "requested_mode": requested_mode,
            "resolved_backend": "cloud_api",
            "is_real_inference": True,
            "reason": f"Cloud API mode active ({llm_provider}); no local GPU required.",
            "asr_device": "cloud_api",
            "asr_compute_type": llm_provider,
            "llm_device": "cloud_api",
            "nllb_device": "cloud_api",
            "hardware": hw,
        }

    if mode == "sample_stub":
        return {
            "requested_mode": requested_mode,
            "resolved_backend": "sample_stub",
            "is_real_inference": False,
            "reason": "Explicit Offline Sample/Stub mode active.",
            "asr_device": "stub",
            "asr_compute_type": "stub",
            "llm_device": "stub",
            "nllb_device": "stub",
            "hardware": hw,
        }

    if mode == "remote_worker":
        if not hw["remote_worker_configured"]:
            raise RuntimeError(
                "Remote worker mode selected, but Worker URL or Bearer token is missing. "
                "Configure a stable remote inference endpoint or switch to Auto / Local / Sample mode."
            )
        return {
            "requested_mode": requested_mode,
            "resolved_backend": "remote_worker",
            "is_real_inference": True,
            "reason": "Configured remote HTTP inference worker active.",
            "asr_device": "remote_cuda",
            "asr_compute_type": "float16",
            "llm_device": "remote_cuda",
            "nllb_device": "remote_cuda",
            "hardware": hw,
        }

    if mode == "local_gpu":
        if not hw["local_ml_ready"]:
            raise RuntimeError(
                "Local GPU inference requested, but torch/faster-whisper/transformers are not installed in this environment."
            )
        total_vram = float(hw.get("vram_gib") or 0.0)
        free_vram = float(hw.get("free_vram_gib") or 0.0)
        insufficient_vram = total_vram < 6.0 or (0.0 < free_vram < 5.0)
        if not hw["cuda_available"] or insufficient_vram:
            if hw["local_cpu_feasible"]:
                why = (
                    "Local GPU unavailable"
                    if not hw["cuda_available"]
                    else f"Local GPU VRAM insufficient ({free_vram:.2f} GiB free / {total_vram:.2f} GiB total; >= 6.0 GiB total and >= 5.0 GiB free recommended)"
                )
                return {
                    "requested_mode": requested_mode,
                    "resolved_backend": "local_cpu",
                    "is_real_inference": True,
                    "reason": f"{why}; automatically falling back to Local CPU inference.",
                    "asr_device": "cpu",
                    "asr_compute_type": "int8",
                    "llm_device": "cpu",
                    "nllb_device": "cpu",
                    "hardware": hw,
                }
            raise RuntimeError(
                "Local GPU inference requested, but no CUDA GPU with sufficient VRAM (>= 6.0 GiB total, >= 5.0 GiB free) is available."
            )
        return {
            "requested_mode": requested_mode,
            "resolved_backend": "local_gpu",
            "is_real_inference": True,
            "reason": f"Local CUDA GPU detected ({hw['gpu_name']}, {hw['vram_gib']} GiB VRAM).",
            "asr_device": "cuda" if hw["ct2_cuda_devices"] >= 1 else "cpu",
            "asr_compute_type": "float16" if hw["ct2_cuda_devices"] >= 1 else "int8",
            "llm_device": "cuda",
            "nllb_device": "cuda",
            "hardware": hw,
        }

    if mode == "local_cpu":
        if not hw["local_ml_ready"]:
            raise RuntimeError(
                "Local CPU inference requested, but ML packages (torch, faster-whisper, transformers) are not installed in the active Python environment."
            )
        if hw["total_ram_gib"] > 0 and hw["avail_ram_gib"] < 3.5:
            raise RuntimeError(
                f"Insufficient free RAM ({hw['avail_ram_gib']:.2f} GiB available) for safe local CPU execution of large models. "
                "Close heavy applications, configure a remote worker, or use Offline Sample/Stub testing."
            )
        return {
            "requested_mode": requested_mode,
            "resolved_backend": "local_cpu",
            "is_real_inference": True,
            "reason": f"Local CPU mode ({hw['cpu_cores']} cores, {hw['avail_ram_gib']} GiB free RAM).",
            "asr_device": "cpu",
            "asr_compute_type": "int8",
            "llm_device": "cpu",
            "nllb_device": "cpu",
            "hardware": hw,
        }

    if mode == "auto":
        if hw["local_gpu_ready"]:
            return {
                "requested_mode": requested_mode,
                "resolved_backend": "local_gpu",
                "is_real_inference": True,
                "reason": f"Auto selected Local CUDA GPU ({hw['gpu_name']}, {hw['vram_gib']} GiB VRAM).",
                "asr_device": "cuda",
                "asr_compute_type": "float16",
                "llm_device": "cuda",
                "nllb_device": "cuda",
                "hardware": hw,
            }
        if hw["remote_worker_configured"]:
            return {
                "requested_mode": requested_mode,
                "resolved_backend": "remote_worker",
                "is_real_inference": True,
                "reason": "Auto selected configured remote inference worker (no local CUDA GPU).",
                "asr_device": "remote_cuda",
                "asr_compute_type": "float16",
                "llm_device": "remote_cuda",
                "nllb_device": "remote_cuda",
                "hardware": hw,
            }
        if hw["local_cpu_feasible"]:
            return {
                "requested_mode": requested_mode,
                "resolved_backend": "local_cpu",
                "is_real_inference": True,
                "reason": f"Auto selected Local CPU inference ({hw['cpu_cores']} cores, {hw['total_ram_gib']} GiB RAM).",
                "asr_device": "cpu",
                "asr_compute_type": "int8",
                "llm_device": "cpu",
                "nllb_device": "cpu",
                "hardware": hw,
            }
        if cloud_llm_ready:
            return {
                "requested_mode": requested_mode,
                "resolved_backend": "cloud_api",
                "is_real_inference": True,
                "reason": f"Auto selected Cloud API inference ({llm_provider}; serverless CPU-only container).",
                "asr_device": "cloud_api",
                "asr_compute_type": llm_provider,
                "llm_device": "cloud_api",
                "nllb_device": "cloud_api",
                "hardware": hw,
            }
        raise RuntimeError(
            "Auto mode found no local ML runtime (torch/faster-whisper/transformers), no remote inference worker, and no configured Cloud LLM API key. "
            "Configure Gemini API in Settings/env, attach a Colab T4 worker, or explicitly select 'sample_stub' for offline testing."
        )

    raise ValueError(f"Unsupported processing mode: {requested_mode!r}")


def format_execution_device_label(plan: dict[str, Any]) -> str:
    """Return a concise UI label describing the active processing device."""
    backend = str(plan.get("resolved_backend") or "sample_stub")
    hw = plan.get("hardware") or {}
    if backend == "cloud_api":
        prov = str(plan.get("asr_compute_type") or "cloud").capitalize()
        return f"Cloud API · {prov}"
    if backend == "remote_worker":
        return "Remote GPU Worker · CUDA"
    if backend == "local_gpu":
        gpu_name = str(hw.get("gpu_name") or "CUDA GPU")
        vram = hw.get("vram_gib")
        vram_txt = f" ({vram} GiB)" if vram else ""
        return f"Local GPU · {gpu_name}{vram_txt}"
    if backend == "local_cpu":
        cores = hw.get("cpu_cores")
        return f"Local CPU ({cores} cores)" if cores else "Local CPU"
    return "Interactive Demo Mode"
