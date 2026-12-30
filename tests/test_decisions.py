# -*- coding: utf-8 -*-
"""Décisions sur les offres : stage caché dans la description, statut écrit dans Excel ET SQLite, décision conservée."""

import pytest
from conftest import brute
from openpyxl import Workbook, load_workbook

from alternance import database, excel
from alternance.analyse import raison_ecart
from alternance.veille import preparer, renoter

STAGE = ("Intégrez le Data Lab en qualité de Data Scientist stagiaire. Durée du stage : 6 mois. Python, SQL. "
         "Nos collaborateurs participent à l'éducation financière de jeunes en apprentissage.")


def test_stage_cache_dans_la_description_est_ecarte():
    o = brute(titre="Data Scientist – DataLab Inspection et Audit", description=STAGE)
    assert raison_ecart(o) == "Stage, pas une alternance"


def test_stage_ou_alternance_reste_retenu():
    o = brute(titre="Data Engineer", description="Poste ouvert en stage ou alternance. Durée du stage : 6 mois. Contrat en alternance de 24 mois.")
    assert raison_ecart(o) == ""
    assert raison_ecart(brute(titre="Data Engineer - Alternance", description=STAGE)) == ""


def _suivi(tmp_path, offre):
    wb = Workbook()
    ws = wb.active
    ws.title = "Suivi"
    ws.append(["Entreprise", "Poste", "Lien offre", "Localisation", "Date publication", "Note /5", "Statut", "Titre CV adapté"])
    ws.append([offre["entreprise"], offre["titre"], offre["url"], offre["lieu"], None, 4, "À vérifier", '=B2&" x"'])
    ws.append(["Autre SA", "Alternance DevOps", "https://exemple.invalid/9", "Paris", None, 3, "À vérifier", '=B3&" x"'])
    listes = wb.create_sheet("Listes")
    for i, s in enumerate(["Statuts (Suivi)", "Repérée", "À vérifier", "Écartée", "Brouillon à relire"], 1):
        listes.cell(i, 1, s)
    f = tmp_path / "suivi.xlsx"
    wb.save(f)
    return f


@pytest.fixture
def cas(tmp_path, base):
    fiches, _ = preparer([brute()])
    with database.ouvrir(base) as c:
        database.enregistrer_offre(c, fiches[0], "2026-12-30")
    return _suivi(tmp_path, fiches[0]), base, fiches[0]


def test_statut_ecrit_dans_excel_et_sqlite(cas):
    fichier, base, _ = cas
    excel.definir_statut(2, "Écartée", "Poste hors informatique", entreprise="Exemple", fichier=fichier, base=base)
    ws = load_workbook(fichier)["Suivi"]
    assert ws.cell(2, 7).value == "Écartée" and "Poste hors informatique" in ws.cell(2, 7).comment.text
    assert ws.max_row == 3 and ws.cell(2, 8).value == '=B2&" x"'      # aucune ligne supprimée, formule intacte
    assert ws.cell(3, 7).value == "À vérifier"                        # les autres lignes ne bougent pas
    with database.ouvrir(base) as c:
        assert database.offres(c) == []
        o = database.offres(c, "ecartee")[0]
        assert o["raison_ecart"] == "Poste hors informatique" and o["decision"]["statut"] == "Écartée"
        assert database.suivi(c)[0]["statut"] == "Écartée"


def test_decision_conservee_a_la_veille_suivante(cas):
    fichier, base, fiche = cas
    excel.definir_statut(2, "Écartée", "Stage de 6 mois", entreprise="Exemple", fichier=fichier, base=base)
    with database.ouvrir(base) as c:
        _, nouvelle = database.enregistrer_offre(c, fiche, "2027-01-04")
        assert not nouvelle
        assert database.offres(c, "ecartee")[0]["raison_ecart"] == "Stage de 6 mois"
    renoter(base)
    with database.ouvrir(base) as c:
        assert len(database.offres(c, "ecartee")) == 1
    excel.definir_statut(2, "À vérifier", "Date de début non précisée", entreprise="Exemple", fichier=fichier, base=base)
    with database.ouvrir(base) as c:                                   # une décision peut être annulée
        assert database.offres(c)[0]["decision"]["raison"] == "Date de début non précisée"


def test_mauvaise_ligne_ou_statut_inconnu_refuses(cas):
    fichier, base, _ = cas
    with pytest.raises(ValueError):
        excel.definir_statut(3, "Écartée", "x", entreprise="Exemple", fichier=fichier, base=base)
    with pytest.raises(ValueError):
        excel.definir_statut(2, "Poubelle", "x", entreprise="Exemple", fichier=fichier, base=base)
    assert load_workbook(fichier)["Suivi"].cell(2, 7).value == "À vérifier"
