@echo off
REM ReelKit setup for Windows with the RTX 3060. Run once by double clicking.
echo.
echo   ReelKit setup (Windows)
echo   =======================
echo.

where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo   installing ffmpeg...
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
  echo   ffmpeg installed. CLOSE this window and run setup again so Windows sees it.
  pause
  exit /b
) else (
  echo   ffmpeg      already there
)

echo   installing the python bits...
python -m pip install --upgrade pip
python -m pip install pillow numpy faster-whisper

echo.
echo   installing GPU support for the RTX 3060...
python -m pip install torch --index-url https://download.pytorch.org/whl/cu121
python -m pip install rembg onnxruntime-gpu

echo.
echo   checking...
python -c "import importlib,shutil;[print('    ok      '+m) if importlib.util.find_spec(m) else print('    MISSING '+m) for m in ['PIL','numpy','faster_whisper','rembg']];print('    ffmpeg '+('ok' if shutil.which('ffmpeg') else 'MISSING'))"
python -c "import ctranslate2;n=ctranslate2.get_cuda_device_count();print('    RTX GPU found' if n else '    no CUDA GPU seen, CPU will be used')"

echo.
echo   Done. On this machine add  --device cuda  to caption.py
echo   Read README.md
pause
