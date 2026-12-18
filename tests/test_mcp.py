"""MCP server tests: tools importable/callable without a client, no network.

Skipped cleanly when the optional "mcp" extra is not installed.
"""
import asyncio
import unittest
from unittest.mock import patch

try:
    from formscout import mcp_server
    HAVE_MCP = True
except ImportError:
    HAVE_MCP = False

from formscout.discover import DiscoveryResult


def fake_discover(domain, timeout=15):
    return DiscoveryResult(
        domain=domain, contact_url=f"https://{domain}/contact",
        http_status="200", has_form=True, form_count=1,
        form_fields="email,message", emails_found=f"hi@{domain}",
        notes="form found",
    )


@unittest.skipUnless(HAVE_MCP, 'optional "mcp" extra not installed')
class TestMcpTools(unittest.TestCase):
    def test_tools_registered(self):
        tools = asyncio.run(mcp_server.mcp.list_tools())
        names = {t.name for t in tools}
        self.assertEqual(names, {"find_contact_form", "scan_domains", "audit_website"})
        for t in tools:
            self.assertTrue(t.description, f"{t.name} needs a description")

    def test_find_contact_form_callable(self):
        with patch.object(mcp_server, "discover", fake_discover):
            r = mcp_server.find_contact_form("example.co.uk")
        self.assertTrue(r["has_form"])
        self.assertEqual(r["contact_url"], "https://example.co.uk/contact")

    def test_scan_domains_cap_and_summary(self):
        domains = [f"site{i}.example" for i in range(55)]
        with patch.object(mcp_server, "discover", fake_discover):
            r = mcp_server.scan_domains(domains)
        self.assertEqual(r["summary"]["requested"], 55)
        self.assertEqual(r["summary"]["scanned"], 50)
        self.assertEqual(r["summary"]["with_form"], 50)
        self.assertEqual(len(r["summary"]["skipped_over_limit"]), 5)
        self.assertEqual(r["results"][0]["domain"], "site0.example")

    def test_audit_tool_callable(self):
        with patch.object(mcp_server, "_audit_website",
                          return_value={"domain": "x.example", "gaps": []}):
            r = mcp_server.audit_website("x.example")
        self.assertEqual(r["domain"], "x.example")



class TestMcpSubcommandDispatch(unittest.TestCase):
    """`formscout mcp` must reach the MCP server entry point."""

    def test_mcp_subcommand_dispatches(self):
        from formscout.__main__ import main as cli_main

        with patch("formscout.mcp_server.main") as mock_main:
            rc = cli_main(["mcp"])
        self.assertEqual(rc, 0)
        mock_main.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
