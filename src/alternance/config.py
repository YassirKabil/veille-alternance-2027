# -*- coding: utf-8 -*-
"""Chemins, réglages de recherche et lecture des secrets (fichiers locaux, jamais versionnés)."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from urllib.parse import quote

RACINE = Path(__file__).resolve().parents[2]


def fichier_ou_exemple(fichier: Path) -> Path:
    """Fichier personnel s'il existe, sinon son modèle public fictif (x.json -> x.exemple.json)."""
    exemple = fichier.with_name(f"{fichier.stem}.exemple{fichier.suffix}")
    return exemple if exemple.exists() and not fichier.exists() else fichier


# --- Fichiers du projet -------------------------------------------------------------------
FICHIER_SUIVI = RACINE / "suivi_alternance_2027.xlsx"
DOSSIER_EXPORTS = RACINE / "exports"
DOSSIER_LOGS = RACINE / "logs"
DOSSIER_DATA = RACINE / "data"
BASE = DOSSIER_DATA / "alternance.db"
RAPPORT = RACINE / "dernier_rapport.md"
DASHBOARD = RACINE / "dashboard.html"
HISTORIQUE_ANCIEN = RACINE / "historique_veille.json"   # importé une fois dans SQLite
CANDIDATURES = RACINE / "candidatures"
CV_DIR = RACINE / "cv"
CIBLES_JSON = fichier_ou_exemple(RACINE / "entreprises_cibles.json")
ETAT_CIBLES = RACINE / "etat_cibles.json"
RAPPELS = fichier_ou_exemple(RACINE / "rappels_calendrier.json")
FICHIER_WEBHOOKS = RACINE / "webhooks_discord.json"
FICHIER_WEBHOOK = RACINE / "webhook_discord.txt"
FICHIER_CLE_LBA = RACINE / "cle_lba.txt"

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) veille-alternance-perso/3.0"
UA_NAVIGATEUR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                 "Chrome/131.0 Safari/537.36")

# --- Seuils --------------------------------------------------------------------------------
NOTE_CV = 4             # pré-note minimale pour pré-générer un CV
NOTE_PRIORITAIRE = 4    # salon #offres-prioritaires
NOTE_ALERTE_CIBLE = 3   # Thales, Safran, BPCE, Doctolib : alerte dès 3/5
SEUIL_SUIVI = 3         # ajout automatique au suivi Excel
MAX_CV_PAR_VEILLE = 8
SUFFIXE_TITRE = " — Alternance 24 mois (septembre 2027)"   # titre du CV (règle 5)
DEBUT_VISE = date(2027, 8, 1)
RENTREE = date(2027, 9, 1)

# --- Indeed (python-jobspy) ------------------------------------------------------------------
MOTS_CLES = [
    "alternance data engineer", "alternance data scientist", "alternance data analyst",
    "alternance intelligence artificielle", "alternance machine learning", "alternance big data",
    "alternance développeur python", "alternance automatisation", "alternance devops", "alternance cloud",
    "alternance cybersécurité", "alternance administrateur systèmes réseaux", "apprentissage data",
    "alternance ingénieur IA",
]
ENTREPRISES_BLOQUEES = {
    "Thales": r"\bthales\b",
    "Safran": r"\bsafran\b",
    "BPCE": r"\b(bpce|natixis|banque populaire|caisse d.?epargne|oney|bred)\b",
    "Doctolib": r"\bdoctolib\b",
}
MOTS_ENTREPRISES = [f"{n} {m}" for n in ENTREPRISES_BLOQUEES for m in ("alternance", "apprentissage")]
LIEU_INDEED = "Île-de-France"
RAYON_MILES = 50
RESULTATS_INDEED = 60
INDEED_TRAVAILLEURS = 3     # requêtes Indeed en parallèle
PAUSE_INDEED_S = 3          # pause de politesse par travailleur

# --- LinkedIn (mode léger) ------------------------------------------------------------------
# 2 requêtes ciblées d'une seule page chacune, précédées d'une sonde : au premier 429, arrêt net.
LINKEDIN_MOTS = [
    'alternance (data OR IA OR "intelligence artificielle" OR python OR "machine learning")',
    'alternance (cloud OR devops OR cybersécurité OR informatique OR développeur)',
]
LIEU_LINKEDIN = "Paris, Île-de-France, France"
LINKEDIN_RESULTATS = 25     # une seule page par requête
LINKEDIN_PAUSE_INITIALE_S = (2, 5)
LINKEDIN_PAUSE_S = (8, 15)

