# -*- coding: utf-8 -*-
"""Format commun des offres collectées et du journal des requêtes."""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass, field


@dataclass
class Collecte:
    """Résultat d'une source : offres brutes, lignes de journal, durée, blocage éventuel."""
    source: str
    offres: list[dict] = field(default_factory=list)
    journal: list[dict] = field(default_factory=list)
    duree_s: float = 0.0
    bloque: bool = False
    debut: float = field(default_factory=time.time)

    def terminer(self) -> "Collecte":
        self.duree_s = round(time.time() - self.debut, 1)
        return self


def ligne_journal(source: str, recherche: str) -> dict:
    return {"Source": source, "Recherche": recherche, "Résultats bruts": 0, "Erreur": "", "Durée (s)": 0.0}


RE_HF = re.compile(r"\b[hf]\s*/\s*[hf]\b", re.I)
RE_HF_FINAL = re.compile(r"\s*\([hf]\s*/\s*[hf]\)\s*$", re.I)


def offre(**champs) -> dict:
    """Offre brute normalisée. Champs : titre, entreprise, lieu, description, url, url_employeur,
    date_publication (AAAA-MM-JJ ou ""), source, recherche, alternance_garantie, debut_connu, rome."""
    base = {"titre": "", "entreprise": "", "lieu": "", "description": "", "url": "", "url_employeur": "",
            "date_publication": "", "source": "", "recherche": "", "alternance_garantie": False,
            "debut_connu": "", "rome": [], "teletravail": False}
    base.update({k: v for k, v in champs.items() if v is not None})
    for k in ("titre", "entreprise", "lieu", "description", "url", "url_employeur", "date_publication"):
        base[k] = html.unescape(str(base[k] or "")).strip()
    sans_fin = RE_HF_FINAL.sub("", base["titre"])
    if RE_HF.search(sans_fin):  # « … (h/f) (H/F) » : mention ajoutée une deuxième fois par le site d'annonces
        base["titre"] = sans_fin
    return base
