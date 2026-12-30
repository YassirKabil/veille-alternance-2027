# -*- coding: utf-8 -*-
"""Journalisation : console lisible + fichier rotatif structuré (logs/veille.log, 5 × 1 Mo)."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from . import config

_PRET = False


def configurer(nom_fichier: str = "veille.log", niveau: int = logging.INFO) -> logging.Logger:
    global _PRET
    racine = logging.getLogger("alternance")
    if _PRET:
        return racine
    racine.setLevel(niveau)
    racine.propagate = False
    if sys.stdout is not None:
        if hasattr(sys.stdout, "reconfigure"):
            try:
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(logging.Formatter("%(message)s"))
        racine.addHandler(console)
    try:
        config.DOSSIER_LOGS.mkdir(exist_ok=True)
        fichier = RotatingFileHandler(config.DOSSIER_LOGS / nom_fichier, maxBytes=1_000_000, backupCount=5,
                                      encoding="utf-8")
        fichier.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s : %(message)s",
                                               "%Y-%m-%d %H:%M:%S"))
        racine.addHandler(fichier)
    except OSError:
        pass
    for bruyant in ("jobspy", "urllib3", "JobSpy"):
        logging.getLogger(bruyant).setLevel(logging.CRITICAL)
    _PRET = True
    return racine


def log(nom: str) -> logging.Logger:
    return logging.getLogger(f"alternance.{nom}")
