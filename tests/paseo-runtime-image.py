#!/usr/bin/env python3
"""CI-only normal preparation through the staged source-update recipe.

PENDING rc6: the candidate phase runs docs/agent-connect-rc6-update.sh (runtime r5), because the
documented rc5 recipe stops at its own audit gate: the r4 lock (hono 4.13.16) has an indexed advisory.
TARGET below and `target` in that recipe are still the rc.6 candidate (plugin PR #24 head 1afcf354);
re-key both to the commit the v0.1.5-rc.6 tag points to before merge.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

RC3 = "7b9c88d032672f688c88df222e384ce3bc1af2f2"
TARGET = "1afcf35486ee3fa52900e200043f1eb20be6a5cf"
REVISION = "0.11.2-r5-fbfb05455059"
LOCK = "fbfb054550590e629cb13dbf80aa98002d6bb674bf612687b0da9e2df5a4d8d7"
RECIPE = "/repo/docs/agent-connect-rc6-update.sh"
STAGES = ".agent-connect-rc6-prepare.*"
CURRENT_CHECK = "initialization"
PROBE_FAILURE = None


def run(label, *command, timeout=180, **kwargs):
    global CURRENT_CHECK, PROBE_FAILURE
    CURRENT_CHECK = label
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, **kwargs)
    if result.returncode:
        for line in result.stdout.splitlines():
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if isinstance(data, dict) and set(data) == {"probe_failure"}:
                PROBE_FAILURE = data["probe_failure"]
        # Never expose controller/npm output or environment values in receipts.
        raise RuntimeError(label + " failed with status " + str(result.returncode))
    return result.stdout.strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inside(phase):
    home = Path("/opt/data")
    plugin = home / "plugins/hermes-paseo"
    state = home / "plugin-data/hermes-paseo"
    snapshot_file = home / "rc6-update-snapshot.json"
    if phase == "legacy":
        plugin.parent.mkdir(parents=True, exist_ok=True)
        run("public plugin clone", "git", "clone", "--filter=blob:none", "--no-checkout",
            "https://github.com/WOOWTECH/hermes-paseo-plugin.git", str(plugin))
        run("old source checkout", "git", "-C", str(plugin), "checkout", "--detach", RC3)
        state.mkdir(parents=True, mode=0o700)
        (state / "onboarding.json").write_text('{"paused":true}\n')
        (state / "state.json").write_text('{"desiredEnabled":false,"phase":"stopped"}\n')
        (plugin / ".omnigent-installation.json").write_text('{"id":"synthetic-preserved-installation"}\n')
        files = [state / "onboarding.json", plugin / ".omnigent-installation.json", plugin / ".git/config"]
        snapshot = {"files": {str(p): digest(p) for p in files}, "inode": plugin.stat().st_ino,
                    "git_config_mtime": (plugin / ".git/config").stat().st_mtime_ns}
        snapshot_file.write_text(json.dumps(snapshot))
        result = subprocess.run(["sh", RECIPE], capture_output=True,
                                text=True, timeout=180)
        assert result.returncode != 0 and "HOST_PAIR_MISMATCH" in result.stderr, "old host must fail closed before preparation"
        assert run("legacy source unchanged", "git", "-C", str(plugin), "rev-parse", "HEAD") == RC3
        assert not (state / "runtime/releases" / REVISION).exists(), "mismatched host prepared runtime"
        assert all(digest(Path(p)) == value for p, value in snapshot["files"].items())
        return {"legacy_host_pair_rejected": True, "source_and_identity_unchanged": True, "runtime_not_prepared": True}

    snapshot = json.loads(snapshot_file.read_text())
    run("normal staged prepare-before-stop recipe", "sh", RECIPE, timeout=720)
    assert run("canonical source installed", "git", "-C", str(plugin), "rev-parse", "HEAD") == TARGET
    assert plugin.stat().st_ino == snapshot["inode"]
    assert (plugin / ".git/config").stat().st_mtime_ns == snapshot["git_config_mtime"]
    assert all(digest(Path(p)) == value for p, value in snapshot["files"].items())
    control = json.loads(run("canonical status", "node", str(plugin / "bin/control.mjs"), "status", input="{}\n"))
    assert control["installed"] is True and control["enabled"] is False
    assert control["daemon"]["running"] is False
    assert json.loads((state / "state.json").read_text())["desiredEnabled"] is False
    prepared = state / "runtime/releases" / REVISION
    receipt = json.loads((prepared / ".hermes-paseo-runtime.json").read_text())
    assert receipt["lockSha256"] == LOCK and receipt["revision"] == REVISION
    assert digest(prepared / "package-lock.json") == LOCK
    audit_files = list(home.glob(STAGES + "/audit.json"))
    assert len(audit_files) == 1, "documented recipe must complete exactly one normal audit"
    audit = json.loads(audit_files[0].read_text())
    assert audit["metadata"]["vulnerabilities"]["total"] == 0
    # Reuse the already prepared modules for canonical upstream smoke/fixtures.
    # This is owned CI source; it changes no tracked bytes or runtime receipt.
    (plugin / "runtime/node_modules").symlink_to(prepared / "node_modules", target_is_directory=True)
    run("canonical real locked-runtime smoke", "node", str(plugin / "tests/locked-runtime-smoke.mjs"), timeout=120)
    fixtures = run("canonical preparation/control/retention fixtures", "node", "--test", "--test-reporter=tap",
                   str(plugin / "tests/runtime.test.mjs"), timeout=240)
    passed = re.search(r"# pass (\d+)", fixtures)
    failed = re.search(r"# fail (\d+)", fixtures)
    assert passed and failed and int(passed.group(1)) > 0 and int(failed.group(1)) == 0
    assert not run("tracked plugin source unchanged", "git", "-C", str(plugin), "status", "--porcelain", "--untracked-files=no")
    return {"source_commit": TARGET, "runtime_revision": REVISION, "normal_prepare_installed": True,
            "audit_findings": 0, "canonical_locked_runtime_smoke": True,
            "canonical_runtime_fixture_passed": int(passed.group(1)), "canonical_runtime_fixture_failed": 0,
            "checkout_inode_config_and_identity_preserved": True, "paused_and_disabled_preserved": True,
            "real_daemon_pairing_relay_or_model_tested": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inside", choices=("legacy", "candidate"))
    parser.add_argument("--old")
    parser.add_argument("--new")
    args = parser.parse_args()
    if args.inside:
        try:
            print(json.dumps(inside(args.inside), sort_keys=True))
        except Exception as error:
            diagnostic = {"check": CURRENT_CHECK, "error_type": type(error).__name__}
            stages = sorted(Path("/opt/data").glob(STAGES), key=lambda p: p.stat().st_mtime_ns)
            if stages:
                stage = stages[-1]
                checkpoint = stage / "checkpoint"
                if checkpoint.exists():
                    diagnostic["recipe_checkpoint"] = checkpoint.read_text().strip()
                for name in ("before", "prepare", "audit", "stopped"):
                    try:
                        data = json.loads((stage / (name + ".json")).read_text())
                    except (OSError, ValueError):
                        continue
                    diagnostic[name] = {"code": data.get("code"), "installed": data.get("installed"),
                                        "prepare_stage": data.get("prepare", {}).get("stage"),
                                        "audit_error_code": data.get("error", {}).get("code")}
            print(json.dumps({"probe_failure": diagnostic}, sort_keys=True))
            raise SystemExit(1)
        return
    assert args.old and args.new
    prefix = "hermes-rc6-runtime-" + uuid.uuid4().hex[:12]
    volume, container = prefix + "-data", prefix + "-probe"
    receipt = {"container": container, "volume": volume, "old": args.old, "new": args.new,
               "phase": "initialize", "passed": False, "cleaned": False, "actual_podman_host_tested": False}
    try:
        run("owned volume create", "podman", "volume", "create", volume)
        run("owned volume ownership", "podman", "run", "--rm", "--network", "none", "--user", "0",
            "-v", volume + ":/opt/data", "--entrypoint", "sh", args.old, "-c", "chown 1000:1000 /opt/data && chmod 700 /opt/data")
        for phase, image in (("legacy", args.old), ("candidate", args.new)):
            receipt["phase"] = phase
            result = run(phase + " native runtime probe", "podman", "run", "--rm", "--name", container,
                         "--user", "1000:1000", "--memory", "4g", "--cpus", "2",
                         "-e", "HOME=/opt/data", "-e", "HERMES_HOME=/opt/data", "-e", "PYTHONDONTWRITEBYTECODE=1",
                         "-v", volume + ":/opt/data", "-v", str(Path(__file__).resolve().parents[1]) + ":/repo:ro",
                         "--entrypoint", "/opt/hermes/.venv/bin/python", image,
                         "/repo/tests/paseo-runtime-image.py", "--inside", phase, timeout=1200)
            receipt[phase] = json.loads(result)
        receipt.update(passed=True, phase="complete")
    finally:
        if PROBE_FAILURE is not None:
            receipt["failure"] = PROBE_FAILURE
        subprocess.run(["podman", "rm", "-f", "--time", "10", container], capture_output=True, timeout=45)
        subprocess.run(["podman", "volume", "rm", volume], capture_output=True, timeout=30)
        receipt["cleaned"] = all(subprocess.run(["podman", kind, "exists", name], capture_output=True).returncode == 1
                                 for kind, name in (("container", container), ("volume", volume)))
        if os.environ.get("PASEO_RUNTIME_RECEIPT_PATH"):
            Path(os.environ["PASEO_RUNTIME_RECEIPT_PATH"]).write_text(json.dumps(receipt, indent=2))
        print(json.dumps(receipt, sort_keys=True))
        if not receipt["cleaned"]:
            raise RuntimeError("owned runtime probe resources remain")


if __name__ == "__main__":
    main()
