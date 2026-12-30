# -*- coding: utf-8 -*-
"""Audit de confidentialité avant publication : aucun secret ni donnée personnelle dans ce que Git publierait.

Examine les fichiers suivis (index) ET tout l'historique : une valeur supprimée dans un commit récent reste lisible
dans les anciens. Trois contrôles :
  1. fichiers privés par nature (PDF, bases, Excel, e-mails, secrets, contacts, candidatures…) ;
  2. motifs généraux (webhook Discord, jeton, clé, adresse e-mail, téléphone) ;
  3. valeurs réelles de cette machine (identité et employeurs du CV, contenu des fichiers de secrets), comparées localement.
Une fuite est décrite par son fichier, sa ligne et son type : la valeur trouvée n'est jamais affichée.

Usage : python publier_github.py --audit   (code de sortie 1 s'il reste une fuite)
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Iterable, NamedTuple

from . import config

CV = config.RACINE / "cv" / "cv_master.json"
SECRETS = tuple(config.RACINE / n for n in ("webhooks_discord.json", "webhook_discord.txt", "cle_lba.txt"))

RE_PUBLIC = re.compile(r"\.exemple\.json$")
RE_PRIVE = re.compile(
    r"\.(?:pdf|db|db-wal|db-shm|sqlite3?|xlsx?|xlsm|csv|eml|msg|log|docx?|pem|key|pfx)$"
    r"|(?:^|/)(?:candidatures|mails_prets|exports|logs|data|\.venv)/"
    r"|(?:^|/)(?:webhooks?_discord\.\w+|cle_\w+\.txt|\.env[\w.]*|contacts?[\w.-]*\.md|message\.md|messages_a_envoyer\.md|CLAUDE(?:\.local)?\.md"
    r"|profil_master\.md|cv_master\.json|rappels_calendrier\.json|entreprises_cibles\.json|actions_prioritaires\.json"
    r"|historique_veille\.json|etat_cibles\.json|alertes[\w.-]*\.json|dernier_rapport\.md|dashboard\.html)$", re.I)

MOTIFS = (
    ("webhook Discord", re.compile(r"discord(?:app)?\.com/api(?:/v\d+)?/webhooks/\d{15,}/[\w-]{30,}", re.I)),
    ("clé privée", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("jeton d'API", re.compile(r"\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}|\bgh[pousr]_\w{30,}|\bgithub_pat_\w{30,}|\bsk-[\w-]{20,}"
                               r"|\bxox[baprs]-[\w-]{10,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{35}")),
    ("secret écrit en dur", re.compile(r"""(?:api[_-]?key|secret|token|passw(?:or)?d|mot_de_passe|cle_api)\w*["']?\s*[:=]\s*["'][\w./+=-]{16,}["']""", re.I)),
    ("numéro de téléphone", re.compile(r"(?<![\w.])(?:\+33|0033|0)[\s.-]?[1-9](?:[\s.-]?\d{2}){4}(?![\w])")),
)
RE_MAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
RE_MAIL_FICTIF = re.compile(r"(?:^|\.)(?:invalid|test|localhost|ex[ae]mple\.\w+|users\.noreply\.github\.com)$", re.I)
MAILS_TECHNIQUES = {"noreply@anthropic.com", "noreply@github.com", "git@github.com"}


class Fuite(NamedTuple):
    fichier: str
    ligne: int
    type: str

    def __str__(self) -> str:
        return f"{self.fichier}:{self.ligne} : {self.type}" if self.ligne else f"{self.fichier} : {self.type}"


# ---------------------------------------------------------------------------- valeurs privées de cette machine
def valeurs_privees() -> tuple[str, ...]:
    """Identité, coordonnées et employeurs du CV, plus le contenu des fichiers de secrets. Lus localement, jamais affichés."""
    v: set[str] = set()
    try:
        d = json.loads(CV.read_text(encoding="utf-8"))
        v.update(str(d.get("identite", {}).get(k) or "") for k in ("nom", "email", "telephone"))
        for x in d.get("experiences", []):
            v.update(p.strip(" )") for p in str(x.get("structure") or "").split("("))
    except (OSError, ValueError, AttributeError):
        pass
    for f in SECRETS:
        try:
            texte = f.read_text(encoding="utf-8-sig")
        except OSError:
            continue
        if f.suffix == ".json":
            v.update(re.findall(r"https://[^\s\"]+/webhooks/\d{15,}/[^\s\"]+", texte))
        else:
            v.update(l.strip() for l in texte.splitlines() if l.strip() and not l.strip().startswith("#"))
    return tuple(sorted(x for x in v if len(x) >= 6))


# ---------------------------------------------------------------------------- examen d'un contenu
def examiner(chemin: str, octets: bytes, prives: Iterable[str] = ()) -> list[Fuite]:
    chemin = chemin.replace("\\", "/")
    res: dict[Fuite, None] = {}
    if RE_PRIVE.search(chemin) and not RE_PUBLIC.search(chemin):
        res[Fuite(chemin, 0, "fichier privé")] = None
    cherchees = [p.casefold() for p in prives]
    for n, ligne in enumerate(octets.decode("utf-8", errors="replace").splitlines(), 1):
        for nom, motif in MOTIFS:
            if motif.search(ligne):
                res[Fuite(chemin, n, nom)] = None
        for m in RE_MAIL.finditer(ligne):
            if not RE_MAIL_FICTIF.search(m.group(1)) and m.group(0).lower() not in MAILS_TECHNIQUES:
                res[Fuite(chemin, n, "adresse e-mail")] = None
        basse = ligne.casefold()
        if any(p in basse for p in cherchees):
            res[Fuite(chemin, n, "donnée personnelle")] = None
    return list(res)


# ---------------------------------------------------------------------------- dépôt Git
def _git(racine: Path, *args: str, entree: bytes | None = None) -> bytes:
    r = subprocess.run(["git", *args], cwd=racine, input=entree, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} : {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout


def _contenus(racine: Path, empreintes: list[str]) -> dict[str, tuple[str, bytes]]:
    """{empreinte: (type d'objet, contenu)} en un seul appel à git."""
    flux, res, i = _git(racine, "cat-file", "--batch", entree="\n".join(empreintes).encode() + b"\n") if empreintes else b"", {}, 0
    while i < len(flux):
        fin = flux.index(b"\n", i)
        sha, genre, taille = flux[i:fin].decode().split()
        res[sha] = (genre, flux[fin + 1: fin + 1 + int(taille)])
        i = fin + int(taille) + 2
    return res


def auditer(racine: Path, prives: Iterable[str] | None = None) -> tuple[list[Fuite], int]:
    """Fuites dans l'index, tout l'historique et les commits (auteur, message). Retourne aussi le nombre de fichiers suivis."""
    prives = valeurs_privees() if prives is None else tuple(prives)
    index = [(l.split()[1], l.split("\t", 1)[1]) for l in _git(racine, "ls-files", "-s", "-z").decode("utf-8", "replace").split("\0") if l]
    a_voir = dict.fromkeys(index)
    commits = _git(racine, "rev-list", "--all").decode().split()
    if commits:
        for l in _git(racine, "-c", "core.quotePath=false", "rev-list", "--objects", "--all").decode("utf-8", "replace").splitlines():
            sha, _, chemin = l.partition(" ")
            if chemin:
                a_voir[(sha, chemin)] = None
    contenus = _contenus(racine, list(dict.fromkeys(sha for sha, _ in a_voir)))
    fuites: dict[Fuite, None] = {}
    for sha, chemin in a_voir:
        genre, octets = contenus[sha]
        if genre == "blob":
            fuites.update(dict.fromkeys(examiner(chemin, octets, prives)))
    for sha in commits:
        meta = _git(racine, "log", "-1", "--format=%ae%n%ce%n%B", sha)
        fuites.update(dict.fromkeys(examiner(f"commit {sha[:7]}", meta, prives)))
    return list(fuites), len({chemin for _, chemin in index})


def rapport(racine: Path | None = None) -> tuple[bool, str]:
    fuites, nb = auditer(Path(racine or config.RACINE))
    if not fuites:
        return True, f"Audit de confidentialité : {nb} fichiers publics et tout l'historique examinés, aucune fuite."
    return False, (f"Audit de confidentialité : {len(fuites)} problème(s), publication bloquée (valeurs masquées) :\n"
                   + "\n".join(f"  - {f}" for f in fuites))
