@echo off
title Setup IA Local
cd /d "%~dp0"
if /I "%1"=="/consola" goto consola
rem Instalador com janela (escolhas, modelos e barra de progresso)
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -STA -File "%~dp0Instalador-IA.ps1"
exit /b
:consola
echo A iniciar o setup da IA local (modo texto)...
echo (Se o Windows pedir permissao para instalar programas, aceita.)
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup-IA.ps1" %2 %3 %4 %5 %6 %7 %8 %9
echo.
pause
