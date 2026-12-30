# -*- coding: utf-8 -*-
"""Tri des offres : ce qui écarte une annonce (école, cabinet, stage, CDI, hors IDF…) et ce qu'on repère.

N'écarte QUE : annonce incomplète, pas d'alternance, poste senior / CDI / CDD, stage, école / CFA,
cabinet / intérim / plateforme, hors Île-de-France, hors domaines visés. Un début avant septembre 2027
ou un diplôme inférieur à Bac+5 n'écarte pas l'offre : le scoring baisse la note (voir scoring.py).
"""

from __future__ import annotations

import re
import unicodedata

RE_ALTERNANCE = re.compile(r"alternan|apprenti|apprentissage|work[\s-]?study|apprenticeship|contrat pro\b|"
                           r"professionnalisation", re.I)
RE_ALTERNANCE_FORTE = re.compile(
    r"(en|contrat d.|contrat en|poste en|offre d.|offre en|mission en) ?(alternance|apprentissage)"
    r"|\balternant(e|\(e\))?\b|\bapprenti(e|\(e\))?\b|apprenticeship|work[\s-]?study|contrat de professionnalisation", re.I)
RE_SENIOR = re.compile(r"\b(confirm[ée]e?|senior|s[ée]nior|exp[ée]riment[ée]e?|lead|manager|head|principal|staff|"
                       r"directeur|directrice|responsable|freelance|cdi|cdd|chef de projet|architecte)\b", re.I)
RE_STAGE = re.compile(r"\b(stage|stagiaire|internship|intern)\b", re.I)
# Stage annoncé seulement dans la description (« Durée du stage : 6 mois », « en qualité de … stagiaire »).
RE_STAGE_DESC = re.compile(r"dur[ée]e du stage|stage (de |d.une dur[ée]e de )\d+ mois|en qualit[ée] de [^.\n]{0,60}\bstagiaire\b", re.I)
RE_STAGE_OU_ALTERNANCE = re.compile(r"(stage|stagiaire)s?\W{0,3}(ou|et|/)?\W{0,3}(en |une? )?(alternan|apprenti)|"
                                    r"(alternan\w*|apprenti\w*)(\W?e\W?)?\W{0,3}(ou|et|/)\W{0,3}(en |une? )?stag", re.I)

DOMAINES = {
    "IA / Machine Learning": r"\b(ia|ai|intelligence artificielle|artificial intelligence|machine learning|ml|deep learning|llm|nlp|genai|ia g[ée]n[ée]rative|computer vision|vision par ordinateur|mlops)\b",
    # « analyste » seul ne suffit pas (analyste thématique, financier, crédit…) : il faut un qualificatif data / IT.
    "Data / Big Data": r"\b(data|donn[ée]es|big data|bi|business intelligence|analytics|scientist|engineer data|dataviz|power ?bi|sql|etl"
                       r"|analyste?s? (de |des |d.[ée]tudes? )?(donn[ée]es|data|bi|d[ée]cisionnel|business|fonctionnel|informatique|soc|cyber|it|si|syst[eè]mes?|r[ée]seaux?|programmeur|d[ée]veloppeur|web|vuln[ée]rabilit[ée]s?)"
                       r"|(business|data|bi|it|soc|cyber|functional|system|web) analyst|web analytics)\b",
    # « développeur » hors informatique (foncier, commercial, immobilier, d'affaires…) ne compte pas.
    "Développement Python": r"\b(python|d[ée]veloppeu(r|se)(?!s? (foncier|fonci[eè]re|commercial|commerciale|immobilier|d.affaires|business|rh|territorial|export|de r[ée]seau))|developer|software|logiciel|backend|back-end)\b",
    "Automatisation": r"\b(automatisation|automation|rpa|scripting)\b",
    "Cloud": r"\b(cloud|aws|azure|gcp|kubernetes|k8s)\b",
    "DevOps": r"\b(devops|sre|ci/cd|devsecops|platform engineer)\b",
    "Cybersécurité": r"\b(cyber|cybers[ée]curit[ée]|s[ée]curit[ée] (informatique|des si|syst[eè]mes|des syst[eè]mes d.information|num[ée]rique)|soc|pentest|grc|iam|rssi|ssi|vuln[ée]rabilit[ée]s?)\b",
    "Systèmes & Réseaux": r"\b(syst[eè]mes? (d.information|informatiques?)|r[ée]seaux? informatiques?|ing[ée]nieur(e)? (syst[eè]mes?|r[ée]seaux?)|network|infrastructure|administrateur (syst[eè]mes?|r[ée]seaux?|si|infra)|sysadmin|it support|support informatique|technicien (informatique|support|syst[eè]mes?|r[ée]seaux?)|syst[eè]mes? (et|&|,) r[ée]seaux?)\b",
}
RE_DOMAINES = {nom: re.compile(m, re.I) for nom, m in DOMAINES.items()}

