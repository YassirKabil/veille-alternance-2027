# -*- coding: utf-8 -*-
"""Base SQLite `data/alternance.db` : source de vérité unique.

Tables :
  offres      une fiche par offre (après dédoublonnage), note, détail de la note, 1re et dernière vue,
              état de synchronisation avec le suivi Excel ;
  liens       toutes les sources d'une offre (Indeed, LBA, PASS…) ;
  scores      historique des notes (une ligne quand la note change) ;
  executions  une ligne par veille (durée, offres par source, statut Excel, erreurs) ;
  alertes     éléments de la dernière veille lus par le notifier (remplace alertes_derniere_veille.json) ;
  sections    sections markdown du rapport écrites par chaque étape ;
  suivi       miroir en lecture du suivi Excel (statuts, dates) pour le tableau de bord ;
  decisions   historique des décisions prises après vérification d'une offre (statut + raison).

Une offre passée « ecartee » par une décision le reste aux veilles suivantes (rien n'est jamais supprimé).
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS offres (
    id INTEGER PRIMARY KEY,
    empreinte TEXT UNIQUE NOT NULL,
    entreprise TEXT, titre TEXT, lieu TEXT, description TEXT,
    url TEXT, date_publication TEXT, debut_connu TEXT,
    note INTEGER, score_detail TEXT, remarque TEXT, domaines TEXT,
    sept27 INTEGER, duree24 INTEGER, bac5 INTEGER,
    statut TEXT DEFAULT 'retenue', raison_ecart TEXT,
    premiere_vue TEXT, derniere_vue TEXT,
    synchro_suivi INTEGER DEFAULT 0,
    cv TEXT, cv_remarque TEXT, profil TEXT
);
CREATE TABLE IF NOT EXISTS liens (
    offre_id INTEGER REFERENCES offres(id) ON DELETE CASCADE,
    source TEXT, url TEXT, date_publication TEXT, vu_le TEXT,
    PRIMARY KEY (offre_id, url)
);
CREATE INDEX IF NOT EXISTS liens_url ON liens(url);
CREATE TABLE IF NOT EXISTS scores (
    offre_id INTEGER REFERENCES offres(id) ON DELETE CASCADE,
    le TEXT, note INTEGER, detail TEXT
);
CREATE TABLE IF NOT EXISTS executions (
    id INTEGER PRIMARY KEY, debut TEXT, fin TEXT, duree_s REAL, mode TEXT,
    analysees INTEGER, retenues INTEGER, nouvelles INTEGER,
    sources TEXT, excel TEXT, erreurs TEXT
);
CREATE TABLE IF NOT EXISTS alertes (cle TEXT PRIMARY KEY, valeur TEXT, le TEXT);
CREATE TABLE IF NOT EXISTS sections (nom TEXT PRIMARY KEY, markdown TEXT, le TEXT);
CREATE TABLE IF NOT EXISTS suivi (
    ligne INTEGER PRIMARY KEY, entreprise TEXT, poste TEXT, lien TEXT, lieu TEXT,
    note INTEGER, statut TEXT, date_candidature TEXT, relance TEXT, lu_le TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
    offre_id INTEGER REFERENCES offres(id) ON DELETE CASCADE,
    le TEXT, statut TEXT, raison TEXT
);
CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, valeur TEXT);
"""


