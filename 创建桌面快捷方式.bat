@echo off
chcp 65001 >nul 2>nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
where python >nul 2>nul
if errorlevel 1 goto use_py
python "%~dp0launcher\shortcut.py"
goto done
:use_py
where py >nul 2>nul
if errorlevel 1 goto no_python
py -3 "%~dp0launcher\shortcut.py"
goto done
:no_python
echo.
echo [ERROR] Python not found in PATH.
echo.
exit /b 1
:done
pause
exit /b 0
