@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Сборка автономного установщика GCxGC Лаборатории...
powershell -NoProfile -ExecutionPolicy Bypass -File "packaging\build_windows.ps1"
if errorlevel 1 (
  echo.
  echo Сборка завершилась с ошибкой. Проверьте сообщения выше.
  pause
  exit /b 1
)
echo.
echo Готовый установщик находится в папке release.
pause
