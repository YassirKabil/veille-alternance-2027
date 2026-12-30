# -*- coding: utf-8 -*-
"""Alertes de fin de veille : 5 salons Discord en cartes riches (embeds) + notification Windows native.

Salons et couleurs :
  offres_prioritaires  émeraude (5/5) ou or : une carte par pépite (note >= 4/5, ou entreprise cible dès 3/5) ;
  toutes_les_offres    bleu : digest trié par note, 10 offres par carte, 3 cartes au plus, le reste est compté ;
  entreprises_cibles   violet : diff des mots-clés d'une page carrières, offres Thales, Safran, BPCE, Doctolib ;
  relances             orange (rouge si une relance est en retard) : relances J+7 et compte à rebours du calendrier ;
  logs_veille          gris ardoise : une seule carte par exécution, avec l'état de chaque source.
Un salon sans nouveauté ne reçoit rien. Les données fictives ne sont jamais envoyées : --apercu utilise la base.
Limites de l'API respectées : 10 cartes et moins de 6 000 caractères par envoi, délai Retry-After en cas de 429,
pause entre deux envois. Repli des webhooks : salon -> principal -> webhook_discord.txt -> seul renseigné.

Ces canaux préviennent UNIQUEMENT le propriétaire de l'outil : rien n'est jamais envoyé à un recruteur.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import time
from datetime import date, datetime, timedelta

from . import config, database
from .journal import configurer, log

L = log("notifier")
FICHIER_WEBHOOKS = config.FICHIER_WEBHOOKS
FICHIER_WEBHOOK = config.FICHIER_WEBHOOK
RAPPELS = config.RAPPELS
NOTE_MIN = config.NOTE_PRIORITAIRE
RE_WEBHOOK = re.compile(r"^https://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+$")

SALONS = {
    "offres_prioritaires": "Offres prioritaires (note ≥ 4/5, ou entreprise cible dès 3/5)",
    "toutes_les_offres": "Digest des nouvelles offres d'alternance (toutes notes)",
    "entreprises_cibles": "Entreprises cibles (20 pages carrières + Thales, Safran, BPCE, Doctolib)",
    "relances": "Relances J+7 et rappels de calendrier",
    "logs_veille": "Résumé de chaque exécution",
}
COULEURS = {"emeraude": 0x10B981, "or": 0xF2B84B, "bleu": 0x3B82F6, "violet": 0x8B5CF6, "orange": 0xF59E0B,
            "rouge": 0xEF4444, "ardoise": 0x64748B}
SOURCES = {"indeed": "Indeed", "linkedin": "LinkedIn", "labonnealternance": "La Bonne Alternance",
           "pass.fonction-publique": "PASS (fonction publique)", "hellowork": "HelloWork"}
MAX_ENVOIS = {"toutes_les_offres": 3, "offres_prioritaires": 3}   # autres salons : 2 envois au plus
OFFRES_PAR_CARTE, CARTES_DIGEST = 10, 3     # digest de #toutes-les-offres : 30 offres au plus, le reste est compté
PAUSE_ENVOIS_S = 1.5                        # entre deux envois dans le même salon
ATTENTE_MAX_S = 60                          # au-delà, un 429 fait abandonner l'envoi (la veille n'est pas affectée)
LIM = {"titre": 256, "description": 4096, "champs": 25, "nom": 256, "valeur": 1024, "pied": 2048,
       "embeds": 10, "total": 5900}


# ---------------------------------------------------------------------------- alertes (SQLite)
def charger_alertes() -> dict:
    try:
        return database.lire_alertes()
    except Exception:
        return {}


def enregistrer_alerte(cle: str, valeur) -> None:
    database.poser_alerte(cle, valeur)


def reinitialiser_alertes() -> None:
    database.vider_alertes()
    (config.RACINE / "alertes_derniere_veille.json").unlink(missing_ok=True)  # ancien fichier


# ---------------------------------------------------------------------------- webhooks
def _valeur_txt(fichier) -> str:
    return config.lire_secret(fichier)


def charger_config_webhooks() -> dict:
    try:
        d = json.loads(FICHIER_WEBHOOKS.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def lire_webhooks() -> tuple[dict[str, str], dict[str, str], list[str]]:
    """(url par salon, origine par salon, remarques). url vide = salon ignoré."""
    conf, remarques = charger_config_webhooks(), []

    def valide(nom: str, url) -> str:
        url = str(url or "").strip()
        if url and not RE_WEBHOOK.match(url):
            remarques.append(f"webhook « {nom} » invalide (https://discord.com/api/webhooks/... attendu) : ignoré.")
            return ""
        return url

    propres = {s: valide(s, conf.get(s)) for s in SALONS}
    principal, origine_p = valide("principal", conf.get("principal")), "principal"
    if not principal:
        principal, origine_p = valide("webhook_discord.txt", _valeur_txt(FICHIER_WEBHOOK)), "webhook_discord.txt"
    if not principal:
        uniques = {u for u in propres.values() if u}
        if len(uniques) == 1:
            principal, origine_p = uniques.pop(), "seul webhook renseigné"
    urls, origines = {}, {}
    for s in SALONS:
        if propres[s]:
            urls[s], origines[s] = propres[s], "webhook du salon"
        elif principal:
            urls[s], origines[s] = principal, f"repli : {origine_p}"
        else:
            urls[s], origines[s] = "", "aucun webhook : ignoré"
    return urls, origines, remarques


def masquer(url: str) -> str:
    m = re.match(r"(https://[^/]+/api/webhooks/\d{4})\d*/", url or "")
    return f"{m.group(1)}…/••••" if m else ("(vide)" if not url else "(définie)")


def table_routage() -> str:
    urls, origines, remarques = lire_webhooks()
    lignes = [f"  #{s:20} {masquer(urls[s]):45} ({origines[s]})" for s in SALONS]
    return "\n".join(lignes + [f"  ⚠️ {r}" for r in remarques])


# ---------------------------------------------------------------------------- rappels
def _lire_rappels() -> list[dict]:
    try:
        liste = json.loads(RAPPELS.read_text(encoding="utf-8")).get("rappels", [])
    except (FileNotFoundError, json.JSONDecodeError, AttributeError):
        return []
    return [r for r in liste if isinstance(r, dict) and r.get("actif", True)]


def _date_rappel(r: dict) -> date | None:
    try:
        return date.fromisoformat(r["date"])
    except (KeyError, ValueError, TypeError):
        return None


def rappels_du_jour(jour: date | None = None) -> list[dict]:
    """Rappels dont la fenêtre (date - jours_avant … date + jours_apres) contient le jour."""
    jour = jour or date.today()
    dus = []
    for r in _lire_rappels():
        d = _date_rappel(r)
        if d and d - timedelta(days=int(r.get("jours_avant", 0))) <= jour <= d + timedelta(days=int(r.get("jours_apres", 0))):
            dus.append({**r, "date_fr": d.strftime("%d/%m/%Y"), "ecart": (d - jour).days})
    return sorted(dus, key=lambda r: r["ecart"])


def echeances(jour: date | None = None, n: int = 4) -> list[dict]:
    """Prochaines échéances actives du calendrier, de la plus proche à la plus lointaine."""
    jour = jour or date.today()
    res = []
    for r in _lire_rappels():
        d = _date_rappel(r)
        if d and d >= jour:
            res.append({**r, "ecart": (d - jour).days, "date_fr": d.strftime("%d/%m/%Y")})
    uniques: dict = {}  # un rappel répété chaque mois n'est affiché qu'à sa prochaine date
    for r in sorted(res, key=lambda r: r["ecart"]):
        uniques.setdefault(r.get("titre"), r)
    return list(uniques.values())[:n]


# ---------------------------------------------------------------------------- mise en forme
def court(t, n: int = 90) -> str:
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def barre(note) -> str:
    n = max(0, min(5, int(note or 0)))
    return "█" * n + "░" * (5 - n) + f" {n}/5"


def _url(u) -> str | None:
    u = str(u or "").replace(" ", "%20")
    return u if re.match(r"^https?://", u) and len(u) <= 1000 else None


def lien(texte, url) -> str:
    """Lien Markdown cliquable ; texte seul si l'adresse n'est pas un lien http(s)."""
    texte = str(texte).replace("[", "(").replace("]", ")")
    u = _url(url)
    return f"[{texte}]({u.replace('(', '%28').replace(')', '%29')})" if u else texte


def lieu_court(lieu) -> str:
    """« 92400 Courbevoie, France » -> « Courbevoie (92) » ; « La Défense, A8, France » -> « La Défense »."""
    t = re.sub(r"\s+", " ", str(lieu or "")).strip()
    m = re.search(r"\bparis\s*(\d{1,2})\s*e(?:r|me|ème)?\b", t, re.I)
    if m:
        return f"Paris {int(m.group(1))}e" if m.group(1) != "1" else "Paris 1er"
    m = re.search(r"\b(\d{2})\d{3}\s+([^,]+)", t) or re.search(r"^()([^,]+?)\s*-\s*(\d{2})\b", t)
    if m:
        dep, ville = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(2))
        return court(ville, 40) + ("" if ville.lower().startswith("paris") else f" ({dep})")
    ville = t.split(",")[0].strip()
    return court(ville, 40) if ville and ville.lower() != "france" else "Île-de-France"


def nom_fichier(chemin) -> str:
    return str(chemin).replace("\\", "/").split("/")[-1]


def _nombre(p: float) -> str:
    return f"{float(p):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def longueur(t) -> int:
    """Longueur comptée comme Discord (unités UTF-16 : un émoji compte pour deux)."""
    return len(str(t).encode("utf-16-le")) // 2


def _horodatage() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def carte(titre: str, couleur: int, description: str = "", url: str | None = None,
          champs: list[tuple[str, str, bool]] | None = None, pied: str = "") -> dict:
    """Embed Discord aux limites respectées."""
    e: dict = {"title": court(titre, LIM["titre"]), "color": couleur, "timestamp": _horodatage()}
    if description:
        e["description"] = description[: LIM["description"]]
    if _url(url):
        e["url"] = _url(url)
    if champs:
        e["fields"] = [{"name": court(n, LIM["nom"]) or "—", "value": (str(v) or "—")[: LIM["valeur"]], "inline": i}
                       for n, v, i in champs[: LIM["champs"]]]
    if pied:
        e["footer"] = {"text": pied[: LIM["pied"]]}
    return e


def taille(e: dict) -> int:
    return sum(map(longueur, [e.get("title", ""), e.get("description", ""), e.get("footer", {}).get("text", "")]
                   + [t for f in e.get("fields", []) for t in (f["name"], f["value"])]))


def lots(embeds: list[dict]) -> list[list[dict]]:
    """Regroupe les cartes en envois de 10 cartes et moins de 6 000 caractères."""
    res, courant, total = [], [], 0
    for e in embeds:
        while taille(e) > LIM["total"]:  # carte seule trop grosse : description raccourcie
            d = e.get("description", "")
            if not d:
                e = {**e, "fields": e.get("fields", [])[:-1]}
                continue
            e = {**e, "description": d[: max(0, len(d) - max(20, (taille(e) - LIM["total"]) // 2))]}
        t = taille(e)
        if courant and (len(courant) >= LIM["embeds"] or total + t > LIM["total"]):
            res.append(courant)
            courant, total = [], 0
        courant.append(e)
        total += t
    if courant:
        res.append(courant)
    return res


def _noms_sources(o: dict) -> list[str]:
    srcs = o.get("sources") or ([o["site"]] if o.get("site") else [])
    return [str(SOURCES.get(s, s)) for s in srcs]


# ---------------------------------------------------------------------------- cartes par salon
def est_prioritaire(o: dict) -> bool:
    """Pépite : note >= 4/5, ou entreprise cible prioritaire dès 3/5."""
    n = int(o.get("note") or 0)
    return n >= NOTE_MIN or (bool(o.get("cible")) and n >= config.NOTE_ALERTE_CIBLE)


def _etiquettes(o: dict) -> str:
    cv_pret = bool(o.get("cv")) and "ATTENTION" not in str(o.get("cv_remarque") or "")
    return " · ".join(["📅 Sept. 2027" if o.get("sept27") == "Oui" else "📅 Rentrée à vérifier",
                       "⏱️ 24 mois" if o.get("duree24") == "Oui" else "⏱️ Durée à vérifier",
                       f"📍 {lieu_court(o.get('lieu'))}"] + (["📄 CV prêt"] if cv_pret else []))


def _attention(o: dict) -> list[str]:
    points = []
    if o.get("sept27") != "Oui":
        points.append("Date de rentrée non précisée : demander si septembre 2027 est possible")
    if o.get("duree24") != "Oui":
        points.append("Durée non précisée : 24 mois à confirmer")
    points += [f"{e[0].upper()}{e[1:]}" for _, p, e in o.get("detail", []) if float(p) < 0]
    return points


def _pied_score(o: dict) -> str:
    d = [x for x in o.get("detail", []) if float(x[1])]
    n = int(o.get("note") or 0)
    return "  ".join(f"{c} {'+' if p > 0 else '-'}{_nombre(abs(p))}" for c, p, _ in d) + (f"  = {n}/5" if d else f"Note {n}/5")


def cartes_prioritaires(al: dict) -> list[dict]:
    res = []
    for o in sorted(filter(est_prioritaire, al.get("offres", [])), key=lambda o: -int(o.get("note") or 0)):
        n = int(o.get("note") or 0)
        champs = [("Entreprise", court(o.get("entreprise"), 60), True), ("Lieu", lieu_court(o.get("lieu")), True),
                  ("Publiée", o.get("date_fr") or "date inconnue", True)]
        plus = sorted((x for x in o.get("detail", []) if x[1] > 0 and x[0] != "Base"), key=lambda x: -x[1])[:4]
        if plus:
            champs.append(("Pourquoi ça matche", "\n".join(f"• {e[0].upper()}{court(e[1:], 110)}" if not e.startswith("septembre")
                                                           else f"• Rentrée de {e}" for _, _, e in plus), False))
        attention = _attention(o)
        if attention:
            champs.append(("Points d'attention", "\n".join(f"• {court(x, 140)}" for x in attention), False))
        if o.get("cv"):
            champs.append(("CV à joindre", f"`{nom_fichier(o['cv'])}`", False))
        liens = [lien("Voir l'offre", o.get("lien"))]
        for l in o.get("liens_sources", []):
            if l.get("url") and l["url"] != o.get("lien"):
                liens.append(lien(SOURCES.get(l.get("source"), "Autre source"), l["url"]))
        if _url(o.get("lien")):
            champs.append(("Liens", " · ".join(dict.fromkeys(liens[:5])), False))
        res.append(carte(o.get("poste", "Offre"), COULEURS["emeraude" if n >= 5 else "or"],
                         f"**{barre(n)}**\n{_etiquettes(o)}", o.get("lien"), champs, pied=_pied_score(o)))
    return res


def cartes_toutes(al: dict) -> list[dict]:
    """Digest : 10 offres par carte, 3 cartes au plus, triées par note. Le reste est compté, jamais caché."""
    toutes = sorted(al.get("toutes_nouvelles", []), key=lambda o: -int(o.get("note") or 0))
    if not toutes:
        return []
    montrees = toutes[: OFFRES_PAR_CARTE * CARTES_DIGEST]
    s = "s" if len(toutes) > 1 else ""
    res = []
    for i in range(0, len(montrees), OFFRES_PAR_CARTE):
        lignes = []
        for o in montrees[i: i + OFFRES_PAR_CARTE]:
            marques = [m for m, ok in (("📅 Sept. 2027", o.get("sept27") == "Oui"), ("⏱️ 24 mois", o.get("duree24") == "Oui")) if ok]
            lignes.append(f"**{barre(o.get('note'))}** {lien(court(o.get('poste'), 75), o.get('lien'))}\n"
                          + " · ".join([court(o.get("entreprise"), 40), lieu_court(o.get("lieu")), " + ".join(_noms_sources(o)) or "—"] + marques))
        titre = f"{len(toutes)} nouvelle{s} offre{s}" if not al.get("apercu") else f"{len(toutes)} offre{s} déjà connue{s}"
        if len(montrees) > OFFRES_PAR_CARTE:
            titre += f" ({i + 1} à {i + len(lignes)})"
        res.append(carte(titre, COULEURS["bleu"], "\n\n".join(lignes)))
    reste = len(toutes) - len(montrees)
    if reste:
        res[-1]["description"] += (f"\n\n… et {reste} autre{'s' if reste > 1 else ''}, note "
                                   f"{int(toutes[len(montrees)].get('note') or 0)} ou moins : voir dashboard.html.")
    res[-1]["footer"] = {"text": "Triées par note. À vérifier sur le site de l'employeur."}
    return res


def offres_indirectes(al: dict) -> list:
    """Offres Thales, Safran, BPCE, Doctolib qui ne sont pas déjà comptées comme prioritaires (notification Windows)."""
    deja = {o.get("lien") for o in al.get("offres", []) if est_prioritaire(o)}
    return [o for o in al.get("cibles_indirectes", []) if o.get("lien") not in deja]


def cartes_cibles(al: dict) -> list[dict]:
    res = []
    for c in al.get("cibles", []):
        champs = [(f"« {d['mot']} »", f"{d['avant']} → **{d['apres']}** ({d['apres'] - d['avant']:+d})", True) for d in c.get("diffs", [])]
        if c.get("mentions"):
            champs.append(("Nouvelle mention", "\n".join(f"• {court(m, 80)}" for m in c["mentions"]), False))
        if not champs:
            champs = [("Changement", court(c.get("detail"), 600), False)]
        res.append(carte(f"{court(c.get('entreprise'), 80)} : page carrières modifiée", COULEURS["violet"],
                         "Nombre de mentions sur la page, avant → maintenant.\n" + lien("Ouvrir la page carrières", c.get("url")),
                         c.get("url"), champs, pied="Un mot-clé n'est pas une offre : ouvrir la page et vérifier."))
    for o in al.get("cibles_indirectes", []):
        n = int(o.get("note") or 0)
        res.append(carte(o.get("poste", "Offre"), COULEURS["violet"], f"**{barre(n)}**\n{_etiquettes(o)}", o.get("lien"),
                         [("Cible", str(o.get("cible") or "—"), True), ("Entreprise", court(o.get("entreprise"), 60), True),
                          ("Trouvée sur", " + ".join(_noms_sources(o)) or "—", True),
                          ("Liens", lien("Voir l'offre", o.get("lien")), False)], pied=_pied_score(o)))
    return res


def cartes_relances(al: dict, rappels: list, a_venir: list | None = None) -> list[dict]:
    """Une carte pour les relances dues, une pour le calendrier. Rien s'il n'y a ni relance ni rappel du moment."""
    dues = sorted(al.get("relances", []), key=lambda r: -int(r.get("retard") or 0))
    if not dues and not rappels:
        return []
    res = []
    if dues:
        lignes = []
        for r in dues:
            retard = int(r.get("retard") or 0)
            lignes.append(f"{'🔴' if retard else '🟠'} **{court(r.get('entreprise'), 60)}** : {lien(court(r.get('poste'), 80), r.get('lien'))}\n"
                          f"Envoyée le {r.get('date_candidature_fr') or '—'} · relance prévue le {r.get('date_relance_fr')} · "
                          + (f"**{retard} j de retard**" if retard else "**aujourd'hui**") + f" · ligne {r.get('ligne', '—')} du suivi")
        s = "s" if len(dues) > 1 else ""
        res.append(carte(f"{len(dues)} relance{s} à faire", COULEURS["rouge" if any(int(r.get("retard") or 0) for r in dues) else "orange"],
                         "\n\n".join(lignes), pied="Une seule relance par candidature, puis statut « Relancée » dans le suivi."))
    actifs = {(r.get("titre"), r.get("date")) for r in rappels}
    lignes = []
    for r in rappels + [x for x in (a_venir or []) if (x.get("titre"), x.get("date")) not in actifs]:
        x = int(r.get("ecart") or 0)
        lignes.append(f"**{'Jour J' if x == 0 else f'J-{x}' if x > 0 else f'J+{-x}'}** · {r['date_fr']} · {lien(court(r.get('titre'), 100), r.get('lien'))}"
                      + (f"\n{court(r.get('detail'), 300)}" if (r.get("titre"), r.get("date")) in actifs and r.get("detail") else ""))
    if lignes:
        res.append(carte("Prochaines échéances", COULEURS["orange"], "\n\n".join(lignes)))
    return res


REMARQUE_SANS_GRAVITE = re.compile(r"g[ée]r[ée]e\(s\) par un CFA|^Ignor[ée]", re.I)


def etat_source(s: dict | None) -> tuple[str, str]:
    """(pastille, explication) : 🟢 OK, 🟡 limité, 🔴 erreur, ⚪ pas interrogée."""
    if s is None:
        return "⚪", "pas interrogée cette fois"
    brut, remarque = int(s.get("brut") or 0), str(s.get("remarque") or "")
    if REMARQUE_SANS_GRAVITE.search(remarque):
        remarque = ""
    limite = bool(s.get("bloque")) and "429" in (remarque or "429")
    texte = f"{brut} annonces, {int(s.get('retenues') or 0)} fiches retenues"
    if limite:
        return "🟡", (texte + ", puis limité (429)" if brut else "limité (429), nouvel essai à la prochaine veille")
    if not brut and (remarque or s.get("bloque")):
        return "🔴", "erreur : " + court(remarque or "accès refusé", 90)
    if remarque:
        return "🟡", f"{texte} ; {court(remarque, 70)}"
    return ("🟢", texte) if brut else ("🟡", "aucun résultat")


def _etat_excel(st: dict, al: dict) -> str:
    etat = st.get("excel_etat") or ("en_attente" if al.get("erreur_suivi") else "ok" if "suivi OK" in str(st.get("excel")) else "non_modifie")
    if etat == "en_attente":
        return "🟡 en attente (fichier ouvert)" if "ouvert" in str(al.get("erreur_suivi") or st.get("excel")) else "🔴 non synchronisé"
    n = st.get("excel_ajoutees")
    return "🟢 à jour" + (f", {n} ajout{'s' if n > 1 else ''}" if n else "") if etat == "ok" else "⚪ non modifié"


def carte_logs(al: dict) -> list[dict]:
    st = al.get("stats")
    if not st:
        return []
    etats = {src: etat_source((st.get("sources") or {}).get(src)) for src in SOURCES}
    duree = float(al.get("duree_totale_s") or st.get("duree_s") or 0)
    temps = f"{_nombre(round(duree / 60, 1))} min" if duree >= 60 else f"{duree:.0f} s"
    champs = [("Temps total", temps, True), ("Nouvelles fiches", str(st.get("nouvelles", 0)), True),
              ("Doublons fusionnés", str(st.get("doublons", "—")), True),
              ("Annonces lues", str(st.get("analysees", 0)), True), ("Fiches retenues", str(st.get("retenues", 0)), True),
              ("Excel", _etat_excel(st, al), True)]
    ratees = [k for k, v in (al.get("etapes") or {}).items() if v]
    if ratees:
        champs.append(("Étapes en échec", ", ".join(ratees), False))
    if al.get("erreur_suivi"):
        champs.append(("Suivi", court(al["erreur_suivi"], 300), False))
    grave = ratees or any(p == "🔴" for p, _ in etats.values())
    titre = "Veille terminée" + (", avec des erreurs" if grave else "") + (" (test)" if st.get("test") else "")
    return [carte(titre, COULEURS["ardoise"], "\n".join(f"{p} **{SOURCES[s]}** : {t}" for s, (p, t) in etats.items()), champs=champs,
                  pied="Détails : dashboard.html et dernier_rapport.md")]


def cartes_salons(al: dict, rappels: list | None = None, a_venir: list | None = None) -> dict[str, list[dict]]:
    rappels = rappels_du_jour() if rappels is None else rappels
    a_venir = echeances() if a_venir is None else a_venir
    return {"offres_prioritaires": cartes_prioritaires(al), "toutes_les_offres": cartes_toutes(al),
            "entreprises_cibles": cartes_cibles(al), "relances": cartes_relances(al, rappels, a_venir),
            "logs_veille": carte_logs(al)}


def apercu_texte(embeds: list[dict]) -> str:
    """Rendu texte d'une liste de cartes (mode essai)."""
    out = []
    for e in embeds:
        out.append(f"[#{e['color']:06X}] {e['title']}" + (f"  <{e['url']}>" if e.get("url") else ""))
        if e.get("description"):
            out += ["    " + l for l in e["description"].splitlines()]
        out += [f"    • {f['name']} : {f['value']}".replace("\n", " / ") for f in e.get("fields", [])]
        if e.get("footer"):
            out.append(f"    ({e['footer']['text']})")
    return "\n".join(out)