ECOLES = [
    "openclassrooms", "studi", "iscod", "h3 campus", "ipssi", "digital school", "mydigitalschool", "wild code",
    "o'clock", "oclock", "simplon", "doranco", "aston ecole", "it-akademy", "it akademy", "esgi", "efrei", "epitech",
    "epsi", "supinfo", "ynov", "hetic", "isitech", "3wa", "m2i formation", "liora", "datascientest", "jedha",
    "ironhack", "ifocop", "nexa", "cybersup", "aivancity", "pstb", "paris school of", "sup de vinci", "estiam", "eemi",
    "ecole-it", "ecole it", "ifag", "ionis", "omnes education", "talis", "kaischool", "kai school", "icam",
    "galileo global education", "ecole ", "école ", " school", "cfa ", "centre de formation", "business school",
    "campus ", "formation professionnelle", "esiee", "institut f2i", "insiac", "aureis formation",
]
RE_ECOLE_DESC = re.compile(
    r"pour (le compte de )?(l'une de |une de )?(nos|ses) (entreprises? )?partenaires?|notre [ée]cole recherche"
    r"|entreprise partenaire de (notre|l')[ée]cole|inscription (dans|à) (notre|la) (formation|[ée]cole)"
    r"|candidature (à|a) (notre|la) formation", re.I)
AGENCES = [
    "adecco", "randstad", "manpower", "hays", "michael page", "page personnel", "robert half", "expectra",
    "walters people", "spring france", "proman", "synergie", "start people", "kelly services", "aquila rh", "fed it",
    "hellowork", "jobteaser", "indeed", "linkedin", "cabinet de recrutement", "recrutement", "recruitment",
    "recruiting", "interim", "intérim", "staffing", "talent acquisition partners", "headhunt", "chasseur de t",
    "talents handicap", "handicap job", "handicap-job",
]
RE_DOMAINE_ECOLE = re.compile(
    r"(epsi|esgi|efrei|epitech|supinfo|ynov|hetic|ipssi|iscod|studi|openclassrooms|h3-?campus|mydigitalschool|"
    r"sup-?de-?vinci|estiam|aivancity|cybersup|nexa|pstb|kaischool|icam|wildcodeschool|simplon|doranco|ifocop|liora|"
    r"datascientest|jedha|3wa|m2iformation|ecole-it|esiee)\.", re.I)
RE_AGENCE_DESC = re.compile(r"cabinet de recrutement|agence d'int[ée]rim|pour (le compte d')?un de nos clients"
                            r"|pour l'un de nos clients|nous recrutons pour (le compte de )?notre client", re.I)

DEPARTEMENTS_IDF = re.compile(r"\b(75|77|78|91|92|93|94|95)(\d{3})?\b")
VILLES_IDF = re.compile(
    r"[iî]le[- ]de[- ]france|\bidf\b|hauts[- ]de[- ]seine|yvelines|essonne|val[- ]d.oise|val[- ]de[- ]marne|"
    r"seine[- ]saint[- ]denis|seine[- ]et[- ]marne|paris|la d[ée]fense|courbevoie|puteaux|nanterre|boulogne|issy|"
    r"levallois|neuilly|clichy|saint-denis|st-denis|montreuil|vincennes|ivry|cr[ée]teil|massy|palaiseau|saclay|orsay|"
    r"[ée]vry|v[ée]lizy|versailles|guyancourt|saint-quentin|montigny|plaisir|[ée]lancourt|trappes|poissy|"
    r"saint-germain|chatou|rueil|suresnes|s[eè]vres|meudon|ch[aâ]tillon|montrouge|malakoff|clamart|gennevilliers|"
    r"colombes|asni[eè]res|argenteuil|cergy|pontoise|marne-la-vall[ée]e|noisy|champs-sur-marne|roissy|rungis|orly|"
    r"saint-ouen|saint-cloud|pantin|bobigny|aubervilliers|fontenay|charenton|arcueil|les mureaux|mantes|rambouillet|"
    r"buc|jouy-en-josas|bougival|le chesnay|drancy|bondoufle", re.I)
HORS_IDF = re.compile(
    r"\b(lyon|marseille|toulouse|bordeaux|lille|nantes|rennes|strasbourg|montpellier|nice|grenoble|sophia|aix|tours|"
    r"orl[ée]ans|rouen|caen|brest|dijon|metz|nancy|reims|angers|le mans|clermont|creil|oise|hauts-de-france)\b", re.I)

RE_SEPT_2027 = re.compile(r"(septembre|sept\.?|rentr[ée]e|september|sep\.?)\s*(de\s*)?2027|09[/.-]2027|2027[/.-]09|"
                          r"rentr[ée]e (scolaire |acad[ée]mique )?2027", re.I)
