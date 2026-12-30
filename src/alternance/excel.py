# -*- coding: utf-8 -*-
"""Synchronisation SQLite -> suivi_alternance_2027.xlsx, et export Excel brut de chaque veille.

Garanties (règle 8 du CLAUDE.md) :
  - aucune ligne existante n'est modifiée ni supprimée : on écrit seulement dans des lignes vides (A et B vides) ;
  - les formules H (titre du CV) et N (relance) ne sont posées que si la cellule est vide ;
  - colonnes manuelles (I à M, statut G des lignes existantes) jamais touchées ;
  - Excel ouvert (PermissionError) : rien n'est perdu, les offres restent « à synchroniser » dans la base
    et partent à la veille suivante.
Seule exception, demandée explicitement : definir_statut() change le statut (G) d'UNE ligne, note la raison
en commentaire de la cellule et reporte la décision dans SQLite.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import config, database
from .analyse import normaliser
from .dedoublonnage import meme_offre
from .journal import log

L = log("excel")
COL = {"entreprise": 1, "poste": 2, "lien": 3, "lieu": 4, "date": 5, "note": 6, "statut": 7,
       "titre_cv": 8, "candidature": 13, "relance": 14}
LIEN_FONT = Font(name="Arial", size=10, color="0563C1", underline="single")


def _txt(v) -> str:
    return "" if v is None else str(v)


def _date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def cle_offre(entreprise: str, titre: str) -> str:
    return (normaliser(entreprise).split() or [""])[0] + "|" + normaliser(titre)


def lire_suivi(ws) -> list[dict]:
    lignes = []
    for l in range(2, ws.max_row + 1):
        e, p = _txt(ws.cell(l, COL["entreprise"]).value), _txt(ws.cell(l, COL["poste"]).value)
        if not (e or p):
            continue
        cand = _date(ws.cell(l, COL["candidature"]).value)
        note = ws.cell(l, COL["note"]).value
        lignes.append({"ligne": l, "entreprise": e, "poste": p, "lien": _txt(ws.cell(l, COL["lien"]).value).strip(),
                       "lieu": _txt(ws.cell(l, COL["lieu"]).value), "note": note if isinstance(note, int) else None,
                       "statut": _txt(ws.cell(l, COL["statut"]).value),
                       "date_candidature": cand.isoformat() if cand else "",
                       "relance": (cand + timedelta(days=7)).isoformat() if cand else ""})
    return lignes


def synchroniser(seuil: int = config.SEUIL_SUIVI, fichier: Path | None = None, base: Path | None = None,
                 test: bool = False) -> dict:
    """Ajoute au suivi les offres de la base (note >= seuil) qui n'y sont pas encore.
    Retourne {"ajoutees": [...], "erreur": str, "en_attente": int}."""
    fichier = Path(fichier or config.FICHIER_SUIVI)
    if not fichier.exists():
        return {"ajoutees": [], "erreur": f"Suivi introuvable ({fichier.name}) : rien ajouté.", "en_attente": 0}
    with database.ouvrir(base) as c:
        candidates = database.a_synchroniser(c, seuil)
    try:
        wb = load_workbook(fichier)
    except PermissionError:
        return {"ajoutees": [], "erreur": f"{fichier.name} est ouvert dans Excel : synchronisation reportée "
                                          f"({len(candidates)} offre(s) en attente dans la base).",
                "en_attente": len(candidates)}
    ws = wb["Suivi"]
    existantes = lire_suivi(ws)
    liens = {x["lien"] for x in existantes if x["lien"]}
    cles = {cle_offre(x["entreprise"], x["poste"]) for x in existantes}
    ajoutees, deja, ligne = [], [], 2
    for o in candidates:
        urls = {l["url"] for l in o["liens"]} | {o["url"]}
        doublon = (urls & liens) or cle_offre(o["entreprise"], o["titre"]) in cles or any(
            meme_offre({"entreprise": x["entreprise"], "titre": x["poste"], "lieu": x["lieu"]}, o) for x in existantes)
        if doublon:
            deja.append(o["id"])
            continue
        while ws.cell(ligne, 1).value not in (None, "") or ws.cell(ligne, 2).value not in (None, ""):
            ligne += 1
        ws.cell(ligne, 1, o["entreprise"])
        ws.cell(ligne, 2, o["titre"])
        c3 = ws.cell(ligne, 3, o["url"])
        c3.hyperlink, c3.font = o["url"], LIEN_FONT
        ws.cell(ligne, 4, o["lieu"])
        d = _date(o["date_publication"])
        if d:
            ws.cell(ligne, 5, d).number_format = "DD/MM/YYYY"
        ws.cell(ligne, 6, int(o["note"]))
        ws.cell(ligne, 7, "À vérifier")
        if ws.cell(ligne, 8).value in (None, ""):
            ws.cell(ligne, 8, f'=IF(B{ligne}="","",B{ligne}&"{config.SUFFIXE_TITRE}")')
        if ws.cell(ligne, 14).value in (None, ""):
            ws.cell(ligne, 14, f'=IF(M{ligne}="","",M{ligne}+7)').number_format = "DD/MM/YYYY"
        existantes.append({"ligne": ligne, "entreprise": o["entreprise"], "poste": o["titre"], "lien": o["url"],
                           "lieu": o["lieu"], "note": o["note"], "statut": "À vérifier"})
        liens |= urls
        cles.add(cle_offre(o["entreprise"], o["titre"]))
        ajoutees.append(o)
        ligne += 1
    if test:
        return {"ajoutees": ajoutees, "erreur": "", "en_attente": 0, "test": True}
    wb.calculation.fullCalcOnLoad = True
    try:
        if ajoutees:
            wb.save(fichier)
    except PermissionError:
        return {"ajoutees": [], "erreur": f"{fichier.name} est ouvert dans Excel : synchronisation reportée "
                                          f"({len(ajoutees)} offre(s) en attente dans la base).",
                "en_attente": len(ajoutees)}
    with database.ouvrir(base) as c:
        database.marquer_synchro(c, [o["id"] for o in ajoutees] + deja)
        database.remplacer_suivi(c, lire_suivi(ws))
    L.info("Suivi : %d offre(s) ajoutée(s), %d déjà présente(s)", len(ajoutees), len(deja))
    return {"ajoutees": ajoutees, "erreur": "", "en_attente": 0}


def _offre_de_la_ligne(c, x: dict) -> int | None:
    """Offre de la base qui correspond à une ligne du suivi : même lien, même clé, puis doublon flou."""
    if x["lien"]:
        r = c.execute("SELECT offre_id FROM liens WHERE url = ?", (x["lien"],)).fetchone()
        if r:
            return int(r[0])
    toutes = [dict(r) for r in c.execute("SELECT id, entreprise, titre, lieu FROM offres")]
    cle = cle_offre(x["entreprise"], x["poste"])
    for o in toutes:
        if cle_offre(o["entreprise"], o["titre"]) == cle:
            return int(o["id"])
    ref = {"entreprise": x["entreprise"], "titre": x["poste"], "lieu": x["lieu"]}
    return next((int(o["id"]) for o in toutes if meme_offre(ref, o)), None)


def definir_statut(ligne: int, statut: str, raison: str, entreprise: str, fichier: Path | None = None,
                   base: Path | None = None) -> str:
    """Change le statut d'une ligne du suivi (Excel) et enregistre la même décision dans SQLite.
    `entreprise` sert de garde-fou : la ligne doit bien être celle de cette entreprise."""
    fichier = Path(fichier or config.FICHIER_SUIVI)
    wb = load_workbook(fichier)
    ws = wb["Suivi"]
    x = next((s for s in lire_suivi(ws) if s["ligne"] == ligne), None)
    if x is None or normaliser(entreprise) not in normaliser(x["entreprise"]):
        raise ValueError(f"ligne {ligne} : « {x['entreprise'] if x else 'vide'} », pas « {entreprise} ». Rien n'est modifié.")
    statuts = [_txt(r[0].value) for r in wb["Listes"].iter_rows(min_row=2, max_col=1) if r[0].value]
    if statut not in statuts:
        raise ValueError(f"statut « {statut} » inconnu (possibles : {', '.join(statuts)}). Rien n'est modifié.")
    ws.cell(ligne, COL["statut"], statut)
    note = Comment(f"{date.today():%d/%m/%Y} : {raison}", "Veille")
    note.width, note.height = 340, 130
    ws.cell(ligne, COL["statut"]).comment = note
    wb.calculation.fullCalcOnLoad = True
    wb.save(fichier)  # PermissionError si Excel est ouvert : la base n'est alors pas modifiée non plus
    with database.ouvrir(base) as c:
        oid = _offre_de_la_ligne(c, x)
        if oid:
            database.decider(c, oid, statut, raison)
        database.remplacer_suivi(c, lire_suivi(ws))
    return (f"ligne {ligne} ({x['entreprise']}) : {x['statut'] or 'vide'} -> {statut}"
            + ("" if oid else " (offre absente de la base : Excel seulement)"))


def miroir_suivi(fichier: Path | None = None, base: Path | None = None) -> list[dict]:
    """Relit le suivi (lecture seule) et met à jour le miroir de la base. Excel ouvert : lecture quand même."""
    fichier = Path(fichier or config.FICHIER_SUIVI)
    try:
        wb = load_workbook(fichier, read_only=True, data_only=True)
    except (OSError, KeyError) as exc:
        L.warning("Suivi illisible : %s", exc)
        return []
    lignes = lire_suivi(wb["Suivi"])
    wb.close()
    with database.ouvrir(base) as c:
        database.remplacer_suivi(c, lignes)
    return lignes


# ---------------------------------------------------------------------------- export brut
def exporter(retenues: list[dict], ecartees: list[dict], journal: list[dict], dossier: Path | None = None) -> Path:
    import pandas as pd
    dossier = Path(dossier or config.DOSSIER_EXPORTS)
    dossier.mkdir(exist_ok=True)
    sortie = dossier / f"offres_{datetime.now():%Y-%m-%d_%H%M}.xlsx"

    def ligne(o: dict) -> dict:
        return {"Note /5": o.get("note"), "Entreprise": o["entreprise"], "Poste": o["titre"], "Lieu": o["lieu"],
                "Sources": ", ".join(o.get("sources", [o.get("source", "")])),
                "Date publication": o.get("date_publication", ""), "Sept. 2027": "Oui" if o.get("sept27") else "Non",
                "24 mois": "Oui" if o.get("duree24") else "Non", "Remarque": o.get("remarque", ""),
                "Détail de la note": " ; ".join(f"{c} {p:+g} ({e})" for c, p, e in o.get("score_detail", [])),
                "Raison": o.get("raison_ecart", ""), "Lien offre": o["url"],
                "Autres liens": " ".join(l["url"] for l in o.get("liens", [])[1:])}

    with pd.ExcelWriter(sortie, engine="openpyxl") as w:
        pd.DataFrame([ligne(o) for o in retenues] or [{"Info": "Aucune offre retenue"}]).to_excel(w, sheet_name="Offres", index=False)
        pd.DataFrame([ligne(o) for o in ecartees] or [{"Info": "Aucune offre écartée"}]).to_excel(w, sheet_name="Écartées", index=False)
        pd.DataFrame(journal or [{"Info": "vide"}]).to_excel(w, sheet_name="Journal", index=False)
    wb = load_workbook(sortie)
    for ws in wb.worksheets:
        for cel in ws[1]:
            cel.font = Font(name="Arial", bold=True, color="FFFFFF")
            cel.fill = PatternFill("solid", fgColor="1F4E78")
            cel.alignment = Alignment(wrap_text=True, vertical="center")
        for rang in ws.iter_rows(min_row=2):
            for cel in rang:
                cel.font = Font(name="Arial", size=10)
                if isinstance(cel.value, str) and cel.value.startswith("http") and " " not in cel.value:
                    cel.hyperlink, cel.font = cel.value, LIEN_FONT
        for col in ws.columns:
            larg = max(len(str(x.value or "")) for x in col[:200])
            ws.column_dimensions[get_column_letter(col[0].column)].width = max(10, min(larg + 2, 60))
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    wb.save(sortie)
    return sortie
