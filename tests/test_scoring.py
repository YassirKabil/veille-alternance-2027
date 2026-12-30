# -*- coding: utf-8 -*-
"""Tri des offres et notation transparente /5."""

from conftest import brute

from alternance.analyse import raison_ecart, reperes
from alternance.scoring import noter, resume


def note(o):
    return noter(o, reperes(o))


def test_offre_ideale_vaut_5_et_detail_explique():
    o = brute(titre="Alternance Data Engineer (septembre 2027) H/F", lieu="Guyancourt (78)")
    n, detail = note(o)
    assert n == 5
    criteres = {c for c, _, _ in detail}
    assert {"Base", "Domaine", "Rentrée", "Durée", "Niveau", "Technique", "Lieu"} <= criteres
    assert all(isinstance(p, float) and e for _, p, e in detail)


def test_total_du_detail_correspond_a_la_note():
    o = brute(titre="Apprenti développeur Python", description="Contrat d'apprentissage en 2027.", lieu="Lyon")
    n, detail = note(o)
    total = sum(p for _, p, _ in detail)
    assert n == max(1, min(5, int(total + 0.5)))


def test_arrondi_au_demi_point_superieur():
    # base 1 + domaine 1 + « 2027 » cité 0,5 + 24 mois 1 + master 0,5 = 4,0 -> 4
    o = brute(titre="Alternance Data Analyst", description="Démarrage en 2027, 24 mois, master.", lieu="Lyon")
    n, detail = note(o)
    assert sum(p for _, p, _ in detail) == 4.0 and n == 4
    # + compétence Python du profil 0,5 = 4,5 -> arrondi au demi-point supérieur : 5 (round() aurait donné 4)
    o2 = brute(titre="Alternance Data Analyst", description="Démarrage en 2027, 24 mois, master, Python.", lieu="Lyon")
    n2, d2 = note(o2)
    assert sum(p for _, p, _ in d2) == 4.5 and n2 == 5


def test_domaine_seulement_dans_la_description_plafonne_a_2():
    o = brute(titre="Alternance assistant(e) commercial(e)",
              description="Alternance 24 mois dès septembre 2027 avec des outils data, Bac+5.")
    n, detail = note(o)
    assert n <= 2
    assert any("plafonnée" in e for _, _, e in detail)


def test_debut_avant_septembre_2027_baisse_la_note_sans_ecarter():
    o = brute(titre="Alternance Data Engineer", description="Poste à pourvoir dès que possible, 24 mois, Bac+5, Python, SQL.")
    assert raison_ecart(o) == ""
    n, detail = note(o)
    assert any(c == "Rentrée" and p < 0 for c, p, _ in detail)
    assert n <= 3


def test_entreprise_cible_prioritaire_bonus():
    o = brute(titre="Alternance Data Engineer", entreprise="Thales SIX GTS France", description="Alternance data.")
    _, detail = note(o)
    assert any(c == "Cible" and p > 0 for c, p, _ in detail)


def test_resume_cite_les_criteres_les_plus_forts():
    _, detail = note(brute(titre="Alternance Data Engineer (septembre 2027)"))
    assert "septembre 2027" in resume(detail)


def test_ecarts_ecole_stage_hors_idf_et_senior():
    assert "École" in raison_ecart(brute(entreprise="OpenClassrooms"))
    assert "Stage" in raison_ecart(brute(titre="Stage Data Analyst", description="Stage ou contrat en alternance."))
    assert "Hors Île-de-France" in raison_ecart(brute(lieu="Lyon (69)"))
    assert "Pas d'alternance" in raison_ecart(brute(titre="Data Engineer", description="CDI, 3 ans d'expérience."))
    assert "Cabinet" in raison_ecart(brute(entreprise="Randstad"))
    assert raison_ecart(brute()) == ""


def test_faux_amis_hors_informatique():
    from alternance.analyse import domaines
    assert domaines("Apprenti(e) – Analyste thématique – Zone RUSSIE") == []
    assert domaines("DEVELOPPEUR FONCIER (H/F)") == []
    assert domaines("Alternance développeur commercial") == []
    assert "Data / Big Data" in domaines("Alternance Data Analyst")
    assert "Data / Big Data" in domaines("Alternance Business Analyst")
    assert "Data / Big Data" in domaines("Apprenti analyste SOC")
    assert "Développement Python" in domaines("Alternance Développeur Python")
    assert "Développement Python" in domaines("Apprentie développeuse web")
    assert "Data / Big Data" in domaines("Analyste d'étude informatique (H/F)")
    assert "Data / Big Data" in domaines("Alternance - Web Analyst H/F")
    assert "Cybersécurité" in domaines("Assistant Analyste Vulnérabilités")
