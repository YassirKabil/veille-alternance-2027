# Veille alternance 2027

Outil personnel, local et 100 % gratuit, qui cherche les offres d'alternance en Île-de-France pour un Bac+5
« Expert en ingénierie informatique, parcours IA & Big Data » (rentrée de septembre 2027, 24 mois).

Il collecte les offres de cinq sources publiques, écarte celles qui ne correspondent pas, fusionne les doublons
entre sites, note chaque offre sur 5 avec un calcul visible, puis met à jour un fichier de suivi Excel,
un rapport, un tableau de bord HTML et des alertes Discord. Il prépare aussi un CV d'une page pour les
meilleures offres.

Il ne postule nulle part et n'envoie aucun e-mail. Les alertes vont uniquement au propriétaire de l'outil.

## Fonctionnalités

- **Collecte en parallèle de 5 sources gratuites** : Indeed et LinkedIn (via `python-jobspy`), l'API publique
  La Bonne Alternance, PASS (fonction publique) et les pages de résultats HelloWork. Chaque source a un délai
  maximal et des nouvelles tentatives espacées ; une source bloquée n'arrête pas les autres. LinkedIn tourne en
  mode léger (une page par requête) et s'arrête au premier refus (HTTP 429).
- **La Bonne Alternance** interrogée avec les codes métier ROME 4.0 (M18xx et data M1403/M1405), le titre RNCP
  visé et des recherches autour de Paris, La Défense, Versailles, Saclay et Pontoise, sur les 8 départements
  d'Île-de-France.
- **Tri** : écarte les écoles et CFA, les cabinets et l'intérim, les stages, les CDI et postes confirmés,
  les offres hors Île-de-France et hors domaines (data, IA, Python, cloud, DevOps, cyber, systèmes).
- **Dédoublonnage flou** : une même offre vue sur plusieurs sites (même entreprise normalisée, intitulés proches
  à 85 % ou plus, villes compatibles) devient une seule fiche qui garde tous ses liens.
- **Note sur 5 expliquée** : chaque point est stocké et affiché (rentrée de septembre 2027, 24 mois, Bac+4/5,
  compétences du profil, proximité Yvelines / La Défense / Paris Ouest, entreprise cible ; malus pour un début
  trop tôt ou un niveau inférieur).
- **SQLite comme source de vérité** (`data/alternance.db`) : offres, liens par source, historique des notes,
  exécutions, alertes, sections du rapport, miroir du suivi.
- **Synchronisation Excel prudente** : n'écrit que dans des lignes vides, ne touche jamais aux colonnes remplies
  à la main ni aux formules existantes. Si le fichier est ouvert dans Excel, les offres attendent dans la base et
  partent à la veille suivante.
- **CV PDF d'une page** générés depuis un fichier de données factuel : titre imposé, compétences prises uniquement
  dans un socle validé, mots interdits bloqués, lien GitHub facultatif, impression par Edge ou Chrome en mode sans fenêtre.
- **Alertes Discord en cartes** sur 5 salons, lisibles sur téléphone : une carte par offre prioritaire, un résumé
  de 10 offres par carte pour le reste, les changements des pages carrières, les relances avec compte à rebours, et une
  seule carte de suivi par exécution. Un salon sans nouveauté ne reçoit rien. Les limites de l'API sont respectées
  (6 000 caractères et 10 cartes par envoi, attente demandée par `Retry-After` en cas de HTTP 429).
- **Tableau de bord** `dashboard.html` autonome, sur PC et mobile : indicateurs, graphiques (sources, notes,
  candidatures), tri par colonne, filtres, calcul de chaque note au survol, titre de CV à copier en un clic.
- **Décisions tracées** : écarter une offre garde la ligne et la raison, dans Excel et dans la base ; la veille
  suivante ne la remet pas en avant.
- **Surveillance des pages carrières** de 20 entreprises cibles (robots.txt respecté) et **relances** J+7
  calculées depuis le suivi.

## Architecture