def connexion(chemin: Path | None = None) -> sqlite3.Connection:
    chemin = Path(chemin or config.BASE)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(chemin, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=30000")
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript(SCHEMA)
    return c


@contextmanager
def ouvrir(chemin: Path | None = None):
    c = connexion(chemin)
    try:
        with c:
            yield c
    finally:
        c.close()


def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------- offres
def trouver(c: sqlite3.Connection, fiche: dict) -> sqlite3.Row | None:
    """Offre déjà connue : même lien (n'importe quelle source), même empreinte, ou doublon flou."""
    from .dedoublonnage import meme_offre
    urls = [l["url"] for l in fiche.get("liens", []) if l.get("url")] or [fiche.get("url", "")]
    for u in urls:
        r = c.execute("SELECT o.* FROM liens l JOIN offres o ON o.id = l.offre_id WHERE l.url = ?", (u,)).fetchone()
        if r:
            return r
    r = c.execute("SELECT * FROM offres WHERE empreinte = ?", (fiche["empreinte"],)).fetchone()
    if r:
        return r
    ent = (fiche.get("entreprise") or "").split()
    if not ent:
        return None
    for r in c.execute("SELECT * FROM offres WHERE entreprise LIKE ?", (f"%{ent[0][:20]}%",)):
        if meme_offre(dict(r), fiche):
            return r
    return None


def enregistrer_offre(c: sqlite3.Connection, f: dict, jour: str | None = None) -> tuple[int, bool]:
    """Insère ou met à jour une fiche. Retourne (id, nouvelle ?)."""
    jour = jour or date.today().isoformat()
    detail = json.dumps(f.get("score_detail", []), ensure_ascii=False)
    exist = trouver(c, f)
    champs = dict(entreprise=f["entreprise"], titre=f["titre"], lieu=f["lieu"], description=f["description"][:60000],
                  url=f["url"], date_publication=f.get("date_publication", ""), debut_connu=f.get("debut_connu", ""),
                  note=f.get("note"), score_detail=detail, remarque=f.get("remarque", ""),
                  domaines=", ".join(f.get("domaines", [])), sept27=int(bool(f.get("sept27"))),
                  duree24=int(bool(f.get("duree24"))), bac5=int(bool(f.get("bac5"))),
                  statut=f.get("statut", "retenue"), raison_ecart=f.get("raison_ecart", ""))
    if exist is None:
        cur = c.execute(
            f"INSERT INTO offres (empreinte, premiere_vue, derniere_vue, {', '.join(champs)}) "
            f"VALUES (?, ?, ?, {', '.join('?' * len(champs))})", (f["empreinte"], jour, jour, *champs.values()))
        oid, nouvelle = int(cur.lastrowid or 0), True
        c.execute("INSERT INTO scores VALUES (?, ?, ?, ?)", (oid, jour, f.get("note"), detail))
    else:
        oid, nouvelle = int(exist["id"]), False
        if len(champs["description"]) < len(exist["description"] or ""):
            champs["description"] = exist["description"]
        champs.pop("url")  # le lien principal reste celui de la première vue
        if exist["statut"] == "ecartee":  # décision prise après vérification : conservée
            champs.update(statut="ecartee", raison_ecart=exist["raison_ecart"])
        if exist["note"] != champs["note"]:
            c.execute("INSERT INTO scores VALUES (?, ?, ?, ?)", (oid, jour, champs["note"], detail))
        c.execute(f"UPDATE offres SET derniere_vue = ?, {', '.join(k + ' = ?' for k in champs)} WHERE id = ?",
                  (jour, *champs.values(), oid))
    for l in f.get("liens", []) or [{"source": f.get("source", ""), "url": f["url"], "date": f.get("date_publication", "")}]:
        if l.get("url"):
            c.execute("INSERT OR IGNORE INTO liens VALUES (?, ?, ?, ?, ?)",
                      (oid, l.get("source", ""), l["url"], l.get("date", ""), jour))
    return oid, nouvelle


def deja_vue_historique(c: sqlite3.Connection, url: str, cle: str) -> bool:
    """Compatibilité avec historique_veille.json (importé une fois dans meta)."""
    r = c.execute("SELECT 1 FROM meta WHERE cle IN (?, ?)", ("vu:" + url, "vu:" + cle)).fetchone()
    return r is not None


def importer_historique(c: sqlite3.Connection, fichier: Path | None = None) -> int:
    """Importe une seule fois historique_veille.json (offres déjà signalées par l'ancienne veille)."""
    if c.execute("SELECT 1 FROM meta WHERE cle = 'historique_importe'").fetchone():
        return 0
    fichier = Path(fichier or config.HISTORIQUE_ANCIEN)
    n = 0
    try:
        hist = json.loads(fichier.read_text(encoding="utf-8"))
        for k, v in hist.items():
            c.execute("INSERT OR IGNORE INTO meta VALUES (?, ?)", ("vu:" + k, v))
            n += 1
    except (OSError, ValueError):
        pass
    c.execute("INSERT OR REPLACE INTO meta VALUES ('historique_importe', ?)", (_maintenant(),))
    return n


def offres(c: sqlite3.Connection, statut: str = "retenue") -> list[dict]:
    lignes = c.execute("SELECT * FROM offres WHERE statut = ? ORDER BY note DESC, derniere_vue DESC", (statut,))
    res = []
    for r in lignes:
        d = dict(r)
        d["score_detail"] = json.loads(d["score_detail"] or "[]")
        d["liens"] = [dict(x) for x in c.execute("SELECT source, url, date_publication FROM liens WHERE offre_id = ?",
                                                 (d["id"],))]
        d["sources"] = sorted({x["source"] for x in d["liens"] if x["source"]})
        dec = c.execute("SELECT le, statut, raison FROM decisions WHERE offre_id = ? ORDER BY rowid DESC LIMIT 1", (d["id"],)).fetchone()
        d["decision"] = dict(dec) if dec else None
        res.append(d)
    return res


def decider(c: sqlite3.Connection, oid: int, statut: str, raison: str) -> None:
    """Enregistre une décision. « Écartée » sort l'offre des veilles (statut ecartee) ; un autre statut la réintègre."""
    ecartee = statut == "Écartée"
    c.execute("INSERT INTO decisions VALUES (?, ?, ?, ?)", (oid, _maintenant(), statut, raison))
    c.execute("UPDATE offres SET statut = ?, raison_ecart = ? WHERE id = ?",
              ("ecartee" if ecartee else "retenue", raison if ecartee else "", oid))


def a_synchroniser(c: sqlite3.Connection, seuil: int) -> list[dict]:
    return [o for o in offres(c) if not o["synchro_suivi"] and (o["note"] or 0) >= seuil]


def marquer_synchro(c: sqlite3.Connection, ids: list[int], etat: int = 1) -> None:
    c.executemany("UPDATE offres SET synchro_suivi = ? WHERE id = ?", [(etat, i) for i in ids])


def maj_cv(c: sqlite3.Connection, oid: int, cv: str, remarque: str, profil: str) -> None:
    c.execute("UPDATE offres SET cv = ?, cv_remarque = ?, profil = ? WHERE id = ?", (cv, remarque, profil, oid))


# ---------------------------------------------------------------------------- alertes / sections / exécutions
def poser_alerte(cle: str, valeur, chemin: Path | None = None) -> None:
    with ouvrir(chemin) as c:
        c.execute("INSERT OR REPLACE INTO alertes VALUES (?, ?, ?)",
                  (cle, json.dumps(valeur, ensure_ascii=False, default=str), _maintenant()))


def lire_alertes(chemin: Path | None = None) -> dict:
    with ouvrir(chemin) as c:
        return {r["cle"]: json.loads(r["valeur"]) for r in c.execute("SELECT cle, valeur FROM alertes")}


def vider_alertes(chemin: Path | None = None) -> None:
    with ouvrir(chemin) as c:
        c.execute("DELETE FROM alertes")


def poser_section(nom: str, markdown: str, chemin: Path | None = None) -> None:
    with ouvrir(chemin) as c:
        c.execute("INSERT OR REPLACE INTO sections VALUES (?, ?, ?)", (nom, markdown, _maintenant()))


def lire_sections(chemin: Path | None = None) -> dict[str, str]:
    with ouvrir(chemin) as c:
        return {r["nom"]: r["markdown"] for r in c.execute("SELECT nom, markdown FROM sections")}


def enregistrer_execution(c: sqlite3.Connection, stats: dict) -> None:
    c.execute("INSERT INTO executions (debut, fin, duree_s, mode, analysees, retenues, nouvelles, sources, excel, erreurs)"
              " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
              (stats.get("debut"), _maintenant(), stats.get("duree_s"), stats.get("mode", ""), stats.get("analysees"),
               stats.get("retenues"), stats.get("nouvelles"), json.dumps(stats.get("sources", {}), ensure_ascii=False),
               stats.get("excel", ""), json.dumps(stats.get("erreurs", []), ensure_ascii=False)))


def derniere_execution(c: sqlite3.Connection) -> dict | None:
    r = c.execute("SELECT * FROM executions ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    d = dict(r)
    d["sources"] = json.loads(d["sources"] or "{}")
    d["erreurs"] = json.loads(d["erreurs"] or "[]")
    return d


# ---------------------------------------------------------------------------- miroir du suivi
def remplacer_suivi(c: sqlite3.Connection, lignes: list[dict]) -> None:
    c.execute("DELETE FROM suivi")
    jour = _maintenant()
    c.executemany("INSERT INTO suivi VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  [(l["ligne"], l["entreprise"], l["poste"], l["lien"], l["lieu"], l.get("note"), l["statut"],
                    l.get("date_candidature", ""), l.get("relance", ""), jour) for l in lignes])


def suivi(c: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in c.execute("SELECT * FROM suivi ORDER BY ligne")]
