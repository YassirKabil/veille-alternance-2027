# -*- coding: utf-8 -*-
"""notifier.py : 5 salons Discord en cartes riches + notification Windows (alertes pour l'utilisateur seulement).
Options : --essai, --essai-salons, --apercu, --salons, --test-webhook, --test-windows

Point d'entrée compatible : le code est dans le paquet src/alternance/notifier.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from alternance.notifier import *  # noqa: E402,F401,F403
from alternance.notifier import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
