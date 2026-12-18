@echo off
cd /d "%~dp0"
where py >nul 2>&1
if %errorlevel% equ 0 (
  py -3 -m harnessdna desktop
) else (
  python -m harnessdna desktop
)
if errorlevel 1 (
  echo HarnessDNA could not start. Install Python 3.11 or newer from python.org, including Tcl/Tk.
  pause
)
