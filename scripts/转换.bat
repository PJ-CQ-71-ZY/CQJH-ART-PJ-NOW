@echo off
chcp 65001 >nul
setlocal
set "PY=C:\Users\mazhenping\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
set /p "IMG=Drag the PNG image here or paste its path, then press Enter: "
set "IMG=%IMG:"=%"
if not defined IMG goto :empty
"%PY%" "%~dp0..\libs\png_prompt_to_json.py" "%IMG%"
echo.
pause
exit /b
:empty
echo No path entered.
pause