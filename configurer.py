# -*- coding: utf-8 -*-
"""
configurer.py : configuration finale (lancé par configurer.bat).

  1. Webhooks Discord des 5 salons (offres_prioritaires, toutes_les_offres, entreprises_cibles, relances,
     logs_veille) + un webhook principal de repli facultatif -> webhooks_discord.json.
     Entrée = garder la valeur actuelle (ou laisser le salon vide). Un salon vide utilise le webhook
     principal (ou l'ancien webhook_discord.txt). Chaque webhook renseigné reçoit un message de test.
  2. Clé API La Bonne Alternance -> cle_lba.txt, puis vraie requête de test.

Rien n'est envoyé à un recruteur : les seuls messages envoyés sont les tests, sur tes propres salons.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stdin is not None and hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")

DOSSIER = Path(__file__).resolve().parent
sys.path.insert(0, str(DOSSIER))

import notifier  # noqa: E402

FICHIER_LBA = DOSSIER / "cle_lba.txt"
RE_CLE_LBA = re.compile(r"^[A-Za-z0-9._\-~+/=]{20,}$")
AIDE_WEBHOOKS = ("Un webhook Discord par salon (https://discord.com/api/webhooks/...). Vide = le salon utilise "
                 "'principal', sinon webhook_discord.txt. Rempli via configurer.bat. Ne jamais partager ce fichier.")


def valeur_actuelle(fichier: Path) -> str:
    if not fichier.exists():
        return ""
    for l in fichier.read_text(encoding="utf-8-sig").splitlines():
        if l.strip() and not l.strip().startswith("#"):
            return l.strip()
    return ""


def ecrire_valeur(fichier: Path, valeur: str) -> None:
    """Garde les commentaires (#) du fichier et remplace la valeur par la nouvelle."""
    commentaires = []
    if fichier.exists():
        commentaires = [l.rstrip() for l in fichier.read_text(encoding="utf-8-sig").splitlines()
                        if l.strip().startswith("#")]
    fichier.write_text("\n".join(commentaires + [valeur]) + "\n", encoding="utf-8")


def ecrire_webhooks(conf: dict) -> None:
    propre = {"_aide": AIDE_WEBHOOKS, "principal": conf.get("principal", "")}
    propre.update({s: conf.get(s, "") for s in notifier.SALONS})
    notifier.FICHIER_WEBHOOKS.write_text(json.dumps(propre, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def masquer(v: str) -> str:
    return v[:12] + "…" + v[-4:] if len(v) > 20 else "(définie)"


def demander(question: str) -> str:
    try:
        return input(question).strip().strip('"').strip("'").strip()
    except EOFError:
        return ""


def demander_webhook(nom: str, description: str, actuel: str) -> str:
    """Retourne l'URL à garder pour ce salon ("" = vide)."""
    print(f"\n#{nom} : {description}")
    if actuel:
        print(f"   valeur actuelle : {notifier.masquer(actuel)}  (Entrée = garder, « - » = vider)")
    for _ in range(3):
        url = demander("   URL du webhook (Entrée = garder / passer) : ")
        if not url:
            return actuel
        if url == "-":
            return ""
        if notifier.RE_WEBHOOK.match(url):
            return url
        print("   Ce n'est pas une URL de webhook Discord (https://discord.com/api/webhooks/...). Réessaie.")
    print("   Aucune URL valide : valeur inchangée.")
    return actuel


def etape_discord() -> list[str]:
    print("\n=== 1/2  Webhooks Discord (5 salons) ===")
    print("Dans Discord, pour chaque salon : clic droit > Modifier le salon > Intégrations > Webhooks >")
    print("Nouveau webhook > Copier l'URL du webhook. Appuie sur Entrée pour passer un salon.")
    conf = notifier.charger_config_webhooks()
    ancien = valeur_actuelle(notifier.FICHIER_WEBHOOK)
    nouveau = {s: demander_webhook(s, d, str(conf.get(s) or "")) for s, d in notifier.SALONS.items()}
    principal_actuel = str(conf.get("principal") or "")
    print("\nWebhook principal (repli) : reçoit les salons laissés vides."
          + (" L'ancien webhook_discord.txt sert déjà de repli tant que celui-ci est vide." if ancien else ""))
    nouveau["principal"] = demander_webhook("principal", "salon de repli (facultatif)", principal_actuel)
    ecrire_webhooks(nouveau)
    print(f"\nEnregistré dans {notifier.FICHIER_WEBHOOKS.name}. Routage :")
    print(notifier.table_routage())
    urls, origines, _ = notifier.lire_webhooks()
    if not any(urls.values()):
        return ["Discord : aucun webhook renseigné (les notifications Windows restent actives)."]
    bilan, testes = [], set()
    print("\nMessage de test sur chaque webhook renseigné...")
    for s in notifier.SALONS:
        url = urls[s]
        if not url:
            bilan.append(f"Discord #{s} : vide et sans repli (ignoré).")
            continue
        if url in testes and origines[s].startswith("repli"):
            bilan.append(f"Discord #{s} : {origines[s]} (déjà testé).")
            continue
        testes.add(url)
        r = notifier.envoyer(f"✅ Test : salon #{s} de la veille alternance ({notifier.SALONS[s]}).", url,
                             nom=f"Veille alternance · {s}")
        bilan.append(f"Discord #{s} ({origines[s]}) : {r}")
    return bilan


def etape_lba() -> str:
    print("\n=== 2/2  Clé API La Bonne Alternance (gratuite) ===")
    print("Crée-la sur https://api.apprentissage.beta.gouv.fr (Se connecter / S'inscrire >")
    print("ton compte > créer une clé de type « production »), puis copie-la.")
    actuel = valeur_actuelle(FICHIER_LBA)
    if actuel:
        print(f"Clé actuelle : {masquer(actuel)}")
    for _ in range(3):
        cle = demander("Colle la clé (Entrée = garder / passer) : ")
        cle = re.sub(r"^bearer\s+", "", cle, flags=re.I)
        if not cle:
            if not actuel:
                return "La Bonne Alternance : étape passée (source toujours sautée)."
            break
        if RE_CLE_LBA.match(cle):
            ecrire_valeur(FICHIER_LBA, cle)
            print("Clé enregistrée dans cle_lba.txt.")
            break
        print("Cette clé contient des espaces ou est trop courte. Réessaie (copie la clé seule).")
    else:
        return "La Bonne Alternance : aucune clé valide saisie, rien n'a été modifié."
    print("Requête de test vers La Bonne Alternance (offres informatique, Île-de-France)...")
    try:
        sys.path.insert(0, str(DOSSIER / "src"))
        from alternance.sources.lba import collecter_lba
        c = collecter_lba(test=True)
        n = len(c.offres)
        errs = " ; ".join(l.get("Erreur", "") for l in c.journal if l.get("Erreur"))
        if "401" in errs or "403" in errs:
            return f"La Bonne Alternance : clé refusée ({errs[:120]}). Vérifie la clé et relance configurer.bat."
        if n or "CFA" in errs:
            return f"La Bonne Alternance : OK, {n} offre(s) reçue(s). La veille l'utilisera automatiquement."
        return f"La Bonne Alternance : réponse sans offre ({errs[:150] or 'aucune offre pour le moment'})."
    except Exception as exc:
        return f"La Bonne Alternance : test impossible ({type(exc).__name__}: {exc})."


def main() -> None:
    print("Configuration de la veille alternance (0 €, rien n'est envoyé aux recruteurs).")
    bilan = etape_discord() + [etape_lba()]
    print("\n=== Bilan ===")
    for b in bilan:
        print("- " + b)


if __name__ == "__main__":
    main()
