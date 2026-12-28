#!/usr/bin/env python3
"""Release identity must agree across source audit, image build and native update."""
import ast
import json
from pathlib import Path
import re
import runpy

root = Path(__file__).resolve().parents[1]
lock = json.loads((root / "container/upstream.json").read_text())
common = (root / "scripts/common.sh").read_text()
containerfile = (root / "container/Containerfile").read_text()
unit = (root / "quadlet/hermes-agent.container").read_text()
assert lock["tag"] == "v0.23.6"
assert lock["commit"] == "a6d60eda2aa6d0bf59189a79647ca8e35600a141"
for key, value in (("HERMES_BASE", lock["image"]), ("HERMES_IMAGE_TAG", lock["image_version"]),
                   ("HERMES_UPSTREAM_REF", lock["commit"])):
    assert re.search(r"^" + key + "=" + re.escape(value) + "$", common, re.M), key
assert "ARG HERMES_BASE=" + lock["image"] in containerfile
assert "Image=localhost/woow-hermes-agent:" + lock["image_version"] in unit
assert lock["platform"] == "linux/amd64", "OfficeCLI is currently the x64 artifact"
patch = runpy.run_path(str(root / "container/patches/scoped-prompt-gc.py"))
name = "persistence/sqlite/conversation/_store/sessions.py"
assert patch["SPECS"][name][0] == lock["source_sha256"][name]
fix = runpy.run_path(str(root / "container/patches/upstream-1.0.1-dashboard.py"))
for name, (source, _patched) in fix["FILES"].items():
    assert source == lock["source_sha256"][name], name
assert "upstream-1.0.1-dashboard.py --check" in containerfile
assert "upstream-version.py" in containerfile and "COPY upstream.json /opt/woow/upstream.json" in containerfile
anchors = (root / "tests/patch-anchors.sh").read_text()
assert "SKIP patch-anchors" not in anchors
assert "$REF" in anchors and "source_sha256" in anchors
for name in ("tools/mcp/oauth.py", "tools/mcp/dashboard_oauth.py", "approval/gate.py"):
    assert name in lock["source_sha256"] and name in anchors, name
for folder in (root / "container/patches", root / "tests"):
    for path in folder.glob("*.py"):
        ast.parse(path.read_bytes(), filename=str(path))
print("upstream release identity and fail-closed source contracts: ok")
