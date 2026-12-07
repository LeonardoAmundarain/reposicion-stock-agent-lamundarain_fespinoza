@echo off
setlocal
cd /d "%~dp0"
docker info >nul 2>&1 || goto :docker
if not exist ".secrets" mkdir ".secrets"
docker run --rm --network none -i --mount "type=bind,source=%CD%\.secrets,target=/keys" -w /keys python:3.11-slim python - < scripts\review_keys.py
if errorlevel 1 goto :fallo
docker compose -p ep3-stock-revision up -d --build --wait --wait-timeout 900
if errorlevel 1 goto :fallo
echo Usuario inicial: stockagent. Clave: archivo .secrets\nginx_password
start "" https://localhost:8443/
pause
exit /b 0
:docker
echo Abre Docker Desktop con contenedores Linux y vuelve a ejecutar este archivo.
:fallo
echo Revisa el mensaje anterior y la guia LEEME.txt.
pause
exit /b 1