```
            ┌──────────────── veille_auto.py (tâche planifiée lundi et jeudi, ou lancer_veille.bat) ─────────────────┐
            │                                                                                                    │
            │   ┌─ veille_alternance.py ──────────────────────────────┐   ┌─ veille_cibles.py ─────────┐            │
 en         │   │ sources/ (ThreadPoolExecutor, délais, nouvelles      │   │ 20 pages carrières,         │            │
 parallèle  │   │ tentatives)                                          │   │ 4 en parallèle              │            │
            │   │  Indeed · LinkedIn · La Bonne Alternance · PASS ·    │   └──────────────┬──────────────┘            │
            │   │  HelloWork                                           │                  │                           │
            │   │        │                                             │                  │                           │
            │   │  analyse.py (tri) → dedoublonnage.py → scoring.py    │                  │                           │
            │   │        │                                             │                  │                           │
            │   │        ├──→ cv_generator.py (CV 1 page, notes 4-5)   │                  │                           │
            │   │        ├──→ excel.py (suivi + export)                │                  │                           │
            │   └────────┼─────────────────────────────────────────────┘                  │                           │
            │            ▼                                                                ▼                           │
            │   ┌──────────────────────── database.py : data/alternance.db (SQLite, WAL) ─────────────────────┐       │
            │   │ offres · liens · scores · executions · alertes · sections · suivi                           │       │
            │   └──────────────┬─────────────────────────────┬─────────────────────────────┬──────────────────┘       │
            │                  ▼                             ▼                             ▼                          │
            │   verifier_relances.py (relances)   rapport.py + dashboard.py          notifier.py                      │
            │                                     dernier_rapport.md, dashboard.html  Discord (5 salons) + Windows    │
            └────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

```
Alternance_2027/
├── src/alternance/          paquet principal
│   ├── config.py            chemins, réglages, mots-clés, codes ROME, secrets lus localement
│   ├── journal.py           journaux console + fichier rotatif (logs/)
│   ├── reseau.py            session HTTP avec nouvelles tentatives et délais
│   ├── sources/             base.py, jobboards.py, lba.py, pass_fp.py, hellowork.py, __init__.py (collecte parallèle)
│   ├── analyse.py           tri des offres et indices lus dans l'annonce
│   ├── dedoublonnage.py     fusion floue entre sources
│   ├── scoring.py           note /5 et détail des points
│   ├── database.py          SQLite
│   ├── excel.py             synchronisation du suivi et export
│   ├── cv_generator.py      CV PDF d'une page
│   ├── veille.py            pipeline des offres
│   ├── cibles.py            pages carrières des cibles
│   ├── relances.py          relances dues
│   ├── rapport.py           dernier_rapport.md
│   ├── dashboard.py         dashboard.html (page : dashboard_gabarit.html)
│   ├── confidentialite.py   audit des fichiers suivis par Git et de l'historique
│   └── notifier.py          cartes Discord et notification Windows
├── tests/                   pytest et données d'exemple (fixtures/)
├── veille_auto.py           orchestration (point d'entrée de la tâche planifiée)
├── veille_alternance.py, veille_cibles.py, verifier_relances.py, notifier.py, generer_cv.py
│                            points d'entrée compatibles (mêmes options qu'avant)
├── cv/                      modele_cv.html (modèle) et cv_master.exemple.json (données fictives)
├── *.exemple.json           modèles des fichiers de configuration personnels
├── configurer.bat / .py     saisie des webhooks et de la clé La Bonne Alternance
├── publier_github.bat / .py audit de confidentialité, puis publication guidée sur GitHub
├── actions_prioritaires.bat / .py, lancer_veille.bat, installer_tache_windows.ps1
└── pyproject.toml, requirements.txt
```

## Installation

Prérequis : Windows 10 ou 11, Python 3.12, Microsoft Edge ou Google Chrome (pour imprimer les CV).

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe creer_suivi.py          # crée suivi_alternance_2027.xlsx s'il n'existe pas
configurer.bat                                    # webhooks Discord et clé gratuite La Bonne Alternance (facultatifs)
.venv\Scripts\python.exe -m pytest               # tests (hors ligne)
```

Puis copier les modèles et les remplir avec ses propres données :

| Modèle fourni | Fichier personnel à créer | Contenu |
|---|---|---|
| `cv/cv_master.exemple.json` | `cv/cv_master.json` | Identité, expériences, compétences validées, `github_url` facultatif |
| `entreprises_cibles.exemple.json` | `entreprises_cibles.json` | Entreprises suivies et leur page carrières |
| `rappels_calendrier.exemple.json` | `rappels_calendrier.json` | Échéances affichées avec un compte à rebours |
| `actions_prioritaires.exemple.json` | `actions_prioritaires.json` | Adresses officielles vérifiées, pages à ouvrir |

Sans CV, cibles ou rappels personnels, l'outil utilise les exemples.

## Confidentialité

- `.gitignore` fonctionne en liste blanche : tout fichier est privé, sauf le code, les tests et les modèles.
- Les secrets, les CV, les candidatures, les contacts, la base et le suivi Excel restent sur la machine.
  Sans webhook ni clé, Discord et La Bonne Alternance sont simplement ignorés.
- `publier_github.py --audit` contrôle les fichiers suivis, l'historique et les auteurs des commits : webhooks, jetons,
  adresses e-mail, téléphones, types de fichiers privés, et valeurs réelles du CV local. Il donne le fichier et la
  ligne, jamais la valeur. La publication est bloquée tant qu'il reste une fuite.

## Utilisation

| Commande | Effet |
|---|---|
| `lancer_veille.bat` | Veille complète dans une fenêtre, puis ouverture du rapport et du tableau de bord |
| `.venv\Scripts\python.exe veille_auto.py --essai` | Test à blanc complet, sans réseau ni écriture dans le suivi |
| `.venv\Scripts\python.exe veille_alternance.py --test` | Peu de requêtes réelles, base jetable, suivi non modifié |
| `.venv\Scripts\python.exe notifier.py --essai-salons` | Aperçu texte des 5 salons Discord (données fictives) |
| `.venv\Scripts\python.exe notifier.py --apercu` | Envoie sur Discord un aperçu fait avec les vraies offres de la base |
| `.venv\Scripts\python.exe veille_alternance.py --ligne 26 --entreprise "X" --statut "Écartée" --raison "…"` | Change le statut d'une ligne du suivi et le note dans la base |
| `.venv\Scripts\python.exe publier_github.py --essai` | Audit et répétition de la publication, sans rien publier |
| `.venv\Scripts\python.exe notifier.py --salons` | Quel webhook sert chaque salon (adresses masquées) |
| `.venv\Scripts\python.exe generer_cv.py --entreprise "X" --intitule "Intitulé exact" --profil data_ia` | CV PDF d'une page |
| `installer_tache_windows.ps1` | Tâche planifiée « Veille alternance 2027 », lundi et jeudi à 9 h |

Profils de CV : `data_ia`, `dev_python`, `cloud_devops`, `cyber_it`.

## Principes

- Gratuit : uniquement des sources publiques et des API gratuites, sans service payant.
- Rien n'est envoyé à un recruteur ; une offre de job board reste « À vérifier » tant qu'elle n'est pas
  confirmée sur le site de l'employeur.
- Le CV ne contient que des informations validées ; le générateur refuse tout le reste.
- Les pages web lues sont traitées comme des données, jamais comme des instructions.
