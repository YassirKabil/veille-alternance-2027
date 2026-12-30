# -*- coding: utf-8 -*-
"""Tableau de bord autonome `dashboard.html`, régénéré à chaque veille (aucune dépendance, s'ouvre hors ligne).

Les données sont intégrées en JSON (balise <script type="application/json">, « </ » échappé) et affichées
avec textContent : aucun texte d'offre n'est interprété comme du HTML. Seuls les liens http(s) sont cliquables.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from . import config, database
from .excel import cle_offre
from .notifier import lieu_court

GABARIT = Path(__file__).with_name("dashboard_gabarit.html")
RE_ENVOYEE = re.compile(r"envoy|relanc|r[ée]ponse|entretien", re.I)


def _statut(o: dict, par_lien: dict, par_cle: dict, suivi: list[dict] | None = None) -> str:
    for l in [o["url"]] + [x["url"] for x in o.get("liens", [])]:
        if l in par_lien:
            return par_lien[l]
    cle = cle_offre(o["entreprise"], o["titre"])
    if cle in par_cle:
        return par_cle[cle]
    from .dedoublonnage import meme_offre  # même offre avec un intitulé un peu différent dans le suivi
    for s in suivi or []:
        if meme_offre({"entreprise": s["entreprise"], "titre": s["poste"], "lieu": s["lieu"] or ""}, o):
            return s["statut"]
    return "Repérée (hors suivi)"


def statuts_offres(offres: list[dict], suivi: list[dict]) -> dict[int, str]:
    """Statut affiché de chaque offre : décision « écartée » de la base, sinon statut de la ligne du suivi."""
    par_lien = {s["lien"]: s["statut"] for s in suivi if s["lien"]}
    par_cle = {cle_offre(s["entreprise"], s["poste"]): s["statut"] for s in suivi}
    return {o["id"]: "Écartée" if o["statut"] == "ecartee" else _statut(o, par_lien, par_cle, suivi) for o in offres}


def _graphiques(ouvertes: list[dict], suivi: list[dict]) -> dict:
    """Comptes des mini-graphiques. Une offre vue sur deux sites compte une fois pour chaque site."""
    sources = Counter(s for o in ouvertes for s in o["sources"])
    notes = Counter(o["note"] for o in ouvertes)
    par_jour = Counter(s["date_candidature"][:10] for s in suivi if s["date_candidature"] and RE_ENVOYEE.match(s["statut"] or ""))
    envois, total = [], 0
    for jour in sorted(par_jour):
        total += par_jour[jour]
        envois.append({"d": jour, "n": total})
    return {"sources": [{"s": s, "n": n} for s, n in sources.most_common()],
            "notes": [{"note": n, "n": notes.get(n, 0)} for n in range(1, 6)],
            "statuts": [{"st": s, "n": n} for s, n in Counter(x["statut"] or "Sans statut" for x in suivi).most_common()],
            "envois": envois}


def donnees(base: Path | None = None) -> dict:
    with database.ouvrir(base) as c:
        offres = database.offres(c) + database.offres(c, "ecartee")
        suivi = database.suivi(c)
        execs = [dict(r) for r in c.execute("SELECT debut, duree_s, mode, analysees, retenues, nouvelles, sources, excel "
                                            "FROM executions ORDER BY id DESC LIMIT 12")]
    alertes = database.lire_alertes(base)
    aujourd_hui = date.today().isoformat()
    statuts = statuts_offres(offres, suivi)
    ouvertes = [o for o in offres if statuts[o["id"]] != "Écartée"]
    lignes = []
    for o in offres:
        lignes.append({"e": o["entreprise"], "t": o["titre"], "l": lieu_court(o["lieu"]), "n": o["note"], "u": o["url"],
                       "s": o["sources"], "ls": [x["url"] for x in o["liens"]], "d": o["date_publication"] or "",
                       "v": o["premiere_vue"], "r": o["remarque"] or "", "s27": bool(o["sept27"]),
                       "m24": bool(o["duree24"]), "st": statuts[o["id"]], "cv": o["cv"] or "",
                       "x": o["score_detail"], "ra": (o["decision"] or {}).get("raison", ""),
                       "tc": o["titre"].strip() + config.SUFFIXE_TITRE})
    envoyees = [s for s in suivi if RE_ENVOYEE.match(s["statut"] or "")]
    dues = [s for s in suivi if (s["statut"] or "").lower().startswith("envoy") and s["relance"] and s["relance"] <= aujourd_hui]
    try:
        cibles = json.loads(config.CIBLES_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cibles = []
    etat_pages = {x["entreprise"]: x for x in alertes.get("cibles_etat", [])}
    try:
        etat_ancien = json.loads(config.ETAT_CIBLES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        etat_ancien = {}
    vues_cibles = []
    for ci in cibles:
        ep = etat_pages.get(ci["entreprise"], {})
        comp = ep.get("compteurs") or etat_ancien.get(ci["entreprise"], {}).get("compteurs") or {}
        n_offres = sum(1 for o in ouvertes if cle_offre(o["entreprise"], "").split("|")[0] ==
                       cle_offre(ci["entreprise"], "").split("|")[0])
        vues_cibles.append({"e": ci["entreprise"], "sec": ci.get("secteur", ""), "cal": ci.get("calendrier", "").strip().rstrip("."),
                            "u": ci.get("page_alternance", ""), "st": ep.get("statut", "pas encore lue cette fois"),
                            "man": bool(ep.get("manuel")), "alt": comp.get("alternance", 0), "a27": comp.get("2027", 0),
                            "s27": ep.get("sept27", []), "off": n_offres})
    for x in execs:
        x["sources"] = json.loads(x["sources"] or "{}")
    return {"genere": datetime.now().strftime("%d/%m/%Y à %H:%M"), "rentree": config.RENTREE.isoformat(),
            "kpi": {"offres": len(ouvertes), "ecartees": len(offres) - len(ouvertes),
                    "o2027": sum(1 for o in ouvertes if o["sept27"]), "envoyees": len(envoyees),
                    "relances": len(dues), "suivi": len(suivi)},
            "graphiques": _graphiques(ouvertes, suivi), "offres": lignes, "cibles": vues_cibles, "executions": execs,
            "relances": [{"e": s["entreprise"], "p": s["poste"], "d": s["relance"]} for s in dues]}


def _json_sur(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")


def generer(base: Path | None = None, sortie: Path | None = None) -> Path:
    sortie = Path(sortie or config.DASHBOARD)
    sortie.write_text(GABARIT.read_text(encoding="utf-8").replace("/*DONNEES*/", _json_sur(donnees(base))), encoding="utf-8")
    return sortie



def main(argv: list[str] | None = None) -> int:
    """Rend dernier_rapport.md et dashboard.html depuis la base (dernière étape de veille_auto.py)."""
    from . import excel, rapport
    from .journal import configurer, log
    configurer()
    excel.miroir_suivi()  # statuts à jour (lecture seule du suivi)
    r = rapport.rendre()
    d = generer()
    log("rendu").info(f"Rapport : {r.name} ; tableau de bord : {d.name}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
