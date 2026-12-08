"""
Shared helpers for ReelKit. You never run this file directly.

Works on:
  Mac (Apple Silicon)  -> uses MLX (Metal GPU) when available, else CPU
  Windows + RTX 3060   -> uses CUDA when available, else CPU
  Anything else        -> CPU
"""

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

UA = "ReelKit/1.0 (local video tool; python-urllib)"

IS_WIN = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"
IS_ARM = platform.machine().lower() in ("arm64", "aarch64")

# Colours confuse the Windows terminal on older builds, so turn them off there.
if IS_WIN and not os.environ.get("WT_SESSION"):
    C_OK = C_WARN = C_BAD = C_DIM = C_END = ""
else:
    C_OK, C_WARN, C_BAD, C_DIM, C_END = (
        "\033[92m", "\033[93m", "\033[91m", "\033[90m", "\033[0m")


# ---------------------------------------------------------------- printing

def say(msg=""):
    print(msg, flush=True)


def step(msg):
    print(f"{C_DIM}  ... {msg}{C_END}", flush=True)


def ok(msg):
    print(f"{C_OK}  OK  {C_END}{msg}", flush=True)


def warn(msg):
    print(f"{C_WARN}  !!  {C_END}{msg}", flush=True)


def die(msg, code=1):
    print(f"{C_BAD}\n  STOP: {msg}{C_END}\n", flush=True)
    sys.exit(code)


def banner(title):
    print(f"\n{C_DIM}  {'=' * 66}{C_END}")
    print(f"  {title}")
    print(f"{C_DIM}  {'=' * 66}{C_END}", flush=True)


# ---------------------------------------------------------------- shell

def need_tool(tool, how):
    if shutil.which(tool) is None:
        die(f"'{tool}' is not installed.\n  Fix it with:  {how}")


