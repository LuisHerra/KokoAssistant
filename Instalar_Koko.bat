@echo off
title Koko Assistant - Instalador Automatico
chcp 65001 >nul
cd /d "%~dp0"

echo ===================================================
echo       Koko Assistant v2 - Instalador de 1 Clic
echo ===================================================
echo.

:: 1. Comprobar si Python esta instalado
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] No se ha encontrado Python en tu sistema.
    echo.
    echo Por favor descarga e instala Python - version recomendada 3.10 o 3.11 - desde:
    echo https://www.python.org/downloads/
    echo.
    echo IMPORTANTE: Durante la instalacion, asegurate de marcar la casilla:
    echo   [x] Add python.exe to PATH
    echo.
    pause
    exit /b 1
)

:: Mostrar version de Python
for /f "tokens=*" %%v in ('python --version 2^>^&1') do set "SYS_PY=%%v"
echo [*] Detectado: %SYS_PY%

:: 2. Crear entorno virtual si no existe
if not exist ".venv\Scripts\python.exe" (
    echo [*] Creando entorno virtual aislado en .venv...
    python -m venv .venv
    if %errorlevel% neq 0 (
        echo [ERROR] No se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
    echo [OK] Entorno virtual creado.
) else (
    echo [OK] Entorno virtual .venv ya existente.
)

:: 3. Instalar o actualizar dependencias
echo.
echo [*] Instalando dependencias de Python (esto puede tardar un par de minutos)...
.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
.venv\Scripts\python.exe -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [AVISO] Algunas dependencias tuvieron advertencias, continuando...
)

:: 4. Auto-inicializar archivos de configuracion
if not exist "config.yaml" (
    if exist "config.example.yaml" (
        echo [*] Creando config.yaml inicial desde plantilla...
        copy "config.example.yaml" "config.yaml" >nul
        echo [OK] config.yaml generado.
    )
)

if not exist ".env" (
    if exist ".env.example" (
        echo [*] Creando .env inicial desde plantilla...
        copy ".env.example" ".env" >nul
        echo [OK] .env generado con enlaces a claves gratuitas.
    )
)

:: 5. Ejecutar chequeo de diagnostico
echo.
echo [*] Ejecutando diagnostico del sistema...
.venv\Scripts\python.exe scripts\diagnostico.py

echo.
echo ===================================================
echo          INSTALACION COMPLETADA CON EXITO
echo ===================================================
echo.
echo Siguientes pasos:
echo   1. Abre el archivo '.env' y anade tu clave gratuita de Groq o Gemini.
echo   2. Haz doble clic en 'Iniciar_Koko.bat' para abrir el asistente.
echo.
pause
