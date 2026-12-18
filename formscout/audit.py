"""Lightweight website audit — plain HTTP, no browser, no screenshots.

Given a domain, audit_website() checks the things that decide whether a
small business website turns visitors into enquiries:

  - reachable, and over HTTPS?
  - a contact page, and a form on it (and what the form asks for)?
  - a visible email / phone number?
  - a booking link or page (book / appointment / reserve / schedule)?
  - a pricing page (pricing / prices / rates / packages)?
  - social profile links?
  - obstacles: password gate, bot challenge, blocked?

It returns a structured dict with the findings plus a simple ``gaps``
list of plain-language problems ("no contact form found", "no booking
link", ...). Detection is heuristic and link-based: a gap means
"not found by this check", not "does not exist". JavaScript-rendered
pages may hide forms and links from a plain-HTTP fetch.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .discover import (
    CONTACT_PATHS,
    _analyze_forms,
    _contact_links,
    _contact_points,
    _fetch,
    _obstacles,
    _same_domain,
    _session,
    normalize_domain,
)

BOOKING_HINT = re.compile(
    r"book(ing)?|appointment|reserve|reservation|schedule|"
    r"calendly\.com|acuityscheduling|setmore|booksy|fresha|treatwell|"
    r"opentable|resy\.com|simplybook|appointy|squareup\.com/appointments",
    re.I,
)
PRICING_HINT = re.compile(
    r"pricing|prices?|rates|packages|tariff|fees|our[- ]?menu|price[- ]?list",
    re.I,
)

SOCIAL_DOMAINS = {
    "facebook.com": "facebook",
    "instagram.com": "instagram",
    "linkedin.com": "linkedin",
    "twitter.com": "twitter",
    "x.com": "x",
    "youtube.com": "youtube",
    "tiktok.com": "tiktok",
    "pinterest.com": "pinterest",
    "tripadvisor.": "tripadvisor",
    "google.com/maps": "google_maps",
    "g.page": "google_maps",
    "wa.me": "whatsapp",
    "api.whatsapp.com": "whatsapp",
}

# Probed only when no homepage link hints at them (kept tiny and polite).
BOOKING_PATHS = ["/booking", "/book", "/book-now", "/appointments"]
PRICING_PATHS = ["/pricing", "/prices", "/rates", "/packages"]


def _link_hints(soup: BeautifulSoup, base_url: str, domain: str) -> dict:
    """Scan homepage anchors for booking / pricing / social signals."""
    booking, pricing, socials = [], [], {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        text = a.get_text(" ", strip=True)
        abs_url = urljoin(base_url, href)
        host = urlparse(abs_url).netloc.lower().lstrip(".")
        for needle, name in SOCIAL_DOMAINS.items():
            if needle in (host + urlparse(abs_url).path) and name not in socials:
                socials[name] = abs_url
        # Booking/pricing: same-domain pages, or known booking platforms.
        if BOOKING_HINT.search(text) or BOOKING_HINT.search(href):
            if abs_url not in booking:
                booking.append(abs_url)
        elif PRICING_HINT.search(text) or PRICING_HINT.search(href):
            if _same_domain(abs_url, domain) and abs_url not in pricing:
                pricing.append(abs_url)
    return {"booking_links": booking[:5], "pricing_links": pricing[:5],
            "social_links": socials}


def _probe_paths(fetch, domain: str, paths: list[str], timeout: float) -> list[str]:
    """Return the first probed path that answers 200 without bouncing home."""
    for path in paths:
        status, _html, final_url = fetch(f"https://{domain}{path}", timeout)
        if status == 200 and urlparse(final_url).path.rstrip("/") not in ("",):
            return [final_url]
    return []


def audit_website(domain: str, timeout: float = 15, fetch=None) -> dict:
    """Audit one domain. ``fetch(url, timeout) -> (status, html, final_url)``
    is injectable for tests; by default a polite plain-HTTP session is used.
    """
    domain = normalize_domain(domain)
    result: dict = {
        "domain": domain,
        "reachable": False,
        "https": False,
        "http_status": "",
        "final_url": "",
        "contact_url": "",
        "has_contact_form": False,
        "form_count": 0,
        "form_fields": "",
        "emails_found": [],
        "phones_found": [],
        "booking_links": [],
        "pricing_links": [],
        "social_links": {},
        "obstacles": "",
        "gaps": [],
        "notes": "",
    }
    if not domain:
        result["notes"] = "empty domain"
        result["gaps"] = ["no domain given"]
        return result

    if fetch is None:
        session = _session()
        fetch = lambda url, t: _fetch(session, url, t)  # noqa: E731

    status, html, final_url = fetch(f"https://{domain}/", timeout)
    if status is None:
        status, html, final_url = fetch(f"http://{domain}/", timeout)
    if status is None:
        result["http_status"] = "dns/timeout"
        result["notes"] = "unreachable"
        result["gaps"] = ["website unreachable"]
        return result

    result["http_status"] = str(status)
    result["final_url"] = final_url
    result["https"] = final_url.lower().startswith("https://")
    if status >= 400:
        result["notes"] = f"homepage http {status}"
        result["gaps"] = [f"homepage returns HTTP {status}"]
        return result
    result["reachable"] = True

    soup = BeautifulSoup(html, "html.parser")
    obstacles = _obstacles(soup, html, status)
    result["obstacles"] = obstacles

    hints = _link_hints(soup, final_url, domain)
    result.update(hints)
    emails, phones = _contact_points(soup)

    if "password-gated" in obstacles or "bot-challenge" in obstacles:
        result["notes"] = obstacles
        result["gaps"] = [f"site is {obstacles} — audit could not go deeper"]
        return result

    # Contact page + form: homepage links first, then common paths (cap 12).
    candidates = _contact_links(soup, final_url, domain)
    for path in CONTACT_PATHS:
        url = f"https://{domain}{path}"
        if url not in candidates:
            candidates.append(url)
    form_infos = []
    for url in candidates[:12]:
        st, page_html, furl = fetch(url, timeout)
        if st is None or st >= 400:
            continue
        psoup = BeautifulSoup(page_html, "html.parser")
        obs = _obstacles(psoup, page_html, st)
        if "password-gated" in obs or "bot-challenge" in obs:
            result["obstacles"] = obs
            result["contact_url"] = furl
            break
        pmails, ptels = _contact_points(psoup)
        emails = emails or pmails
        phones = phones or ptels
        forms = _analyze_forms(psoup)
        if forms:
            form_infos = forms
            result["contact_url"] = furl
            break
        if not result["contact_url"]:
            result["contact_url"] = furl

    result["has_contact_form"] = bool(form_infos)
    result["form_count"] = len(form_infos)
    if form_infos:
        result["form_fields"] = " | ".join(f.summary() for f in form_infos[:3])
    result["emails_found"] = emails
    result["phones_found"] = phones

    # Booking / pricing: probe common paths only if no link hinted at them.
    if not result["booking_links"]:
        result["booking_links"] = _probe_paths(fetch, domain, BOOKING_PATHS, timeout)
    if not result["pricing_links"]:
        result["pricing_links"] = _probe_paths(fetch, domain, PRICING_PATHS, timeout)

    gaps = []
    if not result["https"]:
        gaps.append("no HTTPS (site loads over plain HTTP)")
    if not result["contact_url"]:
        gaps.append("no contact page found")
    if not result["has_contact_form"]:
        gaps.append("no contact form found")
    if not emails:
        gaps.append("no visible email address")
    if not phones:
        gaps.append("no visible phone number")
    if not result["booking_links"]:
        gaps.append("no booking link")
    if not result["pricing_links"]:
        gaps.append("no pricing page")
    if not result["social_links"]:
        gaps.append("no social profile links")
    result["gaps"] = gaps
    result["notes"] = "ok" if not gaps else f"{len(gaps)} gap(s) found"
    return result
