# -*- coding: utf-8 -*-
"""La Bonne Alternance (API publique de l'État, clé gratuite).

Diagnostic du 30/12/2026 : avec les anciens codes ROME M1801-M1810, l'API ne renvoyait presque rien
en Île-de-France. Les offres d'informatique portent désormais des codes ROME 4.0 détaillés (M1827,
M1839, M1852, M1886…) et la data M1403 / M1405. La collecte combine donc :
  1. tous les codes M18xx + data, filtrés sur les 8 départements d'Île-de-France ;
  2. le titre RNCP visé (RNCP39425), mêmes départements ;
  3. des recherches géographiques sans code métier autour de Paris, La Défense, Versailles, Saclay et
     Pontoise, filtrées en local (codes informatique / data ou intitulé technique).
Les offres déléguées à un CFA (is_delegated) et la liste « recruiters » (candidatures spontanées) sont ignorées.
"""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from .. import config
from ..journal import log
from ..reseau import session
from .base import Collecte, ligne_journal, offre

L = log("sources.lba")
MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
           "octobre", "novembre", "décembre"]
CODES_TECH = re.compile(r"^(M18\d\d|M1403|M1405)$")
TITRE_TECH = re.compile(r"\b(data|donn[ée]es|ia|ai|intelligence artificielle|machine learning|d[ée]velopp|"
                        r"software|logiciel|python|cloud|devops|cyber|s[ée]curit[ée] (informatique|des si)|"
                        r"r[ée]seaux? informatique|syst[eè]mes? (d.information|informatiques?)|informatique|"
                        r"\bsi\b|big data|analyste|analyst|bi\b)", re.I)


def _date_debut(iso: str) -> str:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).date().isoformat()
    except (ValueError, AttributeError, TypeError):
        return ""


def parser_job(j: dict) -> dict | None:
    """Convertit une offre de l'API en offre normalisée. None si l'offre est déléguée à un CFA."""
    if j.get("is_delegated"):
        return None
    wp, c, o = j.get("workplace") or {}, j.get("contract") or {}, j.get("offer") or {}
    loc = wp.get("location") or {}
    adresse = loc.get("address") if isinstance(loc, dict) else str(loc or "")
    debut = _date_debut(c.get("start"))
    debut_txt = ""
    if debut:
        d = datetime.fromisoformat(debut)
        debut_txt = f"{MOIS_FR[d.month - 1]} {d.year}"
    if c.get("start_type") == "des_que_possible":
        debut, debut_txt = "asap", "dès que possible"
    niveau = ""
    td = o.get("target_diploma") or {}
    if isinstance(td, dict) and td.get("european"):
        niveau = f"Niveau de diplôme préparé : Niveau {td.get('european')} ({td.get('label', '')})"
    types = c.get("type") or ["apprentissage"]
    desc = "\n".join(filter(None, [
        str(o.get("description") or ""),
        f"Contrat en alternance ({', '.join(types) if isinstance(types, list) else types}).",
        f"Début : {debut_txt or 'non précisé'}." + (" (date flexible)" if c.get("start_is_flexible") else ""),
        f"Durée : {c.get('duration')} mois." if c.get("duration") else "Durée : non précisée.",
        niveau,
    ]))
    ident = j.get("identifier") or {}
    return offre(titre=o.get("title"), entreprise=wp.get("brand") or wp.get("name") or wp.get("legal_name"),
                 lieu=f"{adresse or ''}, France", description=desc,
                 url=(j.get("apply") or {}).get("url") or "", url_employeur=wp.get("website") or "",
                 date_publication=str((o.get("publication") or {}).get("creation") or "")[:10],
                 source="labonnealternance", recherche=f"LBA ({ident.get('partner_label') or 'offre'})",
                 alternance_garantie=True, debut_connu=debut, rome=list(o.get("rome_codes") or []))


def est_tech(o: dict) -> bool:
    return any(CODES_TECH.match(r) for r in o.get("rome", [])) or bool(TITRE_TECH.search(o.get("titre", "")))


def appels(test: bool = False) -> list[tuple[str, list, bool]]:
    deps = [("departements", d) for d in config.DEPARTEMENTS_IDF]
    liste = [("ROME 4.0 informatique + data, départements IDF", [("romes", ",".join(config.LBA_ROMES))] + deps, False)]
    liste += [(f"{r}, départements IDF", [("rncp", r)] + deps, False) for r in config.LBA_RNCP]
    if not test:
        liste += [(f"autour de {nom} ({config.LBA_RAYON_KM} km), filtre local", [("latitude", la), ("longitude", lo),
                   ("radius", config.LBA_RAYON_KM)], True) for nom, (la, lo) in config.LBA_CENTRES.items()]
    return liste


def collecter_lba(test: bool = False) -> Collecte:
    c = Collecte("labonnealternance")
    L.info("\n[La Bonne Alternance] codes ROME 4.0, RNCP et recherches géographiques en Île-de-France")
    cle = config.cle_lba()
    if not cle:
        l = ligne_journal("labonnealternance", "API")
        l["Erreur"] = ("Source sautée : pas de clé API. Clé gratuite sur https://api.apprentissage.beta.gouv.fr, "
                       "à coller via configurer.bat.")
        c.journal.append(l)
        L.info("   -> pas de clé API : source sautée.")
        return c.terminer()
    s = session()
    s.headers["Authorization"] = f"Bearer {cle}"
    vus: set[str] = set()

    def un_appel(args) -> tuple[dict, list[dict]]:
        nom, params, filtrer = args
        l, trouvees = ligne_journal("labonnealternance", nom), []
        debut = time.time()
        try:
            r = s.get(config.LBA_URL, params=params, timeout=(10, 90))
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code} : {r.text[:150]}")
            jobs = r.json().get("jobs", [])
            deleguees = 0
            for j in jobs:
                o = parser_job(j)
                if o is None:
                    deleguees += 1
                elif not filtrer or est_tech(o):
                    trouvees.append(o)
            l["Résultats bruts"] = len(trouvees)
            if deleguees:
                l["Erreur"] = f"{deleguees} offre(s) gérée(s) par un CFA écartée(s)"
        except Exception as exc:
            l["Erreur"] = f"{type(exc).__name__}: {exc}"[:300]
        l["Durée (s)"] = round(time.time() - debut, 1)
        return l, trouvees

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="lba") as ex:
        for l, trouvees in ex.map(un_appel, appels(test)):
            nouvelles = [o for o in trouvees if (o["url"] or o["titre"] + o["entreprise"]) not in vus]
            vus.update(o["url"] or o["titre"] + o["entreprise"] for o in nouvelles)
            c.offres += nouvelles
            c.journal.append(l)
            L.info(f"   {l['Recherche'][:60]:60} : {l['Résultats bruts']:3} offre(s), {len(nouvelles)} nouvelle(s)"
                   + (f"  ({l['Erreur'][:80]})" if l["Erreur"] else ""))
            if "HTTP 401" in l["Erreur"] or "HTTP 403" in l["Erreur"]:
                c.bloque = True
    return c.terminer()
