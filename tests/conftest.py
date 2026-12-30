# -*- coding: utf-8 -*-
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def base(tmp_path):
    """Base SQLite jetable (la vraie data/alternance.db n'est jamais touchée par les tests)."""
    return tmp_path / "test.db"


def brute(**kw):
    from alternance.sources.base import offre
    defauts = dict(titre="Alternance Data Engineer H/F", entreprise="Exemple SA", lieu="Paris (75)",
                   description="Alternance de 24 mois à partir de septembre 2027, Bac+5, Python et SQL.",
                   url="https://exemple.invalid/1", source="indeed", date_publication="2026-12-28")
    defauts.update(kw)
    return offre(**defauts)
