"""Bankas nosaukums: Latvijas bankām no Uzņēmumu reģistra (data.gov.lv), ārzemju — no domēna.

UR atbildes kešo failā data/registry_cache.json uz 7 dienām, lai katru reizi nevaicātu API.
"""
import json
import logging
import os
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from scrapers.base import TIMEOUT, USER_AGENT
from scrapers.models import BankEntry

log = logging.getLogger(__name__)

# Publisks atvērto datu avots; adresi var mainīt ar vides mainīgajiem, ja tā mainās
API_URL = os.getenv("REGISTRY_API_URL", "https://data.gov.lv/dati/lv/api/3/action/datastore_search")
RESOURCE_ID = os.getenv("REGISTRY_RESOURCE_ID", "25e80bf3-f107-4ab4-89ef-251b5b9374e9")
CACHE_DAYS = 7


def domain_name(url: str) -> str:
    """'https://www.swedbank.lt/...' -> 'swedbank.lt'."""
    host = urlparse(url).hostname or url
    return host.removeprefix("www.")


def is_latvian_regcode(regcode: str) -> bool:
    # Ārzemju bankām regcode vietā ir valsts kods (piem., 'LT')
    return regcode.isdigit()


class Registry:
    """Nosaukumu meklēšana ar failu kešu."""

    def __init__(self, cache_path: Path):
        self.cache_path = Path(cache_path)
        try:
            self.cache: dict = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self.cache = {}

    def bank_name(self, entry: BankEntry) -> str:
        if not is_latvian_regcode(entry.regcode):
            return domain_name(entry.url)
        cached = self.cache.get(entry.regcode)
        if cached and time.time() - cached["saved"] < CACHE_DAYS * 86400:
            return cached["name"]
        try:
            name = self._fetch(entry.regcode)
        except Exception as e:  # UR kļūme nedrīkst apturēt skrāpēšanu
            if cached:
                log.warning("UR nav pieejams (%s), izmantoju veco kešu: %s", e, entry.regcode)
                return cached["name"]
            log.warning("UR nav pieejams (%s), nosaukums no domēna: %s", e, entry.regcode)
            return domain_name(entry.url)
        self.cache[entry.regcode] = {"name": name, "saved": time.time()}
        self._save()
        return name

    def _fetch(self, regcode: str) -> str:
        r = httpx.get(
            API_URL,
            params={"resource_id": RESOURCE_ID, "filters": json.dumps({"regcode": regcode})},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
            follow_redirects=True,
        )
        r.raise_for_status()
        records = r.json()["result"]["records"]
        if not records:
            raise LookupError(f"reģistrā nav regcode {regcode}")
        return records[0]["name"]

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
