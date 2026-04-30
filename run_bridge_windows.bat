@echo off
setlocal

cd /d "%~dp0"

echo Starting Studio Agent Bridge on http://127.0.0.1:37641
echo Keep this window open while using Roblox Studio.
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 bridge\server.py
    goto :done
)

where python >nul 2>nul
if %errorlevel%==0 (
    python bridge\server.py
    goto :done
)

echo Python 3 was not found.
echo Install Python 3 from https://www.python.org/downloads/windows/
echo Then run this file again.

:done
echo.
pause
