@echo off
rem Drag several mp4 clips onto this file to stitch them into one video.
rem Output: <first clip name>-stitched.mp4 next to the first clip.
setlocal enabledelayedexpansion
set "SCRIPT=%~dp0stitch_clips.py"

if "%~1"=="" (
  echo Usage: drag 2 or more mp4 files onto this .bat
  echo Or:   stitch.bat a.mp4 b.mp4 c.mp4
  pause
  exit /b 1
)

set "PY="
for %%P in (python.exe) do if not defined PY set "PY=%%~$PATH:P"
if not defined PY set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" (
  echo Python 3 not found. Install Python or edit PY in this file.
  pause
  exit /b 1
)

set "FIRST=%~1"
set "OUT=!FIRST:.mp4=-stitched.mp4!"
echo [bat] output: !OUT!
echo.
"%PY%" "%SCRIPT%" --output "!OUT!" %*
echo.
if errorlevel 1 (echo [bat] FAILED) else (echo [bat] DONE: !OUT!)
pause
