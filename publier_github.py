# -*- coding: utf-8 -*-
"""
publier_github.py : publie le code sur GitHub, en gardant privés tous les fichiers personnels (publier_github.bat).

  1. propose d'enregistrer les changements (commit) ;
  2. lance l'audit de confidentialité sur les fichiers publics et tout l'historique : à la moindre fuite, arrêt ;
  3. connecte GitHub CLI si besoin (ouverture du navigateur) ;
  4. montre ce qui va devenir public et attend « OUI » ;
  5. crée le dépôt public (ou envoie les nouveautés), puis propose de noter son lien dans le CV.

Options : --audit (audit seul), --essai (tout vérifier sans rien publier ni modifier).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent
sys.path.insert(0, str(RACINE / "src"))
if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from alternance import confidentialite  # noqa: E402

CV = RACINE / "cv" / "cv_master.json"
NOM_DEFAUT = "veille-alternance-2027"
DESCRIPTION = "Veille d'alternance locale et gratuite : 5 sources, dédoublonnage, note expliquée, SQLite, Discord, CV PDF (Python)"


def outils_manquants() -> list[str]:
    liens = {"git": "https://git-scm.com/download/win", "gh": "https://cli.github.com"}
    return [f"{nom} n'est pas installé : {lien}" for nom, lien in liens.items() if not shutil.which(nom)]


def executer(args: list[str], interactif: bool = False) -> tuple[int, str]:
    if interactif:
        return subprocess.run(args, cwd=RACINE).returncode, ""
    r = subprocess.run(args, cwd=RACINE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout if r.returncode == 0 else (r.stdout + r.stderr)


def noter_lien_cv(url: str) -> bool:
    """Remplit github_url dans cv/cv_master.json sans toucher au reste du fichier."""
    if not CV.exists() or not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", url):
        return False
    texte, nb = re.subn(r'("github_url"\s*:\s*)"[^"]*"', lambda m: f'{m.group(1)}"{url}"', CV.read_text(encoding="utf-8"), count=1)
    if nb:
        CV.write_text(texte, encoding="utf-8", newline="\n")
    return bool(nb)


def publier(executer, demander, dire, auditer, essai: bool = False) -> int:
    manquants = outils_manquants()
    if manquants:
        dire("\n".join(manquants))
        return 1

    modifs = executer(["git", "status", "--porcelain"])[1].strip("\n")
    if modifs:
        dire("Changements pas encore enregistrés :\n" + modifs)
        if not essai and demander("Les enregistrer dans un commit ? (o/n) ").strip().lower() == "o":
            executer(["git", "add", "-A"])
            propre, texte = auditer()  # l'index est contrôlé avant d'entrer dans l'historique
            if not propre:
                executer(["git", "reset", "-q"])
                dire(texte)
                return 1
            code, sortie = executer(["git", "commit", "-m", "Mise à jour de la veille"])
            if code:
                dire("Commit impossible : " + sortie.strip()[:300])
                return 1

    propre, texte = auditer()
    dire(texte)
    if not propre:
        return 1

    connecte = executer(["gh", "auth", "status", "--hostname", "github.com"])[0] == 0
    if essai:
        dire("GitHub CLI : " + ("connecté." if connecte else "installé, pas encore connecté (la connexion sera proposée au vrai lancement)."))
        dire("Mode essai : rien n'a été publié ni modifié.")
        return 0
    if not connecte:
        dire("Connexion à GitHub : suis les étapes, le navigateur va s'ouvrir.")
        if executer(["gh", "auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"], interactif=True)[0]:
            dire("Connexion annulée : rien n'a été publié.")
            return 1

    code, origine = executer(["git", "remote", "get-url", "origin"])
    if code == 0 and origine.strip():
        cible, commande = origine.strip(), ["git", "push", "-u", "origin", "main"]
    else:
        nom = demander(f"Nom du dépôt [{NOM_DEFAUT}] : ").strip() or NOM_DEFAUT
        if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,99}", nom):
            dire("Nom refusé : lettres, chiffres, tirets et points seulement. Rien n'a été publié.")
            return 1
        cible = f"https://github.com/{executer(['gh', 'api', 'user', '-q', '.login'])[1].strip()}/{nom}"
        commande = ["gh", "repo", "create", nom, "--public", "--source", ".", "--remote", "origin", "--push", "--description", DESCRIPTION]

    dire(f"\nCes fichiers vont devenir PUBLICS sur {cible} :\n" + executer(["git", "ls-files"])[1])
    if demander("Tape OUI en majuscules pour publier : ").strip() != "OUI":
        dire("Rien n'a été publié.")
        return 0
    code, sortie = executer(commande)
    if code:
        dire("Publication impossible : " + sortie.strip()[:400])
        return 1
    url = executer(["gh", "repo", "view", "--json", "url", "-q", ".url"])[1].strip()
    dire(f"Publié : {url or cible}")
    if demander("Afficher ce lien dans l'en-tête de tes prochains CV ? (o/n) ").strip().lower() == "o":
        dire("Lien noté dans cv/cv_master.json." if noter_lien_cv(url) else "Lien non noté : remplis github_url dans cv/cv_master.json.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Publier le code sur GitHub sans les fichiers personnels")
    p.add_argument("--audit", action="store_true", help="audit de confidentialité seul")
    p.add_argument("--essai", action="store_true", help="tout vérifier sans rien publier ni modifier")
    a = p.parse_args()
    try:
        if a.audit:
            propre, texte = confidentialite.rapport()
            print(texte)
            return 0 if propre else 1
        return publier(executer, input, print, confidentialite.rapport, a.essai)
    except (KeyboardInterrupt, EOFError):
        print("\nInterrompu : rien d'autre n'a été fait.")
        return 1
    except RuntimeError as exc:  # git a refusé une commande : pas d'audit fiable, donc pas de publication
        print(f"Audit impossible, publication bloquée : {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
