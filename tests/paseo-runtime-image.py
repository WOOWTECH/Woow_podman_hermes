#!/usr/bin/env python3
"""CI-only normal preparation, rollback and re-update through the documented rc7 recipes.

The candidate phase runs docs/agent-connect-rc7-update.sh (runtime r6); the rc5 recipe stops at its own
audit gate because the r4 lock (hono 4.13.16) has an indexed advisory. The rollback phase runs
docs/agent-connect-rc7-rollback.sh: it must refuse while the previous runtime is missing or fails the
plugin's own CLI/server version check, then restore the previous commit and keep r6; the update recipe
must then bring the same checkout back to rc7. TARGET is read from the update recipe (its single pin);
tests/test-rc7-pin.py checks that pin against the published tag.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

RC3 = "7b9c88d032672f688c88df222e384ce3bc1af2f2"
RECIPE_SOURCE = Path(__file__).resolve().parents[1] / "docs/agent-connect-rc7-update.sh"
TARGET = re.search(r"^target=([0-9a-f]{40})$", RECIPE_SOURCE.read_text(), re.M).group(1)
REVISION = "0.11.2-r6-5f7513d7a894"
LOCK = "5f7513d7a894d2acdebbd6086df3ec9087f6ca69588c908af3914002a710ecad"
RECIPE = "/repo/docs/agent-connect-rc7-update.sh"
ROLLBACK = "/repo/docs/agent-connect-rc7-rollback.sh"
R3_LOCK = "523d451cc096c7ded2e8a92c3107021d48fc6768cdfc543e94b68a134649f240"
R3_REVISION = "0.11.2-r3-" + R3_LOCK[:12]
STAGES = ".agent-connect-rc7-prepare.*"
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
    snapshot_file = home / "rc7-update-snapshot.json"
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
    if phase == "rollback":
        return rollback(home, plugin, state, snapshot)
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
    (plugin / "runtime/node_modules").unlink()
    return {"source_commit": TARGET, "runtime_revision": REVISION, "normal_prepare_installed": True,
            "audit_findings": 0, "canonical_locked_runtime_smoke": True,
            "canonical_runtime_fixture_passed": int(passed.group(1)), "canonical_runtime_fixture_failed": 0,
            "checkout_inode_config_and_identity_preserved": True, "paused_and_disabled_preserved": True,
            "real_daemon_pairing_relay_or_model_tested": False}


def retained_release(root, cli_version):
    """CI-owned stand-in for the r3 release an rc3 profile retains (never started here): exactly the
    files the rc7 plugin's priorRuntimeDirectory() reads."""
    (root / "node_modules/@getpaseo/cli").mkdir(parents=True, exist_ok=True)
    (root / "node_modules/@getpaseo/server").mkdir(parents=True, exist_ok=True)
    (root / ".hermes-paseo-runtime.json").write_text(json.dumps({"revision": R3_REVISION, "lockSha256": R3_LOCK}))
    (root / "package.json").write_text(json.dumps({"name": "hermes-paseo-managed-runtime", "version": "0.11.2-r3"}))
    (root / "node_modules/@getpaseo/cli/package.json").write_text(json.dumps({"version": cli_version}))
    (root / "node_modules/@getpaseo/server/package.json").write_text(json.dumps({"version": "0.11.2"}))


def refused(label, stage, plugin, expected):
    global CURRENT_CHECK
    CURRENT_CHECK = label
    env = dict(os.environ, AGENT_CONNECT_RC7_STAGE=str(stage))
    result = subprocess.run(["sh", ROLLBACK], capture_output=True, text=True, timeout=180, env=env)
    assert result.returncode != 0 and expected in result.stderr, label + " must refuse with " + expected
    assert run(label + ": source unchanged", "git", "-C", str(plugin), "rev-parse", "HEAD") == TARGET
    assert not (stage / "rollback-checkpoint").exists(), label + " must stop before any daemon or source change"


