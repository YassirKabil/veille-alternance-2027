# -*- coding: utf-8 -*-
"""CV PDF d'UNE page adapté à une offre, à partir du CV Master factuel (cv/cv_master.json).

Garde-fous (règles 4 et 5) :
  - titre = « [Intitulé exact de l'offre] — Alternance 24 mois (septembre 2027) » ;
  - compétences réordonnées UNIQUEMENT parmi le socle validé ; rien n'est inventé ;
  - Java, React et « Diplôme d'Ingénieur » refusés (génération annulée) ;
  - 1 page A4 garantie (échelle réduite pas à pas, puis 2 puces max par expérience) ;
  - un CV existant n'est jamais écrasé par la pré-génération automatique.
Le PDF est imprimé par Edge ou Chrome en mode sans fenêtre (Chrome si Edge ne produit rien).
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

from . import config
from .journal import log

L = log("cv")
DONNEES = config.fichier_ou_exemple(config.CV_DIR / "cv_master.json")
MODELE = config.CV_DIR / "modele_cv.html"
PROFILS = ("data_ia", "dev_python", "cloud_devops", "cyber_it")
INTERDITS = re.compile(r"\bjava\b|\breact\b|dipl[ôo]me d.ing[ée]nieur", re.I)
NAVIGATEURS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
ECHELLES = (1.0, 0.96, 0.92, 0.88, 0.85)

# Choix du profil d'après l'intitulé (poids 3) et la description (poids 1). Égalité ou rien : data_ia.
PROFILS_INDICES = {
    "data_ia": re.compile(r"\bdata\b|donn[ée]es|\bIA\b|\bAI\b|intelligence artificielle|machine learning|"
                          r"big data|\bBI\b|business intelligence|power bi|analyste|analyst|scien(ce|tist)|statisti", re.I),
    "dev_python": re.compile(r"python|d[ée]velopp|developer|software|logiciel|django|full[- ]?stack|back[- ]?end|"
                             r"front[- ]?end|\bweb\b|automatisation|\bAPI\b", re.I),
    "cloud_devops": re.compile(r"cloud|devops|dev ops|\bSRE\b|kubernetes|docker|\baws\b|azure|\bgcp\b|"
                               r"infrastructure|\bCI ?/ ?CD\b", re.I),
    "cyber_it": re.compile(r"cyber|s[ée]curit[ée]|\bSOC\b|\bSSI\b|audit|r[ée]seau|syst[èe]mes?\b|support|"
                           r"technicien|administrat|microsoft 365|\bM365\b|helpdesk", re.I),
}


class ErreurCV(Exception):
    """Génération impossible (donnée hors socle, contenu interdit, navigateur absent…)."""


def e(t) -> str:
    return html.escape(str(t), quote=False)


def nom_dossier(entreprise: str) -> str:
    t = unicodedata.normalize("NFKD", entreprise).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:60] or "Entreprise"


def slug(t: str, n: int = 40) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:n] or "offre"


def choisir_profil(poste: str, description: str = "") -> str:
    scores = {p: 3 * len(m.findall(poste or "")) + len(m.findall(description or "")) for p, m in PROFILS_INDICES.items()}
    meilleur = max(scores.values())
    return next(p for p, v in scores.items() if v == meilleur) if meilleur else "data_ia"


def charger(fichier: Path | None = None) -> dict:
    d = json.loads(Path(fichier or DONNEES).read_text(encoding="utf-8"))
    socle = set(d["competences"]["socle_valide"])
    for p, ordre in d["competences"]["ordre"].items():
        inconnues = set(ordre) - socle
        if inconnues:
            raise ErreurCV(f"cv_master.json : compétence(s) hors socle validé dans le profil {p} : {inconnues}")
    return d


def lien_github(url: str) -> str:
    """Lien du profil GitHub pour l'en-tête du CV ("" si le champ github_url est vide)."""
    url = (url or "").strip().rstrip("/")
    if not url:
        return ""
    if not re.fullmatch(r"https://github\.com/[A-Za-z0-9-]+(/[\w.-]+)?", url):
        raise ErreurCV("cv_master.json : github_url doit ressembler à https://github.com/ton-compte (ou rester vide).")
    return f'<span><a href="{url}">{url.removeprefix("https://")}</a></span>'


def prefixe_cv() -> str:
    """« CV_Prenom_Nom », d'après l'identité du CV Master."""
    return "CV_" + nom_dossier(charger()["identite"]["nom"])