# ---------------------------------------------------------------------------- envoi (quotas de l'API Discord)
def _nombre_ou_zero(v) -> float:
    try:
        return max(0.0, float(v))
    except (TypeError, ValueError):
        return 0.0


def _attente_429(r) -> float:
    """Délai demandé par Discord : le plus long de l'en-tête Retry-After et du champ JSON retry_after."""
    try:
        corps = r.json()
    except ValueError:
        corps = {}
    return max(_nombre_ou_zero(r.headers.get("Retry-After")),
               _nombre_ou_zero(corps.get("retry_after") if isinstance(corps, dict) else 0)) or 2.0


def poster(url: str, corps: dict, dormir=time.sleep, essais: int = 4) -> tuple[bool, str]:
    """POST d'un webhook. 429 : attend le délai demandé puis réessaie (abandon au-delà de ATTENTE_MAX_S).
    Quota épuisé (X-RateLimit-Remaining: 0) : attend la remise à zéro avant de rendre la main."""
    import requests
    err = ""
    for i in range(essais):
        r = requests.post(url, json=corps, timeout=15, headers={"User-Agent": config.UA})
        if r.status_code == 429:
            attente = _attente_429(r)
            err = f"HTTP 429, délai demandé {attente:.0f} s"
            if attente > ATTENTE_MAX_S:
                return False, err + " : trop long, abandon"
            dormir(attente + 0.25)
            continue
        if r.status_code in (200, 204):
            if str(r.headers.get("X-RateLimit-Remaining", "")) == "0":
                dormir(min(_nombre_ou_zero(r.headers.get("X-RateLimit-Reset-After")) + 0.1, ATTENTE_MAX_S))
            return True, ""
        err = f"HTTP {r.status_code} {court(r.text, 160)}"
        if r.status_code < 500:
            break
        dormir(2.0 * (i + 1))
    return False, err