def rollback(home, plugin, state, snapshot):
    global CURRENT_CHECK
    CURRENT_CHECK = "rollback stage selection"
    def completed():
        return sorted((p for p in home.glob(STAGES) if (p / "checkpoint").is_file()
                       and (p / "checkpoint").read_text().strip() == "complete"), key=lambda p: p.stat().st_mtime_ns)
    # The legacy phase's refused run leaves its own (incomplete) stage; only a complete one may be rolled back.
    stages = completed()
    assert len(stages) == 1, "rollback starts from the single completed update stage"
    stage = stages[0]
    assert (stage / "target-commit").read_text().strip() == TARGET
    assert (stage / "previous-commit").read_text().strip() == RC3
    retained = state / "runtime/releases" / R3_REVISION
    assert not retained.exists()
    refused("rollback without the retained previous runtime", stage, plugin, "RETAINED_RUNTIME_MISSING")
    retained_release(retained, "0.11.3")
    refused("rollback with a previous runtime whose Paseo CLI is not 0.11.2", stage, plugin, "RETAINED_RUNTIME_MISSING")
    retained_release(retained, "0.11.2")
    env = dict(os.environ, AGENT_CONNECT_RC7_STAGE=str(stage))
    run("documented rc7 rollback recipe", "sh", ROLLBACK, timeout=180, env=env)
    assert (stage / "rollback-checkpoint").read_text().strip() == "rollback-complete"
    assert (stage / "rollback-retained-revision").read_text().strip() == R3_REVISION
    assert json.loads((stage / "rollback-before.json").read_text())["daemon"]["running"] is False
    assert not (stage / "rollback-stopped.json").exists(), "a stopped daemon is not stopped again"
    assert run("previous source restored", "git", "-C", str(plugin), "rev-parse", "HEAD") == RC3
    assert not run("rolled back tracked tree clean", "git", "-C", str(plugin), "status", "--porcelain", "--untracked-files=no")
    assert plugin.stat().st_ino == snapshot["inode"]
    assert all(digest(Path(p)) == value for p, value in snapshot["files"].items())
    prepared = state / "runtime/releases" / REVISION
    assert json.loads((prepared / ".hermes-paseo-runtime.json").read_text())["revision"] == REVISION, "r6 stays on disk"
    assert json.loads((state / "state.json").read_text())["desiredEnabled"] is False
    # The same checkout goes forward again with the normal recipe (r6 is re-verified, not rebuilt).
    run("rc7 update again after rollback", "sh", RECIPE, timeout=720)
    assert run("rc7 source restored", "git", "-C", str(plugin), "rev-parse", "HEAD") == TARGET
    stages = completed()
    assert len(stages) == 2 and stages[0] == stage, "the second update completes in a new stage"
    assert json.loads((stages[-1] / "audit.json").read_text())["metadata"]["vulnerabilities"]["total"] == 0
    assert plugin.stat().st_ino == snapshot["inode"]
    assert all(digest(Path(p)) == value for p, value in snapshot["files"].items())
    shutil.rmtree(retained)
    return {"rollback_refused_without_retained_runtime": True, "rollback_refused_wrong_cli_version": True,
            "rollback_complete": True, "rolled_back_to": RC3, "retained_revision_checked": R3_REVISION,
            "r6_kept": True, "reupdated_to": TARGET, "reupdate_audit_findings": 0,
            "retained_runtime_is_ci_stand_in": True, "daemon_started": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inside", choices=("legacy", "candidate", "rollback"))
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
                for name in ("rollback-checkpoint",):
                    if (stage / name).exists():
                        diagnostic[name.replace("-", "_")] = (stage / name).read_text().strip()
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
    prefix = "hermes-rc7-runtime-" + uuid.uuid4().hex[:12]
    volume, container = prefix + "-data", prefix + "-probe"
    receipt = {"container": container, "volume": volume, "old": args.old, "new": args.new,
               "phase": "initialize", "passed": False, "cleaned": False, "actual_podman_host_tested": False}
    try:
        run("owned volume create", "podman", "volume", "create", volume)
        run("owned volume ownership", "podman", "run", "--rm", "--network", "none", "--user", "0",
            "-v", volume + ":/opt/data", "--entrypoint", "sh", args.old, "-c", "chown 1000:1000 /opt/data && chmod 700 /opt/data")
        for phase, image in (("legacy", args.old), ("candidate", args.new), ("rollback", args.new)):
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
