# desinstaller_tache_windows.ps1 : supprime la tâche planifiée de la veille alternance.
# Lancer : powershell -ExecutionPolicy Bypass -File .\desinstaller_tache_windows.ps1
# Les fichiers du dossier (suivi, rapports, CV) ne sont pas touchés.

$NomTache = "Veille alternance 2027"
$Tache = Get-ScheduledTask -TaskName $NomTache -ErrorAction SilentlyContinue
if ($null -eq $Tache) {
    Write-Host "Aucune tâche « $NomTache » : rien à supprimer."
    exit 0
}
Unregister-ScheduledTask -TaskName $NomTache -Confirm:$false
Write-Host "Tâche « $NomTache » supprimée. La veille reste disponible en double-cliquant sur lancer_veille.bat."
