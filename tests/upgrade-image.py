#!/usr/bin/env python3
"""CI-only cold-backup/recreate/recovery rehearsal on task-owned Podman resources."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import textwrap
import time
import uuid


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--old", required=True)
parser.add_argument("--new", required=True)
parser.add_argument("--session-policy", choices=("preserve", "credential-bound"), default="preserve")
args = parser.parse_args()
prefix = "hermes-upgrade-" + uuid.uuid4().hex[:12]
volumes = [prefix + "-data", prefix + "-restore"]
containers = [prefix + "-old", prefix + "-new", prefix + "-restored"]
receipt = {"prefix": prefix, "old": args.old, "new": args.new,
           "containers": containers, "volumes": volumes, "session_policy": args.session_policy,
           "passed": False, "cleaned": False}


def run(*command, **kwargs):
    result = subprocess.run(command, capture_output=True, text=True, **kwargs)
    if result.returncode:
        for line in result.stdout.splitlines():
            try:
                diagnostic = json.loads(line)
            except ValueError:
                continue
            if isinstance(diagnostic, dict) and set(diagnostic) == {"acceptance_check_failure"}:
                receipt["verification_error"] = diagnostic["acceptance_check_failure"]
        # Runtime output can include credentials; expose only the executable and status.
        raise RuntimeError(f"{command[0]} failed with status {result.returncode}")
    return result.stdout.strip()


def wrap_check(source):
    # Report only our checkpoint and exception class, never runtime stderr/values.
    return "import json\ntry:\n" + textwrap.indent(source, "    ") + '''
except Exception as error:
    print(json.dumps({"acceptance_check_failure": {
        "check": globals().get("acceptance_check", "initialization"),
        "error_type": type(error).__name__,
        "http_status": getattr(error, "code", globals().get("acceptance_http_status"))}}))
    raise SystemExit(1)
'''


def execute(container, source, timeout=90):
    return run("podman", "exec", "-i", "--user", "hermes", "--env", "HOME=/opt/data",
               container, "/opt/hermes/.venv/bin/python", "-", input=wrap_check(source), timeout=timeout)


def boot(container, image, volume, envfile):
    run("podman", "run", "-d", "--name", container, "--env-file", str(envfile),
        "--memory=4g", "--shm-size=1g", "-v", volume + ":/opt/data", image, "gateway", "run", timeout=90)
    wait_healthy(container)


def wait_healthy(container):
    for _ in range(100):
        health = subprocess.run(["podman", "exec", container, "curl", "-fsS", "-o", "/dev/null",
                                 "http://127.0.0.1:8642/health"], capture_output=True, timeout=10)
        login = subprocess.run(["podman", "exec", container, "curl", "-fsS", "-o", "/dev/null",
                                "http://127.0.0.1:9119/login"], capture_output=True, timeout=10)
        if health.returncode == login.returncode == 0:
            return
        time.sleep(3)
    raise RuntimeError("candidate did not become healthy")


login = '''import json,os,urllib.request as u
from pathlib import Path
r=u.Request("http://127.0.0.1:9119/auth/password-login",data=json.dumps({"provider":"basic","username":"admin","password":os.environ["HERMES_DASHBOARD_BASIC_AUTH_PASSWORD"],"next":"/"}).encode(),headers={"Content-Type":"application/json"})
cookies=u.urlopen(r).headers.get_all("Set-Cookie")
cookie=Path("/opt/data/acceptance-cookie")
cookie.write_text("; ".join(x.split(";")[0] for x in cookies))
cookie.chmod(0o600)
'''
seed = '''import hashlib,inspect,json,os,subprocess
try:
    import hermes_yaml as yaml
except ImportError:
    import yaml
from pathlib import Path
from hermes_state import SessionDB
from hermes_cli.profiles import create_profile
home=Path("/opt/data")
with SessionDB(home/"state.db") as db:
    db.create_session("upgrade-history",source="cli")
    db.append_message("upgrade-history","user","preserved synthetic history")
options={key:True for key in ("no_alias","no_skills") if key in inspect.signature(create_profile).parameters}
profile=create_profile("acceptance",**options)
# A new profile owes its default catalog plugins. Hermes hands them to a detached installer
# (every CLI start re-checks, e.g. the `hermes plugins remove` below) that clones into
# plugins/.install-*/plugin while this seed goes on, so the snapshot hashed a half-written git
# checkout (image-ci run 52046785756 attempt 1, run 50927728546 attempts 1-2). Run that pass in
# the foreground, under the same OS lock, before seeding the user's choices on top of it.
from hermes_cli.default_plugins import install_and_record,installer_lock
acceptance_check="seed-default-plugins-settled"
pass_outcome=install_and_record(say=lambda message:None,wait=600)
assert not pass_outcome.get("owed"),"default plugins still owed after the foreground pass"
with SessionDB(profile/"state.db") as db:
    db.create_session("profile-history",source="cli")
    db.append_message("profile-history","user","preserved profile history")
for root in (home,profile):
    # woow1 already installs Mobile on fresh data. Model an actual user removal
    # before seeding the preserved choices; the former 0.22.5 baseline lacked it.
    acceptance_check="seed-normal-mobile-removal"
    mobile=root/"plugins/hermes-mobile-app-connector"
    if mobile.exists():
        removal_env=dict(os.environ,HOME=str(home),HERMES_HOME=str(root))
        subprocess.run(["/opt/hermes/.venv/bin/hermes","plugins","remove","hermes-mobile-app-connector"],
                       env=removal_env,check=True,capture_output=True,text=True,timeout=60)
    assert not mobile.exists(),"fixture did not remove Mobile"
    config=root/"config.yaml"
    value=yaml.safe_load(config.read_text()) or {}
    value.setdefault("approvals",{})["mode"]="manual"
    value.setdefault("web",{})["search_backend"]="ddgs"
    value.setdefault("plugins",{})["disabled"]=["disk-cleanup","hermes-paseo","hermes-mobile-app-connector"]
    value["plugins"]["enabled"]=["security-guidance"]
    recorded=value.setdefault("_default_plugins_installed",[])
    if "hermes-mobile-app-connector" not in recorded:
        recorded.append("hermes-mobile-app-connector")
    config.write_text(yaml.safe_dump(value,sort_keys=False))
    with (root/".env").open("a") as stream:
        stream.write("\\nLITELLM_API_KEY=acceptance-dummy-provider\\n")
    files={"plugin-data/hermes-paseo/onboarding.json": {"paused": True},
           "plugin-data/hermes-paseo/runtime-home/daemon.json": {"syntheticInstallationId":"acceptance-identity"},
           "plugins/acceptance/.omnigent-installation.json": {"id":"synthetic-installation"}}
    for name,value in files.items():
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value));p.chmod(0o600)
# Hold the installer lock while hashing so no plugin pass writes mid-snapshot, and refuse to
# snapshot installer staging: an in-flight or orphaned .install-*/.update-* tree is not user data.
with installer_lock(600):
    acceptance_check="seed-no-installer-staging"
    staging=sorted(str(p.relative_to(home)) for root in (home,profile) if (root/"plugins").is_dir()
                   for p in (root/"plugins").iterdir() if p.is_dir() and p.name.startswith((".install-",".update-")))
    assert not staging,"installer staging present at snapshot: "+", ".join(staging)
    acceptance_check="seed-snapshot"
    files=[home/".env",home/"acceptance-cookie",profile/".env"]
    files += [p for root in (home,profile) for folder in (root/"plugin-data",root/"plugins") for p in folder.rglob("*") if p.is_file()]
    snapshot={str(p.relative_to(home)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    # Hermes 1.x records the default plugins it installs on the first start in each install ledger
    # (plugins/.install-metadata.json), so the ledger is compared by rows, not bytes (see verify).
    ledgers={name:json.loads((home/name).read_text() or "{}") for name in snapshot
             if name.endswith("plugins/.install-metadata.json")}
(home/"acceptance-snapshot.json").write_text(json.dumps(snapshot))
(home/"acceptance-ledgers.json").write_text(json.dumps(ledgers))
(home/"acceptance-profile-path").write_text(str(profile))
'''
verify = '''acceptance_check="imports"
import hashlib,json,urllib.request as u
try:
    import hermes_yaml as yaml
except ImportError:
    import yaml
from pathlib import Path
from hermes_state import SessionDB
home=Path("/opt/data")
snapshot=json.loads((home/"acceptance-snapshot.json").read_text())
ledgers_path=home/"acceptance-ledgers.json"
ledgers=json.loads(ledgers_path.read_text()) if ledgers_path.exists() else {}
profile_root=Path((home/"acceptance-profile-path").read_text())
def defaults_installed(name):
    prefix=name[:-len("plugins/.install-metadata.json")]
    root=home/prefix if prefix else home
    cfg=yaml.safe_load((root/"config.yaml").read_text()) or {}
    return set(cfg.get("_default_plugins_installed") or [])
for name,digest in snapshot.items():
    acceptance_check="file-preservation:"+name
    if name in ledgers:
        # Rows the member had stay byte-for-byte equal; Hermes 1.x may add rows, but only for default
        # plugins it records as installed (_default_plugins_installed of the same home).
        now=json.loads((home/name).read_text() or "{}")
        assert all(now.get(key)==row for key,row in ledgers[name].items()),"install ledger row changed: "+name
        assert set(now)-set(ledgers[name])<=defaults_installed(name),"install ledger gained a non-default row: "+name
        continue
    assert hashlib.sha256((home/name).read_bytes()).hexdigest()==digest,"preservation failed: "+name
member_disabled={"disk-cleanup","hermes-paseo","hermes-mobile-app-connector"}
for root,sid,text in ((home,"upgrade-history","preserved synthetic history"),
                      (profile_root,"profile-history","preserved profile history")):
    config=yaml.safe_load((root/"config.yaml").read_text())
    acceptance_check="approval-mode:"+sid
    assert config["approvals"]["mode"]=="manual"
    acceptance_check="search-backend:"+sid
    assert config["web"]["search_backend"]=="ddgs"
    # Hermes 1.x writes both lists through its plugin admission, sorted (hermes_cli/plugins_admission.py
    # admit_plugin_set_change), and enables the default plugins its first start installs. What must hold
    # is the member's choice: the same plugins disabled, none of them enabled, the member's enable kept,
    # and nothing enabled beyond that except recorded default installs.
    acceptance_check="disabled-plugins:"+sid
    assert set(config["plugins"]["disabled"])==member_disabled and len(config["plugins"]["disabled"])==len(member_disabled)
    acceptance_check="enabled-plugins:"+sid
    enabled=set(config["plugins"]["enabled"])
    assert "security-guidance" in enabled and not enabled&member_disabled
    assert enabled-{"security-guidance"}<=set(config.get("_default_plugins_installed") or [])
    acceptance_check="mobile-installation-ledger:"+sid
    assert "hermes-mobile-app-connector" in config["_default_plugins_installed"]
    acceptance_check="removed-mobile-stays-removed:"+sid
    assert not (root/"plugins/hermes-mobile-app-connector").exists(),"removed Mobile connector was reinstalled"
    acceptance_check="history:"+sid
    with SessionDB(root/"state.db") as db:
        assert db.get_session(sid) is not None
        assert any(m.get("content")==text for m in db.get_messages(sid))
print("profile/history/config/provider/plugin identity and choices preserved")
'''
# The 1.1.2 candidate ships cont-init.d/004-woow-hold-defaults (phase 1: the 1.x default plugins are
# not installed automatically). On the candidate the generic verify above still allows recorded default
# installs; this adds that none happened: plugins.enabled is exactly the member's, google/qqbot/weixin
# are recorded as given but have no directory, and no install ledger gained a row.
verify_held = '''
acceptance_check="held-defaults"
held={"google","qqbot","weixin"}
for root in (home,profile_root):
    config=yaml.safe_load((root/"config.yaml").read_text())
    acceptance_check="held-defaults-enabled:"+root.name
    assert set(config["plugins"]["enabled"])=={"security-guidance"},"plugins.enabled changed: "+repr(config["plugins"]["enabled"])
    acceptance_check="held-defaults-recorded:"+root.name
    assert held<=set(config.get("_default_plugins_installed") or []),"held defaults not recorded"
    assert (root/".woow-default-hold-v1").is_file(),"004-woow-hold-defaults did not run"
    acceptance_check="held-defaults-not-installed:"+root.name
    assert not [n for n in sorted(held) if (root/"plugins"/n).exists()],"a held default plugin was installed"
for name in ledgers:
    acceptance_check="held-defaults-ledger:"+name
    assert set(json.loads((home/name).read_text() or "{}"))==set(ledgers[name]),"install ledger gained a row: "+name
print("held 1.x default plugins: recorded, not installed, not enabled")
'''
verify_old_session = '''
acceptance_check="restored-dashboard-session"
r=u.Request("http://127.0.0.1:9119/api/config",headers={"Cookie":(home/"acceptance-cookie").read_text()})
assert u.urlopen(r).status==200,"restored dashboard session changed"
'''
verify_new_session = '''
acceptance_check="credential-bound-dashboard-session"
r=u.Request("http://127.0.0.1:9119/api/config",headers={"Cookie":(home/"acceptance-candidate-cookie").read_text()})
assert u.urlopen(r).status==200,"new dashboard session changed"
'''
reject_legacy_session = '''
from urllib.error import HTTPError
acceptance_check="legacy-dashboard-session-requires-relogin"
r=u.Request("http://127.0.0.1:9119/api/config",headers={"Cookie":(home/"acceptance-cookie").read_text()})
try:
    u.urlopen(r)
except HTTPError as error:
    acceptance_http_status=error.code
    assert error.code==401,"legacy session must require authentication"
else:
    raise AssertionError("pre-hardening dashboard cookie was accepted")
'''

try:
    with tempfile.TemporaryDirectory(prefix=prefix) as temporary:
        envfile = Path(temporary) / "env"
        env = {"HERMES_DASHBOARD_BASIC_AUTH_USERNAME": "admin", "HERMES_UID": "1000", "HERMES_GID": "1000",
               "HERMES_DASHBOARD_PUBLIC_URL": "http://localhost:19119", "HERMES_BASE_URL": "http://localhost:19119",
               "GATEWAY_ALLOW_ALL_USERS": "true"}
        for key in ("API_SERVER_KEY", "WEBHOOK_SECRET", "HERMES_DASHBOARD_BASIC_AUTH_PASSWORD",
                    "HERMES_DASHBOARD_BASIC_AUTH_SECRET"):
            env[key] = secrets.token_hex(24)
        envfile.touch(mode=0o600)
        envfile.write_text("".join(key + "=" + value + "\n" for key, value in env.items()))
        for volume in volumes:
            run("podman", "volume", "create", volume)
        receipt["phase"] = "old-boot"
        boot(containers[0], args.old, volumes[0], envfile)
        receipt["phase"] = "old-provision"
        run("podman", "exec", containers[0], "/usr/local/bin/woow-provision", "--wait", "300", timeout=360)
        receipt["phase"] = "old-login-and-seed"
        execute(containers[0], login)
        execute(containers[0], seed, timeout=900)
        receipt["phase"] = "old-seed-verification"
        execute(containers[0], verify + verify_old_session)
        receipt["phase"] = "cold-backup"
        run("podman", "stop", "--time", "30", containers[0], timeout=60)
        archive = Path(temporary) / "cold-backup.tar"
        run("podman", "volume", "export", "--output", str(archive), volumes[0], timeout=180)
        receipt["phase"] = "candidate-boot"
        boot(containers[1], args.new, volumes[0], envfile)
        receipt["phase"] = "candidate-provision"
        run("podman", "exec", containers[1], "/usr/local/bin/woow-provision", "--wait", "300", timeout=360)
        receipt["phase"] = "candidate-preservation"
        execute(containers[1], verify + verify_held)
        # 0.23.6 deliberately binds sessions to credentials and supports revocation.
        # Preserve the native boundary: re-login with the SAME credentials, never
        # add a legacy verifier or rotate the operator's password/signing secret.
        receipt["phase"] = "candidate-session-transition"
        execute(containers[1], verify + (reject_legacy_session if args.session_policy == "credential-bound" else verify_old_session))
        execute(containers[1], login.replace("acceptance-cookie", "acceptance-candidate-cookie"))
        execute(containers[1], verify + verify_new_session)
        receipt["session_transition"] = {"prior_cookie_status": 401 if args.session_policy == "credential-bound" else 200,
                                         "same_credentials_relogin": True}
        receipt["phase"] = "candidate-restart"
        run("podman", "restart", "--time", "30", containers[1], timeout=60)
        wait_healthy(containers[1])
        execute(containers[1], verify + verify_held + verify_new_session)
        receipt["session_transition"]["new_session_survives_restart"] = True
        receipt["phase"] = "rollback-restore"
        run("podman", "stop", "--time", "30", containers[1], timeout=60)
        run("podman", "volume", "import", volumes[1], str(archive), timeout=180)
        boot(containers[2], args.old, volumes[1], envfile)
        receipt["phase"] = "rollback-provision"
        run("podman", "exec", containers[2], "/usr/local/bin/woow-provision", "--wait", "300", timeout=360)
        receipt["phase"] = "rollback-preservation"
        execute(containers[2], verify + verify_old_session)
        receipt["session_transition"]["restored_old_cookie_status"] = 200
        receipt["passed"] = True
        receipt["phase"] = "complete"
finally:
    for name in containers:
        subprocess.run(["podman", "rm", "-f", "--time", "10", name], capture_output=True, timeout=45)
    for name in volumes:
        subprocess.run(["podman", "volume", "rm", name], capture_output=True, timeout=30)
    receipt["cleaned"] = all(subprocess.run(["podman", kind, "exists", name], capture_output=True).returncode == 1
                             for kind, names in (("container", containers), ("volume", volumes)) for name in names)
    if os.environ.get("UPGRADE_RECEIPT_PATH"):
        Path(os.environ["UPGRADE_RECEIPT_PATH"]).write_text(json.dumps(receipt, indent=2))
    print(json.dumps(receipt, sort_keys=True))
    if not receipt["cleaned"]:
        raise RuntimeError("task-owned test resources remain")
