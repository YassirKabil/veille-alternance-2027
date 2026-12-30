# -*- coding: utf-8 -*-
"""HelloWork : pages publiques de résultats (filtre contrat « Alternance », Île-de-France).

Lecture polie : quelques pages par veille, pause entre les pages, aucune connexion ni compte.
Seules les cartes de résultats sont lues (intitulé, entreprise, lieu, contrat, ancienneté, lien).
"""

from __future__ import annotations

import html as htmlmod
import re
import time
from datetime import date, timedelta

from .. import config
from ..journal import log
from ..reseau import session
from .base import Collecte, ligne_journal, offre

L = log("sources.hellowork")
RE_LIEN = re.compile(r'href="(/fr-fr/emplois/\d+\.html)"[^>]*data-cy="offerTitle"|data-cy="offerTitle"[^>]*href="(/fr-fr/emplois/\d+\.html)"')
RE_SPAN = re.compile(r"<h3[^>]*>\s*<span[^>]*>(.*?)</span>\s*<span[^>]*>(.*?)</span>", re.S)
RE_CHAMP = {k: re.compile(rf'data-cy="{k}"[^>]*>(.*?)</', re.S) for k in ("localisationCard", "contractCard")}
RE_AGE = re.compile(r"il y a\s+(\d+)\s+(minute|heure|jour|semaine|mois)", re.I)


def _propre(t: str) -> str:
    return re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()


def _date_relative(t: str, jour: date | None = None) -> str:
    m = RE_AGE.search(t or "")
    if not m:
        return ""
    n, unite = int(m.group(1)), m.group(2).lower()
    jours = {"minute": 0, "heure": 0, "jour": n, "semaine": 7 * n, "mois": 30 * n}[unite]
    return ((jour or date.today()) - timedelta(days=jours)).isoformat()


def parser_page(h: str, recherche: str = "", jour: date | None = None) -> list[dict]:
    """Extrait les cartes d'offres d'une page de résultats HelloWork."""
    offres = []
    for bloc in h.split('data-cy="serpCard"')[1:]:
        bloc = bloc[:8000]
        ml = RE_LIEN.search(bloc)
        ms = RE_SPAN.search(bloc)
        if not ml or not ms:
            continue
        contrat = _propre((RE_CHAMP["contractCard"].search(bloc) or [None, ""])[1])
        lieu = _propre((RE_CHAMP["localisationCard"].search(bloc) or [None, ""])[1])
        texte = _propre(bloc)
        offres.append(offre(titre=_propre(ms.group(1)), entreprise=_propre(ms.group(2)),
                            lieu=f"{lieu}, France" if lieu else "", url="https://www.hellowork.com" + (ml.group(1) or ml.group(2)),
                            description=f"Contrat : {contrat}." if contrat else "",
                            date_publication=_date_relative(texte, jour), source="hellowork", recherche=recherche,
                            alternance_garantie="alternance" in contrat.lower()))
    return offres


def collecter_hellowork(test: bool = False) -> Collecte:
    c = Collecte("hellowork")
    mots = config.HELLOWORK_MOTS[:2] if test else config.HELLOWORK_MOTS
    L.info(f"\n[HelloWork] {len(mots)} recherche(s), {config.HELLOWORK_PAGES} page(s) maximum chacune")
    s = session(config.UA_NAVIGATEUR)
    vus: set[str] = set()
    for mot in mots:
        l = ligne_journal("hellowork", mot)
        debut = time.time()
        try:
            for page in range(1, (1 if test else config.HELLOWORK_PAGES) + 1):
                params = {"k": mot, "l": "Île-de-France", "c": "Alternance"}
                if page > 1:
                    params["p"] = page
                r = s.get(config.HELLOWORK_URL, params=params, timeout=(10, 40))
                if r.status_code in (403, 429):
                    c.bloque = True
                    raise RuntimeError(f"HTTP {r.status_code} (accès refusé)")
                trouvees = [o for o in parser_page(r.text, mot) if o["url"] not in vus]
                vus.update(o["url"] for o in trouvees)
                c.offres += trouvees
                l["Résultats bruts"] += len(trouvees)
                time.sleep(config.PAUSE_HELLOWORK_S)
                if len(trouvees) < 10:
                    break
        except Exception as exc:
            l["Erreur"] = f"{type(exc).__name__}: {exc}"[:300]
        l["Durée (s)"] = round(time.time() - debut, 1)
        c.journal.append(l)
        L.info(f"   hellowork « {mot} » : {l['Résultats bruts']} offre(s)"
               + (f"  (ERREUR : {l['Erreur'][:80]})" if l["Erreur"] else ""))
        if c.bloque:
            break
    return c.terminer()
