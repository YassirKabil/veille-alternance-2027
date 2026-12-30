# -*- coding: utf-8 -*-
"""
actions_prioritaires.py : prépare les actions prioritaires en un double-clic (actions_prioritaires.bat).

  1. génère dans mails_prets\\ des e-mails .eml pré-remplis (destinataire, objet, texte, CV PDF joint)
     à partir de messages_a_envoyer.md. Sans adresse publiée, un .txt à coller dans le formulaire officiel est
     créé à la place. Les anciennes versions de chaque fichier sont remplacées (mails_prets\\ est régénéré) ;
  2. ouvre dans le navigateur les pages officielles utiles ;
  3. ouvre le dossier candidatures\\, le dossier mails_prets\\ et messages_a_envoyer.md.

RIEN N'EST ENVOYÉ. Un .eml s'ouvre dans ton logiciel de messagerie comme un brouillon (en-tête
X-Unsent) : c'est toi qui relis et cliques sur « Envoyer ». Avec Gmail web, copie le texte du .txt jumeau.

Les adresses, les messages à préparer, les pages et les conseils sont lus dans actions_prioritaires.json (fichier
privé, jamais publié ; modèle : actions_prioritaires.exemple.json).

Sécurité : seules les adresses de « adresses_verifiees » (publiées sur une page officielle et vérifiées) produisent
un .eml. Toute autre adresse trouvée dans messages_a_envoyer.md est refusée.

Options : --sans-ouvrir (génère les fichiers sans rien ouvrir : pour tester).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import webbrowser
from email import policy
from email.message import EmailMessage
from pathlib import Path

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DOSSIER = Path(__file__).resolve().parent
MESSAGES = DOSSIER / "messages_a_envoyer.md"
SORTIE = DOSSIER / "mails_prets"
CANDIDATURES = DOSSIER / "candidatures"

PAGE_LBA = ("La Bonne Alternance : créer ta clé API gratuite", "https://api.apprentissage.beta.gouv.fr")

RE_MAIL = re.compile(r"`([\w.+-]+@[\w-]+(?:\.[\w-]+)+)`")
RE_PDF = re.compile(r"`(candidatures/[^`]+\.pdf)`")
RE_PLACEHOLDER = re.compile(r"\[[^\]]*À AJOUTER[^\]]*\]", re.I)


def charger_config() -> dict | None:
    """actions_prioritaires.json, ou None s'il n'existe pas encore."""
    try:
        return json.loads((DOSSIER / "actions_prioritaires.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def sections_markdown(texte: str) -> dict[str, str]:
    """Découpe messages_a_envoyer.md en sections « ## … »."""
    blocs, titre, courant = {}, None, []
    for ligne in texte.splitlines():
        if ligne.startswith("## "):
            if titre:
                blocs[titre] = "\n".join(courant)
            titre, courant = ligne[3:].strip(), []
        elif titre:
            courant.append(ligne)
    if titre:
        blocs[titre] = "\n".join(courant)
    return blocs


def extraire(bloc: str) -> dict:
    """Objet, corps (citation qui suit l'objet), adresse et CV d'une section."""
    lignes = bloc.splitlines()
    i_objet = next((i for i, l in enumerate(lignes) if l.startswith("**Objet :**")), None)
    if i_objet is None:
        raise ValueError("ligne « **Objet :** » introuvable")
    objet = lignes[i_objet].replace("**Objet :**", "").strip()
    corps, debut = [], False
    for l in lignes[i_objet + 1:]:
        if l.startswith(">"):
            debut = True
            corps.append(re.sub(r"^> ?", "", l))
        elif debut:
            break
    avant = "\n".join(lignes[:i_objet])
    mail = RE_MAIL.search(avant)
    pdf = RE_PDF.search(avant)
    return {"objet": objet, "corps": "\n".join(corps).strip() + "\n",
            "adresse": mail.group(1) if mail else "", "cv": (DOSSIER / pdf.group(1)) if pdf else None}


def ecrire_eml(chemin: Path, a: str, objet: str, corps: str, piece: Path | None) -> None:
    m = EmailMessage(policy=policy.SMTP)
    m["To"] = a
    m["Subject"] = objet
    m["X-Unsent"] = "1"  # Outlook / Mail l'ouvrent comme un brouillon à envoyer soi-même
    m.set_content(corps, charset="utf-8")
    if piece:
        m.add_attachment(piece.read_bytes(), maintype="application", subtype="pdf", filename=piece.name)
    chemin.write_bytes(m.as_bytes())


