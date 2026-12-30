# -*- coding: utf-8 -*-
"""verifier_relances.py : relances dues dans le suivi (lecture seule). Option : --essai

Point d'entrée compatible : le code est dans le paquet src/alternance/relances.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from alternance.relances import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