def run(cmd, cwd=None, timeout=None):
    """Run a command. Returns (combined output, return code). Never raises."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd,
                           timeout=timeout, errors="replace")
        return (p.stdout or "") + (p.stderr or ""), p.returncode
    except subprocess.TimeoutExpired:
        return "TIMEOUT", 124
    except FileNotFoundError:
        return f"command not found: {cmd[0]}", 127


def ffmpeg_major():
    """Major version number of the installed ffmpeg, 0 if it cannot be read."""
    out, _ = run(["ffmpeg", "-hide_banner", "-version"], timeout=15)
    m = re.search(r"ffmpeg version n?(\d+)", out)
    return int(m.group(1)) if m else 0


def ffmpeg_ok():
    need_tool("ffmpeg", "Mac: brew install ffmpeg   Windows: winget install ffmpeg")
    need_tool("ffprobe", "Mac: brew install ffmpeg   Windows: winget install ffmpeg")


# ---------------------------------------------------------------- video facts

def probe(path):
    """Basic facts about a video file. Exits cleanly if the file is not video."""
    out, rc = run(["ffprobe", "-v", "quiet", "-print_format", "json",
                   "-show_format", "-show_streams", path])
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        die(f"Not a video file I can read:\n  {path}")

    fmt = data.get("format", {})
    info = {"duration": float(fmt.get("duration") or 0),
            "size_mb": int(fmt.get("size") or 0) / 1048576,
            "width": 0, "height": 0, "fps": 0.0,
            "vcodec": None, "acodec": None}

    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and not info["width"]:
            info["width"] = int(s.get("width") or 0)
            info["height"] = int(s.get("height") or 0)
            info["vcodec"] = s.get("codec_name")
            try:
                num, den = (s.get("r_frame_rate") or "0/1").split("/")
                info["fps"] = round(float(num) / float(den), 2) if float(den) else 0.0
            except (ValueError, ZeroDivisionError):
                pass
        elif s.get("codec_type") == "audio" and info["acodec"] is None:
            info["acodec"] = s.get("codec_name")

    if not info["width"] or not info["duration"]:
        die(f"That file has no usable video track:\n  {path}")
    return info


# ---------------------------------------------------------------- device

def cuda_available():
    """True if an NVIDIA GPU is usable here. Checked the way each library sees it."""
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return True
    except Exception:
        pass
    try:
        import torch
        if torch.cuda.is_available():
            return True
    except Exception:
        pass
    return shutil.which("nvidia-smi") is not None and \
        run(["nvidia-smi", "-L"], timeout=10)[1] == 0


def mlx_available():
    if not (IS_MAC and IS_ARM):
        return False
    try:
        import mlx_whisper  # noqa: F401
        return True
    except Exception:
        return False


def pick_device(prefer="auto"):
    """
    Decide how to run Whisper.
    Returns (engine, device, compute_type, label).
      engine: 'mlx' or 'faster'
    prefer: auto | cuda | mlx | cpu
    """
    prefer = (prefer or "auto").lower()

    if prefer == "cuda":
        if cuda_available():
            return "faster", "cuda", "float16", "NVIDIA GPU (CUDA, float16)"
        warn("You asked for CUDA but no NVIDIA GPU was found. Using CPU instead.")
        return "faster", "cpu", "int8", "CPU (int8)"

    if prefer == "mlx":
        if mlx_available():
            return "mlx", "mlx", "float16", "Apple GPU (MLX / Metal)"
        warn("You asked for MLX but mlx-whisper is not installed. Using CPU instead.")
        return "faster", "cpu", "int8", "CPU (int8)"

    if prefer == "cpu":
        return "faster", "cpu", "int8", "CPU (int8)"

    # auto
    if cuda_available():
        return "faster", "cuda", "float16", "NVIDIA GPU (CUDA, float16)"
    if mlx_available():
        return "mlx", "mlx", "float16", "Apple GPU (MLX / Metal)"
    return "faster", "cpu", "int8", "CPU (int8)"


def onnx_providers(prefer="auto"):
    """Execution providers for rembg / onnxruntime, best first."""
    try:
        import onnxruntime
        have = set(onnxruntime.get_available_providers())
    except Exception:
        return None
    order = []
    if prefer in ("auto", "cuda") and "CUDAExecutionProvider" in have:
        order.append("CUDAExecutionProvider")
    if prefer in ("auto", "mlx", "coreml") and "CoreMLExecutionProvider" in have:
        order.append("CoreMLExecutionProvider")
    order.append("CPUExecutionProvider")
    return order


# ---------------------------------------------------------------- fonts

def has_devanagari(text):
    return bool(re.search(r"[\u0900-\u097F]", text))


def _font_installed(name):
    """Best effort check. If we cannot tell, assume yes."""
    if shutil.which("fc-list"):
        out, _ = run(["fc-list", ":family"])
        return name.lower() in out.lower()
    if IS_MAC:
        fdirs = ["/System/Library/Fonts", "/Library/Fonts",
                 os.path.expanduser("~/Library/Fonts")]
    elif IS_WIN:
        fdirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")]
    else:
        return True
    probe_name = name.replace(" ", "").lower()
    for d in fdirs:
        try:
            for f in os.listdir(d):
                if probe_name[:8] and probe_name[:8] in f.replace(" ", "").lower():
                    return True
        except OSError:
            continue
    return False


def pick_font(text, override=None):
    """A bold font that can actually draw these characters, on this OS."""
    if override:
        return override
    if has_devanagari(text):
        cands = (["Nirmala UI", "Mangal"] if IS_WIN else
                 ["Kohinoor Devanagari", "Devanagari Sangam MN"] if IS_MAC else
                 ["Noto Sans Devanagari", "Lohit Devanagari"])
        cands.append("Noto Sans Devanagari")
    else:
        cands = (["Arial Black", "Segoe UI Black", "Arial"] if IS_WIN else
                 ["Arial Black", "Helvetica", "Arial"] if IS_MAC else
                 ["DejaVu Sans Bold", "DejaVu Sans", "Liberation Sans Bold"])
    for c in cands:
        if _font_installed(c):
            return c
    return cands[-1]


# ---------------------------------------------------------------- ollama

OLLAMA = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
if not OLLAMA.startswith("http"):
    OLLAMA = "http://" + OLLAMA


def ollama_models():
    try:
        req = urllib.request.Request(f"{OLLAMA}/api/tags", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=3) as r:
            return [m.get("name", "") for m in json.loads(r.read()).get("models", [])]
    except Exception:
        return []


def ollama_ask(prompt, model=None, timeout=180):
    """Ask the local model. Returns text, or None if ollama is not running."""
    models = ollama_models()
    if not models:
        return None
    if model is None:
        for want in ("qwen2.5", "qwen3", "llama3.2", "llama3.1", "mistral", "gemma"):
            hit = next((m for m in models if want in m.lower()), None)
            if hit:
                model = hit
                break
        model = model or models[0]
    body = json.dumps({"model": model, "prompt": prompt, "stream": False,
                       "options": {"temperature": 0.3, "num_predict": 700}}).encode()
    try:
        req = urllib.request.Request(f"{OLLAMA}/api/generate", data=body,
                                     headers={"Content-Type": "application/json",
                                              "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return (json.loads(r.read()).get("response") or "").strip()
    except Exception:
        return None


# ---------------------------------------------------------------- http

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_json(url, timeout=25):
    return json.loads(fetch(url, timeout))


def safe_name(text, maxlen=40):
    s = re.sub(r"[^a-zA-Z0-9]+", "-", str(text)).strip("-").lower()
    return (s[:maxlen] or "item").strip("-")


def human_time(sec):
    sec = max(0.0, float(sec))
    return f"{int(sec // 60)}:{int(sec % 60):02d}"
