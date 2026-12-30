# -*- coding: utf-8 -*-
"""PASS, la Place de l'apprentissage de la fonction publique : offres d'Île-de-France (pages publiques)."""

from __future__ import annotations

import html as htmlmod
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from .. import config
from ..journal import log
from ..reseau import session
from .base import Collecte, ligne_journal, offre

L = log("sources.pass")
MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
           "octobre", "novembre", "décembre"]


def texte_html(h: str) -> str:
    h = re.sub(r"<script.*?</script>|<style.*?</style>", "", h, flags=re.S | re.I)
    t = htmlmod.unescape(re.sub(r"<[^>]+>", "\n", h))
    return re.sub(r"\n\s*\n+", "\n", t)


def champ(t: str, libelle: str, n: int = 250) -> str:
    m = re.search(re.escape(libelle) + r"\s*\n(.{1,%d}?)\n(?=[A-ZÉ][^\n]{0,45}\n|Détails|Informations|Contact|$)" % n, t, re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def parser_offre(h: str, url: str) -> dict | None:
    mt = re.search(r"<title>(.*?)</title>", h, re.S)
    intitule = htmlmod.unescape(mt.group(1)).split("|")[0].strip() if mt else ""
    if not intitule or "non trouvée" in intitule.lower():
        return None  # offre retirée
    t = texte_html(h)
    debut_txt, duree = champ(t, "Début du contrat", 60), champ(t, "Durée du contrat", 60)
    niveau = champ(t, "Niveau de diplôme préparé", 80)
    entite, admin = champ(t, "Entité", 150), champ(t, "Administration de rattachement", 150)
    ml = re.search(r"Localisation du poste\s*\n(.*?)\n(?:Détails|Descriptif)", t, re.S)
    lieu = re.sub(r"\s+", " ", ml.group(1)).strip() if ml else champ(t, "Lieu d'affectation", 250)
    i0, i1 = t.find("Description de l"), t.find("Haut de page")
    corps = t[i0 if i0 >= 0 else 0: i1 if i1 > i0 else None][:6000]
    debut = ""
    m = re.search(r"(" + "|".join(MOIS_FR) + r")\s+(20\d\d)", debut_txt, re.I)
    if m:
        debut = date(int(m.group(2)), MOIS_FR.index(m.group(1).lower()) + 1, 1).isoformat()
    elif "possible" in debut_txt.lower():
        debut = "asap"
    return offre(titre=intitule, entreprise=" — ".join(x for x in (entite, admin) if x), lieu=f"{lieu}, France",
                 description=corps + f"\nNiveau de diplôme préparé : {niveau}\nDébut : {debut_txt}\nDurée : {duree}",
                 url=url, url_employeur=url, source="pass.fonction-publique", recherche="PASS",
                 alternance_garantie=True, debut_connu=debut)


def collecter_pass(test: bool = False) -> Collecte:
    c = Collecte("pass.fonction-publique")
    L.info("\n[PASS, fonction publique] apprentissage en Île-de-France")
    s = session()
    liens: list[str] = []
    for nom, modele in config.PASS_RECHERCHES.items():
        l = ligne_journal("pass.fonction-publique", nom)
        debut = time.time()
        try:
            for page in range(0, 1 if test else 6):
                h = s.get(config.PASS_BASE + modele.format(page=page), timeout=(10, 45)).text
                nouveaux = [x for x in dict.fromkeys(re.findall(r'href="(/offre/[a-z0-9\-]+)"', h)) if x not in liens]
                if not nouveaux:
                    break
                liens += nouveaux
                l["Résultats bruts"] += len(nouveaux)
                time.sleep(1)
        except Exception as exc:
            l["Erreur"] = f"{type(exc).__name__}: {exc}"[:300]
        l["Durée (s)"] = round(time.time() - debut, 1)
        c.journal.append(l)
        L.info(f"   {nom} : {l['Résultats bruts']} offre(s)" + (f"  (ERREUR : {l['Erreur'][:80]})" if l["Erreur"] else ""))

    def detail(lien: str) -> dict | None:
        try:
            r = s.get(config.PASS_BASE + lien, timeout=(10, 45))
            time.sleep(0.3)
            return parser_offre(r.text, config.PASS_BASE + lien)
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="pass") as ex:
        c.offres = [o for o in ex.map(detail, liens) if o]
    return c.terminer()
