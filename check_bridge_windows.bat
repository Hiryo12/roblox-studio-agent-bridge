@echo off
setlocal

cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    set PYTHON_CMD=py -3
    goto :run
)

where python >nul 2>nul
if %errorlevel%==0 (
    set PYTHON_CMD=python
    goto :run
)

echo Python 3 was not found.
echo Install Python 3 from https://www.python.org/downloads/windows/
goto :done

:run
echo Checking bridge server...
%PYTHON_CMD% bridge\send_command.py server-status
if not %errorlevel%==0 goto :done

echo.
echo Waiting for Roblox Studio plugin...
%PYTHON_CMD% bridge\send_command.py wait-plugin --timeout 15
if not %errorlevel%==0 goto :done

echo.
echo Running Studio doctor command...
%PYTHON_CMD% bridge\send_command.py --wait doctor

:done
echo.
pause
