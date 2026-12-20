#!/usr/bin/env python3
"""Verify official build provenance independently of image tags and labels."""
import json
from pathlib import Path
import sys

sys.path.insert(0, "/opt/hermes")
from hermes_cli.version_info import get_version_info

lock = json.loads(Path("/opt/woow/upstream.json").read_text())
stamp = json.loads(Path("/opt/hermes/install-stamp.json").read_text())
marker = json.loads(Path("/etc/hermes/image-provenance.json").read_text())
version = lock["tag"].removeprefix("v")
assert stamp["commit"] == marker["revision"] == lock["commit"], "upstream commit mismatch"
assert stamp["baseVersion"] == marker["version"] == version, "upstream release mismatch"
assert stamp["updateMechanism"] == "external", "image must update through the native host"
info = get_version_info()
assert info.commit == lock["commit"] and info.base_version == version, "runtime provenance mismatch"
assert info.distance == 0, "runtime is not the exact release"
print(json.dumps({"core": version, "commit": info.commit, "base": lock["image"]}, sort_keys=True))
