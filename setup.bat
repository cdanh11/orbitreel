@echo off
rem Khoi tao lan dau: Python 3.12 + thu vien backend + thu vien frontend.
rem Chi can chay mot lan; sau do dung start.bat.
setlocal
cd /d "%~dp0"

where uv >nul 2>&1
if errorlevel 1 (
  echo [setup] Chua co uv, dang cai qua winget...
  winget install --id=astral-sh.uv -e --accept-source-agreements --accept-package-agreements --silent
  if errorlevel 1 (
    echo [setup] Cai uv that bai. Cai tay tai https://docs.astral.sh/uv/ roi chay lai.
    pause
    exit /b 1
  )
  set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe;%PATH%"
)

echo [setup] Tai ffmpeg ban static vao tools/...
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-ffmpeg.ps1
if errorlevel 1 ( pause & exit /b 1 )

echo [setup] Tao moi truong Python 3.12 va cai thu vien backend...
uv sync --directory backend
if errorlevel 1 ( pause & exit /b 1 )

echo [setup] Cai thu vien frontend...
cd frontend
call npm install
if errorlevel 1 ( pause & exit /b 1 )
cd ..

echo.
echo [setup] Xong. Chay start.bat de mo ung dung.
pause
endlocal
