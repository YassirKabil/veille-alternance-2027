# -*- coding: utf-8 -*-
"""Tableau de bord : données (statuts, graphiques, titres de CV) et page autonome."""
import json
import re

import pytest

from alternance import dashboard, database
from alternance.veille import preparer
from conftest import brute


@pytest.fixture
def base_remplie(base):
    fiches, _ = preparer([
        brute(titre="Alternance Data Engineer", url="https://exemple.invalid/1"),
        brute(titre="Alternance Data Engineer", url="https://exemple.invalid/1b", source="hellowork"),
        brute(entreprise="Autre SA", titre="Alternance analyste SOC", url="https://exemple.invalid/2",
              description="Alternance en cybersécurité, 12 mois."),
        brute(entreprise="Refus SARL", titre="Alternance développeur Python", url="https://exemple.invalid/3"),
        brute(entreprise="Suivi SAS", titre="Alternance cloud", url="https://exemple.invalid/4")])
    with database.ouvrir(base) as c:
        ids = {f["entreprise"]: database.enregistrer_offre(c, f, "2026-12-30")[0] for f in fiches}
        database.decider(c, ids["Refus SARL"], "Écartée", "stage de 6 mois")
        database.remplacer_suivi(c, [
            dict(ligne=5, entreprise="Suivi SAS", poste="Alternance cloud", lien="https://exemple.invalid/4", lieu="Paris",
                 statut="Écartée"),
            dict(ligne=6, entreprise="Hors base", poste="Data", lien="", lieu="Paris", statut="Envoyée — confirmée",
                 date_candidature="2027-01-12", relance="2027-01-19"),
            dict(ligne=7, entreprise="Hors base 2", poste="IA", lien="", lieu="Paris", statut="Relancée",
                 date_candidature="2027-01-04", relance="2027-01-11"),
            dict(ligne=8, entreprise="Hors base 3", poste="IA", lien="", lieu="Paris", statut="Envoyée — confirmée",
                 date_candidature="2027-01-12", relance="2027-01-19")])
    return base


def par_entreprise(d):
    return {o["e"]: o for o in d["offres"]}


def test_une_offre_ecartee_en_base_ou_dans_le_suivi_est_marquee_ecartee(base_remplie):
    o = par_entreprise(dashboard.donnees(base_remplie))
    assert o["Refus SARL"]["st"] == "Écartée" and o["Refus SARL"]["ra"] == "stage de 6 mois"
    assert o["Suivi SAS"]["st"] == "Écartée"
    assert o["Autre SA"]["st"] == "Repérée (hors suivi)"


def test_les_indicateurs_et_graphiques_ignorent_les_offres_ecartees(base_remplie):
    d = dashboard.donnees(base_remplie)
    assert d["kpi"]["offres"] == 2 and d["kpi"]["ecartees"] == 2 and d["kpi"]["o2027"] == 1
    assert {s["s"]: s["n"] for s in d["graphiques"]["sources"]} == {"indeed": 2, "hellowork": 1}
    notes = d["graphiques"]["notes"]
    assert [n["note"] for n in notes] == [1, 2, 3, 4, 5]
    assert sum(n["n"] for n in notes) == 2


def test_la_courbe_des_candidatures_est_cumulee_par_date(base_remplie):
    d = dashboard.donnees(base_remplie)
    assert d["graphiques"]["envois"] == [{"d": "2027-01-04", "n": 1}, {"d": "2027-01-12", "n": 3}]
    assert d["kpi"]["envoyees"] == 3
    assert {s["st"]: s["n"] for s in d["graphiques"]["statuts"]} == {"Envoyée — confirmée": 2, "Relancée": 1, "Écartée": 1}


def test_sans_candidature_envoyee_la_courbe_est_vide(base):
    with database.ouvrir(base) as c:
        database.remplacer_suivi(c, [dict(ligne=5, entreprise="A", poste="B", lien="", lieu="", statut="À vérifier")])
    assert dashboard.donnees(base)["graphiques"]["envois"] == []


def test_le_titre_de_cv_reprend_l_intitule_exact_et_la_regle_du_titre(base_remplie):
    o = par_entreprise(dashboard.donnees(base_remplie))["Exemple SA"]
    assert o["tc"] == "Alternance Data Engineer — Alternance 24 mois (septembre 2027)"


def test_statuts_offres_par_identifiant(base_remplie):
    with database.ouvrir(base_remplie) as c:
        offres, suivi = database.offres(c), database.suivi(c)
    noms = {o["entreprise"]: o["id"] for o in offres}
    st = dashboard.statuts_offres(offres, suivi)
    assert st[noms["Suivi SAS"]] == "Écartée" and st[noms["Autre SA"]] == "Repérée (hors suivi)"


def test_le_calendrier_d_une_cible_ne_finit_pas_par_un_point(base, monkeypatch, tmp_path):
    # la page ajoute elle-même « . Page : … » : sinon « juin 2027.. Page »
    cibles = tmp_path / "cibles.json"
    cibles.write_text(json.dumps([{"entreprise": "Cible SA", "page_alternance": "https://exemple.invalid/c",
                                   "calendrier": "À surveiller en juin 2027. "}]), encoding="utf-8")
    monkeypatch.setattr(dashboard.config, "CIBLES_JSON", cibles)
    assert [c["cal"] for c in dashboard.donnees(base)["cibles"]] == ["À surveiller en juin 2027"]


def test_la_page_est_autonome_et_echappe_les_donnees(base, tmp_path):
    piege = "Alternance </script><script>alert(1)</script> data"
    fiches, _ = preparer([brute(titre=piege)])
    with database.ouvrir(base) as c:
        database.enregistrer_offre(c, fiches[0], "2026-12-30")
    page = dashboard.generer(base, tmp_path / "d.html").read_text(encoding="utf-8")
    bloc = re.search(r'<script type="application/json" id="donnees">(.*?)</script>', page, re.S).group(1)
    assert json.loads(bloc)["offres"][0]["t"] == fiches[0]["titre"]
    assert "alert(1)</script>" not in page
    # aucune ressource chargée depuis l'extérieur
    assert not re.search(r"""(?:src|href)\s*=\s*["']https?://""", page) and "@import" not in page and "url(http" not in page
    assert "default-src 'none'" in page
