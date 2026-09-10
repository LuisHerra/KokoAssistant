@echo off
title Koko Assistant - Consola Interactiva
chcp 65001 >nul
cd /d "%~dp0"

echo ===================================================
echo       Koko Assistant v2 - Consola Interactiva
echo ===================================================
echo.

:: Detectar Python (preferir .venv)
set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PY_EXE=venv\Scripts\python.exe"
)

echo Iniciando consola de texto de KokoAssistant...
echo (Escribe 'salir' o presiona Ctrl+C para terminar)
echo.
"%PY_EXE%" run.py
echo.
pause
