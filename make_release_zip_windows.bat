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
%PYTHON_CMD% bridge\make_release_zip.py

:done
echo.
pause
