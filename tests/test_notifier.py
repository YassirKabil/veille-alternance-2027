# -*- coding: utf-8 -*-
"""Cartes Discord : format par salon, digest anti-spam, limites et quotas de l'API, routage, aperçu réel."""

import json
import re
from datetime import date

import pytest
import requests
from conftest import brute

from alternance import database
from alternance import notifier as n
from alternance.veille import preparer

URL = "https://discord.com/api/webhooks/1234567890/abc"


def salons():
    al, rappels = n.donnees_fictives()
    return n.cartes_salons(al, rappels)


def textes(e):
    return [e["title"], e.get("description", ""), e.get("footer", {}).get("text", "")] + [
        t for f in e.get("fields", []) for t in (f["name"], f["value"])]


# ------------------------------------------------------------------ format
def test_barre_de_score():
    assert n.barre(4) == "████░ 4/5"
    assert n.barre(0) == "░░░░░ 0/5" and n.barre(9) == "█████ 5/5"


@pytest.mark.parametrize("lieu, attendu", [
    ("92400 Courbevoie, France", "Courbevoie (92)"),
    ("Courbevoie - 92, France", "Courbevoie (92)"),
    ("La Défense, A8, France", "La Défense"),
    ("75015 Paris 15e Arrondissement, France", "Paris 15e"),
    ("PARIS 15e arrondissement Paris Ile-de-France FRANCE, France", "Paris 15e"),
    ("12 rue de l'Exemple 78280 Guyancourt, France", "Guyancourt (78)"),
    ("", "Île-de-France"),
])
def test_lieu_court(lieu, attendu):
    assert n.lieu_court(lieu) == attendu


def test_lien_markdown_sur():
    assert n.lien("Offre [H/F]", "https://a.invalid/x_(1)") == "[Offre (H/F)](https://a.invalid/x_%281%29)"
    assert n.lien("Offre", "javascript:alert(1)") == "Offre"


def test_aucune_url_brute_dans_les_cartes():
    for cartes in salons().values():
        for e in cartes:
            for t in textes(e):
                assert not re.search(r"https?://", re.sub(r"\]\(https?://[^)\s]+\)", "](lien)", t)), t


def test_couleurs_par_salon():
    s = salons()
    assert all(s.values()) and set(s) == set(n.SALONS)
    assert [e["color"] for e in s["offres_prioritaires"]] == [n.COULEURS["emeraude"], n.COULEURS["or"], n.COULEURS["or"]]
    assert {e["color"] for e in s["toutes_les_offres"]} == {n.COULEURS["bleu"]}
    assert {e["color"] for e in s["entreprises_cibles"]} == {n.COULEURS["violet"]}
    assert [e["color"] for e in s["relances"]] == [n.COULEURS["rouge"], n.COULEURS["orange"]]
    assert [e["color"] for e in s["logs_veille"]] == [n.COULEURS["ardoise"]]


def test_carte_prioritaire():
    e = salons()["offres_prioritaires"][0]
    assert e["url"].startswith("https://") and e["timestamp"]
    assert "█████ 5/5" in e["description"]
    assert "📅 Sept. 2027 · ⏱️ 24 mois · 📍 Guyancourt (78) · 📄 CV prêt" in e["description"]
    assert [f["name"] for f in e["fields"] if f["inline"]] == ["Entreprise", "Lieu", "Publiée"]
    champs = {f["name"]: f["value"] for f in e["fields"]}
    assert "septembre 2027 cité" in champs["Pourquoi ça matche"]
    assert champs["CV à joindre"] == "`CV_Exemple_ESSAI_Data_Corp.pdf`"
    assert "[Voir l'offre](" in champs["Liens"] and "[HelloWork](" in champs["Liens"]
    assert "Rentrée +1,5" in e["footer"]["text"] and e["footer"]["text"].endswith("5/5")


