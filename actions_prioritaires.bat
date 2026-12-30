@echo off
chcp 65001 >nul
title Actions prioritaires alternance
cd /d "%~dp0"
echo Actions prioritaires : e-mails prets dans mails_prets\ + pages officielles (0 euro, rien n'est envoye).
".venv\Scripts\python.exe" actions_prioritaires.py %*
echo.
echo Rien n'a ete envoye.
echo Ouvre chaque .eml, relis-le, verifie l'adresse puis clique toi-meme sur Envoyer.
echo Apres l'envoi : note la date dans la colonne Date candidature du suivi (relance J+7 automatique).
pause
