# -*- coding: utf-8 -*-
"""veille_alternance.py : veille gratuite des offres d'alternance en Île-de-France (Indeed, LinkedIn,
La Bonne Alternance, PASS, HelloWork), en parallèle, vers SQLite, le suivi Excel et le rapport.
Options : --jours, --sans-linkedin/--rapide, --sans-lba, --sans-pass, --sans-hellowork, --test,
--ajouter-au-suivi, --seuil, --sans-cv, --essai-alertes

Point d'entrée compatible : le code est dans le paquet src/alternance/veille.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from alternance.veille import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
