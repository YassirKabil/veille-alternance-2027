# -*- coding: utf-8 -*-
"""publier_github.py : rien ne part sans audit propre ni confirmation explicite."""
import importlib.util
import json

import pytest

from alternance import config


@pytest.fixture
def pub(tmp_path):
    spec = importlib.util.spec_from_file_location("publier_test", config.RACINE / "publier_github.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.CV = tmp_path / "cv_master.json"
    m.CV.write_text('{\n "identite": {"nom": "X", "github_url": ""}\n}', encoding="utf-8")
    m.outils_manquants = lambda: []
    return m


class Faux:
    """Faux git / gh : note les commandes, répond selon l'état voulu."""
    def __init__(self, connecte=True, origine="", modifs=""):
        self.vus, self.connecte, self.origine, self.modifs = [], connecte, origine, modifs

    def __call__(self, args, interactif=False):
        self.vus.append(" ".join(args))
        c = self.vus[-1]
        if c.startswith("gh auth status"):
            return (0 if self.connecte else 1), ""
        if c.startswith("gh auth login"):
            self.connecte = True
        if c.startswith("git remote get-url"):
            return (0, self.origine) if self.origine else (2, "")
        if c.startswith("git status"):
            return 0, self.modifs
        if c.startswith("gh api user"):
            return 0, "compte-test\n"
        if c.startswith("gh repo view"):
            return 0, "https://github.com/compte-test/veille-alternance-2027\n"
        return 0, ""

    def publie(self):
        return [c for c in self.vus if c.startswith(("gh repo create", "git push"))]


def lancer(pub, faux, reponses, audit=(True, "audit propre"), essai=False):
    file, dits = iter(reponses), []
    code = pub.publier(faux, lambda q: next(file), dits.append, lambda: audit, essai=essai)
    return code, "\n".join(dits)


def test_une_fuite_bloque_tout(pub):
    f = Faux()
    code, dit = lancer(pub, f, [], audit=(False, "src/x.py:3 : adresse e-mail"))
    assert code == 1 and f.publie() == [] and "src/x.py:3" in dit


@pytest.mark.parametrize("reponse", ["", "o", "oui", "non"])
def test_sans_OUI_en_majuscules_rien_n_est_publie(pub, reponse):
    f = Faux()
    code, _ = lancer(pub, f, ["", reponse])
    assert code == 0 and f.publie() == []


def test_creation_du_depot_public_apres_confirmation(pub):
    f = Faux(connecte=False)
    code, dit = lancer(pub, f, ["", "OUI", "o"])
    assert code == 0 and any(c.startswith("gh auth login") for c in f.vus)
    (c,) = f.publie()
    assert c.startswith("gh repo create veille-alternance-2027 --public --source .") and "--push" in c
    assert json.loads(pub.CV.read_text(encoding="utf-8"))["identite"]["github_url"] == "https://github.com/compte-test/veille-alternance-2027"


def test_depot_deja_cree_simple_envoi(pub):
    f = Faux(origine="https://github.com/compte-test/x.git")
    lancer(pub, f, ["OUI", "n"])
    assert f.publie() == ["git push -u origin main"]
    assert json.loads(pub.CV.read_text(encoding="utf-8"))["identite"]["github_url"] == ""


def test_nom_de_depot_invalide_refuse(pub):
    f = Faux()
    code, _ = lancer(pub, f, ["mauvais nom; rm"])
    assert code == 1 and f.publie() == []


def test_mode_essai_ne_publie_ni_ne_modifie_rien(pub):
    f = Faux(modifs=" M README.md\n")
    code, dit = lancer(pub, f, [], essai=True)
    assert code == 0 and f.publie() == [] and "README.md" in dit
    assert not any(c.startswith(("git add", "git commit", "gh auth login")) for c in f.vus)
