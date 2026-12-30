# -*- coding: utf-8 -*-
"""Pipeline de la veille des offres : collecte parallèle -> tri -> dédoublonnage flou -> notation
-> SQLite -> CV pré-générés -> suivi Excel -> export -> sections du rapport et alertes."""

from __future__ import annotations

import argparse
import shutil
import tempfile
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from . import config, cv_generator, database, excel
from .analyse import raison_ecart, reperes
from .dedoublonnage import fusionner
from .journal import configurer, log
from .scoring import est_cible, noter, resume

L = log("veille")


def _md(v) -> str:
    return str(v or "").replace("|", "/").replace("\n", " ").strip()


def _date_fr(iso: str) -> str:
    try:
        return date.fromisoformat(str(iso)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return ""


def cible_bloquee(entreprise: str) -> str:
    import re
    for nom, motif in config.ENTREPRISES_BLOQUEES.items():
        if re.search(motif, entreprise or "", re.I):
            return nom
    return ""


def remarque(r: dict) -> str:
    morceaux = []
    if r["debut_avant"]:
        morceaux.append("début avant sept. 2027")
    if r["passee"]:
        morceaux.append("rentrée 2025/2026 citée")
    if r["niveau_bas"]:
        morceaux.append("niveau préparé < Bac+5")
    return " ; ".join(morceaux)


def preparer(brutes: list[dict]) -> tuple[list[dict], list[dict]]:
    """Tri + dédoublonnage + notation. Retourne (fiches retenues, offres écartées)."""
    retenues, ecartees = [], []
    for o in brutes:
        raison = raison_ecart(o)
        if raison:
            ecartees.append({**o, "raison_ecart": raison, "statut": "ecartee"})
        else:
            retenues.append(o)
    fiches = fusionner(retenues)
    for f in fiches:
        r = reperes(f)
        f["note"], f["score_detail"] = noter(f, r)
        f.update(sept27=r["sept27"], duree24=r["duree24"], bac5=r["bac5"], passee=r["passee"],
                 debut_avant=r["debut_avant"], domaines=r["dom_titre"] or r["dom_desc"], remarque=remarque(r),
                 pourquoi=resume(f["score_detail"]))
    fiches.sort(key=lambda f: (-f["note"], f["entreprise"].lower()))
    return fiches, ecartees


def statistiques(collectes, fiches: list[dict], nouvelles: list[dict], brutes: int) -> dict:
    sources: dict[str, dict] = {}
    for c in collectes:
        s = sources.setdefault(c.source, {"recherches": 0, "brut": 0, "retenues": 0, "nouvelles": 0,
                                          "duree_s": c.duree_s, "bloque": c.bloque, "remarque": ""})
        for l in c.journal:
            s["recherches"] += 1
            s["brut"] += int(l["Résultats bruts"] or 0)
            if l["Erreur"] and not s["remarque"]:
                s["remarque"] = l["Erreur"][:160]
    for cle, lot in (("retenues", fiches), ("nouvelles", nouvelles)):
        for f in lot:
            for src in f.get("sources", []):
                sources.setdefault(src, {"recherches": 0, "brut": 0, "retenues": 0, "nouvelles": 0, "duree_s": 0,
                                         "bloque": False, "remarque": ""})[cle] += 1
    return {"analysees": brutes, "retenues": len(fiches), "nouvelles": len(nouvelles), "sources": sources,
            "linkedin_429": any(c.source == "linkedin" and c.bloque for c in collectes)}


# ---------------------------------------------------------------------------- rapport
def _table(fiches: list[dict]) -> list[str]:
    t = ["| Note | Entreprise | Poste | Lieu | Sept. 2027 | 24 mois | Sources | Publiée | Remarque | Lien |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for o in fiches:
        t.append(f"| {'⭐ ' if o['note'] >= config.NOTE_CV else ''}{o['note']} | {_md(o['entreprise'])} | {_md(o['titre'])} | "
                 f"{_md(o['lieu'])[:40]} | {'Oui' if o['sept27'] else 'Non'} | {'Oui' if o['duree24'] else 'Non'} | "
                 f"{', '.join(o['sources'])} | {_date_fr(o.get('date_publication', ''))} | {_md(o.get('remarque'))} | "
                 f"[ouvrir]({o['url']}) |")
    return t


def section(debut: datetime, a, collectes, fiches, ecartees, nouvelles, synchro, cvs, export: Path | None,
            duree_collecte: float) -> str:
    duree = round((datetime.now() - debut).total_seconds() / 60, 1)
    somme = sum(c.duree_s for c in collectes)
    L_ = [f"# Rapport de veille alternance — {debut:%d/%m/%Y %H:%M}", "",
          f"Durée : {duree} min ; période : {a.jours} derniers jours ; Île-de-France"
          + (" ; **MODE TEST**" if a.test else ""), "",
          "## Sources", "",
          f"Les sources tournent en parallèle : collecte en {duree_collecte:.0f} s au lieu de {somme:.0f} s "
          f"si elles tournaient l'une après l'autre.", "",
          "| Source | Recherches | Résultats bruts | Durée | Erreurs / remarques |", "|---|---|---|---|---|"]
    for c in collectes:
        errs = [l["Erreur"] for l in c.journal if l["Erreur"]]
        L_.append(f"| {c.source} | {len(c.journal)} | {sum(l['Résultats bruts'] for l in c.journal)} | {c.duree_s:.0f} s | "
                  + (_md(errs[0])[:160] + (f" (+{len(errs) - 1} autre(s))" if len(errs) > 1 else "") if errs else "aucune")
                  + " |")
    brutes = sum(len(c.offres) for c in collectes)
    n27 = sum(1 for f in fiches if f["sept27"])
    multi = sum(1 for f in fiches if len(f["sources"]) > 1)
    L_ += ["", "## Bilan", "", f"- Annonces analysées : **{brutes}**",
           f"- Retenues : **{len(fiches)}** fiches uniques ({multi} vues sur plusieurs sources, fusionnées) ; "
           f"écartées : {len(ecartees)}"]
    if ecartees:
        import re
        raisons = Counter(re.sub(r"\s*\(.*", "", o["raison_ecart"]) for o in ecartees)
        L_.append("- Principales raisons d'écart : " + ", ".join(f"{r} ({n})" for r, n in raisons.most_common(6)))
    L_ += [f"- Annonces qui citent septembre 2027 : **{n27}**",
           f"- **Vraies nouveautés depuis la dernière veille : {len(nouvelles)}**", "",
           "## Nouvelles offres retenues (jamais vues avant)", ""]
    if nouvelles:
        par = Counter(s for f in nouvelles for s in f["sources"])
        L_ += [f"Toutes les vraies offres d'alternance retenues, quelle que soit leur note (⭐ = note ≥ {config.NOTE_CV}). "
               f"Par source : {', '.join(f'{s} {n}' for s, n in par.most_common())}. "
               "Le détail de chaque note est dans le tableau de bord (`dashboard.html`).", ""]
        L_ += _table(nouvelles)
    else:
        L_.append("Aucune nouvelle offre depuis la dernière veille.")
    if n27:
        L_ += ["", "## Toutes les offres qui citent septembre 2027 (déjà vues comprises)", ""]
        L_ += _table([f for f in fiches if f["sept27"]])
    L_ += ["", "## Ajouts au fichier de suivi", ""]
    if synchro is None:
        L_.append("Option --ajouter-au-suivi non utilisée : rien ajouté.")
    elif synchro["erreur"]:
        L_.append(f"⚠️ {synchro['erreur']} Rien n'est perdu : elles seront ajoutées à la prochaine veille.")
    elif synchro["ajoutees"]:
        L_.append(f"{len(synchro['ajoutees'])} offre(s) ajoutée(s) avec le statut « À vérifier » (note ≥ {a.seuil}) :")
        L_ += [f"- {_md(o['entreprise'])} — {_md(o['titre'])} (note {o['note']}) : {o['url']}" for o in synchro["ajoutees"]]
    else:
        L_.append(f"Aucune nouvelle offre avec une note ≥ {a.seuil} à ajouter.")
    L_ += ["", f"## CV pré-générés automatiquement (nouvelles offres, note ≥ {config.NOTE_CV})", ""]
    if a.sans_cv:
        L_.append("Option --sans-cv utilisée : aucun CV pré-généré.")
    elif cvs:
        L_ += ["CV à relire avant usage. L'offre reste « À vérifier » tant qu'elle n'est pas confirmée "
               "sur le site de l'employeur.", "", "| Entreprise | Poste | Profil | CV |", "|---|---|---|---|"]
        L_ += [f"| {_md(c['entreprise'])} | {_md(c['poste'])} | {c['profil']} | "
               f"{('`' + c['cv'] + '`') if c['cv'] else ''} {_md(c['cv_remarque'])} |" for c in cvs]
    else:
        L_.append(f"Aucune nouvelle offre éligible (note ≥ {config.NOTE_CV}, sans rentrée passée ni début avant septembre 2027).")
    # Surveillance indirecte des 4 cibles dont le site bloque
    L_ += ["", "## Surveillance indirecte : Thales, Safran, BPCE, Doctolib (via Indeed, HelloWork et La Bonne Alternance)", "",
           "Leurs sites carrières bloquent la lecture automatique : leurs offres sont repérées dans les autres sources, "
           "avec les mêmes filtres. À confirmer sur le site officiel.", "",
           "| Cible | Annonces brutes | Retenues | Nouvelles |", "|---|---|---|---|"]
    ids_new = {id(f) for f in nouvelles}
    for nom in config.ENTREPRISES_BLOQUEES:
        n_brut = sum(1 for c in collectes for o in c.offres if cible_bloquee(o["entreprise"]) == nom)
        ret = [f for f in fiches if cible_bloquee(f["entreprise"]) == nom]
        L_.append(f"| {nom} | {n_brut} | {len(ret)} | {sum(1 for f in ret if id(f) in ids_new)} |")
    ret = [f for f in fiches if cible_bloquee(f["entreprise"])]
    L_ += [""] + ([f"- {'🆕 ' if id(f) in ids_new else ''}**{_md(f['entreprise'])}** — {_md(f['titre'])} ({f['note']}/5, "
                   f"{_md(f['lieu'])}) : {f['url']}" for f in ret] or ["Aucune offre retenue pour ces 4 cibles dans cette veille."])
    errs = [(c.source, l) for c in collectes for l in c.journal if l["Erreur"] and not l["Erreur"].startswith("Ignoré")]
    L_ += ["", "## Erreurs et avertissements", ""]
    L_ += [f"- {s} « {l['Recherche']} » : {_md(l['Erreur'])}" for s, l in errs] or ["Aucune."]
    if export:
        L_ += ["", f"Export complet : `exports/{export.name}`."]
    return "\n".join(L_)


# ---------------------------------------------------------------------------- alertes
def _carte(f: dict) -> dict:
    return {"id": f.get("id"), "entreprise": f["entreprise"], "poste": f["titre"], "lien": f["url"], "lieu": f["lieu"],
            "note": f["note"], "sources": f["sources"], "liens": [l["url"] for l in f.get("liens", [])],
            "liens_sources": [{"source": l.get("source", ""), "url": l["url"]} for l in f.get("liens", [])],
            "date_fr": _date_fr(f.get("date_publication", "")), "sept27": "Oui" if f["sept27"] else "Non",
            "duree24": "Oui" if f["duree24"] else "Non", "remarque": f.get("remarque", ""),
            "pourquoi": f.get("pourquoi", ""), "detail": f.get("score_detail", []), "cible": est_cible(f["entreprise"])}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Veille gratuite des alternances en Île-de-France")
    p.add_argument("--jours", type=int, default=30, help="ancienneté maximale des annonces (défaut 30)")
    p.add_argument("--sans-linkedin", action="store_true", help="ne pas interroger LinkedIn")
    p.add_argument("--rapide", action="store_true", help="alias de --sans-linkedin")
    p.add_argument("--sans-lba", action="store_true", help="ne pas interroger La Bonne Alternance")
    p.add_argument("--sans-pass", action="store_true", help="ne pas interroger PASS (fonction publique)")
    p.add_argument("--sans-hellowork", action="store_true", help="ne pas interroger HelloWork")
    p.add_argument("--test", action="store_true", help="peu de requêtes par source ; base et suivi non modifiés")
    p.add_argument("--ajouter-au-suivi", action="store_true", help="synchroniser les offres (note ≥ seuil) vers le suivi")
    p.add_argument("--seuil", type=int, default=config.SEUIL_SUIVI, help="note minimale pour le suivi (défaut 3)")
    p.add_argument("--sans-cv", action="store_true", help="ne pas pré-générer de CV pour les offres notées 4 ou 5")
    p.add_argument("--essai-alertes", action="store_true", help="test à blanc : CV d'offres fictives dans un dossier temporaire")
    p.add_argument("--dossier-essai", help="dossier de sortie des CV pour --essai-alertes")
    p.add_argument("--renoter", action="store_true", help="recalculer la note de toutes les offres de la base (règles modifiées)")
    p.add_argument("--ligne", type=int, help="ligne du suivi dont changer le statut (avec --entreprise, --statut, --raison)")
    p.add_argument("--entreprise", default="", help="avec --ligne : entreprise attendue sur cette ligne (garde-fou)")
    p.add_argument("--statut", default="", help="avec --ligne : nouveau statut, par exemple « Écartée »")
    p.add_argument("--raison", default="", help="avec --ligne : raison, notée en commentaire dans Excel et dans la base")
    a = p.parse_args(argv)
    configurer()
    if a.ligne:
        if not (a.entreprise and a.statut and a.raison):
            p.error("--ligne demande aussi --entreprise, --statut et --raison")
        try:
            L.info("Suivi et base mis à jour, " + excel.definir_statut(a.ligne, a.statut, a.raison, a.entreprise))
            return 0
        except PermissionError:
            L.error("suivi_alternance_2027.xlsx est ouvert dans Excel : ferme-le puis relance. Rien n'est modifié.")
        except ValueError as exc:
            L.error(str(exc))
        return 1
    if a.renoter:
        return renoter()
    if a.essai_alertes:
        return essai_alertes(Path(a.dossier_essai) if a.dossier_essai else Path(tempfile.mkdtemp(prefix="essai_cv_")))

    from .sources import collecter
    debut = datetime.now()
    base = config.BASE
    if a.test:  # copie jetable : la vraie base n'est jamais modifiée par un test
        tmp = Path(tempfile.mkdtemp(prefix="veille_test_")) / "alternance.db"
        if config.BASE.exists():
            with database.ouvrir(config.BASE) as c0:
                c0.execute("PRAGMA wal_checkpoint(FULL)")
            shutil.copy(config.BASE, tmp)
        base = tmp
    L.info(f"Veille alternance du {debut:%d/%m/%Y %H:%M} — {a.jours} derniers jours, Île-de-France"
           + (" (TEST)" if a.test else ""))
    exclure = {n for n, x in (("linkedin", a.sans_linkedin or a.rapide), ("labonnealternance", a.sans_lba),
                             ("pass.fonction-publique", a.sans_pass), ("hellowork", a.sans_hellowork)) if x}
    t0 = time.time()
    collectes = collecter(a.jours, a.test, exclure)
    duree_collecte = time.time() - t0
    brutes = [o for c in collectes for o in c.offres]
    fiches, ecartees = preparer(brutes)

    jour = date.today().isoformat()
    nouvelles: list[dict] = []
    with database.ouvrir(base) as c:
        importes = database.importer_historique(c)
        if importes:
            L.info(f"Historique de l'ancienne veille importé : {importes} clés.")
        for f in fiches:
            oid, neuve = database.enregistrer_offre(c, f, jour)
            f["id"] = oid
            if neuve and not any(database.deja_vue_historique(c, l["url"], excel.cle_offre(f["entreprise"], f["titre"]))
                                 for l in f["liens"]):
                nouvelles.append(f)
    cvs: list[dict] = []
    if not a.sans_cv and nouvelles:
        L.info("\nPré-génération des CV (nouvelles offres notées 4 ou 5) :")
        racine = Path(tempfile.mkdtemp(prefix="cv_test_")) if a.test else None
        cvs = cv_generator.pregenerer(nouvelles, racine)
        with database.ouvrir(base) as c:
            for r in cvs:
                if r.get("id"):
                    database.maj_cv(c, r["id"], r["cv"], r["cv_remarque"], r["profil"])
    synchro = None
    if a.ajouter_au_suivi:
        synchro = excel.synchroniser(a.seuil, base=base, test=a.test)
        if synchro["erreur"]:
            L.warning(synchro["erreur"])
    else:
        excel.miroir_suivi(base=base)
    journal = [{**l} for c_ in collectes for l in c_.journal]
    doublons = max(0, len(brutes) - len(ecartees) - len(fiches))
    export = excel.exporter(fiches, ecartees, journal) if not a.test else None

    stats = statistiques(collectes, fiches, nouvelles, len(brutes))
    stats["doublons"] = doublons
    stats.update(debut=debut.isoformat(timespec="seconds"), duree_s=round((datetime.now() - debut).total_seconds(), 1),
                 duree_collecte_s=round(duree_collecte, 1), duree_sequentielle_s=round(sum(x.duree_s for x in collectes), 1),
                 mode="test" if a.test else ("rapide" if a.rapide or a.sans_linkedin else "complet"), test=a.test,
                 erreurs=[f"{c_.source} : {l['Erreur'][:160]}" for c_ in collectes for l in c_.journal
                          if l["Erreur"] and not l["Erreur"].startswith("Ignoré")][:10])
    if synchro is None:
        stats["excel"] = "suivi non modifié (option --ajouter-au-suivi absente)"
        stats["excel_etat"] = "non_modifie"
    elif synchro["erreur"]:
        stats["excel"] = "EN ATTENTE : " + synchro["erreur"]
        stats["excel_etat"] = "en_attente"
    else:
        stats["excel"] = f"suivi OK, {len(synchro['ajoutees'])} offre(s) ajoutée(s) (« À vérifier », note ≥ {a.seuil})"
        stats.update(excel_etat="ok", excel_ajoutees=len(synchro["ajoutees"]))
    if export:
        stats["excel"] += f" ; export exports/{export.name}"

    md = section(debut, a, collectes, fiches, ecartees, nouvelles, synchro, cvs, export, duree_collecte)
    par_id = {r.get("id"): r for r in cvs}
    prioritaires = []
    for f in nouvelles:
        if f["note"] >= config.NOTE_PRIORITAIRE or (est_cible(f["entreprise"]) and f["note"] >= config.NOTE_ALERTE_CIBLE):
            carte = _carte(f)
            r = par_id.get(f["id"], {})
            carte.update(cv=r.get("cv", ""), cv_remarque=r.get("cv_remarque", ""),
                         profil=r.get("profil", ""))
            prioritaires.append(carte)
    database.poser_section("offres", md, base)
    database.poser_alerte("offres", prioritaires, base)
    database.poser_alerte("toutes_nouvelles", [_carte(f) for f in nouvelles], base)
    database.poser_alerte("cibles_indirectes", [
        {**_carte(f), "cible": cible_bloquee(f["entreprise"])} for f in nouvelles
        if cible_bloquee(f["entreprise"]) and f["note"] >= config.NOTE_ALERTE_CIBLE], base)
    database.poser_alerte("erreur_suivi", synchro["erreur"] if synchro else "", base)
    database.poser_alerte("stats", stats, base)
    if not a.test:
        with database.ouvrir(base) as c:
            database.enregistrer_execution(c, stats)

    L.info(f"\nAnalysées : {len(brutes)} | retenues : {len(fiches)} | écartées : {len(ecartees)} | "
           f"nouvelles : {len(nouvelles)}")
    L.info(f"Collecte : {duree_collecte:.0f} s en parallèle (au lieu de {stats['duree_sequentielle_s']:.0f} s à la suite)")
    if synchro is not None:
        L.info(synchro["erreur"] or f"Ajoutées au suivi (statut « À vérifier ») : {len(synchro['ajoutees'])}")
    L.info(f"CV pré-générés : {sum(1 for r in cvs if r['cv'] and not r['cv_remarque'])}")
    if export:
        L.info(f"Export : {export}")
    if a.test:
        L.info(f"(TEST : base jetable {base})")
    return 0


def renoter(base: Path | None = None) -> int:
    """Recalcule note et détail de chaque offre de la base avec les règles actuelles (rien n'est supprimé ;
    l'historique des notes garde une ligne par changement)."""
    garanties = {"labonnealternance", "hellowork", "pass.fonction-publique"}
    jour = date.today().isoformat()
    changes = []
    with database.ouvrir(base) as c:
        for o in database.offres(c) + database.offres(c, "ecartee"):
            o["alternance_garantie"] = bool(garanties & set(o["sources"]))
            r = reperes(o)
            note, detail = noter(o, r)
            if note != o["note"] or detail != o["score_detail"]:
                import json
                c.execute("UPDATE offres SET note = ?, score_detail = ?, sept27 = ?, duree24 = ?, bac5 = ?, remarque = ? "
                          "WHERE id = ?", (note, json.dumps(detail, ensure_ascii=False), int(r["sept27"]),
                                           int(r["duree24"]), int(r["bac5"]), remarque(r), o["id"]))
                if note != o["note"]:
                    c.execute("INSERT INTO scores VALUES (?, ?, ?, ?)", (o["id"], jour, note, json.dumps(detail, ensure_ascii=False)))
                    changes.append((o["note"], note, o["entreprise"], o["titre"]))
    for avant, apres, e, t_ in changes:
        L.info(f"   {avant} -> {apres}  {e[:30]} — {t_[:70]}")
    L.info(f"Notes recalculées : {len(changes)} changement(s).")
    return 0


def essai_alertes(dossier: Path) -> int:
    """Test à blanc, sans réseau : 2 offres fictives -> CV dans un dossier temporaire."""
    fictives = [
        {"id": None, "entreprise": "Exemple Data SA", "titre": "Alternance Data Engineer — Python / SQL (H/F)",
         "url": "https://exemple.invalid/offre-1", "lieu": "Guyancourt (78)", "note": 5, "description": "",
         "passee": False, "debut_avant": False},
        {"id": None, "entreprise": "Exemple Cloud", "titre": "Apprenti(e) Ingénieur Cloud & DevOps",
         "url": "https://exemple.invalid/offre-2", "lieu": "La Défense (92)", "note": 4, "description": "",
         "passee": False, "debut_avant": False},
    ]
    L.info(f"ESSAI (offres fictives, rien n'est écrit dans le suivi) -> {dossier}")
    res = cv_generator.pregenerer(fictives, dossier)
    ok = sum(1 for r in res if r["cv"] and not r["cv_remarque"])
    L.info(f"CV produits : {ok}/{len(fictives)}")
    for r in res:
        pdf = Path(r["cv"]) if Path(r["cv"]).is_absolute() else config.RACINE / r["cv"]
        if r["cv"]:
            L.info(f"   {pdf} : {cv_generator.pages_pdf(pdf)} page(s)")
    return 0 if ok == len(fictives) else 1
