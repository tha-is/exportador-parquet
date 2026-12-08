@echo off
cd /d D:\pasta_do_projeto
set DESTINO=D:\pasta_de_destino_parquets
set LOG=logs\rotina_diaria.log
if not exist logs mkdir logs
echo ===== %date% %time% ===== >> %LOG%
whoami >> %LOG% 2>&1
echo pasta: %CD% >> %LOG%

.venv\Scripts\python.exe exportar_processos.py >> %LOG% 2>&1
if errorlevel 1 (echo ERRO na extracao >> %LOG% & exit /b 1)

robocopy output\anual "%DESTINO%" *.parquet /MAXAGE:2 /R:2 /W:10 >> %LOG% 2>&1
if %errorlevel% geq 8 (echo ERRO na copia >> %LOG% & exit /b 1)

echo OK >> %LOG%
exit /b 0