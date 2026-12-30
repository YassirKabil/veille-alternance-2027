# -*- coding: utf-8 -*-
"""Audit de confidentialité : ce qui bloque la publication, ce qui passe, et l'état réel du dépôt."""
import json
import subprocess

import pytest

from alternance import config, confidentialite as conf

# Valeurs fabriquées par morceaux : le fichier de test ne doit pas lui-même ressembler à une fuite.
WEBHOOK = "https://discord.com/api/" + "webhooks/" + "1" * 18 + "/" + "aB3_" * 17
JETON = "eyJ" + "a" * 20 + "." + "b" * 30 + "." + "c" * 30
MAIL = "prenom.nom" + "@" + "messagerie.fr"
TEL = "+33 6 " + "12 34 56 78"


def types(texte, chemin="src/x.py", prives=()):
    return [f.type for f in conf.examiner(chemin, texte.encode("utf-8"), prives)]


@pytest.mark.parametrize("texte, attendu", [
    (f'URL = "{WEBHOOK}"', "webhook Discord"),
    (f"cle = {JETON}", "jeton d'API"),
    ("ghp_" + "Z9" * 18, "jeton d'API"),
    ('API_KEY = "' + "k7" * 12 + '"', "secret écrit en dur"),
    (f"contact : {MAIL}", "adresse e-mail"),
    (f"tel {TEL}", "numéro de téléphone"),
    ("tel 06" + "12345678", "numéro de téléphone"),
    ("-----BEGIN RSA " + "PRIVATE KEY-----", "clé privée"),
])
def test_les_fuites_sont_detectees_avec_leur_ligne(texte, attendu):
    (f,) = conf.examiner("src/x.py", f"# début\n{texte}\n".encode("utf-8"), ())
    assert (f.fichier, f.ligne, f.type) == ("src/x.py", 2, attendu)


@pytest.mark.parametrize("texte", [
    "https://discord.com/api/webhooks/1234567890/abc", "contact@exemple.invalid", "camille@example.com",
    "Co-Authored-By: X <noreply@anthropic.com>", "1234+compte@users.noreply.github.com", "code 0612345678901234", "2026-12-30 09:00:00",
    'cle = os.environ["CLE_API"]', "@pytest.fixture"])
def test_les_exemples_fictifs_passent(texte):
    assert types(texte) == []


@pytest.mark.parametrize("chemin", ["cv/CV_X.pdf", "data/a.db", "data/a.db-wal", "suivi.xlsx", "mails_prets/1.eml", "logs/v.log",
                                    "webhooks_discord.json", "webhook_discord.txt", "cle_lba.txt", "contacts_x.md", "candidatures/A/contacts.md",
                                    "cv/cv_master.json", "CLAUDE.md", "profil_master.md", "messages_a_envoyer.md", "rappels_calendrier.json"])
def test_les_fichiers_prives_sont_refuses_meme_vides(chemin):
    assert "fichier privé" in types("", chemin)


@pytest.mark.parametrize("chemin", ["cv/cv_master.exemple.json", "cv/modele_cv.html", "rappels_calendrier.exemple.json", "README.md", "src/alternance/config.py"])
def test_les_fichiers_publics_sont_acceptes(chemin):
    assert types("", chemin) == []


def test_une_valeur_privee_locale_est_reperee_sans_etre_affichee():
    (f,) = conf.examiner("README.md", "Employeur : Société Très Privée\n".encode("utf-8"), ("Société Très Privée",))
    assert f.type == "donnée personnelle" and "Très Privée" not in str(f)


def test_les_valeurs_privees_viennent_du_cv_et_des_secrets(tmp_path, monkeypatch):
    cv = tmp_path / "cv_master.json"
    cv.write_text(json.dumps({"identite": {"nom": "Dominique Test", "email": MAIL, "telephone": TEL},
                              "experiences": [{"structure": "Boutique Test (boutique.fr)"}]}), encoding="utf-8")
    secret = tmp_path / "cle.txt"
    secret.write_text("# commentaire\nUNE-CLE-TRES-LONGUE-1234\n", encoding="utf-8")
    monkeypatch.setattr(conf, "CV", cv)
    monkeypatch.setattr(conf, "SECRETS", (secret,))
    v = conf.valeurs_privees()
    assert {"Dominique Test", MAIL, TEL, "UNE-CLE-TRES-LONGUE-1234", "Boutique Test", "boutique.fr"} <= set(v)


@pytest.fixture
def depot(tmp_path):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@users.noreply.github.com", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-b", "main")
    return tmp_path, git


def test_une_fuite_supprimee_reste_detectee_dans_l_historique(depot):
    racine, git = depot
    (racine / "a.py").write_text(f"x = '{MAIL}'\n", encoding="utf-8")
    git("add", "a.py"), git("commit", "-m", "un")
    (racine / "a.py").write_text("x = ''\n", encoding="utf-8")
    git("commit", "-am", "deux")
    fuites, nb = conf.auditer(racine, ())
    assert [(f.fichier, f.type) for f in fuites] == [("a.py", "adresse e-mail")] and nb == 1


def test_un_fichier_ajoute_mais_pas_encore_commis_est_audite(depot):
    racine, git = depot
    (racine / "b.py").write_text(f"tel = '{TEL}'\n", encoding="utf-8")
    git("add", "b.py")
    assert [f.type for f in conf.auditer(racine, ())[0]] == ["numéro de téléphone"]


def test_l_adresse_perso_d_un_auteur_de_commit_est_signalee(depot):
    racine, git = depot
    (racine / "c.py").write_text("x = 1\n", encoding="utf-8")
    git("add", "c.py")
    git("-c", "user.email=" + MAIL, "commit", "-m", "un")
    assert "adresse e-mail" in [f.type for f in conf.auditer(racine, ())[0]]


def test_le_depot_du_projet_ne_contient_aucune_fuite():
    if not (config.RACINE / ".git").exists():
        pytest.skip("le projet n'est pas un dépôt Git ici")
    fuites, nb = conf.auditer(config.RACINE)
    assert nb > 0 and [str(f) for f in fuites] == []
