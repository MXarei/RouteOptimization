@echo off
setlocal
cd /d E:\Projects\Driver

echo === Stopping anything on ports 8000 / 5173 / 3847 / 3848 ===
for %%P in (8000 5173 3848 3847) do (
  for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%%P" ^| findstr "LISTENING"') do (
    echo Killing PID %%a on %%P
    taskkill /F /PID %%a >nul 2>&1
  )
)

timeout /t 2 /nobreak >nul

echo.
echo === Starting THIS project: E:\Projects\Driver ===
call scripts\start-all.cmd