RE_2027 = re.compile(r"\b2027\b")
RE_24_MOIS = re.compile(r"24 mois|2 ans|deux ans|24 months|2 years|two years|2 ann[ée]es", re.I)
RE_BAC5 = re.compile(r"bac ?\+ ?[45]|master|\bm[12]\b|ing[ée]nieur|mast[eè]re|niveau 7|msc", re.I)
RE_RENTREE_PASSEE = re.compile(r"(septembre|sept\.?|rentr[ée]e|september|octobre|janvier)\s*(de\s*)?202[56]|"
                               r"rentr[ée]e (scolaire |acad[ée]mique )?202[56]|202[56][/-]202[67]", re.I)
RE_DEBUT_TOT = re.compile(r"(d[ée]but|d[ée]marrage|[àa] pourvoir|[àa] partir d[eu]|prise de poste|start)[^.\n]{0,25}"
                          r"((janvier|f[ée]vrier|mars|avril|mai|juin)\s*2027|d[èe]s que possible|asap|imm[ée]diat)", re.I)
RE_NIVEAU_BAS = re.compile(r"niveau de dipl[ôo]me pr[ée]par[ée]\s*:?\s*niveau [3-6]\b", re.I)


def normaliser(texte: str) -> str:
    texte = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", texte.lower()).strip()


def domaines(chaine: str) -> list[str]:
    return [nom for nom, m in RE_DOMAINES.items() if m.search(chaine or "")]


def raison_ecart(o: dict, debut_vise: str = "2027-08-01") -> str:
    """Raison pour laquelle l'offre est écartée, ou "" si elle est retenue."""
    titre, entreprise, lieu, desc = o["titre"], o["entreprise"], o["lieu"], o["description"]
    alt_titre = bool(RE_ALTERNANCE.search(titre)) or o.get("alternance_garantie") is True
    ent = f" {normaliser(entreprise)} "
    if not titre or not o["url"]:
        return "Annonce incomplète (titre ou lien manquant)"
    if not alt_titre and not RE_ALTERNANCE_FORTE.search(desc):
        return "Pas d'alternance ni d'apprentissage mentionné"
    if not alt_titre and RE_SENIOR.search(titre):
        return "Poste confirmé / senior / CDI-CDD (pas une alternance)"
    if RE_STAGE.search(titre) and not RE_ALTERNANCE.search(titre):
        return "Stage, pas une alternance"
    if not alt_titre and RE_STAGE_DESC.search(desc) and not RE_STAGE_OU_ALTERNANCE.search(desc):
        return "Stage, pas une alternance"
    if any(f" {normaliser(m)} " in ent or normaliser(m) == ent.strip() for m in ECOLES) \
            or RE_ECOLE_DESC.search(desc) or RE_DOMAINE_ECOLE.search(o.get("url_employeur", "").lower()):
        return "École / CFA / organisme de formation (offre pour « entreprise partenaire »)"
    if any(f" {normaliser(m)} " in ent for m in AGENCES) or RE_AGENCE_DESC.search(desc) \
            or "handicap-job.com" in o.get("url_employeur", "").lower():
        return "Cabinet de recrutement / intérim / plateforme"
    idf = DEPARTEMENTS_IDF.search(lieu) or VILLES_IDF.search(lieu)
    if lieu and not idf and (HORS_IDF.search(lieu) or "france" not in lieu.lower()):
        return f"Hors Île-de-France ({lieu})"
    if HORS_IDF.search(lieu) and not idf:
        return f"Hors Île-de-France ({lieu})"
    if not domaines(titre) and not domaines(desc):
        return "Hors domaines visés (data, IA, Python, cloud, DevOps, cyber, systèmes)"
    return ""


def reperes(o: dict, debut_vise: str = "2027-08-01") -> dict:
    """Indices factuels lus dans l'annonce (utilisés par le scoring et affichés tels quels)."""
    titre, desc = o["titre"], o["description"]
    tout = f"{titre}\n{desc}"
    debut = o.get("debut_connu", "")
    sept27 = bool(RE_SEPT_2027.search(tout)) or debut.startswith("2027-09")
    mention27 = bool(RE_2027.search(tout))
    debut_avant = debut == "asap" or bool(debut and debut < debut_vise)
    tot = bool(RE_DEBUT_TOT.search(desc)) and not sept27
    return {
        "alt_titre": bool(RE_ALTERNANCE.search(titre)) or o.get("alternance_garantie") is True,
        "dom_titre": domaines(titre), "dom_desc": domaines(desc),
        "sept27": sept27, "mention27": mention27, "duree24": bool(RE_24_MOIS.search(tout)),
        "bac5": bool(RE_BAC5.search(tout)), "niveau_bas": bool(RE_NIVEAU_BAS.search(desc)),
        "passee": bool(RE_RENTREE_PASSEE.search(tout)) and not mention27,
        "debut_avant": debut_avant or tot,
    }