def test_points_d_attention_seulement_s_il_y_en_a():
    ideale, sans_date, _ = salons()["offres_prioritaires"]
    assert "Points d'attention" not in [f["name"] for f in ideale["fields"]]
    attention = {f["name"]: f["value"] for f in sans_date["fields"]}["Points d'attention"]
    assert "Date de rentrée non précisée" in attention


def test_prioritaires_note_4_ou_cible_3():
    o = lambda note, cible: {"entreprise": "X", "poste": "P", "lien": "https://a.invalid", "note": note, "cible": cible}
    al = {"offres": [o(4, False), o(3, True), o(3, False), o(2, True)]}
    assert [(e["color"]) for e in n.cartes_prioritaires(al)] == [n.COULEURS["or"]] * 2


# ------------------------------------------------------------------ digest anti-spam
def offres(nb, note=2):
    return [{"entreprise": f"Entreprise {i}", "poste": f"Alternance développeur data numéro {i}", "note": 1 + (i + note) % 5,
             "lien": f"https://exemple.invalid/offre/{i}?" + "x" * 90, "lieu": "Paris", "sources": ["indeed", "hellowork"]}
            for i in range(nb)]


def test_digest_groupe_et_trie():
    cartes = n.cartes_toutes({"toutes_nouvelles": offres(92)})
    assert len(cartes) == 3                                             # 92 offres : 3 cartes, pas 92 messages
    assert all(e["description"].count("](https://") <= 10 for e in cartes)
    notes = [int(x) for e in cartes for x in re.findall(r"(\d)/5", e["description"].split("… et ")[0])]
    assert len(notes) == 30 and notes == sorted(notes, reverse=True)
    assert "62 autres" in cartes[-1]["description"]                     # rien n'est caché en silence
    assert "Indeed + HelloWork" in cartes[0]["description"]
    assert len(n.lots(cartes)) <= n.MAX_ENVOIS["toutes_les_offres"]


def test_rien_de_neuf_rien_d_envoye():
    s = n.cartes_salons({"offres": [], "toutes_nouvelles": [], "cibles": [], "relances": []}, rappels=[])
    assert not any(s.values())


# ------------------------------------------------------------------ cibles, relances, logs
def test_diff_des_cibles():
    e = n.cartes_cibles({"cibles": [{"entreprise": "Exemple", "url": "https://a.invalid", "diffs": [
        {"mot": "alternance", "avant": 2, "apres": 5}, {"mot": "2027", "avant": 1, "apres": 0}], "mentions": ["septembre 2027"]}]})[0]
    champs = {f["name"]: f["value"] for f in e["fields"]}
    assert champs["« alternance »"] == "2 → **5** (+3)" and champs["« 2027 »"] == "1 → **0** (-1)"
    assert "septembre 2027" in champs["Nouvelle mention"]


def test_relances_et_compte_a_rebours(monkeypatch, tmp_path):
    f = tmp_path / "rappels.json"
    f.write_text(json.dumps({"rappels": [
        {"date": "2027-01-05", "jours_avant": 3, "jours_apres": 3, "titre": "Réouverture", "detail": "Regarder.", "lien": "https://a.invalid/r"},
        {"date": "2027-03-01", "titre": "Campagne"}, {"date": "2027-02-01", "titre": "Coupé", "actif": False},
        {"date": "2026-01-01", "titre": "Passé"}]}), encoding="utf-8")
    monkeypatch.setattr(n, "RAPPELS", f)
    assert n.rappels_du_jour(date(2026, 12, 30)) == [] and n.cartes_relances({}, []) == []
    assert [(r["titre"], r["ecart"]) for r in n.echeances(date(2026, 12, 30))] == [("Réouverture", 6), ("Campagne", 61)]
    (c,) = n.cartes_relances({}, n.rappels_du_jour(date(2027, 1, 3)), n.echeances(date(2027, 1, 3)))
    assert "**J-2**" in c["description"] and "**J-57**" in c["description"] and "Regarder." in c["description"]


