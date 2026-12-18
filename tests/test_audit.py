"""Audit tests with fixture HTML — no live network."""
import unittest

from formscout.audit import audit_website

HOME_FULL = """
<html><head><title>Example Garage</title></head><body>
  <a href="/contact">Contact us</a>
  <a href="/book-online">Book an appointment</a>
  <a href="/pricing">Pricing</a>
  <a href="https://www.facebook.com/examplegarage">Facebook</a>
  <a href="https://www.instagram.com/examplegarage">Instagram</a>
  <a href="mailto:hello@example-garage.co.uk">Email us</a>
  <a href="tel:+441234567890">Call</a>
</body></html>
"""

CONTACT_FORM = """
<html><head><title>Contact</title></head><body>
  <form action="/send" method="post">
    <input name="name"><input name="email" type="email">
    <input name="phone"><textarea name="message"></textarea>
    <input type="submit" value="Send">
  </form>
</body></html>
"""

HOME_BARE = """
<html><head><title>Bare Site</title></head><body>
  <p>Welcome to our website.</p><a href="/about">About</a>
</body></html>
"""

HOME_GATED = """
<html><head><title>Opening Soon</title></head><body>
  <p>Enter using password</p>
</body></html>
"""


def fake_fetch(pages):
    """pages: {url: (status, html)} — anything else 404s."""
    def fetch(url, timeout):
        if url in pages:
            status, html = pages[url]
            return status, html, url
        return 404, "<html><body>not found</body></html>", url
    return fetch


class TestAudit(unittest.TestCase):
    def test_full_site_has_no_gaps(self):
        fetch = fake_fetch({
            "https://example-garage.co.uk/": (200, HOME_FULL),
            "https://example-garage.co.uk/contact": (200, CONTACT_FORM),
        })
        r = audit_website("example-garage.co.uk", fetch=fetch)
        self.assertTrue(r["reachable"])
        self.assertTrue(r["https"])
        self.assertTrue(r["has_contact_form"])
        self.assertIn("email", r["form_fields"])
        self.assertIn("message", r["form_fields"])
        self.assertEqual(r["emails_found"], ["hello@example-garage.co.uk"])
        self.assertEqual(r["phones_found"], ["+441234567890"])
        self.assertTrue(r["booking_links"])
        self.assertTrue(r["pricing_links"])
        self.assertIn("facebook", r["social_links"])
        self.assertIn("instagram", r["social_links"])
        self.assertEqual(r["gaps"], [])

    def test_bare_site_reports_gaps(self):
        fetch = fake_fetch({"https://bare.example/": (200, HOME_BARE)})
        r = audit_website("bare.example", fetch=fetch)
        self.assertTrue(r["reachable"])
        self.assertFalse(r["has_contact_form"])
        for gap in ("no contact form found", "no visible email address",
                    "no visible phone number", "no booking link",
                    "no pricing page", "no social profile links"):
            self.assertIn(gap, r["gaps"])

    def test_booking_and_pricing_path_probe(self):
        fetch = fake_fetch({
            "https://probe.example/": (200, HOME_BARE),
            "https://probe.example/booking": (200, "<html><body>Book</body></html>"),
            "https://probe.example/pricing": (200, "<html><body>Prices</body></html>"),
        })
        r = audit_website("probe.example", fetch=fetch)
        self.assertEqual(r["booking_links"], ["https://probe.example/booking"])
        self.assertEqual(r["pricing_links"], ["https://probe.example/pricing"])
        self.assertNotIn("no booking link", r["gaps"])
        self.assertNotIn("no pricing page", r["gaps"])

    def test_password_gated(self):
        fetch = fake_fetch({"https://gated.example/": (200, HOME_GATED)})
        r = audit_website("gated.example", fetch=fetch)
        self.assertIn("password-gated", r["obstacles"])
        self.assertTrue(any("password-gated" in g for g in r["gaps"]))

    def test_unreachable(self):
        r = audit_website("dead.example", fetch=lambda u, t: (None, "", ""))
        self.assertFalse(r["reachable"])
        self.assertEqual(r["gaps"], ["website unreachable"])

    def test_empty_domain(self):
        r = audit_website("  ", fetch=lambda u, t: (None, "", ""))
        self.assertEqual(r["notes"], "empty domain")


if __name__ == "__main__":
    unittest.main()
