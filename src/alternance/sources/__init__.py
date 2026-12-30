# -*- coding: utf-8 -*-
"""Sources d'offres, toutes gratuites. `collecter()` les lance en parallèle avec un délai maximal."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as DelaiDepasse

from .. import config
from ..journal import log
from .base import Collecte, ligne_journal
from .hellowork import collecter_hellowork
from .jobboards import collecter_indeed, collecter_linkedin
from .lba import collecter_lba
from .pass_fp import collecter_pass

L = log("sources")
DELAI_MAX_S = 30 * 60
NOMS = ("indeed", "linkedin", "labonnealternance", "pass.fonction-publique", "hellowork")


def collecter(jours: int = 30, test: bool = False, exclure: set[str] | None = None) -> list[Collecte]:
    """Lance toutes les sources en parallèle. Une source en erreur ou trop lente n'arrête pas les autres."""
    exclure = exclure or set()
    mots = config.MOTS_CLES[:2] if test else config.MOTS_CLES + config.MOTS_ENTREPRISES
    taches = {
        "indeed": lambda: collecter_indeed(jours, mots),
        "linkedin": lambda: collecter_linkedin(jours, config.LINKEDIN_MOTS[:1] if test else config.LINKEDIN_MOTS),
        "labonnealternance": lambda: collecter_lba(test),
        "pass.fonction-publique": lambda: collecter_pass(test),
        "hellowork": lambda: collecter_hellowork(test),
    }
    taches = {k: f for k, f in taches.items() if k not in exclure}
    debut = time.time()
    resultats: list[Collecte] = []
    ex = ThreadPoolExecutor(max_workers=len(taches) or 1, thread_name_prefix="source")
    futurs = {nom: ex.submit(f) for nom, f in taches.items()}
    try:
        for nom, fut in futurs.items():
            try:
                resultats.append(fut.result(timeout=max(1, DELAI_MAX_S - (time.time() - debut))))
            except DelaiDepasse:
                c = Collecte(nom)
                l = ligne_journal(nom, "source entière")
                l["Erreur"] = f"Délai dépassé ({DELAI_MAX_S // 60} min) : résultats ignorés pour cette veille."
                c.journal.append(l)
                resultats.append(c.terminer())
            except Exception as exc:  # garde-fou : une source ne doit jamais arrêter la veille
                c = Collecte(nom)
                l = ligne_journal(nom, "source entière")
                l["Erreur"] = f"{type(exc).__name__}: {exc}"[:300]
                c.journal.append(l)
                resultats.append(c.terminer())
    finally:
        ex.shutdown(wait=False, cancel_futures=True)  # ne jamais attendre une source bloquée
    L.info(f"\nCollecte terminée en {time.time() - debut:.0f} s (sources en parallèle) : "
           + ", ".join(f"{c.source} {len(c.offres)} ({c.duree_s:.0f} s)" for c in resultats))
    return resultats
