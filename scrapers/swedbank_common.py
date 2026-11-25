"""Swedbank kopējā loģika.

Swedbank lapās likmju tabulas HTML ir tukšas — likmes ielādē JavaScript ar POST
pieprasījumu uz lapas adresi (pageId + <darbība>=true), kas atgriež JSON.
"""
import json
import re
from urllib.parse import urljoin

from .base import TIMEOUT, ScrapeError

PAGE_FILE = "page.html"


def get_page(session, url: str) -> str:
    r = session.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    return r.text


def find_page_id(html: str, action: str, private: bool) -> str:
    """Atrod pageId, ko lapas JavaScript sūta kopā ar konkrēto darbību."""
    # 1) JS tieši norāda: {pageId:"...",<action>:true}
    m = re.search(rf'pageId:"([^"]+)"\s*,\s*{action}\s*:', html)
    if m:
        return m.group(1)
    # 2) JS izvēlas pēc segmenta: pageId:Swedbank.Navigation.isPrivate()?"privātā":"biznesa"
    m = re.search(r'pageId:Swedbank\.Navigation\.isPrivate\(\)\?"([^"]+)":"([^"]+)"', html)
    if m:
        return m.group(1) if private else m.group(2)
    # 3) Lapas pašas pageId
    m = re.search(r"Swedbank\.Navigation\.pageId\s*=\s*'([^']+)'", html)
    if m:
        return m.group(1)
    raise ScrapeError("Lapā nav atrasts pageId")


def find_post_url(html: str, page_url: str) -> str:
    m = re.search(r"Swedbank\.Navigation\.url\s*=\s*'([^']+)'", html)
    if m:
        return urljoin(page_url, m.group(1).replace("\\/", "/"))
    raise ScrapeError("Lapā nav atrasta pieprasījuma adrese (Swedbank.Navigation.url)")


def call_action(session, html: str, page_url: str, action: str, private: bool) -> str:
    """Izpilda to pašu POST pieprasījumu, ko lapas JavaScript, un atgriež JSON tekstu."""
    if action not in html:
        raise ScrapeError(f"Lapā nav darbības {action} — lapas struktūra mainījusies")
    r = session.post(
        find_post_url(html, page_url),
        data={"pageId": find_page_id(html, action, private), action: "true"},
        headers={"X-Requested-With": "XMLHttpRequest", "Referer": page_url},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    return r.text


def load_json(raw: dict[str, str], name: str) -> dict:
    try:
        payload = json.loads(raw[name])
    except json.JSONDecodeError as e:
        raise ScrapeError(f"{name}: atbilde nav JSON: {raw[name][:200]!r}") from e
    if payload.get("exception") or "interestRates" not in payload:
        raise ScrapeError(f"{name}: JSON nav 'interestRates': {str(payload)[:200]}")
    return payload
