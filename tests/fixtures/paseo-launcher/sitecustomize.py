"""CI-only import observer mounted into a throwaway image; never shipped."""
import json
import os
import sys


def observe(event, arguments):
    if event != "import" or arguments[0] != "hermes_cli.web_server":
        return
    bootstrap = sys.modules.get("hermes_bootstrap")
    ready = bootstrap is not None and not getattr(getattr(bootstrap, "__spec__", None), "_initializing", True)
    descriptor = os.open(os.environ["PASEO_BOOTSTRAP_TEST_RECEIPT"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump({"bootstrap_ready_before_dashboard_import": ready}, stream)
    if not ready:
        raise RuntimeError("native PM bootstrap must finish before Dashboard import")


if os.environ.get("PASEO_BOOTSTRAP_TEST_GUARD") == "1":
    sys.addaudithook(observe)