def generer(conf: dict) -> list[str]:
    verifiees = {x.lower() for x in conf.get("adresses_verifiees", {})}
    SORTIE.mkdir(exist_ok=True)
    blocs = sections_markdown(MESSAGES.read_text(encoding="utf-8"))
    compte = []
    for cle, nom in conf.get("sections", []):
        titre = next((t for t in blocs if cle.lower() in t.lower()), None)
        if not titre:
            compte.append(f"⚠️ {cle} : section introuvable dans messages_a_envoyer.md")
            continue
        try:
            d = extraire(blocs[titre])
        except ValueError as exc:
            compte.append(f"⚠️ {cle} : {exc}")
            continue
        for ancien in SORTIE.glob(nom.split("_", 1)[0] + "_*"):  # versions précédentes de ce message
            if ancien.suffix.lower() in (".eml", ".txt"):
                ancien.unlink()
        a_completer = RE_PLACEHOLDER.search(d["corps"])
        if a_completer:
            nom += "_A_COMPLETER"
        txt = SORTIE / f"{nom}.txt"
        entete = f"À : {d['adresse']}\n" if d["adresse"] else ""
        txt.write_text(f"{entete}Objet : {d['objet']}\n\n{d['corps']}", encoding="utf-8")
        ligne = f"{cle} : {txt.name}"
        if d["adresse"]:
            if d["adresse"].lower() not in verifiees:
                compte.append(f"⚠️ {cle} : adresse {d['adresse']} non vérifiée, aucun .eml créé (texte seul : {txt.name})")
                continue
            if d["cv"] and not d["cv"].exists():
                compte.append(f"⚠️ {cle} : CV introuvable ({d['cv']}), aucun .eml créé")
                continue
            eml = SORTIE / f"{nom}.eml"
            ecrire_eml(eml, d["adresse"], d["objet"], d["corps"], d["cv"])
            ligne = (f"{cle} : {eml.name} -> {d['adresse']}"
                     + (f", CV joint : {d['cv'].name}" if d["cv"] else ", sans pièce jointe"))
        else:
            ligne += " (pas d'adresse publiée : à coller dans le formulaire officiel)"
        if a_completer:
            ligne += f"\n     ⚠️ à compléter avant envoi : {a_completer.group(0)}"
        compte.append(ligne)
    return compte


def cle_lba_presente() -> bool:
    f = DOSSIER / "cle_lba.txt"
    return f.exists() and any(l.strip() and not l.strip().startswith("#")
                              for l in f.read_text(encoding="utf-8-sig").splitlines())


def main() -> None:
    p = argparse.ArgumentParser(description="Actions prioritaires : e-mails prêts + pages utiles (rien n'est envoyé)")
    p.add_argument("--sans-ouvrir", action="store_true", help="générer les fichiers sans rien ouvrir")
    a = p.parse_args()

    conf = charger_config()
    if conf is None:
        print("actions_prioritaires.json introuvable : copie actions_prioritaires.exemple.json sous ce nom et complète-le.")
        return

    print("1) E-mails prêts dans mails_prets\\ (RIEN n'est envoyé) :")
    for l in generer(conf):
        print("   - " + l)

    pages = conf.get("pages", []) + ([] if cle_lba_presente() else [PAGE_LBA])
    print("\n2) Pages officielles" + (" (non ouvertes : --sans-ouvrir)" if a.sans_ouvrir else " ouvertes dans le navigateur") + " :")
    for titre, url in pages:
        print(f"   - {titre} : {url}")
        if not a.sans_ouvrir:
            webbrowser.open_new_tab(url)

    print("\n3) Dossiers et fichiers" + (" (non ouverts)" if a.sans_ouvrir else " ouverts") + " :")
    for chemin in (CANDIDATURES, SORTIE, MESSAGES):
        print(f"   - {chemin}")
        if not a.sans_ouvrir and os.name == "nt":
            os.startfile(chemin)  # noqa: S606 (ouverture locale voulue)

    if conf.get("conseils"):
        print("\nOrdre conseillé :")
        for i, c in enumerate(conf["conseils"], 1):
            print(f"   {i}. {c}")
    print("\nRappel : relis chaque message, vérifie l'adresse sur la page source, puis envoie-le toi-même.")
    print("Après l'envoi, note la date dans la colonne « Date candidature » du suivi (relance J+7 automatique).")


if __name__ == "__main__":
    main()