def construire_html(d: dict, intitule: str, profil: str, echelle: float = 1.0, puces_max: int | None = None,
                    modele: Path | None = None) -> str:
    titre = intitule.strip() + config.SUFFIXE_TITRE
    idt = d["identite"]
    contact = "".join(f"<span>{e(x)}</span>" for x in (idt["email"], idt["telephone"], idt["lieu"]))
    accroche = d["accroches"][profil] + " " + d.get("accroche_suffixe", "")
    exps = []
    for x in d["experiences"]:
        n = min(x.get("max_puces", 3), puces_max or 99)
        puces = sorted(x["puces"], key=lambda p: -p["score"].get(profil, 0))[:n]
        lis = "".join(f"<li><b>{e(p['titre'])} :</b> {e(p['texte'])}</li>" for p in puces)
        exps.append(f'<div class="bloc"><div class="ligne"><span class="gauche">{e(x["poste"])} — {e(x["structure"])}</span>'
                    f'<span class="droite">{e(x["dates"])}</span></div><div class="sous">{e(x["lieu"])}</div><ul>{lis}</ul></div>')
    forms = "".join(f'<div class="bloc"><div class="ligne"><span class="gauche">{e(f["diplome"])}</span>'
                    f'<span class="droite">{e(f["dates"])}</span></div><div class="sous">{e(f["ecole"])}</div></div>'
                    for f in d["formations"])
    c = d["competences"]
    ordre = c["ordre"][profil]
    k = c.get("nb_principales", 8)
    comp = (f'<p class="badges">{"".join(f"<span class=badge>{e(x)}</span>" for x in ordre[:k])}</p>'
            f'<p class="comp-autres"><span class="etiquette">Aussi :</span> {", ".join(e(x) for x in ordre[k:])}</p>'
            f'<p class="comp-autres"><span class="etiquette">Qualités :</span> {", ".join(e(x) for x in c["qualites"])}</p>')
    projets = "".join(f'<div class="bloc"><div class="gauche"><b>{e(p["titre"])}</b></div><div>{e(p["texte"])}</div></div>'
                      for p in d["projets"])
    gabarit = Path(modele or MODELE).read_text(encoding="utf-8")
    valeurs = {"titre_document": e(f"CV {idt['nom']} — {intitule}"), "echelle": f"{echelle:.2f}", "titre": e(titre),
               "nom": e(idt["nom"]), "contact": contact, "github": lien_github(idt.get("github_url", "")), "recherche": e(idt["recherche"]), "accroche": e(accroche),
               "experiences": "".join(exps), "formations": forms, "competences": comp, "projets": projets,
               "langues": e(d["langues"]), "interets": e(d["interets"])}
    for cle, val in valeurs.items():
        gabarit = gabarit.replace("{{" + cle + "}}", val)
    return gabarit


def verifier_contenu(contenu: str) -> None:
    """Refuse tout CV qui contiendrait Java, React ou « Diplôme d'Ingénieur »."""
    texte = re.sub(r"<style.*?</style>|<[^>]+>", " ", contenu, flags=re.S)
    m = INTERDITS.search(texte)
    if m:
        raise ErreurCV(f"Contenu interdit détecté (« {m.group(0)} ») : génération annulée.")


def navigateurs() -> list[str]:
    trouves = [c for c in NAVIGATEURS if Path(c).exists()]
    for nom in ("msedge", "chrome", "chromium"):
        w = shutil.which(nom)
        if w and w not in trouves:
            trouves.append(w)
    return trouves


_NAVIGATEUR_OK: str | None = None
ATTENTE_PDF_S = 25   # après une mise à jour, Edge rend la main avant d'avoir écrit le PDF


def _pdf_complet(pdf: Path) -> bool:
    try:
        contenu = pdf.read_bytes()
    except OSError:
        return False
    return len(contenu) >= 1000 and b"%%EOF" in contenu[-1024:]


def _attendre_pdf(pdf: Path) -> bool:
    fin = time.monotonic() + ATTENTE_PDF_S
    while not _pdf_complet(pdf):
        if time.monotonic() >= fin:
            return False
        time.sleep(0.1)
    return True


def imprimer_pdf(fichier_html: Path, fichier_pdf: Path) -> None:
    global _NAVIGATEUR_OK
    liste = navigateurs()
    if not liste:
        raise ErreurCV("Ni Microsoft Edge ni Google Chrome trouvé : impossible de produire le PDF.")
    if _NAVIGATEUR_OK in liste:
        liste = [_NAVIGATEUR_OK] + [n for n in liste if n != _NAVIGATEUR_OK]
    for nav in liste:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            provisoire = Path(temp) / "cv.pdf"  # l'ancien CV n'est remplacé que par un PDF complet
            profil_temp = Path(temp) / "profil"
            profil_temp.mkdir()
            cmd = [nav, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
                   f"--user-data-dir={profil_temp}", "--no-pdf-header-footer", "--print-to-pdf-no-header",
                   f"--print-to-pdf={provisoire}", fichier_html.resolve().as_uri()]
            try:
                subprocess.run(cmd, capture_output=True, timeout=120, creationflags=0x08000000)
            except (subprocess.TimeoutExpired, OSError):
                continue
            if _attendre_pdf(provisoire):
                shutil.copyfile(provisoire, fichier_pdf)
                _NAVIGATEUR_OK = nav
                return
    raise ErreurCV(f"Le navigateur n'a pas produit le PDF ({fichier_pdf}).")