def envoyer_cartes(embeds: list[dict], url: str, nom: str, max_envois: int = 2, entete: str = "", dormir=time.sleep) -> str:
    """Poste les cartes par lots. Ne lève jamais d'exception : retourne un compte rendu."""
    paquets = lots(embeds)
    coupees = sum(len(p) for p in paquets[max_envois:])
    paquets = paquets[:max_envois]
    try:
        for i, p in enumerate(paquets):
            if i:
                dormir(PAUSE_ENVOIS_S)
            corps = {"username": nom, "embeds": p, "allowed_mentions": {"parse": []}}
            if i == 0 and entete:
                corps["content"] = entete[:1900]
            if coupees and i == len(paquets) - 1:
                corps["content"] = (corps.get("content", "") + f"\n… {coupees} carte(s) de plus : voir dashboard.html").strip()
            ok, err = poster(url, corps, dormir)
            if not ok:
                return f"Discord a refusé l'envoi {i + 1}/{len(paquets)} ({err}) : vérifier le webhook."
    except Exception as exc:
        return f"Discord impossible ({type(exc).__name__}) : la veille n'est pas affectée."
    return f"envoyé ({sum(len(p) for p in paquets)} carte(s) en {len(paquets)} envoi(s))."


def envoyer(texte: str, url: str, max_messages: int = 3, nom: str = "Veille alternance") -> str:
    """Message texte simple (tests de webhook, configurer.py). Ne lève jamais d'exception."""
    try:
        ok, err = poster(url, {"content": texte[:1900], "username": nom, "allowed_mentions": {"parse": []}})
    except Exception as exc:
        return f"Discord impossible ({type(exc).__name__}) : la veille n'est pas affectée."
    return "envoyé (1 message)." if ok else f"Discord a refusé le message ({err}) : vérifier le webhook."


