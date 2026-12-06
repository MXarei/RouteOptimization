@echo off
setlocal
cd /d "%~dp0..\apps\web"
title RouteOptimization-Web
echo === Web http://localhost:5173 ===
echo Folder: %CD%
echo.
call npm run dev
echo.
echo Web exited.
pause
endlocal
