#!/usr/bin/env python3
"""Exercise upstream contracts that supersede the old WOOW login/OAuth patches.

Runs against the digest-pinned image during its build. No real account, network
connection, credentials or model is used.
"""
import argparse
import asyncio
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
from html.parser import HTMLParser

parser = argparse.ArgumentParser()
parser.add_argument("--root", type=Path, default=Path("/opt/hermes"))
args = parser.parse_args()
sys.path.insert(0, str(args.root))

from hermes_cli.dashboard_auth import login_page
# 1.x moved the dashboard MCP OAuth flow to tools.mcp.auth.flows
from tools.mcp.auth.flows import DashboardOAuthFlow

prefix = "/api/hassio_ingress/" + "a" * 32
original = login_page.list_session_providers
original_interactive = login_page.list_interactive_entries
try:
    fake = [
        SimpleNamespace(name="password", display_name="Password", supports_password=True),
        SimpleNamespace(name="oauth", display_name="OAuth", supports_password=False),
    ]
    login_page.list_session_providers = lambda: fake
    # 1.x renders interactive providers as (registry key, provider) entries
    login_page.list_interactive_entries = lambda: [(p.name, p) for p in fake]
    rendered = login_page.render_login_html(prefix=prefix)
    assert f'data-prefix="{prefix}"' in rendered
    assert "fetch(prefix + '/auth/password-login'" in rendered
    assert f'href="{prefix}/auth/login?provider=oauth"' in rendered
    assert "window.location.assign((data && data.next) || (prefix + '/'))" in rendered
    bare = login_page.render_login_html()
    assert 'href="/auth/login?provider=oauth"' in bare
    # v0.23.6 uses absolute font stylesheets; subpath rewriting must leave
    # these external assets unchanged while the auth actions keep the prefix.
    class Stylesheets(HTMLParser):
        def __init__(self):
            super().__init__()
            self.hrefs = []

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "link" and attrs.get("rel") == "stylesheet":
                self.hrefs.append(attrs.get("href"))

    prefixed_assets, bare_assets = Stylesheets(), Stylesheets()
    prefixed_assets.feed(rendered)
    bare_assets.feed(bare)
    assert prefixed_assets.hrefs == bare_assets.hrefs and bare_assets.hrefs
    assert all(href.startswith("https://") for href in bare_assets.hrefs)
finally:
    login_page.list_session_providers = original
    login_page.list_interactive_entries = original_interactive

flow = DashboardOAuthFlow(flow_id="synthetic", server_name="test",
                         hermes_home="/tmp", redirect_uri="https://example.invalid/callback")
flow.expected_state = "test-state"
try:
    flow.deliver_callback(code="test-code", state="wrong-state", error=None, iss="https://issuer.invalid")
except ValueError:
    pass
else:
    raise AssertionError("OAuth state mismatch was accepted")
flow.deliver_callback(code="test-code", state="test-state", error=None, iss="https://issuer.invalid")
assert asyncio.run(flow.wait_for_callback(timeout=1)) == ("test-code", "test-state", "https://issuer.invalid")
source = (args.root / "tools/mcp/auth/flows.py").read_text()
assert "_authorization_code_result(*await dashboard_flow.wait_for_callback())" in source
# Approval gate behavior is separately exercised by test-approval-gate.py inside
# both the candidate and published image; this verifies its current shared path.
source = (args.root / "approval/gate.py").read_text()
assert "def _presence(" in source and "_NOTIFIER_BLIND_APPROVAL_PLATFORMS" in source
print("upstream v1.1.2 HA login, OAuth state/issuer and approval contracts: ok")