# ---------------------------------------------------------------------------- notification Windows
APP_ID_TOAST = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
_PS_TOAST = r"""
$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
function Esc([string]$s) { [System.Security.SecurityElement]::Escape($s) }
$xml = '<toast activationType="protocol" launch="' + (Esc $env:VA_LIEN) + '" duration="long">' +
       '<visual><binding template="ToastGeneric"><text>' + (Esc $env:VA_TITRE) + '</text>' +
       '<text>' + (Esc $env:VA_CORPS) + '</text><text>' + (Esc $env:VA_PIED) + '</text>' +
       '</binding></visual></toast>'
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml($xml)
$toast = [Windows.UI.Notifications.ToastNotification]::new($doc)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:VA_APPID).Show($toast)
"""


def resume_windows(al: dict, rappels: list | None = None) -> tuple[str, str] | None:
    rappels = rappels or []
    offres = [o for o in al.get("offres", []) if est_prioritaire(o)]
    cibles, relances, indirectes = list(al.get("cibles", [])), list(al.get("relances", [])), offres_indirectes(al)
    if not (offres or cibles or relances or indirectes or rappels):
        return None
    parts = [t for n, t in ((offres, f"{len(offres)} offre(s) prioritaire(s)"),
                            (indirectes, f"{len(indirectes)} offre(s) Thales/Safran/BPCE/Doctolib"),
                            (cibles, f"{len(cibles)} page(s) carrières modifiée(s)"),
                            (relances, f"{len(relances)} relance(s) due(s)"), (rappels, f"{len(rappels)} rappel(s)")) if n]
    lignes = [f"{court(o.get('entreprise'), 30)} — {court(o.get('poste'), 60)} ({o.get('note')}/5)" for o in offres + indirectes]
    lignes += [f"Page carrières : {court(c.get('entreprise'), 40)}" for c in cibles]
    lignes += [f"Relance : {court(r.get('entreprise'), 40)}" for r in relances]
    lignes += [f"Rappel : {court(r.get('titre'), 70)}" for r in rappels]
    corps = "\n".join(lignes[:3]) + (f"\n… et {len(lignes) - 3} autre(s)" if len(lignes) > 3 else "")
    return "Veille alternance : " + ", ".join(parts), corps


