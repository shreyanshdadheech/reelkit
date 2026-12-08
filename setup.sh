#!/usr/bin/env bash
# ReelKit setup for Mac. Run once:   bash setup.sh
set -u
echo ""
echo "  ReelKit setup (Mac)"
echo "  ==================="

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "  installing ffmpeg..."
  if command -v brew >/dev/null 2>&1; then brew install ffmpeg
  else echo "  Homebrew not found. Install it from https://brew.sh then run this again."; exit 1; fi
else
  echo "  ffmpeg      already there"
fi

PY=python3
echo "  installing the python bits (this can take a few minutes)..."
$PY -m pip install --quiet --upgrade pip
$PY -m pip install --quiet pillow numpy faster-whisper || echo "  !! core install had a problem"
$PY -m pip install --quiet mlx-whisper || echo "  (mlx-whisper skipped, CPU will be used)"
$PY -m pip install --quiet "rembg[cpu]" onnxruntime || echo "  (rembg skipped, --cutout will not work)"

echo ""
echo "  checking..."
$PY - <<'PYEOF'
import importlib, shutil
for mod, why in [("PIL","captions"),("numpy","image scoring"),
                 ("faster_whisper","transcription"),("mlx_whisper","Apple GPU speed"),
                 ("rembg","background removal")]:
    try:
        importlib.import_module(mod); print(f"    ok      {mod:<16} ({why})")
    except Exception:
        print(f"    MISSING {mod:<16} ({why})")
print(f"    {'ok     ' if shutil.which('ffmpeg') else 'MISSING'} ffmpeg")
PYEOF

echo ""
echo "  Optional, for better search words and better hooks:"
echo "      brew install ollama && ollama serve &"
echo "      ollama pull qwen2.5:7b"
echo ""
echo "  Done. Read README.md"
echo ""
