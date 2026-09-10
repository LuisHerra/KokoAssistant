@echo off
title Koko Assistant - Diagnostico de Salud
chcp 65001 >nul
cd /d "%~dp0"

echo ===================================================
echo     Koko Assistant - Comprobacion de Salud
echo ===================================================
echo.

:: Detectar Python (preferir .venv)
set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PY_EXE=venv\Scripts\python.exe"
)

"%PY_EXE%" scripts\diagnostico.py
echo.
echo Presiona cualquier tecla para cerrar esta ventana...
pause >nul
