# -*- coding: utf-8 -*-
"""Session HTTP commune : délais stricts et nouvelles tentatives exponentielles sur erreurs transitoires."""

from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import config

TIMEOUT = (10, 45)  # connexion, lecture


def session(ua: str = config.UA, essais: int = 3) -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": ua, "Accept-Language": "fr-FR,fr;q=0.9"})
    reprise = Retry(total=essais, connect=essais, read=essais, backoff_factor=1.5,
                    status_forcelist=(500, 502, 503, 504), allowed_methods=frozenset({"GET"}),
                    raise_on_status=False, respect_retry_after_header=True)
    adaptateur = HTTPAdapter(max_retries=reprise, pool_maxsize=8)
    s.mount("https://", adaptateur)
    s.mount("http://", adaptateur)
    return s