def test_un_rappel_repete_n_apparait_qu_une_fois_dans_les_echeances(monkeypatch, tmp_path):
    f = tmp_path / "rappels.json"
    f.write_text(json.dumps({"rappels": [{"date": "2027-02-01", "titre": "École ouverte ?"}, {"date": "2027-01-11", "titre": "École ouverte ?"},
                                         {"date": "2027-03-01", "titre": "Campagne"}]}), encoding="utf-8")
    monkeypatch.setattr(n, "RAPPELS", f)
    assert [(r["titre"], r["ecart"]) for r in n.echeances(date(2026, 12, 30))] == [("École ouverte ?", 12), ("Campagne", 61)]


def test_l_apercu_ne_presente_pas_ses_offres_comme_nouvelles():
    o = {"poste": "Data", "entreprise": "A", "lieu": "Paris", "note": 4, "lien": "https://a.invalid"}
    assert "nouvelle" in n.cartes_toutes({"toutes_nouvelles": [o]})[0]["title"]
    assert "nouvelle" not in n.cartes_toutes({"toutes_nouvelles": [o], "apercu": True})[0]["title"]


def test_logs_une_seule_carte_avec_etat_des_sources():
    st = {"analysees": 10, "retenues": 5, "nouvelles": 1, "doublons": 2, "duree_s": 30, "excel_etat": "ok", "excel_ajoutees": 1,
          "sources": {"indeed": {"brut": 10, "retenues": 5}, "linkedin": {"brut": 0, "bloque": True, "remarque": "429"},
                      "labonnealternance": {"brut": 60, "retenues": 9, "remarque": "46 offre(s) gérée(s) par un CFA écartée(s)"},
                      "hellowork": {"brut": 0, "remarque": "ConnectTimeout: délai dépassé"}}}
    (e,) = n.carte_logs({"stats": st, "duree_totale_s": 66})
    d = e["description"]
    assert "🟢 **Indeed**" in d and "🟡 **LinkedIn**" in d and "🟢 **La Bonne Alternance**" in d and "🔴 **HelloWork**" in d
    assert "⚪ **PASS" in d                                            # pas interrogée cette fois
    champs = {f["name"]: f["value"] for f in e["fields"]}
    assert champs["Temps total"] == "1,1 min" and champs["Doublons fusionnés"] == "2" and "🟢" in champs["Excel"]


# ------------------------------------------------------------------ limites et quotas de l'API
def test_lots_respectent_les_limites():
    paquets = n.lots([n.carte(f"Offre {i}", 1, "🟢" * 700) for i in range(25)])     # un émoji compte double chez Discord
    assert all(len(p) <= 10 and sum(n.taille(e) for e in p) < 6000 for p in paquets)
    assert n.taille(n.carte("ab", 1, "🟢")) == 4
    assert [len(p) for p in n.lots([n.carte(f"o{i}", 1, "y") for i in range(23)])] == [10, 10, 3]


def test_carte_tronque_aux_limites_discord():
    e = n.carte("T" * 400, 1, "D" * 5000, "javascript:alert(1)", [("N" * 300, "V" * 2000, True)] * 30)
    assert len(e["title"]) <= 256 and len(e["description"]) <= 4096
    assert len(e["fields"]) == 25 and all(len(f["value"]) <= 1024 and len(f["name"]) <= 256 for f in e["fields"])
    assert "url" not in e


class Reponse:
    def __init__(self, code, entetes=None, corps=None):
        self.status_code, self.headers, self._corps, self.text = code, entetes or {}, corps, ""

    def json(self):
        if self._corps is None:
            raise ValueError("pas de JSON")
        return self._corps


def faux_discord(monkeypatch, reponses):
    recus, file = [], list(reponses)

    def post(url, json=None, **kw):
        recus.append(json)
        return file.pop(0) if len(file) > 1 else file[0]

    monkeypatch.setattr(requests, "post", post)
    return recus


