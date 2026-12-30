# -*- coding: utf-8 -*-
"""actions_prioritaires.py : e-mails préparés depuis une configuration locale, jamais envoyés."""
import importlib.util
import json
from email import message_from_bytes, policy

import pytest

from alternance import config

MESSAGES = """# Messages

## 1. Exemple SA : alternance data
- **Où envoyer :** `recrutement@exemple.invalid`
- **CV :** `candidatures/Exemple/CV.pdf`

**Objet :** Alternance data (24 mois)

> Bonjour,
>
> Voici ma demande.

## 2. Autre SA
- **Où envoyer :** `inconnu@exemple.invalid`

**Objet :** Essai

> Bonjour.
"""


@pytest.fixture
def actions(tmp_path):
    spec = importlib.util.spec_from_file_location("actions_test", config.RACINE / "actions_prioritaires.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.DOSSIER, m.MESSAGES, m.SORTIE = tmp_path, tmp_path / "m.md", tmp_path / "mails"
    m.MESSAGES.write_text(MESSAGES, encoding="utf-8")
    (tmp_path / "candidatures" / "Exemple").mkdir(parents=True)
    (tmp_path / "candidatures" / "Exemple" / "CV.pdf").write_bytes(b"%PDF")
    (tmp_path / "actions_prioritaires.json").write_text(json.dumps({
        "adresses_verifiees": {"recrutement@exemple.invalid": "https://exemple.invalid"},
        "sections": [["Exemple SA", "1_Exemple"], ["Autre SA", "2_Autre"]], "pages": [], "conseils": ["Relire."]}), encoding="utf-8")
    return m


def test_un_eml_seulement_pour_une_adresse_verifiee(actions):
    compte = actions.generer(actions.charger_config())
    assert sorted(p.name for p in actions.SORTIE.iterdir()) == ["1_Exemple.eml", "1_Exemple.txt", "2_Autre.txt"]
    assert "non vérifiée" in compte[1]
    m = message_from_bytes((actions.SORTIE / "1_Exemple.eml").read_bytes(), policy=policy.default)
    assert m["To"] == "recrutement@exemple.invalid" and m["X-Unsent"] == "1" and m["Subject"] == "Alternance data (24 mois)"
    assert [a.get_filename() for a in m.iter_attachments()] == ["CV.pdf"]


def test_sans_configuration_rien_n_est_genere(actions, tmp_path):
    (tmp_path / "actions_prioritaires.json").unlink()
    assert actions.charger_config() is None