# --- La Bonne Alternance (API de l'État) -----------------------------------------------------
LBA_URL = "https://api.apprentissage.beta.gouv.fr/api/job/v1/search"
# Depuis le ROME 4.0, les offres d'informatique portent des codes M18xx détaillés (M1827, M1852,
# M1886…) et la data M1403 / M1405 : les anciens M1801-M1810 seuls ne remontaient presque rien.
LBA_ROMES = [f"M18{i:02d}" for i in range(1, 100)] + ["M1403", "M1405", "E1104"]
LBA_RNCP = ["RNCP39425"]    # titre visé (Expert en ingénierie informatique)
DEPARTEMENTS_IDF = ["75", "77", "78", "91", "92", "93", "94", "95"]
LBA_CENTRES = {             # recherches géographiques sans code métier, filtrées ensuite en local
    "Paris": (48.8566, 2.3522), "La Défense": (48.8918, 2.2380), "Versailles / Yvelines": (48.8049, 2.1204),
    "Saclay / Vélizy": (48.7500, 2.1800), "Pontoise / Cergy": (49.0500, 2.0800),
}
LBA_RAYON_KM = 15

# --- PASS (fonction publique) ---------------------------------------------------------------
PASS_BASE = "https://www.pass.fonction-publique.gouv.fr"
_PASS_FILTRE = ("/recherche-offre?field_type_de_contrat_value%5Bapprentissage%5D=apprentissage"
                "&field_region_target_id%5B856%5D=856")
PASS_RECHERCHES = {"SI, réseau, IA (IDF)": _PASS_FILTRE + "&field_domaine_d_activite_target_id%5B1107%5D=1107"
                   "&loadall=Rechercher+toutes+les+offres&items_per_page=48&page={page}"}
for _mot in ("data", "informatique", "cyber", "intelligence artificielle", "développeur"):
    PASS_RECHERCHES[f"mot-clé « {_mot} » (IDF)"] = (
        _PASS_FILTRE + "&combine=" + quote(_mot) + "&loadall=Rechercher+toutes+les+offres&items_per_page=48&page={page}")

# --- HelloWork (pages publiques de résultats) ------------------------------------------------
HELLOWORK_URL = "https://www.hellowork.com/fr-fr/emploi/recherche.html"
HELLOWORK_MOTS = ["alternance data", "alternance intelligence artificielle", "alternance développeur",
                  "alternance informatique", "alternance cybersécurité", "alternance cloud devops"]
HELLOWORK_PAGES = 2
PAUSE_HELLOWORK_S = 2

# --- Proximité géographique (scoring) --------------------------------------------------------
PROCHE = r"\b(78\d{3}|yvelines|versailles|v[ée]lizy|guyancourt|saint-quentin|montigny|plaisir|[ée]lancourt|" \
         r"trappes|poissy|saint-germain|chatou|le chesnay|buc|jouy-en-josas|bougival|les mureaux|mantes|" \
         r"rambouillet|la d[ée]fense|puteaux|courbevoie|nanterre|rueil|suresnes|saint-cloud|boulogne|issy|" \
         r"s[eè]vres|meudon|levallois|neuilly|clichy|colombes|92\d{3}|hauts-de-seine|pontoise|cergy)\b"
PARIS = r"\bparis\b|\b75\d{3}\b"


def lire_secret(fichier: Path, variable: str = "") -> str:
    """Première ligne non commentée d'un fichier local (ou variable d'environnement)."""
    if variable and os.environ.get(variable, "").strip():
        return os.environ[variable].strip()
    if not fichier.exists():
        return ""
    for ligne in fichier.read_text(encoding="utf-8-sig").splitlines():
        if ligne.strip() and not ligne.strip().startswith("#"):
            return ligne.strip()
    return ""


def cle_lba() -> str:
    return lire_secret(FICHIER_CLE_LBA, "LBA_API_KEY")
