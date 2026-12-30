# -*- coding: utf-8 -*-
"""Dédoublonnage normalisé et flou : une même offre vue sur Indeed, LBA et PASS devient UNE fiche
qui garde tous ses liens sources.

Deux offres sont la même si :
  - leurs entreprises normalisées coïncident (ou l'une contient l'autre : « Allianz » / « Allianz France ») ;
  - leurs intitulés nettoyés (sans H/F, « alternance », ponctuation…) se ressemblent à 85 % ou plus ;
  - leurs villes ne se contredisent pas (même ville, même département, ou ville inconnue).
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from .analyse import normaliser

SUFFIXES = {"sa", "sas", "sasu", "sarl", "se", "group", "groupe", "france", "fr", "inc", "ltd", "the", "et", "de",
            "la", "le", "les", "du", "des", "cie", "co"}
MOTS_VIDES_TITRE = {"h", "f", "x", "hf", "fh", "alternance", "alternant", "alternante", "apprenti", "apprentie",
                    "apprentissage", "en", "contrat", "d", "de", "du", "la", "le", "les", "un", "une", "e", "m",
                    "2026", "2027", "2028", "2029", "mois", "24", "12", "36", "ans", "septembre", "rentree", "a",
                    "et", "ou", "pour", "the", "work", "study", "in", "of", "cdi", "temps", "plein"}


def entreprise_norm(e: str) -> str:
    mots = [m for m in normaliser(e).split() if m not in SUFFIXES]
    return " ".join(mots[:3])


def titre_norm(t: str) -> str:
    mots = [m for m in normaliser(t).split() if m not in MOTS_VIDES_TITRE and len(m) > 1]
    return " ".join(mots)


def ville(lieu: str) -> tuple[str, str]:
    """(ville normalisée, département) extraits d'un lieu libre."""
    l = normaliser(lieu)
    dep = ""
    m = re.search(r"\b(75|77|78|91|92|93|94|95)(\d{3})?\b", l)
    if m:
        dep = m.group(1)
    l = re.sub(r"\b\d+(e|er|eme)?\b", " ", l)
    l = re.sub(r"\b(france|ile de france|idf|arrondissement|cedex|hauts de seine|yvelines|essonne|val d oise|"
               r"val de marne|seine saint denis|seine et marne|paris \w+)\b", " ", l)
    mots = l.split()
    v = mots[0] if mots else ""
    if "paris" in mots:
        v, dep = "paris", dep or "75"
    elif "defense" in mots:
        v, dep = "la defense", dep or "92"
    return v, dep


def empreinte(o: dict) -> str:
    v, dep = ville(o.get("lieu", ""))
    return f"{entreprise_norm(o.get('entreprise', ''))}|{titre_norm(o.get('titre', ''))}|{v or dep}"


def similarite(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = sorted(a.split()), sorted(b.split())
    return max(SequenceMatcher(None, a, b).ratio(), SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio())


def meme_offre(a: dict, b: dict, seuil: float = 0.85) -> bool:
    ea, eb = entreprise_norm(a.get("entreprise", "")), entreprise_norm(b.get("entreprise", ""))
    if not ea or not eb or not (ea == eb or ea in eb or eb in ea or similarite(ea, eb) >= 0.9):
        return False
    if similarite(titre_norm(a.get("titre", "")), titre_norm(b.get("titre", ""))) < seuil:
        return False
    (va, da), (vb, db) = ville(a.get("lieu", "")), ville(b.get("lieu", ""))
    if va and vb and va != vb and not (da and da == db):
        return False
    return True


def fusionner(offres: list[dict], seuil: float = 0.85) -> list[dict]:
    """Regroupe les doublons. Chaque fiche garde la version la plus riche et la liste `liens` de toutes ses sources."""
    fiches: list[dict] = []
    for o in offres:
        lien = {"source": o.get("source", ""), "url": o.get("url", ""), "date": o.get("date_publication", "")}
        cible = None
        for f in fiches:
            if (o.get("url") and o["url"] in {l["url"] for l in f["liens"]}) or meme_offre(f, o, seuil):
                cible = f
                break
        if cible is None:
            fiches.append({**o, "liens": [lien]})
            continue
        if lien["url"] not in {l["url"] for l in cible["liens"]}:
            cible["liens"].append(lien)
        if len(o.get("description", "")) > len(cible.get("description", "")):  # garder le texte le plus complet
            for k in ("description", "debut_connu", "url_employeur"):
                if o.get(k):
                    cible[k] = o[k]
        cible["alternance_garantie"] = cible.get("alternance_garantie") or o.get("alternance_garantie")
        if not cible.get("date_publication") or (o.get("date_publication") and o["date_publication"] < cible["date_publication"]):
            cible["date_publication"] = o.get("date_publication") or cible.get("date_publication", "")
    for f in fiches:
        f["sources"] = sorted({l["source"] for l in f["liens"] if l["source"]})
        f["empreinte"] = empreinte(f)
    return fiches
