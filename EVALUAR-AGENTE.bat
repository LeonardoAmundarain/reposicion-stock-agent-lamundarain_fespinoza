@echo off
setlocal
cd /d "%~dp0"
set "MOTOR=%~1"
if not "%MOTOR%"=="" goto :evaluar
echo Que quieres evaluar?
echo   1. Reglas: calculos de stock, chat, consistencia y volumen. No usa IA.
echo   2. Chat con Gemini. Consume la cuota de tu clave.
echo   3. Chat con Claude. Es de pago.
choice /c 123 /n /m "Elige 1, 2 o 3: "
if errorlevel 3 (set "MOTOR=claude") else if errorlevel 2 (set "MOTOR=gemini") else (set "MOTOR=reglas")
:evaluar
echo Evaluando %MOTOR%. Tarda unos minutos.
echo Trabaja sobre copias: no cambia el inventario ni las solicitudes de la demo.
docker compose -p ep3-stock-revision exec -T agent python -m scripts.evaluar_agente --motor %MOTOR%
if errorlevel 1 goto :fallo
echo.
echo Los resultados ya se ven en https://localhost:8443/grafana/
pause
exit /b 0
:fallo
echo No se pudo evaluar. Abre primero la demo con ABRIR-DEMO.bat y revisa la clave en .env.
pause
exit /b 1
