@echo off
REM Veille alternance Ile-de-France, 100%% gratuite. Double-cliquer pour lancer.
REM Enchaine (via veille_auto.py) : offres (5 sources en parallele) + CV pre-generes (notes 4 et 5) et pages
REM carrieres des cibles, relances dues, rapport + tableau de bord, puis alertes Discord (5 salons) et Windows.
REM Aucun e-mail n est envoye. Si suivi_alternance_2027.xlsx est ouvert dans Excel, les offres attendent
REM dans data\alternance.db et seront ajoutees au suivi a la prochaine veille.
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" veille_auto.py %*
echo.
echo Ouverture du tableau de bord et du rapport...
if exist "dashboard.html" start "" "dashboard.html"
where code >nul 2>nul && (call code "dernier_rapport.md") || (start "" notepad "dernier_rapport.md")
echo Termine. Journal detaille dans le dossier exports (journal_auto_*.log).
pause
