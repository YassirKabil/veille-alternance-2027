# -*- coding: utf-8 -*-
"""Relances dues dans suivi_alternance_2027.xlsx (lecture seule, jamais enregistré ici).

Relance due : statut (G) commençant par « Envoyée » et date de relance (N, sinon M + 7 jours) <= aujourd'hui.
Une fois la relance faite, passer le statut à « Relancée » : l'alerte s'arrête. Personne n'est relancé
automatiquement : le script prépare seulement la liste.
"""

from __future__ import annotations

import argparse
import re
from datetime import date, datetime, timedelta

from . import config, database
from .journal import configurer, log

L = log("relances")

DELAI_DEFAUT = 7
COL = {"entreprise": 1, "poste": 2, "lien": 3, "statut": 7, "candidature": 13, "relance": 14}


def _jour(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(v.strip(), fmt).date()
            except ValueError:
                pass
    return None


def date_relance(valeur_n, date_m: date | None) -> date | None:
    """Date en N si c'est une vraie date ; sinon M + délai de la formule (7 jours par défaut)."""
    d = _jour(valeur_n)
    if d:
        return d
    if date_m is None:
        return None
    delai = DELAI_DEFAUT
    if isinstance(valeur_n, str) and valeur_n.startswith("="):
        m = re.search(r"\+\s*(\d+)", valeur_n)
        delai = int(m.group(1)) if m else DELAI_DEFAUT
    return date_m + timedelta(days=delai)


def analyser_feuille(ws, aujourd_hui: date) -> tuple[list[dict], list[dict]]:
    """Retourne (relances dues, candidatures envoyées sans date de candidature)."""
    dues, sans_date = [], []
    for r in range(2, ws.max_row + 1):
        ent = str(ws.cell(r, COL["entreprise"]).value or "").strip()
        poste = str(ws.cell(r, COL["poste"]).value or "").strip()
        statut = str(ws.cell(r, COL["statut"]).value or "").strip()
        if not (ent or poste) or not statut.lower().startswith("envoy"):
            continue
        m = _jour(ws.cell(r, COL["candidature"]).value)
        d = date_relance(ws.cell(r, COL["relance"]).value, m)
        info = {"ligne": r, "entreprise": ent, "poste": poste, "statut": statut,
                "lien": str(ws.cell(r, COL["lien"]).value or ""),
                "date_candidature_fr": f"{m:%d/%m/%Y}" if m else ""}
        if d is None:
            sans_date.append(info)
        elif d <= aujourd_hui:
            dues.append({**info, "date_relance": d.isoformat(), "date_relance_fr": f"{d:%d/%m/%Y}",
                         "retard": (aujourd_hui - d).days})
    dues.sort(key=lambda x: -x["retard"])
    return dues, sans_date


def section_rapport(dues: list[dict], sans_date: list[dict], aujourd_hui: date, erreur: str = "") -> str:
    L = [f"Vérifié le {datetime.now():%d/%m/%Y %H:%M} (relance = date de candidature + 7 jours).", ""]
    if erreur:
        L.append(f"⚠️ {erreur}")
    elif dues:
        L += [f"**⏰ {len(dues)} relance(s) à faire** (une seule relance par candidature, puis statut « Relancée ») :", "",
              "| Entreprise | Poste | Candidature | Relance prévue | Retard | Ligne du suivi |", "|---|---|---|---|---|---|"]
        for x in dues:
            retard = "aujourd'hui" if x["retard"] == 0 else f"{x['retard']} j"
            L.append(f"| {x['entreprise'].replace('|', '/')} | {x['poste'].replace('|', '/')} | {x['date_candidature_fr']} | "
                     f"{x['date_relance_fr']} | {retard} | {x['ligne']} |")
    else:
        L.append(f"Aucune relance due au {aujourd_hui:%d/%m/%Y}.")
    if sans_date:
        L += ["", "Candidatures « Envoyée » sans date de candidature (colonne M vide, relance incalculable) :", ""]
        L += [f"- ligne {x['ligne']} : {x['entreprise']} — {x['poste']}" for x in sans_date]
    return "\n".join(L)


def verifier(aujourd_hui: date | None = None) -> tuple[list[dict], list[dict], str]:
    from openpyxl import load_workbook
    aujourd_hui = aujourd_hui or date.today()
    if not config.FICHIER_SUIVI.exists():
        return [], [], f"{config.FICHIER_SUIVI.name} introuvable."
    try:
        wb = load_workbook(config.FICHIER_SUIVI)  # lecture seule de fait : jamais enregistré ici
    except PermissionError:
        return [], [], f"Impossible de lire {config.FICHIER_SUIVI.name} (fichier verrouillé) : relances non vérifiées."
    dues, sans_date = analyser_feuille(wb["Suivi"], aujourd_hui)
    return dues, sans_date, ""


def essai() -> int:
    """Test à blanc : copie EN MÉMOIRE du suivi + 5 lignes fictives. Rien n'est enregistré."""
    from openpyxl import load_workbook
    aujourd_hui = date.today()
    ws = load_workbook(config.FICHIER_SUIVI)["Suivi"]
    ligne = 2
    while ws.cell(ligne, 1).value or ws.cell(ligne, 2).value:
        ligne += 1
    cas = [  # (entreprise, statut, date de candidature, attendu)
        ("ESSAI Alpha", "Envoyée — confirmée", aujourd_hui - timedelta(days=10), "due, retard 3 j"),
        ("ESSAI Beta", "Envoyée — confirmée", aujourd_hui - timedelta(days=7), "due aujourd'hui"),
        ("ESSAI Gamma", "Envoyée — confirmée", aujourd_hui - timedelta(days=2), "pas encore due"),
        ("ESSAI Delta", "Brouillon à relire", aujourd_hui - timedelta(days=30), "ignorée (pas envoyée)"),
        ("ESSAI Epsilon", "Envoyée — confirmée", None, "signalée sans date"),
    ]
    for i, (ent, statut, m, _) in enumerate(cas):
        r = ligne + i
        ws.cell(r, 1, ent)
        ws.cell(r, 2, "Poste fictif de test")
        ws.cell(r, 7, statut)
        ws.cell(r, 13, m)
        ws.cell(r, 14, f'=IF(M{r}="","",M{r}+7)')
    dues, sans_date = analyser_feuille(ws, aujourd_hui)
    dues_essai = {x["entreprise"]: x["retard"] for x in dues if x["entreprise"].startswith("ESSAI")}
    sans_essai = [x["entreprise"] for x in sans_date if x["entreprise"].startswith("ESSAI")]
    ok = dues_essai == {"ESSAI Alpha": 3, "ESSAI Beta": 0} and sans_essai == ["ESSAI Epsilon"]
    L.info(f"Test à blanc des relances (lignes fictives {ligne} à {ligne + len(cas) - 1}, en mémoire seulement) :")
    for ent, statut, m, attendu in cas:
        trouve = (f"due, retard {dues_essai[ent]} j" if ent in dues_essai else
                  "signalée sans date" if ent in sans_essai else "non due / ignorée")
        L.info(f"   {ent:14} {statut:22} candidature {m:%d/%m/%Y}  attendu : {attendu:22} obtenu : {trouve}"
              if m else f"   {ent:14} {statut:22} candidature —           attendu : {attendu:22} obtenu : {trouve}")
    vraies = [x for x in dues if not x["entreprise"].startswith("ESSAI")]
    L.info(f"Relances réelles dues aujourd'hui dans le suivi : {len(vraies)}")
    L.info("RÉSULTAT : OK" if ok else "RÉSULTAT : ÉCHEC")
    L.info("\nAperçu de la section du rapport (non écrite) :\n" + section_rapport(dues, sans_date, aujourd_hui))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Relances dues dans le suivi des candidatures")
    p.add_argument("--essai", action="store_true", help="test à blanc avec des lignes fictives en mémoire")
    a = p.parse_args(argv)
    configurer()
    if a.essai:
        return essai()
    aujourd_hui = date.today()
    dues, sans_date, erreur = verifier(aujourd_hui)
    database.poser_section("relances", section_rapport(dues, sans_date, aujourd_hui, erreur))
    database.poser_alerte("relances", dues)
    L.info(erreur or f"Relances dues : {len(dues)} ; envoyées sans date : {len(sans_date)}.")
    return 0
