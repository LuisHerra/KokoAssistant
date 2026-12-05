@echo off
title Koko Assistant - Compilador de Ejecutable (.exe)
chcp 65001 >nul
cd /d "%~dp0"

echo ===================================================
echo     Koko Assistant v2 - Compilador de Release (.exe)
echo ===================================================
echo.

:: 1. Comprobar Node y npm
where npm >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] No se ha encontrado 'npm' en el PATH del sistema.
    echo Asegurate de tener Node.js instalado desde: https://nodejs.org/
    pause
    exit /b 1
)

:: 2. Comprobar Cargo y Rust
where cargo >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] No se ha encontrado 'cargo' en el PATH del sistema.
    echo Asegurate de tener Rust instalado desde: https://rustup.rs/
    pause
    exit /b 1
)

:: 3. Compilar Frontend (React + Vite + TypeScript)
echo [*] Compilando frontend web de la interfaz...
call npm --prefix ui run build
if %errorlevel% neq 0 (
    echo [ERROR] Fallo la compilacion del frontend en 'ui/'.
    pause
    exit /b 1
)
echo [OK] Frontend compilado con exito en 'ui/dist'.
echo.

:: 4. Compilar binario nativo Tauri Release
echo [*] Compilando binario nativo Tauri Release (esto puede tardar unos minutos la primera vez)...
call npm --prefix ui exec tauri -- build
if %errorlevel% neq 0 (
    echo [ERROR] Fallo la compilacion de Tauri.
    pause
    exit /b 1
)

echo.
echo ===================================================
echo          COMPILACION COMPLETADA CON EXITO
echo ===================================================
echo.
if exist "src-tauri\target\release\koko-assistant-ui.exe" (
    if not exist "src-tauri\target\release\KokoAssistant.exe" (
        copy "src-tauri\target\release\koko-assistant-ui.exe" "src-tauri\target\release\KokoAssistant.exe" >nul
    )
)

if exist "src-tauri\target\release\KokoAssistant.exe" (
    echo [OK] Binario generado en:
    echo      src-tauri\target\release\KokoAssistant.exe
)
if exist "src-tauri\target\release\bundle\msi" (
    echo [OK] Instalador MSI generado en:
    echo      src-tauri\target\release\bundle\msi\
)
if exist "src-tauri\target\release\bundle\nsis" (
    echo [OK] Instalador NSIS generado en:
    echo      src-tauri\target\release\bundle\nsis\
)
echo.
echo Ahora puedes iniciar el asistente directamente con 'Iniciar_Koko.bat'.
echo.
pause
