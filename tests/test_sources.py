# -*- coding: utf-8 -*-
"""Parsing hors ligne : La Bonne Alternance (JSON de l'API) et HelloWork (page de résultats)."""

import json
from datetime import date

from conftest import FIXTURES

from alternance import config
from alternance.sources.hellowork import parser_page
from alternance.sources.lba import est_tech, parser_job


def jobs():
    return json.loads((FIXTURES / "lba_jobs.json").read_text(encoding="utf-8"))["jobs"]


def test_lba_offre_complete():
    o = parser_job(jobs()[0])
    assert o["titre"] == "Apprenti(e) Data Engineer"
    assert o["entreprise"] == "Exemple Data"
    assert "Versailles" in o["lieu"]
    assert o["url"].startswith("https://labonnealternance")
    assert o["date_publication"] == "2026-12-28"
    assert o["debut_connu"] == "2027-09-01"
    assert o["alternance_garantie"] is True
    assert "Durée : 24 mois." in o["description"] and "septembre 2027" in o["description"]
    assert "Niveau 7" in o["description"]
    assert est_tech(o)


def test_lba_offre_deleguee_ignoree():
    assert parser_job(jobs()[1]) is None


def test_lba_hors_informatique_filtree_et_debut_asap():
    o = parser_job(jobs()[2])
    assert o["debut_connu"] == "asap"
    assert not est_tech(o)


def test_lba_codes_rome_4_couverts():
    for code in ("M1805", "M1806", "M1802", "M1801", "M1810", "M1827", "M1852", "M1886", "M1403", "M1405", "E1104"):
        assert code in config.LBA_ROMES
    assert set(config.DEPARTEMENTS_IDF) == {"75", "77", "78", "91", "92", "93", "94", "95"}


def test_hellowork_cartes():
    h = (FIXTURES / "hellowork_resultats.html").read_text(encoding="utf-8")
    offres = parser_page(h, "alternance data", date(2026, 12, 30))
    assert len(offres) == 3
    o = offres[0]
    assert o["source"] == "hellowork"
    assert o["url"].startswith("https://www.hellowork.com/fr-fr/emplois/")
    assert o["titre"] and o["entreprise"] and "75" in o["lieu"]
    assert o["date_publication"] == "2026-12-27"
    assert all(x["alternance_garantie"] for x in offres)


def test_mention_hf_en_double_retiree_du_titre():
    from alternance.sources.base import offre
    assert offre(titre="Alternant solutions IA (h/f) (H/F)")["titre"] == "Alternant solutions IA (h/f)"
    assert offre(titre="Alternance Web Analyste (H/F) 35H (H/F)")["titre"] == "Alternance Web Analyste (H/F) 35H"
    assert offre(titre="Alternance Data (H/F)")["titre"] == "Alternance Data (H/F)"
