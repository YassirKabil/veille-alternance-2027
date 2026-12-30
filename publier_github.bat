@echo off
chcp 65001 >nul
title Publier sur GitHub
cd /d "%~dp0"
echo Publication du code sur GitHub. Les fichiers personnels restent sur ce PC : un audit bloque la moindre fuite.
".venv\Scripts\python.exe" publier_github.py %*
echo.
pause
