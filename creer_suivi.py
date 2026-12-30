# -*- coding: utf-8 -*-
"""
creer_suivi.py : crée suivi_alternance_2027.xlsx (onglets Suivi, Entreprises cibles, Mode d'emploi).

  .venv\\Scripts\\python.exe creer_suivi.py              crée le fichier s'il n'existe pas
  .venv\\Scripts\\python.exe creer_suivi.py --maj-cibles  réécrit SEULEMENT l'onglet « Entreprises cibles »
                                                       à partir de entreprises_cibles.json (Suivi intact)

Le script ne remplace jamais un fichier de suivi existant.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.datavalidation import DataValidation

DOSSIER = Path(__file__).resolve().parent
FICHIER = DOSSIER / "suivi_alternance_2027.xlsx"
CIBLES_JSON = DOSSIER / "entreprises_cibles.json"
if not CIBLES_JSON.exists():  # modèle public fictif
    CIBLES_JSON = DOSSIER / "entreprises_cibles.exemple.json"
LIGNES_PRETES = 500  # lignes du Suivi déjà équipées de formules et de listes déroulantes

POLICE = "Arial"
BLEU_TETE = PatternFill("solid", fgColor="1F4E78")
JAUNE_SAISIE = PatternFill("solid", fgColor="FFF2CC")
GRIS_AUTO = PatternFill("solid", fgColor="EDEDED")
FIN = Side(style="thin", color="BFBFBF")
BORD = Border(left=FIN, right=FIN, top=FIN, bottom=FIN)

COLONNES_SUIVI = [  # intitulés exacts demandés
    ("Entreprise", 24), ("Poste", 40), ("Lien offre", 32), ("Localisation", 20),
    ("Date publication", 14), ("Note /5", 9), ("Statut", 26), ("Titre CV adapté", 55),
    ("Décideur 1 (Hiring Manager)", 30), ("Décideur 2 (VP/Directeur)", 30),
    ("Prise de parole récente (date + lien)", 45), ("Format e-mail", 26),
    ("Date candidature", 15), ("Relance", 13),
]
STATUTS = [
    "Repérée", "À vérifier", "Écartée", "Retenue", "Brouillon à relire", "Validée",
    "À compléter — portail", "À compléter — contact introuvable", "Envoyée — confirmée", "Relancée",
    "Réponse reçue", "Erreur",
]
STATUTS_CIBLES = ["À surveiller", "Offre publiée", "Candidature envoyée", "Écartée"]

COLONNES_CIBLES = [
    ("N°", 5), ("Entreprise", 24), ("Type", 16), ("Secteur", 22), ("Sites en Île-de-France", 34),
    ("Domaines visés", 30), ("Page alternance officielle", 45), ("Raison précise de la viser", 70),
    ("Calendrier de campagne", 30), ("Preuve (source datée)", 60), ("Confiance", 11),
    ("Vérifié le", 12), ("Statut veille", 18),
]


def entete(ws, colonnes) -> None:
    for i, (nom, largeur) in enumerate(colonnes, 1):
        c = ws.cell(1, i, nom)
        c.font = Font(name=POLICE, bold=True, color="FFFFFF")
        c.fill = BLEU_TETE
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        c.border = BORD
        ws.column_dimensions[c.column_letter].width = largeur
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "B2"


def feuille_listes(wb) -> None:
    ws = wb.create_sheet("Listes")
    ws["A1"], ws["B1"] = "Statuts (Suivi)", "Statuts (Cibles)"
    for i, s in enumerate(STATUTS, 2):
        ws.cell(i, 1, s)
    for i, s in enumerate(STATUTS_CIBLES, 2):
        ws.cell(i, 2, s)
    ws.sheet_state = "hidden"


def feuille_suivi(wb) -> None:
    ws = wb.active
    ws.title = "Suivi"
    entete(ws, COLONNES_SUIVI)
    derniere = LIGNES_PRETES + 1
    for r in range(2, derniere + 1):
        for col in range(1, len(COLONNES_SUIVI) + 1):
            c = ws.cell(r, col)
            c.font = Font(name=POLICE, size=10)
            c.border = BORD
            c.alignment = Alignment(vertical="top", wrap_text=col in (2, 8, 11))
            if col not in (8, 14):
                c.fill = JAUNE_SAISIE
        ws.cell(r, 8, f'=IF(B{r}="","",B{r}&" — Alternance 24 mois (septembre 2027)")').fill = GRIS_AUTO
        ws.cell(r, 14, f'=IF(M{r}="","",M{r}+7)').fill = GRIS_AUTO
        for col in (5, 13, 14):
            ws.cell(r, col).number_format = "DD/MM/YYYY"
    statut = DataValidation(type="list", formula1=f"=Listes!$A$2:$A${len(STATUTS) + 1}", allow_blank=True,
                            showErrorMessage=True, errorTitle="Statut", error="Choisir un statut de la liste.")
    note = DataValidation(type="whole", operator="between", formula1="1", formula2="5", allow_blank=True,
                          showErrorMessage=True, errorTitle="Note", error="Note entière de 1 à 5.")
    date_ok = DataValidation(type="date", operator="greaterThan", formula1="DATE(2025,1,1)", allow_blank=True,
                             showErrorMessage=True, errorTitle="Date", error="Saisir une date (JJ/MM/AAAA).")
    for dv, plages in ((statut, [f"G2:G{derniere}"]), (note, [f"F2:F{derniere}"]),
                       (date_ok, [f"E2:E{derniere}", f"M2:M{derniere}"])):
        ws.add_data_validation(dv)
        for plage in plages:
            dv.add(plage)
    ws.auto_filter.ref = f"A1:N{derniere}"
    ws["H1"].comment = Comment("Formule automatique : intitulé exact de l'offre (colonne Poste) "
                               "+ « — Alternance 24 mois (septembre 2027) ». Ne pas saisir.", "Suivi")
    ws["N1"].comment = Comment("Formule automatique : date de relance prévue = Date candidature + 7 jours. "
                               "Une seule relance, seulement si aucune réponse (même automatique).", "Suivi")
    ws["F1"].comment = Comment("Note de 1 à 5 attribuée APRÈS lecture de l'offre "
                               "(5 = forte correspondance, 3 = piste avec un écart important).", "Suivi")
    ws["L1"].comment = Comment("Format le plus probable (ex. prenom.nom@exemple.fr) : À VÉRIFIER soi-même "
                               "(Hunter.io / Apollo gratuit). Jamais d'envoi à une adresse non vérifiée.", "Suivi")


def feuille_cibles(wb, cibles: list[dict]) -> None:
    if "Entreprises cibles" in wb.sheetnames:
        del wb["Entreprises cibles"]
    ws = wb.create_sheet("Entreprises cibles", 1)
    entete(ws, COLONNES_CIBLES)
    for r, e in enumerate(cibles, 2):
        valeurs = [r - 1, e.get("entreprise"), e.get("type"), e.get("secteur"), e.get("sites_idf"),
                   e.get("domaines"), e.get("page_alternance"), e.get("raison"), e.get("calendrier"),
                   e.get("preuve"), e.get("confiance"), e.get("verifie_le"), e.get("statut", "À surveiller")]
        for col, v in enumerate(valeurs, 1):
            c = ws.cell(r, col, v)
            c.font = Font(name=POLICE, size=10)
            c.border = BORD
            c.alignment = Alignment(vertical="top", wrap_text=col not in (1, 11, 12))
        lien = e.get("page_alternance") or ""
        if lien.startswith("http"):
            ws.cell(r, 7).hyperlink = lien
            ws.cell(r, 7).font = Font(name=POLICE, size=10, color="0563C1", underline="single")
    fin = max(len(cibles) + 1, 2)
    dv = DataValidation(type="list", formula1=f"=Listes!$B$2:$B${len(STATUTS_CIBLES) + 1}", allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"M2:M{max(fin, 60)}")
    ws.auto_filter.ref = f"A1:M{fin}"
    note = fin + 2
    ws.cell(note, 2, "Lecture : « Page alternance officielle » = site carrières de l'employeur (à consulter "
                     "chaque semaine de janvier à mars 2027). « Preuve » = offre ou page officielle datée qui "
                     "montre que l'entreprise recrute des alternants dans ces domaines ; ce n'est pas une offre "
                     "ouverte pour septembre 2027.").font = Font(name=POLICE, size=9, italic=True)


def feuille_mode_emploi(wb) -> None:
    ws = wb.create_sheet("Mode d'emploi")
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 110
    lignes = [
        ("Fichier", "Suivi des candidatures d'alternance — Bac+5 IA & Big Data ESIEE-IT, 24 mois, septembre 2027, Île-de-France."),
        ("Cellules à remplir", "Fond jaune clair à la saisie : Entreprise, Poste, Lien offre, Localisation, Date publication, "
                               "Note /5, Statut, Décideurs, Prise de parole, Format e-mail, Date candidature."),
        ("Cellules automatiques", "Fond gris : « Titre CV adapté » et « Relance » (formules). Ne pas les écraser."),
        ("Statuts", " · ".join(STATUTS)),
        ("Règles", "1) Rien d'inventé dans le CV. 2) Date candidature seulement après confirmation d'envoi par la messagerie. "
                   "3) Une seule relance à J+7, dans le même fil, et seulement sans réponse (même automatique). "
                   "4) Jamais deux candidatures à la même entreprise pour le même poste. 5) Ne supprimer aucune ligne."),
        ("Veille automatique", "Double-cliquer sur lancer_veille.bat : les nouvelles offres (pré-note ≥ 3) arrivent "
                               "dans l'onglet Suivi avec le statut « À vérifier »."),
        ("", ""),
        ("EXEMPLE (ne pas recopier)", "Ligne fictive montrant le format attendu, uniquement ici :"),
        ("Entreprise", "Entreprise Exemple SA"),
        ("Poste", "Alternant Data Engineer (H/F)"),
        ("Lien offre", "https://carrieres.exemple.fr/offre/12345"),
        ("Localisation", "Guyancourt (78)"),
        ("Date publication", "15/02/2027"),
        ("Note /5", "4"),
        ("Statut", "Brouillon à relire"),
        ("Titre CV adapté (auto)", "Alternant Data Engineer (H/F) — Alternance 24 mois (septembre 2027)"),
        ("Décideur 1", "Prénom Nom — Head of Data (source : page LinkedIn publique, consultée le 20/02/2027)"),
        ("Décideur 2", "Prénom Nom — Directeur des systèmes d'information"),
        ("Prise de parole récente", "10/02/2027 — post sur la migration vers le cloud — https://..."),
        ("Format e-mail", "prenom.nom@exemple.fr (probable, à vérifier)"),
        ("Date candidature", "22/02/2027"),
        ("Relance (auto)", "01/03/2027"),
    ]
    for r, (a, b) in enumerate(lignes, 1):
        ws.cell(r, 1, a).font = Font(name=POLICE, bold=True, size=10)
        c = ws.cell(r, 2, b)
        c.font = Font(name=POLICE, size=10, italic=r >= 8)
        c.alignment = Alignment(wrap_text=True, vertical="top")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--maj-cibles", action="store_true", help="réécrire seulement l'onglet Entreprises cibles")
    a = p.parse_args()
    cibles = json.loads(CIBLES_JSON.read_text(encoding="utf-8")) if CIBLES_JSON.exists() else []

    if a.maj_cibles:
        if not FICHIER.exists():
            sys.exit("Le suivi n'existe pas encore : lancer creer_suivi.py sans option.")
        wb = load_workbook(FICHIER)
        feuille_cibles(wb, cibles)
    else:
        if FICHIER.exists():
            sys.exit(f"{FICHIER.name} existe déjà : je ne le remplace pas (utiliser --maj-cibles pour les cibles).")
        wb = Workbook()
        feuille_suivi(wb)
        feuille_cibles(wb, cibles)
        feuille_mode_emploi(wb)
        feuille_listes(wb)
    wb.calculation = CalcProperties(fullCalcOnLoad=True)  # Excel recalcule les formules à l'ouverture
    wb.save(FICHIER)
    print(f"OK : {FICHIER} ({len(cibles)} entreprise(s) cible(s))")


if __name__ == "__main__":
    main()
