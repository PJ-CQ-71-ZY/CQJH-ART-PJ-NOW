@echo off
chcp 65001 >nul
setlocal
set "PY=C:\Users\mazhenping\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
set "PYTHONIOENCODING=utf-8"
set /p "TARGET=Drag the image/folder here or paste its path, then press Enter: "
set "TARGET=%TARGET:"=%"
if not defined TARGET goto :empty
"%PY%" "%~dp0..\libs\quchu.py" "%TARGET%"
echo.
pause
exit /b
:empty
echo No path entered.
pause
exit /b 0
