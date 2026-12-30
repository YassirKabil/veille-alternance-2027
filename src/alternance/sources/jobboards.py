# -*- coding: utf-8 -*-
"""Indeed et LinkedIn via python-jobspy (bibliothèque open source, gratuite)."""

from __future__ import annotations

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .. import config
from ..journal import log
from .base import Collecte, ligne_journal, offre

L = log("sources.jobboards")


def _silence_jobspy() -> None:
    """jobspy crée ses propres journaux (« jobspy.linkedin »…) qui écrivent ERROR à l'écran : on les coupe,
    nos lignes de journal disent déjà tout."""
    import logging
    for nom in list(logging.root.manager.loggerDict):
        if "jobspy" in nom.lower():
            lg = logging.getLogger(nom)
            lg.setLevel(logging.CRITICAL)
            lg.propagate = False


def _texte(v) -> str:
    if v is None:
        return ""
    try:
        import pandas as pd
        if pd.isna(v):
            return ""
    except (TypeError, ValueError, ImportError):
        pass
    return str(v)


def _date(v) -> str:
    t = _texte(v)
    return t[:10] if t else ""


def _une_recherche(site: str, mot: str, jours: int, **kw) -> tuple[list[dict], dict]:
    """Une recherche jobspy. Ne lève jamais : l'erreur va dans la ligne de journal."""
    from jobspy import scrape_jobs
    _silence_jobspy()
    debut = time.time()
    ligne = ligne_journal(site, mot)
    offres: list[dict] = []
    try:
        df = scrape_jobs(site_name=[site], search_term=mot, country_indeed="france", hours_old=jours * 24,
                         description_format="markdown", verbose=None, **kw)
        erreurs = (df.attrs or {}).get("errors") or {}
        if erreurs:
            ligne["Erreur"] = "; ".join(f"{k}: {v}" for k, v in erreurs.items())[:300]
        for _, r in df.iterrows():
            offres.append(offre(titre=_texte(r.get("title")), entreprise=_texte(r.get("company")),
                                lieu=_texte(r.get("location")), description=_texte(r.get("description")),
                                url=_texte(r.get("job_url")), url_employeur=_texte(r.get("job_url_direct")),
                                date_publication=_date(r.get("date_posted")), source=site, recherche=mot,
                                teletravail=r.get("is_remote") is True))
    except Exception as exc:  # blocage, changement du site… : on note et on continue
        ligne["Erreur"] = f"{type(exc).__name__}: {exc}"[:300]
    ligne["Résultats bruts"] = len(offres)
    ligne["Durée (s)"] = round(time.time() - debut, 1)
    L.info(f"   {site:9} « {mot[:70]} » : {len(offres)} résultat(s)"
           + (f"  (ERREUR : {ligne['Erreur'][:80]})" if ligne["Erreur"] else ""))
    return offres, ligne


def collecter_indeed(jours: int, mots: list[str]) -> Collecte:
    """Requêtes Indeed en parallèle (3 travailleurs, pause de politesse) ; arrêt général au premier 429."""
    c = Collecte("indeed")
    stop = threading.Event()
    verrou = threading.Lock()

    def tache(mot: str) -> None:
        if stop.is_set():
            l = ligne_journal("indeed", mot)
            l["Erreur"] = "Ignoré : Indeed a bloqué plus tôt (429)."
            with verrou:
                c.journal.append(l)
            return
        offres, ligne = _une_recherche("indeed", mot, jours, location=config.LIEU_INDEED,
                                       results_wanted=config.RESULTATS_INDEED, distance=config.RAYON_MILES)
        with verrou:
            c.offres += offres
            c.journal.append(ligne)
        if "429" in ligne["Erreur"]:
            stop.set()
            c.bloque = True
        time.sleep(config.PAUSE_INDEED_S)

    L.info(f"\n[Indeed] {len(mots)} recherche(s), {config.INDEED_TRAVAILLEURS} en parallèle")
    with ThreadPoolExecutor(max_workers=config.INDEED_TRAVAILLEURS, thread_name_prefix="indeed") as ex:
        list(ex.map(tache, mots))
    return c.terminer()


def collecter_linkedin(jours: int, mots: list[str]) -> Collecte:
    """LinkedIn en mode léger : pause initiale, requêtes d'une page, coupure immédiate au premier 429."""
    c = Collecte("linkedin")
    L.info(f"\n[LinkedIn, mode léger] {len(mots)} requête(s) d'une page, arrêt au premier 429")
    time.sleep(random.uniform(*config.LINKEDIN_PAUSE_INITIALE_S))
    for i, mot in enumerate(mots):
        if i:
            time.sleep(random.uniform(*config.LINKEDIN_PAUSE_S))
        offres, ligne = _une_recherche("linkedin", mot, jours, location=config.LIEU_LINKEDIN,
                                       results_wanted=config.LINKEDIN_RESULTATS, distance=config.RAYON_MILES,
                                       fetch_description=False)
        c.offres += offres
        c.journal.append(ligne)
        if "429" in ligne["Erreur"]:
            c.bloque = True
            L.info("   -> LinkedIn bloque (429) : coupé pour cette veille, aucune autre requête.")
            for reste in mots[i + 1:]:
                l = ligne_journal("linkedin", reste)
                l["Erreur"] = "Ignoré : LinkedIn a bloqué plus tôt (429). Nouvel essai à la prochaine veille."
                c.journal.append(l)
            break
    return c.terminer()
