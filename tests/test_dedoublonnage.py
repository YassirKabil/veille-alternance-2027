# -*- coding: utf-8 -*-
"""Dédoublonnage normalisé et flou entre sources."""

from conftest import brute

from alternance.dedoublonnage import entreprise_norm, fusionner, meme_offre, titre_norm, ville


def test_normalisation():
    assert entreprise_norm("Allianz France SA") == "allianz"
    assert titre_norm("Alternance - Data Engineer (H/F) septembre 2027") == "data engineer"
    assert ville("Paris 15e (75)") == ("paris", "75")
    assert ville("La Défense - 92, France")[0] == "la defense"


def test_meme_offre_vue_sur_trois_sources_devient_une_fiche():
    a = brute(titre="Alternance Data Engineer H/F", entreprise="Allianz France", lieu="Paris (75)",
              url="https://fr.indeed.com/viewjob?jk=1", source="indeed")
    b = brute(titre="Data Engineer en alternance", entreprise="ALLIANZ", lieu="75008 Paris, France",
              url="https://labonnealternance.invalid/2", source="labonnealternance", description="x" * 900)
    c = brute(titre="Alternant(e) Data Engineer - F/H", entreprise="Allianz SE", lieu="Paris - 75",
              url="https://www.hellowork.com/fr-fr/emplois/3.html", source="hellowork")
    fiches = fusionner([a, b, c])
    assert len(fiches) == 1
    f = fiches[0]
    assert f["sources"] == ["hellowork", "indeed", "labonnealternance"]
    assert len(f["liens"]) == 3
    assert f["description"] == "x" * 900  # le texte le plus complet est gardé


def test_villes_differentes_ne_fusionnent_pas():
    a = brute(entreprise="Orange", titre="Alternance Data Analyst", lieu="Paris (75)")
    b = brute(entreprise="Orange", titre="Alternance Data Analyst", lieu="Rennes (35)", url="https://x.invalid/2")
    assert not meme_offre(a, b)


def test_postes_differents_ne_fusionnent_pas():
    a = brute(entreprise="Orange", titre="Alternance Data Analyst")
    b = brute(entreprise="Orange", titre="Alternance Ingénieur Cybersécurité SOC", url="https://x.invalid/2")
    assert not meme_offre(a, b)
    assert len(fusionner([a, b])) == 2


def test_meme_lien_toujours_fusionne():
    a = brute(url="https://x.invalid/1", titre="Alternance Data")
    b = brute(url="https://x.invalid/1", titre="Tout autre intitulé", entreprise="Autre")
    assert len(fusionner([a, b])) == 1
