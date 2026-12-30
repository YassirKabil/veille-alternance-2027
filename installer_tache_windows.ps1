# installer_tache_windows.ps1 : planifie la veille alternance chaque lundi et jeudi à 09h00.
#
# - Exécution SILENCIEUSE : pythonw.exe veille_auto.py --silencieux (aucune fenêtre, le rapport ne s'ouvre pas).
# - Si le PC était éteint à 09h00 : la veille part dès que possible après le démarrage et l'ouverture de session
#   (option « Exécuter la tâche dès que possible si un démarrage planifié est manqué »).
# - Tâche de l'utilisateur courant, sans droits administrateur, sans mot de passe enregistré.
# - Aucun e-mail n'est envoyé : seulement le rapport, le suivi, les CV pré-générés et l'alerte Discord.
#
# Lancer (PowerShell, dans ce dossier) :
#   powershell -ExecutionPolicy Bypass -File .\installer_tache_windows.ps1
# Vérifier sans rien enregistrer :
#   powershell -ExecutionPolicy Bypass -File .\installer_tache_windows.ps1 -Verifier
# Autre heure :  ... -Heure "08:30"

param(
    [string]$Heure = "09:00",
    [switch]$Verifier
)

$ErrorActionPreference = "Stop"
$NomTache = "Veille alternance 2027"
$Dossier = Split-Path -Parent $MyInvocation.MyCommand.Path
$Pythonw = Join-Path $Dossier ".venv\Scripts\pythonw.exe"
$Script = Join-Path $Dossier "veille_auto.py"

foreach ($f in @($Pythonw, $Script)) {
    if (-not (Test-Path $f)) { throw "Fichier introuvable : $f" }
}

$Action = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"$Script`" --silencieux" -WorkingDirectory $Dossier
$Declencheur = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Thursday -At $Heure
$Parametres = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
    -MultipleInstances IgnoreNew
$Utilisateur = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal = New-ScheduledTaskPrincipal -UserId $Utilisateur -LogonType Interactive -RunLevel Limited
$Tache = New-ScheduledTask -Action $Action -Trigger $Declencheur -Settings $Parametres -Principal $Principal `
    -Description "Veille alternance Bac+5 IA & Big Data (septembre 2027) : offres, CV pré-générés, pages carrières, relances, alerte Discord. Aucun e-mail envoyé."

if ($Verifier) {
    Write-Host "VÉRIFICATION (rien n'est enregistré) :"
    Write-Host "  Tâche        : $NomTache"
    Write-Host "  Utilisateur  : $Utilisateur (session ouverte, sans droits administrateur)"
    Write-Host "  Programme    : $Pythonw"
    Write-Host "  Arguments    : $($Action.Arguments)"
    Write-Host "  Dossier      : $Dossier"
    Write-Host "  Jours        : $($Declencheur.DaysOfWeek) (code 18 = lundi + jeudi), à $Heure"
    Write-Host "  Rattrapage si le PC était éteint : $($Parametres.StartWhenAvailable)"
    Write-Host "  Durée maximale : $($Parametres.ExecutionTimeLimit)"
    exit 0
}

Register-ScheduledTask -TaskName $NomTache -InputObject $Tache -Force | Out-Null
$Info = Get-ScheduledTask -TaskName $NomTache | Get-ScheduledTaskInfo
Write-Host "Tâche « $NomTache » enregistrée : chaque lundi et jeudi à $Heure, en silence."
Write-Host "Prochaine exécution : $($Info.NextRunTime)"
Write-Host "Lancer tout de suite pour tester : Start-ScheduledTask -TaskName '$NomTache'"
Write-Host "Journal de chaque exécution : $Dossier\exports\journal_auto_*.log"
Write-Host "Désinstaller : powershell -ExecutionPolicy Bypass -File .\desinstaller_tache_windows.ps1"
