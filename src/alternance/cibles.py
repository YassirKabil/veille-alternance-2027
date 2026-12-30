# -*- coding: utf-8 -*-
"""Surveillance légère des pages carrières des 20 entreprises cibles (lecture HTTP simple, robots.txt respecté).

Un « changement important » (alerte Discord) : les compteurs « alternance », « apprentissage » ou « 2027 »
bougent, ou une nouvelle mention de septembre 2027 apparaît. Un mot-clé trouvé n'est pas une offre vérifiée.
Les pages sont lues 4 par 4 en parallèle (sites tous différents), avec une pause de politesse.
"""

from __future__ import annotations

import hashlib
import html as htmlmod
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

from . import config, database
from .journal import configurer, log
from .reseau import session as nouvelle_session

L = log("cibles")
UA = config.UA
PAUSE_S = 1
TRAVAILLEURS = 4

MOTS = {
    "alternance": re.compile(r"alternan", re.I),
    "apprentissage": re.compile(r"apprenti", re.I),
    "2027": re.compile(r"\b2027\b"),
    "data": re.compile(r"\bdata\b|donn[ée]es", re.I),
    "IA": re.compile(r"\bIA\b|\bAI\b|intelligence artificielle", re.I),
}
RE_SEPT27 = re.compile(r"(septembre|sept\.?|rentr[ée]e|september)\s*(de\s*)?2027|2027\s*[-/–]\s*2029|ALT ?2027|\bAP27\b", re.I)
RE_BLOCAGE = re.compile(r"just a moment|verifying (you are human|your browser)|captcha|access denied|"
                        r"attention required|request unsuccessful|incapsula|site en maintenance|enable javascript", re.I)


def texte_visible(h: str) -> str:
    h = re.sub(r"<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>", " ", h, flags=re.S | re.I)
    t = htmlmod.unescape(re.sub(r"<[^>]+>", " ", h))
    return re.sub(r"\s+", " ", t).strip()


def robots_autorise(session: requests.Session, url: str) -> bool | None:
    """True / False selon robots.txt ; None si robots.txt est illisible (on considère alors autorisé)."""
    p = urlparse(url)
    try:
        r = session.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=15)
        if r.status_code >= 400:
            return None
        rp = RobotFileParser()
        rp.parse(r.text.splitlines())
        return rp.can_fetch(UA, url)
    except requests.RequestException:
        return None


def verifier(session: requests.Session, cible: dict, avant: dict) -> dict:
    url = cible["page_alternance"]
    res = {"entreprise": cible["entreprise"], "url": url, "statut": "", "manuel": False,
           "compteurs": {}, "sept27": [], "change": False, "hash": "", "date": datetime.now().isoformat(timespec="minutes")}
    if robots_autorise(session, url) is False:
        res.update(statut="robots.txt interdit la lecture automatique", manuel=True)
        return res
    try:
        r = session.get(url, timeout=30, allow_redirects=True)
    except requests.RequestException as exc:
        res.update(statut=f"inaccessible ({type(exc).__name__})", manuel=True)
        return res
    t = texte_visible(r.text)
    if r.status_code in (401, 403, 429, 503) or (RE_BLOCAGE.search(t[:3000]) and len(t) < 6000):
        res.update(statut=f"bloqué ou en maintenance (HTTP {r.status_code})", manuel=True)
        return res
    if r.status_code >= 400:
        res.update(statut=f"erreur HTTP {r.status_code} (lien à mettre à jour ?)", manuel=True)
        return res
    if len(t) < 1500:
        res.update(statut="page dynamique : offres chargées en JavaScript", manuel=True)
    else:
        res["statut"] = "lue"
    res["compteurs"] = {k: len(m.findall(t)) for k, m in MOTS.items()}
    res["sept27"] = sorted({m.group(0) for m in RE_SEPT27.finditer(t)})[:5]
    res["hash"] = hashlib.sha1(t.encode("utf-8")).hexdigest()
    res["change"] = bool(avant.get("hash")) and avant.get("hash") != res["hash"]
    res["plus_de_2027"] = bool(avant.get("compteurs")) and \
        res["compteurs"].get("2027", 0) > avant["compteurs"].get("2027", 0)
    # Changement IMPORTANT (celui qui déclenche l'alerte Discord) : les compteurs « alternance »,
    # « apprentissage » ou « 2027 » bougent, ou une nouvelle mention « septembre 2027 » apparaît.
    # Une simple modification de la page (date, bandeau, ordre des offres) reste dans le tableau seulement.
    details: list[str] = []
    res["diffs"], res["mentions"] = [], []
    avant_c = avant.get("compteurs") or {}
    if avant_c:
        for k in ("alternance", "apprentissage", "2027"):
            a0, a1 = avant_c.get(k, 0), res["compteurs"].get(k, 0)
            if a1 != a0:
                details.append(f"« {k} » {a0} → {a1}")
                res["diffs"].append({"mot": k, "avant": a0, "apres": a1})
    if "sept27" in avant:
        neuves = sorted(set(res["sept27"]) - set(avant["sept27"]))
        if neuves:
            details.append("nouvelle mention : " + ", ".join(neuves))
            res["mentions"] = neuves
    res["changement_important"] = details
    res["extraits_2027"] = [re.sub(r"\s+", " ", t[max(0, m.start() - 70): m.end() + 50]).strip()
                            for m in list(MOTS["2027"].finditer(t))[:2]]
    return res


