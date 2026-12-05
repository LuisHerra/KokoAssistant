@echo off
title Koko Assistant Launcher
chcp 65001 >nul
cd /d "%~dp0"

echo ===================================================
echo           Iniciando Koko Assistant v2
echo ===================================================
echo.

:: 1. Comprobar si existe el entorno virtual .venv
if not exist ".venv\Scripts\python.exe" (
    echo [AVISO] No se ha encontrado el entorno virtual '.venv'.
    echo Es necesario instalar las dependencias antes del primer uso.
    echo.
    set /p "DO_INSTALL=Deseas ejecutar el instalador automatico ahora? [S/N]: "
    if /i "%DO_INSTALL%"=="S" (
        call Instalar_Koko.bat
    ) else (
        echo Por favor ejecuta 'Instalar_Koko.bat' manualmente.
        pause
        exit /b 1
    )
)

:: 2. Auto-inicializar configuracion si falta
if not exist "config.yaml" (
    if exist "config.example.yaml" (
        copy "config.example.yaml" "config.yaml" >nul
    )
)
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
    )
)

:: 3. Comprobar si existe el ejecutable compilado release
if exist "src-tauri\target\release\koko-assistant-ui.exe" (
    echo [OK] Ejecutando aplicacion de escritorio Release (.exe)...
    start "" "src-tauri\target\release\koko-assistant-ui.exe"
    exit /b 0
)
if exist "src-tauri\target\release\KokoAssistant.exe" (
    echo [OK] Ejecutando aplicacion de escritorio Release (.exe)...
    start "" "src-tauri\target\release\KokoAssistant.exe"
    exit /b 0
)

:: 4. Comprobar si existe debug
if exist "src-tauri\target\debug\koko-assistant-ui.exe" (
    echo [OK] Ejecutando aplicacion de escritorio Debug (.exe)...
    start "" "src-tauri\target\debug\koko-assistant-ui.exe"
    exit /b 0
)
if exist "src-tauri\target\debug\KokoAssistant.exe" (
    echo [OK] Ejecutando aplicacion de escritorio Debug (.exe)...
    start "" "src-tauri\target\debug\KokoAssistant.exe"
    exit /b 0
)

:: 5. Si no hay binario directo, comprobar si hay Node/Rust o lanzar vía Python Desktop
where npm >nul 2>&1
if %errorlevel% equ 0 (
    echo [*] Iniciando aplicacion mediante entorno de desarrollo Tauri...
    cmd.exe /c "npm run tauri:dev"
) else (
    echo [*] Iniciando interfaz mediante lanzador inteligente Python...
    .venv\Scripts\python.exe run_desktop.py
)