def notifier_windows(titre: str, corps: str) -> str:
    if os.name != "nt":
        return "Notification Windows ignorée (pas sous Windows)."
    cible = config.DASHBOARD if config.DASHBOARD.exists() else config.RAPPORT
    env = dict(os.environ, VA_TITRE=court(titre, 120), VA_CORPS=str(corps)[:500],
               VA_PIED="Clique pour ouvrir le tableau de bord. Rien n'a été envoyé aux recruteurs.",
               VA_LIEN=cible.as_uri(), VA_APPID=APP_ID_TOAST)
    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-EncodedCommand", base64.b64encode(_PS_TOAST.encode("utf-16-le")).decode("ascii")]
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="oem", errors="replace", timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            return f"Notification Windows impossible : {court(r.stderr or r.stdout, 200)}"
    except Exception as exc:
        return f"Notification Windows impossible ({type(exc).__name__}) : la veille n'est pas affectée."
    return "Notification Windows affichée."


# ---------------------------------------------------------------------------- orchestration
def notifier(essai: bool = False, al: dict | None = None, rappels: list | None = None, apercu: bool = False,
             seulement: str = "") -> str:
    al = charger_alertes() if al is None else al
    rappels = rappels_du_jour() if rappels is None else rappels
    salons = cartes_salons(al, rappels)
    toast = resume_windows(al, rappels)
    if essai:
        sortie = []
        for s, cartes_ in salons.items():
            p = lots(cartes_)
            sortie.append(f"--- SALON #{s} (essai, rien n'est envoyé) : {len(cartes_)} carte(s), {len(p)} envoi(s), "
                          f"tailles {[sum(taille(e) for e in x) for x in p]} ---")
            sortie.append(apercu_texte(cartes_) if cartes_ else "(rien à publier dans ce salon)")
        sortie.append("--- NOTIFICATION WINDOWS (essai, non affichée) ---")
        sortie.append("\n".join(toast) if toast else "(rien de prioritaire : pas de notification Windows)")
        sortie.append("--- ROUTAGE DES WEBHOOKS ---\n" + table_routage() + "\n--- FIN ---")
        return "\n".join(sortie)
    comptes = [] if apercu else [notifier_windows(*toast) if toast else "Rien de prioritaire : pas de notification Windows."]
    urls, origines, remarques = lire_webhooks()
    comptes += [f"⚠️ {r}" for r in remarques]
    for s, cartes_ in salons.items():
        if seulement and s != seulement:
            continue
        if not cartes_:
            comptes.append(f"#{s} : rien de neuf, rien d'envoyé.")
        elif not urls[s]:
            comptes.append(f"#{s} : aucun webhook (salon ignoré).")
        else:
            entete = "Aperçu du nouveau format, avec de vraies offres déjà connues (aucune nouveauté)." if apercu else ""
            comptes.append(f"#{s} ({origines[s]}) : " + envoyer_cartes(cartes_, urls[s], "Veille alternance",
                                                                        MAX_ENVOIS.get(s, 2), entete))
    return "\n".join(comptes)