def pages_pdf(pdf: Path) -> int:
    from pypdf import PdfReader
    return len(PdfReader(str(pdf)).pages)


def generer(intitule: str, profil: str, sortie_pdf: Path) -> tuple[Path, int, float]:
    if profil not in PROFILS:
        raise ErreurCV(f"Profil inconnu : {profil}")
    d = charger()
    sortie_pdf.parent.mkdir(parents=True, exist_ok=True)
    sortie_html = sortie_pdf.with_suffix(".html")
    pages, echelle = 0, 1.0
    for echelle, puces_max in [(s, None) for s in ECHELLES] + [(ECHELLES[-1], 2)]:
        contenu = construire_html(d, intitule, profil, echelle, puces_max)
        verifier_contenu(contenu)
        sortie_html.write_text(contenu, encoding="utf-8")
        imprimer_pdf(sortie_html, sortie_pdf)
        pages = pages_pdf(sortie_pdf)
        if pages == 1:
            break
    return sortie_pdf, pages, echelle


# ---------------------------------------------------------------------------- pré-génération (veille)
def eligible(o: dict) -> tuple[bool, str]:
    if (o.get("note") or 0) < config.NOTE_CV:
        return False, f"note < {config.NOTE_CV}"
    if o.get("passee"):
        return False, "rentrée 2025/2026 citée (offre sans doute périmée)"
    if o.get("debut_avant"):
        return False, "début probable avant septembre 2027"
    return True, ""


def _cv_pour_offre(pdf: Path, poste: str) -> bool:
    try:
        contenu = pdf.with_suffix(".html").read_text(encoding="utf-8")
    except OSError:
        return False
    return poste in contenu or html.escape(poste, quote=False) in contenu


def pregenerer(fiches: list[dict], racine: Path | None = None) -> list[dict]:
    """Un CV par fiche éligible (note >= 4, ni rentrée passée ni début précoce). Ne touche pas au suivi."""
    racine = Path(racine or config.CANDIDATURES)
    res, nb, prefixe = [], 0, prefixe_cv()
    for o in fiches:
        ok, _ = eligible(o)
        if not ok:
            continue
        profil = choisir_profil(o["titre"], f"{o.get('domaines_txt', '')} {o.get('description', '')[:1500]}")
        r = {"id": o.get("id"), "entreprise": o["entreprise"], "poste": o["titre"], "lien": o["url"],
             "lieu": o["lieu"], "note": o["note"], "profil": profil, "cv": "", "cv_remarque": ""}
        if nb >= config.MAX_CV_PAR_VEILLE:
            r["cv_remarque"] = f"non généré (limite de {config.MAX_CV_PAR_VEILLE} CV par veille atteinte)"
            res.append(r)
            continue
        dossier = nom_dossier(o["entreprise"])
        pdf = deja = None
        for essai in (racine / dossier / f"{prefixe}_{dossier}.pdf",
                      racine / dossier / f"{prefixe}_{dossier}_{slug(o['titre'])}.pdf"):
            if not essai.exists():
                pdf = essai
                break
            if _cv_pour_offre(essai, o["titre"]):
                deja = essai
                break
        rel = (lambda p: str(p.relative_to(config.RACINE)) if p.is_relative_to(config.RACINE) else str(p))
        if pdf is None:
            r.update(cv=rel(deja) if deja else "", cv_remarque="CV déjà présent pour cette offre (non régénéré)" if deja
                     else "CV non généré : fichiers déjà présents dans le dossier de l'entreprise")
        else:
            try:
                _, pages, _ = generer(o["titre"], profil, pdf)
                r["cv"] = rel(pdf)
                nb += 1
                if pages != 1:
                    r["cv_remarque"] = f"ATTENTION : {pages} pages"
            except (ErreurCV, OSError, subprocess.SubprocessError) as exc:
                r["cv_remarque"] = f"échec : {exc}"[:200]
        L.info("   CV %-12s %-35s -> %s", profil, o["entreprise"][:35], r["cv"] or r["cv_remarque"])
        res.append(r)
    return res


