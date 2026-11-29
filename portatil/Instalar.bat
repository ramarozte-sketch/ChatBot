@echo off
title Setup IA Local
cd /d "%~dp0"
echo A iniciar o setup da IA local (chat, imagens e conectores)...
echo (Se o Windows pedir permissao para instalar programas, aceita.)
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup-IA.ps1" %*
echo.
pause