def alertes_reelles(base=None, max_prioritaires: int = 2) -> dict:
    """Vraies données de la base pour l'aperçu Discord : meilleures offres encore ouvertes, dernière exécution.
    Lecture seule : ni les alertes ni l'historique ne sont modifiés."""
    from .dashboard import statuts_offres
    from .veille import _carte, cible_bloquee
    al = database.lire_alertes(base)
    with database.ouvrir(base) as c:
        offres, suivi = database.offres(c), database.suivi(c)
    statuts = statuts_offres(offres, suivi)
    cartes_ = []
    for o in offres:
        if statuts[o["id"]] != "Écartée":
            o["pourquoi"] = ""
            cartes_.append({**_carte(o), "cv": o.get("cv") or "", "cv_remarque": o.get("cv_remarque") or ""})
    cartes_.sort(key=lambda o: (-o["note"], not o["cv"], o["sept27"] != "Oui", o["entreprise"].lower()))
    return {**al, "apercu": True, "offres": [o for o in cartes_ if est_prioritaire(o)][:max_prioritaires],
            "toutes_nouvelles": cartes_[:OFFRES_PAR_CARTE],
            "cibles_indirectes": [{**o, "cible": cible_bloquee(o["entreprise"])} for o in cartes_
                                  if cible_bloquee(o["entreprise"]) and o["note"] >= config.NOTE_ALERTE_CIBLE][:2]}


