# -*- coding: utf-8 -*-
"""generer_cv.py : CV PDF d'UNE page adapté à une offre, à partir du CV Master factuel (cv/cv_master.json).

Titre : « [Intitulé exact de l'offre] — Alternance 24 mois (septembre 2027) ». Compétences réordonnées
uniquement parmi le socle validé ; Java, React et « Diplôme d'Ingénieur » refusés ; 1 page garantie.

Exemples :
  .venv\\Scripts\\python.exe generer_cv.py --entreprise "DRM" --intitule "Apprenti(e) Data Scientist" --profil data_ia --suivi --lien https://...
  .venv\\Scripts\\python.exe generer_cv.py --master

Point d'entrée compatible : le code est dans le paquet src/alternance/cv_generator.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from alternance.cv_generator import *  # noqa: E402,F401,F403
from alternance.cv_generator import main, nom_dossier  # noqa: E402,F401

if __name__ == "__main__":
    sys.exit(main())
