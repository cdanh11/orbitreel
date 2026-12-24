@echo off
rem Mo backend (FastAPI, cong 8000) va frontend (Vite, cong 5173) trong 2 cua so rieng.
setlocal
cd /d "%~dp0"

rem Console Windows hay dung cp1252 lam crash log tieng Viet; buoc Python dung UTF-8.
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

if not exist "backend\.venv\Scripts\python.exe" (
  echo Chua khoi tao moi truong. Hay chay setup.bat truoc.
  pause
  exit /b 1
)

rem Ban npm shim trong AppData\Roaming bi hong; uu tien ban that neu ban hien tai loi.
call npm --version >nul 2>&1
if errorlevel 1 set "PATH=D:\Software\Installers\mmm;%PATH%"
call npm --version >nul 2>&1
if errorlevel 1 (
  echo Khong chay duoc npm. Hay kiem tra cai dat Node.js va PATH.
  pause
  exit /b 1
)

start "video-tool backend" cmd /k "cd /d "%~dp0backend" && .venv\Scripts\python.exe -m app.bootstrap && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

echo Dang cho backend khoi dong tai http://127.0.0.1:8000 ...
powershell -NoProfile -Command "for ($i=0; $i -lt 30; $i++) { try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Seconds 1 }; exit 1" >nul 2>&1

start "video-tool frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

timeout /t 3 /nobreak >nul
start "" http://localhost:5173
endlocal
