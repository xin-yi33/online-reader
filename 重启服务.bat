@echo off
chcp 65001 >nul 2>nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
where python >nul 2>nul
if errorlevel 1 goto use_py
python "%~dp0launcher\stop.py" >nul 2>nul
python "%~dp0launcher\start.py" %*
goto done
:use_py
where py >nul 2>nul
if errorlevel 1 goto no_python
py -3 "%~dp0launcher\stop.py" >nul 2>nul
py -3 "%~dp0launcher\start.py" %*
goto done
:no_python
echo.
echo [ERROR] Python not found in PATH.
echo.
pause
exit /b 1
:done
if errorlevel 1 pause
exit /b 0