def section_rapport(resultats: list[dict], debut: datetime) -> str:
    lus = [r for r in resultats if not r["manuel"]]
    manuels = [r for r in resultats if r["manuel"]]
    alertes = [r for r in resultats if r["sept27"] or r.get("plus_de_2027")]
    L = [f"Vérifié le {debut:%d/%m/%Y %H:%M} : {len(lus)} page(s) lue(s) automatiquement, "
         f"{len(manuels)} à ouvrir à la main.", ""]
    if alertes:
        L += ["**🔔 À regarder en priorité (mention de septembre 2027, ou davantage de « 2027 » que la dernière fois) :**", ""]
        L += [f"- [{r['entreprise']}]({r['url']}) : " + (", ".join(r["sept27"]) or "plus de mentions de 2027") for r in alertes]
        L.append("")
    else:
        L += ["Aucune page lisible ne mentionne encore septembre 2027 (campagnes attendues de janvier à juin 2027).", ""]
    L += ["| Entreprise | Statut | alternance | apprentissage | 2027 | data | IA | Page modifiée depuis la veille précédente |",
          "|---|---|---|---|---|---|---|---|"]
    for r in lus:
        c = r["compteurs"]
        L.append(f"| [{r['entreprise']}]({r['url']}) | {r['statut']} | {c.get('alternance', 0)} | {c.get('apprentissage', 0)} | "
                 f"{c.get('2027', 0)} | {c.get('data', 0)} | {c.get('IA', 0)} | {'oui' if r['change'] else 'non'} |")
    avec_2027 = [r for r in lus if r.get("extraits_2027")]
    if avec_2027:
        L += ["", "Contexte des mentions de « 2027 » (pour juger vite si c'est une offre) :", ""]
        L += [f"- {r['entreprise']} : " + " … ".join(f"« {e.replace('|', '/')} »" for e in r["extraits_2027"]) for r in avec_2027]
    importants = [r for r in lus if r.get("changement_important")]
    if importants:
        L += ["", "**🔔 Changements importants depuis la veille précédente** (envoyés dans la notification Discord) :", ""]
        L += [f"- [{r['entreprise']}]({r['url']}) : " + " ; ".join(r["changement_important"]) for r in importants]
    if manuels:
        L += ["", "**À ouvrir manuellement dans le navigateur** (le site refuse ou ne permet pas la lecture automatique) :", ""]
        L += [f"- [{r['entreprise']}]({r['url']}) — {r['statut']}" for r in manuels]
    L += ["", "_Un mot-clé trouvé n'est pas une offre : ouvrir la page et vérifier chaque annonce._"]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    configurer("cibles.log")
    debut = datetime.now()
    cibles = json.loads(config.CIBLES_JSON.read_text(encoding="utf-8"))
    try:
        etat = json.loads(config.ETAT_CIBLES.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        etat = {}
    s = nouvelle_session(UA, essais=2)
    s.headers.update({"Accept-Language": "fr-FR,fr;q=0.9"})
    L.info(f"Pages carrières des {len(cibles)} entreprises cibles (4 en parallèle) :")

    def tache(c: dict) -> dict:
        try:
            r = verifier(s, c, etat.get(c["entreprise"], {}))
        except Exception as exc:  # une page ne doit jamais arrêter les autres
            r = {"entreprise": c["entreprise"], "url": c["page_alternance"], "statut": f"erreur ({type(exc).__name__})",
                 "manuel": True, "compteurs": {}, "sept27": [], "change": False, "hash": "",
                 "date": datetime.now().isoformat(timespec="minutes")}
        time.sleep(PAUSE_S)
        return r

    with ThreadPoolExecutor(max_workers=TRAVAILLEURS) as ex:
        resultats = list(ex.map(tache, cibles))
    for r in resultats:
        extra = f" — {', '.join(r['sept27'])}" if r["sept27"] else ""
        L.info(f"   {r['entreprise'][:40]:40} {r['statut']}{extra}")
        if r["hash"]:
            etat[r["entreprise"]] = {"hash": r["hash"], "compteurs": r["compteurs"], "sept27": r["sept27"], "date": r["date"]}
    config.ETAT_CIBLES.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")
    database.poser_section("cibles", section_rapport(resultats, debut))
    importants = [{"entreprise": r["entreprise"], "url": r["url"], "detail": " ; ".join(r["changement_important"]),
                   "diffs": r.get("diffs", []), "mentions": r.get("mentions", [])}
                  for r in resultats if r.get("changement_important")]
    database.poser_alerte("cibles", importants)
    database.poser_alerte("cibles_etat", [{"entreprise": r["entreprise"], "url": r["url"], "statut": r["statut"],
                                           "manuel": r["manuel"], "compteurs": r["compteurs"], "sept27": r["sept27"],
                                           "change": r["change"]} for r in resultats])
    if importants:
        L.info(f"Changements importants : {', '.join(i['entreprise'] for i in importants)}")
    L.info(f"\n{sum(not r['manuel'] for r in resultats)} lue(s), {sum(r['manuel'] for r in resultats)} à ouvrir à la main "
           f"({(datetime.now() - debut).total_seconds():.0f} s).")
    return 0
