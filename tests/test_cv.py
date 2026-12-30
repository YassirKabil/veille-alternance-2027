# -*- coding: utf-8 -*-
"""Garde-fous du CV : titre imposé, socle validé, mots interdits, badges, profil."""

import json
import re

import pytest

from alternance import config
from alternance import cv_generator as cv


def test_titre_exact_et_badges():
    d = cv.charger()
    h = cv.construire_html(d, "Apprenti(e) Data Scientist", "data_ia")
    assert "<h1>Apprenti(e) Data Scientist — Alternance 24 mois (septembre 2027)</h1>" in h
    assert h.count("<span class=badge>") == d["competences"].get("nb_principales", 8)
    assert "{{" not in h


def test_aucun_mot_interdit_dans_les_4_profils():
    d = cv.charger()
    for p in cv.PROFILS:
        cv.verifier_contenu(cv.construire_html(d, "Alternance Data Engineer", p))  # ne lève rien


def test_mot_interdit_refuse():
    with pytest.raises(cv.ErreurCV):
        cv.verifier_contenu("<p>Développeur Java</p>")
    with pytest.raises(cv.ErreurCV):
        cv.verifier_contenu("<p>React et Python</p>")
    with pytest.raises(cv.ErreurCV):
        cv.verifier_contenu("<p>Diplôme d'Ingénieur</p>")


def test_intitule_interdit_bloque_la_generation(tmp_path):
    with pytest.raises(cv.ErreurCV):
        cv.generer("Alternance Développeur Java", "dev_python", tmp_path / "cv.pdf")
    assert not (tmp_path / "cv.pdf").exists()


def test_competence_hors_socle_refusee(tmp_path):
    d = json.loads(cv.DONNEES.read_text(encoding="utf-8"))
    d["competences"]["ordre"]["data_ia"] = d["competences"]["ordre"]["data_ia"] + ["Kubernetes expert"]
    f = tmp_path / "cv.json"
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(cv.ErreurCV):
        cv.charger(f)


def test_bachelor_reste_factuel():
    h = re.sub(r"<[^>]+>", " ", cv.construire_html(cv.charger(), "Alternance Data", "data_ia"))
    assert not re.search(r"\badmis\b|\badmissible\b", h, re.I)


def test_choix_du_profil():
    assert cv.choisir_profil("Alternance Ingénieur Cloud DevOps") == "cloud_devops"
    assert cv.choisir_profil("Apprenti analyste SOC cybersécurité") == "cyber_it"
    assert cv.choisir_profil("Alternance Data Scientist") == "data_ia"
    assert cv.choisir_profil("Alternance") == "data_ia"


def test_eligibilite_pre_generation():
    assert cv.eligible({"note": 5})[0]
    assert not cv.eligible({"note": 3})[0]
    assert not cv.eligible({"note": 5, "debut_avant": True})[0]
    assert not cv.eligible({"note": 5, "passee": True})[0]


def test_modele_une_colonne_palette():
    m = (config.CV_DIR / "modele_cv.html").read_text(encoding="utf-8")
    assert "#1B2A41" in m and "#2F5D8C" in m and "@page { size: A4" in m


def test_github_affiche_seulement_si_rempli():
    d = cv.charger()
    d["identite"]["github_url"] = ""
    assert "github.com" not in cv.construire_html(d, "Alternance Data", "data_ia")
    d["identite"]["github_url"] = "https://github.com/exemple-compte/"
    h = cv.construire_html(d, "Alternance Data", "data_ia")
    assert '<a href="https://github.com/exemple-compte">github.com/exemple-compte</a>' in h
    assert "{{" not in h


def test_github_invalide_refuse():
    d = cv.charger()
    for mauvais in ("github", "javascript:alert(1)", "https://exemple.invalid/x", 'https://github.com/a"onclick="x'):
        d["identite"]["github_url"] = mauvais
        with pytest.raises(cv.ErreurCV):
            cv.construire_html(d, "Alternance Data", "data_ia")


def test_exemple_public_utilise_sans_donnees_perso(tmp_path):
    """Sur un clone public (sans cv_master.json), le générateur se rabat sur le fichier d'exemple fictif."""
    (tmp_path / "x.exemple.json").write_text("{}", encoding="utf-8")
    assert config.fichier_ou_exemple(tmp_path / "x.json").name == "x.exemple.json"
    (tmp_path / "x.json").write_text("{}", encoding="utf-8")
    assert config.fichier_ou_exemple(tmp_path / "x.json").name == "x.json"
    d = cv.charger(config.CV_DIR / "cv_master.exemple.json")
    for p in cv.PROFILS:
        cv.verifier_contenu(cv.construire_html(d, "Alternance Data Engineer", p))


PDF_MINI = b"%PDF-1.4\n" + b"x" * 2000 + b"\n%%EOF\n"


def _options(cmd):
    from pathlib import Path
    lire = lambda nom: Path(next(a.split("=", 1)[1] for a in cmd if a.startswith(nom + "=")))
    return lire("--print-to-pdf"), lire("--user-data-dir")


def test_impression_attend_un_navigateur_qui_ecrit_apres_avoir_rendu_la_main(tmp_path, monkeypatch):
    """Edge, juste après une mise à jour : le lanceur se termine aussitôt, le PDF arrive ensuite et le profil reste occupé."""
    import subprocess
    import threading
    ouverts = []

    def lanceur(cmd, **_):
        pdf, profil = _options(cmd)
        f = open(profil / "verrou", "w")  # fichier encore ouvert : Windows refuse d'effacer le dossier
        ouverts.append(f)
        threading.Timer(0.6, lambda: pdf.write_bytes(PDF_MINI)).start()
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(cv, "navigateurs", lambda: ["faux"])
    monkeypatch.setattr(cv, "_NAVIGATEUR_OK", None)
    monkeypatch.setattr(cv.subprocess, "run", lanceur)
    sortie = tmp_path / "cv.pdf"
    try:
        cv.imprimer_pdf(tmp_path / "cv.html", sortie)
    finally:
        for f in ouverts:
            f.close()
    assert sortie.read_bytes() == PDF_MINI
    assert [p.name for p in tmp_path.iterdir()] == ["cv.pdf"]


def test_echec_d_impression_garde_l_ancien_cv(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.setattr(cv, "navigateurs", lambda: ["faux"])
    monkeypatch.setattr(cv, "_NAVIGATEUR_OK", None)
    monkeypatch.setattr(cv, "ATTENTE_PDF_S", 0.2, raising=False)
    monkeypatch.setattr(cv.subprocess, "run", lambda cmd, **_: subprocess.CompletedProcess(cmd, 0))
    sortie = tmp_path / "cv.pdf"
    sortie.write_bytes(b"ancien CV")
    with pytest.raises(cv.ErreurCV):
        cv.imprimer_pdf(tmp_path / "cv.html", sortie)
    assert sortie.read_bytes() == b"ancien CV"
