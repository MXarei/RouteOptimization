@echo off
cd /d "%~dp0"
title RouteOptimization Launcher
echo Starting from: %CD%
echo.
call "%~dp0scripts\start-all.cmd"
echo.
echo start-all exit code: %ERRORLEVEL%
echo If windows closed too fast, open: start-all-log.txt
echo.
pause
