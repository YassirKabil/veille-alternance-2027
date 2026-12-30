# -*- coding: utf-8 -*-
"""Moteur de notation transparent : chaque point est expliqué et stocké avec l'offre.

Note sur 5 = 1 (base) + somme des critères, arrondie au demi-point supérieur puis bornée entre 1 et 5.
Si le domaine n'apparaît que dans la description (pas dans l'intitulé), la note est plafonnée à 2.
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import config

COMPETENCES_PROFIL = {  # socle validé du CV (aucune autre compétence n'est revendiquée)
    "Python": r"\bpython\b", "SQL": r"\bsql\b", "API REST": r"\bapi\b|\brest\b", "Git": r"\bgit(hub|lab)?\b",
    "Linux": r"\blinux\b", "Bash": r"\bbash\b|\bshell\b",
}
THEMES = {
    "Data": r"\bdata\b|donn[ée]es|big data|analyst|analyste", "IA": r"\bia\b|\bai\b|intelligence artificielle|machine learning|llm",
    "Cloud": r"\bcloud\b|aws|azure|gcp", "Cyber": r"cyber|s[ée]curit[ée]|\bsoc\b", "DevOps": r"devops|ci/cd|sre",
    "Dev": r"d[ée]velopp|developer|software|logiciel",
}
RE_COMP = {k: re.compile(v, re.I) for k, v in COMPETENCES_PROFIL.items()}
RE_THEMES = {k: re.compile(v, re.I) for k, v in THEMES.items()}
RE_PROCHE = re.compile(config.PROCHE, re.I)
RE_PARIS = re.compile(config.PARIS, re.I)


@lru_cache(maxsize=1)
def _cibles() -> tuple[re.Pattern, ...]:
    """Motifs des entreprises cibles prioritaires (20 cibles + Thales, Safran, BPCE, Doctolib)."""
    import json
    motifs = list(config.ENTREPRISES_BLOQUEES.values())
    try:
        for c in json.loads(config.CIBLES_JSON.read_text(encoding="utf-8")):
            premier = re.split(r"[\s(/,]", c["entreprise"].strip())[0]
            if len(premier) >= 3:
                motifs.append(r"\b" + re.escape(premier) + r"\b")
    except (OSError, ValueError, KeyError):
        pass
    return tuple(re.compile(m, re.I) for m in motifs)


def est_cible(entreprise: str) -> bool:
    return any(m.search(entreprise or "") for m in _cibles())


def noter(o: dict, r: dict) -> tuple[int, list[list]]:
    """Retourne (note /5, détail [[critère, points, explication], …])."""
    d: list[list] = [["Base", 1.0, "offre d'alternance retenue"]]
    if r["dom_titre"]:
        d.append(["Domaine", 1.0, "dans l'intitulé : " + ", ".join(r["dom_titre"])])
    else:
        d.append(["Domaine", 0.0, "seulement dans la description (note plafonnée à 2)"])
    if not r["alt_titre"]:
        d.append(["Alternance", -0.5, "mentionnée seulement dans la description"])
    if r["sept27"]:
        d.append(["Rentrée", 1.5, "septembre 2027 cité"])
    elif r["mention27"]:
        d.append(["Rentrée", 0.5, "2027 cité"])
    if r["debut_avant"]:
        d.append(["Rentrée", -2.0, "début avant septembre 2027"])
    if r["passee"]:
        d.append(["Rentrée", -1.0, "rentrée 2025/2026 citée (offre sans doute périmée)"])
    if r["duree24"]:
        d.append(["Durée", 1.0, "24 mois / 2 ans"])
    if r["bac5"]:
        d.append(["Niveau", 0.5, "Bac+4/5, master ou ingénieur"])
    if r["niveau_bas"]:
        d.append(["Niveau", -1.0, "diplôme préparé inférieur à Bac+5"])
    tout = f"{o['titre']}\n{o['description']}"
    comps = [k for k, m in RE_COMP.items() if m.search(tout)]
    themes = [k for k, m in RE_THEMES.items() if m.search(o["titre"])]
    if len(comps) >= 2 or (comps and themes):
        d.append(["Technique", 0.5, "compétences du profil : " + ", ".join(comps or themes)])
    lieu = o.get("lieu", "")
    if RE_PROCHE.search(lieu):
        d.append(["Lieu", 0.5, "Yvelines / La Défense / Paris Ouest"])
    elif RE_PARIS.search(lieu):
        d.append(["Lieu", 0.25, "Paris"])
    if est_cible(o.get("entreprise", "")):
        d.append(["Cible", 0.5, "entreprise cible prioritaire"])
    total = sum(p for _, p, _ in d)
    note = int(total + 0.5)  # arrondi au demi-point supérieur (4,5 -> 5)
    plafond = 5 if r["dom_titre"] else 2
    return max(1, min(plafond, note)), [[c, round(p, 2), e] for c, p, e in d]


def resume(detail: list[list], n: int = 3) -> str:
    """Les critères positifs les plus forts, en une phrase courte (pour Discord et le tableau de bord)."""
    plus = sorted((x for x in detail if x[1] > 0 and x[0] != "Base"), key=lambda x: -x[1])[:n]
    return " · ".join(f"{e}" for _, _, e in plus) or "correspond aux domaines visés"