def test_429_attend_le_delai_demande_puis_reessaie(monkeypatch):
    recus = faux_discord(monkeypatch, [Reponse(429, {"Retry-After": "12"}, {"retry_after": 12.5}), Reponse(204)])
    pauses = []
    assert n.poster(URL, {"content": "x"}, dormir=pauses.append) == (True, "")
    assert len(recus) == 2 and pauses[0] >= 12.5                        # jamais moins que Retry-After


def test_429_trop_long_abandonne_sans_insister(monkeypatch):
    recus = faux_discord(monkeypatch, [Reponse(429, {"Retry-After": "3600"})])
    pauses = []
    ok, err = n.poster(URL, {}, dormir=pauses.append)
    assert not ok and "3600" in err and len(recus) == 1 and pauses == []


def test_quota_epuise_pause_avant_l_envoi_suivant(monkeypatch):
    faux_discord(monkeypatch, [Reponse(204, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-After": "3.2"})])
    pauses = []
    assert n.poster(URL, {}, dormir=pauses.append)[0] and pauses and pauses[0] >= 3.2


def test_envois_multiples_espaces_et_sans_mention(monkeypatch):
    recus = faux_discord(monkeypatch, [Reponse(204)])
    pauses = []
    r = n.envoyer_cartes([n.carte(f"o{i}", 1, "z") for i in range(12)], URL, "Veille", 3, dormir=pauses.append)
    assert "12 carte(s) en 2 envoi(s)" in r and [len(c["embeds"]) for c in recus] == [10, 2]
    assert pauses == [n.PAUSE_ENVOIS_S]                                 # une pause entre deux envois, pas après le dernier
    assert all(c["allowed_mentions"] == {"parse": []} for c in recus)


# ------------------------------------------------------------------ aperçu réel
def test_apercu_utilise_la_base_sans_la_modifier(base, monkeypatch):
    fiches, _ = preparer([brute(), brute(entreprise="Refusée SA", titre="Alternance data analyst", url="https://exemple.invalid/2")])
    with database.ouvrir(base) as c:
        ids = [database.enregistrer_offre(c, f, "2026-12-30")[0] for f in fiches]
        database.decider(c, ids[1], "Écartée", "test")
    database.poser_alerte("stats", {"analysees": 2, "sources": {}}, base)
    avant = database.lire_alertes(base)
    al = n.alertes_reelles(base)
    with database.ouvrir(base) as c:
        restante = database.offres(c)[0]["entreprise"]
    assert [o["entreprise"] for o in al["offres"]] == [restante] == [o["entreprise"] for o in al["toutes_nouvelles"]]
    assert database.lire_alertes(base) == avant
    assert not any("ESSAI" in str(o) for o in al["offres"])


# ------------------------------------------------------------------ routage
def test_routage_sans_webhook(monkeypatch, tmp_path):
    monkeypatch.setattr(n, "FICHIER_WEBHOOKS", tmp_path / "absent.json")
    monkeypatch.setattr(n, "FICHIER_WEBHOOK", tmp_path / "absent.txt")
    urls, origines, _ = n.lire_webhooks()
    assert not any(urls.values()) and all("ignoré" in o for o in origines.values())


def test_routage_repli_sur_principal(monkeypatch, tmp_path):
    f = tmp_path / "w.json"
    f.write_text(json.dumps({"principal": URL, "relances": "pas-une-url"}), encoding="utf-8")
    monkeypatch.setattr(n, "FICHIER_WEBHOOKS", f)
    monkeypatch.setattr(n, "FICHIER_WEBHOOK", tmp_path / "absent.txt")
    urls, origines, remarques = n.lire_webhooks()
    assert set(urls.values()) == {URL} and origines["relances"].startswith("repli")
    assert any("invalide" in r for r in remarques)
    assert n.masquer(urls["relances"]) == "https://discord.com/api/webhooks/1234…/••••"
