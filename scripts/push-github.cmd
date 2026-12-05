@echo off
cd /d E:\Projects\Driver

if not exist .git (
  git init
)

git add .
git status

git commit -m "Initial commit: RouteOptimization VRP optimizer"
if errorlevel 1 (
  echo.
  echo Commit failed or nothing to commit. If identity error, run:
  echo   git config --global user.name "Your Name"
  echo   git config --global user.email "you@example.com"
  echo then run this script again.
  pause
)

git branch -M main

git remote remove origin 2>nul
git remote add origin https://github.com/MXarei/RouteOptimization.git

echo.
echo Pushing to https://github.com/MXarei/RouteOptimization.git ...
git push -u origin main

echo.
pause
