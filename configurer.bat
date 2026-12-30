@echo off
chcp 65001 >nul
title Configuration veille alternance
cd /d "%~dp0"
echo Configuration : webhooks Discord des 5 salons (+ repli) et cle La Bonne Alternance.
echo 0 euro, rien n'est envoye aux recruteurs. Entree = garder la valeur actuelle ou passer.
".venv\Scripts\python.exe" configurer.py
echo.
pause