def donnees_fictives() -> tuple[dict, list]:
    """Alertes fictives couvrant les 5 salons : pour --essai-salons (texte) et les tests. Jamais envoyées sur Discord."""
    d1 = [["Base", 1.0, "offre d'alternance retenue"], ["Domaine", 1.0, "dans l'intitulé : Data / Big Data"],
          ["Rentrée", 1.5, "septembre 2027 cité"], ["Durée", 1.0, "24 mois / 2 ans"], ["Lieu", 0.5, "Yvelines / La Défense / Paris Ouest"]]
    d2 = [["Base", 1.0, "offre d'alternance retenue"], ["Domaine", 1.0, "dans l'intitulé : Cloud, DevOps"],
          ["Durée", 1.0, "24 mois / 2 ans"], ["Niveau", 0.5, "Bac+4/5, master ou ingénieur"], ["Lieu", 0.5, "Yvelines / La Défense / Paris Ouest"]]
    x = "https://exemple.invalid/"
    al = {
        "offres": [
            {"entreprise": "ESSAI Data Corp", "poste": "Alternance Data Engineer (septembre 2027)", "note": 5, "lien": x + "1",
             "lieu": "78280 Guyancourt, France", "sources": ["indeed", "hellowork"], "sept27": "Oui", "duree24": "Oui",
             "liens_sources": [{"source": "indeed", "url": x + "1"}, {"source": "hellowork", "url": x + "1b"}],
             "date_fr": "30/12/2026", "detail": d1, "cv": "candidatures\\ESSAI_Data_Corp\\CV_Exemple_ESSAI_Data_Corp.pdf", "cv_remarque": ""},
            {"entreprise": "ESSAI Cloud SAS", "poste": "Apprenti(e) Ingénieur Cloud & DevOps", "note": 4, "lien": x + "2",
             "lieu": "La Défense, A8, France", "sources": ["labonnealternance"], "sept27": "Non", "duree24": "Oui", "detail": d2,
             "cv": "", "cv_remarque": "pas de CV pré-généré"},
            {"entreprise": "ESSAI Natixis", "poste": "Alternance analyste SOC", "note": 3, "lien": x + "6", "lieu": "Paris",
             "sources": ["indeed"], "cible": True, "detail": d2[:2]}],
        "toutes_nouvelles": [
            {"entreprise": "ESSAI Data Corp", "poste": "Alternance Data Engineer (septembre 2027)", "note": 5, "lien": x + "1",
             "lieu": "78280 Guyancourt, France", "sources": ["indeed", "hellowork"], "sept27": "Oui", "duree24": "Oui"},
            {"entreprise": "ESSAI Réseau SA", "poste": "Apprenti administrateur réseaux", "note": 2, "lien": x + "3",
             "lieu": "Nanterre - 92, France", "sources": ["labonnealternance"]},
            {"entreprise": "ESSAI Startup", "poste": "Alternance DevOps [H/F]", "note": 3, "lien": x + "5", "lieu": "Paris",
             "sources": ["hellowork"]}],
        "cibles": [{"entreprise": "ESSAI Cible", "url": x + "carrieres",
                    "diffs": [{"mot": "alternance", "avant": 2, "apres": 5}], "mentions": ["septembre 2027"]}],
        "cibles_indirectes": [{"entreprise": "ESSAI Natixis", "cible": "BPCE", "poste": "Alternance analyste SOC", "lien": x + "6",
                               "lieu": "Paris", "note": 3, "sources": ["indeed"], "detail": d2[:2]}],
        "relances": [{"entreprise": "ESSAI Relance", "poste": "Alternance data", "date_relance_fr": "30/12/2026", "lien": x + "7",
                      "date_candidature_fr": "23/12/2026", "retard": 0, "ligne": 40},
                     {"entreprise": "ESSAI Retard", "poste": "Alternance IA", "date_relance_fr": "27/12/2026", "lien": x + "8",
                      "date_candidature_fr": "20/12/2026", "retard": 3, "ligne": 41}],
        "stats": {"analysees": 420, "retenues": 61, "nouvelles": 4, "doublons": 37, "duree_s": 48, "excel_etat": "ok", "excel_ajoutees": 1, "test": True,
                  "sources": {"indeed": {"brut": 210, "retenues": 30}, "linkedin": {"brut": 0, "bloque": True, "remarque": "429 à la requête 1"},
                              "labonnealternance": {"brut": 80, "retenues": 14}, "pass.fonction-publique": {"brut": 10, "retenues": 3},
                              "hellowork": {"brut": 120, "retenues": 14}}},
        "duree_totale_s": 66, "etapes": {"offres": 0, "cibles": 0, "relances": 0},
    }
    rappels = [{"titre": "ESSAI : réouverture d'un site carrières", "detail": "Rappel fictif.", "date": "2027-01-05",
                "lien": x + "r", "date_fr": "05/01/2027", "ecart": 6}]
    return al, rappels


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Notifications de fin de veille (5 salons Discord en cartes + Windows)")
    p.add_argument("--essai", action="store_true", help="aperçu texte des 5 salons sans rien envoyer")
    p.add_argument("--essai-salons", action="store_true", help="aperçu texte avec des données fictives (5 salons)")
    p.add_argument("--apercu", action="store_true", help="ENVOIE sur Discord un aperçu fait de vraies offres de la base (jamais de données fictives)")
    p.add_argument("--salon", choices=list(SALONS), default="", help="avec --apercu : un seul salon")
    p.add_argument("--salons", action="store_true", help="afficher le webhook utilisé par chaque salon")
    p.add_argument("--test-webhook", action="store_true", help="message de test sur chaque salon configuré")
    p.add_argument("--test-windows", action="store_true", help="afficher une notification Windows de test")
    a = p.parse_args(argv)
    configurer()
    try:
        if a.salons:
            L.info("Routage des salons Discord :\n" + table_routage())
            return 0
        if a.test_webhook:
            urls, origines, remarques = lire_webhooks()
            for r in remarques:
                L.info("⚠️ " + r)
            if not any(urls.values()):
                L.info("Aucun webhook Discord renseigné : lance configurer.bat.")
                return 0
            for s in SALONS:
                if urls[s]:
                    L.info(f"#{s} ({origines[s]}) : " + envoyer(f"✅ Test : salon #{s} de la veille alternance ({SALONS[s]}).",
                                                                urls[s], nom=f"Veille alternance · {s}"))
            return 0
        if a.test_windows:
            L.info(notifier_windows("Veille alternance : test réussi ✅",
                                    "Les alertes prioritaires (offres ≥ 4/5, entreprises cibles, relances, rappels) "
                                    "s'afficheront ici chaque lundi et jeudi."))
            return 0
        if a.apercu:
            al = alertes_reelles()
            rappels = rappels_du_jour() or echeances(n=1)  # hors période de rappel : la prochaine vraie échéance
            L.info(notifier(essai=a.essai, al=al, rappels=rappels, apercu=True, seulement=a.salon))
            return 0
        if a.essai_salons:
            al, rappels = donnees_fictives()
            L.info(notifier(essai=True, al=al, rappels=rappels))
            vides = [s for s, c in cartes_salons(al, rappels).items() if not c]
            trop = [s for s, c in cartes_salons(al, rappels).items()
                    if any(len(x) > LIM["embeds"] or sum(taille(e) for e in x) > LIM["total"] for x in lots(c))]
            ok = not vides and not trop
            L.info("RÉSULTAT : OK (5 salons construits, limites Discord respectées)" if ok
                   else f"RÉSULTAT : ÉCHEC (vides : {vides}, hors limites : {trop})")
            return 0 if ok else 1
        L.info(notifier(essai=a.essai))
        return 0
    except Exception as exc:  # la notification ne doit jamais faire échouer la veille
        L.info(f"Notification ignorée après une erreur inattendue : {type(exc).__name__}: {exc}")
        return 0
