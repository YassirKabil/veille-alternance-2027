# -*- coding: utf-8 -*-
"""veille_cibles.py : surveillance légère des pages carrières des 20 entreprises cibles.

Point d'entrée compatible : le code est dans le paquet src/alternance/cibles.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from alternance.cibles import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