# ---------------------------------------------------------------------------- suivi + ligne de commande
def maj_suivi(entreprise: str, intitule: str, lien: str, lieu: str) -> str:
    """Passe la ligne de l'offre en « Brouillon à relire » (ou l'ajoute). Ne supprime rien, ne touche pas H/N existants."""
    from openpyxl import load_workbook
    from openpyxl.styles import Font
    from .analyse import normaliser as norm

    wb = load_workbook(config.FICHIER_SUIVI)
    ws = wb["Suivi"]
    ent1 = (norm(entreprise).split() or [""])[0]
    ligne = None
    for r in range(2, ws.max_row + 1):
        a, b = norm(ws.cell(r, 1).value), norm(ws.cell(r, 2).value)
        if (a.split() or [""])[0] == ent1 and b == norm(intitule):
            ligne = r
            break
    if ligne is None:
        ligne = 2
        while ws.cell(ligne, 1).value or ws.cell(ligne, 2).value:
            ligne += 1
        ws.cell(ligne, 1, entreprise)
        ws.cell(ligne, 2, intitule)
        if lien:
            c = ws.cell(ligne, 3, lien)
            c.hyperlink = lien
            c.font = Font(name="Arial", size=10, color="0563C1", underline="single")
        if lieu:
            ws.cell(ligne, 4, lieu)
        if not ws.cell(ligne, 8).value:
            ws.cell(ligne, 8, f'=IF(B{ligne}="","",B{ligne}&"{config.SUFFIXE_TITRE}")')
        if not ws.cell(ligne, 14).value:
            ws.cell(ligne, 14, f'=IF(M{ligne}="","",M{ligne}+7)').number_format = "DD/MM/YYYY"
        action = f"ligne {ligne} ajoutée"
    else:
        action = f"ligne {ligne} mise à jour"
    statut = str(ws.cell(ligne, 7).value or "")
    if statut in ("", "Repérée", "À vérifier", "Retenue"):
        ws.cell(ligne, 7, "Brouillon à relire")
    else:
        action += f" (statut « {statut} » conservé)"
    wb.calculation.fullCalcOnLoad = True
    try:
        wb.save(config.FICHIER_SUIVI)
    except PermissionError:
        return "Suivi NON mis à jour : fermez suivi_alternance_2027.xlsx dans Excel puis relancez avec --suivi."
    return f"Suivi : {action}."


def main(argv: list[str] | None = None) -> int:
    import argparse
    from .journal import configurer
    p = argparse.ArgumentParser(description="CV PDF une page adapté à une offre (à partir du CV Master factuel)")
    p.add_argument("--entreprise", help="nom de l'entreprise (sert au dossier candidatures/<Entreprise>/)")
    p.add_argument("--intitule", help="intitulé EXACT de l'offre, copié tel quel")
    p.add_argument("--profil", choices=PROFILS, default="data_ia", help="profil cible (défaut data_ia)")
    p.add_argument("--suivi", action="store_true", help="mettre à jour suivi_alternance_2027.xlsx")
    p.add_argument("--lien", default="", help="lien de l'offre (pour --suivi si la ligne n'existe pas)")
    p.add_argument("--lieu", default="", help="localisation (pour --suivi si la ligne n'existe pas)")
    p.add_argument("--sortie", help="chemin du PDF (défaut candidatures/<Entreprise>/CV_<Prénom>_<Nom>_<Entreprise>.pdf)")
    p.add_argument("--master", action="store_true", help="régénérer le CV Master (cv/CV_Master_<Prénom>_<Nom>.pdf)")
    a = p.parse_args(argv)
    configurer("cv.log")
    try:
        if a.master:
            pdf, pages, ech = generer("Data & Intelligence Artificielle", "data_ia", config.CV_DIR / f"{prefixe_cv().replace('CV_', 'CV_Master_', 1)}.pdf")
        else:
            if not a.entreprise or not a.intitule:
                p.error("--entreprise et --intitule sont obligatoires (ou --master)")
            dossier = nom_dossier(a.entreprise)
            sortie = Path(a.sortie) if a.sortie else config.CANDIDATURES / dossier / f"{prefixe_cv()}_{dossier}.pdf"
            pdf, pages, ech = generer(a.intitule, a.profil, sortie)
    except ErreurCV as exc:
        L.error(str(exc))
        return 1
    L.info(f"CV : {pdf}  ({'OK, 1 page' if pages == 1 else f'ATTENTION : {pages} pages'}, échelle {ech:.2f})")
    if a.suivi and not a.master:
        L.info(maj_suivi(a.entreprise, a.intitule, a.lien, a.lieu))
    return 0 if pages == 1 else 1
