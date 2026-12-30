# -*- coding: utf-8 -*-
"""Assemble dernier_rapport.md à partir des sections écrites dans la base par chaque étape
(offres, relances, cibles). Les étapes peuvent tourner en parallèle sans se marcher dessus."""

from __future__ import annotations

from pathlib import Path

from . import config, database

ATTENTE = "_Cette étape n'a pas encore tourné._"


def rendre(base: Path | None = None, sortie: Path | None = None) -> Path:
    s = database.lire_sections(base)
    morceaux = [s.get("offres", "# Rapport de veille alternance\n\n_La veille des offres n'a pas encore tourné._"),
                "", "## Relances", "", s.get("relances", ATTENTE),
                "", "## Pages carrières des 20 entreprises cibles", "", s.get("cibles", ATTENTE),
                "", "---", "Tableau de bord interactif : `dashboard.html` (recherche, filtres, détail des notes). "
                "Rappel : une annonce n'est pas vérifiée tant qu'elle n'a pas été confirmée sur le site de l'employeur."]
    sortie = Path(sortie or config.RAPPORT)
    sortie.write_text("\n".join(morceaux) + "\n", encoding="utf-8")
    return sortie
