"""formscout MCP server — contact-form discovery + website audits for AI clients.

Run it over stdio (the transport Claude Desktop, Cursor and other MCP
clients use for local servers):

    pip install "formscout[mcp]"
    formscout-mcp

Tools:
  - find_contact_form(domain)   contact page, form fields, email/phone, obstacles
  - scan_domains(domains)       the same for up to 50 domains at once
  - audit_website(domain)       booking / pricing / contact gaps for one site

Everything is plain HTTP and read-only: this server finds and audits,
it never submits a form. Detection is heuristic — "no form found"
means no form was detected by a plain-HTTP fetch, not that none exists
(JavaScript-rendered forms can be missed).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .audit import audit_website as _audit_website
from .discover import discover

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - exercised only without the extra
    raise ImportError(
        'The MCP server needs the "mcp" extra: pip install "formscout[mcp]"'
    ) from exc

MAX_SCAN_DOMAINS = 50
SCAN_WORKERS = 5  # polite concurrency, same spirit as the CLI default

mcp = FastMCP(
    "formscout",
    instructions=(
        "Find contact pages and forms across business websites, and audit "
        "sites for booking/pricing/contact gaps. Read-only and plain-HTTP: "
        "results are heuristic, so report 'not found' as 'not detected', "
        "never as proof that something does not exist."
    ),
)


def _discovery_dict(domain: str) -> dict:
    row = discover(domain).as_row()
    row["has_form"] = row["has_form"] == "yes"
    return row


@mcp.tool()
def find_contact_form(domain: str) -> dict:
    """Find a business's contact page and form.

    Give a bare domain or URL (e.g. "example-garage.co.uk"). Returns the
    contact page URL, whether a form was detected and what fields it asks
    for (name/email/phone/message/...), any visible email addresses and
    phone numbers, and obstacles such as password-gated, bot-challenge or
    unreachable. Plain HTTP only, so JavaScript-rendered forms may be
    missed — treat "has_form": false as "not detected", not "no form".
    """
    return _discovery_dict(domain)


@mcp.tool()
def scan_domains(domains: list[str]) -> dict:
    """Find contact pages and forms for many businesses at once.

    Takes a list of domains/URLs (maximum 50 per call; extra domains are
    reported back as skipped, not silently dropped). Scans politely with
    limited concurrency. Returns one result per domain in input order —
    contact URL, form detected + fields, emails, phones, obstacles —
    plus a summary count. Use this for lead lists; use find_contact_form
    for a single business.
    """
    cleaned, seen = [], set()
    for d in domains:
        key = (d or "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            cleaned.append(d.strip())
    scanned, skipped = cleaned[:MAX_SCAN_DOMAINS], cleaned[MAX_SCAN_DOMAINS:]
    with ThreadPoolExecutor(max_workers=SCAN_WORKERS) as pool:
        results = list(pool.map(_discovery_dict, scanned))
    return {
        "results": results,
        "summary": {
            "requested": len(cleaned),
            "scanned": len(results),
            "with_form": sum(1 for r in results if r["has_form"]),
            "skipped_over_limit": skipped,
        },
    }


@mcp.tool()
def audit_website(domain: str) -> dict:
    """Audit a business website for conversion gaps.

    Give a bare domain or URL. Checks whether the site is reachable over
    HTTPS, has a contact page and form (and what it asks for), shows an
    email/phone, links to booking (book/appointment/reserve, incl. known
    booking platforms) and pricing pages, and links its social profiles.
    Returns the findings plus a plain-language "gaps" list such as
    "no contact form found", "no booking link", "no pricing page" —
    useful for personalised outreach or a quick client audit. Heuristic
    and plain-HTTP: a gap means "not detected", not "does not exist".
    """
    return _audit_website(domain)


def main() -> None:
    """Console-script entry point: serve over stdio."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
