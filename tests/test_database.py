# -*- coding: utf-8 -*-
"""SQLite source de vérité + synchronisation prudente vers le suivi Excel."""

from datetime import date

import pytest
from conftest import brute
from openpyxl import Workbook, load_workbook

from alternance import database, excel
from alternance.veille import preparer

ENTETES = ["Entreprise", "Poste", "Lien offre", "Localisation", "Date publication", "Note /5", "Statut",
           "Titre CV adapté", "Décideur 1", "Décideur 2", "Prise de parole", "Format e-mail", "Date candidature", "Relance"]


@pytest.fixture
def suivi(tmp_path):
    f = tmp_path / "suivi.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Suivi"
    ws.append(ENTETES)
    ws.append(["Exemple Énergie", "Alternance DATA Business Analyst", "https://exemple-energie.invalid/1", "La Défense", None, 4,
               "Envoyée — confirmée", '=IF(B2="","",B2&" — Alternance 24 mois (septembre 2027)")', "Mme X", "", "",
               "à vérifier", date(2026, 12, 20), '=IF(M2="","",M2+7)'])
    wb.save(f)
    return f


def enregistrer(base, offres):
    fiches, _ = preparer(offres)
    with database.ouvrir(base) as c:
        return [database.enregistrer_offre(c, f) for f in fiches], fiches


def test_offre_vue_deux_fois_n_est_pas_nouvelle_et_garde_ses_sources(base):
    (r1,), _ = enregistrer(base, [brute(url="https://a.invalid/1", source="indeed")])
    (r2,), _ = enregistrer(base, [brute(url="https://b.invalid/2", source="hellowork", titre="Data Engineer - Alternance")])
    assert r1[1] is True and r2[1] is False and r1[0] == r2[0]
    with database.ouvrir(base) as c:
        o = database.offres(c)[0]
    assert o["sources"] == ["hellowork", "indeed"]
    assert o["score_detail"] and o["note"] >= 4


def test_historique_des_notes(base):
    enregistrer(base, [brute(description="Alternance.")])
    enregistrer(base, [brute(description="Alternance 24 mois dès septembre 2027, Bac+5, Python, SQL.")])
    with database.ouvrir(base) as c:
        notes = [r["note"] for r in c.execute("SELECT note FROM scores ORDER BY rowid")]
    assert len(notes) == 2 and notes[0] < notes[1]


def test_alertes_et_sections(base):
    database.poser_alerte("offres", [{"a": 1}], base)
    database.poser_section("offres", "# Rapport", base)
    assert database.lire_alertes(base)["offres"] == [{"a": 1}]
    assert database.lire_sections(base)["offres"] == "# Rapport"
    database.vider_alertes(base)
    assert database.lire_alertes(base) == {}


def test_synchro_ajoute_sans_toucher_aux_lignes_existantes(base, suivi):
    enregistrer(base, [brute(entreprise="Exemple Data", url="https://n.invalid/1"),
                       brute(entreprise="Exemple Énergie", titre="Alternance DATA Business Analyst", lieu="La Défense (92)",
                             url="https://exemple-energie.invalid/1")])
    avant = [[c.value for c in r] for r in load_workbook(suivi)["Suivi"].iter_rows(min_row=2, max_row=2)]
    res = excel.synchroniser(3, fichier=suivi, base=base)
    assert res["erreur"] == "" and len(res["ajoutees"]) == 1
    ws = load_workbook(suivi)["Suivi"]
    assert [[c.value for c in r] for r in ws.iter_rows(min_row=2, max_row=2)] == avant  # ligne 2 intacte
    assert ws.cell(3, 1).value == "Exemple Data" and ws.cell(3, 7).value == "À vérifier"
    assert ws.cell(3, 8).value.startswith('=IF(B3=""') and ws.cell(3, 14).value == '=IF(M3="","",M3+7)'
    assert ws.max_row == 3
    assert excel.synchroniser(3, fichier=suivi, base=base)["ajoutees"] == []  # pas de doublon au 2e passage
    with database.ouvrir(base) as c:
        assert {s["statut"] for s in database.suivi(c)} == {"Envoyée — confirmée", "À vérifier"}


def test_excel_verrouille_rien_n_est_perdu(base, suivi, monkeypatch):
    enregistrer(base, [brute(entreprise="Exemple Data", url="https://n.invalid/1")])

    def verrouille(*a, **k):
        raise PermissionError("fichier ouvert")

    monkeypatch.setattr(excel, "load_workbook", verrouille)
    res = excel.synchroniser(3, fichier=suivi, base=base)
    assert "reportée" in res["erreur"] and res["en_attente"] == 1
    monkeypatch.undo()
    res2 = excel.synchroniser(3, fichier=suivi, base=base)  # veille suivante : Excel fermé
    assert len(res2["ajoutees"]) == 1


def test_import_unique_de_l_ancien_historique(base, tmp_path):
    h = tmp_path / "hist.json"
    h.write_text('{"https://old.invalid/1": "2026-12-21", "exemple|alternance data": "2026-12-21"}', encoding="utf-8")
    with database.ouvrir(base) as c:
        assert database.importer_historique(c, h) == 2
        assert database.importer_historique(c, h) == 0
        assert database.deja_vue_historique(c, "https://old.invalid/1", "")
