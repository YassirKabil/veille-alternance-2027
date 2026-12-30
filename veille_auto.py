# -*- coding: utf-8 -*-
"""
veille_auto.py : enchaîne toute la veille, sans intervention.

Étapes :
  1. en parallèle :
     a. veille_alternance.py --jours 30 --ajouter-au-suivi   (5 sources en parallèle, SQLite, suivi, CV notes 4 et 5)
     b. veille_cibles.py                                     (pages carrières des 20 cibles)
  2. verifier_relances.py                                    (relances dues dans le suivi)
  3. rendu : dernier_rapport.md + dashboard.html             (depuis data/alternance.db)
  4. notifier.py                                             (5 salons Discord en cartes + notification Windows)

Utilisé par :
  - lancer_veille.bat (double-clic, fenêtre visible, puis ouverture du rapport et du tableau de bord) ;
  - la tâche planifiée « Veille alternance 2027 » (pythonw.exe veille_auto.py --silencieux) :
    aucune fenêtre, tout est écrit dans exports/journal_auto_<date>.log.

Aucun e-mail n'est envoyé, aucun recruteur n'est contacté.

Options :
  --silencieux   aucune fenêtre (tâche planifiée)
  --rapide       sans LinkedIn
  --essai        test à blanc complet, sans réseau ni écriture dans le suivi
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
PYTHON = DOSSIER / ".venv" / "Scripts" / "python.exe"
EXPORTS = DOSSIER / "exports"
VERROU = DOSSIER / ".veille_en_cours"
SANS_FENETRE = 0x08000000  # CREATE_NO_WINDOW (Windows)
sys.path.insert(0, str(DOSSIER / "src"))

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


class Journal:
    def __init__(self, chemin: Path):
        EXPORTS.mkdir(exist_ok=True)
        self.f = chemin.open("a", encoding="utf-8")
        self.verrou = threading.Lock()

    def __call__(self, texte: str) -> None:
        with self.verrou:
            self.f.write(texte + "\n")
            self.f.flush()
            if sys.stdout is not None:
                print(texte, flush=True)

    def fermer(self) -> None:
        self.f.close()


def attendre_reseau(log: Journal, minutes: int = 10) -> bool:
    """Après un démarrage du PC, le réseau peut mettre un moment à revenir."""
    fin = time.time() + minutes * 60
    while True:
        try:
            socket.create_connection(("fr.indeed.com", 443), timeout=10).close()
            return True
        except OSError:
            if time.time() > fin:
                return False
            log("Réseau indisponible, nouvel essai dans 30 s…")
            time.sleep(30)


def etape(log: Journal, nom: str, args: list[str], silencieux: bool, delai_max: int, prefixe: str = "") -> int:
    """Lance une étape (sous-processus) et recopie sa sortie dans le journal. Arrêt au-delà du délai."""
    log(f"\n=== {nom} ===")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
           "PYTHONPATH": str(DOSSIER / "src") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    try:
        proc = subprocess.Popen([str(PYTHON), *args], cwd=DOSSIER, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", env=env,
                                creationflags=SANS_FENETRE if silencieux else 0)
    except OSError as exc:
        log(f"Impossible de lancer {args[0]} : {exc}")
        return 1

    def lire() -> None:
        assert proc.stdout is not None
        for ligne in proc.stdout:
            log(prefixe + ligne.rstrip())

    lecteur = threading.Thread(target=lire, daemon=True)
    lecteur.start()
    try:
        code = proc.wait(timeout=delai_max)
    except subprocess.TimeoutExpired:
        proc.kill()
        log(f"Arrêt : {nom} a dépassé {delai_max // 60} min.")
        code = 1
    lecteur.join(timeout=10)
    if code:
        log(f"⚠️ {nom} s'est terminé avec le code {code}.")
    return code


def en_parallele(log: Journal, etapes: list[tuple], silencieux: bool) -> list[int]:
    codes = [1] * len(etapes)

    def lancer(i: int, e: tuple) -> None:
        nom, args, delai, prefixe = e
        codes[i] = etape(log, nom, args, silencieux, delai, prefixe)

    fils = [threading.Thread(target=lancer, args=(i, e)) for i, e in enumerate(etapes)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    return codes


def main() -> int:
    p = argparse.ArgumentParser(description="Veille alternance complète, automatique")
    p.add_argument("--silencieux", action="store_true", help="aucune fenêtre (tâche planifiée)")
    p.add_argument("--rapide", action="store_true", help="sans LinkedIn")
    p.add_argument("--essai", action="store_true", help="test à blanc, sans réseau ni écriture dans le suivi")
    a = p.parse_args()
    silencieux = a.silencieux or sys.stdout is None
    debut = time.time()

    log = Journal(EXPORTS / f"journal_auto_{datetime.now():%Y-%m-%d_%H%M}.log")
    log(f"Veille automatique du {datetime.now():%d/%m/%Y %H:%M}" + (" — ESSAI À BLANC" if a.essai else ""))

    if a.essai:
        codes = [etape(log, "1/4 Pré-génération des CV (offres fictives)", ["veille_alternance.py", "--essai-alertes"], silencieux, 900),
                 etape(log, "2/4 Détection des relances (lignes fictives en mémoire)", ["verifier_relances.py", "--essai"], silencieux, 300),
                 etape(log, "3/4 Les 5 salons Discord en cartes (données fictives, rien n'est envoyé)", ["notifier.py", "--essai-salons"], silencieux, 120),
                 etape(log, "4/4 Notification de la dernière veille (aperçu, rien n'est envoyé)", ["notifier.py", "--essai"], silencieux, 120)]
        log("\nESSAI : " + ("tout est OK." if not any(codes) else f"au moins une étape a échoué (codes {codes})."))
        log.fermer()
        return 1 if any(codes) else 0

    # Une seule veille à la fois (tâche planifiée + double-clic au même moment)
    if VERROU.exists() and time.time() - VERROU.stat().st_mtime < 3 * 3600:
        log("Une veille est déjà en cours : arrêt.")
        log.fermer()
        return 0
    VERROU.write_text(str(os.getpid()), encoding="utf-8")
    try:
        if not attendre_reseau(log):
            log("Pas de réseau après 10 min : veille annulée (elle repartira au prochain créneau).")
            return 1
        from alternance.notifier import enregistrer_alerte, reinitialiser_alertes
        reinitialiser_alertes()  # jamais d'alerte périmée d'une veille précédente
        veille = ["veille_alternance.py", "--jours", "30", "--ajouter-au-suivi"] + (["--sans-linkedin"] if a.rapide else [])
        c_offres, c_cibles = en_parallele(log, [
            ("1/4 Veille des offres (5 sources en parallèle)", veille, 45 * 60, "[offres] "),
            ("1/4 Pages carrières des entreprises cibles (en parallèle)", ["veille_cibles.py"], 15 * 60, "[cibles] ")],
            silencieux)
        c_relances = etape(log, "2/4 Relances dues", ["verifier_relances.py"], silencieux, 5 * 60)
        codes = [c_offres, c_cibles, c_relances]
        try:  # état des étapes pour le salon #logs-veille
            enregistrer_alerte("etapes", dict(zip(("offres", "cibles", "relances"), codes)))
            enregistrer_alerte("duree_totale_s", round(time.time() - debut, 1))
        except Exception as exc:
            log(f"(état des étapes non enregistré : {exc})")
        codes.append(etape(log, "3/4 Rapport et tableau de bord", ["-m", "alternance.dashboard"], silencieux, 5 * 60))
        codes.append(etape(log, "4/4 Notification (5 salons Discord + Windows)", ["notifier.py"], silencieux, 5 * 60))
        log(f"\nTerminé à {datetime.now():%H:%M} en {(time.time() - debut) / 60:.1f} min. "
            "Rapport : dernier_rapport.md ; tableau de bord : dashboard.html"
            + ("" if not any(codes) else f" (au moins une étape en erreur, codes {codes} : voir ce journal)"))
        return 1 if any(codes) else 0
    finally:
        VERROU.unlink(missing_ok=True)
        log.fermer()


if __name__ == "__main__":
    sys.exit(main())
