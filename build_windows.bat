@echo off
REM Run this on a Windows PC with Python 3.12 installed (python.org, tick "Add to PATH").
REM Produces dist\Person Labeling Tool\Person Labeling Tool.exe and a zip to share.
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3.12
if not exist .venv (
  %PY% -m venv .venv || (echo Python 3.12 not found. Install it from python.org and try again. & goto :error)
)
.venv\Scripts\pip install -q -r requirements.txt -r requirements-build.txt || goto :error
.venv\Scripts\pyinstaller --noconfirm --clean --windowed --name "Person Labeling Tool" ^
  --distpath dist --workpath build --specpath build app.py || goto :error
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\Person Labeling Tool' -DestinationPath 'dist\Person Labeling Tool-windows.zip'"
echo Done: dist\Person Labeling Tool-windows.zip
pause
exit /b 0
:error
echo Build failed.
pause
exit /b 1
